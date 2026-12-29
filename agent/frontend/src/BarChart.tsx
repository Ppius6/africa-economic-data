import { formatAlike } from "./columns";

interface BarChartProps {
  label: string;
  bars: { name: string; value: number }[];
}

/** Every bar has its figure beside it, so this chart needs neither a scale nor a tooltip. */
export function BarChart({ label, bars }: BarChartProps) {
  const values = bars.map((bar) => bar.value);
  const figures = formatAlike(values);
  const low = Math.min(0, ...values);
  const range = Math.max(0, ...values) - low || 1;
  const percent = (value: number) => `${(value / range) * 100}%`;

  return (
    <ul className="bars" aria-label={`Bar chart: ${label}`}>
      {bars.map(({ name, value }, index) => (
        <li key={name}>
          <span>{name}</span>
          <span className="track">
            <i
              className={value < 0 ? "negative" : ""}
              style={{ left: percent(Math.min(0, value) - low), width: percent(Math.abs(value)) }}
            />
          </span>
          <span className="value">{figures[index]}</span>
        </li>
      ))}
    </ul>
  );
}
