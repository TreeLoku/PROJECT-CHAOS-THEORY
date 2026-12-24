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
        "failed ticks": "select count(*) from simulation_ticks where status = 'failed'",
    }
    return [name for name, sql in checks.items() if session.scalar(text(sql))]
