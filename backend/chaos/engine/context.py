"""Everything one tick needs: the session, the ledger, seeded randomness and the live rows of the world."""

import random
from collections import defaultdict
from collections.abc import Iterable
from decimal import Decimal
from functools import cached_property
from typing import Any

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from ..ledger.service import Ledger, Line, Movement
from ..models import (
    Agent,
    Brand,
    Ceo,
    Company,
    CompanyRegion,
    Customer,
    Employee,
    Entity,
    Event,
    Inventory,
    Market,
    Partnership,
    Product,
    Property,
    Region,
    Relationship,
    Resource,
    Supplier,
    SupplierContract,
    World,
)
from ..money import ZERO, money
from ..rng import rng_for
from ..world.names import real_names

LIVE = ("active", "distressed")


class Context:
    def __init__(self, session: Session, world: World, tick: int):
        self.session, self.world, self.tick = session, world, tick
        self.day, self.hour = tick // 24 + 1, tick % 24
        self._ledger: Ledger | None = None
        self.research_today: dict[int, float] = defaultdict(float)  # spent per product; survives a refused action

    @property
    def ledger(self) -> Ledger:
        if self._ledger is None:  # quiet hours never touch money, so they never load the books
            self._ledger = Ledger(self.session, self.world.id, self.tick, self.day)
        return self._ledger

    def flush(self) -> None:
        if self._ledger is not None:
            self._ledger.flush()

    def forget(self) -> None:
        """Drop cached rows after a savepoint was rolled back; they reload from the database."""
        for name, attribute in vars(type(self)).items():
            if isinstance(attribute, cached_property):
                self.__dict__.pop(name, None)

    def rng(self, *scope: object) -> random.Random:
        return rng_for(self.world.seed, self.tick, *scope)

    def _all(self, model: Any, *where: Any) -> list[Any]:
        return list(self.session.scalars(select(model).where(model.world_id == self.world.id, *where).order_by(model.id)))

    # Institutions
    @cached_property
    def _institutions(self) -> dict[str, int]:
        rows = self.session.execute(
            select(Entity.kind, Entity.id).where(
                Entity.world_id == self.world.id, Entity.kind.in_(["government", "bank", "general"])
            )
        )
        return {kind: entity_id for kind, entity_id in rows}

    @property
    def government(self) -> int:
        return self._institutions["government"]

    @property
    def bank(self) -> int:
        return self._institutions["bank"]

    @property
    def general(self) -> int:
        """The incumbent economy outside the twelve companies: landlords, agencies and established brands."""
        return self._institutions["general"]

    # World rows
    @cached_property
    def regions(self) -> dict[int, Region]:
        return {r.id: r for r in self._all(Region)}

    @cached_property
    def region_by_key(self) -> dict[str, Region]:
        return {r.key: r for r in self.regions.values()}

    @cached_property
    def markets(self) -> dict[int, Market]:
        return {m.id: m for m in self._all(Market)}

    @cached_property
    def market_by_key(self) -> dict[str, Market]:
        return {m.key: m for m in self.markets.values()}

    @cached_property
    def resources(self) -> dict[int, Resource]:
        return {r.id: r for r in self._all(Resource)}

    @cached_property
    def resource_by_key(self) -> dict[str, Resource]:
        return {r.key: r for r in self.resources.values()}

    @cached_property
    def suppliers(self) -> list[Supplier]:
        return self._all(Supplier)

    @cached_property
    def brands(self) -> dict[int, list[Brand]]:
        """Established brands per market. A market opened by a CEO has none."""
        found: dict[int, list[Brand]] = defaultdict(list)
        for brand in self._all(Brand):
            found[brand.market_id].append(brand)
        return found

    @cached_property
    def real_names(self) -> frozenset[str]:
        return real_names(self.session, self.world.id)

    def brand_price(self, market: Market, brand: Brand | None) -> Decimal:
        return money(float(market.reference_price) * self.world.price_level * (brand.price_factor if brand else 1.0))

    @cached_property
    def contracts(self) -> list[SupplierContract]:
        return self._all(SupplierContract, SupplierContract.end_day >= self.day)

    @cached_property
    def partnerships(self) -> list[Partnership]:
        return self._all(Partnership, Partnership.end_day >= self.day)

    @cached_property
    def companies(self) -> dict[int, Company]:
        return {c.id: c for c in self._all(Company)}

    @property
    def live_companies(self) -> list[Company]:
        return [c for c in self.companies.values() if c.status in LIVE]

    @cached_property
    def ceos(self) -> dict[int, Ceo]:
        return {c.id: c for c in self._all(Ceo)}

    @cached_property
    def agents(self) -> dict[int, Agent]:
        """CEO agents by company id."""
        by_ceo = {a.ceo_id: a for a in self._all(Agent, Agent.kind == "ceo")}
        return {c.id: by_ceo[c.ceo_id] for c in self.companies.values()}

    @cached_property
    def products(self) -> dict[int, Product]:
        return {p.id: p for p in self._all(Product, Product.status == "active")}

    def products_of(self, company_id: int) -> list[Product]:
        return [p for p in self.products.values() if p.company_id == company_id and p.status == "active"]

    @cached_property
    def _inventory(self) -> dict[tuple[str, int, int], Inventory]:
        rows = self.session.scalars(
            select(Inventory).join(Company, Company.id == Inventory.company_id).where(Company.world_id == self.world.id)
        )
        return {
            ("product", i.company_id, i.product_id) if i.product_id else ("resource", i.company_id, i.resource_id): i  # type: ignore[misc]
            for i in rows
        }

    def stock(self, company_id: int, *, product_id: int | None = None, resource_id: int | None = None) -> Inventory:
        kind, item = ("product", product_id) if product_id else ("resource", resource_id)
        key = (kind, company_id, item)
        if key not in self._inventory:
            row = Inventory(
                company_id=company_id, product_id=product_id, resource_id=resource_id, quantity=0, total_cost=ZERO
            )
            self.session.add(row)
            self._inventory[key] = row  # type: ignore[index]
        return self._inventory[key]  # type: ignore[index]

    def inventory_of(self, company_id: int) -> list[Inventory]:
        return [i for (_, c, _), i in sorted(self._inventory.items()) if c == company_id]

    @cached_property
    def staff(self) -> dict[int, list[Employee]]:
        grouped: dict[int, list[Employee]] = defaultdict(list)
        for e in self._all(Employee, Employee.company_id.is_not(None)):
            grouped[e.company_id].append(e)
        return grouped

    @cached_property
    def households(self) -> dict[int, int]:
        """Entity id by customer id."""
        rows = self.session.execute(select(Customer.id, Customer.entity_id).where(Customer.world_id == self.world.id))
        return {customer_id: entity_id for customer_id, entity_id in rows}

    @cached_property
    def workforce(self) -> int:
        return self.session.scalar(select(func.count()).where(Employee.world_id == self.world.id)) or 1

    @cached_property
    def company_regions(self) -> dict[int, set[int]]:
        grouped: dict[int, set[int]] = defaultdict(set)
        rows = self.session.execute(
            select(CompanyRegion.company_id, CompanyRegion.region_id)
            .join(Company, Company.id == CompanyRegion.company_id)
            .where(Company.world_id == self.world.id)
        )
        for company_id, region_id in rows:
            grouped[company_id].add(region_id)
        return grouped

    @cached_property
    def leases(self) -> dict[int, list[Property]]:
        grouped: dict[int, list[Property]] = defaultdict(list)
        for p in self._all(Property, Property.tenant_company_id.is_not(None)):
            grouped[p.tenant_company_id].append(p)
        return grouped

    def vacate(self, place: Property) -> None:
        place.last_company_id, place.vacated_day = place.tenant_company_id, self.day
        place.tenant_company_id, place.leased_day = None, None

    def headcount_capacity(self, company_id: int) -> int:
        return sum(p.capacity for p in self.leases[company_id])

    @cached_property
    def _relationships(self) -> dict[tuple[int, int], Relationship]:
        return {(r.company_a_id, r.company_b_id): r for r in self._all(Relationship)}

    def relationship(self, a: int, b: int) -> Relationship:
        return self._relationships[min(a, b), max(a, b)]

    def adjust_trust(self, a: int, b: int, delta: float) -> None:
        r = self.relationship(a, b)
        r.trust = round(min(100.0, max(0.0, r.trust + delta)), 2)

    # World events in force
    @cached_property
    def active_world_events(self) -> list[Event]:
        return self._all(Event, Event.category == "world", Event.end_day.is_not(None), Event.end_day >= self.day)

    def effect(self, name: str, key: str | None = None) -> float:
        """Product of all multipliers in force for an effect, e.g. effect("resource_price", "metals")."""
        result = 1.0
        for event in self.active_world_events:
            effects = event.data.get("effects", {}).get(name, {})
            result *= effects.get("*", 1.0)
            if key is not None:
                result *= effects.get(key, 1.0)
        return result

    # Recording
    def event(
        self, kind: str, category: str, title: str, description: str = "", *, major: bool = False,
        company: Company | None = None, other: Company | None = None, region_id: int | None = None,
        market_id: int | None = None, end_day: int | None = None, **data: Any,
    ) -> Event:
        row = Event(
            world_id=self.world.id, tick=self.tick, day=self.day, kind=kind, category=category, title=title,
            description=description, major=major, company_id=company.id if company else None,
            other_company_id=other.id if other else None, region_id=region_id, market_id=market_id, end_day=end_day,
            data=data,
        )
        self.session.add(row)
        self.session.flush()
        return row

    def pay(self, payer: int, payee: int, amount: Decimal, debit: str, credit: str, kind: str, description: str) -> None:
        self.ledger.pay(payer, payee, amount, debit, credit, kind, description)

    def cash(self, company: Company) -> Decimal:
        return self.ledger.cash(company.entity_id)

    def distribute(self, payer: int, amounts: Iterable[tuple[int, Decimal]], debit: str, credit: str, kind: str, description: str) -> Decimal:
        """One entry paying many recipients. Returns the total."""
        rows = [(e, a) for e, a in amounts if a > 0]
        total = sum((a for _, a in rows), ZERO)
        if not rows:
            return ZERO
        lines = [Line(payer, debit, total), Line(payer, "cash", -total)]
        for entity_id, amount in rows:
            lines += [Line(entity_id, "cash", amount), Line(entity_id, credit, -amount)]
        self.ledger.post(kind, description, lines, [Movement(payer, e, a, kind) for e, a in rows])
        return total


def take_from_stock(row: Inventory, quantity: int) -> Decimal:
    """Remove units at average cost. The last unit takes any rounding remainder with it."""
    if quantity > row.quantity:
        raise ValueError(f"cannot take {quantity} units, only {row.quantity} in stock")
    cost = row.total_cost if quantity == row.quantity else money(row.total_cost * quantity / row.quantity)
    row.quantity -= quantity
    row.total_cost -= cost
    return cost
