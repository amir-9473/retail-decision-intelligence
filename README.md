# Retail Decision Intelligence Platform

A portfolio project for turning historical retail transactions into reproducible business metrics, product sales forecasts, price scenarios, and customer insights. The intended users are retail analysts and decision-makers who need to trace a result to its inputs and assumptions.

## Project status


## Development setup

Install Git and [uv](https://docs.astral.sh/uv/getting-started/installation/). From the repository root, run:

```console
uv python install 3.11
uv sync --locked
uv run --locked python --version
uv run --locked ruff check .
uv run --locked ruff format --check .
uv run --locked pytest
uv build
```

The same commands work in PowerShell and on Linux. `uv sync --locked` installs the package and development tools in `.venv` using `uv.lock`. `uv build` writes a wheel and source distribution to `dist/`.

To install with pip in an existing Python 3.11 virtual environment, run `python -m pip install -r requirements.txt`. For development, run `python -m pip install -r requirements-dev.txt -e .`. The pinned development requirements come from the same lockfile:

```console
uv export --locked --only-dev --no-hashes --format requirements.txt --output-file requirements-dev.txt
```

## Dataset

The planned data source is [Dunnhumby The Complete Journey](https://www.dunnhumby.com/source-files/). Choose **Download ‘The Complete Journey’**. Extract the dataset files into the local `data/raw/` directory, keeping the original filenames. Git ignores this directory. The schema and financial definitions will be verified against the files and the publisher's guide before analytical results are produced.

## Architecture

The planned architecture is a Python modular monolith. Batch scripts will validate and transform data into Parquet and PostgreSQL, then compute metrics and train models offline. FastAPI will serve prepared outputs to an English Streamlit dashboard. Python analytics and model logic will live in `src/retail_intelligence/` so batch jobs, notebooks, and the API can share it.

## Analytical scope

- Retail KPIs and sales trends with documented business definitions.
- Product sales forecasts evaluated against temporal baselines.
- Price elasticity estimates and constrained scenarios using user-supplied cost assumptions.
- Household segmentation, repeat-purchase risk, future revenue, retention, basket rules, and descriptive campaign analysis.
