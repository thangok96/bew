import html
import json
import math
import pathlib
import re
import unicodedata
import urllib.parse
import uuid
from typing import Optional

import uvicorn
from bs4 import BeautifulSoup, Comment, Doctype, NavigableString
from fastapi import FastAPI, Form, HTTPException, Query, Request
from fastapi.responses import FileResponse, HTMLResponse, JSONResponse, PlainTextResponse, RedirectResponse
from fastapi.staticfiles import StaticFiles

ROOT = pathlib.Path(__file__).resolve().parent
FRONTEND_DIR = ROOT / "frontend"
ASSETS_DIR = FRONTEND_DIR / "assets"
PAGES_DIR = FRONTEND_DIR / "pages"
BLOGS_HTML_DIR = FRONTEND_DIR / "blogs"
TEMPLATES_DIR = FRONTEND_DIR / "templates"
DATA_DIR = ROOT / "data"
MEDIA_DIR = ROOT / "media"

app = FastAPI(title="Piano Miền Bắc - Local Web Server")

# Mount /assets and /media
app.mount("/assets", StaticFiles(directory=str(ASSETS_DIR)), name="assets")
if MEDIA_DIR.exists():
    app.mount("/media", StaticFiles(directory=str(MEDIA_DIR)), name="media")


# ---------------------------------------------------------------------------
# Helpers: Vietnamese normalization, Brand sync, Price & HTML formatting
# ---------------------------------------------------------------------------
URL_TOKEN_RE = re.compile(
    r"(https?://(?:(?!Piano\s+Hà\s+Nội|PIANO\s+HÀ\s+NỘI|piano\s+hà\s+nội|Piano\s+hà\s+nội|piano\s+Hà\s+Nội)\S)+)",
    flags=re.I,
)
RE_UPPER_BRAND = re.compile(r"PIANO\s+HÀ\s+NỘI")
RE_TITLE_BRAND = re.compile(r"Piano\s+Hà\s+Nội|Piano\s+hà\s+nội|piano\s+Hà\s+Nội")
RE_LOWER_BRAND = re.compile(r"piano\s+hà\s+nội")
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


def norm_key(text: str) -> str:
    s = strip_accents(text).lower()
    return re.sub(r"[^a-z0-9]+", " ", s).strip()


def slugify_vi(text: str) -> str:
    s = strip_accents(text).lower()
    return re.sub(r"[^a-z0-9]+", "-", s).strip("-")


def rebrand_text(text: str) -> str:
    if not text:
        return text

    def _sub(seg: str) -> str:
        nfc = unicodedata.normalize("NFC", seg)
        if "hà" not in nfc.lower() and "nội" not in nfc.lower():
            return seg
        nfc = RE_UPPER_BRAND.sub("PIANO MIỀN BẮC", nfc)
        nfc = RE_TITLE_BRAND.sub("Piano Miền Bắc", nfc)
        nfc = RE_LOWER_BRAND.sub("Piano Miền Bắc", nfc)
        return nfc

    parts = URL_TOKEN_RE.split(text)
    return "".join(p if idx % 2 == 1 else _sub(p) for idx, p in enumerate(parts))


def parse_price_vnd(val) -> int:
    if val is None:
        return 0
    try:
        return int(round(float(val)))
    except (ValueError, TypeError):
        return 0


def format_vnd(amount: int) -> str:
    if amount <= 0:
        return "Liên hệ"
    return f"{amount:,}₫"


def normalize_root_paths(raw_html: str) -> str:
    """Ensure relative ../assets, ../pages, ../index.html work from any URL depth and stub trackers."""
    s = raw_html
    s = s.replace("http:../assets/", "/assets/")
    s = s.replace("../assets/", "/assets/")
    s = re.sub(r"""(['"])assets/""", r"\1/assets/", s)
    s = s.replace("../index.html", "/")
    s = re.sub(r"""href=(['"])index\.html\1""", r"href=\1/\1", s)
    s = s.replace("../pages/", "/pages/")
    s = re.sub(r"""(['"])pages/([a-zA-Z0-9_-]+)\.html\1""", r"\1/pages/\2\1", s)
    s = re.sub(r"""href=(['"])/pages/([a-zA-Z0-9_-]+)\.html\1""", r"href=\1/pages/\2\1", s)
    # Fix product.html stylerender mistakenly including elevatezoom JS as CSS stylesheet
    s = s.replace(',"/assets/js/jquery.elevatezoom.min.js"]', "]")
    s = s.replace(",'/assets/js/jquery.elevatezoom.min.js']", "]")
    # Rewrite internal absolute links on anchors
    s = re.sub(
        r"""href=(['"])https?://(?:www\.)?(?:pianohanoi\.com|pianohanoi-1\.myharavan\.com)(/[^'"]*)\1""",
        r"href=\1\2\1",
        s,
        flags=re.I,
    )
    # Inject safe gtag/fbq stub once inside <head>
    if "window.gtag=window.gtag" not in s:
        s = re.sub(
            r"(<head[^>]*>)",
            r"\1<script>window.gtag=window.gtag||function(){};window.fbq=window.fbq||function(){};</script>",
            s,
            count=1,
            flags=re.I,
        )
    return s


# ---------------------------------------------------------------------------
# Data Store (Loaded & Indexed in Memory at Startup)
# ---------------------------------------------------------------------------
class DataStore:
    def __init__(self):
        self.image_map: dict[str, str] = {}
        self.stem_image_map: dict[str, str] = {}
        self.assets_image_map: dict[str, str] = {}
        self.collections: list[dict] = []
        self.collections_by_handle: dict[str, dict] = {}
        self.collections_by_id: dict[int, dict] = {}
        self.products: list[dict] = []
        self.products_by_handle: dict[str, dict] = {}
        self.products_by_id: dict[int, dict] = {}
        self.variants_by_id: dict[int, tuple[dict, dict]] = {}
        self.blogs: list[dict] = []
        self.blogs_by_slug: dict[str, dict] = {}
        self.blogs_by_cat_slug: dict[tuple[str, str], dict] = {}
        self.blogs_by_category: dict[str, list[dict]] = {}
        self.pages: list[dict] = []
        self.pages_by_slug: dict[str, dict] = {}

        # Pre-parsed HTML layout shells
        self.homepage_html: str = ""
        self.collection_shell_before: str = ""
        self.collection_shell_after: str = ""
        self.product_shell_before: str = ""
        self.product_shell_after: str = ""
        self.blog_shell_before: str = ""
        self.blog_shell_after: str = ""

        # In-memory shopping carts keyed by session cookie
        self.carts: dict[str, dict[int, int]] = {}

    def load(self):
        # 1. Local asset images & downloaded product image mapping
        for p in (ASSETS_DIR / "images").glob("*"):
            if p.is_file():
                self.assets_image_map[p.name.lower()] = f"/assets/images/{p.name}"
                for prefix in ("cdn_", "file_", "product_"):
                    if p.name.lower().startswith(prefix):
                        self.assets_image_map.setdefault(
                            p.name[len(prefix):].lower(), f"/assets/images/{p.name}"
                        )

        img_map_file = DATA_DIR / "products_local_images.json"
        if img_map_file.exists():
            raw_map = json.loads(img_map_file.read_text(encoding="utf-8"))
            for orig_url, rel_path in raw_map.items():
                web_path = "/" + rel_path.lstrip("/")
                self.image_map[orig_url] = web_path
                fname = pathlib.PurePosixPath(urllib.parse.unquote(urllib.parse.urlparse(orig_url).path)).name
                if fname:
                    self.stem_image_map.setdefault(fname.lower(), web_path)
                    base_fname = HARAVAN_SIZE_SUFFIX_RE.sub("", fname).lower()
                    self.stem_image_map.setdefault(base_fname, web_path)

        # 2. Collections
        cols_file = DATA_DIR / "collections.json"
        if cols_file.exists():
            self.collections = json.loads(cols_file.read_text(encoding="utf-8"))
            for c in self.collections:
                c["title"] = rebrand_text(c.get("title") or "")
                c["description"] = rebrand_text(c.get("description") or "")
                self.collections_by_handle[c["handle"]] = c
                if c.get("id") is not None:
                    self.collections_by_id[int(c["id"])] = c

        # 3. Products
        prods_file = DATA_DIR / "products.json"
        if prods_file.exists():
            raw_prods = json.loads(prods_file.read_text(encoding="utf-8"))
            for idx, p in enumerate(raw_prods):
                p["_order"] = idx
                p["title"] = rebrand_text(p.get("title") or "")
                v0 = (p.get("variants") or [{}])[0]
                p["_price_vnd"] = parse_price_vnd(v0.get("price"))
                p["_compare_vnd"] = parse_price_vnd(v0.get("compare_at_price"))
                p["_sku"] = (v0.get("sku") or "").strip()

                # Resolve local images
                local_imgs = []
                seen_li = set()
                img_obj = p.get("image")
                if isinstance(img_obj, dict) and img_obj.get("src"):
                    loc = self.resolve_image_url(img_obj["src"], p.get("handle"))
                    local_imgs.append(loc)
                    seen_li.add(loc)
                elif isinstance(img_obj, str) and img_obj:
                    loc = self.resolve_image_url(img_obj, p.get("handle"))
                    local_imgs.append(loc)
                    seen_li.add(loc)

                for im in p.get("images") or []:
                    src = im.get("src") if isinstance(im, dict) else im
                    if src:
                        loc = self.resolve_image_url(src, p.get("handle"))
                        if loc not in seen_li:
                            local_imgs.append(loc)
                            seen_li.add(loc)

                if not local_imgs:
                    local_imgs = ["/assets/images/no-image.png"]
                p["_local_images"] = local_imgs
                p["_featured_image"] = local_imgs[0]

                # Precompute normalized search text
                tags_raw = p.get("tags")
                if isinstance(tags_raw, list):
                    tags_list = [str(t) for t in tags_raw]
                elif isinstance(tags_raw, str) and tags_raw:
                    tags_list = [t.strip() for t in tags_raw.split(",") if t.strip()]
                else:
                    tags_list = []
                p["_tags_list"] = tags_list
                p["_video_url"] = ""
                for t in tags_list:
                    if t.lower().startswith("video_http"):
                        p["_video_url"] = t[len("video_"):].strip()
                        break

                p["_norm_title"] = norm_key(p["title"])
                p["_norm_handle"] = norm_key(p.get("handle") or "")
                p["_norm_vendor"] = norm_key(p.get("vendor") or "")
                p["_norm_type"] = norm_key(p.get("product_type") or "")
                p["_norm_tags"] = norm_key(" ".join(tags_list))
                p["_norm_all"] = " ".join(
                    [p["_norm_title"], p["_norm_handle"], p["_norm_vendor"], p["_norm_type"], p["_norm_tags"], p["_sku"].lower()]
                )

                self.products.append(p)
                if p.get("handle"):
                    self.products_by_handle[p["handle"]] = p
                if p.get("id") is not None:
                    self.products_by_id[int(p["id"])] = p
                for v in p.get("variants") or []:
                    if v.get("id") is not None:
                        self.variants_by_id[int(v["id"])] = (p, v)

        # 4. Blogs
        blogs_file = DATA_DIR / "blogs.json"
        if blogs_file.exists():
            self.blogs = json.loads(blogs_file.read_text(encoding="utf-8"))
            seen_slugs = set()
            for b in self.blogs:
                slug = b.get("slug") or ""
                cat = b.get("category") or "news"
                if slug not in seen_slugs:
                    seen_slugs.add(slug)
                    b["_html_file"] = f"{slug}.html"
                    self.blogs_by_slug[slug] = b
                else:
                    b["_html_file"] = f"{cat}-{slug}.html"
                self.blogs_by_cat_slug[(cat, slug)] = b
                self.blogs_by_category.setdefault(cat, []).append(b)
                b["_norm_title"] = norm_key(b.get("title") or "")
                b["_norm_excerpt"] = norm_key(b.get("excerpt") or "")

        # 5. Static Pages
        pages_file = DATA_DIR / "pages.json"
        if pages_file.exists():
            self.pages = json.loads(pages_file.read_text(encoding="utf-8"))
            for pg in self.pages:
                self.pages_by_slug[pg["slug"]] = pg

        # 6. Prepare Layout Shells
        self._prepare_shells()

    def resolve_image_url(self, src: str, handle: Optional[str] = None) -> str:
        if not src:
            return "/assets/images/no-image.png"
        s = src.strip()
        if s in self.image_map:
            return self.image_map[s]
        if s.startswith("//") and ("https:" + s) in self.image_map:
            return self.image_map["https:" + s]
        if s.startswith("http://") and ("https://" + s[7:]) in self.image_map:
            return self.image_map["https://" + s[7:]]

        u_parse = ("https:" + s) if s.startswith("//") else s
        fname = pathlib.PurePosixPath(urllib.parse.unquote(urllib.parse.urlparse(u_parse).path)).name
        if fname:
            if handle:
                cand = MEDIA_DIR / "products" / handle / fname
                if cand.exists() and cand.stat().st_size > 0:
                    return f"/media/products/{handle}/{fname}"
                base_fname = HARAVAN_SIZE_SUFFIX_RE.sub("", fname)
                cand2 = MEDIA_DIR / "products" / handle / base_fname
                if cand2.exists() and cand2.stat().st_size > 0:
                    return f"/media/products/{handle}/{base_fname}"
            low = fname.lower()
            if low in self.stem_image_map:
                return self.stem_image_map[low]
            base_low = HARAVAN_SIZE_SUFFIX_RE.sub("", fname).lower()
            if base_low in self.stem_image_map:
                return self.stem_image_map[base_low]
            if low in self.assets_image_map:
                return self.assets_image_map[low]
            if base_low in self.assets_image_map:
                return self.assets_image_map[base_low]

        if s.startswith("//"):
            return "https:" + s
        if s.startswith("http://") and "hstatic.net/" in s:
            return "https://" + s[7:]
        if s.startswith("../assets/"):
            return "/assets/" + s[len("../assets/"):]
        if s.startswith("assets/"):
            return "/" + s
        return s

    def clean_rich_html(self, raw_html: str, handle: Optional[str] = None) -> str:
        if not raw_html:
            return ""
        # Strip leading stray closing tags produced by splitting inside <p>...####...</p>
        trimmed = re.sub(r"^(?:\s*</(?:p|div|span|br)>\s*)+", "", raw_html, flags=re.I)
        soup = BeautifulSoup(f'<div id="__pmb_root__">{trimmed}</div>', "lxml")
        root_div = soup.find("div", id="__pmb_root__") or soup.body or soup
        for sc in list(root_div.find_all("script")):
            sc.decompose()
        for img in root_div.find_all("img"):
            for attr in ("src", "data-src"):
                if img.get(attr):
                    img[attr] = self.resolve_image_url(img[attr], handle)
        for ifr in root_div.find_all("iframe"):
            if ifr.get("data-src") and not ifr.get("src"):
                ifr["src"] = ifr["data-src"]
            if ifr.get("src") and ifr["src"].startswith("//"):
                ifr["src"] = "https:" + ifr["src"]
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
        for node in list(root_div.descendants):
            if isinstance(node, (Comment, Doctype)):
                continue
            if isinstance(node, NavigableString):
                old = str(node)
                new = rebrand_text(old)
                if new != old:
                    node.replace_with(new)
        return "".join(str(c) for c in root_div.contents).strip()

    def _prepare_shells(self):
        # Homepage
        idx_raw = (FRONTEND_DIR / "index.html").read_text(encoding="utf-8")
        idx_norm = normalize_root_paths(idx_raw)
        # Upgrade homepage product thumbnails to downloaded high-res /media/products/... where matched
        def _upgrade_home_asset(m):
            quote, fname = m.group(1), m.group(2)
            full_asset = ASSETS_DIR / "images" / fname
            if full_asset.exists():
                return f"{quote}/assets/images/{fname}{quote}"
            stripped = re.sub(r"^(?:cdn_|file_|product_)", "", fname)
            base_low = HARAVAN_SIZE_SUFFIX_RE.sub("", stripped).lower()
            if base_low in self.stem_image_map:
                return f"{quote}{self.stem_image_map[base_low]}{quote}"
            return f"{quote}/assets/images/no-image.png{quote}"

        self.homepage_html = re.sub(
            r"""(['"])/assets/images/([^'"]+)\1""",
            _upgrade_home_asset,
            idx_norm,
        )

        # Collection shell: split around <div class="collection-content-wrapper"> ... </div> (before left sidebar)
        col_raw = normalize_root_paths((TEMPLATES_DIR / "collection.html").read_text(encoding="utf-8"))
        marker_col_start = '<div class="collection-content-wrapper">'
        marker_col_end = '<div class="grid__item large--one-fifth medium--one-whole small--one-whole pd-left10">'
        i1 = col_raw.find(marker_col_start)
        i2 = col_raw.find(marker_col_end, i1)
        # Keep closing </div> of large--four-fifths right before large--one-fifth
        i2_close = col_raw.rfind("</div>", i1, i2)
        self.collection_shell_before = col_raw[:i1]
        self.collection_shell_after = col_raw[i2_close:]

        # Product shell: split around <main class="main-content" role="main"> ... </main>
        prod_raw = normalize_root_paths((TEMPLATES_DIR / "product.html").read_text(encoding="utf-8"))
        # Remove leftover inline gtag('event', 'page_view', ...) snippet in product.html head if present
        prod_raw = re.sub(r"<script>\s*gtag\('event'.*?</script>", "", prod_raw, flags=re.S)
        mp1 = prod_raw.find('<main class="main-content"')
        mp2 = prod_raw.find("</main>", mp1) + len("</main>")
        self.product_shell_before = prod_raw[:mp1]
        self.product_shell_after = prod_raw[mp2:]

        # Blog shell: split around <main class="main-content" role="main"> ... </main>
        blog_raw = normalize_root_paths((TEMPLATES_DIR / "blog.html").read_text(encoding="utf-8"))
        mb1 = blog_raw.find('<main class="main-content"')
        mb2 = blog_raw.find("</main>", mb1) + len("</main>")
        self.blog_shell_before = blog_raw[:mb1]
        self.blog_shell_after = blog_raw[mb2:]


store = DataStore()
store.load()


# ---------------------------------------------------------------------------
# Smart Collection & Filter Engine
# ---------------------------------------------------------------------------
JAPAN_PIANO_VENDORS = {
    "yamaha", "kawai", "apollo", "atlas", "diapason", "victor", "earl windsor", "eral windsor",
    "miki", "tokai", "flora", "emperor", "kaiser", "rosen stein", "ballindamm", "barock",
    "belton", "bernstein", "brother", "ester", "fukuyama", "horugel", "kreutzer", "kruspe",
    "lorenz", "marchen", "meister", "pruthner", "richmond", "rubinstein", "schwechten",
    "schwester", "steinbach", "steinrich", "tonica", "wagner", "wellington",
}
KOREA_PIANO_VENDORS = {"samick", "youngchang", "young chang", "sojin", "daewoo", "hyundai", "royale", "weber"}


def get_products_for_collection(handle: str) -> list[dict]:
    h = handle.lower().strip()
    prods = store.products
    if h in ("all", "frontpage"):
        return list(prods)
    if h in ("hot-products", "san-pham-hot", "dan-piano-dien-moi-ban-chay"):
        if "piano-dien" in h:
            cand = [p for p in prods if p["_norm_type"] == "dan piano dien" and "new" in p["_norm_all"]]
            return cand[:24] if cand else prods[:24]
        return [p for p in prods if p["_price_vnd"] > 0][:24]
    if h == "onsale":
        return [p for p in prods if p["_compare_vnd"] > p["_price_vnd"] > 0]

    # Major Piano categories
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

    # Upright Piano subcollections
    if h.startswith("upright-piano-"):
        sub = h[len("upright-piano-"):]
        ups = [p for p in prods if p["_norm_type"] in ("upright piano", "dan upright piano")]
        if sub == "japan":
            return [p for p in ups if p["_norm_vendor"] in JAPAN_PIANO_VENDORS]
        if sub == "korean":
            return [p for p in ups if p["_norm_vendor"] in KOREA_PIANO_VENDORS]
        if sub == "thuong-hieu-khac":
            main_v = {"yamaha", "kawai", "samick", "youngchang", "young chang", "apollo", "atlas", "diapason", "victor"}
            return [p for p in ups if p["_norm_vendor"] not in main_v]
        v_key = sub.replace("-", " ")
        return [p for p in ups if v_key in p["_norm_vendor"] or v_key in p["_norm_title"]]

    # Grand Piano subcollections
    if h.startswith("grand-piano-"):
        sub = h[len("grand-piano-"):]
        grands = [p for p in prods if p["_norm_type"] in ("grand piano", "dan grand piano")]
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

    # Digital Piano subcollections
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

    # Yamaha Series shortcuts (yamaha-clp, yamaha-ydp, yamaha-p, yamaha-u1/u2/u3/w)
    if h.startswith("yamaha-"):
        ser = h[len("yamaha-"):].replace("-", " ")
        return [
            p for p in prods
            if "yamaha" in p["_norm_vendor"]
            and (f" {ser}" in f" {p['_norm_title']}" or f"{ser}" in p["_norm_handle"].split())
        ]

    # Guitars, Organs, Drums, Winds, Amps, Accessories
    if h == "dan-guitar":
        return [p for p in prods if "guitar" in p["_norm_type"] and "amply" not in p["_norm_type"] and "day" not in p["_norm_type"] and "phu kien" not in p["_norm_type"]]
    if h.startswith("guitar-"):
        sub = h[len("guitar-"):].replace("-", " ")
        guitars = [p for p in prods if "guitar" in p["_norm_all"] and "amply" not in p["_norm_type"]]
        if sub == "cho nguoi moi":
            return [p for p in guitars if 0 < p["_price_vnd"] <= 3500000][:40] or guitars[:38]
        if sub == "secondhand":
            return [p for p in guitars if any(k in p["_norm_all"] for k in ("cu", "secondhand", "nhat", "japan"))][:40] or guitars[:38]
        return [p for p in guitars if sub in p["_norm_all"]]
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
        acc_types = {"ghe dan piano", "khan phu", "ong say dan", "may dap nhip", "thuy luc", "bluetooth midi", "tai nghe", "chan dan organ", "bao dan organ", "day dan guitar", "amply guitar acoustic", "amply guitar dien", "amply guitar bass", "amply trong dien", "effects", "multi effects", "integrated effects", "khac"}
        accs = [p for p in prods if p["_norm_type"] in acc_types or "phu kien" in p["_norm_all"]]
        if "guitar" in h:
            return [p for p in accs if "guitar" in p["_norm_all"] or "day" in p["_norm_type"] or "capo" in p["_norm_all"]]
        if "piano" in h or "organ" in h:
            return [p for p in accs if any(k in p["_norm_all"] for k in ("piano", "organ", "ghe", "khan", "ong say", "thuy luc", "midi", "dap nhip"))]
        return accs
    if h == "nhac-cu-khac":
        return [p for p in prods if p["_norm_type"] not in ("upright piano", "grand piano", "dan piano dien")]

    # Generic fallback matching collection title / handle tokens
    col = store.collections_by_handle.get(handle)
    query_norm = norm_key(col["title"] if col else handle.replace("-", " "))
    exact_type = [p for p in prods if p["_norm_type"] == query_norm]
    if exact_type:
        return exact_type
    tokens = [t for t in query_norm.split() if len(t) > 1 and t not in ("dan", "moi")]
    if not tokens:
        return list(prods)
    return [p for p in prods if all(t in p["_norm_all"] for t in tokens)]


def sort_products(items: list[dict], sort_by: str) -> list[dict]:
    sb = (sort_by or "created-descending").lower()
    if sb == "title-ascending":
        return sorted(items, key=lambda p: p["title"].lower())
    if sb == "title-descending":
        return sorted(items, key=lambda p: p["title"].lower(), reverse=True)
    if sb == "price-ascending":
        # Put priced items first ascending, then "Liên hệ" (0) at the end
        return sorted(items, key=lambda p: (p["_price_vnd"] <= 0, p["_price_vnd"]))
    if sb == "price-descending":
        return sorted(items, key=lambda p: p["_price_vnd"], reverse=True)
    if sb == "created-ascending":
        return sorted(items, key=lambda p: p.get("created_at") or "")
    # Default: created-descending / manual / best-selling preserve newest catalog order
    return list(items)


# ---------------------------------------------------------------------------
# HTML Component Renderers (Matching Suplo Theme Markup 1:1)
# ---------------------------------------------------------------------------
def extract_short_promo(body_html: str) -> str:
    if not body_html:
        return ""
    first_part = body_html.split("####")[0]
    cleaned = store.clean_rich_html(first_part)
    # Limit length for hover card
    soup = BeautifulSoup(cleaned, "lxml")
    ps = soup.find_all(["p", "li"])[:5]
    if ps:
        return "".join(str(x) for x in ps)
    txt = soup.get_text(" ", strip=True)[:220]
    return f"<p>{html.escape(txt)}</p>" if txt else ""


def render_product_card(p: dict, grid_cls: str = "grid__item large--one-quarter medium--one-quarter small--one-half pd-left0") -> str:
    handle = html.escape(p.get("handle") or "")
    title = html.escape(p.get("title") or "")
    pid = p.get("id") or ""
    img = html.escape(p["_featured_image"])
    price_str = format_vnd(p["_price_vnd"])
    compare_html = ""
    sale_badge = ""
    if p["_compare_vnd"] > p["_price_vnd"] > 0:
        compare_html = f'<span class="original-price"><s>{format_vnd(p["_compare_vnd"])}</s></span>'
        pct = int(round((p["_compare_vnd"] - p["_price_vnd"]) * 100.0 / p["_compare_vnd"]))
        if pct > 0:
            sale_badge = f'<div class="tag-saleoff text-center"><span>-{pct}%</span></div>'

    demo_html = ""
    if p.get("_video_url"):
        vurl = html.escape(p["_video_url"])
        demo_html = f'<div class="product_demo"><a data-fancybox="" href="{vurl}">Demo</a></div>'

    promo_html = extract_short_promo(p.get("body_html") or "")
    return f"""
<div class="{grid_cls}">
  <div class="product-item">
    <div class="product-img">
      <a href="/products/{handle}">
        <img id="{pid}" class="lazyload dt-width-100" width="266" height="266" src="{img}" data-src="{img}" alt="{title}" />
      </a>
      {sale_badge}
    </div>
    <div class="product-item-info">
      <div class="product-title">
        <a href="/products/{handle}">{title}</a>
      </div>
      <div class="product-price clearfix">
        <span class="current-price">{price_str}</span>
        {compare_html}
      </div>
    </div>
    <div class="product-info-hover medium-down--hide">
      <div class="pih-top">
        <p class="title">{title}</p>
        <p class="price">{price_str}</p>
      </div>
      <div class="pih-center">{promo_html}</div>
      <div class="pih-actions text-right">
        {demo_html}
        <div class="product_compare">
          <a href="javascript:void(0)" class="btn-compare" data-url="/products/{handle}" data-id="{pid}" data-title="{title}" data-image="{img}" data-tooltip="So sánh">So sánh</a>
        </div>
      </div>
    </div>
  </div>
</div>"""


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
        nodes.append(
            f'<span class="prevPage"><a href="{html.escape(page_url(page - 1))}"><i class="fa fa-angle-double-left" aria-hidden="true"></i></a></span>'
        )

    window = sorted(set([1, total_pages] + list(range(max(1, page - 2), min(total_pages, page + 2) + 1))))
    prev_p = 0
    for pnum in window:
        if prev_p and pnum - prev_p > 1:
            nodes.append('<span class="page page-node">&hellip;</span>')
        if pnum == page:
            nodes.append(f'<span class="page page-node current">{pnum}</span>')
        else:
            nodes.append(f'<span class="page"><a class="page-node" href="{html.escape(page_url(pnum))}">{pnum}</a></span>')
        prev_p = pnum

    if page < total_pages:
        nodes.append(
            f'<span class="nextPage"><a href="{html.escape(page_url(page + 1))}"><i class="fa fa-angle-double-right" aria-hidden="true"></i></a></span>'
        )

    return f"""
<div class="pagination not-filter">
  <div id="pagination-" class="text-center clear-left">
    <div class="pagination-custom">
      {''.join(nodes)}
    </div>
  </div>
</div>"""


def customize_head_and_breadcrumb(shell_before: str, page_title: str, breadcrumb_html: str, collection_id: int = 0) -> str:
    s = re.sub(r"<title>.*?</title>", f"<title>{html.escape(page_title)} &ndash; Piano Miền Bắc</title>", shell_before, count=1, flags=re.S)
    s = re.sub(
        r'(<div class="breadcrumb-small">).*?(</div>)',
        rf'\1<a href="/" title="Quay trở về trang chủ">Trang chủ</a> {breadcrumb_html}\2',
        s,
        count=1,
        flags=re.S,
    )
    if collection_id:
        s = s.replace("var collectionid = 0;", f"var collectionid = {collection_id};")
    return s


def render_collection_page(
    title: str,
    items: list[dict],
    base_path: str,
    page: int = 1,
    sort_by: str = "created-descending",
    extra_params: Optional[dict] = None,
    collection_id: int = 0,
    description_html: str = "",
) -> str:
    per_page = 24
    sorted_items = sort_products(items, sort_by)
    total_count = len(sorted_items)
    total_pages = max(1, math.ceil(total_count / per_page))
    page = max(1, min(page, total_pages))
    slice_items = sorted_items[(page - 1) * per_page : page * per_page]

    if slice_items:
        cards_html = "\n".join(render_product_card(p) for p in slice_items)
    else:
        cards_html = '<div class="grid__item one-whole"><p style="padding: 30px 15px; font-size: 16px;">Không tìm thấy sản phẩm phù hợp.</p></div>'

    q_params = dict(extra_params or {})
    if sort_by and sort_by != "created-descending":
        q_params["sort_by"] = sort_by
    pag_html = render_pagination(base_path, page, total_pages, q_params)

    options = [
        ("manual", "Tùy chọn"),
        ("best-selling", "Sản phẩm bán chạy"),
        ("title-ascending", "Theo bảng chữ cái từ A-Z"),
        ("title-descending", "Theo bảng chữ cái từ Z-A"),
        ("price-ascending", "Giá từ thấp tới cao"),
        ("price-descending", "Giá từ cao tới thấp"),
        ("created-descending", "Mới nhất"),
        ("created-ascending", "Cũ nhất"),
    ]
    opts_html = "".join(
        f'<option value="{val}"{" selected" if val == sort_by else ""}>{label}</option>'
        for val, label in options
    )

    desc_block = f'<div class="collection-desc" style="margin-top:10px;">{description_html}</div>' if description_html else ""
    content_wrapper = f"""
<div class="collection-content-wrapper">
  <div class="collection-head">
    <div class="grid">
      <div class="grid__item large--seven-twelfths medium--one-whole small--one-whole">
        <div class="collection-title">
          <h1>{html.escape(title)} <span style="font-size:14px;font-weight:normal;color:#666;">({total_count} sản phẩm)</span></h1>
        </div>
      </div>
      <div class="grid__item large--five-twelfths medium--one-whole small--one-whole">
        <div class="collection-sorting-wrapper">
          <div class="form-horizontal text-right">
            <label for="SortBy">Sắp xếp</label>
            <select name="SortBy" id="SortBy">{opts_html}</select>
          </div>
          <script>
          Haravan.queryParams = {{}};
          if (location.search.length) {{
            for (var aKeyValue, i = 0, aCouples = location.search.substr(1).split('&'); i < aCouples.length; i++) {{
              aKeyValue = aCouples[i].split('=');
              if (aKeyValue.length > 1) {{
                Haravan.queryParams[decodeURIComponent(aKeyValue[0])] = decodeURIComponent(aKeyValue[1].replace(/\\+/g, ' '));
              }}
            }}
          }}
          $(function() {{
            $('#SortBy').val('{html.escape(sort_by)}').bind('change', function() {{
              Haravan.queryParams.sort_by = jQuery(this).val();
              Haravan.queryParams.page = 1;
              location.search = jQuery.param(Haravan.queryParams);
            }});
          }});
          </script>
        </div>
      </div>
    </div>
    {desc_block}
  </div>
  <div class="collection-body">
    <div class="grid-uniform product-list mg-left-0">
      {cards_html}
    </div>
    {pag_html}
  </div>
</div>"""

    bc = f'<span aria-hidden="true">/</span> <span>{html.escape(title)}</span>'
    head_part = customize_head_and_breadcrumb(store.collection_shell_before, title, bc, collection_id=collection_id)
    return head_part + content_wrapper + store.collection_shell_after


def build_haravan_product_json(p: dict) -> dict:
    """Build Haravan-compatible product JSON (prices in cents = VND * 100)."""
    variants_out = []
    prices_cents = []
    compares_cents = []
    for v in p.get("variants") or []:
        p_cents = parse_price_vnd(v.get("price")) * 100
        c_cents = parse_price_vnd(v.get("compare_at_price")) * 100
        prices_cents.append(p_cents)
        compares_cents.append(c_cents)
        fi = v.get("featured_image")
        fi_out = None
        if isinstance(fi, dict) and fi.get("src"):
            fi_out = dict(fi)
            fi_out["src"] = store.resolve_image_url(fi["src"], p.get("handle"))
        variants_out.append(
            {
                "id": v.get("id"),
                "barcode": v.get("barcode"),
                "available": bool(v.get("available", True)),
                "price": p_cents,
                "compare_at_price": c_cents,
                "sku": v.get("sku") or "",
                "option1": v.get("option1") or v.get("title") or "Default Title",
                "option2": v.get("option2") or "",
                "option3": v.get("option3") or "",
                "options": [x for x in (v.get("option1"), v.get("option2"), v.get("option3")) if x],
                "inventory_quantity": v.get("inventory_quantity", 1),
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


def render_product_page(p: dict) -> str:
    title = html.escape(p["title"])
    handle = p.get("handle") or ""
    vendor = p.get("vendor") or "Piano Miền Bắc"
    ptype = p.get("product_type") or "Nhạc cụ"
    sku = html.escape(p["_sku"] or str(p.get("id") or ""))
    price_str = format_vnd(p["_price_vnd"])
    compare_html = ""
    if p["_compare_vnd"] > p["_price_vnd"] > 0:
        compare_html = f' <span class="original-price"><s>{format_vnd(p["_compare_vnd"])}</s></span>'

    # Gallery
    feat_img = html.escape(p["_featured_image"])
    thumbs_items = []
    for idx, img_url in enumerate(p["_local_images"], start=1):
        e_img = html.escape(img_url)
        thumbs_items.append(
            f"""
<li class="thumbnail-item" data-alt="{title}">
  <a class="product-single__thumbnail" data-trigger="{idx}" data-zoom="{e_img}" href="{e_img}">
    <img alt="{title}" class="dt-width-100" height="75" width="75" src="{e_img}" />
  </a>
</li>"""
        )

    yt_btn = ""
    if p["_video_url"]:
        yt_btn = f'<a data-fancybox="" href="{html.escape(p["_video_url"])}" id="product-playYoutube"><i class="fa fa-play"></i> Xem video về sản phẩm</a>'

    # Split body_html by #### (Suplo theme convention), ignoring empty HTML wrappers
    raw_parts = [seg.strip() for seg in (p.get("body_html") or "").split("####") if seg.strip()]
    cleaned_parts = [
        c for c in (store.clean_rich_html(seg, handle) for seg in raw_parts)
        if BeautifulSoup(c, "lxml").get_text(strip=True) or "<img" in c or "<table" in c or "<iframe" in c
    ]
    short_box_1 = ""
    short_box_2 = ""
    tab1_html = ""
    tab2_html = ""

    if len(cleaned_parts) >= 4:
        short_box_1, short_box_2, tab1_html, tab2_html = (
            cleaned_parts[0],
            cleaned_parts[1],
            cleaned_parts[2],
            " ".join(cleaned_parts[3:]),
        )
    elif len(cleaned_parts) == 3:
        short_box_1, tab1_html, tab2_html = cleaned_parts[0], cleaned_parts[1], cleaned_parts[2]
    elif len(cleaned_parts) == 2:
        short_box_1, tab1_html = cleaned_parts[0], cleaned_parts[1]
    elif len(cleaned_parts) == 1:
        tab1_html = cleaned_parts[0]

    short_boxes_html = ""
    if short_box_1:
        short_boxes_html += f'<div class="pro-short-desc add-height-img" style="background-color: #fff9c4; padding:15px 15px 5px 15px; margin:5px 0px 15px 0px; border-radius:4px;">{short_box_1}</div>'
    if short_box_2:
        short_boxes_html += f'<div class="pro-short-desc add-height-img" style="padding:5px 15px 0px 15px;">{short_box_2}</div>'

    if not tab2_html:
        tab2_html = f"""
<table class="MsoTableGrid" style="border-collapse:collapse;width:100%;max-width:630px;">
  <tbody>
    <tr><td style="border:1px solid #ddd;padding:8px;width:35%;"><strong>Tên sản phẩm</strong></td><td style="border:1px solid #ddd;padding:8px;">{title}</td></tr>
    <tr><td style="border:1px solid #ddd;padding:8px;"><strong>Thương hiệu</strong></td><td style="border:1px solid #ddd;padding:8px;">{html.escape(vendor)}</td></tr>
    <tr><td style="border:1px solid #ddd;padding:8px;"><strong>Phân loại</strong></td><td style="border:1px solid #ddd;padding:8px;">{html.escape(ptype)}</td></tr>
    <tr><td style="border:1px solid #ddd;padding:8px;"><strong>Mã sản phẩm</strong></td><td style="border:1px solid #ddd;padding:8px;">{sku}</td></tr>
  </tbody>
</table>"""

    tab3_html = """
<p><strong>Chính sách giao hàng &amp; lắp đặt tại Piano Miền Bắc:</strong></p>
<ul>
  <li>Miễn phí vận chuyển và lắp đặt tận nơi nội thành, hỗ trợ vận chuyển an toàn trên toàn quốc.</li>
  <li>Bảo hành chính hãng dài hạn tại gia, hỗ trợ kỹ thuật và lên dây định kỳ.</li>
  <li>Đổi trả linh hoạt theo chính sách của <a href="/pages/chinh-sach-doi-tra">Piano Miền Bắc</a>.</li>
</ul>"""

    tab4_html = """
<p><strong>Hệ thống Showroom &amp; Tổng kho Piano Miền Bắc:</strong></p>
<ul>
  <li><strong>Showroom 01:</strong> LK39 Phố Carnaby, 214 Nguyễn Xiển, Hà Nội</li>
  <li><strong>Showroom 02:</strong> LK 0104 Roman Plaza, Tố Hữu, Hà Nội</li>
  <li><strong>Tổng kho Piano Miền Bắc:</strong> 300 Nguyễn Xiển, Tân Triều, Thanh Trì, Hà Nội</li>
  <li><strong>Hotline tư vấn 24/7:</strong> <a href="tel:0985982949">0985 982 949</a></li>
</ul>"""

    # Variants select
    variants = p.get("variants") or [{"id": p.get("id"), "title": "Mặc định", "price": p["_price_vnd"], "sku": p["_sku"]}]
    v_opts = []
    for idx, v in enumerate(variants):
        vid = v.get("id") or p.get("id")
        vtitle = html.escape(v.get("title") or "Mặc định")
        vp = format_vnd(parse_price_vnd(v.get("price")))
        vsku = html.escape(v.get("sku") or "")
        sel = ' selected="selected"' if idx == 0 else ""
        v_opts.append(f'<option value="{vid}" data-sku="{vsku}"{sel}>{vtitle} - {vp}</option>')

    # Related products (same product_type, prioritizing same vendor)
    related = [
        rp for rp in store.products
        if rp.get("handle") != handle and rp["_norm_type"] == p["_norm_type"]
    ]
    same_vendor = [rp for rp in related if rp["_norm_vendor"] == p["_norm_vendor"]]
    other_vendor = [rp for rp in related if rp["_norm_vendor"] != p["_norm_vendor"]]
    related_pick = (same_vendor[:6] + other_vendor[:6])[:8]
    related_cards = "\n".join(
        render_product_card(rp, grid_cls="item grid__item pd-left0 item-owl") for rp in related_pick
    )

    # Latest articles sidebar on product page
    recent_blogs = store.blogs[:6]
    recent_blogs_html = "".join(
        f"""
<div class="article-item clearfix" style="margin-bottom:12px;border-bottom:1px solid #eee;padding-bottom:10px;">
  <div class="article-title"><a href="/blogs/{html.escape(b['category'])}/{html.escape(b['slug'])}">{html.escape(b['title'])}</a></div>
  <div class="article-date" style="font-size:12px;color:#888;"><i class="fa fa-calendar"></i> {html.escape(b.get('published_at') or '')}</div>
</div>"""
        for b in recent_blogs
    )

    main_html = f"""
<main class="main-content" role="main">
  <section id="product-wrapper">
    <div class="wrapper">
      <div class="inner">
        <div class="product-detail-inner">
          <div class="grid mg-left-10 product-single">
            <div class="grid__item large--one-half medium--one-whole small--one-whole pd-left10">
              <div class="customize-product-slider clearfix">
                <div class="clearfix" id="surround">
                  <div class="product-images text-center" id="ProductPhoto">
                    <img alt="{title}" class="product-image-feature dt-width-100" data-zoom-image="{feat_img}" height="600" width="600" src="{feat_img}" />
                    {yt_btn}
                  </div>
                  <div class="product-single__thumbnails inline-list">
                    <ul class="product-single__thumbnails inline-list" id="ProductThumbs">
                      <div class="inner">
                        {''.join(thumbs_items)}
                      </div>
                    </ul>
                  </div>
                </div>
              </div>
              <div class="product-banner" style="margin-top: 25px;">
                <a href="/collections/all">
                  <img alt="Piano Miền Bắc" class="dt-width-100 lazyload" height="70" width="600" src="/assets/images/product-banner_grande.jpg" />
                </a>
              </div>
            </div>
            <div class="grid__item large--one-half medium--one-whole small--one-whole pd-left10">
              <div class="product-content">
                <div class="pro-content-head clearfix">
                  <h1 itemprop="name">{title}</h1>
                  <div class="pro-brand">
                    <span class="title">Thương hiệu:</span> <a href="/collections/vendors?q={urllib.parse.quote(vendor)}">{html.escape(vendor)}</a>
                  </div>
                  <span>|</span>
                  <div class="pro-type">
                    <span class="title">Loại: <a href="/collections/types?q={urllib.parse.quote(ptype)}">{html.escape(ptype)}</a></span>
                  </div>
                  <span>|</span>
                  <div class="pro-sku ProductSku">
                    <span class="title">Mã SP:</span> <span class="sku-number">{sku}</span>
                  </div>
                </div>
                <div class="pro-price clearfix">
                  <span class="current-price">{price_str}</span>{compare_html}
                </div>
                {short_boxes_html}
                <form action="/cart/add" class="form-vertical" enctype="multipart/form-data" id="AddToCartForm" method="post">
                  <div class="product-variants-wrapper">
                    <select class="product-single__variants" id="productSelect" name="id" style="{'display:none;' if len(variants) <= 1 else 'margin-bottom:12px;'}">
                      {''.join(v_opts)}
                    </select>
                    <div class="product-size-hotline">
                      <div class="product-hotline">
                        Hotline hỗ trợ bán hàng 24/7: <a href="tel:0985982949">0985 982 949</a>
                      </div>
                    </div>
                  </div>
                  <div class="grid mg-left-5">
                    <div class="grid__item large--one-fifth medium--one-third small--one-whole pd-left5">
                      <div class="product-quantity clearfix">
                        <div class="qty-addcart clearfix">
                          <span>Số lượng </span>
                          <input class="quantity-selector" id="Quantity" min="1" name="quantity" type="number" value="1" />
                        </div>
                      </div>
                    </div>
                    <div class="grid__item large--two-thirds medium--two-thirds small--one-whole pd-left5">
                      <div class="product-actions clearfix">
                        <button class="btnAddToCart" id="AddToCart" name="add" type="submit">Thêm vào giỏ</button>
                        <button class="btnBuyNow" id="buy-now" name="buy" type="button" onclick="document.getElementById('AddToCartForm').submit();">Mua ngay</button>
                        <a class="btn btntragop" href="/blogs/news/mua-dan-piano-tra-gop-o-dau">Trả góp 0%</a>
                      </div>
                    </div>
                  </div>
                </form>
              </div>
            </div>
          </div>
        </div>

        <section id="related-products">
          <div class="home-section-head clearfix">
            <div class="section-title"><h2>Sản phẩm tương tự</h2></div>
          </div>
          <div class="home-section-body">
            <div class="grid mg-left-0">
              <div class="owl-carousel owl-theme d-flex-owl" data-md="5" data-sm="3" data-xs="2" id="owl-related-products-slider">
                {related_cards}
              </div>
            </div>
          </div>
        </section>

        <div class="grid mg-left-10" style="margin-top: 25px;">
          <div class="grid__item large--nine-twelfths medium--one-whole small--one-whole pd-left10">
            <div class="product-description-wrapper add-height-img">
              <div class="tab clearfix">
                <button class="pro-tablinks" id="defaultOpenProTabs" onclick="openProTabs(event, 'protab1')">Mô tả sản phẩm</button>
                <button class="pro-tablinks" onclick="openProTabs(event, 'protab2')">Thông số cơ bản</button>
                <button class="pro-tablinks" onclick="openProTabs(event, 'protab3')">Lắp đặt - Đổi trả</button>
                <button class="pro-tablinks" onclick="openProTabs(event, 'protab4')">Liên hệ</button>
              </div>
              <div class="pro-tabcontent" id="protab1">{tab1_html}</div>
              <div class="pro-tabcontent" id="protab2">{tab2_html}</div>
              <div class="pro-tabcontent" id="protab3">{tab3_html}</div>
              <div class="pro-tabcontent" id="protab4">{tab4_html}</div>
            </div>
          </div>
          <div class="grid__item large--three-twelfths medium--one-whole small--one-whole pd-left10">
            <div class="product-right-sidebar" style="background:#fff;padding:15px;border:1px solid #eee;">
              <h3 style="font-size:16px;margin-bottom:12px;border-bottom:2px solid #cd1818;padding-bottom:6px;">TIN TỨC MỚI NHẤT</h3>
              {recent_blogs_html}
            </div>
          </div>
        </div>
      </div>
    </div>
  </section>
  <script>
  $(document).on('click', '#ProductThumbs a.product-single__thumbnail', function(e) {{
    e.preventDefault();
    var newSrc = $(this).attr('href');
    $('#ProductPhoto img.product-image-feature').attr('src', newSrc).attr('data-zoom-image', newSrc);
  }});
  </script>
</main>"""

    pjson_str = json.dumps(build_haravan_product_json(p), ensure_ascii=False)
    head_part = store.product_shell_before
    head_part = re.sub(r"handle_product:\s*'[^']*'", f"handle_product: '{html.escape(handle)}'", head_part, count=1)
    head_part = re.sub(r"productjson:\s*\{.*?\},\s*\n\s*recaptchacallback:", f"productjson: {pjson_str},\n\t\trecaptchacallback:", head_part, count=1, flags=re.S)
    bc = (
        f'<span aria-hidden="true">/</span> <a href="/collections/types?q={urllib.parse.quote(ptype)}">{html.escape(ptype)}</a> '
        f'<span aria-hidden="true">/</span> <span>{title}</span>'
    )
    head_part = customize_head_and_breadcrumb(head_part, p["title"], bc)
    return head_part + main_html + store.product_shell_after


BLOG_CATEGORY_TITLES = {
    "all": "Tất Cả Bài Viết",
    "news": "Tin Tức & Sự Kiện",
    "danh-sach-hang-moi-ve": "Danh Sách Hàng Mới Về",
    "khuyen-mai": "Tin Khuyến Mãi",
    "tuyen-dung": "Tuyển Dụng",
    "tuyen-dung-1": "Tuyển Dụng",
    "y-kien-khach-hang": "Ý Kiến Khách Hàng",
}


def render_blog_listing_page(
    category: str,
    articles: list[dict],
    base_path: str,
    page: int = 1,
    heading_override: Optional[str] = None,
    extra_params: Optional[dict] = None,
) -> str:
    per_page = 12
    total_count = len(articles)
    total_pages = max(1, math.ceil(total_count / per_page))
    page = max(1, min(page, total_pages))
    slice_arts = articles[(page - 1) * per_page : page * per_page]

    heading = heading_override or BLOG_CATEGORY_TITLES.get(category, category.replace("-", " ").title())

    cat_tabs = [
        ("all", "Tất cả"),
        ("news", "Tin Tức & Sự Kiện"),
        ("danh-sach-hang-moi-ve", "Hàng Mới Về"),
        ("khuyen-mai", "Khuyến Mãi"),
        ("y-kien-khach-hang", "Ý Kiến Khách Hàng"),
        ("tuyen-dung-1", "Tuyển Dụng"),
    ]
    tabs_html = "".join(
        f'<li style="display:inline-block;margin-right:12px;"><a href="/blogs/{c}" style="font-weight:{"bold;color:#cd1818" if c == category else "normal"};">{html.escape(lbl)}</a></li>'
        for c, lbl in cat_tabs
    )

    cards = []
    for a in slice_arts:
        a_url = f"/blogs/{html.escape(a['category'])}/{html.escape(a['slug'])}"
        a_title = html.escape(a.get("title") or a["slug"])
        a_exc = html.escape((a.get("excerpt") or "")[:180])
        if len(a.get("excerpt") or "") > 180:
            a_exc += "..."
        imgs = a.get("images") or []
        thumb = html.escape(imgs[0]) if imgs else "/assets/images/file_480x319_c5cf71031b1c4336b026f4ebb96f3464.jpg"
        pub = html.escape(a.get("published_at") or "")
        author = html.escape(a.get("author") or "Piano Miền Bắc")
        cards.append(
            f"""
<div class="grid__item large--one-third medium--one-half small--one-whole">
  <div class="article-item">
    <div class="article-img">
      <a href="{a_url}">
        <img alt="{a_title}" class="dt-width-100 lazyload" src="{thumb}" data-src="{thumb}" width="480" height="319" style="object-fit:cover;height:220px;width:100%;" />
      </a>
    </div>
    <div class="article-info-wrapper">
      <div class="article-title">
        <a href="{a_url}">{a_title}</a>
      </div>
      <div class="article-desc">{a_exc}</div>
      <div class="article-info">
        <div class="article-date"><i class="fa fa-calendar"></i> {pub}</div>
        <div class="article-author"><i class="fa fa-user"></i> {author}</div>
      </div>
    </div>
  </div>
</div>"""
        )

    if not cards:
        cards.append('<div class="grid__item one-whole"><p style="padding:25px;">Không tìm thấy bài viết nào.</p></div>')

    pag_html = render_pagination(base_path, page, total_pages, extra_params)
    main_html = f"""
<main class="main-content" role="main">
  <div class="list-categories">
    <div class="wrapper">
      <div class="inner">
        <ul class="no-bullets" style="padding: 10px 0;">{tabs_html}</ul>
      </div>
    </div>
  </div>
  <section id="blog-wrapper">
    <div class="wrapper">
      <div class="inner">
        <div class="grid mg-left-10">
          <div class="grid__item large--one-whole medium--one-whole small--one-whole pd-left10">
            <div class="blog-content">
              <div class="blog-content-wrapper">
                <div class="blog-head">
                  <div class="blog-title">
                    <h1>{html.escape(heading)} <span style="font-size:14px;font-weight:normal;color:#666;">({total_count} bài viết)</span></h1>
                  </div>
                </div>
                <div class="blog-body">
                  <div class="grid-uniform">
                    {''.join(cards)}
                  </div>
                  {pag_html}
                </div>
              </div>
            </div>
          </div>
        </div>
      </div>
    </div>
  </section>
</main>"""

    bc = f'<span aria-hidden="true">/</span> <span>{html.escape(heading)}</span>'
    head_part = customize_head_and_breadcrumb(store.blog_shell_before, heading, bc)
    return head_part + main_html + store.blog_shell_after


# ---------------------------------------------------------------------------
# Search & Haravan Filter Query Parser
# ---------------------------------------------------------------------------
def filter_products_by_query(q: str) -> list[dict]:
    if not q:
        return list(store.products)
    raw = q.strip()
    if not raw.startswith("filter="):
        kw = norm_key(raw)
        if not kw:
            return list(store.products)
        tokens = kw.split()
        # Score exact substring higher than multi-token match
        exact = [p for p in store.products if kw in p["_norm_title"] or kw in p["_norm_handle"] or kw == p["_sku"].lower()]
        exact_ids = {id(p) for p in exact}
        token_matches = [p for p in store.products if id(p) not in exact_ids and all(t in p["_norm_all"] for t in tokens)]
        return exact + token_matches

    # Parse Haravan filter=(...) expressions: title:product**..., vendor:product**..., product_type:product**..., price:product<=...
    expr = raw[len("filter="):]
    results = list(store.products)

    m_col = re.search(r"collectionid:product=(\d+)", expr)
    if m_col:
        cid = int(m_col.group(1))
        col = store.collections_by_id.get(cid)
        if col:
            results = get_products_for_collection(col["handle"])

    m_titles = re.findall(r"title:product\*\*([^)&|]+)", expr)
    for t in m_titles:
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
        min_v = int(m_min_p.group(1))
        results = [p for p in results if p["_price_vnd"] >= min_v]

    m_max_p = re.search(r"price:product<=?(\d+)", expr)
    if m_max_p:
        max_v = int(m_max_p.group(1))
        results = [p for p in results if 0 < p["_price_vnd"] <= max_v]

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
# Routes: Favicon & Nested Asset Fallbacks
# ---------------------------------------------------------------------------
@app.get("/favicon.ico", include_in_schema=False)
async def favicon():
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
# Routes: JSON API (/api/*)
# ---------------------------------------------------------------------------
@app.get("/api/stats")
async def api_stats():
    return {
        "brand": "Piano Miền Bắc",
        "collections_count": len(store.collections),
        "products_count": len(store.products),
        "blogs_count": len(store.blogs),
        "pages_count": len(store.pages),
        "mapped_product_images": len(store.image_map),
    }


@app.get("/api/collections")
async def api_collections():
    return store.collections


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
        "collection": col or {"handle": "all", "title": "Tất cả sản phẩm"},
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
        "body_html": store.clean_rich_html(p.get("body_html") or "", handle),
        "variants": p.get("variants"),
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
            {k: b[k] for k in ("url", "slug", "category", "title", "published_at", "author", "excerpt", "images") if k in b}
            for b in sliced
        ],
    }


@app.get("/api/blogs/{slug}")
async def api_blog_detail(slug: str, category: Optional[str] = None):
    b = store.blogs_by_cat_slug.get((category, slug)) if category else store.blogs_by_slug.get(slug)
    if not b:
        raise HTTPException(status_code=404, detail="Blog post not found")
    return {k: v for k, v in b.items() if not k.startswith("_")}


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
# Routes: Shopping Cart (/cart*) for Haravan Theme Compatibility
# ---------------------------------------------------------------------------
def _get_cart_dict(request: Request) -> tuple[str, dict[int, int]]:
    sid = request.cookies.get("pmb_sid")
    if not sid:
        sid = uuid.uuid4().hex
    cart = store.carts.setdefault(sid, {})
    return sid, cart


def _build_cart_payload(cart: dict[int, int]) -> dict:
    items = []
    total_cents = 0
    total_count = 0
    for vid, qty in list(cart.items()):
        if qty <= 0 or vid not in store.variants_by_id:
            continue
        p, v = store.variants_by_id[vid]
        price_cents = parse_price_vnd(v.get("price")) * 100
        line_cents = price_cents * qty
        total_cents += line_cents
        total_count += qty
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
    return {
        "token": "local-cart",
        "note": "",
        "attributes": {},
        "total_price": total_cents,
        "total_weight": 0,
        "item_count": total_count,
        "items": items,
        "requires_shipping": True,
        "currency": "VND",
    }


@app.get("/cart.js")
async def cart_js(request: Request):
    sid, cart = _get_cart_dict(request)
    resp = JSONResponse(_build_cart_payload(cart))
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
        p, v = store.variants_by_id[id]
        item_payload = {
            "id": id,
            "title": p["title"],
            "quantity": cart[id],
            "price": parse_price_vnd(v.get("price")) * 100,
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
    resp = JSONResponse(_build_cart_payload(cart))
    resp.set_cookie("pmb_sid", sid, httponly=True, samesite="lax")
    return resp


@app.post("/cart/clear.js")
async def cart_clear(request: Request):
    sid, cart = _get_cart_dict(request)
    cart.clear()
    resp = JSONResponse(_build_cart_payload(cart))
    resp.set_cookie("pmb_sid", sid, httponly=True, samesite="lax")
    return resp


@app.get("/cart")
async def cart_page(request: Request, view: Optional[str] = None):
    sid, cart = _get_cart_dict(request)
    payload = _build_cart_payload(cart)
    if view == "count":
        return PlainTextResponse(str(payload["item_count"]))
    if view in ("desktopheader", "addcomplete"):
        if not payload["items"]:
            return HTMLResponse('<h3>Giỏ hàng trống <span class="btnCloseQVCart"><i class="fa fa-times"></i></span></h3><ul class="no-bullets"><li>Bạn chưa có sản phẩm nào trong giỏ hàng!</li></ul>')
        lis = "".join(
            f'<li style="padding:8px 0;border-bottom:1px solid #eee;"><a href="{it["url"]}">{html.escape(it["title"])}</a> x {it["quantity"]} — <strong>{format_vnd(it["line_price"] // 100)}</strong></li>'
            for it in payload["items"]
        )
        return HTMLResponse(
            f'<h3>Giỏ hàng ({payload["item_count"]})</h3><ul class="no-bullets">{lis}</ul>'
            f'<div style="padding:10px 0;"><a href="/cart" class="btn">Xem giỏ hàng</a></div>'
        )

    if not payload["items"]:
        body = '<div style="padding:40px 15px;text-align:center;"><h2>Giỏ hàng của bạn đang trống</h2><p><a href="/collections/all" style="color:#cd1818;font-weight:bold;">Tiếp tục mua sắm &rarr;</a></p></div>'
    else:
        rows = "".join(
            f'<tr>'
            f'<td style="padding:10px;border-bottom:1px solid #eee;"><img src="{html.escape(it["image"])}" width="70" /></td>'
            f'<td style="padding:10px;border-bottom:1px solid #eee;"><a href="{it["url"]}"><strong>{html.escape(it["title"])}</strong></a></td>'
            f'<td style="padding:10px;border-bottom:1px solid #eee;">{format_vnd(it["price"] // 100)}</td>'
            f'<td style="padding:10px;border-bottom:1px solid #eee;">{it["quantity"]}</td>'
            f'<td style="padding:10px;border-bottom:1px solid #eee;"><strong>{format_vnd(it["line_price"] // 100)}</strong></td>'
            f'</tr>'
            for it in payload["items"]
        )
        body = f"""
<div style="padding:30px 15px;">
  <h1>Giỏ hàng của bạn ({payload["item_count"]} sản phẩm)</h1>
  <table style="width:100%;border-collapse:collapse;margin-top:15px;">
    <thead><tr style="border-bottom:2px solid #ddd;text-align:left;"><th style="padding:10px;">Ảnh</th><th style="padding:10px;">Sản phẩm</th><th style="padding:10px;">Đơn giá</th><th style="padding:10px;">SL</th><th style="padding:10px;">Thành tiền</th></tr></thead>
    <tbody>{rows}</tbody>
  </table>
  <div style="text-align:right;margin-top:20px;font-size:18px;">
    Tổng cộng: <strong style="color:#cd1818;">{format_vnd(payload["total_price"] // 100)}</strong>
  </div>
  <div style="text-align:right;margin-top:15px;">
    <a href="/collections/all" style="margin-right:15px;">&larr; Tiếp tục xem đàn</a>
    <a href="/pages/mua-hang-va-thanh-toan" style="background:#cd1818;color:#fff;padding:10px 20px;display:inline-block;">Hướng dẫn đặt hàng &amp; thanh toán</a>
  </div>
</div>"""

    main_html = f'<main class="main-content" role="main"><div class="wrapper"><div class="inner">{body}</div></div></main>'
    bc = '<span aria-hidden="true">/</span> <span>Giỏ hàng</span>'
    head_part = customize_head_and_breadcrumb(store.blog_shell_before, "Giỏ hàng", bc)
    resp = HTMLResponse(head_part + main_html + store.blog_shell_after)
    resp.set_cookie("pmb_sid", sid, httponly=True, samesite="lax")
    return resp


# ---------------------------------------------------------------------------
# Routes: Frontend Pages (/, /pages/*, /collections/*, /products/*, /blogs/*, /search)
# ---------------------------------------------------------------------------
@app.get("/", response_class=HTMLResponse)
@app.get("/index.html", response_class=HTMLResponse)
async def homepage():
    return HTMLResponse(store.homepage_html)


@app.get("/pages/{slug}", response_class=HTMLResponse)
async def static_page(slug: str):
    clean_slug = slug[:-5] if slug.endswith(".html") else slug
    if clean_slug == "frontpage":
        return RedirectResponse(url="/")
    page_file = PAGES_DIR / f"{clean_slug}.html"
    if not page_file.exists():
        raise HTTPException(status_code=404, detail="Page not found")
    raw = page_file.read_text(encoding="utf-8")
    normed = normalize_root_paths(raw)
    # Brand sync title & visible text on static pages
    soup = BeautifulSoup(normed, "lxml")
    for node in list(soup.descendants):
        if isinstance(node, (Comment, Doctype)):
            continue
        if isinstance(node, NavigableString):
            parent = node.parent
            if parent and parent.name and parent.name.lower() in ("script", "style"):
                continue
            old = str(node)
            new = rebrand_text(old)
            if new != old:
                node.replace_with(new)
    return HTMLResponse("<!doctype html>\n" + str(soup.html if soup.html else soup))


@app.get("/collections", response_class=HTMLResponse)
async def collections_root():
    return RedirectResponse(url="/collections/all")


@app.get("/collections/vendors", response_class=HTMLResponse)
async def collections_by_vendor(
    q: str = Query(""),
    page: int = Query(1, ge=1),
    sort_by: str = Query("created-descending"),
):
    vk = norm_key(q)
    items = [p for p in store.products if vk and vk in p["_norm_vendor"]] if vk else list(store.products)
    title = f"Thương hiệu: {q}" if q else "Tất cả thương hiệu"
    return HTMLResponse(
        render_collection_page(
            title=title,
            items=items,
            base_path="/collections/vendors",
            page=page,
            sort_by=sort_by,
            extra_params={"q": q} if q else None,
        )
    )


@app.get("/collections/types", response_class=HTMLResponse)
async def collections_by_type(
    q: str = Query(""),
    page: int = Query(1, ge=1),
    sort_by: str = Query("created-descending"),
):
    tk = norm_key(q.replace("-", " "))
    items = [p for p in store.products if tk and tk in p["_norm_type"]] if tk else list(store.products)
    title = items[0].get("product_type") if (items and q) else (q or "Phân loại sản phẩm")
    return HTMLResponse(
        render_collection_page(
            title=title,
            items=items,
            base_path="/collections/types",
            page=page,
            sort_by=sort_by,
            extra_params={"q": q} if q else None,
        )
    )


@app.get("/collections/{handle}", response_class=HTMLResponse)
async def collection_detail(
    handle: str,
    page: int = Query(1, ge=1),
    sort_by: str = Query("created-descending"),
):
    clean_handle = handle[:-5] if handle.endswith(".html") else handle
    col = store.collections_by_handle.get(clean_handle)
    if not col and clean_handle not in ("all", "frontpage", "hot-products", "onsale"):
        raise HTTPException(status_code=404, detail="Collection not found")

    title = col["title"] if col else ("Tất cả sản phẩm" if clean_handle == "all" else clean_handle.replace("-", " ").title())
    cid = int(col["id"]) if (col and col.get("id")) else 0
    desc = store.clean_rich_html(col.get("description") or "") if col else ""
    items = get_products_for_collection(clean_handle)
    return HTMLResponse(
        render_collection_page(
            title=title,
            items=items,
            base_path=f"/collections/{clean_handle}",
            page=page,
            sort_by=sort_by,
            collection_id=cid,
            description_html=desc,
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
        if handle_ext.endswith(".json"):
            return JSONResponse({"product": payload})
        return JSONResponse(payload)

    clean_handle = handle_ext[:-5] if handle_ext.endswith(".html") else handle_ext
    p = store.products_by_handle.get(clean_handle)
    if not p:
        raise HTTPException(status_code=404, detail="Product not found")
    return HTMLResponse(render_product_page(p))


@app.get("/search")
async def search_endpoint(
    q: str = Query(""),
    type: str = Query("product"),
    view: Optional[str] = Query(None),
    page: int = Query(1, ge=1),
    sort_by: str = Query("created-descending"),
):
    # 1. Live SmartSearch dropdown JSON for products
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

    # 2. Live SmartSearch dropdown JSON for blog articles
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

    # 3. Collection sidebar AJAX filter helpers
    if view == "pagesize":
        matched = filter_products_by_query(q)
        total_p = max(1, math.ceil(len(matched) / 24))
        return PlainTextResponse(f"{total_p}####{len(matched)}")

    if view == "filter":
        matched = filter_products_by_query(q)
        sliced = matched[(page - 1) * 24 : page * 24]
        if not sliced:
            return HTMLResponse('<div class="grid__item one-whole empty"><p style="padding:20px;">Không tìm thấy sản phẩm phù hợp.</p></div>')
        return HTMLResponse("\n".join(render_product_card(p) for p in sliced))

    # 4. Extract human-readable display term from Haravan filter=(title:product**...) if present
    display_q = q
    m_disp = re.search(r"\*\*([^)&|]+)", q)
    if m_disp:
        display_q = m_disp.group(1).strip()

    # 5. Full HTML search page (Articles vs Products)
    if type == "article" or "title:article" in q:
        arts = filter_blogs_by_query(q)
        heading = f'Kết quả tìm kiếm bài viết: "{display_q}"' if display_q else "Tìm kiếm bài viết"
        return HTMLResponse(
            render_blog_listing_page(
                category="all",
                articles=arts,
                base_path="/search",
                page=page,
                heading_override=heading,
                extra_params={"q": q, "type": "article"},
            )
        )

    prods = filter_products_by_query(q)
    heading = f'Kết quả tìm kiếm: "{display_q}"' if display_q else "Tìm kiếm sản phẩm"
    return HTMLResponse(
        render_collection_page(
            title=heading,
            items=prods,
            base_path="/search",
            page=page,
            sort_by=sort_by,
            extra_params={"q": q, "type": "product"},
        )
    )


@app.get("/blogs", response_class=HTMLResponse)
async def blogs_root():
    return RedirectResponse(url="/blogs/all")


def _serve_blog_article_file(blog_rec: dict) -> HTMLResponse:
    html_file = BLOGS_HTML_DIR / blog_rec["_html_file"]
    if not html_file.exists():
        alt = BLOGS_HTML_DIR / f"{blog_rec['slug']}.html"
        html_file = alt
    if not html_file.exists():
        raise HTTPException(status_code=404, detail="Blog HTML file not found")
    raw = html_file.read_text(encoding="utf-8")
    return HTMLResponse(normalize_root_paths(raw))


@app.get("/blogs/{seg1}", response_class=HTMLResponse)
async def blogs_single_segment(seg1: str, page: int = Query(1, ge=1)):
    clean = seg1[:-5] if seg1.endswith(".html") else seg1

    # 1. Check if seg1 is a blog category ("all", "news", "khuyen-mai", ...)
    if clean == "all":
        return HTMLResponse(render_blog_listing_page("all", store.blogs, "/blogs/all", page=page))
    if clean in store.blogs_by_category or clean in BLOG_CATEGORY_TITLES:
        arts = store.blogs_by_category.get(clean, [])
        if clean in ("tuyen-dung", "tuyen-dung-1"):
            arts = store.blogs_by_category.get("tuyen-dung-1", []) + store.blogs_by_category.get("tuyen-dung", [])
        return HTMLResponse(render_blog_listing_page(clean, arts, f"/blogs/{clean}", page=page))

    # 2. Otherwise check if seg1 is a direct article slug (/blogs/<slug> or /blogs/<slug>.html)
    if clean in store.blogs_by_slug:
        return _serve_blog_article_file(store.blogs_by_slug[clean])

    # Check direct filename in frontend/blogs/<clean>.html (e.g., category-slug.html)
    direct = BLOGS_HTML_DIR / f"{clean}.html"
    if direct.exists():
        return HTMLResponse(normalize_root_paths(direct.read_text(encoding="utf-8")))

    raise HTTPException(status_code=404, detail="Blog category or article not found")


@app.get("/blogs/{category}/{slug}", response_class=HTMLResponse)
async def blog_article_with_category(category: str, slug: str):
    clean_slug = slug[:-5] if slug.endswith(".html") else slug
    rec = store.blogs_by_cat_slug.get((category, clean_slug)) or store.blogs_by_slug.get(clean_slug)
    if not rec:
        raise HTTPException(status_code=404, detail="Blog post not found")
    return _serve_blog_article_file(rec)


if __name__ == "__main__":
    import os
    port = int(os.environ.get("PORT", "3000"))
    uvicorn.run(app, host="127.0.0.1", port=port, log_level="info")
