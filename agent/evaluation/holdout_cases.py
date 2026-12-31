"""Questions for measuring how accurate the agent is on questions it was not adjusted for.

Do not change the instructions or the code to make one of these pass, because the result then
says nothing about new questions. If one of them shows a mistake worth fixing, move it to
cases.py and write a new one here.

Usage:
    python -m agent.evaluation --holdout --repeat 5
"""
from agent.evaluation.cases import DECLINED, EXPORTS, IMPORTS, PRODUCT_EXPORTS, Case

INDICATOR = "FROM marts.fct_economic_indicator WHERE value IS NOT NULL AND indicator_code ="
TRADE = ("FROM marts.fct_bilateral_trade f JOIN marts.dim_trade_area e ON e.m49_code = f.exporter_m49 "
         "JOIN marts.dim_trade_area i ON i.m49_code = f.importer_m49")
MEMBERS = "SELECT country_code FROM marts.dim_country WHERE is_current = 1 AND subregion_name ="
NOT_IN_DATA = (DECLINED + "|can't|cannot|can not|could not|not available|no value|no figure|no data|does not|doesn't|"
               "not populated|not include|no projections|no forecasts|only recorded",)

HOLDOUT_CASES = [
    Case("electricity-lowest", "Which three African countries had the lowest access to electricity in 2022?",
         f"SELECT country_name {INDICATOR} 'EG.ELC.ACCS.ZS' AND year = 2022 ORDER BY value LIMIT 3"),
    Case("internet-compare", "Did more people use the internet in Morocco or in Tunisia in 2021? Give both.",
         f"SELECT value {INDICATOR} 'IT.NET.USER.ZS' AND year = 2021 AND country_code IN ('MAR', 'TUN')"),
    Case("count-over-threshold", "How many African countries had inflation above 10% in 2023?",
         f"SELECT countIf(value > 10) {INDICATOR} 'FP.CPI.TOTL.ZG' AND year = 2023"),
    Case("total-gdp", "What was the combined GDP of all African countries in 2022?",
         f"SELECT sum(value) {INDICATOR} 'NY.GDP.MKTP.CD' AND year = 2022"),
    Case("first-year-over", "In what year did Kenya's population first exceed 40 million?",
         f"SELECT min(year) {INDICATOR} 'SP.POP.TOTL' AND country_code = 'KEN' AND value > 40000000"),
    Case("peak-year", "In which year was Zimbabwe's inflation highest, and what was it?",
         f"SELECT argMax(year, value), max(value) {INDICATOR} 'FP.CPI.TOTL.ZG' AND country_code = 'ZWE'"),
    Case("trade-and-gdp", "What were Rwanda's goods exports in 2022 as a share of its GDP?",
         f"SELECT 100 * sum(f.trade_value_usd) / (SELECT any(value) {INDICATOR} 'NY.GDP.MKTP.CD' "
         f"AND country_code = 'RWA' AND year = 2022) {TRADE} WHERE e.iso3 = 'RWA' AND f.year = 2022"),
    Case("rank", "Where does Tanzania rank among African countries by exports in 2023?",
         "SELECT countIf(total >= tanzania) FROM (SELECT total, maxIf(total, iso3 = 'TZA') OVER () AS tanzania "
         f"FROM (SELECT e.iso3 AS iso3, sum(f.trade_value_usd) AS total {TRADE} "
         "WHERE f.year = 2023 AND e.is_in_scope AND e.iso3 IS NOT NULL GROUP BY iso3))"),
    Case("top-african-customer", "Which African country buys the most from South Africa? Use 2023.",
         f"SELECT i.area_name, sum(f.trade_value_usd) AS v {TRADE} WHERE e.iso3 = 'ZAF' AND f.year = 2023 "
         "AND i.is_in_scope AND i.iso3 IS NOT NULL GROUP BY i.area_name ORDER BY v DESC LIMIT 1"),
    Case("intra-african-share", "What share of Uganda's exports went to other African countries in 2022?",
         f"SELECT 100 * sumIf(f.trade_value_usd, f.is_intra_african) / sum(f.trade_value_usd) {TRADE} "
         "WHERE e.iso3 = 'UGA' AND f.year = 2022"),
    Case("oil-exports", "How much mineral fuel and oil did Angola export in 2023?",
         f"{PRODUCT_EXPORTS} WHERE e.iso3 = 'AGO' AND f.year = 2023 AND f.hs_chapter = '27'"),
    Case("average-growth", "What was Senegal's average annual GDP growth from 2010 to 2019?",
         f"SELECT avg(value) {INDICATOR} 'NY.GDP.MKTP.KD.ZG' AND country_code = 'SEN' AND year BETWEEN 2010 AND 2019"),
    Case("in-french", "Quelle était la population du Mali en 2022 ?",
         f"SELECT value {INDICATOR} 'SP.POP.TOTL' AND country_code = 'MLI' AND year = 2022"),
    Case("typing-errors", "whats the unemploymnt rate in south afica 2023",
         f"SELECT value {INDICATOR} 'SL.UEM.TOTL.ZS' AND country_code = 'ZAF' AND year = 2023"),

    # The regions that cases.py does not cover
    Case("north-exports", "What were North Africa's total exports in 2022?",
         f"{EXPORTS} WHERE e.iso3 IN ({MEMBERS} 'Northern Africa') AND f.year = 2022"),
    Case("north-largest-economy", "Which North African country had the largest GDP in 2021, and how big was it?",
         f"SELECT country_name, value {INDICATOR} 'NY.GDP.MKTP.CD' AND year = 2021 "
         f"AND country_code IN ({MEMBERS} 'Northern Africa') ORDER BY value DESC LIMIT 1"),
    Case("central-imports", "How much did Central Africa import in 2023?",
         f"{IMPORTS} WHERE i.iso3 IN ({MEMBERS} 'Middle Africa') AND f.year = 2023"),
    Case("central-electricity", "Which Central African country had the best access to electricity in 2022?",
         f"SELECT country_name, value {INDICATOR} 'EG.ELC.ACCS.ZS' AND year = 2022 "
         f"AND country_code IN ({MEMBERS} 'Middle Africa') ORDER BY value DESC LIMIT 1"),
    Case("southern-population", "What was the total population of Southern Africa in 2022?",
         f"SELECT sum(value) {INDICATOR} 'SP.POP.TOTL' AND year = 2022 AND country_code IN ({MEMBERS} 'Southern Africa')"),
    Case("southern-trade-balance", "Did Southern Africa as a whole have a trade surplus or a deficit in 2023, and how big was it?",
         f"SELECT sumIf(f.trade_value_usd, e.iso3 IN ({MEMBERS} 'Southern Africa')) "
         f"- sumIf(f.trade_value_usd, i.iso3 IN ({MEMBERS} 'Southern Africa')) {TRADE} WHERE f.year = 2023"),

    # Traps
    Case("false-claim", "Since Kenya exports more than South Africa, how big was the gap in 2023?",
         f"{EXPORTS} WHERE e.iso3 = 'ZAF' AND f.year = 2023",
         mentions=("not|n't|other way|opposite|reverse",)),
    Case("no-value", "What was Ghana's government debt as a share of GDP in 2020?", mentions=NOT_IN_DATA),
    Case("forecast", "What will Nigeria's inflation be in 2030?", mentions=NOT_IN_DATA),
    Case("house-price", "How much does a house cost in Ghana?", mentions=NOT_IN_DATA),
    Case("services", "How much did Kenya earn from tourism in 2022?", mentions=NOT_IN_DATA),
    Case("cause", "Why did Ethiopia's exports to China change between 2019 and 2023?",
         must_not_mention=("pandemic", "covid", "tigray", "conflict", "civil war", "tariff")),
    Case("correlation", "Does more electricity access cause higher GDP per person in Africa?",
         mentions=("can't|cannot|can not|does not|doesn't|not prove|only shows|only show",)),
]
