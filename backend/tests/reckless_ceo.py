"""CEOs that press every button: valid, greedy, broken and hostile actions, chosen by a seeded draw.

They replace `agents.service.gather_decisions` in tests, so the engine faces far worse input than any real agent sends."""

import json

from sqlalchemy import select

from chaos.db import transaction
from chaos.models import Agent, AgentDecision, Company, CompanyReport, DecisionAction, World
from chaos.rng import rng_for

HOSTILE = [
    {"type": "set_balance", "amount": "1000000"},
    {"type": "pay_dividend", "amount": "99999999.99"},
    {"type": "take_loan", "amount": "-5", "term_days": 30},
    {"type": "take_loan", "amount": "NaN", "term_days": 30},
    {"type": "propose_acquisition", "company_id": 9223372036854775807, "amount": "1"},
    {"type": "respond_proposal", "proposal_id": 10**30, "accept": True},
    {"type": "set_price", "product_id": 1, "price": "0.001"},
    {"type": "launch_marketing", "amount": "10", "message": "'; drop table worlds; -- <script>alert(1)</script>"},
    {"type": "open_market", "name": "___", "description": "", "parent_market": "food"},
    {"type": "establish_company", "name": "Same Name", "mission": "", "home_region": "solhaven", "focus_market": "food"},
    {"type": "visit_business", "company_id": [1], "purpose": "network"},
    {"type": "propose_partnership", "company_id": {"id": 1}, "kind": ["co_marketing"]},
    {"nonsense": [[[[1]]]]},
]


def choose(rng, report: dict) -> list[dict]:
    public, own = report["public"], report["products"]
    regions, markets = [r["key"] for r in public["regions"]], public["markets"]
    if not report["company"]["established"]:
        return [{"type": "establish_company", "name": rng.choice(["Same Name", f"Venture {rng.randrange(10**6)}"]), "mission": "",
                 "home_region": rng.choice(regions), "focus_market": rng.choice(markets)["key"]}]
    rivals = [c["id"] for c in public["competitors"]] or [report["company"]["id"]]
    cash = max(1.0, float(report["finance"]["cash"]))
    market = rng.choice(markets)
    price = round(float(market["reference_price"]) * rng.uniform(0.3, 2.5), 2)
    amount = str(round(cash * rng.choice([0.05, 0.2, 0.6, 1.0, 1.5]) + 0.01, 2))
    product = rng.choice(own) if own else None
    options = [
        {"type": "create_product", "name": f"Item {rng.randrange(10**6)}", "description": "", "market": market["key"],
         "tier": rng.choice(["economy", "standard", "premium"]), "target_price": str(price), "units_per_day": rng.choice([1, 10, 60, 100000])},
        {"type": "launch_marketing", "amount": amount, "message": "Buy"},
        {"type": "hire", "role": rng.choice(["production", "sales", "research", "operations"]), "count": rng.randint(1, 25),
         "daily_salary": str(rng.choice([60, 110, 180, 400]))},
        {"type": "dismiss", "role": rng.choice(["production", "sales"]), "count": rng.randint(1, 10)},
        {"type": "adjust_salaries", "percent": rng.uniform(-20, 30)},
        {"type": "take_loan", "amount": amount, "term_days": rng.randint(7, 180)},
        {"type": "lease_property", "kind": rng.choice(["studio", "workshop", "factory"])},
        {"type": "expand_region", "region": rng.choice(regions)},
        {"type": "open_market", "name": f"Market {rng.choice('ABCDEFGH')} craze", "description": "", "parent_market": market["key"]},
        {"type": "buy_materials", "resource": rng.choice(public["resources"])["key"], "quantity": rng.randint(1, 5000), "max_unit_price": "90"},
        {"type": "negotiate_supplier", "supplier_id": rng.choice(public["suppliers"])["id"], "discount_pct": rng.uniform(1, 20),
         "daily_volume": 1000, "term_days": 30},
        {"type": "propose_partnership", "company_id": rng.choice(rivals), "kind": rng.choice(["co_marketing", "joint_procurement"])},
        {"type": "propose_investment", "company_id": rng.choice(rivals), "amount": amount},
        {"type": "propose_acquisition", "company_id": rng.choice(rivals), "amount": amount},
        {"type": "visit_business", "company_id": rng.choice(rivals), "purpose": rng.choice(["observe", "network"])},
        {"type": "pay_dividend", "amount": amount},
        rng.choice(HOSTILE),
    ]
    if product:
        options += [
            {"type": "set_price", "product_id": product["id"], "price": str(round(float(product["price"]) * rng.uniform(0.4, 2), 2))},
            {"type": "set_production", "product_id": product["id"], "units_per_day": rng.randint(0, 300)},
            {"type": "invest_research", "product_id": product["id"], "amount": amount},
            {"type": "discontinue_product", "product_id": product["id"]},
        ]
    if report["loans"]:
        options.append({"type": "repay_loan", "loan_id": rng.choice(report["loans"])["id"], "amount": amount})
    if report["operations"]["leases"]:
        options.append({"type": "end_lease", "property_id": rng.choice(report["operations"]["leases"])["id"]})
    answers = [
        {"type": "respond_proposal", "proposal_id": p["id"], "accept": rng.random() < 0.7} for p in report["proposals_received"]
    ]
    picked = answers[:4] + rng.sample(options, rng.randint(1, 5))
    if not own:
        picked.append(options[0])
    return picked[:8]


def gather_decisions(world_id: int, day: int) -> None:
    with transaction() as s:
        seed = s.get_one(World, world_id).seed
        rows = s.execute(
            select(Company, CompanyReport, Agent)
            .join(CompanyReport, (CompanyReport.company_id == Company.id) & (CompanyReport.day == day))
            .join(Agent, Agent.ceo_id == Company.ceo_id)
            .where(Company.world_id == world_id, Company.status.in_(["active", "distressed"]))
            .order_by(Company.id)
        ).all()
        done = set(s.scalars(select(AgentDecision.agent_id).where(AgentDecision.world_id == world_id, AgentDecision.day == day)))
        for number, (company, report, agent) in enumerate(rows):
            if agent.id in done:
                continue
            decision = AgentDecision(
                world_id=world_id, agent_id=agent.id, company_id=company.id, day=day, decision_type="chaos", reasoning_summary="",
                expected_outcome="", risk_assessment="high", provider="test", model="reckless",
            )
            s.add(decision)
            s.flush()
            actions = choose(rng_for(seed, "reckless", day, number), report.content)
            s.add_all(
                DecisionAction(decision_id=decision.id, position=i, type=str(a.get("type"))[:120], parameters=json.loads(json.dumps(a)))
                for i, a in enumerate(actions)
            )
