"""Companies: profile, statements, products and people."""

from fastapi import APIRouter
from sqlalchemy import func, or_, select

from ...models import (
    Company,
    CompanyFinance,
    CompanyRegion,
    Employee,
    Entity,
    Inventory,
    Investment,
    Loan,
    Partnership,
    Property,
    Region,
    Relationship,
    Resource,
    Shareholder,
    Supplier,
    SupplierContract,
)
from ..deps import (
    Days,
    Db,
    LiveWorld,
    PathId,
    company_of,
    company_refs,
    company_summaries,
    last_closed_day,
    sampling,
)
from ..schemas import (
    CompanyDetail,
    CompanyHistoryOut,
    CompanyPoint,
    CompanySummary,
    ContractOut,
    EmployeeOut,
    FinanceDay,
    FinancialsOut,
    InvestmentOut,
    LoanOut,
    MaterialOut,
    PartnershipOut,
    ProductOut,
    PropertyOut,
    RegionRef,
    RelationshipOut,
    ShareholderOut,
)
from .marketplace import list_products

router = APIRouter(prefix="/companies", tags=["companies"])


@router.get("")
def get_companies(session: Db, world: LiveWorld) -> list[CompanySummary]:
    return company_summaries(session, world)


@router.get("/history")
def get_history(session: Db, world: LiveWorld, days: Days = 90) -> CompanyHistoryOut:
    """Valuation, revenue, profit and market share of every company, for comparison charts."""
    first, stride = sampling(last := last_closed_day(session, world.id) or 0, days)
    rows = session.execute(
        select(
            CompanyFinance.company_id, CompanyFinance.day, CompanyFinance.valuation, CompanyFinance.revenue,
            CompanyFinance.net_profit, CompanyFinance.market_share,
        )
        .where(
            CompanyFinance.world_id == world.id, CompanyFinance.day.between(first, last),
            (last - CompanyFinance.day) % stride == 0,
        )
        .order_by(CompanyFinance.day, CompanyFinance.company_id)
    )
    return CompanyHistoryOut(stride=stride, points=[CompanyPoint.model_validate(dict(r)) for r in rows.mappings()])


@router.get("/{company_id}")
def get_company(session: Db, world: LiveWorld, company_id: PathId) -> CompanyDetail:
    company = company_of(session, world, company_id)
    summary = company_summaries(session, world, company_id)[0]
    refs = company_refs(session, world.id)
    today = world.day

    owners = session.execute(
        select(Shareholder.shares, func.coalesce(Company.name, Entity.name), Entity.kind, Company.id)
        .join(Entity, Entity.id == Shareholder.holder_entity_id)
        .outerjoin(Company, Company.entity_id == Entity.id)
        .where(Shareholder.company_id == company_id, Shareholder.shares > 0)
        .order_by(Shareholder.shares.desc(), Shareholder.id)
    )
    properties = session.execute(
        select(Property, Region.name).join(Region, Region.id == Property.region_id)
        .where(Property.tenant_company_id == company_id).order_by(Property.id)
    )
    contracts = session.execute(
        select(SupplierContract, Supplier.name, Resource.name)
        .join(Supplier, Supplier.id == SupplierContract.supplier_id)
        .join(Resource, Resource.id == Supplier.resource_id)
        .where(SupplierContract.company_id == company_id, SupplierContract.end_day >= today)
        .order_by(SupplierContract.id)
    )
    partnerships = session.scalars(
        select(Partnership)
        .where(or_(Partnership.company_a_id == company_id, Partnership.company_b_id == company_id), Partnership.end_day >= today)
        .order_by(Partnership.id)
    )
    investments = session.scalars(
        select(Investment)
        .where(or_(Investment.investor_company_id == company_id, Investment.target_company_id == company_id))
        .order_by(Investment.id.desc())
    )
    materials = session.execute(
        select(Resource.name, Inventory.quantity, Inventory.total_cost)
        .join(Resource, Resource.id == Inventory.resource_id)
        .where(Inventory.company_id == company_id, Inventory.quantity > 0).order_by(Resource.id)
    )
    relationships = session.scalars(
        select(Relationship)
        .where(or_(Relationship.company_a_id == company_id, Relationship.company_b_id == company_id))
        .order_by(Relationship.trust.desc(), Relationship.id)
    )
    regions = session.scalars(
        select(Region).join(CompanyRegion, CompanyRegion.region_id == Region.id)
        .where(CompanyRegion.company_id == company_id).order_by(Region.id)
    )

    def other(a: int, b: int) -> int:
        return b if a == company_id else a

    return CompanyDetail(
        **dict(summary),
        strategy=company.strategy, goals=company.goals, days_in_arrears=company.days_in_arrears,
        shares_outstanding=company.shares_outstanding,
        regions=[RegionRef.model_validate(r) for r in regions],
        shareholders=[
            ShareholderOut(
                holder=name, kind=kind, company_id=owner_id, shares=shares,
                percentage=shares / company.shares_outstanding if company.shares_outstanding else 0.0,
            )
            for shares, name, kind, owner_id in owners
        ],
        loans=[
            LoanOut.model_validate(loan)
            for loan in session.scalars(select(Loan).where(Loan.company_id == company_id).order_by(Loan.id.desc()))
        ],
        properties=[
            PropertyOut(
                id=p.id, name=p.name, kind=p.kind, region=region, capacity=p.capacity, daily_rent=p.daily_rent,
                leased_day=p.leased_day,
            )
            for p, region in properties
        ],
        contracts=[
            ContractOut(
                supplier=supplier, resource=resource, discount_pct=c.discount_pct, daily_volume=c.daily_volume,
                start_day=c.start_day, end_day=c.end_day,
            )
            for c, supplier, resource in contracts
        ],
        partnerships=[
            PartnershipOut(
                partner=refs[other(p.company_a_id, p.company_b_id)], kind=p.kind, start_day=p.start_day, end_day=p.end_day
            )
            for p in partnerships
        ],
        investments=[
            InvestmentOut(
                id=i.id, investor=refs[i.investor_company_id], target=refs[i.target_company_id], kind=i.kind, day=i.day,
                amount=i.amount, shares=i.shares, book_value=i.book_value,
            )
            for i in investments
        ],
        materials=[MaterialOut(resource=name, quantity=q, total_cost=cost) for name, q, cost in materials],
        relationships=[
            RelationshipOut(company=refs[other(r.company_a_id, r.company_b_id)], trust=r.trust) for r in relationships
        ],
    )


@router.get("/{company_id}/financials")
def get_financials(session: Db, world: LiveWorld, company_id: PathId, days: Days = 90) -> FinancialsOut:
    company_of(session, world, company_id)
    last = session.scalar(select(func.max(CompanyFinance.day)).where(CompanyFinance.company_id == company_id)) or 0
    first, stride = sampling(last, days)
    rows = session.scalars(
        select(CompanyFinance)
        .where(
            CompanyFinance.company_id == company_id, CompanyFinance.day.between(first, last),
            (last - CompanyFinance.day) % stride == 0,
        )
        .order_by(CompanyFinance.day)
    )
    return FinancialsOut(company_id=company_id, stride=stride, days=[FinanceDay.model_validate(r) for r in rows])


@router.get("/{company_id}/products")
def get_products(session: Db, world: LiveWorld, company_id: PathId) -> list[ProductOut]:
    company_of(session, world, company_id)
    return list_products(session, world, company_id=company_id, include_discontinued=True)


@router.get("/{company_id}/employees")
def get_employees(session: Db, world: LiveWorld, company_id: PathId) -> list[EmployeeOut]:
    company_of(session, world, company_id)
    rows = session.scalars(
        select(Employee).where(Employee.company_id == company_id).order_by(Employee.salary.desc(), Employee.id)
    )
    return [EmployeeOut.model_validate(r) for r in rows]
