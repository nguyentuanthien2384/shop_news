# Vận hành cửa hàng Nopiko

## Cập nhật và phân quyền

Chạy trong môi trường Python của dự án, từ thư mục có `manage.py`.

```powershell
python manage.py migrate
python manage.py setup_shop_staff
python manage.py check
```

Lệnh tạo nhóm chỉ bổ sung nhóm còn thiếu. Tại **Tài khoản**, bật quyền nhân viên và gán nhóm phù hợp. Không cần cấp quyền quản trị viên toàn hệ thống cho nhân viên vận hành.

| Nhóm | Phạm vi chính |
| --- | --- |
| Nhân viên bán hàng | Xem cây, xác nhận, giao và tra cứu đơn |
| Nhân viên kho | Nhập hàng, kiểm kê, xem biến động và phân loại cây trả về |
| Nhân viên CSKH | Xử lý đơn, hồ sơ, tư vấn, đánh giá, báo hàng và phiếu hậu mãi |
| Kế toán | Đối soát, ghi nhận hoàn tiền, báo cáo, xuất đơn và xem giá nhập |
| Quản lý cửa hàng | Quản lý bán hàng, tồn kho, hậu mãi, ưu đãi, thông tin cửa hàng và bản tin |
| Biên tập viên | Quản lý cẩm nang, liên kết sản phẩm và xem cây |
| Nhân viên cửa hàng | Nhóm có từ trước, xử lý đơn, xuất đơn, liên hệ và xem sản phẩm |

Quyền xuất đơn, xem báo cáo, kiểm kê, đối soát và xác nhận hoàn tiền được tách riêng. Migration giữ quyền xuất CSV cho nhóm cũ còn đúng bộ quyền mẫu. Nếu đã tùy chỉnh nhóm, hãy kiểm tra quyền **Xuất danh sách đơn hàng** trước khi giao việc. Không tự gán tài khoản vào nhóm mới.

## Ngày báo cáo trên MySQL

Cửa hàng tính ngày theo giờ Việt Nam. Đơn đặt lúc 00:00 thuộc ngày mới. Doanh thu theo ngày căn cứ vào giờ giao thành công. Nếu máy chủ MySQL chưa nạp bảng múi giờ, trang bài viết dùng bộ lọc ngày đăng bên cạnh danh sách. Khi máy chủ có dữ liệu múi giờ, Django hiển thị thanh chọn năm, tháng và ngày.

## Xử lý đơn mỗi ngày

- Tổng quan ưu tiên đơn quá hẹn giao, giữ hàng quá 24 giờ khi chờ thanh toán, cần hoàn tiền, giao chưa thành công và phiếu đổi trả đang chờ từ giờ thứ 42 sau giao hàng. Bấm vào số để mở danh sách tương ứng. Kiểm tra giao dịch tại cổng trước khi hủy đơn giữ tồn lâu.
- Với COD, ghi nhận giao thành công khi đã thu đủ tiền. Với đơn trực tuyến, cần có xác nhận thu tiền trước khi giao. Điền đơn vị vận chuyển, mã vận đơn, đường dẫn tra cứu và ngày hẹn nếu có. Người đặt xem được thông tin này trên biên nhận, tra cứu hoặc lịch sử mua hàng.
- Nếu chưa giao được, chọn **Giao chưa thành công · Chờ xử lý**. Lúc gửi lại, chuyển về **Đang giao hàng**. Chỉ xác nhận đã nhận lại khi kiện đã về kho. Hệ thống hoàn số lượng đã trừ một lần. Nếu có cây hỏng hoặc cần chăm sóc, tích **Tách hàng cần kiểm tra** khi nhận lại. Mở **Kiểm tra kiện hoàn** trên đơn hoặc từ tổng quan. Kho phân loại từng dòng từng trừ kho thành bán lại được, cần chăm sóc và hư hỏng. Tổng phải bằng số đã nhận. Chỉ số bán lại được làm tăng tồn và có biến động gắn đơn. Sau khi lưu, dòng đã kiểm tra chỉ được xem. Các kiện đã tách trước migration 0038 cần đối chiếu lịch sử nhập thủ công, hệ thống không tự tạo lại phiếu cho kiện cũ.
- Đơn hủy hoặc nhận lại đã thu tiền sẽ nằm trong mục **Chờ hoàn tiền** đến khi ghi nhận đủ tiền hoàn.
- Trong **Giao dịch thanh toán**, có thể truy vấn nhiều giao dịch, phân công và ghi chú ca cần kiểm tra. Chỉ điền **Kết quả đối soát** khi đã có kết luận. Hệ thống lưu người xử lý và thời điểm, giữ nguyên dữ liệu thu tiền từ cổng. Với giao dịch chờ kiểm tra chưa xác nhận thu tiền, khách thấy kết quả **Đã đối soát · Chưa xác nhận thu tiền**. Ghi chú đối soát chỉ hiển thị trong Admin. Chi tiết trong [hướng dẫn thanh toán](payments.md).

## Đổi trả và hoàn tiền

1. Trong 48 giờ kể từ mốc **Giao thành công**, khách mở biên nhận hoặc lịch sử mua hàng để gửi phiếu cho từng sản phẩm, chọn số lượng, lý do, đổi cây hoặc hoàn tiền và đính kèm ảnh nếu có. Nhân viên nhận qua điện thoại có thể mở đơn và chọn **Lập phiếu**, hoặc vào **Đổi trả và hoàn tiền**, chọn **Thêm vào** rồi nhập mã đơn. Cả hai phía chỉ được chọn các cây còn số lượng có thể đổi trả trong đơn. Khi nhân viên chuyển giữa các đơn, trình duyệt giữ bản nháp lập phiếu riêng cho từng đơn và tài khoản nhân viên.
2. Kiểm tra thời hạn và thông tin trên phiếu, duyệt hoặc từ chối và ghi phản hồi cho khách. Khách có thể xem kết quả trên biên nhận, trang tra cứu trong cùng phiên đặt hàng hoặc lịch sử mua hàng khi đăng nhập. Phiếu được tiếp nhận đúng hạn có thể xử lý sau mốc 48 giờ. Tổng số lượng trên các phiếu chưa bị từ chối không được vượt số đã mua.
3. Ghi nhận tình trạng hàng trả. Chỉ cây bán lại được và từng trừ kho mới được nhập lại khi đóng phiếu. Đổi cây sẽ xuất số cây thay thế cùng sản phẩm. Phiếu đã đóng không cho cập nhật lần nữa.
4. Với đơn trả trước đã hủy hoặc giao không thành công và đã nhận lại hàng, phiếu hoàn tiền không có mục chọn sản phẩm. Kho đã được xử lý tại đơn. Chỉ lập thêm phiếu nếu còn tiền cần hoàn và không có phiếu đang chờ xử lý hoặc đã duyệt.
5. **Cửa hàng thực hiện hoàn tiền tại nhà cung cấp hoặc ngân hàng.** Sau khi kiểm tra giao dịch thành công, kế toán nhập số tiền, mã chứng từ duy nhất và chọn **Đã xử lý**. Hệ thống kiểm tra giới hạn tiền và ghi nhận kết quả. Admin không chuyển tiền.

Ảnh minh chứng nằm trong `private/returns/` dưới thư mục dữ liệu Django. Chỉ tải từ trang quản trị có quyền xem phiếu. Sao lưu thư mục này cùng dữ liệu và ảnh cửa hàng, tránh phục vụ trực tiếp bằng máy chủ web. Bản sao cơ sở dữ liệu không bao gồm tệp ảnh.

## Dữ liệu thử và báo cáo

- Trên localhost có bật sandbox, dùng `/thanh-toan/?mau=1` để thử COD. Đơn online có cấu hình sandbox cũng được đánh dấu thử. **COD từ trang thanh toán thông thường vẫn là đơn thực tế.** Nên dùng cơ sở dữ liệu riêng khi diễn tập.
- Đơn cũ có tiền tố `sandbox:` được đánh dấu thử. Không đoán nguồn các đơn COD cũ, không tự điều chỉnh tồn hay số đã bán trong quá khứ. Nếu đã thử trên kho thật, đối chiếu biến động cũ với kiểm kê.
- Tổng quan lấy đơn thực tế. Báo cáo có thể chọn gồm đơn thử. Tiền hàng tính theo ngày giao, sau giảm giá, không gồm phí giao. Bảng sản phẩm giữ giá trị trước giảm theo đơn. Lãi gộp ước tính trừ tiền hoàn và giá vốn chốt lúc đặt, chỉ hiện khi đủ dữ liệu, chưa tính chi phí vận hành và đổi cây.
- Tỷ lệ hủy tính trên số đơn đặt trong kỳ. Tỷ lệ hoàn COD tính trên số đơn COD đã gửi đi trong nhóm này. Bấm mã giảm giá để xem các đơn áp mã còn hiệu lực, bấm số đã giao để xem riêng đơn hoàn tất. Danh sách yêu thích phản ánh dữ liệu hiện tại.

## Sản phẩm, nội dung và chăm sóc khách

- Dùng cùng **Nhóm biến thể** cho các kích thước và loại chậu của một cây. Mỗi sản phẩm vẫn quản lý giá và tồn riêng. Cây cần chăm sóc hoặc hư hỏng cần để nháp. Dùng bộ lọc **Hiển thị trên cửa hàng** để kiểm tra cả trạng thái sản phẩm và danh mục. Bộ lọc **Cẩm nang chăm cây** cho biết cây đã có bài hướng dẫn công khai hay chưa.
- Có thể ghi nhà cung cấp, giá nhập, ánh sáng, cách tưới, độ khó và số ngày nhắc chăm. Khách được nhắc một lần cho từng dòng hàng nếu đăng ký khi đặt đơn và cây có lịch nhắc.
- Bổ sung ảnh bìa theo mùa tại **Thông tin cửa hàng**. Dùng nút xem trên trang web trong Admin để xem trước nội dung đã lưu, kể cả ảnh bìa chưa đến ngày hiển thị, bài viết hoặc cây nháp.
- Mã giảm giá có thể giới hạn thời gian, lượt dùng, tài khoản và danh mục. Nếu giới hạn danh mục, mức tối thiểu và tiền giảm chỉ tính trên sản phẩm thuộc danh mục đó.
- Hồ sơ mua hàng tính đơn thực tế đã giao. Dưới hai đơn là khách mới, hai đơn là khách quay lại, từ ba đơn là khách thân thiết. Trong **Liên hệ**, chọn người phụ trách, lịch hẹn và đơn liên quan. Ghi chú nội bộ tách khỏi nội dung gửi khách. Chỉ các phản hồi gửi thành công được lưu trong lịch sử gửi.

## Đối chiếu với tài khoản khách hàng

- **Lịch sử mua hàng** cho phép lọc trạng thái và tìm theo mã. Biên nhận hiển thị các lần chuyển trạng thái và thời gian, kể cả giao lại. Từ migration `shop.0036`, mỗi dòng đơn mới lưu kích thước, loại chậu và tên cây khi mua. Không suy đoán quy cách cho đơn cũ. Khi mua lại, giá, quy cách và tồn kho lấy theo sản phẩm hiện tại.
- **Liên hệ về đơn này** điền sẵn thông tin để khách sửa và gắn lời nhắn với đúng đơn. Khách đăng nhập xem các lời nhắn của tài khoản trong **Lịch sử tư vấn**. Đánh dấu đã liên hệ và gửi email trả lời là hai thao tác riêng. Khách không thấy bản nháp hay ghi chú nội bộ.
- Khách mua vãng lai đổi thiết bị có thể tra cứu mã rồi yêu cầu gửi liên kết đến email lưu trong đơn. Liên kết dùng được trong 30 phút. Phiên đã mở liên kết có quyền xem riêng đơn đó. Đăng nhập sau đó không tự gắn đơn hoặc lời nhắn của đơn vào tài khoản.
- **Đổi trả** hiển thị hạn 48 giờ từ lúc giao thành công, số lượng còn được yêu cầu, ngày gửi và ngày đóng. Sau khi lưu trạng thái **Đã duyệt**, **Từ chối** hoặc **Đã xử lý**, hệ thống gửi kết quả đến email trên đơn thật. Chỉ thông báo số tiền đã hoàn khi phiếu hoàn tiền đã xử lý xong. Nếu thư lỗi, kiểm tra lại email và dùng thao tác gửi lại trên danh sách phiếu. Không thực hiện lại giao dịch hoàn tiền.
- **Ưu đãi của tôi** chỉ liệt kê mã bật gợi ý và còn hiệu lực đối với tài khoản. Mã không bật gợi ý vẫn nhập được ở giỏ hàng nếu đủ điều kiện. **Hồ sơ cá nhân** thống kê đơn thật đã giao và trừ số tiền đã hoàn.
- **Quản lý nhận tin** dùng email của tài khoản. Khách vẫn có thể dừng báo hàng khi cây bị ẩn. Trang này chỉ ghi thời điểm đăng ký cho cây ẩn. Dừng báo hàng sẽ xóa đăng ký đang chờ, khách có thể đăng ký lại khi cây được mở bán và hết hàng. Dừng nhận bản tin giữ bản ghi ở trạng thái ngừng nhận.
- **Nhắc chăm cây** hiện ở từng dòng trong chi tiết đơn của Admin. Khách có thể dừng nhắc theo đơn. Kiểm tra ngày dự kiến, trạng thái đã gửi hoặc đã dừng trước khi tư vấn. Hệ thống tạm ngừng nhắc khi cây bị ẩn hoặc có phiếu đang mở hay đã duyệt. Sau xử lý, khách còn giữ cây hoặc đã nhận cây thay thế vẫn được nhắc một lần nếu chưa dừng. Hoàn tiền cho toàn bộ số cây của dòng sẽ dừng nhắc.

## Gửi thư đến hạn

Chạy `python manage.py send_shop_mail` để đếm số lượt báo hàng, nhắc chăm cây và bản tin đến hạn. Lệnh mặc định không gửi thư.

Khi đã cấu hình SMTP, kiểm tra danh sách đăng ký và thay tên miền ví dụ bằng địa chỉ HTTPS của cửa hàng trước khi gửi.

```powershell
python manage.py send_shop_mail --send --base-url https://shop.example
```

Có thể chạy lệnh này theo lịch bằng trình lập lịch sẵn có của máy chủ. Dự án không tự bật lịch. Chế độ console không đánh dấu đã gửi. Khi gặp lỗi SMTP, kiểm tra cấu hình rồi chạy lại để thử các lượt còn thiếu. Bản tin chỉ gửi cho người còn đăng ký tại thời điểm xử lý và đã đăng ký trước hạn gửi. Trong mỗi thư có liên kết xác nhận dừng nhận tin.

## Đơn hàng và ưu đãi sau bản cập nhật 0037–0040

- Đơn mới chốt phần giảm giá theo giá trị các dòng đủ điều kiện khi đặt. Khi trả một phần, hạn mức tính theo số lượng đang xử lý, tiền hàng đã giảm và số dư của đơn. Ví dụ 2 cây giá 190.000đ mỗi cây, giảm 50%, tối đa 95.000đ cho một cây. Phí giao hàng tách riêng với phiếu trả sản phẩm. Đơn trả trước đã hủy hoặc nhận lại cả kiện áp dụng hạn mức toàn bộ tiền thực thu còn lại. Đơn cũ chưa có phân bổ giữ giá dòng lúc mua và trần tiền còn lại của đơn.
- Đơn có số dư hoàn bằng 0 vẫn có thể yêu cầu đổi cây khi còn đủ điều kiện. Không chuyển phiếu đã duyệt về chờ xử lý. Dùng phản hồi giải thích nếu từ chối.
- Mã đã được đơn thực tế sử dụng giữ nguyên tên kể cả khi đơn bị hủy. Tắt mã và tạo mã mới cho chương trình khác. Đơn bị hủy hoặc đã nhận lại vẫn trả lượt như trước. Kiểm tra bộ lọc **Danh mục đang ẩn** nếu ưu đãi chưa xuất hiện.
- Ngày giao dự kiến được lưu khi đặt. Ngày hẹn giao do nhân viên nhập được ưu tiên. Khi thay đổi thông tin vận chuyển, ngày hẹn hoặc trạng thái, có thể tích gửi email. Đơn cũ không có mốc ban đầu giữ trống đến khi nhập ngày hẹn.
- Tại báo cáo, **Tiền hoàn thực hiện trong kỳ** tính theo ngày xử lý thành công của phiếu, gồm cả đơn bị hủy hoặc nhận lại. Bấm số phiếu để kiểm tra. Báo cáo lãi gộp vẫn theo nhóm đơn giao trong kỳ. Không trừ cùng một khoản hoàn lần thứ hai. CSV giữ trống thực thu cho đơn chưa thu tiền, ghi 0 cho đơn đã hoàn hết.
- Khách có thể lưu địa chỉ mặc định khi đặt đơn thực tế từ tài khoản, lọc đơn chờ thanh toán, đang đổi trả hoặc đã hoàn tiền. Khách có thể bỏ lưu cây ẩn và hỏi tiếp từ lịch sử tư vấn. Nhân viên lọc việc chưa liên hệ theo hẹn, người phụ trách và **Của tôi**.
- Khi khách sửa nội dung hoặc sao sau phản hồi, câu trả lời cũ tạm ẩn. Mở bộ lọc **1–2 sao chưa phản hồi hoặc khách đã sửa**, sửa câu trả lời hoặc xác nhận dùng lại. Admin cẩm nang hiển thị cả tổng cây liên kết và số cây công khai.
- Với báo hàng, bộ lọc **Tạm ngừng bán** dành cho cây hoặc danh mục nháp. Đăng ký lại bản tin tính theo thời điểm bật lại gần nhất, không nhận các bản tin cũ xếp lịch trước mốc này.

## Gửi lại và theo dõi lịch

Trong danh sách đơn hoặc phiếu, lọc **Gửi email thành công** theo giá trị không thành công. Chọn các bản ghi cần xử lý rồi chọn **Gửi lại thông báo trạng thái bị lỗi**. Hệ thống gửi trạng thái hiện tại, kể cả khi thư đầu tiên là xác nhận đặt hàng. Đơn thử, bản ghi chưa gửi hoặc đã gửi thành công sẽ được bỏ qua. Nhân viên có quyền sửa tương ứng được gửi lại, kể cả với phiếu đã đóng. Thao tác này không đổi trạng thái đơn, kho hay chứng từ.

Dùng **Gửi lại nhắc chăm cây bị lỗi** ở danh sách đơn sau khi khắc phục lỗi gửi. Lệnh định kỳ cũng thử lại các dòng còn đủ điều kiện. Dấu trống ở lần gửi gần nhất có nghĩa là chưa có dữ liệu ghi nhận.

Cấu hình một lịch trên máy chủ vận hành. Các lệnh dùng chính môi trường của cửa hàng. Chạy `python manage.py send_shop_mail` để đếm trước. Chỉ thêm `--send` cùng tên miền HTTPS sau khi kiểm tra SMTP. Không có lịch nào tự bật khi chạy migration.

| Việc | Chu kỳ gợi ý | Phụ trách |
| --- | --- | --- |
| `reconcile_payments` | Mỗi phút nếu dùng VNPAY hoặc ZaloPay | Kế toán theo dõi giao dịch cần đối soát |
| `send_shop_mail --send --base-url https://shop.example` | Mỗi 10 phút | CSKH theo dõi bản tin, báo hàng và nhắc chăm cây |

Trên Windows, tạo hai tác vụ trong Task Scheduler với chương trình `.venv\Scripts\python.exe` theo đường dẫn tuyệt đối, thư mục bắt đầu là gốc dự án và đối số `manage.py` theo sau bởi lệnh tương ứng. Chọn bỏ qua lượt mới khi lượt trước chưa kết thúc. Kiểm tra **Last Run Time**, **Last Run Result** và **History**.

Trên Linux có thể dùng [mẫu cron](shop.crontab.example). Đổi thư mục, tên miền và tài khoản chạy phù hợp. Kiểm tra thời gian ở đầu mỗi lượt trong tệp nhật ký. Với Docker, thay lời gọi Python bằng `docker compose --env-file .env.production -f compose.production.yaml exec -T web python`, thêm `-f compose.mysql.yaml` trước `exec` nếu dùng cấu hình MySQL. Không tự động hủy đơn chưa đối soát xong.
