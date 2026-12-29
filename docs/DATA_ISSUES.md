# DATA_ISSUES — defects in data we do not control, and what we've told the publisher

**What belongs here:** a defect in a source we consume — plus the evidence, what
it breaks on our side, and **whether anyone has been told**. One row per defect,
newest first.

**What does NOT belong here:**

| this file | where it goes instead |
|---|---|
| how a source is shaped, its columns, its quirks | `data/DATA.md` |
| our own build work and backlog | `TODO.md` |
| a locked decision + its reasoning | `docs/DECISIONS.md` |
| an audit we ran over our own pipeline | `docs/AUDIT_LEDGER.md` |

⚠️ **The point of the file is the last column.** Findings that never leave the
repo are the standing failure mode: a measured upstream defect can be archived
unsent as a sub-item of a closed parent and go invisible. Status must be one of
**NOT SENT · SENT (date) · ACKNOWLEDGED (date) · FIXED (date) · WONTFIX**, and
"the artifact exists" is **not** sent.

---

| Date found | Source / dataset | Defect | Evidence | What it breaks here | Status |
|------------|------------------|--------|----------|---------------------|--------|
| 2026-12-29 | data.edmonton.ca `bcen-sjmi` "Continuing Care Accommodation Standards Compliance Reporting - Map View" | The map's name, category and description are about continuing care, but the catalogue says it is made from `bqps-zc8y` "Mosquito Application by Helicopter (2019)". | `parent_fxf` in the 2026-12-25 snapshot; name and description also read from the public API 2026-12-29. What the map itself draws was not looked at. The only clear mismatch found by comparing the titles of all 459 maps and charts with their dataset's title and tags. | A dataset's details list the City's maps of it, so the mosquito series ("Mosquito Application by Helicopter") lists this one. We show what the catalogue says. | NOT SENT |
| 2026-12-25 | data.edmonton.ca `wh44-4bkz` "Edmonton Business Census - Neighbourhood Aggregation" | Nearly every row is repeated six times. The copies agree on the business count, but in 56 neighbourhood-years a copy has a blank employee count and in 20 the boundary shape differs. **Low priority** (owner). | All 3,275 rows, read 2026-12-25 through the public API: 548 neighbourhood-years, of which 543 appear 6 times, 3 appear 5 times and 2 once. Found by `open-data-scape-labels`, reproduced here. Its parent `8c4b-u4a4` needs a login, so where the repeats start is unknown. | Nothing: we use catalogue metadata only. Anyone who sums the rows gets about six times too many businesses (311,179 against 52,031 counted once, all years). | NOT SENT |
| 2026-12-24 | data.edmonton.ca, whole catalogue | The portal's Department field isn't public, so nobody outside the City can list datasets by department. The fix is to publish the field. | No department field in the 2,096 assets of the 2026-12-18 snapshot or in the public facets API (both checked 2026-12-25). S40 found the public API returns no datasets for any department. | We can't group, filter or colour by department. `attribution` is not a substitute: 1,397 of 2,096 assets say only "City of Edmonton" and 469 are blank. | NOT SENT |
| 2026-12-24 | data.edmonton.ca `7afh-aawr` "Recreation Facilities_Drop-in Swimming" and `y7pw-4xyu` "Recreation Facilities_Drop-in Swimming Detail" | The titles don't say how the two differ. The first holds lane swimming only; the second holds every aquatic activity except lane swimming. "Detail" reads as a fuller version of the first. | Both descriptions, 2026-12-18 snapshot | Someone who takes one by its title misses the other half. Our search ranks the non-lane dataset first for "lane swimming schedule" (0.4787 against 0.4681, k=4). | NOT SENT |
