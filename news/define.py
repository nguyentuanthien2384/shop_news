APP_VALUE_STATUS_ACTIVE = "published"
APP_VALUE_LAYOUT_DEFAULT = "list"
APP_VALUE_STATUS_DEFAULT = "draft"
APP_PATH_PAGES = "pages/"

APP_VALUE_IMAGE_DEFAULT = "/media/news/images/feed/no-image.png"


TABLE_CATEGORY_SHOW = "Chuyên mục"
TABLE_ARTICLE_SHOW = "Bài viết"
TABLE_FEED_SHOW = "Nguồn tin"

APP_VALUE_STATUS_CHOICES = (("draft", "Bản nháp"), ("published", "Đã xuất bản"))

APP_VALUE_LAYOUT_CHOICES = (("list", "Danh sách"), ("grid", "Lưới"))

SETTING_ARTICLE_TOTAL_ITEMS_SPECIAL = 5

SETTING_ARTICLE_TOTAL_ITEMS_CATEGORY_INDEX = 2

SETTING_ARTICLE_TOTAL_ITEMS_PER_PAGE = 8

SETTING_ARTICLE_TOTAL_ITEMS_RELATED = 4

SETTING_ARTICLE_TOTAL_ITEMS_RANDOM = 3

SETTING_ARTICLE_TOTAL_ITEMS_RECENT = 5

SETTING_PRODUCT_TOTAL_ITEMS_SIDEBAR = 3

PROMOTION_CATEGORY_SLUG = "khuyen-mai-su-kien"

SETTING_PRICE_COIN_TOTAL_ITEMS = 5

SETTING_PRICE_GOLD_TOTAL_ITEMS = 5

SETTING_FEED_TOTAL_ITEMS_SIDEBAR = 5

SETTING_CATEGORY_TOTAL_ITEMS_SIDEBAR = 5

SETTING_API_LINK_PRICE_COIN = "https://apiforlearning.zendvn.com/api/get-coin"
SETTING_API_LINK_PRICE_GOLD = "https://apiforlearning.zendvn.com/api/get-gold"


ADMIN_SRC_JS = (
    "my_admin/js/jquery-3.6.0.min.js",
    "my_admin/js/slugify.min.js",
    "my_admin/js/general.js",
)

ADMIN_SRC_CSS = {"all": ("my_admin/css/custom.css",)}
