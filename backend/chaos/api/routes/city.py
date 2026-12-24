"""The state of the world as places and people, for the 3D city. Read-only, and derived from the same rows as the dashboard."""

from collections import defaultdict
from collections.abc import Iterable, Sequence
from decimal import Decimal

from fastapi import APIRouter
from sqlalchemy import and_, func, or_, select
from sqlalchemy.dialects.postgresql import distinct_on
from sqlalchemy.orm import Session

from ...models import (
    Agent,
    AgentDecision,
    Brand,
    BrandDay,
    Ceo,
    Company,
    Customer,
    Employee,
    Event,
    Inventory,
    Market,
    Product,
    Property,
    Resource,
    Supplier,
    Transaction,
    Visit,
    World,
)
from ...money import ZERO
from ..deps import Db, LiveWorld, company_summaries, mind_of, operating
from ..schemas import (
    CityBrand,
    CityCeo,
    CityCompany,
    CityDecision,
    CityDelivery,
    CityEffect,
    CityOut,
    CityProduct,
    CityProperty,
    CityPurchase,
    CitySupplier,
    MarketRef,
    MoodEvent,
    PurchaseItem,
    Ref,
    Resident,
)
from ..schemas import Visit as VisitOut
from .marketplace import list_products
from .world import get_regions

router = APIRouter(prefix="/city", tags=["city"])

SHIFTS = {"production": (6, 15), "research": (8, 17), "operations": (8, 17), "sales": (11, 20)}
GOVERNMENT_SHIFT = (8, 16)
BRAND_SHIFTS = ((7, 15), (9, 17), (12, 21))
SHARED_JOY = ("partnership", "investment")  # good news for both companies
GOOD = ("milestone", "breakthrough", "supply_contract", "expansion", "recovery", "new_leader", *SHARED_JOY)
BAD = ("distress", "contract_ended", "bankruptcy", "layoffs")
MOOD_HOURS = 6


class Premises:
    """The buildings one company leases, and what each is for."""

    def __init__(self, company: Company, leased: Iterable[Property]):
        rows = sorted(leased, key=lambda p: (p.leased_day or 0, p.id))
        self.outlets = [p for p in rows if p.kind == "outlet"]
        sites = [p for p in rows if p.kind != "outlet"]
        self.home = next((p for p in sites if p.region_id == company.home_region_id), next(iter(rows if not sites else sites), None))
        self.sites = sorted(sites, key=lambda p: (-p.capacity, p.id))

    def outlet(self, region_id: int | None) -> Property | None:
        return next((p for p in self.outlets if p.region_id == region_id), None)

    def shop(self, region_id: int | None) -> str | None:
        """Where somebody from this region buys."""
        return place(self.outlet(region_id) or self.home)


def place(building: Property | None) -> str | None:
    return f"property:{building.id}" if building else None


def _premises(companies: Iterable[Company], properties: Iterable[Property]) -> dict[int, Premises]:
    leased = defaultdict(list)
    for p in properties:
        leased[p.tenant_company_id].append(p)
    return {c.id: Premises(c, leased[c.id]) for c in companies}


def _workplaces(premises: dict[int, Premises], employees: Iterable[Employee]) -> dict[int, Property]:
    """The building each company employee works in. The simulation only knows the employer, so this follows fixed rules:
    sales staff stand in the outlet of their own region, everybody else fills the sites from the largest down."""
    result: dict[int, Property] = {}
    filled: dict[int, int] = defaultdict(int)
    for person in sorted(employees, key=lambda e: e.id):
        if person.company_id is None or not (own := premises.get(person.company_id)):
            continue
        outlet = own.outlet(person.region_id) if person.role == "sales" else None
        building = outlet or next((p for p in own.sites if filled[p.id] < p.capacity), own.home)
        if building:
            filled[building.id] += 1
            result[person.id] = building
    return result


def _rows(session: Session, model: type, world: World) -> Sequence:  # type: ignore[type-arg]
    return session.scalars(select(model).where(model.world_id == world.id).order_by(model.id)).all()  # type: ignore[attr-defined]


@router.get("")
def get_city(session: Db, world: LiveWorld) -> CityOut:
    companies: Sequence[Company] = _rows(session, Company, world)
    properties: Sequence[Property] = _rows(session, Property, world)
    employees: Sequence[Employee] = _rows(session, Employee, world)
    premises = _premises(companies, properties)
    staff: dict[int, int] = defaultdict(int)
    for building in _workplaces(premises, employees).values():
        staff[building.id] += 1
    regions = get_regions(session, world)
    names = {c.id: Ref.model_validate(c) for c in companies}
    jobless = sum(e.status == "unemployed" for e in employees)
    return CityOut(
        tick=world.current_tick, day=world.day, hour=world.hour, population=sum(r.population for r in regions),
        employed=len(employees) - jobless, unemployed=jobless,
        active_companies=sum(c.status in ("active", "distressed") for c in companies), regions=regions,
        properties=[
            CityProperty(
                id=p.id, region_id=p.region_id, kind=p.kind, name=p.name, capacity=p.capacity, daily_rent=p.daily_rent,  # type: ignore[arg-type]
                company_id=p.tenant_company_id, leased_day=p.leased_day,
                last_company=names.get(p.last_company_id or 0), vacated_day=p.vacated_day, staff=staff[p.id],
            )
            for p in properties
        ],
        companies=_companies(session, world, premises),
        suppliers=[
            CitySupplier(id=s.id, name=s.name, resource=resource, region_id=s.region_id, sold_today=s.sold_today)
            for s, resource in session.execute(
                select(Supplier, Resource.name).join(Resource, Resource.id == Supplier.resource_id)
                .where(Supplier.world_id == world.id).order_by(Supplier.id)
            )
        ],
        brands=[
            CityBrand(id=b.id, name=b.name, market=MarketRef.model_validate(m), units_sold_today=units or 0)
            for b, m, units in session.execute(
                select(Brand, Market, BrandDay.units_sold).join(Market, Market.id == Brand.market_id)
                .outerjoin(BrandDay, and_(BrandDay.brand_id == Brand.id, BrandDay.day == world.day))
                .where(Brand.world_id == world.id).order_by(Brand.id)
            )
        ],
        ceos=_ceos(session, world, companies),
        purchases=_purchases(session, world, companies, premises),
        deliveries=_deliveries(session, world, companies, premises),
        effects=[
            CityEffect.model_validate(e)
            for e in session.scalars(
                select(Event)
                .where(Event.world_id == world.id, Event.category == "world", Event.end_day >= world.day)
                .order_by(Event.id)
            )
        ],
    )


def _companies(session: Session, world: World, premises: dict[int, Premises]) -> list[CityCompany]:
    products = defaultdict(list)
    for p in list_products(session, world):
        products[p.company.id].append(p)
    stock = {
        company_id: units
        for company_id, units in session.execute(
            select(Inventory.company_id, func.sum(Inventory.quantity))
            .join(Company, Company.id == Inventory.company_id)
            .where(Company.world_id == world.id, Inventory.product_id.is_not(None)).group_by(Inventory.company_id)
        )
    }
    result = []
    for c in company_summaries(session, world):
        own, sites = products[c.id], premises[c.id].sites
        home = premises[c.id].home
        result.append(
            CityCompany(
                id=c.id, name=c.name, status=c.status, ceo_id=c.ceo.id, ceo_name=c.ceo.name, established=c.established,
                home_property_id=home.id if home else None, production_property_id=sites[0].id if sites else None,
                focus_market=c.focus_market, headcount=c.headcount, valuation=c.valuation, revenue_7d=c.revenue_7d,
                profit_7d=c.profit_7d, founded_day=c.founded_day, closed_day=c.closed_day,
                produced_today=sum(p.produced_today for p in own), sold_today=sum(p.sold_today for p in own),
                stock_units=stock.get(c.id, 0),
                products=[
                    CityProduct(id=p.id, name=p.name, market=p.market, price=p.price, stock=p.stock, sold_today=p.sold_today)
                    for p in own
                ],
            )
        )
    return result


def _ceos(session: Session, world: World, companies: Sequence[Company]) -> list[CityCeo]:
    company_of = {c.ceo_id: c for c in companies}
    decisions = {
        d.company_id: CityDecision(day=d.day, type=d.decision_type, summary=d.reasoning_summary, source=d.source)  # type: ignore[arg-type]
        for d in session.scalars(
            select(AgentDecision).where(AgentDecision.world_id == world.id).ext(distinct_on(AgentDecision.company_id))
            .order_by(AgentDecision.company_id, AgentDecision.day.desc())
        )
    }
    moods: dict[int | None, Event] = {}
    for e in session.scalars(
        select(Event)
        .where(
            Event.world_id == world.id, Event.tick > world.current_tick - MOOD_HOURS, Event.kind.in_(GOOD + BAD),
            or_(Event.company_id.is_not(None), Event.other_company_id.is_not(None)),
        )
        .order_by(Event.id)
    ):
        moods[e.company_id] = e
        if e.kind in SHARED_JOY:
            moods[e.other_company_id] = e
    visits = defaultdict(list)
    ceo_of = {c.id: c.ceo_id for c in companies}
    for v in session.scalars(select(Visit).where(Visit.world_id == world.id, Visit.day >= world.day).order_by(Visit.start_tick, Visit.id)):
        visits[v.ceo_id].append(
            VisitOut(
                id=v.id, kind=v.kind, place=_destination(v), start_tick=v.start_tick, end_tick=v.end_tick, purpose=v.purpose,
                status=v.status, outcome=v.outcome, other_ceo_id=ceo_of.get(v.other_company_id or 0),  # type: ignore[arg-type]
            )
        )
    result = []
    open_companies = operating(session, world)
    for ceo, status, mind in session.execute(
        select(Ceo, Agent.status, Agent.mind).join(Agent, Agent.ceo_id == Ceo.id).where(Ceo.world_id == world.id).order_by(Ceo.id)
    ):
        company = company_of[ceo.id]
        event = moods.get(company.id)
        goal = next((g for g in company.goals if isinstance(g, str) and g), None)
        result.append(
            CityCeo(
                id=ceo.id, name=ceo.name, company_id=company.id, status=status, home_region_id=company.home_region_id,
                objective=goal or company.strategy or None, latest_decision=decisions.get(company.id),
                mood=("good" if event.kind in GOOD else "bad") if event else None,
                mood_event=MoodEvent.model_validate(event) if event else None, visits=visits[ceo.id],
                mind=mind_of(mind, company.id, open_companies),
            )
        )
    return result


def _destination(visit: Visit) -> str:
    if visit.property_id:
        return f"property:{visit.property_id}"
    if visit.supplier_id:
        return f"supplier:{visit.supplier_id}"
    return visit.institution or f"arcade:{visit.region_id}"


def _purchases(
    session: Session, world: World, companies: Sequence[Company], premises: dict[int, Premises]
) -> list[CityPurchase]:
    """One entry per customer, shop and hour."""
    seller = {c.entity_id: c for c in companies}
    since = world.current_tick - 1
    found: dict[tuple[int, int, int], CityPurchase] = {}
    for t, customer_id, region_id, product in session.execute(
        select(Transaction, Customer.id, Customer.region_id, Product.name)
        .join(Customer, Customer.entity_id == Transaction.payer_entity_id)
        .outerjoin(Product, Product.id == Transaction.product_id)
        .where(
            Transaction.world_id == world.id, Transaction.day.in_((world.day - 1, world.day)),
            Transaction.kind.in_(("sale", "incumbent_purchase")), Transaction.tick.between(since, world.current_tick),
        )
        .order_by(Transaction.id)
    ):
        company = seller.get(t.payee_entity_id)
        purchase = found.setdefault(
            (t.tick, customer_id, t.payee_entity_id),
            CityPurchase(
                tick=t.tick, customer_id=customer_id, company_id=company.id if company else None,
                place=premises[company.id].shop(region_id) if company else f"arcade:{region_id}", amount=ZERO, items=[],
            ),
        )
        purchase.amount += Decimal(t.amount)
        if t.product_id:
            purchase.items.append(PurchaseItem(product_id=t.product_id, product=product, quantity=t.quantity or 0))
    return list(found.values())


def _deliveries(
    session: Session, world: World, companies: Sequence[Company], premises: dict[int, Premises]
) -> list[CityDelivery]:
    buyer = {c.entity_id: c.id for c in companies}
    result = []
    for t, supplier_id, resource in session.execute(
        select(Transaction, Supplier.id, Resource.name)
        .join(Supplier, Supplier.entity_id == Transaction.payee_entity_id)
        .join(Resource, Resource.id == Supplier.resource_id)
        .where(Transaction.world_id == world.id, Transaction.day == world.day, Transaction.kind == "materials")
        .order_by(Transaction.id)
    ):
        company_id = buyer[t.payer_entity_id]
        own = premises[company_id]
        result.append(
            CityDelivery(
                id=t.id, tick=t.tick, supplier_id=supplier_id, company_id=company_id, resource=resource,
                place=place(own.sites[0] if own.sites else own.home), quantity=t.quantity or 0, amount=t.amount,
            )
        )
    return result


@router.get("/residents")
def get_residents(session: Db, world: LiveWorld) -> list[Resident]:
    """Every simulated person, with their job. Nobody's position is recorded: the shifts are fixed rules per kind of work."""
    companies: Sequence[Company] = _rows(session, Company, world)
    employees: Sequence[Employee] = _rows(session, Employee, world)
    workplaces = _workplaces(_premises(companies, _rows(session, Property, world)), employees)
    job = {e.customer_id: e for e in employees if e.status == "employed"}
    result = []
    for c in _rows(session, Customer, world):
        e = job.get(c.id)
        where, shift = _work(e, workplaces) if e else (None, (None, None))
        result.append(
            Resident(
                id=c.id, name=c.name, segment=c.segment, region_id=c.region_id, employer=e.employer if e else None,  # type: ignore[arg-type]
                company_id=e.company_id if e else None, role=e.role if e else None, salary=e.salary if e else None,
                workplace=where, shift_start=shift[0], shift_end=shift[1], shopping_hour=c.shopping_hour,
            )
        )
    return result


def _work(person: Employee, workplaces: dict[int, Property]) -> tuple[str | None, tuple[int, int]]:
    if person.employer == "government":
        return "city_hall", GOVERNMENT_SHIFT
    if person.employer == "general":
        return f"arcade:{person.region_id}", BRAND_SHIFTS[person.id % len(BRAND_SHIFTS)]
    return place(workplaces.get(person.id)), SHIFTS.get(person.role or "", SHIFTS["operations"])
