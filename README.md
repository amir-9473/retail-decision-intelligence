# Retail Decision Intelligence Platform

[فارسی](README.fa.md)

Version 1.0.0

The platform reconciles retail transactions into sales KPIs, evaluates four-week forecasts, explores pricing scenarios, and summarizes customer and campaign behavior. Its users can trace a number back to one dataset snapshot, one analytical run, and its assumptions.

Explore prepared Complete Journey results in the live demo. [Open the dashboard](https://82.22.175.58/retail-intelligence/)

![Executive dashboard on synthetic data](docs/images/synthetic-overview.png)

## Capabilities

| Workflow | Business use |
|---|---|
| Retail performance | Review receipts, orders, discounts, active households, and trends at comparable time grains. |
| Demand forecasting | Compare simple baselines and LightGBM-based forecasts with rolling-origin evaluation and empirical prediction intervals. |
| Pricing | Inspect observed price–quantity relationships and compare revenue or gross-profit scenarios over feasible prices. |
| Customers and growth | Profile RFM and K-means segments, rank 60-day non-purchase risk, estimate 90-day retailer receipts, and inspect cohorts, basket rules, and campaign windows. |

## Architecture and structure

Python 3.11 prepares versioned Parquet with PyArrow. Offline jobs use pandas, scikit-learn, LightGBM and statsmodels. PostgreSQL and SQL provide an optional reconciliation path. FastAPI serves validated outputs to Streamlit and Plotly. Docker Compose packages the services and GitHub Actions checks the software.

| Location | Role |
|---|---|
| `src/retail_intelligence/` | Data preparation, analytical jobs, API and dashboard |
| `sql/` and `tests/` | Database schema, analytical queries and verification |
| `deploy/` and `.github/workflows/` | Production settings and automated CI |
| `docs/` | User, methodology, architecture and deployment guides in Persian |

## Quick start

Install [uv](https://docs.astral.sh/uv/getting-started/installation/) and Git. Clone the repository using **Code → HTTPS** on GitHub, then enter the cloned directory. The repository root contains `pyproject.toml`, `uv.lock`, `src/` and `tests/`. Run shell examples from that directory. A GitHub source ZIP can also be extracted and opened at the same project root.

```console
git clone https://github.com/amir-9473/retail-decision-intelligence.git
cd retail-decision-intelligence
```

```console
uv python install 3.11
uv sync --locked
uv run --locked python -m retail_intelligence.local --demo
```

The launcher starts FastAPI and Streamlit and prints the local browser URL. On Windows, `Start-Retail-Dashboard.cmd` launches the same services. Keep the launcher running during the session. The sidebar labels synthetic data, whose values illustrate behavior. Prepared real outputs can be used without retraining. [User guide](docs/USER_GUIDE.fa.md)

## Real dataset and reproducibility

Get the original Complete Journey release from Dunnhumby. Extract the eight CSVs into `data/raw/` with their original filenames and headers. See the [schema and input table](docs/METHODOLOGY_AND_RESULTS.fa.md). The source distribution provides a generated demo fixture.

```console
uv run --locked python -m retail_intelligence.pipeline run --work-dir data/interim/reproduction --threads 2
uv run --locked python -m retail_intelligence.pipeline verify --data-root data/interim/reproduction/processed --artifact-root data/interim/reproduction/artifacts --require-checksums
```

Choose a fresh workspace for each run. Its `run.json` records the snapshot and run IDs. Set `RETAIL_DATA_ROOT` and `RETAIL_ARTIFACT_ROOT` to the two verified directories before launching. Reuse an existing compatible run whenever the snapshot and model configuration match. [Release source and dataset terms](https://www.dunnhumby.com/source-files/) · [Dunnhumby terms](https://www.dunnhumby.com/terms-and-conditions/)

## Evaluation and limitations

On the Complete Journey data, the equal-weight ensemble achieved **39.43% validation WAPE** and **35.62% historical WAPE**, versus **36.11% historical WAPE** for the moving average, which had lower historical RMSE. The real run covered **2,595,732 transaction lines** and **276,484 baskets**. The pricing screen supported **0 of 12** profiles, the analysis produced **114** basket rules, and **83.84%** of eligible households made a repeat purchase within 28 days. [Measured results and reproduction](docs/METHODOLOGY_AND_RESULTS.fa.md)

Forecasts target observed weekly sales. Inventory and availability are outside the source coverage. Pricing and campaign estimates describe observed associations. The simulator uses an entered cost, and household value covers 90-day receipts within the panel.

## API, Docker and deployment

The local API normally listens on port 8000, with Swagger at `/docs`, process health at `/health/live` and analytical readiness at `/health`. Streamlit normally listens on port 8501. For Docker, prepare the data mounts and the private environment file, then use `docker compose up -d --build --wait`. The public demo uses a Compose override for the `/retail-intelligence/` path behind an existing Caddy HTTPS site, with an internal request-limiting proxy. GitHub Actions runs CI on pushes and pull requests. Production deployment is a separate operation. [Deployment guide](docs/DEPLOYMENT.fa.md)

## Tests and documentation

```console
uv run --locked ruff check .
uv run --locked ruff format --check .
uv run --locked pytest
```

Set `TEST_DATABASE_URL` to an empty PostgreSQL test database to include the database integration check. [User guide](docs/USER_GUIDE.fa.md) · [Methodology](docs/METHODOLOGY_AND_RESULTS.fa.md) · [Architecture](docs/ARCHITECTURE.fa.md) · [Deployment](docs/DEPLOYMENT.fa.md)

## License

The application code is available under the [MIT License](LICENSE). Dunnhumby's The Complete Journey is governed by the publisher's dataset terms. Obtain it from the publisher and verify the permissions that apply to the intended use before sharing data or outputs. [Dataset source](https://www.dunnhumby.com/source-files/) · [Publisher terms](https://www.dunnhumby.com/terms-and-conditions/)
