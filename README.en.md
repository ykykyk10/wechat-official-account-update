# wechat_publish

An automated tool for publishing "Qingyan Daily" emails to a WeChat Official Account. This project extracts daily newsletters from a QQ mailbox and publishes them to the WeChat MP draft box using Playwright automation within a Dockerized environment.

## 🚀 Features

- **Automated Extraction**: Automatically fetches the latest "Qingyan Daily" emails from a specified QQ mailbox folder via IMAP.
- **Isolated Execution**: Deployed using Docker to prevent host environment pollution and ensure consistent Playwright browser runtime.
- **Session Persistence**: Supports saving login states (Cookies & LocalStorage) to significantly reduce the frequency of QR code scans.
- **Robust Design**: Includes session health checks, QR code capture, and diagnostic screenshot capabilities.
- **Historical Backfill**: Supports batch syncing of historical emails to the WeChat draft box.

## 🛠️ Software Architecture

**Workflow:**
`QQ Mailbox (IMAP)` $\rightarrow$ `qingyan_daily.py (Extract & Save)` $\rightarrow$ `wechat_qingyan_publish.py (Playwright Automation)` $\rightarrow$ `WeChat MP Draft Box`

## 📦 Quick Start

### 1. Prerequisites
- Install [Docker](https://docs.docker.com/get-docker/) and [Docker Compose](https://docs.docker.com/compose/install/).

### 2. Configuration
Edit the email settings in `scripts/qingyan_daily.py`:
- `EMAIL_ACCOUNT`: Your QQ email address.
- `EMAIL_PASSWORD`: Your QQ email authorization code.
- `QINGYAN_FOLDER`: The folder ID where the newsletters are stored.

### 3. Deployment & Execution

#### Build Image
```bash
cd ~/claude_workspace/wechat_publish
docker compose build
```

#### Initial Login (QR Scan)
Run the following command and complete the login via the QR code (check logs or `auth/qrcode.png`):
```bash
docker compose run --rm wechat-publisher python3 /app/scripts/wechat_auth_capture.py
```

#### Execute Publication
Publish the latest newsletter to the Official Account:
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
├── docker-compose.yml       # Docker Compose config
├── scripts/                 # Core logic scripts
│   ├── qingyan_daily.py            # Email extraction
│   ├── wechat_qingyan_publish.py   # Main automation script
│   ├── wechat_auth_capture.py      # Auth capture
│   └── wechat_login.py             # Session check
├── docker/                  # Docker build files
│   ├── Dockerfile
│   └── entrypoint.sh
├── auth/                    # Session and QR code storage
└── qingyan_output/          # Email content cache (txt/html)
```

## 🤝 Contributing

1. Fork the repository
2. Create a feature branch `feat_xxx`
3. Commit and push your changes
4. Submit a Pull Request
