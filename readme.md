# Danish housing prices: Sjælland and Greater Copenhagen

A Streamlit dashboard of quarterly housing prices: sale price per square metre down to the
municipality (Finans Danmark) and the official price index by area (Statistics Denmark). One set of
filters (area, property type, comparison) applies to every view and is written into the address, so
a link reproduces the page. It is free to run: the figures are free to copy with attribution, and the
page reads files held in this repository, with no network call when it loads.

## Open it

Live and public: <https://danish-housing-prices.streamlit.app> (Streamlit Community Cloud, free).
A push to `main` updates it in place; the host may put it to sleep when nobody visits, and a
visitor can then wake it. The repository is public so that it can be hosted.

To run it on this computer:

```bash
uv run streamlit run app.py --server.address localhost
```

Then open <http://localhost:8501>. The address option keeps it to this computer.

## How the data stay current

A job on the owner's Mac runs every day (cost: nothing; no paid runner). Both publishers release
quarterly, so on most days it asks, hears "nothing new" and stops.

```mermaid
flowchart LR
    A[Ask both publishers<br>what is new] -->|nothing| Z[Stop]
    A -->|new release| B[Download<br>data/bronze]
    B --> C{Checks}
    C -->|fail| X[Notify, publish nothing]
    C -->|pass| D[Shape<br>data/silver, data/gold]
    D --> E{Compare with<br>what is published}
    E -->|rows lost, older,<br>history rewritten| X
    E -->|pass| F[Replace all files<br>or none]
    F --> G[Tests, commit, push:<br>the app updates]
```

| Task | Command |
|:---|:---|
| Refresh by hand | `uv run python pipeline.py` |
| Download again although nothing is new | `uv run python pipeline.py --force` |
| Rebuild from the files already downloaded | `uv run python pipeline.py --offline` |
| Set up the daily job on a Mac | `./scripts/install_schedule.sh` |
| Run the daily job now | `launchctl kickstart gui/$(id -u)/com.kwametutu.housing-refresh` |

The log is `~/Library/Logs/danish_housing_refresh.log`.

What stops a publication: a file that is empty, a web page, missing a column, holding a value that
is not a number or a figure twice; an implausible figure; a newest quarter with under 80% of the
usual figures; prices moving more than 30% in a quarter for the country or many areas; fewer rows,
an older latest quarter, or published figures gone blank; or settled history rewritten (over 5% of
a table, or over 20% of one area's quarters). A new quarter with one table still to come is not an
error: the log says `waiting:` and the next day's run tries again.

| If the log says | Do this |
|:---|:---|
| `failed: refused, ... accept-revisions` | Check the publisher announced a revision or a new index year, then run `uv run python pipeline.py --accept-revisions`, look at `data/gold/revisions.csv`, commit and push |
| `failed: refused, ...` (anything else) | Open the named file at the publisher. If their format changed, change `checks.py` or the shaping code, with a test |
| `failed: URLError` or `HTTPError` | Usually passes by itself; it was already retried. If it persists, the address or the form changed (`extract.py`) |
| `failed: ... offered no file` | Finans Danmark's table server has no data API and its form changed (`extract.py`) |
| `waiting: ...` for more than two weeks | One table has not been released. Look at the publisher's page |
| nothing for two days | `launchctl print gui/$(id -u)/com.kwametutu.housing-refresh` |

After cloning, run `git config core.hooksPath .githooks` so that tests run before each push.

## What the areas include

Municipalities follow Statistics Denmark's
[NUTS classification](https://www.dst.dk/en/Statistik/dokumentation/nomenklaturer/nuts); the full
list for each area is on the dashboard.

| Name on the page | Statistics Denmark areas | Note |
|:---|:---|:---|
| Greater Copenhagen | provinces City of Copenhagen, Copenhagen environs, North Zealand | Bornholm is not included. No combined figure is published, so none is shown. |
| Sjælland | Region Zealand (provinces East Zealand, West and South Zealand) | Includes Lolland, Falster and Møn; not Copenhagen or North Zealand. |
| Capital Region | Region Hovedstaden | Greater Copenhagen as above, plus Bornholm and Christiansø. |

"Greater Copenhagen" has other, wider uses elsewhere; the meaning above is this dashboard's.

## Figures

| Figure | Table | Note |
|:---|:---|:---|
| Sale price per m², DKK, from 1992 | Finans Danmark `BM010` | Realised transaction prices. Latest four quarters preliminary. |
| Homes sold, from 2004 | Finans Danmark `BM020` | |
| Days on market, from 2004 | Finans Danmark `BM030` | A published 0 is treated as missing. |
| 1-year change in the price per m² | our own calculation from `BM010` | Same quarter a year before; missing if either price is. |
| Price index, 2022 = 100, and its change on a year before | Statistics Denmark `EJ56` | Latest four quarters preliminary. |
| Average price per property and the number of sales behind it | Statistics Denmark `EJEN77` | Ordinary free trade only. Preliminary average prices are underestimated, says Statistics Denmark. |

A figure that is not published shows as a dash. A price published as 0 is treated as missing, and
so is an average price of 0 with no sale behind it.

The page uses one name per kind of home. Houses are Finans Danmark's detached and terraced houses
and Statistics Denmark's one-family houses; holiday homes are the latter's weekend cottages. The two
publishers measure differently, so their figures are not set against each other.

### What to know about the square metre prices

From Finans Danmark's
[method note](https://finansdanmark.dk/tal-og-data/boligstatistik/definitioner-og-metode/metodenotat-boligmarkedsstatistikken/)
(in Danish), read 5 December 2026:

- Only open-market sales of properties that were advertised on the internet and have a registry
  record are counted.
- No price per m² is published at postcode or municipality level with fewer than five trades in the
  period.
- Figures are recalculated for a year and are then final.
- Figures before 2004 are indexed back from the first quarter of 2004 and use another definition.
  The chart starts in 2004 unless the reader asks for 1992.

A single address is not covered. The dashboard links to the tax authority's
[public valuations](https://www.vurderingsportalen.dk/se-din-ejendomsvurdering/) instead.

## Lineage

| File | Made by | From |
|:---|:---|:---|
| `data/bronze/ej56.csv`, `ejen77.csv` | `extract.py` | `https://api.statbank.dk/v1/data`, tables `EJ56`, `EJEN77` |
| `data/bronze/nuts_v1_2007_dk.csv` | `extract.py` | NUTS classification download |
| `data/bronze/bm0{1,2,3}0_{1,2,3}.px` | `extract.py` | `https://rkr.statbank.dk/statbank5a`, tables `BM010`, `BM020`, `BM030`, one file per property type; the download time is stripped |
| `data/bronze/manifest.json` | `pipeline.py` | a checksum of each file and when the set was fetched |
| `data/silver/*.csv` (not committed) | `housing.silver`, `market.silver` | one typed table per publisher table |
| `data/gold/fact_housing_prices.csv` | `housing.shape` | `ej56.csv`, `ejen77.csv` |
| `data/gold/fact_square_metre_prices.csv` | `market.shape` | the nine `.px` files |
| `data/gold/dim_area.csv` | `pipeline.build` | the classification file |
| `data/gold/dim_municipality.csv` | `market.dim_areas` | `bm010_1.px`, the classification file |
| `data/gold/revisions.csv` | `checks.compare` | earlier figures changed by the last delivery, old and new |
| `data/gold/sources.json` | `pipeline.py` | the tables' update and release times; moves only on publication |

The municipality table covers All Denmark, the two regions, their six provinces and 46
municipalities. Christiansø, which is not a municipality, is left out.

## Source and licence

### Statistics Denmark

Source: Statistics Denmark, [StatBank.dk/ej56](https://www.statbank.dk/ej56) and
[StatBank.dk/ejen77](https://www.statbank.dk/ejen77). Selection and unit conversion are our own.

From Statistics Denmark's page
[Source references and use of our logo](https://www.dst.dk/en/presse/kildeangivelse), read
5 December 2026:

> All statistics on Statistikbanken.dk and the website dst.dk can be used free of charge
> commercially as well as non-commercially. It is, however, required to indicate the source. This
> corresponds to the license known as Creative Commons, CC 4.0 BY

The same page asks that further processing be stated, and does not allow use of the logo.

### Finans Danmark

Source: Finans Danmark, Boligmarkedsstatistikken, tables `BM010`, `BM020` and `BM030`. Selection,
ranking and the 1-year change are our own; the published values are not altered, except that a 0
standing for no figure is shown as missing.

From Finans Danmark's [disclaimer](https://finansdanmark.dk/en/disclaimer/), read 5 December 2026:

> It is allowed to copy material from the website free of charge - both electronically and in paper
> form - provided that Finance Denmark is expressly stated as source. It is not allowed to change or
> distort the content.

**Open point.** That page names the websites `finansdanmark.dk` and `fida.dk`. The tables are served
from `rkr.statbank.dk`, which it does not name. This project reads the terms as covering them; Finans
Danmark has not confirmed it. `stat@fida.dk` is the statistics contact to ask.
