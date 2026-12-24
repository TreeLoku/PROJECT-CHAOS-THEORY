"""The city endpoints: every building, job, purchase and delivery must follow from the simulation's own records."""

from collections import Counter
from collections.abc import Iterator
from decimal import Decimal

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import func, select

from chaos.agents.minds import Mind, Outing
from chaos.api import security
from chaos.api.app import create_app
from chaos.db import transaction
from chaos.models import (
    Agent,
    Company,
    Customer,
    Employee,
    Event,
    Inventory,
    Property,
    Region,
    Supplier,
    Transaction,
    Visit,
    World,
)
from chaos.worker.runner import run_next_tick


@pytest.fixture
def client(database: str) -> Iterator[TestClient]:
    security.limiter.clear()
    yield TestClient(create_app())
    security.limiter.clear()


def test_a_new_world_is_a_city_of_vacant_buildings(client: TestClient, world_id: int) -> None:
    city = client.get("/api/city").json()
    assert (city["tick"], city["day"], city["hour"], city["population"], city["active_companies"]) == (-1, 1, 0, 60, 12)
    assert city["employed"] + city["unemployed"] == 60
    assert city["properties"] and all(p["company_id"] is None and p["staff"] == 0 for p in city["properties"])
    assert all(c["home_property_id"] is None and c["products"] == [] for c in city["companies"])
    assert all(c["latest_decision"] is None and c["mind"] is None and c["visits"] == [] for c in city["ceos"])
    assert city["purchases"] == city["deliveries"] == city["effects"] == []


def test_staff_work_in_the_buildings_their_company_leases(client: TestClient, world_id: int) -> None:
    with transaction() as session:
        company = session.scalars(select(Company).order_by(Company.id)).first()
        home, away = session.scalars(select(Region).order_by(Region.id).limit(2)).all()
        assert company
        company.home_region_id = home.id

        def lease(kind: str, region: Region, day: int, capacity: int) -> int:
            building = session.scalars(select(Property).where(
                Property.kind == kind, Property.region_id == region.id, Property.tenant_company_id.is_(None))).first()
            assert building
            building.tenant_company_id, building.leased_day, building.capacity = company.id, day, capacity
            session.flush()
            return building.id

        studio, factory, outlet = lease("studio", home, 2, 2), lease("factory", away, 1, 3), lease("outlet", away, 3, 5)
        people = session.scalars(select(Employee).order_by(Employee.id).limit(8)).all()
        for number, person in enumerate(people):
            person.status, person.employer, person.company_id, person.salary = "employed", "company", company.id, Decimal(50)
            person.role, person.region_id = ("production", home.id)
            if number >= 6:  # one seller lives near the outlet, the other does not
                person.role, person.region_id = "sales", (away.id if number == 6 else home.id)
        customers = [p.customer_id for p in people]
    city = client.get("/api/city").json()
    mine = next(c for c in city["companies"] if c["id"] == company.id)
    assert (mine["home_property_id"], mine["production_property_id"], mine["headcount"]) == (studio, factory, 8)
    staff = {p["id"]: p["staff"] for p in city["properties"] if p["company_id"] == company.id}
    assert staff == {factory: 3, studio: 4, outlet: 1}  # the factory fills first, and whoever does not fit works at home base
    residents = {r["id"]: r for r in client.get("/api/city/residents").json()}
    assert len(residents) == 60
    assert Counter(residents[c]["workplace"] for c in customers) == {f"property:{b}": n for b, n in staff.items()}
    assert (residents[customers[6]]["workplace"], residents[customers[6]]["shift_start"]) == (f"property:{outlet}", 11)
    for r in residents.values():
        assert (r["employer"] is None) == (r["workplace"] is None) == (r["shift_start"] is None) == (r["salary"] is None)
        if r["employer"] == "general":
            assert r["workplace"].startswith("arcade:")


def test_the_city_agrees_with_the_books_hour_by_hour(client: TestClient, world_id: int) -> None:
    """Runs three real days and compares what the city shows with the transactions."""
    sales = deliveries = 0
    seen: Counter[str] = Counter()
    for _ in range(72):
        assert run_next_tick(world_id)
        city = client.get("/api/city").json()
        tick = city["tick"]
        with transaction() as session:
            spent = session.scalar(select(func.sum(Transaction.amount)).where(
                Transaction.tick.in_((tick - 1, tick)), Transaction.kind.in_(("sale", "incumbent_purchase")))) or 0
            bought = session.scalar(select(func.sum(Transaction.amount)).where(
                Transaction.day == city["day"], Transaction.kind == "materials")) or 0
            stock = session.scalar(select(func.coalesce(func.sum(Inventory.quantity), 0)).where(Inventory.product_id.is_not(None)))
        assert sum(Decimal(p["amount"]) for p in city["purchases"]) == spent
        assert sum(Decimal(d["amount"]) for d in city["deliveries"]) == bought
        assert sum(c["stock_units"] for c in city["companies"]) == stock
        places = {f"property:{p['id']}": p for p in city["properties"]}
        for p in city["purchases"]:
            if p["company_id"] is None:
                assert p["place"].startswith("arcade:") and p["items"] == []
            else:
                assert places[p["place"]]["company_id"] == p["company_id"] and p["items"]
                sales += 1
        for d in city["deliveries"]:
            assert places[d["place"]]["company_id"] == d["company_id"]
            deliveries += 1
        headcount = {c["id"]: c["headcount"] for c in city["companies"]}
        staff: Counter[int] = Counter()
        for p in city["properties"]:
            if p["company_id"]:
                staff[p["company_id"]] += p["staff"]
        assert all(staff[c] == n for c, n in headcount.items())
        institutions = {"bank", "city_hall", *(f"arcade:{r['id']}" for r in city["regions"]), *(f"supplier:{s['id']}" for s in city["suppliers"])}
        with transaction() as session:
            stored = {v.id: v for v in session.scalars(select(Visit).where(Visit.day == city["day"]))}
        shown = {v["id"]: (ceo["id"], v) for ceo in city["ceos"] for v in ceo["visits"]}
        assert shown.keys() == stored.keys() and bool(shown) == (city["hour"] >= 6)
        for ceo_id, v in shown.values():
            assert v["place"] in places or v["place"] in institutions
            assert ceo_id == stored[v["id"]].ceo_id
            assert (v["outcome"] is None) == (v["status"] in ("planned", "under_way"))  # never what is not known yet
            assert (v["status"] == "planned") == (tick < v["start_tick"])
            seen[v["status"]] += 1
        for a in (a for d in client.get("/api/agents/activity").json()["recent_decisions"] for a in d["actions"]):
            if a["status"] == "pending":
                assert a["visit"] and a["visit"]["status"] in ("planned", "under_way") and tick < a["visit"]["end_tick"]
                seen["pending talk"] += 1
    assert sales and deliveries
    assert all(seen[k] for k in ("planned", "under_way", "completed", "pending talk"))
    assert all(c["latest_decision"]["source"] == "mock" and c["objective"] for c in city["ceos"])


def test_only_world_events_in_force_are_effects(client: TestClient, world_id: int) -> None:
    with transaction() as session:
        world = session.get(World, world_id)
        assert world
        world.current_tick = 24 * 4  # day 5
        for title, category, end in (("Over", "world", 4), ("Now", "world", 5), ("Deal", "deal", 9), ("Open", "world", None)):
            session.add(Event(world_id=world_id, tick=1, day=1, kind="k", category=category, title=title, description="", end_day=end))
    assert [e["title"] for e in client.get("/api/city").json()["effects"]] == ["Now"]


def test_large_answers_are_compressed(client: TestClient, world_id: int) -> None:
    assert client.get("/api/city/residents", headers={"Accept-Encoding": "gzip"}).headers["content-encoding"] == "gzip"
    assert "content-encoding" not in client.get("/api/world/status", headers={"Accept-Encoding": "gzip"}).headers


def test_places_name_real_rows(client: TestClient, world_id: int) -> None:
    city = client.get("/api/city").json()
    with transaction() as session:
        assert len(city["suppliers"]) == session.scalar(select(func.count()).select_from(Supplier))
        assert city["population"] == session.scalar(select(func.count()).select_from(Customer))


def test_a_ceo_reacts_to_the_newest_event_at_the_company(client: TestClient, world_id: int) -> None:
    with transaction() as session:
        world = session.get(World, world_id)
        assert world
        world.current_tick = 30
        a, b, c, d = (x.id for x in session.scalars(select(Company).order_by(Company.id).limit(4)))
        for tick, kind, company, other in (
            (24, "bankruptcy", d, None), (25, "layoffs", a, None), (26, "partnership", a, b), (27, "distress", c, a), (28, "price_change", b, None),
        ):
            session.add(Event(world_id=world_id, tick=tick, day=2, kind=kind, category="company", title=kind, description="", company_id=company, other_company_id=other))
    ceos = {x["company_id"]: x for x in client.get("/api/city").json()["ceos"]}
    assert [ceos[x]["mood"] for x in (a, b, c, d)] == ["good", "good", "bad", None]  # d's news is six hours old
    assert ceos[a]["mood_event"]["title"] == "partnership" and ceos[d]["mood_event"] is None


def test_a_vacated_building_remembers_its_last_company(client: TestClient, world_id: int) -> None:
    with transaction() as session:
        company, building = session.scalars(select(Company)).first(), session.scalars(select(Property)).first()
        assert company and building
        building.last_company_id, building.vacated_day = company.id, 4
    shown = next(p for p in client.get("/api/city").json()["properties"] if p["id"] == building.id)
    assert (shown["last_company"], shown["vacated_day"], shown["company_id"]) == ({"id": company.id, "name": company.name}, 4, None)


def test_the_inner_life_of_the_ceos_is_shown(client: TestClient, world_id: int) -> None:
    def out(partner: int | None) -> dict[str, object]:
        return {"start_hour": 19, "end_hour": 21, "activity": "dinner", "place": "arcade:1", "with_company_id": partner, "reason": "Hungry"}

    with transaction() as session:
        a, b, c = session.scalars(select(Company).order_by(Company.id).limit(3)).all()
        ids = a.id, b.id, c.id
        for company, partner in ((a, b.id), (b, a.id), (c, None)):
            agent = session.scalars(select(Agent).where(Agent.ceo_id == company.ceo_id)).one()
            agent.mind = Mind(day=1, mood="angry", thoughts=["Not again."], today=[Outing.model_validate(out(partner))]).model_dump()
    minds = {x["company_id"]: x["mind"] for x in client.get("/api/city").json()["ceos"]}
    assert minds[ids[0]]["mood"] == "angry" and minds[ids[0]]["today"][0]["with_company_id"] == ids[1]
    assert sum(m is None for m in minds.values()) == 9
    with transaction() as session:  # b closes in the morning, before the evening that was planned
        company = session.get_one(Company, ids[1])
        company.status, company.closed_day = "bankrupt", 2
        ceo_ids = [session.get_one(Company, i).ceo_id for i in ids]
    minds = {x["company_id"]: x["mind"] for x in client.get("/api/city").json()["ceos"]}
    assert [len(minds[i]["today"]) for i in ids] == [0, 0, 1]
    assert [len(client.get(f"/api/ceos/{i}").json()["mind"]["today"]) for i in ceo_ids] == [0, 0, 1]
