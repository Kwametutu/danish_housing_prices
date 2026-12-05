# Danish housing prices: Sjælland and Greater Copenhagen

A one-page Streamlit dashboard of quarterly housing prices with two views: sale price per square
metre down to the municipality (Finans Danmark), and the official price index by area (Statistics
Denmark). It is free to run: the figures are free to copy with attribution, and the page reads files
held in this repository, with no network call when it loads.

## Open it

Live and public: <https://danish-housing-prices.streamlit.app> (Streamlit Community Cloud, free).
A push to `main` updates it in place; the host may put it to sleep when nobody visits, and a
visitor can then wake it. The repository is public so that it can be hosted.

To run it on this computer:

```bash
uv run streamlit run app.py --server.address localhost
```

Then open <http://localhost:8501>. The address option keeps it to this computer.

## Refresh the data

Both publishers release quarterly. After a release:

```bash
uv run python fetch_data.py
```

Then run `uv run pytest -q` and commit the changed files under `data/`. The script writes nothing
if the download is incomplete, holds fewer index rows than the files already here, or holds under
99% as many square metre prices. Nothing is scheduled. The Finans Danmark download goes through the
form of its table server, which has no data API, so a change to that site can stop the script.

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

Property types are named as each publisher names them: detached and terraced houses, owner-occupied
flats and holiday homes (Finans Danmark); one-family houses, owner-occupied flats and weekend
cottages (Statistics Denmark). The two publishers measure differently, so their figures are not set
against each other.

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
| `data/bronze/ej56.csv` | `fetch_data.py` | `https://api.statbank.dk/v1/data`, table `EJ56` |
| `data/bronze/ejen77.csv` | `fetch_data.py` | same API, table `EJEN77` |
| `data/bronze/nuts_v1_2007_dk.csv` | `fetch_data.py` | NUTS classification download |
| `data/bronze/bm0{1,2,3}0_{1,2,3}.px` | `fetch_data.py` | `https://rkr.statbank.dk/statbank5a`, tables `BM010`, `BM020`, `BM030`, one file per property type; the download time is stripped |
| `data/gold/fact_housing_prices.csv` | `housing.shape` | `ej56.csv`, `ejen77.csv` |
| `data/gold/dim_area.csv` | `fetch_data.py` | the classification file |
| `data/gold/fact_square_metre_prices.csv` | `market.shape` | the nine `.px` files |
| `data/gold/dim_municipality.csv` | `market.dim_areas` | `bm010_1.px`, the classification file |
| `data/gold/sources.json` | `fetch_data.py` | the tables' update and release times |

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
