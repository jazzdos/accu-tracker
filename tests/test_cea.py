"""Per-project CEA snapshot storage: append-only, deduplicated per project by SHA-256."""

from __future__ import annotations

import csv
import http.client
import io
import json
import shutil
import tempfile
import urllib.error
import zipfile
from collections.abc import Collection, Sequence
from email.message import Message
from pathlib import Path

import geopandas as gpd
import pyogrio
import pyproj
import pytest
from shapely.geometry import LineString, Polygon, box
from shapely.geometry.base import BaseGeometry

from accu_tracker import s2_trend
from accu_tracker.boundaries import curate
from accu_tracker.cea import (
    CEA_EXCEPTIONS,
    CEA_LICENCE,
    CEA_SOURCE,
    CEA_URL_TEMPLATE,
    CeaResult,
    curate_cea,
    ingest_cea,
    latest_register_urls,
    read_cea,
    subset_project_ids,
)
from accu_tracker.cli import main
from accu_tracker.config import Paths
from accu_tracker.export import cea_redistributable
from accu_tracker.ingest import Fetch, Snapshot, existing_checksums, store_project_snapshot
from accu_tracker.schema import REGISTER_COLUMNS
from accu_tracker.sources import SourceRow, read_rows, upsert
from tests.fixture_root import (
    BOUNDARIES_AS_OF,
    BOUNDARIES_FILENAME,
    boundary_frame,
    write_boundary_zip,
)


def zip_bytes(member: str = "x.shp", payload: bytes = b"x") -> bytes:
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w") as archive:
        archive.writestr(member, payload)
    return buffer.getvalue()


@pytest.fixture
def paths(tmp_path: Path) -> Paths:
    layout = Paths(root=tmp_path / "data")
    layout.ensure_layout()
    return layout


def store_cea(paths: Paths, as_of: str, project_id: str, data: bytes) -> Snapshot:
    return store_project_snapshot(paths, "cea", as_of, project_id, data, f"{project_id}.zip")


def tree(root: Path) -> list[str]:
    return sorted(str(path.relative_to(root)) for path in root.rglob("*"))


def test_cea_snapshots_absent_is_empty(paths: Paths) -> None:
    assert paths.cea_snapshots("ERF1") == []


def test_cea_snapshots_lists_one_project_oldest_first(paths: Paths) -> None:
    store_cea(paths, "2026-11-01", "ERF1", zip_bytes(payload=b"b"))
    store_cea(paths, "2026-10-01", "ERF1", zip_bytes(payload=b"a"))
    store_cea(paths, "2026-10-01", "ERF2", zip_bytes(payload=b"c"))
    found = paths.cea_snapshots("ERF1")
    assert [as_of for as_of, _ in found] == ["2026-10-01", "2026-11-01"]
    assert all(path.name == "ERF1.zip" for _, path in found)


def test_first_write_creates_file(paths: Paths) -> None:
    data = zip_bytes()
    snapshot = store_cea(paths, "2026-11-01", "ERF1", data)
    assert snapshot.created is True
    assert snapshot.dataset == "cea"
    assert snapshot.as_of == "2026-11-01"
    assert snapshot.path == paths.cea_dir / "2026-11-01" / "ERF1.zip"
    assert snapshot.path.read_bytes() == data


def test_identical_bytes_later_are_not_rewritten(paths: Paths) -> None:
    data = zip_bytes()
    first = store_cea(paths, "2026-10-01", "ERF1", data)
    before = tree(paths.root)
    again = store_cea(paths, "2026-11-01", "ERF1", data)
    assert again.created is False
    assert again.as_of == "2026-10-01"
    assert again.path == first.path
    assert again.checksum == first.checksum
    assert tree(paths.root) == before


def test_changed_bytes_new_as_of_leaves_old_file(paths: Paths) -> None:
    old = zip_bytes(payload=b"old")
    first = store_cea(paths, "2026-10-01", "ERF1", old)
    store_cea(paths, "2026-10-01", "ERF2", zip_bytes(payload=b"other"))
    new = store_cea(paths, "2026-11-01", "ERF1", zip_bytes(payload=b"new"))
    assert new.created is True
    assert first.path.read_bytes() == old
    assert tree(paths.cea_dir / "2026-11-01") == ["ERF1.zip"]


def test_changed_bytes_same_as_of_raises(paths: Paths) -> None:
    old = zip_bytes(payload=b"old")
    first = store_cea(paths, "2026-10-01", "ERF1", old)
    with pytest.raises(FileExistsError, match="append-only"):
        store_cea(paths, "2026-10-01", "ERF1", zip_bytes(payload=b"new"))
    assert first.path.read_bytes() == old
    assert tree(paths.cea_dir / "2026-10-01") == ["ERF1.zip"]


def test_two_projects_share_an_as_of_folder(paths: Paths) -> None:
    store_cea(paths, "2026-11-01", "ERF1", zip_bytes(payload=b"a"))
    store_cea(paths, "2026-11-01", "ERF2", zip_bytes(payload=b"b"))
    assert tree(paths.cea_dir / "2026-11-01") == ["ERF1.zip", "ERF2.zip"]


@pytest.mark.parametrize("project_id", ["../x", "a/b", "", "a b"])
def test_bad_project_id_rejected(paths: Paths, project_id: str) -> None:
    with pytest.raises(ValueError, match="project_id"):
        store_cea(paths, "2026-11-01", project_id, zip_bytes())
    assert not paths.cea_dir.exists()


@pytest.mark.parametrize("as_of", ["2026-13-40", "20261101"])
def test_bad_as_of_rejected(paths: Paths, as_of: str) -> None:
    with pytest.raises(ValueError, match="as-of"):
        store_cea(paths, as_of, "ERF1", zip_bytes())
    assert not paths.cea_dir.exists()


def test_other_datasets_rejected(paths: Paths) -> None:
    with pytest.raises(ValueError, match="cea"):
        store_project_snapshot(paths, "register", "2026-11-01", "ERF1", b"x", "ERF1.zip")


def test_existing_checksums_rejects_cea(paths: Paths) -> None:
    with pytest.raises(ValueError, match="store_project_snapshot"):
        existing_checksums(paths, "cea")


# --- ingest_cea -------------------------------------------------------------------------

REGISTER_NAME = "accu-scheme-project-register.csv"
CEA_COLUMN = "Carbon Estimation Area mapping file URL"
LAST_MODIFIED = {"last-modified": "Tue, 20 Oct 2026 04:08:10 GMT"}
REPO_SOURCES = Path(__file__).resolve().parents[1] / "data" / "SOURCES.md"
SPIKE_NOTE = Path(__file__).resolve().parents[1] / "docs/research/2026-10-30-cea-zip-format.md"


def cea_url(project_id: str) -> str:
    return f"https://cer.gov.au/sites/default/files/projectFiles/{project_id}_CEA.zip"


def write_register(
    paths: Paths, as_of: str, urls: dict[str, str], columns: list[str] | None = None
) -> Path:
    """A synthetic register snapshot with only Project ID and the CEA URL column filled."""
    header = list(REGISTER_COLUMNS) if columns is None else columns
    folder = paths.register_dir / as_of
    folder.mkdir(parents=True, exist_ok=True)
    target = folder / REGISTER_NAME
    with target.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.writer(handle, lineterminator="\n")
        writer.writerow(header)
        for project_id, url in urls.items():
            values = {"Project ID": project_id, CEA_COLUMN: url}
            writer.writerow([values.get(name, "") for name in header])
    return target


class RecordingFetch:
    """Fake fetch: serves per-URL zip bytes, records calls and fails on an unknown URL."""

    def __init__(self, bodies: dict[str, bytes], headers: dict[str, str] | None = None) -> None:
        self.bodies = bodies
        self.headers = LAST_MODIFIED if headers is None else headers
        self.calls: list[str] = []

    def __call__(self, url: str) -> tuple[bytes, dict[str, str]]:
        self.calls.append(url)
        if url not in self.bodies:
            pytest.fail(f"unexpected fetch of {url}")
        return self.bodies[url], dict(self.headers)


def bodies_for(*project_ids: str) -> dict[str, bytes]:
    return {cea_url(pid): zip_bytes(payload=pid.encode()) for pid in project_ids}


def run(
    paths: Paths,
    sources: Path,
    fetch: Fetch | None,
    ids: Collection[str],
    today: str = "2026-11-02",
) -> CeaResult:
    return ingest_cea(paths, sources_md=sources, fetch=fetch, project_ids=ids, today=today)


def manifest_lines(paths: Paths) -> list[dict[str, object]]:
    text = paths.fetch_manifest.read_text(encoding="utf-8")
    return [json.loads(line) for line in text.splitlines()]


def mtimes(root: Path) -> dict[str, tuple[bytes, int]]:
    return {
        str(p.relative_to(root)): (p.read_bytes(), p.stat().st_mtime_ns)
        for p in sorted(root.rglob("*"))
        if p.is_file()
    }


SUBSET = ["ERF1", "ERF2", "ERF3"]


def seed_register(paths: Paths) -> None:
    urls = {pid: cea_url(pid) for pid in SUBSET}
    urls["OTHER1"] = cea_url("OTHER1")
    urls["ERF4"] = "n/a"
    write_register(paths, "2026-10-20", urls)


def test_latest_register_urls_reads_a_cp1252_snapshot(paths: Paths) -> None:
    target = write_register(paths, "2026-10-20", {"ERF1": cea_url("ERF1")})
    cells = ["ERF2-X" if name == "Project Name" else "" for name in REGISTER_COLUMNS]
    line = ",".join(cells).encode().replace(b"ERF2-X", b"\x96") + b"\n"
    with target.open("ab") as handle:
        handle.write(line)
    with pytest.raises(UnicodeDecodeError):
        target.read_bytes().decode("utf-8")
    assert latest_register_urls(paths) == {"ERF1": cea_url("ERF1")}


def test_fetches_exactly_the_subset_urls(paths: Paths, tmp_path: Path) -> None:
    seed_register(paths)
    fetch = RecordingFetch(bodies_for("ERF1", "ERF2", "ERF3"))
    result = run(paths, tmp_path / "S.md", fetch, [*SUBSET, "ERF4"])
    assert fetch.calls == [cea_url(pid) for pid in SUBSET]
    assert tree(paths.cea_dir / "2026-10-20") == ["ERF1.zip", "ERF2.zip", "ERF3.zip"]
    lines = manifest_lines(paths)
    assert [line["dataset"] for line in lines] == ["cea"] * 3
    assert [line["url"] for line in lines] == [cea_url(pid) for pid in SUBSET]
    assert result.without_url == 1
    assert result.created == 3
    assert result.unchanged == 0
    assert [s.path.stem for s in result.snapshots] == SUBSET


@pytest.mark.parametrize(
    "bad",
    [
        "https://example.com/X_CEA.zip",
        "https://cer.gov.au.evil.test/X_CEA.zip",
        "http://cer.gov.au/x.zip",
        "https://user@evil.test/x.zip",
        "ftp://cer.gov.au/x.zip",
    ],
)
def test_bad_url_aborts_before_any_fetch(paths: Paths, tmp_path: Path, bad: str) -> None:
    write_register(paths, "2026-10-20", {"ERF1": cea_url("ERF1"), "BAD1": bad})
    fetch = RecordingFetch(bodies_for("ERF1"))
    with pytest.raises(ValueError, match="BAD1") as excinfo:
        run(paths, tmp_path / "S.md", fetch, ["ERF1", "BAD1"])
    assert bad in str(excinfo.value)
    assert fetch.calls == []
    assert not paths.cea_dir.exists()


def test_bad_url_on_a_non_subset_project_is_ignored(paths: Paths, tmp_path: Path) -> None:
    write_register(
        paths, "2026-10-20", {"ERF1": cea_url("ERF1"), "OTHER1": "https://example.com/x.zip"}
    )
    fetch = RecordingFetch(bodies_for("ERF1"))
    result = run(paths, tmp_path / "S.md", fetch, ["ERF1"])
    assert fetch.calls == [cea_url("ERF1")]
    assert result.created == 1


def test_rerun_with_identical_bytes_changes_nothing(paths: Paths, tmp_path: Path) -> None:
    seed_register(paths)
    sources = tmp_path / "S.md"
    fetch = RecordingFetch(bodies_for(*SUBSET))
    run(paths, sources, fetch, SUBSET)
    before_files = mtimes(paths.cea_dir)
    before_sources = sources.read_bytes()
    again = run(paths, sources, fetch, SUBSET, today="2026-11-03")
    assert [s.created for s in again.snapshots] == [False] * 3
    assert again.unchanged == 3
    assert mtimes(paths.cea_dir) == before_files
    assert sources.read_bytes() == before_sources
    assert len(manifest_lines(paths)) == 6


def test_changed_zip_with_later_last_modified_lands_in_new_folder(
    paths: Paths, tmp_path: Path
) -> None:
    seed_register(paths)
    sources = tmp_path / "S.md"
    bodies = bodies_for(*SUBSET)
    run(paths, sources, RecordingFetch(bodies), SUBSET)
    before = mtimes(paths.cea_dir / "2026-10-20")
    bodies[cea_url("ERF2")] = zip_bytes(payload=b"changed")
    later = {"last-modified": "Tue, 01 Dec 2026 00:00:00 GMT"}
    result = run(paths, sources, RecordingFetch(bodies, later), SUBSET, today="2026-12-02")
    assert tree(paths.cea_dir / "2026-12-01") == ["ERF2.zip"]
    assert [s.created for s in result.snapshots] == [False, True, False]
    assert mtimes(paths.cea_dir / "2026-10-20") == before


def test_non_zip_response_fails_without_storing_or_logging(paths: Paths, tmp_path: Path) -> None:
    seed_register(paths)
    bodies = bodies_for(*SUBSET)
    bodies[cea_url("ERF2")] = b"<html>"
    with pytest.raises(ValueError, match="ERF2"):
        run(paths, tmp_path / "S.md", RecordingFetch(bodies), SUBSET)
    assert tree(paths.cea_dir / "2026-10-20") == ["ERF1.zip"]
    lines = manifest_lines(paths)
    assert [line["path"] for line in lines] == ["raw/cea/2026-10-20/ERF1.zip"]


class FailingFetch:
    """Serves zips until ``fail_url``, then raises ``error``."""

    def __init__(self, bodies: dict[str, bytes], fail_url: str, error: Exception) -> None:
        self.inner = RecordingFetch(bodies)
        self.fail_url = fail_url
        self.error = error

    def __call__(self, url: str) -> tuple[bytes, dict[str, str]]:
        if url == self.fail_url:
            raise self.error
        return self.inner(url)


@pytest.mark.parametrize(
    "error",
    [
        urllib.error.HTTPError(cea_url("ERF2"), 404, "Not Found", Message(), None),
        urllib.error.URLError("no route"),
        TimeoutError("timed out"),
        http.client.IncompleteRead(b"x"),
    ],
)
def test_fetch_error_names_project_and_url_and_keeps_earlier_work(
    paths: Paths, tmp_path: Path, error: Exception
) -> None:
    seed_register(paths)
    fetch = FailingFetch(bodies_for(*SUBSET), cea_url("ERF2"), error)
    seen: list[str] = []
    with pytest.raises(ValueError, match="ERF2") as raised:
        ingest_cea(
            paths,
            sources_md=tmp_path / "S.md",
            fetch=fetch,
            project_ids=SUBSET,
            today="2026-11-02",
            progress=lambda snapshot: seen.append(snapshot.path.stem),
        )
    assert cea_url("ERF2") in str(raised.value)
    assert seen == ["ERF1"]
    assert [line["path"] for line in manifest_lines(paths)] == ["raw/cea/2026-10-20/ERF1.zip"]


def test_progress_is_called_once_per_project_in_order(paths: Paths, tmp_path: Path) -> None:
    seed_register(paths)
    seen: list[str] = []
    ingest_cea(
        paths,
        sources_md=tmp_path / "S.md",
        fetch=RecordingFetch(bodies_for(*SUBSET)),
        project_ids=SUBSET,
        today="2026-11-02",
        progress=lambda snapshot: seen.append(snapshot.path.stem),
    )
    assert seen == SUBSET


def test_cli_fetch_error_prints_earlier_lines_then_a_clean_error(
    tmp_path: Path, capsys: pytest.CaptureFixture[str], monkeypatch: pytest.MonkeyPatch
) -> None:
    layout = Paths(root=tmp_path)
    layout.ensure_layout()
    write_register(layout, "2026-10-20", {"ERF1": cea_url("ERF1"), "ERF2": cea_url("ERF2")})
    error = urllib.error.HTTPError(cea_url("ERF2"), 404, "Not Found", Message(), None)
    fetch = FailingFetch(bodies_for("ERF1", "ERF2"), cea_url("ERF2"), error)
    monkeypatch.setattr("accu_tracker.cli.http_fetch", fetch)
    monkeypatch.setattr("accu_tracker.cli.subset_project_ids", lambda paths: {"ERF1", "ERF2"})
    code = main(
        [
            "--data-root",
            str(tmp_path),
            "ingest",
            "cea",
            "--yes",
            "--sources",
            str(tmp_path / "S.md"),
        ]
    )
    captured = capsys.readouterr()
    assert code == 1
    assert "cea 2026-10-20 stored ERF1:" in captured.out
    assert "ERF2" in captured.err
    assert cea_url("ERF2") in captured.err


def test_sources_row_is_added_once_with_the_spike_licence(paths: Paths, tmp_path: Path) -> None:
    seed_register(paths)
    sources = tmp_path / "S.md"
    # Drop any CEA_SOURCE row so the test does not depend on the repo's later state.
    marker = f"| {CEA_SOURCE} |"
    lines = REPO_SOURCES.read_text(encoding="utf-8").splitlines(keepends=True)
    sources.write_text("".join(x for x in lines if not x.startswith(marker)), encoding="utf-8")
    spike = next(
        r
        for r in read_rows(REPO_SOURCES)
        if r.source.startswith("CER Carbon Estimation Area zip (spike")
    )
    count = len(read_rows(sources))
    fetch = RecordingFetch(bodies_for(*SUBSET))
    run(paths, sources, fetch, SUBSET)
    rows = read_rows(sources)
    assert len(rows) == count + 1
    row = next(r for r in rows if r.source == CEA_SOURCE)
    assert row.licence == CEA_LICENCE == spike.licence
    assert row.url == CEA_URL_TEMPLATE
    # A first fetch with no row records false; the repo rows were later set true by decision.
    assert row.redistribute_public == "false"
    assert row.crs == "EPSG:7844"
    note = SPIKE_NOTE.read_text(encoding="utf-8")
    assert "redistribute_public: true" in note
    assert "2026-11-14" in note
    after_first = sources.read_bytes()
    run(paths, sources, fetch, SUBSET, today="2026-11-03")
    assert sources.read_bytes() == after_first


def repo_cea_rows() -> tuple[SourceRow, SourceRow]:
    rows = read_rows(REPO_SOURCES)
    spike = next(r for r in rows if r.source.startswith("CER Carbon Estimation Area zip (spike"))
    subset = next(r for r in rows if r.source == CEA_SOURCE)
    return spike, subset


def test_repo_cea_rows_are_redistributable_by_the_2026_11_14_decision() -> None:
    for row in repo_cea_rows():
        assert row.redistribute_public == "true"
        assert "2026-11-14" in row.notes
        assert "CER was not asked" in row.notes


def test_repo_sources_open_the_cea_export_gate() -> None:
    assert cea_redistributable(REPO_SOURCES) is True


def test_repo_cea_rows_keep_their_fetch_date_and_checksum() -> None:
    spike, subset = repo_cea_rows()
    assert spike.fetch_date == "2026-11-01"
    assert spike.checksum == "f1dc138b677f015ea4dec2bb06b5ce543e7c7d772569616223c13cd7df3cca63"
    assert subset.fetch_date == "2026-11-05"
    assert subset.checksum == "4916100351ad155f3b36dbc8b551ca40d37f1e6a68521dbf5e0b96289a35c0b9"


SEEDED_LICENCE = "CC BY 4.0 confirmed by CER 2026-11-14"


def seed_cea_row(sources: Path, url: str = CEA_URL_TEMPLATE) -> None:
    upsert(
        sources,
        SourceRow(
            source=CEA_SOURCE,
            url=url,
            licence=SEEDED_LICENCE,
            fetch_date="2026-11-01",
            checksum="abc",
            crs="EPSG:7844",
            redistribute_public="true",
            notes="n",
        ),
    )


def test_existing_true_row_survives_ingest_cea(paths: Paths, tmp_path: Path) -> None:
    seed_register(paths)
    sources = tmp_path / "S.md"
    seed_cea_row(sources)
    before = sources.read_bytes()
    run(paths, sources, RecordingFetch(bodies_for(*SUBSET)), SUBSET)
    assert sources.read_bytes() == before
    row = next(r for r in read_rows(sources) if r.source == CEA_SOURCE)
    assert row.redistribute_public == "true"
    assert row.licence == SEEDED_LICENCE


def test_existing_true_row_keeps_terms_when_url_changes(paths: Paths, tmp_path: Path) -> None:
    seed_register(paths)
    sources = tmp_path / "S.md"
    seed_cea_row(sources, url="https://example.invalid/old")
    run(paths, sources, RecordingFetch(bodies_for(*SUBSET)), SUBSET)
    row = next(r for r in read_rows(sources) if r.source == CEA_SOURCE)
    assert row.url == CEA_URL_TEMPLATE
    assert row.redistribute_public == "true"
    assert row.licence == SEEDED_LICENCE


def test_first_fetch_with_no_row_records_false(paths: Paths, tmp_path: Path) -> None:
    seed_register(paths)
    sources = tmp_path / "S.md"
    run(paths, sources, RecordingFetch(bodies_for(*SUBSET)), SUBSET)
    row = next(r for r in read_rows(sources) if r.source == CEA_SOURCE)
    assert row.redistribute_public == "false"
    assert row.licence == CEA_LICENCE


def test_only_the_latest_register_snapshot_is_used(paths: Paths, tmp_path: Path) -> None:
    write_register(paths, "2026-09-20", {"ERF1": cea_url("ERF1"), "ERF2": cea_url("ERF2")})
    write_register(paths, "2026-10-20", {"ERF1": cea_url("ERF1"), "ERF2": ""})
    fetch = RecordingFetch(bodies_for("ERF1", "ERF2"))
    result = run(paths, tmp_path / "S.md", fetch, ["ERF1", "ERF2"])
    assert fetch.calls == [cea_url("ERF1")]
    assert result.without_url == 1


def test_no_register_snapshot_is_an_error(paths: Paths, tmp_path: Path) -> None:
    with pytest.raises(FileNotFoundError, match="ingest register"):
        run(paths, tmp_path / "S.md", RecordingFetch({}), ["ERF1"])


@pytest.mark.parametrize("missing", [CEA_COLUMN, "Project ID"])
def test_register_missing_a_needed_column(paths: Paths, tmp_path: Path, missing: str) -> None:
    columns = [name for name in REGISTER_COLUMNS if name != missing]
    write_register(paths, "2026-10-20", {"ERF1": cea_url("ERF1")}, columns)
    with pytest.raises(ValueError, match=missing):
        run(paths, tmp_path / "S.md", RecordingFetch({}), ["ERF1"])


def test_no_fetch_function_is_an_error(paths: Paths, tmp_path: Path) -> None:
    seed_register(paths)
    with pytest.raises(ValueError, match="--yes"):
        run(paths, tmp_path / "S.md", None, SUBSET)
    assert not paths.cea_dir.exists()


def test_subset_matches_load_subset(warehouse: Paths) -> None:
    ids = subset_project_ids(warehouse)
    assert ids
    assert ids == {p.project_id for p in s2_trend.load_subset(warehouse)}


def test_subset_without_a_warehouse_names_the_build_steps(paths: Paths) -> None:
    with pytest.raises(FileNotFoundError, match="dbt build"):
        subset_project_ids(paths)


# --- CLI --------------------------------------------------------------------------------


def test_cli_refuses_without_yes_and_touches_nothing(
    tmp_path: Path, capsys: pytest.CaptureFixture[str], monkeypatch: pytest.MonkeyPatch
) -> None:
    def fail(*args: object, **kwargs: object) -> object:
        pytest.fail("must not be called without --yes")

    monkeypatch.setattr("accu_tracker.cli.http_fetch", fail)
    monkeypatch.setattr("accu_tracker.cli.subset_project_ids", fail)
    code = main(
        ["--data-root", str(tmp_path), "ingest", "cea", "--sources", str(tmp_path / "S.md")]
    )
    assert code == 2
    assert "refusing to download without --yes" in capsys.readouterr().err
    assert not Paths(root=tmp_path).fetch_manifest.exists()


def test_cli_with_yes_fetches_and_prints_a_line_per_project(
    tmp_path: Path, capsys: pytest.CaptureFixture[str], monkeypatch: pytest.MonkeyPatch
) -> None:
    layout = Paths(root=tmp_path)
    layout.ensure_layout()
    write_register(layout, "2026-10-20", {"ERF1": cea_url("ERF1"), "ERF2": cea_url("ERF2")})
    fetch = RecordingFetch(bodies_for("ERF1", "ERF2"))
    monkeypatch.setattr("accu_tracker.cli.http_fetch", fetch)
    monkeypatch.setattr(
        "accu_tracker.cli.subset_project_ids", lambda paths: {"ERF1", "ERF2", "ERF9"}
    )
    sources = tmp_path / "S.md"
    code = main(["--data-root", str(tmp_path), "ingest", "cea", "--yes", "--sources", str(sources)])
    out = capsys.readouterr().out
    assert code == 0
    assert fetch.calls == [cea_url("ERF1"), cea_url("ERF2")]
    assert "cea 2026-10-20 stored ERF1:" in out
    assert "cea 2026-10-20 stored ERF2:" in out
    assert "2 stored, 0 unchanged, subset projects without a CEA URL 1" in out
    assert len(read_rows(sources)) == 1


def test_cli_with_yes_and_no_warehouse_fails_cleanly(
    tmp_path: Path, capsys: pytest.CaptureFixture[str], monkeypatch: pytest.MonkeyPatch
) -> None:
    def fail(url: str) -> tuple[bytes, dict[str, str]]:
        pytest.fail("must not fetch")

    monkeypatch.setattr("accu_tracker.cli.http_fetch", fail)
    code = main(
        [
            "--data-root",
            str(tmp_path),
            "ingest",
            "cea",
            "--yes",
            "--sources",
            str(tmp_path / "S.md"),
        ]
    )
    err = capsys.readouterr().err
    assert code == 1
    assert "load" in err
    assert "dbt build" in err


# --- curate ---------------------------------------------------------------------------------

CEA_FIXTURE = Path(__file__).parent / "fixtures" / "cea" / "EOP100754_CEA.zip"
GDA2020_PRJ = (
    'GEOGCS["GCS_GDA2020",DATUM["GDA2020",SPHEROID["GRS_1980",6378137.0,298.257222101]],'
    'PRIMEM["Greenwich",0.0],UNIT["Degree",0.0174532925199433]]'
)
SQUARE = box(119.0, -31.0, 119.002, -30.998)
BOW_TIE = Polygon([(0, 0), (1, 1), (1, 0), (0, 1)])


def bow_tie_near_wa() -> Polygon:
    """The bow-tie scaled to 0.002 degrees and moved to (119.01, -31.0)."""
    return Polygon([(119.01 + x * 0.002, -31.0 + y * 0.002) for x, y in BOW_TIE.exterior.coords])


def write_cea_zip(
    dest: Path,
    project_id: str,
    geometries: list[BaseGeometry],
    *,
    crs: str | None = "EPSG:7844",
    prj: str | None = GDA2020_PRJ,
    proj_ids: list[str] | None = None,
    extra: dict[str, list[str]] | None = None,
    keep_gdal_prj: bool = False,
    fields: dict[str, Sequence[object]] | None = None,
) -> Path:
    """Write a CEA-style zip: GDAL shapefile, then ``.prj`` replaced, zipped with zipfile.

    ``fields``, when given, is the complete non-geometry column set (one value per geometry);
    ``proj_ids`` and ``extra`` are then ignored and no ``PROJ_ID`` is added.
    """
    columns: dict[str, Sequence[object]]
    if fields is not None:
        columns = dict(fields)
    else:
        columns = {"PROJ_ID": proj_ids or [project_id] * len(geometries)}
        columns.update(extra or {})
    gdf = gpd.GeoDataFrame(columns, geometry=geometries, crs=crs)
    layer = f"{project_id}_CEA"
    dest.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory() as tmp:
        folder = Path(tmp)
        gdf.to_file(folder / f"{layer}.shp", driver="ESRI Shapefile", engine="pyogrio")
        if not keep_gdal_prj:
            (folder / f"{layer}.prj").unlink(missing_ok=True)
        if prj is not None and not keep_gdal_prj:
            (folder / f"{layer}.prj").write_text(prj, encoding="ascii")
        with zipfile.ZipFile(dest, "w", zipfile.ZIP_DEFLATED) as archive:
            for member in sorted(folder.iterdir()):
                archive.write(member, member.name)
    return dest


def raw_zip(root: Path, as_of: str, project_id: str) -> Path:
    return root / "raw" / "cea" / as_of / f"{project_id}.zip"


def seed_fixture_zip(root: Path, as_of: str = "2026-11-01") -> Path:
    target = raw_zip(root, as_of, "EOP100754")
    target.parent.mkdir(parents=True)
    shutil.copy(CEA_FIXTURE, target)
    return target


def test_cli_curate_cea_writes_geoparquet(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    seed_fixture_zip(tmp_path)
    assert main(["--data-root", str(tmp_path), "curate", "cea"]) == 0
    out = capsys.readouterr().out
    assert "2 polygons from 1 projects, 0 repaired" in out
    gdf = gpd.read_parquet(tmp_path / "curated" / "cea.parquet")
    assert gdf.crs is not None and gdf.crs.to_epsg(min_confidence=100) == 7844
    assert len(gdf) == 2
    for column in (
        "project_id",
        "feature_index",
        "area_ha_3577",
        "as_of",
        "geometry_repaired",
        "source_crs",
        "storage_crs",
        "area_crs",
        "area_units",
        "source_file",
    ):
        assert column in gdf.columns
    assert gdf["project_id"].tolist() == ["EOP100754", "EOP100754"]
    assert gdf["feature_index"].tolist() == [0, 1]
    assert set(gdf["as_of"]) == {"2026-11-01"}
    assert set(gdf["source_crs"]) == {"GCS_GDA2020"}
    assert set(gdf["storage_crs"]) == {"EPSG:7844"}
    assert set(gdf["area_crs"]) == {"EPSG:3577"}
    assert set(gdf["area_units"]) == {"ha"}
    assert set(gdf["source_file"]) == {"2026-11-01/EOP100754.zip"}
    assert set(gdf.geometry.geom_type) == {"MultiPolygon"}


def test_curate_repairs_self_intersection_and_flags_it(tmp_path: Path) -> None:
    write_cea_zip(raw_zip(tmp_path, "2026-11-01", "ERF9"), "ERF9", [bow_tie_near_wa(), SQUARE])
    paths = Paths.from_env(root=tmp_path)
    result = curate_cea(paths)
    gdf = result.frame
    assert gdf["geometry_repaired"].tolist() == [True, False]
    assert gdf.geometry.is_valid.all()
    assert set(gdf.geometry.geom_type) == {"MultiPolygon"}
    assert gdf["area_ha_3577"].iloc[0] > 0
    assert result.repaired == 1
    assert "1 repaired" in result.summary()


def test_area_matches_an_independent_ellipsoidal_area(tmp_path: Path) -> None:
    write_cea_zip(raw_zip(tmp_path, "2026-11-01", "ERF9"), "ERF9", [SQUARE])
    gdf = curate_cea(Paths.from_env(root=tmp_path)).frame
    expected = abs(pyproj.Geod(ellps="GRS80").geometry_area_perimeter(SQUARE)[0]) / 10_000
    assert gdf["area_ha_3577"].iloc[0] == pytest.approx(expected, abs=0.01)


def test_fixture_features_are_about_four_hectares(tmp_path: Path) -> None:
    seed_fixture_zip(tmp_path)
    gdf = curate_cea(Paths.from_env(root=tmp_path)).frame
    assert ((gdf["area_ha_3577"] > 3.5) & (gdf["area_ha_3577"] < 4.5)).all()


def test_summary_format_and_path(tmp_path: Path) -> None:
    seed_fixture_zip(tmp_path)
    paths = Paths.from_env(root=tmp_path)
    result = curate_cea(paths)
    assert result.summary() == (
        "cea: 2 polygons from 1 projects, 0 repaired, outside area not computed "
        f"-> {paths.cea_parquet}"
    )
    assert paths.cea_parquet == tmp_path / "curated" / "cea.parquet"
    assert paths.cea_project_ids() == ["EOP100754"]


def test_read_cea_without_prj_is_an_error(tmp_path: Path) -> None:
    zip_path = write_cea_zip(tmp_path / "ERF9.zip", "ERF9", [SQUARE], prj=None)
    with pytest.raises(ValueError, match="no CRS"):
        read_cea(zip_path, "ERF9")


@pytest.mark.parametrize("crs", ["EPSG:3577", "EPSG:4326"])
def test_read_cea_other_crs_is_an_error_without_transform(tmp_path: Path, crs: str) -> None:
    zip_path = write_cea_zip(
        tmp_path / "ERF9.zip", "ERF9", [box(0, 0, 1, 1)], crs=crs, keep_gdal_prj=True
    )
    with pytest.raises(ValueError, match="no transform"):
        read_cea(zip_path, "ERF9")


def test_read_cea_project_id_must_match_zip_stem(tmp_path: Path) -> None:
    zip_path = write_cea_zip(tmp_path / "ERF9.zip", "ERF9", [SQUARE], proj_ids=["ERF8"])
    with pytest.raises(ValueError, match="ERF8"):
        read_cea(zip_path, "ERF9")


def test_read_cea_extra_field_is_an_error(tmp_path: Path) -> None:
    zip_path = write_cea_zip(tmp_path / "ERF9.zip", "ERF9", [SQUARE], extra={"NOTE": ["x"]})
    with pytest.raises(ValueError, match="NOTE"):
        read_cea(zip_path, "ERF9")


def test_read_cea_non_spatial_layer_is_a_value_error_naming_the_zip(tmp_path: Path) -> None:
    zip_path = tmp_path / "ERF9.zip"
    with zipfile.ZipFile(zip_path, "w") as archive:
        archive.writestr("ERF9.csv", "NOTE\nx\n")
    with pytest.raises(ValueError, match=r"ERF9\.zip"):
        read_cea(zip_path, "ERF9")


SHAPE_FIELDS: dict[str, Sequence[object]] = {"Shape_Leng": [0.5], "Shape_Area": [0.25]}


def test_write_cea_zip_round_trips_fid(tmp_path: Path) -> None:
    zip_path = write_cea_zip(tmp_path / "EOP9.zip", "EOP9", [SQUARE], fields={"FID": [0]})
    info = pyogrio.read_info(f"zip://{zip_path}")
    assert list(info["fields"]) == ["FID"]


@pytest.mark.parametrize(
    "shape_names", [("Shape_Leng", "Shape_Area"), ("Shape_Leng",), ("Shape_Area",)]
)
def test_read_cea_ignores_shape_fields(tmp_path: Path, shape_names: tuple[str, ...]) -> None:
    plain = write_cea_zip(tmp_path / "plain" / "ERF9.zip", "ERF9", [SQUARE])
    shaped = write_cea_zip(
        tmp_path / "shaped" / "ERF9.zip",
        "ERF9",
        [SQUARE],
        fields={"PROJ_ID": ["ERF9"], **{name: SHAPE_FIELDS[name] for name in shape_names}},
    )
    a = read_cea(plain, "ERF9")
    b = read_cea(shaped, "ERF9")
    assert list(a.columns) == list(b.columns)
    for name in shape_names:
        assert name not in b.columns
    assert b["project_id"].tolist() == ["ERF9"]


@pytest.mark.parametrize("with_shape", [False, True])
def test_read_cea_eop101147_fid_only_is_accepted(tmp_path: Path, with_shape: bool) -> None:
    fields: dict[str, Sequence[object]] = {"FID": [0], **(SHAPE_FIELDS if with_shape else {})}
    zip_path = write_cea_zip(tmp_path / "EOP101147.zip", "EOP101147", [SQUARE], fields=fields)
    gdf = read_cea(zip_path, "EOP101147")
    assert gdf["project_id"].tolist() == ["EOP101147"]
    assert not {"FID", "PROJ_ID", "Shape_Leng", "Shape_Area"} & set(gdf.columns)


@pytest.mark.parametrize("with_shape", [False, True])
def test_read_cea_erf170453_alternate_proj_id_is_accepted(tmp_path: Path, with_shape: bool) -> None:
    fields: dict[str, Sequence[object]] = {
        "PROJ_ID": ["ERF270453"],
        **(SHAPE_FIELDS if with_shape else {}),
    }
    zip_path = write_cea_zip(tmp_path / "ERF170453.zip", "ERF170453", [SQUARE], fields=fields)
    gdf = read_cea(zip_path, "ERF170453")
    assert gdf["project_id"].tolist() == ["ERF170453"]
    assert not {"FID", "PROJ_ID", "Shape_Leng", "Shape_Area"} & set(gdf.columns)


SECOND_SQUARE = box(119.01, -31.0, 119.012, -30.998)


@pytest.mark.parametrize(
    "values",
    [
        pytest.param([None], id="single-null"),
        pytest.param([""], id="single-empty"),
        pytest.param(["   "], id="single-whitespace"),
        pytest.param(["ERF9", None], id="two-features-second-null"),
        pytest.param(["ERF9", ""], id="two-features-second-empty"),
    ],
)
def test_read_cea_blank_proj_id_in_a_normal_zip_is_an_error(
    tmp_path: Path, values: list[str | None]
) -> None:
    geometries = [SQUARE, SECOND_SQUARE][: len(values)]
    zip_path = write_cea_zip(tmp_path / "ERF9.zip", "ERF9", geometries, fields={"PROJ_ID": values})
    with pytest.raises(ValueError, match=zip_path.name):
        read_cea(zip_path, "ERF9")


def test_read_cea_erf170453_mixed_proj_ids_are_an_error(tmp_path: Path) -> None:
    zip_path = write_cea_zip(
        tmp_path / "ERF170453.zip",
        "ERF170453",
        [SQUARE, SECOND_SQUARE],
        fields={"PROJ_ID": ["ERF170453", "ERF270453"]},
    )
    with pytest.raises(ValueError, match=zip_path.name):
        read_cea(zip_path, "ERF170453")


@pytest.mark.parametrize("proj_id", ["ERF270453", "ERF170453"])
def test_read_cea_erf170453_uniform_proj_ids_are_accepted(tmp_path: Path, proj_id: str) -> None:
    zip_path = write_cea_zip(
        tmp_path / "ERF170453.zip",
        "ERF170453",
        [SQUARE, SECOND_SQUARE],
        fields={"PROJ_ID": [proj_id, proj_id]},
    )
    gdf = read_cea(zip_path, "ERF170453")
    assert gdf["project_id"].tolist() == ["ERF170453", "ERF170453"]


@pytest.mark.parametrize("pid", ["EOP101147", "ERF170453"])
def test_read_cea_exception_projects_accept_the_normal_schema(tmp_path: Path, pid: str) -> None:
    zip_path = write_cea_zip(tmp_path / f"{pid}.zip", pid, [SQUARE])
    gdf = read_cea(zip_path, pid)
    assert gdf["project_id"].tolist() == [pid]
    assert "PROJ_ID" not in gdf.columns


@pytest.mark.parametrize(
    ("pid", "fields"),
    [
        ("ERF9", {"FID": [0]}),
        ("ERF9", {"PROJ_ID": ["ERF270453"]}),
        ("ERF170453", {"PROJ_ID": ["ERF999999"]}),
        ("EOP101147", {"FID": [0], "NOTE": ["x"]}),
        ("EOP101147", {"FID": [0], "PROJ_ID": ["EOP101147"]}),
        ("ERF9", {"PROJ_ID": ["ERF9"], "NOTE": ["x"], **SHAPE_FIELDS}),
        ("ERF9", dict(SHAPE_FIELDS)),
    ],
)
def test_read_cea_rejects_other_differences(
    tmp_path: Path, pid: str, fields: dict[str, Sequence[object]]
) -> None:
    zip_path = write_cea_zip(tmp_path / f"{pid}.zip", pid, [SQUARE], fields=fields)
    with pytest.raises(ValueError, match=zip_path.name):
        read_cea(zip_path, pid)


def test_cea_exceptions_table_has_exactly_two_projects() -> None:
    assert set(CEA_EXCEPTIONS) == {"EOP101147", "ERF170453"}


def test_curate_cea_drops_every_attribute_column(tmp_path: Path) -> None:
    write_cea_zip(raw_zip(tmp_path, "2026-11-01", "ERF9"), "ERF9", [SQUARE])
    write_cea_zip(
        raw_zip(tmp_path, "2026-11-01", "ERF10"),
        "ERF10",
        [SQUARE],
        fields={"PROJ_ID": ["ERF10"], **SHAPE_FIELDS},
    )
    write_cea_zip(
        raw_zip(tmp_path, "2026-11-01", "EOP101147"), "EOP101147", [SQUARE], fields={"FID": [0]}
    )
    write_cea_zip(
        raw_zip(tmp_path, "2026-11-01", "ERF170453"),
        "ERF170453",
        [SQUARE],
        fields={"PROJ_ID": ["ERF270453"]},
    )
    paths = Paths.from_env(root=tmp_path)
    curate_cea(paths)
    gdf = gpd.read_parquet(paths.cea_parquet)
    assert sorted(set(gdf["project_id"])) == ["EOP101147", "ERF10", "ERF170453", "ERF9"]
    assert not {"PROJ_ID", "FID", "Shape_Leng", "Shape_Area"} & set(gdf.columns)


def test_curate_uses_the_latest_snapshot(tmp_path: Path) -> None:
    seed_fixture_zip(tmp_path, "2026-11-01")
    write_cea_zip(raw_zip(tmp_path, "2026-11-02", "EOP100754"), "EOP100754", [SQUARE])
    result = curate_cea(Paths.from_env(root=tmp_path))
    assert len(result.frame) == 1
    assert result.frame["as_of"].tolist() == ["2026-11-02"]
    assert result.frame["source_file"].tolist() == ["2026-11-02/EOP100754.zip"]


def test_cli_curate_cea_without_snapshots_fails(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    assert main(["--data-root", str(tmp_path), "curate", "cea"]) == 1
    assert "ingest cea" in capsys.readouterr().err


# --- area outside the project polygon ---------------------------------------------------


def seed_boundaries(root: Path) -> None:
    """Curate the fixture boundaries (5 projects, as_of 2026-09-17) into the data root."""
    paths = Paths.from_env(root=root)
    zip_path = write_boundary_zip(root / "zip" / BOUNDARIES_FILENAME)
    curate(zip_path, BOUNDARIES_AS_OF, paths.boundaries_parquet(BOUNDARIES_AS_OF))


def test_fixture_cea_outside_area_flags_the_distant_feature(tmp_path: Path) -> None:
    seed_fixture_zip(tmp_path)
    seed_boundaries(tmp_path)
    gdf = curate_cea(Paths.from_env(root=tmp_path)).frame
    outside = gdf["area_outside_project_ha_3577"]
    assert outside.iloc[0] < 0.001
    assert outside.iloc[1] == pytest.approx(gdf["area_ha_3577"].iloc[1], rel=0.01)
    assert gdf["project_area_as_of"].tolist() == [BOUNDARIES_AS_OF, BOUNDARIES_AS_OF]
    columns = list(gdf.columns)
    start = columns.index("area_ha_3577")
    assert columns[start : start + 3] == [
        "area_ha_3577",
        "area_outside_project_ha_3577",
        "project_area_as_of",
    ]


def test_outside_area_columns_are_written_to_the_parquet(tmp_path: Path) -> None:
    seed_fixture_zip(tmp_path)
    seed_boundaries(tmp_path)
    paths = Paths.from_env(root=tmp_path)
    curate_cea(paths)
    stored = gpd.read_parquet(paths.cea_parquet)
    assert stored["area_outside_project_ha_3577"].iloc[1] > 3.5
    assert set(stored["project_area_as_of"]) == {BOUNDARIES_AS_OF}


def test_outside_area_is_null_without_curated_boundaries(tmp_path: Path) -> None:
    seed_fixture_zip(tmp_path)
    gdf = curate_cea(Paths.from_env(root=tmp_path)).frame
    assert gdf["area_outside_project_ha_3577"].isna().all()
    assert gdf["project_area_as_of"].isna().all()


def test_outside_area_is_null_for_a_project_without_a_polygon(tmp_path: Path) -> None:
    write_cea_zip(raw_zip(tmp_path, "2026-11-01", "ERF9"), "ERF9", [SQUARE])
    seed_boundaries(tmp_path)
    gdf = curate_cea(Paths.from_env(root=tmp_path)).frame
    assert gdf["area_outside_project_ha_3577"].isna().all()
    assert gdf["area_ha_3577"].iloc[0] > 0


def test_square_half_inside_a_parcel_is_about_half_outside(tmp_path: Path) -> None:
    # ERF101365 is one polygon with a near-vertical west edge; centre the square on that edge.
    parcel = boundary_frame().set_index("PROJ_ID").geometry["ERF101365"]
    y = parcel.centroid.y
    row = parcel.intersection(LineString([(parcel.bounds[0] - 1, y), (parcel.bounds[2] + 1, y)]))
    x = row.bounds[0]
    write_cea_zip(
        raw_zip(tmp_path, "2026-11-01", "ERF101365"),
        "ERF101365",
        [box(x - 0.001, y - 0.001, x + 0.001, y + 0.001)],
    )
    seed_boundaries(tmp_path)
    gdf = curate_cea(Paths.from_env(root=tmp_path)).frame
    share = gdf["area_outside_project_ha_3577"].iloc[0] / gdf["area_ha_3577"].iloc[0]
    assert share == pytest.approx(0.5, abs=0.02)


def test_summary_names_the_boundaries_snapshot_used(tmp_path: Path) -> None:
    seed_fixture_zip(tmp_path)
    seed_boundaries(tmp_path)
    paths = Paths.from_env(root=tmp_path)
    result = curate_cea(paths)
    assert result.boundaries_as_of == BOUNDARIES_AS_OF
    assert result.summary() == (
        "cea: 2 polygons from 1 projects, 0 repaired, "
        f"outside area against boundaries {BOUNDARIES_AS_OF} -> {paths.cea_parquet}"
    )
