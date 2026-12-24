"""Live updates over a real WebSocket, fed by PostgreSQL notifications."""

import asyncio
from collections.abc import Iterator

import pytest
from fastapi.testclient import TestClient
from starlette.websockets import WebSocketDisconnect

from chaos.api.app import create_app
from chaos.api.live import Hub, hub, notify, parse
from chaos.db import session_factory, transaction


@pytest.fixture
def client(database: str) -> Iterator[TestClient]:
    with TestClient(create_app()) as client:
        yield client


def test_committed_changes_reach_the_browser_and_rolled_back_ones_do_not(client: TestClient, world_id: int) -> None:
    with client.websocket_connect("/api/live") as socket:
        assert socket.receive_json() == {"type": "hello"}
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
    merged = Hub()
    merged.push({"type": "tick", "tick": 23, "day_closed": True})
    merged.push({"type": "tick", "tick": 24, "day_closed": False})
    merged.push({"type": "agents"})
    assert list(merged._pending.values()) == [{"type": "tick", "tick": 24, "day_closed": True}, {"type": "agents"}]


@pytest.mark.parametrize("payload", ["", "nope", "[]", "{}", '{"type": "other"}'])
def test_unknown_notifications_are_ignored(payload: str) -> None:
    assert parse(payload) is None
