# DATA_ISSUES — where defects in other people's data are recorded

**No rows here.** Every project's upstream defects are GitHub issues in one
register, `PeterFriedrich/data-issues`, with whether the publisher has been told
as a label: https://github.com/PeterFriedrich/data-issues/issues

- **This project's defects:** filter that list by the label `project:<this repo>`.
- **A private repo's defects, and every data request** (data we want that isn't
  open), are in the private `PeterFriedrich/data-issues-data` instead.

## Reporting a new one

Send it to the `data-issues` session as soon as you find it. Don't create the issue
yourself: the owner approves the text first, because a public issue can't be
recalled. If you can't message that session (a cloud VM, or it isn't running), open
a `TODO.md` item with the same text and tell the owner. A finding that never leaves
the repo is the standing failure mode.

Say:
- the source or dataset, with its id, and the date you found it;
- the defect, and what it breaks here;
- the evidence as `<repo>@<sha>:<path>`, on a pushed commit;
- whether this repo is private. A private repo's name, paths and data never go in
  the public register.

## What stays in this repo

How the project reads around a defect goes in `data/DATA.md`, with a link to the
issue. A number that rests on that workaround may need a row in
`docs/ASSUMPTIONS.md`.

## Old rows and their issues

The table moved to the register on 2026-12-30. Its last version, with the evidence for
each row, is at [`b0b9a46`](https://github.com/PeterFriedrich/edmonton-open-data-landscape/blob/b0b9a4647db21cdbaab6892bee90cda3ac68b890/docs/DATA_ISSUES.md).

| Old row | Dataset | Issue |
|---|---|---|
| 2026-12-30 | `hygp-5fnr` Rental Booking Information: its data can't be read | [#25](https://github.com/PeterFriedrich/data-issues/issues/25) |
| 2026-12-30 | Datasets with no rows | [#26](https://github.com/PeterFriedrich/data-issues/issues/26), which covers nine of the 11 |
| 2026-12-29 | `bcen-sjmi` continuing care map, tied to a mosquito dataset | [#24](https://github.com/PeterFriedrich/data-issues/issues/24) |
| 2026-12-25 | `wh44-4bkz` business census: rows repeated six times | [#21](https://github.com/PeterFriedrich/data-issues/issues/21) |
| 2026-12-24 | Whole catalogue: the Department field isn't public | [#19](https://github.com/PeterFriedrich/data-issues/issues/19) |
| 2026-12-24 | `7afh-aawr` and `y7pw-4xyu` drop-in swimming: unclear titles | [#20](https://github.com/PeterFriedrich/data-issues/issues/20) |

The other two empty datasets, `6d7m-rasa` and `s682-uxi2`, have no issue on purpose: the
City marked them deprecated and names their replacements.
