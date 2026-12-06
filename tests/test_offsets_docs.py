"""Checks that the docs name the offsets ingest, its snapshot folder and the framework finding."""

import subprocess
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
AGENTS = ROOT / "AGENTS.md"
README = ROOT / "README.md"
FINDINGS = ROOT / "docs" / "research" / "framework-findings.md"
SITE_README = ROOT / "site" / "README.md"
EM_DASH = "—"


def test_agents_names_the_offsets_snapshot_folder_and_module() -> None:
    text = AGENTS.read_text(encoding="utf-8")
    assert "raw/offsets/<as_of>/" in text
    layout = [line for line in text.splitlines() if line.startswith("src/accu_tracker/")]
    assert len(layout) == 1
    module_list = layout[0].split("#", 1)[1]
    assert "offsets" in [word.strip(",") for word in module_list.split()]


def test_readme_documents_the_offsets_command() -> None:
    text = README.read_text(encoding="utf-8")
    assert "ingest offsets" in text
    assert "--page-size" in text
    assert "--estimate" in text


def test_findings_has_an_offsets_ingest_row() -> None:
    rows = [
        line
        for line in FINDINGS.read_text(encoding="utf-8").splitlines()
        if line.startswith("| st-3013 |")
    ]
    assert len(rows) == 1
    assert "ArcGIS REST" in rows[0]


def test_readme_documents_snapshot_offsets_beside_snapshot_all() -> None:
    text = README.read_text(encoding="utf-8")
    lines = text.splitlines()
    offsets = next(
        i for i, line in enumerate(lines) if line.startswith("accu-tracker dbt snapshot-offsets")
    )
    assert lines[offsets - 1].startswith("accu-tracker dbt snapshot-all")
    for name in ("snap_offset", "dim_offset", "offset_tracked_columns", "on_register"):
        assert name in text


def test_findings_has_one_st_07f6_row() -> None:
    rows = [
        line
        for line in FINDINGS.read_text(encoding="utf-8").splitlines()
        if line.startswith("| st-07f6 |")
    ]
    assert len(rows) == 1
    for name in ("hard_deletes", "on_register", "snapshot-offsets"):
        assert name in rows[0]


def test_readme_documents_the_offsets_gpkg_as_local_only() -> None:
    text = README.read_text(encoding="utf-8")
    assert "accu-tracker offsets gpkg" in text
    assert "reports/offsets/" in text
    start = text.index("## Offsets outputs")
    end = text.find("\n## ", start + 1)
    section = text[start:] if end == -1 else text[start:end]
    assert "local only" in section
    assert "offsets gpkg" in section
    assert EM_DASH not in section


def test_findings_has_one_st_bb79_row() -> None:
    rows = [
        line
        for line in FINDINGS.read_text(encoding="utf-8").splitlines()
        if line.startswith("| st-bb79 |")
    ]
    assert len(rows) == 1


@pytest.mark.parametrize("path", [AGENTS, README, FINDINGS], ids=lambda p: p.name)
def test_no_new_em_dashes(path: Path) -> None:
    relative = path.relative_to(ROOT).as_posix()
    head = subprocess.run(
        ["git", "show", f"HEAD:{relative}"],
        cwd=ROOT,
        capture_output=True,
        text=True,
        encoding="utf-8",
        check=True,
    ).stdout
    now = path.read_text(encoding="utf-8")
    assert now.count(EM_DASH) <= head.count(EM_DASH)


def test_readme_documents_the_offsets_marts_and_mass_change_warning() -> None:
    text = README.read_text(encoding="utf-8")
    for name in (
        "fct_offset_area",
        "fct_offset_changes",
        "warn_offset_mass_change",
        "offset_mass_change_min_share",
        "offset_mass_change_min_count",
    ):
        assert name in text


def test_findings_has_one_st_0e4a_row() -> None:
    rows = [
        line
        for line in FINDINGS.read_text(encoding="utf-8").splitlines()
        if line.startswith("| st-0e4a |")
    ]
    assert len(rows) == 1


@pytest.mark.parametrize(
    "path",
    [
        README,
        FINDINGS,
        ROOT / "dbt" / "models" / "marts" / "fct_offset_area.sql",
        ROOT / "dbt" / "models" / "marts" / "fct_offset_changes.sql",
        ROOT / "dbt" / "tests" / "warn_offset_mass_change.sql",
        ROOT / "dbt" / "tests" / "assert_one_offset_area_row_per_snapshot.sql",
    ],
    ids=lambda p: p.name,
)
def test_offsets_marts_docs_and_sql_have_no_em_dash(path: Path) -> None:
    assert EM_DASH not in path.read_text(encoding="utf-8")


def test_readme_documents_the_offsets_subject() -> None:
    text = README.read_text(encoding="utf-8")
    for name in (
        "--subject",
        "s2 estimate --subject offsets",
        "s2 run --subject offsets",
        "offset_vegetation_trend.parquet",
        "offset_site",
        "offset_s2_bytes_",
        "load_offset_subset",
    ):
        assert name in text


def test_findings_has_one_st_25b9_row() -> None:
    rows = [
        line
        for line in FINDINGS.read_text(encoding="utf-8").splitlines()
        if line.startswith("| st-25b9 |")
    ]
    assert len(rows) == 1
    for name in (
        "load_offset_subset",
        "offset_site",
        "offset_vegetation_trend.parquet",
        "--subject",
    ):
        assert name in rows[0]


def test_readme_documents_the_offsets_vegetation_marts() -> None:
    text = README.read_text(encoding="utf-8")
    for name in (
        "raw.offset_vegetation_trend",
        "fct_offset_vegetation_trend",
        "fct_offset_vegetation_summary",
        "Theil-Sen",
        "offset_trend_alpha",
        "offset_trend_min_years",
        "Mann-Kendall",
        "mk_p_value",
        "fitted_years",
        "fct_offset_trend_sensitivity",
        "offset_mann_kendall_null",
        "offset_min_pixels",
        "no_trend_reason",
        "fund_only",
        "no_geometry",
        "not_measured",
        "no_valid_pixels",
        "too_few_years",
    ):
        assert name in text
    assert "does not load the offsets results file yet" not in text
    assert "offset_trend_threshold" not in text


def test_readme_names_the_offsets_sensitivity_export() -> None:
    assert "offset-trend-sensitivity" in README.read_text(encoding="utf-8")


def test_findings_has_one_st_8c74_row() -> None:
    rows = [
        line
        for line in FINDINGS.read_text(encoding="utf-8").splitlines()
        if line.startswith("| st-8c74 |")
    ]
    assert len(rows) == 1
    for name in ("fct_offset_vegetation_summary", "Theil-Sen", "offset_vegetation_trend"):
        assert name in rows[0]


def test_findings_has_one_st_26c2_row() -> None:
    rows = [
        line
        for line in FINDINGS.read_text(encoding="utf-8").splitlines()
        if line.startswith("| st-26c2 |")
    ]
    assert len(rows) == 1
    for name in ("Mann-Kendall", "offset_mann_kendall_null", "fct_offset_vegetation_summary"):
        assert name in rows[0]
    assert EM_DASH not in rows[0]


def test_findings_has_one_st_b15f_row() -> None:
    rows = [
        line
        for line in FINDINGS.read_text(encoding="utf-8").splitlines()
        if line.startswith("| st-b15f |")
    ]
    assert len(rows) == 1
    for name in ("crs-guard", "P-091", "EPSG:3577", "quad_segs"):
        assert name in rows[0]
    assert EM_DASH not in rows[0]


MONTHLY_OFFSETS_STEPS = (
    "ingest offsets, curate offsets, load offsets, dbt snapshot-offsets, dbt build offsets"
)


def test_readme_documents_monthly_offsets() -> None:
    text = README.read_text(encoding="utf-8")
    for name in (
        "--offsets",
        MONTHLY_OFFSETS_STEPS,
        "exits 4",
        "exits 1",
        "--exclude tag:offsets",
        "--select tag:offsets",
        "monthly-offsets-build.json",
    ):
        assert name in text


def test_agents_documents_monthly_offsets() -> None:
    text = AGENTS.read_text(encoding="utf-8")
    for name in ("--offsets", MONTHLY_OFFSETS_STEPS, "exits 4"):
        assert name in text


def test_findings_has_one_st_e8d2_row() -> None:
    rows = [
        line
        for line in FINDINGS.read_text(encoding="utf-8").splitlines()
        if line.startswith("| st-e8d2 |")
    ]
    assert len(rows) == 1
    assert "--offsets" in rows[0]


def test_site_readme_documents_the_offsets_page() -> None:
    text = SITE_README.read_text(encoding="utf-8")
    for name in (
        "offsets.html",
        "offsets.js",
        "`offsets`",
        "offset-trend",
        "offset-overlap",
        "The WA offsets data is not published yet.",
        "Theil-Sen",
        "offset_trend_alpha",
        "offset_trend_min_years",
        "Mann-Kendall",
        "offset-trend-sensitivity",
        "swatch-offset-",
        "Department of Water and Environmental Regulation",
        "CC BY-NC 4.0",
        "https://creativecommons.org/licenses/by-nc/4.0/",
        "tests/test_offsets_site.py",
    ):
        assert name in text
    assert "offset_trend_threshold" not in text
    assert "TREND_THRESHOLD" not in text
    assert EM_DASH not in text


def test_findings_has_an_offsets_page_row() -> None:
    rows = [
        line
        for line in FINDINGS.read_text(encoding="utf-8").splitlines()
        if line.startswith("| st-60a1 |")
    ]
    assert len(rows) == 1
    assert "offsets.html" in rows[0]
    assert "P-313" in rows[0]
    assert EM_DASH not in rows[0]


def test_readme_licences_name_the_offsets_licence() -> None:
    text = README.read_text(encoding="utf-8")
    licences = text[text.index("## Licences") :]
    assert "DWER-078" in licences
    assert "CC BY-NC 4.0" in licences


def test_readme_documents_the_offset_ring() -> None:
    text = README.read_text(encoding="utf-8")
    for name in (
        "offset_ring",
        "offset_ring_vegetation_trend.parquet",
        "--ring",
        "offset_ring_s2_bytes_",
        "500 m",
        "EPSG:3577",
        "s2 run --subject offsets --ring",
    ):
        assert name in text


def test_findings_has_one_st_5a0c_row() -> None:
    rows = [
        line
        for line in FINDINGS.read_text(encoding="utf-8").splitlines()
        if line.startswith("| st-5a0c |")
    ]
    assert len(rows) == 1
    assert len(rows[0].split(" | ")) == 7
    for name in ("mann_kendall_p_values", "ring_trend_class", "v4-sides.csv"):
        assert name in rows[0], name
    assert EM_DASH not in rows[0]


def test_readme_names_the_ring_trend_and_the_side_clause() -> None:
    text = README.read_text(encoding="utf-8")
    for name in (
        "ring_trend_class",
        "ring_slope_per_year",
        "ring_mk_p_value",
        "surroundings_ring_class",
        "which side moved",
    ):
        assert name in text, name
    assert "The four `surroundings_*` properties" not in text
