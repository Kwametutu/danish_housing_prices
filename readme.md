# Danish housing prices: Sjælland and Greater Copenhagen

A one-page Streamlit dashboard of quarterly housing prices from Statistics Denmark. It is free to
run: the data are open, and the page reads files held in this repository, with no network call when
it loads.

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

Statistics Denmark publishes quarterly. After a release:

```bash
uv run python fetch_data.py
```

Then run `uv run pytest -q` and commit the changed files under `data/`. The script writes nothing
if the download is incomplete or holds fewer rows than the files already here. Nothing is scheduled.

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
| Price index, 2022 = 100, and its change on a year before | `EJ56` | Latest four quarters preliminary. |
| Average price per property and the number of sales behind it | `EJEN77` | Ordinary free trade only. Preliminary average prices are underestimated, says Statistics Denmark. |

Property types: one-family houses, owner-occupied flats, weekend cottages. A figure that is not
published shows as a dash. An average price published as 0 with no sale behind it is treated as
missing. Prices per square metre are not included.

## Lineage

| File | Made by | From |
|:---|:---|:---|
| `data/bronze/ej56.csv` | `fetch_data.py` | `https://api.statbank.dk/v1/data`, table `EJ56` |
| `data/bronze/ejen77.csv` | `fetch_data.py` | same API, table `EJEN77` |
| `data/bronze/nuts_v1_2007_dk.csv` | `fetch_data.py` | NUTS classification download |
| `data/gold/fact_housing_prices.csv` | `housing.shape` | the two StatBank files |
| `data/gold/dim_area.csv` | `fetch_data.py` | the classification file |
| `data/gold/sources.json` | `fetch_data.py` | the tables' update times |

## Source and licence

Source: Statistics Denmark, [StatBank.dk/ej56](https://www.statbank.dk/ej56) and
[StatBank.dk/ejen77](https://www.statbank.dk/ejen77). Selection and unit conversion are our own.

From Statistics Denmark's page
[Source references and use of our logo](https://www.dst.dk/en/presse/kildeangivelse), read
5 December 2026:

> All statistics on Statistikbanken.dk and the website dst.dk can be used free of charge
> commercially as well as non-commercially. It is, however, required to indicate the source. This
> corresponds to the license known as Creative Commons, CC 4.0 BY

The same page asks that further processing be stated, and does not allow use of the logo.
