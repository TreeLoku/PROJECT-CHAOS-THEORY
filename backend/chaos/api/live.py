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
CHECK_SECONDS = 1.0
SEND_TIMEOUT = 5.0
MAX_UNREAD_BYTES = 256 * 1024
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


class Client:
    """One browser. It has its own pending messages and its own sender, so a stalled one holds up nobody else.

    A burst of ticks is merged, so a fast simulation cannot flood a browser.
    """

    def __init__(self, websocket: WebSocket, address: str) -> None:
        self.websocket = websocket
        self.address = address
        self.pending: dict[str, dict[str, Any]] = {}
        self._wake = asyncio.Event()
        self._transport: asyncio.Transport | None = websocket.scope.get("chaos.transport")

    def push(self, message: dict[str, Any]) -> None:
        previous = self.pending.get(message["type"])
        if previous and previous.get("day_closed"):
            message = {**message, "day_closed": True}
        self.pending[message["type"]] = message
        self._wake.set()

    async def run(self) -> None:
        try:
            while not self._stalled():
                with contextlib.suppress(TimeoutError):
                    await asyncio.wait_for(self._wake.wait(), CHECK_SECONDS)
                self._wake.clear()
                messages, self.pending = list(self.pending.values()), {}
                async with asyncio.timeout(SEND_TIMEOUT):
                    for message in messages:
                        await self.websocket.send_json(message)
                if messages:
                    await asyncio.sleep(FLUSH_SECONDS)
        except Exception as error:  # the connection broke, or the client stopped reading
            log.debug("live client dropped: %s", type(error).__name__)
        await self._drop()

    def _stalled(self) -> bool:
        """A client that keeps sending pings but never reads makes the server queue answers without end."""
        return self._transport is not None and self._transport.get_write_buffer_size() > MAX_UNREAD_BYTES

    async def _drop(self) -> None:
        if self._transport is not None:
            self._transport.abort()  # a polite close would wait for the client to read
            return
        with contextlib.suppress(Exception):
            async with asyncio.timeout(SEND_TIMEOUT):
                await self.websocket.close(1011)


class Hub:
    """Passes what PostgreSQL announces to every client."""

    def __init__(self) -> None:
        self.clients: set[Client] = set()
        self._loop: asyncio.AbstractEventLoop | None = None
        self._stop = threading.Event()
        self._thread: threading.Thread | None = None
        self.listening = False

    async def start(self) -> None:
        self._loop = asyncio.get_running_loop()
        self._stop.clear()
        self._thread = threading.Thread(target=self._listen, name="chaos-listen", daemon=True)
        self._thread.start()

    async def stop(self) -> None:
        self._stop.set()
        if self._thread:
            await asyncio.to_thread(self._thread.join, 5)

    def push(self, message: dict[str, Any]) -> None:
        for client in self.clients:
            client.push(message)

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


hub = Hub()
router = APIRouter()


@router.websocket("/api/live")
async def live(websocket: WebSocket) -> None:
    client = Client(websocket, client_address(websocket))
    crowded = (
        len(hub.clients) >= MAX_CLIENTS
        or sum(c.address == client.address for c in hub.clients) >= MAX_CLIENTS_PER_ADDRESS
    )
    if not origin_allowed(websocket) or crowded:
        await websocket.close(1013 if crowded else 1008)
        return
    client.push({"type": "hello"})  # before joining the hub, so that nothing can overtake it
    hub.clients.add(client)  # before anything is awaited, so simultaneous connections cannot slip past the limits
    sender: asyncio.Task[None] | None = None
    try:
        await websocket.accept()
        sender = asyncio.create_task(client.run())
        while (await websocket.receive())["type"] != "websocket.disconnect":
            pass  # nothing is accepted from clients; this only notices a disconnect
    except (WebSocketDisconnect, RuntimeError):
        pass
    finally:
        hub.clients.discard(client)
        if sender:
            sender.cancel()
