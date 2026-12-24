"""Live updates over a real WebSocket, fed by PostgreSQL notifications."""

import asyncio
import base64
import json
import os
import socket
import threading
import time
from collections.abc import Iterator

import pytest
import uvicorn
from fastapi.testclient import TestClient
from starlette.websockets import WebSocket, WebSocketDisconnect

from chaos.api.app import create_app
from chaos.api.live import MAX_CLIENTS_PER_ADDRESS, Client, hub, notify, parse
from chaos.db import session_factory, transaction


@pytest.fixture
def client(database: str) -> Iterator[TestClient]:
    with TestClient(create_app()) as client:
        yield client


def test_committed_changes_reach_the_browser_and_rolled_back_ones_do_not(client: TestClient, world_id: int) -> None:
    with client.websocket_connect("/api/live") as socket:
        first = socket.receive_json()
        if first == {"type": "resync"}:  # the listener connected in the same instant
            first = socket.receive_json()
        assert first == {"type": "hello"}
        for _ in range(100):
            if hub.listening:
                break
            asyncio.run(asyncio.sleep(0.05))
        with session_factory()() as session:
            notify(session, {"type": "tick", "world_id": world_id, "tick": 1})
            session.rollback()
        with transaction() as session:
            notify(session, {"type": "tick", "world_id": world_id, "tick": 2, "day_closed": False})
        messages = [socket.receive_json()]
        while messages[-1]["type"] != "tick":
            messages.append(socket.receive_json())
        assert messages[-1]["tick"] == 2


def test_other_sites_cannot_connect(client: TestClient) -> None:
    with pytest.raises(WebSocketDisconnect), client.websocket_connect("/api/live", headers={"Origin": "https://evil.example"}):
        pass


def test_a_burst_is_merged_without_losing_a_day_close() -> None:
    browser = Client(WebSocket({"type": "websocket", "headers": []}, None, None), "x")  # type: ignore[arg-type]
    browser.push({"type": "tick", "tick": 23, "day_closed": True})
    browser.push({"type": "tick", "tick": 24, "day_closed": False})
    browser.push({"type": "agents"})
    assert list(browser.pending.values()) == [{"type": "tick", "tick": 24, "day_closed": True}, {"type": "agents"}]


@pytest.mark.parametrize("payload", ["", "nope", "[]", "{}", '{"type": "other"}'])
def test_unknown_notifications_are_ignored(payload: str) -> None:
    assert parse(payload) is None


# --- against a real server, where a client can stop reading --------------------------------------------------


@pytest.fixture
def port(database: str) -> Iterator[int]:
    server = uvicorn.Server(uvicorn.Config(create_app(), host="127.0.0.1", port=0, log_level="error"))
    thread = threading.Thread(target=server.run, daemon=True)
    thread.start()
    while not server.started:
        time.sleep(0.02)
    yield server.servers[0].sockets[0].getsockname()[1]
    server.should_exit = True
    thread.join(10)


def open_socket(port: int) -> socket.socket:
    s = socket.create_connection(("127.0.0.1", port))
    key = base64.b64encode(os.urandom(16)).decode()
    s.sendall(
        f"GET /api/live HTTP/1.1\r\nHost: x\r\nUpgrade: websocket\r\nConnection: Upgrade\r\n"
        f"Sec-WebSocket-Key: {key}\r\nSec-WebSocket-Version: 13\r\n\r\n".encode()
    )
    return s


def wait_until(condition, seconds: float = 10) -> bool:  # type: ignore[no-untyped-def]
    end = time.monotonic() + seconds
    while time.monotonic() < end:
        if condition():
            return True
        time.sleep(0.05)
    return False


def test_a_client_that_stops_reading_is_dropped_and_holds_up_nobody(port: int, world_id: int) -> None:
    healthy, stalled = open_socket(port), open_socket(port)
    assert wait_until(lambda: len(hub.clients) == 2 and hub.listening)
    pings = (b"\x89\xfd" + b"\0\0\0\0" + b"a" * 125) * 1000
    with pytest.raises(OSError):  # each ping wants an answer; the server hangs up instead of queueing them forever
        for _ in range(3000):
            stalled.sendall(pings)
    assert wait_until(lambda: len(hub.clients) == 1)
    with transaction() as session:
        notify(session, {"type": "tick", "world_id": world_id, "tick": 77})
    healthy.settimeout(5)
    received = b""
    while json.dumps({"tick": 77})[1:-1].replace(" ", "").encode() not in received.replace(b" ", b""):
        received += healthy.recv(4096)
    healthy.close()
    assert wait_until(lambda: not hub.clients)


def test_simultaneous_connections_respect_the_limit(port: int, world_id: int) -> None:
    sockets = [open_socket(port) for _ in range(MAX_CLIENTS_PER_ADDRESS + 15)]
    for s in sockets:
        s.settimeout(5)
    accepted = sum(s.recv(64).startswith(b"HTTP/1.1 101") for s in sockets)
    assert accepted == MAX_CLIENTS_PER_ADDRESS
    for s in sockets:
        s.close()


def test_a_burst_of_reads_is_answered(port: int, world_id: int) -> None:
    from concurrent.futures import ThreadPoolExecutor

    import httpx

    with httpx.Client(base_url=f"http://127.0.0.1:{port}", trust_env=False, timeout=30, limits=httpx.Limits(max_connections=150)) as c:
        started = time.monotonic()
        with ThreadPoolExecutor(150) as pool:
            codes = list(pool.map(lambda _: c.get("/api/companies").status_code, range(150)))
    assert set(codes) == {200} and time.monotonic() - started < 20


def test_a_slow_upload_does_not_hold_a_slot(port: int, world_id: int) -> None:
    uploads = [socket.create_connection(("127.0.0.1", port)) for _ in range(20)]
    for s in uploads:
        s.sendall(b"POST /api/auth/logout HTTP/1.1\r\nHost: x\r\nContent-Length: 10\r\n\r\n1")
    with socket.create_connection(("127.0.0.1", port), timeout=3) as s:
        s.sendall(b"GET /api/health HTTP/1.1\r\nHost: x\r\n\r\n")
        assert b"200 OK" in s.recv(200)
    for upload in uploads:
        upload.close()
