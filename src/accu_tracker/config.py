"""Paths and environment settings for the tracker.

The data root follows the template rule ``~/data/<codename>/{raw,external,
interim,curated,reports}``. Raw snapshots are ``raw/<dataset>/<as_of>/`` and
are append-only (AGENTS.md).

Data-root layout:

- ``raw/``: append-only source snapshots.
- ``external/``: third-party reference data.
- ``interim/``: intermediate files.
- ``curated/``: DuckDB file and curated tables.
- ``reports/``: exports and reports.
- ``manifest/fetches.jsonl``: append-only JSON Lines, one line per fetch.
  The directory is created on first write and is not part of ``SUBDIRS``.
"""

from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path

DATA_ENV = "ACCU_TRACKER_DATA"
DUCKDB_ENV = "ACCU_TRACKER_DUCKDB"
DEFAULT_DATA_ROOT = Path.home() / "data" / "accu-tracker"
SUBDIRS = ("raw", "external", "interim", "curated", "reports")
REGISTER_FILENAME = "accu-scheme-project-register.csv"
BOUNDARIES_FILENAME = "accu_projectareas.zip"
OFFSETS_SNAPSHOT_FILENAME = "snapshot.json"
ABS_STATES_FILENAME = "wa-boundary.json"


@dataclass(frozen=True)
class Paths:
    """Data root layout; ``duckdb_override`` replaces ``curated/accu.duckdb``."""

    root: Path
    duckdb_override: Path | None = None

    @classmethod
    def from_env(cls, root: Path | str | None = None, duckdb: Path | str | None = None) -> Paths:
        chosen = Path(root) if root else Path(os.environ.get(DATA_ENV, DEFAULT_DATA_ROOT))
        env_duckdb = os.environ.get(DUCKDB_ENV)
        override = Path(duckdb) if duckdb else (Path(env_duckdb) if env_duckdb else None)
        return cls(root=chosen.expanduser(), duckdb_override=override)

    @property
    def raw(self) -> Path:
        return self.root / "raw"

    @property
    def curated(self) -> Path:
        return self.root / "curated"

    @property
    def reports(self) -> Path:
        return self.root / "reports"

    @property
    def register_dir(self) -> Path:
        return self.raw / "register"

    @property
    def boundaries_dir(self) -> Path:
        return self.raw / "boundaries"

    @property
    def cea_dir(self) -> Path:
        return self.raw / "cea"

    @property
    def offsets_dir(self) -> Path:
        return self.raw / "offsets"

    @property
    def abs_states_dir(self) -> Path:
        return self.raw / "abs-states"

    @property
    def boundaries_curated(self) -> Path:
        return self.curated / "boundaries"

    @property
    def offsets_curated(self) -> Path:
        return self.curated / "offsets"

    @property
    def export_dir(self) -> Path:
        return self.root / "reports" / "export"

    @property
    def manifest_dir(self) -> Path:
        return self.root / "manifest"

    @property
    def fetch_manifest(self) -> Path:
        return self.manifest_dir / "fetches.jsonl"

    @property
    def duckdb(self) -> Path:
        return self.duckdb_override or self.curated / "accu.duckdb"

    @property
    def vegetation_trend(self) -> Path:
        return self.curated / "vegetation_trend.parquet"

    @property
    def offset_vegetation_trend(self) -> Path:
        return self.curated / "offset_vegetation_trend.parquet"

    @property
    def offset_ring_vegetation_trend(self) -> Path:
        return self.curated / "offset_ring_vegetation_trend.parquet"

    @property
    def offset_ring_land_fraction(self) -> Path:
        return self.curated / "offset_ring_land_fraction.parquet"

    @property
    def cea_parquet(self) -> Path:
        return self.curated / "cea.parquet"

    @property
    def offset_accu_overlap_parquet(self) -> Path:
        return self.curated / "offset_accu_overlap.parquet"

    def boundaries_parquet(self, as_of: str) -> Path:
        return self.boundaries_curated / f"{as_of}.parquet"

    def offsets_rows_parquet(self, as_of: str) -> Path:
        return self.offsets_curated / "rows" / f"{as_of}.parquet"

    def offsets_geometry_parquet(self, as_of: str) -> Path:
        return self.offsets_curated / "geometry" / f"{as_of}.parquet"

    def ensure_layout(self) -> None:
        for name in SUBDIRS:
            (self.root / name).mkdir(parents=True, exist_ok=True)

    def register_snapshots(self) -> list[tuple[str, Path]]:
        """``(as_of, csv path)`` pairs, oldest first; folders without the file are ignored."""
        return _snapshots(self.register_dir, REGISTER_FILENAME)

    def boundary_snapshots(self) -> list[tuple[str, Path]]:
        return _snapshots(self.boundaries_dir, BOUNDARIES_FILENAME)

    def offsets_snapshots(self) -> list[tuple[str, Path]]:
        """``(as_of, snapshot.json path)`` pairs, oldest first; hidden temp folders are skipped."""
        return [
            (as_of, path)
            for as_of, path in _snapshots(self.offsets_dir, OFFSETS_SNAPSHOT_FILENAME)
            if not as_of.startswith(".")
        ]

    def abs_states_snapshots(self) -> list[tuple[str, Path]]:
        """``(as_of, wa-boundary.json path)`` pairs, oldest first; hidden folders are skipped."""
        return [
            (as_of, path)
            for as_of, path in _snapshots(self.abs_states_dir, ABS_STATES_FILENAME)
            if not as_of.startswith(".")
        ]

    def cea_snapshots(self, project_id: str) -> list[tuple[str, Path]]:
        """``(as_of, zip path)`` pairs for one project, oldest first; absent folder gives ``[]``."""
        return _snapshots(self.cea_dir, f"{project_id}.zip")

    def cea_project_ids(self) -> list[str]:
        """Sorted ids of projects with a raw CEA zip in any snapshot folder."""
        if not self.cea_dir.is_dir():
            return []
        return sorted({zip_path.stem for zip_path in self.cea_dir.glob("*/*.zip")})


def _snapshots(folder: Path, filename: str) -> list[tuple[str, Path]]:
    if not folder.is_dir():
        return []
    return [
        (child.name, child / filename)
        for child in sorted(folder.iterdir())
        if (child / filename).is_file()
    ]
