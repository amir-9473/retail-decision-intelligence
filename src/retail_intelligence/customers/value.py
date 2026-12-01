"""Estimate next-window household sales revenue with a simple history baseline."""

import numpy as np
import pandas as pd
from sklearn.linear_model import Ridge
from sklearn.pipeline import make_pipeline
from sklearn.preprocessing import StandardScaler

from retail_intelligence.customers.households import MODEL_FEATURES

MODEL_NAMES = ("recent_revenue", "ridge")
RIDGE_ALPHA = 10.0


def revenue_metrics(actual: np.ndarray, predicted: np.ndarray) -> dict:
    errors = predicted - actual
    denominator = np.abs(actual).sum()
    return {
        "rows": len(actual),
        "mae_usd": float(np.abs(errors).mean()),
        "rmse_usd": float(np.sqrt(np.mean(errors**2))),
        "wape": float(np.abs(errors).sum() / denominator) if denominator > 0 else None,
        "bias_usd": float(errors.mean()),
        "total_actual_usd": float(actual.sum()),
        "total_predicted_usd": float(predicted.sum()),
    }


def _predictions(model: object, frame: pd.DataFrame) -> dict[str, np.ndarray]:
    return {
        "recent_revenue": frame["recent_revenue_cents"].to_numpy() / 100,
        "ridge": np.maximum(0, model.predict(frame[MODEL_FEATURES])),
    }


def evaluate_revenue(
    windows: dict[str, pd.DataFrame], latest: pd.DataFrame
) -> tuple[dict, dict]:
    train = windows["train"]
    model = make_pipeline(StandardScaler(), Ridge(alpha=RIDGE_ALPHA)).fit(
        train[MODEL_FEATURES], train["future_revenue_cents"] / 100
    )
    metrics = []
    predictions = []
    for split in ("validation", "holdout"):
        frame = windows[split]
        actual = frame["future_revenue_cents"].to_numpy() / 100
        for name, predicted in _predictions(model, frame).items():
            metrics.append(
                {"split": split, "model": name, **revenue_metrics(actual, predicted)}
            )
            predictions.append(
                frame[["household_key", "cutoff_day"]].assign(
                    split=split,
                    model=name,
                    actual_revenue_usd=actual,
                    predicted_revenue_usd=predicted,
                )
            )
    performance = pd.DataFrame(metrics)
    validation = performance.loc[performance["split"].eq("validation")].set_index(
        "model"
    )["mae_usd"]
    selected = min(MODEL_NAMES, key=validation.__getitem__)
    scores = [
        latest[["household_key", "cutoff_day"]].assign(
            model=name,
            predicted_revenue_usd=predicted,
            is_selected_model=name == selected,
        )
        for name, predicted in _predictions(model, latest).items()
    ]
    return {
        "revenue_metrics": performance,
        "revenue_evaluation": pd.concat(predictions, ignore_index=True),
        "revenue_scores": pd.concat(scores, ignore_index=True),
    }, {"ridge": model, "selected_model": selected}
