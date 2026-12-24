"""A company report in the layout of docs/INTERFACES.md, for tests that do not run the engine."""

import copy
from typing import Any

from chaos.agents.brief import Brief, Persona
from chaos.world import catalog
from chaos.world.genesis import initial_tendencies

MATERIAL = {key: float(price) for key, _, price in catalog.RESOURCES}


def persona(name: str, /, **changes: Any) -> Persona:
    profile = next(p for p in catalog.CEOS if p.name == name)
    return Persona(**{**profile._asdict(), "learned": initial_tendencies(profile), **changes})


def public() -> dict[str, Any]:
    return {
        "economy": {"price_level": 1.0, "confidence": 1.0, "base_interest_rate": "0.0006", "sales_tax_rate": "0.08",
                    "corporate_tax_rate": "0.20", "unemployment": 0.14, "average_salary": "88.00"},
        "markets": [
            {"key": k, "name": n, "description": d, "reference_price": price, "average_price": price, "units_sold_yesterday": 0,
             "company_revenue_yesterday": "0.00", "incumbent_revenue_yesterday": "0.00", "products_offered": 0, "demand_index": 1.0,
             "budget_weight": w, "recipe": recipe, "labour_hours": hours, "perishable": perishable, "opened_day": 0,
             "unit_material_cost": f"{sum(MATERIAL[r] * q for r, q in recipe.items()):.2f}"}
            for k, n, d, w, price, recipe, hours, _, _, perishable in catalog.MARKETS
        ],
        "competitors": [
            {"id": i, "name": f"{p.name}'s venture", "ceo": p.name, "status": "active", "valuation": "10000.00", "reputation": 50.0,
             "markets": [], "regions": [], "trust": 50.0}
            for i, p in enumerate(catalog.CEOS, 1)
        ],
        "competitor_products": [],
        "resources": [{"key": k, "name": n, "price": p, "base_price": p} for k, n, p in catalog.RESOURCES],
        "suppliers": [
            {"id": i, "name": n, "resource": r, "region": g, "unit_price": f"{MATERIAL[r] * f:.2f}", "available_today": c}
            for i, (n, r, g, f, c, _) in enumerate(catalog.SUPPLIERS, 1)
        ],
        "regions": [
            {"key": k, "name": n, "city": c, "description": d, "population_share": s, "income_index": i, "rent_index": r}
            for k, n, c, d, s, i, r in catalog.REGIONS
        ],
        "vacant_properties": [
            {"kind": kind, "region": r[0], "count": 3, "lowest_rent": rent, "capacity": capacity}
            for r in catalog.REGIONS for kind, (_, capacity, rent, _) in catalog.PROPERTY_KINDS.items()
        ],
        "labour": {"unemployed": 80, "median_expectation": "80.00"},
        "events": [], "headlines": [],
    }


def founding_report(day: int = 1) -> dict[str, Any]:
    return {
        "day": day,
        "company": {"id": 99, "name": "My venture", "established": False, "status": "active", "mission": "", "strategy": "", "goals": [],
                    "home_region": None, "focus_market": None, "regions": [], "reputation": 50.0, "awareness": 5.0, "satisfaction": 50.0,
                    "innovation": 0.0, "valuation": "10000.00", "days_in_arrears": 0},
        "finance": {"cash": "10000.00", "equity": "10000.00", "total_assets": "10000.00", "inventory_value": "0.00",
                    "loans_outstanding": "0.00", "unpaid_obligations": "0.00", "tax_due": "0.00", "credit_limit": "3000.00",
                    "loan_daily_rate": "0.0010", "daily_fixed_costs": "0.00", "runway_days": None, "history": []},
        "products": [],
        "operations": {"labour_hours_available": 8.0, "labour_hours_needed": 0.0, "headcount": 0, "headcount_capacity": 0, "staff": [],
                       "materials": [], "leases": []},
        "loans": [], "investments": [], "contracts": [], "partnerships": [], "proposals_received": [], "proposals_sent": [],
        "public": public(),
        "costs": {"launch": {"economy": "300.00", "standard": "700.00", "premium": "1500.00"}, "outlet_fee": "500.00",
                  "hiring_fee": "60.00", "new_market_fee": "2500.00"},
    }


def product(**changes: Any) -> dict[str, Any]:
    return {
        "id": 7, "name": "Classic Daily Loaf", "market": "food", "tier": "standard", "price": "14.00", "quality": 52.0, "rating": 3.4,
        "rating_count": 40, "stock": 10, "production_target": 20, "produced_yesterday": 20, "sold_yesterday": 18,
        "unmet_demand_yesterday": 0, "sold_last_7_days": 126, "revenue_last_7_days": "1633.00", "unit_material_cost": "4.00",
        "labour_hours_per_unit": 0.28, "launched_day": 2, **changes,
    }


def running_report(day: int = 20, *, cash: str = "12000.00", profit: float = 90.0, fixed: str = "150.00", products: list | None = None) -> dict[str, Any]:
    """A small, healthy food company."""
    r = founding_report(day)
    r["company"].update(established=True, home_region="solhaven", focus_market="food", regions=["solhaven"], awareness=30.0, name="Test Foods")
    r["finance"].update(
        cash=cash, daily_fixed_costs=fixed,
        history=[
            {"day": day - n, "revenue": "233.00", "cost_of_goods": "72.00", "wages": "0.00", "rent": "36.00", "marketing": "0.00",
             "research": "0.00", "interest": "0.00", "taxes": "0.00", "net_profit": f"{profit:.2f}", "cash": cash, "units_sold": 18, "market_share": 0.1}
            for n in range(8, 0, -1)
        ],
    )
    r["products"] = copy.deepcopy(products) if products is not None else [product()]
    r["operations"].update(labour_hours_available=16.0, labour_hours_needed=5.6, headcount=1, headcount_capacity=5,
                           staff=[{"role": "production", "count": 1, "average_salary": "80.00"}],
                           leases=[{"id": 3, "kind": "studio", "region": "solhaven", "capacity": 5, "daily_rent": "36.00"}])
    return r


def brief(name: str, report: dict[str, Any], *, seed: int = 7, **changes: Any) -> Brief:
    return Brief(seed=seed, day=report["day"], persona=changes.pop("persona", None) or persona(name), report=report, **changes)
