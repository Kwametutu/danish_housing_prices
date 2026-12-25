"""Everything about an area besides house prices, and the national economy.

Most figures come from Statistics Denmark's StatBank (some of its tables are compiled
by Danmarks Nationalbank); weather and power come from ``weather``. ``QUERIES`` says what
is asked of Statistics Denmark, ``check`` what an answer must look like,
``area_indicators`` and ``economy`` what the page reads.
"""

import io
import math
import datetime as dt
import re
from pathlib import Path
from typing import NamedTuple

import pandas as pd

import weather
from i18n import mark
from weather import Bad

AGES_25_TO_64 = [f"{a}-{a + 4}" for a in range(25, 65, 5)]
DEATH_AGES = [*(str(a) for a in range(99)), "99-"]  # FOD207's single years of age; "99-" is 99 and over
HIGHER = ["H40", "H50", "H60", "H70", "H80"]  # short, medium and long higher education
NATURE = ["E", "F1", "F2", "G1", "G2"]  # forest, dry and wet open nature, lakes, streams
# AREALDK2's land-cover classes (names read from the table's metadata, 16 December 2026):
# A1 roads and railroads, A2 airports and runways, B1 built-up areas (except commercial and
# industrial), B2 commercial and industrial built-up areas, C1 pits and quarries, C2 sport
# facilities, burial grounds and other recreational areas, D1 and D2 intensive agriculture
# (temporary, permanent crops), D3 extensive agriculture, D4 unspecified agriculture, E forest,
# F1 dry and F2 wet open natural habitats, G1 lakes, G2 streams, H unclassified.
SEALED = ["A1", "A2", "B1", "B2"]  # roads, airports, built-up and commercial land
INTENSIVE = ["D1", "D2"]  # intensive agriculture
GREEN = ["E", "F1", "F2", "C2"]  # forest, open nature and recreational land
LAND_COVER = ["A1", "A2", "B1", "B2", "C1", "C2", "D1", "D2", "D3", "D4", "E", "F1", "F2",
              "G1", "G2", "H"]
LATEST = ["(1)"]

# File the answer is kept under -> (table, selection). "(-n+4)" is the latest four
# periods, "(21)" the one twenty quarters before the latest.
QUERIES: dict[str, tuple[str, dict[str, list[str]]]] = {
    "folk1a_ages.csv": ("FOLK1A", {"OMRÅDE": ["*"], "KØN": ["TOT"], "ALDER": ["*"],
                                   "CIVILSTAND": ["TOT"], "Tid": LATEST}),
    "folk1a_before.csv": ("FOLK1A", {"OMRÅDE": ["*"], "KØN": ["TOT"], "ALDER": ["IALT"],
                                     "CIVILSTAND": ["TOT"], "Tid": ["(21)"]}),
    # Residents in every quarter since 2018: a count taken on 1 January (cars) is divided by the residents on
    # that day, the first quarter, not by those of 1 October (22 Dec 2026).
    "folk1a_quarters.csv": ("FOLK1A", {"OMRÅDE": ["*"], "KØN": ["TOT"], "ALDER": ["IALT"],
                                       "CIVILSTAND": ["TOT"], "Tid": [">=2018K1"]}),
    "bev107.csv": ("BEV107", {"OMRÅDE": ["*"], "BEVÆGELSE": ["B07"], "KØN": ["M", "K"],
                              "Tid": LATEST}),
    "indkp106.csv": ("INDKP106", {"OMRÅDE": ["*"], "ENHED": ["118"], "KOEN": ["MOK"],
                                  "ALDER1": ["00"], "INDKINTB": ["000"], "Tid": LATEST}),
    "aup01.csv": ("AUP01", {"OMRÅDE": ["*"], "ALDER": ["TOT"], "KØN": ["TOT"],
                            "Tid": ["(-n+12)"]}),
    "hfudd11.csv": ("HFUDD11", {"BOPOMR": ["*"], "HERKOMST": ["TOT"], "HFUDD": ["TOT", *HIGHER],
                                "ALDER": AGES_25_TO_64, "KØN": ["TOT"], "Tid": LATEST}),
    "afstb4.csv": ("AFSTB4", {"BOPOMR": ["*"], "SOCIO": ["02"], "KØN": ["TOT"], "Tid": LATEST}),
    "pskat.csv": ("PSKAT", {"OMRÅDE": ["*"], "SKATPCT": ["KOM", "GRUND", "KIRKE"], "Tid": ["*"]}),
    "bol102_heating.csv": ("BOL102", {"AMT": ["*"], "BEBO": ["1000"], "OPVARMNING": ["*"],
                                      "Tid": LATEST}),
    "bol102_age.csv": ("BOL102", {"AMT": ["*"], "BEBO": ["1000"], "OPFØRELSESÅR": ["*"],
                                  "Tid": LATEST}),
    "frkm126.csv": ("FRKM126", {"KOMMUNEDK": ["*"], "Tid": ["*"]}),
    "uheldk1.csv": ("UHELDK1", {"OMRÅDE": ["*"], "UHELD": ["0"], "Tid": ["(-n+3)"]}),
    "aed16.csv": ("AED16", {"MÆNGDE4": ["140"], "OMRÅDE": ["*"], "Tid": LATEST}),
    "idrfac01.csv": ("IDRFAC01", {"OMRÅDE": ["*"], "IDRFAC": ["*"], "Tid": LATEST}),
    "bygv33.csv": ("BYGV33", {"OMRÅDE": ["*"], "BYGFASE": ["3"], "Tid": ["(-n+4)"]}),
    "tvang3.csv": ("TVANG3", {"OMRÅDE": ["*"], "Tid": LATEST}),
    # Average market value (DKK) of one-family houses (A) and flats in a block of flats (B, "Ejerlejligheder"), by the municipality
    # where the owners live (BOPKOM). Statistics Denmark models it from sales (EJDFOE1, read 17 December 2026).
    "ejdfoe1.csv": ("EJDFOE1", {"VAERDI": ["100"], "BOPKOM": ["*"], "ENHED": ["120"], "EJENTYP": ["A", "B"],
                                "Tid": LATEST}),
    "erhv2.csv": ("ERHV2", {"OMRÅDE": ["*"], "TAL": ["ANSATTE"], "Tid": LATEST}),
    "sundaf01.csv": ("SUNDAF01", {"KOMMUNEDK": ["*"], "BNØGLE": ["0010"], "LIVSKONT": ["2005"],
                                  "KØN": ["00"], "ALDER": ["IALT"], "Tid": LATEST}),
    "straf11.csv": ("STRAF11", {"OMRÅDE": ["*"], "OVERTRÆD": ["TOT", "1320"],
                                "Tid": ["(-n+4)"]}),
    "boern8.csv": ("BOERN8", {"KOMMUNEDK": ["*"], "PASKAT": ["2", "3"], "Tid": LATEST}),
    "kvotien.csv": ("KVOTIEN", {"OMRÅDE": ["*"], "KLASSE": ["0000"], "SKTPE": ["ANTAL1012"],
                                "Tid": LATEST}),
    # Every land-cover class, in km² (8120), in m² per resident (8130) and as the publisher's share of the area
    # (8140, which it works out from areas it rounds only afterwards).
    "arealdk2.csv": ("AREALDK2", {"ARE1": ["TOT", *LAND_COVER], "OMRÅDE": ["*"], "ENHED": ["8120", "8130", "8140"],
                                  "Tid": LATEST}),
    "dnrnuri.csv": ("DNRNURI", {"DATA": ["AL51EFFR"], "INDSEK": ["1430"], "VALUTA": ["Z01"],
                                "LØBETID1": ["ALLE"], "RENTFIX": ["ALLE", "M1A", "S10A"],
                                "LAANSTR": ["ALLE"], "Tid": ["*"]}),
    "dnrentm.csv": ("DNRENTM", {"INSTRUMENT": ["OIBNAA"], "LAND": ["DK"], "OPGOER": ["E"],
                                "Tid": ["*"]}),
    "pris01.csv": ("PRIS01", {"VAREGR": ["000000"], "ENHED": ["100", "300"], "Tid": ["*"]}),
    # Cars owned by households: all of them, and the fully electric ones.
    "bil710.csv": ("BIL710", {"OMRÅDE": ["*"], "EJER": ["1100"], "DRIV": ["20200", "20225"],
                              "Tid": LATEST}),
    "laby51.csv": ("LABY51", {"KOMGRP": ["*"], "BREDHAST": ["105"], "Tid": LATEST}),
    # For the SDG index: relative poverty, life expectancy (five years pooled) and the turnout at
    # the last municipal election (voters, and those who voted).
    "laby07.csv": ("LABY07", {"KOMGRP": ["*"], "ALDER": ["IALT"], "Tid": LATEST}),
    "hisbk.csv": ("HISBK", {"OMRÅDE": ["*"], "KØN": ["TOT"], "Tid": LATEST}),
    "kvstem1.csv": ("KVSTEM1", {"STEMMETYPE": ["TOT", "STEMT"], "OMRÅDE": ["*"], "ALDER": ["TOT"],
                                "Tid": LATEST}),
    # Births, deaths, fertility and young people outside work and school, three years each so that a
    # small municipality's few cases do not swing a figure (vital.py). BEV107 holds the births (B02)
    # and deaths (B03) of every municipality; deaths by age come from FOD207 (the standard for the
    # age adjustment), the total fertility rate from FOD407 (TOT1, per 1,000 women), and NEET4 the
    # people aged 16 to 29 who are not active (10) among all of them (00).
    "bev107_vital.csv": ("BEV107", {"OMRÅDE": ["*"], "BEVÆGELSE": ["B02"], "KØN": ["M", "K"],
                                    "Tid": ["(-n+3)"]}),
    # No sex is asked for, so that the answer holds both together: with the sexes apart the history is over the
    # table's limit of a million cells for one answer.
    "fod207.csv": ("FOD207", {"OMRÅDE": ["*"], "ALDER": DEATH_AGES, "Tid": ["(-n+3)"]}),
    "fod407.csv": ("FOD407", {"OMRÅDE": ["*"], "ALDER": ["TOT1"], "Tid": ["(-n+3)"]}),
    "neet4.csv": ("NEET4", {"STATUSNEET": ["00", "10"], "BOPOMR": ["*"], "KON": ["00"], "ALDER": ["IALT"],
                            "Tid": ["(-n+3)"]}),
    # Work, gender, benefits, wealth, children and immigrants (social.py). RAS200: the employment rate
    # of 16-64 year-olds (BFK) at the end of November, for both sexes and each; INDKP106 again, by sex;
    # LIGEDI2: the women's share (LA2) of the elected (VK) councillors of every age (an election every
    # four years); KY044: persons on cash benefits for a whole year (TAL 2); LABY14 and LABY11: the share
    # with negative net wealth and the age-standardised median net wealth; BU43: children aged 0-17 who
    # receive support; INDOPH1: immigrants on 1 January, all residence permit grounds together.
    "ras200.csv": ("RAS200", {"OMRÅDE": ["*"], "HERKOMST": ["00"], "ALDER": ["16-64"], "KØN": ["TOT", "M", "K"],
                              "BEREGNING": ["BFK"], "Tid": LATEST}),
    "indkp106_sex.csv": ("INDKP106", {"OMRÅDE": ["*"], "ENHED": ["118"], "KOEN": ["M", "K"], "ALDER1": ["00"],
                                      "INDKINTB": ["000"], "Tid": LATEST}),
    "ligedi2.csv": ("LIGEDI2", {"KANDIDAT": ["VK"], "INDIKATOR": ["LA2"], "ALDER": ["TOT"], "KOMK": ["*"],
                                "Tid": LATEST}),
    "ky044.csv": ("KY044", {"TAL": ["2"], "OMRÅDE": ["*"], "Tid": LATEST}),
    "laby14.csv": ("LABY14", {"KOMGRP": ["*"], "ALDER": ["1802"], "Tid": LATEST}),
    "laby11.csv": ("LABY11", {"KOMGRP": ["*"], "ALDERSSTAND": ["3000"], "Tid": LATEST}),
    "bu43.csv": ("BU43", {"OMRÅDE": ["*"], "FORANSTALT": ["IALT"], "ALDER": ["9917"], "Tid": LATEST}),
    "indoph1.csv": ("INDOPH1", {"OPHGR1": ["0000"], "OMRÅDE": ["*"], "Tid": LATEST}),
    # Household waste, every year the tables hold, for the country, the five municipality
    # groups and every municipality (waste.py): tonnes by treatment and waste category, and
    # kilograms per resident.
    "laby24.csv": ("LABY24", {"KOMGRP": ["*"], "BEHANDLING": ["TOT", "GENANV", "FORBRND"],
                              "AFFFRAK": ["TOTHHAFFALD", "A"], "Tid": ["*"]}),
    "laby25.csv": ("LABY25", {"KOMGRP": ["*"], "BNØGLE": ["AFFALDIND"], "Tid": ["*"]}),
    # Every dwelling and holiday home in the building register on 1 January, by use and by
    # whether anyone is registered there, for every year the table holds.
    "bol101_stock.csv": ("BOL101", {"OMRÅDE": ["*"], "BEBO": ["*"], "ANVENDELSE": ["*"],
                                    "Tid": ["*"]}),
}

# The same questions asked for every year, for the trend in the area profile (history.py).
# Every table is asked "from the first period on", so a year that has been published never
# slides out of the window when a new one arrives (a window of the last n periods would drop
# the oldest, and ``history.compare`` rightly refuses a year that vanishes). The first period
# is 2016, or the table's own first where it starts later (checked against StatBank, Dec 2026).
# Population is asked for 1 October (the fourth quarter) of every year since 2016; the
# newest is read from the table's own list when it is fetched (``extract._context``).
HISTORY_PREFIX = "history_"
HISTORY_FIRST = 2016
EVERY_K4 = f"every K4 from {HISTORY_FIRST}"  # a marker, not a StatBank expression
FROM_2016, FROM_2016_Q, FROM_2018 = [f">={HISTORY_FIRST}"], [f">={HISTORY_FIRST}K1"], [">=2018"]
HISTORY_WHEN = {
    "folk1a_ages.csv": [EVERY_K4],
    "indkp106.csv": FROM_2016, "hfudd11.csv": FROM_2016, "afstb4.csv": FROM_2016,
    "bev107.csv": FROM_2016, "kvotien.csv": FROM_2016, "erhv2.csv": FROM_2016,
    "tvang3.csv": FROM_2016, "ejdfoe1.csv": FROM_2016, "bil710.csv": FROM_2018, "laby51.csv": FROM_2016,
    "bol102_heating.csv": FROM_2016, "aed16.csv": FROM_2016, "uheldk1.csv": FROM_2016,
    "straf11.csv": FROM_2016_Q, "bygv33.csv": FROM_2016_Q, "aup01.csv": [">=2017M07"],
    # Pooled over three years, so a figure for 2018 is the first with two years behind it.
    "bev107_vital.csv": FROM_2016, "fod207.csv": FROM_2016, "fod407.csv": FROM_2016, "neet4.csv": FROM_2016,
    # Life expectancy is pooled over five years: every window the table holds, named by its last year.
    "hisbk.csv": ["*"], "laby07.csv": FROM_2016,
    "ras200.csv": FROM_2016, "indkp106_sex.csv": FROM_2016, "ligedi2.csv": [">=2017"],  # an election every four years: 2017, 2021, 2025
    "ky044.csv": FROM_2016,
    "laby14.csv": FROM_2016, "laby11.csv": FROM_2016, "bu43.csv": FROM_2016,
    "indoph1.csv": [f">={HISTORY_FIRST + 1}"],  # 1 January of the next year stands for the year before
}
for _name, _when in HISTORY_WHEN.items():
    _table, _selection = QUERIES[_name]
    QUERIES[HISTORY_PREFIX + _name] = (_table, {**_selection, "Tid": _when})
TABLES = sorted({table for table, _ in QUERIES.values()})

# Figures computed from open map data, once a year or less (scripts/build_environment.py).
ENVIRONMENT = Path(__file__).resolve().parent / "data" / "reference" / "environment.csv"
# Distances from every address to the nearest day care and school (scripts/build_distances.py).
DISTANCES = ENVIRONMENT.with_name("distances.csv")
MAPS = "https://arealdata.miljoeportal.dk"
# Publishers other than Statistics Denmark: the "table" of a measure -> (name, address)
OTHER_SOURCES = {
    "OSM": (mark("OpenStreetMap contributors"), "https://www.openstreetmap.org/copyright"),
    "DMI": (mark("DMI climate data"), "https://www.dmi.dk/friedata/dokumentation/climate-data"),
    "ENERGINET": (mark("Energinet, Energi Data Service"), "https://www.energidataservice.dk"),
    "NATURA": (mark("Danmarks Miljøportal, Natura 2000"), MAPS),
    "PRESERVED": (mark("Danmarks Miljøportal, conservation orders"), MAPS),
    "SEAFLOOD": (mark("State draft sea-flood maps"),
                 "https://www.plandata.dk/vejledning-til-kommuneplaner/klimatilpasning"),
    "PROTECTED": (mark("Danmarks Miljøportal, protected nature (section 3)"), MAPS),
    "AIR": (mark("Aarhus University (DCE), via Danmarks Miljøportal"), MAPS),
    "BATHING": (mark("Danmarks Miljøportal, bathing water"), MAPS),
}


class Indicator(NamedTuple):
    key: str
    domain: str
    label: str
    unit: str
    decimals: int
    table: str
    low: float  # bounds that catch a changed unit or a shifted column
    high: float
    covers: float  # share of the municipalities shown that must have a figure
    help: str


# PSKAT's code for each tax -> our name and the bounds that catch a changed unit.
TAXES = {"GRUND": ("land", 0, 60), "KOM": ("municipal", 15, 35), "KIRKE": ("church", 0.1, 2)}
FIRST_TAX_YEAR = 2007

DOMAINS = {
    "money": mark("Money"),
    "homes": mark("Homes in the area"),
    "people": mark("People"),
    "daily": mark("Daily life and safety"),
    "energy": mark("Energy, cars and internet"),
    "nature": mark("Nature, air and flood risk"),
    "climate": mark("Weather"),
}

INDICATORS = [
    Indicator("income", "money", mark("Average disposable income"), mark("DKK a year"), 0, "INDKP106",
              80_000, 2_000_000, 1.0,
              mark("Income after tax per person aged 15 or over, not per household.")),
    Indicator("unemployment", "money", mark("Unemployment"), mark("% of labour force"), 1, "AUP01",
              0, 40, 1.0, mark("Average of the latest twelve months.")),
    Indicator("jobs", "money", mark("Jobs in the municipality"), mark("per 100 residents"), 0, "ERHV2",
              5, 300, 1.0,
              mark("Jobs located there. A figure above Denmark's means more jobs close to home.")),
    Indicator("municipal_tax", "money", mark("Municipal income tax"), mark("%"), 2, "PSKAT", 15, 35, 1.0,
              mark("The rate the municipality adds to your income tax.")),
    Indicator("land_tax", "money", mark("Land tax rate"), mark("per 1,000 of land value"), 1, "PSKAT",
              0, 60, 1.0,
              mark("Paid every year by the owner on the value of the land, not the building.")),
    Indicator("home_value_house", "homes", mark("Average value of a house"), mark("DKK thousand"), 0, "EJDFOE1",
              300, 30_000, 0.95,
              mark("Statistics Denmark's estimate of what an average one-family house is worth, for houses owned by people who live in the municipality. It is modelled from sales and official valuations, so it is not a price paid. From 2023 it uses the new public valuations, so a change across 2023 is partly a change of basis.")),
    Indicator("home_value_flat", "homes", mark("Average value of a flat (in a block of flats)"), mark("DKK thousand"), 0,
              "EJDFOE1", 200, 20_000, 0.95,
              mark("Statistics Denmark's estimate of what an average flat (in a block of flats) is worth, for flats owned by people who live in the municipality. It is modelled from sales and official valuations, so it is not a price paid. From 2023 it uses the new public valuations, so a change across 2023 is partly a change of basis.")),
    Indicator("district_heating", "homes", mark("Homes with district heating"), mark("% of homes"), 1,
              "BOL102", 0, 100, 1.0,
              mark("Heat piped in from a local plant. As registered by owners, so a recent "
              "change may be missing.")),
    Indicator("oil_gas_heating", "homes", mark("Homes heated by oil or gas"), mark("% of homes"), 1,
              "BOL102", 0, 100, 1.0,
              mark("Their own oil or natural gas boiler. Check what a particular home has: "
              "replacing a boiler is a cost to plan for.")),
    Indicator("old_homes", "homes", mark("Homes built before 1960"), mark("% of homes"), 1, "BOL102",
              0, 100, 1.0,
              mark("Older homes often need more spent on roof, windows, drains and insulation.")),
    Indicator("new_homes", "homes", mark("New homes completed in a year"), mark("per 1,000 residents"), 1,
              "BYGV33", 0, 100, 1.0,
              mark("More building means more to choose from. The newest quarters are often "
              "counted late, so recent figures run low.")),
    Indicator("forced_sales", "homes", mark("Forced sales announced in a year"), mark("per 10,000 residents"),
              1, "TVANG3", 0, 100, 1.0,
              mark("Properties put up for forced auction, a sign that owners are in financial difficulty.")),
    Indicator("population", "people", mark("Residents"), mark("people"), 0, "FOLK1A", 50, 7_000_000, 1.0,
              mark("Latest quarter.")),
    Indicator("population_growth", "people", mark("Population change in five years"), mark("%"), 1, "FOLK1A",
              -40, 80, 1.0, mark("More residents usually means more demand for homes.")),
    Indicator("population_forecast", "people", mark("Expected population change in ten years"), mark("%"), 1,
              "FRKM126", -40, 80, 1.0,
              mark("Statistics Denmark's projection. A growing area tends to keep demand for homes up.")),
    Indicator("under_18", "people", mark("Children under 18"), mark("% of residents"), 1, "FOLK1A", 0, 45, 1.0,
              mark("A sign of how many families live there.")),
    Indicator("over_65", "people", mark("Aged 65 or over"), mark("% of residents"), 1, "FOLK1A", 0, 60, 1.0,
              mark("A sign of how many retired people live there.")),
    Indicator("higher_education", "people", mark("With higher education"), mark("% of those aged 25 to 64"), 1,
              "HFUDD11", 5, 95, 1.0,
              mark("A short, medium or long education after upper secondary school.")),
    Indicator("net_moves", "people", mark("Net moves from the rest of Denmark"),
              mark("per 1,000 residents"), 1, "BEV107", -150, 150, 0.9,
              mark("People moving in minus people moving out, within Denmark, in a year. Above zero, more arrive than leave.")),
    Indicator("commute", "daily", mark("Average distance to work"), mark("km one way"), 1, "AFSTB4",
              1, 150, 1.0, mark("For employed residents.")),
    Indicator("daycare_distance", "daily", mark("Distance to the nearest day care"), mark("km, straight line"),
              1, "OSM", 0.01, 30, 0.4,
              mark("Straight-line distance from an address to the nearest nursery or kindergarten on "
              "the map, averaged over the municipality's postcodes by their residents. Left "
              "out where too few of its day-care units are mapped for the figure to be fair.")),
    Indicator("school_distance", "daily", mark("Distance to the nearest school"), mark("km, straight line"),
              1, "OSM", 0.01, 30, 1.0,
              mark("Straight-line distance from an address to the closest primary and lower secondary "
              "school on the map, averaged over the municipality's postcodes by their "
              "residents. By road it is longer.")),
    Indicator("gp_distance", "daily", mark("Distance to the nearest doctor"), mark("km by road"), 1,
              "SUNDAF01", 0.05, 40, 0.95,
              mark("Average distance by road from residents to the nearest general practitioner (doctor). "
              "Statistics Denmark calls these figures experimental.")),
    Indicator("crime", "daily", mark("Reported offences"), mark("per 1,000 residents a year"), 0, "STRAF11",
              0, 1000, 0.95,
              mark("All offences reported to the police. City centres score high partly because offences "
                   "involving visitors are counted, while visitors are not among the residents.")),
    Indicator("burglary", "daily", mark("Home burglaries"), mark("per 1,000 residents a year"), 1, "STRAF11",
              0, 100, 0.95, mark("Reported burglaries in homes.")),
    Indicator("road_injuries", "daily", mark("Road injuries and deaths"), mark("per 1,000 residents a year"),
              2, "UHELDK1", 0, 20, 1.0,
              mark("Reported to the police, averaged over three years. Counted where it happened, so "
              "areas with motorways and visitors score higher.")),
    Indicator("sports", "daily", mark("Sports facilities"), mark("per 10,000 residents"), 0, "IDRFAC01",
              0, 500, 1.0, mark("Halls, pitches, pools, golf courses and the like.")),
    Indicator("nursing_wait", "daily", mark("Wait for a nursing home place"), mark("days on average"), 0,
              "AED16", 1, 800, 0.8, mark("For those who take the general waiting list.")),
    Indicator("nursery_ratio", "daily", mark("Children per adult in nurseries"), mark("ages 0 to 2"), 1, "BOERN8",
              1, 20, 0.8, mark("Fewer children per adult means more attention for each.")),
    Indicator("kindergarten_ratio", "daily", mark("Children per adult in kindergartens"), mark("ages 3 to 5"), 1,
              "BOERN8", 2, 30, 0.8, mark("Fewer children per adult means more attention for each.")),
    Indicator("class_size", "daily", mark("Pupils per school class"), mark("municipal schools"), 1, "KVOTIEN",
              5, 35, 0.9, mark("Average in the municipal primary and lower secondary schools.")),
    Indicator("electric_cars", "energy", mark("Electric cars"), mark("% of private cars"), 1, "BIL710",
              0.5, 95, 1.0,
              mark("Fully electric cars among those owned by households on 1 January. Plug-in "
              "hybrids are not counted.")),
    Indicator("broadband", "energy", mark("Homes that can get gigabit internet"), mark("% of homes"), 1,
              "LABY51", 0, 100, 1.0,
              mark("A fixed line of 1 gigabit a second is available at the address, whether or not "
              "anyone buys it. Check yours before relying on it.")),
    Indicator("solar_power", "energy", mark("Solar power installed"), mark("kW per 1,000 residents"), 0,
              "ENERGINET", 0, 200_000, 1.0,
              mark("Panels on roofs and in fields together, so one large solar park can give a "
              "rural area far above the rest.")),
    Indicator("wind_power", "energy", mark("Wind turbines on land"), mark("kW per 1,000 residents"), 0,
              "ENERGINET", 0, 200_000, 1.0,
              mark("Capacity of the turbines standing on land. If living near one matters to you, "
              "check the local plan.")),
    Indicator("nature", "nature", mark("Land that is forest, open nature or water"), mark("% of area"), 1,
              "AREALDK2", 0, 90, 1.0,
              mark("Forest, heath, dunes, meadows, bogs, lakes and streams. The sea is not counted.")),
    Indicator("forest", "nature", mark("Land that is forest"), mark("% of area"), 1, "AREALDK2", 0, 80, 1.0,
              mark("Share of the land area covered by forest.")),
    Indicator("natura", "nature", mark("Land in Natura 2000 areas"), mark("% of area"), 1, "NATURA",
              0, 100, 1.0, mark("The EU's network of areas protecting rare habitats and birds.")),
    Indicator("preserved", "nature", mark("Land under a conservation order"), mark("% of area"), 1,
              "PRESERVED", 0, 100, 1.0,
              mark("Protected against building and changes. Orders that only protect the view of "
              "a church are left out.")),
    Indicator("bathing", "nature", mark("Bathing spots with excellent water"), mark("spots"), 0, "BATHING",
              0, 1000, 1.0, mark("Official bathing sites rated excellent.")),
    Indicator("sea_flood", "nature", mark("Land in the 2150 flood zone"), mark("% of area"), 1,
              "SEAFLOOD", 0, 100, 1.0,
              mark("A once-in-100-years storm surge with the sea level of 2150, from the state's "
              "draft map. It is not today's risk. Check the address too.")),
    Indicator("holiday_homes", "homes", mark("Holiday homes"), mark("% of dwellings"), 1, "BOL101", 0, 100, 1.0,
              mark("Holiday cottages and summer houses as a share of all dwellings in the building "
              "register. Many are let out, so the area can be busy in summer and quiet in winter.")),
    Indicator("holiday_lived_in", "homes", mark("Holiday homes with a resident"), mark("% of holiday homes"), 1,
              "BOL101", 0, 100, 0.9,
              mark("Holiday homes where someone is registered as living. It is left out where the "
              "municipality has no holiday homes.")),
    Indicator("empty_homes", "homes", mark("Homes with no one registered"), mark("% of homes"), 1, "BOL101",
              0, 100, 1.0,
              mark("Homes where nobody is registered as living, on 1 January. They can be for sale, "
              "being rebuilt, kept as a second home or standing empty. Holiday homes are not counted.")),
    Indicator("detached_homes", "homes", mark("Detached houses"), mark("% of homes"), 1, "BOL101", 0, 100, 1.0,
              mark("Single-family houses and farmhouses as a share of all homes. Holiday homes are not "
              "counted as homes here.")),
    Indicator("terraced_homes", "homes", mark("Terraced and semi-detached houses"), mark("% of homes"), 1,
              "BOL101", 0, 100, 1.0,
              mark("Row houses, linked and semi-detached houses as a share of all homes.")),
    Indicator("flats", "homes", mark("Flats"), mark("% of homes"), 1, "BOL101", 0, 100, 1.0,
              mark("Homes in buildings with several dwellings, as a share of all homes.")),
    Indicator("pm25", "nature", mark("Fine particles in the air"), mark("µg per m³"), 1, "AIR", 1, 40, 1.0,
              mark("Yearly average (PM2.5), modelled on 1 km squares. It differs little between "
              "municipalities.")),
    Indicator("sealed_land", "nature", mark("Built-up land and roads"), mark("% of area"), 1,
              "AREALDK2", 0.5, 95, 1.0,
              mark("Roads, railways, airports and built-up land (homes with their gardens, and commercial "
              "land) as a share of the municipality's area, from the land-cover map. Gardens count as "
              "built-up, so not all of it is sealed; less of it means more soil that can take rain.")),
    Indicator("intensive_farmland", "nature", mark("Intensively farmed land"), mark("% of area"), 1,
              "AREALDK2", 0, 100, 1.0,
              mark("Fields of annual crops and of orchards or other permanent crops, from the "
              "land-cover map. Pasture and other extensive farmland are not counted.")),
    Indicator("green_per_resident", "nature", mark("Green land for each resident"), mark("m² per resident"), 0,
              "AREALDK2", 0.5, 200_000, 1.0,
              mark("Forest, heath, dunes, meadows and bogs together with sport grounds, cemeteries and "
              "other recreational land, divided by the residents. A large rural municipality has far "
              "more than a city, so read it against similar places.")),
    Indicator("protected_nature", "nature", mark("Land with protected nature"), mark("% of area"), 1,
              "PROTECTED", 0, 100, 1.0,
              mark("Meadows, bogs, heaths, lakes and the like that the Nature Protection Act protects "
              "from change, from the municipalities' own register. The register is guidance: "
              "registrations can change from year to year, so ask the municipality about a given parcel.")),
    Indicator("no2", "nature", mark("Nitrogen dioxide in the air"), mark("µg per m³"), 1, "AIR", 0.5, 60, 1.0,
              mark("Yearly average, modelled on 1 km squares. It comes mostly from traffic, so it is "
              "highest in cities.")),
    Indicator("pm10", "nature", mark("Coarse particles in the air"), mark("µg per m³"), 1, "AIR", 3, 60, 1.0,
              mark("Yearly average of PM10, modelled on 1 km squares. It differs little between "
              "municipalities.")),
    Indicator("n_deposition", "nature", mark("Nitrogen falling on the land"), mark("kg per hectare a year"), 1,
              "AIR", 2, 40, 1.0,
              mark("Nitrogen deposited from the air in 2024, modelled by Aarhus University. Too much "
              "harms heath, bogs and other nature that needs poor soil.")),
    Indicator("heat_pumps", "energy", mark("Homes with a heat pump"), mark("% of homes"), 1, "BOL102", 0, 100, 1.0,
              mark("Homes with a registered resident whose main heating is a heat pump. As registered "
              "by owners, so a recent change may be missing.")),
    Indicator("car_density", "energy", mark("Cars owned by households"), mark("per 1,000 residents"), 0,
              "BIL710", 20, 1000, 1.0,
              mark("Passenger cars owned by households on 1 January, per 1,000 residents. Cars owned "
              "by firms are not counted.")),
    Indicator("life_expectancy", "people", mark("Life expectancy at birth"), mark("years"), 1, "HISBK", 70, 90, 0.9,
              mark("How long a baby born now can expect to live if today's death rates stay the same, "
              "for women and men together, pooled over five years. Left out where Statistics Denmark "
              "publishes no figure.")),
    Indicator("birth_rate", "people", mark("Births"), mark("per 1,000 residents a year"), 1, "BEV107", 2, 30, 0.9,
              mark("Live births relative to the number of residents, averaged over three years. An area with "
                   "many young adults has more births than an older one, which says nothing about how healthy "
                   "it is.")),
    Indicator("fertility", "people", mark("Children per woman"), mark("children"), 2, "FOD407", 0.8, 3.5, 0.9,
              mark("The total fertility rate: how many children a woman would have in her life if each age "
                   "kept the year's birth rate, averaged over three years. Left out where Statistics Denmark "
                   "publishes no figure. About 2.1 keeps a population steady without migration.")),
    Indicator("death_rate", "people", mark("Deaths, adjusted for age"), mark("per 1,000 residents a year"), 1,
              "FOD207", 2, 40, 0.9,
              mark("Deaths relative to the number of residents, averaged over three years and adjusted as if "
                   "every area had the same age mix as the whole country. Without the adjustment, an area with "
                   "many older residents would show more deaths even if it were just as healthy.")),
    Indicator("premature_deaths", "people", mark("Deaths before 70, adjusted for age"),
              mark("per 100,000 residents aged 30-69 a year"), 0, "FOD207", 100, 2500, 0.9,
              mark("Deaths of residents aged 30 to 69 from all causes, averaged over three years and adjusted "
              "for age. A small municipality has few such deaths, so its figure moves from one period to the "
              "next; read the trend rather than one year.")),
    Indicator("neet", "people", mark("Young people not working or studying"), mark("% of those aged 16-29"), 1,
              "NEET4", 1, 60, 0.9,
              mark("Residents aged 16 to 29 who are neither employed nor in education, averaged over three "
              "years. A small municipality has few young people, so its share moves from one period to the next.")),
    Indicator("relative_poverty", "people", mark("Relative poverty"), mark("% of residents"), 1, "LABY07", 0, 30, 1.0,
              mark("Residents in households with less than half of the median income. It is a "
              "comparison with others in Denmark, not a measure of going without.")),
    Indicator("election_turnout", "people", mark("Turnout at the municipal election"), mark("% of voters"), 1,
              "KVSTEM1", 40, 95, 1.0,
              mark("Share of those entitled to vote who voted in the last election to the municipal council.")),
    Indicator("employment_rate", "money", mark("People in work"), mark("% of those aged 16-64"), 1, "RAS200",
              40, 95, 1.0, mark("Employed at the end of November, of all residents aged 16 to 64, whatever their origin.")),
    Indicator("gender_employment_gap", "people", mark("Gap between men's and women's employment"),
              mark("percentage points"), 1, "RAS200", 0, 30, 1.0,
              mark("The difference between the employment rates of men and women aged 16 to 64, whichever is "
                   "higher: zero is parity, and a gap in either direction counts the same.")),
    Indicator("gender_income_gap", "people", mark("Gap between men's and women's income"), mark("% of men's income"), 1,
              "INDKP106", 0, 60, 1.0,
              mark("The gap between the average disposable income of men and of women, as a share of men's. It "
                   "is shown as a size, whichever of the two is higher.")),
    Indicator("women_elected", "people", mark("Women on the municipal council"), mark("% of members elected"), 1,
              "LIGEDI2", 0, 100, 1.0,
              mark("Women's share of the councillors elected at the last municipal election. 50% means equal "
                   "numbers of women and men.")),
    Indicator("cash_benefit_share", "money", mark("Adults on cash benefits"), mark("per 1,000 aged 17-64"), 1, "KY044",
              1, 200, 1.0,
              mark("People on cash benefits, counted in full years (part years added up), per 1,000 residents "
                   "aged 17 to 64.")),
    Indicator("negative_wealth", "money", mark("Residents in debt"), mark("% of those aged 18 or over"), 1, "LABY14",
              0, 40, 1.0, mark("Residents whose debts are larger than everything they own.")),
    Indicator("median_wealth", "money", mark("Typical net wealth"), mark("thousand DKK"), 0, "LABY11",
              -500, 5_000, 1.0,
              mark("The middle resident's assets minus debts, adjusted for the age of the residents.")),
    Indicator("children_support", "people", mark("Children and young people with support"),
              mark("% of those aged 0-17"), 1, "BU43", 0, 30, 1.0,
              mark("Children and young people whom the municipality supports because they are disadvantaged, "
                   "on 31 December.")),
    Indicator("immigrants", "people", mark("Immigrants"), mark("% of residents"), 1, "INDOPH1", 0, 60, 1.0,
              mark("Residents born abroad of parents who are not Danish citizens. Their children born in "
                   "Denmark are not counted.")),
    Indicator("temperature", "climate", mark("Average temperature"), mark("°C"), 1, "DMI", 4, 14, 1.0,
              mark("Day and night, all year, averaged over ten years.")),
    Indicator("rain", "climate", mark("Rain and snow in a year"), mark("mm"), 0, "DMI", 300, 1600, 1.0,
              mark("Average over ten years. More rain puts more strain on roofs, drains and basements.")),
    Indicator("sunshine", "climate", mark("Sunshine in a year"), mark("hours"), 0, "DMI", 900, 2800, 1.0,
              mark("Hours of bright sunshine, averaged over ten years.")),
    Indicator("frost_days", "climate", mark("Days with frost"), mark("days a year"), 0, "DMI", 1, 200, 1.0,
              mark("Days when it freezes at some point, averaged over ten years.")),
    Indicator("summer_days", "climate", mark("Summer days"), mark("days a year above 25°C"), 0, "DMI",
              0, 100, 1.0, mark("Days that get warmer than 25°C, averaged over ten years.")),
]
BY_KEY = {i.key: i for i in INDICATORS}

NEVER_ZERO = {"employment_rate", "cash_benefit_share", "negative_wealth", "children_support", "immigrants", "home_value_house", "home_value_flat", "income", "unemployment", "municipal_tax", "land_tax", "population", "under_18",
              "over_65", "higher_education", "commute", "crime", "nursery_ratio",
              "kindergarten_ratio", "class_size", "gp_distance", "daycare_distance",
              "school_distance", "jobs", "nursing_wait", "pm25",
              "electric_cars", "temperature", "rain", "sunshine", "frost_days", "car_density", "no2", "pm10",
              "n_deposition", "green_per_resident", "sealed_land", "life_expectancy",
              "election_turnout", "birth_rate", "fertility", "death_rate", "premature_deaths"}

RATES = {"ALLE": "mortgage_average", "M1A": "mortgage_variable", "S10A": "mortgage_fixed"}
SERIES = {
    "mortgage_average": (mark("Average rate on new mortgage loans"), "DNRNURI", -5, 25),
    "mortgage_variable": (mark("Rate fixed for up to 1 year"), "DNRNURI", -5, 25),
    "mortgage_fixed": (mark("Rate fixed for over 10 years"), "DNRNURI", -5, 25),
    "policy_rate": (mark("Danmarks Nationalbank's policy rate"), "DNRENTM", -5, 25),
    "inflation": (mark("Consumer prices, change in a year"), "PRIS01", -10, 40),
    "consumer_prices": (mark("Consumer price index"), "PRIS01", 10, 1000),
}


def _read(raw: dict[str, str], name: str) -> pd.DataFrame:
    """One answer as text columns, with ``value`` as a number (".." is missing)."""
    table, selection = QUERIES[name]
    text = raw.get(name, "").lstrip("﻿").lstrip()
    if not text or text.startswith(("<", "{")):
        raise Bad(f"{name} is empty or not a table")
    frame = pd.read_csv(io.StringIO(text), sep=";", dtype=str)
    wanted = [*(c.upper() for c in selection), "INDHOLD"]
    lost = [c for c in wanted if c not in frame.columns]
    if lost:
        raise Bad(f"{name} has lost the column {', '.join(lost)}")
    cells = frame.INDHOLD.fillna("..")
    value = pd.to_numeric(cells.where(cells != ".."), errors="coerce")
    odd = cells[(cells != "..") & value.isna()]
    if len(odd):
        raise Bad(f"{name} holds values that are not numbers: {', '.join(odd.unique()[:5])}")
    if frame.duplicated([c for c in frame.columns if c != "INDHOLD"]).any():
        raise Bad(f"{name} gives a figure twice")
    _check_grid(frame, name, selection)
    frame["value"] = value
    return frame


def _steps(first: str, last: str, only_k4: bool = False) -> list[str]:
    """Every period from ``first`` to ``last`` in the same frequency: 2016, 2016K1, 2017M07."""
    year = int(first[:4])
    if re.fullmatch(r"\d{4}", first):
        return [str(y) for y in range(year, int(last[:4]) + 1)]
    kind = re.fullmatch(r"\d{4}([KM])(\d+)", first)
    if not kind:
        raise Bad(f"cannot tell the frequency of the period {first}")
    if only_k4:
        return [f"{y}K4" for y in range(year, int(last[:4]) + 1)]
    per_year = 4 if kind.group(1) == "K" else 12
    start, end = int(kind.group(2)) - 1, (int(last[:4]) - year) * per_year + int(last[-2:].lstrip("KM") or 0) - 1
    width = 1 if kind.group(1) == "K" else 2
    return [f"{year + n // per_year}{kind.group(1)}{n % per_year + 1:0{width}d}"
            for n in range(start, end + 1)]


EVERY_FOUR_YEARS = {"history_ligedi2.csv"}  # municipal elections: 2017, 2021, 2025


def _check_periods(frame: pd.DataFrame, name: str, wanted: list[str]) -> None:
    """The periods that came back are the periods asked for, with none missing in between."""
    held = sorted(frame.TID.unique())
    asked = re.fullmatch(r"\(-n\+(\d+)\)|\(\d+\)", wanted[0])
    if asked:
        periods = int(asked.group(1) or 1)
        if len(held) != periods:
            raise Bad(f"{name} holds {len(held)} periods, not the {periods} asked for")
    elif wanted == [EVERY_K4] or wanted[0].startswith(">="):
        first = f"{HISTORY_FIRST}K4" if wanted == [EVERY_K4] else wanted[0][2:]
        if not held or held[0] != first:
            raise Bad(f"{name} starts at {held[0] if held else 'nothing'}, not at {first} as asked")
        if name in EVERY_FOUR_YEARS:  # an election every four years: the others are not missing
            expected = [str(y) for y in range(int(first), int(held[-1]) + 1, 4)]
        else:
            expected = _steps(first, held[-1], wanted == [EVERY_K4])
        gone = sorted(set(expected) - set(held))
        if gone:
            raise Bad(f"{name} is missing the periods {', '.join(gone[:5])}")
    elif all(re.fullmatch(r"\d{4}([KM]\d+)?", w) for w in wanted):
        # An explicit list of periods: every one of them must have come back.
        gone = sorted(set(wanted) - set(held))
        if gone:
            raise Bad(f"{name} is missing the periods {', '.join(gone[:5])}")


def _check_grid(frame: pd.DataFrame, name: str, selection: dict[str, list[str]]) -> None:
    """The answer holds every code and period asked for, in every combination.

    Without this, a total made from part of its parts looks like a real, smaller figure.
    """
    for code, wanted in selection.items():
        column = code.upper()
        if code == "Tid":
            _check_periods(frame, name, wanted)
        elif wanted != ["*"]:
            missing = sorted(set(wanted) - set(frame[column]))
            if missing:
                raise Bad(f"{name} is missing {column} {', '.join(missing[:5])}")
    dimensions = [c for c in frame.columns if c != "INDHOLD"]
    if len(frame) != math.prod(frame[c].nunique() for c in dimensions):
        raise Bad(f"{name} has rows missing")


def lost_categories(held: dict[str, str], raw: dict[str, str]) -> list[str]:
    """Codes that a question asking for all of them used to get and no longer does."""
    lost = []
    for name, (_, selection) in QUERIES.items():
        if name not in held or held[name] == raw.get(name):
            continue
        try:
            before = _read(held, name)
        except Bad:  # a damaged copy cannot say what there used to be
            continue
        now = _read(raw, name)
        for code, wanted in selection.items():
            if code != "Tid" and wanted == ["*"]:
                gone = sorted(set(before[code.upper()]) - set(now[code.upper()]))
                if gone:
                    lost.append(f"{name} no longer holds {code.upper()} {', '.join(gone[:4])}")
    return lost


def unknown_columns(raw: dict[str, str]) -> list[str]:
    """Columns an answer has gained: harmless today, worth knowing about."""
    found = []
    for name, (_, selection) in QUERIES.items():
        known = {*(c.upper() for c in selection), "INDHOLD"}
        header = raw[name].lstrip("\ufeff").split("\n", 1)[0].strip().split(";")
        found += [f"{name} has a new column {c}" for c in header if c not in known]
    return found


def check(raw: dict[str, str]) -> None:
    """Raise ``Bad`` unless every answer is there and readable."""
    for name in QUERIES:
        _read(raw, name)
    weather.yearly(raw)
    weather.power(raw)


def _by_area(frame: pd.DataFrame, **chosen) -> pd.Series:
    """The figure per area for the rows matching ``chosen``, summed over other columns.

    An area with any missing part has no total.
    """
    area = next(c for c in ("OMRÅDE", "BOPOMR", "BOPKOM", "KOMMUNEDK", "AMT", "KOMGRP", "KOMK")
                if c in frame.columns)
    for column, wanted in chosen.items():
        wanted = [wanted] if isinstance(wanted, str) else wanted
        frame = frame[frame[column].isin(wanted)]
    grouped = frame.groupby(area).value
    return grouped.sum(min_count=1).where(grouped.count() == grouped.size())


def collected(frame: pd.DataFrame, column: str) -> pd.DataFrame:
    """The rows of the categories that are published for at least one area.

    A publisher can keep a category in a table after it stops counting it (curling halls in
    IDRFAC01): blank everywhere is not a gap in any one place.
    """
    published = frame.groupby(column).value.count()
    return frame[frame[column].isin(published[published > 0].index)]


def _period(frame: pd.DataFrame) -> str:
    """The period a figure covers, as the reader would write it."""
    def plain(code: str) -> str:
        if ":" in code:  # five years pooled: 2021:2025
            return code.replace(":", "-")
        if "K" in code:
            return f"{code[:4]} Q{code[-1]}"
        if "M" in code:
            return f"{code[:4]}-{code[-2:]}"
        return code

    first, last = frame.TID.min(), frame.TID.max()
    return plain(last) if first == last else f"{plain(first)} to {plain(last)}"


# BOL101's building use -> our home type. Cottages are the holiday homes.
HOME_TYPES = {"125": "detached", "130": "terraced", "140": "flats", "150": "student",
              "160": "community", "570": "other", "565": "holiday"}
HOME_STOCK = "fact_home_stock.csv"


def home_stock(raw: dict[str, str], areas: list[str]) -> pd.DataFrame:
    """Dwellings and holiday homes by area, year, type and whether anyone is registered there.

    One row per area, year, type and ``lived_in`` ("yes" or "no"); ``homes`` is the count on
    1 January. A year the publisher leaves out (2021 and 2022) is not here, and a missing
    count is left out, never written as zero.
    """
    frame = _read(raw, "bol101_stock.csv")
    frame = frame[frame["OMRÅDE"].isin(areas)]
    unknown = set(frame.ANVENDELSE) - set(HOME_TYPES)
    if unknown:
        raise Bad(f"bol101_stock.csv has a new use: {', '.join(sorted(unknown))}")
    shaped = pd.DataFrame({
        "area_code": frame["OMRÅDE"], "year": frame.TID.astype(int),
        "type": frame.ANVENDELSE.map(HOME_TYPES),
        "lived_in": frame.BEBO.eq("1000").map({True: "yes", False: "no"}),
        "homes": frame.value,
    })
    grouped = shaped.groupby(["area_code", "year", "type", "lived_in"]).homes
    total = grouped.sum(min_count=1).where(grouped.count() == grouped.size()).dropna()
    return total.astype(int).reset_index().sort_values(
        ["area_code", "year", "type", "lived_in"], ignore_index=True)


def _stock(stock: pd.DataFrame, year: int, *types: str) -> pd.Series:
    part = stock[(stock.year == year) & stock.type.isin(types)]
    return part.groupby("area_code").homes.sum()


def home_shares(stock: pd.DataFrame, year: int) -> dict[str, pd.Series]:
    """The measures drawn from one year of the stock, by area."""
    homes = _stock(stock, year, *(t for t in HOME_TYPES.values() if t != "holiday"))
    holiday = _stock(stock, year, "holiday").reindex(homes.index, fill_value=0)
    lived = stock[(stock.year == year) & (stock.type == "holiday") & (stock.lived_in == "yes")]
    lived = lived.groupby("area_code").homes.sum().reindex(homes.index, fill_value=0)
    empty = stock[(stock.year == year) & (stock.type != "holiday") & (stock.lived_in == "no")]
    empty = empty.groupby("area_code").homes.sum().reindex(homes.index, fill_value=0)
    kind = lambda name: _stock(stock, year, name).reindex(homes.index, fill_value=0) / homes * 100
    return {
        "holiday_homes": holiday / (holiday + homes) * 100,
        "holiday_lived_in": (lived / holiday.where(holiday > 0) * 100),
        "empty_homes": empty / homes * 100,
        "detached_homes": kind("detached"),
        "terraced_homes": kind("terraced"),
        "flats": kind("flats"),
    }


def check_home_stock(stock: pd.DataFrame, municipalities: set[str]) -> None:
    """Every municipality has every year, no count is negative, and the parts add up to Denmark."""
    if (stock.homes < 0).any():
        raise Bad("the home stock holds a negative count")
    years = set(stock.year)
    held = stock[stock.area_code.isin(municipalities)].groupby("area_code").year.apply(set)
    short = [a for a in municipalities if held.get(a, set()) != years]
    if short:
        raise Bad(f"home stock: years missing for {len(short)} municipalities")
    latest = stock[stock.year == stock.year.max()]
    country = latest[latest.area_code == "000"].groupby("type").homes.sum()
    parts = latest[latest.area_code.isin(municipalities)].groupby("type").homes.sum()
    off = [t for t in country.index if parts.get(t) != country[t]]
    if off:
        raise Bad(f"home stock: the municipalities do not add up to Denmark for {', '.join(off)}")
    holiday = country.get("holiday", 0)
    if not 100_000 < holiday < 500_000 or not 2_000_000 < country.drop("holiday").sum() < 4_500_000:
        raise Bad(f"home stock: Denmark has {holiday:,} holiday homes, not plausible")


HOME_STOCK_REWRITTEN = 0.05  # share of settled counts that may change without a person's yes


def compare_home_stock(held: pd.DataFrame, stock: pd.DataFrame, accept: bool = False) -> pd.DataFrame:
    """A count that has been published stays; return the ones that changed."""
    keys = ["area_code", "year", "type", "lived_in"]
    both = held.merge(stock, on=keys, how="left", suffixes=("_old", ""))
    gone = both[both.homes.isna()]
    changed = both[both.homes.notna() & (both.homes != both.homes_old)]
    if len(gone) and not accept:
        first = gone.iloc[0]
        raise Bad(f"home stock: {len(gone)} published counts are gone, e.g. {first.type} in "
                  f"area {first.area_code} for {first.year}")
    if len(changed) > HOME_STOCK_REWRITTEN * len(held) and not accept:
        raise Bad(f"home stock: {len(changed)} of {len(held)} published counts changed")
    listed = pd.concat([changed, gone])  # a count that is gone has an empty new value
    return _revisions(HOME_STOCK, zip(
        listed.area_code, listed.year, listed.type + "_" + listed.lived_in,
        listed.homes_old, listed.homes))


REGION_CODES = ["081", "082", "083", "084", "085"]


def placed(count: pd.Series) -> pd.Series:
    """Denmark as the sum of its five regions, for a count the police also book to no municipality ("998" in
    STRAF11, about one offence in ten): a rate set beside the municipalities' rates counts what they count."""
    regions = count.reindex(REGION_CODES)
    count = count.copy()
    count["000"] = regions.sum() if regions.notna().all() else float("nan")
    return count


def area_indicators(raw: dict[str, str], areas: list[str]) -> pd.DataFrame:
    """One row per area and indicator that has a figure: area_code, indicator, period, value."""
    t = {name.removesuffix(".csv"): _read(raw, name) for name in QUERIES
         if not name.startswith(HISTORY_PREFIX)}
    ages = t["folk1a_ages"]
    people = _by_area(ages, ALDER="IALT")
    years = pd.to_numeric(ages.ALDER, errors="coerce")
    share = lambda rows: _by_area(ages[rows], ALDER=ages.ALDER[rows].unique().tolist()) / people * 100
    per_1000 = lambda count: count / people * 1000
    # A year's count is divided by the residents at the end of that year, as in its trend; the newest quarter's
    # residents would set 2024's jobs against the end of 2026.
    yearly_people = {tid[:4]: _by_area(part, ALDER="IALT")
                     for tid, part in _read(raw, HISTORY_PREFIX + "folk1a_ages.csv").groupby("TID")}
    of_its_year = lambda frame: yearly_people[str(frame.TID.max())[:4]]
    quarters = t["folk1a_quarters"]
    january = {tid[:4]: _by_area(part, ALDER="IALT") for tid, part in quarters.groupby("TID") if tid.endswith("K1")}
    on_1_january = lambda frame: january[str(frame.TID.max())[:4]]   # a count taken on 1 January of its year

    land = t["arealdk2"]
    in_km2 = land[land.ENHED == "8120"]
    area_of = {code: _by_area(in_km2, ARE1=code) for code in ("TOT", *LAND_COVER)}
    # The table has no figure for the whole country; its five regions add up to it.
    for code, series in area_of.items():
        regions = series.reindex(REGION_CODES)
        if "000" not in series.index and regions.notna().all():
            area_of[code] = pd.concat([series, pd.Series({"000": regions.sum()})])
    nature = sum(area_of[code] for code in NATURE) / area_of["TOT"] * 100
    share_of_land = lambda codes: sum(area_of[code] for code in codes) / area_of["TOT"] * 100
    # The table's own figure per resident (m² per resident), each class counted by the publisher.
    per_resident = land[(land.ENHED == "8130") & land.ARE1.isin(GREEN)]
    green = _by_area(per_resident, ARE1=GREEN)

    education = t["hfudd11"]
    tax = t["pskat"][t["pskat"].TID == t["pskat"].TID.max()]
    heating, age = t["bol102_heating"], t["bol102_age"]
    built = pd.to_numeric(age["OPFØRELSESÅR"].str.extract(r"(\d{4})$")[0], errors="coerce")
    old = age[built < 1960]["OPFØRELSESÅR"].unique().tolist()
    share_of = lambda frame, column, codes: (
        _by_area(frame, **{column: codes}) / _by_area(frame) * 100
    )
    series = {
        "income": (_by_area(t["indkp106"]), t["indkp106"]),
        "unemployment": (t["aup01"].groupby("OMRÅDE").value.mean(), t["aup01"]),
        "municipal_tax": (_by_area(tax, SKATPCT="KOM"), tax),
        "land_tax": (_by_area(tax, SKATPCT="GRUND"), tax),
        "district_heating": (share_of(heating, "OPVARMNING", ["FJ"]), heating),
        "oil_gas_heating": (share_of(heating, "OPVARMNING", ["CO", "CN"]), heating),
        "old_homes": (share_of(age, "OPFØRELSESÅR", old), age),
        "gp_distance": (_by_area(t["sundaf01"]), t["sundaf01"]),
        "population": (people, ages),
        "population_growth": ((people / _by_area(t["folk1a_before"]) - 1) * 100, ages),
        "under_18": (share(years < 18), ages),
        "over_65": (share(years >= 65), ages),
        "higher_education": (
            _by_area(education, HFUDD=HIGHER) / _by_area(education, HFUDD="TOT") * 100,
            education,
        ),
        "net_moves": (_by_area(t["bev107"]) / of_its_year(t["bev107"]) * 1000, t["bev107"]),
        "commute": (_by_area(t["afstb4"]), t["afstb4"]),
        "crime": (per_1000(placed(_by_area(t["straf11"], OVERTRÆD="TOT"))), t["straf11"]),
        "burglary": (per_1000(placed(_by_area(t["straf11"], OVERTRÆD="1320"))), t["straf11"]),
        "nursery_ratio": (_by_area(t["boern8"], PASKAT="2"), t["boern8"]),
        "kindergarten_ratio": (_by_area(t["boern8"], PASKAT="3"), t["boern8"]),
        "class_size": (_by_area(t["kvotien"]), t["kvotien"]),
        "nature": (nature, land),
        # The publisher's own share: from its rounded km² Copenhagen's forest came out at 1.9%, it publishes 1.8%
        # (22 Dec 2026). The country, which the table does not hold, is worked out from its regions' areas.
        "forest": (_by_area(land[land.ENHED == "8140"], ARE1="E").combine_first(area_of["E"] / area_of["TOT"] * 100),
                   land),
        "sealed_land": (share_of_land(SEALED), land),
        "intensive_farmland": (share_of_land(INTENSIVE), land),
        "green_per_resident": (green, land),
        "heat_pumps": (share_of(heating, "OPVARMNING", ["VP"]), heating),
    }
    forecast = t["frkm126"]
    # The projection lists every municipality but no total, so Denmark is their sum.
    every = forecast.groupby("TID").value
    whole = every.sum().where(every.count() == forecast.KOMMUNEDK.nunique()).reset_index()
    forecast = pd.concat([forecast, whole.assign(KOMMUNEDK="000")], ignore_index=True)
    first = int(forecast.TID.min())
    ten_on = {year: _by_area(forecast[forecast.TID == str(year)]) for year in (first, first + 10)}
    injuries = t["uheldk1"]
    series |= {
        "jobs": (_by_area(t["erhv2"]) / of_its_year(t["erhv2"]) * 100, t["erhv2"]),
        "new_homes": (per_1000(_by_area(t["bygv33"])), t["bygv33"]),
        "forced_sales": (_by_area(t["tvang3"]) / of_its_year(t["tvang3"]) * 10_000, t["tvang3"]),
        "home_value_house": (_by_area(t["ejdfoe1"], EJENTYP="A") / 1000, t["ejdfoe1"]),
        "home_value_flat": (_by_area(t["ejdfoe1"], EJENTYP="B") / 1000, t["ejdfoe1"]),
        "population_forecast": (
            (ten_on[first + 10] / ten_on[first] - 1) * 100,
            forecast[forecast.TID.isin([str(first), str(first + 10)])],
        ),
        "road_injuries": (per_1000(_by_area(injuries) / injuries.TID.nunique()), injuries),
        "sports": (_by_area(collected(t["idrfac01"], "IDRFAC")) / people * 10_000, t["idrfac01"]),
        "nursing_wait": (_by_area(t["aed16"]), t["aed16"]),
    }
    cars = t["bil710"]
    series |= {
        "electric_cars": (
            _by_area(cars, DRIV="20225") / _by_area(cars, DRIV="20200") * 100, cars),
        "broadband": (_by_area(t["laby51"]), t["laby51"]),
        "car_density": (_by_area(cars, DRIV="20200") / on_1_january(cars) * 1000, cars),
        "life_expectancy": (_by_area(t["hisbk"]), t["hisbk"]),
        "relative_poverty": (_by_area(t["laby07"]), t["laby07"]),
        "election_turnout": (_by_area(t["kvstem1"], STEMMETYPE="STEMT")
                             / _by_area(t["kvstem1"], STEMMETYPE="TOT") * 100, t["kvstem1"]),
    }
    import vital  # late, because vital reads this module's helpers
    now = {"births": t["bev107_vital"], "deaths": t["fod207"], "fertility": t["fod407"], "neet": t["neet4"]}
    for key, values in vital.latest(now, _read(raw, HISTORY_PREFIX + "folk1a_ages.csv")).items():
        series[key] = (values, now[{"birth_rate": "births", "death_rate": "deaths", "premature_deaths": "deaths",
                                    "fertility": "fertility", "neet": "neet"}[key]])
    import social  # late, for the same reason
    frames = {"employment": t["ras200"], "income_sex": t["indkp106_sex"], "women": t["ligedi2"], "cash": t["ky044"],
              "negative_wealth": t["laby14"], "wealth": t["laby11"], "support": t["bu43"], "immigrants": t["indoph1"]}
    for key, values in social.latest(frames, _read(raw, HISTORY_PREFIX + "folk1a_ages.csv")).items():
        series[key] = (values, frames[social.SOURCE[key]])
    stock = home_stock(raw, areas)
    year = int(stock.year.max())
    series |= {key: (values, str(year)) for key, values in home_shares(stock, year).items()}
    series |= weather.indicators(raw, people)
    mapped = pd.concat([pd.read_csv(path, dtype={"area_code": str, "period": str})
                        for path in (ENVIRONMENT, DISTANCES)], ignore_index=True)
    for key, part in mapped.groupby("indicator"):
        series[key] = (part.set_index("area_code").value, str(part.period.iloc[0]))
    rows = []
    for indicator in INDICATORS:
        values, source = series[indicator.key]
        values = values.reindex(areas).dropna()
        # StatBank writes 0 where a figure does not apply (a region levies no municipal
        # tax; a place with no nursery has no ratio). For these measures 0 cannot be real.
        if indicator.key in NEVER_ZERO:
            values = values[values > 0]
        rows.append(pd.DataFrame({
            "area_code": values.index,
            "indicator": indicator.key,
            "period": source if isinstance(source, str) else _period(source),
            "value": values.round(3).to_numpy(),
        }))
    return pd.concat(rows, ignore_index=True)


def tax_rates(raw: dict[str, str], areas: list[str]) -> pd.DataFrame:
    """Tax rates by area and year: area_code, tax, year, rate.

    StatBank writes 0 for a year in which an area had no such tax (a region, or one that
    did not exist yet). No municipality has a rate of zero, so those are left out.
    """
    raw_tax = _read(raw, "pskat.csv")
    raw_tax = raw_tax[raw_tax["OMRÅDE"].isin(areas) & (raw_tax.value > 0)]
    frame = pd.DataFrame({
        "area_code": raw_tax["OMRÅDE"],
        "tax": raw_tax.SKATPCT.map({code: name for code, (name, _, _) in TAXES.items()}),
        "year": raw_tax.TID.astype(int),
        "rate": raw_tax.value,
    })
    return frame.sort_values(["area_code", "tax", "year"], ignore_index=True)


def check_taxes(taxes: pd.DataFrame, municipalities: set[str]) -> None:
    """Every municipality has every year's rates, and every rate is plausible."""
    years = set(range(FIRST_TAX_YEAR, int(taxes.year.max()) + 1))
    for name, low, high in TAXES.values():
        part = taxes[taxes.tax == name]
        bad = part[(part.rate < low) | (part.rate > high)]
        if len(bad):
            raise Bad(f"{name} tax: {bad.rate.iloc[0]} for area {bad.area_code.iloc[0]} "
                      f"in {bad.year.iloc[0]} is outside {low} to {high}")
        held = part[part.area_code.isin(municipalities)].groupby("area_code").year.apply(set)
        short = [a for a in municipalities if held.get(a, set()) != years]
        if short:
            raise Bad(f"{name} tax: years missing for {len(short)} municipalities")


# The largest move from one year to the next that is published without a person's yes.
TAX_STEP = {"municipal": 3.0, "land": 10.0, "church": 0.5}


def _revisions(table: str, rows) -> pd.DataFrame:
    """Rows for revisions.csv: (area_code, period, measure, old, new)."""
    frame = pd.DataFrame(rows, columns=["area_code", "year", "measure", "old", "new"])
    return frame.assign(table=table)


def compare_taxes(held: pd.DataFrame, taxes: pd.DataFrame, accept: bool = False) -> pd.DataFrame:
    """A rate that has been set does not change or disappear; return what did.

    A new year's rate may not leap from the year before.
    """
    both = held.merge(taxes, on=["area_code", "tax", "year"], how="left", suffixes=("_old", ""))
    gone = both[both.rate.isna()]
    changed = both[(both.rate - both.rate_old).abs() > 0.005]
    if (len(gone) or len(changed)) and not accept:
        example = changed.iloc[0] if len(changed) else gone.iloc[0]
        raise Bad(f"tax history rewritten: {len(gone)} rates gone, {len(changed)} changed, e.g. "
                  f"{example.tax} tax in area {example.area_code} for {example.year}: "
                  f"{example.rate_old} to {example.rate}")
    ordered = taxes.sort_values("year")
    step = ordered.rate - ordered.groupby(["area_code", "tax"]).rate.shift()
    leap = ordered[(ordered.year > held.year.max()) & (step.abs() > ordered.tax.map(TAX_STEP))]
    if len(leap) and not accept:
        first = leap.iloc[0]
        raise Bad(f"{first.tax} tax in area {first.area_code} leaps to {first.rate} in {first.year}")
    listed = pd.concat([changed, gone])  # a rate that is gone has an empty new value
    return _revisions("fact_tax_rates.csv", zip(
        listed.area_code, listed.year, listed.tax, listed.rate_old, listed.rate))


def economy(raw: dict[str, str]) -> pd.DataFrame:
    """National rates and inflation by month: series, month, value."""
    loans = _read(raw, "dnrnuri.csv")
    policy = _read(raw, "dnrentm.csv")
    prices = _read(raw, "pris01.csv")
    parts = [(name, loans[loans.RENTFIX == code]) for code, name in RATES.items()]
    parts += [
        ("policy_rate", policy),
        ("inflation", prices[prices.ENHED == "300"]),
        ("consumer_prices", prices[prices.ENHED == "100"]),
    ]
    frames = [
        pd.DataFrame({
            "series": name,
            "month": part.TID.str.replace("M", "-", regex=False),
            "value": part.value,
        }).dropna()
        for name, part in parts
    ]
    return pd.concat(frames).sort_values(["series", "month"], ignore_index=True)


def check_tables(areas: pd.DataFrame, national: pd.DataFrame, municipalities: set[str]) -> None:
    """Every indicator covers enough municipalities and every figure is plausible."""
    for i in INDICATORS:
        part = areas[areas.indicator == i.key]
        found = len(municipalities & set(part.area_code))
        if found < i.covers * len(municipalities):
            raise Bad(f"{i.key}: figures for only {found} of {len(municipalities)} municipalities")
        bad = part[(part.value < i.low) | (part.value > i.high)]
        if len(bad):
            raise Bad(f"{i.key}: {bad.value.iloc[0]} for area {bad.area_code.iloc[0]} "
                      f"is outside {i.low} to {i.high}")
    for name, (_, _, low, high) in SERIES.items():
        part = national[national.series == name]
        if len(part) < 24:
            raise Bad(f"{name}: only {len(part)} months")
        bad = part[(part.value < low) | (part.value > high)]
        if len(bad):
            raise Bad(f"{name}: {bad.value.iloc[0]} in {bad.month.iloc[0]} "
                      f"is outside {low} to {high}")


# Measures that are positive levels: the typical municipality cannot move far in one step.
# (A change, a count of rare events or the fast-growing share of electric cars can, so
# those are left to their bounds.)
LEVELS = NEVER_ZERO - {"electric_cars", "frost_days"}
SAME_PERIOD = (0.9, 1.1)   # the median new / old when a figure is restated
NEW_PERIOD = (0.67, 1.5)   # and when it moves on to a newer period


def compare(held_areas: pd.DataFrame, areas: pd.DataFrame,
            held_national: pd.DataFrame, national: pd.DataFrame,
            municipalities: set[str], accept: bool = False) -> pd.DataFrame:
    """Nothing published may disappear, move back in time or be quietly rewritten.

    Returns the restated figures, old and new.
    """
    both = held_areas.merge(areas, on=["area_code", "indicator"], how="left", suffixes=("_old", ""))
    both = both[both.indicator.isin(BY_KEY)]  # a measure we have retired is not a loss
    gone = both[both.value.isna()]
    # Some small municipalities report some measures only now and then; the coverage rule
    # limits how many. A region, the country or a measure everyone has may not vanish.
    patchy = gone.area_code.isin(municipalities) & gone.indicator.map(
        lambda key: BY_KEY[key].covers < 1).astype(bool)
    serious = gone[~patchy]
    if len(serious) and not accept:
        first = serious.iloc[0]
        raise Bad(f"{len(serious)} published area figures are now missing, e.g. "
                  f"{first.indicator} for area {first.area_code}")
    old_periods = held_areas.groupby("indicator").period.max()
    new_periods = areas.groupby("indicator").period.max()
    for key, period in old_periods.items():
        # A month published before it had ended was provisional (Energinet, 18 December 2026); a finished month replaces it.
        provisional = bool(re.fullmatch(r"\d{4}-\d{2}", str(period))) and str(period) >= dt.date.today().strftime("%Y-%m")
        if key in new_periods and new_periods[key] < period and not provisional:
            raise Bad(f"{key} now ends on {new_periods[key]}, older than the published {period}")

    here = both.dropna(subset=["value"])
    for key, part in here[here.indicator.isin(LEVELS) & (here.value_old > 0)].groupby("indicator"):
        ratio = float((part.value / part.value_old).median())
        low, high = SAME_PERIOD if (part.period == part.period_old).all() else NEW_PERIOD
        if not low <= ratio <= high and not accept:
            raise Bad(f"{key}: the typical figure is {ratio:.2f} times what is published")
    restated = here[(here.period == here.period_old) & ((here.value - here.value_old).abs() > 0.005)]
    # A provisional month replaced by a finished one is a correction too, listed under the finished month.
    old_text = here.period_old.astype(str)
    replaced = here[old_text.str.fullmatch(r"\d{4}-\d{2}") & (old_text >= dt.date.today().strftime("%Y-%m"))
                    & (here.period.astype(str) < old_text) & ((here.value - here.value_old).abs() > 0.005)]
    # A figure that is gone (also a small municipality's now and then) has an empty new value.
    listed = pd.concat([restated, replaced, gone.assign(period=gone.period_old)])
    found = [_revisions("fact_area_indicators.csv", zip(
        listed.area_code, listed.period, listed.indicator, listed.value_old, listed.value))]

    for name, part in held_national.groupby("series"):
        new = national[national.series == name]
        if len(new) < len(part) or new.month.max() < part.month.max():
            raise Bad(f"{name} is shorter or older than what is published")
        months = part.merge(new, on="month", suffixes=("_old", ""))
        moved = (months.value - months.value_old).abs()
        changed = months[moved > 0.005]
        # An index moves in per cent, a rate or inflation in points.
        large = moved / months.value_old.abs() > 0.02 if name == "consumer_prices" else moved > 1
        if (large.any() or len(changed) > 0.1 * len(months)) and not accept:
            raise Bad(f"{name}: {len(changed)} published months have changed, by up to "
                      f"{moved.max():.2f}")
        found.append(_revisions("fact_economy.csv", zip(
            ["000"] * len(changed), changed.month, [name] * len(changed),
            changed.value_old, changed.value)))
    return pd.concat(found, ignore_index=True)


def dictionary() -> pd.DataFrame:
    """The indicators and what they mean, for the page."""
    columns = ["key", "domain", "label", "unit", "decimals", "table", "help"]
    return pd.DataFrame([{c: getattr(i, c) for c in columns} for i in INDICATORS])
