"""A fake of the WA Offsets Register ArcGIS service for tests (not a test module).

``FakeService`` is a ``Fetch`` callable: it records every requested URL, answers the count
request and page requests from prepared bodies, and fails the test on any other request.
Nothing here opens a socket.
"""

from __future__ import annotations

import json
import urllib.parse
from collections.abc import Callable
from pathlib import Path
from typing import Any

import pytest

from accu_tracker.offsets import OFFSETS_QUERY_URL

FIXTURES_OFFSETS = Path(__file__).parent / "fixtures" / "offsets"
FIXTURE_PAGE_SIZE = 8

type PageBody = Callable[[int, int], bytes]


def compact(value: Any) -> bytes:
    """Compact JSON bytes, the shape the service sends."""
    return json.dumps(value, separators=(",", ":"), ensure_ascii=False).encode("utf-8")


def fixture_pages(snapshot: str = "2026-10-15") -> list[dict[str, Any]]:
    """The parsed ``page-NNNN.json`` files of a fixture snapshot, in order."""
    folder = FIXTURES_OFFSETS / snapshot
    return [json.loads(path.read_bytes()) for path in sorted(folder.glob("page-*.json"))]


def fixture_page_bytes(snapshot: str = "2026-10-15") -> list[bytes]:
    folder = FIXTURES_OFFSETS / snapshot
    return [path.read_bytes() for path in sorted(folder.glob("page-*.json"))]


class FakeService:
    """Records every URL in ``calls`` and serves count and page requests."""

    def __init__(self, count_body: bytes, page_body: PageBody) -> None:
        self.calls: list[str] = []
        self._count_body = count_body
        self._page_body = page_body
        self._raw: dict[int, bytes] = {}

    @classmethod
    def from_fixture(cls, snapshot: str = "2026-10-15") -> FakeService:
        """Serve the fixture's page files byte for byte (page size 8, offsets 0 and 8)."""
        folder = FIXTURES_OFFSETS / snapshot
        bodies = fixture_page_bytes(snapshot)
        count_body = (folder / "count.json").read_bytes()

        def page_body(offset: int, size: int) -> bytes:
            if size != FIXTURE_PAGE_SIZE or offset % FIXTURE_PAGE_SIZE:
                pytest.fail(f"unexpected page request offset={offset} size={size}")
            index = offset // FIXTURE_PAGE_SIZE
            if index >= len(bodies):
                pytest.fail(f"no fixture page at offset {offset}")
            return bodies[index]

        return cls(count_body, page_body)

    @classmethod
    def from_pages(cls, pages: list[dict[str, Any]], count: int, page_size: int) -> FakeService:
        """Serve ``pages`` (dicts, serialised compactly) at offsets 0, N, 2N, ..."""
        bodies = [compact(page) for page in pages]

        def page_body(offset: int, size: int) -> bytes:
            if size != page_size or offset % page_size:
                pytest.fail(f"unexpected page request offset={offset} size={size}")
            index = offset // page_size
            if index >= len(bodies):
                pytest.fail(f"no prepared page at offset {offset}")
            return bodies[index]

        return cls(compact({"count": count}), page_body)

    @classmethod
    def sliced(cls, snapshot: str = "2026-10-15", count: int | None = None) -> FakeService:
        """Build any page on demand from the fixture's features.

        The envelope is copied from fixture page 1. ``exceededTransferLimit`` is true only
        when more features remain. ``count`` defaults to the number of fixture features.
        """
        pages = fixture_pages(snapshot)
        features = [feature for page in pages for feature in page["features"]]
        envelope = {
            key: value
            for key, value in pages[0].items()
            if key not in ("features", "exceededTransferLimit")
        }

        def page_body(offset: int, size: int) -> bytes:
            page = dict(envelope)
            page["features"] = features[offset : offset + size]
            if offset + size < len(features):
                page["exceededTransferLimit"] = True
            return compact(page)

        total = len(features) if count is None else count
        return cls(compact({"count": total}), page_body)

    def with_raw(self, index: int, body: bytes) -> FakeService:
        """Return ``body`` verbatim for the request at 0-based position ``index``."""
        self._raw[index] = body
        return self

    def params(self) -> list[dict[str, str]]:
        """The decoded query of every recorded call."""
        return [
            dict(urllib.parse.parse_qsl(urllib.parse.urlsplit(url).query, keep_blank_values=True))
            for url in self.calls
        ]

    def __call__(self, url: str) -> tuple[bytes, dict[str, str]]:
        index = len(self.calls)
        self.calls.append(url)
        if index in self._raw:
            return self._raw[index], {}
        parts = urllib.parse.urlsplit(url)
        if f"{parts.scheme}://{parts.netloc}{parts.path}" != OFFSETS_QUERY_URL:
            pytest.fail(f"unexpected request {url}")
        query = dict(urllib.parse.parse_qsl(parts.query, keep_blank_values=True))
        if query.get("returnCountOnly") == "true":
            return self._count_body, {}
        try:
            offset = int(query["resultOffset"])
            size = int(query["resultRecordCount"])
        except (KeyError, ValueError):
            pytest.fail(f"unexpected request {url}")
        return self._page_body(offset, size), {}
