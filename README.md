# wechat_publish

清言日报微信公众号自动发布工具。该项目实现了从 QQ 邮箱自动提取「清言日报」邮件，并通过 Docker 隔离环境下的 Playwright 自动化脚本将其发布至微信公众号草稿箱。

## 🚀 功能特性

- **自动化提取**：通过 IMAP 协议自动从 QQ 邮箱指定文件夹抓取最新的「清言日报」邮件。
- **隔离运行**：采用 Docker 容器化部署，避免宿主机环境污染，确保 Playwright 浏览器运行环境的一致性。
- **Session 持久化**：支持登录状态保存（Cookies & LocalStorage），极大减少重复扫码次数。
- **鲁棒性设计**：包含登录状态检查、二维码捕获及异常诊断截图功能。
- **历史回填**：支持批量将历史邮件同步至公众号草稿箱。

## 🛠️ 软件架构

**工作流：**
`QQ 邮箱 (IMAP)` $\rightarrow$ `qingyan_daily.py (提取并保存为本地文件)` $\rightarrow$ `wechat_qingyan_publish.py (Playwright 模拟操作)` $\rightarrow$ `微信公众号草稿箱`

## 📦 快速开始

### 1. 前置条件
- 安装 [Docker](https://docs.docker.com/get-docker/) 和 [Docker Compose](https://docs.docker.com/compose/install/)。

### 2. 配置
编辑 `scripts/qingyan_daily.py` 中的邮件配置：
- `EMAIL_ACCOUNT`: 您的 QQ 邮箱账号。
- `EMAIL_PASSWORD`: 您的 QQ 邮箱授权码。
- `QINGYAN_FOLDER`: 存放日报的文件夹 ID。

### 3. 部署与运行

#### 构建镜像
```bash
cd ~/claude_workspace/wechat_publish
docker compose build
```

#### 首次登录（扫码）
运行以下命令，然后在日志中根据提示（或查看 `auth/qrcode.png`）完成扫码登录：
```bash
docker compose run --rm wechat-publisher python3 /app/scripts/wechat_auth_capture.py
```

#### 执行发布
将最新的日报发布至公众号：
```bash
docker compose run --rm wechat-publisher python3 /app/scripts/wechat_qingyan_publish.py
```

## ⌨️ 常用命令

| 功能 | 命令 |
| :--- | :--- |
| **发布日报** | `docker compose run --rm wechat-publisher python3 /app/scripts/wechat_qingyan_publish.py` |
| **检查登录态** | `docker compose run --rm wechat-publisher python3 /app/scripts/wechat_login.py` |
| **重新扫码** | `docker compose run --rm wechat-publisher python3 /app/scripts/wechat_auth_capture.py` |
| **批量回填** | `docker compose run --rm wechat-publisher python3 /app/scripts/batch_qingyan_drafts.py` |

## 📂 目录结构

```text
wechat_publish/
├── docker-compose.yml       # Docker Compose 配置文件
├── scripts/                 # 核心逻辑脚本
│   ├── qingyan_daily.py            # 邮件提取
│   ├── wechat_qingyan_publish.py   # 自动化发布主脚本
│   ├── wechat_auth_capture.py      # 登录凭证捕获
│   └── wechat_login.py             # 状态检查
├── docker/                  # Docker 构建文件
│   ├── Dockerfile
│   └── entrypoint.sh
├── auth/                    # 存储 Session 及二维码
└── qingyan_output/          # 邮件内容缓存 (txt/html)
```

## 🤝 参与贡献

1. Fork 本仓库
2. 创建特性分支 `feat_xxx`
3. 提交代码并推送
4. 提交 Pull Request
