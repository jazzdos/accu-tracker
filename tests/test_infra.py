"""Checks for the Terraform foundation in infra/.

Static checks always run. Checks that call terraform skip when terraform or a local provider
plugin directory is missing; they never download a provider (``init`` is run with
``-backend=false`` and ``-plugin-dir``).
"""

from __future__ import annotations

import base64
import binascii
import json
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
PUBLISHING_TEST: Final = INFRA / "tests" / "publishing.tftest.hcl"
ACCESS_TEST: Final = INFRA / "tests" / "access.tftest.hcl"
BASIC_AUTH_TEMPLATE: Final = INFRA / "functions" / "basic_auth.js.tftpl"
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


def variable_attributes(name: str) -> dict[str, str]:
    """``key = value`` lines inside ``variable "<name>" { ... }`` in infra/variables.tf."""
    text = (INFRA / "variables.tf").read_text()
    head = f'variable "{name}" {{'
    assert head in text, f"variable {name} is not declared in infra/variables.tf"
    block = text.split(head, 1)[1].split("\n}", 1)[0]
    pairs = (line.split("=", 1) for line in block.splitlines() if "=" in line)
    return {key.strip(): value.strip() for key, value in pairs}


def literal_basic_credentials(text: str) -> list[str]:
    """Tokens after "Basic " that decode as base64 to text containing user:password."""
    found: list[str] = []
    for token in re.findall(r"(?i)basic +([A-Za-z0-9+/]{4,}={0,2})", text):
        try:
            decoded = base64.b64decode(token, validate=True).decode("utf-8")
        except (binascii.Error, UnicodeDecodeError):
            continue
        if ":" in decoded:
            found.append(token)
    return found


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
    assert "terraform -chdir=infra test" in commands


def test_public_variable_defaults_to_private() -> None:
    attributes = variable_attributes("public")
    assert attributes["type"] == "bool"
    assert attributes["default"] == "false"


def test_basic_auth_variable_is_sensitive_without_default() -> None:
    attributes = variable_attributes("basic_auth_credentials")
    assert attributes["sensitive"] == "true"
    assert "default" not in attributes


def test_literal_credential_check_catches_a_planted_value() -> None:
    planted = base64.b64encode(b"someone:secret").decode()
    assert literal_basic_credentials(f'value === "Basic {planted}"') == [planted]
    assert literal_basic_credentials('Basic realm="accu-tracker"') == []
    assert literal_basic_credentials('"Basic ${credentials_base64}"') == []


def test_no_literal_credential_in_infra() -> None:
    """The story's ``git grep -n -i -E 'authorization|basic ' infra``, untracked files included."""
    proc = subprocess.run(
        ["git", "grep", "--untracked", "-n", "-i", "-E", "authorization|basic ", "--", "infra"],
        cwd=ROOT,
        capture_output=True,
        text=True,
        check=False,
    )
    assert proc.returncode in (0, 1), proc.stderr
    assert literal_basic_credentials(proc.stdout) == [], proc.stdout


def test_basic_auth_template_takes_the_credential_from_templatefile() -> None:
    template = BASIC_AUTH_TEMPLATE.read_text()
    assert template.count("${") == 1
    assert "${credentials_base64}" in template
    assert "%{" not in template
    cloudfront_tf = (INFRA / "cloudfront.tf").read_text()
    assert "templatefile(" in cloudfront_tf
    assert "base64encode(var.basic_auth_credentials)" in cloudfront_tf


def test_publishing_tftest_covers_both_values_of_public() -> None:
    text = PUBLISHING_TEST.read_text()
    for snippet in (
        'mock_provider "aws"',
        "override_during = plan",
        'run "private"',
        "public = false",
        'run "public"',
        "public = true",
    ):
        assert snippet in text, snippet
    commands = [
        line.split("=", 1)[1].strip()
        for line in text.splitlines()
        if line.strip().startswith("command")
    ]
    assert commands == ["plan", "plan", "plan"]


def test_no_access_key_resource_in_infra() -> None:
    """Terraform must not create an access key; the uploader's key is made by hand."""
    proc = subprocess.run(
        ["git", "grep", "--untracked", "-n", "aws_iam_access_key", "--", "infra"],
        cwd=ROOT,
        capture_output=True,
        text=True,
        check=False,
    )
    assert proc.returncode == 1, proc.stdout + proc.stderr
    assert proc.stdout == ""


def test_create_oidc_provider_defaults_to_true() -> None:
    attributes = variable_attributes("create_oidc_provider")
    assert attributes["type"] == "bool"
    assert attributes["default"] == "true"


def test_alert_email_variable_is_a_string_without_default() -> None:
    attributes = variable_attributes("alert_email")
    assert attributes["type"] == "string"
    assert "default" not in attributes


def test_outputs_declare_the_deploy_inputs() -> None:
    text = (INFRA / "outputs.tf").read_text()
    declared = set(re.findall(r'^output "([^"]+)"', text, flags=re.MULTILINE))
    assert {"deploy_role_arn", "site_bucket", "distribution_id", "distribution_domain"} <= declared


def test_budget_is_five_usd_monthly_and_emails_the_variable() -> None:
    text = (INFRA / "budget.tf").read_text()
    assert re.search(r'limit_amount\s*=\s*"5"', text)
    assert re.search(r'limit_unit\s*=\s*"USD"', text)
    assert re.search(r'time_unit\s*=\s*"MONTHLY"', text)
    assert "var.alert_email" in text


def test_access_tftest_covers_both_oidc_cases_with_plan_only() -> None:
    text = ACCESS_TEST.read_text()
    for snippet in (
        'mock_provider "aws"',
        "override_during = plan",
        'run "access"',
        'run "reuse_existing_oidc_provider"',
        "create_oidc_provider = false",
        "repo:jazzdos@33918812/accu-tracker@1438708517:ref:refs/heads/main",
    ):
        assert snippet in text, snippet
    commands = [
        line.split("=", 1)[1].strip()
        for line in text.splitlines()
        if line.strip().startswith("command")
    ]
    assert commands
    assert set(commands) == {"plan"}


def test_no_email_address_in_infra() -> None:
    """Only the mock address may appear under infra/, tracked or not."""
    listing = subprocess.run(
        ["git", "ls-files", "--cached", "--others", "--exclude-standard", "infra"],
        cwd=ROOT,
        capture_output=True,
        text=True,
        check=True,
    )
    pattern = re.compile(r"[A-Za-z0-9._%+-]+@[A-Za-z0-9-]+\.[A-Za-z0-9.-]+")
    found: list[str] = []
    for name in listing.stdout.splitlines():
        path = ROOT / name
        if ".terraform" in path.parts or not path.is_file():
            continue
        for match in pattern.findall(path.read_text(errors="replace")):
            if match != "mock@example.invalid":
                found.append(f"{name}: {match}")
    assert found == []


@pytest.fixture(scope="session")
def node() -> str:
    path = shutil.which("node")
    if path is None:
        pytest.skip("node is not on PATH")
    return path


def test_basic_auth_function_challenges_unless_the_header_matches(node: str) -> None:
    good = base64.b64encode(b"viewer:correct").decode()
    wrong = base64.b64encode(b"viewer:wrong").decode()
    code = BASIC_AUTH_TEMPLATE.read_text().replace("${credentials_base64}", good)

    def event(header: str | None) -> dict[str, object]:
        headers = {} if header is None else {"authorization": {"value": header}}
        return {"request": {"uri": "/data/manifest.json", "headers": headers}}

    cases = [event(None), event(f"Basic {wrong}"), event(good), event(f"Basic {good}")]
    script = code + "\n" + f"console.log(JSON.stringify({json.dumps(cases)}.map(handler)));"
    proc = subprocess.run([node, "-e", script], capture_output=True, text=True, check=False)
    assert_ok(proc)
    missing, wrong_password, no_scheme, right = json.loads(proc.stdout)
    for response in (missing, wrong_password, no_scheme):
        assert response["statusCode"] == 401
        assert response["headers"]["www-authenticate"]["value"].startswith("Basic realm=")
    assert right == cases[3]["request"]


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


# (id, file, text, replacement, which occurrence of text to replace)
INFRA_MUTATIONS: Final = (
    (
        "data-bucket-public-acls",
        "s3.tf",
        "block_public_acls       = true",
        "block_public_acls       = false",
        1,
    ),
    ("data-versioning", "s3.tf", 'status = "Enabled"', 'status = "Suspended"', 0),
    (
        "data-origin-without-oac",
        "cloudfront.tf",
        "origin_access_control_id = aws_cloudfront_origin_access_control.this.id",
        "",
        1,
    ),
    (
        "data-behaviour-to-site",
        "cloudfront.tf",
        "target_origin_id       = local.data_origin_id",
        "target_origin_id       = local.site_origin_id",
        1,
    ),
    (
        "default-behaviour-without-auth",
        "cloudfront.tf",
        "for_each = local.basic_auth_function_arns",
        "for_each = []",
        0,
    ),
    ("auth-function-when-public", "cloudfront.tf", "count = var.public ? 0 : 1", "count = 1", 0),
    ("site-policy-without-source-arn", "s3.tf", '"AWS:SourceArn"', '"AWS:SourceAccount"', 0),
    (
        "data-policy-extra-action",
        "s3.tf",
        'Action    = "s3:GetObject"',
        'Action    = ["s3:GetObject", "s3:ListBucket"]',
        1,
    ),
    (
        "uploader-extra-action",
        "iam.tf",
        'Action   = "s3:PutObject"',
        'Action   = ["s3:PutObject", "s3:DeleteObject"]',
        0,
    ),
    ("uploader-wrong-prefix", "iam.tf", '.arn}/data/*"', '.arn}/*"', 0),
    (
        "trust-any-branch",
        "iam.tf",
        "repo:jazzdos@33918812/accu-tracker@1438708517:ref:refs/heads/main",
        "repo:jazzdos@33918812/accu-tracker@1438708517:*",
        0,
    ),
    (
        "oidc-always-created",
        "iam.tf",
        "count = var.create_oidc_provider ? 1 : 0",
        "count = 1",
        0,
    ),
    ("deploy-wildcard-action", "iam.tf", '"s3:DeleteObject"', '"s3:*"', 0),
    ("budget-limit", "budget.tf", 'limit_amount = "5"', 'limit_amount = "50"', 0),
    ("budget-not-monthly", "budget.tf", 'time_unit    = "MONTHLY"', 'time_unit    = "ANNUALLY"', 0),
)


def replace_occurrence(text: str, old: str, new: str, occurrence: int) -> str:
    starts = [m.start() for m in re.finditer(re.escape(old), text)]
    assert len(starts) > occurrence, f"{old!r} occurs {len(starts)} times"
    at = starts[occurrence]
    return text[:at] + new + text[at + len(old) :]


@pytest.fixture(scope="module")
def infra_data_dir(
    terraform: str, plugin_dir: Path, tmp_path_factory: pytest.TempPathFactory
) -> Path:
    """A TF_DATA_DIR initialised for infra/; copies of infra/ reuse it (same lock file)."""
    data_dir = tmp_path_factory.mktemp("tfdata-infra-test")
    init = run_tf(
        terraform,
        ["-chdir=infra", "init", "-backend=false", f"-plugin-dir={plugin_dir}"],
        data_dir,
    )
    assert_ok(init)
    return data_dir


def test_infra_terraform_test_passes(terraform: str, infra_data_dir: Path) -> None:
    proc = run_tf(terraform, ["-chdir=infra", "test"], infra_data_dir)
    assert_ok(proc)
    assert "7 passed, 0 failed" in strip_ansi(proc.stdout + proc.stderr)


@pytest.mark.parametrize(
    ("filename", "old", "new", "occurrence"),
    [mutation[1:] for mutation in INFRA_MUTATIONS],
    ids=[mutation[0] for mutation in INFRA_MUTATIONS],
)
def test_infra_test_fails_on_a_broken_config(
    terraform: str,
    infra_data_dir: Path,
    tmp_path: Path,
    filename: str,
    old: str,
    new: str,
    occurrence: int,
) -> None:
    copy = tmp_path / "infra"
    shutil.copytree(INFRA, copy, ignore=shutil.ignore_patterns(".terraform", "bootstrap"))
    target = copy / filename
    target.write_text(replace_occurrence(target.read_text(), old, new, occurrence))

    proc = run_tf(terraform, [f"-chdir={copy}", "test"], infra_data_dir)
    output = strip_ansi(proc.stdout + proc.stderr)
    assert proc.returncode == 1, output
    assert "Test assertion failed" in output, output
    assert "TERRAFORM CRASH" not in output, output
