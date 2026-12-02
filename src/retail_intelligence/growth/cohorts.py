"""Measure repeat buying in fixed relative periods with known observation coverage."""

import pandas as pd

PERIOD_DAYS = 28


def cohort_tables(
    purchases: pd.DataFrame, first_day: int, last_day: int
) -> tuple[pd.DataFrame, pd.DataFrame, pd.DataFrame]:
    """Return cohort retention, active-household KPIs, and fixed-horizon repeat rates."""
    baskets = purchases[
        ["basket_id", "household_key", "day", "sales_revenue_cents"]
    ].copy()
    baskets["period"] = (baskets["day"] - first_day) // PERIOD_DAYS + 1
    households = baskets.groupby("household_key")["day"].min().rename("first_purchase")
    cohorts = ((households - first_day) // PERIOD_DAYS + 1).rename("cohort_period")
    households = households.to_frame().join(cohorts)
    baskets = baskets.join(households, on="household_key", validate="many_to_one")

    last_period = (last_day - first_day) // PERIOD_DAYS + 1
    periods = pd.DataFrame({"period": range(1, last_period + 1)})
    periods["start_day"] = first_day + (periods["period"] - 1) * PERIOD_DAYS
    periods["end_day"] = periods["start_day"] + PERIOD_DAYS - 1
    periods["observed_days"] = (
        periods["end_day"].clip(upper=last_day) - periods["start_day"] + 1
    )
    periods["complete"] = periods["observed_days"].eq(PERIOD_DAYS)
    household_periods = baskets.groupby(
        ["cohort_period", "period", "household_key"]
    ).agg(baskets=("basket_id", "size"), revenue_cents=("sales_revenue_cents", "sum"))
    household_periods["repeat"] = household_periods["baskets"].ge(2)
    aggregations = {
        "active_households": ("baskets", "size"),
        "repeat_households": ("repeat", "sum"),
        "baskets": ("baskets", "sum"),
        "revenue_cents": ("revenue_cents", "sum"),
    }
    sizes = (
        cohorts.value_counts().sort_index().rename("cohort_households").reset_index()
    )
    retention = sizes.merge(periods, how="cross")
    retention = retention.loc[retention["period"].ge(retention["cohort_period"])]
    retention = retention.join(
        household_periods.groupby(level=["cohort_period", "period"]).agg(
            **aggregations
        ),
        on=["cohort_period", "period"],
        validate="one_to_one",
    )
    monthly = periods.join(
        household_periods.groupby(level="period").agg(**aggregations),
        on="period",
        validate="one_to_one",
    )
    for frame in (retention, monthly):
        frame[list(aggregations)] = frame[list(aggregations)].fillna(0).astype("int64")
        active = frame["active_households"].where(
            frame["active_households"].gt(0) & frame["complete"]
        )
        frame["purchase_frequency"] = frame["baskets"] / active
        frame["repeat_purchase_rate"] = frame["repeat_households"] / active
    retention["age_period"] = retention["period"] - retention["cohort_period"]
    retention["retention_rate"] = (
        retention["active_households"] / retention["cohort_households"]
    ).where(retention["complete"])

    full_followup = households["first_purchase"].le(last_day - PERIOD_DAYS)
    followup = households.loc[full_followup].copy()
    # A subsequent receipt on the first purchase day also counts.
    recent = baskets.loc[baskets["day"].le(baskets["first_purchase"] + PERIOD_DAYS)]
    repeat_counts = recent.groupby("household_key")["basket_id"].size()
    followup["repeat"] = repeat_counts.reindex(followup.index).ge(2)
    fixed = sizes.join(
        followup.groupby("cohort_period").agg(
            eligible_households=("repeat", "size"), repeat_households=("repeat", "sum")
        ),
        on="cohort_period",
        validate="one_to_one",
    )
    counts = ["eligible_households", "repeat_households"]
    fixed[counts] = fixed[counts].fillna(0).astype("int64")
    fixed["repeat_within_28d_rate"] = fixed["repeat_households"] / fixed[
        "eligible_households"
    ].where(fixed["eligible_households"].gt(0))

    for frame in (retention, monthly):
        if int(frame["baskets"].sum()) != len(purchases) or int(
            frame["revenue_cents"].sum()
        ) != int(purchases["sales_revenue_cents"].sum()):
            raise ValueError(
                "Cohort and period totals must reconcile to eligible receipts"
            )
    return retention.reset_index(drop=True), monthly, fixed
