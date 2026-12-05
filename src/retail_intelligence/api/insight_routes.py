"""Register household and growth analysis operations."""

from typing import Annotated

import pandas as pd
from fastapi import APIRouter, Query

from retail_intelligence.api import schemas as s
from retail_intelligence.api.artifacts import ArtifactStore
from retail_intelligence.api.routing import (
    Store,
    not_found,
    page,
    records,
    source_metadata,
)

router = APIRouter()


@router.get("/customers/segments", response_model=s.Segments, tags=["Customers"])
def segments(store: Store) -> dict:
    return {
        **source_metadata(store, "customers"),
        "cutoff_day": store.require_run("customers").summary["latest_cutoff"],
        "rfm": records(store.table("customers", "rfm_profiles")),
        "kmeans": records(store.table("customers", "kmeans_profiles")),
    }


@router.get("/customers/churn", response_model=s.Churn, tags=["Customers"])
def churn(store: Store, params: Annotated[s.CustomerQuery, Query()]) -> dict:
    scores = _customer_scores(store, params, s.ChurnScore, "inactivity_risk")
    meta = store.require_run("customers").summary
    return {
        **source_metadata(store, "customers"),
        **_household_page(store, scores, params),
        "cutoff_day": meta["latest_cutoff"],
        "horizon_days": meta["configuration"]["inactivity_days"],
        "selected_model": meta["churn"]["selected_model"],
        "flagged_households": int(scores["predicted_inactive"].sum()),
        "mean_inactivity_risk": float(scores["inactivity_risk"].mean())
        if len(scores)
        else None,
        "metrics": records(store.table("customers", "churn_metrics")),
    }


@router.get("/customers/value", response_model=s.CustomerValue, tags=["Customers"])
def customer_value(store: Store, params: Annotated[s.CustomerQuery, Query()]) -> dict:
    scores = _customer_scores(store, params, s.ValueScore, "predicted_revenue_usd")
    meta = store.require_run("customers").summary
    values = scores["predicted_revenue_usd"]
    return {
        **source_metadata(store, "customers"),
        **_household_page(store, scores, params),
        "cutoff_day": meta["latest_cutoff"],
        "horizon_days": meta["configuration"]["revenue_days"],
        "selected_model": meta["revenue"]["selected_model"],
        "total_predicted_revenue_usd": float(values.sum()),
        "mean_predicted_revenue_usd": float(values.mean()) if len(values) else None,
        "metrics": records(store.table("customers", "revenue_metrics")),
    }


@router.get("/growth/cohorts", response_model=s.Cohorts, tags=["Growth"])
def cohorts(store: Store) -> dict:
    return {
        **source_metadata(store, "growth"),
        "retention": records(store.table("growth", "cohort_retention")),
        "activity": records(store.table("growth", "period_activity")),
        "repeat_within_28d": records(store.table("growth", "cohort_repeat_28d")),
    }


@router.get(
    "/growth/basket-rules", response_model=s.Page[s.BasketRule], tags=["Growth"]
)
def basket_rules(store: Store, params: Annotated[s.BasketRuleQuery, Query()]) -> dict:
    filters = [("lift", ">=", params.min_lift)]
    if params.product_id is not None:
        filters.append(("antecedent_product_id", "==", params.product_id))
    rules = store.table("growth", "basket_rules", filters=filters)
    if params.product_id is not None:
        rules = rules.sort_values("recommendation_rank")
    return {**source_metadata(store, "growth"), **page(rules, params)}


@router.get("/growth/campaigns", response_model=s.Campaigns, tags=["Growth"])
def campaigns(store: Store, campaign: s.EntityId | None = None) -> dict:
    filters = [("campaign", "==", campaign)] if campaign is not None else None
    summary = store.table("growth", "campaign_summary", filters=filters)
    if campaign is not None and summary.empty:
        raise not_found("This campaign has no prepared analysis.")
    return {
        **source_metadata(store, "growth"),
        "campaigns": records(summary),
        "windows": records(store.table("growth", "campaign_windows", filters=filters))
        if filters
        else [],
        "paired_changes": records(
            store.table("growth", "campaign_paired_changes", filters=filters)
        )
        if filters
        else [],
    }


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


def _household_page(
    store: ArtifactStore, scores: pd.DataFrame, params: s.CustomerQuery
) -> dict:
    if store.expose_household_rows:
        return {**page(scores, params), "household_rows_exposed": True}
    return {
        "total": len(scores),
        "limit": params.limit,
        "offset": params.offset,
        "items": [],
        "household_rows_exposed": False,
    }
