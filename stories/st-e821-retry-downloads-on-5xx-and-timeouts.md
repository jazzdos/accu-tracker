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
updated: 2026-11-01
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
