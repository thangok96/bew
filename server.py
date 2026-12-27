"""
Piano Miền Bắc — Full E-Commerce Storefront & Integrated CMS Server (FastAPI + SQLite).

Storefront: http://localhost:3000/
Admin CMS:  http://localhost:3000/admin

Single Source of Truth: SQLite (`storage/pmb_cms.db`), never exposed publicly.
"""

from __future__ import annotations

import html
import json
import math
import os
import pathlib
import re
import urllib.parse
import uuid
from typing import Optional

import uvicorn
from fastapi import FastAPI, Form, HTTPException, Query, Request
from fastapi.responses import FileResponse, HTMLResponse, JSONResponse, PlainTextResponse, RedirectResponse, Response
from fastapi.staticfiles import StaticFiles

import ui_shell
from cms.db import (
    DB_PATH,
    IS_VERCEL,
    MEDIA_CDN_BASE_URL,
    USE_TURSO,
    db_session,
    run_migrations,
    utc_now_iso,
)
from cms.migrate_data import run_full_migration
from cms.router_auth import router as auth_router
from cms.router_catalog import router as catalog_router
from cms.router_commerce import router as commerce_router
from cms.router_content import router as content_router
from cms.router_global_media import router as global_media_router
from cms.security import (
    SESSION_COOKIE_NAME,
    get_current_admin_optional,
    has_any_owner,
    hash_session_token,
)
from cms.store_bridge import cms_store, format_vnd, norm_key

ROOT = pathlib.Path(__file__).resolve().parent
FRONTEND_DIR = ROOT / "frontend"
ASSETS_DIR = FRONTEND_DIR / "assets"
ADMIN_UI_DIR = FRONTEND_DIR / "admin"
MEDIA_DIR = ROOT / "media"

# Ensure database schema + initial idempotent import on local SQLite boot
if not USE_TURSO:
    run_migrations()
    with db_session() as _boot_conn:
        if _boot_conn.execute("SELECT COUNT(*) FROM products").fetchone()[0] == 0:
            run_full_migration(create_pre_backup=False)

store = cms_store
store.reload()

app = FastAPI(title="Piano Miền Bắc — Storefront & CMS Admin")

# Public static mounts (NOTE: `storage/` is NEVER mounted publicly!)
app.mount("/assets", StaticFiles(directory=str(ASSETS_DIR)), name="assets")
if MEDIA_DIR.exists() and any(MEDIA_DIR.iterdir()):
    app.mount("/media", StaticFiles(directory=str(MEDIA_DIR)), name="media")
else:
    @app.get("/media/{file_path:path}")
    async def media_cdn_fallback(file_path: str):
        clean_p = file_path.lstrip("/")
        if clean_p.startswith(("uploads/", "originals/")):
            local_tmp = pathlib.Path("/tmp/pmb_storage") / clean_p
            if local_tmp.exists() and local_tmp.is_file():
                return FileResponse(str(local_tmp))
        if MEDIA_CDN_BASE_URL:
            hf_rel = store.resolver.hf_shard_map.get(clean_p, clean_p)
            target = f"{MEDIA_CDN_BASE_URL}/{hf_rel}"
            return RedirectResponse(url=target, status_code=301, headers={"Cache-Control": "public, max-age=31536000"})
        raise HTTPException(status_code=404, detail="Media file not found")
if ADMIN_UI_DIR.exists():
    app.mount("/admin-assets", StaticFiles(directory=str(ADMIN_UI_DIR)), name="admin-assets")

# Register CMS Admin & Storefront Checkout/Inquiry Routers
app.include_router(auth_router)
app.include_router(catalog_router)
app.include_router(global_media_router)
app.include_router(content_router)
app.include_router(commerce_router)


# ---------------------------------------------------------------------------
# Security Headers + Automatic 301 Redirect Middleware
# ---------------------------------------------------------------------------
@app.middleware("http")
async def cms_middleware(request: Request, call_next):
    path = request.url.path
    # Block any direct probing of private storage/db files defensively
    if path.startswith("/storage") or path.endswith(".db") or path.endswith(".sqlite"):
        return JSONResponse({"detail": "Forbidden"}, status_code=403)

    # Check configured 301/302 SEO redirects for storefront GET routes
    if request.method == "GET" and not path.startswith(("/api/", "/admin", "/assets/", "/media/")):
        redir = store.redirects.get(path)
        if redir:
            target, code = redir
            try:
                with db_session() as conn:
                    conn.execute("UPDATE redirects SET hit_count = hit_count + 1 WHERE source_path = ?", (path,))
            except Exception:
                pass
            return RedirectResponse(url=target, status_code=code)

    response = await call_next(request)
    if path.startswith(("/media/", "/assets/images/")):
        response.headers.setdefault("Cache-Control", "no-cache, must-revalidate")
    response.headers.setdefault("X-Content-Type-Options", "nosniff")
    response.headers.setdefault("X-Frame-Options", "SAMEORIGIN")
    response.headers.setdefault("Referrer-Policy", "strict-origin-when-cross-origin")
    return response


# ---------------------------------------------------------------------------
# Helpers (Sorting, Search, Haravan Public JSON Contract — ZERO Private Fields!)
# ---------------------------------------------------------------------------
def parse_price_vnd(val) -> int:
    if val is None or val == "":
        return 0
    try:
        return int(round(float(val)))
    except (ValueError, TypeError):
        return 0


def detect_active_nav(handle: str) -> str:
    h = (handle or "").lower()
    if any(h.startswith(p) for p in ("dan-piano-co", "dan-grand", "grand-piano", "dan-upright", "upright-piano")):
        return "piano-co"
    if "piano-dien-moi" in h or (h.endswith("-moi") and "piano-dien" in h) or h == "piano-dien-bremen":
        return "piano-dien-moi"
    if h.startswith("piano-dien") or h.startswith("yamaha-") or h == "dan-piano-dien":
        return "piano-dien-cu"
    if "guitar" in h:
        return "guitar"
    if any(k in h for k in ("phu-kien", "amply", "effect")):
        return "phu-kien"
    if any(k in h for k in ("nhac-cu", "organ", "keyboard", "trong", "ken-", "sao-", "ukulele")):
        return "nhac-cu-khac"
    return ""


def get_products_for_collection(handle: str) -> list[dict]:
    return store.get_products_for_collection(handle)


def sort_products(items: list[dict], sort_by: str) -> list[dict]:
    sb = (sort_by or "created-descending").lower()
    if sb == "title-ascending":
        return sorted(items, key=lambda p: p["title"].lower())
    if sb == "title-descending":
        return sorted(items, key=lambda p: p["title"].lower(), reverse=True)
    if sb == "price-ascending":
        return sorted(items, key=lambda p: (p["_price_vnd"] <= 0, p["_price_vnd"]))
    if sb == "price-descending":
        return sorted(items, key=lambda p: p["_price_vnd"], reverse=True)
    if sb == "created-ascending":
        return sorted(items, key=lambda p: p.get("created_at") or "")
    return list(items)


def build_haravan_product_json(p: dict) -> dict:
    """Public product JSON (strictly excludes cost_price_vnd and internal fields)."""
    variants_out = []
    prices_cents = []
    compares_cents = []
    for v in p.get("variants") or []:
        p_cents = int(v.get("price_vnd", parse_price_vnd(v.get("price")))) * 100
        c_cents = int(v.get("compare_at_price_vnd", parse_price_vnd(v.get("compare_at_price")))) * 100
        prices_cents.append(p_cents)
        compares_cents.append(c_cents)
        fi = v.get("featured_image")
        fi_out = None
        if isinstance(fi, dict) and fi.get("src"):
            fi_out = {"src": store.resolve_image_url(fi["src"], p.get("handle"))}
        variants_out.append(
            {
                "id": v.get("id"),
                "barcode": v.get("barcode") or "",
                "available": bool(v.get("available", True)),
                "price": p_cents,
                "compare_at_price": c_cents,
                "sku": v.get("sku") or "",
                "option1": v.get("option1") or v.get("title") or "Default Title",
                "option2": v.get("option2") or "",
                "option3": v.get("option3") or "",
                "options": [x for x in (v.get("option1"), v.get("option2"), v.get("option3")) if x],
                "inventory_quantity": v.get("inventory_quantity"),
                "inventory_status": v.get("inventory_status", "untracked"),
                "title": v.get("title") or "Default Title",
                "featured_image": fi_out,
            }
        )
    min_p = min(prices_cents) if prices_cents else 0
    max_p = max(prices_cents) if prices_cents else 0
    min_c = min(compares_cents) if compares_cents else 0
    max_c = max(compares_cents) if compares_cents else 0
    opts = [o.get("name") if isinstance(o, dict) else str(o) for o in (p.get("options") or [])]
    return {
        "id": p.get("id"),
        "title": p.get("title"),
        "handle": p.get("handle"),
        "vendor": p.get("vendor") or "",
        "type": p.get("product_type") or "",
        "url": f"/products/{p.get('handle')}",
        "available": bool(p.get("available", True)),
        "price": min_p,
        "price_min": min_p,
        "price_max": max_p,
        "price_varies": min_p != max_p,
        "compare_at_price": min_c,
        "compare_at_price_min": min_c,
        "compare_at_price_max": max_c,
        "compare_at_price_varies": min_c != max_c,
        "featured_image": p["_featured_image"],
        "images": p["_local_images"],
        "options": opts,
        "variants": variants_out,
        "tags": p["_tags_list"],
    }


def filter_products_by_query(q: str) -> list[dict]:
    if not q:
        return list(store.products)
    raw = q.strip()
    if not raw.startswith("filter="):
        kw = norm_key(raw)
        if not kw:
            return list(store.products)
        tokens = kw.split()
        exact = [p for p in store.products if kw in p["_norm_title"] or kw in p["_norm_handle"] or kw == p["_sku"].lower()]
        exact_ids = {id(p) for p in exact}
        token_matches = [p for p in store.products if id(p) not in exact_ids and all(t in p["_norm_all"] for t in tokens)]
        return exact + token_matches

    expr = raw[len("filter="):]
    results = list(store.products)
    m_col = re.search(r"collectionid:product=(\d+)", expr)
    if m_col:
        col = store.collections_by_id.get(int(m_col.group(1)))
        if col:
            results = get_products_for_collection(col["handle"])
    for t in re.findall(r"title:product\*\*([^)&|]+)", expr):
        kw = norm_key(t)
        if kw:
            tokens = kw.split()
            results = [p for p in results if kw in p["_norm_title"] or all(tok in p["_norm_all"] for tok in tokens)]
    m_vendors = re.findall(r"vendor:product\*\*([^)&|]+)", expr)
    if m_vendors:
        vset = [norm_key(v) for v in m_vendors if norm_key(v)]
        if vset:
            results = [p for p in results if any(vk in p["_norm_vendor"] for vk in vset)]
    m_types = re.findall(r"product_type:product\*\*([^)&|]+)", expr)
    if m_types:
        tset = [norm_key(t) for t in m_types if norm_key(t)]
        if tset:
            results = [p for p in results if any(tk == p["_norm_type"] or tk in p["_norm_type"] for tk in tset)]
    m_min_p = re.search(r"price:product>=?(\d+)", expr)
    if m_min_p:
        results = [p for p in results if p["_price_vnd"] >= int(m_min_p.group(1))]
    m_max_p = re.search(r"price:product<=?(\d+)", expr)
    if m_max_p:
        results = [p for p in results if 0 < p["_price_vnd"] <= int(m_max_p.group(1))]
    return results


def filter_blogs_by_query(q: str) -> list[dict]:
    if not q:
        return list(store.blogs)
    raw = q.strip()
    m = re.search(r"title:article\*\*([^)&|]+)", raw)
    kw = norm_key(m.group(1) if m else raw)
    if not kw:
        return list(store.blogs)
    tokens = kw.split()
    exact = [b for b in store.blogs if kw in b["_norm_title"]]
    exact_ids = {id(b) for b in exact}
    other = [b for b in store.blogs if id(b) not in exact_ids and all(t in (b["_norm_title"] + " " + b["_norm_excerpt"]) for t in tokens)]
    return exact + other


# ---------------------------------------------------------------------------
# ADMIN DASHBOARD SPA ROUTES (/admin, /admin/login, /admin/setup, /admin/logout)
# ---------------------------------------------------------------------------
def _serve_admin_spa() -> HTMLResponse:
    idx = ADMIN_UI_DIR / "index.html"
    if not idx.exists():
        return HTMLResponse("<h1>Admin Dashboard đang được khởi tạo...</h1>", status_code=503)
    return HTMLResponse(idx.read_text(encoding="utf-8"))


@app.get("/admin/logout", include_in_schema=False)
async def admin_logout_page(request: Request):
    raw_token = request.cookies.get(SESSION_COOKIE_NAME)
    if raw_token:
        with db_session() as conn:
            conn.execute("DELETE FROM sessions WHERE token_hash = ?", (hash_session_token(raw_token),))
    resp = RedirectResponse(url="/admin/login", status_code=302)
    resp.delete_cookie(SESSION_COOKIE_NAME, path="/")
    return resp


@app.get("/admin/setup", response_class=HTMLResponse, include_in_schema=False)
async def admin_setup_page():
    if has_any_owner():
        return RedirectResponse(url="/admin/login", status_code=302)
    return _serve_admin_spa()


@app.get("/admin/login", response_class=HTMLResponse, include_in_schema=False)
async def admin_login_page(request: Request):
    if not has_any_owner():
        return RedirectResponse(url="/admin/setup", status_code=302)
    if get_current_admin_optional(request):
        return RedirectResponse(url="/admin", status_code=302)
    return _serve_admin_spa()


@app.get("/admin", response_class=HTMLResponse, include_in_schema=False)
@app.get("/admin/{subpath:path}", response_class=HTMLResponse, include_in_schema=False)
async def admin_dashboard_spa(request: Request, subpath: str = ""):
    if not has_any_owner():
        return RedirectResponse(url="/admin/setup", status_code=302)
    if not get_current_admin_optional(request):
        return RedirectResponse(url="/admin/login", status_code=302)
    return _serve_admin_spa()


# ---------------------------------------------------------------------------
# SEO Sitemap, Favicon & Nested Asset Fallbacks
# ---------------------------------------------------------------------------
@app.get("/sitemap.xml", include_in_schema=False)
async def dynamic_sitemap(request: Request):
    base = f"{request.url.scheme}://{request.url.netloc}"
    return Response(content=store.build_sitemap_xml(base), media_type="application/xml; charset=utf-8")


@app.get("/favicon.ico", include_in_schema=False)
async def favicon():
    fav_rel = str(store.site_settings.get("favicon_url") or "/assets/images/favicon.png").lstrip("/")
    cand = (FRONTEND_DIR / fav_rel) if fav_rel.startswith("assets/") else (ROOT / fav_rel)
    if cand.exists() and cand.is_file():
        return FileResponse(str(cand))
    fav = ASSETS_DIR / "images" / "favicon.png"
    if fav.exists():
        return FileResponse(str(fav))
    raise HTTPException(status_code=404)


@app.get("/{prefix}/assets/{rest:path}", include_in_schema=False)
async def nested_assets_fallback(prefix: str, rest: str):
    target = (ASSETS_DIR / rest).resolve()
    if str(target).startswith(str(ASSETS_DIR.resolve())) and target.is_file():
        return FileResponse(str(target))
    raise HTTPException(status_code=404)


# ---------------------------------------------------------------------------
# Public JSON APIs (/api/*) — Strictly Public Data Only (NO Cost/PII/Admin Data)
# ---------------------------------------------------------------------------
@app.get("/api/stats")
async def api_stats():
    return {
        "brand": store.site_settings.get("business_name", "Piano Miền Bắc"),
        "collections_count": len(store.collections),
        "products_count": len(store.products),
        "blogs_count": len(store.blogs),
        "pages_count": len(store.pages),
        "brands_count": len(store.brands),
    }


@app.get("/api/collections")
async def api_collections():
    return [
        {
            "id": c["id"],
            "handle": c["handle"],
            "title": c["title"],
            "parent_id": c.get("parent_id"),
            "image_url": c.get("image_url", ""),
        }
        for c in store.collections
    ]


@app.get("/api/collections/{handle}")
async def api_collection_detail(
    handle: str,
    page: int = Query(1, ge=1),
    limit: int = Query(24, ge=1, le=200),
    sort_by: str = Query("created-descending"),
):
    col = store.collections_by_handle.get(handle)
    if not col and handle != "all":
        raise HTTPException(status_code=404, detail="Collection not found")
    items = sort_products(get_products_for_collection(handle), sort_by)
    total = len(items)
    sliced = items[(page - 1) * limit : page * limit]
    return {
        "collection": {"id": col["id"], "handle": col["handle"], "title": col["title"]} if col else {"handle": "all", "title": "Tất cả sản phẩm"},
        "total": total,
        "page": page,
        "limit": limit,
        "products": [
            {
                "id": p.get("id"),
                "handle": p.get("handle"),
                "title": p.get("title"),
                "vendor": p.get("vendor"),
                "product_type": p.get("product_type"),
                "price_vnd": p["_price_vnd"],
                "compare_at_price_vnd": p["_compare_vnd"],
                "price_formatted": format_vnd(p["_price_vnd"]),
                "featured_image": p["_featured_image"],
                "images": p["_local_images"],
            }
            for p in sliced
        ],
    }


@app.get("/api/products")
async def api_products(
    q: str = Query(""),
    page: int = Query(1, ge=1),
    limit: int = Query(24, ge=1, le=200),
    sort_by: str = Query("created-descending"),
):
    items = sort_products(filter_products_by_query(q), sort_by)
    total = len(items)
    sliced = items[(page - 1) * limit : page * limit]
    return {
        "total": total,
        "page": page,
        "limit": limit,
        "products": [
            {
                "id": p.get("id"),
                "handle": p.get("handle"),
                "title": p.get("title"),
                "vendor": p.get("vendor"),
                "product_type": p.get("product_type"),
                "price_vnd": p["_price_vnd"],
                "compare_at_price_vnd": p["_compare_vnd"],
                "price_formatted": format_vnd(p["_price_vnd"]),
                "featured_image": p["_featured_image"],
                "images": p["_local_images"],
            }
            for p in sliced
        ],
    }


@app.get("/api/products/{handle}")
async def api_product_detail(handle: str):
    p = store.products_by_handle.get(handle)
    if not p:
        raise HTTPException(status_code=404, detail="Product not found")
    body_raw = store.ensure_product_body(p)
    safe_variants = [
        {k: v for k, v in vd.items() if k != "cost_price_vnd"}
        for vd in (p.get("variants") or [])
    ]
    return {
        "id": p.get("id"),
        "handle": p.get("handle"),
        "title": p.get("title"),
        "vendor": p.get("vendor"),
        "product_type": p.get("product_type"),
        "price_vnd": p["_price_vnd"],
        "compare_at_price_vnd": p["_compare_vnd"],
        "price_formatted": format_vnd(p["_price_vnd"]),
        "featured_image": p["_featured_image"],
        "images": p["_local_images"],
        "body_html": store.clean_rich_html(body_raw, handle),
        "specs": p.get("_specs") or {},
        "variants": safe_variants,
        "tags": p["_tags_list"],
    }


@app.get("/api/blogs")
async def api_blogs(
    category: str = Query("all"),
    q: str = Query(""),
    page: int = Query(1, ge=1),
    limit: int = Query(12, ge=1, le=100),
):
    items = filter_blogs_by_query(q) if q else list(store.blogs)
    if category and category != "all":
        items = [b for b in items if b.get("category") == category]
    total = len(items)
    sliced = items[(page - 1) * limit : page * limit]
    return {
        "total": total,
        "page": page,
        "limit": limit,
        "blogs": [
            {k: b[k] for k in ("slug", "category", "title", "published_at", "author", "excerpt", "images") if k in b}
            for b in sliced
        ],
    }


@app.get("/api/blogs/{slug}")
async def api_blog_detail(slug: str, category: Optional[str] = None):
    b = store.blogs_by_cat_slug.get((category, slug)) if category else store.blogs_by_slug.get(slug)
    if not b:
        raise HTTPException(status_code=404, detail="Blog post not found")
    store.ensure_blog_body(b)
    return {k: b[k] for k in ("slug", "category", "title", "published_at", "author", "excerpt", "content_html", "images") if k in b}


@app.get("/api/search")
async def api_search(q: str = Query("")):
    prods = filter_products_by_query(q)[:20]
    arts = filter_blogs_by_query(q)[:10]
    return {
        "query": q,
        "products": [
            {
                "handle": p["handle"],
                "title": p["title"],
                "price_vnd": p["_price_vnd"],
                "price_formatted": format_vnd(p["_price_vnd"]),
                "featured_image": p["_featured_image"],
                "url": f"/products/{p['handle']}",
            }
            for p in prods
        ],
        "blogs": [
            {
                "slug": b["slug"],
                "category": b["category"],
                "title": b["title"],
                "published_at": b.get("published_at"),
                "excerpt": b.get("excerpt"),
                "image": (b.get("images") or [None])[0],
                "url": f"/blogs/{b['category']}/{b['slug']}",
            }
            for b in arts
        ],
    }


# ---------------------------------------------------------------------------
# Shopping Cart (/cart*) — Live SQLite Prices + Active Promotions/Coupons
# ---------------------------------------------------------------------------
_CART_TABLE_READY = False


def _ensure_cart_table(conn) -> None:
    global _CART_TABLE_READY
    if _CART_TABLE_READY:
        return
    conn.execute(
        """
        CREATE TABLE IF NOT EXISTS storefront_carts (
            sid TEXT PRIMARY KEY,
            items_json TEXT NOT NULL DEFAULT '{}',
            promo_code TEXT NOT NULL DEFAULT '',
            updated_at TEXT NOT NULL
        )
        """
    )
    _CART_TABLE_READY = True


def _get_cart_dict(request: Request) -> tuple[str, dict[int, int]]:
    sid = request.cookies.get("pmb_sid") or uuid.uuid4().hex
    if sid in store.carts:
        return sid, store.carts[sid]
    if USE_TURSO:
        try:
            with db_session() as conn:
                _ensure_cart_table(conn)
                row = conn.execute("SELECT items_json, promo_code FROM storefront_carts WHERE sid = ?", (sid,)).fetchone()
                if row:
                    raw = json.loads(row["items_json"] or "{}")
                    parsed = {int(k): int(v) for k, v in raw.items() if int(v) > 0}
                    store.carts[sid] = parsed
                    if row["promo_code"]:
                        store.cart_promos[sid] = row["promo_code"]
                    return sid, parsed
        except Exception:
            pass
    cart = store.carts.setdefault(sid, {})
    return sid, cart


def _save_cart_dict(sid: str, cart: dict[int, int]) -> None:
    if not USE_TURSO:
        return
    try:
        promo = store.cart_promos.get(sid, "")
        payload_json = json.dumps({str(k): int(v) for k, v in cart.items() if int(v) > 0})
        with db_session() as conn:
            _ensure_cart_table(conn)
            conn.execute(
                """
                INSERT INTO storefront_carts (sid, items_json, promo_code, updated_at)
                VALUES (?, ?, ?, ?)
                ON CONFLICT(sid) DO UPDATE SET
                    items_json = excluded.items_json,
                    promo_code = excluded.promo_code,
                    updated_at = excluded.updated_at
                """,
                (sid, payload_json, promo, utc_now_iso()),
            )
    except Exception:
        pass


def _build_cart_payload(sid: str, cart: dict[int, int]) -> dict:
    items = []
    promo_eval_items = []
    subtotal_cents = 0
    total_count = 0
    for vid, qty in list(cart.items()):
        if qty <= 0 or vid not in store.variants_by_id:
            continue
        p, v = store.variants_by_id[vid]
        unit_vnd = int(v.get("price_vnd", parse_price_vnd(v.get("price"))))
        price_cents = unit_vnd * 100
        line_cents = price_cents * qty
        subtotal_cents += line_cents
        total_count += qty
        promo_eval_items.append({"product_id": p["id"], "unit_price_vnd": unit_vnd, "quantity": qty})
        items.append(
            {
                "id": vid,
                "variant_id": vid,
                "product_id": p.get("id"),
                "title": p["title"],
                "product_title": p["title"],
                "variant_title": v.get("title") or "",
                "sku": v.get("sku") or "",
                "quantity": qty,
                "price": price_cents,
                "line_price": line_cents,
                "original_line_price": line_cents,
                "url": f"/products/{p['handle']}",
                "image": p["_featured_image"],
                "handle": p["handle"],
                "vendor": p.get("vendor") or "Piano Miền Bắc",
            }
        )

    promo_code = store.cart_promos.get(sid, "")
    discount_vnd = 0
    promo_msg = ""
    if promo_code and promo_eval_items:
        ev = store.evaluate_coupon(promo_code, promo_eval_items)
        if ev["valid"]:
            discount_vnd = ev["discount_vnd"]
            promo_msg = ev["message"]
        else:
            promo_msg = ev["message"]

    discount_cents = discount_vnd * 100
    final_cents = max(0, subtotal_cents - discount_cents)
    return {
        "token": "local-cart",
        "note": "",
        "attributes": {},
        "subtotal_price": subtotal_cents,
        "discount_price": discount_cents,
        "total_price": final_cents,
        "promo_code": promo_code,
        "promo_message": promo_msg,
        "total_weight": 0,
        "item_count": total_count,
        "items": items,
        "requires_shipping": True,
        "currency": "VND",
    }


@app.get("/cart.js")
async def cart_js(request: Request):
    sid, cart = _get_cart_dict(request)
    resp = JSONResponse(_build_cart_payload(sid, cart))
    resp.set_cookie("pmb_sid", sid, httponly=True, samesite="lax")
    return resp


@app.post("/cart/add.js")
@app.post("/cart/add")
async def cart_add(request: Request, id: Optional[int] = Form(None), quantity: int = Form(1)):
    sid, cart = _get_cart_dict(request)
    if id is None:
        try:
            body = await request.json()
            id = int(body.get("id"))
            quantity = int(body.get("quantity", 1))
        except Exception:
            pass
    if id is not None and id in store.variants_by_id:
        cart[id] = cart.get(id, 0) + max(1, quantity)
        _save_cart_dict(sid, cart)
        p, v = store.variants_by_id[id]
        item_payload = {
            "id": id,
            "title": p["title"],
            "quantity": cart[id],
            "price": int(v.get("price_vnd", 0)) * 100,
            "url": f"/products/{p['handle']}",
            "image": p["_featured_image"],
        }
    else:
        item_payload = {}

    if request.url.path.endswith(".js") or "application/json" in (request.headers.get("accept") or ""):
        resp = JSONResponse(item_payload)
    else:
        resp = RedirectResponse(url="/cart", status_code=303)
    resp.set_cookie("pmb_sid", sid, httponly=True, samesite="lax")
    return resp


@app.post("/cart/change.js")
@app.post("/cart/update.js")
async def cart_update(request: Request):
    sid, cart = _get_cart_dict(request)
    form = await request.form()
    if "line" in form and "quantity" in form:
        line_idx = int(form["line"]) - 1
        qty = int(form["quantity"])
        keys = list(cart.keys())
        if 0 <= line_idx < len(keys):
            if qty <= 0:
                cart.pop(keys[line_idx], None)
            else:
                cart[keys[line_idx]] = qty
    elif "id" in form and "quantity" in form:
        vid = int(form["id"])
        qty = int(form["quantity"])
        if qty <= 0:
            cart.pop(vid, None)
        else:
            cart[vid] = qty
    updates = form.getlist("updates[]")
    if updates:
        for vid, q_str in zip(list(cart.keys()), updates):
            q_val = int(q_str)
            if q_val <= 0:
                cart.pop(vid, None)
            else:
                cart[vid] = q_val
    _save_cart_dict(sid, cart)
    resp = JSONResponse(_build_cart_payload(sid, cart))
    resp.set_cookie("pmb_sid", sid, httponly=True, samesite="lax")
    return resp


@app.post("/cart/clear.js")
async def cart_clear(request: Request):
    sid, cart = _get_cart_dict(request)
    cart.clear()
    store.cart_promos.pop(sid, None)
    _save_cart_dict(sid, cart)
    resp = JSONResponse(_build_cart_payload(sid, cart))
    resp.set_cookie("pmb_sid", sid, httponly=True, samesite="lax")
    return resp


@app.get("/cart")
async def cart_page(request: Request, view: Optional[str] = None):
    sid, cart = _get_cart_dict(request)
    payload = _build_cart_payload(sid, cart)
    if view == "count":
        return PlainTextResponse(str(payload["item_count"]))
    if view in ("desktopheader", "addcomplete"):
        if not payload["items"]:
            return HTMLResponse("<p>Giỏ hàng trống</p>")
        lis = "".join(f'<li><a href="{it["url"]}">{html.escape(it["title"])}</a> &times; {it["quantity"]}</li>' for it in payload["items"])
        return HTMLResponse(f'<ul>{lis}</ul><a href="/cart">Xem giỏ hàng</a>')
    resp = HTMLResponse(ui_shell.render_cart_view(payload))
    resp.set_cookie("pmb_sid", sid, httponly=True, samesite="lax")
    return resp


@app.get("/checkout", response_class=HTMLResponse)
async def checkout_page(request: Request):
    sid, cart = _get_cart_dict(request)
    payload = _build_cart_payload(sid, cart)
    resp = HTMLResponse(ui_shell.render_checkout_view(payload))
    resp.set_cookie("pmb_sid", sid, httponly=True, samesite="lax")
    return resp


# ---------------------------------------------------------------------------
# Storefront Dynamic SSR Pages (100% SQLite-Driven)
# ---------------------------------------------------------------------------
@app.get("/", response_class=HTMLResponse)
@app.get("/index.html", response_class=HTMLResponse)
async def homepage(
    request: Request,
    preview_draft: int = Query(0),
    editor: int = Query(0),
):
    # Only allow draft/editor preview if authenticated admin!
    is_admin = bool(get_current_admin_optional(request))
    use_draft = bool(preview_draft) and is_admin
    use_editor = bool(editor) and is_admin
    return HTMLResponse(
        ui_shell.render_homepage(store, get_products_for_collection, preview_draft=use_draft, editor_mode=use_editor)
    )


@app.get("/pages/{slug}", response_class=HTMLResponse)
async def static_page(slug: str):
    clean_slug = slug[:-5] if slug.endswith(".html") else slug
    if clean_slug == "frontpage":
        return RedirectResponse(url="/")
    if clean_slug == "so-sanh":
        return HTMLResponse(ui_shell.render_compare_page_view())
    if clean_slug == "lienhe":
        return HTMLResponse(ui_shell.render_contact_page_view())

    pg = store.pages_by_slug.get(clean_slug)
    if not pg:
        raise HTTPException(status_code=404, detail="Page not found")
    return HTMLResponse(
        ui_shell.render_static_page_view(
            title=pg.get("seo_title") or pg["title"],
            content_html=store.clean_rich_html(pg.get("content_html") or ""),
            slug=clean_slug,
        )
    )


@app.get("/account/login", response_class=HTMLResponse)
async def account_login_notice():
    return HTMLResponse(
        ui_shell.render_unimplemented_notice_view(
            page_title="Đăng nhập tài khoản khách hàng",
            feature_name="Đăng nhập tài khoản khách hàng",
            canonical="/account/login",
        )
    )


@app.get("/account/register", response_class=HTMLResponse)
async def account_register_notice():
    return HTMLResponse(
        ui_shell.render_unimplemented_notice_view(
            page_title="Đăng ký tài khoản khách hàng",
            feature_name="Đăng ký tài khoản khách hàng",
            canonical="/account/register",
        )
    )


@app.get("/collections", response_class=HTMLResponse)
async def collections_root():
    return RedirectResponse(url="/collections/all")


@app.get("/collections/vendors", response_class=HTMLResponse)
async def collections_by_vendor(
    q: str = Query(""),
    page: int = Query(1, ge=1),
    sort_by: str = Query("created-descending"),
    ptype: str = Query(""),
    price_range: str = Query(""),
):
    vk = norm_key(q)
    items = [p for p in store.products if vk and vk in p["_norm_vendor"]] if vk else list(store.products)
    title = f"Thương hiệu: {q}" if q else "Tất cả thương hiệu"
    return HTMLResponse(
        ui_shell.render_collection_view(
            title=title,
            base_items=items,
            base_path="/collections/vendors",
            page=page,
            sort_by=sort_by,
            type_filter=ptype,
            price_filter=price_range,
            extra_params={"q": q} if q else None,
            sort_fn=sort_products,
        )
    )


@app.get("/collections/types", response_class=HTMLResponse)
async def collections_by_type(
    q: str = Query(""),
    page: int = Query(1, ge=1),
    sort_by: str = Query("created-descending"),
    vendor: str = Query(""),
    price_range: str = Query(""),
):
    tk = norm_key(q.replace("-", " "))
    items = [p for p in store.products if tk and tk in p["_norm_type"]] if tk else list(store.products)
    title = items[0].get("product_type") if (items and q) else (q or "Phân loại sản phẩm")
    return HTMLResponse(
        ui_shell.render_collection_view(
            title=title,
            base_items=items,
            base_path="/collections/types",
            page=page,
            sort_by=sort_by,
            vendor_filter=vendor,
            price_filter=price_range,
            extra_params={"q": q} if q else None,
            sort_fn=sort_products,
        )
    )


@app.get("/collections/{handle}", response_class=HTMLResponse)
async def collection_detail(
    handle: str,
    page: int = Query(1, ge=1),
    sort_by: str = Query("created-descending"),
    vendor: str = Query(""),
    ptype: str = Query(""),
    price_range: str = Query(""),
):
    clean_handle = handle[:-5] if handle.endswith(".html") else handle
    col = store.collections_by_handle.get(clean_handle)
    if not col and clean_handle not in ("all", "frontpage", "hot-products", "onsale"):
        raise HTTPException(status_code=404, detail="Collection not found")
    title = col["title"] if col else ("Tất cả sản phẩm" if clean_handle == "all" else clean_handle.replace("-", " ").title())
    desc = store.clean_rich_html(col.get("description") or "") if col else ""
    items = get_products_for_collection(clean_handle)
    return HTMLResponse(
        ui_shell.render_collection_view(
            title=title,
            base_items=items,
            base_path=f"/collections/{clean_handle}",
            page=page,
            sort_by=sort_by,
            vendor_filter=vendor,
            type_filter=ptype,
            price_filter=price_range,
            description_html=desc,
            sort_fn=sort_products,
            active_nav=detect_active_nav(clean_handle),
        )
    )


@app.get("/products/{handle_ext}")
async def product_detail_or_json(handle_ext: str):
    if handle_ext.endswith(".json") or handle_ext.endswith(".js"):
        ext_len = 5 if handle_ext.endswith(".json") else 3
        h = handle_ext[:-ext_len]
        p = store.products_by_handle.get(h)
        if not p:
            raise HTTPException(status_code=404, detail="Product not found")
        payload = build_haravan_product_json(p)
        return JSONResponse({"product": payload} if handle_ext.endswith(".json") else payload)

    clean_handle = handle_ext[:-5] if handle_ext.endswith(".html") else handle_ext
    p = store.products_by_handle.get(clean_handle)
    if not p:
        raise HTTPException(status_code=404, detail="Product not found")
    store.ensure_product_body(p)
    return HTMLResponse(ui_shell.render_pdp_view(p, store, build_haravan_product_json))


@app.get("/search")
async def search_endpoint(
    q: str = Query(""),
    type: str = Query("product"),
    view: Optional[str] = Query(None),
    page: int = Query(1, ge=1),
    sort_by: str = Query("created-descending"),
    vendor: str = Query(""),
    ptype: str = Query(""),
    price_range: str = Query(""),
):
    if view == "products":
        matched = filter_products_by_query(q)[:15]
        return JSONResponse(
            [
                {
                    "id": p.get("id"),
                    "title": p["title"],
                    "url": f"/products/{p['handle']}",
                    "featured_image": p["_featured_image"],
                    "price": str(p["_price_vnd"] * 100),
                    "compare_at_price": str(p["_compare_vnd"] * 100),
                }
                for p in matched
            ]
        )
    if view == "article":
        matched_b = filter_blogs_by_query(q)[:10]
        return JSONResponse(
            [
                {
                    "title": b["title"],
                    "text": b.get("excerpt") or "",
                    "image": (b.get("images") or ["/assets/images/no-image.png"])[0],
                    "url": f"/blogs/{b['category']}/{b['slug']}",
                }
                for b in matched_b
            ]
        )
    if view == "pagesize":
        matched = filter_products_by_query(q)
        return PlainTextResponse(f"{max(1, math.ceil(len(matched) / 24))}####{len(matched)}")
    if view == "filter":
        matched = filter_products_by_query(q)
        sliced = matched[(page - 1) * 24 : page * 24]
        if not sliced:
            return HTMLResponse('<div class="empty"><p>Không tìm thấy sản phẩm phù hợp.</p></div>')
        return HTMLResponse("\n".join(ui_shell.render_product_card(p) for p in sliced))

    display_q = q
    m_disp = re.search(r"\*\*([^)&|]+)", q)
    if m_disp:
        display_q = m_disp.group(1).strip()
    prods = filter_products_by_query(display_q if not q.startswith("filter=") else q)
    arts = filter_blogs_by_query(display_q)

    if type == "article" or "title:article" in q:
        heading = f'Kết quả tìm kiếm bài viết: "{display_q}"' if display_q else "Tìm kiếm bài viết"
        return HTMLResponse(
            ui_shell.render_blog_listing_view(
                category="all", articles=arts, base_path="/search", page=page,
                heading_override=heading, extra_params={"q": display_q, "type": "article"},
                search_query_display=display_q, prod_match_count=len(prods),
            )
        )

    heading = f'Kết quả tìm kiếm: "{display_q}"' if display_q else "Tìm kiếm sản phẩm"
    return HTMLResponse(
        ui_shell.render_collection_view(
            title=heading, base_items=prods, base_path="/search", page=page,
            sort_by=sort_by, vendor_filter=vendor, type_filter=ptype, price_filter=price_range,
            extra_params={"q": display_q, "type": "product"}, sort_fn=sort_products,
            search_query_display=display_q, blog_match_count=len(arts),
        )
    )


@app.get("/blogs", response_class=HTMLResponse)
async def blogs_root():
    return RedirectResponse(url="/blogs/all")


def _render_blog_article(blog_rec: dict) -> HTMLResponse:
    content = store.ensure_blog_body(blog_rec)
    cleaned_body = store.clean_rich_html(content)
    cat = blog_rec.get("category") or "news"
    related = [b for b in store.blogs_by_category.get(cat, store.blogs) if b.get("slug") != blog_rec.get("slug")][:8]
    return HTMLResponse(ui_shell.render_blog_article_view(blog_rec, cleaned_body, related))


@app.get("/blogs/{seg1}", response_class=HTMLResponse)
async def blogs_single_segment(seg1: str, page: int = Query(1, ge=1)):
    clean = seg1[:-5] if seg1.endswith(".html") else seg1
    if clean == "all":
        return HTMLResponse(ui_shell.render_blog_listing_view("all", store.blogs, "/blogs/all", page=page))
    if clean in store.blogs_by_category or clean in ui_shell.BLOG_CATEGORY_TITLES:
        arts = store.blogs_by_category.get(clean, [])
        if clean in ("tuyen-dung", "tuyen-dung-1"):
            arts = store.blogs_by_category.get("tuyen-dung-1", []) + store.blogs_by_category.get("tuyen-dung", [])
        return HTMLResponse(ui_shell.render_blog_listing_view(clean, arts, f"/blogs/{clean}", page=page))
    if clean in store.blogs_by_slug:
        return _render_blog_article(store.blogs_by_slug[clean])
    raise HTTPException(status_code=404, detail="Blog category or article not found")


@app.get("/blogs/{category}/{slug}", response_class=HTMLResponse)
async def blog_article_with_category(category: str, slug: str):
    clean_slug = slug[:-5] if slug.endswith(".html") else slug
    rec = store.blogs_by_cat_slug.get((category, clean_slug)) or store.blogs_by_slug.get(clean_slug)
    if not rec:
        raise HTTPException(status_code=404, detail="Blog post not found")
    return _render_blog_article(rec)


if __name__ == "__main__":
    port = int(os.environ.get("PORT", "3000"))
    uvicorn.run(app, host="127.0.0.1", port=port, log_level="info")
