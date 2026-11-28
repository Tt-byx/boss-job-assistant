# BOSS 求职助手（Web 界面 · MVP）

把原来「读 SKILL.md、逐阶段敲命令」的流程做成点按钮的本地网页。
**业务逻辑零改动** —— 每个按钮仍然是对现有 CLI 脚本的一次调用，产物仍然落在 `assets/<run>/`。

## 启动

双击项目根目录的 **`启动求职助手.bat`**，或在项目根目录执行：

```bash
python web/app.py --port 8765 --open
```

浏览器会打开 `http://127.0.0.1:8765`。

## 五个步骤

| # | 页面 | 作用 | 背后命令 |
|---|---|---|---|
| 1 | 简历 | 上传/选路径 → 解析成画像 | `pipeline.py <简历> --to parse` |
| 2 | 爬取 | 关键词 + 城市 → 抓岗位与 JD | `boss_post_interactive.py -m custom …` |
| 3 | 匹配 | 规则预筛 + LLM 逐岗分析 | `pipeline.py --from match --match-mode deep` |
| 4 | 招呼语 | 按 JD 逐岗生成 | `pipeline.py --from materials --force` |
| 5 | 投递 | 演练 / 真投 + 实时日志 | `deliver/apply.py` |

左上角可切换历史运行目录（`assets/2026-…/`），所有页面数据都跟随当前目录。

## 几个刻意的设计

- **长任务后台跑**：爬取/生成都是子进程，前端每 0.9 秒拉一次增量日志。
  页面刷新、切标签都不影响任务，回来继续看。
- **真投必须二次确认**：点「真投」会让你输入「确认投递」四个字，防止误点。
- **默认跳过已投岗位**：读 `state/apply_log.json`，已 `applied` 的不会重复发；
  要重投得走命令行加 `--resend`。
- **磁盘是唯一真源**：UI 不做业务判断，只读 `state/` `materials/` `deliver/`。

## 目录

```
web/
├── app.py        FastAPI 路由（每个接口 = 一条命令）
├── tasks.py      子进程任务管理 + 日志缓冲
├── runs.py       run 目录发现 + 产物读取
└── static/
    └── index.html  单页界面（无构建步骤）
```

## 依赖

```bash
pip install fastapi uvicorn python-multipart
```

（其余依赖见根目录 `requirements.txt`；浏览器用 Edge 或 Chrome，脚本会自动探测。）

## 已知边界（MVP）

- 任务状态只在内存里：**服务重启后运行中的任务会丢**（产物不受影响）。
- 招呼语目前只能「全部重新生成」，没有单条重生成 / 手工编辑。
- 简历图要手动填路径；可从 `/api/images` 列出的已有图片里挑。
- 验证码：Boss 弹验证码时脚本会暂停，需要你到浏览器里手动处理后任务才会继续。