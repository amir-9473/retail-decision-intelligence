# Retail Decision Intelligence Platform

[فارسی](README.fa.md)

Version 1.0.0

The platform calculates sales KPIs from retail transactions, evaluates four-week sales forecasts, compares pricing scenarios, and analyzes customer behavior and campaigns. Each result references its dataset snapshot, analytical run, and assumptions.

Explore prepared Complete Journey results in the live demo. [Open the dashboard](https://82.22.175.58/retail-intelligence/)

![Executive dashboard on synthetic data](docs/images/synthetic-overview.png)

## Capabilities

| Workflow | Business use |
|---|---|
| Retail performance | Review retailer receipts, basket counts, discounts, active households, and sales trends across comparable periods. |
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

Install Git and uv, then clone the repository. If you downloaded a source ZIP from GitHub, extract it and open the directory that contains `pyproject.toml` and `uv.lock`. Run the setup commands from that directory. [Install uv](https://docs.astral.sh/uv/getting-started/installation/)

```console
git clone https://github.com/amir-9473/retail-decision-intelligence.git
cd retail-decision-intelligence
```

```console
uv python install 3.11
uv sync --locked
uv run --locked python -m retail_intelligence.local --demo
```

The launcher starts FastAPI and Streamlit and prints the local URL. On Windows, double-click `Start-Retail-Dashboard.cmd`. The launcher uses uv to prepare the Python environment if needed. Keep the launcher window open while you use the dashboard. The sidebar labels the synthetic sample as `Synthetic test data`. [User guide in Persian](docs/USER_GUIDE.fa.md)

## Real dataset and reproducibility

Get the original Complete Journey release from Dunnhumby. Extract the eight CSVs into `data/raw/` with their original filenames and headers. See the [schema and input table](docs/METHODOLOGY_AND_RESULTS.fa.md). The source distribution provides a generated demo fixture.

```console
uv run --locked python -m retail_intelligence.pipeline run --work-dir data/interim/reproduction --threads 2
uv run --locked python -m retail_intelligence.pipeline verify --data-root data/interim/reproduction/processed --artifact-root data/interim/reproduction/artifacts --require-checksums
```

Choose a fresh workspace for each run. Its `run.json` records the snapshot and run IDs. Set `RETAIL_DATA_ROOT` and `RETAIL_ARTIFACT_ROOT` to the two verified directories, then start the launcher without `--demo`. Reuse an existing compatible run when the snapshot and model configuration match. [Dataset source](https://www.dunnhumby.com/source-files/) · [Dunnhumby terms](https://www.dunnhumby.com/terms-and-conditions/)

## Evaluation and limitations

On the Complete Journey data, the equal-weight ensemble achieved **39.43% validation WAPE** and **35.62% historical WAPE**, versus **36.11% historical WAPE** for the moving average, which had lower historical RMSE. The real run covered **2,595,732 transaction lines** and **276,484 baskets**. The pricing screen supported **0 of 12** profiles, the analysis produced **114** basket rules, and **83.84%** of eligible households made a repeat purchase within 28 days. [Measured results and reproduction](docs/METHODOLOGY_AND_RESULTS.fa.md)

Forecasts target observed weekly sales. Inventory and availability are outside the source coverage. Pricing and campaign estimates describe observed associations. The simulator uses an entered cost, and household value covers 90-day receipts within the panel.

## API, Docker and deployment

The local API defaults to port 8000. It provides interactive API documentation at `/docs`, process health at `/health/live`, and data readiness at `/health`. Streamlit defaults to port 8501. The deployment guide covers local Docker setup, deployment on Ubuntu, and dashboard access through Caddy or Nginx. GitHub Actions runs CI on pushes and pull requests. [Deployment guide in Persian](docs/DEPLOYMENT.fa.md)

## Tests and documentation

```console
uv run --locked ruff check .
uv run --locked ruff format --check .
uv run --locked pytest
```

Set `TEST_DATABASE_URL` to an empty PostgreSQL test database to include the database integration check. [User guide](docs/USER_GUIDE.fa.md) · [Methodology](docs/METHODOLOGY_AND_RESULTS.fa.md) · [Architecture](docs/ARCHITECTURE.fa.md) · [Deployment](docs/DEPLOYMENT.fa.md)

## License

The application code is available under the [MIT License](LICENSE). Dunnhumby's The Complete Journey is governed by the publisher's dataset terms. Obtain it from the publisher and verify the permissions that apply to the intended use before sharing data or outputs. [Dataset source](https://www.dunnhumby.com/source-files/) · [Publisher terms](https://www.dunnhumby.com/terms-and-conditions/)
