"""Provide interpretable RFM segments and a complementary K-means analysis."""

import numpy as np
import pandas as pd
from sklearn.cluster import KMeans
from sklearn.metrics import silhouette_score
from sklearn.preprocessing import StandardScaler

from retail_intelligence.customers.households import RFM_FEATURES

SEGMENT_ACTIONS = {
    "Champions": "Test early access or recognition with a randomized comparison.",
    "At risk": "Test a low-cost win-back message and measure incremental repeat purchases.",
    "Recent low frequency": "Test a second-purchase reminder with relevant categories.",
    "Loyal": "Test relevant cross-sell and measure repeat-basket value.",
    "Low activity": "Compare a low-contact approach with a limited reactivation test.",
    "Regular": "Test category suggestions and monitor changes in repeat frequency.",
}


def rfm_segments(observations: pd.DataFrame) -> pd.DataFrame:
    """Quintile scores use averaged ranks, so ties receive the same score."""
    result = observations.copy()
    for label, feature, ascending in (
        ("r", "recency_days", False),
        ("f", "frequency", True),
        ("m", "monetary_cents", True),
    ):
        percentile = result[feature].rank(
            method="average", pct=True, ascending=ascending
        )
        result[f"{label}_score"] = np.ceil(5 * percentile).clip(1, 5).astype("int8")
    r, f, m = result["r_score"], result["f_score"], result["m_score"]
    result["rfm_segment"] = np.select(
        [
            r.ge(4) & f.ge(4) & m.ge(4),
            r.le(2) & f.ge(3),
            r.ge(4) & f.le(2),
            f.ge(4),
            r.le(2) & f.le(2),
        ],
        ["Champions", "At risk", "Recent low frequency", "Loyal", "Low activity"],
        default="Regular",
    )
    return result


def segment_profiles(segmented: pd.DataFrame, label: str) -> pd.DataFrame:
    profiles = (
        segmented.groupby(label, observed=True)
        .agg(
            households=("household_key", "size"),
            median_recency_days=("recency_days", "median"),
            median_frequency=("frequency", "median"),
            median_monetary_cents=("monetary_cents", "median"),
            median_basket_cents=("average_basket_cents", "median"),
            median_diversity=("product_diversity", "median"),
            mean_discounted_basket_share=("discounted_basket_share", "mean"),
        )
        .reset_index()
    )
    profiles["population_share"] = profiles["households"] / len(segmented)
    if label == "rfm_segment":
        profiles["commercial_test"] = profiles[label].map(SEGMENT_ACTIONS)
    return profiles.sort_values("households", ascending=False).reset_index(drop=True)


def kmeans_segments(
    segmented: pd.DataFrame, seed: int
) -> tuple[pd.DataFrame, pd.DataFrame, dict]:
    data = segmented[RFM_FEATURES].astype(float)
    logged = [column for column in RFM_FEATURES if column != "discounted_basket_share"]
    data[logged] = np.log1p(data[logged])
    scaler = StandardScaler()
    scaled = scaler.fit_transform(data)
    max_k = min(6, len(segmented) - 1, len(data.drop_duplicates()))
    if max_k < 2:
        raise ValueError("K-means needs multiple distinct household observations")
    candidates = []
    models = {}
    for k in range(2, max_k + 1):
        model = KMeans(n_clusters=k, n_init=20, random_state=seed).fit(scaled)
        distinct = len(np.unique(model.labels_))
        if distinct != k:
            continue
        candidates.append(
            {
                "k": k,
                "inertia": float(model.inertia_),
                "silhouette": float(silhouette_score(scaled, model.labels_)),
            }
        )
        models[k] = model
    if not candidates:
        raise ValueError("K-means could not form at least two distinct clusters")
    diagnostics = pd.DataFrame(candidates)
    selected_k = int(
        diagnostics.sort_values(["silhouette", "k"], ascending=[False, True]).iloc[0][
            "k"
        ]
    )
    model = models[selected_k]
    monetary_order = (
        segmented.assign(label=model.labels_)
        .groupby("label")["monetary_cents"]
        .median()
        .sort_values(ascending=False, kind="stable")
        .index
    )
    label_map = {int(label): rank for rank, label in enumerate(monetary_order, start=1)}
    result = segmented.assign(
        kmeans_cluster=pd.Series(model.labels_, index=segmented.index)
        .map(label_map)
        .astype(int)
    )
    return (
        result,
        diagnostics,
        {
            "model": model,
            "scaler": scaler,
            "logged_features": logged,
            "cluster_labels": label_map,
            "selected_k": selected_k,
        },
    )
