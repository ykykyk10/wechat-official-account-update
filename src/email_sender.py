"""SMTP email sender — send QR code images and notifications to user email.

Uses the configured EMAIL_ACCOUNT / EMAIL_PASSWORD from env/config.json,
and SMTP_SERVER / SMTP_PORT from env/config.json.
"""

import logging
import smtplib
from email.mime.image import MIMEImage
from email.mime.multipart import MIMEMultipart
from email.mime.text import MIMEText
from typing import Optional

from src.config import get, SMTP_SERVER, SMTP_PORT

logger = logging.getLogger("email_sender")


def _get_email_creds() -> tuple[str, str, str, int]:
    """Get email credentials and SMTP config from config/env."""
    acct = get("EMAIL_ACCOUNT", "")
    pw = get("EMAIL_PASSWORD", "")
    server = SMTP_SERVER or get("SMTP_SERVER", "")
    port = int(SMTP_PORT or get("SMTP_PORT", "465"))
    return acct, pw, server, port


def send_qrcode_email(
    qrcode_path: str,
    to_addr: Optional[str] = None,
) -> bool:
    """Send the QR code image to the user email for WeChat login scanning.

    Args:
        qrcode_path: Absolute path to the QR code PNG screenshot.
        to_addr: Recipient email. Defaults to EMAIL_ACCOUNT (self-send).

    Returns:
        True if sent successfully, False otherwise.
    """
    email_acct, email_pw, smtp_server, smtp_port = _get_email_creds()
    if not smtp_server or not email_acct or not email_pw:
        logger.error(
            "SMTP not configured: set SMTP_SERVER, EMAIL_ACCOUNT, EMAIL_PASSWORD"
        )
        return False

    to = to_addr or email_acct

    msg = MIMEMultipart("related")
    msg["Subject"] = "🔐 微信公众号扫码登录 - 二维码"
    msg["From"] = email_acct
    msg["To"] = to

    body = MIMEText(
        """<html><body>
        <h3>微信公众号扫码登录</h3>
        <p>请使用<b>微信</b>扫描下方二维码，即可登录微信公众号后台。</p>
        <p><img src="cid:qrcode" style="max-width:400px;"/></p>
        <p>⚠️ 二维码有效期为 <b>6 分钟</b>，超时后需重新运行扫码命令。</p>
        <p>如果无法扫描，请检查网络后重试。</p>
        <hr><p style="color:#999;">自动发送，请勿回复</p>
        </body></html>""",
        "html",
        "utf-8",
    )
    msg.attach(body)

    try:
        with open(qrcode_path, "rb") as f:
            img = MIMEImage(f.read(), name="qrcode.png")
            img.add_header("Content-ID", "<qrcode>")
            msg.attach(img)
    except FileNotFoundError:
        logger.error("QR code image not found: %s", qrcode_path)
        return False

    try:
        if smtp_port == 465:
            with smtplib.SMTP_SSL(smtp_server, smtp_port, timeout=15) as server:
                server.login(email_acct, email_pw)
                server.send_message(msg)
        else:
            with smtplib.SMTP(smtp_server, smtp_port, timeout=15) as server:
                server.starttls()
                server.login(email_acct, email_pw)
                server.send_message(msg)
        logger.info("QR code email sent to %s", to)
        return True
    except Exception as e:
        logger.error("Failed to send QR code email: %s", e)
        return False


def send_timeout_notification(to_addr: Optional[str] = None) -> bool:
    """Send a timeout notification email when QR code scan times out.

    Args:
        to_addr: Recipient email. Defaults to EMAIL_ACCOUNT (self-send).

    Returns:
        True if sent successfully, False otherwise.
    """
    email_acct, email_pw, smtp_server, smtp_port = _get_email_creds()
    if not smtp_server or not email_acct or not email_pw:
        logger.error("SMTP not configured: set SMTP_SERVER, EMAIL_ACCOUNT, EMAIL_PASSWORD")
        return False

    to = to_addr or email_acct

    msg = MIMEText(
        """<html><body>
        <h3>⏰ 扫码登录超时</h3>
        <p>微信公众号登录二维码已过期（6分钟超时）。</p>
        <p>如需重新登录，请再次运行扫码命令。</p>
        <hr><p style="color:#999;">自动发送，请勿回复</p>
        </body></html>""",
        "html",
        "utf-8",
    )
    msg["Subject"] = "⏰ 微信公众号扫码登录 - 超时通知"
    msg["From"] = email_acct
    msg["To"] = to

    try:
        if smtp_port == 465:
            with smtplib.SMTP_SSL(smtp_server, smtp_port, timeout=15) as server:
                server.login(email_acct, email_pw)
                server.send_message(msg)
        else:
            with smtplib.SMTP(smtp_server, smtp_port, timeout=15) as server:
                server.starttls()
                server.login(email_acct, email_pw)
                server.send_message(msg)
        logger.info("Timeout notification sent to %s", to)
        return True
    except Exception as e:
        logger.error("Failed to send timeout email: %s", e)
        return False
