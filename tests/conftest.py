"""Shared fixtures. ``warehouse`` builds the whole pipeline once per session on the fixture root."""

from __future__ import annotations

from collections.abc import Iterator

import duckdb
import pytest

from accu_tracker.boundaries import curate
from accu_tracker.cli import main
from accu_tracker.config import Paths
from accu_tracker.load import load_all
from accu_tracker.snapshots import build, snapshot_all
from tests.fixture_root import (
    BOUNDARIES_AS_OF,
    BOUNDARIES_FILENAME,
    REGISTER_SNAPSHOTS,
    build_fixture_root,
    write_boundary_zip,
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


@pytest.fixture
def query(warehouse: Paths) -> Iterator[duckdb.DuckDBPyConnection]:
    con = duckdb.connect(str(warehouse.duckdb), read_only=True)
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
