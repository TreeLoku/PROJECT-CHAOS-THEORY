"""ledger guards and late foreign keys

Revision ID: 0002
Revises: 0001
"""

from alembic import op

revision = "0002"
down_revision = "0001"
branch_labels = None
depends_on = None

APPEND_ONLY = ("journal_entries", "journal_lines", "transactions", "audit_logs")


def upgrade() -> None:
    op.execute(
        """
        alter table companies drop constraint if exists fk_companies_focus_market_id_markets;
        alter table companies add constraint fk_companies_focus_market_id_markets
            foreign key (focus_market_id) references markets (id);

        create function chaos_append_only() returns trigger language plpgsql as $$
        begin
            if tg_op = 'DELETE' and tg_table_name = 'journal_lines'
               and current_setting('chaos.archiving', true) = 'on' then
                return old;
            end if;
            raise exception '% is append-only: post a compensating entry instead', tg_table_name;
        end $$;

        create function chaos_check_balance() returns trigger language plpgsql as $$
        declare bad bigint;
        begin
            select entry_id into bad from inserted group by entry_id, entity_id
            having sum(debit) <> sum(credit) limit 1;
            if bad is not null then
                raise exception 'journal entry % does not balance', bad;
            end if;
            return null;
        end $$;

        create trigger journal_lines_balance after insert on journal_lines
            referencing new table as inserted for each statement execute function chaos_check_balance();
        """
    )
    for table in APPEND_ONLY:
        op.execute(
            f"create trigger {table}_append_only before update or delete on {table} "
            "for each row execute function chaos_append_only()"
        )
        op.execute(
            f"create trigger {table}_no_truncate before truncate on {table} "
            "for each statement execute function chaos_append_only()"
        )


def downgrade() -> None:
    for table in APPEND_ONLY:
        op.execute(f"drop trigger {table}_append_only on {table}")
        op.execute(f"drop trigger {table}_no_truncate on {table}")
    op.execute(
        "drop trigger journal_lines_balance on journal_lines; drop function chaos_check_balance(); "
        "drop function chaos_append_only(); "
        "alter table companies drop constraint fk_companies_focus_market_id_markets"
    )
