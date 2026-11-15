"""Fetch the WA Offsets Register (layer 58 of the SLIP Environment ArcGIS map service).

``fetch_pages`` asks the layer for its row count, then pages through ``query`` ordered by
``objectid`` (``f=json``, ``outSR=7844``) and checks every page: no ArcGIS error body, a
spatial reference of EPSG:7844, all expected fields, an integer ``objectid`` on every feature,
unique ids across pages, and a feature total equal to the reported count. The raw bytes of
each page are kept exactly as received.

``store_offsets_snapshot`` writes the pages as an append-only folder
``raw/offsets/<as_of>/`` holding ``page-0001.json``, ``page-0002.json`` and so on, with
``snapshot.json`` written last. The folder is built under a hidden temporary name and renamed
into place, so a failed run leaves no partial snapshot. A fetch whose pages hash (SHA-256 of
the concatenated page bytes) like an existing snapshot writes nothing. ``ingest_offsets`` ties
this to the data-root manifest and the ``data/SOURCES.md`` row. ``estimate_offsets`` makes two
requests and stores nothing. Nothing here reaches the network unless the caller passes a
``fetch`` callable (the CLI does so only after ``--yes``).

``curate_offsets`` turns one raw snapshot into two files under ``curated/offsets/``: a rows file
(``rows/<as_of>.parquet``, every attribute of every polygon row exactly as received, no geometry)
and a geometry file (``geometry/<as_of>.parquet``, one dissolved geometry per offset in
EPSG:7844 with its area in hectares measured in EPSG:3577 and a coordinate fingerprint). All
checks run before anything is written.

``curate_offset_accu_overlap`` writes ``curated/offset_accu_overlap.parquet``: one row for each
pair of a current offset (latest geometry file) and an ACCU project (latest curated boundaries)
whose polygons share positive area. It states geometry only: the overlap in hectares measured
in EPSG:3577, the overlap as a share of the offset and of the project, whether the overlap
touches the project's CEA polygons (null without a CEA file or CEA polygon for the project)
and whether the overlap is under one 10 m pixel. Pairs that only touch along an edge or at a
point get no row. The file is rewritten on every run and keeps no history.
"""

from __future__ import annotations

import hashlib
import http.client
import json
import math
import os
import shutil
import tempfile
import urllib.parse
from collections.abc import Iterable
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import geopandas as gpd
import pandas as pd
import pyarrow as pa
import pyarrow.parquet as pq
import pyogrio
import shapely
from geoframe.crs import expect_epsg

from accu_tracker.boundaries import area_ha_3577, repair_geometries
from accu_tracker.budget import format_bytes
from accu_tracker.cea import latest_boundaries_path
from accu_tracker.config import OFFSETS_SNAPSHOT_FILENAME, Paths
from accu_tracker.fetchlog import record_fetch
from accu_tracker.ingest import Fetch, Snapshot, _today, validate_as_of
from accu_tracker.sources import SourceRow

OFFSETS_SOURCE = "WA Offsets Register - Offsets (DWER-078)"
OFFSETS_LAYER_URL = (
    "https://public-services.slip.wa.gov.au/public/rest/services/SLIP_Public_Services"
    "/Environment/MapServer/58"
)
OFFSETS_QUERY_URL = OFFSETS_LAYER_URL + "/query"
OFFSETS_CRS = "EPSG:7844"
OFFSETS_EPSG = 7844
DEFAULT_PAGE_SIZE = 500
MAX_PAGE_SIZE = 10000
"""The service's maxRecordCount."""
ESTIMATE_SAMPLE_SIZE = 25

EXPECTED_FIELDS: tuple[str, ...] = tuple(
    (
        "objectid id p_id p_number p_name p_status p_p_status p_version p_propnent p_location "
        "p_bioreg p_ass_crt p_rimpact p_off_con p_s_proc p_area d_id d_date d_mstmtno o_con_st "
        "o_id o_type o_rationle o_sec_arg o_loc_id o_loc_text o_area o_bioreg o_gov_argmt "
        "o_del_agent"
    ).split()
)

# OFFSETS_LICENCE and OFFSETS_REDISTRIBUTE_PUBLIC are first-fetch values only: once a row
# exists, data/SOURCES.md is the authority and ingest_offsets keeps its licence and
# redistribute_public.
OFFSETS_LICENCE = (
    "Not settled: Custom (Active Acceptance) on the WA data catalogue record; Creative Commons "
    "Non-Commercial (Any) in the SLIP layer description; see "
    "docs/research/2026-11-15-wa-offsets-register-licence.md"
)
OFFSETS_REDISTRIBUTE_PUBLIC = "false"

FIXED_PARAMETERS = {
    "where": "1=1",
    "outFields": "*",
    "outSR": str(OFFSETS_EPSG),
    "f": "json",
    "orderByFields": "objectid",
}
"""The query parameters every page request carries; offset and record count vary."""

AREA_EPSG = 3577
FINGERPRINT_GRID = 1e-7
"""Snapping grid in degrees for ``geometry_fingerprint``."""
ROWS_COLUMNS: tuple[str, ...] = (*EXPECTED_FIELDS, "as_of")
GEOMETRY_COLUMNS: tuple[str, ...] = (
    "offset_id",
    "as_of",
    "polygon_count",
    "repaired_count",
    "computed_area_ha",
    "area_crs",
    "geometry_fingerprint",
    "geometry",
)
INTEGER_FIELDS = ("objectid", "id")

PAGE_PREFIX = "page-"
PAGE_SUFFIX = ".json"
MAX_REPORTED_IDS = 5


def count_url() -> str:
    query = [("where", "1=1"), ("returnCountOnly", "true"), ("f", "json")]
    return OFFSETS_QUERY_URL + "?" + urllib.parse.urlencode(query)


def page_url(offset: int, size: int) -> str:
    query = [
        *FIXED_PARAMETERS.items(),
        ("resultOffset", offset),
        ("resultRecordCount", size),
    ]
    return OFFSETS_QUERY_URL + "?" + urllib.parse.urlencode(query)


def _validate_page_size(page_size: int) -> int:
    if isinstance(page_size, bool) or not isinstance(page_size, int):
        raise ValueError(f"page size {page_size!r} must be an integer")
    if not 1 <= page_size <= MAX_PAGE_SIZE:
        raise ValueError(f"page size {page_size} must be between 1 and {MAX_PAGE_SIZE}")
    return page_size


def _get(fetch: Fetch, url: str) -> bytes:
    try:
        body, _ = fetch(url)
    except (OSError, http.client.HTTPException) as error:
        raise ValueError(f"offsets request failed ({url}): {error}") from error
    return body


def _parse_json(body: bytes, label: str) -> Any:
    try:
        return json.loads(body)
    except ValueError as error:  # JSONDecodeError and UnicodeDecodeError
        raise ValueError(f"{label} is not valid JSON: {error}") from error


def _raise_service_error(parsed: Any, label: str) -> None:
    if isinstance(parsed, dict) and "error" in parsed:
        error = parsed["error"]
        message = error.get("message") if isinstance(error, dict) else error
        raise ValueError(f"{label}: service returned an error: {message}")


def _parse_count(body: bytes) -> int:
    parsed = _parse_json(body, "count response")
    _raise_service_error(parsed, "count response")
    count = parsed.get("count") if isinstance(parsed, dict) else None
    if isinstance(count, bool) or not isinstance(count, int):
        raise ValueError(f'count response must be {{"count": <integer>}}, got {body[:200]!r}')
    if count == 0:
        raise ValueError("service reports count is 0; the layer returned no rows")
    if count < 0:
        raise ValueError(f"service reports a negative count: {count}")
    return count


def _check_page(body: bytes, label: str) -> dict[str, Any]:
    """Parse one page and raise unless it is a complete EPSG:7844 page of the layer."""
    page = _parse_json(body, label)
    _raise_service_error(page, label)
    if not isinstance(page, dict):
        raise ValueError(f"{label} is not a JSON object")
    features = page.get("features")
    if not isinstance(features, list):
        raise ValueError(f"{label} has no features list")
    spatial = page.get("spatialReference")
    if not isinstance(spatial, dict) or OFFSETS_EPSG not in (
        spatial.get("wkid"),
        spatial.get("latestWkid"),
    ):
        raise ValueError(
            f"{label} spatialReference as received is {json.dumps(spatial)}, "
            f"expected EPSG:{OFFSETS_EPSG}"
        )
    fields = page.get("fields")
    if not isinstance(fields, list) or not all(isinstance(f, dict) for f in fields):
        raise ValueError(f"{label} has no fields list")
    names = {f.get("name") for f in fields}
    missing = [name for name in EXPECTED_FIELDS if name not in names]
    if missing:
        raise ValueError(f"{label} is missing fields: {', '.join(missing)}")
    for index, feature in enumerate(features):
        attributes = feature.get("attributes") if isinstance(feature, dict) else None
        if not isinstance(attributes, dict):
            raise ValueError(f"{label} feature {index} has no attributes")
        objectid = attributes.get("objectid")
        if isinstance(objectid, bool) or not isinstance(objectid, int):
            raise ValueError(f"{label} feature {index} has no integer objectid: {objectid!r}")
    return page


@dataclass(frozen=True)
class OffsetsFetched:
    count: int
    pages: list[bytes]
    page_size: int


def fetch_pages(fetch: Fetch, page_size: int) -> OffsetsFetched:
    """Request the count and every page; return the raw page bytes. Touches no file."""
    _validate_page_size(page_size)
    count = _parse_count(_get(fetch, count_url()))
    max_pages = math.ceil(count / page_size) + 1
    pages: list[bytes] = []
    objectids: list[int] = []
    offset = 0
    while True:
        number = len(pages) + 1
        if number > max_pages:
            raise ValueError(
                f"service reports count {count} but still has more rows after {len(pages)} "
                f"pages holding {len(objectids)} features"
            )
        body = _get(fetch, page_url(offset, page_size))
        page = _check_page(body, f"page {number}")
        pages.append(body)
        features = page["features"]
        objectids.extend(feature["attributes"]["objectid"] for feature in features)
        if not features or page.get("exceededTransferLimit") is not True:
            break
        offset += page_size
    if len(objectids) != count:
        raise ValueError(f"service reports count {count} but pages hold {len(objectids)} features")
    repeated = sorted({oid for oid in objectids if objectids.count(oid) > 1})
    if repeated:
        shown = ", ".join(str(oid) for oid in repeated[:MAX_REPORTED_IDS])
        raise ValueError(f"objectid repeats across pages: {shown}")
    return OffsetsFetched(count=count, pages=pages, page_size=page_size)


def page_files(folder: Path) -> list[Path]:
    """The ``page-*.json`` files of a snapshot folder, sorted by name."""
    return sorted(folder.glob(f"{PAGE_PREFIX}*{PAGE_SUFFIX}"))


def snapshot_checksum(page_bytes: Iterable[bytes]) -> str:
    """SHA-256 hex digest of the page bytes concatenated in order."""
    digest = hashlib.sha256()
    for chunk in page_bytes:
        digest.update(chunk)
    return digest.hexdigest()


def _folder_checksum(folder: Path) -> str:
    return snapshot_checksum(path.read_bytes() for path in page_files(folder))


def store_offsets_snapshot(
    paths: Paths,
    as_of: str,
    pages: list[bytes],
    *,
    count: int,
    page_size: int,
    fetched_on: str,
) -> Snapshot:
    """Write ``pages`` under ``raw/offsets/<as_of>/`` unless an identical snapshot exists.

    Identity is the checksum recomputed from each existing folder's page files, not from its
    ``snapshot.json``. A different snapshot already in the ``as_of`` folder raises
    ``FileExistsError`` and is left untouched.
    """
    validate_as_of(as_of)
    checksum = snapshot_checksum(pages)
    for known_as_of, known_sidecar in paths.offsets_snapshots():
        known_folder = known_sidecar.parent
        if _folder_checksum(known_folder) == checksum:
            return Snapshot("offsets", known_as_of, known_folder, checksum, created=False)
    folder = paths.offsets_dir / as_of
    if folder.exists():
        raise FileExistsError(f"{folder} exists with different content; snapshots are append-only")
    paths.offsets_dir.mkdir(parents=True, exist_ok=True)
    temp = Path(tempfile.mkdtemp(dir=paths.offsets_dir, prefix=f".{as_of}."))
    try:
        temp.chmod(0o755)
        entries: list[dict[str, str]] = []
        for number, body in enumerate(pages, start=1):
            name = f"{PAGE_PREFIX}{number:04d}{PAGE_SUFFIX}"
            (temp / name).write_bytes(body)
            entries.append({"file": name, "sha256": hashlib.sha256(body).hexdigest()})
        record = {
            "as_of": as_of,
            "checksum": checksum,
            "count": count,
            "fetched_on": fetched_on,
            "page_size": page_size,
            "pages": entries,
            "query_url": OFFSETS_QUERY_URL,
            "parameters": dict(FIXED_PARAMETERS),
        }
        text = json.dumps(record, indent=2, sort_keys=True) + "\n"
        (temp / OFFSETS_SNAPSHOT_FILENAME).write_text(text, encoding="utf-8")
        os.replace(temp, folder)
    except BaseException:
        shutil.rmtree(temp, ignore_errors=True)
        raise
    if _folder_checksum(folder) != checksum:
        raise OSError(f"checksum mismatch after writing {folder}")
    return Snapshot("offsets", as_of, folder, checksum, created=True)


@dataclass(frozen=True)
class OffsetsResult:
    snapshot: Snapshot
    count: int
    pages: int
    page_size: int


def _notes(as_of: str) -> str:
    return (
        f"snapshot as_of {as_of}; Esri JSON pages at raw/offsets/{as_of}/page-NNNN.json with "
        "snapshot.json; per-fetch checksums are in manifest/fetches.jsonl and the checksum "
        "cell is the first fetch; redistribute_public stays false until Jarrod changes it"
    )


def ingest_offsets(
    paths: Paths,
    *,
    sources_md: Path,
    fetch: Fetch | None,
    page_size: int = DEFAULT_PAGE_SIZE,
    as_of: str | None = None,
    today: str | None = None,
) -> OffsetsResult:
    """Fetch every page of the layer, store them as a snapshot and log the fetch.

    ``as_of`` defaults to the fetch date and is validated, like ``page_size``, before the
    first request. The manifest line is written for a duplicate too (``created`` false).
    """
    if fetch is None:
        raise ValueError("downloading needs --yes on a metered connection (no fetch function)")
    fetched_on = today or _today()
    snapshot_as_of = validate_as_of(as_of) if as_of is not None else fetched_on
    _validate_page_size(page_size)
    fetched = fetch_pages(fetch, page_size)
    snapshot = store_offsets_snapshot(
        paths,
        snapshot_as_of,
        fetched.pages,
        count=fetched.count,
        page_size=page_size,
        fetched_on=fetched_on,
    )
    record_fetch(
        paths,
        sources_md=sources_md,
        dataset="offsets",
        as_of=snapshot.as_of,
        path=snapshot.path,
        created=snapshot.created,
        url=OFFSETS_QUERY_URL,
        keep_existing_terms=True,
        row=SourceRow(
            source=OFFSETS_SOURCE,
            url=OFFSETS_LAYER_URL,
            licence=OFFSETS_LICENCE,
            fetch_date=fetched_on,
            checksum=snapshot.checksum,
            crs=OFFSETS_CRS,
            redistribute_public=OFFSETS_REDISTRIBUTE_PUBLIC,
            notes=_notes(snapshot.as_of),
        ),
    )
    return OffsetsResult(snapshot, fetched.count, len(fetched.pages), page_size)


@dataclass(frozen=True)
class OffsetsEstimate:
    count: int
    sample_features: int
    sample_bytes: int
    pages: int
    page_size: int
    estimated_bytes: int

    def summary(self) -> str:
        return (
            f"offsets: {self.count} rows; sample of {self.sample_features} features is "
            f"{self.sample_bytes} bytes; estimated download about "
            f"{format_bytes(self.estimated_bytes)} uncompressed in {self.pages} pages of up to "
            f"{self.page_size} (approximate; the sample is the first rows by objectid; "
            "nothing stored)"
        )


def estimate_offsets(fetch: Fetch, *, page_size: int = DEFAULT_PAGE_SIZE) -> OffsetsEstimate:
    """Estimate the download from the count and a small sample page; store nothing."""
    _validate_page_size(page_size)
    count = _parse_count(_get(fetch, count_url()))
    body = _get(fetch, page_url(0, ESTIMATE_SAMPLE_SIZE))
    features = _check_page(body, "sample page")["features"]
    if not features:
        raise ValueError("sample page has no features")
    serialised = json.dumps(features, separators=(",", ":"), ensure_ascii=False).encode("utf-8")
    features_bytes = min(max(len(serialised) - 2, 0), len(body))
    envelope = len(body) - features_bytes
    per_feature = features_bytes / len(features)
    pages = math.ceil(count / page_size)
    return OffsetsEstimate(
        count=count,
        sample_features=len(features),
        sample_bytes=len(body),
        pages=pages,
        page_size=page_size,
        estimated_bytes=round(pages * envelope + count * per_feature),
    )


def geometry_fingerprint(geometry: shapely.Geometry) -> str:
    """SHA-256 hex digest of the geometry's coordinates snapped to a 1e-7 degree grid.

    The geometry is snapped with ``shapely.set_precision``, put in canonical form with
    ``shapely.normalize`` and hashed as WKB. The digest is equal for identical coordinates under
    a rotated ring start, a reversed ring direction and reordered parts.

    Its tolerance of float noise is best effort only. Snapping to a grid flips any coordinate that
    noise moves across a rounding boundary: an offline test showed noise of 0.000000001 degrees
    changed the digest in 376 of 400 trials on a 200-vertex polygon. The digest holds for
    coordinates with at most 6 decimals plus noise of at most 1e-12 degrees (the fixture's case)
    but not in general. No tolerance comparison between snapshots is built.
    """
    snapped = shapely.set_precision(geometry, FINGERPRINT_GRID)
    return hashlib.sha256(shapely.to_wkb(shapely.normalize(snapped))).hexdigest()


@dataclass(frozen=True)
class OffsetsCurated:
    as_of: str
    polygon_rows: int
    offsets: int
    repaired: int
    rows_path: Path
    geometry_path: Path

    def summary(self) -> str:
        return (
            f"offsets {self.as_of}: {self.polygon_rows} polygon rows, {self.offsets} offsets, "
            f"{self.repaired} repaired -> {self.rows_path}, {self.geometry_path}"
        )


def _polygonal_parts(geometry: shapely.Geometry, objectids: str) -> list[shapely.Polygon]:
    """The non-empty polygons inside a repaired geometry; raise when none remain."""
    parts = [
        part
        for part in shapely.get_parts(geometry)
        if isinstance(part, shapely.Polygon) and not part.is_empty
    ]
    if not parts:
        raise ValueError(f"offsets geometry for objectid {objectids} has no polygon after repair")
    return parts


def _read_pages(folder: Path) -> tuple[list[dict[str, Any]], list[shapely.Geometry]]:
    """Attributes and geometry of every feature, page by page; checks CRS, order and count."""
    pages = page_files(folder)
    if not pages:
        raise ValueError(f"offsets snapshot folder {folder} has no page files")
    attributes: list[dict[str, Any]] = []
    geometries: list[shapely.Geometry] = []
    for page_path in pages:
        page = json.loads(page_path.read_text(encoding="utf-8"))
        spatial = page.get("spatialReference") if isinstance(page, dict) else None
        if not isinstance(spatial, dict) or OFFSETS_EPSG not in (
            spatial.get("wkid"),
            spatial.get("latestWkid"),
        ):
            raise ValueError(
                f"{page_path} spatialReference as received is {json.dumps(spatial)}, "
                f"expected EPSG:{OFFSETS_EPSG}"
            )
        features = page["features"]
        frame = pyogrio.read_dataframe(page_path)
        expect_epsg(frame.crs, OFFSETS_EPSG)
        expected_ids = [feature["attributes"]["objectid"] for feature in features]
        if len(frame) != len(features) or frame["objectid"].tolist() != expected_ids:
            raise ValueError(f"{page_path} geometry read does not match its features in order")
        for feature in features:
            row = feature["attributes"]
            missing = [name for name in EXPECTED_FIELDS if name not in row]
            if missing:
                raise ValueError(
                    f"{page_path} objectid {row.get('objectid')} is missing {', '.join(missing)}"
                )
            attributes.append({name: row[name] for name in EXPECTED_FIELDS})
        geometries.extend(frame.geometry.tolist())
    return attributes, geometries


def _check_rows(attributes: list[dict[str, Any]], geometries: list[shapely.Geometry]) -> None:
    for row, geometry in zip(attributes, geometries, strict=True):
        objectid = row["objectid"]
        offset_id = row["o_id"]
        if not isinstance(offset_id, str) or not offset_id.strip():
            raise ValueError(f"offsets objectid {objectid} has a blank or missing o_id")
        if geometry is None or geometry.is_empty:
            raise ValueError(f"offsets objectid {objectid} has a null or empty geometry")


def _offset_order(offset_ids: Iterable[str]) -> list[str]:
    unique = set(offset_ids)
    if all(value.isdigit() for value in unique):
        return sorted(unique, key=int)
    return sorted(unique)


def _dissolve(
    attributes: list[dict[str, Any]], geometries: list[shapely.Geometry], as_of: str
) -> gpd.GeoDataFrame:
    rows = gpd.GeoDataFrame(
        {
            "o_id": [row["o_id"].strip() for row in attributes],
            "objectid": [row["objectid"] for row in attributes],
        },
        geometry=geometries,
        crs=f"EPSG:{OFFSETS_EPSG}",
    )
    repaired = repair_geometries(rows)
    records: list[dict[str, Any]] = []
    for offset_id in _offset_order(repaired["o_id"]):
        group = repaired[repaired["o_id"] == offset_id]
        parts: list[shapely.Polygon] = []
        for objectid, geometry in zip(group["objectid"], group.geometry, strict=True):
            parts.extend(_polygonal_parts(geometry, str(objectid)))
        dissolved = shapely.union_all(parts)
        records.append(
            {
                "offset_id": offset_id,
                "as_of": as_of,
                "polygon_count": len(group),
                "repaired_count": int(group["geometry_repaired"].sum()),
                "geometry_fingerprint": geometry_fingerprint(dissolved),
                "geometry": dissolved,
            }
        )
    gdf = gpd.GeoDataFrame(records, geometry="geometry", crs=f"EPSG:{OFFSETS_EPSG}")
    gdf["computed_area_ha"] = area_ha_3577(gdf)
    gdf["area_crs"] = f"EPSG:{AREA_EPSG}"
    gdf = gdf[list(GEOMETRY_COLUMNS)]
    expect_epsg(gdf.crs, OFFSETS_EPSG)
    return gdf


def _rows_table(attributes: list[dict[str, Any]], as_of: str) -> pa.Table:
    fields = [
        pa.field(name, pa.int64() if name in INTEGER_FIELDS else pa.string())
        for name in ROWS_COLUMNS
    ]
    columns = {name: [row[name] for row in attributes] for name in EXPECTED_FIELDS}
    columns["as_of"] = [as_of] * len(attributes)
    return pa.table(columns, schema=pa.schema(fields))


def _replace_atomically(path: Path, write: Any) -> None:
    """Write through ``write(temporary_path)`` in the target folder, then rename into place."""
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_name(f".{path.name}.tmp")
    try:
        write(temporary)
        os.replace(temporary, path)
    finally:
        temporary.unlink(missing_ok=True)


def curate_offsets(paths: Paths, as_of: str) -> OffsetsCurated:
    """Curate ``raw/offsets/<as_of>/`` into a rows file and a dissolved geometry file.

    Reads and checks every page before writing, so a failure leaves no output. A rerun
    overwrites both files.
    """
    folder = paths.offsets_dir / as_of
    if not folder.is_dir():
        raise FileNotFoundError(f"no offsets snapshot folder {folder}")
    attributes, geometries = _read_pages(folder)
    snapshot_file = folder / OFFSETS_SNAPSHOT_FILENAME
    if snapshot_file.exists():
        count = json.loads(snapshot_file.read_text(encoding="utf-8")).get("count")
        if count != len(attributes):
            raise ValueError(
                f"{snapshot_file} count is {count} but the pages hold {len(attributes)} features"
            )
    _check_rows(attributes, geometries)
    geometry_frame = _dissolve(attributes, geometries, as_of)
    table = _rows_table(attributes, as_of)

    rows_path = paths.offsets_rows_parquet(as_of)
    geometry_path = paths.offsets_geometry_parquet(as_of)
    _replace_atomically(
        rows_path,
        # pyarrow ships incomplete type stubs for write_table
        lambda target: pq.write_table(table, target),  # type: ignore[no-untyped-call]
    )
    _replace_atomically(
        geometry_path, lambda target: geometry_frame.to_parquet(target, index=False)
    )
    return OffsetsCurated(
        as_of=as_of,
        polygon_rows=len(attributes),
        offsets=len(geometry_frame),
        repaired=int(geometry_frame["repaired_count"].sum()),
        rows_path=rows_path,
        geometry_path=geometry_path,
    )


OVERLAP_COLUMNS: tuple[str, ...] = (
    "offset_id",
    "project_id",
    "overlap_ha",
    "share_of_offset",
    "share_of_project",
    "touches_cea",
    "cea_overlap_ha",
    "is_sliver",
    "offsets_as_of",
    "boundaries_as_of",
    "area_crs",
)
SLIVER_HA = 0.01
"""One 10 m Sentinel-2 pixel in hectares: an overlap below this is flagged as a sliver."""
_SQUARE_METRES_PER_HA = 10_000
_OVERLAP_SCHEMA = pa.schema(
    [
        ("offset_id", pa.string()),
        ("project_id", pa.string()),
        ("overlap_ha", pa.float64()),
        ("share_of_offset", pa.float64()),
        ("share_of_project", pa.float64()),
        ("touches_cea", pa.bool_()),
        ("cea_overlap_ha", pa.float64()),
        ("is_sliver", pa.bool_()),
        ("offsets_as_of", pa.string()),
        ("boundaries_as_of", pa.string()),
        ("area_crs", pa.string()),
    ]
)


def _in_area_crs(frame: gpd.GeoDataFrame, id_column: str, label: str) -> gpd.GeoDataFrame:
    expect_epsg(frame.crs, OFFSETS_EPSG)
    if frame[id_column].duplicated().any():
        raise ValueError(f"{label} {id_column} is not unique")
    projected = frame.to_crs(AREA_EPSG)
    expect_epsg(projected.crs, AREA_EPSG)
    return projected


def offset_accu_overlap(
    offsets: gpd.GeoDataFrame,
    boundaries: gpd.GeoDataFrame,
    cea: gpd.GeoDataFrame | None,
    *,
    offsets_as_of: str,
    boundaries_as_of: str,
) -> pd.DataFrame:
    """Pairs of an offset and an ACCU project whose polygons share positive area.

    All inputs are EPSG:7844 and are measured in EPSG:3577. ``cea`` is optional; without it,
    or for a project with no CEA polygon, ``touches_cea`` and ``cea_overlap_ha`` are null.
    Pairs that only share an edge or a point get no row.
    """
    offset_area = _in_area_crs(offsets, "offset_id", "offsets")
    project_area = _in_area_crs(boundaries, "project_id", "boundaries")
    cea_unions: dict[str, shapely.Geometry] = {}
    if cea is not None:
        expect_epsg(cea.crs, OFFSETS_EPSG)
        cea_area = cea.to_crs(AREA_EPSG)
        expect_epsg(cea_area.crs, AREA_EPSG)
        for project_id, group in cea_area.groupby("project_id"):
            cea_unions[str(project_id)] = shapely.union_all(list(group.geometry))

    offset_ids = offset_area["offset_id"].tolist()
    project_ids = project_area["project_id"].tolist()
    offset_geometries = list(offset_area.geometry)
    project_geometries = list(project_area.geometry)
    tree = shapely.STRtree(project_geometries)
    offset_positions, project_positions = tree.query(offset_geometries, predicate="intersects")

    records: list[dict[str, Any]] = []
    for offset_position, project_position in zip(
        offset_positions.tolist(), project_positions.tolist(), strict=True
    ):
        offset_geometry = offset_geometries[offset_position]
        project_geometry = project_geometries[project_position]
        shared = shapely.intersection(offset_geometry, project_geometry)
        if shared.area <= 0:
            continue
        overlap_ha = shared.area / _SQUARE_METRES_PER_HA
        project_id = project_ids[project_position]
        touches_cea: bool | None = None
        cea_overlap_ha = float("nan")
        if project_id in cea_unions:
            cea_overlap_ha = (
                shapely.intersection(shared, cea_unions[project_id]).area / _SQUARE_METRES_PER_HA
            )
            touches_cea = cea_overlap_ha > 0
        records.append(
            {
                "offset_id": offset_ids[offset_position],
                "project_id": project_id,
                "overlap_ha": overlap_ha,
                "share_of_offset": min(
                    overlap_ha / (offset_geometry.area / _SQUARE_METRES_PER_HA), 1.0
                ),
                "share_of_project": min(
                    overlap_ha / (project_geometry.area / _SQUARE_METRES_PER_HA), 1.0
                ),
                "touches_cea": touches_cea,
                "cea_overlap_ha": cea_overlap_ha,
                "is_sliver": overlap_ha < SLIVER_HA,
                "offsets_as_of": offsets_as_of,
                "boundaries_as_of": boundaries_as_of,
                "area_crs": f"EPSG:{AREA_EPSG}",
            }
        )
    result = pd.DataFrame(records, columns=list(OVERLAP_COLUMNS))
    result = result.astype(
        {
            "overlap_ha": "float64",
            "share_of_offset": "float64",
            "share_of_project": "float64",
            "touches_cea": "boolean",
            "cea_overlap_ha": "float64",
            "is_sliver": "bool",
        }
    )
    order = {offset_id: rank for rank, offset_id in enumerate(_offset_order(result["offset_id"]))}
    result = result.assign(_rank=result["offset_id"].map(order))
    result = result.sort_values(["_rank", "project_id"]).drop(columns="_rank")
    return result.reset_index(drop=True)


@dataclass(frozen=True)
class OverlapCurated:
    path: Path
    pairs: int
    offsets_as_of: str
    boundaries_as_of: str | None
    cea_used: bool
    boundaries_folder: Path

    def summary(self) -> str:
        if self.boundaries_as_of is None:
            return (
                f"offset overlap: no curated boundaries under {self.boundaries_folder}; "
                f"wrote an empty table (run accu-tracker curate boundaries) -> {self.path}"
            )
        cea = "CEA used" if self.cea_used else "no CEA file"
        return (
            f"offset overlap: {self.pairs} pairs (offsets {self.offsets_as_of}, "
            f"boundaries {self.boundaries_as_of}, {cea}) -> {self.path}"
        )


def curate_offset_accu_overlap(paths: Paths) -> OverlapCurated:
    """Write ``curated/offset_accu_overlap.parquet`` from the latest offsets and boundaries.

    The file holds the latest state only and is rewritten on every call. Without curated
    boundaries it is written with no rows.
    """
    geometry_folder = paths.offsets_curated / "geometry"
    geometry_files = sorted(geometry_folder.glob("*.parquet"))
    if not geometry_files:
        raise FileNotFoundError(f"no curated offsets geometry under {geometry_folder}")
    offsets_path = geometry_files[-1]
    offsets_as_of = offsets_path.stem
    boundaries_path = latest_boundaries_path(paths)
    target = paths.offset_accu_overlap_parquet
    cea_used = False
    if boundaries_path is None:
        result = pd.DataFrame(columns=list(OVERLAP_COLUMNS))
        boundaries_as_of = None
    else:
        boundaries_as_of = boundaries_path.stem
        offsets = gpd.read_parquet(offsets_path, columns=["offset_id", "geometry"])
        boundaries = gpd.read_parquet(boundaries_path, columns=["project_id", "geometry"])
        cea = None
        if paths.cea_parquet.exists():
            cea = gpd.read_parquet(paths.cea_parquet, columns=["project_id", "geometry"])
            cea_used = True
        result = offset_accu_overlap(
            offsets,
            boundaries,
            cea,
            offsets_as_of=offsets_as_of,
            boundaries_as_of=boundaries_as_of,
        )
    table = pa.Table.from_pandas(result, schema=_OVERLAP_SCHEMA, preserve_index=False)
    _replace_atomically(
        target,
        # pyarrow ships incomplete type stubs for write_table
        lambda path: pq.write_table(table, path),  # type: ignore[no-untyped-call]
    )
    return OverlapCurated(
        path=target,
        pairs=len(result),
        offsets_as_of=offsets_as_of,
        boundaries_as_of=boundaries_as_of,
        cea_used=cea_used,
        boundaries_folder=paths.boundaries_curated,
    )
