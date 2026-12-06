# V4 follow-up: say which side moved

Date: 2026-12-05. Story: st-5a0c (follow-up to st-4069). Approved by Jarrod on 2026-12-05:
approach "in the database, like V4", then the design below ("approved").

## Purpose

V4 (`docs/plans/2026-12-04-v4-surroundings-design.md`) classes each offset as greener than, browner
than or not clearly different from its 500 m ring, from the Mann-Kendall test on the yearly
site-minus-ring NDVI gap. A difference can come from either side: offset 117 is greener mainly
because its ring fell from about 0.53 to 0.29 after 2020. This follow-up says which side moved,
for greener and browner offsets only. It describes direction, not cause.

A read-only run on luminosity on 2026-12-05 classed the site and the ring separately over each
offset's compared years with the site trend rule (scipy `kendalltau`, which the macro documents
as matching its p-values; alpha 0.10):

| Comparison | Site | Surroundings | Offsets |
| --- | --- | --- | --- |
| greener | rising | no clear trend | 26 |
| greener | rising | rising | 5 |
| greener | rising | falling | 3 (117, 186, 3516) |
| greener | no clear trend | falling | 7 |
| greener | no clear trend | no clear trend | 25 |
| browner | no clear trend | rising | 5 |
| browner | no clear trend | no clear trend | 9 |

The site's class over the compared years equalled its page class (`trend_class`) for all 80.
In 34 offsets neither side shows a clear trend on its own: the gap removes the weather both
share, so a steady drift shows in the gap that each series hides.

## Decisions

- The site side uses the offset's existing `trend_class` from `fct_offset_vegetation_summary`, so
  the detail panel can never call a site that shows "Rising" anything else. Only the ring gets a
  new trend.
- The ring trend uses the compared years of `fct_offset_surroundings` (site and ring both with at
  least `min_observations` clear observations, from the decision year on) and the site rule:
  `mann_kendall_p_values` with `ref('offset_mann_kendall_null')` and
  `var('offset_trend_min_years')`, Theil-Sen slope as the median pairwise slope, and
  `offset_trend_class` with `var('offset_trend_alpha')`.
- "No clear trend", never "held steady": no clear trend is not evidence of no change.
- The clause shows only for greener and browner offsets.

## Components

1. **Model `marts.fct_offset_surroundings`.** New columns `ring_trend_class` (`rising`,
   `falling`, `no_clear_trend`), `ring_slope_per_year` and `ring_mk_p_value`, filled for every
   compared offset (comparison class not `not_compared`) and null otherwise. schema.yml documents
   and tests them (accepted values; not null when compared).
2. **Export.** `OFFSET_FEATURE_FIELDS` gains `surroundings_ring_class` (null when not compared);
   `OFFSETS_FEATURES_QUERY`, the manifest and the export tests follow.
3. **Page (`site/offsets.js`, `site/offsets.html`).**
   - The surroundings line becomes label plus clause, for example "Greener than its
     surroundings: the site rose and its surroundings fell". The clause is built from the site
     part and the ring part:

     | Site | Surroundings | Clause |
     | --- | --- | --- |
     | rising | no_clear_trend | the site rose; its surroundings show no clear trend |
     | falling | no_clear_trend | the site fell; its surroundings show no clear trend |
     | no_clear_trend | rising | its surroundings rose; the site shows no clear trend |
     | no_clear_trend | falling | its surroundings fell; the site shows no clear trend |
     | rising | falling | the site rose and its surroundings fell |
     | falling | rising | the site fell and its surroundings rose |
     | rising | rising | both rose, the site faster (greener) / the surroundings faster (browner) |
     | falling | falling | both fell, the surroundings faster (greener) / the site faster (browner) |
     | no_clear_trend | no_clear_trend | neither shows a clear trend on its own, but the difference between them does |

   - A site class of `not_tested` (not expected, since a compared offset has at least 4 years)
     or a missing ring class gives the label alone.
   - Method section: one sentence saying the clause gives the direction of each side over the
     compared years and does not show why a change happened, and a list of counts by clause for
     greener and for browner offsets.
4. **Notebook `06-v4-surroundings.ipynb`** (builder in `make_notebooks.py`): a cell that writes
   `outputs/v4-sides.csv`, counts by comparison class, site class and ring class, with the
   source CRS EPSG:7844, operation CRS EPSG:3577 and units stated as for the other V4 outputs.
5. **Records.** A framework-findings row; the README ring paragraph names the ring trend.

## Error handling

Offsets that are not compared keep null ring columns and show today's reason text. Missing ring
files still give every offset `not_compared` with `no_ring`. The monthly run needs no change: the
model runs with the offsets steps.

## Testing

Test first. The ring fixture gains cases where the ring rises, falls and shows no clear trend
under greener and browner offsets. Model tests check `ring_mk_p_value` and
`ring_slope_per_year` against scipy `kendalltau` and a Theil-Sen median, and null columns for
not-compared offsets. Site tests cover every site class by ring class combination for greener
and browner, and no clause for no clear difference and not compared. Export and notebook tests
cover the new field and file.

## Go-live

After the full gates pass and story done: ops-log entry first, push main, luminosity
`git pull --ff-only`, then by hand the offsets build (`dbt build --select tag:offsets` through
`accu_tracker.snapshots.build`), `accu-tracker export` and `accu-tracker upload`. No load is
needed (the ring files are unchanged). The systemd unit is not changed. The counts on luminosity
must match the table above.
