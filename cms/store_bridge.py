"""
Unified SQLite-backed StoreBridge for Piano Miền Bắc.

Replaces the static JSON-only DataStore so SQLite (`storage/pmb_cms.db`) is
the SINGLE SOURCE OF TRUTH for both Admin Dashboard and Public Storefront.
Calling `store.reload()` immediately reflects every Admin change live with
zero server restarts.
"""

from __future__ import annotations

import datetime
import html
import json
import pathlib
import re
import threading
import unicodedata
import urllib.parse
from typing import Any, Optional

from bs4 import BeautifulSoup, Comment, Doctype, NavigableString

from cms.db import ROOT_DIR, USE_TURSO, db_session, parse_json_col, rows_to_list, utc_now_iso
from cms.migrate_data import (
    DEFAULT_SITE_SETTINGS,
    DEFAULT_THEME_SETTINGS,
    ImageResolver,
    rebrand_text,
)


def strip_accents(text: str) -> str:
    if not text:
        return ""
    s = unicodedata.normalize("NFD", str(text))
    s = "".join(ch for ch in s if unicodedata.category(ch) != "Mn")
    return s.replace("đ", "d").replace("Đ", "D")


def norm_key(text: str) -> str:
    s = strip_accents(text).lower()
    return re.sub(r"[^a-z0-9]+", " ", s).strip()


def format_vnd(amount: int) -> str:
    if amount <= 0:
        return "Liên hệ"
    return f"{amount:,}₫"


JAPAN_PIANO_VENDORS = {
    "yamaha", "kawai", "apollo", "atlas", "diapason", "victor", "earl windsor", "eral windsor",
    "miki", "tokai", "flora", "emperor", "kaiser", "rosen stein", "ballindamm", "barock",
    "belton", "bernstein", "brother", "ester", "fukuyama", "horugel", "kreutzer", "kruspe",
    "lorenz", "marchen", "meister", "pruthner", "richmond", "rubinstein", "schwechten",
    "schwester", "steinbach", "steinrich", "tonica", "wagner", "wellington",
}
KOREA_PIANO_VENDORS = {"samick", "youngchang", "young chang", "sojin", "daewoo", "hyundai", "royale", "weber"}


class StoreBridge:
    def __init__(self) -> None:
        self._lock = threading.RLock()
        self._bg_lock = threading.Lock()
        self._bg_running = False
        self._bg_pending = False
        self.version: int = 0
        self.resolver = ImageResolver()

        # Public storefront caches (always rebuilt from SQLite on reload())
        self.collections: list[dict[str, Any]] = []
        self.collections_by_handle: dict[str, dict[str, Any]] = {}
        self.collections_by_id: dict[int, dict[str, Any]] = {}
        self.manual_col_products: dict[int, list[int]] = {}
        self.product_col_ids: dict[int, set[int]] = {}

        self.brands: list[dict[str, Any]] = []
        self.brands_by_id: dict[int, dict[str, Any]] = {}
        self.brands_by_slug: dict[str, dict[str, Any]] = {}

        self.products: list[dict[str, Any]] = []
        self.products_by_handle: dict[str, dict[str, Any]] = {}
        self.products_by_id: dict[int, dict[str, Any]] = {}
        self.variants_by_id: dict[int, tuple[dict[str, Any], dict[str, Any]]] = {}

        self.blogs: list[dict[str, Any]] = []
        self.blogs_by_slug: dict[str, dict[str, Any]] = {}
        self.blogs_by_cat_slug: dict[tuple[str, str], dict[str, Any]] = {}
        self.blogs_by_category: dict[str, list[dict[str, Any]]] = {}

        self.pages: list[dict[str, Any]] = []
        self.pages_by_slug: dict[str, dict[str, Any]] = {}

        self.site_settings: dict[str, Any] = {}
        self.menus: dict[str, list[Any]] = {}
        self.banners: list[dict[str, Any]] = []
        self.videos: list[dict[str, Any]] = []
        self.showrooms: list[dict[str, Any]] = []
        self.sections: list[dict[str, Any]] = []
        self.theme_published: dict[str, Any] = dict(DEFAULT_THEME_SETTINGS)
        self.theme_draft: dict[str, Any] = dict(DEFAULT_THEME_SETTINGS)
        self.promotions: list[dict[str, Any]] = []
        self.redirects: dict[str, tuple[str, int]] = {}

        # Ephemeral storefront session carts (persisted via cookies + converted to DB orders on checkout)
        self.carts: dict[str, dict[int, int]] = {}
        self.cart_promos: dict[str, str] = {}

    def resolve_image_url(self, src: Any, handle: Optional[str] = None) -> str:
        return self.resolver.resolve(src, handle)

    def ensure_product_body(self, p: dict[str, Any] | None) -> str:
        if not p:
            return ""
        if not p.get("_lazy_body"):
            return p.get("body_html") or ""
        try:
            with db_session() as conn:
                row = conn.execute("SELECT body_html FROM products WHERE id = ?", (int(p["id"]),)).fetchone()
                body = (row["body_html"] if row else "") or ""
        except Exception:
            body = ""
        p["body_html"] = body
        p["_lazy_body"] = False
        return body

    def ensure_blog_body(self, b: dict[str, Any] | None) -> str:
        if not b:
            return ""
        if not b.get("_lazy_body"):
            return b.get("content_html") or ""
        try:
            with db_session() as conn:
                row = conn.execute("SELECT content_html FROM articles WHERE id = ?", (int(b["id"]),)).fetchone()
                content = (row["content_html"] if row else "") or ""
        except Exception:
            content = ""
        b["content_html"] = content
        b["_lazy_body"] = False
        return content

    def clean_rich_html(self, raw_html: str, handle: Optional[str] = None) -> str:
        if not raw_html:
            return ""
        trimmed = re.sub(r"^(?:\s*</(?:p|div|span|br)>\s*)+", "", raw_html, flags=re.I)
        soup = BeautifulSoup(f'<div id="__pmb_root__">{trimmed}</div>', "lxml")
        root_div = soup.find("div", id="__pmb_root__") or soup.body or soup
        for sc in list(root_div.find_all("script")):
            sc.decompose()
        for img in root_div.find_all("img"):
            for attr in ("src", "data-src"):
                if img.get(attr):
                    img[attr] = self.resolve_image_url(img[attr], handle)
            if img.get("data-src") and (not img.get("src") or "no-image" in img.get("src", "")):
                img["src"] = img["data-src"]
            img["loading"] = "lazy"
        for node in list(root_div.descendants):
            if isinstance(node, (Comment, Doctype)):
                continue
            if isinstance(node, NavigableString):
                old = str(node)
                new = rebrand_text(old)
                if new != old:
                    node.replace_with(new)
        return "".join(str(c) for c in root_div.contents).strip()

    def reload(self, wait: bool = False) -> None:
        """Refresh the in-memory storefront cache.

        On remote Turso running locally, the refresh costs several round trips, so after the first
        load it runs in a coalesced background thread (many quick saves -> one reload) and the Admin
        request returns immediately. On Vercel (serverless freezes background threads) and on local
        SQLite it stays synchronous.
        """
        from cms.db import IS_VERCEL

        if wait or not USE_TURSO or IS_VERCEL or self.version == 0:
            self._reload_now()
            return
        with self._bg_lock:
            if self._bg_running:
                self._bg_pending = True
                return
            self._bg_running = True

        def _worker() -> None:
            while True:
                try:
                    self._reload_now()
                except Exception as exc:  # keep serving the previous cache on failure
                    print(f"[store] background reload failed: {exc}", flush=True)
                with self._bg_lock:
                    if self._bg_pending:
                        self._bg_pending = False
                        continue
                    self._bg_running = False
                    return

        threading.Thread(target=_worker, name="store-reload", daemon=True).start()

    def _reload_now(self) -> None:
        """Reload all published storefront indices atomically from SQLite."""
        with self._lock:
            with db_session() as conn:
                # 1. Site settings
                settings = {k: v[0] for k, v in DEFAULT_SITE_SETTINGS.items()}
                for r in conn.execute("SELECT key, value_json FROM site_settings").fetchall():
                    settings[r["key"]] = parse_json_col(r["value_json"], r["value_json"])
                self.site_settings = settings

                # 2. Theme
                theme_row = conn.execute(
                    "SELECT settings_json, draft_settings_json FROM theme_settings WHERE is_active = 1 LIMIT 1"
                ).fetchone()
                if theme_row:
                    pub = {**DEFAULT_THEME_SETTINGS, **parse_json_col(theme_row["settings_json"], {})}
                    drf = {**pub, **parse_json_col(theme_row["draft_settings_json"], {})} if theme_row["draft_settings_json"] else dict(pub)
                    self.theme_published = pub
                    self.theme_draft = drf
                else:
                    self.theme_published = dict(DEFAULT_THEME_SETTINGS)
                    self.theme_draft = dict(DEFAULT_THEME_SETTINGS)

                # 3. Menus
                menus: dict[str, list[Any]] = {}
                for r in conn.execute("SELECT code, items_json FROM menus").fetchall():
                    menus[r["code"]] = parse_json_col(r["items_json"], [])
                self.menus = menus

                # 4. Banners, Videos, Showrooms, Sections
                self.banners = rows_to_list(
                    conn.execute("SELECT * FROM banners WHERE is_active = 1 ORDER BY sort_order ASC, id ASC").fetchall()
                )
                self.videos = rows_to_list(
                    conn.execute("SELECT * FROM videos WHERE is_active = 1 ORDER BY is_featured DESC, sort_order ASC, id ASC").fetchall()
                )
                self.showrooms = rows_to_list(
                    conn.execute("SELECT * FROM showrooms WHERE is_visible = 1 ORDER BY sort_order ASC, id ASC").fetchall()
                )
                self.sections = rows_to_list(
                    conn.execute("SELECT * FROM sections WHERE page_key = 'home' ORDER BY sort_order ASC, id ASC").fetchall()
                )

                # 5. Brands
                brands = rows_to_list(
                    conn.execute("SELECT * FROM brands WHERE is_visible = 1 ORDER BY sort_order ASC, name ASC").fetchall()
                )
                self.brands = brands
                self.brands_by_id = {b["id"]: b for b in brands}
                self.brands_by_slug = {b["slug"]: b for b in brands}

                # 6. Collections
                cols = rows_to_list(
                    conn.execute(
                        "SELECT * FROM collections WHERE is_deleted = 0 AND is_visible = 1 ORDER BY sort_order ASC, id ASC"
                    ).fetchall()
                )
                self.collections = cols
                self.collections_by_handle = {c["handle"]: c for c in cols}
                self.collections_by_id = {c["id"]: c for c in cols}

                # Explicit product_collections links
                manual_col_products: dict[int, list[int]] = {}
                product_col_ids: dict[int, set[int]] = {}
                for r in conn.execute("SELECT product_id, collection_id FROM product_collections ORDER BY position ASC").fetchall():
                    manual_col_products.setdefault(r["collection_id"], []).append(r["product_id"])
                    product_col_ids.setdefault(r["product_id"], set()).add(r["collection_id"])
                self.manual_col_products = manual_col_products
                self.product_col_ids = product_col_ids

                # 7. Active Promotions
                self.promotions = rows_to_list(
                    conn.execute(
                        "SELECT * FROM promotions WHERE is_active = 1 ORDER BY priority ASC, id ASC"
                    ).fetchall()
                )

                # 8. Redirects
                self.redirects = {
                    r["source_path"]: (r["target_path"], int(r["status_code"] or 301))
                    for r in conn.execute("SELECT source_path, target_path, status_code FROM redirects").fetchall()
                }

                # 9. Published Products + Variants (defer heavy body_html when running on remote Turso)
                prod_cols = (
                    "id, handle, title, model, sku, vendor, brand_id, product_type, primary_collection_id, "
                    "condition, short_description, specs_json, origin, color, dimensions, weight, warranty, "
                    "featured_image, images_json, video_url, tags_json, options_json, price_vnd, "
                    "compare_at_price_vnd, sale_price_vnd, cost_price_vnd, is_contact_price, is_featured, "
                    "status, is_deleted, seo_title, seo_description, canonical_url, og_title, og_description, "
                    "og_image, noindex, sort_order, created_at, updated_at"
                    if USE_TURSO
                    else "*"
                )
                prod_rows = rows_to_list(
                    conn.execute(
                        f"SELECT {prod_cols} FROM products WHERE is_deleted = 0 AND status = 'published' ORDER BY sort_order ASC, id DESC"
                    ).fetchall()
                )
                if USE_TURSO:
                    for _pr in prod_rows:
                        _pr["body_html"] = ""
                        _pr["_lazy_body"] = True
                var_rows = rows_to_list(
                    conn.execute("SELECT * FROM product_variants ORDER BY product_id ASC, position ASC, id ASC").fetchall()
                )
                vars_by_pid: dict[int, list[dict[str, Any]]] = {}
                for vr in var_rows:
                    vars_by_pid.setdefault(vr["product_id"], []).append(vr)

                prods_out: list[dict[str, Any]] = []
                by_handle: dict[str, dict[str, Any]] = {}
                by_id: dict[int, dict[str, Any]] = {}
                v_by_id: dict[int, tuple[dict[str, Any], dict[str, Any]]] = {}

                for idx, p in enumerate(prod_rows):
                    pid = int(p["id"])
                    p["_order"] = idx
                    imgs = parse_json_col(p.get("images_json"), [])
                    if not imgs and p.get("featured_image"):
                        imgs = [p["featured_image"]]
                    if not imgs:
                        imgs = ["/assets/images/no-image.png"]
                    imgs = [self.resolve_image_url(u, p.get("handle")) for u in imgs]
                    p["_local_images"] = imgs
                    p["_featured_image"] = self.resolve_image_url(p.get("featured_image"), p.get("handle")) if p.get("featured_image") else imgs[0]
                    tags_list = parse_json_col(p.get("tags_json"), [])
                    p["_tags_list"] = tags_list
                    p["_specs"] = parse_json_col(p.get("specs_json"), {})
                    p["options"] = parse_json_col(p.get("options_json"), [])
                    p["_video_url"] = p.get("video_url") or ""

                    pvars = vars_by_pid.get(pid, [])
                    # Build Haravan-compatible variant dicts with live effective price
                    formatted_vars = []
                    for v in pvars:
                        base_v_price = 0 if p.get("is_contact_price") else int(v.get("price_vnd") or 0)
                        sale_v_price = int(v.get("sale_price_vnd") or 0)
                        eff_v_price = sale_v_price if (0 < sale_v_price < base_v_price) else base_v_price
                        cmp_v_price = max(int(v.get("compare_at_price_vnd") or 0), base_v_price if (0 < sale_v_price < base_v_price) else 0)
                        v_dict = {
                            "id": int(v["id"]),
                            "title": v.get("title") or "Default Title",
                            "sku": v.get("sku") or "",
                            "barcode": v.get("barcode") or "",
                            "option1": v.get("option1") or v.get("title") or "Default Title",
                            "option2": v.get("option2") or "",
                            "option3": v.get("option3") or "",
                            "color": v.get("color") or "",
                            "condition": v.get("condition") or p.get("condition") or "unspecified",
                            "price": str(eff_v_price),
                            "price_vnd": eff_v_price,
                            "base_price_vnd": base_v_price,
                            "compare_at_price": str(cmp_v_price) if cmp_v_price > eff_v_price else "",
                            "compare_at_price_vnd": cmp_v_price,
                            "inventory_quantity": v.get("inventory_quantity"),
                            "inventory_status": v.get("inventory_status") or "untracked",
                            "available": bool(v.get("available", 1)) and v.get("inventory_status") != "out_of_stock",
                            "featured_image": {"src": v["featured_image"]} if v.get("featured_image") else None,
                        }
                        formatted_vars.append(v_dict)

                    if not formatted_vars:
                        base_p = 0 if p.get("is_contact_price") else int(p.get("price_vnd") or 0)
                        formatted_vars.append(
                            {
                                "id": pid * 10 + 1,
                                "title": "Default Title",
                                "sku": p.get("sku") or "",
                                "option1": "Default Title",
                                "option2": "",
                                "option3": "",
                                "price": str(base_p),
                                "price_vnd": base_p,
                                "base_price_vnd": base_p,
                                "compare_at_price": str(int(p.get("compare_at_price_vnd") or 0)),
                                "compare_at_price_vnd": int(p.get("compare_at_price_vnd") or 0),
                                "inventory_quantity": None,
                                "inventory_status": "untracked",
                                "available": True,
                                "featured_image": None,
                            }
                        )

                    p["variants"] = formatted_vars
                    v0 = formatted_vars[0]
                    base_price = 0 if p.get("is_contact_price") else int(p.get("price_vnd") or v0["base_price_vnd"])
                    sale_price = int(p.get("sale_price_vnd") or 0)
                    eff_price = sale_price if (0 < sale_price < base_price) else base_price
                    cmp_price = max(int(p.get("compare_at_price_vnd") or 0), base_price if (0 < sale_price < base_price) else 0)

                    # Apply automatic non-coupon promotions right into effective price!
                    promo_price, promo_label = self._compute_auto_promo_price(p, eff_price)
                    if 0 < promo_price < eff_price:
                        cmp_price = max(cmp_price, eff_price)
                        eff_price = promo_price
                        p["_promo_badge"] = promo_label
                        # Also reflect automatic promo on variant prices proportionally
                        for vd in formatted_vars:
                            if vd["price_vnd"] > 0:
                                vp, _ = self._compute_auto_promo_price(p, vd["price_vnd"])
                                if 0 < vp < vd["price_vnd"]:
                                    vd["compare_at_price_vnd"] = max(vd["compare_at_price_vnd"], vd["price_vnd"])
                                    vd["compare_at_price"] = str(vd["compare_at_price_vnd"])
                                    vd["price_vnd"] = vp
                                    vd["price"] = str(vp)
                    else:
                        p["_promo_badge"] = promo_label  # e.g. gift promo text

                    p["_price_vnd"] = eff_price
                    p["_compare_vnd"] = cmp_price if cmp_price > eff_price else 0
                    p["_sku"] = (p.get("sku") or v0.get("sku") or "").strip()
                    p["available"] = any(v["available"] for v in formatted_vars)

                    p["_norm_title"] = norm_key(p["title"])
                    p["_norm_handle"] = norm_key(p.get("handle") or "")
                    p["_norm_vendor"] = norm_key(p.get("vendor") or "")
                    p["_norm_type"] = norm_key(p.get("product_type") or "")
                    p["_norm_tags"] = norm_key(" ".join(tags_list))
                    p["_norm_all"] = " ".join(
                        [
                            p["_norm_title"],
                            p["_norm_handle"],
                            p["_norm_vendor"],
                            p["_norm_type"],
                            p["_norm_tags"],
                            p["_sku"].lower(),
                            (p.get("model") or "").lower(),
                        ]
                    )

                    prods_out.append(p)
                    by_handle[p["handle"]] = p
                    by_id[pid] = p
                    for vd in formatted_vars:
                        v_by_id[int(vd["id"])] = (p, vd)

                self.products = prods_out
                self.products_by_handle = by_handle
                self.products_by_id = by_id
                self.variants_by_id = v_by_id

                # 10. Published Articles (including scheduled articles whose time has passed)
                now_iso = utc_now_iso()
                art_cols = (
                    "id, slug, category, title, author, excerpt, featured_image, images_json, "
                    "related_product_ids_json, status, published_at, scheduled_at, is_deleted, "
                    "seo_title, seo_description, canonical_url, og_title, og_description, og_image, "
                    "noindex, created_at, updated_at"
                    if USE_TURSO
                    else "*"
                )
                art_rows = rows_to_list(
                    conn.execute(
                        f"""
                        SELECT {art_cols} FROM articles
                        WHERE is_deleted = 0
                          AND (status = 'published' OR (status = 'scheduled' AND scheduled_at IS NOT NULL AND scheduled_at <= ?))
                        ORDER BY id ASC
                        """,
                        (now_iso,),
                    ).fetchall()
                )
                if USE_TURSO:
                    for _ar in art_rows:
                        _ar["content_html"] = ""
                        _ar["_lazy_body"] = True
                blogs_by_slug: dict[str, dict[str, Any]] = {}
                blogs_by_cat_slug: dict[tuple[str, str], dict[str, Any]] = {}
                blogs_by_cat: dict[str, list[dict[str, Any]]] = {}
                for b in art_rows:
                    b["images"] = parse_json_col(b.get("images_json"), [])
                    if b.get("featured_image") and b["featured_image"] not in b["images"]:
                        b["images"] = [b["featured_image"]] + b["images"]
                    b["related_product_ids"] = parse_json_col(b.get("related_product_ids_json"), [])
                    b["_norm_title"] = norm_key(b.get("title") or "")
                    b["_norm_excerpt"] = norm_key(b.get("excerpt") or "")
                    slug = b["slug"]
                    cat = b.get("category") or "news"
                    blogs_by_slug.setdefault(slug, b)
                    blogs_by_cat_slug[(cat, slug)] = b
                    blogs_by_cat.setdefault(cat, []).append(b)
                self.blogs = art_rows
                self.blogs_by_slug = blogs_by_slug
                self.blogs_by_cat_slug = blogs_by_cat_slug
                self.blogs_by_category = blogs_by_cat

                # 11. Published Pages
                page_rows = rows_to_list(
                    conn.execute(
                        "SELECT * FROM pages WHERE is_deleted = 0 AND status = 'published' ORDER BY id ASC"
                    ).fetchall()
                )
                self.pages = page_rows
                self.pages_by_slug = {pg["slug"]: pg for pg in page_rows}

                self.version += 1

    # -----------------------------------------------------------------------
    # Promotions Engine (Real Pricing + Cart + Stacking Rules)
    # -----------------------------------------------------------------------
    def _is_promo_in_window(self, promo: dict[str, Any]) -> bool:
        if not promo.get("is_active"):
            return False
        now = utc_now_iso()
        if promo.get("start_at") and str(promo["start_at"]) > now:
            return False
        if promo.get("end_at") and str(promo["end_at"]) < now:
            return False
        if promo.get("usage_limit") is not None and int(promo.get("usage_count") or 0) >= int(promo["usage_limit"]):
            return False
        return True

    def _promo_applies_to_product(self, promo: dict[str, Any], p: dict[str, Any]) -> bool:
        scope = (promo.get("scope_type") or "all").lower()
        if scope == "all":
            return True
        scope_ids = parse_json_col(promo.get("scope_ids_json"), [])
        if not scope_ids:
            return False
        if scope == "product":
            return p["id"] in scope_ids or str(p["id"]) in [str(x) for x in scope_ids]
        if scope == "brand":
            return p.get("brand_id") in scope_ids or (p.get("vendor") or "").lower() in [str(x).lower() for x in scope_ids]
        if scope == "collection":
            p_cols = self.product_col_ids.get(p["id"], set())
            if p.get("primary_collection_id"):
                p_cols = p_cols | {int(p["primary_collection_id"])}
            for cid in scope_ids:
                try:
                    cid_int = int(cid)
                    if cid_int in p_cols:
                        return True
                    col = self.collections_by_id.get(cid_int)
                    if col and self._matches_smart_collection_single(col["handle"], p):
                        return True
                except Exception:
                    continue
        return False

    def _compute_auto_promo_price(self, p: dict[str, Any], base_price: int) -> tuple[int, str]:
        """Apply automatic (non-coupon) promotions ordered by priority. Non-stackable stops after best/first match."""
        if base_price <= 0:
            return base_price, ""
        current = base_price
        labels: list[str] = []
        for promo in self.promotions:
            if promo.get("code"):  # Coupon codes apply at cart/checkout, not automatic listing price
                continue
            if not self._is_promo_in_window(promo):
                continue
            if not self._promo_applies_to_product(promo, p):
                continue
            ptype = promo.get("promo_type")
            val = int(promo.get("value") or 0)
            if ptype == "gift":
                if promo.get("gift_text"):
                    labels.append(promo["gift_text"])
                continue
            disc = 0
            if ptype == "percent" and val > 0:
                disc = int(round(current * min(val, 95) / 100.0))
            elif ptype == "fixed" and val > 0:
                disc = val
            max_d = int(promo.get("max_discount_vnd") or 0)
            if max_d > 0 and disc > max_d:
                disc = max_d
            if disc > 0:
                current = max(1000, current - disc)
                labels.append(promo["name"])
                if not promo.get("stackable"):
                    break
        return current, " · ".join(labels[:2])

    def evaluate_coupon(self, code: str, cart_items: list[dict[str, Any]]) -> dict[str, Any]:
        """Validate & calculate coupon discount for a cart. Returns {valid, discount_vnd, message, promo_id, gift_text}."""
        c = (code or "").strip().upper()
        if not c:
            return {"valid": False, "discount_vnd": 0, "message": "", "promo_id": None, "gift_text": ""}
        promo = next((pr for pr in self.promotions if (pr.get("code") or "").strip().upper() == c), None)
        if not promo or not self._is_promo_in_window(promo):
            return {"valid": False, "discount_vnd": 0, "message": "Mã giảm giá không tồn tại hoặc đã hết hạn.", "promo_id": None, "gift_text": ""}

        subtotal = sum(int(it["unit_price_vnd"]) * int(it["quantity"]) for it in cart_items)
        min_order = int(promo.get("min_order_vnd") or 0)
        if subtotal < min_order:
            return {
                "valid": False,
                "discount_vnd": 0,
                "message": f"Đơn hàng tối thiểu {format_vnd(min_order)} mới áp dụng được mã {c}.",
                "promo_id": None,
                "gift_text": "",
            }

        eligible_total = 0
        for it in cart_items:
            p = self.products_by_id.get(int(it["product_id"]))
            if p and self._promo_applies_to_product(promo, p):
                eligible_total += int(it["unit_price_vnd"]) * int(it["quantity"])
        if eligible_total <= 0:
            return {
                "valid": False,
                "discount_vnd": 0,
                "message": f"Mã {c} không áp dụng cho sản phẩm trong giỏ hàng hiện tại.",
                "promo_id": None,
                "gift_text": "",
            }

        ptype = promo.get("promo_type")
        val = int(promo.get("value") or 0)
        disc = 0
        if ptype == "percent":
            disc = int(round(eligible_total * min(val, 95) / 100.0))
        elif ptype == "fixed":
            disc = min(val, eligible_total)
        max_d = int(promo.get("max_discount_vnd") or 0)
        if max_d > 0 and disc > max_d:
            disc = max_d

        gift = promo.get("gift_text") or ""
        msg = f"Đã áp dụng mã {c}: {promo['name']}"
        if disc > 0:
            msg += f" (-{format_vnd(disc)})"
        if gift:
            msg += f" · Quà tặng: {gift}"
        return {
            "valid": True,
            "discount_vnd": disc,
            "message": msg,
            "promo_id": promo["id"],
            "promo_name": promo["name"],
            "gift_text": gift,
        }

    # -----------------------------------------------------------------------
    # Dynamic Banner, Section & Theme Helpers
    # -----------------------------------------------------------------------
    def get_active_hero_banners(self) -> list[dict[str, Any]]:
        now = utc_now_iso()
        out = []
        for b in self.banners:
            if b.get("placement") != "hero":
                continue
            if b.get("start_at") and str(b["start_at"]) > now:
                continue
            if b.get("end_at") and str(b["end_at"]) < now:
                continue
            out.append(b)
        return out

    def get_homepage_sections(self, draft: bool = False) -> list[dict[str, Any]]:
        out = []
        for s in self.sections:
            vis = s["draft_is_visible"] if (draft and s.get("draft_is_visible") is not None) else s["is_visible"]
            if not vis:
                continue
            order = s["draft_sort_order"] if (draft and s.get("draft_sort_order") is not None) else s["sort_order"]
            cfg_raw = s["draft_settings_json"] if (draft and s.get("draft_settings_json")) else s["settings_json"]
            out.append(
                {
                    "id": s["id"],
                    "section_key": s["section_key"],
                    "section_type": s["section_type"],
                    "title": s["title"],
                    "sort_order": order,
                    "is_visible": bool(vis),
                    "settings": parse_json_col(cfg_raw, {}),
                }
            )
        out.sort(key=lambda x: (x["sort_order"], x["id"]))
        return out

    def get_theme(self, draft: bool = False) -> dict[str, Any]:
        return self.theme_draft if draft else self.theme_published

    # -----------------------------------------------------------------------
    # Smart + Manual Collection Matcher
    # -----------------------------------------------------------------------
    def _matches_smart_collection_single(self, handle: str, p: dict[str, Any]) -> bool:
        h = handle.lower().strip()
        nt = p["_norm_type"]
        nv = p["_norm_vendor"]
        na = p["_norm_all"]
        ntitle = p["_norm_title"]
        nh = p["_norm_handle"]
        pr = p["_price_vnd"]

        if h in ("all", "frontpage"):
            return True
        if h == "onsale":
            return p["_compare_vnd"] > pr > 0
        if h == "dan-piano":
            return nt in ("upright piano", "dan upright piano", "grand piano", "dan grand piano", "dan piano dien")
        if h == "dan-piano-co":
            return nt in ("upright piano", "dan upright piano", "grand piano", "dan grand piano")
        if h == "dan-upright-piano":
            return nt in ("upright piano", "dan upright piano")
        if h == "dan-grand-piano":
            return nt in ("grand piano", "dan grand piano")
        if h == "dan-piano-dien":
            return nt == "dan piano dien"
        if h in ("piano-dien-moi-1", "piano-dien-moi"):
            return nt == "dan piano dien" and ("new" in ntitle.split() or "new" in nh.split() or "moi" in p["_norm_tags"].split())
        if h == "piano-dien-cu":
            return nt == "dan piano dien" and not ("new" in ntitle.split() or "new" in nh.split())
        if h == "dan-guitar":
            return "guitar" in nt and "amply" not in nt and "day" not in nt and "may len day" not in nt
        return False

    def get_products_for_collection(self, handle: str) -> list[dict[str, Any]]:
        h = handle.lower().strip()
        prods = self.products
        col = self.collections_by_handle.get(handle) or self.collections_by_handle.get(h)

        # Collect explicitly assigned products first (manual/hybrid collections)
        explicit_prods: list[dict[str, Any]] = []
        explicit_ids: set[int] = set()
        if col:
            cid = col["id"]
            for pid in self.manual_col_products.get(cid, []):
                if pid in self.products_by_id and pid not in explicit_ids:
                    explicit_prods.append(self.products_by_id[pid])
                    explicit_ids.add(pid)
            for p in prods:
                if p.get("primary_collection_id") == cid and p["id"] not in explicit_ids:
                    explicit_prods.append(p)
                    explicit_ids.add(p["id"])
            if col.get("rule_type") == "manual":
                return explicit_prods

            # Custom JSON smart rule (e.g., created in Admin with vendor/type/keyword/price criteria)
            rules = parse_json_col(col.get("rules_json"), {})
            if any(k in rules for k in ("vendor", "product_type", "keyword", "min_price", "max_price")):
                matched = list(prods)
                if rules.get("vendor"):
                    vk = norm_key(rules["vendor"])
                    matched = [p for p in matched if vk in p["_norm_vendor"]]
                if rules.get("product_type"):
                    tk = norm_key(rules["product_type"])
                    matched = [p for p in matched if tk in p["_norm_type"]]
                if rules.get("keyword"):
                    kw = norm_key(rules["keyword"])
                    matched = [p for p in matched if kw in p["_norm_all"]]
                if rules.get("min_price"):
                    matched = [p for p in matched if p["_price_vnd"] >= int(rules["min_price"])]
                if rules.get("max_price"):
                    matched = [p for p in matched if 0 < p["_price_vnd"] <= int(rules["max_price"])]
                return explicit_prods + [p for p in matched if p["id"] not in explicit_ids]

        # Standard smart collection matching (preserves 100% of existing 115 handles!)
        smart_matched = self._smart_match_list(h, col)
        if not explicit_prods:
            return smart_matched
        return explicit_prods + [p for p in smart_matched if p["id"] not in explicit_ids]

    def _smart_match_list(self, h: str, col: Optional[dict[str, Any]]) -> list[dict[str, Any]]:
        prods = self.products
        if h in ("all", "frontpage"):
            return list(prods)
        if h in ("hot-products", "san-pham-hot", "dan-piano-dien-moi-ban-chay"):
            featured = [p for p in prods if p.get("is_featured")]
            if "piano-dien" in h:
                cand = [p for p in prods if p["_norm_type"] == "dan piano dien" and "new" in p["_norm_all"]]
                return cand[:24] if cand else prods[:24]
            if featured:
                return featured + [p for p in prods if not p.get("is_featured") and p["_price_vnd"] > 0][: max(0, 24 - len(featured))]
            return [p for p in prods if p["_price_vnd"] > 0][:24]
        if h == "onsale":
            return [p for p in prods if p["_compare_vnd"] > p["_price_vnd"] > 0]
        if h == "dan-piano":
            return [p for p in prods if p["_norm_type"] in ("upright piano", "dan upright piano", "grand piano", "dan grand piano", "dan piano dien")]
        if h == "dan-piano-co":
            return [p for p in prods if p["_norm_type"] in ("upright piano", "dan upright piano", "grand piano", "dan grand piano")]
        if h == "dan-upright-piano":
            return [p for p in prods if p["_norm_type"] in ("upright piano", "dan upright piano")]
        if h == "dan-grand-piano":
            return [p for p in prods if p["_norm_type"] in ("grand piano", "dan grand piano")]
        if h == "dan-piano-dien":
            return [p for p in prods if p["_norm_type"] == "dan piano dien"]
        if h in ("piano-dien-moi-1", "piano-dien-moi"):
            return [
                p for p in prods
                if p["_norm_type"] == "dan piano dien"
                and ("new" in p["_norm_title"].split() or "new" in p["_norm_handle"].split() or "moi" in p["_norm_tags"].split())
            ]
        if h == "piano-dien-cu":
            return [
                p for p in prods
                if p["_norm_type"] == "dan piano dien"
                and not ("new" in p["_norm_title"].split() or "new" in p["_norm_handle"].split())
            ]
        if h.startswith("upright-piano-"):
            sub = h[len("upright-piano-"):]
            ups = [p for p in prods if p["_norm_type"] in ("upright piano", "dan upright piano")]
            if sub == "new":
                matched = [p for p in ups if "new" in p["_norm_title"].split() or "new" in p["_norm_handle"].split() or "moi" in p["_norm_title"].split()]
                return matched if matched else ups[:24]
            if sub == "japan":
                return [p for p in ups if p["_norm_vendor"] in JAPAN_PIANO_VENDORS]
            if sub == "korean":
                return [p for p in ups if p["_norm_vendor"] in KOREA_PIANO_VENDORS]
            if sub == "thuong-hieu-khac":
                main_v = {"yamaha", "kawai", "samick", "youngchang", "young chang", "apollo", "atlas", "diapason", "victor"}
                return [p for p in ups if p["_norm_vendor"] not in main_v]
            v_key = sub.replace("-", " ")
            return [p for p in ups if v_key in p["_norm_vendor"] or v_key in p["_norm_title"]]
        if h.startswith("grand-piano-"):
            sub = h[len("grand-piano-"):]
            grands = [p for p in prods if p["_norm_type"] in ("grand piano", "dan grand piano")]
            if sub == "new":
                matched = [p for p in grands if "new" in p["_norm_title"].split() or "new" in p["_norm_handle"].split() or "moi" in p["_norm_title"].split()]
                return matched if matched else grands[:24]
            if sub == "thuong-hieu-khac":
                main_v = {"yamaha", "kawai", "steinway sons", "steinway", "c bechstein", "bechstein", "bluthner"}
                return [p for p in grands if not any(mv in p["_norm_vendor"] for mv in main_v)]
            if "bl-thner" in sub or "bluthner" in sub:
                return [p for p in grands if "bluthner" in p["_norm_vendor"] or "bluthner" in p["_norm_title"]]
            if "bechstein" in sub:
                return [p for p in grands if "bechstein" in p["_norm_vendor"] or "bechstein" in p["_norm_title"]]
            if "steinway" in sub:
                return [p for p in grands if "steinway" in p["_norm_vendor"] or "steinway" in p["_norm_title"]]
            v_key = sub.replace("-", " ")
            return [p for p in grands if v_key in p["_norm_vendor"] or v_key in p["_norm_title"]]
        if h.startswith("piano-dien-"):
            sub = h[len("piano-dien-"):].replace("krog", "korg")
            digs = [p for p in prods if p["_norm_type"] == "dan piano dien"]
            if sub == "gia-re":
                return [p for p in digs if 0 < p["_price_vnd"] <= 12000000]
            if sub == "gia-co":
                return [p for p in digs if any(k in p["_norm_all"] for k in ("dup", "nu1", "avantgrand", "hybrid", "gp", "lx", "clp"))]
            if sub == "xach-tay-moi":
                return [p for p in digs if "new" in p["_norm_all"] and any(k in p["_norm_all"] for k in ("fp", "p 45", "p 125", "p 145", "p 225", "px s", "es", "b2", "nek", "bm"))]
            is_new = sub.endswith("-moi")
            brand = sub[:-4].replace("-", " ") if is_new else sub.replace("-", " ")
            matched = [p for p in digs if brand in p["_norm_vendor"] or brand in p["_norm_title"]]
            if is_new:
                new_only = [p for p in matched if "new" in p["_norm_title"].split() or "new" in p["_norm_handle"].split()]
                return new_only if new_only else matched
            return matched
        if h.startswith("yamaha-"):
            ser = h[len("yamaha-"):].replace("series-", "").replace("-", " ")
            return [
                p for p in prods
                if "yamaha" in p["_norm_vendor"]
                and (f" {ser}" in f" {p['_norm_title']}" or ser in p["_norm_handle"].split())
            ]
        if h == "dan-guitar":
            return [p for p in prods if "guitar" in p["_norm_type"] and "amply" not in p["_norm_type"] and "day" not in p["_norm_type"] and "may len day" not in p["_norm_type"]]
        if h.startswith("guitar-"):
            sub = h[len("guitar-"):].replace("-", " ")
            guitars = [p for p in prods if "guitar" in p["_norm_all"] and "amply" not in p["_norm_type"] and "may len day" not in p["_norm_type"]]
            if sub == "cho nguoi moi":
                return [p for p in guitars if 0 < p["_price_vnd"] <= 3500000][:40] or guitars[:38]
            if sub == "secondhand":
                return [p for p in guitars if any(k in p["_norm_all"] for k in ("cu", "secondhand", "nhat", "japan"))][:40] or guitars[:38]
            return [p for p in guitars if sub in p["_norm_all"]]
        if h == "dan-ukulele":
            return [p for p in prods if "ukulele" in p["_norm_type"] or "ukulele" in p["_norm_title"]]
        if h in ("dan-organ", "keyboard"):
            return [p for p in prods if any(k in p["_norm_type"] for k in ("organ", "keyboard", "electone")) and "chan" not in p["_norm_type"] and "bao" not in p["_norm_type"]]
        if h.startswith("organ-"):
            sub = h[len("organ-"):].replace("krog", "korg").replace("-", " ")
            orgs = [p for p in prods if any(k in p["_norm_all"] for k in ("organ", "keyboard", "electone"))]
            if sub == "nha tho":
                return [p for p in orgs if any(k in p["_norm_all"] for k in ("electone", "el", "els", "nha tho"))]
            return [p for p in orgs if sub in p["_norm_all"]]
        if h == "trong-dien-tu":
            return [p for p in prods if "trong" in p["_norm_type"] and "amply" not in p["_norm_type"]]
        if h == "nhac-cu-bo-hoi":
            return [p for p in prods if any(k in p["_norm_type"] for k in ("ken", "sao", "flute", "harmonica"))]
        if h == "amply":
            return [p for p in prods if "amply" in p["_norm_type"]]
        if h == "effects":
            return [p for p in prods if "effect" in p["_norm_type"]]
        if h in ("phu-kien", "phu-kien-piano-organ", "phu-kien-piano", "phu-kien-organ", "phu-kien-guitar"):
            acc_types = {
                "ghe dan piano", "khan phu", "ong say dan", "may dap nhip", "thuy luc", "bluetooth midi",
                "tai nghe", "chan dan organ", "bao dan organ", "day dan guitar", "may len day guitar",
                "amply guitar acoustic", "amply guitar dien", "amply guitar bass", "amply trong dien",
                "effects", "multi effects", "integrated effects", "khac",
            }
            accs = [p for p in prods if p["_norm_type"] in acc_types or "phu kien" in p["_norm_all"]]
            if "guitar" in h:
                return [p for p in accs if "guitar" in p["_norm_all"] or "day" in p["_norm_type"] or "capo" in p["_norm_all"]]
            if "piano" in h or "organ" in h:
                return [p for p in accs if any(k in p["_norm_all"] for k in ("piano", "organ", "ghe", "khan", "ong say", "thuy luc", "midi", "dap nhip"))]
            return accs
        if h == "nhac-cu-khac":
            return [p for p in prods if p["_norm_type"] not in ("upright piano", "dan upright piano", "grand piano", "dan grand piano", "dan piano dien")]

        query_norm = norm_key(col["title"] if col else h.replace("-", " "))
        exact_type = [p for p in prods if p["_norm_type"] == query_norm]
        if exact_type:
            return exact_type
        tokens = [t for t in query_norm.split() if len(t) > 1 and t not in ("dan", "moi")]
        if not tokens:
            return []
        return [p for p in prods if all(t in p["_norm_all"] for t in tokens)]

    def build_sitemap_xml(self, base_url: str = "http://localhost:3000") -> str:
        base = base_url.rstrip("/")
        urls = [f"{base}/"]
        for c in self.collections:
            if not c.get("noindex"):
                urls.append(f"{base}/collections/{c['handle']}")
        for p in self.products:
            if not p.get("noindex"):
                urls.append(f"{base}/products/{p['handle']}")
        for pg in self.pages:
            if not pg.get("noindex"):
                urls.append(f"{base}/pages/{pg['slug']}")
        for b in self.blogs:
            if not b.get("noindex"):
                urls.append(f"{base}/blogs/{b['category']}/{b['slug']}")
        nodes = "".join(f"<url><loc>{html.escape(u)}</loc></url>" for u in urls)
        return f'<?xml version="1.0" encoding="UTF-8"?><urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">{nodes}</urlset>'


# Singleton shared across storefront & admin routers
cms_store = StoreBridge()
