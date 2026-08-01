# K-Shaped Consumer: Regional/Income Divergence in Real Consumer Spending

## What this is
An independent test of the "K-shaped economy" narrative — the claim that
high-income consumers are pulling away from low-income consumers in spending
growth — using public government data rather than proprietary bank data.

Several 2026 sources (e.g. the Minneapolis Fed) have pointed out that the
K-shaped narrative leans heavily on anecdote and non-transparent proprietary
sources like Moody's Analytics and Bank of America Institute data. This project
re-tests the claim using BEA and BLS public data instead.

**Question:** After adjusting for inflation, has real consumer spending growth
diverged between higher-income and lower-income states — and if so, which
spending categories are driving it?

## Data sources
- **BEA Regional API, Table SAPCE1** — Personal Consumption Expenditures by
  state, by category, annual. (Table `SAEXP`, named in the original project
  spec, has since been deprecated by BEA; `SAPCE1` is the current replacement
  with equivalent state-by-category detail — confirmed against the live API.)
- **BEA Regional API, Table SAINC1** — Per-capita personal income by state,
  annual (used to bucket states into income terciles)
- **BLS CPI API** — regional CPI-U by Census region, used to deflate nominal
  spending into real terms
