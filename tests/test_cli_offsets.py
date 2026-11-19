"""``accu-tracker ingest offsets``: the download-gate guard, output and failure exits."""

from __future__ import annotations

import json
import shutil
from pathlib import Path
from typing import Any

import pytest

from accu_tracker import cli
from accu_tracker.cli import main
from tests.offsets_service import (
    FakeService,
    fixture_page_bytes,
    fixture_pages,
)

REPO_SOURCES = Path(__file__).resolve().parents[1] / "data" / "SOURCES.md"
FIRST = "2026-10-15"
SECOND = "2026-11-15"


@pytest.fixture
def root(tmp_path: Path) -> Path:
    return tmp_path / "data"


@pytest.fixture
def sources(tmp_path: Path) -> Path:
    return tmp_path / "SOURCES.md"


def ingest(root: Path, sources: Path, *extra: str) -> int:
    return main(["--data-root", str(root), "ingest", "offsets", "--sources", str(sources), *extra])


def manifest_lines(root: Path) -> list[dict[str, Any]]:
    path = root / "manifest" / "fetches.jsonl"
    if not path.exists():
        return []
    return [json.loads(line) for line in path.read_text().splitlines() if line.strip()]


def assert_nothing_written(root: Path, sources: Path) -> None:
    assert not (root / "raw" / "offsets").exists()
    assert manifest_lines(root) == []
    assert not sources.exists()


def never_fetch(url: str) -> tuple[bytes, dict[str, str]]:
    pytest.fail(f"unexpected request {url}")


@pytest.mark.parametrize("extra", [[], ["--estimate"]])
def test_refuses_without_yes_before_any_request(
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
    root: Path,
    sources: Path,
    extra: list[str],
) -> None:
    monkeypatch.setattr(cli, "http_fetch", never_fetch)
    assert ingest(root, sources, *extra) == 2
    assert "refusing to download without --yes" in capsys.readouterr().err
    assert not root.exists()
    assert not sources.exists()


def test_ingest_stores_pages_and_a_rerun_is_unchanged(
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
    root: Path,
    sources: Path,
) -> None:
    monkeypatch.setattr(cli, "http_fetch", FakeService.from_fixture())
    assert ingest(root, sources, "--page-size", "8", "--as-of", FIRST, "--yes") == 0
    out = capsys.readouterr().out
    assert "stored" in out
    assert "14 features" in out
    folder = root / "raw" / "offsets" / FIRST
    written = [folder / f"page-{n:04d}.json" for n in (1, 2)]
    assert [path.read_bytes() for path in written] == fixture_page_bytes(FIRST)
    assert (folder / "snapshot.json").is_file()
    lines = manifest_lines(root)
    assert len(lines) == 1
    assert lines[0]["dataset"] == "offsets"
    assert lines[0]["created"] is True
    before = sorted(path.name for path in folder.parent.iterdir())

    monkeypatch.setattr(cli, "http_fetch", FakeService.from_fixture())
    assert ingest(root, sources, "--page-size", "8", "--as-of", FIRST, "--yes") == 0
    assert "unchanged" in capsys.readouterr().out
    lines = manifest_lines(root)
    assert len(lines) == 2
    assert lines[1]["created"] is False
    assert sorted(path.name for path in folder.parent.iterdir()) == before


def test_default_page_size_is_500(
    monkeypatch: pytest.MonkeyPatch, root: Path, sources: Path
) -> None:
    service = FakeService.sliced()
    monkeypatch.setattr(cli, "http_fetch", service)
    assert ingest(root, sources, "--as-of", FIRST, "--yes") == 0
    params = service.params()
    assert params[0]["returnCountOnly"] == "true"
    assert [p["resultRecordCount"] for p in params[1:]] == ["500"]


def test_page_size_option_sets_the_page_requests(
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
    root: Path,
    sources: Path,
) -> None:
    service = FakeService.sliced()
    monkeypatch.setattr(cli, "http_fetch", service)
    assert ingest(root, sources, "--page-size", "5", "--as-of", FIRST, "--yes") == 0
    pages = service.params()[1:]
    assert [p["resultRecordCount"] for p in pages] == ["5", "5", "5"]
    assert [p["resultOffset"] for p in pages] == ["0", "5", "10"]
    out = capsys.readouterr().out
    assert "14 features" in out
    assert "3 pages of up to 5" in out


@pytest.mark.parametrize("value", ["0", "abc"])
def test_page_size_must_be_a_positive_integer(
    monkeypatch: pytest.MonkeyPatch, root: Path, sources: Path, value: str
) -> None:
    monkeypatch.setattr(cli, "http_fetch", never_fetch)
    with pytest.raises(SystemExit) as stop:
        ingest(root, sources, "--page-size", value, "--yes")
    assert stop.value.code == 2


def test_page_size_over_the_service_maximum_is_an_error(
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
    root: Path,
    sources: Path,
) -> None:
    service = FakeService.sliced()
    monkeypatch.setattr(cli, "http_fetch", service)
    assert ingest(root, sources, "--page-size", "10001", "--yes") == 1
    assert "error:" in capsys.readouterr().err
    assert service.calls == []
    assert_nothing_written(root, sources)


def _error_body() -> dict[str, Any]:
    return {"error": {"code": 400, "message": "Invalid or missing input parameters."}}


def _wrong_crs() -> list[dict[str, Any]]:
    pages = fixture_pages()
    pages[0]["spatialReference"] = {"wkid": 4326}
    return pages


def _repeated_objectid() -> list[dict[str, Any]]:
    pages = fixture_pages()
    pages[1]["features"][0]["attributes"]["objectid"] = 1
    return pages


def _missing_field() -> list[dict[str, Any]]:
    pages = fixture_pages()
    pages[0]["fields"] = [f for f in pages[0]["fields"] if f["name"] != "o_area"]
    return pages


@pytest.mark.parametrize(
    ("pages", "count", "needles"),
    [
        (fixture_pages(), 20, ["20", "14"]),
        (_repeated_objectid(), 14, ["objectid"]),
        (fixture_pages(), 0, ["0"]),
        (_wrong_crs(), 14, ["4326"]),
        ([_error_body()], 14, ["Invalid or missing input parameters."]),
        (_missing_field(), 14, ["o_area"]),
    ],
    ids=[
        "count-mismatch",
        "repeated-objectid",
        "count-zero",
        "wrong-crs",
        "service-error",
        "field",
    ],
)
def test_failures_exit_1_and_write_nothing(
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
    root: Path,
    sources: Path,
    pages: list[dict[str, Any]],
    count: int,
    needles: list[str],
) -> None:
    monkeypatch.setattr(cli, "http_fetch", FakeService.from_pages(pages, count, 8))
    assert ingest(root, sources, "--page-size", "8", "--as-of", FIRST, "--yes") == 1
    err = capsys.readouterr().err
    assert err.startswith("error:")
    for needle in needles:
        assert needle in err
    assert_nothing_written(root, sources)


def test_different_content_for_an_existing_date_is_refused(
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
    root: Path,
    sources: Path,
) -> None:
    monkeypatch.setattr(cli, "http_fetch", FakeService.from_fixture(FIRST))
    assert ingest(root, sources, "--page-size", "8", "--as-of", SECOND, "--yes") == 0
    folder = root / "raw" / "offsets" / SECOND
    before = {path.name: path.read_bytes() for path in folder.iterdir()}
    capsys.readouterr()

    monkeypatch.setattr(cli, "http_fetch", FakeService.from_fixture(SECOND))
    assert ingest(root, sources, "--page-size", "8", "--as-of", SECOND, "--yes") == 1
    assert "append-only" in capsys.readouterr().err
    assert {path.name: path.read_bytes() for path in folder.iterdir()} == before
    assert len(manifest_lines(root)) == 1


@pytest.mark.parametrize("value", ["not-a-date", "2026-02-30"])
def test_bad_as_of_is_an_error_before_any_request(
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
    root: Path,
    sources: Path,
    value: str,
) -> None:
    service = FakeService.sliced()
    monkeypatch.setattr(cli, "http_fetch", service)
    assert ingest(root, sources, "--as-of", value, "--yes") == 1
    assert value in capsys.readouterr().err
    assert service.calls == []
    assert_nothing_written(root, sources)


def test_estimate_requests_a_sample_and_stores_nothing(
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
    root: Path,
    sources: Path,
) -> None:
    service = FakeService.sliced()
    monkeypatch.setattr(cli, "http_fetch", service)
    assert ingest(root, sources, "--estimate", "--yes") == 0
    params = service.params()
    assert len(params) == 2
    assert params[0]["returnCountOnly"] == "true"
    assert params[1]["resultRecordCount"] == "25"
    assert params[1]["resultOffset"] == "0"
    out = capsys.readouterr().out
    assert "14 rows" in out
    assert " B" in out or "bytes" in out
    assert not root.exists() or not [p for p in root.rglob("*") if p.is_file()]
    assert not sources.exists()
    assert manifest_lines(root) == []


def test_ingest_leaves_the_repo_sources_file_byte_identical(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path, root: Path
) -> None:
    copy = tmp_path / "REPO_SOURCES.md"
    shutil.copyfile(REPO_SOURCES, copy)
    before = copy.read_bytes()
    monkeypatch.setattr(cli, "http_fetch", FakeService.sliced())
    assert ingest(root, copy, "--as-of", FIRST, "--yes") == 0
    assert copy.read_bytes() == before
