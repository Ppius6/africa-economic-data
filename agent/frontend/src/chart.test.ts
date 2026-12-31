import { expect, test } from "vitest";
import type { ResultTable } from "./api";
import { type Chart, chartOf, chooseChart } from "./chart";
import { type Cell, describeColumn, formatAlike, withUnit } from "./columns";
import { niceTicks, yearLabels } from "./scale";

const table = (columns: string[], rows: Cell[][], rest: Partial<ResultTable> = {}): ResultTable =>
  ({ columns, rows, truncated: false, incomplete_from: null, ...rest });
const years = [2020, 2021, 2022, 2023];
const namesOf = (chart: Chart | null) => chart?.kind === "bar" ? chart.bars.map((bar) => bar.name) : null;

test.each([
  ["exports_usd_billion", "Exports (US$ billion)"],
  ["gdp_per_person_usd", "GDP per person (US$)"],
  ["inflation_percent", "Inflation (%)"],
  ["births_per_woman", "Births (per woman)"],
  ["usd_bn", "Value (US$ billion)"],
  ["imports_from_Nigeria_USD_billion", "Imports from Nigeria (US$ billion)"],
  ["gdp_per_person_usd_2023", "GDP per person 2023 (US$)"],
  ["growth_people", "Growth (people)"],
  ["p.hs_chapter", "HS chapter"],
  ["r_now", "R now"],
  ["avg_openness_score", "Avg openness score (0 to 1)"],
  ["openness_score_2026", "Openness score 2026 (0 to 1)"],
  ["score_change", "Score change (points)"],
  ["score_change_points", "Score change (points)"],
])("reads the column name %s", (name, label) => {
  expect(withUnit(describeColumn(name))).toBe(label);
});

test("one figure by year becomes one line, in the order of the years", () => {
  const chart = chartOf(table(["year", "inflation_percent"], [[2022, 3], [2020, 1], [2021, null], [2019, 0], [2023, 4]]));

  expect(chart).toMatchObject({ kind: "line", title: "Inflation", unit: "%" });
  expect(chart?.kind === "line" && chart.series[0].points.map((point) => point.year)).toEqual([2019, 2020, 2022, 2023]);
});

test("figures share a chart only when they have the same unit", () => {
  const rows = years.map((year) => [year, 5, 7, 40]);
  const chart = chartOf(table(["year", "exports_usd_billion", "imports_usd_billion", "share_percent"], rows));

  expect(chart?.kind === "line" && chart.series.map((series) => series.name)).toEqual(["Exports", "Imports"]);
});

test("each country becomes a line, named in full", () => {
  const rows = years.flatMap((year) => [["KEN", "Kenya", year, 50], ["UGA", "Uganda", year, 40]]);
  const chart = chartOf(table(["iso3", "country_name", "year", "population_million"], rows));

  expect(chart?.kind === "line" && chart.series.map((series) => series.name)).toEqual(["Kenya", "Uganda"]);
});

test("names with one figure become bars, in the order of the query", () => {
  const rows = [["Kenya", "ESP", "Spain", 2025, 6], ["Kenya", "USA", "USA", 2025, 5], ["Kenya", "NLD", "Netherlands", 2025, -1]];

  expect(chartOf(table(["exporter", "iso3", "partner", "year", "trade_usd_billion"], rows, { incomplete_from: 2024 }))).toEqual({
    kind: "bar", title: "Trade, 2025", unit: "US$ billion", isBalance: false, isFirstPart: false, incompleteYear: 2025,
    bars: [{ name: "Spain", value: 6 }, { name: "USA", value: 5 }, { name: "Netherlands", value: -1 }],
  });
});

test("a balance is drawn instead of the exports and imports behind it", () => {
  const columns = ["country", "exports_usd_billion", "imports_usd_billion", "trade_balance_usd_billion"];

  expect(chartOf(table(columns, [["Eritrea", 0.57, 0.44, 0.13], ["Kenya", 8.7, 18.61, -9.91], ["Uganda", 5.19, 11.79, -6.6]]))).toMatchObject({
    title: "Trade balance", isBalance: true,
    bars: [{ name: "Eritrea", value: 0.13 }, { name: "Uganda", value: -6.6 }, { name: "Kenya", value: -9.91 }],
  });
});

test.each([
  ["a number without a unit", table(["country", "r_now"], [["A", 1], ["B", 2], ["C", 3]])],
  ["only three years", table(["year", "trade_usd_billion"], [[2010, 66.7], [2020, 70], [2023, 88.2]])],
  ["bars from different years", table(["country", "year", "gdp_usd"], [["A", 2020, 1], ["B", 2021, 2], ["C", 2021, 3]])],
  ["too many lines", table(["country", "year", "gdp_usd"], [..."ABCDE"].flatMap((name) => years.map((year) => [name, year, 1])))],
  ["two rows for the same year", table(["year", "gdp_usd"], [...years, ...years].map((year) => [year, 1]))],
  ["part of a longer result", table(["year", "gdp_usd"], years.map((year) => [year, 1]), { truncated: true })],
  ["no rows", table(["year", "gdp_usd"], [])],
])("draws no chart for %s", (_, input) => {
  expect(chartOf(input)).toBeNull();
});

test.each([
  ["growth, when the rows are sorted by it", [["A", 10, 5, 100], ["B", 30, 20, 50], ["C", 11, 10, 10]], "Growth"],
  ["exports, when the rows are sorted by them", [["A", 30, 20, 50], ["B", 11, 10, 10], ["C", 10, 5, 100]], "Exports 2023"],
  ["growth, when the rows are sorted by both", [["A", 30, 10, 200], ["B", 20, 10, 100], ["C", 11, 10, 10]], "Growth"],
  ["the first figure, when the rows are sorted by none", [["A", 10, 5, 10], ["B", 30, 20, 50], ["C", 11, 10, 20]], "Exports 2023"],
])("draws %s", (_, rows, title) => {
  const columns = ["country", "exports_2023_usd_billion", "exports_2013_usd_billion", "growth_percent"];

  expect(chartOf(table(columns, rows))?.title).toBe(title);
});

test("a ranking by score shows the score, not a percentage beside it", () => {
  const rows = [["Ghana", 0.879, 6, 54.7], ["Guinea-Bissau", 0.853, 7, 26.4], ["Mauritius", 0.834, 8, 50.9]];
  const chart = chartOf(table(["country_name", "openness_score", "openness_rank", "visa_free_percent"], rows));

  expect(chart?.title).toBe("Openness score");
  expect(namesOf(chart)).toEqual(["Ghana", "Guinea-Bissau", "Mauritius"]);
});

test("a ranking by the change of a score shows the change", () => {
  const rows = [["Ethiopia", 0.762, 0.052, 0.71], ["Benin", 1, 0.296, 0.704], ["Sierra Leone", 0.811, 0.278, 0.533]];

  expect(chartOf(table(["country_name", "openness_score_2026", "openness_score_2016", "change_points"], rows))?.title).toBe("Change");
});

test.each([
  ["from high to low, when the query has no order", [["A", 26.4], ["B", 54.7], ["C", 50.9]], ["B", "C", "A"]],
  ["from low to high, when the query ranks the lowest", [["A", 1], ["B", 2], ["C", 3]], ["A", "B", "C"]],
])("bars go %s", (_, rows, names) => {
  expect(namesOf(chartOf(table(["country", "inflation_percent"], rows)))).toEqual(names);
});

const ranking = (length: number) => Array.from({ length }, (_, index) => [`Country ${index + 1}`, 100 - index]);

test.each([
  ["a long ranking", table(["country", "gdp_usd"], ranking(50))],
  ["a ranking that was cut off", table(["country", "gdp_usd"], ranking(50), { truncated: true })],
  ["a long list in another order", table(["country", "gdp_usd"], ranking(50).toReversed().toSorted((a, b) => String(a[0]).localeCompare(String(b[0]))))],
])("draws the first 20 of %s", (_, input) => {
  const chart = chartOf(input);

  expect(namesOf(chart)).toEqual(ranking(20).map(([name]) => name));
  expect(chart).toMatchObject({ isFirstPart: true });
});

test("a list that was cut off is not drawn unless it is a ranking, because the largest may be missing", () => {
  const rows = [["A", 1], ["B", 3], ["C", 2]];

  expect(chartOf(table(["country", "gdp_usd"], rows, { truncated: true }))).toBeNull();
});

test("the top of a ranking goes before its last rows, which the agent fetches separately", () => {
  const top = table(["country", "year", "gdp_usd"], ranking(50).map(([name, value]) => [name, 2025, value]), { truncated: true });
  const rest = table(["country", "gdp_usd"], [["X", 1], ["Y", 2], ["Z", 3]]);

  expect(namesOf(chooseChart([top, rest]))?.[0]).toBe("Country 1");
});

test("a chart of another figure that shows everything goes before the first part of a longer one", () => {
  const short = table(["country", "growth_percent"], [["A", 3], ["B", 2], ["C", 1]]);
  const long = table(["country", "gdp_usd"], ranking(50));

  expect(chooseChart([short, long])).toMatchObject({ title: "Growth", isFirstPart: false });
  expect(chooseChart([long])).toMatchObject({ isFirstPart: true });
});

test("a whole region fits in one chart", () => {
  const countries = Array.from({ length: 18 }, (_, index) => [`Country ${index}`, index]);

  expect(chartOf(table(["country", "exports_usd_billion"], countries))?.kind).toBe("bar");
});

test("the result with the most rows is drawn", () => {
  const short = table(["country", "gdp_usd"], [["A", 1], ["B", 2], ["C", 3]]);
  const long = table(["year", "gdp_usd"], [2019, ...years].map((year) => [year, 1]));

  expect(chooseChart([short, long, short])?.kind).toBe("line");
  expect(chooseChart([])).toBeNull();
});

test("of two results with the same length, the later one is drawn", () => {
  const exports = table(["country", "exports_usd"], [["A", 3], ["B", 2], ["C", 1]]);
  const growth = table(["country", "growth_percent"], [["A", 3], ["B", 2], ["C", 1]]);

  expect(chooseChart([exports, growth])?.title).toBe("Growth");
});

test.each([
  [[10.4, 33.9], [0, 10, 20, 30, 40]],
  [[74.1, 76.7], [74, 75, 76, 77]],
  [[-3, 6], [-5, -2.5, 0, 2.5, 5, 7.5]],
  [[0.1, 0.35], [0, 0.1, 0.2, 0.3, 0.4]],
  [[5, 5], [4, 4.5, 5, 5.5, 6]],
])("chooses round numbers for %j", (values, ticks) => {
  expect(niceTicks(values)).toEqual(ticks);
});

test("leaves out years that do not fit, but never the last", () => {
  const all = Array.from({ length: 26 }, (_, index) => 2000 + index);

  expect(yearLabels(all, 300)).toEqual([2000, 2005, 2010, 2015, 2020, 2025]);
  expect(yearLabels(years, 300)).toEqual(years);
});

test("gives the figures of one chart the same decimals", () => {
  expect(formatAlike([35, 22.5, 1686.74])).toEqual(["35.00", "22.50", "1,686.74"]);
  expect(formatAlike([1500, 20])).toEqual(["1,500", "20"]);
});
