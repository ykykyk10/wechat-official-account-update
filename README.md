# 微信公众号自动发布工具

从 QQ 邮箱提取「清言日报」邮件，AI 生成封面图，通过 Playwright 自动化保存草稿至微信公众号。

## 数据流

```
QQ邮箱 (IMAP)
  │  └─ QINGYAN_FOLDER 指定的文件夹
  ▼
email_extractor.py ─── 提取最新邮件 → 标题 + 正文
  │
  ▼
content_processor.py ── 标题清洗 · 正文清洗 · HTML 构建
  │
  ▼
cover_generator.py ──── AI 封面图
  │   ├─ Gemini (gemini-3.1-flash-lite) → 精美中文封面 prompt（可选）
  │   ├─ 智谱 CogView-3-Flash → 封面图 JPG（需 ZHIPU_API_KEY）
  │   └─ 渐变 fallback（AI 不可用时）
  │
  ▼
wechat_publisher.py ─── Playwright 自动化
      ├─ 用 cookies 免登录进入 mp.weixin.qq.com
      ├─ 填写标题
      ├─ 粘贴 HTML 正文
      ├─ 上传封面（从正文选图 → 裁剪 → 确认）
      └─ 保存为草稿 → 验证草稿存在
```

## 目录结构

```
wechat_publish/
│
├── src/                          # 核心源码包（重要）
│   ├── config.py                 # 统一配置加载（config.json + 环境变量）
│   ├── content_processor.py      # 标题/正文清洗 + HTML 构建
│   ├── cover_generator.py        # AI 封面生成（CogView + Gemini prompt + 渐变回退）
│   ├── email_extractor.py        # QQ 邮箱 IMAP 邮件提取
│   └── wechat_publisher.py       # Playwright 发布主流程（1000+ 行核心逻辑）
│
├── scripts/                      # 入口脚本
│   ├── publish.py                # 统一发布入口（推荐）
│   ├── publish_wrapper.sh        # 任务驱动包装脚本（cron / no_agent 模式）
│   ├── wechat_auth_capture.py    # 扫码登录 → 保存 cookies
│   ├── wechat_login.py           # 登录态健康检查（HEALTHY / EXPIRED / BLOCKED）
│   ├── batch_qingyan_drafts.py   # 批量回填历史邮件到草稿箱
│   ├── qingyan_daily.py          # [旧] 邮件提取（过渡期）
│   └── wechat_qingyan_publish.py # [旧] 单文件发布脚本（过渡期）
│
├── auth/                         # 运行时数据（自动生成，已 gitignore 内容）
│   ├── mp_weixin_auth.json       # Playwright cookies + localStorage（扫码登录后生成）
│   ├── published.json            # 发布去重记录
│   ├── covers/                   # 封面图缓存（自动清理旧文件）
│   └── diagnostic_*.png          # 异常诊断截图
│
├── docker/                       # Docker 构建上下文
│   ├── Dockerfile                # python:3.12-slim + Playwright Chromium + 中文字体
│   └── entrypoint.sh             # 启动 Xvfb 虚拟显示器后执行命令
│
├── docker-compose.yml            # Docker Compose 配置
├── config.json                   # 邮箱凭据（已 gitignore，需手动创建）
├── config.example.json           # config.json 模板
├── .env                          # API Key 环境变量（已 gitignore）
├── .env.example                  # .env 模板
├── pyproject.toml                # pytest 配置
│
└── README.md / SKILL.md          # 本文档
```

## 配置指南

### 邮箱配置（IMAP + SMTP）

本项目需要邮箱来：① 提取「清言日报」邮件（IMAP）② 发送登录二维码（SMTP）。

支持任意 IMAP/SMTP 邮箱。以下为常见邮箱的配置：

| 邮箱 | IMAP 地址 | IMAP 端口 | SMTP 地址 | SMTP 端口 |
|------|-----------|-----------|-----------|-----------|
| QQ邮箱 | imap.qq.com | 993 | smtp.qq.com | 465 |
| Gmail | imap.gmail.com | 993 | smtp.gmail.com | 587 |
| Outlook | outlook.office365.com | 993 | smtp.office365.com | 587 |
| 163邮箱 | imap.163.com | 993 | smtp.163.com | 465 |

**EMAIL_PASSWORD 获取方式：**
- QQ邮箱：设置 → 账户 → POP3/IMAP/SMTP服务 → 生成授权码
- Gmail：设置 → 转发和POP/IMAP → 启用IMAP + Google账号 → 安全 → 应用专用密码
- Outlook：设置 → 邮件 → 同步邮件 → POP和IMAP → 启用IMAP
- 163邮箱：设置 → POP3/SMTP/IMAP → 开启IMAP/SMTP → 新增授权码

### AI 封面生成（可选）

封面生成分为两步：① 生成封面 Prompt（文字描述）② 根据 Prompt 生成封面图片。

#### Step A: 生成封面 Prompt（三选一）

**方案 1：OpenAI 兼容格式（推荐）**
支持 OpenAI、OpenRouter、Groq、DeepSeek、Together AI 等。
```env
PROMPT_API_BASE_URL=https://api.openai.com/v1
PROMPT_API_KEY=sk-your-key-here
PROMPT_MODEL=gpt-4o-mini
```

**方案 2：Anthropic 格式**
支持 Claude 系列模型。
```env
PROMPT_API_BASE_URL=https://api.anthropic.com/v1
PROMPT_API_KEY=sk-ant-your-key-here
PROMPT_MODEL=claude-3-haiku-20240307
```

**方案 3：Google Gemini（旧方案，向下兼容）**
获取路径：https://aistudio.google.com/ → API Keys
```env
GEMINI_API_KEY=your_gemini_key_here
```

优先级：OpenAI → Anthropic → Gemini → 模板（都不设置时使用内置模板）

#### Step B: 生成封面图片（三选一）

**方案 1：OpenAI 兼容格式（推荐）**
支持 OpenAI DALL-E 3、OpenRouter 等图像生成 API。
```env
COVER_API_BASE_URL=https://api.openai.com/v1
COVER_API_KEY=sk-your-key-here
COVER_MODEL=dall-e-3
COVER_SIZE=1792x1024
```

**方案 2：智谱 CogView（旧方案，向下兼容）**
获取路径：https://open.bigmodel.cn/ → API Keys
```env
ZHIPU_API_KEY=your_zhipu_key_here
```

**方案 3：都不设置**
自动使用渐变 fallback 封面（纯色渐变 + 标题文字）。

### 3. Docker 镜像构建

首次使用需构建 Docker 镜像（含 Playwright Chromium + 中文字体）：

```bash
cd /home/yangkun/.hermes/workspace-dev/wechat_publish
docker compose build
```

构建时间约 3~5 分钟，后续只需在有变更时重构建。

### 2. 首次使用：扫码登录（自动发邮件）

首次使用需要扫码登录微信公众号后台。登录二维码会自动发送到你的邮箱：

```bash
docker compose run --rm wechat-publisher python3 /app/scripts/wechat_auth_capture.py
```

流程说明：
1. 运行命令后，系统以 headless 模式打开浏览器
2. 自动截取登录二维码，**通过 SMTP 发送到你的邮箱**（即 .env 中设置的 EMAIL_ACCOUNT）
3. 终端显示：`✅ 二维码已发送至 your@email.com，请用微信扫描登录`
4. 查收邮件，用**微信**扫描二维码
5. 扫码成功后，登录态自动保存（auth/mp_weixin_auth.json），后续无需重复登录
6. 二维码有效期为 **6 分钟**，超时会发送超时通知邮件

### 5. 检查登录态

```bash
sudo docker compose run --rm wechat-publisher python3 /app/scripts/wechat_login.py
```

返回三种状态：
- **HEALTHY** ✅ — 登录态有效，可正常发布
- **EXPIRED** ⏰ — 登录态已过期，需重新扫码
- **BLOCKED** 🚫 — 账号被风控拦截（需手动处理）

## 使用指南

### 发布文章（完整流程）

```bash
# Docker 环境（默认 headless，Xvfb 虚拟显示器）
sudo docker compose run --rm wechat-publisher python3 /app/scripts/publish.py

# 宿主机直接运行（需要本地有 Playwright + 显示器）
python3 scripts/publish.py --headful

# 仅测试封面生成（跳过浏览器操作）
python3 scripts/publish.py --cover-only
```

### 任务驱动发布（cron / 自动化）

项目提供了 watchdog 模式的包装脚本 `publish_wrapper.sh`，适合作为 cron 任务：

```bash
# 手动调用
bash scripts/publish_wrapper.sh

# 仅测试封面
bash scripts/publish_wrapper.sh --cover-only
```

**watchdog 模式行为：**
- 发布成功 → 静默退出（`exit 0`，无输出）
- 发布失败 → 输出错误详情 + 非零退出码

**作为 no_agent cron job：**
```bash
cronjob action=create \
  name="清言日报自动发布" \
  script=scripts/publish_wrapper.sh \
  schedule="0 8 * * *" \
  no_agent=True \
  workdir=/home/yangkun/.hermes/workspace-dev/wechat_publish
```

### 批量回填历史邮件

```bash
sudo docker compose run --rm wechat-publisher python3 /app/scripts/batch_qingyan_drafts.py
```
按时间顺序将历史清言日报逐一保存到草稿箱（每篇间隔 8 秒）。

## 重要文件说明

| 文件 | 重要性 | 说明 |
|------|--------|------|
| `src/wechat_publisher.py` | ⭐⭐⭐ | 核心发布逻辑 ~1006 行：Playwright 全流程自动化 |
| `src/cover_generator.py` | ⭐⭐⭐ | 封面生成：Gemini prompt → CogView AI → 渐变回退 |
| `src/email_extractor.py` | ⭐⭐⭐ | IMAP 邮件提取 + 本地 fallback |
| `src/content_processor.py` | ⭐⭐⭐ | 标题清洗、正文清理、HTML 发布格式化 |
| `src/config.py` | ⭐⭐⭐ | 配置加载：环境变量 > config.json > 默认值 |
| `scripts/publish.py` | ⭐⭐⭐ | 统一入口脚本 |
| `scripts/publish_wrapper.sh` | ⭐⭐ | 任务驱动包装（cron 模式） |
| `scripts/wechat_auth_capture.py` | ⭐⭐ | 扫码登录工具 |
| `scripts/wechat_login.py` | ⭐⭐ | 登录态健康检查 |
| `docker-compose.yml` | ⭐⭐ | Docker 编排 |
| `config.json` | ⭐⭐ | 邮箱凭据（需手动创建） |
| `.env` | ⭐ | API Keys |
| `auth/mp_weixin_auth.json` | ⭐⭐ | Playwright 登录态（扫码后自动生成） |
| `auth/published.json` | ⭐ | 发布去重记录（自动维护） |

## auth/ 文件夹详解

`auth/` 目录是运行时的数据和状态存储，**内容已被 gitignore**，但目录结构通过 `.gitkeep` 保留在仓库中：

| 文件/目录 | 类型 | 生成方式 | 说明 |
|-----------|------|---------|------|
| `mp_weixin_auth.json` | 自动 | `wechat_auth_capture.py` 扫码 | Playwright storage_state（cookies + localStorage），有效期约 2 小时 |
| `published.json` | 自动 | 发布脚本写入 | 已发布/已尝试的文章去重记录 |
| `covers/` | 自动 | `cover_generator.py` 生成 | AI 封面图缓存，自动清理旧文件 |
| `diagnostic_*.png` | 自动 | 发布脚本异常时写入 | Playwright 异常诊断截图，包含微信后台页面状态 |
| `qrcode.png` | 临时 | 扫码登录时 | 登录二维码截图（每次覆盖） |

## 关于 .gitignore

当前忽略规则一览（2026-05-21）：

| 忽略项 | 原因 |
|--------|------|
| `auth/*` | 运行时数据 + cookies + 诊断截图 |
| `config.json` | 邮箱凭据（IMAP 授权码） |
| `.env` | API Key |
| `docs/plans/` | 开发管线计划文档 |
| `tests/` | 单元测试（不在生产环境运行） |
| `REVIEW_REPORT.md` | Review 审查报告 |
| `RE_REVIEW_RESULT.json` | Review 结果 JSON |
| `scripts/debug_*.py` 等 | 一次性调试工具 |
| `src/patch_publisher.py` | 临时修补版本 |
| `qingyan_output/` | 邮件内容缓存 |

## 环境要求

- **Docker** — 推荐运行方式，所有依赖封装在容器内
- **Python 3.12+** — 宿主机直接运行需安装 Playwright + Pillow + requests
- **sudo** — Docker 命令需要（已配置 NOPASSWD）
- **微信公众平台账号** — 需已注册的公众号，且有「草稿箱」功能权限

## 环境变量优先级

配置值搜索顺序：**环境变量（大写） > config.json > 默认值**

例如：`EMAIL_ACCOUNT` 会依次检查 `os.environ["EMAIL_ACCOUNT"]` → `config.json["EMAIL_ACCOUNT"]` → 无默认值。

## 问题排查

### 发布失败常见原因

1. **登录态过期** → 运行 `wechat_login.py` 检查，若 `EXPIRED` 则重新扫码
2. **imap.qq.com 连接失败** → 检查 config.json 中的 IMAP 授权码是否正确
3. **找不到清言日报邮件** → 检查 QINGYAN_FOLDER 配置是否正确（推荐改为 `"INBOX"`）
4. **封面生成失败** → 检查 ZHIPU_API_KEY 是否有效（渐变 fallback 会自动兜底）
5. **Docker 构建失败** → 检查网络（需下载 Playwright Chromium，建议代理）
