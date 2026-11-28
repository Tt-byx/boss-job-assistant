#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""后台任务执行器：把 CLI 脚本当子进程跑，收集日志供前端轮询。

为什么不直接用 FastAPI 的 StreamingResponse：
爬取一次 20 分钟、生成 5 分钟，HTTP 连接挂那么久很容易被浏览器/代理掐断。
这里改成「子进程后台跑 + 内存日志缓冲 + 前端定时拉增量」，页面刷新也不丢任务。
"""
from __future__ import annotations

import os
import subprocess
import sys
import threading
import time
import uuid
from dataclasses import dataclass, field
from typing import Dict, List, Optional

SKILL_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
PYTHON = sys.executable


@dataclass
class Task:
    id: str
    name: str
    cmd: List[str]
    status: str = 'running'          # running | done | failed | canceled
    returncode: Optional[int] = None
    logs: List[str] = field(default_factory=list)
    started_at: float = field(default_factory=time.time)
    finished_at: Optional[float] = None
    error: str = ''

    def snapshot(self, since: int = 0) -> Dict:
        return {
            'id': self.id,
            'name': self.name,
            'status': self.status,
            'returncode': self.returncode,
            'logs': self.logs[since:],
            'log_total': len(self.logs),
            'elapsed': round((self.finished_at or time.time()) - self.started_at, 1),
            'error': self.error,
            'cmd': ' '.join(self.cmd),
        }


class TaskManager:
    """进程内单例。MVP 单用户、单机，不做持久化 —— 服务重启任务即丢，可接受。"""

    def __init__(self) -> None:
        self._tasks: Dict[str, Task] = {}
        self._lock = threading.Lock()
        self._procs: Dict[str, subprocess.Popen] = {}

    def start(self, name: str, cmd: List[str], cwd: Optional[str] = None) -> str:
        task = Task(id=uuid.uuid4().hex[:12], name=name, cmd=cmd)
        with self._lock:
            self._tasks[task.id] = task

        env = dict(os.environ)
        env['PYTHONIOENCODING'] = 'utf-8'
        env['PYTHONUNBUFFERED'] = '1'

        def _run() -> None:
            try:
                proc = subprocess.Popen(
                    cmd,
                    cwd=cwd or SKILL_ROOT,
                    stdout=subprocess.PIPE,
                    stderr=subprocess.STDOUT,
                    text=True,
                    encoding='utf-8',
                    errors='replace',
                    bufsize=1,
                    env=env,
                )
                with self._lock:
                    self._procs[task.id] = proc
                assert proc.stdout is not None
                for line in proc.stdout:
                    with self._lock:
                        task.logs.append(line.rstrip('\n'))
                code = proc.wait()
                with self._lock:
                    task.returncode = code
                    # 用户点了停止就别再把状态改回 failed —— 取消是预期结果，不是故障
                    if task.status != 'canceled':
                        task.status = 'done' if code == 0 else 'failed'
                    task.finished_at = time.time()
            except Exception as exc:                      # noqa: BLE001
                with self._lock:
                    task.status = 'failed'
                    task.error = str(exc)
                    task.finished_at = time.time()

        threading.Thread(target=_run, daemon=True).start()
        return task.id

    def get(self, task_id: str, since: int = 0) -> Optional[Dict]:
        with self._lock:
            task = self._tasks.get(task_id)
            if not task:
                return None
            return task.snapshot(since)

    def cancel(self, task_id: str) -> bool:
        """停止任务。只终止这个 Python 子进程，不杀浏览器 —— 浏览器是独立进程，
        留着能让用户继续看页面，下一次脚本也能通过 9222 端口接管。"""
        with self._lock:
            proc = self._procs.get(task_id)
            task = self._tasks.get(task_id)
            if not proc or not task or task.status != 'running':
                return False
        try:
            proc.terminate()
        except Exception:                                 # noqa: BLE001
            return False
        with self._lock:
            task.status = 'canceled'
            task.finished_at = time.time()
            task.logs.append('—— 用户手动停止（已爬到的数据保留在 assets/post_data）——')
        return True

    def running_tasks(self) -> List[Dict]:
        with self._lock:
            return [t.snapshot(0) for t in self._tasks.values() if t.status == 'running']

    def latest(self) -> List[Dict]:
        with self._lock:
            ordered = sorted(self._tasks.values(), key=lambda t: t.started_at, reverse=True)
            return [t.snapshot(0) for t in ordered[:10]]


manager = TaskManager()