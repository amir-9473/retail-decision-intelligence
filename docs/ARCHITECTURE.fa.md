# معماری و جریان داده

پروژه ساختار Modular Monolith دارد و با Python 3.11 پیاده‌سازی شده است. آماده‌سازی داده، تحلیل، آموزش و پاسخ‌گویی به درخواست‌ها نقطهٔ ورود جداگانه دارند و همه در یک بسته قرار می‌گیرند.

```mermaid
flowchart LR
    CSV["Dunnhumby CSVs"] --> ETL["Validation and ETL"]
    ETL --> PQ["Versioned Parquet snapshot"]
    PQ --> DB["PostgreSQL and SQL reconciliation"]
    PQ --> Jobs["Offline retail, forecast, pricing, customer and growth jobs"]
    Jobs --> Runs["Versioned Parquet and JSON outputs"]
    Runs --> API["FastAPI and Pydantic"]
    PQ --> API
    Scenario["Constrained price scenario"] --> API
    API --> Dashboard["Streamlit and Plotly"]
    Dashboard --> Browser["Analyst browser"]
```

## مرزهای ماژول‌ها

| ماژول | مسئولیت و قرارداد |
|---|---|
| `data` | اعتبارسنجی هشت فایل خام، انواع دادهٔ Arrow و بررسی ردیف‌ها. شناسهٔ Snapshot از هش ورودی‌ها به دست می‌آید. بارگذاری در PostgreSQL با تراکنش، قفل و تطبیق تعداد ردیف‌ها و مبالغ بر حسب سنت انجام می‌شود. |
| `analytics` | ساخت رسید، محاسبهٔ شاخص‌ها در دوره‌های زمانی، تجمیع گروه‌ها و تطبیق با PostgreSQL. تعریف رسید واجد شرایط در تحلیل مشتری و رشد مشترک است. |
| `forecasting` | ساخت ویژگی‌های هفتگی تا مبدأ پیش‌بینی، انتخاب مدل با اعتبارسنجی زمانی، مقایسهٔ تاریخی و تولید خروجی آفلاین. |
| `pricing` | تحلیل داده در سطح محصول، فروشگاه و هفته، برآورد توصیفی و بررسی اعتبار پروفایل قیمت. تابع شبیه‌ساز قیمت‌های مجاز را با هزینه و محدودیت‌های ورودی ارزیابی می‌کند. |
| `customers` | ساخت ویژگی‌های خانوار در هر برش زمانی، بخش‌بندی و ارزیابی احتمال خرید نکردن و دریافتی آینده. |
| `growth` | سنجش ماندگاری هم‌گروه‌ها، استخراج قواعد خرید دو محصول و مقایسهٔ توصیفی بازه‌های کمپین. |
| `api` | اعتبارسنجی ساختار داده و تعریف قرارداد HTTP. پاسخ حاوی داده، شناسهٔ Snapshot و در صورت نیاز شناسهٔ اجرا را دارد. مسیر پیش‌بینی ردیف‌ها را هنگام خواندن Parquet فیلتر می‌کند و مسیر کاتالوگ ستون‌های لازم را می‌خواند. |
| `dashboard` | نمایش صفحات در Streamlit، رسم نمودار با Plotly و گزارش خطاها. داده‌ها و نتیجهٔ سناریوی قیمت را از API دریافت می‌کند. |

## اجرای آفلاین و درخواست‌های تعاملی

در لایهٔ HTTP، `api/app.py` راه‌اندازی، مسیرهای سلامت، پاسخ خطا و ثبت Routerها را مدیریت می‌کند. مسیرهای فروش، پیش‌بینی و قیمت در `api/retail_routes.py` و مسیرهای مشتریان و رشد در `api/insight_routes.py` تعریف شده‌اند. دسترسی درخواست‌ها به `ArtifactStore` و قالب مشترک شناسهٔ نسخه و صفحه‌بندی در `api/routing.py` قرار دارند. [مستندات Router در FastAPI](https://fastapi.tiangolo.com/tutorial/bigger-applications/)

آماده‌سازی دوبارهٔ ورودی یکسان، همان مسیر Snapshot را برمی‌گرداند. بارگذاری مجدد Snapshot ثبت‌شده در PostgreSQL وضعیت `already_loaded` می‌دهد. مدل‌ها و تحلیل‌ها فایل‌های Parquet و خلاصهٔ نسخه‌دار تولید می‌کنند. API هنگام راه‌اندازی، ترکیب سازگاری از Snapshot و خروجی تحلیل‌ها را انتخاب می‌کند. برای بازتولید پاسخ، شناسهٔ Snapshot و شناسه‌های اجرا را در پیکربندی تعیین کنید. [انتخاب نسخهٔ داده و اجرا](USER_GUIDE.fa.md)

مدل‌ها روی CPU آموزش می‌بینند. بذر تصادفی، تنظیمات، پنجره‌های زمانی و معیارها در خروجی هر اجرا ثبت می‌شوند. داشبورد نتایج آماده را نمایش می‌دهد و شبیه‌ساز قیمت در زمان درخواست، سناریو را با پروفایل قیمت موجود و ورودی کاربر محاسبه می‌کند. PostgreSQL برای بارگذاری و تطبیق داده با SQL به کار می‌رود. Compose اصلی، API، داشبورد و PostgreSQL را در یک شبکهٔ داخلی اجرا می‌کند. فایل‌های تحلیلی فقط‌خواندنی‌اند و دادهٔ PostgreSQL در Docker Volume نگه‌داری می‌شود. [راهنمای استقرار](DEPLOYMENT.fa.md)

## نقاط ورود اصلی

| مسیر | توابع |
|---|---|
| `data.prepare` و `data.postgres` | `prepare_snapshot`، `read_manifest`، `load_snapshot` |
| `analytics.metrics` | `basket_totals`، `eligible_purchases`، `retail_kpis` |
| `forecasting.pipeline` | `run_forecasting` |
| `pricing.pipeline` و `pricing.scenario` | `run_pricing`، `simulate_price` |
| `customers.pipeline` و `growth.pipeline` | `run_customer_analysis`، `run_growth_analysis` |
| `api.app` و `dashboard.app` | `create_app`، `main` |

## پیکربندی و سازگاری نسخه‌ها

نسخهٔ نرم‌افزار در بستهٔ Python، OpenAPI و تگ تصویر نمونهٔ استقرار ثبت می‌شود. Snapshot از هش دادهٔ ورودی به دست می‌آید و هر اجرای تحلیلی شناسهٔ مستقلی دارد. مسیر داده و شناسه‌های اجرا از طریق متغیرهای محیطی تعیین می‌شوند. `pipeline run` تحلیل‌ها را در یک پوشهٔ تازه اجرا می‌کند و تعداد Threadهای محاسباتی قابل تنظیم است. `pipeline verify` به بررسی Manifest و خروجی هر حوزه پیش از راه‌اندازی کمک می‌کند. [راهنمای پیکربندی API](USER_GUIDE.fa.md)
