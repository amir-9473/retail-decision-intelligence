"""Rolling-origin comparisons against baselines on observed targets."""

import numpy as np
import pandas as pd
from lightgbm import Booster

from retail_intelligence.forecasting.features import FEATURES
from retail_intelligence.forecasting.models import fit_global_model, sample_sarima
from retail_intelligence.forecasting.panel import ForecastConfig

MAIN_MODELS = ["seasonal_naive", "moving_average", "lightgbm"]
BENCHMARK_MODELS = [*MAIN_MODELS, "last_observation", "average_ensemble"]
ABLATION_PREDICTORS = [
    feature
    for feature in FEATURES
    if not feature.startswith(
        ("paid_price", "discount", "promotion", "display", "mailer")
    )
]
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
    ]
    wide = cases[columns].copy()
    for model in ("moving_average", "seasonal_naive", "last_observation"):
        wide[model] = cases[model]
    wide["lightgbm"] = np.maximum(
        0, booster.predict(cases[FEATURES], num_threads=config.threads)
    )
    wide["average_ensemble"] = 0.5 * (wide["moving_average"] + wide["lightgbm"])
    return wide.melt(
        id_vars=columns,
        value_vars=BENCHMARK_MODELS,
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
        if split == "validation":
            ablated, _ = fit_global_model(
                features, origin, config, predictors=ABLATION_PREDICTORS
            )
            estimates = np.maximum(
                0,
                ablated.predict(cases[ABLATION_PREDICTORS], num_threads=config.threads),
            )
            forecasts.append(
                cases[[*PREDICTION_KEYS, "actual"]].assign(
                    prediction=estimates,
                    split=split,
                    model="lightgbm_without_commercial",
                    mase_scale=cases["product_id"].map(
                        _scale_before_origin(panel, origin)
                    ),
                    seasonal_used_fallback=False,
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
        "bias": float(-error.mean()) if len(error) else None,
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


def choose_on_validation(metrics: pd.DataFrame, models: list[str] = MAIN_MODELS) -> str:
    """Select a main-cohort model by validation WAPE, never the holdout scores."""
    candidates = metrics.loc[
        metrics["split"].eq("validation")
        & metrics["model"].isin(models)
        & metrics["wape"].notna()
    ].set_index("model")
    if (
        set(candidates.index) != set(models)
        or candidates["scored_rows"].nunique() != 1
        or not candidates["scored_rows"].eq(candidates["observed_targets"]).all()
    ):
        raise ValueError("The main models must have comparable validation coverage")
    return min(models, key=lambda model: candidates.loc[model, "wape"])


def residual_quantiles(predictions: pd.DataFrame, selected: str) -> pd.DataFrame:
    """Estimate horizon-specific offsets using observed validation errors only."""
    data = predictions.loc[
        predictions["split"].eq("validation") & predictions["model"].eq(selected)
    ].dropna(subset=["actual", "prediction"])
    residuals = data.assign(residual=data["actual"] - data["prediction"])
    groups = residuals.groupby("horizon")["residual"]
    counts = groups.size()
    offsets = groups.quantile([0.1, 0.5, 0.9]).unstack()
    offsets.columns = ["p10_offset", "p50_offset", "p90_offset"]
    return offsets.loc[counts.ge(20)].assign(calibration_rows=counts).reset_index()


def apply_quantiles(points: pd.DataFrame, offsets: pd.DataFrame) -> pd.DataFrame:
    frame = points.merge(offsets, on="horizon", how="left", validate="many_to_one")
    for name in ("p10", "p50", "p90"):
        frame[name] = (frame["prediction"] + frame[f"{name}_offset"]).clip(lower=0)
    return frame.drop(columns=["p10_offset", "p50_offset", "p90_offset"])


def quantile_metrics(comparison: pd.DataFrame) -> pd.DataFrame:
    observed = comparison.dropna(subset=["actual", "p10", "p50", "p90"])
    observed = observed.assign(
        covered=observed["actual"].between(observed["p10"], observed["p90"]),
        width=observed["p90"] - observed["p10"],
    )
    for name, alpha in (("p10", 0.1), ("p50", 0.5), ("p90", 0.9)):
        error = observed["actual"] - observed[name]
        observed[f"pinball_{name}"] = np.maximum(alpha * error, (alpha - 1) * error)
    return observed.groupby("horizon", as_index=False).agg(
        scored_rows=("covered", "size"),
        coverage=("covered", "mean"),
        mean_width=("width", "mean"),
        pinball_p10=("pinball_p10", "mean"),
        pinball_p50=("pinball_p50", "mean"),
        pinball_p90=("pinball_p90", "mean"),
    )
