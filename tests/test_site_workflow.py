import re
from pathlib import Path
from typing import Any, Final

import yaml

ROOT = Path(__file__).resolve().parents[1]
WORKFLOW_PATH = ROOT / ".github" / "workflows" / "site.yml"
NOT_UPLOADED: Final = frozenset({"README.md", "config.local.js"})
STATIC_KEY_NAMES: Final = frozenset({"aws-access-key-id", "aws-secret-access-key"})


def _text() -> str:
    return WORKFLOW_PATH.read_text()


def _workflow() -> dict[Any, Any]:
    loaded = yaml.safe_load(_text())
    assert isinstance(loaded, dict)
    return loaded


def _steps() -> list[dict[str, Any]]:
    return list(_workflow()["jobs"]["deploy"]["steps"])


def _aws_step() -> dict[str, Any]:
    matches = [
        step
        for step in _steps()
        if step.get("uses", "").startswith("aws-actions/configure-aws-credentials@")
    ]
    assert len(matches) == 1
    return matches[0]


def _index_of(needle: str) -> int:
    for index, step in enumerate(_steps()):
        if needle in step.get("run", ""):
            return index
    raise AssertionError(f"no step runs {needle!r}")


def _config_step() -> dict[str, Any]:
    return _steps()[_index_of("site/config.js")]


def test_triggers_are_push_to_main_on_site_paths_and_manual() -> None:
    workflow = _workflow()
    assert workflow["name"] == "site"
    triggers = workflow.get("on", workflow.get(True))
    assert triggers["push"]["branches"] == ["main"]
    assert "site/**" in triggers["push"]["paths"]
    assert "dbt/**" in triggers["push"]["paths"]
    assert "scripts/build_dbt_docs.sh" in triggers["push"]["paths"]
    assert "workflow_dispatch" in triggers


def test_permissions_are_exactly_oidc_and_read() -> None:
    assert _workflow()["permissions"] == {"id-token": "write", "contents": "read"}


def test_deploys_are_serialised_without_cancelling_a_running_one() -> None:
    assert _workflow()["concurrency"] == {"group": "site-deploy", "cancel-in-progress": False}


def test_workflow_has_no_static_aws_keys() -> None:
    text = _text().lower()
    for name in STATIC_KEY_NAMES:
        assert name not in text
    for step in _steps():
        for section in ("with", "env"):
            keys = {str(key).lower() for key in step.get(section, {})}
            assert not keys & STATIC_KEY_NAMES


def test_every_action_is_pinned_and_the_aws_credentials_action_is_used() -> None:
    uses = [step["uses"] for step in _steps() if "uses" in step]
    assert uses
    for reference in uses:
        assert re.fullmatch(r"[\w.-]+/[\w./-]+@[\w.-]+", reference), reference
    assert any(ref.startswith("aws-actions/configure-aws-credentials@") for ref in uses)


def test_aws_step_assumes_the_deploy_role_in_sydney() -> None:
    settings = _aws_step()["with"]
    assert settings["role-to-assume"] == "${{ vars.AWS_DEPLOY_ROLE_ARN }}"
    assert settings["aws-region"] == "ap-southeast-2"


def test_workflow_references_only_repository_variables_and_the_arcgis_secret() -> None:
    text = _text()
    assert "${{ vars.SITE_BUCKET }}" in text
    assert "${{ vars.DISTRIBUTION_ID }}" in text
    assert "${{ secrets.ARCGIS_API_KEY }}" in text
    assert set(re.findall(r"secrets\.(\w+)", text)) == {"ARCGIS_API_KEY"}
    assert not re.search(r"(?<!\d)\d{12}(?!\d)", text)
    assert "arn:aws" not in text


def test_config_step_passes_the_secret_through_env_and_writes_the_documented_format() -> None:
    step = _config_step()
    assert step["env"] == {"ARCGIS_API_KEY": "${{ secrets.ARCGIS_API_KEY }}"}
    assert "${{" not in step["run"]
    assert "window.ACCU_TRACKER_CONFIG = { arcgisApiKey:" in step["run"]
    assert "exit 1" in step["run"]


def test_sync_excludes_local_files_and_runs_after_credentials_and_config() -> None:
    sync_index = _index_of("aws s3 sync")
    command = _steps()[sync_index]["run"]
    assert 'site/ "s3://${{ vars.SITE_BUCKET }}"' in command
    for flag in ('--exclude "data/*"', '--exclude "config.local.js"', '--exclude "README.md"'):
        assert flag in command, flag
    assert "--delete" in command
    assert _steps().index(_aws_step()) < sync_index
    assert _steps().index(_config_step()) < sync_index


def test_invalidation_covers_every_deployed_file_and_never_uses_a_wildcard() -> None:
    command = _steps()[_index_of("aws cloudfront create-invalidation")]["run"]
    assert '--distribution-id "${{ vars.DISTRIBUTION_ID }}"' in command
    assert "--paths" in command
    paths = re.findall(r'"(/[^"]*)"', command.split("--paths", 1)[1])
    deployed = {
        f"/{entry.name}"
        for entry in (ROOT / "site").iterdir()
        if entry.is_file() and entry.name not in NOT_UPLOADED
    }
    assert {"/", "/index.html"} | deployed <= set(paths)
    for path in paths:
        assert path != "/*"
        assert not path.startswith("/data")


def test_docs_page_is_built_before_the_sync_with_pinned_dbt() -> None:
    build_index = _index_of("scripts/build_dbt_docs.sh site/docs/index.html")
    command = _steps()[build_index]["run"]
    assert 'pip install "dbt-core~=1.12.0" "dbt-duckdb~=1.11.0"' in command
    assert build_index < _index_of("aws s3 sync")
    python_steps = [
        index
        for index, step in enumerate(_steps())
        if step.get("uses", "").startswith("actions/setup-python@")
    ]
    assert len(python_steps) == 1
    assert python_steps[0] < build_index
    assert _steps()[python_steps[0]]["with"]["python-version"] == "3.12"


def test_invalidation_names_the_docs_page() -> None:
    command = _steps()[_index_of("aws cloudfront create-invalidation")]["run"]
    assert '"/docs/index.html"' in command


def test_deploy_is_the_only_job_and_starts_with_checkout_on_ubuntu() -> None:
    jobs = _workflow()["jobs"]
    assert list(jobs) == ["deploy"]
    assert jobs["deploy"]["runs-on"] == "ubuntu-latest"
    assert jobs["deploy"]["steps"][0]["uses"].startswith("actions/checkout@")
