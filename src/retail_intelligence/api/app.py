"""Compose the analytical API and define service-wide error responses."""

import logging
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from fastapi import APIRouter, FastAPI, Request, Response
from fastapi.exceptions import RequestValidationError, ResponseValidationError
from fastapi.responses import JSONResponse

from retail_intelligence import __version__
from retail_intelligence.api import insight_routes, retail_routes
from retail_intelligence.api import schemas as s
from retail_intelligence.api.artifacts import (
    REQUIRED_TABLES,
    ArtifactStore,
    ArtifactUnavailable,
)
from retail_intelligence.api.routing import Store

logger = logging.getLogger(__name__)
service_router = APIRouter()


def _unavailable(message: str) -> JSONResponse:
    return JSONResponse(
        status_code=503,
        content={"detail": {"code": "artifact_unavailable", "message": message}},
    )


async def _artifact_error(
    _request: Request, error: ArtifactUnavailable
) -> JSONResponse:
    return _unavailable(str(error))


async def _request_error(
    _request: Request, error: RequestValidationError
) -> JSONResponse:
    return JSONResponse(
        status_code=422,
        content={
            "detail": [
                {
                    "loc": list(issue["loc"]),
                    "msg": issue["msg"],
                    "type": issue["type"],
                }
                for issue in error.errors()
            ]
        },
    )


async def _response_error(
    request: Request, error: ResponseValidationError
) -> JSONResponse:
    logger.error(
        "Incompatible artifact response on %s (%d issues)",
        request.url.path,
        len(error.errors()),
    )
    return _unavailable(
        "The prepared data does not match the API response schema. Rebuild the offline output."
    )


@service_router.get(
    "/health/live",
    response_model=s.Liveness,
    tags=["Service"],
    summary="Check whether the API process is responding",
)
def liveness() -> dict:
    return {"status": "alive"}


@service_router.get(
    "/health",
    response_model=s.Health,
    responses={503: {"model": s.Health}},
    tags=["Service"],
    summary="Check whether the offline analytical outputs are ready",
)
def health(store: Store, response: Response) -> dict:
    states = {
        "snapshot": {
            "ready": store.snapshot is not None,
            "message": store.snapshot_error or None,
        }
    }
    for domain, names in REQUIRED_TABLES.items():
        run = store.runs.get(domain)
        ready = run is not None and all(
            (run.directory / f"{name}.parquet").is_file() for name in names
        )
        if ready and domain == "forecasting" and run.summary.get("interval_method"):
            ready = (run.directory / "forecast_intervals.parquet").is_file()
        states[domain] = {
            "ready": ready,
            "run_id": run.run_id if run else None,
            "message": None
            if ready
            else store.run_errors.get(domain)
            or store.snapshot_error
            or "A required Parquet file is missing.",
        }
    ready = all(state["ready"] for state in states.values())
    response.status_code = 200 if ready else 503
    return {
        "status": "ready" if ready else "degraded",
        "snapshot_id": store.snapshot.name if store.snapshot else None,
        "artifacts": states,
    }


def create_app(artifacts: ArtifactStore | None = None) -> FastAPI:
    """Create an API instance with its own configured artifact store."""

    @asynccontextmanager
    async def lifespan(app: FastAPI) -> AsyncIterator[None]:
        app.state.artifacts = (
            artifacts if artifacts is not None else ArtifactStore.from_environment()
        )
        yield

    app = FastAPI(
        title="Retail Decision Intelligence API",
        version=__version__,
        description="Read prepared Complete Journey outputs and evaluate hypothetical price scenarios.",
        lifespan=lifespan,
        responses={
            404: {
                "model": s.ErrorResponse,
                "description": "No matching analytical record",
            },
            503: {
                "model": s.ErrorResponse,
                "description": "Offline data or artifacts unavailable",
            },
        },
    )
    app.add_exception_handler(ArtifactUnavailable, _artifact_error)
    app.add_exception_handler(RequestValidationError, _request_error)
    app.add_exception_handler(ResponseValidationError, _response_error)
    app.include_router(service_router)
    app.include_router(retail_routes.router)
    app.include_router(insight_routes.router)
    return app


app = create_app()
