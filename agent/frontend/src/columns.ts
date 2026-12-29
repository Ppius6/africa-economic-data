// The agent names columns like exports_usd_billion. This turns a name into a label and a unit.

export type Cell = string | number | boolean | null | Cell[];

export interface Column {
  label: string;
  unit: string | null;
}

const UNITS: [ending: RegExp, unit: string][] = [
  [/_?usd_(billion|bn)$/, "US$ billion"],
  [/_?usd_(million|mn|m)$/, "US$ million"],
  [/_?usd$/, "US$"],
  [/_?(percent|pct)$/, "%"],
  [/_?(billion|bn)$/, "billion"],
  [/_?(million|mn)$/, "million"],
  [/_years$/, "years"],
];
const ABBREVIATIONS: Record<string, string> = { gdp: "GDP", gni: "GNI", hs: "HS", iso3: "ISO3", usd: "US$", co2: "CO2" };

export function describeColumn(name: string): Column {
  const plain = name.replace(/^\w+\./, "").toLowerCase(); // ClickHouse sometimes keeps a table name, as in p.hs_chapter.
  const rate = plain.match(/^(.+)_(per_.+)$/);

  for (const [ending, unit] of UNITS) {
    if (ending.test(plain)) return { label: toLabel(plain.replace(ending, "")) || "Value", unit };
  }
  if (rate) return { label: toLabel(rate[1]), unit: rate[2].replaceAll("_", " ") };
  return { label: toLabel(plain), unit: null };
}

function toLabel(name: string): string {
  const words = name.split("_").filter(Boolean).map((word) => ABBREVIATIONS[word] ?? word).join(" ");
  return words.charAt(0).toUpperCase() + words.slice(1);
}

export function withUnit({ label, unit }: Column): string {
  return unit ? `${label} (${unit})` : label;
}

export function formatNumber(value: number): string {
  return value.toLocaleString("en", { maximumFractionDigits: Math.abs(value) < 1 ? 3 : 2 });
}

/** Gives every number as many decimals as the one that needs most: 35.0 beside 22.5. */
export function formatAlike(values: number[]): string[] {
  const digits = Math.max(0, ...values.map((value) => formatNumber(value).split(".")[1]?.length ?? 0));
  return values.map((value) => value.toLocaleString("en", { minimumFractionDigits: digits, maximumFractionDigits: digits }));
}

export function isYear(name: string): boolean {
  return /(^|[._])year$/i.test(name);
}
