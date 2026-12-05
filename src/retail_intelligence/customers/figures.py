"""Summarize segments, cluster selection and holdout quality visually."""

from pathlib import Path

import pandas as pd
from matplotlib.backends.backend_agg import FigureCanvasAgg
from matplotlib.figure import Figure
from matplotlib.ticker import PercentFormatter

from retail_intelligence.customers.households import CustomerConfig


def render_customer_summary(
    frames: dict[str, pd.DataFrame],
    churn_model: str,
    config: CustomerConfig,
    output: Path,
) -> None:
    figure = Figure(figsize=(12, 8), layout="constrained", facecolor="#f6f8fc")
    FigureCanvasAgg(figure)
    axes = figure.subplots(2, 2)
    figure.suptitle(
        "Complete Journey | Household intelligence",
        fontsize=18,
        fontweight="bold",
        color="#172b43",
    )
    for axis in axes.flat:
        axis.spines[["top", "right", "left"]].set_visible(False)
        axis.spines["bottom"].set_color("#bdcad9")
        axis.grid(axis="y", color="#e0e7f0", linewidth=0.8)
        axis.set_axisbelow(True)

    segments = frames["rfm_profiles"]
    axis = axes[0, 0]
    bars = axis.barh(segments["rfm_segment"], segments["households"], color="#2561ad")
    axis.invert_yaxis()
    axis.bar_label(bars, padding=4, fontsize=9)
    axis.set(
        title="RFM segments at the latest cutoff",
        xlabel="Observed households",
        xlim=(0, segments["households"].max() * 1.18),
    )
    axis.grid(axis="y", visible=False)

    diagnostics = frames["cluster_diagnostics"]
    axis = axes[0, 1]
    axis.plot(
        diagnostics["k"],
        diagnostics["inertia"] / diagnostics["inertia"].iloc[0],
        marker="o",
        color="#7b8fa6",
        label="Inertia / first k",
    )
    axis.plot(
        diagnostics["k"],
        diagnostics["silhouette"],
        marker="s",
        color="#087f75",
        label="Silhouette",
    )
    axis.set(
        title="K-means diagnostics",
        xlabel="Number of clusters",
        xticks=diagnostics["k"].tolist(),
    )
    axis.legend(frameon=False, loc="best")

    reliability = frames["churn_reliability"]
    reliability = reliability.loc[
        reliability["split"].eq("holdout") & reliability["model"].eq(churn_model)
    ]
    maximum = max(
        0.1,
        float(reliability[["observed_rate", "mean_predicted_risk"]].max().max()) * 1.08,
    )
    axis = axes[1, 0]
    axis.plot(
        [0, maximum],
        [0, maximum],
        linestyle="--",
        linewidth=1,
        color="#7b8fa6",
        label="Perfect calibration",
    )
    axis.plot(
        reliability["mean_predicted_risk"],
        reliability["observed_rate"],
        marker="o",
        color="#087f75",
        label=churn_model.replace("_", " ").title(),
    )
    axis.set(
        title=f"{config.inactivity_days}-day inactivity risk | Holdout",
        xlabel="Mean predicted risk",
        ylabel="Observed no-purchase rate",
        xlim=(0, maximum),
        ylim=(0, maximum),
    )
    axis.xaxis.set_major_formatter(PercentFormatter(1))
    axis.yaxis.set_major_formatter(PercentFormatter(1))
    axis.legend(frameon=False, loc="best", fontsize=9)

    errors = frames["revenue_metrics"].loc[
        frames["revenue_metrics"]["split"].eq("holdout")
    ]
    axis = axes[1, 1]
    bars = axis.bar(
        errors["model"].map(
            {
                "recent_revenue": f"Past {config.revenue_days} days",
                "ridge": "Ridge",
                "lightgbm": "LightGBM",
            }
        ),
        errors["mae_usd"],
        color=["#7b8fa6", "#2561ad", "#087f75"],
    )
    axis.bar_label(bars, fmt="$%.2f", padding=4)
    axis.set(
        title=f"{config.revenue_days}-day household revenue | Holdout",
        ylabel="MAE (USD per household)",
        ylim=(0, errors["mae_usd"].max() * 1.18),
    )
    figure.savefig(output, dpi=145)
