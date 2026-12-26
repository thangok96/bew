"""
Secure Terminal CLI Tool to create or update the Owner account in SQLite
using Argon2id password hashing. Never hardcodes credentials in source code.

Usage:
    python cms/setup_owner.py --username <user> --password <pass> --name "Quản trị viên"
    python cms/setup_owner.py   # Interactive prompt with hidden password input
"""

from __future__ import annotations

import argparse
import getpass
import pathlib
import sys

ROOT = pathlib.Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from cms.db import db_session, run_migrations, utc_now_iso
from cms.security import ensure_system_roles, hash_password, log_audit


def upsert_owner(username: str, password: str, full_name: str = "Chủ sở hữu Piano Miền Bắc", email: str = "") -> dict:
    uname = username.strip()
    if not uname or len(uname) < 3:
        raise ValueError("Tên đăng nhập phải có ít nhất 3 ký tự.")
    if not password or len(password) < 4:
        raise ValueError("Mật khẩu phải có ít nhất 4 ký tự.")

    run_migrations()
    now = utc_now_iso()
    pw_hash = hash_password(password)

    with db_session() as conn:
        ensure_system_roles(conn)
        owner_role = conn.execute("SELECT id FROM roles WHERE code = 'owner'").fetchone()
        if not owner_role:
            raise RuntimeError("Không tìm thấy vai trò owner trong hệ thống.")
        role_id = owner_role["id"]

        existing = conn.execute("SELECT id FROM users WHERE username = ?", (uname,)).fetchone()
        if existing:
            conn.execute(
                """
                UPDATE users
                SET password_hash = ?, role_id = ?, full_name = ?, email = ?, is_active = 1,
                    failed_login_attempts = 0, locked_until = NULL, updated_at = ?
                WHERE id = ?
                """,
                (pw_hash, role_id, full_name, email, now, existing["id"]),
            )
            uid = existing["id"]
            action = "owner_updated"
        else:
            cur = conn.execute(
                """
                INSERT INTO users (username, email, full_name, password_hash, role_id, is_active, created_at, updated_at)
                VALUES (?, ?, ?, ?, ?, 1, ?, ?)
                """,
                (uname, email, full_name, pw_hash, role_id, now, now),
            )
            uid = int(cur.lastrowid)
            action = "owner_created"

        log_audit(conn, {"id": uid, "username": uname}, action, "user", uid, f"CLI setup owner account '{uname}'")
    return {"id": uid, "username": uname, "action": action}


def main() -> None:
    parser = argparse.ArgumentParser(description="Thiết lập tài khoản Owner cho Piano Miền Bắc CMS")
    parser.add_argument("--username", help="Tên đăng nhập Owner")
    parser.add_argument("--password", help="Mật khẩu Owner (khuyến nghị bỏ trống để nhập ẩn)")
    parser.add_argument("--name", default="Chủ sở hữu Piano Miền Bắc", help="Họ tên hiển thị")
    parser.add_argument("--email", default="", help="Email liên hệ")
    args = parser.parse_args()

    username = args.username or input("Tên đăng nhập Owner: ").strip()
    password = args.password or getpass.getpass("Mật khẩu Owner: ")
    if not args.password:
        confirm = getpass.getpass("Xác nhận mật khẩu: ")
        if password != confirm:
            print("Lỗi: Mật khẩu xác nhận không khớp.", file=sys.stderr)
            sys.exit(1)

    res = upsert_owner(username, password, full_name=args.name, email=args.email)
    print(f"Hoàn tất ({res['action']}): Tài khoản Owner '{res['username']}' (ID={res['id']}) đã được lưu an toàn bằng Argon2id.")


if __name__ == "__main__":
    main()
