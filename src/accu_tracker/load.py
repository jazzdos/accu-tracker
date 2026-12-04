"""Load raw snapshots into DuckDB schema ``raw`` for dbt to transform.

The register is read all-varchar and every snapshot loads under the 73 canonical snake case
column names plus ``as_of``, ``source_file`` and ``absent_columns``; typing happens in dbt staging
so a format change in the CSV fails a dbt test, not a Python cast. Each snapshot's header must be a
known layout in ``schema.REGISTER_LAYOUTS``: renamed columns load under their canonical names, and
columns absent from a layout load as null and are named in ``absent_columns``, so dbt can tell a
column a capture lacks from a blank cell. A cp1252 file is decoded in Python to a temporary UTF-8
copy, because DuckDB's reader has no cp1252 without an extension and its latin-1 option corrupts
0x80 to 0x9f. Raw files are never changed. Curated boundaries and CEA polygons are loaded without
geometry (DuckDB spatial is not loaded); ``raw.cea`` is empty until ``accu-tracker curate cea``
has run. ``raw.offsets_rows`` and ``raw.offset_geometry`` hold the curated WA offsets rows and
per-offset geometry summaries, also without geometry, and are empty until
``accu-tracker curate offsets`` has run; a curated offsets file that lacks an expected column fails
the whole load with an error naming the file and the missing columns, and the transaction rolls
back. ``raw.offset_accu_overlap`` holds the geometry-only overlap pairs from
``curated/offset_accu_overlap.parquet`` and is created empty when that file is absent; the same
column check applies to it. Extension auto-install and auto-load are switched off so nothing
reaches the network. ``load_accu_tables`` and ``load_offsets_tables``
each load their own four tables in their own transaction, and the ACCU part reads no offsets
file. ``load_tables`` loads all eight in one transaction.
"""

from __future__ import annotations

import re
import tempfile
from collections.abc import Callable
from pathlib import Path

import duckdb

from accu_tracker.config import Paths
from accu_tracker.offsets import EXPECTED_FIELDS, GEOMETRY_COLUMNS, OVERLAP_COLUMNS, ROWS_COLUMNS
from accu_tracker.schema import (
    REGISTER_COLUMNS,
    check_header,
    decode_register,
    parse_header,
    source_columns,
)

VEGETATION_TREND_DDL = """
create or replace table raw.vegetation_trend (
    project_id varchar,
    year integer,
    extent varchar,
    load_units integer,
    ndvi_median double,
    ndvi_mean double,
    valid_fraction double,
    pixel_count bigint,
    valid_pixels bigint,
    observation_count integer,
    item_ids varchar,
    crs varchar,
    resolution_m double,
    window_start date,
    window_end date,
    run_at timestamp,
    status varchar,
    failure varchar
)
"""
# The offsets results table has the same columns as raw.vegetation_trend, with offset_id in
# place of project_id.
OFFSET_VEGETATION_TREND_DDL = VEGETATION_TREND_DDL.replace(
    "raw.vegetation_trend", "raw.offset_vegetation_trend"
).replace("project_id varchar", "offset_id varchar")
# Ring results (`extent = 'offset_ring'`) go to their own table with the same columns.
OFFSET_RING_VEGETATION_TREND_DDL = OFFSET_VEGETATION_TREND_DDL.replace(
    "raw.offset_vegetation_trend", "raw.offset_ring_vegetation_trend"
)
OFFSET_RING_LAND_FRACTION_DDL = """
create or replace table raw.offset_ring_land_fraction (
    offset_id varchar,
    ring_area_ha double,
    land_area_ha double,
    land_fraction double,
    site_land_fraction double,
    boundary_as_of date,
    source_crs varchar,
    operation_crs varchar,
    area_unit varchar
)
"""
# Results written before pooling lack extent, load_units and valid_pixels; their rows came
# from one whole-project load. Results written before failures were recorded lack status;
# an old row with a null median (a pooled year with no items or no valid pixels) was a
# failure, so its status defaults to failed and the rest to ok. The defaults match
# s2_trend.with_trend_defaults.
VEGETATION_TREND_DEFAULTS = """
update raw.vegetation_trend set
    extent = coalesce(extent, 'project_area'),
    load_units = coalesce(load_units, 1),
    valid_pixels = coalesce(valid_pixels, cast(round(valid_fraction * pixel_count) as bigint)),
    failure = coalesce(
        failure,
        case when status is null and ndvi_median is null then 'legacy=no_valid_pixels' end
    ),
    status = coalesce(status, case when ndvi_median is null then 'failed' else 'ok' end)
"""
CEA_DDL = """
create or replace table raw.cea (
    project_id varchar,
    feature_index integer,
    area_ha_3577 double,
    area_outside_project_ha_3577 double,
    project_area_as_of varchar,
    as_of date,
    geometry_repaired boolean,
    source_crs varchar,
    storage_crs varchar,
    area_crs varchar,
    area_units varchar,
    source_file varchar
)
"""
INTEGER_OFFSET_FIELDS = ("objectid", "id")
OFFSETS_ROWS_DDL = (
    "create or replace table raw.offsets_rows (\n"
    + ",\n".join(
        f"    {name} {'bigint' if name in INTEGER_OFFSET_FIELDS else 'varchar'}"
        for name in EXPECTED_FIELDS
    )
    + ",\n    as_of date\n)"
)
OFFSET_GEOMETRY_DDL = """
create or replace table raw.offset_geometry (
    offset_id varchar,
    as_of date,
    polygon_count bigint,
    repaired_count bigint,
    computed_area_ha double,
    area_crs varchar,
    geometry_fingerprint varchar
)
"""
OFFSET_ACCU_OVERLAP_DDL = """
create or replace table raw.offset_accu_overlap (
    offset_id varchar,
    project_id varchar,
    overlap_ha double,
    share_of_offset double,
    share_of_project double,
    touches_cea boolean,
    cea_overlap_ha double,
    is_sliver boolean,
    offsets_as_of date,
    boundaries_as_of date,
    area_crs varchar
)
"""
GEOMETRY_TABLE_COLUMNS = tuple(name for name in GEOMETRY_COLUMNS if name != "geometry")
ISO_DATE = re.compile(r"^\d{4}-\d{2}-\d{2}$")


def connect(paths: Paths) -> duckdb.DuckDBPyConnection:
    paths.duckdb.parent.mkdir(parents=True, exist_ok=True)
    con = duckdb.connect(str(paths.duckdb))
    con.execute("set autoinstall_known_extensions = false")
    con.execute("set autoload_known_extensions = false")
    con.execute("create schema if not exists raw")
    return con


def _literal(path: Path) -> str:
    return "'" + str(path).replace("'", "''") + "'"


def _as_of_literal(as_of: str) -> str:
    if not ISO_DATE.match(as_of):
        raise ValueError(f"snapshot folder {as_of!r} is not an ISO date")
    return f"date '{as_of}'"


def _register_select(as_of: str, csv_path: Path, utf8_path: Path) -> str:
    """SELECT giving one snapshot canonical columns; writes its UTF-8 copy to ``utf8_path``."""
    data = csv_path.read_bytes()
    try:
        columns = parse_header(data)
        check_header(columns)
    except ValueError as error:
        raise ValueError(f"{csv_path}: {error}") from error
    utf8_path.write_bytes(decode_register(data).encode("utf-8"))
    sources = source_columns(columns)
    renames = ", ".join(
        f'"{sources[header]}" as {column}' if header in sources else f"null::varchar as {column}"
        for header, column in REGISTER_COLUMNS.items()
    )
    absent = ", ".join(
        f"'{column}'" for header, column in REGISTER_COLUMNS.items() if header not in sources
    )
    return (
        f"select {renames}, {_as_of_literal(as_of)} as as_of, "
        f"'{csv_path.name}' as source_file, "
        f"[{absent}]::varchar[] as absent_columns "
        f"from read_csv({_literal(utf8_path)}, header = true, all_varchar = true)"
    )


def load_register(con: duckdb.DuckDBPyConnection, paths: Paths) -> int:
    snapshots = paths.register_snapshots()
    if not snapshots:
        raise FileNotFoundError(f"no register snapshots under {paths.register_dir}")
    with tempfile.TemporaryDirectory(prefix="accu-register-") as tmp:
        selects = [
            _register_select(as_of, csv_path, Path(tmp) / f"{as_of}.csv")
            for as_of, csv_path in snapshots
        ]
        con.execute(
            "create or replace table raw.register_snapshots as " + " union all ".join(selects)
        )
    return _count(con, "raw.register_snapshots")


def load_boundaries(con: duckdb.DuckDBPyConnection, paths: Paths) -> int:
    files = sorted(paths.boundaries_curated.glob("*.parquet"))
    if not files:
        raise FileNotFoundError(
            f"no curated boundaries under {paths.boundaries_curated}; "
            "run `accu-tracker curate boundaries`"
        )
    selects = [f"select * exclude (geometry) from read_parquet({_literal(f)})" for f in files]
    con.execute("create or replace table raw.boundaries as " + " union all by name ".join(selects))
    return _count(con, "raw.boundaries")


def load_cea(con: duckdb.DuckDBPyConnection, paths: Paths) -> int:
    con.execute(CEA_DDL)
    if paths.cea_parquet.is_file():
        con.execute(
            "insert into raw.cea by name "
            "select * exclude (geometry, as_of), as_of::date as as_of "
            f"from read_parquet({_literal(paths.cea_parquet)})"
        )
    return _count(con, "raw.cea")


def load_vegetation_trend(con: duckdb.DuckDBPyConnection, paths: Paths) -> int:
    con.execute(VEGETATION_TREND_DDL)
    if paths.vegetation_trend.is_file():
        con.execute(
            "insert into raw.vegetation_trend by name "
            f"select * from read_parquet({_literal(paths.vegetation_trend)})"
        )
        con.execute(VEGETATION_TREND_DEFAULTS)
    return _count(con, "raw.vegetation_trend")


def _insert_offsets_files(
    con: duckdb.DuckDBPyConnection, table: str, folder: Path, columns: tuple[str, ...]
) -> None:
    """Insert every curated parquet file in ``folder`` into ``table``, never reading geometry."""
    selected = ", ".join(name for name in columns if name != "as_of")
    for file in sorted(folder.glob("*.parquet")):
        present = con.sql(f"select * from read_parquet({_literal(file)}) limit 0").columns
        missing = [name for name in columns if name not in present]
        if missing:
            raise ValueError(f"{file}: missing columns {missing!r}")
        con.execute(
            f"insert into {table} by name "
            f"select {selected}, as_of::date as as_of from read_parquet({_literal(file)})"
        )


def load_offsets_rows(con: duckdb.DuckDBPyConnection, paths: Paths) -> int:
    con.execute(OFFSETS_ROWS_DDL)
    _insert_offsets_files(con, "raw.offsets_rows", paths.offsets_curated / "rows", ROWS_COLUMNS)
    return _count(con, "raw.offsets_rows")


def load_offset_geometry(con: duckdb.DuckDBPyConnection, paths: Paths) -> int:
    con.execute(OFFSET_GEOMETRY_DDL)
    _insert_offsets_files(
        con, "raw.offset_geometry", paths.offsets_curated / "geometry", GEOMETRY_TABLE_COLUMNS
    )
    return _count(con, "raw.offset_geometry")


def load_offset_accu_overlap(con: duckdb.DuckDBPyConnection, paths: Paths) -> int:
    con.execute(OFFSET_ACCU_OVERLAP_DDL)
    file = paths.offset_accu_overlap_parquet
    if file.is_file():
        present = con.sql(f"select * from read_parquet({_literal(file)}) limit 0").columns
        missing = [name for name in OVERLAP_COLUMNS if name not in present]
        if missing:
            raise ValueError(f"{file}: missing columns {missing!r}")
        selected = ", ".join(name for name in OVERLAP_COLUMNS if not name.endswith("_as_of"))
        con.execute(
            "insert into raw.offset_accu_overlap by name "
            f"select {selected}, offsets_as_of::date as offsets_as_of, "
            f"boundaries_as_of::date as boundaries_as_of from read_parquet({_literal(file)})"
        )
    return _count(con, "raw.offset_accu_overlap")


def _load_offset_trend_file(con: duckdb.DuckDBPyConnection, table: str, file: Path) -> None:
    """Insert the trend results at ``file`` into ``table``, renaming project_id to offset_id."""
    schema, name = table.split(".")
    columns = [
        row[0]
        for row in con.sql(
            "select column_name from information_schema.columns "
            f"where table_schema = '{schema}' and table_name = '{name}' "
            "order by ordinal_position"
        ).fetchall()
    ]
    expected = ["project_id" if column == "offset_id" else column for column in columns]
    present = con.sql(f"select * from read_parquet({_literal(file)}) limit 0").columns
    missing = [column for column in expected if column not in present]
    if missing:
        raise ValueError(f"{file}: missing columns {missing!r}")
    con.execute(
        f"insert into {table} by name "
        "select * exclude (project_id), project_id as offset_id "
        f"from read_parquet({_literal(file)})"
    )


def load_offset_vegetation_trend(con: duckdb.DuckDBPyConnection, paths: Paths) -> int:
    con.execute(OFFSET_VEGETATION_TREND_DDL)
    if paths.offset_vegetation_trend.is_file():
        _load_offset_trend_file(con, "raw.offset_vegetation_trend", paths.offset_vegetation_trend)
    return _count(con, "raw.offset_vegetation_trend")


def load_offset_ring_vegetation_trend(con: duckdb.DuckDBPyConnection, paths: Paths) -> int:
    con.execute(OFFSET_RING_VEGETATION_TREND_DDL)
    if paths.offset_ring_vegetation_trend.is_file():
        _load_offset_trend_file(
            con, "raw.offset_ring_vegetation_trend", paths.offset_ring_vegetation_trend
        )
    return _count(con, "raw.offset_ring_vegetation_trend")


def load_offset_ring_land_fraction(con: duckdb.DuckDBPyConnection, paths: Paths) -> int:
    con.execute(OFFSET_RING_LAND_FRACTION_DDL)
    file = paths.offset_ring_land_fraction
    if file.is_file():
        present = con.sql(f"select * from read_parquet({_literal(file)}) limit 0").columns
        expected = [
            row[0]
            for row in con.sql(
                "select column_name from information_schema.columns "
                "where table_schema = 'raw' and table_name = 'offset_ring_land_fraction'"
            ).fetchall()
        ]
        missing = [name for name in expected if name not in present]
        if missing:
            raise ValueError(f"{file}: missing columns {missing!r}")
        con.execute(
            "insert into raw.offset_ring_land_fraction by name "
            "select * exclude (offset_id, boundary_as_of), "
            "cast(offset_id as varchar) as offset_id, "
            "cast(boundary_as_of as date) as boundary_as_of "
            f"from read_parquet({_literal(file)})"
        )
    return _count(con, "raw.offset_ring_land_fraction")


def _count(con: duckdb.DuckDBPyConnection, table: str) -> int:
    row = con.sql(f"select count(*) from {table}").fetchone()
    return int(row[0]) if row else 0


ACCU_LOADERS: tuple[tuple[str, Callable[[duckdb.DuckDBPyConnection, Paths], int]], ...] = (
    ("register_snapshots", load_register),
    ("boundaries", load_boundaries),
    ("cea", load_cea),
    ("vegetation_trend", load_vegetation_trend),
)
OFFSETS_LOADERS: tuple[tuple[str, Callable[[duckdb.DuckDBPyConnection, Paths], int]], ...] = (
    ("offsets_rows", load_offsets_rows),
    ("offset_geometry", load_offset_geometry),
    ("offset_accu_overlap", load_offset_accu_overlap),
    ("offset_vegetation_trend", load_offset_vegetation_trend),
    ("offset_ring_vegetation_trend", load_offset_ring_vegetation_trend),
    ("offset_ring_land_fraction", load_offset_ring_land_fraction),
)


def _load_in_one_transaction(
    paths: Paths,
    loaders: tuple[tuple[str, Callable[[duckdb.DuckDBPyConnection, Paths], int]], ...],
) -> dict[str, int]:
    """Run ``loaders`` in order inside one transaction; any failure rolls all of them back."""
    con = connect(paths)
    try:
        con.begin()
        try:
            counts = {name: loader(con, paths) for name, loader in loaders}
        except BaseException:
            con.rollback()
            raise
        con.commit()
        return counts
    finally:
        con.close()


def load_tables(paths: Paths) -> dict[str, int]:
    """(Re)build every ``raw`` table from the data root in one transaction; returns row counts.

    Any failure rolls back, so ``raw`` keeps the previous load and dbt never sees a half-built
    schema.
    """
    return _load_in_one_transaction(paths, (*ACCU_LOADERS, *OFFSETS_LOADERS))


def load_accu_tables(paths: Paths) -> dict[str, int]:
    """(Re)build only the four ACCU ``raw`` tables in one transaction; returns row counts.

    Nothing under ``curated/offsets/`` and neither offsets parquet file is opened, so an
    unreadable offsets file cannot fail this load, and existing offsets tables are left as they are.
    """
    return _load_in_one_transaction(paths, ACCU_LOADERS)


def load_offsets_tables(paths: Paths) -> dict[str, int]:
    """(Re)build only the four offsets ``raw`` tables in one transaction; returns row counts."""
    return _load_in_one_transaction(paths, OFFSETS_LOADERS)


LOAD_ALL_KEYS = ("register_snapshots", "boundaries", "cea", "vegetation_trend")


def load_all(paths: Paths) -> dict[str, int]:
    """``load_tables`` restricted to the original four tables' counts."""
    counts = load_tables(paths)
    return {key: counts[key] for key in LOAD_ALL_KEYS}
