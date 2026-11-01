---
id: st-5084
title: Bootstrap Terraform in infra/ with offline init
type: chore
epic: st-b8dc
priority: P1
depends_on: []
touches: [infra/**, tests/test_infra.py, .github/workflows/ci.yml, .gitignore]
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
