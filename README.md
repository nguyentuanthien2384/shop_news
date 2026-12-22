# Nopiko

A Vietnamese plant store and care guide built with Django 5.2, Tailwind CSS 4, HTMX and Alpine.js. Customers can search the catalog, save plants, place an order and follow its progress. Staff use Django Admin to manage orders and contacts. Editors link plant guides to products in the same project.

[Tiếng Việt](README.vi.md) · [Database diagrams](docs/database.md) · [Deployment guide](docs/deployment.md) · [Test workflow](.github/workflows/tests.yml)

![Nopiko storefront with four featured houseplants and prices in Vietnamese đồng](docs/screenshots/storefront.jpg)

## Try it with Docker

From the repository root, start Docker Desktop or Docker Engine with Compose and run the following command.

```sh
docker compose up -d --build
```

Open the [store](http://127.0.0.1:8001/), [catalog](http://127.0.0.1:8001/cua-hang/) or [plant guides](http://127.0.0.1:8001/cam-nang/). The first start applies migrations and loads 58 products and 18 plant guides. Allow a few seconds for Django to start after the build.

| Task | Command |
| --- | --- |
| Follow startup logs or find a local reset email | `docker compose logs -f web` |
| Create an account for [Django Admin](http://127.0.0.1:8001/admin/) | `docker compose exec web python manage.py createsuperuser` |
| Run the test suite | `docker compose exec web python manage.py test` |
| Rebuild after editing source files | `docker compose up -d --build` |
| Stop the demo and keep its data | `docker compose down` |

The Docker demo listens on the local machine. It has its own SQLite database, uploads, local key and session cookies. The Python launcher starts Django on port 8000 and keeps its SQLite file in the project directory. Both can run at the same time.

## Run with Python

Use Python 3.12 for local development. The launcher sets up `.venv`, installs [development dependencies](requirements-dev.txt), applies migrations and loads sample data only when the application tables are empty. The first setup needs Internet access.

**Windows** — double-click `CHAY-WINDOWS.bat` or use PowerShell.

```powershell
.\CHAY-WINDOWS.bat
```

**macOS or Linux**

```sh
python3.12 start.py
```

Open [the store on port 8000](http://localhost:8000/). To create a local administrator, run `TAO-ADMIN.bat` on Windows or `python3.12 start.py --admin` on macOS or Linux.

Use **Thông tin cửa hàng** in Django Admin to update the store name, logo, phone, public email, address and opening hours. The store, guides and admin share the same name, logo and tab icon. Leave the logo blank to use the [Nopiko mark](static/ui/nopiko.svg). When the public email is blank, the footer links to the contact form.

The demo uses `028 0000 6868` and `chao@nopiko.example` as placeholders. The map uses the store address. Contact confirmations, order confirmations and password resets include the public store details in their signatures. Configure the SMTP sender and administrative copies separately.

Select **Cây liên quan** on each article to link it to plants in both directions. For an existing demo with the four original news categories, run `python manage.py init_demo --guides` after migrating. This backs up the database and archives the old categories. See the [Vietnamese guide](README.vi.md#quản-lý-cửa-hàng-và-cẩm-nang) for Docker volumes.

## Walk through an order

1. Search for **Vạn Lộc**. The homepage shows suggestions as you type. On the catalog page, typing filters the product grid.
2. Open **Cây Vạn Lộc**, select two plants and choose **Thêm vào giỏ hàng**. At the sample price, the cart shows **380.000đ**.
3. Open the shopping bag and choose **Tiến hành thanh toán**. Use fictional contact details and an email such as `demo@example.invalid` when testing locally. Save the order code for **Đơn hàng**.
4. To try customer features, register at **Đăng ký** and sign in before placing an order. Select your username to save delivery details, **Đơn mua** to view orders or the heart on a product to save it.

Checkout defaults to cash on delivery. With sandbox credentials in `.env.sandbox`, the [local checkout](http://localhost:8000/thanh-toan/?mau=1) also offers VietQR through SePay Test Mode, VNPAY Sandbox and ZaloPay Sandbox. Test orders share the store database. See the [payment setup guide](docs/payments.md). Only the checkout session or the account that placed the order can resume a payment. A matching email address never links a guest order to an account.

Signed-in customers can leave one rating from 1 to 5 stars per product, add an optional comment and edit their review on the product page. In Django Admin, hide a review under **Đánh giá sản phẩm** to exclude it from the public list and average.

Use [Django Admin](http://localhost:8000/admin/) to open a filtered list from the dashboard. Under **Đơn hàng**, move each COD order through **Chờ xác nhận → Đã xác nhận → Đang giao hàng → Giao thành công**. Only completion increases the sold count. If COD delivery fails, select **Giao thất bại · Đã nhận lại hàng** once the store receives all items back. This restores tracked stock and closes the order as unpaid. Cancellation requires a reason and is available before dispatch. It restores previously deducted stock once. Check older orders without deduction records manually. Monthly merchandise totals use the completion date and exclude delivery fees.

Under **Sản phẩm**, choose **Nhập hàng và kiểm kê**. Use **Kiểm kê** to record the actual available balance and **Nhập hàng** to add newly received units. Untracked products stay available until counted. Zero blocks checkout and 1–5 triggers a low-stock warning. Checkout deducts tracked stock in the order transaction. Stock history is read-only. See the [Vietnamese operations guide](README.vi.md#xử-lý-đơn-hàng-trong-django-admin) for staff permissions and handling older orders.

Checkout uses cash on delivery. The standard fee is 25,000 VND for discounted merchandise totals below 300,000 VND. Delivery is free at or above that threshold. Adjust the fee, threshold and estimated delivery time in [shop/define.py](shop/define.py). Run `python manage.py migrate` on existing installations. Previously saved orders keep their original totals.

Create a code under **Mã giảm giá** in Django Admin. Choose a percentage or a fixed amount in VND, with an optional minimum order and expiry date. Guests and signed-in customers can apply one code in the cart or remove it before checkout. For example, a 10% code reduces 380,000đ to 342,000đ. Each order retains the code and discount amount even after the coupon changes.

| Product details | Session cart |
| --- | --- |
| ![Cây Vạn Lộc with a sale price and quantity selector](docs/screenshots/product.jpg) | ![Cart with two plants and a total of 380,000 VND](docs/screenshots/cart.jpg) |

## How the application works

| Area | Implementation |
| --- | --- |
| Navigation | [HTMX in the base template](templates/base.html) updates pages and browser history. Standard Django links and forms also work with JavaScript disabled. |
| URLs | [Slug generation](mysite/slugs.py) turns Vietnamese names into stable paths. Products use `/san-pham/<slug>/` and guides use `/cam-nang/<topic>/<slug>/`. Old HTML links redirect to the new paths. |
| SEO | [Page metadata](mysite/seo.py) uses the same URLs for canonical links, sharing and structured data. Products, guides and both kinds of categories have optional SEO fields in Django Admin. The [sitemap](mysite/sitemaps.py) lists published content at `/sitemap.xml`. |
| Catalog | [Catalog views](shop/views/catalog.py) handle suggestions, filters, pagination, related products and per-customer favorites. |
| Checkout | The [session cart](shop/cart.py) stores product IDs, quantities and an optional coupon code. [Order views](shop/views/orders.py) deduct stock and save the order and items together. |
| Accounts | [Django authentication](shop/views/accounts.py) supports sign-up, sign-in, password reset and delivery profiles. |
| Staff | [The staff group](shop/management/commands/setup_shop_staff.py) can view products, process orders and respond to contacts. Assign it to a staff user in Django Admin. |
| Plant guides | [Guide views](news/views.py) handle publication dates, topics, search and related plants. |

For an existing, unedited 58-product and 18-guide demo, run `python manage.py migrate` and `python manage.py update_demo_content` to preview the content update. Add `--apply` to the second command to back up the database and update the sample copy and guide links. Fresh installs already include the revised [fixture](fixtures/demo.json).

New admin uploads and fresh demo installs generate WebP sizes and JPEG sharing images with Pillow. On an existing site, run `python manage.py optimize_images` after migrating to preview missing sizes and matching legacy images. Add `--apply` to back up the database and affected originals before applying the changes. See the [image guide](README.vi.md#ảnh-sản-phẩm-và-bìa-cẩm-nang) for existing media volumes. Replace the 18 labeled product illustrations with photos of actual stock before selling.

![Plant guides with featured articles and topic navigation](docs/screenshots/news.jpg)

### Frontend development

The homepage renders one featured category at a time. HTMX uses the same category URL as the regular browser link and requests only the product grid. The selected category slug is restored on Back. See the [performance notes](README.vi.md#hiệu-năng-và-bộ-nhớ-đệm) for cache lifetimes, banner sizes and regression tests.

[Store on mobile](docs/screenshots/shop-mobile.jpg) · [Guides on mobile](docs/screenshots/news-mobile.jpg)

Python and Docker use the checked-in assets. To change styles, JavaScript or Tailwind classes, run `npm ci` with Node.js 22 or later and edit [frontend](frontend) and the Django templates. Run `npm run build` and include the updated `static/site.css`, `static/site.js` and `static/ui/` files. These include local fonts, a Lucide sprite, Alpine.js and Swiper.

After Python setup, run `npx playwright install chromium` and `npm test` to exercise desktop and mobile layouts. The suite runs Django on port 8029 with a separate temporary SQLite database, sample data and console email. Set `PLAYWRIGHT_CHROMIUM_EXECUTABLE_PATH` to use an existing Chromium executable.

### Configuration

Local defaults use SQLite, console email and bundled sample content. For native development, copy [`.env.example`](.env.example) to `.env` and restart the server after changing values. Keep keys, local databases and customer information out of Git.

- Set `DJANGO_DEBUG_TOOLBAR=1` for local SQL inspection with the Python launcher. With the included data, prefetching reduced the product admin page from **64 queries to 7**. See the [query tests](shop/test_queries.py).
- The public guide uses local articles. Only the legacy RSS pages use `LIVE_RSS`. The contact page embeds a map from Google Maps.
- For MySQL or MariaDB, install [the optional driver](requirements-mysql.txt) and put `mysqldump` or `mariadb-dump`, respectively, on PATH. See the [Vietnamese setup guide](README.vi.md).

### Database backups

The project's Django commands take a snapshot before applying or reversing migrations and before loading fixtures, including the first seed through `init_demo`. A failed backup stops the operation. Ordinary startup with no pending migrations and no data to seed skips the backup. Run `python manage.py backup_db` for a manual snapshot.

SQLite backups are verified and saved in `backups/` next to the database. Docker uses `/data/backups/` in the data volume. MySQL and MariaDB produce SQL dumps under `DJANGO_DATA_DIR/backups/`. Keep private copies off the machine and back up uploaded media separately. No automatic cleanup removes older snapshots.

### Tests and continuous integration

From a terminal with the virtual environment activated, run the same Django checks used by [GitHub Actions](.github/workflows/tests.yml).

```sh
python manage.py check
python manage.py makemigrations --check --dry-run
python manage.py migrate --noinput
python manage.py test --noinput
```

The workflow runs on pushes, pull requests and manual dispatches. It uses Python 3.12, SQLite and offline test data. Tests cover cart totals, checkout, account isolation, staff permissions, uploads, article visibility, HTMX fragments and query counts.

## Deployment

The [single-server guide](docs/deployment.md) describes a separate Compose configuration using Gunicorn and Caddy with HTTPS. Before publishing, review the content, branding and images, and replace the sample contact details and opening hours.
