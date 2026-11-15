import { useEffect, useState } from "react";
import { api } from "../../services/api";
import Button from "./Button";
import Icon from "./Icon";

/** Star toggle for the watchlist. Reads the list once, then updates it on click. */
export default function WatchButton({ symbol, exchange }: { symbol: string; exchange: string }) {
  const [watching, setWatching] = useState<boolean | null>(null);
  const [busy, setBusy] = useState(false);
  const [failed, setFailed] = useState(false);

  useEffect(() => {
    let cancelled = false;
    setWatching(null);
    api
      .getWatchlist()
      .then((r) => !cancelled && setWatching(r.data.some((i) => i.symbol === symbol && i.exchange === exchange)))
      .catch(() => !cancelled && setWatching(false));
    return () => {
      cancelled = true;
    };
  }, [symbol, exchange]);

  const toggle = async () => {
    setBusy(true);
    setFailed(false);
    try {
      if (watching) await api.removeFromWatchlist(symbol, exchange);
      else await api.addToWatchlist(symbol, exchange);
      setWatching(!watching);
    } catch {
      setFailed(true);
    } finally {
      setBusy(false);
    }
  };

  return (
    <span className="inline-flex items-center gap-2">
      <Button onClick={toggle} disabled={busy || watching === null} aria-pressed={watching === true}>
        <Icon name="star" size={16} className={watching ? "text-accent" : undefined} />
        {watching ? "Watching" : "Watch"}
      </Button>
      {failed && <span role="alert" className="text-sm text-down">Could not update the watchlist.</span>}
    </span>
  );
}
