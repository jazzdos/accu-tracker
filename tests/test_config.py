from pathlib import Path

import pytest

from accu_tracker import config
from accu_tracker.config import DEFAULT_DATA_ROOT, Paths


def test_from_env_reads_the_data_root_variable(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    monkeypatch.setenv("ACCU_TRACKER_DATA", str(tmp_path))
    monkeypatch.delenv("ACCU_TRACKER_DUCKDB", raising=False)
    paths = Paths.from_env()
    assert paths.root == tmp_path
    assert paths.duckdb == tmp_path / "curated" / "accu.duckdb"
    assert paths.vegetation_trend == tmp_path / "curated" / "vegetation_trend.parquet"
    assert paths.boundaries_parquet("2026-09-17") == (
        tmp_path / "curated" / "boundaries" / "2026-09-17.parquet"
    )


def test_defaults_point_at_home_data(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("ACCU_TRACKER_DATA", raising=False)
    monkeypatch.delenv("ACCU_TRACKER_DUCKDB", raising=False)
    assert Paths.from_env().root == DEFAULT_DATA_ROOT
    assert DEFAULT_DATA_ROOT == Path.home() / "data" / "accu-tracker"


def test_explicit_arguments_beat_the_environment(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    monkeypatch.setenv("ACCU_TRACKER_DATA", "/nowhere")
    monkeypatch.setenv("ACCU_TRACKER_DUCKDB", "/nowhere/x.duckdb")
    paths = Paths.from_env(root=tmp_path, duckdb=tmp_path / "db.duckdb")
    assert paths.root == tmp_path
    assert paths.duckdb == tmp_path / "db.duckdb"


def test_register_snapshots_are_sorted_and_need_the_file(tmp_path: Path) -> None:
    paths = Paths(root=tmp_path)
    for as_of in ("2026-11-20", "2026-10-20"):
        folder = tmp_path / "raw" / "register" / as_of
        folder.mkdir(parents=True)
        (folder / "accu-scheme-project-register.csv").write_text("x")
    (tmp_path / "raw" / "register" / "2026-09-01").mkdir()  # no file: ignored
    assert [as_of for as_of, _ in paths.register_snapshots()] == ["2026-10-20", "2026-11-20"]
    assert paths.boundary_snapshots() == []


def test_ensure_layout_creates_the_five_subdirs(tmp_path: Path) -> None:
    paths = Paths(root=tmp_path / "data")
    paths.ensure_layout()
    assert sorted(p.name for p in (tmp_path / "data").iterdir()) == [
        "curated",
        "external",
        "interim",
        "raw",
        "reports",
    ]


def test_fetch_manifest_lives_under_the_data_root(tmp_path: Path) -> None:
    paths = Paths(root=tmp_path)
    assert paths.manifest_dir == tmp_path / "manifest"
    assert paths.fetch_manifest == tmp_path / "manifest" / "fetches.jsonl"


def test_module_docstring_lists_the_manifest() -> None:
    assert "manifest/fetches.jsonl" in (config.__doc__ or "")


def test_offset_vegetation_trend_sits_beside_the_accu_file(tmp_path: Path) -> None:
    paths = Paths(root=tmp_path)
    assert paths.offset_vegetation_trend == tmp_path / "curated" / "offset_vegetation_trend.parquet"
    assert paths.offset_vegetation_trend != paths.vegetation_trend


def test_offset_ring_vegetation_trend_has_its_own_file(tmp_path: Path) -> None:
    paths = Paths(root=tmp_path)
    assert (
        paths.offset_ring_vegetation_trend
        == tmp_path / "curated" / "offset_ring_vegetation_trend.parquet"
    )
    assert paths.offset_ring_vegetation_trend != paths.offset_vegetation_trend
    assert paths.offset_ring_vegetation_trend != paths.vegetation_trend
