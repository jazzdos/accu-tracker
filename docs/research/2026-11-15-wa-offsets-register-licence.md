# WA Offsets Register licence terms

Reading of the licence wording for the WA Offsets Register, layer DWER-078 "Offsets", for the offsets register epic st-64d0 (design `docs/plans/2026-11-15-offsets-register-design.md`, section "Licence"). The design records the licence as stated three ways, none read in full. On 2026-11-15, with Jarrod's approval, four places were read: the WA data catalogue record, the SLIP map service layer description, the data.gov.au copy and the terms pages of the register site. Only web pages and metadata responses were read. No dataset, geodatabase, shapefile, zip or feature query was downloaded. The one file fetched beyond HTML and JSON metadata is the licence agreement itself, a 181 KB PDF that the catalogue links as the licence text; it was read as text outside the repo and holds no register data.

## Summary

- Four statements were found. The WA catalogue record states "Custom (Active Acceptance)". The map service description states "Creative Commons Non-Commercial (Any)". The data.gov.au dataset page displays "Licence Not Specified", while the same copy's metadata (CKAN API and embedded JSON-LD) says `custom_active_acceptance`. The register site copyright page states a separate reuse rule for material on that website.
- The statements conflict. Custom (Active Acceptance) is stricter than a Creative Commons Non-Commercial licence on distribution: it allows internal business, academic or personal use only and requires the Licensor's prior permission for publication of the Information or products derived from it (clause 4). No page says which statement governs. The WA catalogue is the data owner's own record and carries the full agreement text, and the data.gov.au metadata agrees with it.
- The map service description names no deed or version ("Any"). The Creative Commons column in the permissions table rests on the CC BY-NC 4.0 legal code, which the WA catalogue licence list links for the `cc-nc` identifier. That mapping is an assumption.
- `redistribute_public` stays false for the WA offsets row in `data/SOURCES.md`. Nothing read here supports publishing the polygons or derived tables without the Licensor's permission under the Active Acceptance agreement. Only Jarrod changes that value. Superseded on 2026-11-18, see Decision of 2026-11-18.

## Decision of 2026-11-18

On 2026-11-18 Jarrod ruled that the SLIP map service layer's "Creative Commons Non-Commercial (Any)" statement governs the WA Offsets Register (layer DWER-078), read as CC BY-NC 4.0. DWER was not asked. The offsets row in `data/SOURCES.md` now has `redistribute_public` true, following the CEA precedent of 2026-11-14. Only that cell and the Notes changed. This decision supersedes the Summary bullet "`redistribute_public` stays false ..." and the Unresolved items on which statement governs and which Creative Commons licence is meant. The readings above are kept as written.

## WA data catalogue record

- URL read: https://catalogue.data.wa.gov.au/dataset/offsets-register-offsets (title "Offsets Register - Offsets (DWER-078)", publisher Department of Water and Environmental Regulation).
- Date read: 2026-11-15.
- Licence name stated: "Custom (Active Acceptance)". The access line reads "Open ... available for use by everyone".
- The licence record https://catalogue.data.wa.gov.au/dataset/dwer-active-acceptance-licence-agreement says "By accessing or using the data and/or resources, the user agrees to be bound by DWER's Licence Conditions." It shows "Licence not supplied" for itself and attaches the agreement as a PDF (`dwer_datawa-active-acceptance-licence-agreement_2026.pdf`, "DWER Active Acceptance Licence Agreement 2026"). The offsets record page also embeds the agreement text under each resource. No login was needed.
- The agreement is titled "Data Licensing Agreement - Active Acceptance For the use of digital information acquired from DataWA". The Licensor is the Department of Water and Environmental Regulation and the Licensee is "The user of DataWA (data.wa.gov.au)". It has two definitions and ten clauses. The operative wording, from the PDF:
  - Definition of Permitted Use: "use for internal business, academic or personal purposes only and not for any distribution, sale, licence, hire, let or trade to a third party, regardless of charge or not".
  - Clause 1: the Licensor "grants to the Licensee a licence to use the Information".
  - Clause 2: the Licensee "can only use the Information for the Permitted Use" and it "shall not be used for any purpose other than the Permitted Use, or be dispatched to any other user or agent".
  - Clause 3: the Information remains "the property of the Licensor", held in copyright, "non-exclusive and non-transferable".
  - Clause 4: "If Information or products derived from the Information is to be used, either in part or in full, for publication, promotion, external or further display, then Licensor permission must be obtained prior."
  - Clause 5: "All products produced by the Licensee from the use of the Information shall include text acknowledging the Licensor as the source and copyright owner of the Information."
  - Clauses 6 to 9: no liability, indemnity by the Licensee, no warranty of accuracy, and no exemption from the Licensor's permit procedures.
  - Clause 10: the licence covers information that may contain third-party intellectual property, personal or sensitive information, confidential information and similar categories.
- The agreement does not use the words "copy", "commercial" or "derivative work". It names "products derived from the Information" only in clause 4.
- The catalogue page gives a contact for licensing questions: spatial.data@dwer.wa.gov.au.

## SLIP map service layer 58

- URL read: https://public-services.slip.wa.gov.au/public/rest/services/SLIP_Public_Services/Environment/MapServer/58?f=pjson (layer metadata only; no `/query` request, no features).
- Date read: 2026-11-15.
- Licence name stated: "Creative Commons Non-Commercial (Any)". It sits in the `description` field, in a line reading "License: Creative Commons Non-Commercial (Any)", after a description of the register and before the tags and contact (`gisadmin@dwer.wa.gov.au`).
- `copyrightText` is empty. The description contains no link to a deed and no version number.
- Deed: none is linked or stated by the service. The WA catalogue licence list (https://catalogue.data.wa.gov.au/api/3/action/license_list) maps the identifier `cc-nc` to "Creative Commons Attribution Non-Commercial 4.0" at https://creativecommons.org/licenses/by-nc/4.0/. The legal code at https://creativecommons.org/licenses/by-nc/4.0/legalcode.en was read on 2026-11-15 and is used below as the nearest deed. Wording from it: "NonCommercial means not primarily intended for or directed towards commercial advantage or monetary compensation"; the grant is to "reproduce and Share the Licensed Material, in whole or in part, for NonCommercial purposes only"; the database rights grant applies "for NonCommercial purposes only".

## data.gov.au copy

- URL read: https://data.gov.au/data/dataset/offsets-register-offsets (landing page https://data.gov.au/data/dataset/dd691dd5-c26f-44db-b1bf-3e214c1b8ec6), found through https://data.gov.au/data/dataset?q=offsets+register and the CKAN `package_search` API (metadata only). The record is harvested from the "Western Australia Government" source.
- Date read: 2026-11-15.
- Licence name stated: the dataset page shows "License Not Specified" for the dataset and for every resource, and "Licence Not Specified" under Additional Info. The CKAN API (`package_search`, `q=offsets register`) returns `license_id` and `license_title` both `custom_active_acceptance` with no `license_url`, and the page's embedded JSON-LD carries `"schema:license": "custom_active_acceptance"`. So the page display and the metadata disagree, and neither supplies terms text.
- The page footer states that data.gov.au's own content is licensed under CC BY 4.0 "where otherwise noted". That footer covers the portal, not the harvested dataset.

## Register site terms page

- URLs read: http://offsetsregister.wa.gov.au/public/home/ (the site root redirects there), then the footer links http://offsetsregister.wa.gov.au/public/copyright/, http://offsetsregister.wa.gov.au/public/disclaimer/, http://offsetsregister.wa.gov.au/public/privacy/ and http://offsetsregister.wa.gov.au/public/about/. The footer has no Terms or Licence link.
- Date read: 2026-11-15.
- Licence name stated: none. The home page footer says "All contents copyright (c) Government of Western Australia. All rights reserved." The copyright page states a reuse rule for material "on this website": "Material on this website may be reproduced for private, non-commercial or in-house use provided that this site is acknowledged as the source of the material and the material is not altered." It continues: "Otherwise, no material on this site may be reproduced, adapted, broadcast, performed in public or communicated to the public without the consent of the Department of Water and Environmental Regulation." It also allows dealing "in conformity with ... where specific terms of use apply to the material, in conformity with those terms."
- The disclaimer page covers accuracy, third-party views and release from claims. The privacy page covers click-stream data, cookies and personal information. The about page describes the register's purpose. None names the downloadable layer or a data licence. Whether the copyright page applies to the layer data, or only to the site's own pages, is not stated.

## Permissions

Each cell starts with `allowed`, `not allowed` or `not stated`, followed by the clause it rests on. The Creative Commons column assumes the CC BY-NC 4.0 legal code (see the map service section). "Publishing" means making the tables or polygons available outside Jarrod's own use.

| Use | Custom (Active Acceptance) | Creative Commons Non-Commercial (Any) | data.gov.au (not specified) | Register site copyright page |
| --- | --- | --- | --- | --- |
| Keeping a local copy | allowed (clause 1 grant to "use" and the Permitted Use definition, "internal business, academic or personal purposes"; copying is not named) | allowed (BY-NC 4.0 section 2(a)(1), "reproduce and Share ... for NonCommercial purposes only", assuming that deed) | not stated (data.gov.au dataset page and CKAN `license_title`; no terms text) | allowed ("private, non-commercial or in-house use" with acknowledgment and no alteration; applies to material on the website, not shown to cover the layer) |
| Publishing derived tables | not allowed (clause 4, prior Licensor permission for "products derived from the Information" used for "publication"; Permitted Use bars "distribution") | not stated (BY-NC 4.0 section 2(a)(1) allows sharing for NonCommercial purposes only; whether a given publication is NonCommercial is not settled by the text, and no adaptation clause was quoted) | not stated (data.gov.au dataset page and CKAN `license_title`; no terms text) | not allowed (copyright page, "the material is not altered" and "no material ... may be ... adapted ... or communicated to the public without the consent" of the Department) |
| Publishing the polygons | not allowed (clause 2, Information not to be "dispatched to any other user or agent"; clause 4, prior permission for "publication") | not stated (BY-NC 4.0 section 2(a)(1) and the database rights grant allow sharing for NonCommercial purposes only; fact-dependent) | not stated (data.gov.au dataset page and CKAN `license_title`; no terms text) | not allowed (copyright page, "communicated to the public without the consent" of the Department, outside private, non-commercial or in-house use) |
| Commercial use | not stated (Permitted Use allows "internal business" use and bars "sale"; the word commercial does not appear in the agreement) | not allowed (BY-NC 4.0 section 2(a)(1), "for NonCommercial purposes only", and the definition of NonCommercial in section 1) | not stated (data.gov.au dataset page and CKAN `license_title`; no terms text) | not allowed (copyright page, reuse allowed for "private, non-commercial or in-house use"; otherwise consent is required) |

## Unresolved

See Decision of 2026-11-18: the first two items below (which statement governs, which Creative Commons licence) are superseded.

- Which statement governs: the catalogue's Custom (Active Acceptance), the map service description's Creative Commons Non-Commercial (Any), or the register site copyright page. The data owner is the same for all of them. The catalogue record carries the full agreement and the data.gov.au metadata matches it, but no page ranks one above the others.
- Which Creative Commons licence "Non-Commercial (Any)" means. No version or deed is linked, and the variants (with or without ShareAlike or NoDerivatives) differ. CC BY-NC 4.0 was read only as the nearest deed.
- What "Active Acceptance" requires of a user. The licence record says that accessing or using the data binds the user to the agreement. Whether that also requires a recorded acceptance step before downloading, and whether the monthly fetch from the map service counts as accessing the DataWA information, is not stated. The agreement defines Information as data "on the website of DataWA", and the map service sits on a different host.
- Whether a local copy of the layer is within "use" for the Permitted Use. The agreement does not mention copying or storage.
- Whether tables derived from the layer (history, NDVI trends, overlap with ACCU project areas) are "products derived from the Information" under clause 4, and whether a public repository, report or web page counts as "publication, promotion, external or further display".
- Whether an internal business use that earns money counts under Permitted Use. The agreement bars "sale" to a third party but never uses the word commercial.
- Whether the register site copyright page applies to the layer data or only to the site's own pages.
- Why the data.gov.au dataset page displays "Not Specified" while its metadata says `custom_active_acceptance`. Both are the portal's rendering of one harvested record.
- Whether the Licensor would grant permission under clause 4. The catalogue gives spatial.data@dwer.wa.gov.au for licensing questions; no request has been made.
