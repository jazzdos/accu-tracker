# 0001 conda over uv

## Status

Accepted 2026-10-29 (Jarrod). This repo adopts geospatial-framework ADR 0001, which was accepted 2026-10-20 (Jarrod).

## Context

The research-code profile in the standards repo asks for `uv`, `pyproject.toml` and a pinned `.python-version` (`~/Documents/standards/profiles/research-code.md`). The geospatial-framework repo records why its projects deviate: the geospatial binary stack (GDAL, PROJ, GEOS, rasterio, pyogrio) installs coherently from conda-forge, and mixing wheels with independently built binaries breaks it (practice P-111). That record is `~/Documents/geospatial-framework/docs/decisions/0001-conda-over-uv.md`. It states that every project started from the framework template uses conda, with one environment per project defined in `environment.yml`, never the base environment.

accu-tracker was started from that template. The design of 2026-10-29 says "ADR 0001 holds: one environment per project" and creates the `accu-tracker` environment as a clone of the `geospatial-framework` environment, with `dbt-core` and `dbt-duckdb` added (`docs/plans/2026-10-29-design.md`, section 2).

Options considered: the framework ADR weighs the profile's `uv` against conda and chooses conda. The accu-tracker design does not weigh any other environment option; not recorded.

Sources: `docs/plans/2026-10-29-design.md` (section 2), `docs/plans/2026-10-29-stage-1.md` (conventions and Task 0), `docs/research/framework-findings.md` (step 0 and step 17 rows), `docs/handoffs/2026-10-29-stage-1.md`, `~/Documents/geospatial-framework/docs/decisions/0001-conda-over-uv.md`.

## Decision

accu-tracker uses conda, not uv. The environment is `accu-tracker`, defined in `environment.yml` from the conda-forge channel only (`nodefaults`). There is one environment for the project, never base. `pip` is used inside that environment only for packages absent from conda-forge and for the editable installs of this package and of `geoframe` (`--no-deps`). Runtime dependencies are declared in `environment.yml`, apart from `geoframe`, which `pyproject.toml` lists (`geoframe>=0.1.0`) and which is installed editable. The project `CLAUDE.md` states the deviation so a session does not apply the profile's `uv` commands.

## Consequences

- The repo deviates from the research-code profile on the environment manager only. `ruff`, `mypy` and `pytest` still apply and run from the activated environment, as the Verification list in `AGENTS.md` shows.
- Installs are gated: never into base, ask before installing into any other environment, and agents never install anything (`CLAUDE.md`, `AGENTS.md`).
- CI builds the environment from `environment.yml` with micromamba, so it resolves fresh on each run. The first CI run on 2026-10-30 resolved `python-duckdb` 2.0.0 while the local environment had 1.5.6, and `environment.yml` now pins `python-duckdb>=1.5,<2` (findings log, step 17).
- The local environment and `environment.yml` drifted at first. On a metered connection `conda create --clone --offline` failed, the environment was made by copying the sibling environment's files, and `dbt-core` and `dbt-duckdb` came from pip although `environment.yml` lists them from conda-forge. `environment.lock.yml` was exported to record what was installed (findings log, step 0; handoff of 2026-10-29).
- luminosity builds the environment from `environment.yml` with a user-level micromamba (`docs/plans/2026-10-30-stage-2-design.md`, section 2).
- Whether the standards repo later added a conda option to the research-code profile is not recorded in this repo. Reversing this decision needs a new ADR that supersedes this one.
