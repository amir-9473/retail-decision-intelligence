"""Plot the three weighted prices and conditional elasticity intervals."""

from pathlib import Path

import pandas as pd
from matplotlib.backends.backend_agg import FigureCanvasAgg
from matplotlib.figure import Figure

from retail_intelligence.pricing.elasticity import PRIMARY_MODEL


def render_pricing(
    weekly: pd.DataFrame, estimates: pd.DataFrame, example_product: int, output: Path
) -> None:
    figure = Figure(figsize=(12, 6), layout="constrained", facecolor="#f6f8fc")
    FigureCanvasAgg(figure)
    price_axis, estimate_axis = figure.subplots(1, 2)
    figure.suptitle(
        "Complete Journey | Price and observed sales",
        fontsize=16,
        fontweight="bold",
        color="#172b43",
    )
    for axis in (price_axis, estimate_axis):
        axis.spines[["top", "right", "left"]].set_visible(False)
        axis.spines["bottom"].set_color("#bdcad9")
        axis.grid(color="#e0e7f0", linewidth=0.8)
        axis.set_axisbelow(True)

    example = weekly.loc[weekly["product_id"].eq(example_product)]
    for column, color, label in (
        ("shelf_price", "#7b8fa6", "Reconstructed shelf"),
        ("retailer_price", "#2561ad", "Retailer receipts"),
        ("customer_price", "#087f75", "Customer payment"),
    ):
        price_axis.plot(
            example["week_no"], example[column], color=color, label=label, linewidth=1.5
        )
    price_axis.set(
        title=f"Weighted unit prices | Product {example_product}",
        xlabel="Relative source week",
        ylabel="USD per recorded unit",
    )
    price_axis.legend(frameon=False, loc="best", fontsize=9)

    fitted = estimates.loc[
        estimates["model"].eq(PRIMARY_MODEL)
        & estimates["segment"].eq("all")
        & estimates["status"].eq("estimated")
    ].sort_values("coefficient")
    estimate_axis.axvline(0, color="#7b8fa6", linestyle="--", linewidth=1)
    estimate_axis.errorbar(
        fitted["coefficient"],
        range(len(fitted)),
        xerr=[
            (fitted["coefficient"] - fitted["ci_low"]).clip(lower=0),
            (fitted["ci_high"] - fitted["coefficient"]).clip(lower=0),
        ],
        fmt="o",
        color="#2561ad",
        ecolor="#82a2c9",
        capsize=3,
        markersize=4,
    )
    estimate_axis.set(
        title="Conditional associations by product",
        xlabel="Log-price slope with store-clustered 95% CI",
        yticks=range(len(fitted)),
        yticklabels=fitted["product_id"].astype(str),
    )
    figure.savefig(output, dpi=145)
