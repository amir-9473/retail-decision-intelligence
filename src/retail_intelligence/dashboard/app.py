"""Launch the English management dashboard with Streamlit."""

import os

import streamlit as st

from retail_intelligence.dashboard import audiences, client, commercial

PAGES = {
    "Executive Overview": ("overview", commercial.overview),
    "Demand Forecasting": ("demand", commercial.forecast),
    "Pricing Intelligence": ("pricing", commercial.pricing),
    "Price Simulator": ("simulator", commercial.simulator),
    "Customer Intelligence": ("customers", audiences.customers),
    "Growth Analytics": ("growth", audiences.growth),
}


def main() -> None:
    st.set_page_config(
        page_title="Retail Decision Intelligence",
        page_icon="📊",
        layout="wide",
        initial_sidebar_state="auto",
    )
    st.markdown(
        "<style>"
        ".stMainBlockContainer {padding-top:2.5rem; max-width:1420px;}"
        "[data-testid='stMetric'] {background:#fff;}"
        "[data-testid='stVerticalBlockBorderWrapper'] {background:#fff; border-radius:12px;}"
        "</style>",
        unsafe_allow_html=True,
    )
    names = list(PAGES)
    requested = st.query_params.get("view")
    default = next(
        (index for index, name in enumerate(names) if PAGES[name][0] == requested), 0
    )
    with st.sidebar:
        st.title("Retail Intelligence")
        st.caption(os.getenv("RETAIL_DATASET_LABEL", "Dunnhumby Complete Journey"))
        selected = st.radio(
            "Dashboard pages",
            names,
            index=default,
            key="dashboard_page",
            label_visibility="collapsed",
        )
    slug, view = PAGES[selected]
    if slug != requested:
        st.query_params["view"] = slug
    st.title(selected)
    try:
        view()
    except client.APIError as error:
        st.error(str(error))


if __name__ == "__main__":
    main()
