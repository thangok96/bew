# Bản cứu dữ liệu & giao diện — pianohanoi.com

- **Nguồn:** `https://pianohanoi.com/`
- **Nền tảng phát hiện được:** Haravan (`Shop ID: 200000359259`, `Theme ID: 1000910870`, CDN `*.hstatic.net`)

## 1. Cấu trúc thư mục đã lưu

```text
D:\Thắng p\
├── README.md
├── frontend\
│   ├── index.html               # Trang chủ (đã trỏ link CSS/JS/ảnh nội bộ để mở offline)
│   ├── pages\                   # Toàn bộ 14 trang tĩnh (giới thiệu, liên hệ, chính sách, ...)
│   ├── templates\               # 4 trang mẫu giao diện (collection.html, product.html, blog.html, article.html)
│   └── assets\
│       ├── css\                 # timber.scss.css, suplo-style.scss.css (đã sửa đường dẫn font/ảnh nội bộ)
│       ├── js\                  # jquery, plugins.js, script.js, timber.js, ajax-cart.js
│       ├── fonts\               # Font icon của theme (icons.eot/ttf/woff/svg)
│       └── images\              # Logo, banner, icon giao diện và ảnh trang chủ/mẫu
└── data\
    ├── collections.json         # Toàn bộ 115 danh mục (JSON gốc Haravan)
    ├── collections.csv          # Toàn bộ 115 danh mục (mở trực tiếp bằng Excel)
    ├── products.json            # Toàn bộ 1.957 sản phẩm (đầy đủ tên, giá, biến thể, mô tả HTML, tags, link ảnh)
    ├── products.csv             # Toàn bộ 1.957 sản phẩm (mở trực tiếp bằng Excel / dùng import lại)
    ├── pages.json               # Danh mục 14 trang tĩnh đã lưu
    └── sitemaps\                # Toàn bộ sitemap XML gốc + danh sách URL (products, blogs, pages, collections)
```

## 2. Những gì KHÔNG thể cứu từ bên ngoài (và cách lấy lại chính chủ)

1. **Source gốc backend / template `.liquid` / đơn hàng / khách hàng:**
   - Vì `pianohanoi.com` đang chạy trực tiếp trên nền tảng **Haravan**, nếu bạn là chủ shop hãy đăng nhập trang quản trị Haravan (`https://pianohanoi.com/admin` hoặc `myharavan.com`) → **Giao diện** → **Xuất giao diện (.zip)** để lấy toàn bộ source `.liquid` gốc, và xuất Excel sản phẩm/đơn hàng/khách hàng.
2. **Dữ liệu/source từng lưu riêng trên VPS:**
   - Không thể truy cập vào VPS từ ngoài Internet nếu mất mật khẩu. Hãy đăng nhập trang quản trị của **nhà cung cấp VPS** (DigitalOcean, Vultr, Viettel, FPT, Azdigi, Inet, v.v.) và dùng tính năng **Reset Root Password** hoặc **Console/VNC + Rescue Mode** để đặt lại mật khẩu mà không mất dữ liệu.

## 3. Lưu ý mở rộng

- Bộ này chưa tải toàn bộ ảnh gốc của 1.957 sản phẩm (~12.400 ảnh) và nội dung 1.308 bài blog để giữ dung lượng gọn (~40 MB). Toàn bộ đường dẫn ảnh CDN và URL bài viết đã được giữ nguyên trong `data\products.json`, `data\products.csv` và `data\sitemaps\urls_blogs.txt` để có thể tải bổ sung khi cần.
