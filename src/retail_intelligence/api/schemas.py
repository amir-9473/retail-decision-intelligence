"""Request and response contracts for the analytical API."""

from decimal import Decimal
from typing import Annotated, Generic, Literal, Self, TypeVar

from pydantic import BaseModel, ConfigDict, Field, model_validator

from retail_intelligence.pricing.scenario import Objective, ScenarioRequest

Row = TypeVar("Row")
EntityId = Annotated[int, Field(gt=0, le=2_147_483_647)]
Period = Annotated[int, Field(gt=0, le=2_147_483_647)]


class APIModel(BaseModel):
    model_config = ConfigDict(allow_inf_nan=False)


class Source(APIModel):
    snapshot_id: str
    run_id: str | None = None


class PageQuery(APIModel):
    limit: int = Field(default=100, ge=1, le=500)
    offset: int = Field(default=0, ge=0)


class Page(Source, Generic[Row]):
    total: int
    limit: int
    offset: int
    items: list[Row]


class ErrorDetail(APIModel):
    code: str
    message: str


class ErrorResponse(APIModel):
    detail: ErrorDetail


class ArtifactState(APIModel):
    run_id: str | None = None
    ready: bool
    message: str | None = None


class Health(APIModel):
    status: Literal["ready", "degraded"]
    snapshot_id: str | None
    artifacts: dict[str, ArtifactState]


class Liveness(APIModel):
    status: Literal["alive"]


class ProductQuery(PageQuery):
    scope: Literal["catalog", "forecast", "pricing"] = "catalog"
    q: str | None = Field(default=None, min_length=1, max_length=80)
    department: str | None = Field(default=None, min_length=1, max_length=80)


class Product(APIModel):
    product_id: int
    department: str | None
    brand: str | None
    commodity_desc: str | None
    sub_commodity_desc: str | None
    curr_size_of_product: str | None


class SalesQuery(APIModel):
    grain: Literal["day", "week", "period_28d"] = "week"
    start_period: Period | None = None
    end_period: Period | None = None

    @model_validator(mode="after")
    def ordered_periods(self) -> Self:
        if (
            self.start_period is not None
            and self.end_period is not None
            and self.start_period > self.end_period
        ):
            raise ValueError("start_period must be at most end_period")
        return self


class SalesKPI(APIModel):
    grain: Literal["all", "day", "week", "period_28d"]
    period: int
    first_day: int
    last_day: int
    days_observed: int
    complete: bool
    sales_revenue_cents: int
    customer_paid_cents: int
    regular_shelf_cents: int
    retailer_discount_cents: int
    coupon_discount_cents: int
    sales_quantity: int
    lines: int
    baskets: int
    active_households: int
    repeat_households: int
    average_order_value_cents: float | None
    average_basket_size: float | None
    repeat_purchase_rate: float | None
    discount_rate: float | None
    purchase_frequency: float | None
    sales_growth: float | None


class Category(APIModel):
    department: str | None
    commodity_desc: str | None
    sales_revenue_cents: int
    sales_quantity: int


class Overview(Source):
    overall: SalesKPI
    top_categories: list[Category]
    products_in_catalog: int
    products_with_observed_sales_lines: int


class Sales(Source):
    grain: Literal["day", "week", "period_28d"]
    items: list[SalesKPI]


class ForecastHistory(APIModel):
    week_no: int
    sales_quantity: float | None


class ForecastPoint(APIModel):
    origin_week: int
    target_week: int
    horizon: int
    model: str
    prediction: float
    is_selected_model: bool
    seasonal_used_fallback: bool


class ForecastMetric(APIModel):
    split: str
    model: str
    expected_rows: int
    scored_rows: int
    mae: float | None
    rmse: float | None
    wape: float | None
    mase: float | None
    bias: float | None = None


class ForecastInterval(APIModel):
    target_week: int
    horizon: int
    p10: float
    p50: float
    p90: float


class Forecast(Source):
    product_id: int
    target: str
    selected_model: str
    history: list[ForecastHistory]
    forecasts: list[ForecastPoint]
    metrics: list[ForecastMetric]
    intervals: list[ForecastInterval]
    interval_method: str | None


class WeeklyPrice(APIModel):
    week_no: int
    sales_quantity: float
    sales_revenue_cents: int
    store_weeks: int
    retailer_price: float | None
    customer_price: float | None
    shelf_price: float | None
    discount_rate: float | None
    shelf_price_index: float | None


class ElasticityEstimate(APIModel):
    model: str
    segment: str
    status: str
    observations: int
    stores: int
    coefficient: float | None
    ci_low: float | None
    ci_high: float | None
    p_value: float | None
    q_value: float | None


class ElasticityProfile(APIModel):
    product_id: int
    scenario_eligible: bool
    reasons: list[str]
    elasticity: float | None
    ci_low: float | None
    ci_high: float | None
    support_low: float | None
    support_high: float | None
    reference_price: float | None
    reference_quantity: float | None


class PromotionSummary(APIModel):
    promotion_state: str
    sales_quantity: float
    sales_revenue_cents: int
    store_weeks: int
    retailer_price: float | None
    customer_price: float | None
    shelf_price: float | None
    discount_rate: float | None


class Pricing(Source):
    product_id: int
    price_basis: str
    profile: ElasticityProfile | None
    prices: list[WeeklyPrice]
    estimates: list[ElasticityEstimate]
    promotions: list[PromotionSummary]


class PriceRequest(APIModel):
    model_config = ConfigDict(extra="forbid")

    product_id: EntityId
    current_price: Decimal = Field(gt=0)
    minimum_price: Decimal = Field(gt=0)
    maximum_price: Decimal = Field(gt=0)
    unit_cost: Decimal = Field(ge=0, description="Hypothetical cost per unit.")
    objective: Objective = "gross_profit"
    maximum_change: Decimal = Field(
        ge=0,
        le=1,
        description="Fraction, for example 0.15 for 15%.",
    )
    minimum_margin: Decimal = Field(
        ge=0,
        lt=1,
        description="Fraction, for example 0.20 for 20%.",
    )

    @model_validator(mode="after")
    def valid_scenario(self) -> Self:
        self.scenario()
        return self

    def scenario(self) -> ScenarioRequest:
        return ScenarioRequest(**self.model_dump())


class ScenarioEconomics(APIModel):
    price: float
    expected_quantity: float
    expected_revenue: float
    expected_gross_profit: float
    gross_margin: float
    quantity_sensitivity_low: float
    quantity_sensitivity_high: float
    revenue_sensitivity_low: float
    revenue_sensitivity_high: float
    gross_profit_sensitivity_low: float
    gross_profit_sensitivity_high: float


class ScenarioReference(APIModel):
    reference_price: float
    reference_quantity: float
    elasticity: float
    ci_low: float
    ci_high: float


class PriceResult(Source):
    product_id: int
    kind: Literal["observational_price_scenario"]
    price_basis: str
    quantity_period: str
    hypothetical_unit_cost: float
    objective: Objective
    status: Literal["no_candidate", "scenario_candidate"]
    reasons: list[str]
    candidate: ScenarioEconomics | None
    grid: list[ScenarioEconomics]
    central_observed_price_support: tuple[float, float] | None = None
    feasible_price_bounds: tuple[float, float] | None = None
    reference: ScenarioReference | None = None
    current: ScenarioEconomics | None = None
    grid_step_cents: int | None = None


class SegmentProfile(APIModel):
    households: int
    population_share: float
    median_recency_days: float
    median_frequency: float
    median_monetary_cents: float
    median_basket_cents: float
    median_diversity: float
    mean_discounted_basket_share: float


class RFMProfile(SegmentProfile):
    rfm_segment: str
    commercial_test: str


class ClusterProfile(SegmentProfile):
    kmeans_cluster: int


class Segments(Source):
    cutoff_day: int
    rfm: list[RFMProfile]
    kmeans: list[ClusterProfile]


class CustomerQuery(PageQuery):
    segment: str | None = Field(default=None, min_length=1, max_length=60)


class CustomerScore(APIModel):
    household_key: int
    rfm_segment: str


class ChurnScore(CustomerScore):
    inactivity_risk: float
    predicted_inactive: bool


class ValueScore(CustomerScore):
    predicted_revenue_usd: float


class ChurnMetric(APIModel):
    model: str
    split: str
    rows: int
    observed_inactive: int
    threshold: float
    precision: float
    recall: float
    f1: float
    average_precision: float
    pr_auc_trapezoid: float
    roc_auc: float | None
    brier_calibrated: float
    mean_predicted_risk: float
    observed_rate: float
    tn: int
    fp: int
    fn: int
    tp: int


class RevenueMetric(APIModel):
    model: str
    split: str
    rows: int
    mae_usd: float
    rmse_usd: float
    wape: float | None
    bias_usd: float
    total_actual_usd: float
    total_predicted_usd: float


class CustomerPage(Page[Row], Generic[Row]):
    cutoff_day: int
    horizon_days: int
    selected_model: str
    household_rows_exposed: bool


class Churn(CustomerPage[ChurnScore]):
    flagged_households: int
    mean_inactivity_risk: float | None
    metrics: list[ChurnMetric]


class CustomerValue(CustomerPage[ValueScore]):
    total_predicted_revenue_usd: float
    mean_predicted_revenue_usd: float | None
    metrics: list[RevenueMetric]


class PeriodActivity(APIModel):
    period: int
    start_day: int
    end_day: int
    observed_days: int
    complete: bool
    active_households: int
    repeat_households: int
    baskets: int
    revenue_cents: int
    purchase_frequency: float | None
    repeat_purchase_rate: float | None


class CohortPeriod(PeriodActivity):
    cohort_period: int
    cohort_households: int
    age_period: int
    retention_rate: float | None


class CohortRepeat(APIModel):
    cohort_period: int
    cohort_households: int
    eligible_households: int
    repeat_households: int
    repeat_within_28d_rate: float | None


class Cohorts(Source):
    retention: list[CohortPeriod]
    activity: list[PeriodActivity]
    repeat_within_28d: list[CohortRepeat]


class BasketRuleQuery(PageQuery):
    product_id: EntityId | None = None
    min_lift: float = Field(default=1, ge=1)


class BasketRule(APIModel):
    antecedent_product_id: int
    consequent_product_id: int
    antecedent_commodity_desc: str | None
    antecedent_sub_commodity_desc: str | None
    consequent_commodity_desc: str | None
    consequent_sub_commodity_desc: str | None
    antecedent_baskets: int
    consequent_baskets: int
    pair_baskets: int
    support: float
    confidence: float
    lift: float
    recommendation_rank: int


class CampaignSummary(APIModel):
    campaign: int
    campaign_type: str
    start_day: int
    end_day: int
    assigned_households: int
    other_campaign_households: int
    catalog_codes: int
    observed_redemptions: int
    observed_redeemers: int
    observed_redeemer_share: float | None
    during_complete: bool
    paired_comparison_complete: bool


class CampaignWindow(APIModel):
    campaign: int
    phase: Literal["before", "during", "after"]
    prior_activity: str
    start_day: int
    end_day: int
    observed_days: int
    complete: bool
    assigned_households: int
    active_households: int
    repeat_households: int
    baskets: int
    revenue_cents: int
    retailer_discount_cents: int
    coupon_discount_cents: int
    discounted_baskets: int
    discounted_basket_share: float | None
    revenue_usd_per_household_day: float | None
    repeat_household_rate: float | None
    return_rate_among_prior_buyers: float | None
    observed_redeemer_households: int | None


class CampaignChange(APIModel):
    campaign: int
    metric: str
    households: int
    mean_change: float
    lower_95: float
    upper_95: float


class Campaigns(Source):
    campaigns: list[CampaignSummary]
    windows: list[CampaignWindow]
    paired_changes: list[CampaignChange]
