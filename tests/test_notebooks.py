from pathlib import Path

import matplotlib
import nbformat
import pytest

from accu_tracker.config import DATA_ENV, Paths
from notebooks import make_notebooks

NOTEBOOKS = Path(__file__).resolve().parents[1] / "notebooks"
HEADINGS = [
    "## Introduction",
    "## Overview of the task",
    "## Setup and data download",
    "## Procedure",
    "## Sources",
]


@pytest.mark.parametrize(
    "name",
    [
        "01-explore.ipynb",
        "02-report.ipynb",
        "04-v5-trend-accuracy.ipynb",
        "05-v1-register-check.ipynb",
        "06-v4-surroundings.ipynb",
    ],
)
def test_notebook_follows_the_module_skeleton(name: str) -> None:
    nb = nbformat.read(NOTEBOOKS / name, as_version=4)
    nbformat.validate(nb)
    text = "\n".join(cell.source for cell in nb.cells if cell.cell_type == "markdown")
    positions = [text.find(heading) for heading in HEADINGS]
    assert all(p >= 0 for p in positions), dict(zip(HEADINGS, positions, strict=True))
    assert positions == sorted(positions)
    assert all(cell.outputs == [] for cell in nb.cells if cell.cell_type == "code")
    assert "EPSG:7844" in text and "EPSG:3577" in text
    assert "Creative Commons Attribution 4.0" in text


def test_generator_reproduces_the_committed_notebooks(tmp_path: Path) -> None:
    make_notebooks.write_all(tmp_path)
    for name in (
        "01-explore.ipynb",
        "02-report.ipynb",
        "04-v5-trend-accuracy.ipynb",
        "05-v1-register-check.ipynb",
        "06-v4-surroundings.ipynb",
    ):
        assert (tmp_path / name).read_text() == (NOTEBOOKS / name).read_text(), name


@pytest.mark.parametrize("name", ["01-explore.ipynb", "02-report.ipynb"])
def test_notebook_code_cells_run_against_the_warehouse(
    name: str, warehouse: Paths, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Exec the code cells in memory; the committed notebooks keep empty outputs."""
    import matplotlib.pyplot as plt

    matplotlib.use("Agg")
    monkeypatch.setenv("MPLBACKEND", "Agg")
    monkeypatch.setenv(DATA_ENV, str(warehouse.root))
    nb = nbformat.read(NOTEBOOKS / name, as_version=4)
    namespace: dict[str, object] = {"__name__": "__notebook__"}
    try:
        for index, cell in enumerate(nb.cells):
            if cell.cell_type != "code":
                continue
            try:
                exec(compile(cell.source, f"{name}[cell {index}]", "exec"), namespace)
            except Exception as exc:
                raise AssertionError(f"{name} cell {index} failed: {exc!r}") from exc
    finally:
        plt.close("all")
