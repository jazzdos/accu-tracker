---
id: st-3e34
title: "V5 notebook: Stehman estimator with Wilson intervals for user's accuracy"
type: task
priority: P2
depends_on: []
touches: [docs/research/framework-findings.md, notebooks/04-v5-trend-accuracy.ipynb, notebooks/make_notebooks.py, site/offsets.html, stories/st-3e34-v5-notebook-stehman-estimator-with-wilso.md, stories/st-ca68-offsets-page-say-rising-and-falling-are.md, tests/test_notebook_v5_accuracy.py, tests/test_offsets_site.py]
exclusive: false
created: 2026-12-04
updated: 2026-12-04
---
## Description

Jarrod approved on 2026-12-04 the change recorded in the 2026-11-28 "V5 estimator check" row of docs/research/framework-findings.md. The V5 notebook (notebooks/make_notebooks.py, V5_* cells, built into notebooks/04-v5-trend-accuracy.ipynb) estimates with geoframe.accuracy.olofsson, which has no finite population correction, so the falling class, sampled in full at 2026-11-15 (20 of 20), gets a standard error of about 0.10 instead of 0. Its 95% intervals are normal and unclipped, which under-cover at 20 to 25 units per class. Switch the estimate to geoframe.accuracy.stehman (strata = map classes, stratum_sizes = the key's class counts, the same point estimates), give user's accuracy a Wilson 95% interval on the effective sample size n_h / (1 - n_h / N_h) (a class sampled in full has a zero-width interval), and clip the normal intervals of overall accuracy, producer's accuracy and site counts to their valid range.

## Acceptance Criteria

- [ ] The V5 estimate uses geoframe.accuracy.stehman with strata equal to the map classes and stratum sizes equal to the key's class counts; v5-accuracy.csv names the estimator stehman's method string.
- [ ] Each user's accuracy row has a Wilson 95% interval computed on the effective sample size n_h / (1 - n_h / N_h); a class with n_h equal to N_h gets se 0 and low_95 equal to high_95 equal to the estimate.
- [ ] Overall, producer's and site-count rows keep normal 95% intervals from the Stehman standard error, clipped to 0 to 1 for accuracies and 0 to N for site counts; v5-accuracy.csv gains an interval column saying wilson or normal.
- [ ] The Olofsson Table 8 check stays, and a second check runs stehman on the Table 8 sample expanded to units with stratum sizes in 30 m cells and asserts the same overall accuracy (0.9465) and standard error (0.0094) to four places.
- [ ] tests/test_notebook_v5_accuracy.py checks the new standard errors and intervals against a hand calculation with the finite population correction, including a fully sampled class.
- [ ] The notebook markdown names Stehman (2014) and the Wilson interval and says why; Olofsson stays cited; the sources cell lists Stehman 2014 and Wilson 1927.
- [ ] docs/research/framework-findings.md gets a row for this touchpoint (geoframe.accuracy.stehman used, no Wilson in geoframe so the notebook carries it).
- [ ] Gates pass: ruff check, ruff format --check, mypy src, pytest -q.

## Implementation Plan

Story st-3e34, worktree /Users/jarrodbaker/Documents/accu-tracker/.worktrees/st-3e34. Conda env accu-tracker. Test first (kit:tdd). Two batches.

Facts checked in the main session on 2026-12-04 (geoframe at /Users/jarrodbaker/Documents/geospatial-framework/src/geoframe/accuracy.py):
- `stehman(strata, *, map_labels, reference_labels, stratum_sizes, classes=None)` returns an AccuracyEstimate with `method == "stehman2014"`, the same fields as olofsson (overall, overall_se, users, users_se, producers, producers_se, proportions, area, area_se, total_area).
- On the test's DESIGN sample (DESIGN_COUNTS rising 59, falling 20, no_clear_trend 315) stehman gives: overall 0.8114213197969543, overall_se 0.13568255086850672; users_se falling 0.2581988897471611; producers_se rising 0.0801886564266565, falling 0.1501205915256132, no_clear_trend 0.042366444273296666; site-count se rising 12.142487389328432, falling 52.25338904479465, no_clear_trend 53.396535468136875. These equal the existing hand formulas in tests/test_notebook_v5_accuracy.py with each stratum term multiplied by f_h = 1 - n_h / N_h.
- With falling N = 4 (sampled in full) users_se falling is exactly 0.0.

### Batch 0, T1: Stehman estimate, Wilson user's intervals, clipped normal intervals

1. Tests first in tests/test_notebook_v5_accuracy.py, test_analysis_matches_a_hand_calculation: multiply every stratum variance term of the hand calculation by f_h = 1 - n_h / N_h (overall, users, producers own and others terms, site-count se), expect `estimator == "stehman2014"`, pin the values above, expect columns `estimator, measure, class, estimate, se, low_95, high_95, interval`. User's rows: interval "wilson", bounds the Wilson 95% interval on the effective sample size n_eff = n_h / f_h (z = NormalDist().inv_cdf(0.975); centre = (p + z^2/(2 n_eff)) / (1 + z^2/n_eff); half = z / (1 + z^2/n_eff) * sqrt(p(1-p)/n_eff + z^2/(4 n_eff^2))). Other rows: interval "normal", bounds estimate +- z*se clipped to [0, 1] for overall and producers and to [0, total site count] for site_count. Add a new test where DESIGN_COUNTS falling is 4 (the falling stratum is sampled in full): users falling se 0.0 and low_95 == high_95 == estimate. Run the tests and see them fail before changing code.
2. notebooks/make_notebooks.py V5_SETUP: import `stehman` (keep `olofsson` for the Table 8 check, keep `confidence_interval` and `error_matrix`).
3. V5_ESTIMATE: `estimate = stehman(map_labels, map_labels=map_labels, reference_labels=list(reference), stratum_sizes=class_counts, classes=CLASSES)`. Add a small `wilson_interval(share, n_eff, level)` function in a code cell (geoframe has no Wilson); when f_h is 0 return (share, share). User's rows use it with n_h from the sample counts per map class and N_h from class_counts; the other rows use `confidence_interval` then clip. Write the `interval` column. Keep every output file and column otherwise unchanged.
4. V5_TABLE8: keep the Olofsson assertions. Add a Stehman check: expand the Table 8 counts to one entry per sample unit (strata = map labels), stratum sizes = map area in ha / 0.09 as whole numbers of 30 m cells (18000 ha -> 200000), and assert round(overall, 4) == 0.9465 and round(overall_se, 4) == 0.0094.
5. Regenerate the committed notebook with `python notebooks/make_notebooks.py` (tests/test_notebooks.py checks the generator reproduces it byte for byte).

### Batch 1, T2: notebook text, sources, framework finding

1. V5_INTRO and V5_ESTIMATE_MD: say the estimate is Stehman (2014) through `geoframe.accuracy.stehman`, with strata equal to the trend classes and N_h the key's class counts; the point estimates equal Olofsson's; Stehman applies the finite population correction 1 - n_h/N_h, so a class sampled in full (falling at 2026-11-15, 20 of 20) has no sampling error; user's accuracy gets a Wilson 95% interval on the effective sample size because a normal interval under-covers at 20 to 25 units per class; other intervals are normal from the Stehman standard error, clipped to the valid range; the `interval` column says which. Remove the sentence that the falling class still gets an Olofsson variance. Keep "Olofsson" cited (Table 8 check) and keep `geospatial:accuracy-and-area`.
2. V5_SOURCES: add Stehman, S. V. (2014), Estimating area and map accuracy for stratified random sampling when the strata are different from the map classes, International Journal of Remote Sensing 35(13), 4923-4939, https://doi.org/10.1080/01431161.2014.930207 (cited only); and Wilson, E. B. (1927), Probable inference, the law of succession, and statistical inference, Journal of the American Statistical Association 22(158), 209-212, https://doi.org/10.1080/01621459.1927.10502953 (cited only).
3. tests/test_notebook_v5_accuracy.py test_notebook_names_the_method_and_crs: also require "Stehman" and "Wilson" in the markdown (test first).
4. docs/research/framework-findings.md: add one row for st-3e34 in the same table format as the other rows (same column count): the V5 notebook now uses `geoframe.accuracy.stehman` with strata equal to the map classes, which applies the finite population correction the olofsson path lacks; geoframe has no Wilson interval, so the notebook carries a Wilson interval on the effective sample size for user's accuracy and clips normal intervals; suggest geoframe add both. Do not change the st-c28f rows (a test counts them).
5. Regenerate the notebook again. Gates: ruff check src tests notebooks; ruff format --check src tests notebooks; mypy src; pytest -q.

Do not commit, push, or touch luminosity, outputs/ or site/.

## Implementation Plan

Story st-3e34, worktree /Users/jarrodbaker/Documents/accu-tracker/.worktrees/st-3e34. Conda env accu-tracker. Test first (kit:tdd). Two batches.

Facts checked in the main session on 2026-12-04 (geoframe at /Users/jarrodbaker/Documents/geospatial-framework/src/geoframe/accuracy.py):
- `stehman(strata, *, map_labels, reference_labels, stratum_sizes, classes=None)` returns an AccuracyEstimate with `method == "stehman2014"`, the same fields as olofsson (overall, overall_se, users, users_se, producers, producers_se, proportions, area, area_se, total_area).
- On the test's DESIGN sample (DESIGN_COUNTS rising 59, falling 20, no_clear_trend 315) stehman gives: overall 0.8114213197969543, overall_se 0.13568255086850672; users_se falling 0.2581988897471611; producers_se rising 0.0801886564266565, falling 0.1501205915256132, no_clear_trend 0.042366444273296666; site-count se rising 12.142487389328432, falling 52.25338904479465, no_clear_trend 53.396535468136875. These equal the existing hand formulas in tests/test_notebook_v5_accuracy.py with each stratum term multiplied by f_h = 1 - n_h / N_h.
- With falling N = 4 (sampled in full) users_se falling is exactly 0.0.

### Batch 0, T1: Stehman estimate, Wilson user's intervals, clipped normal intervals

1. Tests first in tests/test_notebook_v5_accuracy.py, test_analysis_matches_a_hand_calculation: multiply every stratum variance term of the hand calculation by f_h = 1 - n_h / N_h (overall, users, producers own and others terms, site-count se), expect `estimator == "stehman2014"`, pin the values above, expect columns `estimator, measure, class, estimate, se, low_95, high_95, interval`. User's rows: interval "wilson", bounds the Wilson 95% interval on the effective sample size n_eff = n_h / f_h (z = NormalDist().inv_cdf(0.975); centre = (p + z^2/(2 n_eff)) / (1 + z^2/n_eff); half = z / (1 + z^2/n_eff) * sqrt(p(1-p)/n_eff + z^2/(4 n_eff^2))). Other rows: interval "normal", bounds estimate +- z*se clipped to [0, 1] for overall and producers and to [0, total site count] for site_count. Add a new test where DESIGN_COUNTS falling is 4 (the falling stratum is sampled in full): users falling se 0.0 and low_95 == high_95 == estimate. Run the tests and see them fail before changing code.
2. notebooks/make_notebooks.py V5_SETUP: import `stehman` (keep `olofsson` for the Table 8 check, keep `confidence_interval` and `error_matrix`).
3. V5_ESTIMATE: `estimate = stehman(map_labels, map_labels=map_labels, reference_labels=list(reference), stratum_sizes=class_counts, classes=CLASSES)`. Add a small `wilson_interval(share, n_eff, level)` function in a code cell (geoframe has no Wilson); when f_h is 0 return (share, share). User's rows use it with n_h from the sample counts per map class and N_h from class_counts; the other rows use `confidence_interval` then clip. Write the `interval` column. Keep every output file and column otherwise unchanged.
4. V5_TABLE8: keep the Olofsson assertions. Add a Stehman check: expand the Table 8 counts to one entry per sample unit (strata = map labels), stratum sizes = map area in ha / 0.09 as whole numbers of 30 m cells (18000 ha -> 200000), and assert round(overall, 4) == 0.9465 and round(overall_se, 4) == 0.0094.
5. Regenerate the committed notebook with `python notebooks/make_notebooks.py` (tests/test_notebooks.py checks the generator reproduces it byte for byte).

### Batch 1, T2: notebook text, sources, framework finding

1. V5_INTRO and V5_ESTIMATE_MD: say the estimate is Stehman (2014) through `geoframe.accuracy.stehman`, with strata equal to the trend classes and N_h the key's class counts; the point estimates equal Olofsson's; Stehman applies the finite population correction 1 - n_h/N_h, so a class sampled in full (falling at 2026-11-15, 20 of 20) has no sampling error; user's accuracy gets a Wilson 95% interval on the effective sample size because a normal interval under-covers at 20 to 25 units per class; other intervals are normal from the Stehman standard error, clipped to the valid range; the `interval` column says which. Remove the sentence that the falling class still gets an Olofsson variance. Keep "Olofsson" cited (Table 8 check) and keep `geospatial:accuracy-and-area`.
2. V5_SOURCES: add Stehman, S. V. (2014), Estimating area and map accuracy for stratified random sampling when the strata are different from the map classes, International Journal of Remote Sensing 35(13), 4923-4939, https://doi.org/10.1080/01431161.2014.930207 (cited only); and Wilson, E. B. (1927), Probable inference, the law of succession, and statistical inference, Journal of the American Statistical Association 22(158), 209-212, https://doi.org/10.1080/01621459.1927.10502953 (cited only).
3. tests/test_notebook_v5_accuracy.py test_notebook_names_the_method_and_crs: also require "Stehman" and "Wilson" in the markdown (test first).
4. docs/research/framework-findings.md: add one row for st-3e34 in the same table format as the other rows (same column count): the V5 notebook now uses `geoframe.accuracy.stehman` with strata equal to the map classes, which applies the finite population correction the olofsson path lacks; geoframe has no Wilson interval, so the notebook carries a Wilson interval on the effective sample size for user's accuracy and clips normal intervals; suggest geoframe add both. Do not change the st-c28f rows (a test counts them).
5. Regenerate the notebook again. Gates: ruff check src tests notebooks; ruff format --check src tests notebooks; mypy src; pytest -q.

Do not commit, push, or touch luminosity, outputs/ or site/.
