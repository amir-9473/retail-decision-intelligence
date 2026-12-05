"""Run and publish reproducible household analysis from one local snapshot."""

import json
from dataclasses import asdict
from importlib.metadata import version
from pathlib import Path
from uuid import uuid4

import joblib
import pandas as pd

from retail_intelligence.customers.churn import (
    BOOSTING_ROUNDS,
    evaluate_churn,
    lightgbm_parameters,
)
from retail_intelligence.customers.figures import render_customer_summary
from retail_intelligence.customers.households import (
    MODEL_FEATURES,
    RFM_FEATURES,
    CustomerConfig,
    labeled_observation,
    observation_at,
    purchase_gap_summary,
    read_purchases,
    time_splits,
)
from retail_intelligence.customers.segmentation import (
    kmeans_segments,
    rfm_segments,
    segment_profiles,
)
from retail_intelligence.customers.value import BOOSTING_ROUNDS as REVENUE_ROUNDS
from retail_intelligence.customers.value import (
    RIDGE_ALPHA,
    evaluate_revenue,
    revenue_boosting_parameters,
)
from retail_intelligence.data.prepare import read_manifest


def _records(frame: pd.DataFrame) -> list[dict]:
    return json.loads(frame.to_json(orient="records", double_precision=15))


def run_customer_analysis(
    snapshot: Path, output_root: Path, config: CustomerConfig
) -> Path:
    manifest = read_manifest(snapshot)
    purchases, items, first_day, last_day, audit = read_purchases(snapshot)
    cutoffs = time_splits(first_day, last_day, config)
    labeled = [
        labeled_observation(purchases, items, cutoff, last_day, config).assign(
            split=split
        )
        for split, dates in cutoffs.items()
        for cutoff in dates
    ]
    snapshots = pd.concat(labeled, ignore_index=True)
    windows = {name: snapshots.loc[snapshots["split"].eq(name)] for name in cutoffs}
    latest = observation_at(purchases, items, last_day, config)
    segments, cluster_diagnostics, clustering = kmeans_segments(
        rfm_segments(latest), config.seed
    )
    churn_frames, churn = evaluate_churn(windows, latest, config)
    revenue_frames, revenue = evaluate_revenue(windows, latest, config)

    keys = ["household_key", "cutoff_day"]
    selected_risk = churn_frames["churn_scores"].loc[
        lambda data: data["is_selected_model"],
        [*keys, "inactivity_risk", "predicted_inactive"],
    ]
    selected_revenue = revenue_frames["revenue_scores"].loc[
        lambda data: data["is_selected_model"], [*keys, "predicted_revenue_usd"]
    ]
    scored = segments.merge(selected_risk, on=keys, validate="one_to_one").merge(
        selected_revenue, on=keys, validate="one_to_one"
    )
    if len(scored) != len(latest):
        raise ValueError(
            "Every household in the latest observation must receive both scores"
        )
    frames = {
        "customer_scores": scored,
        "labeled_observations": snapshots,
        "rfm_profiles": segment_profiles(segments, "rfm_segment"),
        "kmeans_profiles": segment_profiles(segments, "kmeans_cluster"),
        "cluster_diagnostics": cluster_diagnostics,
        **churn_frames,
        **revenue_frames,
    }
    summary = {
        "snapshot_id": manifest["snapshot_id"],
        "configuration": asdict(config),
        "versions": {
            name: version(name)
            for name in (
                "pandas",
                "scikit-learn",
                "lightgbm",
                "joblib",
                "numpy",
                "pyarrow",
            )
        },
        "first_day": first_day,
        "last_day": last_day,
        "purchase_scope": audit,
        "initial_purchase_gaps": purchase_gap_summary(purchases, cutoffs["train"][0]),
        "cutoffs": cutoffs,
        "latest_cutoff": last_day,
        "score_followups": {
            "inactivity_days": [last_day + 1, last_day + config.inactivity_days],
            "revenue_days": [last_day + 1, last_day + config.revenue_days],
        },
        "labeled_cohorts": _records(
            snapshots.groupby(["split", "cutoff_day"])
            .agg(
                households=("household_key", "size"),
                observed_inactive=("inactive", "sum"),
            )
            .reset_index()
        ),
        "model_features": MODEL_FEATURES,
        "segment_features": RFM_FEATURES,
        "latest_households": len(scored),
        "rfm_profiles": _records(frames["rfm_profiles"]),
        "kmeans_profiles": _records(frames["kmeans_profiles"]),
        "cluster_diagnostics": _records(cluster_diagnostics),
        "selected_k": clustering["selected_k"],
        "churn": {
            "selected_model": churn["selected_model"],
            "selection_metric": "validation_average_precision",
            "threshold_metric": "validation_f1",
            "calibration_selection": "validation_brier",
            "thresholds": churn["thresholds"],
            "sigmoid_calibrated": {
                name: calibrator is not None
                for name, calibrator in churn["calibrators"].items()
            },
            "lightgbm_parameters": lightgbm_parameters(config),
            "rounds": BOOSTING_ROUNDS,
            "metrics": _records(churn_frames["churn_metrics"]),
        },
        "revenue": {
            "selected_model": revenue["selected_model"],
            "selection_metric": "validation_mae",
            "ridge_alpha": RIDGE_ALPHA,
            "lightgbm_parameters": revenue_boosting_parameters(config),
            "rounds": REVENUE_ROUNDS,
            "metrics": _records(revenue_frames["revenue_metrics"]),
        },
    }
    output = output_root / manifest["snapshot_id"] / uuid4().hex
    stage = output.with_name(f".{output.name}.writing")
    stage.mkdir(parents=True)
    try:
        for name, table in frames.items():
            table.to_parquet(stage / f"{name}.parquet", index=False)
        churn["models"]["lightgbm"].save_model(str(stage / "churn_lightgbm.txt"))
        revenue["lightgbm"].save_model(str(stage / "revenue_lightgbm.txt"))
        joblib.dump(
            {
                "kmeans": clustering,
                "churn_logistic": {
                    name: model
                    for name, model in churn["models"].items()
                    if name != "lightgbm"
                },
                "churn_calibrators": churn["calibrators"],
                "churn_thresholds": churn["thresholds"],
                "revenue_ridge": revenue["ridge"],
            },
            stage / "customer_models.joblib",
            compress=3,
        )
        render_customer_summary(
            frames, churn["selected_model"], config, stage / "customer_intelligence.png"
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
