"""Growth calculations and the K-shaped divergence test.

Null hypothesis (H0): the trend in cumulative real PCE growth over the panel
period is the same for the top-income and bottom-income terciles — i.e. no
K-shaped divergence. We test this with a difference-in-trend test: fit a
linear trend (cumulative real growth index vs. year) separately for the top
and bottom tercile, then test whether the two slopes differ using a
two-sample z-test on the slope estimates (this is the "comparing growth
rate confidence intervals" approach named in the project spec — deliberately
simple, no need for anything fancier than independent OLS trends).
"""

from __future__ import annotations

from dataclasses import dataclass

import numpy as np
import pandas as pd
from scipy import stats

TOP_TERCILE = "High income"
BOTTOM_TERCILE = "Low income"


def aggregate_real_spending(
    panel: pd.DataFrame, category: str | None = None
) -> pd.DataFrame:
    """Sum real spending across states within each tercile-year, optionally
    restricted to a single category. Returns columns: tercile, year, real_usd.
    """
    df = panel if category is None else panel.loc[panel["category"] == category]
    return (
        df.groupby(["tercile", "year"], observed=True)["real_usd"]
        .sum()
        .reset_index()
    )


def add_cumulative_growth_index(agg_df: pd.DataFrame) -> pd.DataFrame:
    """Add a `cum_growth_index` column: real spending indexed to 100 in each
    tercile's earliest year, so trajectories are comparable regardless of
    each tercile's absolute spending level.
    """
    df = agg_df.sort_values(["tercile", "year"]).copy()
    base = df.groupby("tercile", observed=True)["real_usd"].transform("first")
    df["cum_growth_index"] = 100 * df["real_usd"] / base
    return df


def add_yoy_growth(agg_df: pd.DataFrame) -> pd.DataFrame:
    """Add a `yoy_growth_pct` column: year-over-year percent change in real
    spending within each tercile.
    """
    df = agg_df.sort_values(["tercile", "year"]).copy()
    df["yoy_growth_pct"] = df.groupby("tercile", observed=True)["real_usd"].pct_change() * 100
    return df


@dataclass
class DivergenceTestResult:
    top_slope: float
    top_slope_se: float
    bottom_slope: float
    bottom_slope_se: float
    slope_diff: float
    z_stat: float
    p_value: float
    alpha: float = 0.05

    @property
    def diverges(self) -> bool:
        return self.p_value < self.alpha

    def summary(self) -> str:
        direction = "faster" if self.slope_diff > 0 else "slower"
        verdict = (
            f"REJECT H0 (p={self.p_value:.4f} < {self.alpha}): the top tercile's "
            f"cumulative real growth trend is {direction} than the bottom "
            f"tercile's by {abs(self.slope_diff):.2f} index points/year."
            if self.diverges
            else f"FAIL TO REJECT H0 (p={self.p_value:.4f} >= {self.alpha}): no "
            "statistically significant difference in growth trend between "
            "top and bottom income terciles."
        )
        return (
            f"Top tercile trend: {self.top_slope:+.2f} ± {self.top_slope_se:.2f} "
            f"index pts/yr\n"
            f"Bottom tercile trend: {self.bottom_slope:+.2f} ± {self.bottom_slope_se:.2f} "
            f"index pts/yr\n"
            f"{verdict}"
        )


def test_divergence(
    panel: pd.DataFrame,
    category: str | None = None,
    top: str = TOP_TERCILE,
    bottom: str = BOTTOM_TERCILE,
    alpha: float = 0.05,
) -> DivergenceTestResult:
    """Difference-in-trend test comparing cumulative real growth trajectories
    between the `top` and `bottom` income terciles. If `category` is given,
    restricts to that spending category; otherwise uses total real PCE.
    """
    agg = add_cumulative_growth_index(aggregate_real_spending(panel, category))

    top_df = agg.loc[agg["tercile"] == top]
    bottom_df = agg.loc[agg["tercile"] == bottom]

    top_fit = stats.linregress(top_df["year"], top_df["cum_growth_index"])
    bottom_fit = stats.linregress(bottom_df["year"], bottom_df["cum_growth_index"])

    slope_diff = top_fit.slope - bottom_fit.slope
    se_diff = np.sqrt(top_fit.stderr**2 + bottom_fit.stderr**2)
    z_stat = slope_diff / se_diff
    p_value = 2 * (1 - stats.norm.cdf(abs(z_stat)))

    return DivergenceTestResult(
        top_slope=top_fit.slope,
        top_slope_se=top_fit.stderr,
        bottom_slope=bottom_fit.slope,
        bottom_slope_se=bottom_fit.stderr,
        slope_diff=slope_diff,
        z_stat=z_stat,
        p_value=p_value,
        alpha=alpha,
    )


def category_contribution(
    panel: pd.DataFrame, top: str = TOP_TERCILE, bottom: str = BOTTOM_TERCILE
) -> pd.DataFrame:
    """For each spending category, compute cumulative real growth (base-year
    indexed) for the top and bottom terciles over the full panel period, and
    the gap between them. Sorted by absolute gap descending — the categories
    at the top are the biggest drivers of any observed divergence (or, if
    gaps are all small, evidence against a category-level K-shape).
    """
    rows = []
    for category in panel["category"].unique():
        agg = add_cumulative_growth_index(aggregate_real_spending(panel, category))
        last_year = agg["year"].max()

        top_end = agg.loc[
            (agg["tercile"] == top) & (agg["year"] == last_year), "cum_growth_index"
        ]
        bottom_end = agg.loc[
            (agg["tercile"] == bottom) & (agg["year"] == last_year), "cum_growth_index"
        ]
        if top_end.empty or bottom_end.empty:
            continue

        is_discretionary = panel.loc[
            panel["category"] == category, "is_discretionary"
        ].iloc[0]

        rows.append(
            {
                "category": category,
                "is_discretionary": is_discretionary,
                "top_cum_growth_pct": top_end.iloc[0] - 100,
                "bottom_cum_growth_pct": bottom_end.iloc[0] - 100,
                "gap_pct_points": top_end.iloc[0] - bottom_end.iloc[0],
            }
        )

    result = pd.DataFrame(rows).sort_values(
        "gap_pct_points", key=abs, ascending=False
    ).reset_index(drop=True)
    return result


if __name__ == "__main__":
    from pathlib import Path

    panel_path = Path(__file__).resolve().parent.parent / "data" / "processed" / "panel.csv"
    if not panel_path.exists():
        raise FileNotFoundError(
            f"Missing {panel_path}. Run `python src/transform.py` first."
        )
    panel = pd.read_csv(panel_path)

    print("=== Overall divergence test (Total PCE) ===")
    overall_result = test_divergence(panel, category="Total PCE")
    print(overall_result.summary())

    print("\n=== Category contribution to divergence ===")
    print(category_contribution(panel).to_string(index=False))
