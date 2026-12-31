// Decides whether a query result suits a chart, and which one. The language model has no say in it.

import type { ResultTable } from "./api";
import { type Cell, describeColumn, isYear } from "./columns";

export interface Series {
  name: string;
  points: { year: number; value: number }[];
}

export type Chart =
  | { kind: "line"; title: string; unit: string; series: Series[]; incompleteFrom: number | null }
  | { kind: "bar"; title: string; unit: string; bars: { name: string; value: number }[]; isBalance: boolean; isFirstPart: boolean; incompleteYear: number | null };

const CHANGE = /(^|_)(change|growth|increase|decrease|decline|gain|loss|improvement)(_|$)/i;
const MAX_SERIES = 4; // More lines than this are hard to tell apart.
const MIN_YEARS = 4; // Fewer points are easier to read in the answer.
const MIN_BARS = 3;
const MAX_BARS = 20; // The largest region, Eastern Africa, has 18 countries.

/**
 * Returns the chart of the result with the most rows, because the shorter ones are often summaries.
 * Of two with the same length, the later one is usually the more complete.
 */
export function chooseChart(tables: ResultTable[]): Chart | null {
  const longestFirst = tables.toReversed().toSorted((a, b) => b.rows.length - a.rows.length);
  const charts = longestFirst.map(chartOf).filter((chart) => chart !== null);
  const longest = charts[0] ?? null;
  if (longest?.kind !== "bar" || !longest.isFirstPart) return longest;
  // A long list may only be a step on the way to another figure. But a short result with the same
  // figure is the end of the same ranking, which the agent fetches separately.
  return charts.find((chart) => !(chart.kind === "bar" && chart.isFirstPart) && figureOf(chart) !== figureOf(longest)) ?? longest;
}

function figureOf({ title }: Chart): string {
  return title.replace(/, \d{4}$/, "");
}

export function chartOf({ columns, rows, truncated, incomplete_from }: ResultTable): Chart | null {
  const valuesOf = (index: number) => rows.map((row) => row[index]);
  const indexes = columns.map((_, index) => index);
  const year = columns.findIndex(isYear);
  const years = year < 0 ? [] : distinct(valuesOf(year));
  // Without a unit in its name, a number may be a rank or a code, and the chart could not say what it shows.
  const figures = indexes.filter((index) =>
    index !== year && describeColumn(columns[index]).unit && valuesOf(index).some(isNumber) &&
    valuesOf(index).every((value) => value === null || isNumber(value)));
  if (figures.length === 0) return null;

  const name = nameColumn(indexes.filter((index) => valuesOf(index).every((value) => typeof value === "string")), valuesOf);
  const { label, unit } = describeColumn(columns[figures[0]]);

  if (years.length >= MIN_YEARS && years.every(isNumber)) {
    if (truncated) return null; // The lines would stop too early.
    const toSeries = (seriesName: string, figure: number, itsRows: Cell[][]): Series => ({
      name: seriesName,
      points: itsRows
        .filter((row) => isNumber(row[figure]))
        .map((row) => ({ year: row[year] as number, value: row[figure] as number }))
        .sort((a, b) => a.year - b.year),
    });
    // One line for each country or product, or one for each figure with the same unit: a chart has one scale.
    const sameUnit = figures.filter((figure) => describeColumn(columns[figure]).unit === unit);
    const series = name === null
      ? sameUnit.map((figure) => toSeries(describeColumn(columns[figure]).label, figure, rows))
      : distinct(valuesOf(name)).map((value) =>
          toSeries(String(value), figures[0], rows.filter((row) => row[name] === value)));

    const isClear = series.length <= MAX_SERIES && series.every(({ points }) =>
      points.length >= MIN_YEARS && distinct(points.map((point) => point.year)).length === points.length);
    if (!isClear) return null;
    const title = name === null && series.length > 1 ? "" : label;
    return { kind: "line", title, unit: unit!, series, incompleteFrom: incomplete_from };
  }

  // A balance comes with the exports and imports behind it, but it is the figure that was asked for.
  const balance = figures.find((figure) => /(^|_)balance(_|$)/i.test(columns[figure]));
  const shown = balance ?? rankedFigure(figures, columns, valuesOf) ?? figures[0];
  // Bars from different years would compare things that do not belong together.
  if (name === null || years.length > 1 || distinct(valuesOf(name)).length < rows.length) return null;
  const bars = rows
    .filter((row) => isNumber(row[shown]))
    .map((row) => ({ name: String(row[name]), value: row[shown] as number }));
  if (bars.length < MIN_BARS) return null;
  // Without this, bars in the order of another column would look like a wrong ranking. An order from
  // low to high stays, because it answers a question about the lowest.
  if (!isSorted(bars.map((bar) => bar.value))) {
    if (truncated) return null; // The largest may be among the rows that were cut off.
    bars.sort((a, b) => b.value - a.value);
  }
  const onlyYear = isNumber(years[0]) ? years[0] : null;
  const isIncomplete = onlyYear !== null && incomplete_from !== null && onlyYear >= incomplete_from;
  const column = describeColumn(columns[shown]);
  return {
    kind: "bar", title: onlyYear ? `${column.label}, ${onlyYear}` : column.label, unit: column.unit!, bars: bars.slice(0, MAX_BARS),
    isBalance: balance !== undefined, isFirstPart: truncated || bars.length > MAX_BARS, incompleteYear: isIncomplete ? onlyYear : null,
  };
}

/**
 * The figure that the rows are sorted by, because that is what the question ranks: growth for "who
 * grew the most", exports for "who exported the most, and how much did they grow". The largest
 * countries often grew the most as well, so when both are in order, the growth is the one.
 */
function rankedFigure(figures: number[], columns: string[], valuesOf: (index: number) => Cell[]): number | undefined {
  const sorted = figures.filter((index) => isSorted(valuesOf(index).filter(isNumber)));
  return sorted.find((index) => CHANGE.test(columns[index])) ?? sorted[0];
}

function isSorted(values: number[]): boolean {
  const pairs = values.slice(1).map((value, index) => value - values[index]);
  return pairs.every((step) => step <= 0) || pairs.every((step) => step >= 0);
}

/** The text column that tells the rows apart, or null if there is none. "Kenya" is better than "KEN". */
function nameColumn(textColumns: number[], valuesOf: (index: number) => Cell[]): number | null {
  const count = (index: number) => distinct(valuesOf(index)).length;
  const length = (index: number) => (valuesOf(index) as string[]).join("").length;
  const varying = textColumns.filter((index) => count(index) > 1);
  return varying.sort((a, b) => count(b) - count(a) || length(b) - length(a))[0] ?? null;
}

function distinct<T>(values: T[]): T[] {
  return [...new Set(values)];
}

function isNumber(value: Cell | undefined): value is number {
  return typeof value === "number";
}
