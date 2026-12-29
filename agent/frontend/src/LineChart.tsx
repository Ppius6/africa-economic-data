import { type KeyboardEvent, type PointerEvent, useEffect, useRef, useState } from "react";
import type { Series } from "./chart";
import { formatNumber } from "./columns";
import { niceTicks, yearLabels } from "./scale";

const HEIGHT = 240;
const MARGIN = { top: 10, right: 16, bottom: 26, left: 52 };

interface LineChartProps {
  label: string;
  series: Series[];
  incompleteFrom: number | null;
}

export function LineChart({ label, series, incompleteFrom }: LineChartProps) {
  const box = useRef<HTMLDivElement>(null);
  const [width, setWidth] = useState(600);
  const [selectedYear, setSelectedYear] = useState<number | null>(null);

  // Drawing at the real width keeps the text the same size on a phone.
  useEffect(() => {
    const observer = new ResizeObserver(([entry]) => setWidth(entry.contentRect.width));
    observer.observe(box.current!);
    return () => observer.disconnect();
  }, []);

  const points = series.flatMap((one) => one.points);
  const years = [...new Set(points.map((point) => point.year))].sort((a, b) => a - b);
  const [firstYear, lastYear] = [years[0], years.at(-1)!];
  const ticks = niceTicks(points.map((point) => point.value));
  const plotWidth = width - MARGIN.left - MARGIN.right;
  const plotHeight = HEIGHT - MARGIN.top - MARGIN.bottom;
  const x = (year: number) => MARGIN.left + ((year - firstYear) / (lastYear - firstYear)) * plotWidth;
  const y = (value: number) =>
    MARGIN.top + ((ticks.at(-1)! - value) / (ticks.at(-1)! - ticks[0])) * plotHeight;
  const path = (part: Series["points"]) =>
    part.map(({ year, value }, index) => `${index ? "L" : "M"}${x(year)},${y(value)}`).join("");
  // Where years are missing, dots show which points on the line are real.
  const hasGaps = years.length < lastYear - firstYear + 1;

  function selectNearest(event: PointerEvent) {
    const offset = event.clientX - box.current!.getBoundingClientRect().left;
    setSelectedYear(years.reduce((best, year) => (Math.abs(x(year) - offset) < Math.abs(x(best) - offset) ? year : best)));
  }

  function moveSelection(event: KeyboardEvent) {
    const move = { ArrowLeft: -1, ArrowRight: 1 }[event.key];
    if (!move) return;
    event.preventDefault();
    const current = selectedYear === null ? years.length - 1 - move : years.indexOf(selectedYear);
    setSelectedYear(years[Math.min(years.length - 1, Math.max(0, current + move))]);
  }

  return (
    <div ref={box} className="plot">
      <svg
        className="lines"
        width={width}
        height={HEIGHT}
        role="img"
        aria-label={`Line chart: ${label}, ${firstYear} to ${lastYear}. The table below has every figure.`}
        tabIndex={0}
        onPointerMove={selectNearest}
        onPointerDown={selectNearest}
        onPointerLeave={() => setSelectedYear(null)}
        onKeyDown={moveSelection}
        onBlur={() => setSelectedYear(null)}
      >
        {ticks.map((tick) => (
          <g key={tick}>
            <line className={tick === 0 ? "baseline" : "grid"} x1={MARGIN.left} x2={width - MARGIN.right} y1={y(tick)} y2={y(tick)} />
            <text x={MARGIN.left - 8} y={y(tick)} dy="0.32em" textAnchor="end">{formatNumber(tick)}</text>
          </g>
        ))}
        {yearLabels(years, plotWidth).map((year) => (
          <text key={year} x={x(year)} y={HEIGHT - 6} textAnchor="middle">{year}</text>
        ))}
        {selectedYear !== null && (
          <line className="crosshair" x1={x(selectedYear)} x2={x(selectedYear)} y1={MARGIN.top} y2={HEIGHT - MARGIN.bottom} />
        )}
        {series.map(({ name, points }, index) => {
          const firstIncomplete = points.findIndex(({ year }) => incompleteFrom !== null && year >= incompleteFrom);
          const complete = firstIncomplete < 0 ? points : points.slice(0, firstIncomplete);
          // The dashed part starts at the last complete point, so that the line stays joined.
          const incomplete = firstIncomplete < 0 ? [] : points.slice(Math.max(0, firstIncomplete - 1));
          const dots = points.filter(({ year }) => hasGaps || year === points.at(-1)!.year || year === selectedYear);
          return (
            <g key={name} className={`series-${index + 1}`}>
              <path d={path(complete)} />
              <path d={path(incomplete)} className="incomplete" />
              {dots.map(({ year, value }) => <circle key={year} cx={x(year)} cy={y(value)} r={4} />)}
            </g>
          );
        })}
      </svg>
      {selectedYear !== null && (
        <div
          className="tooltip"
          role="status"
          // It opens towards the middle, so it never leaves the card.
          style={x(selectedYear) < width / 2 ? { left: x(selectedYear) + 10 } : { right: width - x(selectedYear) + 10 }}
        >
          <span>{selectedYear}{incompleteFrom !== null && selectedYear >= incompleteFrom && " (incomplete)"}</span>
          {series.map(({ name, points }, index) => {
            const point = points.find(({ year }) => year === selectedYear);
            return (
              <div key={name}>
                {series.length > 1 && <i className={`key series-${index + 1}`} />}
                <strong>{point ? formatNumber(point.value) : "No data"}</strong>
                {series.length > 1 && <span>{name}</span>}
              </div>
            );
          })}
        </div>
      )}
    </div>
  );
}
