"""
Global Media Manager Engine for Piano Miền Bắc CMS.

Provides:
- Full multi-source scanning (filesystem assets/media/uploads + SQLite DB tables + CSS/HTML/JSON files)
- Incremental SHA-256 + 64-bit Perceptual dHash (multi-index Hamming distance) + variant stem grouping
- Media Reference Index (`global_media_items` & `global_media_refs`)
- Atomic, rollback-safe Global Delete ("Xóa khỏi toàn bộ website") & Scoped/Global Replace
- 30-day configurable Trash Vault (`storage/media_trash/`) with Conflict Detection on Restore
- Safe cached thumbnail generator (`storage/media_thumbs/`)
"""

from __future__ import annotations

import datetime
import hashlib
import json
import os
import pathlib
import posixpath
import re
import shutil
import threading
import time
import urllib.parse
import uuid
from concurrent.futures import ThreadPoolExecutor
from typing import Any, Optional

from bs4 import BeautifulSoup
from PIL import Image

from cms.db import (
    IS_VERCEL,
    MEDIA_THUMBS_DIR,
    MEDIA_TRASH_DIR,
    ROOT_DIR,
    STORAGE_DIR,
    db_session,
    parse_json_col,
    row_to_dict,
    rows_to_list,
    utc_now_iso,
)
from cms.security import ensure_within_dir, log_audit
from cms.store_bridge import cms_store

IMAGE_EXTS = {".jpg", ".jpeg", ".png", ".webp", ".gif", ".svg", ".ico", ".bmp", ".avif"}
IGNORE_EXTS = {".woff", ".woff2", ".ttf", ".eot", ".otf", ".mp4", ".webm", ".mp3", ".pdf", ".css", ".js", ".map"}

DEFAULT_ESSENTIAL_URLS = {
    "/assets/images/logo.png",
    "/assets/images/logo-white.png",
    "/assets/images/favicon.png",
    "/assets/images/no-image.png",
}

CSS_URL_RE = re.compile(r"url\(\s*['\"]?([^)'\"\s]+)['\"]?\s*\)", re.IGNORECASE)
HTML_ATTR_RE = re.compile(
    r"""(?:src|data-src|data-image|poster)\s*=\s*["']([^"']+)["']""",
    re.IGNORECASE,
)
STYLE_URL_RE = re.compile(r"background(?:-image)?\s*:[^;{}]*url\(\s*['\"]?([^)'\"\s]+)['\"]?\s*\)[^;{}]*;?", re.IGNORECASE)
VARIANT_SUFFIX_RE = re.compile(
    r"(?:_(?:pico|icon|thumb|compact|medium|large|grande|1024x1024|2048x2048|master|\d{2,4}x\d{2,4})|-\d{2,4}x\d{2,4}|-scaled)(?:@\dx)?$",
    re.IGNORECASE,
)
HARAVAN_SIZE_TOKEN_RE = re.compile(r"_(?:pico|icon|thumb|compact|medium|large|grande|1024x1024|2048x2048|master)(?=\.[a-z0-9]+$)", re.IGNORECASE)

_SCAN_LOCK = threading.Lock()
SCAN_STATE: dict[str, Any] = {
    "running": False,
    "phase": "idle",
    "message": "Sẵn sàng quét toàn bộ website",
    "total": 0,
    "done": 0,
    "percent": 0,
    "started_at": None,
    "finished_at": None,
    "last_summary": {},
    "error": "",
}


def get_scan_state() -> dict[str, Any]:
    with _SCAN_LOCK:
        return dict(SCAN_STATE)


def _set_scan_state(**kwargs: Any) -> None:
    with _SCAN_LOCK:
        SCAN_STATE.update(kwargs)


def _hash_text(val: Any) -> str:
    s = "" if val is None else str(val)
    return hashlib.sha256(s.encode("utf-8", errors="replace")).hexdigest()[:24]


def _get_retention_days(conn) -> int:
    row = conn.execute("SELECT value_json FROM site_settings WHERE key = 'media_trash_retention_days'").fetchone()
    if row:
        try:
            d = int(parse_json_col(row["value_json"], 30))
            return max(1, min(3650, d))
        except Exception:
            pass
    return 30


def is_candidate_image_url(raw: str) -> bool:
    if not raw or not isinstance(raw, str):
        return False
    s = raw.strip()
    if not s or s.startswith(("data:", "javascript:", "mailto:", "tel:", "#")):
        return False
    if "{" in s or "<" in s or len(s) > 600:
        return False
    low = s.lower().split("?")[0].split("#")[0]
    ext = posixpath.splitext(low)[1]
    if ext in IGNORE_EXTS:
        return False
    if ext in IMAGE_EXTS:
        return True
    # Also accept CDN/external endpoints with known image segments or Hstatic / YouTube thumbnails
    if any(k in low for k in ("/media/", "/assets/images/", "/uploads/", "img.youtube.com/vi/")):
        return ext == "" or ext in IMAGE_EXTS
    return False


def normalize_image_url(raw: str, css_file: Optional[pathlib.Path] = None) -> str:
    s = (raw or "").strip()
    if not s:
        return ""
    if s.startswith("//"):
        s = "https:" + s
    # Normalize localhost prefixes
    s = re.sub(r"^https?://(?:127\.0\.0\.1|localhost)(?::\d+)?/", "/", s, flags=re.IGNORECASE)
    if css_file is not None and not s.startswith(("http://", "https://", "/")):
        try:
            resolved = (css_file.parent / s.split("?")[0].split("#")[0]).resolve()
            frontend_dir = (ROOT_DIR / "frontend").resolve()
            if str(resolved).startswith(str(frontend_dir)):
                rel = resolved.relative_to(frontend_dir).as_posix()
                return "/" + rel.lstrip("/")
            if str(resolved).startswith(str(ROOT_DIR.resolve())):
                rel = resolved.relative_to(ROOT_DIR.resolve()).as_posix()
                return "/" + rel.lstrip("/")
        except Exception:
            pass
    s = re.sub(r"^(?:\.\.?/)+(?=(?:media|assets|uploads)/)", "/", s, flags=re.IGNORECASE)
    if s.startswith(("media/", "assets/", "uploads/")):
        s = "/" + s
    if s.startswith("/"):
        # Canonicalize path without cache-buster query strings
        path_only = s.split("?")[0].split("#")[0]
        # Collapse duplicate slashes
        path_only = re.sub(r"/+", "/", path_only)
        return path_only
    # External URL: preserve query params unless hstatic version param v=
    parsed = urllib.parse.urlsplit(s)
    if parsed.scheme in ("http", "https"):
        clean_q = parsed.query
        if "hstatic.net" in (parsed.netloc or "").lower() and clean_q.startswith("v="):
            clean_q = ""
        return urllib.parse.urlunsplit((parsed.scheme.lower(), parsed.netloc.lower(), parsed.path, clean_q, ""))
    return s


def canonical_to_rel_path(canonical_url: str) -> str:
    if not canonical_url.startswith("/"):
        return ""
    rel = canonical_url.lstrip("/")
    if rel.startswith("assets/"):
        cand = ROOT_DIR / "frontend" / rel
        if cand.exists() and cand.is_file():
            return f"frontend/{rel}"
        return f"frontend/{rel}"
    return rel


def compute_variant_group(filename: str) -> str:
    base = posixpath.basename(filename).lower()
    stem, ext = posixpath.splitext(base)
    if not ext:
        return ""
    # Strip trailing hash hex fragments sometimes appended during scrape downloads
    s = VARIANT_SUFFIX_RE.sub("", stem)
    # Strip common leading md5-12 prefix from media/desc files (`a1b2c3d4e5f6_slug`)
    s = re.sub(r"^[0-9a-f]{10,16}_", "", s)
    s = VARIANT_SUFFIX_RE.sub("", s)
    s = re.sub(r"[^a-z0-9]+", "-", s).strip("-")
    if len(s) < 4 or s in {"image", "img", "photo", "logo", "banner", "thumb", "piano", "default", "file", "cdn"}:
        return ""
    return s


def _compute_dhash_from_pil(im: Image.Image) -> str:
    g = im.convert("L").resize((9, 8), Image.Resampling.BILINEAR)
    px = list(g.getdata())
    bits = 0
    for row in range(8):
        off = row * 9
        for col in range(8):
            bits = (bits << 1) | (1 if px[off + col] > px[off + col + 1] else 0)
    return f"{bits:016x}"


def inspect_local_image_file(abs_path: pathlib.Path, rel_path: str) -> dict[str, Any]:
    try:
        st = abs_path.stat()
        size_bytes = int(st.st_size)
        mtime_ns = int(st.st_mtime_ns)
        mtime_iso = datetime.datetime.fromtimestamp(st.st_mtime, tz=datetime.timezone.utc).replace(microsecond=0).isoformat()
    except OSError as exc:
        return {
            "file_path": rel_path,
            "size_bytes": 0,
            "file_mtime_ns": 0,
            "file_mtime": "",
            "sha256": "",
            "phash": "",
            "width": None,
            "height": None,
            "mime_type": "",
            "is_broken": 1,
            "broken_reason": f"Không thể đọc file: {exc}",
        }

    ext = abs_path.suffix.lower().lstrip(".")
    mime_map = {
        "jpg": "image/jpeg",
        "jpeg": "image/jpeg",
        "png": "image/png",
        "webp": "image/webp",
        "gif": "image/gif",
        "svg": "image/svg+xml",
        "ico": "image/x-icon",
        "bmp": "image/bmp",
        "avif": "image/avif",
    }
    mime = mime_map.get(ext, "application/octet-stream")

    if size_bytes <= 0:
        return {
            "file_path": rel_path,
            "size_bytes": 0,
            "file_mtime_ns": mtime_ns,
            "file_mtime": mtime_iso,
            "sha256": "",
            "phash": "",
            "width": None,
            "height": None,
            "mime_type": mime,
            "is_broken": 1,
            "broken_reason": "File rỗng (0 byte)",
        }

    try:
        h = hashlib.sha256()
        with abs_path.open("rb") as fh:
            for chunk in iter(lambda: fh.read(131072), b""):
                h.update(chunk)
        sha = h.hexdigest()
    except Exception as exc:
        return {
            "file_path": rel_path,
            "size_bytes": size_bytes,
            "file_mtime_ns": mtime_ns,
            "file_mtime": mtime_iso,
            "sha256": "",
            "phash": "",
            "width": None,
            "height": None,
            "mime_type": mime,
            "is_broken": 1,
            "broken_reason": f"Lỗi đọc SHA-256: {exc}",
        }

    width, height = None, None
    phash = ""
    is_broken = 0
    broken_reason = ""

    if ext == "svg":
        try:
            txt = abs_path.read_text(encoding="utf-8", errors="ignore")
            if "<svg" not in txt.lower():
                is_broken = 1
                broken_reason = "Tệp SVG không hợp lệ"
        except Exception:
            is_broken = 1
            broken_reason = "Không đọc được tệp SVG"
    else:
        try:
            with Image.open(abs_path) as im:
                width, height = im.size
                if width <= 0 or height <= 0:
                    is_broken = 1
                    broken_reason = "Kích thước ảnh bằng 0"
                else:
                    phash = _compute_dhash_from_pil(im)
        except Exception as exc:
            is_broken = 1
            broken_reason = f"Ảnh hỏng / không giải mã được ({type(exc).__name__})"

    return {
        "file_path": rel_path,
        "size_bytes": size_bytes,
        "file_mtime_ns": mtime_ns,
        "file_mtime": mtime_iso,
        "sha256": sha,
        "phash": phash,
        "width": width,
        "height": height,
        "mime_type": mime,
        "is_broken": is_broken,
        "broken_reason": broken_reason,
    }


def _origin_zone_for_url(canonical_url: str, rel_path: str) -> str:
    if not canonical_url.startswith("/"):
        return "external"
    low = (rel_path or canonical_url).lower()
    if "media/products/" in low:
        return "media_products"
    if "media/desc/" in low:
        return "media_desc"
    if "media/uploads/" in low:
        return "media_uploads"
    if "assets/images/" in low:
        return "assets_images"
    if "uploads/" in low:
        return "uploads"
    return "local_other"


def _walk_local_image_files() -> list[tuple[pathlib.Path, str, str]]:
    """Return list of (abs_path, rel_path_posix, canonical_url)."""
    out: list[tuple[pathlib.Path, str, str]] = []
    seen_canonical: set[str] = set()

    roots = [
        (ROOT_DIR / "media", "media", {"originals"}),
        (ROOT_DIR / "frontend" / "assets" / "images", "frontend/assets/images", set()),
        (ROOT_DIR / "uploads", "uploads", set()),
        (ROOT_DIR / "frontend" / "uploads", "frontend/uploads", set()),
    ]
    for base_dir, rel_prefix, skip_subdirs in roots:
        if not base_dir.exists() or not base_dir.is_dir():
            continue
        for cur_root, dirnames, filenames in os.walk(base_dir):
            dirnames[:] = [d for d in dirnames if d not in skip_subdirs and not d.startswith(".")]
            cur_p = pathlib.Path(cur_root)
            for fn in filenames:
                low = fn.lower()
                if ".cvtmp" in low or ".pmb_tmp" in low or ".dl_tmp" in low:
                    continue
                ext = pathlib.Path(fn).suffix.lower()
                if ext not in IMAGE_EXTS:
                    continue
                fp = cur_p / fn
                try:
                    rel_from_root = fp.relative_to(ROOT_DIR).as_posix()
                except ValueError:
                    continue
                if rel_from_root.startswith("frontend/assets/"):
                    can_url = "/" + rel_from_root[len("frontend/"):]
                elif rel_from_root.startswith("frontend/uploads/"):
                    can_url = "/" + rel_from_root[len("frontend/"):]
                else:
                    can_url = "/" + rel_from_root
                if can_url in seen_canonical:
                    continue
                seen_canonical.add(can_url)
                out.append((fp, rel_from_root, can_url))
    return out


def _extract_html_image_urls(html_text: str) -> list[str]:
    if not html_text:
        return []
    urls: list[str] = []
    for m in HTML_ATTR_RE.finditer(html_text):
        u = m.group(1).strip()
        if is_candidate_image_url(u):
            urls.append(u)
    for m in STYLE_URL_RE.finditer(html_text):
        u = m.group(2 if m.lastindex and m.lastindex >= 2 else 1).strip()
        if is_candidate_image_url(u):
            urls.append(u)
    return urls


def _walk_json_urls(obj: Any, path_prefix: str = "") -> list[tuple[str, str]]:
    found: list[tuple[str, str]] = []
    if isinstance(obj, dict):
        for k, v in obj.items():
            sub_k = f"{path_prefix}.{k}" if path_prefix else str(k)
            found.extend(_walk_json_urls(v, sub_k))
    elif isinstance(obj, list):
        for i, v in enumerate(obj):
            found.extend(_walk_json_urls(v, f"{path_prefix}[{i}]"))
    elif isinstance(obj, str):
        if "<img" in obj or "background-image" in obj:
            for u in _extract_html_image_urls(obj):
                found.append((path_prefix, u))
        elif is_candidate_image_url(obj):
            found.append((path_prefix, obj))
    return found


def _build_essential_set(conn) -> set[str]:
    essentials = set(DEFAULT_ESSENTIAL_URLS)
    for key in ("logo_url", "logo_white_url", "favicon_url"):
        row = conn.execute("SELECT value_json FROM site_settings WHERE key = ?", (key,)).fetchone()
        if row:
            v = parse_json_col(row["value_json"], "")
            if isinstance(v, str) and v.strip():
                essentials.add(normalize_image_url(v))
    return essentials


def _collect_all_references(conn) -> list[dict[str, Any]]:
    """Collect structured references from DB tables, static CSS/HTML/JSON, and derived storefront views."""
    refs: list[dict[str, Any]] = []
    seen_dedupe: set[tuple[str, str, str, str, str]] = set()

    def add_ref(
        raw_url: str,
        ref_kind: str,
        source_layer: str,
        entity_type: str,
        entity_id: Any,
        field_name: str,
        page_url: str,
        page_label: str,
        alt_preview: str = "",
        css_file: Optional[pathlib.Path] = None,
    ) -> None:
        can = normalize_image_url(raw_url, css_file=css_file)
        if not can or not is_candidate_image_url(can if can.startswith("/") else raw_url):
            return
        if can.startswith("http") and source_layer in ("html", "json") and hasattr(cms_store, "resolver"):
            mapped = cms_store.resolver.resolve(can)
            if mapped and mapped.startswith(("/media/", "/assets/images/")) and mapped != "/assets/images/no-image.png":
                can = normalize_image_url(mapped)
        eid = str(entity_id)
        dk = (can, source_layer, entity_type, eid, field_name)
        if dk in seen_dedupe:
            return
        seen_dedupe.add(dk)
        refs.append({
            "raw_url": raw_url.strip(),
            "canonical_url": can,
            "ref_kind": ref_kind,
            "source_layer": source_layer,
            "entity_type": entity_type,
            "entity_id": eid,
            "field_name": field_name,
            "page_url": page_url,
            "page_label": page_label,
            "alt_preview": (alt_preview or "")[:140],
        })

    # Pre-index homepage product rows from sections so shared_product refs are accurate
    featured_handles: dict[str, str] = {}
    for s in conn.execute("SELECT section_key, section_type, title, settings_json FROM sections WHERE is_visible = 1").fetchall():
        if s["section_type"] == "product_row":
            cfg = parse_json_col(s["settings_json"], {})
            ch = (cfg.get("collection_handle") or "").strip()
            if ch:
                featured_handles[ch] = s["title"] or cfg.get("heading") or "Trang chủ"

    # Collection lookup for shared_product catalog references
    col_by_id = {
        int(r["id"]): {"handle": r["handle"], "title": r["title"]}
        for r in conn.execute("SELECT id, handle, title FROM collections WHERE is_deleted = 0").fetchall()
    }
    prod_cols: dict[int, list[dict[str, str]]] = {}
    for pc in conn.execute("SELECT product_id, collection_id FROM product_collections").fetchall():
        cinfo = col_by_id.get(int(pc["collection_id"]))
        if cinfo:
            prod_cols.setdefault(int(pc["product_id"]), []).append(cinfo)

    # 1. Products + Variants + Derived Storefront usages (Homepage/Collection/Search)
    for r in conn.execute(
        "SELECT id, handle, title, featured_image, images_json, body_html, is_featured, status FROM products WHERE is_deleted = 0"
    ).fetchall():
        pid = int(r["id"])
        p_handle = r["handle"] or ""
        p_title = r["title"] or p_handle
        p_url = f"/products/{p_handle}"
        feat = (r["featured_image"] or "").strip()
        imgs = parse_json_col(r["images_json"], []) or []

        if feat and feat != "/assets/images/no-image.png":
            add_ref(feat, "direct", "db", "product", pid, "featured_image", p_url, f"Sản phẩm ({p_title}) → Ảnh đại diện", p_title)
            if (r["status"] or "published") == "published":
                if r["is_featured"]:
                    add_ref(feat, "shared_product", "db", "product", pid, "shared_homepage", "/", f"Trang chủ → Sản phẩm nổi bật ({p_title})", p_title)
                for cinfo in prod_cols.get(pid, [])[:3]:
                    add_ref(
                        feat, "shared_product", "db", "product", pid, f"shared_collection:{cinfo['handle']}",
                        f"/collections/{cinfo['handle']}", f"Danh mục {cinfo['title']} → {p_title}", p_title,
                    )
                    if cinfo["handle"] in featured_handles and not r["is_featured"]:
                        add_ref(
                            feat, "shared_product", "db", "product", pid, f"shared_home_col:{cinfo['handle']}",
                            "/", f"Trang chủ → {featured_handles[cinfo['handle']]} → {p_title}", p_title,
                        )
                add_ref(
                    feat, "shared_product", "db", "product", pid, "shared_search",
                    f"/search?q={urllib.parse.quote(p_title[:32])}", f"Kết quả tìm kiếm → {p_title}", p_title,
                )

        for idx, g_url in enumerate(imgs):
            if isinstance(g_url, str) and g_url.strip() and g_url != "/assets/images/no-image.png":
                kind = "derived_thumb" if HARAVAN_SIZE_TOKEN_RE.search(g_url) and idx > 0 else "direct"
                add_ref(g_url, kind, "db", "product", pid, f"images_json[{idx}]", p_url, f"Trang chi tiết SP ({p_title}) → Gallery #{idx + 1}", p_title)

        for bu in _extract_html_image_urls(r["body_html"] or ""):
            kind = "derived_thumb" if HARAVAN_SIZE_TOKEN_RE.search(bu) else "direct"
            add_ref(bu, kind, "db", "product", pid, "body_html", p_url, f"Trang chi tiết SP ({p_title}) → Mô tả chi tiết", p_title)

    for vr in conn.execute(
        "SELECT pv.id, pv.product_id, pv.title, pv.featured_image, p.handle, p.title AS ptitle "
        "FROM product_variants pv JOIN products p ON p.id = pv.product_id WHERE p.is_deleted = 0 AND pv.featured_image != ''"
    ).fetchall():
        add_ref(
            vr["featured_image"], "direct", "db", "product_variant", vr["id"], "featured_image",
            f"/products/{vr['handle']}", f"Sản phẩm ({vr['ptitle']}) → Biến thể {vr['title']}", vr["title"],
        )

    # 2. Collections
    for r in conn.execute("SELECT id, handle, title, image_url, banner_url, description, og_image FROM collections WHERE is_deleted = 0").fetchall():
        ch = r["handle"] or ""
        ct = r["title"] or ch
        curl = f"/collections/{ch}"
        if r["image_url"]:
            add_ref(r["image_url"], "direct", "db", "collection", r["id"], "image_url", curl, f"Danh mục ({ct}) → Ảnh đại diện", ct)
        if r["banner_url"]:
            add_ref(r["banner_url"], "direct", "db", "collection", r["id"], "banner_url", curl, f"Danh mục ({ct}) → Banner", ct)
        if r["og_image"]:
            add_ref(r["og_image"], "direct", "db", "collection", r["id"], "og_image", curl, f"Danh mục ({ct}) → OG SEO", ct)
        for bu in _extract_html_image_urls(r["description"] or ""):
            add_ref(bu, "direct", "db", "collection", r["id"], "description", curl, f"Danh mục ({ct}) → Mô tả", ct)

    # 3. Banners
    for r in conn.execute("SELECT id, title, placement, desktop_image, mobile_image FROM banners").fetchall():
        bt = r["title"] or f"Banner #{r['id']}"
        if r["desktop_image"]:
            add_ref(r["desktop_image"], "direct", "db", "banner", r["id"], "desktop_image", "/", f"Trang chủ → Hero Slider ({bt}) [Desktop]", bt)
        if r["mobile_image"]:
            add_ref(r["mobile_image"], "direct", "db", "banner", r["id"], "mobile_image", "/", f"Trang chủ → Hero Slider ({bt}) [Mobile]", bt)

    # 4. Videos
    for r in conn.execute("SELECT id, title, thumbnail_url FROM videos").fetchall():
        vt = r["title"] or f"Video #{r['id']}"
        if r["thumbnail_url"]:
            add_ref(r["thumbnail_url"], "direct", "db", "video", r["id"], "thumbnail_url", "/", f"Trang chủ → Video Shopping ({vt})", vt)

    # 5. Showrooms
    for r in conn.execute("SELECT id, name, image_url FROM showrooms").fetchall():
        if r["image_url"]:
            add_ref(r["image_url"], "direct", "db", "showroom", r["id"], "image_url", "/pages/lienhe", f"Showroom → {r['name']}", r["name"])

    # 6. Brands
    for r in conn.execute("SELECT id, name, logo_url, banner_url FROM brands").fetchall():
        bn = r["name"] or f"Thương hiệu #{r['id']}"
        qurl = f"/collections/vendors?q={urllib.parse.quote(bn)}"
        if r["logo_url"]:
            add_ref(r["logo_url"], "direct", "db", "brand", r["id"], "logo_url", qurl, f"Thương hiệu ({bn}) → Logo", bn)
        if r["banner_url"]:
            add_ref(r["banner_url"], "direct", "db", "brand", r["id"], "banner_url", qurl, f"Thương hiệu ({bn}) → Banner", bn)

    # 7. Articles
    for r in conn.execute("SELECT id, slug, category, title, featured_image, content_html FROM articles WHERE is_deleted = 0").fetchall():
        aurl = f"/blogs/{r['category']}/{r['slug']}"
        at = r["title"] or r["slug"]
        if r["featured_image"]:
            add_ref(r["featured_image"], "direct", "db", "article", r["id"], "featured_image", aurl, f"Bài viết ({at}) → Ảnh đại diện", at)
        for au in _extract_html_image_urls(r["content_html"] or ""):
            kind = "derived_thumb" if HARAVAN_SIZE_TOKEN_RE.search(au) else "direct"
            add_ref(au, kind, "db", "article", r["id"], "content_html", aurl, f"Bài viết ({at}) → Nội dung", at)

    # 8. Pages
    for r in conn.execute("SELECT id, slug, title, content_html FROM pages WHERE is_deleted = 0").fetchall():
        purl = f"/pages/{r['slug']}"
        pt = r["title"] or r["slug"]
        for pu in _extract_html_image_urls(r["content_html"] or ""):
            add_ref(pu, "direct", "db", "page", r["id"], "content_html", purl, f"Trang nội dung ({pt})", pt)

    # 9. Homepage Sections
    for r in conn.execute("SELECT id, section_key, title, settings_json, draft_settings_json FROM sections").fetchall():
        st = r["title"] or r["section_key"]
        for col_name in ("settings_json", "draft_settings_json"):
            raw_j = r[col_name]
            if not raw_j:
                continue
            cfg = parse_json_col(raw_j, {})
            for jpath, u in _walk_json_urls(cfg):
                add_ref(u, "direct", "db", "section", r["id"], f"{col_name}:{jpath}", "/", f"Trang chủ → Section {st} ({jpath})", st)

    # 10. Site Settings
    for r in conn.execute("SELECT key, value_json, group_name FROM site_settings").fetchall():
        val = parse_json_col(r["value_json"], r["value_json"])
        for jpath, u in _walk_json_urls(val):
            fk = r["key"] + (f":{jpath}" if jpath else "")
            add_ref(u, "direct", "db", "setting", r["key"], fk, "/", f"Cấu hình hệ thống → {r['key']}", r["key"])

    # 11. Legacy Admin Media Library rows
    for r in conn.execute("SELECT id, url, alt_text, filename FROM media").fetchall():
        if r["url"]:
            add_ref(r["url"], "direct", "db", "media", r["id"], "url", "/admin#media", f"Thư viện Media cũ → {r['filename']}", r["alt_text"] or r["filename"])

    # 12. CSS Files
    css_dir = ROOT_DIR / "frontend" / "assets" / "css"
    if css_dir.exists():
        for css_p in sorted(css_dir.glob("*.css")):
            rel_css = css_p.relative_to(ROOT_DIR).as_posix()
            try:
                txt = css_p.read_text(encoding="utf-8", errors="ignore")
            except Exception:
                continue
            for m in CSS_URL_RE.finditer(txt):
                raw_u = m.group(1).strip()
                can = normalize_image_url(raw_u, css_file=css_p)
                if is_candidate_image_url(can):
                    add_ref(raw_u, "direct", "css", "css", rel_css, "css_url", "/", f"CSS → {css_p.name}", css_p.name, css_file=css_p)

    # 13. Static HTML Files (index, templates, pages, blogs)
    html_dirs: list[tuple[pathlib.Path, str, str]] = [
        (ROOT_DIR / "frontend" / "index.html", "html", "/"),
    ]
    for td in (ROOT_DIR / "frontend" / "templates", ROOT_DIR / "frontend" / "pages", ROOT_DIR / "frontend" / "blogs"):
        if td.exists():
            for hp in sorted(td.glob("*.html")):
                if td.name == "pages":
                    purl = f"/pages/{hp.stem}"
                elif td.name == "blogs":
                    purl = f"/blogs/{hp.stem}"
                else:
                    purl = "/"
                html_dirs.append((hp, "html", purl))
    for hp, layer, purl in html_dirs:
        if not hp.exists() or not hp.is_file():
            continue
        rel_h = hp.relative_to(ROOT_DIR).as_posix()
        try:
            txt = hp.read_text(encoding="utf-8", errors="ignore")
        except Exception:
            continue
        for u in _extract_html_image_urls(txt):
            add_ref(u, "direct", layer, "html", rel_h, "html_attr", purl, f"HTML nguồn → {rel_h}", hp.name, css_file=hp)

    # 14. Static JSON files in data/ (skip download lookup maps *_local_images.json)
    data_dir = ROOT_DIR / "data"
    if data_dir.exists():
        for jp in sorted(data_dir.glob("*.json")):
            if jp.name.endswith("_local_images.json"):
                continue
            rel_j = jp.relative_to(ROOT_DIR).as_posix()
            try:
                raw_txt = jp.read_text(encoding="utf-8", errors="ignore")
                # Fast regex scan on large JSONs instead of recursive AST walk over 100k nodes when simple string match works
                for m in re.finditer(r'"([^"\r\n]{4,500})"', raw_txt):
                    val = m.group(1)
                    if "<img" in val or "background-image" in val:
                        for hu in _extract_html_image_urls(val):
                            add_ref(hu, "direct", "json", "json", rel_j, "json_html", "/", f"JSON nguồn → {jp.name}", jp.name)
                    elif ("/" in val or "." in val) and is_candidate_image_url(val):
                        add_ref(val, "direct", "json", "json", rel_j, "json_val", "/", f"JSON nguồn → {jp.name}", jp.name)
            except Exception:
                continue

    return refs


def _cluster_similar_hashes(items: list[dict[str, Any]]) -> None:
    """
    Populate `dup_sha_count`, `sim_group_count`, `sim_group_id` on items in-place.
    Uses exact SHA-256 counting + Multi-Index Hashing (6 bands of 10-11 bits for dHash <= 5 bits) + normalized variant_group.
    Never merges automatically; only detects and labels cleanly.
    """
    sha_counts: dict[str, int] = {}
    for it in items:
        s = it.get("sha256") or ""
        if s:
            sha_counts[s] = sha_counts.get(s, 0) + 1
    for it in items:
        s = it.get("sha256") or ""
        it["dup_sha_count"] = sha_counts.get(s, 1) if s else 1

    n = len(items)
    parent = list(range(n))

    def find(x: int) -> int:
        while parent[x] != x:
            parent[x] = parent[parent[x]]
            x = parent[x]
        return x

    def union(a: int, b: int) -> None:
        ra, rb = find(a), find(b)
        if ra != rb:
            if ra < rb:
                parent[rb] = ra
            else:
                parent[ra] = rb

    # Group by meaningful variant_group stem
    vg_buckets: dict[str, list[int]] = {}
    for idx, it in enumerate(items):
        vg = it.get("variant_group") or ""
        if vg:
            vg_buckets.setdefault(vg, []).append(idx)
    for idxs in vg_buckets.values():
        if 2 <= len(idxs) <= 40:
            base = idxs[0]
            for j in idxs[1:]:
                union(base, j)

    # Multi-index hashing on 64-bit dHash (Hamming distance <= 4)
    # 6 bands across 64 bits guarantee >= 1 exact band collision for Hamming <= 5
    band_masks = [
        (0, 0x7FF),     # 11 bits
        (11, 0x7FF),    # 11 bits
        (22, 0x7FF),    # 11 bits
        (33, 0x7FF),    # 11 bits
        (44, 0x3FF),    # 10 bits
        (54, 0x3FF),    # 10 bits
    ]
    hashes: list[Optional[int]] = [None] * n
    buckets: list[dict[int, list[int]]] = [{} for _ in range(6)]
    for idx, it in enumerate(items):
        ph = it.get("phash") or ""
        if len(ph) != 16:
            continue
        try:
            hv = int(ph, 16)
        except ValueError:
            continue
        # Reject near-blank/solid frames (low bit diversity)
        bc = hv.bit_count()
        if bc < 8 or bc > 56:
            continue
        hashes[idx] = hv
        for bi, (shift, mask) in enumerate(band_masks):
            key = (hv >> shift) & mask
            buckets[bi].setdefault(key, []).append(idx)

    for idx in range(n):
        hv = hashes[idx]
        if hv is None:
            continue
        candidates: set[int] = set()
        for bi, (shift, mask) in enumerate(band_masks):
            lst = buckets[bi].get((hv >> shift) & mask)
            if lst and len(lst) <= 90:
                candidates.update(lst)
        for j in candidates:
            if j <= idx:
                continue
            hj = hashes[j]
            if hj is not None and (hv ^ hj).bit_count() <= 4:
                union(idx, j)

    comp_members: dict[int, list[int]] = {}
    for idx in range(n):
        root = find(idx)
        comp_members.setdefault(root, []).append(idx)

    for root, members in comp_members.items():
        cnt = len(members)
        if cnt <= 1:
            items[members[0]]["sim_group_count"] = 1
            items[members[0]]["sim_group_id"] = ""
        else:
            gid = items[root].get("sha256", "")[:10] or items[root].get("phash", "")[:10] or f"g{root}"
            gid = f"sim_{gid}_{root}"
            for idx in members:
                items[idx]["sim_group_count"] = cnt
                items[idx]["sim_group_id"] = gid


def run_global_media_scan(user: Optional[dict[str, Any]] = None, force_rehash: bool = False) -> dict[str, Any]:
    """Full idempotent website image scan & index rebuild inside SQLite."""
    with _SCAN_LOCK:
        if SCAN_STATE["running"]:
            return {"already_running": True, **SCAN_STATE}
        SCAN_STATE.update({
            "running": True,
            "phase": "collecting",
            "message": "Đang quét danh sách tệp hình ảnh trên ổ đĩa...",
            "total": 0,
            "done": 0,
            "percent": 2,
            "started_at": utc_now_iso(),
            "finished_at": None,
            "error": "",
        })

    try:
        t0 = time.time()
        local_files = _walk_local_image_files()
        _set_scan_state(
            phase="hashing",
            message=f"Đang phân tích SHA-256 & Perceptual Hash cho {len(local_files):,} ảnh...",
            total=len(local_files),
            done=0,
            percent=8,
        )

        # Load cached file metadata so unchanged files skip Pillow decoding
        cached_meta: dict[str, dict[str, Any]] = {}
        with db_session() as conn:
            essentials = _build_essential_set(conn)
            if not force_rehash:
                for row in conn.execute(
                    "SELECT file_path, size_bytes, file_mtime_ns, file_mtime, sha256, phash, width, height, mime_type, is_broken, broken_reason "
                    "FROM global_media_items WHERE source_type = 'local' AND file_path != '' AND status = 'active'"
                ).fetchall():
                    cached_meta[row["file_path"]] = dict(row)

        to_inspect: list[tuple[pathlib.Path, str, str]] = []
        file_records: dict[str, dict[str, Any]] = {}

        for abs_p, rel_p, can_url in local_files:
            prev = cached_meta.get(rel_p)
            reused = False
            if prev and prev.get("sha256"):
                try:
                    st = abs_p.stat()
                    if int(st.st_size) == int(prev["size_bytes"]) and int(st.st_mtime_ns) == int(prev["file_mtime_ns"]):
                        file_records[can_url] = {
                            "canonical_url": can_url,
                            "file_path": rel_p,
                            "filename": abs_p.name,
                            "ext": abs_p.suffix.lower().lstrip("."),
                            "mime_type": prev["mime_type"],
                            "source_type": "local",
                            "origin_zone": _origin_zone_for_url(can_url, rel_p),
                            "size_bytes": int(prev["size_bytes"]),
                            "file_mtime_ns": int(prev["file_mtime_ns"]),
                            "file_mtime": prev["file_mtime"],
                            "sha256": prev["sha256"],
                            "phash": prev["phash"],
                            "width": prev["width"],
                            "height": prev["height"],
                            "is_broken": int(prev["is_broken"]),
                            "broken_reason": prev["broken_reason"] or "",
                        }
                        reused = True
                except OSError:
                    pass
            if not reused:
                to_inspect.append((abs_p, rel_p, can_url))

        if to_inspect:
            done_cnt = len(file_records)
            total_cnt = max(1, len(local_files))
            with ThreadPoolExecutor(max_workers=8) as ex:
                for (abs_p, rel_p, can_url), meta in zip(
                    to_inspect, ex.map(lambda args: inspect_local_image_file(args[0], args[1]), to_inspect, chunksize=64)
                ):
                    file_records[can_url] = {
                        "canonical_url": can_url,
                        "file_path": rel_p,
                        "filename": abs_p.name,
                        "ext": abs_p.suffix.lower().lstrip("."),
                        "mime_type": meta["mime_type"],
                        "source_type": "local",
                        "origin_zone": _origin_zone_for_url(can_url, rel_p),
                        "size_bytes": meta["size_bytes"],
                        "file_mtime_ns": meta["file_mtime_ns"],
                        "file_mtime": meta["file_mtime"],
                        "sha256": meta["sha256"],
                        "phash": meta["phash"],
                        "width": meta["width"],
                        "height": meta["height"],
                        "is_broken": meta["is_broken"],
                        "broken_reason": meta["broken_reason"],
                    }
                    done_cnt += 1
                    if done_cnt % 500 == 0 or done_cnt == total_cnt:
                        pct = 10 + int(45 * done_cnt / total_cnt)
                        _set_scan_state(done=done_cnt, percent=pct)

        _set_scan_state(phase="references", message="Đang quét tham chiếu từ Database, HTML, CSS & JSON...", percent=62)
        with db_session() as conn:
            refs = _collect_all_references(conn)

        # Merge references into file_records (and create entries for missing local or external URLs)
        refs_by_url: dict[str, list[dict[str, Any]]] = {}
        for rf in refs:
            can = rf["canonical_url"]
            refs_by_url.setdefault(can, []).append(rf)
            if can not in file_records:
                if can.startswith("/"):
                    rel_p = canonical_to_rel_path(can)
                    fn = posixpath.basename(can) or "missing-image"
                    ext = posixpath.splitext(fn)[1].lower().lstrip(".")
                    file_records[can] = {
                        "canonical_url": can,
                        "file_path": rel_p,
                        "filename": fn,
                        "ext": ext,
                        "mime_type": f"image/{ext}" if ext else "",
                        "source_type": "local",
                        "origin_zone": _origin_zone_for_url(can, rel_p),
                        "size_bytes": 0,
                        "file_mtime_ns": 0,
                        "file_mtime": "",
                        "sha256": "",
                        "phash": "",
                        "width": None,
                        "height": None,
                        "is_broken": 1,
                        "broken_reason": "File không tồn tại trên ổ đĩa",
                    }
                else:
                    fn = posixpath.basename(urllib.parse.urlsplit(can).path) or "external-image"
                    ext = posixpath.splitext(fn)[1].lower().lstrip(".")
                    file_records[can] = {
                        "canonical_url": can,
                        "file_path": "",
                        "filename": fn,
                        "ext": ext,
                        "mime_type": f"image/{ext}" if ext else "image/external",
                        "source_type": "external",
                        "origin_zone": "external",
                        "size_bytes": 0,
                        "file_mtime_ns": 0,
                        "file_mtime": "",
                        "sha256": hashlib.sha256(can.encode("utf-8")).hexdigest(),
                        "phash": "",
                        "width": None,
                        "height": None,
                        "is_broken": 0,
                        "broken_reason": "",
                    }

        _set_scan_state(phase="clustering", message="Đang phân tích ảnh trùng lặp SHA-256 & ảnh tương tự dHash...", percent=80)
        items_list = list(file_records.values())
        now = utc_now_iso()
        for it in items_list:
            can = it["canonical_url"]
            my_refs = refs_by_url.get(can, [])
            it["variant_group"] = compute_variant_group(it["filename"])
            it["ref_count"] = len(my_refs)
            it["is_essential"] = 1 if can in essentials else 0
            raw_set = sorted({r["raw_url"] for r in my_refs if r["raw_url"] != can})[:20]
            it["extra_urls_json"] = json.dumps(raw_set, ensure_ascii=False)
            cats = sorted({r["entity_type"] for r in my_refs})
            it["category_tags_json"] = json.dumps(cats, ensure_ascii=False)

        _cluster_similar_hashes(items_list)

        _set_scan_state(phase="saving", message="Đang đồng bộ Media Reference Index vào SQLite...", percent=90)
        with db_session() as conn:
            existing_ids: dict[str, tuple[int, str]] = {
                r["canonical_url"]: (int(r["id"]), r["media_uid"])
                for r in conn.execute("SELECT id, media_uid, canonical_url FROM global_media_items").fetchall()
            }
            live_urls: set[str] = set()
            url_to_id: dict[str, int] = {}

            for it in items_list:
                can = it["canonical_url"]
                live_urls.add(can)
                if can in existing_ids:
                    mid, muid = existing_ids[can]
                    conn.execute(
                        """
                        UPDATE global_media_items SET
                            file_path=?, filename=?, ext=?, mime_type=?, source_type=?, origin_zone=?,
                            category_tags_json=?, extra_urls_json=?, size_bytes=?, width=?, height=?,
                            sha256=?, phash=?, variant_group=?, dup_sha_count=?, sim_group_count=?, sim_group_id=?,
                            is_broken=?, broken_reason=?, is_essential=?, ref_count=?,
                            file_mtime=?, file_mtime_ns=?, status='active', last_scanned_at=?
                        WHERE id=?
                        """,
                        (
                            it["file_path"], it["filename"], it["ext"], it["mime_type"], it["source_type"], it["origin_zone"],
                            it["category_tags_json"], it["extra_urls_json"], it["size_bytes"], it["width"], it["height"],
                            it["sha256"], it["phash"], it["variant_group"], it["dup_sha_count"], it["sim_group_count"], it["sim_group_id"],
                            it["is_broken"], it["broken_reason"], it["is_essential"], it["ref_count"],
                            it["file_mtime"], it["file_mtime_ns"], now, mid,
                        ),
                    )
                else:
                    muid = ("gm_" if it["source_type"] == "local" else "ext_") + hashlib.sha1(can.encode("utf-8")).hexdigest()[:14]
                    cur = conn.execute(
                        """
                        INSERT INTO global_media_items (
                            media_uid, canonical_url, file_path, filename, ext, mime_type, source_type, origin_zone,
                            category_tags_json, extra_urls_json, size_bytes, width, height,
                            sha256, phash, variant_group, dup_sha_count, sim_group_count, sim_group_id,
                            is_broken, broken_reason, is_essential, ref_count,
                            file_mtime, file_mtime_ns, status, last_scanned_at
                        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 'active', ?)
                        """,
                        (
                            muid, can, it["file_path"], it["filename"], it["ext"], it["mime_type"], it["source_type"], it["origin_zone"],
                            it["category_tags_json"], it["extra_urls_json"], it["size_bytes"], it["width"], it["height"],
                            it["sha256"], it["phash"], it["variant_group"], it["dup_sha_count"], it["sim_group_count"], it["sim_group_id"],
                            it["is_broken"], it["broken_reason"], it["is_essential"], it["ref_count"],
                            it["file_mtime"], it["file_mtime_ns"], now,
                        ),
                    )
                    mid = int(cur.lastrowid)
                url_to_id[can] = mid

            # Remove stale items no longer present on disk or in any source
            stale_ids = [mid for can, (mid, _) in existing_ids.items() if can not in live_urls]
            for i in range(0, len(stale_ids), 400):
                chunk = stale_ids[i:i + 400]
                qs = ",".join("?" for _ in chunk)
                conn.execute(f"DELETE FROM global_media_items WHERE id IN ({qs})", chunk)

            # Rebuild global_media_refs cleanly inside same transaction
            conn.execute("DELETE FROM global_media_refs")
            ref_rows_batch = [
                (
                    url_to_id[rf["canonical_url"]],
                    rf["raw_url"],
                    rf["canonical_url"],
                    rf["ref_kind"],
                    rf["source_layer"],
                    rf["entity_type"],
                    rf["entity_id"],
                    rf["field_name"],
                    rf["page_url"],
                    rf["page_label"],
                    rf["alt_preview"],
                    "active",
                    now,
                )
                for rf in refs
                if rf["canonical_url"] in url_to_id
            ]
            conn.executemany(
                """
                INSERT INTO global_media_refs (
                    media_id, raw_url, canonical_url, ref_kind, source_layer,
                    entity_type, entity_id, field_name, page_url, page_label, alt_preview, status, created_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                ref_rows_batch,
            )
            if user:
                log_audit(conn, user, "global_media_scan", "media", "global", f"Quét toàn bộ website: {len(items_list)} ảnh, {len(ref_rows_batch)} tham chiếu")

        summary = {
            "total_images": len(items_list),
            "used_images": sum(1 for it in items_list if it["ref_count"] > 0),
            "unused_images": sum(1 for it in items_list if it["ref_count"] == 0),
            "broken_images": sum(1 for it in items_list if it["is_broken"] == 1),
            "total_refs": len(refs),
            "elapsed_sec": round(time.time() - t0, 2),
        }
        _set_scan_state(
            running=False,
            phase="done",
            message=f"Hoàn tất quét {len(items_list):,} ảnh trong {summary['elapsed_sec']}s",
            done=len(local_files),
            total=len(local_files),
            percent=100,
            finished_at=utc_now_iso(),
            last_summary=summary,
        )
        return summary
    except Exception as exc:
        _set_scan_state(running=False, phase="error", error=str(exc), message=f"Lỗi quét: {exc}")
        raise


def get_global_media_stats() -> dict[str, Any]:
    with db_session() as conn:
        row = conn.execute(
            """
            SELECT
                COUNT(*) AS total,
                SUM(CASE WHEN ref_count > 0 THEN 1 ELSE 0 END) AS used_count,
                SUM(CASE WHEN ref_count = 0 THEN 1 ELSE 0 END) AS unused_count,
                SUM(CASE WHEN is_broken = 1 THEN 1 ELSE 0 END) AS broken_count,
                SUM(CASE WHEN source_type = 'external' THEN 1 ELSE 0 END) AS external_count,
                SUM(CASE WHEN source_type = 'local' THEN 1 ELSE 0 END) AS local_count,
                COALESCE(SUM(size_bytes), 0) AS total_bytes,
                SUM(CASE WHEN dup_sha_count > 1 THEN 1 ELSE 0 END) AS exact_dup_items,
                SUM(CASE WHEN sim_group_count > 1 THEN 1 ELSE 0 END) AS similar_items
            FROM global_media_items WHERE status = 'active'
            """
        ).fetchone()
        dup_groups = conn.execute(
            "SELECT COUNT(*) FROM (SELECT sha256 FROM global_media_items WHERE status='active' AND sha256 != '' AND dup_sha_count > 1 GROUP BY sha256)"
        ).fetchone()[0]
        sim_groups = conn.execute(
            "SELECT COUNT(*) FROM (SELECT sim_group_id FROM global_media_items WHERE status='active' AND sim_group_id != '' GROUP BY sim_group_id)"
        ).fetchone()[0]
        trash_count = conn.execute("SELECT COUNT(*) FROM global_media_trash WHERE status = 'trashed'").fetchone()[0]
        total_refs = conn.execute("SELECT COUNT(*) FROM global_media_refs WHERE status = 'active'").fetchone()[0]
        ret_days = _get_retention_days(conn)
        last_scan = conn.execute("SELECT MAX(last_scanned_at) FROM global_media_items").fetchone()[0] or ""

    return {
        "total": int(row["total"] or 0),
        "used_count": int(row["used_count"] or 0),
        "unused_count": int(row["unused_count"] or 0),
        "broken_count": int(row["broken_count"] or 0),
        "external_count": int(row["external_count"] or 0),
        "local_count": int(row["local_count"] or 0),
        "total_bytes": int(row["total_bytes"] or 0),
        "dup_groups": int(dup_groups or 0),
        "dup_items": int(row["exact_dup_items"] or 0),
        "sim_groups": int(sim_groups or 0),
        "similar_items": int(row["similar_items"] or 0),
        "trash_count": int(trash_count or 0),
        "total_refs": int(total_refs or 0),
        "retention_days": ret_days,
        "last_scanned_at": last_scan,
    }


def _url_matches(candidate: str, target_urls: set[str], css_file: Optional[pathlib.Path] = None) -> bool:
    if not candidate:
        return False
    s = candidate.strip()
    if s in target_urls:
        return True
    can = normalize_image_url(s, css_file=css_file)
    return can in target_urls


def _strip_urls_from_html(raw_html: str, target_urls: set[str]) -> tuple[str, int]:
    if not raw_html:
        return raw_html, 0
    soup = BeautifulSoup(f'<div id="__gm_root__">{raw_html}</div>', "lxml")
    root = soup.find("div", id="__gm_root__") or soup.body or soup
    changed = 0
    for img in list(root.find_all("img")):
        src = img.get("src") or ""
        dsrc = img.get("data-src") or ""
        if _url_matches(src, target_urls) or _url_matches(dsrc, target_urls):
            parent = img.parent
            img.decompose()
            changed += 1
            # Clean empty paragraph/figure wrapper while leaving any sibling text intact
            if parent and parent.name in ("p", "figure", "div", "span") and parent.get("id") != "__gm_root__":
                if not parent.get_text(strip=True) and not parent.find(["img", "iframe", "video", "table", "svg"]):
                    parent.decompose()
    for el in list(root.find_all(style=True)):
        st = el.get("style") or ""
        if "url(" not in st.lower():
            continue
        def _repl_style(m: re.Match) -> str:
            nonlocal changed
            u = m.group(1) if m.lastindex else ""
            if _url_matches(u, target_urls):
                changed += 1
                return ""
            return m.group(0)
        new_st = STYLE_URL_RE.sub(_repl_style, st).strip()
        if new_st != st:
            if new_st:
                el["style"] = new_st
            else:
                del el["style"]
    out = "".join(str(c) for c in root.contents).strip()
    return out, changed


def _replace_urls_in_html(raw_html: str, target_urls: set[str], new_url: str) -> tuple[str, int]:
    if not raw_html:
        return raw_html, 0
    soup = BeautifulSoup(f'<div id="__gm_root__">{raw_html}</div>', "lxml")
    root = soup.find("div", id="__gm_root__") or soup.body or soup
    changed = 0
    for img in root.find_all("img"):
        for attr in ("src", "data-src"):
            val = img.get(attr)
            if val and _url_matches(val, target_urls):
                img[attr] = new_url
                changed += 1
    for el in root.find_all(style=True):
        st = el.get("style") or ""
        if "url(" not in st.lower():
            continue
        def _repl_style(m: re.Match) -> str:
            nonlocal changed
            full = m.group(0)
            u = m.group(1)
            if _url_matches(u, target_urls):
                changed += 1
                return full.replace(u, new_url)
            return full
        new_st = CSS_URL_RE.sub(_repl_style, st)
        if new_st != st:
            el["style"] = new_st
    out = "".join(str(c) for c in root.contents).strip()
    return out, changed


def _mutate_json_urls(obj: Any, target_urls: set[str], new_url: Optional[str]) -> tuple[Any, int]:
    """Recursively replace (`new_url != None`) or remove (`new_url == None`) image URLs inside JSON objects."""
    changed = 0
    if isinstance(obj, dict):
        out = {}
        for k, v in obj.items():
            nv, c = _mutate_json_urls(v, target_urls, new_url)
            changed += c
            out[k] = nv
        # If this dict represents a promo/tile card whose image was wiped -> mark hidden if no fallback left
        if new_url is None and changed > 0:
            if "image" in out and out.get("image") == "" and ("title" in out or "href" in out):
                if "hidden" in out or "sub" in out:
                    out["image"] = "/assets/images/no-image.png"
        return out, changed
    if isinstance(obj, list):
        out_list = []
        for it in obj:
            if isinstance(it, str) and _url_matches(it, target_urls):
                changed += 1
                if new_url is not None:
                    out_list.append(new_url)
            else:
                nv, c = _mutate_json_urls(it, target_urls, new_url)
                changed += c
                out_list.append(nv)
        return out_list, changed
    if isinstance(obj, str):
        if "<img" in obj or "background-image" in obj:
            if new_url is None:
                return _strip_urls_from_html(obj, target_urls)
            return _replace_urls_in_html(obj, target_urls, new_url)
        if _url_matches(obj, target_urls):
            return (new_url if new_url is not None else ""), 1
    return obj, 0


def _read_current_entity_fingerprint(conn, ref: dict[str, Any]) -> str:
    """Compute fingerprint of the current target location (used to detect post-delete edits before Restore)."""
    layer = ref["source_layer"]
    etype = ref["entity_type"]
    eid = ref["entity_id"]
    field = ref["field_name"]

    if layer in ("css", "html", "json"):
        fp = ROOT_DIR / eid
        if not fp.exists():
            return "MISSING_FILE"
        return _hash_text(fp.read_text(encoding="utf-8", errors="ignore"))

    if etype == "product":
        r = conn.execute("SELECT featured_image, images_json, body_html FROM products WHERE id = ?", (int(eid),)).fetchone()
        if not r:
            return "DELETED_ENTITY"
        if field.startswith("shared_"):
            return _hash_text(r["featured_image"])
        if field.startswith("images_json"):
            return _hash_text(r["images_json"])
        if field == "body_html":
            return _hash_text(r["body_html"])
        return _hash_text(r["featured_image"])
    if etype == "product_variant":
        r = conn.execute("SELECT featured_image FROM product_variants WHERE id = ?", (int(eid),)).fetchone()
        return _hash_text(r["featured_image"]) if r else "DELETED_ENTITY"
    if etype == "collection":
        r = conn.execute("SELECT image_url, banner_url, description, og_image FROM collections WHERE id = ?", (int(eid),)).fetchone()
        return _hash_text(r[field] if field in r.keys() else "") if r else "DELETED_ENTITY"
    if etype == "banner":
        r = conn.execute("SELECT desktop_image, mobile_image, is_active FROM banners WHERE id = ?", (int(eid),)).fetchone()
        return _hash_text(f"{r['desktop_image']}|{r['mobile_image']}|{r['is_active']}") if r else "DELETED_ENTITY"
    if etype == "video":
        r = conn.execute("SELECT thumbnail_url FROM videos WHERE id = ?", (int(eid),)).fetchone()
        return _hash_text(r["thumbnail_url"]) if r else "DELETED_ENTITY"
    if etype == "showroom":
        r = conn.execute("SELECT image_url FROM showrooms WHERE id = ?", (int(eid),)).fetchone()
        return _hash_text(r["image_url"]) if r else "DELETED_ENTITY"
    if etype == "brand":
        r = conn.execute("SELECT logo_url, banner_url FROM brands WHERE id = ?", (int(eid),)).fetchone()
        return _hash_text(r[field] if field in r.keys() else "") if r else "DELETED_ENTITY"
    if etype == "article":
        r = conn.execute("SELECT featured_image, content_html FROM articles WHERE id = ?", (int(eid),)).fetchone()
        return _hash_text(r[field] if field in r.keys() else "") if r else "DELETED_ENTITY"
    if etype == "page":
        r = conn.execute("SELECT content_html FROM pages WHERE id = ?", (int(eid),)).fetchone()
        return _hash_text(r["content_html"]) if r else "DELETED_ENTITY"
    if etype == "section":
        col = field.split(":")[0] if ":" in field else "settings_json"
        r = conn.execute("SELECT settings_json, draft_settings_json FROM sections WHERE id = ?", (int(eid),)).fetchone()
        return _hash_text(r[col] if col in r.keys() else "") if r else "DELETED_ENTITY"
    if etype == "setting":
        r = conn.execute("SELECT value_json FROM site_settings WHERE key = ?", (eid,)).fetchone()
        return _hash_text(r["value_json"]) if r else "DELETED_ENTITY"
    if etype == "media":
        r = conn.execute("SELECT url FROM media WHERE id = ?", (int(eid),)).fetchone()
        return _hash_text(r["url"]) if r else "DELETED_ENTITY"
    return ""


def _write_file_atomic(target: pathlib.Path, content: str) -> None:
    tmp = target.with_name(target.name + ".gm_tmp")
    tmp.write_text(content, encoding="utf-8")
    os.replace(tmp, target)


def _apply_mutation_across_refs(
    conn,
    target_urls: set[str],
    refs_list: list[dict[str, Any]],
    new_url: Optional[str],
    banner_action: str = "hide",
    file_rollbacks: Optional[dict[pathlib.Path, bytes]] = None,
) -> tuple[int, list[dict[str, Any]]]:
    """
    Mutate DB entities and static CSS/HTML/JSON files for `refs_list`.
    `new_url is None` => Global Delete; `new_url is str` => Replace.
    Returns (changed_count, enriched_snapshot_refs).
    """
    now = utc_now_iso()
    touched_count = 0
    touched_entities: set[tuple[str, str, str]] = set()

    # Deduplicate work by (source_layer, entity_type, entity_id, field_name)
    for ref in refs_list:
        layer = ref["source_layer"]
        etype = ref["entity_type"]
        eid = ref["entity_id"]
        field = ref["field_name"]
        key = (layer, etype, eid, field)
        if key in touched_entities:
            continue
        touched_entities.add(key)

        if layer == "db":
            if etype == "product":
                pid = int(eid)
                r = conn.execute("SELECT id, featured_image, images_json, body_html FROM products WHERE id = ?", (pid,)).fetchone()
                if not r:
                    continue
                feat = r["featured_image"] or ""
                imgs = parse_json_col(r["images_json"], []) or []
                body = r["body_html"] or ""
                changed_here = False
                if field == "featured_image" or field.startswith("shared_") or field.startswith("images_json"):
                    do_imgs = field.startswith("images_json") or (new_url is None)
                    do_feat = (field == "featured_image") or field.startswith("shared_") or (new_url is None)
                    new_imgs = list(imgs)
                    if do_imgs:
                        if new_url is not None and field.startswith("images_json["):
                            try:
                                target_idx = int(field.split("[")[1].split("]")[0])
                            except Exception:
                                target_idx = -1
                            if 0 <= target_idx < len(new_imgs) and _url_matches(str(new_imgs[target_idx]), target_urls):
                                new_imgs[target_idx] = new_url
                                changed_here = True
                        else:
                            filtered_imgs = []
                            for u in imgs:
                                if isinstance(u, str) and _url_matches(u, target_urls):
                                    changed_here = True
                                    if new_url:
                                        filtered_imgs.append(new_url)
                                else:
                                    filtered_imgs.append(u)
                            new_imgs = filtered_imgs
                    new_feat = feat
                    if do_feat and _url_matches(feat, target_urls):
                        changed_here = True
                        if new_url:
                            new_feat = new_url
                        else:
                            # Promote next remaining gallery image so card has valid image, else empty (placeholder)
                            new_feat = next((x for x in new_imgs if isinstance(x, str) and x.strip()), "")
                    if changed_here:
                        imgs, feat = new_imgs, new_feat
                if field == "body_html" or _url_matches(body, target_urls):
                    nb, c = _replace_urls_in_html(body, target_urls, new_url) if new_url is not None else _strip_urls_from_html(body, target_urls)
                    if c > 0:
                        body = nb
                        changed_here = True
                if changed_here:
                    conn.execute(
                        "UPDATE products SET featured_image = ?, images_json = ?, body_html = ?, updated_at = ? WHERE id = ?",
                        (feat, json.dumps(imgs, ensure_ascii=False), body, now, pid),
                    )
                    touched_count += 1

            elif etype == "product_variant":
                vid = int(eid)
                r = conn.execute("SELECT featured_image FROM product_variants WHERE id = ?", (vid,)).fetchone()
                if r and _url_matches(r["featured_image"] or "", target_urls):
                    conn.execute("UPDATE product_variants SET featured_image = ? WHERE id = ?", (new_url or "", vid))
                    touched_count += 1

            elif etype == "collection":
                cid = int(eid)
                r = conn.execute("SELECT image_url, banner_url, description, og_image FROM collections WHERE id = ?", (cid,)).fetchone()
                if not r:
                    continue
                img_u, ban_u, desc, og_u = r["image_url"] or "", r["banner_url"] or "", r["description"] or "", r["og_image"] or ""
                ch = False
                if field == "image_url" and _url_matches(img_u, target_urls):
                    img_u = new_url or ""
                    ch = True
                elif field == "banner_url" and _url_matches(ban_u, target_urls):
                    ban_u = new_url or ""
                    ch = True
                elif field == "og_image" and _url_matches(og_u, target_urls):
                    og_u = new_url or ""
                    ch = True
                elif field == "description":
                    nd, c = _replace_urls_in_html(desc, target_urls, new_url) if new_url is not None else _strip_urls_from_html(desc, target_urls)
                    if c > 0:
                        desc, ch = nd, True
                if ch:
                    conn.execute(
                        "UPDATE collections SET image_url = ?, banner_url = ?, description = ?, og_image = ?, updated_at = ? WHERE id = ?",
                        (img_u, ban_u, desc, og_u, now, cid),
                    )
                    touched_count += 1

            elif etype == "banner":
                bid = int(eid)
                r = conn.execute("SELECT desktop_image, mobile_image, is_active FROM banners WHERE id = ?", (bid,)).fetchone()
                if not r:
                    continue
                dimg, mimg, act = r["desktop_image"] or "", r["mobile_image"] or "", int(r["is_active"])
                ch = False
                if _url_matches(dimg, target_urls):
                    dimg = new_url if new_url is not None else (mimg if mimg and not _url_matches(mimg, target_urls) else "")
                    if new_url is None and not dimg and banner_action == "hide":
                        act = 0
                    ch = True
                if _url_matches(mimg, target_urls):
                    mimg = new_url if new_url is not None else dimg
                    ch = True
                if ch:
                    conn.execute(
                        "UPDATE banners SET desktop_image = ?, mobile_image = ?, is_active = ?, updated_at = ? WHERE id = ?",
                        (dimg, mimg, act, now, bid),
                    )
                    touched_count += 1

            elif etype == "video":
                vid = int(eid)
                r = conn.execute("SELECT thumbnail_url FROM videos WHERE id = ?", (vid,)).fetchone()
                if r and _url_matches(r["thumbnail_url"] or "", target_urls):
                    conn.execute("UPDATE videos SET thumbnail_url = ? WHERE id = ?", (new_url or "", vid))
                    touched_count += 1

            elif etype == "showroom":
                sid = int(eid)
                r = conn.execute("SELECT image_url FROM showrooms WHERE id = ?", (sid,)).fetchone()
                if r and _url_matches(r["image_url"] or "", target_urls):
                    conn.execute("UPDATE showrooms SET image_url = ? WHERE id = ?", (new_url or "", sid))
                    touched_count += 1

            elif etype == "brand":
                bid = int(eid)
                r = conn.execute("SELECT logo_url, banner_url FROM brands WHERE id = ?", (bid,)).fetchone()
                if not r:
                    continue
                lu, bu = r["logo_url"] or "", r["banner_url"] or ""
                ch = False
                if field == "logo_url" and _url_matches(lu, target_urls):
                    lu, ch = (new_url or ""), True
                if field == "banner_url" and _url_matches(bu, target_urls):
                    bu, ch = (new_url or ""), True
                if ch:
                    conn.execute("UPDATE brands SET logo_url = ?, banner_url = ? WHERE id = ?", (lu, bu, bid))
                    touched_count += 1

            elif etype == "article":
                aid = int(eid)
                r = conn.execute("SELECT featured_image, content_html FROM articles WHERE id = ?", (aid,)).fetchone()
                if not r:
                    continue
                fi, ch_html = r["featured_image"] or "", r["content_html"] or ""
                ch = False
                if field == "featured_image" and _url_matches(fi, target_urls):
                    fi, ch = (new_url or ""), True
                if field == "content_html":
                    nh, c = _replace_urls_in_html(ch_html, target_urls, new_url) if new_url is not None else _strip_urls_from_html(ch_html, target_urls)
                    if c > 0:
                        ch_html, ch = nh, True
                if ch:
                    conn.execute("UPDATE articles SET featured_image = ?, content_html = ?, updated_at = ? WHERE id = ?", (fi, ch_html, now, aid))
                    touched_count += 1

            elif etype == "page":
                pid = int(eid)
                r = conn.execute("SELECT content_html FROM pages WHERE id = ?", (pid,)).fetchone()
                if r:
                    nh, c = _replace_urls_in_html(r["content_html"] or "", target_urls, new_url) if new_url is not None else _strip_urls_from_html(r["content_html"] or "", target_urls)
                    if c > 0:
                        conn.execute("UPDATE pages SET content_html = ?, updated_at = ? WHERE id = ?", (nh, now, pid))
                        touched_count += 1

            elif etype == "section":
                sid = int(eid)
                col = field.split(":")[0] if ":" in field else "settings_json"
                if col not in ("settings_json", "draft_settings_json"):
                    col = "settings_json"
                r = conn.execute(f"SELECT {col} FROM sections WHERE id = ?", (sid,)).fetchone()
                if r and r[col]:
                    cfg = parse_json_col(r[col], None)
                    if cfg is not None:
                        ncfg, c = _mutate_json_urls(cfg, target_urls, new_url)
                        if c > 0:
                            conn.execute(f"UPDATE sections SET {col} = ?, updated_at = ? WHERE id = ?", (json.dumps(ncfg, ensure_ascii=False), now, sid))
                            touched_count += 1

            elif etype == "setting":
                r = conn.execute("SELECT value_json FROM site_settings WHERE key = ?", (eid,)).fetchone()
                if r and r["value_json"]:
                    val = parse_json_col(r["value_json"], r["value_json"])
                    nval, c = _mutate_json_urls(val, target_urls, new_url)
                    if c > 0:
                        conn.execute("UPDATE site_settings SET value_json = ?, updated_at = ? WHERE key = ?", (json.dumps(nval, ensure_ascii=False), now, eid))
                        touched_count += 1

            elif etype == "media":
                mid = int(eid)
                r = conn.execute("SELECT url FROM media WHERE id = ?", (mid,)).fetchone()
                if r and _url_matches(r["url"] or "", target_urls):
                    if new_url is None:
                        conn.execute("DELETE FROM media WHERE id = ?", (mid,))
                    else:
                        conn.execute("UPDATE media SET url = ?, updated_at = ? WHERE id = ?", (new_url, now, mid))
                    touched_count += 1

        elif layer in ("css", "html", "json"):
            fp = ROOT_DIR / eid
            if not fp.exists() or not fp.is_file():
                continue
            ensure_within_dir(fp, ROOT_DIR)
            raw_bytes = fp.read_bytes()
            if file_rollbacks is not None and fp not in file_rollbacks:
                file_rollbacks[fp] = raw_bytes
            txt = raw_bytes.decode("utf-8", errors="ignore")
            new_txt = txt
            if layer == "css":
                if new_url is None:
                    def _strip_css(m: re.Match) -> str:
                        u = m.group(1) if m.lastindex else ""
                        if _url_matches(u, target_urls, css_file=fp):
                            return ""
                        return m.group(0)
                    new_txt = STYLE_URL_RE.sub(_strip_css, txt)
                    if new_txt == txt:
                        # Fallback if url() inside non-background declaration
                        new_txt = CSS_URL_RE.sub(lambda m: "none" if _url_matches(m.group(1), target_urls, css_file=fp) else m.group(0), txt)
                else:
                    new_txt = CSS_URL_RE.sub(lambda m: m.group(0).replace(m.group(1), new_url) if _url_matches(m.group(1), target_urls, css_file=fp) else m.group(0), txt)
            elif layer == "html":
                new_txt, _ = _replace_urls_in_html(txt, target_urls, new_url) if new_url is not None else _strip_urls_from_html(txt, target_urls)
                if new_txt == txt:
                    for tu in target_urls:
                        if tu in new_txt:
                            new_txt = new_txt.replace(tu, new_url or "")
            elif layer == "json":
                # Careful JSON-safe literal replacement inside strings
                for tu in sorted(target_urls, key=len, reverse=True):
                    esc_tu = tu.replace("/", r"\/")
                    if tu in new_txt:
                        new_txt = new_txt.replace(tu, new_url or "")
                    if esc_tu in new_txt:
                        new_txt = new_txt.replace(esc_tu, (new_url or "").replace("/", r"\/"))
            if new_txt != txt:
                _write_file_atomic(fp, new_txt)
                touched_count += 1

    # Snapshot post-mutation field fingerprints & pre-delete CSS/HTML/JSON restore context
    enriched: list[dict[str, Any]] = []
    for ref in refs_list:
        snap = dict(ref)
        snap["post_delete_hash"] = _read_current_entity_fingerprint(conn, ref)
        if file_rollbacks is not None and ref["source_layer"] in ("css", "html", "json"):
            fp_obj = ROOT_DIR / ref["entity_id"]
            if fp_obj in file_rollbacks:
                snap["pre_delete_file_b64_gz"] = None  # Store compact line/text diff for CSS/HTML (< 64KB) directly
                raw_s = file_rollbacks[fp_obj].decode("utf-8", errors="ignore")
                if len(raw_s) <= 250000:
                    snap["pre_delete_text"] = raw_s
        enriched.append(snap)
    return touched_count, enriched


def delete_global_media(
    media_ids: list[int],
    user: dict[str, Any],
    *,
    replace_with_url: str = "",
    banner_action: str = "hide",
    client_ip: str = "",
) -> dict[str, Any]:
    """Move selected media items cleanly to 30-day Trash Vault & purge all references atomically."""
    if not media_ids:
        raise ValueError("Chưa chọn hình ảnh nào để xóa.")
    rep_url = normalize_image_url(replace_with_url.strip()) if replace_with_url.strip() else ""

    now = utc_now_iso()
    moved_files: list[tuple[pathlib.Path, pathlib.Path]] = []
    file_rollbacks: dict[pathlib.Path, bytes] = {}
    trashed_records: list[dict[str, Any]] = []
    total_refs_removed = 0

    try:
        with db_session() as conn:
            ret_days = _get_retention_days(conn)
            exp_dt = (datetime.datetime.now(datetime.timezone.utc) + datetime.timedelta(days=ret_days)).replace(microsecond=0).isoformat()
            essentials = _build_essential_set(conn)

            qs = ",".join("?" for _ in media_ids)
            items = rows_to_list(conn.execute(f"SELECT * FROM global_media_items WHERE id IN ({qs}) AND status = 'active'", media_ids).fetchall())
            if not items:
                raise ValueError("Không tìm thấy hình ảnh hợp lệ để xóa.")

            for it in items:
                if (it["is_essential"] or it["canonical_url"] in essentials) and not rep_url:
                    raise PermissionError(
                        f"Hình ảnh '{it['filename']}' là tài nguyên thiết yếu (Logo / Favicon / Ảnh mặc định). Vui lòng chọn ảnh thay thế trước khi xóa."
                    )

            for it in items:
                mid = int(it["id"])
                refs = rows_to_list(conn.execute("SELECT * FROM global_media_refs WHERE media_id = ? AND status = 'active'", (mid,)).fetchall())
                target_urls = {it["canonical_url"]}
                for eu in parse_json_col(it.get("extra_urls_json"), []):
                    if isinstance(eu, str) and eu:
                        target_urls.add(eu)
                for rf in refs:
                    target_urls.add(rf["raw_url"])
                    target_urls.add(rf["canonical_url"])

                # Snapshot specific product state needed cleanly if restoring deleted galleries/banners
                enriched_extra: list[dict[str, Any]] = []
                for rf in refs:
                    r_copy = dict(rf)
                    if rf["entity_type"] == "banner" and rf["source_layer"] == "db":
                        br = conn.execute("SELECT desktop_image, mobile_image, is_active FROM banners WHERE id = ?", (int(rf["entity_id"]),)).fetchone()
                        if br:
                            r_copy["prev_banner_active"] = int(br["is_active"])
                    elif rf["entity_type"] == "product" and rf["source_layer"] == "db" and rf["field_name"] in ("featured_image", "body_html"):
                        pr = conn.execute("SELECT featured_image, images_json FROM products WHERE id = ?", (int(rf["entity_id"]),)).fetchone()
                        if pr:
                            r_copy["prev_featured"] = pr["featured_image"]
                    enriched_extra.append(r_copy)

                # Mutate DB + Static files
                new_val = rep_url if rep_url else None
                cnt, snapshot_refs = _apply_mutation_across_refs(
                    conn, target_urls, enriched_extra, new_val, banner_action=banner_action, file_rollbacks=file_rollbacks
                )
                total_refs_removed += len(refs)

                # Safely move physical file to storage/media_trash (if local & no other active item shares path)
                trash_rel = ""
                orig_fp = it.get("file_path") or ""
                if it["source_type"] == "local" and orig_fp:
                    other_sharing = conn.execute(
                        "SELECT COUNT(*) FROM global_media_items WHERE file_path = ? AND id != ? AND status = 'active'",
                        (orig_fp, mid),
                    ).fetchone()[0]
                    abs_orig = ensure_within_dir(
                        (STORAGE_DIR / orig_fp[len("media/"):]) if (IS_VERCEL and orig_fp.startswith("media/uploads/")) else (ROOT_DIR / orig_fp),
                        STORAGE_DIR if IS_VERCEL else ROOT_DIR,
                    )
                    if not IS_VERCEL and other_sharing == 0 and abs_orig.exists() and abs_orig.is_file():
                        MEDIA_TRASH_DIR.mkdir(parents=True, exist_ok=True)
                        trash_name = f"{it['media_uid']}_{uuid.uuid4().hex[:6]}_{pathlib.Path(orig_fp).name}"
                        abs_trash = ensure_within_dir(MEDIA_TRASH_DIR / trash_name, MEDIA_TRASH_DIR)
                        shutil.move(str(abs_orig), str(abs_trash))
                        moved_files.append((abs_orig, abs_trash))
                        trash_rel = abs_trash.relative_to(ROOT_DIR).as_posix()

                cur = conn.execute(
                    """
                    INSERT INTO global_media_trash (
                        media_id, media_uid, filename, original_url, original_file_path, trash_backup_path,
                        source_type, size_bytes, width, height, sha256, phash,
                        item_snapshot_json, refs_snapshot_json, deleted_by_id, deleted_by_name,
                        deleted_at, expires_at, status
                    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 'trashed')
                    """,
                    (
                        mid, it["media_uid"], it["filename"], it["canonical_url"], orig_fp, trash_rel,
                        it["source_type"], int(it["size_bytes"] or 0), it["width"], it["height"],
                        it["sha256"] or "", it["phash"] or "",
                        json.dumps(it, ensure_ascii=False), json.dumps(snapshot_refs, ensure_ascii=False),
                        user["id"], user.get("username") or "",
                        now, exp_dt,
                    ),
                )
                tid = int(cur.lastrowid)
                trashed_records.append({"trash_id": tid, "media_id": mid, "filename": it["filename"], "refs_removed": len(refs), "entities_updated": cnt})

                # Re-sync target replacement item ref_count if replacing, then remove old item & refs
                if rep_url:
                    conn.execute(
                        "UPDATE global_media_items SET ref_count = ref_count + ? WHERE canonical_url = ? AND status = 'active'",
                        (len(refs), rep_url),
                    )
                conn.execute("DELETE FROM global_media_items WHERE id = ?", (mid,))
                log_audit(
                    conn, user, "global_media_trash", "global_media", mid,
                    f"Chuyển '{it['filename']}' vào thùng rác (gỡ {len(refs)} vị trí, giữ {ret_days} ngày)",
                    ip=client_ip,
                )

            # Prune orphaned thumbnails in storage/media_thumbs lazily for removed items
            for it in items:
                th = MEDIA_THUMBS_DIR / f"{it['media_uid']}.jpg"
                if th.exists():
                    th.unlink(missing_ok=True)
    except Exception:
        # Roll back static file edits & file moves cleanly
        for fp, raw_b in file_rollbacks.items():
            try:
                tmp = fp.with_name(fp.name + ".gm_rb")
                tmp.write_bytes(raw_b)
                os.replace(tmp, fp)
            except Exception:
                pass
        for abs_orig, abs_trash in moved_files:
            try:
                if abs_trash.exists() and not abs_orig.exists():
                    abs_orig.parent.mkdir(parents=True, exist_ok=True)
                    shutil.move(str(abs_trash), str(abs_orig))
            except Exception:
                pass
        raise

    cms_store.reload()
    return {
        "ok": True,
        "trashed_count": len(trashed_records),
        "total_refs_removed": total_refs_removed,
        "items": trashed_records,
    }


def replace_global_media(
    media_id: int,
    new_url_raw: str,
    user: dict[str, Any],
    *,
    scope: str = "all",
    ref_ids: Optional[list[int]] = None,
    client_ip: str = "",
) -> dict[str, Any]:
    """Replace an image across ALL locations or ONLY selected reference IDs inside an atomic transaction."""
    new_url = normalize_image_url(new_url_raw.strip())
    if not new_url:
        raise ValueError("URL ảnh thay thế không hợp lệ.")

    file_rollbacks: dict[pathlib.Path, bytes] = {}
    try:
        with db_session() as conn:
            it = row_to_dict(conn.execute("SELECT * FROM global_media_items WHERE id = ? AND status = 'active'", (media_id,)).fetchone())
            if not it:
                raise ValueError("Không tìm thấy hình ảnh nguồn.")
            if new_url == it["canonical_url"]:
                raise ValueError("Ảnh thay thế trùng với ảnh hiện tại.")

            if scope == "selected" and ref_ids:
                qs = ",".join("?" for _ in ref_ids)
                refs = rows_to_list(
                    conn.execute(f"SELECT * FROM global_media_refs WHERE media_id = ? AND id IN ({qs}) AND status = 'active'", [media_id, *ref_ids]).fetchall()
                )
            else:
                refs = rows_to_list(conn.execute("SELECT * FROM global_media_refs WHERE media_id = ? AND status = 'active'", (media_id,)).fetchall())

            if not refs:
                return {"ok": True, "replaced_refs": 0, "entities_updated": 0, "new_url": new_url}

            target_urls = {it["canonical_url"]}
            for rf in refs:
                target_urls.add(rf["raw_url"])
                target_urls.add(rf["canonical_url"])

            cnt, _ = _apply_mutation_across_refs(conn, target_urls, refs, new_url, file_rollbacks=file_rollbacks)

            # Rebind updated ref rows to destination Global Media record (or insert external/new record if needed)
            dest = row_to_dict(conn.execute("SELECT id FROM global_media_items WHERE canonical_url = ? AND status = 'active'", (new_url,)).fetchone())
            if dest:
                dest_id = int(dest["id"])
                r_ids = [int(r["id"]) for r in refs]
                r_qs = ",".join("?" for _ in r_ids)
                conn.execute(
                    f"UPDATE global_media_refs SET media_id = ?, raw_url = ?, canonical_url = ? WHERE id IN ({r_qs})",
                    [dest_id, new_url, new_url, *r_ids],
                )
                conn.execute("UPDATE global_media_items SET ref_count = (SELECT COUNT(*) FROM global_media_refs WHERE media_id = ? AND status = 'active') WHERE id = ?", (dest_id, dest_id))
            else:
                r_ids = [int(r["id"]) for r in refs]
                r_qs = ",".join("?" for _ in r_ids)
                conn.execute(f"DELETE FROM global_media_refs WHERE id IN ({r_qs})", r_ids)

            conn.execute("UPDATE global_media_items SET ref_count = (SELECT COUNT(*) FROM global_media_refs WHERE media_id = ? AND status = 'active') WHERE id = ?", (media_id, media_id))
            log_audit(
                conn, user, "global_media_replace", "global_media", media_id,
                f"Thay thế '{it['filename']}' -> '{new_url}' tại {len(refs)} vị trí ({scope})",
                ip=client_ip,
            )
    except Exception:
        for fp, raw_b in file_rollbacks.items():
            try:
                tmp = fp.with_name(fp.name + ".gm_rb")
                tmp.write_bytes(raw_b)
                os.replace(tmp, fp)
            except Exception:
                pass
        raise

    cms_store.reload()
    return {"ok": True, "replaced_refs": len(refs), "entities_updated": cnt, "new_url": new_url}


def _restore_single_ref(conn, ref: dict[str, Any], orig_url: str, file_rollbacks: dict[pathlib.Path, bytes]) -> bool:
    """Restore an individual reference snapshot back into DB or file."""
    layer = ref["source_layer"]
    etype = ref["entity_type"]
    eid = ref["entity_id"]
    field = ref["field_name"]
    raw_u = ref.get("raw_url") or orig_url
    now = utc_now_iso()

    if layer == "db":
        if etype == "product":
            pid = int(eid)
            r = conn.execute("SELECT featured_image, images_json, body_html FROM products WHERE id = ?", (pid,)).fetchone()
            if not r:
                return False
            feat = r["featured_image"] or ""
            imgs = parse_json_col(r["images_json"], []) or []
            body = r["body_html"] or ""
            if field == "featured_image" or field.startswith("shared_"):
                if not feat or feat == "/assets/images/no-image.png" or ref.get("prev_featured") == raw_u:
                    feat = raw_u
                if raw_u not in imgs:
                    imgs.insert(0, raw_u)
            elif field.startswith("images_json"):
                try:
                    idx = int(field.split("[")[1].split("]")[0])
                except Exception:
                    idx = len(imgs)
                if raw_u not in imgs:
                    imgs.insert(min(idx, len(imgs)), raw_u)
                if not feat:
                    feat = raw_u
            elif field == "body_html":
                if raw_u not in body:
                    body = f'<p><img src="{raw_u}" alt="" /></p>\n' + body
            conn.execute(
                "UPDATE products SET featured_image = ?, images_json = ?, body_html = ?, updated_at = ? WHERE id = ?",
                (feat, json.dumps(imgs, ensure_ascii=False), body, now, pid),
            )
            return True

        if etype == "product_variant":
            conn.execute("UPDATE product_variants SET featured_image = ? WHERE id = ?", (raw_u, int(eid)))
            return True
        if etype == "collection":
            if field in ("image_url", "banner_url"):
                conn.execute(f"UPDATE collections SET {field} = ?, updated_at = ? WHERE id = ?", (raw_u, now, int(eid)))
            return True
        if etype == "banner":
            if field in ("desktop_image", "mobile_image"):
                act = int(ref.get("prev_banner_active", 1))
                conn.execute(f"UPDATE banners SET {field} = ?, is_active = ?, updated_at = ? WHERE id = ?", (raw_u, act, now, int(eid)))
            return True
        if etype == "video":
            conn.execute("UPDATE videos SET thumbnail_url = ? WHERE id = ?", (raw_u, int(eid)))
            return True
        if etype == "showroom":
            conn.execute("UPDATE showrooms SET image_url = ? WHERE id = ?", (raw_u, int(eid)))
            return True
        if etype == "brand" and field in ("logo_url", "banner_url"):
            conn.execute(f"UPDATE brands SET {field} = ? WHERE id = ?", (raw_u, int(eid)))
            return True
        if etype == "article":
            aid = int(eid)
            r = conn.execute("SELECT featured_image, content_html FROM articles WHERE id = ?", (aid,)).fetchone()
            if not r:
                return False
            if field == "featured_image":
                conn.execute("UPDATE articles SET featured_image = ?, updated_at = ? WHERE id = ?", (raw_u, now, aid))
            elif field == "content_html" and raw_u not in (r["content_html"] or ""):
                nc = f'<p><img src="{raw_u}" alt="" /></p>\n' + (r["content_html"] or "")
                conn.execute("UPDATE articles SET content_html = ?, updated_at = ? WHERE id = ?", (nc, now, aid))
            return True
        if etype == "page":
            pid = int(eid)
            r = conn.execute("SELECT content_html FROM pages WHERE id = ?", (pid,)).fetchone()
            if r and raw_u not in (r["content_html"] or ""):
                nc = f'<p><img src="{raw_u}" alt="" /></p>\n' + (r["content_html"] or "")
                conn.execute("UPDATE pages SET content_html = ?, updated_at = ? WHERE id = ?", (nc, now, pid))
            return True
        if etype == "section":
            sid = int(eid)
            col = field.split(":")[0] if ":" in field else "settings_json"
            if col not in ("settings_json", "draft_settings_json"):
                col = "settings_json"
            jpath = field.split(":", 1)[1] if ":" in field else ""
            r = conn.execute(f"SELECT {col} FROM sections WHERE id = ?", (sid,)).fetchone()
            if r and r[col] and jpath:
                cfg = parse_json_col(r[col], None)
                if isinstance(cfg, dict):
                    # Restore leaf path like "tiles[0].image"
                    cur = cfg
                    parts = re.findall(r"[^.\[\]]+|\[\d+\]", jpath)
                    for i, pt in enumerate(parts):
                        is_last = i == len(parts) - 1
                        if pt.startswith("["):
                            idx = int(pt[1:-1])
                            if isinstance(cur, list) and 0 <= idx < len(cur):
                                if is_last:
                                    cur[idx] = raw_u
                                else:
                                    cur = cur[idx]
                        else:
                            if isinstance(cur, dict):
                                if is_last:
                                    cur[pt] = raw_u
                                else:
                                    cur = cur.get(pt)
                    conn.execute(f"UPDATE sections SET {col} = ?, updated_at = ? WHERE id = ?", (json.dumps(cfg, ensure_ascii=False), now, sid))
            return True
        if etype == "setting":
            r = conn.execute("SELECT value_json FROM site_settings WHERE key = ?", (eid,)).fetchone()
            if r:
                conn.execute("UPDATE site_settings SET value_json = ?, updated_at = ? WHERE key = ?", (json.dumps(raw_u, ensure_ascii=False), now, eid))
            return True
        if etype == "media":
            conn.execute(
                """
                INSERT OR IGNORE INTO media (filename, original_filename, folder, url, media_type, created_at, updated_at)
                VALUES (?, ?, 'uploads', ?, 'image', ?, ?)
                """,
                (posixpath.basename(orig_url), posixpath.basename(orig_url), orig_url, now, now),
            )
            return True

    elif layer in ("css", "html", "json"):
        fp = ROOT_DIR / eid
        pre_txt = ref.get("pre_delete_text")
        if fp.exists() and isinstance(pre_txt, str):
            raw_b = fp.read_bytes()
            file_rollbacks.setdefault(fp, raw_b)
            _write_file_atomic(fp, pre_txt)
            return True
        return False
    return False


def register_or_refresh_media_url(raw_url: str) -> None:
    """Incrementally register/refresh a single local/external image into global_media_items."""
    can = normalize_image_url(raw_url)
    if not can:
        return
    now = utc_now_iso()
    if can.startswith("/"):
        rel = canonical_to_rel_path(can)
        if IS_VERCEL and rel.startswith(("media/uploads/", "media/originals/")):
            abs_p = ensure_within_dir(STORAGE_DIR / rel[len("media/"):], STORAGE_DIR)
        else:
            abs_p = ensure_within_dir(ROOT_DIR / rel, ROOT_DIR)
        if not abs_p.exists() or not abs_p.is_file():
            return
        meta = inspect_local_image_file(abs_p, rel)
        fn = abs_p.name
        ext = abs_p.suffix.lower().lstrip(".")
        muid = "gm_" + hashlib.sha1(can.encode("utf-8")).hexdigest()[:14]
        vg = compute_variant_group(fn)
        with db_session() as conn:
            row = conn.execute("SELECT id FROM global_media_items WHERE canonical_url = ?", (can,)).fetchone()
            if row:
                conn.execute(
                    """
                    UPDATE global_media_items SET
                        file_path=?, filename=?, ext=?, mime_type=?, size_bytes=?, width=?, height=?,
                        sha256=?, phash=?, variant_group=?, is_broken=?, broken_reason=?,
                        file_mtime=?, file_mtime_ns=?, status='active', last_scanned_at=?
                    WHERE id=?
                    """,
                    (
                        rel, fn, ext, meta["mime_type"], meta["size_bytes"], meta["width"], meta["height"],
                        meta["sha256"], meta["phash"], vg, meta["is_broken"], meta["broken_reason"],
                        meta["file_mtime"], meta["file_mtime_ns"], now, int(row["id"]),
                    ),
                )
            else:
                conn.execute(
                    """
                    INSERT INTO global_media_items (
                        media_uid, canonical_url, file_path, filename, ext, mime_type, source_type, origin_zone,
                        size_bytes, width, height, sha256, phash, variant_group, is_broken, broken_reason,
                        file_mtime, file_mtime_ns, status, last_scanned_at
                    ) VALUES (?, ?, ?, ?, ?, ?, 'local', ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 'active', ?)
                    """,
                    (
                        muid, can, rel, fn, ext, meta["mime_type"], _origin_zone_for_url(can, rel),
                        meta["size_bytes"], meta["width"], meta["height"], meta["sha256"], meta["phash"], vg,
                        meta["is_broken"], meta["broken_reason"], meta["file_mtime"], meta["file_mtime_ns"], now,
                    ),
                )


def restore_trashed_media(
    trash_id: int,
    user: dict[str, Any],
    *,
    conflict_mode: str = "abort",
    client_ip: str = "",
) -> dict[str, Any]:
    """
    Restore a trashed image & its references.
    Detects if any previously modified target location was edited after deletion.
    """
    file_rollbacks: dict[pathlib.Path, bytes] = {}
    restored_move: Optional[tuple[pathlib.Path, pathlib.Path]] = None
    now = utc_now_iso()

    try:
        with db_session() as conn:
            tr = row_to_dict(conn.execute("SELECT * FROM global_media_trash WHERE id = ? AND status = 'trashed'", (trash_id,)).fetchone())
            if not tr:
                raise ValueError("Không tìm thấy mục trong thùng rác.")

            item_snap = parse_json_col(tr["item_snapshot_json"], {})
            refs_snap = parse_json_col(tr["refs_snapshot_json"], [])

            conflicts: list[dict[str, Any]] = []
            safe_refs: list[dict[str, Any]] = []
            for rf in refs_snap:
                cur_fp = _read_current_entity_fingerprint(conn, rf)
                saved_post = rf.get("post_delete_hash") or ""
                if saved_post and cur_fp != saved_post:
                    conflicts.append({
                        "entity_type": rf["entity_type"],
                        "entity_id": rf["entity_id"],
                        "field_name": rf["field_name"],
                        "page_label": rf["page_label"],
                        "page_url": rf["page_url"],
                    })
                else:
                    safe_refs.append(rf)

            if conflicts and conflict_mode == "abort":
                return {
                    "ok": False,
                    "has_conflicts": True,
                    "conflicts": conflicts,
                    "safe_count": len(safe_refs),
                    "detail": f"Phát hiện {len(conflicts)} vị trí đã bị chỉnh sửa sau khi xóa.",
                }

            # Restore physical file from storage/media_trash
            orig_fp = tr["original_file_path"]
            trash_fp = tr["trash_backup_path"]
            if tr["source_type"] == "local" and orig_fp and trash_fp:
                abs_trash = ensure_within_dir(ROOT_DIR / trash_fp, MEDIA_TRASH_DIR)
                abs_orig = ensure_within_dir(ROOT_DIR / orig_fp, ROOT_DIR)
                if abs_trash.exists():
                    abs_orig.parent.mkdir(parents=True, exist_ok=True)
                    if not abs_orig.exists():
                        shutil.move(str(abs_trash), str(abs_orig))
                        restored_move = (abs_trash, abs_orig)

            targets_to_restore = refs_snap if conflict_mode == "overwrite" else safe_refs
            restored_refs_cnt = 0
            for rf in targets_to_restore:
                if _restore_single_ref(conn, rf, tr["original_url"], file_rollbacks):
                    restored_refs_cnt += 1

            # Recreate global_media_items row cleanly
            conn.execute(
                """
                INSERT OR REPLACE INTO global_media_items (
                    media_uid, canonical_url, file_path, filename, ext, mime_type, source_type, origin_zone,
                    category_tags_json, extra_urls_json, size_bytes, width, height,
                    sha256, phash, variant_group, dup_sha_count, sim_group_count, sim_group_id,
                    is_broken, broken_reason, is_essential, ref_count, file_mtime, file_mtime_ns,
                    status, last_scanned_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 1, 1, '', 0, '', ?, ?, ?, ?, 'active', ?)
                """,
                (
                    tr["media_uid"], tr["original_url"], orig_fp, tr["filename"],
                    item_snap.get("ext", ""), item_snap.get("mime_type", ""), tr["source_type"],
                    item_snap.get("origin_zone", "media"), item_snap.get("category_tags_json", "[]"),
                    item_snap.get("extra_urls_json", "[]"), tr["size_bytes"], tr["width"], tr["height"],
                    tr["sha256"], tr["phash"], item_snap.get("variant_group", ""),
                    int(item_snap.get("is_essential", 0)), restored_refs_cnt,
                    item_snap.get("file_mtime", now), int(item_snap.get("file_mtime_ns", 0)), now,
                ),
            )
            new_mid = int(conn.execute("SELECT id FROM global_media_items WHERE canonical_url = ?", (tr["original_url"],)).fetchone()["id"])
            for rf in targets_to_restore:
                conn.execute(
                    """
                    INSERT INTO global_media_refs (
                        media_id, raw_url, canonical_url, ref_kind, source_layer,
                        entity_type, entity_id, field_name, page_url, page_label, alt_preview, status, created_at
                    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 'active', ?)
                    """,
                    (
                        new_mid, rf["raw_url"], rf["canonical_url"], rf["ref_kind"], rf["source_layer"],
                        rf["entity_type"], rf["entity_id"], rf["field_name"], rf["page_url"], rf["page_label"],
                        rf.get("alt_preview", ""), now,
                    ),
                )

            conn.execute("UPDATE global_media_trash SET status = 'restored', restored_at = ? WHERE id = ?", (now, trash_id))
            log_audit(
                conn, user, "global_media_restore", "global_media_trash", trash_id,
                f"Khôi phục '{tr['filename']}' ({restored_refs_cnt} vị trí, bỏ qua {len(conflicts) if conflict_mode == 'skip_conflicts' else 0} xung đột)",
                ip=client_ip,
            )
    except Exception:
        for fp, raw_b in file_rollbacks.items():
            try:
                tmp = fp.with_name(fp.name + ".gm_rb")
                tmp.write_bytes(raw_b)
                os.replace(tmp, fp)
            except Exception:
                pass
        if restored_move:
            abs_trash, abs_orig = restored_move
            try:
                if abs_orig.exists() and not abs_trash.exists():
                    shutil.move(str(abs_orig), str(abs_trash))
            except Exception:
                pass
        raise

    cms_store.reload()
    return {
        "ok": True,
        "has_conflicts": False,
        "restored_refs": restored_refs_cnt,
        "skipped_conflicts": len(conflicts) if conflict_mode == "skip_conflicts" else 0,
    }


def purge_trashed_media(trash_ids: list[int], user: dict[str, Any], *, client_ip: str = "") -> dict[str, Any]:
    """Permanently delete physical trash backup & mark purged (with explicit user confirmation & reference safety)."""
    now = utc_now_iso()
    purged = 0
    with db_session() as conn:
        for tid in trash_ids:
            tr = row_to_dict(conn.execute("SELECT * FROM global_media_trash WHERE id = ? AND status = 'trashed'", (tid,)).fetchone())
            if not tr:
                continue
            if tr["trash_backup_path"]:
                abs_b = ensure_within_dir(ROOT_DIR / tr["trash_backup_path"], MEDIA_TRASH_DIR)
                if abs_b.exists() and abs_b.is_file():
                    abs_b.unlink()
            conn.execute("UPDATE global_media_trash SET status = 'purged', purged_at = ? WHERE id = ?", (now, tid))
            log_audit(conn, user, "global_media_purge", "global_media_trash", tid, f"Xóa vĩnh viễn '{tr['filename']}'", ip=client_ip)
            purged += 1
    return {"ok": True, "purged_count": purged}


def purge_expired_trash() -> int:
    """Cleanup trashed items past configured retention days."""
    now = utc_now_iso()
    purged = 0
    with db_session() as conn:
        for tr in rows_to_list(conn.execute("SELECT * FROM global_media_trash WHERE status = 'trashed' AND expires_at <= ?", (now,)).fetchall()):
            if tr["trash_backup_path"]:
                abs_b = ensure_within_dir(ROOT_DIR / tr["trash_backup_path"], MEDIA_TRASH_DIR)
                if abs_b.exists() and abs_b.is_file():
                    abs_b.unlink()
            conn.execute("UPDATE global_media_trash SET status = 'purged', purged_at = ? WHERE id = ?", (now, tr["id"]))
            purged += 1
    return purged


def merge_duplicates(keep_media_id: int, remove_media_ids: list[int], user: dict[str, Any], *, client_ip: str = "") -> dict[str, Any]:
    """Safely replace all references of duplicate copies with primary item's URL, then move duplicates to Trash."""
    clean_rm = [int(x) for x in remove_media_ids if int(x) != keep_media_id]
    if not clean_rm:
        raise ValueError("Chưa chọn bản sao cần gộp.")
    with db_session() as conn:
        keep = row_to_dict(conn.execute("SELECT * FROM global_media_items WHERE id = ? AND status = 'active'", (keep_media_id,)).fetchone())
        if not keep:
            raise ValueError("Không tìm thấy ảnh gốc giữ lại.")
        keep_url = keep["canonical_url"]
    res = delete_global_media(clean_rm, user, replace_with_url=keep_url, client_ip=client_ip)
    return {"ok": True, "keep_url": keep_url, **res}


def get_or_build_thumbnail(media_id: int, size: int = 260) -> tuple[pathlib.Path, str]:
    """Generate and cache optimized JPEG thumbnail in private `storage/media_thumbs/`."""
    with db_session() as conn:
        it = row_to_dict(conn.execute("SELECT media_uid, canonical_url, file_path, ext, source_type, is_broken FROM global_media_items WHERE id = ?", (media_id,)).fetchone())
    if not it:
        raise FileNotFoundError("Media ID không tồn tại")
    if it["source_type"] != "local" or not it["file_path"]:
        raise FileNotFoundError("Không có tệp local")
    orig = ensure_within_dir(ROOT_DIR / it["file_path"], ROOT_DIR)
    if not orig.exists() or not orig.is_file():
        raise FileNotFoundError("Tệp không tồn tại")

    ext = (it.get("ext") or orig.suffix.lstrip(".")).lower()
    if ext in ("svg", "ico", "gif"):
        mime = "image/svg+xml" if ext == "svg" else ("image/x-icon" if ext == "ico" else "image/gif")
        return orig, mime

    size_clamped = max(96, min(520, size))
    MEDIA_THUMBS_DIR.mkdir(parents=True, exist_ok=True)
    thumb_path = ensure_within_dir(MEDIA_THUMBS_DIR / f"{it['media_uid']}_{size_clamped}.jpg", MEDIA_THUMBS_DIR)

    try:
        if thumb_path.exists() and thumb_path.stat().st_mtime >= orig.stat().st_mtime:
            return thumb_path, "image/jpeg"
        with Image.open(orig) as im:
            if max(im.size) <= size_clamped and ext in ("jpg", "jpeg"):
                return orig, "image/jpeg"
            rgb = Image.new("RGB", im.size, (245, 245, 245))
            if im.mode in ("RGBA", "LA") or ("transparency" in im.info):
                rgba = im.convert("RGBA")
                rgb.paste(rgba, mask=rgba.split()[3])
            else:
                rgb = im.convert("RGB")
            rgb.thumbnail((size_clamped, size_clamped), Image.Resampling.LANCZOS)
            tmp = thumb_path.with_name(thumb_path.name + ".tmp")
            rgb.save(tmp, format="JPEG", quality=82, optimize=True)
            os.replace(tmp, thumb_path)
        return thumb_path, "image/jpeg"
    except Exception:
        return orig, f"image/{ext or 'jpeg'}"
