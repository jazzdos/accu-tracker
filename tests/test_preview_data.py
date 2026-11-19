"""``accu-tracker site preview-data``: copies the manifest and exactly the files it names."""

from __future__ import annotations

import json
import re
import shutil
import subprocess
from pathlib import Path
from typing import Any

import pytest

from accu_tracker import preview
from accu_tracker.cli import main
from accu_tracker.config import Paths
from tests.test_site import export_fixture

ROOT = Path(__file__).resolve().parents[1]


@pytest.fixture(scope="session")
def fixture_export(warehouse: Paths, tmp_path_factory: pytest.TempPathFactory) -> Path:
    return export_fixture(warehouse, tmp_path_factory.mktemp("preview-export"))


def run(source: Path, target: Path) -> int:
    return main(["site", "preview-data", "--from", str(source), "--to", str(target)])


def test_preview_data_copies_manifest_and_exactly_the_listed_files(
    fixture_export: Path, tmp_path: Path
) -> None:
    src = tmp_path / "export"
    shutil.copytree(fixture_export, src)
    (src / "summary-deadbeef.json").write_text("{}", encoding="utf-8")
    (src / "old_bytes_1.csv").write_text("a,b\n", encoding="utf-8")
    target = tmp_path / "data"

    assert run(src, target) == 0

    manifest = json.loads((src / "manifest.json").read_text(encoding="utf-8"))
    listed = {entry["file"] for entry in manifest["files"].values()}
    assert {p.name for p in target.iterdir()} == {"manifest.json"} | listed
    for name in listed | {"manifest.json"}:
        assert (target / name).read_bytes() == (src / name).read_bytes()
    assert not (target / "summary-deadbeef.json").exists()
    assert not (target / "old_bytes_1.csv").exists()


def make_source(
    root: Path, manifest: dict[str, Any] | str | None, files: tuple[str, ...] = ("a-1.json",)
) -> Path:
    source = root / "src"
    source.mkdir()
    for name in files:
        (source / name).write_text("{}", encoding="utf-8")
    if isinstance(manifest, str):
        (source / "manifest.json").write_text(manifest, encoding="utf-8")
    elif manifest is not None:
        (source / "manifest.json").write_text(json.dumps(manifest), encoding="utf-8")
    return source


def good(**changes: Any) -> dict[str, Any]:
    manifest: dict[str, Any] = {"format_version": 1, "files": {"a": {"file": "a-1.json"}}}
    for key, value in changes.items():
        if value is None:
            manifest.pop(key, None)
        else:
            manifest[key] = value
    return manifest


REFUSED: list[Any] = [
    pytest.param(good(format_version=2), id="version-2"),
    pytest.param(good(format_version="1"), id="version-string"),
    pytest.param(good(format_version=True), id="version-true"),
    pytest.param(good(format_version=1.0), id="version-float"),
    pytest.param(good(format_version=None), id="version-missing"),
    pytest.param(good(files=None), id="files-missing"),
    pytest.param(good(files={}), id="files-empty"),
    pytest.param(good(files=["a-1.json"]), id="files-list"),
    pytest.param(good(files={"a": "a-1.json"}), id="entry-not-dict"),
    pytest.param(good(files={"a": {}}), id="file-missing-key"),
    *(
        pytest.param(good(files={"a": {"file": value}}), id=f"unsafe-{index}")
        for index, value in enumerate(
            ["../x.json", "a/b.json", "a\\b.json", ".hidden.json", "a b.json", "..", "", 5, None]
        )
    ),
    pytest.param(good(files={"a": {"file": "a..b.json"}}), id="double-dot"),
    pytest.param(good(files={"a": {"file": "gone-1.json"}}), id="listed-file-missing"),
    pytest.param(["not", "a", "dict"], id="manifest-not-dict"),
    pytest.param("{not json", id="manifest-not-json"),
    pytest.param(None, id="manifest-missing"),
]


@pytest.mark.parametrize("manifest", REFUSED)
def test_preview_data_refuses_bad_manifest(
    manifest: Any, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    source = make_source(tmp_path, manifest)
    target = tmp_path / "data"

    assert run(source, target) == 1

    assert "error:" in capsys.readouterr().err
    assert not target.exists() or not any(target.iterdir())


def test_preview_data_refuses_same_source_and_target(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    source = make_source(tmp_path, good())

    assert run(source, source) == 1

    assert "error:" in capsys.readouterr().err


def test_preview_data_leaves_other_target_files_alone(tmp_path: Path) -> None:
    source = make_source(tmp_path, good())
    target = tmp_path / "data"
    target.mkdir()
    (target / "keep.json").write_text("keep", encoding="utf-8")

    assert run(source, target) == 0

    assert (target / "keep.json").read_text(encoding="utf-8") == "keep"
    assert (target / "a-1.json").exists()


def test_safe_name_pattern_matches_offsets_js() -> None:
    text = (ROOT / "site" / "offsets.js").read_text(encoding="utf-8")
    match = re.search(r"const SAFE_FILE_NAME = /(.+)/;", text)
    assert match is not None
    assert match.group(1) == preview.SAFE_FILE_NAME.pattern


def test_preview_target_stays_untracked() -> None:
    if shutil.which("git") is None:
        pytest.skip("git is not installed")
    result = subprocess.run(
        ["git", "check-ignore", "-q", "site/data/manifest.json"], cwd=ROOT, check=False
    )
    assert result.returncode == 0


def test_readme_documents_real_data_preview() -> None:
    text = (ROOT / "site" / "README.md").read_text(encoding="utf-8")
    for needle in (
        "accu-tracker site preview-data",
        "/mnt/data/accu-tracker/reports/export/",
        "python -m http.server 8000 --bind 127.0.0.1 --directory site",
        "--files-from",
    ):
        assert needle in text, needle
    assert "do not list" in text.lower()
