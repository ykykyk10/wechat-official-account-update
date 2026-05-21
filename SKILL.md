---
name: wechat-publish
description: "清言日报微信公众号自动发布工具 — QQ邮箱提取 → Gemini增强封面prompt → 智谱CogView生成封面图 → Playwright保存草稿至公众号"
version: 1.0.0
platforms: [linux]
---

# wechat-publish — 微信公众号自动发布

清言日报微信公众号自动发布项目。从 QQ 邮箱提取「清言日报」邮件，生成封面图，通过 Playwright 自动化保存草稿至微信公众号。

## 核心流程

```
QQ邮箱 IMAP 提取 → 标题/正文清洗
    │
    ▼
Gemini (gemini-3.1-flash-lite) → 精美中文封面 prompt (可选，需 GEMINI_API_KEY)
    │ 失败时回退到主题模板
    ▼
智谱 CogView-3-Flash → 封面图 JPG
    │ 失败时回退到渐变 fallback
    ▼
Playwright: 登录 → 填写标题 → 粘贴正文 → 上传封面 → 保存为草稿 → 验证
```

## 环境变量

| 变量 | 说明 | 是否必需 |
|------|------|---------|
| `ZHIPU_API_KEY` | 智谱AI API Key（封面图生成） | ✅ 必需 |
| `GEMINI_API_KEY` | Google Gemini API Key（封面 prompt 增强，无则走模板回退） | ❌ 可选 |
| `AUTHOR_NAME` | 原创声明作者名（已废弃，代码中已移除） | ❌ |

## 目录结构

```
wechat_publish/
├── src/                    # 核心源码
│   ├── __init__.py
│   ├── config.py           # 统一配置加载（config.json + env）
│   ├── content_processor.py # 标题/正文清洗 + HTML 构建
│   ├── cover_generator.py  # 封面生成（Gemini prompt + CogView + 渐变fallback）
│   ├── email_extractor.py  # QQ邮箱IMAP提取
│   └── wechat_publisher.py # Playwright 发布主流程
├── scripts/                # 入口脚本
│   ├── publish.py              # 统一发布入口（推荐使用）
│   ├── publish_wrapper.sh      # 任务驱动发布包装脚本（cron / no_agent 模式）
│   ├── wechat_auth_capture.py  # 扫码登录捕获
│   └── wechat_login.py         # Session 健康检查
├── auth/                   # 登录态 / 数据（.gitignore）
│   ├── mp_weixin_auth.json      # cookies + localStorage
│   ├── covers/                  # 封面图缓存
│   └── diagnostic_*.png         # 异常诊断截图
├── docker/                 # Docker 构建
│   ├── Dockerfile
│   └── entrypoint.sh
├── qingyan_output/         # 邮件内容缓存
├── docker-compose.yml
├── config.json             # 邮箱凭据（.gitignore）
├── .env                    # API Key（.gitignore）
└── README.md
```

## 常用命令

```bash
cd /home/yangkun/.hermes/workspace-dev/wechat_publish

# 构建镜像
docker compose build

# 发布（Docker 内）
docker compose run --rm wechat-publisher python3 /app/scripts/publish.py

# 仅生成封面（无需浏览器）
docker compose run --rm wechat-publisher python3 /app/scripts/publish.py --cover-only

# 宿主机直接运行（需 Playwright + 显示器）
python3 scripts/publish.py --headful

# 宿主机封面测试
python3 scripts/publish.py --cover-only

# 检查登录态
docker compose run --rm wechat-publisher python3 /app/scripts/wechat_login.py

# 扫码登录（首次或过期）
docker compose run --rm wechat-publisher python3 /app/scripts/wechat_auth_capture.py

# 任务驱动发布（watchdog 模式：成功静默，失败告警）
bash scripts/publish_wrapper.sh

# 仅测试封面（wrapper 模式）
bash scripts/publish_wrapper.sh --cover-only

# 作为 cron job（no_agent=True）调度
# cronjob action=create script=scripts/publish_wrapper.sh schedule="0 8 * * *" no_agent=True
```

## 封面生成详解

`src/cover_generator.py` 中的 `_build_prompt()` 调用链路：

```
_build_prompt(title, content_text, theme)
    │
    ├─ _generate_gemini_prompt()  ← GEMINI_API_KEY
    │   │  POST gemini-3.1-flash-lite:generateContent
    │   │  超时15s → return None
    │   │
    │   └─ 成功 → 返回 100-200 字中文 prompt → 传给 CogView
    │
    └─ 失败/无 Key → 模板拼接（主题风格 + 关键词）→ 传给 CogView
```

## 关键代码模式

### 封面 Generator（通用外部 AI API 调用模式）

```python
# 直接用 requests 调 REST API（不引入 SDK）
resp = requests.post(
    f"{GEMINI_API_BASE}/{GEMINI_MODEL}:generateContent",
    headers={
        "Content-Type": "application/json",
        "X-Goog-Api-Key": api_key,  # 不要放 URL 参数
    },
    json={...},
    timeout=15,
)
```

### 多级 fallback 策略

所有外部依赖都有 fallback：
- Gemini prompt → 模板 prompt → ✗
- CogView AI 封面 → 渐变 fallback → ✗
- 永远不因外部 API 失败而阻断发布流程

## 配置

### config.json
```json
{
  "EMAIL_ACCOUNT": "your_email@qq.com",
  "EMAIL_PASSWORD": "your_auth_code",
  "IMAP_SERVER": "imap.qq.com",
  "IMAP_PORT": 993
}
```

### .env
```
ZHIPU_API_KEY=your_key_here
GEMINI_API_KEY=your_key_here  # 可选
```

## Gitee 远程仓库

```bash
# 远端地址
git remote add origin https://gitee.com/ykykyk10/wechat_publish.git

# 分支命名规范
develop_YYYYMMDD_HHMMSS

# Tag 命名规范
功能英文缩写小写连字符（如 gemini-cover-prompt）
```
