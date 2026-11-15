import datetime as dt
from datetime import date, datetime
from typing import Literal

from pydantic import BaseModel, Field

from app.schemas.stock import DrawdownOut, PointOut, RiskSummaryOut, VarRowOut


class WatchItemOut(BaseModel):
    symbol: str
    name: str
    exchange: str
    currency: str
    asset_type: str
    added_at: datetime
    as_of: date | None = None
    price: float | None = None
    change_pct: float | None = None
    return_1m_pct: float | None = None
    return_1y_pct: float | None = None
    volatility_1y_pct: float | None = None


class RemovedOut(BaseModel):
    removed: bool


class PortfolioCreate(BaseModel):
    name: str = Field(min_length=1, max_length=60)
    currency: Literal["ZAR", "USD"]
    initial_cash: float = Field(ge=1000, le=1_000_000_000)
    fee_bps: float = Field(0, ge=0, le=500, description="Commission in basis points of trade value")


class TradeCreate(BaseModel):
    symbol: str = Field(min_length=1, max_length=20)
    exchange: str | None = None
    side: Literal["buy", "sell"]
    quantity: int = Field(ge=1, le=100_000_000)
    date: dt.date | None = Field(None, description="Defaults to the latest stored trading day of the stock")


class TradeOut(BaseModel):
    id: int
    date: date
    symbol: str
    name: str
    exchange: str
    side: str
    quantity: int
    price: float  # quote unit of the stock (JSE: cents)
    value: float  # portfolio currency
    fee: float


class PositionOut(BaseModel):
    symbol: str
    name: str
    exchange: str
    quantity: int
    avg_cost: float | None  # per share, portfolio currency
    last_price: float  # per share, portfolio currency
    market_value: float
    weight_pct: float
    unrealised_pnl: float
    unrealised_pct: float | None
    realised_pnl: float


class PortfolioOut(BaseModel):
    id: int
    name: str
    currency: str
    initial_cash: float
    fee_bps: float
    created_at: datetime
    cash: float
    invested: float
    nav: float
    as_of: date | None
    total_return_pct: float
    realised_pnl: float
    unrealised_pnl: float
    fees_paid: float
    trade_count: int


class PortfolioDetailOut(PortfolioOut):
    positions: list[PositionOut]


class StructureOut(BaseModel):
    symbols: list[str]
    observations: int
    volatility_pct: list[float]
    contribution_pct: list[float]
    correlation: list[list[float]]
    portfolio_volatility_pct: float
    diversification_ratio: float | None
    average_correlation: float | None


class PortfolioAnalysisOut(BaseModel):
    nav: list[PointOut]
    cumulative_return: list[PointOut]  # percent of initial cash
    summary: RiskSummaryOut | None
    drawdown: DrawdownOut | None
    var: list[VarRowOut]
    structure: StructureOut | None
    notes: list[str]
