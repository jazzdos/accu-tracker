"""Register CSV layout shared by ingest (validate before storing) and load (snake-case names)."""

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
"""Register CSV header (2026-10-20 layout, 73 columns, in file order) to column name."""


def parse_header(data: bytes) -> list[str]:
    """First CSV row of ``data``; raises ValueError when the bytes are not UTF-8 text."""
    try:
        text = data.decode("utf-8-sig")
    except UnicodeDecodeError as error:
        raise ValueError(f"register is not UTF-8 text: {error}") from error
    return next(csv.reader(io.StringIO(text, newline="")), [])


def check_header(columns: list[str]) -> None:
    """Raise when the CSV header differs from the 2026-10-20 layout, naming the drift."""
    expected = list(REGISTER_COLUMNS)
    if columns == expected:
        return
    missing = [column for column in expected if column not in columns]
    extra = [column for column in columns if column not in expected]
    raise ValueError(
        f"register header drifted: missing {missing}, extra {extra}, "
        f"reordered={not missing and not extra}"
    )
