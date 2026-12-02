# بستهٔ اجرا و راهنمای استقرار

Docker Compose سه سرویس دارد. FastAPI خروجی‌های آفلاین را از مسیرهای فقط‌خواندنی می‌خواند. Streamlit از شبکهٔ داخلی Compose به FastAPI وصل می‌شود. PostgreSQL داده‌های تحلیلی را در Volume پایدار نگه می‌دارد. مسیر اجرای درخواست به PostgreSQL وابسته نیست. [معماری و انتخاب اجرای API](API.md)

## پیش‌نیاز داده و فایل‌ها

مراحل آماده‌سازی و آموزش را روی رایانهٔ دارای داده اجرا کنید. برای استقرار، پوشه‌های `data/processed/<snapshot_id>/` و `artifacts/<domain>/<snapshot_id>/` را با ساختار فعلی منتقل کنید. Artifactهای API شامل Parquet و `summary.json` هستند و مدل‌های Joblib برای سرویس‌دهی لازم نیستند. مسیرها پیش از اجرای Compose موجود و برای کاربر کانتینر با UID برابر ۱۰۰۰۱ خواندنی باشند. [دستورهای تولید خروجی](../README.md)

فایل `.env.example` را در یک فایل محلیِ نادیده‌گرفته‌شده به نام `.env` کپی کنید و `RETAIL_DB_PASSWORD` را جداگانه تنظیم کنید. `RETAIL_DB_USER` و `RETAIL_DB_NAME` نام‌های پایگاه را مشخص می‌کنند. `RETAIL_API_PORT` و `RETAIL_DASHBOARD_PORT` درگاه میزبان و `RETAIL_PROCESSED_DIR` و `RETAIL_ARTIFACT_DIR` مسیر فایل‌ها را مشخص می‌کنند. `RETAIL_COMPUTE_THREADS` پیش‌فرض ۲ است. برای چند Snapshot یا اجرای خاص، شناسه‌ها را در همین فایل تنظیم کنید. [نمونهٔ متغیرها](../.env.example) · [گزینش نسخه](API.md#انتخاب-نسخهٔ-داده-و-اجرا)

## اجرای محلی یا Ubuntu

از ریشهٔ مخزن و پس از آماده‌کردن فایل‌های یادشده، اجرا کنید.

```console
docker compose config --quiet
docker compose build api
docker compose up -d --wait
docker compose ps
```

آزمون آمادگی API به `/health`، داشبورد به `/_stcore/health` و PostgreSQL به `pg_isready` متصل می‌شود. اگر API خروجی آفلاین لازم را پیدا نکند، پاسخ ۵۰۳ حوزهٔ غایب را مشخص می‌کند. درگاه پیش‌فرض میزبان برای داشبورد ۸۵۰۱ و برای API ۸۰۰۰ است. هر دو به loopback میزبان متصل‌اند. PostgreSQL فقط از شبکهٔ Compose در دسترس است. از دستگاه دیگری می‌توان برای نسخهٔ خصوصی از تونل SSH به loopback استفاده کرد. [آمادگی سرویس در Compose](https://docs.docker.com/compose/how-tos/startup-order/)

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

## CI

Workflow با Python 3.11 وابستگی‌ها را از فایل قفل نصب می‌کند، Ruff و Pytest با پایگاه آزمایشی را اجرا می‌کند و Wheel و بستهٔ منبع را می‌سازد. Job کانتینر، Compose را بررسی و تصویر API و داشبورد را می‌سازد. با پوشهٔ ورودی خالی، شروع داشبورد، رسیدن به OpenAPI و وضعیت مورد انتظار API بررسی می‌شوند. [Workflow](../.github/workflows/ci.yml)
