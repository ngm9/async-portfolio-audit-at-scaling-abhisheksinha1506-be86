import os
from sqlalchemy.ext.asyncio import AsyncSession, create_async_engine
from sqlalchemy.orm import sessionmaker, declarative_base
from sqlalchemy import event

# Load DATABASE_URL from environment, fallback to hard‑coded value for local dev
DATABASE_URL = os.getenv(
    "DATABASE_URL",
    "postgresql+asyncpg://traderadmin:tradepass2024@postgres:5432/tradingdb",
)

Base = declarative_base()
engine = create_async_engine(
    DATABASE_URL,
    pool_size=50,
    max_overflow=100,
    echo=False,
    future=True,
)

# Async session factory used by request lifecycle and background tasks
AsyncSessionLocal = sessionmaker(
    engine, class_=AsyncSession, autoflush=False, expire_on_commit=False
)

# Simple circuit‑breaker flag (could be expanded to a full implementation)
circuit_breaker_tripped = False

def get_db():
    """FastAPI dependency that yields an async session.
    If the circuit breaker is tripped, it raises an HTTPException.
    """
    if circuit_breaker_tripped:
        from fastapi import HTTPException, status
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Database circuit breaker tripped",
        )
    async with AsyncSessionLocal() as session:
        yield session

# --- Pool event listeners for observability ---
@event.listens_for(engine.sync_engine.pool, "connect")
def on_connect(dbapi_connection, connection_record):
    # You could hook Prometheus metrics here
    pass

@event.listens_for(engine.sync_engine.pool, "checkout")
def on_checkout(dbapi_connection, connection_record, timeout):
    # Simple health check could be implemented
    pass

@event.listens_for(engine.sync_engine.pool, "close")
def on_close(dbapi_connection, connection_record):
    pass