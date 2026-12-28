"""
Authentication, First-Run Owner Setup, RBAC Users & Roles, and Global Admin Search Router.
"""

from __future__ import annotations

import json
from typing import Any, Optional

from fastapi import APIRouter, HTTPException, Query, Request
from fastapi.responses import JSONResponse
from pydantic import BaseModel, Field

from cms.db import db_session, parse_json_col, row_to_dict, rows_to_list, utc_now_iso
from cms.security import (
    ALL_PERMISSIONS,
    SESSION_COOKIE_NAME,
    check_login_rate_limit,
    clear_login_rate_limit,
    create_session_record,
    ensure_system_roles,
    get_client_ip,
    get_current_admin_optional,
    invalidate_session_cache,
    has_any_owner,
    hash_password,
    hash_session_token,
    log_audit,
    record_login_failure,
    require_admin,
    verify_password,
)

router = APIRouter(prefix="/api/admin", tags=["admin-auth"])


class LoginBody(BaseModel):
    username: str = Field(..., min_length=1, max_length=80)
    password: str = Field(..., min_length=1, max_length=200)
    remember: bool = False


class SetupOwnerBody(BaseModel):
    username: str = Field(..., min_length=3, max_length=60)
    password: str = Field(..., min_length=4, max_length=200)
    full_name: str = Field("Chủ sở hữu Piano Miền Bắc", max_length=120)
    email: str = Field("", max_length=120)


class ChangePasswordBody(BaseModel):
    current_password: str = Field(..., min_length=1)
    new_password: str = Field(..., min_length=4, max_length=200)


class UserCreateBody(BaseModel):
    username: str = Field(..., min_length=3, max_length=60)
    password: str = Field(..., min_length=4, max_length=200)
    full_name: str = Field("", max_length=120)
    email: str = Field("", max_length=120)
    role_code: str = Field("sales_staff")
    custom_permissions: Optional[list[str]] = None
    is_active: bool = True


class UserUpdateBody(BaseModel):
    full_name: Optional[str] = None
    email: Optional[str] = None
    role_code: Optional[str] = None
    custom_permissions: Optional[list[str]] = None
    use_role_defaults: bool = False
    is_active: Optional[bool] = None
    new_password: Optional[str] = None


# ---------------------------------------------------------------------------
# Auth Endpoints
# ---------------------------------------------------------------------------
@router.get("/auth/status")
def auth_status(request: Request):
    owner_exists = has_any_owner()
    user = get_current_admin_optional(request)
    if not user:
        return {
            "authenticated": False,
            "needs_setup": not owner_exists,
            "user": None,
        }
    return {
        "authenticated": True,
        "needs_setup": False,
        "csrf_token": user["csrf_token"],
        "user": {
            "id": user["id"],
            "username": user["username"],
            "full_name": user["full_name"],
            "email": user["email"],
            "role_code": user["role_code"],
            "role_name": user["role_name"],
            "permissions": user["permissions"],
        },
    }


@router.post("/auth/setup")
def first_run_setup(body: SetupOwnerBody, request: Request):
    """First-run Owner setup — automatically disabled permanently once any Owner exists."""
    if has_any_owner():
        raise HTTPException(
            status_code=403,
            detail="Hệ thống đã có tài khoản Owner. Đăng ký quản trị công khai đã bị vô hiệu hóa.",
        )
    ip = get_client_ip(request)
    ua = request.headers.get("user-agent") or ""
    now = utc_now_iso()
    uname = body.username.strip()
    pw_hash = hash_password(body.password)

    with db_session() as conn:
        ensure_system_roles(conn)
        role_row = conn.execute("SELECT id FROM roles WHERE code = 'owner'").fetchone()
        if not role_row:
            raise HTTPException(status_code=500, detail="Thiếu vai trò Owner.")
        if conn.execute("SELECT id FROM users WHERE username = ?", (uname,)).fetchone():
            raise HTTPException(status_code=400, detail="Tên đăng nhập đã tồn tại.")
        cur = conn.execute(
            """
            INSERT INTO users (username, email, full_name, password_hash, role_id, is_active, created_at, updated_at)
            VALUES (?, ?, ?, ?, ?, 1, ?, ?)
            """,
            (uname, body.email.strip(), body.full_name.strip() or uname, pw_hash, role_row["id"], now, now),
        )
        uid = int(cur.lastrowid)
        raw_token, csrf_token, ttl_sec = create_session_record(conn, uid, ip, ua, remember=True)
        log_audit(conn, {"id": uid, "username": uname}, "owner_setup", "user", uid, f"Khởi tạo tài khoản Owner '{uname}'", ip=ip)

    resp = JSONResponse({"ok": True, "csrf_token": csrf_token, "username": uname})
    resp.set_cookie(
        SESSION_COOKIE_NAME,
        raw_token,
        httponly=True,
        samesite="lax",
        max_age=ttl_sec,
        path="/",
    )
    return resp


@router.post("/auth/login")
def admin_login(body: LoginBody, request: Request):
    ip = get_client_ip(request)
    ua = request.headers.get("user-agent") or ""
    uname = body.username.strip()
    ip_key = f"ip:{ip}"
    user_key = f"user:{uname.lower()}"

    with db_session() as conn:
        check_login_rate_limit(conn, ip_key)
        check_login_rate_limit(conn, user_key)

        row = conn.execute(
            """
            SELECT u.*, r.code AS role_code, r.name AS role_name, r.permissions_json AS role_perms_json
            FROM users u
            JOIN roles r ON r.id = u.role_id
            WHERE lower(u.username) = lower(?)
            """,
            (uname,),
        ).fetchone()

        if not row or not verify_password(row["password_hash"], body.password):
            record_login_failure(conn, ip_key)
            record_login_failure(conn, user_key)
            log_audit(conn, None, "login_failed", "auth", uname, f"Đăng nhập thất bại cho '{uname}'", ip=ip)
            raise HTTPException(status_code=401, detail="Tên đăng nhập hoặc mật khẩu không chính xác.")

        if not row["is_active"]:
            log_audit(conn, {"id": row["id"], "username": row["username"]}, "login_blocked", "auth", row["id"], "Tài khoản đã bị vô hiệu hóa", ip=ip)
            raise HTTPException(status_code=403, detail="Tài khoản này đã bị vô hiệu hóa. Liên hệ Owner để mở lại.")

        clear_login_rate_limit(conn, ip_key)
        clear_login_rate_limit(conn, user_key)

        now = utc_now_iso()
        conn.execute(
            "UPDATE users SET failed_login_attempts = 0, locked_until = NULL, last_login_at = ?, updated_at = ? WHERE id = ?",
            (now, now, row["id"]),
        )
        raw_token, csrf_token, ttl_sec = create_session_record(conn, row["id"], ip, ua, remember=body.remember)
        log_audit(conn, {"id": row["id"], "username": row["username"]}, "login_success", "auth", row["id"], "Đăng nhập trang quản trị", ip=ip)

    resp = JSONResponse(
        {
            "ok": True,
            "csrf_token": csrf_token,
            "user": {
                "id": row["id"],
                "username": row["username"],
                "full_name": row["full_name"],
                "email": row["email"],
                "role_code": row["role_code"],
                "role_name": row["role_name"],
            },
        }
    )
    resp.set_cookie(
        SESSION_COOKIE_NAME,
        raw_token,
        httponly=True,
        samesite="lax",
        max_age=ttl_sec,
        path="/",
    )
    return resp


@router.post("/auth/logout")
def admin_logout(request: Request):
    user = get_current_admin_optional(request)
    raw_token = request.cookies.get(SESSION_COOKIE_NAME)
    if raw_token:
        token_hash = hash_session_token(raw_token)
        with db_session() as conn:
            conn.execute("DELETE FROM sessions WHERE token_hash = ?", (token_hash,))
            invalidate_session_cache()
            if user:
                log_audit(conn, user, "logout", "auth", user["id"], "Đăng xuất phiên quản trị", ip=get_client_ip(request))
    resp = JSONResponse({"ok": True})
    resp.delete_cookie(SESSION_COOKIE_NAME, path="/")
    return resp


@router.post("/auth/change-password")
def change_password(body: ChangePasswordBody, request: Request):
    user = require_admin(request)
    ip = get_client_ip(request)
    with db_session() as conn:
        row = conn.execute("SELECT password_hash FROM users WHERE id = ?", (user["id"],)).fetchone()
        if not row or not verify_password(row["password_hash"], body.current_password):
            raise HTTPException(status_code=400, detail="Mật khẩu hiện tại không đúng.")
        new_hash = hash_password(body.new_password)
        conn.execute(
            "UPDATE users SET password_hash = ?, updated_at = ? WHERE id = ?",
            (new_hash, utc_now_iso(), user["id"]),
        )
        # Invalidate other sessions of this user for security
        conn.execute(
            "DELETE FROM sessions WHERE user_id = ? AND token_hash != ?",
            (user["id"], user["token_hash"]),
        )
        invalidate_session_cache()
        log_audit(conn, user, "change_password", "user", user["id"], "Đổi mật khẩu tài khoản", ip=ip)
    return {"ok": True, "message": "Đã cập nhật mật khẩu thành công."}


# ---------------------------------------------------------------------------
# Roles & Users Management (RBAC)
# ---------------------------------------------------------------------------
@router.get("/roles")
def list_roles(request: Request):
    require_admin(request, "users.manage")
    with db_session() as conn:
        roles = rows_to_list(conn.execute("SELECT * FROM roles ORDER BY id ASC").fetchall())
        for r in roles:
            r["permissions"] = parse_json_col(r.pop("permissions_json", "[]"), [])
    return {
        "roles": roles,
        "all_permissions": [
            {"code": code, "group": grp, "label": lbl}
            for code, grp, lbl in ALL_PERMISSIONS
        ],
    }


@router.get("/users")
def list_users(request: Request):
    require_admin(request, "users.manage")
    with db_session() as conn:
        rows = rows_to_list(
            conn.execute(
                """
                SELECT u.id, u.username, u.email, u.full_name, u.is_active,
                       u.custom_permissions_json, u.last_login_at, u.created_at, u.updated_at,
                       r.code AS role_code, r.name AS role_name, r.permissions_json AS role_perms_json
                FROM users u
                JOIN roles r ON r.id = u.role_id
                ORDER BY u.id ASC
                """
            ).fetchall()
        )
        for u in rows:
            u["role_permissions"] = parse_json_col(u.pop("role_perms_json", "[]"), [])
            cp = u.pop("custom_permissions_json", None)
            u["custom_permissions"] = parse_json_col(cp, None) if cp else None
    return {"users": rows}


@router.post("/users")
def create_user(body: UserCreateBody, request: Request):
    actor = require_admin(request, "users.manage")
    ip = get_client_ip(request)
    if body.role_code == "owner" and actor["role_code"] != "owner":
        raise HTTPException(status_code=403, detail="Chỉ tài khoản Owner mới có thể tạo thêm Owner.")
    if body.custom_permissions is not None and actor["role_code"] != "owner":
        raise HTTPException(status_code=403, detail="Chỉ tài khoản Owner mới có thể tùy chỉnh quyền chi tiết từng tài khoản.")

    now = utc_now_iso()
    uname = body.username.strip()
    with db_session() as conn:
        role = conn.execute("SELECT id, code FROM roles WHERE code = ?", (body.role_code,)).fetchone()
        if not role:
            raise HTTPException(status_code=400, detail="Vai trò không hợp lệ.")
        if conn.execute("SELECT id FROM users WHERE lower(username) = lower(?)", (uname,)).fetchone():
            raise HTTPException(status_code=400, detail="Tên đăng nhập đã tồn tại.")
        pw_hash = hash_password(body.password)
        cp_json = json.dumps(body.custom_permissions, ensure_ascii=False) if body.custom_permissions is not None else None
        cur = conn.execute(
            """
            INSERT INTO users (username, email, full_name, password_hash, role_id, custom_permissions_json, is_active, created_at, updated_at)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (uname, body.email.strip(), body.full_name.strip() or uname, pw_hash, role["id"], cp_json, 1 if body.is_active else 0, now, now),
        )
        uid = int(cur.lastrowid)
        log_audit(conn, actor, "user_create", "user", uid, f"Tạo tài khoản '{uname}' ({body.role_code})", new_value={"username": uname, "role_code": body.role_code}, ip=ip)
    return {"ok": True, "id": uid}


@router.patch("/users/{user_id}")
def update_user(user_id: int, body: UserUpdateBody, request: Request):
    actor = require_admin(request, "users.manage")
    ip = get_client_ip(request)
    now = utc_now_iso()

    with db_session() as conn:
        target = conn.execute(
            "SELECT u.*, r.code AS role_code FROM users u JOIN roles r ON r.id = u.role_id WHERE u.id = ?",
            (user_id,),
        ).fetchone()
        if not target:
            raise HTTPException(status_code=404, detail="Không tìm thấy tài khoản.")
        if target["role_code"] == "owner" and actor["role_code"] != "owner":
            raise HTTPException(status_code=403, detail="Không có quyền chỉnh sửa tài khoản Owner.")
        if target["id"] == actor["id"] and body.is_active is False:
            raise HTTPException(status_code=400, detail="Không thể tự vô hiệu hóa tài khoản đang đăng nhập.")

        updates: dict[str, Any] = {"updated_at": now}
        if body.full_name is not None:
            updates["full_name"] = body.full_name.strip()
        if body.email is not None:
            updates["email"] = body.email.strip()
        if body.is_active is not None:
            if target["role_code"] == "owner" and not body.is_active:
                other_owners = conn.execute(
                    "SELECT COUNT(*) FROM users u JOIN roles r ON r.id = u.role_id WHERE r.code = 'owner' AND u.is_active = 1 AND u.id != ?",
                    (user_id,),
                ).fetchone()[0]
                if other_owners == 0:
                    raise HTTPException(status_code=400, detail="Hệ thống phải giữ ít nhất 1 tài khoản Owner đang hoạt động.")
            updates["is_active"] = 1 if body.is_active else 0
            if not body.is_active:
                conn.execute("DELETE FROM sessions WHERE user_id = ?", (user_id,))
                invalidate_session_cache()
        if body.role_code is not None and body.role_code != target["role_code"]:
            if (body.role_code == "owner" or target["role_code"] == "owner") and actor["role_code"] != "owner":
                raise HTTPException(status_code=403, detail="Chỉ Owner mới có thể thay đổi vai trò Owner.")
            role = conn.execute("SELECT id FROM roles WHERE code = ?", (body.role_code,)).fetchone()
            if not role:
                raise HTTPException(status_code=400, detail="Vai trò không hợp lệ.")
            updates["role_id"] = role["id"]
        if body.use_role_defaults:
            if actor["role_code"] != "owner":
                raise HTTPException(status_code=403, detail="Chỉ Owner mới được tùy chỉnh quyền riêng.")
            updates["custom_permissions_json"] = None
        elif body.custom_permissions is not None:
            if actor["role_code"] != "owner":
                raise HTTPException(status_code=403, detail="Chỉ Owner mới được tùy chỉnh quyền riêng.")
            updates["custom_permissions_json"] = json.dumps(body.custom_permissions, ensure_ascii=False)
        if body.new_password:
            if len(body.new_password) < 4:
                raise HTTPException(status_code=400, detail="Mật khẩu mới tối thiểu 4 ký tự.")
            updates["password_hash"] = hash_password(body.new_password)
            conn.execute("DELETE FROM sessions WHERE user_id = ?", (user_id,))
            invalidate_session_cache()

        set_clause = ", ".join(f"{k} = ?" for k in updates.keys())
        conn.execute(f"UPDATE users SET {set_clause} WHERE id = ?", list(updates.values()) + [user_id])
        invalidate_session_cache()
        log_audit(
            conn,
            actor,
            "user_update",
            "user",
            user_id,
            f"Cập nhật tài khoản '{target['username']}'",
            old_value={"role_code": target["role_code"], "is_active": target["is_active"]},
            new_value={k: v for k, v in updates.items() if k != "password_hash"},
            ip=ip,
        )
    return {"ok": True}


# ---------------------------------------------------------------------------
# Global Admin Search (Command Palette / Top Bar Search)
# ---------------------------------------------------------------------------
@router.get("/search")
def global_admin_search(request: Request, q: str = Query("", min_length=1)):
    require_admin(request, "dashboard.view")
    like = f"%{q.strip()}%"
    with db_session() as conn:
        products = rows_to_list(
            conn.execute(
                """
                SELECT id, title, handle, sku, vendor, price_vnd, status, featured_image
                FROM products
                WHERE is_deleted = 0 AND (title LIKE ? OR sku LIKE ? OR model LIKE ? OR handle LIKE ? OR vendor LIKE ?)
                ORDER BY updated_at DESC LIMIT 8
                """,
                (like, like, like, like, like),
            ).fetchall()
        )
        collections = rows_to_list(
            conn.execute(
                "SELECT id, title, handle, is_visible FROM collections WHERE is_deleted = 0 AND (title LIKE ? OR handle LIKE ?) LIMIT 6",
                (like, like),
            ).fetchall()
        )
        articles = rows_to_list(
            conn.execute(
                "SELECT id, title, slug, category, status FROM articles WHERE is_deleted = 0 AND (title LIKE ? OR slug LIKE ?) LIMIT 6",
                (like, like),
            ).fetchall()
        )
        orders = rows_to_list(
            conn.execute(
                "SELECT id, order_code, customer_name, customer_phone, total_vnd, status FROM orders WHERE order_code LIKE ? OR customer_name LIKE ? OR customer_phone LIKE ? ORDER BY id DESC LIMIT 6",
                (like, like, like),
            ).fetchall()
        )
        customers = rows_to_list(
            conn.execute(
                "SELECT id, full_name, phone, email FROM customers WHERE full_name LIKE ? OR phone LIKE ? OR email LIKE ? LIMIT 5",
                (like, like, like),
            ).fetchall()
        )
    return {
        "q": q,
        "products": products,
        "collections": collections,
        "articles": articles,
        "orders": orders,
        "customers": customers,
    }
