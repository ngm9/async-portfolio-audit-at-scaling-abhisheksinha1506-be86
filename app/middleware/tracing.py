import uuid
from contextvars import ContextVar
from starlette.middleware.base import BaseHTTPMiddleware
from fastapi import Request

# Context var for trace_id, used by logging_config
trace_id_var: ContextVar[str] = ContextVar('trace_id', default='-')

class TracingMiddleware(BaseHTTPMiddleware):
    """Generate a UUID trace_id for each request and store it in a ContextVar.
    The JSON logger pulls this var to include the trace_id in every log line.
    """
    async def dispatch(self, request: Request, call_next):
        trace_id = str(uuid.uuid4())
        token = trace_id_var.set(trace_id)
        try:
            response = await call_next(request)
            # Add header so client can see the trace_id
            response.headers['X-Trace-Id'] = trace_id
            return response
        finally:
            trace_id_var.reset(token)
