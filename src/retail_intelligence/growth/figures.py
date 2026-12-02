"""Plot observed cohort retention as a publication-ready heatmap."""

from pathlib import Path

import matplotlib
import numpy as np
import pandas as pd

matplotlib.use("Agg")

import matplotlib.pyplot as plt
from matplotlib.patches import Patch
from matplotlib.ticker import PercentFormatter


def render_retention_heatmap(retention: pd.DataFrame, output: Path) -> None:
    matrix = retention.pivot(
        index="cohort_period", columns="age_period", values="retention_rate"
    )
    sizes = retention.groupby("cohort_period")["cohort_households"].first()
    fig, axis = plt.subplots(
        figsize=(max(8, 0.48 * len(matrix.columns)), max(4, 2 + 0.4 * len(matrix)))
    )
    palette = matplotlib.colormaps["Blues"].with_extremes(bad="#edf0f3")
    values = matrix.to_numpy(dtype=float)
    blocks = axis.imshow(
        np.ma.masked_invalid(values), vmin=0, vmax=1, cmap=palette, aspect="auto"
    )
    for (row, column), value in np.ndenumerate(values):
        if np.isfinite(value):
            axis.text(
                column,
                row,
                f"{value:.0%}",
                ha="center",
                va="center",
                color="white" if value >= 0.65 else "#142435",
                fontsize=7,
            )
    axis.set_xticks(range(len(matrix.columns)), matrix.columns)
    axis.set_yticks(
        range(len(matrix)),
        [f"{period}  (n={sizes[period]:,})" for period in matrix.index],
    )
    axis.set_xlabel("28-day periods since first observed purchase")
    axis.set_ylabel("First observed purchase period")
    axis.set_title(
        "Complete Journey | Observed household retention",
        loc="left",
        fontweight="bold",
        pad=18,
    )
    axis.legend(
        handles=[Patch(facecolor="#edf0f3", label="Incomplete or beyond observation")],
        loc="upper right",
        bbox_to_anchor=(1, -0.07),
        frameon=False,
    )
    bar = fig.colorbar(blocks, ax=axis, pad=0.025, format=PercentFormatter(1))
    bar.set_label("Households with a recorded purchase")
    for spine in axis.spines.values():
        spine.set_visible(False)
    fig.savefig(
        output, dpi=160, bbox_inches="tight", pad_inches=0.22, facecolor="white"
    )
    plt.close(fig)
