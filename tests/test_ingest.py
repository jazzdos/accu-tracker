import csv
import io
import json
import zipfile
from pathlib import Path

import pytest

from accu_tracker.config import Paths
from accu_tracker.ingest import (
    BOUNDARIES_RESOURCE_ID,
    CKAN_PACKAGE_URL,
    REGISTER_URL,
    as_of_from_headers,
    ingest_boundaries,
    ingest_register,
)
from accu_tracker.schema import REGISTER_COLUMNS
from accu_tracker.sources import read_rows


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
                "id": BOUNDARIES_RESOURCE_ID,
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
    assert row.url == "https://example.test/accu_projectareas.zip"


def _resource_fetch(resource: dict[str, object]) -> object:
    package = {"result": {"resources": [{"id": BOUNDARIES_RESOURCE_ID, **resource}]}}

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
            "url": "https://example.test/a.zip",
            "last_modified": None,
            "metadata_modified": "2026-08-01T00:00:00",
        }
    )
    snapshot = ingest_boundaries(paths, sources_md=sources, fetch=fetch, today="2026-10-29")  # type: ignore[arg-type]
    assert snapshot.as_of == "2026-08-01"

    other = Paths(root=tmp_path / "other")
    other.ensure_layout()
    fetch = _resource_fetch({"url": "https://example.test/a.zip", "last_modified": None})
    snapshot = ingest_boundaries(other, sources_md=sources, fetch=fetch, today="2026-10-29")  # type: ignore[arg-type]
    assert snapshot.as_of == "2026-10-29"
    assert [as_of for as_of, _ in other.boundary_snapshots()] == ["2026-10-29"]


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
