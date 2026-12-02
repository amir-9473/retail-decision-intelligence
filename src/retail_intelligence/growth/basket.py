"""Mine directional cross-sell candidates with length-two Apriori."""

from collections import Counter
from itertools import combinations

import pandas as pd

from retail_intelligence.forecasting.panel import (
    EXCLUDED_COMMODITIES,
    EXCLUDED_DEPARTMENTS,
)

RULE_DTYPES = {
    "antecedent_product_id": "int64",
    "consequent_product_id": "int64",
    "antecedent_baskets": "int64",
    "consequent_baskets": "int64",
    "pair_baskets": "int64",
    "support": "float64",
    "confidence": "float64",
    "lift": "float64",
}


def basket_rules(
    items: pd.DataFrame,
    catalog: pd.DataFrame,
    basket_count: int,
    *,
    max_products: int,
    min_support: float,
    min_confidence: float,
    min_lift: float,
) -> tuple[pd.DataFrame, pd.DataFrame]:
    """Prune infrequent singletons before counting pairs present in each receipt."""
    merchandise = catalog.loc[
        catalog["department"].notna()
        & ~catalog["department"].isin(EXCLUDED_DEPARTMENTS)
        & catalog["commodity_desc"].notna()
        & ~catalog["commodity_desc"].isin(EXCLUDED_COMMODITIES)
    ]
    observations = items.loc[
        items["product_id"].isin(merchandise["product_id"]), ["basket_id", "product_id"]
    ].drop_duplicates()
    counts = observations.groupby("product_id").size().rename("baskets").reset_index()
    counts["support"] = counts["baskets"] / basket_count
    selected = (
        counts.loc[counts["support"].ge(min_support)]
        .sort_values(["baskets", "product_id"], ascending=[False, True])
        .head(max_products)
        .merge(merchandise, on="product_id", validate="one_to_one")
    )
    trimmed = observations.loc[observations["product_id"].isin(selected["product_id"])]
    pairs: Counter[tuple[int, int]] = Counter()
    for _, products in trimmed.groupby("basket_id", sort=False)["product_id"]:
        pairs.update(combinations(sorted(products), 2))
    singles = selected.set_index("product_id")["baskets"].to_dict()
    rows = []
    for (left, right), count in pairs.items():
        support = count / basket_count
        if support < min_support:
            continue
        lift = count * basket_count / (singles[left] * singles[right])
        if lift < min_lift:
            continue
        for antecedent, consequent in ((left, right), (right, left)):
            confidence = count / singles[antecedent]
            if confidence >= min_confidence:
                rows.append(
                    {
                        "antecedent_product_id": antecedent,
                        "consequent_product_id": consequent,
                        "antecedent_baskets": singles[antecedent],
                        "consequent_baskets": singles[consequent],
                        "pair_baskets": count,
                        "support": support,
                        "confidence": confidence,
                        "lift": lift,
                    }
                )
    rules = pd.DataFrame(rows, columns=list(RULE_DTYPES)).astype(RULE_DTYPES)
    for role in ("antecedent", "consequent"):
        rules = rules.merge(
            merchandise.add_prefix(f"{role}_"),
            on=f"{role}_product_id",
            validate="many_to_one",
        )
    rules = rules.sort_values(
        [
            "lift",
            "confidence",
            "pair_baskets",
            "antecedent_product_id",
            "consequent_product_id",
        ],
        ascending=[False, False, False, True, True],
    ).reset_index(drop=True)
    recommendations = rules.sort_values(
        ["antecedent_product_id", "confidence", "lift", "consequent_product_id"],
        ascending=[True, False, False, True],
    )
    rules["recommendation_rank"] = (
        recommendations.groupby("antecedent_product_id").cumcount() + 1
    )
    return selected, rules
