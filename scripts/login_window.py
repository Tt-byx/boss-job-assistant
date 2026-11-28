#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""打开 Edge 到 BOSS 直聘并保持窗口，供用户扫码/登录。

窗口停留 duration 秒后自动关闭；登录态写入 assets/chrome_user_data。
"""
import os, sys, time, argparse

argparse_parser = argparse.ArgumentParser()
argparse_parser.add_argument('--minutes', type=float, default=10)
args = argparse_parser.parse_args()

# 从本文件位置反推项目根，避免把开发机的绝对路径写进仓库。
SKILL_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(SKILL_ROOT, 'scripts'))

from boss_crawler.config import co
from DrissionPage import WebPage

print('打开 BOSS 直聘首页（Edge）...', flush=True)
page = WebPage(chromium_options=co)
try:
    page.get('https://www.zhipin.com/')
    time.sleep(3)
    print('当前地址:', page.url, flush=True)
    print('请在 Edge 窗口里扫码登录。窗口会保持 %s 分钟。' % args.minutes, flush=True)
    deadline = time.time() + args.minutes * 60
    while time.time() < deadline:
        time.sleep(5)
    print('保持结束，关闭窗口。', flush=True)
finally:
    try:
        page.quit()
    except Exception:
        pass