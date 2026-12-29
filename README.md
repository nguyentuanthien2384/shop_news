<div align="center">
  <img src="static/ui/nopiko.svg" alt="Nopiko" width="76" height="76" />
  <h1>Nopiko — Cửa hàng Cây cảnh &amp; Cẩm nang Chăm cây</h1>
  <p>
    Ứng dụng web thương mại điện tử cây cảnh kết hợp cẩm nang chăm sóc thực vật,
    xây dựng trên <strong>Django 5.2</strong>, <strong>Tailwind CSS 4</strong>, <strong>HTMX 2</strong> và <strong>Alpine.js</strong>.
    Dùng chung một cơ sở dữ liệu và trang quản trị tùy biến cho cả <code>shop</code> và <code>news</code>.
  </p>

  <p>
    <a href="https://github.com/nguyentuanthien2384/shop_news/actions/workflows/tests.yml"><img src="https://github.com/nguyentuanthien2384/shop_news/actions/workflows/tests.yml/badge.svg" alt="Django tests" /></a>
    <img src="https://img.shields.io/badge/Python-3.12-174832?style=flat-square&logo=python&logoColor=white" alt="Python 3.12" />
    <img src="https://img.shields.io/badge/Django-5.2.20-174832?style=flat-square&logo=django&logoColor=white" alt="Django 5.2.20" />
    <img src="https://img.shields.io/badge/Tailwind_CSS-4.3-0f766e?style=flat-square&logo=tailwindcss&logoColor=white" alt="Tailwind CSS 4" />
    <img src="https://img.shields.io/badge/HTMX-2.0_+_Alpine.js-1e3a5f?style=flat-square" alt="HTMX 2 and Alpine.js" />
    <img src="https://img.shields.io/badge/DB-SQLite_%7C_MySQL-334155?style=flat-square" alt="SQLite or MySQL" />
    <img src="https://img.shields.io/badge/Docker-Compose-2496ed?style=flat-square&logo=docker&logoColor=white" alt="Docker Compose" />
  </p>

  <p>
    <a href="#-giao-diện-thực-tế">Giao diện</a> ·
    <a href="#-tính-năng-nổi-bật">Tính năng</a> ·
    <a href="#-bắt-đầu-nhanh">Bắt đầu nhanh</a> ·
    <a href="#%EF%B8%8F-kiến-trúc--tuyến-url">Kiến trúc</a> ·
    <a href="#%EF%B8%8F-cấu-hình--phát-triển">Cấu hình</a> ·
    <a href="#-kiểm-thử--hiệu-năng">Kiểm thử</a> ·
    <a href="#-tài-liệu-chuyên-sâu">Tài liệu</a>
  </p>
  <p>
    <sub>
      <a href="docs/database.md">Sơ đồ CSDL</a> ·
      <a href="docs/payments.md">Hướng dẫn thanh toán</a> ·
      <a href="docs/deployment.md">Triển khai HTTPS</a>
    </sub>
  </p>
</div>

<br />

![Trang chủ cửa hàng cây cảnh Nopiko](docs/screenshots/storefront.jpg)

---

## ✨ Giao diện thực tế

| Tìm kiếm Spotlight (`Ctrl+K`) | Chi tiết sản phẩm & Mua ngay |
| :---: | :---: |
| ![Hộp thoại tìm kiếm Spotlight hỗ trợ phím tắt mũi tên và ESC](docs/screenshots/search-spotlight.jpg) | ![Trang chi tiết Cây Vạn Lộc với nút Mua ngay và thanh chia sẻ nhanh](docs/screenshots/product.jpg) |
| **Giỏ hàng & Mã giảm giá 1 chạm** | **Cẩm nang chăm cây gắn sản phẩm** |
| ![Trang giỏ hàng hiển thị gợi ý mã giảm giá công khai và tiến độ miễn phí ship](docs/screenshots/cart.jpg) | ![Trang Cẩm nang chăm sóc cây cảnh với bài nổi bật và chuyên mục](docs/screenshots/news.jpg) |
| **Tổng quan quản trị (Django Admin)** | **Quản lý đơn hàng & Chip bộ lọc** |
| ![Bảng điều khiển tổng quan cửa hàng trong Django Admin Nopiko](docs/screenshots/admin-dashboard.jpg) | ![Danh sách đơn hàng với thanh bộ lọc chuyên biệt và chip đang lọc](docs/screenshots/admin-orders.jpg) |

<details>
  <summary><b>📱 Xem giao diện Responsive trên điện thoại (Mobile UI)</b></summary>
  <br />
  <div align="center">
    <table>
      <tr>
        <td align="center">
          <img src="docs/screenshots/shop-mobile.jpg" alt="Cửa hàng trên điện thoại" width="240" /><br />
          <sub><b>Cửa hàng &amp; Bộ lọc</b></sub>
        </td>
        <td align="center">
          <img src="docs/screenshots/news-mobile.jpg" alt="Cẩm nang trên điện thoại" width="240" /><br />
          <sub><b>Cẩm nang chăm cây</b></sub>
        </td>
        <td align="center">
          <img src="docs/screenshots/navigation-mobile.jpg" alt="Tìm kiếm Spotlight trên điện thoại" width="240" /><br />
          <sub><b>Tìm kiếm Spotlight (Mobile)</b></sub>
        </td>
      </tr>
    </table>
  </div>
</details>

---

## 🌿 Tính năng nổi bật

### 🛒 Trải nghiệm mua sắm & Tăng chuyển đổi
- **Tìm kiếm Spotlight (`Ctrl+K` / `/`)**: gợi ý tức thì sản phẩm và bài cẩm nang qua HTMX, chip từ khóa nhanh, điều hướng bằng phím `↑` `↓`, `Enter` để mở và `Esc` để đóng.
- **Danh mục & Bộ lọc thông minh**: lọc theo danh mục, mốc giá nhanh hoặc khoảng giá VND, phương pháp trồng, tình trạng còn hàng, đang giảm giá và sắp xếp theo mới nhất / giá thực bán. Hỗ trợ cập nhật từng phần bằng HTMX và hoạt động đầy đủ ngay cả khi tắt JavaScript.
- **Trang chi tiết sản phẩm tối ưu chuyển đổi**: phóng to ảnh WebP, cảnh báo sắp hết hàng theo ngưỡng động, thanh mua nhanh cố định trên di động, hai nút **Thêm vào giỏ hàng** và **Mua ngay** (chuyển thẳng sang `/thanh-toan/`), đăng ký **Báo khi có hàng** khi tồn kho bằng `0`, thanh **Chia sẻ nhanh** (Sao chép liên kết, Facebook, Zalo, Web Share API), đánh giá gắn nhãn **Đã mua hàng** (*Verified Buyer*), cây liên quan và kệ **Sản phẩm vừa xem** theo phiên.
- **Giỏ hàng trượt & Trang `/gio-hang/`**: đồng bộ số lượng và tổng tiền theo thời gian thực, thanh tiến độ miễn phí giao hàng, **gợi ý mã giảm giá công khai 1 chạm** (`Coupon.is_public`), cảnh báo nếu mã giảm làm mất ưu đãi miễn phí vận chuyển bất lợi hơn, và tự động ẩn thanh bước thanh toán khi giỏ hàng trống.
- **Tài khoản & Tự phục vụ**: đăng ký, đăng nhập, quên mật khẩu, **đổi mật khẩu** (`/doi-mat-khau/`), lưu thông tin giao hàng, sản phẩm yêu thích, lịch sử đơn mua hỗ trợ **Mua lại 1 chạm** và **Tự hủy đơn** (khi đang *Chờ xác nhận*, chưa thanh toán và không có giao dịch đang chờ hoặc cần đối soát). Trang `/kiem-tra-don-hang/` chỉ hiển thị địa chỉ người nhận cho đúng phiên hoặc tài khoản đã đặt đơn.

### 📖 Cẩm nang chăm cây, Nội dung & SEO
- **Liên kết hai chiều `shop` ↔ `news`**: dữ liệu mẫu gồm **58 sản phẩm** và **18 bài cẩm nang**; tự tính thời gian đọc (200 từ/phút), tạo mục lục từ tiêu đề `H2`, gợi ý cây liên quan và nút **Tư vấn** điền sẵn sản phẩm vào trang liên hệ (`?cay=<slug>`).
- **Thu hút & giữ chân khách hàng**: thanh ưu đãi đầu trang dẫn tới `/cua-hang/?onSale=1`, biểu mẫu **Đăng ký nhận bản tin** ở chân trang và cuối bài viết, cụm nút liên hệ nhanh nổi (Gọi điện, Zalo, Facebook), liên kết mạng xã hội Facebook / Zalo / TikTok, và trang **Chính sách giao hàng & đổi trả** (`/chinh-sach/`) đọc động từ cấu hình cửa hàng.
- **SEO & Tối ưu hình ảnh**: slug tiếng Việt chuẩn hóa kèm chuyển hướng `301`/`308` từ đường dẫn `.html` cũ; thẻ `canonical`, Open Graph `1200×630` JPEG, dữ liệu có cấu trúc JSON-LD (`Product`, `BlogPosting`, `BreadcrumbList`, `Organization.sameAs`), `/sitemap.xml` và `/robots.txt` theo môi trường. Pillow tự động xoay EXIF và xuất nhiều kích thước ảnh WebP.

### 💳 Thanh toán đa kênh & An toàn giao dịch
- **Bốn phương thức thanh toán**: **COD** (luôn bật), **VietQR (SePay)**, **VNPAY** và **ZaloPay** (hỗ trợ chạy thật hoặc kiểm thử qua `.env.sandbox` và đơn mẫu `/thanh-toan/?mau=1`).
- **Toàn vẹn đơn hàng**: khóa xác nhận giỏ chống tạo đơn trùng, chốt cứng đơn giá / mã giảm / phí giao ngay trên từng đơn, hỗ trợ tự động truy vấn và đối soát giao dịch (`reconcile_payments`, webhook SePay, IPN VNPAY, callback ZaloPay).
- **Bảo vệ biểu mẫu công khai**: giới hạn tần suất yêu cầu (*Rate Limiting* bằng Django cache, trả HTTP `429`) cho biểu mẫu liên hệ, tra cứu đơn, nhận tin và báo có hàng; kèm đầy đủ trang lỗi `403.html`, `404.html` và `500.html` độc lập.

### 🛠️ Quản trị & Vận hành cửa hàng (Django Admin nâng cấp)

[Xem hướng dẫn phân quyền, giao lại, đổi trả, hoàn tiền, báo cáo và gửi thư](docs/admin.md).
- **Tự động lưu nháp** khi chỉnh sửa trong admin. Mở lại cùng biểu mẫu bằng cùng tài khoản và hồ sơ trình duyệt để khôi phục nội dung TinyMCE, ảnh đã chọn và các trường đã sửa. Mở lại đúng hộp thoại để tiếp tục nhập dữ liệu liên quan. Chọn **Bỏ bản nháp** để quay lại dữ liệu ban đầu. Khi lưu thành công trên máy chủ, nháp tương ứng được xóa.
- Nháp nằm trong IndexedDB của trang web, có thể còn trên máy sau khi đăng xuất và mất khi xóa dữ liệu trang web. Trên máy dùng chung, hãy lưu hoặc bỏ nháp trước khi rời máy. Mật khẩu, mã CSRF và lựa chọn thao tác hàng loạt được loại khỏi nháp.
- **Tổng quan & Báo cáo kinh doanh**: trang chủ Admin hiển thị các thẻ tác vụ trực tiếp; trang **Báo cáo kinh doanh** (`/admin/bao-cao/`) thống kê doanh thu tiền hàng 7/30/90 ngày & theo tháng (tính theo ngày giao thành công, không gồm phí giao hàng), top cây bán chạy / yêu thích, cơ cấu thanh toán và hiệu quả mã giảm giá.
- **Cấu hình trực tiếp tại `SiteSettings` (*Thông tin cửa hàng*)**: chỉnh sửa tên thương hiệu, logo, hotline, email, địa chỉ, giờ mở cửa, **phí vận chuyển mặc định** (`25.000đ`), **mốc miễn phí giao hàng** (`300.000đ`), **số ngày giao dự kiến** (`3` ngày), **ngưỡng cảnh báo sắp hết hàng** (`5`), dòng ưu đãi đầu trang và liên kết Facebook / Zalo / TikTok mà không cần sửa mã nguồn. *(Các hằng số trong [`shop/define.py`](shop/define.py) chỉ đóng vai trò giá trị mặc định ban đầu.)*
- **Đơn hàng và tồn kho** hỗ trợ vận đơn, hẹn giao, giao lại, nhận hàng về, đổi trả trong 48 giờ, xác nhận hoàn tiền, in phiếu, xuất CSV, nhập hàng và kiểm kê có nhật ký.
- **Chăm sóc khách hàng** gồm hồ sơ mua hàng, tư vấn theo cây và đơn, phản hồi đánh giá, báo có hàng, nhắc chăm cây theo đăng ký và bản tin hẹn giờ.
- **Giao diện Admin Nopiko**: thanh header tích hợp menu tài khoản sổ xuống, nút chuyển chế độ Sáng / Tối / Tự động (icon Lucide), bộ lọc chuyên biệt kèm **chip bộ lọc đang áp dụng**, và hiển thị responsive trên điện thoại.
- **Sao lưu tự động**: các lệnh `migrate`, `loaddata`, `init_demo` và `optimize_images --apply` đều tự tạo bản sao cơ sở dữ liệu có kiểm tra toàn vẹn vào `backups/` trước khi thay đổi dữ liệu (hoặc chạy thủ công `manage.py backup_db`).

---

## 🧰 Công nghệ sử dụng

| Tầng | Công nghệ & Thư viện chính |
| --- | --- |
| **Backend** | `Python 3.12` · `Django 5.2.20` · `Pillow 13` · `django-tinymce 5` · `django-cleanup 9` |
| **Frontend** | `Tailwind CSS 4.3` · `HTMX 2.0.11` · `Alpine.js 3.17` · `Swiper 14` · `Lucide Static` · `esbuild` |
| **Cơ sở dữ liệu** | `SQLite` (mặc định, tự sao lưu & kiểm tra `PRAGMA integrity_check`) · tùy chọn `MySQL / MariaDB` |
| **Kiểm thử & CI** | `Django TestCase` · `Playwright` (Desktop & Mobile E2E) · `GitHub Actions` |
| **Triển khai** | `Docker Compose` · `Gunicorn` · `Caddy` (HTTPS tự động) |

---

## 🚀 Bắt đầu nhanh

### 1. Chạy trên Windows (Phát triển cục bộ — cổng `8000`)

Nhấp đúp `CHAY-WINDOWS.bat` hoặc chạy trong PowerShell:

```powershell
.\CHAY-WINDOWS.bat
```

Trình khởi động tự tạo môi trường `.venv`, cài gói từ [`requirements-dev.txt`](requirements-dev.txt), chạy `migrate`, tạo nhóm nhân viên và nạp dữ liệu mẫu khi bảng còn trống. Để tạo tài khoản quản trị:

```powershell
.\TAO-ADMIN.bat
```

Nếu đã cài các gói trong môi trường Python, bạn có thể chạy trực tiếp `python manage.py runserver`. Ở chế độ phát triển, mỗi lần khởi động hoặc tải lại mã, Django tự tạo migration cho thay đổi model trong `shop` và `news`, sao lưu cơ sở dữ liệu hiện có rồi áp dụng các migration còn thiếu. Khi không có thay đổi, Django không tạo thêm tệp hay bản sao lưu. Hãy kiểm tra và đưa các tệp migration mới vào Git cùng với model.

Nếu Django cần giá trị mặc định hoặc dự định xóa trường hay model, máy chủ sẽ dừng trước khi ghi migration. Hãy chạy `python manage.py makemigrations` để xử lý thủ công, kiểm tra tệp vừa tạo rồi chạy lại `python manage.py runserver`. Nếu sao lưu hoặc cập nhật thất bại, hãy xử lý lỗi trước khi khởi động lại.

### 2. Chạy trên macOS / Linux (cổng `8000`)

```sh
python3.12 start.py
python3.12 start.py --admin   # Tạo tài khoản quản trị Django Admin (tùy chọn)
```

Mở cửa hàng tại `http://localhost:8000/` và trang quản trị tại `http://localhost:8000/admin/`.

### 3. Chạy bằng Docker Compose (Độc lập — cổng `8001`)

```sh
docker compose up -d --build
```

| Thao tác | Lệnh |
| --- | --- |
| Mở cửa hàng / Cẩm nang | `http://127.0.0.1:8001/` · `http://127.0.0.1:8001/cam-nang/` |
| Tạo tài khoản quản trị | `docker compose exec web python manage.py createsuperuser` |
| Xem nhật ký & email thử | `docker compose logs -f web` |
| Chạy kiểm thử Django | `docker compose exec web python manage.py test` |
| Dừng nhưng giữ dữ liệu | `docker compose down` |

> [!TIP]
> Bản chạy Python (cổng `8000`) lưu dữ liệu trong `db.sqlite3` ngay tại thư mục dự án, còn bản Docker (cổng `8001`) dùng volume SQLite/media riêng biệt. Bạn có thể chạy song song cả hai môi trường mà không xung đột dữ liệu.

---

## 🏗️ Kiến trúc & Tuyến URL

```mermaid
flowchart LR
    B["Trình duyệt (Desktop / Mobile)"] -->|"HTMX 2 / Alpine.js / Tailwind 4"| U["Django URL Router"]
    U --> S["shop (Cửa hàng, Giỏ, Đơn, Tài khoản)"]
    U --> N["news (Cẩm nang chăm cây)"]
    U --> A["Django Admin Nopiko & Báo cáo"]
    S --> SEO["mysite/seo.py & sitemaps.py"]
    N --> SEO
    S --> P["Thanh toán (COD, SePay, VNPAY, ZaloPay)"]
    S --> DB["SQLite / MySQL (+ Auto Backups)"]
    N --> DB
    A --> DB
    DB --> IMG["Pillow (WebP đa cỡ & OG 1200x630)"]
```

### Cấu trúc thư mục chính

```text
ShopNews-Django/
├── mysite/                # Cấu hình (base / dev / prod), URL gốc, SEO, cache & sitemap
├── shop/                  # Ứng dụng cửa hàng: catalog, giỏ hàng, thanh toán, đơn, tài khoản, Admin
├── news/                  # Ứng dụng Cẩm nang chăm cây liên kết hai chiều với sản phẩm
├── templates/             # Layout chung, Spotlight search, menu, lỗi 403/404/500 & Admin override
├── frontend/              # Mã nguồn Tailwind CSS 4, JS (esbuild), Playwright E2E & testserver
├── static/                # Tài sản tĩnh đã build (site.css, site.js, fonts, Lucide sprite, banners)
├── fixtures/demo.json     # Bộ dữ liệu mẫu (58 sản phẩm cây cảnh, 18 bài cẩm nang)
├── docker/                # Cấu hình triển khai sản xuất mẫu
├── docs/                  # Tài liệu kỹ thuật & ảnh chụp giao diện thực tế
└── backups/               # Bản sao cơ sở dữ liệu tự động trên máy cục bộ
```

### Các tuyến URL tiêu biểu

| Đường dẫn | Chức năng |
| --- | --- |
| `/` | Trang chủ, banner, tab sản phẩm nổi bật & kệ sản phẩm vừa xem |
| `/cua-hang/` · `/cua-hang/<slug>/` | Danh mục cây cảnh với bộ lọc giá, phương pháp trồng & sắp xếp |
| `/san-pham/<slug>/` | Chi tiết cây, Mua ngay, báo có hàng, chia sẻ & đánh giá *Verified Buyer* |
| `/cam-nang/` · `/cam-nang/<chuyen-muc>/<slug>/` | Cẩm nang chăm cây, mục lục tự động & gợi ý cây liên quan |
| `/gio-hang/` · `/thanh-toan/` | Giỏ hàng gợi ý mã giảm giá 1 chạm & quy trình đặt hàng đa kênh |
| `/thanh-toan/?mau=1` | Trang thanh toán điền sẵn dữ liệu mẫu để thử nhanh trên localhost |
| `/kiem-tra-don-hang/` | Tra cứu tiến độ đơn hàng bảo vệ thông tin riêng tư người nhận |
| `/lich-su-mua-hang/` · `/doi-mat-khau/` | Quản lý đơn mua (Mua lại / Tự hủy) & đổi mật khẩu khách hàng |
| `/dang-ky/` · `/quen-mat-khau/` | Xác minh email để tạo tài khoản khách hàng và khôi phục mật khẩu |
| `/chinh-sach/` · `/lien-he/` | Chính sách giao hàng / đổi trả động & biểu mẫu tư vấn có bản đồ |
| `/admin/` · `/admin/bao-cao/` | Tổng quan quản trị & trang Báo cáo kinh doanh |
| `/admin/password_reset/` | Gửi liên kết đặt lại mật khẩu đến email của tài khoản có quyền quản trị |
| `/sitemap.xml` · `/robots.txt` | Sơ đồ trang và quy tắc thu thập dữ liệu theo môi trường |

---

## ⚙️ Cấu hình & Phát triển

- **Cấu hình vận hành trực tiếp (khuyến nghị)**: mở **Thông tin cửa hàng** trong Django Admin để đổi thông tin thương hiệu, phí ship, mốc miễn phí giao hàng, số ngày giao, ngưỡng tồn thấp, thanh ưu đãi và liên kết mạng xã hội.
- **Biến môi trường (`.env`)**: sao chép [`.env.example`](.env.example) thành `.env` rồi khởi động lại máy chủ khi cần:
  - Bật `DJANGO_DEBUG_TOOLBAR=1` để kiểm tra truy vấn SQL trên máy cá nhân.
  - Để gửi email thật, đặt `MAIL_MODE=smtp`, kiểm tra `EMAIL_HOST`, `EMAIL_PORT`, `EMAIL_USE_TLS`, điền `EMAIL_HOST_USER`, `EMAIL_HOST_PASSWORD` và địa chỉ gửi `DEFAULT_FROM_EMAIL` do nhà cung cấp chấp nhận. Chỉ lưu thông tin đăng nhập trong cấu hình riêng của máy chủ.
  - **Quên mật khẩu quản trị** tại `/admin/login/` gửi liên kết dùng một lần, có hiệu lực 60 phút, đến email trong hồ sơ nhân viên hoặc quản trị viên đang hoạt động. `ADMIN_EMAIL_RECEIVE` chỉ nhận bản sao thông báo cửa hàng. Khi chạy thử với `MAIL_MODE=console`, tìm liên kết trong cửa sổ chạy Django và giữ kín nội dung thư.
  - **Đăng ký khách hàng** bắt đầu bằng xác minh email. Mỗi liên kết có hiệu lực 24 giờ. Chỉ khi người nhận chọn tên đăng nhập và mật khẩu thành công thì hệ thống mới tạo tài khoản và vô hiệu hóa các liên kết đã gửi cho lần đăng ký đó. Bản ghi chờ hết hạn được dọn khi có yêu cầu mới. Tài khoản có sẵn vẫn đăng nhập như trước.
  - **Giới hạn gửi thư** cho mỗi IP trong 10 phút là 5 yêu cầu khôi phục mật khẩu khách hàng và 12 yêu cầu xác minh đăng ký. Mỗi địa chỉ email có thể nhận mỗi loại liên kết một lần trong 60 giây. Các bộ đếm dùng cache Django. Khi chạy nhiều tiến trình, hãy cấu hình cache dùng chung để áp dụng cùng giới hạn trên toàn hệ thống.
  - **Thông báo đổi mật khẩu** được gửi riêng đến email trong hồ sơ sau khi đổi hoặc đặt lại mật khẩu thành công. Chữ ký email sử dụng thông tin liên hệ trong mục **Thông tin cửa hàng**. Hãy thay dữ liệu mẫu trước khi gửi thư cho khách thật.
  - Chuyển sang MySQL / MariaDB bằng cách cài [`requirements-mysql.txt`](requirements-mysql.txt), đặt `DB_ENGINE=mysql` và thêm `mysqldump` / `mariadb-dump` vào `PATH`.
- **Thử nghiệm thanh toán trực tuyến trên localhost**: tạo `.env.sandbox` theo [hướng dẫn thanh toán](docs/payments.md), sau đó mở `/thanh-toan/?mau=1` (hoặc dùng `CHAY-SANDBOX.bat`, `KET-NOI-SEPAY.bat`, `KET-NOI-VNPAY.bat`).
- **Sửa & đóng gói giao diện (`frontend/`)**: yêu cầu Node.js 22+. Chạy `npm ci` lần đầu, chỉnh tệp trong `frontend/` hoặc Django templates rồi chạy `npm run build` để cập nhật `static/site.css`, `static/site.js` và `static/ui/`.

<details>
  <summary><b>🔧 Các lệnh quản trị &amp; bảo trì thường dùng (Django CLI)</b></summary>
  <br />

  | Lệnh | Công dụng |
  | --- | --- |
  | `python manage.py backup_db` | Tạo bản sao cơ sở dữ liệu thủ công vào `backups/` (tự kiểm tra toàn vẹn) |
  | `python manage.py optimize_images --apply` | Sao lưu và sinh thêm các kích thước ảnh WebP / ảnh chia sẻ Open Graph còn thiếu |
  | `python manage.py setup_shop_staff` | Khởi tạo các nhóm nhân viên còn thiếu, giữ quyền đã tùy chỉnh |
  | `python manage.py send_shop_mail` | Đếm thư đến hạn, chưa gửi thư |
  | `python manage.py reconcile_payments` | Truy vấn và đối soát các giao dịch thanh toán trực tuyến đang chờ |
  | `python manage.py update_demo_content --apply` | Sao lưu và cập nhật nội dung mẫu trên bản cài 58 sản phẩm / 18 bài viết cũ |

</details>

---

## 🧪 Kiểm thử & Hiệu năng

- [Vận hành sau cập nhật](docs/admin.md) bao gồm phân bổ giảm giá, kiểm tra kiện hoàn, gửi lại thông báo và lịch chạy tác vụ.
- [MySQL riêng cho kiểm thử và triển khai](docs/deployment.md#optional-mysql-configuration) hướng dẫn dùng `python -m frontend.testserver --mysql`. Cấu hình mặc định của Playwright vẫn chạy SQLite tạm.
- [Quy trình kiểm thử MySQL](.github/workflows/mysql.yml) có thể chạy thủ công trên GitHub Actions. Cơ sở dữ liệu chỉ tồn tại trong lượt chạy.


Chạy đúng bộ kiểm tra tự động của [GitHub Actions](.github/workflows/tests.yml) (trên Windows thay `.venv/bin/python` bằng `.venv\Scripts\python.exe`):

```sh
python manage.py check
python manage.py makemigrations --check --dry-run
python manage.py migrate --noinput
python manage.py test --noinput
```

Kiểm thử giao diện Desktop & Mobile bằng **Playwright** (dùng cơ sở dữ liệu tạm riêng trên cổng `8029`):

```sh
npm test
```

> Nếu máy đã cài sẵn Google Chrome / Chromium, có thể đặt biến môi trường `PLAYWRIGHT_CHROMIUM_EXECUTABLE_PATH` trỏ tới tệp thực thi thay vì tải lại trình duyệt.

### Chỉ tiêu hiệu năng đã kiểm chứng

| Hạng mục | Ngân sách / Kết quả |
| --- | --- |
| Dung lượng HTML trang chủ (chưa nén) | `< 70 KB` (đã tối ưu tải 8 cây nổi bật theo tab qua HTMX) |
| Truy vấn SQL trên `/`, `/cua-hang/`, `/cam-nang/` | `≤ 10` truy vấn (lần tải lạnh) |
| Truy vấn SQL danh sách `ProductAdmin` | Tối ưu từ `64` xuống **`7` truy vấn** nhờ `select_related` / `prefetch_related` |

Chi tiết số liệu đo đạc và cấu hình cache cục bộ xem tại [`docs/performance.md`](docs/performance.md).

---

## 📚 Tài liệu chuyên sâu

| Tài liệu | Nội dung |
| --- | --- |
| [`docs/database.md`](docs/database.md) | Sơ đồ ERD cơ sở dữ liệu dùng chung cho `shop` và `news` |
| [`docs/payments.md`](docs/payments.md) | Cấu hình & kiểm thử VietQR (SePay), VNPAY IPN, ZaloPay và quy tắc đối soát |
| [`docs/performance.md`](docs/performance.md) | Báo cáo đo hiệu năng, chiến lược cache và kiểm thử truy vấn |
| [`docs/deployment.md`](docs/deployment.md) | Triển khai thực tế trên một máy chủ với Gunicorn, Caddy và HTTPS |
| [`docs/banner.md`](docs/banner.md) · [`docs/image-prompts.md`](docs/image-prompts.md) | Quy chuẩn banner WebP và danh mục ảnh minh họa mẫu |
| [`.github/workflows/tests.yml`](.github/workflows/tests.yml) | Cấu hình CI kiểm tra Django và toàn bộ bộ test tự động |
