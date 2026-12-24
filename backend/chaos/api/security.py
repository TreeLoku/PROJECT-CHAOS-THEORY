"""Administrator sessions, rate limiting and response headers.

Reading is public: the dashboard only observes. Everything that changes the world needs the administrator
token, either exchanged for a signed HttpOnly cookie at /api/auth/login or sent as a bearer token by scripts.
"""

import hashlib
import hmac
import threading
import time
from urllib.parse import urlsplit

from fastapi import HTTPException, Request
from starlette.datastructures import MutableHeaders
from starlette.requests import HTTPConnection
from starlette.responses import JSONResponse
from starlette.types import ASGIApp, Message, Receive, Scope, Send

from ..config import get_settings

COOKIE = "chaos_admin"
SESSION_SECONDS = 12 * 3600
LOGIN_ATTEMPTS_PER_MINUTE = 10


def _admin_token() -> bytes | None:
    token = get_settings().admin_token
    value = token.get_secret_value().strip() if token else ""
    return value.encode() or None


def admin_enabled() -> bool:
    return _admin_token() is not None


def _sign(token: bytes, expires: str) -> str:
    # Keyed by the admin token, so changing the token ends every session.
    return hmac.new(token, b"chaos-admin-session:" + expires.encode(), hashlib.sha256).hexdigest()


def token_matches(candidate: str) -> bool:
    token = _admin_token()
    return token is not None and hmac.compare_digest(candidate.encode(), token)


def issue_session() -> str:
    token = _admin_token()
    if token is None:
        raise RuntimeError("administration is disabled")
    expires = str(int(time.time()) + SESSION_SECONDS)
    return f"{expires}.{_sign(token, expires)}"


def _session_valid(cookie: str) -> bool:
    token = _admin_token()
    expires, _, signature = cookie.partition(".")
    if token is None or not (expires.isascii() and expires.isdigit()) or len(expires) > 12:
        return False
    return hmac.compare_digest(signature.encode(), _sign(token, expires).encode()) and int(expires) > time.time()


def origin_allowed(connection: HTTPConnection) -> bool:
    """Browsers send Origin on cross-site and WebSocket requests; other clients send none."""
    origin = connection.headers.get("origin")
    if origin is None:
        return True
    return origin in get_settings().allowed_origins or urlsplit(origin).netloc == connection.headers.get("host")


def is_admin(request: Request) -> bool:
    scheme, _, credential = request.headers.get("authorization", "").partition(" ")
    if scheme.lower() == "bearer" and credential:
        return token_matches(credential.strip())
    return _session_valid(request.cookies.get(COOKIE, "")) and origin_allowed(request)


def require_admin(request: Request) -> None:
    if not admin_enabled():
        raise HTTPException(403, "Administration is disabled. Set CHAOS_ADMIN_TOKEN and restart the API.")
    if not is_admin(request):
        raise HTTPException(401, "Administrator sign-in required.", headers={"WWW-Authenticate": "Bearer"})


def client_address(connection: HTTPConnection) -> str:
    if get_settings().trust_proxy_headers:
        # The nearest proxy appends the address it saw, so only the last entry can be trusted.
        forwarded = connection.headers.get("x-forwarded-for", "").rsplit(",", 1)[-1].strip()
        if forwarded:
            return forwarded[:64]
    return connection.client.host if connection.client else "unknown"


class RateLimiter:
    """Token buckets in memory, one per caller and class. Limits therefore apply per API process."""

    MAX_BUCKETS = 20_000

    def __init__(self) -> None:
        self._buckets: dict[tuple[str, str], tuple[float, float]] = {}
        self._lock = threading.Lock()

    def retry_after(self, bucket: str, client: str, per_minute: int) -> float:
        """Take one token. Returns 0 when allowed, otherwise the seconds to wait."""
        now = time.monotonic()
        rate = per_minute / 60
        with self._lock:
            if len(self._buckets) >= self.MAX_BUCKETS:
                # A bucket untouched for a minute is full again, so forgetting it changes nothing.
                self._buckets = {k: v for k, v in self._buckets.items() if now - v[1] < 60}
                if len(self._buckets) >= self.MAX_BUCKETS:
                    self._buckets.clear()
            tokens, last = self._buckets.get((bucket, client), (float(per_minute), now))
            tokens = min(float(per_minute), tokens + (now - last) * rate)
            allowed = tokens >= 1
            self._buckets[bucket, client] = (tokens - 1 if allowed else tokens, now)
        return 0.0 if allowed else (1 - tokens) / rate

    def clear(self) -> None:
        with self._lock:
            self._buckets.clear()


limiter = RateLimiter()

HEADERS = {
    "X-Content-Type-Options": "nosniff",
    "X-Frame-Options": "DENY",
    "Referrer-Policy": "no-referrer",
    "Cache-Control": "no-store",
}


class GuardMiddleware:
    """Rate limits and security headers for HTTP requests."""

    def __init__(self, app: ASGIApp) -> None:
        self.app = app

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return
        connection = HTTPConnection(scope)
        settings = get_settings()
        writes = scope["method"] not in ("GET", "HEAD", "OPTIONS")
        if scope["path"] == "/api/auth/login":
            bucket, limit = "login", LOGIN_ATTEMPTS_PER_MINUTE
        elif writes:
            bucket, limit = "admin", settings.admin_rate_limit_per_minute
        else:
            bucket, limit = "read", settings.rate_limit_per_minute

        async def send_with_headers(message: Message) -> None:
            if message["type"] == "http.response.start":
                headers = MutableHeaders(scope=message)
                for name, value in HEADERS.items():
                    headers.setdefault(name, value)
            await send(message)

        wait = limiter.retry_after(bucket, client_address(connection), limit)
        if wait:
            response = JSONResponse(
                {"detail": "Too many requests. Slow down and try again."}, 429, {"Retry-After": str(int(wait) + 1)}
            )
            await response(scope, receive, send_with_headers)
            return
        await self.app(scope, receive, send_with_headers)
