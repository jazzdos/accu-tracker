"""Checks for system/install.sh, which renders and enables the user systemd units.

Every test points HOME at a pytest tmp_path and uses ``SYSTEMCTL=true``, a stub script or
``--dry-run``; the real systemctl is never run.
"""

from __future__ import annotations

import os
import re
import stat
import subprocess
from pathlib import Path
from typing import Final

ROOT: Final = Path(__file__).resolve().parents[1]
INSTALL: Final = ROOT / "system" / "install.sh"
SERVICE: Final = "accu-tracker.service"
TIMER: Final = "accu-tracker.timer"
PLACEHOLDER: Final = re.compile(r"@[A-Z_]+@")
RELOAD: Final = "--user daemon-reload"
ENABLE: Final = "--user enable --now accu-tracker.timer"


def run_install(
    home: Path, *args: str, systemctl: str | Path | None = None
) -> subprocess.CompletedProcess[str]:
    env = {**os.environ, "HOME": str(home)}
    env.pop("SYSTEMCTL", None)
    if systemctl is not None:
        env["SYSTEMCTL"] = str(systemctl)
    return subprocess.run(
        ["bash", str(INSTALL), *args], env=env, capture_output=True, text=True, check=False
    )


def unit_dir(home: Path) -> Path:
    return home / ".config" / "systemd" / "user"


def make_home(tmp_path: Path) -> Path:
    home = tmp_path / "home"
    home.mkdir()
    return home


def make_stub(tmp_path: Path) -> tuple[Path, Path]:
    log = tmp_path / "systemctl.log"
    stub = tmp_path / "systemctl-stub.sh"
    stub.write_text(f'#!/bin/sh\necho "$*" >> "{log}"\n')
    stub.chmod(0o755)
    return stub, log


def test_script_parses_and_is_executable() -> None:
    check = subprocess.run(["bash", "-n", str(INSTALL)], capture_output=True, text=True)
    assert check.returncode == 0, check.stderr
    assert os.access(INSTALL, os.X_OK)


def test_dry_run_prints_actions_and_writes_nothing(tmp_path: Path) -> None:
    home = make_home(tmp_path)
    result = run_install(home, "--dry-run")
    assert result.returncode == 0, result.stderr
    assert str(unit_dir(home) / SERVICE) in result.stdout
    assert str(unit_dir(home) / TIMER) in result.stdout
    assert f"systemctl {RELOAD}" in result.stdout
    assert f"systemctl {ENABLE}" in result.stdout
    assert all(line.startswith("would ") for line in result.stdout.splitlines() if line)
    assert list(home.rglob("*")) == []


def test_real_run_renders_units(tmp_path: Path) -> None:
    home = make_home(tmp_path)
    result = run_install(home, systemctl="true")
    assert result.returncode == 0, result.stderr
    service = (unit_dir(home) / SERVICE).read_text()
    timer = (unit_dir(home) / TIMER).read_text()
    exec_start = [ln for ln in service.splitlines() if ln.startswith("ExecStart=")]
    assert len(exec_start) == 1
    assert f"{home}/micromamba/envs/accu-tracker/bin/accu-tracker monthly --yes" in exec_start[0]
    assert "Environment=ACCU_TRACKER_DATA=/mnt/data/accu-tracker" in service
    assert PLACEHOLDER.search(service) is None
    assert "%h/dataplatform/bin/timer_guard.sh" in service
    assert "OnCalendar=*-*-02 04:30:00 UTC" in timer
    for unit in (SERVICE, TIMER):
        mode = stat.S_IMODE((unit_dir(home) / unit).stat().st_mode)
        assert mode == 0o644


def test_custom_prefix_and_data_root(tmp_path: Path) -> None:
    home = make_home(tmp_path)
    result = run_install(
        home, "--env-prefix", "/opt/envs/x", "--data-root", "/srv/accu", systemctl="true"
    )
    assert result.returncode == 0, result.stderr
    service = (unit_dir(home) / SERVICE).read_text()
    assert "Environment=PATH=/opt/envs/x/bin:" in service
    assert "/opt/envs/x/bin/accu-tracker monthly --yes" in service
    assert "Environment=ACCU_TRACKER_DATA=/srv/accu" in service
    assert PLACEHOLDER.search(service) is None


def test_systemctl_calls_in_order(tmp_path: Path) -> None:
    home = make_home(tmp_path)
    stub, log = make_stub(tmp_path)
    result = run_install(home, systemctl=stub)
    assert result.returncode == 0, result.stderr
    assert log.read_text().splitlines() == [RELOAD, ENABLE]


def test_dry_run_does_not_call_systemctl(tmp_path: Path) -> None:
    home = make_home(tmp_path)
    stub, log = make_stub(tmp_path)
    result = run_install(home, "--dry-run", systemctl=stub)
    assert result.returncode == 0, result.stderr
    assert not log.exists()
    assert f"would run {stub} {RELOAD}" in result.stdout


def test_rerun_is_idempotent(tmp_path: Path) -> None:
    home = make_home(tmp_path)
    assert run_install(home, systemctl="true").returncode == 0
    first = {u: (unit_dir(home) / u).read_text() for u in (SERVICE, TIMER)}
    assert run_install(home, systemctl="true").returncode == 0
    second = {u: (unit_dir(home) / u).read_text() for u in (SERVICE, TIMER)}
    assert first == second


def test_usage_errors(tmp_path: Path) -> None:
    home = make_home(tmp_path)
    unknown = run_install(home, "--bogus")
    assert unknown.returncode == 2
    assert "Usage" in unknown.stderr
    missing = run_install(home, "--env-prefix")
    assert missing.returncode == 2
    assert "Usage" in missing.stderr
    assert list(home.rglob("*")) == []


def test_help_exits_zero(tmp_path: Path) -> None:
    result = run_install(make_home(tmp_path), "-h")
    assert result.returncode == 0
    assert "Usage" in result.stdout


def test_unsafe_paths_are_rejected(tmp_path: Path) -> None:
    home = make_home(tmp_path)
    for args in (("--data-root", "/tmp/has space"), ("--env-prefix", "/tmp/a;b")):
        result = run_install(home, *args, systemctl="true")
        assert result.returncode == 2, args
        assert list(home.rglob("*")) == []


def test_written_service_has_no_url(tmp_path: Path) -> None:
    home = make_home(tmp_path)
    assert run_install(home, systemctl="true").returncode == 0
    assert "http" not in (unit_dir(home) / SERVICE).read_text()
