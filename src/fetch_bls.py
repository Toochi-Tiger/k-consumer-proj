"""Fetch and cache regional CPI-U data from the BLS Public Data API.

Used to deflate nominal state-level PCE (from fetch_bea.py) into real,
inflation-adjusted terms. BEA's Regional tables don't align to Census
regions, so we deflate at the Census-region level (Northeast, Midwest,
South, West) — the finest regional CPI breakdown BLS publishes for CPI-U —
and map each state to its Census region.
"""

from __future__ import annotations

import json
import os
import time
from pathlib import Path

import pandas as pd
import requests

BLS_BASE_URL = "https://api.bls.gov/publicAPI/v2/timeseries/data/"
RAW_DIR = Path(__file__).resolve().parent.parent / "data" / "raw"

# CPI-U, not seasonally adjusted, all items, by Census region.
REGION_SERIES_IDS: dict[str, str] = {
    "Northeast": "CUUR0100SA0",
    "Midwest": "CUUR0200SA0",
    "South": "CUUR0300SA0",
    "West": "CUUR0400SA0",
}

# Standard US Census Bureau region assignment for the 50 states + DC.
STATE_TO_CENSUS_REGION: dict[str, str] = {
    # Northeast
    "Connecticut": "Northeast", "Maine": "Northeast", "Massachusetts": "Northeast",
    "New Hampshire": "Northeast", "Rhode Island": "Northeast", "Vermont": "Northeast",
    "New Jersey": "Northeast", "New York": "Northeast", "Pennsylvania": "Northeast",
    # Midwest
    "Illinois": "Midwest", "Indiana": "Midwest", "Michigan": "Midwest",
    "Ohio": "Midwest", "Wisconsin": "Midwest", "Iowa": "Midwest",
    "Kansas": "Midwest", "Minnesota": "Midwest", "Missouri": "Midwest",
    "Nebraska": "Midwest", "North Dakota": "Midwest", "South Dakota": "Midwest",
    # South
    "Delaware": "South", "Florida": "South", "Georgia": "South",
    "Maryland": "South", "North Carolina": "South", "South Carolina": "South",
    "Virginia": "South", "District of Columbia": "South", "West Virginia": "South",
    "Alabama": "South", "Kentucky": "South", "Mississippi": "South",
    "Tennessee": "South", "Arkansas": "South", "Louisiana": "South",
    "Oklahoma": "South", "Texas": "South",
    # West
    "Arizona": "West", "Colorado": "West", "Idaho": "West", "Montana": "West",
    "Nevada": "West", "New Mexico": "West", "Utah": "West", "Wyoming": "West",
    "Alaska": "West", "California": "West", "Hawaii": "West", "Oregon": "West",
    "Washington": "West",
}

_MAX_RETRIES = 3
_RETRY_BACKOFF_SECONDS = 2.0


class BlsApiError(RuntimeError):
    """Raised when the BLS API returns an error status or malformed data."""


def get_state_region(state: str) -> str:
    """Map a state name to its Census region. Raises KeyError with a clear
    message if the state isn't recognized (e.g. a typo or a non-state geo)."""
    try:
        return STATE_TO_CENSUS_REGION[state]
    except KeyError as exc:
        raise KeyError(
            f"No Census region mapping for state '{state}'. Expected one of "
            f"the 50 states or DC."
        ) from exc


def _cache_path(name: str) -> Path:
    RAW_DIR.mkdir(parents=True, exist_ok=True)
    return RAW_DIR / name


def _bls_post(payload: dict) -> dict:
    last_error: Exception | None = None
    for attempt in range(1, _MAX_RETRIES + 1):
        try:
            response = requests.post(BLS_BASE_URL, json=payload, timeout=30)
            response.raise_for_status()
            data = response.json()
        except (requests.RequestException, json.JSONDecodeError) as exc:
            last_error = exc
            if attempt < _MAX_RETRIES:
                time.sleep(_RETRY_BACKOFF_SECONDS * attempt)
                continue
            raise BlsApiError(
                f"BLS API request failed after {_MAX_RETRIES} attempts: {exc}"
            ) from exc

        if data.get("status") != "REQUEST_SUCCEEDED":
            raise BlsApiError(
                f"BLS API returned status={data.get('status')}: "
                f"{data.get('message')}"
            )
        return data

    raise BlsApiError(f"BLS API request failed: {last_error}")


def fetch_regional_cpi(start_year: int, end_year: int) -> pd.DataFrame:
    """Pull annual-average CPI-U for all four Census regions between
    start_year and end_year (inclusive). Returns a tidy DataFrame with
    columns: region, year, cpi.

    Caches the raw API response to data/raw/ keyed by the requested year
    range so repeated runs with the same range don't refetch.
    """
    cache_name = f"bls_regional_cpi_{start_year}_{end_year}.json"
    path = _cache_path(cache_name)

    if path.exists():
        data = json.loads(path.read_text())
    else:
        payload = {
            "seriesid": list(REGION_SERIES_IDS.values()),
            "startyear": str(start_year),
            "endyear": str(end_year),
            "annualaverage": True,
        }
        api_key = os.environ.get("BLS_API_KEY")
        if api_key:
            payload["registrationkey"] = api_key
        else:
            print(
                "NOTE: BLS_API_KEY not set — proceeding with unauthenticated "
                "BLS requests, which are subject to a lower daily rate limit. "
                "Register a free key at https://data.bls.gov/registrationEngine/ "
                "and set BLS_API_KEY in .env for higher limits."
            )

        data = _bls_post(payload)
        path.write_text(json.dumps(data, indent=2))

    series_id_to_region = {v: k for k, v in REGION_SERIES_IDS.items()}

    rows = []
    for series in data["Results"]["series"]:
        region = series_id_to_region.get(series["seriesID"])
        if region is None:
            continue
        for record in series["data"]:
            if record["period"] != "M13":  # M13 = BLS annual-average period
                continue
            try:
                cpi = float(record["value"])
            except (ValueError, TypeError):
                print(
                    f"WARNING: non-numeric CPI value '{record['value']}' for "
                    f"{region} {record['year']}; recording as missing (NaN)."
                )
                cpi = float("nan")
            rows.append({"region": region, "year": int(record["year"]), "cpi": cpi})

    df = pd.DataFrame(rows).sort_values(["region", "year"]).reset_index(drop=True)
    if df.empty:
        raise BlsApiError(
            f"No annual CPI data parsed for {start_year}-{end_year}; check the "
            "cached/raw response in data/raw/."
        )
    return df


if __name__ == "__main__":
    import datetime

    current_year = datetime.date.today().year
    # Default to the most recent 6 full years available; BLS annual data for
    # the current year won't be finalized, so anchor on last year.
    end_year = current_year - 1
    start_year = end_year - 5

    cpi_df = fetch_regional_cpi(start_year, end_year)
    RAW_DIR.mkdir(parents=True, exist_ok=True)
    out_path = RAW_DIR / "bls_regional_cpi.csv"
    cpi_df.to_csv(out_path, index=False)
    print(
        f"Fetched {len(cpi_df)} region-year CPI rows for {start_year}-{end_year} "
        f"-> {out_path}"
    )
