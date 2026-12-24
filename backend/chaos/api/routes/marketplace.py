"""Products on sale and the movements of money behind them."""

from fastapi import APIRouter
from sqlalchemy import func, or_, select
from sqlalchemy.orm import Session, aliased

from ...engine.cycle import DECISION_HOUR
from ...models import Company, Entity, Inventory, Market, Product, Transaction, World
from ..deps import Before, Db, Id, Keyword, Limit, LiveWorld, company_of
from ..schemas import CompanyRef, MarketRef, ProductOut, TransactionOut, TransactionPage

router = APIRouter()


def list_products(
    session: Session, world: World, *, company_id: int | None = None, market: str | None = None,
    include_discontinued: bool = False,
) -> list[ProductOut]:
    query = (
        select(Product, Company, Market, func.coalesce(Inventory.quantity, 0))
        .join(Company, Company.id == Product.company_id)
        .join(Market, Market.id == Product.market_id)
        .outerjoin(Inventory, Inventory.product_id == Product.id)
        .where(Product.world_id == world.id)
        .order_by(Product.status, Product.units_sold.desc(), Product.id)
    )
    if company_id is not None:
        query = query.where(Product.company_id == company_id)
    if market is not None:
        query = query.where(Market.key == market)
    if not include_discontinued:
        query = query.where(Product.status == "active")
    # The counters of the day restart with production. Until then, and once a product is withdrawn, they are of an earlier day.
    producing = world.hour >= DECISION_HOUR

    def today(product: Product, value: int) -> int:
        return value if producing and product.status == "active" else 0

    return [
        ProductOut(
            id=p.id, name=p.name, description=p.description, company=CompanyRef.model_validate(c),
            market=MarketRef.model_validate(m), tier=p.tier, status=p.status, price=p.price,
            reference_price=m.reference_price, quality=p.quality, rating=p.rating if p.rating_count else None,
            rating_count=p.rating_count, units_sold=p.units_sold, sold_today=today(p, p.sold_today),
            produced_today=today(p, p.produced_today), unmet_demand=today(p, p.unmet_demand),
            production_target=p.production_target,
            stock=stock, launched_day=p.launched_day,
        )
        for p, c, m, stock in session.execute(query.limit(1000))
    ]


@router.get("/marketplace", tags=["marketplace"])
def get_marketplace(
    session: Db, world: LiveWorld, market: Keyword = None
) -> list[ProductOut]:
    """Every product on sale, best sellers first. Products in the same market compete with each other."""
    return list_products(session, world, market=market)


@router.get("/transactions", tags=["marketplace"])
def get_transactions(
    session: Db, world: LiveWorld, limit: Limit = 50, before: Before = None,
    kind: Keyword = None, company_id: Id | None = None,
) -> TransactionPage:
    payer, payee, buyer, seller = aliased(Entity), aliased(Entity), aliased(Company), aliased(Company)
    query = (
        # An entity keeps its first name, so a company is shown under the name its CEO gave it later.
        select(
            Transaction, func.coalesce(buyer.name, payer.name), payer.kind, func.coalesce(seller.name, payee.name), payee.kind,
            Product.name,
        )
        .join(payer, payer.id == Transaction.payer_entity_id)
        .join(payee, payee.id == Transaction.payee_entity_id)
        .outerjoin(buyer, buyer.entity_id == payer.id)
        .outerjoin(seller, seller.entity_id == payee.id)
        .outerjoin(Product, Product.id == Transaction.product_id)
        .where(Transaction.world_id == world.id)
        .order_by(Transaction.id.desc())
        .limit(limit + 1)
    )
    if before:
        query = query.where(Transaction.id < before)
    if kind:
        query = query.where(Transaction.kind == kind)
    if company_id:
        entity = company_of(session, world, company_id).entity_id
        query = query.where(or_(Transaction.payer_entity_id == entity, Transaction.payee_entity_id == entity))
    rows = session.execute(query).all()
    items = [
        TransactionOut(
            id=t.id, entry_id=t.entry_id, tick=t.tick, day=t.day, kind=t.kind, payer=a, payer_kind=ak, payee=b,
            payee_kind=bk, amount=t.amount, quantity=t.quantity, product=product,
        )
        for t, a, ak, b, bk, product in rows[:limit]
    ]
    return TransactionPage(items=items, next_before=items[-1].id if len(rows) > limit else None)
