# wechat_publish

清言日报微信公众号自动发布项目 — 从 QQ 邮箱提取「清言日报」邮件，经由 Docker + Playwright 自动化发布至微信公众号草稿箱。

## 目录结构

```
wechat_publish/
├── docker-compose.yml       # Compose 入口（项目根级，方便调用）
├── scripts/                 # 所有脚本文件
│   ├── wechat_qingyan_publish.py   # [核心] Playwright 发布主脚本
│   ├── qingyan_daily.py            # [核心] QQ 邮箱 IMAP 邮件提取
│   ├── wechat_auth_capture.py      # 扫码登录捕获
│   ├── wechat_login.py             # Session 健康检查
│   ├── batch_qingyan_drafts.py     # 批量回填历史邮件
│   ├── debug_wechat.py             # 微信页面 DOM 诊断
│   ├── debug_qrcode.py             # 二维码调试
│   ├── reset_xephyr.sh             # 重置 Xephyr 虚拟显示器
│   ├── hermes_cleanup.sh           # 环境清理
│   └── docker_login_launcher.sh    # Docker 扫码启动壳
├── docker/                  # Docker 构建上下文
│   ├── Dockerfile
│   ├── entrypoint.sh
│   └── get-docker.sh
├── auth/                    # 登录态 / 数据
│   ├── mp_weixin_auth.json       # Playwright cookies + localStorage
│   ├── published.json            # 去重记录
│   ├── qrcode.png                # 登录二维码（临时）
│   └── diagnostic_*.png          # 异常诊断截图
└── qingyan_output/          # 邮件内容缓存
    └── qingyan_daily_*.txt / .html
```

## 常用命令

```bash
cd ~/.hermes/workspace/wechat_publish

# 运行发布（Docker 内）
docker compose run --rm wechat-publisher python3 /app/scripts/wechat_qingyan_publish.py --headful

# 检查登录态（Docker 内）
docker compose run --rm wechat-publisher python3 /app/scripts/wechat_login.py

# 扫码登录捕获
docker compose run --rm wechat-publisher python3 /app/scripts/wechat_auth_capture.py

# 构建镜像
docker compose build
```

## 路径约定

- **宿主机**：`~/.hermes/workspace/wechat_publish/` 为项目根
- **Docker 容器内**：`/app/scripts`、`/app/auth`、`/app/qingyan_output`
- **脚本 `BASE_DIR` 检测**：`/app`（Docker 内）/ `~/.hermes/workspace/wechat_publish`（宿主机）
