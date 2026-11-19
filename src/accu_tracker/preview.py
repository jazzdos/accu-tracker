"""Fill a local preview data folder for the site from an export folder.

Only ``manifest.json`` and the files its ``files`` entries name are copied, so the
preview carries exactly what an upload would publish. The manifest is checked before
anything is written: ``format_version`` must be the integer 1 and every listed name
must match the pattern the page in ``site/offsets.js`` accepts. Nothing in the target
is listed or deleted, and the source folder is never listed.
"""

from __future__ import annotations

import json
import re
import shutil
from pathlib import Path
from typing import Any

from accu_tracker.export import FORMAT_VERSION

# Keep identical to SAFE_FILE_NAME in site/offsets.js; tests compare the two.
SAFE_FILE_NAME = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]*$")
MANIFEST_NAME = "manifest.json"


class PreviewDataError(ValueError):
    """The export folder cannot be copied as preview data."""


def _read_manifest(source: Path) -> dict[str, Any]:
    path = source / MANIFEST_NAME
    try:
        manifest = json.loads(path.read_text(encoding="utf-8"))
    except FileNotFoundError:
        raise PreviewDataError(f"{path} does not exist") from None
    except (OSError, ValueError) as exc:
        raise PreviewDataError(f"{path} is not readable JSON: {exc}") from exc
    if not isinstance(manifest, dict):
        raise PreviewDataError(f"{path} must hold a JSON object")
    version = manifest.get("format_version")
    if type(version) is not int or version != FORMAT_VERSION:
        raise PreviewDataError(f"manifest format_version is {version!r}, expected {FORMAT_VERSION}")
    return manifest


def _listed_files(source: Path, manifest: dict[str, Any]) -> list[str]:
    files = manifest.get("files")
    if not isinstance(files, dict) or not files:
        raise PreviewDataError("manifest files must be a non-empty object")
    names: list[str] = []
    for logical, entry in files.items():
        name = entry.get("file") if isinstance(entry, dict) else None
        if not isinstance(name, str) or not SAFE_FILE_NAME.match(name) or ".." in name:
            raise PreviewDataError(f"manifest entry {logical!r} has an unsafe file name: {name!r}")
        if not (source / name).is_file():
            raise PreviewDataError(f"manifest entry {logical!r} names {name!r}, not in {source}")
        if name not in names:
            names.append(name)
    return names


def copy_preview_data(source: Path, target: Path) -> list[str]:
    """Copy the data files the manifest names, then ``manifest.json`` last, into ``target``.

    Returns the copied data file names in manifest order; ``manifest.json`` is not in the list.
    Raises PreviewDataError before creating or writing anything when the manifest is refused.
    """
    if source.resolve() == target.resolve():
        raise PreviewDataError(f"--from and --to are the same folder: {source}")
    manifest = _read_manifest(source)
    names = _listed_files(source, manifest)
    target.mkdir(parents=True, exist_ok=True)
    for name in names:
        shutil.copy2(source / name, target / name)
    shutil.copy2(source / MANIFEST_NAME, target / MANIFEST_NAME)
    return names
