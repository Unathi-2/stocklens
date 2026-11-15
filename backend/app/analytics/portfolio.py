"""Paper portfolio maths. Pure functions, no web or database code.

Conventions
- Every trade is a Fill at the close of its date, with the price already in the portfolio currency per share.
- Cash starts at initial_cash. Trades and fees are the only cash flows, so the NAV series is a clean
  time weighted record and its returns need no adjustment for deposits.
- Positions use the weighted average cost method. A sale realises (price - average cost) per share, less its fee.
- NAV uses closing prices, not adjusted closes: dividends are not paid into cash, so the NAV is a price return.
- Risk structure (correlations, risk contributions) uses daily log returns of adjusted closes over the last
  year of days on which every holding traded.
"""
import math
from dataclasses import dataclass
from datetime import date

import numpy as np
import pandas as pd

from app.analytics import risk
from app.analytics.returns import TRADING_DAYS

STRUCTURE_WINDOW = 252
STRUCTURE_MIN_OBSERVATIONS = 60
EPS = 1e-6


@dataclass(frozen=True)
class Fill:
    date: date
    company_id: int
    symbol: str
    side: str  # "buy" or "sell"
    quantity: float
    price: float  # per share, portfolio currency
    fee: float  # portfolio currency
    order: int = 0  # creation order, breaks ties between trades on one day


def _ordered(fills: list[Fill]) -> list[Fill]:
    return sorted(fills, key=lambda f: (f.date, f.order))


def check_sequence(fills: list[Fill], initial_cash: float) -> str | None:
    """Replay the trades in time order. Returns a message for the first impossible trade, or None."""
    cash, held = float(initial_cash), {}
    for f in _ordered(fills):
        have = held.get(f.company_id, 0.0)
        if f.side == "buy":
            cost = f.quantity * f.price + f.fee
            if cost > cash + EPS:
                return f"Not enough cash on {f.date}: buying {f.quantity:g} {f.symbol} costs {cost:,.2f} and cash is {cash:,.2f}."
            cash -= cost
            held[f.company_id] = have + f.quantity
        else:
            if f.quantity > have + EPS:
                return f"Cannot sell {f.quantity:g} {f.symbol} on {f.date}: only {have:g} held."
            cash += f.quantity * f.price - f.fee
            held[f.company_id] = have - f.quantity
    return None


def positions(fills: list[Fill]) -> dict[int, dict]:
    """Quantity, cost basis, average cost and realised profit per company, by weighted average cost."""
    book: dict[int, dict] = {}
    for f in _ordered(fills):
        p = book.setdefault(f.company_id, {"quantity": 0.0, "cost_basis": 0.0, "realised_pnl": 0.0, "fees": 0.0})
        p["fees"] += f.fee
        if f.side == "buy":
            p["quantity"] += f.quantity
            p["cost_basis"] += f.quantity * f.price + f.fee
        else:
            avg = p["cost_basis"] / p["quantity"] if p["quantity"] > EPS else 0.0
            p["realised_pnl"] += f.quantity * (f.price - avg) - f.fee
            p["quantity"] -= f.quantity
            p["cost_basis"] -= avg * f.quantity
            if p["quantity"] < EPS:
                p["quantity"], p["cost_basis"] = 0.0, 0.0
    for p in book.values():
        p["avg_cost"] = p["cost_basis"] / p["quantity"] if p["quantity"] > EPS else None
    return book


def cash_balance(fills: list[Fill], initial_cash: float) -> float:
    cash = float(initial_cash)
    for f in fills:
        cash += (-1 if f.side == "buy" else 1) * f.quantity * f.price + (-f.fee)
    return cash


def nav_frame(fills: list[Fill], closes: pd.DataFrame, initial_cash: float) -> pd.DataFrame:
    """Daily cash, invested value and NAV from the first trade date to the last price date.

    closes: close per share in portfolio currency, one column per company id, indexed by date.
    Missing days are carried forward, so a market holiday keeps the last price.
    """
    if not fills:
        return pd.DataFrame(columns=["cash", "invested", "nav"], dtype=float)
    first = min(f.date for f in fills)
    px = closes.sort_index().ffill()
    px = px[px.index >= pd.Timestamp(first)]
    idx = px.index
    qty = pd.DataFrame(0.0, index=idx, columns=px.columns)
    flow = pd.Series(0.0, index=idx)
    for f in fills:
        t = pd.Timestamp(f.date)
        if t not in idx:  # a fill date always has a bar, but stay safe
            continue
        qty.loc[t, f.company_id] += f.quantity if f.side == "buy" else -f.quantity
        flow.loc[t] += (-1 if f.side == "buy" else 1) * f.quantity * f.price - f.fee
    qty = qty.cumsum()
    cash = initial_cash + flow.cumsum()
    invested = (qty * px.fillna(0.0)).sum(axis=1)
    return pd.DataFrame({"cash": cash, "invested": invested, "nav": cash + invested})


def risk_structure(prices: pd.DataFrame, weights: dict[str, float]) -> dict | None:
    """Correlations, volatilities and risk contributions of the current holdings.

    prices: adjusted closes, one column per symbol. weights: market value over NAV for each held symbol
    (cash is the remainder and carries no risk). Returns None when the common history is too short.
    """
    cols = [c for c in prices.columns if c in weights and weights[c] > 0]
    if not cols:
        return None
    rets = np.log(prices[cols]).diff().dropna().tail(STRUCTURE_WINDOW)
    if len(rets) < STRUCTURE_MIN_OBSERVATIONS:
        return None
    cov = rets.cov().to_numpy() * TRADING_DAYS
    w = np.array([weights[c] for c in cols])
    vol = np.sqrt(np.diag(cov))
    var_p = float(w @ cov @ w)
    if var_p <= 0:
        return None
    sleeve = w / w.sum()
    sleeve_vol = math.sqrt(float(sleeve @ cov @ sleeve))
    contrib = w * (cov @ w) / var_p
    corr = rets.corr().to_numpy() if len(cols) > 1 else np.array([[1.0]])
    pairs = corr[np.triu_indices(len(cols), k=1)]
    return {
        "symbols": cols,
        "observations": int(len(rets)),
        "volatility_pct": [float(v * 100) for v in vol],
        "contribution_pct": [float(c * 100) for c in contrib],
        "correlation": [[float(x) for x in row] for row in corr],
        "portfolio_volatility_pct": math.sqrt(var_p) * 100,
        "diversification_ratio": float(sleeve @ vol / sleeve_vol) if sleeve_vol > 0 else None,
        "average_correlation": float(pairs.mean()) if len(pairs) else None,
    }


def analyse(nav: pd.Series, risk_free_pct: float = 0.0) -> dict:
    """Return and risk statistics of the NAV series. Statistics that need more history come back as None."""
    notes: list[str] = []
    out: dict = {"summary": None, "drawdown": None, "var": [], "notes": notes}
    if len(nav) < 2:
        notes.append("Place a trade to start the NAV history.")
        return out
    out["drawdown"] = {**risk.drawdown_detail(nav), "series": risk.drawdown_series(nav)}
    if len(nav) < risk.MIN_OBSERVATIONS:
        notes.append(f"Risk statistics need at least {risk.MIN_OBSERVATIONS} trading days of history. This portfolio has {len(nav)}.")
        return out
    summary = risk.ratios(nav, risk_free_pct)
    span_days = (nav.index[-1] - nav.index[0]).days
    if span_days < 365:
        summary["annualised_return_pct"] = None
        summary["calmar"] = None
        notes.append("Under a year of history: annualised return and Calmar ratio are not shown.")
    out["summary"] = summary
    simple = nav.pct_change().dropna()
    out["var"] = [risk.value_at_risk(simple, c) for c in risk.CONFIDENCE_LEVELS]
    return out
