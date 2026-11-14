"""Fetch the Carbon Estimation Area (CEA) mapping zips of the WA planting subset.

Flow: ``subset_project_ids`` asks the DuckDB marts which projects are in the
Sentinel-2 subset; ``latest_register_urls`` reads each project's CEA mapping file
URL from the newest raw register snapshot; ``ingest_cea`` validates every URL
(https, host exactly ``cer.gov.au``) before the first request, then fetches one
zip per project and stores it as an append-only raw snapshot at
``raw/cea/<as_of>/<project_id>.zip`` (``as_of`` is the response Last-Modified date).
Each fetch is logged in the data-root manifest and the first fetch adds one
``data/SOURCES.md`` row. Zips are stored as raw bytes only; reading their
contents is read by ``curate_cea``, which writes one GeoParquet of every project's latest
CEA polygons (EPSG:7844, with an EPSG:3577 area in hectares) to ``curated/cea.parquet``,
plus ``area_outside_project_ha_3577`` (the part of each CEA outside its project's polygon in
the latest curated boundaries) and ``project_area_as_of``, both null without a polygon.
Nothing here reaches the network unless the caller
passes a ``fetch`` callable (the CLI does so only after ``--yes``).
"""

from __future__ import annotations

import csv
import http.client
import io
import urllib.parse
import zipfile
from collections.abc import Callable, Collection, Sequence
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path

import duckdb
import geopandas as gpd
import pandas as pd
import pyogrio
import shapely
from geoframe.crs import expect_epsg
from pyproj import CRS
from shapely.geometry import MultiPolygon, Polygon
from shapely.geometry.base import BaseGeometry

from accu_tracker.boundaries import AREA_EPSG, STORAGE_EPSG, area_ha_3577, repair_geometries
from accu_tracker.config import Paths
from accu_tracker.fetchlog import record_fetch
from accu_tracker.ingest import (
    PROJECT_ID_PATTERN,
    Fetch,
    Snapshot,
    as_of_from_headers,
    store_project_snapshot,
)
from accu_tracker.s2_trend import FAMILIES, STATES
from accu_tracker.schema import decode_register
from accu_tracker.sources import SourceRow

CEA_HOST = "cer.gov.au"
CEA_SOURCE = "CER Carbon Estimation Area zips (WA plantings subset)"
CEA_URL_TEMPLATE = "https://cer.gov.au/sites/default/files/projectFiles/<project_id>_CEA.zip"
# CEA_LICENCE and CEA_REDISTRIBUTE_PUBLIC are first-fetch values only: once a row exists,
# data/SOURCES.md is the authority and ingest_cea keeps its licence and redistribute_public.
CEA_LICENCE = (
    "Not stated for project files; cer.gov.au copyright page licenses most website content "
    "CC BY 4.0 unless marked otherwise (https://cer.gov.au/about-us/our-policies/copyright)"
)
CEA_CRS = "EPSG:7844"
CEA_REDISTRIBUTE_PUBLIC = "false"
NO_CEA = frozenset({"", "n/a"})
"""Lower-cased register values that mean the project has no CEA mapping file URL."""

PROJECT_ID_COLUMN = "Project ID"
CEA_URL_COLUMN = "Carbon Estimation Area mapping file URL"


def latest_register_urls(paths: Paths) -> dict[str, str]:
    """``{project_id: url}`` from the newest register snapshot, for projects that have a URL."""
    snapshots = paths.register_snapshots()
    if not snapshots:
        raise FileNotFoundError(
            "no raw register snapshot; run `accu-tracker ingest register` first"
        )
    text = decode_register(snapshots[-1][1].read_bytes())
    reader = csv.DictReader(io.StringIO(text))
    for column in (PROJECT_ID_COLUMN, CEA_URL_COLUMN):
        if column not in (reader.fieldnames or []):
            raise ValueError(f"register snapshot has no {column!r} column")
    urls: dict[str, str] = {}
    for row in reader:
        url = (row[CEA_URL_COLUMN] or "").strip()
        if url.lower() not in NO_CEA:
            urls[(row[PROJECT_ID_COLUMN] or "").strip()] = url
    return urls


def validate_cea_url(project_id: str, url: str) -> None:
    """Raise unless ``url`` is an https URL whose host is exactly ``cer.gov.au``."""
    try:
        parts = urllib.parse.urlsplit(url)
        host = parts.hostname
    except ValueError:
        parts, host = None, None
    if parts is None or parts.scheme != "https" or host != CEA_HOST or "@" in parts.netloc:
        raise ValueError(f"CEA URL for {project_id} must be https://{CEA_HOST}/...: {url!r}")


def validate_cea_bytes(project_id: str, data: bytes) -> None:
    if not zipfile.is_zipfile(io.BytesIO(data)):
        raise ValueError(f"CEA download for {project_id} is not a zip archive")


def subset_project_ids(
    paths: Paths, states: Sequence[str] = STATES, families: Sequence[str] = FAMILIES
) -> set[str]:
    """Project ids of the Sentinel-2 subset in ``marts.fct_project_area``."""
    if not paths.duckdb.is_file():
        raise FileNotFoundError(
            f"{paths.duckdb} not found; run `accu-tracker load` and `accu-tracker dbt build` first"
        )
    con = duckdb.connect(str(paths.duckdb), read_only=True)
    try:
        # Mirrors s2_trend.load_subset's filter; a test pins the two together.
        rows = con.execute(
            "select project_id from marts.fct_project_area "
            "where list_contains(?, method_family) "
            "and list_has_any(string_split(states, ','), ?) "
            "order by project_id",
            [list(families), list(states)],
        ).fetchall()
    finally:
        con.close()
    return {project_id for (project_id,) in rows}


@dataclass(frozen=True)
class CeaResult:
    snapshots: list[Snapshot]
    without_url: int
    """Subset projects with no CEA URL in the latest register snapshot."""

    @property
    def created(self) -> int:
        return sum(1 for snapshot in self.snapshots if snapshot.created)

    @property
    def unchanged(self) -> int:
        return len(self.snapshots) - self.created


def _notes(as_of: str) -> str:
    return (
        f"one zip per project at raw/cea/{as_of}/<project_id>.zip; per-file checksums, URLs and "
        "as_of dates are in manifest/fetches.jsonl and the checksum cell is the first zip "
        "fetched; as_of is the response Last-Modified date; ESRI Shapefile zip whose .prj "
        "(GCS_GDA2020) carries no EPSG authority, EPSG:7844 by content; see "
        "docs/research/2026-10-30-cea-zip-format.md; CEA-derived outputs stay local until CER "
        "confirms the licence"
    )


def ingest_cea(
    paths: Paths,
    *,
    sources_md: Path,
    fetch: Fetch | None,
    project_ids: Collection[str],
    today: str | None = None,
    progress: Callable[[Snapshot], None] | None = None,
) -> CeaResult:
    """Snapshot the CEA zip of every project in ``project_ids`` that has a register URL.

    ``progress`` is called with each project's snapshot as soon as it is stored and logged,
    so a caller can report a long run as it goes. A failed download raises ``ValueError``
    naming the project id and URL; earlier projects stay stored and logged.
    """
    if fetch is None:
        raise ValueError("downloading needs --yes on a metered connection (no fetch function)")
    fetched_on = today or datetime.now(UTC).date().isoformat()
    urls = latest_register_urls(paths)
    targets = sorted(pid for pid in project_ids if pid in urls)
    without_url = sum(1 for pid in project_ids if pid not in urls)
    for project_id in targets:
        if not PROJECT_ID_PATTERN.fullmatch(project_id):
            raise ValueError(f"project_id {project_id!r} must match [A-Za-z0-9_-]+")
        validate_cea_url(project_id, urls[project_id])
    snapshots: list[Snapshot] = []
    for project_id in targets:
        url = urls[project_id]
        try:
            data, headers = fetch(url)
        except (OSError, http.client.HTTPException) as error:
            raise ValueError(f"CEA download for {project_id} failed ({url}): {error}") from error
        validate_cea_bytes(project_id, data)
        as_of = as_of_from_headers(headers, fetched_on)
        snapshot = store_project_snapshot(
            paths, "cea", as_of, project_id, data, f"{project_id}.zip"
        )
        record_fetch(
            paths,
            sources_md=sources_md,
            dataset="cea",
            as_of=snapshot.as_of,
            path=snapshot.path,
            created=snapshot.created,
            url=url,
            keep_existing_terms=True,
            row=SourceRow(
                source=CEA_SOURCE,
                url=CEA_URL_TEMPLATE,
                licence=CEA_LICENCE,
                fetch_date=fetched_on,
                checksum=snapshot.checksum,
                crs=CEA_CRS,
                redistribute_public=CEA_REDISTRIBUTE_PUBLIC,
                notes=_notes(snapshot.as_of),
            ),
        )
        snapshots.append(snapshot)
        if progress is not None:
            progress(snapshot)
    return CeaResult(snapshots, without_url)


CEA_PROJECT_FIELD = "PROJ_ID"
"""The project attribute in a CEA zip; it carries no per-feature identifier."""

CEA_IGNORED_FIELDS = frozenset({"Shape_Leng", "Shape_Area"})
"""Shapefile length and area fields some zips carry. Their values are never used, because every
area is computed in EPSG:3577, and they never reach the output."""


@dataclass(frozen=True)
class CeaException:
    """A tolerated difference in one project's zip; ``None`` means no difference of that kind.

    ``fields`` is the non-geometry field set the zip may hold in place of ``{PROJ_ID}``, and
    ``proj_id`` is a ``PROJ_ID`` value the zip may hold in place of its own project id.
    """

    fields: frozenset[str] | None = None
    proj_id: str | None = None


CEA_EXCEPTIONS: dict[str, CeaException] = {
    # CER's zip has a single FID field (value 0, one feature) and no PROJ_ID. Its geometry lies
    # in the project area (0.82 of 732.40 ha outside the 771.49 ha project area), so it is
    # accepted as EOP101147.
    "EOP101147": CeaException(fields=frozenset({"FID"})),
    # The zip's PROJ_ID holds ERF270453, which is not in the register and has no boundary.
    # 0.00 of 1,147.94 ha lies outside the 2,001.58 ha project area, so it is accepted as
    # ERF170453.
    "ERF170453": CeaException(proj_id="ERF270453"),
}


def read_cea(zip_path: Path, project_id: str) -> gpd.GeoDataFrame:
    """Read one CEA zip as MultiPolygons in EPSG:7844 with ``project_id``; fail on drift.

    The ``.prj`` is ``GCS_GDA2020`` without an EPSG authority, so the CRS is accepted by
    content and then declared as EPSG:7844. Any other CRS is an error: no transform is
    attempted, because pyproj could fetch grids over the network.

    The non-geometry fields must be exactly ``PROJ_ID`` with the project's own id, apart from
    ``CEA_IGNORED_FIELDS``, which may be present or absent independently. The only other
    differences allowed are the named ones in ``CEA_EXCEPTIONS``. ``PROJ_ID`` must be a single
    value throughout the zip, so a zip mixing the project id with its tolerated alternate is
    an error. No attribute column is
    returned; ``project_id`` is the zip's project id.
    """
    layers = pyogrio.list_layers(f"zip://{zip_path}")
    if len(layers) != 1:
        raise ValueError(f"{zip_path.name}: expected exactly one layer, found {len(layers)}")
    gdf = pyogrio.read_dataframe(f"zip://{zip_path}", layer=str(layers[0][0]))
    if not isinstance(gdf, gpd.GeoDataFrame):
        raise ValueError(f"{zip_path.name}: layer has no geometry (non-spatial table)")
    columns = {column for column in gdf.columns if column != gdf.geometry.name}
    core = columns - CEA_IGNORED_FIELDS
    exception = CEA_EXCEPTIONS.get(project_id)
    if core == {CEA_PROJECT_FIELD}:
        found = gdf[CEA_PROJECT_FIELD].astype("string").str.strip()
        allowed = {project_id}
        if exception is not None and exception.proj_id is not None:
            allowed.add(exception.proj_id)
        if not found.isin(allowed).all():
            tolerated = (
                f" (or the tolerated {exception.proj_id})"
                if exception is not None and exception.proj_id is not None
                else ""
            )
            raise ValueError(
                f"{zip_path.name}: PROJ_ID {sorted(set(found.dropna()))} does not match "
                f"{project_id}{tolerated}"
            )
        if found.nunique() > 1:
            raise ValueError(
                f"{zip_path.name}: PROJ_ID {sorted(set(found))} mixes values; an exception "
                "zip must use one PROJ_ID throughout"
            )
    elif exception is None or exception.fields is None or core != exception.fields:
        missing = sorted({CEA_PROJECT_FIELD} - core)
        extra = sorted(core - {CEA_PROJECT_FIELD})
        raise ValueError(f"{zip_path.name}: CEA schema drifted: missing {missing}, extra {extra}")
    if gdf.crs is None:
        raise ValueError(f"{zip_path.name}: no CRS (.prj missing or unreadable)")
    if not gdf.crs.equals(CRS.from_epsg(STORAGE_EPSG), ignore_axis_order=True):
        raise ValueError(
            f"{zip_path.name}: CRS {gdf.crs.name!r} differs from the spike note (EPSG:7844 by "
            "content); no transform is defined"
        )
    source_crs = gdf.crs.name
    gdf = gdf.set_crs(STORAGE_EPSG, allow_override=True)
    expect_epsg(gdf.crs, STORAGE_EPSG)
    gdf.attrs["source_crs"] = source_crs
    gdf = gdf.drop(columns=[column for column in gdf.columns if column != gdf.geometry.name])
    gdf.insert(0, "project_id", project_id)
    if gdf.geometry.isna().any() or gdf.geometry.is_empty.any():
        raise ValueError(f"{zip_path.name}: null or empty geometry")
    gdf["geometry"] = gdf.geometry.map(_as_multipolygon)
    return gdf


def _as_multipolygon(geometry: BaseGeometry) -> MultiPolygon:
    if isinstance(geometry, Polygon):
        return MultiPolygon([geometry])
    if isinstance(geometry, MultiPolygon):
        return geometry
    raise ValueError(f"CEA geometry is {geometry.geom_type}, expected Polygon or MultiPolygon")


def _polygonal(geometry: BaseGeometry) -> MultiPolygon:
    """Keep only the polygonal parts of a repaired geometry; fail when none remain."""
    parts = [
        part
        for part in shapely.get_parts(geometry)
        if isinstance(part, Polygon) and not part.is_empty
    ]
    if not parts:
        raise ValueError(f"no polygonal part remains after repair ({geometry.geom_type})")
    return MultiPolygon(parts)


def latest_boundaries_path(paths: Paths) -> Path | None:
    """The newest curated boundaries parquet (its stem is the as_of), or ``None``."""
    found = sorted(paths.boundaries_curated.glob("*.parquet"))
    return found[-1] if found else None


def outside_project_ha_3577(cea: gpd.GeoDataFrame, boundaries: gpd.GeoDataFrame) -> pd.Series:
    """Hectares of each CEA row outside its project's polygon, in EPSG:3577.

    NaN where the project has no polygon in ``boundaries``. Both inputs are EPSG:7844.
    """
    expect_epsg(cea.crs, STORAGE_EPSG)
    expect_epsg(boundaries.crs, STORAGE_EPSG)
    if boundaries["project_id"].duplicated().any():
        raise ValueError("boundaries project_id is not unique")
    cea_area = cea.to_crs(AREA_EPSG)
    project_area = boundaries.to_crs(AREA_EPSG)
    expect_epsg(cea_area.crs, AREA_EPSG)
    expect_epsg(project_area.crs, AREA_EPSG)
    parcels = project_area.set_index("project_id").geometry.reindex(cea["project_id"])
    parcels.index = cea.index
    outside = cea_area.geometry.difference(gpd.GeoSeries(parcels, crs=project_area.crs))
    return pd.Series(outside.area / 10_000, index=cea.index, dtype="float64")


@dataclass(frozen=True)
class CeaCurated:
    frame: gpd.GeoDataFrame
    repaired: int
    projects: int
    path: Path
    boundaries_as_of: str | None = None

    def summary(self) -> str:
        outside = (
            f"outside area against boundaries {self.boundaries_as_of}"
            if self.boundaries_as_of is not None
            else "outside area not computed"
        )
        return (
            f"cea: {len(self.frame)} polygons from {self.projects} projects, "
            f"{self.repaired} repaired, {outside} -> {self.path}"
        )


def curate_cea(paths: Paths, out_path: Path | None = None) -> CeaCurated:
    """Curate the latest CEA zip of every project into ``curated/cea.parquet``."""
    project_ids = paths.cea_project_ids()
    if not project_ids:
        raise FileNotFoundError("no raw CEA snapshots; run `accu-tracker ingest cea` first")
    frames: list[gpd.GeoDataFrame] = []
    for project_id in project_ids:
        as_of, zip_path = paths.cea_snapshots(project_id)[-1]
        gdf = read_cea(zip_path, project_id)
        source_crs = str(gdf.attrs["source_crs"])
        gdf = repair_geometries(gdf)
        gdf["geometry"] = gdf.geometry.map(_polygonal)
        gdf.insert(1, "feature_index", range(len(gdf)))
        gdf["area_ha_3577"] = area_ha_3577(gdf)
        gdf["as_of"] = as_of
        gdf["source_crs"] = source_crs
        gdf["source_file"] = f"{as_of}/{project_id}.zip"
        frames.append(gdf)
    out = gpd.GeoDataFrame(pd.concat(frames, ignore_index=True), crs=f"EPSG:{STORAGE_EPSG}")
    out["storage_crs"] = f"EPSG:{STORAGE_EPSG}"
    out["area_crs"] = f"EPSG:{AREA_EPSG}"
    out["area_units"] = "ha"
    out = out.sort_values(["project_id", "feature_index"], ignore_index=True)
    expect_epsg(out.crs, STORAGE_EPSG)
    boundaries_path = latest_boundaries_path(paths)
    position = out.columns.get_loc("area_ha_3577") + 1
    if boundaries_path is None:
        out.insert(position, "area_outside_project_ha_3577", float("nan"))
        out.insert(position + 1, "project_area_as_of", pd.Series([None] * len(out), dtype=object))
    else:
        boundaries = gpd.read_parquet(boundaries_path, columns=["project_id", "geometry"])
        outside = outside_project_ha_3577(out, boundaries)
        has_polygon = out["project_id"].isin(boundaries["project_id"])
        out.insert(position, "area_outside_project_ha_3577", outside)
        out.insert(
            position + 1,
            "project_area_as_of",
            pd.Series(boundaries_path.stem, index=out.index, dtype=object).where(has_polygon, None),
        )
    target = out_path or paths.cea_parquet
    target.parent.mkdir(parents=True, exist_ok=True)
    out.to_parquet(target, index=False)
    repaired = int(out["geometry_repaired"].sum())
    return CeaCurated(
        frame=out,
        repaired=repaired,
        projects=len(project_ids),
        path=target,
        boundaries_as_of=None if boundaries_path is None else boundaries_path.stem,
    )
