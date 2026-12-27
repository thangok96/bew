"""
Idempotent Data Migration: Imports ALL existing Piano Miền Bắc data
(1,957 products, ~2,500+ variants, 115 collections, 1,308 articles, 14 pages,
brands, menus, banners, videos, showrooms, sections, theme, settings, media)
from data/*.json and frontend/* into SQLite (`storage/pmb_cms.db`).

Re-running this script NEVER duplicates records and preserves all original IDs,
handles, SKUs, and relationships. Creates a backup before migrating.
"""

from __future__ import annotations

import html
import json
import pathlib
import re
import unicodedata
import urllib.parse
from typing import Any

from bs4 import BeautifulSoup, Comment, Doctype, NavigableString
from PIL import Image

from cms.backup_service import create_backup
from cms.db import (
    DB_PATH,
    IS_VERCEL,
    MEDIA_CDN_BASE_URL,
    ROOT_DIR,
    db_session,
    run_migrations,
    utc_now_iso,
)
from cms.security import ensure_system_roles

DATA_DIR = ROOT_DIR / "data"
FRONTEND_DIR = ROOT_DIR / "frontend"
ASSETS_IMAGES_DIR = FRONTEND_DIR / "assets" / "images"
PAGES_DIR = FRONTEND_DIR / "pages"
BLOGS_HTML_DIR = FRONTEND_DIR / "blogs"
MEDIA_DIR = ROOT_DIR / "media"

URL_TOKEN_RE = re.compile(
    r"(https?://(?:(?!Piano\s+H[àa]\s+N[ộo]i|PIANO\s+H[ÀA]\s+N[ỘO]I|piano\s+h[àa]\s+n[ộo]i)\S)+)",
    flags=re.I,
)
RE_UPPER_BRAND = re.compile(r"PIANO\s*H[ÀA]\s*N[ỘO]I")
RE_TITLE_BRAND = re.compile(r"Piano\s*H[àa]\s*N[ộo]i|Piano\s*H[àa]\s*n[ộo]i|Piano\s*h[àa]\s*N[ộo]i|Piano\s*h[àa]\s*n[ộo]i|piano\s*H[àa]\s*N[ộo]i|H[ÀA]\s*N[ỘO]I\s*PIANO|PianoHanoi", flags=re.I)
RE_MID_LOWER_BRAND = re.compile(r"Piano\s*h[àa]\s*n[ộo]i|Piano\s*H[àa]\s*n[ộo]i")
RE_LOWER_BRAND = re.compile(r"piano\s*h[àa]\s*n[ộo]i|pianohanoi")
RE_HASH_BRAND = re.compile(r"#(?:Piano[_\s]*H[àa][_\s]*N[ộo]i|pianohanoi|showroompianohanoi)", flags=re.I)
RE_DOMAIN_PROSE = re.compile(r"(?:https?://)?(?:www\.)?pianohanoi\.com(?:/[\w\-./]*)?", flags=re.I)
RE_SPLIT_DOMAIN_HTML = re.compile(r">\s*www\.pianohanoi\.co</a>m", flags=re.I)
RE_HREF_HOME = re.compile(r'href="(?:https?://)?(?:www\.)?pianohanoi\.com/?"', flags=re.I)
RE_HREF_BAD_BLOG = re.compile(r'href="(?:[^"]*/)www\.pianohanoi\.com/?"', flags=re.I)
RE_EMAIL_PROSE = re.compile(r"pianohanoi(?:123)?@gmail\.com", flags=re.I)
HARAVAN_SIZE_SUFFIX_RE = re.compile(
    r"_(?:pico|icon|thumb|small|compact|medium|large|grande|1024x1024|2048x2048|master)(?=\.[a-zA-Z0-9]+$)",
    flags=re.I,
)


def strip_accents(text: str) -> str:
    if not text:
        return ""
    s = unicodedata.normalize("NFD", str(text))
    s = "".join(ch for ch in s if unicodedata.category(ch) != "Mn")
    return s.replace("đ", "d").replace("Đ", "D")


def slugify(text: str) -> str:
    s = strip_accents(text).lower()
    s = re.sub(r"[^a-z0-9]+", "-", s).strip("-")
    return s or "item"


def rebrand_text(text: str) -> str:
    if not text:
        return text

    def _sub(seg: str) -> str:
        nfc = unicodedata.normalize("NFC", seg)
        low = nfc.lower()
        if "piano" not in low and "pianohanoi" not in low:
            return seg
        nfc = RE_EMAIL_PROSE.sub("pianomienbac@gmail.com", nfc)
        nfc = RE_SPLIT_DOMAIN_HTML.sub(">pianomienbac.vn</a>", nfc)
        nfc = RE_HREF_BAD_BLOG.sub('href="https://pianomienbac.vn"', nfc)
        nfc = RE_HREF_HOME.sub('href="https://pianomienbac.vn"', nfc)
        nfc = RE_HASH_BRAND.sub("#PianoMienBac", nfc)
        nfc = RE_UPPER_BRAND.sub("PIANO MIỀN BẮC", nfc)
        nfc = RE_MID_LOWER_BRAND.sub("Piano miền Bắc", nfc)
        nfc = RE_TITLE_BRAND.sub("Piano Miền Bắc", nfc)
        nfc = RE_LOWER_BRAND.sub("piano miền Bắc", nfc)
        nfc = RE_DOMAIN_PROSE.sub("pianomienbac.vn", nfc)
        return nfc

    parts = URL_TOKEN_RE.split(text)
    out = []
    for idx, p in enumerate(parts):
        if idx % 2 == 1:
            if RE_EMAIL_PROSE.search(p):
                out.append(RE_EMAIL_PROSE.sub("pianomienbac@gmail.com", p))
            elif RE_DOMAIN_PROSE.fullmatch(p):
                out.append("https://pianomienbac.vn")
            else:
                out.append(p)
        else:
            out.append(_sub(p))
    return "".join(out)


def parse_price_vnd(val: Any) -> int:
    if val is None or val == "":
        return 0
    try:
        return int(round(float(val)))
    except (ValueError, TypeError):
        return 0


class ImageResolver:
    def __init__(self) -> None:
        self.image_map: dict[str, str] = {}
        self.stem_map: dict[str, str] = {}
        self.asset_map: dict[str, str] = {}
        self.hf_shard_map: dict[str, str] = {}

        shard_file = DATA_DIR / "media_hf_sharded.json"
        if shard_file.exists():
            try:
                self.hf_shard_map = json.loads(shard_file.read_text(encoding="utf-8"))
            except Exception:
                self.hf_shard_map = {}

        if ASSETS_IMAGES_DIR.exists():
            for p in ASSETS_IMAGES_DIR.glob("*"):
                if p.is_file():
                    self.asset_map[p.name.lower()] = f"/assets/images/{p.name}"
                    for prefix in ("cdn_", "file_", "product_"):
                        if p.name.lower().startswith(prefix):
                            self.asset_map.setdefault(p.name[len(prefix):].lower(), f"/assets/images/{p.name}")

        img_map_file = DATA_DIR / "products_local_images.json"
        if img_map_file.exists():
            raw = json.loads(img_map_file.read_text(encoding="utf-8"))
            for orig_url, rel_path in raw.items():
                web_path = "/" + rel_path.lstrip("/")
                self.image_map[orig_url] = web_path
                fname = pathlib.PurePosixPath(urllib.parse.unquote(urllib.parse.urlparse(orig_url).path)).name
                if fname:
                    self.stem_map.setdefault(fname.lower(), web_path)
                    base_fname = HARAVAN_SIZE_SUFFIX_RE.sub("", fname).lower()
                    self.stem_map.setdefault(base_fname, web_path)

        desc_map_file = DATA_DIR / "desc_local_images.json"
        if desc_map_file.exists():
            raw_desc = json.loads(desc_map_file.read_text(encoding="utf-8"))
            for orig_url, rel_path in raw_desc.items():
                web_path = "/" + rel_path.lstrip("/")
                self.image_map[orig_url] = web_path
                if orig_url.startswith("https:"):
                    self.image_map.setdefault(orig_url[6:], web_path)
                    self.image_map.setdefault("http:" + orig_url[6:], web_path)

    def _to_cdn(self, web_path: str) -> str:
        if MEDIA_CDN_BASE_URL and web_path.startswith("/media/"):
            rel = web_path[len("/media/"):].lstrip("/")
            if IS_VERCEL or not (MEDIA_DIR / rel).exists():
                hf_rel = self.hf_shard_map.get(rel, rel)
                return f"{MEDIA_CDN_BASE_URL}/{hf_rel}"
        return web_path

    def resolve(self, src: Any, handle: str | None = None) -> str:
        if isinstance(src, dict):
            src = src.get("src") or ""
        if not src:
            return "/assets/images/no-image.png"
        s = str(src).strip()
        if s.startswith("/assets/"):
            return s
        if s.startswith("/media/"):
            return self._to_cdn(s)
        if s in self.image_map:
            return self._to_cdn(self.image_map[s])
        if s.startswith("//") and ("https:" + s) in self.image_map:
            return self._to_cdn(self.image_map["https:" + s])
        if s.startswith("http://") and ("https://" + s[7:]) in self.image_map:
            return self._to_cdn(self.image_map["https://" + s[7:]])

        u_parse = ("https:" + s) if s.startswith("//") else s
        fname = pathlib.PurePosixPath(urllib.parse.unquote(urllib.parse.urlparse(u_parse).path)).name
        if fname:
            if handle:
                cand = MEDIA_DIR / "products" / handle / fname
                if cand.exists() and cand.stat().st_size > 0:
                    return self._to_cdn(f"/media/products/{handle}/{fname}")
                base_fname = HARAVAN_SIZE_SUFFIX_RE.sub("", fname)
                cand2 = MEDIA_DIR / "products" / handle / base_fname
                if cand2.exists() and cand2.stat().st_size > 0:
                    return self._to_cdn(f"/media/products/{handle}/{base_fname}")
            low = fname.lower()
            if low in self.stem_map:
                return self._to_cdn(self.stem_map[low])
            base_low = HARAVAN_SIZE_SUFFIX_RE.sub("", fname).lower()
            if base_low in self.stem_map:
                return self._to_cdn(self.stem_map[base_low])
            if low in self.asset_map:
                return self.asset_map[low]
            if base_low in self.asset_map:
                return self.asset_map[base_low]
        if s.startswith("//"):
            return "https:" + s
        if s.startswith("../assets/"):
            return "/assets/" + s[len("../assets/"):]
        if s.startswith("assets/"):
            return "/" + s
        return s


def clean_html_for_db(raw_html: str, resolver: ImageResolver, handle: str | None = None) -> str:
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
                img[attr] = resolver.resolve(img[attr], handle)
        if img.get("data-src") and (not img.get("src") or "no-image" in img.get("src", "")):
            img["src"] = img["data-src"]
        img["loading"] = "lazy"
    for a in root_div.find_all("a"):
        if a.get("href"):
            href = a["href"].strip()
            m = re.match(
                r"^https?://(?:www\.)?(?:pianohanoi\.com|pianohanoi-1\.myharavan\.com)(/.*)?$",
                href,
                flags=re.I,
            )
            if m:
                a["href"] = m.group(1) or "/"
            elif href.startswith("../pages/"):
                a["href"] = "/pages/" + href[len("../pages/"):].replace(".html", "")
            elif href == "../index.html":
                a["href"] = "/"
    for node in list(root_div.descendants):
        if isinstance(node, (Comment, Doctype)):
            continue
        if isinstance(node, NavigableString):
            old = str(node)
            new = rebrand_text(old)
            if new != old:
                node.replace_with(new)
    return "".join(str(c) for c in root_div.contents).strip()


# ---------------------------------------------------------------------------
# Default Instrument Attribute Templates
# ---------------------------------------------------------------------------
DEFAULT_ATTRIBUTES = [
    # Piano cơ
    ("piano_co", "loai_dan", "Kiểu dáng đàn", "select", ["Upright Piano", "Grand Piano", "Baby Grand", "Console"], "", 1),
    ("piano_co", "chieu_cao_dai", "Chiều cao / Chiều dài", "text", [], "cm", 2),
    ("piano_co", "so_phim", "Số phím", "text", [], "phím", 3),
    ("piano_co", "so_pedal", "Số bàn đạp (Pedal)", "select", ["2 Pedal", "3 Pedal"], "", 4),
    ("piano_co", "bang_cong_huong", "Bảng cộng hưởng (Soundboard)", "text", [], "", 5),
    ("piano_co", "serial_year", "Số seri / Năm sản xuất", "text", [], "", 6),
    # Piano điện
    ("piano_dien", "ban_phim", "Công nghệ bàn phím", "text", [], "", 1),
    ("piano_dien", "am_thanh", "Công nghệ âm thanh", "text", [], "", 2),
    ("piano_dien", "polyphony", "Đa âm tối đa (Polyphony)", "text", [], "nốt", 3),
    ("piano_dien", "cong_suat_loa", "Hệ thống loa & Công suất", "text", [], "W", 4),
    ("piano_dien", "ket_noi", "Kết nối (USB / MIDI / Bluetooth)", "text", [], "", 5),
    # Guitar
    ("guitar", "dang_dan", "Dáng đàn (Body Shape)", "select", ["Dreadnought", "Concert", "Auditorium", "Classic", "Mini / Travel", "Electric", "Bass"], "", 1),
    ("guitar", "mat_top", "Gỗ mặt đàn (Top)", "text", [], "", 2),
    ("guitar", "lung_hong", "Gỗ lưng & hông (Back & Sides)", "text", [], "", 3),
    ("guitar", "can_dan", "Cần đàn & Phím đàn", "text", [], "", 4),
    ("guitar", "eq_pickup", "Hệ thống EQ / Pickup", "text", [], "", 5),
    # Organ & Nhạc cụ khác
    ("organ_khac", "so_phim", "Số phím / Cấu hình", "text", [], "", 1),
    ("organ_khac", "am_sac_dieu", "Số âm sắc & Điệu đệm", "text", [], "", 2),
    ("organ_khac", "chat_lieu", "Chất liệu chế tác", "text", [], "", 3),
    # Phụ kiện
    ("phu_kien", "tuong_thich", "Tương thích với", "text", [], "", 1),
    ("phu_kien", "chat_lieu", "Chất liệu", "text", [], "", 2),
]

DEFAULT_THEME_SETTINGS = {
    "brand_color": "#801C25",
    "brand_hover": "#65141C",
    "bg_color": "#FFFFFF",
    "surface_color": "#F5F5F5",
    "text_color": "#191919",
    "muted_color": "#666666",
    "header_bg": "#FFFFFF",
    "nav_bg": "#080808",
    "nav_text": "#FFFFFF",
    "footer_bg": "#080808",
    "footer_text": "#B3B3B3",
    "button_bg": "#801C25",
    "button_text": "#FFFFFF",
    "font_display": "Barlow",
    "font_serif": "Cormorant Garamond",
    "font_body": "Be Vietnam Pro",
    "font_size_base": 15,
    "heading_weight": 700,
    "container_width": 1440,
    "container_wide": 1740,
    "section_spacing": 72,
    "border_radius": 0,
    "product_card_style": "flat",
    "desktop_product_cols": 4,
    "mobile_product_cols": 2,
    "product_image_ratio": "1/1",
    "hero_height": 636,
    "header_height": 142,
    "sticky_header": True,
}

WARM_PRESET_SETTINGS = {
    **DEFAULT_THEME_SETTINGS,
    "bg_color": "#FCFBF9",
    "surface_color": "#F3EFE9",
    "brand_color": "#741B23",
    "brand_hover": "#5A1219",
    "footer_bg": "#11100F",
}

DEFAULT_SITE_SETTINGS = {
    "business_name": ("PIANO MIỀN BẮC", "general"),
    "tagline": ("EST. 2000", "general"),
    "description": ("Hệ thống showroom phân phối đàn Piano cơ, Piano điện, Guitar và nhạc cụ chính hãng từ năm 2000.", "general"),
    "owner_name": ("", "contact"),
    "owner_role": ("Chủ sở hữu / Người đại diện", "contact"),
    "owner_phone": ("", "contact"),
    "tax_code": ("", "legal"),
    "logo_url": ("/assets/images/logo.png", "brand"),
    "logo_white_url": ("/assets/images/logo-white.png", "brand"),
    "favicon_url": ("/assets/images/favicon.png", "brand"),
    "hotline": ("0985 982 949", "contact"),
    "warranty_hotline": ("0243 2636 222", "contact"),
    "email": ("pianomienbac@gmail.com", "contact"),
    "hours": ("8h00 – 21h00 hàng ngày", "contact"),
    "address": ("LK39 Phố đi bộ Carnaby, KĐT Rue De Charm, 214 Nguyễn Xiển, Thanh Xuân, Hà Nội", "contact"),
    "legal_info": ("Công ty TNHH Nhạc Cụ Piano Miền Bắc — Hệ thống phân phối nhạc cụ chính hãng tại Việt Nam.", "legal"),
    "copyright": ("© Piano Miền Bắc. Tất cả các quyền được bảo lưu.", "legal"),
    "facebook_url": ("https://www.facebook.com/Showroom-Piano-H%C3%A0-N%E1%BB%99i-164105350463696/", "social"),
    "zalo_url": ("https://zalo.me/71120546877843595", "social"),
    "youtube_url": ("https://www.youtube.com/channel/UCFveTifqlqyja_Ar6tm4OEg", "social"),
    "tiktok_url": ("https://www.tiktok.com/@piano.hanoi", "social"),
    "messenger_url": ("https://m.me/164105350463696", "social"),
    "bank_transfer_info": ("Vui lòng liên hệ Hotline 0985 982 949 sau khi đặt đơn để nhận số tài khoản doanh nghiệp chính xác và xác nhận kiểm định đàn trước khi thanh toán.", "payment"),
    "warranty_policy_summary": ("Bảo hành chính hãng lên đến 5 năm đối với đàn Piano cơ, 12–24 tháng đối với Piano điện và hỗ trợ kỹ thuật tại gia.", "policies"),
    "shipping_policy_summary": ("Giao đàn và lắp đặt chuyên nghiệp nội thành Hà Nội; đóng kiện vận chuyển toàn quốc có bảo hiểm.", "policies"),
    "header_show_showrooms": (True, "header"),
    "header_show_hotline": (True, "header"),
    "header_show_search": (True, "header"),
    "header_show_account": (True, "header"),
    "header_show_cart": (True, "header"),
    "floating_contact_enabled": (True, "header"),
    "seo_home_title": ("Piano Miền Bắc — Đàn Piano Cơ, Piano Điện, Guitar & Nhạc Cụ Chính Hãng", "seo"),
    "seo_home_description": ("Piano Miền Bắc — Hệ thống phân phối Đàn Piano Cơ, Piano Điện Mới & Cũ, Guitar và Nhạc cụ chính hãng uy tín từ năm 2000.", "seo"),
    "seo_home_og_image": ("/assets/images/hero-piano-co.jpg", "seo"),
}

DEFAULT_HOMEPAGE_SECTIONS = [
    ("hero", "hero_slider", "Hero Banner & Slider", 1, True, {"height": 636, "autoplay_ms": 6000}),
    (
        "categories",
        "category_showcase",
        "Khám Phá Thế Giới Nhạc Cụ",
        2,
        True,
        {
            "heading": "Khám Phá Thế Giới Nhạc Cụ",
            "tiles": [
                {"title": "Piano cơ", "href": "/collections/dan-piano-co", "image": "/assets/images/cat-piano-co.jpg", "collection_handle": "dan-piano-co"},
                {"title": "Piano điện mới", "href": "/collections/piano-dien-moi-1", "image": "/assets/images/cat-piano-dien-moi.jpg", "collection_handle": "piano-dien-moi-1"},
                {"title": "Piano điện cũ", "href": "/collections/piano-dien-cu", "image": "/assets/images/cat-piano-dien-cu.jpg", "collection_handle": "piano-dien-cu"},
                {"title": "Guitar", "href": "/collections/dan-guitar", "image": "/assets/images/cat-guitar.jpg", "collection_handle": "dan-guitar"},
                {"title": "Nhạc cụ và phụ kiện", "href": "/collections/phu-kien", "image": "/assets/images/cat-phu-kien.jpg", "collection_handle": "phu-kien"},
            ],
        },
    ),
    (
        "piano_co",
        "product_row",
        "Đàn Piano Cơ Tuyển Chọn",
        3,
        True,
        {
            "eyebrow": "Bộ sưu tập tiêu biểu",
            "heading": "Đàn Piano Cơ Tuyển Chọn",
            "collection_handle": "dan-piano-co",
            "limit": 8,
            "cta_text": "Xem tất cả Piano cơ",
            "cta_href": "/collections/dan-piano-co",
            "surface": "white",
        },
    ),
    (
        "promo_campaigns",
        "promo_grid",
        "Chương Trình Ưu Đãi & Trải Nghiệm",
        4,
        True,
        {
            "eyebrow": "Chương trình nổi bật",
            "heading": "Ưu Đãi & Sự Kiện Tại Showroom",
            "cta_text": "Xem sản phẩm khuyến mãi",
            "cta_href": "/collections/onsale",
            "surface": "surface",
            "items": [
                {"title": "Ưu Đãi Đàn Piano Điện Mới", "href": "/collections/piano-dien-moi-1", "image": "/assets/images/ms_banner_img3.jpg"},
                {"title": "Thế Giới Đàn Guitar Chính Hãng", "href": "/collections/dan-guitar", "image": "/assets/images/ms_banner_img4.jpg"},
                {"title": "Bộ Sưu Tập Đàn Piano Cơ Nhật Bản", "href": "/collections/dan-piano-co", "image": "/assets/images/ms_banner_img5.jpg"},
                {"title": "Chương Trình Khuyến Mãi Đặc Biệt", "href": "/collections/onsale", "image": "/assets/images/ms_banner_img6.jpg"},
            ],
        },
    ),
    (
        "piano_dien_moi",
        "product_row",
        "Piano Điện Mới Chính Hãng",
        5,
        True,
        {
            "eyebrow": "Thế hệ mới",
            "heading": "Piano Điện Mới Chính Hãng",
            "collection_handle": "piano-dien-moi-1",
            "limit": 8,
            "cta_text": "Xem tất cả Piano điện mới",
            "cta_href": "/collections/piano-dien-moi-1",
            "surface": "white",
        },
    ),
    (
        "piano_dien_cu",
        "product_row",
        "Piano Điện Cũ Nhật Bản",
        6,
        True,
        {
            "eyebrow": "Tuyển chọn kỹ thuật",
            "heading": "Piano Điện Cũ Nhật Bản",
            "collection_handle": "piano-dien-cu",
            "limit": 8,
            "cta_text": "Xem tất cả Piano điện cũ",
            "cta_href": "/collections/piano-dien-cu",
            "surface": "surface",
        },
    ),
    (
        "video_shopping",
        "video_shopping",
        "Video Shopping — Nghe Âm Thanh Thực Tế",
        7,
        True,
        {
            "eyebrow": "Nghe âm thanh thực tế",
            "heading": "Video Shopping",
            "cta_text": "Liên hệ tư vấn trực tiếp",
            "cta_href": "/pages/lienhe",
            "surface": "white",
        },
    ),
    (
        "guitar",
        "product_row",
        "Thế Giới Đàn Guitar",
        8,
        True,
        {
            "eyebrow": "Acoustic & Classic",
            "heading": "Thế Giới Đàn Guitar",
            "collection_handle": "dan-guitar",
            "limit": 4,
            "cta_text": "Khám phá bộ sưu tập Guitar",
            "cta_href": "/collections/dan-guitar",
            "surface": "surface",
        },
    ),
    (
        "service_pillars",
        "service_pillars",
        "Cam Kết Dịch Vụ",
        9,
        True,
        {
            "items": [
                {"icon": "shield", "title": "Bảo hành dài hạn tại gia", "desc": "Chính sách bảo hành chính hãng lên đến 5 năm đối với piano cơ và hỗ trợ kỹ thuật định kỳ."},
                {"icon": "truck", "title": "Vận chuyển & lắp đặt", "desc": "Đội ngũ kỹ thuật chuyên nghiệp giao đàn tận nơi nội thành Hà Nội và vận chuyển toàn quốc."},
                {"icon": "credit", "title": "Hỗ trợ trả góp linh hoạt", "desc": "Hỗ trợ thanh toán đa dạng và chương trình mua đàn trả góp minh bạch tại hệ thống showroom."},
                {"icon": "headset", "title": "Tư vấn chọn đàn chuyên sâu", "desc": "Đội ngũ kỹ thuật viên và tư vấn âm nhạc hỗ trợ lựa chọn model phù hợp trình độ và không gian."},
            ]
        },
    ),
    (
        "latest_blogs",
        "latest_blogs",
        "Tin Tức & Kiến Thức Nhạc Cụ",
        10,
        True,
        {
            "eyebrow": "Tạp chí & Hàng mới về",
            "heading": "Tin Tức & Kiến Thức Nhạc Cụ",
            "limit": 4,
            "surface": "surface",
        },
    ),
    (
        "showrooms",
        "showrooms",
        "Hệ Thống Showroom Piano Miền Bắc",
        11,
        True,
        {
            "eyebrow": "Trải nghiệm trực tiếp",
            "heading": "Hệ Thống Showroom Piano Miền Bắc",
            "cta_text": "Chi tiết liên hệ",
            "cta_href": "/pages/lienhe",
        },
    ),
    (
        "partners",
        "partners",
        "Đối Tác Nhạc Cụ Quốc Tế",
        12,
        True,
        {
            "eyebrow": "Thương hiệu phân phối",
            "heading": "Đối Tác Nhạc Cụ Quốc Tế",
            "surface": "surface",
        },
    ),
]


def infer_collection_parent_handle(handle: str) -> str | None:
    h = handle.lower()
    if h in ("dan-grand-piano", "dan-upright-piano"):
        return "dan-piano-co"
    if h.startswith("grand-piano-"):
        return "dan-grand-piano"
    if h.startswith("upright-piano-"):
        return "dan-upright-piano"
    if h.startswith("piano-dien-") and h.endswith("-moi"):
        return "piano-dien-moi-1"
    if h in ("piano-dien-bremen", "dan-piano-dien-moi-ban-chay"):
        return "piano-dien-moi-1"
    if (h.startswith("piano-dien-") and h not in ("piano-dien-moi-1", "piano-dien-moi", "piano-dien-cu")) or h.startswith("yamaha-"):
        return "piano-dien-cu"
    if h.startswith("guitar-"):
        return "dan-guitar"
    if h.startswith("organ-") or h == "keyboard":
        return "dan-organ"
    if h in ("dan-organ", "trong-dien-tu", "nhac-cu-bo-hoi", "dan-ukulele") or h.startswith(("ken-", "sao-")):
        return "nhac-cu-khac"
    if h.startswith(("phu-kien-", "amply-", "effects", "multi-effects", "integrated-effects")) or h == "amply":
        return "phu-kien"
    return None


def run_full_migration(create_pre_backup: bool = True) -> dict[str, Any]:
    """Run schema migrations and idempotently import all existing JSON/HTML data into SQLite."""
    import ui_shell

    backup_info = None
    if create_pre_backup and DB_PATH.exists():
        backup_info = create_backup(scope="database", note="Auto pre-migration backup", created_by="migration")

    applied = run_migrations()
    resolver = ImageResolver()
    now = utc_now_iso()

    report: dict[str, Any] = {
        "migrations_applied": applied,
        "pre_backup": backup_info["filename"] if backup_info else None,
        "roles": 0,
        "collections": 0,
        "brands": 0,
        "products": 0,
        "variants": 0,
        "articles": 0,
        "pages": 0,
        "media_indexed": 0,
        "banners": 0,
        "videos": 0,
        "showrooms": 0,
        "sections": 0,
        "menus": 0,
        "attributes": 0,
    }

    with db_session() as conn:
        # 1. Roles
        ensure_system_roles(conn)
        report["roles"] = conn.execute("SELECT COUNT(*) FROM roles").fetchone()[0]

        # 2. Collections (from data/collections.json)
        cols_file = DATA_DIR / "collections.json"
        handle_to_col_id: dict[str, int] = {}
        if cols_file.exists():
            raw_cols = json.loads(cols_file.read_text(encoding="utf-8"))
            for idx, c in enumerate(raw_cols):
                cid = int(c.get("id") or (1000000 + idx))
                handle = (c.get("handle") or f"col-{cid}").strip()
                title = rebrand_text(c.get("title") or handle)
                desc = clean_html_for_db(c.get("description") or "", resolver)
                img = resolver.resolve(c.get("image") or "") if c.get("image") else ""
                handle_to_col_id[handle] = cid
                existing = conn.execute("SELECT id FROM collections WHERE id = ? OR handle = ?", (cid, handle)).fetchone()
                if not existing:
                    conn.execute(
                        """
                        INSERT INTO collections
                            (id, handle, title, description, image_url, rule_type, rules_json, sort_order, is_visible, is_deleted, seo_title, created_at, updated_at)
                        VALUES (?, ?, ?, ?, ?, 'smart', ?, ?, 1, 0, ?, ?, ?)
                        """,
                        (cid, handle, title, desc, img, json.dumps({"smart_handle": handle}), idx, title, now, now),
                    )
            # Assign parent hierarchy (only if parent_id is still NULL so admin manual moves stay preserved)
            for handle, cid in handle_to_col_id.items():
                parent_h = infer_collection_parent_handle(handle)
                if parent_h and parent_h in handle_to_col_id and handle_to_col_id[parent_h] != cid:
                    conn.execute(
                        "UPDATE collections SET parent_id = ? WHERE id = ? AND parent_id IS NULL",
                        (handle_to_col_id[parent_h], cid),
                    )
        report["collections"] = conn.execute("SELECT COUNT(*) FROM collections WHERE is_deleted = 0").fetchone()[0]

        # 3. Products, Brands & Variants (from data/products.json)
        prods_file = DATA_DIR / "products.json"
        brand_cache: dict[str, int] = {
            r["name"].lower(): r["id"]
            for r in conn.execute("SELECT id, name FROM brands").fetchall()
        }

        def get_or_create_brand(vendor_name: str) -> int | None:
            v = rebrand_text((vendor_name or "").strip())
            if not v or v.lower() in ("khác", "other"):
                return None
            low = v.lower()
            if low in brand_cache:
                return brand_cache[low]
            base_slug = slugify(v)
            slug = base_slug
            suffix = 2
            while conn.execute("SELECT id FROM brands WHERE slug = ?", (slug,)).fetchone():
                slug = f"{base_slug}-{suffix}"
                suffix += 1
            cur = conn.execute(
                """
                INSERT INTO brands (name, slug, sort_order, is_visible, seo_title, created_at, updated_at)
                VALUES (?, ?, ?, 1, ?, ?, ?)
                """,
                (v, slug, len(brand_cache), v, now, now),
            )
            bid = int(cur.lastrowid)
            brand_cache[low] = bid
            return bid

        if prods_file.exists():
            raw_prods = json.loads(prods_file.read_text(encoding="utf-8"))
            existing_pids = {r["id"] for r in conn.execute("SELECT id FROM products").fetchall()}
            existing_vids = {r["id"] for r in conn.execute("SELECT id FROM product_variants").fetchall()}

            for idx, p in enumerate(raw_prods):
                pid = int(p.get("id") or (2000000000 + idx))
                handle = (p.get("handle") or f"product-{pid}").strip()
                vendor = rebrand_text((p.get("vendor") or "").strip())
                brand_id = get_or_create_brand(vendor)

                if pid in existing_pids:
                    continue

                title = rebrand_text(p.get("title") or handle)
                ptype = rebrand_text((p.get("product_type") or "").strip())
                variants = p.get("variants") or []
                v0 = variants[0] if variants else {}
                price_vnd = parse_price_vnd(v0.get("price"))
                compare_vnd = parse_price_vnd(v0.get("compare_at_price"))
                sku = (v0.get("sku") or "").strip()

                # Images
                local_imgs: list[str] = []
                seen_li: set[str] = set()
                img_obj = p.get("image")
                if isinstance(img_obj, dict) and img_obj.get("src"):
                    loc = resolver.resolve(img_obj["src"], handle)
                    local_imgs.append(loc)
                    seen_li.add(loc)
                elif isinstance(img_obj, str) and img_obj:
                    loc = resolver.resolve(img_obj, handle)
                    local_imgs.append(loc)
                    seen_li.add(loc)
                for im in p.get("images") or []:
                    src = im.get("src") if isinstance(im, dict) else im
                    if src:
                        loc = resolver.resolve(src, handle)
                        if loc not in seen_li:
                            local_imgs.append(loc)
                            seen_li.add(loc)
                featured_image = local_imgs[0] if local_imgs else "/assets/images/no-image.png"

                # Tags & video
                tags_raw = p.get("tags")
                if isinstance(tags_raw, list):
                    tags_list = [str(t).strip() for t in tags_raw if str(t).strip()]
                elif isinstance(tags_raw, str) and tags_raw:
                    tags_list = [t.strip() for t in tags_raw.split(",") if t.strip()]
                else:
                    tags_list = []
                video_url = ""
                for t in tags_list:
                    if t.lower().startswith("video_http"):
                        video_url = t[len("video_"):].strip()
                        break

                body_raw = p.get("body_html") or ""
                short_desc = ""
                if "####" in body_raw:
                    parts_body = body_raw.split("####", 1)
                    short_desc = clean_html_for_db(parts_body[0], resolver, handle)
                    body_clean = clean_html_for_db(body_raw, resolver, handle)
                else:
                    body_clean = clean_html_for_db(body_raw, resolver, handle)

                # Condition hint from title/handle without inventing stock!
                low_th = (title + " " + handle).lower()
                cond = "new" if (" new" in low_th or low_th.endswith("-new") or " mới" in low_th) else "unspecified"
                is_contact = 1 if price_vnd <= 0 else 0
                created_at = p.get("created_at") or now
                updated_at = p.get("updated_at") or now

                # Check handle collision just in case
                if conn.execute("SELECT id FROM products WHERE handle = ?", (handle,)).fetchone():
                    handle = f"{handle}-{pid}"

                conn.execute(
                    """
                    INSERT INTO products (
                        id, handle, title, model, sku, vendor, brand_id, product_type,
                        condition, short_description, body_html, specs_json,
                        featured_image, images_json, video_url, tags_json, options_json,
                        price_vnd, compare_at_price_vnd, sale_price_vnd, cost_price_vnd,
                        is_contact_price, is_featured, status, is_deleted,
                        seo_title, sort_order, created_at, updated_at
                    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, '{}', ?, ?, ?, ?, ?, ?, ?, 0, NULL, ?, 0, 'published', 0, ?, ?, ?, ?)
                    """,
                    (
                        pid, handle, title, sku, sku, vendor, brand_id, ptype,
                        cond, short_desc, body_clean,
                        featured_image, json.dumps(local_imgs, ensure_ascii=False), video_url,
                        json.dumps(tags_list, ensure_ascii=False),
                        json.dumps(p.get("options") or [], ensure_ascii=False),
                        price_vnd, compare_vnd, is_contact, title, idx, created_at, updated_at,
                    ),
                )
                existing_pids.add(pid)

                # Variants — note: inventory_quantity stays NULL (untracked) because source JSON does not have real verified physical stock counts!
                if not variants:
                    vid = pid * 10 + 1
                    if vid not in existing_vids:
                        conn.execute(
                            """
                            INSERT INTO product_variants (
                                id, product_id, title, sku, option1, price_vnd, compare_at_price_vnd,
                                inventory_quantity, inventory_status, featured_image, available, position, created_at, updated_at
                            ) VALUES (?, ?, 'Default Title', ?, 'Default Title', ?, ?, NULL, 'untracked', ?, 1, 1, ?, ?)
                            """,
                            (vid, pid, sku, price_vnd, compare_vnd, featured_image, created_at, updated_at),
                        )
                        existing_vids.add(vid)
                else:
                    for v_idx, v in enumerate(variants, start=1):
                        vid = int(v.get("id") or (pid * 100 + v_idx))
                        if vid in existing_vids:
                            continue
                        v_price = parse_price_vnd(v.get("price"))
                        v_cmp = parse_price_vnd(v.get("compare_at_price"))
                        fi = v.get("featured_image")
                        v_img = ""
                        if isinstance(fi, dict) and fi.get("src"):
                            v_img = resolver.resolve(fi["src"], handle)
                        elif isinstance(fi, str) and fi:
                            v_img = resolver.resolve(fi, handle)
                        opt1 = v.get("option1") or v.get("title") or "Default Title"
                        conn.execute(
                            """
                            INSERT INTO product_variants (
                                id, product_id, title, sku, barcode, option1, option2, option3,
                                color, condition, price_vnd, compare_at_price_vnd, sale_price_vnd,
                                inventory_quantity, inventory_status, featured_image, available, position, created_at, updated_at
                            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 0, NULL, 'untracked', ?, ?, ?, ?, ?)
                            """,
                            (
                                vid, pid, v.get("title") or opt1, (v.get("sku") or "").strip(),
                                v.get("barcode") or "", opt1, v.get("option2") or "", v.get("option3") or "",
                                opt1 if opt1 != "Default Title" else "", cond,
                                v_price, v_cmp, v_img, 1 if v.get("available", True) else 0, v_idx, created_at, updated_at,
                            ),
                        )
                        existing_vids.add(vid)

        report["brands"] = conn.execute("SELECT COUNT(*) FROM brands").fetchone()[0]
        report["products"] = conn.execute("SELECT COUNT(*) FROM products WHERE is_deleted = 0").fetchone()[0]
        report["variants"] = conn.execute("SELECT COUNT(*) FROM product_variants").fetchone()[0]

        # Attach partner logo images where brand name matches (clean, non-destructive)
        partner_logos = [
            ("Mayga", "/assets/images/hp_img_1.jpg"),
            ("Flykeys", "/assets/images/hp_img_2.jpg"),
            ("Yamaha", "/assets/images/hp_img_3.jpg"),
            ("Kawai", "/assets/images/hp_img_4.jpg"),
            ("Roland", "/assets/images/hp_img_5.jpg"),
            ("Nux", "/assets/images/hp_img_6.jpg"),
            ("Casio", "/assets/images/hp_img_7.jpg"),
            ("Young Chang", "/assets/images/hp_img_8.jpg"),
            ("C. Bechstein", "/assets/images/hp_img_9.jpg"),
            ("Bremen", "/assets/images/hp_img_10.jpg"),
        ]
        for bname, blogo in partner_logos:
            conn.execute(
                "UPDATE brands SET logo_url = ? WHERE lower(name) = lower(?) AND (logo_url IS NULL OR logo_url = '')",
                (blogo, bname),
            )

        # 4. Instrument Attributes
        for grp, key, lbl, itype, opts, unit, order in DEFAULT_ATTRIBUTES:
            conn.execute(
                """
                INSERT OR IGNORE INTO product_attributes
                    (instrument_group, attr_key, label, input_type, options_json, unit, sort_order, is_active)
                VALUES (?, ?, ?, ?, ?, ?, ?, 1)
                """,
                (grp, key, lbl, itype, json.dumps(opts, ensure_ascii=False), unit, order),
            )
        report["attributes"] = conn.execute("SELECT COUNT(*) FROM product_attributes").fetchone()[0]

        # 5. Articles (from data/blogs.json)
        blogs_file = DATA_DIR / "blogs.json"
        if blogs_file.exists():
            raw_blogs = json.loads(blogs_file.read_text(encoding="utf-8"))
            existing_art_keys = {
                (r["category"], r["slug"])
                for r in conn.execute("SELECT category, slug FROM articles").fetchall()
            }
            for b in raw_blogs:
                slug = (b.get("slug") or "").strip()
                cat = (b.get("category") or "news").strip()
                if not slug or (cat, slug) in existing_art_keys:
                    continue
                title = rebrand_text(b.get("title") or slug)
                excerpt = rebrand_text(b.get("excerpt") or "")
                author = rebrand_text(b.get("author") or "Piano Miền Bắc")
                pub_at = b.get("published_at") or ""
                imgs = [resolver.resolve(im) for im in (b.get("images") or []) if im]
                feat = imgs[0] if imgs else ""
                body_raw = b.get("content_html") or ""
                if not body_raw:
                    hf = BLOGS_HTML_DIR / f"{slug}.html"
                    if not hf.exists():
                        hf = BLOGS_HTML_DIR / f"{cat}-{slug}.html"
                    if hf.exists():
                        sp = BeautifulSoup(hf.read_text(encoding="utf-8"), "lxml")
                        ab = sp.select_one(".article-body")
                        if ab:
                            body_raw = "".join(str(c) for c in ab.contents)
                body_clean = clean_html_for_db(body_raw, resolver)
                conn.execute(
                    """
                    INSERT INTO articles (
                        slug, category, title, author, excerpt, content_html, featured_image,
                        images_json, related_product_ids_json, status, published_at, is_deleted,
                        seo_title, seo_description, created_at, updated_at
                    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, '[]', 'published', ?, 0, ?, ?, ?, ?)
                    """,
                    (
                        slug, cat, title, author, excerpt, body_clean, feat,
                        json.dumps(imgs, ensure_ascii=False), pub_at,
                        title, excerpt[:160], now, now,
                    ),
                )
                existing_art_keys.add((cat, slug))
        report["articles"] = conn.execute("SELECT COUNT(*) FROM articles WHERE is_deleted = 0").fetchone()[0]

        # 6. Static Pages (from data/pages.json & frontend/pages/*.html)
        pages_meta: dict[str, dict] = {}
        pages_file = DATA_DIR / "pages.json"
        if pages_file.exists():
            for pg in json.loads(pages_file.read_text(encoding="utf-8")):
                pages_meta[pg["slug"]] = pg

        existing_page_slugs = {r["slug"] for r in conn.execute("SELECT slug FROM pages").fetchall()}
        if PAGES_DIR.exists():
            for pfile in sorted(PAGES_DIR.glob("*.html")):
                slug = pfile.stem
                if slug in ("frontpage", "so-sanh") or slug in existing_page_slugs:
                    continue
                raw = pfile.read_text(encoding="utf-8")
                soup = BeautifulSoup(raw, "lxml")
                main_el = soup.select_one("main.main-content") or soup.select_one("#page-wrapper") or soup.body
                body_c = (
                    main_el.select_one(".page-body")
                    or main_el.select_one(".rte")
                    or main_el.select_one(".wrapper .inner")
                    or main_el
                ) if main_el else soup
                h1 = body_c.find("h1") if body_c else None
                title = ""
                if h1:
                    title = rebrand_text(h1.get_text(" ", strip=True))
                    h1.decompose()
                if not title and slug in pages_meta:
                    title = re.sub(r"\s*[–-]\s*Piano\s+Miền\s+Bắc\s*$", "", rebrand_text(html.unescape(pages_meta[slug].get("title") or "")), flags=re.I).strip()
                if not title:
                    title = slug.replace("-", " ").title()
                cleaned = clean_html_for_db("".join(str(c) for c in body_c.contents), resolver) if body_c else ""
                conn.execute(
                    """
                    INSERT INTO pages (slug, title, content_html, status, is_deleted, seo_title, created_at, updated_at)
                    VALUES (?, ?, ?, 'published', 0, ?, ?, ?)
                    """,
                    (slug, title, cleaned, title, now, now),
                )
                existing_page_slugs.add(slug)
        report["pages"] = conn.execute("SELECT COUNT(*) FROM pages WHERE is_deleted = 0").fetchone()[0]

        # 7. Menus (Main Header, Footer Quick, Footer Policies)
        if not conn.execute("SELECT id FROM menus WHERE code = 'main_header'").fetchone():
            nav_tree = []
            for item in ui_shell.NAV_ITEMS:
                cols = []
                for col in item.get("columns") or []:
                    cols.append(
                        {
                            "title": col["title"],
                            "href": col["href"],
                            "links": [{"label": lbl, "href": href} for lbl, href in col.get("links") or []],
                        }
                    )
                nav_tree.append(
                    {
                        "id": item["id"],
                        "label": item["label"],
                        "href": item["href"],
                        "target_type": "collection" if item["href"].startswith("/collections/") else "url",
                        "mega_menu": True,
                        "columns": cols,
                    }
                )
            conn.execute(
                "INSERT INTO menus (code, name, items_json, updated_at) VALUES ('main_header', 'Menu điều hướng chính (Header)', ?, ?)",
                (json.dumps(nav_tree, ensure_ascii=False), now),
            )
        if not conn.execute("SELECT id FROM menus WHERE code = 'footer_quick'").fetchone():
            fq = [
                {"label": "Đàn Piano Cơ", "href": "/collections/dan-piano-co"},
                {"label": "Piano Điện Mới Chính Hãng", "href": "/collections/piano-dien-moi-1"},
                {"label": "Piano Điện Cũ Nhật Bản", "href": "/collections/piano-dien-cu"},
                {"label": "Thế Giới Đàn Guitar", "href": "/collections/dan-guitar"},
                {"label": "Nhạc Cụ Khác & Phụ Kiện", "href": "/collections/phu-kien"},
                {"label": "Tin Tức & Kiến Thức", "href": "/blogs/all"},
            ]
            conn.execute(
                "INSERT INTO menus (code, name, items_json, updated_at) VALUES ('footer_quick', 'Liên kết nhanh (Footer)', ?, ?)",
                (json.dumps(fq, ensure_ascii=False), now),
            )
        if not conn.execute("SELECT id FROM menus WHERE code = 'footer_policies'").fetchone():
            fp = [
                {"label": "Giới thiệu Piano Miền Bắc", "href": "/pages/gioi-thieu"},
                {"label": "Bảo hành & Bảo trì sản phẩm", "href": "/pages/bao-hanh-bao-tri-san-pham"},
                {"label": "Chính sách bảo hành Piano", "href": "/pages/chinh-sach-bao-hanh-tai-piano-ha-noi"},
                {"label": "Chính sách đổi trả", "href": "/pages/chinh-sach-doi-tra"},
                {"label": "Mua hàng & Thanh toán", "href": "/pages/mua-hang-va-thanh-toan"},
                {"label": "Chính sách bảo mật", "href": "/pages/chinh-sach-bao-mat"},
                {"label": "Liên hệ & Hệ thống showroom", "href": "/pages/lienhe"},
            ]
            conn.execute(
                "INSERT INTO menus (code, name, items_json, updated_at) VALUES ('footer_policies', 'Chính sách & Hỗ trợ (Footer)', ?, ?)",
                (json.dumps(fp, ensure_ascii=False), now),
            )
        report["menus"] = conn.execute("SELECT COUNT(*) FROM menus").fetchone()[0]

        # 8. Hero Banners (exact 4 approved slides)
        if conn.execute("SELECT COUNT(*) FROM banners").fetchone()[0] == 0:
            hero_slides = [
                ("hero", "Bộ sưu tập piano cơ", "Vẻ đẹp của âm thanh nguyên bản.", "Khám phá bộ sưu tập", "/collections/dan-piano-co", "/assets/images/hero-piano-co.jpg", "/assets/images/hero-piano-co.jpg", 1),
                ("hero", "Piano điện mới chính hãng", "Công nghệ âm thanh hiện đại cho không gian đương đại.", "Xem piano điện mới", "/collections/piano-dien-moi-1", "/assets/images/hero-piano-dien-moi.jpg", "/assets/images/hero-piano-dien-moi.jpg", 2),
                ("hero", "Piano điện Nhật Bản tuyển chọn", "Cảm giác phím chân thực, bền bỉ theo thời gian.", "Xem piano điện cũ", "/collections/piano-dien-cu", "/assets/images/hero-piano-dien-cu.jpg", "/assets/images/hero-piano-dien-cu.jpg", 3),
                ("hero", "Thế giới đàn guitar", "Gỗ tuyển chọn, cộng hưởng mộc mạc cho mọi phong cách.", "Khám phá guitar", "/collections/dan-guitar", "/assets/images/hero-guitar.jpg", "/assets/images/hero-guitar.jpg", 4),
            ]
            for pl, t, sub, cta, href, dimg, mimg, order in hero_slides:
                conn.execute(
                    """
                    INSERT INTO banners
                        (placement, title, subtitle, cta_text, cta_href, desktop_image, mobile_image, sort_order, is_active, created_at, updated_at)
                    VALUES (?, ?, ?, ?, ?, ?, ?, ?, 1, ?, ?)
                    """,
                    (pl, t, sub, cta, href, dimg, mimg, order, now, now),
                )
        report["banners"] = conn.execute("SELECT COUNT(*) FROM banners").fetchone()[0]

        # 9. Videos (from ui_shell.RAW_VIDEO_PLAYLIST)
        if conn.execute("SELECT COUNT(*) FROM videos").fetchone()[0] == 0:
            for idx, v in enumerate(ui_shell.RAW_VIDEO_PLAYLIST, start=1):
                rel_pid = None
                h_rel = (v.get("handle") or "").strip()
                if h_rel:
                    row_p = conn.execute("SELECT id, featured_image FROM products WHERE handle = ?", (h_rel,)).fetchone()
                    if row_p:
                        rel_pid = row_p["id"]
                yt_id = v.get("yt_id") or ""
                thumb = f"https://img.youtube.com/vi/{yt_id}/hqdefault.jpg" if yt_id else ""
                conn.execute(
                    """
                    INSERT INTO videos
                        (title, description, source_type, video_url, youtube_id, thumbnail_url, related_product_id, is_featured, is_active, sort_order, created_at, updated_at)
                    VALUES (?, ?, 'youtube', ?, ?, ?, ?, ?, 1, ?, ?, ?)
                    """,
                    (
                        v["title"],
                        v.get("views") or "",
                        f"https://www.youtube.com/watch?v={yt_id}" if yt_id else "",
                        yt_id,
                        thumb,
                        rel_pid,
                        1 if idx == 1 else 0,
                        idx,
                        now,
                        now,
                    ),
                )
        report["videos"] = conn.execute("SELECT COUNT(*) FROM videos").fetchone()[0]

        # 10. Showrooms
        if conn.execute("SELECT COUNT(*) FROM showrooms").fetchone()[0] == 0:
            default_showrooms = [
                ("Showroom 01 — Nguyễn Xiển", "LK39 Phố đi bộ Carnaby, KĐT Rue De Charm, 214 Nguyễn Xiển, Thanh Xuân, Hà Nội", "0985 982 949", "8h00 – 21h00", "/assets/images/hero-piano-co.jpg", "https://maps.google.com/?q=214+Nguyen+Xien+Thanh+Xuan+Ha+Noi", 1),
                ("Showroom 02 — Roman Plaza", "LK0104 Roman Plaza, Đường Tố Hữu, Nam Từ Liêm, Hà Nội", "0985 982 949", "8h00 – 21h00", "/assets/images/hero-piano-dien-moi.jpg", "https://maps.google.com/?q=Roman+Plaza+To+Huu+Nam+Tu+Liem+Ha+Noi", 2),
                ("Showroom 03 & Tổng kho", "Số 28 ngõ 118 Nguyễn Khánh Toàn, Cầu Giấy & Tổng kho 300 Nguyễn Xiển, Hà Nội", "0243 2636 222", "8h00 – 21h00", "/assets/images/hero-piano-dien-cu.jpg", "https://maps.google.com/?q=300+Nguyen+Xien+Ha+Noi", 3),
            ]
            for name, addr, hot, hrs, img, map_u, order in default_showrooms:
                conn.execute(
                    """
                    INSERT INTO showrooms (name, address, hotline, hours, image_url, map_url, sort_order, is_visible, created_at, updated_at)
                    VALUES (?, ?, ?, ?, ?, ?, ?, 1, ?, ?)
                    """,
                    (name, addr, hot, hrs, img, map_u, order, now, now),
                )
        report["showrooms"] = conn.execute("SELECT COUNT(*) FROM showrooms").fetchone()[0]

        # 11. Homepage Sections
        for skey, stype, stitle, order, vis, cfg in DEFAULT_HOMEPAGE_SECTIONS:
            conn.execute(
                """
                INSERT OR IGNORE INTO sections
                    (page_key, section_key, section_type, title, sort_order, is_visible, settings_json, updated_at)
                VALUES ('home', ?, ?, ?, ?, ?, ?, ?)
                """,
                (skey, stype, stitle, order, 1 if vis else 0, json.dumps(cfg, ensure_ascii=False), now),
            )
        report["sections"] = conn.execute("SELECT COUNT(*) FROM sections").fetchone()[0]

        # 12. Theme Settings Presets
        if not conn.execute("SELECT id FROM theme_settings WHERE preset_name = 'flagship-default'").fetchone():
            conn.execute(
                """
                INSERT INTO theme_settings (preset_name, label, is_active, is_default, settings_json, updated_at)
                VALUES ('flagship-default', 'Flagship Piano Miền Bắc (Mặc định)', 1, 1, ?, ?)
                """,
                (json.dumps(DEFAULT_THEME_SETTINGS, ensure_ascii=False), now),
            )
        if not conn.execute("SELECT id FROM theme_settings WHERE preset_name = 'showroom-warm'").fetchone():
            conn.execute(
                """
                INSERT INTO theme_settings (preset_name, label, is_active, is_default, settings_json, updated_at)
                VALUES ('showroom-warm', 'Showroom Ngà Ấm (Biến thể)', 0, 0, ?, ?)
                """,
                (json.dumps(WARM_PRESET_SETTINGS, ensure_ascii=False), now),
            )

        # 13. Site Settings
        for k, (val, grp) in DEFAULT_SITE_SETTINGS.items():
            conn.execute(
                "INSERT OR IGNORE INTO site_settings (key, value_json, group_name, updated_at) VALUES (?, ?, ?, ?)",
                (k, json.dumps(val, ensure_ascii=False), grp, now),
            )

        # 14. Index core Media files (assets/images/* + uploaded media) into `media` table
        existing_media_urls = {r["url"] for r in conn.execute("SELECT url FROM media").fetchall()}
        if ASSETS_IMAGES_DIR.exists():
            for f in sorted(ASSETS_IMAGES_DIR.iterdir()):
                if not f.is_file():
                    continue
                ext = f.suffix.lower()
                if ext not in (".jpg", ".jpeg", ".png", ".webp", ".gif"):
                    continue
                url = f"/assets/images/{f.name}"
                if url in existing_media_urls:
                    continue
                w, h = None, None
                try:
                    with Image.open(f) as im:
                        w, h = im.size
                except Exception:
                    pass
                cat = "banner" if f.name.startswith(("hero-", "ms_banner")) else (
                    "category" if f.name.startswith("cat-") else (
                        "brand" if f.name.startswith(("logo", "hp_img", "favicon")) else "general"
                    )
                )
                mime = {".jpg": "image/jpeg", ".jpeg": "image/jpeg", ".png": "image/png", ".webp": "image/webp", ".gif": "image/gif"}.get(ext, "image/jpeg")
                conn.execute(
                    """
                    INSERT INTO media (filename, original_filename, folder, file_path, url, mime_type, media_type, size_bytes, width, height, alt_text, category, created_at, updated_at)
                    VALUES (?, ?, 'assets', ?, ?, ?, 'image', ?, ?, ?, ?, ?, ?, ?)
                    """,
                    (f.name, f.name, str(f.relative_to(ROOT_DIR).as_posix()), url, mime, f.stat().st_size, w, h, f.stem.replace("-", " "), cat, now, now),
                )
                existing_media_urls.add(url)
        report["media_indexed"] = conn.execute("SELECT COUNT(*) FROM media").fetchone()[0]

    return report


if __name__ == "__main__":
    res = run_full_migration(create_pre_backup=True)
    print(json.dumps(res, ensure_ascii=False, indent=2))
