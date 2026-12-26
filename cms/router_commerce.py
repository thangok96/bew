"""
Admin Commerce, Operations & Public Storefront Checkout/Inquiry Router:
- Dashboard & Real-Data Reports (§5)
- Orders Management (List, Detail, Manual Create, Status Workflow, Print, CSV/XLSX Export) (§17)
- Public Storefront Order Submission & Inquiry Submission & Cart Promo Validation (§17, §18, §19)
- Customers & Consultation Inquiries (§18)
- Promotions & Coupon Codes (§19)
- Showrooms & Global Site Settings (§20)
- Audit Logs & Revision History Restore (§28)
- Backup & Restore Center (§29)
"""

from __future__ import annotations

import csv
import datetime
import html
import io
import json
import math
import uuid
from typing import Any, Optional

import openpyxl
from fastapi import APIRouter, File, HTTPException, Query, Request, UploadFile
from fastapi.responses import FileResponse, HTMLResponse, JSONResponse, StreamingResponse
from pydantic import BaseModel, Field

from cms.backup_service import create_backup, list_backups, restore_backup_file, verify_backup_zip
from cms.db import BACKUPS_DIR, db_session, parse_json_col, row_to_dict, rows_to_list, utc_now_iso
from cms.security import ensure_within_dir, get_client_ip, log_audit, require_admin, safe_filename
from cms.store_bridge import cms_store, format_vnd

router = APIRouter(tags=["admin-commerce"])


# ---------------------------------------------------------------------------
# DASHBOARD & REPORTS (§5 — 100% Real Data from SQLite, ZERO Fake Metrics)
# ---------------------------------------------------------------------------
@router.get("/api/admin/dashboard")
async def admin_dashboard(request: Request, range_type: str = Query("day")):
    require_admin(request, "dashboard.view")
    with db_session() as conn:
        p_stats = row_to_dict(
            conn.execute(
                """
                SELECT
                    COUNT(*) AS total_products,
                    SUM(CASE WHEN status = 'published' THEN 1 ELSE 0 END) AS published_products,
                    SUM(CASE WHEN status IN ('hidden', 'draft', 'archived') THEN 1 ELSE 0 END) AS hidden_products,
                    SUM(CASE WHEN featured_image = '' OR featured_image LIKE '%no-image%' THEN 1 ELSE 0 END) AS missing_image_products,
                    SUM(CASE WHEN is_featured = 1 THEN 1 ELSE 0 END) AS featured_products
                FROM products WHERE is_deleted = 0
                """
            ).fetchone()
        )
        inv_stats = row_to_dict(
            conn.execute(
                """
                SELECT
                    SUM(CASE WHEN v.inventory_status = 'out_of_stock' THEN 1 ELSE 0 END) AS out_of_stock_variants,
                    SUM(CASE WHEN v.inventory_quantity IS NOT NULL AND v.inventory_quantity > 0 AND v.inventory_quantity <= v.low_stock_threshold THEN 1 ELSE 0 END) AS low_stock_variants,
                    SUM(CASE WHEN v.inventory_status != 'untracked' THEN 1 ELSE 0 END) AS tracked_variants
                FROM product_variants v
                JOIN products p ON p.id = v.product_id
                WHERE p.is_deleted = 0
                """
            ).fetchone()
        )
        collections_count = conn.execute("SELECT COUNT(*) FROM collections WHERE is_deleted = 0").fetchone()[0]
        brands_count = conn.execute("SELECT COUNT(*) FROM brands").fetchone()[0]
        articles_count = conn.execute("SELECT COUNT(*) FROM articles WHERE is_deleted = 0").fetchone()[0]
        pages_count = conn.execute("SELECT COUNT(*) FROM pages WHERE is_deleted = 0").fetchone()[0]
        customers_count = conn.execute("SELECT COUNT(*) FROM customers").fetchone()[0]
        new_inquiries = conn.execute("SELECT COUNT(*) FROM inquiries WHERE status = 'new'").fetchone()[0]
        total_inquiries = conn.execute("SELECT COUNT(*) FROM inquiries").fetchone()[0]
        active_promos = conn.execute("SELECT COUNT(*) FROM promotions WHERE is_active = 1").fetchone()[0]

        order_stats = row_to_dict(
            conn.execute(
                """
                SELECT
                    COUNT(*) AS total_orders,
                    SUM(CASE WHEN status = 'pending' THEN 1 ELSE 0 END) AS new_orders,
                    SUM(CASE WHEN status = 'completed' THEN 1 ELSE 0 END) AS completed_orders,
                    COALESCE(SUM(CASE WHEN status != 'cancelled' THEN total_vnd ELSE 0 END), 0) AS valid_revenue_vnd
                FROM orders
                """
            ).fetchone()
        )

        # Real order time-series (empty array if no orders yet — never fake data!)
        grp_expr = {
            "day": "substr(created_at, 1, 10)",
            "week": "strftime('%Y-W%W', created_at)",
            "month": "substr(created_at, 1, 7)",
        }.get(range_type, "substr(created_at, 1, 10)")
        chart_rows = rows_to_list(
            conn.execute(
                f"""
                SELECT {grp_expr} AS bucket,
                       COUNT(*) AS order_count,
                       COALESCE(SUM(CASE WHEN status != 'cancelled' THEN total_vnd ELSE 0 END), 0) AS revenue_vnd
                FROM orders
                GROUP BY bucket
                ORDER BY bucket ASC
                LIMIT 30
                """
            ).fetchall()
        )

        recent_orders = rows_to_list(
            conn.execute("SELECT id, order_code, customer_name, customer_phone, total_vnd, status, payment_method, created_at FROM orders ORDER BY id DESC LIMIT 8").fetchall()
        )
        recent_inquiries = rows_to_list(
            conn.execute("SELECT id, full_name, phone, product_title, subject, status, created_at FROM inquiries ORDER BY id DESC LIMIT 6").fetchall()
        )
        recent_audit = rows_to_list(
            conn.execute("SELECT id, username, action, entity_type, entity_id, summary, created_at FROM audit_logs ORDER BY id DESC LIMIT 12").fetchall()
        )

        # Catalog breakdown by top brands & product types (real data!)
        top_vendors = rows_to_list(
            conn.execute(
                "SELECT vendor, COUNT(*) AS cnt FROM products WHERE is_deleted = 0 AND vendor != '' GROUP BY vendor ORDER BY cnt DESC LIMIT 8"
            ).fetchall()
        )

    return {
        "metrics": {
            **(p_stats or {}),
            **(inv_stats or {}),
            **(order_stats or {}),
            "collections_count": collections_count,
            "brands_count": brands_count,
            "articles_count": articles_count,
            "pages_count": pages_count,
            "customers_count": customers_count,
            "new_inquiries": new_inquiries,
            "total_inquiries": total_inquiries,
            "active_promos": active_promos,
            "active_carts": sum(1 for c in cms_store.carts.values() if sum(c.values()) > 0),
        },
        "chart": chart_rows,
        "top_vendors": top_vendors,
        "recent_orders": recent_orders,
        "recent_inquiries": recent_inquiries,
        "recent_audit": recent_audit,
    }


@router.get("/api/admin/reports")
async def admin_reports(request: Request, period: str = Query("month")):
    require_admin(request, "reports.view")
    grp = {"day": "substr(created_at, 1, 10)", "week": "strftime('%Y-W%W', created_at)", "month": "substr(created_at, 1, 7)"}.get(period, "substr(created_at, 1, 7)")
    with db_session() as conn:
        order_series = rows_to_list(
            conn.execute(
                f"""
                SELECT {grp} AS period,
                       COUNT(*) AS total_orders,
                       SUM(CASE WHEN status = 'completed' THEN 1 ELSE 0 END) AS completed_orders,
                       SUM(CASE WHEN status = 'cancelled' THEN 1 ELSE 0 END) AS cancelled_orders,
                       COALESCE(SUM(CASE WHEN status != 'cancelled' THEN total_vnd ELSE 0 END), 0) AS revenue_vnd
                FROM orders GROUP BY period ORDER BY period DESC LIMIT 24
                """
            ).fetchall()
        )
        top_ordered = rows_to_list(
            conn.execute(
                """
                SELECT oi.product_id, oi.product_title, SUM(oi.quantity) AS total_qty, SUM(oi.line_total_vnd) AS total_sales_vnd
                FROM order_items oi
                JOIN orders o ON o.id = oi.order_id
                WHERE o.status != 'cancelled'
                GROUP BY oi.product_id, oi.product_title
                ORDER BY total_sales_vnd DESC LIMIT 15
                """
            ).fetchall()
        )
        by_type = rows_to_list(
            conn.execute(
                "SELECT product_type, COUNT(*) AS cnt, AVG(CASE WHEN price_vnd > 0 THEN price_vnd END) AS avg_price FROM products WHERE is_deleted = 0 AND product_type != '' GROUP BY product_type ORDER BY cnt DESC LIMIT 15"
            ).fetchall()
        )
        price_tiers = row_to_dict(
            conn.execute(
                """
                SELECT
                    SUM(CASE WHEN price_vnd <= 0 OR is_contact_price = 1 THEN 1 ELSE 0 END) AS contact_price,
                    SUM(CASE WHEN price_vnd > 0 AND price_vnd < 10000000 THEN 1 ELSE 0 END) AS under_10m,
                    SUM(CASE WHEN price_vnd >= 10000000 AND price_vnd < 25000000 THEN 1 ELSE 0 END) AS p10_25m,
                    SUM(CASE WHEN price_vnd >= 25000000 AND price_vnd < 50000000 THEN 1 ELSE 0 END) AS p25_50m,
                    SUM(CASE WHEN price_vnd >= 50000000 AND price_vnd < 100000000 THEN 1 ELSE 0 END) AS p50_100m,
                    SUM(CASE WHEN price_vnd >= 100000000 THEN 1 ELSE 0 END) AS over_100m
                FROM products WHERE is_deleted = 0
                """
            ).fetchone()
        )
    return {"order_series": order_series, "top_ordered": top_ordered, "by_type": by_type, "price_tiers": price_tiers}


# ---------------------------------------------------------------------------
# ORDERS MANAGEMENT (§17)
# ---------------------------------------------------------------------------
def _generate_order_code() -> str:
    return f"PMB-{datetime.datetime.now().strftime('%y%m%d')}-{uuid.uuid4().hex[:4].upper()}"


def _upsert_customer(conn, full_name: str, phone: str, email: str, address: str) -> int:
    now = utc_now_iso()
    phone_c = (phone or "").strip()
    email_c = (email or "").strip()
    existing = None
    if phone_c:
        existing = conn.execute("SELECT id FROM customers WHERE phone = ?", (phone_c,)).fetchone()
    if not existing and email_c:
        existing = conn.execute("SELECT id FROM customers WHERE lower(email) = lower(?)", (email_c,)).fetchone()
    if existing:
        conn.execute(
            "UPDATE customers SET full_name = COALESCE(NULLIF(?, ''), full_name), email = COALESCE(NULLIF(?, ''), email), address = COALESCE(NULLIF(?, ''), address), updated_at = ? WHERE id = ?",
            (full_name.strip(), email_c, address.strip(), now, existing["id"]),
        )
        return int(existing["id"])
    cur = conn.execute(
        "INSERT INTO customers (full_name, phone, email, address, customer_group, care_status, created_at, updated_at) VALUES (?, ?, ?, ?, 'standard', 'new', ?, ?)",
        (full_name.strip() or "Khách hàng", phone_c, email_c, address.strip(), now, now),
    )
    return int(cur.lastrowid)


@router.get("/api/admin/orders")
async def list_orders(
    request: Request,
    q: str = Query(""),
    status: str = Query("all"),
    payment_status: str = Query("all"),
    page: int = Query(1, ge=1),
    limit: int = Query(25, ge=1, le=100),
):
    require_admin(request, "orders.view")
    where = ["1=1"]
    params: list[Any] = []
    if q.strip():
        like = f"%{q.strip()}%"
        where.append("(order_code LIKE ? OR customer_name LIKE ? OR customer_phone LIKE ? OR customer_email LIKE ?)")
        params.extend([like, like, like, like])
    if status and status != "all":
        where.append("status = ?")
        params.append(status)
    if payment_status and payment_status != "all":
        where.append("payment_status = ?")
        params.append(payment_status)
    where_sql = " AND ".join(where)
    with db_session() as conn:
        total = conn.execute(f"SELECT COUNT(*) FROM orders WHERE {where_sql}", params).fetchone()[0]
        rows = rows_to_list(
            conn.execute(
                f"""
                SELECT o.*, (SELECT COALESCE(SUM(quantity), 0) FROM order_items oi WHERE oi.order_id = o.id) AS item_count
                FROM orders o WHERE {where_sql} ORDER BY o.id DESC LIMIT ? OFFSET ?
                """,
                params + [limit, (page - 1) * limit],
            ).fetchall()
        )
    return {"items": rows, "total": total, "page": page, "total_pages": max(1, math.ceil(total / limit))}


@router.get("/api/admin/orders/{order_id}")
async def get_order_detail(order_id: int, request: Request):
    require_admin(request, "orders.view")
    with db_session() as conn:
        row = conn.execute("SELECT * FROM orders WHERE id = ?", (order_id,)).fetchone()
        if not row:
            raise HTTPException(status_code=404, detail="Không tìm thấy đơn hàng.")
        d = row_to_dict(row)
        d["items"] = rows_to_list(conn.execute("SELECT * FROM order_items WHERE order_id = ?", (order_id,)).fetchall())
    return d


class OrderItemIn(BaseModel):
    product_id: Optional[int] = None
    variant_id: Optional[int] = None
    product_title: str = ""
    variant_title: str = ""
    sku: str = ""
    unit_price_vnd: Optional[int] = None
    quantity: int = Field(1, ge=1)


class OrderCreateBody(BaseModel):
    customer_name: str = Field(..., min_length=1, max_length=150)
    customer_phone: str = Field(..., min_length=6, max_length=30)
    customer_email: str = ""
    shipping_address: str = ""
    note: str = ""
    internal_note: str = ""
    payment_method: str = "cod"  # cod | bank_transfer | showroom
    shipping_fee_vnd: int = 0
    discount_vnd: int = 0
    promo_code: str = ""
    items: list[OrderItemIn] = Field(..., min_length=1)


@router.post("/api/admin/orders")
async def admin_create_order(body: OrderCreateBody, request: Request):
    user = require_admin(request, "orders.create")
    now = utc_now_iso()
    code = _generate_order_code()

    resolved_items = []
    subtotal = 0
    for it in body.items:
        title = it.product_title
        vtitle = it.variant_title
        sku = it.sku
        img = "/assets/images/no-image.png"
        unit_p = it.unit_price_vnd
        orig_p = unit_p or 0
        pid = it.product_id
        vid = it.variant_id
        if vid and vid in cms_store.variants_by_id:
            p, v = cms_store.variants_by_id[vid]
            pid = p["id"]
            title = title or p["title"]
            vtitle = vtitle or v.get("title", "")
            sku = sku or v.get("sku", "")
            img = p["_featured_image"]
            orig_p = v["price_vnd"]
            if unit_p is None:
                unit_p = v["price_vnd"]
        elif pid and pid in cms_store.products_by_id:
            p = cms_store.products_by_id[pid]
            title = title or p["title"]
            sku = sku or p["_sku"]
            img = p["_featured_image"]
            orig_p = p["_price_vnd"]
            if unit_p is None:
                unit_p = p["_price_vnd"]
        unit_p = max(0, int(unit_p or 0))
        line_total = unit_p * it.quantity
        subtotal += line_total
        resolved_items.append(
            {
                "product_id": pid, "variant_id": vid, "product_title": title or "Sản phẩm",
                "variant_title": vtitle, "sku": sku, "image_url": img,
                "unit_price_vnd": unit_p, "original_price_vnd": orig_p, "quantity": it.quantity, "line_total_vnd": line_total,
            }
        )

    promo_disc = max(0, body.discount_vnd)
    promo_sum = ""
    promo_id_used = None
    if body.promo_code.strip():
        ev = cms_store.evaluate_coupon(body.promo_code, resolved_items)
        if ev["valid"]:
            promo_disc = max(promo_disc, ev["discount_vnd"])
            promo_sum = ev["message"]
            promo_id_used = ev["promo_id"]

    total = max(0, subtotal - promo_disc + max(0, body.shipping_fee_vnd))

    with db_session() as conn:
        cid = _upsert_customer(conn, body.customer_name, body.customer_phone, body.customer_email, body.shipping_address)
        cur = conn.execute(
            """
            INSERT INTO orders (
                order_code, customer_id, customer_name, customer_phone, customer_email, shipping_address,
                note, internal_note, status, payment_method, payment_status, shipping_status,
                subtotal_vnd, discount_vnd, shipping_fee_vnd, total_vnd, promo_code, promo_summary,
                source, created_by, created_at, updated_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, 'confirmed', ?, 'unpaid', 'pending', ?, ?, ?, ?, ?, ?, 'admin', ?, ?, ?)
            """,
            (
                code, cid, body.customer_name.strip(), body.customer_phone.strip(), body.customer_email.strip(),
                body.shipping_address.strip(), body.note.strip(), body.internal_note.strip(), body.payment_method,
                subtotal, promo_disc, max(0, body.shipping_fee_vnd), total, body.promo_code.strip().upper(),
                promo_sum, user["id"], now, now,
            ),
        )
        oid = int(cur.lastrowid)
        for ri in resolved_items:
            conn.execute(
                """
                INSERT INTO order_items (order_id, product_id, variant_id, product_title, variant_title, sku, image_url, unit_price_vnd, original_price_vnd, quantity, line_total_vnd)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (oid, ri["product_id"], ri["variant_id"], ri["product_title"], ri["variant_title"], ri["sku"], ri["image_url"], ri["unit_price_vnd"], ri["original_price_vnd"], ri["quantity"], ri["line_total_vnd"]),
            )
        if promo_id_used:
            conn.execute("UPDATE promotions SET usage_count = usage_count + 1 WHERE id = ?", (promo_id_used,))
        log_audit(conn, user, "order_create", "order", oid, f"Tạo đơn hàng thủ công {code} ({format_vnd(total)})", ip=get_client_ip(request))
    return {"ok": True, "id": oid, "order_code": code, "total_vnd": total}


class OrderPatchBody(BaseModel):
    status: Optional[str] = None           # pending|confirmed|preparing|shipping|completed|cancelled
    payment_status: Optional[str] = None   # unpaid|awaiting_transfer|paid|refunded
    payment_method: Optional[str] = None   # cod|bank_transfer|showroom
    shipping_status: Optional[str] = None  # pending|packed|in_transit|delivered|returned
    note: Optional[str] = None
    internal_note: Optional[str] = None
    shipping_address: Optional[str] = None


@router.patch("/api/admin/orders/{order_id}")
async def update_order(order_id: int, body: OrderPatchBody, request: Request):
    user = require_admin(request, "orders.edit")
    now = utc_now_iso()
    with db_session() as conn:
        old = conn.execute("SELECT * FROM orders WHERE id = ?", (order_id,)).fetchone()
        if not old:
            raise HTTPException(status_code=404, detail="Không tìm thấy đơn hàng.")
        updates: dict[str, Any] = {"updated_at": now}
        for field in ("status", "payment_status", "payment_method", "shipping_status", "note", "internal_note", "shipping_address"):
            val = getattr(body, field)
            if val is not None:
                updates[field] = val.strip() if isinstance(val, str) else val
        set_sql = ", ".join(f"{k} = ?" for k in updates.keys())
        conn.execute(f"UPDATE orders SET {set_sql} WHERE id = ?", list(updates.values()) + [order_id])
        log_audit(conn, user, "order_update", "order", order_id, f"Cập nhật đơn {old['order_code']}: {updates}", old_value={"status": old["status"]}, new_value=updates, ip=get_client_ip(request))
    return {"ok": True}


@router.get("/api/admin/orders/{order_id}/print", response_class=HTMLResponse)
async def print_order_invoice(order_id: int, request: Request):
    require_admin(request, "orders.view")
    with db_session() as conn:
        o = row_to_dict(conn.execute("SELECT * FROM orders WHERE id = ?", (order_id,)).fetchone())
        if not o:
            raise HTTPException(status_code=404, detail="Không tìm thấy đơn hàng.")
        items = rows_to_list(conn.execute("SELECT * FROM order_items WHERE order_id = ?", (order_id,)).fetchall())
    s = cms_store.site_settings
    rows_html = "".join(
        f"<tr><td>{idx}</td><td>{html.escape(it['product_title'])}{' — ' + html.escape(it['variant_title']) if it.get('variant_title') and it['variant_title'] != 'Default Title' else ''}</td>"
        f"<td>{html.escape(it.get('sku') or '')}</td><td style='text-align:right'>{format_vnd(it['unit_price_vnd'])}</td>"
        f"<td style='text-align:center'>{it['quantity']}</td><td style='text-align:right'>{format_vnd(it['line_total_vnd'])}</td></tr>"
        for idx, it in enumerate(items, start=1)
    )
    return HTMLResponse(
        f"""<!DOCTYPE html><html lang="vi"><head><meta charset="utf-8"><title>Đơn hàng {html.escape(o['order_code'])}</title>
<style>body{{font-family:Arial,sans-serif;max-width:820px;margin:28px auto;color:#191919;padding:0 18px}}h1{{margin:0;color:#801C25}}table{{width:100%;border-collapse:collapse;margin:18px 0}}th,td{{border:1px solid #ddd;padding:8px 10px;font-size:13px}}th{{background:#f5f5f5;text-align:left}}.meta{{display:grid;grid-template-columns:1fr 1fr;gap:14px;margin:16px 0;font-size:13px}}@media print{{.no-print{{display:none}}}}</style></head>
<body><div class="no-print" style="margin-bottom:14px"><button onclick="window.print()" style="padding:8px 16px;background:#801C25;color:#fff;border:0;cursor:pointer">In phiếu đơn hàng</button></div>
<h1>{html.escape(str(s.get('business_name', 'PIANO MIỀN BẮC')))}</h1>
<div>Hotline: {html.escape(str(s.get('hotline', '')))} · Địa chỉ: {html.escape(str(s.get('address', '')))}</div>
<hr><h2>PHIẾU ĐƠN HÀNG #{html.escape(o['order_code'])}</h2>
<div class="meta"><div><strong>Khách hàng:</strong> {html.escape(o['customer_name'])}<br><strong>SĐT:</strong> {html.escape(o['customer_phone'])}<br><strong>Email:</strong> {html.escape(o['customer_email'])}<br><strong>Địa chỉ:</strong> {html.escape(o['shipping_address'])}</div>
<div><strong>Ngày tạo:</strong> {html.escape(o['created_at'])}<br><strong>Trạng thái:</strong> {html.escape(o['status'])}<br><strong>Thanh toán:</strong> {html.escape(o['payment_method'])} ({html.escape(o['payment_status'])})<br><strong>Ghi chú:</strong> {html.escape(o['note'])}</div></div>
<table><thead><tr><th>#</th><th>Sản phẩm</th><th>SKU</th><th style="text-align:right">Đơn giá</th><th style="text-align:center">SL</th><th style="text-align:right">Thành tiền</th></tr></thead><tbody>{rows_html}</tbody></table>
<div style="text-align:right;font-size:14px;line-height:1.8">
Tạm tính: <strong>{format_vnd(o['subtotal_vnd'])}</strong><br>
Giảm giá: <strong>-{format_vnd(o['discount_vnd'])}</strong><br>
Phí vận chuyển: <strong>{format_vnd(o['shipping_fee_vnd'])}</strong><br>
<span style="font-size:18px;color:#801C25">TỔNG CỘNG: <strong>{format_vnd(o['total_vnd'])}</strong></span></div></body></html>"""
    )


@router.get("/api/admin/orders/export/file")
async def export_orders(request: Request, fmt: str = Query("xlsx")):
    require_admin(request, "orders.export")
    with db_session() as conn:
        rows = rows_to_list(conn.execute("SELECT order_code, customer_name, customer_phone, customer_email, shipping_address, status, payment_method, payment_status, shipping_status, subtotal_vnd, discount_vnd, total_vnd, promo_code, created_at FROM orders ORDER BY id DESC").fetchall())
    headers = ["order_code", "customer_name", "customer_phone", "customer_email", "shipping_address", "status", "payment_method", "payment_status", "shipping_status", "subtotal_vnd", "discount_vnd", "total_vnd", "promo_code", "created_at"]
    if fmt == "csv":
        buf = io.StringIO()
        w = csv.DictWriter(buf, fieldnames=headers)
        w.writeheader()
        for r in rows:
            w.writerow({h: r.get(h, "") for h in headers})
        return StreamingResponse(io.BytesIO(("\ufeff" + buf.getvalue()).encode("utf-8")), media_type="text/csv; charset=utf-8", headers={"Content-Disposition": 'attachment; filename="orders.csv"'})
    wb = openpyxl.Workbook()
    ws = wb.active
    ws.title = "Orders"
    ws.append(headers)
    for r in rows:
        ws.append([r.get(h, "") for h in headers])
    out = io.BytesIO()
    wb.save(out)
    out.seek(0)
    return StreamingResponse(out, media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet", headers={"Content-Disposition": 'attachment; filename="orders.xlsx"'})


# ---------------------------------------------------------------------------
# PUBLIC STOREFRONT ENDPOINTS: REAL ORDER SUBMISSION, INQUIRY & PROMO CODE
# (Never exposes private customer/order/cost data!)
# ---------------------------------------------------------------------------
class StorefrontOrderBody(BaseModel):
    customer_name: str = Field(..., min_length=2, max_length=120)
    customer_phone: str = Field(..., min_length=8, max_length=24)
    customer_email: str = Field("", max_length=120)
    shipping_address: str = Field(..., min_length=4, max_length=300)
    payment_method: str = Field("cod")  # cod | bank_transfer | showroom
    note: str = Field("", max_length=600)
    promo_code: str = Field("", max_length=60)


@router.post("/api/storefront/cart/promo")
async def storefront_apply_promo(request: Request):
    body = await request.json()
    code = str(body.get("code") or "").strip().upper()
    sid = request.cookies.get("pmb_sid")
    cart = cms_store.carts.get(sid or "", {})
    if not code:
        if sid:
            cms_store.cart_promos.pop(sid, None)
        return {"ok": True, "valid": False, "discount_vnd": 0, "message": "Đã gỡ mã giảm giá."}
    items = []
    for vid, qty in cart.items():
        if qty > 0 and vid in cms_store.variants_by_id:
            p, v = cms_store.variants_by_id[vid]
            items.append({"product_id": p["id"], "unit_price_vnd": v["price_vnd"], "quantity": qty})
    ev = cms_store.evaluate_coupon(code, items)
    if ev["valid"] and sid:
        cms_store.cart_promos[sid] = code
    return {"ok": True, **ev}


@router.post("/api/storefront/orders")
async def storefront_submit_order(body: StorefrontOrderBody, request: Request):
    sid = request.cookies.get("pmb_sid")
    cart = cms_store.carts.get(sid or "", {})
    if not cart or sum(cart.values()) <= 0:
        raise HTTPException(status_code=400, detail="Giỏ hàng hiện đang trống.")

    pm = body.payment_method if body.payment_method in ("cod", "bank_transfer", "showroom") else "cod"
    items_list = []
    subtotal = 0
    for vid, qty in list(cart.items()):
        if qty <= 0 or vid not in cms_store.variants_by_id:
            continue
        p, v = cms_store.variants_by_id[vid]
        unit_p = int(v["price_vnd"])
        line_total = unit_p * qty
        subtotal += line_total
        items_list.append(
            {
                "product_id": p["id"], "variant_id": vid, "product_title": p["title"],
                "variant_title": v.get("title", ""), "sku": v.get("sku", ""), "image_url": p["_featured_image"],
                "unit_price_vnd": unit_p, "original_price_vnd": int(v.get("base_price_vnd", unit_p)),
                "quantity": qty, "line_total_vnd": line_total,
            }
        )
    if not items_list:
        raise HTTPException(status_code=400, detail="Không có sản phẩm hợp lệ trong giỏ hàng.")

    code_in = body.promo_code.strip().upper() or (cms_store.cart_promos.get(sid or "", ""))
    ev = cms_store.evaluate_coupon(code_in, items_list) if code_in else {"valid": False, "discount_vnd": 0, "message": "", "promo_id": None}
    disc = ev["discount_vnd"] if ev["valid"] else 0
    total = max(0, subtotal - disc)
    order_code = _generate_order_code()
    now = utc_now_iso()
    pay_status = "awaiting_transfer" if pm == "bank_transfer" else "unpaid"

    with db_session() as conn:
        cid = _upsert_customer(conn, body.customer_name, body.customer_phone, body.customer_email, body.shipping_address)
        cur = conn.execute(
            """
            INSERT INTO orders (
                order_code, customer_id, customer_name, customer_phone, customer_email, shipping_address,
                note, status, payment_method, payment_status, shipping_status,
                subtotal_vnd, discount_vnd, shipping_fee_vnd, total_vnd, promo_code, promo_summary,
                source, created_at, updated_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, 'pending', ?, ?, 'pending', ?, ?, 0, ?, ?, ?, 'storefront', ?, ?)
            """,
            (
                order_code, cid, body.customer_name.strip(), body.customer_phone.strip(),
                body.customer_email.strip(), body.shipping_address.strip(), body.note.strip(),
                pm, pay_status, subtotal, disc, total,
                code_in if ev["valid"] else "", ev["message"] if ev["valid"] else "", now, now,
            ),
        )
        oid = int(cur.lastrowid)
        for it in items_list:
            conn.execute(
                """
                INSERT INTO order_items (order_id, product_id, variant_id, product_title, variant_title, sku, image_url, unit_price_vnd, original_price_vnd, quantity, line_total_vnd)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (oid, it["product_id"], it["variant_id"], it["product_title"], it["variant_title"], it["sku"], it["image_url"], it["unit_price_vnd"], it["original_price_vnd"], it["quantity"], it["line_total_vnd"]),
            )
        if ev.get("promo_id"):
            conn.execute("UPDATE promotions SET usage_count = usage_count + 1 WHERE id = ?", (ev["promo_id"],))
        log_audit(conn, None, "storefront_order", "order", oid, f"Khách đặt đơn {order_code} ({format_vnd(total)}, {pm})", ip=get_client_ip(request))

    cart.clear()
    if sid:
        cms_store.cart_promos.pop(sid, None)
    return {
        "ok": True,
        "order_code": order_code,
        "status": "pending",
        "payment_method": pm,
        "payment_status": pay_status,
        "total_vnd": total,
        "total_formatted": format_vnd(total),
        "bank_transfer_info": cms_store.site_settings.get("bank_transfer_info", "") if pm == "bank_transfer" else "",
        "message": f"Đã tiếp nhận đơn hàng {order_code}. Nhân viên Piano Miền Bắc sẽ gọi xác nhận và kiểm định đàn trước khi giao.",
    }


class StorefrontInquiryBody(BaseModel):
    full_name: str = Field(..., min_length=2, max_length=120)
    phone: str = Field(..., min_length=8, max_length=24)
    email: str = Field("", max_length=120)
    product_id: Optional[int] = None
    product_title: str = Field("", max_length=220)
    subject: str = Field("Yêu cầu tư vấn nhạc cụ", max_length=200)
    message: str = Field("", max_length=1200)
    source: str = Field("contact_form", max_length=40)


@router.post("/api/storefront/inquiries")
async def storefront_submit_inquiry(body: StorefrontInquiryBody, request: Request):
    now = utc_now_iso()
    with db_session() as conn:
        cid = _upsert_customer(conn, body.full_name, body.phone, body.email, "")
        cur = conn.execute(
            """
            INSERT INTO inquiries (customer_id, full_name, phone, email, product_id, product_title, subject, message, source, status, created_at, updated_at)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, 'new', ?, ?)
            """,
            (cid, body.full_name.strip(), body.phone.strip(), body.email.strip(), body.product_id, body.product_title.strip(), body.subject.strip(), body.message.strip(), body.source, now, now),
        )
        iid = int(cur.lastrowid)
        log_audit(conn, None, "storefront_inquiry", "inquiry", iid, f"Yêu cầu tư vấn từ {body.full_name.strip()} ({body.phone.strip()})", ip=get_client_ip(request))
    return {"ok": True, "id": iid, "message": "Đã ghi nhận yêu cầu tư vấn. Tư vấn viên Piano Miền Bắc sẽ liên hệ sớm nhất!"}


# ---------------------------------------------------------------------------
# CUSTOMERS & INQUIRIES (§18)
# ---------------------------------------------------------------------------
@router.get("/api/admin/customers")
async def list_customers(request: Request, q: str = Query(""), group: str = Query("all"), care_status: str = Query("all")):
    require_admin(request, "customers.view")
    where = ["1=1"]
    params: list[Any] = []
    if q.strip():
        like = f"%{q.strip()}%"
        where.append("(full_name LIKE ? OR phone LIKE ? OR email LIKE ? OR address LIKE ?)")
        params.extend([like, like, like, like])
    if group and group != "all":
        where.append("customer_group = ?")
        params.append(group)
    if care_status and care_status != "all":
        where.append("care_status = ?")
        params.append(care_status)
    with db_session() as conn:
        rows = rows_to_list(
            conn.execute(
                f"""
                SELECT c.*,
                       (SELECT COUNT(*) FROM orders o WHERE o.customer_id = c.id) AS order_count,
                       (SELECT COALESCE(SUM(o.total_vnd), 0) FROM orders o WHERE o.customer_id = c.id AND o.status != 'cancelled') AS total_spent_vnd,
                       (SELECT COUNT(*) FROM inquiries i WHERE i.customer_id = c.id) AS inquiry_count
                FROM customers c
                WHERE {' AND '.join(where)}
                ORDER BY c.updated_at DESC, c.id DESC LIMIT 200
                """,
                params,
            ).fetchall()
        )
    return {"items": rows}


@router.get("/api/admin/customers/{customer_id}")
async def get_customer_detail(customer_id: int, request: Request):
    require_admin(request, "customers.view")
    with db_session() as conn:
        c = row_to_dict(conn.execute("SELECT * FROM customers WHERE id = ?", (customer_id,)).fetchone())
        if not c:
            raise HTTPException(status_code=404, detail="Không tìm thấy khách hàng.")
        c["orders"] = rows_to_list(conn.execute("SELECT id, order_code, total_vnd, status, payment_method, created_at FROM orders WHERE customer_id = ? ORDER BY id DESC", (customer_id,)).fetchall())
        c["inquiries"] = rows_to_list(conn.execute("SELECT * FROM inquiries WHERE customer_id = ? ORDER BY id DESC", (customer_id,)).fetchall())
    return c


class CustomerBody(BaseModel):
    full_name: str = Field(..., min_length=1, max_length=150)
    phone: str = ""
    email: str = ""
    address: str = ""
    customer_group: str = "standard"
    care_status: str = "new"
    internal_notes: str = ""


@router.post("/api/admin/customers")
async def create_customer(body: CustomerBody, request: Request):
    user = require_admin(request, "customers.edit")
    now = utc_now_iso()
    with db_session() as conn:
        cur = conn.execute(
            "INSERT INTO customers (full_name, phone, email, address, customer_group, care_status, internal_notes, created_at, updated_at) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
            (body.full_name.strip(), body.phone.strip(), body.email.strip(), body.address.strip(), body.customer_group, body.care_status, body.internal_notes.strip(), now, now),
        )
        cid = int(cur.lastrowid)
        log_audit(conn, user, "customer_create", "customer", cid, f"Thêm khách hàng '{body.full_name}'", ip=get_client_ip(request))
    return {"ok": True, "id": cid}


@router.patch("/api/admin/customers/{customer_id}")
async def update_customer(customer_id: int, body: CustomerBody, request: Request):
    user = require_admin(request, "customers.edit")
    with db_session() as conn:
        if not conn.execute("SELECT id FROM customers WHERE id = ?", (customer_id,)).fetchone():
            raise HTTPException(status_code=404, detail="Không tìm thấy khách hàng.")
        conn.execute(
            "UPDATE customers SET full_name = ?, phone = ?, email = ?, address = ?, customer_group = ?, care_status = ?, internal_notes = ?, updated_at = ? WHERE id = ?",
            (body.full_name.strip(), body.phone.strip(), body.email.strip(), body.address.strip(), body.customer_group, body.care_status, body.internal_notes.strip(), utc_now_iso(), customer_id),
        )
        log_audit(conn, user, "customer_update", "customer", customer_id, f"Cập nhật khách hàng '{body.full_name}'", ip=get_client_ip(request))
    return {"ok": True}


@router.get("/api/admin/customers/export/file")
async def export_customers(request: Request):
    require_admin(request, "customers.export")
    with db_session() as conn:
        rows = rows_to_list(conn.execute("SELECT id, full_name, phone, email, address, customer_group, care_status, created_at FROM customers ORDER BY id DESC").fetchall())
    headers = ["id", "full_name", "phone", "email", "address", "customer_group", "care_status", "created_at"]
    buf = io.StringIO()
    w = csv.DictWriter(buf, fieldnames=headers)
    w.writeheader()
    for r in rows:
        w.writerow(r)
    return StreamingResponse(io.BytesIO(("\ufeff" + buf.getvalue()).encode("utf-8")), media_type="text/csv; charset=utf-8", headers={"Content-Disposition": 'attachment; filename="customers.csv"'})


@router.get("/api/admin/inquiries")
async def list_inquiries(request: Request, status: str = Query("all")):
    require_admin(request, "inquiries.manage")
    where = "WHERE status = ?" if (status and status != "all") else ""
    params = [status] if (status and status != "all") else []
    with db_session() as conn:
        rows = rows_to_list(conn.execute(f"SELECT * FROM inquiries {where} ORDER BY id DESC LIMIT 200", params).fetchall())
    return {"items": rows}


class InquiryPatchBody(BaseModel):
    status: Optional[str] = None
    internal_notes: Optional[str] = None


@router.patch("/api/admin/inquiries/{inquiry_id}")
async def update_inquiry(inquiry_id: int, body: InquiryPatchBody, request: Request):
    user = require_admin(request, "inquiries.manage")
    with db_session() as conn:
        old = conn.execute("SELECT id, full_name FROM inquiries WHERE id = ?", (inquiry_id,)).fetchone()
        if not old:
            raise HTTPException(status_code=404, detail="Không tìm thấy yêu cầu tư vấn.")
        conn.execute(
            "UPDATE inquiries SET status = COALESCE(?, status), internal_notes = COALESCE(?, internal_notes), updated_at = ? WHERE id = ?",
            (body.status, body.internal_notes, utc_now_iso(), inquiry_id),
        )
        log_audit(conn, user, "inquiry_update", "inquiry", inquiry_id, f"Cập nhật tư vấn #{inquiry_id} ({body.status})", ip=get_client_ip(request))
    return {"ok": True}


# ---------------------------------------------------------------------------
# PROMOTIONS & COUPONS (§19)
# ---------------------------------------------------------------------------
@router.get("/api/admin/promotions")
async def list_promotions(request: Request):
    require_admin(request, "dashboard.view")
    with db_session() as conn:
        rows = rows_to_list(conn.execute("SELECT * FROM promotions ORDER BY priority ASC, id DESC").fetchall())
    for r in rows:
        r["scope_ids"] = parse_json_col(r.pop("scope_ids_json", "[]"), [])
    return {"items": rows}


class PromotionBody(BaseModel):
    name: str = Field(..., min_length=1, max_length=200)
    code: Optional[str] = None
    promo_type: str = "percent"  # percent | fixed | gift
    value: int = 0
    scope_type: str = "all"      # all | product | collection | brand
    scope_ids: list[Any] = Field(default_factory=list)
    min_order_vnd: int = 0
    max_discount_vnd: int = 0
    usage_limit: Optional[int] = None
    gift_text: str = ""
    stackable: bool = False
    priority: int = 10
    start_at: Optional[str] = None
    end_at: Optional[str] = None
    is_active: bool = True


@router.post("/api/admin/promotions")
async def create_promotion(body: PromotionBody, request: Request):
    user = require_admin(request, "promotions.manage")
    now = utc_now_iso()
    code_clean = body.code.strip().upper() if body.code and body.code.strip() else None
    with db_session() as conn:
        cur = conn.execute(
            """
            INSERT INTO promotions (
                name, code, promo_type, value, scope_type, scope_ids_json, min_order_vnd, max_discount_vnd,
                usage_limit, usage_count, gift_text, stackable, priority, start_at, end_at, is_active, created_at, updated_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, 0, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                body.name.strip(), code_clean, body.promo_type, max(0, body.value), body.scope_type,
                json.dumps(body.scope_ids, ensure_ascii=False), max(0, body.min_order_vnd),
                max(0, body.max_discount_vnd), body.usage_limit, body.gift_text.strip(),
                1 if body.stackable else 0, body.priority, body.start_at or None, body.end_at or None,
                1 if body.is_active else 0, now, now,
            ),
        )
        pid = int(cur.lastrowid)
        log_audit(conn, user, "promotion_create", "promotion", pid, f"Tạo khuyến mãi '{body.name.strip()}'", ip=get_client_ip(request))
    cms_store.reload()
    return {"ok": True, "id": pid}


@router.patch("/api/admin/promotions/{promo_id}")
async def update_promotion(promo_id: int, body: PromotionBody, request: Request):
    user = require_admin(request, "promotions.manage")
    now = utc_now_iso()
    code_clean = body.code.strip().upper() if body.code and body.code.strip() else None
    with db_session() as conn:
        if not conn.execute("SELECT id FROM promotions WHERE id = ?", (promo_id,)).fetchone():
            raise HTTPException(status_code=404, detail="Không tìm thấy chương trình khuyến mãi.")
        conn.execute(
            """
            UPDATE promotions SET
                name = ?, code = ?, promo_type = ?, value = ?, scope_type = ?, scope_ids_json = ?,
                min_order_vnd = ?, max_discount_vnd = ?, usage_limit = ?, gift_text = ?,
                stackable = ?, priority = ?, start_at = ?, end_at = ?, is_active = ?, updated_at = ?
            WHERE id = ?
            """,
            (
                body.name.strip(), code_clean, body.promo_type, max(0, body.value), body.scope_type,
                json.dumps(body.scope_ids, ensure_ascii=False), max(0, body.min_order_vnd),
                max(0, body.max_discount_vnd), body.usage_limit, body.gift_text.strip(),
                1 if body.stackable else 0, body.priority, body.start_at or None, body.end_at or None,
                1 if body.is_active else 0, now, promo_id,
            ),
        )
        log_audit(conn, user, "promotion_update", "promotion", promo_id, f"Cập nhật khuyến mãi '{body.name.strip()}'", ip=get_client_ip(request))
    cms_store.reload()
    return {"ok": True}


@router.delete("/api/admin/promotions/{promo_id}")
async def delete_promotion(promo_id: int, request: Request):
    user = require_admin(request, "promotions.manage")
    with db_session() as conn:
        conn.execute("DELETE FROM promotions WHERE id = ?", (promo_id,))
        log_audit(conn, user, "promotion_delete", "promotion", promo_id, f"Xóa khuyến mãi #{promo_id}", ip=get_client_ip(request))
    cms_store.reload()
    return {"ok": True}


# ---------------------------------------------------------------------------
# SHOWROOMS & SITE SETTINGS (§20)
# ---------------------------------------------------------------------------
@router.get("/api/admin/showrooms")
async def list_showrooms(request: Request):
    require_admin(request, "dashboard.view")
    with db_session() as conn:
        rows = rows_to_list(conn.execute("SELECT * FROM showrooms ORDER BY sort_order ASC, id ASC").fetchall())
    return {"items": rows}


class ShowroomBody(BaseModel):
    name: str = Field(..., min_length=1, max_length=180)
    address: str = Field(..., min_length=1, max_length=300)
    hotline: str = ""
    hours: str = "8h00 – 21h00"
    image_url: str = ""
    video_url: str = ""
    map_url: str = ""
    sort_order: int = 0
    is_visible: bool = True


@router.post("/api/admin/showrooms")
async def create_showroom(body: ShowroomBody, request: Request):
    user = require_admin(request, "showrooms.manage")
    now = utc_now_iso()
    with db_session() as conn:
        cur = conn.execute(
            "INSERT INTO showrooms (name, address, hotline, hours, image_url, video_url, map_url, sort_order, is_visible, created_at, updated_at) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
            (body.name.strip(), body.address.strip(), body.hotline.strip(), body.hours.strip(), body.image_url.strip(), body.video_url.strip(), body.map_url.strip(), body.sort_order, 1 if body.is_visible else 0, now, now),
        )
        sid = int(cur.lastrowid)
        log_audit(conn, user, "showroom_create", "showroom", sid, f"Thêm showroom '{body.name.strip()}'", ip=get_client_ip(request))
    cms_store.reload()
    return {"ok": True, "id": sid}


@router.patch("/api/admin/showrooms/{showroom_id}")
async def update_showroom(showroom_id: int, body: ShowroomBody, request: Request):
    user = require_admin(request, "showrooms.manage")
    with db_session() as conn:
        conn.execute(
            "UPDATE showrooms SET name = ?, address = ?, hotline = ?, hours = ?, image_url = ?, video_url = ?, map_url = ?, sort_order = ?, is_visible = ?, updated_at = ? WHERE id = ?",
            (body.name.strip(), body.address.strip(), body.hotline.strip(), body.hours.strip(), body.image_url.strip(), body.video_url.strip(), body.map_url.strip(), body.sort_order, 1 if body.is_visible else 0, utc_now_iso(), showroom_id),
        )
        log_audit(conn, user, "showroom_update", "showroom", showroom_id, f"Cập nhật showroom '{body.name.strip()}'", ip=get_client_ip(request))
    cms_store.reload()
    return {"ok": True}


@router.delete("/api/admin/showrooms/{showroom_id}")
async def delete_showroom(showroom_id: int, request: Request):
    user = require_admin(request, "showrooms.manage")
    with db_session() as conn:
        conn.execute("DELETE FROM showrooms WHERE id = ?", (showroom_id,))
        log_audit(conn, user, "showroom_delete", "showroom", showroom_id, f"Xóa showroom #{showroom_id}", ip=get_client_ip(request))
    cms_store.reload()
    return {"ok": True}


@router.get("/api/admin/settings")
async def get_site_settings(request: Request):
    require_admin(request, "dashboard.view")
    return {"settings": cms_store.site_settings}


@router.patch("/api/admin/settings")
async def update_site_settings(request: Request):
    user = require_admin(request, "settings.manage")
    body = await request.json()
    if not isinstance(body, dict):
        raise HTTPException(status_code=400, detail="Payload cấu hình phải là JSON object.")
    now = utc_now_iso()
    old_snap = dict(cms_store.site_settings)
    with db_session() as conn:
        for k, v in body.items():
            key = str(k).strip()[:80]
            if not key:
                continue
            conn.execute(
                "INSERT INTO site_settings (key, value_json, group_name, updated_at) VALUES (?, ?, 'general', ?) ON CONFLICT(key) DO UPDATE SET value_json = excluded.value_json, updated_at = excluded.updated_at",
                (key, json.dumps(v, ensure_ascii=False), now),
            )
        log_audit(conn, user, "settings_update", "settings", "site", f"Cập nhật {len(body)} cấu hình website", old_value={k: old_snap.get(k) for k in body.keys()}, new_value=body, ip=get_client_ip(request))
    cms_store.reload()
    return {"ok": True, "settings": cms_store.site_settings}


# ---------------------------------------------------------------------------
# AUDIT LOGS & REVISIONS RESTORE (§28)
# ---------------------------------------------------------------------------
@router.get("/api/admin/audit-logs")
async def list_audit_logs(request: Request, entity_type: str = Query("all"), q: str = Query(""), page: int = Query(1, ge=1), limit: int = Query(40, ge=1, le=200)):
    require_admin(request, "audit.view")
    where = ["1=1"]
    params: list[Any] = []
    if entity_type and entity_type != "all":
        where.append("entity_type = ?")
        params.append(entity_type)
    if q.strip():
        like = f"%{q.strip()}%"
        where.append("(username LIKE ? OR action LIKE ? OR summary LIKE ? OR entity_id LIKE ?)")
        params.extend([like, like, like, like])
    where_sql = " AND ".join(where)
    with db_session() as conn:
        total = conn.execute(f"SELECT COUNT(*) FROM audit_logs WHERE {where_sql}", params).fetchone()[0]
        rows = rows_to_list(
            conn.execute(f"SELECT * FROM audit_logs WHERE {where_sql} ORDER BY id DESC LIMIT ? OFFSET ?", params + [limit, (page - 1) * limit]).fetchall()
        )
    return {"items": rows, "total": total, "page": page, "total_pages": max(1, math.ceil(total / limit))}


@router.get("/api/admin/revisions")
async def list_revisions(request: Request, entity_type: str = Query("all"), entity_id: str = Query(""), limit: int = Query(40, ge=1, le=200)):
    require_admin(request, "audit.view")
    where = ["1=1"]
    params: list[Any] = []
    if entity_type and entity_type != "all":
        where.append("entity_type = ?")
        params.append(entity_type)
    if entity_id:
        where.append("entity_id = ?")
        params.append(entity_id)
    with db_session() as conn:
        rows = rows_to_list(
            conn.execute(f"SELECT id, entity_type, entity_id, summary, username, created_at FROM revisions WHERE {' AND '.join(where)} ORDER BY id DESC LIMIT ?", params + [limit]).fetchall()
        )
    return {"items": rows}


@router.post("/api/admin/revisions/{revision_id}/restore")
async def restore_revision(revision_id: int, request: Request):
    user = require_admin(request, "audit.view")
    now = utc_now_iso()
    with db_session() as conn:
        rev = conn.execute("SELECT * FROM revisions WHERE id = ?", (revision_id,)).fetchone()
        if not rev:
            raise HTTPException(status_code=404, detail="Không tìm thấy phiên bản lịch sử.")
        snap = parse_json_col(rev["snapshot_json"], {})
        etype = rev["entity_type"]
        eid = rev["entity_id"]

        if etype == "product" and isinstance(snap, dict) and "product" in snap:
            p = snap["product"]
            pid = int(p["id"])
            conn.execute(
                """
                UPDATE products SET title = ?, handle = ?, sku = ?, vendor = ?, product_type = ?,
                    short_description = ?, body_html = ?, specs_json = ?, featured_image = ?, images_json = ?,
                    price_vnd = ?, compare_at_price_vnd = ?, sale_price_vnd = ?, is_contact_price = ?, status = ?, updated_at = ?
                WHERE id = ?
                """,
                (
                    p["title"], p["handle"], p["sku"], p["vendor"], p["product_type"],
                    p["short_description"], p["body_html"], p["specs_json"], p["featured_image"], p["images_json"],
                    p["price_vnd"], p["compare_at_price_vnd"], p["sale_price_vnd"], p["is_contact_price"], p["status"], now, pid,
                ),
            )
            for v in snap.get("variants") or []:
                conn.execute(
                    "UPDATE product_variants SET price_vnd = ?, compare_at_price_vnd = ?, sale_price_vnd = ?, sku = ?, updated_at = ? WHERE id = ?",
                    (v["price_vnd"], v["compare_at_price_vnd"], v["sale_price_vnd"], v["sku"], now, v["id"]),
                )
        elif etype == "article":
            conn.execute(
                "UPDATE articles SET title = ?, excerpt = ?, content_html = ?, featured_image = ?, status = ?, updated_at = ? WHERE id = ?",
                (snap["title"], snap["excerpt"], snap["content_html"], snap["featured_image"], snap["status"], now, int(eid)),
            )
        elif etype == "page":
            conn.execute(
                "UPDATE pages SET title = ?, content_html = ?, status = ?, updated_at = ? WHERE id = ?",
                (snap["title"], snap["content_html"], snap["status"], now, int(eid)),
            )
        elif etype == "banner":
            conn.execute(
                "UPDATE banners SET title = ?, subtitle = ?, cta_text = ?, cta_href = ?, desktop_image = ?, mobile_image = ?, is_active = ?, updated_at = ? WHERE id = ?",
                (snap["title"], snap["subtitle"], snap["cta_text"], snap["cta_href"], snap["desktop_image"], snap["mobile_image"], snap["is_active"], now, int(eid)),
            )
        elif etype == "menu":
            conn.execute("UPDATE menus SET items_json = ?, updated_at = ? WHERE code = ?", (snap["items_json"], now, eid))
        elif etype == "theme":
            conn.execute("UPDATE theme_settings SET settings_json = ?, draft_settings_json = NULL, updated_at = ? WHERE preset_name = ?", (snap["settings_json"], now, eid))
        elif etype == "sections" and isinstance(snap, list):
            for s in snap:
                conn.execute("UPDATE sections SET sort_order = ?, is_visible = ?, settings_json = ?, draft_settings_json = NULL, updated_at = ? WHERE id = ?", (s["sort_order"], s["is_visible"], s["settings_json"], now, s["id"]))
        else:
            raise HTTPException(status_code=400, detail=f"Loại phiên bản '{etype}' chưa hỗ trợ khôi phục tự động.")

        log_audit(conn, user, "revision_restore", etype, eid, f"Khôi phục phiên bản #{revision_id} ({rev['summary']})", ip=get_client_ip(request))
    cms_store.reload()
    return {"ok": True, "entity_type": etype, "entity_id": eid}


# ---------------------------------------------------------------------------
# BACKUP & RESTORE CENTER (§29)
# ---------------------------------------------------------------------------
@router.get("/api/admin/backup")
async def get_backups(request: Request):
    require_admin(request, "backup.manage")
    return {"items": list_backups()}


class BackupCreateBody(BaseModel):
    scope: str = "database"  # database | products | theme | media | full
    note: str = ""


@router.post("/api/admin/backup")
async def create_new_backup(body: BackupCreateBody, request: Request):
    user = require_admin(request, "backup.manage")
    info = create_backup(scope=body.scope, note=body.note, created_by=user["username"])
    with db_session() as conn:
        log_audit(conn, user, "backup_create", "backup", info["filename"], f"Tạo bản sao lưu ({body.scope}): {info['filename']}", ip=get_client_ip(request))
    return {"ok": True, "backup": info}


@router.get("/api/admin/backup/download/{filename}")
async def download_backup(filename: str, request: Request):
    require_admin(request, "backup.manage")
    path = ensure_within_dir(BACKUPS_DIR / filename, BACKUPS_DIR)
    if not path.exists():
        raise HTTPException(status_code=404, detail="Không tìm thấy file sao lưu.")
    return FileResponse(str(path), media_type="application/zip", filename=path.name)


@router.post("/api/admin/backup/upload")
async def upload_backup_zip(request: Request, file: UploadFile = File(...)):
    user = require_admin(request, "backup.manage")
    raw = await file.read()
    if len(raw) > 200 * 1024 * 1024:
        raise HTTPException(status_code=400, detail="File backup vượt quá 200MB.")
    fname = f"uploaded_{safe_filename(file.filename or 'backup')}.zip"
    dest = ensure_within_dir(BACKUPS_DIR / fname, BACKUPS_DIR)
    dest.write_bytes(raw)
    try:
        manifest = verify_backup_zip(dest)
    except HTTPException:
        dest.unlink(missing_ok=True)
        raise
    with db_session() as conn:
        log_audit(conn, user, "backup_upload", "backup", fname, f"Tải lên file sao lưu hợp lệ '{fname}'", ip=get_client_ip(request))
    return {"ok": True, "filename": fname, "manifest": manifest}


@router.post("/api/admin/backup/restore/{filename}")
async def restore_from_backup(filename: str, request: Request):
    user = require_admin(request, "backup.manage")
    if user["role_code"] not in ("owner", "administrator"):
        raise HTTPException(status_code=403, detail="Chỉ Owner hoặc Administrator mới có quyền khôi phục dữ liệu.")
    res = restore_backup_file(filename, restored_by=user["username"])
    cms_store.reload()
    with db_session() as conn:
        log_audit(conn, user, "backup_restore", "backup", filename, f"Khôi phục hệ thống từ '{filename}'", new_value=res, ip=get_client_ip(request))
    return {"ok": True, **res}
