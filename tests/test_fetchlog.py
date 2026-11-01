import json
from pathlib import Path

import pytest

from accu_tracker.config import Paths
from accu_tracker.fetchlog import record_fetch
from accu_tracker.sources import HEADER, SEPARATOR, SourceRow, read_rows, upsert

TEMPLATE = f"# Data sources\n\nOne row per dataset.\n\n{HEADER}\n{SEPARATOR}\n"


def _row(
    source: str = "CER register",
    url: str = "https://example.test/x.csv",
    licence: str = "CC BY 4.0",
    fetch_date: str = "2026-10-29",
    checksum: str = "abc",
    crs: str = "n/a",
    redistribute_public: str = "true",
    notes: str = "first note",
) -> SourceRow:
    return SourceRow(
        source=source,
        url=url,
        licence=licence,
        fetch_date=fetch_date,
        checksum=checksum,
        crs=crs,
        redistribute_public=redistribute_public,
        notes=notes,
    )


def _call(
    paths: Paths,
    sources_md: Path,
    row: SourceRow,
    *,
    as_of: str = "2026-10-29",
    created: bool = True,
) -> bool:
    return record_fetch(
        paths,
        sources_md=sources_md,
        row=row,
        dataset="register",
        as_of=as_of,
        path=paths.root / "raw" / "register" / as_of / "x.csv",
        created=created,
    )


def _lines(paths: Paths) -> list[dict[str, object]]:
    text = paths.fetch_manifest.read_text(encoding="utf-8")
    return [json.loads(line) for line in text.splitlines()]


@pytest.fixture
def sources_md(tmp_path: Path) -> Path:
    path = tmp_path / "SOURCES.md"
    path.write_text(TEMPLATE)
    return path


def test_one_call_appends_one_line_with_the_expected_keys(tmp_path: Path, sources_md: Path) -> None:
    paths = Paths(root=tmp_path / "data")
    _call(paths, sources_md, _row(), created=False)
    lines = _lines(paths)
    assert len(lines) == 1
    assert lines[0] == {
        "dataset": "register",
        "as_of": "2026-10-29",
        "fetched_on": "2026-10-29",
        "url": "https://example.test/x.csv",
        "checksum": "abc",
        "path": "raw/register/2026-10-29/x.csv",
        "created": False,
    }
    assert paths.fetch_manifest.read_text(encoding="utf-8").endswith("\n")


def test_path_outside_the_root_falls_back_to_the_full_path(
    tmp_path: Path, sources_md: Path
) -> None:
    paths = Paths(root=tmp_path / "data")
    elsewhere = tmp_path / "elsewhere" / "x.csv"
    record_fetch(
        paths,
        sources_md=sources_md,
        row=_row(),
        dataset="register",
        as_of="2026-10-29",
        path=elsewhere,
        created=True,
    )
    assert _lines(paths)[0]["path"] == str(elsewhere)


def test_two_calls_give_two_lines_in_call_order(tmp_path: Path, sources_md: Path) -> None:
    paths = Paths(root=tmp_path / "data")
    _call(paths, sources_md, _row(checksum="one"), as_of="2026-10-01")
    _call(paths, sources_md, _row(checksum="two"), as_of="2026-11-01")
    lines = _lines(paths)
    assert [(line["as_of"], line["checksum"]) for line in lines] == [
        ("2026-10-01", "one"),
        ("2026-11-01", "two"),
    ]


def test_the_manifest_directory_is_created(tmp_path: Path, sources_md: Path) -> None:
    paths = Paths(root=tmp_path / "data")
    assert not paths.manifest_dir.exists()
    _call(paths, sources_md, _row())
    assert paths.fetch_manifest.is_file()


def test_a_missing_row_is_added(tmp_path: Path, sources_md: Path) -> None:
    paths = Paths(root=tmp_path / "data")
    assert _call(paths, sources_md, _row()) is True
    assert read_rows(sources_md) == [_row()]


def test_unchanged_metadata_leaves_sources_md_untouched(tmp_path: Path, sources_md: Path) -> None:
    paths = Paths(root=tmp_path / "data")
    upsert(sources_md, _row())
    before = sources_md.read_bytes()
    newer = _row(checksum="def", fetch_date="2026-11-29", notes="later note")
    assert _call(paths, sources_md, newer, as_of="2026-11-29") is False
    assert sources_md.read_bytes() == before
    lines = _lines(paths)
    assert len(lines) == 1
    assert lines[0]["checksum"] == "def"


@pytest.mark.parametrize(
    "change",
    [
        {"licence": "CC0"},
        {"url": "https://example.test/y.csv"},
        {"crs": "EPSG:7844"},
        {"redistribute_public": "false"},
    ],
)
def test_changed_licence_url_crs_or_redistribution_updates_the_row(
    tmp_path: Path, sources_md: Path, change: dict[str, str]
) -> None:
    paths = Paths(root=tmp_path / "data")
    other = _row(source="Boundaries", checksum="zzz")
    upsert(sources_md, other)
    upsert(sources_md, _row())
    changed = _row(**change)
    assert _call(paths, sources_md, changed) is True
    assert read_rows(sources_md) == [other, changed]
    assert len(_lines(paths)) == 1
