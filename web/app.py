#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""BOSS 直聘求职助手 —— 本地 Web 界面（MVP）。

设计原则：
1. **不重写业务逻辑**。每个按钮最终都是一条对现有 CLI 脚本的 subprocess 调用，
   产物仍然落在 assets/<run>/ 下。UI 只是把「读 SKILL.md 再敲命令」变成点按钮。
2. **磁盘是唯一真源**。页面数据全部来自 runs.get_state() 读产物，不做内存态编排。
3. **长任务后台跑**。爬取/生成都是子进程，前端拉 /api/tasks/{id} 增量日志。

启动：
    python web/app.py            # 默认 http://127.0.0.1:8765
    python web/app.py --port 9000 --open
"""
from __future__ import annotations

import argparse
import json
import os
import shutil
import sys
import threading
import time
import webbrowser
from typing import List, Optional

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import HTMLResponse, JSONResponse, RedirectResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel

import runs
from tasks import manager

SKILL_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
STATIC = os.path.join(os.path.dirname(os.path.abspath(__file__)), 'static')
PY = sys.executable

app = FastAPI(title='BOSS 求职助手')


# ==================== 数据模型 ====================

class ParseReq(BaseModel):
    # 二选一：本地已有路径，或刚上传得到的临时路径
    resume_path: str
    run_name: Optional[str] = None


class CrawlReq(BaseModel):
    run: str
    mode: str = 'custom'                 # custom | company
    positions: str = ''                  # 关键词，逗号分隔
    cities: str = ''                     # 城市，逗号分隔
    count: int = 10
    job_type: str = ''                   # 全职/实习/兼职
    experience: str = ''
    degree: str = ''
    detail: bool = True


class MatchReq(BaseModel):
    run: str


class MaterialsReq(BaseModel):
    run: str
    word_min: int = 300
    word_max: int = 450
    tone: str = '主动、热情、有诚意'
    extra: str = ''


class ApplyReq(BaseModel):
    run: str
    indexes: List[int] = []
    image: str = ''                 # 单张图，所有岗位共用
    image_backend: str = ''         # 双图模式：后端岗用的图
    image_ai: str = ''              # 双图模式：AI/Agent 岗用的图
    keep_open: bool = True
    yes: bool = False


class LoginReq(BaseModel):
    pass


# ==================== 基础接口 ====================

@app.get('/api/runs')
def api_runs():
    return {'runs': runs.list_runs(), 'latest': runs.latest_run()}


@app.get('/api/state')
def api_state(run: str = ''):
    path = runs.run_dir_of(run)
    state = runs.get_state(path)
    state['running'] = manager.running_tasks()
    return state


@app.get('/api/tasks/{task_id}')
def api_task(task_id: str, since: int = 0):
    task = manager.get(task_id, since)
    if not task:
        raise HTTPException(404, '任务不存在')
    return task


@app.post('/api/tasks/{task_id}/cancel')
def api_cancel(task_id: str):
    return {'ok': manager.cancel(task_id)}


# ==================== 阶段动作 ====================

def _run_path_or_400(run: str) -> str:
    path = runs.run_dir_of(run)
    if not path:
        raise HTTPException(400, '运行目录不存在：%s' % run)
    return path


@app.post('/api/parse')
async def api_parse(req: ParseReq):
    resume = req.resume_path
    if not os.path.exists(resume):
        raise HTTPException(400, '简历文件不存在：%s' % resume)
    cmd = [PY, os.path.join(SKILL_ROOT, 'scripts', 'pipeline.py'), resume, '--to', 'parse']
    tid = manager.start('解析简历', cmd)
    return {'task': tid}


@app.post('/api/login')
def api_login():
    cmd = [PY, os.path.join(SKILL_ROOT, 'scripts', 'stages',
                            'boss_post_interactive.py'), '--ensure-login', '--keep-open']
    tid = manager.start('Boss 登录', cmd)
    return {'task': tid}


@app.post('/api/crawl')
def api_crawl(req: CrawlReq):
    run_path = _run_path_or_400(req.run)
    cmd = [PY, os.path.join(SKILL_ROOT, 'scripts', 'stages', 'boss_post_interactive.py'),
           '-m', req.mode or 'custom']
    if req.positions:
        cmd += ['-p', req.positions]
    if req.cities:
        cmd += ['-c', req.cities]
    if req.count:
        cmd += ['-n', str(req.count)]
    if req.job_type:
        cmd += ['-j', req.job_type]
    if req.experience:
        cmd += ['-e', req.experience]
    if req.degree:
        cmd += ['-deg', req.degree]
    if req.detail:
        cmd.append('-d')
    cmd += ['-y', '--run-dir', run_path]
    tid = manager.start('爬取岗位', cmd)
    return {'task': tid}


@app.post('/api/match')
def api_match(req: MatchReq):
    """关键词匹配（quick）：纯规则 6 维打分，秒级完成，零 token 消耗。

    深度模式（--match-mode deep）会逐岗调大模型，界面不再提供 —— 走纯关键词匹配。
    """
    run_path = _run_path_or_400(req.run)
    cmd = [PY, os.path.join(SKILL_ROOT, 'scripts', 'pipeline.py'),
           '--run-dir', run_path, '--from', 'match', '--match-mode', 'quick']
    tid = manager.start('关键词匹配', cmd)
    return {'task': tid}


@app.post('/api/materials')
def api_materials(req: MaterialsReq):
    run_path = _run_path_or_400(req.run)
    # 「招呼语设置」落盘，gen_materials.py 读它注入提示词的可变段
    state_dir = os.path.join(run_path, 'state')
    os.makedirs(state_dir, exist_ok=True)
    options = {
        'word_min': req.word_min,
        'word_max': req.word_max,
        'tone': req.tone,
        'extra': req.extra,
    }
    with open(os.path.join(state_dir, 'greeting_options.json'), 'w', encoding='utf-8') as f:
        json.dump(options, f, ensure_ascii=False, indent=2)
    cmd = [PY, os.path.join(SKILL_ROOT, 'scripts', 'pipeline.py'),
           '--run-dir', run_path, '--from', 'materials', '--force',
           '--greeting-mode', 'ai', '--resume-mode', 'skip']
    tid = manager.start('生成招呼语', cmd)
    return {'task': tid}


@app.post('/api/apply')
def api_apply(req: ApplyReq):
    run_path = _run_path_or_400(req.run)
    cmd = [PY, os.path.join(SKILL_ROOT, 'scripts', 'deliver', 'apply.py'), run_path]
    if req.yes:
        cmd.append('--yes')
    if req.indexes:
        cmd += ['--only', ','.join(str(i) for i in req.indexes)]
    # 双图模式：后端图 + AI 图，投递时按岗位职位自动二选一
    if req.image_backend and req.image_ai:
        cmd += ['--image-backend', req.image_backend, '--image-ai', req.image_ai]
    elif req.image:
        cmd += ['--image', req.image]
    else:
        cmd.append('--no-image')
    if req.keep_open:
        cmd.append('--keep-open')
    tid = manager.start('投递（真发）' if req.yes else '投递演练', cmd)
    return {'task': tid}


@app.post('/api/upload')
async def api_upload(request: Request):
    """把上传的简历存到 assets/uploads/，返回绝对路径供 /api/parse 使用。"""
    form = await request.form()
    upload = form.get('file')
    if upload is None:
        raise HTTPException(400, '没有收到文件')
    target_dir = os.path.join(SKILL_ROOT, 'assets', 'uploads')
    os.makedirs(target_dir, exist_ok=True)
    name = os.path.basename(getattr(upload, 'filename', '') or 'resume.docx')
    dest = os.path.join(target_dir, name)
    with open(dest, 'wb') as f:
        shutil.copyfileobj(upload.file, f)
    return {'path': dest}


# ==================== 静态页面 ====================

@app.get('/report', response_class=HTMLResponse)
def report(run: str = ''):
    """把该 run 目录下已生成的 matching_report.html 直接返回。"""
    path = runs.run_dir_of(run)
    if not path:
        return HTMLResponse('<h1>运行目录不存在</h1>', status_code=404)
    html = os.path.join(path, 'deliver', 'matching_report.html')
    if not os.path.exists(html):
        return HTMLResponse('<h1>还没有生成匹配报告，先跑③匹配</h1>', status_code=404)
    return HTMLResponse(open(html, encoding='utf-8').read())


@app.get('/api/images')
def api_images(run: str = ''):
    """可用的简历图（给投递页挑附件用）。"""
    path = runs.run_dir_of(run)
    out = []
    if path:
        for sub in ('deliver/_pdf_images', 'deliver/_screenshots'):
            folder = os.path.join(path, sub)
            if os.path.isdir(folder):
                for name in os.listdir(folder):
                    if name.lower().endswith(('.png', '.jpg', '.jpeg')):
                        out.append(os.path.join(folder, name))
    return {'images': out}


@app.get('/', response_class=HTMLResponse)
def index():
    path = os.path.join(STATIC, 'index.html')
    if not os.path.exists(path):
        return HTMLResponse('<h1>缺少 web/static/index.html</h1>', status_code=500)
    return HTMLResponse(open(path, encoding='utf-8').read())


if os.path.isdir(STATIC):
    app.mount('/static', StaticFiles(directory=STATIC), name='static')


def main() -> int:
    ap = argparse.ArgumentParser(description='BOSS 求职助手 Web 界面')
    ap.add_argument('--host', default='127.0.0.1')
    ap.add_argument('--port', type=int, default=8765)
    ap.add_argument('--open', action='store_true', help='启动后自动打开浏览器')
    args = ap.parse_args()

    if args.open:
        threading.Timer(1.2, lambda: webbrowser.open(
            'http://%s:%d' % (args.host, args.port))).start()

    import uvicorn
    print('\n  BOSS 求职助手  →  http://%s:%d\n' % (args.host, args.port))
    uvicorn.run(app, host=args.host, port=args.port, log_level='warning')
    return 0


if __name__ == '__main__':
    sys.exit(main())