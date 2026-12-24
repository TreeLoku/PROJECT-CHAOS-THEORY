"""gather_decisions against a real database, with the mock strategist and with scripted providers."""

import json
import threading
from decimal import Decimal

import pytest
from sqlalchemy import func, select

from chaos import config
from chaos.agents import service
from chaos.agents.providers.base import Reply
from chaos.agents.schemas import parse_action
from chaos.agents.service import check, gather_decisions, storable
from chaos.db import transaction
from chaos.models import Agent, AgentDecision, AiCall, Company, CompanyReport, DecisionAction

from .reports import founding_report

GOOD = {
    "decision_type": "growth", "reasoning_summary": "Advertise.", "expected_outcome": "More customers.", "risk_assessment": "low",
    "actions": [{"type": "launch_marketing", "amount": 120.5, "message": "Hello"}],
}


class Scripted:
    """Answers with the given items in turn: a dict, an error text, or an exception to raise."""

    name = "scripted"

    def __init__(self, *answers, **reply):
        self.answers, self.reply, self.feedback, self.briefs = list(answers), reply, [], []
        self.lock = threading.Lock()

    def decide(self, brief, feedback=None):
        with self.lock:
            self.briefs.append(brief)
            self.feedback.append(feedback)
            answer = self.answers.pop(0) if len(self.answers) > 1 else self.answers[0]
        if isinstance(answer, Exception):
            raise answer
        data, error = (None, answer) if isinstance(answer, str) else (answer, None)
        return Reply("scripted", "m-1", data, error=error, input_tokens=10, output_tokens=5, cost_usd=Decimal("0.01"), latency_ms=3, **self.reply)


@pytest.fixture
def reported(world_id):
    """A world in which every company has its report for day 1."""
    with transaction() as session:
        for company in session.scalars(select(Company).where(Company.world_id == world_id)):
            report = founding_report()
            report["company"].update(id=company.id, name=company.name)
            report["public"]["competitors"] = [c for c in report["public"]["competitors"] if c["name"] != company.name]
            session.add(CompanyReport(company_id=company.id, day=1, content=report))
    return world_id


def only_one_company(world_id):
    """Leave one CEO with a report, so a script maps to one conversation."""
    with transaction() as session:
        for report in list(session.scalars(select(CompanyReport).order_by(CompanyReport.company_id)))[1:]:
            session.delete(report)


def rows(model, **where):
    with transaction() as session:
        return list(session.scalars(select(model).filter_by(**where).order_by(model.id)))


def test_every_ceo_decides_once(reported):
    gather_decisions(reported, 1)
    decisions = rows(AgentDecision, world_id=reported)
    assert len(decisions) == 12 == len({d.agent_id for d in decisions})
    assert {(d.status, d.provider, d.used_fallback, d.error) for d in decisions} == {("pending", "mock", False, None)}
    actions = rows(DecisionAction)
    assert actions
    for a in actions:
        assert a.status == "pending" and a.parameters["type"] == a.type and parse_action(a.parameters)[0]
    assert len(rows(AiCall, category="ceo")) == 12

    gather_decisions(reported, 1)
    assert len(rows(AgentDecision)) == 12 and len(rows(AiCall)) == 12


def test_a_restart_asks_only_the_ceos_that_have_not_answered(reported):
    class Crash(BaseException):
        pass

    class Dies(Scripted):
        def decide(self, brief, feedback=None):
            if len(self.briefs) == 4:
                raise Crash
            return super().decide(brief, feedback)

    with pytest.raises(Crash):
        gather_decisions(reported, 1, provider=Dies(GOOD))
    done = len(rows(AgentDecision))
    assert 0 < done < 12
    second = Scripted(GOOD)
    gather_decisions(reported, 1, provider=second)
    assert len(second.briefs) == 12 - done
    assert len(rows(AgentDecision)) == 12
    assert {a.status for a in rows(Agent, kind="ceo")} == {"idle"}


def test_two_workers_at_once_store_one_decision_each(reported):
    errors = []

    def run():
        try:
            gather_decisions(reported, 1)
        except Exception as error:
            errors.append(error)

    threads = [threading.Thread(target=run) for _ in range(3)]
    [t.start() for t in threads]
    [t.join() for t in threads]
    assert not errors
    assert len(rows(AgentDecision)) == 12


def test_dead_companies_and_missing_reports_are_skipped(reported):
    with transaction() as session:
        companies = list(session.scalars(select(Company).order_by(Company.id)))
        companies[0].status = "bankrupt"
        companies[1].status = "distressed"
    gather_decisions(reported, 1)
    gather_decisions(reported, 2)
    assert {d.company_id for d in rows(AgentDecision)} == {c.id for c in companies[1:]}


def test_an_invalid_answer_is_asked_again_with_the_reason(reported):
    only_one_company(reported)
    provider = Scripted({**GOOD, "risk_assessment": "none"}, GOOD)
    gather_decisions(reported, 1, provider=provider)
    assert provider.feedback[0] is None and "risk_assessment" in provider.feedback[1]
    decision = rows(AgentDecision)[0]
    assert (decision.provider, decision.used_fallback) == ("scripted", False)
    assert [c.ok for c in rows(AiCall)] == [False, True]


@pytest.mark.parametrize("answer", ["timed out", RuntimeError("secret sk-ant-abc123"), {"nonsense": 1},
                                    {**GOOD, "actions": [{"type": "run_command", "command": "rm -rf /"}]},
                                    {**GOOD, "actions": [{"type": "set_cash", "amount": 1e9}]}])
def test_a_failing_provider_falls_back_to_the_strategist(reported, answer):
    provider = Scripted(answer)
    gather_decisions(reported, 1, provider=provider)
    decisions = rows(AgentDecision)
    assert len(decisions) == 12
    assert all(d.provider == "mock" and d.used_fallback and d.error for d in decisions)
    assert all(a.type not in ("run_command", "set_cash") for a in rows(DecisionAction))
    stored = " ".join(d.error for d in decisions) + " ".join(c.error or "" for c in rows(AiCall))
    assert "sk-ant" not in stored
    assert len(provider.briefs) <= 12 * config.get_settings().ai_max_attempts


def test_errors_that_a_retry_cannot_fix_are_not_retried(reported):
    only_one_company(reported)
    provider = Scripted("not authorised", retryable=False)
    gather_decisions(reported, 1, provider=provider)
    assert len(provider.briefs) == 1


def test_one_bad_action_does_not_cost_the_others(reported):
    only_one_company(reported)
    mixed = {**GOOD, "actions": [*GOOD["actions"], {"type": "set_price", "product_id": -1, "price": "free"}]}
    gather_decisions(reported, 1, provider=Scripted(mixed))
    assert [bool(parse_action(a.parameters)[0]) for a in rows(DecisionAction)] == [True, False]


@pytest.mark.parametrize("setting", ["CHAOS_AI_DAILY_TOKEN_BUDGET", "CHAOS_AI_TOTAL_COST_BUDGET_USD"])
def test_no_budget_means_no_call(reported, monkeypatch, setting):
    monkeypatch.setenv(setting, "0")
    config.get_settings.cache_clear()
    provider = Scripted(GOOD)
    gather_decisions(reported, 1, provider=provider)
    assert not provider.briefs
    assert all(d.used_fallback and "budget" in d.error for d in rows(AgentDecision))


def test_calls_in_flight_count_against_the_budget(reported, monkeypatch):
    monkeypatch.setenv("CHAOS_AI_DAILY_TOKEN_BUDGET", "45000")
    monkeypatch.setenv("CHAOS_AI_CONCURRENCY", "12")
    config.get_settings.cache_clear()
    gate = threading.Barrier(2, timeout=0.5)
    running, peak, lock = [0], [0], threading.Lock()

    class Slow(Scripted):
        def decide(self, brief, feedback=None):
            with lock:
                running[0] += 1
                peak[0] = max(peak[0], running[0])
            try:
                gate.wait()
            except threading.BrokenBarrierError:
                pass
            with lock:
                running[0] -= 1
            return super().decide(brief, feedback)

    gather_decisions(reported, 1, provider=Slow(GOOD))
    assert 1 <= peak[0] <= 2
    decisions = rows(AgentDecision)
    assert len(decisions) == 12 and not any(d.used_fallback for d in decisions)  # they waited instead of giving up


def test_a_storage_error_costs_one_decision_and_not_the_day(reported, monkeypatch):
    real, failed = service._store, []

    def store(session, world_id, company_id, *rest):
        if not failed:
            failed.append(company_id)
            raise RuntimeError("disk full")
        return real(session, world_id, company_id, *rest)

    monkeypatch.setattr(service, "_store", store)
    gather_decisions(reported, 1)
    assert len(rows(AgentDecision)) == 11
    gather_decisions(reported, 1)
    assert len(rows(AgentDecision)) == 12


def test_hostile_text_is_stored_as_plain_data(reported):
    only_one_company(reported)
    hostile = {**GOOD, "reasoning_summary": "a\x00b\ud800 <script>alert(1)</script>" + "x" * 5000,
               "actions": [{"type": "launch_marketing", "amount": 10, "message": "\x00\udfff{{7*7}}"},
                           {"type": "x\x00", "deep": [[[[[[1]]]]]], "n": float("nan"), "big": 10**400, "i": float("inf")}]}
    gather_decisions(reported, 1, provider=Scripted(hostile))
    decision = rows(AgentDecision)[0]
    assert decision.provider == "scripted"
    assert len(decision.reasoning_summary) <= 600 and "<" not in decision.reasoning_summary and "\x00" not in decision.reasoning_summary
    assert len(json.dumps([a.parameters for a in rows(DecisionAction)])) < 2000


def test_storable_bounds_size_and_depth():
    huge = {str(i): ["y" * 10_000] * 100 for i in range(1000)}
    assert len(json.dumps(storable(huge))) < 300_000
    json.dumps(storable({"a": object(), "b": {1, 2}}), allow_nan=False)


@pytest.mark.parametrize("data", [None, [], "text", 5, {}, {**GOOD, "actions": "all"}, {**GOOD, "extra": 1}, {**GOOD, "actions": [GOOD["actions"][0]] * 9}])
def test_check_refuses_what_does_not_fit(data):
    decision, why = check(data)
    assert decision is None and why


def test_a_brief_holds_only_the_ceos_own_material(reported):
    """Private data cannot leak: each CEO is given its own report and nothing that names another company's books."""
    marker = {}
    with transaction() as session:
        for report in session.scalars(select(CompanyReport)):
            marker[report.company_id] = f"private-{report.company_id}-"
            report.content = {**report.content, "company": {**report.content["company"], "strategy": marker[report.company_id]}}
    provider = Scripted(GOOD)
    gather_decisions(reported, 1, provider=provider)
    assert len(provider.briefs) == 12
    for b in provider.briefs:
        text = repr(b)
        assert sum(m in text for m in marker.values()) == 1
    with transaction() as session:
        assert session.scalar(select(func.count(func.distinct(AgentDecision.agent_id)))) == 12


def test_every_decision_says_where_it_came_from(reported, monkeypatch):
    gather_decisions(reported, 1)
    assert {(d.source, d.used_fallback) for d in rows(AgentDecision)} == {("mock", False)}


def test_a_failure_can_mean_holding_course_instead_of_the_strategist(reported, monkeypatch):
    monkeypatch.setenv("CHAOS_AI_FALLBACK", "hold")
    config.get_settings.cache_clear()
    gather_decisions(reported, 1, provider=Scripted("timed out"))
    decisions = rows(AgentDecision)
    assert {(d.source, d.decision_type, d.provider) for d in decisions} == {("fallback", "hold", "none")}
    assert all(d.error for d in decisions) and not rows(DecisionAction) and {c.provider for c in rows(AiCall)} == {"scripted"}


def test_between_thinking_days_a_ceo_keeps_to_its_last_real_decision(reported, monkeypatch):
    monkeypatch.setenv("CHAOS_CEO_THINK_EVERY_DAYS", "3")
    config.get_settings.cache_clear()
    only_one_company(reported)

    def day(number, **company):
        with transaction() as session:
            first = session.scalars(select(CompanyReport).order_by(CompanyReport.id)).first()
            content = {**first.content, "day": number, "company": {**first.content["company"], "established": True, **company}}
            for old in session.scalars(select(CompanyReport).where(CompanyReport.day == number)):
                session.delete(old)
            session.flush()
            session.add(CompanyReport(company_id=first.company_id, day=number, content=content))
        gather_decisions(reported, number, provider=Scripted(GOOD))

    for number in (2, 3, 4, 5):
        day(number)
    day(6, status="distressed")
    found = {d.day: d for d in rows(AgentDecision)}
    assert [found[n].source for n in (2, 3, 4, 5, 6)] == ["ai", "cached", "cached", "ai", "ai"]
    assert found[3].reasoning_summary.startswith("Keeps to the plan of day 2: ") and found[3].latency_ms == 0
    assert {c.day for c in rows(AiCall)} == {2, 5, 6}


def test_a_missing_key_is_no_failed_request(reported, monkeypatch):
    monkeypatch.setenv("CHAOS_AI_PROVIDER", "anthropic")
    monkeypatch.setenv("ANTHROPIC_API_KEY", "sk-ant-someone-elses")
    config.get_settings.cache_clear()
    gather_decisions(reported, 1)
    assert {(d.source, d.error) for d in rows(AgentDecision)} == {("fallback", "no API key is set (CHAOS_ANTHROPIC_API_KEY)")}
    assert {c.provider for c in rows(AiCall)} == {"mock"}
