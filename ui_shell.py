import html
import json
import math
import re
import urllib.parse
from typing import Optional

from bs4 import BeautifulSoup

# ---------------------------------------------------------------------------
# Navigation Structure (100% Real Verified Handles from data/collections.json, blogs, pages)
# ---------------------------------------------------------------------------
NAV_ITEMS = [
    {
        "id": "piano-co",
        "label": "Piano cơ",
        "href": "/collections/dan-piano-co",
        "columns": [
            {
                "title": "Grand Piano",
                "href": "/collections/dan-grand-piano",
                "links": [
                    ("Grand Piano Mới", "/collections/grand-piano-new"),
                    ("Grand Piano Steinway & Sons", "/collections/grand-piano-steinway-sons"),
                    ("Grand Piano C. Bechstein", "/collections/grand-piano-c-bechstein"),
                    ("Grand Piano Blüthner", "/collections/grand-piano-bl-thner"),
                    ("Grand Piano Yamaha", "/collections/grand-piano-yamaha"),
                    ("Grand Piano Kawai", "/collections/grand-piano-kawai"),
                    ("Grand Piano thương hiệu khác", "/collections/grand-piano-thuong-hieu-khac"),
                ],
            },
            {
                "title": "Upright Piano",
                "href": "/collections/dan-upright-piano",
                "links": [
                    ("Upright Piano Mới", "/collections/upright-piano-new"),
                    ("Upright Piano Yamaha", "/collections/upright-piano-yamaha"),
                    ("Upright Piano Kawai", "/collections/upright-piano-kawai"),
                    ("Upright Piano Japan", "/collections/upright-piano-japan"),
                    ("Upright Piano Korean", "/collections/upright-piano-korean"),
                    ("Upright Piano thương hiệu khác", "/collections/upright-piano-thuong-hieu-khac"),
                ],
            },
            {
                "title": "Thương hiệu nổi bật",
                "href": "/collections/dan-piano-co",
                "links": [
                    ("Upright Piano Apollo", "/collections/upright-piano-apollo"),
                    ("Upright Piano Atlas", "/collections/upright-piano-atlas"),
                    ("Upright Piano Diapason", "/collections/upright-piano-diapason"),
                    ("Upright Piano Victor", "/collections/upright-piano-victor"),
                    ("Upright Piano Samick", "/collections/upright-piano-samick"),
                    ("Upright Piano Youngchang", "/collections/upright-piano-youngchang"),
                ],
            },
        ],
    },
    {
        "id": "piano-dien-moi",
        "label": "Piano điện mới",
        "href": "/collections/piano-dien-moi-1",
        "columns": [
            {
                "title": "Thương hiệu Nhật Bản",
                "href": "/collections/piano-dien-moi-1",
                "links": [
                    ("Piano Điện Yamaha Mới", "/collections/piano-dien-yamaha-moi"),
                    ("Piano Điện Roland Mới", "/collections/piano-dien-roland-moi"),
                    ("Piano Điện Kawai Mới", "/collections/piano-dien-kawai-moi"),
                    ("Piano Điện Casio Mới", "/collections/piano-dien-casio-moi"),
                    ("Piano Điện Korg Mới", "/collections/piano-dien-krog-moi"),
                ],
            },
            {
                "title": "Thương hiệu hiện đại & Di động",
                "href": "/collections/dan-piano-dien-moi-ban-chay",
                "links": [
                    ("Piano Điện Flykeys Mới", "/collections/piano-dien-flykeys-moi"),
                    ("Piano Điện Bremen Mới", "/collections/piano-dien-bremen"),
                    ("Piano Điện Mayga Mới", "/collections/piano-dien-mayga-moi"),
                    ("Piano Điện Nux Mới", "/collections/piano-dien-nux-moi"),
                    ("Piano Điện Xách Tay Mới", "/collections/piano-dien-xach-tay-moi"),
                    ("Piano Điện Mới Bán Chạy", "/collections/dan-piano-dien-moi-ban-chay"),
                ],
            },
        ],
    },
    {
        "id": "piano-dien-cu",
        "label": "Piano điện cũ",
        "href": "/collections/piano-dien-cu",
        "columns": [
            {
                "title": "Dòng Yamaha phổ biến",
                "href": "/collections/piano-dien-yamaha",
                "links": [
                    ("Tất cả Piano Điện Yamaha", "/collections/piano-dien-yamaha"),
                    ("Yamaha Clavinova CLP", "/collections/yamaha-clp"),
                    ("Yamaha Clavinova CVP", "/collections/yamaha-cvp"),
                    ("Yamaha Arius YDP", "/collections/yamaha-ydp"),
                    ("Yamaha Series P", "/collections/yamaha-p"),
                    ("Yamaha Series DUP", "/collections/yamaha-series-dup"),
                    ("Yamaha Series DGP", "/collections/yamaha-series-dgp"),
                ],
            },
            {
                "title": "Thương hiệu khác",
                "href": "/collections/piano-dien-cu",
                "links": [
                    ("Piano Điện Kawai", "/collections/piano-dien-kawai"),
                    ("Piano Điện Roland", "/collections/piano-dien-roland"),
                    ("Piano Điện Korg", "/collections/piano-dien-korg"),
                    ("Piano Điện Casio", "/collections/piano-dien-casio"),
                    ("Piano Điện Technics", "/collections/piano-dien-technics"),
                    ("Piano Điện Columbia", "/collections/piano-dien-columbia"),
                    ("Piano Điện Kurzweil", "/collections/piano-dien-kurzweil"),
                ],
            },
            {
                "title": "Theo phân khúc",
                "href": "/collections/dan-piano-dien",
                "links": [
                    ("Piano Điện Giả Cơ (Hybrid)", "/collections/piano-dien-gia-co"),
                    ("Piano Điện Giá Rẻ", "/collections/piano-dien-gia-re"),
                    ("Tất cả Đàn Piano Điện", "/collections/dan-piano-dien"),
                ],
            },
        ],
    },
    {
        "id": "guitar",
        "label": "Guitar",
        "href": "/collections/dan-guitar",
        "columns": [
            {
                "title": "Phân loại Guitar",
                "href": "/collections/dan-guitar",
                "links": [
                    ("Guitar Acoustic", "/collections/guitar-acoustic"),
                    ("Guitar Classic", "/collections/guitar-classic"),
                    ("Guitar Electric - Bass", "/collections/guitar-electric-bass"),
                    ("Guitar Mini", "/collections/guitar-mini"),
                    ("Guitar 12 String", "/collections/guitar-12-string"),
                    ("Guitar Vọng Cổ", "/collections/guitar-vong-co"),
                    ("Guitar cho người mới", "/collections/guitar-cho-nguoi-moi"),
                    ("Guitar Secondhand", "/collections/guitar-secondhand"),
                ],
            },
            {
                "title": "Thương hiệu Guitar",
                "href": "/collections/dan-guitar",
                "links": [
                    ("Guitar Yamaha", "/collections/guitar-yamaha"),
                    ("Guitar Ba Đờn", "/collections/guitar-ba-don"),
                    ("Guitar Epiphone", "/collections/guitar-epiphone"),
                    ("Guitar Fender", "/collections/guitar-fender"),
                    ("Guitar Martin", "/collections/guitar-martin"),
                    ("Guitar Taylor", "/collections/guitar-taylor"),
                    ("Guitar Cordoba", "/collections/guitar-cordoba"),
                    ("Guitar Takamine", "/collections/guitar-takamine"),
                ],
            },
            {
                "title": "Thương hiệu khác",
                "href": "/collections/dan-guitar",
                "links": [
                    ("Guitar Mantic", "/collections/guitar-mantic"),
                    ("Guitar Morrison", "/collections/guitar-morrison"),
                    ("Guitar Rosen", "/collections/guitar-rosen"),
                    ("Guitar Takla", "/collections/guitar-takla"),
                    ("Đàn Ukulele", "/collections/dan-ukulele"),
                ],
            },
        ],
    },
    {
        "id": "nhac-cu-khac",
        "label": "Nhạc cụ khác",
        "href": "/collections/nhac-cu-khac",
        "columns": [
            {
                "title": "Đàn Organ & Keyboard",
                "href": "/collections/dan-organ",
                "links": [
                    ("Tất cả Đàn Organ", "/collections/dan-organ"),
                    ("Organ Yamaha", "/collections/organ-yamaha"),
                    ("Organ Casio", "/collections/organ-casio"),
                    ("Organ Roland", "/collections/organ-roland"),
                    ("Organ Korg", "/collections/organ-krog"),
                    ("Organ Kurzweil", "/collections/organ-kurzweil"),
                    ("Organ Nhà Thờ", "/collections/organ-nha-tho"),
                    ("Keyboard", "/collections/keyboard"),
                ],
            },
            {
                "title": "Nhạc cụ bộ hơi",
                "href": "/collections/nhac-cu-bo-hoi",
                "links": [
                    ("Kèn Saxophone", "/collections/ken-saxophone"),
                    ("Kèn Clarinet", "/collections/ken-clarinet"),
                    ("Sáo Flute", "/collections/sao-flute"),
                    ("Kèn Điện", "/collections/ken-dien"),
                    ("Kèn Trumpet", "/collections/ken-trumpet"),
                    ("Kèn Trombone", "/collections/ken-trombone"),
                    ("Kèn Horn", "/collections/ken-horn"),
                    ("Kèn Cornet", "/collections/ken-cornet"),
                ],
            },
            {
                "title": "Trống & Nhạc cụ khác",
                "href": "/collections/trong-dien-tu",
                "links": [
                    ("Trống Điện Tử", "/collections/trong-dien-tu"),
                    ("Đàn Ukulele", "/collections/dan-ukulele"),
                    ("Tất cả Nhạc cụ khác", "/collections/nhac-cu-khac"),
                ],
            },
        ],
    },
    {
        "id": "phu-kien",
        "label": "Phụ kiện",
        "href": "/collections/phu-kien",
        "columns": [
            {
                "title": "Phụ kiện Piano & Organ",
                "href": "/collections/phu-kien-piano-organ",
                "links": [
                    ("Phụ kiện Piano - Organ", "/collections/phu-kien-piano-organ"),
                    ("Phụ kiện Piano", "/collections/phu-kien-piano"),
                    ("Phụ kiện Organ", "/collections/phu-kien-organ"),
                    ("Phụ kiện Guitar", "/collections/phu-kien-guitar"),
                ],
            },
            {
                "title": "Amply & Effects",
                "href": "/collections/amply",
                "links": [
                    ("Tất cả Amply", "/collections/amply"),
                    ("Amply Guitar Điện", "/collections/amply-guitar-dien"),
                    ("Amply Guitar Acoustic", "/collections/amply-guitar-acoustic"),
                    ("Amply Guitar Bass", "/collections/amply-guitar-bass"),
                    ("Amply Trống Điện", "/collections/amply-trong-dien"),
                    ("Effects", "/collections/effects"),
                    ("Multi-Effects", "/collections/multi-effects"),
                    ("Integrated Effects", "/collections/integrated-effects"),
                ],
            },
        ],
    },
    {
        "id": "tin-tuc",
        "label": "Tin tức",
        "href": "/blogs/all",
        "columns": [
            {
                "title": "Chuyên mục Tin tức",
                "href": "/blogs/all",
                "links": [
                    ("Tất cả bài viết", "/blogs/all"),
                    ("Tin Tức & Sự Kiện", "/blogs/news"),
                    ("Danh Sách Hàng Mới Về", "/blogs/danh-sach-hang-moi-ve"),
                    ("Tin Khuyến Mãi", "/blogs/khuyen-mai"),
                    ("Ý Kiến Khách Hàng", "/blogs/y-kien-khach-hang"),
                    ("Tuyển Dụng", "/blogs/tuyen-dung-1"),
                ],
            },
            {
                "title": "Chính sách & Hỗ trợ",
                "href": "/pages/gioi-thieu",
                "links": [
                    ("Giới thiệu Piano Miền Bắc", "/pages/gioi-thieu"),
                    ("Bảo hành & Bảo trì sản phẩm", "/pages/bao-hanh-bao-tri-san-pham"),
                    ("Chính sách bảo hành Piano", "/pages/chinh-sach-bao-hanh-tai-piano-ha-noi"),
                    ("Chính sách đổi trả", "/pages/chinh-sach-doi-tra"),
                    ("Mua hàng & Thanh toán", "/pages/mua-hang-va-thanh-toan"),
                    ("Hướng dẫn mua hàng trả góp", "/blogs/news/mua-dan-piano-tra-gop-o-dau"),
                ],
            },
        ],
    },
]

# Real Video Shopping Playlist extracted from original index.html (validated against store at render time)
RAW_VIDEO_PLAYLIST = [
    {"yt_id": "ke0Bn8_L4s0", "handle": "piano-yamaha-u1h", "title": "Trải nghiệm âm thanh Piano Yamaha U1H", "views": "6.235 lượt xem"},
    {"yt_id": "dYxhw3Hv7DU", "handle": "piano-yamaha-u3h", "title": "Đánh giá chi tiết Piano Yamaha U3H", "views": "6.352 lượt xem"},
    {"yt_id": "VsUgQO6eA34", "handle": "piano-yamaha-u3a", "title": "Piano cơ Upright Yamaha U3A Nhật Bản", "views": "9.685 lượt xem"},
    {"yt_id": "KpL0OWeEtEo", "handle": "piano-yamaha-u30a", "title": "Piano Yamaha U30A cao cấp", "views": "6.534 lượt xem"},
    {"yt_id": "-J3yfmpn4oc", "handle": "piano-yamaha-hq100sx", "title": "Piano Yamaha HQ100SX tích hợp Silent", "views": "4.521 lượt xem"},
    {"yt_id": "70uzz4ym-o8", "handle": "piano-yamaha-dgp-7", "title": "Piano Yamaha DGP-7 dáng Baby Grand", "views": "3.001 lượt xem"},
    {"yt_id": "Bhopp9dxE-8", "handle": "piano-flykeys-fp6-new-2", "title": "Piano Điện Flykeys FP6 New", "views": "12.769 lượt xem"},
    {"yt_id": "MFhK3IwEzJk", "handle": "piano-flykeys-fd05-wh-new", "title": "Piano Điện Flykeys FD05 New", "views": "4.589 lượt xem"},
    {"yt_id": "GJLiigUtkZc", "handle": "piano-flykeys-lk-03s", "title": "Piano Điện Flykeys LK03S New", "views": "2.685 lượt xem"},
    {"yt_id": "l0IMQ6ozovY", "handle": "", "title": "Showroom Piano Miền Bắc — LK39 Phố đi bộ Carnaby, 214 Nguyễn Xiển", "views": "15.465 lượt xem"},
    {"yt_id": "WDUJnpE0F2A", "handle": "", "title": "Showroom Grand Piano & Upright Piano — Cơ sở Roman Plaza Tố Hữu", "views": "3.021 lượt xem"},
    {"yt_id": "k5rD4c-u_4I", "handle": "", "title": "Không gian trưng bày Piano điện mới fullbox tại Piano Miền Bắc", "views": "1.117 lượt xem"},
]

# Real Promotional Campaigns preserved from original homepage #sync1 banners
PROMO_CAMPAIGNS = [
    {
        "title": "Piano Flykeys — Dòng Bán Chạy",
        "sub": "Đàn mới fullbox chính hãng từ Pearl River Group",
        "href": "/collections/piano-dien-flykeys-moi",
        "img": "/assets/images/ms_banner_img3.jpg",
    },
    {
        "title": "Siêu Phẩm Piano Bremen BM400",
        "sub": "Thiết kế di động, Bluetooth Audio/MIDI, đầy đủ phụ kiện",
        "href": "/products/piano-bremen-bm400-new",
        "img": "/assets/images/ms_banner_img4.jpg",
    },
    {
        "title": "Chương Trình Ưu Đãi & Khuyến Mãi",
        "sub": "Cập nhật khuyến mãi mới nhất tại hệ thống Showroom",
        "href": "/blogs/khuyen-mai",
        "img": "/assets/images/ms_banner_img5.jpg",
    },
]

BLOG_CATEGORY_TITLES = {
    "all": "Tất Cả Bài Viết",
    "news": "Tin Tức & Sự Kiện",
    "danh-sach-hang-moi-ve": "Danh Sách Hàng Mới Về",
    "khuyen-mai": "Tin Khuyến Mãi",
    "tuyen-dung": "Tuyển Dụng",
    "tuyen-dung-1": "Tuyển Dụng",
    "y-kien-khach-hang": "Ý Kiến Khách Hàng",
}

# Clean monochrome 1.5px SVG icons
ICON_PIN = '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.65" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M12 21s-6.5-5.8-6.5-11.2a6.5 6.5 0 1 1 13 0C18.5 15.2 12 21 12 21z"/><circle cx="12" cy="9.8" r="2.2"/></svg>'
ICON_PHONE = '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.65" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M22 16.92v3a2 2 0 0 1-2.18 2 19.79 19.79 0 0 1-8.63-3.07 19.5 19.5 0 0 1-6-6 19.79 19.79 0 0 1-3.07-8.67A2 2 0 0 1 4.11 2h3a2 2 0 0 1 2 1.72c.127.96.361 1.903.7 2.81a2 2 0 0 1-.45 2.11L8.09 9.91a16 16 0 0 0 6 6l1.27-1.27a2 2 0 0 1 2.11-.45c.907.339 1.85.573 2.81.7A2 2 0 0 1 22 16.92z"/></svg>'
ICON_ZALO = '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.65" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M21 11.5a8.38 8.38 0 0 1-.9 3.8 8.5 8.5 0 0 1-7.6 4.7 8.38 8.38 0 0 1-3.8-.9L3 21l1.9-5.7a8.38 8.38 0 0 1-.9-3.8 8.5 8.5 0 0 1 4.7-7.6 8.38 8.38 0 0 1 3.8-.9h.5a8.48 8.48 0 0 1 8 8v.5z"/><path d="M9 9.2h6l-6 5.6h6"/></svg>'
ICON_MESSENGER = '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.65" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M12 2.5C6.48 2.5 2 6.6 2 11.65c0 2.86 1.43 5.41 3.67 7.09V22l3.35-1.84c.93.26 1.93.4 2.98.4 5.52 0 10-4.1 10-9.15S17.52 2.5 12 2.5z"/><polyline points="7.5 13.8 11 10 13 12 16.5 9.8 13 13.6 11 11.6 7.5 13.8"/></svg>'
ICON_SEARCH = '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><circle cx="11" cy="11" r="7.5"/><line x1="20.5" y1="20.5" x2="16.4" y2="16.4"/></svg>'
ICON_USER = '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><circle cx="12" cy="8" r="4"/><path d="M4.5 20c0-3.8 3.4-6 7.5-6s7.5 2.2 7.5 6"/></svg>'
ICON_BAG = '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M6 8h12l1 12H5L6 8z"/><path d="M9 8V6a3 3 0 0 1 6 0v2"/></svg>'
ICON_MENU = '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><line x1="3" y1="6" x2="21" y2="6"/><line x1="3" y1="12" x2="21" y2="12"/><line x1="3" y1="18" x2="21" y2="18"/></svg>'
ICON_CLOSE = '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><line x1="18" y1="6" x2="6" y2="18"/><line x1="6" y1="6" x2="18" y2="18"/></svg>'
ICON_CHEVRON_LEFT = '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><polyline points="15 18 9 12 15 6"/></svg>'
ICON_CHEVRON_RIGHT = '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><polyline points="9 18 15 12 9 6"/></svg>'
ICON_CHEVRON_DOWN = '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><polyline points="6 9 12 15 18 9"/></svg>'
ICON_SHIELD = '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M12 22s8-4 8-10V5l-8-3-8 3v7c0 6 8 10 8 10z"/></svg>'
ICON_TRUCK = '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><rect x="1" y="3" width="15" height="13"/><polygon points="16 8 20 8 23 11 23 16 16 16 16 8"/><circle cx="5.5" cy="18.5" r="2.5"/><circle cx="18.5" cy="18.5" r="2.5"/></svg>'
ICON_CREDIT = '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><rect x="1" y="4" width="22" height="16"/><line x1="1" y1="10" x2="23" y2="10"/></svg>'
ICON_HEADSET = '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M3 18v-6a9 9 0 0 1 18 0v6"/><path d="M21 19a2 2 0 0 1-2 2h-1a2 2 0 0 1-2-2v-3a2 2 0 0 1 2-2h3zM3 19a2 2 0 0 0 2 2h1a2 2 0 0 0 2-2v-3a2 2 0 0 0-2-2H3z"/></svg>'


def format_vnd(amount: int) -> str:
    if amount <= 0:
        return "Liên hệ"
    return f"{amount:,}₫"


def _cms_ctx(preview_draft: bool = False):
    try:
        from cms.store_bridge import cms_store
        return cms_store, cms_store.site_settings, cms_store.get_theme(draft=preview_draft)
    except Exception:
        return None, {}, {}


def _clean_tel(phone: str) -> str:
    return re.sub(r"[^0-9+]+", "", str(phone or ""))


def _render_theme_style(theme: dict) -> str:
    if not theme:
        return ""
    brand = html.escape(str(theme.get("brand_color", "#801C25")))
    brand_h = html.escape(str(theme.get("brand_hover", "#65141C")))
    bg = html.escape(str(theme.get("bg_color", "#FFFFFF")))
    surface = html.escape(str(theme.get("surface_color", "#F5F5F5")))
    text = html.escape(str(theme.get("text_color", "#191919")))
    muted = html.escape(str(theme.get("muted_color", "#666666")))
    hdr_bg = html.escape(str(theme.get("header_bg", "#FFFFFF")))
    nav_bg = html.escape(str(theme.get("nav_bg", "#080808")))
    nav_text = html.escape(str(theme.get("nav_text", "#FFFFFF")))
    ftr_bg = html.escape(str(theme.get("footer_bg", "#080808")))
    ftr_text = html.escape(str(theme.get("footer_text", "#B3B3B3")))
    btn_bg = html.escape(str(theme.get("button_bg", brand)))
    btn_text = html.escape(str(theme.get("button_text", "#FFFFFF")))
    f_disp = html.escape(str(theme.get("font_display", "Barlow")))
    f_serif = html.escape(str(theme.get("font_serif", "Cormorant Garamond")))
    f_body = html.escape(str(theme.get("font_body", "Be Vietnam Pro")))
    f_size = int(theme.get("font_size_base", 15) or 15)
    h_wt = int(theme.get("heading_weight", 700) or 700)
    c_max = int(theme.get("container_width", 1440) or 1440)
    c_wide = int(theme.get("container_wide", 1740) or 1740)
    sec_sp = int(theme.get("section_spacing", 72) or 72)
    rad = int(theme.get("border_radius", 0) or 0)
    hero_h = int(theme.get("hero_height", 636) or 636)
    hdr_h = int(theme.get("header_height", 142) or 142)
    d_cols = max(2, min(5, int(theme.get("desktop_product_cols", 4) or 4)))
    m_cols = max(1, min(3, int(theme.get("mobile_product_cols", 2) or 2)))
    img_ratio = html.escape(str(theme.get("product_image_ratio", "1/1")))
    sticky = "sticky" if theme.get("sticky_header", True) else "relative"

    return f"""<style id="pmbThemeVars">
:root {{
  --pmb-bg: {bg};
  --pmb-surface: {surface};
  --pmb-text: {text};
  --pmb-muted: {muted};
  --pmb-burgundy: {brand};
  --pmb-burgundy-hover: {brand_h};
  --pmb-black: {nav_bg};
  --font-display: '{f_disp}', 'Be Vietnam Pro', sans-serif;
  --font-serif: '{f_serif}', Georgia, serif;
  --font-body: '{f_body}', sans-serif;
  --container-max: {c_max}px;
  --container-wide: {c_wide}px;
  --radius-none: {rad}px;
  --radius-sm: {rad}px;
}}
body.pmb-body {{ font-size: {f_size}px; background: {bg}; color: {text}; }}
.pmb-header {{ position: {sticky}; }}
.pmb-header-top {{ background: {hdr_bg}; height: {hdr_h}px; }}
.pmb-nav-bar {{ background: {nav_bg}; }}
.pmb-nav-link {{ color: {nav_text}; }}
.pmb-footer {{ background: {ftr_bg}; color: {ftr_text}; }}
.pmb-btn--primary, .pmb-hero__cta {{ background: {btn_bg}; color: {btn_text}; border-radius: {rad}px; }}
.pmb-card, .pmb-cat-tile, .pmb-btn {{ border-radius: {rad}px; }}
.pmb-card__media {{ aspect-ratio: {img_ratio}; }}
.pmb-hero {{ height: clamp(460px, 59vh, {hero_h}px); }}
.pmb-section {{ padding-block: {sec_sp}px; }}
.pmb-section-title, .pmb-categories-title, .pmb-hero__title {{ font-weight: {h_wt}; }}
@media (min-width: 1025px) {{ .pmb-product-grid:not(.pmb-product-grid--3) {{ grid-template-columns: repeat({d_cols}, minmax(0, 1fr)); }} }}
@media (max-width: 640px) {{ .pmb-product-grid {{ grid-template-columns: repeat({m_cols}, minmax(0, 1fr)); }} }}
</style>"""


def _render_editor_bridge() -> str:
    return """<style id="pmbEditorBridgeCss">
[data-pmb-edit] { position: relative; transition: outline-color 120ms ease; }
[data-pmb-edit]:hover { outline: 2px dashed #801C25 !important; outline-offset: -2px; cursor: pointer; }
[data-pmb-edit].is-editor-selected { outline: 2px solid #801C25 !important; outline-offset: -2px; }
</style>
<script>
(function(){
  document.addEventListener('click', function(e){
    var el = e.target.closest('[data-pmb-edit]');
    if (!el) return;
    e.preventDefault();
    e.stopPropagation();
    document.querySelectorAll('.is-editor-selected').forEach(function(n){ n.classList.remove('is-editor-selected'); });
    el.classList.add('is-editor-selected');
    window.parent.postMessage({
      type: 'pmb-editor-select',
      area: el.getAttribute('data-pmb-edit'),
      sectionKey: el.getAttribute('data-pmb-section-key') || '',
      label: el.getAttribute('data-pmb-edit-label') || ''
    }, '*');
  }, true);
  window.addEventListener('message', function(e){
    if (!e.data || e.data.type !== 'pmb-editor-highlight') return;
    document.querySelectorAll('.is-editor-selected').forEach(function(n){ n.classList.remove('is-editor-selected'); });
    var sel = e.data.sectionKey ? '[data-pmb-section-key="' + e.data.sectionKey + '"]' : '[data-pmb-edit="' + e.data.area + '"]';
    var target = document.querySelector(sel);
    if (target) {
      target.classList.add('is-editor-selected');
      target.scrollIntoView({ behavior: 'smooth', block: 'center' });
    }
  });
})();
</script>"""


def render_header(active_nav: str = "") -> str:
    cstore, settings, _theme = _cms_ctx()
    biz_name = str(settings.get("business_name") or "PIANO MIỀN BẮC")
    tagline = str(settings.get("tagline") or "EST. 2000")
    logo_url = str(settings.get("logo_url") or "/assets/images/logo.png")
    hotline = str(settings.get("hotline") or "0985 982 949")
    hotline_tel = _clean_tel(hotline)
    total_prods = len(cstore.products) if cstore and cstore.products else 1957

    nav_source = (cstore.menus.get("main_header") if cstore and cstore.menus.get("main_header") else None)
    if not nav_source:
        nav_source = [
            {
                "id": it["id"],
                "label": it["label"],
                "href": it["href"],
                "mega_menu": True,
                "columns": [
                    {"title": c["title"], "href": c["href"], "links": [{"label": l, "href": h} for l, h in c["links"]]}
                    for c in it["columns"]
                ],
            }
            for it in NAV_ITEMS
        ]

    nav_li_html = []
    mob_groups_html = []
    for item in nav_source:
        item_id = str(item.get("id") or "")
        item_label = str(item.get("label") or "")
        item_href = str(item.get("href") or "#")
        is_act = " is-active" if (active_nav and active_nav == item_id) else ""
        cols = item.get("columns") or []
        use_mega = item.get("mega_menu", True) and len(cols) > 0

        cols_html = []
        mob_sub_html = []
        for col in cols:
            raw_links = col.get("links") or []
            norm_links = []
            for ln in raw_links:
                if isinstance(ln, dict):
                    norm_links.append((str(ln.get("label") or ""), str(ln.get("href") or "#")))
                elif isinstance(ln, (list, tuple)) and len(ln) >= 2:
                    norm_links.append((str(ln[0]), str(ln[1])))
            links_li = "".join(f'<li><a href="{html.escape(href)}">{html.escape(lbl)}</a></li>' for lbl, href in norm_links)
            col_title = str(col.get("title") or "")
            col_href = str(col.get("href") or item_href)
            cols_html.append(
                f'<div>'
                f'<a class="pmb-megamenu__col-title" href="{html.escape(col_href)}">{html.escape(col_title)}</a>'
                f'<ul class="pmb-megamenu__links">{links_li}</ul>'
                f'</div>'
            )
            mob_links = "".join(f'<a href="{html.escape(href)}">{html.escape(lbl)}</a>' for lbl, href in norm_links)
            mob_sub_html.append(
                f'<a class="pmb-mob-nav-sub__head" href="{html.escape(col_href)}">{html.escape(col_title)}</a>{mob_links}'
            )

        mega_html = ""
        if use_mega:
            mega_html = (
                f'<div class="pmb-megamenu" role="region" aria-label="Danh mục {html.escape(item_label)}">'
                f'<div class="pmb-container">'
                f'<div class="pmb-megamenu__grid">{"".join(cols_html)}</div>'
                f'<div class="pmb-megamenu__footer">'
                f'<a class="pmb-megamenu__all-link" href="{html.escape(item_href)}">Xem tất cả {html.escape(item_label)} &rarr;</a>'
                f'<a class="pmb-megamenu__all-link" href="/collections/all" style="color:var(--pmb-muted);">Toàn bộ {total_prods:,} sản phẩm</a>'
                f'</div></div></div>'
            )

        nav_li_html.append(
            f'<li class="pmb-nav-item{is_act}">'
            f'<a class="pmb-nav-link" href="{html.escape(item_href)}">{html.escape(item_label)}</a>'
            f'{mega_html}</li>'
        )
        mob_toggle = (
            f'<button type="button" class="pmb-mob-nav-toggle" aria-expanded="false" aria-label="Mở danh mục con {html.escape(item_label)}">{ICON_CHEVRON_DOWN}</button>'
            if mob_sub_html else ""
        )
        mob_sub_block = f'<div class="pmb-mob-nav-sub">{"".join(mob_sub_html)}</div>' if mob_sub_html else ""
        mob_groups_html.append(
            f'<div class="pmb-mob-nav-group">'
            f'<div class="pmb-mob-nav-row">'
            f'<a class="pmb-mob-nav-link" href="{html.escape(item_href)}">{html.escape(item_label)}</a>'
            f'{mob_toggle}</div>'
            f'{mob_sub_block}'
            f'</div>'
        )

    show_showrooms = settings.get("header_show_showrooms", True)
    show_hotline = settings.get("header_show_hotline", True)
    show_search = settings.get("header_show_search", True)
    show_account = settings.get("header_show_account", True)
    show_cart = settings.get("header_show_cart", True)

    util_showrooms = (
        f'<a href="/pages/lienhe" class="pmb-util-link" title="Hệ thống Showroom {html.escape(biz_name)}">'
        f'{ICON_PIN}<span class="pmb-util-link__text">Hệ thống Showroom</span></a>'
        if show_showrooms else ""
    )
    util_hotline = (
        f'<a href="tel:{html.escape(hotline_tel)}" class="pmb-util-link" title="Hotline tư vấn {html.escape(hotline)}">'
        f'{ICON_PHONE}<span class="pmb-util-link__text">Hotline</span></a>'
        if show_hotline else ""
    )
    btn_search = f'<button type="button" class="pmb-icon-btn" data-pmb-open-search aria-label="Tìm kiếm sản phẩm và bài viết">{ICON_SEARCH}</button>' if show_search else ""
    btn_account = f'<button type="button" class="pmb-icon-btn" data-pmb-open-account aria-label="Thông tin tài khoản">{ICON_USER}</button>' if show_account else ""
    btn_cart = f'<a href="/cart" class="pmb-icon-btn" data-pmb-open-cart aria-label="Giỏ hàng">{ICON_BAG}<span class="pmb-cart-badge is-empty" data-pmb-cart-count>0</span></a>' if show_cart else ""

    return f"""
<header class="pmb-header" role="banner" data-pmb-edit="header" data-pmb-edit-label="Header &amp; Logo">
  <div class="pmb-header-top">
    <div class="pmb-container pmb-header-top__inner">
      <div class="pmb-header-left">
        <button type="button" class="pmb-mobile-menu-btn" data-pmb-open-mobile-nav aria-label="Mở menu điều hướng">
          {ICON_MENU}
        </button>
      </div>
      <div class="pmb-header-center">
        <a href="/" class="pmb-brand-logo" aria-label="{html.escape(biz_name)} — Trang chủ">
          <img class="pmb-brand-logo__mark" src="{html.escape(logo_url)}" alt="{html.escape(biz_name)}" width="150" height="96" />
          <span class="pmb-brand-logo__est">{html.escape(tagline)}</span>
        </a>
      </div>
      <div class="pmb-header-utils">
        {util_showrooms}
        {util_hotline}
        <div class="pmb-util-icons">
          {btn_search}
          {btn_account}
          {btn_cart}
        </div>
      </div>
    </div>
  </div>
  <nav class="pmb-nav-bar" aria-label="Điều hướng chính" data-pmb-edit="menu" data-pmb-edit-label="Menu điều hướng chính">
    <div class="pmb-container pmb-nav-bar__inner">
      <ul class="pmb-nav-list">
        {"".join(nav_li_html)}
      </ul>
    </div>
  </nav>
</header>

<div id="pmbBackdrop" class="pmb-backdrop" aria-hidden="true"></div>

<div id="pmbSearchPanel" class="pmb-search-panel" role="dialog" aria-modal="true" aria-label="Tìm kiếm" aria-hidden="true">
  <div class="pmb-container pmb-search-panel__inner">
    <form id="pmbSearchForm" action="/search" method="get" class="pmb-search-panel__bar" role="search">
      <input type="hidden" name="type" value="product" />
      <span style="display:inline-flex;color:var(--pmb-muted);">{ICON_SEARCH}</span>
      <input id="pmbSearchInput" class="pmb-search-panel__input" type="search" name="q" placeholder="Tìm đàn piano, thương hiệu, model, bài viết..." autocomplete="off" aria-label="Từ khóa tìm kiếm" />
      <button type="submit" class="pmb-search-panel__submit">Tìm kiếm</button>
      <button type="button" class="pmb-search-panel__close" data-pmb-close aria-label="Đóng tìm kiếm">{ICON_CLOSE}</button>
    </form>
    <div id="pmbSearchResults" class="pmb-search-results">
      <div class="pmb-search-status">Nhập tên model, thương hiệu hoặc loại nhạc cụ (ví dụ: Yamaha U3H, Kawai, Roland FP30X, Guitar)...</div>
    </div>
  </div>
</div>

<aside id="pmbMobileNavDrawer" class="pmb-drawer pmb-drawer--left" role="dialog" aria-modal="true" aria-label="Menu di động" aria-hidden="true">
  <div class="pmb-drawer__header">
    <span class="pmb-drawer__title">Danh mục {html.escape(biz_name)}</span>
    <button type="button" class="pmb-drawer__close" data-pmb-close aria-label="Đóng menu">{ICON_CLOSE}</button>
  </div>
  <div class="pmb-drawer__body">
    {"".join(mob_groups_html)}
    <div class="pmb-mob-drawer-utils">
      <a href="/pages/lienhe">{ICON_PIN}<span>Hệ thống Showroom</span></a>
      <a href="tel:{html.escape(hotline_tel)}">{ICON_PHONE}<span>Hotline: {html.escape(hotline)}</span></a>
      <a href="/pages/so-sanh"><span>So sánh sản phẩm</span></a>
      <a href="/checkout"><span>Đặt hàng &amp; Thanh toán</span></a>
    </div>
  </div>
</aside>

<aside id="pmbCartDrawer" class="pmb-drawer pmb-drawer--right" role="dialog" aria-modal="true" aria-label="Giỏ hàng" aria-hidden="true">
  <div class="pmb-drawer__header">
    <span class="pmb-drawer__title">Giỏ hàng (<span data-pmb-cart-count>0</span>)</span>
    <button type="button" class="pmb-drawer__close" data-pmb-close aria-label="Đóng giỏ hàng">{ICON_CLOSE}</button>
  </div>
  <div id="pmbCartDrawerBody" class="pmb-drawer__body"></div>
  <div id="pmbCartDrawerFooter" class="pmb-drawer__footer"></div>
</aside>

<div id="pmbAccountModal" class="pmb-modal" role="dialog" aria-modal="true" aria-label="Tài khoản và quản trị" aria-hidden="true">
  <div class="pmb-modal__box">
    <button type="button" class="pmb-modal__close" data-pmb-close aria-label="Đóng hộp thoại">{ICON_CLOSE}</button>
    <span class="pmb-section-eyebrow">Hỗ trợ khách hàng &amp; Quản trị</span>
    <h2 style="font-family:var(--font-display);font-size:24px;font-weight:700;margin-bottom:12px;">Đặt hàng nhanh không cần đăng ký</h2>
    <p style="font-size:14.5px;color:var(--pmb-muted);line-height:1.65;margin-bottom:18px;">
      Quý khách có thể thêm sản phẩm vào giỏ và gửi đơn đặt hàng trực tiếp (COD, chuyển khoản thủ công hoặc trải nghiệm tại Showroom) mà không cần tạo tài khoản. Nếu bạn là quản trị viên, vui lòng truy cập hệ thống Admin Dashboard.
    </p>
    <div style="display:flex;flex-wrap:wrap;gap:10px;">
      <a href="/checkout" class="pmb-btn pmb-btn--primary pmb-btn--sm">Đặt hàng ngay</a>
      <a href="/pages/lienhe" class="pmb-btn pmb-btn--outline pmb-btn--sm">Gửi yêu cầu tư vấn</a>
      <a href="/admin" class="pmb-btn pmb-btn--dark pmb-btn--sm">Đăng nhập Quản trị (Admin)</a>
    </div>
  </div>
</div>
"""


def render_footer() -> str:
    cstore, settings, _theme = _cms_ctx()
    biz_name = str(settings.get("business_name") or "PIANO MIỀN BẮC")
    tagline = str(settings.get("description") or "Nhà Nhập Khẩu & Phân Phối Piano Chính Hãng — Khai trương từ tháng 3/2000")
    logo_w = str(settings.get("logo_white_url") or "/assets/images/logo-white.png")
    hotline = str(settings.get("hotline") or "0985 982 949")
    hotline_tel = _clean_tel(hotline)
    whotline = str(settings.get("warranty_hotline") or "0243 2636 222")
    whotline_tel = _clean_tel(whotline)
    email = str(settings.get("email") or "pianomienbac@gmail.com")
    hours = str(settings.get("hours") or "8h00 – 21h00")
    main_addr = str(settings.get("address") or "").strip()
    owner_name = str(settings.get("owner_name") or "").strip()
    owner_role = str(settings.get("owner_role") or "Chủ sở hữu").strip()
    owner_phone = str(settings.get("owner_phone") or "").strip()
    tax_code = str(settings.get("tax_code") or "").strip()
    legal_info = str(settings.get("legal_info") or "").strip()
    copyright_txt = str(settings.get("copyright") or f"© {biz_name}. Toàn bộ dữ liệu sản phẩm & bài viết thuộc quyền sở hữu của {biz_name}.")
    fb_url = str(settings.get("facebook_url") or "").strip()
    if fb_url == "https://www.facebook.com/":
        fb_url = "https://www.facebook.com/Showroom-Piano-H%C3%A0-N%E1%BB%99i-164105350463696/"
    yt_url = str(settings.get("youtube_url") or "").strip()
    if yt_url == "https://www.youtube.com/":
        yt_url = "https://www.youtube.com/channel/UCFveTifqlqyja_Ar6tm4OEg"
    tt_url = str(settings.get("tiktok_url") or "").strip()
    if tt_url == "https://www.tiktok.com/":
        tt_url = "https://www.tiktok.com/@piano.hanoi"
    zalo_url = str(settings.get("zalo_url") or (f"https://zalo.me/{hotline_tel}" if hotline_tel else "https://zalo.me/71120546877843595")).strip()
    msg_url = str(settings.get("messenger_url") or "").strip()
    if msg_url == "https://m.me/":
        msg_url = "https://m.me/164105350463696"
    floating_on = settings.get("floating_contact_enabled", True)

    showrooms = (cstore.showrooms if cstore and cstore.showrooms else [])
    addr_parts = []
    if main_addr and not any(main_addr.lower() in (sr.get("address") or "").lower() for sr in showrooms):
        addr_parts.append(f'<div><strong>Trụ sở chính:</strong> {html.escape(main_addr)}</div>')
    if showrooms:
        addr_parts.extend(
            f'<div><strong>{html.escape(sr["name"])}:</strong> {html.escape(sr["address"])}</div>'
            for sr in showrooms
        )
        first_map = next((sr["map_url"] for sr in showrooms if sr.get("map_url")), "/pages/lienhe")
    else:
        if not addr_parts:
            addr_parts.append('<div><strong>Showroom 1:</strong> LK39 Phố đi bộ Carnaby, 214 Nguyễn Xiển, Thanh Xuân, Hà Nội</div>')
        first_map = "/pages/lienhe"
    if owner_name:
        ophone_html = f' &middot; <a href="tel:{html.escape(_clean_tel(owner_phone))}" style="color:#FFFFFF;">{html.escape(owner_phone)}</a>' if owner_phone else ""
        addr_parts.append(f'<div><strong>{html.escape(owner_role or "Đại diện")}:</strong> {html.escape(owner_name)}{ophone_html}</div>')
    elif owner_phone:
        addr_parts.append(f'<div><strong>SĐT liên hệ trực tiếp:</strong> <a href="tel:{html.escape(_clean_tel(owner_phone))}" style="color:#FFFFFF;">{html.escape(owner_phone)}</a></div>')
    if tax_code:
        addr_parts.append(f'<div><strong>MST / ĐKKD:</strong> {html.escape(tax_code)}</div>')
    if legal_info:
        addr_parts.append(f'<div style="font-size:12px;color:#9A9A9A;margin-top:4px;">{html.escape(legal_info)}</div>')
    addr_html = "".join(addr_parts)

    fq_links = (cstore.menus.get("footer_quick") if cstore and cstore.menus.get("footer_quick") else [
        {"label": "Trang chủ", "href": "/"},
        {"label": "Tất cả sản phẩm", "href": "/collections/all"},
        {"label": "Đàn Piano cơ", "href": "/collections/dan-piano-co"},
        {"label": "Piano điện mới", "href": "/collections/piano-dien-moi-1"},
        {"label": "Piano điện cũ", "href": "/collections/piano-dien-cu"},
        {"label": "Thế giới Guitar", "href": "/collections/dan-guitar"},
        {"label": "Tin tức & Kiến thức", "href": "/blogs/all"},
    ])
    fp_links = (cstore.menus.get("footer_policies") if cstore and cstore.menus.get("footer_policies") else [
        {"label": "Giới thiệu Piano Miền Bắc", "href": "/pages/gioi-thieu"},
        {"label": "Hệ thống Showroom & Liên hệ", "href": "/pages/lienhe"},
        {"label": "Mua hàng và thanh toán", "href": "/pages/mua-hang-va-thanh-toan"},
        {"label": "Bảo hành & Bảo trì sản phẩm", "href": "/pages/bao-hanh-bao-tri-san-pham"},
        {"label": "Chính sách đổi trả", "href": "/pages/chinh-sach-doi-tra"},
        {"label": "Chính sách bảo mật", "href": "/pages/chinh-sach-bao-mat"},
    ])
    fq_html = "".join(f'<li><a href="{html.escape(str(x.get("href", "#")))}">{html.escape(str(x.get("label", "")))}</a></li>' for x in fq_links)
    fp_html = "".join(f'<li><a href="{html.escape(str(x.get("href", "#")))}">{html.escape(str(x.get("label", "")))}</a></li>' for x in fp_links)

    msg_floating_html = (
        f'\n  <a href="{html.escape(msg_url)}" target="_blank" rel="noopener noreferrer" aria-label="Chat Messenger">\n'
        f'    {ICON_MESSENGER}\n'
        f'    <span class="pmb-floating-contact__label">Chat Messenger</span>\n  </a>'
        if msg_url else ""
    )
    floating_html = f"""
<div class="pmb-floating-contact" aria-label="Liên hệ nhanh" data-pmb-edit="settings" data-pmb-edit-label="Nút liên hệ nổi">
  <a href="tel:{html.escape(hotline_tel)}" aria-label="Gọi Hotline {html.escape(hotline)}">
    {ICON_PHONE}
    <span class="pmb-floating-contact__label">Hotline: {html.escape(hotline)}</span>
  </a>
  <a href="{html.escape(zalo_url)}" target="_blank" rel="noopener noreferrer" aria-label="Kết nối qua Zalo">
    {ICON_ZALO}
    <span class="pmb-floating-contact__label">Tư vấn qua Zalo</span>
  </a>{msg_floating_html}
  <a href="{html.escape(first_map)}" target="_blank" rel="noopener noreferrer" aria-label="Chỉ đường Showroom">
    {ICON_PIN}
    <span class="pmb-floating-contact__label">Bản đồ Showroom</span>
  </a>
</div>""" if floating_on else ""

    return f"""
<footer class="pmb-footer" role="contentinfo" data-pmb-edit="footer" data-pmb-edit-label="Footer &amp; Thông tin doanh nghiệp">
  <div class="pmb-footer__top">
    <div class="pmb-container">
      <div class="pmb-footer__grid">
        <div>
          <div class="pmb-footer__brand-head">
            <img class="pmb-footer__brand-mark" src="{html.escape(logo_w)}" alt="{html.escape(biz_name)}" width="128" height="82" loading="lazy" />
          </div>
          <p class="pmb-footer__tagline">{html.escape(tagline)}</p>
          <div class="pmb-footer__addresses">{addr_html}</div>
        </div>
        <div>
          <h3 class="pmb-footer__heading">Liên kết nhanh</h3>
          <ul class="pmb-footer__links">{fq_html}</ul>
        </div>
        <div>
          <h3 class="pmb-footer__heading">Chính sách &amp; Hỗ trợ</h3>
          <ul class="pmb-footer__links">{fp_html}</ul>
        </div>
        <div>
          <h3 class="pmb-footer__heading">Tổng đài tư vấn</h3>
          <div class="pmb-footer__hotline-block">
            <div>
              <div style="font-size:12px;color:#9A9A9A;text-transform:uppercase;letter-spacing:0.06em;">Gọi mua hàng ({html.escape(hours)})</div>
              <a class="pmb-footer__phone" href="tel:{html.escape(hotline_tel)}">{html.escape(hotline)}</a>
            </div>
            <div>
              <div style="font-size:12px;color:#9A9A9A;text-transform:uppercase;letter-spacing:0.06em;">Khiếu nại, bảo hành</div>
              <a class="pmb-footer__phone" href="tel:{html.escape(whotline_tel)}">{html.escape(whotline)}</a>
            </div>
            <div>
              <div style="font-size:12px;color:#9A9A9A;text-transform:uppercase;letter-spacing:0.06em;">Email</div>
              <a href="mailto:{html.escape(email)}" style="color:#FFFFFF;">{html.escape(email)}</a>
            </div>
          </div>
          <div class="pmb-footer__socials">
            {f'<a href="{html.escape(fb_url)}" target="_blank" rel="noopener noreferrer">Facebook</a>' if fb_url else ""}
            {f'<a href="{html.escape(msg_url)}" target="_blank" rel="noopener noreferrer">Messenger</a>' if msg_url else ""}
            {f'<a href="{html.escape(yt_url)}" target="_blank" rel="noopener noreferrer">YouTube</a>' if yt_url else ""}
            {f'<a href="{html.escape(tt_url)}" target="_blank" rel="noopener noreferrer">TikTok</a>' if tt_url else ""}
            {f'<a href="{html.escape(zalo_url)}" target="_blank" rel="noopener noreferrer">Zalo OA</a>' if zalo_url else ""}
          </div>
          <div class="pmb-footer__badges">
            <a href="http://online.gov.vn/Home/WebDetails/68891" target="_blank" rel="noopener noreferrer" title="Đã thông báo Bộ Công Thương">
              <img src="/assets/images/file_logosalenoti__1__3815d079123d431bbad89bc711114853_compact.png" alt="Đã thông báo Bộ Công Thương" loading="lazy" />
            </a>
            <img src="/assets/images/logo_payment.jpg" alt="Phương thức thanh toán" loading="lazy" />
          </div>
        </div>
      </div>
    </div>
  </div>
  <div class="pmb-footer__bottom">
    <div class="pmb-container pmb-footer__bottom-inner">
      <span>{html.escape(copyright_txt)}</span>
      <span><a href="/cart">Giỏ hàng</a> &middot; <a href="/pages/so-sanh">So sánh</a> &middot; <a href="/sitemap.xml">Sitemap</a> &middot; <a href="/admin">Quản trị</a></span>
    </div>
  </div>
</footer>

<div id="compareProduct" class="pmb-compare-bar" role="region" aria-label="Danh sách so sánh sản phẩm">
  <div class="pmb-container pmb-compare-bar__inner">
    <div style="font-family:var(--font-display);font-size:13px;font-weight:600;text-transform:uppercase;letter-spacing:0.08em;white-space:nowrap;">So sánh</div>
    <div class="listCpPd pmb-compare-bar__items"></div>
    <div class="pmb-compare-bar__actions">
      <a href="/pages/so-sanh" class="pmb-btn pmb-btn--primary pmb-btn--sm">So sánh ngay</a>
      <button type="button" class="pmb-btn pmb-btn--ghost pmb-btn--sm js-compare-clear">Xóa hết</button>
    </div>
  </div>
</div>

{floating_html}

<div id="pmbToast" class="pmb-toast" role="status" aria-live="polite"></div>
"""


def render_page_shell(
    title: str,
    main_html: str,
    description: str = "",
    canonical: str = "",
    active_nav: str = "",
    body_attrs: str = "",
    extra_head: str = "",
    preload_hero: bool = False,
    og_image: str = "",
    noindex: bool = False,
    preview_draft: bool = False,
    editor_mode: bool = False,
) -> str:
    _cstore, settings, theme = _cms_ctx(preview_draft=preview_draft)
    biz_name = str(settings.get("business_name") or "Piano Miền Bắc")
    fav_url = str(settings.get("favicon_url") or "/assets/images/favicon.png")
    desc = description or str(settings.get("seo_home_description") or "Piano Miền Bắc — Nhà nhập khẩu và phân phối đàn piano cơ, piano điện, guitar và nhạc cụ chính hãng.")
    full_title = title if biz_name.lower() in title.lower() else f"{title} — {biz_name}"
    canon_tag = f'<link rel="canonical" href="{html.escape(canonical)}" />' if canonical else ""
    robots_tag = '<meta name="robots" content="noindex,nofollow" />' if noindex else ""
    og_img_val = og_image or str(settings.get("seo_home_og_image") or "/assets/images/hero-piano-co.jpg")
    preload_tag = '<link rel="preload" as="image" href="/assets/images/hero-piano-co.jpg" fetchpriority="high" />' if preload_hero else ""
    theme_css = _render_theme_style(theme)
    editor_js = _render_editor_bridge() if editor_mode else ""

    return f"""<!doctype html>
<html lang="vi">
<head>
  <meta charset="utf-8" />
  <meta name="viewport" content="width=device-width, initial-scale=1" />
  <title>{html.escape(full_title)}</title>
  <meta name="description" content="{html.escape(desc[:280])}" />
  {robots_tag}
  <meta name="theme-color" content="#080808" />
  <meta property="og:locale" content="vi_VN" />
  <meta property="og:site_name" content="{html.escape(biz_name)}" />
  <meta property="og:title" content="{html.escape(full_title)}" />
  <meta property="og:description" content="{html.escape(desc[:280])}" />
  <meta property="og:image" content="{html.escape(og_img_val)}" />
  {canon_tag}
  <link rel="shortcut icon" href="{html.escape(fav_url)}" type="image/png" />
  {preload_tag}
  <link rel="stylesheet" href="/assets/css/fonts-local.css" />
  <link rel="stylesheet" href="/assets/css/design-tokens.css" />
  <link rel="stylesheet" href="/assets/css/layout.css" />
  <link rel="stylesheet" href="/assets/css/components.css" />
  <link rel="stylesheet" href="/assets/css/storefront.css" />
  <link rel="stylesheet" href="/assets/css/responsive.css" />
  {theme_css}
  {extra_head}
</head>
<body class="pmb-body" {body_attrs}>
  <a class="pmb-skip-link" href="#main-content">Bỏ qua đến nội dung chính</a>
  {render_header(active_nav=active_nav)}
  <main id="main-content" role="main">
    {main_html}
  </main>
  {render_footer()}
  <script src="/assets/js/storefront.js" defer></script>
  {editor_js}
</body>
</html>"""


def render_breadcrumb(items: list[tuple[str, Optional[str]]]) -> str:
    parts = ['<li><a href="/">Trang chủ</a></li>']
    for label, href in items:
        parts.append('<li class="pmb-breadcrumb__sep" aria-hidden="true">/</li>')
        if href:
            parts.append(f'<li><a href="{html.escape(href)}">{html.escape(label)}</a></li>')
        else:
            parts.append(f'<li class="pmb-breadcrumb__current" aria-current="page">{html.escape(label)}</li>')
    return f'<nav class="pmb-breadcrumb" aria-label="Đường dẫn"><div class="pmb-container"><ol class="pmb-breadcrumb__list">{"".join(parts)}</ol></div></nav>'


def render_product_card(p: dict) -> str:
    handle = html.escape(p.get("handle") or "")
    title = html.escape(p.get("title") or "")
    vendor = html.escape(p.get("vendor") or "Piano Miền Bắc")
    pid = html.escape(str(p.get("id") or ""))
    img = html.escape(p.get("_featured_image") or "/assets/images/no-image.png")
    price_vnd = p.get("_price_vnd", 0)
    compare_vnd = p.get("_compare_vnd", 0)
    price_str = format_vnd(price_vnd)
    available = bool(p.get("available", True))
    v0 = (p.get("variants") or [{}])[0]
    vid = v0.get("id") or p.get("id") or ""

    badges = []
    if compare_vnd > price_vnd > 0:
        pct = int(round((compare_vnd - price_vnd) * 100.0 / compare_vnd))
        if pct > 0:
            badges.append(f'<span class="pmb-badge pmb-badge--sale">-{pct}%</span>')
    if not available:
        badges.append('<span class="pmb-badge pmb-badge--status">Hết hàng</span>')
    badges_html = f'<div class="pmb-card__badges">{"".join(badges)}</div>' if badges else ""

    compare_html = (
        f'<span class="pmb-card__compare-price">{format_vnd(compare_vnd)}</span>'
        if compare_vnd > price_vnd > 0
        else ""
    )
    price_cls = "pmb-card__price" if price_vnd > 0 else "pmb-card__price pmb-card__price--contact"

    if available and price_vnd > 0 and vid:
        main_action = (
            f'<button type="button" class="pmb-card__action-main js-add-to-cart" data-variant-id="{html.escape(str(vid))}">'
            f'Thêm vào giỏ</button>'
        )
    else:
        main_action = f'<a href="/products/{handle}" class="pmb-card__action-main pmb-card__action-main--outline">Xem chi tiết</a>'

    return f"""
<article class="pmb-card" data-product-id="{pid}" data-handle="{handle}">
  <a class="pmb-card__media" href="/products/{handle}">
    <img src="{img}" alt="{title}" width="320" height="320" loading="lazy" />
    {badges_html}
  </a>
  <div class="pmb-card__body">
    <div class="pmb-card__vendor">{vendor}</div>
    <h3 class="pmb-card__title"><a href="/products/{handle}">{title}</a></h3>
    <div class="pmb-card__price-row">
      <span class="{price_cls}">{price_str}</span>
      {compare_html}
    </div>
    <div class="pmb-card__actions">
      {main_action}
      <button type="button" class="pmb-card__compare-btn btn-compare" data-id="{pid}" data-url="/products/{handle}" data-image="{img}" data-title="{title}" data-compare-label="1">So sánh</button>
    </div>
  </div>
</article>"""


def render_pagination(base_path: str, page: int, total_pages: int, extra_params: Optional[dict] = None) -> str:
    if total_pages <= 1:
        return ""
    params = {k: v for k, v in (extra_params or {}).items() if v}

    def page_url(pnum: int) -> str:
        q = dict(params)
        q["page"] = str(pnum)
        return f"{base_path}?{urllib.parse.urlencode(q)}"

    nodes = []
    if page > 1:
        nodes.append(f'<a class="pmb-page-node" href="{html.escape(page_url(page - 1))}" aria-label="Trang trước">&larr;</a>')

    window = sorted(set([1, total_pages] + list(range(max(1, page - 2), min(total_pages, page + 2) + 1))))
    prev_p = 0
    for pnum in window:
        if prev_p and pnum - prev_p > 1:
            nodes.append('<span class="pmb-page-node is-ellipsis">&hellip;</span>')
        if pnum == page:
            nodes.append(f'<span class="pmb-page-node is-current" aria-current="page">{pnum}</span>')
        else:
            nodes.append(f'<a class="pmb-page-node" href="{html.escape(page_url(pnum))}">{pnum}</a>')
        prev_p = pnum

    if page < total_pages:
        nodes.append(f'<a class="pmb-page-node" href="{html.escape(page_url(page + 1))}" aria-label="Trang sau">&rarr;</a>')

    return f'<nav class="pmb-pagination" aria-label="Phân trang">{"".join(nodes)}</nav>'


# ---------------------------------------------------------------------------
# PAGE 1: HOMEPAGE (100% Dynamic from SQLite Sections, Banners, Videos, Showrooms)
# ---------------------------------------------------------------------------
def render_homepage(store, get_collection_fn, preview_draft: bool = False, editor_mode: bool = False) -> str:
    settings = getattr(store, "site_settings", {}) or {}
    hotline = str(settings.get("hotline") or "0985 982 949")
    hotline_tel = _clean_tel(hotline)
    yt_url = str(settings.get("youtube_url") or "https://www.youtube.com/")

    def pick_products(handle: str, limit: int = 8) -> list[dict]:
        items = get_collection_fn(handle)
        featured = [p for p in items if p.get("is_featured")]
        priced = [p for p in items if p["_price_vnd"] > 0 and not p.get("is_featured")]
        unpriced = [p for p in items if p["_price_vnd"] <= 0 and not p.get("is_featured")]
        return (featured + priced + unpriced)[:limit]

    def render_section_hero(skey: str, cfg: dict) -> str:
        db_banners = store.get_active_hero_banners() if hasattr(store, "get_active_hero_banners") else []
        slides_data = []
        for b in db_banners:
            slides_data.append({
                "img": b.get("desktop_image") or "/assets/images/hero-piano-co.jpg",
                "mob_img": b.get("mobile_image") or b.get("desktop_image") or "/assets/images/hero-piano-co.jpg",
                "video": b.get("video_url") or "",
                "alt": b.get("title") or "Piano Miền Bắc",
                "title": b.get("title") or "",
                "sub": b.get("subtitle") or "",
                "cta": b.get("cta_text") or "Khám phá ngay",
                "href": b.get("cta_href") or "/collections/all",
                "text_color": b.get("text_color") or "#FFFFFF",
                "btn_color": b.get("button_color") or "#801C25",
                "align": b.get("content_align") or "left",
            })
        if not slides_data:
            slides_data = [{
                "img": "/assets/images/hero-piano-co.jpg", "mob_img": "/assets/images/hero-piano-co.jpg", "video": "",
                "alt": "Bộ sưu tập piano cơ", "title": "Bộ sưu tập piano cơ", "sub": "Vẻ đẹp của âm thanh nguyên bản.",
                "cta": "Khám phá bộ sưu tập", "href": "/collections/dan-piano-co",
                "text_color": "#FFFFFF", "btn_color": "#801C25", "align": "left",
            }]
        slides_html, dots_html = [], []
        for idx, sl in enumerate(slides_data):
            act = " is-active" if idx == 0 else ""
            hidden = "false" if idx == 0 else "true"
            tag_h = "h1" if idx == 0 else "h2"
            fetch_attr = 'fetchpriority="high"' if idx == 0 else 'loading="lazy"'
            align_style = "margin:0 auto;text-align:center;padding-left:0;" if sl["align"] == "center" else ("margin-left:auto;text-align:right;padding-left:0;padding-right:clamp(32px,5vw,100px);" if sl["align"] == "right" else "")
            if sl["video"]:
                media_el = f'<video class="pmb-hero__img" src="{html.escape(sl["video"])}" poster="{html.escape(sl["img"])}" autoplay muted loop playsinline></video>'
            else:
                media_el = f'<picture><source media="(max-width:640px)" srcset="{html.escape(sl["mob_img"])}" /><img class="pmb-hero__img" src="{html.escape(sl["img"])}" alt="{html.escape(sl["alt"])}" {fetch_attr} /></picture>'
            cta_el = f'<a class="pmb-hero__cta" href="{html.escape(sl["href"])}" style="background:{html.escape(sl["btn_color"])};">{html.escape(sl["cta"])}</a>' if sl["cta"] else ""
            slides_html.append(
                f'<div class="pmb-hero__slide{act}" aria-hidden="{hidden}">'
                f'{media_el}<div class="pmb-hero__scrim"></div>'
                f'<div class="pmb-hero__content-wrap"><div class="pmb-container">'
                f'<div class="pmb-hero__content" style="color:{html.escape(sl["text_color"])};{align_style}">'
                f'<{tag_h} class="pmb-hero__title" style="color:{html.escape(sl["text_color"])};">{html.escape(sl["title"])}</{tag_h}>'
                f'<p class="pmb-hero__subtitle" style="color:{html.escape(sl["text_color"])};">{html.escape(sl["sub"])}</p>'
                f'{cta_el}</div></div></div></div>'
            )
            dots_html.append(
                f'<button type="button" class="pmb-hero__dot{act}" role="tab" aria-selected="{"true" if idx == 0 else "false"}" aria-label="Slide {idx + 1}: {html.escape(sl["title"])}"></button>'
            )
        h_override = f' style="height:clamp(460px,59vh,{int(cfg["height"])}px);"' if cfg.get("height") else ""
        return f"""
<section id="main-slider" class="pmb-hero" aria-label="Bộ sưu tập nổi bật" data-pmb-edit="section" data-pmb-section-key="{html.escape(skey)}" data-pmb-edit-label="Hero Banner &amp; Slider"{h_override}>
  <div id="sync1" class="pmb-hero__track">{"".join(slides_html)}</div>
  <button type="button" class="pmb-hero__arrow pmb-hero__arrow--prev" aria-label="Slide trước">{ICON_CHEVRON_LEFT}</button>
  <button type="button" class="pmb-hero__arrow pmb-hero__arrow--next" aria-label="Slide tiếp theo">{ICON_CHEVRON_RIGHT}</button>
  <div id="sync2" class="pmb-hero__dots" role="tablist" aria-label="Chọn slide">{"".join(dots_html)}</div>
</section>"""

    def render_section_categories(skey: str, cfg: dict) -> str:
        heading = cfg.get("heading") or "Khám phá thế giới nhạc cụ"
        tiles = cfg.get("tiles") or [
            {"title": "Piano cơ", "href": "/collections/dan-piano-co", "image": "/assets/images/cat-piano-co.jpg", "collection_handle": "dan-piano-co"},
            {"title": "Piano điện mới", "href": "/collections/piano-dien-moi-1", "image": "/assets/images/cat-piano-dien-moi.jpg", "collection_handle": "piano-dien-moi-1"},
            {"title": "Piano điện cũ", "href": "/collections/piano-dien-cu", "image": "/assets/images/cat-piano-dien-cu.jpg", "collection_handle": "piano-dien-cu"},
            {"title": "Guitar", "href": "/collections/dan-guitar", "image": "/assets/images/cat-guitar.jpg", "collection_handle": "dan-guitar"},
            {"title": "Nhạc cụ và phụ kiện", "href": "/collections/phu-kien", "image": "/assets/images/cat-phu-kien.jpg", "collection_handle": "phu-kien"},
        ]
        tiles_html = []
        for t in tiles:
            ch = t.get("collection_handle") or ""
            if ch == "phu-kien":
                cnt = len(get_collection_fn("phu-kien")) + len(get_collection_fn("nhac-cu-khac"))
            elif ch:
                cnt = len(get_collection_fn(ch))
            else:
                cnt = 0
            cnt_txt = f"{cnt} sản phẩm" if cnt > 0 else "Khám phá"
            tiles_html.append(
                f'<a class="pmb-cat-tile" href="{html.escape(t.get("href", "/collections/all"))}">'
                f'<div class="pmb-cat-tile__img-wrap"><img src="{html.escape(t.get("image") or "/assets/images/no-image.png")}" alt="{html.escape(t.get("title", ""))}" width="300" height="300" loading="lazy" /></div>'
                f'<span class="pmb-cat-tile__label">{html.escape(t.get("title", ""))}</span>'
                f'<span class="pmb-cat-tile__count">{html.escape(cnt_txt)}</span></a>'
            )
        return f"""
<section class="pmb-categories-section" aria-labelledby="cat-heading-{html.escape(skey)}" data-pmb-edit="section" data-pmb-section-key="{html.escape(skey)}" data-pmb-edit-label="{html.escape(heading)}">
  <div class="pmb-container">
    <h2 id="cat-heading-{html.escape(skey)}" class="pmb-categories-title">{html.escape(heading)}</h2>
    <div class="pmb-cat-grid">{"".join(tiles_html)}</div>
  </div>
</section>"""

    def render_section_product_row(skey: str, cfg: dict) -> str:
        ch = cfg.get("collection_handle") or "dan-piano-co"
        lim = max(1, min(16, int(cfg.get("limit") or 8)))
        items = pick_products(ch, lim)
        total_in_col = len(get_collection_fn(ch))
        surf_cls = " pmb-section--surface" if cfg.get("surface") == "surface" else ""
        eyebrow = cfg.get("eyebrow") or "Bộ sưu tập"
        heading = cfg.get("heading") or ch.replace("-", " ").title()
        cta_text = cfg.get("cta_text") or f"Xem tất cả ({total_in_col})"
        cta_href = cfg.get("cta_href") or f"/collections/{ch}"
        return f"""
<section class="pmb-section{surf_cls}" data-pmb-edit="section" data-pmb-section-key="{html.escape(skey)}" data-pmb-edit-label="{html.escape(heading)}">
  <div class="pmb-container">
    <div class="pmb-section-head">
      <div>
        <span class="pmb-section-eyebrow">{html.escape(eyebrow)}</span>
        <h2 class="pmb-section-title">{html.escape(heading)}</h2>
      </div>
      <a class="pmb-section-more" href="{html.escape(cta_href)}">{html.escape(cta_text)} ({total_in_col}) &rarr;</a>
    </div>
    <div class="pmb-product-grid">{"".join(render_product_card(p) for p in items)}</div>
  </div>
</section>"""

    def render_section_promo_grid(skey: str, cfg: dict) -> str:
        surf_cls = " pmb-section--surface" if cfg.get("surface") == "surface" else ""
        items = cfg.get("items") or [{"title": c["title"], "sub": c["sub"], "href": c["href"], "image": c["img"]} for c in PROMO_CAMPAIGNS]
        cards = "".join(
            f'<a class="pmb-promo-card" href="{html.escape(it.get("href", "#"))}">'
            f'<div class="pmb-promo-card__media"><img src="{html.escape(it.get("image") or it.get("img") or "/assets/images/no-image.png")}" alt="{html.escape(it.get("title", ""))}" loading="lazy" /></div>'
            f'<div class="pmb-promo-card__body"><div><div class="pmb-promo-card__title">{html.escape(it.get("title", ""))}</div>'
            f'<div class="pmb-promo-card__sub">{html.escape(it.get("sub", ""))}</div></div>'
            f'<span class="pmb-promo-card__arrow">&rarr;</span></div></a>'
            for it in items
            if not it.get("hidden")
        )
        return f"""
<section class="pmb-section pmb-section--tight{surf_cls}" data-pmb-edit="section" data-pmb-section-key="{html.escape(skey)}" data-pmb-edit-label="{html.escape(cfg.get('heading', 'Khuyến mãi'))}">
  <div class="pmb-container">
    <div class="pmb-section-head">
      <div>
        <span class="pmb-section-eyebrow">{html.escape(cfg.get("eyebrow") or "Chương trình nổi bật")}</span>
        <h2 class="pmb-section-title">{html.escape(cfg.get("heading") or "Ưu Đãi & Bộ Sưu Tập Đề Xuất")}</h2>
      </div>
      <a class="pmb-section-more" href="{html.escape(cfg.get("cta_href") or "/blogs/khuyen-mai")}">{html.escape(cfg.get("cta_text") or "Xem khuyến mãi")} &rarr;</a>
    </div>
    <div class="pmb-promo-grid">{cards}</div>
  </div>
</section>"""

    def render_section_video(skey: str, cfg: dict) -> str:
        db_vids = getattr(store, "videos", []) or []
        validated = []
        for v in db_vids:
            rel_p = store.products_by_id.get(int(v["related_product_id"])) if v.get("related_product_id") else None
            vid_str = ""
            url_str = ""
            price_str = ""
            if rel_p:
                v0 = (rel_p.get("variants") or [{}])[0]
                vid_str = str(v0.get("id") or "") if (rel_p["_price_vnd"] > 0 and rel_p.get("available", True)) else ""
                url_str = f"/products/{rel_p['handle']}"
                price_str = format_vnd(rel_p["_price_vnd"])
            yt_id = v.get("youtube_id") or ""
            src_type = v.get("source_type") or ("youtube" if yt_id else "local")
            vurl = v.get("video_url") or ""
            thumb = v.get("thumbnail_url") or (f"https://img.youtube.com/vi/{yt_id}/mqdefault.jpg" if yt_id else "/assets/images/hero-piano-co.jpg")
            validated.append({
                "source_type": src_type, "yt_id": yt_id, "video_url": vurl, "thumb": thumb,
                "title": v.get("title") or (rel_p["title"] if rel_p else "Video Showroom"),
                "desc": v.get("description") or "", "price_str": price_str, "url": url_str, "variant_id": vid_str,
            })
        if not validated:
            return ""
        v_first = validated[0]
        if v_first["source_type"] == "youtube" and v_first["yt_id"]:
            stage_media = f'<iframe id="pmbVideoIframe" src="https://www.youtube.com/embed/{html.escape(v_first["yt_id"])}?autoplay=0&amp;rel=0" title="{html.escape(v_first["title"])}" allow="accelerometer; clipboard-write; encrypted-media; gyroscope; picture-in-picture" allowfullscreen loading="lazy"></iframe><video id="pmbVideoLocal" controls style="display:none;width:100%;height:100%;background:#000;"></video>'
        else:
            stage_media = f'<iframe id="pmbVideoIframe" style="display:none;" title="{html.escape(v_first["title"])}" allowfullscreen></iframe><video id="pmbVideoLocal" src="{html.escape(v_first["video_url"])}" poster="{html.escape(v_first["thumb"])}" controls style="width:100%;height:100%;background:#000;"></video>'
        first_actions = ""
        if v_first["url"]:
            first_actions += f'<a href="{v_first["url"]}" class="pmb-btn pmb-btn--outline pmb-btn--sm" style="color:#FFFFFF;border-color:#666666;">Xem sản phẩm</a>'
        if v_first["variant_id"]:
            first_actions += f'<button type="button" class="pmb-btn pmb-btn--primary pmb-btn--sm js-add-to-cart" data-variant-id="{v_first["variant_id"]}">Thêm vào giỏ</button>'
        playlist_rows = []
        for i, v in enumerate(validated):
            vp = f'<span style="color:#E58C94;font-weight:600;">{html.escape(v["price_str"])}</span>' if v["price_str"] else "<span>Showroom</span>"
            playlist_rows.append(
                f'<button type="button" class="pmb-video-item{" is-active" if i == 0 else ""}" '
                f'data-source-type="{html.escape(v["source_type"])}" data-yt-id="{html.escape(v["yt_id"])}" '
                f'data-video-url="{html.escape(v["video_url"])}" data-title="{html.escape(v["title"])}" '
                f'data-price-str="{html.escape(v["price_str"])}" data-url="{html.escape(v["url"])}" '
                f'data-variant-id="{html.escape(v["variant_id"])}">'
                f'<span class="pmb-video-item__thumb"><img src="{html.escape(v["thumb"])}" alt="{html.escape(v["title"])}" loading="lazy" /></span>'
                f'<span class="pmb-video-item__info"><span class="pmb-video-item__title">{html.escape(v["title"])}</span>'
                f'<span class="pmb-video-item__sub">{vp}<span>{html.escape(v["desc"])}</span></span></span></button>'
            )
        return f"""
<section class="pmb-video-section" aria-labelledby="video-heading" data-pmb-edit="section" data-pmb-section-key="{html.escape(skey)}" data-pmb-edit-label="Video Shopping">
  <div class="pmb-container">
    <div class="pmb-section-head">
      <div>
        <span class="pmb-section-eyebrow" style="color:#E58C94;">{html.escape(cfg.get("eyebrow") or "Trải nghiệm thực tế")}</span>
        <h2 id="video-heading" class="pmb-section-title">{html.escape(cfg.get("heading") or "Video Shopping & Showroom")}</h2>
      </div>
      <a class="pmb-section-more" href="{html.escape(yt_url)}" target="_blank" rel="noopener noreferrer">Kênh YouTube &rarr;</a>
    </div>
    <div class="pmb-video-layout">
      <div>
        <div class="pmb-video-stage__frame">{stage_media}</div>
        <div class="pmb-video-stage__meta">
          <div><div id="pmbVideoTitle" class="pmb-video-stage__title">{html.escape(v_first["title"])}</div><div id="pmbVideoPrice" class="pmb-video-stage__price">{html.escape(v_first["price_str"])}</div></div>
          <div id="pmbVideoActions" class="pmb-video-stage__actions">{first_actions}</div>
        </div>
      </div>
      <div class="pmb-video-playlist" role="list" aria-label="Danh sách video">{"".join(playlist_rows)}</div>
    </div>
  </div>
</section>"""

    def render_section_pillars(skey: str, cfg: dict) -> str:
        icon_map = {"shield": ICON_SHIELD, "truck": ICON_TRUCK, "credit": ICON_CREDIT, "headset": ICON_HEADSET}
        items = cfg.get("items") or [
            {"icon": "shield", "title": "Bảo hành dài hạn tại gia", "desc": "Chính sách bảo hành chính hãng lên đến 5 năm đối với piano cơ."},
            {"icon": "truck", "title": "Vận chuyển & lắp đặt", "desc": "Giao đàn tận nơi nội thành Hà Nội và vận chuyển toàn quốc."},
            {"icon": "credit", "title": "Hỗ trợ trả góp linh hoạt", "desc": "Thanh toán đa dạng và hỗ trợ trả góp minh bạch tại showroom."},
            {"icon": "headset", "title": "Tư vấn chọn đàn chuyên sâu", "desc": "Đội ngũ kỹ thuật viên tư vấn model phù hợp trình độ và không gian."},
        ]
        cards = "".join(
            f'<div class="pmb-pillar"><div class="pmb-pillar__icon">{icon_map.get(it.get("icon", "shield"), ICON_SHIELD)}</div>'
            f'<h3 class="pmb-pillar__title">{html.escape(it.get("title", ""))}</h3>'
            f'<p class="pmb-pillar__desc">{html.escape(it.get("desc", ""))}</p></div>'
            for it in items
        )
        return f'<section class="pmb-section pmb-section--tight" data-pmb-edit="section" data-pmb-section-key="{html.escape(skey)}" data-pmb-edit-label="Cam kết dịch vụ"><div class="pmb-container"><div class="pmb-pillars-grid">{cards}</div></div></section>'

    def render_section_blogs(skey: str, cfg: dict) -> str:
        lim = max(1, min(8, int(cfg.get("limit") or 3)))
        surf_cls = " pmb-section--surface" if cfg.get("surface") == "surface" else ""
        cards = "".join(render_blog_card(b) for b in store.blogs[:lim])
        return f"""
<section class="pmb-section{surf_cls}" data-pmb-edit="section" data-pmb-section-key="{html.escape(skey)}" data-pmb-edit-label="Tin tức &amp; Kiến thức">
  <div class="pmb-container">
    <div class="pmb-section-head">
      <div><span class="pmb-section-eyebrow">{html.escape(cfg.get("eyebrow") or "Tạp chí & Hàng mới về")}</span><h2 class="pmb-section-title">{html.escape(cfg.get("heading") or "Tin Tức & Kiến Thức Nhạc Cụ")}</h2></div>
      <a class="pmb-section-more" href="/blogs/all">Xem tất cả ({len(store.blogs)} bài viết) &rarr;</a>
    </div>
    <div class="pmb-blog-grid">{cards}</div>
  </div>
</section>"""

    def render_section_showrooms(skey: str, cfg: dict) -> str:
        srs = getattr(store, "showrooms", []) or []
        cards = "".join(
            f'<div class="pmb-showroom-card"><div><span class="pmb-showroom-card__label">{html.escape(sr["name"])}</span>'
            f'<div class="pmb-showroom-card__addr">{html.escape(sr["address"])}</div></div>'
            f'<div class="pmb-showroom-card__meta">Mở cửa: {html.escape(sr.get("hours") or "8h00 – 21h00")} &middot; '
            f'<a href="tel:{html.escape(_clean_tel(sr.get("hotline") or hotline))}" style="color:var(--pmb-burgundy);font-weight:600;">{html.escape(sr.get("hotline") or hotline)}</a></div></div>'
            for sr in srs
        )
        return f"""
<section class="pmb-section pmb-section--tight" data-pmb-edit="section" data-pmb-section-key="{html.escape(skey)}" data-pmb-edit-label="Hệ thống Showroom">
  <div class="pmb-container">
    <div class="pmb-section-head">
      <div><span class="pmb-section-eyebrow">{html.escape(cfg.get("eyebrow") or "Trải nghiệm trực tiếp")}</span><h2 class="pmb-section-title">{html.escape(cfg.get("heading") or "Hệ Thống Showroom Piano Miền Bắc")}</h2></div>
      <a class="pmb-section-more" href="{html.escape(cfg.get("cta_href") or "/pages/lienhe")}">{html.escape(cfg.get("cta_text") or "Chi tiết liên hệ")} &rarr;</a>
    </div>
    <div class="pmb-showrooms-grid">{cards}</div>
  </div>
</section>"""

    def render_section_partners(skey: str, cfg: dict) -> str:
        surf_cls = " pmb-section--surface" if cfg.get("surface") == "surface" else ""
        brands_with_logo = [b for b in (getattr(store, "brands", []) or []) if b.get("logo_url")]
        if brands_with_logo:
            items_html = "".join(
                f'<a class="pmb-partner-item" href="/collections/vendors?q={urllib.parse.quote(b["name"])}" title="{html.escape(b["name"])}"><img src="{html.escape(b["logo_url"])}" alt="{html.escape(b["name"])}" loading="lazy" /></a>'
                for b in brands_with_logo[:12]
            )
        else:
            items_html = "".join(f'<div class="pmb-partner-item"><img src="/assets/images/hp_img_{i}.jpg" alt="Thương hiệu nhạc cụ đối tác {i}" loading="lazy" /></div>' for i in range(1, 11))
        return f"""
<section class="pmb-section pmb-section--tight{surf_cls}" data-pmb-edit="section" data-pmb-section-key="{html.escape(skey)}" data-pmb-edit-label="Đối tác thương hiệu">
  <div class="pmb-container">
    <div class="pmb-section-head pmb-section-head--center" style="margin-bottom:24px;">
      <span class="pmb-section-eyebrow">{html.escape(cfg.get("eyebrow") or "Thương hiệu phân phối")}</span>
      <h2 class="pmb-section-title" style="font-size:24px;">{html.escape(cfg.get("heading") or "Đối Tác Nhạc Cụ Quốc Tế")}</h2>
    </div>
    <div class="pmb-partners-strip">{items_html}</div>
  </div>
</section>"""

    def render_section_rich_banner(skey: str, cfg: dict) -> str:
        bg_c = html.escape(str(cfg.get("bg_color") or "#191919"))
        txt_c = html.escape(str(cfg.get("text_color") or "#FFFFFF"))
        cta_el = f'<a href="{html.escape(cfg.get("cta_href", "/collections/all"))}" class="pmb-btn pmb-btn--primary" style="margin-top:20px;">{html.escape(cfg.get("cta_text", "Khám phá"))}</a>' if cfg.get("cta_text") else ""
        return f"""
<section class="pmb-section" style="background:{bg_c};color:{txt_c};text-align:{html.escape(cfg.get("align", "center"))};" data-pmb-edit="section" data-pmb-section-key="{html.escape(skey)}" data-pmb-edit-label="{html.escape(cfg.get('heading', 'Banner tùy chỉnh'))}">
  <div class="pmb-container pmb-container--narrow">
    <span class="pmb-section-eyebrow" style="color:#E58C94;">{html.escape(cfg.get("eyebrow", ""))}</span>
    <h2 class="pmb-section-title" style="color:{txt_c};">{html.escape(cfg.get("heading", "Nội dung nổi bật"))}</h2>
    <p style="margin-top:14px;opacity:.9;line-height:1.7;">{html.escape(cfg.get("body", ""))}</p>
    {cta_el}
  </div>
</section>"""

    section_renderers = {
        "hero_slider": render_section_hero,
        "category_showcase": render_section_categories,
        "product_row": render_section_product_row,
        "promo_grid": render_section_promo_grid,
        "video_shopping": render_section_video,
        "service_pillars": render_section_pillars,
        "latest_blogs": render_section_blogs,
        "showrooms": render_section_showrooms,
        "partners": render_section_partners,
        "rich_banner": render_section_rich_banner,
    }

    sections_cfg = store.get_homepage_sections(draft=preview_draft) if hasattr(store, "get_homepage_sections") else []
    rendered_blocks = []
    for sec in sections_cfg:
        fn = section_renderers.get(sec["section_type"])
        if fn:
            rendered_blocks.append(fn(sec["section_key"], sec["settings"]))
    if not rendered_blocks:
        rendered_blocks = [render_section_hero("hero", {}), render_section_categories("categories", {})]

    return render_page_shell(
        title=str(settings.get("seo_home_title") or "Piano Miền Bắc — Đàn Piano Cơ, Piano Điện, Guitar & Nhạc Cụ Chính Hãng"),
        description=str(settings.get("seo_home_description") or ""),
        main_html="\n".join(rendered_blocks),
        canonical="/",
        preload_hero=True,
        preview_draft=preview_draft,
        editor_mode=editor_mode,
    )


# ---------------------------------------------------------------------------
# PAGE 2: COLLECTION / SEARCH PRODUCT CATALOG (Real Data-Driven Facet Filters)
# ---------------------------------------------------------------------------
PRICE_RANGES = [
    ("under-10m", "Dưới 10 triệu", 1, 10_000_000),
    ("10m-25m", "10 – 25 triệu", 10_000_000, 25_000_000),
    ("25m-50m", "25 – 50 triệu", 25_000_000, 50_000_000),
    ("50m-100m", "50 – 100 triệu", 50_000_000, 100_000_000),
    ("over-100m", "Trên 100 triệu", 100_000_000, 10_000_000_000),
]


def render_collection_view(
    title: str,
    base_items: list[dict],
    base_path: str,
    page: int = 1,
    sort_by: str = "created-descending",
    vendor_filter: str = "",
    type_filter: str = "",
    price_filter: str = "",
    extra_params: Optional[dict] = None,
    description_html: str = "",
    sort_fn=None,
    active_nav: str = "",
    search_query_display: str = "",
    blog_match_count: int = 0,
) -> str:
    # Apply real facet filters on base_items
    filtered = list(base_items)
    if vendor_filter:
        vf_low = vendor_filter.lower()
        filtered = [p for p in filtered if (p.get("vendor") or "").lower() == vf_low]
    if type_filter:
        tf_low = type_filter.lower()
        filtered = [p for p in filtered if (p.get("product_type") or "").lower() == tf_low]
    if price_filter:
        for key, _lbl, lo, hi in PRICE_RANGES:
            if key == price_filter:
                filtered = [p for p in filtered if lo <= p["_price_vnd"] <= hi]
                break

    if sort_fn:
        filtered = sort_fn(filtered, sort_by)

    # Compute REAL facet counts from base_items (only show facets with >0 real matches!)
    vendor_counts: dict[str, int] = {}
    type_counts: dict[str, int] = {}
    price_counts: dict[str, int] = {k: 0 for k, _, _, _ in PRICE_RANGES}

    for p in base_items:
        v = (p.get("vendor") or "").strip()
        if v:
            vendor_counts[v] = vendor_counts.get(v, 0) + 1
        t = (p.get("product_type") or "").strip()
        if t:
            type_counts[t] = type_counts.get(t, 0) + 1
        pr = p["_price_vnd"]
        if pr > 0:
            for key, _lbl, lo, hi in PRICE_RANGES:
                if lo <= pr <= hi:
                    price_counts[key] += 1
                    break

    top_vendors = sorted(vendor_counts.items(), key=lambda kv: (-kv[1], kv[0]))[:16]
    top_types = sorted(type_counts.items(), key=lambda kv: (-kv[1], kv[0]))[:14]

    def build_filter_url(**overrides) -> str:
        params = dict(extra_params or {})
        if sort_by and sort_by != "created-descending":
            params["sort_by"] = sort_by
        if vendor_filter:
            params["vendor"] = vendor_filter
        if type_filter:
            params["ptype"] = type_filter
        if price_filter:
            params["price_range"] = price_filter
        for k, v in overrides.items():
            if v:
                params[k] = v
            else:
                params.pop(k, None)
        params.pop("page", None)
        qs = urllib.parse.urlencode(params)
        return f"{base_path}?{qs}" if qs else base_path

    # Build sidebar HTML (reused identically for desktop sidebar & mobile filter drawer!)
    sidebar_blocks = [
        '<div class="pmb-filter-group">'
        '<div class="pmb-filter-group__title">Danh mục chính</div>'
        '<div class="pmb-filter-list">'
        '<a class="pmb-filter-link" href="/collections/all">Tất cả sản phẩm</a>'
        '<a class="pmb-filter-link" href="/collections/dan-piano-co">Đàn Piano Cơ</a>'
        '<a class="pmb-filter-link" href="/collections/dan-grand-piano">&mdash; Grand Piano</a>'
        '<a class="pmb-filter-link" href="/collections/dan-upright-piano">&mdash; Upright Piano</a>'
        '<a class="pmb-filter-link" href="/collections/piano-dien-moi-1">Piano Điện Mới</a>'
        '<a class="pmb-filter-link" href="/collections/piano-dien-cu">Piano Điện Cũ</a>'
        '<a class="pmb-filter-link" href="/collections/dan-guitar">Thế Giới Guitar</a>'
        '<a class="pmb-filter-link" href="/collections/dan-organ">Đàn Organ &amp; Keyboard</a>'
        '<a class="pmb-filter-link" href="/collections/nhac-cu-khac">Nhạc Cụ Khác</a>'
        '<a class="pmb-filter-link" href="/collections/phu-kien">Phụ Kiện &amp; Amply</a>'
        '</div></div>'
    ]

    # Real Price Range filter (only include ranges with count > 0)
    non_empty_prices = [(k, lbl, price_counts[k]) for k, lbl, _, _ in PRICE_RANGES if price_counts[k] > 0]
    if non_empty_prices:
        p_links = "".join(
            f'<a class="pmb-filter-link{" is-active" if price_filter == k else ""}" href="{html.escape(build_filter_url(price_range="" if price_filter == k else k))}">'
            f'{html.escape(lbl)} <span>({cnt})</span></a>'
            for k, lbl, cnt in non_empty_prices
        )
        sidebar_blocks.append(f'<div class="pmb-filter-group"><div class="pmb-filter-group__title">Mức giá</div><div class="pmb-filter-list">{p_links}</div></div>')

    if len(top_vendors) > 1:
        v_links = "".join(
            f'<a class="pmb-filter-link{" is-active" if vendor_filter.lower() == v.lower() else ""}" href="{html.escape(build_filter_url(vendor="" if vendor_filter.lower() == v.lower() else v))}">'
            f'{html.escape(v)} <span>({cnt})</span></a>'
            for v, cnt in top_vendors
        )
        sidebar_blocks.append(f'<div class="pmb-filter-group"><div class="pmb-filter-group__title">Thương hiệu</div><div class="pmb-filter-list">{v_links}</div></div>')

    if len(top_types) > 1:
        t_links = "".join(
            f'<a class="pmb-filter-link{" is-active" if type_filter.lower() == t.lower() else ""}" href="{html.escape(build_filter_url(ptype="" if type_filter.lower() == t.lower() else t))}">'
            f'{html.escape(t)} <span>({cnt})</span></a>'
            for t, cnt in top_types
        )
        sidebar_blocks.append(f'<div class="pmb-filter-group"><div class="pmb-filter-group__title">Loại sản phẩm</div><div class="pmb-filter-list">{t_links}</div></div>')

    sidebar_inner = "".join(sidebar_blocks)

    # Active filter chips
    chips = []
    if vendor_filter:
        chips.append(f'<a class="pmb-filter-chip" href="{html.escape(build_filter_url(vendor=""))}">Thương hiệu: {html.escape(vendor_filter)} &times;</a>')
    if type_filter:
        chips.append(f'<a class="pmb-filter-chip" href="{html.escape(build_filter_url(ptype=""))}">Loại: {html.escape(type_filter)} &times;</a>')
    if price_filter:
        p_lbl = next((lbl for k, lbl, _, _ in PRICE_RANGES if k == price_filter), price_filter)
        chips.append(f'<a class="pmb-filter-chip" href="{html.escape(build_filter_url(price_range=""))}">Giá: {html.escape(p_lbl)} &times;</a>')
    if chips:
        chips.append(f'<a class="pmb-filter-chip" style="border-color:var(--pmb-burgundy);color:var(--pmb-burgundy);" href="{html.escape(build_filter_url(vendor="", ptype="", price_range=""))}">Xóa tất cả bộ lọc</a>')
    chips_html = f'<div class="pmb-active-filters">{"".join(chips)}</div>' if chips else ""

    # Pagination
    per_page = 24
    total_count = len(filtered)
    total_pages = max(1, math.ceil(total_count / per_page))
    page = max(1, min(page, total_pages))
    sliced = filtered[(page - 1) * per_page : page * per_page]

    pag_params = dict(extra_params or {})
    if sort_by and sort_by != "created-descending":
        pag_params["sort_by"] = sort_by
    if vendor_filter:
        pag_params["vendor"] = vendor_filter
    if type_filter:
        pag_params["ptype"] = type_filter
    if price_filter:
        pag_params["price_range"] = price_filter

    if sliced:
        grid_html = f'<div class="pmb-product-grid pmb-product-grid--3">{"".join(render_product_card(p) for p in sliced)}</div>'
    else:
        grid_html = '<div style="padding:56px 20px;text-align:center;border:1px solid var(--pmb-border);"><p style="color:var(--pmb-muted);margin-bottom:16px;">Không tìm thấy sản phẩm phù hợp với tiêu chí đã chọn.</p><a href="/collections/all" class="pmb-btn pmb-btn--dark pmb-btn--sm">Xem toàn bộ sản phẩm</a></div>'

    sort_options = [
        ("created-descending", "Mới nhất"),
        ("price-ascending", "Giá từ thấp tới cao"),
        ("price-descending", "Giá từ cao tới thấp"),
        ("title-ascending", "Tên A – Z"),
        ("title-descending", "Tên Z – A"),
        ("created-ascending", "Cũ nhất"),
    ]
    sort_opts_html = "".join(
        f'<option value="{val}"{" selected" if val == sort_by else ""}>{lbl}</option>'
        for val, lbl in sort_options
    )

    search_tabs_html = ""
    if search_query_display:
        enc_q = urllib.parse.quote(search_query_display)
        search_tabs_html = (
            f'<div class="pmb-blog-tabs" style="border-bottom:0;padding:14px 0 0;">'
            f'<a class="pmb-blog-tab is-active" href="/search?q={enc_q}&type=product">Sản phẩm ({total_count})</a>'
            f'<a class="pmb-blog-tab" href="/search?q={enc_q}&type=article">Bài viết ({blog_match_count})</a>'
            f'</div>'
        )

    desc_section_html = (
        f'<section class="pmb-section pmb-section--tight pmb-section--surface">'
        f'<div class="pmb-container"><div class="pmb-catalog-desc pmb-prose" style="margin-top:0;max-width:960px;">{description_html}</div></div>'
        f'</section>'
    ) if description_html else ""

    main_html = f"""
{render_breadcrumb([(title, None)])}
<section class="pmb-catalog-header">
  <div class="pmb-container">
    <div class="pmb-catalog-header__top">
      <div>
        <h1 class="pmb-catalog-title">{html.escape(title)}</h1>
        <div class="pmb-catalog-count">Hiển thị {len(sliced)} / {total_count} sản phẩm</div>
      </div>
      <div class="pmb-catalog-toolbar">
        <button type="button" class="pmb-btn pmb-btn--ghost pmb-btn--sm pmb-mobile-filter-btn" data-pmb-open-filters>Bộ lọc</button>
        <label for="SortBy" class="sr-only">Sắp xếp sản phẩm</label>
        <select id="SortBy" name="sort_by" class="pmb-sort-select" aria-label="Sắp xếp sản phẩm">
          {sort_opts_html}
        </select>
      </div>
    </div>
    {search_tabs_html}
  </div>
</section>

<section>
  <div class="pmb-container">
    <div class="pmb-catalog-layout">
      <aside class="pmb-sidebar" aria-label="Bộ lọc sản phẩm">
        {sidebar_inner}
      </aside>
      <div>
        {chips_html}
        {grid_html}
        {render_pagination(base_path, page, total_pages, pag_params)}
      </div>
    </div>
  </div>
</section>

{desc_section_html}

<aside id="pmbFilterDrawer" class="pmb-drawer pmb-drawer--left" role="dialog" aria-modal="true" aria-label="Bộ lọc sản phẩm" aria-hidden="true">
  <div class="pmb-drawer__header">
    <span class="pmb-drawer__title">Bộ lọc sản phẩm</span>
    <button type="button" class="pmb-drawer__close" data-pmb-close aria-label="Đóng bộ lọc">{ICON_CLOSE}</button>
  </div>
  <div class="pmb-drawer__body">
    {sidebar_inner}
  </div>
</aside>
"""

    return render_page_shell(
        title=title,
        main_html=main_html,
        canonical=base_path,
        active_nav=active_nav,
    )


# ---------------------------------------------------------------------------
# PAGE 3: PRODUCT DETAIL PAGE (PDP)
# ---------------------------------------------------------------------------
def render_pdp_view(p: dict, store, haravan_json_fn) -> str:
    title = html.escape(p["title"])
    handle = p.get("handle") or ""
    vendor = p.get("vendor") or "Piano Miền Bắc"
    ptype = p.get("product_type") or "Nhạc cụ"
    sku = html.escape(p["_sku"] or str(p.get("id") or ""))
    pid = html.escape(str(p.get("id") or ""))
    price_vnd = p["_price_vnd"]
    compare_vnd = p["_compare_vnd"]
    available = bool(p.get("available", True))

    imgs = p["_local_images"]
    feat_img = html.escape(imgs[0])
    thumbs_html = "".join(
        f'<button type="button" class="pmb-pdp-thumb{" is-active" if idx == 0 else ""}" data-src="{html.escape(u)}" aria-label="Ảnh {idx + 1} của {title}">'
        f'<img src="{html.escape(u)}" alt="{title} - ảnh {idx + 1}" width="100" height="100" loading="lazy" />'
        f'</button>'
        for idx, u in enumerate(imgs)
    )

    # Variants (Supports all 377 multi-variant products cleanly!)
    variants = p.get("variants") or [{"id": p.get("id"), "title": "Mặc định", "price": price_vnd, "compare_at_price": compare_vnd, "sku": p["_sku"]}]
    first_vid = variants[0].get("id") or p.get("id") or ""
    variants_html = ""
    if len(variants) > 1:
        opt_name = "Phiên bản / Màu sắc"
        if p.get("options") and isinstance(p["options"][0], dict) and p["options"][0].get("name"):
            opt_name = p["options"][0]["name"]
        v_btns = []
        for idx, v in enumerate(variants):
            vid = v.get("id") or first_vid
            vt = v.get("title") or v.get("option1") or f"Tùy chọn {idx + 1}"
            vp = int(round(float(v.get("price") or 0)))
            vc = int(round(float(v.get("compare_at_price") or 0)))
            vsku = v.get("sku") or p["_sku"] or ""
            vimg = ""
            fi = v.get("featured_image")
            if isinstance(fi, dict) and fi.get("src"):
                vimg = store.resolve_image_url(fi["src"], handle)
            v_btns.append(
                f'<button type="button" class="pmb-variant-btn{" is-active" if idx == 0 else ""}" '
                f'data-variant-id="{html.escape(str(vid))}" data-price-vnd="{vp}" data-compare-vnd="{vc}" '
                f'data-sku="{html.escape(vsku)}" data-image="{html.escape(vimg)}">{html.escape(vt)}</button>'
            )
        variants_html = f'<div class="pmb-pdp-variants"><span class="pmb-pdp-variants__label">{html.escape(opt_name)}</span><div class="pmb-variant-options">{"".join(v_btns)}</div></div>'

    # Split body_html by #### while classifying summary vs rich description vs specs cleanly
    raw_parts = [seg.strip() for seg in (p.get("body_html") or "").split("####") if seg.strip()]
    cleaned_parts = [
        c for c in (store.clean_rich_html(seg, handle) for seg in raw_parts)
        if BeautifulSoup(c, "lxml").get_text(strip=True) or "<img" in c or "<table" in c or "<iframe" in c
    ]

    def _is_specs_segment(seg_html: str) -> bool:
        low = seg_html.lower()
        txt = BeautifulSoup(seg_html, "lxml").get_text(" ", strip=True).lower()
        has_tbl = "<table" in low
        has_img = "<img" in low
        if has_tbl and not has_img and len(txt) < 5500:
            return True
        if txt.startswith("thông số kỹ thuật") and not has_img and len(txt) < 2500:
            return True
        return False

    short_box = ""
    tab1_html = ""
    tab2_html = ""
    if len(cleaned_parts) >= 4:
        short_box = cleaned_parts[0]
        tab1_html = cleaned_parts[1] + "<hr style='border:0;border-top:1px solid #E5E5E5;margin:20px 0;' />" + cleaned_parts[2]
        tab2_html = " ".join(cleaned_parts[3:])
    elif len(cleaned_parts) == 3:
        short_box = cleaned_parts[0]
        if _is_specs_segment(cleaned_parts[2]):
            tab1_html = cleaned_parts[1]
            tab2_html = cleaned_parts[2]
        else:
            # Standard 3-part Haravan layout: part[1] is quick info/summary, part[2] is the rich article description
            tab1_html = cleaned_parts[1] + "<hr style='border:0;border-top:1px solid #E5E5E5;margin:20px 0;' />" + cleaned_parts[2]
    elif len(cleaned_parts) == 2:
        short_box = cleaned_parts[0]
        if _is_specs_segment(cleaned_parts[1]):
            tab2_html = cleaned_parts[1]
        else:
            tab1_html = cleaned_parts[1]
    elif len(cleaned_parts) == 1:
        tab1_html = cleaned_parts[0]

    settings = getattr(store, "site_settings", {}) or {}
    biz_name = str(settings.get("business_name") or "Piano Miền Bắc")
    pdp_hotline = str(settings.get("hotline") or "0985 982 949")
    pdp_hotline_tel = _clean_tel(pdp_hotline)
    pdp_whotline = str(settings.get("warranty_hotline") or "0243 2636 222")
    pdp_whotline_tel = _clean_tel(pdp_whotline)
    pdp_email = str(settings.get("email") or "").strip()
    pdp_addr = str(settings.get("address") or "").strip()
    pdp_owner = str(settings.get("owner_name") or "").strip()
    pdp_owner_role = str(settings.get("owner_role") or "Chủ sở hữu").strip()
    pdp_owner_phone = str(settings.get("owner_phone") or "").strip()
    pdp_fb = str(settings.get("facebook_url") or "").strip()

    if not tab1_html:
        tab1_html = f"<p>Thông tin chi tiết về model <strong>{title}</strong> ({html.escape(vendor)} — {html.escape(ptype)}). Quý khách vui lòng liên hệ Hotline <strong>{html.escape(pdp_hotline)}</strong> để trải nghiệm trực tiếp tại Showroom {html.escape(biz_name)}.</p>"

    if not tab2_html:
        # Extract any structured key: value lines (e.g., Xuất xứ, Bảo hành) from part[1] if present
        spec_rows: list[tuple[str, str]] = [
            ("Tên sản phẩm", p["title"]),
            ("Thương hiệu", vendor),
            ("Phân loại", ptype),
            ("Mã sản phẩm (SKU)", p["_sku"] or str(p.get("id") or "")),
        ]
        seen_keys = {k.lower() for k, _ in spec_rows}
        if len(cleaned_parts) >= 2:
            kv_text = BeautifulSoup(cleaned_parts[1], "lxml").get_text("\n", strip=True)
            for line in kv_text.splitlines():
                if ":" in line:
                    k_part, v_part = line.split(":", 1)
                    k_clean = k_part.strip(" -•:\t\xa0")
                    v_clean = v_part.strip(" \t\xa0")
                    if 2 <= len(k_clean) <= 40 and 1 <= len(v_clean) <= 220:
                        lk = k_clean.lower()
                        if lk in {"mã sản phẩm", "giá", "giá bán"} or lk in seen_keys:
                            continue
                        seen_keys.add(lk)
                        spec_rows.append((k_clean, v_clean))
        if isinstance(p.get("specs_json"), str) and p["specs_json"].strip().startswith("{"):
            try:
                sp_dict = json.loads(p["specs_json"])
                for sk, sv in sp_dict.items():
                    if sk and sv and str(sk).lower() not in seen_keys:
                        seen_keys.add(str(sk).lower())
                        spec_rows.append((str(sk), str(sv)))
            except Exception:
                pass
        if "tình trạng" not in seen_keys:
            spec_rows.append(("Tình trạng", "Còn hàng" if available else "Liên hệ"))
        rows_html = "".join(f"<tr><th>{html.escape(k)}</th><td>{html.escape(v)}</td></tr>" for k, v in spec_rows)
        tab2_html = f"<table><tbody>{rows_html}</tbody></table>"

    video_block = ""
    if p.get("_video_url"):
        vurl = html.escape(p["_video_url"])
        video_block = (
            f'<div style="margin-top:28px;">'
            f'<h3 style="font-family:var(--font-display);font-size:18px;text-transform:uppercase;margin-bottom:12px;">Video giới thiệu sản phẩm</h3>'
            f'<div style="position:relative;aspect-ratio:16/9;background:#000;"><iframe src="{vurl}" title="Video {title}" style="position:absolute;inset:0;width:100%;height:100%;border:0;" allowfullscreen loading="lazy"></iframe></div>'
            f'</div>'
        )

    tab3_html = f"""
<h3>Chính sách vận chuyển, lắp đặt &amp; bảo hành tại {html.escape(biz_name)}</h3>
<ul>
  <li>Bảo hành chính hãng dài hạn tại gia theo tiêu chuẩn từng dòng sản phẩm (lên đến 5 năm với piano cơ).</li>
  <li>Đội ngũ kỹ thuật viên chuyên nghiệp vận chuyển, lắp đặt và kiểm tra âm sắc tận nơi.</li>
  <li>Hỗ trợ giao hàng toàn quốc, đóng gói an toàn tiêu chuẩn nhạc cụ.</li>
  <li>Đổi trả linh hoạt theo <a href="/pages/chinh-sach-doi-tra">Chính sách đổi trả</a> và <a href="/pages/bao-hanh-bao-tri-san-pham">Chính sách bảo hành</a>.</li>
</ul>"""

    pdp_srs = getattr(store, "showrooms", []) or []
    t4_items = []
    if pdp_addr and not any(pdp_addr.lower() in (sr.get("address") or "").lower() for sr in pdp_srs):
        t4_items.append(f'<li><strong>Trụ sở chính:</strong> {html.escape(pdp_addr)}</li>')
    for sr in pdp_srs:
        sr_tel = f' &middot; <a href="tel:{html.escape(_clean_tel(sr.get("hotline") or pdp_hotline))}">{html.escape(sr.get("hotline") or pdp_hotline)}</a>' if (sr.get("hotline") or pdp_hotline) else ""
        t4_items.append(f'<li><strong>{html.escape(sr["name"])}:</strong> {html.escape(sr["address"])}{sr_tel}</li>')
    t4_items.append(
        f'<li><strong>Hotline mua hàng:</strong> <a href="tel:{html.escape(pdp_hotline_tel)}">{html.escape(pdp_hotline)}</a>'
        f'{f" &middot; <strong>Bảo hành:</strong> <a href={chr(34)}tel:{html.escape(pdp_whotline_tel)}{chr(34)}>{html.escape(pdp_whotline)}</a>" if pdp_whotline else ""}</li>'
    )
    if pdp_owner:
        op = f' ({html.escape(pdp_owner_phone)})' if pdp_owner_phone else ""
        t4_items.append(f'<li><strong>{html.escape(pdp_owner_role)}:</strong> {html.escape(pdp_owner)}{op}</li>')
    if pdp_email:
        t4_items.append(f'<li><strong>Email:</strong> <a href="mailto:{html.escape(pdp_email)}">{html.escape(pdp_email)}</a></li>')
    if pdp_fb:
        t4_items.append(f'<li><strong>Facebook:</strong> <a href="{html.escape(pdp_fb)}" target="_blank" rel="noopener noreferrer">{html.escape(pdp_fb)}</a></li>')
    tab4_html = f"""
<h3>Hệ thống Showroom &amp; Liên hệ {html.escape(biz_name)}</h3>
<ul>
  {"".join(t4_items)}
</ul>"""

    # Related products
    related = [rp for rp in store.products if rp.get("handle") != handle and rp["_norm_type"] == p["_norm_type"]]
    same_v = [rp for rp in related if rp["_norm_vendor"] == p["_norm_vendor"]]
    other_v = [rp for rp in related if rp["_norm_vendor"] != p["_norm_vendor"]]
    related_pick = (same_v[:4] + other_v[:4])[:4]

    recent_blogs_html = "".join(
        f'<a class="pmb-sidebar-article" href="/blogs/{html.escape(b["category"])}/{html.escape(b["slug"])}">'
        f'<div class="pmb-sidebar-article__title">{html.escape(b["title"])}</div>'
        f'<div class="pmb-sidebar-article__date">{html.escape(b.get("published_at") or "")}</div></a>'
        for b in store.blogs[:6]
    )

    compare_disp = format_vnd(compare_vnd) if compare_vnd > price_vnd > 0 else ""
    buy_cta_html = (
        f'<button type="submit" id="AddToCart" class="pmb-btn pmb-btn--primary" style="flex:1;">Thêm vào giỏ hàng</button>'
        if (available and price_vnd > 0)
        else f'<a href="tel:{html.escape(pdp_hotline_tel)}" class="pmb-btn pmb-btn--primary" style="flex:1;">Liên hệ báo giá: {html.escape(pdp_hotline)}</a>'
    )

    pjson_safe = json.dumps(haravan_json_fn(p), ensure_ascii=False).replace("</", "<\\/")

    main_html = f"""
{render_breadcrumb([(ptype, f"/collections/types?q={urllib.parse.quote(ptype)}"), (p["title"], None)])}
<section>
  <div class="pmb-container">
    <div class="pmb-pdp-top">
      <div>
        <div id="ProductPhoto" class="pmb-pdp-gallery__main" title="Nhấn để phóng to ảnh">
          <img id="pmbPdpMainImg" src="{feat_img}" alt="{title}" data-index="0" width="600" height="600" />
          <span class="pmb-pdp-zoom-hint">{ICON_SEARCH} Phóng to</span>
        </div>
        <div id="ProductThumbs" class="pmb-pdp-thumbs">
          {thumbs_html}
        </div>
      </div>

      <div>
        <div class="pmb-pdp-info__eyebrow">
          <span>Thương hiệu: <a href="/collections/vendors?q={urllib.parse.quote(vendor)}">{html.escape(vendor)}</a></span>
          <span>&middot;</span>
          <span>Loại: <a href="/collections/types?q={urllib.parse.quote(ptype)}">{html.escape(ptype)}</a></span>
          <span>&middot;</span>
          <span>Mã SP: <strong id="pmbPdpSku" style="color:var(--pmb-text);">{sku}</strong></span>
        </div>
        <h1 class="pmb-pdp-title">{title}</h1>

        <div class="pmb-pdp-price-block">
          <span id="pmbPdpPrice" class="pmb-pdp-price">{format_vnd(price_vnd)}</span>
          <span id="pmbPdpComparePrice" class="pmb-pdp-compare-price" style="{"display:inline;" if compare_disp else "display:none;"}">{compare_disp}</span>
          <span style="margin-left:auto;font-size:12.5px;font-weight:600;text-transform:uppercase;letter-spacing:0.08em;color:{"#191919" if available else "#801C25"};">{"Còn hàng" if available else "Liên hệ kho"}</span>
        </div>

        {f'<div class="pmb-pdp-promo-box">{short_box}</div>' if short_box else ""}

        <form id="AddToCartForm" action="/cart/add" method="post">
          <input type="hidden" id="productSelect" name="id" value="{html.escape(str(first_vid))}" />
          {variants_html}
          <div class="pmb-pdp-buy-row">
            <div class="pmb-qty-control">
              <button type="button" class="js-pdp-qty" data-delta="-1" aria-label="Giảm số lượng">&minus;</button>
              <input id="Quantity" type="number" name="quantity" value="1" min="1" aria-label="Số lượng" />
              <button type="button" class="js-pdp-qty" data-delta="1" aria-label="Tăng số lượng">+</button>
            </div>
            {buy_cta_html}
          </div>
          <div class="pmb-pdp-secondary-actions">
            <button type="button" class="pmb-btn pmb-btn--dark pmb-btn--sm" data-pmb-open-inquiry data-product-id="{pid}" data-product-title="{title}">Tư vấn mua hàng</button>
            <a href="/blogs/news/mua-dan-piano-tra-gop-o-dau" class="pmb-btn pmb-btn--outline pmb-btn--sm">Trả góp 0%</a>
            <button type="button" class="pmb-btn pmb-btn--ghost pmb-btn--sm btn-compare" data-id="{pid}" data-url="/products/{html.escape(handle)}" data-image="{feat_img}" data-title="{title}" data-compare-label="1">So sánh</button>
          </div>
        </form>

        <div class="pmb-pdp-hotline-strip">
          <span>Cần nghe âm thanh thực tế hoặc tư vấn chọn model?</span>
          <a href="tel:{html.escape(_clean_tel(str(getattr(store, 'site_settings', {}).get('hotline') or '0985 982 949')))}">{html.escape(str(getattr(store, 'site_settings', {}).get('hotline') or '0985 982 949'))}</a>
        </div>
      </div>
    </div>

<div id="pmbInquiryModal" class="pmb-modal" role="dialog" aria-modal="true" aria-label="Đăng ký tư vấn sản phẩm" aria-hidden="true">
  <div class="pmb-modal__box">
    <button type="button" class="pmb-modal__close" data-pmb-close aria-label="Đóng hộp thoại">{ICON_CLOSE}</button>
    <span class="pmb-section-eyebrow">Tư vấn nhạc cụ trực tiếp</span>
    <h2 style="font-family:var(--font-display);font-size:22px;font-weight:700;margin-bottom:8px;">Đăng ký tư vấn &amp; nghe thử đàn</h2>
    <p style="font-size:13.5px;color:var(--pmb-muted);margin-bottom:16px;">Sản phẩm quan tâm: <strong>{title}</strong></p>
    <form id="pmbInquiryForm" data-product-id="{pid}" data-product-title="{title}" style="display:flex;flex-direction:column;gap:12px;">
      <input type="text" name="full_name" required placeholder="Họ và tên *" style="padding:10px 12px;border:1px solid var(--pmb-border-strong);font-size:14px;" />
      <input type="tel" name="phone" required placeholder="Số điện thoại *" style="padding:10px 12px;border:1px solid var(--pmb-border-strong);font-size:14px;" />
      <input type="email" name="email" placeholder="Email (không bắt buộc)" style="padding:10px 12px;border:1px solid var(--pmb-border-strong);font-size:14px;" />
      <textarea name="message" rows="3" placeholder="Nhu cầu tư vấn, thời gian muốn ghé showroom thử đàn..." style="padding:10px 12px;border:1px solid var(--pmb-border-strong);font-size:14px;"></textarea>
      <div id="pmbInquiryStatus" style="font-size:13px;"></div>
      <button type="submit" class="pmb-btn pmb-btn--primary pmb-btn--full">Gửi yêu cầu tư vấn</button>
    </form>
  </div>
</div>

    <div class="pmb-pdp-details">
      <div>
        <div class="pmb-tabs__nav" role="tablist">
          <button type="button" class="pmb-tabs__btn is-active" role="tab" aria-selected="true" data-tab="protab1">Mô tả sản phẩm</button>
          <button type="button" class="pmb-tabs__btn" role="tab" aria-selected="false" data-tab="protab2">Thông số kỹ thuật</button>
          <button type="button" class="pmb-tabs__btn" role="tab" aria-selected="false" data-tab="protab3">Lắp đặt &amp; Đổi trả</button>
          <button type="button" class="pmb-tabs__btn" role="tab" aria-selected="false" data-tab="protab4">Showroom &amp; Liên hệ</button>
        </div>
        <div id="protab1" class="pmb-tabs__panel is-active pmb-prose">{tab1_html}{video_block}</div>
        <div id="protab2" class="pmb-tabs__panel pmb-prose">{tab2_html}</div>
        <div id="protab3" class="pmb-tabs__panel pmb-prose">{tab3_html}</div>
        <div id="protab4" class="pmb-tabs__panel pmb-prose">{tab4_html}</div>
      </div>
      <aside class="pmb-sidebar-box" aria-label="Tin tức mới nhất">
        <div class="pmb-sidebar-box__title">Tin tức &amp; Tư vấn mới nhất</div>
        {recent_blogs_html}
      </aside>
    </div>

    {f'<section class="pmb-section pmb-section--tight" style="border-top:1px solid var(--pmb-border);"><div class="pmb-section-head"><div><span class="pmb-section-eyebrow">Gợi ý cùng phân khúc</span><h2 class="pmb-section-title">Sản Phẩm Liên Quan</h2></div><a class="pmb-section-more" href="/collections/types?q={urllib.parse.quote(ptype)}">Xem thêm &rarr;</a></div><div class="pmb-product-grid">{"".join(render_product_card(rp) for rp in related_pick)}</div></section>' if related_pick else ""}

    <section id="pmbRecentlyViewed" class="pmb-section pmb-section--tight" style="display:none;border-top:1px solid var(--pmb-border);">
      <div class="pmb-section-head">
        <div>
          <span class="pmb-section-eyebrow">Lịch sử duyệt</span>
          <h2 class="pmb-section-title">Sản Phẩm Đã Xem</h2>
        </div>
      </div>
      <div id="pmbRecentlyViewedGrid" class="pmb-product-grid"></div>
    </section>
  </div>
</section>

<div id="pmbLightboxModal" class="pmb-modal" role="dialog" aria-modal="true" aria-label="Phóng to hình ảnh sản phẩm" aria-hidden="true">
  <div class="pmb-modal__box pmb-modal__box--lightbox">
    <button type="button" class="pmb-modal__close" data-pmb-close aria-label="Đóng ảnh phóng to" style="color:#FFFFFF;">{ICON_CLOSE}</button>
    <img id="pmbLightboxImg" src="{feat_img}" alt="{title}" style="max-height:76vh;width:auto;margin:0 auto;background:#FFFFFF;padding:12px;" />
    <div style="display:flex;justify-content:center;gap:12px;margin-top:16px;">
      <button type="button" id="pmbLightboxPrev" class="pmb-btn pmb-btn--outline pmb-btn--sm" style="color:#FFFFFF;border-color:#666666;">&larr; Ảnh trước</button>
      <button type="button" id="pmbLightboxNext" class="pmb-btn pmb-btn--outline pmb-btn--sm" style="color:#FFFFFF;border-color:#666666;">Ảnh tiếp &rarr;</button>
    </div>
  </div>
</div>

<script>window.shop = window.shop || {{}}; window.shop.productjson = {pjson_safe};</script>
"""

    return render_page_shell(
        title=p["title"],
        main_html=main_html,
        description=f"{p['title']} — Thương hiệu {vendor}, phân loại {ptype}, giá {format_vnd(price_vnd)} tại Piano Miền Bắc.",
        canonical=f"/products/{handle}",
        body_attrs=f'data-product-handle="{html.escape(handle)}"',
    )


# ---------------------------------------------------------------------------
# PAGE 4: CART PAGE & REAL CHECKOUT PAGE (Persistent SQLite Orders + Coupons)
# ---------------------------------------------------------------------------
def render_cart_view(cart_payload: dict) -> str:
    _cs, settings, _th = _cms_ctx()
    hotline = str(settings.get("hotline") or "0985 982 949")
    hotline_tel = _clean_tel(hotline)
    items = cart_payload.get("items") or []
    subtotal_vnd = (cart_payload.get("subtotal_price") or cart_payload.get("total_price") or 0) // 100
    discount_vnd = (cart_payload.get("discount_price") or 0) // 100
    total_vnd = (cart_payload.get("total_price") or 0) // 100
    promo_code = str(cart_payload.get("promo_code") or "")
    promo_msg = str(cart_payload.get("promo_message") or "")
    count = cart_payload.get("item_count") or 0

    if not items:
        body_html = """
<div style="padding:72px 20px;text-align:center;border:1px solid var(--pmb-border);margin:36px 0 56px;">
  <h1 style="font-family:var(--font-display);font-size:28px;text-transform:uppercase;margin-bottom:12px;">Giỏ hàng của bạn đang trống</h1>
  <p style="color:var(--pmb-muted);margin-bottom:24px;">Khám phá các sản phẩm đàn piano cơ, piano điện, guitar và phụ kiện chính hãng tại Piano Miền Bắc.</p>
  <a href="/collections/all" class="pmb-btn pmb-btn--primary">Khám phá sản phẩm</a>
</div>"""
    else:
        rows_html = []
        for idx, it in enumerate(items, start=1):
            unit_vnd = (it.get("price") or 0) // 100
            line_vnd = (it.get("line_price") or 0) // 100
            vtitle = it.get("variant_title") or ""
            v_disp = f'<div style="font-size:12.5px;color:var(--pmb-muted);margin-top:3px;">{html.escape(vtitle)}</div>' if (vtitle and vtitle != "Default Title") else ""
            rows_html.append(
                f'<tr>'
                f'<td style="width:96px;"><a href="{html.escape(it["url"])}"><img src="{html.escape(it["image"])}" alt="{html.escape(it["title"])}" style="width:76px;height:76px;object-fit:contain;background:var(--pmb-surface);padding:4px;" /></a></td>'
                f'<td><a href="{html.escape(it["url"])}" style="font-weight:600;color:var(--pmb-text);">{html.escape(it["title"])}</a>{v_disp}</td>'
                f'<td style="white-space:nowrap;">{format_vnd(unit_vnd)}</td>'
                f'<td><div class="pmb-qty-control">'
                f'<button type="button" class="js-cart-qty" data-line="{idx}" data-qty="{it["quantity"] - 1}" data-cart-page="1" aria-label="Giảm số lượng">&minus;</button>'
                f'<input type="number" value="{it["quantity"]}" readonly aria-label="Số lượng" />'
                f'<button type="button" class="js-cart-qty" data-line="{idx}" data-qty="{it["quantity"] + 1}" data-cart-page="1" aria-label="Tăng số lượng">+</button>'
                f'</div></td>'
                f'<td style="white-space:nowrap;font-weight:700;color:var(--pmb-burgundy);">{format_vnd(line_vnd)}</td>'
                f'<td><button type="button" class="pmb-cart-remove js-cart-qty" data-line="{idx}" data-qty="0" data-cart-page="1">Xóa</button></td>'
                f'</tr>'
            )

        disc_row = (
            f'<div style="display:flex;justify-content:space-between;margin-bottom:10px;font-size:14px;color:var(--pmb-burgundy);">'
            f'<span>Giảm giá ({html.escape(promo_code)})</span><strong>-{format_vnd(discount_vnd)}</strong></div>'
            if discount_vnd > 0 else ""
        )
        body_html = f"""
<div class="pmb-catalog-header" style="padding-bottom:20px;">
  <div class="pmb-catalog-header__top">
    <div>
      <h1 class="pmb-catalog-title">Giỏ hàng của bạn</h1>
      <div class="pmb-catalog-count">{count} sản phẩm trong phiên mua sắm hiện tại</div>
    </div>
    <button type="button" class="pmb-btn pmb-btn--ghost pmb-btn--sm js-cart-clear" data-cart-page="1">Xóa toàn bộ giỏ hàng</button>
  </div>
</div>
<div class="pmb-cart-summary-layout">
  <div>
    <table class="pmb-cart-table">
      <thead>
        <tr><th>Ảnh</th><th>Sản phẩm</th><th>Đơn giá</th><th>Số lượng</th><th>Thành tiền</th><th></th></tr>
      </thead>
      <tbody>{"".join(rows_html)}</tbody>
    </table>
    <div style="margin-top:20px;">
      <a href="/collections/all" class="pmb-btn pmb-btn--outline pmb-btn--sm">&larr; Tiếp tục xem nhạc cụ</a>
    </div>
  </div>
  <aside class="pmb-summary-box">
    <h2 style="font-family:var(--font-display);font-size:17px;text-transform:uppercase;letter-spacing:0.06em;padding-bottom:12px;border-bottom:1px solid var(--pmb-border);margin-bottom:16px;">Tóm tắt đơn hàng</h2>
    <div style="display:flex;justify-content:space-between;margin-bottom:10px;font-size:14.5px;">
      <span>Tạm tính ({count} sản phẩm)</span><strong>{format_vnd(subtotal_vnd)}</strong>
    </div>
    {disc_row}
    <form id="pmbPromoForm" style="display:flex;gap:8px;margin:14px 0;">
      <input id="pmbPromoInput" type="text" value="{html.escape(promo_code)}" placeholder="Nhập mã giảm giá..." style="flex:1;padding:9px 11px;border:1px solid var(--pmb-border-strong);font-size:13.5px;text-transform:uppercase;" />
      <button type="submit" class="pmb-btn pmb-btn--outline pmb-btn--sm">Áp dụng</button>
    </form>
    <div id="pmbPromoStatus" style="font-size:12.5px;color:var(--pmb-burgundy);margin-bottom:12px;">{html.escape(promo_msg)}</div>
    <div style="display:flex;justify-content:space-between;align-items:baseline;padding:14px 0;border-top:1px solid var(--pmb-border);border-bottom:1px solid var(--pmb-border);margin-bottom:18px;">
      <span style="font-weight:600;text-transform:uppercase;font-size:14px;">Tổng cộng</span>
      <strong style="font-family:var(--font-display);font-size:24px;color:var(--pmb-burgundy);">{format_vnd(total_vnd)}</strong>
    </div>
    <div style="display:flex;flex-direction:column;gap:10px;">
      <a href="/checkout" class="pmb-btn pmb-btn--primary pmb-btn--full">Tiến hành đặt hàng</a>
      <a href="tel:{html.escape(hotline_tel)}" class="pmb-btn pmb-btn--dark pmb-btn--full">Gọi tư vấn nhanh: {html.escape(hotline)}</a>
    </div>
  </aside>
</div>"""

    main_html = f'{render_breadcrumb([("Giỏ hàng", None)])}<div class="pmb-container">{body_html}</div>'
    return render_page_shell(title="Giỏ hàng", main_html=main_html, canonical="/cart")


def render_checkout_view(cart_payload: dict) -> str:
    _cs, settings, _th = _cms_ctx()
    hotline = str(settings.get("hotline") or "0985 982 949")
    bank_info = str(settings.get("bank_transfer_info") or "Nhân viên sẽ liên hệ xác nhận kiểm định đàn và cung cấp số tài khoản chính thức.")
    items = cart_payload.get("items") or []
    subtotal_vnd = (cart_payload.get("subtotal_price") or cart_payload.get("total_price") or 0) // 100
    discount_vnd = (cart_payload.get("discount_price") or 0) // 100
    total_vnd = (cart_payload.get("total_price") or 0) // 100
    promo_code = str(cart_payload.get("promo_code") or "")

    if not items:
        body_html = """
<div style="padding:72px 20px;text-align:center;border:1px solid var(--pmb-border);margin:36px 0 56px;">
  <h1 style="font-family:var(--font-display);font-size:26px;text-transform:uppercase;margin-bottom:12px;">Chưa có sản phẩm để đặt hàng</h1>
  <p style="color:var(--pmb-muted);margin-bottom:20px;">Vui lòng thêm nhạc cụ vào giỏ hàng trước khi gửi đơn đặt hàng.</p>
  <a href="/collections/all" class="pmb-btn pmb-btn--primary">Xem danh mục sản phẩm</a>
</div>"""
    else:
        summary_rows = "".join(
            f'<div style="display:flex;justify-content:space-between;gap:12px;padding:10px 0;border-bottom:1px solid var(--pmb-border);font-size:13.5px;">'
            f'<div><strong>{html.escape(it["title"])}</strong> &times; {it["quantity"]}</div>'
            f'<div style="white-space:nowrap;font-weight:600;">{format_vnd((it.get("line_price") or 0) // 100)}</div></div>'
            for it in items
        )
        body_html = f"""
<div class="pmb-catalog-header" style="padding-bottom:20px;">
  <h1 class="pmb-catalog-title">Đặt hàng &amp; Xác nhận mua đàn</h1>
  <div class="pmb-catalog-count">Đơn hàng được lưu trực tiếp vào hệ thống Piano Miền Bắc — hỗ trợ COD, chuyển khoản thủ công hoặc thanh toán tại Showroom.</div>
</div>
<div class="pmb-cart-summary-layout" id="pmbCheckoutWrap">
  <form id="pmbCheckoutForm" style="display:flex;flex-direction:column;gap:16px;padding:24px;border:1px solid var(--pmb-border);">
    <h2 style="font-family:var(--font-display);font-size:18px;text-transform:uppercase;margin-bottom:4px;">1. Thông tin người nhận</h2>
    <div style="display:grid;grid-template-columns:1fr 1fr;gap:14px;">
      <div>
        <label style="display:block;font-size:13px;font-weight:600;margin-bottom:6px;">Họ và tên *</label>
        <input type="text" name="customer_name" required placeholder="Nguyễn Văn A" style="width:100%;padding:11px 12px;border:1px solid var(--pmb-border-strong);font-size:14px;" />
      </div>
      <div>
        <label style="display:block;font-size:13px;font-weight:600;margin-bottom:6px;">Số điện thoại *</label>
        <input type="tel" name="customer_phone" required placeholder="09xx xxx xxx" style="width:100%;padding:11px 12px;border:1px solid var(--pmb-border-strong);font-size:14px;" />
      </div>
    </div>
    <div>
      <label style="display:block;font-size:13px;font-weight:600;margin-bottom:6px;">Email (nhận thông tin đơn hàng)</label>
      <input type="email" name="customer_email" placeholder="email@example.com" style="width:100%;padding:11px 12px;border:1px solid var(--pmb-border-strong);font-size:14px;" />
    </div>
    <div>
      <label style="display:block;font-size:13px;font-weight:600;margin-bottom:6px;">Địa chỉ giao đàn &amp; lắp đặt *</label>
      <input type="text" name="shipping_address" required placeholder="Số nhà, đường, phường/xã, quận/huyện, tỉnh/thành phố" style="width:100%;padding:11px 12px;border:1px solid var(--pmb-border-strong);font-size:14px;" />
    </div>
    <h2 style="font-family:var(--font-display);font-size:18px;text-transform:uppercase;margin:8px 0 4px;">2. Phương thức thanh toán (Xử lý thủ công minh bạch)</h2>
    <div style="display:flex;flex-direction:column;gap:10px;font-size:14px;">
      <label style="display:flex;align-items:flex-start;gap:10px;padding:12px;border:1px solid var(--pmb-border);cursor:pointer;">
        <input type="radio" name="payment_method" value="cod" checked style="margin-top:3px;" />
        <span><strong>Thanh toán khi nhận hàng &amp; kiểm định đàn (COD)</strong><br /><span style="font-size:12.5px;color:var(--pmb-muted);">Kỹ thuật viên giao đàn tận nơi, lắp đặt hoàn chỉnh rồi thanh toán.</span></span>
      </label>
      <label style="display:flex;align-items:flex-start;gap:10px;padding:12px;border:1px solid var(--pmb-border);cursor:pointer;">
        <input type="radio" name="payment_method" value="bank_transfer" style="margin-top:3px;" />
        <span><strong>Chuyển khoản ngân hàng (Xác nhận thủ công)</strong><br /><span style="font-size:12.5px;color:var(--pmb-muted);">{html.escape(bank_info)}</span></span>
      </label>
      <label style="display:flex;align-items:flex-start;gap:10px;padding:12px;border:1px solid var(--pmb-border);cursor:pointer;">
        <input type="radio" name="payment_method" value="showroom" style="margin-top:3px;" />
        <span><strong>Thử đàn &amp; thanh toán trực tiếp tại Showroom</strong><br /><span style="font-size:12.5px;color:var(--pmb-muted);">Giữ mẫu đàn tại Showroom để quý khách trực tiếp trải nghiệm âm thanh.</span></span>
      </label>
    </div>
    <div>
      <label style="display:block;font-size:13px;font-weight:600;margin-bottom:6px;">Ghi chú giao hàng / yêu cầu kỹ thuật</label>
      <textarea name="note" rows="3" placeholder="Ví dụ: Giao buổi sáng, nhà ở tầng 2, cần tư vấn thêm phụ kiện..." style="width:100%;padding:11px 12px;border:1px solid var(--pmb-border-strong);font-size:14px;"></textarea>
    </div>
    <input type="hidden" name="promo_code" value="{html.escape(promo_code)}" />
    <div id="pmbCheckoutError" style="color:var(--pmb-burgundy);font-size:13.5px;font-weight:600;"></div>
    <button type="submit" class="pmb-btn pmb-btn--primary pmb-btn--full">Xác nhận đặt hàng ({format_vnd(total_vnd)})</button>
    <p style="font-size:12px;color:var(--pmb-muted);margin:0;">Lưu ý: Hệ thống không thu tiền thẻ tự động online. Đơn hàng được ghi nhận ở trạng thái Chờ xác nhận và tư vấn viên (Hotline {html.escape(hotline)}) sẽ gọi xác nhận trước khi xuất kho.</p>
  </form>
  <aside class="pmb-summary-box">
    <h2 style="font-family:var(--font-display);font-size:17px;text-transform:uppercase;padding-bottom:12px;border-bottom:1px solid var(--pmb-border);margin-bottom:10px;">Đơn hàng ({len(items)} dòng)</h2>
    {summary_rows}
    <div style="display:flex;justify-content:space-between;margin-top:14px;font-size:14px;"><span>Tạm tính</span><strong>{format_vnd(subtotal_vnd)}</strong></div>
    {f'<div style="display:flex;justify-content:space-between;margin-top:8px;font-size:14px;color:var(--pmb-burgundy);"><span>Giảm giá ({html.escape(promo_code)})</span><strong>-{format_vnd(discount_vnd)}</strong></div>' if discount_vnd > 0 else ""}
    <div style="display:flex;justify-content:space-between;align-items:baseline;margin-top:14px;padding-top:14px;border-top:1px solid var(--pmb-border);">
      <span style="font-weight:700;text-transform:uppercase;">Tổng thanh toán</span>
      <strong style="font-family:var(--font-display);font-size:24px;color:var(--pmb-burgundy);">{format_vnd(total_vnd)}</strong>
    </div>
  </aside>
</div>"""

    main_html = f'{render_breadcrumb([("Giỏ hàng", "/cart"), ("Đặt hàng", None)])}<div class="pmb-container">{body_html}</div>'
    return render_page_shell(title="Đặt hàng", main_html=main_html, canonical="/checkout")


# ---------------------------------------------------------------------------
# PAGE 5: BLOG LISTING & BLOG ARTICLE (Shared Layout for ALL 1,308 Articles)
# ---------------------------------------------------------------------------
def render_blog_card(a: dict) -> str:
    a_url = f"/blogs/{html.escape(a['category'])}/{html.escape(a['slug'])}"
    a_title = html.escape(a.get("title") or a["slug"])
    a_exc = html.escape((a.get("excerpt") or "")[:190])
    if len(a.get("excerpt") or "") > 190:
        a_exc += "..."
    imgs = a.get("images") or []
    thumb_raw = imgs[0] if imgs else "/assets/images/no-image.png"
    thumb = html.escape(thumb_raw)
    pub = html.escape(a.get("published_at") or "")
    cat_lbl = html.escape(BLOG_CATEGORY_TITLES.get(a.get("category") or "", a.get("category") or "Tin tức"))
    return f"""
<article class="pmb-blog-card">
  <a class="pmb-blog-card__img" href="{a_url}">
    <img src="{thumb}" alt="{a_title}" width="480" height="300" loading="lazy" />
  </a>
  <div class="pmb-blog-card__body">
    <div class="pmb-blog-card__meta">
      <span class="pmb-blog-card__cat">{cat_lbl}</span>
      {f"<span>{pub}</span>" if pub else ""}
    </div>
    <h3 class="pmb-blog-card__title"><a href="{a_url}">{a_title}</a></h3>
    <p class="pmb-blog-card__excerpt">{a_exc}</p>
  </div>
</article>"""


def render_blog_listing_view(
    category: str,
    articles: list[dict],
    base_path: str,
    page: int = 1,
    heading_override: Optional[str] = None,
    extra_params: Optional[dict] = None,
    search_query_display: str = "",
    prod_match_count: int = 0,
) -> str:
    per_page = 12
    total_count = len(articles)
    total_pages = max(1, math.ceil(total_count / per_page))
    page = max(1, min(page, total_pages))
    sliced = articles[(page - 1) * per_page : page * per_page]

    heading = heading_override or BLOG_CATEGORY_TITLES.get(category, category.replace("-", " ").title())
    cat_tabs = [
        ("all", "Tất cả"),
        ("news", "Tin Tức & Sự Kiện"),
        ("danh-sach-hang-moi-ve", "Hàng Mới Về"),
        ("khuyen-mai", "Khuyến Mãi"),
        ("y-kien-khach-hang", "Ý Kiến Khách Hàng"),
        ("tuyen-dung-1", "Tuyển Dụng"),
    ]
    if search_query_display:
        enc_q = urllib.parse.quote(search_query_display)
        tabs_html = (
            f'<a class="pmb-blog-tab" href="/search?q={enc_q}&type=product">Sản phẩm ({prod_match_count})</a>'
            f'<a class="pmb-blog-tab is-active" href="/search?q={enc_q}&type=article">Bài viết ({total_count})</a>'
        )
    else:
        tabs_html = "".join(
            f'<a class="pmb-blog-tab{" is-active" if c == category else ""}" href="/blogs/{c}">{html.escape(lbl)}</a>'
            for c, lbl in cat_tabs
        )

    cards_html = (
        f'<div class="pmb-blog-grid">{"".join(render_blog_card(a) for a in sliced)}</div>'
        if sliced
        else '<p style="padding:40px 0;color:var(--pmb-muted);">Không tìm thấy bài viết nào.</p>'
    )

    main_html = f"""
{render_breadcrumb([("Tin tức", "/blogs/all"), (heading, None)])}
<section class="pmb-catalog-header">
  <div class="pmb-container">
    <h1 class="pmb-catalog-title">{html.escape(heading)}</h1>
    <div class="pmb-catalog-count">{total_count} bài viết</div>
    <div class="pmb-blog-tabs" style="border-bottom:0;padding-bottom:0;">
      {tabs_html}
    </div>
  </div>
</section>
<section class="pmb-section pmb-section--tight">
  <div class="pmb-container">
    {cards_html}
    {render_pagination(base_path, page, total_pages, extra_params)}
  </div>
</section>
"""
    return render_page_shell(title=heading, main_html=main_html, canonical=base_path, active_nav="tin-tuc")


def render_blog_article_view(blog_rec: dict, body_html: str, related_articles: list[dict]) -> str:
    cat = blog_rec.get("category") or "news"
    cat_title = BLOG_CATEGORY_TITLES.get(cat, cat.replace("-", " ").title())
    title = blog_rec.get("title") or blog_rec.get("slug") or "Bài viết"
    pub = blog_rec.get("published_at") or ""
    author = blog_rec.get("author") or "Piano Miền Bắc"
    excerpt = blog_rec.get("excerpt") or title

    rel_html = "".join(
        f'<a class="pmb-sidebar-article" href="/blogs/{html.escape(r["category"])}/{html.escape(r["slug"])}">'
        f'<div class="pmb-sidebar-article__title">{html.escape(r["title"])}</div>'
        f'<div class="pmb-sidebar-article__date">{html.escape(r.get("published_at") or "")}</div></a>'
        for r in related_articles[:8]
    )

    main_html = f"""
{render_breadcrumb([("Tin tức", "/blogs/all"), (cat_title, f"/blogs/{cat}"), (title, None)])}
<div class="pmb-container">
  <div class="pmb-article-layout">
    <article itemscope itemtype="https://schema.org/Article">
      <header class="pmb-article-header">
        <span class="pmb-section-eyebrow">{html.escape(cat_title)}</span>
        <h1 class="pmb-article-title" itemprop="headline">{html.escape(title)}</h1>
        <div class="pmb-article-meta">
          {f'<span>Ngày đăng: <strong>{html.escape(pub)}</strong></span>' if pub else ""}
          <span>Tác giả: <strong>{html.escape(author)}</strong></span>
        </div>
      </header>
      <div class="pmb-prose" itemprop="articleBody">
        {body_html}
      </div>
    </article>
    <aside class="pmb-sidebar-box" aria-label="Bài viết liên quan">
      <div class="pmb-sidebar-box__title">Bài viết liên quan</div>
      {rel_html}
      <div style="margin-top:18px;padding-top:14px;border-top:1px solid var(--pmb-border);">
        <a href="/collections/dan-piano-co" class="pmb-btn pmb-btn--primary pmb-btn--sm pmb-btn--full">Khám phá Piano Cơ</a>
      </div>
    </aside>
  </div>
</div>
"""
    return render_page_shell(
        title=title,
        main_html=main_html,
        description=excerpt,
        canonical=f"/blogs/{cat}/{blog_rec.get('slug', '')}",
        active_nav="tin-tuc",
    )


# ---------------------------------------------------------------------------
# PAGE 6: STATIC PAGES (/pages/*), COMPARE PAGE, AND ACCOUNT/CHECKOUT NOTICE
# ---------------------------------------------------------------------------
def render_static_page_view(title: str, content_html: str, slug: str) -> str:
    main_html = f"""
{render_breadcrumb([(title, None)])}
<section class="pmb-section pmb-section--tight">
  <div class="pmb-container pmb-container--narrow">
    <header class="pmb-article-header">
      <span class="pmb-section-eyebrow">Piano Miền Bắc</span>
      <h1 class="pmb-article-title">{html.escape(title)}</h1>
    </header>
    <div class="pmb-prose">
      {content_html}
    </div>
  </div>
</section>
"""
    return render_page_shell(title=title, main_html=main_html, canonical=f"/pages/{slug}")


def render_compare_page_view() -> str:
    main_html = f"""
{render_breadcrumb([("So sánh sản phẩm", None)])}
<section class="pmb-section pmb-section--tight">
  <div class="pmb-container">
    <div class="pmb-section-head">
      <div>
        <span class="pmb-section-eyebrow">Đối chiếu thông số thực tế</span>
        <h1 class="pmb-section-title">So Sánh Sản Phẩm</h1>
      </div>
      <div style="display:flex;gap:10px;">
        <a href="/collections/all" class="pmb-btn pmb-btn--outline pmb-btn--sm">+ Thêm sản phẩm</a>
        <button type="button" class="pmb-btn pmb-btn--ghost pmb-btn--sm js-compare-clear">Xóa danh sách</button>
      </div>
    </div>
    <div id="pmbCompareTableContainer"></div>
  </div>
</section>
"""
    return render_page_shell(title="So sánh sản phẩm", main_html=main_html, canonical="/pages/so-sanh")


def render_contact_page_view() -> str:
    cstore, settings, _th = _cms_ctx()
    biz_name = str(settings.get("business_name") or "Piano Miền Bắc")
    hotline = str(settings.get("hotline") or "0985 982 949")
    hotline_tel = _clean_tel(hotline)
    whotline = str(settings.get("warranty_hotline") or "").strip()
    email = str(settings.get("email") or "pianomienbac@gmail.com")
    main_addr = str(settings.get("address") or "").strip()
    owner_name = str(settings.get("owner_name") or "").strip()
    owner_role = str(settings.get("owner_role") or "Chủ sở hữu").strip()
    owner_phone = str(settings.get("owner_phone") or "").strip()
    tax_code = str(settings.get("tax_code") or "").strip()
    fb_url = str(settings.get("facebook_url") or "").strip()
    msg_url = str(settings.get("messenger_url") or "").strip()
    zalo = str(settings.get("zalo_url") or f"https://zalo.me/{hotline_tel}")
    srs = cstore.showrooms if (cstore and cstore.showrooms) else []
    sr_cards = "".join(
        f'<div class="pmb-showroom-card"><div><span class="pmb-showroom-card__label">{html.escape(sr["name"])}</span>'
        f'<div class="pmb-showroom-card__addr">{html.escape(sr["address"])}</div></div>'
        f'<div class="pmb-showroom-card__meta">Hotline: <a href="tel:{html.escape(_clean_tel(sr.get("hotline") or hotline))}" style="color:var(--pmb-burgundy);font-weight:600;">{html.escape(sr.get("hotline") or hotline)}</a>'
        f'{f" &middot; <a href={chr(34)}{html.escape(sr[chr(109)+chr(97)+chr(112)+chr(95)+chr(117)+chr(114)+chr(108)])}{chr(34)} target=_blank rel=noopener style=text-decoration:underline;>Xem bản đồ</a>" if sr.get("map_url") else ""}</div></div>'
        for sr in srs
    )
    info_lines = [f'<div><strong>Đơn vị:</strong> {html.escape(biz_name)}</div>']
    if owner_name:
        op = f' &middot; SĐT: <a href="tel:{html.escape(_clean_tel(owner_phone))}" style="color:var(--pmb-burgundy);font-weight:600;">{html.escape(owner_phone)}</a>' if owner_phone else ""
        info_lines.append(f'<div><strong>{html.escape(owner_role)}:</strong> {html.escape(owner_name)}{op}</div>')
    elif owner_phone:
        info_lines.append(f'<div><strong>SĐT liên hệ:</strong> <a href="tel:{html.escape(_clean_tel(owner_phone))}" style="color:var(--pmb-burgundy);font-weight:600;">{html.escape(owner_phone)}</a></div>')
    if main_addr:
        info_lines.append(f'<div><strong>Trụ sở chính:</strong> {html.escape(main_addr)}</div>')
    if tax_code:
        info_lines.append(f'<div><strong>MST / ĐKKD:</strong> {html.escape(tax_code)}</div>')
    info_lines.append(
        f'<div><strong>Hotline tư vấn:</strong> <a href="tel:{html.escape(hotline_tel)}" style="color:var(--pmb-burgundy);font-weight:600;">{html.escape(hotline)}</a>'
        f'{f" &middot; <strong>Bảo hành:</strong> <a href={chr(34)}tel:{html.escape(_clean_tel(whotline))}{chr(34)}>{html.escape(whotline)}</a>" if whotline else ""}</div>'
    )
    info_box_html = f'<div class="pmb-summary-box" style="margin-bottom:28px;line-height:1.8;font-size:14px;">{"".join(info_lines)}</div>'
    main_html = f"""
{render_breadcrumb([("Hệ thống Showroom & Liên hệ", None)])}
<section class="pmb-section pmb-section--tight">
  <div class="pmb-container">
    <header class="pmb-article-header">
      <span class="pmb-section-eyebrow">{html.escape(biz_name)}</span>
      <h1 class="pmb-article-title">Hệ Thống Showroom &amp; Đăng Ký Tư Vấn</h1>
    </header>
    {info_box_html}
    <div class="pmb-showrooms-grid" style="margin-bottom:36px;">{sr_cards}</div>
    <div class="pmb-summary-box" style="max-width:780px;">
      <h2 style="font-family:var(--font-display);font-size:20px;text-transform:uppercase;margin-bottom:10px;">Gửi yêu cầu tư vấn &amp; hẹn thử đàn</h2>
      <p style="font-size:14px;color:var(--pmb-muted);line-height:1.6;margin-bottom:18px;">
        Để lại thông tin dưới đây — yêu cầu của quý khách sẽ được chuyển trực tiếp đến bộ phận tư vấn {html.escape(biz_name)} ({html.escape(str(settings.get("hours") or "8h00 – 21h00"))}).
      </p>
      <form id="pmbContactForm" style="display:flex;flex-direction:column;gap:12px;margin-bottom:20px;">
        <div style="display:grid;grid-template-columns:1fr 1fr;gap:12px;">
          <input type="text" name="full_name" required placeholder="Họ và tên *" style="padding:10px 12px;border:1px solid var(--pmb-border-strong);font-size:14px;" />
          <input type="tel" name="phone" required placeholder="Số điện thoại *" style="padding:10px 12px;border:1px solid var(--pmb-border-strong);font-size:14px;" />
        </div>
        <input type="email" name="email" placeholder="Email (không bắt buộc)" style="padding:10px 12px;border:1px solid var(--pmb-border-strong);font-size:14px;" />
        <input type="text" name="subject" placeholder="Chủ đề (ví dụ: Tư vấn mua đàn Piano Yamaha U3H)" style="padding:10px 12px;border:1px solid var(--pmb-border-strong);font-size:14px;" />
        <textarea name="message" rows="4" required placeholder="Nội dung yêu cầu, ngân sách dự kiến hoặc lịch ghé showroom..." style="padding:10px 12px;border:1px solid var(--pmb-border-strong);font-size:14px;"></textarea>
        <div id="pmbContactStatus" style="font-size:13.5px;font-weight:600;"></div>
        <button type="submit" class="pmb-btn pmb-btn--primary">Gửi yêu cầu tư vấn</button>
      </form>
      <div style="display:flex;flex-wrap:wrap;gap:10px;padding-top:16px;border-top:1px solid var(--pmb-border);">
        <a href="tel:{html.escape(hotline_tel)}" class="pmb-btn pmb-btn--dark pmb-btn--sm">Gọi Hotline: {html.escape(hotline)}</a>
        {f'<a href="{html.escape(fb_url)}" target="_blank" rel="noopener noreferrer" class="pmb-btn pmb-btn--outline pmb-btn--sm">Facebook</a>' if fb_url else ""}
        {f'<a href="{html.escape(msg_url)}" target="_blank" rel="noopener noreferrer" class="pmb-btn pmb-btn--outline pmb-btn--sm">Chat Messenger</a>' if msg_url else ""}
        <a href="{html.escape(zalo)}" target="_blank" rel="noopener noreferrer" class="pmb-btn pmb-btn--outline pmb-btn--sm">Nhắn tin Zalo</a>
        <a href="mailto:{html.escape(email)}" class="pmb-btn pmb-btn--ghost pmb-btn--sm">Email: {html.escape(email)}</a>
      </div>
    </div>
  </div>
</section>
"""
    return render_page_shell(title="Hệ thống Showroom & Liên hệ", main_html=main_html, canonical="/pages/lienhe")


def render_unimplemented_notice_view(page_title: str, feature_name: str, canonical: str) -> str:
    _cs, settings, _th = _cms_ctx()
    biz_name = str(settings.get("business_name") or "Piano Miền Bắc")
    hotline = str(settings.get("hotline") or "0985 982 949")
    main_html = f"""
{render_breadcrumb([(page_title, None)])}
<section class="pmb-section">
  <div class="pmb-container pmb-container--narrow">
    <div class="pmb-summary-box" style="padding:36px;">
      <span class="pmb-section-eyebrow">Trạng thái chức năng backend</span>
      <h1 style="font-family:var(--font-display);font-size:28px;font-weight:700;margin:8px 0 14px;">{html.escape(page_title)}</h1>
      <p style="font-size:15px;color:var(--pmb-muted);line-height:1.7;margin-bottom:20px;">
        Chức năng <strong>{html.escape(feature_name)}</strong> chưa được triển khai backend xác thực / xử lý đơn hàng thực tế trong phiên bản máy chủ nội bộ hiện tại. Website không thu thập thông tin đăng nhập giả lập hoặc tạo đơn hàng thanh toán giả.
      </p>
      <p style="font-size:15px;color:var(--pmb-text);line-height:1.7;margin-bottom:24px;">
        Quý khách có thể xem hướng dẫn mua hàng &amp; thanh toán chính thức hoặc liên hệ trực tiếp hệ thống Showroom {html.escape(biz_name)} qua Hotline <strong>{html.escape(hotline)}</strong>.
      </p>
      <div style="display:flex;flex-wrap:wrap;gap:12px;">
        <a href="/pages/mua-hang-va-thanh-toan" class="pmb-btn pmb-btn--primary">Hướng dẫn mua hàng &amp; thanh toán</a>
        <a href="/cart" class="pmb-btn pmb-btn--dark">Quay lại giỏ hàng</a>
        <a href="/pages/lienhe" class="pmb-btn pmb-btn--outline">Hệ thống Showroom</a>
      </div>
    </div>
  </div>
</section>
"""
    return render_page_shell(title=page_title, main_html=main_html, canonical=canonical)
