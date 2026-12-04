"""Shared fixtures. ``warehouse`` builds the whole pipeline once per session on the fixture root."""

from __future__ import annotations

import shutil
import socket
from collections.abc import Iterator
from pathlib import Path
from typing import Any

import duckdb
import pytest

from accu_tracker.boundaries import curate
from accu_tracker.cea import curate_cea
from accu_tracker.cli import main
from accu_tracker.config import Paths
from accu_tracker.load import load_all
from accu_tracker.offsets import curate_offset_accu_overlap, curate_offsets
from accu_tracker.snapshots import build, snapshot_all, snapshot_offsets
from tests.fixture_root import (
    BOUNDARIES_AS_OF,
    BOUNDARIES_FILENAME,
    OFFSET_RING_VEGETATION_CSV,
    OFFSET_VEGETATION_CSV,
    REGISTER_SNAPSHOTS,
    build_fixture_root,
    lay_offsets_snapshots,
    write_boundary_zip,
    write_ring_land_fraction_parquet,
    write_vegetation_parquet,
)


@pytest.fixture(scope="session")
def warehouse(tmp_path_factory: pytest.TempPathFactory) -> Paths:
    """Fixture root curated, loaded, snapshotted twice and built with every dbt test."""
    root = build_fixture_root(tmp_path_factory.mktemp("accu-data"))
    paths = Paths(root=root)
    zip_path = paths.raw / "boundaries" / BOUNDARIES_AS_OF / BOUNDARIES_FILENAME
    curate(zip_path, BOUNDARIES_AS_OF, paths.boundaries_parquet(BOUNDARIES_AS_OF))
    load_all(paths)
    snapshot_all(paths)
    build(paths)
    return paths


@pytest.fixture(scope="session")
def cea_paths(warehouse: Paths, tmp_path_factory: pytest.TempPathFactory) -> Paths:
    """A copy of ``warehouse`` whose data root also has the fixture CEA zip curated.

    The copy keeps ``curated/accu.duckdb``, so no dbt rerun is needed; only
    ``curated/cea.parquet`` is added.
    """
    root = tmp_path_factory.mktemp("accu-cea-paths") / "root"
    shutil.copytree(warehouse.root, root)
    cea_zip = root / "raw" / "cea" / "2026-11-01" / "EOP100754.zip"
    cea_zip.parent.mkdir(parents=True)
    shutil.copy(Path(__file__).parent / "fixtures" / "cea" / "EOP100754_CEA.zip", cea_zip)
    paths = Paths(root=root)
    curate_cea(paths)
    return paths


@pytest.fixture
def query(warehouse: Paths) -> Iterator[duckdb.DuckDBPyConnection]:
    con = duckdb.connect(str(warehouse.duckdb), read_only=True)
    try:
        yield con
    finally:
        con.close()


@pytest.fixture(scope="session")
def offsets_warehouse(tmp_path_factory: pytest.TempPathFactory) -> Paths:
    """Fixture root with both offsets snapshots curated, loaded, replayed and built."""
    root = build_fixture_root(tmp_path_factory.mktemp("accu-offsets"))
    paths = Paths(root=root)
    zip_path = paths.raw / "boundaries" / BOUNDARIES_AS_OF / BOUNDARIES_FILENAME
    curate(zip_path, BOUNDARIES_AS_OF, paths.boundaries_parquet(BOUNDARIES_AS_OF))
    as_ofs = ("2026-10-15", "2026-11-15")
    lay_offsets_snapshots(root, as_ofs)
    for as_of in as_ofs:
        curate_offsets(paths, as_of)
    curate_offset_accu_overlap(paths)
    write_vegetation_parquet(paths.offset_vegetation_trend, OFFSET_VEGETATION_CSV)
    write_vegetation_parquet(paths.offset_ring_vegetation_trend, OFFSET_RING_VEGETATION_CSV)
    write_ring_land_fraction_parquet(paths)
    load_all(paths)
    snapshot_all(paths)
    snapshot_offsets(paths)
    build(paths)
    return paths


@pytest.fixture
def offsets_query(offsets_warehouse: Paths) -> Iterator[duckdb.DuckDBPyConnection]:
    con = duckdb.connect(str(offsets_warehouse.duckdb), read_only=True)
    try:
        yield con
    finally:
        con.close()


@pytest.fixture(scope="session")
def pipeline(tmp_path_factory: pytest.TempPathFactory) -> Paths:
    """The same warehouse as ``warehouse``, built through the CLI from ``ingest --from-file`` on."""
    root = tmp_path_factory.mktemp("accu-cli")
    sources = root / "SOURCES.md"
    base = ["--data-root", str(root)]
    for as_of, csv_path in sorted(REGISTER_SNAPSHOTS.items()):
        args = ["ingest", "register", "--from-file", str(csv_path), "--as-of", as_of]
        assert main([*base, *args, "--sources", str(sources)]) == 0
    zip_path = write_boundary_zip(tmp_path_factory.mktemp("zip") / BOUNDARIES_FILENAME)
    args = ["ingest", "boundaries", "--from-file", str(zip_path), "--as-of", BOUNDARIES_AS_OF]
    assert main([*base, *args, "--sources", str(sources)]) == 0
    paths = Paths(root=root)
    write_vegetation_parquet(paths.vegetation_trend)
    for command in (["curate", "boundaries"], ["load"], ["dbt", "snapshot-all"], ["dbt", "build"]):
        assert main([*base, *command]) == 0, command
    return paths


@pytest.fixture
def no_network(monkeypatch: pytest.MonkeyPatch) -> None:
    def refuse(*args: Any, **kwargs: Any) -> None:
        raise AssertionError("network")

    monkeypatch.setattr(socket.socket, "connect", refuse)
    monkeypatch.setattr(socket.socket, "connect_ex", refuse)
    monkeypatch.setattr(socket, "create_connection", refuse)
