# 微信公众号自动发布工具

清言日报微信公众号自动发布工具 — 从 QQ 邮箱提取「清言日报」邮件，生成封面图，经由 Playwright 自动化保存草稿至微信公众号。

## 功能

- 📧 **邮件提取** — QQ 邮箱 IMAP 自动提取最新清言日报邮件
- 🎨 **封面生成** — AI 封面图（智谱 CogView-3-Flash），Gemini 增强 prompt 更贴合文章内容
- 🖥️ **Playwright 自动化** — 登录、填写标题/正文、上传封面、保存草稿
- 🐳 **Docker 部署** — 容器化运行，Xvfb 虚拟显示器

## 快速开始

### 配置

```bash
# 1. 创建配置文件
cp config.example.json config.json
# 编辑 config.json 填入邮箱凭据

# 2. 配置环境变量
cp .env.example .env
# 编辑 .env 填入 API Key
```

**环境变量:**

| 变量 | 说明 | 必需 |
|------|------|------|
| `ZHIPU_API_KEY` | 智谱AI API Key（封面图生成） | ✅ |
| `GEMINI_API_KEY` | Google Gemini API Key（封面 prompt 增强） | ❌ 无则走模板回退 |

### Docker 运行

```bash
cd /home/yangkun/.hermes/workspace-dev/wechat_publish
docker compose build

# 扫码登录（首次）
docker compose run --rm wechat-publisher python3 /app/scripts/wechat_auth_capture.py

# 发布文章
docker compose run --rm wechat-publisher python3 /app/scripts/publish.py

# 仅生成封面（无需浏览器）
docker compose run --rm wechat-publisher python3 /app/scripts/publish.py --cover-only

# 任务驱动发布（watchdog 模式：成功静默，失败告警）
bash scripts/publish_wrapper.sh  
```

### 宿主机直接运行

```bash
# 需安装 Playwright 浏览器
python3 scripts/publish.py --headful

# 封面测试
python3 scripts/publish.py --cover-only
```

## 项目结构

```
wechat_publish/
├── src/                    # 核心源码包
│   ├── config.py           # 配置加载
│   ├── content_processor.py # 标题/正文清洗 + HTML 构建
│   ├── cover_generator.py  # 封面生成（CogView + Gemini prompt）
│   ├── email_extractor.py  # QQ 邮箱 IMAP 邮件提取
│   └── wechat_publisher.py # Playwright 发布主流程
├── scripts/                # 入口脚本
│   ├── publish.py          # 统一发布入口
│   ├── publish_wrapper.sh  # 任务驱动发布包装脚本（cron 模式）
│   ├── wechat_auth_capture.py  # 扫码登录捕获
│   └── wechat_login.py     # Session 健康检查
├── auth/                   # 登录态 / 数据（已 gitignore）
├── docker/                 # Docker 构建上下文
├── docker-compose.yml
├── config.json
└── .env
```

## 数据流

```
QQ邮箱 (IMAP) → 邮件提取 → 标题/正文清洗
                              │
                              ▼
文章标题 + 正文 → Gemini (gemini-3.1-flash-lite) → 精美封面 prompt
                              │
                              ▼
                              ├─ 智谱 CogView-3-Flash → 封面图 JPG
                              └─ 渐变 fallback（AI 不可用时）
                              │
                              ▼
Playwright: 登录 → 标题 → 正文 → 封面上传 → 保存草稿
```

## 封面生成策略

1. **Gemini 增强 prompt**（优先）— `gemini-3.1-flash-lite` 根据标题生成 100-200 字详细中文 prompt
2. **模板 prompt** — 主题检测 + 关键词提取（Gemini 不可用时回退）
3. **渐变 fallback** — 主题匹配色彩渐变 + 品牌文字覆盖
4. **缓存** — 同标题封面 7 天内不重复生成

## 技术栈

- Python 3.12 + Playwright (async)
- Pillow (图片处理)
- 智谱 CogView-3-Flash (AI 图片生成)
- Google Gemini 3.1 Flash Lite (prompt 增强)
- Docker + Xvfb (容器化运行)
