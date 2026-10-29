import duckdb


def test_snapshot_replays_both_as_of_dates(query: duckdb.DuckDBPyConnection) -> None:
    assert query.sql("select count(*) from snapshots.snap_project").fetchone() == (24,)
    assert query.sql(
        "select count(*) from snapshots.snap_project where dbt_valid_to is null"
    ).fetchone() == (21,)
    valid_from = query.sql(
        "select distinct cast(dbt_valid_from as date) from snapshots.snap_project order by 1"
    ).fetchall()
    assert [str(row[0]) for row in valid_from] == ["2026-10-20", "2026-11-20"]


def test_tracked_changes_open_a_new_row(query: duckdb.DuckDBPyConnection) -> None:
    rows = query.sql(
        "select valid_from, valid_to, is_current, is_revoked from marts.dim_project "
        "where project_id = 'ERF101339' order by valid_from"
    ).fetchall()
    assert [(str(a), str(b), c, d) for a, b, c, d in rows] == [
        ("2026-10-20", "2026-11-20", False, False),
        ("2026-11-20", "None", True, True),
    ]
    renamed = query.sql(
        "select proponent from marts.dim_project where project_id = 'EOP100702' order by valid_from"
    ).fetchall()
    assert renamed[0][0] != renamed[1][0]
    assert renamed[1][0].endswith("(fixture rename)")


def test_untracked_and_issuance_edits_do_not_open_rows(
    query: duckdb.DuckDBPyConnection,
) -> None:
    counts = dict(
        query.sql(
            "select project_id, count(*) from marts.dim_project "
            "where project_id in ('EOP100636', 'EOP100754') group by 1"
        ).fetchall()
    )
    assert counts == {"EOP100636": 1, "EOP100754": 1}
    notes = query.sql(
        "select notes from marts.dim_project where project_id = 'EOP100636'"
    ).fetchone()
    assert notes == ("Fixture note: untracked edit to Notes only.",)


def test_new_project_starts_at_its_first_snapshot(query: duckdb.DuckDBPyConnection) -> None:
    row = query.sql(
        "select valid_from, is_current, registration_year from marts.dim_project "
        "where project_id = 'ERF101385'"
    ).fetchone()
    assert row is not None
    assert (str(row[0]), row[1], row[2]) == ("2026-11-20", True, 2015)


def test_dim_method_families_and_determination_years(
    query: duckdb.DuckDBPyConnection,
) -> None:
    rows = query.sql(
        "select method_family, determination_year, count(*) from marts.dim_method "
        "group by 1, 2 order by 1, 2"
    ).fetchall()
    assert rows == [
        ("environmental plantings", 2012, 1),
        ("environmental plantings", 2014, 2),
        ("plantation forestry", 2013, 1),
        ("plantation forestry", 2014, 1),
    ]
    assert query.sql(
        "select count(*) from marts.dim_project d left join marts.dim_method m using (method) "
        "where m.method is null"
    ).fetchone() == (0,)


def test_method_left_behind_stays_in_dim_method(query: duckdb.DuckDBPyConnection) -> None:
    rows = query.sql(
        "select d.valid_from, d.is_current, m.method_family, m.method_type, "
        "m.method_url is not null "
        "from marts.dim_project d join marts.dim_method m using (method) "
        "where d.project_id = 'EOP100974' order by d.valid_from"
    ).fetchall()
    assert [(str(a), b, c, d, e) for a, b, c, d, e in rows] == [
        ("2026-10-20", False, "plantation forestry", "Vegetation", True),
        ("2026-11-20", True, "plantation forestry", "Vegetation", True),
    ]
    # The earlier method is in no row of the latest register, yet it has a dimension row.
    assert query.sql(
        "select count(*) from marts.dim_method m where not exists "
        "(select 1 from staging.stg_register_current c where c.method = m.method)"
    ).fetchone() == (1,)
