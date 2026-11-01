---
id: st-b8dc
title: "Milestone 3: publishing on AWS, private"
type: epic
priority: P1
depends_on: []
touches: []
exclusive: false
created: 2026-11-01
updated: 2026-11-01
---
## Description

Milestone 3 of the stage-2 design (`docs/plans/2026-10-30-stage-2-design.md`, sections 1, 4 and 5): export marts as Parquet, JSON and GeoJSON, host them and a static ArcGIS Maps SDK page on S3 behind CloudFront with basic auth, all AWS resources in Terraform under `infra/`, and refresh the data from the monthly run.

Done when (design section 1): `terraform apply` from lux creates the buckets, distribution and IAM; a monthly run refreshes the dashboard with no manual step; an anonymous request gets an auth challenge.

Shared context:
- AWS account ready (design section 4, "Terraform on lux" item 1): region ap-southeast-2, CLI profile `accu-tracker` (aws login), Terraform profile `accu-tracker-tf` (credential_process). Terraform 1.15.8 on lux.
- hashicorp/aws pinned at 5.100.0; an unpacked copy sits in `~/Documents/swan-wetland-change/infra/.terraform/providers` (darwin_arm64), so init can run offline with `-plugin-dir`. Any provider download on the metered link needs Jarrod's say-so.
- Agents never run `terraform plan` or `apply`; CI and pytest run only `fmt -check`, `validate -backend=false` and `terraform test` with a mock provider.
- No secret ever enters the repo or Terraform state where avoidable: the basic-auth password is a sensitive variable, the uploader access key is created by Jarrod outside Terraform, the ArcGIS key is a GitHub secret.
- Upload consistency: data files under versioned names first, `manifest.json` last; the page reads the manifest first.

Human steps (Jarrod, not stories):
1. Apply `infra/bootstrap` (state bucket), then review `terraform plan` and apply `infra/`.
2. Create the uploader access key, store it in the 1Password `Infra` vault, and place the credential file on luminosity that `system/README.md` names.
3. Set GitHub repo variables (deploy role ARN, site bucket, distribution id) and the `ARCGIS_API_KEY` secret.
4. Restrict the ArcGIS API key to Basemap Styles and the CloudFront domain as referrer; check usage on the Esri dashboard after the first month.
5. Confirm the AWS Budgets alert email subscription.
