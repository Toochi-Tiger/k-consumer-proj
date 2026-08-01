# The K-Shaped Consumer: Does Real Spending Growth Actually Diverge by Income?

**Finding, in one sentence:** Public government data does not support the
K-shaped narrative — real consumer spending growth in high-income states was
statistically indistinguishable from low-income states between 2020 and 2024,
and the one category where the difference *was* statistically significant
(housing and utilities) ran in the opposite direction, with low-income states'
real housing spending growing faster.

![Category-level growth gap between high- and low-income states](summary_chart.png)

## Hypothesis

The "K-shaped economy" narrative, widely repeated in 2026 financial media and
Fed commentary, claims high-income consumers are pulling away from
low-income consumers in spending growth. Several sources (notably the
Minneapolis Fed) have pointed out that this narrative leans heavily on
anecdote and proprietary, non-transparent data sources — Moody's Analytics
card-spending data, Bank of America Institute account data — that outside
researchers can't audit. This project re-tests the same basic claim using
free, public, methodologically transparent BEA and BLS data instead.

**Null hypothesis (H0):** the trend in cumulative real spending growth is the
same for high-income and low-income states — no K-shaped divergence.

## Method

- **Spending data:** BEA Regional API, table `SAPCE1` — personal consumption
  expenditures by state, by category, 2020–2024. (The original spec named
  table `SAEXP`; that table has been deprecated by BEA. Live testing against
  the API confirmed `SAPCE1` is the current replacement with equivalent
  state-by-category detail.)
- **Income data:** BEA Regional API, table `SAINC1` — per-capita personal
  income by state. All 50 states + DC were split into terciles (17 states
  each) using 2020 per-capita income, the earliest year in the panel. Terciles
  are fixed at 2020 and don't shift in later years, which avoids a circular
  result (a state can't "earn" its way into the high-income tercile mid-panel
  by growing).
- **Inflation adjustment:** BLS regional CPI-U (Northeast, Midwest, South,
  West — the finest regional breakdown BLS publishes for CPI-U), mapped from
  each state's Census region, used to convert nominal PCE into real
  (2020-dollar) terms.
- **Divergence test:** a difference-in-trend test. For each spending category,
  a linear trend (cumulative real growth index vs. year) was fit separately
  for the high-income and low-income terciles, then the two slopes were
  compared with a two-sample z-test using their standard errors. This is a
  simple, honest test — not a proxy for individual household income (see
  Caveats), and not dressed up with anything more elaborate than the 5-year
  panel supports.

## Finding

**Overall spending:** the high-income tercile's real PCE grew at +3.43 ± 0.62
index points/year; the low-income tercile grew at +3.38 ± 0.68 index
points/year. These are statistically indistinguishable (p = 0.96). Across five
years (2020–2024), high- and low-income states' overall real consumption
tracked each other closely — no aggregate K-shape.

**Category breakdown:** breaking total spending into eight categories (four
discretionary: motor vehicles, recreational goods, recreation services, dining
out/accommodations; four necessity: food at home, gasoline, housing and
utilities, health care) shows a directional pattern consistent with the
K-shaped story — high-income states pulled ahead in the two "experience"
categories:

| Category | Type | Cumulative growth gap (high − low, pct pts) | Trend difference significant? |
|---|---|---|---|
| Food services & accommodations | Discretionary | +9.6 | No (p = 0.38) |
| Recreation services | Discretionary | +5.7 | No (p = 0.45) |
| Food (off-premises) | Necessity | +0.4 | — |
| Motor vehicles and parts | Discretionary | +0.2 | — |
| Health care | Necessity | −2.6 | No (p = 0.57) |
| Recreational goods and vehicles | Discretionary | −3.4 | — |
| Gasoline and other energy goods | Necessity | −4.0 | — |
| Housing and utilities | Necessity | −5.5 | **Yes (p = 0.03)** |

Dining out and recreation services *look* like a K-shape — high-income states'
real spending in those categories grew several points faster, cumulatively,
than low-income states'. But with only five annual observations per tercile,
the trend-difference test doesn't have enough statistical power to call that
gap significant (p = 0.38 and 0.45).

The one category where the gap **is** statistically significant runs counter
to the narrative: real spending on housing and utilities grew significantly
faster in low-income states (+3.24 index points/year) than in high-income
states (+1.78 index points/year, p = 0.03). A plausible reading is that this
reflects low-income states catching up on housing cost growth (rent and
utility inflation hitting lower-cost regions harder in relative terms) rather
than a discretionary-spending pullback — but that's outside what this dataset
can distinguish.

**Bottom line:** the public data shows a suggestive tilt toward the K-shaped
story in discretionary "experience" spending, but it is not strong enough to
clear a basic significance bar over this panel period, and the only
significant divergence found points the other way. This is a meaningfully
weaker case for the K-shaped narrative than the anecdote-heavy version in
financial media.

## Caveats / Limitations

- **State-level income buckets are a proxy, not household-level income.**
  BEA's PCE-by-state data isn't broken down by household income. A low-income
  household living in a high-income state (or vice versa) is invisible to
  this analysis — this is the single biggest gap between what this dataset
  can show and what the K-shaped narrative is actually about (household-level
  divergence).
- **Short panel, low power.** Five annual observations per tercile is enough
  to fit a trend line but not much more. A gap that looks visually large
  (like dining-out spending) can still fail to clear significance. Longer
  history (BEA's SAPCE1 series doesn't extend earlier due to a 2020
  methodology break) would sharpen this test.
- **Regional CPI, not state CPI.** BLS doesn't publish state-level CPI, so
  deflation uses 1-of-4 Census-region CPI series. States within the same
  region share a deflator even if their local cost-of-living trends differ.
- **No missing-data interpolation.** Any state-year-category cell BEA reports
  as suppressed or unavailable is carried through as `NaN`, not filled in or
  guessed at (see console warnings in `fetch_bea.py` / `transform.py` output
  if any occur — none were triggered for this run).
- **Category selection is a curated subset, not exhaustive.** The eight
  categories analyzed were chosen to give a clean, non-overlapping split
  between discretionary and necessity spending; they don't sum to 100% of
  total PCE (some SAPCE1 line items — financial services, other services,
  nonprofit adjustments — were excluded as harder to classify either way).
