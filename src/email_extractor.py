"""
Email extraction: fetch the latest 「清言日报」 from QQ Mail via IMAP.
"""

import email
import imaplib
import os
import re
from datetime import datetime
from email.header import decode_header
from email.message import Message
from typing import Any

from src.config import get, OUTPUT_DIR
from src.content_processor import extract_text_from_html

# ── Configuration ───────────────────────────────────────────────────
EMAIL_ACCOUNT = get("EMAIL_ACCOUNT")
EMAIL_PASSWORD = get("EMAIL_PASSWORD")
IMAP_SERVER = get("IMAP_SERVER", "imap.qq.com")
IMAP_PORT = int(get("IMAP_PORT", 993))
QINGYAN_FOLDER = get("QINGYAN_FOLDER")


# ── Helpers ─────────────────────────────────────────────────────────


def decode_subject(raw: str | None) -> str:
    """Decode a raw email subject header."""
    if not raw:
        return ""
    try:
        decoded_parts = decode_header(raw)
        result: list[str] = []
        for part, encoding in decoded_parts:
            if isinstance(part, bytes):
                result.append(
                    part.decode(encoding if encoding else "utf-8", errors="replace")
                )
            elif isinstance(part, str):
                result.append(part)
        return "".join(result)
    except Exception:
        return str(raw)


# ── Fetch by email ID ────────────────────────────────────────────────


def fetch_email_by_id(mail_id: int) -> dict[str, Any]:
    """Fetch a single email by IMAP ID from the configured folder.

    Returns dict with keys: subject, date, body.
    Raises imaplib.IMAP4.error on connection/login/fetch failures.
    """
    import email as email_lib

    mail = imaplib.IMAP4_SSL(IMAP_SERVER, IMAP_PORT)
    try:
        mail.login(EMAIL_ACCOUNT, EMAIL_PASSWORD)
        mail.select(QINGYAN_FOLDER)
        _status, msg_data = mail.fetch(str(mail_id).encode(), "(RFC822)")
    finally:
        mail.logout()

    raw = msg_data[0][1]
    parsed = email_lib.message_from_bytes(raw)

    subj = decode_subject(parsed["Subject"])
    body = ""
    if parsed.is_multipart():
        for part in parsed.walk():
            if part.get_content_type() == "text/html":
                payload = part.get_payload(decode=True)
                if payload:
                    body = payload.decode(errors="replace")
                break
    else:
        payload = parsed.get_payload(decode=True)
        if payload:
            body = payload.decode(errors="replace")

    return {"subject": subj, "date": parsed.get("Date", ""), "body": body}


def list_all_email_ids() -> list[int]:
    """List all email IDs in the configured IMAP folder.

    Returns sorted list of integer IDs.
    Raises imaplib.IMAP4.error on connection/login/search failures.
    """
    mail = imaplib.IMAP4_SSL(IMAP_SERVER, IMAP_PORT)
    try:
        mail.login(EMAIL_ACCOUNT, EMAIL_PASSWORD)
        mail.select(QINGYAN_FOLDER)
        _status, data = mail.search(None, "ALL")
    finally:
        mail.logout()
    return [int(x) for x in data[0].split()]


# ── Main extraction ─────────────────────────────────────────────────


def extract_latest_qingyan() -> dict[str, Any]:
    """Fetch the latest 『清言日报』 email from the configured IMAP folder.

    Returns a dict with keys: success, subject, date, content, content_text, error.
    """
    result: dict[str, Any] = {
        "success": False,
        "subject": "",
        "date": "",
        "content": "",
        "content_text": "",
        "error": "",
    }

    if not all([EMAIL_ACCOUNT, EMAIL_PASSWORD, QINGYAN_FOLDER]):
        result["error"] = "Missing email config (EMAIL_ACCOUNT / PASSWORD / FOLDER)"
        return result

    mail = None
    try:
        mail = imaplib.IMAP4_SSL(IMAP_SERVER, IMAP_PORT)
        mail.login(EMAIL_ACCOUNT, EMAIL_PASSWORD)
        mail.select(QINGYAN_FOLDER)

        status, messages = mail.search(None, "ALL")
        if not messages[0]:
            result["error"] = "邮件文件夹为空"
            return result

        nums = messages[0].split()

        # Walk from newest to oldest, find first 清言日报
        latest_qy: tuple[bytes, Message, str] | None = None
        for num in reversed(nums):
            _status, data = mail.fetch(num, "(RFC822)")
            msg = email.message_from_bytes(data[0][1])
            subject = decode_subject(msg["Subject"])
            if "清言日报" in subject:
                latest_qy = (num, msg, subject)
                break

        if not latest_qy:
            result["error"] = "未找到清言日报邮件"
            return result

        _num, msg, subject = latest_qy
        date_str = msg["Date"] or ""

        # Extract body
        body = ""
        content_type = "unknown"
        if msg.is_multipart():
            for part in msg.walk():
                ct = part.get_content_type()
                if ct == "text/plain":
                    payload = part.get_payload(decode=True)
                    if payload:
                        body = payload.decode("utf-8", errors="replace")
                    content_type = "text/plain"
                    break
                elif ct == "text/html":
                    payload = part.get_payload(decode=True)
                    if payload:
                        body = payload.decode("utf-8", errors="replace")
                    content_type = "text/html"
        else:
            payload = msg.get_payload(decode=True)
            if payload:
                body = payload.decode("utf-8", errors="replace")
            content_type = msg.get_content_type()

        # Extract plain text
        if content_type == "text/html":
            content_text = extract_text_from_html(body)
        else:
            content_text = body

        result["success"] = True
        result["subject"] = subject
        result["date"] = date_str
        result["content"] = body
        result["content_text"] = content_text
        result["content_type"] = content_type


    except imaplib.IMAP4.error as e:
        result["error"] = f"IMAP error: {e}"
    except Exception as e:
        result["error"] = str(e)
    finally:
        if mail:
            try:
                mail.logout()
            except Exception:
                pass

    return result


# ── Output persistence ──────────────────────────────────────────────


def save_output(data: dict[str, Any]) -> str:
    """Save extracted email content to disk as .txt and .html files.

    Returns the path to the saved .txt file.
    """
    os.makedirs(OUTPUT_DIR, exist_ok=True)

    date_match = re.search(r"(\d{4}-\d{2}-\d{2})", data.get("subject", ""))
    date_str = date_match.group(1) if date_match else datetime.now().strftime("%Y-%m-%d")

    # Plain text version
    txt_path = os.path.join(OUTPUT_DIR, f"qingyan_daily_{date_str}.txt")
    with open(txt_path, "w", encoding="utf-8") as f:
        f.write(f"# {data['subject']}\n")
        f.write(f"日期: {data['date']}\n")
        f.write("=" * 60 + "\n\n")
        f.write(data.get("content_text", ""))

    # HTML raw version
    html_path = os.path.join(OUTPUT_DIR, f"qingyan_daily_{date_str}.html")
    with open(html_path, "w", encoding="utf-8") as f:
        f.write(data.get("content", ""))

    # Latest link for cron reference
    latest_link = os.path.join(OUTPUT_DIR, "latest.txt")
    with open(latest_link, "w", encoding="utf-8") as f:
        f.write(txt_path)

    return txt_path


def fallback_to_local_file() -> dict[str, Any]:
    """Fallback: read latest .txt from qingyan_output/ when email fails.

    Returns the same shape as extract_latest_qingyan().
    """
    if not os.path.isdir(OUTPUT_DIR):
        raise FileNotFoundError(f"qingyan_output directory not found: {OUTPUT_DIR}")

    import glob

    txt_files = sorted(glob.glob(os.path.join(OUTPUT_DIR, "qingyan_daily_*.txt")))
    if not txt_files:
        raise FileNotFoundError("No local .txt fallback files found in qingyan_output/")

    latest = txt_files[-1]
    with open(latest, "r", encoding="utf-8") as f:
        content = f.read()

    lines = content.strip().split("\n", 2)
    subject = lines[0].lstrip("# ").strip() if lines else "清言日报"

    return {
        "success": True,
        "subject": subject,
        "content": content,
        "content_text": content,
    }
