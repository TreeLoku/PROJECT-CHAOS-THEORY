"""The offline strategist: plays any CEO without a model, deterministically.

It sees only the brief (the company report, the persona, its memory and recent decisions), like the Claude provider.
The same brief always gives the same decision. Database ids never influence a choice, only names do, so two
databases with the same seed play the same game.

Each `_plan_*` method looks at one responsibility and proposes actions with a priority. `decide` keeps the most
important ones. Money is earmarked in a wallet as actions are proposed, so a plan never spends the same credit twice.
Estimates here are the CEO's guesswork; only the engine decides what really happens.
"""

import hashlib
import math
import random
import re
from collections.abc import Iterable, Mapping
from dataclasses import dataclass
from typing import Any

from ..rng import rng_for
from .brief import Brief, PastAction, euros
from .characters import character_of
from .minds import ENEMY, FRIEND, Mind, adapt
from .schemas import MAX_ACTIONS
from .styles import NEW_MARKETS, PRODUCT_NAMES, TIER_WORDS, style_of

# What a CEO knows about the tiers: list price, labour and materials against the standard version.
TIER_PRICE = {"economy": 0.80, "standard": 1.0, "premium": 1.32}
TIER_LABOUR = {"economy": 0.80, "standard": 1.0, "premium": 1.30}
TIER_MATERIAL = {"economy": 0.80, "standard": 1.0, "premium": 1.35}
SHIFT = 8  # hours
VISIT_MEMORY = 6  # days that what a CEO saw or heard on a visit still counts
SERVES = {  # what a CEO can truthfully say brings the goal closer
    "reserve": ("dismiss", "end_lease", "discontinue_product"), "debt_free": ("repay_loan",), "known": ("launch_marketing",),
    "grow": ("launch_marketing", "hire", "create_product", "set_production"), "outdo": ("launch_marketing", "invest_research", "create_product"),
    "craft": ("invest_research",), "ally": ("propose_partnership", "visit_business"), "expand": ("expand_region",),
    "pioneer": ("create_product", "open_market"), "takeover": ("propose_acquisition",),
}
HOUSEHOLD_SPENDING = 28_000.0  # rough daily spending in all categories, used until real sales are published


def num(value: Any, default: float = 0.0) -> float:
    try:
        result = float(value)
    except (TypeError, ValueError):
        return default
    return result if math.isfinite(result) else default


def payable(value: float) -> str:
    return f"{max(value, 0.01):.2f}"


def stable(text: str, modulo: int) -> int:
    """A number that depends only on the text, to spread CEOs over the calendar."""
    return int.from_bytes(hashlib.sha256(text.encode()).digest()[:4], "big") % modulo


@dataclass(frozen=True, slots=True)
class Sighting:
    """What this CEO saw of a rival's product on a visit to the shop."""

    price: float
    quality: float
    stock: int
    sold: int


class Strategist:
    def __init__(self, brief: Brief):
        self.brief, self.day, self.who = brief, brief.day, brief.persona
        self.character = character_of(self.who)
        self.mind = Mind.model_validate(brief.mind) if brief.mind else Mind()
        self.goal = self.mind.goal
        self.style = adapt(style_of(self.who), self.character, self.mind) if brief.mind else style_of(self.who)
        self.rng = rng_for(brief.seed, "strategist", brief.day, self.who.name)
        r = brief.report
        self.company, self.finance = r["company"], r["finance"]
        self.products = sorted(r.get("products", []), key=lambda p: p["name"])
        self.ops, self.public, self.costs = r.get("operations", {}), r["public"], r.get("costs", {})
        self.economy = self.public["economy"]
        self.markets = {m["key"]: m for m in self.public["markets"]}
        self.regions = {x["key"]: x for x in self.public["regions"]}
        self.rivals = sorted(self.public.get("competitors", []), key=lambda c: c["name"])
        self.level = num(self.economy.get("price_level"), 1.0)
        self.tax = 1 + num(self.economy.get("sales_tax_rate"), 0.08)

        self.history = self.finance.get("history", [])
        self.week = self.history[-7:]
        self.profit = self._average("net_profit")
        self.revenue = self._average("revenue")
        self.fixed = max(num(self.finance.get("daily_fixed_costs")), 25.0)
        self.overdue = num(self.finance.get("unpaid_obligations"))
        self.dues = self.overdue + num(self.finance.get("tax_due"))
        self.cash = num(self.finance.get("cash"))
        self.reserve = self.style.reserve_days * self.fixed + self.dues
        self.wallet = self.cash - self.reserve
        self.hours = num(self.ops.get("labour_hours_available"), SHIFT)
        self.staff = {s["role"]: s for s in self.ops.get("staff", [])}
        self.targets = {p["id"]: int(p.get("production_target", 0)) for p in self.products}
        self.plans: list[tuple[float, int, dict[str, Any], str, str]] = []
        self.whim = ""  # said out loud when today holds something nobody planned

    # --- helpers ---------------------------------------------------------------------------------------------

    def _average(self, key: str) -> float:
        return sum(num(d.get(key)) for d in self.week) / len(self.week) if self.week else 0.0

    def add(self, priority: float, kind: str, why: str, topic: str, /, **fields: Any) -> None:
        self.plans.append((priority, len(self.plans), {"type": kind, **fields}, why, topic))

    def spend(self, amount: float) -> bool:
        if amount > self.wallet:
            return False
        self.wallet -= amount
        return True

    def recent(self, kind: str, days: int, /, **match: Any) -> PastAction | None:
        """The latest action of this kind within `days`, whatever became of it."""
        for decision in reversed(self.brief.decisions):
            if decision.day < self.day - days:
                break
            for action in decision.actions:
                if action.type == kind and all(action.parameters.get(k) == v for k, v in match.items()):
                    return action
        return None

    def every(self, days: int, purpose: str, ahead: int = 0) -> bool:
        """Once every so many days. `ahead` answers for a day that is still to come."""
        return (self.day + ahead) % days == stable(self.who.name + purpose, days)

    def tendency(self, name: str) -> float:
        return self.who.tendency(name)

    def rivals_in(self, market: str) -> list[Mapping[str, Any]]:
        return [p for p in self.public.get("competitor_products", []) if p["market"] == market]

    def seen(self, rival_id: int, market: str, tier: str) -> Sighting | None:
        """The engine's own words about this product after the latest visit to that shop, if there was one this week."""
        visit = self.recent("visit_business", VISIT_MEMORY, company_id=rival_id, purpose="observe")
        if visit is None or visit.status != "executed":
            return None
        label = re.escape(f"{tier} {self.markets[market]['name'].lower()}")
        found = re.search(rf"{label}: €([\d.]+), quality (\d+), (\d+) in stock, (\d+) sold today", visit.detail)
        return Sighting(float(found[1]), float(found[2]), int(found[3]), int(found[4])) if found else None

    def feeling(self, company_id: int) -> float:
        return self.mind.toward(company_id)

    def aims_at(self, company_id: int, *kinds: str) -> bool:
        return self.goal is not None and self.goal.company_id == company_id and self.goal.kind in kinds

    def pursues(self, *kinds: str) -> bool:
        return self.goal is not None and self.goal.kind in kinds

    @property
    def healthy(self) -> bool:
        return self.company["status"] == "active" and not self.overdue and self.cash > self.reserve

    # --- estimates -------------------------------------------------------------------------------------------

    def fair_price(self, market: Mapping[str, Any], tier: str) -> float:
        return num(market["reference_price"]) * TIER_PRICE[tier]  # published at today's price level

    def floor_price(self, market: Mapping[str, Any], tier: str) -> float:
        """Below this a unit does not pay for its materials and the hours that go into it."""
        hourly = num(self.economy.get("average_salary"), 80.0) / SHIFT
        cost = self.material_cost(market) * TIER_MATERIAL[tier] + 0.75 * hourly * self.labour(market) * TIER_LABOUR[tier]
        return cost * self.tax * 1.03

    def material_cost(self, market: Mapping[str, Any]) -> float:
        return num(market.get("unit_material_cost"))

    def labour(self, market: Mapping[str, Any]) -> float:
        return max(num(market.get("labour_hours")), 0.05)

    def hourly_margin(self, market: Mapping[str, Any], tier: str, price: float | None = None) -> float:
        price = price if price is not None else self.fair_price(market, tier) * self.style.price
        return (price / self.tax - self.material_cost(market) * TIER_MATERIAL[tier]) / (self.labour(market) * TIER_LABOUR[tier])

    def market_spending(self, market: Mapping[str, Any]) -> float:
        actual = num(market.get("company_revenue_yesterday")) + num(market.get("incumbent_revenue_yesterday"))
        return actual or HOUSEHOLD_SPENDING * num(market["budget_weight"]) * num(market.get("demand_index"), 1.0)

    def reach(self) -> float:
        """Share of the population in the regions this company sells in."""
        return sum(num(self.regions[k]["population_share"]) for k in self.company.get("regions", []) if k in self.regions) or 0.2

    def expected_sales(self, p: Mapping[str, Any]) -> float:
        """Units a day this product could sell, from its own record."""
        age = max(self.day - int(p.get("launched_day", self.day)), 1)
        week = num(p.get("sold_last_7_days")) / min(age, 7)
        yesterday = num(p.get("sold_yesterday")) + 0.6 * num(p.get("unmet_demand_yesterday"))
        return 0.5 * week + 0.5 * yesterday

    # --- founding --------------------------------------------------------------------------------------------

    def rank_markets(self) -> list[tuple[float, str]]:
        """Every market with this CEO's opinion of it, best first."""
        s = self.style
        margins = {k: self.hourly_margin(m, s.tiers[0]) for k, m in self.markets.items()}
        best_margin = max(max(margins.values()), 1.0)
        best_size = max(self.market_spending(m) for m in self.markets.values()) or 1.0
        scores = []
        for key, m in self.markets.items():
            size = math.sqrt(self.market_spending(m) / best_size)
            opened = int(m.get("opened_day", 0) or 0) > 0
            # Before anyone has opened, the biggest markets are where rivals are likely to go.
            crowd = len({p["company_name"] for p in self.rivals_in(key)}) / 4 if self.public.get("competitor_products") else 0.9 * size
            unit_cost = self.material_cost(m) * TIER_MATERIAL[s.tiers[0]]
            lumpy = unit_cost / max(self.cash, 1000.0) * 20 * (1.3 - self.who.risk_tolerance / 100)
            score = (
                s.size * size + s.margin * margins[key] / best_margin + s.crowd * min(crowd, 1.5)
                + s.heat * (num(m.get("demand_index"), 1.0) - 1) + s.novelty * (0.6 * (1 - size) + (0.5 if opened else 0.0))
                + (0.3 if key in s.knows else 0.0) + 0.8 * self.who.market_experience(key) - lumpy
                + self.rng.gauss(0, 0.05 + 0.13 * self.who.risk_tolerance / 100)
            )
            scores.append((score, key))
        return sorted(scores, reverse=True)

    def _plan_founding(self) -> None:
        market = self.rank_markets()[0][1]
        frugal = self.who.financial_discipline / 100
        # Eleven others are looking for a studio on the same day: where few are free, one may come too late.
        studios = {v["region"]: int(v["count"]) for v in self.public.get("vacant_properties", []) if v["kind"] == "studio"}
        region = max(
            [x for k, x in self.regions.items() if studios.get(k)] or list(self.regions.values()),
            key=lambda x: num(x["population_share"]) * num(x["income_index"]) ** (1.5 if "premium" in self.style.tiers else 0.5)
            / num(x["rent_index"], 1.0) ** (0.2 + 0.6 * frugal) * min(1.0, 0.25 + studios.get(x["key"], 0) / 12) * self.rng.uniform(0.75, 1.25),
        )
        taken = {c["name"] for c in self.rivals}
        names = [n for n in self.style.brands if n not in taken] or [f"{self.who.name} & Company"]
        label = self.markets[market]["name"].lower()
        self.add(
            100, "establish_company", f"{region['city']} is the right place to start and {label} the right market to start in.",
            "found_company", name=self.rng.choice(names), mission=f"{self.who.ambition} {self.style.voice}".strip(),
            home_region=region["key"], focus_market=market,
        )
        self.company = {**self.company, "home_region": region["key"], "regions": [region["key"]], "focus_market": market}
        self._launch(market, 99)
        budget = 150 + 900 * self.style.marketing * (0.5 + self.tendency("marketing_intensity"))
        if self.spend(budget):
            self.add(80, "launch_marketing", "Nobody knows us yet, so we introduce ourselves.", "growth",
                     amount=payable(budget), message=self._slogan(market))

    # --- products --------------------------------------------------------------------------------------------

    def _choose_tier(self, market: str) -> str:
        """The favourite tier, unless this CEO already sells it there or enjoys variety."""
        have = {p["tier"] for p in self.products if p["market"] == market}
        options = [t for t in self.style.tiers if t not in have] or list(self.style.tiers)
        quality = self.tendency("quality_focus")
        if len(options) > 1 and self.rng.random() < 0.15 + 0.3 * abs(quality - 0.5):
            return max(options, key=lambda t: TIER_PRICE[t]) if quality > 0.5 else min(options, key=lambda t: TIER_PRICE[t])
        return options[0]

    def _product_name(self, market: str, tier: str) -> str:
        used = {p["name"] for p in self.products} | {p["name"] for p in self.public.get("competitor_products", [])}
        nouns = PRODUCT_NAMES.get(market) or (self.markets[market]["name"],)
        names = [f"{w} {n}" for w in TIER_WORDS[tier] for n in nouns]
        free = [n for n in names if n not in used]
        return self.rng.choice(free) if free else f"{self.rng.choice(names)} {self.day}"

    def _slogan(self, market: str) -> str:
        label = self.markets[market]["name"].lower() if market in self.markets else "what we make"
        return self.rng.choice([f"{self.style.voice} Discover our {label}.", f"{label.capitalize()} worth talking about.",
                                f"Made in Novara: {label} you can count on."])

    def _launch(self, market: str, priority: float) -> bool:
        tier = self._choose_tier(market)
        m = self.markets[market]
        fee = num(self.costs.get("launch", {}).get(tier), {"economy": 300, "standard": 700, "premium": 1500}[tier])
        price = max(self.fair_price(m, tier) * self.list_price_factor(), self.floor_price(m, tier))
        hours = self.labour(m) * TIER_LABOUR[tier]
        demand = 0.13 * self.market_spending(m) * self.reach() / price
        spare = max(self.hours - self._hours_needed(), SHIFT * 0.5)
        units = max(1, round(min(demand, 1.2 * spare / hours)))
        materials = self.material_cost(m) * TIER_MATERIAL[tier]
        if materials:
            units = max(1, min(units, int(0.35 * max(self.wallet - fee, 0) / materials)))
        if not self.spend(fee + units * materials):
            return False
        label = m["name"].lower()
        self.add(
            priority, "create_product",
            f"A {tier} {label} product at {euros(price, 2)} should earn about {euros(self.hourly_margin(m, tier, price))} per hour of work.",
            "launch_product", name=self._product_name(market, tier), description=f"{tier.capitalize()} {label} from {self.who.name}.",
            market=market, tier=tier, target_price=payable(price), units_per_day=units,
        )
        return True

    def list_price_factor(self) -> float:
        """The habitual price position, moved by what experience taught about aggressive pricing."""
        return self.style.price * (1.06 - 0.12 * self.tendency("price_aggression"))

    def _hours_needed(self) -> float:
        return sum(self.targets.get(p["id"], 0) * num(p.get("labour_hours_per_unit"), 1.0) for p in self.products)

    def _plan_products(self) -> None:
        s = self.style
        failing = [p for p in self.products if self._is_failing(p)]
        newest = max((int(p.get("launched_day", 0)) for p in self.products), default=-99)
        gap = s.launch_gap * (1.4 - 0.8 * self.tendency("expansion_appetite"))
        growing = len(self.products) < s.max_products and self.day - newest >= gap and self.healthy
        settled = self.profit > 0 or s.launch_gap <= 9
        if not self.products or (failing and len(failing) == len(self.products)) or (growing and settled):
            present = {p["market"] for p in self.products}
            for _, key in self.rank_markets()[:3]:
                blocked = any(p["market"] == key for p in failing) or sum(p["market"] == key for p in self.products) >= 2
                if blocked or not self._launch(key, 95 if not self.products else 55):
                    continue
                if key not in present and self.products:
                    self.add(20, "set_strategy", f"We are moving into {self.markets[key]['name'].lower()}.", "strategy_change",
                             strategy=f"{self.who.business_strategy} Now also building a position in {self.markets[key]['name'].lower()}.",
                             goals=[self.who.ambition, f"Reach a real share of {self.markets[key]['name'].lower()}"], focus_market=key)
                break
        launching = any(a["type"] == "create_product" for _, _, a, _, _ in self.plans)
        for p in failing:
            if len(self.products) > 1 or launching:
                self.targets[p["id"]] = 0
                self.add(60, "discontinue_product", f"{p['name']} is not earning its place.", "efficiency", product_id=p["id"])
                break

    def _is_failing(self, p: Mapping[str, Any]) -> bool:
        age = self.day - int(p.get("launched_day", self.day))
        if age < self.style.patience:
            return False
        margin = num(p.get("revenue_last_7_days")) / 7 - num(p.get("sold_last_7_days")) / 7 * num(p.get("unit_material_cost"))
        return margin < 0.12 * self.fixed / max(len(self.products), 1) or (self.profit < 0 and margin < 0.3 * self.fixed)

    def _plan_pricing(self) -> None:
        s, aggression = self.style, self.tendency("price_aggression")
        for p in self.products:
            m = self.markets.get(p["market"])
            if not m or self.day - int(p.get("launched_day", 0)) < 2 or self.recent("set_price", 2, product_id=p["id"]):
                continue
            price, tier = num(p["price"]), p["tier"]
            floor = self.floor_price(m, tier)
            sold, unmet, stock = (num(p.get(k)) for k in ("sold_yesterday", "unmet_demand_yesterday", "stock"))
            made = num(p.get("produced_yesterday"))
            cover = stock / max(self.expected_sales(p), 0.3)
            fair = self.fair_price(m, tier)
            target, why = price, ""
            cheapest, match, reason = self._price_to_beat(p)
            if price < floor:
                target, why = floor, f"{p['name']} sells below what it costs to make."
            elif unmet > 0.2 * (sold + 1) and price < 1.45 * fair:
                target, why = price * (1.02 + 0.05 * (1 - aggression)), f"{p['name']} sells out, so it can carry a higher price."
            elif cheapest and 0.75 * price < cheapest < price:
                target, why = min(price, match), reason
            elif (cover > 3 and stock > 3) or (m.get("perishable") and made >= 4 and sold < 0.55 * made):
                target, why = price * (0.97 - 0.05 * aggression), f"{p['name']} is not moving fast enough at {euros(price, 2)}."
            elif price > 1.5 * fair or price < 0.72 * fair:
                target, why = (price + fair * s.price) / 2, f"{p['name']} has drifted away from the market."
            target = max(target, floor)
            if why and abs(target / price - 1) >= 0.01:
                self.add(50 + 20 * abs(target / price - 1), "set_price", why, "pricing", product_id=p["id"], price=payable(target))

    def _price_to_beat(self, p: Mapping[str, Any]) -> tuple[float | None, float, str]:
        """The lowest rival price for the same thing, our answer to it, and why. A visit to the shop can change the answer."""
        offers = []
        for x in self.rivals_in(p["market"]):
            feeling, id_ = self.feeling(x["company_id"]), x["company_id"]
            hostile = feeling <= ENEMY or self.aims_at(id_, "outdo", "takeover")
            if feeling >= FRIEND or not (self.style.undercut or hostile):
                continue  # nobody starts a price war with a friend, and most people not without a reason
            sight = self.seen(x["company_id"], p["market"], p["tier"]) if x["tier"] == p["tier"] else None
            if x["tier"] == p["tier"] and not (sight and not sight.stock):  # an empty shelf takes no customers away
                offers.append((num(x["price"]), x["company_name"], sight, hostile))
        if not offers:
            return None, 0.0, ""
        cheapest, _, sight, hostile = min(offers, key=lambda o: o[:2])
        label = self.markets[p["market"]]["name"].lower()
        if sight and num(p["quality"]) >= sight.quality + 10:
            return cheapest, cheapest * 1.04, f"I saw the {label} a rival sells for {euros(cheapest, 2)}. Ours is better, so we stay just above it."
        if hostile:
            return cheapest, cheapest * 0.97, f"Someone I want to beat sells {label} for {euros(cheapest, 2)}. Not for long: we go lower."
        return cheapest, cheapest * 0.98, f"A rival sells {label} for {euros(cheapest, 2)}. We go lower."

    def _plan_production(self) -> None:
        for p in self.products:
            m = self.markets.get(p["market"])
            if not m or (self.targets.get(p["id"]) == 0 and p.get("production_target")):
                continue  # being discontinued
            current = int(p.get("production_target", 0))
            if self.day - int(p.get("launched_day", 0)) < 2:
                continue
            sales = self.expected_sales(p)
            cover = num(p.get("stock")) / max(sales, 0.3)
            goal = sales * (1 + self.style.slack) + (0.5 if sales else 0.0)
            if not m.get("perishable") and cover > 2.5:
                goal = sales * 0.6
            goal = max(1, math.ceil(min(goal, current * 1.8 + 3)))
            self.targets[p["id"]] = goal
            if abs(goal - current) > max(1.0, 0.12 * current):
                word = "more" if goal > current else "less"
                self.add(48 + min(20.0, 10 * abs(goal / max(current, 1) - 1)), "set_production",
                         f"Customers want about {sales:.0f} {p['name']} a day, so we make {word}.", "efficiency",
                         product_id=p["id"], units_per_day=goal)

    # --- people and premises ---------------------------------------------------------------------------------

    def _plan_staff(self) -> None:
        production = int(self.staff.get("production", {}).get("count", 0))
        headcount = int(self.ops.get("headcount", 0))
        capacity = int(self.ops.get("headcount_capacity", 0))
        needed, available = self._hours_needed(), self.hours
        best = max((self._worth_per_hour(p) for p in self.products), default=0.0)
        labour = self.public.get("labour", {})
        salary = self._salary_offer(labour)
        deficit = needed - available
        if deficit > 0.35 * SHIFT and best * SHIFT * 0.8 > salary:
            appetite = 0.5 + self.tendency("expansion_appetite")
            count = min(math.ceil(deficit / SHIFT * min(appetite, 1.0)), 2 + round(6 * appetite))
            fee = num(self.costs.get("hiring_fee"))
            affordable = int(self.wallet / (salary * 7 + fee)) if self.wallet > 0 else 0
            count = min(count, affordable)
            if count > capacity - headcount:
                count = max(self._lease_for(headcount + count - capacity, count), min(count, capacity - headcount))
            if count > 0:
                self.wallet -= count * (salary * 7 + fee)
                self.add(65, "hire", f"We are short of {deficit:.0f} hours a day, and an hour of work earns about {euros(best)}.", "growth",
                         role="production", count=min(count, 25), daily_salary=payable(salary))
        elif production and available - needed > 1.25 * SHIFT and not self.recent("hire", 4):
            count = max(1, int((available - needed) / SHIFT * 0.6))
            self.add(58, "dismiss", f"{available - needed:.0f} paid hours a day have no work.", "efficiency",
                     role="production", count=min(count, production))
        elif self.style.salary > 1.08 and self.healthy and headcount and self.profit > 0.3 * self.fixed and self.every(21, "raise"):
            self.add(15, "adjust_salaries", "Good people should share in a good month.", "growth", percent=3.0)
        self._drop_spare_lease(headcount, capacity)

    def _salary_offer(self, labour: Mapping[str, Any]) -> float:
        """What it takes to hire today. With nobody looking for work, people have to be won from other employers."""
        average = num(self.economy.get("average_salary"), 85.0)
        if int(labour.get("unemployed") or 0) >= 10:
            return (num(labour.get("median_expectation")) or 0.9 * average) * self.style.salary
        failed = sum(a.type == "hire" and a.status == "failed" for d in self.brief.decisions[-4:] for a in d.actions)
        return average * (self.style.salary + 0.02 + 0.05 * failed)

    def _worth_per_hour(self, p: Mapping[str, Any]) -> float:
        return (num(p["price"]) / self.tax - num(p.get("unit_material_cost"))) / max(num(p.get("labour_hours_per_unit")), 0.05)

    def _lease_for(self, places: int, wanted: int) -> int:
        """Lease the smallest premises that fit. Returns how many people can then be hired."""
        home = self.company.get("home_region")
        offers = [v for v in self.public.get("vacant_properties", []) if v["region"] == home and v["kind"] != "outlet"]
        for v in sorted(offers, key=lambda v: num(v["lowest_rent"])):
            if int(v["capacity"]) >= places and self.spend(num(v["lowest_rent"]) * 8):
                self.add(66, "lease_property", f"The team no longer fits. A {v['kind']} gives us room for {v['capacity']} more.", "growth",
                         kind=v["kind"])
                return wanted
        return 0

    def _drop_spare_lease(self, headcount: int, capacity: int) -> None:
        leases = [x for x in self.ops.get("leases", []) if x["kind"] != "outlet"]
        if len(leases) < 2 or self.recent("lease_property", 6):
            return
        for lease in sorted(leases, key=lambda x: -num(x["daily_rent"])):
            if capacity - int(lease["capacity"]) >= headcount + 2:
                self.add(40, "end_lease", "We are paying rent for empty rooms.", "efficiency", property_id=lease["id"])
                return

    # --- growth ----------------------------------------------------------------------------------------------

    def _gross_profit(self) -> float:
        return sum(num(p.get("revenue_last_7_days")) - num(p.get("sold_last_7_days")) * num(p.get("unit_material_cost")) for p in self.products) / 7

    def _plan_marketing(self) -> None:
        awareness = num(self.company.get("awareness"))
        intensity = self.style.marketing * (0.4 + 1.2 * self.tendency("marketing_intensity"))
        goal = self.style.awareness_goal
        if not self.products or awareness >= goal or not self.every(2, "ads"):
            return
        budget = 0.35 * intensity * max(self._gross_profit(), 0) * 2
        if self.day - int(self.company.get("founded_day") or 0) < 25 or awareness < 0.4 * goal:
            budget = max(budget, 0.04 * intensity * max(self.wallet, 0))
        # Selling out already: advertising would only send people to an empty shelf.
        unmet = sum(num(p.get("unmet_demand_yesterday")) for p in self.products)
        sold = sum(num(p.get("sold_yesterday")) for p in self.products)
        if unmet > 0.5 * (sold + 1):
            budget *= 0.25
        if budget >= 25 and self.spend(budget):
            self.add(45, "launch_marketing", f"Only {awareness:.0f} in 100 people know us. We want {goal:.0f}.", "growth",
                     amount=payable(budget), message=self._slogan(self.company.get("focus_market") or ""))

    def _plan_research(self) -> None:
        intensity = self.style.research * (0.4 + 1.2 * self.tendency("quality_focus"))
        if not self.products or not self.every(3, "research"):
            return
        ceiling = 60 + 35 * intensity
        options = [p for p in self.products if num(p["quality"]) < ceiling and self.targets.get(p["id"], 1)]
        if not options:
            return
        product = max(options, key=lambda p: (num(p.get("revenue_last_7_days")) + 50) * (100 - num(p["quality"])))
        budget = max(0.3 * intensity * max(self._gross_profit(), 0) * 3, 0.035 * intensity * max(self.wallet, 0))
        why = f"{product['name']} can be better than {num(product['quality']):.0f} out of 100."
        best = max((s.quality for x in self.rivals_in(product["market"])
                    if (s := self.seen(x["company_id"], x["market"], x["tier"])) and x["tier"] == product["tier"]), default=0.0)
        if best >= num(product["quality"]) + 5:
            budget *= 1.25
            why = f"I saw a rival's shop: quality {best:.0f} there against {num(product['quality']):.0f} for {product['name']}."
        if budget >= 40 and self.spend(budget):
            self.add(38 + 10 * self.style.research, "invest_research", why, "growth", product_id=product["id"], amount=payable(budget))

    def _plan_expansion(self) -> None:
        here = set(self.company.get("regions", []))
        if not self.healthy or self.profit <= 0 or len(here) >= self.style.regions or self.recent("expand_region", 6):
            return
        fee = num(self.costs.get("outlet_fee"), 500)
        rent = {v["region"]: num(v["lowest_rent"]) for v in self.public.get("vacant_properties", []) if v["kind"] == "outlet"}
        options = [x for k, x in self.regions.items() if k not in here and k in rent]
        bold = 0.5 + self.tendency("expansion_appetite")
        if not options or self.wallet < (fee + 10 * self.fixed) / bold:
            return
        region = max(options, key=lambda x: num(x["population_share"]) * num(x["income_index"]) / max(rent[x["key"]], 1) ** 0.3)
        self.spend(fee + 7 * rent[region["key"]])
        self.add(56, "expand_region", f"We are profitable at home and {region['city']} cannot buy from us yet.", "growth", region=region["key"])

    def _plan_new_market(self) -> None:
        fee = num(self.costs.get("new_market_fee"), 2500)
        eager = self.style.novelty + self.who.innovation / 200
        cadence = 3 if self.pursues("pioneer") else 5
        mine = {p["market"] for p in self.products}
        pioneered = any(int(self.markets[k].get("opened_day", 0) or 0) > 0 for k in mine if k in self.markets)
        if eager < 0.8 or self.day < 18 or not self.healthy or self.wallet < 1.8 * fee or pioneered or not self.every(cadence, "pioneer"):
            return
        taken = {m["name"].lower() for m in self.markets.values()}
        ideas = [(k, n, d) for k in sorted(mine) for n, d in NEW_MARKETS.get(k, ()) if n.lower() not in taken]
        if ideas:
            self.spend(fee)
            parent, name, text = self.rng.choice(ideas)
            self.add(57, "open_market", f"Nobody in Novara offers {name.lower()} yet. We will be first.", "growth",
                     name=name, description=text, parent_market=parent)

    # --- procurement -----------------------------------------------------------------------------------------

    def _daily_materials(self) -> dict[str, float]:
        use: dict[str, float] = {}
        for p in self.products:
            m = self.markets.get(p["market"])
            for key, units in (m or {}).get("recipe", {}).items():
                use[key] = use.get(key, 0.0) + num(units) * TIER_MATERIAL[p["tier"]] * num(p.get("produced_yesterday"))
        return use

    def _plan_procurement(self) -> None:
        use = self._daily_materials()
        contracted = {c["resource"] for c in self.brief.report.get("contracts", [])}
        for key, volume in sorted(use.items(), key=lambda x: (-x[1], x[0])):
            if volume < 8 or key in contracted or self.style.contract < self.rng.random() * 0.8 or self.recent("negotiate_supplier", 5):
                continue
            offers = [s for s in self.public.get("suppliers", []) if s["resource"] == key]
            if offers:
                supplier = min(offers, key=lambda s: (num(s["unit_price"]), s["name"]))
                weight = min(1.0, 4 * volume / max(num(supplier.get("available_today")), 1))
                refusals = sum(a.type == "negotiate_supplier" and a.status == "failed" for d in self.brief.decisions for a in d.actions)
                ask = (3 + 6 * weight) * self.style.discount_ask / 10 * self.rng.uniform(0.75, 1.1) * 0.6**refusals
                self.add(42, "negotiate_supplier", f"We use {volume:.0f} units of {key} a day. That volume deserves a better price.", "deal",
                         supplier_id=supplier["id"], discount_pct=round(max(ask, 1.0), 1),
                         daily_volume=max(1, round(volume * 0.7)), term_days=30)
                break
        stock = {x["resource"]: num(x["quantity"]) for x in self.ops.get("materials", [])}
        for r in self.public.get("resources", []):
            price, base = num(r["price"]), num(r["base_price"]) * self.level
            volume = use.get(r["key"], 0.0)
            if volume >= 1 and price < 0.8 * base and stock.get(r["key"], 0) < 3 * volume and self.style.heat + self.style.contract > 0.8:
                quantity = round(volume * 6)
                if self.spend(quantity * price * 1.05):
                    self.add(35, "buy_materials", f"{r['name']} is cheap this week, so we stock up.", "efficiency",
                             resource=r["key"], quantity=quantity, max_unit_price=payable(price * 1.1))
                break

    # --- money -----------------------------------------------------------------------------------------------

    def _plan_crisis(self) -> bool:
        """Cash is running out. Returns True when survival comes before growth."""
        burn = -self.profit
        runway = (self.cash - self.dues) / burn if burn > 0 else 999.0
        if self.company["status"] != "distressed" and not (runway < 6 or self.cash < 2 * self.fixed or self.dues > self.cash):
            return False
        limit = num(self.finance.get("credit_limit"))
        headcount = int(self.ops.get("headcount", 0))
        # A business that nearly pays for itself deserves a bridge. A cautious founder cuts first.
        viable = self._gross_profit() > 0.6 * self.fixed
        if limit >= 200 and self.style.debt and (self.tendency("debt_appetite") > 0.35 or viable) and not self.recent("take_loan", 4):
            amount = min(limit * (0.4 + 0.5 * self.tendency("debt_appetite")), 15 * self.fixed + self.dues)
            self.add(90, "take_loan", f"{max(runway, 0):.0f} days of cash are left. A loan buys time to repair the business.", "crisis_response",
                     amount=payable(amount), term_days=45)
        for role in ("research", "sales", "operations", "production"):
            count = int(self.staff.get(role, {}).get("count", 0))
            if not count or (role == "production" and viable):
                continue
            leaving = count if role != "production" else max(1, math.ceil(count * 0.35))
            self.add(85, "dismiss", f"We cannot carry {headcount} salaries on this revenue.", "crisis_response", role=role, count=leaving)
            break
        return True

    def _plan_loans(self) -> None:
        loans = sorted(self.brief.report.get("loans", []), key=lambda x: -num(x["daily_rate"]))
        owed = sum(num(x["outstanding"]) for x in loans)
        if loans and self.healthy:
            comfort = 1.2 + 2.5 * self.tendency("debt_appetite")
            loan = loans[0]
            if self.wallet > comfort * num(loan["outstanding"]) and self.spend(num(loan["outstanding"])):
                self.add(37, "repay_loan", "We can afford to be free of this loan.", "finance", loan_id=loan["id"], amount=payable(num(loan["outstanding"])))
                return
        limit = num(self.finance.get("credit_limit"))
        appetite = self.style.debt * (0.4 + 1.2 * self.tendency("debt_appetite"))
        busy = self._hours_needed() > 1.1 * self.hours or self.profit > 0.5 * self.fixed
        if appetite > 0.3 and limit > 500 and self.products and busy and self.wallet < 12 * self.fixed and owed < 2500 * appetite \
                and self.profit > 0 and not self.recent("take_loan", 7):
            amount = min(limit, limit * appetite * 0.7)
            self.wallet += amount * 0.8
            self.add(68, "take_loan", "Demand is there. Borrowing gets us to it before the others.", "finance", amount=payable(amount), term_days=60)

    def _plan_dividend(self) -> None:
        rich = 2.2 * self.reserve + 9000
        if self.style.dividend and self.healthy and self.profit > 0 and self.cash > rich and self.every(20, "dividend"):
            amount = min(self.wallet, self.style.dividend * self.profit * 14)
            if amount >= 100 and self.spend(amount):
                self.add(30, "pay_dividend", "The reserve is full, so the owners are paid.", "finance", amount=payable(amount))

    # --- deals -----------------------------------------------------------------------------------------------

    def _plan_answers(self) -> None:
        received = sorted(self.brief.report.get("proposals_received", []), key=lambda p: (-num(p["amount"]), p["from_company_name"], p["kind"]))
        for p in received[:3]:
            accept, why = self._judge(p)
            self.add(88, "respond_proposal", why, "deal", proposal_id=p["id"], accept=accept,
                     message="We accept. Let us make it count." if accept else "Not on these terms.")

    def _judge(self, p: Mapping[str, Any]) -> tuple[bool, str]:
        trust, value, amount = num(p.get("trust"), 50), max(num(self.company["valuation"]), 1.0), num(p["amount"])
        sender, deal, feeling = p["from_company_name"], self.tendency("deal_appetite"), self.feeling(p["from_company_id"])
        if feeling <= ENEMY and self.healthy:
            return False, f"{sender} is the last company I want to do business with."
        if p["kind"] == "partnership":
            score = trust + 0.35 * feeling + 45 * self.style.partner + 20 * deal - 25 * self.who.competitiveness / 100 + self.rng.uniform(-8, 8)
            return score >= 58, f"A partnership with {sender} {'fits us' if score >= 58 else 'does not fit us now'}."
        if p["kind"] == "investment":
            stake = amount / (value + amount)
            limit = 0.08 + 0.3 * deal + feeling / 1000 + (0.25 if not self.healthy else 0.0) - 0.15 * self.style.dividend
            fine = stake <= limit and trust > 25
            return fine, f"{sender} offers {euros(amount)} for about {stake:.0%} of the company. {'We can use the capital' if fine else 'Too much of us for too little'}."
        # A founder sells a healthy company only for far more than it is worth on paper.
        premium = 2.5 + 1.5 * self.who.competitiveness / 100
        if self.company["status"] == "distressed" or self.cash < 2 * self.fixed:
            premium = 0.8
        elif self.profit < 0 and self.cash < -25 * self.profit:  # the money runs out within a month
            premium = 1.3
        fine = amount >= premium * value
        return fine, f"{sender} bids {euros(amount)} for a company worth {euros(value)}. {'That is a price to accept' if fine else 'We are not for sale at that price'}."

    def _plan_deals(self) -> None:
        if not self.healthy or not self.products or not self.rivals:
            return
        s, deal = self.style, self.tendency("deal_appetite")
        open_offers = {p["to_company_name"] for p in self.brief.report.get("proposals_sent", []) if p["status"] == "pending"}
        rebuffed = {p["to_company_name"] for p in self.brief.report.get("proposals_sent", []) if p["status"] == "rejected" and p["day"] > self.day - 15}
        # A rival that turned us down is left alone for a while.
        live = [c for c in self.rivals if c["status"] in ("active", "distressed") and c["name"] not in open_offers and c.get("markets")]
        mine = {p["market"] for p in self.products}
        if s.acquire * (0.5 + deal) > 0.3 and self.day > 25 and self.every(6 if self.pursues("takeover") else 20, "buyout"):
            targets = [c for c in live if num(c["valuation"]) > 0 and self.wallet > 2.2 * num(c["valuation"]) + 1500 and c["name"] not in rebuffed]
            if targets:
                weak = min(targets, key=lambda c: (not self.aims_at(c["id"], "takeover"), c["status"] != "distressed", not mine & set(c["markets"]), num(c["reputation"]), c["name"]))
                offer = num(weak["valuation"]) * ((0.8 if weak["status"] == "distressed" else 1.5) + 0.8 * deal)
                if self.spend(offer):
                    self.add(52, "propose_acquisition", f"{weak['name']} would be worth more as part of us.", "deal",
                             company_id=weak["id"], amount=payable(offer), message="Join us while the offer stands.")
                    return
        if s.invest * (0.5 + deal) > 0.3 and self.wallet > 2500 and self.every(5, "stake"):
            targets = [c for c in live if c["status"] == "active" and num(c["valuation"]) > 0 and c["name"] not in rebuffed]
            owned = {i["company_name"] for i in self.brief.report.get("investments", [])}
            targets = [c for c in targets if c["name"] not in owned] or targets
            if targets:
                best = max(targets, key=lambda c: (num(c["reputation"]) + 0.3 * num(c.get("trust"), 50) + 0.2 * self.feeling(c["id"]) - 15 * bool(mine & set(c["markets"])), c["name"]))
                amount = min(0.25 * self.wallet * (0.6 + deal), 0.2 * num(best["valuation"]))
                if amount >= 200 and self.spend(amount):
                    self.add(44, "propose_investment", f"{best['name']} has a good name and room to grow. We want a share of it.", "deal",
                             company_id=best["id"], amount=payable(amount), message="We believe in what you are building.")
                    return
        if self._courtship(live, open_offers | rebuffed):
            return
        if s.partner > 0.15 and self.every(self.courting_days, "ally") and self._room_for_partners():
            allies = {p["company_name"] for p in self.brief.report.get("partnerships", [])}
            options = [c for c in live if c["name"] not in allies | rebuffed and c["status"] == "active"]
            if options:
                ally = max(options, key=self._appeal)
                inputs = {k for m in mine if m in self.markets for k in self.markets[m]["recipe"]}
                theirs = {k for m in ally["markets"] if m in self.markets for k in self.markets[m]["recipe"]}
                self._propose_partnership(ally, "joint_procurement" if inputs & theirs else "co_marketing", 34 + 12 * s.partner,
                                          f"{ally['name']} and we can help each other without getting in each other's way.")

    def _propose_partnership(self, ally: Mapping[str, Any], kind: str, priority: float, why: str) -> None:
        self.add(priority, "propose_partnership", why, "deal", company_id=ally["id"], kind=kind, message="We would like to work together.")

    def _courtship(self, live: list[Mapping[str, Any]], not_now: set[str]) -> bool:
        """The goal is to work with one particular person: first a talk, then the offer."""
        if not self.goal or self.goal.kind != "ally":
            return False
        friend = next((c for c in live if c["id"] == self.goal.company_id and c["name"] not in not_now), None)
        met = self.recent("visit_business", VISIT_MEMORY, company_id=self.goal.company_id, purpose="network")
        if friend is None or not met or met.status != "executed" or self.recent("propose_partnership", 6, company_id=self.goal.company_id):
            return False
        self._propose_partnership(friend, "co_marketing", 47, f"I have been working towards this: {friend['name']} and we belong together.")
        return True

    @property
    def courting_days(self) -> int:
        """Days between two proposals to work together."""
        return 4 if self.style.partner > 0.7 else 13

    def _room_for_partners(self) -> bool:
        return len(self.brief.report.get("partnerships", [])) < 1 + round(3 * self.style.partner)

    def _appeal(self, c: Mapping[str, Any]) -> tuple[float, str]:
        """As a partner: trusted, no direct rival, and better still someone I just spoke to."""
        mine = {p["market"] for p in self.products}
        met = self.recent("visit_business", VISIT_MEMORY, company_id=c["id"], purpose="network")
        known = 15 if met and met.status == "executed" else 0
        return num(c.get("trust"), 50) + 0.4 * self.feeling(c["id"]) - 20 * bool(mine & set(c["markets"])) + known + self.rng.uniform(0, 12), c["name"]

    # --- out of the office -----------------------------------------------------------------------------------

    def _plan_visits(self) -> None:
        """Look at a rival before touching prices, and get to know a company before proposing anything to it."""
        if not self.products:
            return
        live = {c["id"]: c for c in self.rivals if c["status"] in ("active", "distressed") and c.get("markets")}
        self._plan_scouting(live)
        if self.mind.energy < 20:
            return
        wanted = self._someone_to_see(live)
        if wanted:
            host, why = wanted
            self.add(24, "visit_business", why, "networking", company_id=host["id"], purpose="network")
        elif self.style.partner >= 0.3 and self.healthy and self.every(self.courting_days, "ally", ahead=2):
            partners = {p["company_name"] for p in self.brief.report.get("partnerships", [])}
            # With room for a partner, court a new one. Otherwise keep the existing ones warm.
            options = [c for c in live.values() if (c["name"] in partners) != self._room_for_partners()
                       and not self.recent("visit_business", VISIT_MEMORY, company_id=c["id"], purpose="network")]
            if options:
                host = max(options, key=self._appeal)
                self.add(22, "visit_business", f"I want to know the people at {host['name']} before we talk business.", "networking",
                         company_id=host["id"], purpose="network")

    def _someone_to_see(self, live: Mapping[int, Mapping[str, Any]]) -> tuple[Mapping[str, Any], str] | None:
        """The person a goal depends on, or simply a friend when it gets lonely."""
        def not_lately(company_id: int) -> bool:
            return company_id in live and not self.recent("visit_business", VISIT_MEMORY, company_id=company_id, purpose="network")

        if self.goal and self.goal.kind == "ally" and self.goal.company_id and not_lately(self.goal.company_id):
            host = live[self.goal.company_id]
            return host, f"I want to work with {host['name']}, and that starts with a talk."
        if self.mind.needs.company < 30 and self.character.sociable >= 0.3:
            friends = [f for f in self.mind.feelings if f.feeling >= 20 and not_lately(f.company_id)]
            if friends:
                best = max(friends, key=lambda f: (f.feeling, f.ceo))
                return live[best.company_id], f"It has been too quiet. I am going to see {best.ceo}."
        return None

    def _plan_scouting(self, live: Mapping[int, Mapping[str, Any]]) -> None:
        unseen = [
            (x, p) for p in self.products for x in self.rivals_in(p["market"])
            if x["company_id"] in live and not self.recent("visit_business", VISIT_MEMORY, company_id=x["company_id"], purpose="observe")
        ]
        threats = [(x, p) for x, p in unseen if x["tier"] == p["tier"] and num(x["price"]) < num(p["price"])]
        alarmed = threats and self.style.scout >= 0.7 and not self.recent("visit_business", 2, purpose="observe")
        if not unseen or not (alarmed or self.every(round(4 + 16 * (1 - self.style.scout)), "scout")):
            return
        if threats:
            x, p = min(threats, key=lambda t: (self.feeling(t[0]["company_id"]) > ENEMY and not self.aims_at(t[0]["company_id"], "outdo", "takeover"), num(t[0]["price"]) / num(t[1]["price"]), t[0]["company_name"], t[0]["name"]))
            why = f"{x['company_name']} is cheaper than {p['name']}. I want to see what they really offer."
        else:
            x, p = max(unseen, key=lambda t: (num(t[0].get("rating")), t[0]["company_name"], t[0]["name"]))
            why = f"{x['company_name']} sells to the same customers as {p['name']}. I want to see it for myself."
        self.add(23, "visit_business", why, "scouting", company_id=x["company_id"], purpose="observe")

    def _plan_rethink(self) -> None:
        """After a bad stretch the CEO says out loud what has to change."""
        if len(self.week) < 6 or self.profit >= 0 or not self.every(12, "rethink"):
            return
        focus = max(self.products, key=lambda p: num(p.get("revenue_last_7_days")), default=None)
        if focus:
            label = self.markets.get(focus["market"], {}).get("name", focus["market"]).lower()
            self.add(25, "set_strategy", f"We lost {euros(-self.profit)} a day this week. {focus['name']} is where we rebuild.", "strategy_change",
                     strategy=f"Stop the losses first: concentrate on {label}, spend less and price for profit. Then return to the plan: {self.who.business_strategy}",
                     goals=["Return to a daily profit", self.who.ambition], focus_market=focus["market"])

    # --- on impulse ------------------------------------------------------------------------------------------

    def _plan_whim(self, crisis: bool) -> None:
        """Now and then someone does what nobody saw coming. More often when bored or stressed, and never with money that is not there."""
        rng = rng_for(self.brief.seed, "whim", self.day, self.who.name)
        m, c = self.mind, self.character
        if m.energy < 22 and not crisis and rng.random() < 0.5:
            self.plans = [p for p in self.plans if p[0] >= 80]  # what cannot wait: answers, a first product
            self.whim = "I am worn out. Whatever can wait, waits."
            return
        chance = 0.015 + 0.14 * c.impulse * (0.5 + (100 - m.needs.novelty) / 100 + (0.5 if m.stress >= 65 and c.coping in ("gamble", "fight") else 0))
        if (crisis and c.coping != "gamble") or not self.products or rng.random() > chance:
            return
        options = {"sale": self._whim_sale, "stunt": self._whim_stunt, "bonus": self._whim_bonus, "visit": self._whim_visit,
                   "offer": self._whim_offer, "wild_product": self._whim_product}
        for name in rng.sample(c.impulses, len(c.impulses)):
            if said := options[name](rng):
                self.whim = said
                return

    def _whim_sale(self, rng: random.Random) -> str:
        busy = {a.get("product_id") for _, _, a, _, _ in self.plans if a["type"] in ("set_price", "discontinue_product")}
        options = [p for p in self.products if p["id"] not in busy and p["market"] in self.markets and num(p.get("stock")) > 3]
        if not options:
            return ""
        p = rng.choice(options)
        price = max(num(p["price"]) * rng.uniform(0.78, 0.88), self.floor_price(self.markets[p["market"]], p["tier"]))
        if price >= 0.95 * num(p["price"]):
            return ""
        why = f"I felt like giving people a nice day: {p['name']} for {euros(price, 2)}."
        self.add(59, "set_price", why, "impulse", product_id=p["id"], price=payable(price))
        return why

    def _whim_stunt(self, rng: random.Random) -> str:
        budget = rng.uniform(0.04, 0.09) * max(self.wallet, 0)
        if budget < 60 or not self.spend(budget):
            return ""
        idea = rng.choice(["a brass band in front of the shop", "a treasure hunt through the whole city", "our logo in chalk on every square",
                           "free balloons for everybody", "a race between two of our delivery bikes"])
        why = f"I woke up with an idea and could not let it go: {idea}."
        self.add(59, "launch_marketing", why, "impulse", amount=payable(budget), message=f"Look outside today: {idea}!")
        return why

    def _whim_bonus(self, rng: random.Random) -> str:
        if not int(self.ops.get("headcount", 0)) or not self.healthy or self.profit <= 0.2 * self.fixed:
            return ""
        why = "I looked around the workshop and thought: these people deserve more."
        self.add(59, "adjust_salaries", why, "impulse", percent=round(rng.uniform(1, 2.5), 1))
        return why

    def _whim_visit(self, rng: random.Random) -> str:
        going = any(a["type"] == "visit_business" for _, _, a, _, _ in self.plans)
        options = [c for c in self.rivals if c["status"] in ("active", "distressed") and c.get("markets")]
        if going or not options:
            return ""
        host = rng.choice(options)
        purpose = "network" if self.feeling(host["id"]) > 0 else "observe"
        why = f"I was on my way to work and thought: why not look in at {host['name']}?"
        self.add(59, "visit_business", why, "impulse", company_id=host["id"], purpose=purpose)
        return why

    def _whim_offer(self, rng: random.Random) -> str:
        """Holding out a hand where nobody expects it."""
        taken = {p["company_name"] for p in self.brief.report.get("partnerships", [])} | {p["to_company_name"] for p in self.brief.report.get("proposals_sent", [])}
        options = [c for c in self.rivals if c["status"] == "active" and c.get("markets") and c["name"] not in taken]
        if not options or not self.healthy or any(a["type"] == "propose_partnership" for _, _, a, _, _ in self.plans):
            return ""
        other = min(options, key=lambda c: (self.feeling(c["id"]) + rng.uniform(0, 30), c["name"]))
        why = f"Nobody would expect it from me, so I am offering {other['name']} to work together."
        self._propose_partnership(other, "co_marketing", 59, why)
        self.plans[-1] = (*self.plans[-1][:4], "impulse")
        return why

    def _whim_product(self, rng: random.Random) -> str:
        if not self.healthy or len(self.products) > self.style.max_products or any(a["type"] == "create_product" for _, _, a, _, _ in self.plans):
            return ""
        mine = {p["market"] for p in self.products}
        options = sorted(set(self.markets) - mine)
        if not options or not self._launch(market := rng.choice(options), 59):
            return ""
        priority, position, action, _, _ = self.plans[-1]
        why = f"Everybody will say {self.markets[market]['name'].lower()} is not for us. That is exactly why I want it."
        self.plans[-1] = (priority, position, action, why, "impulse")
        return why

    # --- the decision ----------------------------------------------------------------------------------------

    def decide(self) -> dict[str, Any]:
        if not self.company["established"]:
            self._plan_founding()
        else:
            self._plan_answers()
            crisis = self._plan_crisis()
            self._plan_products()
            self._plan_pricing()
            self._plan_production()
            if not crisis:
                self._plan_loans()
                self._plan_staff()
                self._plan_expansion()
                self._plan_new_market()
                self._plan_procurement()
                self._plan_research()
                self._plan_marketing()
                self._plan_deals()
                self._plan_dividend()
                self._plan_visits()
            self._plan_rethink()
            if self.brief.mind:
                self._plan_whim(crisis)
        return self._compose()

    def _compose(self) -> dict[str, Any]:
        room = MAX_ACTIONS if self.mind.energy >= 25 else 4  # a tired person does what has to be done and goes home
        chosen = sorted(self.plans, key=lambda p: -p[0])[:room]
        if not chosen:
            why = self.whim or "Nothing in today's report calls for a change." if self.products else "We are waiting for a better moment to launch."
            return {"decision_type": "hold", "reasoning_summary": f"{why} {self.style.voice}".strip(), "actions": [],
                    "expected_outcome": "Another day on the same course.", "risk_assessment": "low"}
        reasons = [r for r in dict.fromkeys([self.whim, *(why for _, _, _, why, _ in chosen)]) if r][:3]
        if self.goal and any(a["type"] in SERVES.get(self.goal.kind, ()) for _, _, a, _, _ in chosen):
            reasons = [*reasons[:2], f"It brings me closer to my goal: {self.goal.label[:1].lower()}{self.goal.label[1:]}."]
        # The engine runs actions in the order given, so they go out in the order they were planned.
        actions = [action for _, _, action, _, _ in sorted(chosen, key=lambda p: p[1])]
        return {
            "decision_type": chosen[0][4], "reasoning_summary": " ".join(reasons)[:600], "actions": actions,
            "expected_outcome": self._outlook(chosen[0][4]), "risk_assessment": self._risk(a["type"] for a in actions),
        }

    def _outlook(self, topic: str) -> str:
        return {
            "found_company": "The first customers within days.",
            "launch_product": "A new source of revenue within a week.",
            "pricing": f"A better daily result than the current {euros(self.profit)}.",
            "growth": f"Daily revenue above the current {euros(self.revenue)}.",
            "efficiency": "The same sales at lower cost.",
            "finance": "A balance sheet that fits our plans.",
            "deal": "An agreement that makes both sides stronger.",
            "scouting": "A clearer picture of a rival before our next move.",
            "networking": "A little more trust, which makes a later agreement easier.",
            "impulse": "No idea. That is what makes it worth doing.",
            "strategy_change": "A clearer direction and fewer distractions.",
            "crisis_response": "Enough cash to keep trading.",
        }[topic]

    def _risk(self, kinds: Iterable[str]) -> str:
        weights = {"take_loan": 2, "propose_acquisition": 3, "open_market": 3, "establish_company": 2, "create_product": 1, "hire": 1,
                   "lease_property": 1, "expand_region": 2, "propose_investment": 1}
        total = sum(weights.get(k, 0) for k in kinds) + (2 if not self.healthy else 0)
        return "high" if total >= 5 else "medium" if total >= 2 else "low"
