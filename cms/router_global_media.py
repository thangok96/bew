"""
FastAPI Admin Router for Global Media Manager (/api/admin/media/global/*).
"""

from __future__ import annotations

import asyncio
import io
import json
import math
import pathlib
import threading
import urllib.request
import uuid
import zipfile
from typing import Any, Optional

from fastapi import APIRouter, BackgroundTasks, File, Form, HTTPException, Query, Request, UploadFile
from fastapi.responses import FileResponse, RedirectResponse, StreamingResponse
from PIL import Image
from pydantic import BaseModel

from cms.db import IS_VERCEL, MEDIA_CDN_BASE_URL, ROOT_DIR, STORAGE_DIR, db_session, parse_json_col, row_to_dict, rows_to_list, utc_now_iso
from cms.hf_storage import safe_media_rel_path, upload_bytes_to_hf
from cms.global_media import (
    delete_global_media,
    get_global_media_stats,
    get_or_build_thumbnail,
    get_scan_state,
    merge_duplicates,
    purge_expired_trash,
    purge_trashed_media,
    register_or_refresh_media_url,
    replace_global_media,
    restore_trashed_media,
    run_global_media_scan,
)
from cms.security import (
    ensure_within_dir,
    get_client_ip,
    log_audit,
    require_admin,
    safe_filename,
    validate_external_url_ssrf,
    validate_upload_bytes,
)

router = APIRouter(prefix="/api/admin/media/global", tags=["Admin Global Media"])

MEDIA_UPLOADS_DIR = (STORAGE_DIR / "uploads") if IS_VERCEL else (ROOT_DIR / "media" / "uploads")
MEDIA_ORIGINALS_DIR = (STORAGE_DIR / "originals") if IS_VERCEL else (ROOT_DIR / "media" / "originals")


class DeletePreviewBody(BaseModel):
    media_ids: list[int]


class GlobalDeleteBody(BaseModel):
    media_ids: list[int]
    replace_with_url: str = ""
    banner_action: str = "hide"


class GlobalReplaceBody(BaseModel):
    new_url: str
    scope: str = "all"
    ref_ids: list[int] = []


class MergeDuplicatesBody(BaseModel):
    keep_media_id: int
    remove_media_ids: list[int]


class RestoreTrashBody(BaseModel):
    conflict_mode: str = "abort"  # abort | skip_conflicts | overwrite


class PurgeTrashBody(BaseModel):
    trash_ids: list[int]


class TrashSettingsBody(BaseModel):
    retention_days: int = 30


class CheckExternalBody(BaseModel):
    media_ids: list[int] = []


class DownloadZipBody(BaseModel):
    media_ids: list[int]


# ---------------------------------------------------------------------------
# 1. Scan Control & Stats
# ---------------------------------------------------------------------------
@router.get("/scan-status")
async def global_scan_status(request: Request):
    require_admin(request, "dashboard.view")
    return {"scan": get_scan_state(), "stats": get_global_media_stats()}


@router.post("/scan")
async def trigger_global_scan(
    request: Request,
    force_rehash: bool = Query(False),
    sync: bool = Query(False),
):
    user = require_admin(request, "media.manage")
    st = get_scan_state()
    if st.get("running"):
        return {"started": False, "scan": st}
    if sync:
        summary = await asyncio.to_thread(run_global_media_scan, user=user, force_rehash=force_rehash)
        return {"started": True, "completed": True, "summary": summary, "scan": get_scan_state(), "stats": get_global_media_stats()}

    t = threading.Thread(target=run_global_media_scan, kwargs={"user": user, "force_rehash": force_rehash}, daemon=True)
    t.start()
    return {"started": True, "completed": False, "scan": get_scan_state()}


@router.get("/stats")
async def global_stats(request: Request):
    require_admin(request, "dashboard.view")
    return {"stats": get_global_media_stats(), "scan": get_scan_state()}


# ---------------------------------------------------------------------------
# 2. List, Filter, Search, Duplicates, Trash Listing
# ---------------------------------------------------------------------------
@router.get("")
async def list_global_media(
    request: Request,
    q: str = Query(""),
    filter_mode: str = Query("all"),
    usage_type: str = Query("all"),
    ext: str = Query("all"),
    size_range: str = Query("all"),
    dim_range: str = Query("all"),
    date_from: str = Query(""),
    date_to: str = Query(""),
    sort: str = Query("recommended"),
    page: int = Query(1, ge=1),
    limit: int = Query(48, ge=1, le=200),
):
    require_admin(request, "dashboard.view")
    where = ["status = 'active'"]
    params: list[Any] = []

    if q.strip():
        like = f"%{q.strip()}%"
        where.append(
            "(filename LIKE ? OR canonical_url LIKE ? OR variant_group LIKE ? OR id IN "
            "(SELECT DISTINCT media_id FROM global_media_refs WHERE status='active' AND (page_label LIKE ? OR alt_preview LIKE ? OR page_url LIKE ? OR raw_url LIKE ?)))"
        )
        params.extend([like, like, like, like, like, like, like])

    fm = filter_mode.strip().lower()
    if fm == "used":
        where.append("ref_count > 0")
    elif fm == "unused":
        where.append("ref_count = 0")
    elif fm == "duplicates":
        where.append("dup_sha_count > 1")
    elif fm == "similar":
        where.append("sim_group_count > 1")
    elif fm == "broken":
        where.append("is_broken = 1")
    elif fm == "external":
        where.append("source_type = 'external'")
    elif fm == "local":
        where.append("source_type = 'local'")

    ut = usage_type.strip().lower()
    if ut and ut != "all":
        if ut == "product":
            where.append("(category_tags_json LIKE '%\"product\"%' OR category_tags_json LIKE '%\"product_variant\"%')")
        else:
            where.append("category_tags_json LIKE ?")
            params.append(f'%"{ut}"%')

    if ext and ext != "all":
        e = ext.strip().lower()
        if e == "jpg":
            where.append("ext IN ('jpg', 'jpeg')")
        else:
            where.append("ext = ?")
            params.append(e)

    if size_range == "lt50k":
        where.append("size_bytes > 0 AND size_bytes < 51200")
    elif size_range == "50k_500k":
        where.append("size_bytes >= 51200 AND size_bytes < 512000")
    elif size_range == "500k_2m":
        where.append("size_bytes >= 512000 AND size_bytes < 2097152")
    elif size_range == "gt2m":
        where.append("size_bytes >= 2097152")

    if dim_range == "small":
        where.append("width IS NOT NULL AND width < 400")
    elif dim_range == "medium":
        where.append("width IS NOT NULL AND width >= 400 AND width <= 1000")
    elif dim_range == "large":
        where.append("width IS NOT NULL AND width > 1000")
    elif dim_range == "unknown":
        where.append("width IS NULL")

    if date_from.strip():
        where.append("COALESCE(NULLIF(file_mtime,''), last_scanned_at) >= ?")
        params.append(date_from.strip())
    if date_to.strip():
        where.append("COALESCE(NULLIF(file_mtime,''), last_scanned_at) <= ?")
        params.append(date_to.strip() + "T23:59:59")

    sort_map = {
        "recommended": (
            "is_broken ASC, (source_type = 'local') DESC, "
            "(CASE WHEN canonical_url LIKE '/media/products/%' OR canonical_url LIKE '/media/uploads/%' THEN 0 ELSE 1 END) ASC, "
            "ref_count DESC, id DESC"
        ),
        "refs_desc": "ref_count DESC, id DESC",
        "refs_asc": "ref_count ASC, id DESC",
        "size_desc": "size_bytes DESC, id DESC",
        "size_asc": "size_bytes ASC, id DESC",
        "name_asc": "filename ASC, id ASC",
        "date_desc": "(file_mtime != '') DESC, COALESCE(NULLIF(file_mtime,''), last_scanned_at) DESC, id DESC",
        "dup_group": "dup_sha_count DESC, sha256 ASC, ref_count DESC",
        "sim_group": "sim_group_count DESC, sim_group_id ASC, ref_count DESC",
        "id_desc": "id DESC",
    }
    order_sql = sort_map.get(sort, sort_map["recommended"])
    where_sql = " AND ".join(where)

    with db_session() as conn:
        total = conn.execute(f"SELECT COUNT(*) FROM global_media_items WHERE {where_sql}", params).fetchone()[0]
        rows = rows_to_list(
            conn.execute(
                f"SELECT * FROM global_media_items WHERE {where_sql} ORDER BY {order_sql} LIMIT ? OFFSET ?",
                params + [limit, (page - 1) * limit],
            ).fetchall()
        )
        exts = [r[0] for r in conn.execute("SELECT DISTINCT ext FROM global_media_items WHERE status='active' AND ext != '' ORDER BY ext").fetchall()]

    for r in rows:
        r["category_tags"] = parse_json_col(r.pop("category_tags_json", "[]"), [])
        r["extra_urls"] = parse_json_col(r.pop("extra_urls_json", "[]"), [])
        r["thumb_url"] = (
            f"/api/admin/media/global/thumb/{r['id']}?size=260"
            if r["source_type"] == "local" and not r["is_broken"]
            else r["canonical_url"]
        )

    return {
        "items": rows,
        "total": int(total),
        "page": page,
        "limit": limit,
        "total_pages": max(1, math.ceil(total / limit)),
        "exts": exts,
        "stats": get_global_media_stats(),
        "scan": get_scan_state(),
    }


@router.get("/duplicates")
async def list_duplicate_groups(
    request: Request,
    mode: str = Query("exact"),  # exact | similar
    page: int = Query(1, ge=1),
    limit: int = Query(20, ge=1, le=60),
):
    require_admin(request, "dashboard.view")
    groups_out: list[dict[str, Any]] = []
    with db_session() as conn:
        if mode == "similar":
            total_groups = conn.execute(
                "SELECT COUNT(*) FROM (SELECT sim_group_id FROM global_media_items WHERE status='active' AND sim_group_id != '' GROUP BY sim_group_id HAVING COUNT(*) > 1)"
            ).fetchone()[0]
            group_rows = conn.execute(
                """
                SELECT sim_group_id AS gk, COUNT(*) AS cnt, MAX(size_bytes) AS max_sz
                FROM global_media_items
                WHERE status='active' AND sim_group_id != ''
                GROUP BY sim_group_id HAVING COUNT(*) > 1
                ORDER BY cnt DESC, max_sz DESC
                LIMIT ? OFFSET ?
                """,
                (limit, (page - 1) * limit),
            ).fetchall()
            for gr in group_rows:
                members = rows_to_list(
                    conn.execute(
                        "SELECT * FROM global_media_items WHERE status='active' AND sim_group_id = ? ORDER BY ref_count DESC, (COALESCE(width,0)*COALESCE(height,0)) DESC, size_bytes DESC",
                        (gr["gk"],),
                    ).fetchall()
                )
                for m in members:
                    m["thumb_url"] = f"/api/admin/media/global/thumb/{m['id']}?size=240" if m["source_type"] == "local" and not m["is_broken"] else m["canonical_url"]
                exact_same = len({m["sha256"] for m in members if m["sha256"]}) == 1
                groups_out.append({
                    "group_key": gr["gk"],
                    "match_type": "exact" if exact_same else "similar",
                    "count": int(gr["cnt"]),
                    "members": members,
                })
        else:
            total_groups = conn.execute(
                "SELECT COUNT(*) FROM (SELECT sha256 FROM global_media_items WHERE status='active' AND sha256 != '' AND dup_sha_count > 1 GROUP BY sha256 HAVING COUNT(*) > 1)"
            ).fetchone()[0]
            group_rows = conn.execute(
                """
                SELECT sha256 AS gk, COUNT(*) AS cnt, MAX(size_bytes) AS max_sz
                FROM global_media_items
                WHERE status='active' AND sha256 != '' AND dup_sha_count > 1
                GROUP BY sha256 HAVING COUNT(*) > 1
                ORDER BY cnt DESC, max_sz DESC
                LIMIT ? OFFSET ?
                """,
                (limit, (page - 1) * limit),
            ).fetchall()
            for gr in group_rows:
                members = rows_to_list(
                    conn.execute(
                        "SELECT * FROM global_media_items WHERE status='active' AND sha256 = ? ORDER BY ref_count DESC, id ASC",
                        (gr["gk"],),
                    ).fetchall()
                )
                for m in members:
                    m["thumb_url"] = f"/api/admin/media/global/thumb/{m['id']}?size=240" if m["source_type"] == "local" and not m["is_broken"] else m["canonical_url"]
                groups_out.append({
                    "group_key": gr["gk"],
                    "match_type": "exact",
                    "count": int(gr["cnt"]),
                    "members": members,
                })

    return {
        "mode": mode,
        "groups": groups_out,
        "total": int(total_groups),
        "page": page,
        "total_pages": max(1, math.ceil(total_groups / limit)),
    }


@router.get("/trash")
async def list_trashed_media(
    request: Request,
    page: int = Query(1, ge=1),
    limit: int = Query(30, ge=1, le=100),
):
    require_admin(request, "dashboard.view")
    # Automatically purge expired items cleanly
    purge_expired_trash()
    with db_session() as conn:
        total = conn.execute("SELECT COUNT(*) FROM global_media_trash WHERE status = 'trashed'").fetchone()[0]
        rows = rows_to_list(
            conn.execute(
                "SELECT * FROM global_media_trash WHERE status = 'trashed' ORDER BY id DESC LIMIT ? OFFSET ?",
                (limit, (page - 1) * limit),
            ).fetchall()
        )
        ret_row = conn.execute("SELECT value_json FROM site_settings WHERE key = 'media_trash_retention_days'").fetchone()
        ret_days = int(parse_json_col(ret_row["value_json"], 30)) if ret_row else 30

    for r in rows:
        refs = parse_json_col(r.pop("refs_snapshot_json", "[]"), [])
        r["refs_count"] = len(refs)
        r["refs_preview"] = [{"page_label": x.get("page_label", ""), "entity_type": x.get("entity_type", "")} for x in refs[:6]]
        r.pop("item_snapshot_json", None)

    return {
        "items": rows,
        "total": int(total),
        "page": page,
        "total_pages": max(1, math.ceil(total / limit)),
        "retention_days": ret_days,
    }


# ---------------------------------------------------------------------------
# 3. Upload, External Link Verification, Zip Download & Trash Settings
# ---------------------------------------------------------------------------
@router.post("/upload")
async def upload_global_media(
    request: Request,
    files: list[UploadFile] = File(...),
    folder: str = Form("uploads"),
    alt_text: str = Form(""),
):
    user = require_admin(request, "media.manage")
    ip = get_client_ip(request)
    safe_fld = safe_filename(folder, "uploads")
    target_dir = ensure_within_dir(MEDIA_UPLOADS_DIR / safe_fld, MEDIA_UPLOADS_DIR)
    target_dir.mkdir(parents=True, exist_ok=True)
    MEDIA_ORIGINALS_DIR.mkdir(parents=True, exist_ok=True)

    now = utc_now_iso()
    created: list[dict[str, Any]] = []
    with db_session() as conn:
        for f in files:
            raw = await f.read()
            sig_ext, media_type, mime = validate_upload_bytes(f.filename or "image", f.content_type or "", raw)
            if media_type != "image":
                raise HTTPException(status_code=400, detail="Global Media Manager chỉ hỗ trợ tải lên hình ảnh hợp lệ.")
            stem = safe_filename(f.filename or "image", "image")
            uniq = f"{stem}-{uuid.uuid4().hex[:8]}{sig_ext}"
            dest = ensure_within_dir(target_dir / uniq, MEDIA_UPLOADS_DIR)
            dest.write_bytes(raw)
            orig_b = ensure_within_dir(MEDIA_ORIGINALS_DIR / uniq, MEDIA_ORIGINALS_DIR)
            orig_b.write_bytes(raw)
            w, h = None, None
            try:
                with Image.open(dest) as im:
                    w, h = im.size
            except Exception:
                pass
            url = f"/media/uploads/{safe_fld}/{uniq}"
            fp_rel = safe_media_rel_path(dest, f"media/uploads/{safe_fld}/{uniq}")
            orig_rel = safe_media_rel_path(orig_b, f"media/originals/{uniq}")
            upload_bytes_to_hf(url, raw, commit_message=f"CMS Global upload {uniq}")
            upload_bytes_to_hf(orig_rel, raw, commit_message=f"CMS Global backup {uniq}")
            conn.execute(
                """
                INSERT INTO media (filename, original_filename, folder, file_path, original_backup_path, url, mime_type, media_type, size_bytes, width, height, alt_text, category, created_by, created_at, updated_at)
                VALUES (?, ?, ?, ?, ?, ?, ?, 'image', ?, ?, ?, ?, 'general', ?, ?, ?)
                """,
                (uniq, f.filename or uniq, safe_fld, fp_rel, orig_rel, url, mime, len(raw), w, h, alt_text.strip() or stem, user["id"], now, now),
            )
            log_audit(conn, user, "global_media_upload", "media", uniq, f"Tải lên ảnh '{uniq}' vào {url}", ip=ip)
            created.append({"url": url, "filename": uniq, "width": w, "height": h, "size_bytes": len(raw)})

    for item in created:
        register_or_refresh_media_url(item["url"])
    return {"ok": True, "items": created}


@router.post("/check-external")
async def check_external_urls(body: CheckExternalBody, request: Request):
    user = require_admin(request, "media.manage")
    with db_session() as conn:
        if body.media_ids:
            qs = ",".join("?" for _ in body.media_ids[:40])
            rows = rows_to_list(conn.execute(f"SELECT id, canonical_url FROM global_media_items WHERE source_type='external' AND id IN ({qs})", body.media_ids[:40]).fetchall())
        else:
            rows = rows_to_list(conn.execute("SELECT id, canonical_url FROM global_media_items WHERE source_type='external' LIMIT 40").fetchall())

    checked, broken = 0, 0
    with db_session() as conn:
        for r in rows:
            url = r["canonical_url"]
            is_brk = 0
            reason = ""
            try:
                validate_external_url_ssrf(url)
                req = urllib.request.Request(url, method="HEAD", headers={"User-Agent": "PianoMienBac-MediaCheck/1.0"})
                with urllib.request.urlopen(req, timeout=4) as resp:
                    if resp.status >= 400:
                        is_brk = 1
                        reason = f"HTTP {resp.status}"
            except Exception as exc:
                is_brk = 1
                reason = str(exc)[:120]
            conn.execute("UPDATE global_media_items SET is_broken = ?, broken_reason = ? WHERE id = ?", (is_brk, reason, int(r["id"])))
            checked += 1
            broken += is_brk
    return {"ok": True, "checked": checked, "broken": broken}


@router.post("/download-zip")
async def download_selected_zip(body: DownloadZipBody, request: Request):
    require_admin(request, "dashboard.view")
    if not body.media_ids:
        raise HTTPException(status_code=400, detail="Chưa chọn hình ảnh nào.")
    ids = body.media_ids[:300]
    qs = ",".join("?" for _ in ids)
    with db_session() as conn:
        items = rows_to_list(conn.execute(f"SELECT id, filename, file_path, canonical_url, source_type FROM global_media_items WHERE id IN ({qs})", ids).fetchall())
    if not items:
        raise HTTPException(status_code=404, detail="Không tìm thấy ảnh đã chọn.")

    buf = io.BytesIO()
    skipped: list[str] = []
    used_names: set[str] = set()
    with zipfile.ZipFile(buf, "w", compression=zipfile.ZIP_DEFLATED) as zf:
        for it in items:
            if it["source_type"] != "local" or not it["file_path"]:
                skipped.append(f"{it['canonical_url']} (URL bên ngoài)")
                continue
            abs_p = ensure_within_dir(ROOT_DIR / it["file_path"], ROOT_DIR)
            if not abs_p.exists() or not abs_p.is_file():
                skipped.append(f"{it['canonical_url']} (File bị thiếu)")
                continue
            arc_name = it["filename"]
            if arc_name in used_names:
                arc_name = f"{it['id']}_{arc_name}"
            used_names.add(arc_name)
            zf.write(abs_p, arcname=arc_name)
        if skipped:
            zf.writestr("skipped_external_or_missing.txt", "\n".join(skipped))

    buf.seek(0)
    return StreamingResponse(
        buf,
        media_type="application/zip",
        headers={"Content-Disposition": 'attachment; filename="piano-mien-bac-media.zip"'},
    )


@router.patch("/settings")
async def update_trash_settings(body: TrashSettingsBody, request: Request):
    user = require_admin(request, "media.manage")
    days = max(1, min(3650, int(body.retention_days)))
    now = utc_now_iso()
    with db_session() as conn:
        conn.execute(
            """
            INSERT INTO site_settings (key, value_json, group_name, updated_at)
            VALUES ('media_trash_retention_days', ?, 'media', ?)
            ON CONFLICT(key) DO UPDATE SET value_json = excluded.value_json, updated_at = excluded.updated_at
            """,
            (json.dumps(days), now),
        )
        log_audit(conn, user, "global_media_settings", "site_settings", "media_trash_retention_days", f"Thời hạn giữ thùng rác media: {days} ngày", ip=get_client_ip(request))
    return {"ok": True, "retention_days": days}


# ---------------------------------------------------------------------------
# 4. Delete Preview, Global Delete, Merge Duplicates & Trash Actions
# ---------------------------------------------------------------------------
@router.post("/delete-preview")
async def preview_global_delete(body: DeletePreviewBody, request: Request):
    require_admin(request, "dashboard.view")
    if not body.media_ids:
        return {"total_items": 0, "total_refs": 0, "essential_items": [], "items": []}
    qs = ",".join("?" for _ in body.media_ids)
    with db_session() as conn:
        items = rows_to_list(conn.execute(f"SELECT id, filename, canonical_url, source_type, is_essential, ref_count FROM global_media_items WHERE id IN ({qs}) AND status='active'", body.media_ids).fetchall())
        total_refs = sum(int(x["ref_count"] or 0) for x in items)
        essentials = [x for x in items if x["is_essential"]]
    return {
        "total_items": len(items),
        "total_refs": total_refs,
        "essential_items": essentials,
        "items": items,
    }


@router.post("/delete")
async def execute_global_delete(body: GlobalDeleteBody, request: Request):
    user = require_admin(request, "media.manage")
    try:
        res = delete_global_media(
            body.media_ids,
            user,
            replace_with_url=body.replace_with_url,
            banner_action=body.banner_action,
            client_ip=get_client_ip(request),
        )
        return res
    except PermissionError as exc:
        raise HTTPException(status_code=409, detail=str(exc))
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))


@router.post("/duplicates/merge")
async def execute_merge_duplicates(body: MergeDuplicatesBody, request: Request):
    user = require_admin(request, "media.manage")
    try:
        return merge_duplicates(body.keep_media_id, body.remove_media_ids, user, client_ip=get_client_ip(request))
    except PermissionError as exc:
        raise HTTPException(status_code=409, detail=str(exc))
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))


@router.post("/trash/{trash_id}/restore")
async def execute_trash_restore(trash_id: int, body: RestoreTrashBody, request: Request):
    user = require_admin(request, "media.manage")
    try:
        res = restore_trashed_media(trash_id, user, conflict_mode=body.conflict_mode, client_ip=get_client_ip(request))
        if not res.get("ok") and res.get("has_conflicts"):
            raise HTTPException(status_code=409, detail=res)
        return res
    except HTTPException:
        raise
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))


@router.post("/trash/purge")
async def execute_trash_purge(body: PurgeTrashBody, request: Request):
    user = require_admin(request, "media.manage")
    if not body.trash_ids:
        raise HTTPException(status_code=400, detail="Chưa chọn mục nào để xóa vĩnh viễn.")
    return purge_trashed_media(body.trash_ids, user, client_ip=get_client_ip(request))


# ---------------------------------------------------------------------------
# 5. Parameterized Per-Media Routes (Thumbnails, Details, Replace)
# ---------------------------------------------------------------------------
@router.get("/thumb/{media_id}")
async def serve_global_thumbnail(media_id: int, request: Request, size: int = Query(260, ge=96, le=520)):
    require_admin(request, "dashboard.view")
    try:
        fp, mime = get_or_build_thumbnail(media_id, size=size)
        return FileResponse(str(fp), media_type=mime, headers={"Cache-Control": "no-cache, must-revalidate"})
    except FileNotFoundError:
        if MEDIA_CDN_BASE_URL:
            with db_session() as conn:
                row = conn.execute("SELECT canonical_url FROM global_media_items WHERE id = ?", (media_id,)).fetchone()
                if row and str(row["canonical_url"] or "").startswith("/media/"):
                    from cms.store_bridge import cms_store

                    rel = row["canonical_url"][len("/media/"):].lstrip("/")
                    hf_rel = cms_store.resolver.hf_shard_map.get(rel, rel)
                    cdn_url = f"{MEDIA_CDN_BASE_URL}/{hf_rel}"
                    return RedirectResponse(url=cdn_url, status_code=302, headers={"Cache-Control": "public, max-age=86400"})
        no_img = ROOT_DIR / "frontend" / "assets" / "images" / "no-image.png"
        if no_img.exists():
            return FileResponse(str(no_img), media_type="image/png")
        raise HTTPException(status_code=404, detail="Không tìm thấy ảnh thumbnail.")


@router.get("/{media_id}/details")
async def get_global_media_details(media_id: int, request: Request):
    require_admin(request, "dashboard.view")
    with db_session() as conn:
        it = row_to_dict(conn.execute("SELECT * FROM global_media_items WHERE id = ? AND status='active'", (media_id,)).fetchone())
        if not it:
            raise HTTPException(status_code=404, detail="Không tìm thấy hình ảnh.")
        refs = rows_to_list(conn.execute("SELECT * FROM global_media_refs WHERE media_id = ? AND status='active' ORDER BY ref_kind ASC, id ASC", (media_id,)).fetchall())

        exact_dups = []
        if it["sha256"]:
            exact_dups = rows_to_list(
                conn.execute(
                    "SELECT id, filename, canonical_url, file_path, size_bytes, width, height, ref_count FROM global_media_items WHERE status='active' AND sha256 = ? AND id != ? ORDER BY ref_count DESC",
                    (it["sha256"], media_id),
                ).fetchall()
            )
        similar_items = []
        if it["sim_group_id"]:
            similar_items = rows_to_list(
                conn.execute(
                    "SELECT id, filename, canonical_url, file_path, size_bytes, width, height, ref_count, sha256 FROM global_media_items WHERE status='active' AND sim_group_id = ? AND id != ? ORDER BY ref_count DESC LIMIT 24",
                    (it["sim_group_id"], media_id),
                ).fetchall()
            )

    it["category_tags"] = parse_json_col(it.pop("category_tags_json", "[]"), [])
    it["extra_urls"] = parse_json_col(it.pop("extra_urls_json", "[]"), [])
    it["thumb_url"] = f"/api/admin/media/global/thumb/{it['id']}?size=360" if it["source_type"] == "local" and not it["is_broken"] else it["canonical_url"]
    for s in exact_dups + similar_items:
        s["thumb_url"] = f"/api/admin/media/global/thumb/{s['id']}?size=160" if s.get("file_path") else s["canonical_url"]

    return {
        "media": it,
        "refs": refs,
        "exact_duplicates": exact_dups,
        "similar_images": [s for s in similar_items if s.get("sha256") != it.get("sha256")],
    }


@router.post("/{media_id}/replace")
async def replace_global_media_route(media_id: int, body: GlobalReplaceBody, request: Request):
    user = require_admin(request, "media.manage")
    try:
        return replace_global_media(
            media_id,
            body.new_url,
            user,
            scope=body.scope,
            ref_ids=body.ref_ids,
            client_ip=get_client_ip(request),
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))


@router.post("/{media_id}/replace-upload")
async def replace_global_media_with_upload(
    media_id: int,
    request: Request,
    file: UploadFile = File(...),
    scope: str = Form("all"),
    ref_ids_json: str = Form("[]"),
):
    """Upload a fresh file and replace selected/all locations in one step."""
    user = require_admin(request, "media.manage")
    ip = get_client_ip(request)
    raw = await file.read()
    sig_ext, media_type, mime = validate_upload_bytes(file.filename or "replace", file.content_type or "", raw)
    if media_type != "image":
        raise HTTPException(status_code=400, detail="Chỉ hỗ trợ file hình ảnh.")

    MEDIA_UPLOADS_DIR.mkdir(parents=True, exist_ok=True)
    MEDIA_ORIGINALS_DIR.mkdir(parents=True, exist_ok=True)
    stem = safe_filename(file.filename or "replace", "replace")
    uniq = f"{stem}-{uuid.uuid4().hex[:8]}{sig_ext}"
    dest = ensure_within_dir(MEDIA_UPLOADS_DIR / uniq, MEDIA_UPLOADS_DIR)
    dest.write_bytes(raw)
    orig_b = ensure_within_dir(MEDIA_ORIGINALS_DIR / uniq, MEDIA_ORIGINALS_DIR)
    orig_b.write_bytes(raw)
    w, h = None, None
    try:
        with Image.open(dest) as im:
            w, h = im.size
    except Exception:
        pass
    new_url = f"/media/uploads/{uniq}"
    fp_rel = safe_media_rel_path(dest, f"media/uploads/{uniq}")
    orig_rel = safe_media_rel_path(orig_b, f"media/originals/{uniq}")
    upload_bytes_to_hf(new_url, raw, commit_message=f"CMS Global replace-upload {uniq}")
    upload_bytes_to_hf(orig_rel, raw, commit_message=f"CMS Global replace backup {uniq}")
    now = utc_now_iso()
    with db_session() as conn:
        conn.execute(
            """
            INSERT INTO media (filename, original_filename, folder, file_path, original_backup_path, url, mime_type, media_type, size_bytes, width, height, alt_text, category, created_by, created_at, updated_at)
            VALUES (?, ?, 'uploads', ?, ?, ?, ?, 'image', ?, ?, ?, ?, 'general', ?, ?, ?)
            """,
            (uniq, file.filename or uniq, fp_rel, orig_rel, new_url, mime, len(raw), w, h, stem, user["id"], now, now),
        )
    register_or_refresh_media_url(new_url)
    ref_ids = [int(x) for x in parse_json_col(ref_ids_json, []) if str(x).isdigit()]
    return replace_global_media(media_id, new_url, user, scope=scope, ref_ids=ref_ids, client_ip=ip)
