import duckdb

from accu_tracker.config import Paths
from accu_tracker.sources import read_rows

TABLES = [
    "raw.register_snapshots",
    "staging.stg_register",
    "snapshots.snap_project",
    "marts.dim_project",
    "marts.fct_issuance",
    "marts.fct_project_area",
    "marts.missing_boundaries",
    "marts.fct_vegetation_summary",
]


def test_cli_pipeline_matches_the_library_pipeline(pipeline: Paths, warehouse: Paths) -> None:
    via_cli = duckdb.connect(str(pipeline.duckdb), read_only=True)
    via_lib = duckdb.connect(str(warehouse.duckdb), read_only=True)
    try:
        for table in TABLES:
            assert (
                via_cli.sql(f"select count(*) from {table}").fetchone()
                == via_lib.sql(f"select count(*) from {table}").fetchone()
            ), table
    finally:
        via_cli.close()
        via_lib.close()


def test_cli_pipeline_records_both_sources(pipeline: Paths) -> None:
    rows = read_rows(pipeline.root / "SOURCES.md")
    assert sorted(row.source for row in rows) == [
        "ACCU Scheme project areas (data.gov.au)",
        "CER ACCU Scheme project register",
    ]
    assert all(row.licence.startswith("CC BY 4.0") for row in rows)
