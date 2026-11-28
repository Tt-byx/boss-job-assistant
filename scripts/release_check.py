#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""发布前脱敏检查：把个人信息和密钥挡在 GitHub 之外。

为什么需要它：`.gitignore` 只能挡住**已知路径**，挡不住「我把姓名写进了注释」
「我把手机号贴进了测试数据」「我把本机绝对路径写进了文档」这类手滑。提交前跑
一遍，把 `git ls-files` 里每个文本文件扫一遍，命中就退出码 1。

用法：
    python scripts/release_check.py              # 扫全部已跟踪文件（推送前跑这个）
    python scripts/release_check.py --staged     # 只扫暂存区（给 pre-commit 钩子用）
    python scripts/release_check.py --all        # 连未跟踪、未被忽略的文件一起扫
    python scripts/release_check.py --json       # 机器可读输出

退出码：0 = 干净；1 = 有 BLOCK 级问题；2 = 脚本自身出错。

姓名这类「只有你自己知道是敏感词」的内容放在 `.release_denylist`（已被
`.gitignore` 排除，不会进仓库），一行一个词；仓库里只有
`.release_denylist.example` 说明格式。
"""

import argparse
import json
import os
import re
import subprocess
import sys
from typing import Dict, Iterable, List, Optional

try:
    sys.stdout.reconfigure(encoding='utf-8', errors='replace')
    sys.stderr.reconfigure(encoding='utf-8', errors='replace')
except Exception:
    pass

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DENYLIST_PATH = os.path.join(ROOT, '.release_denylist')
DENYLIST_EXAMPLE = os.path.join(ROOT, '.release_denylist.example')

# 这些文件本身含「像密钥的示例」，或就是给人看的模板，跳过内容扫描。
SKIP_FILES = {
    '.release_denylist.example',
    '.env.example',
    'assets/llm_config.example.json',
}

# 二进制/媒体文件不做文本扫描，但单独提示「确认里面没有简历和截图」。
BINARY_EXT = {
    '.png', '.jpg', '.jpeg', '.gif', '.webp', '.bmp', '.ico',
    '.pdf', '.docx', '.doc', '.xlsx', '.xls', '.pptx', '.zip', '.7z', '.rar',
    '.mp3', '.mp4', '.woff', '.woff2', '.ttf', '.ttc',
}

# 体积阈值：超过就 WARN。仓库里不该出现几 MB 的二进制。
BIG_FILE_MB = 3.0

# ── 规则表 ──────────────────────────────────────────────────────────────
# level: BLOCK = 必须修掉才能提交；WARN = 需要人确认
RULES = [
    # 密钥类
    ('sk-密钥',      'BLOCK', re.compile(r'\bsk-[A-Za-z0-9_\-]{16,}')),
    ('gh令牌',       'BLOCK', re.compile(r'\b(?:ghp|gho|ghu|ghs|ghr)_[A-Za-z0-9]{20,}')),
    ('AWS密钥',      'BLOCK', re.compile(r'\bAKIA[0-9A-Z]{16}\b')),
    ('私钥块',       'BLOCK', re.compile(r'-----BEGIN (?:RSA |EC |OPENSSH )?PRIVATE KEY-----')),
    ('api_key赋值',  'BLOCK', re.compile(
        r'(?i)\b(?:api[_-]?key|secret[_-]?key|access[_-]?token|auth[_-]?token)\s*[:=]\s*'
        r'["\']([A-Za-z0-9_\-]{20,})["\']')),

    # 个人信息
    ('手机号',       'BLOCK', re.compile(r'(?<!\d)1[3-9]\d{9}(?!\d)')),
    ('身份证号',     'BLOCK', re.compile(r'(?<!\d)[1-9]\d{5}(?:19|20)\d{2}(?:0[1-9]|1[0-2])'
                                        r'(?:0[1-9]|[12]\d|3[01])\d{3}[\dXx](?!\d)')),
    ('邮箱',         'BLOCK', re.compile(r'\b[A-Za-z0-9._%+\-]+@[A-Za-z0-9.\-]+\.[A-Za-z]{2,}\b')),

    # 本机路径：写进仓库就跑不了别人的机器，也顺带泄露用户名
    ('本机绝对路径', 'BLOCK', re.compile(r'(?i)\b(?:[A-Z]:\\Users\\|/home/|/Users/)([A-Za-z0-9_.\-]+)')),
]

# 这些路径命中时压成 WARN 而不是 BLOCK —— 示例/文档里出现邮箱域名是正常的。
_PATH_WHITELIST_WARN = (
    'README.md', 'SKILL.md', 'docs/', 'references/', '.env.example',
)


class Finding:
    def __init__(self, path: str, line: int, rule: str, level: str, excerpt: str):
        self.path, self.line, self.rule = path, line, rule
        self.level, self.excerpt = level, excerpt

    def as_dict(self) -> Dict:
        return {'path': self.path, 'line': self.line, 'rule': self.rule,
                'level': self.level, 'excerpt': self.excerpt}

    def __str__(self) -> str:
        loc = self.path if not self.line else '%s:%d' % (self.path, self.line)
        return '[%s] %-14s %s\n         %s' % (self.level, self.rule, loc, self.excerpt)


def _is_fake_secret(value: str) -> bool:
    """判断是不是测试里常见的假密钥。真密钥不会带这些标记。"""
    low = value.lower()
    return any(m in low for m in ('fake', 'test', 'demo', 'example', 'xxx',
                                  '1234', '0000', 'your-', 'placeholder'))


def _git(*args: str) -> List[str]:
    try:
        out = subprocess.run(['git'] + list(args), cwd=ROOT, capture_output=True,
                             text=True, encoding='utf-8', errors='replace')
    except FileNotFoundError:
        return []
    if out.returncode != 0:
        return []
    return [ln.strip() for ln in out.stdout.splitlines() if ln.strip()]


def _tracked_files() -> List[str]:
    return _git('ls-files')


def _staged_files() -> List[str]:
    return _git('diff', '--cached', '--name-only', '--diff-filter=ACM')


def _all_files() -> List[str]:
    """已跟踪 + 未跟踪但未被忽略。"""
    files = set(_tracked_files())
    files.update(_git('ls-files', '--others', '--exclude-standard'))
    return sorted(files)


def _load_denylist() -> List[str]:
    if not os.path.exists(DENYLIST_PATH):
        return []
    words = []
    try:
        with open(DENYLIST_PATH, 'r', encoding='utf-8-sig') as f:
            for raw in f:
                w = raw.strip()
                if w and not w.startswith('#'):
                    words.append(w)
    except OSError:
        return []
    return words


def _is_binary(path: str) -> bool:
    return os.path.splitext(path)[1].lower() in BINARY_EXT


def _read_text(path: str) -> Optional[str]:
    """读文本。超过 2MB 不读（不可能是配置，多半是数据文件）。"""
    full = os.path.join(ROOT, path)
    try:
        if os.path.getsize(full) > 2 * 1024 * 1024:
            return None
        with open(full, 'r', encoding='utf-8', errors='replace') as f:
            return f.read()
    except OSError:
        return None


def _mask(text: str) -> str:
    """摘要里把命中的敏感串中间打码，避免检查报告本身泄露。"""
    if len(text) <= 10:
        return text[:2] + '***'
    return text[:4] + '…' + text[-3:]


def scan_file(path: str, denylist: Iterable[str]) -> List[Finding]:
    findings: List[Finding] = []
    base = os.path.basename(path)

    if base in SKIP_FILES:
        return findings
    # 构建产物不扫内容：压缩后的 JS 里塞满了演示数据，扫只会刷屏。
    if path.startswith('app/assets/'):
        return findings
    # 项目自身的文档里允许出现「示例邮箱域名」这类词，但仍逐条报 WARN。
    soft = path in _PATH_WHITELIST_WARN or path.startswith(('docs/', 'references/'))
    # 测试用假数据是正当的：PII 降级为 WARN 让人看一眼，密钥若是假的直接跳过。
    fixture = path.startswith('tests/')
    _PII_RULES = ('手机号', '身份证号', '邮箱', '本机绝对路径')

    if _is_binary(path):
        full = os.path.join(ROOT, path)
        try:
            size_mb = os.path.getsize(full) / 1024 / 1024
        except OSError:
            size_mb = 0
        if size_mb > BIG_FILE_MB:
            findings.append(Finding(path, 0, '大文件', 'WARN',
                                    '%.1f MB —— 确认不含简历/截图/浏览器 profile' % size_mb))
        return findings

    text = _read_text(path)
    if text is None:
        return findings

    for lineno, line in enumerate(text.splitlines(), 1):
        for rule_name, level, rx in RULES:
            for m in rx.finditer(line):
                matched = m.group(0)
                if rule_name in ('sk-密钥', 'gh令牌', 'api_key赋值') and _is_fake_secret(matched):
                    continue
                show = _mask(matched) if rule_name in ('sk-密钥', 'gh令牌', 'api_key赋值') else matched
                lv = level
                if fixture and rule_name in _PII_RULES:
                    lv = 'WARN'
                elif soft and rule_name == '邮箱':
                    lv = 'WARN'
                findings.append(Finding(path, lineno, rule_name, lv, show))
        for word in denylist:
            if word and word in line:
                findings.append(Finding(path, lineno, '敏感词', 'BLOCK', _mask(word)))

    return findings


def _check_gitignore() -> List[Finding]:
    """自检 .gitignore 是否还挡着关键路径。规则被误删是最隐蔽的泄露方式。"""
    findings: List[Finding] = []
    gi = os.path.join(ROOT, '.gitignore')
    try:
        with open(gi, 'r', encoding='utf-8') as f:
            content = f.read()
    except OSError:
        return [Finding('.gitignore', 0, '.gitignore缺失', 'BLOCK', '找不到 .gitignore')]

    required = [
        ('assets/', '运行产物（简历/爬取数据/配置）'),
        ('.env', '环境变量文件'),
        ('chrome_user_data', '浏览器登录态'),
    ]
    for pattern, why in required:
        if pattern not in content:
            findings.append(Finding('.gitignore', 0, '忽略规则缺失', 'BLOCK',
                                    '缺少 `%s` —— %s 会被提交' % (pattern, why)))
    return findings


def _check_tracked_sensitive() -> List[Finding]:
    """已跟踪文件里不该出现的东西：assets 下的真实文件、简历类文件名。"""
    findings: List[Finding] = []
    for path in _tracked_files():
        low = path.lower()
        if path.startswith('assets/') and path not in (
                'assets/.gitkeep', 'assets/llm_config.example.json'):
            findings.append(Finding(path, 0, 'assets已跟踪', 'BLOCK',
                                    'assets/ 下的文件不该进仓库（可能是简历或运行产物）'))
        if re.search(r'简历|resume.*\.(docx|pdf|png|jpg)', low):
            findings.append(Finding(path, 0, '简历文件', 'BLOCK',
                                    '文件名疑似简历，确认后再提交'))
    return findings


def main() -> int:
    ap = argparse.ArgumentParser(description='发布前脱敏检查')
    g = ap.add_mutually_exclusive_group()
    g.add_argument('--staged', action='store_true', help='只扫暂存区（pre-commit 用）')
    g.add_argument('--all', action='store_true', help='连未跟踪文件一起扫')
    ap.add_argument('--json', action='store_true', help='JSON 输出')
    args = ap.parse_args()

    if args.staged:
        files = _staged_files()
        scope = '暂存区'
    elif args.all:
        files = _all_files()
        scope = '全部文件'
    else:
        files = _tracked_files()
        scope = '已跟踪文件'

    denylist = _load_denylist()
    findings: List[Finding] = []
    for path in files:
        findings.extend(scan_file(path, denylist))
    findings.extend(_check_gitignore())
    findings.extend(_check_tracked_sensitive())

    # 同一文件同一条规则的多行命中只留前 3 条，避免刷屏
    seen: Dict[str, int] = {}
    kept: List[Finding] = []
    for f in findings:
        key = '%s|%s' % (f.path, f.rule)
        seen[key] = seen.get(key, 0) + 1
        if seen[key] <= 3:
            kept.append(f)

    blocks = [f for f in kept if f.level == 'BLOCK']
    warns = [f for f in kept if f.level == 'WARN']

    if args.json:
        print(json.dumps({'scope': scope, 'checked': len(files),
                          'block': [f.as_dict() for f in blocks],
                          'warn': [f.as_dict() for f in warns]},
                         ensure_ascii=False, indent=2))
    else:
        print('发布前脱敏检查 —— 范围：%s（%d 个文件）' % (scope, len(files)))
        if not denylist:
            print('提示：没有 .release_denylist，姓名等自定义敏感词未检查。'
                  '可复制 .release_denylist.example 配置。')
        print('-' * 72)
        if not kept:
            print('✅ 干净：没有发现密钥、个人信息或本机绝对路径。')
        else:
            for f in kept:
                print(str(f))
            print('-' * 72)
            print('BLOCK %d 条 / WARN %d 条' % (len(blocks), len(warns)))
            if blocks:
                print('\n❌ 有 BLOCK 级问题，先修掉再提交。')
            else:
                print('\n⚠️  没有硬性问题，但请人工确认上面的 WARN。')

    return 1 if blocks else 0


if __name__ == '__main__':
    sys.exit(main())
