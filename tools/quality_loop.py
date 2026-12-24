#!/usr/bin/env python3
"""The autonomous quality improvement loop: measure, propose, change, measure again, keep or roll back.

    python3 tools/quality_loop.py audit                          measure only, change nothing
    python3 tools/quality_loop.py run --max-iterations 3         propose and try improvements; you approve each one
    python3 tools/quality_loop.py run --approve auto             the same without questions, for unattended runs
    python3 tools/quality_loop.py stop                           human override: ends a run from any terminal
    python3 tools/quality_loop.py rollback <commit> --run <id>   undo one kept improvement on its quality branch

What keeps it safe (docs/QUALITY_LOOP.md explains each point):
  * all work happens in a separate git worktree on a new `quality/<id>` branch; the loop never merges and never pushes;
  * checks run against a throwaway PostgreSQL container, or a server you name that is not the one in CHAOS_DATABASE_URL;
  * secrets are removed from the environment of every command it starts;
  * the proposing agent can read and edit files but not run commands, and protected files may not change;
  * a change is kept only if every check passes, no test disappears and the simulation is not clearly slower;
  * iterations, minutes, money, changed lines and failures are all limited.

Standard library only, so it works before anything is installed. Needs git, uv and (for `run`) the Claude Code CLI."""

from __future__ import annotations

import argparse
import contextlib
import json
import os
import re
import secrets
import shlex
import shutil
import signal
import subprocess
import sys
import time
import xml.etree.ElementTree as ElementTree
from collections.abc import Callable
from dataclasses import asdict, dataclass, field
from datetime import UTC, datetime
from pathlib import Path
from urllib.parse import urlsplit

ROOT = Path(__file__).resolve().parents[1]
RUNS = ROOT / "quality" / "runs"  # git ignores it: logs, worktrees and the history of every attempt
STOP = RUNS / "STOP"
POSTGRES_IMAGE = "postgres:17-alpine"
SLOWDOWN_LIMIT = 1.25  # a benchmark more than 25% slower than before counts as a regression

# Financial history, the rules that guard it, the checks themselves and this loop are off limits to the agent.
PROTECTED = (
    "backend/migrations/", "backend/chaos/ledger/", "backend/tests/conftest.py", "backend/tests/invariants.py", ".github/",
    "tools/", "docker/", "docker-compose.yml", ".env", "backend/pyproject.toml", "backend/uv.lock", "frontend/package",
    ".claude/", "CLAUDE.md", "quality/",
)
SECRET_NAMES = re.compile(r"(KEY|TOKEN|SECRET|PASSWORD|CREDENTIAL|DATABASE_URL)", re.IGNORECASE)
FOCUSES = (
    "correctness: a rule in docs/ECONOMY_RULES.md that the code breaks, or an edge case that crashes or gives a wrong amount",
    "tests: important behaviour that no test covers yet",
    "performance: the slowest part of the daily cycle, without changing any result",
    "architecture: duplication, unclear responsibilities or code that is harder to follow than it needs to be",
    "security: input that is trusted too easily, or text written by an agent that is not treated as data",
)


class AgentFailed(Exception):
    """The agent gave no usable answer. It may have cost money all the same."""

    def __init__(self, reason: str, cost_usd: float):
        super().__init__(reason)
        self.cost_usd = cost_usd


class Stopped(Exception):
    """A limit was reached or a person ended the run."""


@dataclass
class Limits:
    iterations: int = 5
    minutes: float = 60
    cost_usd: float = 5.0
    failures: int = 3  # in a row
    changed_lines: int = 400


@dataclass
class Measurement:
    """The outcome of all checks for one version of the code."""

    passed: dict[str, bool] = field(default_factory=dict)
    tests: list[str] = field(default_factory=list)  # names of the tests that ran and passed
    benchmark_seconds: float | None = None
    notes: dict[str, str] = field(default_factory=dict)  # the end of the output of each failed check

    @property
    def green(self) -> bool:
        return bool(self.passed) and all(self.passed.values())

    def summary(self) -> str:
        checks = ", ".join(f"{name} {'ok' if ok else 'FAILED'}" for name, ok in self.passed.items())
        speed = f"; benchmark {self.benchmark_seconds:.1f}s" if self.benchmark_seconds is not None else ""
        return f"{checks}; {len(self.tests)} tests passed{speed}"


def regressions(before: Measurement, after: Measurement) -> list[str]:
    """Why the new version may not be kept. An empty list means that it is at least as good."""
    problems = [f"{name} fails" for name, ok in after.passed.items() if not ok]
    problems += [f"{name} no longer runs" for name in before.passed if name not in after.passed]
    lost = sorted(set(before.tests) - set(after.tests))
    if lost:
        problems.append(f"{len(lost)} tests no longer pass or have disappeared, such as {lost[0]}")
    if before.benchmark_seconds and after.benchmark_seconds and after.benchmark_seconds > before.benchmark_seconds * SLOWDOWN_LIMIT:
        problems.append(f"the simulation became slower: {before.benchmark_seconds:.1f}s to {after.benchmark_seconds:.1f}s")
    return problems


def forbidden(files: list[str]) -> list[str]:
    return [f for f in files if f.startswith(PROTECTED) or f.endswith((".env", ".pem"))]


def clean_environment(**extra: str) -> dict[str, str]:
    """The current environment without anything that looks like a secret or points at a real database."""
    return {k: v for k, v in os.environ.items() if not SECRET_NAMES.search(k) and not k.startswith(("CHAOS_", "GIT_CONFIG"))} | extra


class Shell:
    """Runs commands within the time that is left, and ends them when a person asks to stop."""

    def __init__(self, deadline: float, log: Path):
        self.deadline, self.log = deadline, log

    def check(self) -> None:
        if STOP.exists():
            raise Stopped("a person asked the loop to stop")
        if time.monotonic() > self.deadline:
            raise Stopped("the maximum execution time was reached")

    def run(self, command: list[str], cwd: Path, env: dict[str, str]) -> tuple[int, str]:
        self.check()
        output = self.log.with_suffix(f".{secrets.token_hex(4)}.txt")
        with output.open("w+", encoding="utf-8", errors="replace") as stream:
            process = subprocess.Popen(
                command, cwd=cwd, env=env, stdin=subprocess.DEVNULL, stdout=stream, stderr=subprocess.STDOUT, start_new_session=True
            )
            try:
                while process.poll() is None:
                    self.check()
                    time.sleep(0.2)
            finally:
                if process.poll() is None:
                    _end(process)
            stream.seek(0)
            text = stream.read()
        output.unlink()
        with self.log.open("a", encoding="utf-8") as log:
            log.write(f"\n$ {shlex.join(command)[:300]}\n{text}\n[exit {process.returncode}]\n")
        return process.returncode, text


def _end(process: subprocess.Popen) -> None:
    """End the command and everything it started."""
    if os.name == "nt":
        subprocess.run(["taskkill", "/F", "/T", "/PID", str(process.pid)], capture_output=True, check=False)
    else:
        with contextlib.suppress(ProcessLookupError):
            os.killpg(process.pid, signal.SIGKILL)
    process.wait()


def git(*args: str, cwd: Path = ROOT) -> str:
    return subprocess.run(["git", *args], cwd=cwd, check=True, capture_output=True, text=True).stdout.strip()


# Measuring


def measure(shell: Shell, tree: Path, server: str) -> Measurement:
    """Lint, types, tests and a benchmark. `server` is a PostgreSQL server on which databases may be created and dropped."""
    result = Measurement()
    backend, frontend, report = tree / "backend", tree / "frontend", tree.parent / "tests.xml"
    env = clean_environment(CHAOS_TEST_DATABASE_URL=server, CHAOS_DATABASE_URL=server)

    def check(name: str, command: list[str], cwd: Path) -> str:
        code, output = shell.run(command, cwd, env)
        result.passed[name] = code == 0
        if code:
            result.notes[name] = output[-3000:]
        return output

    check("install", ["uv", "sync", "--locked", "--quiet"], backend)
    check("lint", ["uv", "run", "ruff", "check", "."], backend)
    check("types", ["uv", "run", "mypy", "chaos"], backend)
    report.unlink(missing_ok=True)
    check("tests", ["uv", "run", "pytest", "-q", f"--junitxml={report}"], backend)
    result.tests = passed_tests(report)
    if (frontend / "package-lock.json").exists() and shutil.which("npm"):
        npm = shutil.which("npm") or "npm"
        check("dashboard install", [npm, "ci", "--no-fund", "--no-audit"], frontend)
        for script in ("lint", "test", "build"):
            check(f"dashboard {script}", [npm, "run", script], frontend)
    output = check("benchmark", ["uv", "run", "python", str(ROOT / "tools" / "benchmark.py")], backend)
    if found := re.search(r"^seconds (\d+\.\d+)$", output, re.MULTILINE):
        result.benchmark_seconds = float(found[1])
    return result


def passed_tests(report: Path) -> list[str]:
    if not report.exists():
        return []
    cases = ElementTree.parse(report).iter("testcase")
    return sorted(f"{c.get('classname')}::{c.get('name')}" for c in cases if not any(c.find(x) is not None for x in ("failure", "error", "skipped")))


# Proposing and changing


@dataclass
class Proposal:
    title: str
    problem: str
    plan: str
    cost_usd: float = 0.0


PROPOSAL_SCHEMA = {
    "type": "object", "additionalProperties": False, "required": ["title", "problem", "plan"],
    "properties": {
        "title": {"type": "string", "description": "Imperative commit title, at most 70 characters"},
        "problem": {"type": "string", "description": "What is wrong now, with file names and evidence"},
        "plan": {"type": "string", "description": "The smallest change that fixes it, and the test that proves it"},
    },
}


class ClaudeAgent:
    """Claude Code in headless mode. It gets file tools only: it cannot run commands or reach the network."""

    def __init__(self, shell: Shell, model: str | None):
        self.shell, self.model = shell, model

    def _ask(self, tree: Path, prompt: str, tools: str, budget: float, *extra: str) -> dict:
        command = [
            "claude", "--print", prompt, "--output-format", "json", "--tools", tools,
            "--allowedTools", ",".join(f"{t}(./**)" for t in tools.split(",")),  # inside the worktree only
            "--permission-mode", "dontAsk", "--setting-sources", "project", "--strict-mcp-config", "--no-session-persistence",
            "--max-budget-usd", f"{max(budget, 0.01):.2f}", *extra,
        ]
        if self.model:
            command += ["--model", self.model]
        env = clean_environment()
        for name in ("ANTHROPIC_API_KEY", "CLAUDE_CODE_OAUTH_TOKEN"):  # its own sign-in is the one secret it needs
            if name in os.environ:
                env[name] = os.environ[name]
        code, output = self.shell.run(command, tree, env)
        lines = [line for line in output.splitlines() if line.startswith("{")]
        answer = json.loads(lines[-1]) if lines else {}
        if code or not answer or answer.get("is_error"):
            # Without a statement of the cost, assume the worst: everything it was allowed to spend.
            raise AgentFailed(f"the agent failed: {str(answer.get('result') or output)[-500:]}", float(answer.get("total_cost_usd") or budget))
        return answer

    def propose(self, tree: Path, state: Measurement, history: list[dict], focus: str, budget: float) -> Proposal:
        tried = "\n".join(f"- {h['outcome']}: {h['title']}" for h in history if h.get("title")) or "- nothing yet"
        prompt = (
            f"Inspect this repository and propose ONE small, valuable improvement. Focus on {focus}.\n"
            f"Read docs/ and DEVELOPMENT_STATUS.md first. Current checks: {state.summary()}.\n"
            f"Output of failed checks: {json.dumps(state.notes)[:6000] or 'none'}\n"
            f"Tried before, do not repeat:\n{tried}\n"
            f"These paths may not change: {', '.join(PROTECTED)}. Do not propose removing or weakening tests."
        )
        answer = self._ask(tree, prompt, "Read,Glob,Grep", budget, "--json-schema", json.dumps(PROPOSAL_SCHEMA))
        data = answer.get("structured_output") or json.loads(answer["result"])
        title = " ".join(str(data["title"]).split())[:70]
        return Proposal(title, str(data["problem"]), str(data["plan"]), float(answer.get("total_cost_usd") or 0))

    def implement(self, tree: Path, proposal: Proposal, budget: float) -> float:
        prompt = (
            f"Make this approved change, nothing else, and add or extend a test that proves it.\n\nTitle: {proposal.title}\n"
            f"Problem: {proposal.problem}\nPlan: {proposal.plan}\n\nThese paths may not change: {', '.join(PROTECTED)}. Keep the style of "
            "the surrounding code. You cannot run commands; the checks run after you finish."
        )
        return float(self._ask(tree, prompt, "Read,Glob,Grep,Edit,Write", budget).get("total_cost_usd") or 0)


def ask_person(proposal: Proposal) -> bool:
    print(f"\n{proposal.title}\n\nProblem: {proposal.problem}\n\nPlan: {proposal.plan}\n")
    return input("Try this change? [y/N] ").strip().lower() in ("y", "yes")


# The loop


class Loop:
    def __init__(self, tree: Path, run_id: str, limits: Limits, shell: Shell, agent, measure_tree: Callable[[], Measurement], approve):
        self.tree, self.run_id, self.limits, self.shell = tree, run_id, limits, shell
        self.agent, self.measure, self.approve = agent, measure_tree, approve
        self.spent = 0.0
        self.history_file = RUNS / "history.jsonl"

    def history(self) -> list[dict]:
        if not self.history_file.exists():
            return []
        return [json.loads(line) for line in self.history_file.read_text(encoding="utf-8").splitlines() if line]

    def record(self, **outcome) -> None:
        self.history_file.parent.mkdir(parents=True, exist_ok=True)
        row = {"run": self.run_id, "at": datetime.now(UTC).isoformat(timespec="seconds"), **outcome}
        with self.history_file.open("a", encoding="utf-8") as stream:
            stream.write(json.dumps(row) + "\n")
        detail = f" ({outcome['reason']})" if outcome.get("reason") else ""
        print(f"[{self.run_id}] {outcome['outcome']}: {outcome.get('title', '')}{detail}", flush=True)

    def budget(self) -> float:
        left = self.limits.cost_usd - self.spent
        if left <= 0:
            raise Stopped("the usage limit was reached")
        return left

    def undo(self) -> None:
        git("reset", "--hard", "--quiet", "HEAD", cwd=self.tree)
        self.sweep()

    def sweep(self) -> None:
        """Remove everything git does not hold, ignored files too: a change could hide in an installed package or in .env."""
        git("clean", "-ffdxq", cwd=self.tree)

    def changed(self) -> tuple[list[str], int]:
        git("add", "--all", cwd=self.tree)
        rows = [r.split("\t") for r in git("diff", "--cached", "--numstat", "--no-renames", cwd=self.tree).splitlines()]
        return [r[2] for r in rows], sum(int(n) for r in rows for n in r[:2] if n != "-")

    def run(self) -> int:
        """Returns the number of improvements kept."""
        kept = failures = 0
        before = self.measure()
        self.record(outcome="baseline", green=before.green, summary=before.summary())
        try:
            for number in range(self.limits.iterations):
                self.shell.check()
                if failures >= self.limits.failures:
                    raise Stopped(f"{failures} attempts in a row failed")
                try:
                    after = self.attempt(FOCUSES[number % len(FOCUSES)], before)
                except Stopped:
                    raise
                except Exception as error:
                    self.spent += getattr(error, "cost_usd", 0.0)
                    self.undo()
                    self.record(outcome="error", reason=str(error)[:500])
                    failures += 1
                    continue
                if after is None:
                    failures += 1
                elif after is not before:
                    before, failures, kept = after, 0, kept + 1
            self.record(outcome="finished", kept=kept, reason="all iterations done", cost_usd=round(self.spent, 4))
        except (Stopped, KeyboardInterrupt) as end:
            self.undo()
            self.record(outcome="stopped", kept=kept, reason=str(end) or "interrupted", cost_usd=round(self.spent, 4))
        return kept

    def attempt(self, focus: str, before: Measurement) -> Measurement | None:
        """One cycle. Returns the new state if kept, None if the change failed, and `before` if a person declined it."""
        proposal = self.agent.propose(self.tree, before, self.history(), focus, self.budget())
        self.spent += proposal.cost_usd
        self.undo()  # proposing must not change anything
        if not self.approve(proposal):
            self.record(outcome="declined", title=proposal.title)
            return before
        self.spent += self.agent.implement(self.tree, proposal, self.budget())
        files, lines = self.changed()
        if not files:
            return self.reject(proposal, "nothing changed")
        if blocked := forbidden(files):
            return self.reject(proposal, f"it touches protected files: {', '.join(blocked[:5])}")
        if lines > self.limits.changed_lines:
            return self.reject(proposal, f"{lines} changed lines is more than {self.limits.changed_lines}")
        self.sweep()
        inspected = git("write-tree", cwd=self.tree)
        after = self.measure()
        problems = regressions(before, after)
        self.changed()
        if git("write-tree", cwd=self.tree) != inspected:  # the checks run code the agent wrote
            problems.append("files changed while the checks were running")
        if problems:
            return self.reject(proposal, "; ".join(problems))
        message = f"{proposal.title}\n\n{proposal.problem}\n\nBefore: {before.summary()}\nAfter: {after.summary()}"
        git("commit", "--quiet", "--no-verify", "-m", message, cwd=self.tree)
        self.record(
            outcome="kept", title=proposal.title, commit=git("rev-parse", "HEAD", cwd=self.tree), files=files, lines=lines,
            before=_short(before), after=_short(after),
        )
        return after

    def reject(self, proposal: Proposal, reason: str) -> None:
        self.undo()
        self.record(outcome="rolled back", title=proposal.title, reason=reason)


def _short(m: Measurement) -> dict:
    return {**{k: v for k, v in asdict(m).items() if k in ("passed", "benchmark_seconds")}, "tests": len(m.tests)}


# Surroundings


@contextlib.contextmanager
def test_server(url: str | None):
    """A PostgreSQL server for the checks that holds nothing of value."""
    if url:
        if _place(url) in {_place(u) for u in real_databases()}:
            sys.exit("Refused: the application uses that server, so it may hold a real world. Use another one, or Docker.")
        yield url
        return
    if not shutil.which("docker"):
        sys.exit("Docker is not available. Name a test server with --test-server.")
    name, password = f"novara-quality-{secrets.token_hex(4)}", secrets.token_hex(12)
    subprocess.run(
        ["docker", "run", "--detach", "--rm", "--name", name, "--publish", "127.0.0.1::5432", "--env", f"POSTGRES_PASSWORD={password}",
         "--tmpfs", "/var/lib/postgresql/data", POSTGRES_IMAGE], check=True, stdout=subprocess.DEVNULL,
    )
    try:
        for _ in range(120):  # over TCP: the image first starts a temporary server that only listens on a socket
            ready = subprocess.run(["docker", "exec", name, "pg_isready", "-h", "127.0.0.1", "-U", "postgres"], capture_output=True, check=False)
            if ready.returncode == 0:
                break
            time.sleep(0.5)
        else:
            sys.exit("The test database did not start.")
        port = subprocess.run(["docker", "port", name, "5432/tcp"], check=True, capture_output=True, text=True).stdout.split(":")[-1].strip()
        yield f"postgresql+psycopg://postgres:{password}@127.0.0.1:{port}/postgres"
    finally:
        subprocess.run(["docker", "rm", "--force", name], capture_output=True, check=False)


def real_databases() -> list[str]:
    """Every place the application could take its database from, its built-in default included."""
    found = [os.environ.get("CHAOS_DATABASE_URL", ""), "postgresql://localhost:5432/chaos"]
    for file in (ROOT / ".env", ROOT / "backend" / ".env"):
        if file.exists():
            found += re.findall(r"^\s*CHAOS_DATABASE_URL\s*=\s*[\"']?([^\s\"']+)", file.read_text(encoding="utf-8"), re.MULTILINE)
    return [u for u in found if u]


def _place(url: str) -> tuple[str, int]:
    parts = urlsplit(url)
    host = parts.hostname or "localhost"
    return ("localhost" if host in ("127.0.0.1", "::1") else host, parts.port or 5432)


@contextlib.contextmanager
def single_run():
    """Only one loop at a time. A lock left by a crashed run names its process, so a person can remove it."""
    RUNS.mkdir(parents=True, exist_ok=True)
    lock = RUNS / "LOCK"
    try:
        handle = os.open(lock, os.O_CREAT | os.O_EXCL | os.O_WRONLY)
    except FileExistsError:
        sys.exit(f"Another run is active (process {lock.read_text()}). If it crashed, delete {lock}.")
    try:
        os.write(handle, str(os.getpid()).encode())
        os.close(handle)
        STOP.unlink(missing_ok=True)
        yield
    finally:
        lock.unlink(missing_ok=True)


def start(args: argparse.Namespace) -> int:
    run_id = datetime.now(UTC).strftime("%Y%m%d-%H%M%S")
    limits = Limits(args.max_iterations, args.max_minutes, args.max_cost_usd, args.max_failures, args.max_changed_lines)
    with single_run(), test_server(args.test_server) as server:
        folder = RUNS / run_id
        tree, branch = folder / "tree", f"quality/{run_id}"
        folder.mkdir(parents=True)
        git("worktree", "add", "--quiet", "-b", branch, str(tree), args.base)
        shell = Shell(time.monotonic() + limits.minutes * 60, folder / "log.txt")
        kept = 0
        try:
            if args.command == "audit":
                result = measure(shell, tree, server)
                print(result.summary())
                for name, note in result.notes.items():
                    print(f"\n--- {name}\n{note}")
                return 0 if result.green else 1
            approve = ask_person if args.approve == "ask" else lambda proposal: True
            loop = Loop(tree, run_id, limits, shell, ClaudeAgent(shell, args.model), lambda: measure(shell, tree, server), approve)
            kept = loop.run()
        except Stopped as end:
            print(f"Stopped: {end}")
        finally:
            git("worktree", "remove", "--force", str(tree))
            if not kept:
                git("branch", "--quiet", "-D", branch)
        if kept:
            print(f"\n{kept} improvements are on branch {branch}. Review them with: git log -p {args.base}..{branch}\nNothing was merged.")
    return 0


def roll_back(args: argparse.Namespace) -> int:
    """Undo a kept change with a new commit on its quality branch, so the history shows both."""
    tree = RUNS / args.run / "tree"
    git("worktree", "add", "--quiet", str(tree), f"quality/{args.run}")
    try:
        git("revert", "--no-edit", args.commit, cwd=tree)
        print(git("log", "--oneline", "-1", cwd=tree))
    finally:
        git("worktree", "remove", "--force", str(tree))
    return 0


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    commands = parser.add_subparsers(dest="command", required=True)
    defaults = Limits()
    for name in ("audit", "run"):
        sub = commands.add_parser(name)
        sub.add_argument("--base", default="HEAD", help="commit or branch to start from")
        sub.add_argument("--test-server", help="PostgreSQL server for the checks (default: a throwaway Docker container)")
        sub.add_argument("--max-minutes", type=float, default=defaults.minutes)
        sub.add_argument("--max-iterations", type=int, default=defaults.iterations)
        sub.add_argument("--max-cost-usd", type=float, default=defaults.cost_usd)
        sub.add_argument("--max-failures", type=int, default=defaults.failures, help="failed attempts in a row")
        sub.add_argument("--max-changed-lines", type=int, default=defaults.changed_lines)
        sub.add_argument("--approve", choices=("ask", "auto"), default="ask")
        sub.add_argument("--model", help="model for the proposing agent (default: the one Claude Code uses)")
    commands.add_parser("stop")
    undo = commands.add_parser("rollback")
    undo.add_argument("commit")
    undo.add_argument("--run", required=True, help="the id in the branch name quality/<id>")
    args = parser.parse_args()
    if args.command == "stop":
        RUNS.mkdir(parents=True, exist_ok=True)
        STOP.touch()
        print("The loop will stop within a second and undo the change it was trying.")
        return 0
    return roll_back(args) if args.command == "rollback" else start(args)


if __name__ == "__main__":
    sys.exit(main())
