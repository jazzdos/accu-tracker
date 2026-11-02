---
id: st-e821
title: Retry downloads on 5xx and timeouts
type: feature
epic: st-82cd
priority: P2
depends_on: []
touches: [src/accu_tracker/ingest.py, tests/test_ingest.py]
exclusive: false
created: 2026-11-01
updated: 2026-11-02
parked_complexity: routine
---
## Description

Design section 5: downloads retry a bounded number of times on 5xx and timeouts, and a checksum or length mismatch fails the run. `http_fetch` in `src/accu_tracker/ingest.py` makes one `urllib.request.urlopen` attempt with a 600 s timeout.

Change `http_fetch` to retry up to 3 attempts with exponential backoff on HTTP 5xx and timeouts; HTTP 4xx fails at once. A body whose length differs from the `Content-Length` header raises. The opener and the sleep function are injectable so tests open no sockets and take no wall time. The existing post-write checksum check in `store_snapshot` stays.

## Acceptance Criteria

- [ ] With a fake opener that returns HTTP 503 twice then 200, `http_fetch` returns the body after 3 calls (pytest).
- [ ] A fake opener that raises `TimeoutError` on every call makes `http_fetch` raise after exactly 3 calls (pytest).
- [ ] HTTP 404 raises after exactly 1 call (pytest).
- [ ] A body shorter than its `Content-Length` header raises `OSError` naming the URL (pytest).
- [ ] The tests patch sleep, and `pytest -q tests/test_ingest.py --durations=5` shows no test above 1 s.

## Questions

- 2026-11-02T15:44:27.435Z: st-e821 changes http_fetch in src/accu_tracker/ingest.py (touches: src/accu_tracker/ingest.py, tests/test_ingest.py). The cloud run treats cli.py, ingest.py, cea.py and load_units.py as off-limits while your local session works on st-ea98 (ingest cea), which likely edits ingest.py too. Options: (a) allow this story to edit ingest.py now (the change stays inside http_fetch plus new tests; it conflicts only if st-ea98 also changes http_fetch); (b) keep it for the local session or until st-ea98 merges. Which?

## Implementation Notes

- 2026-11-02T15:45:42.041Z: Jarrod (2026-11-02), answering the park question: 'Just run what you can in this session.' The cloud run may edit http_fetch in src/accu_tracker/ingest.py for this story only (option a); conflicts with the local st-ea98 changes are resolved at merge.
