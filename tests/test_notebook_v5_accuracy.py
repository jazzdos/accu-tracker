import json
import math
import statistics
from pathlib import Path
from typing import Any

import geopandas as gpd
import nbformat
import pandas as pd
import pyogrio
import pytest
import shapely

from accu_tracker import budget
from accu_tracker.config import DATA_ENV, DUCKDB_ENV, Paths
from accu_tracker.export import OFFSET_WITHHELD_FIELDS

NOTEBOOK = Path(__file__).resolve().parents[1] / "notebooks" / "04-v5-trend-accuracy.ipynb"
OUTPUTS_ENV = "ACCU_TRACKER_OUTPUTS"
FIXTURE_IDS = [str(900000 + n) for n in range(1, 12)]


def run_notebook(data_root: Path, outputs: Path, monkeypatch: pytest.MonkeyPatch) -> dict[str, Any]:
    monkeypatch.setenv(DATA_ENV, str(data_root))
    monkeypatch.delenv(DUCKDB_ENV, raising=False)
    monkeypatch.setenv(OUTPUTS_ENV, str(outputs))
    nb = nbformat.read(NOTEBOOK, as_version=4)
    namespace: dict[str, Any] = {"__name__": "__notebook__"}
    for index, cell in enumerate(nb.cells):
        if cell.cell_type != "code":
            continue
        try:
            exec(compile(cell.source, f"{NOTEBOOK.name}[cell {index}]", "exec"), namespace)
        except Exception as exc:
            raise AssertionError(f"cell {index} failed: {exc!r}") from exc
    return namespace


def test_sampling_writes_a_blind_sample_for_the_fixture(
    offsets_warehouse: Paths, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    outputs = tmp_path / "outputs"
    run_notebook(offsets_warehouse.root, outputs, monkeypatch)
    gpkg = outputs / "v5-sample.gpkg"
    assert [name for name, _ in pyogrio.list_layers(gpkg)] == ["sample"]
    info = pyogrio.read_info(gpkg, layer="sample")
    fields = list(info["fields"])
    assert fields == ["offset_id", "decision_year", "label", "confidence", "note"]
    assert "trend_class" not in fields
    for name in ("slope_per_year", "mk_p_value", "fitted_years", *OFFSET_WITHHELD_FIELDS):
        assert name not in fields
    assert info["crs"] == "EPSG:7844"
    assert info["geometry_type"] == "MultiPolygon"
    assert info["features"] == 5
    frame = gpd.read_file(gpkg, layer="sample")
    assert list(frame["offset_id"]) == ["900001", "900002", "900005", "900006", "900011"]
    for column in ("label", "confidence", "note"):
        assert frame[column].isna().all(), column
    years = frame.set_index("offset_id")["decision_year"]
    assert years["900001"] == 2019
    assert pd.isna(years["900006"])


def test_sample_sizes_are_min_25_and_the_class_count_for_the_fixture(
    offsets_warehouse: Paths, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    outputs = tmp_path / "outputs"
    run_notebook(offsets_warehouse.root, outputs, monkeypatch)
    key = json.loads((outputs / "v5-sample-key.json").read_text())
    class_counts = key["class_counts"]
    assert class_counts == {"rising": 3, "falling": 1, "no_clear_trend": 1}
    assert key["sample_counts"] == {c: min(25, class_counts[c]) for c in class_counts}
    assert key["sample_counts"] == {"rising": 3, "falling": 1, "no_clear_trend": 1}
    assert key["units"] == {
        "900001": "rising",
        "900002": "falling",
        "900005": "rising",
        "900006": "no_clear_trend",
        "900011": "rising",
    }
    assert key["seed"] == 20261119
    assert key["per_class"] == 25
    assert key["as_of"] == "2026-11-15"
    assert key["classes"] == ["rising", "falling", "no_clear_trend"]
    assert key["source_crs"] == "EPSG:7844"


def _population(order_seed: int) -> pd.DataFrame:
    classes = ["rising"] * 60 + ["falling"] * 20 + ["no_clear_trend"] * 300
    frame = pd.DataFrame({"offset_id": [str(n) for n in range(1, 381)], "trend_class": classes})
    return frame.sample(frac=1, random_state=order_seed).reset_index(drop=True)


def test_draw_sample_takes_min_per_class_and_follows_the_seed(
    offsets_warehouse: Paths, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    namespace = run_notebook(offsets_warehouse.root, tmp_path / "outputs", monkeypatch)
    draw_sample = namespace["draw_sample"]
    population = _population(1)
    sample = draw_sample(population, 25, 7)
    sizes = sample["trend_class"].value_counts().to_dict()
    assert sizes == {"rising": 25, "falling": 20, "no_clear_trend": 25}
    falling = set(population.loc[population.trend_class == "falling", "offset_id"])
    assert falling <= set(sample["offset_id"])
    assert sample["offset_id"].is_unique
    truth = population.set_index("offset_id")["trend_class"]
    assert all(truth[row.offset_id] == row.trend_class for row in sample.itertuples())
    again = draw_sample(_population(2), 25, 7)
    assert list(again["offset_id"]) == list(sample["offset_id"])
    other = draw_sample(population, 25, 8)
    assert list(other["offset_id"]) != list(sample["offset_id"])


def test_rerun_keeps_an_existing_sample(
    offsets_warehouse: Paths, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    outputs = tmp_path / "outputs"
    run_notebook(offsets_warehouse.root, outputs, monkeypatch)
    before = {
        name: (outputs / name).read_bytes() for name in ("v5-sample.gpkg", "v5-sample-key.json")
    }
    run_notebook(offsets_warehouse.root, outputs, monkeypatch)
    after = {name: (outputs / name).read_bytes() for name in before}
    assert after == before
    (outputs / "v5-sample-key.json").unlink()
    with pytest.raises(AssertionError, match="FileExistsError"):
        run_notebook(offsets_warehouse.root, outputs, monkeypatch)


def test_sampling_output_shows_no_offset_ids(
    offsets_warehouse: Paths,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    run_notebook(offsets_warehouse.root, tmp_path / "outputs", monkeypatch)
    out = capsys.readouterr().out
    for offset_id in FIXTURE_IDS:
        assert offset_id not in out


def test_notebook_names_the_method_and_crs() -> None:
    nb = nbformat.read(NOTEBOOK, as_version=4)
    markdown = "\n".join(c.source for c in nb.cells if c.cell_type == "markdown")
    code = "\n".join(c.source for c in nb.cells if c.cell_type == "code")
    for text in (
        "geospatial:accuracy-and-area",
        "Olofsson",
        "Stehman",
        "Wilson",
        "EPSG:7844",
        "EPSG:3577",
    ):
        assert text in markdown, text
    assert "SEED = 20261119" in code


DESIGN = {
    "rising": {"800001": " Rising", "800002": "rising", "800003": "rising", "800004": "rising",
               "800005": "no_clear_trend"},
    "falling": {"800006": "falling", "800007": "falling", "800008": "No clear trend",
                "800009": "rising"},
    "no_clear_trend": {**{str(n): "no_clear_trend" for n in range(800010, 800015)},
                       "800015": "falling"},
}  # fmt: skip
DESIGN_COUNTS = {"rising": 59, "falling": 20, "no_clear_trend": 315}
DESIGN_SAMPLE_COUNTS = {"rising": 5, "falling": 4, "no_clear_trend": 6}
LOW_CONFIDENCE = {"800005", "800015"}
CLASS_ORDER = ["rising", "falling", "no_clear_trend"]


def labelled_copy(fixture_outputs: Path, dest: Path, labels: dict[str, str]) -> None:
    """Build a labelled sample from the files the sampling section wrote on the fixture.

    The copy is synthetic because the fixture's falling and no_clear_trend strata hold one
    site each, and Olofsson's variance needs at least two units per stratum.
    """
    dest.mkdir(parents=True, exist_ok=True)
    key = json.loads((fixture_outputs / "v5-sample-key.json").read_text())
    key["units"] = {offset_id: cls for cls, ids in DESIGN.items() for offset_id in ids}
    key["class_counts"] = dict(DESIGN_COUNTS)
    key["sample_counts"] = dict(DESIGN_SAMPLE_COUNTS)
    (dest / "v5-sample-key.json").write_text(json.dumps(key, indent=2))
    fixture = gpd.read_file(fixture_outputs / "v5-sample.gpkg", layer="sample")
    columns = ["offset_id", "decision_year", "label", "confidence", "note", "geometry"]
    assert list(fixture.columns) == columns
    ids = list(key["units"])
    boxes = [
        shapely.MultiPolygon([shapely.box(116.0 + k * 0.01, -31.5, 116.005 + k * 0.01, -31.495)])
        for k in range(len(ids))
    ]
    frame = gpd.GeoDataFrame(
        {
            "offset_id": ids,
            "decision_year": [2019] * len(ids),
            "label": [labels[i] for i in ids],
            "confidence": ["low" if i in LOW_CONFIDENCE else "high" for i in ids],
            "note": ["synthetic"] * len(ids),
        },
        geometry=boxes,
        crs="EPSG:7844",
    )
    frame.to_file(dest / "v5-sample.gpkg", layer="sample", driver="GPKG", engine="pyogrio")


def _labels() -> dict[str, str]:
    return {i: label for ids in DESIGN.values() for i, label in ids.items()}


def test_analysis_matches_a_hand_calculation(
    offsets_warehouse: Paths, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    fixture = tmp_path / "fixture"
    labelled = tmp_path / "labelled"
    run_notebook(offsets_warehouse.root, fixture, monkeypatch)
    labelled_copy(fixture, labelled, _labels())
    gpkg_before = (labelled / "v5-sample.gpkg").read_bytes()
    namespace = run_notebook(offsets_warehouse.root, labelled, monkeypatch)
    assert (labelled / "v5-sample.gpkg").read_bytes() == gpkg_before

    table = pd.read_csv(labelled / "v5-accuracy.csv")
    assert list(table.columns) == [
        "estimator", "measure", "class", "estimate", "se", "low_95", "high_95", "interval"
    ]  # fmt: skip
    assert set(table["estimator"]) == {"stehman2014"}
    z = statistics.NormalDist().inv_cdf(0.975)
    approx = {"rel": 1e-9, "abs": 1e-12}
    rows = {(r["measure"], r["class"]): r for _, r in table.iterrows()}
    assert (table.loc[0, "measure"], table.loc[0, "class"]) == ("overall", "all")
    assert len(table) == 1 + 3 + 3 + 3

    total = sum(DESIGN_COUNTS.values())
    weight = {c: DESIGN_COUNTS[c] / total for c in CLASS_ORDER}
    norm = {i: label.strip().lower().replace(" ", "_") for i, label in _labels().items()}
    n = {c: len(DESIGN[c]) for c in CLASS_ORDER}
    # Stehman (2014) finite population correction per stratum, f_h = 1 - n_h / N_h.
    fpc = {c: 1 - n[c] / DESIGN_COUNTS[c] for c in CLASS_ORDER}
    n_ij = {(i, j): 0 for i in CLASS_ORDER for j in CLASS_ORDER}
    for i in CLASS_ORDER:
        for offset_id in DESIGN[i]:
            n_ij[(i, norm[offset_id])] += 1
    user = {c: n_ij[(c, c)] / n[c] for c in CLASS_ORDER}
    expected: dict[tuple[str, str], tuple[float, float]] = {}
    expected[("overall", "all")] = (
        sum(weight[c] * user[c] for c in CLASS_ORDER),
        math.sqrt(
            sum(weight[c] ** 2 * fpc[c] * user[c] * (1 - user[c]) / (n[c] - 1) for c in CLASS_ORDER)
        ),
    )
    for c in CLASS_ORDER:
        expected[("users", c)] = (user[c], math.sqrt(fpc[c] * user[c] * (1 - user[c]) / (n[c] - 1)))
    p = {(i, j): weight[i] * n_ij[(i, j)] / n[i] for i in CLASS_ORDER for j in CLASS_ORDER}
    for j in CLASS_ORDER:
        column = sum(p[(i, j)] for i in CLASS_ORDER)
        producer = p[(j, j)] / column
        # Olofsson et al. (2014) Eq. 7 with each stratum term times f_h (Stehman 2014), written
        # out by hand from N_i, n_i and n_ij.
        n_hat = sum(DESIGN_COUNTS[i] * n_ij[(i, j)] / n[i] for i in CLASS_ORDER)
        own = (
            DESIGN_COUNTS[j] ** 2
            * fpc[j]
            * (1 - producer) ** 2
            * user[j]
            * (1 - user[j])
            / (n[j] - 1)
        )
        others = sum(
            DESIGN_COUNTS[i] ** 2
            * fpc[i]
            * (n_ij[(i, j)] / n[i])
            * (1 - n_ij[(i, j)] / n[i])
            / (n[i] - 1)
            for i in CLASS_ORDER
            if i != j
        )
        variance = (own + producer**2 * others) / n_hat**2
        expected[("producers", j)] = (producer, math.sqrt(variance))
    assert expected[("overall", "all")][0] == pytest.approx(0.8114213197969543)
    assert expected[("overall", "all")][1] == pytest.approx(0.13568255086850672)
    assert expected[("users", "falling")][1] == pytest.approx(0.2581988897471611)
    assert [expected[("producers", c)][1] for c in CLASS_ORDER] == pytest.approx(
        [0.0801886564266565, 0.1501205915256132, 0.042366444273296666]
    )
    assert [expected[("producers", c)][0] for c in CLASS_ORDER] == pytest.approx(
        [0.9042145593869731, 0.16, 0.9398496240601504]
    )
    for key_, (estimate, se) in expected.items():
        row = rows[key_]
        assert row["estimate"] == pytest.approx(estimate, **approx), key_
        assert row["se"] == pytest.approx(se, **approx), key_
        if key_[0] == "users":
            # Wilson interval on the effective sample size n_eff = n_h / f_h.
            n_eff = n[key_[1]] / fpc[key_[1]]
            centre = (estimate + z**2 / (2 * n_eff)) / (1 + z**2 / n_eff)
            half = (
                z
                / (1 + z**2 / n_eff)
                * math.sqrt(estimate * (1 - estimate) / n_eff + z**2 / (4 * n_eff**2))
            )
            assert row["interval"] == "wilson", key_
            assert row["low_95"] == pytest.approx(centre - half, **approx), key_
            assert row["high_95"] == pytest.approx(centre + half, **approx), key_
        else:
            assert row["interval"] == "normal", key_
            assert row["low_95"] == pytest.approx(max(estimate - z * se, 0.0), **approx), key_
            assert row["high_95"] == pytest.approx(min(estimate + z * se, 1.0), **approx), key_
    assert rows[("users", "falling")]["se"] == pytest.approx(0.2581988897471611)
    # site_count rows: the estimated number of tested sites per reference class.
    site_count = {c: rows[("site_count", c)]["estimate"] for c in CLASS_ORDER}
    # Olofsson Eq. 10 times the total site count N, by hand.
    count_se = {
        j: total
        * math.sqrt(
            sum(
                weight[i] ** 2
                * fpc[i]
                * (n_ij[(i, j)] / n[i])
                * (1 - n_ij[(i, j)] / n[i])
                / (n[i] - 1)
                for i in CLASS_ORDER
            )
        )
        for j in CLASS_ORDER
    }
    assert [count_se[c] for c in CLASS_ORDER] == pytest.approx(
        [12.142487389328432, 52.25338904479465, 53.396535468136875]
    )
    for c in CLASS_ORDER:
        row = rows[("site_count", c)]
        assert row["se"] == pytest.approx(count_se[c], **approx)
        assert row["low_95"] == pytest.approx(max(row["estimate"] - z * row["se"], 0.0), **approx)
        assert row["high_95"] == pytest.approx(
            min(row["estimate"] + z * row["se"], total), **approx
        )
    assert sum(site_count.values()) == pytest.approx(total)
    for j in CLASS_ORDER:
        assert site_count[j] == pytest.approx(total * sum(p[(i, j)] for i in CLASS_ORDER), **approx)

    units = pd.read_csv(labelled / "v5-units.csv", dtype={"offset_id": str})
    assert list(units.columns) == [
        "offset_id", "map_class", "reference_class", "confidence", "note"
    ]  # fmt: skip
    assert len(units) == 15
    reference = units.set_index("offset_id")["reference_class"]
    assert reference["800001"] == "rising"
    assert reference["800008"] == "no_clear_trend"
    matrix = pd.read_csv(labelled / "v5-error-matrix.csv", index_col="map_class")
    assert matrix.loc["falling", "rising"] == 1
    assert int(matrix.to_numpy().sum()) == 15
    # A CSV header cannot carry the columns axis name; the frames written do.
    assert namespace["matrix_table"].columns.name == "reference_class"
    assert namespace["proportions_table"].columns.name == "reference_class"
    proportions = pd.read_csv(labelled / "v5-error-matrix-proportions.csv", index_col="map_class")
    assert list(proportions.index) == list(CLASS_ORDER) == list(proportions.columns)
    assert proportions.to_numpy().sum() == pytest.approx(1.0)
    for i in CLASS_ORDER:
        for j in CLASS_ORDER:
            assert proportions.loc[i, j] == pytest.approx(p[(i, j)], **approx)


def test_a_class_sampled_in_full_has_a_zero_width_users_interval(
    offsets_warehouse: Paths, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    fixture = tmp_path / "fixture"
    labelled = tmp_path / "labelled"
    run_notebook(offsets_warehouse.root, fixture, monkeypatch)
    labelled_copy(fixture, labelled, _labels())
    key_path = labelled / "v5-sample-key.json"
    key = json.loads(key_path.read_text())
    key["class_counts"]["falling"] = 4  # the falling stratum is sampled in full
    key_path.write_text(json.dumps(key, indent=2))
    run_notebook(offsets_warehouse.root, labelled, monkeypatch)
    table = pd.read_csv(labelled / "v5-accuracy.csv")
    row = table[(table["measure"] == "users") & (table["class"] == "falling")].iloc[0]
    assert row["interval"] == "wilson"
    assert row["estimate"] == pytest.approx(0.5)
    assert row["se"] == 0.0
    assert row["low_95"] == row["high_95"] == row["estimate"]


def test_analysis_waits_for_labels(
    offsets_warehouse: Paths,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    outputs = tmp_path / "outputs"
    namespace = run_notebook(offsets_warehouse.root, outputs, monkeypatch)
    assert not (outputs / "v5-accuracy.csv").exists()
    assert "No labels yet" in capsys.readouterr().out
    assert namespace["labels_ready"] is False
    assert namespace["estimate"] is None


def test_analysis_refuses_a_partly_labelled_sample(
    offsets_warehouse: Paths, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    run_notebook(offsets_warehouse.root, tmp_path / "fixture", monkeypatch)
    labels = {**_labels(), "800003": ""}
    labelled_copy(tmp_path / "fixture", tmp_path / "labelled", labels)
    with pytest.raises(AssertionError, match="800003"):
        run_notebook(offsets_warehouse.root, tmp_path / "labelled", monkeypatch)


def test_analysis_refuses_an_unknown_label(
    offsets_warehouse: Paths, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    run_notebook(offsets_warehouse.root, tmp_path / "fixture", monkeypatch)
    labels = {**_labels(), "800004": "greener"}
    labelled_copy(tmp_path / "fixture", tmp_path / "labelled", labels)
    with pytest.raises(AssertionError, match="greener"):
        run_notebook(offsets_warehouse.root, tmp_path / "labelled", monkeypatch)


def test_markdown_has_the_estimate_section_in_order() -> None:
    nb = nbformat.read(NOTEBOOK, as_version=4)
    markdown = [c.source for c in nb.cells if c.cell_type == "markdown"]
    heads = [next((i for i, m in enumerate(markdown) if m.startswith(h)), -1) for h in (
        "### Labelling protocol", "### Estimate accuracy", "## Sources")]  # fmt: skip
    assert -1 not in heads
    assert heads == sorted(heads)
    assert "Table 8" in markdown[heads[1]]


def test_protocol_window_matches_the_sentinel_2_years() -> None:
    nb = nbformat.read(NOTEBOOK, as_version=4)
    protocol = next(
        c.source
        for c in nb.cells
        if c.cell_type == "markdown" and c.source.startswith("### Labelling protocol")
    )
    items = [" ".join(item.split()) for item in protocol.split("\n- ")]
    window = next(item for item in items if item.startswith("Window:"))
    first, last = budget.YEARS[0], budget.YEARS[-1]
    assert f"from the later of the decision year and {first}" in window, window
    assert f"to {last}" in window, window


def test_findings_record_the_v5_skill_and_notebook_touchpoints() -> None:
    path = Path(__file__).resolve().parents[1] / "docs" / "research" / "framework-findings.md"
    rows = [
        ln for ln in path.read_text(encoding="utf-8").splitlines() if ln.startswith("| st-c28f |")
    ]
    assert len(rows) == 2
    assert sum("geospatial:accuracy-and-area" in r for r in rows) == 1
    assert sum("skeleton" in r for r in rows) == 1
    for row in rows:
        assert len(row.split("|")) == 9, row
