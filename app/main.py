import os
from fastapi import FastAPI
from starlette.middleware import Middleware
from app.routes import api, system
from app.middleware.rate_limit import RateLimitMiddleware
from app.middleware.tracing import TracingMiddleware
from app.core.logging_config import configure_logging

# Configure logging early
configure_logging()

# Load configuration from environment (fallback defaults)
RATE_LIMIT = int(os.getenv("RATE_LIMIT", "100"))
RATE_LIMIT_WINDOW = int(os.getenv("RATE_LIMIT_WINDOW", "60"))

middleware = [
    Middleware(RateLimitMiddleware, rate=RATE_LIMIT, per_seconds=RATE_LIMIT_WINDOW),
    Middleware(TracingMiddleware),
]

app = FastAPI(title="Async Portfolio Audit", version="1.0.0", middleware=middleware)

# Include routers
app.include_router(api.router, prefix="/api")
app.include_router(system.router, prefix="/system")

# Graceful shutdown – close DB engine
@app.on_event("shutdown")
async def shutdown_event():
    from app.database import engine
    await engine.dispose()

# Health endpoint already in system router