"""Consistent Plotly presentation for dashboard measures."""

import plotly.graph_objects as go
import streamlit as st

INK = "#172b40"
TEAL = "#007d72"
BLUE = "#356bc3"
MUTED = "#64748b"
AMBER = "#b7610a"
GRID = "#e3eaf1"


def chart(figure: go.Figure, *, key: str, height: int = 315) -> None:
    figure.update_layout(
        height=height,
        paper_bgcolor="#ffffff",
        plot_bgcolor="#ffffff",
        font={"color": INK, "size": 13},
        margin={"l": 8, "r": 18, "t": 12, "b": 8},
        hoverlabel={"bgcolor": "#ffffff", "font_color": INK},
        legend={"orientation": "h", "y": 1.02, "yanchor": "bottom"},
    )
    figure.update_xaxes(gridcolor=GRID, zeroline=False, automargin=True)
    figure.update_yaxes(gridcolor=GRID, zeroline=False, automargin=True)
    st.plotly_chart(
        figure,
        width="stretch",
        theme=None,
        key=key,
        config={
            "displaylogo": False,
            "responsive": True,
            "modeBarButtonsToRemove": ["lasso2d", "select2d"],
        },
    )


def dollars(value: float | None) -> str:
    return "—" if value is None else f"${value:,.2f}"


def percent(value: float | None) -> str:
    return "—" if value is None else f"{value:.1%}"
