"""Visualize benchmark errors and a selected product's held-out forecast."""

from pathlib import Path

import pandas as pd
from matplotlib.backends.backend_agg import FigureCanvasAgg
from matplotlib.figure import Figure
from matplotlib.ticker import PercentFormatter

from retail_intelligence.forecasting.evaluation import BENCHMARK_MODELS

MODEL_LABELS = {
    "seasonal_naive": "Seasonal naive",
    "moving_average": "Moving average",
    "lightgbm": "LightGBM",
    "last_observation": "Last observed",
    "average_ensemble": "Ensemble",
}


def render_forecast(
    metrics: pd.DataFrame,
    predictions: pd.DataFrame,
    product_id: int,
    selected: str,
    path: Path,
) -> None:
    figure = Figure(figsize=(11.5, 5.2), layout="constrained", facecolor="#f6f8fc")
    FigureCanvasAgg(figure)
    axes = figure.subplots(1, 2)
    figure.suptitle(
        "Complete Journey | Weekly observed-sales forecasts",
        fontsize=16,
        fontweight="bold",
        color="#172b43",
    )
    for axis in axes:
        axis.spines[["top", "right", "left"]].set_visible(False)
        axis.spines["bottom"].set_color("#bdcad9")
        axis.grid(axis="y", color="#e0e7f0", linewidth=0.8)
        axis.set_axisbelow(True)

    score = (
        metrics.loc[metrics["model"].isin(BENCHMARK_MODELS)]
        .pivot(index="model", columns="split", values="wape")
        .reindex(BENCHMARK_MODELS)
    )
    positions = list(range(len(BENCHMARK_MODELS)))
    axes[0].bar(
        [x - 0.18 for x in positions],
        score["validation"],
        0.35,
        color="#7b8fa6",
        label="3 validation folds",
    )
    axes[0].bar(
        [x + 0.18 for x in positions],
        score["holdout"],
        0.35,
        color="#2561ad",
        label="Historical comparison",
    )
    axes[0].set(
        title="Forecast error on the full cohort",
        ylabel="WAPE (lower is better)",
        xticks=positions,
        xticklabels=[MODEL_LABELS[model] for model in BENCHMARK_MODELS],
    )
    axes[0].tick_params(axis="x", labelrotation=15)
    axes[0].yaxis.set_major_formatter(PercentFormatter(1))
    axes[0].set_ylim(bottom=0)
    axes[0].legend(frameon=False, fontsize=9)

    observed = predictions.loc[
        predictions["model"].eq(selected)
        & predictions["split"].eq("holdout")
        & predictions["product_id"].eq(product_id)
    ].sort_values("target_week")
    axes[1].plot(
        observed["target_week"],
        observed["actual"],
        marker="o",
        color="#172b43",
        label="Observed sales",
    )
    axes[1].plot(
        observed["target_week"],
        observed["prediction"],
        marker="s",
        color="#087f75",
        label=MODEL_LABELS[selected],
    )
    axes[1].set(
        title=f"Holdout example | Product {product_id}",
        xlabel="Relative source week",
        ylabel="Recorded quantity",
        xticks=observed["target_week"].tolist(),
    )
    axes[1].set_ylim(bottom=0)
    axes[1].legend(frameon=False, fontsize=9)
    figure.savefig(path, dpi=145)
