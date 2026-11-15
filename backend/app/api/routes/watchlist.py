from fastapi import APIRouter, Depends, Header, Query
from sqlalchemy.orm import Session

from app.core.database import get_db
from app.schemas.portfolio import RemovedOut, WatchItemOut
from app.schemas.stock import Envelope
from app.services import watchlist_service as svc

router = APIRouter(prefix="/api/v1/watchlist", tags=["watchlist"])

Exchange = Query(None, description="Exchange filter, needed only when a symbol exists on several exchanges")
Workspace = Header(None, alias="X-Workspace-Id", description="Anonymous browser identity that owns the list")


@router.get("", response_model=Envelope[list[WatchItemOut]])
def list_watchlist(workspace: str | None = Workspace, db: Session = Depends(get_db)):
    ws = svc.clean_workspace(workspace)
    items = svc.list_items(db, ws)
    return {"data": items, "meta": {"count": len(items), "limit": svc.MAX_WATCHLIST}}


@router.put("/{symbol}", response_model=Envelope[WatchItemOut])
def add_to_watchlist(symbol: str, exchange: str | None = Exchange, workspace: str | None = Workspace, db: Session = Depends(get_db)):
    return {"data": svc.add_item(db, svc.clean_workspace(workspace), symbol, exchange)}


@router.delete("/{symbol}", response_model=Envelope[RemovedOut])
def remove_from_watchlist(symbol: str, exchange: str | None = Exchange, workspace: str | None = Workspace, db: Session = Depends(get_db)):
    return {"data": {"removed": svc.remove_item(db, svc.clean_workspace(workspace), symbol, exchange)}}
