"""
Enhanced API routes with:
- Input validation (via Pydantic schemas + Path constraints)
- Detailed exception handling (IntegrityError, OperationalError, TimeoutError)
- Per-request structured logging (trace_id, latency)
- Compliance endpoints: audit verification, regulatory report, data retention prune
- API-key protection on admin endpoints
"""

import os
import time
import datetime
import logging

from fastapi import APIRouter, Depends, BackgroundTasks, Path, Query, HTTPException
from sqlalchemy.future import select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.exc import IntegrityError, OperationalError
from sqlalchemy import func, delete

from app.database import get_db, AsyncSessionLocal
from app.models.models import Portfolio, Trade, MarketData, AuditLog
from app.schemas.schemas import (
    TradeSummary,
    TradeOut,
    AuditLogOut,
    PortfolioSummary,
    AuditVerification,
    ComplianceReport,
    PruneResult,
)
from app.dependencies.auth import get_api_key

logger = logging.getLogger(__name__)

router = APIRouter()

# ---------------------------------------------------------------------------
# Portfolio summary
# ---------------------------------------------------------------------------

@router.get("/portfolio/{portfolio_id}/summary", response_model=PortfolioSummary)
async def get_portfolio_summary(
    portfolio_id: int = Path(..., gt=0, description="Portfolio ID"),
    db: AsyncSession = Depends(get_db),
):
    start = time.perf_counter()
    try:
        # Single optimized query using array_agg for distinct tickers
        # This leverages the covering index idx_trades_portfolio_summary
        summary_query = select(
            func.count(Trade.id).label("total_trades"),
            func.coalesce(func.sum(Trade.amount), 0.0).label("total_amount"),
            func.array_agg(func.distinct(Trade.ticker)).label("tickers"),
        ).where(Trade.portfolio_id == portfolio_id)
        summary_res = await db.execute(summary_query)
        summary_row = summary_res.first()

        total_trades = summary_row.total_trades if summary_row else 0
        total_amount = summary_row.total_amount if summary_row else 0.0
        tickers = list(summary_row.tickers) if summary_row and summary_row.tickers else []

        logger.info(
            "portfolio_summary fetched",
            extra={"portfolio_id": portfolio_id, "latency_ms": _ms(start)},
        )
        return PortfolioSummary(
            portfolio_id=portfolio_id,
            total_trades=total_trades,
            total_amount=total_amount,
            tickers=tickers,
        )
    except OperationalError as exc:
        logger.error("DB operational error in portfolio summary", exc_info=exc)
        raise HTTPException(status_code=503, detail="Database unavailable")
    except Exception as exc:
        logger.error("Unexpected error in portfolio summary", exc_info=exc)
        raise HTTPException(status_code=500, detail="Internal server error")


# ---------------------------------------------------------------------------
# Create trade
# ---------------------------------------------------------------------------

@router.post("/portfolio/{portfolio_id}/trade", response_model=TradeOut)
async def make_trade(
    trade: TradeSummary,
    background_tasks: BackgroundTasks,
    portfolio_id: int = Path(..., gt=0, description="Portfolio ID"),
    db: AsyncSession = Depends(get_db),
):
    start = time.perf_counter()
    t = Trade(
        portfolio_id=portfolio_id,
        ticker=trade.ticker,
        side=trade.side,
        amount=trade.amount,
        price=trade.price,
        trade_time=datetime.datetime.utcnow(),
        status="executed",
    )
    try:
        db.add(t)
        await db.commit()
    except IntegrityError as exc:
        await db.rollback()
        logger.warning("Integrity error creating trade", exc_info=exc)
        raise HTTPException(status_code=409, detail="Trade conflicts with existing data")
    except OperationalError as exc:
        await db.rollback()
        logger.error("DB operational error creating trade", exc_info=exc)
        raise HTTPException(status_code=503, detail="Database unavailable")
    except Exception as exc:
        await db.rollback()
        logger.error("Unexpected error creating trade", exc_info=exc)
        raise HTTPException(status_code=500, detail="Internal server error")

    await db.refresh(t)
    background_tasks.add_task(audit_trade_event, t.id, "TRADE_EXECUTED")

    logger.info(
        "trade_created",
        extra={"trade_id": t.id, "portfolio_id": portfolio_id, "latency_ms": _ms(start)},
    )
    return TradeOut(
        id=t.id,
        ticker=t.ticker,
        portfolio_id=t.portfolio_id,
        side=t.side,
        amount=t.amount,
        price=t.price,
        trade_time=str(t.trade_time),
        status=t.status,
    )


# ---------------------------------------------------------------------------
# Audit logs for a trade
# ---------------------------------------------------------------------------

@router.get("/audit/{trade_id}", response_model=list[AuditLogOut])
async def get_audit_logs(
    trade_id: int = Path(..., gt=0, description="Trade ID"),
    db: AsyncSession = Depends(get_db),
):
    start = time.perf_counter()
    try:
        q = await db.execute(
            select(AuditLog)
            .where(AuditLog.trade_id == trade_id)
            .order_by(AuditLog.log_timestamp.desc())
        )
        logs = q.scalars().all()
        logger.info("audit_logs_fetched", extra={"trade_id": trade_id, "count": len(logs), "latency_ms": _ms(start)})
        return [
            AuditLogOut(
                id=l.id,
                event_type=l.event_type,
                log_timestamp=str(l.log_timestamp),
                event_data=l.event_data,
            )
            for l in logs
        ]
    except OperationalError as exc:
        logger.error("DB error fetching audit logs", exc_info=exc)
        raise HTTPException(status_code=503, detail="Database unavailable")


# ---------------------------------------------------------------------------
# Audit trail verification
# ---------------------------------------------------------------------------

@router.get("/audit/{trade_id}/verify", response_model=AuditVerification)
async def verify_audit_trail(
    trade_id: int = Path(..., gt=0, description="Trade ID to verify"),
    db: AsyncSession = Depends(get_db),
):
    """Check whether a trade has a corresponding audit trail entry."""
    start = time.perf_counter()
    try:
        count_q = await db.execute(
            select(func.count(AuditLog.id)).where(AuditLog.trade_id == trade_id)
        )
        audit_count = count_q.scalar() or 0
        verified = audit_count > 0

        logger.info(
            "audit_verification",
            extra={"trade_id": trade_id, "verified": verified, "latency_ms": _ms(start)},
        )
        return AuditVerification(
            trade_id=trade_id,
            verified=verified,
            audit_count=audit_count,
            message="Audit trail present" if verified else "No audit trail found for this trade",
        )
    except OperationalError as exc:
        logger.error("DB error during audit verification", exc_info=exc)
        raise HTTPException(status_code=503, detail="Database unavailable")


# ---------------------------------------------------------------------------
# Compliance / regulatory report
# ---------------------------------------------------------------------------

@router.get("/compliance/report", response_model=ComplianceReport)
async def compliance_report(
    start_date: str = Query(..., description="Start date YYYY-MM-DD"),
    end_date: str = Query(..., description="End date YYYY-MM-DD"),
    db: AsyncSession = Depends(get_db),
):
    """Aggregate trade statistics for a date range — useful for regulatory reporting."""
    start = time.perf_counter()
    try:
        sd = datetime.datetime.strptime(start_date, "%Y-%m-%d")
        ed = datetime.datetime.strptime(end_date, "%Y-%m-%d") + datetime.timedelta(days=1)
    except ValueError:
        raise HTTPException(status_code=422, detail="Dates must be YYYY-MM-DD format")

    try:
        # Aggregate trade data
        trade_q = await db.execute(
            select(
                func.count(Trade.id).label("total_trades"),
                func.coalesce(func.sum(Trade.amount * Trade.price), 0.0).label("total_volume"),
                func.count(Trade.id).filter(Trade.side == "buy").label("buy_count"),
                func.count(Trade.id).filter(Trade.side == "sell").label("sell_count"),
                func.count(func.distinct(Trade.ticker)).label("unique_tickers"),
            ).where(Trade.trade_time.between(sd, ed))
        )
        row = trade_q.first()

        # Audit coverage: what % of trades in this window have at least one audit log?
        trades_with_audit_q = await db.execute(
            select(func.count(func.distinct(AuditLog.trade_id))).where(
                AuditLog.log_timestamp.between(sd, ed)
            )
        )
        trades_with_audit = trades_with_audit_q.scalar() or 0
        total_trades = row.total_trades if row else 0
        coverage = (trades_with_audit / total_trades * 100) if total_trades > 0 else 0.0

        logger.info("compliance_report", extra={"start": start_date, "end": end_date, "latency_ms": _ms(start)})
        return ComplianceReport(
            start_date=start_date,
            end_date=end_date,
            total_trades=total_trades,
            total_volume=row.total_volume if row else 0.0,
            buy_count=row.buy_count if row else 0,
            sell_count=row.sell_count if row else 0,
            unique_tickers=row.unique_tickers if row else 0,
            audit_coverage_pct=round(coverage, 2),
        )
    except OperationalError as exc:
        logger.error("DB error during compliance report", exc_info=exc)
        raise HTTPException(status_code=503, detail="Database unavailable")


# ---------------------------------------------------------------------------
# Data retention – prune old audit logs (admin, API-key protected)
# ---------------------------------------------------------------------------

RETENTION_DAYS = int(os.getenv("RETENTION_DAYS", "2555"))  # ~7 years default

@router.delete("/admin/audit/prune", response_model=PruneResult, dependencies=[Depends(get_api_key)])
async def prune_audit_logs(
    retention_days: int = Query(default=None, gt=0, description="Override retention days"),
    db: AsyncSession = Depends(get_db),
):
    """Delete audit log entries older than the retention period. Protected by API key."""
    start = time.perf_counter()
    days = retention_days or RETENTION_DAYS
    cutoff = datetime.datetime.utcnow() - datetime.timedelta(days=days)

    try:
        result = await db.execute(
            delete(AuditLog).where(AuditLog.log_timestamp < cutoff)
        )
        await db.commit()
        deleted = result.rowcount

        logger.info(
            "audit_prune",
            extra={"deleted": deleted, "retention_days": days, "latency_ms": _ms(start)},
        )
        return PruneResult(
            deleted_count=deleted,
            retention_days=days,
            message=f"Pruned {deleted} audit log(s) older than {days} days",
        )
    except OperationalError as exc:
        await db.rollback()
        logger.error("DB error during audit prune", exc_info=exc)
        raise HTTPException(status_code=503, detail="Database unavailable")


# ---------------------------------------------------------------------------
# Background task – audit trade event
# ---------------------------------------------------------------------------

async def audit_trade_event(trade_id: int, event_type: str):
    """Run in a separate session context to avoid using the request-lifecycle session."""
    async with AsyncSessionLocal() as session:
        try:
            a = AuditLog(
                trade_id=trade_id,
                event_type=event_type,
                event_data={"msg": "Executed trade"},
                log_timestamp=datetime.datetime.utcnow(),
            )
            session.add(a)
            await session.commit()
            logger.info("audit_log_created", extra={"trade_id": trade_id, "event": event_type})
        except Exception as exc:
            await session.rollback()
            logger.error("Failed to create audit log", exc_info=exc)


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def _ms(start: float) -> float:
    """Return elapsed milliseconds since *start*."""
    return round((time.perf_counter() - start) * 1000, 2)