"""``accu-tracker ingest abs-states``: guard, storage, refusals and the WA boundary reader."""

from __future__ import annotations

import hashlib
import json
from pathlib import Path
from typing import Any

import pytest

from accu_tracker import cli
from accu_tracker.abs_states import (
    ABS_STATES_QUERY_URL,
    latest_snapshot,
    read_wa_boundary,
    validate_abs_states_bytes,
)
from accu_tracker.cli import main
from accu_tracker.config import Paths
from accu_tracker.ingest import existing_checksums
from tests.abs_service import FakeAbsService, fixture_bytes

REPO_SOURCES = Path(__file__).resolve().parents[1] / "data" / "SOURCES.md"
FIRST = "2026-11-19"
SECOND = "2026-12-19"


@pytest.fixture
def root(tmp_path: Path) -> Path:
    return tmp_path / "data"


@pytest.fixture
def sources(tmp_path: Path) -> Path:
    return tmp_path / "SOURCES.md"


def ingest(root: Path, sources: Path, *extra: str) -> int:
    return main(
        ["--data-root", str(root), "ingest", "abs-states", "--sources", str(sources), *extra]
    )


def manifest_lines(root: Path) -> list[dict[str, Any]]:
    path = root / "manifest" / "fetches.jsonl"
    if not path.exists():
        return []
    return [json.loads(line) for line in path.read_text().splitlines() if line.strip()]


def never_fetch(url: str) -> tuple[bytes, dict[str, str]]:
    pytest.fail(f"unexpected request {url}")


def modified(mutate: Any) -> bytes:
    doc = json.loads(fixture_bytes())
    mutate(doc)
    return json.dumps(doc).encode()


def test_refuses_without_yes_before_any_request(
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
    root: Path,
    sources: Path,
) -> None:
    monkeypatch.setattr(cli, "http_fetch", never_fetch)
    assert ingest(root, sources) == 2
    assert "refusing to download without --yes" in capsys.readouterr().err
    assert not root.exists()
    assert not sources.exists()


def test_ingest_stores_the_response_and_logs_the_fetch(
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
    root: Path,
    sources: Path,
) -> None:
    service = FakeAbsService()
    monkeypatch.setattr(cli, "http_fetch", service)
    assert ingest(root, sources, "--as-of", FIRST, "--yes") == 0
    assert "abs-states 2026-11-19 stored" in capsys.readouterr().out
    target = root / "raw" / "abs-states" / FIRST / "wa-boundary.json"
    assert target.read_bytes() == fixture_bytes()
    lines = manifest_lines(root)
    assert len(lines) == 1
    assert lines[0]["dataset"] == "abs-states"
    assert lines[0]["as_of"] == FIRST
    assert lines[0]["checksum"] == hashlib.sha256(fixture_bytes()).hexdigest()
    assert lines[0]["path"] == "raw/abs-states/2026-11-19/wa-boundary.json"
    assert lines[0]["created"] is True
    assert lines[0]["url"] == service.calls[0]
    assert service.calls[0].startswith(ABS_STATES_QUERY_URL + "?")
    assert len(service.calls) == 1


def test_identical_rerun_writes_no_folder_and_leaves_sources_alone(
    monkeypatch: pytest.MonkeyPatch, root: Path, sources: Path
) -> None:
    sources.write_bytes(REPO_SOURCES.read_bytes())
    monkeypatch.setattr(cli, "http_fetch", FakeAbsService())
    assert ingest(root, sources, "--as-of", FIRST, "--yes") == 0
    after_first = sources.read_bytes()
    assert ingest(root, sources, "--as-of", SECOND, "--yes") == 0
    assert sorted(p.name for p in (root / "raw" / "abs-states").iterdir()) == [FIRST]
    lines = manifest_lines(root)
    assert len(lines) == 2
    assert lines[1]["created"] is False
    assert lines[1]["as_of"] == FIRST
    assert sources.read_bytes() == after_first == REPO_SOURCES.read_bytes()


def test_different_bytes_for_an_existing_as_of_are_refused(
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
    root: Path,
    sources: Path,
) -> None:
    monkeypatch.setattr(cli, "http_fetch", FakeAbsService())
    assert ingest(root, sources, "--as-of", FIRST, "--yes") == 0
    changed = modified(
        lambda doc: doc["features"][0]["geometry"]["rings"][0][0].__setitem__(0, 1.0)
    )
    monkeypatch.setattr(cli, "http_fetch", FakeAbsService.serving(changed))
    assert ingest(root, sources, "--as-of", FIRST, "--yes") == 1
    assert "append-only" in capsys.readouterr().err
    target = root / "raw" / "abs-states" / FIRST / "wa-boundary.json"
    assert target.read_bytes() == fixture_bytes()
    assert len(manifest_lines(root)) == 1


def _drop_field(doc: dict[str, Any]) -> None:
    doc["fields"] = [f for f in doc["fields"] if f["name"] != "state_code_2021"]


def _set(key: str, value: Any) -> Any:
    return lambda doc: doc.__setitem__(key, value)


def _second_feature(doc: dict[str, Any]) -> None:
    doc["features"].append(doc["features"][0])


def _state_six(doc: dict[str, Any]) -> None:
    doc["features"][0]["attributes"]["state_code_2021"] = "6"


def _no_rings(doc: dict[str, Any]) -> None:
    doc["features"][0]["geometry"] = {"rings": []}


REFUSALS: list[tuple[str, bytes, str]] = [
    ("not-json", b"<html>maintenance</html>", "not valid JSON"),
    ("error-body", modified(_set("error", {"code": 400, "message": "bad"})), "error"),
    ("wrong-srs", modified(_set("spatialReference", {"wkid": 4326})), "7844"),
    ("no-features", modified(_set("features", [])), "exactly one feature"),
    ("two-features", modified(_second_feature), "exactly one feature"),
    ("state-six", modified(_state_six), "state_code_2021"),
    ("missing-field", modified(_drop_field), "state_code_2021"),
    ("truncated", modified(_set("exceededTransferLimit", True)), "exceededTransferLimit"),
    ("no-rings", modified(_no_rings), "rings"),
]


@pytest.mark.parametrize(
    ("body", "message"), [(b, m) for _, b, m in REFUSALS], ids=[r[0] for r in REFUSALS]
)
def test_validate_refuses_bad_bodies(body: bytes, message: str) -> None:
    with pytest.raises(ValueError, match=message):
        validate_abs_states_bytes(body)


def test_validate_accepts_the_fixture() -> None:
    validate_abs_states_bytes(fixture_bytes())


@pytest.mark.parametrize("body", [b for _, b, _ in REFUSALS], ids=[r[0] for r in REFUSALS])
def test_refused_response_writes_nothing(
    monkeypatch: pytest.MonkeyPatch, root: Path, sources: Path, body: bytes
) -> None:
    monkeypatch.setattr(cli, "http_fetch", FakeAbsService.serving(body))
    assert ingest(root, sources, "--as-of", FIRST, "--yes") == 1
    assert not (root / "raw").exists()
    assert manifest_lines(root) == []
    assert not sources.exists()


def test_bad_as_of_is_refused_before_the_request(
    monkeypatch: pytest.MonkeyPatch, root: Path, sources: Path
) -> None:
    monkeypatch.setattr(cli, "http_fetch", never_fetch)
    assert ingest(root, sources, "--as-of", "19-11-2026", "--yes") == 1
    assert not root.exists()


def test_read_wa_boundary_returns_one_valid_multipolygon(
    monkeypatch: pytest.MonkeyPatch, root: Path, sources: Path
) -> None:
    monkeypatch.setattr(cli, "http_fetch", FakeAbsService())
    assert ingest(root, sources, "--as-of", FIRST, "--yes") == 0
    found = latest_snapshot(Paths(root))
    assert found is not None
    as_of, path = found
    assert as_of == FIRST
    frame = read_wa_boundary(path)
    assert len(frame) == 1
    assert frame.crs is not None
    assert frame.crs.to_epsg() == 7844
    assert list(frame.columns) == ["state_code_2021", "geometry"]
    geometry = frame.geometry.iloc[0]
    assert geometry.geom_type == "MultiPolygon"
    assert geometry.area > 0
    assert geometry.is_valid


def test_latest_snapshot_is_none_without_snapshots(root: Path) -> None:
    assert latest_snapshot(Paths(root)) is None


def test_abs_states_snapshots_are_ordered_and_skip_hidden_folders(root: Path) -> None:
    paths = Paths(root)
    for name in (SECOND, FIRST, ".tmp-2027-01-01"):
        folder = paths.abs_states_dir / name
        folder.mkdir(parents=True)
        (folder / "wa-boundary.json").write_text(name)
    (paths.abs_states_dir / "2026-12-01").mkdir()
    assert paths.abs_states_snapshots() == [
        (FIRST, paths.abs_states_dir / FIRST / "wa-boundary.json"),
        (SECOND, paths.abs_states_dir / SECOND / "wa-boundary.json"),
    ]
    checksums = existing_checksums(paths, "abs-states")
    assert checksums == {
        hashlib.sha256(FIRST.encode()).hexdigest(): FIRST,
        hashlib.sha256(SECOND.encode()).hexdigest(): SECOND,
    }
