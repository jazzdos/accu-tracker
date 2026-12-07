"""The dbt docs page that the site deploy builds (st-542c)."""

import os
import shutil
import subprocess
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
SCRIPT = ROOT / "scripts" / "build_dbt_docs.sh"


@pytest.fixture(scope="module")
def docs_page(tmp_path_factory: pytest.TempPathFactory) -> str:
    if shutil.which("dbt") is None:
        pytest.skip("dbt is not on PATH")
    work = tmp_path_factory.mktemp("dbt-docs")
    shutil.copytree(
        ROOT / "dbt",
        work / "dbt",
        ignore=shutil.ignore_patterns("target", "logs", "__pycache__", "*.duckdb"),
    )
    out = work / "site" / "docs" / "index.html"
    env = {k: v for k, v in os.environ.items() if k != "DBT_SEND_ANONYMOUS_USAGE_STATS"}
    env.pop("ACCU_TRACKER_DUCKDB", None)
    subprocess.run(
        ["sh", str(SCRIPT), "site/docs/index.html", "dbt"], cwd=work, env=env, check=True
    )
    assert out.is_file()
    return out.read_text(encoding="utf-8")


def test_script_is_executable_and_holds_the_command() -> None:
    assert os.access(SCRIPT, os.X_OK)
    text = SCRIPT.read_text()
    assert "dbt docs generate --static --empty-catalog" in text
    assert "DBT_SEND_ANONYMOUS_USAGE_STATS=false" in text


def test_page_documents_the_main_marts(docs_page: str) -> None:
    for model in (
        "model.accu_tracker.fct_vegetation_summary",
        "model.accu_tracker.fct_offset_vegetation_summary",
        "model.accu_tracker.fct_offset_surroundings",
        "model.accu_tracker.dim_project",
    ):
        assert model in docs_page, model


def test_page_sends_no_usage_tracking(docs_page: str) -> None:
    assert '"send_anonymous_usage_stats": false' in docs_page
    assert '"send_anonymous_usage_stats": true' not in docs_page


def test_page_holds_no_local_absolute_path(docs_page: str) -> None:
    for needle in (str(ROOT), str(Path.home()), "/private/", "/tmp/", "/home/runner"):
        assert needle not in docs_page, needle
    assert '"compiled_path": "target/compiled/' in docs_page
