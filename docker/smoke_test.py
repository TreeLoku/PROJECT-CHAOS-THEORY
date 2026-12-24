"""Builds and starts the whole system, then checks from the outside that Novara runs and survives a killed worker.

Run from the repository root: python3 docker/smoke_test.py   (removes its own containers and data afterwards,
unless --keep is given)
It uses a separate Compose project, so it never touches a world you are running.
"""

import json
import os
import secrets
import subprocess
import sys
import time
import urllib.error
import urllib.request

PORT = "18080"
TOKEN = secrets.token_hex(16)
ENV = {
    **os.environ, "COMPOSE_PROJECT_NAME": "novara-smoke", "POSTGRES_PASSWORD": secrets.token_hex(16),
    "CHAOS_ADMIN_TOKEN": TOKEN, "WEB_PORT": PORT, "POSTGRES_PORT": "15432", "CHAOS_POPULATION": "60",
    "CHAOS_SPEED": "600", "CHAOS_AI_PROVIDER": "mock", "CHAOS_AUTOSTART": "true",
}
FILES = os.environ.get("SMOKE_COMPOSE_FILES", "docker-compose.yml").split(",")


def compose(*args: str) -> None:
    command = ["docker", "compose", *[part for f in FILES for part in ("-f", f)], *args]
    subprocess.run(command, env=ENV, check=True)


def call(path: str, *, method: str = "GET", token: str | None = None) -> tuple[int, str]:
    request = urllib.request.Request(f"http://127.0.0.1:{PORT}{path}", method=method)
    if token:
        request.add_header("Authorization", f"Bearer {token}")
    try:
        with urllib.request.urlopen(request, timeout=10) as response:
            return response.status, response.read().decode()
    except urllib.error.HTTPError as error:
        return error.code, error.read().decode()


def tick() -> int:
    return find(json.loads(call("/api/world/status")[1]), "current_tick", "tick")


def find(data: dict, *names: str) -> int:
    for source in (data, data.get("world") or {}):
        for name in names:
            if isinstance(source.get(name), int):
                return source[name]
    raise AssertionError(f"no {names} in {data}")


def wait_until_tick(goal: int, seconds: int = 120) -> int:
    deadline = time.monotonic() + seconds
    while (now := tick()) < goal:
        assert time.monotonic() < deadline, f"stuck at tick {now}, expected {goal}"
        time.sleep(1)
    return now


def main() -> None:
    try:
        compose("up", "--build", "--detach", "--wait", "--wait-timeout", "240")
        status, page = call("/")
        assert status == 200 and "<html" in page.lower(), "the dashboard page is not served"
        assert call("/api/companies")[0] == 200
        assert call("/api/simulation/pause", method="POST")[0] in (401, 403), "controls are open to everyone"
        reached = wait_until_tick(30)
        compose("kill", "worker")
        compose("up", "--detach", "--no-build", "worker")
        wait_until_tick(reached + 24)
        compose("exec", "-T", "worker", "chaos", "reconcile")
        assert call("/api/simulation/pause", method="POST", token=TOKEN)[0] < 300, "the administrator cannot pause"
        print("Novara started, ran, recovered from a killed worker, and its books balance.")
    except BaseException:
        subprocess.run(["docker", "compose", "logs", "--no-color", "--tail", "100"], env=ENV, check=False)
        raise
    finally:
        if "--keep" not in sys.argv:
            compose("down", "--volumes")


if __name__ == "__main__":
    sys.exit(main())
