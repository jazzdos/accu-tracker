---
id: st-542c
title: "Site: dbt model documentation at /docs/index.html"
type: feature
priority: P2
depends_on: []
touches: [.github/workflows/site.yml, .gitignore, AGENTS.md, README.md, docs/data-reference.md, docs/method.md, docs/plans/2026-12-07-dbt-docs-design.md, docs/plans/2026-12-07-dbt-docs.md, docs/research/framework-findings.md, scripts/build_dbt_docs.sh, site/README.md, site/index.html, site/offsets.html, tests/test_dbt_docs.py, tests/test_offsets_site.py, tests/test_site.py, tests/test_site_workflow.py]
exclusive: false
created: 2026-12-07
updated: 2026-12-07
---

## Description

Jarrod approved on 2026-12-07 (option A): the site deploy builds the dbt docs as one static page and serves it at /docs/index.html, behind the same access as the rest of the site. site.yml installs dbt-core ~=1.12.0 and dbt-duckdb ~=1.11.0, runs dbt docs generate --static --empty-catalog against an empty DuckDB with DBT_SEND_ANONYMOUS_USAGE_STATS=false (so the page sends no usage tracking), copies dbt/target/static_index.html to site/docs/index.html before the sync, and invalidates /docs/index.html. The deploy also triggers on dbt/**. site/docs/ is gitignored. Both pages, README, docs/method.md and docs/data-reference.md link to it. Design: docs/plans/2026-12-07-dbt-docs-design.md.

## Acceptance Criteria

- [ ] site.yml builds the docs page before the sync with usage stats off
- [ ] triggers on site/** and dbt/**
- [ ] and invalidates /docs/index.html; tests/test_site_workflow.py checks each
- [ ] A test generates the docs page from a copy of the dbt project and checks it holds the main marts
- [ ] no local absolute path and send_anonymous_usage_stats false
- [ ] site/index.html and site/offsets.html link to docs/index.html in their Data and coordinate systems sections
- [ ] with tests; README
- [ ] site/README.md
- [ ] docs/method.md and docs/data-reference.md mention the page
- [ ] site/docs/ is in .gitignore

## Implementation Plan

# dbt model documentation on the site Implementation Plan

> **For Claude:** REQUIRED SUB-SKILL: Use kit:build-flow to execute this plan.

**Goal:** The site deploy builds the dbt docs as one static page and serves it at `/docs/index.html`; the pages and docs link to it.

**Architecture:** `scripts/build_dbt_docs.sh` runs `dbt docs generate --static --empty-catalog` against an empty DuckDB with usage tracking off and copies `static_index.html` to a given path. `.github/workflows/site.yml` installs pinned dbt, runs the script into `site/docs/index.html` before the S3 sync, triggers on `dbt/**` too and invalidates `/docs/index.html`. `site/docs/` is gitignored.

**Tech Stack:** POSIX sh, dbt-core 1.12 / dbt-duckdb 1.11 (conda env `accu-tracker`), GitHub Actions YAML, plain HTML, pytest, ruff.

Design: `docs/plans/2026-12-07-dbt-docs-design.md` (in the worktree). Story st-542c.

Conventions for every task:
- Activate the env first: `source "$(conda info --base)/etc/profile.d/conda.sh" && conda activate accu-tracker`.
- Test first (kit:tdd): write the failing test, run it, see the expected failure, then implement.
- Run only the test files named in the task; the full suite runs once at the end.
- No commits, no push, no network beyond what the tests already do, no luminosity. Agents never install packages.
- Writing: flat factual prose, no em dashes. Never mention whether the site is public or private, or any plan to change that.

Tasks and batches (no two tasks in one batch edit the same file):

| Task | Files | Batch |
| --- | --- | --- |
| T1 Build script and its test | `scripts/build_dbt_docs.sh` (new, executable), `tests/test_dbt_docs.py` (new) | 1 |
| T2 Site workflow and gitignore | `.github/workflows/site.yml`, `tests/test_site_workflow.py`, `.gitignore`, `tests/test_site.py` (gitignore test only) | 1 |
| T3 Page links | `site/index.html`, `site/offsets.html`, `tests/test_offsets_site.py` | 2 |
| T4 Docs and records | `README.md`, `site/README.md`, `docs/method.md`, `docs/data-reference.md`, `AGENTS.md`, `docs/research/framework-findings.md` | 2 |

---

### Task 1: Build script and its test

**Files:**
- Create: `scripts/build_dbt_docs.sh` (mode 755)
- Create: `tests/test_dbt_docs.py`

**Step 1: Write the failing test** `tests/test_dbt_docs.py`:

```python
"""The dbt docs page that the site deploy builds (st-542c)."""

import os
import shutil
import subprocess
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
SCRIPT = ROOT / "scripts" / "build_dbt_docs.sh"


@pytest.fixture(scope="module")
def docs_page(tmp_path_factory: pytest.TempPathFactory) -> str:
    if shutil.which("dbt") is None:
        pytest.skip("dbt is not on PATH")
    work = tmp_path_factory.mktemp("dbt-docs")
    shutil.copytree(
        ROOT / "dbt",
        work / "dbt",
        ignore=shutil.ignore_patterns("target", "logs", "__pycache__", "*.duckdb"),
    )
    out = work / "site" / "docs" / "index.html"
    env = {k: v for k, v in os.environ.items() if k != "DBT_SEND_ANONYMOUS_USAGE_STATS"}
    env.pop("ACCU_TRACKER_DUCKDB", None)
    subprocess.run(["sh", str(SCRIPT), "site/docs/index.html", "dbt"], cwd=work, env=env, check=True)
    assert out.is_file()
    return out.read_text(encoding="utf-8")


def test_script_is_executable_and_holds_the_command() -> None:
    assert os.access(SCRIPT, os.X_OK)
    text = SCRIPT.read_text()
    assert "dbt docs generate --static --empty-catalog" in text
    assert "DBT_SEND_ANONYMOUS_USAGE_STATS=false" in text


def test_page_documents_the_main_marts(docs_page: str) -> None:
    for model in (
        "model.accu_tracker.fct_vegetation_summary",
        "model.accu_tracker.fct_offset_vegetation_summary",
        "model.accu_tracker.fct_offset_surroundings",
        "model.accu_tracker.dim_project",
    ):
        assert model in docs_page, model


def test_page_sends_no_usage_tracking(docs_page: str) -> None:
    assert '"send_anonymous_usage_stats": false' in docs_page
    assert '"send_anonymous_usage_stats": true' not in docs_page


def test_page_holds_no_local_absolute_path(docs_page: str) -> None:
    for needle in (str(ROOT), str(Path.home()), "/private/", "/tmp/", "/home/runner"):
        assert needle not in docs_page, needle
    assert '"compiled_path": "target/compiled/' in docs_page
```

If any of the four model names differs in `dbt/models/marts/`, use the real name of the same model and note it.

**Step 2: Run it and see it fail**

Run: `pytest -q tests/test_dbt_docs.py`
Expected: FAIL (the script does not exist; `subprocess.run` raises, `os.access` is false).

**Step 3: Write the script** `scripts/build_dbt_docs.sh`, then `chmod 755`:

```sh
#!/bin/sh
# Build the dbt model documentation as one static HTML page (st-542c).
# Usage: scripts/build_dbt_docs.sh OUT [PROJECT_DIR]
# Run from the repository root (or the folder holding PROJECT_DIR) so the page holds only
# relative paths. The catalog is empty: no warehouse is read and no data rows are written.
# Usage tracking is off, so the page starts no tracking in a reader's browser.
set -eu
out="$1"
project_dir="${2:-dbt}"
work="$(mktemp -d)"
trap 'rm -rf "$work"' EXIT
DBT_SEND_ANONYMOUS_USAGE_STATS=false ACCU_TRACKER_DUCKDB="$work/accu.duckdb" \
  dbt docs generate --static --empty-catalog \
  --project-dir "$project_dir" --profiles-dir "$project_dir" --log-path "$work/logs"
mkdir -p "$(dirname "$out")"
cp "$project_dir/target/static_index.html" "$out"
```

**Step 4: Run the test and see it pass**

Run: `pytest -q tests/test_dbt_docs.py`
Expected: 4 passed (about 15 seconds). If `test_page_holds_no_local_absolute_path` fails, print the context around the match and report it; do not weaken the test.

---

### Task 2: Site workflow and gitignore

**Files:**
- Modify: `.github/workflows/site.yml`
- Modify: `tests/test_site_workflow.py`
- Modify: `.gitignore`
- Modify: `tests/test_site.py` (only `test_local_config_and_preview_data_are_gitignored`)

**Step 1: Write the failing tests.** In `tests/test_site_workflow.py`:

- In `test_triggers_are_push_to_main_on_site_paths_and_manual`, also assert `"dbt/**" in triggers["push"]["paths"]` and `"scripts/build_dbt_docs.sh" in triggers["push"]["paths"]`.
- Add:

```python
def test_docs_page_is_built_before_the_sync_with_pinned_dbt() -> None:
    build_index = _index_of("scripts/build_dbt_docs.sh site/docs/index.html")
    command = _steps()[build_index]["run"]
    assert 'pip install "dbt-core~=1.12.0" "dbt-duckdb~=1.11.0"' in command
    assert build_index < _index_of("aws s3 sync")
    python_steps = [
        index
        for index, step in enumerate(_steps())
        if step.get("uses", "").startswith("actions/setup-python@")
    ]
    assert len(python_steps) == 1
    assert python_steps[0] < build_index
    assert _steps()[python_steps[0]]["with"]["python-version"] == "3.12"


def test_invalidation_names_the_docs_page() -> None:
    command = _steps()[_index_of("aws cloudfront create-invalidation")]["run"]
    assert '"/docs/index.html"' in command
```

In `tests/test_site.py`, `test_local_config_and_preview_data_are_gitignored`: add `"site/docs/index.html"` to the paths that must be ignored (follow how the test lists the others).

**Step 2: Run them and see them fail**

Run: `pytest -q tests/test_site_workflow.py "tests/test_site.py::test_local_config_and_preview_data_are_gitignored"`
Expected: the trigger test, the two new tests and the gitignore test FAIL.

**Step 3: Implement.**

`.github/workflows/site.yml`:
- `on.push.paths`: `["site/**", "dbt/**", "scripts/build_dbt_docs.sh"]`.
- After `actions/checkout@v4` and before the AWS credentials step, add:

```yaml
      - uses: actions/setup-python@v5
        with:
          python-version: "3.12"

      - name: Build the dbt docs page
        run: |
          python -m pip install "dbt-core~=1.12.0" "dbt-duckdb~=1.11.0"
          sh scripts/build_dbt_docs.sh site/docs/index.html
```

- Invalidation: append `"/docs/index.html"` to the `--paths` list (no wildcard).

`.gitignore`: next to `site/config.local.js` and `site/data/`, add `site/docs/` with a comment line `# Built by the site deploy (scripts/build_dbt_docs.sh), never committed`.

**Step 4: Run the tests and see them pass**

Run: `pytest -q tests/test_site_workflow.py "tests/test_site.py::test_local_config_and_preview_data_are_gitignored"`
Expected: all pass. `test_every_action_is_pinned_and_the_aws_credentials_action_is_used` must still pass with the new `actions/setup-python@v5`.

---

### Task 3: Page links

**Files:**
- Modify: `site/index.html` (section "Data and coordinate systems", after `<ul id="downloads"></ul>`)
- Modify: `site/offsets.html` (section "Data and coordinate systems", after `<ul id="data-files" ...></ul>`)
- Modify: `tests/test_offsets_site.py`

**Step 1: Write the failing test** in `tests/test_offsets_site.py` (it already has `site_text`, `parse` and `links_to` helpers; reuse them):

```python
def test_both_pages_link_the_model_documentation() -> None:
    for page in ("index.html", "offsets.html"):
        assert len(links_to(page, "docs/index.html")) == 1, page
        html = site_text(page)
        paragraph = re.search(r'<p id="model-docs">(.*?)</p>', html, re.S)
        assert paragraph is not None, page
        text = " ".join(re.sub(r"<[^>]+>", "", paragraph.group(1)).split())
        assert "dbt" in text, page
        assert html.index("Data and coordinate systems") < html.index('id="model-docs"'), page
```

Check what `links_to` returns and how it matches hrefs before relying on it; adapt the assertion to it.

**Step 2: Run it and see it fail**

Run: `pytest -q tests/test_offsets_site.py::test_both_pages_link_the_model_documentation`
Expected: FAIL (no link).

**Step 3: Implement.** In both pages, in the Data and coordinate systems section, add:

```html
<p id="model-docs">How each table is built, column by column: <a href="docs/index.html">model documentation</a> (dbt).</p>
```

Match the indentation of the neighbouring lines.

**Step 4: Run the page tests and see them pass**

Run: `pytest -q tests/test_offsets_site.py tests/test_site.py`
Expected: all pass, none skipped for node (check the summary). If another existing test counts the links or paragraphs of these sections, update it to include the new paragraph and say so in your report.

---

### Task 4: Docs and records

**Files:**
- Modify: `README.md`, `site/README.md`, `docs/method.md`, `docs/data-reference.md`, `AGENTS.md`, `docs/research/framework-findings.md`

No new test file. Run `pytest -q tests/test_offsets_docs.py tests/test_system_readme.py tests/test_site.py` after the edits; all must pass.

1. `README.md`:
   - The line near the top that names `docs/method.md`, `docs/data-reference.md` and `docs/decisions/`: add "Model documentation (dbt): `/docs/index.html` on the site, built by the site deploy."
   - Section "Deploying the site": one short paragraph saying the deploy also builds the dbt docs page with `scripts/build_dbt_docs.sh` (`dbt docs generate --static --empty-catalog`, empty DuckDB, `DBT_SEND_ANONYMOUS_USAGE_STATS=false` so the page sends no usage tracking), copies it to `site/docs/index.html`, which is gitignored, and runs on changes under `dbt/**` too. The catalog is empty, so a column shows a type only where `schema.yml` gives one.
2. `site/README.md`: in "Files", add `docs/index.html` (built in the deploy, not committed). In "Local preview", one sentence: to see the docs page locally, run `sh scripts/build_dbt_docs.sh site/docs/index.html` from the repository root.
3. `docs/method.md`: in the Published outputs section, one sentence linking the model documentation page and saying it shows every model's description, SQL and lineage.
4. `docs/data-reference.md`: in the overview, one sentence: column descriptions of the dbt models behind these files are on the model documentation page (`/docs/index.html`).
5. `AGENTS.md`: in the Layout block add `scripts/` with the comment `# build_dbt_docs.sh (site deploy)`, keeping the block's format.
6. `docs/research/framework-findings.md`: insert one row directly after the row whose first cell is `2026-12-07 documentation`, in the same seven-column format:
   `| st-542c | The research-code docs tree and the template's site deploy, which have no model documentation step | The dbt docs are built in the site deploy with \`dbt docs generate --static --empty-catalog\` against an empty DuckDB: one 3.2 MB page in about 9 seconds, no warehouse and no data rows. The default page starts dbt Labs' Snowplow tracking in each reader's browser because the manifest carries \`send_anonymous_usage_stats: true\`; \`DBT_SEND_ANONYMOUS_USAGE_STATS=false\` at generate time turns it off. Built from a relative project path, the page holds no absolute local path | note | missing or unclear practice | When a framework project publishes dbt docs, build them static with an empty catalog and usage stats off, and test the page for tracking and local paths | template site deploy |`

---

### Final verification

After all tasks, run in this order:

```
ruff check src tests notebooks
ruff format --check src tests notebooks
mypy src
pytest -q
```

All must pass. `git status --short` shows only the files named above plus the design and this plan; `site/docs/` must not appear.

## Implementation Notes

- 2026-12-07T04:44:02.023Z: 2026-12-07: design and plan in docs/plans/2026-12-07-dbt-docs(-design).md in the worktree; build-flow batches [T1, T2], [T3, T4].

## Questions
