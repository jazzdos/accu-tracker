"""A change of text format in the method, the names or the Savanna label must not open a row."""

from __future__ import annotations

import csv
import json
from collections.abc import Mapping
from datetime import date
from pathlib import Path

import duckdb
import pytest
import yaml

from accu_tracker.boundaries import curate
from accu_tracker.config import Paths
from accu_tracker.load import load_all
from accu_tracker.schema import HEADER_ALIASES, REGISTER_LAYOUTS
from accu_tracker.snapshots import PROJECT_DIR, build, run_dbt, snapshot_all
from tests.fixture_root import (
    BOUNDARIES_AS_OF,
    BOUNDARIES_FILENAME,
    FIXTURES,
    REGISTER_FILENAME,
    build_fixture_root,
)

# as_of -> header layout. The first layout lacks Agent; the second is the first to carry it.
CAPTURES = {
    "2025-04-17": "2024-10",
    "2025-07-01": "2025-07",
    "2025-11-11": "2025-11",
    "2026-10-20": "2026-09",
    "2026-11-20": "2026-09",
}
AS_OFS = tuple(CAPTURES)
FIRST, _, THIRD, CHANGE, _ = (date.fromisoformat(as_of) for as_of in AS_OFS)
CHANGE_INDEX = 3
LATEST_INDEX = 4

METHOD = "Method"
METHOD_TYPE = "Method Type"
PROPONENT = "Project Proponent"
AGENT = "Agent"
CONTRACT_ID = "Contract ID"
NAME_COLUMNS = {"proponent": PROPONENT, "agent": AGENT}

PLANTATION = (
    "Carbon Credits (Carbon Farming Initiative{}Plantation Forestry) Methodology Determination 2022"
)
PLANTINGS = (
    "Carbon Farming (Quantifying Carbon Sequestration by Permanent Environmental Plantings of "
    "{} using the CFI Reforestation Modelling Tool) Methodology Determination 2012"
)
EFFLUENT = (
    "Carbon Credits (Carbon Farming Initiative{}Animal Effluent Management) "
    "Methodology Determination {}"
)
COAL = (
    "Carbon Credits (Carbon Farming Initiative{}Coal Mine Waste Gas) Methodology Determination {}"
)
FARM_FORESTRY = (
    "Carbon Credits (Carbon Farming Initiative) (Measurement Based Methods for New Farm Forestry "
    "Plantations) Methodology Determination 2014{}"
)

METHOD_NO_ROW = {
    "dash_both_sides": (PLANTATION.format(" - "), PLANTATION.format("-")),
    "dash_one_side": (PLANTATION.format(" -"), PLANTATION.format("- ")),
    "native_species": (PLANTINGS.format("Native Species"), PLANTINGS.format("Native Tree Species")),
    "effluent_variation": (EFFLUENT.format(" - ", "Variation 2022"), EFFLUENT.format("-", "2019")),
    "coal_variation": (COAL.format(" - ", "Variation 2021"), COAL.format("-", "2015")),
    "first_suffix": (FARM_FORESTRY.format(""), FARM_FORESTRY.format(" (Compilation No. 1)")),
    "suffix_dot": (
        FARM_FORESTRY.format(" (Compilation No 2)"),
        FARM_FORESTRY.format(" (Compilation No. 2)"),
    ),
}
METHOD_ONE_ROW_MORE = {
    "compilation_change": (
        FARM_FORESTRY.format(" (Compilation No. 1)"),
        FARM_FORESTRY.format(" (Compilation No. 2)"),
    ),
    "other_determination": (PLANTATION.format("-"), COAL.format("-", "2015")),
    "other_year": (COAL.format("-", "2015"), COAL.format("-", "2016")),
}
NAME_NO_ROW = {
    "case": ("Bilby Fixture Carbon Pty Ltd", "BILBY FIXTURE CARBON PTY LTD"),
    "whitespace": ("Bilby Fixture Carbon Pty Ltd", "Bilby  Fixture   Carbon Pty Ltd"),
    "punctuation": ("Bilby Fixture Carbon Pty Ltd", "Bilby Fixture-Carbon Pty. Ltd."),
    "ampersand": ("Bilby & Quoll Fixture Pty Ltd", "Bilby and Quoll Fixture Pty Ltd"),
    "legal_form": ("Bilby Fixture Carbon Pty Ltd", "Bilby Fixture Carbon Proprietary Limited"),
    "word_order": ("Bilby Fixture Carbon Pty Ltd", "Carbon Fixture Bilby Pty Ltd"),
    "list_order": (
        "Bilby Fixture Pty Ltd, Quoll Fixture Pty Ltd",
        "Quoll Fixture Pty Ltd, Bilby Fixture Pty Ltd",
    ),
}
NAME_ONE_ROW_MORE = {
    "other_word": ("Bilby Fixture Carbon Pty Ltd", "Bilby Fixture Forestry Pty Ltd"),
    "repeated_word": ("Bilby Fixture Pty Ltd", "Bilby Bilby Fixture Pty Ltd"),
    "null_to_name": ("n/a", "Bilby Fixture Pty Ltd"),
}
# Names that clean to an empty key (name_key keeps only letters and digits)
NAME_EMPTY_KEY_NO_ROW = {
    "empty_both": ("!!!", "???"),
}
NAME_EMPTY_KEY_ONE_ROW_MORE = {
    "empty_to_name": ("!!!", "Bilby Fixture Pty Ltd"),
    "empty_to_na": ("!!!", "n/a"),
}
# Names that differ only in a character outside a-z0-9
NAME_NON_ASCII_ONE_ROW_MORE = {
    "accent_letter": ("Cafe Fixture Pty Ltd", "Café Fixture Pty Ltd"),
}
NAME_NON_ASCII_LETTER_SWAP = {
    "tilde_to_umlaut": ("Bilby Ñ Fixture Pty Ltd", "Bilby Ö Fixture Pty Ltd"),
    # 'and' inside a word next to a kept non-ASCII letter is not the word 'and'
    "and_inside_word": ("Andésite Pty Ltd", "Ésite Pty Ltd"),
}
METHOD_TYPE_ONE_ROW_MORE = {
    "other_label": ("Vegetation", "Agriculture"),
    "savanna_to_other": ("Savanna Burning", "Vegetation"),
}
ALL_FOUR_BEFORE = {
    METHOD: PLANTATION.format(" - "),
    METHOD_TYPE: "Savanna Burning",
    PROPONENT: "Bilby Fixture Carbon Pty Ltd",
    AGENT: "Quoll Fixture Advisory Pty Ltd",
}
ALL_FOUR_AFTER = {
    METHOD: PLANTATION.format("-"),
    METHOD_TYPE: "Savanna Fire Management",
    PROPONENT: "BILBY FIXTURE CARBON PROPRIETARY LIMITED",
    AGENT: "Advisory Fixture Quoll Pty. Limited",
}


def _flip(before: str, after: str, at: int = CHANGE_INDEX) -> tuple[str, ...]:
    return tuple(after if index >= at else before for index in range(len(AS_OFS)))


def _flips(
    before: Mapping[str, str], after: Mapping[str, str], at: int
) -> dict[str, tuple[str, ...]]:
    return {header: _flip(before[header], after[header], at) for header in before}


# scenario -> header -> the cell in each capture; every scenario is one cloned project
SCENARIOS: dict[str, dict[str, tuple[str, ...]]] = {
    **{f"method-{k}": {METHOD: _flip(*v)} for k, v in METHOD_NO_ROW.items()},
    **{f"method-more-{k}": {METHOD: _flip(*v)} for k, v in METHOD_ONE_ROW_MORE.items()},
    **{
        f"{column}-{k}": {header: _flip(*v, at=2)}
        for column, header in NAME_COLUMNS.items()
        for k, v in NAME_NO_ROW.items()
    },
    **{
        f"{column}-more-{k}": {header: _flip(*v, at=2)}
        for column, header in NAME_COLUMNS.items()
        for k, v in NAME_ONE_ROW_MORE.items()
    },
    **{f"type-more-{k}": {METHOD_TYPE: _flip(*v)} for k, v in METHOD_TYPE_ONE_ROW_MORE.items()},
    "type-savanna": {METHOD_TYPE: _flip("Savanna Burning", "Savanna Fire Management")},
    "compilation-chain": {
        METHOD: (
            FARM_FORESTRY.format(""),
            FARM_FORESTRY.format(" (Compilation No. 1)"),
            FARM_FORESTRY.format(" (Compilation No. 1)"),
            FARM_FORESTRY.format(" (Compilation No. 2)"),
            FARM_FORESTRY.format(" (Compilation No. 2)"),
        )
    },
    "all-four": _flips(ALL_FOUR_BEFORE, ALL_FOUR_AFTER, at=2),
    "two-runs": {
        PROPONENT: (
            "Bilby Fixture Carbon Pty Ltd",
            "BILBY FIXTURE CARBON PTY LTD",
            "Quoll Fixture Carbon Pty Ltd",
            "QUOLL FIXTURE CARBON PTY LTD",
            "Quoll Fixture Carbon Pty Limited",
        )
    },
    "latest-format": _flips(ALL_FOUR_BEFORE, ALL_FOUR_AFTER, at=LATEST_INDEX),
    "latest-mixed": {
        PROPONENT: _flip(
            "Bilby Fixture Carbon Pty Ltd", "BILBY FIXTURE CARBON PTY LTD", LATEST_INDEX
        ),
        CONTRACT_ID: _flip("FIXTURE-1", "FIXTURE-2", LATEST_INDEX),
    },
    "agent-after-boundary": {
        AGENT: _flip("Quoll Fixture Advisory Pty Ltd", "QUOLL FIXTURE ADVISORY PTY LIMITED")
    },
    "agent-real-after-boundary": {
        AGENT: _flip("Quoll Fixture Advisory Pty Ltd", "Numbat Fixture Advisory Pty Ltd")
    },
    "method-suffix-dropped": {
        METHOD: _flip(FARM_FORESTRY.format(" (Compilation No. 1)"), FARM_FORESTRY.format(""))
    },
    **{
        f"{column}-key-{k}": {header: _flip(*v, at=2)}
        for column, header in NAME_COLUMNS.items()
        for group in (
            NAME_EMPTY_KEY_NO_ROW,
            NAME_EMPTY_KEY_ONE_ROW_MORE,
            NAME_NON_ASCII_ONE_ROW_MORE,
            NAME_NON_ASCII_LETTER_SWAP,
        )
        for k, v in group.items()
    },
}
PROJECT_IDS = {name: f"ERF9{index:05d}" for index, name in enumerate(SCENARIOS)}
# Rows above one per project: the method, name and type scenarios that keep a real change, the
# compilation chain, two-runs, latest-mixed, agent-real-after-boundary, method-suffix-dropped, and
# the empty-key, accent-splits-a-word and non-ASCII-letter-swap name scenarios.
EXTRA_ROWS = (
    len(METHOD_ONE_ROW_MORE)
    + len(NAME_COLUMNS) * len(NAME_ONE_ROW_MORE)
    + len(METHOD_TYPE_ONE_ROW_MORE)
    + 4
    + 1
    + len(NAME_COLUMNS) * (len(NAME_EMPTY_KEY_ONE_ROW_MORE) + len(NAME_NON_ASCII_ONE_ROW_MORE))
    + len(NAME_COLUMNS) * len(NAME_NON_ASCII_LETTER_SWAP)
)


def _base_rows() -> list[dict[str, str]]:
    with (FIXTURES / "register_2026-10-20.csv").open(newline="") as handle:
        return list(csv.DictReader(handle))


def _write_capture(
    dest: Path, layout: str, rows: list[dict[str, str]], cells: Mapping[str, Mapping[str, str]]
) -> None:
    """One capture in ``layout``; ``cells`` holds project id -> header -> cell overrides."""
    header = REGISTER_LAYOUTS[layout]
    dest.parent.mkdir(parents=True, exist_ok=True)
    with dest.open("w", newline="") as handle:
        writer = csv.writer(handle)
        writer.writerow(header)
        for row in rows:
            merged = {**row, **cells.get(row["Project ID"], {})}
            writer.writerow([merged[HEADER_ALIASES.get(column, column)] for column in header])


def _clones(project_ids: list[str], template: dict[str, str]) -> list[dict[str, str]]:
    """Invented projects on one fixture row, so no real name reaches a test assertion."""
    invented = {
        PROPONENT: "Numbat Fixture Holdings Pty Ltd",
        AGENT: "Numbat Fixture Advisory Pty Ltd",
    }
    return [{**template, **invented, "Project ID": project_id} for project_id in project_ids]


def _prepared_root(tmp_path_factory: pytest.TempPathFactory, name: str) -> Paths:
    root = build_fixture_root(tmp_path_factory.mktemp(name))
    paths = Paths(root=root)
    zip_path = paths.raw / "boundaries" / BOUNDARIES_AS_OF / BOUNDARIES_FILENAME
    curate(zip_path, BOUNDARIES_AS_OF, paths.boundaries_parquet(BOUNDARIES_AS_OF))
    return paths


@pytest.fixture(scope="module")
def built(tmp_path_factory: pytest.TempPathFactory) -> Paths:
    paths = _prepared_root(tmp_path_factory, "format-noise")
    base = _base_rows()
    rows = base + _clones(list(PROJECT_IDS.values()), base[0])
    for index, (as_of, layout) in enumerate(CAPTURES.items()):
        cells = {
            PROJECT_IDS[name]: {header: values[index] for header, values in scenario.items()}
            for name, scenario in SCENARIOS.items()
        }
        _write_capture(paths.raw / "register" / as_of / REGISTER_FILENAME, layout, rows, cells)
    load_all(paths)
    snapshot_all(paths)
    build(paths)
    return paths


def _query(paths: Paths, sql: str, params: list[object] | None = None) -> list[tuple[object, ...]]:
    con = duckdb.connect(str(paths.duckdb), read_only=True)
    try:
        return con.execute(sql, params or []).fetchall()
    finally:
        con.close()


def _row_count(paths: Paths, scenario: str) -> object:
    sql = "select count(*) from snapshots.snap_project where project_id = ?"
    return _query(paths, sql, [PROJECT_IDS[scenario]])[0][0]


def _history(paths: Paths, column: str, scenario: str) -> list[tuple[object, ...]]:
    return _query(
        paths,
        f"select {column}, cast(dbt_valid_from as date), cast(dbt_valid_to as date) "
        "from snapshots.snap_project where project_id = ? order by dbt_valid_from",
        [PROJECT_IDS[scenario]],
    )


@pytest.mark.parametrize("name", METHOD_NO_ROW)
def test_method_format_change_opens_no_row(built: Paths, name: str) -> None:
    assert _row_count(built, f"method-{name}") == 1


@pytest.mark.parametrize("name", METHOD_ONE_ROW_MORE)
def test_real_method_change_opens_one_row(built: Paths, name: str) -> None:
    before, after = METHOD_ONE_ROW_MORE[name]
    assert _history(built, "method", f"method-more-{name}") == [
        (before, FIRST, CHANGE),
        (after, CHANGE, None),
    ]


def test_first_suffix_opens_no_row_and_the_next_number_opens_one(built: Paths) -> None:
    assert _history(built, "method", "compilation-chain") == [
        (FARM_FORESTRY.format(" (Compilation No. 1)"), FIRST, CHANGE),
        (FARM_FORESTRY.format(" (Compilation No. 2)"), CHANGE, None),
    ]


@pytest.mark.parametrize("column", NAME_COLUMNS)
@pytest.mark.parametrize("name", NAME_NO_ROW)
def test_name_format_change_opens_no_row(built: Paths, column: str, name: str) -> None:
    assert _row_count(built, f"{column}-{name}") == 1


@pytest.mark.parametrize("column", NAME_COLUMNS)
@pytest.mark.parametrize("name", NAME_ONE_ROW_MORE)
def test_change_of_words_in_a_name_opens_one_row(built: Paths, column: str, name: str) -> None:
    assert _row_count(built, f"{column}-more-{name}") == 2


def test_dropping_the_compilation_suffix_opens_one_row(built: Paths) -> None:
    assert _history(built, "method", "method-suffix-dropped") == [
        (FARM_FORESTRY.format(" (Compilation No. 1)"), FIRST, CHANGE),
        (FARM_FORESTRY.format(""), CHANGE, None),
    ]


@pytest.mark.parametrize("column", NAME_COLUMNS)
@pytest.mark.parametrize("name", NAME_EMPTY_KEY_NO_ROW)
def test_two_names_that_clean_to_an_empty_key_open_no_row(
    built: Paths, column: str, name: str
) -> None:
    assert _row_count(built, f"{column}-key-{name}") == 1


@pytest.mark.parametrize("column", NAME_COLUMNS)
@pytest.mark.parametrize("name", NAME_EMPTY_KEY_ONE_ROW_MORE)
def test_name_replacing_an_empty_key_opens_one_row(built: Paths, column: str, name: str) -> None:
    assert _row_count(built, f"{column}-key-{name}") == 2


@pytest.mark.parametrize("column", NAME_COLUMNS)
@pytest.mark.parametrize("name", NAME_NON_ASCII_ONE_ROW_MORE)
def test_accent_that_splits_a_word_opens_one_row(built: Paths, column: str, name: str) -> None:
    assert _row_count(built, f"{column}-key-{name}") == 2


@pytest.mark.parametrize("column", NAME_COLUMNS)
@pytest.mark.parametrize("name", NAME_NON_ASCII_LETTER_SWAP)
def test_names_differing_only_in_non_ascii_letters_open_one_row(
    built: Paths, column: str, name: str
) -> None:
    assert _row_count(built, f"{column}-key-{name}") == 2


def test_savanna_relabel_opens_no_row(built: Paths) -> None:
    assert _history(built, "method_type", "type-savanna") == [
        ("Savanna Fire Management", FIRST, None)
    ]


@pytest.mark.parametrize("name", METHOD_TYPE_ONE_ROW_MORE)
def test_other_method_type_change_opens_one_row(built: Paths, name: str) -> None:
    before, after = METHOD_TYPE_ONE_ROW_MORE[name]
    assert _history(built, "method_type", f"type-more-{name}") == [
        (before, FIRST, CHANGE),
        (after, CHANGE, None),
    ]


def test_current_rows_hold_the_latest_text_in_all_four_columns(built: Paths) -> None:
    columns = "method, method_type, proponent, agent"
    expected = [
        (
            ALL_FOUR_AFTER[METHOD],
            ALL_FOUR_AFTER[METHOD_TYPE],
            ALL_FOUR_AFTER[PROPONENT],
            ALL_FOUR_AFTER[AGENT],
        )
    ]
    for relation, current in (
        ("snapshots.snap_project", "dbt_valid_to is null"),
        ("marts.dim_project", "is_current"),
        ("staging.stg_register_current", "true"),
    ):
        sql = f"select {columns} from {relation} where project_id = ? and {current}"
        assert _query(built, sql, [PROJECT_IDS["all-four"]]) == expected


def test_no_current_row_differs_from_the_latest_capture(built: Paths) -> None:
    config = yaml.safe_load((PROJECT_DIR / "dbt_project.yml").read_text())
    differs = " or ".join(
        f"h.{column} is distinct from l.{column}" for column in config["vars"]["tracked_columns"]
    )
    for relation, current in (
        ("snapshots.snap_project", "h.dbt_valid_to is null"),
        ("marts.dim_project", "h.is_current"),
    ):
        sql = (
            f"select count(*) from {relation} h "
            "join staging.stg_register_current l using (project_id) "
            f"where {current} and ({differs})"
        )
        assert _query(built, sql) == [(0,)]


def test_an_earlier_capture_displays_the_last_spelling_of_its_run(built: Paths) -> None:
    sql = (
        "select method, proponent from staging.stg_register_tracked "
        "where project_id = ? and as_of = ?"
    )
    assert _query(built, sql, [PROJECT_IDS["all-four"], FIRST]) == [
        (ALL_FOUR_AFTER[METHOD], ALL_FOUR_AFTER[PROPONENT])
    ]
    assert _history(built, "proponent", "two-runs") == [
        ("BILBY FIXTURE CARBON PTY LTD", FIRST, THIRD),
        ("Quoll Fixture Carbon Pty Limited", THIRD, None),
    ]


def test_source_text_models_keep_both_spellings(built: Paths) -> None:
    project_id = PROJECT_IDS["all-four"]
    both = {ALL_FOUR_BEFORE[METHOD], ALL_FOUR_AFTER[METHOD]}
    staged = "select distinct method from staging.stg_register where project_id = ?"
    assert {row[0] for row in _query(built, staged, [project_id])} == both
    methods = {row[0] for row in _query(built, "select method from marts.dim_method")}
    assert both <= methods
    types = {
        row[0] for row in _query(built, "select distinct method_type from staging.stg_register")
    }
    assert {"Savanna Burning", "Savanna Fire Management"} <= types
    names = "select distinct proponent from staging.stg_register where project_id = ?"
    assert {row[0] for row in _query(built, names, [project_id])} == {
        ALL_FOUR_BEFORE[PROPONENT],
        ALL_FOUR_AFTER[PROPONENT],
    }


def test_format_change_at_the_latest_capture_stays_out_of_the_changes(built: Paths) -> None:
    sql = "select count(*) from marts.fct_register_changes where project_id = ?"
    assert _query(built, sql, [PROJECT_IDS["latest-format"]]) == [(0,)]
    assert _row_count(built, "latest-format") == 1


def test_format_and_real_change_at_one_capture_open_one_row_for_the_real_column(
    built: Paths,
) -> None:
    assert _row_count(built, "latest-mixed") == 2
    sql = "select change_type, changed_columns from marts.fct_register_changes where project_id = ?"
    assert _query(built, sql, [PROJECT_IDS["latest-mixed"]]) == [("changed", "contract_id")]


def test_format_change_after_the_capture_that_adds_agent_opens_no_row(built: Paths) -> None:
    assert _history(built, "agent", "agent-after-boundary") == [
        ("QUOLL FIXTURE ADVISORY PTY LIMITED", FIRST, None)
    ]
    sql = "select agent from {} where project_id = ? and as_of = ?"
    params: list[object] = [PROJECT_IDS["agent-after-boundary"], FIRST]
    assert _query(built, sql.format("staging.stg_register"), params) == [(None,)]


def test_real_change_after_the_capture_that_adds_agent_opens_a_row(built: Paths) -> None:
    assert _history(built, "agent", "agent-real-after-boundary") == [
        ("Quoll Fixture Advisory Pty Ltd", FIRST, CHANGE),
        ("Numbat Fixture Advisory Pty Ltd", CHANGE, None),
    ]


def test_row_count_is_one_per_project_plus_the_real_changes(built: Paths) -> None:
    projects = _query(built, "select count(distinct project_id) from staging.stg_register")[0][0]
    assert _query(built, "select count(*) from snapshots.snap_project") == [
        (projects + EXTRA_ROWS,)
    ]


def _snap_rows(paths: Paths) -> list[tuple[object, ...]]:
    return _query(
        paths,
        "select * from snapshots.snap_project order by project_id, dbt_valid_from, dbt_scd_id",
    )


def test_snapshot_all_twice_gives_identical_rows(built: Paths) -> None:
    before = _snap_rows(built)
    snapshot_all(built)
    assert _snap_rows(built) == before


# Mass-change warning. 60 projects: 20 fixture rows and 40 clones. At the latest capture 30 of the
# clones change agent words (50%), and all 40 change proponent format, which must not count.
MASS_TEST = "test.accu_tracker.warn_mass_change_on_one_column"
MASS_CLONES = [f"ERF8{index:05d}" for index in range(40)]
MASS_CHANGED = MASS_CLONES[:30]


@pytest.fixture(scope="module")
def mass_root(tmp_path_factory: pytest.TempPathFactory) -> Paths:
    """Loaded and never replayed: the warning must not depend on snap_project's history."""
    paths = _prepared_root(tmp_path_factory, "mass-change")
    base = _base_rows()
    rows = base + _clones(MASS_CLONES, base[0])
    latest = {
        project_id: {PROPONENT: "NUMBAT FIXTURE HOLDINGS PTY LIMITED"} for project_id in MASS_CLONES
    }
    for project_id in MASS_CHANGED:
        latest[project_id][AGENT] = "Quoll Fixture Advisory Pty Ltd"
    for as_of, cells in (("2026-10-20", {}), ("2026-11-20", latest)):
        _write_capture(paths.raw / "register" / as_of / REGISTER_FILENAME, "2026-09", rows, cells)
    load_all(paths)
    return paths


def _mass_test_result(paths: Paths, overrides: dict[str, object] | None = None) -> tuple[str, int]:
    """Run ``dbt build`` (``run_dbt`` raises on a non-zero exit) and read the test's result.

    dbt runs with --quiet, so a warning does not reach stdout; run_results.json holds it.
    """
    run_dbt(["build", *(["--vars", json.dumps(overrides)] if overrides else [])], paths=paths)
    results = json.loads((PROJECT_DIR / "target" / "run_results.json").read_text())["results"]
    [result] = [row for row in results if row["unique_id"] == MASS_TEST]
    return result["status"], result["failures"]


def test_thresholds_default_to_five_percent_and_twenty_five_projects() -> None:
    config = yaml.safe_load((PROJECT_DIR / "dbt_project.yml").read_text())["vars"]
    assert (config["mass_change_min_share"], config["mass_change_min_projects"]) == (0.05, 25)


def test_mass_change_warns_above_both_thresholds_and_build_exits_zero(mass_root: Paths) -> None:
    assert _mass_test_result(mass_root) == ("warn", 1)


@pytest.mark.parametrize(
    "overrides",
    [{"mass_change_min_projects": 31}, {"mass_change_min_share": 0.5}],
    ids=["below_project_count", "below_share"],
)
def test_mass_change_stays_silent_below_either_threshold(
    mass_root: Paths, overrides: dict[str, object]
) -> None:
    assert _mass_test_result(mass_root, overrides) == ("pass", 0)


def test_mass_change_counts_a_project_count_at_the_threshold(mass_root: Paths) -> None:
    assert _mass_test_result(mass_root, {"mass_change_min_projects": 30}) == ("warn", 1)


MASS_FAILURES_SQL = (
    "select column_name, projects_differing, projects_compared "
    "from dbt_test__audit.warn_mass_change_on_one_column"
)


def test_mass_change_stores_the_changed_column_and_count(mass_root: Paths) -> None:
    assert _mass_test_result(mass_root) == ("warn", 1)
    assert _query(mass_root, MASS_FAILURES_SQL) == [("agent", 30, 60)]


def test_mass_change_failure_table_is_empty_when_the_test_passes(mass_root: Paths) -> None:
    assert _mass_test_result(mass_root, {"mass_change_min_projects": 31}) == ("pass", 0)
    assert _query(mass_root, MASS_FAILURES_SQL) == []
