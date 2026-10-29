# Data sources

One row per dataset, added in the commit that first uses it. Checksum is SHA-256 (`geoframe.data.sha256sum`). `redistribute_public` records whether derived outputs may be published (profiles/research-code.md, Data governance: licence-gated export). Licence-gated export is the default: licensed raw data is never redistributed outside the terms recorded here.

| Source | URL | Licence | Fetch date | Checksum | CRS | redistribute_public | Notes |
| --- | --- | --- | --- | --- | --- | --- | --- |
| CER ACCU Scheme project register | https://cer.gov.au/document/accu-scheme-project-register-0 | CC BY 4.0 (cer.gov.au copyright policy) | 2026-10-29 | 3481c436fe3ff032a548e30569c7c8fd190a4044c86639611efdbc764bd983b7 | n/a (tabular; Project location is a state name) | true | snapshot as_of 2026-10-20, registered from accu-scheme-project-register.csv; raw/register/2026-10-20/accu-scheme-project-register.csv; Based on Clean Energy Regulator material licensed under a Creative Commons Attribution 4.0 licence |
| ACCU Scheme project areas (data.gov.au) | https://data.gov.au/data/dataset/4eac1209-869f-466f-b583-70ffded90a56 | CC BY 4.0 (CKAN license_id cc-by-4.0) | 2026-10-29 | d7465de17d1487806bdeaffdb741a2755eda515a57aa9c295e6ec2ea307328cc | EPSG:7844 | true | snapshot as_of 2026-09-17, registered from accu_projectareas.zip; raw/boundaries/2026-09-17/accu_projectareas.zip; layer ACCU_ProjectAreas; whole cadastral parcels, not CEAs |

Fixture note: `tests/fixtures/` is a 20-row subset of the register and a 5-polygon simplified subset of the boundaries with four synthetic edits (listed in `tests/fixtures/README.md`). Same licences and attribution as the rows above; redistribute_public: true.
