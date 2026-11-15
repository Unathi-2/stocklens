import { useState, type FormEvent } from "react";
import { Link, useNavigate, useParams } from "react-router-dom";
import { ContributionBars, CorrelationMatrix } from "../components/charts/PortfolioCharts";
import { DrawdownChart } from "../components/charts/RiskCharts";
import SeriesChart from "../components/charts/SeriesChart";
import Badge from "../components/ui/Badge";
import Button from "../components/ui/Button";
import DataTable, { type Column } from "../components/ui/DataTable";
import { EmptyState, ErrorMessage, Skeleton } from "../components/ui/Feedback";
import { Ledger, MetricCard } from "../components/ui/Ledger";
import Panel from "../components/ui/Panel";
import PriceChange from "../components/ui/PriceChange";
import SearchBar from "../components/ui/SearchBar";
import Select from "../components/ui/Select";
import { useApi } from "../hooks/useApi";
import { ApiError, api } from "../services/api";
import type { Company, PaperTrade, Position } from "../types/api";
import { formatDate, formatMoney, formatNumber } from "../utils/format";

const pct = (v: number | null | undefined, d = 2) => (v == null ? "n/a" : `${formatNumber(v, d)}%`);

export default function PortfolioDetail() {
  const { id } = useParams();
  const pid = Number(id);
  const navigate = useNavigate();

  const detail = useApi(() => api.getPortfolio(pid), [pid]);
  const trades = useApi(() => api.listTrades(pid), [pid]);
  const analysis = useApi(() => api.getPortfolioAnalysis(pid), [pid]);
  const reloadAll = () => { detail.reload(); trades.reload(); analysis.reload(); };

  const [picked, setPicked] = useState<Company | null>(null);
  const [side, setSide] = useState<"buy" | "sell">("buy");
  const [qty, setQty] = useState("10");
  const [day, setDay] = useState("");
  const [busy, setBusy] = useState(false);
  const [message, setMessage] = useState<{ tone: "ok" | "error"; text: string } | null>(null);

  if (detail.error?.code === "portfolio_not_found") {
    return (
      <EmptyState title="Portfolio not found" action={<Link to="/portfolio" className="text-accent hover:underline">Back to your portfolios</Link>}>
        Portfolios belong to the browser that created them.
      </EmptyState>
    );
  }
  if (detail.error) return <ErrorMessage message={detail.error.message} onRetry={detail.reload} />;

  const p = detail.data;
  const a = analysis.data;
  const cur = p?.currency ?? "ZAR";
  const money = (v: number) => (v < 0 ? `-${formatMoney(-v, cur)}` : formatMoney(v, cur));
  const qtyN = Number(qty);
  const qtyOk = Number.isInteger(qtyN) && qtyN >= 1;

  const place = async (e: FormEvent) => {
    e.preventDefault();
    if (!picked) return;
    setBusy(true);
    setMessage(null);
    try {
      const r = await api.addTrade(pid, { symbol: picked.symbol, exchange: picked.exchange, side, quantity: qtyN, date: day || undefined });
      const t = r.data;
      setMessage({ tone: "ok", text: `${t.side === "buy" ? "Bought" : "Sold"} ${t.quantity} ${t.symbol} at ${money(t.value / t.quantity)} on ${formatDate(t.date)}.` });
      reloadAll();
    } catch (err) {
      setMessage({ tone: "error", text: err instanceof ApiError ? err.message : "Could not place the trade." });
    } finally {
      setBusy(false);
    }
  };

  const undo = async (t: PaperTrade) => {
    setMessage(null);
    try {
      await api.deleteTrade(pid, t.id);
      reloadAll();
    } catch (err) {
      setMessage({ tone: "error", text: err instanceof ApiError ? err.message : "Could not remove the trade." });
    }
  };

  const remove = async () => {
    if (!window.confirm(`Delete ${p?.name} and all of its trades?`)) return;
    try {
      await api.deletePortfolio(pid);
      navigate("/portfolio");
    } catch (err) {
      setMessage({ tone: "error", text: err instanceof ApiError ? err.message : "Could not delete the portfolio." });
    }
  };

  const positionColumns: Column<Position>[] = [
    { key: "s", header: "Stock", sortValue: (r) => r.symbol, render: (r) => <Link to={`/stocks/${encodeURIComponent(r.symbol)}?exchange=${r.exchange}`} className="font-medium text-accent hover:underline">{r.symbol}</Link> },
    { key: "q", header: "Shares", align: "right", sortValue: (r) => r.quantity, render: (r) => formatNumber(r.quantity, 0) },
    { key: "ac", header: "Average cost", align: "right", render: (r) => (r.avg_cost == null ? "n/a" : money(r.avg_cost)) },
    { key: "lp", header: "Last close", align: "right", render: (r) => money(r.last_price) },
    { key: "mv", header: "Value", align: "right", sortValue: (r) => r.market_value, render: (r) => money(r.market_value) },
    { key: "w", header: "Weight", align: "right", sortValue: (r) => r.weight_pct, render: (r) => pct(r.weight_pct, 1) },
    { key: "u", header: "Unrealised", align: "right", sortValue: (r) => r.unrealised_pnl, render: (r) => <span>{money(r.unrealised_pnl)} <PriceChange value={r.unrealised_pct} className="ml-1 text-xs" /></span> },
    { key: "r", header: "Realised", align: "right", render: (r) => money(r.realised_pnl) },
  ];

  const tradeColumns: Column<PaperTrade>[] = [
    { key: "d", header: "Date", render: (r) => formatDate(r.date) },
    { key: "s", header: "Stock", render: (r) => <span className="font-medium">{r.symbol}</span> },
    { key: "side", header: "Side", render: (r) => <Badge tone={r.side === "buy" ? "accent" : "neutral"}>{r.side === "buy" ? "Buy" : "Sell"}</Badge> },
    { key: "q", header: "Shares", align: "right", render: (r) => formatNumber(r.quantity, 0) },
    { key: "p", header: "Price", align: "right", render: (r) => money(r.value / r.quantity) },
    { key: "v", header: "Value", align: "right", render: (r) => money(r.value) },
    { key: "f", header: "Fee", align: "right", render: (r) => money(r.fee) },
    { key: "x", header: "", align: "right", render: (r) => <Button variant="ghost" onClick={() => void undo(r)} aria-label={`Remove the ${r.side} of ${r.symbol} on ${r.date}`}>Remove</Button> },
  ];

  const s = a?.summary;
  const st = a?.structure;
  const input = "num w-full rounded border border-rule bg-panel px-3 py-1.5 text-sm text-ink";

  return (
    <div className="space-y-6">
      <header>
        <Link to="/portfolio" className="text-sm text-accent hover:underline">All portfolios</Link>
        {p ? (
          <div className="mt-2 flex flex-wrap items-center justify-between gap-3">
            <div>
              <div className="flex flex-wrap items-center gap-2">
                <Badge tone="accent">{p.currency}</Badge>
                <Badge>Commission {formatNumber(p.fee_bps, 0)} bps</Badge>
                {p.as_of && <Badge>Valued at the close of {formatDate(p.as_of)}</Badge>}
              </div>
              <h1 className="mt-2 font-serif text-3xl font-medium">{p.name}</h1>
            </div>
            <Button variant="ghost" onClick={() => void remove()}>Delete portfolio</Button>
          </div>
        ) : (
          <Skeleton className="mt-3 h-9 w-72" />
        )}
      </header>

      <Ledger className="grid-cols-2 lg:grid-cols-4">
        <MetricCard label="Portfolio value" large loading={!p} value={p ? money(p.nav) : ""} note={p && <PriceChange value={p.total_return_pct} />} />
        <MetricCard label="Cash" loading={!p} value={p ? money(p.cash) : ""} />
        <MetricCard label="Invested" loading={!p} value={p ? money(p.invested) : ""} />
        <MetricCard label="Started with" loading={!p} value={p ? money(p.initial_cash) : ""} />
        <MetricCard label="Unrealised profit" loading={!p} value={p ? money(p.unrealised_pnl) : ""} />
        <MetricCard label="Realised profit" loading={!p} value={p ? money(p.realised_pnl) : ""} />
        <MetricCard label="Fees paid" loading={!p} value={p ? money(p.fees_paid) : ""} />
        <MetricCard label="Trades" loading={!p} value={p ? p.trade_count : ""} />
      </Ledger>

      <Panel title="Place a paper trade">
        <form onSubmit={place} className="grid grid-cols-1 gap-4 sm:grid-cols-2 lg:grid-cols-4">
          <div className="flex flex-col gap-1 sm:col-span-2 lg:col-span-4">
            <span className="text-sm text-muted">Stock</span>
            <div className="max-w-md"><SearchBar onSelect={setPicked} label="Choose a stock to trade" placeholder="Search by name or symbol" /></div>
            {picked && <p className="text-sm">Selected: <span className="font-medium">{picked.symbol}</span> <span className="text-muted">{picked.name}, {picked.exchange}</span></p>}
          </div>
          <Select label="Side" value={side} onChange={(e) => setSide(e.target.value as "buy" | "sell")} options={[{ value: "buy", label: "Buy" }, { value: "sell", label: "Sell" }]} />
          <label className="flex flex-col gap-1 text-sm text-muted">
            Shares
            <input type="number" inputMode="numeric" min={1} step={1} value={qty} onChange={(e) => setQty(e.target.value)} aria-invalid={!qtyOk} className={input} />
          </label>
          <label className="flex flex-col gap-1 text-sm text-muted">
            Trading day, blank for the latest close
            <input type="date" value={day} onChange={(e) => setDay(e.target.value)} className={input} />
          </label>
          <div className="flex items-end"><Button type="submit" variant="primary" disabled={!picked || !qtyOk || busy}>{side === "buy" ? "Buy" : "Sell"} at the close</Button></div>
        </form>
        {message && <p role={message.tone === "error" ? "alert" : "status"} className={`mt-3 text-sm ${message.tone === "error" ? "text-down" : "text-up"}`}>{message.text}</p>}
      </Panel>

      <Panel title="Positions" flush>
        <DataTable columns={positionColumns} rows={p?.positions ?? []} rowKey={(r) => `${r.symbol}-${r.exchange}`} loading={detail.loading} empty="No open positions." />
      </Panel>

      <Panel title="Growth of the portfolio">
        {analysis.error ? (
          <ErrorMessage message={analysis.error.message} onRetry={analysis.reload} />
        ) : !a ? (
          <Skeleton className="h-[260px] w-full" />
        ) : a.cumulative_return.length < 2 ? (
          <p className="text-sm text-muted">{a.notes[0] ?? "Place a trade to start the history."}</p>
        ) : (
          <>
            <SeriesChart points={a.cumulative_return} kind="area" label="Portfolio return since the first trade, in percent of starting cash" />
            <p className="mt-3 max-w-prose text-sm text-muted">
              Percent change in portfolio value against the starting cash. Prices are closing prices and dividends are not
              paid into cash, so this is a price return.
            </p>
          </>
        )}
      </Panel>

      {a && a.notes.length > 0 && a.cumulative_return.length >= 2 && (
        <ul className="space-y-1 text-sm text-muted">{a.notes.map((n) => <li key={n}>{n}</li>)}</ul>
      )}

      {s && a?.drawdown && (
        <>
          <Ledger className="grid-cols-2 lg:grid-cols-3">
            <MetricCard label="Annualised return" value={pct(s.annualised_return_pct)} />
            <MetricCard label="Annualised volatility" value={pct(s.annualised_volatility_pct)} />
            <MetricCard label="Maximum drawdown" value={pct(a.drawdown.max_drawdown_pct)} />
            <MetricCard label="Sharpe ratio" value={formatNumber(s.sharpe, 2)} note={<span className="text-muted">Risk free rate 0%</span>} />
            <MetricCard label="Sortino ratio" value={formatNumber(s.sortino, 2)} />
            <MetricCard label="Calmar ratio" value={formatNumber(s.calmar, 2)} />
          </Ledger>
          <Panel title="Drawdown">
            <DrawdownChart points={a.drawdown.series} />
          </Panel>
          <Panel title="One day Value at Risk">
            <div className="grid gap-4 sm:grid-cols-2">
              {a.var.map((v) => (
                <div key={v.confidence} className="rounded-md border border-rule p-4">
                  <h3 className="font-serif text-lg">{Math.round(v.confidence * 100)}% confidence</h3>
                  <dl className="mt-2 grid grid-cols-2 gap-y-1 text-sm">
                    <dt className="text-muted">Historical VaR</dt><dd className="num text-right">{pct(v.historical_var_pct)}</dd>
                    <dt className="text-muted">Historical ES</dt><dd className="num text-right">{pct(v.historical_es_pct)}</dd>
                    <dt className="text-muted">Normal VaR</dt><dd className="num text-right">{pct(v.normal_var_pct)}</dd>
                  </dl>
                </div>
              ))}
            </div>
            <p className="mt-3 max-w-prose text-sm text-muted">Percent of portfolio value that a bad day could lose, from the portfolio's own daily returns.</p>
          </Panel>
        </>
      )}

      {st && st.symbols.length > 0 && (
        <Panel title="Where the risk comes from">
          <Ledger className="mb-6 grid-cols-2 lg:grid-cols-3">
            <MetricCard label="Estimated volatility" value={pct(st.portfolio_volatility_pct)} note={<span className="text-muted">Annualised, cash included</span>} />
            <MetricCard label="Diversification ratio" value={formatNumber(st.diversification_ratio, 2)} note={<span className="text-muted">1 means no benefit</span>} />
            <MetricCard label="Average correlation" value={st.average_correlation == null ? "n/a" : formatNumber(st.average_correlation, 2)} />
          </Ledger>
          <div className="grid gap-8 lg:grid-cols-2">
            <ContributionBars rows={st.symbols.map((sym, i) => ({ symbol: sym, weight: p?.positions.find((x) => x.symbol === sym)?.weight_pct ?? 0, risk: st.contribution_pct[i] }))} />
            {st.symbols.length > 1 ? (
              <div>
                <h3 className="mb-2 font-serif text-lg">Correlation of daily returns</h3>
                <CorrelationMatrix symbols={st.symbols} matrix={st.correlation} />
              </div>
            ) : (
              <p className="text-sm text-muted">Add a second stock to see correlations.</p>
            )}
          </div>
          <p className="mt-4 max-w-prose text-sm text-muted">
            Estimated from the last {st.observations} days on which every holding traded, using current weights. A stock
            can contribute more risk than its share of value when it is more volatile or moves with the rest.
          </p>
        </Panel>
      )}

      <Panel title="Trade history" flush>
        <DataTable columns={tradeColumns} rows={trades.data ?? []} rowKey={(r) => String(r.id)} loading={trades.loading} empty="No trades yet." />
      </Panel>
    </div>
  );
}
