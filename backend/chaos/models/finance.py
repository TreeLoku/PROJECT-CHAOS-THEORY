"""Double-entry ledger and everything denominated in euros."""

from decimal import Decimal

from sqlalchemy import CheckConstraint, ForeignKey, Index, Numeric, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column

from .base import Base, euro, fk, pk, short, ts


class BankAccount(Base):
    """An entity's cash. `balance` is a cache of the entity's cash ledger account, checked by reconciliation."""

    __tablename__ = "bank_accounts"
    __table_args__ = (CheckConstraint("balance >= 0", name="no_overdraft"),)
    id: Mapped[pk]
    entity_id: Mapped[int] = mapped_column(ForeignKey("entities.id"), unique=True)
    balance: Mapped[euro]
    opened_at: Mapped[ts]


class LedgerAccount(Base):
    __tablename__ = "ledger_accounts"
    __table_args__ = (
        UniqueConstraint("entity_id", "code"),
        CheckConstraint("type in ('asset','liability','equity','income','expense')", name="type"),
    )
    id: Mapped[pk]
    entity_id: Mapped[int] = fk("entities.id", index=False)
    code: Mapped[short]
    type: Mapped[short]
    balance: Mapped[euro]  # debits minus credits


class JournalEntry(Base):
    """Append-only: a database trigger rejects updates and deletes."""

    __tablename__ = "journal_entries"
    __table_args__ = (UniqueConstraint("world_id", "reference"), Index("ix_journal_entries_world_day", "world_id", "day"))
    id: Mapped[pk]
    world_id: Mapped[int] = fk("worlds.id", index=False)
    tick: Mapped[int]
    day: Mapped[int]
    kind: Mapped[short]
    description: Mapped[str]
    reference: Mapped[short]  # idempotency key: the same economic event can never be posted twice
    created_at: Mapped[ts]


class JournalLine(Base):
    __tablename__ = "journal_lines"
    __table_args__ = (
        CheckConstraint("debit >= 0 and credit >= 0 and (debit = 0) <> (credit = 0)", name="one_side"),
        Index("ix_journal_lines_entity_day", "entity_id", "day"),
    )
    id: Mapped[pk]
    entry_id: Mapped[int] = fk("journal_entries.id")
    account_id: Mapped[int] = fk("ledger_accounts.id")
    entity_id: Mapped[int] = fk("entities.id", index=False)
    day: Mapped[int]
    debit: Mapped[euro]
    credit: Mapped[euro]


class LedgerCheckpoint(Base):
    """Totals carried forward for lines moved to `journal_lines_archive`."""

    __tablename__ = "ledger_checkpoints"
    account_id: Mapped[int] = mapped_column(ForeignKey("ledger_accounts.id"), primary_key=True)
    through_day: Mapped[int]
    debit: Mapped[euro]
    credit: Mapped[euro]


class JournalLineArchive(Base):
    __tablename__ = "journal_lines_archive"
    id: Mapped[int] = mapped_column(primary_key=True, autoincrement=False)
    entry_id: Mapped[int]
    account_id: Mapped[int] = mapped_column(index=True)
    entity_id: Mapped[int]
    day: Mapped[int]
    debit: Mapped[euro]
    credit: Mapped[euro]


class Transaction(Base):
    """One movement of money between two entities, always backed by a journal entry."""

    __tablename__ = "transactions"
    __table_args__ = (
        CheckConstraint("amount > 0", name="positive"),
        Index("ix_transactions_world_day_kind", "world_id", "day", "kind"),
        Index("ix_transactions_payee_day", "payee_entity_id", "day"),
        Index("ix_transactions_payer_day", "payer_entity_id", "day"),
    )
    id: Mapped[pk]
    world_id: Mapped[int] = fk("worlds.id", index=False)
    entry_id: Mapped[int] = fk("journal_entries.id")
    tick: Mapped[int]
    day: Mapped[int]
    kind: Mapped[short]
    payer_entity_id: Mapped[int] = fk("entities.id", index=False)
    payee_entity_id: Mapped[int] = fk("entities.id", index=False)
    amount: Mapped[euro]
    product_id: Mapped[int | None] = fk("products.id", nullable=True)
    market_id: Mapped[int | None] = fk("markets.id", nullable=True, index=False)
    region_id: Mapped[int | None] = fk("regions.id", nullable=True, index=False)
    quantity: Mapped[int | None]


class CompanyFinance(Base):
    """Daily financial statement per company, derived from the ledger at day close."""

    __tablename__ = "company_finances"
    __table_args__ = (UniqueConstraint("company_id", "day"), Index("ix_company_finances_world_day", "world_id", "day"))
    id: Mapped[pk]
    world_id: Mapped[int] = fk("worlds.id", index=False)
    company_id: Mapped[int] = fk("companies.id", index=False)
    day: Mapped[int]
    revenue: Mapped[euro]
    cost_of_goods: Mapped[euro]
    wages: Mapped[euro]
    rent: Mapped[euro]
    marketing: Mapped[euro]
    research: Mapped[euro]
    other_expenses: Mapped[euro]
    interest: Mapped[euro]
    taxes: Mapped[euro]
    other_income: Mapped[euro]
    net_profit: Mapped[euro]
    cash: Mapped[euro]
    inventory_value: Mapped[euro]
    investments_value: Mapped[euro]
    other_assets: Mapped[euro]
    total_assets: Mapped[euro]
    loans: Mapped[euro]
    payables: Mapped[euro]
    total_liabilities: Mapped[euro]
    equity: Mapped[euro]
    valuation: Mapped[euro]
    units_sold: Mapped[int] = mapped_column(default=0)
    market_share: Mapped[float] = mapped_column(default=0.0)
    headcount: Mapped[int] = mapped_column(default=0)
    reputation: Mapped[float] = mapped_column(default=50.0)
    satisfaction: Mapped[float] = mapped_column(default=50.0)


class Loan(Base):
    __tablename__ = "loans"
    __table_args__ = (CheckConstraint("outstanding >= 0", name="outstanding"),)
    id: Mapped[pk]
    world_id: Mapped[int] = fk("worlds.id")
    company_id: Mapped[int] = fk("companies.id")
    principal: Mapped[euro]
    outstanding: Mapped[euro]
    daily_rate: Mapped[Decimal] = mapped_column(Numeric(8, 6))
    term_days: Mapped[int]
    start_day: Mapped[int]
    status: Mapped[short] = mapped_column(default="active")  # active | repaid | defaulted
    missed_payments: Mapped[int] = mapped_column(default=0)


class Shareholder(Base):
    __tablename__ = "shareholders"
    __table_args__ = (UniqueConstraint("company_id", "holder_entity_id"), CheckConstraint("shares >= 0", name="shares"))
    id: Mapped[pk]
    company_id: Mapped[int] = fk("companies.id", index=False)
    holder_entity_id: Mapped[int] = fk("entities.id")
    shares: Mapped[int]


class Investment(Base):
    __tablename__ = "investments"
    id: Mapped[pk]
    world_id: Mapped[int] = fk("worlds.id")
    investor_company_id: Mapped[int] = fk("companies.id")
    target_company_id: Mapped[int] = fk("companies.id")
    kind: Mapped[short]  # stake | acquisition
    day: Mapped[int]
    amount: Mapped[euro]
    shares: Mapped[int]
    book_value: Mapped[euro]  # falls to zero on write-off or sale
