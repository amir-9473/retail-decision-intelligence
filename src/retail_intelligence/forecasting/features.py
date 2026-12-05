"""Direct multi-horizon features computed at or before each forecast origin."""

import numpy as np
import pandas as pd

from retail_intelligence.forecasting.panel import CATEGORY_COLUMNS, ForecastConfig

HISTORY_FEATURES = [
    "sales_at_origin",
    "sales_lag_1w",
    "sales_lag_2w",
    "sales_lag_3w",
    "sales_lag_7w",
    "sales_mean_4w",
    "sales_mean_8w",
    "sales_median_4w",
    "sales_sd_4w",
    "sales_observed_8w",
    "paid_price_at_origin",
    "paid_price_mean_4w",
    "discount_at_origin",
    "discount_mean_4w",
    "promotion_store_count_at_origin",
    "display_share_mean_4w",
    "mailer_share_mean_4w",
]
FEATURES = [
    *CATEGORY_COLUMNS,
    *HISTORY_FEATURES,
    "target_week",
    "horizon",
    "annual_sin",
    "annual_cos",
    "sales_same_week_last_year",
]
MIN_HISTORY_WEEKS = 8


def build_features(panel: pd.DataFrame, config: ForecastConfig) -> pd.DataFrame:
    """Attach observed labels separately from the features available when a horizon is issued."""
    if config.seasonal_period <= config.horizon:
        raise ValueError("Seasonal lags must be known by the forecast origin")
    panel = panel.sort_values(["product_id", "week_no"]).reset_index(drop=True)
    groups = panel.groupby("product_id", sort=False)
    week_steps = groups["week_no"].diff().dropna()
    if not week_steps.eq(1).all():
        raise ValueError("The feature panel must include every week for each product")
    sales = groups["sales_quantity"]
    anchors = panel[["product_id", "week_no", *CATEGORY_COLUMNS]].rename(
        columns={"week_no": "origin_week"}
    )
    anchors["sales_at_origin"] = panel["sales_quantity"]
    for lag in (1, 2, 3, 7):
        anchors[f"sales_lag_{lag}w"] = sales.shift(lag)
    anchors["sales_mean_4w"] = sales.transform(
        lambda value: value.rolling(4, min_periods=1).mean()
    )
    anchors["sales_mean_8w"] = sales.transform(
        lambda value: value.rolling(8, min_periods=1).mean()
    )
    anchors["sales_median_4w"] = sales.transform(
        lambda value: value.rolling(4, min_periods=1).median()
    )
    anchors["sales_sd_4w"] = sales.transform(
        lambda value: value.rolling(4, min_periods=2).std(ddof=0)
    )
    anchors["sales_observed_8w"] = sales.transform(
        lambda value: value.rolling(8, min_periods=1).count()
    )
    anchors["paid_price_at_origin"] = panel["paid_price"]
    anchors["discount_at_origin"] = panel["discount_rate"]
    anchors["promotion_store_count_at_origin"] = panel["promotion_store_count"]
    for source, target in {
        "paid_price": "paid_price_mean_4w",
        "discount_rate": "discount_mean_4w",
        "display_share": "display_share_mean_4w",
        "mailer_share": "mailer_share_mean_4w",
    }.items():
        anchors[target] = groups[source].transform(
            lambda value: value.rolling(4, min_periods=1).mean()
        )
    anchors["last_observation"] = sales.ffill()
    anchors["moving_average"] = anchors["sales_mean_4w"].fillna(
        anchors["last_observation"]
    )

    frames = []
    for horizon in range(1, config.horizon + 1):
        data = anchors.assign(
            horizon=horizon, target_week=anchors["origin_week"] + horizon
        )
        angle = (
            2
            * np.pi
            * ((data["target_week"] - 1) % config.seasonal_period)
            / config.seasonal_period
        )
        data["annual_sin"], data["annual_cos"] = np.sin(angle), np.cos(angle)
        seasonal = sales.shift(config.seasonal_period - horizon)
        data["sales_same_week_last_year"] = seasonal
        data["seasonal_naive"] = seasonal.fillna(data["moving_average"])
        data["seasonal_used_fallback"] = seasonal.isna()
        data["actual"] = sales.shift(-horizon)
        frames.append(data)
    return pd.concat(frames, ignore_index=True)


def training_examples(
    features: pd.DataFrame, cutoff: int, start_week: int
) -> pd.DataFrame:
    """A label can train a fold only once its target week has completed."""
    usable = features["origin_week"].ge(start_week + MIN_HISTORY_WEEKS - 1)
    usable &= features["target_week"].le(cutoff) & features["actual"].notna()
    return features.loc[usable]
