"""Live updates: PostgreSQL NOTIFY in, WebSocket messages out.

The worker (and this API, after a control call) sends NOTIFY inside its transaction, so a message exists only
if the change was committed. Messages say what changed, never the figures: clients fetch those from the API.
The listener uses a thread and a blocking connection because psycopg's async mode does not run on the
default Windows event loop.
"""

import asyncio
import contextlib
import json
import logging
import threading
from typing import Any

import psycopg
from fastapi import APIRouter, WebSocket, WebSocketDisconnect
from sqlalchemy import make_url, text
from sqlalchemy.orm import Session

from ..config import get_settings
from .security import client_address, origin_allowed

log = logging.getLogger(__name__)

CHANNEL = "chaos_updates"
KINDS = ("tick", "agents", "world", "resync")
FLUSH_SECONDS = 0.25
SEND_TIMEOUT = 5.0
MAX_CLIENTS = 500
MAX_CLIENTS_PER_ADDRESS = 20


def notify(session: Session, payload: dict[str, Any]) -> None:
    """Queue a message that is delivered when the session's transaction commits."""
    session.execute(text("select pg_notify(:channel, :payload)"), {"channel": CHANNEL, "payload": json.dumps(payload)})


def parse(payload: str) -> dict[str, Any] | None:
    try:
        message = json.loads(payload)
    except ValueError:
        return None
    return message if isinstance(message, dict) and message.get("type") in KINDS else None


class Hub:
    """Fans messages out. A burst of ticks is merged, so a fast simulation cannot flood a browser."""

    def __init__(self) -> None:
        self.clients: dict[WebSocket, str] = {}
        self._pending: dict[str, dict[str, Any]] = {}
        self._loop: asyncio.AbstractEventLoop | None = None
        self._stop = threading.Event()
        self._thread: threading.Thread | None = None
        self._flusher: asyncio.Task[None] | None = None
        self.listening = False

    async def start(self) -> None:
        self._loop = asyncio.get_running_loop()
        self._stop.clear()
        self._thread = threading.Thread(target=self._listen, name="chaos-listen", daemon=True)
        self._thread.start()
        self._flusher = asyncio.create_task(self._flush_forever())

    async def stop(self) -> None:
        self._stop.set()
        if self._flusher:
            self._flusher.cancel()
            with contextlib.suppress(asyncio.CancelledError):
                await self._flusher
        if self._thread:
            await asyncio.to_thread(self._thread.join, 5)

    def push(self, message: dict[str, Any]) -> None:
        previous = self._pending.get(message["type"])
        if previous and previous.get("day_closed"):
            message = {**message, "day_closed": True}
        self._pending[message["type"]] = message

    def _listen(self) -> None:
        url = make_url(get_settings().database_url).set(drivername="postgresql").render_as_string(hide_password=False)
        delay = 1.0
        while not self._stop.is_set():
            try:
                with psycopg.connect(url, autocommit=True, application_name="chaos-live") as connection:
                    connection.execute(f"listen {CHANNEL}")
                    self.listening, delay = True, 1.0
                    # Something may have been missed while disconnected, so clients refetch.
                    self._from_thread({"type": "resync"})
                    while not self._stop.is_set():
                        for notification in connection.notifies(timeout=1.0):
                            if message := parse(notification.payload):
                                self._from_thread(message)
                            if self._stop.is_set():
                                break
            except psycopg.Error as error:
                log.warning("live updates disconnected, retrying in %.0fs: %s", delay, type(error).__name__)
            finally:
                self.listening = False
            self._stop.wait(delay)
            delay = min(delay * 2, 30.0)

    def _from_thread(self, message: dict[str, Any]) -> None:
        with contextlib.suppress(RuntimeError):  # the loop closes during shutdown
            if self._loop:
                self._loop.call_soon_threadsafe(self.push, message)

    async def _flush_forever(self) -> None:
        while True:
            await asyncio.sleep(FLUSH_SECONDS)
            if self._pending:
                messages, self._pending = list(self._pending.values()), {}
                await asyncio.gather(*(self._send(client, messages) for client in list(self.clients)))

    async def _send(self, client: WebSocket, messages: list[dict[str, Any]]) -> None:
        try:
            async with asyncio.timeout(SEND_TIMEOUT):
                for message in messages:
                    await client.send_json(message)
        except Exception:  # a broken or stalled client must not affect the others
            self.clients.pop(client, None)
            with contextlib.suppress(Exception):
                await client.close(1011)


hub = Hub()
router = APIRouter()


@router.websocket("/api/live")
async def live(websocket: WebSocket) -> None:
    address = client_address(websocket)
    crowded = len(hub.clients) >= MAX_CLIENTS or list(hub.clients.values()).count(address) >= MAX_CLIENTS_PER_ADDRESS
    if not origin_allowed(websocket) or crowded:
        await websocket.close(1013 if crowded else 1008)
        return
    await websocket.accept()
    hub.clients[websocket] = address
    try:
        await websocket.send_json({"type": "hello"})
        while True:
            await websocket.receive()  # nothing is accepted from clients; this only notices a disconnect
    except (WebSocketDisconnect, RuntimeError):
        pass
    finally:
        hub.clients.pop(websocket, None)
