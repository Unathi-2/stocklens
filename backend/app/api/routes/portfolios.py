from fastapi import APIRouter, Depends, Header, Query
from sqlalchemy.orm import Session

from app.core.database import get_db
from app.schemas.portfolio import (
    PortfolioAnalysisOut, PortfolioCreate, PortfolioDetailOut, PortfolioOut, RemovedOut, TradeCreate, TradeOut,
)
from app.schemas.stock import Envelope
from app.services import portfolio_service as svc
from app.services.watchlist_service import clean_workspace

router = APIRouter(prefix="/api/v1/portfolios", tags=["portfolios"])

Workspace = Header(None, alias="X-Workspace-Id", description="Anonymous browser identity that owns the portfolio")


@router.get("", response_model=Envelope[list[PortfolioOut]])
def list_portfolios(workspace: str | None = Workspace, db: Session = Depends(get_db)):
    rows = svc.list_all(db, clean_workspace(workspace))
    return {"data": rows, "meta": {"count": len(rows), "limit": svc.MAX_PORTFOLIOS}}


@router.post("", response_model=Envelope[PortfolioDetailOut], status_code=201)
def create_portfolio(body: PortfolioCreate, workspace: str | None = Workspace, db: Session = Depends(get_db)):
    return {"data": svc.create(db, clean_workspace(workspace), body)}


@router.get("/{portfolio_id}", response_model=Envelope[PortfolioDetailOut])
def get_portfolio(portfolio_id: int, workspace: str | None = Workspace, db: Session = Depends(get_db)):
    return {"data": svc.get(db, clean_workspace(workspace), portfolio_id), "meta": {"valuation": "latest stored close"}}


@router.delete("/{portfolio_id}", response_model=Envelope[RemovedOut])
def delete_portfolio(portfolio_id: int, workspace: str | None = Workspace, db: Session = Depends(get_db)):
    svc.delete(db, clean_workspace(workspace), portfolio_id)
    return {"data": {"removed": True}}


@router.get("/{portfolio_id}/trades", response_model=Envelope[list[TradeOut]])
def list_trades(portfolio_id: int, workspace: str | None = Workspace, db: Session = Depends(get_db)):
    rows = svc.list_trades(db, clean_workspace(workspace), portfolio_id)
    return {"data": rows, "meta": {"count": len(rows), "limit": svc.MAX_TRADES}}


@router.post("/{portfolio_id}/trades", response_model=Envelope[TradeOut], status_code=201)
def add_trade(portfolio_id: int, body: TradeCreate, workspace: str | None = Workspace, db: Session = Depends(get_db)):
    return {"data": svc.add_trade(db, clean_workspace(workspace), portfolio_id, body), "meta": {"fill": "close of the trade date"}}


@router.delete("/{portfolio_id}/trades/{trade_id}", response_model=Envelope[RemovedOut])
def delete_trade(portfolio_id: int, trade_id: int, workspace: str | None = Workspace, db: Session = Depends(get_db)):
    svc.delete_trade(db, clean_workspace(workspace), portfolio_id, trade_id)
    return {"data": {"removed": True}}


@router.get("/{portfolio_id}/analysis", response_model=Envelope[PortfolioAnalysisOut])
def analyse_portfolio(
    portfolio_id: int,
    risk_free: float = Query(0.0, ge=0, le=30, description="Annual risk free rate in percent"),
    workspace: str | None = Workspace,
    db: Session = Depends(get_db),
):
    return {"data": svc.analyse(db, clean_workspace(workspace), portfolio_id, risk_free)}
