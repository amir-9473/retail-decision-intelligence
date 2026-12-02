"""Serve validated analytical data to the dashboard."""

import logging
from contextlib import asynccontextmanager
from typing import Annotated

import pandas as pd
from fastapi import Depends, FastAPI, HTTPException, Query, Request, Response
from fastapi.exceptions import RequestValidationError, ResponseValidationError
from fastapi.responses import JSONResponse

from retail_intelligence.api import schemas as s
from retail_intelligence.api.artifacts import (
    REQUIRED_TABLES,
    ArtifactStore,
    ArtifactUnavailable,
    Domain,
)
from retail_intelligence.pricing.scenario import simulate_price

logger = logging.getLogger(__name__)


def _store(request: Request) -> ArtifactStore:
    return request.app.state.artifacts


Store = Annotated[ArtifactStore, Depends(_store)]


def _records(frame: pd.DataFrame) -> list[dict]:
    return frame.astype(object).where(frame.notna(), None).to_dict("records")


def _one(frame: pd.DataFrame, artifact: str) -> dict | None:
    if len(frame) > 1:
        raise ArtifactUnavailable(f"{artifact} has multiple records for a unique key.")
    return _records(frame)[0] if not frame.empty else None


def _source(store: ArtifactStore, domain: Domain | None) -> dict:
    return {
        "snapshot_id": store.require_snapshot().name,
        "run_id": store.require_run(domain).run_id if domain is not None else None,
    }


def _page(frame: pd.DataFrame, params: s.PageQuery) -> dict:
    return {
        "total": len(frame),
        "limit": params.limit,
        "offset": params.offset,
        "items": _records(frame.iloc[params.offset : params.offset + params.limit]),
    }


def _not_found(message: str) -> HTTPException:
    return HTTPException(404, {"code": "not_found", "message": message})


def _unavailable(message: str) -> JSONResponse:
    return JSONResponse(
        status_code=503,
        content={"detail": {"code": "artifact_unavailable", "message": message}},
    )


def create_app(artifacts: ArtifactStore | None = None) -> FastAPI:
    @asynccontextmanager
    async def lifespan(app: FastAPI):
        app.state.artifacts = (
            artifacts if artifacts is not None else ArtifactStore.from_environment()
        )
        yield

    app = FastAPI(
        title="Retail Decision Intelligence API",
        version="0.1.0",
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

    @app.exception_handler(ArtifactUnavailable)
    async def artifact_error(
        request: Request, error: ArtifactUnavailable
    ) -> JSONResponse:
        return _unavailable(str(error))

    @app.exception_handler(RequestValidationError)
    async def request_error(
        request: Request, error: RequestValidationError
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

    @app.exception_handler(ResponseValidationError)
    async def response_error(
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

    @app.get(
        "/health",
        response_model=s.Health,
        responses={503: {"model": s.Health}},
        tags=["Service"],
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

    @app.get("/products", response_model=s.Page[s.Product], tags=["Retail"])
    def products(store: Store, params: Annotated[s.ProductQuery, Query()]) -> dict:
        domain: Domain | None = {"forecast": "forecasting", "pricing": "pricing"}.get(
            params.scope
        )
        frame = store.table(None, "product", columns=list(s.Product.model_fields))
        if domain == "forecasting":
            available = store.table(domain, "cohort", columns=["product_id"])
            frame = frame.loc[frame["product_id"].isin(available["product_id"])]
        if domain == "pricing":
            available = store.table(
                domain,
                "screening",
                columns=["product_id"],
                filters=[("selected", "==", True)],
            )
            frame = frame.loc[frame["product_id"].isin(available["product_id"])]
        if params.department is not None:
            frame = frame.loc[
                frame["department"].str.casefold().eq(params.department.casefold())
            ]
        if params.q is not None:
            term = params.q.casefold()
            matched = frame["product_id"].astype(str).str.contains(term, regex=False)
            for name in ("commodity_desc", "sub_commodity_desc", "brand", "department"):
                matched |= (
                    frame[name].str.casefold().str.contains(term, regex=False, na=False)
                )
            frame = frame.loc[matched]
        return {
            **_source(store, domain),
            **_page(frame.sort_values("product_id"), params),
        }

    @app.get("/analytics/overview", response_model=s.Overview, tags=["Retail"])
    def overview(
        store: Store, category_limit: Annotated[int, Query(ge=1, le=50)] = 10
    ) -> dict:
        kpis = store.table("retail", "kpis", filters=[("grain", "==", "all")])
        overall = _one(kpis, "kpis.parquet")
        if overall is None:
            raise ArtifactUnavailable("kpis.parquet is missing its overall record.")
        categories = store.table(
            "retail", "categories", columns=list(s.Category.model_fields)
        )
        categories = categories.sort_values(
            ["sales_revenue_cents", "department", "commodity_desc"],
            ascending=[False, True, True],
        )
        metadata = store.require_run("retail").summary
        return {
            **_source(store, "retail"),
            "overall": overall,
            "top_categories": _records(categories.head(category_limit)),
            "products_in_catalog": metadata["products_in_catalog"],
            "products_with_observed_sales_lines": metadata[
                "products_with_observed_sales_lines"
            ],
        }

    @app.get("/analytics/sales", response_model=s.Sales, tags=["Retail"])
    def sales(store: Store, params: Annotated[s.SalesQuery, Query()]) -> dict:
        filters = [("grain", "==", params.grain)]
        if params.start_period is not None:
            filters.append(("period", ">=", params.start_period))
        if params.end_period is not None:
            filters.append(("period", "<=", params.end_period))
        frame = store.table("retail", "kpis", filters=filters)
        return {
            **_source(store, "retail"),
            "grain": params.grain,
            "items": _records(frame.sort_values("period")),
        }

    @app.get("/forecast/{product_id}", response_model=s.Forecast, tags=["Forecast"])
    def forecast(store: Store, product_id: s.EntityId) -> dict:
        filters = [("product_id", "==", product_id)]
        future = store.table("forecasting", "forecasts", filters=filters)
        if future.empty:
            raise _not_found("This product has no prepared forecast.")
        history = store.table("forecasting", "weekly_panel", filters=filters)
        metrics = store.table("forecasting", "metrics_by_product", filters=filters)
        meta = store.require_run("forecasting").summary
        return {
            **_source(store, "forecasting"),
            "product_id": product_id,
            "target": meta["forecast_target"],
            "selected_model": meta["selected_model"],
            "history": _records(history.sort_values("week_no")),
            "forecasts": _records(future.sort_values(["target_week", "model"])),
            "metrics": _records(metrics),
        }

    @app.get("/pricing/{product_id}", response_model=s.Pricing, tags=["Pricing"])
    def pricing(store: Store, product_id: s.EntityId) -> dict:
        filters = [("product_id", "==", product_id)]
        prices = store.table("pricing", "weekly_prices", filters=filters)
        profile = _price_profile(store, product_id)
        if prices.empty and profile is None:
            raise _not_found("This product has no prepared pricing analysis.")
        return {
            **_source(store, "pricing"),
            "product_id": product_id,
            "price_basis": store.require_run("pricing").summary["price_basis"],
            "profile": profile,
            "prices": _records(prices.sort_values("week_no")),
            "estimates": _records(
                store.table("pricing", "elasticity_estimates", filters=filters)
            ),
            "promotions": _records(
                store.table("pricing", "promotion_summary", filters=filters)
            ),
        }

    @app.post("/pricing/optimize", response_model=s.PriceResult, tags=["Pricing"])
    def optimize_price(store: Store, params: s.PriceRequest) -> dict:
        result = simulate_price(
            params.scenario(), _price_profile(store, params.product_id)
        )
        return {**_source(store, "pricing"), **result}

    @app.get("/customers/segments", response_model=s.Segments, tags=["Customers"])
    def segments(store: Store) -> dict:
        return {
            **_source(store, "customers"),
            "cutoff_day": store.require_run("customers").summary["latest_cutoff"],
            "rfm": _records(store.table("customers", "rfm_profiles")),
            "kmeans": _records(store.table("customers", "kmeans_profiles")),
        }

    @app.get("/customers/churn", response_model=s.Churn, tags=["Customers"])
    def churn(store: Store, params: Annotated[s.CustomerQuery, Query()]) -> dict:
        scores = _customer_scores(store, params, s.ChurnScore, "inactivity_risk")
        meta = store.require_run("customers").summary
        return {
            **_source(store, "customers"),
            **_page(scores, params),
            "cutoff_day": meta["latest_cutoff"],
            "horizon_days": meta["configuration"]["inactivity_days"],
            "selected_model": meta["churn"]["selected_model"],
            "flagged_households": int(scores["predicted_inactive"].sum()),
            "mean_inactivity_risk": float(scores["inactivity_risk"].mean())
            if len(scores)
            else None,
            "metrics": _records(store.table("customers", "churn_metrics")),
        }

    @app.get("/customers/value", response_model=s.CustomerValue, tags=["Customers"])
    def customer_value(
        store: Store, params: Annotated[s.CustomerQuery, Query()]
    ) -> dict:
        scores = _customer_scores(store, params, s.ValueScore, "predicted_revenue_usd")
        meta = store.require_run("customers").summary
        values = scores["predicted_revenue_usd"]
        return {
            **_source(store, "customers"),
            **_page(scores, params),
            "cutoff_day": meta["latest_cutoff"],
            "horizon_days": meta["configuration"]["revenue_days"],
            "selected_model": meta["revenue"]["selected_model"],
            "total_predicted_revenue_usd": float(values.sum()),
            "mean_predicted_revenue_usd": float(values.mean()) if len(values) else None,
            "metrics": _records(store.table("customers", "revenue_metrics")),
        }

    @app.get("/growth/cohorts", response_model=s.Cohorts, tags=["Growth"])
    def cohorts(store: Store) -> dict:
        return {
            **_source(store, "growth"),
            "retention": _records(store.table("growth", "cohort_retention")),
            "activity": _records(store.table("growth", "period_activity")),
            "repeat_within_28d": _records(store.table("growth", "cohort_repeat_28d")),
        }

    @app.get(
        "/growth/basket-rules", response_model=s.Page[s.BasketRule], tags=["Growth"]
    )
    def basket_rules(
        store: Store, params: Annotated[s.BasketRuleQuery, Query()]
    ) -> dict:
        filters = [("lift", ">=", params.min_lift)]
        if params.product_id is not None:
            filters.append(("antecedent_product_id", "==", params.product_id))
        rules = store.table("growth", "basket_rules", filters=filters)
        if params.product_id is not None:
            rules = rules.sort_values("recommendation_rank")
        return {**_source(store, "growth"), **_page(rules, params)}

    @app.get("/growth/campaigns", response_model=s.Campaigns, tags=["Growth"])
    def campaigns(store: Store, campaign: s.EntityId | None = None) -> dict:
        filters = [("campaign", "==", campaign)] if campaign is not None else None
        summary = store.table("growth", "campaign_summary", filters=filters)
        if campaign is not None and summary.empty:
            raise _not_found("This campaign has no prepared analysis.")
        return {
            **_source(store, "growth"),
            "campaigns": _records(summary),
            "windows": _records(
                store.table("growth", "campaign_windows", filters=filters)
            )
            if filters
            else [],
            "paired_changes": _records(
                store.table("growth", "campaign_paired_changes", filters=filters)
            )
            if filters
            else [],
        }

    return app


def _price_profile(store: ArtifactStore, product_id: int) -> dict | None:
    filtered = store.table(
        "pricing", "elasticity_profiles", filters=[("product_id", "==", product_id)]
    )
    return _one(filtered, "elasticity_profiles.parquet")


def _customer_scores(
    store: ArtifactStore,
    params: s.CustomerQuery,
    schema: type[s.CustomerScore],
    order: str,
) -> pd.DataFrame:
    filters = (
        [("rfm_segment", "==", params.segment)] if params.segment is not None else None
    )
    frame = store.table(
        "customers",
        "customer_scores",
        columns=list(schema.model_fields),
        filters=filters,
    )
    return frame.sort_values([order, "household_key"], ascending=[False, True])


app = create_app()
