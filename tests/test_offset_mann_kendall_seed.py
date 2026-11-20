"""The Mann-Kendall null seed, its generator and its completeness test."""

import importlib.util
import itertools
import math
import shutil
from pathlib import Path
from types import ModuleType

import duckdb
import numpy as np
import pytest
from scipy.stats import kendalltau

from accu_tracker.config import Paths
from accu_tracker.snapshots import PROJECT_DIR, DbtError, run_dbt

GENERATOR = PROJECT_DIR / "seeds" / "make_offset_mann_kendall_null.py"
SEED_CSV = PROJECT_DIR / "seeds" / "offset_mann_kendall_null.csv"
ACCU_SEED_CSV = PROJECT_DIR / "seeds" / "mann_kendall_null.csv"
SINGULAR = "assert_offset_mann_kendall_null_is_complete"
SIZES = range(4, 11)


def _load_generator() -> ModuleType:
    spec = importlib.util.spec_from_file_location("make_offset_mann_kendall_null", GENERATOR)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


@pytest.fixture(scope="module")
def generator() -> ModuleType:
    return _load_generator()


def test_the_committed_seed_equals_the_regenerated_one(generator: ModuleType) -> None:
    assert generator.render() == SEED_CSV.read_text()


def test_the_accu_seed_equals_the_regenerated_one_and_the_offsets_seed(
    generator: ModuleType,
) -> None:
    assert ACCU_SEED_CSV.read_bytes() == SEED_CSV.read_bytes()
    assert generator.render() == ACCU_SEED_CSV.read_text()


def test_main_without_out_writes_both_seeds(
    generator: ModuleType, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(generator, "SEED_DIR", tmp_path)
    assert generator.main([]) == 0
    assert sorted(path.name for path in tmp_path.iterdir()) == [
        "mann_kendall_null.csv",
        "offset_mann_kendall_null.csv",
    ]
    for path in tmp_path.iterdir():
        assert path.read_text() == generator.render()


def test_main_writes_render_to_the_out_path(generator: ModuleType, tmp_path: Path) -> None:
    out = tmp_path / "x.csv"
    assert generator.main(["--out", str(out)]) == 0
    assert out.read_text() == generator.render()


@pytest.mark.parametrize("n", SIZES)
def test_counts_cover_every_ordering_symmetrically(generator: ModuleType, n: int) -> None:
    counts = generator.counts(n)
    top = n * (n - 1) // 2
    assert sum(counts.values()) == math.factorial(n)
    assert sorted(counts) == list(range(-top, top + 1, 2))
    assert all(counts[s] == counts[-s] for s in counts)
    assert counts[top] == 1


@pytest.mark.parametrize("n", SIZES)
def test_seed_p_equals_the_exact_scipy_p(generator: ModuleType, n: int) -> None:
    counts = generator.counts(n)
    series = [np.arange(n)]
    series += [np.random.default_rng(seed).permutation(n) for seed in (1, 2, 3)]
    for values in series:
        s = sum(int(np.sign(values[j] - values[i])) for i, j in itertools.combinations(range(n), 2))
        p = sum(c for key, c in counts.items() if abs(key) >= abs(s)) / math.factorial(n)
        expected = kendalltau(range(n), values).pvalue
        assert p == pytest.approx(expected, abs=1e-12), (n, list(values))


def test_the_built_seed_table_has_the_expected_shape(
    offsets_query: duckdb.DuckDBPyConnection,
) -> None:
    row = offsets_query.execute(
        "select count(*), sum(permutations) from seeds.offset_mann_kendall_null"
    ).fetchone()
    assert row == (168, 4037904)
    described = offsets_query.execute("describe seeds.offset_mann_kendall_null").fetchall()
    types = [r[1] for r in described]
    assert types == ["INTEGER", "INTEGER", "BIGINT"]


def test_the_completeness_test_passes_then_fails_on_a_missing_row(
    offsets_warehouse: Paths, tmp_path: Path
) -> None:
    root = tmp_path / "copy"
    shutil.copytree(offsets_warehouse.root, root)
    paths = Paths(root=root)
    run_dbt(["test", "--select", SINGULAR], paths=paths)
    con = duckdb.connect(str(paths.duckdb))
    try:
        con.execute("delete from seeds.offset_mann_kendall_null where n = 7 and s = 3")
    finally:
        con.close()
    with pytest.raises(DbtError):
        run_dbt(["test", "--select", SINGULAR], paths=paths)
