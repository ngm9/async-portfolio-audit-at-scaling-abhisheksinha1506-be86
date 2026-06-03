from pydantic import BaseModel, Field, field_validator
from typing import List, Dict, Optional
import re


class TradeSummary(BaseModel):
    """Input schema for creating a trade."""
    ticker: str = Field(..., min_length=1, max_length=10, description="Stock ticker symbol")
    side: str = Field(..., description="Trade side: 'buy' or 'sell'")
    amount: float = Field(..., gt=0, description="Number of shares (must be positive)")
    price: float = Field(..., gt=0, description="Price per share (must be positive)")

    @field_validator("ticker")
    @classmethod
    def validate_ticker(cls, v: str) -> str:
        v = v.strip().upper()
        if not re.match(r"^[A-Z]{1,10}$", v):
            raise ValueError("Ticker must be 1-10 uppercase letters only")
        return v

    @field_validator("side")
    @classmethod
    def validate_side(cls, v: str) -> str:
        v = v.strip().lower()
        if v not in ("buy", "sell"):
            raise ValueError("Side must be 'buy' or 'sell'")
        return v


class TradeOut(BaseModel):
    """Output schema for a trade."""
    id: int
    portfolio_id: int
    ticker: str
    side: str
    amount: float
    price: float
    trade_time: str
    status: str


class AuditLogOut(BaseModel):
    """Output schema for an audit log entry."""
    id: int
    event_type: str
    log_timestamp: str
    event_data: Dict


class PortfolioSummary(BaseModel):
    """Output schema for a portfolio summary."""
    portfolio_id: int
    total_trades: int
    total_amount: float
    tickers: List[str]


class AuditVerification(BaseModel):
    """Output schema for audit trail verification."""
    trade_id: int
    verified: bool
    audit_count: int
    message: str


class ComplianceReport(BaseModel):
    """Output schema for a compliance / regulatory report."""
    start_date: str
    end_date: str
    total_trades: int
    total_volume: float
    buy_count: int
    sell_count: int
    unique_tickers: int
    audit_coverage_pct: float


class PruneResult(BaseModel):
    """Output schema for the data-retention prune endpoint."""
    deleted_count: int
    retention_days: int
    message: str