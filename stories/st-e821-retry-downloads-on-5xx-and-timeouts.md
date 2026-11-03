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
updated: 2026-11-03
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

## Implementation Plan

## Verified state (worktree /home/user/accu-tracker/.worktrees/st-e821)

- `http_fetch(url)` at `src/accu_tracker/ingest.py` lines 50-53 makes a single `urllib.request.urlopen(url, timeout=600)` call and returns `(body, lower-cased headers)`. Only `src/accu_tracker/cli.py` (line 111) passes it as the `Fetch` callable (`Callable[[str], tuple[bytes, dict[str, str]]]`). The new signature must stay callable with one positional `url`; keyword-only extras are fine.
- `tests/test_ingest.py` has no `http_fetch` tests yet. It imports from `accu_tracker.ingest` at lines 12-20.
- Jarrod approved editing `http_fetch` here (option a). Keep the change inside `http_fetch` plus new imports and tests. Do not touch `cli.py`, `cea.py` or `load_units.py`.
- No data/SOURCES.md row, no framework touchpoint and no new dependency is involved, so `docs/research/framework-findings.md` needs no entry. Nothing downloads: tests use fake openers only.
- Verification order (AGENTS.md): `conda activate accu-tracker`, then `ruff check src tests notebooks`, `ruff format --check src tests notebooks`, `mypy src`, `pytest -q`, each as its own command. Install nothing.

## Design

`http_fetch(url, *, opener=urllib.request.urlopen, sleep=time.sleep, attempts=3, backoff=1.0)`:
- Call `opener(url, timeout=600)` as a context manager, then `response.read()` and `response.headers.items()` (lower-cased keys), as today.
- Retryable: `urllib.error.HTTPError` with `code >= 500`, `TimeoutError` (`socket.timeout` is an alias), and `urllib.error.URLError` whose `.reason` is a `TimeoutError`. Check `HTTPError` before `URLError`, because it is a subclass.
- Not retryable: `HTTPError` with `code < 500` (404 etc.) is re-raised at once after 1 call. Other `URLError`s (DNS, connection refused) are also re-raised at once. The story names only 5xx and timeouts.
- Backoff is `sleep(backoff * 2 ** (attempt - 1))` between attempts, giving 1 s then 2 s. There is no sleep after the final failed attempt.
- After `attempts` retryable failures, raise `OSError(f"download of {url} failed after {attempts} attempts: {last_error}")` from the last error. `HTTPError` and `TimeoutError` are already OSError subclasses, so callers catching OSError keep working.
- Content-Length check: after reading, if the lower-cased headers hold a `content-length` that parses as an int and differs from `len(body)`, raise `OSError(f"{url}: body is {len(body)} bytes but Content-Length is {n}")`. This is not retried; the story says a mismatch fails the run. Skip the check if the header is absent or non-numeric. The `store_snapshot` post-write checksum check stays untouched.

## Steps

1. Tests first in `tests/test_ingest.py` (red).
   - Add `import urllib.error` and `from accu_tracker.ingest import http_fetch` to the imports. Add the helpers listed in the task prompt.
   - `test_http_fetch_retries_5xx_then_succeeds`: opener raises 503 twice, then returns 200 with body `b"ok"`. Proves the body is returned after exactly 3 opener calls and that sleep was called twice with `[1.0, 2.0]`.
   - `test_http_fetch_timeout_every_call_raises_after_three_calls`: opener raises `TimeoutError` every call. Proves `OSError` naming the URL and exactly 3 calls. Proves sleep ran only twice, so no sleep after the last attempt.
   - `test_http_fetch_url_error_wrapping_timeout_is_retried`: `URLError(TimeoutError())` is retried and exhausts at 3 calls.
   - `test_http_fetch_404_fails_at_once`: 404 raises after exactly 1 call and no sleep.
   - `test_http_fetch_short_body_raises_oserror_naming_url`: body `b"abc"` with `Content-Length: 10` raises `OSError` containing the URL and makes 1 call.
   - `test_http_fetch_without_content_length_returns_body`: a response with no header, or a non-numeric one, returns the body.
   - `test_http_fetch_lowercases_headers`.
   - Every test passes a recording `sleep` list-appender, so no wall time is spent.
2. Run `pytest -q tests/test_ingest.py` and confirm the new tests fail on the current code (`TypeError` on the unexpected `opener` kwarg).
3. Implement in `src/accu_tracker/ingest.py`. Add `import time` and `import urllib.error` beside `import urllib.request`. Add `Any` to the typing import (`from typing import Any, Literal`). Rewrite `http_fetch` per the design and keep the `# noqa: S310` comment where `urlopen` is the default. Keep the docstring accurate and update the module docstring only if needed.
4. Run `pytest -q tests/test_ingest.py --durations=5` and confirm all pass and no test exceeds 1 s. Then run the full verification sequence.

## What each test proves (acceptance criteria)

- AC1: the 503, 503, 200 test (3 calls, body returned).
- AC2: the all-timeouts test (exactly 3 calls, then raises).
- AC3: the 404 test (exactly 1 call).
- AC4: the short-body test (`OSError` naming the URL).
- AC5: all tests inject sleep, and `--durations=5` shows nothing above 1 s.
