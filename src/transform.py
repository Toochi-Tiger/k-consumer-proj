"""Merge BEA + BLS data into one analysis-ready panel.

Three transformations, in order:
  1. Bucket states into income terciles using per-capita income in the
     earliest year of the panel (fixed buckets — a state doesn't hop
     terciles mid-panel, which would make the growth comparison circular).
  2. Map each state to its Census region and deflate nominal PCE into real
     (inflation-adjusted) dollars, indexed to the panel's base year, using
     regional CPI-U.
  3. Join everything into one long-format panel: one row per
     state x year x category.
"""

from __future__ import annotations

from pathlib import Path

import pandas as pd

from fetch_bls import get_state_region

RAW_DIR = Path(__file__).resolve().parent.parent / "data" / "raw"
PROCESSED_DIR = Path(__file__).resolve().parent.parent / "data" / "processed"

N_TERCILES = 3
TERCILE_LABELS = ["Low income", "Middle income", "High income"]


def bucket_states_by_income(income_df: pd.DataFrame) -> pd.DataFrame:
    """Assign each state a fixed income tercile based on its per-capita
    income in the earliest year present in `income_df`.

    Returns a DataFrame with columns: state, base_year, base_per_capita_income,
    tercile.
    """
    base_year = income_df["year"].min()
    base = income_df.loc[income_df["year"] == base_year].copy()

    if base["per_capita_income_usd"].isna().any():
        missing = base.loc[base["per_capita_income_usd"].isna(), "state"].tolist()
        print(
            f"WARNING: missing base-year per-capita income for {missing}; "
            "these states will be dropped from the tercile assignment."
        )
        base = base.dropna(subset=["per_capita_income_usd"])

    base["tercile"] = pd.qcut(
        base["per_capita_income_usd"], q=N_TERCILES, labels=TERCILE_LABELS
    )
    base = base.rename(
        columns={"year": "base_year", "per_capita_income_usd": "base_per_capita_income"}
    )
    return base[["state", "base_year", "base_per_capita_income", "tercile"]]


def deflate_pce(pce_df: pd.DataFrame, cpi_df: pd.DataFrame) -> pd.DataFrame:
    """Add `region`, `nominal_usd`, and `real_usd` columns to `pce_df`.

    Real values are indexed to the earliest year in `pce_df` (i.e.
    real_usd is expressed in base-year dollars): real_t = nominal_t *
    (CPI_base / CPI_t), using each state's Census-region CPI.
    """
    df = pce_df.copy()
    df["region"] = df["state"].map(get_state_region)

    unmapped = df.loc[df["region"].isna(), "state"].unique()
    if len(unmapped) > 0:
        raise ValueError(
            f"Could not map these states to a Census region: {list(unmapped)}. "
            "Check STATE_TO_CENSUS_REGION in fetch_bls.py."
        )

    base_year = df["year"].min()
    base_cpi = (
        cpi_df.loc[cpi_df["year"] == base_year, ["region", "cpi"]]
        .rename(columns={"cpi": "base_cpi"})
    )
    if base_cpi.empty:
        raise ValueError(
            f"No CPI data for base year {base_year}; check the year range "
            "passed to fetch_bls.fetch_regional_cpi()."
        )

    df = df.merge(cpi_df, on=["region", "year"], how="left")
    df = df.merge(base_cpi, on="region", how="left")

    missing_cpi = df["cpi"].isna()
    if missing_cpi.any():
        gaps = df.loc[missing_cpi, ["state", "region", "year"]].drop_duplicates()
        print(f"WARNING: missing CPI for {len(gaps)} state-year rows:\n{gaps}")

    df = df.rename(columns={"value_usd": "nominal_usd"})
    df["real_usd"] = df["nominal_usd"] * (df["base_cpi"] / df["cpi"])
    return df


def build_panel(
    pce_df: pd.DataFrame, income_df: pd.DataFrame, cpi_df: pd.DataFrame
) -> pd.DataFrame:
    """Combine PCE, income-tercile, and CPI data into the final analysis panel."""
    terciles = bucket_states_by_income(income_df)
    deflated = deflate_pce(pce_df, cpi_df)

    panel = deflated.merge(terciles, on="state", how="inner")

    dropped_states = set(deflated["state"]) - set(terciles["state"])
    if dropped_states:
        print(
            f"NOTE: {len(dropped_states)} state(s) dropped from the panel "
            f"(no income-tercile assignment): {sorted(dropped_states)}"
        )

    return panel[
        [
            "state",
            "region",
            "tercile",
            "year",
            "category",
            "is_discretionary",
            "nominal_usd",
            "real_usd",
        ]
    ].sort_values(["state", "category", "year"]).reset_index(drop=True)


def _load_raw() -> tuple[pd.DataFrame, pd.DataFrame, pd.DataFrame]:
    pce_path = RAW_DIR / "bea_pce_by_state.csv"
    income_path = RAW_DIR / "bea_income_by_state.csv"
    cpi_path = RAW_DIR / "bls_regional_cpi.csv"

    for path, script in [
        (pce_path, "fetch_bea.py"),
        (income_path, "fetch_bea.py"),
        (cpi_path, "fetch_bls.py"),
    ]:
        if not path.exists():
            raise FileNotFoundError(
                f"Missing {path}. Run `python src/{script}` first to fetch and "
                "cache the required data."
            )

    pce_df = pd.read_csv(pce_path)
    income_df = pd.read_csv(income_path)
    cpi_df = pd.read_csv(cpi_path)
    return pce_df, income_df, cpi_df


if __name__ == "__main__":
    pce_df, income_df, cpi_df = _load_raw()
    panel = build_panel(pce_df, income_df, cpi_df)

    PROCESSED_DIR.mkdir(parents=True, exist_ok=True)
    out_path = PROCESSED_DIR / "panel.csv"
    panel.to_csv(out_path, index=False)
    print(f"Built panel with {len(panel)} rows -> {out_path}")
    print(panel.groupby("tercile", observed=True)["state"].nunique())
