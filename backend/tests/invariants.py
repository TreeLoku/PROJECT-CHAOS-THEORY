"""Things that must never be true, checked with plain SQL and independent of the engine's own code."""

from sqlalchemy import text


def impossible(session) -> list[str]:
    checks = {
        "negative cash": "select count(*) from bank_accounts where balance < 0",
        "negative stock": "select count(*) from inventory where quantity < 0 or total_cost < 0",
        "stock value without stock": "select count(*) from inventory where quantity = 0 and total_cost <> 0",
        "closed company still employs people": "select count(*) from employees e join companies c on c.id = e.company_id "
        "where c.status in ('bankrupt','acquired')",
        "employed by nobody": "select count(*) from employees where status = 'employed' and employer is null",
        "one person, two jobs": "select count(*) - count(distinct customer_id) from employees",
        "shares do not add up": "select count(*) from (select c.id from companies c join shareholders s on s.company_id = c.id "
        "where c.status in ('active','distressed') group by c.id having sum(s.shares) <> c.shares_outstanding) x",
        "sold more than was ever counted": "select count(*) from products p where units_sold <> "
        "(select coalesce(sum(quantity),0) from transactions t where t.product_id = p.id and t.kind = 'sale')",
        "ledger as a whole": "select case when sum(balance) = 0 then 0 else 1 end from ledger_accounts",
        "news without an event": "select count(*) from news_articles n where not exists "
        "(select 1 from news_article_events e where e.article_id = n.id)",
        "a decision left open without a meeting ahead": "select count(*) from decision_actions a where status = 'pending' and not exists "
        "(select 1 from visits v where v.decision_action_id = a.id and v.status in ('planned','under_way'))",
        "a visit that never ended": "select count(*) from visits v join worlds w on w.id = v.world_id "
        "where v.end_tick <= w.current_tick and (v.status in ('planned','under_way') or v.outcome is null)",
        "a CEO in two places": "select count(*) from (select id, company_id c, start_tick from visits union all select id, other_company_id, "
        "start_tick from visits where other_company_id is not null) a join (select id, company_id c, start_tick from visits union all "
        "select id, other_company_id, start_tick from visits where other_company_id is not null) b "
        "on a.c = b.c and a.id < b.id and abs(a.start_tick - b.start_tick) < 3",
        "a visit that claims a success the decision did not have": "select count(*) from visits v join decision_actions a "
        "on a.id = v.decision_action_id where v.status = 'completed' and v.kind in ('supplier','observe') "
        "and (a.status = 'executed') = (v.outcome like 'No result%')",
        "an offer without its meeting": "select count(*) from visits v where v.proposal_id is not null and not exists "
        "(select 1 from proposals p where p.id = v.proposal_id and v.company_id in (p.from_company_id, p.to_company_id))",
        "failed ticks": "select count(*) from simulation_ticks where status = 'failed'",
    }
    return [name for name, sql in checks.items() if session.scalar(text(sql))]
