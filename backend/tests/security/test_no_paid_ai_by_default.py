"""Out of the box nothing may reach the paid API, whatever else is installed on the computer."""

import re
from pathlib import Path

import pytest
from integration.test_claude_ceos import by_ceo, claude, no_network, restart, rows, run_until  # noqa: F401

from chaos import cli
from chaos.agents import news, service
from chaos.agents.providers.claude import ClaudeJson
from chaos.config import Settings, get_settings
from chaos.models import AgentDecision, AiCall, World

ROOT = Path(__file__).parents[3]
OTHERS = {"ANTHROPIC_API_KEY": "sk-ant-api03-of-another-program", "ANTHROPIC_AUTH_TOKEN": "token-of-another-program"}


@pytest.fixture
def bare(monkeypatch):
    """No Novara settings at all, on a computer where other programs do have a key."""
    import os

    for name in [n for n in os.environ if n.startswith("CHAOS_") and n not in ("CHAOS_DATABASE_URL", "CHAOS_TEST_DATABASE_URL")]:
        monkeypatch.delenv(name)
    for name, value in OTHERS.items():
        monkeypatch.setenv(name, value)
    return Settings(_env_file=None)


def test_the_default_is_the_offline_strategist(bare):
    assert (bare.ai_provider, bare.ai_news, bare.anthropic_api_key) == ("mock", False, None)
    assert service.configured_provider(bare) is None


def test_the_shipped_files_leave_paid_ai_off():
    example = dict(re.findall(r"^(CHAOS_\w+)=(.*)$", (ROOT / ".env.example").read_text(), re.MULTILINE))
    assert example["CHAOS_AI_PROVIDER"] == "mock" and example["CHAOS_ANTHROPIC_API_KEY"] == ""
    assert example.get("CHAOS_AI_NEWS", "false") == "false"
    compose = (ROOT / "docker-compose.yml").read_text()
    assert set(re.findall(r"CHAOS_AI_PROVIDER: (.*)", compose)) == {"${CHAOS_AI_PROVIDER:-mock}"}
    assert set(re.findall(r"CHAOS_AI_NEWS: (.*)", compose)) == {"${CHAOS_AI_NEWS:-false}"}
    assert not re.search(r"\$\{?ANTHROPIC_", compose)  # nothing is borrowed from the computer's own settings
    for workflow in (ROOT / ".github" / "workflows").glob("*.yml"):
        assert not re.search(r"anthropic|ai-check", workflow.read_text(), re.IGNORECASE)


def test_a_world_with_default_settings_makes_no_connection(claude, bare, world_id, monkeypatch):  # noqa: F811
    monkeypatch.setitem(Settings.model_config, "env_file", None)
    restart()
    assert get_settings().ai_provider == "mock"
    tried = no_network(monkeypatch)
    run_until(world_id, 2, 23)
    assert tried == [] and claude.asked == []
    assert {d.source for d in rows(AgentDecision)} == {"mock"} and {c.provider for c in rows(AiCall)} == {"mock"}


def test_news_alone_does_not_switch_paid_ai_on(claude, bare, world_id, monkeypatch):  # noqa: F811
    monkeypatch.setenv("CHAOS_AI_NEWS", "true")
    monkeypatch.setenv("CHAOS_ANTHROPIC_API_KEY", "sk-ant-api03-real")
    monkeypatch.setitem(Settings.model_config, "env_file", None)
    restart()
    tried = no_network(monkeypatch)
    run_until(world_id, 1, 23)
    assert news.polish(world_id, 1) == 0 and tried == []


def test_without_a_key_the_provider_sends_nothing(bare, monkeypatch):
    tried = no_network(monkeypatch)
    reply = ClaudeJson(bare).complete(["a"], "b", {}, model="claude-opus-5-6", effort="low", max_tokens=1024)
    assert tried == [] and not reply.sent and (reply.input_tokens, reply.cost_usd) == (0, 0)


def test_the_real_ai_test_without_a_key_does_nothing(claude, bare, world_id, monkeypatch, capsys):  # noqa: F811
    monkeypatch.setitem(Settings.model_config, "env_file", None)
    restart()
    tried = no_network(monkeypatch)
    monkeypatch.setattr("sys.argv", ["chaos", "ai-check"])
    with pytest.raises(SystemExit) as stop:
        cli.main()
    assert stop.value.code == 1 and tried == [] and len(rows(World)) == 1
    said = capsys.readouterr().out
    assert "NOT TESTED" in said and "nothing was spent" in said and not any(v in said for v in OTHERS.values())
