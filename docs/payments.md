# Thanh toán đơn hàng

COD luôn có sẵn. Cửa hàng chỉ hiển thị các kênh trực tuyến đã cấu hình và hỗ trợ số tiền của đơn. Mọi kênh dùng tổng tiền sau khi trừ ưu đãi và cộng phí giao hàng do Django tính.

## Thử nhanh trên localhost

Chạy [CHAY-WINDOWS.bat](../CHAY-WINDOWS.bat) hoặc `python start.py`, rồi mở [cửa hàng](http://localhost:8000/). Thêm sản phẩm vào giỏ và chọn **Tiến hành thanh toán**. COD được chọn sẵn. Khi có đủ khóa trong `.env.sandbox`, bạn có thể chọn VietQR, VNPAY hoặc ZaloPay ngay trên cùng trang.

Nếu dùng trực tiếp `python manage.py runserver` và thấy cảnh báo tạm dừng đối soát VNPAY Sandbox vì còn migration, hãy chạy `python manage.py migrate` trong cửa sổ khác với cùng môi trường Python. Tác vụ kiểm tra lại mỗi 10 giây và tự tiếp tục khi cập nhật xong. `CHAY-WINDOWS.bat` và `python start.py` đã có sẵn bước cập nhật này.

Để thử nhanh, mở [đơn mẫu](http://localhost:8000/thanh-toan/?mau=1). Trang điền thông tin người nhận mẫu và thêm một cây Vạn Lộc nếu giỏ trống. Chọn **Thử đơn mẫu khác** sau mỗi lần thử. Giữ cửa sổ máy chủ mở trong lúc thanh toán. Dùng `Ctrl+C` để dừng.

| Phương thức | Cách thử |
| --- | --- |
| COD | Chọn **Đặt hàng** và trả tiền khi nhận hàng. Đơn chỉ ghi nhận đã thu tiền khi nhân viên hoàn tất giao hàng. |
| VietQR qua SePay | Đặt hàng, kiểm tra mã VietQR và chọn **Chuyển khoản thử qua SePay** để tạo giao dịch trong Test Mode. Không quét bằng ứng dụng ngân hàng thật. |
| VNPAY và ZaloPay | Chọn phương thức và bấm **Đặt hàng** để mở cổng sandbox của nhà cung cấp. Chỉ dùng thông tin thử. |

Các phương thức trực tuyến dùng cổng sandbox chính thức. Để thử thanh toán rồi quay lại ShopNews, chỉ cần chạy máy chủ trên máy cá nhân. Khi khách mở lại trang đơn, Django truy vấn các phiên SePay, VNPAY và ZaloPay đang chờ nếu đã đến hạn. Riêng VNPAY có thêm tra cứu nền và [tùy chọn nhận IPN khi đóng tab](#ipn-vnpay-trên-localhost).

**Đơn thử vẫn được lưu trong cửa hàng mặc định.** Đơn trực tuyến dùng cấu hình sandbox và đơn COD đặt từ trang mẫu trên localhost được gắn cờ thử ngay khi tạo. Các đơn này vẫn kiểm tra giá và số lượng có thể đặt, không trừ kho, không tăng số đã bán, không xác thực lượt mua, không tiêu lượt mã, không gửi thư đơn hàng và không tính vào tổng quan thực tế. **Đơn COD từ trang thanh toán thông thường vẫn là đơn thực tế.** Có thể lọc theo môi trường trong Admin. Xem thêm [quy tắc dữ liệu cũ](admin.md). Dữ liệu thử cũ ở `.sandbox/db.sqlite3` vẫn nằm riêng. Nếu cần tạo quản trị viên, chạy `python start.py --admin`.

Trên máy mới, giữ `DJANGO_DEBUG=1`, để trống `PAYMENT_MODE` và `PAYMENT_BASE_URL` trong `.env`, rồi tạo `.env.sandbox` tại thư mục gốc với các khóa và thông tin tài khoản trong bảng cấu hình kênh bên dưới. Chỉ dùng khóa sandbox và tài khoản SePay Test Mode. Các URL cổng thử và địa chỉ localhost được ấn định trong [cấu hình sandbox](../mysite/settings_development.py). Khởi động lại sau khi đổi khóa. Không đưa tệp chứa khóa lên Git.

### Kiểm tra trạng thái đơn trên localhost

Biên nhận, trang tra cứu và lịch sử mua hàng hiển thị riêng tình trạng thu tiền và tiến độ giao hàng. Hãy dùng cùng trình duyệt khi quay lại đơn thử để xem thông tin thanh toán. Khi đăng nhập, trang lịch sử tự kiểm tra các đơn trực tuyến đang chờ và tải lại khi có kết quả mới.

| Kết quả | Thanh toán | Đơn hàng |
| --- | --- | --- |
| VNPAY, ZaloPay hoặc SePay xác nhận đã nhận đủ tiền | Đã thanh toán | Đã xác nhận |
| Cổng xác nhận giao dịch thất bại hoặc đã hủy | Thanh toán thất bại hoặc Đã hủy giao dịch | Giữ nguyên đơn. Có thể thử lại trên cùng mã đơn. |
| VNPAY hết hạn và API tra cứu trả lỗi chung `99` | Phiên hết hạn, chưa xác nhận thanh toán | Giữ đơn. Chỉ chọn **Tạo phiên VNPAY mới** nếu chắc chắn chưa trả tiền. |
| Cổng chưa trả kết quả tin cậy trong các trường hợp khác | Đang xác minh kết quả | Giữ đơn và chờ đối soát. Tránh thanh toán thêm. |
| VietQR nhận sai số tiền | Cần đối soát | Chưa xác nhận đã thu tiền. Tạm dừng chuyển khoản và kiểm tra giao dịch. |
| Đơn COD mới | Thu khi giao hàng | Chờ xác nhận |
| COD giao hàng và thu tiền thành công | Đã thanh toán | Giao thành công |
| COD giao thất bại và cửa hàng đã nhận lại đủ hàng | Chưa thu được tiền COD | Giao thất bại · Đã nhận lại hàng. Đơn thử không thay đổi tồn kho hoặc số đã bán. |
| Chọn **Hủy đơn hàng** rồi **Xác nhận hủy đơn** | Đã hủy · Chưa thu tiền | Đã hủy. Đóng các thao tác thanh toán. |

Với COD, nhân viên cập nhật **Đã xác nhận** rồi **Đang giao hàng** trong trang quản trị. Chỉ chọn **Giao thành công** khi đã nhận đủ tiền. Chọn **Giao thất bại · Đã nhận lại hàng** khi nhận lại đủ hàng chưa thu tiền. Nếu đang chờ giao lại, chọn **Giao chưa thành công · Chờ xử lý** rồi chuyển về **Đang giao hàng** khi gửi lại.

Khi cổng báo lỗi nhập thẻ và vẫn cho nhập lại, ShopNews chờ kết quả chính thức. Đóng tab không đồng nghĩa với hủy giao dịch.

Với đơn trực tuyến, nút hủy đơn chỉ xuất hiện sau khi phiên thanh toán đã đóng và đơn chưa thu tiền. Khi có tiền báo về sau khi phiên cũ đã đóng, cửa hàng đánh dấu giao dịch cần đối soát.

### Thử giao dịch thất bại trên VNPAY và ZaloPay

1. Chọn VNPAY hoặc ZaloPay ở [trang đặt hàng mẫu](http://localhost:8000/thanh-toan/?mau=1) rồi bấm **Đặt hàng**.
2. Giữ trang chọn phương thức thanh toán của cổng mở đến khi hết thời gian (mặc định 15 phút). Không bấm hủy hoặc đóng tab. Chờ cổng tự chuyển về cửa hàng.
3. Biên nhận và tra cứu đơn hiển thị **Thanh toán thất bại** và **Chờ xác nhận**. Chọn nút thanh toán lại để dùng chính đơn đó. Đơn thử không làm thay đổi tồn bán.

VNPAY Sandbox đã trả về mã `15/02` khi phiên hết hạn và `24/02` khi người mua bấm hủy. Lỗi nhập thẻ hoặc OTP hiển thị tại ngân hàng có thể chưa có kết quả cuối cùng. Nếu trang tra cứu đang mở trong tab khác, tải lại để xem kết quả. Biên nhận và lịch sử mua hàng sẽ tự cập nhật khi có kết quả đã xác thực.

Với ZaloPay, cả hết hạn và hủy có thể đưa người mua về với `status=-49`. ShopNews [truy vấn giao dịch](https://docs.zalopay.vn/vi/docs/specs/order-query/) trước khi quyết định. Khi [mã hết hạn `-54`](https://docs.zalopay.vn/vi/docs/developer-tools/knowledge-base/status-codes/) đi cùng kết quả thất bại, không có khoản thu và phiên đã hết hạn, đơn có thể thanh toán lại.

Chạy `npm run test:payment-failures` khi máy chủ đang chạy để kiểm tra đồng thời hai cổng. Lệnh này tạo hai đơn thử trên cơ sở dữ liệu hiện tại và đợi cổng tự trả kết quả.

### Hủy giao dịch và thanh toán lại

- **VNPAY** — Chọn **Quay lại** rồi **Xác nhận hủy**. ShopNews kiểm tra chữ ký và [mã hủy giao dịch của VNPAY](https://sandbox.vnpayment.vn/apis/docs/thanh-toan-pay/pay.html).
- **ZaloPay** — Chọn **Hủy giao dịch**, xác nhận và chọn **Về ngay**. ShopNews chỉ gọi [API hủy](https://docs.zalopay.vn/vi/docs/specs/order-cancel/) khi đã xác minh phiên còn mở và chưa thu tiền. Nếu chưa xác nhận được việc hủy, cửa hàng truy vấn lại. Khi [mã lỗi ngân hàng `-217`](https://docs.zalopay.vn/vi/docs/developer-tools/knowledge-base/status-codes/) đi cùng kết quả thất bại và chưa phát sinh khoản thu, ShopNews cho phép thử lại.
- **VietQR** — Chọn **Hủy giao dịch** trước khi chuyển khoản. ShopNews kiểm tra giao dịch tiền vào ở SePay Test Mode trước khi đóng mã cũ. Chọn **Tạo mã VietQR mới** để thử lại với nội dung mới. Hủy mã trên ShopNews không hoàn tiền hay thu hồi khoản đã chuyển.

Các lệnh `npm run test:vnpay`, `npm run test:zalopay` và `npm run test:sepay` đều thử hủy trước, sau đó thanh toán lại cùng đơn và kiểm tra biên nhận sau khi tải lại trang.

### Chuyển khoản VietQR qua SePay Test Mode

1. Mở [đơn mẫu](http://localhost:8000/thanh-toan/?mau=1), chọn **Chuyển khoản ngân hàng (VietQR)** và bấm **Đặt hàng**.
2. Kiểm tra số tiền và nội dung bắt đầu bằng `NP`. **Không dùng ứng dụng ngân hàng thật để quét mã.** Chọn **Chuyển khoản thử qua SePay**. Máy chủ dùng [SePay CLI](https://developer.sepay.vn/vi/agents/cli/sandbox) tạo giao dịch tiền vào trong Test Mode theo dữ liệu trên mã QR.
3. Biên nhận hiển thị **Đã thanh toán** và **Mã giao dịch SePay Sandbox** sau khi ShopNews đọc lại giao dịch, đối chiếu tài khoản nhận, chiều tiền, nội dung và số tiền. Tìm theo nội dung `NP…` trong danh sách giao dịch Test Mode trên [my.sepay.vn](https://my.sepay.vn/).

Để thử nhận tiền độc lập, giữ trang đơn mở và dùng [Mô phỏng tạo mã VietQR](https://developer.sepay.vn/vi/tien-ich-khac/test-mode/mo-phong-tao-ma-vietqr) trong Test Mode. Chọn đúng tài khoản, nhập số tiền và nội dung của đơn, rồi mô phỏng chuyển khoản ở SePay. Trang đơn kiểm tra giao dịch khoảng 15 giây một lần. Chỉ dùng một trong hai cách tạo giao dịch cho mỗi đơn.

**Kết nối lần đầu hoặc khi hết phiên** trên Windows x64 bằng [KET-NOI-SEPAY.bat](../KET-NOI-SEPAY.bat). Tệp này kiểm tra kết nối, tải [SePay CLI](https://github.com/sepayvn/sepay-cli/releases/tag/v0.1.9) vào `.sandbox/bin` nếu thiếu và kiểm tra mã SHA-256 của tệp tải về. Nếu cần đăng nhập, nhập mã thiết bị trên `my.sepay.vn` và chỉ cấp quyền sandbox. Giữ mọi quyền Production ở trạng thái bỏ chọn. Hồ sơ `shopnews` dùng thư mục riêng `.sandbox/sepay-config`. Không chia sẻ thư mục này. Khóa `SEPAY_API_KEY` trong `.env.sandbox` dùng để xác thực webhook, còn lệnh CLI sử dụng phiên đăng nhập riêng.

Nếu kết nối báo sai tài khoản, kiểm tra `SEPAY_BANK_ID`, `SEPAY_ACCOUNT_NUMBER`, `SEPAY_ACCOUNT_NAME` và `SEPAY_VIRTUAL_ACCOUNT` trong `.env.sandbox` với tài khoản Test Mode đang hoạt động rồi khởi động lại cửa hàng. Hạn mức mỗi giao dịch thử là 1.000 đến 499.000.000 đồng theo [tài liệu SePay](https://developer.sepay.vn/vi/tien-ich-khac/test-mode/mo-phong-giao-dich).

Lệnh `npm run test:sepay` tạo một đơn mẫu và một giao dịch Test Mode trên máy chủ cổng 8000, sau đó kiểm tra biên nhận trước và sau khi tải lại. Cần các gói giao diện và Chromium của Playwright hoặc Google Chrome. Lệnh `npm test` thông thường chỉ dùng dữ liệu cục bộ.

### Thanh toán qua VNPAY Sandbox bằng thẻ NCB

1. Mở [đơn mẫu](http://localhost:8000/thanh-toan/?mau=1) bằng đúng tên miền `localhost` để giữ phiên khi quay về. Chọn **VNPAY** và bấm **Đặt hàng**.
2. Trên `https://sandbox.vnpayment.vn`, chọn **Thẻ nội địa và tài khoản ngân hàng** rồi chọn **NCB**. Chỉ nhập [thông tin thẻ thử do VNPAY công bố](https://sandbox.vnpayment.vn/apis/vnpay-demo/). Số thẻ là `9704198526191432198`, tên chủ thẻ `NGUYEN VAN A`, ngày phát hành `07/15`.
3. Chọn **Tiếp tục**, xác nhận điều khoản nếu được hỏi, nhập OTP thử `123456` và bấm **Thanh toán**. Đợi VNPAY chuyển về ShopNews trong cùng trình duyệt. Biên nhận sẽ hiển thị **Đã thanh toán** và **Mã giao dịch VNPAY Sandbox**.

Khi dùng sandbox trên localhost, ShopNews xác nhận trực tiếp kết quả `00/00` có chữ ký VNPAY khi người mua quay về. Django kiểm tra phiên người đặt, tài khoản nhận, mã tham chiếu, nội dung đơn, số tiền và mã giao dịch. Cửa hàng chạy thật vẫn cần IPN hoặc kết quả tra cứu đã xác thực.

#### IPN VNPAY trên localhost

Để nhận kết quả khi đã đóng tab, đăng ký [URL IPN](https://sandbox.vnpayment.vn/apis/docs/thanh-toan-pay/pay.html) cho đúng mã website thử nghiệm. VNPAY gửi kết quả từ máy chủ của họ, nên địa chỉ IPN phải truy cập được từ Internet. Giữ nguyên Return URL trên `http://localhost:8000`.

Trên máy thử, [shopnews-django.localhost:8000](http://shopnews-django.localhost:8000/) chuyển về cửa hàng tại `localhost:8000` để dùng chung giỏ hàng. Tên miền này chỉ dùng trên máy cá nhân. ShopNews đã đăng ký Merchant TEST với ô **Địa chỉ Website** là `shopnews-django.localhost` (không có giao thức hoặc cổng). Ô **IPN URL** dùng đường dẫn HTTPS đầy đủ của ngrok. Nếu đã đăng ký, dùng thư cấp tài khoản của đúng website. Nếu cần đổi IPN, cập nhật trên tài khoản hiện có hoặc nhờ bộ phận kỹ thuật VNPAY hỗ trợ.

1. Mở [CHAY-WINDOWS.bat](../CHAY-WINDOWS.bat), sau đó mở [KET-NOI-VNPAY.bat](../KET-NOI-VNPAY.bat) một lần. Cần cài ngrok và cấu hình tài khoản ngrok trên máy. Giữ cả hai cửa sổ trong lúc thử.
2. Sao chép toàn bộ URL HTTPS hiển thị, bao gồm `/thanh-toan/vnpay/ipn/` và dấu `/` cuối. Chỉ đường dẫn này được chuyển tiếp, với yêu cầu GET có chữ ký hợp lệ. Mở trực tiếp URL không có chữ ký sẽ nhận `RspCode=97`, điều đó không xác nhận VNPAY đã đăng ký IPN.
3. Nếu được cấp tài khoản SIT, vào [VNPAY Sandbox SIT Testing](https://sandbox.vnpayment.vn/vnpaygw-sit-testing/ipn) và lưu IPN cho đúng `VNPAY_TMN_CODE`. Nếu không có quyền cập nhật, nhờ [kỹ thuật VNPAY](https://sandbox.vnpayment.vn/apis/contact/) gắn IPN cho mã đó. Chỉ khi cần tạo mã thử mới, dùng [mẫu đăng ký Merchant TEST](https://pay.vnpaytest.vn/dev-registration) có ô **IPN URL**. Khi đổi mã và khóa thử trong `.env.sandbox`, khởi động lại cả hai cửa sổ rồi tạo **đơn mới**.
4. Thử bằng `npm run test:vnpay-ipn` sau khi đăng ký. Lệnh tạo một đơn NCB sandbox, chặn chuyển hướng về cửa hàng, đóng tab rồi kiểm tra trạng thái từ phiên khách khác. Nếu có kết quả, lệnh đối chiếu mã giao dịch trên biên nhận. Xem nhật ký máy chủ để phân biệt IPN và tra cứu nền.
5. Dừng đường hầm bằng `Ctrl+C` khi thử xong. Lần sau mở lại, kiểm tra địa chỉ HTTPS còn khớp với cấu hình tại VNPAY.

Khi không có IPN hay kết quả quay về, Django trên localhost tự tra cứu sau khoảng một phút ngay cả khi đã đóng mọi tab. Các lượt tiếp theo cách nhau ít nhất 5 phút. Nếu [API tra cứu trả mã `99`](https://sandbox.vnpayment.vn/apis/docs/truy-van-hoan-tien/querydr%26refund.html) mà thiếu dữ liệu giao dịch, ShopNews giữ đơn chưa xác nhận, đóng liên kết sau khi hết hạn và giãn dần các lượt tra cứu trong tối đa một ngày sau khi hết hạn. IPN hợp lệ đến muộn vẫn được xử lý. Nếu đã trả tiền, hãy giữ biên nhận để đối soát. Chỉ chọn **Tạo phiên VNPAY mới** khi chắc chắn chưa trả tiền.

Để kiểm tra lại các phiên đã hết hạn khi API tra cứu hoạt động trở lại, chạy lệnh sau trong thư mục dự án trên Windows.

```powershell
.venv\Scripts\python.exe manage.py reconcile_payments --recheck-vnpay
```

Lệnh chỉ tra cứu, không tạo giao dịch. Khi nhận được kết quả thành công hợp lệ đến muộn, ShopNews xác nhận đơn nếu chưa có phiên thay thế. Nếu đã có phiên thay thế hoặc đơn đã hủy, cửa hàng đánh dấu giao dịch **Cần đối soát**.

#### Kiểm tra riêng API querydr

Để kiểm tra API trên giao dịch VNPAY Sandbox đã thanh toán gần nhất mà vẫn giữ nguyên dữ liệu, chạy lệnh sau. Có thể thêm `--order MA_DON` để chọn một đơn cụ thể.

```powershell
.venv\Scripts\python.exe manage.py check_vnpay_query
```

Lệnh gọi trực tiếp [API querydr 2.1.0](https://sandbox.vnpayment.vn/apis/docs/truy-van-hoan-tien/querydr%26refund.html). Thời điểm giao dịch lấy từ `vnp_CreateDate` của yêu cầu thanh toán ban đầu theo GMT+7. Mã giao dịch `vnp_TransactionNo` được gửi khi đã biết và không thuộc chín trường ký của yêu cầu. Lệnh chỉ báo thành công khi phản hồi có chữ ký hợp lệ, kết quả `00/00`, loại thanh toán `01` và đúng giao dịch, số tiền, tài khoản, mã tham chiếu.

Nếu HTTP 200 đi cùng `vnp_ResponseCode=99` và không có dữ liệu giao dịch, hãy lưu `vnp_RequestId`, hai mốc thời gian và mã giao dịch để [bộ phận kỹ thuật VNPAY](https://sandbox.vnpayment.vn/apis/contact/) kiểm tra nhật ký. Không gửi khóa bí mật, chữ ký hay URL thanh toán đầy đủ. Lệnh kiểm tra trả mã thoát khác 0 nếu không xác minh được kết quả.

Để kiểm tra tự động, giữ máy chủ chạy ở cổng 8000 rồi chạy `npm run test:vnpay` trong cửa sổ khác. Cần các gói giao diện và Chromium của Playwright hoặc Google Chrome. Lệnh tạo một đơn mẫu mới và thực hiện giao dịch tại VNPAY Sandbox. Bộ `npm test` thông thường không chạy ca này.

### Thanh toán qua ZaloPay Sandbox bằng thẻ ATM

1. Mở [đơn mẫu trên localhost](http://localhost:8000/thanh-toan/?mau=1) trong Chrome trên máy tính. Chọn **ZaloPay** và bấm **Đặt hàng**.
2. Trên **ZaloPay Sandbox** (`qcgateway.zalopay.vn`), chọn **Thẻ/ tài khoản nội địa** rồi **Thẻ ATM**. Dùng [thẻ kiểm thử hợp lệ do ZaloPay công bố](https://docs.zalopay.vn/vi/docs/developer-tools/test-instructions/testing/). Nhập số thẻ `9704540000000062`, tên `NGUYEN VAN A` và ngày phát hành `10/18`. Ô ngày phát hành xuất hiện sau khi nhập số thẻ.
3. Bỏ chọn lưu thông tin thẻ, bấm **Thanh toán** rồi **Tiếp tục thanh toán** nếu được hỏi. Đợi chuyển sang trang ngân hàng thử của ZaloPay.
4. Chỉ trên trang **Simulation** tại `qcsimulatorbankconnector.zalopay.vn`, nhập OTP thử `123456` vào ô **SMS OTP** rồi bấm **Submit**. Trang giả lập này có thể hiện số tiền và đuôi thẻ mẫu khác với đơn. Không nhập thông tin thẻ hoặc OTP thật.
5. Chờ trình duyệt quay về ShopNews. Biên nhận hiển thị **Đã thanh toán** và **Mã giao dịch ZaloPay Sandbox**. ShopNews đối chiếu số tiền từ [API tra cứu ZaloPay](https://docs.zalopay.vn/vi/docs/specs/order-query/) với tổng đơn hàng. Nếu đóng trang sau OTP, mở lại chi tiết thanh toán trong cùng trình duyệt để kiểm tra trước khi thử lại.

Trên localhost, ShopNews dùng đích web HTTPS do cổng sandbox chuyển hướng đến nếu liên kết mở ứng dụng không tương thích với trình duyệt. Khi quay về `/thanh-toan/zalopay/return/`, ShopNews kiểm tra [chữ ký của ZaloPay](https://docs.zalopay.vn/vi/docs/guides/payment-acceptance/payment-gateway/intro/), phiên đặt hàng, mã đơn và số tiền. Tham số `status=1` trên URL không đủ để ghi nhận thanh toán. Nếu kết quả chưa có, trang đơn tiếp tục tra cứu tối đa một lần mỗi 15 giây. Chỉ thử lại sau khi đã xác nhận phiên hết hạn và chưa thanh toán.

Để kiểm thử tự động, giữ máy chủ chạy ở cổng 8000 rồi chạy `npm run test:zalopay`. Lệnh tạo một đơn mẫu mới, đi qua trang ngân hàng thử và kiểm tra mã giao dịch trên biên nhận sau khi tải lại. Cần các gói giao diện và Chromium của Playwright hoặc Google Chrome. Bộ `npm test` thông thường không gọi cổng sandbox.

## Thử với máy chủ HTTPS nhận callback

1. Chạy `python manage.py migrate`. Dùng cơ sở dữ liệu thử riêng. Dự án tự sao lưu cơ sở dữ liệu hiện có trước khi chạy migration.
2. Sao chép phần thanh toán từ [mẫu cấu hình](../.env.example) vào `.env`. Giữ `DJANGO_DEBUG=1` và đặt `PAYMENT_MODE=sandbox`. Dùng thông tin thử do từng nhà cung cấp cấp. Để trống khóa của kênh chưa dùng.
3. Với VNPAY và ZaloPay, đặt `PAYMENT_BASE_URL` thành địa chỉ gốc HTTPS của cửa hàng, ví dụ `https://shop.example.com`. Thêm tên miền vào `DJANGO_ALLOWED_HOSTS`. Dùng cùng tên miền khi đặt hàng và khi quay về để giữ phiên. Chỉ cho dịch vụ ngoài truy cập các đường dẫn cần thiết khi thử cục bộ. Không công khai trang gỡ lỗi.
4. Khởi động lại máy chủ. Mở giỏ hàng và chọn **Tiến hành thanh toán**. Kiểm tra các phương thức thanh toán đã cấu hình. Không chuyển tiền thật trong môi trường này.

Để chạy thử hoàn toàn trên máy với phản hồi mô phỏng và không cần khóa, dùng `python manage.py test shop.test_payments`. Bộ Playwright dùng cơ sở dữ liệu tạm riêng. Chạy `npm run build` rồi `npm test` sau khi cài các phụ thuộc giao diện và Chromium.

## Cấu hình theo kênh

| Kênh | Biến môi trường | Đường dẫn trên tên miền của cửa hàng |
| --- | --- | --- |
| VietQR và SePay | `SEPAY_BANK_ID`, `SEPAY_ACCOUNT_NUMBER`, `SEPAY_ACCOUNT_NAME`, `SEPAY_API_KEY`, tùy chọn `SEPAY_VIRTUAL_ACCOUNT` | POST `/thanh-toan/sepay/webhook/` |
| VNPAY | `VNPAY_TMN_CODE`, `VNPAY_SECRET_KEY`, `VNPAY_URL`, `VNPAY_QUERY_URL` | GET `/thanh-toan/vnpay/ipn/` và GET `/thanh-toan/vnpay/return/` |
| ZaloPay | `ZALOPAY_APPID`, `ZALOPAY_KEY1`, `ZALOPAY_KEY2`, `ZALOPAY_DOMAIN` | POST `/thanh-toan/zalopay/callback/` |

Giữ dấu `/` cuối đường dẫn. Các URL thông báo máy chủ phải nhận được yêu cầu từ nhà cung cấp mà không cần đăng nhập. Mỗi kênh có bước xác thực riêng.

### Chuyển khoản VietQR

Trong [cấu hình webhook SePay](https://docs.sepay.vn/tich-hop-webhooks.html), chọn tiền vào, định dạng JSON và chứng thực API Key. Đặt cùng khóa bí mật trong cấu hình máy chủ. SePay gửi tiêu đề `Authorization: Apikey <khóa>`. Dùng số tài khoản chính trong `SEPAY_ACCOUNT_NUMBER` và khai báo tài khoản ảo riêng nếu có. Đặt mã ngân hàng tương thích VietQR trong `SEPAY_BANK_ID`.

Nội dung chuyển khoản gồm `NP` và 12 chữ số. Đây là mã thanh toán riêng, khác mã đơn hàng 10 ký tự. Dùng đúng mã này khi mô phỏng tiền vào. Bản localhost dùng [ảnh VietQR của SePay](https://developer.sepay.vn/vi/tien-ich-khac/tao-qr-code) từ `vietqr.app`. Cửa hàng thông thường dùng `img.vietqr.io`. Khách cũng có thể đọc các giá trị ngay dưới ảnh. Django chỉ ghi nhận tiền vào đúng tài khoản, mã và số tiền. Webhook có thể được xác nhận đã nhận dù giao dịch không thuộc cửa hàng.

### VNPAY và ZaloPay

Đăng ký URL IPN và URL quay về theo [hướng dẫn VNPAY](https://sandbox.vnpayment.vn/apis/docs/thanh-toan-pay/pay.html). Trong sandbox có thể bỏ trống `VNPAY_QUERY_URL` để dùng [địa chỉ truy vấn mặc định](https://sandbox.vnpayment.vn/apis/docs/truy-van-hoan-tien/querydr%26refund.html).

ZaloPay dùng khóa 1 để [tạo đơn](https://docs.zalopay.vn/docs/specs/order-create/) và [truy vấn kết quả](https://docs.zalopay.vn/docs/specs/order-query/), khóa 2 để [xác thực callback](https://docs.zalopay.vn/docs/specs/callback-api/). Cửa hàng gửi đường dẫn callback và đường dẫn quay lại ngay khi tạo giao dịch.

Trên cửa hàng chạy bằng HTTPS, trang khách quay về chỉ hiển thị kết quả đã lưu. Việc ghi nhận tiền dựa trên thông báo máy chủ hoặc truy vấn đã xác minh. Mỗi phiên thanh toán có hiệu lực 15 phút. Khách có thể tiếp tục phiên cũ từ **Xem thanh toán** trong lịch sử mua hàng hoặc tra cứu ở trình duyệt đã đặt đơn. Nếu cổng chưa trả kết quả cuối cùng, hệ thống giữ phiên để tránh trả tiền hai lần.

## Đối soát và vận hành

Đặt lịch chạy lệnh dưới đây mỗi phút bằng cron hoặc Windows Task Scheduler trong môi trường của ứng dụng khi dùng VNPAY hoặc ZaloPay.

```sh
python manage.py reconcile_payments
```

Với Docker sản xuất, chạy từ thư mục dự án.

```sh
docker compose --env-file .env.production -f compose.production.yaml exec -T web python manage.py reconcile_payments
```

Lệnh kiểm tra tối đa 20 giao dịch mỗi cổng mỗi lượt. ZaloPay bắt đầu sau một phút. VNPAY bắt đầu sau khi phiên hết hạn năm phút. Nếu chưa có kết quả sau 47 giờ, giao dịch được đánh dấu **Cần đối soát**. Với SePay, hãy kiểm tra lịch sử webhook và gửi lại thông báo hợp lệ nếu bị gián đoạn.

Trong Django Admin, tìm theo mã đơn, mã thanh toán hoặc mã giao dịch ở **Giao dịch thanh toán**. Kiểm tra lý do đối soát và đối chiếu với nhà cung cấp trước khi xử lý. Đơn chưa thu tiền trực tuyến không thể chuyển sang **Đang giao hàng**. Đơn thực tế chưa trả tiền vẫn giữ tồn kho đến khi bị hủy. Với đơn đã thu tiền cần hoàn, xử lý tại nhà cung cấp rồi nhập kết quả vào phiếu **Đổi trả và hoàn tiền**. Thao tác đối soát trong Admin duyệt đủ các giao dịch được chọn, kể cả khi chọn nhiều trang. Kết luận đối soát chỉ đóng việc kiểm tra nội bộ.

## Đưa vào sử dụng

- Dùng `DJANGO_DEBUG=0`, `PAYMENT_MODE=live` và bộ khóa chính thức. Với SePay, đổi tiền tố `SEPAY_` thành `SEPAY_LIVE_` cho cả năm biến. Không dùng tài khoản thử có tiền tố `SBSEPAY`.
- Nhập cả hai URL HTTPS chính thức của VNPAY trên tên miền con của `vnpay.vn` theo hồ sơ tích hợp. Đặt `ZALOPAY_DOMAIN=https://openapi.zalopay.vn`. Không dùng lại khóa thử.
- Với Docker, điền [mẫu triển khai](../docker/production.env.example) vào `.env.production`. Compose lấy `PAYMENT_BASE_URL` từ `SITE_DOMAIN`. Nếu chạy trực tiếp, khai báo `PAYMENT_BASE_URL` trong cấu hình máy chủ.
- Kiểm tra thông báo đúng, sai số tiền, gửi lặp và gián đoạn trước khi mở cho khách. Giữ bí mật các khóa và không ghi chúng vào Git. Đối soát các phiên còn chờ trước khi đổi tài khoản hoặc môi trường. Đơn cũ không tự chuyển sang tài khoản mới.
