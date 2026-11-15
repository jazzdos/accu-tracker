"""The real monthly steps on fixture data roots, with a fake WA service."""

from __future__ import annotations

import dataclasses
import os
import shutil
from pathlib import Path

import duckdb
import pytest

from accu_tracker.boundaries import curate
from accu_tracker.config import Paths
from accu_tracker.monthly import OFFSETS_BUILD_MARKER, default_steps, run_monthly
from tests.fixture_root import build_fixture_root
from tests.offsets_service import FakeService
from tests.test_monthly import make_fetch, make_steps, routed_fetch

OFFSETS_TABLES = ("raw.offsets_rows", "raw.offset_geometry", "marts.dim_offset")


def table_names(paths: Paths) -> set[str]:
    con = duckdb.connect(str(paths.duckdb), read_only=True)
    try:
        rows = con.execute(
            "select table_schema || '.' || table_name from information_schema.tables"
        ).fetchall()
    finally:
        con.close()
    return {row[0] for row in rows}


def table_rows(paths: Paths, table: str) -> list[tuple[object, ...]]:
    con = duckdb.connect(str(paths.duckdb), read_only=True)
    try:
        return con.execute(f"select * from {table} order by all").fetchall()
    finally:
        con.close()


def test_corrupt_offsets_file_does_not_stop_the_accu_load_or_build(tmp_path: Path) -> None:
    root = build_fixture_root(tmp_path / "data")
    paths = Paths(root=root)
    curate(
        paths.raw / "boundaries" / "2026-09-17" / "accu_projectareas.zip",
        "2026-09-17",
        paths.boundaries_parquet("2026-09-17"),
    )
    bad = paths.offsets_rows_parquet("2026-10-15")
    bad.parent.mkdir(parents=True, exist_ok=True)
    bad.write_bytes(b"not a parquet file")
    for flag in (False, True):
        steps = default_steps(paths, sources_md=tmp_path / "S.md", offsets=flag)
        steps.load()
        steps.dbt_snapshot_all()
        steps.dbt_build()
        names = table_names(paths)
        assert "marts.dim_project" in names
        assert "raw.offsets_rows" not in names
        assert "marts.dim_offset" not in names


@pytest.mark.parametrize("failure", ["service down", "count mismatch"])
def test_offsets_ingest_failure_adds_no_snapshot_and_leaves_offsets_tables_unchanged(
    tmp_path: Path, offsets_warehouse: Paths, failure: str
) -> None:
    shutil.copytree(offsets_warehouse.root, tmp_path / "data")
    paths = Paths(root=tmp_path / "data")
    listing = sorted(os.listdir(paths.offsets_dir))
    before = {table: table_rows(paths, table) for table in OFFSETS_TABLES}

    def down(url: str) -> tuple[bytes, dict[str, str]]:
        raise OSError("service down")

    offsets_fetch = down if failure == "service down" else FakeService.sliced(count=99)
    steps = dataclasses.replace(
        make_steps(tmp_path, []),
        offsets=default_steps(paths, sources_md=tmp_path / "S.md", offsets=True).offsets,
    )
    lines: list[str] = []
    code = run_monthly(
        paths,
        fetch=routed_fetch([], offsets_fetch, make_fetch([])),
        steps=steps,
        out=lines.append,
    )
    assert code == 4
    assert any("ingest offsets" in line and "offsets failed" in line for line in lines)
    assert sorted(os.listdir(paths.offsets_dir)) == listing
    assert {table: table_rows(paths, table) for table in OFFSETS_TABLES} == before


def test_offsets_steps_build_then_skip_an_identical_rerun(tmp_path: Path, warehouse: Paths) -> None:
    shutil.copytree(warehouse.root, tmp_path / "data")
    paths = Paths(root=tmp_path / "data")
    offsets = default_steps(paths, sources_md=tmp_path / "S.md", offsets=True).offsets
    steps = dataclasses.replace(make_steps(tmp_path, []), offsets=offsets)

    first: list[str] = []
    code = run_monthly(
        paths,
        fetch=routed_fetch([], FakeService.sliced(), make_fetch([])),
        steps=steps,
        out=first.append,
    )
    assert code == 0
    assert "monthly: offsets done" in first
    listing = sorted(os.listdir(paths.offsets_dir))
    assert len(listing) == 1
    assert (paths.manifest_dir / OFFSETS_BUILD_MARKER).is_file()
    con = duckdb.connect(str(paths.duckdb), read_only=True)
    try:
        count = con.execute("select count(*) from marts.dim_offset").fetchone()
    finally:
        con.close()
    assert count is not None and count[0] > 0

    second: list[str] = []
    code = run_monthly(
        paths,
        fetch=routed_fetch([], FakeService.sliced(), make_fetch([])),
        steps=steps,
        out=second.append,
    )
    assert code == 0
    assert sorted(os.listdir(paths.offsets_dir)) == listing
    assert len([line for line in second if "offsets unchanged" in line]) == 1
    assert "monthly: curate offsets" not in second
