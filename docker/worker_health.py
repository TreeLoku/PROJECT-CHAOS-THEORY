"""Container health check: the live world's heartbeat must be recent."""

import sys

from sqlalchemy import text

from chaos.db import get_engine

with get_engine().connect() as connection:
    age = connection.scalar(
        text("select extract(epoch from now() - worker_heartbeat) from worlds where status <> 'archived' order by id desc limit 1")
    )
sys.exit(0 if age is not None and age < 90 else 1)
