"""Build the invented WA Offsets Register fixture pages, byte for byte reproducibly.

Usage: ``python -I tests/fixtures/offsets/make_offsets_fixture.py [--out <folder>]``
(default output the folder that holds this script).

The fixture copies only the response shape, field names, aliases and category spellings of the
WA Offsets Register ArcGIS service (layer 58 of the SLIP Environment MapServer, ``query`` with
``f=json``) as recorded in ``docs/research/2026-11-15-wa-offsets-service-probe.md`` and
``docs/plans/2026-11-15-offsets-register-design.md``. Every value and coordinate is invented and
no real register record is used. ``tests/fixtures/offsets/README.md`` describes the scenario.

For each of two snapshots (``2026-10-15`` and ``2026-11-15``) the folder ``<out>/<as_of>/``
holds ``count.json`` and ``page-0001.json``, ``page-0002.json`` (pages of 8 features ordered by
``objectid``).

Reproducibility: compact JSON with a trailing newline, fixed key order, no timestamps, and a
fixed-seed ``random.Random`` that is used only for the coordinate noise in snapshot 2.
"""

from __future__ import annotations

import argparse
import json
import random
from collections.abc import Sequence
from pathlib import Path
from typing import Any, Final, NamedTuple

DEFAULT_OUT: Final = Path(__file__).resolve().parent

SNAPSHOT_1: Final = "2026-10-15"
SNAPSHOT_2: Final = "2026-11-15"
PAGE_SIZE: Final = 8
NOISE_SEED: Final = 20261115
NOISE_MAX: Final = 1e-12
LONGITUDE_SHIFT: Final = 0.0005
ROTATION: Final = 3
BLANK: Final = " "
STRING_LENGTH: Final = 255

PART_V: Final = "EP Act Clearing (Part V)"
PART_IV: Final = "EP Act Environmental Impact Assessment (Part IV)"

type Ring = list[list[float]]


class Field(NamedTuple):
    name: str
    esri_type: str
    alias: str


class Project(NamedTuple):
    project_id: str
    number: str
    name: str
    location: str
    bioregion: str
    process: str
    residual_impact: str
    area: str


class Offset(NamedTuple):
    project: str
    decision_date: str
    statement_number: str
    condition_status: str
    offset_type: str
    area: str


# The field list in the order the service gives it. The OBJECTID and ID aliases are assumed;
# the others are the aliases recorded in the design.
FIELDS: Final = (
    Field("objectid", "esriFieldTypeOID", "OBJECTID"),
    Field("id", "esriFieldTypeInteger", "ID"),
    Field("p_id", "esriFieldTypeString", "Project ID"),
    Field("p_number", "esriFieldTypeString", "Project number"),
    Field("p_name", "esriFieldTypeString", "Project name"),
    Field("p_status", "esriFieldTypeString", "Published Status"),
    Field("p_p_status", "esriFieldTypeString", "Project status"),
    Field("p_version", "esriFieldTypeString", "Project version"),
    Field("p_propnent", "esriFieldTypeString", "Proponents"),
    Field("p_location", "esriFieldTypeString", "Project location"),
    Field("p_bioreg", "esriFieldTypeString", "Project bioregions"),
    Field("p_ass_crt", "esriFieldTypeString", "Assessment criterion"),
    Field("p_rimpact", "esriFieldTypeString", "Residual impact"),
    Field("p_off_con", "esriFieldTypeString", "Offset conditions"),
    Field("p_s_proc", "esriFieldTypeString", "Statutory process"),
    Field("p_area", "esriFieldTypeString", "Approved project area (ha)"),
    Field("d_id", "esriFieldTypeString", "Decision ID"),
    Field("d_date", "esriFieldTypeString", "Decision date"),
    Field("d_mstmtno", "esriFieldTypeString", "Ministerial statement or Clearing permit number"),
    Field("o_con_st", "esriFieldTypeString", "Condition status"),
    Field("o_id", "esriFieldTypeString", "Offset ID"),
    Field("o_type", "esriFieldTypeString", "Type"),
    Field("o_rationle", "esriFieldTypeString", "Rationale"),
    Field("o_sec_arg", "esriFieldTypeString", "Security arrangements"),
    Field("o_loc_id", "esriFieldTypeString", "Offset location ID"),
    Field("o_loc_text", "esriFieldTypeString", "Offset location"),
    Field("o_area", "esriFieldTypeString", "Approved offset area (ha)"),
    Field("o_bioreg", "esriFieldTypeString", "Offset bioregions"),
    Field("o_gov_argmt", "esriFieldTypeString", "Governance arrangements"),
    Field("o_del_agent", "esriFieldTypeString", "Delivery agent"),
)

PROJECTS: Final = {
    "A": Project(
        "FXP-0001",
        "FX-100",
        "Fixture Coastal Road Upgrade",
        "Fixture Shire One",
        "Swan Coastal Plain",
        PART_V,
        "Fixture clearing of 12 ha for a road.",
        "12.5",
    ),
    "B": Project(
        "FXP-0002",
        "FX-200",
        "Fixture Quarry Expansion",
        "Fixture Shire Two",
        "Avon Wheatbelt,Mallee",
        PART_V,
        "Fixture clearing of 30 ha for a quarry.",
        "30.0",
    ),
    "C": Project(
        "FXP-0003",
        "FX-300",
        "Fixture Harbour Works",
        "Fixture Port",
        "Geraldton Sandplains",
        PART_IV,
        "Fixture loss of seagrass habitat.",
        BLANK,
    ),
    "D": Project(
        "FXP-0004",
        "FX-400",
        "Fixture Gravel Pit",
        "Fixture Shire Three",
        "Jarrah Forest",
        PART_V,
        "Fixture clearing of 5 ha for a pit.",
        "5.0",
    ),
    "E": Project(
        "FXP-0005",
        "FX-500",
        "Fixture Solar Farm",
        "Fixture Shire Four",
        "Mallee",
        PART_V,
        "Fixture clearing of 80 ha for a solar farm.",
        "80.0",
    ),
    "F": Project(
        "FXP-0006",
        "FX-600",
        "Fixture Rail Siding",
        "Fixture Shire Five",
        "",
        PART_V,
        "Fixture clearing of 8 ha for a siding.",
        "8.0",
    ),
}

OFFSETS: Final = {
    900001: Offset("A", "2019-03-12", BLANK, "Current", "'Rehabilitation'", "3.59"),
    900002: Offset(
        "A", "2019-03-12", BLANK, "Current", "'Restoration,Onground management'", "6.20"
    ),
    900003: Offset("B", "2020-07-01", BLANK, "Current", "'Offset funds'", "40.00"),
    900004: Offset(
        "B", "2020-07-01", BLANK, "Current", "'Offset funds,Onground management'", "15.50"
    ),
    900005: Offset("C", "2017-11-30", "9001", "Current", "'Land acquisition'", "22.40"),
    900006: Offset("D", "2100-01-01", BLANK, "Current", "'Land acquisition'", "9.10"),
    900007: Offset("D", "2100-01-01", BLANK, "Current", "'Other'", BLANK),
    900008: Offset("E", "2021-05-20", BLANK, "Complete", "'Land acquisition'", "120.00"),
    900009: Offset("E", "2021-05-20", BLANK, "Current", "'Rehabilitation'", "75.25"),
    900010: Offset("F", "2022-09-09", BLANK, "Current", "'Land acquisition'", "11.00"),
    900011: Offset("F", "2022-09-09", BLANK, "Current", "'Land acquisition'", "4.75"),
}

# Assessment criterion per project: quoted, quoted with an inner comma, unquoted, or a
# blank sent as two quotes.
CRITERIA: Final = {
    "A": "'Fixture assessment criterion'",
    "B": "'Fixture assessment criterion'",
    "C": "'Fixture assessment criterion'",
    "D": "'Fixture criterion, with a comma'",
    "E": "Fixture assessment criterion",
    "F": "''",
}

# Residual impact text of the second polygon row of offset 900009, which differs from the first.
SECOND_ROW_RESIDUAL_IMPACT: Final = "Fixture clearing of 82 ha for a solar farm, revised."


def _box(west: float, south: float, width: float, height: float) -> Ring:
    """Return a closed clockwise box: up the west side, across the top, down the east side."""
    east, north = round(west + width, 6), round(south + height, 6)
    return [[west, south], [west, north], [east, north], [east, south], [west, south]]


def _harbour() -> Ring:
    """Return a closed clockwise polygon of 10 distinct vertices with at most 4 decimals."""
    ring = [
        [123.004, -17.502],
        [123.0075, -17.4985],
        [123.0125, -17.4975],
        [123.0175, -17.4995],
        [123.0185, -17.5035],
        [123.0155, -17.5075],
        [123.0105, -17.5085],
        [123.0055, -17.5075],
        [123.0035, -17.5055],
        [123.0035, -17.5035],
    ]
    return [*ring, ring[0]]


def _bow_tie() -> Ring:
    """Return a closed ring whose two diagonal edges cross at its centre (invalid)."""
    return [[120.5, -29.5], [120.51, -29.49], [120.51, -29.5], [120.5, -29.49], [120.5, -29.5]]


def _base_rows() -> dict[int, list[Ring]]:
    """Return the snapshot 1 outer ring of each polygon row per offset, freshly built."""
    return {
        # Row 1 lies inside the ERF101365 fixture project area; rows 2 and 3 are elsewhere.
        900001: [
            _box(116.145, -30.215, 0.01, 0.01),
            _box(115.8, -32.1, 0.01, 0.008),
            _box(115.6, -31.7, 0.012, 0.01),
        ],
        900002: [_box(115.9, -31.2, 0.015, 0.012)],
        900003: [_box(117.9, -27.5, 0.02, 0.015), _box(117.95, -27.45, 0.01, 0.01)],
        900004: [_box(118.1, -27.6, 0.012, 0.01)],
        900005: [_harbour()],
        900006: [_box(122.1, -24.3, 0.008, 0.006)],
        900007: [_box(122.3, -24.4, 0.01, 0.01)],
        900008: [_bow_tie()],
        900009: [_box(120.6, -29.6, 0.012, 0.01), _box(120.65, -29.55, 0.01, 0.008)],
        900010: [_box(118.6, -21.4, 0.01, 0.008)],
        900011: [_box(118.7, -21.5, 0.012, 0.01)],
    }


def _snapshot_rows(snapshot: str) -> list[tuple[int, int, Ring]]:
    """Return (offset ID, row index, ring) for every polygon row of ``snapshot`` in row order."""
    rows = _base_rows()
    if snapshot == SNAPSHOT_1:
        rows.pop(900011)
    else:
        rows.pop(900007)
        # Move one non-closing vertex of row 1 by 0.0005 degrees in longitude.
        rows[900003][0][1][0] = round(rows[900003][0][1][0] + LONGITUDE_SHIFT, 6)
        # Drop the closing vertex, rotate the start vertex, close again, then add noise.
        rng = random.Random(NOISE_SEED)
        opened = rows[900005][0][:-1]
        rotated = opened[ROTATION:] + opened[:ROTATION]
        noisy = [
            [
                longitude + rng.uniform(-NOISE_MAX, NOISE_MAX),
                latitude + rng.uniform(-NOISE_MAX, NOISE_MAX),
            ]
            for longitude, latitude in rotated
        ]
        rows[900005][0] = [*noisy, noisy[0]]
    return [(offset, row, ring) for offset in sorted(rows) for row, ring in enumerate(rows[offset])]


def _quoted(value: str) -> str:
    return f"'{value}'"


def _attributes(
    offset_id: int, row: int, snapshot: str, objectid: int, row_id: int
) -> dict[str, Any]:
    offset = OFFSETS[offset_id]
    project = PROJECTS[offset.project]
    condition_status = offset.condition_status
    if offset_id == 900002 and snapshot == SNAPSHOT_2:
        condition_status = "Complete"
    residual_impact = project.residual_impact
    if offset_id == 900009 and row == 1:
        residual_impact = SECOND_ROW_RESIDUAL_IMPACT
    values: dict[str, Any] = {
        "objectid": objectid,
        "id": row_id,
        "p_id": project.project_id,
        "p_number": project.number,
        "p_name": project.name,
        "p_status": "Published",
        "p_p_status": "Current",
        "p_version": BLANK,
        "p_propnent": "Fixture Proponent Pty Ltd",
        "p_location": project.location,
        "p_bioreg": _quoted(project.bioregion),
        "p_ass_crt": CRITERIA[offset.project],
        "p_rimpact": residual_impact,
        "p_off_con": "Fixture offset conditions",
        "p_s_proc": project.process,
        "p_area": project.area,
        "d_id": f"D{offset_id}",
        "d_date": offset.decision_date,
        "d_mstmtno": offset.statement_number,
        "o_con_st": condition_status,
        "o_id": str(offset_id),
        "o_type": offset.offset_type,
        "o_rationle": "Fixture rationale",
        "o_sec_arg": "Fixture security arrangement",
        "o_loc_id": BLANK,
        "o_loc_text": f"Fixture offset location {offset_id}",
        "o_area": offset.area,
        "o_bioreg": _quoted(project.bioregion),
        "o_gov_argmt": "Fixture governance arrangement",
        "o_del_agent": "Fixture Delivery Agent",
    }
    assert list(values) == [field.name for field in FIELDS]
    return values


def _features(snapshot: str) -> list[dict[str, Any]]:
    objectid_base, id_base = (0, 100) if snapshot == SNAPSHOT_1 else (1000, 5000)
    features: list[dict[str, Any]] = []
    for number, (offset_id, row, ring) in enumerate(_snapshot_rows(snapshot), start=1):
        attributes = _attributes(offset_id, row, snapshot, objectid_base + number, id_base + number)
        features.append({"attributes": attributes, "geometry": {"rings": [ring]}})
    return features


def _page(features: list[dict[str, Any]], *, is_last: bool) -> dict[str, Any]:
    fields: list[dict[str, Any]] = []
    for field in FIELDS:
        entry: dict[str, Any] = {
            "name": field.name,
            "type": field.esri_type,
            "alias": field.alias,
        }
        if field.esri_type == "esriFieldTypeString":
            entry["length"] = STRING_LENGTH
        fields.append(entry)
    page: dict[str, Any] = {
        "displayFieldName": "p_name",
        "fieldAliases": {field.name: field.alias for field in FIELDS},
        "geometryType": "esriGeometryPolygon",
        "spatialReference": {"wkid": 7844, "latestWkid": 7844},
        "fields": fields,
        "features": features,
    }
    if not is_last:
        page["exceededTransferLimit"] = True
    return page


def _dump(document: object) -> str:
    return json.dumps(document, separators=(",", ":")) + "\n"


def build(dest: Path) -> Path:
    """Write ``<dest>/<as_of>/count.json`` and the pages for both snapshots; return ``dest``."""
    for snapshot in (SNAPSHOT_1, SNAPSHOT_2):
        features = _features(snapshot)
        folder = dest / snapshot
        folder.mkdir(parents=True, exist_ok=True)
        (folder / "count.json").write_text(_dump({"count": len(features)}), encoding="utf-8")
        chunks = [
            features[start : start + PAGE_SIZE] for start in range(0, len(features), PAGE_SIZE)
        ]
        for number, chunk in enumerate(chunks, start=1):
            page = _page(chunk, is_last=number == len(chunks))
            (folder / f"page-{number:04d}.json").write_text(_dump(page), encoding="utf-8")
    return dest


def main(argv: Sequence[str] | None = None) -> None:
    parser = argparse.ArgumentParser(description="Build the invented offsets fixture pages.")
    parser.add_argument("--out", type=Path, default=DEFAULT_OUT, help="output folder")
    args = parser.parse_args(argv)
    print(build(args.out))


if __name__ == "__main__":
    main()
