"""The dashboard's types are generated from frontend/src/api/openapi.json, so that file must match the API.

After changing an endpoint or a schema, run this file as a script and then `npm run types` in frontend/.
"""

import json
from pathlib import Path

from chaos.api.app import create_app

CONTRACT = Path(__file__).resolve().parents[3] / "frontend/src/api/openapi.json"


def current() -> str:
    return json.dumps(create_app().openapi(), indent=1, sort_keys=True) + "\n"


def test_the_dashboard_is_built_against_this_api() -> None:
    assert CONTRACT.read_text(encoding="utf-8") == current(), "run `python tests/api/test_contract.py`, then `npm run types`"


if __name__ == "__main__":
    CONTRACT.write_text(current(), encoding="utf-8", newline="\n")
