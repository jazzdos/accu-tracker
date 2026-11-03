from pathlib import Path

from accu_tracker.sources import read_rows

SOURCES_MD = Path(__file__).resolve().parents[1] / "data" / "SOURCES.md"


def test_boundaries_row_records_the_synthetic_parcel_id() -> None:
    rows = [
        row
        for row in read_rows(SOURCES_MD)
        if row.source == "ACCU Scheme project areas (data.gov.au)"
    ]
    assert len(rows) == 1
    notes = rows[0].notes
    assert "no per-part parcel id" in notes
    assert "<project_id>:<part_index:04d>" in notes
    assert "may change between snapshots" in notes
