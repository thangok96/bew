"""
Admin Catalog Router:
- Full Products CRUD, Duplicate, Soft-Delete/Restore, Quick Inline Edit
- Price Manager (Preview -> Confirm -> Apply -> History -> Batch Undo)
- Bulk Editor & CSV/XLSX Preview + Commit + Export
- Hierarchical Collections Tree (Drag-Drop Reorder, Safe Delete w/ Move)
- Brands CRUD & Product Assignment
- Inventory & Variants Management + Stock Adjustment Logs
- Instrument-Specific Product Attributes
"""

from __future__ import annotations

import csv
import io
import json
import math
import uuid
from typing import Any, Optional

import openpyxl
from fastapi import APIRouter, File, HTTPException, Query, Request, UploadFile
from fastapi.responses import StreamingResponse
from pydantic import BaseModel, Field

from cms.backup_service import create_backup
from cms.db import db_session, parse_json_col, row_to_dict, rows_to_list, utc_now_iso
from cms.migrate_data import slugify
from cms.security import get_client_ip, log_audit, require_admin, sanitize_html, save_revision
from cms.store_bridge import cms_store

router = APIRouter(prefix="/api/admin", tags=["admin-catalog"])


def _next_id(conn, table: str, floor: int = 2000000000) -> int:
    row = conn.execute(f"SELECT MAX(id) AS mx FROM {table}").fetchone()
    mx = int(row["mx"] or 0) if row else 0
    return max(mx + 1, floor)


def _unique_handle(conn, table: str, col: str, base_text: str, exclude_id: Optional[int] = None) -> str:
    base = slugify(base_text)
    cand = base
    idx = 2
    while True:
        if exclude_id is not None:
            row = conn.execute(f"SELECT id FROM {table} WHERE {col} = ? AND id != ?", (cand, exclude_id)).fetchone()
        else:
            row = conn.execute(f"SELECT id FROM {table} WHERE {col} = ?", (cand,)).fetchone()
        if not row:
            return cand
        cand = f"{base}-{idx}"
        idx += 1


# ---------------------------------------------------------------------------
# PRODUCTS LIST / DETAIL / CREATE / UPDATE / QUICK EDIT / DUPLICATE / DELETE
# ---------------------------------------------------------------------------
@router.get("/products")
async def list_admin_products(
    request: Request,
    q: str = Query(""),
    collection_id: Optional[int] = Query(None),
    vendor: str = Query(""),
    status: str = Query("all"),
    condition: str = Query(""),
    price_min: Optional[int] = Query(None),
    price_max: Optional[int] = Query(None),
    missing_image: bool = Query(False),
    include_deleted: bool = Query(False),
    sort: str = Query("updated_desc"),
    page: int = Query(1, ge=1),
    limit: int = Query(25, ge=1, le=200),
):
    require_admin(request, "products.view")
    where = ["1=1"]
    params: list[Any] = []

    if include_deleted:
        where.append("p.is_deleted = 1")
    else:
        where.append("p.is_deleted = 0")

    if status and status != "all":
        where.append("p.status = ?")
        params.append(status)
    if condition:
        where.append("p.condition = ?")
        params.append(condition)
    if vendor:
        where.append("lower(p.vendor) = lower(?)")
        params.append(vendor.strip())
    if price_min is not None:
        where.append("p.price_vnd >= ?")
        params.append(price_min)
    if price_max is not None:
        where.append("p.price_vnd <= ?")
        params.append(price_max)
    if missing_image:
        where.append("(p.featured_image = '' OR p.featured_image LIKE '%no-image%')")
    if q.strip():
        like = f"%{q.strip()}%"
        where.append("(p.title LIKE ? OR p.sku LIKE ? OR p.model LIKE ? OR p.handle LIKE ? OR p.vendor LIKE ?)")
        params.extend([like, like, like, like, like])

    if collection_id is not None:
        # Match either explicit assignment or smart collection IDs
        with db_session() as conn_c:
            col_row = conn_c.execute("SELECT handle FROM collections WHERE id = ?", (collection_id,)).fetchone()
        if col_row:
            smart_ids = [p["id"] for p in cms_store.get_products_for_collection(col_row["handle"])]
            where.append(
                f"(p.primary_collection_id = ? OR EXISTS (SELECT 1 FROM product_collections pc WHERE pc.product_id = p.id AND pc.collection_id = ?)"
                + (f" OR p.id IN ({','.join(str(int(i)) for i in smart_ids)})" if smart_ids else "")
                + ")"
            )
            params.extend([collection_id, collection_id])

    sort_map = {
        "updated_desc": "p.updated_at DESC, p.id DESC",
        "created_desc": "p.created_at DESC, p.id DESC",
        "title_asc": "p.title ASC",
        "title_desc": "p.title DESC",
        "price_asc": "p.is_contact_price ASC, p.price_vnd ASC",
        "price_desc": "p.price_vnd DESC",
        "sku_asc": "p.sku ASC",
    }
    order_sql = sort_map.get(sort, "p.updated_at DESC, p.id DESC")
    where_sql = " AND ".join(where)

    with db_session() as conn:
        total = conn.execute(f"SELECT COUNT(*) FROM products p WHERE {where_sql}", params).fetchone()[0]
        offset = (page - 1) * limit
        rows = rows_to_list(
            conn.execute(
                f"""
                SELECT p.id, p.handle, p.title, p.model, p.sku, p.vendor, p.brand_id, p.product_type,
                       p.primary_collection_id, p.condition, p.featured_image, p.price_vnd,
                       p.compare_at_price_vnd, p.sale_price_vnd, p.cost_price_vnd, p.is_contact_price,
                       p.is_featured, p.status, p.is_deleted, p.tags_json, p.updated_at,
                       (SELECT COUNT(*) FROM product_variants v WHERE v.product_id = p.id) AS variant_count,
                       (SELECT SUM(v.inventory_quantity) FROM product_variants v WHERE v.product_id = p.id AND v.inventory_quantity IS NOT NULL) AS total_stock,
                       (SELECT GROUP_CONCAT(DISTINCT v.inventory_status) FROM product_variants v WHERE v.product_id = p.id) AS stock_statuses
                FROM products p
                WHERE {where_sql}
                ORDER BY {order_sql}
                LIMIT ? OFFSET ?
                """,
                params + [limit, offset],
            ).fetchall()
        )
        for r in rows:
            r["tags"] = parse_json_col(r.pop("tags_json", "[]"), [])

    return {
        "items": rows,
        "total": total,
        "page": page,
        "limit": limit,
        "total_pages": max(1, math.ceil(total / limit)),
    }


@router.get("/products/{product_id}")
async def get_admin_product(product_id: int, request: Request):
    require_admin(request, "products.view")
    with db_session() as conn:
        row = conn.execute("SELECT * FROM products WHERE id = ?", (product_id,)).fetchone()
        if not row:
            raise HTTPException(status_code=404, detail="Không tìm thấy sản phẩm.")
        p = row_to_dict(row)
        p["images"] = parse_json_col(p.pop("images_json", "[]"), [])
        p["tags"] = parse_json_col(p.pop("tags_json", "[]"), [])
        p["specs"] = parse_json_col(p.pop("specs_json", "{}"), {})
        p["options"] = parse_json_col(p.pop("options_json", "[]"), [])
        p["variants"] = rows_to_list(
            conn.execute("SELECT * FROM product_variants WHERE product_id = ? ORDER BY position ASC, id ASC", (product_id,)).fetchall()
        )
        p["collection_ids"] = [
            r["collection_id"]
            for r in conn.execute("SELECT collection_id FROM product_collections WHERE product_id = ?", (product_id,)).fetchall()
        ]
        p["price_history"] = rows_to_list(
            conn.execute("SELECT * FROM price_history WHERE product_id = ? ORDER BY id DESC LIMIT 20", (product_id,)).fetchall()
        )
        p["revisions"] = rows_to_list(
            conn.execute(
                "SELECT id, summary, username, created_at FROM revisions WHERE entity_type = 'product' AND entity_id = ? ORDER BY id DESC LIMIT 15",
                (str(product_id),),
            ).fetchall()
        )
    return p


class VariantIn(BaseModel):
    id: Optional[int] = None
    title: str = "Default Title"
    sku: str = ""
    barcode: str = ""
    option1: str = ""
    option2: str = ""
    option3: str = ""
    color: str = ""
    condition: str = "unspecified"
    price_vnd: int = 0
    compare_at_price_vnd: int = 0
    sale_price_vnd: int = 0
    cost_price_vnd: Optional[int] = None
    inventory_quantity: Optional[int] = None
    inventory_status: str = "untracked"
    low_stock_threshold: int = 2
    featured_image: str = ""
    available: bool = True


class ProductUpsertBody(BaseModel):
    title: str = Field(..., min_length=1, max_length=250)
    handle: Optional[str] = None
    model: str = ""
    sku: str = ""
    vendor: str = ""
    brand_id: Optional[int] = None
    product_type: str = ""
    primary_collection_id: Optional[int] = None
    collection_ids: list[int] = Field(default_factory=list)
    condition: str = "unspecified"
    short_description: str = ""
    body_html: str = ""
    specs: dict[str, Any] = Field(default_factory=dict)
    origin: str = ""
    color: str = ""
    dimensions: str = ""
    weight: str = ""
    warranty: str = ""
    featured_image: str = ""
    images: list[str] = Field(default_factory=list)
    video_url: str = ""
    tags: list[str] = Field(default_factory=list)
    price_vnd: int = 0
    compare_at_price_vnd: int = 0
    sale_price_vnd: int = 0
    cost_price_vnd: Optional[int] = None
    is_contact_price: bool = False
    is_featured: bool = False
    status: str = "published"
    seo_title: str = ""
    seo_description: str = ""
    canonical_url: str = ""
    og_title: str = ""
    og_description: str = ""
    og_image: str = ""
    noindex: bool = False
    variants: list[VariantIn] = Field(default_factory=list)


@router.post("/products")
async def create_product(body: ProductUpsertBody, request: Request):
    user = require_admin(request, "products.create")
    ip = get_client_ip(request)
    now = utc_now_iso()

    with db_session() as conn:
        pid = _next_id(conn, "products")
        handle = _unique_handle(conn, "products", "handle", body.handle or body.title)
        brand_id = body.brand_id
        vendor = body.vendor.strip()
        if brand_id and not vendor:
            brow = conn.execute("SELECT name FROM brands WHERE id = ?", (brand_id,)).fetchone()
            if brow:
                vendor = brow["name"]
        elif vendor and not brand_id:
            brow = conn.execute("SELECT id FROM brands WHERE lower(name) = lower(?)", (vendor,)).fetchone()
            if brow:
                brand_id = brow["id"]

        imgs = [i.strip() for i in body.images if i and i.strip()]
        feat = body.featured_image.strip() or (imgs[0] if imgs else "/assets/images/no-image.png")
        if feat and feat not in imgs and "no-image" not in feat:
            imgs.insert(0, feat)

        clean_body = sanitize_html(body.body_html)
        clean_short = sanitize_html(body.short_description)

        conn.execute(
            """
            INSERT INTO products (
                id, handle, title, model, sku, vendor, brand_id, product_type, primary_collection_id,
                condition, short_description, body_html, specs_json, origin, color, dimensions, weight, warranty,
                featured_image, images_json, video_url, tags_json, options_json,
                price_vnd, compare_at_price_vnd, sale_price_vnd, cost_price_vnd, is_contact_price,
                is_featured, status, is_deleted, seo_title, seo_description, canonical_url,
                og_title, og_description, og_image, noindex, sort_order, created_at, updated_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, '[]', ?, ?, ?, ?, ?, ?, ?, 0, ?, ?, ?, ?, ?, ?, ?, 0, ?, ?)
            """,
            (
                pid, handle, body.title.strip(), body.model.strip(), body.sku.strip(), vendor, brand_id,
                body.product_type.strip(), body.primary_collection_id, body.condition, clean_short, clean_body,
                json.dumps(body.specs, ensure_ascii=False), body.origin.strip(), body.color.strip(),
                body.dimensions.strip(), body.weight.strip(), body.warranty.strip(),
                feat, json.dumps(imgs, ensure_ascii=False), body.video_url.strip(),
                json.dumps([t.strip() for t in body.tags if t.strip()], ensure_ascii=False),
                max(0, body.price_vnd), max(0, body.compare_at_price_vnd), max(0, body.sale_price_vnd),
                body.cost_price_vnd, 1 if body.is_contact_price else 0, 1 if body.is_featured else 0,
                body.status, body.seo_title.strip() or body.title.strip(), body.seo_description.strip(),
                body.canonical_url.strip(), body.og_title.strip(), body.og_description.strip(),
                body.og_image.strip(), 1 if body.noindex else 0, now, now,
            ),
        )

        # Variants
        vars_in = body.variants or [
            VariantIn(
                title="Default Title",
                sku=body.sku.strip(),
                option1="Default Title",
                color=body.color.strip(),
                condition=body.condition,
                price_vnd=body.price_vnd,
                compare_at_price_vnd=body.compare_at_price_vnd,
                sale_price_vnd=body.sale_price_vnd,
                cost_price_vnd=body.cost_price_vnd,
                featured_image=feat,
            )
        ]
        for idx, v in enumerate(vars_in, start=1):
            vid = _next_id(conn, "product_variants", floor=3000000000)
            conn.execute(
                """
                INSERT INTO product_variants (
                    id, product_id, title, sku, barcode, option1, option2, option3, color, condition,
                    price_vnd, compare_at_price_vnd, sale_price_vnd, cost_price_vnd,
                    inventory_quantity, inventory_status, low_stock_threshold, featured_image, available, position, created_at, updated_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    vid, pid, v.title.strip() or "Default Title", v.sku.strip(), v.barcode.strip(),
                    v.option1.strip() or v.title.strip() or "Default Title", v.option2.strip(), v.option3.strip(),
                    v.color.strip(), v.condition, max(0, v.price_vnd), max(0, v.compare_at_price_vnd),
                    max(0, v.sale_price_vnd), v.cost_price_vnd, v.inventory_quantity, v.inventory_status,
                    v.low_stock_threshold, v.featured_image.strip(), 1 if v.available else 0, idx, now, now,
                ),
            )

        # Collections
        all_cids = set(body.collection_ids)
        if body.primary_collection_id:
            all_cids.add(body.primary_collection_id)
        for pos, cid in enumerate(all_cids):
            conn.execute(
                "INSERT OR IGNORE INTO product_collections (product_id, collection_id, position) VALUES (?, ?, ?)",
                (pid, cid, pos),
            )

        log_audit(conn, user, "product_create", "product", pid, f"Tạo sản phẩm '{body.title.strip()}'", new_value={"handle": handle, "price_vnd": body.price_vnd}, ip=ip)

    cms_store.reload()
    return {"ok": True, "id": pid, "handle": handle}


@router.patch("/products/{product_id}")
async def update_product(product_id: int, body: ProductUpsertBody, request: Request):
    user = require_admin(request, "products.edit")
    ip = get_client_ip(request)
    now = utc_now_iso()

    with db_session() as conn:
        old_row = conn.execute("SELECT * FROM products WHERE id = ?", (product_id,)).fetchone()
        if not old_row:
            raise HTTPException(status_code=404, detail="Không tìm thấy sản phẩm.")
        old_dict = row_to_dict(old_row)
        old_vars = rows_to_list(conn.execute("SELECT * FROM product_variants WHERE product_id = ?", (product_id,)).fetchall())

        # Save full revision snapshot BEFORE modifying
        save_revision(
            conn,
            "product",
            product_id,
            {"product": old_dict, "variants": old_vars},
            f"Cập nhật sản phẩm '{old_dict['title']}'",
            user,
        )

        # Handle slug change -> create 301 redirect automatically to preserve SEO!
        new_handle = old_dict["handle"]
        if body.handle and body.handle.strip() and body.handle.strip() != old_dict["handle"]:
            new_handle = _unique_handle(conn, "products", "handle", body.handle.strip(), exclude_id=product_id)
            if new_handle != old_dict["handle"]:
                conn.execute(
                    "INSERT OR REPLACE INTO redirects (source_path, target_path, status_code, created_at) VALUES (?, ?, 301, ?)",
                    (f"/products/{old_dict['handle']}", f"/products/{new_handle}", now),
                )

        brand_id = body.brand_id
        vendor = body.vendor.strip()
        if brand_id and not vendor:
            brow = conn.execute("SELECT name FROM brands WHERE id = ?", (brand_id,)).fetchone()
            if brow:
                vendor = brow["name"]
        elif vendor and not brand_id:
            brow = conn.execute("SELECT id FROM brands WHERE lower(name) = lower(?)", (vendor,)).fetchone()
            if brow:
                brand_id = brow["id"]

        imgs = [i.strip() for i in body.images if i and i.strip()]
        feat = body.featured_image.strip() or (imgs[0] if imgs else "/assets/images/no-image.png")
        if feat and feat not in imgs and "no-image" not in feat:
            imgs.insert(0, feat)

        clean_body = sanitize_html(body.body_html)
        clean_short = sanitize_html(body.short_description)

        conn.execute(
            """
            UPDATE products SET
                handle = ?, title = ?, model = ?, sku = ?, vendor = ?, brand_id = ?, product_type = ?,
                primary_collection_id = ?, condition = ?, short_description = ?, body_html = ?, specs_json = ?,
                origin = ?, color = ?, dimensions = ?, weight = ?, warranty = ?,
                featured_image = ?, images_json = ?, video_url = ?, tags_json = ?,
                price_vnd = ?, compare_at_price_vnd = ?, sale_price_vnd = ?, cost_price_vnd = ?,
                is_contact_price = ?, is_featured = ?, status = ?,
                seo_title = ?, seo_description = ?, canonical_url = ?,
                og_title = ?, og_description = ?, og_image = ?, noindex = ?, updated_at = ?
            WHERE id = ?
            """,
            (
                new_handle, body.title.strip(), body.model.strip(), body.sku.strip(), vendor, brand_id,
                body.product_type.strip(), body.primary_collection_id, body.condition, clean_short, clean_body,
                json.dumps(body.specs, ensure_ascii=False), body.origin.strip(), body.color.strip(),
                body.dimensions.strip(), body.weight.strip(), body.warranty.strip(),
                feat, json.dumps(imgs, ensure_ascii=False), body.video_url.strip(),
                json.dumps([t.strip() for t in body.tags if t.strip()], ensure_ascii=False),
                max(0, body.price_vnd), max(0, body.compare_at_price_vnd), max(0, body.sale_price_vnd),
                body.cost_price_vnd, 1 if body.is_contact_price else 0, 1 if body.is_featured else 0,
                body.status, body.seo_title.strip(), body.seo_description.strip(), body.canonical_url.strip(),
                body.og_title.strip(), body.og_description.strip(), body.og_image.strip(),
                1 if body.noindex else 0, now, product_id,
            ),
        )

        # Track price history if price changed
        if (
            old_dict["price_vnd"] != max(0, body.price_vnd)
            or old_dict["compare_at_price_vnd"] != max(0, body.compare_at_price_vnd)
            or old_dict["sale_price_vnd"] != max(0, body.sale_price_vnd)
            or bool(old_dict["is_contact_price"]) != bool(body.is_contact_price)
        ):
            conn.execute(
                """
                INSERT INTO price_history (
                    batch_id, product_id, old_price_vnd, new_price_vnd, old_compare_vnd, new_compare_vnd,
                    old_sale_vnd, new_sale_vnd, old_is_contact, new_is_contact, reason, user_id, username, created_at
                ) VALUES ('', ?, ?, ?, ?, ?, ?, ?, ?, ?, 'Chỉnh sửa sản phẩm', ?, ?, ?)
                """,
                (
                    product_id, old_dict["price_vnd"], max(0, body.price_vnd),
                    old_dict["compare_at_price_vnd"], max(0, body.compare_at_price_vnd),
                    old_dict["sale_price_vnd"], max(0, body.sale_price_vnd),
                    old_dict["is_contact_price"], 1 if body.is_contact_price else 0,
                    user["id"], user["username"], now,
                ),
            )

        # Sync variants preserving existing variant IDs!
        if body.variants:
            keep_ids = []
            for idx, v in enumerate(body.variants, start=1):
                if v.id and conn.execute("SELECT id FROM product_variants WHERE id = ? AND product_id = ?", (v.id, product_id)).fetchone():
                    conn.execute(
                        """
                        UPDATE product_variants SET
                            title = ?, sku = ?, barcode = ?, option1 = ?, option2 = ?, option3 = ?,
                            color = ?, condition = ?, price_vnd = ?, compare_at_price_vnd = ?,
                            sale_price_vnd = ?, cost_price_vnd = ?, inventory_quantity = ?,
                            inventory_status = ?, low_stock_threshold = ?, featured_image = ?,
                            available = ?, position = ?, updated_at = ?
                        WHERE id = ?
                        """,
                        (
                            v.title.strip() or "Default Title", v.sku.strip(), v.barcode.strip(),
                            v.option1.strip() or v.title.strip() or "Default Title", v.option2.strip(), v.option3.strip(),
                            v.color.strip(), v.condition, max(0, v.price_vnd), max(0, v.compare_at_price_vnd),
                            max(0, v.sale_price_vnd), v.cost_price_vnd, v.inventory_quantity,
                            v.inventory_status, v.low_stock_threshold, v.featured_image.strip(),
                            1 if v.available else 0, idx, now, v.id,
                        ),
                    )
                    keep_ids.append(v.id)
                else:
                    vid = _next_id(conn, "product_variants", floor=3000000000)
                    conn.execute(
                        """
                        INSERT INTO product_variants (
                            id, product_id, title, sku, barcode, option1, option2, option3, color, condition,
                            price_vnd, compare_at_price_vnd, sale_price_vnd, cost_price_vnd,
                            inventory_quantity, inventory_status, low_stock_threshold, featured_image, available, position, created_at, updated_at
                        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                        """,
                        (
                            vid, product_id, v.title.strip() or "Default Title", v.sku.strip(), v.barcode.strip(),
                            v.option1.strip() or v.title.strip() or "Default Title", v.option2.strip(), v.option3.strip(),
                            v.color.strip(), v.condition, max(0, v.price_vnd), max(0, v.compare_at_price_vnd),
                            max(0, v.sale_price_vnd), v.cost_price_vnd, v.inventory_quantity, v.inventory_status,
                            v.low_stock_threshold, v.featured_image.strip(), 1 if v.available else 0, idx, now, now,
                        ),
                    )
                    keep_ids.append(vid)
            if keep_ids:
                placeholders = ",".join("?" for _ in keep_ids)
                conn.execute(f"DELETE FROM product_variants WHERE product_id = ? AND id NOT IN ({placeholders})", [product_id] + keep_ids)
        else:
            # If single default variant exists, keep its price synced with product price
            if len(old_vars) == 1:
                conn.execute(
                    "UPDATE product_variants SET price_vnd = ?, compare_at_price_vnd = ?, sale_price_vnd = ?, sku = ?, updated_at = ? WHERE id = ?",
                    (max(0, body.price_vnd), max(0, body.compare_at_price_vnd), max(0, body.sale_price_vnd), body.sku.strip(), now, old_vars[0]["id"]),
                )

        # Sync collections
        conn.execute("DELETE FROM product_collections WHERE product_id = ?", (product_id,))
        all_cids = set(body.collection_ids)
        if body.primary_collection_id:
            all_cids.add(body.primary_collection_id)
        for pos, cid in enumerate(all_cids):
            conn.execute(
                "INSERT OR IGNORE INTO product_collections (product_id, collection_id, position) VALUES (?, ?, ?)",
                (product_id, cid, pos),
            )

        log_audit(
            conn, user, "product_update", "product", product_id,
            f"Cập nhật sản phẩm '{body.title.strip()}'",
            old_value={"title": old_dict["title"], "price_vnd": old_dict["price_vnd"], "status": old_dict["status"]},
            new_value={"title": body.title.strip(), "price_vnd": body.price_vnd, "status": body.status, "handle": new_handle},
            ip=ip,
        )

    cms_store.reload()
    return {"ok": True, "id": product_id, "handle": new_handle}


class ProductQuickPatch(BaseModel):
    title: Optional[str] = None
    sku: Optional[str] = None
    vendor: Optional[str] = None
    price_vnd: Optional[int] = None
    compare_at_price_vnd: Optional[int] = None
    sale_price_vnd: Optional[int] = None
    is_contact_price: Optional[bool] = None
    is_featured: Optional[bool] = None
    status: Optional[str] = None
    condition: Optional[str] = None
    primary_collection_id: Optional[int] = None
    tags: Optional[list[str]] = None


@router.patch("/products/{product_id}/quick")
async def quick_edit_product(product_id: int, body: ProductQuickPatch, request: Request):
    user = require_admin(request, "products.edit")
    ip = get_client_ip(request)
    now = utc_now_iso()

    with db_session() as conn:
        old_row = conn.execute("SELECT * FROM products WHERE id = ?", (product_id,)).fetchone()
        if not old_row:
            raise HTTPException(status_code=404, detail="Không tìm thấy sản phẩm.")
        old = row_to_dict(old_row)
        updates: dict[str, Any] = {"updated_at": now}
        if body.title is not None:
            updates["title"] = body.title.strip()
        if body.sku is not None:
            updates["sku"] = body.sku.strip()
        if body.vendor is not None:
            updates["vendor"] = body.vendor.strip()
        if body.price_vnd is not None:
            updates["price_vnd"] = max(0, body.price_vnd)
            if body.is_contact_price is None:
                updates["is_contact_price"] = 1 if body.price_vnd <= 0 else 0
        if body.compare_at_price_vnd is not None:
            updates["compare_at_price_vnd"] = max(0, body.compare_at_price_vnd)
        if body.sale_price_vnd is not None:
            updates["sale_price_vnd"] = max(0, body.sale_price_vnd)
        if body.is_contact_price is not None:
            updates["is_contact_price"] = 1 if body.is_contact_price else 0
            if body.is_contact_price:
                updates["price_vnd"] = 0
        if body.is_featured is not None:
            updates["is_featured"] = 1 if body.is_featured else 0
        if body.status is not None:
            updates["status"] = body.status
        if body.condition is not None:
            updates["condition"] = body.condition
        if body.primary_collection_id is not None:
            updates["primary_collection_id"] = body.primary_collection_id or None
        if body.tags is not None:
            updates["tags_json"] = json.dumps([t.strip() for t in body.tags if t.strip()], ensure_ascii=False)

        set_clause = ", ".join(f"{k} = ?" for k in updates.keys())
        conn.execute(f"UPDATE products SET {set_clause} WHERE id = ?", list(updates.values()) + [product_id])

        # Sync primary variant price if price changed
        if any(k in updates for k in ("price_vnd", "compare_at_price_vnd", "sale_price_vnd", "is_contact_price")):
            new_p = updates.get("price_vnd", old["price_vnd"])
            new_c = updates.get("compare_at_price_vnd", old["compare_at_price_vnd"])
            new_s = updates.get("sale_price_vnd", old["sale_price_vnd"])
            new_ic = updates.get("is_contact_price", old["is_contact_price"])
            conn.execute(
                "UPDATE product_variants SET price_vnd = ?, compare_at_price_vnd = ?, sale_price_vnd = ?, updated_at = ? WHERE product_id = ?",
                (new_p, new_c, new_s, now, product_id),
            )
            conn.execute(
                """
                INSERT INTO price_history (
                    batch_id, product_id, old_price_vnd, new_price_vnd, old_compare_vnd, new_compare_vnd,
                    old_sale_vnd, new_sale_vnd, old_is_contact, new_is_contact, reason, user_id, username, created_at
                ) VALUES ('', ?, ?, ?, ?, ?, ?, ?, ?, ?, 'Sửa nhanh trên bảng', ?, ?, ?)
                """,
                (product_id, old["price_vnd"], new_p, old["compare_at_price_vnd"], new_c, old["sale_price_vnd"], new_s, old["is_contact_price"], new_ic, user["id"], user["username"], now),
            )
        log_audit(conn, user, "product_quick_edit", "product", product_id, f"Sửa nhanh '{old['title']}'", old_value={"price_vnd": old["price_vnd"], "status": old["status"]}, new_value=updates, ip=ip)

    cms_store.reload()
    return {"ok": True}


@router.post("/products/{product_id}/duplicate")
async def duplicate_product(product_id: int, request: Request):
    user = require_admin(request, "products.create")
    ip = get_client_ip(request)
    now = utc_now_iso()
    with db_session() as conn:
        src = conn.execute("SELECT * FROM products WHERE id = ?", (product_id,)).fetchone()
        if not src:
            raise HTTPException(status_code=404, detail="Không tìm thấy sản phẩm.")
        d = row_to_dict(src)
        new_id = _next_id(conn, "products")
        new_title = f"{d['title']} (Bản sao)"
        new_handle = _unique_handle(conn, "products", "handle", f"{d['handle']}-copy")
        d["id"] = new_id
        d["handle"] = new_handle
        d["title"] = new_title
        d["status"] = "draft"
        d["is_deleted"] = 0
        d["created_at"] = now
        d["updated_at"] = now
        cols = list(d.keys())
        conn.execute(f"INSERT INTO products ({','.join(cols)}) VALUES ({','.join('?' for _ in cols)})", [d[c] for c in cols])

        for v in rows_to_list(conn.execute("SELECT * FROM product_variants WHERE product_id = ?", (product_id,)).fetchall()):
            v["id"] = _next_id(conn, "product_variants", floor=3000000000)
            v["product_id"] = new_id
            v["created_at"] = now
            v["updated_at"] = now
            vcols = list(v.keys())
            conn.execute(f"INSERT INTO product_variants ({','.join(vcols)}) VALUES ({','.join('?' for _ in vcols)})", [v[c] for c in vcols])
        log_audit(conn, user, "product_duplicate", "product", new_id, f"Nhân bản từ #{product_id} thành '{new_title}'", ip=ip)
    cms_store.reload()
    return {"ok": True, "id": new_id, "handle": new_handle}


@router.delete("/products/{product_id}")
async def soft_delete_product(product_id: int, request: Request, permanent: bool = Query(False)):
    user = require_admin(request, "products.delete")
    ip = get_client_ip(request)
    now = utc_now_iso()
    with db_session() as conn:
        row = conn.execute("SELECT id, title, is_deleted FROM products WHERE id = ?", (product_id,)).fetchone()
        if not row:
            raise HTTPException(status_code=404, detail="Không tìm thấy sản phẩm.")
        if permanent and row["is_deleted"]:
            if user["role_code"] not in ("owner", "administrator"):
                raise HTTPException(status_code=403, detail="Chỉ Owner/Administrator mới được xóa vĩnh viễn sản phẩm trong thùng rác.")
            conn.execute("DELETE FROM products WHERE id = ?", (product_id,))
            log_audit(conn, user, "product_delete_permanent", "product", product_id, f"Xóa vĩnh viễn '{row['title']}'", ip=ip)
        else:
            conn.execute("UPDATE products SET is_deleted = 1, status = 'archived', updated_at = ? WHERE id = ?", (now, product_id))
            log_audit(conn, user, "product_trash", "product", product_id, f"Đưa sản phẩm '{row['title']}' vào thùng rác", ip=ip)
    cms_store.reload()
    return {"ok": True}


@router.post("/products/{product_id}/restore")
async def restore_product(product_id: int, request: Request):
    user = require_admin(request, "products.delete")
    ip = get_client_ip(request)
    with db_session() as conn:
        row = conn.execute("SELECT id, title FROM products WHERE id = ?", (product_id,)).fetchone()
        if not row:
            raise HTTPException(status_code=404, detail="Không tìm thấy sản phẩm.")
        conn.execute("UPDATE products SET is_deleted = 0, status = 'published', updated_at = ? WHERE id = ?", (utc_now_iso(), product_id))
        log_audit(conn, user, "product_restore", "product", product_id, f"Khôi phục sản phẩm '{row['title']}'", ip=ip)
    cms_store.reload()
    return {"ok": True}


# ---------------------------------------------------------------------------
# PRICE MANAGER (Batch Preview -> Confirm -> Apply -> History -> Undo)
# ---------------------------------------------------------------------------
class PriceBatchRequest(BaseModel):
    product_ids: list[int] = Field(default_factory=list)
    collection_id: Optional[int] = None
    vendor: str = ""
    operation: str = Field(..., description="increase_percent|decrease_percent|increase_amount|decrease_amount|set_contact|set_fixed")
    value: float = 0
    round_to: int = 0
    target_field: str = Field("price_vnd", description="price_vnd|compare_at_price_vnd|sale_price_vnd")
    reason: str = ""


def _resolve_batch_targets(conn, body: PriceBatchRequest) -> list[dict[str, Any]]:
    if body.product_ids:
        ph = ",".join("?" for _ in body.product_ids)
        return rows_to_list(conn.execute(f"SELECT id, title, sku, vendor, price_vnd, compare_at_price_vnd, sale_price_vnd, is_contact_price FROM products WHERE is_deleted = 0 AND id IN ({ph})", body.product_ids).fetchall())

    ids: Optional[set[int]] = None
    if body.collection_id:
        col = conn.execute("SELECT handle FROM collections WHERE id = ?", (body.collection_id,)).fetchone()
        if col:
            ids = {p["id"] for p in cms_store.get_products_for_collection(col["handle"])}
    where = ["is_deleted = 0"]
    params: list[Any] = []
    if body.vendor.strip():
        where.append("lower(vendor) = lower(?)")
        params.append(body.vendor.strip())
    rows = rows_to_list(conn.execute(f"SELECT id, title, sku, vendor, price_vnd, compare_at_price_vnd, sale_price_vnd, is_contact_price FROM products WHERE {' AND '.join(where)}", params).fetchall())
    if ids is not None:
        rows = [r for r in rows if r["id"] in ids]
    return rows


def _calc_new_price(old_val: int, op: str, val: float, round_to: int) -> tuple[int, int]:
    if op == "set_contact":
        return 0, 1
    if op == "set_fixed":
        nv = max(0, int(round(val)))
    elif op == "increase_amount":
        nv = max(0, old_val + int(round(val))) if old_val > 0 else max(0, int(round(val)))
    elif op == "decrease_amount":
        nv = max(0, old_val - int(round(val))) if old_val > 0 else 0
    elif op == "increase_percent":
        nv = int(round(old_val * (1.0 + val / 100.0))) if old_val > 0 else 0
    elif op == "decrease_percent":
        nv = max(0, int(round(old_val * (1.0 - val / 100.0)))) if old_val > 0 else 0
    else:
        raise HTTPException(status_code=400, detail="Phép tính giá không hợp lệ.")
    if round_to > 0 and nv > 0:
        nv = int(round(nv / round_to) * round_to)
    return nv, (1 if nv <= 0 else 0)


@router.post("/pricing/preview")
async def preview_batch_pricing(body: PriceBatchRequest, request: Request):
    require_admin(request, "pricing.edit")
    with db_session() as conn:
        targets = _resolve_batch_targets(conn, body)
    field = body.target_field if body.target_field in ("price_vnd", "compare_at_price_vnd", "sale_price_vnd") else "price_vnd"
    preview_rows = []
    changed_count = 0
    for r in targets:
        old_v = int(r.get(field) or 0)
        if field != "price_vnd" and old_v == 0 and body.operation in ("increase_percent", "decrease_percent"):
            old_base = int(r.get("price_vnd") or 0)
            new_v, new_ic = _calc_new_price(old_base, body.operation, body.value, body.round_to)
        else:
            new_v, new_ic = _calc_new_price(old_v, body.operation, body.value, body.round_to)
        is_changed = (new_v != old_v) or (field == "price_vnd" and new_ic != int(r["is_contact_price"]))
        if is_changed:
            changed_count += 1
        preview_rows.append(
            {
                "id": r["id"],
                "title": r["title"],
                "sku": r["sku"],
                "vendor": r["vendor"],
                "old_value": old_v,
                "new_value": new_v,
                "diff": new_v - old_v,
                "is_contact": bool(new_ic) if field == "price_vnd" else False,
                "changed": is_changed,
            }
        )
    return {
        "total_matched": len(targets),
        "changed_count": changed_count,
        "target_field": field,
        "items": preview_rows[:300],
        "truncated": len(preview_rows) > 300,
    }


@router.post("/pricing/apply")
async def apply_batch_pricing(body: PriceBatchRequest, request: Request):
    user = require_admin(request, "pricing.edit")
    ip = get_client_ip(request)
    field = body.target_field if body.target_field in ("price_vnd", "compare_at_price_vnd", "sale_price_vnd") else "price_vnd"
    batch_id = f"PB-{uuid.uuid4().hex[:10].upper()}"
    now = utc_now_iso()

    # Auto safety backup before batch price update (§29)
    backup = create_backup(scope="database", note=f"Auto backup before batch price update {batch_id}", created_by=user["username"])

    updated = 0
    with db_session() as conn:
        targets = _resolve_batch_targets(conn, body)
        for r in targets:
            old_p = int(r["price_vnd"])
            old_c = int(r["compare_at_price_vnd"])
            old_s = int(r["sale_price_vnd"])
            old_ic = int(r["is_contact_price"])

            old_target_v = int(r.get(field) or 0)
            base_for_pct = old_p if (field != "price_vnd" and old_target_v == 0 and body.operation in ("increase_percent", "decrease_percent")) else old_target_v
            new_v, new_ic_calc = _calc_new_price(base_for_pct, body.operation, body.value, body.round_to)

            new_p, new_c, new_s, new_ic = old_p, old_c, old_s, old_ic
            if field == "price_vnd":
                new_p = new_v
                new_ic = new_ic_calc
            elif field == "compare_at_price_vnd":
                new_c = new_v
            elif field == "sale_price_vnd":
                new_s = new_v

            if (new_p, new_c, new_s, new_ic) == (old_p, old_c, old_s, old_ic):
                continue

            conn.execute(
                "UPDATE products SET price_vnd = ?, compare_at_price_vnd = ?, sale_price_vnd = ?, is_contact_price = ?, updated_at = ? WHERE id = ?",
                (new_p, new_c, new_s, new_ic, now, r["id"]),
            )
            # Also update variant prices proportionally / identically
            for vr in rows_to_list(conn.execute("SELECT id, price_vnd, compare_at_price_vnd, sale_price_vnd FROM product_variants WHERE product_id = ?", (r["id"],)).fetchall()):
                v_base = int(vr.get(field) or 0)
                if field != "price_vnd" and v_base == 0 and body.operation in ("increase_percent", "decrease_percent"):
                    v_base = int(vr["price_vnd"] or 0)
                v_new, _ = _calc_new_price(v_base, body.operation, body.value, body.round_to)
                conn.execute(f"UPDATE product_variants SET {field} = ?, updated_at = ? WHERE id = ?", (v_new, now, vr["id"]))

            conn.execute(
                """
                INSERT INTO price_history (
                    batch_id, product_id, old_price_vnd, new_price_vnd, old_compare_vnd, new_compare_vnd,
                    old_sale_vnd, new_sale_vnd, old_is_contact, new_is_contact, reason, user_id, username, created_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    batch_id, r["id"], old_p, new_p, old_c, new_c, old_s, new_s, old_ic, new_ic,
                    body.reason.strip() or f"Cập nhật giá hàng loạt ({body.operation}: {body.value})",
                    user["id"], user["username"], now,
                ),
            )
            updated += 1

        log_audit(
            conn, user, "pricing_batch_apply", "pricing", batch_id,
            f"Cập nhật giá hàng loạt {updated} sản phẩm ({body.operation} {body.value})",
            new_value={"batch_id": batch_id, "updated": updated, "backup": backup["filename"]},
            ip=ip,
        )

    cms_store.reload()
    return {"ok": True, "batch_id": batch_id, "updated": updated, "backup": backup["filename"]}


@router.get("/pricing/history")
async def get_price_history(request: Request, limit: int = Query(50, ge=1, le=200)):
    require_admin(request, "pricing.edit")
    with db_session() as conn:
        batches = rows_to_list(
            conn.execute(
                """
                SELECT batch_id, COUNT(*) AS product_count, MIN(reason) AS reason,
                       MIN(username) AS username, MAX(reverted) AS reverted, MAX(created_at) AS created_at
                FROM price_history
                WHERE batch_id != ''
                GROUP BY batch_id
                ORDER BY MAX(id) DESC
                LIMIT 30
                """
            ).fetchall()
        )
        recent = rows_to_list(
            conn.execute(
                """
                SELECT ph.*, p.title AS product_title, p.sku
                FROM price_history ph
                LEFT JOIN products p ON p.id = ph.product_id
                ORDER BY ph.id DESC
                LIMIT ?
                """,
                (limit,),
            ).fetchall()
        )
    return {"batches": batches, "recent": recent}


@router.post("/pricing/undo/{batch_id}")
async def undo_price_batch(batch_id: str, request: Request):
    user = require_admin(request, "pricing.edit")
    ip = get_client_ip(request)
    now = utc_now_iso()
    reverted = 0
    with db_session() as conn:
        rows = rows_to_list(
            conn.execute("SELECT * FROM price_history WHERE batch_id = ? AND reverted = 0 ORDER BY id DESC", (batch_id,)).fetchall()
        )
        if not rows:
            raise HTTPException(status_code=404, detail="Không tìm thấy đợt cập nhật giá hoặc đợt này đã được hoàn tác.")
        for r in rows:
            conn.execute(
                "UPDATE products SET price_vnd = ?, compare_at_price_vnd = ?, sale_price_vnd = ?, is_contact_price = ?, updated_at = ? WHERE id = ?",
                (r["old_price_vnd"], r["old_compare_vnd"], r["old_sale_vnd"], r["old_is_contact"], now, r["product_id"]),
            )
            conn.execute(
                "UPDATE product_variants SET price_vnd = ?, compare_at_price_vnd = ?, sale_price_vnd = ?, updated_at = ? WHERE product_id = ?",
                (r["old_price_vnd"], r["old_compare_vnd"], r["old_sale_vnd"], now, r["product_id"]),
            )
            conn.execute("UPDATE price_history SET reverted = 1 WHERE id = ?", (r["id"],))
            reverted += 1
        log_audit(conn, user, "pricing_batch_undo", "pricing", batch_id, f"Hoàn tác đợt giá {batch_id} ({reverted} sản phẩm)", ip=ip)
    cms_store.reload()
    return {"ok": True, "reverted": reverted}


# ---------------------------------------------------------------------------
# BULK EDITOR & CSV / XLSX IMPORT + EXPORT (§23)
# ---------------------------------------------------------------------------
class BulkEditRow(BaseModel):
    id: int
    title: Optional[str] = None
    sku: Optional[str] = None
    vendor: Optional[str] = None
    price_vnd: Optional[int] = None
    compare_at_price_vnd: Optional[int] = None
    sale_price_vnd: Optional[int] = None
    condition: Optional[str] = None
    status: Optional[str] = None
    is_featured: Optional[bool] = None
    inventory_quantity: Optional[int] = None
    tags: Optional[list[str]] = None


class BulkEditPayload(BaseModel):
    rows: list[BulkEditRow]


@router.post("/products/bulk-edit")
async def bulk_edit_products(payload: BulkEditPayload, request: Request):
    user = require_admin(request, "products.bulk")
    ip = get_client_ip(request)
    if not payload.rows:
        return {"ok": True, "updated": 0}
    if len(payload.rows) >= 5:
        create_backup(scope="database", note=f"Auto backup before bulk edit ({len(payload.rows)} rows)", created_by=user["username"])

    now = utc_now_iso()
    updated = 0
    with db_session() as conn:
        for row in payload.rows:
            old = conn.execute("SELECT * FROM products WHERE id = ?", (row.id,)).fetchone()
            if not old:
                continue
            updates: dict[str, Any] = {"updated_at": now}
            if row.title is not None:
                updates["title"] = row.title.strip()
            if row.sku is not None:
                updates["sku"] = row.sku.strip()
            if row.vendor is not None:
                updates["vendor"] = row.vendor.strip()
            if row.price_vnd is not None:
                updates["price_vnd"] = max(0, row.price_vnd)
                updates["is_contact_price"] = 1 if row.price_vnd <= 0 else 0
            if row.compare_at_price_vnd is not None:
                updates["compare_at_price_vnd"] = max(0, row.compare_at_price_vnd)
            if row.sale_price_vnd is not None:
                updates["sale_price_vnd"] = max(0, row.sale_price_vnd)
            if row.condition is not None:
                updates["condition"] = row.condition
            if row.status is not None:
                updates["status"] = row.status
            if row.is_featured is not None:
                updates["is_featured"] = 1 if row.is_featured else 0
            if row.tags is not None:
                updates["tags_json"] = json.dumps(row.tags, ensure_ascii=False)
            set_sql = ", ".join(f"{k} = ?" for k in updates.keys())
            conn.execute(f"UPDATE products SET {set_sql} WHERE id = ?", list(updates.values()) + [row.id])
            if row.price_vnd is not None or row.inventory_quantity is not None:
                v_up: dict[str, Any] = {"updated_at": now}
                if row.price_vnd is not None:
                    v_up["price_vnd"] = max(0, row.price_vnd)
                if row.inventory_quantity is not None:
                    v_up["inventory_quantity"] = max(0, row.inventory_quantity)
                    v_up["inventory_status"] = "in_stock" if row.inventory_quantity > 0 else "out_of_stock"
                v_sql = ", ".join(f"{k} = ?" for k in v_up.keys())
                conn.execute(f"UPDATE product_variants SET {v_sql} WHERE product_id = ?", list(v_up.values()) + [row.id])
            updated += 1
        log_audit(conn, user, "products_bulk_edit", "product", "bulk", f"Chỉnh sửa hàng loạt {updated} sản phẩm", ip=ip)
    cms_store.reload()
    return {"ok": True, "updated": updated}


class BulkActionPayload(BaseModel):
    product_ids: list[int]
    action: str  # publish | hide | archive | delete | restore | set_featured | unset_featured | set_vendor | add_collection
    value: Any = None


@router.post("/products/bulk-action")
async def bulk_action_products(payload: BulkActionPayload, request: Request):
    perm = "products.delete" if payload.action in ("delete", "archive", "restore") else "products.bulk"
    user = require_admin(request, perm)
    ip = get_client_ip(request)
    if not payload.product_ids:
        return {"ok": True, "affected": 0}
    if payload.action == "delete" and len(payload.product_ids) >= 3:
        create_backup(scope="database", note=f"Auto backup before bulk delete ({len(payload.product_ids)} items)", created_by=user["username"])
    now = utc_now_iso()
    ph = ",".join("?" for _ in payload.product_ids)
    with db_session() as conn:
        if payload.action == "publish":
            conn.execute(f"UPDATE products SET status = 'published', is_deleted = 0, updated_at = ? WHERE id IN ({ph})", [now] + payload.product_ids)
        elif payload.action == "hide":
            conn.execute(f"UPDATE products SET status = 'hidden', updated_at = ? WHERE id IN ({ph})", [now] + payload.product_ids)
        elif payload.action == "archive":
            conn.execute(f"UPDATE products SET status = 'archived', updated_at = ? WHERE id IN ({ph})", [now] + payload.product_ids)
        elif payload.action == "delete":
            conn.execute(f"UPDATE products SET is_deleted = 1, status = 'archived', updated_at = ? WHERE id IN ({ph})", [now] + payload.product_ids)
        elif payload.action == "restore":
            conn.execute(f"UPDATE products SET is_deleted = 0, status = 'published', updated_at = ? WHERE id IN ({ph})", [now] + payload.product_ids)
        elif payload.action == "set_featured":
            conn.execute(f"UPDATE products SET is_featured = 1, updated_at = ? WHERE id IN ({ph})", [now] + payload.product_ids)
        elif payload.action == "unset_featured":
            conn.execute(f"UPDATE products SET is_featured = 0, updated_at = ? WHERE id IN ({ph})", [now] + payload.product_ids)
        elif payload.action == "set_vendor" and payload.value:
            conn.execute(f"UPDATE products SET vendor = ?, updated_at = ? WHERE id IN ({ph})", [str(payload.value).strip(), now] + payload.product_ids)
        elif payload.action == "add_collection" and payload.value:
            cid = int(payload.value)
            for pid in payload.product_ids:
                conn.execute("INSERT OR IGNORE INTO product_collections (product_id, collection_id, position) VALUES (?, ?, 0)", (pid, cid))
        else:
            raise HTTPException(status_code=400, detail="Thao tác hàng loạt không hợp lệ.")
        log_audit(conn, user, f"bulk_{payload.action}", "product", "bulk", f"Thao tác '{payload.action}' cho {len(payload.product_ids)} sản phẩm", ip=ip)
    cms_store.reload()
    return {"ok": True, "affected": len(payload.product_ids)}


def _parse_spreadsheet_rows(filename: str, raw: bytes) -> list[dict[str, Any]]:
    ext = filename.lower().rsplit(".", 1)[-1] if "." in filename else ""
    if ext == "csv":
        text = raw.decode("utf-8-sig", errors="replace")
        reader = csv.DictReader(io.StringIO(text))
        return [{(k or "").strip().lower(): (v or "").strip() for k, v in row.items()} for row in reader]
    if ext in ("xlsx", "xlsm"):
        wb = openpyxl.load_workbook(io.BytesIO(raw), data_only=True)
        ws = wb.active
        all_rows = list(ws.iter_rows(values_only=True))
        if not all_rows:
            return []
        headers = [str(h or "").strip().lower() for h in all_rows[0]]
        out = []
        for r in all_rows[1:]:
            if not any(v is not None and str(v).strip() != "" for v in r):
                continue
            d = {}
            for h, val in zip(headers, r):
                if h:
                    d[h] = "" if val is None else str(val).strip()
            out.append(d)
        return out
    raise HTTPException(status_code=400, detail="Chỉ hỗ trợ file CSV hoặc XLSX.")


def _clean_int(val: Any) -> Optional[int]:
    if val is None or str(val).strip() == "":
        return None
    s = str(val).replace(",", "").replace(".", "").replace("₫", "").replace("đ", "").strip()
    try:
        return int(float(s))
    except ValueError:
        return None


@router.post("/products/import/preview")
async def preview_product_import(request: Request, file: UploadFile = File(...)):
    require_admin(request, "products.bulk")
    raw = await file.read()
    if len(raw) > 15 * 1024 * 1024:
        raise HTTPException(status_code=400, detail="File import tối đa 15MB.")
    rows = _parse_spreadsheet_rows(file.filename or "import.csv", raw)
    if not rows:
        raise HTTPException(status_code=400, detail="File trống hoặc không có dòng dữ liệu hợp lệ.")

    valid_rows: list[dict[str, Any]] = []
    errors: list[dict[str, Any]] = []
    to_create: list[dict[str, Any]] = []
    to_update: list[dict[str, Any]] = []

    with db_session() as conn:
        for idx, r in enumerate(rows, start=2):
            pid = _clean_int(r.get("id"))
            handle = r.get("handle") or r.get("slug") or ""
            sku = r.get("sku") or ""
            title = r.get("title") or r.get("tên sản phẩm") or r.get("name") or ""
            price = _clean_int(r.get("price_vnd") or r.get("price") or r.get("giá bán"))
            cmp_p = _clean_int(r.get("compare_at_price_vnd") or r.get("compare_at_price") or r.get("giá niêm yết"))
            vendor = r.get("vendor") or r.get("thương hiệu") or ""
            ptype = r.get("product_type") or r.get("loại") or ""
            status = r.get("status") or r.get("trạng thái") or ""

            existing = None
            if pid:
                existing = conn.execute("SELECT * FROM products WHERE id = ?", (pid,)).fetchone()
            if not existing and handle:
                existing = conn.execute("SELECT * FROM products WHERE handle = ?", (handle,)).fetchone()
            if not existing and sku:
                existing = conn.execute("SELECT * FROM products WHERE sku = ? AND sku != ''", (sku,)).fetchone()

            if not existing and not title:
                errors.append({"row": idx, "error": "Thiếu tên sản phẩm (title) khi tạo mới."})
                continue
            if price is not None and price < 0:
                errors.append({"row": idx, "error": "Giá bán không được âm."})
                continue

            item = {
                "row": idx,
                "mode": "update" if existing else "create",
                "id": existing["id"] if existing else None,
                "handle": handle or (existing["handle"] if existing else slugify(title)),
                "title": title or (existing["title"] if existing else ""),
                "sku": sku if sku != "" else (existing["sku"] if existing else ""),
                "vendor": vendor if vendor != "" else (existing["vendor"] if existing else ""),
                "product_type": ptype if ptype != "" else (existing["product_type"] if existing else ""),
                "price_vnd": price if price is not None else (existing["price_vnd"] if existing else 0),
                "compare_at_price_vnd": cmp_p if cmp_p is not None else (existing["compare_at_price_vnd"] if existing else 0),
                "status": status if status in ("published", "hidden", "draft", "archived") else (existing["status"] if existing else "published"),
                "changes": {},
            }
            if existing:
                for field in ("title", "sku", "vendor", "product_type", "price_vnd", "compare_at_price_vnd", "status"):
                    if str(existing[field]) != str(item[field]):
                        item["changes"][field] = {"before": existing[field], "after": item[field]}
                to_update.append(item)
            else:
                to_create.append(item)
            valid_rows.append(item)

    return {
        "total_rows": len(rows),
        "valid_count": len(valid_rows),
        "error_count": len(errors),
        "create_count": len(to_create),
        "update_count": len(to_update),
        "errors": errors[:50],
        "preview": valid_rows[:200],
        "payload_items": valid_rows,
    }


class ImportCommitPayload(BaseModel):
    items: list[dict[str, Any]]


@router.post("/products/import/commit")
async def commit_product_import(payload: ImportCommitPayload, request: Request):
    user = require_admin(request, "products.bulk")
    ip = get_client_ip(request)
    if not payload.items:
        raise HTTPException(status_code=400, detail="Không có dữ liệu để import.")

    # Auto safety backup before bulk import (§29)
    backup = create_backup(scope="database", note=f"Auto backup before spreadsheet import ({len(payload.items)} rows)", created_by=user["username"])
    now = utc_now_iso()
    created, updated = 0, 0
    with db_session() as conn:
        for it in payload.items:
            if it.get("mode") == "update" and it.get("id"):
                pid = int(it["id"])
                old = conn.execute("SELECT * FROM products WHERE id = ?", (pid,)).fetchone()
                if not old:
                    continue
                price_v = max(0, int(it.get("price_vnd") or 0))
                cmp_v = max(0, int(it.get("compare_at_price_vnd") or 0))
                conn.execute(
                    """
                    UPDATE products SET title = ?, sku = ?, vendor = ?, product_type = ?,
                           price_vnd = ?, compare_at_price_vnd = ?, is_contact_price = ?, status = ?, updated_at = ?
                    WHERE id = ?
                    """,
                    (
                        it.get("title") or old["title"], it.get("sku", old["sku"]), it.get("vendor", old["vendor"]),
                        it.get("product_type", old["product_type"]), price_v, cmp_v,
                        1 if price_v <= 0 else 0, it.get("status") or old["status"], now, pid,
                    ),
                )
                conn.execute("UPDATE product_variants SET price_vnd = ?, compare_at_price_vnd = ?, updated_at = ? WHERE product_id = ?", (price_v, cmp_v, now, pid))
                updated += 1
            else:
                pid = _next_id(conn, "products")
                title = (it.get("title") or "").strip()
                if not title:
                    continue
                handle = _unique_handle(conn, "products", "handle", it.get("handle") or title)
                price_v = max(0, int(it.get("price_vnd") or 0))
                cmp_v = max(0, int(it.get("compare_at_price_vnd") or 0))
                conn.execute(
                    """
                    INSERT INTO products (
                        id, handle, title, model, sku, vendor, product_type, featured_image, images_json,
                        price_vnd, compare_at_price_vnd, is_contact_price, status, seo_title, created_at, updated_at
                    ) VALUES (?, ?, ?, ?, ?, ?, ?, '/assets/images/no-image.png', '[]', ?, ?, ?, ?, ?, ?, ?)
                    """,
                    (
                        pid, handle, title, it.get("sku", ""), it.get("sku", ""), it.get("vendor", ""),
                        it.get("product_type", ""), price_v, cmp_v, 1 if price_v <= 0 else 0,
                        it.get("status") or "published", title, now, now,
                    ),
                )
                vid = _next_id(conn, "product_variants", floor=3000000000)
                conn.execute(
                    """
                    INSERT INTO product_variants (id, product_id, title, sku, option1, price_vnd, compare_at_price_vnd, available, position, created_at, updated_at)
                    VALUES (?, ?, 'Default Title', ?, 'Default Title', ?, ?, 1, 1, ?, ?)
                    """,
                    (vid, pid, it.get("sku", ""), price_v, cmp_v, now, now),
                )
                created += 1
        log_audit(conn, user, "products_import", "product", "import", f"Import sản phẩm: tạo {created}, cập nhật {updated}", new_value={"backup": backup["filename"]}, ip=ip)

    cms_store.reload()
    return {"ok": True, "created": created, "updated": updated, "backup": backup["filename"]}


@router.get("/products/export/file")
async def export_products(request: Request, fmt: str = Query("xlsx")):
    require_admin(request, "products.view")
    with db_session() as conn:
        rows = rows_to_list(
            conn.execute(
                "SELECT id, handle, title, sku, model, vendor, product_type, price_vnd, compare_at_price_vnd, sale_price_vnd, condition, status, updated_at FROM products WHERE is_deleted = 0 ORDER BY id ASC"
            ).fetchall()
        )
    headers = ["id", "handle", "title", "sku", "model", "vendor", "product_type", "price_vnd", "compare_at_price_vnd", "sale_price_vnd", "condition", "status", "updated_at"]
    if fmt == "csv":
        buf = io.StringIO()
        writer = csv.DictWriter(buf, fieldnames=headers)
        writer.writeheader()
        for r in rows:
            writer.writerow({h: r.get(h, "") for h in headers})
        data = ("\ufeff" + buf.getvalue()).encode("utf-8")
        return StreamingResponse(
            io.BytesIO(data),
            media_type="text/csv; charset=utf-8",
            headers={"Content-Disposition": 'attachment; filename="piano-mien-bac-products.csv"'},
        )

    wb = openpyxl.Workbook()
    ws = wb.active
    ws.title = "Products"
    ws.append(headers)
    for r in rows:
        ws.append([r.get(h, "") for h in headers])
    out = io.BytesIO()
    wb.save(out)
    out.seek(0)
    return StreamingResponse(
        out,
        media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        headers={"Content-Disposition": 'attachment; filename="piano-mien-bac-products.xlsx"'},
    )


# ---------------------------------------------------------------------------
# COLLECTIONS TREE (Hierarchy, Drag-Drop Reorder, Safe Delete w/ Move)
# ---------------------------------------------------------------------------
@router.get("/collections")
async def list_admin_collections(request: Request):
    require_admin(request, "products.view")
    with db_session() as conn:
        rows = rows_to_list(
            conn.execute("SELECT * FROM collections WHERE is_deleted = 0 ORDER BY sort_order ASC, id ASC").fetchall()
        )
    for c in rows:
        c["rules"] = parse_json_col(c.pop("rules_json", "{}"), {})
        c["product_count"] = len(cms_store.get_products_for_collection(c["handle"]))
    return {"items": rows}


class CollectionUpsertBody(BaseModel):
    title: str = Field(..., min_length=1, max_length=200)
    handle: Optional[str] = None
    parent_id: Optional[int] = None
    description: str = ""
    image_url: str = ""
    banner_url: str = ""
    rule_type: str = "smart"
    rules: dict[str, Any] = Field(default_factory=dict)
    sort_order: int = 0
    is_visible: bool = True
    seo_title: str = ""
    seo_description: str = ""
    og_image: str = ""
    noindex: bool = False


@router.post("/collections")
async def create_collection(body: CollectionUpsertBody, request: Request):
    user = require_admin(request, "collections.manage")
    ip = get_client_ip(request)
    now = utc_now_iso()
    with db_session() as conn:
        cid = _next_id(conn, "collections", floor=1100000000)
        handle = _unique_handle(conn, "collections", "handle", body.handle or body.title)
        conn.execute(
            """
            INSERT INTO collections (
                id, handle, title, parent_id, description, image_url, banner_url,
                rule_type, rules_json, sort_order, is_visible, is_deleted,
                seo_title, seo_description, og_image, noindex, created_at, updated_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 0, ?, ?, ?, ?, ?, ?)
            """,
            (
                cid, handle, body.title.strip(), body.parent_id, sanitize_html(body.description),
                body.image_url.strip(), body.banner_url.strip(), body.rule_type,
                json.dumps(body.rules, ensure_ascii=False), body.sort_order, 1 if body.is_visible else 0,
                body.seo_title.strip() or body.title.strip(), body.seo_description.strip(),
                body.og_image.strip(), 1 if body.noindex else 0, now, now,
            ),
        )
        log_audit(conn, user, "collection_create", "collection", cid, f"Tạo danh mục '{body.title.strip()}'", ip=ip)
    cms_store.reload()
    return {"ok": True, "id": cid, "handle": handle}


@router.patch("/collections/{collection_id}")
async def update_collection(collection_id: int, body: CollectionUpsertBody, request: Request):
    user = require_admin(request, "collections.manage")
    ip = get_client_ip(request)
    now = utc_now_iso()
    if body.parent_id == collection_id:
        raise HTTPException(status_code=400, detail="Danh mục không thể là danh mục cha của chính nó.")
    with db_session() as conn:
        old = conn.execute("SELECT * FROM collections WHERE id = ?", (collection_id,)).fetchone()
        if not old:
            raise HTTPException(status_code=404, detail="Không tìm thấy danh mục.")
        new_handle = old["handle"]
        if body.handle and body.handle.strip() and body.handle.strip() != old["handle"]:
            new_handle = _unique_handle(conn, "collections", "handle", body.handle.strip(), exclude_id=collection_id)
            if new_handle != old["handle"]:
                conn.execute(
                    "INSERT OR REPLACE INTO redirects (source_path, target_path, status_code, created_at) VALUES (?, ?, 301, ?)",
                    (f"/collections/{old['handle']}", f"/collections/{new_handle}", now),
                )
        conn.execute(
            """
            UPDATE collections SET
                handle = ?, title = ?, parent_id = ?, description = ?, image_url = ?, banner_url = ?,
                rule_type = ?, rules_json = ?, sort_order = ?, is_visible = ?,
                seo_title = ?, seo_description = ?, og_image = ?, noindex = ?, updated_at = ?
            WHERE id = ?
            """,
            (
                new_handle, body.title.strip(), body.parent_id, sanitize_html(body.description),
                body.image_url.strip(), body.banner_url.strip(), body.rule_type,
                json.dumps(body.rules, ensure_ascii=False), body.sort_order, 1 if body.is_visible else 0,
                body.seo_title.strip(), body.seo_description.strip(), body.og_image.strip(),
                1 if body.noindex else 0, now, collection_id,
            ),
        )
        log_audit(conn, user, "collection_update", "collection", collection_id, f"Cập nhật danh mục '{body.title.strip()}'", ip=ip)
    cms_store.reload()
    return {"ok": True, "handle": new_handle}


class CollectionReorderItem(BaseModel):
    id: int
    parent_id: Optional[int] = None
    sort_order: int


class CollectionReorderBody(BaseModel):
    items: list[CollectionReorderItem]


@router.post("/collections/reorder")
async def reorder_collections(body: CollectionReorderBody, request: Request):
    user = require_admin(request, "collections.manage")
    now = utc_now_iso()
    with db_session() as conn:
        for it in body.items:
            if it.parent_id == it.id:
                continue
            conn.execute("UPDATE collections SET parent_id = ?, sort_order = ?, updated_at = ? WHERE id = ?", (it.parent_id, it.sort_order, now, it.id))
        log_audit(conn, user, "collection_reorder", "collection", "tree", f"Sắp xếp {len(body.items)} danh mục", ip=get_client_ip(request))
    cms_store.reload()
    return {"ok": True}


@router.delete("/collections/{collection_id}")
async def delete_collection(
    collection_id: int,
    request: Request,
    move_to_id: Optional[int] = Query(None),
    confirm: bool = Query(False),
):
    user = require_admin(request, "collections.manage")
    ip = get_client_ip(request)
    with db_session() as conn:
        col = conn.execute("SELECT * FROM collections WHERE id = ? AND is_deleted = 0", (collection_id,)).fetchone()
        if not col:
            raise HTTPException(status_code=404, detail="Không tìm thấy danh mục.")
        prods = cms_store.get_products_for_collection(col["handle"])
        if prods and not confirm:
            raise HTTPException(
                status_code=409,
                detail=f"Danh mục '{col['title']}' đang có {len(prods)} sản phẩm. Vui lòng xác nhận hoặc chọn danh mục đích để chuyển sản phẩm trước khi xóa.",
            )
        if move_to_id:
            if move_to_id == collection_id:
                raise HTTPException(status_code=400, detail="Danh mục đích phải khác danh mục đang xóa.")
            for p in prods:
                conn.execute("INSERT OR IGNORE INTO product_collections (product_id, collection_id, position) VALUES (?, ?, 0)", (p["id"], move_to_id))
            conn.execute("UPDATE products SET primary_collection_id = ? WHERE primary_collection_id = ?", (move_to_id, collection_id))
        else:
            conn.execute("UPDATE products SET primary_collection_id = NULL WHERE primary_collection_id = ?", (collection_id,))
        conn.execute("UPDATE collections SET parent_id = ? WHERE parent_id = ?", (col["parent_id"], collection_id))
        conn.execute("UPDATE collections SET is_deleted = 1, is_visible = 0, updated_at = ? WHERE id = ?", (utc_now_iso(), collection_id))
        log_audit(conn, user, "collection_delete", "collection", collection_id, f"Xóa danh mục '{col['title']}' (chuyển sản phẩm sang #{move_to_id or 'none'})", ip=ip)
    cms_store.reload()
    return {"ok": True}


class CollectionProductsBody(BaseModel):
    product_ids: list[int]
    mode: str = "add"  # add | remove


@router.post("/collections/{collection_id}/products")
async def assign_collection_products(collection_id: int, body: CollectionProductsBody, request: Request):
    user = require_admin(request, "collections.manage")
    with db_session() as conn:
        for pid in body.product_ids:
            if body.mode == "remove":
                conn.execute("DELETE FROM product_collections WHERE product_id = ? AND collection_id = ?", (pid, collection_id))
                conn.execute("UPDATE products SET primary_collection_id = NULL WHERE id = ? AND primary_collection_id = ?", (pid, collection_id))
            else:
                conn.execute("INSERT OR IGNORE INTO product_collections (product_id, collection_id, position) VALUES (?, ?, 0)", (pid, collection_id))
        log_audit(conn, user, f"collection_products_{body.mode}", "collection", collection_id, f"{body.mode} {len(body.product_ids)} sản phẩm", ip=get_client_ip(request))
    cms_store.reload()
    return {"ok": True}


# ---------------------------------------------------------------------------
# BRANDS CRUD
# ---------------------------------------------------------------------------
@router.get("/brands")
async def list_admin_brands(request: Request):
    require_admin(request, "products.view")
    with db_session() as conn:
        rows = rows_to_list(
            conn.execute(
                """
                SELECT b.*,
                       (SELECT COUNT(*) FROM products p WHERE p.is_deleted = 0 AND (p.brand_id = b.id OR lower(p.vendor) = lower(b.name))) AS product_count
                FROM brands b
                ORDER BY b.sort_order ASC, product_count DESC, b.name ASC
                """
            ).fetchall()
        )
    return {"items": rows}


class BrandUpsertBody(BaseModel):
    name: str = Field(..., min_length=1, max_length=120)
    slug: Optional[str] = None
    logo_url: str = ""
    banner_url: str = ""
    description: str = ""
    sort_order: int = 0
    is_visible: bool = True
    seo_title: str = ""
    seo_description: str = ""


@router.post("/brands")
async def create_brand(body: BrandUpsertBody, request: Request):
    user = require_admin(request, "brands.manage")
    now = utc_now_iso()
    with db_session() as conn:
        if conn.execute("SELECT id FROM brands WHERE lower(name) = lower(?)", (body.name.strip(),)).fetchone():
            raise HTTPException(status_code=400, detail="Thương hiệu đã tồn tại.")
        slug = _unique_handle(conn, "brands", "slug", body.slug or body.name)
        cur = conn.execute(
            """
            INSERT INTO brands (name, slug, logo_url, banner_url, description, sort_order, is_visible, seo_title, seo_description, created_at, updated_at)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (body.name.strip(), slug, body.logo_url.strip(), body.banner_url.strip(), sanitize_html(body.description), body.sort_order, 1 if body.is_visible else 0, body.seo_title.strip() or body.name.strip(), body.seo_description.strip(), now, now),
        )
        bid = int(cur.lastrowid)
        log_audit(conn, user, "brand_create", "brand", bid, f"Tạo thương hiệu '{body.name.strip()}'", ip=get_client_ip(request))
    cms_store.reload()
    return {"ok": True, "id": bid, "slug": slug}


@router.patch("/brands/{brand_id}")
async def update_brand(brand_id: int, body: BrandUpsertBody, request: Request):
    user = require_admin(request, "brands.manage")
    now = utc_now_iso()
    with db_session() as conn:
        old = conn.execute("SELECT * FROM brands WHERE id = ?", (brand_id,)).fetchone()
        if not old:
            raise HTTPException(status_code=404, detail="Không tìm thấy thương hiệu.")
        slug = _unique_handle(conn, "brands", "slug", body.slug or body.name, exclude_id=brand_id)
        conn.execute(
            """
            UPDATE brands SET name = ?, slug = ?, logo_url = ?, banner_url = ?, description = ?,
                   sort_order = ?, is_visible = ?, seo_title = ?, seo_description = ?, updated_at = ?
            WHERE id = ?
            """,
            (body.name.strip(), slug, body.logo_url.strip(), body.banner_url.strip(), sanitize_html(body.description), body.sort_order, 1 if body.is_visible else 0, body.seo_title.strip(), body.seo_description.strip(), now, brand_id),
        )
        # Sync vendor name on linked products so collection filters & search stay in sync!
        if body.name.strip() != old["name"]:
            conn.execute("UPDATE products SET vendor = ?, updated_at = ? WHERE brand_id = ? OR lower(vendor) = lower(?)", (body.name.strip(), now, brand_id, old["name"]))
        log_audit(conn, user, "brand_update", "brand", brand_id, f"Cập nhật thương hiệu '{body.name.strip()}'", ip=get_client_ip(request))
    cms_store.reload()
    return {"ok": True}


@router.delete("/brands/{brand_id}")
async def delete_brand(brand_id: int, request: Request):
    user = require_admin(request, "brands.manage")
    with db_session() as conn:
        old = conn.execute("SELECT name FROM brands WHERE id = ?", (brand_id,)).fetchone()
        if not old:
            raise HTTPException(status_code=404, detail="Không tìm thấy thương hiệu.")
        conn.execute("UPDATE products SET brand_id = NULL WHERE brand_id = ?", (brand_id,))
        conn.execute("DELETE FROM brands WHERE id = ?", (brand_id,))
        log_audit(conn, user, "brand_delete", "brand", brand_id, f"Xóa thương hiệu '{old['name']}'", ip=get_client_ip(request))
    cms_store.reload()
    return {"ok": True}


# ---------------------------------------------------------------------------
# INVENTORY & VARIANTS MANAGEMENT (§10)
# ---------------------------------------------------------------------------
@router.get("/inventory")
async def list_inventory(
    request: Request,
    q: str = Query(""),
    status: str = Query("all"),
    page: int = Query(1, ge=1),
    limit: int = Query(30, ge=1, le=200),
):
    require_admin(request, "products.view")
    where = ["p.is_deleted = 0"]
    params: list[Any] = []
    if q.strip():
        like = f"%{q.strip()}%"
        where.append("(p.title LIKE ? OR v.sku LIKE ? OR p.sku LIKE ? OR v.title LIKE ? OR p.vendor LIKE ?)")
        params.extend([like, like, like, like, like])
    if status == "low_stock":
        where.append("v.inventory_quantity IS NOT NULL AND v.inventory_quantity > 0 AND v.inventory_quantity <= v.low_stock_threshold")
    elif status and status != "all":
        where.append("v.inventory_status = ?")
        params.append(status)

    where_sql = " AND ".join(where)
    with db_session() as conn:
        total = conn.execute(f"SELECT COUNT(*) FROM product_variants v JOIN products p ON p.id = v.product_id WHERE {where_sql}", params).fetchone()[0]
        rows = rows_to_list(
            conn.execute(
                f"""
                SELECT v.*, p.title AS product_title, p.handle AS product_handle, p.vendor, p.featured_image AS product_image
                FROM product_variants v
                JOIN products p ON p.id = v.product_id
                WHERE {where_sql}
                ORDER BY v.updated_at DESC, v.id DESC
                LIMIT ? OFFSET ?
                """,
                params + [limit, (page - 1) * limit],
            ).fetchall()
        )
        summary = row_to_dict(
            conn.execute(
                """
                SELECT
                    COUNT(*) AS total_variants,
                    SUM(CASE WHEN v.inventory_status = 'untracked' THEN 1 ELSE 0 END) AS untracked_count,
                    SUM(CASE WHEN v.inventory_status = 'in_stock' THEN 1 ELSE 0 END) AS in_stock_count,
                    SUM(CASE WHEN v.inventory_status = 'out_of_stock' THEN 1 ELSE 0 END) AS out_of_stock_count,
                    SUM(CASE WHEN v.inventory_status = 'preorder' THEN 1 ELSE 0 END) AS preorder_count,
                    SUM(CASE WHEN v.inventory_status = 'display' THEN 1 ELSE 0 END) AS display_count,
                    SUM(CASE WHEN v.inventory_status = 'used' THEN 1 ELSE 0 END) AS used_count,
                    SUM(CASE WHEN v.inventory_quantity IS NOT NULL AND v.inventory_quantity > 0 AND v.inventory_quantity <= v.low_stock_threshold THEN 1 ELSE 0 END) AS low_stock_count
                FROM product_variants v
                JOIN products p ON p.id = v.product_id
                WHERE p.is_deleted = 0
                """
            ).fetchone()
        )
    return {"items": rows, "total": total, "page": page, "limit": limit, "total_pages": max(1, math.ceil(total / limit)), "summary": summary}


class InventoryAdjustBody(BaseModel):
    inventory_quantity: Optional[int] = None
    delta: Optional[int] = None
    inventory_status: Optional[str] = None  # untracked|in_stock|out_of_stock|preorder|display|used
    low_stock_threshold: Optional[int] = None
    reason: str = ""


@router.patch("/inventory/{variant_id}")
async def adjust_inventory(variant_id: int, body: InventoryAdjustBody, request: Request):
    user = require_admin(request, "inventory.edit")
    ip = get_client_ip(request)
    now = utc_now_iso()
    with db_session() as conn:
        v = conn.execute("SELECT * FROM product_variants WHERE id = ?", (variant_id,)).fetchone()
        if not v:
            raise HTTPException(status_code=404, detail="Không tìm thấy biến thể.")
        prev_qty = v["inventory_quantity"]
        prev_status = v["inventory_status"]

        new_qty = prev_qty
        if body.delta is not None:
            new_qty = max(0, (prev_qty or 0) + body.delta)
        elif body.inventory_quantity is not None:
            new_qty = max(0, body.inventory_quantity)

        new_status = body.inventory_status or prev_status
        if body.inventory_status is None and new_qty is not None:
            new_status = "in_stock" if new_qty > 0 else "out_of_stock"
        if new_status == "untracked":
            new_qty = None

        thresh = body.low_stock_threshold if body.low_stock_threshold is not None else v["low_stock_threshold"]
        avail = 0 if new_status == "out_of_stock" else 1

        conn.execute(
            "UPDATE product_variants SET inventory_quantity = ?, inventory_status = ?, low_stock_threshold = ?, available = ?, updated_at = ? WHERE id = ?",
            (new_qty, new_status, thresh, avail, now, variant_id),
        )
        change_qty = (new_qty - (prev_qty or 0)) if (new_qty is not None and prev_qty is not None) else body.delta
        conn.execute(
            """
            INSERT INTO inventory_logs (product_id, variant_id, change_qty, previous_qty, new_qty, previous_status, new_status, reason, user_id, username, created_at)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (v["product_id"], variant_id, change_qty, prev_qty, new_qty, prev_status, new_status, body.reason.strip() or "Điều chỉnh tồn kho", user["id"], user["username"], now),
        )
        log_audit(conn, user, "inventory_adjust", "variant", variant_id, f"Tồn kho #{variant_id}: {prev_qty}->{new_qty} ({new_status})", ip=ip)
    cms_store.reload()
    return {"ok": True, "inventory_quantity": new_qty, "inventory_status": new_status}


@router.get("/inventory/logs")
async def list_inventory_logs(request: Request, limit: int = Query(60, ge=1, le=200)):
    require_admin(request, "products.view")
    with db_session() as conn:
        rows = rows_to_list(
            conn.execute(
                """
                SELECT il.*, p.title AS product_title, v.title AS variant_title, v.sku
                FROM inventory_logs il
                LEFT JOIN products p ON p.id = il.product_id
                LEFT JOIN product_variants v ON v.id = il.variant_id
                ORDER BY il.id DESC LIMIT ?
                """,
                (limit,),
            ).fetchall()
        )
    return {"items": rows}


# ---------------------------------------------------------------------------
# INSTRUMENT-SPECIFIC PRODUCT ATTRIBUTES
# ---------------------------------------------------------------------------
@router.get("/attributes")
async def list_attributes(request: Request):
    require_admin(request, "products.view")
    with db_session() as conn:
        rows = rows_to_list(conn.execute("SELECT * FROM product_attributes ORDER BY instrument_group, sort_order, id").fetchall())
        for r in rows:
            r["options"] = parse_json_col(r.pop("options_json", "[]"), [])
    return {"items": rows}


class AttributeBody(BaseModel):
    instrument_group: str = "piano_co"
    attr_key: str = Field(..., min_length=1, max_length=60)
    label: str = Field(..., min_length=1, max_length=120)
    input_type: str = "text"
    options: list[str] = Field(default_factory=list)
    unit: str = ""
    sort_order: int = 0
    is_active: bool = True


@router.post("/attributes")
async def create_attribute(body: AttributeBody, request: Request):
    user = require_admin(request, "attributes.manage")
    key = slugify(body.attr_key).replace("-", "_")
    with db_session() as conn:
        cur = conn.execute(
            """
            INSERT INTO product_attributes (instrument_group, attr_key, label, input_type, options_json, unit, sort_order, is_active)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (body.instrument_group, key, body.label.strip(), body.input_type, json.dumps(body.options, ensure_ascii=False), body.unit.strip(), body.sort_order, 1 if body.is_active else 0),
        )
        aid = int(cur.lastrowid)
        log_audit(conn, user, "attribute_create", "attribute", aid, f"Thêm thuộc tính '{body.label}' ({body.instrument_group})", ip=get_client_ip(request))
    return {"ok": True, "id": aid}


@router.delete("/attributes/{attr_id}")
async def delete_attribute(attr_id: int, request: Request):
    user = require_admin(request, "attributes.manage")
    with db_session() as conn:
        conn.execute("DELETE FROM product_attributes WHERE id = ?", (attr_id,))
        log_audit(conn, user, "attribute_delete", "attribute", attr_id, f"Xóa thuộc tính #{attr_id}", ip=get_client_ip(request))
    return {"ok": True}
