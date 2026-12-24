"""Retention. Old journal lines move to `journal_lines_archive`; their totals stay behind as checkpoints, so every
balance can still be proven. Entries, transactions, statements and events are kept in place."""

from sqlalchemy import text
from sqlalchemy.orm import Session

from ..models import World


def archive_lines(session: Session, world_id: int, keep_days: int) -> int:
    world = session.get(World, world_id, with_for_update=True)
    if world is None:
        return 0
    cutoff = world.day - max(keep_days, 30)
    if cutoff < 0:
        return 0
    args = {"w": world_id, "cutoff": cutoff}
    session.execute(text("select set_config('chaos.archiving', 'on', true)"))
    session.execute(
        text(
            """
            insert into ledger_checkpoints (account_id, through_day, debit, credit)
            select l.account_id, :cutoff, sum(l.debit), sum(l.credit) from journal_lines l
            join entities e on e.id = l.entity_id and e.world_id = :w where l.day <= :cutoff group by l.account_id
            on conflict (account_id) do update set through_day = excluded.through_day,
                debit = ledger_checkpoints.debit + excluded.debit, credit = ledger_checkpoints.credit + excluded.credit
            """
        ),
        args,
    )
    moved = session.scalar(
        text(
            """
            with old as (
                delete from journal_lines l using entities e
                where e.id = l.entity_id and e.world_id = :w and l.day <= :cutoff returning l.*
            ), moved as (
                insert into journal_lines_archive (id, entry_id, account_id, entity_id, day, debit, credit)
                select id, entry_id, account_id, entity_id, day, debit, credit from old returning 1
            )
            select count(*) from moved
            """
        ),
        args,
    )
    session.execute(text("select set_config('chaos.archiving', 'off', true)"))
    return moved or 0
