# پلتفرم تحلیل و تصمیم‌گیری خرده‌فروشی

[English](README.md)

نسخه ۱.۰.۰

این پلتفرم تراکنش‌ها را به شاخص‌های قابل تطبیق فروش تبدیل می‌کند، پیش‌بینی چهار هفتهٔ آینده را ارزیابی می‌کند، سناریوهای قیمت را می‌سنجد و الگوهای مشتری و کمپین را خلاصه می‌کند. منشأ هر خروجی از طریق نسخهٔ داده، شناسهٔ اجرا و فرض‌های روش قابل پیگیری است.

نتایج آمادهٔ Complete Journey را در داشبورد آنلاین ببینید. [باز کردن دموی آنلاین](https://82.22.175.58/retail-intelligence/)

![نمای مدیریتی داشبورد با دادهٔ مصنوعی](docs/images/synthetic-overview.png)

## قابلیت‌ها

| حوزه | کاربرد تجاری |
|---|---|
| عملکرد فروشگاه | بررسی دریافتی‌ها، سفارش‌ها، تخفیف‌ها، خانوارهای فعال و روند فروش در دوره‌های هم‌مقیاس |
| پیش‌بینی تقاضا | مقایسهٔ مدل‌های مبنا و LightGBM با ارزیابی غلتان و بازه‌های تجربی پیش‌بینی |
| قیمت‌گذاری | بررسی رابطهٔ مشاهده‌شدهٔ قیمت و مقدار و مقایسهٔ سناریوهای درآمد یا سود ناخالص در دامنهٔ پشتیبانی‌شده |
| مشتری و رشد | پروفایل RFM و K-means، ریسک عدم خرید ۶۰روزه، دریافتی ۹۰روزه، ماندگاری، قواعد سبد و پنجره‌های کمپین |

## معماری و ساختار

آماده‌سازی داده با Python 3.11 و PyArrow، و پردازش آفلاین با pandas، scikit-learn، LightGBM و statsmodels انجام می‌شود. PostgreSQL و SQL مسیر اختیاری تطبیق تحلیلی هستند. FastAPI خروجی معتبر را به داشبورد Streamlit و Plotly سرو می‌کند. Docker Compose سرویس‌ها را اجرا می‌کند و GitHub Actions بررسی پیوسته را انجام می‌دهد.

| مسیر | مسئولیت |
|---|---|
| `src/retail_intelligence/` | مهندسی داده، تحلیل آفلاین، API و داشبورد |
| `sql/` و `tests/` | طرح پایگاه، پرس‌وجوهای تحلیلی و آزمون‌ها |
| `deploy/` و `.github/workflows/` | تنظیمات عملیاتی و بررسی خودکار CI |
| `docs/` | چهار راهنمای فارسی کاربر، روش‌شناسی، معماری و استقرار |

## شروع سریع

[uv](https://docs.astral.sh/uv/getting-started/installation/) و Git را نصب کنید. در GitHub نشانی **Code → HTTPS** را برای Clone بردارید و وارد پوشهٔ ریپوی دریافت‌شده شوید. ریشهٔ مخزن شامل `pyproject.toml`، `uv.lock`، `src/` و `tests/` است. دستورها را از همین مسیر اجرا کنید. در صورت دریافت ZIP سورس، پس از استخراج به همین ریشه بروید.

```console
git clone https://github.com/amir-9473/retail-decision-intelligence.git
cd retail-decision-intelligence
```

```console
uv python install 3.11
uv sync --locked
uv run --locked python -m retail_intelligence.local --demo
```

راه‌انداز API و داشبورد را اجرا می‌کند و نشانی محلی مرورگر را نشان می‌دهد. در ویندوز، `Start-Retail-Dashboard.cmd` همان دو سرویس را راه می‌اندازد. پنجرهٔ راه‌انداز را در طول استفاده باز نگه دارید. دادهٔ مصنوعی در نوار کناری برچسب دارد و برای نمایش رفتار نرم‌افزار است. می‌توان خروجی معتبر واقعی را بدون آموزش مجدد اجرا کرد. [راهنمای کاربر](docs/USER_GUIDE.fa.md)

## دیتاست واقعی و بازتولید

نسخهٔ اصلی The Complete Journey را از Dunnhumby دریافت کنید. هشت CSV با نام و سرستون اصلی را در `data/raw/` استخراج کنید. [فرهنگ داده و فهرست ورودی‌ها](docs/METHODOLOGY_AND_RESULTS.fa.md) جزئیات را توضیح می‌دهد. در سورس، نمونهٔ مصنوعی قابل تولید است.

```console
uv run --locked python -m retail_intelligence.pipeline run --work-dir data/interim/reproduction --threads 2
uv run --locked python -m retail_intelligence.pipeline verify --data-root data/interim/reproduction/processed --artifact-root data/interim/reproduction/artifacts --require-checksums
```

برای هر اجرا مسیر کاری تازه انتخاب کنید. `run.json` شناسهٔ Snapshot و Runها را ثبت می‌کند. پیش از اجرا، `RETAIL_DATA_ROOT` و `RETAIL_ARTIFACT_ROOT` را روی دو مسیر اعتبارسنجی‌شده تنظیم کنید. در صورت یکسان بودن نسخهٔ داده و تنظیمات مدل، از خروجی آماده استفاده کنید. [منبع داده](https://www.dunnhumby.com/source-files/) · [شرایط استفادهٔ Dunnhumby](https://www.dunnhumby.com/terms-and-conditions/)

## ارزیابی و محدودیت‌ها

در دادهٔ واقعی Complete Journey، مدل ترکیبی به **WAPE اعتبارسنجی 39.43%** و **WAPE تاریخی 35.62%** رسید. WAPE تاریخی میانگین متحرک **36.11%** بود و همین مدل RMSE تاریخی کمتری داشت. اجرا **2,595,732 قلم تراکنش** و **276,484 سبد** را پوشش داد. **0 از 12** پروفایل قیمت از کنترل سناریو گذشتند، **114** قاعدهٔ سبد به‌دست آمد و **83.84%** خانوارهای واجد شرایط تا ۲۸ روز خرید مجدد داشتند. [نتایج اندازه‌گیری‌شده و بازتولید](docs/METHODOLOGY_AND_RESULTS.fa.md)

هدف پیش‌بینی فروش هفتگی ثبت‌شده است. موجودی و دسترسی محصول در پوشش داده نیستند. تخمین قیمت و کمپین روابط مشاهده‌ای را توصیف می‌کند. سناریوی سود به هزینهٔ ورودی وابسته است و ارزش مشتری دریافتی ۹۰روزه در پنل را می‌سنجد.

## API، Docker و استقرار

درگاه معمول API برابر ۸۰۰۰ است. Swagger در `/docs`، سلامت پردازش در `/health/live` و آمادگی در `/health` در دسترس است. درگاه معمول Streamlit برابر ۸۵۰۱ است. برای Docker مسیر داده و فایل محیط خصوصی را آماده کنید، سپس `docker compose up -d --build --wait` را اجرا کنید. دموی عمومی با تنظیم تکمیلی Compose در مسیر `/retail-intelligence/`، پشت سایت HTTPS موجود در Caddy و یک پراکسی داخلی محدودکنندهٔ درخواست اجرا می‌شود. GitHub Actions در Push و PR، CI را اجرا می‌کند. استقرار محیط عملیاتی فرایند جداگانه‌ای دارد. [راهنمای استقرار](docs/DEPLOYMENT.fa.md)

## آزمون‌ها و مستندات

```console
uv run --locked ruff check .
uv run --locked ruff format --check .
uv run --locked pytest
```

برای آزمون یکپارچهٔ PostgreSQL، `TEST_DATABASE_URL` باید به یک پایگاه آزمایشی خالی اشاره کند. [راهنمای کاربر](docs/USER_GUIDE.fa.md) · [روش‌شناسی](docs/METHODOLOGY_AND_RESULTS.fa.md) · [معماری](docs/ARCHITECTURE.fa.md) · [استقرار](docs/DEPLOYMENT.fa.md)

## مجوز

مجوز نرم‌افزار [MIT](LICENSE) است. استفاده از The Complete Journey تابع شرایط ناشر داده است. نسخهٔ داده را از Dunnhumby دریافت کنید و قبل از اشتراک‌گذاری داده یا خروجی، دامنهٔ استفادهٔ مجاز را بررسی کنید. [منبع داده](https://www.dunnhumby.com/source-files/) · [شرایط ناشر](https://www.dunnhumby.com/terms-and-conditions/)
