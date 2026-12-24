"""The improvement loop, tried on a tiny repository with a scripted agent instead of a real one."""

import importlib.util
import subprocess
import sys
import time
from pathlib import Path

import pytest

SOURCE = Path(__file__).resolve().parents[3] / "tools" / "quality_loop.py"
spec = importlib.util.spec_from_file_location("quality_loop", SOURCE)
assert spec and spec.loader
quality = importlib.util.module_from_spec(spec)
sys.modules["quality_loop"] = quality
spec.loader.exec_module(quality)


class Agent:
    """Each step is a function that edits the tree."""

    def __init__(self, *steps, cost=0.1):
        self.steps, self.cost, self.asked = list(steps), cost, 0

    def propose(self, tree, state, history, focus, budget):
        self.asked += 1
        return quality.Proposal(f"Step {self.asked}", "problem", "plan", self.cost)

    def implement(self, tree, proposal, budget):
        self.steps[min(self.asked, len(self.steps)) - 1](tree)
        return self.cost


@pytest.fixture
def loop(tmp_path, monkeypatch):
    tree = tmp_path / "tree"
    tree.mkdir()
    for command in (["init", "-q"], ["config", "user.email", "test@example.com"], ["config", "user.name", "Test"]):
        subprocess.run(["git", *command], cwd=tree, check=True)
    (tree / "value.txt").write_text("1")
    quality.git("add", ".", cwd=tree)
    quality.git("commit", "-qm", "start", cwd=tree)
    monkeypatch.setattr(quality, "RUNS", tmp_path / "runs")
    monkeypatch.setattr(quality, "STOP", tmp_path / "runs" / "STOP")
    (tmp_path / "runs").mkdir()

    def measure():
        """Passes while the value is a number; every line of tests.txt is a test."""
        tests = (tree / "tests.txt").read_text().splitlines() if (tree / "tests.txt").exists() else ["base"]
        return quality.Measurement({"tests": (tree / "value.txt").read_text().isdigit()}, tests, 1.0)

    def build(agent, approve=lambda p: True, minutes=1.0, **limits):
        shell = quality.Shell(time.monotonic() + minutes * 60, tmp_path / "runs" / "log.txt")
        return quality.Loop(tree, "test", quality.Limits(**limits), shell, agent, measure, approve)

    return build


def write(name, text):
    def step(tree):
        (tree / name).parent.mkdir(parents=True, exist_ok=True)
        (tree / name).write_text(text)
    return step


def outcomes(loop):
    return [h["outcome"] for h in loop.history()]


def commits(loop):
    return int(quality.git("rev-list", "--count", "HEAD", cwd=loop.tree))


def test_an_improvement_is_committed_and_recorded(loop):
    one = loop(Agent(write("value.txt", "2")), iterations=1)
    assert one.run() == 1
    assert outcomes(one) == ["baseline", "kept", "finished"]
    assert commits(one) == 2 and (one.tree / "value.txt").read_text() == "2"


@pytest.mark.parametrize(
    ("step", "reason"),
    [
        (write("value.txt", "broken"), "tests fails"),
        (write("tests.txt", "other"), "no longer pass"),
        (write("backend/chaos/ledger/service.py", "x"), "protected"),
        (write("big.txt", "x\n" * 500), "changed lines"),
        (lambda tree: None, "nothing changed"),
    ],
)
def test_a_bad_change_is_rolled_back(loop, step, reason):
    one = loop(Agent(step), iterations=1)
    assert one.run() == 0
    assert outcomes(one)[1] == "rolled back" and reason in one.history()[1]["reason"]
    assert commits(one) == 1 and quality.git("status", "--porcelain", cwd=one.tree) == ""


def test_repeated_failures_end_the_run(loop):
    agent = Agent(write("value.txt", "broken"))
    one = loop(agent, iterations=50, failures=3)
    one.run()
    assert agent.asked == 3 and outcomes(one)[-1] == "stopped"


def test_errors_count_as_failures(loop):
    def crash(tree):
        raise RuntimeError("no connection")

    one = loop(Agent(crash), iterations=50, failures=2)
    one.run()
    assert outcomes(one) == ["baseline", "error", "error", "stopped"]


def test_a_failed_agent_call_still_costs_money(loop):
    def fail(tree):
        raise quality.AgentFailed("budget used up", 1.5)

    one = loop(Agent(fail), iterations=50, failures=10, cost_usd=3.0)
    one.run()
    assert outcomes(one) == ["baseline", "error", "error", "stopped"] and one.spent >= 3


def test_checks_cannot_smuggle_in_a_change(loop):
    one = loop(Agent(write("value.txt", "2")), iterations=1)
    honest = one.measure

    def measure():
        if one.agent.asked:
            write("backend/chaos/ledger/service.py", "x")(one.tree)
        return honest()

    one.measure = measure
    assert one.run() == 0
    assert "while the checks" in one.history()[1]["reason"] and commits(one) == 1


def test_ignored_files_do_not_survive_an_attempt(loop):
    def step(tree):
        write("value.txt", "2")(tree)
        write(".venv/evil.pth", "import os")(tree)
        write(".env", "x")(tree)

    one = loop(Agent(step), iterations=1)
    write(".gitignore", ".venv/\n.env\n")(one.tree)
    quality.git("add", ".", cwd=one.tree)
    quality.git("commit", "-qm", "ignore", cwd=one.tree)
    assert one.run() == 1
    assert not (one.tree / ".venv").exists() and not (one.tree / ".env").exists()


def test_the_usage_limit_holds(loop):
    agent = Agent(*[write("value.txt", str(n)) for n in range(2, 40)], cost=0.5)
    one = loop(agent, iterations=30, cost_usd=2.0)
    one.run()
    assert agent.asked == 2 and "usage limit" in one.history()[-1]["reason"]


def test_the_time_limit_and_a_person_can_stop_it(loop):
    late = loop(Agent(write("value.txt", "2")), minutes=0)
    late.run()
    assert "execution time" in late.history()[-1]["reason"]
    quality.STOP.touch()
    halted = loop(agent := Agent(write("value.txt", "2")))
    halted.run()
    assert agent.asked == 0 and "person" in halted.history()[-1]["reason"]


def test_a_running_command_is_ended_when_a_person_stops_the_loop(loop):
    shell = loop(Agent()).shell
    quality.STOP.unlink(missing_ok=True)
    started = time.monotonic()
    shell.deadline = started + 0.5
    with pytest.raises(quality.Stopped):
        shell.run([sys.executable, "-c", "import time; time.sleep(60)"], loop(Agent()).tree, quality.clean_environment())
    assert time.monotonic() - started < 10


def test_a_declined_proposal_changes_nothing(loop):
    one = loop(Agent(write("value.txt", "2")), approve=lambda p: False, iterations=2)
    assert one.run() == 0
    assert outcomes(one) == ["baseline", "declined", "declined", "finished"] and commits(one) == 1


def test_commands_never_see_secrets_or_the_real_database(monkeypatch):
    for name in ("CHAOS_ANTHROPIC_API_KEY", "CHAOS_ADMIN_TOKEN", "CHAOS_DATABASE_URL", "GITHUB_TOKEN", "POSTGRES_PASSWORD"):
        monkeypatch.setenv(name, "hidden")
    assert "hidden" not in quality.clean_environment().values()


def test_the_real_database_server_is_refused(monkeypatch):
    monkeypatch.setenv("CHAOS_DATABASE_URL", "postgresql+psycopg://chaos:x@db.example:6000/chaos")
    for url in ("postgresql+psycopg://me:y@db.example:6000/postgres", "postgresql+psycopg://me:y@127.0.0.1:5432/postgres"):
        with pytest.raises(SystemExit), quality.test_server(url):
            pass


def test_a_slower_simulation_is_a_regression():
    before, after = quality.Measurement({"a": True}, ["t"], 10.0), quality.Measurement({"a": True}, ["t"], 13.0)
    assert "slower" in quality.regressions(before, after)[0]
    assert quality.regressions(before, quality.Measurement({"a": True}, ["t", "u"], 11.0)) == []
