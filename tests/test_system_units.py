"""Checks for the systemd unit templates in system/.

The units are templates: install.sh substitutes ``@ENV_PREFIX@``, ``@DATA_ROOT@``,
``@UPLOAD_BUCKET@`` and ``@DISTRIBUTION_ID@``. The push
URL for Uptime Kuma lives only in a credential file outside the repo, so no file under
system/ may contain a URL or token.
"""

from __future__ import annotations

import re
import shutil
import subprocess
from pathlib import Path
from typing import Final

import pytest

from tests.test_system_install import (
    PLACEHOLDER,
    make_home,
    run_install,
    unit_dir,
)
from tests.test_system_install import (
    SERVICE as SERVICE_NAME,
)

ROOT: Final = Path(__file__).resolve().parents[1]
SYSTEM: Final = ROOT / "system"
TIMER: Final = SYSTEM / "accu-tracker.timer"
SERVICE: Final = SYSTEM / "accu-tracker.service"

CALENDAR: Final = "*-*-02 04:30:00 UTC"
LOAD_CREDENTIAL: Final = "kuma-push-url:%h/.config/credstore/accu-tracker-kuma-push-url"
AWS_LOAD_CREDENTIAL: Final = "aws-uploader:%h/.config/credstore/accu-tracker-aws-uploader"
README: Final = SYSTEM / "README.md"
README_STRINGS: Final = (
    "--publish",
    "aws-uploader",
    "accu-tracker-aws-uploader",
    "AWS_SHARED_CREDENTIALS_FILE",
    "1Password",
    "Infra",
    "accu-tracker export && accu-tracker upload",
    "export ACCU_TRACKER_DATA=/mnt/data/accu-tracker",
)
SECRET_PATTERNS: Final = (r"https?://", r"/api/push/", r"(?i)token=")

type Unit = dict[str, dict[str, list[str]]]


def parse_unit(path: Path) -> Unit:
    """Parse a unit file into section -> key -> list of values."""
    unit: Unit = {}
    section = ""
    for raw_line in path.read_text().splitlines():
        line = raw_line.strip()
        if not line or line.startswith("#"):
            continue
        if line.startswith("[") and line.endswith("]"):
            section = line[1:-1]
            unit.setdefault(section, {})
            continue
        key, _, value = line.partition("=")
        unit.setdefault(section, {}).setdefault(key.strip(), []).append(value.strip())
    return unit


def system_files() -> list[Path]:
    return sorted(path for path in SYSTEM.rglob("*") if path.is_file())


def test_timer_runs_monthly_and_is_persistent() -> None:
    timer = parse_unit(TIMER)
    assert timer["Timer"]["OnCalendar"] == [CALENDAR]
    assert timer["Timer"]["Persistent"] == ["true"]
    assert timer["Install"]["WantedBy"] == ["timers.target"]


def test_service_waits_for_network_and_fires_failure_hook() -> None:
    service = parse_unit(SERVICE)
    assert service["Service"]["Type"] == ["oneshot"]
    assert "network-online.target" in service["Unit"]["After"]
    assert "network-online.target" in service["Unit"]["Wants"]
    assert service["Unit"]["OnFailure"] == ["media-failure@%p.service"]


def test_service_data_root_is_the_install_placeholder() -> None:
    environment = parse_unit(SERVICE)["Service"]["Environment"]
    data_roots = [value for value in environment if value.startswith("ACCU_TRACKER_DATA=")]
    assert data_roots == ["ACCU_TRACKER_DATA=@DATA_ROOT@"]


def test_service_exec_start_runs_monthly_under_timer_guard() -> None:
    exec_start = parse_unit(SERVICE)["Service"]["ExecStart"]
    assert len(exec_start) == 1
    assert exec_start[0].startswith("%h/dataplatform/bin/timer_guard.sh -n accu-tracker --")
    assert exec_start[0].endswith("accu-tracker monthly --yes --publish --offsets")
    assert exec_start[0].count("--offsets") == 1


def test_service_push_reads_the_loaded_credential() -> None:
    service = parse_unit(SERVICE)["Service"]
    assert service["LoadCredential"] == [LOAD_CREDENTIAL, AWS_LOAD_CREDENTIAL]
    exec_start_post = service["ExecStartPost"]
    assert len(exec_start_post) == 1
    assert "CREDENTIALS_DIRECTORY" in exec_start_post[0]
    credential_name = LOAD_CREDENTIAL.split(":", 1)[0]
    assert credential_name in exec_start_post[0]
    assert "kuma-push-url" in exec_start_post[0]


def test_service_points_aws_shared_credentials_at_the_loaded_credential() -> None:
    environment = parse_unit(SERVICE)["Service"]["Environment"]
    assert "AWS_SHARED_CREDENTIALS_FILE=%d/aws-uploader" in environment


def test_service_passes_bucket_and_distribution_placeholders() -> None:
    environment = parse_unit(SERVICE)["Service"]["Environment"]
    assert environment.count("ACCU_TRACKER_UPLOAD_BUCKET=@UPLOAD_BUCKET@") == 1
    assert environment.count("ACCU_TRACKER_CLOUDFRONT_DISTRIBUTION=@DISTRIBUTION_ID@") == 1


def test_readme_documents_publishing() -> None:
    text = README.read_text()
    for required in README_STRINGS:
        assert required in text, required
    headings = [line for line in text.splitlines() if line.startswith("#")]
    assert any("Publishing" in heading for heading in headings)


def test_system_directory_holds_both_unit_templates() -> None:
    files = system_files()
    assert TIMER in files
    assert SERVICE in files


@pytest.mark.parametrize("pattern", SECRET_PATTERNS)
@pytest.mark.parametrize("path", system_files(), ids=lambda path: path.name)
def test_system_file_contains_no_url_or_token(path: Path, pattern: str) -> None:
    assert re.search(pattern, path.read_text()) is None


def test_service_has_no_brace_expansion() -> None:
    assert "${" not in SERVICE.read_text()


def test_service_uses_only_host_and_prefix_specifiers() -> None:
    specifiers = set(re.findall(r"%.", SERVICE.read_text()))
    assert specifiers <= {"%h", "%p", "%d"}
    assert "%d" in specifiers


def test_timer_calendar_expression_is_valid_to_systemd() -> None:
    analyze = shutil.which("systemd-analyze")
    if analyze is None:
        pytest.skip("systemd-analyze not on PATH")
    result = subprocess.run(
        [analyze, "calendar", CALENDAR], capture_output=True, text=True, check=False
    )
    assert result.returncode == 0, result.stderr


def test_install_renders_bucket_and_distribution(tmp_path: Path) -> None:
    home = make_home(tmp_path)
    result = run_install(
        home,
        "--upload-bucket",
        "my-bucket-1",
        "--distribution-id",
        "E1ABCDEFGH2345",
        systemctl="true",
    )
    assert result.returncode == 0, result.stderr
    service = (unit_dir(home) / SERVICE_NAME).read_text()
    lines = service.splitlines()
    assert "Environment=ACCU_TRACKER_UPLOAD_BUCKET=my-bucket-1" in lines
    assert "Environment=ACCU_TRACKER_CLOUDFRONT_DISTRIBUTION=E1ABCDEFGH2345" in lines
    assert PLACEHOLDER.search(service) is None
    assert "is empty" not in result.stderr
    exec_start = [ln for ln in lines if ln.startswith("ExecStart=")]
    assert exec_start[0].endswith("accu-tracker monthly --yes --publish --offsets")


def test_install_without_bucket_renders_empty_values_and_warns(tmp_path: Path) -> None:
    home = make_home(tmp_path)
    result = run_install(home, systemctl="true")
    assert result.returncode == 0, result.stderr
    service = (unit_dir(home) / SERVICE_NAME).read_text()
    lines = service.splitlines()
    assert "Environment=ACCU_TRACKER_UPLOAD_BUCKET=" in lines
    assert "Environment=ACCU_TRACKER_CLOUDFRONT_DISTRIBUTION=" in lines
    assert PLACEHOLDER.search(service) is None
    assert "bucket" in result.stderr.lower()
    assert "publishing is disabled" in result.stderr
    exec_start = [ln for ln in lines if ln.startswith("ExecStart=")]
    assert len(exec_start) == 1
    assert "--publish" not in exec_start[0]
    assert exec_start[0].endswith("accu-tracker monthly --yes --offsets")


@pytest.mark.parametrize(
    "args",
    [("--upload-bucket", "my-bucket-1"), ("--distribution-id", "E1ABCDEFGH2345")],
)
def test_install_with_only_one_option_leaves_publish_out(
    tmp_path: Path, args: tuple[str, ...]
) -> None:
    home = make_home(tmp_path)
    result = run_install(home, *args, systemctl="true")
    assert result.returncode == 0, result.stderr
    service = (unit_dir(home) / SERVICE_NAME).read_text()
    assert "--publish" not in service
    assert "publishing is disabled" in result.stderr


@pytest.mark.parametrize(
    "args",
    [
        ("--upload-bucket", "bad bucket"),
        ("--upload-bucket", "a/b"),
        ("--distribution-id", "e1abcdefgh2345"),
        ("--distribution-id", "E1ABC"),
    ],
)
def test_install_rejects_invalid_bucket_or_distribution(
    tmp_path: Path, args: tuple[str, ...]
) -> None:
    home = make_home(tmp_path)
    result = run_install(home, *args, systemctl="true")
    assert result.returncode == 2
    assert result.stderr.startswith("install.sh:")
    assert list(home.rglob("*")) == []


def test_install_dry_run_with_options_prints_only_would_lines(tmp_path: Path) -> None:
    home = make_home(tmp_path)
    result = run_install(
        home,
        "--dry-run",
        "--upload-bucket",
        "my-bucket-1",
        "--distribution-id",
        "E1ABCDEFGH2345",
    )
    assert result.returncode == 0, result.stderr
    assert all(line.startswith("would ") for line in result.stdout.splitlines() if line)
    assert "my-bucket-1" in result.stdout
    assert "E1ABCDEFGH2345" in result.stdout
    assert list(home.rglob("*")) == []
