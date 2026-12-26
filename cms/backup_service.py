"""
Backup & Restore Service for Piano Miền Bắc CMS.

Supports:
- Database snapshot backup (SQLite online backup API — safe under WAL!)
- Products JSON export backup
- Theme & site settings backup
- Uploaded Media backup
- Full website backup ZIP (with manifest + SHA-256 checksum integrity verification)
- Restore from validated ZIP or .db backup with automatic pre-restore safety snapshot
"""

from __future__ import annotations

import datetime
import hashlib
import json
import pathlib
import shutil
import sqlite3
import tempfile
import zipfile
from typing import Any, Optional

from fastapi import HTTPException

from cms.db import BACKUPS_DIR, DB_PATH, ROOT_DIR, db_session, rows_to_list, utc_now_iso
from cms.security import ensure_within_dir, safe_filename


def _sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def _sqlite_safe_copy(src_db: pathlib.Path, dst_db: pathlib.Path) -> None:
    dst_db.parent.mkdir(parents=True, exist_ok=True)
    src_conn = sqlite3.connect(str(src_db))
    dst_conn = sqlite3.connect(str(dst_db))
    try:
        src_conn.backup(dst_conn)
    finally:
        dst_conn.close()
        src_conn.close()


def create_backup(
    scope: str = "database",
    note: str = "",
    created_by: str = "system",
) -> dict[str, Any]:
    """
    Create a verified ZIP backup under `storage/backups/`.
    Scopes: 'database' | 'products' | 'theme' | 'media' | 'full'
    """
    BACKUPS_DIR.mkdir(parents=True, exist_ok=True)
    ts = datetime.datetime.now().strftime("%Y%m%d_%H%M%S")
    safe_scope = safe_filename(scope, "database")
    zip_name = f"pmb_backup_{safe_scope}_{ts}.zip"
    zip_path = BACKUPS_DIR / zip_name

    manifest: dict[str, Any] = {
        "app": "piano-mien-bac-cms",
        "version": 1,
        "scope": safe_scope,
        "note": note[:200],
        "created_by": created_by,
        "created_at": utc_now_iso(),
        "files": {},
    }

    with tempfile.TemporaryDirectory() as tmpdir:
        tmp = pathlib.Path(tmpdir)
        with zipfile.ZipFile(zip_path, "w", compression=zipfile.ZIP_DEFLATED) as zf:
            def add_bytes(arcname: str, data: bytes) -> None:
                zf.writestr(arcname, data)
                manifest["files"][arcname] = {
                    "size": len(data),
                    "sha256": _sha256_bytes(data),
                }

            def add_file(arcname: str, fpath: pathlib.Path) -> None:
                data = fpath.read_bytes()
                add_bytes(arcname, data)

            if safe_scope in ("database", "full") and DB_PATH.exists():
                db_snap = tmp / "pmb_cms.db"
                _sqlite_safe_copy(DB_PATH, db_snap)
                add_file("database/pmb_cms.db", db_snap)

            if safe_scope in ("products", "full") and DB_PATH.exists():
                with db_session() as conn:
                    prods = rows_to_list(conn.execute("SELECT * FROM products ORDER BY id").fetchall())
                    variants = rows_to_list(conn.execute("SELECT * FROM product_variants ORDER BY id").fetchall())
                    cols = rows_to_list(conn.execute("SELECT * FROM collections ORDER BY id").fetchall())
                    pcs = rows_to_list(conn.execute("SELECT * FROM product_collections").fetchall())
                    brands = rows_to_list(conn.execute("SELECT * FROM brands ORDER BY id").fetchall())
                add_bytes(
                    "exports/catalog_snapshot.json",
                    json.dumps(
                        {"products": prods, "variants": variants, "collections": cols, "product_collections": pcs, "brands": brands},
                        ensure_ascii=False,
                        indent=2,
                    ).encode("utf-8"),
                )

            if safe_scope in ("theme", "full") and DB_PATH.exists():
                with db_session() as conn:
                    themes = rows_to_list(conn.execute("SELECT * FROM theme_settings").fetchall())
                    sections = rows_to_list(conn.execute("SELECT * FROM sections ORDER BY sort_order").fetchall())
                    menus = rows_to_list(conn.execute("SELECT * FROM menus").fetchall())
                    banners = rows_to_list(conn.execute("SELECT * FROM banners ORDER BY sort_order").fetchall())
                    settings = rows_to_list(conn.execute("SELECT * FROM site_settings").fetchall())
                    showrooms = rows_to_list(conn.execute("SELECT * FROM showrooms ORDER BY sort_order").fetchall())
                add_bytes(
                    "exports/theme_snapshot.json",
                    json.dumps(
                        {
                            "theme_settings": themes,
                            "sections": sections,
                            "menus": menus,
                            "banners": banners,
                            "site_settings": settings,
                            "showrooms": showrooms,
                        },
                        ensure_ascii=False,
                        indent=2,
                    ).encode("utf-8"),
                )

            if safe_scope in ("media", "full"):
                uploads_dir = ROOT_DIR / "media" / "uploads"
                if uploads_dir.exists():
                    for f in uploads_dir.rglob("*"):
                        if f.is_file():
                            rel = f.relative_to(ROOT_DIR / "media").as_posix()
                            add_file(f"media/{rel}", f)
                # Also include custom assets images modified/added if scope == full
                assets_img_dir = ROOT_DIR / "frontend" / "assets" / "images"
                if safe_scope == "media" and not any(k.startswith("media/") for k in manifest["files"]):
                    for f in sorted(assets_img_dir.glob("hero-*.jpg")):
                        if f.is_file():
                            add_file(f"assets_images/{f.name}", f)

            if safe_scope == "full":
                data_dir = ROOT_DIR / "data"
                for fname in ("collections.json", "pages.json"):
                    fp = data_dir / fname
                    if fp.exists():
                        add_file(f"legacy_data/{fname}", fp)

            zf.writestr("manifest.json", json.dumps(manifest, ensure_ascii=False, indent=2))

    size_bytes = zip_path.stat().st_size
    return {
        "filename": zip_name,
        "scope": safe_scope,
        "note": manifest["note"],
        "created_by": created_by,
        "created_at": manifest["created_at"],
        "size_bytes": size_bytes,
        "file_count": len(manifest["files"]),
    }


def list_backups() -> list[dict[str, Any]]:
    BACKUPS_DIR.mkdir(parents=True, exist_ok=True)
    items: list[dict[str, Any]] = []
    for p in sorted(BACKUPS_DIR.glob("*.zip"), key=lambda x: x.stat().st_mtime, reverse=True):
        meta = {
            "filename": p.name,
            "scope": "unknown",
            "note": "",
            "created_by": "",
            "created_at": datetime.datetime.fromtimestamp(p.stat().st_mtime, tz=datetime.timezone.utc).replace(microsecond=0).isoformat(),
            "size_bytes": p.stat().st_size,
            "file_count": 0,
            "valid": False,
        }
        try:
            with zipfile.ZipFile(p, "r") as zf:
                if "manifest.json" in zf.namelist():
                    mf = json.loads(zf.read("manifest.json").decode("utf-8"))
                    meta["scope"] = mf.get("scope", "unknown")
                    meta["note"] = mf.get("note", "")
                    meta["created_by"] = mf.get("created_by", "")
                    meta["created_at"] = mf.get("created_at", meta["created_at"])
                    meta["file_count"] = len(mf.get("files") or {})
                    meta["valid"] = mf.get("app") == "piano-mien-bac-cms"
        except Exception:
            meta["valid"] = False
        items.append(meta)
    return items


def verify_backup_zip(zip_path: pathlib.Path) -> dict[str, Any]:
    if not zip_path.exists() or not zipfile.is_zipfile(zip_path):
        raise HTTPException(status_code=400, detail="File sao lưu không phải định dạng ZIP hợp lệ.")
    with zipfile.ZipFile(zip_path, "r") as zf:
        if "manifest.json" not in zf.namelist():
            raise HTTPException(status_code=400, detail="File sao lưu thiếu manifest.json.")
        manifest = json.loads(zf.read("manifest.json").decode("utf-8"))
        if manifest.get("app") != "piano-mien-bac-cms":
            raise HTTPException(status_code=400, detail="File sao lưu không thuộc hệ thống Piano Miền Bắc CMS.")
        files_meta = manifest.get("files") or {}
        for arcname, finfo in files_meta.items():
            if ".." in arcname or arcname.startswith("/"):
                raise HTTPException(status_code=400, detail=f"Đường dẫn nguy hiểm trong file backup: {arcname}")
            if arcname not in zf.namelist():
                raise HTTPException(status_code=400, detail=f"Thiếu tệp {arcname} trong gói sao lưu.")
            data = zf.read(arcname)
            if _sha256_bytes(data) != finfo.get("sha256"):
                raise HTTPException(status_code=400, detail=f"Sai checksum toàn vẹn cho tệp {arcname}.")
        # Validate SQLite integrity if database included
        if "database/pmb_cms.db" in zf.namelist():
            with tempfile.TemporaryDirectory() as tmpdir:
                test_db = pathlib.Path(tmpdir) / "test.db"
                test_db.write_bytes(zf.read("database/pmb_cms.db"))
                conn = sqlite3.connect(str(test_db))
                try:
                    res = conn.execute("PRAGMA integrity_check;").fetchone()
                    if not res or res[0] != "ok":
                        raise HTTPException(status_code=400, detail="Cơ sở dữ liệu trong file sao lưu bị hỏng.")
                finally:
                    conn.close()
    return manifest


def restore_backup_file(filename: str, restored_by: str = "admin") -> dict[str, Any]:
    zip_path = ensure_within_dir(BACKUPS_DIR / filename, BACKUPS_DIR)
    manifest = verify_backup_zip(zip_path)

    # Always take an automatic safety backup BEFORE restoring!
    safety = create_backup(scope="database", note=f"Auto safety backup before restore {filename}", created_by=restored_by)

    restored_parts: list[str] = []
    with zipfile.ZipFile(zip_path, "r") as zf:
        if "database/pmb_cms.db" in zf.namelist():
            with tempfile.TemporaryDirectory() as tmpdir:
                tmp_db = pathlib.Path(tmpdir) / "restore.db"
                tmp_db.write_bytes(zf.read("database/pmb_cms.db"))
                # Use SQLite online backup API into live DB_PATH so open WAL readers don't corrupt
                _sqlite_safe_copy(tmp_db, DB_PATH)
                restored_parts.append("database")
        elif "exports/theme_snapshot.json" in zf.namelist():
            snap = json.loads(zf.read("exports/theme_snapshot.json").decode("utf-8"))
            with db_session() as conn:
                if snap.get("theme_settings"):
                    conn.execute("DELETE FROM theme_settings")
                    for row in snap["theme_settings"]:
                        conn.execute(
                            """
                            INSERT INTO theme_settings (id, preset_name, label, is_active, is_default, settings_json, draft_settings_json, updated_at)
                            VALUES (?, ?, ?, ?, ?, ?, ?, ?)
                            """,
                            (row["id"], row["preset_name"], row.get("label", ""), row["is_active"], row["is_default"], row["settings_json"], row.get("draft_settings_json"), utc_now_iso()),
                        )
                if snap.get("sections"):
                    conn.execute("DELETE FROM sections")
                    for row in snap["sections"]:
                        conn.execute(
                            """
                            INSERT INTO sections (id, page_key, section_key, section_type, title, sort_order, is_visible, settings_json, draft_settings_json, draft_sort_order, draft_is_visible, updated_at)
                            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                            """,
                            (row["id"], row["page_key"], row["section_key"], row["section_type"], row["title"], row["sort_order"], row["is_visible"], row["settings_json"], row.get("draft_settings_json"), row.get("draft_sort_order"), row.get("draft_is_visible"), utc_now_iso()),
                        )
                if snap.get("menus"):
                    conn.execute("DELETE FROM menus")
                    for row in snap["menus"]:
                        conn.execute(
                            "INSERT INTO menus (id, code, name, items_json, updated_at) VALUES (?, ?, ?, ?, ?)",
                            (row["id"], row["code"], row["name"], row["items_json"], utc_now_iso()),
                        )
                if snap.get("banners"):
                    conn.execute("DELETE FROM banners")
                    for row in snap["banners"]:
                        cols = list(row.keys())
                        placeholders = ",".join("?" for _ in cols)
                        conn.execute(f"INSERT INTO banners ({','.join(cols)}) VALUES ({placeholders})", [row[c] for c in cols])
                if snap.get("site_settings"):
                    for row in snap["site_settings"]:
                        conn.execute(
                            "INSERT OR REPLACE INTO site_settings (key, value_json, group_name, updated_at) VALUES (?, ?, ?, ?)",
                            (row["key"], row["value_json"], row.get("group_name", "general"), utc_now_iso()),
                        )
            restored_parts.append("theme")

        # Restore uploaded media files safely
        media_restored = 0
        media_base = ROOT_DIR / "media"
        for name in zf.namelist():
            if name.startswith("media/uploads/") and not name.endswith("/"):
                rel = name[len("media/"):]
                dest = ensure_within_dir(media_base / rel, media_base)
                dest.parent.mkdir(parents=True, exist_ok=True)
                dest.write_bytes(zf.read(name))
                media_restored += 1
        if media_restored:
            restored_parts.append(f"media({media_restored})")

    return {
        "restored_from": filename,
        "scope": manifest.get("scope"),
        "restored_parts": restored_parts,
        "safety_backup": safety["filename"],
    }
