"""The figures about people, money, safety, schools and nature, with faults planted."""

import pandas as pd
import pytest

import checks
import context
import i18n
import pipeline
from test_pipeline import REAL, Fake, checksums

MUNICIPALITIES = 98  # every municipality in Denmark


@pytest.fixture(scope="module")
def published(tmp_path_factory):
    root = tmp_path_factory.mktemp("context")
    pipeline.run(root, Fake())
    return root


def areas(root):
    return pd.read_csv(root / "gold/fact_area_indicators.csv", dtype={"area_code": str})


def value(frame, area, indicator):
    return frame[(frame.area_code == area) & (frame.indicator == indicator)].value.iloc[0]


def test_every_indicator_is_published_for_the_municipalities(published):
    frame = areas(published)
    towns = pd.read_csv(published / "gold/dim_municipality.csv", dtype=str)
    towns = set(towns.area_code[towns.level == "municipality"])
    assert len(towns) == MUNICIPALITIES
    for i in context.INDICATORS:
        found = len(towns & set(frame.area_code[frame.indicator == i.key]))
        assert found >= i.covers * MUNICIPALITIES, i.key


def test_the_flat_value_is_named_as_its_publisher_names_it():
    """EJDFOE1 calls category B "Flats (in a block of flats)" (Ejerlejligheder in Danish), not "owner-occupied flat"."""
    flat = next(i for i in context.INDICATORS if i.key == "home_value_flat")
    assert flat.label == "Average value of a flat (in a block of flats)"
    assert "owner-occupied" not in (flat.label + flat.help).lower()
    assert "flat (in a block of flats)" in flat.help
    assert "live in the municipality" in flat.help  # the owner-residence caveat stays


def test_figures_agree_with_the_publisher_files(published):
    frame = areas(published)
    ages = context._read(REAL, "folk1a_ages.csv")
    copenhagen = ages[ages["OMRÅDE"] == "101"]
    people = copenhagen[copenhagen.ALDER == "IALT"].value.iloc[0]
    assert value(frame, "101", "population") == people
    older = copenhagen[pd.to_numeric(copenhagen.ALDER, errors="coerce") >= 65].value.sum()
    assert value(frame, "101", "over_65") == pytest.approx(older / people * 100, abs=0.001)
    crime = context._read(REAL, "straf11.csv")
    year = crime[(crime["OMRÅDE"] == "101") & (crime["OVERTRÆD"] == "TOT")]
    assert len(year) == 4
    assert value(frame, "101", "crime") == pytest.approx(year.value.sum() / people * 1000, abs=0.001)


def test_a_zero_that_means_not_applicable_is_left_out(published):
    frame = areas(published)
    assert not ((frame.area_code == "084") & (frame.indicator == "municipal_tax")).any()
    assert not (frame.value[frame.indicator.isin(context.NEVER_ZERO)] == 0).any()


def test_the_latest_rates_and_inflation_are_there(published):
    economy = pd.read_csv(published / "gold/fact_economy.csv")
    assert set(economy.series) == set(context.SERIES)
    assert not economy.duplicated(["series", "month"]).any()


@pytest.mark.parametrize("name, change, reason", [
    ("aup01.csv", lambda t: "<html>busy</html>", "aup01.csv"),
    ("indkp106.csv", lambda t: t.replace("INDHOLD", "VALUE", 1), "INDHOLD"),
    ("afstb4.csv", lambda t: "\n".join(t.splitlines()[:20]) + "\n", "afstb4"),
    # Income given in thousands instead of kroner.
    ("indkp106.csv", lambda t: "\n".join(
        [t.splitlines()[0], *[";".join([*p[:-1], p[-1][:-3] or "0"]) for p in
                              (line.split(";") for line in t.splitlines()[1:])]]) + "\n", "income"),
])
def test_a_faulty_answer_stops_the_run(published, tmp_path, name, change, reason):
    import shutil

    root = tmp_path / "data"
    shutil.copytree(published, root)
    before = checksums(root)
    with pytest.raises(checks.Refused, match=reason):
        pipeline.run(root, Fake({**REAL, name: change(REAL[name])}, stamp="2027-03-01T08:00:00"))
    assert checksums(root) == before


def scaled_values(text, factor):
    lines = text.splitlines()
    out = [lines[0]]
    for line in lines[1:]:
        *head, last = line.split(";")
        out.append(";".join([*head, str(round(float(last) * factor)) if last not in ("", "..") else last]))
    return "\n".join(out) + "\n"


@pytest.mark.parametrize("change, reason", [
    (lambda t: scaled_values(t, 1000), "home_value_house"),      # kroner given in thousands of kroner
    (lambda t: scaled_values(t, 0.001), "home_value_house"),     # or the other way round
    (lambda t: "\n".join(l for l in t.splitlines() if ";B;" not in l) + "\n", "EJENTYP"),  # flats vanish
    (lambda t: "\n".join(l for l in t.splitlines() if not l.startswith("100;101;")) + "\n", "no longer holds BOPKOM 101"),
])
def test_a_faulty_property_value_answer_stops_the_run(published, tmp_path, change, reason):
    """The average values of houses and flats (EJDFOE1): a unit, a category or a municipality lost."""
    import shutil

    root = tmp_path / "data"
    shutil.copytree(published, root)
    before = checksums(root)
    with pytest.raises(checks.Refused, match=reason):
        pipeline.run(root, Fake({**REAL, "ejdfoe1.csv": change(REAL["ejdfoe1.csv"])},
                                stamp="2027-03-01T08:00:00"))
    assert checksums(root) == before


def test_property_values_are_the_publishers_figures_in_thousands_of_kroner(published):
    frame = areas(published)
    raw = context._read(REAL, "ejdfoe1.csv")
    for code, indicator, kind in (("101", "home_value_house", "A"), ("147", "home_value_flat", "B"),
                                  ("860", "home_value_house", "A")):
        row = raw[(raw.BOPKOM == code) & (raw.EJENTYP == kind)].value.iloc[0]
        assert value(frame, code, indicator) == pytest.approx(row / 1000, abs=0.001)
    houses = frame[frame.indicator == "home_value_house"].value
    assert 600 < houses.min() and houses.max() < 25_000, "kroner in thousands: Lolland about 770, Frederiksberg about 17,000"


def test_property_values_have_a_history_that_ends_in_the_headline_year(published):
    history = pd.read_csv(published / "gold/fact_area_history.csv", dtype={"area_code": str})
    mine = history[history.indicator == "home_value_house"]
    assert mine.year.min() == 2016 and mine.year.max() == 2025
    assert mine.groupby("year").area_code.nunique().min() >= 95
    head = areas(published)
    head = head[head.indicator == "home_value_house"].set_index("area_code").value
    newest = mine[mine.year == 2025].set_index("area_code").value
    assert (newest.reindex(head.index) / head).dropna().between(0.999, 1.001).all()


def test_figures_never_move_back_in_time(published):
    frame = areas(published)
    economy = pd.read_csv(published / "gold/fact_economy.csv")
    older = frame.copy()
    older.loc[older.indicator == "income", "period"] = "2019"
    with pytest.raises(context.Bad, match="older"):
        context.compare(frame, older, economy, economy, set())
    short = economy[~((economy.series == "inflation") & (economy.month == economy.month.max()))]
    with pytest.raises(context.Bad, match="inflation"):
        context.compare(frame, frame, economy, short, set())


# --- tax rates over time -------------------------------------------------------------------

def taxes(root):
    return pd.read_csv(root / "gold/fact_tax_rates.csv", dtype={"area_code": str})


def test_every_municipality_has_its_tax_rates_for_every_year(published):
    frame = taxes(published)
    towns = pd.read_csv(published / "gold/dim_municipality.csv", dtype=str)
    years = set(range(2007, frame.year.max() + 1))
    for town in towns.area_code[towns.level == "municipality"]:
        for tax in ("land", "municipal"):
            found = set(frame.year[(frame.area_code == town) & (frame.tax == tax)])
            assert found == years, (town, tax)


def test_tax_rates_agree_with_the_publisher_file(published):
    frame = taxes(published)
    raw = context._read(REAL, "pskat.csv")
    for code, tax in (("GRUND", "land"), ("KOM", "municipal")):
        for year in ("2007", "2023", "2024"):
            theirs = raw[(raw["OMRÅDE"] == "101") & (raw.SKATPCT == code) & (raw.TID == year)]
            ours = frame[(frame.area_code == "101") & (frame.tax == tax) & (frame.year == int(year))]
            assert ours.rate.iloc[0] == theirs.value.iloc[0]


def test_a_year_with_no_rate_is_left_out_never_published_as_zero(published):
    assert (taxes(published).rate > 0).all()


def test_the_current_tax_rate_is_the_newest_year(published):
    frame, history = areas(published), taxes(published)
    newest = history[(history.area_code == "370") & (history.tax == "land")].sort_values("year")
    assert value(frame, "370", "land_tax") == newest.rate.iloc[-1]
    assert frame.period[frame.indicator == "land_tax"].iloc[0] == str(history.year.max())


def test_a_tax_history_with_a_year_missing_stops_the_run(published, tmp_path):
    import shutil

    root = tmp_path / "data"
    shutil.copytree(published, root)
    before = checksums(root)
    cut = "\n".join(line for line in REAL["pskat.csv"].splitlines() if ";2015;" not in line) + "\n"
    with pytest.raises(checks.Refused, match="tax"):
        pipeline.run(root, Fake({**REAL, "pskat.csv": cut}, stamp="2027-03-01T08:00:00"))
    assert checksums(root) == before


def test_rewritten_tax_history_is_refused(published):
    held = taxes(published)
    changed = held.copy()
    changed.loc[changed.year == 2012, "rate"] += 1
    with pytest.raises(context.Bad, match="tax"):
        context.compare_taxes(held, changed)
    context.compare_taxes(held, held)


# --- the homes and the doctor --------------------------------------------------------------

def test_heating_and_home_age_are_shares_of_the_homes_lived_in(published):
    frame = areas(published)
    heating = context._read(REAL, "bol102_heating.csv")
    mine = heating[heating["AMT"] == "101"]
    expected = mine[mine.OPVARMNING == "FJ"].value.sum() / mine.value.sum() * 100
    assert value(frame, "101", "district_heating") == pytest.approx(expected, abs=0.001)
    assert 0 <= value(frame, "101", "old_homes") <= 100
    assert value(frame, "101", "gp_distance") > 0


def test_the_forecast_is_ten_years_on_from_its_first_year(published):
    frame = areas(published)
    raw = context._read(REAL, "frkm126.csv")
    town = raw[raw.KOMMUNEDK == "461"].set_index("TID").value
    first = int(town.index.min())
    expected = (town[str(first + 10)] / town[str(first)] - 1) * 100
    assert value(frame, "461", "population_forecast") == pytest.approx(expected, abs=0.001)
    assert frame.period[frame.indicator == "population_forecast"].iloc[0] == f"{first} to {first + 10}"


def test_road_injuries_are_a_yearly_average_over_three_years(published):
    frame = areas(published)
    raw = context._read(REAL, "uheldk1.csv")
    town = raw[raw["OMRÅDE"] == "461"]
    assert town.TID.nunique() == 3
    ages = context._read(REAL, "folk1a_ages.csv")
    people = ages[(ages["OMRÅDE"] == "461") & (ages.ALDER == "IALT")].value.iloc[0]
    assert value(frame, "461", "road_injuries") == pytest.approx(
        town.value.sum() / 3 / people * 1000, abs=0.001)


def test_a_kind_of_facility_nobody_publishes_does_not_blank_every_total():
    raw = pd.DataFrame(
        {"OMRÅDE": ["461", "461", "461", "000", "000", "000"],
         "IDRFAC": ["FAC1", "FAC2", "FAC3"] * 2,
         "value": [9.0, 1.0, None, 327.0, 61.0, None]}
    )
    assert context._by_area(context.collected(raw, "IDRFAC"))["461"] == 10


def test_a_gap_in_one_municipality_still_leaves_it_without_a_total():
    raw = pd.DataFrame(
        {"OMRÅDE": ["461", "461", "101", "101"], "IDRFAC": ["FAC1", "FAC2"] * 2,
         "value": [9.0, None, 4.0, 2.0]}
    )
    totals = context._by_area(context.collected(raw, "IDRFAC"))
    assert pd.isna(totals["461"]) and totals["101"] == 6


def test_denmarks_forecast_is_the_sum_of_every_municipality(published):
    raw = context._read(REAL, "frkm126.csv")
    years = raw.groupby("TID").value.sum()
    first = int(years.index.min())
    expected = (years[str(first + 10)] / years[str(first)] - 1) * 100
    assert value(areas(published), "000", "population_forecast") == pytest.approx(expected, abs=0.001)


# --- the home stock: types of home and holiday homes ----------------------------------------

def stock_of(root):
    return pd.read_csv(root / "gold/fact_home_stock.csv", dtype={"area_code": str})


def test_the_home_stock_agrees_with_the_publisher_file(published):
    stock = stock_of(published)
    raw = context._read(REAL, "bol101_stock.csv")
    odsherred = raw[(raw["OMRÅDE"] == "306") & (raw.TID == "2026") & (raw.ANVENDELSE == "565")]
    mine = stock[(stock.area_code == "306") & (stock.year == 2026) & (stock.type == "holiday")]
    assert mine[mine.lived_in == "yes"].homes.iloc[0] == odsherred[odsherred.BEBO == "1000"].value.iloc[0]
    assert mine[mine.lived_in == "no"].homes.iloc[0] == odsherred[odsherred.BEBO != "1000"].value.sum()
    # The publisher has no 2021 or 2022; nothing is made up for them.
    assert not {2021, 2022} & set(stock.year)
    assert stock.year.max() == int(raw.TID.max())


def test_holiday_homes_and_types_are_shares_of_what_they_are_counted_against(published):
    frame, stock = areas(published), stock_of(published)
    now = stock[(stock.year == stock.year.max()) & (stock.area_code == "306")]
    holiday = now[now.type == "holiday"].homes.sum()
    homes = now[now.type != "holiday"].homes.sum()
    assert value(frame, "306", "holiday_homes") == pytest.approx(holiday / (holiday + homes) * 100, abs=0.001)
    lived = now[(now.type == "holiday") & (now.lived_in == "yes")].homes.sum()
    assert value(frame, "306", "holiday_lived_in") == pytest.approx(lived / holiday * 100, abs=0.001)
    kinds = sum(value(frame, "306", k) for k in ("detached_homes", "terraced_homes", "flats"))
    assert kinds < 100  # student homes, communities and others make up the rest


def test_a_municipality_with_no_holiday_homes_has_no_share_of_them_lived_in(published):
    stock = stock_of(published)
    year = int(stock.year.max())
    # Plant it: Odsherred with none, as a municipality such as Frederiksberg may have.
    none = stock.copy()
    none.loc[(none.area_code == "306") & (none.type == "holiday"), "homes"] = 0
    shares = context.home_shares(none, year)
    assert shares["holiday_homes"]["306"] == 0
    assert pd.isna(shares["holiday_lived_in"]["306"])
    assert shares["holiday_lived_in"].drop("306").notna().all()


def test_the_home_stock_refuses_a_municipality_that_no_longer_adds_up(published):
    stock = stock_of(published)
    towns = pd.read_csv(published / "gold/dim_municipality.csv", dtype=str)
    towns = set(towns.area_code[towns.level == "municipality"])
    context.check_home_stock(stock, towns)
    bent = stock.copy()
    row = (bent.area_code == "306") & (bent.year == bent.year.max()) & (bent.type == "holiday") & (bent.lived_in == "no")
    bent.loc[row, "homes"] += 1
    with pytest.raises(context.Bad, match="add up"):
        context.check_home_stock(bent, towns)
    with pytest.raises(context.Bad, match="years missing"):
        context.check_home_stock(stock[~((stock.area_code == "306") & (stock.year == 2015))], towns)
    negative = stock.copy()
    negative.loc[0, "homes"] = -1
    with pytest.raises(context.Bad, match="negative"):
        context.check_home_stock(negative, towns)


def test_published_counts_are_not_lost_or_rewritten_unseen(published):
    held = stock_of(published)
    assert len(context.compare_home_stock(held, held)) == 0
    with pytest.raises(context.Bad, match="gone"):
        context.compare_home_stock(held, held[held.year != 2010])
    few = held.copy()
    few.loc[few.index[:5], "homes"] += 1
    revised = context.compare_home_stock(held, few)
    assert len(revised) == 5 and set(revised.table) == {"fact_home_stock.csv"}
    many = held.copy()
    many["homes"] += 1
    with pytest.raises(context.Bad, match="changed"):
        context.compare_home_stock(held, many)
    assert len(context.compare_home_stock(held, many, accept=True)) == len(held)


def test_a_renamed_building_use_stops_the_run():
    # (One code replaced by another keeps the grid whole, so the use check is what stops it.)
    raw = dict(REAL)
    raw["bol101_stock.csv"] = raw["bol101_stock.csv"].replace(";565;", ";999;")
    with pytest.raises(context.Bad, match="new use"):
        context.home_stock(raw, ["000", "306"])


def test_land_cover_shares_follow_the_tables_own_classes_and_units(published):
    frame = areas(published)
    land = context._read(REAL, "arealdk2.csv")
    km2 = land[(land.ENHED == "8120") & (land["OMRÅDE"] == "101")].set_index("ARE1").value
    assert value(frame, "101", "sealed_land") == pytest.approx(
        km2[["A1", "A2", "B1", "B2"]].sum() / km2["TOT"] * 100, abs=0.001)
    assert value(frame, "101", "intensive_farmland") == pytest.approx(
        km2[["D1", "D2"]].sum() / km2["TOT"] * 100, abs=0.001)
    per = land[(land.ENHED == "8130") & (land["OMRÅDE"] == "101")].set_index("ARE1").value
    assert value(frame, "101", "green_per_resident") == pytest.approx(
        per[["E", "F1", "F2", "C2"]].sum(), abs=0.001)
    # forest is the publisher's own share (unit 8140), not one worked out from its rounded km² (22 Dec 2026)
    share = land[(land.ENHED == "8140") & (land["OMRÅDE"] == "101")].set_index("ARE1").value
    assert value(frame, "101", "forest") == pytest.approx(share["E"], abs=0.001)


def test_heat_pumps_and_cars_are_worked_out_from_their_tables(published):
    frame = areas(published)
    heating = context._read(REAL, "bol102_heating.csv")
    copenhagen = heating[heating.AMT == "101"]
    pumps = copenhagen[copenhagen.OPVARMNING == "VP"].value.sum() / copenhagen.value.sum() * 100
    assert value(frame, "101", "heat_pumps") == pytest.approx(pumps, abs=0.001)
    cars = context._read(REAL, "bil710.csv")
    mine = cars[(cars["OMRÅDE"] == "101") & (cars.DRIV == "20200")].value.iloc[0]
    # cars are counted on 1 January, so they are divided by the residents of that day (22 Dec 2026)
    quarters = context._read(REAL, "folk1a_quarters.csv")
    january = quarters[(quarters["OMRÅDE"] == "101") & (quarters.TID == cars.TID.max() + "K1")].value.iloc[0]
    assert value(frame, "101", "car_density") == pytest.approx(mine / january * 1000, abs=0.001)


def test_the_new_map_measures_are_in_the_reference_file_for_every_municipality(published):
    frame = areas(published)
    towns = pd.read_csv(published / "gold/dim_municipality.csv", dtype=str)
    towns = set(towns.area_code[towns.level == "municipality"])
    for key in ("protected_nature", "no2", "pm10", "n_deposition"):
        assert towns <= set(frame.area_code[frame.indicator == key]), key
    assert value(frame, "101", "no2") > value(frame, "665", "no2")  # Copenhagen above Lemvig


def test_life_expectancy_poverty_and_turnout_come_from_their_tables(published):
    frame = areas(published)
    for key, low, high in [("life_expectancy", 75, 90), ("relative_poverty", 0, 30), ("election_turnout", 40, 100)]:
        found = frame[frame.indicator == key]
        assert len(found) >= 79, key
        assert found.value.between(low, high).all(), key
    # a turnout is a share of those entitled to vote, never above 100
    assert frame[frame.indicator == "election_turnout"].value.max() <= 100


def test_the_home_values_say_that_the_basis_changed_in_2023_in_both_languages():
    """Statistics Denmark moved to the new public valuations in 2023 and notes a small break in the series, so a
    change across 2023 is partly a change of basis; the figure's own help text has to say so."""
    for key in ("home_value_house", "home_value_flat"):
        indicator = next(i for i in context.INDICATORS if i.key == key)
        assert "2023" in i18n.t(indicator.help) and "valuations" in i18n.t(indicator.help)
        with i18n.using("da"):
            assert "2023" in i18n.t(indicator.help) and "vurderinger" in i18n.t(indicator.help)
