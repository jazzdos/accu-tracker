"""Checks for the Terraform foundation in infra/.

Static checks always run. Checks that call terraform skip when terraform or a local provider
plugin directory is missing; they never download a provider (``init`` is run with
``-backend=false`` and ``-plugin-dir``).
"""

from __future__ import annotations

import os
import re
import shutil
import subprocess
from pathlib import Path
from typing import Final, NamedTuple

import pytest
import yaml

ROOT: Final = Path(__file__).resolve().parents[1]
INFRA: Final = ROOT / "infra"
BOOTSTRAP: Final = INFRA / "bootstrap"
PLUGIN_DIR_ENV: Final = "ACCU_TRACKER_TF_PLUGIN_DIR"

PUBLIC_ACCESS_SETTINGS: Final = (
    "block_public_acls",
    "block_public_policy",
    "ignore_public_acls",
    "restrict_public_buckets",
)


class InitialisedModule(NamedTuple):
    terraform: str
    chdir: str
    data_dir: Path
    proc: subprocess.CompletedProcess[str]


def default_plugin_dir() -> Path:
    return Path.home() / "Documents" / "swan-wetland-change" / "infra" / ".terraform" / "providers"


def is_ignored(path: str) -> bool:
    return subprocess.run(["git", "check-ignore", "-q", path], cwd=ROOT).returncode == 0


def run_tf(
    terraform: str, args: list[str], data_dir: Path | None = None
) -> subprocess.CompletedProcess[str]:
    env = {**os.environ, "TF_IN_AUTOMATION": "1", "TF_INPUT": "0"}
    if data_dir is not None:
        env["TF_DATA_DIR"] = str(data_dir)
    return subprocess.run(
        [terraform, *args], cwd=ROOT, capture_output=True, text=True, check=False, env=env
    )


def assert_ok(proc: subprocess.CompletedProcess[str]) -> None:
    assert proc.returncode == 0, proc.stdout + proc.stderr


def strip_ansi(text: str) -> str:
    return re.sub(r"\x1b\[[0-9;]*m", "", text)


# Static checks


def test_versions_pin_terraform_and_aws() -> None:
    text = (INFRA / "versions.tf").read_text()
    for pattern in (
        r'required_version\s*=\s*">= 1\.15"',
        r'version\s*=\s*"= 5\.100\.0"',
        r'source\s*=\s*"hashicorp/aws"',
        r"use_lockfile\s*=\s*true",
        r'region\s*=\s*"ap-southeast-2"',
        r'profile\s*=\s*"accu-tracker-tf"',
        r'backend "s3"',
    ):
        assert re.search(pattern, text), pattern


@pytest.mark.parametrize("directory", [INFRA, BOOTSTRAP], ids=["infra", "bootstrap"])
def test_lock_files_match_the_exact_pin(directory: Path) -> None:
    text = (directory / ".terraform.lock.hcl").read_text()
    assert 'provider "registry.terraform.io/hashicorp/aws"' in text
    assert re.search(r'version\s*=\s*"5\.100\.0"', text)
    assert re.search(r'constraints\s*=\s*"5\.100\.0"', text)


def test_bootstrap_defines_a_locked_down_state_bucket() -> None:
    main_tf = (BOOTSTRAP / "main.tf").read_text()
    for resource in (
        "aws_s3_bucket",
        "aws_s3_bucket_versioning",
        "aws_s3_bucket_public_access_block",
        "aws_s3_bucket_server_side_encryption_configuration",
    ):
        assert re.search(rf'resource "{resource}" "state"', main_tf), resource
    assert re.search(r'status\s*=\s*"Enabled"', main_tf)
    for setting in PUBLIC_ACCESS_SETTINGS:
        assert re.search(rf"{setting}\s*=\s*true", main_tf), setting

    test_hcl = (BOOTSTRAP / "tests" / "state_bucket.tftest.hcl").read_text()
    assert 'mock_provider "aws"' in test_hcl
    assert "command = plan" in test_hcl
    assert "Enabled" in test_hcl
    for setting in PUBLIC_ACCESS_SETTINGS:
        assert setting in test_hcl, setting


def test_gitignore_covers_terraform_artifacts() -> None:
    for path in (
        "infra/.terraform/providers",
        "infra/bootstrap/.terraform/x",
        "infra/terraform.tfstate",
        "infra/terraform.tfstate.backup",
        "infra/bootstrap/terraform.tfstate",
        "infra/prod.tfvars",
    ):
        assert is_ignored(path), path
    for path in (
        "infra/prod.tfvars.example",
        "infra/.terraform.lock.hcl",
        "infra/bootstrap/.terraform.lock.hcl",
    ):
        assert not is_ignored(path), path


def test_ci_has_a_terraform_job() -> None:
    workflow = yaml.safe_load((ROOT / ".github" / "workflows" / "ci.yml").read_text())
    jobs = workflow["jobs"]
    assert "test" in jobs
    steps = jobs["terraform"]["steps"]
    assert any(step.get("uses", "").startswith("hashicorp/setup-terraform@") for step in steps)
    commands = "\n".join(step.get("run", "") for step in steps)
    assert "terraform fmt -check -recursive infra" in commands
    assert "-backend=false" in commands
    assert "validate" in commands


# Checks that call terraform


@pytest.fixture(scope="session")
def terraform() -> str:
    path = shutil.which("terraform")
    if path is None:
        pytest.skip("terraform is not on PATH")
    return path


@pytest.fixture(scope="session")
def plugin_dir() -> Path:
    path = Path(os.environ.get(PLUGIN_DIR_ENV) or default_plugin_dir())
    if not path.is_dir():
        pytest.skip(f"provider plugin dir {path} is missing; set {PLUGIN_DIR_ENV}")
    return path


def test_fmt_is_clean(terraform: str) -> None:
    assert_ok(run_tf(terraform, ["fmt", "-check", "-recursive", "infra"]))


@pytest.fixture(
    scope="module", params=["infra", "infra/bootstrap"], ids=["infra", "infra/bootstrap"]
)
def initialised(
    request: pytest.FixtureRequest,
    terraform: str,
    plugin_dir: Path,
    tmp_path_factory: pytest.TempPathFactory,
) -> InitialisedModule:
    chdir: str = request.param
    data_dir = tmp_path_factory.mktemp("tfdata")
    proc = run_tf(
        terraform,
        [f"-chdir={chdir}", "init", "-backend=false", f"-plugin-dir={plugin_dir}"],
        data_dir,
    )
    assert_ok(proc)
    return InitialisedModule(terraform, chdir, data_dir, proc)


def test_init_reads_only_the_local_plugin_dir(initialised: InitialisedModule) -> None:
    output = strip_ansi(initialised.proc.stdout + initialised.proc.stderr)
    assert "Installing hashicorp/aws v5.100.0" in output
    assert "Finding" not in output


def test_validate_passes(initialised: InitialisedModule) -> None:
    proc = run_tf(
        initialised.terraform, [f"-chdir={initialised.chdir}", "validate"], initialised.data_dir
    )
    assert_ok(proc)


def test_bootstrap_terraform_test_passes(
    terraform: str, plugin_dir: Path, tmp_path_factory: pytest.TempPathFactory
) -> None:
    data_dir = tmp_path_factory.mktemp("tfdata-bootstrap-test")
    init = run_tf(
        terraform,
        ["-chdir=infra/bootstrap", "init", "-backend=false", f"-plugin-dir={plugin_dir}"],
        data_dir,
    )
    assert_ok(init)
    proc = run_tf(terraform, ["-chdir=infra/bootstrap", "test"], data_dir)
    assert_ok(proc)
    assert "1 passed" in strip_ansi(proc.stdout + proc.stderr)


def test_bootstrap_test_fails_when_a_public_access_setting_is_false(
    terraform: str, plugin_dir: Path, tmp_path: Path
) -> None:
    copy = tmp_path / "bootstrap"
    shutil.copytree(BOOTSTRAP, copy, ignore=shutil.ignore_patterns(".terraform"))
    main_tf = copy / "main.tf"
    original = main_tf.read_text()
    changed = re.sub(r"block_public_acls\s*=\s*true", "block_public_acls = false", original)
    assert changed != original
    main_tf.write_text(changed)

    data_dir = tmp_path / "tfdata"
    init = run_tf(
        terraform,
        [f"-chdir={copy}", "init", "-backend=false", f"-plugin-dir={plugin_dir}"],
        data_dir,
    )
    assert_ok(init)
    proc = run_tf(terraform, [f"-chdir={copy}", "test"], data_dir)
    assert proc.returncode != 0, proc.stdout + proc.stderr
