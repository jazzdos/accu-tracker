from pathlib import Path

import pytest

from accu_tracker import export
from accu_tracker.sources import HEADER, SEPARATOR, SourceRow, read_rows, upsert

REPO_SOURCES = Path(__file__).resolve().parents[1] / "data" / "SOURCES.md"
TEMPLATE = f"# Data sources\n\nOne row per dataset.\n\n{HEADER}\n{SEPARATOR}\n"


def _row(source: str = "CER register", checksum: str = "abc") -> SourceRow:
    return SourceRow(
        source=source,
        url="https://example.test/x.csv",
        licence="CC BY 4.0",
        fetch_date="2026-10-29",
        checksum=checksum,
        crs="n/a",
        redistribute_public="true",
        notes="first | note",
    )


def test_upsert_appends_a_row_and_keeps_the_preamble(tmp_path: Path) -> None:
    path = tmp_path / "SOURCES.md"
    path.write_text(TEMPLATE)
    upsert(path, _row())
    text = path.read_text()
    assert text.startswith("# Data sources\n\nOne row per dataset.")
    assert text.count(HEADER) == 1
    expected = (
        "| CER register | https://example.test/x.csv | CC BY 4.0 | 2026-10-29 | abc | n/a "
        "| true | first / note |"
    )
    assert expected in text


def test_upsert_replaces_the_row_with_the_same_source(tmp_path: Path) -> None:
    path = tmp_path / "SOURCES.md"
    path.write_text(TEMPLATE)
    upsert(path, _row(checksum="abc"))
    upsert(path, _row(source="Boundaries", checksum="zzz"))
    rows = upsert(path, _row(checksum="def"))
    assert [(r.source, r.checksum) for r in rows] == [
        ("Boundaries", "zzz"),
        ("CER register", "def"),
    ]
    assert [(r.source, r.checksum) for r in read_rows(path)] == [
        ("Boundaries", "zzz"),
        ("CER register", "def"),
    ]


def test_upsert_creates_the_file_when_missing(tmp_path: Path) -> None:
    path = tmp_path / "data" / "SOURCES.md"
    upsert(path, _row())
    assert read_rows(path) == [
        SourceRow(
            source="CER register",
            url="https://example.test/x.csv",
            licence="CC BY 4.0",
            fetch_date="2026-10-29",
            checksum="abc",
            crs="n/a",
            redistribute_public="true",
            notes="first / note",
        )
    ]


def test_upsert_keeps_notes_in_a_file_without_a_header(tmp_path: Path) -> None:
    path = tmp_path / "SOURCES.md"
    path.write_text("# My notes\n\nhand-written text\n")
    upsert(path, _row())
    text = path.read_text()
    assert text.startswith("# My notes\n\nhand-written text\n\n" + HEADER)
    assert text.count(HEADER) == 1
    assert [r.source for r in read_rows(path)] == ["CER register"]


def test_upsert_keeps_text_after_the_table(tmp_path: Path) -> None:
    path = tmp_path / "SOURCES.md"
    path.write_text(TEMPLATE + "\nFooter note\n| stray | line\n")
    upsert(path, _row())
    upsert(path, _row(source="Boundaries"))
    text = path.read_text()
    assert text.endswith("\nFooter note\n| stray | line\n")
    assert [r.source for r in read_rows(path)] == ["CER register", "Boundaries"]


def test_upsert_leaves_no_temp_file(tmp_path: Path) -> None:
    path = tmp_path / "SOURCES.md"
    upsert(path, _row())
    assert [p.name for p in tmp_path.iterdir()] == ["SOURCES.md"]


def test_upsert_keeps_the_original_when_the_write_fails(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    path = tmp_path / "SOURCES.md"
    path.write_text(TEMPLATE)

    def boom(src: object, dst: object) -> None:
        raise OSError("disk full")

    monkeypatch.setattr("accu_tracker.sources.os.replace", boom)
    with pytest.raises(OSError):
        upsert(path, _row())
    assert path.read_text() == TEMPLATE


def test_header_without_separator_raises(tmp_path: Path) -> None:
    path = tmp_path / "SOURCES.md"
    path.write_text(f"# x\n\n{HEADER}\n")
    with pytest.raises(ValueError, match="separator"):
        upsert(path, _row())


def test_from_line_rejects_a_bad_cell_count() -> None:
    with pytest.raises(ValueError, match="expected 8 cells, got 2"):
        SourceRow.from_line("| a | b |")


def test_repo_sources_has_the_dea_sentinel2_row() -> None:
    rows = [r for r in read_rows(REPO_SOURCES) if r.source == export.DEA_S2_SOURCE]
    assert len(rows) == 1
    row = rows[0]
    assert row.redistribute_public == "true"
    assert row.url.startswith("https://")
    assert row.fetch_date == "2026-11-03"
    assert row.checksum.startswith("n/a")
    assert "3577" in row.crs
    assert "Creative Commons Attribution 4.0" in row.licence
    assert "Commonwealth of Australia (Geoscience Australia)" in row.notes
    assert "were not fetched" not in row.notes
    assert "Released under Creative Commons Attribution 4.0 International Licence." in row.notes
    assert "Contains modified Copernicus Sentinel data 2015-present." in row.notes


@pytest.mark.parametrize("product", ["2a", "2b", "2c"])
def test_repo_sources_dea_row_cites_both_product_pages(product: str) -> None:
    notes = next(r for r in read_rows(REPO_SOURCES) if r.source == export.DEA_S2_SOURCE).notes
    assert f"dea-surface-reflectance-nbart-sentinel-{product}-msi/" in notes
    assert f"dea-surface-reflectance-sentinel-{product}-msi/" in notes


def test_repo_sources_has_the_wa_offsets_row() -> None:
    note_path = "docs/research/2026-11-15-wa-offsets-register-licence.md"
    rows = [
        r for r in read_rows(REPO_SOURCES) if r.source == "WA Offsets Register - Offsets (DWER-078)"
    ]
    assert len(rows) == 1
    row = rows[0]
    assert row.url == (
        "https://public-services.slip.wa.gov.au/public/rest/services/"
        "SLIP_Public_Services/Environment/MapServer/58"
    )
    assert row.crs == "EPSG:7844"
    assert row.redistribute_public == "true"
    assert row.checksum == "n/a (paged service responses; per-fetch checksum in the manifest)"
    assert row.licence.strip()
    assert "Custom (Active Acceptance)" in row.licence
    assert "Creative Commons Non-Commercial (Any)" in row.licence
    assert "https://catalogue.data.wa.gov.au/dataset/offsets-register-offsets" in row.notes
    assert note_path in row.notes
    assert "2026-11-18" in row.notes
    assert "CC BY-NC 4.0" in row.notes
    assert "DWER was not asked" in row.notes
    assert "pending Jarrod's decision" not in row.notes
    assert "no dataset fetch has happened" not in row.notes
    assert (REPO_SOURCES.parents[1] / note_path).is_file()


def test_repo_sources_lets_the_trend_table_export() -> None:
    export.check_redistributable(REPO_SOURCES, {"trend": export.TABLE_SOURCES["trend"]})
