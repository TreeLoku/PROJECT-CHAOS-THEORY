"""How each CEO runs a business when the offline strategist plays them.

A style is the CEO's habit; `Persona.learned` moves the parts of it that experience should change. A CEO without an
entry here gets `from_traits`, so new profiles work without touching this file.
"""

from dataclasses import dataclass
from typing import Any


@dataclass(frozen=True, slots=True)
class Style:
    # What to sell. Weights for scoring markets: size, margin, crowding by rivals (negative avoids them), momentum.
    size: float
    margin: float
    crowd: float
    heat: float
    novelty: float  # taste for small and newly opened markets
    tiers: tuple[str, ...]  # in order of preference
    price: float  # list price against a fair price for the tier
    undercut: bool  # follows rivals' prices down
    # How to run it
    reserve_days: float  # fixed costs kept in the bank
    marketing: float  # 0..1, share of gross profit and launch budget
    research: float  # 0..1
    awareness_goal: float
    salary: float  # offer against what job seekers expect
    slack: float  # production above expected sales
    max_products: int
    launch_gap: int  # days between launches
    patience: int  # days before giving up on a product
    regions: int  # how many regions the CEO wants to be in
    # Money and deals, 0..1
    debt: float
    dividend: float
    partner: float
    invest: float
    acquire: float
    contract: float
    discount_ask: float  # opening position with suppliers, percent
    scout: float  # 0..1, how often the CEO goes to look at a rival's shop
    knows: tuple[str, ...]  # markets the CEO's background makes familiar: a nudge, not a destiny
    brands: tuple[str, ...]
    voice: str


STYLES: dict[str, Style] = {
    "Aggressive growth strategist": Style(
        size=1.3, margin=0.3, crowd=0.1, heat=0.4, novelty=0.0, tiers=("standard", "economy"), price=0.96, undercut=False,
        reserve_days=3, marketing=0.9, research=0.15, awareness_goal=85, salary=1.12, slack=0.25, max_products=5,
        launch_gap=9, patience=16, regions=5, debt=0.8, dividend=0.0, partner=0.2, invest=0.1, acquire=0.5, contract=0.2,
        discount_ask=14, scout=0.75, knows=("food", "mobility"),
        brands=("Velocita", "Surge Union", "Frontline Goods", "Marcus & Go"),
        voice="Speed wins.",
    ),
    "Analytical long-term strategist": Style(
        size=0.6, margin=1.2, crowd=-0.7, heat=0.1, novelty=0.1, tiers=("standard", "premium"), price=1.03, undercut=False,
        reserve_days=9, marketing=0.4, research=0.6, awareness_goal=60, salary=1.05, slack=0.12, max_products=3,
        launch_gap=22, patience=30, regions=3, debt=0.25, dividend=0.2, partner=0.4, invest=0.2, acquire=0.1, contract=0.6,
        discount_ask=8, scout=0.5, knows=("electronics", "education"),
        brands=("Meridian Method", "Long Horizon", "Datum House", "Evenkeel"),
        voice="The numbers support this.",
    ),
    "Innovative entrepreneur": Style(
        size=0.3, margin=0.6, crowd=-0.5, heat=0.2, novelty=0.9, tiers=("premium", "standard"), price=1.08, undercut=False,
        reserve_days=5, marketing=0.45, research=1.0, awareness_goal=60, salary=1.1, slack=0.12, max_products=4,
        launch_gap=14, patience=24, regions=3, debt=0.45, dividend=0.0, partner=0.6, invest=0.1, acquire=0.0, contract=0.2,
        discount_ask=7, scout=0.25, knows=("electronics", "energy"),
        brands=("Lumenworks", "Oddly Good Labs", "Prototype Nine", "Halcyon Lab"),
        voice="The product should make the argument.",
    ),
    "Highly competitive businessman": Style(
        size=0.9, margin=0.4, crowd=0.8, heat=0.1, novelty=-0.2, tiers=("standard", "economy"), price=0.94, undercut=True,
        reserve_days=4, marketing=0.8, research=0.35, awareness_goal=80, salary=1.1, slack=0.2, max_products=4,
        launch_gap=12, patience=28, regions=4, debt=0.55, dividend=0.0, partner=0.0, invest=0.1, acquire=0.9, contract=0.4,
        discount_ask=18, scout=1.0, knows=("mobility", "energy"),
        brands=("Ironcrest", "Victor Prime", "Bulwark", "First Place Co"),
        voice="Second place is a warning.",
    ),
    "Financially conservative founder": Style(
        size=0.4, margin=0.9, crowd=-0.4, heat=-0.2, novelty=-0.3, tiers=("standard",), price=1.02, undercut=False,
        reserve_days=20, marketing=0.2, research=0.25, awareness_goal=45, salary=1.0, slack=0.05, max_products=2,
        launch_gap=35, patience=35, regions=2, debt=0.0, dividend=0.8, partner=0.3, invest=0.0, acquire=0.0, contract=0.5,
        discount_ask=6, scout=0.1, knows=("home", "fashion"),
        brands=("Hearthstone Provisions", "Prudent & Daughters", "Steadfast", "Oakledger"),
        voice="We spend what we have earned.",
    ),
    "Opportunistic entrepreneur": Style(
        size=0.4, margin=0.5, crowd=-0.1, heat=1.8, novelty=0.3, tiers=("economy", "standard"), price=1.0, undercut=False,
        reserve_days=5, marketing=0.55, research=0.1, awareness_goal=60, salary=1.03, slack=0.2, max_products=5,
        launch_gap=8, patience=11, regions=4, debt=0.5, dividend=0.1, partner=0.3, invest=0.3, acquire=0.2, contract=0.2,
        discount_ask=12, scout=0.6, knows=("entertainment", "food"),
        brands=("Dockside Trading", "Tidecatch", "Daniel's Moment", "Quickwater"),
        voice="The moment is now, not next week.",
    ),
    "Relationship-driven founder": Style(
        size=0.6, margin=0.6, crowd=-0.4, heat=0.0, novelty=0.1, tiers=("standard", "premium"), price=0.99, undercut=False,
        reserve_days=8, marketing=0.4, research=0.5, awareness_goal=65, salary=1.18, slack=0.18, max_products=3,
        launch_gap=20, patience=30, regions=4, debt=0.25, dividend=0.1, partner=1.0, invest=0.2, acquire=0.0, contract=0.5,
        discount_ask=5, scout=0.2, knows=("fashion", "home"),
        brands=("Common Thread", "Kindred Table", "Elena & Friends", "The Good Neighbour"),
        voice="Trust compounds.",
    ),
    "Price-focused competitor": Style(
        size=1.1, margin=0.2, crowd=0.0, heat=0.0, novelty=-0.3, tiers=("economy",), price=0.88, undercut=True,
        reserve_days=6, marketing=0.35, research=0.1, awareness_goal=60, salary=0.98, slack=0.2, max_products=3,
        launch_gap=18, patience=28, regions=4, debt=0.3, dividend=0.1, partner=0.4, invest=0.0, acquire=0.2, contract=1.0,
        discount_ask=20, scout=0.9, knows=("food", "home"),
        brands=("Pennywise Market", "Fairprice Hall", "Oliver's Counter", "Plain & Cheap"),
        voice="Most prices are an insult.",
    ),
    "Visionary investor": Style(
        size=0.5, margin=1.0, crowd=-0.3, heat=0.3, novelty=0.3, tiers=("premium", "standard"), price=1.07, undercut=False,
        reserve_days=7, marketing=0.5, research=0.4, awareness_goal=60, salary=1.06, slack=0.1, max_products=3,
        launch_gap=24, patience=26, regions=3, debt=0.35, dividend=0.2, partner=0.3, invest=1.0, acquire=0.5, contract=0.3,
        discount_ask=8, scout=0.45, knows=("fashion", "wellness"),
        brands=("Aurelian Holdings", "Vantage & Vale", "Farsight House", "Victoria Partners"),
        voice="Own the future in pieces.",
    ),
    "Strategic negotiator": Style(
        size=0.7, margin=0.8, crowd=-0.2, heat=0.2, novelty=0.0, tiers=("standard", "economy"), price=0.98, undercut=False,
        reserve_days=7, marketing=0.4, research=0.25, awareness_goal=60, salary=1.0, slack=0.12, max_products=3,
        launch_gap=20, patience=26, regions=3, debt=0.35, dividend=0.2, partner=0.8, invest=0.4, acquire=0.3, contract=1.0,
        discount_ask=16, scout=0.4, knows=("energy", "software"),
        brands=("Concord Supply", "Terms & Trade", "Middle Path", "Accord Works"),
        voice="Every price is an opening position.",
    ),
    "Experimental risk-taker": Style(
        size=0.1, margin=0.3, crowd=-0.3, heat=0.7, novelty=1.4, tiers=("premium", "economy", "standard"), price=1.04, undercut=False,
        reserve_days=2, marketing=1.0, research=0.45, awareness_goal=90, salary=1.08, slack=0.35, max_products=6,
        launch_gap=6, patience=9, regions=4, debt=1.0, dividend=0.0, partner=0.4, invest=0.2, acquire=0.3, contract=0.1,
        discount_ask=10, scout=0.3, knows=("entertainment", "education"),
        brands=("Wild Encore", "Glorious Mistake", "Charlotte's Gamble", "Confetti Machine"),
        voice="Let us see what happens.",
    ),
    "Operational efficiency specialist": Style(
        size=0.6, margin=1.1, crowd=-0.3, heat=0.0, novelty=-0.2, tiers=("standard", "economy"), price=0.97, undercut=False,
        reserve_days=9, marketing=0.35, research=0.35, awareness_goal=55, salary=1.02, slack=0.03, max_products=3,
        launch_gap=24, patience=24, regions=3, debt=0.2, dividend=0.3, partner=0.2, invest=0.0, acquire=0.2, contract=0.9,
        discount_ask=11, scout=0.35, knows=("home", "electronics"),
        brands=("Tolerance Works", "Leanline", "Exactly Enough", "Adrian Standard"),
        voice="Waste is a choice.",
    ),
}


def from_traits(p: Any) -> Style:
    risk, new, fight, thrift = (x / 100 for x in (p.risk_tolerance, p.innovation, p.competitiveness, p.financial_discipline))
    tiers = ("premium", "standard") if new > 0.7 else ("economy", "standard") if fight > 0.7 else ("standard",)
    return Style(
        size=0.3 + fight, margin=0.3 + thrift, crowd=fight - 0.6, heat=risk - 0.2, novelty=new - 0.4, tiers=tiers,
        price=1.08 - 0.16 * fight, undercut=fight > 0.75, reserve_days=2 + 16 * thrift, marketing=0.2 + 0.7 * risk, research=new,
        awareness_goal=40 + 45 * risk, salary=1.05, slack=0.05 + 0.25 * risk, max_products=2 + round(3 * risk),
        launch_gap=round(32 - 24 * risk), patience=round(12 + 20 * thrift), regions=2 + round(2 * risk), debt=risk * (1.2 - thrift),
        dividend=0.5 * thrift, partner=0.3, invest=0.2, acquire=max(0.0, fight - 0.5), contract=thrift, discount_ask=10, scout=fight, knows=(),
        brands=(f"{p.name} & Company", f"House of {p.name}"), voice="",
    )


def style_of(persona: Any) -> Style:
    """`persona` has the traits of a CEO: a Persona or a Ceo row."""
    return STYLES.get(persona.archetype) or from_traits(persona)


PRODUCT_NAMES: dict[str, tuple[str, ...]] = {
    "food": ("Harvest Box", "Dockside Broth", "Daily Loaf", "Field Supper", "Morning Jar"),
    "fashion": ("Harbour Coat", "Loomline Shirt", "Trail Boot", "Weekday Knit", "Lantern Dress"),
    "electronics": ("Pocket Console", "Clearview Screen", "Desk Companion", "Signal Radio", "Studio Buds"),
    "mobility": ("City Bike", "Glide Scooter", "Cargo Trike", "Hill Runner", "Commuter One"),
    "home": ("Low Table", "Reading Chair", "Stack Shelf", "Evening Lamp", "Guest Bed"),
    "wellness": ("Calm Balm", "Daily Tonic", "Stretch Kit", "Clear Skin Set", "Night Tea"),
    "entertainment": ("Mystery Night", "Puzzle League", "Rooftop Show", "Quiz Arena", "Story Hour"),
    "software": ("Tidy Planner", "Ledgerly", "Focus Timer", "Route Finder", "Shared Notes"),
    "education": ("Trade School Nights", "Speak Well", "Numbers Club", "Career Clinic", "Maker Class"),
    "energy": ("Sun Pack", "Home Cell", "Storm Battery", "Garden Solar", "Heat Saver"),
}
TIER_WORDS = {
    "economy": ("Basic", "Everyday", "Simple"), "standard": ("Classic", "Core", "Original"),
    "premium": ("Reserve", "Signature", "Atelier"),
}
NEW_MARKETS: dict[str, tuple[tuple[str, str], ...]] = {
    "food": (("Night kitchens", "Late meals delivered to shift workers."), ("Home fermenting", "Kits and cultures for making food at home.")),
    "fashion": (("Rental wardrobes", "Clothes for one evening instead of forever."), ("Workwear", "Durable clothing for skilled trades.")),
    "electronics": (("Repairable devices", "Electronics made to be opened and fixed."), ("Home robotics", "Small machines that take over chores.")),
    "mobility": (("Family cargo rides", "Vehicles for children and groceries."), ("Winter mobility", "Getting around in snow and wind.")),
    "home": (("Compact living", "Furniture for very small homes."), ("Garden rooms", "Small buildings for work or guests.")),
    "wellness": (("Sleep care", "Products and routines for better nights."), ("Active ageing", "Strength and balance for older people.")),
    "entertainment": (("Immersive theatre", "Stories the audience walks through."), ("Tabletop clubs", "Game evenings with a host.")),
    "software": (("Household assistants", "Software that runs the family calendar."), ("Creator tools", "Apps for people who make things.")),
    "education": (("Apprentice coaching", "Personal coaching in skilled trades."), ("Family learning", "Courses parents and children take together.")),
    "energy": (("Neighbourhood grids", "Shared storage for a whole street."), ("Portable power", "Energy packs for work outdoors.")),
}
