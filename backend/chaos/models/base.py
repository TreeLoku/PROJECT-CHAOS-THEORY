from datetime import UTC, datetime
from decimal import Decimal
from typing import Annotated, Any

from sqlalchemy import BigInteger, DateTime, ForeignKey, MetaData, Numeric, String, Text
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import DeclarativeBase, mapped_column


def utcnow() -> datetime:
    return datetime.now(UTC)


pk = Annotated[int, mapped_column(BigInteger, primary_key=True, autoincrement=True)]
euro = Annotated[Decimal, mapped_column(Numeric(20, 2), default=Decimal("0.00"))]
short = Annotated[str, mapped_column(String(120))]
long = Annotated[str, mapped_column(Text, default="")]
ts = Annotated[datetime, mapped_column(DateTime(timezone=True), default=utcnow)]


class Base(DeclarativeBase):
    metadata = MetaData(
        naming_convention={
            "ix": "ix_%(column_0_N_label)s",
            "uq": "uq_%(table_name)s_%(column_0_N_name)s",
            "ck": "ck_%(table_name)s_%(constraint_name)s",
            "fk": "fk_%(table_name)s_%(column_0_name)s_%(referred_table_name)s",
            "pk": "pk_%(table_name)s",
        }
    )
    type_annotation_map = {dict[str, Any]: JSONB, list[Any]: JSONB, int: BigInteger}


def fk(target: str, *, index: bool = True, nullable: bool = False) -> Any:
    return mapped_column(BigInteger, ForeignKey(target), index=index, nullable=nullable)
