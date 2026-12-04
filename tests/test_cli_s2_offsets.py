"""The ``--subject offsets`` option of ``accu-tracker s2 estimate`` and ``s2 run``."""

import functools
import json
import re
import shutil
from pathlib import Path
from typing import Any

import pandas as pd
import pytest

from accu_tracker import budget, s2_trend
from accu_tracker.cli import DOWNLOAD_GATE_MESSAGE, build_parser, main
from accu_tracker.config import Paths
from tests.fixture_root import clear_ring_results
from tests.s2_offsets_fakes import grid_load, one_item_search

OFFSET_IDS = {
    "900001",
    "900002",
    "900004",
    "900005",
    "900006",
    "900008",
    "900009",
    "900010",
    "900011",
}


def _listing(root: Path) -> list[tuple[str, int, int]]:
    return sorted(
        (p.relative_to(root).as_posix(), p.stat().st_size, p.stat().st_mtime_ns)
        for p in root.rglob("*")
        if p.is_file()
    )


def _no_run(*args: Any, **kwargs: Any) -> int:
    raise AssertionError("s2_trend.run must not be called")


@pytest.mark.parametrize("command", ["estimate", "run"])
def test_subject_defaults_to_accu(command: str) -> None:
    assert build_parser().parse_args(["s2", command]).subject == "accu"
    assert build_parser().parse_args(["s2", command, "--subject", "offsets"]).subject == "offsets"


def test_unknown_subject_is_a_usage_error() -> None:
    with pytest.raises(SystemExit) as exc:
        main(["s2", "estimate", "--subject", "cea"])
    assert exc.value.code == 2


@pytest.mark.parametrize("command", ["estimate", "run"])
def test_help_lists_the_subject(command: str, capsys: pytest.CaptureFixture[str]) -> None:
    with pytest.raises(SystemExit):
        main(["s2", command, "--help"])
    out = capsys.readouterr().out
    assert "--subject" in out
    assert "offsets" in out


def test_offsets_estimate_prints_the_budget_without_network(
    offsets_warehouse: Paths,
    no_network: None,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    monkeypatch.setattr(s2_trend, "run", _no_run)
    before = _listing(offsets_warehouse.root)
    root = str(offsets_warehouse.root)
    assert main(["--data-root", root, "s2", "estimate", "--subject", "offsets", "--full"]) == 0
    lines = capsys.readouterr().out.splitlines()
    assert "projects: 9" in lines
    prefixes = ("load units: ", "estimated download: ", "memory budget: ", "largest unit memory: ")
    for prefix in prefixes:
        assert any(line.startswith(prefix) for line in lines), prefix
    assert "extent: 9 offset_site" in lines
    assert f"subject: offsets, results to {offsets_warehouse.offset_vegetation_trend}" in lines
    assert _listing(offsets_warehouse.root) == before


def test_offsets_run_without_yes_exits_2_and_writes_nothing(
    offsets_warehouse: Paths,
    no_network: None,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    monkeypatch.setattr(s2_trend, "run", _no_run)
    before = _listing(offsets_warehouse.root)
    root = str(offsets_warehouse.root)
    assert main(["--data-root", root, "s2", "run", "--subject", "offsets", "--full"]) == 2
    assert DOWNLOAD_GATE_MESSAGE in capsys.readouterr().err
    assert _listing(offsets_warehouse.root) == before


def test_offsets_run_writes_the_offset_file_and_leaves_the_accu_file_alone(
    offsets_warehouse: Paths,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    shutil.copytree(offsets_warehouse.root, tmp_path / "root")
    paths = Paths(root=tmp_path / "root")
    paths.offset_vegetation_trend.unlink(missing_ok=True)
    accu_bytes = paths.vegetation_trend.read_bytes()
    accu_mtime = paths.vegetation_trend.stat().st_mtime_ns
    real_run = s2_trend.run
    monkeypatch.setattr(
        s2_trend, "run", functools.partial(real_run, search=one_item_search, load=grid_load)
    )
    monkeypatch.setattr(s2_trend, "gdal_network_counter", lambda: lambda: 0)
    monkeypatch.setattr(s2_trend, "read_cog_block_size", lambda item: (1024, 1024))
    args = ["--data-root", str(paths.root), "s2", "run", "--subject", "offsets", "--full"]
    assert main([*args, "--yes", "--years", "2021"]) == 0
    frame = pd.read_parquet(paths.offset_vegetation_trend)
    assert set(frame["extent"]) == {"offset_site"}
    assert set(frame["project_id"].astype(str)) == OFFSET_IDS
    assert set(frame["status"]) == {"ok"}
    assert paths.vegetation_trend.read_bytes() == accu_bytes
    assert paths.vegetation_trend.stat().st_mtime_ns == accu_mtime
    reports = list(paths.reports.glob("offset_s2_bytes_*.csv"))
    assert len(reports) == 1
    assert re.fullmatch(r"offset_s2_bytes_\d{8}T\d{6}Z\.csv", reports[0].name)
    assert list(paths.reports.glob("s2_bytes_*.csv")) == []
    out = capsys.readouterr().out
    assert f"wrote 9 project-year rows to {paths.offset_vegetation_trend}" in out


@pytest.mark.parametrize("extra", [[], ["--retry-failed"]])
def test_offsets_run_passes_the_offset_output_path(
    extra: list[str],
    offsets_warehouse: Paths,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    seen: dict[str, Any] = {}

    def fake_run(paths: Paths, projects: Any, years: Any, **kwargs: Any) -> int:
        seen.update(kwargs)
        return 3

    monkeypatch.setattr(s2_trend, "gdal_network_counter", lambda: lambda: 0)
    monkeypatch.setattr(s2_trend, "run", fake_run)
    args = ["--data-root", str(offsets_warehouse.root), "s2", "run", "--subject", "offsets"]
    assert main([*args, "--only", "900001", "--yes", *extra]) == 0
    assert seen["out"] == offsets_warehouse.offset_vegetation_trend
    if extra:
        assert seen["retry_failed"] is True
    else:
        assert "retry_failed" not in seen
    out = capsys.readouterr().out
    assert f"wrote 3 project-year rows to {offsets_warehouse.offset_vegetation_trend}" in out


def test_offsets_cap_reached_names_the_offset_file(
    offsets_warehouse: Paths,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    def fake_run(paths: Paths, projects: Any, years: Any, **kwargs: Any) -> int:
        raise s2_trend.CapReached(10, 5, 2, 1)

    monkeypatch.setattr(s2_trend, "gdal_network_counter", lambda: lambda: 0)
    monkeypatch.setattr(s2_trend, "run", fake_run)
    args = ["--data-root", str(offsets_warehouse.root), "s2", "run", "--subject", "offsets"]
    assert main([*args, "--only", "900001", "--yes"]) == 3
    out = capsys.readouterr().out
    assert f"wrote 1 project-year rows to {offsets_warehouse.offset_vegetation_trend}" in out


def test_only_takes_offset_ids(
    offsets_warehouse: Paths, capsys: pytest.CaptureFixture[str]
) -> None:
    args = ["--data-root", str(offsets_warehouse.root), "s2", "estimate", "--subject", "offsets"]
    assert main([*args, "--only", "900001", "900005"]) == 0
    lines = capsys.readouterr().out.splitlines()
    assert "projects: 2" in lines
    assert "extent: 2 offset_site" in lines


@pytest.mark.parametrize("command", [["estimate"], ["run", "--yes"]])
@pytest.mark.parametrize("offset_id", ["900003", "900007", "EOP100754"])
def test_only_names_an_id_outside_the_offsets_subset(
    command: list[str],
    offset_id: str,
    offsets_warehouse: Paths,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    monkeypatch.setattr(s2_trend, "run", _no_run)
    args = ["--data-root", str(offsets_warehouse.root), "s2", *command, "--subject", "offsets"]
    assert main([*args, "--only", offset_id]) == 1
    assert f"not in the offsets subset: {offset_id}" in capsys.readouterr().err


def test_accu_is_the_default_subject(
    offsets_warehouse: Paths, warehouse: Paths, capsys: pytest.CaptureFixture[str]
) -> None:
    base = ["--data-root", str(offsets_warehouse.root), "s2", "estimate"]
    assert main([*base, "--only", "900001"]) == 1
    assert "not in the subset: 900001" in capsys.readouterr().err
    base = ["--data-root", str(warehouse.root), "s2", "estimate"]
    assert main([*base, "--subject", "accu", "--only", "EOP100754"]) == 0
    explicit = capsys.readouterr().out
    assert main([*base, "--only", "EOP100754"]) == 0
    default = capsys.readouterr().out
    assert explicit == default
    assert "extent: 0 cea, 1 project_area" in default.splitlines()
    assert "subject:" not in default


def test_offsets_subject_without_curated_geometry_fails_cleanly(
    warehouse: Paths, capsys: pytest.CaptureFixture[str]
) -> None:
    root = str(warehouse.root)
    assert main(["--data-root", root, "s2", "estimate", "--subject", "offsets", "--full"]) == 1
    assert "curate offsets" in capsys.readouterr().err


def _estimate_for(projects: list[s2_trend.Project], count: int) -> budget.Estimate:
    units = [unit for project in projects for unit in s2_trend.project_load_units(project)]
    return budget.estimate(
        units,
        block_px=budget.DEFAULT_BLOCK_PX,
        years=list(budget.YEARS),
        observations=budget.ASSUMED_OBS_PER_WINDOW,
        cap_gb=budget.DEFAULT_CAP_GB,
        project_count=count,
    )


def test_offsets_estimate_sample_prints_site_and_ring_lines_without_network(
    offsets_warehouse: Paths,
    no_network: None,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    monkeypatch.setattr(s2_trend, "run", _no_run)
    root = offsets_warehouse.root
    before = _listing(root)
    sites = s2_trend.stratified_sample(s2_trend.load_offset_subset(offsets_warehouse), 3)
    ids = {site.project_id for site in sites}
    rings = [
        ring
        for ring in s2_trend.load_offset_subset(
            offsets_warehouse, extent=s2_trend.EXTENT_OFFSET_RING
        )
        if ring.project_id in ids
    ]
    site_est = _estimate_for(sites, len(sites))
    ring_est = _estimate_for(rings, len(rings))
    both_est = _estimate_for([*sites, *rings], len(sites))
    assert both_est.blocks == site_est.blocks + ring_est.blocks
    assert ring_est.blocks > 0
    assert (
        main(["--data-root", str(root), "s2", "estimate", "--subject", "offsets", "--sample", "3"])
        == 0
    )
    lines = capsys.readouterr().out.splitlines()
    assert site_est.brief("offset_site") in lines
    assert ring_est.brief("offset_ring") in lines
    assert both_est.brief("offset_site + offset_ring") in lines
    assert (
        "ring: 500 m around each offset_site polygon, buffered in EPSG:3577, "
        "minus every offset polygon; 0 of 3 sites have no ring"
    ) in lines
    assert "projects: 3" in lines
    assert "extent: 3 offset_site" in lines
    assert any(line.startswith("ring load units: ") for line in lines)
    assert _listing(root) == before


def test_accu_estimate_prints_no_ring_lines(
    warehouse: Paths, capsys: pytest.CaptureFixture[str]
) -> None:
    args = ["--data-root", str(warehouse.root), "s2", "estimate", "--only", "EOP100754"]
    assert main(args) == 0
    for line in capsys.readouterr().out.splitlines():
        assert not line.startswith(("ring", "offset_ring"))


def _fake_s2_run(monkeypatch: pytest.MonkeyPatch) -> None:
    real_run = s2_trend.run
    monkeypatch.setattr(
        s2_trend, "run", functools.partial(real_run, search=one_item_search, load=grid_load)
    )
    monkeypatch.setattr(s2_trend, "gdal_network_counter", lambda: lambda: 0)
    monkeypatch.setattr(s2_trend, "read_cog_block_size", lambda item: (1024, 1024))


def test_offsets_site_run_builds_no_rings(
    offsets_warehouse: Paths,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    shutil.copytree(offsets_warehouse.root, tmp_path / "root")
    paths = Paths(root=tmp_path / "root")

    def no_rings(*args: Any, **kwargs: Any) -> None:
        raise AssertionError("rings must not be built")

    monkeypatch.setattr(s2_trend, "offset_ring_geometries", no_rings)
    _fake_s2_run(monkeypatch)
    args = ["--data-root", str(paths.root), "s2", "run", "--subject", "offsets", "--full"]
    assert main([*args, "--yes", "--years", "2021"]) == 0
    for line in capsys.readouterr().out.splitlines():
        assert not line.startswith(("ring", "offset_ring"))


def test_ring_run_writes_the_ring_file_and_leaves_the_site_and_accu_files_alone(
    offsets_warehouse: Paths,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    shutil.copytree(offsets_warehouse.root, tmp_path / "root")
    paths = Paths(root=tmp_path / "root")
    clear_ring_results(paths)  # start from no ring results, not the V4 fixture
    before = {
        path: (path.read_bytes(), path.stat().st_mtime_ns)
        for path in (paths.offset_vegetation_trend, paths.vegetation_trend)
        if path.exists()
    }
    _fake_s2_run(monkeypatch)
    args = ["--data-root", str(paths.root), "s2", "run", "--subject", "offsets", "--ring", "--full"]
    assert main([*args, "--yes", "--years", "2021"]) == 0
    frame = pd.read_parquet(paths.offset_ring_vegetation_trend)
    assert set(frame["extent"]) == {"offset_ring"}
    assert set(frame["project_id"].astype(str)) == OFFSET_IDS
    assert set(frame["status"]) == {"ok"}
    for path, (content, mtime) in before.items():
        assert path.read_bytes() == content
        assert path.stat().st_mtime_ns == mtime
    reports = list(paths.reports.glob("offset_ring_s2_bytes_*.csv"))
    assert len(reports) == 1
    assert re.fullmatch(r"offset_ring_s2_bytes_\d{8}T\d{6}Z\.csv", reports[0].name)
    assert list(paths.reports.glob("offset_s2_bytes_*.csv")) == []
    out = capsys.readouterr().out
    ring_path = paths.offset_ring_vegetation_trend
    assert "extent: 9 offset_ring" in out
    assert f"subject: offsets, results to {ring_path}" in out
    assert f"wrote 9 project-year rows to {ring_path}" in out


def test_ring_run_passes_the_ring_output_path(
    offsets_warehouse: Paths,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    seen: dict[str, Any] = {}

    def fake_run(paths: Paths, projects: Any, years: Any, **kwargs: Any) -> int:
        seen.update(kwargs)
        seen["projects"] = projects
        return 3

    monkeypatch.setattr(s2_trend, "gdal_network_counter", lambda: lambda: 0)
    monkeypatch.setattr(s2_trend, "run", fake_run)
    args = ["--data-root", str(offsets_warehouse.root), "s2", "run", "--subject", "offsets"]
    assert main([*args, "--only", "900001", "--ring", "--yes"]) == 0
    assert seen["out"] == offsets_warehouse.offset_ring_vegetation_trend
    assert {p.extent for p in seen["projects"]} == {"offset_ring"}
    assert [p.project_id for p in seen["projects"]] == ["900001"]


def test_ring_needs_the_offsets_subject(
    warehouse: Paths,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    monkeypatch.setattr(s2_trend, "run", _no_run)
    assert main(["--data-root", str(warehouse.root), "s2", "run", "--ring", "--yes"]) == 2
    assert "--ring needs --subject offsets" in capsys.readouterr().err


def test_ring_run_without_yes_exits_2_and_writes_nothing(
    offsets_warehouse: Paths,
    no_network: None,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    monkeypatch.setattr(s2_trend, "run", _no_run)
    before = _listing(offsets_warehouse.root)
    root = str(offsets_warehouse.root)
    args = ["--data-root", root, "s2", "run", "--subject", "offsets", "--ring", "--full"]
    assert main(args) == 2
    assert DOWNLOAD_GATE_MESSAGE in capsys.readouterr().err
    assert _listing(offsets_warehouse.root) == before


def test_ring_is_not_an_estimate_option() -> None:
    with pytest.raises(SystemExit) as exc:
        main(["s2", "estimate", "--ring"])
    assert exc.value.code == 2


ABS_FIXTURE = Path(__file__).parent / "fixtures" / "abs-states" / "wa-response.json"
ABS_AS_OF = "2026-11-21"


def _ring_root(source: Paths, tmp_path: Path, *, east_edge: float | None = None) -> Paths:
    """A copied fixture root with an ABS WA snapshot; ``east_edge`` cuts it to a western box."""
    shutil.copytree(source.root, tmp_path / "root")
    paths = clear_ring_results(Paths(root=tmp_path / "root"))
    target = paths.abs_states_dir / ABS_AS_OF / "wa-boundary.json"
    target.parent.mkdir(parents=True)
    if east_edge is None:
        shutil.copyfile(ABS_FIXTURE, target)
        return paths
    response = json.loads(ABS_FIXTURE.read_text())
    ring = [[113.0, -36.0], [113.0, -12.0], [east_edge, -12.0], [east_edge, -36.0], [113.0, -36.0]]
    response["features"][0]["geometry"]["rings"] = [ring]
    target.write_text(json.dumps(response))
    return paths


def test_ring_land_fraction_writes_one_file_without_network(
    offsets_warehouse: Paths,
    tmp_path: Path,
    no_network: None,
    capsys: pytest.CaptureFixture[str],
) -> None:
    paths = _ring_root(offsets_warehouse, tmp_path)
    before = _listing(paths.root)
    assert main(["--data-root", str(paths.root), "s2", "ring-land-fraction"]) == 0
    after = _listing(paths.root)
    old = {name for name, _, _ in before}
    assert {name for name, _, _ in after} - old == {"curated/offset_ring_land_fraction.parquet"}
    assert old <= {name for name, _, _ in after}
    assert [row for row in before if row in after] == before
    out = capsys.readouterr().out
    assert (
        "source CRS EPSG:7844, operation CRS EPSG:3577, area unit ha, "
        f"boundary as_of {ABS_AS_OF}, ring width 500 m"
    ) in out
    assert "rings: 9, under 0.9: 0" in out
    assert re.search(r"^sites under 0\.99 land fraction: 0 \(lowest 1\.0000\)$", out, re.M)
    assert f"wrote {paths.offset_ring_land_fraction}" in out
    assert len(s2_trend.read_ring_land_fractions(paths)) == 9


def test_ring_land_fraction_lists_only_rings_under_the_threshold(
    offsets_warehouse: Paths,
    tmp_path: Path,
    no_network: None,
    capsys: pytest.CaptureFixture[str],
) -> None:
    paths = _ring_root(offsets_warehouse, tmp_path, east_edge=122.104)
    argv = ["--data-root", str(paths.root), "s2", "ring-land-fraction", "--threshold", "0.9"]
    assert main(argv) == 0
    out = capsys.readouterr().out
    table = s2_trend.read_ring_land_fractions(paths)
    low = table[table["land_fraction"] < 0.9].sort_values("land_fraction", kind="stable")
    assert 0 < len(low) < len(table)
    assert f"under 0.9: {len(low)}" in out
    rows = [line for line in out.splitlines() if re.fullmatch(r"\d+\s+\d\.\d{4}", line.strip())]
    assert [line.split()[0] for line in rows] == list(low["offset_id"])
    assert [line.split()[1] for line in rows] == [f"{x:.4f}" for x in low["land_fraction"]]
    table_lines = out.split("land_fraction\n", 1)[1].strip().splitlines()
    assert len(table_lines) == len(low)
    assert all(re.fullmatch(r"\d+\s+\d\.\d{4}", line.strip()) for line in table_lines)
    for word in ("proponent", "project_name", "project_number"):
        assert word not in out


@pytest.mark.parametrize("threshold", ["0", "1.5", "-0.1", "abc"])
def test_ring_land_fraction_threshold_outside_0_to_1_is_a_usage_error(threshold: str) -> None:
    with pytest.raises(SystemExit) as exc:
        main(["s2", "ring-land-fraction", "--threshold", threshold])
    assert exc.value.code == 2


def test_ring_land_fraction_accepts_a_threshold_of_one(
    offsets_warehouse: Paths, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    paths = _ring_root(offsets_warehouse, tmp_path)
    assert (
        main(["--data-root", str(paths.root), "s2", "ring-land-fraction", "--threshold", "1"]) == 0
    )
    assert "rings: 9, under 1:" in capsys.readouterr().out


def test_ring_land_fraction_without_a_boundary_names_the_ingest_command(
    offsets_warehouse: Paths, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    shutil.copytree(offsets_warehouse.root, tmp_path / "root")
    paths = clear_ring_results(Paths(root=tmp_path / "root"))
    assert main(["--data-root", str(paths.root), "s2", "ring-land-fraction"]) == 1
    captured = capsys.readouterr()
    assert "ingest abs-states" in captured.err
    assert not paths.offset_ring_land_fraction.exists()


def test_ring_land_fraction_has_no_subject_or_yes() -> None:
    args = build_parser().parse_args(["s2", "ring-land-fraction"])
    assert args.threshold == s2_trend.LAND_FRACTION_THRESHOLD
    assert not hasattr(args, "subject")
    assert not hasattr(args, "yes")


def _water_root(
    source: Paths, tmp_path: Path, *, write_ring: bool = True, write_land: bool = True
) -> Paths:
    """A copied fixture root with hand-written ring results and land fractions."""
    shutil.copytree(source.root, tmp_path / "root")
    paths = clear_ring_results(Paths(root=tmp_path / "root"))
    if write_land:
        fractions = {"900001": 1.0, "900002": 1.0, "900004": 0.5}
        land = pd.DataFrame(
            {
                "offset_id": list(fractions),
                "ring_area_ha": 100.0,
                "land_area_ha": [f * 100 for f in fractions.values()],
                "land_fraction": list(fractions.values()),
                "site_land_fraction": 1.0,
                "boundary_as_of": ABS_AS_OF,
                "source_crs": "EPSG:7844",
                "operation_crs": "EPSG:3577",
                "area_unit": "ha",
            },
            columns=list(s2_trend.RING_LAND_FRACTION_COLUMNS),
        )
        s2_trend.write_ring_land_fractions(paths, land)
    if write_ring:
        medians = {
            "900001": [-0.2, -0.3, -0.1, 0.2, -0.2],
            "900002": [0.5, 0.6, 0.4, 0.5, 0.6],
            "900004": [-0.2, -0.3, -0.1, 0.2, -0.2],
        }
        rows = [
            {
                "project_id": project_id,
                "year": 2019 + i,
                "extent": "offset_ring",
                "status": "ok",
                "ndvi_median": value,
            }
            for project_id, values in medians.items()
            for i, value in enumerate(values)
        ]
        paths.offset_ring_vegetation_trend.parent.mkdir(parents=True, exist_ok=True)
        pd.DataFrame(rows).to_parquet(paths.offset_ring_vegetation_trend, index=False)
    return paths


def _ring_water(paths: Paths, *extra: str) -> list[str]:
    return ["--data-root", str(paths.root), "s2", "ring-water", *extra]


@pytest.mark.usefixtures("no_network")
def test_ring_water_lists_the_flagged_ring_only(
    offsets_warehouse: Paths, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    paths = _water_root(offsets_warehouse, tmp_path)
    assert main(_ring_water(paths)) == 0
    out = capsys.readouterr().out
    assert (
        "source CRS EPSG:7844, operation CRS EPSG:3577, units NDVI unitless, "
        "land fraction 0 to 1" in out
    )
    assert (
        "rule: land fraction at or above 0.9, yearly ring NDVI median below 0 "
        "in at least 0.5 of fitted years" in out
    )
    assert "flagged rings: 1" in out
    assert "offset_id  land_fraction  fitted_years  low_years  median_ndvi" in out
    assert "900001  1.0000  5  4  -0.2000" in out
    assert "900002" not in out
    assert "900004" not in out
    for word in ("proponent", "project_name", "project_number"):
        assert word not in out


@pytest.mark.usefixtures("no_network")
def test_ring_water_writes_nothing(offsets_warehouse: Paths, tmp_path: Path) -> None:
    paths = _water_root(offsets_warehouse, tmp_path)
    duckdb_bytes = paths.duckdb.read_bytes()
    before = _listing(paths.root)
    assert main(_ring_water(paths)) == 0
    assert _listing(paths.root) == before
    assert paths.duckdb.read_bytes() == duckdb_bytes


@pytest.mark.usefixtures("no_network")
def test_ring_water_with_no_flagged_rings_prints_no_table(
    offsets_warehouse: Paths, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    paths = _water_root(offsets_warehouse, tmp_path)
    ring = pd.read_parquet(paths.offset_ring_vegetation_trend)
    ring["ndvi_median"] = ring["ndvi_median"].abs()
    ring.to_parquet(paths.offset_ring_vegetation_trend, index=False)
    assert main(_ring_water(paths)) == 0
    out = capsys.readouterr().out
    assert "flagged rings: 0" in out
    assert "offset_id  land_fraction" not in out


@pytest.mark.usefixtures("no_network")
def test_ring_water_without_ring_results_names_the_ring_run(
    offsets_warehouse: Paths, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    paths = _water_root(offsets_warehouse, tmp_path, write_ring=False)
    assert main(_ring_water(paths)) == 1
    assert "s2 run --subject offsets --ring" in capsys.readouterr().err


@pytest.mark.usefixtures("no_network")
def test_ring_water_without_land_fractions_names_ring_land_fraction(
    offsets_warehouse: Paths, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    paths = _water_root(offsets_warehouse, tmp_path, write_land=False)
    assert main(_ring_water(paths)) == 1
    assert "ring-land-fraction" in capsys.readouterr().err


@pytest.mark.usefixtures("no_network")
def test_ring_water_threshold_lowers_the_land_fraction_floor(
    offsets_warehouse: Paths, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    paths = _water_root(offsets_warehouse, tmp_path)
    assert main(_ring_water(paths, "--threshold", "0.3")) == 0
    out = capsys.readouterr().out
    assert "flagged rings: 2" in out
    assert "900001" in out
    assert "900004" in out
    assert "land fraction at or above 0.3," in out


@pytest.mark.usefixtures("no_network")
def test_ring_water_threshold_of_zero_is_a_usage_error(
    offsets_warehouse: Paths, tmp_path: Path
) -> None:
    paths = _water_root(offsets_warehouse, tmp_path)
    with pytest.raises(SystemExit) as raised:
        main(_ring_water(paths, "--threshold", "0"))
    assert raised.value.code == 2


def test_ring_water_has_no_subject_or_yes() -> None:
    args = build_parser().parse_args(["s2", "ring-water"])
    assert args.threshold == s2_trend.LAND_FRACTION_THRESHOLD
    assert not hasattr(args, "subject")
    assert not hasattr(args, "yes")
