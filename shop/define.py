APP_VALUE_STATUS_ACTIVE = "published"
APP_VALUE_LAYOUT_DEFAULT = "list"
APP_VALUE_STATUS_DEFAULT = "draft"
APP_VALUE_STATUS_ORDER_DEFAULT = "order"

APP_PATH_PAGES = "shop/pages/"

APP_VALUE_IMAGE_DEFAULT = "/media/news/images/feed/no-image.png"

TABLE_PLANTING_METHOD_SHOW = "Phương pháp trồng"
TABLE_CATEGORY_SHOW = "Danh mục sản phẩm"
TABLE_PRODUCT_SHOW = "Sản phẩm"
TABLE_CONTACT_SHOW = "Liên hệ"
TABLE_ORDER_SHOW = "Đơn hàng"

APP_VALUE_STATUS_CHOICES = (("draft", "Bản nháp"), ("published", "Đã xuất bản"))

APP_VALUE_LAYOUT_CHOICES = (("list", "Danh sách"), ("grid", "Lưới"))

APP_VALUE_STATUS_ORDER_CHOICES = (
    ("order", "Chờ xác nhận"),
    ("confirm", "Đã xác nhận"),
    ("delivery", "Đang giao hàng"),
    ("failed_delivery", "Giao chưa thành công · Chờ xử lý"),
    ("paid_return", "Đã nhận lại hàng trả trước"),
    ("finish", "Giao thành công"),
    ("returned", "Giao thất bại · Đã nhận lại hàng"),
    ("cancel", "Đã hủy"),
)

SETTING_PRODUCT_TOTAL_ITEMS_SPECIAL_INDEX = 8
SETTING_PRODUCT_TOTAL_ITEMS_LATEST_INDEX = 9
SETTING_PRODUCT_TOTAL_ITEMS_HOT_INDEX = 9
SETTING_PRODUCT_TOTAL_ITEMS_RANDOM_INDEX = 9
SETTING_PRODUCT_TOTAL_ITEMS_RELATED = 6
SETTING_CATEGORY_TOTAL_ITEMS_SIDEBAR = 6
SETTING_PRODUCT_TOTAL_ITEMS_PER_PAGE = 9
SETTING_PRODUCT_TOTAL_ITEMS_LATEST_SIDEBAR = 9
SETTING_PRODUCT_TOTAL_ITEMS_PER_SLIDE = 3
SETTING_CATEGORY_TOTAL_ITEMS_MENU = 6
LOW_STOCK_THRESHOLD = 5
MAX_QUANTITY = 999
SHIPPING_FEE = 25_000
FREE_SHIPPING_FROM = 300_000
DELIVERY_DAYS = 3


ADMIN_SRC_JS = (
    "my_admin/js/jquery-3.6.0.min.js",
    "my_admin/js/slugify.min.js",
    "my_admin/js/general.js",
)

ADMIN_SRC_CSS = {"all": ("my_admin/css/custom.css",)}


NOTIFY_ORDER_SUCCESS = "Đặt hàng thành công"
NOTIFY_CONTACT_SUCCESS = "Cảm ơn bạn đã liên hệ với chúng tôi!"

NOTIFY_ORDER_CHECK_NOT_EXIST = "Không tìm thấy đơn hàng, vui lòng kiểm tra lại mã đơn!"
NOTIFY_ORDER_CHECK_NOT_NULL = "Vui lòng nhập mã đơn!"

NOTIFY_EMAIL_SUBJECT_CONTACT = "Xác nhận liên hệ"
NOTIFY_EMAIL_SUBJECT_ORDER = "Xác nhận đặt hàng"
NOTIFY_EMAIL_SUBJECT_ORDER_STATUS = "Cập nhật trạng thái đơn hàng"
NOTIFY_EMAIL_SUBJECT_RESTOCK = "Sản phẩm bạn chờ đã có hàng lại"
