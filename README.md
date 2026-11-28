# BOSS 求职助手

BOSS 直聘求职自动化：**爬岗位 → 读 JD → 结合简历打分 → 逐岗生成个性化招呼语 → 自动投递**，
带一个可点按钮的本地 Web 界面。

> **本项目改造自 [zhansan379/boss-crawler-skill](https://github.com/zhansan379/boss-crawler-skill)**（MIT）。
> 上游是一套 Claude Code Skill（靠读 `SKILL.md` 逐阶段驱动命令行）。本仓库在它的基础上做了
> 三件事：**加 Web 界面**、**适配 Edge 浏览器**、**修投递链路与招呼语生成**。
> 上游文档备份在 [`docs/upstream-README.md`](docs/upstream-README.md)。

---

## 相对上游的改动

### 1. 新增 Web 界面（替代「必须靠 AI agent 驱动」）

原来跑一轮要：读 `SKILL.md` → 确认路径 → 逐阶段敲 9 条命令 → 每阶段读产物判下一步。
现在：双击 `启动求职助手.bat`，打开 `http://127.0.0.1:8765`，五个步骤点按钮。

| 页面 | 背后仍然是 |
|---|---|
| 简历解析 | `pipeline.py <简历> --to parse` |
| 爬取岗位 | `boss_post_interactive.py -m custom …` |
| 关键词匹配 | `pipeline.py --from match --match-mode quick` |
| 招呼语 | `pipeline.py --from materials --force` |
| 投递 | `deliver/apply.py` |

**业务逻辑零改动**：界面只负责组织命令与展示产物，产物仍落在 `assets/<run>/`。
命令行用法完全保留，可随时回退。

- `web/app.py` — FastAPI 路由（每个接口 = 一条 CLI 命令）
- `web/tasks.py` — 子进程任务管理 + 日志缓冲（长任务后台跑，关页面不中断）
- `web/runs.py` — run 目录发现与产物读取（磁盘是唯一真源）
- `web/static/index.html` — 单页界面，无构建步骤

### 2. 浏览器适配 Edge

原项目自动探测时优先 Chrome。改为 **Edge 优先**，并支持 `BROWSER_PATH` / `CHROME_PATH`
环境变量覆盖：

- `scripts/browser_finder.py` — 探测顺序改为 环境变量 → 注册表（Edge 优先）→ PATH → 常见目录
- `scripts/boss_crawler/config.py` — 爬虫使用的 `ChromiumOptions` 也走同一套探测

### 3. 修投递链路（Boss 页面改版导致的 3 个 bug）

上游版本在 2026-11 的 Boss 页面上会 100% 失败（报 `no_chat`）。实测定位并修复：

| 问题 | 根因 | 修复 |
|---|---|---|
| 点「继续沟通」后卡死 | 新版跳转到 `/web/geek/chat` 消息列表页，不直接开聊天窗 | 新增 `_open_chat_conversation()`，按 HR 姓名/公司名点开会话 |
| 招呼语「输入未落地 0 字」 | 回读用 `innerText`，元素不可见时恒返回空 | 改用 `textContent` |
| 同上（第二层） | `querySelector('#chat-input, [contenteditable], textarea')` 按**文档顺序**命中页面上更早的其它可达编辑区 | 改为精确取 `#chat-input` |
| 发送校验可能误判并重复发送 | `_read_chat_record` 找的 `chat-message-list` 不存在 | 改为真实容器 `.chat-record` |

### 4. 投递安全加固

- **跳过已投递岗位**：`apply.py` 读 `state/apply_log.json`，已 `applied` 的默认跳过（`--resend` 才重投）。
  不做这层，重跑会把同一条招呼语再发一遍。
- **投递日志累积**：原来每次投递覆盖 `apply_log.json`，丢历史 → 防重复失效。改为按 link 合并。
- **`--keep-open`**：投递结束不关浏览器，方便看现场/手动接手。
- **Web 端二次确认**：真投需手输「确认投递」四个字。

### 5. 招呼语生成重写（`scripts/prompts/greeting.st`）

上游版会对所有岗位端出同一个最亮眼的项目。重写为 **JD 驱动**：

- **JD 全文注入**（8000 字，`===== JD 开始/结束 =====` 明确边界），不再截断到 1500 字
- **逐条回应**：JD 说的技术、业务场景、软素质（兴趣 / 时间管理 / 逻辑思维 / 学习能力 / 沟通）都要对上
- **硬技能必须有简历证据，软素质可以直接认领**，但不许编造项目与指标
- **项目要跟着 JD 换**：纯后端 JD 讲高并发抢奖系统，Agent/RAG JD 才讲 AI 导览 Agent
- **强制自检**：「把这条话术发给另一个不相干的岗位还成立吗？成立就重写」
- 前 15 字必须是「学校全称 + 本科」（BOSS 未读列表只显示前 15 字），**禁止出现年级/届别字样**

---

## 快速开始

### 环境

- Windows + Python 3.10+（开发验证于 3.13）
- 本机已安装 **Edge** 或 Chrome
- 一个 OpenAI 兼容的大模型端点（用于简历解析、招呼语生成）

### 安装

```bash
git clone <this-repo>
cd <this-repo>
pip install -r requirements.txt
pip install fastapi uvicorn python-multipart
```

### 配置模型（三选一）

**方式 A：`.env` 文件（推荐，最省事，也不会进仓库）**

```bash
cp .env.example .env
# 编辑 .env，填 LLM_BASE_URL / LLM_API_KEY / LLM_MODEL / LLM_PROTOCOL
```

**方式 B：JSON 配置文件**（需要给不同阶段配不同模型时用）

```bash
cp assets/llm_config.example.json assets/llm_config.json
```

**方式 C：系统环境变量**（CI 或临时切换，不落盘）

优先级：**命令行参数 > 系统环境变量 > `.env` > `assets/llm_config.json` > 内置默认**。
`llm_check.py` 会打印每个字段的实际来源（`env:` / `dotenv:` / `file` / `cli`），
「配了却没生效」先看那个来源标注。

验证连通：

```bash
python scripts/utils/llm_check.py
```

### 开发环境 / 发布环境分离

真实配置只留在本机，仓库里只有模板 —— 克隆下来的人看不到你的任何个人信息：

| 文件 | 是否入库 | 用途 |
|---|---|---|
| `.env.example` | ✅ 入库 | 环境变量模板，值全是占位符 |
| `.env` / `.env.dev` / `.env.prod` | ❌ 忽略 | 你本机的真实端点与密钥 |
| `assets/llm_config.example.json` | ✅ 入库 | JSON 配置模板 |
| `assets/llm_config.json` | ❌ 忽略 | 你本机的真实配置 |
| `.release_denylist.example` | ✅ 入库 | 自定义敏感词表模板 |
| `.release_denylist` | ❌ 忽略 | 你的真实姓名 / 学校等 |

按环境切换：设置 `APP_ENV` 后优先读 `.env.<APP_ENV>`，没有该文件则回落到 `.env`。

```powershell
$env:APP_ENV="prod"     # PowerShell
```

```bat
set APP_ENV=prod        :: cmd
```

**发布前必跑一次：**

```bash
python scripts/release_check.py
```

它扫 `git ls-files` 里每个文本文件，检查 sk- 密钥、GitHub 令牌、AWS key、私钥块、
手机号、身份证号、邮箱、本机绝对路径、`assets/` 误跟踪、超大二进制，以及
`.release_denylist` 里的自定义词。有 BLOCK 级问题退出码为 1。

**装成提交前钩子（推荐，每个克隆跑一次）：**

```bash
git config core.hooksPath .githooks
```

之后每次 `git commit` 自动扫暂存区，命中就拦下；确认是误报可用 `git commit --no-verify` 绕过。

### 启动

双击 **`启动求职助手.bat`**，或：

```bash
python web/app.py --port 8765 --open
```

浏览器打开 `http://127.0.0.1:8765`，按界面上的 1→5 步走。

### 命令行仍可用

```bash
# 一轮完整流程（停在「材料已生成」，不会投递）
python scripts/pipeline.py "D:\简历\我的简历.docx" --to render

# 投递（不加 --yes 只演练）
python scripts/deliver/apply.py assets/<run> --yes --image "简历图.png" --keep-open

# 双图模式：后端岗发后端图、AI 岗发 AI 图（按职位自动选）
python scripts/deliver/apply.py assets/<run> --yes --image-backend 后端.png --image-ai AI.png --keep-open
```

---

## 目录结构

```
├── web/                     ← 新增：Web 界面
│   ├── app.py               FastAPI 路由
│   ├── tasks.py             子进程任务管理
│   ├── runs.py              产物读取
│   ├── static/index.html    单页界面
│   └── README.md
├── scripts/                 核心脚本（上游 + 修复）
│   ├── pipeline.py          9 阶段驱动
│   ├── boss_crawler/        爬虫（Edge 适配在此）
│   ├── resume_matcher/      匹配 / 投递（投递修复在此）
│   ├── stages/              各阶段入口
│   ├── prompts/             提示词模板（greeting.st 已重写）
│   └── deliver/             apply.py / render_images.py
├── assets/                  运行产物（不入库，见 .gitignore）
│   └── <时间戳>/            state/ materials/ deliver/
├── docs/                    文档（upstream-README.md 为上游原文）
├── references/              阶段参考与参数表
├── tests/                   单元测试
└── 启动求职助手.bat
```

---

## 隐私与安全

**仓库里有什么、没有什么**

- ✅ 只有代码、文档、配置模板
- ❌ 没有简历原文、真实姓名 / 电话 / 邮箱、Boss 登录态、爬取数据、API key

**已被 `.gitignore` 排除的路径**

| 路径 | 内容 |
|---|---|
| `assets/*`（仅两个模板例外） | 简历、运行产物、爬取数据、真实 LLM 配置 |
| `assets/chrome_user_data/` | 浏览器 profile（含 Boss 登录态），删掉要重新扫码 |
| `.env*`（仅 `.env.example` 例外） | 环境变量与密钥 |
| `.release_denylist` | 你的真实姓名等敏感词 |
| `showcv_profile/` / `showcv-resume.json` | 简历编辑器数据 |

**三道防线**

1. `.gitignore` 挡住已知路径
2. `python scripts/release_check.py` 扫文件内容（姓名、手机号、邮箱、密钥、本机绝对路径）
3. `git config core.hooksPath .githooks` 把第 2 条装成提交前钩子，每次 `git commit` 自动执行

**运行时**

- Web 界面只监听 `127.0.0.1`，不要改成 `0.0.0.0`（那会把投递界面暴露到局域网）
- `state/apply_log.json` 含 HR 姓名和岗位链接，属于运行产物，同样落在 `assets/` 下不入库

---

## 已知限制

- Web 界面已有：五步流程、实时日志、演练/真投、历史 run 切换、匹配报告跳转
- **Web 匹配固定走关键词模式**（`quick`，纯规则 6 维打分、零 token、秒级）；深度模式（逐岗调模型）只在命令行 `--match-mode deep`
- **Web 投递支持两版简历图**（后端版 / AI 版），按岗位职位自动二选一；每岗定制图（`render` 阶段）只在命令行
- **招呼语可变项可在 Web 端设置**：字数范围、语气、额外强调；写进 `state/greeting_options.json`
- **岗位数据按爬取批次隔离**：每次爬取写 `assets/post_data/{custom,company}/<时间戳>/`，匹配只读最新批次，中途停止的批次也能直接拿去匹配
- 尚未做：单条招呼语重生成 / 在线编辑、打包 exe、定时任务
- 任务状态只在内存：服务重启后运行中的任务记录会丢（产物不受影响）
- Boss 弹验证码时脚本会暂停，需手动到浏览器处理后任务才继续

---

## 免责声明

本项目仅供个人求职使用与技术研究，不得用于商业转售或对目标网站造成不合理负担。
使用前请自行确认符合 BOSS 直聘的用户协议与所在地法律法规；**自动投递产生的后果由使用者自负**。
仓库内不含任何真实简历、联系方式或登录凭据。

## License

MIT（继承自上游 [zhansan379/boss-crawler-skill](https://github.com/zhansan379/boss-crawler-skill)）