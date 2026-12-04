import contextlib
import io
import json
import shutil
from collections.abc import Callable, Iterator
from pathlib import Path
from typing import Any

import duckdb
import pandas as pd
import pyarrow as pa
import pyarrow.parquet as pq
import pytest
import yaml

from accu_tracker.boundaries import curate
from accu_tracker.cli import main
from accu_tracker.config import Paths
from accu_tracker.load import load_all, load_tables
from accu_tracker.offsets import (
    EXPECTED_FIELDS,
    GEOMETRY_COLUMNS,
    OVERLAP_COLUMNS,
    ROWS_COLUMNS,
    curate_offset_accu_overlap,
    curate_offsets,
)
from accu_tracker.snapshots import DbtError, run_dbt, warned_tests
from tests.fixture_root import build_fixture_root, lay_offsets_snapshots

AS_OFS = ("2026-10-15", "2026-11-15")
GEOMETRY_TABLE_COLUMNS = [name for name in GEOMETRY_COLUMNS if name != "geometry"]


def _curate_boundaries(paths: Paths) -> None:
    curate(
        paths.raw / "boundaries" / "2026-09-17" / "accu_projectareas.zip",
        "2026-09-17",
        paths.boundaries_parquet("2026-09-17"),
    )


def _columns(con: duckdb.DuckDBPyConnection, table: str) -> dict[str, str]:
    rows = con.execute(
        "select column_name, data_type from information_schema.columns "
        "where table_schema = 'raw' and table_name = ? order by ordinal_position",
        [table],
    ).fetchall()
    return {name: dtype for name, dtype in rows}


def _count(con: duckdb.DuckDBPyConnection, table: str) -> int:
    row = con.execute(f"select count(*) from {table}").fetchone()
    assert row is not None
    return int(row[0])


@pytest.fixture(scope="module")
def loaded_root(tmp_path_factory: pytest.TempPathFactory) -> Iterator[Paths]:
    root = build_fixture_root(tmp_path_factory.mktemp("offsets-staging") / "data")
    paths = Paths(root=root)
    _curate_boundaries(paths)
    lay_offsets_snapshots(root)
    for as_of in AS_OFS:
        curate_offsets(paths, as_of)
    yield paths


def _run_load(paths: Paths) -> tuple[int, str]:
    out = io.StringIO()
    with contextlib.redirect_stdout(out):
        code = main(["--data-root", str(paths.root), "load"])
    return code, out.getvalue()


def test_load_stages_both_offsets_tables(loaded_root: Paths) -> None:
    code, stdout = _run_load(loaded_root)
    assert code == 0
    assert "offsets_rows: 28" in stdout
    assert "offset_geometry: 20" in stdout
    con = duckdb.connect(str(loaded_root.duckdb), read_only=True)
    try:
        assert _count(con, "raw.offsets_rows") == 28
        assert _count(con, "raw.offset_geometry") == 20
        rows = _columns(con, "offsets_rows")
        geometry = _columns(con, "offset_geometry")
        assert list(rows) == [*EXPECTED_FIELDS, "as_of"]
        assert rows["objectid"] == "BIGINT"
        assert rows["id"] == "BIGINT"
        assert rows["as_of"] == "DATE"
        assert list(geometry) == GEOMETRY_TABLE_COLUMNS
        assert "geometry" not in geometry
        assert geometry["as_of"] == "DATE"
        rows_per_as_of = con.execute(
            "select as_of::varchar, count(*) from raw.offsets_rows group by 1 order by 1"
        ).fetchall()
        assert rows_per_as_of == [(as_of, 14) for as_of in AS_OFS]
        geometry_per_as_of = con.execute(
            "select as_of::varchar, count(*) from raw.offset_geometry group by 1 order by 1"
        ).fetchall()
        assert geometry_per_as_of == [(as_of, 10) for as_of in AS_OFS]
    finally:
        con.close()


def test_load_all_keeps_four_keys_and_offsets_tables_start_empty(tmp_path: Path) -> None:
    paths = Paths(root=build_fixture_root(tmp_path / "data"))
    _curate_boundaries(paths)
    counts = load_all(paths)
    assert list(counts) == ["register_snapshots", "boundaries", "cea", "vegetation_trend"]
    con = duckdb.connect(str(paths.duckdb), read_only=True)
    try:
        assert _count(con, "raw.offsets_rows") == 0
        assert _count(con, "raw.offset_geometry") == 0
        assert list(_columns(con, "offsets_rows")) == list(ROWS_COLUMNS)
        assert list(_columns(con, "offset_geometry")) == GEOMETRY_TABLE_COLUMNS
    finally:
        con.close()


def test_load_tables_returns_all_ten_counts(loaded_root: Paths) -> None:
    counts = load_tables(loaded_root)
    assert list(counts) == [
        "register_snapshots",
        "boundaries",
        "cea",
        "vegetation_trend",
        "offsets_rows",
        "offset_geometry",
        "offset_accu_overlap",
        "offset_vegetation_trend",
        "offset_ring_vegetation_trend",
        "offset_ring_land_fraction",
    ]
    assert counts["offsets_rows"] == 28
    assert counts["offset_geometry"] == 20
    assert counts["offset_accu_overlap"] == 0
    assert counts["offset_vegetation_trend"] == 0
    assert counts["offset_ring_vegetation_trend"] == 0
    assert counts["offset_ring_land_fraction"] == 0


def _tampered_root(loaded_root: Paths, tmp_path: Path) -> Paths:
    """A copy of the loaded root whose ``raw`` schema comes from a good earlier load."""
    root = tmp_path / "data"
    shutil.copytree(loaded_root.root, root)
    paths = Paths(root=root)
    load_tables(paths)
    return paths


def _drop_column(path: Path, column: str) -> None:
    table = pq.read_table(path)
    pq.write_table(table.drop_columns([column]), path)


def _register_content(paths: Paths) -> list[tuple[object, ...]]:
    con = duckdb.connect(str(paths.duckdb), read_only=True)
    try:
        return con.execute(
            "select project_id, as_of from raw.register_snapshots order by all"
        ).fetchall()
    finally:
        con.close()


def test_load_tables_rejects_rows_file_missing_a_column_and_rolls_back(
    loaded_root: Paths, tmp_path: Path
) -> None:
    paths = _tampered_root(loaded_root, tmp_path)
    before = _register_content(paths)
    _drop_column(paths.offsets_rows_parquet("2026-11-15"), "o_type")
    with pytest.raises(ValueError, match="o_type"):
        load_tables(paths)
    assert _register_content(paths) == before
    con = duckdb.connect(str(paths.duckdb), read_only=True)
    try:
        assert _count(con, "raw.offsets_rows") == 28
    finally:
        con.close()


def test_load_tables_rejects_geometry_file_missing_a_column_and_rolls_back(
    loaded_root: Paths, tmp_path: Path
) -> None:
    paths = _tampered_root(loaded_root, tmp_path)
    before = _register_content(paths)
    _drop_column(paths.offsets_geometry_parquet("2026-10-15"), "geometry_fingerprint")
    with pytest.raises(ValueError, match="geometry_fingerprint"):
        load_tables(paths)
    assert _register_content(paths) == before


def test_load_without_an_overlap_file_creates_an_empty_table(loaded_root: Paths) -> None:
    assert not loaded_root.offset_accu_overlap_parquet.exists()
    load_tables(loaded_root)
    con = duckdb.connect(str(loaded_root.duckdb), read_only=True)
    try:
        assert _count(con, "raw.offset_accu_overlap") == 0
        assert list(_columns(con, "offset_accu_overlap")) == list(OVERLAP_COLUMNS)
    finally:
        con.close()


def test_load_reads_the_curated_overlap_file(loaded_root: Paths, tmp_path: Path) -> None:
    paths = _tampered_root(loaded_root, tmp_path)
    curate_offset_accu_overlap(paths)
    counts = load_tables(paths)
    assert counts["offset_accu_overlap"] == 1
    con = duckdb.connect(str(paths.duckdb), read_only=True)
    try:
        columns = _columns(con, "offset_accu_overlap")
        assert columns["offsets_as_of"] == "DATE"
        assert columns["boundaries_as_of"] == "DATE"
        assert columns["is_sliver"] == "BOOLEAN"
        assert columns["touches_cea"] == "BOOLEAN"
        row = con.execute(
            "select offset_id, project_id, offsets_as_of::varchar, area_crs "
            "from raw.offset_accu_overlap"
        ).fetchall()
        assert row == [("900001", "ERF101365", "2026-11-15", "EPSG:3577")]
    finally:
        con.close()


def test_load_tables_rejects_overlap_file_missing_a_column(
    loaded_root: Paths, tmp_path: Path
) -> None:
    paths = _tampered_root(loaded_root, tmp_path)
    curate_offset_accu_overlap(paths)
    _drop_column(paths.offset_accu_overlap_parquet, "is_sliver")
    with pytest.raises(ValueError, match="offset_accu_overlap.parquet.*is_sliver"):
        load_tables(paths)


OLD, NEW = "2026-10-15", "2026-11-15"
FLAGS = (
    "is_land_acquisition",
    "is_rehabilitation",
    "is_onground_management",
    "is_restoration",
    "is_offset_funds",
    "is_other",
)


@pytest.fixture(scope="module")
def staged(loaded_root: Paths) -> Iterator[duckdb.DuckDBPyConnection]:
    load_tables(loaded_root)
    run_dbt(["build", "--select", "tag:offsets"], paths=loaded_root)
    con = duckdb.connect(str(loaded_root.duckdb), read_only=True)
    try:
        yield con
    finally:
        con.close()


def _one(con: duckdb.DuckDBPyConnection, sql: str, *params: object) -> tuple[object, ...]:
    row = con.execute(sql, list(params)).fetchone()
    assert row is not None
    return row


def _column_type(con: duckdb.DuckDBPyConnection, table: str, column: str) -> str:
    return str(
        _one(
            con,
            "select data_type from information_schema.columns "
            "where table_schema = 'staging' and table_name = ? and column_name = ?",
            table,
            column,
        )[0]
    )


def test_offset_type_quotes_are_stripped(staged: duckdb.DuckDBPyConnection) -> None:
    assert _one(
        staged, "select count(*) from staging.stg_offset_rows where offset_type like '%''%'"
    ) == (0,)
    assert _one(
        staged,
        "select offset_type from staging.stg_offsets where offset_id = 900001 and as_of = ?",
        OLD,
    ) == ("Rehabilitation",)


QUOTED_OR_EMPTY = (
    "offset_bioregions like '''%' or offset_bioregions like '%''' or offset_bioregions = '' "
    "or project_bioregions like '''%' or project_bioregions like '%''' or project_bioregions = '' "
    "or assessment_criterion like '''%' or assessment_criterion like '%''' "
    "or assessment_criterion = ''"
)


def test_bioregion_and_criterion_quotes_are_stripped(staged: duckdb.DuckDBPyConnection) -> None:
    for table in ("staging.stg_offset_rows", "staging.stg_offsets"):
        assert _one(staged, f"select count(*) from {table} where {QUOTED_OR_EMPTY}") == (0,)


def test_two_bioregion_value_keeps_its_comma(staged: duckdb.DuckDBPyConnection) -> None:
    sql = (
        "select offset_bioregions, project_bioregions from staging.stg_offsets "
        "where offset_id = ? and as_of = ?"
    )
    assert _one(staged, sql, 900003, OLD) == ("Avon Wheatbelt,Mallee", "Avon Wheatbelt,Mallee")
    assert _one(staged, sql, 900002, OLD) == ("Swan Coastal Plain", "Swan Coastal Plain")


def test_two_quote_blanks_become_null(staged: duckdb.DuckDBPyConnection) -> None:
    assert _one(
        staged,
        "select offset_bioregions, project_bioregions, assessment_criterion "
        "from staging.stg_offsets where offset_id = 900010 and as_of = ?",
        OLD,
    ) == (None, None, None)
    rows = _one(
        staged,
        "select count(*) from staging.stg_offset_rows where offset_id = 900010 and as_of = ?",
        OLD,
    )
    assert isinstance(rows[0], int) and rows[0] >= 1
    assert _one(
        staged,
        "select count(*) from staging.stg_offset_rows where offset_id = 900010 and as_of = ? "
        "and (offset_bioregions is not null or project_bioregions is not null "
        "or assessment_criterion is not null)",
        OLD,
    ) == (0,)


def test_assessment_criterion_quoted_and_unquoted_both_clean(
    staged: duckdb.DuckDBPyConnection,
) -> None:
    sql = "select assessment_criterion from staging.stg_offsets where offset_id = ? and as_of = ?"
    assert _one(staged, sql, 900001, OLD) == ("Fixture assessment criterion",)
    assert _one(staged, sql, 900008, OLD) == ("Fixture assessment criterion",)
    assert _one(staged, sql, 900006, OLD) == ("Fixture criterion, with a comma",)


def test_unquote_leaves_other_text_columns_alone(staged: duckdb.DuckDBPyConnection) -> None:
    assert _one(
        staged,
        "select offset_location, offset_type from staging.stg_offsets "
        "where offset_id = 900001 and as_of = ?",
        OLD,
    ) == ("Fixture offset location 900001", "Rehabilitation")


def test_type_flags_for_a_two_token_offset(staged: duckdb.DuckDBPyConnection) -> None:
    row = _one(
        staged,
        f"select {', '.join(FLAGS)} from staging.stg_offsets "
        "where offset_id = 900002 and as_of = ?",
        OLD,
    )
    assert dict(zip(FLAGS, row, strict=True)) == {
        "is_land_acquisition": False,
        "is_rehabilitation": False,
        "is_onground_management": True,
        "is_restoration": True,
        "is_offset_funds": False,
        "is_other": False,
    }


def test_single_space_values_are_null(staged: duckdb.DuckDBPyConnection) -> None:
    assert _one(
        staged,
        "select project_area_ha from staging.stg_offsets where offset_id = 900005 and as_of = ?",
        OLD,
    ) == (None,)
    assert _one(
        staged,
        "select decision_number from staging.stg_offsets where offset_id = 900001 and as_of = ?",
        OLD,
    ) == (None,)


def test_stated_area_is_double(staged: duckdb.DuckDBPyConnection) -> None:
    assert _column_type(staged, "stg_offsets", "stated_area_ha") == "DOUBLE"
    assert _column_type(staged, "stg_offsets", "project_area_ha") == "DOUBLE"
    assert _one(
        staged,
        "select stated_area_ha from staging.stg_offsets where offset_id = 900007 and as_of = ?",
        OLD,
    ) == (None,)
    assert _one(
        staged,
        "select stated_area_ha from staging.stg_offsets where offset_id = 900001 and as_of = ?",
        OLD,
    ) == (3.59,)


def test_decision_date_is_date_with_placeholder_flag(staged: duckdb.DuckDBPyConnection) -> None:
    assert _column_type(staged, "stg_offsets", "decision_date") == "DATE"
    assert _column_type(staged, "stg_offsets", "decision_date_is_placeholder") == "BOOLEAN"
    sql = (
        "select decision_date::varchar, decision_date_is_placeholder "
        "from staging.stg_offsets where offset_id = ? and as_of = ?"
    )
    assert _one(staged, sql, 900001, OLD) == ("2019-03-12", False)
    assert _one(staged, sql, 900006, OLD) == (None, True)


def test_fund_only_flag(staged: duckdb.DuckDBPyConnection) -> None:
    sql = (
        "select is_fund_only, is_offset_funds, is_onground_management "
        "from staging.stg_offsets where offset_id = ? and as_of = ?"
    )
    assert _one(staged, sql, 900003, OLD)[0] is True
    assert _one(staged, sql, 900004, OLD) == (False, True, True)


def test_statutory_part(staged: duckdb.DuckDBPyConnection) -> None:
    for as_of in AS_OFS:
        rows = staged.execute(
            "select offset_id, statutory_part from staging.stg_offsets where as_of = ?", [as_of]
        ).fetchall()
        assert len(rows) == 10
        for offset_id, part in rows:
            if str(offset_id) == "900005":
                assert part == "Part IV"
            else:
                assert part == "Part V"


def test_stg_offsets_is_one_row_per_offset_and_snapshot(staged: duckdb.DuckDBPyConnection) -> None:
    per_as_of = staged.execute(
        "select as_of::varchar, count(*) from staging.stg_offsets group by 1 order by 1"
    ).fetchall()
    assert per_as_of == [(OLD, 10), (NEW, 10)]
    assert _one(
        staged,
        "select count(*) from (select as_of, offset_id from staging.stg_offsets "
        "group by 1, 2 having count(*) > 1)",
    ) == (0,)
    assert _one(
        staged,
        "select count(*) from staging.stg_offsets "
        "where polygon_count is distinct from polygon_row_count or geometry_fingerprint is null",
    ) == (0,)
    assert _one(staged, "select count(*) from staging.stg_offset_rows") == (28,)


def test_offset_with_differing_residual_impact_appears_once(
    staged: duckdb.DuckDBPyConnection,
) -> None:
    for as_of in AS_OFS:
        distinct_values = _one(
            staged,
            "select count(distinct residual_impact) from staging.stg_offset_rows "
            "where offset_id = 900009 and as_of = ?",
            as_of,
        )[0]
        assert distinct_values == 2
        assert _one(
            staged,
            "select count(*) from staging.stg_offsets where offset_id = 900009 and as_of = ?",
            as_of,
        ) == (1,)
    assert "residual_impact" not in {
        row[0]
        for row in staged.execute(
            "select column_name from information_schema.columns "
            "where table_schema = 'staging' and table_name = 'stg_offsets'"
        ).fetchall()
    }


def test_offsets_models_are_empty_when_nothing_is_curated(
    query: duckdb.DuckDBPyConnection,
) -> None:
    assert query.sql("select count(*) from staging.stg_offsets").fetchone() == (0,)
    assert query.sql("select count(*) from staging.stg_offset_rows").fetchone() == (0,)


# Singular tests and the tag rule: every offsets node carries the tag, nothing else does.
SINGULAR_TESTS = (
    "assert_offset_maps_to_one_project",
    "assert_offset_attributes_agree_across_polygon_rows",
    "assert_offset_values_parse",
    "warn_unknown_offset_type_token",
)
MODELS = ("stg_offset_rows", "stg_offsets")
TOKEN_FAILURES_SQL = (
    "select as_of::varchar, offset_id, offset_type, unknown_token "
    "from dbt_test__audit.warn_unknown_offset_type_token"
)


def _edit_rows(paths: Paths, as_of: str, edit: Callable[[pd.DataFrame], None]) -> None:
    """Rewrite the curated rows parquet of one snapshot after ``edit`` changes the frame."""
    path = paths.offsets_rows_parquet(as_of)
    schema = pq.read_schema(path)
    frame = pq.read_table(path).to_pandas()
    edit(frame)
    pq.write_table(pa.Table.from_pandas(frame, schema=schema, preserve_index=False), path)


def _tamper_and_build(
    loaded_root: Paths, tmp_path: Path, edit: Callable[[pd.DataFrame], None]
) -> Paths:
    """Copy the curated fixture, edit one snapshot's rows, load, and run the offsets build."""
    root = tmp_path / "data"
    shutil.copytree(loaded_root.root, root)
    paths = Paths(root=root)
    _edit_rows(paths, NEW, edit)
    load_all(paths)
    run_dbt(["build", "--select", "tag:offsets"], paths=paths)
    return paths


def _set_cell(frame: pd.DataFrame, objectid: int, column: str, value: str) -> None:
    frame.loc[frame["objectid"] == objectid, column] = value


def test_clean_fixture_builds_without_warnings_despite_differing_residual_impact(
    loaded_root: Paths, tmp_path: Path
) -> None:
    paths = _tamper_and_build(loaded_root, tmp_path, lambda frame: None)
    con = duckdb.connect(str(paths.duckdb), read_only=True)
    try:
        assert _one(
            con,
            "select count(distinct residual_impact) from staging.stg_offset_rows "
            "where offset_id = 900009 and as_of = ?",
            NEW,
        ) == (2,)
    finally:
        con.close()
    assert warned_tests() == []


def test_offset_on_two_projects_fails_the_one_project_test(
    loaded_root: Paths, tmp_path: Path
) -> None:
    with pytest.raises(DbtError) as excinfo:
        _tamper_and_build(loaded_root, tmp_path, lambda f: _set_cell(f, 1001, "p_id", "FXP-0002"))
    assert "assert_offset_maps_to_one_project" in str(excinfo.value)


def test_one_polygon_row_with_another_attribute_fails_only_the_agreement_test(
    loaded_root: Paths, tmp_path: Path
) -> None:
    with pytest.raises(DbtError) as excinfo:
        _tamper_and_build(loaded_root, tmp_path, lambda f: _set_cell(f, 1001, "o_con_st", "Closed"))
    message = str(excinfo.value)
    assert "assert_offset_attributes_agree_across_polygon_rows" in message
    assert "assert_offset_maps_to_one_project" not in message


def _add_mystery_token(frame: pd.DataFrame) -> None:
    frame.loc[frame["o_id"] == "900001", "o_type"] = "'Land acquisition,Mystery token'"


def test_unknown_type_token_warns_and_the_stored_failure_names_it(
    loaded_root: Paths, tmp_path: Path
) -> None:
    paths = _tamper_and_build(loaded_root, tmp_path, _add_mystery_token)
    assert "warn_unknown_offset_type_token" in warned_tests()
    con = duckdb.connect(str(paths.duckdb), read_only=True)
    try:
        failures = con.execute(TOKEN_FAILURES_SQL).fetchall()
    finally:
        con.close()
    assert failures == [(NEW, "900001", "Land acquisition,Mystery token", "Mystery token")]


def _add_research_and_mystery(frame: pd.DataFrame) -> None:
    frame.loc[frame["o_id"] == "900001", "o_type"] = "'Land acquisition,Research'"
    frame.loc[frame["o_id"] == "900002", "o_type"] = "'Restoration,Mystery token'"


def _make_research_the_only_token(frame: pd.DataFrame) -> None:
    frame.loc[frame["o_id"] == "900001", "o_type"] = "'Research'"


def test_research_token_is_known_and_a_made_up_token_still_warns(
    loaded_root: Paths, tmp_path: Path
) -> None:
    paths = _tamper_and_build(loaded_root, tmp_path, _add_research_and_mystery)
    assert "warn_unknown_offset_type_token" in warned_tests()
    flag_sql = "select is_research from staging.stg_offsets where offset_id = ? and as_of = ?"
    con = duckdb.connect(str(paths.duckdb), read_only=True)
    try:
        failures = con.execute(TOKEN_FAILURES_SQL).fetchall()
        research_flag = _one(con, flag_sql, 900001, NEW)
        mystery_flag = _one(con, flag_sql, 900002, NEW)
    finally:
        con.close()
    assert failures == [(NEW, "900002", "Restoration,Mystery token", "Mystery token")]
    assert research_flag == (True,)
    assert mystery_flag == (False,)


def test_research_alone_leaves_the_warning_test_empty(loaded_root: Paths, tmp_path: Path) -> None:
    paths = _tamper_and_build(loaded_root, tmp_path, _make_research_the_only_token)
    assert "warn_unknown_offset_type_token" not in warned_tests()
    con = duckdb.connect(str(paths.duckdb), read_only=True)
    try:
        failure_count = _one(
            con, "select count(*) from dbt_test__audit.warn_unknown_offset_type_token"
        )
    finally:
        con.close()
    assert failure_count == (0,)


def test_unparseable_area_fails_the_parse_test(loaded_root: Paths, tmp_path: Path) -> None:
    with pytest.raises(DbtError) as excinfo:
        _tamper_and_build(loaded_root, tmp_path, lambda f: _set_cell(f, 1001, "o_area", "abc"))
    assert "assert_offset_values_parse" in str(excinfo.value)


def test_placeholder_decision_date_passes_the_parse_test(
    loaded_root: Paths, tmp_path: Path
) -> None:
    _tamper_and_build(
        loaded_root,
        tmp_path,
        lambda f: f.__setitem__("d_date", f["d_date"].where(f["o_id"] != "900001", "2100-01-01")),
    )


def _ls(paths: Paths, *args: str) -> list[dict[str, Any]]:
    result = run_dbt(
        ["ls", "--output", "json", "--output-keys", "name", "resource_type", "tags", *args],
        paths=paths,
    )
    return [json.loads(line) for line in result.stdout.splitlines() if line.startswith("{")]


def test_every_offsets_node_is_tagged_and_selected_by_the_tag(loaded_root: Paths) -> None:
    nodes = [
        n for n in _ls(loaded_root) if n["resource_type"] in ("model", "seed", "snapshot", "test")
    ]
    tagged = {n["name"] for n in nodes if "offsets" in n["tags"]}
    named = {n["name"] for n in nodes if "offset" in n["name"]}
    assert tagged == named
    assert {*MODELS, *SINGULAR_TESTS} <= tagged
    assert any(n["name"].startswith("not_null_stg_offset_rows") for n in nodes)
    selected = {n["name"] for n in _ls(loaded_root, "--select", "tag:offsets")}
    assert selected == tagged


def test_stg_offsets_schema_documents_exactly_the_built_columns(
    staged: duckdb.DuckDBPyConnection,
) -> None:
    schema = yaml.safe_load(Path("dbt/models/staging/schema.yml").read_text())
    model = next(m for m in schema["models"] if m["name"] == "stg_offsets")
    for column in model["columns"]:
        assert str(column.get("description", "")).strip(), column["name"]
    built = {
        row[0]
        for row in staged.execute(
            "select column_name from information_schema.columns "
            "where table_schema = 'staging' and table_name = 'stg_offsets'"
        ).fetchall()
    }
    assert {c["name"] for c in model["columns"]} == built
