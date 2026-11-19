"""Fetch the Western Australia state boundary from the ABS ASGS 2021 states (generalised) layer.

``ingest_abs_states`` makes one ``query`` request to layer 1 of the ASGS2021 STE ArcGIS map
service (``where state_code_2021 = '5'``, ``outSR=7844``, ``f=json``), checks the response and
stores it as the append-only raw snapshot ``raw/abs-states/<as_of>/wa-boundary.json``, exactly
as received. A response whose bytes match an existing snapshot writes nothing. Every fetch is
logged to the data-root manifest and ``data/SOURCES.md`` keeps one row. Nothing here reaches
the network unless the caller passes a ``fetch`` callable (the CLI does so only after
``--yes``). ``read_wa_boundary`` reads a stored snapshot as a one-row GeoDataFrame in
EPSG:7844.
"""

from __future__ import annotations

import http.client
import json
import urllib.parse
from pathlib import Path
from typing import Any

import geopandas as gpd
import pyogrio
import shapely
from geoframe.crs import expect_epsg

from accu_tracker.config import ABS_STATES_FILENAME, Paths
from accu_tracker.fetchlog import record_fetch
from accu_tracker.ingest import Fetch, Snapshot, _today, store_snapshot, validate_as_of
from accu_tracker.sources import SourceRow

ABS_STATES_SOURCE = "ABS ASGS 2021 states (generalised)"
ABS_STATES_LAYER_URL = "https://geo.abs.gov.au/arcgis/rest/services/ASGS2021/STE/MapServer/1"
ABS_STATES_QUERY_URL = ABS_STATES_LAYER_URL + "/query"
# ABS_STATES_LICENCE is a first-fetch value only: once a row exists, data/SOURCES.md is the
# authority and ingest_abs_states keeps its licence and redistribute_public.
ABS_STATES_LICENCE = (
    "CC BY 4.0 (Creative Commons Attribution 4.0 International, service copyright text)"
)
ABS_STATES_CRS = "EPSG:7844"
ABS_STATES_EPSG = 7844
WA_STATE_CODE = "5"
STATE_CODE_FIELD = "state_code_2021"


def query_url() -> str:
    parameters = [
        ("where", f"{STATE_CODE_FIELD} = '{WA_STATE_CODE}'"),
        ("outFields", "*"),
        ("outSR", str(ABS_STATES_EPSG)),
        ("returnGeometry", "true"),
        ("f", "json"),
    ]
    return ABS_STATES_QUERY_URL + "?" + urllib.parse.urlencode(parameters)


def validate_abs_states_bytes(data: bytes) -> None:
    """Raise ValueError naming the problem unless ``data`` is one complete WA polygon response."""
    try:
        body = json.loads(data)
    except ValueError as error:  # JSONDecodeError and UnicodeDecodeError
        raise ValueError(f"ABS states response is not valid JSON: {error}") from error
    if not isinstance(body, dict):
        raise ValueError("ABS states response is not a JSON object")
    if "error" in body:
        detail = body["error"]
        message = detail.get("message") if isinstance(detail, dict) else detail
        raise ValueError(f"ABS states service returned an error: {message}")
    if body.get("geometryType") != "esriGeometryPolygon":
        raise ValueError(
            f"ABS states geometryType is {body.get('geometryType')!r}, expected esriGeometryPolygon"
        )
    spatial = body.get("spatialReference")
    if not isinstance(spatial, dict) or ABS_STATES_EPSG not in (
        spatial.get("wkid"),
        spatial.get("latestWkid"),
    ):
        raise ValueError(
            f"ABS states spatialReference as received is {json.dumps(spatial)}, "
            f"expected EPSG:{ABS_STATES_EPSG}"
        )
    fields = body.get("fields")
    if not isinstance(fields, list) or STATE_CODE_FIELD not in {
        f.get("name") for f in fields if isinstance(f, dict)
    }:
        raise ValueError(f"ABS states response has no {STATE_CODE_FIELD} field")
    if body.get("exceededTransferLimit") is True:
        raise ValueError("ABS states response has exceededTransferLimit true; it is truncated")
    features = body.get("features")
    if not isinstance(features, list) or len(features) != 1:
        count = len(features) if isinstance(features, list) else "no"
        raise ValueError(f"ABS states response must hold exactly one feature, got {count}")
    feature = features[0]
    attributes = feature.get("attributes") if isinstance(feature, dict) else None
    code = attributes.get(STATE_CODE_FIELD) if isinstance(attributes, dict) else None
    if code != WA_STATE_CODE:
        raise ValueError(
            f"ABS states feature {STATE_CODE_FIELD} is {code!r}, expected {WA_STATE_CODE!r}"
        )
    geometry = feature.get("geometry")
    rings = geometry.get("rings") if isinstance(geometry, dict) else None
    if not isinstance(rings, list) or not rings:
        raise ValueError("ABS states feature geometry has no non-empty rings list")


def ingest_abs_states(
    paths: Paths,
    *,
    sources_md: Path,
    fetch: Fetch | None = None,
    as_of: str | None = None,
    today: str | None = None,
) -> Snapshot:
    """Fetch the WA state polygon and store it as ``raw/abs-states/<as_of>/wa-boundary.json``."""
    if fetch is None:
        raise ValueError("downloading needs --yes on a metered connection (no fetch function)")
    fetched_on = today or _today()
    snapshot_as_of = validate_as_of(as_of or fetched_on)
    url = query_url()
    try:
        data, headers = fetch(url)
    except (OSError, http.client.HTTPException) as error:
        raise ValueError(f"ABS states request failed ({url}): {error}") from error
    validate_abs_states_bytes(data)
    snapshot = store_snapshot(
        paths,
        "abs-states",
        snapshot_as_of,
        data,
        ABS_STATES_FILENAME,
        sidecars={"headers.json": json.dumps(headers, indent=2, sort_keys=True)},
    )
    record_fetch(
        paths,
        sources_md=sources_md,
        dataset="abs-states",
        as_of=snapshot.as_of,
        path=snapshot.path,
        created=snapshot.created,
        url=url,
        keep_existing_terms=True,
        row=SourceRow(
            source=ABS_STATES_SOURCE,
            url=ABS_STATES_LAYER_URL,
            licence=ABS_STATES_LICENCE,
            fetch_date=fetched_on,
            checksum=snapshot.checksum,
            crs=ABS_STATES_CRS,
            redistribute_public="true",
            notes=(
                f"snapshot as_of {snapshot.as_of}; "
                f"raw/abs-states/{snapshot.as_of}/{ABS_STATES_FILENAME}; "
                f"filter {STATE_CODE_FIELD} = '{WA_STATE_CODE}'; "
                "Based on Australian Bureau of Statistics data (CC BY 4.0)"
            ),
        ),
    )
    return snapshot


def latest_snapshot(paths: Paths) -> tuple[str, Path] | None:
    """``(as_of, wa-boundary.json path)`` of the newest raw snapshot, or None."""
    snapshots = paths.abs_states_snapshots()
    return snapshots[-1] if snapshots else None


def _polygons(geometry: Any) -> list[Any]:
    """The polygonal parts of a geometry, flattening collections; points and lines are dropped."""
    if geometry.geom_type == "Polygon":
        return [geometry]
    if geometry.geom_type in ("MultiPolygon", "GeometryCollection"):
        return [poly for part in geometry.geoms for poly in _polygons(part)]
    return []


def read_wa_boundary(snapshot_file: Path) -> gpd.GeoDataFrame:
    """Read a stored snapshot as one repaired polygonal row in EPSG:7844."""
    frame = pyogrio.read_dataframe(snapshot_file)
    expect_epsg(frame.crs, ABS_STATES_EPSG)
    if len(frame) != 1:
        raise ValueError(f"{snapshot_file} holds {len(frame)} rows, expected exactly one")
    geometry: Any = frame.geometry.iloc[0]
    if not geometry.is_valid:
        geometry = shapely.make_valid(geometry)
    polygons = _polygons(geometry)
    if not polygons:
        raise ValueError(f"{snapshot_file} has no polygon after repair")
    repaired = shapely.multipolygons(polygons)
    return gpd.GeoDataFrame(
        {STATE_CODE_FIELD: [str(frame[STATE_CODE_FIELD].iloc[0])]},
        geometry=[repaired],
        crs=frame.crs,
    )
