"""The real company names a world uses as a backdrop. Nothing may be invented about them."""

from sqlalchemy import select, union
from sqlalchemy.orm import Session

from ..models import Brand, Supplier


def real_names(session: Session, world_id: int) -> frozenset[str]:
    """Every established brand and supplier of this world."""
    return frozenset(
        session.scalars(
            union(select(Brand.name).where(Brand.world_id == world_id), select(Supplier.name).where(Supplier.world_id == world_id))
        )
    )
