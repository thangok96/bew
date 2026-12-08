# Piano Miền Bắc — Website Bán Đàn Piano & Nhạc Cụ

Website thương mại điện tử **Piano Miền Bắc** cung cấp các sản phẩm đàn piano cơ, piano điện, organ, guitar và phụ kiện nhạc cụ chính hãng.

## Cấu trúc dự án

```text
.
├── README.md
├── frontend/
│   ├── index.html               # Trang chủ
│   ├── pages/                   # Các trang tĩnh (Giới thiệu, Liên hệ, Chính sách, Bảo hành, ...)
│   ├── templates/               # Các mẫu giao diện (danh mục, chi tiết sản phẩm, danh sách blog, bài viết)
│   └── assets/
│       ├── css/                 # Stylesheet giao diện
│       ├── js/                  # Script tương tác, slider, giỏ hàng, tìm kiếm
│       ├── fonts/               # Bộ icon & font chữ
│       └── images/              # Logo Piano Miền Bắc, banner, icon và hình ảnh giao diện
└── data/
    ├── collections.json         # Danh mục sản phẩm (115 danh mục - JSON)
    ├── collections.csv          # Danh mục sản phẩm (CSV mở bằng Excel)
    ├── products.json            # Danh sách sản phẩm đầy đủ (1.957 sản phẩm - JSON)
    ├── products.csv             # Danh sách sản phẩm (CSV mở bằng Excel)
    ├── pages.json               # Danh mục các trang tĩnh
    └── sitemaps/                # Danh sách URL danh mục, sản phẩm, trang tĩnh và bài viết
```

## Xem trước giao diện

1. Clone repository về máy:
   ```bash
   git clone https://github.com/thangok96/bew.git
   ```
2. Mở trực tiếp `frontend/index.html` bằng trình duyệt, hoặc chạy một web server nội bộ:
   ```bash
   python -m http.server 8080 --directory frontend
   ```
   Sau đó truy cập `http://localhost:8080`.

## Dữ liệu sản phẩm & danh mục

- `data/products.json` / `data/products.csv`: chứa đầy đủ thông tin sản phẩm (tên, giá, biến thể, mô tả, tags, đường dẫn ảnh).
- `data/collections.json` / `data/collections.csv`: chứa toàn bộ 115 danh mục sản phẩm.
- `data/sitemaps/`: chứa danh sách URL đầy đủ để mở rộng tải thêm bài viết blog và kho ảnh sản phẩm về lưu trữ nội bộ/CDN.
