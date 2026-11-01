"""Checks for the systemd unit templates in system/.

The units are templates: install.sh substitutes ``@ENV_PREFIX@`` and ``@DATA_ROOT@``. The push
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

ROOT: Final = Path(__file__).resolve().parents[1]
SYSTEM: Final = ROOT / "system"
TIMER: Final = SYSTEM / "accu-tracker.timer"
SERVICE: Final = SYSTEM / "accu-tracker.service"

CALENDAR: Final = "*-*-02 04:30:00 UTC"
LOAD_CREDENTIAL: Final = "kuma-push-url:%h/.config/credstore/accu-tracker-kuma-push-url"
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
    assert exec_start[0].endswith("accu-tracker monthly --yes")


def test_service_push_reads_the_loaded_credential() -> None:
    service = parse_unit(SERVICE)["Service"]
    assert service["LoadCredential"] == [LOAD_CREDENTIAL]
    exec_start_post = service["ExecStartPost"]
    assert len(exec_start_post) == 1
    assert "CREDENTIALS_DIRECTORY" in exec_start_post[0]
    credential_name = LOAD_CREDENTIAL.split(":", 1)[0]
    assert credential_name in exec_start_post[0]
    assert "kuma-push-url" in exec_start_post[0]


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
    assert set(re.findall(r"%.", SERVICE.read_text())) <= {"%h", "%p"}


def test_timer_calendar_expression_is_valid_to_systemd() -> None:
    analyze = shutil.which("systemd-analyze")
    if analyze is None:
        pytest.skip("systemd-analyze not on PATH")
    result = subprocess.run(
        [analyze, "calendar", CALENDAR], capture_output=True, text=True, check=False
    )
    assert result.returncode == 0, result.stderr
