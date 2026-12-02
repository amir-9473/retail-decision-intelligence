"""Describe purchases and recorded redemptions for assigned households."""

import numpy as np
import pandas as pd

ASSIGNMENT = ["campaign", "household_key"]
COUPON = ["campaign", "coupon_upc"]
WINDOW_DAYS = 28
BOOTSTRAP_DRAWS = 2000
SEED = 42


def campaign_inputs(
    descriptions: pd.DataFrame,
    assignments: pd.DataFrame,
    catalog: pd.DataFrame,
    redemptions: pd.DataFrame,
) -> tuple[pd.DataFrame, pd.DataFrame, pd.Series]:
    """Validate keys without multiplying a redemption by its eligible products."""
    assignments = assignments.merge(
        descriptions,
        on="campaign",
        how="left",
        validate="many_to_one",
        suffixes=("", "_source"),
    )
    if (
        not assignments["description"].eq(assignments["description_source"]).all()
        or descriptions["start_day"].gt(descriptions["end_day"]).any()
        or assignments.duplicated(ASSIGNMENT).any()
    ):
        raise ValueError("Invalid campaign descriptions or household assignments")
    if (
        catalog.duplicated([*COUPON, "product_id"]).any()
        or not catalog["campaign"].isin(descriptions["campaign"]).all()
    ):
        raise ValueError("Invalid campaign coupon catalog")
    if redemptions.duplicated([*ASSIGNMENT, "day", "coupon_upc"]).any():
        raise ValueError("Duplicate coupon redemption")
    coupons = catalog[COUPON].drop_duplicates()
    redemptions = redemptions.merge(
        coupons,
        on=COUPON,
        how="left",
        validate="many_to_one",
        indicator=True,
    )
    redemptions = redemptions.merge(
        assignments[[*ASSIGNMENT, "start_day", "end_day"]],
        on=ASSIGNMENT,
        how="left",
        validate="many_to_one",
    )
    if (
        not redemptions["_merge"].eq("both").all()
        or redemptions["start_day"].isna().any()
    ):
        raise ValueError("A redemption has no catalog entry or household assignment")
    return (
        assignments.drop(columns="description_source"),
        redemptions,
        coupons.groupby("campaign").size(),
    )


def _window_purchases(
    purchases: pd.DataFrame,
    households: pd.Index,
    start: int,
    end: int,
) -> pd.DataFrame:
    selected = purchases.loc[
        purchases["day"].between(start, end)
        & purchases["household_key"].isin(households)
    ]
    return (
        selected.groupby("household_key")
        .agg(
            baskets=("basket_id", "size"),
            revenue_cents=("sales_revenue_cents", "sum"),
            retailer_discount_cents=("retailer_discount_cents", "sum"),
            coupon_discount_cents=("coupon_discount_cents", "sum"),
            discounted_baskets=("discounted_basket", "sum"),
        )
        .reindex(households, fill_value=0)
    )


def _paired_change(
    before: pd.DataFrame, after: pd.DataFrame, campaign: int
) -> list[dict]:
    delta = np.column_stack(
        (
            (after["revenue_cents"] - before["revenue_cents"]).to_numpy() / 100,
            after["baskets"].ge(2).astype(int) - before["baskets"].ge(2).astype(int),
        )
    )
    rng = np.random.default_rng(np.random.SeedSequence([SEED, campaign]))
    samples = rng.integers(len(delta), size=(BOOTSTRAP_DRAWS, len(delta)))
    lower, upper = np.quantile(delta[samples].mean(axis=1), [0.025, 0.975], axis=0)
    return [
        {
            "campaign": campaign,
            "metric": metric,
            "households": len(delta),
            "mean_change": delta[:, i].mean(),
            "lower_95": lower[i],
            "upper_95": upper[i],
        }
        for i, metric in enumerate(
            ("revenue_usd_per_household", "repeat_household_rate")
        )
    ]


def campaign_tables(
    purchases: pd.DataFrame,
    descriptions: pd.DataFrame,
    assignments: pd.DataFrame,
    catalog: pd.DataFrame,
    redemptions: pd.DataFrame,
    first_day: int,
    last_day: int,
) -> tuple[dict[str, pd.DataFrame], dict[str, int]]:
    assignments, redemptions, catalog_counts = campaign_inputs(
        descriptions, assignments, catalog, redemptions
    )
    in_campaign = redemptions["day"].between(
        redemptions["start_day"], redemptions["end_day"]
    )
    in_source = redemptions["day"].between(first_day, last_day)
    covered_redemptions = redemptions.loc[in_campaign & in_source]
    audit = {
        "campaigns": len(descriptions),
        "assignments": len(assignments),
        "assigned_households": int(assignments["household_key"].nunique()),
        "redemption_records": len(redemptions),
        "redemptions_outside_campaign": int((~in_campaign).sum()),
        "redemptions_outside_purchase_coverage": int((~in_source).sum()),
        "observed_in_window_redemptions": len(covered_redemptions),
    }
    summary, windows, paired = [], [], []
    receipts = purchases.assign(
        discounted_basket=(
            purchases["retailer_discount_cents"] + purchases["coupon_discount_cents"]
        ).gt(0)
    )
    for campaign, description, start, end in (
        descriptions[["campaign", "description", "start_day", "end_day"]]
        .sort_values("campaign")
        .itertuples(index=False, name=None)
    ):
        households = pd.Index(
            assignments.loc[
                assignments["campaign"].eq(campaign), "household_key"
            ].sort_values()
        )
        bounds = {
            "before": (start - WINDOW_DAYS, start - 1),
            "during": (start, end),
            "after": (end + 1, end + WINDOW_DAYS),
        }
        coverage = {
            phase: max(0, min(stop, last_day) - max(begin, first_day) + 1)
            for phase, (begin, stop) in bounds.items()
        }
        complete = {
            phase: coverage[phase] == stop - begin + 1
            for phase, (begin, stop) in bounds.items()
        }
        purchase_windows = {
            phase: _window_purchases(
                receipts, households, max(first_day, begin), min(last_day, stop)
            )
            for phase, (begin, stop) in bounds.items()
        }
        campaign_redemptions = covered_redemptions.loc[
            covered_redemptions["campaign"].eq(campaign)
        ]
        redeemed = households.isin(campaign_redemptions["household_key"])
        overlap = households.isin(
            assignments.loc[
                assignments["campaign"].ne(campaign)
                & assignments["start_day"].le(bounds["after"][1])
                & assignments["end_day"].ge(bounds["before"][0]),
                "household_key",
            ]
        )
        before = purchase_windows["before"]
        groups = {"all": households}
        if complete["before"]:
            previous = before["baskets"]
            groups.update(
                {
                    "no_prior_purchase": households[previous.eq(0)],
                    "one_prior_purchase": households[previous.eq(1)],
                    "repeat_prior_purchase": households[previous.ge(2)],
                }
            )
        summary.append(
            {
                "campaign": campaign,
                "campaign_type": description,
                "start_day": start,
                "end_day": end,
                "assigned_households": len(households),
                "other_campaign_households": int(overlap.sum()),
                "catalog_codes": int(catalog_counts.get(campaign, 0)),
                "observed_redemptions": len(campaign_redemptions),
                "observed_redeemers": int(redeemed.sum()),
                "observed_redeemer_share": redeemed.mean()
                if len(households) and coverage["during"]
                else None,
                "during_complete": complete["during"],
                "paired_comparison_complete": all(complete.values()),
            }
        )
        if len(households) and all(complete.values()):
            paired.extend(_paired_change(before, purchase_windows["after"], campaign))
        for phase, (begin, stop) in bounds.items():
            for group, members in groups.items():
                frame = purchase_windows[phase].loc[members]
                baskets = int(frame["baskets"].sum())
                revenue = int(frame["revenue_cents"].sum())
                active = frame["baskets"].gt(0)
                prior = before.loc[members, "baskets"].gt(0)
                comparable = complete[phase] and len(members) > 0
                windows.append(
                    {
                        "campaign": campaign,
                        "phase": phase,
                        "prior_activity": group,
                        "start_day": begin,
                        "end_day": stop,
                        "observed_days": coverage[phase],
                        "complete": complete[phase],
                        "assigned_households": len(members),
                        "active_households": int(active.sum()),
                        "repeat_households": int(frame["baskets"].ge(2).sum()),
                        "baskets": baskets,
                        "revenue_cents": revenue,
                        "retailer_discount_cents": int(
                            frame["retailer_discount_cents"].sum()
                        ),
                        "coupon_discount_cents": int(
                            frame["coupon_discount_cents"].sum()
                        ),
                        "discounted_baskets": int(frame["discounted_baskets"].sum()),
                        "discounted_basket_share": frame["discounted_baskets"].sum()
                        / baskets
                        if baskets
                        else None,
                        "revenue_usd_per_household_day": revenue
                        / (100 * len(members) * coverage[phase])
                        if comparable
                        else None,
                        "repeat_household_rate": frame["baskets"].ge(2).mean()
                        if comparable
                        else None,
                        "return_rate_among_prior_buyers": (prior & active).sum()
                        / prior.sum()
                        if phase != "before"
                        and comparable
                        and complete["before"]
                        and prior.any()
                        else None,
                        "observed_redeemer_households": int(
                            members.isin(campaign_redemptions["household_key"]).sum()
                        )
                        if phase == "during"
                        else None,
                    }
                )
    return {
        "campaign_summary": pd.DataFrame(summary),
        "campaign_windows": pd.DataFrame(windows),
        "campaign_paired_changes": pd.DataFrame(
            paired,
            columns=[
                "campaign",
                "metric",
                "households",
                "mean_change",
                "lower_95",
                "upper_95",
            ],
        ),
    }, audit
