# Deploy Nopiko on one HTTPS server

[Project overview](../README.md) · [Local Docker demo](../compose.yaml) · [Production services](../compose.production.yaml)

Use this setup for a small, single-server installation. Caddy serves static files and images, redirects HTTP to HTTPS, and forwards application requests to Gunicorn. Django stores orders, accounts and content in SQLite on a named Docker volume.

The local demo and the production stack have separate project names and volumes. Production skips sample products and articles. Migrations create the store settings with sample contact details. Replace the address, phone, public email and opening hours under **Thông tin cửa hàng** in Django Admin before publishing. Both images include the public demo images listed in [`.dockerignore`](../.dockerignore). Replace course materials and review the public assets before publishing.

## 1. Prepare the server

Use a server with Docker Engine and the Docker Compose plugin. Point a domain you control to the server and make TCP ports 80 and 443 available to Caddy. Check any IPv6 records as well. Caddy uses the domain for [automatic HTTPS](https://caddyserver.com/docs/automatic-https).

From a clean checkout on the server, create a private environment file.

```sh
cp docker/production.env.example .env.production
chmod 600 .env.production
```

Open `.env.production` in an editor. Keep it out of Git and shared logs.

| Variable | What to enter |
| --- | --- |
| `SITE_DOMAIN` | One hostname such as `shop.example.com`, without a scheme or path |
| `DJANGO_SECRET_KEY` | A new random secret used only by this installation. Keep the same value across restarts. |
| `EMAIL_HOST`, `EMAIL_PORT`, `EMAIL_USE_TLS` | Your SMTP server and connection settings |
| `EMAIL_HOST_USER`, `EMAIL_HOST_PASSWORD` | Credentials required by your SMTP provider |
| `DEFAULT_FROM_EMAIL` | A sender address accepted by that provider |
| `ADMIN_EMAIL_RECEIVE` | Optional copy of contact and order emails |
| `PAYMENT_MODE` | Leave empty for cash on delivery. See [online payment setup and reconciliation](payments.md) before enabling live payments. |

Generate a key privately with `python3 -c "import secrets; print(secrets.token_urlsafe(64))"` or a password manager. Use single quotes around values containing dollar signs in the [Compose environment file](https://docs.docker.com/compose/how-tos/environment-variables/variable-interpolation/). Check the shell for existing environment variables that might override the file.

## 2. Start the services

Run the following on the server when you are ready to publish. The production configuration binds public HTTP and HTTPS ports. For a local demo use the default `docker compose up -d --build` instead.

```sh
docker compose --env-file .env.production -f compose.production.yaml config --quiet
docker compose --env-file .env.production -f compose.production.yaml up -d --build
docker compose --env-file .env.production -f compose.production.yaml ps
docker compose --env-file .env.production -f compose.production.yaml logs --tail 40 web caddy
```

The [startup script](../docker/production.sh) checks deployment settings, applies migrations, creates the staff group, collects static files and starts Gunicorn. Wait for the worker to start before creating the first admin account.

```sh
docker compose --env-file .env.production -f compose.production.yaml exec web python manage.py createsuperuser
docker compose --env-file .env.production -f compose.production.yaml exec web python manage.py check --deploy
```

Keep Gunicorn on the internal Docker network. The production settings trust the HTTPS header from [Caddy's reverse proxy](https://caddyserver.com/docs/caddyfile/directives/reverse_proxy#defaults). Review [Django's proxy settings](https://docs.djangoproject.com/en/5.2/ref/settings/#secure-proxy-ssl-header) before changing that arrangement.

## 3. Verify the installation

1. Open the domain over HTTP. Confirm it redirects to the same host over HTTPS.
2. Open `/admin/`, sign in and create a product category and a product with an image. Confirm the image and styles load over HTTPS. Only publish files intended for everyone to see. Check that each staff account has a private recovery email. Test `/admin/password_reset/` with a test staff account and verify that the email links to your HTTPS domain. The link expires after one hour and stops working once the password changes.
3. Register a test customer using a mailbox you control. Follow the verification link within 24 hours and set a username and password. Complete a password reset and verify that the account receives one password change notice. Check the store contact details in the email footer. Place a small test order and verify its status in the customer account and admin.
4. Review the [Django deployment checklist](https://docs.djangoproject.com/en/5.2/howto/deployment/checklist/). The initial HSTS period is one hour. Warnings `security.W005` and `security.W021` are expected with the supplied defaults. Review subdomain coverage and [HSTS preload requirements](https://docs.djangoproject.com/en/5.2/ref/middleware/#http-strict-transport-security) before opting in.
5. Check `/robots.txt` and `/sitemap.xml` on the public host. Development blocks crawling. Production allows public pages and excludes the admin. Confirm that canonical links, shared images and sitemap URLs use the same HTTPS domain. Replace demo contact details and review product copy before submitting the sitemap to Google Search Console.

## Updates and backups

Keep the project name stable so Compose reuses the same volumes. The `data` volume holds `/data/db.sqlite3`, `media` holds uploaded files, and `certificates` holds Caddy's certificate data. Django regenerates `static` during startup.

Production uses Django's static file manifest. Build the frontend before deploying CSS or JS changes. Run `python frontend/build_banners.py` when replacing a banner source. After startup, inspect a public page in the browser's Network panel. Caddy negotiates Zstandard or gzip, caches versioned static assets for one year and caches generated product and guide images for 30 days. The default for Django responses is `private, no-cache`. Caddy preserves stricter headers such as `no-store` on the cart.

The bundled Gunicorn configuration uses a single worker and Django's local memory cache. Each process has its own cache. Admin saves invalidate the relevant entries after commit in that worker. Restart the web service after bulk imports performed in another process if the changes need to appear before cache expiry.

For existing media, run `python manage.py optimize_images` inside the web container after migrating. Check its output before running `python manage.py optimize_images --apply`. It backs up affected originals and generates missing WebP and JPEG sizes. Older demo volumes need the new originals listed in [demo.json](../fixtures/demo.json) copied into the same relative paths under `/app/media/` with write access for `shopnews`. Rebuilding the container leaves populated volumes intact.

Django stores automatic SQLite snapshots in `/data/backups/` before migrations and fixture loads. A failed backup stops startup before that operation. To create an additional snapshot, run `docker compose --env-file .env.production -f compose.production.yaml exec web python manage.py backup_db`. Copy completed snapshots to private storage outside the volume. They share its lifetime and there is no automatic cleanup.

Before upgrades, pause writes, take consistent backups of the database and uploaded files, and verify the backups can be restored. Keep a secure copy of the environment file. After updating the source, repeat step 2 without creating another admin. Avoid `down -v` on an installation you want to keep because it removes the named volumes.

## Optional MySQL configuration

SQLite remains the default. The [MySQL override](../compose.mysql.yaml) targets a dedicated, reachable MySQL server. It does not copy data from SQLite. Prepare a separate schema, credentials and a tested backup before switching an existing installation. Keep the original project name and data volumes for private return images and backups. Configure `DB_HOST`, `DB_PORT`, `DB_NAME`, `DB_USER` and `DB_PASSWORD` in your private production environment file. The host must be reachable from inside the container.

Validate the merged configuration before building.

```sh
docker compose --env-file .env.production -f compose.production.yaml -f compose.mysql.yaml config --quiet
docker compose --env-file .env.production -f compose.production.yaml -f compose.mysql.yaml build web
```

Include both files in the same order for the regular production commands. The override enables the MySQL Python driver and dump utility. The normal startup applies migrations. Use the migration and backup commands in the target environment only after selecting the intended schema. Include media and `/data/private/returns` in file backups separately from database dumps.

### Isolated local tests

Use a disposable local MySQL instance with a dedicated account that can create and drop test schemas. Never use production credentials. Install `requirements-mysql.txt` and the frontend packages. Make the selected virtual environment's Python available and install Chrome or the Chromium build used by Playwright.

- Django reads the existing `DB_*` settings. Set these to a dedicated local instance and an empty schema such as `shop_ci`. Run `python manage.py test` to let Django create `test_shop_ci`.
- The Playwright wrapper uses independent variables `SHOP_E2E_MYSQL_PORT`, `SHOP_E2E_MYSQL_USER` and `SHOP_E2E_MYSQL_PASSWORD`. It connects only to `127.0.0.1` and creates a random `test_shop_e2e_` database. The child server validates the empty schema, uses sample data, a temporary media directory, local file mail and sandbox payments. The wrapper removes the schema when Playwright exits normally or returns a test failure. If a machine shuts down mid-run, check the exact generated name in that run's output before any manual cleanup.
- Run `python -m frontend.testserver --mysql` from the repository root. Extra Playwright arguments are supported, for example `python -m frontend.testserver --mysql --project=Desktop`. Keep port 8029 free. Run only one suite on this port at a time.
- The [manual workflow](../.github/workflows/mysql.yml) provisions its own MySQL service, builds the frontend and runs both suites. The standard workflow and `npm test` keep their existing SQLite behavior.

See the [operations guide](admin.md) for payment checks, email schedules and failed delivery handling.
