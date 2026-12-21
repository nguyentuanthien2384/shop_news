# Hiệu năng Nopiko

Đợt kiểm tra ngày 21/12/2026 dùng dữ liệu mẫu với 58 sản phẩm và 18 bài Cẩm nang. Tất cả lượt đo dưới đây dùng phiên khách có giỏ hàng trống.

## Trang chủ

| Chỉ số | Trước | Sau |
| --- | ---: | ---: |
| Thẻ sản phẩm nổi bật trong HTML đầu tiên | 44 | 8 |
| HTML trước khi nén, làm tròn | 138 KB | 56 KB |
| Trung vị thời gian xử lý bằng Django Test Client | 123 ms | 41 ms |
| Truy vấn SQL khi cache trống | 9 | 10 |
| Truy vấn SQL khi mở lại | 9 | 6 |

Thời gian xử lý là trung vị của 9 lượt GET trên máy phát triển sau khi làm nóng cache, chưa tính mạng và trình duyệt. HTML thay đổi nhẹ theo nhóm sản phẩm gợi ý. Lần đầu có thêm một truy vấn để xác định giờ đăng bài kế tiếp. Khi đã có cache, Django kiểm tra mốc thay đổi của thư mục ảnh và dùng lại kích thước ảnh đã đọc.

Với HTTPS qua Caddy, một lượt tải trang chủ truyền khoảng 8,5 KB HTML sau nén gzip. Con số này chỉ tính phần thân HTML. Trình duyệt còn tải CSS, JavaScript, phông chữ và ảnh.

## Lighthouse

| Trang | Thiết bị mô phỏng | Hiệu năng | SEO | LCP | CLS |
| --- | --- | ---: | ---: | ---: | ---: |
| Trang chủ | Máy tính | 100 | 100 | 0,4 s | 0,004 |
| Trang chủ | Điện thoại | 98 | 100 | 1,9 s | 0,004 |
| Cửa hàng | Điện thoại | 99 | 100 | 1,7 s | 0,001 |
| Cây Lưỡi Hổ | Điện thoại | 99 | 100 | 1,5 s | 0,001 |
| Cẩm nang | Điện thoại | 98 | 100 | 2,0 s | 0,001 |
| Bài tưới cây Lưỡi Hổ | Điện thoại | 95 | 100 | 2,0 s | 0,001 |
| Giới thiệu | Điện thoại | 99 | 100 | 2,0 s | 0,004 |
| Liên hệ | Điện thoại | 99 | 100 | 1,2 s | 0 |

Mỗi dòng là một lần đo thành công với Lighthouse 13.9.1 trên HTTPS cục bộ. Django dùng cấu hình production, SQLite riêng và `runserver --nostatic` phía sau Caddy. Giới thiệu dùng Chrome 159, các trang còn lại dùng Chromium 160. Điểm có thể thay đổi theo máy và mạng. Để đánh giá INP và trải nghiệm thực tế cần dữ liệu tương tác từ người dùng khi triển khai.

## Kiểm tra lại

1. Chạy `python manage.py test mysite.test_images mysite.test_performance shop.test_queries` trong môi trường dự án. Các kiểm thử kiểm tra giới hạn truy vấn, kích thước HTML và việc cập nhật ảnh, menu, bài hẹn giờ.
2. Chạy `npm run build` và `npm test`. Khi thử bằng tay, chọn một tab nổi bật, mở một cây rồi bấm Quay lại. Kiểm tra tab, vị trí cuộn và giá hiện tại. Khi tắt JavaScript, liên kết tab mở trang danh mục đầy đủ.
3. Trên bản [triển khai qua Caddy](deployment.md), mở DevTools và đo Lighthouse riêng cho điện thoại, máy tính. Trong Network, kiểm tra `Content-Encoding` trên HTML và CSS, `Cache-Control` trên tệp tĩnh có mã phiên bản, ảnh WebP và giỏ hàng.
4. So sánh các lượt đo trên cùng thiết bị và cùng cấu hình. Kiểm tra độc lập slug cũ chuyển hướng 301, canonical, ảnh chia sẻ và JSON-LD sau khi lọc sản phẩm hoặc chuyển trang bằng HTMX.
