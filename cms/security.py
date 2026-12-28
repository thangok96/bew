"""
Security, Authentication (Argon2id), RBAC, CSRF, Rate Limiting,
HTML Sanitization, SSRF Guard, Upload Validation & Audit/Revision Helpers.
"""

from __future__ import annotations

import datetime
import hashlib
import hmac
import ipaddress
import json
import os
import pathlib
import re
import secrets
import socket
import threading
import time
import urllib.parse
from typing import Any, Optional

from argon2 import PasswordHasher, Type as Argon2Type
from argon2.exceptions import VerifyMismatchError, VerificationError, InvalidHashError
from bs4 import BeautifulSoup, Comment
from fastapi import HTTPException, Request

from cms.db import (
    ROOT_DIR,
    STORAGE_DIR,
    db_session,
    parse_json_col,
    row_to_dict,
    utc_now_iso,
)

# Argon2id password hasher
PASSWORD_HASHER = PasswordHasher(
    time_cost=2,
    memory_cost=65536,
    parallelism=2,
    hash_len=32,
    salt_len=16,
    type=Argon2Type.ID,
)

SESSION_COOKIE_NAME = "pmb_admin_sid"
SESSION_TTL_HOURS = 12
SESSION_REMEMBER_DAYS = 7

# ---------------------------------------------------------------------------
# Permissions Catalog & System Roles
# ---------------------------------------------------------------------------
ALL_PERMISSIONS: list[tuple[str, str, str]] = [
    ("dashboard.view", "Tổng quan", "Xem Dashboard tổng quan"),
    ("reports.view", "Tổng quan", "Xem báo cáo thống kê"),
    ("products.view", "Sản phẩm", "Xem danh sách & chi tiết sản phẩm"),
    ("products.create", "Sản phẩm", "Thêm sản phẩm mới"),
    ("products.edit", "Sản phẩm", "Chỉnh sửa sản phẩm"),
    ("products.delete", "Sản phẩm", "Ẩn / Lưu trữ / Xóa sản phẩm"),
    ("products.bulk", "Sản phẩm", "Chỉnh sửa hàng loạt & Import/Export Excel/CSV"),
    ("pricing.edit", "Sản phẩm", "Quản lý & cập nhật giá hàng loạt"),
    ("inventory.edit", "Sản phẩm", "Quản lý tồn kho & biến thể"),
    ("collections.manage", "Sản phẩm", "Quản lý danh mục sản phẩm"),
    ("brands.manage", "Sản phẩm", "Quản lý thương hiệu"),
    ("attributes.manage", "Sản phẩm", "Quản lý thuộc tính sản phẩm"),
    ("orders.view", "Bán hàng", "Xem danh sách & chi tiết đơn hàng"),
    ("orders.create", "Bán hàng", "Tạo đơn hàng thủ công"),
    ("orders.edit", "Bán hàng", "Cập nhật trạng thái & xử lý đơn hàng"),
    ("orders.export", "Bán hàng", "Xuất danh sách đơn hàng CSV/Excel"),
    ("customers.view", "Bán hàng", "Xem danh sách khách hàng"),
    ("customers.edit", "Bán hàng", "Thêm / Sửa khách hàng"),
    ("customers.export", "Bán hàng", "Xuất dữ liệu khách hàng"),
    ("inquiries.manage", "Bán hàng", "Quản lý yêu cầu tư vấn"),
    ("promotions.manage", "Marketing", "Quản lý khuyến mãi & mã giảm giá"),
    ("website.edit", "Website", "Sử dụng Visual Website Editor & bố cục trang"),
    ("menus.manage", "Website", "Quản lý Header & Menu điều hướng"),
    ("banners.manage", "Website", "Quản lý Banner & Slider"),
    ("videos.manage", "Website", "Quản lý Video Shopping"),
    ("media.manage", "Website", "Quản lý thư viện hình ảnh & video"),
    ("articles.manage", "Website", "Quản lý bài viết & tin tức"),
    ("pages.manage", "Website", "Quản lý trang nội dung tĩnh"),
    ("showrooms.manage", "Website", "Quản lý showroom & thông tin liên hệ"),
    ("seo.manage", "Website", "Quản lý SEO & Redirect 301"),
    ("theme.manage", "Website", "Quản lý giao diện & Design System"),
    ("settings.manage", "Hệ thống", "Cấu hình chung website"),
    ("users.manage", "Hệ thống", "Quản lý tài khoản & phân quyền"),
    ("audit.view", "Hệ thống", "Xem nhật ký hoạt động & lịch sử phiên bản"),
    ("backup.manage", "Hệ thống", "Sao lưu & khôi phục dữ liệu"),
]
ALL_PERMISSION_CODES = [p[0] for p in ALL_PERMISSIONS]

SYSTEM_ROLES: list[dict[str, Any]] = [
    {
        "code": "owner",
        "name": "Owner (Chủ sở hữu)",
        "description": "Toàn quyền quản trị hệ thống, phân quyền, khôi phục sao lưu và cấu hình cao nhất.",
        "permissions": ["*"],
    },
    {
        "code": "administrator",
        "name": "Administrator (Quản trị viên)",
        "description": "Quản trị toàn bộ sản phẩm, đơn hàng, nội dung, giao diện và tài khoản nhân viên.",
        "permissions": ALL_PERMISSION_CODES,
    },
    {
        "code": "product_manager",
        "name": "Quản lý sản phẩm",
        "description": "Quản lý danh mục, sản phẩm, biến thể, giá bán, tồn kho, thương hiệu và khuyến mãi.",
        "permissions": [
            "dashboard.view",
            "products.view",
            "products.create",
            "products.edit",
            "products.delete",
            "products.bulk",
            "pricing.edit",
            "inventory.edit",
            "collections.manage",
            "brands.manage",
            "attributes.manage",
            "promotions.manage",
            "media.manage",
            "seo.manage",
        ],
    },
    {
        "code": "order_manager",
        "name": "Quản lý đơn hàng",
        "description": "Xử lý đơn hàng, theo dõi giao vận, quản lý khách hàng, yêu cầu tư vấn và báo cáo bán hàng.",
        "permissions": [
            "dashboard.view",
            "reports.view",
            "products.view",
            "inventory.edit",
            "orders.view",
            "orders.create",
            "orders.edit",
            "orders.export",
            "customers.view",
            "customers.edit",
            "customers.export",
            "inquiries.manage",
        ],
    },
    {
        "code": "content_editor",
        "name": "Biên tập nội dung",
        "description": "Quản trị bài viết, trang tĩnh, banner, video, menu, showroom, SEO và trình chỉnh sửa trực quan.",
        "permissions": [
            "dashboard.view",
            "products.view",
            "website.edit",
            "menus.manage",
            "banners.manage",
            "videos.manage",
            "media.manage",
            "articles.manage",
            "pages.manage",
            "showrooms.manage",
            "seo.manage",
            "theme.manage",
        ],
    },
    {
        "code": "sales_staff",
        "name": "Nhân viên bán hàng",
        "description": "Tạo đơn hàng, chăm sóc khách hàng, xử lý yêu cầu tư vấn và tra cứu sản phẩm.",
        "permissions": [
            "dashboard.view",
            "products.view",
            "orders.view",
            "orders.create",
            "orders.edit",
            "customers.view",
            "customers.edit",
            "inquiries.manage",
        ],
    },
]


def ensure_system_roles(conn) -> None:
    now = utc_now_iso()
    for role in SYSTEM_ROLES:
        existing = conn.execute(
            "SELECT id FROM roles WHERE code = ?", (role["code"],)
        ).fetchone()
        perms_json = json.dumps(role["permissions"], ensure_ascii=False)
        if not existing:
            conn.execute(
                """
                INSERT INTO roles (code, name, description, permissions_json, is_system, created_at)
                VALUES (?, ?, ?, ?, 1, ?)
                """,
                (role["code"], role["name"], role["description"], perms_json, now),
            )
        else:
            conn.execute(
                "UPDATE roles SET name = ?, description = ?, permissions_json = ? WHERE code = ?",
                (role["name"], role["description"], perms_json, role["code"]),
            )


def get_or_create_session_secret() -> str:
    env_sec = os.environ.get("PMB_SESSION_SECRET", "").strip()
    if len(env_sec) >= 32:
        return env_sec
    turso_tok = os.environ.get("TURSO_AUTH_TOKEN", "").strip()
    if turso_tok and (os.environ.get("VERCEL") or os.environ.get("VERCEL_ENV")):
        return hashlib.sha256(f"pmb-vercel:{turso_tok}".encode("utf-8")).hexdigest()
    STORAGE_DIR.mkdir(parents=True, exist_ok=True)
    secret_file = STORAGE_DIR / ".session_secret"
    if secret_file.exists():
        val = secret_file.read_text(encoding="utf-8").strip()
        if len(val) >= 32:
            return val
    val = secrets.token_hex(48)
    secret_file.write_text(val, encoding="utf-8")
    return val


def hash_password(password: str) -> str:
    return PASSWORD_HASHER.hash(password)


def verify_password(password_hash: str, password: str) -> bool:
    try:
        return PASSWORD_HASHER.verify(password_hash, password)
    except (VerifyMismatchError, VerificationError, InvalidHashError):
        return False


def hash_session_token(raw_token: str) -> str:
    secret = get_or_create_session_secret()
    return hmac.new(secret.encode("utf-8"), raw_token.encode("utf-8"), hashlib.sha256).hexdigest()


def get_client_ip(request: Request) -> str:
    fwd = request.headers.get("x-forwarded-for")
    if fwd:
        return fwd.split(",")[0].strip()[:64]
    if request.client and request.client.host:
        return str(request.client.host)[:64]
    return "127.0.0.1"


# ---------------------------------------------------------------------------
# Rate Limiting (DB-backed so restarts don't reset lockouts)
# ---------------------------------------------------------------------------
LOGIN_MAX_ATTEMPTS = 8
LOGIN_WINDOW_SECONDS = 900  # 15 min
LOGIN_BLOCK_SECONDS = 600   # 10 min


def check_login_rate_limit(conn, rate_key: str) -> None:
    now = datetime.datetime.now(datetime.timezone.utc)
    row = conn.execute(
        "SELECT attempts, window_start, blocked_until FROM login_rate_limits WHERE rate_key = ?",
        (rate_key,),
    ).fetchone()
    if not row:
        return
    if row["blocked_until"]:
        blocked_dt = datetime.datetime.fromisoformat(row["blocked_until"])
        if blocked_dt > now:
            remain = max(1, int((blocked_dt - now).total_seconds()))
            raise HTTPException(
                status_code=429,
                detail=f"Đăng nhập sai quá nhiều lần. Vui lòng thử lại sau {remain} giây.",
            )


def record_login_failure(conn, rate_key: str) -> None:
    now = datetime.datetime.now(datetime.timezone.utc)
    now_iso = now.replace(microsecond=0).isoformat()
    row = conn.execute(
        "SELECT attempts, window_start FROM login_rate_limits WHERE rate_key = ?",
        (rate_key,),
    ).fetchone()
    if not row:
        conn.execute(
            "INSERT INTO login_rate_limits (rate_key, attempts, window_start, blocked_until) VALUES (?, 1, ?, NULL)",
            (rate_key, now_iso),
        )
        return

    win_dt = datetime.datetime.fromisoformat(row["window_start"])
    if (now - win_dt).total_seconds() > LOGIN_WINDOW_SECONDS:
        attempts = 1
        win_start = now_iso
    else:
        attempts = int(row["attempts"]) + 1
        win_start = row["window_start"]

    blocked_until = None
    if attempts >= LOGIN_MAX_ATTEMPTS:
        blocked_until = (now + datetime.timedelta(seconds=LOGIN_BLOCK_SECONDS)).replace(microsecond=0).isoformat()

    conn.execute(
        "UPDATE login_rate_limits SET attempts = ?, window_start = ?, blocked_until = ? WHERE rate_key = ?",
        (attempts, win_start, blocked_until, rate_key),
    )


def clear_login_rate_limit(conn, rate_key: str) -> None:
    conn.execute("DELETE FROM login_rate_limits WHERE rate_key = ?", (rate_key,))


# ---------------------------------------------------------------------------
# Session & RBAC Verification
# ---------------------------------------------------------------------------
def has_any_owner() -> bool:
    with db_session() as conn:
        row = conn.execute(
            """
            SELECT COUNT(*) AS cnt
            FROM users u
            JOIN roles r ON r.id = u.role_id
            WHERE r.code = 'owner' AND u.is_active = 1
            """
        ).fetchone()
        return bool(row and row["cnt"] > 0)


def create_session_record(conn, user_id: int, ip: str, user_agent: str, remember: bool = False) -> tuple[str, str, int]:
    raw_token = secrets.token_urlsafe(48)
    token_hash = hash_session_token(raw_token)
    csrf_token = secrets.token_urlsafe(32)
    now = datetime.datetime.now(datetime.timezone.utc)
    ttl_sec = (SESSION_REMEMBER_DAYS * 86400) if remember else (SESSION_TTL_HOURS * 3600)
    expires_at = (now + datetime.timedelta(seconds=ttl_sec)).replace(microsecond=0).isoformat()
    conn.execute(
        """
        INSERT INTO sessions (token_hash, user_id, csrf_token, ip_address, user_agent, expires_at, created_at)
        VALUES (?, ?, ?, ?, ?, ?, ?)
        """,
        (token_hash, user_id, csrf_token, ip[:64], user_agent[:240], expires_at, now.replace(microsecond=0).isoformat()),
    )
    return raw_token, csrf_token, ttl_sec


def resolve_user_permissions(role_code: str, role_perms_json: str, custom_perms_json: Optional[str]) -> set[str]:
    if role_code == "owner":
        return set(ALL_PERMISSION_CODES) | {"*"}
    if custom_perms_json is not None and custom_perms_json != "":
        custom = parse_json_col(custom_perms_json, [])
        return set(custom)
    role_perms = parse_json_col(role_perms_json, [])
    if "*" in role_perms:
        return set(ALL_PERMISSION_CODES) | {"*"}
    return set(role_perms)


_SESSION_CACHE: dict[str, tuple[float, dict[str, Any]]] = {}
_SESSION_CACHE_TTL = 20.0
_SESSION_CACHE_LOCK = threading.Lock()


def invalidate_session_cache() -> None:
    """Drop cached admin sessions (call after logout / password change / user disable)."""
    with _SESSION_CACHE_LOCK:
        _SESSION_CACHE.clear()


def get_current_admin_optional(request: Request) -> Optional[dict[str, Any]]:
    raw_token = request.cookies.get(SESSION_COOKIE_NAME)
    if not raw_token:
        return None
    token_hash = hash_session_token(raw_token)
    now_iso = utc_now_iso()
    mono = time.monotonic()
    with _SESSION_CACHE_LOCK:
        hit = _SESSION_CACHE.get(token_hash)
    if hit and hit[0] > mono and hit[1].get("expires_at", "") >= now_iso:
        return dict(hit[1])
    with db_session() as conn:
        row = conn.execute(
            """
            SELECT s.token_hash, s.csrf_token, s.expires_at,
                   u.id, u.username, u.email, u.full_name, u.is_active, u.custom_permissions_json,
                   r.id AS role_id, r.code AS role_code, r.name AS role_name, r.permissions_json AS role_perms_json
            FROM sessions s
            JOIN users u ON u.id = s.user_id
            JOIN roles r ON r.id = u.role_id
            WHERE s.token_hash = ?
            """,
            (token_hash,),
        ).fetchone()
        if not row:
            return None
        if row["expires_at"] < now_iso or not row["is_active"]:
            conn.execute("DELETE FROM sessions WHERE token_hash = ?", (token_hash,))
            return None
        d = row_to_dict(row)
        d["permissions"] = sorted(
            resolve_user_permissions(d["role_code"], d["role_perms_json"], d["custom_permissions_json"])
        )
        with _SESSION_CACHE_LOCK:
            if len(_SESSION_CACHE) > 256:
                _SESSION_CACHE.clear()
            _SESSION_CACHE[token_hash] = (mono + _SESSION_CACHE_TTL, dict(d))
        return d


def require_admin(request: Request, permission: Optional[str] = None, check_csrf: bool = True) -> dict[str, Any]:
    user = get_current_admin_optional(request)
    if not user:
        raise HTTPException(status_code=401, detail="Phiên đăng nhập không hợp lệ hoặc đã hết hạn.")

    if check_csrf and request.method.upper() in ("POST", "PUT", "PATCH", "DELETE"):
        header_token = request.headers.get("x-csrf-token") or ""
        if not header_token or not hmac.compare_digest(header_token, user["csrf_token"]):
            raise HTTPException(status_code=403, detail="CSRF token không hợp lệ. Vui lòng tải lại trang.")

    if permission:
        perms = set(user["permissions"])
        if "*" not in perms and permission not in perms:
            raise HTTPException(
                status_code=403,
                detail=f"Bạn không có quyền thực hiện thao tác này ({permission}).",
            )
    return user


# ---------------------------------------------------------------------------
# Audit Log & Revisions
# ---------------------------------------------------------------------------
def log_audit(
    conn,
    user: Optional[dict[str, Any]],
    action: str,
    entity_type: str,
    entity_id: Any = "",
    summary: str = "",
    old_value: Any = None,
    new_value: Any = None,
    ip: str = "",
) -> None:
    uid = user["id"] if user else None
    uname = user["username"] if user else "system"
    conn.execute(
        """
        INSERT INTO audit_logs
            (user_id, username, action, entity_type, entity_id, summary, old_value_json, new_value_json, ip_address, created_at)
        VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        """,
        (
            uid,
            uname,
            action,
            entity_type,
            str(entity_id or ""),
            summary[:400],
            json.dumps(old_value, ensure_ascii=False, default=str) if old_value is not None else None,
            json.dumps(new_value, ensure_ascii=False, default=str) if new_value is not None else None,
            ip[:64],
            utc_now_iso(),
        ),
    )


def save_revision(
    conn,
    entity_type: str,
    entity_id: Any,
    snapshot: Any,
    summary: str,
    user: Optional[dict[str, Any]] = None,
) -> None:
    uid = user["id"] if user else None
    uname = user["username"] if user else "system"
    conn.execute(
        """
        INSERT INTO revisions (entity_type, entity_id, snapshot_json, summary, user_id, username, created_at)
        VALUES (?, ?, ?, ?, ?, ?, ?)
        """,
        (
            entity_type,
            str(entity_id),
            json.dumps(snapshot, ensure_ascii=False, default=str),
            summary[:300],
            uid,
            uname,
            utc_now_iso(),
        ),
    )


# ---------------------------------------------------------------------------
# HTML Sanitizer (XSS Protection for WYSIWYG Content)
# ---------------------------------------------------------------------------
ALLOWED_TAGS = {
    "p", "br", "hr", "div", "span", "strong", "b", "em", "i", "u", "s", "del", "mark",
    "h1", "h2", "h3", "h4", "h5", "h6", "blockquote", "pre", "code",
    "ul", "ol", "li", "a", "img", "figure", "figcaption",
    "table", "thead", "tbody", "tfoot", "tr", "th", "td", "caption",
    "video", "source", "iframe",
}
ALLOWED_ATTRS = {
    "href", "src", "alt", "title", "width", "height", "class", "style",
    "target", "rel", "colspan", "rowspan", "controls", "poster", "type",
    "loading", "allow", "allowfullscreen", "frameborder",
}
SAFE_IFRAME_HOSTS = {"www.youtube.com", "youtube.com", "www.youtube-nocookie.com", "player.vimeo.com", "maps.google.com", "www.google.com"}
DANGEROUS_CSS_RE = re.compile(r"expression\s*\(|javascript:|vbscript:|url\s*\(\s*['\"]?\s*javascript:", re.I)


def sanitize_html(raw_html: str) -> str:
    if not raw_html:
        return ""
    soup = BeautifulSoup(f'<div id="__san__">{raw_html}</div>', "lxml")
    root = soup.find("div", id="__san__") or soup
    for comment in list(root.find_all(string=lambda t: isinstance(t, Comment))):
        comment.extract()
    for tag in list(root.find_all(True)):
        name = tag.name.lower()
        if name in ("script", "style", "object", "embed", "applet", "form", "input", "button", "textarea", "select", "meta", "link", "base"):
            tag.decompose()
            continue
        if name not in ALLOWED_TAGS:
            tag.unwrap()
            continue
        if name == "iframe":
            src = (tag.get("src") or "").strip()
            parsed = urllib.parse.urlparse(src if not src.startswith("//") else "https:" + src)
            if parsed.hostname not in SAFE_IFRAME_HOSTS:
                tag.decompose()
                continue
        for attr in list(tag.attrs.keys()):
            al = attr.lower()
            if al.startswith("on") or al not in ALLOWED_ATTRS:
                del tag.attrs[attr]
                continue
            val = tag.attrs[attr]
            if isinstance(val, list):
                val_str = " ".join(str(x) for x in val)
            else:
                val_str = str(val)
            if al in ("href", "src", "poster"):
                low = val_str.strip().lower()
                if low.startswith(("javascript:", "vbscript:", "data:text/html", "data:image/svg")):
                    del tag.attrs[attr]
            elif al == "style":
                if DANGEROUS_CSS_RE.search(val_str):
                    del tag.attrs[attr]
        if name == "a" and tag.get("target") == "_blank":
            tag["rel"] = "noopener noreferrer"
    return "".join(str(c) for c in root.contents).strip()


# ---------------------------------------------------------------------------
# SSRF Protection & File Upload Validation
# ---------------------------------------------------------------------------
def validate_external_url_ssrf(url: str) -> str:
    """Reject non-HTTP(S) schemes and any hostname resolving to private/loopback/link-local IPs."""
    raw = (url or "").strip()
    parsed = urllib.parse.urlparse(raw)
    if parsed.scheme not in ("http", "https") or not parsed.hostname:
        raise HTTPException(status_code=400, detail="URL không hợp lệ (chỉ chấp nhận http/https).")
    host = parsed.hostname.lower()
    if host in ("localhost", "127.0.0.1", "0.0.0.0", "::1") or host.endswith(".local") or host.endswith(".internal"):
        raise HTTPException(status_code=400, detail="Không được phép tải URL thuộc địa chỉ mạng nội bộ.")
    try:
        infos = socket.getaddrinfo(host, parsed.port or (443 if parsed.scheme == "https" else 80))
    except socket.gaierror:
        raise HTTPException(status_code=400, detail="Không phân giải được tên miền từ URL đã nhập.")
    for info in infos:
        ip_str = info[4][0]
        ip_obj = ipaddress.ip_address(ip_str)
        if (
            ip_obj.is_private
            or ip_obj.is_loopback
            or ip_obj.is_link_local
            or ip_obj.is_multicast
            or ip_obj.is_reserved
            or ip_obj.is_unspecified
        ):
            raise HTTPException(status_code=400, detail="Bị chặn bởi chính sách bảo mật SSRF (IP nội bộ/riêng tư).")
    return raw


ALLOWED_IMAGE_EXTS = {".jpg", ".jpeg", ".png", ".webp", ".gif"}
ALLOWED_VIDEO_EXTS = {".mp4", ".webm"}
MAX_IMAGE_BYTES = 15 * 1024 * 1024
MAX_VIDEO_BYTES = 120 * 1024 * 1024


def validate_upload_bytes(filename: str, content_type: str, data: bytes) -> tuple[str, str, str]:
    """
    Validate extension, MIME type, magic signature, and file size.
    Returns (safe_ext, media_type, normalized_mime).
    """
    ext = pathlib.Path(filename or "").suffix.lower()
    if ext in ALLOWED_IMAGE_EXTS:
        media_type = "image"
        if len(data) == 0 or len(data) > MAX_IMAGE_BYTES:
            raise HTTPException(status_code=400, detail="Kích thước ảnh phải từ 1 byte đến 15MB.")
        # Magic bytes verification
        if data[:3] == b"\xff\xd8\xff":
            sig_ext, sig_mime = ".jpg", "image/jpeg"
        elif data[:8] == b"\x89PNG\r\n\x1a\n":
            sig_ext, sig_mime = ".png", "image/png"
        elif data[:4] == b"RIFF" and data[8:12] == b"WEBP":
            sig_ext, sig_mime = ".webp", "image/webp"
        elif data[:6] in (b"GIF87a", b"GIF89a"):
            sig_ext, sig_mime = ".gif", "image/gif"
        else:
            raise HTTPException(status_code=400, detail="Nội dung file không khớp chữ ký ảnh hợp lệ (JPEG/PNG/WebP/GIF).")
        if content_type and not content_type.lower().startswith("image/"):
            raise HTTPException(status_code=400, detail="MIME type không hợp lệ cho tệp hình ảnh.")
        return sig_ext, media_type, sig_mime

    if ext in ALLOWED_VIDEO_EXTS:
        media_type = "video"
        if len(data) == 0 or len(data) > MAX_VIDEO_BYTES:
            raise HTTPException(status_code=400, detail="Kích thước video phải từ 1 byte đến 120MB.")
        is_mp4 = len(data) >= 12 and data[4:8] == b"ftyp"
        is_webm = data[:4] == b"\x1a\x45\xdf\xa3"
        if ext == ".mp4" and not is_mp4:
            raise HTTPException(status_code=400, detail="Tệp không khớp chữ ký MP4 hợp lệ.")
        if ext == ".webm" and not is_webm:
            raise HTTPException(status_code=400, detail="Tệp không khớp chữ ký WebM hợp lệ.")
        sig_mime = "video/mp4" if is_mp4 else "video/webm"
        return ext, media_type, sig_mime

    raise HTTPException(
        status_code=400,
        detail="Định dạng file không được phép. Chỉ chấp nhận JPG, PNG, WebP, GIF, MP4, WebM.",
    )


def safe_filename(name: str, fallback: str = "file") -> str:
    stem = pathlib.Path(name or fallback).stem
    stem = re.sub(r"[^a-zA-Z0-9_-]+", "-", stem).strip("-").lower()
    return (stem or fallback)[:72]


def ensure_within_dir(target: pathlib.Path, base_dir: pathlib.Path) -> pathlib.Path:
    resolved_base = base_dir.resolve()
    resolved_target = target.resolve()
    try:
        resolved_target.relative_to(resolved_base)
    except ValueError:
        raise HTTPException(status_code=400, detail="Đường dẫn tệp không hợp lệ (path traversal bị chặn).")
    return resolved_target
