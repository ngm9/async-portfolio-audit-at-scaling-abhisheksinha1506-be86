from fastapi import APIRouter
from starlette.responses import JSONResponse
from app.database import get_db, engine
from sqlalchemy import text
import time

router = APIRouter()

@router.get("/health")
async def health_check():
    """Simple health endpoint – verifies DB connectivity."""
    try:
        async with engine.begin() as conn:
            await conn.execute(text("SELECT 1"))
    except Exception as exc:
        return JSONResponse(status_code=503, content={"status": "degraded", "error": str(exc)})
    return {"status": "ok", "db": "ok"}

@router.get("/metrics")
async def metrics():
    """Expose basic connection‑pool statistics for Prometheus or similar.
    In a real system you would push these to a metrics endpoint; here we just return JSON.
    """
    pool = engine.sync_engine.pool
    stats = {
        "size": pool.size(),
        "checkedout": pool.checkedout(),
        "overflow": pool.overflow(),
        "connections": pool._connections,  # internal attribute, ok for debugging
    }
    return stats
