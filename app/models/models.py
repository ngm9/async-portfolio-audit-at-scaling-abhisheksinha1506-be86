"""
SQLAlchemy ORM models for the trading platform.

Models mirror the init_database.sql schema exactly, including all indexes.
"""
from sqlalchemy import (
    BigInteger, Column, DateTime, Float, ForeignKey,
    Index, String, UniqueConstraint, JSON,
)
from sqlalchemy.orm import relationship

from app.database import Base


class Portfolio(Base):
    """Represents a named investment portfolio owned by a user."""

    __tablename__ = "portfolios"
    __table_args__ = (
        UniqueConstraint("owner", "name", name="uq_portfolio_owner_name"),
        Index("idx_portfolios_owner", "owner"),
    )

    id = Column(BigInteger, primary_key=True)
    owner = Column(String(100), nullable=False)
    name = Column(String(100), nullable=False)

    trades = relationship("Trade", back_populates="portfolio", cascade="all, delete-orphan")


class Trade(Base):
    """Records a single buy/sell trade execution within a portfolio."""

    __tablename__ = "trades"
    __table_args__ = (
        # Fast join: portfolio → trades
        Index("idx_trades_portfolio_id", "portfolio_id"),
        # Covering index for portfolio summary single-scan (no heap fetch needed)
        Index("idx_trades_portfolio_summary", "portfolio_id", "trade_time", postgresql_include=["amount", "ticker"]),
        # Ticker + time lookups (market feeds, trade history)
        Index("idx_trades_ticker_time", "ticker", "trade_time"),
        # Partial index: active/pending trades only
        Index(
            "idx_trades_status_active",
            "status",
            postgresql_where="status IN ('executed', 'pending')",
        ),
    )

    id = Column(BigInteger, primary_key=True)
    portfolio_id = Column(
        BigInteger,
        ForeignKey("portfolios.id", ondelete="CASCADE"),
        nullable=False,
    )
    ticker = Column(String(16), nullable=False)
    side = Column(String(8), nullable=False)
    amount = Column(Float, nullable=False)
    price = Column(Float, nullable=False)
    trade_time = Column(DateTime, nullable=False)
    status = Column(String(16), nullable=False)

    portfolio = relationship("Portfolio", back_populates="trades")
    audit_logs = relationship("AuditLog", back_populates="trade", cascade="all, delete-orphan")


class MarketData(Base):
    """Stores historical price and volume snapshots for a ticker."""

    __tablename__ = "market_data"
    __table_args__ = (
        # BRIN: compact range index on monotonically-increasing timestamps
        Index("idx_market_data_timestamp_brin", "trade_time", postgresql_using="brin"),
        # B-tree: ticker + time range scans
        Index("idx_market_data_ticker_btree", "ticker", "trade_time"),
    )

    id = Column(BigInteger, primary_key=True)
    ticker = Column(String(16), nullable=False)
    trade_time = Column(DateTime, nullable=False)
    price = Column(Float, nullable=False)
    volume = Column(Float, nullable=False)
    extra_json = Column(JSON)


class AuditLog(Base):
    """Immutable compliance audit trail for trade lifecycle events."""

    __tablename__ = "audit_logs"
    __table_args__ = (
        # Fast trade_id → audit log join
        Index("idx_audit_logs_trade_id_time", "trade_id", "log_timestamp"),
        # BRIN: range scans over time windows (regulatory reporting)
        Index("idx_audit_logs_timestamp_brin", "log_timestamp", postgresql_using="brin"),
    )

    id = Column(BigInteger, primary_key=True)
    trade_id = Column(
        BigInteger,
        ForeignKey("trades.id", ondelete="CASCADE"),
        nullable=False,
    )
    event_type = Column(String(32), nullable=False)
    event_data = Column(JSON, nullable=False)
    log_timestamp = Column(DateTime, nullable=False)

    trade = relationship("Trade", back_populates="audit_logs")