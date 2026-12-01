"""Rolling-origin comparisons against baselines on observed targets."""

import numpy as np
import pandas as pd
from lightgbm import Booster

from retail_intelligence.forecasting.features import FEATURES
from retail_intelligence.forecasting.models import fit_global_model, sample_sarima
from retail_intelligence.forecasting.panel import ForecastConfig

MAIN_MODELS = ["seasonal_naive", "moving_average", "lightgbm"]
PREDICTION_KEYS = ["product_id", "origin_week", "target_week", "horizon"]


def _scale_before_origin(panel: pd.DataFrame, origin: int) -> pd.Series:
    history = panel.loc[panel["week_no"].le(origin)].sort_values(
        ["product_id", "week_no"]
    )
    adjacent_changes = history.groupby("product_id")["sales_quantity"].diff().abs()
    return adjacent_changes.groupby(history["product_id"]).mean()


def predict_main_models(
    cases: pd.DataFrame, booster: Booster, config: ForecastConfig
) -> pd.DataFrame:
    columns = [
        *PREDICTION_KEYS,
        "actual",
        "seasonal_used_fallback",
        "moving_average",
        "seasonal_naive",
    ]
    wide = cases[columns].copy()
    wide["lightgbm"] = np.maximum(
        0, booster.predict(cases[FEATURES], num_threads=config.threads)
    )
    return wide.melt(
        id_vars=columns[:-2],
        value_vars=MAIN_MODELS,
        var_name="model",
        value_name="prediction",
    )


def backtest(
    panel: pd.DataFrame,
    features: pd.DataFrame,
    cohort: pd.DataFrame,
    origins: list[int],
    config: ForecastConfig,
) -> tuple[pd.DataFrame, Booster, list[dict], list[dict]]:
    forecasts = []
    folds = []
    sarima_fits = []
    sample_products = cohort["product_id"].head(config.sarima_products)
    for origin in origins:
        split = "holdout" if origin == origins[-1] else "validation"
        booster, training_rows = fit_global_model(features, origin, config)
        cases = features.loc[features["origin_week"].eq(origin)]
        main = predict_main_models(cases, booster, config)
        forecasts.append(
            main.assign(
                split=split,
                mase_scale=main["product_id"].map(_scale_before_origin(panel, origin)),
            )
        )
        folds.append(
            {
                "split": split,
                "train_end_week": origin,
                "evaluation_weeks": list(
                    range(origin + 1, origin + config.horizon + 1)
                ),
                "training_rows": training_rows,
            }
        )

        for product_id in sample_products:
            history = panel.loc[
                panel["product_id"].eq(product_id) & panel["week_no"].le(origin)
            ].sort_values("week_no")["sales_quantity"]
            prediction, diagnostic = sample_sarima(history, config)
            sarima_fits.append(
                {"product_id": int(product_id), "origin_week": origin, **diagnostic}
            )
            sample = cases.loc[
                cases["product_id"].eq(product_id), [*PREDICTION_KEYS, "actual"]
            ].sort_values("horizon")
            forecasts.append(
                sample.assign(
                    model="sarima",
                    prediction=prediction,
                    split=split,
                    mase_scale=history.diff().abs().mean(),
                    seasonal_used_fallback=False,
                )
            )
    return pd.concat(forecasts, ignore_index=True), booster, folds, sarima_fits


def error_metrics(
    actual: pd.Series, predicted: pd.Series, mase_scale: pd.Series
) -> dict:
    """Return metrics and coverage, with null for undefined denominators."""
    observed = actual.notna()
    scored = observed & predicted.notna()
    error = (actual - predicted).loc[scored]
    absolute = error.abs()
    scale = mase_scale.loc[scored]
    usable_scale = scale.gt(0)
    denominator = actual.loc[scored].abs().sum()
    return {
        "expected_rows": len(actual),
        "observed_targets": int(observed.sum()),
        "scored_rows": int(scored.sum()),
        "mase_rows": int(usable_scale.sum()),
        "mae": float(absolute.mean()) if len(error) else None,
        "rmse": float(np.sqrt(error.pow(2).mean())) if len(error) else None,
        "wape": float(absolute.sum() / denominator) if denominator > 0 else None,
        "mase": float((absolute.loc[usable_scale] / scale.loc[usable_scale]).mean())
        if usable_scale.any()
        else None,
    }


def score_groups(predictions: pd.DataFrame, grouping: list[str]) -> pd.DataFrame:
    rows = []
    for keys, values in predictions.groupby(grouping, sort=True, observed=True):
        rows.append(
            {
                **dict(zip(grouping, keys, strict=True)),
                **error_metrics(
                    values["actual"], values["prediction"], values["mase_scale"]
                ),
            }
        )
    return pd.DataFrame(rows)


def common_sarima_rows(predictions: pd.DataFrame) -> pd.DataFrame:
    models = [*MAIN_MODELS, "sarima"]
    available = predictions.loc[
        predictions["model"].isin(models)
        & predictions["prediction"].notna()
        & predictions["actual"].notna()
    ]
    support = available.groupby(PREDICTION_KEYS)["model"].nunique()
    common = support.loc[support.eq(len(models))].reset_index()[PREDICTION_KEYS]
    return available.merge(common, on=PREDICTION_KEYS, validate="many_to_one")


def choose_on_validation(metrics: pd.DataFrame) -> str:
    """Select a main-cohort model by validation WAPE, never the holdout scores."""
    candidates = metrics.loc[
        metrics["split"].eq("validation")
        & metrics["model"].isin(MAIN_MODELS)
        & metrics["wape"].notna()
    ].set_index("model")
    if (
        set(candidates.index) != set(MAIN_MODELS)
        or candidates["scored_rows"].nunique() != 1
        or not candidates["scored_rows"].eq(candidates["observed_targets"]).all()
    ):
        raise ValueError("The main models must have comparable validation coverage")
    return min(MAIN_MODELS, key=lambda model: candidates.loc[model, "wape"])
