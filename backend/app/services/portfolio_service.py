"""Paper portfolios: creation, simulated trades, valuation and analysis."""
from datetime import date

import numpy as np
import pandas as pd
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.analytics import portfolio as pf
from app.core.errors import ClientError
from app.models import Company, PaperPortfolio, PaperTrade, PriceHistory
from app.schemas.portfolio import (
    PortfolioAnalysisOut, PortfolioCreate, PortfolioDetailOut, PortfolioOut, PositionOut, TradeCreate, TradeOut,
)
from app.schemas.stock import PointOut
from app.services import stock_service as svc

MAX_PORTFOLIOS = 5
MAX_TRADES = 500


def portfolio_currency(c: Company) -> str:
    """JSE equities are quoted in cents (ZAc) and belong to rand portfolios."""
    return "ZAR" if c.currency in ("ZAc", "ZAR") else c.currency


def unit_divisor(c: Company) -> float:
    return 100.0 if c.currency == "ZAc" else 1.0


def _owned(db: Session, workspace: str, portfolio_id: int) -> PaperPortfolio:
    p = db.scalar(select(PaperPortfolio).where(PaperPortfolio.id == portfolio_id, PaperPortfolio.workspace_id == workspace))
    if p is None:
        raise ClientError(404, "portfolio_not_found", "No such portfolio in this workspace.")
    return p


def _companies(db: Session, ids: set[int]) -> dict[int, Company]:
    if not ids:
        return {}
    return {c.id: c for c in db.scalars(select(Company).where(Company.id.in_(ids)))}


def _fills(trades: list[PaperTrade], companies: dict[int, Company]) -> list[pf.Fill]:
    return [
        pf.Fill(
            date=t.trade_date, company_id=t.company_id, symbol=companies[t.company_id].symbol, side=t.side,
            quantity=float(t.quantity), price=float(t.price) / unit_divisor(companies[t.company_id]),
            fee=float(t.fee), order=t.id or 10**12,
        )
        for t in trades
    ]


def _closes(db: Session, companies: dict[int, Company], since: date | None, column=PriceHistory.close) -> pd.DataFrame:
    """One column per company id. since=None loads everything."""
    if not companies:
        return pd.DataFrame()
    q = select(PriceHistory.company_id, PriceHistory.date, column).where(PriceHistory.company_id.in_(list(companies)))
    if since is not None:
        q = q.where(PriceHistory.date >= since)
    df = pd.DataFrame(db.execute(q).all(), columns=["company_id", "date", "value"])
    if df.empty:
        return pd.DataFrame(columns=list(companies), dtype=float)
    df["value"] = df["value"].astype(float)
    wide = df.pivot(index="date", columns="company_id", values="value").sort_index()
    wide.index = pd.to_datetime(wide.index)
    return wide


def create(db: Session, workspace: str, body: PortfolioCreate) -> PortfolioOut:
    name = body.name.strip()
    if not name:
        raise ClientError(422, "invalid_parameter", "Give the portfolio a name.")
    count = db.scalar(select(func.count()).select_from(PaperPortfolio).where(PaperPortfolio.workspace_id == workspace))
    if count >= MAX_PORTFOLIOS:
        raise ClientError(409, "limit_reached", f"A workspace holds at most {MAX_PORTFOLIOS} portfolios. Delete one first.")
    p = PaperPortfolio(
        workspace_id=workspace, name=name, currency=body.currency, initial_cash=body.initial_cash, fee_bps=body.fee_bps
    )
    db.add(p)
    db.commit()
    return _detail(db, p)


def list_all(db: Session, workspace: str) -> list[PortfolioOut]:
    rows = list(db.scalars(select(PaperPortfolio).where(PaperPortfolio.workspace_id == workspace).order_by(PaperPortfolio.id)))
    return [PortfolioOut(**_detail(db, p).model_dump(exclude={"positions"})) for p in rows]


def delete(db: Session, workspace: str, portfolio_id: int) -> None:
    db.delete(_owned(db, workspace, portfolio_id))
    db.commit()


def _detail(db: Session, p: PaperPortfolio) -> PortfolioDetailOut:
    trades = list(p.trades)
    companies = _companies(db, {t.company_id for t in trades})
    fills = _fills(trades, companies)
    initial = float(p.initial_cash)
    book = pf.positions(fills)
    cash = pf.cash_balance(fills, initial)

    last_prices: dict[int, float] = {}
    as_of = None
    if book:
        px = _closes(db, companies, None).ffill()
        for cid in book:
            last_prices[cid] = float(px[cid].iloc[-1]) / unit_divisor(companies[cid])
        as_of = px.index[-1].date()

    rows, invested, unrealised = [], 0.0, 0.0
    for cid, b in book.items():
        if b["quantity"] <= pf.EPS:
            continue
        mv = b["quantity"] * last_prices[cid]
        pnl = mv - b["cost_basis"]
        invested += mv
        unrealised += pnl
        rows.append((cid, b, mv, pnl))
    nav = cash + invested
    positions = [
        PositionOut(
            symbol=companies[cid].symbol, name=companies[cid].name, exchange=companies[cid].exchange,
            quantity=int(round(b["quantity"])), avg_cost=b["avg_cost"], last_price=last_prices[cid],
            market_value=mv, weight_pct=mv / nav * 100 if nav > 0 else 0.0, unrealised_pnl=pnl,
            unrealised_pct=pnl / b["cost_basis"] * 100 if b["cost_basis"] > 0 else None, realised_pnl=b["realised_pnl"],
        )
        for cid, b, mv, pnl in sorted(rows, key=lambda r: -r[2])
    ]
    return PortfolioDetailOut(
        id=p.id, name=p.name, currency=p.currency, initial_cash=initial, fee_bps=float(p.fee_bps), created_at=p.created_at,
        cash=cash, invested=invested, nav=nav, as_of=as_of, total_return_pct=(nav / initial - 1) * 100,
        realised_pnl=sum(b["realised_pnl"] for b in book.values()), unrealised_pnl=unrealised,
        fees_paid=sum(f.fee for f in fills), trade_count=len(trades), positions=positions,
    )


def get(db: Session, workspace: str, portfolio_id: int) -> PortfolioDetailOut:
    return _detail(db, _owned(db, workspace, portfolio_id))


def _trade_out(t: PaperTrade, c: Company) -> TradeOut:
    return TradeOut(
        id=t.id, date=t.trade_date, symbol=c.symbol, name=c.name, exchange=c.exchange, side=t.side,
        quantity=t.quantity, price=float(t.price), value=t.quantity * float(t.price) / unit_divisor(c), fee=float(t.fee),
    )


def list_trades(db: Session, workspace: str, portfolio_id: int) -> list[TradeOut]:
    p = _owned(db, workspace, portfolio_id)
    companies = _companies(db, {t.company_id for t in p.trades})
    return [_trade_out(t, companies[t.company_id]) for t in reversed(p.trades)]


def add_trade(db: Session, workspace: str, portfolio_id: int, body: TradeCreate) -> TradeOut:
    p = _owned(db, workspace, portfolio_id)
    company = svc.find_company(db, body.symbol, body.exchange)
    if company.asset_type == "index":
        raise ClientError(422, "trade_rejected", f"{company.symbol} is an index and cannot be traded.")
    if portfolio_currency(company) != p.currency:
        raise ClientError(
            422, "trade_rejected",
            f"{company.symbol} is quoted in {portfolio_currency(company)} and this portfolio is in {p.currency}. A portfolio holds one currency.",
        )
    if len(p.trades) >= MAX_TRADES:
        raise ClientError(409, "limit_reached", f"A portfolio holds at most {MAX_TRADES} trades.")

    first, last = db.execute(
        select(func.min(PriceHistory.date), func.max(PriceHistory.date)).where(PriceHistory.company_id == company.id)
    ).one()
    if last is None:
        raise ClientError(422, "trade_rejected", f"No price data is stored for {company.symbol}.")
    when = body.date or last
    close = db.scalar(select(PriceHistory.close).where(PriceHistory.company_id == company.id, PriceHistory.date == when))
    if close is None:
        raise ClientError(
            422, "trade_rejected",
            f"No close is stored for {company.symbol} on {when}. Choose a trading day between {first} and {last}.",
        )

    price = float(close)
    fee = body.quantity * price / unit_divisor(company) * float(p.fee_bps) / 10_000
    trade = PaperTrade(
        portfolio_id=p.id, company_id=company.id, trade_date=when, side=body.side,
        quantity=body.quantity, price=close, fee=round(fee, 4),
    )
    companies = _companies(db, {t.company_id for t in p.trades} | {company.id})
    problem = pf.check_sequence(_fills([*p.trades, trade], companies), float(p.initial_cash))
    if problem:
        raise ClientError(422, "trade_rejected", problem)
    p.trades.append(trade)
    db.commit()
    return _trade_out(trade, company)


def delete_trade(db: Session, workspace: str, portfolio_id: int, trade_id: int) -> None:
    p = _owned(db, workspace, portfolio_id)
    target = next((t for t in p.trades if t.id == trade_id), None)
    if target is None:
        raise ClientError(404, "trade_not_found", "No such trade in this portfolio.")
    rest = [t for t in p.trades if t.id != trade_id]
    companies = _companies(db, {t.company_id for t in p.trades})
    problem = pf.check_sequence(_fills(rest, companies), float(p.initial_cash))
    if problem:
        raise ClientError(409, "trade_rejected", f"Removing this trade would break a later one. {problem}")
    p.trades.remove(target)
    db.commit()


def _points(s: pd.Series) -> list[PointOut]:
    return [PointOut(date=ts.date(), value=float(v)) for ts, v in s.items()]


def analyse(db: Session, workspace: str, portfolio_id: int, risk_free_pct: float = 0.0) -> PortfolioAnalysisOut:
    p = _owned(db, workspace, portfolio_id)
    trades = list(p.trades)
    companies = _companies(db, {t.company_id for t in trades})
    fills = _fills(trades, companies)
    initial = float(p.initial_cash)
    empty = PortfolioAnalysisOut(
        nav=[], cumulative_return=[], summary=None, drawdown=None, var=[], structure=None,
        notes=["Place a trade to start the NAV history."],
    )
    if not fills:
        return empty

    first = min(f.date for f in fills)
    closes = _closes(db, companies, first)
    for cid, c in companies.items():
        closes[cid] = closes[cid] / unit_divisor(c) if cid in closes else np.nan
    frame = pf.nav_frame(fills, closes, initial)
    nav = frame["nav"]
    result = pf.analyse(nav, risk_free_pct)
    notes = list(result["notes"])

    drawdown = None
    if result["drawdown"] is not None:
        drawdown = {**result["drawdown"], "series": _points(result["drawdown"]["series"])}

    held = {cid: b for cid, b in pf.positions(fills).items() if b["quantity"] > pf.EPS}
    structure = None
    if held:
        last_nav = float(nav.iloc[-1])
        weights = {
            companies[cid].symbol: b["quantity"] * float(closes[cid].ffill().iloc[-1]) / last_nav for cid, b in held.items()
        }
        adj = _closes(db, {cid: companies[cid] for cid in held}, None, PriceHistory.adjusted_close)
        adj = adj.rename(columns={cid: companies[cid].symbol for cid in held}).tail(400)
        structure = pf.risk_structure(adj, weights)
        if structure is None:
            notes.append(f"Correlations and risk contributions need {pf.STRUCTURE_MIN_OBSERVATIONS} days of prices shared by every holding.")

    return PortfolioAnalysisOut(
        nav=_points(nav),
        cumulative_return=_points((nav / initial - 1) * 100),
        summary=result["summary"], drawdown=drawdown, var=result["var"], structure=structure, notes=notes,
    )
