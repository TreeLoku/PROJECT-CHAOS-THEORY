"""The only code that moves money.

Rules enforced here, before anything reaches the database:
  * every entry balances (debits = credits) for each entity it touches, and therefore as a whole;
  * nobody spends cash they do not have;
  * a movement of cash always has a payer and a payee, so the money supply is constant after genesis;
  * entries carry a deterministic reference, so replaying an economic event cannot post it twice.
The database repeats the checks (constraints and triggers in the initial migration).
"""

from collections import defaultdict
from collections.abc import Iterable, Sequence
from dataclasses import dataclass
from decimal import Decimal

from sqlalchemy import insert, select, text
from sqlalchemy.orm import Session

from ..models import Entity, JournalEntry, LedgerAccount, Transaction, utcnow
from ..money import ZERO, money

ACCOUNT_TYPES = {
    "cash": "asset",
    "inventory": "asset",
    "investments": "asset",
    "loans_receivable": "asset",
    "goodwill": "asset",
    "wages_payable": "liability",
    "tax_payable": "liability",
    "tax_overdue": "liability",
    "accounts_payable": "liability",
    "loans_payable": "liability",
    "capital": "equity",
    "dividends_paid": "equity",
    "revenue": "income",
    "income": "income",
    "interest_income": "income",
    "tax_income": "income",
    "cost_of_goods": "expense",
    "consumption": "expense",
    "wages": "expense",
    "rent": "expense",
    "marketing": "expense",
    "research": "expense",
    "operations": "expense",
    "interest": "expense",
    "taxes": "expense",
    "transfers": "expense",
    "losses": "expense",
}


class LedgerError(Exception):
    pass


class InsufficientFunds(LedgerError):
    pass


@dataclass(slots=True, frozen=True)
class Line:
    """Positive amount = debit, negative = credit."""

    entity_id: int
    code: str
    amount: Decimal


@dataclass(slots=True, frozen=True)
class Movement:
    """A cash movement to record as a transaction row."""

    payer: int
    payee: int
    amount: Decimal
    kind: str
    product_id: int | None = None
    market_id: int | None = None
    region_id: int | None = None
    quantity: int | None = None


class Ledger:
    """Buffers postings for one tick; `flush()` writes them inside the caller's database transaction."""

    def __init__(self, session: Session, world_id: int, tick: int, day: int):
        self.session = session
        self.world_id, self.tick, self.day = world_id, tick, day
        self._accounts: dict[tuple[int, str], int] = {}
        self._balances: dict[tuple[int, str], Decimal] = {}
        self._dirty: set[tuple[int, str]] = set()
        self._entries: list[dict] = []
        self._lines: list[tuple[int, tuple[int, str], Decimal]] = []
        self._ids: list[int] = []
        self._movements: list[dict] = []
        self._sequence = 0
        rows = session.execute(
            select(LedgerAccount.id, LedgerAccount.entity_id, LedgerAccount.code, LedgerAccount.balance)
            .join(Entity, Entity.id == LedgerAccount.entity_id)
            .where(Entity.world_id == world_id)
        )
        for account_id, entity_id, code, balance in rows:
            self._accounts[entity_id, code] = account_id
            self._balances[entity_id, code] = balance

    def balance(self, entity_id: int, code: str) -> Decimal:
        """Debits minus credits: positive for assets and expenses, negative for liabilities and income."""
        return self._balances.get((entity_id, code), ZERO)

    def owed(self, entity_id: int, code: str) -> Decimal:
        return -self.balance(entity_id, code)

    def cash(self, entity_id: int) -> Decimal:
        return self.balance(entity_id, "cash")

    def balances(self, entity_id: int) -> dict[str, Decimal]:
        return {code: self.balance(entity_id, code) for code in ACCOUNT_TYPES}

    def equity(self, entity_id: int) -> Decimal:
        return sum((self.balance(entity_id, c) for c, t in ACCOUNT_TYPES.items() if t in ("asset", "liability")), ZERO)

    def tangible_equity(self, entity_id: int) -> Decimal:
        """Equity without stakes in other companies and goodwill, which two companies could otherwise pump up together."""
        return self.equity(entity_id) - self.balance(entity_id, "investments") - self.balance(entity_id, "goodwill")

    def money_supply(self) -> Decimal:
        return sum((b for (_, code), b in self._balances.items() if code == "cash"), ZERO)

    def post(
        self,
        kind: str,
        description: str,
        lines: Iterable[Line],
        movements: Sequence[Movement] = (),
        *,
        issue_money: bool = False,
    ) -> None:
        merged: dict[tuple[int, str], Decimal] = defaultdict(lambda: ZERO)
        for line in lines:
            if line.code not in ACCOUNT_TYPES:
                raise LedgerError(f"unknown account {line.code}")
            if line.amount != money(line.amount):
                raise LedgerError(f"{line.amount} is not a whole number of cents")
            merged[line.entity_id, line.code] += line.amount
        merged = {k: v for k, v in merged.items() if v}
        if not merged:
            return
        per_entity: dict[int, Decimal] = defaultdict(lambda: ZERO)
        for (entity_id, _), amount in merged.items():
            per_entity[entity_id] += amount
        if any(per_entity.values()):
            raise LedgerError(f"unbalanced entry {kind}: {dict(per_entity)}")

        cash_lines = {e: a for (e, code), a in merged.items() if code == "cash"}
        if not issue_money and sum(cash_lines.values(), ZERO) != 0:
            raise LedgerError(f"entry {kind} would create or destroy money")
        moved: dict[int, Decimal] = defaultdict(lambda: ZERO)
        for m in movements:
            if m.amount <= 0:
                raise LedgerError("movement must be positive")
            moved[m.payer] -= m.amount
            moved[m.payee] += m.amount
        if not issue_money and {e: a for e, a in moved.items() if a} != cash_lines:
            raise LedgerError(f"entry {kind}: movements do not explain the change in cash")
        for entity_id, amount in cash_lines.items():
            if self.cash(entity_id) + amount < 0:
                raise InsufficientFunds(f"entity {entity_id} has {self.cash(entity_id)}, needs {-amount}")

        entry_id = self._next_id()
        self._sequence += 1
        self._entries.append(
            {
                "id": entry_id, "world_id": self.world_id, "tick": self.tick, "day": self.day, "kind": kind,
                "description": description, "reference": f"{self.tick}:{self._sequence}:{kind}", "created_at": utcnow(),
            }
        )
        for key, amount in merged.items():
            self._balances[key] = self._balances.get(key, ZERO) + amount
            self._dirty.add(key)
            self._lines.append((entry_id, key, amount))
        for m in movements:
            self._movements.append(
                {
                    "world_id": self.world_id, "entry_id": entry_id, "tick": self.tick, "day": self.day,
                    "kind": m.kind, "payer_entity_id": m.payer, "payee_entity_id": m.payee, "amount": m.amount,
                    "product_id": m.product_id, "market_id": m.market_id, "region_id": m.region_id,
                    "quantity": m.quantity,
                }
            )

    def pay(self, payer: int, payee: int, amount: Decimal, debit: str, credit: str, kind: str, description: str) -> None:
        """Simple payment. `debit` is what the payer books it to, `credit` what the payee books it to."""
        if amount <= 0:
            return
        self.post(
            kind,
            description,
            [Line(payer, debit, amount), Line(payer, "cash", -amount), Line(payee, "cash", amount), Line(payee, credit, -amount)],
            [Movement(payer, payee, amount, kind)],
        )

    def _next_id(self) -> int:
        if not self._ids:
            self._ids = list(
                self.session.scalars(
                    text("select nextval(pg_get_serial_sequence('journal_entries','id')) from generate_series(1,64)")
                )
            )[::-1]
        return self._ids.pop()

    def mark(self) -> tuple[int, int, int, int, dict, set]:
        """A point to return to if the current action has to be undone."""
        return (
            len(self._entries), len(self._lines), len(self._movements), self._sequence, dict(self._balances), set(self._dirty),
        )

    def rollback(self, mark: tuple[int, int, int, int, dict, set]) -> None:
        entries, lines, movements, self._sequence, self._balances, self._dirty = mark
        del self._entries[entries:], self._lines[lines:], self._movements[movements:]

    def flush(self) -> None:
        if not self._entries:
            return
        s = self.session
        missing = sorted(k for k in self._dirty if k not in self._accounts)
        if missing:
            rows = s.execute(
                insert(LedgerAccount).returning(LedgerAccount.id, LedgerAccount.entity_id, LedgerAccount.code),
                [{"entity_id": e, "code": c, "type": ACCOUNT_TYPES[c], "balance": ZERO} for e, c in missing],
            )
            for account_id, entity_id, code in rows:
                self._accounts[entity_id, code] = account_id
        s.execute(insert(JournalEntry), self._entries)
        # One statement for all lines, so the statement-level balance trigger sees whole entries.
        s.execute(
            text(
                "insert into journal_lines (entry_id, account_id, entity_id, day, debit, credit) "
                "select e, a, n, :day, greatest(d, 0), greatest(-d, 0) from unnest("
                "cast(:entries as bigint[]), cast(:accounts as bigint[]), cast(:entities as bigint[]), "
                "cast(:amounts as numeric[])) as t(e, a, n, d)"
            ),
            {
                "day": self.day,
                "entries": [x[0] for x in self._lines],
                "accounts": [self._accounts[x[1]] for x in self._lines],
                "entities": [x[1][0] for x in self._lines],
                "amounts": [x[2] for x in self._lines],
            },
        )
        if self._movements:
            s.execute(insert(Transaction), self._movements)
        dirty = sorted(self._dirty)
        s.execute(
            text(
                "update ledger_accounts a set balance = v.b from unnest(cast(:ids as bigint[]), "
                "cast(:balances as numeric[])) as v(i, b) where a.id = v.i"
            ),
            {"ids": [self._accounts[k] for k in dirty], "balances": [self._balances[k] for k in dirty]},
        )
        cash = [k[0] for k in dirty if k[1] == "cash"]
        if cash:
            s.execute(
                text(
                    "insert into bank_accounts (entity_id, balance, opened_at) select i, b, now() from unnest("
                    "cast(:ids as bigint[]), cast(:balances as numeric[])) as v(i, b) "
                    "on conflict (entity_id) do update set balance = excluded.balance"
                ),
                {"ids": cash, "balances": [self._balances[e, "cash"] for e in cash]},
            )
        self._entries, self._lines, self._movements = [], [], []
        self._dirty.clear()


def reconcile(session: Session, world_id: int) -> list[str]:
    """Recompute every balance from the journal. Returns a list of discrepancies, empty when the books are right."""
    problems: list[str] = []
    w = {"w": world_id}
    for row in session.execute(
        text(
            """
            select a.id, a.entity_id, a.code, a.balance,
                   coalesce(l.net, 0) + coalesce(c.debit - c.credit, 0) as expected
            from ledger_accounts a
            join entities e on e.id = a.entity_id and e.world_id = :w
            left join (select account_id, sum(debit - credit) net from journal_lines group by account_id) l
                   on l.account_id = a.id
            left join ledger_checkpoints c on c.account_id = a.id
            where a.balance <> coalesce(l.net, 0) + coalesce(c.debit - c.credit, 0)
            """
        ),
        w,
    ):
        problems.append(f"account {row.id} ({row.entity_id}/{row.code}) holds {row.balance}, journal says {row.expected}")
    for row in session.execute(
        text(
            """
            select l.entry_id, l.entity_id, sum(l.debit) d, sum(l.credit) c
            from journal_lines l join journal_entries j on j.id = l.entry_id and j.world_id = :w
            group by l.entry_id, l.entity_id having sum(l.debit) <> sum(l.credit)
            """
        ),
        w,
    ):
        problems.append(f"entry {row.entry_id} does not balance for entity {row.entity_id}: {row.d} / {row.c}")
    for row in session.execute(
        text(
            """
            select b.entity_id, b.balance, a.balance as ledger from bank_accounts b
            join entities e on e.id = b.entity_id and e.world_id = :w
            join ledger_accounts a on a.entity_id = b.entity_id and a.code = 'cash'
            where a.balance <> b.balance
            """
        ),
        w,
    ):
        problems.append(f"bank account of {row.entity_id} holds {row.balance}, ledger says {row.ledger}")
    supply, cash = session.execute(
        text(
            "select w.money_supply, (select coalesce(sum(b.balance), 0) from bank_accounts b join entities e "
            "on e.id = b.entity_id where e.world_id = w.id) from worlds w where w.id = :w"
        ),
        w,
    ).one()
    if supply != cash:
        problems.append(f"money supply is {supply} but accounts hold {cash}")
    inventory = session.execute(
        text(
            """
            select c.id, coalesce(a.balance, 0) ledger, coalesce(i.v, 0) stock from companies c
            left join ledger_accounts a on a.entity_id = c.entity_id and a.code = 'inventory'
            left join (select company_id, sum(total_cost) v from inventory group by company_id) i on i.company_id = c.id
            where c.world_id = :w and coalesce(a.balance, 0) <> coalesce(i.v, 0)
            """
        ),
        w,
    )
    problems += [f"company {r.id} inventory is {r.stock} but ledger says {r.ledger}" for r in inventory]
    loans = session.execute(
        text(
            """
            select c.id, -coalesce(a.balance, 0) ledger, coalesce(l.v, 0) owed from companies c
            left join ledger_accounts a on a.entity_id = c.entity_id and a.code = 'loans_payable'
            left join (select company_id, sum(outstanding) v from loans where status = 'active' group by company_id) l
                   on l.company_id = c.id
            where c.world_id = :w and -coalesce(a.balance, 0) <> coalesce(l.v, 0)
            """
        ),
        w,
    )
    problems += [f"company {r.id} owes {r.owed} on loans but ledger says {r.ledger}" for r in loans]
    return problems

