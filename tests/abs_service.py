"""A fake of the ABS ASGS 2021 states ArcGIS service for tests (not a test module).

``FakeAbsService`` is a ``Fetch`` callable: it records every requested URL in ``calls``, fails
the test on any request other than the expected WA state query, and serves prepared bytes.
Nothing here opens a socket.
"""

from __future__ import annotations

import urllib.parse
from pathlib import Path

import pytest

from accu_tracker.abs_states import ABS_STATES_QUERY_URL

FIXTURE = Path(__file__).parent / "fixtures" / "abs-states" / "wa-response.json"
EXPECTED_PARAMS = {
    "where": "state_code_2021 = '5'",
    "outFields": "*",
    "outSR": "7844",
    "returnGeometry": "true",
    "f": "json",
}


def fixture_bytes() -> bytes:
    return FIXTURE.read_bytes()


class FakeAbsService:
    """Records every URL in ``calls`` and serves ``body`` for the one expected query."""

    def __init__(self, body: bytes | None = None) -> None:
        self.calls: list[str] = []
        self._body = fixture_bytes() if body is None else body

    @classmethod
    def serving(cls, body: bytes) -> FakeAbsService:
        return cls(body)

    def __call__(self, url: str) -> tuple[bytes, dict[str, str]]:
        self.calls.append(url)
        parts = urllib.parse.urlsplit(url)
        base = urllib.parse.urlunsplit((parts.scheme, parts.netloc, parts.path, "", ""))
        if base != ABS_STATES_QUERY_URL:
            pytest.fail(f"unexpected request {url}")
        params = dict(urllib.parse.parse_qsl(parts.query, keep_blank_values=True))
        if params != EXPECTED_PARAMS:
            pytest.fail(f"unexpected query parameters {params}")
        return self._body, {}
