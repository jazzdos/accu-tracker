---
id: st-b8dc
title: "Milestone 3: publishing on AWS, private"
type: epic
priority: P1
depends_on: []
touches: []
exclusive: false
created: 2026-11-01
updated: 2026-11-03
parked_complexity: routine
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

## Questions

- 2026-11-01T05:26:58.747Z: Milestone 3 epic st-b8dc is a container whose done condition needs your actions: apply infra/bootstrap, review terraform plan and apply infra/ from lux (human step 1; agents never run plan or apply), create the uploader access key and its credential file on luminosity (step 2), set the GitHub variables and the ARCGIS_API_KEY secret (step 3), restrict the ArcGIS key (step 4) and confirm the budget alert email (step 5). Its child stories still to do (st-2968, st-5fd4, st-5fe4, st-f195, st-f5e8; st-5084, st-39f8, st-5464, st-9b9f and st-260a are done) are worked separately. Options: (a) keep the epic parked until a monthly run refreshes the dashboard with no manual step and an anonymous request gets an auth challenge, then close it yourself; (b) have a worker close it with --allow-empty once you confirm those facts and that terraform apply succeeded. Which do you want?

## Implementation Notes

- 2026-11-03T02:58:10.283Z: 2026-11-03: Jarrod removed the rule that agents never run terraform plan or apply, so that line and the earlier question no longer apply. An agent ran the infra/bootstrap and infra/ applies and set the three GitHub variables; Jarrod set the ARCGIS_API_KEY secret. Human steps 1 and 3 are done. Steps 2, 4 and 5 remain.
- 2026-11-03T03:51:14.985Z: 2026-11-03: Step 5 checked: both budget notifications (actual and forecast over 100 percent) have a direct EMAIL subscriber and state OK; no SNS topic. Step 2 part done: an agent created the uploader key at Jarrod's request and wrote it to luminosity at ~/.config/credstore/accu-tracker-aws-uploader (mode 600, shared credentials format); sts confirms the user accu-tracker-uploader. The 1Password Infra copy is still open because the agent service account cannot see Infra. Step 4 waits on Jarrod's ArcGIS sign-in.
