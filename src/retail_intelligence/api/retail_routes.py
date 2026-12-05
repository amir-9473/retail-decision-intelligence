"""Register catalog, retail analytics, forecasting, and pricing operations."""

from typing import Annotated

from fastapi import APIRouter, Query

from retail_intelligence.api import schemas as s
from retail_intelligence.api.artifacts import ArtifactStore, ArtifactUnavailable, Domain
from retail_intelligence.api.routing import (
    Store,
    not_found,
    one_record,
    page,
    records,
    source_metadata,
)
from retail_intelligence.pricing.scenario import simulate_price

router = APIRouter()


@router.get("/products", response_model=s.Page[s.Product], tags=["Retail"])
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
        **source_metadata(store, domain),
        **page(frame.sort_values("product_id"), params),
    }


@router.get("/analytics/overview", response_model=s.Overview, tags=["Retail"])
def overview(
    store: Store, category_limit: Annotated[int, Query(ge=1, le=50)] = 10
) -> dict:
    kpis = store.table("retail", "kpis", filters=[("grain", "==", "all")])
    overall = one_record(kpis, "kpis.parquet")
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
        **source_metadata(store, "retail"),
        "overall": overall,
        "top_categories": records(categories.head(category_limit)),
        "products_in_catalog": metadata["products_in_catalog"],
        "products_with_observed_sales_lines": metadata[
            "products_with_observed_sales_lines"
        ],
    }


@router.get("/analytics/sales", response_model=s.Sales, tags=["Retail"])
def sales(store: Store, params: Annotated[s.SalesQuery, Query()]) -> dict:
    filters = [("grain", "==", params.grain)]
    if params.start_period is not None:
        filters.append(("period", ">=", params.start_period))
    if params.end_period is not None:
        filters.append(("period", "<=", params.end_period))
    frame = store.table("retail", "kpis", filters=filters)
    return {
        **source_metadata(store, "retail"),
        "grain": params.grain,
        "items": records(frame.sort_values("period")),
    }


@router.get("/forecast/{product_id}", response_model=s.Forecast, tags=["Forecast"])
def forecast(store: Store, product_id: s.EntityId) -> dict:
    filters = [("product_id", "==", product_id)]
    future = store.table("forecasting", "forecasts", filters=filters)
    if future.empty:
        raise not_found("This product has no prepared forecast.")
    history = store.table("forecasting", "weekly_panel", filters=filters)
    metrics = store.table("forecasting", "metrics_by_product", filters=filters)
    meta = store.require_run("forecasting").summary
    interval_method = meta.get("interval_method")
    intervals = (
        records(
            store.table(
                "forecasting", "forecast_intervals", filters=filters
            ).sort_values("target_week")
        )
        if interval_method
        else []
    )
    return {
        **source_metadata(store, "forecasting"),
        "product_id": product_id,
        "target": meta["forecast_target"],
        "selected_model": meta["selected_model"],
        "history": records(history.sort_values("week_no")),
        "forecasts": records(future.sort_values(["target_week", "model"])),
        "metrics": records(metrics),
        "interval_method": interval_method,
        "intervals": intervals,
    }


@router.get("/pricing/{product_id}", response_model=s.Pricing, tags=["Pricing"])
def pricing(store: Store, product_id: s.EntityId) -> dict:
    filters = [("product_id", "==", product_id)]
    prices = store.table("pricing", "weekly_prices", filters=filters)
    profile = _price_profile(store, product_id)
    if prices.empty and profile is None:
        raise not_found("This product has no prepared pricing analysis.")
    return {
        **source_metadata(store, "pricing"),
        "product_id": product_id,
        "price_basis": store.require_run("pricing").summary["price_basis"],
        "profile": profile,
        "prices": records(prices.sort_values("week_no")),
        "estimates": records(
            store.table("pricing", "elasticity_estimates", filters=filters)
        ),
        "promotions": records(
            store.table("pricing", "promotion_summary", filters=filters)
        ),
    }


@router.post("/pricing/optimize", response_model=s.PriceResult, tags=["Pricing"])
def optimize_price(store: Store, params: s.PriceRequest) -> dict:
    result = simulate_price(params.scenario(), _price_profile(store, params.product_id))
    return {**source_metadata(store, "pricing"), **result}


def _price_profile(store: ArtifactStore, product_id: int) -> dict | None:
    filtered = store.table(
        "pricing", "elasticity_profiles", filters=[("product_id", "==", product_id)]
    )
    return one_record(filtered, "elasticity_profiles.parquet")
