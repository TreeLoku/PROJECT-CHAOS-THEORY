"""Administrator sessions, rate limiting and response headers.

Reading is public: the dashboard only observes. Everything that changes the world needs the administrator
token, either exchanged for a signed HttpOnly cookie at /api/auth/login or sent as a bearer token by scripts.
"""

import asyncio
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
MIN_TOKEN_LENGTH = 12
# Below the database pool (20) and the thread pool (40), so requests never wait for each other while holding either.
MAX_CONCURRENT_REQUESTS = 16
MAX_BODY_BYTES = 64 * 1024
BODY_TIMEOUT = 10.0
DISABLED = f"Administration is disabled. Set CHAOS_ADMIN_TOKEN to at least {MIN_TOKEN_LENGTH} characters and restart the API."
_revoked: dict[str, int] = {}  # signed-out sessions until they expire; forgotten when the API restarts


def _admin_token() -> bytes | None:
    token = get_settings().admin_token
    value = token.get_secret_value().strip() if token else ""
    return value.encode() if len(value) >= MIN_TOKEN_LENGTH else None


def admin_enabled() -> bool:
    return _admin_token() is not None


def _sign(token: bytes, expires: str) -> str:
    # Keyed by the admin token, so changing the token ends every session.
    return hmac.new(token, b"chaos-admin-session:" + expires.encode(), hashlib.sha256).hexdigest()


def token_matches(candidate: bytes) -> bool:
    token = _admin_token()
    return token is not None and hmac.compare_digest(candidate, token)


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
    genuine = hmac.compare_digest(signature.encode("utf-8", "replace"), _sign(token, expires).encode())
    return genuine and int(expires) > time.time() and cookie not in _revoked


def revoke_session(cookie: str) -> None:
    if _session_valid(cookie):
        now = time.time()
        for old in [c for c, expires in list(_revoked.items()) if expires <= now]:
            _revoked.pop(old, None)
        _revoked[cookie] = int(cookie.partition(".")[0])


def origin_allowed(connection: HTTPConnection) -> bool:
    """Browsers send Origin on cross-site and WebSocket requests; other clients send none."""
    origin = connection.headers.get("origin")
    if origin is None:
        return True
    if origin in get_settings().allowed_origins:
        return True
    try:
        return urlsplit(origin).netloc == connection.headers.get("host")
    except ValueError:
        return False


def is_admin(request: Request) -> bool:
    scheme, _, credential = request.headers.get("authorization", "").partition(" ")
    if scheme.lower() == "bearer" and credential:
        # Failed guesses use up the sign-in limit, and once it is used up even a right guess gets no answer.
        client = client_address(request)
        if limiter.exhausted("login", client, LOGIN_ATTEMPTS_PER_MINUTE):
            raise HTTPException(429, "Too many failed sign-ins. Try again in a minute.", {"Retry-After": "60"})
        if token_matches(credential.strip().encode("latin-1", "replace")):  # header bytes, as Starlette decoded them
            return True
        limiter.retry_after("login", client, LOGIN_ATTEMPTS_PER_MINUTE)
        return False
    return _session_valid(request.cookies.get(COOKIE, "")) and origin_allowed(request)


def require_admin(request: Request) -> None:
    if not admin_enabled():
        raise HTTPException(403, DISABLED)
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
        per_minute = max(1, per_minute)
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

    def exhausted(self, bucket: str, client: str, per_minute: int) -> bool:
        """Whether the next `retry_after` would refuse. Takes nothing."""
        now = time.monotonic()
        with self._lock:
            tokens, last = self._buckets.get((bucket, client), (float(per_minute), now))
        return tokens + (now - last) * per_minute / 60 < 1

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
    """Rate limits, a cap on requests being worked on at once, and security headers."""

    def __init__(self, app: ASGIApp) -> None:
        self.app = app
        self._slots = asyncio.Semaphore(MAX_CONCURRENT_REQUESTS)

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] == "websocket":
            # The server's own transport, so the live hub can drop a client that no longer reads. See live.py.
            scope["chaos.transport"] = getattr(getattr(send, "__self__", None), "transport", None)
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return

        async def send_with_headers(message: Message) -> None:
            if message["type"] == "http.response.start":
                headers = MutableHeaders(scope=message)
                for name, value in HEADERS.items():
                    headers.setdefault(name, value)
            await send(message)

        if wait := self._rate_limited(scope):
            refusal = JSONResponse(
                {"detail": "Too many requests. Slow down and try again."}, 429, {"Retry-After": str(int(wait) + 1)}
            )
            await refusal(scope, receive, send_with_headers)
            return
        # Reading the body and sending the answer happen outside the slot, so a slow client cannot hold one.
        body = await _read_body(receive)
        if isinstance(body, JSONResponse):
            await body(scope, receive, send_with_headers)
            return
        answer: list[Message] = []
        async with self._slots:
            await self.app(scope, _replay(body, receive), _collect(answer))
        for message in answer:
            await send_with_headers(message)

    @staticmethod
    def _rate_limited(scope: Scope) -> float:
        settings = get_settings()
        if scope["path"] == "/api/auth/login":
            bucket, limit = "login", LOGIN_ATTEMPTS_PER_MINUTE
        elif scope["method"] not in ("GET", "HEAD", "OPTIONS"):
            bucket, limit = "admin", settings.admin_rate_limit_per_minute
        else:
            bucket, limit = "read", settings.rate_limit_per_minute
        return limiter.retry_after(bucket, client_address(HTTPConnection(scope)), limit)


async def _read_body(receive: Receive) -> bytes | JSONResponse:
    body = b""
    try:
        async with asyncio.timeout(BODY_TIMEOUT):
            while True:
                message = await receive()
                body += message.get("body", b"")
                if len(body) > MAX_BODY_BYTES:
                    return JSONResponse({"detail": "The request is too large."}, 413, {"Connection": "close"})
                if not message.get("more_body"):
                    return body
    except TimeoutError:
        return JSONResponse({"detail": "The request took too long to arrive."}, 408, {"Connection": "close"})


def _replay(body: bytes, receive: Receive) -> Receive:
    sent = False

    async def replayed() -> Message:
        nonlocal sent
        if sent:
            return await receive()
        sent = True
        return {"type": "http.request", "body": body, "more_body": False}

    return replayed


def _collect(answer: list[Message]) -> Send:
    async def collect(message: Message) -> None:
        answer.append(message)

    return collect
