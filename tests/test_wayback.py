import csv
import io
import json
import re
from collections.abc import Callable
from pathlib import Path

import pytest

from accu_tracker import cli
from accu_tracker.config import REGISTER_FILENAME, Paths
from accu_tracker.ingest import REGISTER_LICENCE, store_snapshot
from accu_tracker.schema import REGISTER_COLUMNS, REGISTER_LAYOUTS
from accu_tracker.sources import read_rows
from accu_tracker.wayback import (
    CAPTURE_URL,
    CDX_URL,
    SIDECAR,
    WAYBACK_SOURCE,
    Capture,
    WaybackResult,
    ingest_wayback,
    is_csv_like,
    parse_cdx,
)

FIXTURE = Path(__file__).parent / "fixtures" / "wayback" / "cdx.json"
ORIGINAL = "https://cer.gov.au/document/accu-scheme-project-register-0"
TODAY = "2026-11-03"


def _register_bytes(*rows: str) -> bytes:
    buffer = io.StringIO()
    writer = csv.writer(buffer, lineterminator="\n")
    writer.writerow(list(REGISTER_COLUMNS))
    for project_id in rows:
        writer.writerow([project_id if name == "Project ID" else "" for name in REGISTER_COLUMNS])
    return buffer.getvalue().encode()


def _layout_bytes(layout: tuple[str, ...], *project_ids: str) -> bytes:
    buffer = io.StringIO()
    writer = csv.writer(buffer, lineterminator="\r\n")
    writer.writerow(list(layout))
    for project_id in project_ids:
        writer.writerow([project_id if name == "Project ID" else "n/a" for name in layout])
    return buffer.getvalue().encode("cp1252")


def _url(timestamp: str) -> str:
    return CAPTURE_URL.format(timestamp=timestamp, original=ORIGINAL)


MARCH = _register_bytes("ERF1")
SEPTEMBER = _register_bytes("ERF1", "ERF2")
OCTOBER = _register_bytes("ERF1", "ERF2", "ERF3")
CAPTURES = {
    _url("20260301120000"): MARCH,
    _url("20260915093000"): SEPTEMBER,
    _url("20261020040810"): OCTOBER,
}


def _cdx(*rows: tuple[str, str]) -> bytes:
    header = ["timestamp", "original", "mimetype", "statuscode", "digest", "length"]
    body = [[ts, ORIGINAL, mime, "200", f"D{ts}", "100"] for ts, mime in rows]
    return json.dumps([header, *body]).encode()


class Fake:
    def __init__(self, cdx: bytes, captures: dict[str, bytes]) -> None:
        self.cdx = cdx
        self.captures = captures
        self.requested: list[str] = []

    def __call__(self, url: str) -> tuple[bytes, dict[str, str]]:
        self.requested.append(url)
        if url == CDX_URL:
            return self.cdx, {}
        if url in self.captures:
            return self.captures[url], {}
        raise AssertionError(f"unexpected request {url}")

    @property
    def capture_requests(self) -> list[str]:
        return [url for url in self.requested if url != CDX_URL]


@pytest.fixture
def paths(tmp_path: Path) -> Paths:
    layout = Paths(root=tmp_path / "data")
    layout.ensure_layout()
    return layout


@pytest.fixture
def sources(tmp_path: Path) -> Path:
    return tmp_path / "SOURCES.md"


@pytest.fixture
def seeded(paths: Paths) -> Paths:
    store_snapshot(paths, "register", "2026-10-20", OCTOBER, REGISTER_FILENAME)
    return paths


def _fixture_fake() -> Fake:
    return Fake(FIXTURE.read_bytes(), CAPTURES)


def _run(
    paths: Paths, sources: Path, fake: Callable[[str], tuple[bytes, dict[str, str]]]
) -> WaybackResult:
    return ingest_wayback(paths, sources_md=sources, fetch=fake, today=TODAY)


def _folders(paths: Paths) -> set[str]:
    register = paths.raw / "register"
    return {p.name for p in register.iterdir()} if register.exists() else set()


def test_parse_cdx_drops_header_sorts_and_derives_fields() -> None:
    body = _cdx(("20260915093000", "text/csv"), ("20260301120000", "text/csv"))
    captures = parse_cdx(body)
    assert [c.timestamp for c in captures] == ["20260301120000", "20260915093000"]
    assert captures[0].as_of == "2026-03-01"
    assert captures[0].url == _url("20260301120000")
    assert isinstance(captures[0], Capture)
    assert parse_cdx(b"") == []
    assert parse_cdx(b"[]") == []


def test_is_csv_like() -> None:
    assert is_csv_like("text/csv")
    assert is_csv_like("Application/CSV")
    assert is_csv_like("application/vnd.ms-excel")
    assert is_csv_like("application/octet-stream")
    assert not is_csv_like("text/html")
    assert not is_csv_like("application/pdf")


def test_fixture_run_counts_folders_and_requests(seeded: Paths, sources: Path) -> None:
    fake = _fixture_fake()
    result = _run(seeded, sources, fake)
    assert result.summary() == "created 2, duplicate 1, skipped 1"
    assert {"2026-03-01", "2026-09-15"} <= _folders(seeded)
    assert fake.capture_requests == [
        _url("20260301120000"),
        _url("20260915093000"),
        _url("20261020040810"),
    ]
    assert _url("20260115093000") not in fake.requested


def test_capture_urls_are_id_urls(seeded: Paths, sources: Path) -> None:
    fake = _fixture_fake()
    _run(seeded, sources, fake)
    pattern = re.compile(
        r"^https://web\.archive\.org/web/\d{14}id_/"
        r"https://cer\.gov\.au/document/accu-scheme-project-register-0$"
    )
    assert fake.capture_requests
    assert all(pattern.match(url) for url in fake.capture_requests)


def test_sidecar_matches_cdx_row(seeded: Paths, sources: Path) -> None:
    _run(seeded, sources, _fixture_fake())
    rows = {r[0]: r for r in json.loads(FIXTURE.read_bytes())[1:]}
    for as_of, timestamp in (("2026-03-01", "20260301120000"), ("2026-09-15", "20260915093000")):
        sidecar = json.loads((seeded.raw / "register" / as_of / SIDECAR).read_text())
        assert sidecar == {
            "timestamp": timestamp,
            "original": rows[timestamp][1],
            "digest": rows[timestamp][4],
        }


def test_same_date_keeps_latest_capture(paths: Paths, sources: Path) -> None:
    x, y = _register_bytes("X1"), _register_bytes("Y1")
    cdx = _cdx(("20260301090000", "text/csv"), ("20260301150000", "text/csv"))
    fake = Fake(cdx, {_url("20260301090000"): x, _url("20260301150000"): y})
    result = _run(paths, sources, fake)
    assert _folders(paths) == {"2026-03-01"}
    assert (paths.raw / "register" / "2026-03-01" / REGISTER_FILENAME).read_bytes() == y
    assert _url("20260301090000") not in fake.requested
    assert len(result.created) == 1
    assert len(result.skipped) == 1
    assert "superseded" in result.skipped[0][1]


def test_existing_date_with_different_bytes_is_untouched(paths: Paths, sources: Path) -> None:
    store_snapshot(paths, "register", "2026-03-01", _register_bytes("OTHER"), REGISTER_FILENAME)
    before = (paths.raw / "register" / "2026-03-01" / REGISTER_FILENAME).read_bytes()
    fake = Fake(_cdx(("20260301120000", "text/csv")), {_url("20260301120000"): MARCH})
    result = _run(paths, sources, fake)
    assert (paths.raw / "register" / "2026-03-01" / REGISTER_FILENAME).read_bytes() == before
    assert not (paths.raw / "register" / "2026-03-01" / SIDECAR).exists()
    assert [reason for _, reason in result.skipped] == ["date taken by different bytes"]
    assert not paths.fetch_manifest.exists()


def test_html_body_under_csv_mimetype_is_skipped(paths: Paths, sources: Path) -> None:
    fake = Fake(
        _cdx(("20260301120000", "text/csv")),
        {_url("20260301120000"): b"<html><body>Not found</body></html>"},
    )
    result = _run(paths, sources, fake)
    assert _folders(paths) == set()
    assert len(result.skipped) == 1
    assert result.skipped[0][1].startswith("invalid register: ")
    assert not paths.fetch_manifest.exists()


def test_unknown_header_capture_is_kept_outside_raw(paths: Paths, sources: Path) -> None:
    old = b"Project ID,Name\nERF1,Old layout\n"
    fake = Fake(_cdx(("20260301120000", "text/csv")), {_url("20260301120000"): old})
    result = _run(paths, sources, fake)
    kept = paths.root / "interim" / "wayback" / "20260301120000"
    assert _folders(paths) == set()
    assert paths.register_snapshots() == []
    assert (kept / REGISTER_FILENAME).read_bytes() == old
    assert json.loads((kept / SIDECAR).read_text())["timestamp"] == "20260301120000"
    assert str(kept) in result.skipped[0][1]
    assert not paths.fetch_manifest.exists()


def test_historical_cp1252_capture_is_stored_in_raw(paths: Paths, sources: Path) -> None:
    data = _layout_bytes(REGISTER_LAYOUTS["2024-04"], "ERF1").replace(b"n/a", b"\x96", 1)
    fake = Fake(_cdx(("20240412093000", "text/csv")), {_url("20240412093000"): data})
    result = _run(paths, sources, fake)
    assert len(result.created) == 1
    folder = paths.raw / "register" / "2024-04-12"
    assert (folder / REGISTER_FILENAME).read_bytes() == data
    assert json.loads((folder / SIDECAR).read_text())["timestamp"] == "20240412093000"
    assert not (paths.root / "interim" / "wayback").exists()
    assert len(paths.fetch_manifest.read_text().splitlines()) == 1


def test_truncated_capture_is_skipped_kept_and_reported(paths: Paths, sources: Path) -> None:
    data = _layout_bytes(REGISTER_LAYOUTS["2024-10"], "ERF1", "ERF2")[:-20]
    fake = Fake(_cdx(("20241109164249", "text/csv")), {_url("20241109164249"): data})
    result = _run(paths, sources, fake)
    kept = paths.root / "interim" / "wayback" / "20241109164249"
    assert _folders(paths) == set()
    assert paths.register_snapshots() == []
    assert len(result.skipped) == 1
    reason = result.skipped[0][1]
    assert "truncated" in reason
    assert str(kept) in reason
    assert (kept / REGISTER_FILENAME).read_bytes() == data
    assert not paths.fetch_manifest.exists()


def test_html_capture_is_not_kept(paths: Paths, sources: Path) -> None:
    fake = Fake(
        _cdx(("20260301120000", "text/csv")),
        {_url("20260301120000"): b"<html><body>Not found</body></html>"},
    )
    _run(paths, sources, fake)
    assert not (paths.root / "interim" / "wayback").exists()


def test_sources_row_is_stable_across_runs(seeded: Paths, sources: Path) -> None:
    assert not sources.exists()
    _run(seeded, sources, _fixture_fake())
    rows = read_rows(sources)
    assert len(rows) == 1
    assert rows[0].source == WAYBACK_SOURCE
    assert rows[0].licence == REGISTER_LICENCE
    assert rows[0].redistribute_public == "true"
    first = sources.read_bytes()
    _run(seeded, sources, _fixture_fake())
    assert sources.read_bytes() == first


def test_manifest_has_one_line_per_stored_or_duplicate_capture(
    seeded: Paths, sources: Path
) -> None:
    _run(seeded, sources, _fixture_fake())
    lines = [json.loads(line) for line in seeded.fetch_manifest.read_text().splitlines()]
    assert [line["url"] for line in lines] == [
        _url("20260301120000"),
        _url("20260915093000"),
        _url("20261020040810"),
    ]
    assert {line["dataset"] for line in lines} == {"register"}
    assert [line["created"] for line in lines] == [True, True, False]


def test_rerun_is_all_duplicates(seeded: Paths, sources: Path) -> None:
    _run(seeded, sources, _fixture_fake())
    folders = _folders(seeded)
    result = _run(seeded, sources, _fixture_fake())
    assert result.created == []
    assert len(result.duplicates) == 3
    assert _folders(seeded) == folders


def _cli_args(tmp_path: Path, *extra: str) -> list[str]:
    return [
        "--data-root",
        str(tmp_path / "cli-data"),
        "ingest",
        "wayback",
        "--sources",
        str(tmp_path / "S.md"),
        *extra,
    ]


def test_cli_wayback_refuses_without_yes(
    tmp_path: Path, capsys: pytest.CaptureFixture[str], monkeypatch: pytest.MonkeyPatch
) -> None:
    def forbidden(url: str) -> tuple[bytes, dict[str, str]]:
        raise AssertionError("must not fetch without --yes")

    monkeypatch.setattr(cli, "http_fetch", forbidden)
    assert cli.main(_cli_args(tmp_path)) == 2
    assert "refusing to download without --yes" in capsys.readouterr().err


def test_cli_wayback_with_yes_reports_and_requests_only_csv_captures(
    tmp_path: Path, capsys: pytest.CaptureFixture[str], monkeypatch: pytest.MonkeyPatch
) -> None:
    layout = Paths(root=tmp_path / "cli-data")
    layout.ensure_layout()
    store_snapshot(layout, "register", "2026-10-20", OCTOBER, REGISTER_FILENAME)
    fake = _fixture_fake()
    monkeypatch.setattr(cli, "http_fetch", fake)
    assert cli.main(_cli_args(tmp_path, "--yes")) == 0
    out = capsys.readouterr().out
    assert "created 2, duplicate 1, skipped 1" in out
    assert "stored 2026-03-01" in out
    assert "unchanged 2026-10-20" in out
    assert "skipped 20260115093000" in out
    assert fake.capture_requests == [
        _url("20260301120000"),
        _url("20260915093000"),
        _url("20261020040810"),
    ]


def test_cli_wayback_network_error_exits_nonzero(
    tmp_path: Path, capsys: pytest.CaptureFixture[str], monkeypatch: pytest.MonkeyPatch
) -> None:
    def boom(url: str) -> tuple[bytes, dict[str, str]]:
        raise OSError("boom")

    monkeypatch.setattr(cli, "http_fetch", boom)
    assert cli.main(_cli_args(tmp_path, "--yes")) == 1
    err = capsys.readouterr().err
    assert "error:" in err
    assert "boom" in err
