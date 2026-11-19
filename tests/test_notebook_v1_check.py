import json
from pathlib import Path
from typing import Any

import nbformat
import pandas as pd
import pytest

from accu_tracker.config import DATA_ENV, DUCKDB_ENV, Paths
from accu_tracker.export import OFFSET_FEATURE_FIELDS, OFFSET_WITHHELD_FIELDS
from tests.test_export import export_offsets, offsets_paths  # noqa: F401

NOTEBOOK = Path(__file__).resolve().parents[1] / "notebooks" / "05-v1-register-check.ipynb"
OUTPUTS_ENV = "ACCU_TRACKER_OUTPUTS"
EXPORT_ENV = "ACCU_TRACKER_EXPORT"
SEED = 20261120
CHECK_COLUMNS = [
    "viewer_found",
    "viewer_area_ha",
    "viewer_type",
    "viewer_bioregion",
    "area_agrees",
    "note",
]
REGISTER_IDS = [str(n) for n in (*range(900001, 900007), *range(900008, 900012))]


def run_notebook(
    data_root: Path,
    outputs: Path,
    export_dir: Path,
    monkeypatch: pytest.MonkeyPatch,
    *,
    cells: slice | None = None,
    namespace: dict[str, Any] | None = None,
) -> dict[str, Any]:
    monkeypatch.setenv(DATA_ENV, str(data_root))
    monkeypatch.delenv(DUCKDB_ENV, raising=False)
    monkeypatch.setenv(OUTPUTS_ENV, str(outputs))
    monkeypatch.setenv(EXPORT_ENV, str(export_dir))
    nb = nbformat.read(NOTEBOOK, as_version=4)
    namespace = {"__name__": "__notebook__"} if namespace is None else namespace
    code_cells = [(i, c) for i, c in enumerate(nb.cells) if c.cell_type == "code"]
    for index, cell in code_cells[cells] if cells else code_cells:
        try:
            exec(compile(cell.source, f"{NOTEBOOK.name}[cell {index}]", "exec"), namespace)
        except Exception as exc:
            raise AssertionError(f"cell {index} failed: {exc!r}") from exc
    return namespace


@pytest.fixture
def exported(offsets_paths: Paths, tmp_path: Path) -> Path:  # noqa: F811
    export_offsets(offsets_paths, tmp_path)
    return offsets_paths.export_dir


def published_ids(export_dir: Path) -> list[str]:
    manifest = json.loads((export_dir / "manifest.json").read_text())
    name = manifest["files"]["offsets"]["file"]
    features = json.loads((export_dir / name).read_text())["features"]
    return [str(f["properties"]["offset_id"]) for f in features]


def read_csv(path: Path) -> pd.DataFrame:
    return pd.read_csv(path, dtype=str, keep_default_na=False)


def table_row(frame: pd.DataFrame, check: str) -> pd.Series:
    rows = frame[frame["check"] == check]
    assert len(rows) == 1, check
    return rows.iloc[0]


def test_notebook_runs_and_reconciles_the_fixture_export(
    offsets_warehouse: Paths,
    exported: Path,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    outputs = tmp_path / "outputs"
    ns = run_notebook(offsets_warehouse.root, outputs, exported, monkeypatch)
    table = read_csv(outputs / "v1-reconciliation.csv")
    assert list(table.columns) == ["check", "register_snapshot", "published", "difference"]
    assert (outputs / "v1-hand-check.csv").is_file()
    assert (outputs / "v1-id-differences.csv").is_file()
    assert (outputs / "v1-area-outliers.csv").is_file()
    assert ns["snapshot_as_of"] == "2026-11-15"
    assert ns["register_ids"] == REGISTER_IDS
    assert sorted(published_ids(exported), key=int) == sorted(ns["published"]["offset_id"], key=int)
    count = table_row(table, "offset count")
    assert int(count["register_snapshot"]) == 10
    assert int(count["published"]) == len(published_ids(exported))
    only_register = table_row(table, "ids only in register")
    only_export = table_row(table, "ids only in export")
    assert ns["id_differences"].empty
    assert int(only_register["register_snapshot"]) == 0
    assert int(only_export["published"]) == 0
    assert read_csv(outputs / "v1-id-differences.csv").empty
    assert ns["published_source"].startswith("export ")
    assert ns["published_source"].endswith(".geojson")


def test_notebook_falls_back_to_the_marts_without_an_export(
    offsets_warehouse: Paths,
    exported: Path,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    empty = tmp_path / "no-export"
    empty.mkdir()
    outputs = tmp_path / "outputs"
    ns = run_notebook(offsets_warehouse.root, outputs, empty, monkeypatch)
    assert ns["published_source"] == "DuckDB marts"
    assert sorted(ns["published"]["offset_id"], key=int) == sorted(published_ids(exported), key=int)
    table = read_csv(outputs / "v1-reconciliation.csv")
    assert int(table_row(table, "offset count")["register_snapshot"]) == 10
    assert read_csv(outputs / "v1-id-differences.csv").empty


def test_draw_check_sample_is_seeded_and_independent_of_input_order(
    offsets_warehouse: Paths,
    exported: Path,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    ns = run_notebook(
        offsets_warehouse.root, tmp_path / "outputs", exported, monkeypatch, cells=slice(0, 2)
    )
    draw = ns["draw_check_sample"]
    population = [str(100000 + n * 7) for n in range(190)] + [f"EOP{n}" for n in range(10)]
    assert len(population) == 200
    sample = draw(population, 20, SEED)
    assert len(sample) == 20 == len(set(sample))
    assert set(sample) <= set(population)
    shuffled = list(reversed(population))
    assert draw(shuffled, 20, SEED) == sample
    assert draw(population, 20, SEED + 1) != sample
    assert sample == ns["id_order"](sample)
    assert draw(population[:5], 20, SEED) == ns["id_order"](population[:5])
    assert ns["SEED"] == SEED
    code = "\n".join(
        c.source for c in nbformat.read(NOTEBOOK, as_version=4).cells if c.cell_type == "code"
    )
    assert "SEED = 20261120" in code


def test_id_order_is_numeric_then_text(
    offsets_warehouse: Paths,
    exported: Path,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    ns = run_notebook(
        offsets_warehouse.root, tmp_path / "outputs", exported, monkeypatch, cells=slice(0, 2)
    )
    assert ns["id_order"](["EOP2", "20", "3", "EOP10", "100"]) == [
        "3",
        "20",
        "100",
        "EOP10",
        "EOP2",
    ]


def test_hand_check_csv_holds_only_published_columns_and_empty_checks(
    offsets_warehouse: Paths,
    exported: Path,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    outputs = tmp_path / "outputs"
    ns = run_notebook(offsets_warehouse.root, outputs, exported, monkeypatch)
    path = outputs / "v1-hand-check.csv"
    header = path.read_text().splitlines()[0].split(",")
    assert header == [*OFFSET_FEATURE_FIELDS, *CHECK_COLUMNS]
    assert not set(header) & set(OFFSET_WITHHELD_FIELDS)
    frame = read_csv(path)
    for column in CHECK_COLUMNS:
        assert (frame[column] == "").all(), column
    ids = published_ids(exported)
    assert set(frame["offset_id"]) <= set(ids)
    assert list(frame["offset_id"]) == ns["draw_check_sample"](ids, 20, SEED)
    assert len(frame) == min(20, len(ids))
    published = ns["published"].set_index("offset_id")
    for _, row in frame.iterrows():
        assert row["offset_type"] == str(published.loc[row["offset_id"], "offset_type"])


def test_rerun_keeps_the_hand_check_and_rewrites_the_reconciliation(
    offsets_warehouse: Paths,
    exported: Path,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    outputs = tmp_path / "outputs"
    run_notebook(offsets_warehouse.root, outputs, exported, monkeypatch)
    hand = outputs / "v1-hand-check.csv"
    edited = hand.read_text().replace(",,,,,,\n", ",yes,12.5,x,y,yes,seen\n", 1)
    assert edited != hand.read_text()
    hand.write_text(edited)
    recon = outputs / "v1-reconciliation.csv"
    recon.write_text("stale\n")
    capsys.readouterr()
    run_notebook(offsets_warehouse.root, outputs, exported, monkeypatch)
    assert hand.read_text() == edited
    assert recon.read_text() != "stale\n"
    assert "delete it to redraw" in capsys.readouterr().out
    assert not list(outputs.glob(".*.tmp*"))


def test_reconcile_gives_reasons_for_ids_on_one_side_only(
    offsets_warehouse: Paths,
    exported: Path,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    ns = run_notebook(
        offsets_warehouse.root, tmp_path / "outputs", exported, monkeypatch, cells=slice(0, 2)
    )
    frame = ns["reconcile"](
        ["1", "2", "10", "EOP1"],
        ["2", "10", "5", "EOP9"],
        {"1": "no polygon in snapshot", "EOP1": "fund_only", "5": "removed", "EOP9": "gone"},
    )
    assert list(frame.columns) == ["offset_id", "in_register", "in_export", "reason"]
    assert list(frame["offset_id"]) == ["1", "5", "EOP1", "EOP9"]
    assert list(frame["in_register"]) == [True, False, True, False]
    assert list(frame["in_export"]) == [False, True, False, True]
    assert list(frame["reason"]) == ["no polygon in snapshot", "removed", "fund_only", "gone"]
    assert ns["reconcile"](["1"], ["1"], {}).empty


def test_explain_differences_covers_every_reason_branch(
    offsets_warehouse: Paths,
    exported: Path,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    ns = run_notebook(
        offsets_warehouse.root, tmp_path / "outputs", exported, monkeypatch, cells=slice(0, 2)
    )
    explain = ns["explain_differences"]
    register = ["1", "2", "3", "4", "9"]
    published = ["9", "7"]
    reasons = explain(
        register, published, {"1": "fund_only"}, {"1", "2"}, "2026-11-01", "2026-11-01"
    )
    assert reasons == {
        "1": "fund_only",
        "2": "no polygon in snapshot",
        "3": "no curated geometry",
        "4": "no curated geometry",
        "7": "not in the latest register snapshot (removed, or export older than the snapshot)",
    }
    older = explain(register, published, {"1": "fund_only"}, {"2"}, "2026-10-01", "2026-11-01")
    assert older["1"] == "fund_only"
    assert older["2"] == "no polygon in snapshot"
    assert (
        older["3"]
        == older["4"]
        == ("not in the warehouse build (warehouse as_of 2026-10-01, snapshot as_of 2026-11-01)")
    )
    assert "9" not in older
    missing = explain(["3"], [], {}, set(), None, "2026-11-01")
    assert missing == {
        "3": "not in the warehouse build (warehouse as_of None, snapshot as_of 2026-11-01)"
    }
    assert explain(["1"], ["1"], {}, set(), None, "2026-11-01") == {}


def test_area_outliers_flags_only_ratios_outside_the_band(
    offsets_warehouse: Paths,
    exported: Path,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    ns = run_notebook(
        offsets_warehouse.root, tmp_path / "outputs", exported, monkeypatch, cells=slice(0, 2)
    )
    frame = pd.DataFrame(
        {
            "offset_id": ["a", "b", "c", "d", "e", "f", "g"],
            "stated_area_ha": [100.0, 100.0, 100.0, 100.0, None, 0.0, 100.0],
            "computed_area_ha": [49.0, 50.0, 200.0, 201.0, 10.0, 10.0, None],
        }
    )
    outliers, no_ratio = ns["area_outliers"](frame, 0.5, 2.0)
    assert list(outliers["offset_id"]) == ["a", "d"]
    assert outliers["ratio"].round(2).tolist() == [0.49, 2.01]
    assert list(no_ratio["offset_id"]) == ["e", "f", "g"]


def test_markdown_names_the_check_the_design_and_the_viewer() -> None:
    nb = nbformat.read(NOTEBOOK, as_version=4)
    text = "\n".join(c.source for c in nb.cells if c.cell_type == "markdown")
    for needle in (
        "V1",
        "docs/plans/2026-11-19-offsets-map-v2-design.md",
        "EPSG:7844",
        "EPSG:3577",
        "WA Offsets Register",
        "viewer",
        "CC BY-NC 4.0",
    ):
        assert needle in text, needle


def test_findings_record_the_v1_touchpoints() -> None:
    path = Path(__file__).resolve().parents[1] / "docs" / "research" / "framework-findings.md"
    rows = [
        ln for ln in path.read_text(encoding="utf-8").splitlines() if ln.startswith("| st-e64b |")
    ]
    assert len(rows) >= 2
    assert sum("skeleton" in r for r in rows) == 1
    assert sum("key-join" in r for r in rows) == 1
    for row in rows:
        assert len(row.split("|")) == 9, row
        assert "—" not in row
