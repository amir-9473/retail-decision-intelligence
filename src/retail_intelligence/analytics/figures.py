"""Render aggregate-only figures for the retail EDA report."""

from pathlib import Path

import pandas as pd
from matplotlib.backends.backend_agg import FigureCanvasAgg
from matplotlib.figure import Figure
from matplotlib.ticker import PercentFormatter


def render_overview(frames: dict[str, pd.DataFrame], output: Path) -> None:
    """Save observed sales, relative weekday pattern, Pareto and basket distributions."""
    ink, blue, teal, amber = "#172b43", "#2561ad", "#087f75", "#a85207"
    figure = Figure(figsize=(12.2, 7.6), layout="constrained")
    FigureCanvasAgg(figure)
    axes = figure.subplots(2, 2)
    figure.set_facecolor("#f6f8fc")
    figure.suptitle(
        "Complete Journey | Retail sales patterns",
        fontsize=18,
        color=ink,
        fontweight="bold",
    )
    for axis in axes.flat:
        axis.spines[["top", "right", "left"]].set_visible(False)
        axis.spines["bottom"].set_color("#bdcad9")
        axis.tick_params(color="#bec7d4", labelcolor=ink, labelsize=9)
        axis.grid(axis="y", color="#e0e7f0", linewidth=0.8)
        axis.set_axisbelow(True)

    week = frames["weekly_anomalies"]
    complete = week["complete"]
    flagged = week["is_anomaly"]
    axis = axes[0, 0]
    axis.plot(
        week["period"],
        week["sales_revenue_cents"].where(complete) / 100_000,
        color=blue,
        linewidth=1.6,
    )
    axis.plot(
        week["period"],
        week["baseline_revenue_cents"] / 100_000,
        color=teal,
        linestyle="--",
        linewidth=1.2,
    )
    axis.scatter(
        week.loc[flagged, "period"],
        week.loc[flagged, "sales_revenue_cents"] / 100_000,
        color=amber,
        s=22,
        zorder=3,
    )
    axis.scatter(
        week.loc[~complete, "period"],
        week.loc[~complete, "sales_revenue_cents"] / 100_000,
        color="#7b8fa6",
        marker="x",
        s=24,
    )
    axis.set(
        title="Weekly retailer revenue", xlabel="Source week", ylabel="USD, thousands"
    )
    axis.legend(
        ["Complete week", "Prior 8-week median", "Flagged week", "Partial week"],
        loc="best",
        frameon=False,
        fontsize=8,
    )

    weekday = frames["relative_weekday"]
    axis = axes[0, 1]
    axis.bar(
        weekday["relative_day_of_week"],
        weekday["average_daily_revenue_cents"] / 100_000,
        color=teal,
    )
    axis.set(
        title="Relative weekday pattern",
        xlabel="Day position in a complete source week",
        ylabel="Mean USD, thousands",
        xticks=range(1, 8),
    )

    cumulative = frames["product_abc"]["cumulative_revenue_share"].dropna()
    pareto = pd.concat([pd.Series([0.0]), cumulative], ignore_index=True)
    share = pareto.index / max(len(cumulative), 1)
    axis = axes[1, 0]
    axis.plot(share, pareto, color=blue, linewidth=2)
    axis.axhline(0.8, color=amber, linestyle="--", linewidth=1)
    axis.set(
        title="Revenue concentration by product",
        xlabel="Share of positive-revenue products",
        ylabel="Cumulative revenue share",
        xlim=(0, 1),
        ylim=(0, 1.03),
    )
    axis.xaxis.set_major_formatter(PercentFormatter(1))
    axis.yaxis.set_major_formatter(PercentFormatter(1))

    baskets = frames["basket_distribution"]
    axis = axes[1, 1]
    axis.bar(
        baskets["basket_value_usd"].astype(str),
        baskets["share"],
        color=blue,
        width=0.72,
    )
    axis.set(
        title="Basket value distribution",
        xlabel="Retailer revenue per basket, USD",
        ylabel="Share of observed baskets",
    )
    axis.yaxis.set_major_formatter(PercentFormatter(1))

    figure.savefig(output, dpi=145)
