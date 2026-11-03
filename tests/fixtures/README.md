# Test fixture

Twenty WA environmental-planting and plantation projects from the CER ACCU Scheme project register (snapshot 2026-10-20, CC BY 4.0, "Based on Clean Energy Regulator material licensed under a Creative Commons Attribution 4.0 licence") and five of their project areas from data.gov.au `accu_project_mapping` (2026-09-17, CC BY 4.0), geometries simplified at 0.0005 degrees with `AREA_HA` recomputed in EPSG:3577.

`register_2026-11-20.csv` is synthetic: the same 20 rows with EOP100702 renamed (tracked), ERF101339 revoked (tracked), EOP100754 given 1,000 more KACCUs in FY 2026/27 (issuance only), EOP100974 moved to another method (tracked; its old method is absent from the latest register), EOP100636's Notes edited (untracked), plus the real row for ERF101385 as a new project. `vegetation_trend.csv` is synthetic with known slopes (`make_fixture.py`, `TREND_SLOPES`); ERF101309 has one year (2020) with too few observations; ERF101365 has a post-registration spike in 2022 and EOP100754's post-registration values sit 0.05 above its 2013 value, so the Theil-Sen tests cannot pass with a mean, a least-squares fit or pre-registration years included.

Regenerate with `make_fixture.py` (module docstring); the pipeline tests read these files only.

`cea/EOP100754_CEA.zip` is synthetic: two invented squares of about 4 ha, one inside and one outside the EOP100754 fixture project area, with the container, layer name, CRS and field schema copied from the spike note `docs/research/2026-10-30-cea-zip-format.md`. `cea/build_cea_fixture.py` builds it byte-reproducibly, and no real CEA data is committed. The zip feeds the CEA curate and load tests by being copied into a temporary data root under `raw/cea/<as_of>/`.

`register_header_layouts.txt` holds headers only, one layout per line in CSV quoting, copied verbatim from real register captures (CC BY 4.0, "Based on Clean Energy Regulator material licensed under a Creative Commons Attribution 4.0 licence"). `tests/test_schema.py` checks it against `REGISTER_LAYOUTS`.

`register_historical_2024-04.csv` is synthetic. It uses the 56-column layout of the 2024 captures (`REGISTER_LAYOUTS["2024-04"]`, with the old `Carbon Estimation Area Supplementary information` header) and holds invented values with real project IDs. Row 2 holds Excel serial dates, as some captures do. It is not in `REGISTER_SNAPSHOTS`, so the pipeline tests do not count its rows; `tests/test_load.py` copies it into a temporary data root.
