# wechat_publish

清言日报微信公众号自动发布工具。项目通过 IMAP 自动提取 QQ 邮箱中的「清言日报」，并利用 Docker 容器化环境下的 Playwright 进行自动化草稿发布。

## 🚀 功能特性

- **自动化提取**：自动监测 QQ 邮箱指定文件夹并提取最新日报内容。
- **隔离运行**：基于 Docker 的 Playwright 环境，保证运行环境稳定且不污染宿主机。
- **Session 持久化**：支持登录凭证持久化（Cookies & LocalStorage），显著减少扫码频率。
- **鲁棒性设计**：内置状态监测、二维码捕获及异常诊断截图。
- **历史回填**：支持批量同步历史邮件至公众号草稿箱。
- **智能配置**：敏感凭证已分离至 `config.json`，提升安全性。

## 🛠️ 软件架构

**工作流：**
`QQ 邮箱 (IMAP)` $\rightarrow$ `qingyan_daily.py` $\rightarrow$ `config.json` (配置读取) $\rightarrow$ `wechat_qingyan_publish.py` $\rightarrow$ `微信公众号草稿箱`

## 📦 快速开始

### 1. 前置条件
- 安装 [Docker](https://docs.docker.com/get-docker/) 和 [Docker Compose](https://docs.docker.com/compose/install/)。

### 2. 配置
将敏感配置从脚本分离至项目根目录下的 `config.json`（该文件已在 `.gitignore` 中忽略，请参考示例创建）：

```json
{
  "EMAIL_ACCOUNT": "your_email@qq.com",
  "EMAIL_PASSWORD": "your_password",
  "QINGYAN_FOLDER": "folder_id"
}
```

### 3. 部署与运行

#### 构建镜像
```bash
cd ~/.hermes/workspace-dev/wechat_publish
docker compose build
```

#### 登录扫码
执行以下命令捕获微信公众号登录二维码（`auth/qrcode.png`）：
```bash
docker compose run --rm wechat-publisher python3 /app/scripts/wechat_auth_capture.py
```

#### 执行发布
```bash
docker compose run --rm wechat-publisher python3 /app/scripts/wechat_qingyan_publish.py
```

## ⌨️ 常用命令

| 功能 | 命令 |
| :--- | :--- |
| **发布日报** | `docker compose run --rm wechat-publisher python3 /app/scripts/wechat_qingyan_publish.py` |
| **检查登录态** | `docker compose run --rm wechat-publisher python3 /app/scripts/wechat_login.py` |
| **重新登录** | `docker compose run --rm wechat-publisher python3 /app/scripts/wechat_auth_capture.py` |
| **批量回填** | `docker compose run --rm wechat-publisher python3 /app/scripts/batch_qingyan_drafts.py` |

## 📂 目录结构

```text
wechat_publish/
├── config.json              # 敏感凭证 (需自行创建，已忽略)
├── docker-compose.yml       # 挂载配置及服务编排
├── scripts/                 # 核心脚本
│   ├── qingyan_daily.py            # 邮件提取
│   ├── wechat_qingyan_publish.py   # 发布主脚本
│   └── ...
├── auth/                    # 持久化登录态凭证
└── qingyan_output/          # 缓存数据
```
