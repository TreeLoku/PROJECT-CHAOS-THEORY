"""Shapes returned by the API. Money is serialised as a decimal string, never as a float."""

from datetime import datetime
from decimal import Decimal
from typing import Annotated, Any, Literal

from pydantic import BaseModel, BeforeValidator, ConfigDict, Field

from ..agents.minds import Mind


def error_type(value: str | None) -> str | None:
    """Stored errors read "Type: message". The message can hold SQL, values or a provider's reply, so it stays in the log."""
    return value.partition(":")[0].strip()[:80] if value else None


ErrorType = Annotated[str | None, BeforeValidator(error_type), Field(description="Kind of error; details are in the server log")]


MIND = "How the CEO feels, what they are after and their private day, worked out by rules every night. Null before the first night"


class Out(BaseModel):
    model_config = ConfigDict(from_attributes=True)


# --- references ---------------------------------------------------------------------------------------------


class Ref(Out):
    id: int
    name: str


class MarketRef(Ref):
    key: str


class RegionRef(Ref):
    key: str
    city: str


class CompanyRef(Ref):
    status: str


class CeoRef(Ref):
    archetype: str


# --- world and simulation -----------------------------------------------------------------------------------


class WorldStatus(Out):
    id: int
    name: str
    status: Literal["running", "paused", "halted", "archived"]
    current_tick: int = Field(description="Last completed virtual hour. -1 means the simulation has not started.")
    day: int = Field(description="Virtual day, counted from 1")
    hour: int
    speed: float = Field(description="Virtual hours per real minute")
    next_tick_at: datetime | None
    step_requests: int = Field(description="Single steps queued but not yet executed")
    last_error: str | None
    worker_heartbeat: datetime | None
    worker_alive: bool = Field(description="The worker reported within the last 30 seconds")
    last_closed_day: int | None = Field(description="Latest day with a complete set of daily statistics")


class TickOut(Out):
    tick: int
    day: int
    hour: int
    status: str
    attempts: int
    duration_ms: int | None
    error: ErrorType
    started_at: datetime
    finished_at: datetime | None


class RegionOut(RegionRef):
    description: str
    population: int
    population_share: float
    income_index: float
    rent_index: float
    unemployment: float | None
    companies: int = Field(description="Active companies allowed to sell in this region")
    properties: int
    properties_leased: int


class WorldOut(Out):
    status: WorldStatus
    seed: int
    population: int
    money_supply: Decimal
    created_at: datetime
    recent_ticks: list[TickOut]


class WorldSettings(Out):
    seed: int
    population: int
    speed: float
    sales_tax_rate: Decimal
    corporate_tax_rate: Decimal
    base_interest_rate: Decimal = Field(description="Per virtual day")


class AiSettings(BaseModel):
    provider: str
    api_key_configured: bool
    ceo_model: str
    news_model: str
    ceo_effort: str
    news_effort: str
    ai_news: bool
    ceo_think_every_days: int = Field(description="1 is a new decision every virtual day")
    ai_fallback: str = Field(description="What a CEO does when its AI request fails: mock or hold")
    max_output_tokens: int
    timeout_seconds: float
    max_attempts: int
    concurrency: int
    daily_token_budget: int
    total_cost_budget_usd: float


class SettingsOut(BaseModel):
    world: WorldSettings
    ai: AiSettings
    log_level: str
    rate_limit_per_minute: int
    admin_rate_limit_per_minute: int
    admin_enabled: bool = Field(description="False while CHAOS_ADMIN_TOKEN is unset or too short: every control is then refused")


class SettingsPatch(BaseModel):
    model_config = ConfigDict(extra="forbid")
    sales_tax_rate: Decimal | None = Field(default=None, ge=0, le=Decimal("0.5"), decimal_places=4)
    corporate_tax_rate: Decimal | None = Field(default=None, ge=0, le=Decimal("0.9"), decimal_places=4)
    base_interest_rate: Decimal | None = Field(default=None, ge=0, le=Decimal("0.05"), decimal_places=6)


class SpeedIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    speed: float = Field(ge=0.1, le=6000, allow_inf_nan=False, description="Virtual hours per real minute")


class StepIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    hours: int = Field(default=1, ge=1, le=240)


class ResetIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    confirm: str = Field(max_length=40, description='Must be exactly "RESET NOVARA"')
    seed: int | None = Field(default=None, ge=0, le=2**62)
    population: int | None = Field(default=None, ge=60, le=20000)


class LoginIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    token: str = Field(min_length=1, max_length=512)


class SessionOut(BaseModel):
    admin: bool
    admin_enabled: bool


class AuditOut(Out):
    id: int
    at: datetime
    actor: str
    action: str
    detail: dict[str, Any]


# --- companies ----------------------------------------------------------------------------------------------


class FinanceDay(Out):
    """Statement for one closed day: income statement, then the balance sheet at the end of that day."""

    day: int
    revenue: Decimal
    cost_of_goods: Decimal
    wages: Decimal
    rent: Decimal
    marketing: Decimal
    research: Decimal
    other_expenses: Decimal
    interest: Decimal
    taxes: Decimal
    other_income: Decimal
    net_profit: Decimal
    cash: Decimal
    inventory_value: Decimal
    investments_value: Decimal
    other_assets: Decimal
    total_assets: Decimal
    loans: Decimal
    payables: Decimal
    total_liabilities: Decimal
    equity: Decimal
    valuation: Decimal
    units_sold: int
    market_share: float
    headcount: int
    reputation: float
    satisfaction: float


class CompanySummary(CompanyRef):
    ceo: CeoRef
    established: bool = Field(description="False until the CEO has founded the business")
    mission: str
    home_region: RegionRef | None
    focus_market: MarketRef | None
    founded_day: int | None
    closed_day: int | None
    acquired_by: Ref | None
    reputation: float
    awareness: float
    satisfaction: float
    innovation: float
    valuation: Decimal
    cash: Decimal
    headcount: int
    active_products: int
    units_sold: int
    revenue_7d: Decimal
    profit_7d: Decimal
    revenue_total: Decimal
    profit_total: Decimal
    market_share: float | None = Field(description="Share of all spending, incumbents included, in the markets it sold in on the last closed day")
    last_statement: FinanceDay | None


class ShareholderOut(BaseModel):
    holder: str
    kind: str
    company_id: int | None
    shares: int
    percentage: float


class LoanOut(Out):
    id: int
    principal: Decimal
    outstanding: Decimal
    daily_rate: Decimal
    term_days: int
    start_day: int
    status: str
    missed_payments: int


class PropertyOut(Out):
    id: int
    name: str
    kind: str
    region: str
    capacity: int
    daily_rent: Decimal
    leased_day: int | None


class ContractOut(BaseModel):
    supplier: str
    resource: str
    discount_pct: float
    daily_volume: int
    start_day: int
    end_day: int


class PartnershipOut(BaseModel):
    partner: CompanyRef
    kind: str
    start_day: int
    end_day: int


class InvestmentOut(BaseModel):
    id: int
    investor: CompanyRef
    target: CompanyRef
    kind: str
    day: int
    amount: Decimal
    shares: int
    book_value: Decimal


class MaterialOut(BaseModel):
    resource: str
    quantity: int
    total_cost: Decimal


class RelationshipOut(BaseModel):
    company: CompanyRef
    trust: float


class CompanyDetail(CompanySummary):
    strategy: str
    goals: list[Any]
    days_in_arrears: int
    shares_outstanding: int
    regions: list[RegionRef]
    shareholders: list[ShareholderOut]
    loans: list[LoanOut]
    properties: list[PropertyOut]
    contracts: list[ContractOut]
    partnerships: list[PartnershipOut]
    investments: list[InvestmentOut]
    materials: list[MaterialOut]
    relationships: list[RelationshipOut]


class FinancialsOut(BaseModel):
    company_id: int
    stride: int = Field(description="Days between points: long ranges are sampled")
    days: list[FinanceDay]


class CompanyPoint(BaseModel):
    company_id: int
    day: int
    valuation: Decimal
    revenue: Decimal
    net_profit: Decimal
    market_share: float


class CompanyHistoryOut(BaseModel):
    stride: int
    points: list[CompanyPoint]


class ProductOut(BaseModel):
    id: int
    name: str
    description: str
    company: CompanyRef
    market: MarketRef
    tier: str
    status: str
    price: Decimal
    reference_price: Decimal
    quality: float
    rating: float | None = Field(description="Stars out of 5, null before the first rating")
    rating_count: int
    units_sold: int
    sold_today: int
    produced_today: int
    unmet_demand: int
    production_target: int
    stock: int
    launched_day: int


class EmployeeOut(Out):
    id: int
    name: str
    role: str | None
    skill: float
    productivity: float
    salary: Decimal
    salary_expectation: Decimal
    status: str
    hired_day: int | None


# --- CEOs and agents ----------------------------------------------------------------------------------------


Hour = Annotated[int, Field(description="On the scale of current_tick: virtual hours since the start")]
VisitStatus = Literal["planned", "under_way", "completed", "cancelled"]


class ActionVisit(Out):
    """When the CEO goes there. A talk stays pending, and is decided by the engine when the visit ends."""

    start_tick: Hour
    end_tick: Hour
    status: VisitStatus


class ActionOut(BaseModel):
    position: int
    type: str
    parameters: dict[str, Any] = Field(description="As the CEO wrote them, unvalidated")
    names: dict[str, str] = Field(description="Names for the ids in `parameters`, by parameter")
    status: str
    detail: str
    visit: ActionVisit | None = Field(description="Null for an action that needs no visit")


Source = Literal["ai", "mock", "cached", "fallback"]


class AiUsage(BaseModel):
    """Real requests to an AI provider. Assumed figures belong to requests that timed out: the provider reported no usage,
    so a worst case is held against the budget. They are never part of the actual figures."""

    requests: int
    failed: int
    input_tokens: int = Field(description="Reported by the provider, cached tokens included")
    output_tokens: int
    cache_read_tokens: int
    cache_write_tokens: int
    cost_usd: Decimal = Field(description="Reported tokens at list prices")
    latency_ms: int = Field(description="All requests together")
    assumed_requests: int
    assumed_tokens: int
    assumed_cost_usd: Decimal


class DecisionUsage(AiUsage):
    provider: str
    model: str


class DecisionOut(Out):
    id: int
    ceo: CeoRef
    company: CompanyRef
    day: int
    status: str
    decision_type: str
    reasoning_summary: str
    expected_outcome: str
    risk_assessment: str
    provider: str
    model: str
    source: Source = Field(description="ai: a real model answered. mock: the offline strategist, as configured. "
                                       "cached: the CEO kept to its last real decision. fallback: real AI failed or had no budget")
    usage: DecisionUsage | None = Field(description="Null when no real AI was asked, so there is nothing to report")
    error: ErrorType
    latency_ms: int
    outcome_score: float | None
    outcome_summary: str | None
    created_at: datetime
    actions: list[ActionOut]


class DecisionPage(BaseModel):
    items: list[DecisionOut]
    next_before: int | None


class CeoSummary(CeoRef):
    personality: str
    risk_tolerance: int
    innovation: int
    competitiveness: int
    financial_discipline: int
    agent_status: str
    company: CompanySummary
    decisions: int
    last_decision_day: int | None
    average_outcome: float | None


class CeoDetail(CeoSummary):
    background: str
    negotiation_style: str
    ambition: str
    business_strategy: str
    learned: dict[str, Any] = Field(description="Tendencies tuned by measured outcomes, 0..1")
    actions_by_status: dict[str, int]
    mind: Mind | None = Field(description=MIND)


class MemoryOut(Out):
    id: int
    scope: str
    kind: str
    content: str
    tags: list[Any]
    importance: float
    day: int
    event_id: int | None
    decision_id: int | None


class CeoMemoryOut(BaseModel):
    short_term: list[MemoryOut]
    long_term: list[MemoryOut]


class AgentOut(BaseModel):
    id: int
    kind: str
    name: str
    ceo_id: int | None
    company: CompanyRef | None
    status: str
    status_since: datetime | None
    last_decision_day: int | None
    last_decision_status: str | None
    last_decision_source: Source | None
    last_latency_ms: int | None


class ProviderUsage(DecisionUsage):
    category: str


class AiMode(BaseModel):
    """Who takes the decisions now, judged by the configuration and by what the last requests did."""

    mode: Literal["mock", "no_key", "budget_reached", "failing", "waiting", "active"]
    provider: str
    model: str
    think_every_days: int
    fallback: str
    last_error: ErrorType


class AgentActivityOut(BaseModel):
    agents: list[AgentOut]
    decisions_by_status: dict[str, int]
    actions_by_status: dict[str, int]
    ai: AiMode
    decisions_by_source: dict[Source, int]
    total: AiUsage = Field(description="Every real AI request of this world. The offline strategist is not one")
    usage: list[ProviderUsage] = Field(description="The same per model and purpose")
    tokens_today: int = Field(description="What counts for the budget: actual plus assumed")
    daily_token_budget: int
    total_cost_budget_usd: float
    recent_decisions: list[DecisionOut]


# --- economy ------------------------------------------------------------------------------------------------


class SnapshotOut(Out):
    day: int
    gdp: Decimal
    consumer_spending: Decimal
    company_revenue: Decimal
    company_profit: Decimal
    company_cash: Decimal
    company_valuation: Decimal
    government_cash: Decimal
    household_cash: Decimal
    outstanding_loans: Decimal
    money_supply: Decimal
    average_wage: Decimal
    price_index: float
    inflation: float
    growth: float
    unemployment: float
    confidence: float
    active_companies: int
    transactions: int
    resource_prices: dict[str, Any]


class EconomyOverview(BaseModel):
    day: int
    companies: int
    active_companies: int
    company_capital: Decimal = Field(description="Cash held by companies right now")
    company_valuation: Decimal
    cumulative_revenue: Decimal = Field(description="Company revenue over all closed days")
    cumulative_profit: Decimal
    cumulative_gdp: Decimal
    money_supply: Decimal
    unemployment: float | None
    average_wage: Decimal | None
    transactions_today: int
    transaction_volume_today: Decimal
    latest: SnapshotOut | None = Field(description="Statistics of the last closed day, null before one closes")
    previous: SnapshotOut | None


class EconomyHistory(BaseModel):
    stride: int
    days: list[SnapshotOut]


class MarketDay(Out):
    day: int
    average_price: Decimal
    units_sold: int
    company_revenue: Decimal
    incumbent_revenue: Decimal
    products_offered: int
    demand_index: float
    concentration: float


class MarketShareOut(BaseModel):
    company: CompanyRef
    revenue: Decimal
    units: int
    share: float


class BrandOut(BaseModel):
    """An established competitor: a real name, with invented prices and sales."""

    id: int
    name: str
    price: Decimal = Field(description="Shelf price now")
    units: int = Field(description="Sold in the last 7 closed days")
    revenue: Decimal = Field(description="In the last 7 closed days, including sales tax")


class MarketOut(MarketRef):
    description: str
    reference_price: Decimal
    demand_index: float
    elasticity: float
    quality_weight: float
    opened_day: int
    opened_by: Ref | None
    active_products: int
    latest: MarketDay | None = Field(description="The last closed day")
    history: list[MarketDay]
    shares: list[MarketShareOut] = Field(description="From recorded sales in the last 7 days")
    brands: list[BrandOut] = Field(description="Established competitors, best sellers first. Empty in a market that a company opened")
    other_brands_revenue: Decimal = Field(description="Sales of established competitors without a name in the last 7 closed days")


class ResourceOut(Out):
    id: int
    key: str
    name: str
    base_price: Decimal
    price: Decimal


class TransactionOut(BaseModel):
    id: int
    entry_id: int
    tick: int
    day: int
    kind: str
    payer: str
    payer_kind: str
    payee: str
    payee_kind: str
    amount: Decimal
    quantity: int | None
    product: str | None


class TransactionPage(BaseModel):
    items: list[TransactionOut]
    next_before: int | None


# --- history ------------------------------------------------------------------------------------------------


class EventOut(BaseModel):
    id: int
    tick: int
    day: int
    hour: int
    kind: str
    category: str
    title: str
    description: str
    major: bool
    company: Ref | None
    other_company: Ref | None
    region: Ref | None
    market: Ref | None
    end_day: int | None


class EventPage(BaseModel):
    items: list[EventOut]
    next_before: int | None


class NewsOut(BaseModel):
    id: int
    day: int
    category: str
    headline: str
    body: str
    importance: int
    author: str
    events: list[EventOut]


class NewsPage(BaseModel):
    items: list[NewsOut]
    next_before: int | None


class LeaderboardRow(BaseModel):
    company: CompanyRef
    ceo: CeoRef
    established: bool
    net_worth: Decimal
    valuation: Decimal
    revenue_7d: Decimal
    profit_7d: Decimal
    margin_7d: float | None
    market_share: float | None
    satisfaction: float
    innovation: float
    stability: float = Field(description="0..100, see `stability_score` in chaos/api/routes/leaderboard.py")


class LeaderboardOut(BaseModel):
    day: int
    last_closed_day: int | None
    rows: list[LeaderboardRow]


# --- the city ------------------------------------------------------------------------------------------------

Place = Annotated[str, Field(description="property:ID, supplier:ID, arcade:REGION_ID, bank or city_hall")]


class CityProperty(Out):
    id: int
    region_id: int
    kind: Literal["studio", "workshop", "factory", "outlet"]
    name: str
    capacity: int
    daily_rent: Decimal
    company_id: int | None = Field(description="Null while the building is vacant")
    leased_day: int | None
    last_company: Ref | None = Field(description="Who left this building last")
    vacated_day: int | None
    staff: int


class CityProduct(BaseModel):
    id: int
    name: str
    market: MarketRef
    price: Decimal
    stock: int
    sold_today: int


class CityCompany(CompanyRef):
    ceo_id: int
    ceo_name: str
    established: bool
    home_property_id: int | None = Field(description="Where the CEO works: the oldest leased building in the home region that is not an outlet")
    production_property_id: int | None = Field(description="The largest leased building that is not an outlet")
    focus_market: MarketRef | None
    headcount: int
    valuation: Decimal
    revenue_7d: Decimal
    profit_7d: Decimal
    founded_day: int | None
    closed_day: int | None
    produced_today: int
    stock_units: int
    sold_today: int
    products: list[CityProduct]


class CitySupplier(Ref):
    resource: str
    region_id: int
    sold_today: int


class CityBrand(Ref):
    market: MarketRef
    units_sold_today: int


class CityDecision(BaseModel):
    day: int
    type: str
    summary: str
    source: Source


class MoodEvent(Out):
    id: int
    tick: Hour
    kind: str
    title: str


class Visit(BaseModel):
    id: int
    kind: str
    place: Place
    start_tick: Hour
    end_tick: Hour
    purpose: str
    status: VisitStatus
    outcome: str | None = Field(description="What the simulation did, null until the visit is completed")
    other_ceo_id: int | None = Field(description="The host of a meeting, who is there too. Their own list does not repeat it")


class CityCeo(Ref):
    company_id: int
    status: str
    home_region_id: int | None = Field(description="Null until the CEO has chosen where to start")
    objective: str | None = Field(description="The first goal of the company, or else its strategy")
    latest_decision: CityDecision | None
    mood: Literal["good", "bad"] | None = Field(description="From the newest good or bad event at the company in the last 6 hours")
    mood_event: MoodEvent | None
    visits: list[Visit] = Field(description="Today's, by hour. Planned at 06:00")
    mind: Mind | None = Field(description=MIND)


class PurchaseItem(BaseModel):
    product_id: int
    product: str
    quantity: int


class CityPurchase(BaseModel):
    tick: Hour
    customer_id: int
    place: Place | None = Field(description="Null if the seller has no building left")
    company_id: int | None = Field(description="Null for the established brands, which share the arcade of the region")
    amount: Decimal
    items: list[PurchaseItem] = Field(description="Empty for the established brands: only the total is recorded")


class CityDelivery(BaseModel):
    id: int
    tick: Hour
    supplier_id: int
    company_id: int
    place: Place | None
    resource: str
    quantity: int
    amount: Decimal


class CityEffect(Out):
    id: int
    kind: str
    title: str
    region_id: int | None
    market_id: int | None
    end_day: int


class CityOut(BaseModel):
    """What the 3D world shows: who is where, and why. Always the state at the end of `tick`."""

    tick: Hour
    day: int
    hour: int
    population: int
    employed: int
    unemployed: int
    active_companies: int
    regions: list[RegionOut]
    properties: list[CityProperty]
    companies: list[CityCompany]
    suppliers: list[CitySupplier]
    brands: list[CityBrand]
    ceos: list[CityCeo]
    purchases: list[CityPurchase] = Field(description="Of the current virtual hour and the one before")
    deliveries: list[CityDelivery] = Field(description="Materials bought today")
    effects: list[CityEffect] = Field(description="World events in force")


class Resident(BaseModel):
    id: int = Field(description="The customer id")
    name: str
    segment: str
    region_id: int
    employer: Literal["company", "general", "government"] | None = Field(description="general: the established brands")
    company_id: int | None
    role: str | None
    salary: Decimal | None
    workplace: Place | None = Field(description="Null without a job, or if the employer has no building")
    shift_start: int | None = Field(description="Hour of the day")
    shift_end: int | None
    shopping_hour: int
