"""Executive, demand, and pricing views."""

import pandas as pd
import plotly.graph_objects as go
import streamlit as st

from retail_intelligence.dashboard import client
from retail_intelligence.dashboard.charts import (
    AMBER,
    BLUE,
    MUTED,
    TEAL,
    chart,
    dollars,
    percent,
)


def overview() -> None:
    report = client.get("/analytics/overview")
    overall = report["overall"]
    cols = st.columns(4)
    receipts = overall["sales_revenue_cents"] / 100
    cols[0].metric(
        "Retailer receipts",
        f"${receipts / 1_000_000:,.2f}M"
        if receipts >= 1_000_000
        else dollars(receipts),
        help=f"Total retailer receipts in the observed period {dollars(receipts)}.",
        border=True,
    )
    cols[1].metric("Baskets", f"{overall['baskets']:,}", border=True)
    cols[2].metric(
        "Avg. basket value",
        dollars(overall["average_order_value_cents"] / 100),
        border=True,
    )
    cols[3].metric(
        "Active households", f"{overall['active_households']:,}", border=True
    )

    left, right = st.columns([1.62, 1], gap="medium")
    with left, st.container(border=True):
        st.subheader("Sales trend")
        labels = {
            "Source week": "week",
            "28-day period": "period_28d",
            "Source day": "day",
        }
        grain = st.selectbox("Sales period", list(labels), label_visibility="collapsed")
        data = client.get("/analytics/sales", grain=labels[grain])["items"]
        trend = go.Figure(
            go.Scatter(
                x=[r["period"] for r in data],
                y=[r["sales_revenue_cents"] / 100 for r in data],
                mode="lines",
                name="Receipts",
                line={"color": TEAL, "width": 2.5},
                fill="tozeroy",
                fillcolor="rgba(0,125,114,0.10)",
                hovertemplate="Period %{x}<br>$%{y:,.0f}<extra></extra>",
            )
        )
        partial = [r for r in data if not r["complete"]]
        if partial:
            trend.add_scatter(
                x=[r["period"] for r in partial],
                y=[r["sales_revenue_cents"] / 100 for r in partial],
                mode="markers",
                marker={"color": AMBER, "size": 8},
                name="Partial period",
            )
        trend.update_layout(
            xaxis_title=grain,
            yaxis_title="Retailer receipts (USD)",
            yaxis_tickprefix="$",
            showlegend=bool(partial),
        )
        chart(trend, key="executive_trend")
    with right, st.container(border=True):
        st.subheader("Top categories")
        categories = report["top_categories"][:6][::-1]
        bars = go.Figure(
            go.Bar(
                x=[r["sales_revenue_cents"] / 100 for r in categories],
                y=[
                    (r["commodity_desc"] or r["department"] or "Unclassified").title()
                    for r in categories
                ],
                orientation="h",
                marker_color=BLUE,
                hovertemplate="%{y}<br>$%{x:,.0f}<extra></extra>",
            )
        )
        bars.update_layout(xaxis_tickprefix="$", xaxis_title="Receipts (USD)")
        chart(bars, key="executive_categories", height=370)

    with st.container(border=True):
        st.subheader("Household segments")
        try:
            segments = client.get("/customers/segments")["rfm"]
        except client.APIError as error:
            st.info(str(error))
            return
        if not segments:
            st.info("The selected run has no household segments.")
            return
        sizes = sorted(segments, key=lambda row: row["households"], reverse=True)
        frame = pd.DataFrame(sizes)
        st.dataframe(
            frame[["rfm_segment", "households", "population_share"]],
            hide_index=True,
            column_config={
                "rfm_segment": "RFM segment",
                "households": "Households",
                "population_share": st.column_config.ProgressColumn(
                    "Share", min_value=0, max_value=1, format="percent"
                ),
            },
        )


def _product(scope: str, key: str) -> int | None:
    products = client.get("/products", scope=scope, limit=500)["items"]
    if not products:
        st.info("This analysis has no products in the selected run.")
        return None
    labels = {
        row[
            "product_id"
        ]: f"{row['product_id']} · {(row['sub_commodity_desc'] or row['commodity_desc'] or row['department'] or 'Unclassified').title()}"
        for row in products
    }
    return st.selectbox("Product", labels, format_func=labels.__getitem__, key=key)


def forecast() -> None:
    product = _product("forecast", "forecast_product")
    if product is None:
        return
    data = client.get(f"/forecast/{product}")
    selected = data["selected_model"]
    show_baselines = st.toggle("Show baseline forecasts")
    with st.container(border=True):
        st.subheader("Weekly observed sales and forecast")
        figure = go.Figure(
            go.Scatter(
                x=[row["week_no"] for row in data["history"]],
                y=[row["sales_quantity"] for row in data["history"]],
                mode="lines",
                name="Observed",
                line={"color": BLUE, "width": 2},
                connectgaps=False,
            )
        )
        intervals = data["intervals"]
        if intervals:
            weeks = [row["target_week"] for row in intervals]
            figure.add_scatter(
                x=weeks,
                y=[row["p10"] for row in intervals],
                mode="lines",
                line={"width": 0},
                showlegend=False,
                hoverinfo="skip",
            )
            figure.add_scatter(
                x=weeks,
                y=[row["p90"] for row in intervals],
                mode="lines",
                line={"width": 0},
                fill="tonexty",
                fillcolor="rgba(8, 127, 117, 0.18)",
                name="P10–P90 interval",
            )
        future = pd.DataFrame(data["forecasts"])
        for model, rows in future.groupby("model", sort=False):
            if model == selected or show_baselines:
                figure.add_scatter(
                    x=rows["target_week"].tolist(),
                    y=rows["prediction"].tolist(),
                    mode="lines+markers",
                    name=model.replace("_", " ").title(),
                    line={
                        "color": TEAL if model == selected else MUTED,
                        "dash": "solid" if model == selected else "dot",
                    },
                )
        figure.update_layout(
            xaxis_title="Source week", yaxis_title="Sales quantity (units)"
        )
        chart(figure, key="demand_forecast", height=350)
        if intervals:
            st.caption(
                "The P10–P90 band uses historical validation errors by forecast horizon. "
                "Observed coverage varies by horizon."
            )
    st.subheader("Temporal evaluation")
    metrics = pd.DataFrame(data["metrics"])
    if not metrics.empty:
        st.dataframe(
            metrics,
            hide_index=True,
            column_config={
                "split": "Evaluation window",
                "model": "Model",
                "expected_rows": "Expected rows",
                "scored_rows": "Scored rows",
                "mae": "MAE",
                "rmse": "RMSE",
                "wape": st.column_config.NumberColumn("WAPE", format="percent"),
                "mase": "MASE",
            },
        )
    else:
        st.info("This run has no evaluation rows for this product.")


def pricing() -> None:
    product = _product("pricing", "pricing_product")
    if product is None:
        return
    data = client.get(f"/pricing/{product}")
    prices = pd.DataFrame(data["prices"])
    profile = data["profile"]
    if profile:
        c1, c2, c3 = st.columns(3)
        coefficient = profile["elasticity"]
        interval = (profile["ci_low"], profile["ci_high"])
        c1.metric(
            "Estimated elasticity",
            f"{coefficient:.2f}" if coefficient is not None else "—",
            border=True,
        )
        c2.metric(
            "95% interval",
            f"{interval[0]:.2f} to {interval[1]:.2f}" if None not in interval else "—",
            border=True,
        )
        c3.metric(
            "Scenario eligibility",
            "Eligible" if profile["scenario_eligible"] else "Unsupported",
            border=True,
        )
    if not prices.empty:
        left, right = st.columns(2, gap="medium")
        with left, st.container(border=True):
            st.subheader("Weekly price history")
            figure = go.Figure()
            for name, label, color in (
                ("retailer_price", "Retailer receipts", TEAL),
                ("customer_price", "Customer paid", BLUE),
                ("shelf_price", "Shelf", MUTED),
            ):
                figure.add_scatter(
                    x=prices["week_no"].tolist(),
                    y=prices[name].tolist(),
                    name=label,
                    mode="lines",
                    line={"color": color},
                )
            figure.update_layout(
                xaxis_title="Source week", yaxis_title="Price per unit (USD)"
            )
            chart(figure, key="pricing_history")
        with right, st.container(border=True):
            st.subheader("Price and observed quantity")
            figure = go.Figure(
                go.Scatter(
                    x=prices["retailer_price"].tolist(),
                    y=prices["sales_quantity"].tolist(),
                    customdata=prices["week_no"].tolist(),
                    mode="markers",
                    marker={"color": BLUE, "opacity": 0.65},
                    hovertemplate="Week %{customdata}<br>$%{x:.2f}<br>%{y:,.0f} units<extra></extra>",
                )
            )
            figure.update_layout(
                xaxis_title="Retailer receipts per unit (USD)",
                yaxis_title="Weekly quantity",
            )
            chart(figure, key="pricing_quantity")
    discount, estimates = st.tabs(["Discount and promotion", "Elasticity estimates"])
    with discount:
        if data["promotions"]:
            st.dataframe(
                data["promotions"],
                hide_index=True,
                column_config={
                    "discount_rate": st.column_config.NumberColumn(
                        "Discount rate", format="percent"
                    )
                },
            )
        else:
            st.info("This product has no prepared promotion summaries.")
    with estimates:
        st.dataframe(data["estimates"], hide_index=True)
        st.caption("Estimates describe historical price and sales associations.")


def simulator() -> None:
    product = _product("pricing", "simulator_product")
    if product is None:
        return
    data = client.get(f"/pricing/{product}")
    prices = [
        row["retailer_price"]
        for row in data["prices"]
        if row["retailer_price"] is not None and row["retailer_price"] > 0
    ]
    current_price = round(prices[-1], 2) if prices else None
    with st.form(f"price_scenario_{product}", border=True):
        first, second, third = st.columns(3)
        current = first.number_input(
            "Current price (USD)", min_value=0.01, value=current_price, step=0.01
        )
        lower = second.number_input(
            "Minimum price (USD)",
            min_value=0.01,
            value=max(0.01, round(current_price * 0.9, 2)) if current_price else None,
            step=0.01,
        )
        upper = third.number_input(
            "Maximum price (USD)",
            min_value=0.01,
            value=round(current_price * 1.1, 2) if current_price else None,
            step=0.01,
        )
        first, second, third = st.columns(3)
        cost = first.number_input(
            "Hypothetical unit cost (USD)", min_value=0.0, value=None, step=0.01
        )
        change = second.number_input(
            "Max. price change (%)", min_value=0, max_value=100, value=15
        )
        margin = third.number_input(
            "Min. gross margin (%)", min_value=0, max_value=99, value=20
        )
        objectives = {"Gross profit": "gross_profit", "Revenue": "revenue"}
        objective = st.selectbox("Maximize", objectives)
        submitted = st.form_submit_button("Evaluate scenario", type="primary")
    key = f"scenario_result_{product}"
    if submitted:
        st.session_state.pop(key, None)
        if any(value is None for value in (current, lower, upper, cost)):
            st.warning("Enter the prices and a hypothetical unit cost.")
            return
        st.session_state[key] = client.post(
            "/pricing/optimize",
            {
                "product_id": product,
                "current_price": str(current),
                "unit_cost": str(cost),
                "minimum_price": str(lower),
                "maximum_price": str(upper),
                "maximum_change": str(change / 100),
                "minimum_margin": str(margin / 100),
                "objective": objectives[objective],
            },
        )
    result = st.session_state.get(key)
    if not result:
        st.caption(
            "The scenario considers one source week, observed price support, and the entered cost."
        )
        return
    if result["status"] == "no_candidate":
        st.info("This scenario has no supported price recommendation.")
        for reason in result["reasons"]:
            st.markdown(f"- {reason.replace('_', ' ').capitalize()}")
        return
    candidate = result["candidate"]
    baseline = result["current"]
    cols = st.columns(4)
    cols[0].metric(
        "Scenario price",
        dollars(candidate["price"]),
        delta=dollars(candidate["price"] - baseline["price"]),
        delta_color="off",
        border=True,
    )
    cols[1].metric(
        "Estimated demand", f"{candidate['expected_quantity']:,.1f}", border=True
    )
    cols[2].metric(
        "Estimated revenue",
        dollars(candidate["expected_revenue"]),
        delta=dollars(candidate["expected_revenue"] - baseline["expected_revenue"]),
        border=True,
    )
    cols[3].metric(
        "Estimated gross profit",
        dollars(candidate["expected_gross_profit"]),
        delta=dollars(
            candidate["expected_gross_profit"] - baseline["expected_gross_profit"]
        ),
        border=True,
    )
    grid = pd.DataFrame(result["grid"])
    revenue = result["objective"] == "revenue"
    metric = "expected_revenue" if revenue else "expected_gross_profit"
    label = "Revenue" if revenue else "Gross profit"
    sensitivity = "revenue" if revenue else "gross_profit"
    with st.container(border=True):
        st.subheader(f"Price and estimated {label.lower()}")
        figure = go.Figure(
            go.Scatter(
                x=grid["price"].tolist(),
                y=grid[metric].tolist(),
                mode="lines+markers",
                name="Feasible prices",
                line={"color": TEAL},
            )
        )
        figure.add_scatter(
            x=[candidate["price"]],
            y=[candidate[metric]],
            mode="markers",
            marker={"color": AMBER, "size": 12},
            name="Scenario price",
        )
        figure.update_layout(
            xaxis_title="Price per unit (USD)", yaxis_title=f"{label} (USD)"
        )
        chart(figure, key="scenario_profit")
        support = result["feasible_price_bounds"]
        st.caption(
            f"Feasible price bounds {dollars(support[0])} to {dollars(support[1])} · Gross margin {percent(candidate['gross_margin'])} · Hypothetical cost {dollars(result['hypothetical_unit_cost'])}"
        )
        st.caption(
            f"At the scenario price, {label.lower()} sensitivity to the elasticity limits "
            f"is {dollars(candidate[f'{sensitivity}_sensitivity_low'])} to "
            f"{dollars(candidate[f'{sensitivity}_sensitivity_high'])}. "
            "Changes are relative to the entered current price."
        )
