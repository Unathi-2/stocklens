import { formatNumber } from "../../utils/format";

/** Correlation matrix. Cell shade shows strength, and every cell prints its value, so colour is not the only cue. */
export function CorrelationMatrix({ symbols, matrix }: { symbols: string[]; matrix: number[][] }) {
  return (
    <div className="overflow-x-auto">
      <table className="border-collapse text-sm" aria-label="Correlation of daily returns between holdings">
        <thead>
          <tr>
            <td />
            {symbols.map((s) => <th key={s} scope="col" className="px-3 py-1 text-center font-medium text-muted">{s}</th>)}
          </tr>
        </thead>
        <tbody>
          {symbols.map((row, i) => (
            <tr key={row}>
              <th scope="row" className="px-3 py-1 text-right font-medium text-muted">{row}</th>
              {symbols.map((col, j) => {
                const v = matrix[i][j];
                const strength = Math.round(Math.abs(v) * 70);
                const tone = v >= 0 ? "var(--accent)" : "var(--down)";
                return (
                  <td
                    key={col}
                    className="num min-w-16 border border-rule px-3 py-2 text-center"
                    style={{ background: `color-mix(in srgb, ${tone} ${strength}%, transparent)` }}
                  >
                    {formatNumber(v, 2)}
                  </td>
                );
              })}
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}

interface Row {
  symbol: string;
  weight: number;
  risk: number;
}

/** Share of the portfolio's value against its share of the portfolio's variance, side by side. */
export function ContributionBars({ rows }: { rows: Row[] }) {
  const max = Math.max(1, ...rows.flatMap((r) => [r.weight, r.risk]));
  return (
    <div className="space-y-4" role="list" aria-label="Weight and risk contribution of each holding">
      {rows.map((r) => (
        <div key={r.symbol} role="listitem">
          <div className="mb-1 flex items-baseline justify-between text-sm">
            <span className="font-medium">{r.symbol}</span>
            <span className="num text-muted">value {formatNumber(r.weight, 1)}%, risk {formatNumber(r.risk, 1)}%</span>
          </div>
          <div className="space-y-1">
            <div className="h-2 rounded bg-panel2"><div className="h-2 rounded bg-muted" style={{ width: `${(r.weight / max) * 100}%` }} /></div>
            <div className="h-2 rounded bg-panel2"><div className="h-2 rounded bg-accent" style={{ width: `${(Math.max(r.risk, 0) / max) * 100}%` }} /></div>
          </div>
        </div>
      ))}
      <div className="flex gap-4 text-sm text-muted">
        <span className="inline-flex items-center gap-2"><span className="inline-block h-2 w-4 rounded bg-muted" />Share of value</span>
        <span className="inline-flex items-center gap-2"><span className="inline-block h-2 w-4 rounded bg-accent" />Share of risk</span>
      </div>
    </div>
  );
}
