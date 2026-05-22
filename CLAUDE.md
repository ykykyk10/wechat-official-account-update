# wechat_publish

清言日报微信公众号自动发布项目 — 从 QQ 邮箱提取「清言日报」邮件，经由 Docker + Playwright 自动化发布至微信公众号草稿箱。

## 目录结构（重构后）

```
wechat_publish/
├── src/                          # 核心源码包
│   ├── __init__.py               # 包标记
│   ├── config.py                 # 统一配置加载（config.json + 环境变量）
│   ├── content_processor.py      # 标题/正文清洗 + HTML 构建 + 词汇解析
│   ├── cover_generator.py        # 封面生成（CogView-3-Flash AI → 渐变 fallback）
│   ├── email_extractor.py        # QQ 邮箱 IMAP 邮件提取
│   └── wechat_publisher.py       # [核心] Playwright 发布主流程
├── scripts/                      # 入口脚本
│   ├── publish.py                # 统一发布入口
│   ├── wechat_qingyan_publish.py # [旧] 单文件发布脚本（过渡期保留）
│   ├── qingyan_daily.py          # [旧] 邮件提取脚本（过渡期保留）
│   ├── cover_generator.py        # [旧] 封面生成脚本（过渡期保留）
│   ├── batch_qingyan_drafts.py   # 批量回填历史邮件
│   ├── wechat_auth_capture.py    # 扫码登录捕获
│   ├── wechat_login.py           # Session 健康检查
│   ├── reset_xephyr.sh           # 重置 Xephyr 虚拟显示器
│   └── hermes_cleanup.sh         # 环境清理
├── auth/                         # 登录态 / 数据
│   ├── mp_weixin_auth.json       # Playwright cookies + localStorage
│   ├── published.json            # 去重记录
│   ├── covers/                   # 自动生成的封面图片
│   └── diagnostic_*.png          # 异常诊断截图
├── docker/                       # Docker 构建上下文
│   ├── Dockerfile
│   ├── entrypoint.sh
│   └── get-docker.sh
├── docker-compose.yml            # Compose 入口
├── config.json                   # 项目配置（邮箱凭据等）
├── qingyan_output/               # 邮件内容缓存
│   ├── qingyan_daily_*.txt
│   ├── qingyan_daily_*.html
│   └── latest.txt
└── CLAUDE.md                     # 本文件
```

## 常用命令

```bash
cd ~/.hermes/workspace-dev/wechat_publish

# 构建镜像
docker compose build

# 运行发布（新入口，Docker 内）
docker compose run --rm wechat-publisher python3 /app/scripts/publish.py

# 运行发布（旧兼容入口，Docker 内）
docker compose run --rm wechat-publisher python3 /app/scripts/wechat_qingyan_publish.py

# 仅测试封面生成（无需浏览器，Docker 内）
docker compose run --rm wechat-publisher python3 /app/scripts/publish.py --cover-only

# 宿主机直接运行（有显示器时）
python3 scripts/publish.py --headful

# 宿主机封面测试
python3 scripts/publish.py --cover-only

# 检查登录态（Docker 内）
docker compose run --rm wechat-publisher python3 /app/scripts/wechat_login.py

# 构建镜像（无缓存）
docker compose build --no-cache
```

## 配置

### config.json
```json
{
  "EMAIL_ACCOUNT": "your_email@qq.com",
  "EMAIL_PASSWORD": "your_auth_code",
  "IMAP_SERVER": "imap.qq.com",
  "IMAP_PORT": 993,
  "QINGYAN_FOLDER": "&UXZO1mWHTvZZOQ-/&ZnqMMW4FigA-"
}
```

### 环境变量 (`.env` 或 docker-compose env_file)
- `ZHIPU_API_KEY` — 智谱AI API Key（用于 AI 封面生成，可选；无则使用渐变 fallback）

## 路径约定

- **宿主机**：`~/.hermes/workspace-dev/wechat_publish/` 为项目根
- **Docker 容器内**：`/app/scripts`、`/app/auth`、`/app/qingyan_output`
- **自动检测**：`src/config.py` 判断 `/app/scripts` 是否存在来决定 Docker 内外
