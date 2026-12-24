# Nopiko • Cửa hàng cây cảnh và cẩm nang chăm cây

Một dự án Django dùng chung cơ sở dữ liệu và trang quản trị cho hai ứng dụng `shop` và `news`. Bản này phù hợp để học, chạy thử và phát triển tiếp trên máy cá nhân. Sản phẩm lấy từ bộ nguồn khóa học năm 2023, kèm bài viết mẫu về cây cảnh.

**Khuyến nghị Python 3.12** (tối thiểu 3.11.5). Sau khi clone kho mã hoặc giải nén ZIP, mở thư mục chứa `manage.py`. Lần đầu cần Internet để cài các gói vào `.venv`. Cấu hình mặc định dùng SQLite, không cần XAMPP, nhập SQL hoặc cấu hình Gmail.

[English](README.md) · [Sơ đồ cơ sở dữ liệu](docs/database.md) · [Hướng dẫn triển khai](docs/deployment.md)

[Cửa hàng trên máy tính](docs/screenshots/storefront.jpg) · [Cửa hàng trên điện thoại](docs/screenshots/shop-mobile.jpg) · [Cẩm nang trên máy tính](docs/screenshots/news.jpg) · [Cẩm nang trên điện thoại](docs/screenshots/news-mobile.jpg)

## Chạy nhanh bằng Docker

Mở Docker Desktop rồi chạy lệnh sau trong thư mục chứa `compose.yaml`.

```powershell
docker compose up -d --build
```

Mở [cửa hàng](http://127.0.0.1:8001/) hoặc [cẩm nang](http://127.0.0.1:8001/cam-nang/). Lần đầu, Docker tạo cơ sở dữ liệu riêng, áp dụng migration và nạp 58 sản phẩm cùng 18 bài cẩm nang mẫu. Tài khoản, giỏ hàng và ảnh tải lên của bản Docker được tách riêng với bản chạy Python ở cổng 8000. Các liên kết hướng dẫn bên dưới dùng cổng 8000. Nếu thử trên Docker, thay bằng 8001.

| Thao tác | Lệnh |
| --- | --- |
| Xem nhật ký và thư đặt lại mật khẩu | `docker compose logs -f web` |
| Tạo quản trị viên trong Docker | `docker compose exec web python manage.py createsuperuser` |
| Chạy kiểm thử | `docker compose exec web python manage.py test` |
| Cập nhật sau khi sửa mã nguồn | `docker compose up -d --build` |
| Dừng Docker, giữ dữ liệu | `docker compose down` |

Nếu đang học và muốn thấy thay đổi ngay khi sửa mã, dùng cách chạy Python bên dưới với `manage.py runserver`. Bản Docker dùng mã nguồn tại lần dựng image gần nhất.

## Chạy trên Windows

1. Nhấp đúp `CHAY-WINDOWS.bat`. Chờ đến khi cửa sổ lệnh hiện địa chỉ máy chủ. Giữ cửa sổ này mở.
2. Mở [cửa hàng](http://localhost:8000/), [cẩm nang](http://localhost:8000/cam-nang/) hoặc [danh sách sản phẩm](http://localhost:8000/cua-hang/).
3. Để quản trị, nhấp đúp `TAO-ADMIN.bat` một lần. Tự đặt tên đăng nhập và mật khẩu. Khi nhập mật khẩu, cửa sổ không hiện ký tự. Đăng nhập tại [trang quản trị](http://localhost:8000/admin/).
4. Nhấn Ctrl+C trong cửa sổ máy chủ để dừng. Lần sau chạy lại `CHAY-WINDOWS.bat`.

Trong PowerShell, có thể chạy trực tiếp các lệnh sau. Trình khởi động ưu tiên Python trong `.venv` nếu đã cài.

```powershell
.\CHAY-WINDOWS.bat --setup
.\CHAY-WINDOWS.bat
```

Lệnh đầu chỉ cài thư viện, tạo bảng và nạp dữ liệu mẫu. Có thể bỏ qua lệnh này vì lệnh thứ hai tự làm các bước đó trước khi chạy máy chủ. Nếu cổng 8000 bận, dùng `.\CHAY-WINDOWS.bat --port 8080`.

Nếu có nhiều bản Python, có thể chọn Python 3.12 khi tạo môi trường lần đầu bằng `py -3.12 start.py --setup`. Nếu dùng uv, chạy `uv run --python 3.12 start.py --setup`. Sau khi cài đặt, chọn `.venv\Scripts\python.exe` làm trình thông dịch trong IDE.

## Chạy trên macOS hoặc Linux

Dùng Terminal trong thư mục chứa `manage.py`. Máy cần có Python 3.12, pip và venv. Nếu lệnh Python trên máy là `python3`, thay `python3.12` trong các lệnh sau.

```sh
python3.12 start.py --setup
python3.12 start.py --admin
python3.12 start.py
```

Bước tạo quản trị viên là tùy chọn. Chỉ cần lệnh cuối để tự cài và chạy trang công khai. Lệnh `--setup` dừng sau khi cài đặt và nạp mẫu. Lệnh `--admin` tạo tài khoản mới.

## Quản lý cửa hàng và cẩm nang

[Trang chủ](http://localhost:8000/) · [Cửa hàng](http://localhost:8000/cua-hang/) · [Cẩm nang](http://localhost:8000/cam-nang/) · [Giới thiệu](http://localhost:8000/gioi-thieu/) · [Liên hệ](http://localhost:8000/lien-he/)

[Menu máy tính](docs/screenshots/navigation.jpg) và [menu điện thoại](docs/screenshots/navigation-mobile.jpg) dùng chung `templates/navigation.html` với chân trang. Trong Cẩm nang, ô tìm kiếm tra tiêu đề bài viết. Ở bốn mục còn lại, ô này tìm sản phẩm.

- Vào [Thông tin cửa hàng](http://localhost:8000/admin/shop/sitesettings/) trong Django Admin để sửa tên, logo, hotline, email, địa chỉ và giờ mở cửa. Cửa hàng, cẩm nang và trang quản trị dùng chung tên và logo. Để trống trường logo để dùng [biểu tượng Nopiko](static/ui/nopiko.svg) trên trang và trên tab trình duyệt.
- Thông tin mẫu của Nopiko gồm địa chỉ Đường Thảo Điền, phường An Khánh, TP. Hồ Chí Minh, số `028 0000 6868`, email `chao@nopiko.example` và giờ mở cửa 08:00–18:00 hằng ngày. Số điện thoại và email chỉ dùng để minh họa. Hãy thay bằng thông tin thật trước khi công khai website.
- Bản đồ và liên kết chỉ đường dùng địa chỉ cửa hàng. Thư xác nhận liên hệ, đặt hàng và đặt lại mật khẩu lấy chữ ký từ cùng mục **Thông tin cửa hàng**. Nếu để trống email, chân trang hiện **Gửi lời nhắn**. Nếu để trống giờ mở cửa, trang Liên hệ đề nghị gọi trước. Cấu hình gửi thư và địa chỉ nhận bản sao `ADMIN_EMAIL_RECEIVE` được quản lý riêng.
- Vào [bài viết](http://localhost:8000/admin/news/article/) và chọn **Cây liên quan**. Mỗi bài có thể gắn với nhiều sản phẩm. Chi tiết cây hiển thị tối đa 3 bài mới nhất đã đến ngày đăng. Bài viết, sản phẩm và danh mục tương ứng phải ở trạng thái **Published**.
- Khi cập nhật bản mẫu cũ còn 4 chuyên mục tin tổng hợp, chạy `python manage.py migrate` rồi `python manage.py init_demo --guides` một lần trong môi trường dự án. Lệnh kiểm tra dữ liệu, sao lưu, chuyển chuyên mục cũ sang nháp, nạp 5 chuyên mục cùng 18 bài và chuẩn hóa tên danh mục cây. Giá, tồn kho, đơn hàng và tài khoản được giữ nguyên. Bản cài mới tự nạp cẩm nang qua `init_demo`. Với volume Docker cũ, [bổ sung ảnh mẫu](#ảnh-sản-phẩm-và-bìa-cẩm-nang) trước khi chuyển.

### Đường dẫn và slug

Các trang dùng chữ thường, không dấu, phân cách từ bằng dấu gạch ngang và kết thúc bằng `/`. Dùng `{% url %}` cho trang cố định và `get_absolute_url` cho danh mục, sản phẩm, bài viết.

| Nội dung | Ví dụ |
| --- | --- |
| Danh mục cây | [Cây văn phòng](http://localhost:8000/cua-hang/cay-van-phong/) |
| Sản phẩm | [Cây Lưỡi Hổ](http://localhost:8000/san-pham/cay-luoi-ho/) |
| Chuyên mục | [Chăm sóc cây](http://localhost:8000/cam-nang/cham-soc-cay/) |
| Bài viết | [Tưới cây Lưỡi Hổ](http://localhost:8000/cam-nang/cham-soc-cay/tuoi-cay-luoi-ho-the-nao-de-tranh-ung-re/) |
| Tìm kiếm | [Tìm bài về sen](http://localhost:8000/cam-nang/tim-kiem/?keyword=sen) |

Trong Django Admin, để trống **Slug** để tạo từ tên hoặc nhập cụm từ ngắn khi tạo mới. Nếu trùng, Django thêm `-2`, `-3`… Riêng `tim-kiem` được dành cho trang tìm bài. Sau lần lưu đầu, trường này chỉ đọc để giữ địa chỉ khi sửa tên.

Đường dẫn sản phẩm độc lập với danh mục. Khi chuyển chuyên mục của bài viết, liên kết trước đó dẫn đến địa chỉ mới. Các đường dẫn `.html` cũ của nội dung đang công khai chuyển hướng với mã 301 cho GET và 308 cho POST để giữ dữ liệu biểu mẫu. Tham số tìm kiếm, lọc và phân trang được giữ lại.

### Biên tập sản phẩm và Cẩm nang

- **Sản phẩm** có tóm tắt ngắn đặt cạnh giá. Trong TinyMCE, dùng H3 cho các mục nhỏ dưới tiêu đề “Thông tin sản phẩm”. Ghi rõ đặc điểm nhận biết, chỗ đặt và cách chăm phù hợp với kiểu trồng. Giá và tồn kho lấy từ các trường riêng.
- **Bài viết** bắt đầu bằng một đoạn văn trả lời câu hỏi chính. Đoạn đầu dùng cho thẻ xem trước và mô tả SEO mặc định. Dùng H2 cho từng phần, H3 khi cần chia nhỏ. Chọn **Cây liên quan** để tạo liên kết hai chiều theo slug. Mẫu trang đã hiển thị H1.
- **Nổi bật** trên trang chính Cẩm nang lấy tối đa 5 bài đã đến ngày đăng. Trong [quản lý bài viết](http://localhost:8000/admin/news/article/), chọn **Nổi bật → Có** và đặt **Thứ tự**. Số nhỏ đứng trước, nếu bằng nhau thì ưu tiên bài mới hơn. Khi đủ 5 bài, 3 bài đầu vào khung ảnh lớn và 2 bài sau vào các ô nhỏ.
- **Đáng chú ý** hiển thị một bài. Chọn **Đáng chú ý → Có** trong Admin để ưu tiên bài này. Nếu chọn nhiều bài, hệ thống dùng cùng cách sắp xếp với Nổi bật và bỏ qua các bài đã vào nhóm đó. Các vị trí trống của Nổi bật được bổ sung bằng bài mới, giữ riêng bài Đáng chú ý đã chọn. Nếu chưa chọn, thanh Đáng chú ý lấy bài mới nhất còn lại.
- **Cây gợi ý** hiển thị tối đa 3 sản phẩm đang công khai và bỏ qua cây hết hàng. Trang chính Cẩm nang và Tất cả bài viết ưu tiên cây nổi bật, bán chạy. Trang chuyên mục và kết quả tìm kiếm chỉ lấy cây gắn với các bài phù hợp, ưu tiên bài mới. Chuyên mục có slug `khuyen-mai-su-kien` ưu tiên cây đang giảm giá.
- **Trong từng bài viết**, khung gợi ý chọn cây khác cùng danh mục sản phẩm với những cây đã gắn ở ô **Cây liên quan**. Khung ưu tiên danh mục xuất hiện nhiều nhất, tên bắt đầu bằng hai từ chung của các cây trong bài và cây từng xuất hiện trong cùng chuyên mục. Nếu chưa gắn cây hoặc không có cây phù hợp, khung tự ẩn.
- **Bài viết liên quan** hiển thị tối đa 4 bài khác, ưu tiên bài có chung cây, tiếp đến là chung danh mục sản phẩm, rồi cùng chuyên mục. Khi các bài có cùng mức độ khớp về cây, bài cùng chuyên mục đứng trước, sau đó mới xét ngày đăng từ mới đến cũ. Chỉ những cây và danh mục sản phẩm đang công khai mới được dùng để đối chiếu.
- **Bài viết gần đây** hiển thị tối đa 5 bài mới nhất toàn Cẩm nang. Trang chính bỏ qua các bài trong **Nổi bật** và **Đáng chú ý**. Trang chuyên mục và tìm kiếm bỏ qua những bài trong danh sách ở trang hiện tại. Trang chi tiết bỏ qua bài đang đọc và các bài đã có trong **Bài viết liên quan**. Các khung tự ẩn khi không có bài phù hợp.
- **Chuyên mục trên trang chính Cẩm nang** hiển thị tối đa 2 bài, ưu tiên bài chưa xuất hiện trong **Nổi bật**, **Đáng chú ý** hoặc **Bài viết gần đây**. Nếu còn thiếu, hệ thống bổ sung bài mới nhất cùng chuyên mục. Chuyên mục chưa có bài công khai sẽ tự ẩn. Liên kết **Xem thêm** chỉ xuất hiện khi có từ 3 bài công khai.
- **Danh mục cây và chuyên mục** có ô giới thiệu ngay trong Admin. Đoạn này xuất hiện dưới H1 và làm mô tả SEO mặc định. Để trống nếu chưa có nội dung phù hợp.

Bản cài mới dùng dữ liệu trong [demo.json](fixtures/demo.json). Với bản mẫu cũ đã có 58 cây và 18 bài Cẩm nang, chạy `python manage.py migrate` rồi `python manage.py update_demo_content` để xem số mục dự kiến thay đổi. Lệnh `python manage.py update_demo_content --apply` sao lưu trước khi ghi và giữ nguyên slug, giá, tồn kho, ảnh, các ô giới thiệu và SEO đã nhập. Lệnh dừng nếu tên, slug, nội dung hoặc liên kết khác bộ mẫu được hỗ trợ. Khi đó, hãy đối chiếu và biên tập các mục cần thiết trong Admin.

Trước khi bán, xác nhận tên thương mại, giống cây, ảnh và kiểu trồng với nhà vườn. Có thể tra cứu hướng dẫn của RHS về [Lưỡi Hổ](https://www.rhs.org.uk/plants/sansevieria), [cây mọng nước](https://www.rhs.org.uk/plants/types/cacti-succulents/houseplants/growing-guide), [Trầu Bà](https://www.rhs.org.uk/plants/epipremnum/growing-guide) và [bố trí cây trên ban công](https://www.rhs.org.uk/garden-design/roof-gardens-balconies) khi cập nhật Cẩm nang.

### Ảnh sản phẩm và bìa Cẩm nang

Trong Admin, chọn một ảnh gốc và nhập **Mô tả hình ảnh** bằng tiếng Việt. Chẳng hạn, “Cây Vạn Lộc lá hồng xen xanh trong chậu trắng đặt trên nền cỏ”. Để trống để dùng tên sản phẩm hoặc bài viết. Khi thay ảnh, nhớ kiểm tra lại mô tả.

- **Sản phẩm** nên có ảnh vuông rõ cả cây và chậu, cạnh từ 1.000 px. 40 sản phẩm giữ ảnh cũ. 18 sản phẩm có nhãn **Ảnh minh họa** dùng ảnh tạo bằng ImageGen. Thay bằng ảnh thật của cửa hàng trước khi bán. Khi tải ảnh mới lên, nhãn tự biến mất.
- **Bài viết** nên dùng bìa ngang 1.200 × 750 px, chủ thể ở giữa để vẫn rõ khi cắt ảnh chia sẻ. Xem [36 tệp ảnh mới và các câu lệnh tạo ảnh](docs/image-prompts.md).
- Django lưu ảnh gốc theo slug, thêm mã riêng mỗi lần thay ảnh. Pillow tự xoay theo EXIF và tạo WebP cho ảnh nhỏ, thẻ và trang chi tiết. Các mức chiều rộng là 160, 480, 1.000 px cho cây và 240, 640, 1.200 px cho bài. Ảnh nhỏ giữ độ phân giải hiện có. GIF dùng khung đầu tiên.
- Trang chi tiết dùng WebP cho dữ liệu có cấu trúc và JPEG cho Open Graph, Twitter. Ảnh chia sẻ có kích thước 1.200 × 630 px khi nguồn đủ lớn. Thay ảnh không đổi slug hay URL trang.

Bản cài mới tự tạo các kích thước qua `init_demo`. Với volume Docker cũ, chép các tệp gốc còn thiếu được liệt kê trong [demo.json](fixtures/demo.json) từ `media/shop/images/product/` và `media/news/images/article/` vào đúng thư mục tương ứng dưới `/app/media/`. Giữ các tệp và quyền ghi của người dùng `shopnews` trong volume.

Với dữ liệu đã có, chạy lần lượt trong môi trường Django của dự án.

```sh
python manage.py migrate
python manage.py optimize_images
python manage.py optimize_images --apply
```

Lệnh kiểm tra chỉ đọc dữ liệu công khai. Khi có thay đổi, `--apply` sao lưu cơ sở dữ liệu và nén các ảnh gốc cần xử lý vào `backups/`. Lệnh chỉ chuyển ảnh mẫu cũ khi mã, slug, đường dẫn và nội dung tệp còn khớp. Ảnh tự tải lên được giữ nguyên và được tạo thêm các bản còn thiếu. Có thể chạy lại sau khi khôi phục ảnh gốc. Nếu thiếu cả ảnh hiển thị và ảnh gốc, trang dùng ảnh dự phòng.

### SEO và chia sẻ liên kết

Trong Django Admin, mở một sản phẩm, danh mục cây, bài viết hoặc chuyên mục rồi mở **Thông tin SEO**. Hai ô đều có thể để trống. Hệ thống dùng tên hiện tại làm tiêu đề, thêm tên cửa hàng và lấy mô tả từ tóm tắt sản phẩm, đoạn đầu bài viết hoặc lời giới thiệu danh mục. Sửa SEO vẫn giữ nguyên tên hiển thị và slug.

- Các trang công khai dùng chung địa chỉ chuẩn, tiêu đề và mô tả khi mở trực tiếp, chia sẻ liên kết hoặc chuyển trang bằng HTMX. Trang 2 trở đi giữ `?page=2` trong địa chỉ chuẩn. Sắp xếp, mã theo dõi và tham số tư vấn được bỏ khỏi địa chỉ này.
- Kết quả tìm kiếm, bộ lọc giá và phương pháp trồng, giỏ hàng, thanh toán, tài khoản và đơn hàng có `noindex, follow`. [Sitemap](http://localhost:8000/sitemap.xml) gồm năm trang chính và các danh mục, sản phẩm, chuyên mục, bài viết công khai đã đến ngày đăng.
- Dữ liệu có cấu trúc lấy thông tin cửa hàng, đường dẫn điều hướng, giá đang bán, tồn kho nếu có theo dõi và các đánh giá đang hiển thị. Xem mã nguồn trang để kiểm tra thẻ `application/ld+json`.
- [robots.txt](http://localhost:8000/robots.txt) chặn thu thập dữ liệu khi bật `DEBUG`. Trên máy chủ chính thức, kiểm tra tên miền HTTPS, thông tin liên hệ, nội dung mẫu và ảnh trước khi gửi `/sitemap.xml` trong Google Search Console. Có thể dùng Rich Results Test để kiểm tra một trang sản phẩm và một bài viết.

## Phát triển giao diện

Cửa hàng và Cẩm nang dùng chung Django Templates, Tailwind CSS 4, Alpine.js, HTMX, Swiper và biểu tượng Lucide. Các tệp CSS, JavaScript, biểu tượng và phông chữ đã có sẵn trong `static/`. Chạy bằng Python hoặc Docker như hướng dẫn ở trên mà không cần cài Node.js.

Khi sửa giao diện, dùng Node.js 22 trở lên và chạy `npm ci` ở thư mục gốc lần đầu. Chỉnh mã trong `frontend/` và các thư mục template. Chạy `npm run build` sau khi sửa JavaScript, CSS hoặc thêm lớp Tailwind vào HTML. Lưu kèm thay đổi ở `static/site.css`, `static/site.js` và `static/ui/`. [Banner trang chủ](docs/banner.md) được lưu riêng ở dạng WebP.

Để kiểm thử trình duyệt, chuẩn bị môi trường Python như hướng dẫn ở trên rồi chạy `npx playwright install chromium` và `npm test`. Bộ kiểm thử tự mở máy chủ ở cổng 8029 và kiểm tra đường dẫn SQLite tạm trước khi nạp dữ liệu mẫu. Email chỉ in ra console và các nguồn tin trực tuyến được tắt. Có thể đặt `PLAYWRIGHT_CHROMIUM_EXECUTABLE_PATH` trỏ tới tệp thực thi Chromium có sẵn.

## Trải nghiệm trên máy tính và điện thoại

- Cửa hàng mặc định xếp theo **Mới nhất** (sản phẩm được thêm gần đây trước). Khách có thể xếp theo giá thực bán, gỡ riêng từ khóa, khoảng giá hoặc phương pháp trồng. Khi gỡ một tiêu chí, danh sách về trang đầu và giữ các lựa chọn còn lại. Thẻ cây chỉ hiển thị điểm và số đánh giá công khai.
- Trên điện thoại, khi cuộn khỏi nút mua chính, thanh mua nhanh dùng chung số lượng với biểu mẫu sản phẩm. Ảnh phóng to chỉ được mở khi bấm nút kính lúp. Giỏ hàng và thanh toán dùng cùng một phần tổng tiền. Danh sách cây trong bước thanh toán có thể thu gọn.
- Giỏ hàng hiển thị số tiền còn thiếu để được miễn phí vận chuyển. Khi số lượng còn 1, dùng nút **Xóa** để bỏ cây khỏi giỏ. Trang thanh toán hiển thị tổng tiền đã bao gồm phí giao hàng trước khi khách đặt đơn.
- Cẩm nang ước tính thời gian đọc theo 200 từ/phút. Dùng tiêu đề cấp 2 trong trình soạn thảo để bài có từ ba mục tự hiện mục lục. Liên kết tư vấn từ trang sản phẩm dùng `?cay=<slug>` để điền sẵn lời nhắn và hiển thị cây đang hỏi.

## Cách chuyển trang và cập nhật giỏ hàng

Trang chủ dựng tối đa 8 cây của một tab nổi bật. Chọn tab khác để HTMX lấy riêng lưới cây từ URL danh mục. Trình duyệt lưu slug danh mục và vị trí cuộn trong lịch sử. Khi quay lại, Django đọc lại giá, tồn kho và danh mục đang được phép hiển thị. Khi tắt JavaScript, liên kết mở trang danh mục đầy đủ.

Django vẫn xử lý URL, đọc dữ liệu và trả về HTML. Tệp `templates/base.html` dùng `hx-boost` để HTMX thay nội dung trang khi bạn mở liên kết nội bộ hoặc gửi biểu mẫu. Trình duyệt giữ nguyên tài liệu, cập nhật địa chỉ và tiêu đề. Trang quản trị Django và các liên kết ra ngoài vẫn mở theo cách thông thường.

HTMX 2.0.11 nằm trong `static/vendor/htmx/`. Chạy dự án chỉ cần các bước cài đặt Python ở trên. Khi tắt JavaScript, các liên kết và biểu mẫu Django vẫn gửi yêu cầu theo cách truyền thống.

| Muốn tìm hiểu | Tệp nên đọc |
| --- | --- |
| Bố cục, điều hướng, giỏ hàng trượt và bộ lọc trên điện thoại | `templates/base.html`, `templates/header.html`, `frontend/app.js` |
| Màu sắc, phông chữ, bố cục dùng chung và từng chuyên trang | `frontend/app.css`, `frontend/common.css`, `frontend/shop.css`, `frontend/news.css` |
| Tìm sản phẩm, lọc giá và phân trang | `shop/views/catalog.py`, `shop/templates/shop/pages/category/` |
| Tính giá và cập nhật giỏ hàng | `shop/cart.py`, `shop/views/cart.py`, `shop/templates/shop/pages/cart/` |
| Đánh giá sản phẩm | `shop/models/review.py`, `shop/views/catalog.py`, `shop/templates/shop/pages/share/reviews.html` |
| Theo dõi và trừ tồn kho | `shop/models/product.py`, `shop/views/orders.py` |
| Mã giảm giá và tổng tiền | `shop/models/coupon.py`, `shop/cart.py`, `shop/templates/shop/pages/share/totals.html` |
| Đặt hàng, lịch sử mua hàng, tra cứu và liên hệ | `shop/models/order.py`, `shop/views/orders.py` |
| Đăng ký, đăng nhập và quên mật khẩu | `shop/views/accounts.py`, `shop/forms.py`, `shop/templates/shop/pages/account/` |
| Hồ sơ và thông tin giao hàng | `shop/models/customer_profile.py`, `shop/forms.py`, `shop/views/accounts.py` |
| Thêm và bỏ yêu thích | `shop/models/favorite.py`, `shop/views/catalog.py`, `shop/templates/shop/pages/share/favorite-button.html` |
| Xem bài viết, chuyên mục và cây liên quan | `news/views.py` |

Để xem cách HTMX hoạt động, mở công cụ dành cho nhà phát triển của trình duyệt (F12), chọn **Network** rồi mở [danh sách sản phẩm](http://localhost:8000/cua-hang/). Gõ “Vạn Lộc” và dừng khoảng 300 ms. Trong mục **Fetch/XHR**, chọn yêu cầu tìm kiếm và xem **Response**. Django chỉ trả về phần danh sách và bộ lọc. Khi bạn mở trực tiếp cùng URL trong tab mới, Django trả về cả trang.

## Tài khoản khách hàng

Khách có thể đặt hàng mà không cần đăng nhập. Trên cả điện thoại và máy tính, bấm biểu tượng hình người cạnh trái tim ở góc trên bên phải để mở menu tài khoản.

1. Mở [Đăng ký](http://localhost:8000/dang-ky/), nhập tên đăng nhập, email và mật khẩu hai lần. Mỗi email chỉ dùng để đăng ký một tài khoản khách hàng.
2. Sau khi đăng ký, dùng **tên đăng nhập** và mật khẩu ở [Đăng nhập](http://localhost:8000/dang-nhap/). Giỏ hàng được giữ lại khi đăng nhập. Nếu vào từ giỏ hàng hoặc trang thanh toán, bạn sẽ quay lại trang đó.
3. Khi chọn **Đăng xuất**, Django kết thúc phiên hiện tại, bao gồm giỏ hàng và mã đơn gần nhất. Tài khoản quản trị vẫn đăng nhập tại [Django Admin](http://localhost:8000/admin/).

### Hồ sơ, đơn mua và sản phẩm yêu thích

Sau khi đăng nhập, bạn có thể thử lần lượt ba mục ở đầu trang.

- Bấm **tên tài khoản** để mở [Hồ sơ cá nhân](http://localhost:8000/ho-so-ca-nhan/). Lưu họ tên, số điện thoại và địa chỉ. Tên đăng nhập và email khôi phục chỉ hiển thị để bạn kiểm tra. Khi thanh toán, bạn có thể sửa thông tin người nhận cho riêng đơn đó.
- Chọn **Đơn mua** để xem [Lịch sử mua hàng](http://localhost:8000/lich-su-mua-hang/). Mỗi đơn hiển thị mã, ngày đặt, trạng thái, số lượng, đơn giá lúc đặt và tổng tiền. Mở **Thông tin người nhận** để xem địa chỉ. Django chỉ gắn đơn mới với tài khoản đang đăng nhập lúc đặt hàng. Đơn cũ và đơn đặt khi chưa đăng nhập vẫn [tra cứu bằng mã](http://localhost:8000/kiem-tra-don-hang/), kể cả khi email nhận hàng trùng với email tài khoản.
- Bấm **trái tim** trên ảnh sản phẩm để thêm hoặc bỏ yêu thích. Khi đang lọc sản phẩm, HTMX chỉ cập nhật nút vừa bấm. Mở [Yêu thích](http://localhost:8000/san-pham-yeu-thich/) để xem các sản phẩm đã lưu còn hiển thị trong cửa hàng. Sản phẩm vừa lưu xuất hiện đầu tiên. Nếu được yêu cầu đăng nhập, hãy bấm lại trái tim sau khi quay về.

### Đánh giá sản phẩm

Mở trang chi tiết sản phẩm sau khi đăng nhập. Trong **Đánh giá sản phẩm**, chọn từ 1 đến 5 sao, thêm nhận xét nếu muốn rồi bấm **Gửi đánh giá**. Mỗi khách hàng có một đánh giá cho mỗi sản phẩm và có thể cập nhật ngay tại đây. Mọi người đều xem được tên đăng nhập, số sao và nhận xét công khai. Quản trị viên có thể bỏ chọn **Hiển thị** trong **Đánh giá sản phẩm** để ẩn đánh giá và loại điểm đó khỏi điểm trung bình.

### Thử đặt lại mật khẩu

1. Mở [Quên mật khẩu](http://localhost:8000/quen-mat-khau/) và nhập email đã đăng ký.
2. Với `MAIL_MODE=console` mặc định, Django in nội dung thư trong cửa sổ máy chủ. Tìm dòng chứa `/dat-lai-mat-khau/`, sao chép toàn bộ liên kết và mở trong trình duyệt. Nếu dùng SMTP, kiểm tra hộp thư đã đăng ký. Trang xác nhận hiển thị cùng một thông báo dù email có khớp với tài khoản hay không.
3. Nhập mật khẩu mới hai lần rồi đăng nhập lại. Liên kết có hiệu lực trong 1 giờ và hết hiệu lực sau khi đổi mật khẩu thành công. Không chia sẻ liên kết này.

Chạy riêng các bài kiểm thử tài khoản trên Windows bằng `.venv\Scripts\python.exe manage.py test shop.test_accounts shop.test_profile shop.test_order_history shop.test_favorites`.

## Thanh toán và phí giao hàng

**Thử trên localhost** bằng [CHAY-WINDOWS.bat](CHAY-WINDOWS.bat). Mở [cửa hàng](http://localhost:8000/) hoặc [đơn mẫu 215.000đ](http://localhost:8000/thanh-toan/?mau=1). Khi đã có đủ khóa trong `.env.sandbox`, trang thanh toán tự bật VietQR qua SePay Test Mode, VNPAY Sandbox và ZaloPay Sandbox cùng với COD. Đơn thử được lưu chung với đơn của cửa hàng. Xem [hướng dẫn thanh toán](docs/payments.md).

Nếu đóng tab VNPAY trước khi quay lại, máy chủ tự tra cứu giao dịch. Để nhận thông báo kể cả khi API tra cứu gặp lỗi, dùng [KET-NOI-VNPAY.bat](KET-NOI-VNPAY.bat) và [đăng ký IPN VNPAY Sandbox](docs/payments.md#ipn-vnpay-trên-localhost).

Khách có thể đặt hàng trực tiếp hoặc đăng nhập để điền sẵn thông tin nhận hàng. Chọn **Tiến hành thanh toán**, kiểm tra số lượng, địa chỉ, ghi chú và phương thức thanh toán rồi bấm **Đặt hàng**. Cửa hàng mặc định thu tiền khi nhận cây (COD).

Khách có thể mở **Xem thanh toán** từ lịch sử mua hàng hoặc kết quả tra cứu của chính mình. Nhân viên kiểm tra trạng thái đã thu tiền trước khi giao hàng. Quản trị viên tra cứu mã giao dịch và các trường hợp cần đối soát trong **Giao dịch thanh toán**.

Các giá trị dùng chung nằm trong [shop/define.py](shop/define.py).

| Cấu hình | Giá trị mặc định | Áp dụng |
|---|---:|---|
| `SHIPPING_FEE` | 25.000đ | Giỏ có sản phẩm và tiền hàng sau giảm dưới mốc miễn phí |
| `FREE_SHIPPING_FROM` | 300.000đ | Miễn phí từ đúng mốc này, tính sau khi áp mã |
| `DELIVERY_DAYS` | 3 | Số ngày giao hàng dự kiến kể từ khi đặt |

[shop/cart.py](shop/cart.py) tính tiền hàng theo giá bán hiện tại, trừ ưu đãi rồi cộng phí giao hàng. Ví dụ, một cây 190.000đ dùng mã giảm 10% còn 171.000đ. Cộng 25.000đ phí giao hàng, khách trả **196.000đ**. Nếu số tiền giảm thấp hơn phí phát sinh do mất ưu đãi giao hàng, hệ thống cảnh báo để khách có thể gỡ mã. Giỏ trống có tổng tiền bằng 0.

Django kiểm tra lại giỏ khi nhận đơn. Nếu sản phẩm, số lượng, giá, ưu đãi hoặc phí thay đổi, khách cần kiểm tra lại. Mỗi lần xác nhận cùng một giỏ có mã duy nhất để tránh tạo đơn trùng. Đơn thành công giữ giá từng dòng, số tiền giảm, phí giao hàng và tổng thanh toán đã chốt. Chọn **Sao chép** để lưu mã đơn hoặc mở **Kiểm tra đơn hàng**. Khi dùng `MAIL_MODE=console`, thư xác nhận chỉ xuất hiện trong cửa sổ máy chủ.

Với cơ sở dữ liệu có sẵn, chạy `python manage.py migrate` trước khi dùng phiên bản này. Migration `0020_order_shipping_and_checkout` giữ nguyên tiền của đơn cũ và để trống các khoản chưa ghi nhận. Kiểm tra phí và thời gian giao hàng phù hợp với cửa hàng trước khi mở bán.

## Xử lý đơn hàng trong Django Admin

Mở [Tổng quan cửa hàng](http://localhost:8000/admin/). Bấm một ô để xem danh sách tương ứng. Số đơn hôm nay tính theo ngày đặt. Số đơn giao xong và tiền hàng tháng này tính theo ngày giao thành công, theo giờ Việt Nam. Chỉ quản trị viên cấp cao thấy tiền hàng đã giao, bằng tổng thanh toán sau giảm giá trừ phí giao hàng. Đơn chưa có ngày giao thành công không được cộng vào số này.

1. Trong [Đơn hàng](http://localhost:8000/admin/shop/order/), tìm mã, người nhận, điện thoại hoặc email. Mở đơn và đối chiếu sản phẩm, số lượng, ưu đãi, phí vận chuyển và số tiền cần thu.
2. Chọn bước kế tiếp rồi lưu. Quy trình COD đi từ **Chờ xác nhận → Đã xác nhận → Đang giao hàng → Giao thành công**. Chỉ bước cuối tăng số đã bán. Nhân viên có thể bổ sung ghi chú nội bộ. Lịch sử xử lý ghi thời điểm, người thực hiện và trạng thái trước và sau mỗi lần chuyển.
3. Chỉ hủy ở hai bước đầu và phải nhập lý do. Kho được hoàn đúng một lần cho các dòng đã trừ kho và vẫn theo dõi tồn. Với COD đang giao, nếu chưa thu tiền và đã nhận lại đủ hàng, chọn **Giao thất bại · Đã nhận lại hàng** để hoàn kho một lần. Nếu còn chờ giao lại, giữ **Đang giao hàng**. Đơn đã hủy, đã nhận lại hàng hoặc giao thành công không thể mở lại.
4. Thông tin người nhận, từng dòng hàng và các khoản tiền chỉ cho xem. Ghi chú nội bộ và lý do hủy không xuất hiện trên trang khách hàng. Django Admin không cho xóa đơn.

Sau khi chạy `python manage.py migrate`, các đơn mới giữ tên sản phẩm tại thời điểm đặt. Migration `shop.0021_store_operations` dùng tên hiện có cho dòng hàng cũ và không suy đoán lịch sử kho hay ngày hoàn tất. Với đơn trước migration 0020, kiểm tra tồn thực tế khi hủy vì chưa có dữ liệu về việc trừ kho.

## Quản lý tồn kho

Vào [Sản phẩm](http://localhost:8000/admin/shop/product/), chọn cây rồi mở **Nhập hàng và kiểm kê**. Người có quyền sửa sản phẩm mới được cập nhật kho. Với sản phẩm mới, có thể điền tồn ban đầu ngay khi tạo.

| Trạng thái | Số lượng | Xử lý |
| --- | --- | --- |
| Chưa theo dõi | Trống | Vẫn cho đặt hàng. Kiểm kê số có thể bán trước khi bắt đầu theo dõi. |
| Hết hàng | 0 | Vẫn hiển thị cây, ngừng nhận đơn mới cho cây này. |
| Sắp hết hàng | 1 đến 5 | Hiện số còn lại và cảnh báo trên trang chi tiết. |
| Còn hàng | Trên 5 | Có thể mua trong giới hạn của giỏ và số còn lại. |

Ngưỡng cảnh báo nằm ở `LOW_STOCK_THRESHOLD` trong [shop/define.py](shop/define.py). Giỏ hàng không giữ chỗ. Khi khách đặt thành công, Django lưu đơn, trừ kho đang theo dõi và ghi biến động trong cùng một giao dịch.

- **Kiểm kê** nhận tổng số có thể bán sau khi đếm. Ví dụ, hệ thống báo 6 nhưng đếm được 4 thì nhập 4.
- **Nhập hàng** cộng số mới nhận. Nếu còn 4 và nhập thêm 3 thì nhập 3, tồn sau là 7.
- Ghi lý do mỗi lần cập nhật. Nếu có thay đổi trong lúc mở biểu mẫu, tải lại và kiểm tra lại số lượng. Mở [Biến động tồn kho](http://localhost:8000/admin/shop/stockmovement/) để đối chiếu theo sản phẩm hoặc mã đơn. Lịch sử chỉ cho xem.

## Mã giảm giá

1. Trong [Mã giảm giá](http://localhost:8000/admin/shop/coupon/), tạo mã ví dụ `XANH10`. Chọn **Phần trăm (%)**, nhập `10` vào **Mức giảm** và bật **Đang áp dụng**. Với **Số tiền (đ)**, nhập số đồng muốn giảm. **Đơn tối thiểu** là giá trị đơn tối thiểu. Để **Hết hạn ngày** trống nếu không giới hạn thời gian, hoặc chọn ngày cuối cùng được dùng mã.
2. Thêm 2 Cây Vạn Lộc vào giỏ hàng. Nhập `xanh10` rồi bấm **Áp dụng**. Với giá mẫu, tạm tính là 380.000đ, giảm 38.000đ và còn 342.000đ. Khách chưa đăng nhập cũng dùng được mã. Để thay mã, bấm **Gỡ mã** rồi nhập mã khác.
3. Kiểm tra tổng tiền ở trang thanh toán. Hệ thống tính giảm trên giá đang bán, làm tròn đến đồng và giới hạn mức giảm bằng giá trị giỏ hàng. Mỗi đơn dùng một mã. Nếu mã hết hiệu lực trước khi đặt hàng, hãy gỡ mã trong giỏ. Đơn đã đặt giữ nguyên mã và số tiền giảm ngay cả khi quản trị viên sửa hoặc xóa mã.

Chạy kiểm thử trên Windows bằng `.venv\Scripts\python.exe manage.py test shop.test_reviews shop.test_stock shop.test_coupons shop.test_checkout shop.test_operations shop.test_permissions`.

## Kiểm tra nhanh chức năng

- Mở [Cây Vạn Lộc](http://localhost:8000/san-pham/cay-van-loc/), chọn 2 cây và thêm vào giỏ. Với giá mẫu, tổng tiền là 380.000đ.
- Bấm biểu tượng túi ở đầu trang để mở giỏ hàng trượt. Tăng số lượng lên 3 rồi giảm về 2. Tổng tiền trong giỏ và số lượng ở đầu trang cùng thay đổi. Chọn **Xem trang giỏ hàng** để mở trang đầy đủ.
- Tới trang đặt hàng, dùng thông tin giả và email `demo@example.invalid`. Lưu mã đơn hiện sau khi gửi. Nhập mã ở [Kiểm tra đơn hàng](http://localhost:8000/kiem-tra-don-hang/). Chỉ phiên vừa đặt đơn hoặc tài khoản đã đặt đơn mới thấy thông tin người nhận. Những người khác có mã đơn chỉ thấy mã, ngày và trạng thái.
- Trong quản trị, mở mục **Đơn hàng**, tìm theo mã, tên hoặc số điện thoại và đổi trạng thái đơn. Lưu lại cùng trạng thái sẽ giữ nguyên số lượng.
- Vào [Liên hệ](http://localhost:8000/lien-he/) để gửi thử lời nhắn, sau đó kiểm tra mục **Liên hệ** trong quản trị.
- Vào [Tìm bài viết](http://localhost:8000/cam-nang/tim-kiem/), tìm “Lưỡi Hổ”. Mở bài hướng dẫn tưới, chọn cây ở cuối bài rồi nhấn **Tư vấn về Cây Lưỡi Hổ** để điền sẵn lời nhắn.

## Phân quyền trong cửa hàng

Dự án dùng tài khoản, nhóm và quyền có sẵn của Django. Trình khởi động tự chạy `manage.py setup_shop_staff` sau khi tạo bảng. Lệnh này tạo nhóm **Nhân viên cửa hàng** một lần, giữ nguyên quyền đã chỉnh sửa và không tự gán người dùng vào nhóm.

| Vai trò | Thao tác |
| --- | --- |
| Quản trị viên (superuser) | Quản lý dữ liệu, tài khoản và quyền trong Django Admin. |
| Nhân viên cửa hàng | Xem sản phẩm và chi tiết đơn hàng, cập nhật trạng thái, ghi chú nội bộ và xử lý liên hệ. Nhóm này không cấp quyền sửa giá, điều chỉnh kho, xem nhật ký kho, xóa đơn hoặc quản lý tài khoản. |
| Khách hàng | Đăng ký tại cửa hàng, quản lý hồ sơ và sản phẩm yêu thích, xem đơn mua của mình. |

Để thử vai trò nhân viên, đăng nhập [Django Admin](http://localhost:8000/admin/) bằng tài khoản quản trị. Tạo người dùng riêng, bật **Staff status**, chọn nhóm **Nhân viên cửa hàng** và lưu. Giữ **Superuser status** tắt. Quyền cấp riêng và quyền từ các nhóm khác có thể mở rộng phạm vi trên.

## Dữ liệu và cấu hình

| Thành phần | Chức năng |
| --- | --- |
| `mysite/` | Cấu hình chung và tuyến URL |
| `shop/`, `news/` | Mã Python, giao diện, quản trị, migration và kiểm thử |
| `fixtures/demo.json` | 88 bản ghi và 65 liên kết sản phẩm với phương pháp trồng |
| `backups/` | Bản sao cơ sở dữ liệu trên máy, nằm ngoài môi trường Python |
| `media/` | Ảnh sản phẩm, bài viết và ảnh dự phòng |
| `static/` | CSS, JavaScript, phông chữ và ảnh giao diện |
| `news/rss_sample.json` | 50 tiêu đề và liên kết VnExpress lưu tháng 5/2023 |

Lần chạy đầu tạo `.venv/`, `.local-key` và `db.sqlite3`. Lệnh `init_demo` chỉ nạp mẫu nếu các bảng ứng dụng còn trống. Tài khoản quản trị do bạn tự tạo trên từng máy. Khi cần làm lại từ đầu, clone hoặc giải nén sang một thư mục mới.

Git bỏ qua `.env`, khóa cục bộ, cơ sở dữ liệu, ảnh tải lên mới và các bản ảnh tự tạo. Kho mã đã chứa ảnh gốc của bộ mẫu trong `media/`. Nếu sửa hoặc xóa ảnh mẫu qua quản trị, Git vẫn ghi nhận thay đổi ở các tệp này. Hãy sao lưu cả cơ sở dữ liệu và `media/` trước khi thay đổi.

**Không nhập tệp SQL cũ vào bản này.** Lịch sử migration Shop trong bản SQL khác với mã nguồn. Dữ liệu ứng dụng đã chuyển sang `fixtures/demo.json`. Dùng cơ sở dữ liệu mới cho lần cài đầu.

### Sao lưu cơ sở dữ liệu

Các lệnh Django của dự án tự tạo bản sao trước khi thay đổi dữ liệu. Cơ chế này áp dụng khi chạy trực tiếp, qua `CHAY-WINDOWS.bat`, `start.py` hoặc Docker.

| Thao tác | Bản sao |
| --- | --- |
| `migrate` có migration cần áp dụng, chỉ định ứng dụng hoặc quay về phiên bản cũ | `before-migrate-…` |
| `loaddata` với một hoặc nhiều tệp | Một bản `before-loaddata-…` trước khi nạp tệp đầu tiên |
| `init_demo` | Dùng cùng bước sao lưu của `loaddata`. Nếu đã có dữ liệu, lệnh bỏ qua cả nạp mẫu và sao lưu. |
| `optimize_images --apply` | Sao lưu cơ sở dữ liệu và tạo riêng tệp ZIP chứa ảnh gốc sắp xử lý. |
| `python manage.py backup_db` | Bản `manual-…` theo yêu cầu |

Trên Windows có thể tạo bản sao thủ công từ thư mục dự án bằng `.venv\Scripts\python.exe manage.py backup_db`. Lệnh in đường dẫn sau khi lưu thành công. Tên tệp chứa ngày giờ Việt Nam và một chuỗi riêng để phân biệt các lần chạy gần nhau. Khi sao lưu thất bại, Django dừng trước khi thực hiện thao tác. Nếu thấy tệp `.partial` sau khi máy tắt đột ngột, hãy dùng bản đã hoàn tất trước đó.

SQLite lưu tệp `.sqlite3` trong thư mục `backups/` cạnh cơ sở dữ liệu, mặc định cùng cấp với `manage.py`. Docker lưu vào `/data/backups/` trong volume dữ liệu. Mỗi bản SQLite được kiểm tra bằng `PRAGMA integrity_check`. Lần khởi tạo chưa có cơ sở dữ liệu, SQLite trong bộ nhớ, `migrate --plan`, `migrate --check` và `migrate` thông thường khi không có migration mới đều không tạo bản sao.

**Nếu nạp nhầm dữ liệu**, hãy tạm dừng ghi, sao lưu trạng thái hiện tại rồi chọn bản `before-loaddata-…` ngay trước sự cố. Kiểm tra trên bản sao riêng trước khi phục hồi. Ưu tiên lấy lại những bản ghi cần thiết để tránh làm mất đơn hàng phát sinh sau đó. Chạy lại `loaddata demo` sẽ nạp lại dữ liệu mẫu.

Git và Docker build bỏ qua thư mục sao lưu. Các bản sao chứa dữ liệu riêng tư và được giữ lại cho tới khi bạn dọn dẹp. Bản sao cơ sở dữ liệu không bao gồm `media/` hay `.env`. Tệp ZIP của `optimize_images` chỉ chứa các ảnh gốc trong lần xử lý đó. Hãy giữ thêm một bản ở nơi an toàn ngoài máy, đặc biệt trước khi xóa thư mục dự án hoặc volume Docker.

### Tùy chọn MySQL hoặc MariaDB

Mặc định cứ dùng SQLite. Muốn dùng MariaDB, hãy tạo một cơ sở dữ liệu trống dùng `utf8mb4`, ví dụ `shop_news`, và một tài khoản có quyền tạo và sửa bảng trong cơ sở dữ liệu đó. Bản kiểm thử dùng MariaDB 11.8.9.

1. Chạy `python start.py --setup` một lần ở cấu hình SQLite để tạo môi trường, hoặc tự tạo `.venv` bằng `python -m venv .venv`.
2. Trên Windows chạy `.venv\Scripts\python.exe -m pip install -r requirements-mysql.txt`. Trên macOS/Linux chạy `.venv/bin/python -m pip install -r requirements-mysql.txt`. Nếu pip phải biên dịch mysqlclient, máy cần bộ công cụ biên dịch, pkg-config và thư viện phát triển MySQL/MariaDB.
3. Sao chép `.env.example` thành `.env`. Đặt `DB_ENGINE=mysql`, điền `DB_NAME`, `DB_USER`, `DB_PASSWORD`, `DB_HOST` và `DB_PORT`.
4. Thêm `mysqldump` cho MySQL hoặc `mariadb-dump` cho MariaDB vào `PATH`. Tài khoản kết nối cần có quyền xuất dữ liệu. Bản sao được lưu dưới dạng `.sql` trong `backups/` thuộc `DJANGO_DATA_DIR`, mặc định là thư mục dự án.
5. Chạy lại trình khởi động để tạo bảng và nạp mẫu trên cơ sở dữ liệu mới. Tạo quản trị viên riêng ở cơ sở dữ liệu đó. Việc đổi cấu hình không chuyển các thay đổi từ SQLite sang MariaDB.

### Thư xác nhận và nguồn tin

Nếu muốn thay đổi cấu hình, sao chép `.env.example` thành `.env` và khởi động lại máy chủ sau khi sửa.

- `MAIL_MODE=console` chỉ in nội dung thư ra cửa sổ máy chủ. Chỉ dùng dữ liệu giả khi thử. Muốn gửi thật, đặt `MAIL_MODE=smtp` và điền các trường `EMAIL_*`, `DEFAULT_FROM_EMAIL`. Trường `ADMIN_EMAIL_RECEIVE` là địa chỉ nhận bản sao ẩn của thư đặt hàng và liên hệ, có thể bỏ trống. Thư đặt lại mật khẩu chỉ gửi cho khách hàng.
- Cẩm nang sử dụng bài viết trong Django. Các trang RSS cũ vẫn mở được bằng đường dẫn trực tiếp, với dữ liệu mẫu VnExpress khi `LIVE_RSS=0`. Cẩm nang không gọi dịch vụ giá vàng hoặc tiền điện tử.

- Bản đồ Google và liên kết tới báo gốc phụ thuộc mạng. Phông chữ Be Vietnam Pro và Lora được phục vụ từ máy chủ Django khi chạy cục bộ.

## Phát triển và kiểm thử

Sau khi bạn push mã lên GitHub, [workflow kiểm thử](.github/workflows/tests.yml) sẽ chạy trên Linux với Python 3.12 và SQLite. Mở thẻ **Actions** trong repository để xem kết quả từng bước. Bạn cũng có thể mở pull request hoặc chạy thủ công trong thẻ này.

Sau khi cài đặt, chạy các lệnh dưới đây bằng Python trong `.venv`. Trên Windows dùng `.venv\Scripts\python.exe` thay cho `.venv/bin/python`.

```sh
.venv/bin/python manage.py check
.venv/bin/python manage.py makemigrations --check --dry-run
.venv/bin/python manage.py test
.venv/bin/python manage.py runserver
```

Lệnh cuối bật tự tải lại khi sửa mã. Khi kiểm thử với MySQL/MariaDB, Django cần quyền tạo và xóa cơ sở dữ liệu kiểm thử riêng. Dùng SQLite cho việc kiểm thử nếu tài khoản không có quyền đó.

### Đo số truy vấn SQL

Trình khởi động cài `requirements-dev.txt`, bao gồm [Django Debug Toolbar](https://django-debug-toolbar.readthedocs.io/en/stable/installation.html). Để xem số truy vấn, đặt `DJANGO_DEBUG=1` và `DJANGO_DEBUG_TOOLBAR=1` trong `.env`, khởi động lại rồi mở trực tiếp trang cần đo tại `127.0.0.1`. Chọn mục **SQL**. Khi dùng xong, đặt lại `DJANGO_DEBUG_TOOLBAR=0` rồi khởi động lại. Thanh công cụ chỉ dành cho máy cá nhân.

Với SQLite mẫu, khách chưa đăng nhập và giỏ trống, khi đo từng trang riêng với cache trống rồi mở lại ngay, số truy vấn lần lượt là 9 và 6 cho Trang chủ, 8 và 5 cho Cửa hàng, 10 và 5 cho Cẩm nang, 3 và 0 cho mỗi trang Giới thiệu và Liên hệ. Số thực tế thay đổi theo dữ liệu và những trang đã mở trước đó.

Trong `shop/admin.py`, `select_related("category")` lấy danh mục cùng sản phẩm. `prefetch_related("planting_methods")` lấy các phương pháp trồng cho cả danh sách trong một truy vấn. Xem `shop/test_queries.py` để biết cách đếm và kiểm tra truy vấn.

### Hiệu năng và bộ nhớ đệm

Xem [kết quả đo và cách kiểm tra lại](docs/performance.md) trên bộ mẫu 58 sản phẩm và 18 bài Cẩm nang.

Dự án dùng bộ nhớ đệm cục bộ của Django. Thông tin cửa hàng được giữ tối đa 30 phút, menu 15 phút và danh sách bài mới 5 phút. Khi lưu hoặc xóa trong Admin, Django xóa dữ liệu liên quan sau khi giao dịch thành công. Với bài hẹn giờ, cache danh sách bài mới hết hạn chậm nhất vào giờ đăng. Giá, tồn kho, giỏ hàng và danh sách yêu thích luôn lấy theo yêu cầu hiện tại.

Thông tin về các kích thước ảnh được lưu tối đa 24 giờ. SEO và giao diện dùng chung kết quả đọc ảnh. ALT vẫn lấy từ bản ghi hiện tại. Nếu thay banner gốc trong `static/ui/`, chạy `python frontend/build_banners.py` trong môi trường dự án và giữ các bản WebP mới cùng mã nguồn.

Chạy `python manage.py test mysite.test_performance shop.test_queries` để kiểm tra giới hạn HTML, truy vấn, cache, giờ đăng bài và thông tin mua hàng. Dùng `npm test` để kiểm tra cả desktop và mobile. Khi đo Lighthouse, dùng cấu hình triển khai HTTPS với Caddy. Cổng 8000 chạy trực tiếp bằng Django dành cho phát triển.

### Kiểm tra dữ liệu

- Hồ sơ, liên hệ và thanh toán dùng chung quy tắc số điện thoại từ 8 đến 15 chữ số. Có thể dùng dấu cộng ở đầu, dấu cách, dấu chấm hoặc dấu gạch ngang. Địa chỉ tối đa 500 ký tự, lời nhắn tối đa 2.000 ký tự.
- Giá bán phải lớn hơn 0. Giá khuyến mãi, nếu nhập, phải lớn hơn 0 và thấp hơn giá gốc.
- Ảnh mới trong trang quản trị sản phẩm và bài viết phải là JPEG, PNG, WebP hoặc GIF có đuôi tệp khớp với nội dung, tối đa 5 MB và 20 triệu điểm ảnh.

## Trước khi đưa lên mạng

Bản Docker trên máy dùng `compose.yaml`. Nếu đã có máy chủ và tên miền, xem [hướng dẫn triển khai riêng bằng Gunicorn và Caddy](docs/deployment.md) cùng [tệp cấu hình mẫu](docker/production.env.example). Bản triển khai dùng cơ sở dữ liệu riêng và không tự nạp bản ghi mẫu. Đừng dùng thông tin thật khi chạy thử với email in ra màn hình.

`mysite/settings.py` chọn cấu hình theo `DJANGO_DEBUG`. Cấu hình dùng chung ở `settings_base.py`. Máy cá nhân dùng `settings_development.py` theo mặc định. Để kiểm tra `settings_production.py`, dùng một môi trường riêng có HTTPS.

1. Cài thư viện từ `requirements.txt`. Đặt `DJANGO_DEBUG=0`, `DJANGO_SECRET_KEY` ngẫu nhiên riêng cho máy chủ và `DJANGO_ALLOWED_HOSTS` gồm các tên miền cụ thể, phân cách bằng dấu phẩy. Đặt `MAIL_MODE=smtp` và cấu hình gửi thư để tránh in thông tin khách hàng và liên kết đặt lại mật khẩu vào nhật ký.
2. Chạy `python manage.py migrate`, `python manage.py setup_shop_staff`, `python manage.py collectstatic` và `python manage.py check --deploy` trong môi trường đó. Cấu hình triển khai chuyển HTTP sang HTTPS và yêu cầu cookie phiên, CSRF qua HTTPS.
3. HSTS mặc định có hiệu lực một giờ. Hai cảnh báo `security.W005` và `security.W021` nhắc kiểm tra phạm vi tên miền con và tùy chọn preload. Chỉ bật `DJANGO_HSTS_INCLUDE_SUBDOMAINS` sau khi mọi tên miền con đều dùng HTTPS. Cân nhắc `DJANGO_HSTS_PRELOAD` và tăng `DJANGO_HSTS_SECONDS` theo [hướng dẫn HSTS của Django](https://docs.djangoproject.com/en/5.2/ref/middleware/#http-strict-transport-security).
4. Dùng máy chủ WSGI hoặc ASGI phù hợp. Cấu hình phục vụ tệp tĩnh, giới hạn dung lượng tải lên ở máy chủ web và tách tệp người dùng khỏi mã thực thi. Chỉ cấp quyền sửa nội dung HTML và nguồn RSS cho người tin cậy. Xem [danh sách kiểm tra triển khai Django](https://docs.djangoproject.com/en/5.2/howto/deployment/checklist/).

Trước khi kinh doanh, hãy [kiểm tra cổng thanh toán và lịch đối soát](docs/payments.md), kiểm tra thương hiệu, nội dung, ảnh và thay thông tin liên hệ mẫu bằng thông tin của cửa hàng. Không đưa `.env`, khóa cục bộ, thư thử hay dữ liệu khách hàng lên kho mã công khai.
