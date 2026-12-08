FROM python:3.11-slim-bookworm AS build

ENV UV_PROJECT_ENVIRONMENT=/opt/retail-venv \
    UV_LINK_MODE=copy
WORKDIR /app
RUN python -m pip install --no-cache-dir uv==0.13.11
COPY pyproject.toml uv.lock README.md MANIFEST.in LICENSE ./
RUN uv sync --locked --no-dev --no-install-project --no-python-downloads
COPY src ./src
COPY sql ./sql
RUN uv sync --locked --no-dev --no-editable --no-python-downloads

FROM python:3.11-slim-bookworm AS runtime

ENV PATH="/opt/retail-venv/bin:${PATH}" \
    PYTHONUNBUFFERED=1 \
    PYTHONDONTWRITEBYTECODE=1 \
    OPENBLAS_NUM_THREADS=2 \
    OMP_NUM_THREADS=2
RUN apt-get update \
    && apt-get install -y --no-install-recommends libgomp1 \
    && rm -rf /var/lib/apt/lists/* \
    && useradd --create-home --uid 10001 --shell /usr/sbin/nologin retail
WORKDIR /app
COPY --from=build /opt/retail-venv /opt/retail-venv
COPY --from=build /app/sql ./sql
COPY .streamlit/config.toml ./.streamlit/config.toml
USER retail
CMD ["python", "-m", "uvicorn", "retail_intelligence.api.app:app", "--host", "0.0.0.0", "--port", "8000"]
