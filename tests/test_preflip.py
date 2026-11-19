"""Pre-flip checks on hand-built fixtures: no warehouse, no node."""

from __future__ import annotations

import json
from collections.abc import Iterable, Sequence
from pathlib import Path

import duckdb
import pytest

from accu_tracker import cli, preflip, sources
from accu_tracker.abs_states import ABS_STATES_SOURCE
from accu_tracker.cea import CEA_SOURCE
from accu_tracker.export import AREAS_SOURCE, DEA_S2_SOURCE, REGISTER_SOURCE
from accu_tracker.offsets import OFFSETS_SOURCE

LOGICAL_NAMES = (
    "trend.parquet",
    "issuance.parquet",
    "projects.parquet",
    "changes.parquet",
    "summary.json",
    "trend-by-project.json",
    "changes.json",
    "issuance.json",
    "project-areas.geojson",
)

FOOTER = {
    "CER": 'Based on <a href="https://cer.gov.au/">Clean Energy\n  Regulator</a> material',
    "DEA": '<a href="https://www.dea.ga.gov.au/">Digital Earth Australia</a> data',
    "Esri": "Basemap <b>Powered by Esri</b>",
}
OFFSETS_FOOTER: dict[str, str] = {
    "DWER": (
        "WA Offsets Register (DWER-078) &copy; Government of Western Australia, "
        '<a href="https://www.wa.gov.au/">Department of Water and\n  Environmental Regulation</a>'
    ),
    "DWER licence": "licensed under <b>CC BY-NC 4.0</b>",
    "DMIRS": (
        "Mining Tenements (DMIRS-003), Department of Energy, Mines, "
        "Industry Regulation and Safety, "
        '<a href="https://creativecommons.org/licenses/by/4.0/">CC BY 4.0</a>'
    ),
    "DBCA": (
        "Legislated Lands and Waters (DBCA-011), Department of Biodiversity, "
        'Conservation and Attractions, <a href="https://creativecommons.org/licenses/by-nc/4.0/">'
        "CC BY-NC 4.0</a>"
    ),
    "DEA Land Cover": (
        "DEA Land Cover (Landsat, Collection 3), Geoscience Australia, "
        '<a href="https://creativecommons.org/licenses/by/4.0/">CC BY 4.0</a>'
    ),
    "ABS": (
        "Based on Australian Bureau of Statistics data "
        '(<a href="https://creativecommons.org/licenses/by/4.0/">CC BY 4.0</a>)'
    ),
    **FOOTER,
}
OFFSETS_DISCLAIMER = (
    "Not endorsed by the Department of Water and Environmental Regulation, "
    "the Department of Energy, Mines, Industry Regulation and Safety, "
    "the Department of Biodiversity, "
    "Conservation and Attractions, the Clean Energy Regulator, Geoscience Australia, "
    "the Australian Bureau of Statistics or Esri."
)
PLAIN = {
    "CER": "Based on Clean Energy Regulator material",
    "DEA": "Digital Earth Australia",
    "Esri": "Powered by Esri",
}


def make_site(directory: Path, *, drop: Iterable[str] = (), split: bool = True) -> Path:
    directory.mkdir(parents=True, exist_ok=True)
    parts = FOOTER if split else PLAIN
    kept = [text for label, text in parts.items() if label not in set(drop)]
    body = "".join(f"<p>{text}</p>" for text in kept)
    (directory / "index.html").write_text(
        f'<!doctype html><html><body><footer id="credits">{body}</footer></body></html>',
        encoding="utf-8",
    )
    return directory


def make_offsets_page(site: Path, *, drop: Iterable[str] = ()) -> Path:
    kept = [text for label, text in OFFSETS_FOOTER.items() if label not in set(drop)]
    body = "".join(f"<p>{text}</p>" for text in kept) + f"<p>{OFFSETS_DISCLAIMER}</p>"
    page = site / "offsets.html"
    page.write_text(
        f'<!doctype html><html><body><footer id="credits">{body}</footer></body></html>',
        encoding="utf-8",
    )
    return page


def write_trend_parquet(path: Path, extents: Sequence[str], *, with_extent: bool = True) -> None:
    if with_extent:
        columns = "project_id, year, extent"
        rows = ", ".join(f"('P{i}', {2020 + i}, '{extent}')" for i, extent in enumerate(extents))
    else:
        columns = "project_id, year"
        rows = ", ".join(f"('P{i}', {2020 + i})" for i in range(len(extents)))
    connection = duckdb.connect()
    try:
        connection.execute(
            f"copy (select * from (values {rows}) t({columns})) to '{path}' (format parquet)"
        )
    finally:
        connection.close()


def make_export(directory: Path, trend_extents: Sequence[str] = ("project_area",)) -> Path:
    directory.mkdir(parents=True, exist_ok=True)
    files: dict[str, dict[str, object]] = {}
    for name in LOGICAL_NAMES:
        stem, _, ext = name.partition(".")
        file = f"{stem}-0123abcd.{ext}"
        if name == "trend.parquet":
            write_trend_parquet(directory / file, trend_extents)
        elif ext == "parquet":
            (directory / file).write_bytes(b"PAR1\x00\x01")
        elif name == "trend-by-project.json":
            payload = {
                f"P{i}": [{"year": 2020 + i, "extent": extent}]
                for i, extent in enumerate(trend_extents)
            }
            (directory / file).write_text(json.dumps(payload), encoding="utf-8")
        elif ext == "geojson":
            (directory / file).write_text(
                json.dumps({"type": "FeatureCollection", "features": []}), encoding="utf-8"
            )
        else:
            (directory / file).write_text(json.dumps({"rows": []}), encoding="utf-8")
        files[name] = {"file": file, "sha256": "0" * 64, "rows": 0}
    manifest = {
        "format_version": 1,
        "generated_at": "2026-11-02",
        "as_of": "2026-10",
        "files": files,
    }
    (directory / "manifest.json").write_text(json.dumps(manifest), encoding="utf-8")
    return directory


def make_sources(
    path: Path,
    public: dict[str, str] | None = None,
    cea: str | None = None,
    offsets: str | None = None,
    abs_states: str | None = None,
) -> Path:
    public = public or {}
    names = [REGISTER_SOURCE, AREAS_SOURCE, DEA_S2_SOURCE]
    if abs_states is not None:
        public = {**public, ABS_STATES_SOURCE: abs_states}
        names.append(ABS_STATES_SOURCE)
    if offsets is not None:
        public = {**public, OFFSETS_SOURCE: offsets}
        names.append(OFFSETS_SOURCE)
    if cea is not None:
        public = {**public, CEA_SOURCE: cea}
        names.append(CEA_SOURCE)
    for source in names:
        sources.upsert(
            path,
            sources.SourceRow(
                source=source,
                url="https://example.invalid",
                licence="CC BY 4.0",
                fetch_date="2026-11-01",
                checksum="0" * 64,
                crs="n/a",
                redistribute_public=public.get(source, "true"),
                notes="fixture only",
            ),
        )
    return path


OFFSETS_FILES = {
    "offsets": "offsets-0123abcd.geojson",
    "offset-trend": "offset-trend-0123abcd.json",
    "offset-overlap": "offset-overlap-0123abcd.json",
    "offset-trend-sensitivity": "offset-trend-sensitivity-0123abcd.json",
}


def add_offsets_entries(export: Path) -> Path:
    """Add the four offsets files and their manifest entries to an export from make_export."""
    manifest_path = export / "manifest.json"
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    for logical, file in OFFSETS_FILES.items():
        if file.endswith(".geojson"):
            payload: object = {"type": "FeatureCollection", "features": []}
        else:
            payload = []
        (export / file).write_text(json.dumps(payload), encoding="utf-8")
        manifest["files"][logical] = {"file": file, "sha256": "0" * 64, "rows": 0}
    manifest_path.write_text(json.dumps(manifest), encoding="utf-8")
    return export


OFFSET_MAP_FILES = {
    "offset-points": "offset-points-0123abcd.geojson",
    "wa-boundary": "wa-boundary-0123abcd.geojson",
}


def add_offset_map_entries(export: Path) -> Path:
    """Add the offset-points and wa-boundary files and manifest entries to an export."""
    manifest_path = export / "manifest.json"
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    for logical, file in OFFSET_MAP_FILES.items():
        payload = {"type": "FeatureCollection", "features": []}
        (export / file).write_text(json.dumps(payload), encoding="utf-8")
        manifest["files"][logical] = {"file": file, "sha256": "0" * 64, "rows": 0}
    manifest_path.write_text(json.dumps(manifest), encoding="utf-8")
    return export


@pytest.fixture
def clean(tmp_path: Path) -> tuple[Path, Path, Path]:
    return (
        make_site(tmp_path / "site"),
        make_export(tmp_path / "export"),
        make_sources(tmp_path / "SOURCES.md"),
    )


def rendered(failures: list[preflip.Failure]) -> str:
    return "\n".join(f.render() for f in failures)


def test_failure_render() -> None:
    f = preflip.Failure(check="leaks", file="site/app.js", detail="line 3: x")
    assert f.render() == "FAIL leaks: site/app.js: line 3: x"


def test_clean_fixture_passes(clean: tuple[Path, Path, Path]) -> None:
    site, export, sources_md = clean
    assert preflip.run_preflip(site, export, sources_md) == []


# sources


def test_dea_false_fails_trend(clean: tuple[Path, Path, Path]) -> None:
    _, export, sources_md = clean
    make_sources(sources_md, {DEA_S2_SOURCE: "false"})
    failures = preflip.check_sources(export, sources_md)
    assert failures
    text = rendered(failures)
    assert all(f.check == "sources" for f in failures)
    assert "trend" in text
    assert DEA_S2_SOURCE in text
    assert "trend-0123abcd.parquet" in text


def test_missing_source_row_fails(tmp_path: Path) -> None:
    export = make_export(tmp_path / "export")
    failures = preflip.check_sources(export, tmp_path / "absent.md")
    assert failures
    assert "has no row" in rendered(failures)


def test_unknown_logical_name_fails(clean: tuple[Path, Path, Path]) -> None:
    _, export, sources_md = clean
    manifest = json.loads((export / "manifest.json").read_text(encoding="utf-8"))
    manifest["files"]["mystery.json"] = {"file": "mystery-0123abcd.json"}
    (export / "manifest.json").write_text(json.dumps(manifest), encoding="utf-8")
    failures = preflip.check_sources(export, sources_md)
    assert len(failures) == 1
    assert failures[0].file == "mystery-0123abcd.json"
    assert "no source mapping" in failures[0].detail


def test_missing_manifest_fails(tmp_path: Path) -> None:
    (tmp_path / "export").mkdir()
    failures = preflip.check_sources(tmp_path / "export", make_sources(tmp_path / "S.md"))
    assert [f.file for f in failures] == ["manifest.json"]


def test_invalid_manifest_fails(tmp_path: Path) -> None:
    export = tmp_path / "export"
    export.mkdir()
    (export / "manifest.json").write_text("{not json", encoding="utf-8")
    failures = preflip.check_sources(export, make_sources(tmp_path / "S.md"))
    assert [f.file for f in failures] == ["manifest.json"]


def test_manifest_without_files_dict_fails(tmp_path: Path) -> None:
    export = tmp_path / "export"
    export.mkdir()
    (export / "manifest.json").write_text(json.dumps({"files": []}), encoding="utf-8")
    failures = preflip.check_sources(export, make_sources(tmp_path / "S.md"))
    assert [f.file for f in failures] == ["manifest.json"]


# offsets tables


def test_offsets_entries_pass_when_all_sources_public(tmp_path: Path) -> None:
    export = add_offsets_entries(make_export(tmp_path / "export"))
    sources_md = make_sources(tmp_path / "S.md", offsets="true")
    assert preflip.check_sources(export, sources_md) == []


def test_offsets_false_fails_each_offsets_file(tmp_path: Path) -> None:
    export = add_offsets_entries(make_export(tmp_path / "export"))
    sources_md = make_sources(tmp_path / "S.md", offsets="false")
    failures = preflip.check_sources(export, sources_md)
    assert {f.file for f in failures} == set(OFFSETS_FILES.values())
    assert all(f.check == "sources" and OFFSETS_SOURCE in f.detail for f in failures)


def test_offsets_row_missing_fails_each_offsets_file(tmp_path: Path) -> None:
    export = add_offsets_entries(make_export(tmp_path / "export"))
    sources_md = make_sources(tmp_path / "S.md")
    failures = preflip.check_sources(export, sources_md)
    assert {f.file for f in failures} == set(OFFSETS_FILES.values())
    assert all("has no row" in f.detail and OFFSETS_SOURCE in f.detail for f in failures)


def test_offsets_dea_false_fails_trend_but_not_overlap(tmp_path: Path) -> None:
    export = add_offsets_entries(make_export(tmp_path / "export"))
    sources_md = make_sources(tmp_path / "S.md", {DEA_S2_SOURCE: "false"}, offsets="true")
    failures = [
        f for f in preflip.check_sources(export, sources_md) if f.file in OFFSETS_FILES.values()
    ]
    assert {f.file for f in failures} == {
        OFFSETS_FILES["offsets"],
        OFFSETS_FILES["offset-trend"],
        OFFSETS_FILES["offset-trend-sensitivity"],
    }
    assert all(DEA_S2_SOURCE in f.detail and OFFSETS_SOURCE not in f.detail for f in failures)


def test_offset_map_entries_pass_when_all_sources_public(tmp_path: Path) -> None:
    export = add_offset_map_entries(add_offsets_entries(make_export(tmp_path / "export")))
    sources_md = make_sources(tmp_path / "S.md", offsets="true", abs_states="true")
    assert preflip.check_sources(export, sources_md) == []


@pytest.mark.parametrize("abs_row", ["false", None], ids=["false", "missing"])
def test_abs_not_true_fails_only_the_wa_boundary_file(tmp_path: Path, abs_row: str | None) -> None:
    export = add_offset_map_entries(add_offsets_entries(make_export(tmp_path / "export")))
    sources_md = make_sources(tmp_path / "S.md", offsets="true", abs_states=abs_row)
    failures = preflip.check_sources(export, sources_md)
    assert {f.file for f in failures} == {OFFSET_MAP_FILES["wa-boundary"]}
    assert all(f.check == "sources" and ABS_STATES_SOURCE in f.detail for f in failures)


def test_offsets_false_fails_offset_points(tmp_path: Path) -> None:
    export = add_offset_map_entries(make_export(tmp_path / "export"))
    sources_md = make_sources(tmp_path / "S.md", offsets="false", abs_states="true")
    failures = preflip.check_sources(export, sources_md)
    assert {f.file for f in failures} == {OFFSET_MAP_FILES["offset-points"]}
    assert all(OFFSETS_SOURCE in f.detail for f in failures)


# CEA-masked trend rows

CEA_EXTENTS = ("project_area", "cea", "cea")
TREND_PARQUET = "trend-0123abcd.parquet"
TREND_JSON = "trend-by-project-0123abcd.json"


@pytest.mark.parametrize("cea", ["false", None])
def test_cea_rows_fail_when_cea_not_public(tmp_path: Path, cea: str | None) -> None:
    export = make_export(tmp_path / "export", CEA_EXTENTS)
    failures = preflip.check_sources(export, make_sources(tmp_path / "S.md", cea=cea))
    assert [(f.check, f.file) for f in failures] == [
        ("sources", TREND_PARQUET),
        ("sources", TREND_JSON),
    ]
    for f in failures:
        assert "2 row(s)" in f.detail
        assert "'cea'" in f.detail
        assert CEA_SOURCE in f.detail


@pytest.mark.parametrize("cea", ["false", None])
def test_no_cea_rows_pass_when_cea_not_public(tmp_path: Path, cea: str | None) -> None:
    export = make_export(tmp_path / "export", ("project_area",))
    assert preflip.check_sources(export, make_sources(tmp_path / "S.md", cea=cea)) == []


def test_cea_rows_pass_when_cea_public_and_nothing_read(tmp_path: Path) -> None:
    export = make_export(tmp_path / "export", CEA_EXTENTS)
    (export / TREND_PARQUET).write_bytes(b"junk")
    (export / TREND_JSON).unlink()
    assert preflip.check_sources(export, make_sources(tmp_path / "S.md", cea="true")) == []


def test_empty_json_object_passes_when_cea_not_public(tmp_path: Path) -> None:
    export = make_export(tmp_path / "export")
    (export / TREND_JSON).write_text("{}", encoding="utf-8")
    assert preflip.check_sources(export, make_sources(tmp_path / "S.md", cea="false")) == []


@pytest.mark.parametrize(
    "payload",
    [
        {"P0": [{"year": 2020}]},
        {"P0": [{"year": 2020, "extent": "project_area"}, "x"]},
        {"P0": "nope"},
        [{"year": 2020, "extent": "cea"}],
        "cea",
    ],
)
def test_json_not_showing_extent_fails_when_cea_not_public(tmp_path: Path, payload: object) -> None:
    export = make_export(tmp_path / "export")
    (export / TREND_JSON).write_text(json.dumps(payload), encoding="utf-8")
    failures = preflip.check_sources(export, make_sources(tmp_path / "S.md", cea="false"))
    assert [f.file for f in failures] == [TREND_JSON]
    assert failures[0].detail.startswith("cannot check extent for CEA-masked rows: ")


def test_unreadable_trend_files_fail_when_cea_not_public(tmp_path: Path) -> None:
    export = make_export(tmp_path / "export")
    (export / TREND_PARQUET).write_bytes(b"junk")
    (export / TREND_JSON).unlink()
    failures = preflip.check_sources(export, make_sources(tmp_path / "S.md", cea="false"))
    assert [(f.check, f.file) for f in failures] == [
        ("sources", TREND_PARQUET),
        ("sources", TREND_JSON),
    ]
    assert all(f.detail.startswith("cannot check extent for CEA-masked rows: ") for f in failures)


def test_parquet_without_extent_column_fails(tmp_path: Path) -> None:
    export = make_export(tmp_path / "export")
    write_trend_parquet(export / TREND_PARQUET, ["x"], with_extent=False)
    failures = preflip.check_sources(export, make_sources(tmp_path / "S.md", cea="false"))
    assert [f.file for f in failures] == [TREND_PARQUET]
    assert failures[0].detail.startswith("cannot check extent for CEA-masked rows: ")


# attributions


@pytest.mark.parametrize("label", ["DEA", "CER", "Esri"])
def test_dropped_attribution_fails(tmp_path: Path, label: str) -> None:
    site = make_site(tmp_path / "site", drop=[label])
    failures = preflip.check_attributions(site)
    assert len(failures) == 1
    assert failures[0].check == "attributions"
    assert label in failures[0].render()


def test_tag_split_phrase_passes(tmp_path: Path) -> None:
    assert preflip.check_attributions(make_site(tmp_path / "site", split=True)) == []


def test_missing_index_fails(tmp_path: Path) -> None:
    (tmp_path / "site").mkdir()
    failures = preflip.check_attributions(tmp_path / "site")
    assert len(failures) == 1
    assert failures[0].check == "attributions"


def test_offsets_attributions_constants() -> None:
    assert set(preflip.ATTRIBUTIONS) == {"CER", "DEA", "Esri"}
    assert preflip.OFFSETS_ATTRIBUTIONS["DWER"] == "WA Offsets Register (DWER-078)"
    assert preflip.OFFSETS_ATTRIBUTIONS["DWER licence"] == "licensed under CC BY-NC 4.0"
    assert preflip.OFFSETS_ATTRIBUTIONS["DMIRS"] == (
        "Mining Tenements (DMIRS-003), Department of Energy, Mines, "
        "Industry Regulation and Safety, CC BY 4.0"
    )
    assert preflip.OFFSETS_ATTRIBUTIONS["DBCA"] == (
        "Legislated Lands and Waters (DBCA-011), Department of Biodiversity, "
        "Conservation and Attractions, CC BY-NC 4.0"
    )
    assert preflip.OFFSETS_ATTRIBUTIONS["DEA Land Cover"] == (
        "DEA Land Cover (Landsat, Collection 3), Geoscience Australia, CC BY 4.0"
    )
    assert len(set(preflip.OFFSETS_ATTRIBUTIONS.values())) == len(preflip.OFFSETS_ATTRIBUTIONS)
    assert (
        preflip.OFFSETS_ATTRIBUTIONS["ABS"]
        == "Based on Australian Bureau of Statistics data (CC BY 4.0)"
    )
    assert "ABS" not in preflip.ATTRIBUTIONS
    for label, string in preflip.ATTRIBUTIONS.items():
        assert preflip.OFFSETS_ATTRIBUTIONS[label] == string
    assert preflip.OFFSETS_PAGE == "offsets.html"


def test_offsets_page_with_every_credit_passes(tmp_path: Path) -> None:
    site = make_site(tmp_path / "site")
    make_offsets_page(site)
    assert preflip.check_attributions(site) == []


@pytest.mark.parametrize(
    "label",
    ["DWER", "DWER licence", "ABS", "DMIRS", "DBCA", "DEA Land Cover", "CER", "DEA", "Esri"],
)
def test_offsets_page_missing_a_credit_fails(tmp_path: Path, label: str) -> None:
    site = make_site(tmp_path / "site")
    make_offsets_page(site, drop=[label])
    failures = preflip.check_attributions(site)
    assert len(failures) == 1
    assert failures[0].check == "attributions"
    assert failures[0].file == "offsets.html"
    assert label in failures[0].render()
    if label == "DWER licence":
        assert "CC BY-NC 4.0" in failures[0].render()
    if label == "DBCA":
        assert "CC BY-NC 4.0" in failures[0].render()
    if label == "ABS":
        assert "Based on Australian Bureau of Statistics data (CC BY 4.0)" in failures[0].render()


def test_site_without_offsets_page_checks_index_only(tmp_path: Path) -> None:
    assert preflip.check_attributions(make_site(tmp_path / "site")) == []
    failures = preflip.check_attributions(make_site(tmp_path / "other", drop=["DEA"]))
    assert len(failures) == 1
    assert failures[0].file == "index.html"


def test_unreadable_offsets_page_fails(tmp_path: Path) -> None:
    site = make_site(tmp_path / "site")
    (site / "offsets.html").mkdir()
    failures = preflip.check_attributions(site)
    assert len(failures) == 1
    assert failures[0].file == "offsets.html"
    assert "cannot read offsets.html" in failures[0].detail


def test_repo_site_has_attributions() -> None:
    root = Path(__file__).resolve().parents[1]
    assert preflip.check_attributions(root / "site") == []


# leaks


@pytest.mark.parametrize(
    ("name", "content", "needle"),
    [
        ("summary-0123abcd.json", '{"p": "/Users/someone/data"}', "/Users/"),
        ("summary-0123abcd.json", '{"c": "name@example.org"}', "name@example.org"),
        ("changes-0123abcd.json", '{"p": "/home/someone/x"}', "/home/"),
        ("project-areas-0123abcd.geojson", '{"p": "/home/someone/x"}', "/home/"),
    ],
)
def test_export_leak_fails(
    clean: tuple[Path, Path, Path], name: str, content: str, needle: str
) -> None:
    site, export, _ = clean
    (export / name).write_text(content, encoding="utf-8")
    failures = preflip.check_leaks(site, export, [])
    assert failures
    text = rendered(failures)
    assert name in text
    assert needle in text
    assert all(f.check == "leaks" for f in failures)


def test_site_leak_fails(clean: tuple[Path, Path, Path]) -> None:
    site, export, _ = clean
    (site / "app.js").write_text("const p = '/Users/someone/data';\n", encoding="utf-8")
    failures = preflip.check_leaks(site, export, [])
    text = rendered(failures)
    assert "app.js" in text
    assert "/Users/" in text
    assert "site/" in text


def test_site_leaks_in_offsets_files_fail(clean: tuple[Path, Path, Path]) -> None:
    site, export, _ = clean
    (site / "offsets.js").write_text("const p = '/Users/someone/data';\n", encoding="utf-8")
    (site / "offsets.html").write_text("<p>name@example.org</p>", encoding="utf-8")
    text = rendered(preflip.check_leaks(site, export, []))
    assert "site/offsets.js" in text
    assert "/Users/" in text
    assert "site/offsets.html" in text
    assert "name@example.org" in text


def test_site_and_export_roots_distinguishable(clean: tuple[Path, Path, Path]) -> None:
    site, export, _ = clean
    (site / "a.js").write_text("/home/x", encoding="utf-8")
    (export / "a.json").write_text("/home/x", encoding="utf-8")
    files = sorted(f.file for f in preflip.check_leaks(site, export, []))
    assert files == ["export/a.json", "site/a.js"]


def test_parquet_not_scanned(clean: tuple[Path, Path, Path]) -> None:
    site, export, _ = clean
    (export / "trend-0123abcd.parquet").write_bytes(b"PAR1 /Users/someone PAR1")
    assert preflip.check_leaks(site, export, []) == []


def test_binary_site_file_scanned(clean: tuple[Path, Path, Path]) -> None:
    site, export, _ = clean
    (site / "logo.png").write_bytes(b"\x89PNG\xff\xfe\x00/Users/x")
    failures = preflip.check_leaks(site, export, [])
    assert [(f.file, f.check) for f in failures] == [("site/logo.png", "leaks")]
    assert "/Users/" in failures[0].detail


def test_non_utf8_site_file_scanned(clean: tuple[Path, Path, Path]) -> None:
    site, export, _ = clean
    (site / "legacy.js").write_bytes("caf\xe9 = '/Users/jarrod/secret';".encode("latin-1"))
    (site / "meta.png").write_bytes(b"\x89PNG\xff<x:xmp>me@example.com</x:xmp>")
    failures = preflip.check_leaks(site, export, [])
    assert sorted((f.file, f.detail.split(": ", 1)[1].split(" ", 1)[0]) for f in failures) == [
        ("site/legacy.js", "home"),
        ("site/meta.png", "email"),
    ]


def test_unreadable_file_is_failure(
    clean: tuple[Path, Path, Path], monkeypatch: pytest.MonkeyPatch
) -> None:
    site, export, _ = clean
    target = site / "locked.js"
    target.write_text("ok", encoding="utf-8")
    real = Path.read_bytes

    def fake(self: Path) -> bytes:
        if self.name == "locked.js":
            raise PermissionError("denied")
        return real(self)

    monkeypatch.setattr(Path, "read_bytes", fake)
    failures = preflip.check_leaks(site, export, [])
    assert [(f.check, f.file) for f in failures] == [("leaks", "site/locked.js")]
    assert "unreadable" in failures[0].detail


def test_skipped_site_dirs(clean: tuple[Path, Path, Path]) -> None:
    site, export, _ = clean
    (site / "node_modules").mkdir()
    (site / "node_modules" / "dep.js").write_text("/Users/x", encoding="utf-8")
    assert preflip.check_leaks(site, export, []) == []


def test_duplicates_collapse_and_sorted(clean: tuple[Path, Path, Path]) -> None:
    site, export, _ = clean
    (site / "app.js").write_text("/Users/a\n/Users/a\n", encoding="utf-8")
    failures = preflip.check_leaks(site, export, [])
    assert len(failures) == 1
    assert failures == sorted(failures, key=lambda f: (f.file, f.detail))


def test_deny_term_hit_fails(clean: tuple[Path, Path, Path]) -> None:
    site, export, _ = clean
    (site / "notes.txt").write_text("built on JBAKER-MBP today", encoding="utf-8")
    failures = preflip.check_leaks(site, export, ["jbaker-mbp"])
    assert len(failures) == 1
    assert "notes.txt" in failures[0].file


def test_deny_term_inside_word_ignored(clean: tuple[Path, Path, Path]) -> None:
    site, export, _ = clean
    (site / "notes.txt").write_text("Mr baker said", encoding="utf-8")
    assert preflip.check_leaks(site, export, ["bak"]) == []


def test_missing_dirs_yield_no_leaks(tmp_path: Path) -> None:
    assert preflip.check_leaks(tmp_path / "s", tmp_path / "e", ["x"]) == []


def test_parse_deny_merges_and_drops_blanks() -> None:
    result = preflip.parse_deny(["a", " b ", ""], "b, c,, a ,d")
    assert result == ["a", "b", "c", "d"]
    assert preflip.parse_deny([], None) == []


def test_deny_env_name() -> None:
    assert preflip.DENY_ENV == "ACCU_TRACKER_PREFLIP_DENY"


# run_preflip


def test_run_preflip_missing_dirs(clean: tuple[Path, Path, Path], tmp_path: Path) -> None:
    site, export, sources_md = clean
    with pytest.raises(FileNotFoundError, match="nosite"):
        preflip.run_preflip(tmp_path / "nosite", export, sources_md)
    with pytest.raises(FileNotFoundError, match="noexport"):
        preflip.run_preflip(site, tmp_path / "noexport", sources_md)


def test_run_preflip_concatenates(clean: tuple[Path, Path, Path]) -> None:
    site, export, sources_md = clean
    make_sources(sources_md, {DEA_S2_SOURCE: "false"})
    (site / "app.js").write_text("/Users/x", encoding="utf-8")
    (site / "index.html").write_text("<p>nothing</p>", encoding="utf-8")
    checks = {f.check for f in preflip.run_preflip(site, export, sources_md)}
    assert checks == {"sources", "attributions", "leaks"}


# cli


def run_cli(args: list[str]) -> int:
    return cli.main(["preflip", *args])


def cli_args(site: Path, export: Path, sources_md: Path) -> list[str]:
    return ["--site", str(site), "--export", str(export), "--sources", str(sources_md)]


def test_cli_clean_passes(
    clean: tuple[Path, Path, Path], capsys: pytest.CaptureFixture[str]
) -> None:
    code = run_cli(cli_args(*clean))
    out = capsys.readouterr()
    assert code == 0
    assert out.err == ""
    assert len(out.out.splitlines()) == 1
    assert out.out.startswith("preflip: pass")


def test_cli_cea_rows_fail(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    site = make_site(tmp_path / "site")
    export = make_export(tmp_path / "export", CEA_EXTENTS)
    sources_md = make_sources(tmp_path / "SOURCES.md", cea="false")
    assert run_cli(cli_args(site, export, sources_md)) == 1
    err = capsys.readouterr().err
    assert TREND_PARQUET in err
    assert "2 row(s)" in err


def test_cli_dea_false_names_trend(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    site = make_site(tmp_path / "site")
    export = make_export(tmp_path / "export")
    sources_md = make_sources(tmp_path / "SOURCES.md", {DEA_S2_SOURCE: "false"})
    assert run_cli(cli_args(site, export, sources_md)) == 1
    err = capsys.readouterr().err
    assert "trend" in err
    assert "check(s) failed" in err


def test_cli_missing_attribution_names_dea(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    site = make_site(tmp_path / "site", drop=["DEA"])
    export = make_export(tmp_path / "export")
    sources_md = make_sources(tmp_path / "SOURCES.md")
    assert run_cli(cli_args(site, export, sources_md)) == 1
    assert "DEA" in capsys.readouterr().err


def test_cli_offsets_page_without_dwer_credit_fails(
    clean: tuple[Path, Path, Path], capsys: pytest.CaptureFixture[str]
) -> None:
    make_offsets_page(clean[0], drop=["DWER"])
    assert run_cli(cli_args(*clean)) == 1
    err = capsys.readouterr().err
    assert "offsets.html" in err
    assert "DWER" in err


def test_cli_offsets_page_without_abs_credit_fails(
    clean: tuple[Path, Path, Path], capsys: pytest.CaptureFixture[str]
) -> None:
    make_offsets_page(clean[0], drop=["ABS"])
    assert run_cli(cli_args(*clean)) == 1
    err = capsys.readouterr().err
    assert "offsets.html" in err
    assert "ABS" in err


def test_abs_credit_is_not_required_of_index_page(tmp_path: Path) -> None:
    assert preflip.check_attributions(make_site(tmp_path / "site")) == []


def test_repo_site_passes_attribution_check() -> None:
    repo_site = Path(__file__).resolve().parent.parent / "site"
    assert preflip.check_attributions(repo_site) == []


def test_cli_offsets_page_with_every_credit_passes(
    clean: tuple[Path, Path, Path], capsys: pytest.CaptureFixture[str]
) -> None:
    make_offsets_page(clean[0])
    code = run_cli(cli_args(*clean))
    out = capsys.readouterr()
    assert code == 0
    assert out.err == ""
    assert out.out.startswith("preflip: pass")


@pytest.mark.parametrize(
    ("content", "needles"),
    [
        ('{"p": "/Users/someone/data"}', ["summary-0123abcd.json", "/Users/"]),
        ('{"c": "name@example.org"}', ["summary-0123abcd.json", "name@example.org"]),
    ],
)
def test_cli_export_leak(
    clean: tuple[Path, Path, Path],
    capsys: pytest.CaptureFixture[str],
    content: str,
    needles: list[str],
) -> None:
    _, export, _ = clean
    (export / "summary-0123abcd.json").write_text(content, encoding="utf-8")
    assert run_cli(cli_args(*clean)) == 1
    err = capsys.readouterr().err
    for needle in needles:
        assert needle in err


def test_cli_deny_flag(clean: tuple[Path, Path, Path], capsys: pytest.CaptureFixture[str]) -> None:
    site, _, _ = clean
    (site / "app.js").write_text("// built by zorbax\n", encoding="utf-8")
    assert run_cli([*cli_args(*clean), "--deny", "zorbax"]) == 1
    err = capsys.readouterr().err
    assert "app.js" in err
    assert "zorbax" in err


def test_cli_deny_env(
    clean: tuple[Path, Path, Path],
    capsys: pytest.CaptureFixture[str],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    site, _, _ = clean
    (site / "app.js").write_text("// built by zorbax\n", encoding="utf-8")
    monkeypatch.setenv(preflip.DENY_ENV, "other,zorbax")
    assert run_cli(cli_args(*clean)) == 1
    err = capsys.readouterr().err
    assert "app.js" in err
    assert "zorbax" in err


def test_cli_missing_site_dir(
    clean: tuple[Path, Path, Path], tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    _, export, sources_md = clean
    assert run_cli(cli_args(tmp_path / "nope", export, sources_md)) == 1
    assert "error:" in capsys.readouterr().err


def test_cli_missing_manifest(
    clean: tuple[Path, Path, Path], capsys: pytest.CaptureFixture[str]
) -> None:
    _, export, _ = clean
    (export / "manifest.json").unlink()
    assert run_cli(cli_args(*clean)) == 1
    assert capsys.readouterr().err != ""


def test_cli_site_argument_required(clean: tuple[Path, Path, Path]) -> None:
    _, export, _ = clean
    with pytest.raises(SystemExit) as exc:
        run_cli(["--export", str(export)])
    assert exc.value.code == 2


def test_repo_site_readme_names_no_person(tmp_path: Path) -> None:
    # Scan a copy of the tracked README only, never the gitignored site/data/ preview.
    root = Path(__file__).resolve().parents[1]
    site = tmp_path / "site"
    site.mkdir()
    (site / "README.md").write_bytes((root / "site" / "README.md").read_bytes())
    export = tmp_path / "export"
    export.mkdir()
    failures = preflip.check_leaks(site, export, ["jarrod"])
    assert failures == []
