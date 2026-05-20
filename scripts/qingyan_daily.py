#!/usr/bin/env python3
"""
清言日报提取脚本（兼容入口）
所有逻辑已迁移至 src/email_extractor.py
"""
import json
import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from src.email_extractor import extract_latest_qingyan, save_output


def main() -> None:
    data = extract_latest_qingyan()
    if data["success"]:
        txt_path = save_output(data)
        data["file_path"] = txt_path
        print(json.dumps(data, ensure_ascii=False, indent=2))
    else:
        print(json.dumps(data, ensure_ascii=False, indent=2))
        sys.exit(1)


if __name__ == "__main__":
    main()
