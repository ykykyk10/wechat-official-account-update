#!/usr/bin/env python3
"""
清言日报提取脚本
从QQ邮箱智谱清言文件夹提取最新"清言日报"邮件，
转换为纯文本格式，保存到本地。
返回JSON格式结果供cron任务使用。
"""

import imaplib
import email
import json
import sys
import os
import re
from email.header import decode_header
from datetime import datetime

# ============ 配置 ============
import json
import os

def load_config():
    """加载配置文件"""
    # 尝试从脚本所在目录的父目录加载 config.json
    config_path = os.path.join(os.path.dirname(__file__), '..', 'config.json')
    try:
        with open(config_path, 'r', encoding='utf-8') as f:
            return json.load(f)
    except Exception as e:
        print(f"Error loading config.json: {e}", file=sys.stderr)
        sys.exit(1)

CONFIG = load_config()
EMAIL_ACCOUNT = CONFIG.get("EMAIL_ACCOUNT")
EMAIL_PASSWORD = CONFIG.get("EMAIL_PASSWORD")
IMAP_SERVER = CONFIG.get("IMAP_SERVER")
IMAP_PORT = int(CONFIG.get("IMAP_PORT", 993))
QINGYAN_FOLDER = CONFIG.get("QINGYAN_FOLDER")
OUTPUT_DIR = CONFIG.get("OUTPUT_DIR")
# ==============================


def decode_subject(raw):
    """解码邮件主题"""
    try:
        decoded_parts = decode_header(raw)
        result = []
        for part, encoding in decoded_parts:
            if isinstance(part, bytes):
                result.append(part.decode(encoding if encoding else 'utf-8', errors='replace'))
            elif isinstance(part, str):
                result.append(part)
        return ''.join(result)
    except Exception:
        return str(raw)


def extract_text_from_html(html):
    """从HTML中提取纯文本，保留基本排版"""
    # 移除style和script标签
    html = re.sub(r'<style[^>]*>.*?</style>', '', html, flags=re.DOTALL)
    html = re.sub(r'<script[^>]*>.*?</script>', '', html, flags=re.DOTALL)
    
    # 替换换行标签为换行符
    html = re.sub(r'<br\s*/?>', '\n', html)
    html = re.sub(r'</p>', '\n\n', html)
    html = re.sub(r'</div>', '\n', html)
    html = re.sub(r'</tr>', '\n', html)
    html = re.sub(r'</td>', '\t', html)
    
    # 移除所有HTML标签
    text = re.sub(r'<[^>]+>', '', html)
    
    # 解码HTML实体
    text = text.replace('&nbsp;', ' ')
    text = text.replace('&amp;', '&')
    text = text.replace('&lt;', '<')
    text = text.replace('&gt;', '>')
    text = text.replace('&quot;', '"')
    
    # 清理多余空行
    lines = text.split('\n')
    cleaned = []
    for line in lines:
        stripped = line.strip()
        if stripped:
            cleaned.append(stripped)
        elif cleaned and cleaned[-1] != '':
            cleaned.append('')
    
    return '\n'.join(cleaned)


def extract_latest_qingyan():
    """提取最新的清言日报邮件"""
    result = {
        "success": False,
        "subject": "",
        "date": "",
        "content": "",
        "content_text": "",
        "error": ""
    }
    
    try:
        mail = imaplib.IMAP4_SSL(IMAP_SERVER, IMAP_PORT)
        mail.login(EMAIL_ACCOUNT, EMAIL_PASSWORD)
        mail.select(QINGYAN_FOLDER)
        
        status, messages = mail.search(None, 'ALL')
        if not messages[0]:
            result["error"] = "文件夹为空"
            mail.logout()
            return result
        
        nums = messages[0].split()
        
        # 从最新的邮件开始，找到第一封清言日报
        latest_qy = None
        for num in reversed(nums):
            status, data = mail.fetch(num, '(RFC822)')
            msg = email.message_from_bytes(data[0][1])
            subject = decode_subject(msg['Subject'])
            
            if '清言日报' in subject:
                latest_qy = (num, msg, subject)
                break
        
        if not latest_qy:
            result["error"] = "未找到清言日报邮件"
            mail.logout()
            return result
        
        num, msg, subject = latest_qy
        date_str = msg['Date']
        
        # 提取正文
        body = ""
        content_type = "unknown"
        if msg.is_multipart():
            for part in msg.walk():
                ct = part.get_content_type()
                if ct == "text/plain":
                    body = part.get_payload(decode=True).decode('utf-8', errors='replace')
                    content_type = "text/plain"
                    break
                elif ct == "text/html":
                    body = part.get_payload(decode=True).decode('utf-8', errors='replace')
                    content_type = "text/html"
        else:
            body = msg.get_payload(decode=True).decode('utf-8', errors='replace')
            content_type = msg.get_content_type()
        
        # 提取纯文本
        if content_type == "text/html":
            content_text = extract_text_from_html(body)
        else:
            content_text = body
        
        result["success"] = True
        result["subject"] = subject
        result["date"] = date_str
        result["content"] = body  # 原始内容（HTML）
        result["content_text"] = content_text  # 纯文本
        result["content_type"] = content_type
        
        mail.logout()
        
    except Exception as e:
        result["error"] = str(e)
    
    return result


def save_output(data):
    """保存提取结果到文件"""
    os.makedirs(OUTPUT_DIR, exist_ok=True)
    
    # 从主题中提取日期
    date_match = re.search(r'(\d{4}-\d{2}-\d{2})', data.get("subject", ""))
    date_str = date_match.group(1) if date_match else datetime.now().strftime("%Y-%m-%d")
    
    # 保存纯文本版本
    txt_path = os.path.join(OUTPUT_DIR, f"qingyan_daily_{date_str}.txt")
    with open(txt_path, 'w', encoding='utf-8') as f:
        f.write(f"# {data['subject']}\n")
        f.write(f"日期: {data['date']}\n")
        f.write(f"{'='*60}\n\n")
        f.write(data.get("content_text", ""))
    
    # 保存HTML原始版本
    html_path = os.path.join(OUTPUT_DIR, f"qingyan_daily_{date_str}.html")
    with open(html_path, 'w', encoding='utf-8') as f:
        f.write(data.get("content", ""))
    
    # 保存最新链接（方便cron任务引用）
    latest_link = os.path.join(OUTPUT_DIR, "latest.txt")
    with open(latest_link, 'w', encoding='utf-8') as f:
        f.write(txt_path)
    
    return txt_path


if __name__ == "__main__":
    data = extract_latest_qingyan()
    
    if data["success"]:
        txt_path = save_output(data)
        data["file_path"] = txt_path
        print(json.dumps(data, ensure_ascii=False, indent=2))
    else:
        print(json.dumps(data, ensure_ascii=False, indent=2))
        sys.exit(1)