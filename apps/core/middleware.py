"""Request correlation ID and thread-local context helpers."""

import contextvars
import uuid

_correlation_id_var: contextvars.ContextVar[str] = contextvars.ContextVar("correlation_id", default="")
_client_ip_var: contextvars.ContextVar[str] = contextvars.ContextVar("client_ip", default="")
_user_agent_var: contextvars.ContextVar[str] = contextvars.ContextVar("user_agent", default="")


def get_correlation_id() -> str:
    return _correlation_id_var.get() or str(uuid.uuid4())


def get_client_ip() -> str:
    return _client_ip_var.get()


def get_user_agent() -> str:
    return _user_agent_var.get()


def _extract_ip(request) -> str:
    forwarded = request.META.get("HTTP_X_FORWARDED_FOR", "")
    if forwarded:
        return forwarded.split(",")[0].strip()[:64]
    return (request.META.get("REMOTE_ADDR") or "")[:64]


class CorrelationIdMiddleware:
    """Assigns a UUID correlation ID and request metadata to each request."""

    HEADER_NAME = "X-Correlation-ID"

    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        raw_cid = request.headers.get(self.HEADER_NAME, "").strip()
        try:
            cid = str(uuid.UUID(raw_cid)) if raw_cid else str(uuid.uuid4())
        except ValueError:
            cid = str(uuid.uuid4())

        request.correlation_id = cid
        token_cid = _correlation_id_var.set(cid)
        token_ip = _client_ip_var.set(_extract_ip(request))
        token_ua = _user_agent_var.set((request.META.get("HTTP_USER_AGENT") or "")[:512])
        try:
            response = self.get_response(request)
            response[self.HEADER_NAME] = cid
            return response
        finally:
            _correlation_id_var.reset(token_cid)
            _client_ip_var.reset(token_ip)
            _user_agent_var.reset(token_ua)
