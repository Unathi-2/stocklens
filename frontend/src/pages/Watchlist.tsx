import { useState } from "react";
import { useNavigate } from "react-router-dom";
import Button from "../components/ui/Button";
import DataTable, { type Column } from "../components/ui/DataTable";
import { ErrorMessage } from "../components/ui/Feedback";
import Panel from "../components/ui/Panel";
import PriceChange from "../components/ui/PriceChange";
import SearchBar from "../components/ui/SearchBar";
import { useApi } from "../hooks/useApi";
import { ApiError, api } from "../services/api";
import type { Company, WatchItem } from "../types/api";
import { formatDate, formatNumber, formatPrice } from "../utils/format";

const pctOrNa = (v: number | null) => (v == null ? "n/a" : `${formatNumber(v, 1)}%`);

export default function Watchlist() {
  const navigate = useNavigate();
  const list = useApi(() => api.getWatchlist(), []);
  const [message, setMessage] = useState<string | null>(null);

  const add = async (c: Company) => {
    setMessage(null);
    try {
      await api.addToWatchlist(c.symbol, c.exchange);
      list.reload();
    } catch (e) {
      setMessage(e instanceof ApiError ? e.message : "Could not add that stock.");
    }
  };
  const remove = async (i: WatchItem) => {
    setMessage(null);
    try {
      await api.removeFromWatchlist(i.symbol, i.exchange);
      list.reload();
    } catch (e) {
      setMessage(e instanceof ApiError ? e.message : "Could not remove that stock.");
    }
  };

  const columns: Column<WatchItem>[] = [
    {
      key: "symbol", header: "Stock", sortValue: (r) => r.symbol,
      render: (r) => (
        <span><span className="font-medium">{r.symbol}</span><span className="ml-2 text-muted">{r.name}</span></span>
      ),
    },
    { key: "exchange", header: "Exchange", sortValue: (r) => r.exchange },
    { key: "price", header: "Last close", align: "right", sortValue: (r) => r.price ?? -1, render: (r) => formatPrice(r.price, r.currency, r.asset_type) },
    { key: "day", header: "Day", align: "right", sortValue: (r) => r.change_pct ?? -999, render: (r) => <PriceChange value={r.change_pct} /> },
    { key: "m1", header: "1 month", align: "right", sortValue: (r) => r.return_1m_pct ?? -999, render: (r) => <PriceChange value={r.return_1m_pct} /> },
    { key: "y1", header: "1 year", align: "right", sortValue: (r) => r.return_1y_pct ?? -999, render: (r) => <PriceChange value={r.return_1y_pct} /> },
    { key: "vol", header: "Volatility, 1 year", align: "right", sortValue: (r) => r.volatility_1y_pct ?? -1, render: (r) => pctOrNa(r.volatility_1y_pct) },
    {
      key: "remove", header: "", align: "right",
      render: (r) => (
        <Button variant="ghost" onClick={(e) => { e.stopPropagation(); void remove(r); }} aria-label={`Remove ${r.symbol} from the watchlist`}>
          Remove
        </Button>
      ),
    },
  ];

  const items = list.data ?? [];
  const asOf = items.map((i) => i.as_of).filter((d): d is string => !!d).sort().at(-1);

  return (
    <div className="space-y-6">
      <div>
        <h1 className="font-serif text-3xl font-medium">Watchlist</h1>
        <p className="mt-1 max-w-prose text-sm text-muted">
          Stocks you follow, kept in this browser. Figures use the latest stored daily close
          {asOf ? `, ${formatDate(asOf)}` : ""}. Volatility is the annualised standard deviation of daily log returns.
        </p>
      </div>

      <Panel title="Add a stock">
        <div className="max-w-md"><SearchBar onSelect={add} label="Add a stock to the watchlist" placeholder="Search by name or symbol" /></div>
        {message && <p role="alert" className="mt-3 text-sm text-down">{message}</p>}
      </Panel>

      {list.error ? (
        <ErrorMessage message={list.error.message} onRetry={list.reload} />
      ) : (
        <Panel flush>
          <DataTable
            columns={columns} rows={items} rowKey={(r) => `${r.symbol}-${r.exchange}`} loading={list.loading}
            empty="No stocks yet. Search above, or press Watch on any stock page."
            onRowClick={(r) => navigate(`/stocks/${encodeURIComponent(r.symbol)}?exchange=${encodeURIComponent(r.exchange)}`)}
          />
        </Panel>
      )}
    </div>
  );
}
