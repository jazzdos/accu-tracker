"""Register CSV layouts shared by ingest (validate before storing) and load (snake-case names).

``REGISTER_COLUMNS`` is the canonical 75-column layout and fixes the column names. The register
has changed layout over time, so ``REGISTER_LAYOUTS`` lists the six real header layouts seen in
Internet Archive captures and the live register (56, 58, 65, 71, 73 and 75 columns). A column
that a historical layout lacks loads as null. ``HEADER_ALIASES`` covers the two columns that
were later renamed. Captures may be cp1252 rather than UTF-8, and some are cut off mid-row,
which ``check_complete`` rejects.
"""

from __future__ import annotations

import csv
import io

FY_START_YEARS = range(2012, 2027)


def fy_label(start_year: int) -> str:
    """Register header form, ``2012/13``."""
    return f"{start_year}/{str(start_year + 1)[2:]}"


def fy_suffix(start_year: int) -> str:
    """Column form, ``fy2012_13``."""
    return f"fy{start_year}_{str(start_year + 1)[2:]}"


_BEFORE_ISSUANCE = {
    "Project Proponent": "proponent",
    "Agent": "agent",
    (
        "Significantly Involved Person(s), Description of involvement"
    ): "significantly_involved_persons",
    "Project Name": "project_name",
    "Project ID": "project_id",
    "Method": "method",
    "Method URL": "method_url",
    "Method Type": "method_type",
    "Estimation or measurement approach or model": "estimation_approach",
    "Project Description": "project_description",
    "Project activities": "project_activities",
    "Project suppressors, if applicable": "project_suppressors",
    "Date Project Registered": "date_registered",
    "Crediting period start date": "crediting_period_start",
    "Crediting period end date": "crediting_period_end",
    "Project location": "project_location",
    "Project location (postcode)": "project_postcode",
    "Project Area(s), where the project is an area based offsets project": "project_areas",
    "Project Mapping File URL": "mapping_file_url",
    "Carbon Estimation Area mapping file URL": "cea_mapping_file_url",
    "Vegetation fuel type mapping file URL": "vegetation_fuel_mapping_file_url",
    "Supplementary project information": "supplementary_information",
    "Model start date(s)": "model_start_dates",
    (
        "If the area-based project is covered by a regional natural resource management plan, "
        "is it consistent with that plan?"
    ): "nrm_plan_consistent",
    "Joint Implementation project": "joint_implementation",
    (
        "Is the project area or project areas subject to a Carbon Maintenance Obligation (CMO)?"
    ): "carbon_maintenance_obligation",
    "Conditional upon all regulatory approvals being obtained": "conditional_regulatory_approvals",
    (
        "Conditional upon the written consent of relevant interest holders"
    ): "conditional_interest_holder_consent",
    "Declaration statements": "declaration_statements",
    "Nominated Permanence Period, if applicable": "permanence_period",
    "Start date of permanence period, if applicable": "permanence_start",
    "Finish date of permanence period, if applicable": "permanence_finish",
    "Contracted on": "contracted_on",
    "Contract ID": "contract_id",
    "ACCUs Total units issued": "accu_total_issued",
    "KACCUs Total units issued": "kaccu_total_issued",
}
_KACCU_YEARS = {
    f"KACCUs Units Issued in Financial Year {fy_label(y)}": f"kaccu_{fy_suffix(y)}"
    for y in FY_START_YEARS
}
_BETWEEN_ISSUANCE = {
    "Name of person/s to whom the KACCUs issued": "kaccu_issued_to",
    "Total Number of KACCUs units relinquished": "kaccu_relinquished",
    "NKACCUs Total units issued": "nkaccu_total_issued",
}
_NKACCU_YEARS = {
    f"NKACCUs Units Issued in Financial Year {fy_label(y)}": f"nkaccu_{fy_suffix(y)}"
    for y in FY_START_YEARS
}
_AFTER_ISSUANCE = {
    "Name of person/s to whom the NKACCUs issued": "nkaccu_issued_to",
    "Total Number of NKACCUs units relinquished": "nkaccu_relinquished",
    "Enforceable undertaking URLs related to this project": "enforceable_undertaking_urls",
    "Enforceable undertakings related to this project": "enforceable_undertakings",
    "Notes": "notes",
    "Project revoked": "project_revoked",
}
REGISTER_COLUMNS: dict[str, str] = {
    **_BEFORE_ISSUANCE,
    **_KACCU_YEARS,
    **_BETWEEN_ISSUANCE,
    **_NKACCU_YEARS,
    **_AFTER_ISSUANCE,
}
"""Canonical register CSV header (2026-11 layout, 75 columns, in file order) to column name.

Historical layouts are derived from this order in ``REGISTER_LAYOUTS``."""

# Two columns were renamed later. Each pair was compared cell by cell with the later column on
# captures 20250701065025 and 20251111165018: 2631 of 2631 projects match for the first, and
# 2627 of 2631 for the second (the other 4 are new entries).
HEADER_ALIASES: dict[str, str] = {
    "Carbon Estimation Area Supplementary information": "Supplementary project information",
    "Significantly involved persons": (
        "Significantly Involved Person(s), Description of involvement"
    ),
}


def _fy_columns(*start_years: int) -> set[str]:
    return {
        f"{unit} Units Issued in Financial Year {fy_label(year)}"
        for year in start_years
        for unit in ("KACCUs", "NKACCUs")
    }


def _layout(absent: set[str], *aliases: str) -> tuple[str, ...]:
    restored = {HEADER_ALIASES[alias]: alias for alias in aliases}
    return tuple(restored.get(c, c) for c in REGISTER_COLUMNS if c not in absent)


_ABSENT_2026_09 = {"Vegetation fuel type mapping file URL", "Declaration statements"}
_ABSENT_2025_11 = _ABSENT_2026_09 | _fy_columns(2026)
_ABSENT_2025_07 = (
    _ABSENT_2025_11
    | _fy_columns(2025)
    | {
        "Estimation or measurement approach or model",
        "Model start date(s)",
        "Enforceable undertaking URLs related to this project",
        "Enforceable undertakings related to this project",
    }
)
_ABSENT_2024_10 = _ABSENT_2025_07 | {
    "Agent",
    "Significantly Involved Person(s), Description of involvement",
    "Project activities",
    "Project suppressors, if applicable",
    "Crediting period start date",
    "Crediting period end date",
    "Start date of permanence period, if applicable",
}
_ABSENT_2024_04 = _ABSENT_2024_10 | _fy_columns(2024)

REGISTER_LAYOUTS: dict[str, tuple[str, ...]] = {
    # 56 columns. Captures 20240412140710, 20240526152716 and 20240613232051 (truncated,
    # rejected). Absent, loading as null: Agent; Significantly Involved Person(s), Description of
    # involvement; Estimation or measurement approach or model; Project activities; Project
    # suppressors, if applicable; Crediting period start date; Crediting period end date; Model
    # start date(s); Start date of permanence period, if applicable; Enforceable undertaking URLs
    # related to this project; Enforceable undertakings related to this project; KACCUs and
    # NKACCUs Units Issued in Financial Year 2024/25, 2025/26 and 2026/27.
    "2024-04": _layout(_ABSENT_2024_04, "Carbon Estimation Area Supplementary information"),
    # 58 columns. Captures 20241024045824, 20241109164249 (truncated, rejected), 20250316031450,
    # 20250317211018, 20250326134941 and 20250417075433. Absent, loading as null: Agent;
    # Significantly Involved Person(s), Description of involvement; Estimation or measurement
    # approach or model; Project activities; Project suppressors, if applicable; Crediting period
    # start date; Crediting period end date; Model start date(s); Start date of permanence
    # period, if applicable; Enforceable undertaking URLs related to this project; Enforceable
    # undertakings related to this project; KACCUs and NKACCUs Units Issued in Financial Year
    # 2025/26 and 2026/27.
    "2024-10": _layout(_ABSENT_2024_10, "Carbon Estimation Area Supplementary information"),
    # 65 columns. Capture 20250701065025. Absent, loading as null: Estimation or measurement
    # approach or model; Model start date(s); Enforceable undertaking URLs related to this
    # project; Enforceable undertakings related to this project; KACCUs and NKACCUs Units Issued
    # in Financial Year 2025/26 and 2026/27.
    "2025-07": _layout(
        _ABSENT_2025_07,
        "Carbon Estimation Area Supplementary information",
        "Significantly involved persons",
    ),
    # 71 columns. Captures 20251111165018, 20251205212351, 20260313172254 and 20260710170421.
    # Absent, loading as null: KACCUs and NKACCUs Units Issued in Financial Year 2026/27.
    "2025-11": _layout(_ABSENT_2025_11),
    # 73 columns. Captures 20260927133953 and snapshot 2026-10-20. Absent, loading as null: the
    # two columns layout 2026-11 added.
    "2026-09": _layout(_ABSENT_2026_09),
    # 75 columns, the canonical layout. Live register last modified 2026-11-23. Nothing absent.
    # It adds Vegetation fuel type mapping file URL and Declaration statements, which every
    # earlier layout also lacks.
    "2026-11": tuple(REGISTER_COLUMNS),
}
"""Real header layouts, oldest first. ``check_header`` accepts exactly these."""


def decode_register(data: bytes) -> str:
    """Register bytes as text: UTF-8 (a BOM is dropped), else cp1252; raises ValueError."""
    try:
        return data.decode("utf-8-sig")
    except UnicodeDecodeError:
        pass
    try:
        return data.decode("cp1252")
    except UnicodeDecodeError as error:
        raise ValueError(f"register is neither UTF-8 nor cp1252 text: {error}") from error


def parse_header(data: bytes) -> list[str]:
    """First CSV row of ``data``; raises ValueError when the bytes are not register text."""
    try:
        return next(csv.reader(io.StringIO(decode_register(data), newline="")), [])
    except csv.Error as error:
        raise ValueError(f"register is not CSV text: {error}") from error


def check_header(columns: list[str]) -> None:
    """Raise unless ``columns`` is exactly a known layout, naming the drift from the closest."""
    if tuple(columns) in REGISTER_LAYOUTS.values():
        return
    closest = min(REGISTER_LAYOUTS.values(), key=lambda layout: len(set(layout) ^ set(columns)))
    missing = [column for column in closest if column not in columns]
    extra = [column for column in columns if column not in closest]
    raise ValueError(
        f"register header drifted: missing {missing}, extra {extra}, "
        f"reordered={not missing and not extra}"
    )


def source_columns(columns: list[str]) -> dict[str, str]:
    """Canonical header to the name used in ``columns``, for a header check_header accepted."""
    return {HEADER_ALIASES.get(column, column): column for column in columns}


def check_complete(data: bytes) -> None:
    """Raise ValueError when ``data`` is a register cut off mid-row.

    Some Internet Archive captures are cut off mid-row at 1 MiB. Loading one would show over
    1000 projects as removed and then re-added in type-2 history.
    """
    text = decode_register(data)
    try:
        rows = csv.reader(io.StringIO(text, newline=""))
        width = len(next(rows, []))
        for number, row in enumerate(rows, start=2):
            if row and len(row) != width:
                raise ValueError(
                    f"register is truncated: row {number} has {len(row)} fields, header has {width}"
                )
    except csv.Error as error:
        raise ValueError(f"register is not CSV text: {error}") from error
    if text and text[-1] not in "\r\n":
        raise ValueError("register is truncated: no line ending after the last row")
