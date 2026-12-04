import csv
import http.client
import io
import json
import urllib.error
import zipfile
from collections.abc import Callable
from dataclasses import replace
from pathlib import Path

import pytest

from accu_tracker.config import BOUNDARIES_FILENAME, Paths
from accu_tracker.ingest import (
    CKAN_PACKAGE_ID,
    CKAN_PACKAGE_URL,
    REGISTER_URL,
    as_of_from_headers,
    boundaries_resource,
    http_fetch,
    ingest_boundaries,
    ingest_register,
    validate_register_bytes,
)
from accu_tracker.schema import REGISTER_COLUMNS, REGISTER_LAYOUTS
from accu_tracker.sources import SourceRow, read_rows, upsert


def _register_bytes(*rows: str) -> bytes:
    buffer = io.StringIO()
    writer = csv.writer(buffer, lineterminator="\n")
    writer.writerow(list(REGISTER_COLUMNS))
    for project_id in rows:
        writer.writerow([project_id if name == "Project ID" else "" for name in REGISTER_COLUMNS])
    return buffer.getvalue().encode()


def _zip_bytes(member: str = "ACCU_ProjectAreas.shp") -> bytes:
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w") as archive:
        archive.writestr(member, b"x")
    return buffer.getvalue()


REGISTER_BYTES = _register_bytes("ERF1")
ZIP_BYTES = _zip_bytes()
PACKAGE = {
    "result": {
        "resources": [
            {
                "id": "other",
                "url": "https://example.test/other.csv",
                "last_modified": "2020-01-01T00:00:00",
            },
            {
                "id": "f696a1cb-be0c-42cc-8a2b-98d77f923f83",
                "name": "ACCU Scheme Project Areas",
                "url": "https://example.test/accu_projectareas.zip",
                "last_modified": "2026-09-17T05:33:21.302579",
            },
        ]
    }
}


def fake_fetch(url: str) -> tuple[bytes, dict[str, str]]:
    if url == REGISTER_URL:
        return REGISTER_BYTES, {"last-modified": "Tue, 20 Oct 2026 04:08:10 GMT"}
    if url == CKAN_PACKAGE_URL:
        return json.dumps(PACKAGE).encode(), {"content-type": "application/json"}
    if url == "https://example.test/accu_projectareas.zip":
        return ZIP_BYTES, {}
    raise AssertionError(f"unexpected url {url}")


@pytest.fixture
def paths(tmp_path: Path) -> Paths:
    paths = Paths(root=tmp_path / "data")
    paths.ensure_layout()
    return paths


def test_as_of_comes_from_last_modified() -> None:
    assert (
        as_of_from_headers({"last-modified": "Tue, 20 Oct 2026 04:08:10 GMT"}, "x") == "2026-10-20"
    )
    assert as_of_from_headers({}, "2026-10-29") == "2026-10-29"


def test_register_download_writes_snapshot_sidecar_and_sources_row(
    paths: Paths, tmp_path: Path
) -> None:
    sources = tmp_path / "SOURCES.md"
    snapshot = ingest_register(paths, sources_md=sources, fetch=fake_fetch, today="2026-10-29")
    assert snapshot.created is True
    assert snapshot.as_of == "2026-10-20"
    assert (
        snapshot.path == paths.raw / "register" / "2026-10-20" / "accu-scheme-project-register.csv"
    )
    assert snapshot.path.read_bytes() == REGISTER_BYTES
    headers = json.loads((snapshot.path.parent / "headers.json").read_text())
    assert headers["last-modified"].startswith("Tue, 20 Oct 2026")
    [row] = read_rows(sources)
    assert row.source == "CER ACCU Scheme project register"
    assert row.checksum == snapshot.checksum
    assert row.fetch_date == "2026-10-29"
    assert row.licence.startswith("CC BY 4.0")
    assert "2026-10-20" in row.notes


def test_identical_bytes_are_not_stored_twice(paths: Paths, tmp_path: Path) -> None:
    sources = tmp_path / "SOURCES.md"
    first = ingest_register(paths, sources_md=sources, fetch=fake_fetch, today="2026-10-29")

    def later_fetch(url: str) -> tuple[bytes, dict[str, str]]:
        return REGISTER_BYTES, {"last-modified": "Fri, 20 Nov 2026 04:08:10 GMT"}

    second = ingest_register(paths, sources_md=sources, fetch=later_fetch, today="2026-11-21")
    assert second.created is False
    assert second.as_of == first.as_of
    assert [as_of for as_of, _ in paths.register_snapshots()] == ["2026-10-20"]


def test_snapshot_folders_are_append_only(paths: Paths, tmp_path: Path) -> None:
    sources = tmp_path / "SOURCES.md"
    ingest_register(paths, sources_md=sources, fetch=fake_fetch, today="2026-10-29")

    def changed_fetch(url: str) -> tuple[bytes, dict[str, str]]:
        return _register_bytes("ERF1", "ERF2"), {"last-modified": "Tue, 20 Oct 2026 09:00:00 GMT"}

    with pytest.raises(FileExistsError):
        ingest_register(paths, sources_md=sources, fetch=changed_fetch, today="2026-10-29")


def test_from_file_registers_a_local_copy_with_an_explicit_as_of(
    paths: Paths, tmp_path: Path
) -> None:
    local = tmp_path / "register.csv"
    local.write_bytes(REGISTER_BYTES)
    snapshot = ingest_register(
        paths,
        sources_md=tmp_path / "SOURCES.md",
        from_file=local,
        as_of="2026-10-20",
        today="2026-10-29",
    )
    assert snapshot.created is True
    assert snapshot.path.read_bytes() == REGISTER_BYTES
    assert not (snapshot.path.parent / "headers.json").exists()
    with pytest.raises(ValueError, match="as-of"):
        ingest_register(paths, sources_md=tmp_path / "SOURCES.md", from_file=local)


def test_download_without_fetch_is_refused(paths: Paths, tmp_path: Path) -> None:
    with pytest.raises(ValueError, match="--yes"):
        ingest_register(paths, sources_md=tmp_path / "SOURCES.md")


def test_boundaries_download_uses_ckan_last_modified(paths: Paths, tmp_path: Path) -> None:
    sources = tmp_path / "SOURCES.md"
    snapshot = ingest_boundaries(paths, sources_md=sources, fetch=fake_fetch, today="2026-10-29")
    assert snapshot.as_of == "2026-09-17"
    assert snapshot.path == paths.raw / "boundaries" / "2026-09-17" / "accu_projectareas.zip"
    assert snapshot.path.read_bytes() == ZIP_BYTES
    package = json.loads((snapshot.path.parent / "ckan-package-show.json").read_text())
    assert package == PACKAGE
    [row] = read_rows(sources)
    assert row.source == "ACCU Scheme project areas (data.gov.au)"
    assert row.crs == "EPSG:7844"
    assert row.url == f"https://data.gov.au/data/dataset/{CKAN_PACKAGE_ID}"
    [line] = paths.fetch_manifest.read_text().splitlines()
    assert json.loads(line)["url"] == "https://example.test/accu_projectareas.zip"


def test_boundaries_modes_leave_sources_md_byte_identical(paths: Paths, tmp_path: Path) -> None:
    sources = tmp_path / "SOURCES.md"
    local = tmp_path / "accu_projectareas.zip"
    local.write_bytes(ZIP_BYTES)
    ingest_boundaries(
        paths, sources_md=sources, from_file=local, as_of="2026-09-17", today="2026-10-29"
    )
    first = sources.read_bytes()
    ingest_boundaries(paths, sources_md=sources, fetch=fake_fetch, today="2026-11-30")
    assert sources.read_bytes() == first


def _resource_fetch(resource: dict[str, object]) -> object:
    package = {"result": {"resources": [{"id": "e9c694c6", **resource}]}}

    def fetch(url: str) -> tuple[bytes, dict[str, str]]:
        if url == CKAN_PACKAGE_URL:
            return json.dumps(package).encode(), {}
        return ZIP_BYTES, {}

    return fetch


def test_boundaries_null_last_modified_falls_back_to_metadata_then_fetch_date(
    paths: Paths, tmp_path: Path
) -> None:
    sources = tmp_path / "SOURCES.md"
    fetch = _resource_fetch(
        {
            "url": "https://example.test/accu_projectareas.zip",
            "last_modified": None,
            "metadata_modified": "2026-08-01T00:00:00",
        }
    )
    snapshot = ingest_boundaries(paths, sources_md=sources, fetch=fetch, today="2026-10-29")  # type: ignore[arg-type]
    assert snapshot.as_of == "2026-08-01"

    other = Paths(root=tmp_path / "other")
    other.ensure_layout()
    fetch = _resource_fetch(
        {"url": "https://example.test/accu_projectareas.zip", "last_modified": None}
    )
    snapshot = ingest_boundaries(other, sources_md=sources, fetch=fetch, today="2026-10-29")  # type: ignore[arg-type]
    assert snapshot.as_of == "2026-10-29"
    assert [as_of for as_of, _ in other.boundary_snapshots()] == ["2026-10-29"]


PACKAGE_PAGE = f"https://data.gov.au/data/dataset/{CKAN_PACKAGE_ID}"


def _download_url(resource_id: str) -> str:
    return f"{PACKAGE_PAGE}/resource/{resource_id}/download/{BOUNDARIES_FILENAME}"


# The project-areas resource as package_show listed it on 2026-09-17 (beside a WMS link) and on
# 2026-12-04, after data.gov.au replaced it; only the file name in the url stayed the same.
RESOURCE_2026_09_17 = {
    "id": "f696a1cb-be0c-42cc-8a2b-98d77f923f83",
    "name": "ACCU Scheme Project Areas",
    "format": "esri shapefile - zipped",
    "url": _download_url("f696a1cb-be0c-42cc-8a2b-98d77f923f83"),
}
WMS_2026_09_17 = {
    "id": "94cb091d-ac46-4079-b864-3a11063683b2",
    "name": "Area-based Australian Carbon Credit Unit (ACCU) Scheme projects - Preview (WMS)",
    "format": "WMS",
    "url": "https://data.gov.au/geoserver/accu_project_mapping/wms?request=GetCapabilities",
}
RESOURCE_2026_12_04 = {
    "id": "e9c694c6-ec2b-44f9-9c3a-2dcad6cf35a9",
    "name": "accu_projectareas",
    "format": "ZIP",
    "url": _download_url("e9c694c6-ec2b-44f9-9c3a-2dcad6cf35a9"),
}


def _package(*resources: dict[str, str]) -> dict[str, object]:
    return {"result": {"resources": list(resources)}}


@pytest.mark.parametrize(
    ("resources", "expected_id"),
    [
        ((WMS_2026_09_17, RESOURCE_2026_09_17), RESOURCE_2026_09_17["id"]),
        ((RESOURCE_2026_12_04,), RESOURCE_2026_12_04["id"]),
    ],
    ids=["2026-09-17", "2026-12-04"],
)
def test_boundaries_resource_is_found_by_its_download_file_name(
    resources: tuple[dict[str, str], ...], expected_id: str
) -> None:
    assert boundaries_resource(_package(*resources))["id"] == expected_id


def test_boundaries_resource_file_name_ignores_case() -> None:
    resource = {**RESOURCE_2026_12_04, "url": "https://example.test/download/ACCU_ProjectAreas.ZIP"}
    assert boundaries_resource(_package(resource))["id"] == RESOURCE_2026_12_04["id"]


@pytest.mark.parametrize(
    "url",
    [
        "https://example.test/download?file=accu_projectareas.zip",
        "https://example.test/accu_projectareas.zip/preview.csv",
        "https://example.test/download/old_accu_projectareas.zip",
    ],
    ids=["query-string", "middle-segment", "longer-name"],
)
def test_boundaries_resource_needs_the_file_name_as_the_last_path_segment(url: str) -> None:
    with pytest.raises(
        ValueError, match="no resource whose download file is accu_projectareas.zip"
    ):
        boundaries_resource(_package({**RESOURCE_2026_12_04, "url": url}))


def test_missing_boundaries_resource_names_the_file_and_package() -> None:
    with pytest.raises(ValueError, match=CKAN_PACKAGE_ID) as caught:
        boundaries_resource(_package(WMS_2026_09_17))
    assert "accu_projectareas.zip" in str(caught.value)


def test_two_boundaries_resources_are_refused() -> None:
    with pytest.raises(
        ValueError, match="2 resources whose download file is accu_projectareas.zip"
    ):
        boundaries_resource(_package(RESOURCE_2026_09_17, RESOURCE_2026_12_04))


@pytest.mark.parametrize("bad", ["../../../escaped", "None", "2026-1-5", "20261020", ""])
def test_invalid_as_of_is_refused_and_writes_nothing(
    paths: Paths, tmp_path: Path, bad: str
) -> None:
    local = tmp_path / "register.csv"
    local.write_bytes(REGISTER_BYTES)
    sources = tmp_path / "SOURCES.md"
    with pytest.raises(ValueError, match="ISO date"):
        ingest_register(paths, sources_md=sources, from_file=local, as_of=bad)
    assert not sources.exists()
    assert paths.register_snapshots() == []
    assert not (tmp_path / "escaped").exists()


def test_html_register_is_refused_before_anything_is_stored(paths: Paths, tmp_path: Path) -> None:
    def html_fetch(url: str) -> tuple[bytes, dict[str, str]]:
        return b"<!DOCTYPE html><html><body>Please wait</body></html>", {}

    sources = tmp_path / "SOURCES.md"
    with pytest.raises(ValueError, match="header drifted"):
        ingest_register(paths, sources_md=sources, fetch=html_fetch, today="2026-10-29")
    assert paths.register_snapshots() == []
    assert not (paths.raw / "register").exists() or not any((paths.raw / "register").iterdir())
    assert not sources.exists()


def test_truncated_register_is_refused(paths: Paths, tmp_path: Path) -> None:
    local = tmp_path / "register.csv"
    local.write_bytes(REGISTER_BYTES[:40])
    with pytest.raises(ValueError, match="header drifted"):
        ingest_register(
            paths, sources_md=tmp_path / "SOURCES.md", from_file=local, as_of="2026-10-20"
        )
    assert paths.register_snapshots() == []


def test_truncated_register_with_a_full_header_is_refused(paths: Paths, tmp_path: Path) -> None:
    local = tmp_path / "register.csv"
    local.write_bytes(REGISTER_BYTES + b"partial,row")
    with pytest.raises(ValueError, match="truncated"):
        ingest_register(
            paths, sources_md=tmp_path / "SOURCES.md", from_file=local, as_of="2026-10-20"
        )
    assert paths.register_snapshots() == []


@pytest.mark.parametrize("layout", list(REGISTER_LAYOUTS.values()), ids=list(REGISTER_LAYOUTS))
def test_every_known_layout_with_a_complete_row_is_valid(layout: tuple[str, ...]) -> None:
    buffer = io.StringIO()
    writer = csv.writer(buffer, lineterminator="\n")
    writer.writerow(list(layout))
    writer.writerow(["ERF1" if name == "Project ID" else "" for name in layout])
    validate_register_bytes(buffer.getvalue().encode())


def test_cp1252_register_is_stored_byte_identical(paths: Paths, tmp_path: Path) -> None:
    data = _register_bytes("ERF1-X").replace(b"-X", b"\x96")
    with pytest.raises(UnicodeDecodeError):
        data.decode("utf-8")
    local = tmp_path / "register.csv"
    local.write_bytes(data)
    snapshot = ingest_register(
        paths, sources_md=tmp_path / "SOURCES.md", from_file=local, as_of="2026-10-20"
    )
    assert snapshot.path.read_bytes() == data


@pytest.mark.parametrize(
    ("body", "message"),
    [
        (b"<html>not a zip</html>", "not a zip"),
        (_zip_bytes("something_else.shp"), "no ACCU_ProjectAreas.shp"),
    ],
)
def test_bad_boundaries_download_is_refused(
    paths: Paths, tmp_path: Path, body: bytes, message: str
) -> None:
    local = tmp_path / "areas.zip"
    local.write_bytes(body)
    sources = tmp_path / "SOURCES.md"
    with pytest.raises(ValueError, match=message):
        ingest_boundaries(paths, sources_md=sources, from_file=local, as_of="2026-09-17")
    assert paths.boundary_snapshots() == []
    assert not sources.exists()


MANIFEST_KEYS = {"dataset", "as_of", "fetched_on", "url", "checksum", "path", "created"}


def _manifest_lines(paths: Paths) -> list[dict[str, object]]:
    text = paths.fetch_manifest.read_text(encoding="utf-8")
    return [json.loads(line) for line in text.splitlines()]


def _new_register_fetch(url: str) -> tuple[bytes, dict[str, str]]:
    return _register_bytes("ERF1", "ERF2"), {"last-modified": "Fri, 20 Nov 2026 04:08:10 GMT"}


def _new_boundaries_bytes() -> bytes:
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w") as archive:
        archive.writestr("ACCU_ProjectAreas.shp", b"y")
    return buffer.getvalue()


def _new_boundaries_fetch(url: str) -> tuple[bytes, dict[str, str]]:
    if url == CKAN_PACKAGE_URL:
        resource = PACKAGE["result"]["resources"][1]
        package = {"result": {"resources": [{**resource, "last_modified": "2026-10-17T00:00:00"}]}}
        return json.dumps(package).encode(), {}
    return _new_boundaries_bytes(), {}


INGESTS = {
    "register": (ingest_register, "CER ACCU Scheme project register"),
    "boundaries": (ingest_boundaries, "ACCU Scheme project areas (data.gov.au)"),
}
NEW_FETCH: dict[str, Callable[[str], tuple[bytes, dict[str, str]]]] = {
    "register": _new_register_fetch,
    "boundaries": _new_boundaries_fetch,
}


@pytest.mark.parametrize("dataset", ["register", "boundaries"])
def test_every_fetch_appends_one_manifest_line(paths: Paths, tmp_path: Path, dataset: str) -> None:
    ingest, _ = INGESTS[dataset]
    sources = tmp_path / "SOURCES.md"
    snapshot = ingest(paths, sources_md=sources, fetch=fake_fetch, today="2026-10-29")
    [entry] = _manifest_lines(paths)
    assert set(entry) == MANIFEST_KEYS
    assert entry["dataset"] == dataset
    assert entry["as_of"] == snapshot.as_of
    assert entry["fetched_on"] == "2026-10-29"
    assert entry["checksum"] == snapshot.checksum
    assert entry["created"] is True
    assert entry["path"] == snapshot.path.relative_to(paths.root).as_posix()

    again = ingest(paths, sources_md=sources, fetch=fake_fetch, today="2026-10-30")
    assert again.created is False
    lines = _manifest_lines(paths)
    assert len(lines) == 2
    assert lines[1]["created"] is False
    assert lines[1]["fetched_on"] == "2026-10-30"
    assert all(set(line) == MANIFEST_KEYS for line in lines)


@pytest.mark.parametrize("dataset", ["register", "boundaries"])
def test_unchanged_terms_leave_sources_md_untouched(
    paths: Paths, tmp_path: Path, dataset: str
) -> None:
    ingest, _ = INGESTS[dataset]
    sources = tmp_path / "SOURCES.md"
    first = ingest(paths, sources_md=sources, fetch=fake_fetch, today="2026-10-29")
    before = sources.read_bytes()
    second = ingest(paths, sources_md=sources, fetch=NEW_FETCH[dataset], today="2026-11-21")
    assert second.created is True
    assert second.checksum != first.checksum
    assert sources.read_bytes() == before
    assert len(_manifest_lines(paths)) == 2


@pytest.mark.parametrize("dataset", ["register", "boundaries"])
@pytest.mark.parametrize("other_only", [False, True])
def test_new_dataset_gets_a_sources_row(
    paths: Paths, tmp_path: Path, dataset: str, other_only: bool
) -> None:
    ingest, source = INGESTS[dataset]
    sources = tmp_path / "SOURCES.md"
    if other_only:
        upsert(sources, SourceRow("Other data", "u", "l", "2026-01-01", "c", "n/a", "true", "n"))
    ingest(paths, sources_md=sources, fetch=fake_fetch, today="2026-10-29")
    rows = {row.source: row for row in read_rows(sources)}
    assert source in rows
    assert rows[source].fetch_date == "2026-10-29"
    assert ("Other data" in rows) is other_only


@pytest.mark.parametrize("dataset", ["register", "boundaries"])
@pytest.mark.parametrize("field", ["licence", "url"])
def test_changed_terms_update_the_sources_row(
    paths: Paths, tmp_path: Path, dataset: str, field: str
) -> None:
    ingest, source = INGESTS[dataset]
    reference = Paths(root=tmp_path / "reference")
    reference.ensure_layout()
    ref_sources = tmp_path / "ref.md"
    ingest(reference, sources_md=ref_sources, fetch=fake_fetch, today="2026-10-29")
    [current] = read_rows(ref_sources)

    sources = tmp_path / "SOURCES.md"
    upsert(sources, replace(current, **{field: "stale value"}))
    ingest(paths, sources_md=sources, fetch=fake_fetch, today="2026-10-29")
    [row] = read_rows(sources)
    assert row.source == source
    assert getattr(row, field) == getattr(current, field)


def test_failed_validation_writes_no_manifest(paths: Paths, tmp_path: Path) -> None:
    def html_fetch(url: str) -> tuple[bytes, dict[str, str]]:
        return b"<!DOCTYPE html><html><body>Please wait</body></html>", {}

    with pytest.raises(ValueError, match="header drifted"):
        ingest_register(paths, sources_md=tmp_path / "SOURCES.md", fetch=html_fetch)
    assert not paths.fetch_manifest.exists()


class FakeResponse:
    """Minimal stand-in for the object ``urlopen`` returns."""

    def __init__(
        self,
        body: bytes,
        headers: dict[str, str] | None = None,
        read_error: Exception | None = None,
    ) -> None:
        self._body = body
        self.headers = headers or {}
        self._read_error = read_error

    def __enter__(self) -> "FakeResponse":
        return self

    def __exit__(self, *exc: object) -> None:
        return None

    def read(self) -> bytes:
        if self._read_error is not None:
            raise self._read_error
        return self._body


def _scripted_opener(
    outcomes: list[Exception | FakeResponse],
) -> tuple[Callable[..., FakeResponse], list[tuple[str, float]]]:
    calls: list[tuple[str, float]] = []

    def opener(url: str, timeout: float) -> FakeResponse:
        calls.append((url, timeout))
        if len(calls) > len(outcomes):
            pytest.fail(f"opener called {len(calls)} times but only {len(outcomes)} were scripted")
        outcome = outcomes[len(calls) - 1]
        if isinstance(outcome, Exception):
            raise outcome
        return outcome

    return opener, calls


def _http_error(url: str, code: int) -> urllib.error.HTTPError:
    return urllib.error.HTTPError(url, code, "scripted", None, None)  # type: ignore[arg-type]


FETCH_URL = "https://example.invalid/register.csv"


def test_http_fetch_retries_5xx_then_succeeds() -> None:
    opener, calls = _scripted_opener(
        [_http_error(FETCH_URL, 503), _http_error(FETCH_URL, 503), FakeResponse(b"ok")]
    )
    sleeps: list[float] = []
    body, _ = http_fetch(FETCH_URL, opener=opener, sleep=sleeps.append)
    assert body == b"ok"
    assert len(calls) == 3
    assert sleeps == [1.0, 2.0]


def test_http_fetch_timeout_every_call_raises_after_three_calls() -> None:
    opener, calls = _scripted_opener([TimeoutError(), TimeoutError(), TimeoutError()])
    sleeps: list[float] = []
    with pytest.raises(OSError, match=FETCH_URL):
        http_fetch(FETCH_URL, opener=opener, sleep=sleeps.append)
    assert len(calls) == 3
    assert len(sleeps) == 2


def test_http_fetch_url_error_wrapping_timeout_is_retried() -> None:
    opener, calls = _scripted_opener([urllib.error.URLError(TimeoutError()) for _ in range(3)])
    sleeps: list[float] = []
    with pytest.raises(OSError, match=FETCH_URL):
        http_fetch(FETCH_URL, opener=opener, sleep=sleeps.append)
    assert len(calls) == 3
    assert len(sleeps) == 2


def test_http_fetch_404_fails_at_once() -> None:
    opener, calls = _scripted_opener([_http_error(FETCH_URL, 404)])
    sleeps: list[float] = []
    with pytest.raises(urllib.error.HTTPError):
        http_fetch(FETCH_URL, opener=opener, sleep=sleeps.append)
    assert len(calls) == 1
    assert sleeps == []


def test_http_fetch_short_body_raises_oserror_naming_url() -> None:
    opener, calls = _scripted_opener([FakeResponse(b"abc", {"Content-Length": "10"})])
    sleeps: list[float] = []
    with pytest.raises(OSError, match=FETCH_URL):
        http_fetch(FETCH_URL, opener=opener, sleep=sleeps.append)
    assert len(calls) == 1
    assert sleeps == []


def test_http_fetch_incomplete_read_raises_oserror_naming_url() -> None:
    error = http.client.IncompleteRead(b"abc", 7)
    opener, calls = _scripted_opener([FakeResponse(b"", {"Content-Length": "10"}, error)])
    sleeps: list[float] = []
    with pytest.raises(OSError, match=FETCH_URL) as excinfo:
        http_fetch(FETCH_URL, opener=opener, sleep=sleeps.append)
    assert excinfo.value.__cause__ is error
    assert len(calls) == 1
    assert sleeps == []


@pytest.mark.parametrize("headers", [{}, {"Content-Length": "x"}])
def test_http_fetch_without_or_with_bad_content_length_returns_body(
    headers: dict[str, str],
) -> None:
    opener, _ = _scripted_opener([FakeResponse(b"abc", headers)])
    body, _ = http_fetch(FETCH_URL, opener=opener, sleep=[].append)
    assert body == b"abc"


def test_http_fetch_lowercases_header_names() -> None:
    opener, _ = _scripted_opener(
        [FakeResponse(b"abc", {"Content-Length": "3", "Last-Modified": "x"})]
    )
    _, headers = http_fetch(FETCH_URL, opener=opener, sleep=[].append)
    assert headers == {"content-length": "3", "last-modified": "x"}
