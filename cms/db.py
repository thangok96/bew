"""
SQLite Database Layer & Versioned Migrations for Piano Miền Bắc CMS.

Stores the primary database outside public directories (`storage/pmb_cms.db`),
enforces foreign keys, WAL mode, parameterized queries, and atomic transactions.
"""

from __future__ import annotations

import contextlib
import datetime
import json
import os
import pathlib
import sqlite3
from typing import Any, Iterator

ROOT_DIR = pathlib.Path(__file__).resolve().parent.parent


def _load_dotenv_file(path: pathlib.Path) -> None:
    if not path.exists():
        return
    for raw_line in path.read_text(encoding="utf-8", errors="ignore").splitlines():
        line = raw_line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        k, v = line.split("=", 1)
        k = k.strip()
        v = v.strip().strip('"').strip("'")
        if k and k not in os.environ:
            os.environ[k] = v


_load_dotenv_file(ROOT_DIR / ".env.local")
_load_dotenv_file(ROOT_DIR / ".env")

IS_VERCEL = bool(os.environ.get("VERCEL") or os.environ.get("VERCEL_ENV"))
TURSO_DATABASE_URL = os.environ.get("TURSO_DATABASE_URL", "").strip()
TURSO_AUTH_TOKEN = os.environ.get("TURSO_AUTH_TOKEN", "").strip()
USE_TURSO = bool(TURSO_DATABASE_URL and TURSO_AUTH_TOKEN)
MEDIA_CDN_BASE_URL = os.environ.get("MEDIA_CDN_BASE_URL", "").strip().rstrip("/")

STORAGE_DIR = pathlib.Path("/tmp/pmb_storage") if IS_VERCEL else (ROOT_DIR / "storage")
BACKUPS_DIR = STORAGE_DIR / "backups"
MEDIA_TRASH_DIR = STORAGE_DIR / "media_trash"
MEDIA_THUMBS_DIR = STORAGE_DIR / "media_thumbs"
DB_PATH = STORAGE_DIR / "pmb_cms.db"


def utc_now_iso() -> str:
    return datetime.datetime.now(datetime.timezone.utc).replace(microsecond=0).isoformat()


def ensure_storage_dirs() -> None:
    STORAGE_DIR.mkdir(parents=True, exist_ok=True)
    BACKUPS_DIR.mkdir(parents=True, exist_ok=True)
    MEDIA_TRASH_DIR.mkdir(parents=True, exist_ok=True)
    MEDIA_THUMBS_DIR.mkdir(parents=True, exist_ok=True)
    if not IS_VERCEL:
        (ROOT_DIR / "media" / "uploads").mkdir(parents=True, exist_ok=True)
        (ROOT_DIR / "media" / "originals").mkdir(parents=True, exist_ok=True)
    else:
        (STORAGE_DIR / "uploads").mkdir(parents=True, exist_ok=True)
        (STORAGE_DIR / "originals").mkdir(parents=True, exist_ok=True)


def get_connection(db_path: pathlib.Path | None = None):
    ensure_storage_dirs()
    if USE_TURSO and db_path is None:
        from cms.turso_driver import TursoConnection

        conn = TursoConnection(TURSO_DATABASE_URL, TURSO_AUTH_TOKEN)
        conn.execute("PRAGMA foreign_keys = ON;")
        return conn
    path = db_path or DB_PATH
    conn = sqlite3.connect(str(path), timeout=30.0, check_same_thread=False)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON;")
    conn.execute("PRAGMA journal_mode = WAL;")
    conn.execute("PRAGMA synchronous = NORMAL;")
    conn.execute("PRAGMA busy_timeout = 10000;")
    return conn


@contextlib.contextmanager
def db_session(db_path: pathlib.Path | None = None) -> Iterator[sqlite3.Connection]:
    conn = get_connection(db_path)
    try:
        yield conn
        conn.commit()
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()


def row_to_dict(row: sqlite3.Row | None) -> dict[str, Any] | None:
    if row is None:
        return None
    return {k: row[k] for k in row.keys()}


def rows_to_list(rows: list[sqlite3.Row]) -> list[dict[str, Any]]:
    return [{k: r[k] for k in r.keys()} for r in rows]


def parse_json_col(val: Any, default: Any) -> Any:
    if val is None or val == "":
        return default
    if isinstance(val, (dict, list)):
        return val
    try:
        return json.loads(val)
    except Exception:
        return default


# ---------------------------------------------------------------------------
# Versioned Schema Migrations
# ---------------------------------------------------------------------------
MIGRATION_001_SQL = """
CREATE TABLE IF NOT EXISTS schema_migrations (
    version INTEGER PRIMARY KEY,
    name TEXT NOT NULL,
    applied_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS roles (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    code TEXT NOT NULL UNIQUE,
    name TEXT NOT NULL,
    description TEXT DEFAULT '',
    permissions_json TEXT NOT NULL DEFAULT '[]',
    is_system INTEGER NOT NULL DEFAULT 1,
    created_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS users (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    username TEXT NOT NULL UNIQUE,
    email TEXT DEFAULT '',
    full_name TEXT NOT NULL DEFAULT '',
    password_hash TEXT NOT NULL,
    role_id INTEGER NOT NULL REFERENCES roles(id),
    custom_permissions_json TEXT DEFAULT NULL,
    is_active INTEGER NOT NULL DEFAULT 1,
    failed_login_attempts INTEGER NOT NULL DEFAULT 0,
    locked_until TEXT DEFAULT NULL,
    last_login_at TEXT DEFAULT NULL,
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS sessions (
    token_hash TEXT PRIMARY KEY,
    user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    csrf_token TEXT NOT NULL,
    ip_address TEXT DEFAULT '',
    user_agent TEXT DEFAULT '',
    expires_at TEXT NOT NULL,
    created_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_sessions_user ON sessions(user_id);
CREATE INDEX IF NOT EXISTS idx_sessions_expires ON sessions(expires_at);

CREATE TABLE IF NOT EXISTS login_rate_limits (
    rate_key TEXT PRIMARY KEY,
    attempts INTEGER NOT NULL DEFAULT 0,
    window_start TEXT NOT NULL,
    blocked_until TEXT DEFAULT NULL
);

CREATE TABLE IF NOT EXISTS brands (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    name TEXT NOT NULL UNIQUE,
    slug TEXT NOT NULL UNIQUE,
    logo_url TEXT DEFAULT '',
    banner_url TEXT DEFAULT '',
    description TEXT DEFAULT '',
    sort_order INTEGER NOT NULL DEFAULT 0,
    is_visible INTEGER NOT NULL DEFAULT 1,
    seo_title TEXT DEFAULT '',
    seo_description TEXT DEFAULT '',
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS collections (
    id INTEGER PRIMARY KEY,
    handle TEXT NOT NULL UNIQUE,
    title TEXT NOT NULL,
    parent_id INTEGER DEFAULT NULL REFERENCES collections(id) ON DELETE SET NULL,
    description TEXT DEFAULT '',
    image_url TEXT DEFAULT '',
    banner_url TEXT DEFAULT '',
    rule_type TEXT NOT NULL DEFAULT 'smart',
    rules_json TEXT NOT NULL DEFAULT '{}',
    sort_order INTEGER NOT NULL DEFAULT 0,
    is_visible INTEGER NOT NULL DEFAULT 1,
    is_deleted INTEGER NOT NULL DEFAULT 0,
    seo_title TEXT DEFAULT '',
    seo_description TEXT DEFAULT '',
    canonical_url TEXT DEFAULT '',
    og_title TEXT DEFAULT '',
    og_description TEXT DEFAULT '',
    og_image TEXT DEFAULT '',
    noindex INTEGER NOT NULL DEFAULT 0,
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_collections_parent ON collections(parent_id);

CREATE TABLE IF NOT EXISTS products (
    id INTEGER PRIMARY KEY,
    handle TEXT NOT NULL UNIQUE,
    title TEXT NOT NULL,
    model TEXT DEFAULT '',
    sku TEXT DEFAULT '',
    vendor TEXT DEFAULT '',
    brand_id INTEGER DEFAULT NULL REFERENCES brands(id) ON DELETE SET NULL,
    product_type TEXT DEFAULT '',
    primary_collection_id INTEGER DEFAULT NULL REFERENCES collections(id) ON DELETE SET NULL,
    condition TEXT NOT NULL DEFAULT 'unspecified',
    short_description TEXT DEFAULT '',
    body_html TEXT DEFAULT '',
    specs_json TEXT NOT NULL DEFAULT '{}',
    origin TEXT DEFAULT '',
    color TEXT DEFAULT '',
    dimensions TEXT DEFAULT '',
    weight TEXT DEFAULT '',
    warranty TEXT DEFAULT '',
    featured_image TEXT DEFAULT '',
    images_json TEXT NOT NULL DEFAULT '[]',
    video_url TEXT DEFAULT '',
    tags_json TEXT NOT NULL DEFAULT '[]',
    options_json TEXT NOT NULL DEFAULT '[]',
    price_vnd INTEGER NOT NULL DEFAULT 0,
    compare_at_price_vnd INTEGER NOT NULL DEFAULT 0,
    sale_price_vnd INTEGER NOT NULL DEFAULT 0,
    cost_price_vnd INTEGER DEFAULT NULL,
    is_contact_price INTEGER NOT NULL DEFAULT 0,
    is_featured INTEGER NOT NULL DEFAULT 0,
    status TEXT NOT NULL DEFAULT 'published',
    is_deleted INTEGER NOT NULL DEFAULT 0,
    seo_title TEXT DEFAULT '',
    seo_description TEXT DEFAULT '',
    canonical_url TEXT DEFAULT '',
    og_title TEXT DEFAULT '',
    og_description TEXT DEFAULT '',
    og_image TEXT DEFAULT '',
    noindex INTEGER NOT NULL DEFAULT 0,
    sort_order INTEGER NOT NULL DEFAULT 0,
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_products_status ON products(status, is_deleted);
CREATE INDEX IF NOT EXISTS idx_products_vendor ON products(vendor);
CREATE INDEX IF NOT EXISTS idx_products_type ON products(product_type);
CREATE INDEX IF NOT EXISTS idx_products_price ON products(price_vnd);
CREATE INDEX IF NOT EXISTS idx_products_sku ON products(sku);

CREATE TABLE IF NOT EXISTS product_variants (
    id INTEGER PRIMARY KEY,
    product_id INTEGER NOT NULL REFERENCES products(id) ON DELETE CASCADE,
    title TEXT NOT NULL DEFAULT 'Default Title',
    sku TEXT DEFAULT '',
    barcode TEXT DEFAULT '',
    option1 TEXT DEFAULT '',
    option2 TEXT DEFAULT '',
    option3 TEXT DEFAULT '',
    color TEXT DEFAULT '',
    condition TEXT NOT NULL DEFAULT 'unspecified',
    price_vnd INTEGER NOT NULL DEFAULT 0,
    compare_at_price_vnd INTEGER NOT NULL DEFAULT 0,
    sale_price_vnd INTEGER NOT NULL DEFAULT 0,
    cost_price_vnd INTEGER DEFAULT NULL,
    inventory_quantity INTEGER DEFAULT NULL,
    inventory_status TEXT NOT NULL DEFAULT 'untracked',
    low_stock_threshold INTEGER NOT NULL DEFAULT 2,
    featured_image TEXT DEFAULT '',
    available INTEGER NOT NULL DEFAULT 1,
    position INTEGER NOT NULL DEFAULT 1,
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_variants_product ON product_variants(product_id);
CREATE INDEX IF NOT EXISTS idx_variants_sku ON product_variants(sku);

CREATE TABLE IF NOT EXISTS product_collections (
    product_id INTEGER NOT NULL REFERENCES products(id) ON DELETE CASCADE,
    collection_id INTEGER NOT NULL REFERENCES collections(id) ON DELETE CASCADE,
    position INTEGER NOT NULL DEFAULT 0,
    PRIMARY KEY (product_id, collection_id)
);
CREATE INDEX IF NOT EXISTS idx_pc_collection ON product_collections(collection_id);

CREATE TABLE IF NOT EXISTS product_attributes (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    instrument_group TEXT NOT NULL DEFAULT 'chung',
    attr_key TEXT NOT NULL,
    label TEXT NOT NULL,
    input_type TEXT NOT NULL DEFAULT 'text',
    options_json TEXT NOT NULL DEFAULT '[]',
    unit TEXT DEFAULT '',
    sort_order INTEGER NOT NULL DEFAULT 0,
    is_active INTEGER NOT NULL DEFAULT 1,
    UNIQUE(instrument_group, attr_key)
);

CREATE TABLE IF NOT EXISTS inventory_logs (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    product_id INTEGER NOT NULL REFERENCES products(id) ON DELETE CASCADE,
    variant_id INTEGER DEFAULT NULL REFERENCES product_variants(id) ON DELETE SET NULL,
    change_qty INTEGER DEFAULT NULL,
    previous_qty INTEGER DEFAULT NULL,
    new_qty INTEGER DEFAULT NULL,
    previous_status TEXT DEFAULT '',
    new_status TEXT DEFAULT '',
    reason TEXT DEFAULT '',
    user_id INTEGER DEFAULT NULL REFERENCES users(id) ON DELETE SET NULL,
    username TEXT DEFAULT '',
    created_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_inv_logs_product ON inventory_logs(product_id);

CREATE TABLE IF NOT EXISTS price_history (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    batch_id TEXT DEFAULT '',
    product_id INTEGER NOT NULL REFERENCES products(id) ON DELETE CASCADE,
    variant_id INTEGER DEFAULT NULL REFERENCES product_variants(id) ON DELETE SET NULL,
    old_price_vnd INTEGER NOT NULL DEFAULT 0,
    new_price_vnd INTEGER NOT NULL DEFAULT 0,
    old_compare_vnd INTEGER NOT NULL DEFAULT 0,
    new_compare_vnd INTEGER NOT NULL DEFAULT 0,
    old_sale_vnd INTEGER NOT NULL DEFAULT 0,
    new_sale_vnd INTEGER NOT NULL DEFAULT 0,
    old_is_contact INTEGER NOT NULL DEFAULT 0,
    new_is_contact INTEGER NOT NULL DEFAULT 0,
    reason TEXT DEFAULT '',
    user_id INTEGER DEFAULT NULL REFERENCES users(id) ON DELETE SET NULL,
    username TEXT DEFAULT '',
    reverted INTEGER NOT NULL DEFAULT 0,
    created_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_price_hist_batch ON price_history(batch_id);
CREATE INDEX IF NOT EXISTS idx_price_hist_product ON price_history(product_id);

CREATE TABLE IF NOT EXISTS media (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    filename TEXT NOT NULL,
    original_filename TEXT NOT NULL DEFAULT '',
    folder TEXT NOT NULL DEFAULT 'uploads',
    file_path TEXT NOT NULL DEFAULT '',
    original_backup_path TEXT DEFAULT '',
    url TEXT NOT NULL UNIQUE,
    mime_type TEXT DEFAULT 'image/jpeg',
    media_type TEXT NOT NULL DEFAULT 'image',
    size_bytes INTEGER NOT NULL DEFAULT 0,
    width INTEGER DEFAULT NULL,
    height INTEGER DEFAULT NULL,
    alt_text TEXT DEFAULT '',
    focal_point TEXT DEFAULT 'center center',
    category TEXT DEFAULT 'general',
    created_by INTEGER DEFAULT NULL REFERENCES users(id) ON DELETE SET NULL,
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_media_folder ON media(folder);
CREATE INDEX IF NOT EXISTS idx_media_type ON media(media_type);

CREATE TABLE IF NOT EXISTS media_usage (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    media_id INTEGER NOT NULL REFERENCES media(id) ON DELETE CASCADE,
    entity_type TEXT NOT NULL,
    entity_id TEXT NOT NULL,
    field_name TEXT NOT NULL DEFAULT '',
    created_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_media_usage_media ON media_usage(media_id);

CREATE TABLE IF NOT EXISTS pages (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    slug TEXT NOT NULL UNIQUE,
    title TEXT NOT NULL,
    content_html TEXT NOT NULL DEFAULT '',
    status TEXT NOT NULL DEFAULT 'published',
    is_deleted INTEGER NOT NULL DEFAULT 0,
    seo_title TEXT DEFAULT '',
    seo_description TEXT DEFAULT '',
    canonical_url TEXT DEFAULT '',
    og_title TEXT DEFAULT '',
    og_description TEXT DEFAULT '',
    og_image TEXT DEFAULT '',
    noindex INTEGER NOT NULL DEFAULT 0,
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS articles (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    slug TEXT NOT NULL,
    category TEXT NOT NULL DEFAULT 'news',
    title TEXT NOT NULL,
    author TEXT DEFAULT 'Piano Miền Bắc',
    excerpt TEXT DEFAULT '',
    content_html TEXT NOT NULL DEFAULT '',
    featured_image TEXT DEFAULT '',
    images_json TEXT NOT NULL DEFAULT '[]',
    related_product_ids_json TEXT NOT NULL DEFAULT '[]',
    status TEXT NOT NULL DEFAULT 'published',
    published_at TEXT DEFAULT '',
    scheduled_at TEXT DEFAULT NULL,
    is_deleted INTEGER NOT NULL DEFAULT 0,
    seo_title TEXT DEFAULT '',
    seo_description TEXT DEFAULT '',
    canonical_url TEXT DEFAULT '',
    og_title TEXT DEFAULT '',
    og_description TEXT DEFAULT '',
    og_image TEXT DEFAULT '',
    noindex INTEGER NOT NULL DEFAULT 0,
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL,
    UNIQUE(category, slug)
);
CREATE INDEX IF NOT EXISTS idx_articles_status ON articles(status, is_deleted);
CREATE INDEX IF NOT EXISTS idx_articles_cat ON articles(category);

CREATE TABLE IF NOT EXISTS menus (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    code TEXT NOT NULL UNIQUE,
    name TEXT NOT NULL,
    items_json TEXT NOT NULL DEFAULT '[]',
    updated_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS banners (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    placement TEXT NOT NULL DEFAULT 'hero',
    title TEXT NOT NULL DEFAULT '',
    subtitle TEXT DEFAULT '',
    cta_text TEXT DEFAULT '',
    cta_href TEXT DEFAULT '',
    desktop_image TEXT DEFAULT '',
    mobile_image TEXT DEFAULT '',
    video_url TEXT DEFAULT '',
    text_color TEXT DEFAULT '#FFFFFF',
    button_color TEXT DEFAULT '#801C25',
    content_align TEXT DEFAULT 'left',
    aspect_ratio TEXT DEFAULT 'wide',
    autoplay_ms INTEGER NOT NULL DEFAULT 6000,
    transition_effect TEXT DEFAULT 'fade',
    start_at TEXT DEFAULT NULL,
    end_at TEXT DEFAULT NULL,
    sort_order INTEGER NOT NULL DEFAULT 0,
    is_active INTEGER NOT NULL DEFAULT 1,
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS videos (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    title TEXT NOT NULL,
    description TEXT DEFAULT '',
    source_type TEXT NOT NULL DEFAULT 'youtube',
    video_url TEXT DEFAULT '',
    youtube_id TEXT DEFAULT '',
    thumbnail_url TEXT DEFAULT '',
    related_product_id INTEGER DEFAULT NULL REFERENCES products(id) ON DELETE SET NULL,
    is_featured INTEGER NOT NULL DEFAULT 0,
    is_active INTEGER NOT NULL DEFAULT 1,
    sort_order INTEGER NOT NULL DEFAULT 0,
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS sections (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    page_key TEXT NOT NULL DEFAULT 'home',
    section_key TEXT NOT NULL,
    section_type TEXT NOT NULL,
    title TEXT NOT NULL DEFAULT '',
    sort_order INTEGER NOT NULL DEFAULT 0,
    is_visible INTEGER NOT NULL DEFAULT 1,
    settings_json TEXT NOT NULL DEFAULT '{}',
    draft_settings_json TEXT DEFAULT NULL,
    draft_sort_order INTEGER DEFAULT NULL,
    draft_is_visible INTEGER DEFAULT NULL,
    updated_at TEXT NOT NULL,
    UNIQUE(page_key, section_key)
);

CREATE TABLE IF NOT EXISTS theme_settings (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    preset_name TEXT NOT NULL UNIQUE,
    label TEXT NOT NULL DEFAULT '',
    is_active INTEGER NOT NULL DEFAULT 0,
    is_default INTEGER NOT NULL DEFAULT 0,
    settings_json TEXT NOT NULL DEFAULT '{}',
    draft_settings_json TEXT DEFAULT NULL,
    updated_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS showrooms (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    name TEXT NOT NULL,
    address TEXT NOT NULL,
    hotline TEXT DEFAULT '',
    hours TEXT DEFAULT '8h00 – 21h00',
    image_url TEXT DEFAULT '',
    video_url TEXT DEFAULT '',
    map_url TEXT DEFAULT '',
    sort_order INTEGER NOT NULL DEFAULT 0,
    is_visible INTEGER NOT NULL DEFAULT 1,
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS site_settings (
    key TEXT PRIMARY KEY,
    value_json TEXT NOT NULL,
    group_name TEXT NOT NULL DEFAULT 'general',
    updated_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS customers (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    full_name TEXT NOT NULL,
    phone TEXT DEFAULT '',
    email TEXT DEFAULT '',
    address TEXT DEFAULT '',
    customer_group TEXT NOT NULL DEFAULT 'standard',
    care_status TEXT NOT NULL DEFAULT 'new',
    internal_notes TEXT DEFAULT '',
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_customers_phone ON customers(phone);

CREATE TABLE IF NOT EXISTS inquiries (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    customer_id INTEGER DEFAULT NULL REFERENCES customers(id) ON DELETE SET NULL,
    full_name TEXT NOT NULL,
    phone TEXT NOT NULL DEFAULT '',
    email TEXT DEFAULT '',
    product_id INTEGER DEFAULT NULL REFERENCES products(id) ON DELETE SET NULL,
    product_title TEXT DEFAULT '',
    subject TEXT DEFAULT '',
    message TEXT DEFAULT '',
    source TEXT NOT NULL DEFAULT 'contact_form',
    status TEXT NOT NULL DEFAULT 'new',
    internal_notes TEXT DEFAULT '',
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS orders (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    order_code TEXT NOT NULL UNIQUE,
    customer_id INTEGER DEFAULT NULL REFERENCES customers(id) ON DELETE SET NULL,
    customer_name TEXT NOT NULL,
    customer_phone TEXT NOT NULL DEFAULT '',
    customer_email TEXT DEFAULT '',
    shipping_address TEXT DEFAULT '',
    note TEXT DEFAULT '',
    internal_note TEXT DEFAULT '',
    status TEXT NOT NULL DEFAULT 'pending',
    payment_method TEXT NOT NULL DEFAULT 'cod',
    payment_status TEXT NOT NULL DEFAULT 'unpaid',
    shipping_status TEXT NOT NULL DEFAULT 'pending',
    subtotal_vnd INTEGER NOT NULL DEFAULT 0,
    discount_vnd INTEGER NOT NULL DEFAULT 0,
    shipping_fee_vnd INTEGER NOT NULL DEFAULT 0,
    total_vnd INTEGER NOT NULL DEFAULT 0,
    promo_code TEXT DEFAULT '',
    promo_summary TEXT DEFAULT '',
    source TEXT NOT NULL DEFAULT 'storefront',
    created_by INTEGER DEFAULT NULL REFERENCES users(id) ON DELETE SET NULL,
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_orders_status ON orders(status);
CREATE INDEX IF NOT EXISTS idx_orders_created ON orders(created_at);

CREATE TABLE IF NOT EXISTS order_items (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    order_id INTEGER NOT NULL REFERENCES orders(id) ON DELETE CASCADE,
    product_id INTEGER DEFAULT NULL REFERENCES products(id) ON DELETE SET NULL,
    variant_id INTEGER DEFAULT NULL REFERENCES product_variants(id) ON DELETE SET NULL,
    product_title TEXT NOT NULL,
    variant_title TEXT DEFAULT '',
    sku TEXT DEFAULT '',
    image_url TEXT DEFAULT '',
    unit_price_vnd INTEGER NOT NULL DEFAULT 0,
    original_price_vnd INTEGER NOT NULL DEFAULT 0,
    quantity INTEGER NOT NULL DEFAULT 1,
    line_total_vnd INTEGER NOT NULL DEFAULT 0
);
CREATE INDEX IF NOT EXISTS idx_order_items_order ON order_items(order_id);

CREATE TABLE IF NOT EXISTS promotions (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    name TEXT NOT NULL,
    code TEXT DEFAULT NULL,
    promo_type TEXT NOT NULL DEFAULT 'percent',
    value INTEGER NOT NULL DEFAULT 0,
    scope_type TEXT NOT NULL DEFAULT 'all',
    scope_ids_json TEXT NOT NULL DEFAULT '[]',
    min_order_vnd INTEGER NOT NULL DEFAULT 0,
    max_discount_vnd INTEGER NOT NULL DEFAULT 0,
    usage_limit INTEGER DEFAULT NULL,
    usage_count INTEGER NOT NULL DEFAULT 0,
    gift_text TEXT DEFAULT '',
    stackable INTEGER NOT NULL DEFAULT 0,
    priority INTEGER NOT NULL DEFAULT 10,
    start_at TEXT DEFAULT NULL,
    end_at TEXT DEFAULT NULL,
    is_active INTEGER NOT NULL DEFAULT 1,
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS redirects (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    source_path TEXT NOT NULL UNIQUE,
    target_path TEXT NOT NULL,
    status_code INTEGER NOT NULL DEFAULT 301,
    hit_count INTEGER NOT NULL DEFAULT 0,
    created_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS audit_logs (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    user_id INTEGER DEFAULT NULL REFERENCES users(id) ON DELETE SET NULL,
    username TEXT DEFAULT '',
    action TEXT NOT NULL,
    entity_type TEXT NOT NULL,
    entity_id TEXT DEFAULT '',
    summary TEXT DEFAULT '',
    old_value_json TEXT DEFAULT NULL,
    new_value_json TEXT DEFAULT NULL,
    ip_address TEXT DEFAULT '',
    created_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_audit_created ON audit_logs(created_at);
CREATE INDEX IF NOT EXISTS idx_audit_entity ON audit_logs(entity_type, entity_id);

CREATE TABLE IF NOT EXISTS revisions (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    entity_type TEXT NOT NULL,
    entity_id TEXT NOT NULL,
    snapshot_json TEXT NOT NULL,
    summary TEXT DEFAULT '',
    user_id INTEGER DEFAULT NULL REFERENCES users(id) ON DELETE SET NULL,
    username TEXT DEFAULT '',
    created_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_revisions_entity ON revisions(entity_type, entity_id);
"""

MIGRATION_002_SQL = """
CREATE TABLE IF NOT EXISTS global_media_items (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    media_uid TEXT NOT NULL UNIQUE,
    canonical_url TEXT NOT NULL UNIQUE,
    file_path TEXT NOT NULL DEFAULT '',
    filename TEXT NOT NULL,
    ext TEXT NOT NULL DEFAULT '',
    mime_type TEXT NOT NULL DEFAULT '',
    source_type TEXT NOT NULL DEFAULT 'local',
    origin_zone TEXT NOT NULL DEFAULT 'media',
    category_tags_json TEXT NOT NULL DEFAULT '[]',
    extra_urls_json TEXT NOT NULL DEFAULT '[]',
    size_bytes INTEGER NOT NULL DEFAULT 0,
    width INTEGER DEFAULT NULL,
    height INTEGER DEFAULT NULL,
    sha256 TEXT NOT NULL DEFAULT '',
    phash TEXT NOT NULL DEFAULT '',
    variant_group TEXT NOT NULL DEFAULT '',
    dup_sha_count INTEGER NOT NULL DEFAULT 1,
    sim_group_count INTEGER NOT NULL DEFAULT 1,
    sim_group_id TEXT NOT NULL DEFAULT '',
    is_broken INTEGER NOT NULL DEFAULT 0,
    broken_reason TEXT NOT NULL DEFAULT '',
    is_essential INTEGER NOT NULL DEFAULT 0,
    ref_count INTEGER NOT NULL DEFAULT 0,
    file_mtime TEXT NOT NULL DEFAULT '',
    file_mtime_ns INTEGER NOT NULL DEFAULT 0,
    status TEXT NOT NULL DEFAULT 'active',
    last_scanned_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_gm_sha256 ON global_media_items(sha256);
CREATE INDEX IF NOT EXISTS idx_gm_phash ON global_media_items(phash);
CREATE INDEX IF NOT EXISTS idx_gm_variant ON global_media_items(variant_group);
CREATE INDEX IF NOT EXISTS idx_gm_status ON global_media_items(status, is_broken, ref_count);
CREATE INDEX IF NOT EXISTS idx_gm_source ON global_media_items(source_type, origin_zone);

CREATE TABLE IF NOT EXISTS global_media_refs (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    media_id INTEGER NOT NULL REFERENCES global_media_items(id) ON DELETE CASCADE,
    raw_url TEXT NOT NULL,
    canonical_url TEXT NOT NULL,
    ref_kind TEXT NOT NULL DEFAULT 'direct',
    source_layer TEXT NOT NULL DEFAULT 'db',
    entity_type TEXT NOT NULL,
    entity_id TEXT NOT NULL,
    field_name TEXT NOT NULL DEFAULT '',
    page_url TEXT NOT NULL DEFAULT '',
    page_label TEXT NOT NULL DEFAULT '',
    alt_preview TEXT NOT NULL DEFAULT '',
    status TEXT NOT NULL DEFAULT 'active',
    created_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_gm_ref_media ON global_media_refs(media_id, status);
CREATE INDEX IF NOT EXISTS idx_gm_ref_entity ON global_media_refs(entity_type, entity_id);

CREATE TABLE IF NOT EXISTS global_media_trash (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    media_id INTEGER DEFAULT NULL,
    media_uid TEXT NOT NULL,
    filename TEXT NOT NULL,
    original_url TEXT NOT NULL,
    original_file_path TEXT NOT NULL DEFAULT '',
    trash_backup_path TEXT NOT NULL DEFAULT '',
    source_type TEXT NOT NULL DEFAULT 'local',
    size_bytes INTEGER NOT NULL DEFAULT 0,
    width INTEGER DEFAULT NULL,
    height INTEGER DEFAULT NULL,
    sha256 TEXT NOT NULL DEFAULT '',
    phash TEXT NOT NULL DEFAULT '',
    item_snapshot_json TEXT NOT NULL DEFAULT '{}',
    refs_snapshot_json TEXT NOT NULL DEFAULT '[]',
    deleted_by_id INTEGER DEFAULT NULL REFERENCES users(id) ON DELETE SET NULL,
    deleted_by_name TEXT NOT NULL DEFAULT '',
    deleted_at TEXT NOT NULL,
    expires_at TEXT NOT NULL,
    restored_at TEXT DEFAULT NULL,
    purged_at TEXT DEFAULT NULL,
    status TEXT NOT NULL DEFAULT 'trashed'
);
CREATE INDEX IF NOT EXISTS idx_gm_trash_status ON global_media_trash(status, expires_at);
"""

MIGRATIONS: list[tuple[int, str, str]] = [
    (1, "initial_full_cms_schema", MIGRATION_001_SQL),
    (2, "global_media_manager_index_and_trash", MIGRATION_002_SQL),
]


def run_migrations(db_path: pathlib.Path | None = None) -> list[int]:
    """Run any pending versioned migrations idempotently inside transactions."""
    applied_now: list[int] = []
    with db_session(db_path) as conn:
        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS schema_migrations (
                version INTEGER PRIMARY KEY,
                name TEXT NOT NULL,
                applied_at TEXT NOT NULL
            )
            """
        )
        existing = {
            row["version"]
            for row in conn.execute("SELECT version FROM schema_migrations").fetchall()
        }
        for ver, name, sql_text in MIGRATIONS:
            if ver in existing:
                continue
            conn.executescript(sql_text)
            conn.execute(
                "INSERT OR IGNORE INTO schema_migrations (version, name, applied_at) VALUES (?, ?, ?)",
                (ver, name, utc_now_iso()),
            )
            applied_now.append(ver)
    return applied_now
