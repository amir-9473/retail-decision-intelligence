"""Train, evaluate and persist weekly forecast artifacts from a validated snapshot."""

import json
from dataclasses import asdict
from importlib.metadata import version
from pathlib import Path
from uuid import uuid4

from retail_intelligence.data.prepare import read_manifest
from retail_intelligence.forecasting.evaluation import (
    ABLATION_PREDICTORS,
    BENCHMARK_MODELS,
    apply_quantiles,
    backtest,
    choose_on_validation,
    common_sarima_rows,
    predict_main_models,
    quantile_metrics,
    residual_quantiles,
    score_groups,
)
from retail_intelligence.forecasting.features import FEATURES, build_features
from retail_intelligence.forecasting.figures import render_forecast
from retail_intelligence.forecasting.models import (
    BOOSTING_ROUNDS,
    SARIMA_ORDER,
    SARIMA_SEASONAL_ORDERS,
    explain_holdout,
    fit_global_model,
    lightgbm_parameters,
)
from retail_intelligence.forecasting.panel import (
    CATEGORY_COLUMNS,
    EXCLUDED_COMMODITIES,
    EXCLUDED_DEPARTMENTS,
    ForecastConfig,
    build_panel,
)


def run_forecasting(snapshot: Path, output_root: Path, config: ForecastConfig) -> Path:
    """Use validation folds for selection and refit only after scoring the final holdout."""
    if config.threads < 1 or config.sarima_products < 1:
        raise ValueError("Training threads and the SARIMA sample size must be positive")
    manifest = read_manifest(snapshot)
    panel, cohort, origins, coverage = build_panel(snapshot, config)
    features = build_features(panel, config)
    predictions, holdout_model, folds, sarima_fits = backtest(
        panel, features, cohort, origins, config
    )
    metrics = score_groups(predictions, ["split", "model"])
    selected = choose_on_validation(metrics, BENCHMARK_MODELS)
    sample = common_sarima_rows(predictions)
    sample_metrics = score_groups(sample, ["split", "model"])
    holdout_cases = features.loc[features["origin_week"].eq(origins[-1])]
    feature_importance, shap_values, explanation = explain_holdout(
        holdout_model, holdout_cases, config
    )

    last_week = coverage["last_complete_week"]
    final_model, final_rows = fit_global_model(features, last_week, config)
    future_cases = features.loc[features["origin_week"].eq(last_week)]
    future = predict_main_models(future_cases, final_model, config).drop(
        columns="actual"
    )
    future["is_selected_model"] = future["model"].eq(selected)
    offsets = residual_quantiles(predictions, selected)
    intervals = apply_quantiles(future.loc[future["model"].eq(selected)], offsets)
    historical_intervals = apply_quantiles(
        predictions.loc[
            predictions["model"].eq(selected) & predictions["split"].eq("holdout")
        ],
        offsets,
    )
    interval_scores = quantile_metrics(historical_intervals)
    early_volume = (
        panel.loc[panel["week_no"].le(origins[0])]
        .groupby("product_id")["sales_quantity"]
        .mean()
    )
    strata = cohort[["product_id", "department", "commodity_desc"]].copy()
    strata["early_mean_quantity"] = strata["product_id"].map(early_volume)
    strata = strata.sort_values(["early_mean_quantity", "product_id"])
    strata["volume_band"] = (
        (strata["early_mean_quantity"].rank(method="first") - 1) * 3 / len(strata)
    ).astype(int)
    grouped = predictions.merge(strata, on="product_id", validate="many_to_one")
    fallback = (
        predictions.loc[predictions["model"].eq("seasonal_naive")]
        .groupby("split")["seasonal_used_fallback"]
        .sum()
    )

    output = output_root / manifest["snapshot_id"] / uuid4().hex
    frames = {
        "cohort": cohort,
        "weekly_panel": panel,
        "backtest_predictions": predictions,
        "metrics_summary": metrics,
        "metrics_sarima_matched": sample_metrics,
        "metrics_by_product": score_groups(
            predictions, ["split", "model", "product_id"]
        ),
        "metrics_by_horizon": score_groups(predictions, ["split", "model", "horizon"]),
        "metrics_by_fold": score_groups(predictions, ["model", "origin_week"]),
        "forecasts": future,
        "forecast_intervals": intervals,
        "interval_metrics": interval_scores,
        "interval_calibration": offsets,
        "metrics_by_category": score_groups(
            grouped, ["split", "model", "department", "commodity_desc"]
        ),
        "metrics_by_volume": score_groups(grouped, ["split", "model", "volume_band"]),
        "feature_importance": feature_importance,
        "shap_samples": shap_values,
    }
    summary = {
        "snapshot_id": manifest["snapshot_id"],
        "input_files": {
            name: manifest["tables"][name]["parquet_rows"]
            for name in ("product", "transaction_data", "causal_data")
        },
        "forecast_target": "weekly sum of positive observed quantity; a week without a positive line stays missing",
        "configuration": asdict(config),
        "versions": {
            name: version(name)
            for name in (
                "retail-decision-intelligence",
                "lightgbm",
                "statsmodels",
                "pandas",
                "numpy",
                "pyarrow",
            )
        },
        "cohort_coverage": coverage,
        "excluded_departments": EXCLUDED_DEPARTMENTS,
        "excluded_commodities": EXCLUDED_COMMODITIES,
        "folds": folds,
        "selection_rule": "lowest pooled validation WAPE on the full cohort",
        "benchmark_models": BENCHMARK_MODELS,
        "evaluation_note": "The last four weeks were inspected in the earlier benchmark and provide a historical comparison.",
        "selected_model": selected,
        "metrics": json.loads(metrics.to_json(orient="records", double_precision=15)),
        "matched_sarima_metrics": json.loads(
            sample_metrics.to_json(orient="records", double_precision=15)
        ),
        "seasonal_fallback_rows": {
            split: int(count) for split, count in fallback.items()
        },
        "lightgbm": {
            "parameters": lightgbm_parameters(config),
            "rounds": BOOSTING_ROUNDS,
            "features": FEATURES,
            "ablation_predictors": ABLATION_PREDICTORS,
            "categorical_features": CATEGORY_COLUMNS,
            "holdout_model_train_end_week": origins[-1],
        },
        "sarima": {
            "order": SARIMA_ORDER,
            "seasonal_order": (*SARIMA_SEASONAL_ORDERS, config.seasonal_period),
            "fit_with_simple_differencing": True,
            "fits": sarima_fits,
        },
        "explanation": explanation,
        "interval_method": "pooled validation residual quantiles by horizon for the selected point model",
        "interval_metrics": json.loads(interval_scores.to_json(orient="records")),
        "refit": {
            "train_end_week": last_week,
            "training_rows": final_rows,
            "forecast_weeks": sorted(
                int(week) for week in future["target_week"].unique()
            ),
        },
    }
    stage = output.with_name(f".{output.name}.writing")
    stage.mkdir(parents=True)
    try:
        for name, frame in frames.items():
            frame.to_parquet(stage / f"{name}.parquet", index=False)
        holdout_model.save_model(str(stage / "lightgbm_holdout.txt"))
        final_model.save_model(str(stage / "lightgbm_refit.txt"))
        render_forecast(
            metrics,
            predictions,
            int(cohort["product_id"].iloc[0]),
            selected,
            stage / "forecast_benchmark.png",
        )
        (stage / "summary.json").write_text(
            json.dumps(summary, indent=2, allow_nan=False) + "\n", encoding="utf-8"
        )
        stage.rename(output)
    finally:
        if stage.exists():
            for file in stage.iterdir():
                file.unlink()
            stage.rmdir()
    return output
