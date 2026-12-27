"""
Admin Content & Website Router:
- Centralized Media Library (Upload, URL SSRF-safe Import, Crop/Resize/Rotate/Compress/WebP, Restore Original, Usage Scan, Global Replace, Safe Delete)
- Banners & Hero Sliders
- Video Shopping (YouTube + Local MP4/WebM)
- Header & Footer Menus (with Broken Link Validation)
- Visual Website Editor Sections (Draft / Publish / Duplicate / Reorder / Reset)
- Theme Settings & Presets (Draft / Publish / Reset)
- Blog Articles (1,308+) & Static Pages (14) with WYSIWYG Sanitization & Revisions
- SEO & 301 Redirects
"""

from __future__ import annotations

import json
import math
import pathlib
import re
import shutil
import uuid
from typing import Any, Optional

import requests
from fastapi import APIRouter, File, Form, HTTPException, Query, Request, UploadFile
from PIL import Image
from pydantic import BaseModel, Field

from cms.backup_service import create_backup
from cms.db import IS_VERCEL, ROOT_DIR, STORAGE_DIR, db_session, parse_json_col, row_to_dict, rows_to_list, utc_now_iso
from cms.hf_storage import (
    download_from_hf,
    resolve_media_disk_path,
    safe_media_rel_path,
    upload_bytes_to_hf,
)
from cms.migrate_data import DEFAULT_HOMEPAGE_SECTIONS, DEFAULT_THEME_SETTINGS, slugify
from cms.security import (
    ensure_within_dir,
    get_client_ip,
    log_audit,
    require_admin,
    safe_filename,
    sanitize_html,
    save_revision,
    validate_external_url_ssrf,
    validate_upload_bytes,
)
from cms.store_bridge import cms_store

router = APIRouter(prefix="/api/admin", tags=["admin-content"])

MEDIA_UPLOADS_DIR = (STORAGE_DIR / "uploads") if IS_VERCEL else (ROOT_DIR / "media" / "uploads")
MEDIA_ORIGINALS_DIR = (STORAGE_DIR / "originals") if IS_VERCEL else (ROOT_DIR / "media" / "originals")


def _find_media_usages(conn, url: str) -> list[dict[str, str]]:
    if not url:
        return []
    usages: list[dict[str, str]] = []
    like = f"%{url}%"
    for r in conn.execute("SELECT id, title FROM products WHERE is_deleted = 0 AND (featured_image = ? OR images_json LIKE ?) LIMIT 40", (url, like)).fetchall():
        usages.append({"entity_type": "product", "entity_id": str(r["id"]), "label": r["title"], "field": "image"})
    for r in conn.execute("SELECT id, title FROM collections WHERE is_deleted = 0 AND (image_url = ? OR banner_url = ?) LIMIT 20", (url, url)).fetchall():
        usages.append({"entity_type": "collection", "entity_id": str(r["id"]), "label": r["title"], "field": "image"})
    for r in conn.execute("SELECT id, title FROM banners WHERE desktop_image = ? OR mobile_image = ? OR video_url = ? LIMIT 20", (url, url, url)).fetchall():
        usages.append({"entity_type": "banner", "entity_id": str(r["id"]), "label": r["title"] or f"Banner #{r['id']}", "field": "banner"})
    for r in conn.execute("SELECT id, title FROM videos WHERE video_url = ? OR thumbnail_url = ? LIMIT 20", (url, url)).fetchall():
        usages.append({"entity_type": "video", "entity_id": str(r["id"]), "label": r["title"], "field": "video"})
    for r in conn.execute("SELECT id, name FROM showrooms WHERE image_url = ? OR video_url = ? LIMIT 20", (url, url)).fetchall():
        usages.append({"entity_type": "showroom", "entity_id": str(r["id"]), "label": r["name"], "field": "showroom"})
    for r in conn.execute("SELECT id, name FROM brands WHERE logo_url = ? OR banner_url = ? LIMIT 20", (url, url)).fetchall():
        usages.append({"entity_type": "brand", "entity_id": str(r["id"]), "label": r["name"], "field": "brand"})
    for r in conn.execute("SELECT id, title FROM articles WHERE is_deleted = 0 AND (featured_image = ? OR content_html LIKE ?) LIMIT 20", (url, like)).fetchall():
        usages.append({"entity_type": "article", "entity_id": str(r["id"]), "label": r["title"], "field": "article"})
    for r in conn.execute("SELECT id, title FROM sections WHERE settings_json LIKE ? OR draft_settings_json LIKE ? LIMIT 20", (like, like)).fetchall():
        usages.append({"entity_type": "section", "entity_id": str(r["id"]), "label": r["title"], "field": "section"})
    for r in conn.execute("SELECT key FROM site_settings WHERE value_json LIKE ?", (like,)).fetchall():
        usages.append({"entity_type": "setting", "entity_id": r["key"], "label": f"Cấu hình: {r['key']}", "field": r["key"]})
    return usages


def _replace_media_url_globally(conn, old_url: str, new_url: str) -> int:
    now = utc_now_iso()
    count = 0
    for r in conn.execute("SELECT id, featured_image, images_json FROM products WHERE featured_image = ? OR images_json LIKE ?", (old_url, f"%{old_url}%")).fetchall():
        imgs = [new_url if x == old_url else x for x in parse_json_col(r["images_json"], [])]
        feat = new_url if r["featured_image"] == old_url else r["featured_image"]
        conn.execute("UPDATE products SET featured_image = ?, images_json = ?, updated_at = ? WHERE id = ?", (feat, json.dumps(imgs, ensure_ascii=False), now, r["id"]))
        count += 1
    for tbl, cols in [
        ("collections", ("image_url", "banner_url")),
        ("banners", ("desktop_image", "mobile_image", "video_url")),
        ("videos", ("video_url", "thumbnail_url")),
        ("showrooms", ("image_url", "video_url")),
        ("brands", ("logo_url", "banner_url")),
        ("articles", ("featured_image",)),
    ]:
        for col in cols:
            cur = conn.execute(f"UPDATE {tbl} SET {col} = ?, updated_at = ? WHERE {col} = ?", (new_url, now, old_url))
            count += cur.rowcount
    for r in conn.execute("SELECT id, settings_json, draft_settings_json FROM sections WHERE settings_json LIKE ? OR draft_settings_json LIKE ?", (f"%{old_url}%", f"%{old_url}%")).fetchall():
        s1 = (r["settings_json"] or "").replace(old_url, new_url)
        s2 = (r["draft_settings_json"] or "").replace(old_url, new_url) if r["draft_settings_json"] else None
        conn.execute("UPDATE sections SET settings_json = ?, draft_settings_json = ?, updated_at = ? WHERE id = ?", (s1, s2, now, r["id"]))
        count += 1
    for r in conn.execute("SELECT key, value_json FROM site_settings WHERE value_json LIKE ?", (f"%{old_url}%",)).fetchall():
        conn.execute("UPDATE site_settings SET value_json = ?, updated_at = ? WHERE key = ?", (r["value_json"].replace(old_url, new_url), now, r["key"]))
        count += 1
    return count


# ---------------------------------------------------------------------------
# MEDIA LIBRARY (§13)
# ---------------------------------------------------------------------------
@router.get("/media")
async def list_media(
    request: Request,
    q: str = Query(""),
    folder: str = Query("all"),
    media_type: str = Query("all"),
    category: str = Query("all"),
    page: int = Query(1, ge=1),
    limit: int = Query(36, ge=1, le=200),
):
    require_admin(request, "dashboard.view")
    where = ["1=1"]
    params: list[Any] = []
    if q.strip():
        like = f"%{q.strip()}%"
        where.append("(filename LIKE ? OR alt_text LIKE ? OR url LIKE ?)")
        params.extend([like, like, like])
    if folder and folder != "all":
        where.append("folder = ?")
        params.append(folder)
    if media_type and media_type != "all":
        where.append("media_type = ?")
        params.append(media_type)
    if category and category != "all":
        where.append("category = ?")
        params.append(category)

    where_sql = " AND ".join(where)
    with db_session() as conn:
        total = conn.execute(f"SELECT COUNT(*) FROM media WHERE {where_sql}", params).fetchone()[0]
        rows = rows_to_list(
            conn.execute(
                f"SELECT * FROM media WHERE {where_sql} ORDER BY id DESC LIMIT ? OFFSET ?",
                params + [limit, (page - 1) * limit],
            ).fetchall()
        )
        folders = [r["folder"] for r in conn.execute("SELECT DISTINCT folder FROM media ORDER BY folder").fetchall()]
    return {"items": rows, "total": total, "page": page, "total_pages": max(1, math.ceil(total / limit)), "folders": folders}


@router.get("/media/{media_id}/usage")
async def get_media_usage(media_id: int, request: Request):
    require_admin(request, "dashboard.view")
    with db_session() as conn:
        m = conn.execute("SELECT * FROM media WHERE id = ?", (media_id,)).fetchone()
        if not m:
            raise HTTPException(status_code=404, detail="Không tìm thấy tệp media.")
        usages = _find_media_usages(conn, m["url"])
    return {"media": row_to_dict(m), "usages": usages}


@router.post("/media/upload")
async def upload_media(
    request: Request,
    files: list[UploadFile] = File(...),
    folder: str = Form("uploads"),
    category: str = Form("general"),
    alt_text: str = Form(""),
):
    user = require_admin(request, "media.manage")
    ip = get_client_ip(request)
    safe_folder = safe_filename(folder, "uploads")
    target_dir = ensure_within_dir(MEDIA_UPLOADS_DIR / safe_folder, MEDIA_UPLOADS_DIR)
    target_dir.mkdir(parents=True, exist_ok=True)
    MEDIA_ORIGINALS_DIR.mkdir(parents=True, exist_ok=True)

    uploaded = []
    now = utc_now_iso()
    with db_session() as conn:
        for f in files:
            raw = await f.read()
            sig_ext, media_type, mime = validate_upload_bytes(f.filename or "file", f.content_type or "", raw)
            stem = safe_filename(f.filename or "upload", "media")
            uniq = f"{stem}-{uuid.uuid4().hex[:8]}{sig_ext}"
            dest = ensure_within_dir(target_dir / uniq, MEDIA_UPLOADS_DIR)
            dest.write_bytes(raw)

            # Save pristine backup in media/originals/ so Restore Original always works!
            orig_backup = ensure_within_dir(MEDIA_ORIGINALS_DIR / uniq, MEDIA_ORIGINALS_DIR)
            orig_backup.write_bytes(raw)

            w, h = None, None
            if media_type == "image":
                try:
                    with Image.open(dest) as im:
                        w, h = im.size
                except Exception:
                    pass

            url = f"/media/uploads/{safe_folder}/{uniq}"
            fp_rel = safe_media_rel_path(dest, f"media/uploads/{safe_folder}/{uniq}")
            orig_rel = safe_media_rel_path(orig_backup, f"media/originals/{uniq}")
            upload_bytes_to_hf(url, raw, commit_message=f"CMS upload {uniq}")
            upload_bytes_to_hf(orig_rel, raw, commit_message=f"CMS backup {uniq}")
            cur = conn.execute(
                """
                INSERT INTO media (
                    filename, original_filename, folder, file_path, original_backup_path, url,
                    mime_type, media_type, size_bytes, width, height, alt_text, category, created_by, created_at, updated_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    uniq, f.filename or uniq, safe_folder, fp_rel,
                    orig_rel, url, mime, media_type,
                    len(raw), w, h, alt_text.strip() or stem.replace("-", " "), category,
                    user["id"], now, now,
                ),
            )
            mid = int(cur.lastrowid)
            uploaded.append({"id": mid, "url": url, "filename": uniq, "media_type": media_type, "width": w, "height": h, "size_bytes": len(raw)})
            log_audit(conn, user, "media_upload", "media", mid, f"Tải lên '{uniq}' ({media_type})", ip=ip)

    try:
        from cms.global_media import register_or_refresh_media_url
        for item in uploaded:
            if item.get("media_type") == "image":
                register_or_refresh_media_url(item["url"])
    except Exception:
        pass
    return {"ok": True, "items": uploaded}


class MediaImportUrlBody(BaseModel):
    url: str
    folder: str = "uploads"
    category: str = "general"
    alt_text: str = ""


@router.post("/media/import-url")
async def import_media_url(body: MediaImportUrlBody, request: Request):
    user = require_admin(request, "media.manage")
    safe_url = validate_external_url_ssrf(body.url)
    try:
        resp = requests.get(safe_url, timeout=15, stream=True, allow_redirects=False, headers={"User-Agent": "PianoMienBacCMS/1.0"})
        if resp.status_code >= 400:
            raise HTTPException(status_code=400, detail=f"Không tải được tệp từ URL (HTTP {resp.status_code}).")
        data = b""
        for chunk in resp.iter_content(chunk_size=65536):
            data += chunk
            if len(data) > 15 * 1024 * 1024:
                raise HTTPException(status_code=400, detail="Tệp từ URL vượt quá 15MB.")
    except HTTPException:
        raise
    except Exception as exc:
        raise HTTPException(status_code=400, detail=f"Lỗi tải URL: {exc}")

    fname_guess = pathlib.Path(safe_url.split("?")[0]).name or "remote-image.jpg"
    sig_ext, media_type, mime = validate_upload_bytes(fname_guess, resp.headers.get("content-type", "").split(";")[0], data)
    safe_folder = safe_filename(body.folder, "uploads")
    target_dir = ensure_within_dir(MEDIA_UPLOADS_DIR / safe_folder, MEDIA_UPLOADS_DIR)
    target_dir.mkdir(parents=True, exist_ok=True)
    MEDIA_ORIGINALS_DIR.mkdir(parents=True, exist_ok=True)
    stem = safe_filename(fname_guess, "remote")
    uniq = f"{stem}-{uuid.uuid4().hex[:8]}{sig_ext}"
    dest = ensure_within_dir(target_dir / uniq, MEDIA_UPLOADS_DIR)
    dest.write_bytes(data)
    orig_backup = ensure_within_dir(MEDIA_ORIGINALS_DIR / uniq, MEDIA_ORIGINALS_DIR)
    orig_backup.write_bytes(data)
    w, h = None, None
    if media_type == "image":
        try:
            with Image.open(dest) as im:
                w, h = im.size
        except Exception:
            pass
    url = f"/media/uploads/{safe_folder}/{uniq}"
    fp_rel = safe_media_rel_path(dest, f"media/uploads/{safe_folder}/{uniq}")
    orig_rel = safe_media_rel_path(orig_backup, f"media/originals/{uniq}")
    upload_bytes_to_hf(url, data, commit_message=f"CMS import-url {uniq}")
    upload_bytes_to_hf(orig_rel, data, commit_message=f"CMS import-url backup {uniq}")
    now = utc_now_iso()
    with db_session() as conn:
        cur = conn.execute(
            """
            INSERT INTO media (filename, original_filename, folder, file_path, original_backup_path, url, mime_type, media_type, size_bytes, width, height, alt_text, category, created_by, created_at, updated_at)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (uniq, fname_guess, safe_folder, fp_rel, orig_rel, url, mime, media_type, len(data), w, h, body.alt_text.strip() or stem, body.category, user["id"], now, now),
        )
        mid = int(cur.lastrowid)
        log_audit(conn, user, "media_import_url", "media", mid, f"Nhập media từ URL '{safe_url}'", ip=get_client_ip(request))
    try:
        from cms.global_media import register_or_refresh_media_url
        register_or_refresh_media_url(url)
    except Exception:
        pass
    return {"ok": True, "id": mid, "url": url}


class MediaPatchBody(BaseModel):
    alt_text: Optional[str] = None
    focal_point: Optional[str] = None
    folder: Optional[str] = None
    category: Optional[str] = None
    filename: Optional[str] = None


@router.patch("/media/{media_id}")
async def update_media_meta(media_id: int, body: MediaPatchBody, request: Request):
    user = require_admin(request, "media.manage")
    now = utc_now_iso()
    with db_session() as conn:
        m = conn.execute("SELECT * FROM media WHERE id = ?", (media_id,)).fetchone()
        if not m:
            raise HTTPException(status_code=404, detail="Không tìm thấy media.")
        updates: dict[str, Any] = {"updated_at": now}
        if body.alt_text is not None:
            updates["alt_text"] = body.alt_text.strip()
        if body.focal_point is not None:
            updates["focal_point"] = body.focal_point.strip()
        if body.folder is not None:
            updates["folder"] = safe_filename(body.folder, m["folder"])
        if body.category is not None:
            updates["category"] = body.category.strip()
        set_sql = ", ".join(f"{k} = ?" for k in updates.keys())
        conn.execute(f"UPDATE media SET {set_sql} WHERE id = ?", list(updates.values()) + [media_id])
        log_audit(conn, user, "media_update", "media", media_id, f"Cập nhật thông tin media '{m['filename']}'", ip=get_client_ip(request))
    return {"ok": True}


class MediaTransformBody(BaseModel):
    rotate: int = 0            # 0, 90, 180, 270
    resize_width: Optional[int] = None
    resize_height: Optional[int] = None
    crop_x: Optional[int] = None
    crop_y: Optional[int] = None
    crop_w: Optional[int] = None
    crop_h: Optional[int] = None
    quality: int = 86
    convert_webp: bool = False


@router.post("/media/{media_id}/transform")
async def transform_media(media_id: int, body: MediaTransformBody, request: Request):
    user = require_admin(request, "media.manage")
    now = utc_now_iso()
    with db_session() as conn:
        m = conn.execute("SELECT * FROM media WHERE id = ?", (media_id,)).fetchone()
        if not m or m["media_type"] != "image":
            raise HTTPException(status_code=404, detail="Không tìm thấy tệp hình ảnh.")
        src_base = STORAGE_DIR if IS_VERCEL else ROOT_DIR
        src_path = ensure_within_dir(resolve_media_disk_path(m["file_path"]), src_base)
        if not src_path.exists():
            remote_bytes = download_from_hf(m["url"] or m["file_path"])
            if not remote_bytes:
                raise HTTPException(status_code=404, detail="Tệp vật lý không tồn tại trên đĩa hoặc CDN.")
            src_path.parent.mkdir(parents=True, exist_ok=True)
            src_path.write_bytes(remote_bytes)

        # Backup original first time if not yet backed up
        orig_backup_rel = m["original_backup_path"] or ""
        b_abs = resolve_media_disk_path(orig_backup_rel) if orig_backup_rel else None
        if not orig_backup_rel or not (b_abs and b_abs.exists()):
            MEDIA_ORIGINALS_DIR.mkdir(parents=True, exist_ok=True)
            bname = f"orig_{media_id}_{src_path.name}"
            bpath = MEDIA_ORIGINALS_DIR / bname
            shutil.copy2(src_path, bpath)
            orig_backup_rel = safe_media_rel_path(bpath, f"media/originals/{bname}")
            upload_bytes_to_hf(orig_backup_rel, bpath.read_bytes(), commit_message=f"CMS backup {bname}")

        with Image.open(src_path) as im:
            out = im.copy()
            if body.crop_w and body.crop_h and body.crop_w > 10 and body.crop_h > 10:
                x0 = max(0, int(body.crop_x or 0))
                y0 = max(0, int(body.crop_y or 0))
                x1 = min(out.width, x0 + int(body.crop_w))
                y1 = min(out.height, y0 + int(body.crop_h))
                if x1 > x0 and y1 > y0:
                    out = out.crop((x0, y0, x1, y1))
            if body.rotate in (90, 180, 270, -90):
                out = out.rotate(-body.rotate, expand=True)
            if body.resize_width or body.resize_height:
                rw = body.resize_width or int(round(out.width * (body.resize_height / out.height)))
                rh = body.resize_height or int(round(out.height * (body.resize_width / out.width)))
                out = out.resize((max(16, min(rw, 4096)), max(16, min(rh, 4096))), Image.Resampling.LANCZOS)

            new_path = src_path
            new_url = m["url"]
            new_mime = m["mime_type"]
            q = max(40, min(98, int(body.quality)))
            if body.convert_webp and src_path.suffix.lower() != ".webp":
                new_path = src_path.with_suffix(".webp")
                out.save(new_path, "WEBP", quality=q)
                new_url = str(pathlib.PurePosixPath(m["url"]).with_suffix(".webp"))
                new_mime = "image/webp"
                _replace_media_url_globally(conn, m["url"], new_url)
            else:
                ext = src_path.suffix.lower()
                if ext in (".jpg", ".jpeg"):
                    if out.mode in ("RGBA", "P"):
                        out = out.convert("RGB")
                    out.save(new_path, "JPEG", quality=q, optimize=True)
                elif ext == ".webp":
                    out.save(new_path, "WEBP", quality=q)
                else:
                    out.save(new_path, optimize=True)
            w, h = out.size

        size_b = new_path.stat().st_size
        new_rel = safe_media_rel_path(new_path, f"media/{new_url[len('/media/'):]}" if new_url.startswith("/media/") else m["file_path"])
        upload_bytes_to_hf(new_url, new_path.read_bytes(), commit_message=f"CMS transform {new_path.name}")
        conn.execute(
            """
            UPDATE media SET filename = ?, file_path = ?, original_backup_path = ?, url = ?, mime_type = ?,
                             size_bytes = ?, width = ?, height = ?, updated_at = ?
            WHERE id = ?
            """,
            (new_path.name, new_rel, orig_backup_rel, new_url, new_mime, size_b, w, h, now, media_id),
        )
        log_audit(conn, user, "media_transform", "media", media_id, f"Chỉnh sửa ảnh '{new_path.name}' ({w}x{h})", ip=get_client_ip(request))
    cms_store.reload()
    try:
        from cms.global_media import register_or_refresh_media_url
        register_or_refresh_media_url(new_url)
    except Exception:
        pass
    return {"ok": True, "url": new_url, "width": w, "height": h, "size_bytes": size_b}


@router.post("/media/{media_id}/restore-original")
async def restore_original_media(media_id: int, request: Request):
    user = require_admin(request, "media.manage")
    now = utc_now_iso()
    with db_session() as conn:
        m = conn.execute("SELECT * FROM media WHERE id = ?", (media_id,)).fetchone()
        if not m or not m["original_backup_path"]:
            raise HTTPException(status_code=400, detail="Không có bản ảnh gốc để khôi phục.")
        bpath = ensure_within_dir(resolve_media_disk_path(m["original_backup_path"]), MEDIA_ORIGINALS_DIR)
        if not bpath.exists():
            remote_orig = download_from_hf(m["original_backup_path"])
            if not remote_orig:
                raise HTTPException(status_code=404, detail="Tệp bản gốc không còn tồn tại.")
            bpath.parent.mkdir(parents=True, exist_ok=True)
            bpath.write_bytes(remote_orig)
        cur_path = ensure_within_dir(resolve_media_disk_path(m["file_path"]), STORAGE_DIR if IS_VERCEL else ROOT_DIR)
        cur_path.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(bpath, cur_path)
        upload_bytes_to_hf(m["url"], cur_path.read_bytes(), commit_message=f"CMS restore {m['filename']}")
        w, h = None, None
        try:
            with Image.open(cur_path) as im:
                w, h = im.size
        except Exception:
            pass
        conn.execute("UPDATE media SET size_bytes = ?, width = ?, height = ?, updated_at = ? WHERE id = ?", (cur_path.stat().st_size, w, h, now, media_id))
        log_audit(conn, user, "media_restore_original", "media", media_id, f"Khôi phục ảnh gốc '{m['filename']}'", ip=get_client_ip(request))
    cms_store.reload()
    try:
        from cms.global_media import register_or_refresh_media_url
        register_or_refresh_media_url(m["url"])
    except Exception:
        pass
    return {"ok": True, "width": w, "height": h}


class MediaReplaceBody(BaseModel):
    new_url: str


@router.post("/media/{media_id}/replace-all")
async def replace_media_everywhere(media_id: int, body: MediaReplaceBody, request: Request):
    user = require_admin(request, "media.manage")
    with db_session() as conn:
        m = conn.execute("SELECT * FROM media WHERE id = ?", (media_id,)).fetchone()
        if not m:
            raise HTTPException(status_code=404, detail="Không tìm thấy media.")
        cnt = _replace_media_url_globally(conn, m["url"], body.new_url.strip())
        log_audit(conn, user, "media_replace_all", "media", media_id, f"Thay thế {m['url']} -> {body.new_url.strip()} ({cnt} vị trí)", ip=get_client_ip(request))
    cms_store.reload()
    return {"ok": True, "replaced_count": cnt}


@router.delete("/media/{media_id}")
async def delete_media(
    media_id: int,
    request: Request,
    force: bool = Query(False),
    replace_with_url: str = Query(""),
):
    user = require_admin(request, "media.manage")
    with db_session() as conn:
        m = conn.execute("SELECT * FROM media WHERE id = ?", (media_id,)).fetchone()
        if not m:
            raise HTTPException(status_code=404, detail="Không tìm thấy media.")
        usages = _find_media_usages(conn, m["url"])
        if usages and not force and not replace_with_url:
            raise HTTPException(
                status_code=409,
                detail=f"Tệp này đang được sử dụng tại {len(usages)} vị trí trên website. Vui lòng chọn ảnh thay thế hoặc xác nhận xóa.",
            )
        if usages and replace_with_url:
            _replace_media_url_globally(conn, m["url"], replace_with_url.strip())
        # Only delete files physically inside media/uploads (never delete core built-in frontend/assets/images by mistake)
        if m["file_path"].startswith("media/uploads/"):
            fp = ensure_within_dir(resolve_media_disk_path(m["file_path"]), MEDIA_UPLOADS_DIR)
            if fp.exists():
                fp.unlink()
        conn.execute("DELETE FROM media WHERE id = ?", (media_id,))
        log_audit(conn, user, "media_delete", "media", media_id, f"Xóa media '{m['filename']}'", ip=get_client_ip(request))
    cms_store.reload()
    return {"ok": True}


# ---------------------------------------------------------------------------
# BANNERS & HERO SLIDER (§14)
# ---------------------------------------------------------------------------
@router.get("/banners")
async def list_banners(request: Request):
    require_admin(request, "dashboard.view")
    with db_session() as conn:
        rows = rows_to_list(conn.execute("SELECT * FROM banners ORDER BY placement, sort_order ASC, id ASC").fetchall())
    return {"items": rows}


class BannerBody(BaseModel):
    placement: str = "hero"
    title: str = ""
    subtitle: str = ""
    cta_text: str = ""
    cta_href: str = ""
    desktop_image: str = ""
    mobile_image: str = ""
    video_url: str = ""
    text_color: str = "#FFFFFF"
    button_color: str = "#801C25"
    content_align: str = "left"
    aspect_ratio: str = "wide"
    autoplay_ms: int = 6000
    transition_effect: str = "fade"
    start_at: Optional[str] = None
    end_at: Optional[str] = None
    sort_order: int = 0
    is_active: bool = True


@router.post("/banners")
async def create_banner(body: BannerBody, request: Request):
    user = require_admin(request, "banners.manage")
    now = utc_now_iso()
    with db_session() as conn:
        cur = conn.execute(
            """
            INSERT INTO banners (
                placement, title, subtitle, cta_text, cta_href, desktop_image, mobile_image, video_url,
                text_color, button_color, content_align, aspect_ratio, autoplay_ms, transition_effect,
                start_at, end_at, sort_order, is_active, created_at, updated_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                body.placement, body.title.strip(), body.subtitle.strip(), body.cta_text.strip(),
                body.cta_href.strip(), body.desktop_image.strip(), body.mobile_image.strip() or body.desktop_image.strip(),
                body.video_url.strip(), body.text_color, body.button_color, body.content_align,
                body.aspect_ratio, body.autoplay_ms, body.transition_effect,
                body.start_at or None, body.end_at or None, body.sort_order, 1 if body.is_active else 0, now, now,
            ),
        )
        bid = int(cur.lastrowid)
        log_audit(conn, user, "banner_create", "banner", bid, f"Thêm banner '{body.title}'", ip=get_client_ip(request))
    cms_store.reload()
    return {"ok": True, "id": bid}


@router.patch("/banners/{banner_id}")
async def update_banner(banner_id: int, body: BannerBody, request: Request):
    user = require_admin(request, "banners.manage")
    now = utc_now_iso()
    with db_session() as conn:
        old = conn.execute("SELECT * FROM banners WHERE id = ?", (banner_id,)).fetchone()
        if not old:
            raise HTTPException(status_code=404, detail="Không tìm thấy banner.")
        save_revision(conn, "banner", banner_id, row_to_dict(old), f"Cập nhật banner '{old['title']}'", user)
        conn.execute(
            """
            UPDATE banners SET
                placement = ?, title = ?, subtitle = ?, cta_text = ?, cta_href = ?,
                desktop_image = ?, mobile_image = ?, video_url = ?, text_color = ?, button_color = ?,
                content_align = ?, aspect_ratio = ?, autoplay_ms = ?, transition_effect = ?,
                start_at = ?, end_at = ?, sort_order = ?, is_active = ?, updated_at = ?
            WHERE id = ?
            """,
            (
                body.placement, body.title.strip(), body.subtitle.strip(), body.cta_text.strip(),
                body.cta_href.strip(), body.desktop_image.strip(), body.mobile_image.strip() or body.desktop_image.strip(),
                body.video_url.strip(), body.text_color, body.button_color, body.content_align,
                body.aspect_ratio, body.autoplay_ms, body.transition_effect,
                body.start_at or None, body.end_at or None, body.sort_order, 1 if body.is_active else 0, now, banner_id,
            ),
        )
        log_audit(conn, user, "banner_update", "banner", banner_id, f"Cập nhật banner '{body.title}'", ip=get_client_ip(request))
    cms_store.reload()
    return {"ok": True}


@router.post("/banners/{banner_id}/duplicate")
async def duplicate_banner(banner_id: int, request: Request):
    user = require_admin(request, "banners.manage")
    now = utc_now_iso()
    with db_session() as conn:
        old = conn.execute("SELECT * FROM banners WHERE id = ?", (banner_id,)).fetchone()
        if not old:
            raise HTTPException(status_code=404, detail="Không tìm thấy banner.")
        d = row_to_dict(old)
        d.pop("id")
        d["title"] = f"{d['title']} (Bản sao)"
        d["sort_order"] = int(d["sort_order"]) + 1
        d["created_at"] = now
        d["updated_at"] = now
        cols = list(d.keys())
        cur = conn.execute(f"INSERT INTO banners ({','.join(cols)}) VALUES ({','.join('?' for _ in cols)})", [d[c] for c in cols])
        nid = int(cur.lastrowid)
        log_audit(conn, user, "banner_duplicate", "banner", nid, f"Nhân bản banner #{banner_id}", ip=get_client_ip(request))
    cms_store.reload()
    return {"ok": True, "id": nid}


class ReorderIdsBody(BaseModel):
    ids: list[int]


@router.post("/banners/reorder")
async def reorder_banners(body: ReorderIdsBody, request: Request):
    user = require_admin(request, "banners.manage")
    now = utc_now_iso()
    with db_session() as conn:
        for idx, bid in enumerate(body.ids, start=1):
            conn.execute("UPDATE banners SET sort_order = ?, updated_at = ? WHERE id = ?", (idx, now, bid))
        log_audit(conn, user, "banner_reorder", "banner", "list", "Sắp xếp lại thứ tự slider/banner", ip=get_client_ip(request))
    cms_store.reload()
    return {"ok": True}


@router.delete("/banners/{banner_id}")
async def delete_banner(banner_id: int, request: Request):
    user = require_admin(request, "banners.manage")
    with db_session() as conn:
        old = conn.execute("SELECT * FROM banners WHERE id = ?", (banner_id,)).fetchone()
        if not old:
            raise HTTPException(status_code=404, detail="Không tìm thấy banner.")
        save_revision(conn, "banner", banner_id, row_to_dict(old), f"Xóa banner '{old['title']}'", user)
        conn.execute("DELETE FROM banners WHERE id = ?", (banner_id,))
        log_audit(conn, user, "banner_delete", "banner", banner_id, f"Xóa banner '{old['title']}'", ip=get_client_ip(request))
    cms_store.reload()
    return {"ok": True}


# ---------------------------------------------------------------------------
# VIDEO SHOPPING (§15)
# ---------------------------------------------------------------------------
def _extract_yt_id(url: str) -> str:
    if not url:
        return ""
    m = re.search(r"(?:youtu\.be/|youtube\.com/(?:watch\?v=|embed/|shorts/))([A-Za-z0-9_-]{11})", url)
    return m.group(1) if m else (url.strip() if re.fullmatch(r"[A-Za-z0-9_-]{11}", url.strip()) else "")


@router.get("/videos")
async def list_videos(request: Request):
    require_admin(request, "dashboard.view")
    with db_session() as conn:
        rows = rows_to_list(
            conn.execute(
                """
                SELECT v.*, p.title AS product_title, p.handle AS product_handle, p.price_vnd AS product_price
                FROM videos v
                LEFT JOIN products p ON p.id = v.related_product_id
                ORDER BY v.sort_order ASC, v.id ASC
                """
            ).fetchall()
        )
    return {"items": rows}


class VideoBody(BaseModel):
    title: str = Field(..., min_length=1, max_length=250)
    description: str = ""
    source_type: str = "youtube"  # youtube | local | url
    video_url: str = ""
    youtube_id: str = ""
    thumbnail_url: str = ""
    related_product_id: Optional[int] = None
    is_featured: bool = False
    is_active: bool = True
    sort_order: int = 0


@router.post("/videos")
async def create_video(body: VideoBody, request: Request):
    user = require_admin(request, "videos.manage")
    now = utc_now_iso()
    yt = body.youtube_id.strip() or (_extract_yt_id(body.video_url) if body.source_type == "youtube" else "")
    thumb = body.thumbnail_url.strip() or (f"https://img.youtube.com/vi/{yt}/hqdefault.jpg" if yt else "")
    with db_session() as conn:
        if body.is_featured:
            conn.execute("UPDATE videos SET is_featured = 0")
        cur = conn.execute(
            """
            INSERT INTO videos (title, description, source_type, video_url, youtube_id, thumbnail_url, related_product_id, is_featured, is_active, sort_order, created_at, updated_at)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (body.title.strip(), body.description.strip(), body.source_type, body.video_url.strip(), yt, thumb, body.related_product_id, 1 if body.is_featured else 0, 1 if body.is_active else 0, body.sort_order, now, now),
        )
        vid = int(cur.lastrowid)
        log_audit(conn, user, "video_create", "video", vid, f"Thêm video '{body.title.strip()}'", ip=get_client_ip(request))
    cms_store.reload()
    return {"ok": True, "id": vid}


@router.patch("/videos/{video_id}")
async def update_video(video_id: int, body: VideoBody, request: Request):
    user = require_admin(request, "videos.manage")
    now = utc_now_iso()
    yt = body.youtube_id.strip() or (_extract_yt_id(body.video_url) if body.source_type == "youtube" else "")
    thumb = body.thumbnail_url.strip() or (f"https://img.youtube.com/vi/{yt}/hqdefault.jpg" if yt else "")
    with db_session() as conn:
        if not conn.execute("SELECT id FROM videos WHERE id = ?", (video_id,)).fetchone():
            raise HTTPException(status_code=404, detail="Không tìm thấy video.")
        if body.is_featured:
            conn.execute("UPDATE videos SET is_featured = 0 WHERE id != ?", (video_id,))
        conn.execute(
            """
            UPDATE videos SET title = ?, description = ?, source_type = ?, video_url = ?, youtube_id = ?,
                              thumbnail_url = ?, related_product_id = ?, is_featured = ?, is_active = ?, sort_order = ?, updated_at = ?
            WHERE id = ?
            """,
            (body.title.strip(), body.description.strip(), body.source_type, body.video_url.strip(), yt, thumb, body.related_product_id, 1 if body.is_featured else 0, 1 if body.is_active else 0, body.sort_order, now, video_id),
        )
        log_audit(conn, user, "video_update", "video", video_id, f"Cập nhật video '{body.title.strip()}'", ip=get_client_ip(request))
    cms_store.reload()
    return {"ok": True}


@router.post("/videos/reorder")
async def reorder_videos(body: ReorderIdsBody, request: Request):
    user = require_admin(request, "videos.manage")
    now = utc_now_iso()
    with db_session() as conn:
        for idx, vid in enumerate(body.ids, start=1):
            conn.execute("UPDATE videos SET sort_order = ?, updated_at = ? WHERE id = ?", (idx, now, vid))
        log_audit(conn, user, "video_reorder", "video", "list", "Sắp xếp danh sách Video Shopping", ip=get_client_ip(request))
    cms_store.reload()
    return {"ok": True}


@router.delete("/videos/{video_id}")
async def delete_video(video_id: int, request: Request):
    user = require_admin(request, "videos.manage")
    with db_session() as conn:
        conn.execute("DELETE FROM videos WHERE id = ?", (video_id,))
        log_audit(conn, user, "video_delete", "video", video_id, f"Xóa video #{video_id}", ip=get_client_ip(request))
    cms_store.reload()
    return {"ok": True}


# ---------------------------------------------------------------------------
# MENUS & BROKEN LINK VALIDATOR (§12)
# ---------------------------------------------------------------------------
def _validate_menu_links(items: list[Any]) -> list[dict[str, str]]:
    warnings: list[dict[str, str]] = []

    def check_href(label: str, href: str) -> None:
        if not href:
            warnings.append({"label": label, "href": href, "reason": "Thiếu liên kết"})
            return
        if href.startswith("/collections/"):
            h = href[len("/collections/"):].split("?")[0].strip("/")
            if h not in ("all", "frontpage", "onsale", "hot-products", "vendors", "types") and h not in cms_store.collections_by_handle:
                warnings.append({"label": label, "href": href, "reason": f"Danh mục '{h}' không tồn tại hoặc đang bị ẩn"})
        elif href.startswith("/pages/"):
            s = href[len("/pages/"):].split("?")[0].strip("/")
            if s not in ("so-sanh", "lienhe") and s not in cms_store.pages_by_slug:
                warnings.append({"label": label, "href": href, "reason": f"Trang '{s}' không tồn tại hoặc đang là nháp"})
        elif href.startswith("/products/"):
            h = href[len("/products/"):].split("?")[0].strip("/")
            if h not in cms_store.products_by_handle:
                warnings.append({"label": label, "href": href, "reason": f"Sản phẩm '{h}' không tồn tại hoặc đang bị ẩn"})

    for it in items:
        if not isinstance(it, dict):
            continue
        check_href(it.get("label", ""), it.get("href", ""))
        for col in it.get("columns") or []:
            if isinstance(col, dict):
                if col.get("href"):
                    check_href(col.get("title", ""), col.get("href", ""))
                for ln in col.get("links") or []:
                    if isinstance(ln, dict):
                        check_href(ln.get("label", ""), ln.get("href", ""))
    return warnings


@router.get("/menus")
async def list_menus(request: Request):
    require_admin(request, "dashboard.view")
    with db_session() as conn:
        rows = rows_to_list(conn.execute("SELECT * FROM menus ORDER BY id ASC").fetchall())
    for m in rows:
        m["items"] = parse_json_col(m.pop("items_json", "[]"), [])
        m["warnings"] = _validate_menu_links(m["items"])
    return {"items": rows}


class MenuUpdateBody(BaseModel):
    name: Optional[str] = None
    items: list[Any]


@router.put("/menus/{code}")
async def update_menu(code: str, body: MenuUpdateBody, request: Request):
    user = require_admin(request, "menus.manage")
    now = utc_now_iso()
    with db_session() as conn:
        old = conn.execute("SELECT * FROM menus WHERE code = ?", (code,)).fetchone()
        if old:
            save_revision(conn, "menu", code, row_to_dict(old), f"Cập nhật menu '{old['name']}'", user)
            conn.execute(
                "UPDATE menus SET name = ?, items_json = ?, updated_at = ? WHERE code = ?",
                (body.name or old["name"], json.dumps(body.items, ensure_ascii=False), now, code),
            )
        else:
            conn.execute(
                "INSERT INTO menus (code, name, items_json, updated_at) VALUES (?, ?, ?, ?)",
                (code, body.name or code, json.dumps(body.items, ensure_ascii=False), now),
            )
        log_audit(conn, user, "menu_update", "menu", code, f"Cập nhật menu '{code}'", ip=get_client_ip(request))
    cms_store.reload()
    return {"ok": True, "warnings": _validate_menu_links(body.items)}


# ---------------------------------------------------------------------------
# VISUAL WEBSITE EDITOR: SECTIONS & THEME SETTINGS (§11 & §21)
# ---------------------------------------------------------------------------
@router.get("/sections")
async def list_sections(request: Request, page_key: str = Query("home")):
    require_admin(request, "dashboard.view")
    with db_session() as conn:
        rows = rows_to_list(
            conn.execute("SELECT * FROM sections WHERE page_key = ? ORDER BY COALESCE(draft_sort_order, sort_order) ASC, id ASC", (page_key,)).fetchall()
        )
    has_draft = False
    for r in rows:
        r["settings"] = parse_json_col(r.pop("settings_json", "{}"), {})
        ds = r.pop("draft_settings_json", None)
        r["draft_settings"] = parse_json_col(ds, None) if ds else None
        if r["draft_settings"] is not None or r["draft_sort_order"] is not None or r["draft_is_visible"] is not None:
            has_draft = True
    return {"items": rows, "has_draft": has_draft}


class SectionCreateBody(BaseModel):
    page_key: str = "home"
    section_type: str = "product_row"  # product_row | rich_banner | promo_grid | category_showcase | service_pillars | latest_blogs | showrooms | partners | video_shopping
    title: str = "Section mới"
    settings: dict[str, Any] = Field(default_factory=dict)


@router.post("/sections")
async def add_section(body: SectionCreateBody, request: Request):
    user = require_admin(request, "website.edit")
    now = utc_now_iso()
    skey = f"{slugify(body.section_type)}-{uuid.uuid4().hex[:6]}"
    with db_session() as conn:
        mx = conn.execute("SELECT COALESCE(MAX(sort_order), 0) FROM sections WHERE page_key = ?", (body.page_key,)).fetchone()[0]
        cfg = json.dumps(body.settings, ensure_ascii=False)
        cur = conn.execute(
            """
            INSERT INTO sections (page_key, section_key, section_type, title, sort_order, is_visible, settings_json, draft_settings_json, draft_sort_order, draft_is_visible, updated_at)
            VALUES (?, ?, ?, ?, ?, 1, ?, ?, ?, 1, ?)
            """,
            (body.page_key, skey, body.section_type, body.title.strip(), mx + 1, cfg, cfg, mx + 1, now),
        )
        sid = int(cur.lastrowid)
        log_audit(conn, user, "section_add", "section", sid, f"Thêm section '{body.title}'", ip=get_client_ip(request))
    cms_store.reload()
    return {"ok": True, "id": sid, "section_key": skey}


@router.post("/sections/{section_id}/duplicate")
async def duplicate_section(section_id: int, request: Request):
    user = require_admin(request, "website.edit")
    now = utc_now_iso()
    with db_session() as conn:
        old = conn.execute("SELECT * FROM sections WHERE id = ?", (section_id,)).fetchone()
        if not old:
            raise HTTPException(status_code=404, detail="Không tìm thấy section.")
        skey = f"{old['section_key']}-copy-{uuid.uuid4().hex[:4]}"
        cur = conn.execute(
            """
            INSERT INTO sections (page_key, section_key, section_type, title, sort_order, is_visible, settings_json, draft_settings_json, draft_sort_order, draft_is_visible, updated_at)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                old["page_key"], skey, old["section_type"], f"{old['title']} (Bản sao)",
                int(old["sort_order"]) + 1, old["is_visible"], old["settings_json"],
                old["draft_settings_json"] or old["settings_json"],
                int(old["draft_sort_order"] or old["sort_order"]) + 1,
                old["draft_is_visible"] if old["draft_is_visible"] is not None else old["is_visible"],
                now,
            ),
        )
        nid = int(cur.lastrowid)
        log_audit(conn, user, "section_duplicate", "section", nid, f"Nhân bản section '{old['title']}'", ip=get_client_ip(request))
    cms_store.reload()
    return {"ok": True, "id": nid}


class SectionDraftItem(BaseModel):
    id: int
    title: Optional[str] = None
    sort_order: int
    is_visible: bool
    settings: dict[str, Any]


class SectionsDraftBody(BaseModel):
    items: list[SectionDraftItem]
    publish_immediately: bool = False


@router.post("/sections/save")
async def save_sections(body: SectionsDraftBody, request: Request):
    user = require_admin(request, "website.edit")
    now = utc_now_iso()
    with db_session() as conn:
        if body.publish_immediately:
            snap = rows_to_list(conn.execute("SELECT * FROM sections WHERE page_key = 'home' ORDER BY sort_order").fetchall())
            save_revision(conn, "sections", "home", snap, "Xuất bản bố cục trang chủ", user)
        for it in body.items:
            cfg_json = json.dumps(it.settings, ensure_ascii=False)
            if body.publish_immediately:
                conn.execute(
                    """
                    UPDATE sections SET title = COALESCE(?, title), sort_order = ?, is_visible = ?, settings_json = ?,
                                        draft_settings_json = NULL, draft_sort_order = NULL, draft_is_visible = NULL, updated_at = ?
                    WHERE id = ?
                    """,
                    (it.title, it.sort_order, 1 if it.is_visible else 0, cfg_json, now, it.id),
                )
            else:
                conn.execute(
                    """
                    UPDATE sections SET title = COALESCE(?, title), draft_sort_order = ?, draft_is_visible = ?, draft_settings_json = ?, updated_at = ?
                    WHERE id = ?
                    """,
                    (it.title, it.sort_order, 1 if it.is_visible else 0, cfg_json, now, it.id),
                )
        act = "sections_publish" if body.publish_immediately else "sections_draft"
        log_audit(conn, user, act, "section", "home", "Xuất bản giao diện trang chủ" if body.publish_immediately else "Lưu bản nháp giao diện trang chủ", ip=get_client_ip(request))
    cms_store.reload()
    return {"ok": True, "published": body.publish_immediately}


@router.post("/sections/reset-default")
async def reset_sections_default(request: Request):
    user = require_admin(request, "website.edit")
    now = utc_now_iso()
    create_backup(scope="theme", note="Auto backup before reset homepage sections", created_by=user["username"])
    with db_session() as conn:
        snap = rows_to_list(conn.execute("SELECT * FROM sections WHERE page_key = 'home'").fetchall())
        save_revision(conn, "sections", "home", snap, "Khôi phục bố cục trang chủ mặc định", user)
        conn.execute("DELETE FROM sections WHERE page_key = 'home'")
        for skey, stype, stitle, order, vis, cfg in DEFAULT_HOMEPAGE_SECTIONS:
            conn.execute(
                """
                INSERT INTO sections (page_key, section_key, section_type, title, sort_order, is_visible, settings_json, updated_at)
                VALUES ('home', ?, ?, ?, ?, ?, ?, ?)
                """,
                (skey, stype, stitle, order, 1 if vis else 0, json.dumps(cfg, ensure_ascii=False), now),
            )
        log_audit(conn, user, "sections_reset", "section", "home", "Khôi phục bố cục trang chủ mặc định", ip=get_client_ip(request))
    cms_store.reload()
    return {"ok": True}


@router.delete("/sections/{section_id}")
async def delete_section(section_id: int, request: Request):
    user = require_admin(request, "website.edit")
    with db_session() as conn:
        old = conn.execute("SELECT title FROM sections WHERE id = ?", (section_id,)).fetchone()
        if not old:
            raise HTTPException(status_code=404, detail="Không tìm thấy section.")
        conn.execute("DELETE FROM sections WHERE id = ?", (section_id,))
        log_audit(conn, user, "section_delete", "section", section_id, f"Xóa section '{old['title']}'", ip=get_client_ip(request))
    cms_store.reload()
    return {"ok": True}


# ---------------------------------------------------------------------------
# THEME SETTINGS & PRESETS (§21)
# ---------------------------------------------------------------------------
@router.get("/theme")
async def get_theme_settings(request: Request):
    require_admin(request, "dashboard.view")
    with db_session() as conn:
        presets = rows_to_list(conn.execute("SELECT * FROM theme_settings ORDER BY is_default DESC, id ASC").fetchall())
    for p in presets:
        p["settings"] = {**DEFAULT_THEME_SETTINGS, **parse_json_col(p.pop("settings_json", "{}"), {})}
        ds = p.pop("draft_settings_json", None)
        p["draft_settings"] = {**p["settings"], **parse_json_col(ds, {})} if ds else None
    active = next((p for p in presets if p["is_active"]), presets[0] if presets else None)
    return {"active": active, "presets": presets, "defaults": DEFAULT_THEME_SETTINGS}


class ThemeSaveBody(BaseModel):
    settings: dict[str, Any]
    publish: bool = True
    preset_name: Optional[str] = None
    label: Optional[str] = None


@router.post("/theme")
async def save_theme(body: ThemeSaveBody, request: Request):
    user = require_admin(request, "theme.manage")
    now = utc_now_iso()
    merged = {**DEFAULT_THEME_SETTINGS, **body.settings}
    with db_session() as conn:
        active = conn.execute("SELECT * FROM theme_settings WHERE is_active = 1 LIMIT 1").fetchone()
        if body.preset_name and (not active or body.preset_name != active["preset_name"]):
            # Create or update named preset
            pname = slugify(body.preset_name)
            existing = conn.execute("SELECT id FROM theme_settings WHERE preset_name = ?", (pname,)).fetchone()
            if existing:
                conn.execute("UPDATE theme_settings SET label = ?, settings_json = ?, updated_at = ? WHERE id = ?", (body.label or pname, json.dumps(merged, ensure_ascii=False), now, existing["id"]))
            else:
                conn.execute(
                    "INSERT INTO theme_settings (preset_name, label, is_active, is_default, settings_json, updated_at) VALUES (?, ?, 0, 0, ?, ?)",
                    (pname, body.label or pname, json.dumps(merged, ensure_ascii=False), now),
                )
            log_audit(conn, user, "theme_preset_save", "theme", pname, f"Lưu preset giao diện '{body.label or pname}'", ip=get_client_ip(request))
        elif active:
            if body.publish:
                save_revision(conn, "theme", active["preset_name"], row_to_dict(active), "Cập nhật cấu hình giao diện", user)
                conn.execute(
                    "UPDATE theme_settings SET settings_json = ?, draft_settings_json = NULL, updated_at = ? WHERE id = ?",
                    (json.dumps(merged, ensure_ascii=False), now, active["id"]),
                )
            else:
                conn.execute(
                    "UPDATE theme_settings SET draft_settings_json = ?, updated_at = ? WHERE id = ?",
                    (json.dumps(merged, ensure_ascii=False), now, active["id"]),
                )
            log_audit(conn, user, "theme_publish" if body.publish else "theme_draft", "theme", active["preset_name"], "Xuất bản cấu hình giao diện" if body.publish else "Lưu nháp giao diện", ip=get_client_ip(request))
    cms_store.reload()
    return {"ok": True, "published": body.publish}


@router.post("/theme/activate/{preset_name}")
async def activate_theme_preset(preset_name: str, request: Request):
    user = require_admin(request, "theme.manage")
    now = utc_now_iso()
    with db_session() as conn:
        row = conn.execute("SELECT * FROM theme_settings WHERE preset_name = ?", (preset_name,)).fetchone()
        if not row:
            raise HTTPException(status_code=404, detail="Không tìm thấy preset giao diện.")
        conn.execute("UPDATE theme_settings SET is_active = 0")
        conn.execute("UPDATE theme_settings SET is_active = 1, updated_at = ? WHERE id = ?", (now, row["id"]))
        log_audit(conn, user, "theme_activate", "theme", preset_name, f"Kích hoạt preset '{row['label']}'", ip=get_client_ip(request))
    cms_store.reload()
    return {"ok": True}


@router.post("/theme/reset-default")
async def reset_theme_default(request: Request):
    user = require_admin(request, "theme.manage")
    now = utc_now_iso()
    create_backup(scope="theme", note="Auto backup before theme reset", created_by=user["username"])
    with db_session() as conn:
        conn.execute("UPDATE theme_settings SET is_active = 0")
        conn.execute(
            "UPDATE theme_settings SET is_active = 1, settings_json = ?, draft_settings_json = NULL, updated_at = ? WHERE preset_name = 'flagship-default'",
            (json.dumps(DEFAULT_THEME_SETTINGS, ensure_ascii=False), now),
        )
        log_audit(conn, user, "theme_reset", "theme", "flagship-default", "Khôi phục giao diện Flagship mặc định", ip=get_client_ip(request))
    cms_store.reload()
    return {"ok": True}


# ---------------------------------------------------------------------------
# ARTICLES (1,308+) & STATIC PAGES (§16)
# ---------------------------------------------------------------------------
@router.get("/articles")
async def list_articles(
    request: Request,
    q: str = Query(""),
    category: str = Query("all"),
    status: str = Query("all"),
    page: int = Query(1, ge=1),
    limit: int = Query(25, ge=1, le=100),
):
    require_admin(request, "dashboard.view")
    where = ["is_deleted = 0"]
    params: list[Any] = []
    if q.strip():
        like = f"%{q.strip()}%"
        where.append("(title LIKE ? OR slug LIKE ? OR excerpt LIKE ?)")
        params.extend([like, like, like])
    if category and category != "all":
        where.append("category = ?")
        params.append(category)
    if status and status != "all":
        where.append("status = ?")
        params.append(status)
    where_sql = " AND ".join(where)
    with db_session() as conn:
        total = conn.execute(f"SELECT COUNT(*) FROM articles WHERE {where_sql}", params).fetchone()[0]
        rows = rows_to_list(
            conn.execute(
                f"SELECT id, slug, category, title, author, excerpt, featured_image, status, published_at, scheduled_at, updated_at FROM articles WHERE {where_sql} ORDER BY id DESC LIMIT ? OFFSET ?",
                params + [limit, (page - 1) * limit],
            ).fetchall()
        )
    return {"items": rows, "total": total, "page": page, "total_pages": max(1, math.ceil(total / limit))}


@router.get("/articles/{article_id}")
async def get_article(article_id: int, request: Request):
    require_admin(request, "dashboard.view")
    with db_session() as conn:
        row = conn.execute("SELECT * FROM articles WHERE id = ?", (article_id,)).fetchone()
        if not row:
            raise HTTPException(status_code=404, detail="Không tìm thấy bài viết.")
        d = row_to_dict(row)
        d["images"] = parse_json_col(d.pop("images_json", "[]"), [])
        d["related_product_ids"] = parse_json_col(d.pop("related_product_ids_json", "[]"), [])
        d["revisions"] = rows_to_list(
            conn.execute("SELECT id, summary, username, created_at FROM revisions WHERE entity_type = 'article' AND entity_id = ? ORDER BY id DESC LIMIT 15", (str(article_id),)).fetchall()
        )
    return d


class ArticleUpsertBody(BaseModel):
    title: str = Field(..., min_length=1, max_length=260)
    slug: Optional[str] = None
    category: str = "news"
    author: str = "Piano Miền Bắc"
    excerpt: str = ""
    content_html: str = ""
    featured_image: str = ""
    related_product_ids: list[int] = Field(default_factory=list)
    status: str = "published"  # published | draft | scheduled
    published_at: str = ""
    scheduled_at: Optional[str] = None
    seo_title: str = ""
    seo_description: str = ""
    canonical_url: str = ""
    og_title: str = ""
    og_description: str = ""
    og_image: str = ""
    noindex: bool = False


@router.post("/articles")
async def create_article(body: ArticleUpsertBody, request: Request):
    user = require_admin(request, "articles.manage")
    now = utc_now_iso()
    cat = slugify(body.category or "news")
    base_slug = slugify(body.slug or body.title)
    with db_session() as conn:
        slug = base_slug
        idx = 2
        while conn.execute("SELECT id FROM articles WHERE category = ? AND slug = ?", (cat, slug)).fetchone():
            slug = f"{base_slug}-{idx}"
            idx += 1
        feat = body.featured_image.strip()
        imgs = [feat] if feat else []
        pub_at = body.published_at.strip() or now[:10]
        cur = conn.execute(
            """
            INSERT INTO articles (
                slug, category, title, author, excerpt, content_html, featured_image, images_json,
                related_product_ids_json, status, published_at, scheduled_at, is_deleted,
                seo_title, seo_description, canonical_url, og_title, og_description, og_image, noindex, created_at, updated_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 0, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                slug, cat, body.title.strip(), body.author.strip() or "Piano Miền Bắc", body.excerpt.strip(),
                sanitize_html(body.content_html), feat, json.dumps(imgs, ensure_ascii=False),
                json.dumps(body.related_product_ids), body.status, pub_at, body.scheduled_at or None,
                body.seo_title.strip() or body.title.strip(), body.seo_description.strip() or body.excerpt[:160],
                body.canonical_url.strip(), body.og_title.strip(), body.og_description.strip(),
                body.og_image.strip(), 1 if body.noindex else 0, now, now,
            ),
        )
        aid = int(cur.lastrowid)
        log_audit(conn, user, "article_create", "article", aid, f"Tạo bài viết '{body.title.strip()}'", ip=get_client_ip(request))
    cms_store.reload()
    return {"ok": True, "id": aid, "slug": slug, "category": cat}


@router.patch("/articles/{article_id}")
async def update_article(article_id: int, body: ArticleUpsertBody, request: Request):
    user = require_admin(request, "articles.manage")
    now = utc_now_iso()
    with db_session() as conn:
        old = conn.execute("SELECT * FROM articles WHERE id = ?", (article_id,)).fetchone()
        if not old:
            raise HTTPException(status_code=404, detail="Không tìm thấy bài viết.")
        save_revision(conn, "article", article_id, row_to_dict(old), f"Cập nhật bài viết '{old['title']}'", user)
        cat = slugify(body.category or old["category"])
        new_slug = slugify(body.slug or old["slug"])
        if (cat, new_slug) != (old["category"], old["slug"]):
            if conn.execute("SELECT id FROM articles WHERE category = ? AND slug = ? AND id != ?", (cat, new_slug, article_id)).fetchone():
                new_slug = f"{new_slug}-{article_id}"
            conn.execute(
                "INSERT OR REPLACE INTO redirects (source_path, target_path, status_code, created_at) VALUES (?, ?, 301, ?)",
                (f"/blogs/{old['category']}/{old['slug']}", f"/blogs/{cat}/{new_slug}", now),
            )
        feat = body.featured_image.strip()
        old_imgs = parse_json_col(old["images_json"], [])
        if feat and feat not in old_imgs:
            old_imgs = [feat] + old_imgs
        conn.execute(
            """
            UPDATE articles SET
                slug = ?, category = ?, title = ?, author = ?, excerpt = ?, content_html = ?,
                featured_image = ?, images_json = ?, related_product_ids_json = ?,
                status = ?, published_at = ?, scheduled_at = ?,
                seo_title = ?, seo_description = ?, canonical_url = ?, og_title = ?, og_description = ?, og_image = ?, noindex = ?, updated_at = ?
            WHERE id = ?
            """,
            (
                new_slug, cat, body.title.strip(), body.author.strip(), body.excerpt.strip(),
                sanitize_html(body.content_html), feat, json.dumps(old_imgs, ensure_ascii=False),
                json.dumps(body.related_product_ids), body.status, body.published_at.strip() or old["published_at"],
                body.scheduled_at or None, body.seo_title.strip(), body.seo_description.strip(),
                body.canonical_url.strip(), body.og_title.strip(), body.og_description.strip(),
                body.og_image.strip(), 1 if body.noindex else 0, now, article_id,
            ),
        )
        log_audit(conn, user, "article_update", "article", article_id, f"Cập nhật bài viết '{body.title.strip()}'", ip=get_client_ip(request))
    cms_store.reload()
    return {"ok": True, "slug": new_slug, "category": cat}


@router.delete("/articles/{article_id}")
async def delete_article(article_id: int, request: Request):
    user = require_admin(request, "articles.manage")
    with db_session() as conn:
        old = conn.execute("SELECT title FROM articles WHERE id = ?", (article_id,)).fetchone()
        if not old:
            raise HTTPException(status_code=404, detail="Không tìm thấy bài viết.")
        conn.execute("UPDATE articles SET is_deleted = 1, status = 'draft', updated_at = ? WHERE id = ?", (utc_now_iso(), article_id))
        log_audit(conn, user, "article_delete", "article", article_id, f"Xóa mềm bài viết '{old['title']}'", ip=get_client_ip(request))
    cms_store.reload()
    return {"ok": True}


# ---------------------------------------------------------------------------
# STATIC PAGES (§16)
# ---------------------------------------------------------------------------
@router.get("/pages")
async def list_pages(request: Request):
    require_admin(request, "dashboard.view")
    with db_session() as conn:
        rows = rows_to_list(conn.execute("SELECT id, slug, title, status, noindex, updated_at FROM pages WHERE is_deleted = 0 ORDER BY id ASC").fetchall())
    return {"items": rows}


@router.get("/pages/{page_id}")
async def get_page(page_id: int, request: Request):
    require_admin(request, "dashboard.view")
    with db_session() as conn:
        row = conn.execute("SELECT * FROM pages WHERE id = ?", (page_id,)).fetchone()
        if not row:
            raise HTTPException(status_code=404, detail="Không tìm thấy trang nội dung.")
        d = row_to_dict(row)
        d["revisions"] = rows_to_list(
            conn.execute("SELECT id, summary, username, created_at FROM revisions WHERE entity_type = 'page' AND entity_id = ? ORDER BY id DESC LIMIT 10", (str(page_id),)).fetchall()
        )
    return d


class PageUpsertBody(BaseModel):
    title: str = Field(..., min_length=1, max_length=240)
    slug: Optional[str] = None
    content_html: str = ""
    status: str = "published"
    seo_title: str = ""
    seo_description: str = ""
    canonical_url: str = ""
    og_title: str = ""
    og_description: str = ""
    og_image: str = ""
    noindex: bool = False


@router.post("/pages")
async def create_page(body: PageUpsertBody, request: Request):
    user = require_admin(request, "pages.manage")
    now = utc_now_iso()
    base = slugify(body.slug or body.title)
    with db_session() as conn:
        slug = base
        idx = 2
        while conn.execute("SELECT id FROM pages WHERE slug = ?", (slug,)).fetchone():
            slug = f"{base}-{idx}"
            idx += 1
        cur = conn.execute(
            """
            INSERT INTO pages (slug, title, content_html, status, is_deleted, seo_title, seo_description, canonical_url, og_title, og_description, og_image, noindex, created_at, updated_at)
            VALUES (?, ?, ?, ?, 0, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (slug, body.title.strip(), sanitize_html(body.content_html), body.status, body.seo_title.strip() or body.title.strip(), body.seo_description.strip(), body.canonical_url.strip(), body.og_title.strip(), body.og_description.strip(), body.og_image.strip(), 1 if body.noindex else 0, now, now),
        )
        pid = int(cur.lastrowid)
        log_audit(conn, user, "page_create", "page", pid, f"Tạo trang nội dung '{body.title.strip()}'", ip=get_client_ip(request))
    cms_store.reload()
    return {"ok": True, "id": pid, "slug": slug}


@router.patch("/pages/{page_id}")
async def update_page(page_id: int, body: PageUpsertBody, request: Request):
    user = require_admin(request, "pages.manage")
    now = utc_now_iso()
    with db_session() as conn:
        old = conn.execute("SELECT * FROM pages WHERE id = ?", (page_id,)).fetchone()
        if not old:
            raise HTTPException(status_code=404, detail="Không tìm thấy trang nội dung.")
        save_revision(conn, "page", page_id, row_to_dict(old), f"Cập nhật trang '{old['title']}'", user)
        new_slug = slugify(body.slug or old["slug"])
        if new_slug != old["slug"]:
            if conn.execute("SELECT id FROM pages WHERE slug = ? AND id != ?", (new_slug, page_id)).fetchone():
                new_slug = f"{new_slug}-{page_id}"
            conn.execute(
                "INSERT OR REPLACE INTO redirects (source_path, target_path, status_code, created_at) VALUES (?, ?, 301, ?)",
                (f"/pages/{old['slug']}", f"/pages/{new_slug}", now),
            )
        conn.execute(
            """
            UPDATE pages SET slug = ?, title = ?, content_html = ?, status = ?, seo_title = ?, seo_description = ?,
                             canonical_url = ?, og_title = ?, og_description = ?, og_image = ?, noindex = ?, updated_at = ?
            WHERE id = ?
            """,
            (new_slug, body.title.strip(), sanitize_html(body.content_html), body.status, body.seo_title.strip(), body.seo_description.strip(), body.canonical_url.strip(), body.og_title.strip(), body.og_description.strip(), body.og_image.strip(), 1 if body.noindex else 0, now, page_id),
        )
        log_audit(conn, user, "page_update", "page", page_id, f"Cập nhật trang '{body.title.strip()}'", ip=get_client_ip(request))
    cms_store.reload()
    return {"ok": True, "slug": new_slug}


@router.delete("/pages/{page_id}")
async def delete_page(page_id: int, request: Request):
    user = require_admin(request, "pages.manage")
    with db_session() as conn:
        old = conn.execute("SELECT title FROM pages WHERE id = ?", (page_id,)).fetchone()
        if not old:
            raise HTTPException(status_code=404, detail="Không tìm thấy trang.")
        conn.execute("UPDATE pages SET is_deleted = 1, status = 'draft', updated_at = ? WHERE id = ?", (utc_now_iso(), page_id))
        log_audit(conn, user, "page_delete", "page", page_id, f"Xóa trang '{old['title']}'", ip=get_client_ip(request))
    cms_store.reload()
    return {"ok": True}


# ---------------------------------------------------------------------------
# SEO & 301 REDIRECTS (§22)
# ---------------------------------------------------------------------------
@router.get("/redirects")
async def list_redirects(request: Request):
    require_admin(request, "seo.manage")
    with db_session() as conn:
        rows = rows_to_list(conn.execute("SELECT * FROM redirects ORDER BY id DESC").fetchall())
    return {"items": rows}


class RedirectBody(BaseModel):
    source_path: str = Field(..., min_length=2)
    target_path: str = Field(..., min_length=1)
    status_code: int = 301


@router.post("/redirects")
async def create_redirect(body: RedirectBody, request: Request):
    user = require_admin(request, "seo.manage")
    src = "/" + body.source_path.strip().lstrip("/")
    tgt = body.target_path.strip()
    if not (tgt.startswith("/") or tgt.startswith("http://") or tgt.startswith("https://")):
        tgt = "/" + tgt.lstrip("/")
    if src == tgt:
        raise HTTPException(status_code=400, detail="Đường dẫn nguồn và đích không được trùng nhau.")
    with db_session() as conn:
        conn.execute(
            "INSERT OR REPLACE INTO redirects (source_path, target_path, status_code, created_at) VALUES (?, ?, ?, ?)",
            (src, tgt, 301 if body.status_code != 302 else 302, utc_now_iso()),
        )
        log_audit(conn, user, "redirect_create", "redirect", src, f"Redirect {src} -> {tgt}", ip=get_client_ip(request))
    cms_store.reload()
    return {"ok": True}


@router.delete("/redirects/{redirect_id}")
async def delete_redirect(redirect_id: int, request: Request):
    user = require_admin(request, "seo.manage")
    with db_session() as conn:
        conn.execute("DELETE FROM redirects WHERE id = ?", (redirect_id,))
        log_audit(conn, user, "redirect_delete", "redirect", redirect_id, f"Xóa redirect #{redirect_id}", ip=get_client_ip(request))
    cms_store.reload()
    return {"ok": True}
