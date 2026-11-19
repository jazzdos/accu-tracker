from pathlib import Path

from accu_tracker.abs_states import ABS_STATES_LAYER_URL, ABS_STATES_SOURCE, ingest_abs_states
from accu_tracker.config import Paths
from accu_tracker.sources import read_rows
from tests.abs_service import FakeAbsService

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


def test_abs_states_row_matches_the_code_and_a_first_ingest_leaves_it_alone(
    tmp_path: Path,
) -> None:
    rows = [row for row in read_rows(SOURCES_MD) if row.source == ABS_STATES_SOURCE]
    assert len(rows) == 1
    row = rows[0]
    assert "CC BY 4.0" in row.licence
    assert row.crs == "EPSG:7844"
    assert row.redistribute_public == "true"
    assert row.url == ABS_STATES_LAYER_URL
    copy = tmp_path / "SOURCES.md"
    copy.write_bytes(SOURCES_MD.read_bytes())
    ingest_abs_states(
        Paths(tmp_path / "data"),
        sources_md=copy,
        fetch=FakeAbsService(),
        as_of="2026-11-19",
    )
    assert copy.read_bytes() == SOURCES_MD.read_bytes()
