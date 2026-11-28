#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""导出「招呼语提示词 + 33 岗位 JD + 生成效果」的 Markdown 报告。"""
import json, os, sys, re

SKILL = r'C:\Users\<user>\Desktop\boss\boss-crawler-skill'
RUN = os.path.join(SKILL, 'assets', '2026-11-28_12-37-46')
OUT = r'C:\Users\<user>\Desktop\boss\招呼语生成报告.md'

sys.stdout.reconfigure(encoding='utf-8', errors='replace')

prompt = open(os.path.join(SKILL, 'scripts', 'prompts', 'greeting.st'), encoding='utf-8').read().strip()
jobs = json.load(open(os.path.join(RUN, 'state', 'qualified_jobs.json'), encoding='utf-8'))
if isinstance(jobs, dict):
    jobs = jobs.get('jobs') or jobs.get('data') or []

logs = {}
log_p = os.path.join(RUN, 'state', 'apply_log.json')
if os.path.exists(log_p):
    d = json.load(open(log_p, encoding='utf-8'))
    for r in (d.get('results') or []):
        link = (r.get('job') or {}).get('link') or ''
        logs[link] = r.get('status')

L = []
A = L.append

A('# 招呼语生成报告')
A('')
A('> 生成时间：2026-11-28 · 运行目录 `assets/2026-11-28_12-37-46`')
A('> 模型：`codearts/deepseek-v4.1-flash-1017`（OpenAI 兼容端点 `http://127.0.0.1:3425`）')
A('> 提示词版本：**v3 —— JD 全文原样注入（带边界标记）+ 逐条回应（含软性要求）+ 主动语气 + 300–450 字**')
A('')
A('---')
A('')
A('## 一、当前实际写入模型的提示词全文')
A('')
A('文件：`boss-crawler-skill/scripts/prompts/greeting.st`（`{xxx}` 为运行时填充的变量）')
A('')
A('```text')
A(prompt)
A('```')
A('')
A('### 变量填充表')
A('')
A('| 变量 | 来源 |')
A('|---|---|')
A('| `{company}` | 岗位 CSV 的「公司」列 |')
A('| `{position}` | 岗位 CSV 的「职位」列 |')
A('| `{salary}` | 岗位 CSV 的「薪资」列 |')
A('| `{experience_req}` | 岗位 CSV 的「经验」列 |')
A('| `{education_req}` | 岗位 CSV 的「学历」列 |')
A('| `{skills_tags}` | 岗位 CSV 的「技能标签」列 |')
A('| `{jd}` | 岗位 CSV 的「岗位要求和职责」列，**截断到 8000 字**（本轮由 1500 → 5000 → 8000，几乎等于全文） |')
A('| `{resume}` | `state/resume_text.txt`，简历原文全文 |')
A('| `{match_reasons}` | 深度匹配给出的匹配理由 / 缺失项 |')
A('| `{availability}` | `profile.json` 的 `basic_info.availability`，本轮为「可到岗: 随时、可实习时长: 6个月以上、每周出勤: 按岗位要求」 |')
A('')
A('---')
A('')
A('## 二、33 个岗位的 JD 与生成结果')
A('')
A('> 说明：这一轮的 33 条话术**已经用旧版提示词投递出去了**（投递时间 13:31–14:15）；')
A('> 下面展示的是**重写提示词后重新生成**的版本，仅存于本地 `materials/`，未再次发送。')
A('')

# ── 汇总统计 ──
soft_keys = ['兴趣', '学习能力', '新鲜事物', '挑战', '时间管理', '逻辑思维',
             '编程功底', '沟通', '协作', '抗压', '热情']
rows = []
for i, j in enumerate(jobs, 1):
    f = os.path.join(RUN, 'materials', 'greeting_%d_%s.txt' % (i, j.get('公司') or ''))
    if not os.path.exists(f):
        continue
    t = open(f, encoding='utf-8').read().strip()
    rows.append((i, j.get('公司') or '', j.get('职位') or '', len(t),
                 [k for k in soft_keys if k in t]))

lens = [r[3] for r in rows]
A('### 汇总统计')
A('')
A('| 指标 | 数值 |')
A('|---|---|')
A('| 岗位数 | %d |' % len(rows))
A('| 字数最短 / 最长 / 平均 | %d / %d / %d |' % (min(lens), max(lens), round(sum(lens) / len(lens))))
A('| 落在 300–450 字区间 | %d / %d |' % (sum(1 for x in lens if 300 <= x <= 450), len(lens)))
A('| 至少回应 1 条 JD 软性要求 | %d / %d |' % (sum(1 for r in rows if r[4]), len(rows)))
A('| 出现年级/届别字样 | %d / %d |' % (
    sum(1 for r in rows if re.search(r'(2028|28届|27届|大三|大二|应届|在校生)', open(
        os.path.join(RUN, 'materials', 'greeting_%d_%s.txt' % (r[0], r[1])), encoding='utf-8').read())),
    len(rows)))
A('')
A('### 33 个岗位速览')
A('')
A('| # | 公司 | 岗位 | 字数 | JD 软性要求覆盖 |')
A('|---|---|---|---|---|')
for r in rows:
    A('| %d | %s | %s | %d | %s |' % (r[0], r[1], r[2], r[3], '、'.join(r[4]) or '—'))
A('')
A('---')
A('')
A('## 三、逐岗位明细（JD 全文 + 生成结果）')
A('')

for i, j in enumerate(jobs, 1):
    company = j.get('公司') or ''
    position = j.get('职位') or ''
    f = os.path.join(RUN, 'materials', 'greeting_%d_%s.txt' % (i, company))
    greeting = open(f, encoding='utf-8').read().strip() if os.path.exists(f) else '（缺失）'
    jd = (j.get('岗位要求和职责') or '').strip()
    status = logs.get(j.get('link') or '')
    status_txt = {'applied': '已投递（旧话术）', 'partial': '未确认', 'no_chat': '失败'}.get(status, '未投递')

    A('### #%d %s · %s' % (i, company, position))
    A('')
    A('- 薪资：%s' % (j.get('薪资') or '—'))
    A('- 城市：%s' % (j.get('城市') or '—'))
    A('- 学历 / 经验要求：%s / %s' % (j.get('学历') or '—', j.get('经验') or '—'))
    A('- 匹配分：%s' % (j.get('match_score') or '—'))
    A('- 投递状态：%s' % status_txt)
    A('- 招呼语字数：%d' % len(greeting))
    A('')
    A('**岗位 JD（全文）**')
    A('')
    A('```text')
    A(jd if jd else '（该岗位未采到 JD 正文）')
    A('```')
    A('')
    A('**生成的招呼语**')
    A('')
    A('```text')
    A(greeting)
    A('```')
    A('')
    A('前 15 字：`%s`' % greeting[:15])
    A('')
    A('---')
    A('')

with open(OUT, 'w', encoding='utf-8') as fh:
    fh.write('\n'.join(L))

print('written:', OUT)
print('jobs:', len(jobs))
print('size:', round(os.path.getsize(OUT) / 1024), 'KB')