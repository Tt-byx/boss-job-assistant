#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""run 目录（assets/<时间戳>/）的发现与产物读取。

所有数据的唯一真源是磁盘：state/ materials/ deliver/。
这里只读不写，UI 不做业务判断 —— 判定逻辑仍在各阶段脚本里。
"""
from __future__ import annotations

import glob
import json
import os
from typing import Any, Dict, List, Optional

SKILL_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
ASSETS = os.path.join(SKILL_ROOT, 'assets')
LATEST = os.path.join(ASSETS, 'LATEST.txt')


def _load_json(path: str) -> Any:
    if not os.path.exists(path):
        return None
    try:
        with open(path, 'r', encoding='utf-8-sig') as f:
            return json.load(f)
    except (ValueError, OSError):
        return None


def latest_run() -> Optional[str]:
    if os.path.exists(LATEST):
        try:
            name = open(LATEST, encoding='utf-8').read().strip()
            path = os.path.join(ASSETS, name)
            if os.path.isdir(path):
                return path
        except OSError:
            pass
    dirs = [d for d in glob.glob(os.path.join(ASSETS, '20*'))
            if os.path.isdir(d) and os.path.basename(d)[:2] == '20']
    return max(dirs, key=os.path.getmtime) if dirs else None


def list_runs() -> List[Dict]:
    out = []
    for path in sorted(glob.glob(os.path.join(ASSETS, '20*')), reverse=True):
        if not os.path.isdir(path):
            continue
        name = os.path.basename(path)
        profile = _load_json(os.path.join(path, 'state', 'profile.json'))
        jobs = _load_json(os.path.join(path, 'state', 'qualified_jobs.json'))
        if isinstance(jobs, dict):
            jobs = jobs.get('jobs') or []
        log = _load_json(os.path.join(path, 'state', 'apply_log.json')) or {}
        edu = ((profile or {}).get('education') or {})
        out.append({
            'name': name,
            'path': path,
            'has_profile': bool(profile),
            'school': edu.get('school') or '',
            'jobs': len(jobs or []),
            'applied': (log.get('summary') or {}).get('applied', 0),
            'mtime': os.path.getmtime(path),
        })
        if len(out) >= 20:
            break
    return out


def run_dir_of(name: str) -> Optional[str]:
    if not name:
        return latest_run()
    path = name if os.path.isabs(name) else os.path.join(ASSETS, name)
    return path if os.path.isdir(path) else None


def get_state(run_path: str) -> Dict:
    """一次把 UI 需要的所有产物读出来。缺哪份就返回 None，前端按缺省展示。"""
    if not run_path:
        return {'run': None, 'profile': None, 'params': None, 'jobs': [],
                'greetings': 0, 'log': None, 'deliver': ''}

    state_dir = os.path.join(run_path, 'state')
    profile = _load_json(os.path.join(state_dir, 'profile.json'))
    params = _load_json(os.path.join(state_dir, 'crawl_params.json'))
    jobs = _load_json(os.path.join(state_dir, 'qualified_jobs.json'))
    if isinstance(jobs, dict):
        jobs = jobs.get('jobs') or jobs.get('data') or []
    analysis = _load_json(os.path.join(state_dir, 'match_analysis.json')) or {}
    scored = _load_json(os.path.join(state_dir, 'scored_jobs.json')) or {}
    log = _load_json(os.path.join(state_dir, 'apply_log.json')) or {}

    # 把匹配分析按 link 挂到岗位上，前端只用一份数据
    if isinstance(analysis, dict):
        for job in jobs or []:
            info = analysis.get(job.get('link') or '') or {}
            if isinstance(info, dict):
                job['_analysis'] = info

    # 关键词模式（quick）不写 match_analysis.json，评分在 scored_jobs.json 里。
    # 按 link 建索引，供下面兜底取分 —— 否则界面上所有岗位都是 0 分。
    scored_by_link = {}
    if isinstance(scored, dict):
        for tier in ('tier1', 'tier2', 'tier3', 'tier4'):
            for item in scored.get(tier) or []:
                if isinstance(item, dict) and item.get('link'):
                    scored_by_link[item['link']] = item

    greetings = sorted(glob.glob(os.path.join(run_path, 'materials', 'greeting_*.txt')))
    applied_links = {(r.get('job') or {}).get('link')
                     for r in (log.get('results') or []) if r.get('status') == 'applied'}

    job_rows = []
    for i, job in enumerate(jobs or [], 1):
        greet_file = os.path.join(run_path, 'materials',
                                  'greeting_%d_%s.txt' % (i, job.get('公司') or ''))
        greet = ''
        if os.path.exists(greet_file):
            try:
                greet = open(greet_file, encoding='utf-8').read().strip()
            except OSError:
                greet = ''
        analysis = job.get('_analysis') or {}
        rule = scored_by_link.get(job.get('link') or '') or {}
        # 分数/判定：深度模式写 match_analysis.json，关键词模式只有 scored_jobs.json
        score = (analysis.get('match_score') or job.get('match_score')
                 or rule.get('match_score') or 0)
        category = (analysis.get('application_category')
                    or job.get('application_category')
                    or rule.get('application_category') or '')
        reasons = analysis.get('match_reasons') or rule.get('match_reasons') or []
        if isinstance(reasons, str):
            reasons = [reasons]
        reason = (analysis.get('application_category_reason')
                  or rule.get('application_category_reason')
                  or '；'.join(str(r) for r in reasons[:3])
                  or (job.get('highlight') or ''))
        missing = (analysis.get('missing_items') or job.get('missing_items')
                   or rule.get('missing_skills') or [])
        if isinstance(missing, str):
            missing = [missing]
        job_rows.append({
            'index': i,
            'company': job.get('公司') or '',
            'position': job.get('职位') or '',
            'city': job.get('城市') or '',
            'salary': job.get('薪资') or '',
            'score': score,
            'category': category,
            'difficulty': analysis.get('difficulty') or rule.get('difficulty') or '',
            'reason': reason,
            'missing': missing,
            'greeting': greet,
            'applied': (job.get('link') or '') in applied_links,
            'link': job.get('link') or '',
        })

    return {
        'run': os.path.basename(run_path),
        'run_path': run_path,
        'profile': profile,
        'params': params,
        'jobs': job_rows,
        'greetings': len(greetings),
        'log': log,
        'deliver': os.path.join(run_path, 'deliver'),
    }