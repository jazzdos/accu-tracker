---
id: st-0ffb
title: "name_key treats names differing only in non-ASCII characters as one key, so no history row opens"
type: bug
priority: P2
depends_on: []
discovered_from: st-f45d
touches: [dbt/macros/history_keys.sql, tests/test_dbt_format_noise.py]
exclusive: false
created: 2026-11-05
updated: 2026-11-06
---

## Description

name_key in dbt/macros/history_keys.sql replaces [^a-z0-9]+ with a space after lower(), so every non-ASCII letter is stripped. 'Bilby Ñ Fixture Pty Ltd' and 'Bilby Ö Fixture Pty Ltd' clean to the same key, so a change between them (proponent or agent) opens no history row and the snapshot keeps the earlier spelling. Names such as 'Cafe' and 'Café' still differ because the stripped letter splits the word. Found by tests/test_dbt_format_noise.py (xfail strict cases proponent-key-tilde_to_umlaut and agent-key-tilde_to_umlaut). Fix: keep non-ASCII letters in the key with a Unicode-aware class such as [^\p{L}\p{N}] (strip_accents is not wanted, it would merge the two names). Changing the key changes history only through accu-tracker dbt snapshot-all.

## Acceptance Criteria

- [ ] xfail marker removed from test_non_ascii_only_change_opens_one_row and the test passes
- [ ] existing name_key cases in tests/test_dbt_format_noise.py still pass

## Implementation Plan

Verified in worktree /Users/jarrodbaker/Documents/accu-tracker/.worktrees/st-0ffb: the only use of name_key is dbt/models/staging/stg_register_tracked.sql (proponent_key, agent_key); the only offending expression is `regexp_replace(lower({{ col }}), '[^a-z0-9]+', ' ', 'g')` at dbt/macros/history_keys.sql:45. DuckDB (RE2) accepts `[^\p{L}\p{N}]+` and lower() keeps ñ/ö/é (checked: 'Bilby Ñ Fixture' -> 'bilby ñ fixture', 'Bilby Ö Fixture' -> 'bilby ö fixture', 'Café' stays distinct from 'Cafe'). The real test name is test_names_differing_only_in_non_ascii_letters_open_one_row (the AC's name is wrong; the implementation note records this).

1. Edit dbt/macros/history_keys.sql: change `'[^a-z0-9]+'` to `'[^\p{L}\p{N}]+'` in name_key. Update the macro's doc comment to say the key keeps letters and digits of any script (non-ASCII letters are kept, accents are not stripped, so names differing only in a non-ASCII letter stay distinct). Leave the `\bproprietary\b`, `\blimited\b`, `\band\b` rules alone (RE2 \b is ASCII-only, which is fine for those words).
2. Edit tests/test_dbt_format_noise.py: remove the `@pytest.mark.xfail(strict=True, ...)` decorator on test_names_differing_only_in_non_ascii_letters_open_one_row (the test then asserts _row_count == 2 for both proponent and agent: proves two names differing only in Ñ vs Ö now open one history row). Refresh stale comments: line ~104 "name_key strips everything outside a-z0-9" -> "outside letters and digits"; line ~109 "characters outside a-z0-9" comment above NAME_NON_ASCII_ONE_ROW_MORE; and the EXTRA_ROWS comment block (~211-214) which says the same-key scenarios add none (xfail, st-0ffb). Because the non-ASCII same-key scenarios now each add one row, add `+ len(NAME_COLUMNS) * len(NAME_NON_ASCII_SAME_KEY)` to the EXTRA_ROWS sum (test_row_count_is_one_per_project_plus_the_real_changes would otherwise fail by 2). Keep NAME_NON_ASCII_SAME_KEY's name or rename it (e.g. NAME_NON_ASCII_LETTER_SWAP) consistently everywhere it is used (SCENARIOS group tuple, parametrize on the test).
3. Run the gate in order, one command per line: `conda activate accu-tracker`; `ruff check src tests notebooks`; `ruff format --check src tests notebooks`; `mypy src`; `pytest -q tests/test_dbt_format_noise.py` then `pytest -q`. The existing name cases (test_name_format_change_opens_no_row, test_change_of_words_in_a_name_opens_one_row, the empty-key cases, test_accent_that_splits_a_word_opens_one_row, test_row_count_*, test_snapshot_all_twice_gives_identical_rows) prove the rest of name_key is unchanged. No network, no installs.
4. Add a short entry to docs/research/framework-findings.md only if the file records dbt-macro touchpoints of this kind (repo rule: every framework touchpoint goes there in the same task); otherwise note in the commit message that history changes only through `accu-tracker dbt snapshot-all`.

## Implementation Notes

- 2026-11-05T14:35:21.133Z: Acceptance criterion 1 names the test test_non_ascii_only_change_opens_one_row; the real name is test_names_differing_only_in_non_ascii_letters_open_one_row in tests/test_dbt_format_noise.py.

## Questions
