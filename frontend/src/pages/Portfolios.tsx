import { useState, type FormEvent } from "react";
import { Link, useNavigate } from "react-router-dom";
import Button from "../components/ui/Button";
import DataTable, { type Column } from "../components/ui/DataTable";
import { EmptyState, ErrorMessage } from "../components/ui/Feedback";
import Panel from "../components/ui/Panel";
import PriceChange from "../components/ui/PriceChange";
import Select from "../components/ui/Select";
import { useApi } from "../hooks/useApi";
import { ApiError, api } from "../services/api";
import type { Portfolio } from "../types/api";
import { formatDate, formatMoney } from "../utils/format";

export default function Portfolios() {
  const navigate = useNavigate();
  const list = useApi(() => api.listPortfolios(), []);
  const [name, setName] = useState("");
  const [currency, setCurrency] = useState<"ZAR" | "USD">("ZAR");
  const [cash, setCash] = useState("100000");
  const [fee, setFee] = useState("0");
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);

  const cashN = Number(cash);
  const feeN = Number(fee);
  const valid = name.trim().length > 0 && cashN >= 1000 && cashN <= 1e9 && feeN >= 0 && feeN <= 500;

  const submit = async (e: FormEvent) => {
    e.preventDefault();
    setBusy(true);
    setError(null);
    try {
      const r = await api.createPortfolio({ name: name.trim(), currency, initial_cash: cashN, fee_bps: feeN });
      navigate(`/portfolio/${r.data.id}`);
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Could not create the portfolio.");
    } finally {
      setBusy(false);
    }
  };

  const columns: Column<Portfolio>[] = [
    { key: "name", header: "Portfolio", sortValue: (r) => r.name, render: (r) => <Link to={`/portfolio/${r.id}`} className="font-medium text-accent hover:underline">{r.name}</Link> },
    { key: "cur", header: "Currency", render: (r) => r.currency },
    { key: "nav", header: "Value", align: "right", sortValue: (r) => r.nav, render: (r) => formatMoney(r.nav, r.currency) },
    { key: "ret", header: "Return", align: "right", sortValue: (r) => r.total_return_pct, render: (r) => <PriceChange value={r.total_return_pct} /> },
    { key: "n", header: "Trades", align: "right", sortValue: (r) => r.trade_count, render: (r) => r.trade_count },
    { key: "c", header: "Created", align: "right", render: (r) => formatDate(r.created_at.slice(0, 10)) },
  ];

  const input = "num w-full rounded border border-rule bg-panel px-3 py-1.5 text-sm text-ink";
  const rows = list.data ?? [];

  return (
    <div className="space-y-6">
      <div>
        <h1 className="font-serif text-3xl font-medium">Paper portfolios</h1>
        <p className="mt-1 max-w-prose text-sm text-muted">
          Practice with simulated money. Trades fill at the stored closing price of the day you pick, so there is no real
          trading and nothing here is financial advice. Each portfolio holds one currency.
        </p>
      </div>

      {list.error ? (
        <ErrorMessage message={list.error.message} onRetry={list.reload} />
      ) : list.loading || rows.length > 0 ? (
        <Panel flush>
          <DataTable columns={columns} rows={rows} rowKey={(r) => String(r.id)} loading={list.loading} onRowClick={(r) => navigate(`/portfolio/${r.id}`)} />
        </Panel>
      ) : (
        <EmptyState title="No portfolios yet">Create one below, then place a first paper trade.</EmptyState>
      )}

      <Panel title="New portfolio">
        <form onSubmit={submit} className="grid max-w-3xl grid-cols-1 gap-4 sm:grid-cols-2">
          <label className="flex flex-col gap-1 text-sm text-muted sm:col-span-2">
            Name
            <input value={name} onChange={(e) => setName(e.target.value)} maxLength={60} placeholder="For example, JSE banks" className={input} />
          </label>
          <Select label="Currency" value={currency} onChange={(e) => setCurrency(e.target.value as "ZAR" | "USD")}
            options={[{ value: "ZAR", label: "Rand (JSE stocks)" }, { value: "USD", label: "US dollar (NASDAQ and NYSE stocks)" }]} />
          <label className="flex flex-col gap-1 text-sm text-muted">
            Starting cash
            <input type="number" inputMode="decimal" min={1000} max={1000000000} step={1000} value={cash} onChange={(e) => setCash(e.target.value)} className={input} />
          </label>
          <label className="flex flex-col gap-1 text-sm text-muted">
            Commission, basis points of trade value
            <input type="number" inputMode="decimal" min={0} max={500} step={1} value={fee} onChange={(e) => setFee(e.target.value)} className={input} />
          </label>
          <div className="flex items-end">
            <Button type="submit" variant="primary" disabled={!valid || busy}>Create portfolio</Button>
          </div>
          {error && <p role="alert" className="text-sm text-down sm:col-span-2">{error}</p>}
        </form>
      </Panel>
    </div>
  );
}
