# راهنمای استقرار

برای امتحان کردن پروژه روی رایانهٔ شخصی از نمونهٔ مصنوعی شروع کنید. برای نصب روی سرور، ابتدا استک اصلی Docker Compose را راه بیندازید. سپس اگر به دسترسی از طریق مرورگر نیاز دارید، یکی از پیکربندی‌های پراکسی این راهنما را انتخاب کنید. [راهنمای کاربر](USER_GUIDE.fa.md)

Compose اصلی سه سرویس اجرا می‌کند. FastAPI دادهٔ آماده و خروجی تحلیل‌ها را از پوشه‌های فقط‌خواندنی می‌خواند. Streamlit از شبکهٔ داخلی Compose به FastAPI وصل می‌شود. PostgreSQL برای بارگذاری و تطبیق داده با SQL در دسترس است و دادهٔ بارگذاری‌شده را در یک Docker Volume نگه می‌دارد. پاسخ‌گویی API و داشبورد به PostgreSQL وابسته نیست. [معماری](ARCHITECTURE.fa.md)

## اجرای محلی با دادهٔ مصنوعی

برای اجرای مستقیم، Python 3.11 و uv را آماده کنید و دستورها را از ریشهٔ مخزن اجرا کنید. راه‌انداز برای این حالت دادهٔ مصنوعی می‌سازد و نشانی داشبورد را نشان می‌دهد.

```bash
uv sync --locked
uv run --locked python -m retail_intelligence.local --demo
```

برای اجرای همان نمونه در کانتینر، Docker Engine و Docker Compose v2 لازم است. در یک نسخهٔ تازه از مخزن، `.env.example` را به `.env` کپی کنید و برای `RETAIL_DB_PASSWORD` رمز تعیین کنید. پوشهٔ `data/interim/demo` باید برای تولید نمونه تازه باشد.

```bash
uv run --locked python -m retail_intelligence.data.demo data/interim/demo
export RETAIL_PROCESSED_DIR=./data/interim/demo/processed
export RETAIL_ARTIFACT_DIR=./data/interim/demo/artifacts
export RETAIL_DATASET_LABEL='Synthetic test data'

docker compose config --quiet
docker compose build api
docker compose up -d --wait
docker compose ps
```

در تنظیم پیش‌فرض محلی، داشبورد روی `http://127.0.0.1:8501` و API روی `http://127.0.0.1:8000` در دسترس‌اند. Compose هر دو پورت را فقط روی loopback میزبان منتشر می‌کند. پورت PostgreSQL در شبکهٔ داخلی Compose در دسترس است.

| بررسی | مسیر یا فرمان | نتیجهٔ مورد انتظار |
| --- | --- | --- |
| اجرای پردازش API | `GET /health/live` | وضعیت `alive` |
| آمادگی داده و خروجی تحلیل‌ها | `GET /health` | وضعیت `ready` پس از آماده‌شدن منابع. پاسخ `503` مشخص می‌کند کدام منبع در دسترس نیست. |
| سلامت Streamlit | `GET /_stcore/health` | پاسخ `200` |
| آمادگی PostgreSQL | `pg_isready` در کانتینر `db` | PostgreSQL اتصال را می‌پذیرد. |

## استقرار روی Ubuntu

1. فضای دیسک، حافظهٔ در دسترس و پورت‌ها را با `df -h`، `free -h` و `ss -lnt` بررسی کنید. اگر Docker روی میزبان فعال است، `docker compose ls` نام پروژه‌های Compose را نشان می‌دهد. نمونهٔ این راهنما از نام `retail-decision` و پورت‌های محلی `18080` برای API و `18501` برای داشبورد استفاده می‌کند. در صورت تداخل، پورت‌ها را در فایل محیط تغییر دهید.

2. آماده‌سازی داده و آموزش را روی رایانه‌ای انجام دهید که به دادهٔ منبع دسترسی دارد. پیش از انتقال، Snapshot و خروجی‌ها را با `pipeline verify --require-checksums` بررسی کنید. نسخهٔ داده و شناسهٔ هر اجرا را از `run.json` بردارید. API برای سرویس‌دهی از Parquet و `summary.json` استفاده می‌کند و فایل‌های مدل Joblib برای این مرحله لازم نیستند. در خروجی تحلیل خرده‌فروشی، نام زیرپوشهٔ آخر حالت تحلیل است، مانند `parquet`. [ساخت و اعتبارسنجی خروجی‌ها](../README.fa.md)

```text
processed/<snapshot_id>/
artifacts/<domain>/<snapshot_id>/<run_id>/
```

3. از فایل نمونه یک فایل محیط با دسترسی `0600` بیرون مخزن بسازید. در آن، رمز PostgreSQL، مسیرهای `RETAIL_PROCESSED_DIR` و `RETAIL_ARTIFACT_DIR`، شناسهٔ Snapshot و شناسه‌های اجرا را وارد کنید. پوشه‌ها باید پیش از راه‌اندازی موجود و برای کاربر کانتینر با UID برابر `10001` خواندنی باشند. [نمونهٔ فایل محیط](../deploy/production.env.example) · [متغیرهای انتخاب نسخه](USER_GUIDE.fa.md)

4. از ریشهٔ مخزن، پیکربندی را بررسی کنید، تصویر مشترک API و داشبورد را بسازید و استک را اجرا کنید. مسیر فایل محیط را با مسیر انتخابی خودتان جایگزین کنید.

```bash
export RETAIL_DEPLOY_ENV_FILE=/etc/retail-decision/production.env

bash deploy/retail.sh check
docker compose --project-name retail-decision --env-file "$RETAIL_DEPLOY_ENV_FILE" \
  -f compose.yaml -f compose.production.yaml build api
bash deploy/retail.sh up
bash deploy/retail.sh verify
```

محدودیت‌های پیش‌فرض پیکربندی عملیاتی در جدول آمده‌اند. این اعداد سقف هر کانتینرند. مصرف و ظرفیت لازم برای میزبان را با بار واقعی و با در نظر گرفتن سرویس‌های دیگر آن میزبان اندازه بگیرید. چرخش گزارش هر کانتینر به سه فایل ۱۰ MiB محدود است. [پیکربندی عملیاتی Compose](../compose.production.yaml)

| سرویس همین پروژه | سقف CPU | سقف حافظه |
| --- | ---: | ---: |
| FastAPI | ۱ هسته | ۷۶۸ MiB |
| Streamlit | ۱ هسته | ۷۶۸ MiB |
| PostgreSQL | ۱ هسته | ۷۶۸ MiB |

برای دسترسی موقت از رایانهٔ خود، می‌توانید تونل SSH بزنید و داشبورد را روی `http://127.0.0.1:18501` باز کنید. در دستور زیر، نام کاربری، نام سرور و در صورت تغییر، پورت داشبورد روی سرور را جایگزین کنید.

```bash
ssh -N -L 18501:127.0.0.1:18501 user@server
```

## دسترسی به داشبورد از طریق پراکسی

### دموی عمومی با Caddy در Docker

این پیکربندی برای نمایش داشبورد بدون ورود، در مسیر `/retail-intelligence/`، پشت یک سایت HTTPS موجود در Caddy است. Caddy گواهی و اتصال HTTPS را مدیریت می‌کند و فقط مسیر دمو را به پراکسی داخلی پروژه می‌فرستد. خروجی‌هایی را برای این استقرار انتخاب کنید که مجوز نمایش عمومی دارند. تنظیم عملیاتی API خلاصه‌های تجمیعی خانوار را ارائه می‌کند. دسترسی مستقیم به API و PostgreSQL به میزبان یا شبکهٔ داخلی Docker محدود است.

Caddy و پراکسی داخلی باید در یک شبکهٔ Docker مورد اعتماد، مانند `public-proxy`، به هم دسترسی داشته باشند. نام همان شبکه و CIDR زیرشبکهٔ IPv4 آن را وارد کنید. اگر قبلاً تصویر برنامه را با مراحل Ubuntu ساخته‌اید، از همان تصویر استفاده کنید.

```bash
export RETAIL_DEPLOY_ENV_FILE=/etc/retail-decision/production.env
export RETAIL_EDGE_NETWORK=public-proxy
docker network inspect "$RETAIL_EDGE_NETWORK" \
  --format '{{range .IPAM.Config}}{{println .Subnet}}{{end}}'
read -r -p 'Docker network IPv4 CIDR: ' RETAIL_EDGE_TRUSTED_SUBNET
export RETAIL_EDGE_TRUSTED_SUBNET

bash deploy/retail.sh --public-demo check
bash deploy/retail.sh --public-demo up
bash deploy/retail.sh --public-demo verify
```

تنظیم نمونه را داخل بلوک HTTPS سایت Caddy وارد کنید. در اجرای کانتینری، فایل نمونه باید برای کانتینر Caddy خواندنی باشد. پیش از بارگذاری مجدد (Reload)، از تنظیم فعال پشتیبان بگیرید و کل Caddyfile را با `caddy validate` بررسی کنید. سپس در مرورگر، باز شدن `/retail-intelligence/` و اتصال WebSocket را بررسی کنید. پاسخ `/retail-intelligence/_stcore/health` نیز باید `200` باشد. [تنظیم Compose](../deploy/compose.public-demo.yaml) · [نمونهٔ مسیر Caddy](../deploy/caddy/public-demo.caddyfile)

پراکسی داخلی به ازای هر IP، نرخ درخواست‌های پویا را روی ۱۰ درخواست در ثانیه با ظرفیت جهش ۲۴ درخواست و سقف ۱۶ اتصال هم‌زمان تنظیم می‌کند. سقف منابع همین پراکسی ۰٫۳۵ هسته و ۶۴ MiB است.

### دسترسی محافظت‌شده با Caddy یا Nginx

برای داشبورد دارای ورود، استک اصلی را اجرا کنید و یک زیردامنه با گواهی معتبر در نظر بگیرید. نمونهٔ Nginx به پورت محلی داشبورد متصل می‌شود و HTTPS، احراز هویت HTTP Basic، WebSocket و محدودیت درخواست‌های پویا را تنظیم می‌کند. نام میزبان، مسیر گواهی، فایل احراز هویت و پورت داشبورد را جایگزین کنید. پیش از Reload، کل تنظیم Nginx را با `nginx -t` بررسی کنید. [نمونهٔ Nginx](../deploy/nginx/retail.conf.example)

اگر Caddy نسخهٔ ۲٫۸ یا جدیدتر را روی خود میزبان اجرا می‌کنید، `caddy hash-password` را تعاملی اجرا کنید. مقدار هش bcrypt را در متغیر `RETAIL_DASHBOARD_PASSWORD_HASH` در محیط خصوصی سرویس Caddy نگه دارید. نام میزبان و پورت مثال را متناسب با نصب خود تغییر دهید.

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

پیش از Reload، کل Caddyfile را در محیط سرویس اعتبارسنجی کنید. در این حالت، درخواست بدون اعتبارنامه باید پاسخ `401` دریافت کند. پس از ورود، داشبورد باید اتصال WebSocket را برقرار کند. [احراز هویت Caddy](https://caddyserver.com/docs/caddyfile/directives/basic_auth) · [پراکسی Caddy](https://caddyserver.com/docs/caddyfile/directives/reverse_proxy)

## بارگذاری اختیاری در PostgreSQL

اگر به بررسی یا تطبیق SQL نیاز دارید، Snapshot را جداگانه در PostgreSQL بارگذاری کنید. در `DATABASE_URL`، نام میزبان داخل Compose برابر `db` و پورت `5432` است. نویسه‌های رزروشدهٔ رمز را مطابق قواعد URL کدگذاری کنید. مثال زیر برای استک اصلی محلی است. برای نصب عملیاتی، گزینه‌های Compose و فایل محیطی همان نصب را به فرمان اضافه کنید.

```bash
read -r -p 'Snapshot ID: ' retail_snapshot_id
read -rs -p 'Database URL: ' DATABASE_URL
export DATABASE_URL
docker compose run --rm -e DATABASE_URL api python -m retail_intelligence.data load "/data/processed/$retail_snapshot_id"
unset DATABASE_URL
```

## عیب‌یابی

- اگر `/health/live` پاسخ `200` و `/health` پاسخ `503` می‌دهد، شناسه‌های Snapshot و اجرا، وجود فایل‌های موردنیاز و دسترسی خواندن آن‌ها را بررسی کنید.
- اگر داشبورد از مسیر پراکسی باز نمی‌شود، ابتدا مسیر سلامت Streamlit را روی پورت محلی یا از داخل شبکهٔ Docker امتحان کنید. سپس مقصد بالادستی پراکسی، پیشوند مسیر و گزارش کانتینرها را بررسی کنید.
- برای عیب‌یابی استقرار، `docker compose logs` را با همان نام پروژه، فایل محیط و فایل‌های Compose زمان راه‌اندازی اجرا کنید.

## به‌روزرسانی، پشتیبان‌گیری و بازگشت

خروجی‌های جدید را با همان ساختار نسخه‌دار منتقل کنید و پس از تأیید آن‌ها، شناسه‌ها را در فایل محیط به‌روز کنید. برای تغییر نسخهٔ نرم‌افزار، تصویر را با یک تگ تازه بسازید و تصویر، شناسه‌ها و داده‌های نسخهٔ قبل را برای بازگشت نگه دارید. با `bash deploy/retail.sh up` استک را به‌روز کنید. اگر از مسیر دموی عمومی استفاده می‌کنید، گزینهٔ `--public-demo` را پیش از `up` بگذارید. برای بازگشت، تگ تصویر و شناسه‌های تأییدشدهٔ قبلی را در فایل محیط انتخاب کنید و همان فرمان را اجرا کنید.

پیش از تغییر، از PostgreSQL و از پوشه‌های داده و خروجی تحلیل جداگانه پشتیبان بگیرید. دستور زیر فایل پشتیبان PostgreSQL را در یک مسیر تازه خارج از Volume ایجاد و فهرست محتوای آن را با `pg_restore` بررسی می‌کند.

```bash
bash deploy/retail.sh backup /private/backups/retail-YYYYMMDD.dump
```

برای تمرین بازیابی، یک پایگاه آزمایشی خالی بسازید و فایل را در همان پایگاه برگردانید. اگر Snapshot را در PostgreSQL بارگذاری کرده‌اید، شمارش ردیف‌ها و جمع‌های مالی پایگاه بازیابی‌شده را با Manifest آن Snapshot تطبیق دهید.

```bash
dc=(docker compose --project-name retail-decision --env-file "$RETAIL_DEPLOY_ENV_FILE" \
    -f compose.yaml -f compose.production.yaml)
"${dc[@]}" exec -T db sh -c 'createdb -U "$POSTGRES_USER" retail_restore_check'
"${dc[@]}" exec -T db sh -c 'pg_restore --exit-on-error -U "$POSTGRES_USER" -d retail_restore_check' \
    < /private/backups/retail-YYYYMMDD.dump
```

## بررسی خودکار

GitHub Actions سازگاری فایل قفل، Ruff، آزمون‌های Python و ساخت بسته را بررسی می‌کند. آزمون کانتینری، وضعیت API با پوشهٔ خالی و دادهٔ مصنوعی، ماندگاری PostgreSQL، بازیابی پشتیبان و مسیر دموی عمومی پشت Caddy را می‌سنجد. استقرار روی سرور با فرمان‌های این راهنما انجام می‌شود. [گردش‌کار CI](../.github/workflows/ci.yml)
