# معماری و جریان داده

پروژه یک مونولیت ماژولار Python 3.11 است. آماده‌سازی داده، تحلیل، آموزش و سرویس‌دهی نقطهٔ ورود مستقل دارند و در یک بسته نگهداری می‌شوند.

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
| `data` | کنترل هشت فایل خام، تیپ Arrow و حسابرسی سطرها. نام Snapshot از هش ورودی‌ها می‌آید. بارگذاری PostgreSQL با تراکنش، قفل و تطبیق شمارش و سنت انجام می‌شود. |
| `analytics` | ساخت رسید و KPIهای زمانی، تجمیع گروه‌ها و کنترل تطبیق PostgreSQL. تعریف رسید واجد شرایط برای تحلیل مشتری و رشد در همین لایه مشترک است. |
| `forecasting` | ویژگی‌های هفتگی در دسترس تا مبدأ، انتخاب بر اساس اعتبارسنجی زمانی، مقایسهٔ تاریخی و ساخت خروجی پیش‌بینی آفلاین. |
| `pricing` | پنل محصول–فروشگاه–هفته، برآورد توصیفی و کنترل کیفیت پروفایل. تابع مستقل سناریو، شبکهٔ قیمت را با هزینه و قیود داده‌شده ارزیابی می‌کند. |
| `customers` | ساخت ویژگی خانوار در هر برش، بخش‌بندی و ارزیابی زمانی عدم خرید و درآمد. |
| `growth` | ماندگاری هم‌گروه، قواعد جهت‌دار زوج محصول و مقایسهٔ توصیفی پنجره‌های کمپین. |
| `api` | اعتبارسنجی Schema و قرارداد HTTP. هر پاسخ داده نسخهٔ Snapshot و در صورت کاربرد شناسهٔ اجرا دارد. مسیرهایی مانند پیش‌بینی محصول از فیلتر Parquet و کاتالوگ از ستون‌گزینی استفاده می‌کنند. |
| `dashboard` | نماهای Streamlit، قالب‌بندی Plotly و وضعیت‌های خطا. از API برای داده، مقایسه و سناریو استفاده می‌کند. |

## اجرای آفلاین و درخواست‌های تعاملی

در لایهٔ HTTP، `api/app.py` چرخهٔ راه‌اندازی، مسیر سلامت، پاسخ خطا و اتصال Routerها را تعریف می‌کند. مسیرهای فروش، پیش‌بینی و قیمت در `api/retail_routes.py` و مسیرهای مشتریان و رشد در `api/insight_routes.py` ثبت می‌شوند. وابستگی درخواست به `ArtifactStore` و قالب مشترک نسخه و صفحه‌بندی در `api/routing.py` قرار دارند. [مستندات Router در FastAPI](https://fastapi.tiangolo.com/tutorial/bigger-applications/)

آماده‌سازی یک Snapshot یکسان، همان مسیر را برمی‌گرداند. بارگذاری مجدد Snapshot ثبت‌شده در PostgreSQL وضعیت `already_loaded` می‌دهد. اجراهای مدل و تحلیل، خروجی‌های Parquet و خلاصهٔ نسخه‌دار تولید می‌کنند. API هنگام شروع یک ترکیب سازگار از Snapshot و اجراها را انتخاب می‌کند. این تصمیم را می‌توان از طریق شناسهٔ اجرا تثبیت کرد تا نتیجهٔ رابط تکرارپذیر باشد. [قرارداد نسخه‌گذاری](USER_GUIDE.fa.md)

مدل‌ها روی CPU آموزش می‌بینند و بذر، تنظیمات، پنجره‌ها و معیارها در خروجی‌های اجرا ثبت می‌شوند. در حالت معمول داشبورد نتایج آماده را نمایش می‌دهد. درخواست قیمت از پروفایل از پیش تحلیل‌شده و موتور سناریو برای محاسبهٔ محدود روز اجرا استفاده می‌کند. PostgreSQL برای بارگذاری، بررسی SQL و تطبیق تحلیلی به‌کار می‌رود. Compose سه فرایند را با اتصال داخلی، دادهٔ تحلیلی فقط‌خواندنی و Volume پایدار PostgreSQL اجرا می‌کند. [راهنمای استقرار](DEPLOYMENT.fa.md)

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

نسخهٔ کد در Python، OpenAPI و تنظیم نمونهٔ تصویر عملیات یکسان است. Snapshot به هش دادهٔ ورودی وابسته است و هر اجرای تحلیلی می‌تواند همراه با شناسهٔ مستقل خود انتخاب شود. مسیر داده و اجرای مدنظر از متغیرهای محیطی تعیین می‌شوند. `pipeline run` کارهای آفلاین را با CPU محدود در مسیر جدید هماهنگ می‌کند و `pipeline verify` پیش از راه‌اندازی، Manifest و خروجی هر حوزه را می‌سنجد. [راهنمای پیکربندی API](USER_GUIDE.fa.md)
