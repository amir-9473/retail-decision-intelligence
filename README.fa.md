# پلتفرم تحلیل و تصمیم‌گیری خرده‌فروشی

[English README](README.md)

این پروژه تراکنش‌های خرده‌فروشی را به شاخص‌های فروش، پیش‌بینی مقدار فروش، سناریوهای قیمت و تحلیل مشتری و رشد تبدیل می‌کند. API با FastAPI و داشبورد انگلیسی با Streamlit و Plotly ساخته شده‌اند. پردازش داده و آموزش مدل آفلاین انجام می‌شوند و داشبورد خروجی‌های آماده را از API می‌خواند.

![نمای داشبورد با دادهٔ آزمایشی مصنوعی](docs/images/synthetic-overview.png)

| بخش | خروجی |
|---|---|
| عملکرد فروش | جمع دریافتی فروشنده، تعداد و ارزش سبد، خانوار فعال و روند فروش |
| پیش‌بینی فروش | پیش‌بینی هفتگی برای افق چهار هفته، مدل‌های مقایسه‌ای و بازهٔ P10–P90 |
| تحلیل و شبیه‌سازی قیمت | روابط مشاهده‌ای قیمت و فروش و سناریوهای مقید درآمد یا سود ناخالص |
| تحلیل مشتری | بخش‌بندی RFM و K-means، ریسک خرید نکردن در ۶۰ روز و پیش‌بینی دریافتی ۹۰روزه |
| تحلیل رشد | تکرار خرید، ماندگاری هم‌گروه، قواعد سبد و مقایسهٔ توصیفی کمپین‌ها |

## قبل از شروع

پوشهٔ مناسب برای اجرا همان پوشه‌ای است که `pyproject.toml`، `uv.lock` و `Start-Retail-Dashboard.cmd` داخل آن‌اند. اگر ZIP را دریافت کردی، ابتدا کل آن را استخراج کن. اجرای دستورها از داخل ZIP یا از پوشهٔ والد، مسیرهای نسبی پروژه را درست پیدا نمی‌کند.

**ZIP انتشار و مخزن GitHub شامل سورس و مولد نمونهٔ مصنوعی‌اند.** فایل‌های اصلی Dunnhumby، Snapshotهای پردازش‌شده و خروجی تحلیل و آموزش در فضای خصوصی نگهداری می‌شوند. نسخه‌ای که تازه استخراج شده با برچسب **Synthetic test data** باز می‌شود. در این حالت بعضی جدول‌ها خالی‌اند و داشبورد پیام مناسب نشان می‌دهد. برای دیدن دادهٔ واقعی، ابتدا داده و خروجی‌های آماده را فراهم کن.

## نصب و اجرای سریع روی ویندوز

اگر `uv` از قبل روی سیستم نصب است، می‌توانی به اجرای فایل CMD بروی. برای نصب اولیه با WinGet، این دستور را در PowerShell اجرا کن. [راهنمای رسمی نصب uv](https://docs.astral.sh/uv/getting-started/installation/#winget)

```powershell
winget install --id=astral-sh.uv -e
```

پس از نصب، یک PowerShell تازه باز کن. اگر همان پنجرهٔ قبلی هنوز `uv` را پیدا نمی‌کند، اضافه‌کردن مسیر WinGet فقط برای همان نشست کافی است.

```powershell
$env:Path += ";$env:LOCALAPPDATA\Microsoft\WinGet\Links"
uv --version
```

در File Explorer روی `Start-Retail-Dashboard.cmd` دوبار کلیک کن. این فایل در صورت نیاز محیط پایتون را از `uv.lock` نصب می‌کند، API و Streamlit را روی لپ‌تاپ بالا می‌آورد و آدرس داشبورد را در مرورگر باز می‌کند. پنجرهٔ راه‌انداز را تا پایان استفاده باز بگذار. اگر پورت پیش‌فرض اشغال باشد، آدرس جایگزین در همان پنجره چاپ می‌شود. راه‌انداز در پوشه‌ای که Snapshot آماده دارد همان داده را می‌خواند. در پوشهٔ تازه به‌طور خودکار نمونهٔ مصنوعی می‌سازد.

برای اجرای دستی یا آماده‌سازی داده، در ریشهٔ پروژه این محیط را آماده کن. پروژه روی Python 3.11 اجرا می‌شود.

```powershell
uv python install 3.11
uv sync --locked
uv run --locked python --version
```

## دانلود و قراردادن دادهٔ واقعی

1. در صفحهٔ رسمی Dunnhumby بخش **The Complete Journey** را پیدا کن و گزینهٔ **Download 'The Complete Journey'** را بزن. مراحل نمایش‌داده‌شده توسط ناشر را تکمیل کن. نسخهٔ موردنیاز پروژه همان مجموعهٔ دارای هشت فایل CSV زیر است. [صفحهٔ رسمی دانلود داده](https://www.dunnhumby.com/source-files/) · [شرایط استفادهٔ ناشر](https://www.dunnhumby.com/terms-and-conditions/)
2. فایل دانلودشده را استخراج کن. در کنار `README.md` پوشهٔ `data` و زیر آن `raw` را بساز. هشت CSV را **مستقیم داخل `data/raw/`** بگذار. اگر آرشیو ناشر یک زیرپوشهٔ اضافی دارد، به داخلش برو و خود CSVها را کپی کن.
3. نام فایل‌ها، پسوند `.csv` و ترتیب ستون‌ها را حفظ کن. فایل PDF راهنمای ناشر برای اجرا اختیاری است. به‌خصوص املای `coupon_redempt.csv` و `hh_demographic.csv` را بررسی کن. [فرهنگ و قواعد ورودی داده](docs/DATA_DICTIONARY.md)

```text
project/
├── README.md
├── README.fa.md
├── Start-Retail-Dashboard.cmd
├── pyproject.toml
└── data/
    └── raw/
        ├── campaign_desc.csv
        ├── campaign_table.csv
        ├── causal_data.csv
        ├── coupon.csv
        ├── coupon_redempt.csv
        ├── hh_demographic.csv
        ├── product.csv
        └── transaction_data.csv
```

اگر فایل‌های اصلی را قبلاً دانلود کرده‌ای، همان هشت CSV را از پوشهٔ قبلی به `data/raw/` این نسخه کپی کن. دادهٔ دیگری هم می‌تواند پس از تطبیق با ساختار و معنای ستون‌های همین قرارداد وارد خط لوله شود. برای فایل یا پایگاه داده با طرح متفاوت، ابتدا مبدل ورودی لازم است.

## ساخت خروجی‌های واقعی و بازکردن داشبورد

کپی فایل‌ها به `data/raw/` مرحلهٔ ورودی است. برای نمایش دادهٔ واقعی، یک بار Snapshot و پنج نوع خروجی تحلیلی زیر را بساز. این دستورها را در PowerShell، از ریشهٔ پروژه و در همان پنجره اجرا کن.

```powershell
$Snapshot = uv run --locked python -m retail_intelligence.data prepare
if ($LASTEXITCODE -ne 0) { throw 'Data preparation failed.' }
uv run --locked python -m retail_intelligence.data verify "$Snapshot"
```

دستور اول مسیر `data/processed/<snapshot_id>` را چاپ می‌کند. `manifest.json` در همان پوشه شناسهٔ ورودی، هش‌ها، شمارش سطر و جمع‌های مالی را ثبت می‌کند. اجرای دوباره با فایل‌های یکسان همان Snapshot را استفاده می‌کند.

فرمان‌های بعدی را به‌ترتیب اجرا کن و پیش از ادامه از موفقیت هر مرحله مطمئن شو. پیش‌بینی و بعضی تحلیل‌ها بسته به سرعت لپ‌تاپ زمان می‌برند. گزینهٔ `--threads 2` تعداد رشته‌های پردازش مراحل دارای این گزینه را مشخص می‌کند.

```powershell
uv run --locked python -m retail_intelligence.analytics "$Snapshot"
uv run --locked python -m retail_intelligence.forecasting "$Snapshot" --threads 2
uv run --locked python -m retail_intelligence.pricing fit "$Snapshot" --threads 2
uv run --locked python -m retail_intelligence.customers "$Snapshot" --threads 2
uv run --locked python -m retail_intelligence.growth "$Snapshot"
```


روی Linux می‌توانی مسیر Snapshot را با `Snapshot="$(uv run --locked python -m retail_intelligence.data prepare)"` بگیری و سپس همان پنج فرمان را با `"$Snapshot"` اجرا کنی.

### استفاده از خروجی آمادهٔ نسخهٔ دیگر

اگر دادهٔ واقعی و خروجی تحلیل‌ها قبلاً آماده شده‌اند، می‌توانی آن‌ها را در همین رایانه یا یک میزبان خصوصی مجاز دوباره استفاده کنی. پوشهٔ کامل `data/processed/<snapshot_id>/` شامل `manifest.json` و پوشه‌های متناظر زیر را با همان ساختار به نسخهٔ جدید منتقل کن.

```text
data/processed/<snapshot_id>/
artifacts/retail/<snapshot_id>/
artifacts/forecasting/<snapshot_id>/
artifacts/pricing/<snapshot_id>/
artifacts/customers/<snapshot_id>/
artifacts/growth/<snapshot_id>/
```

فایل‌های Parquet و `summary.json` هر اجرا باید همراه آن و زیر همان شناسه باشند. API هنگام راه‌اندازی سازگاری آن‌ها را بررسی می‌کند. برای تعیین محل بیرون از پروژه می‌توان از `RETAIL_DATA_ROOT` و `RETAIL_ARTIFACT_ROOT` استفاده کرد. اگر چند Snapshot وجود دارد یا می‌خواهی نسخهٔ مشخصی نمایش داده شود، شناسهٔ آن را در `RETAIL_SNAPSHOT_ID` تنظیم کن. [شیوهٔ انتخاب Snapshot و اجرا](docs/API.md)

برای انتقال، Snapshot را با فرمان `verify` بررسی کن. مسیر را در متغیر `$Snapshot` بگذار. گزینهٔ `--require-checksums` هنگام وجود هش‌های Parquet بررسی سخت‌گیرانه را فعال می‌کند. برای Snapshot قدیمی فاقد هش، می‌توان از CSVهای اصلی در یک پوشهٔ خروجی تازه دوباره ساخت.

## اجرای دستی API و داشبورد

برای ویندوز و Linux، از ریشهٔ پروژه در دو ترمینال جدا اجرا کن. ترمینال اول پس از آماده‌شدن دادهٔ واقعی، API را بالا می‌آورد.

```console
uv run --locked python -m uvicorn retail_intelligence.api.app:app --host 127.0.0.1 --port 8000
```

در ترمینال دوم Streamlit را اجرا کن.

```console
uv run --locked python -m retail_intelligence.dashboard --server.address 127.0.0.1 --server.port 8501
```

آدرس داشبورد `http://127.0.0.1:8501/` و مستندات API روی `http://127.0.0.1:8000/docs` است. مسیر `/health/live` زنده‌بودن API و `/health` آماده‌بودن تحلیل‌ها را نشان می‌دهد. اگر پورت API را عوض کردی، در ترمینال داشبورد مقدار `RETAIL_API_URL` را متناسب تنظیم کن. [راهنمای API](docs/API.md) · [راهنمای داشبورد](docs/DASHBOARD.md)

برای امتحان دستی با دادهٔ مصنوعی در PowerShell، شاخهٔ تازه‌ای برای خروجی نمونه انتخاب کن. سپس API را در همان ترمینال اجرا کن و در ترمینال دوم پیش از اجرای Streamlit مقدار `$env:RETAIL_DATASET_LABEL = 'Synthetic test data'` را بگذار. [روش اجرای نمونهٔ مصنوعی](README.md#try-the-api-with-synthetic-data)

```powershell
uv run --locked python tests/synthetic_artifacts.py data/interim/demo
$env:RETAIL_DATA_ROOT = 'data/interim/demo/processed'
$env:RETAIL_ARTIFACT_ROOT = 'data/interim/demo/artifacts'
uv run --locked python -m uvicorn retail_intelligence.api.app:app --host 127.0.0.1 --port 8000
```

## PostgreSQL، Docker و استقرار

برای دیدن دادهٔ آماده در داشبورد به PostgreSQL نیاز نداری. PostgreSQL برای بارگذاری Snapshot و تطبیق خروجی SQL با Parquet کاربرد دارد. برای این مسیر از یک پایگاه خالی و `DATABASE_URL` خصوصی استفاده کن. دستور و شرایط اجرا در راهنمای راه‌اندازی پایگاه آمده است. [راه‌اندازی PostgreSQL](README.md#database-setup)

برای Docker، ابتدا داده و خروجی‌های تحلیلی را در مسیرهای مربوط آماده کن. فایل `.env.example` را به `.env` محلی کپی کن و `RETAIL_DB_PASSWORD` را تنظیم کن. سپس از ریشهٔ پروژه اجرا کن.

```console
docker compose config --quiet
docker compose build api
docker compose up -d --wait
```

Docker Compose سرویس‌های PostgreSQL، FastAPI و Streamlit را اجرا می‌کند. برای VPS، راهنما تنظیمات تولید، سلامت، پشتیبان‌گیری و بازگشت را دارد. اگر Caddy روی میزبان نصب است، می‌تواند زیردامنه را به پورت داخلی داشبورد در تنظیمات تولید متصل کند. تنظیمات نمونهٔ Nginx نیز در مخزن موجود است. GitHub Actions تست‌ها و اجرای آزمایشی کانتینرها را بررسی می‌کند. برای داشتن لینک زنده، برنامه را روی میزبان برنامه مستقر کن. [راهنمای استقرار](docs/DEPLOYMENT.md) · [Caddy reverse proxy](https://caddyserver.com/docs/caddyfile/directives/reverse_proxy) · [تنظیمات CI](.github/workflows/ci.yml)

## آزمون‌ها

```console
uv run --locked ruff check .
uv run --locked ruff format --check .
uv run --locked pytest
uv build
```

برای اجرای تست یکپارچهٔ PostgreSQL، `TEST_DATABASE_URL` را به یک پایگاه آزمایشی مجزا و خالی بده. ساخت بستهٔ پایتون، فایل Wheel و بستهٔ منبع را در `dist/` می‌گذارد.

## رفع خطاهای رایج

| چیزی که می‌بینی | بررسی لازم |
|---|---|
| دستور `uv` بعد از نصب شناخته نمی‌شود | یک PowerShell تازه باز کن یا مسیر نشست فعلی را با دستور بخش نصب به‌روز کن. راه‌انداز CMD مسیر WinGet را هم بررسی می‌کند. |
| داشبورد هنوز برچسب `Synthetic test data` دارد | بررسی کن Snapshot و Artifacts در همان پوشهٔ پروژه حاضر باشند و راه‌انداز را دوباره باز کن. در اجرای دستی، تنظیمات نمونهٔ مصنوعی را از ترمینال‌های API و Streamlit جدا نگه دار. |
| خطای فایل گم‌شده یا سرستون نامعتبر | هشت CSV باید مستقیم در `data/raw/` و با نام و ستون‌های نسخهٔ اصلی باشند. |
| مسیر `/health` پاسخ ۵۰۳ می‌دهد | نام بخش ناقص را از پاسخ بخوان. پوشهٔ Snapshot و پنج اجرای تحلیلی باید شناسهٔ یکسان داشته باشند. اگر چند نسخه موجود است، یکی را با `RETAIL_SNAPSHOT_ID` مشخص کن. |
| ریشهٔ API روی درگاه ۸۰۰۰ پاسخ `404 Not Found` می‌دهد | برای مستندات API به `/docs` برو. داشبورد روی درگاه Streamlit باز می‌شود و CMD نشانی دقیق را چاپ می‌کند. |
| در نمونهٔ مصنوعی بخش‌هایی مثل RFM یا ماندگاری خالی‌اند | نمونه فقط چند حالت نرم‌افزاری را نمایش می‌دهد. خط لولهٔ دادهٔ واقعی خروجی کامل بخش‌ها را تولید می‌کند. |

