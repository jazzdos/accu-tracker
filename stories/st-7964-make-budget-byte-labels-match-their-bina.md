---
id: st-7964
title: Make budget byte labels match their binary divisor (GiB printed as GB)
type: bug
priority: P3
depends_on: []
discovered_from: st-0c64
touches: [src/accu_tracker/budget.py, src/accu_tracker/cli.py, tests/__init__.py]
exclusive: false
created: 2026-11-18
updated: 2026-11-18
---

## Description

budget.format_bytes (src/accu_tracker/budget.py:105) divides by 1024 and labels the result KB, MB, GB or TB, and the cap is converted with cap_gb * 1024**3 (budget.py:181, the same conversion s2_trend.Metering.cap_bytes uses). Every estimate, measured figure and cap the CLI prints (budget.py:150, 229, 239; cli.py:616, 650; offsets.py:408) is therefore binary units under a decimal label. st-0c64's pre-run estimate printed as 806.6 GB was 866,058,240,000 B (866.06 decimal GB), so the run was sized and approved against a figure 7 percent low in decimal terms; st-7400's 3.9 MB was MiB. Found while writing the st-0c64 results note, which was docs only, so the code fix is out of scope there.

## Acceptance Criteria

- [ ] budget.format_bytes(866_058_240_000) returns a string whose unit label matches its divisor: either '806.6 GiB' (1024 divisor) or '866.1 GB' (1000 divisor)
- [ ] The --cap-gb option's help text and the cap conversion in budget.py use the same unit as the format_bytes label
- [ ] tests/test_budget.py pins the label and value for one input in each of the kilo
- [ ] mega and giga ranges

## Implementation Plan

## Implementation Notes

## Questions
