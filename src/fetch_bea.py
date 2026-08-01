"""Fetch and cache BEA Regional API data used by the K-shaped consumer analysis.

Pulls two tables:
  - SAPCE1: Personal consumption expenditures (PCE) by state, by category.
    NOTE: CLAUDE.md/README originally spec'd table "SAEXP" for this purpose,
    but BEA has since deprecated SAEXP. SAPCE1 ("Personal consumption
    expenditures (PCE) by major type of product") is the current replacement
    and exposes the state-by-category detail we need (confirmed via
    GetParameterValuesFiltered against the live API).
  - SAINC1: Per-capita personal income by state, used downstream to bucket
    states into income terciles.

Raw API responses are cached as JSON in data/raw/ so repeated runs don't
re-hit the API. Parsed, tidy CSVs are also written to data/raw/ for
transform.py to consume.
"""

from __future__ import annotations

import datetime
import json
import os
import time
from pathlib import Path

import pandas as pd
import requests

BEA_BASE_URL = "https://apps.bea.gov/api/data"
RAW_DIR = Path(__file__).resolve().parent.parent / "data" / "raw"

# SAPCE1 line codes selected as a clean, non-overlapping set of leaf-level
# categories (i.e. not subtotals like "Goods" or "Services") that split
# cleanly into discretionary vs. necessity spending, per the project's
# research question.
PCE_CATEGORY_LINE_CODES: dict[str, tuple[str, bool]] = {
    # line code: (label, is_discretionary)
    "1": ("Total PCE", None),  # overall total, not used in the category split
    "9": ("Food (off-premises)", False),
    "11": ("Gasoline and other energy goods", False),
    "15": ("Housing and utilities", False),
    "16": ("Health care", False),
    "4": ("Motor vehicles and parts", True),
    "6": ("Recreational goods and vehicles", True),
    "18": ("Recreation services", True),
    "19": ("Food services and accommodations", True),
}

# SAINC1 line code 3 = per-capita personal income.
INCOME_LINE_CODE = "3"


def _default_year_range(n_years: int = 6) -> str:
    """Build an explicit comma-separated year list covering the most recent
    `n_years`, padded one year into the future.

    BEA's `Year=LASTn` shorthand intermittently throws an internal API error
    (APIErrorCode 98) against the SAPCE1 table, confirmed by direct testing —
    LAST1 through LAST4, LAST6, and LAST7 all failed while LAST5 succeeded.
    An explicit year list doesn't hit that bug: BEA silently omits any
    requested years it has no data for (e.g. not-yet-published future years)
    rather than erroring, so padding one year past "now" safely captures
    whatever the latest published year turns out to be.
    """
    current_year = datetime.date.today().year
    years = range(current_year - n_years, current_year + 1)
    return ",".join(str(y) for y in years)


DEFAULT_YEAR_RANGE = _default_year_range()

_MAX_RETRIES = 3
_RETRY_BACKOFF_SECONDS = 2.0


class BeaApiError(RuntimeError):
    """Raised when the BEA API returns an error payload or malformed data."""


def _get_bea_user_id() -> str:
    user_id = os.environ.get("BEA_API_KEY")
    if not user_id:
        raise BeaApiError(
            "BEA_API_KEY environment variable is not set. Register for a free "
            "UserID at https://apps.bea.gov/api/signup/index.cfm, then set "
            "BEA_API_KEY in your .env file (see .env.example)."
        )
    return user_id


def _cache_path(name: str) -> Path:
    RAW_DIR.mkdir(parents=True, exist_ok=True)
    return RAW_DIR / name


def _bea_get(params: dict[str, str]) -> dict:
    """Issue a BEA API GET request with retries, raising BeaApiError on failure."""
    query = {**params, "UserID": _get_bea_user_id(), "ResultFormat": "JSON"}

    last_error: Exception | None = None
    for attempt in range(1, _MAX_RETRIES + 1):
        try:
            response = requests.get(BEA_BASE_URL, params=query, timeout=30)
            response.raise_for_status()
            payload = response.json()
        except (requests.RequestException, json.JSONDecodeError) as exc:
            last_error = exc
            if attempt < _MAX_RETRIES:
                time.sleep(_RETRY_BACKOFF_SECONDS * attempt)
                continue
            raise BeaApiError(
                f"BEA API request failed after {_MAX_RETRIES} attempts: {exc}"
            ) from exc

        results = payload.get("BEAAPI", {})
        if "Error" in results:
            error = results["Error"]
            raise BeaApiError(
                f"BEA API error {error.get('APIErrorCode')}: "
                f"{error.get('APIErrorDescription')} "
                f"{error.get('ErrorDetail', {}).get('Description', '')}".strip()
            )
        return results

    # Unreachable, but keeps type checkers happy.
    raise BeaApiError(f"BEA API request failed: {last_error}")


def _fetch_cached(cache_name: str, params: dict[str, str]) -> dict:
    """Return cached JSON for `params` if present on disk, else fetch and cache it."""
    path = _cache_path(cache_name)
    if path.exists():
        return json.loads(path.read_text())

    results = _bea_get(params)
    path.write_text(json.dumps(results, indent=2))
    return results


def _is_state_geofips(geofips: str) -> bool:
    """True for the 50 states + DC; excludes the US total ('00000') and BEA
    multi-state regions (GeoFips >= '90000')."""
    return geofips != "00000" and geofips < "90000"


def _parse_data_rows(results: dict, cache_name: str) -> pd.DataFrame:
    data = results.get("Results", {}).get("Data")
    if not data:
        raise BeaApiError(f"No data returned for {cache_name}; response: {results}")

    rows = []
    for record in data:
        if not _is_state_geofips(record["GeoFips"]):
            continue
        value_raw = record["DataValue"]
        try:
            value = float(value_raw.replace(",", ""))
        except (ValueError, AttributeError):
            # BEA marks suppressed/unavailable cells as e.g. "(NA)" or "(D)".
            print(
                f"WARNING: non-numeric DataValue '{value_raw}' for "
                f"{record['GeoName']} {record['TimePeriod']} in {cache_name}; "
                "recording as missing (NaN)."
            )
            value = float("nan")
        rows.append(
            {
                "geo_fips": record["GeoFips"],
                # BEA inconsistently suffixes some state names with a
                # footnote marker (e.g. "Alaska *" in SAINC1 vs. "Alaska" in
                # SAPCE1) — strip it so state names match across tables.
                "state": record["GeoName"].rstrip("*").strip(),
                "year": int(record["TimePeriod"]),
                "value": value,
                "unit": record.get("CL_UNIT", ""),
                "unit_mult": int(record.get("UNIT_MULT", 0)),
            }
        )
    return pd.DataFrame(rows)


def fetch_pce_by_state(years: str = DEFAULT_YEAR_RANGE) -> pd.DataFrame:
    """Pull SAPCE1 (PCE by state, by category) for the configured category
    line codes and return a tidy long-format DataFrame with columns:
    geo_fips, state, year, category, is_discretionary, value_usd.

    `value_usd` is the nominal dollar value (BEA reports in millions of
    dollars; UNIT_MULT is applied to convert to raw dollars).
    """
    frames = []
    for line_code, (label, is_discretionary) in PCE_CATEGORY_LINE_CODES.items():
        years_key = years.replace(",", "-")
        cache_name = f"bea_sapce1_linecode{line_code}_{years_key}.json"
        params = {
            "method": "GetData",
            "datasetname": "Regional",
            "TableName": "SAPCE1",
            "LineCode": line_code,
            "GeoFips": "STATE",
            "Year": years,
        }
        results = _fetch_cached(cache_name, params)
        df = _parse_data_rows(results, cache_name)
        df["category"] = label
        df["is_discretionary"] = is_discretionary
        # Convert from "millions of dollars" (UNIT_MULT=6) to raw dollars.
        df["value_usd"] = df["value"] * (10 ** df["unit_mult"])
        frames.append(df)

    combined = pd.concat(frames, ignore_index=True)
    combined = combined[
        ["geo_fips", "state", "year", "category", "is_discretionary", "value_usd"]
    ]
    return combined


def fetch_per_capita_income(years: str = DEFAULT_YEAR_RANGE) -> pd.DataFrame:
    """Pull SAINC1 (per-capita personal income by state) and return a tidy
    DataFrame with columns: geo_fips, state, year, per_capita_income_usd.
    """
    cache_name = f"bea_sainc1_linecode3_{years.replace(',', '-')}.json"
    params = {
        "method": "GetData",
        "datasetname": "Regional",
        "TableName": "SAINC1",
        "LineCode": INCOME_LINE_CODE,
        "GeoFips": "STATE",
        "Year": years,
    }
    results = _fetch_cached(cache_name, params)
    df = _parse_data_rows(results, cache_name)
    df = df.rename(columns={"value": "per_capita_income_usd"})
    return df[["geo_fips", "state", "year", "per_capita_income_usd"]]


def fetch_all(years: str = DEFAULT_YEAR_RANGE) -> tuple[pd.DataFrame, pd.DataFrame]:
    """Fetch both BEA datasets and return (pce_df, income_df)."""
    pce_df = fetch_pce_by_state(years)
    income_df = fetch_per_capita_income(years)
    return pce_df, income_df


if __name__ == "__main__":
    pce_df, income_df = fetch_all()

    RAW_DIR.mkdir(parents=True, exist_ok=True)
    pce_path = RAW_DIR / "bea_pce_by_state.csv"
    income_path = RAW_DIR / "bea_income_by_state.csv"
    pce_df.to_csv(pce_path, index=False)
    income_df.to_csv(income_path, index=False)

    print(f"Fetched {len(pce_df)} PCE rows across {pce_df['state'].nunique()} states "
          f"and {pce_df['year'].nunique()} years -> {pce_path}")
    print(f"Fetched {len(income_df)} income rows across {income_df['state'].nunique()} "
          f"states and {income_df['year'].nunique()} years -> {income_path}")
