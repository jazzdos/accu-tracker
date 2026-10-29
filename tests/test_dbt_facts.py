import duckdb


def test_fct_issuance_has_thirty_rows_per_current_project(
    query: duckdb.DuckDBPyConnection,
) -> None:
    assert query.sql("select count(*) from marts.fct_issuance").fetchone() == (630,)
    totals = query.sql(
        "select unit_type, sum(units_issued) from marts.fct_issuance "
        "where project_id = 'EOP100754' group by 1 order by 1"
    ).fetchall()
    assert totals == [("KACCU", 24322), ("NKACCU", 0)]


def test_fct_project_area_joins_boundary_family_and_state(
    query: duckdb.DuckDBPyConnection,
) -> None:
    rows = query.sql(
        "select project_id, method_family, states, area_ha_3577 > 0 "
        "from marts.fct_project_area order by 1"
    ).fetchall()
    assert [row[0] for row in rows] == [
        "EOP100754",
        "ERF101309",
        "ERF101339",
        "ERF101365",
        "ERF101373",
    ]
    assert {row[1] for row in rows} <= {"environmental plantings", "plantation forestry"}
    assert {row[2] for row in rows} == {"Western Australia"}
    assert all(row[3] for row in rows)


def test_missing_boundaries_lists_mapped_projects_without_a_polygon(
    query: duckdb.DuckDBPyConnection,
) -> None:
    assert query.sql("select count(*) from marts.missing_boundaries").fetchone() == (16,)
    assert query.sql(
        "select count(*) from marts.missing_boundaries "
        "where project_id in ('EOP100754', 'ERF101309', 'ERF101339', 'ERF101365', 'ERF101373')"
    ).fetchone() == (0,)
