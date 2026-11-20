"""Checks to run before the site's ``var.public = true`` is applied.

Three checks over local files only: every exported table's source datasets are marked
``redistribute_public`` true (and trend rows masked to Carbon Estimation Areas, extent ``cea``,
are absent unless the CEA source row is true), the footer of ``index.html``, and of
``offsets.html`` when present, carries the required attributions, and neither the site nor the
export JSON leaks a home path, an email address or a denied term. The module prints nothing;
callers render the returned ``Failure`` list.
"""

from __future__ import annotations

import html
import json
import os
import re
from collections.abc import Sequence
from dataclasses import dataclass
from pathlib import Path

import duckdb

from accu_tracker.cea import CEA_SOURCE
from accu_tracker.export import (
    CEA_TREND_FILES,
    TABLE_SOURCES,
    ExportRefused,
    cea_redistributable,
    check_redistributable,
)
from accu_tracker.s2_trend import EXTENT_CEA

DENY_ENV = "ACCU_TRACKER_PREFLIP_DENY"

ATTRIBUTIONS: dict[str, str] = {
    "CER": "Based on Clean Energy Regulator material",
    "DEA": "Digital Earth Australia",
    "Esri": "Powered by Esri",
}
OFFSETS_PAGE = "offsets.html"
OFFSETS_ATTRIBUTIONS: dict[str, str] = {
    "DWER": "WA Offsets Register (DWER-078)",
    "DWER licence": "licensed under CC BY-NC 4.0",
    "ABS": "Based on Australian Bureau of Statistics data (CC BY 4.0)",
    "DMIRS": (
        "Mining Tenements (DMIRS-003), Department of Energy, Mines, "
        "Industry Regulation and Safety, CC BY 4.0"
    ),
    "DBCA": (
        "Legislated Lands and Waters (DBCA-011), Department of Biodiversity, "
        "Conservation and Attractions, CC BY-NC 4.0"
    ),
    "DEA Land Cover": "DEA Land Cover (Landsat, Collection 3), Geoscience Australia, CC BY 4.0",
    **ATTRIBUTIONS,
}
TABLE_ALIASES: dict[str, str] = {"trend-by-project": "trend"}

HOME_PATHS = ("/Users/", "/home/")
EMAIL_RE = re.compile(r"[A-Za-z0-9._%+-]+@[A-Za-z0-9-]+(?:\.[A-Za-z0-9-]+)*\.[A-Za-z]{2,}")
EXPORT_SCAN_SUFFIXES = (".json", ".geojson")
SKIPPED_SITE_DIRS = frozenset({".git", "node_modules", "__pycache__"})

_TAG_RE = re.compile(r"<[^>]*>")


@dataclass(frozen=True)
class Failure:
    check: str
    file: str
    detail: str

    def render(self) -> str:
        return f"FAIL {self.check}: {self.file}: {self.detail}"


def _count_cea_rows(path: Path) -> int:
    """Rows with extent 'cea' in an exported trend file (parquet or by-project JSON).

    Raises ValueError when the JSON shape cannot be shown to carry an extent on every point.
    """
    if path.suffix == ".parquet":
        connection = duckdb.connect()
        try:
            row = connection.execute(
                "select count(*) from read_parquet(?) where extent = ?", [str(path), EXTENT_CEA]
            ).fetchone()
        finally:
            connection.close()
        return int(row[0]) if row else 0
    payload = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(payload, dict):
        raise ValueError("expected a JSON object mapping project to a list of points")
    count = 0
    for key, points in payload.items():
        if not isinstance(points, list):
            raise ValueError(f"project {key!r} is not a list of points")
        for point in points:
            if not isinstance(point, dict) or "extent" not in point:
                raise ValueError(f"project {key!r} has a point without an 'extent'")
            if point["extent"] == EXTENT_CEA:
                count += 1
    return count


def _check_cea_rows(export_dir: Path, name: str) -> Failure | None:
    try:
        count = _count_cea_rows(export_dir / name)
    except (duckdb.Error, OSError, ValueError) as err:
        return Failure("sources", name, f"cannot check extent for CEA-masked rows: {err}")
    if count == 0:
        return None
    return Failure(
        "sources",
        name,
        f"{count} row(s) with extent '{EXTENT_CEA}' while the CEA source row "
        f"'{CEA_SOURCE}' is not redistribute_public true",
    )


def check_sources(export_dir: Path, sources_md: Path) -> list[Failure]:
    """Every manifest entry maps to a table whose sources are redistribute_public true."""
    manifest_path = export_dir / "manifest.json"
    try:
        manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    except (OSError, ValueError) as exc:
        return [Failure("sources", "manifest.json", f"cannot read manifest: {exc}")]
    files = manifest.get("files") if isinstance(manifest, dict) else None
    if not isinstance(files, dict):
        return [Failure("sources", "manifest.json", "manifest has no 'files' mapping")]

    failures: list[Failure] = []
    for logical, entry in files.items():
        stem = str(logical).split(".", 1)[0]
        table = TABLE_ALIASES.get(stem, stem)
        file = entry.get("file") if isinstance(entry, dict) else None
        name = file if isinstance(file, str) and file else str(logical)
        if table not in TABLE_SOURCES:
            failures.append(
                Failure(
                    "sources",
                    name,
                    f"table '{table}' has no source mapping, so redistribute_public "
                    "cannot be verified",
                )
            )
            continue
        try:
            check_redistributable(sources_md, {table: TABLE_SOURCES[table]})
        except ExportRefused as exc:
            failures.extend(Failure("sources", name, line) for line in str(exc).splitlines())
    if not cea_redistributable(sources_md):
        for logical, entry in files.items():
            if logical not in CEA_TREND_FILES:
                continue
            file = entry.get("file") if isinstance(entry, dict) else None
            name = file if isinstance(file, str) and file else str(logical)
            failure = _check_cea_rows(export_dir, name)
            if failure is not None:
                failures.append(failure)
    return failures


def _missing_attributions(site: Path, page: str, required: dict[str, str]) -> list[Failure]:
    try:
        raw = (site / page).read_text(encoding="utf-8")
    except (OSError, UnicodeDecodeError) as exc:
        return [Failure("attributions", page, f"cannot read {page}: {exc}")]
    text = " ".join(html.unescape(_TAG_RE.sub("", raw)).split())
    return [
        Failure("attributions", page, f"missing {label} attribution: {string!r}")
        for label, string in required.items()
        if string not in text
    ]


def check_attributions(site: Path) -> list[Failure]:
    """The rendered text of ``index.html``, and of ``offsets.html`` when it exists, contains
    each required attribution."""
    failures = _missing_attributions(site, "index.html", ATTRIBUTIONS)
    if (site / OFFSETS_PAGE).exists():
        failures += _missing_attributions(site, OFFSETS_PAGE, OFFSETS_ATTRIBUTIONS)
    return failures


def parse_deny(terms: Sequence[str], env_value: str | None) -> list[str]:
    """Union of ``terms`` and the comma-separated ``env_value``, stripped and de-duplicated."""
    candidates = [*terms, *(env_value.split(",") if env_value else [])]
    result: list[str] = []
    for candidate in candidates:
        term = candidate.strip()
        if term and term not in result:
            result.append(term)
    return result


def _scan_files(site: Path, export_dir: Path) -> list[tuple[str, Path]]:
    found: list[tuple[str, Path]] = []
    if site.is_dir():
        for root, dirs, names in os.walk(site):
            dirs[:] = [d for d in dirs if d not in SKIPPED_SITE_DIRS]
            for name in names:
                path = Path(root) / name
                if path.is_file():
                    found.append((f"site/{path.relative_to(site).as_posix()}", path))
    if export_dir.is_dir():
        for path in export_dir.iterdir():
            if (
                path.is_file()
                and not path.name.startswith(".")
                and path.suffix in EXPORT_SCAN_SUFFIXES
            ):
                found.append((f"export/{path.name}", path))
    return found


def check_leaks(site: Path, export_dir: Path, deny: Sequence[str]) -> list[Failure]:
    """Home paths, email addresses and denied terms in the site and the export JSON."""
    deny_res = [
        (term, re.compile(rf"(?<![A-Za-z0-9]){re.escape(term)}(?![A-Za-z0-9])", re.IGNORECASE))
        for term in deny
    ]
    hits: set[tuple[str, int, str, str]] = set()
    seen: set[tuple[str, str, str]] = set()
    unreadable: list[Failure] = []
    for label, path in sorted(_scan_files(site, export_dir)):
        try:
            # Every file is scanned; the patterns are ASCII, so undecodable bytes are replaced.
            text = path.read_bytes().decode("utf-8", errors="replace")
        except OSError as exc:
            unreadable.append(Failure("leaks", label, f"unreadable: {exc}"))
            continue
        for number, line in enumerate(text.splitlines(), start=1):
            found: list[tuple[str, str]] = []
            for prefix in HOME_PATHS:
                found.extend(("home path", prefix) for _ in range(line.count(prefix)))
            found.extend(("email address", m.group(0)) for m in EMAIL_RE.finditer(line))
            for term, pattern in deny_res:
                found.extend((f"denied term {term!r}", m.group(0)) for m in pattern.finditer(line))
            for kind, match in found:
                if (label, kind, match) in seen:
                    continue
                seen.add((label, kind, match))
                hits.add((label, number, kind, match))
    return unreadable + [
        Failure("leaks", label, f"line {number}: {kind} {match!r}")
        for label, number, kind, match in sorted(hits)
    ]


def run_preflip(
    site: Path, export_dir: Path, sources_md: Path, deny: Sequence[str] = ()
) -> list[Failure]:
    for directory in (site, export_dir):
        if not directory.is_dir():
            raise FileNotFoundError(f"not a directory: {directory}")
    return [
        *check_sources(export_dir, sources_md),
        *check_attributions(site),
        *check_leaks(site, export_dir, deny),
    ]
