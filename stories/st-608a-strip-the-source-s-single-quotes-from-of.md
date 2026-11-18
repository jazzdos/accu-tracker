---
id: st-608a
title: Strip the source's single quotes from offset bioregions and assessment criterion in staging
type: bug
epic: st-64d0
priority: P3
depends_on: []
discovered_from: st-0c64
touches: [dbt/macros/offsets.sql, dbt/models/staging/schema.yml, dbt/models/staging/stg_offset_rows.sql, tests/fixtures/offsets/2026-10-15/page-0001.json, tests/fixtures/offsets/2026-10-15/page-0002.json, tests/fixtures/offsets/2026-11-15/page-0001.json, tests/fixtures/offsets/2026-11-15/page-0002.json, tests/fixtures/offsets/README.md, tests/fixtures/offsets/make_offsets_fixture.py, tests/test_offsets_fixture.py, tests/test_offsets_staging.py]
exclusive: false
created: 2026-11-18
updated: 2026-11-18
---

## Description

Found while gathering the st-0c64 results on luminosity (2026-11-18, read-only DuckDB queries on curated/accu.duckdb). The WA Offsets Register wraps some text fields in literal single quotes, and staging keeps them. In staging.stg_offsets, offset_bioregions and project_bioregions are quoted in all 557 rows (for example 'Jarrah Forest' and 'Avon Wheatbelt,Mallee' with the quote characters stored), and assessment_criterion in 340 of 557. The same values flow into marts.fct_offset_area, marts.fct_offset_vegetation_summary and the offsets GeoPackage. The macro offset_blank (dbt/macros/offsets.sql:5) is nullif(trim(col), ''), so a blank bioregion arrives as the two-character string '' and is stored as that, not NULL: 3 offsets in stg_offsets (21 rows in stg_offset_rows). dbt/models/staging/schema.yml says offset_bioregions is null when blank, which is not true today. The other text columns of stg_offsets hold no quotes. Grouping by bioregion needs the quotes stripped by hand until this is fixed. Out of scope for st-0c64, an operational run story that changes no code.

## Acceptance Criteria

- [ ] In staging.stg_offsets and stg_offset_rows
- [ ] offset_bioregions
- [ ] project_bioregions and assessment_criterion hold no leading or trailing single quote for any fixture row
- [ ] and a value that is only two quotes becomes NULL
- [ ] The offsets fixture in tests/fixtures/ carries at least one quoted bioregion
- [ ] one quoted assessment criterion and one two-quote blank
- [ ] and a test or dbt data test fails if staging keeps the quotes
- [ ] Values with an inner comma keep it (a two-bioregion value stays one string without the outer quotes); no change to how other columns are cleaned
- [ ] dbt build for tag offsets passes on the fixtures; the schema.yml descriptions match the behaviour

## Implementation Plan

## Verified against the worktree (/Users/jarrodbaker/Documents/accu-tracker/.worktrees/st-608a)

- Defect confirmed: dbt/models/staging/stg_offset_rows.sql lines 37, 40, 41 clean o_bioreg, p_bioreg and p_ass_crt with only `offset_blank(...)` (= `nullif(trim(col), '')`), so outer quotes stay and a bare `''` stays a 2-char string. o_type already strips quotes inline at line 27: `offset_blank("trim(trim(o_type), '''')")`. stg_offsets.sql takes these columns from stg_offset_rows via any_value (they are in offset_attribute_columns() in dbt/macros/offsets.sql), so fixing stg_offset_rows fixes both models, and the marts/GeoPackage inherit it.
- Fixture generator: tests/fixtures/offsets/make_offsets_fixture.py writes unquoted `p_bioreg`/`o_bioreg` (= project.bioregion) and a constant unquoted `p_ass_crt` ("Fixture assessment criterion") in `_attributes` (about lines 289-306). Pages under tests/fixtures/offsets/{2026-10-15,2026-11-15}/page-000N.json are committed, and tests/test_offsets_fixture.py (the byte-equality test near line 300) fails if the committed pages differ from the generator output, so the pages must be regenerated with `python tests/fixtures/offsets/make_offsets_fixture.py` (default `--out` is the fixtures/offsets dir).
- No existing test or doc asserts literal bioregion values from the fixture (grep for Mallee/Pilbara/Jarrah/Avon/"Fixture assessment" in tests/*.py found nothing), so changing fixture values is low risk. tests/test_offsets_area.py and test_offsets_vegetation_mart.py compare dbt outputs with each other, not with literals.
- Fixture row counts do not change (14 rows per snapshot, 11 offsets), so counts asserted elsewhere (28 rows, 20 geometries) stay.

## Design

Add macro `offset_unquote(col)` in dbt/macros/offsets.sql: `offset_blank("trim(trim(<col>), '''')")`. `trim(x, chars)` strips leading and trailing quote characters only, so inner commas and inner text stay, and `''` becomes empty then NULL via offset_blank's nullif. Use it for offset_bioregions, project_bioregions and assessment_criterion only; o_type and all other columns are untouched (AC 3). No new dbt singular test (avoids touching the SINGULAR_TESTS / tag-rule tests); the guard is pytest on staging.

## Steps

1. Batch 1, fixture (tests/fixtures/offsets/make_offsets_fixture.py, regenerated pages, tests/fixtures/offsets/README.md, tests/test_offsets_fixture.py).
   - Write the failing fixture test first: in `test_snapshot_1_attribute_roles_are_set_by_offset_id` (or a new sibling test) assert the raw source spellings: 900002 (project A) has `o_bioreg == "'Swan Coastal Plain'"`; 900003 and 900004 (project B) have `"'Avon Wheatbelt,Mallee'"` (quoted, inner comma); 900010 has `o_bioreg == "''"` and `p_ass_crt == "''"` (two-quote blank); projects A and B rows have `p_ass_crt == "'Fixture assessment criterion'"`; project D rows have a quoted criterion with an inner comma; project E rows (900008, 900009) have an unquoted `p_ass_crt` (so both quoted and unquoted criteria exist, like the real 340 of 557).
   - Generator changes: add a `_quoted(value)` helper returning `f"'{value}'"`; set `p_bioreg` and `o_bioreg` to `_quoted(project.bioregion)`; change project B's bioregion to "Avon Wheatbelt,Mallee" and project F's bioregion to "" (so it renders as `''`); add a `CRITERIA` dict keyed by project letter: A, B, C `"'Fixture assessment criterion'"`, D `"'Fixture criterion, with a comma'"`, E `"Fixture assessment criterion"` (unquoted), F `"''"`; use `CRITERIA[offset.project]` for `p_ass_crt`. Keep every other value and the field order unchanged, and keep the output byte-deterministic.
   - Regenerate both snapshot folders with the generator and confirm `git diff --stat` shows only page-0001/page-0002 JSON changes (count.json unchanged).
   - Update tests/fixtures/offsets/README.md: add rows to the role table (quoted bioregion on every row, two-bioregion value `'Avon Wheatbelt,Mallee'` on 900003/900004, two-quote blank bioregion and criterion `''` on 900010/900011, quoted vs unquoted assessment criterion) and a bullet under Value conventions: `o_bioreg` and `p_bioreg` are wrapped in one pair of single quotes, and `p_ass_crt` is quoted in some projects; a blank may arrive as `''`.
   - Proves: the fixture really carries the source's quoting and the two-quote blank, and the byte-equality test still proves generator and pages agree.

2. Batch 2, staging fix (dbt/macros/offsets.sql, dbt/models/staging/stg_offset_rows.sql, dbt/models/staging/schema.yml, tests/test_offsets_staging.py).
   - Write failing tests first in tests/test_offsets_staging.py using the existing module-scoped `staged` connection and `_one` helper, `OLD` (2026-10-15) snapshot constant:
     a. `test_bioregion_and_criterion_quotes_are_stripped`: for both staging.stg_offset_rows and staging.stg_offsets, count rows where any of offset_bioregions, project_bioregions, assessment_criterion is not null and (`like '''%'` or `like '%'''` or `= ''`) equals 0. Fails today.
     b. `test_two_bioregion_value_keeps_its_comma`: offset 900003 (OLD) offset_bioregions == "Avon Wheatbelt,Mallee" and project_bioregions the same; 900002 offset_bioregions == "Swan Coastal Plain".
     c. `test_two_quote_blanks_become_null`: offset 900010 (OLD) has offset_bioregions, project_bioregions and assessment_criterion all NULL in stg_offsets; stg_offset_rows has NULL (not the 2-char string) for every row of 900010.
     d. `test_assessment_criterion_quoted_and_unquoted_both_clean`: 900001 and 900008 (OLD) both give "Fixture assessment criterion"; 900006 gives "Fixture criterion, with a comma".
     e. A regression check that other columns are unchanged: existing tests (type quotes, single-space nulls, flags) must still pass; additionally assert 900001 offset_location is still "Fixture offset location 900001".
   - Implement: add `{% macro offset_unquote(col) -%} {{ offset_blank("trim(trim(" ~ col ~ "), '''')") }} {%- endmacro %}` (mirror the existing o_type expression; verify the rendered SQL with `dbt compile` or by the tests) to dbt/macros/offsets.sql with a one-line comment; in stg_offset_rows.sql replace the three `offset_blank('o_bioreg' / 'p_bioreg' / 'p_ass_crt')` calls with `offset_unquote(...)`, and extend the header comment to say the bioregion and assessment criterion cells also arrive wrapped in single quotes and a bare pair of quotes is blank.
   - Update dbt/models/staging/schema.yml descriptions for offset_bioregions, project_bioregions, assessment_criterion (stg_offsets, and stg_offset_rows if it documents them) to: outer single quotes stripped; null when blank or when only a pair of quotes. Check dbt/models/marts/schema.yml and README.md lines mentioning offset_bioregions and amend only if they describe quoting or null behaviour.
   - Run the offsets-related suites, then the full AGENTS.md verification in order (ruff check src tests notebooks; ruff format --check src tests notebooks; mypy src; pytest -q), plus `dbt build --select tag:offsets` is exercised by the pytest fixtures (tests/test_offsets_staging.py builds it; test_dbt_* suites cover marts). Fix any mart/GPKG test that breaks because fixture bioregion values changed (expected: none, since they compare outputs to each other).
   - Framework findings: only add to docs/research/framework-findings.md if a framework touchpoint actually arises; none is expected.

## What the tests prove

- Fixture test: fixture carries quoted bioregions, quoted and unquoted criterion, an inner-comma bioregion and two-quote blanks (AC 2, first half).
- Staging pytest a-d: no quote survives in either staging model, inner commas stay, `''` is NULL, other columns unaffected (AC 1, AC 3); these fail if staging keeps the quotes (AC 2, second half).
- Full pytest including offsets dbt build on fixtures and the schema-documents-built-columns test: dbt build for tag offsets passes and schema.yml matches (AC 4).

## Implementation Notes

- 2026-11-18T05:19:14.616Z: 2026-11-18: plan recorded (planner sonnet, 2 batches: b1-fixture, b2-staging). build-flow wlximkfle (run wf_49de25b0-4b0) launched from .worktrees/st-608a.
- 2026-11-18T06:53:27.050Z: 2026-11-18: build-flow wlximkfle done. Both batches reviewed clean (minor notes only). Final verification: ruff check clean, ruff format clean (97 files), mypy clean (21 files), pytest 1343 passed, 1 skipped. Committing code on story/st-608a, then story done.

## Questions
