---
id: st-5084
title: Bootstrap Terraform in infra/ with offline init
type: chore
epic: st-b8dc
priority: P1
depends_on: []
touches: [.github/workflows/ci.yml, .gitignore, docs/research/framework-findings.md, infra/.terraform.lock.hcl, infra/README.md, infra/bootstrap/.terraform.lock.hcl, infra/bootstrap/main.tf, infra/bootstrap/outputs.tf, infra/bootstrap/terraform.tfvars.example, infra/bootstrap/tests/state_bucket.tftest.hcl, infra/bootstrap/variables.tf, infra/bootstrap/versions.tf, infra/versions.tf, tests/test_infra.py]
exclusive: false
created: 2026-11-01
updated: 2026-11-01
---
## Description

Design section 4: Terraform for all AWS resources lives in `infra/`, region ap-southeast-2. This story lays the foundation only; resources come in later stories.

- `infra/bootstrap/`: local-state config that creates the state bucket (versioning on, public access blocked, SSE).
- `infra/`: `versions.tf` pinning Terraform `>= 1.15` and hashicorp/aws exactly `5.100.0`; S3 backend with `use_lockfile = true`, region ap-southeast-2, profile `accu-tracker-tf`; `.terraform.lock.hcl` copied from `~/Documents/swan-wetland-change/infra/.terraform.lock.hcl`'s 5.100.0 entry.
- Offline init: `terraform init -backend=false -plugin-dir=<swan>/infra/.terraform/providers` reads the unpacked provider (648 MB, darwin_arm64) so nothing downloads on the metered link. Document the command in `infra/README.md`. If it does not work offline, park the story: any provider download needs Jarrod's say-so.
- `tests/test_infra.py`: runs `terraform fmt -check -recursive infra`, init as above into a temp `TF_DATA_DIR`, `validate`, and `terraform test`; skips with a reason when `terraform` is not on PATH or the plugin dir (default derived from `Path.home()`, overridable by env var) is missing.
- CI: a `terraform` job in `.github/workflows/ci.yml` running fmt, init `-backend=false` (registry download is fine on GitHub's network) and validate.
- `.gitignore`: `infra/**/.terraform/`, `*.tfstate*`, `*.tfvars` (except a committed `*.tfvars.example`).

Agents never run `terraform plan` or `apply`.

## Acceptance Criteria

- [ ] `terraform -chdir=infra init -backend=false -plugin-dir=<swan providers dir>` succeeds using only the local plugin dir (story notes record the command and its output tail, showing no provider download).
- [ ] `terraform fmt -check -recursive infra` and `terraform -chdir=infra validate` exit 0.
- [ ] `infra/versions.tf` pins `hashicorp/aws` to `= 5.100.0` and the backend block sets `use_lockfile = true` and region `ap-southeast-2`.
- [ ] `infra/bootstrap` defines the state bucket with versioning enabled and all four public-access-block settings true, checked by a `terraform test` file run with a mock provider.
- [ ] `pytest -q tests/test_infra.py` passes on lux and skips cleanly with `PATH` lacking terraform (pytest).
- [ ] `.github/workflows/ci.yml` has a terraform job that runs fmt, init `-backend=false` and validate.
- [ ] `git check-ignore infra/.terraform infra/terraform.tfstate infra/prod.tfvars` reports all three ignored.

## Implementation Plan

## Verified facts (explored in /Users/jarrodbaker/Documents/accu-tracker/.worktrees/st-5084)

- `infra/` does not exist yet; `.gitignore` has no Terraform entries; `.github/workflows/ci.yml` has one job (`test`); `tests/test_ci.py` already asserts on the `test` job via `yaml` (the conda env has pyyaml; base python does not).
- `terraform` v1.15.8 is at `/opt/homebrew/bin/terraform` (satisfies `>= 1.15`). Swan plugin dir `/Users/jarrodbaker/Documents/swan-wetland-change/infra/.terraform/providers` holds `registry.terraform.io/hashicorp/aws/5.100.0/darwin_arm64`.
- Swan lock file has `constraints = "~> 5.0"`. With our exact pin `= 5.100.0` that constraint must be rewritten to `"5.100.0"` (Terraform records an exact pin that way); the version and hashes stay as in swan.
- Prototype run in the scratchpad (not in the worktree) proved the whole design offline: `terraform fmt -check -recursive infra` exit 0; `terraform -chdir=infra init -backend=false -plugin-dir=<swan providers>` prints "Reusing previous version of hashicorp/aws from the dependency lock file / Installing hashicorp/aws v5.100.0" with no "Finding ... versions" line, exit 0; lock file unchanged by init; `validate` succeeds for both `infra` and `infra/bootstrap` with a backend "s3" block present; `terraform -chdir=infra/bootstrap test` with `mock_provider "aws" {}` and `command = plan` passes (1 passed). Each config dir needs its own `.terraform.lock.hcl` and its own `TF_DATA_DIR`.
- `git check-ignore infra/.terraform` only matches a directory-only pattern when the directory exists, so run the story's real init (default data dir) before the check-ignore acceptance command, or the test uses a path inside the directory.

## Steps

1. tests/test_infra.py (red first). Always-run static tests: versions pin and backend settings, lock file pin, bootstrap resources and tftest content, gitignore behaviour via `git check-ignore`, CI terraform job. Terraform-dependent tests (skip with a reason if `terraform` is not on PATH or the plugin dir `ACCU_TRACKER_TF_PLUGIN_DIR` / default `Path.home()/Documents/swan-wetland-change/infra/.terraform/providers` is missing): fmt check; init into a temp `TF_DATA_DIR` for `infra` and `infra/bootstrap` and assert no registry "Finding" line; `validate`; `terraform test` in bootstrap; a mutation test that flips `block_public_acls` to false in a temp copy of bootstrap and asserts `terraform test` fails (proves the test file bites).
2. infra files: `infra/versions.tf`, `infra/.terraform.lock.hcl`, `infra/bootstrap/{versions.tf,main.tf,variables.tf,outputs.tf,.terraform.lock.hcl,terraform.tfvars.example,tests/state_bucket.tftest.hcl}`; `.gitignore` Terraform block.
3. `.github/workflows/ci.yml` `terraform` job; `infra/README.md` documenting bootstrap, offline init and the no plan/apply rule; one row in `docs/research/framework-findings.md`.
4. Verify in the stated order (ruff check, ruff format --check, mypy src, pytest), run the story's acceptance commands, run pytest with a PATH lacking terraform, and append a `## Notes` section to the story file with the command and output tail.

## What the tests prove

- static pin tests: acceptance criterion 3 and that the lock constraint matches the pin (otherwise init fails).
- init test: init succeeded from the local plugin dir alone (no registry lookup), criterion 1.
- fmt/validate tests: criterion 2 for both configs.
- terraform test + mutation test: criterion 4, including that the assertions can fail.
- gitignore test: criterion 7, plus the lock file and `.tfvars.example` are not ignored.
- CI test: criterion 6.
- skip behaviour: criterion 5.

## Implementation Notes

- 2026-11-01T03:04:30.899Z: ## st-5084 verification notes

Offline init command (no downloads, backend disabled, provider from the swan-wetland-change plugin dir):

    terraform -chdir=infra init -backend=false -plugin-dir=/Users/jarrodbaker/Documents/swan-wetland-change/infra/.terraform/providers 2>&1 | tail -15

Output tail (ANSI colour codes stripped), run after removing the git-ignored infra/.terraform:

    Initializing provider plugins...
    - Reusing previous version of hashicorp/aws from the dependency lock file
    - Installing hashicorp/aws v5.100.0...
    - Installed hashicorp/aws v5.100.0 (unauthenticated)

    Terraform has been successfully initialized!

    You may now begin working with Terraform. Try running "terraform plan" to see
    any changes that are required for your infrastructure. All Terraform commands
    should now work.

    If you ever set or change modules or backend configuration for Terraform,
    rerun this command to reinitialize your working directory. If you forget, other
    commands will detect it and remind you to do so if necessary.

No line started with "Finding". The provider was installed from the local plugin dir, nothing was fetched from the network.

- Step 5: `terraform fmt -check -recursive infra` exit 0; `terraform -chdir=infra validate` exit 0 ("The configuration is valid").
- Step 7: `git check-ignore infra/.terraform infra/terraform.tfstate infra/prod.tfvars` printed all three paths, exit 0.
- Step 8: with terraform off PATH (`which terraform` exit 1), `tests/test_infra.py` gave 6 passed, 7 skipped; every skip reason was "terraform is not on PATH".
