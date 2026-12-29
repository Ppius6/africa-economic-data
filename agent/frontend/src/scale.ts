/** Returns round numbers that cover the values, for the lines behind a chart. */
export function niceTicks(values: number[], target = 4): number[] {
  let low = Math.min(...values);
  let high = Math.max(...values);
  // Start at zero unless that would press the line flat against the top.
  if (low > 0 && low < high - low) low = 0;
  if (high < 0 && high > low - high) high = 0;
  if (low === high) [low, high] = [low - 1, high + 1];

  const rough = (high - low) / target;
  const power = 10 ** Math.floor(Math.log10(rough));
  const step = [1, 2, 2.5, 5, 10].map((factor) => factor * power).find((size) => size >= rough)!;
  const first = Math.floor(low / step);
  const last = Math.ceil(high / step);
  // Rounding removes endings such as 0.30000000000000004.
  return Array.from({ length: last - first + 1 }, (_, index) => Number(((first + index) * step).toPrecision(12)));
}

/** Returns as many of the years as fit, always with the last one. */
export function yearLabels(years: number[], space: number): number[] {
  const step = Math.ceil(years.length / Math.max(1, Math.floor(space / 48)));
  return years.filter((_, index) => (years.length - 1 - index) % step === 0);
}
