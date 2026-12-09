# پلتفرم تحلیل و تصمیم‌گیری خرده‌فروشی

[English](README.md)

نسخهٔ ۱.۰.۰

این پلتفرم از تراکنش‌های خرده‌فروشی برای محاسبهٔ شاخص‌های فروش، ارزیابی پیش‌بینی چهارهفته‌ای، بررسی سناریوهای قیمت‌گذاری و تحلیل رفتار خرید و کمپین‌ها استفاده می‌کند. هر نتیجه به نسخهٔ داده، شناسهٔ اجرای تحلیل و فرض‌های همان روش ارجاع دارد.

نتایج آمادهٔ Complete Journey را در داشبورد آنلاین ببینید. [باز کردن دموی آنلاین](https://82.22.175.58/retail-intelligence/)

![نمای مدیریتی داشبورد با دادهٔ مصنوعی](docs/images/synthetic-overview.png)

## قابلیت‌ها

| حوزه | کاربرد تجاری |
|---|---|
| عملکرد فروشگاه | بررسی دریافتی فروشنده، تعداد رسید، تخفیف، خانوارهای فعال و روند فروش در دوره‌های قابل مقایسه |
| پیش‌بینی تقاضا | مقایسهٔ مدل‌های مبنا و LightGBM با اعتبارسنجی زمانی در پنجره‌های متوالی و بازه‌های تجربی پیش‌بینی |
| قیمت‌گذاری | بررسی رابطهٔ مشاهده‌شدهٔ قیمت و مقدار فروش و مقایسهٔ سناریوهای درآمد یا سود ناخالص در دامنهٔ معتبر قیمت |
| مشتری و رشد | بخش‌بندی با RFM و K-means، احتمال خرید نکردن در ۶۰ روز، برآورد دریافتی ۹۰روزه، ماندگاری، قواعد سبد و بررسی بازه‌های کمپین |

## معماری و ساختار

Python 3.11 و PyArrow داده را آماده می‌کنند. تحلیل‌ها با pandas، scikit-learn، LightGBM و statsmodels اجرا می‌شوند. PostgreSQL مسیر اختیاری برای تطبیق نتایج با SQL است. FastAPI خروجی‌های معتبر را در اختیار داشبورد Streamlit قرار می‌دهد و Plotly نمودارها را نمایش می‌دهد. Docker Compose سرویس‌ها را اجرا می‌کند و GitHub Actions آزمون‌های خودکار را انجام می‌دهد.

| مسیر | مسئولیت |
|---|---|
| `src/retail_intelligence/` | مهندسی داده، تحلیل آفلاین، API و داشبورد |
| `sql/` و `tests/` | طرح پایگاه، پرس‌وجوهای تحلیلی و آزمون‌ها |
| `deploy/` و `.github/workflows/` | تنظیمات عملیاتی و بررسی خودکار CI |
| `docs/` | راهنمای کاربر، روش‌شناسی، معماری و استقرار |

## شروع سریع

Git و uv را نصب کنید. سپس مخزن را با دستورهای زیر دریافت کنید. اگر فایل ZIP کد منبع را از GitHub گرفته‌اید، پس از استخراج به پوشه‌ای بروید که `pyproject.toml` و `uv.lock` در آن قرار دارند. دستورهای راه‌اندازی را از ریشهٔ مخزن اجرا کنید. [نصب uv](https://docs.astral.sh/uv/getting-started/installation/)

```console
git clone https://github.com/amir-9473/retail-decision-intelligence.git
cd retail-decision-intelligence
```

```console
uv python install 3.11
uv sync --locked
uv run --locked python -m retail_intelligence.local --demo
```

راه‌انداز API و داشبورد را اجرا می‌کند و نشانی محلی را نشان می‌دهد. در ویندوز می‌توانید فایل `Start-Retail-Dashboard.cmd` را دوبار کلیک کنید. اگر محیط Python هنوز آماده نباشد، این فایل از uv برای آماده‌سازی آن استفاده می‌کند. در طول استفاده پنجرهٔ راه‌انداز را باز نگه دارید. نوار کناری، نمونهٔ مصنوعی را با برچسب `Synthetic test data` مشخص می‌کند. [راهنمای کاربر](docs/USER_GUIDE.fa.md)

## دادهٔ واقعی و بازتولید نتایج

نسخهٔ اصلی The Complete Journey را از Dunnhumby دریافت کنید. هشت فایل CSV را با نام و سرستون اصلی در `data/raw/` قرار دهید. [فرهنگ داده و فهرست ورودی‌ها](docs/METHODOLOGY_AND_RESULTS.fa.md)

```console
uv run --locked python -m retail_intelligence.pipeline run --work-dir data/interim/reproduction --threads 2
uv run --locked python -m retail_intelligence.pipeline verify --data-root data/interim/reproduction/processed --artifact-root data/interim/reproduction/artifacts --require-checksums
```

برای هر اجرای خط لوله پوشهٔ کاری تازه‌ای انتخاب کنید. فایل `run.json` شناسهٔ Snapshot و شناسه‌های اجرای تحلیل‌ها را ثبت می‌کند. پیش از باز کردن داشبورد، `RETAIL_DATA_ROOT` و `RETAIL_ARTIFACT_ROOT` را روی پوشه‌های اعتبارسنجی‌شده تنظیم کنید و راه‌انداز را بدون گزینهٔ `--demo` اجرا کنید. اگر خروجی آماده با نسخهٔ داده و تنظیمات مدل سازگار است، همان خروجی را به کار ببرید. [منبع داده](https://www.dunnhumby.com/source-files/) · [شرایط استفادهٔ Dunnhumby](https://www.dunnhumby.com/terms-and-conditions/)

## ارزیابی و محدودیت‌ها

در دادهٔ واقعی Complete Journey، WAPE مدل ترکیبی در اعتبارسنجی **۳۹٫۴۳٪** و در مقایسهٔ تاریخی **۳۵٫۶۲٪** بود. میانگین متحرک در مقایسهٔ تاریخی به WAPE برابر **۳۶٫۱۱٪** رسید و RMSE کمتری داشت. تحلیل **۲٬۵۹۵٬۷۳۲ قلم تراکنش** و **۲۷۶٬۴۸۴ سبد** را پوشش داد. هیچ‌یک از ۱۲ پروفایل قیمت شرایط شبیه‌ساز را احراز نکردند. تحلیل سبد **۱۱۴ قاعده** به دست داد و **۸۳٫۸۴٪** خانوارهای واجد شرایط ظرف ۲۸ روز دوباره خرید کردند. [نتایج و روش ارزیابی](docs/METHODOLOGY_AND_RESULTS.fa.md)

پیش‌بینی بر فروش هفتگی ثبت‌شده تمرکز دارد. دادهٔ منبع موجودی و در دسترس بودن کالا را پوشش نمی‌دهد. تحلیل قیمت و کمپین روابط مشاهده‌شده را توصیف می‌کند. سناریوی سود از هزینهٔ فرضی استفاده می‌کند و سنجهٔ ارزش مشتری، دریافتی فروشنده از خانوار در افق ۹۰ روزه را برآورد می‌کند.

## API، Docker و استقرار

در اجرای محلی، پورت پیش‌فرض API برابر ۸۰۰۰ و پورت Streamlit برابر ۸۵۰۱ است. راهنمای تعاملی API در `/docs`، سلامت پردازش در `/health/live` و آمادگی داده در `/health` در دسترس‌اند. راهنمای استقرار، اجرای محلی با Docker، نصب روی Ubuntu و انتشار داشبورد از طریق Caddy یا Nginx را پوشش می‌دهد. GitHub Actions آزمون‌ها را هنگام push و pull request اجرا می‌کند. [راهنمای استقرار](docs/DEPLOYMENT.fa.md)

## آزمون‌ها و مستندات

```console
uv run --locked ruff check .
uv run --locked ruff format --check .
uv run --locked pytest
```

برای آزمون یکپارچهٔ PostgreSQL، `TEST_DATABASE_URL` باید به یک پایگاه آزمایشی خالی اشاره کند. [راهنمای کاربر](docs/USER_GUIDE.fa.md) · [روش‌شناسی](docs/METHODOLOGY_AND_RESULTS.fa.md) · [معماری](docs/ARCHITECTURE.fa.md) · [استقرار](docs/DEPLOYMENT.fa.md)

## مجوز

مجوز نرم‌افزار [MIT](LICENSE) است. استفاده از The Complete Journey تابع شرایط ناشر داده است. نسخهٔ داده را از Dunnhumby دریافت کنید و قبل از اشتراک‌گذاری داده یا خروجی، دامنهٔ استفادهٔ مجاز را بررسی کنید. [منبع داده](https://www.dunnhumby.com/source-files/) · [شرایط ناشر](https://www.dunnhumby.com/terms-and-conditions/)
