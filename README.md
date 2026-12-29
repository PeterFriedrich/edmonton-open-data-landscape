# Edmonton Open Data Landscape

A map of the City of Edmonton's open data catalogue
([data.edmonton.ca](https://data.edmonton.ca)). It shows which datasets are
alike, what groups they form, and where the catalogue is dense or sparse. It is
for technical people looking for a dataset to start a project with, and for
anyone who wants to see what's available.

It works from the catalogue's metadata (titles, descriptions, tags, column
names) and each dataset's row count, not from the data inside it.

**Unofficial.** This project is not affiliated with or endorsed by the City of
Edmonton.

## Status

The map is at <https://peterfriedrich.github.io/edmonton-open-data-landscape/>. The catalogue is
harvested every week, and the history since 2026-10-02 is in `data/snapshots/`.

## What it covers

| Source | Map | Search |
|---|---|---|
| City of Edmonton (data.edmonton.ca) | yes | yes |
| City of Calgary (data.calgary.ca) | no | yes |
| Government of Alberta (open.alberta.ca) | no | yes |
| Federal | only the census tables Edmonton republishes | same |

- **Map:** each dot is a dataset, or a series of the same dataset over several
  years. Dots with similar descriptions tend to sit close together, but a flat
  map has exceptions, so each dataset also has a ranked list of its most similar
  datasets.
- **Search:** a command line and an MCP server, so an AI assistant can shortlist
  datasets before pulling any data. Each source is ranked separately. You run it
  yourself; there is no public server.

Later: for an Edmonton dataset, similar ones from Calgary and the province.

## Run it

Needs Python 3.12.

```bash
python3.12 -m venv .venv
.venv/bin/pip install -r requirements.txt
.venv/bin/python -m src.harvest          # fetch Edmonton's catalogue listing
.venv/bin/python -m src.search "property tax by neighbourhood" --source edmonton
```

The first search takes a few minutes, because it downloads a small embedding
model and indexes the catalogue. Later ones take seconds. For the MCP server:
`.venv/bin/python -m src.mcp_server`.

Tests: `.venv/bin/python -m pytest tests -q`.

## Where things are

| Path | What it holds |
|---|---|
| `src/` | One module per step: harvest, similarity, map layout, search, site build |
| `site/` | The web page |
| `data/snapshots/` | Weekly catalogue listings, without descriptions |
| `data/DATA.md` | Data sources, columns and known quirks |
| `docs/SPEC_landscape.md` | Purpose, questions and method |
| `docs/DECISIONS.md` | What was decided, and why |

## License

The code is under the MIT License (`LICENSE`). It does not cover data taken
from the open-data catalogues, which stays under each publisher's own terms.
Contains information licensed under the
[Open Government Licence – City of Edmonton](https://data.edmonton.ca/stories/s/City-of-Edmonton-Open-Data-Terms-of-Use/msh8-if28/).
Some datasets on the City's portal come from other publishers and carry their
own terms. The website's font, Overpass, is under the SIL Open Font License
(`site/fonts/OFL.txt`).
