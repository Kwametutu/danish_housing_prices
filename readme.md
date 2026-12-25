# A multidimensional data-based outlook on Danish municipalities (SEE)

A free dashboard that sets Denmark's 98 municipalities side by side on three sides, the triple bottom
line: **S**ocial, **E**nvironmental and **E**conomic, with the trend of each measure where the figures
allow. Home prices, costs and a buying guide are part of the economic side. It reads official and
industry figures held in this repository, refreshes them by itself and makes no data call when a page loads.

Live and public: <https://see-danish-municipalities.streamlit.app> (Streamlit Community Cloud, free).
A push to `main` updates it in place; the host may put it to sleep when nobody visits, and a
visitor can then wake it. The app is public whether or not the repository is: after changing the
repository's visibility, check under the app's Sharing settings that the app is still public.
After a push the app drops and re-imports its own modules once, under the lock in `reloads.py`, so
first visitors arriving together cannot remove a module another visit is importing. `reloads.py` is
the one module that is not replaced in place: a change to it takes a reboot of the app.

## What it answers

The menu has five sections, in the order a buyer asks.

| Section | Page | Question |
|:---|:---|:---|
| Prices | Home prices | What do homes sell for, which postcodes cost more, and how many are sold? |
| Prices | Rates and economy | What are interest rates and inflation now, and have prices increased in real terms? |
| Areas | Find an area | Which municipalities fit my budget, commute, safety, nature and flood limits? |
| Areas | Area profile | What is a municipality like, how has it changed, and how far is day care and school? |
| Areas | Home types | What kinds of home are there, how has the mix changed since 2010, and how many are holiday homes? |
| Areas | Climate and nature | Could it flood, what has the weather been since 1992, and what climate lies ahead? |
| Areas | Getting around | Which trains, metro and light rail serve a municipality, and where can I change? |
| Environment | Sustainable Development Goals | How does a municipality score on the UN Sustainable Development Goals that can be measured, and what is left out? |
| Environment | Waste and recycling (experimental) | How much household waste does each kind of municipality produce, and how much is recycled? |
| Costs | Affordability | What would a home cost a month, and how much cash is needed on the day? |
| Costs | Taxes | What are the tax rates, how have they changed, and what would I pay on this home? |
| Buying guide | Before you buy | What must I get from the seller, sort out and check before I sign? |
| Buying guide | Sources | Where does each figure come from, and how fresh is it? |

Every chart drawn with `theme.plot` has its figures as a table and a description for a screen reader, made from the figure itself; a chart with a better table of its own passes `table=False`. Blue is the chosen area and orange the compared one (a test keeps other series off orange); a series that is neither takes violet or green.

The sections and their pages are listed in `views.SECTIONS`; a renamed page goes into
`views.EARLIER`, so links already shared keep working.

Choices are written into the address, so a link reproduces the page. The reader's income is never
put in the address.

## Run it on this computer

```bash
uv run streamlit run app.py --server.address localhost
```

Then open <http://localhost:8501>. The address option keeps it to this computer.

```bash
uv run --group builders pytest -q
```

The `builders` group (shapely and openpyxl, pinned in `uv.lock`, not in the app's own dependencies) is what the 54 tests of
the build scripts in `tests/test_builders.py` need. Without it a developer's run skips them; the refresh job and the push
hook set `HOUSING_REQUIRE_BUILDER_DEPS=1`, under which a missing package fails the suite instead of skipping, so the
full 841 run (17 Dec 2026) wherever the tests gate publishing.

After cloning, run `git config core.hooksPath .githooks` so that tests run before each push. The hook first holds every
changed file under `data/reference` and `data/geo` (the nature maps, `environment.csv` and the rebuilt tables, whoever
committed them) against `origin/main` with `uv run python reference_jobs.py --hold-committed`: a vanished map, a lost
column, a table on another scale or a share above 100 stops the push. A change that is meant (a smaller table, a typical
figure that moved) is pushed with `HOUSING_ACCEPT_REFERENCE=1 git push`; a table on another scale is never accepted.

## How the data stay current

A job on the owner's Mac runs at 08:20, 12:20 and 18:20 (cost: nothing; no paid runner). It asks
each publisher when each table last changed, and downloads only what moved.

```mermaid
flowchart LR
    A[Ask when each table<br>last changed] -->|nothing moved| Z[Stop]
    A -->|something moved| B[Download those files<br>data/bronze]
    B --> C{Is each answer<br>complete and readable?}
    C -->|no| X[Notify, publish nothing]
    C -->|yes| D[Shape<br>data/silver, data/gold]
    D --> E{Compare with<br>what is published}
    E -->|lost, older,<br>rewritten| X
    E -->|pass| F[Replace all files<br>or none]
    F --> G[Tests, commit, push:<br>the app updates]
```

| Task | Command |
|:---|:---|
| Refresh by hand | `uv run python pipeline.py` |
| Download everything again | `uv run python pipeline.py --force` |
| Rebuild from the files already downloaded | `uv run python pipeline.py --offline` |
| Publish a revision you have checked | `uv run python pipeline.py --accept-<key>` for the one guard that refused (below); `--accept-revisions` accepts every guard at once |
| Check that the refresh is alive and nothing has gone quiet | `uv run python scripts/health_check.py` (exit 1 and the cause when not) |
| Set up the scheduled job on a Mac | `./scripts/install_schedule.sh` |
| Run the scheduled job now | `launchctl kickstart gui/$(id -u)/com.kwametutu.housing-refresh` |

The log is `~/Library/Logs/danish_housing_refresh.log`. Each run writes its start, the rows of every
table it built, its end and its duration in seconds; the job adds the duration of the tests. After a
push the job checks with `git ls-remote` that `origin/main` is the commit it pushed, which the host
redeploys from. The live page runs in JavaScript, so a script cannot read its data date: after a
publication that matters, open the app and read the dates on the Sources page by eye.

### What a person can accept

A refusal names the key that accepts it. Each key switches off its own guard only, so accepting one
kind of change never waives another (`--accept-revisions` is all of them).

| Key | Accepts |
|:---|:---|
| `--accept-trimmed-history` | Published yearly figures that have left the history. They are then listed in `data/gold/revisions.csv` with an empty new value |
| `--accept-older-release` | A publisher, or a reference table, showing an older release than the one published |
| `--accept-lost-categories` | A category that a question asking for all of them no longer gets |
| `--accept-rewritten-figures` | Settled figures that are not prices having been rewritten (taxes, home counts, area figures, a measure's history) |
| `--accept-rewritten-prices` | Prices having moved more than the guards allow, or settled prices having been rewritten |
| `--accept-reference-rebuild` | A rebuilt distance or climate table that is smaller, has lost a postcode or area, or whose typical figure moved outside 0.65 to 1.5 times (distances) or 0.7 to 1.4 times (climate). A table whose typical figure is under 0.4 or over 2.5 times the published (distances), under 0.25 or over 4 times (climate), or that has under 60% of the published rows, is never accepted: its unit or source is wrong |

Figures that are removed, not only changed, are in `revisions.csv` with the new value empty.

### Rolling back a data commit

The job commits as `data: new release from the publishers` (or `data: downloads kept while a quarter
is completed`). If a published figure turns out to be wrong, `git revert <commit>` in the main
checkout, run the tests and push: the app returns to the earlier gold files. The job's checkout then
holds the release dates of the reverted state, so its next run is expected to ask the publishers
again and publish the same delivery again; fix the cause first (the guard, or `--accept-...`), or revert
again. Not yet tried on this repository.

### The history tables

Each table in `data/bronze/history_*.csv` is asked from the first period, anchored at
`context.HISTORY_FIRST` (2016; 2018 for the measures that need two earlier years or start later), so that no year slides out. The last year
of the population history is read from the table, so nothing is bumped by hand. When a publisher does
trim a window, the refusal names the figures and `--accept-trimmed-history` publishes the rest.

### Births, deaths, fertility and young people outside work and school

`vital.py` works these out from BEV107 (births), FOD207 (deaths by single year of age), FOD407 (total
fertility rate), NEET4 (people aged 16 to 29 who are neither employed nor in education) and the
population by age (FOLK1A). Every figure pools three years (the year and the two before it), so a small
municipality's few cases do not swing it, and the headline is the newest year of the same series as the
history. Deaths are adjusted for age by direct standardisation: each ten-year band's death rate is
weighted by Denmark's residents of that band in the newest year, the same standard for every year. The
answers are asked without the sexes apart because a year-by-year question with them is over the API's
limit of a million cells. Life expectancy (HISBK) is pooled over five years and its history is named by
the last year of each window.

### Work, gender, benefits, wealth, children and immigrants

`social.py` adds nine measures that Statistics Denmark states for every municipality: the employment rate
(RAS200), the gap between men's and women's employment (RAS200) and income (INDKP106, by sex), women among
the councillors elected (LIGEDI2, at the elections of 2017, 2021 and 2025), adults on cash benefits (KY044,
per 1,000 aged 17-64), residents in debt and the typical net wealth (LABY14, LABY11), children and young people
with support (BU43) and immigrants (INDOPH1). The same function gives the newest figure and the yearly history.
The two gaps are taken without their sign, so that parity is zero whichever sex is ahead. Cash benefits, debt
and the employment gaps enter the SDG index (goals 1, 5 and 8); typical wealth, support for children and the
share of immigrants are shown and left out of it, with the reason on the page. Municipal tables that are
published only for groups of municipalities (energy and emissions, voluntary work, business demography, the
share of renters, educational attainment) were checked on 18 December 2026 and are not used.

**Data note.** Kerteminde's average disposable income for men rose 80% in 2025 (to 496,318 DKK from about
276,000), and its all-resident average 37% where no other municipality rose more than 9%. The figure is the
publisher's; it makes Kerteminde's income gap 51% and its income score for 2025 unusual. It is shown as
published.

## Progress towards 2030

`sdg_progress.py` gives each scored measure with a yearly history, and each goal with at least two such
measures, one of four arrows (`fact_sdg_progress.csv`): on track, moderately improving, stagnating or
decreasing. It is the four-arrow rule of the Sustainable Development Report 2024 (annex, printed pp. 74-75):
the gain per year since the first year of the history is compared with the gain per year that would reach a
score of 100 by 2030, with 50% of it as the line between "stagnating" and "moderately improving". Three
departures were accepted by the owner on 18 December 2026: the history starts in 2016 (2018 for the measures
pooled over three years), not 2015; the best level is the index's own (the five best municipalities or a WHO
limit), not the report's green threshold; and every year is scored on today's bounds. A goal's arrow is the
rounded mean of its measures' arrows (our rule; the report does not say). The arrows are drawn as coloured
discs (`sdg_view.arrow_svg`) with the word beside them. Counting every year instead of the first and the
last changes 21% of the arrows, 96% of those by one step (`sdg_progress.by_slope`, held by a test).

## What stops a publication

- A file that is empty, a web page, or missing a column.
- A value that is not a number, a figure given twice, or an implausible figure.
- An answer with anything missing: a code or period that was asked for, a category it used to hold,
  or a gap in the grid. A total made from part of its parts looks like a real, smaller figure.
- A release older than the one published.
- Published figures gone missing, fewer rows or an older latest period.
- History rewritten: price history beyond small revisions, any change to a tax rate already set,
  a national rate or inflation series that moved, or a measure whose typical value jumped.
- A newest price quarter with under 80% of the usual figures, or prices moving more than 30% in a
  quarter for the country or many areas.

A new price quarter with one table still to come is not an error: the log says `waiting:` and the
next run tries again. Every figure that did change is listed, old and new, in
`data/gold/revisions.csv`.

### When something is wrong

| If the log says | Do this |
|:---|:---|
| `failed: refused, ... history rewritten`, `... months have changed`, `... times what is published` | Check that the publisher announced a revision, run with the key the message names (`--accept-rewritten-figures` or `--accept-rewritten-prices`), read `data/gold/revisions.csv`, commit and push |
| `failed: refused, ... published yearly figures are now missing` | The window of a history table moved on. Run with `--accept-trimmed-history`; the removed figures are in `revisions.csv` |
| `failed: refused, fact_postcode_distances.csv ...` or `fact_climate_outlook.csv ...` | A reference table that was rebuilt is smaller, older or on another scale than the published one. Look at the message: repair the build, or if the change is meant run with `--accept-reference-rebuild` (smaller, moved) or `--accept-older-release` (older) |
| `failed: refused, ... rows missing`, `... missing ...`, `... no longer holds ...` | The publisher sent part of a table or changed its codes. Wait one run; if it persists, open the table at the publisher and adjust `context.py`, with a test |
| `failed: refused, ... older release` | The publisher's server is behind. It normally clears by itself |
| `failed: refused, ... missing areas ['084', '085']` | From 2027 Region Hovedstaden and Region Sjælland become Region Østdanmark (086). Add it in `housing.py` and retire the two old codes |
| `failed: URLError` or `HTTPError` | Usually passes by itself; it was already retried. If it persists, the address changed (`extract.py`) |
| `warning: Energinet did not answer` | It limits how often it may be asked. The refresh goes on and keeps the solar and wind figures it has |
| `warning: Energinet shows an older month` | It has taken back its newest month. The refresh goes on and keeps the month it holds |
| `failed: could not reach GitHub` | The network was down for all three tries; the next run catches up |
| `failed: ... offered no file` | Finans Danmark's table server has no data API and its form changed (`extract.py`) |
| `stale: X has released nothing for N days` | Look at the publisher's page. A yearly table may have been replaced by a new table number |
| nothing for two days | `launchctl print gui/$(id -u)/com.kwametutu.housing-refresh`. The second job (`com.kwametutu.housing-health`, daily at 10:05, `scripts/health_check.py`) notifies once a day for each cause: the last good run is over two days old, a source is overdue, a manual source is older than its rhythm, or the rules in `rules.py` no longer cover the year |
| `waiting: ... nothing published yet` | A new quarter has begun but one table is still to come. What was downloaded is kept, so the next run fetches nothing until the publisher releases the rest |
| The notification says the tests ran out of time | The job allows 1500 s for the suite and logs `tests: exit N after S s`; the health check notifies once S passes 900 s |

## Reference rebuilds

Five sources are built from open data that no publisher delivers as a table. They are rebuilt by the
same scheduled job as the statistical tables (`scripts/refresh_job.sh`, 08:20, 12:20 and 18:20): after
`pipeline.py` it calls `reference_jobs.py --run`, which builds the first source that is due, one per
call, and the job then tests, commits and pushes it as one commit. No GitHub Actions minute is used.

| Source | Builder | How often it changes | Cheap way to ask | Rebuilt when |
|:---|:---|:---|:---|:---|
| OpenStreetMap extract of Denmark (distances) | `scripts/build_distances.py`, about 500 MB (499,580,383 bytes on 16 Dec 2026) | Continuously; Geofabrik cuts a file every night | `denmark-updates/state.txt` at Geofabrik, a few lines with the timestamp of the newest file | The held extract is 335 days old. A newer extract alone is no reason: the map moves by the minute |
| Overture Maps places (day care) | `scripts/fetch_overture.py --release R` | A release every four weeks (21 Oct, 18 Nov and 16 Dec 2026) | `latest` in `stac.overturemaps.org/catalog.json` | Together with the OpenStreetMap extract, always with the newest release; the table is committed because old releases are not kept for ever (retention not checked) |
| DMI Climate Atlas | `scripts/build_outlook.py` | A new version about once a year | The newest Zenodo record of the atlas (`/api/records/17491764/versions/latest`, answered on 16 Dec 2026; Zenodo refused a request that carried curl's default User-Agent with a 403 and answered one a few seconds later that carried the job's own, so the job names itself in `reference_jobs.AGENT`; any refusal is still treated as "could not ask") | A newer version is found, or the held one is 380 days old (the same version is read again, which renews its date). If Zenodo cannot be asked the job says so and the rebuild waits for you |
| OpenStreetMap railway network | `scripts/build_transport.py` (Overpass) | A few times a year, when a line opens | None: a change count would use as much of the service as the build | The held map is 80 days old |
| OpenStreetMap forest, heath, lakes, beaches | `scripts/build_green.py` (Overpass, restartable) | Slowly | None | The held map is 335 days old |

A checkout that lacks a builder skips that source (`absent` in the log) and starts building it on the first
run after it arrives. Both Overpass builders refuse a cut or timed-out answer and save nothing.

```mermaid
flowchart TD
    A[Run: after the statistical tables] --> B{Anything due?<br>cadence or newer release}
    B -->|no| Z[Nothing changes]
    B -->|yes| C{Backing off after a failure,<br>or waiting for you?}
    C -->|yes| Z
    C -->|no| D[Build with a time limit<br>downloads kept in the cache]
    D --> E{Every file held against<br>the published one}
    E -->|vanished, a lost column,<br>under 60%, older| X[Put every file back<br>failed: tried again after 3 days]
    E -->|fewer rows| Y[Put every file back<br>needs you]
    E -->|pass| F[pipeline.py --offline:<br>the gold tables' own guards]
    F -->|refused| X
    F -->|pass| G[Tests, one commit, push,<br>check origin holds it]
    G -->|fail| X
    G -->|pass| H[Date stamp moves with the files]
```

What a rebuild is held to (`reference_jobs.hold`, then `reference.py`): every published file is still there;
no column lost; a table of at least 60% of the published rows (a table under that is broken and no key accepts
it); fewer rows than published, or a map file under 90% of the published one, waits for you; the date it
carries is not older than the published one. The figures of the forest, heath, lake and beach table are held too (the number of municipalities with a
figure above zero, the typical figure, no share above 100), so an empty tile cannot become "0% forest".
A failed or refused rebuild puts every file under `data` back,
byte for byte, so that all files are published or none, and the date stamp moves only with them. A checkout that
holds uncommitted work under `data` is never built in. A step that runs out of time is killed with its
children.

What you do, by the log line (`~/Library/Logs/danish_housing_refresh.log`) and the notification:

| Line | Meaning and action |
|:---|:---|
| `distances: current: up to date (OpenStreetMap extract of ..., Overture release ...)` | Nothing due. The line is also the weekly look at the publishers |
| `rebuilt: X; ready to test and publish` then `reference rebuild pushed` | Done. Open the live page and read the map date |
| `failed: X was not published, the published data are unchanged: ...` | The cause is the end of the line. The source is tried again after 3 days (`Unit.retry`); `reference_jobs.py --run --here --only X --force` tries at once |
| `needs you: ... fewer than ... If that is meant, run again by hand with --accept-reference-rebuild` | The rebuild is smaller or moved far. Look at it: `uv run python reference_jobs.py --run --here --only X --force --accept-reference-rebuild`, then `pipeline.py --offline` is already done; run the tests, commit and push. Until a newer release appears the job does not build it again |
| `warning: Finans Danmark did not offer BM0xx (...)` | The publisher's form gave no file or refused (HTTP 429) for one table, as BM021 did on 17 December 2026. The run goes on: that table keeps its published date, its files are not asked for again, and it is asked at the next run. If it stays silent the health check reports it as late after 130 days |
| `X: ... could not ask the publisher (...)` | The weekly question failed; the cadence still applies. After 120 days the health check says so |
| `failed: ... only N GB free` | Free disk space; the 500 MB extract is deleted after a successful build and leftovers go after 14 days |

By hand, in a checkout of your own (never in `.worktrees/refresh_job`, the job's):
`uv run python reference_jobs.py` prints what is due and why and changes nothing;
`uv run python reference_jobs.py --run --here [--only distances] [--force]` builds one source; state of the
rebuilds is `~/Library/Application Support/danish_housing/reference_state.json`, downloads are in
`~/Library/Caches/danish_housing`.

Monthly cost (16 Dec 2026): GitHub Actions 0 minutes (`tests.yml` runs only for pull requests and by hand;
the job runs on this Mac). Network: three small questions a week (the Geofabrik state file, Overture's
catalogue, Zenodo's record). Builds: distances once a year (a 500 MB download, deleted afterwards), the atlas once
a year (a spreadsheet; size not measured), the railway map four times a year and the forest map once a year (Overpass
queries; run time not yet measured, limits 3600 s and 7200 s). Disk: nothing kept beyond the files in the
repository; downloads go from the cache after success. Money: none. The lock of the job is held while a
rebuild runs, so a statistical release arriving during one is picked up by the next slot.

The audit of 16 December 2026 that led to this, with what each finding found and what is still open, is `docs/pipeline_audit.md`. The three open follow-ups that matter most: a manifest and hold for `data/geo` (outlines and nature maps), a hold for `environment.csv` (its source file and the health check now exist, see Upkeep once a year), and a fixture test for each builder script.

## Upkeep once a year

| What | How |
|:---|:---|
| Tax rates, fees and buying rules | Check each source listed in `rules.py`, change the figures, `CHECKED` and `LAST_YEAR`. The page warns once `LAST_YEAR` has passed |
| The sources refreshed by hand | Rebuilt by the same scheduled job when due, except the map layers (next rows); see Reference rebuilds below. `scripts/health_check.py` notifies when one is older than `checks.MANUAL` allows, or when a rebuild failed or waits for you |
| Population projection | It gets a new table number each year: change `FRKM126` in `context.py`, `checks.py` |
| Nature, air and flood figures (the map layers) | By hand, once a year; `scripts/health_check.py` notifies when the date in `environment_source.json` is older than 460 days. Two scripts, run in this order, each in a fresh folder so no old download is reused: `uv run --with geopandas --with pyogrio python scripts/build_environment.py /tmp/env_a` (`natura`, `preserved`, `sea_flood`, `pm25`, `bathing`), then `uv run --with geopandas --with pyogrio python scripts/build_sdg_inputs.py /tmp/env_b` (`protected_nature`, `no2`, `pm10`, `n_deposition`; it first recomputes `pm25` and stops unless it matches). Then `uv run python pipeline.py --offline`, test, commit. Run both: the date in the source file is that of the oldest layer, so a layer left out keeps the check late. Not automatic: the scripts need geopandas and pyogrio (the scheduled job's units use at most shapely), read about 100 map layers and flood files from the publishers' servers, and the layer names carry their year, so a new release has to be found by a person before a rebuild would read it; the run time was not measured. Each layer is named by its year in the script (`PM25_LAYER`, `GRIDS`, `DEPOSITION`, `FLOOD`): at a new release change the year there first, and the vintage in the file follows from the name |
| Source file of the map layers | `data/reference/environment_source.json` is written by both scripts: per layer the build date, vintage, publisher, licence, layer and script. Nothing in it is typed |
| Climate TRACE emissions | By hand, once a year, when a new full year is out: change `emissions.TRACE.years`, run `uv run python scripts/build_climate_trace.py` and `uv run python pipeline.py --offline`, compare with the published figures (Climate TRACE revises earlier years with each release), test, commit. `scripts/health_check.py` notifies when the date retrieved is older than a year |
| Municipal borders | Only if they change: `uv run --with geopandas python scripts/build_map.py /tmp/env` |
| DMI's Climate Atlas | Automatic (Reference rebuilds). By hand only when Zenodo cannot be asked: download the "All-indicators" spreadsheet from [Zenodo](https://doi.org/10.5281/zenodo.17491764), keep its file name (the version is read from it), run `uv run --no-project --with openpyxl python -I scripts/build_outlook.py SPREADSHEET` and `uv run python pipeline.py --offline` (add `--accept-reference-rebuild` if its message says the typical figures moved), test, commit. The page reads the version and date from `outlook_source.json`; nothing is typed in `climate.py` |
| Distances to day care and school | Automatic (Reference rebuilds). The page shows the map date, so a missed rebuild is visible there |

## Adding to it

- **A measure from Statistics Denmark:** add the question to `context.QUERIES`, a line to
  `context.INDICATORS`, its calculation in `context.area_indicators`, and the table's rhythm to
  `checks.RHYTHM`. The profile, the Sources page, the checks and the refresh pick it up; add it to
  `finder.MEASURES` to rank by it, and to `area_profile.AUDIENCES` for the buyers it matters to.
- **A trend for it, or the reason for none:** a measure without a history goes into `history.NO_HISTORY` with its reason (a test fails until it is in one or the other). Add the table to `context.HISTORY_WHEN` (asked from the first period, so no
  year slides out), its calculation to `history.measures`, and a note to `trends.panel` if its
  headline is an average over years. The population year needs no bump: it is read from the table.
- **An area:** add its province to `housing.PROVINCES`, run the pipeline with `--force`, then
  `scripts/build_map.py` and `scripts/build_environment.py`.

## Phones and tablets

The pages are drawn for a phone first. `tests/test_devices.py` holds the rules as checks on the style sheet and the
table function, each with a planted fault; `scripts/device_audit.py` measures the running app in a browser at 320, 360,
390, 430, 768, 820, 1024 and 1180 px (the audit of 17 Dec 2026 found the faults those tests now guard).

- **The screen is read from the browser's User-Agent** (`device.py`): an iPhone, or an Android phone ("Mobile"), is a
  phone and gets a map 340 px wide; an iPad that names itself so, or an Android tablet, gets 640 px; the rest 700 px.
  An iPad that presents itself as a Mac is drawn as a computer, which fits at 768 px and wider.
- **A table on a phone does not scroll sideways.** `theme.table` draws the row's name and up to four columns of figures
  as an HTML table whose headings and rows wrap, and puts the other columns under "More columns", each set repeating
  the name. A phone cannot sort that table, so the captions say how it is ordered (`theme.hint` takes the computer's
  sentence and the phone's); the chosen area stays shaded. A page that draws a table calls `theme.table`; a bare
  `st.dataframe` needs its own `device.phone()` branch, which a test enforces. On a tablet and a computer the table is
  the sortable grid, with the row's name pinned when a wide one scrolls inside its own box.
- **Every control is 44 px or more** on a phone or tablet (buttons, pills, the select boxes, radio options, check
  boxes, expander headings, number steppers, the handle of a slider by 16 px of invisible padding, and the small help
  marks by padding that takes no room).
- **The menu has one column per section** (`views.SECTIONS`); on a phone the five sections stand three above two.
- **Charts keep their text at 12 px or more** and leave room for the label at the end of a bar.

## Places and municipalities

Many places lie in one municipality, so the Area list also holds every postcode, parish and town
(`dim_place.csv`, built by `places.py`). Typing Brønshøj lists "Brønshøj (parish) → Copenhagen" and
"2700 Brønshøj (postcode) → Copenhagen"; choosing one opens the municipality it lies in. The lists are
the value lists of Statistics Denmark's POSTNR2 (postcode by municipality), SOGN1 (parishes, each named with
its municipality) and BY1 (localities, whose number starts with the municipality's), kept in bronze as
`postnr2_values.json`, `sogn1_values.json` and `by1_values.json`. A postcode that crosses a border is listed
under a municipality only if that holds at least 10% of the postcode's residents or 5% of its own (the rule of
`dim_postcode`); a parish that crosses one is listed under the first municipality its entry names. Not in the
lists: city districts that are neither a postcode, parish nor town (Nørrebro, Østerbro, Vesterbro), which the
municipalities publish themselves.

## Parish by parish

The area profile ends with the municipality's parishes (`parishes.py`, `dim_parish.csv`, `fact_parish.csv`):
residents, average age, share in work, share with higher education and jobs per 100 residents in work, from
2016, out of Statistics Denmark's SOGN1, KMGALDER, KMSTA005, KMST007A and KMSTA009. The municipality and
Denmark beside them are added up from the same parish counts, so all three are measured alike; they can
differ a little from the municipality figures higher on the page, which come from other tables and age
groups. A share or average with fewer than 300 residents behind it is not shown (`MIN_BASE`): every parish
has figures, but in a small one they jump from year to year on a handful of people. A parish across a
municipal border counts in the first municipality its entry names.

## Languages

The page is in English and Danish; the EN | DA switch in the header chooses, and `?lang=da` in
a link opens it in Danish. The address always holds the English names of the page, area and
property type, so a link opens the same page in either language. `i18n.py` holds the machinery and
`locales/da.json` the Danish, keyed by the English text.

- **A new text:** write it as `t("English text")`, with a named place for every figure
  (`t("{count} municipalities", count=n)`, never an f-string), or `mark("English text")` where it is
  stored and translated later. Add its Danish to `locales/da.json`. `tests/test_i18n.py` fails on a
  text without Danish, a Danish text no code uses, places that differ, and English or English
  decimals left on any page drawn in Danish. Plurals get one text for each form.
- **Figures and dates:** use `i18n.number`, `i18n.day`, `i18n.quarter` and `i18n.period`; a chart
  drawn through `theme.plot` takes Danish separators by itself. A word with two Danish meanings
  takes a context (`t("Flats", "type")`, key `type::Flats`).
- **A new language:** add it to `i18n.LANGUAGES` and add `locales/<code>.json`; the tests then
  check it like Danish once they are pointed at it.
- **Review:** the Danish was written without a native speaker. `locales/review_list.md` lists the
  eighty strings to check first (headline claims, tax and law, money and risk), with what was looked
  up in Den Danske Ordbog and what is a judgement call. Three things stay as they are in Danish:
  numbers in the tax table's columns and on sliders (Streamlit formats them in English), month
  names on chart axes (Plotly has no Danish names loaded), and the licence terms quoted from
  Finans Danmark's and Statistics Denmark's English pages.

## What the areas include

Municipalities follow Statistics Denmark's
[NUTS classification](https://www.dst.dk/en/Statistik/dokumentation/nomenklaturer/nuts).

| Group on the page | Provinces |
|:---|:---|
| Greater Copenhagen | City of Copenhagen, Copenhagen environs, North Zealand |
| Bornholm | Bornholm |
| Zealand | East Zealand, West and South Zealand (with Lolland, Falster and Møn) |
| Funen | Funen (with Langeland and Ærø) |
| South Jutland | South Jutland (with Fanø) |
| East Jutland | East Jutland (with Samsø) |
| West Jutland | West Jutland |
| North Jutland | North Jutland (with Læsø and Mors) |

Christiansø, which is not a municipality, is left out.

## Figures

The Sources page lists every measure with its table and period; `data/gold/dim_indicator.csv` holds
what each means. A figure that is not published shows as a dash, never as 0.

The price per m² (Finans Danmark) counts open-market sales that were advertised online; none is
published for fewer than five trades, and the latest four quarters are preliminary
([method note](https://finansdanmark.dk/tal-og-data/boligstatistik/definitioner-og-metode/metodenotat-boligmarkedsstatistikken/),
in Danish). It is not set against Statistics Denmark's price index, which measures differently.

The average value of a house and of a flat in a block of flats (`EJDFOE1`, the publisher's category B, Danish "Ejerlejligheder", yearly, 2004 on, asked from 2016 for the
trend) is Statistics Denmark's estimate, not a price paid. It applies the average ratio of sale price to official
valuation, within an area and property type, to the official valuation of every property that has not sold
([documentation](https://dst.dk/en/Statistik/dokumentation/documentationofstatistics/market-value-for-households-real-estate)).
The table groups properties by the municipality where the **owner lives**, so a house owned by someone living in
another municipality counts there, and the figures are for the previous year (2025 in December 2026). It
answers "what is a typical house worth here"; for what homes sell for, the price per m² above remains the
measure. The table has no sold prices by single municipality and none by postcode. From 2023 Statistics Denmark
uses the new public property valuations and notes a small break in the series that year (Danish documentation,
"Husholdningernes formue i fast ejendom", accuracy page, "Anden usikkerhed"), so the change from 2022 to
2023 and after is partly a change of basis.

The sea-flood share is the part of a municipality's land inside the state's **draft** hazard map for
a once-in-100-years storm surge with the sea level of 2150 under high emissions, existing dikes
included. It says nothing about rain, rivers or groundwater.

### Left out, and why

| What | Why |
|:---|:---|
| Household waste and recycling by single municipality (`LABY24`, `LABY25`) | Fails the stability test (see "SDG index and waste" below): in 2023, thirteen of 98 municipalities moved more than 25% in a year, the largest by 204% (run of 17 December 2026). Only the country and the five municipality groups are shown |
| The national biodiversity map | The catalogue states no licence, but Miljøstyrelsen's MiljøGIS page lists it under CC BY 4.0 (read by the proposal session, 16 December 2026): the licence is to be re-checked before it is shown |
| Noise maps | The licence is CC BY 4.0 (MiljøGIS page, read 16 December 2026), but the 2022 mapping covers only 17 areas, so there is nothing to compare across municipalities; the page links to the official map |
| A score for goal 13 in the SDG index | The emissions of each municipality are shown on its profile but not scored: KL changed its method for 2022, and the two sources disagree widely for many municipalities |
| Water abstraction or discharge per resident, contaminated land, energy labels | Water figures record where wells and plants are, not what residents use; no open register of contaminated land or file of energy labels was found |
| Drinking water analyses (GEUS) | The terms forbid republishing |
| Rain-flood depth | Too large for this app, and no licence found for the layer tested |
| Anything about one address | Free official tools do it better; the checklist links to them |

### Candidates, not built

- Kystdirektoratet's table of expected flood and erosion damage by municipality (national measurement
  point 13.1.1 in Statistics Denmark's and the 2030 panel's SDG report): a lead for goal 13, whose
  publisher's terms and download have not been checked.
- Drinking-water protection status (`status_bnbo`, Danmarks Miljøportal, CC0 1.0): a policy measure,
  not an outcome, and the meaning of its attribute has not been read.

## SDG index and waste

`sdg.py` makes the SDG index for the municipalities from the figures in `fact_area_indicators.csv`;
`pipeline.py` writes `dim_sdg_indicator.csv` (every candidate measure, whether it is used, and its
two bounds with the rule that set them) and `fact_sdg_scores.csv` (each measure's score, each goal's
and the index, with the number of measures and goals behind it). `sdg.check` refuses a delivery
whose scores break any rule below, and the tests plant a fault for each rule to watch it fail.

Method: SDSN and Bertelsmann Stiftung, *Sustainable Development Report 2025* (printed pages 50-52)
and the *United States Sustainable Development Report 2021* (printed pages 61-63), which applies it
to the states of one country.

- Each measure is rescaled between a lower and an upper bound to 0-100, and a value beyond a bound
  scores 0 or 100.
- The upper bound is a science-based limit where one is set (the WHO's yearly guideline level for
  PM2.5, *WHO global air quality guidelines 2021*, table of annual guideline levels, printed page
  xvii) and otherwise the average of the five best municipalities (SDSN's rule 4). Nitrogen dioxide
  uses rule 4 as well: every municipality's modelled value (2.98-8.35 µg per m³) is below the WHO
  guideline of 10, which as the best level would lie on the wrong side of the worst level (corrected
  21 December 2026; `sdg.build` now refuses bounds in the wrong order). The lower bound is the 2.5th percentile at the worse end.
- A goal's score is the plain average of its measures, and the index the plain average of the scored
  goals: every goal weighs the same. Nothing is estimated for a missing figure.
- Ours, not SDSN's: a measure needs a figure for at least four fifths of the municipalities, a goal
  is scored only with at least three measures, a municipality is scored on a goal with the measures it has,
  from three up (so a measure withheld for a small island, such as life expectancy, does not remove the
  goal), it needs four fifths of the scored goals for an index, and a measure counts under one goal.
- Goals scored: 1, 3, 4, 5, 7, 8, 11, 15 and 16. Goals 9, 13 and 14 each have one measure that exists for
  every municipality (gigabit broadband, the 2150 sea-flood share and bathing water), so they are not
  scored. Goals 2, 6, 10, 12 and 17 have none. Goal 13 would rest on
  Klimaregnskabet's emissions, which are not republished (see the table above).
- The index compares municipalities with each other. A score of 100 means a municipality is as good as
  the five best, not that a goal is met.

Household waste (`waste.py`, `fact_waste.csv`, `fact_waste_gate.csv`) is shown by single municipality
only if it passes a gate that was written before the figures were built: after pooling three years,
at least 90 of 97 municipalities (91 of 98) must change by 25% or less from one pooled period to the
next on each of four measures, and every figure for waste per resident must lie between the 1st and
99th percentile of the five group values. It fails: for household waste per resident 84 of 98
municipalities stayed within 25% from 2018-2020 to 2021-2023 (91 were needed) and 65 of 98 lay inside
the range of the five groups; recycling, incineration and mixed waste fail as well. Until it passes,
`fact_waste.csv` holds only the country and the five groups: the table's own footnote says that
data on waste by municipality are more uncertain than the national totals. There is no single circularity score: the page covers household
waste only and is marked experimental.

## Lineage

| File | Made by | From |
|:---|:---|:---|
| `data/bronze/ej56.csv`, `ejen77.csv` | `extract.py` | Statistics Denmark API, tables `EJ56`, `EJEN77` |
| `data/bronze/bm0{1,2,3}0_{1,2,3}.px` | `extract.py` | `https://rkr.statbank.dk/statbank5a`, tables `BM010`, `BM020`, `BM030`; the download time is stripped |
| `data/bronze/bm0{1,2}1_{1,2,3}.px` | `extract.py` | the same statistics bank, tables `BM011`, `BM021`, by postcode, eight quarters |
| `data/bronze/postnr2.csv` | `extract.py` | Statistics Denmark API, table `POSTNR2`: residents by municipality and postcode |
| `data/bronze/dmi_climate.csv` | `extract.py` | [DMI's climate data API](https://opendataapi.dmi.dk/v2/climateData), yearly values |
| `data/bronze/energinet_capacity.csv` | `extract.py` | Energi Data Service, dataset `CapacityPerMunicipality`, latest month |
| `data/reference/climate_outlook.csv`, `outlook_source.json` | `scripts/build_outlook.py` | DMI's Klimaatlas v2025a spreadsheet (version and date of retrieval) |
| `data/reference/klimaregnskabet.csv`, `klimaregnskabet_source.json` | `scripts/build_kl_emissions.py` | saved answers of Klimaregnskabet's API (key figures, 2018-2024), fetched with a personal key that is not kept here |
| `data/reference/climate_trace.csv`, `climate_trace_source.json` | `scripts/build_climate_trace.py` | [Climate TRACE's API](https://api.climatetrace.org/v7/docs/index.html): monthly estimates by sector for every municipality, 2021-2024, summed by year |
| `data/gold/fact_emissions.csv` | `emissions.shape` | the file above and residents on 1 October from `fact_area_history.csv`, checked by `emissions.check` |
| `data/bronze/nuts_v1_2007_dk.csv` | `extract.py` | NUTS classification download |
| `data/bronze/history_*.csv` | `extract.py` | Statistics Denmark API: the same tables as the files below, asked for about the last ten years (`context.HISTORY_WHEN`); population on 1 October of each year |
| `data/bronze/*.csv` (the rest) | `extract.py` | Statistics Denmark API, one file per question in `context.QUERIES` |
| `data/bronze/manifest.json` | `pipeline.py` | a checksum and the question behind each file |
| `data/silver/*.csv` (not committed) | `housing.silver`, `market.silver` | one typed table per price table |
| `data/gold/fact_housing_prices.csv` | `housing.shape` | `ej56.csv`, `ejen77.csv` |
| `data/gold/fact_square_metre_prices.csv` | `market.shape` | the nine `.px` files |
| `data/gold/fact_area_indicators.csv` | `context.area_indicators` | the bronze context files and `data/reference/environment.csv` |
| `data/gold/dim_sdg_indicator.csv`, `fact_sdg_scores.csv` | `sdg.build` | `fact_area_indicators.csv`; checked by `sdg.check` |
| `data/gold/fact_waste.csv`, `fact_waste_gate.csv` | `waste.build` | `laby24.csv`, `laby25.csv`: household waste by municipality group, treatment and kind, and kilograms per resident, 2013-2023; the gate's tests and their numbers |
| `data/gold/fact_economy.csv` | `context.economy` | `dnrnuri.csv`, `dnrentm.csv`, `pris01.csv` |
| `data/gold/fact_tax_rates.csv` | `context.tax_rates` | `pskat.csv` |
| `data/gold/fact_area_history.csv` | `history.build` | the `history_*.csv` files, `pskat.csv`, `bol101_stock.csv` and `dmi_climate.csv`: each measure by area and year since 2016, checked by `history.check` against the published figures. Sports facilities have none: the publisher changes the categories counted from year to year |
| `data/gold/fact_home_stock.csv` | `context.home_stock` | `bol101_stock.csv`: every dwelling and holiday home in the building register on 1 January, 2010 to 2026 except 2021 and 2022 |
| `data/gold/fact_postcode_prices.csv` | `postcodes.shape` | the six postcode `.px` files |
| `data/gold/dim_postcode.csv` | `postcodes.areas` | `bm011_1.px`, `postnr2.csv` |
| `data/gold/fact_weather_years.csv` | `weather.yearly` | `dmi_climate.csv` |
| `data/gold/fact_climate_outlook.csv` | `pipeline.build` | `data/reference/climate_outlook.csv` |
| `data/gold/dim_area.csv` | `pipeline.build` | the classification file |
| `data/gold/dim_municipality.csv` | `market.dim_areas` | `bm010_1.px`, the classification file |
| `data/gold/dim_indicator.csv` | `context.dictionary` | `context.INDICATORS` |
| `data/gold/revisions.csv` | `pipeline.py` | figures changed by the last delivery, old and new |
| `data/gold/sources.json` | `pipeline.py` | each table's release time; moves only on publication |
| `data/reference/environment_source.json` | the same two scripts | the date each layer was built and its vintage, publisher, licence and layer name; `checks.MANUAL` ("Environment layers", yearly) reads the oldest date, so `health_check.py` reports a missed rebuild. The first backfill (17 Dec 2026) used the dates of the commits that last changed each layer (11 Dec 2026 for the first five measures, 16 Dec 2026 for the four added for the SDG index), because the scripts had logged no run date |
| `data/reference/environment.csv` | `scripts/build_environment.py` (the first measures; it replaces only its own five and keeps the other four), `scripts/build_sdg_inputs.py` (`protected_nature`, `no2`, `pm10`, `n_deposition`; it first recomputes `pm25` and stops unless it matches the published figures) | Danmarks Miljøportal, DCE, the state's flood maps; borders from OpenStreetMap; rolled up to regions and the country by `environment.py` |
| `data/geo/nature/*.json` | `scripts/build_environment.py` | the same, one map file per municipality |
| `data/reference/distances_postcode.csv`, `distances.csv`, `distances_coverage.csv`, `care_sites.csv`, `distances_source.json` | `scripts/build_distances.py` | OpenStreetMap (Geofabrik extract of Denmark) and, for day care, Overture Maps places (`scripts/fetch_overture.py` → `overture_daycare.csv`, pinned release in `overture_source.json`; rules in `distances.extra_sites`): the nearest day care and school to every address; each municipality's day care tested against Statistics Denmark's count of units (BOERN4) |
| `data/gold/fact_postcode_distances.csv` | `pipeline.build` | `data/reference/distances_postcode.csv`, checked by `distances.check` |
| `data/geo/municipalities.geojson` | `scripts/build_map.py` | OpenStreetMap (Nominatim lookup); municipality codes from Wikidata |
| `data/geo/green/<code>.json`, `data/reference/green_shares.csv`, `green_source.json` | `scripts/build_green.py` (`uv run --with shapely`, yearly) | OpenStreetMap through the Overpass API: forest, heath, lakes and beaches clipped to each municipality, and the share of each municipality's land they cover; the health check warns when the file is older than 460 days |
| `data/geo/transport.json`, `data/reference/transport_source.json` | `scripts/build_transport.py` (`uv run --with shapely`, quarterly) | OpenStreetMap through the Overpass API: railway, S-tog, metro and light-rail lines and stations, each station placed in its municipality; the health check warns when the file is older than a quarter and a half |
| `assets/qidcas_partners_logo_white.svg` | copied by hand | The Qidcas partners brand files; the footer shows it with the motto |
| `see.py` (`LETTERS`) | outlines of S and E at weight 600 | Source Serif 4 (SIL Open Font License 1.1), as shipped with Streamlit; the header badges fill their blocks with them |

## Sources and licences

| Source | Used for | Terms |
|:---|:---|:---|
| [Statistics Denmark](https://www.dst.dk/en/presse/kildeangivelse) | Prices, people, taxes, safety, homes, land, the five kinds of municipality (Kommunegrupper v1:2018-, `scripts/fetch_municipality_groups.py`) | Free with the source named (CC BY 4.0); further processing is ours |
| Danmarks Nationalbank, through Statistics Denmark | Mortgage and policy rates | As above |
| [Finans Danmark](https://finansdanmark.dk/en/disclaimer/), Boligmarkedsstatistikken | Price per m², sales, days on market | May be quoted with the source named; see below |
| [DMI](https://www.dmi.dk/friedata/dokumentation/climate-data) | Weather by municipality since 1992 | CC BY 4.0 |
| [DMI's Klimaatlas](https://doi.org/10.5281/zenodo.17491764) | The climate ahead | CC BY 4.0; name the source, version and date retrieved |
| [KL, Klimaregnskabet](https://klimaregnskabet.dk) | The municipalities' own climate accounts, 2018-2024 | CC BY 4.0 on [the dataset's catalogue record](https://datavejviser-indtastning.digst.govcloud.dk/dataset/klimaregnskabet-energi-og-co2-regnskabet) |
| [Climate TRACE](https://climatetrace.org/terms) | Estimated greenhouse gas emissions by municipality | CC BY 4.0, with third-party exceptions listed in its terms; name the source and say what was changed |
| [Energinet](https://www.energidataservice.dk) | Solar and wind capacity | CC BY 4.0; credit "Source: Energinet (www.energidataservice.dk)" and say what we changed |
| [Danmarks Miljøportal](https://arealdata.miljoeportal.dk) | Natura 2000, conservation areas, bathing water, protected nature (`bes_naturtyper`) | CC0 on the dataset pages; the [terms of use](https://miljoeportal.dk/dataansvar/vilkaar-for-brug/) allow free use, including commercial, with one credit line and no implied endorsement. Credit: "Indeholder data, som benyttes i henhold til vilkår for brug af danske offentlige data". The terms were read on 16 December 2026 (by the proposal session, in Chrome; the page could not be fetched again by script because of a bot check). Registrations can change from year to year, so the protected-nature figure is shown as guidance |
| Goal icons (`assets/sdg`), read on 18 December 2026 | The radar on the goals page. English: SVG copies from [Wikimedia Commons](https://commons.wikimedia.org/wiki/Category:Sustainable_Development_Goals), an unofficial host of the UN art; Danish: [verdensmaal.org](https://verdensmaal.org/materialer), run by Verdens Bedste Nyheder | The [UN guidelines](https://www.un.org/sustainabledevelopment/news/communications-material/) (August 2019) allow informational, non-commercial use without permission: each icon whole, with its number and name, not recoloured or reshaped, and no suggestion of UN endorsement. The Danish versions are CC BY-SA 3.0 and not for commercial use. A paid version of this dashboard would need permission |
| Aarhus University, DCE | Fine particles, nitrogen dioxide, coarse particles, nitrogen deposition (air layers on Miljøportal) | CC BY 4.0 |
| [Klimadatastyrelsen](https://www.plandata.dk/vejledning-til-kommuneplaner/klimatilpasning) | Draft sea-flood maps | CC BY 4.0 |
| [OpenStreetMap contributors](https://www.openstreetmap.org/copyright) | Municipal borders; the addresses and the day-care and school sites for the distances; the railway, metro and light-rail lines and stations; forest, heath, lakes and beaches | ODbL |
| [Overture Maps Foundation](https://docs.overturemaps.org/guides/places/) | Day-care places added to those of the map, for the distances | CDLA Permissive 2.0, Apache 2.0 |
| Danish law and public guidance | Taxes, fees, buying rules | Cited one by one in `rules.py` |

The background map tiles are CARTO's, loaded by the reader's browser on the Climate and nature page.

### What Finans Danmark allows

Read on 11 December 2026, on `finansdanmark.dk`:

- [Questions and answers on the housing statistics](https://finansdanmark.dk/tal-og-data/boligstatistik/boligmarkedsstatistikken/spoergsmaal-og-svar-om-boligmarkedsstatistikken/),
  question 20: the statistics may be quoted, and naming "Boligmarkedsstatistikken" as the source is
  sufficient. Question 16: all price and sales figures are available to extract.
- [Disclaimer](https://finansdanmark.dk/en/disclaimer/): material on `finansdanmark.dk` and
  `fida.dk` may be copied free of charge with Finance Denmark stated as source, unchanged.
- [The statistics page](https://finansdanmark.dk/tal-og-data/boligstatistik/boligmarkedsstatistikken/)
  sends readers to the statistics bank, which this project reads, to extract figures.

**Confirmed by the owner, 11 December 2026.** The owner was told on a call that showing the figures
is allowed with the correct reference and credits, and confirms that downloading them automatically
is allowed. So that copies of the downloaded files (`data/bronze/*.px`) are not published, the
repository is to be private. Their address for questions is `mail@finansdanmark.dk`.
