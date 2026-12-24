"""Creates a world. Same seed and population give the same world."""

from decimal import Decimal

from sqlalchemy import insert, select
from sqlalchemy.orm import Session

from ..ledger.service import Ledger, Line
from ..models import (
    Agent,
    Brand,
    Ceo,
    Company,
    Customer,
    Employee,
    Entity,
    Event,
    Market,
    Property,
    Region,
    Relationship,
    Resource,
    Shareholder,
    Supplier,
    World,
)
from ..money import ZERO, money
from ..rng import rng_for
from . import catalog

STARTING_CAPITAL = Decimal("10000.00")
SHARES = 10_000
BASE_INCOME = 90.0
SHOPPING_HOURS = range(8, 22)


def create_world(session: Session, *, name: str = "Novara", seed: int, population: int, speed: float = 1.0) -> World:
    rng = rng_for(seed, "genesis")
    world = World(name=name, seed=seed, speed=speed, status="paused", current_tick=-1, money_supply=ZERO)
    session.add(world)
    session.flush()
    wid = world.id

    regions = {
        key: Region(
            world_id=wid, key=key, name=region, city=city, description=text,
            population_share=share, income_index=income, rent_index=rent,
        )
        for key, region, city, text, share, income, rent in catalog.REGIONS
    }
    resources = {
        key: Resource(world_id=wid, key=key, name=label, base_price=Decimal(price), price=Decimal(price))
        for key, label, price in catalog.RESOURCES
    }
    session.add_all([*regions.values(), *resources.values()])
    markets = [
        Market(
            world_id=wid, key=key, name=label, description=text, budget_weight=weight, reference_price=Decimal(price),
            recipe=recipe, labour_hours=labour, elasticity=elasticity, quality_weight=quality, perishable=perishable,
        )
        for key, label, text, weight, price, recipe, labour, elasticity, quality, perishable in catalog.MARKETS
    ]
    session.add_all(markets)
    session.flush()
    session.add_all(
        Brand(world_id=wid, market_id=market.id, name=label, price_factor=factor, popularity=popularity)
        for market in markets for label, factor, popularity in catalog.BRANDS[market.key]
    )

    institutions = {
        kind: Entity(world_id=wid, kind=kind, name=label)
        for kind, label in [
            ("government", "Government of Novara"),
            ("bank", "Bank of Novara"),
            ("general", "Novara Incumbent Industries"),
        ]
    }
    session.add_all(institutions.values())
    supplier_entities = [Entity(world_id=wid, kind="supplier", name=s[0]) for s in catalog.SUPPLIERS]
    session.add_all(supplier_entities)
    session.flush()
    session.add_all(
        Supplier(
            world_id=wid, entity_id=e.id, name=label, resource_id=resources[res].id, region_id=regions[reg].id,
            price_factor=factor, daily_capacity=max(20, round(capacity * population / 600)), flexibility=flexibility,
        )
        for e, (label, res, reg, factor, capacity, flexibility) in zip(supplier_entities, catalog.SUPPLIERS, strict=True)
    )
    _create_properties(session, wid, regions, population, rng)

    openings = [(e.id, money(5000 * population / 600)) for e in supplier_entities]
    openings += _create_population(session, wid, seed, regions, population)
    openings += [
        (institutions["general"].id, money(550 * population)),
        (institutions["government"].id, money(200 * population)),
        (institutions["bank"].id, money(700 * population)),
    ]
    companies = _create_companies(session, wid)
    openings += [(c.entity_id, STARTING_CAPITAL) for c in companies]

    ledger = Ledger(session, wid, tick=-1, day=0)
    for entity_id, amount in openings:
        ledger.post(
            "genesis", "Opening capital", [Line(entity_id, "cash", amount), Line(entity_id, "capital", -amount)],
            issue_money=True,
        )
    ledger.flush()
    world.money_supply = ledger.money_supply()
    session.add(Agent(world_id=wid, kind="news", learned={}))
    session.add(
        Event(
            world_id=wid, tick=0, day=1, kind="genesis", category="world", major=True,
            title="The Republic of Novara opens its free market",
            description=f"Twelve founders each receive €{STARTING_CAPITAL:,.0f} in capital. What they build with it is up to them.",
            data={"capital_per_company": str(STARTING_CAPITAL), "companies": len(companies), "population": population},
        )
    )
    session.flush()
    return world


def _create_properties(session: Session, wid: int, regions: dict, population: int, rng) -> None:
    rows = []
    for region in regions.values():
        for kind, (label, capacity, rent, per_100) in catalog.PROPERTY_KINDS.items():
            floor = {"studio": 12, "factory": 2}.get(kind, 3)  # every founder can start where they like
            count = max(floor, round(region.population_share * population / 100 * per_100))
            for number in range(1, count + 1):
                rows.append(
                    {
                        "world_id": wid, "region_id": region.id, "kind": kind, "capacity": capacity,
                        "name": f"{label} {number}, {rng.choice(catalog.STREETS)} Street, {region.city}",
                        "daily_rent": money(float(rent) * region.rent_index * rng.uniform(0.9, 1.15)),
                    }
                )
    session.execute(insert(Property), rows)


def _create_population(session: Session, wid: int, seed: int, regions: dict, population: int) -> list[tuple[int, Decimal]]:
    rng = rng_for(seed, "population")
    region_list = list(regions.values())
    names = [f"{rng.choice(catalog.FIRST_NAMES)} {rng.choice(catalog.LAST_NAMES)}" for _ in range(population)]
    entities = [Entity(world_id=wid, kind="household", name=n) for n in names]
    session.add_all(entities)
    session.flush()
    market_keys = [m[0] for m in catalog.MARKETS]
    openings, customers, jobs = [], [], []
    for entity in entities:
        region = rng.choices(region_list, [r.population_share for r in region_list])[0]
        segment, _, multiplier, price_s, quality_s = rng.choices(catalog.SEGMENTS, [s[1] for s in catalog.SEGMENTS])[0]
        income = BASE_INCOME * region.income_index * multiplier * rng.uniform(0.85, 1.15)
        customers.append(
            Customer(
                world_id=wid, entity_id=entity.id, region_id=region.id, name=entity.name, segment=segment,
                income=round(income, 2), price_sensitivity=round(price_s * rng.uniform(0.85, 1.15), 3),
                quality_sensitivity=round(quality_s * rng.uniform(0.85, 1.15), 3),
                preferences={k: round(rng.lognormvariate(0, 0.35), 3) for k in market_keys},
                brand_loyalty={}, shopping_hour=rng.choice(list(SHOPPING_HOURS)),
            )
        )
        openings.append((entity.id, money(income * 10)))
        jobs.append((region.id, income))
    session.add_all(customers)
    session.flush()
    for customer, (region_id, income) in zip(customers, jobs, strict=True):
        skill = min(98.0, max(10.0, rng.gauss(32 + income / 3, 12)))
        roll = rng.random()
        employer = "general" if roll < 0.74 else "government" if roll < 0.86 else None
        salary = money(income * 0.98)
        session.add(
            Employee(
                world_id=wid, customer_id=customer.id, region_id=region_id, name=customer.name, skill=round(skill, 1),
                productivity=round(0.75 + skill / 200, 3), salary_expectation=money(income * 0.88),
                status="employed" if employer else "unemployed", employer=employer,
                role="staff" if employer else None, salary=salary if employer else ZERO, hired_day=0 if employer else None,
            )
        )
    session.flush()
    return openings


def _create_companies(session: Session, wid: int) -> list[Company]:
    companies = []
    for profile in catalog.CEOS:
        ceo = Ceo(world_id=wid, **profile._asdict())
        entity = Entity(world_id=wid, kind="company", name=f"{profile.name}'s venture")
        founder = Entity(world_id=wid, kind="founder", name=profile.name)
        session.add_all([ceo, entity, founder])
        session.flush()
        company = Company(
            world_id=wid, entity_id=entity.id, founder_entity_id=founder.id, ceo_id=ceo.id, name=entity.name,
            mission="", strategy=profile.business_strategy, goals=[profile.ambition], shares_outstanding=SHARES,
            valuation=STARTING_CAPITAL, tax_loss_carryforward=ZERO,
        )
        session.add(company)
        session.flush()
        session.add(Shareholder(company_id=company.id, holder_entity_id=founder.id, shares=SHARES))
        session.add(Agent(world_id=wid, kind="ceo", ceo_id=ceo.id, learned=initial_tendencies(profile)))
        companies.append(company)
    for i, a in enumerate(companies):
        session.add_all(Relationship(world_id=wid, company_a_id=a.id, company_b_id=b.id) for b in companies[i + 1 :])
    session.flush()
    return companies


def initial_tendencies(p: catalog.CeoProfile) -> dict[str, float]:
    """Starting points that measured outcomes later push up or down (0..1). See docs/AGENT_SYSTEM.md."""
    return {
        "price_aggression": round((p.competitiveness * 0.7 + (100 - p.financial_discipline) * 0.3) / 100, 3),
        "marketing_intensity": round((p.risk_tolerance * 0.5 + p.competitiveness * 0.5) / 100, 3),
        "quality_focus": round((p.innovation * 0.8 + p.financial_discipline * 0.2) / 100, 3),
        "expansion_appetite": round((p.risk_tolerance * 0.8 + p.competitiveness * 0.2) / 100, 3),
        "debt_appetite": round((p.risk_tolerance * 0.6 + (100 - p.financial_discipline) * 0.4) / 100, 3),
        "deal_appetite": round((p.innovation * 0.3 + p.risk_tolerance * 0.7) / 100, 3),
    }


def live_world(session: Session) -> World | None:
    """The one world that is not archived."""
    return session.scalar(select(World).where(World.status != "archived").order_by(World.id.desc()).limit(1))
