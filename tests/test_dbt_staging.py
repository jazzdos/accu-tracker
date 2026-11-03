import duckdb


def test_staging_models_land_in_the_staging_schema(query: duckdb.DuckDBPyConnection) -> None:
    tables = {
        row[0]
        for row in query.sql(
            "select table_name from information_schema.tables where table_schema = 'staging'"
        ).fetchall()
    }
    assert {
        "stg_register",
        "stg_register_current",
        "stg_project_state",
        "stg_issuance",
        "stg_boundaries",
        "stg_cea",
    } <= tables


def test_stg_register_is_typed(query: duckdb.DuckDBPyConnection) -> None:
    types = dict(
        query.sql(
            "select column_name, data_type from information_schema.columns "
            "where table_schema = 'staging' and table_name = 'stg_register'"
        ).fetchall()
    )
    assert types["date_registered"] == "DATE"
    assert types["crediting_period_end"] == "DATE"
    assert types["accu_total_issued"] == "BIGINT"
    assert types["kaccu_fy2026_27"] == "BIGINT"
    assert types["is_revoked"] == "BOOLEAN"
    assert query.sql("select count(*) from staging.stg_register").fetchone() == (41,)
    assert query.sql(
        "select count(*) from staging.stg_register where date_registered is null"
    ).fetchone() == (0,)
    assert query.sql(
        "select count(*) from staging.stg_register where proponent = 'n/a' or notes = 'n/a'"
    ).fetchone() == (0,)
    # The real register already has 12 revoked projects; the second snapshot adds two.
    counts = query.sql(
        "select as_of, count(*) from staging.stg_register where is_revoked group by 1 order by 1"
    ).fetchall()
    assert [(str(as_of), n) for as_of, n in counts] == [("2026-10-20", 12), ("2026-11-20", 14)]
    newly_revoked = query.sql(
        "select project_id from staging.stg_register "
        "where as_of = date '2026-11-20' and is_revoked "
        "and project_id not in (select project_id from staging.stg_register "
        "where as_of = date '2026-10-20' and is_revoked) order by 1"
    ).fetchall()
    assert newly_revoked == [("ERF101339",), ("ERF101385",)]


def test_stg_register_current_is_the_latest_snapshot(query: duckdb.DuckDBPyConnection) -> None:
    rows = query.sql(
        "select count(*), min(as_of), max(as_of) from staging.stg_register_current"
    ).fetchone()
    assert rows is not None
    assert (rows[0], str(rows[1]), str(rows[2])) == (21, "2026-11-20", "2026-11-20")


def test_stg_project_state_splits_locations(query: duckdb.DuckDBPyConnection) -> None:
    rows = query.sql(
        "select state, count(*) from staging.stg_project_state group by 1 order by 1"
    ).fetchall()
    assert rows == [("Western Australia", 21)]


def test_stg_issuance_unpivots_thirty_cells_per_project(
    query: duckdb.DuckDBPyConnection,
) -> None:
    assert query.sql("select count(*) from staging.stg_issuance").fetchone() == (630,)
    assert query.sql(
        "select units_issued from staging.stg_issuance where project_id = 'EOP100754' "
        "and unit_type = 'KACCU' and financial_year = '2026/27'"
    ).fetchone() == (1000,)
    assert query.sql(
        "select distinct unit_type from staging.stg_issuance order by 1"
    ).fetchall() == [("KACCU",), ("NKACCU",)]


def test_stg_boundaries_has_typed_dates_and_the_latest_as_of(
    query: duckdb.DuckDBPyConnection,
) -> None:
    types = dict(
        query.sql(
            "select column_name, data_type from information_schema.columns "
            "where table_schema = 'staging' and table_name = 'stg_boundaries'"
        ).fetchall()
    )
    assert types["date_registered"] == "DATE"
    assert types["as_of"] == "DATE"
    assert types["area_ha_3577"] == "DOUBLE"
    assert query.sql("select count(*) from staging.stg_boundaries").fetchone() == (5,)


def test_cea_models_exist_and_are_empty_without_cea_snapshots(
    query: duckdb.DuckDBPyConnection,
) -> None:
    assert query.sql("select count(*) from staging.stg_cea").fetchone() == (0,)
    assert query.sql("select count(*) from marts.cea_outside_project").fetchone() == (0,)
