
from __future__ import annotations
import datetime
import os
import tarfile
import subprocess
import sys

def backup_hermes_profile():
    backup_dir = "/home/yangkun/hermes-backup"
    profile_name = "backup"
    source_profile = "default"
    
    try:
        # 0. Ensure no stale backup profile exists
        subprocess.run(["hermes", "profile", "delete", "-y", profile_name], capture_output=True)

        # 1. Create backup profile
        subprocess.run(["hermes", "profile", "create", profile_name, "--clone-all", "--clone-from", source_profile], check=True, capture_output=True)

        # Define backup filename with timestamp
        timestamp = datetime.datetime.now().strftime("%Y%m%d_%H%M%S")
        backup_filename = f"hermes_profile_backup_{timestamp}.tgz"
        backup_filepath = os.path.join(backup_dir, backup_filename)
        
        # Ensure backup directory exists
        os.makedirs(backup_dir, exist_ok=True)
        
        # 2. Compress the backup profile directory
        profile_source_dir = os.path.expanduser(f"~/.hermes/profiles/{profile_name}")
        
        if not os.path.exists(profile_source_dir):
            raise FileNotFoundError(f"Profile source directory '{profile_source_dir}' not found.")

        with tarfile.open(backup_filepath, "w:gz") as tar:
            tar.add(profile_source_dir, arcname=os.path.basename(profile_source_dir))

        # 3. Delete the backup profile
        subprocess.run(["hermes", "profile", "delete", "-y", profile_name], check=True, capture_output=True)

        # 4. Retain only the last 3 backup files
        backups = [f for f in os.listdir(backup_dir) if f.startswith("hermes_profile_backup_") and f.endswith(".tgz")]
        backups.sort(reverse=True)
        
        if len(backups) > 3:
            files_to_delete = backups[3:]
            for filename in files_to_delete:
                os.remove(os.path.join(backup_dir, filename))

    except Exception as e:
        timestamp = datetime.datetime.now().strftime("%Y-%m-%d %H:%M:%S")
        print(f"Hermes Backup 失败 — {timestamp}")
        print(f"错误: {e}")
        # Cleanup if we failed during compression
        if 'profile_name' in locals():
            subprocess.run(["hermes", "profile", "delete", "-y", profile_name], capture_output=True)
        sys.exit(1)

if __name__ == "__main__":
    backup_hermes_profile()
