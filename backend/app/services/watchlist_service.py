"""Watchlists. A workspace id from the browser stands in for a user account."""
import math
import re
from datetime import timedelta

import numpy as np
import pandas as pd
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.core.errors import ClientError, NoPriceData
from app.models import Company, PriceHistory, WatchlistItem
from app.schemas.portfolio import WatchItemOut
from app.services import stock_service as svc

MAX_WATCHLIST = 30
_WORKSPACE = re.compile(r"^[A-Za-z0-9-]{16,64}$")


def clean_workspace(raw: str | None) -> str:
    if not raw or not _WORKSPACE.match(raw):
        raise ClientError(400, "workspace_required", "Send a workspace id of 16 to 64 letters, digits or hyphens in the X-Workspace-Id header.")
    return raw


def _metrics(db: Session, companies: list[Company]) -> dict[int, dict]:
    ids = [c.id for c in companies]
    if not ids:
        return {}
    latest = db.scalar(select(func.max(PriceHistory.date)).where(PriceHistory.company_id.in_(ids)))
    if latest is None:
        return {}
    rows = db.execute(
        select(PriceHistory.company_id, PriceHistory.date, PriceHistory.adjusted_close).where(
            PriceHistory.company_id.in_(ids), PriceHistory.date >= latest - timedelta(days=400)
        )
    ).all()
    df = pd.DataFrame(rows, columns=["company_id", "date", "price"])
    df["price"] = df["price"].astype(float)
    out: dict[int, dict] = {}
    for cid, grp in df.groupby("company_id"):
        s = pd.Series(grp["price"].to_numpy(), index=pd.to_datetime(grp["date"])).sort_index()
        last = s.index[-1]

        def back(days: int) -> float | None:
            base = s.asof(last - timedelta(days=days))
            return float(s.iloc[-1] / base * 100 - 100) if base is not None and not math.isnan(base) else None

        r = np.log(s).diff().dropna().tail(252)
        out[int(cid)] = {
            "return_1m_pct": back(31),
            "return_1y_pct": back(366),
            "volatility_1y_pct": float(r.std(ddof=1) * math.sqrt(252) * 100) if len(r) >= 60 else None,
        }
    return out


def list_items(db: Session, workspace: str) -> list[WatchItemOut]:
    rows = db.execute(
        select(WatchlistItem, Company)
        .join(Company, Company.id == WatchlistItem.company_id)
        .where(WatchlistItem.workspace_id == workspace)
        .order_by(WatchlistItem.created_at.desc(), WatchlistItem.id.desc())
    ).all()
    companies = [c for _, c in rows]
    metrics = _metrics(db, companies)
    out = []
    for item, c in rows:
        data = {
            "symbol": c.symbol, "name": c.name, "exchange": c.exchange, "currency": c.currency,
            "asset_type": c.asset_type, "added_at": item.created_at, **metrics.get(c.id, {}),
        }
        try:
            q = svc.build_quote(db, c)
            data.update(as_of=q.as_of, price=q.price, change_pct=q.change_pct)
        except NoPriceData:
            pass
        out.append(WatchItemOut(**data))
    return out


def add_item(db: Session, workspace: str, symbol: str, exchange: str | None) -> WatchItemOut:
    company = svc.find_company(db, symbol, exchange)
    exists = db.scalar(
        select(WatchlistItem.id).where(WatchlistItem.workspace_id == workspace, WatchlistItem.company_id == company.id)
    )
    if exists is None:
        count = db.scalar(select(func.count()).select_from(WatchlistItem).where(WatchlistItem.workspace_id == workspace))
        if count >= MAX_WATCHLIST:
            raise ClientError(409, "limit_reached", f"A watchlist holds at most {MAX_WATCHLIST} stocks. Remove one first.")
        db.add(WatchlistItem(workspace_id=workspace, company_id=company.id))
        db.commit()
    return next(i for i in list_items(db, workspace) if i.symbol == company.symbol and i.exchange == company.exchange)


def remove_item(db: Session, workspace: str, symbol: str, exchange: str | None) -> bool:
    company = svc.find_company(db, symbol, exchange)
    item = db.scalar(
        select(WatchlistItem).where(WatchlistItem.workspace_id == workspace, WatchlistItem.company_id == company.id)
    )
    if item is None:
        return False
    db.delete(item)
    db.commit()
    return True
