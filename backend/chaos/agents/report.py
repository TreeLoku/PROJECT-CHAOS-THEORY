"""The private daily report a CEO receives. The type is the privacy boundary.

`own` holds confidential facts about the reader's company. Everything else is public in Novara, or reached the
company through a deal it is part of. Extra fields are refused, so a competitor's cash, costs or stock cannot
slip in: `PublicCompany` has nowhere to put them.
"""

from decimal import Decimal
from typing import Annotated

from pydantic import BaseModel, ConfigDict, Field


class Section(BaseModel):
    model_config = ConfigDict(extra="forbid")


# --- confidential: the reader's own company ------------------------------------------------------------------


class DayResult(Section):
    day: int
    revenue: Decimal
    net_profit: Decimal
    cash: Decimal
    units_sold: int
    market_share: float  # 0..1 of company sales in its markets


class Finances(Section):
    cash: Decimal
    inventory_value: Decimal
    total_assets: Decimal
    loans: Decimal
    payables: Decimal
    equity: Decimal
    valuation: Decimal
    credit_available: Decimal  # the largest new loan the bank would grant today
    loan_daily_rate: Decimal  # the rate the bank would charge on it
    daily_payroll: Decimal
    daily_rent: Decimal
    recent_days: list[DayResult] = []  # oldest first, at most 14


class OwnProduct(Section):
    id: int
    name: str
    market: str
    tier: str
    price: Decimal
    quality: float
    unit_cost: Decimal  # materials for one unit at today's prices
    daily_units: int  # production target
    produced_yesterday: int
    sold_yesterday: int
    unmet_demand: int  # units customers wanted yesterday and could not get
    stock: int
    rating: float
    launched_day: int


class Workforce(Section):
    headcount: int
    capacity: int  # people the leased premises can hold
    average_salary: Decimal
    average_skill: float
    hours_available: float  # productive hours per day
    hours_needed: float  # to meet every production target


class MaterialStock(Section):
    resource: str
    quantity: int


class Lease(Section):
    property_id: int
    kind: str
    region: str
    capacity: int
    daily_rent: Decimal


class LoanInfo(Section):
    id: int
    outstanding: Decimal
    daily_rate: Decimal
    days_left: int


class ContractInfo(Section):
    supplier_id: int
    resource: str
    discount_pct: float
    daily_volume: int
    end_day: int


class PartnershipInfo(Section):
    company_id: int
    kind: str
    end_day: int


class Holding(Section):
    company_id: int
    stake_pct: float
    book_value: Decimal


class ProposalInfo(Section):
    id: int
    kind: str  # partnership | investment | acquisition
    from_company_id: int
    amount: Decimal
    stake_pct: float | None = None
    partnership_kind: str | None = None
    duration_days: int | None = None
    message: str


class OwnCompany(Section):
    id: int
    name: str
    established: bool
    status: str
    mission: str
    strategy: str
    goals: list[str]
    home_region: str | None
    focus_market: str | None
    regions: list[str]
    reputation: float
    awareness: float
    satisfaction: float
    innovation: float
    days_in_arrears: int
    founder_stake_pct: float
    finances: Finances
    workforce: Workforce
    products: list[OwnProduct] = []
    materials: list[MaterialStock] = []
    leases: list[Lease] = []
    loans: list[LoanInfo] = []
    contracts: list[ContractInfo] = []
    partnerships: list[PartnershipInfo] = []
    holdings: list[Holding] = []
    proposals: list[ProposalInfo] = []  # offers waiting for this CEO's answer
    offers_made: list[int] = []  # companies that still have to answer an offer of ours


# --- public --------------------------------------------------------------------------------------------------


class PublicProduct(Section):
    name: str
    market: str
    tier: str
    price: Decimal
    rating: float


class PublicCompany(Section):
    id: int
    name: str
    ceo: str
    status: str
    established: bool
    focus_market: str | None
    regions: list[str]
    reputation: float
    valuation: Decimal
    market_share: float
    products: list[PublicProduct] = []
    trust: float = 50.0  # how much the two companies trust each other, known to both


class MarketInfo(Section):
    key: str
    name: str
    average_price: Decimal
    units_sold: int
    company_revenue: Decimal
    incumbent_revenue: Decimal
    products_offered: int
    demand_index: float
    concentration: float
    budget_weight: float  # share of a household's spending
    elasticity: float
    quality_weight: float
    recipe: dict[str, int]  # resource key -> units per product
    labour_hours: float
    perishable: bool


class RegionInfo(Section):
    key: str
    name: str
    population_share: float
    income_index: float
    rent_index: float
    job_seekers: int
    typical_salary: Decimal  # what job seekers there expect per day


class SupplierInfo(Section):
    id: int
    name: str
    resource: str
    region: str
    unit_price: Decimal
    daily_capacity: int


class PropertyOffer(Section):
    kind: str
    region: str
    capacity: int
    available: int
    daily_rent: Decimal  # cheapest


class EventInfo(Section):
    day: int
    title: str
    description: str
    market: str | None = None
    region: str | None = None
    end_day: int | None = None


class World(Section):
    confidence: float
    price_level: float
    sales_tax_rate: Decimal
    corporate_tax_rate: Decimal
    population: int
    expansion_cost: Decimal  # one-off cost of entering a region
    new_market_cost: Decimal
    hours_per_employee: float


class CompanyReportContent(Section):
    """Stored in `company_reports.content`."""

    version: Annotated[int, Field(ge=1)] = 1
    day: int
    own: OwnCompany
    world: World
    markets: list[MarketInfo]
    regions: list[RegionInfo]
    suppliers: list[SupplierInfo]
    properties: list[PropertyOffer]
    competitors: list[PublicCompany]
    events: list[EventInfo] = []  # active world events and yesterday's public news
