"""CPU-friendly models and explanations for the weekly benchmark."""

import warnings

import lightgbm as lgb
import numpy as np
import pandas as pd
from statsmodels.tsa.statespace.sarimax import SARIMAX

from retail_intelligence.forecasting.features import FEATURES, training_examples
from retail_intelligence.forecasting.panel import CATEGORY_COLUMNS, ForecastConfig

BOOSTING_ROUNDS = 220
SARIMA_ORDER = (1, 0, 0)
SARIMA_SEASONAL_ORDERS = (0, 1, 0)


def lightgbm_parameters(config: ForecastConfig) -> dict:
    return {
        "objective": "regression_l1",
        "learning_rate": 0.05,
        "num_leaves": 31,
        "min_data_in_leaf": 25,
        "lambda_l2": 1.0,
        "feature_fraction": 0.90,
        "deterministic": True,
        "force_col_wise": True,
        "num_threads": config.threads,
        "seed": config.seed,
        "verbosity": -1,
    }


def fit_global_model(
    features: pd.DataFrame,
    cutoff: int,
    config: ForecastConfig,
    *,
    predictors: list[str] | None = None,
) -> tuple[lgb.Booster, int]:
    data = training_examples(features, cutoff, config.start_week)
    if data.empty:
        raise ValueError(f"No observed training labels were available at week {cutoff}")
    dataset = lgb.Dataset(
        data[FEATURES if predictors is None else predictors],
        label=data["actual"],
        categorical_feature=CATEGORY_COLUMNS,
    )
    booster = lgb.train(
        lightgbm_parameters(config), dataset, num_boost_round=BOOSTING_ROUNDS
    )
    return booster, len(data)


def sample_sarima(
    history: pd.Series, config: ForecastConfig
) -> tuple[np.ndarray, dict]:
    """Fit AR(1) to the seasonal differences and reconstruct the forecast level."""
    period = config.seasonal_period
    no_forecast = np.full(config.horizon, np.nan)
    diagnostic = {
        "observed_weeks": int(history.count()),
        "observed_seasonal_differences": int(history.diff(period).count()),
    }
    if diagnostic["observed_seasonal_differences"] < 4:
        return no_forecast, {**diagnostic, "status": "insufficient_seasonal_pairs"}
    try:
        with warnings.catch_warnings(record=True) as captured:
            warnings.simplefilter("always")
            fitted = SARIMAX(
                history.to_numpy(),
                order=SARIMA_ORDER,
                seasonal_order=(*SARIMA_SEASONAL_ORDERS, period),
                simple_differencing=True,
                trend="n",
            ).fit(disp=False, maxiter=40)
        diagnostic["warnings"] = sorted({entry.category.__name__ for entry in captured})
        if not fitted.mle_retvals.get("converged", False):
            return no_forecast, {**diagnostic, "status": "not_converged"}
        changes = fitted.forecast(config.horizon)
    except (ValueError, np.linalg.LinAlgError, FloatingPointError) as error:
        return no_forecast, {**diagnostic, "status": "fit_error", "error": str(error)}

    references = history.iloc[-period : -period + config.horizon].to_numpy()
    forecast = np.maximum(0, references + changes)
    diagnostic["status"] = (
        "converged" if np.isfinite(forecast).all() else "missing_annual_reference"
    )
    diagnostic["parameters"] = {
        key: float(value)
        for key, value in zip(fitted.param_names, fitted.params, strict=True)
    }
    return forecast, diagnostic


def explain_holdout(
    booster: lgb.Booster, holdout: pd.DataFrame, config: ForecastConfig
) -> tuple[pd.DataFrame, pd.DataFrame, dict]:
    """Calculate native TreeSHAP on a deterministic holdout feature sample."""
    sample = holdout.sample(n=min(120, len(holdout)), random_state=config.seed)
    shap = booster.predict(
        sample[FEATURES], pred_contrib=True, num_threads=config.threads
    )
    raw = booster.predict(sample[FEATURES], num_threads=config.threads)
    error = float(np.max(np.abs(shap.sum(axis=1) - raw)))
    if not np.allclose(shap.sum(axis=1), raw, rtol=1e-8, atol=1e-8):
        raise ValueError(
            "TreeSHAP contributions did not reconstruct the raw holdout predictions"
        )
    values = pd.DataFrame(shap, columns=[*FEATURES, "base_value"], index=sample.index)
    sample_values = (
        sample[["product_id", "origin_week", "target_week", "horizon"]]
        .join(
            values.rename(columns={feature: f"shap_{feature}" for feature in FEATURES})
        )
        .assign(raw_prediction=raw)
    )
    summary = pd.DataFrame(
        {
            "feature": FEATURES,
            "mean_absolute_shap": values[FEATURES].abs().mean().to_numpy(),
            "mean_shap": values[FEATURES].mean().to_numpy(),
            "gain": booster.feature_importance(importance_type="gain"),
            "splits": booster.feature_importance(importance_type="split"),
        }
    ).sort_values("mean_absolute_shap", ascending=False)
    return (
        summary,
        sample_values,
        {"sample_rows": len(sample), "max_additivity_error": error},
    )
