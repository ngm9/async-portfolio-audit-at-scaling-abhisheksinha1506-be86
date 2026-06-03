import time
import asyncio
from collections import defaultdict
from fastapi import Request, HTTPException
from starlette.middleware.base import BaseHTTPMiddleware

# Simple token bucket per IP
class RateLimitMiddleware(BaseHTTPMiddleware):
    def __init__(self, app, rate: int = 100, per_seconds: int = 60):
        super().__init__(app)
        self.rate = rate
        self.per_seconds = per_seconds
        self.tokens = defaultdict(lambda: self.rate)
        self.last = defaultdict(lambda: time.time())
        self.lock = asyncio.Lock()

    async def dispatch(self, request: Request, call_next):
        client_ip = request.client.host if request.client else "anonymous"
        async with self.lock:
            now = time.time()
            elapsed = now - self.last[client_ip]
            # Refill tokens
            refill = (elapsed / self.per_seconds) * self.rate
            if refill > 0:
                self.tokens[client_ip] = min(self.rate, self.tokens[client_ip] + refill)
                self.last[client_ip] = now
            if self.tokens[client_ip] < 1:
                raise HTTPException(status_code=429, detail="Rate limit exceeded")
            self.tokens[client_ip] -= 1
        response = await call_next(request)
        return response
