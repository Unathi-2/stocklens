from datetime import date, datetime
from decimal import Decimal

from sqlalchemy import CheckConstraint, Date, DateTime, ForeignKey, Integer, Numeric, String, UniqueConstraint, func
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.core.database import Base


class WatchlistItem(Base):
    """One followed instrument. A workspace is an anonymous browser identity, not a user account."""

    __tablename__ = "watchlist_items"
    __table_args__ = (UniqueConstraint("workspace_id", "company_id", name="uq_watchlist_workspace_company"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    workspace_id: Mapped[str] = mapped_column(String(64), index=True)
    company_id: Mapped[int] = mapped_column(ForeignKey("companies.id", ondelete="CASCADE"))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class PaperPortfolio(Base):
    """A simulated portfolio in one currency. Cash starts at initial_cash and only trades change it."""

    __tablename__ = "paper_portfolios"
    __table_args__ = (
        CheckConstraint("initial_cash > 0", name="ck_portfolio_cash_positive"),
        CheckConstraint("fee_bps >= 0", name="ck_portfolio_fee_nonnegative"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    workspace_id: Mapped[str] = mapped_column(String(64), index=True)
    name: Mapped[str] = mapped_column(String(60))
    currency: Mapped[str] = mapped_column(String(3))  # ZAR or USD
    initial_cash: Mapped[Decimal] = mapped_column(Numeric(18, 2))
    fee_bps: Mapped[Decimal] = mapped_column(Numeric(6, 2), default=0)  # commission, basis points of trade value
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())

    trades: Mapped[list["PaperTrade"]] = relationship(
        back_populates="portfolio", cascade="all, delete-orphan", order_by="PaperTrade.trade_date, PaperTrade.id"
    )


class PaperTrade(Base):
    """A simulated fill at the stored close of trade_date. price is in the instrument's quote unit (JSE: cents)."""

    __tablename__ = "paper_trades"
    __table_args__ = (
        CheckConstraint("side in ('buy', 'sell')", name="ck_trade_side"),
        CheckConstraint("quantity > 0", name="ck_trade_quantity_positive"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    portfolio_id: Mapped[int] = mapped_column(ForeignKey("paper_portfolios.id", ondelete="CASCADE"), index=True)
    company_id: Mapped[int] = mapped_column(ForeignKey("companies.id", ondelete="CASCADE"))
    trade_date: Mapped[date] = mapped_column(Date)
    side: Mapped[str] = mapped_column(String(4))
    quantity: Mapped[int] = mapped_column(Integer)
    price: Mapped[Decimal] = mapped_column(Numeric(18, 6))
    fee: Mapped[Decimal] = mapped_column(Numeric(18, 4), default=0)  # in the portfolio currency
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())

    portfolio: Mapped["PaperPortfolio"] = relationship(back_populates="trades")
