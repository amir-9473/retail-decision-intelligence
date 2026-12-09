# بستهٔ اجرا و راهنمای استقرار

Docker Compose سه سرویس دارد. FastAPI خروجی‌های آفلاین را از مسیرهای فقط‌خواندنی می‌خواند. Streamlit از شبکهٔ داخلی Compose به FastAPI وصل می‌شود. PostgreSQL داده‌های تحلیلی را در Volume پایدار نگه می‌دارد. مسیر اجرای درخواست به PostgreSQL وابسته نیست. [معماری و انتخاب اجرای API](USER_GUIDE.fa.md)

## پیش‌نیازها و اجرای محلی

برای اجرای محلی Python 3.11 و uv را نصب کنید و از ریشهٔ مخزن `uv sync --locked` را اجرا کنید. در Ubuntu سرویس Docker Engine به همراه Compose v2 لازم است. برای شروع بدون دادهٔ اصلی، `uv run --locked python -m retail_intelligence.local --demo` راه‌انداز را اجرا می‌کند. برای اجرای کانتینری نمونه، داده را تولید و متغیرهای Compose را تنظیم کنید.

```bash
uv run --locked python -m retail_intelligence.data.demo data/interim/demo
export RETAIL_PROCESSED_DIR=./data/interim/demo/processed
export RETAIL_ARTIFACT_DIR=./data/interim/demo/artifacts
export RETAIL_DATASET_LABEL='Synthetic test data'
```

## پیش‌نیاز داده و فایل‌ها

مراحل آماده‌سازی و آموزش را روی رایانهٔ دارای داده اجرا کنید. برای استقرار، پوشه‌های `data/processed/<snapshot_id>/` و `artifacts/<domain>/<snapshot_id>/` را با ساختار فعلی منتقل کنید. Artifactهای API شامل Parquet و `summary.json` هستند و مدل‌های Joblib برای سرویس‌دهی لازم نیستند. مسیرها پیش از اجرای Compose موجود و برای کاربر کانتینر با UID برابر ۱۰۰۰۱ خواندنی باشند. [دستورهای تولید خروجی](../README.md)

فایل `.env.example` را در یک فایل محلیِ نادیده‌گرفته‌شده به نام `.env` کپی کنید و `RETAIL_DB_PASSWORD` را جداگانه تنظیم کنید. `RETAIL_DB_USER` و `RETAIL_DB_NAME` نام‌های پایگاه را مشخص می‌کنند. `RETAIL_API_PORT` و `RETAIL_DASHBOARD_PORT` درگاه میزبان و `RETAIL_PROCESSED_DIR` و `RETAIL_ARTIFACT_DIR` مسیر فایل‌ها را مشخص می‌کنند. `RETAIL_COMPUTE_THREADS` پیش‌فرض ۲ است. برای چند Snapshot یا اجرای خاص، شناسه‌ها را در همین فایل تنظیم کنید. [نمونهٔ متغیرها](../.env.example) · [گزینش نسخه](USER_GUIDE.fa.md)

## اجرای محلی یا Ubuntu

از ریشهٔ مخزن و پس از آماده‌کردن فایل‌های یادشده، اجرا کنید.

```console
docker compose config --quiet
docker compose build api
docker compose up -d --wait
docker compose ps
```

آزمون سلامت کانتینر API به `/health/live`، داشبورد به `/_stcore/health` و PostgreSQL به `pg_isready` متصل می‌شود. آمادگی تحلیلی API را با `/health` بررسی کنید. اگر خروجی آفلاین لازم غایب باشد، پاسخ ۵۰۳ حوزهٔ غایب را مشخص می‌کند. درگاه پیش‌فرض میزبان برای داشبورد ۸۵۰۱ و برای API ۸۰۰۰ است. هر دو به loopback میزبان متصل‌اند. PostgreSQL فقط از شبکهٔ Compose در دسترس است. [آمادگی سرویس در Compose](https://docs.docker.com/compose/how-tos/startup-order/)

در صورت نیاز به بارگذاری Snapshot در PostgreSQL، آدرس اتصال را از طریق متغیر محیطی `DATABASE_URL` به یک اجرای موقت بدهید. در این آدرس، میزبان `db` و درگاه داخلی ۵۴۳۲ است. نویسه‌های رزروشدهٔ رمز را مطابق URL کدگذاری کنید.

```bash
read -r -p 'Snapshot ID: ' retail_snapshot_id
read -rs -p 'Database URL: ' DATABASE_URL
export DATABASE_URL
docker compose run --rm -e DATABASE_URL api python -m retail_intelligence.data load "/data/processed/$retail_snapshot_id"
unset DATABASE_URL
```

فایل‌های مشتق‌شدهٔ جدید را در همان ساختار نسخه‌دار قرار دهید. پس از تعیین شناسهٔ جدید، `docker compose up -d --wait api dashboard` را اجرا کنید. اگر فقط فایل‌های مونت‌شده تغییر کرده‌اند، API را با `docker compose restart api` دوباره راه‌اندازی کنید. برای بازگشت، شناسه‌های نسخه و اجرا را به مقادیر تأییدشدهٔ قبلی برگردانید. از Volume PostgreSQL و خروجی آفلاین نسخهٔ پشتیبان جدا تهیه کنید.

## پراکسی Nginx

نمونه از زیردامنهٔ اختصاصی در ریشهٔ URL استفاده می‌کند. پس از تأیید استقرار، DNS و گواهی معتبر را برای نام واقعی آماده کنید. فایل نمونه را کپی کنید، نام میزبان، مسیر گواهی، فایل احراز هویت و درگاه loopback را تغییر دهید. پیش از بارگذاری نسخهٔ جدید، `nginx -t` را روی کل تنظیمات میزبان اجرا کنید و نام زیردامنه را با سرویس‌های قبلی تطبیق دهید. [نمونهٔ Nginx](../deploy/nginx/retail.conf.example)

پراکسی احراز هویت HTTP Basic روی HTTPS، هدایت HTTP به HTTPS، عبور WebSocket و محدودیت درخواست‌های پویا بر اساس IP را تعریف می‌کند. مرورگر فایل‌های ایستای Streamlit را هم‌زمان دریافت می‌کند. مسیر این فایل‌ها تحت احراز هویت است و دریافت هم‌زمان آن‌ها سقف درخواست پویا را مصرف نمی‌کند. فایل رمز پراکسی را خارج از Git نگه دارید. HTTP API از سمت سرور داشبورد و از شبکهٔ داخلی استفاده می‌شود. برای انتشار عمومی باید احراز هویت، کنترل دسترسی به دادهٔ سطح خانوار، بازبینی مجوز بازنشر داده و پایش خطاها متناسب با مخاطب تنظیم شوند. نمونه برای اجرای محدود MVP تهیه شده است. [پراکسی WebSocket در Nginx](https://nginx.org/en/docs/http/websocket.html)

## دموی عمومی پشت Caddy

تنظیم تکمیلی Compose داشبورد را در مسیر `/retail-intelligence/` اجرا می‌کند. Caddy موجود TLS را مدیریت می‌کند و فقط این مسیر را به پراکسی داخلی پروژه می‌فرستد. پراکسی برای هر IP حداکثر ۱۰ درخواست پویا در ثانیه با ظرفیت جهش ۲۴ درخواست و ۱۶ اتصال هم‌زمان در نظر می‌گیرد. سقف سرویسی آن ۰٫۳۵ هسته و ۶۴ MiB است. این مسیر برای دموی عمومی بدون ورود است. خروجی‌هایی را در آن قرار دهید که مجوز نمایش عمومی دارند.

1. مسیر خروجی‌های تأییدشده و فایل محیط عملیاتی را طبق مراحل Ubuntu آماده کنید. فایل محیط و داده‌ها را بیرون مخزن نگه دارید.
2. Caddy باید در یک شبکهٔ Docker مورد اعتماد، مانند `public-proxy`، به پراکسی Retail دسترسی داشته باشد. نام شبکهٔ موجود و CIDR واقعی IPv4 آن را تنظیم کنید. در همان شبکه فقط پراکسی‌ها و سرویس‌های مورد اعتماد را قرار دهید.
3. API و داشبورد را با تصویر واحد بسازید و تنظیم تکمیلی را هنگام راه‌اندازی و بررسی انتخاب کنید.

```bash
export RETAIL_DEPLOY_ENV_FILE=/etc/retail-decision/production.env
export RETAIL_EDGE_NETWORK=public-proxy
docker network inspect "$RETAIL_EDGE_NETWORK" \
  --format '{{range .IPAM.Config}}{{println .Subnet}}{{end}}'

# Set this to the actual IPv4 subnet reported for the selected network.
export RETAIL_EDGE_TRUSTED_SUBNET=172.30.50.0/24

bash deploy/retail.sh --public-demo check
docker compose --project-name retail-decision --env-file "$RETAIL_DEPLOY_ENV_FILE" \
  -f compose.yaml -f compose.production.yaml -f deploy/compose.public-demo.yaml build api
bash deploy/retail.sh --public-demo up
bash deploy/retail.sh --public-demo verify
```

نمونهٔ مسیر را در بلوک HTTPS موجود وارد کنید. اگر Caddy داخل Docker است، فایل نمونه باید داخل کانتینر هم قابل خواندن باشد. قبل از Reload از تنظیم فعال پشتیبان بگیرید و همهٔ تنظیمات Caddy را اعتبارسنجی کنید. در HTTPS، باز شدن `/retail-intelligence/` و اتصال WebSocket را بررسی کنید. API و PostgreSQL پشت همان مرز شبکهٔ داخلی می‌مانند. [تنظیم Compose](../deploy/compose.public-demo.yaml) · [مسیر Caddy](../deploy/caddy/public-demo.caddyfile)

## بررسی خودکار

Workflow با Python 3.11 وابستگی‌ها را از فایل قفل نصب می‌کند، Ruff و Pytest با پایگاه آزمایشی را اجرا می‌کند و Wheel و بستهٔ منبع را می‌سازد. Job کانتینر، Compose را بررسی و تصویر API و داشبورد را می‌سازد. با پوشهٔ خالی، زنده‌بودن و آمادگی ۵۰۳ و با Fixture مصنوعی، آمادگی ۲۰۰ و درستی یک KPI بررسی می‌شوند. مسیر دموی عمومی هم با Caddy، آمادگی داشبورد، اتصال WebSocket و محدودیت درخواست در CI آزمایش می‌شود. [Workflow](../.github/workflows/ci.yml)

## استقرار عملیاتی روی Ubuntu

1. ظرفیت آزاد، فضای دیسک، درگاه‌های موجود و نام پروژه‌های Compose را با `free -h`، `df -h`، `ss -lnt` و `docker compose ls` بررسی کنید. نمونه از نام پروژهٔ `retail-decision` و درگاه‌های محلی ۱۸۰۸۰ و ۱۸۵۰۱ استفاده می‌کند. این مقادیر را با سرویس‌های قبلی تطبیق دهید.
2. فایل [نمونهٔ محیط](../deploy/production.env.example) را با دسترسی ۰۶۰۰ خارج از مخزن ذخیره کنید و رمز را از مدیر اسرار وارد کنید. شناسهٔ Snapshot و اجراها را ثابت کنید. پوشه‌های داده را با نسخه‌بندی و دسترسی خواندن برای UID 10001 منتقل کنید. از `python -m retail_intelligence.data verify <snapshot> --require-checksums` برای بررسی نسخهٔ منتقل‌شده استفاده کنید.
3. مسیر مطلق فایل محیط را در `RETAIL_DEPLOY_ENV_FILE` بدهید. از ریشهٔ مخزن `bash deploy/retail.sh check` و سپس `bash deploy/retail.sh up` را اجرا کنید. `bash deploy/retail.sh verify` را از پایش میزبان فراخوانی کنید. PostgreSQL در Volume مخصوص پروژه باقی می‌ماند و فایل‌های تحلیلی فقط‌خواندنی هستند. سه سرویس هر کدام سقف ۱ CPU و ۷۶۸ MiB دارند. گردش لاگ به سه فایل ۱۰ MiB محدود است.
4. با دامنه، فایل [نمونهٔ Nginx](../deploy/nginx/retail.conf.example) را برای زیردامنه، TLS و درگاه داشبورد تنظیم کنید. قبل از Reload، تمام تنظیمات موجود را با `nginx -t` بررسی کنید. فایروال میزبان فقط پورت‌های موردنیاز، مانند SSH محدودشده و ۸۰/۴۴۳ برای پراکسی، را دریافت کند. برای دسترسی موقت بدون دامنه، از `ssh -N -L 18501:127.0.0.1:18501 user@server` و مرورگر روی localhost استفاده کنید.

برای شروع بررسی ظرفیت، ۲ هستهٔ مجازی و حدود ۴ GiB RAM آزاد پیش از استقرار در نظر بگیرید. تأیید ظرفیت به بار هم‌زمان واقعی، حافظهٔ سایر سرویس‌ها، فضای Snapshot و نسخه‌های پشتیبان و اندازه‌گیری Linux وابسته است. آموزش مدل را خارج از میزبان سرویس انجام دهید.

```bash
export RETAIL_DEPLOY_ENV_FILE=/etc/retail-decision/production.env
bash deploy/retail.sh check
docker compose --project-name retail-decision --env-file "$RETAIL_DEPLOY_ENV_FILE" \
  -f compose.yaml -f compose.production.yaml build api
bash deploy/retail.sh up
bash deploy/retail.sh verify
```

در Caddy نسخهٔ ۲٫۸ یا جدیدتر، نام دامنهٔ اختصاصی و پورت داشبورد را تنظیم کنید. با `caddy hash-password` به‌صورت تعاملی یک هش bcrypt بسازید و مقدار آن را با نام `RETAIL_DASHBOARD_PASSWORD_HASH` در محیط خصوصی خود سرویس Caddy بگذارید. دسترسی فایل محیط یا تنظیمات حاوی هش را محدود کنید.

```caddyfile
retail.example.com {
    basic_auth bcrypt "Retail Intelligence" {
        analyst {$RETAIL_DASHBOARD_PASSWORD_HASH}
    }

    reverse_proxy 127.0.0.1:18501 {
        header_up -Authorization
    }
}
```

پیش از Reload، کل تنظیمات را با `caddy validate --config /etc/caddy/Caddyfile` در محیطی که هش را دارد بررسی کنید. پس از راه‌اندازی، درخواست HTTPS بدون اعتبارنامه باید `401` بگیرد و داشبورد پس از ورود، اتصال WebSocket را برقرار کند. در این پیکربندی، فقط داشبورد از پراکسی در دسترس است و API و PostgreSQL در شبکهٔ محلی می‌مانند. [احراز هویت Caddy](https://caddyserver.com/docs/caddyfile/directives/basic_auth) · [پراکسی Caddy](https://caddyserver.com/docs/caddyfile/directives/reverse_proxy)

اگر `/health/live` موفق و `/health` برابر ۵۰۳ است، شناسه‌ها و خواندن فایل‌های Mount‌شده را بررسی کنید. برای خطای پراکسی، مسیر داخلی و درگاه Compose را تطبیق دهید و `docker compose logs` را با فایل محیط همان پروژه اجرا کنید. CI انتشار خودکار روی VPS ندارد.

### پشتیبان‌گیری، به‌روزرسانی و بازگشت

پشتیبان را در مسیر خصوصی و خارج از Volume ایجاد کنید. دستور `bash deploy/retail.sh backup /private/backups/retail-YYYYMMDD.dump` یک Dump قابل خواندن با `pg_restore` می‌سازد و مسیر مقصد باید تازه باشد. پشتیبان Snapshot نسخه‌دار و Artifactها را جدا نگه دارید و هش نسخه‌ها را پس از جابه‌جایی بررسی کنید.

برای تمرین بازگردانی، ابتدا یک پایگاه **خالی و مجزا** بسازید. دستورات زیر را در همان Shell با نام پروژه و فایل محیطی درست اجرا کنید. یک Restore موفق، شمارش و جمع‌های مالی را با Manifest منطبق می‌کند.

```bash
dc=(docker compose --project-name retail-decision --env-file "$RETAIL_DEPLOY_ENV_FILE" \
    -f compose.yaml -f compose.production.yaml)
"${dc[@]}" exec -T db sh -c 'createdb -U "$POSTGRES_USER" retail_restore_check'
"${dc[@]}" exec -T db sh -c 'pg_restore --exit-on-error -U "$POSTGRES_USER" -d retail_restore_check' \
    < /private/backups/retail-YYYYMMDD.dump
```

به‌روزرسانی با یک برچسب Docker تازه، شناسهٔ اجرای ثابت و نگه‌داشتن تصویر و پوشه‌های نسخهٔ قبلی انجام می‌شود. پیش از تغییر از PostgreSQL پشتیبان بگیرید. پس از ساخت تصویر و تغییر فایل محیط، `bash deploy/retail.sh up` آمادگی را بررسی می‌کند. برای برگشت، برچسب و شناسه‌های نسخهٔ قبلی را بازگردانید و همان دستور را اجرا کنید. بازگردانی دیتابیس به سرویس اصلی به تصمیم جداگانه پس از تمرین Restore نیاز دارد.
