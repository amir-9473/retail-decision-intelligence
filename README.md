# Retail Decision Intelligence Platform

A portfolio project for turning historical retail transactions into reproducible business metrics, product sales forecasts, price scenarios, and customer insights. The intended users are retail analysts and decision-makers who need to trace a result to its inputs and assumptions.

[راهنمای فارسی](README.fa.md)

![Executive dashboard running on a synthetic test fixture](docs/images/synthetic-overview.png)

## Business problem

Retail teams need to reconcile sales figures, estimate near-term sales, assess price changes, and decide which customer and campaign patterns warrant attention. This project connects those decisions to a single validated dataset. Historical metrics, predictions, and hypothetical scenario results carry the definitions and time coverage needed for interpretation.

## Features

| Workflow | Deliverable |
|---|---|
| Retail performance | Reconciled KPIs and trends by relative day, week, and 28-day period |
| Demand forecasting | Four-week forecasts for frequent merchandise products with temporal baseline comparisons |
| Pricing | Observational elasticity, discount analysis, and constrained revenue and gross-profit scenarios |
| Customer intelligence | RFM and K-means profiles, 60-day non-purchase risk, and 90-day retailer receipts forecasts |
| Growth analytics | 28-day cohort retention, Apriori basket rules, and descriptive coupon campaign comparisons |
| Delivery | 14 documented API routes, six English dashboard views, and a Compose deployment package |

## Technology stack

Python 3.11, pandas, NumPy, PyArrow, PostgreSQL, LightGBM, statsmodels, scikit-learn, FastAPI, Pydantic, Streamlit, and Plotly. Ruff, Pytest, and GitHub Actions cover code checks and reproducibility. Docker Compose packages the services and the Nginx sample supports a dedicated TLS-enabled subdomain.

## Installation

Extract the source ZIP or clone the repository. Open the directory containing `pyproject.toml`, `uv.lock` and `Start-Retail-Dashboard.cmd`. Run the following commands from that directory. The project targets Python 3.11.

### Install uv and the Python environment

On Windows, install uv once using PowerShell. On Linux, follow the installer instructions for your platform. [Official uv installation guide](https://docs.astral.sh/uv/getting-started/installation/)

```powershell
winget install --id=astral-sh.uv -e
```

Open a new PowerShell window after installation. If an existing window still reports that `uv` is unrecognized after a successful WinGet install, refresh its path with `$env:Path += ";$env:LOCALAPPDATA\Microsoft\WinGet\Links"`.

```console
uv --version
uv python install 3.11
uv sync --locked
uv run --locked python --version
```

### Launch on Windows

Double-click `Start-Retail-Dashboard.cmd`. The launcher installs the locked environment with uv if needed, starts FastAPI and Streamlit on localhost, and opens the dashboard in your default browser. Keep the launcher window open while you use the dashboard. The window prints the dashboard URL and uses an available port if the usual port is occupied.

A fresh source ZIP starts in **Synthetic test data** mode. This demo includes example forecasts and price scenarios. Views without synthetic observations show an empty state. To see the original data, follow the next two sections and restart the launcher after creating the snapshot and all five analytical outputs. For manual startup on Windows or Linux, see [API usage](#api-usage) and [Dashboard](#dashboard).

### Try the API with synthetic data

The fixture exercises API readiness, catalog records, and a hypothetical price profile. To start the synthetic API manually in PowerShell, use a fresh output directory for each fixture generation.

```powershell
uv run --locked python tests/synthetic_artifacts.py data/interim/demo
$env:RETAIL_DATA_ROOT = 'data/interim/demo/processed'
$env:RETAIL_ARTIFACT_ROOT = 'data/interim/demo/artifacts'
uv run --locked python -m uvicorn retail_intelligence.api.app:app --host 127.0.0.1 --port 8000
```

The fixture contains example responses for selected operations. In a second terminal, set `RETAIL_DATASET_LABEL` to `Synthetic test data` before starting the [dashboard](#dashboard). Close these servers before starting the real-data launcher, or use separate ports for the two installations.

To install with pip in an existing Python 3.11 virtual environment, run `python -m pip install -r requirements.txt`. To include the test and lint tools, add `-r requirements-dev.txt`. Both requirements files are exported from the same lockfile:

```console
uv export --locked --only-dev --no-hashes --format requirements.txt --output-file requirements-dev.txt
uv export --locked --no-dev --no-hashes --no-editable --format requirements.txt --output-file requirements.txt
```

## Dataset

The source ZIP and Git repository contain the application and a synthetic fixture generator. The original Complete Journey files, processed snapshots and trained outputs stay in your local or private data directories.

1. Open Dunnhumby's **Source Files** page and find **The Complete Journey**. Choose **Download 'The Complete Journey'** and complete any steps shown by the provider. Use the original release with the eight CSV files below. [Official dataset download](https://www.dunnhumby.com/source-files/) · [Dunnhumby terms](https://www.dunnhumby.com/terms-and-conditions/)
2. Extract the downloaded ZIP. Create `data/raw/` next to the other project directories, and copy the eight extracted CSV files directly into it. If the download has an extra directory level, copy its CSV contents into `raw`.
3. Keep the filenames and original CSV contents, including the header row. The provider's PDF user guide is optional for running the project. [Data dictionary and CSV schema](docs/DATA_DICTIONARY.md)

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

For an existing local download, copy those same extracted files into the new checkout's `data/raw/`. The preparation step accepts the original CSV schema. Input from a differently structured database or dataset needs a mapping to the project's data contract.

## Data pipeline

The Windows launcher reads prepared outputs. Copy the CSVs, then run the offline preparation and five analytical jobs before using the launcher to render real results.

```powershell
$Snapshot = uv run --locked python -m retail_intelligence.data prepare
if ($LASTEXITCODE -ne 0) { throw 'Data preparation failed.' }
uv run --locked python -m retail_intelligence.data verify "$Snapshot"
```

In the same terminal, run the five commands below in order. Wait for each to finish successfully before proceeding. Each job writes its results under `artifacts/` for the same snapshot.

```powershell
uv run --locked python -m retail_intelligence.analytics "$Snapshot"
uv run --locked python -m retail_intelligence.forecasting "$Snapshot" --threads 2
uv run --locked python -m retail_intelligence.pricing fit "$Snapshot" --threads 2
uv run --locked python -m retail_intelligence.customers "$Snapshot" --threads 2
uv run --locked python -m retail_intelligence.growth "$Snapshot"
```

On Linux, capture the same path with `Snapshot="$(uv run --locked python -m retail_intelligence.data prepare)"`, then use the same commands with `"$Snapshot"`. A successful preparation prints `data/processed/<snapshot_id>`. Its manifest records input SHA-256 values, source and output counts, missing fields, and exact transaction totals. Identical inputs reuse the same snapshot.


### Transfer an existing prepared run

If you already generated the real results in another private copy of the project, you can reuse them. Copy `data/processed/<snapshot_id>/`, including `manifest.json`, and the matching `artifacts/<domain>/<snapshot_id>/` directories into the new copy. Keep the directory structure and the `summary.json` and Parquet tables. The required domains are `retail`, `forecasting`, `pricing`, `customers`, and `growth`. Raw CSVs are required when building a new snapshot from source. PostgreSQL is optional for displaying prepared results. [API artifact selection](docs/API.md)

Validate a transferred snapshot with `uv run --locked python -m retail_intelligence.data verify "$Snapshot"` after setting `$Snapshot` to its path. New snapshots include a SHA-256 checksum for each Parquet file and also accept the stricter `--require-checksums` option. For a legacy snapshot without per-file checksums, rebuild from the original CSVs in a fresh output directory to obtain checksum coverage.

## Database setup

Create an empty PostgreSQL database for this project and set `DATABASE_URL` in the shell or in `.env` using `.env.example` as a reference. The database role needs permission to create the `retail` schema in that database. Use the same `$Snapshot` variable from Data pipeline, or set it to the prepared snapshot path in a new terminal.

```console
uv run --locked --env-file .env python -m retail_intelligence.data load "$Snapshot"
```

If `DATABASE_URL` is already set in the shell, omit `--env-file .env`. The loader creates the schema, copies the Parquet tables, and reconciles row counts and monetary totals in a single transaction. Loading the same snapshot again returns `already_loaded`. Use a separate database for a different source snapshot. Run the PostgreSQL integration test by setting `TEST_DATABASE_URL` to a separate, empty test database before running Pytest.

## Retail analytics

Use the snapshot directory printed by `prepare` when you run these commands from the repository root.

```console
uv run --locked python -m retail_intelligence.analytics "$Snapshot"
uv run --locked --env-file .env python -m retail_intelligence.analytics "$Snapshot" --compare-postgres
```

The first command reads only Parquet. The second runs the PostgreSQL queries in a read-only transaction, verifies the registered snapshot ID, reconciles the KPIs and sales groups, and adds promotion coverage. When `DATABASE_URL` is already set in the shell, omit `--env-file .env`.

The output directory under `artifacts/retail/<snapshot_id>/` contains `summary.json`, aggregated Parquet tables, and a PNG figure. Run results are separated by input mode. Relative days, source weeks, and fixed 28-day periods preserve time ordering where calendar dates are unavailable. [KPI definitions](docs/RETAIL_KPIS.md)

## Demand forecasting

Run the four-week benchmark and offline refit using the snapshot directory printed by `prepare`.

```console
uv run --locked python -m retail_intelligence.forecasting "$Snapshot" --threads 2
```

The command selects merchandise products using the first training window and compares last observation, seasonal naive, moving average, LightGBM, and an equal-weight ensemble on three rolling validation windows. Weeks 98–101 are a previously used historical comparison. A sample of products also receives a SARIMA comparison. The target is observed weekly sales quantity. Product weeks without a positive sales line remain missing.


## Pricing analysis and scenarios

Fit observational price associations on the validated snapshot and use the profiles file from the printed run directory. The pricing unit is the retailer's effective receipts per recorded unit. This PowerShell example uses a hypothetical cost and shows how the scenario engine handles an unsupported product. If the pricing job already ran, set `$PricingRun` to its printed output path.

```powershell
$PricingRun = uv run --locked python -m retail_intelligence.pricing fit "$Snapshot" --threads 2
if ($LASTEXITCODE -ne 0) { throw 'Pricing analysis failed.' }
uv run --locked python -m retail_intelligence.pricing simulate "$PricingRun/elasticity_profiles.parquet" --product-id 1133018 --current-price 1.27 --min-price 1.00 --max-price 1.99 --unit-cost 0.80 --max-change-pct 15 --min-margin-pct 20
```

The analysis writes the screened sample, descriptive price tables, estimates, intervals, and eligibility profiles under `artifacts/pricing/`. Choose `--objective revenue` or `--objective gross_profit` for eligible profiles. When a candidate is unsupported, the simulator returns its eligibility reasons. [Pricing methodology](docs/PRICING.md)

## Customer intelligence

Use the validated Parquet snapshot to run household segmentation and offline training.

```console
uv run --locked python -m retail_intelligence.customers "$Snapshot" --threads 2
```

The command evaluates 60-day non-purchase risk and 90-day retailer revenue against temporal baselines. It prints a run directory under `artifacts/customers/<snapshot_id>/`. `customer_scores.parquet` contains RFM segments, K-means assignments, and selected model scores as of the latest observed day. The `churn_*` and `revenue_*` evaluation tables record historical results with fully observed follow-up. `summary.json` records split dates, model settings, and metrics. The command also saves fitted models in a Joblib bundle and LightGBM model files. Keep these artifacts in a restricted location and only load trusted Joblib files. [Household methodology](docs/CUSTOMER_INTELLIGENCE.md)

## Growth analytics

Run the growth analysis on the validated Parquet snapshot.

```console
uv run --locked python -m retail_intelligence.growth "$Snapshot"
```

The command prints a run directory under `artifacts/growth/<snapshot_id>/`. It contains cohort retention and active-household metrics in relative 28-day periods, a retention heatmap, ranked product-pair rules, and descriptive campaign results. `summary.json` records receipt eligibility, campaign coverage, the bootstrap seed, and basket thresholds. Use `--max-products`, `--min-support`, `--min-confidence`, and `--min-lift` to change the basket screen. [Growth methodology](docs/GROWTH_ANALYTICS.md)

## Model training

Run the forecasting CLI, pricing `fit`, and customer CLI against the same snapshot used for retail analytics and growth. Forecast and customer training use temporal windows and CPU threads configured with `--threads`. Every run writes `summary.json` with its dataset version, configuration, and metrics. Keep generated datasets, models, and artifacts in local ignored paths.

## API usage

From the repository root, start the local FastAPI service after generating the analytics, forecasting, pricing, customer, and growth outputs.

```console
uv run --locked python -m uvicorn retail_intelligence.api.app:app --host 127.0.0.1 --port 8000
```

The Swagger UI at `/docs` presents schemas and examples. `/health/live` reports process liveness. `/health` reports analytical readiness and selected run IDs by domain. The service uses one prepared snapshot at startup and selects compatible offline runs. Environment variables can pin the snapshot and model runs. Household predictions are aggregated by default. [Configuration, response fields, and error codes](docs/API.md)

## Dashboard

With FastAPI listening on port 8000, launch the dashboard in a second terminal and open [the local dashboard](http://127.0.0.1:8501).

```console
uv run --locked python -m retail_intelligence.dashboard --server.address 127.0.0.1 --server.port 8501
```

Set `RETAIL_API_URL` when the dashboard needs a different API base URL. The six English views cover executive KPIs, demand forecasting, pricing, price scenarios, household intelligence, and growth. [Dashboard guide](docs/DASHBOARD.md)

### Troubleshooting

| What you see | What to check |
|---|---|
| `uv` is unrecognized after WinGet installs it | Open a fresh PowerShell or refresh the current session's PATH as described in Installation. The Windows launcher also checks the WinGet executable path. |
| `Synthetic test data` in the sidebar | The launcher is using the demo. Check that the real snapshot and its artifacts are present in this copy of the project, then restart. For a manual run, check `RETAIL_DATA_ROOT`, `RETAIL_ARTIFACT_ROOT` and `RETAIL_DATASET_LABEL` for demo settings left in the terminal. |
| Missing CSV or unexpected CSV header | Check the eight filenames at the root of `data/raw/`, and use the original extracted CSVs. |
| API returns `503` from `/health` | Read the domain statuses in the response. Verify that the selected snapshot and the five completed runs have the same snapshot ID. If more than one snapshot exists, set `RETAIL_SNAPSHOT_ID` before launching. |
| `404 Not Found` at `http://127.0.0.1:8000/` | The default API documentation is at `http://127.0.0.1:8000/docs`. The dashboard normally opens at `http://127.0.0.1:8501/`. The Windows launcher prints the actual dashboard URL when it selects a different port. |
| Empty segment or cohort sections in the synthetic demo | These are empty states from the small fixture. Prepare the real dataset to populate the full set of analyses. |

## Docker setup

Prepare the snapshot and offline outputs, then set `RETAIL_DB_PASSWORD` in a local `.env` file based on `.env.example`.

```console
docker compose config --quiet
docker compose build api
docker compose up -d --wait
```

Compose runs PostgreSQL, FastAPI, and Streamlit. The database uses a named volume. The HTTP services bind to loopback by default and the data mounts are read-only.

## Deployment

Copy the validated snapshot and completed run directories to the target host. The deployment guide covers port selection, configuration, loading PostgreSQL, run selection, and a TLS-enabled Nginx sample for a dedicated subdomain. [Deployment guide](docs/DEPLOYMENT.md)

An existing Caddy installation on the host can reverse-proxy the dashboard at the loopback port configured in the production environment file. Keep the API and database on the private network or loopback. GitHub Actions checks the source, dependencies, tests, and Compose stack. Hosting the dashboard and deploying it to a VPS are separate deployment steps. [Caddy reverse proxy](https://caddyserver.com/docs/caddyfile/directives/reverse_proxy) · [CI workflow](.github/workflows/ci.yml)

## Testing

```console
uv run --locked ruff check .
uv run --locked ruff format --check .
uv run --locked pytest
uv build
```

`uv sync --locked` installs the project and its development tools from `uv.lock`. `uv build` writes a wheel and source distribution to `dist/`. The tests use synthetic inputs. Set `TEST_DATABASE_URL` to a separate, empty PostgreSQL test database to include the database integration test. [CI workflow](.github/workflows/ci.yml)

## Architecture

The project is a Python modular monolith. The batch pipeline prepares Parquet and PostgreSQL. Analytics and model training run offline through modules in `src/retail_intelligence/`. FastAPI serves the prepared outputs and calls the pricing engine for on-demand scenarios. The English Streamlit dashboard uses those HTTP contracts. [Architecture and data flow](docs/ARCHITECTURE.md)

| Location | Purpose |
|---|---|
| `src/retail_intelligence/` | Data validation, domain jobs, API and dashboard |
| `sql/` | PostgreSQL schema, joins, and KPI reconciliation queries |
| `tests/` | Synthetic fixtures and integration tests |
| `deploy/` | Production configuration, proxy example and operational checks |
| `docs/` | Domain methods, data definitions and deployment procedures |

## Limitations

- The dataset observes a household panel from one retailer and uses relative time. Sales represent observed purchases and are affected by product availability and panel coverage.
- Price and campaign estimates are observational. Scenario economics depend on an entered hypothetical unit cost and require a supported price profile.
- Household value covers 90-day receipts. The inactivity model underestimated the average observed risk on the final temporal evaluation.
- Container smoke tests use a synthetic fixture on Linux. Host capacity and production network configuration require validation for the target VPS.

## Future improvements

- Evaluate forecast intervals and baseline performance across additional untouched periods.
- Extend revenue modeling with longer follow-up and calibration monitoring. Add stock and cost data when available.
- Add data-level access controls and deployment monitoring for multi-user operation.

## License and dataset attribution

The example analytics use Dunnhumby's The Complete Journey. Obtain the data directly from Dunnhumby and follow its applicable terms. The distribution contains source code and synthetic test inputs. A code license must be confirmed by the project rights holder before public distribution. [Dunnhumby Source Files](https://www.dunnhumby.com/source-files/) · [Dunnhumby terms](https://www.dunnhumby.com/terms-and-conditions/)
