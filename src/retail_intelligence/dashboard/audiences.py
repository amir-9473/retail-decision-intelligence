"""Household intelligence and growth views."""

import pandas as pd
import plotly.graph_objects as go
import streamlit as st

from retail_intelligence.dashboard import client
from retail_intelligence.dashboard.charts import (
    AMBER,
    BLUE,
    TEAL,
    chart,
    dollars,
    percent,
)


def customers() -> None:
    data = client.get("/customers/segments")
    segments, churn, value = st.tabs(["Segmentation", "Churn risk", "90-day value"])
    with segments:
        profiles = data["rfm"]
        if not profiles:
            st.info("The selected run has no household segments.")
        else:
            with st.container(border=True):
                st.subheader("RFM distribution")
                rows = sorted(profiles, key=lambda row: row["households"])
                figure = go.Figure(
                    go.Bar(
                        x=[row["households"] for row in rows],
                        y=[row["rfm_segment"] for row in rows],
                        marker_color=TEAL,
                        orientation="h",
                    )
                )
                figure.update_layout(xaxis_title="Households")
                chart(figure, key="rfm_segments")
            rfm = pd.DataFrame(profiles)[
                [
                    "rfm_segment",
                    "median_recency_days",
                    "median_frequency",
                    "median_monetary_cents",
                    "median_basket_cents",
                ]
            ].rename(
                columns={
                    "rfm_segment": "RFM segment",
                    "median_recency_days": "Days since purchase",
                    "median_frequency": "Receipts",
                    "median_monetary_cents": "Receipts value (USD)",
                    "median_basket_cents": "Average basket (USD)",
                }
            )
            rfm[["Receipts value (USD)", "Average basket (USD)"]] /= 100
            st.subheader("RFM household medians")
            st.dataframe(rfm, hide_index=True)
            st.subheader("K-means clusters")
            st.dataframe(
                pd.DataFrame(data["kmeans"]).reindex(
                    columns=[
                        "kmeans_cluster",
                        "households",
                        "population_share",
                        "median_recency_days",
                        "median_frequency",
                        "median_diversity",
                    ]
                ),
                hide_index=True,
                column_config={
                    "population_share": st.column_config.NumberColumn(
                        "Share", format="percent"
                    )
                },
            )
    with churn:
        options = ["All households", *[row["rfm_segment"] for row in data["rfm"]]]
        selected = st.selectbox("RFM segment", options, key="churn_segment")
        risk = client.get(
            "/customers/churn",
            segment=None if selected == options[0] else selected,
            limit=20,
        )
        c1, c2, c3 = st.columns(3)
        c1.metric("Households scored", f"{risk['total']:,}", border=True)
        c2.metric("Flagged households", f"{risk['flagged_households']:,}", border=True)
        c3.metric(
            "Mean inactivity risk", percent(risk["mean_inactivity_risk"]), border=True
        )
        st.caption(
            f"Probability of no purchase in the next {risk['horizon_days']} days of the observed retailer panel."
        )
        if risk["household_rows_exposed"]:
            st.subheader("Highest estimated inactivity risk")
            st.dataframe(
                risk["items"],
                hide_index=True,
                column_config={
                    "inactivity_risk": st.column_config.NumberColumn(
                        "Inactivity risk", format="percent"
                    )
                },
            )
        st.subheader("Model evaluation")
        st.dataframe(risk["metrics"], hide_index=True)
    with value:
        selected = st.selectbox("RFM segment", options, key="value_segment")
        predicted = client.get(
            "/customers/value",
            segment=None if selected == options[0] else selected,
            limit=20,
        )
        c1, c2, c3 = st.columns(3)
        c1.metric("Households scored", f"{predicted['total']:,}", border=True)
        c2.metric(
            "Forecast retailer receipts",
            dollars(predicted["total_predicted_revenue_usd"]),
            border=True,
        )
        c3.metric(
            "Forecast per household",
            dollars(predicted["mean_predicted_revenue_usd"]),
            border=True,
        )
        st.caption(
            f"Forecast for {predicted['horizon_days']} days after study day {predicted['cutoff_day']}."
        )
        if predicted["household_rows_exposed"]:
            st.subheader("Highest predicted receipts")
            st.dataframe(
                predicted["items"],
                hide_index=True,
                column_config={
                    "predicted_revenue_usd": st.column_config.NumberColumn(
                        "Forecast receipts (USD)", format="dollar"
                    )
                },
            )
        st.subheader("Model evaluation")
        st.dataframe(predicted["metrics"], hide_index=True)


def _retention() -> None:
    data = client.get("/growth/cohorts")
    if not data["retention"]:
        st.info("The selected run has no cohort rows.")
        return
    with st.container(border=True):
        st.subheader("Observed cohort retention")
        frame = pd.DataFrame(data["retention"])
        cohorts = frame.pivot(
            index="cohort_period", columns="age_period", values="retention_rate"
        )
        sizes = frame.groupby("cohort_period")["cohort_households"].first()
        figure = go.Figure(
            go.Heatmap(
                x=cohorts.columns.tolist(),
                y=[f"{label} (n={sizes[label]:,})" for label in cohorts.index],
                z=cohorts.to_numpy().tolist(),
                zmin=0,
                zmax=1,
                colorscale=[[0, "#f2fbfa"], [0.5, "#63b6ae"], [1, "#00665d"]],
                colorbar={"tickformat": ".0%"},
                hovertemplate="Cohort %{y}<br>Periods since first purchase %{x}<br>Retention %{z:.1%}<extra></extra>",
            )
        )
        figure.update_layout(
            xaxis_title="28-day periods since first observed purchase",
            yaxis_title="First observed period",
        )
        figure.update_yaxes(autorange="reversed")
        chart(figure, key="cohort_heatmap", height=370)
        st.caption("Blank cells have incomplete coverage or fall beyond observation.")
    if data["activity"]:
        st.subheader("Active households by period")
        activity = [row for row in data["activity"] if row["complete"]]
        figure = go.Figure(
            go.Scatter(
                x=[r["period"] for r in activity],
                y=[r["active_households"] for r in activity],
                mode="lines",
                name="Active households",
                line={"color": BLUE},
            )
        )
        figure.update_layout(
            xaxis_title="Complete 28-day period", yaxis_title="Active households"
        )
        chart(figure, key="retention_active", height=245)
    st.subheader("Repeat within 28 days of the first observed purchase")
    st.dataframe(
        data["repeat_within_28d"],
        hide_index=True,
        column_config={
            "repeat_within_28d_rate": st.column_config.NumberColumn(
                "Repeat rate", format="percent"
            )
        },
    )


def _basket_rules() -> None:
    minimum = st.number_input("Minimum lift", min_value=1.0, value=1.0, step=0.1)
    product = st.number_input("Antecedent product ID", min_value=1, value=None, step=1)
    data = client.get(
        "/growth/basket-rules", product_id=product, min_lift=minimum, limit=500
    )
    st.subheader(f"{data['total']:,} basket rules")
    if not data["items"]:
        st.info("No rules match these filters.")
        return
    rules = pd.DataFrame(data["items"])[
        [
            "antecedent_product_id",
            "antecedent_sub_commodity_desc",
            "consequent_product_id",
            "consequent_sub_commodity_desc",
            "pair_baskets",
            "support",
            "confidence",
            "lift",
        ]
    ]
    st.dataframe(
        rules,
        hide_index=True,
        column_config={
            "antecedent_product_id": "From product",
            "antecedent_sub_commodity_desc": "From category",
            "consequent_product_id": "Related product",
            "consequent_sub_commodity_desc": "Related category",
            "pair_baskets": "Shared baskets",
            "support": st.column_config.NumberColumn("Support", format="percent"),
            "confidence": st.column_config.NumberColumn("Confidence", format="percent"),
            "lift": st.column_config.NumberColumn("Lift", format="%.2f"),
        },
    )


def _campaigns() -> None:
    choices = client.get("/growth/campaigns")["campaigns"]
    if not choices:
        st.info("The selected run has no campaign records.")
        return
    names = {
        row["campaign"]: f"Campaign {row['campaign']} · {row['campaign_type']}"
        for row in choices
    }
    number = st.selectbox("Campaign", names, format_func=names.__getitem__)
    data = client.get("/growth/campaigns", campaign=number)
    item = data["campaigns"][0]
    c1, c2, c3 = st.columns(3)
    c1.metric("Assigned households", f"{item['assigned_households']:,}", border=True)
    c2.metric("Recorded redemptions", f"{item['observed_redemptions']:,}", border=True)
    c3.metric(
        "Observed redeemer share", percent(item["observed_redeemer_share"]), border=True
    )
    if not item["paired_comparison_complete"]:
        st.info("At least one comparison window has incomplete observation coverage.")
    selected = [row for row in data["windows"] if row["prior_activity"] == "all"]
    if selected:
        with st.container(border=True):
            st.subheader("Daily receipts per assigned household")
            figure = go.Figure(
                go.Bar(
                    x=[row["phase"].title() for row in selected],
                    y=[row["revenue_usd_per_household_day"] for row in selected],
                    marker_color=[BLUE, TEAL, AMBER],
                )
            )
            figure.update_layout(
                yaxis_title="USD per household per day", yaxis_tickprefix="$"
            )
            chart(figure, key="campaign_windows", height=260)
        st.dataframe(data["windows"], hide_index=True)
    if data["paired_changes"]:
        st.subheader("Paired changes after versus before")
        st.dataframe(data["paired_changes"], hide_index=True)
    st.caption(
        "Purchase windows describe the assigned households and may overlap with other campaigns."
    )


def growth() -> None:
    retention, basket, campaign = st.tabs(
        ["Cohort retention", "Market basket", "Campaign performance"]
    )
    with retention:
        _retention()
    with basket:
        _basket_rules()
    with campaign:
        _campaigns()
