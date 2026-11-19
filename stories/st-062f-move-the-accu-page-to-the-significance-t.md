---
id: st-062f
title: Move the ACCU page to the significance trend classes
type: feature
epic: st-7690
priority: P3
depends_on: [st-26c2, st-832b]
touches: [dbt/**, site/dashboard.js, src/accu_tracker/export.py, tests/**]
exclusive: false
created: 2026-11-19
updated: 2026-11-19
---
## Description

Follow-up to the offsets page v2 epic (design `docs/plans/2026-11-19-offsets-map-v2-design.md` section 5). The ACCU page (`site/index.html`, `site/dashboard.js`) still classes vegetation trends by the fixed slope cut-off, while the offsets page moves to Mann-Kendall significance classes (story 2). Move the ACCU vegetation trend classes to the same rule so the two pages mean the same thing by rising and falling.

Reuse story 2's Mann-Kendall macro or seed in the ACCU vegetation summary model (find it from `dbt/models/marts/fct_vegetation_trend.sql` and its summary), publish `mk_p_value` and `fitted_years` for projects, and update `site/dashboard.js` class keys, labels and legend and `tests/test_site.py` swatch tests. Colours follow story 6 of the v2 epic. Check the class counts before and after on the latest real export and record them in the story notes for Jarrod.

## Acceptance Criteria

- [ ] A test compares ACCU project `mk_p_value` with `scipy.stats.kendalltau` for fixture projects with at least 4 fitted years
- [ ] ACCU `trend_class` values are `rising`, `falling`, `no_clear_trend`, `not_tested` by the same rule; a test asserts it on the fixture
- [ ] `site/dashboard.js` legend shows the four labels; `tests/test_site.py` passes with updated swatch tests
- [ ] Story notes record the before and after class counts on the latest real export
- [ ] pytest -q passes
