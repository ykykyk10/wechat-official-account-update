---
name: wechat-publish
description: "清言日报微信公众号自动发布工具 — QQ邮箱提取 → Gemini增强封面prompt → 智谱CogView生成封面图 → Playwright保存草稿至公众号"
version: 2.0.0
platforms: [linux]
---

# wechat-publish — 微信公众号自动发布

清言日报微信公众号自动发布项目。从 QQ 邮箱 IMAP 提取清言日报邮件，AI 生成封面图，通过 Playwright 自动化保存草稿至微信公众号。

## 核心流程

```
QQ邮箱 IMAP (QINGYAN_FOLDER)
    │
    ▼
email_extractor.py ─→ 提取最新邮件 → 标题 + 正文
    │                                            ┌─ Gemini 增强 prompt（可选）
    ▼                                            │
cover_generator.py ─→ AI 封面图 JPG ←─────────────┤
    │              └─ 渐变 fallback（AI 不可用时）    └─ CogView-3-Flash
    ▼
wechat_publisher.py ─→ Playwright 保存草稿至公众号
    ├─ 检查登录态 cookies → 过期则报错
    ├─ 填写标题
    ├─ 粘贴 HTML 正文
    ├─ 从正文选图 → 裁剪 → 确认封面
    └─ 保存为草稿 → 验证草稿存在
```

## 目录结构

```
wechat_publish/
├── src/                          # 核心源码（重要）
│   ├── config.py                 # 统一配置加载
│   ├── content_processor.py      # 标题/正文清洗 + HTML 构建
│   ├── cover_generator.py        # AI 封面生成
│   ├── email_extractor.py        # QQ 邮箱 IMAP 提取
│   └── wechat_publisher.py       # Playwright 发布主流程（1006 行）
├── scripts/                      # 入口脚本
│   ├── publish.py                # 统一发布入口
│   ├── publish_wrapper.sh        # 任务驱动包装（cron / no_agent 模式）
│   ├── wechat_auth_capture.py    # 扫码登录
│   ├── wechat_login.py           # 登录态健康检查
│   └── batch_qingyan_drafts.py   # 批量回填历史邮件
├── auth/                         # 运行时数据（gitignore 内容，保留目录）
│   ├── mp_weixin_auth.json       # cookies + localStorage（扫码生成）
│   ├── published.json            # 发布去重记录
│   └── covers/                   # 封面图缓存
├── docker/                       # Docker 构建
│   ├── Dockerfile                # python:3.12-slim + Playwright + 中文字体
│   └── entrypoint.sh             # Xvfb 启动脚本
├── docker-compose.yml
├── config.json                   # 邮箱凭据（已 gitignore）
├── config.example.json           # 配置模板
├── .env                          # API Key（已 gitignore）
├── .env.example                  # 环境变量模板
├── .gitignore                    # 忽略规则（2026-05-21 更新）
└── SKILL.md / README.md
```

## 环境变量

| 变量 | 说明 | Agent 获取方式 |
|------|------|--------------|
| `PROMPT_API_BASE_URL` | 封面 Prompt 生成 API 地址（OpenAI / Anthropic 格式） | 用户根据供应商配置 |
| `PROMPT_API_KEY` | 封面 Prompt 生成 API Key | 用户自行提供 |
| `PROMPT_MODEL` | 封面 Prompt 生成模型名 | 默认：gpt-4o-mini |
| `COVER_API_BASE_URL` | 封面图生成 API 地址（OpenAI 格式） | 用户根据供应商配置 |
| `COVER_API_KEY` | 封面图生成 API Key | 用户自行提供 |
| `COVER_MODEL` | 封面图生成模型名 | 默认：dall-e-3 |
| `COVER_SIZE` | 封面图尺寸 | 默认：1792x1024 |
| `SMTP_SERVER` | SMTP 地址（用于发送登录二维码邮件） | 见 README.md IMAP/SMTP 表格 |
| `SMTP_PORT` | SMTP 端口（465 SSL / 587 TLS） | 默认：465 |
| `ZHIPU_API_KEY` | 智谱AI API Key（CogView-3-Flash 封面生成） | ✅ 建议设置，否则渐变回退 |
| `GEMINI_API_KEY` | Google Gemini API Key（封面 prompt 增强，旧方案） | ❌ 可选，无则用模板 prompt |
| `EMAIL_ACCOUNT` | 邮箱地址（也可放 config.json） | ❌ 可被 config.json 替代 |
| `EMAIL_PASSWORD` | 邮箱 IMAP 授权码（也可放 config.json） | ❌ 可被 config.json 替代 |

**配置优先级：** 环境变量（大写） > config.json > 默认值

## 配置

### config.json

```json
{
  "EMAIL_ACCOUNT": "your_email@qq.com",
  "EMAIL_PASSWORD": "your_auth_code",
  "IMAP_SERVER": "imap.qq.com",
  "IMAP_PORT": 993,
  "SMTP_SERVER": "smtp.qq.com",
  "SMTP_PORT": 465,
  "QINGYAN_FOLDER": "your_qingyan_imap_folder"
}
```

> `SMTP_SERVER` 和 `SMTP_PORT` 用于发送登录二维码邮件（详见下文「首次使用：扫码登录」）。

### 如何获取 QINGYAN_FOLDER

推荐：将清言日报邮件拖到 QQ 邮箱「收件箱」，然后将 `QINGYAN_FOLDER` 设为 `"INBOX"`。这样最稳定。

### .env

```bash
ZHIPU_API_KEY=your_key_here            # 从 https://open.bigmodel.cn/ 获取
GEMINI_API_KEY=your_key_here           # 从 https://aistudio.google.com/ 获取（可选）
```

## 常用命令

```bash
cd /home/yangkun/.hermes/workspace-dev/wechat_publish

# ── 首次构建 ──
docker compose build

# ── 扫码登录（首次/过期，二维码发至邮箱） ──
sudo docker compose run --rm wechat-publisher python3 /app/scripts/wechat_auth_capture.py

# ── 检查登录态 ──
sudo docker compose run --rm wechat-publisher python3 /app/scripts/wechat_login.py

# ── 发布文章（完整流程） ──
sudo docker compose run --rm wechat-publisher python3 /app/scripts/publish.py

# ── 仅测试封面生成 ──
sudo docker compose run --rm wechat-publisher python3 /app/scripts/publish.py --cover-only

# ── 宿主机直接运行（需本地 Playwright） ──
python3 scripts/publish.py --headful

# ── 任务驱动模式（watchdog：成功静默，失败告警） ──
bash scripts/publish_wrapper.sh
bash scripts/publish_wrapper.sh --cover-only

# ── 批量回填历史邮件 ──
sudo docker compose run --rm wechat-publisher python3 /app/scripts/batch_qingyan_drafts.py
```

## 任务驱动发布（cron / no_agent）

`publish_wrapper.sh` 是 watchdog 模式的包装脚本，专门用于 cron 调度：

```
成功 → exit 0，无输出（空输出 = 不通知）
失败 → 输出错误详情（非空输出 = 触发飞书告警）
```

作为 no_agent cron job 的任务描述：

```bash
cronjob action=create \
  name="清言日报自动发布" \
  script=scripts/publish_wrapper.sh \
  schedule="0 8 * * *" \
  no_agent=True \
  workdir=/home/yangkun/.hermes/workspace-dev/wechat_publish
```

## 覆盖策略

### 封面生成链路

1. **Gemini 增强 prompt**（有 GEMINI_API_KEY）— Gemini 根据标题生成 100~200 字中文场景描述
2. **模板 prompt**（无 GEMINI_API_KEY）— 主题检测 + 关键词提取，拼接标准 prompt
3. **渐变 fallback**（无 ZHIPU_API_KEY）— 主题匹配色彩渐变 + 标题文字覆盖

**重要：** 外部 API 失败不会阻断发布流程，始终有回退方案。

### Fallback 数据流

```
Gemini 调用失败/超时 → 模板 prompt → CogView
CogView 调用失败/超时 → Pillow 绘制渐变封面
邮件 IMAP 失败 → 读取 qingyan_output/ 本地缓存
```

## 关键代码模式

### 外部 API 调用（直接 requests，不引入 SDK）

```python
resp = requests.post(
    f"{GEMINI_API_BASE}/{GEMINI_MODEL}:generateContent",
    headers={"Content-Type": "application/json", "X-Goog-Api-Key": api_key},
    json={...},
    timeout=15,
)
```

### 多级 fallback 防止阻断

```python
cover_path = generate_cover(subject, content_text=content_text)
if cover_path:
    logger.info("Cover generated: %s", cover_path)
else:
    logger.warning("Cover generation returned None, proceeding without cover")
# 后续步骤不依赖 cover_path
```

## 登录态管理

| 状态 | 检测方法 | 处理 |
|------|---------|------|
| HEALTHY | Playwright 访问首页 → dashboard 元素可见 | 正常发布 |
| EXPIRED | 被重定向到登录页 / cookie 不存在 | 重新扫码 |
| BLOCKED | 验证码 / 账号异常提示 | 手动处理微信后台 |

**扫码频率：** 微信登录态约 2 小时过期。建议 cron 发布前先检查登录态，或设置每 2 小时自动刷新。登录二维码会发送至你的邮箱，扫码登录全程无需显示器。

## .gitignore 规则（2026-05-21）

| 规则 | 覆盖内容 |
|------|---------|
| `auth/*` `!auth/.gitkeep` | 运行时数据（cookies、诊断截图、封面缓存）、保留目录结构 |
| `config.json` | 邮箱 IMAP 授权码 |
| `.env` | API Key |
| `docs/plans/` | 开发管线计划文档 |
| `tests/` | 单元测试 |
| `REVIEW_REPORT.md` `RE_REVIEW_RESULT.json` | Review 报告 |
| 各类 `debug_*.py`、`test_*.py`、`find_*.py` 等 | 一次性调试脚本 |
| `src/patch_publisher.py` | 临时修补版 |
| `qingyan_output/` | 邮件内容缓存 |

## 重要文件清单

| 文件 | 优先级 | 说明 |
|------|--------|------|
| `src/wechat_publisher.py` | P0 | 核心发布自动化（1006 行） |
| `src/cover_generator.py` | P0 | AI 封面生成 + 回退 |
| `src/email_extractor.py` | P0 | IMAP 邮件提取 |
| `src/content_processor.py` | P0 | 内容清洗 + HTML 构建 |
| `src/config.py` | P0 | 统一配置 |
| `scripts/publish.py` | P0 | 入口脚本 |
| `scripts/publish_wrapper.sh` | P1 | 任务驱动包装 |
| `scripts/wechat_auth_capture.py` | P1 | 扫码登录 |
| `scripts/wechat_login.py` | P1 | 登录检查 |
| `auth/mp_weixin_auth.json` | P1 | 登录态数据（运行时生成） |
| `config.json` | P1 | 邮箱凭据（需手动创建） |
| `auth/published.json` | P2 | 发布去重记录 |

## Pitfalls

1. **登录态 2 小时过期** — 微信 cookies 有效期短，长时间未运行后首次发布可能失败。发布前应运行 `wechat_login.py` 检查状态。
2. **QINGYAN_FOLDER 编码问题** — 中文文件夹名的 IMAP UTF-7 编码因邮箱语言设置不同而异。最稳定的方式是将清言日报邮件拖到「收件箱」，然后设为 `"INBOX"`。
3. **`sudo docker compose` 避免后台终端** — background 模式无 TTY，`sudo` 可能卡住。对 `publish_wrapper.sh` 这类 watchdog 脚本，使用 `no_agent=True` cron 模式（调度器直接 exec）可绕过此问题。
4. **封面缓存静默跳过** — `auth/covers/_cache_index.json` 中已缓存的标题不会重新生成封面。测试新封面代码时需清除对应缓存条目。
5. **Docker 首次构建需网络** — Playwright Chromium 下载需代理或稳定的网络环境。
6. **`logger.debug()` 默认 INFO 级别不可见** — 调试时需将日志级别设为 DEBUG。

## 发布去重

`auth/published.json` 记录已发布/已尝试的文章信息（subject + timestamp + status）。`wechat_publisher.py` 发布前会检查该记录，避免重复发布同一天的清言日报。
