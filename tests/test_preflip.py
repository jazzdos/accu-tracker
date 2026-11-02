"""Pre-flip checks on hand-built fixtures: no warehouse, no node."""

from __future__ import annotations

import json
from collections.abc import Iterable
from pathlib import Path

import pytest

from accu_tracker import cli, preflip, sources
from accu_tracker.export import AREAS_SOURCE, DEA_S2_SOURCE, REGISTER_SOURCE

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


def make_export(directory: Path) -> Path:
    directory.mkdir(parents=True, exist_ok=True)
    files: dict[str, dict[str, object]] = {}
    for name in LOGICAL_NAMES:
        stem, _, ext = name.partition(".")
        file = f"{stem}-0123abcd.{ext}"
        if ext == "parquet":
            (directory / file).write_bytes(b"PAR1\x00\x01")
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


def make_sources(path: Path, public: dict[str, str] | None = None) -> Path:
    public = public or {}
    for source in (REGISTER_SOURCE, AREAS_SOURCE, DEA_S2_SOURCE):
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
