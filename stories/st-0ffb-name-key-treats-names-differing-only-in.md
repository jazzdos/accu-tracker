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
updated: 2026-11-05
---

## Description

name_key in dbt/macros/history_keys.sql replaces [^a-z0-9]+ with a space after lower(), so every non-ASCII letter is stripped. 'Bilby Ñ Fixture Pty Ltd' and 'Bilby Ö Fixture Pty Ltd' clean to the same key, so a change between them (proponent or agent) opens no history row and the snapshot keeps the earlier spelling. Names such as 'Cafe' and 'Café' still differ because the stripped letter splits the word. Found by tests/test_dbt_format_noise.py (xfail strict cases proponent-key-tilde_to_umlaut and agent-key-tilde_to_umlaut). Fix: keep non-ASCII letters in the key with a Unicode-aware class such as [^\p{L}\p{N}] (strip_accents is not wanted, it would merge the two names). Changing the key changes history only through accu-tracker dbt snapshot-all.

## Acceptance Criteria

- [ ] xfail marker removed from test_non_ascii_only_change_opens_one_row and the test passes
- [ ] existing name_key cases in tests/test_dbt_format_noise.py still pass

## Implementation Plan

## Implementation Notes

- 2026-11-05T14:35:21.133Z: Acceptance criterion 1 names the test test_non_ascii_only_change_opens_one_row; the real name is test_names_differing_only_in_non_ascii_letters_open_one_row in tests/test_dbt_format_noise.py.

## Questions
