"""Compare inactivity classifiers with independent calibration and threshold selection."""

import lightgbm as lgb
import numpy as np
import pandas as pd
from sklearn.linear_model import LogisticRegression
from sklearn.metrics import (
    auc,
    average_precision_score,
    brier_score_loss,
    confusion_matrix,
    f1_score,
    precision_recall_curve,
    precision_score,
    recall_score,
    roc_auc_score,
)
from sklearn.pipeline import make_pipeline
from sklearn.preprocessing import StandardScaler

from retail_intelligence.customers.households import MODEL_FEATURES, CustomerConfig

CHURN_MODELS = ("recency_logistic", "logistic", "lightgbm")
BOOSTING_ROUNDS = 100


def lightgbm_parameters(config: CustomerConfig) -> dict:
    return {
        "objective": "binary",
        "num_leaves": 15,
        "min_data_in_leaf": 60,
        "learning_rate": 0.06,
        "lambda_l2": 1.0,
        "seed": config.seed,
        "deterministic": True,
        "force_col_wise": True,
        "num_threads": config.threads,
        "verbosity": -1,
    }


def _columns(model_name: str) -> list[str]:
    return ["recency_days"] if model_name == "recency_logistic" else MODEL_FEATURES


def _fit_models(train: pd.DataFrame, config: CustomerConfig) -> dict:
    classifiers = {
        name: make_pipeline(
            StandardScaler(),
            LogisticRegression(C=1.0, max_iter=1000, random_state=config.seed),
        ).fit(train[_columns(name)], train["inactive"])
        for name in ("recency_logistic", "logistic")
    }
    dataset = lgb.Dataset(train[MODEL_FEATURES], label=train["inactive"])
    classifiers["lightgbm"] = lgb.train(
        lightgbm_parameters(config), dataset, num_boost_round=BOOSTING_ROUNDS
    )
    return classifiers


def _raw_probability(
    model: object, model_name: str, data: pd.DataFrame, threads: int
) -> np.ndarray:
    matrix = data[_columns(model_name)]
    if model_name == "lightgbm":
        return model.predict(matrix, num_threads=threads)
    return model.predict_proba(matrix)[:, 1]


def _logit(raw: np.ndarray) -> np.ndarray:
    bounded = np.clip(raw, 1e-6, 1 - 1e-6)
    return np.log(bounded / (1 - bounded)).reshape(-1, 1)


def fit_calibrator(raw: np.ndarray, actual: pd.Series) -> LogisticRegression | None:
    """Use a separate historical period and preserve the original ranking."""
    if actual.nunique() != 2:
        raise ValueError("Calibration requires both inactivity classes")
    fit = LogisticRegression(C=1e4, max_iter=1000).fit(_logit(raw), actual)
    return fit if fit.coef_[0, 0] > 0 else None


def _apply_calibration(
    raw: np.ndarray, calibrator: LogisticRegression | None
) -> np.ndarray:
    return raw if calibrator is None else calibrator.predict_proba(_logit(raw))[:, 1]


def choose_threshold(actual: pd.Series, probabilities: np.ndarray) -> float:
    """Maximize F1 on validation, breaking ties in favor of fewer positive flags."""
    precision, recall, thresholds = precision_recall_curve(actual, probabilities)
    total = precision[:-1] + recall[:-1]
    scores = np.divide(
        2 * precision[:-1] * recall[:-1],
        total,
        out=np.zeros_like(total),
        where=total > 0,
    )
    return float(
        thresholds[
            np.flatnonzero(np.isclose(scores, scores.max(), atol=1e-12, rtol=0))[-1]
        ]
    )


def classification_metrics(
    actual: pd.Series, raw: np.ndarray, calibrated: np.ndarray, threshold: float
) -> dict:
    predicted = calibrated >= threshold
    tn, fp, fn, tp = confusion_matrix(actual, predicted, labels=[0, 1]).ravel()
    precision, recall, _ = precision_recall_curve(actual, calibrated)
    return {
        "rows": len(actual),
        "observed_inactive": int(actual.sum()),
        "threshold": threshold,
        "precision": float(precision_score(actual, predicted, zero_division=0)),
        "recall": float(recall_score(actual, predicted, zero_division=0)),
        "f1": float(f1_score(actual, predicted, zero_division=0)),
        "average_precision": float(average_precision_score(actual, calibrated)),
        "pr_auc_trapezoid": float(auc(recall, precision)),
        "roc_auc": float(roc_auc_score(actual, calibrated)),
        "brier_raw": float(brier_score_loss(actual, raw)),
        "brier_calibrated": float(brier_score_loss(actual, calibrated)),
        "mean_predicted_risk": float(calibrated.mean()),
        "observed_rate": float(actual.mean()),
        "tn": int(tn),
        "fp": int(fp),
        "fn": int(fn),
        "tp": int(tp),
    }


def reliability_bins(actual: pd.Series, risk: np.ndarray) -> pd.DataFrame:
    data = pd.DataFrame({"actual": actual.to_numpy(), "risk": risk})
    data["bin"] = (
        pd.qcut(data["risk"], 10, labels=False, duplicates="drop")
        if data["risk"].nunique() > 1
        else 0
    )
    return (
        data.groupby("bin", observed=True)
        .agg(
            households=("actual", "size"),
            observed_rate=("actual", "mean"),
            mean_predicted_risk=("risk", "mean"),
        )
        .reset_index()
    )


def evaluate_churn(
    windows: dict[str, pd.DataFrame], latest: pd.DataFrame, config: CustomerConfig
) -> tuple[dict, dict, pd.DataFrame]:
    for split, frame in windows.items():
        if frame["inactive"].nunique() != 2:
            raise ValueError(
                f"Both inactivity classes are needed in the {split} window"
            )
    models = _fit_models(windows["train"], config)
    calibration = windows["calibration"]
    validation = windows["validation"]
    holdout = windows["holdout"]
    calibrators = {}
    thresholds = {}
    metrics = []
    predictions = []
    reliability = []
    for model_name, model in models.items():
        calibrator = fit_calibrator(
            _raw_probability(model, model_name, calibration, config.threads),
            calibration["inactive"],
        )
        validation_raw = _raw_probability(model, model_name, validation, config.threads)
        actual = validation["inactive"]
        calibrated = _apply_calibration(validation_raw, calibrator)
        if brier_score_loss(actual, calibrated) >= brier_score_loss(
            actual, validation_raw
        ):
            calibrator = None
            calibrated = validation_raw
        calibrators[model_name] = calibrator
        threshold = choose_threshold(actual, calibrated)
        thresholds[model_name] = threshold
        for split, frame in [("validation", validation), ("holdout", holdout)]:
            raw = _raw_probability(model, model_name, frame, config.threads)
            risk = _apply_calibration(raw, calibrator)
            metrics.append(
                {
                    "split": split,
                    "model": model_name,
                    **classification_metrics(frame["inactive"], raw, risk, threshold),
                }
            )
            predictions.append(
                frame[["household_key", "cutoff_day", "inactive"]].assign(
                    split=split,
                    model=model_name,
                    raw_risk=raw,
                    inactivity_risk=risk,
                    predicted_inactive=risk >= threshold,
                )
            )
            reliability.append(
                reliability_bins(frame["inactive"], risk).assign(
                    split=split, model=model_name
                )
            )
    performance = pd.DataFrame(metrics)
    validation_scores = performance.loc[
        performance["split"].eq("validation")
    ].set_index("model")["average_precision"]
    selected = max(CHURN_MODELS, key=validation_scores.__getitem__)
    scores = []
    for name in CHURN_MODELS:
        base = _raw_probability(models[name], name, latest, config.threads)
        risk = _apply_calibration(base, calibrators[name])
        scores.append(
            latest[["household_key", "cutoff_day"]].assign(
                model=name,
                inactivity_risk=risk,
                predicted_inactive=risk >= thresholds[name],
                is_selected_model=name == selected,
            )
        )
    outputs = {
        "churn_metrics": performance,
        "churn_evaluation": pd.concat(predictions, ignore_index=True),
        "churn_reliability": pd.concat(reliability, ignore_index=True),
        "churn_scores": pd.concat(scores, ignore_index=True),
    }
    bundle = {
        "models": models,
        "calibrators": calibrators,
        "thresholds": thresholds,
        "selected_model": selected,
    }
    return outputs, bundle
