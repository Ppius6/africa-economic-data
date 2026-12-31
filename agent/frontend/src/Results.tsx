import type { ResultTable } from "./api";
import { BarChart } from "./BarChart";
import { chooseChart } from "./chart";
import { type Cell, describeColumn, formatNumber, isYear, withUnit } from "./columns";
import { LineChart } from "./LineChart";

/** The results behind an answer: a chart if one suits them, and always the tables. */
export function Results({ tables }: { tables: ResultTable[] }) {
  // A single figure is already in the answer.
  const worthShowing = tables.filter((table) => table.rows.length > 1);
  if (worthShowing.length === 0) return null;
  const rowCount = worthShowing.reduce((total, table) => total + table.rows.length, 0);

  return (
    <>
      <ResultChart tables={worthShowing} />
      <details>
        <summary>Data <span>{rowCount} rows</span></summary>
        {worthShowing.map((table, index) => <Table key={index} {...table} />)}
      </details>
    </>
  );
}

function ResultChart({ tables }: { tables: ResultTable[] }) {
  const chart = chooseChart(tables);
  if (!chart) return null;
  const label = chart.title ? withUnit({ label: chart.title, unit: chart.unit }) : chart.unit;

  if (chart.kind === "bar") {
    return (
      <figure>
        <figcaption>{label}</figcaption>
        {chart.isBalance && (
          <ul className="legend">
            {chart.bars.some(({ value }) => value > 0) && <li><i className="key series-1" />Surplus</li>}
            {chart.bars.some(({ value }) => value < 0) && <li><i className="key series-2" />Deficit</li>}
          </ul>
        )}
        <BarChart label={label} bars={chart.bars} />
        {chart.isFirstPart && <p>Only the first {chart.bars.length} are shown.</p>}
        {chart.incompleteYear && <p>Data for {chart.incompleteYear} is still incomplete.</p>}
      </figure>
    );
  }

  const { series, incompleteFrom } = chart;
  const isPartlyIncomplete =
    incompleteFrom !== null && series.some(({ points }) => points.some(({ year }) => year >= incompleteFrom));
  return (
    <figure>
      <figcaption>{label}</figcaption>
      {series.length > 1 && (
        <ul className="legend">
          {series.map(({ name }, index) => <li key={name}><i className={`key series-${index + 1}`} />{name}</li>)}
        </ul>
      )}
      <LineChart label={label} series={series} incompleteFrom={incompleteFrom} />
      {isPartlyIncomplete && <p>The dashed part, from {incompleteFrom}, is still incomplete.</p>}
    </figure>
  );
}

function Table({ columns, rows, truncated }: ResultTable) {
  const isFigure = columns.map((_, index) => rows.some((row) => typeof row[index] === "number"));
  return (
    <div className="table">
      <table>
        <thead>
          <tr>
            {columns.map((name, index) => (
              <th key={index} scope="col" className={isFigure[index] ? "figure" : ""}>{withUnit(describeColumn(name))}</th>
            ))}
          </tr>
        </thead>
        <tbody>
          {rows.map((row, rowIndex) => (
            <tr key={rowIndex}>
              {row.map((cell, index) => (
                <td key={index} className={isFigure[index] ? "figure" : ""}>{showCell(cell, columns[index])}</td>
              ))}
            </tr>
          ))}
        </tbody>
      </table>
      {truncated && <p>Only the first {rows.length} rows are shown.</p>}
    </div>
  );
}

function showCell(cell: Cell, column: string): string {
  if (cell === null) return "No data";
  if (typeof cell === "number") return isYear(column) ? String(cell) : formatNumber(cell);
  if (typeof cell === "boolean") return cell ? "Yes" : "No";
  return Array.isArray(cell) ? cell.map((item) => showCell(item, column)).join(", ") : cell;
}
