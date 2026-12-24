"""What the engine reports about a visit is what the offline strategist reads."""

from dataclasses import replace

from chaos.agents.brief import PastAction, PastDecision
from chaos.agents.strategist import Sighting, Strategist
from tests.agents.reports import brief, running_report


def test_the_strategist_understands_the_engine(bench):
    visitor, host = bench.found(0), bench.found(1)
    product = bench.product(host)
    product.quality, product.sold_today = 61.4, 3
    bench.at(2, 6)
    row, = bench.act(visitor, {"type": "visit_business", "company_id": host.id, "purpose": "observe"})
    assert row.status == "executed", row.detail
    action = PastAction("visit_business", {"company_id": host.id, "purpose": "observe"}, row.status, row.detail)
    seen = Strategist(replace(brief("Victor", running_report(3)), decisions=(PastDecision(2, "scouting", "", (action,)),)))
    sight = seen.seen(host.id, "food", product.tier)
    assert isinstance(sight, Sighting)
    assert (sight.price, sight.quality) == (float(product.price), 61)
    assert seen.seen(host.id, "food", "premium" if product.tier != "premium" else "economy") is None
    assert seen.seen(visitor.id, "food", product.tier) is None
