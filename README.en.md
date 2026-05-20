# wechat_publish

An automated tool for publishing "Qingyan Daily" emails to a WeChat Official Account. It extracts newsletters from a QQ mailbox via IMAP and publishes them to the WeChat MP draft box using Playwright automation within a Dockerized environment.

## 🚀 Features

- **Automated Extraction**: Fetches the latest "Qingyan Daily" newsletters from QQ mailbox automatically.
- **Isolated Execution**: Dockerized Playwright environment ensures runtime consistency and host cleanliness.
- **Session Persistence**: Saves login states (Cookies & LocalStorage) to minimize QR code scanning.
- **Robust Design**: Includes session health checks, QR code capture, and diagnostic screenshots.
- **Historical Backfill**: Supports batch syncing of historical emails.
- **Security**: Sensitive credentials are decoupled into a `config.json` file.

## 🛠️ Software Architecture

**Workflow:**
`QQ Mailbox (IMAP)` $\rightarrow$ `qingyan_daily.py` $\rightarrow$ `config.json` (Config Read) $\rightarrow$ `wechat_qingyan_publish.py` $\rightarrow$ `WeChat MP Draft Box`

## 📦 Quick Start

### 1. Prerequisites
- [Docker](https://docs.docker.com/get-docker/) and [Docker Compose](https://docs.docker.com/compose/install/).

### 2. Configuration
Create a `config.json` in the project root (ignored by git):

```json
{
  "EMAIL_ACCOUNT": "your_email@qq.com",
  "EMAIL_PASSWORD": "your_password",
  "QINGYAN_FOLDER": "folder_id"
}
```

### 3. Deployment & Execution

#### Build Image
```bash
cd ~/.hermes/workspace-dev/wechat_publish
docker compose build
```

#### QR Code Login
Run the command to generate/capture the login QR code (`auth/qrcode.png`):
```bash
docker compose run --rm wechat-publisher python3 /app/scripts/wechat_auth_capture.py
```

#### Publish
```bash
docker compose run --rm wechat-publisher python3 /app/scripts/wechat_qingyan_publish.py
```

## ⌨️ Common Commands

| Function | Command |
| :--- | :--- |
| **Publish Daily** | `docker compose run --rm wechat-publisher python3 /app/scripts/wechat_qingyan_publish.py` |
| **Check Session** | `docker compose run --rm wechat-publisher python3 /app/scripts/wechat_login.py` |
| **Re-authenticate** | `docker compose run --rm wechat-publisher python3 /app/scripts/wechat_auth_capture.py` |
| **Batch Backfill** | `docker compose run --rm wechat-publisher python3 /app/scripts/batch_qingyan_drafts.py` |

## 📂 Directory Structure

```text
wechat_publish/
├── config.json              # Sensitive credentials (create manually)
├── docker-compose.yml       # Docker compose setup
├── scripts/                 # Core scripts
│   ├── qingyan_daily.py            # Email extraction
│   ├── wechat_qingyan_publish.py   # Publication logic
│   └── ...
├── auth/                    # Session/Auth storage
└── qingyan_output/          # Cache storage
```
