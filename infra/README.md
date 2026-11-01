# infra

## Purpose

Terraform for all AWS resources of accu-tracker lives here, in region ap-southeast-2. This story only lays the foundation: provider and backend pins, a state bucket bootstrap and CI checks. Resources arrive in later stories. Agents never run `terraform plan` or `terraform apply`; the operator does.

## Layout

- `versions.tf` pins Terraform >= 1.15 and `hashicorp/aws` exactly 5.100.0. It configures the S3 backend with `use_lockfile = true`, region ap-southeast-2 and profile `accu-tracker-tf`.
- `.terraform.lock.hcl` is copied from swan-wetland-change's 5.100.0 entry. The constraint line was changed from `~> 5.0` to `5.100.0` to match the exact pin.
- `bootstrap/` is a local-state configuration that creates the state bucket: versioning, all four public access block settings and SSE AES256. It has a `terraform test` file that runs against a mock provider.

## Bootstrap (operator only)

Run once with the `accu-tracker-tf` profile:

```
terraform -chdir=infra/bootstrap init
terraform -chdir=infra/bootstrap plan
terraform -chdir=infra/bootstrap apply
```

Keep `infra/bootstrap/terraform.tfstate` local; it is gitignored.

The bucket name `jazzdos-accu-tracker-tfstate` is unverified for global availability. If S3 reports it taken, change both the `bucket` in `versions.tf` and the default of `state_bucket_name` in `bootstrap/variables.tf`.

## Offline init (metered connection)

```
terraform -chdir=infra init -backend=false -plugin-dir=$HOME/Documents/swan-wetland-change/infra/.terraform/providers
terraform -chdir=infra/bootstrap init -backend=false -plugin-dir=$HOME/Documents/swan-wetland-change/infra/.terraform/providers
```

This reads the unpacked darwin_arm64 aws 5.100.0 provider (648 MB) from the swan-wetland-change checkout, so nothing downloads. A correct run prints `Installing hashicorp/aws v5.100.0` and no `Finding ... versions` line. Any provider download needs Jarrod's say-so.

Then run:

```
terraform -chdir=infra validate
terraform fmt -check -recursive infra
terraform -chdir=infra/bootstrap test
```

## Tests

`pytest -q tests/test_infra.py` runs the offline steps above into temporary `TF_DATA_DIR`s. It skips the terraform-dependent tests when `terraform` is not on PATH or the plugin dir is missing. Override the plugin dir with `ACCU_TRACKER_TF_PLUGIN_DIR`.

## CI

The `terraform` job in `.github/workflows/ci.yml` runs `terraform fmt -check`, `init -backend=false` (registry download, on GitHub's network) and `validate`, plus the bootstrap mock-provider test.
