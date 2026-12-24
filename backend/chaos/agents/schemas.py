"""The decision contract between a CEO agent and the simulation.

A decision is data. Every action is one of the models below; anything else is rejected before the engine sees it.
Agents never supply balances, sales or outcomes: the engine works those out."""

from decimal import Decimal
from typing import Annotated, Any, Literal

from pydantic import (
    AfterValidator,
    BaseModel,
    BeforeValidator,
    ConfigDict,
    Field,
    TypeAdapter,
    ValidationError,
)

from ..money import money
from ..sanitize import clean_text

MAX_ACTIONS = 8


def _clean(max_length: int) -> BeforeValidator:
    return BeforeValidator(lambda value: clean_text(value, max_length) if isinstance(value, str) else value)


def _finite(value: Decimal) -> Decimal:
    if not value.is_finite():
        raise ValueError("must be a finite number")
    value = money(value)
    if value <= 0:
        raise ValueError("must be at least 0.01")
    return value


Name = Annotated[str, _clean(60), Field(min_length=2, max_length=60)]
Sentence = Annotated[str, _clean(300), Field(max_length=300)]
Paragraph = Annotated[str, _clean(600), Field(max_length=600)]
Key = Annotated[str, Field(pattern=r"^[a-z][a-z0-9_]{1,40}$")]
Id = Annotated[int, Field(ge=1, le=2**63 - 1)]
Euro = Annotated[Decimal, Field(gt=0, le=Decimal("100000000")), AfterValidator(_finite)]
Tier = Literal["economy", "standard", "premium"]
Role = Literal["production", "sales", "research", "operations"]


class Strict(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)


class EstablishCompany(Strict):
    """Found the business: name it, choose a home region and a first market. Leases a studio in that region."""

    type: Literal["establish_company"]
    name: Name
    mission: Sentence
    home_region: Key
    focus_market: Key


class SetStrategy(Strict):
    """Record a new strategy and goals."""

    type: Literal["set_strategy"]
    strategy: Paragraph
    goals: Annotated[list[Sentence], Field(max_length=5)] = []
    focus_market: Key | None = None


class CreateProduct(Strict):
    """Launch a product in a market. Tier sets launch cost, starting quality, labour and materials per unit."""

    type: Literal["create_product"]
    name: Name
    description: Sentence
    market: Key
    tier: Tier = "standard"
    target_price: Euro
    units_per_day: Annotated[int, Field(ge=0, le=100_000)]


class SetPrice(Strict):
    type: Literal["set_price"]
    product_id: Id
    price: Euro


class SetProduction(Strict):
    """Standing daily production target. Materials are bought automatically when cash allows."""

    type: Literal["set_production"]
    product_id: Id
    units_per_day: Annotated[int, Field(ge=0, le=100_000)]


class DiscontinueProduct(Strict):
    """Stop a product and sell remaining stock to a clearance trader below cost."""

    type: Literal["discontinue_product"]
    product_id: Id


class InvestResearch(Strict):
    """Spend on improving one product's quality. Returns diminish as quality rises."""

    type: Literal["invest_research"]
    product_id: Id
    amount: Euro


class LaunchMarketing(Strict):
    """Spend on awareness of the company. Returns diminish and awareness fades daily."""

    type: Literal["launch_marketing"]
    amount: Euro
    message: Sentence = ""


class Hire(Strict):
    """Hire up to `count` people who accept the salary. Employed people move only for a clearly better offer."""

    type: Literal["hire"]
    role: Role
    count: Annotated[int, Field(ge=1, le=25)]
    daily_salary: Euro


class Dismiss(Strict):
    type: Literal["dismiss"]
    role: Role
    count: Annotated[int, Field(ge=1, le=100)]


class AdjustSalaries(Strict):
    type: Literal["adjust_salaries"]
    percent: Annotated[float, Field(ge=-20, le=30, allow_inf_nan=False)]


class BuyMaterials(Strict):
    """Stock up beyond what production buys automatically."""

    type: Literal["buy_materials"]
    resource: Key
    quantity: Annotated[int, Field(ge=1, le=1_000_000)]
    max_unit_price: Euro


class NegotiateSupplier(Strict):
    """Ask a supplier for a discount in return for a daily volume commitment. The engine decides if it accepts."""

    type: Literal["negotiate_supplier"]
    supplier_id: Id
    discount_pct: Annotated[float, Field(gt=0, le=40, allow_inf_nan=False)]
    daily_volume: Annotated[int, Field(ge=1, le=100_000)]
    term_days: Annotated[int, Field(ge=7, le=120)]


class TakeLoan(Strict):
    type: Literal["take_loan"]
    amount: Euro
    term_days: Annotated[int, Field(ge=7, le=180)]


class RepayLoan(Strict):
    """Pay down a loan early."""

    type: Literal["repay_loan"]
    loan_id: Id
    amount: Euro


class LeaseProperty(Strict):
    """Lease premises in the home region. Premises set how many people the company can employ."""

    type: Literal["lease_property"]
    kind: Literal["studio", "workshop", "factory"]


class EndLease(Strict):
    type: Literal["end_lease"]
    property_id: Id


class ExpandRegion(Strict):
    """Open an outlet in another region so its households can buy."""

    type: Literal["expand_region"]
    region: Key


class OpenMarket(Strict):
    """Create a new product category derived from an existing one. Demand for it is uncertain."""

    type: Literal["open_market"]
    name: Name
    description: Sentence
    parent_market: Key


class VisitBusiness(Strict):
    """Go and see another company: `observe` what its shop offers, or `network` with its CEO to build trust."""

    type: Literal["visit_business"]
    company_id: Id
    purpose: Literal["observe", "network"]


class PayDividend(Strict):
    type: Literal["pay_dividend"]
    amount: Euro


class ProposePartnership(Strict):
    type: Literal["propose_partnership"]
    company_id: Id
    kind: Literal["co_marketing", "joint_procurement"]
    message: Sentence = ""


class ProposeInvestment(Strict):
    """Offer cash for new shares in another company at its current valuation."""

    type: Literal["propose_investment"]
    company_id: Id
    amount: Euro
    message: Sentence = ""


class ProposeAcquisition(Strict):
    """Offer to buy a whole company. Its CEO decides."""

    type: Literal["propose_acquisition"]
    company_id: Id
    amount: Euro
    message: Sentence = ""


class RespondProposal(Strict):
    type: Literal["respond_proposal"]
    proposal_id: Id
    accept: bool
    message: Sentence = ""


Action = Annotated[
    EstablishCompany | SetStrategy | CreateProduct | SetPrice | SetProduction | DiscontinueProduct | InvestResearch
    | LaunchMarketing | Hire | Dismiss | AdjustSalaries | BuyMaterials | NegotiateSupplier | TakeLoan | RepayLoan
    | LeaseProperty | EndLease | ExpandRegion | OpenMarket | PayDividend | ProposePartnership | ProposeInvestment
    | ProposeAcquisition | RespondProposal | VisitBusiness,
    Field(discriminator="type"),
]
action_adapter: TypeAdapter[Action] = TypeAdapter(Action)


class CeoDecision(Strict):
    """The envelope. Actions stay raw here so that one bad action is rejected alone, not the whole decision."""

    decision_type: Key
    reasoning_summary: Paragraph
    actions: Annotated[list[dict[str, Any]], Field(max_length=MAX_ACTIONS)]
    expected_outcome: Sentence
    risk_assessment: Literal["low", "medium", "high"]


def parse_action(raw: dict[str, Any]) -> tuple[Action | None, str]:
    """Returns (action, "") or (None, reason)."""
    try:
        return action_adapter.validate_python(raw), ""
    except ValidationError as error:
        first = error.errors(include_url=False, include_input=False)[0]
        return None, f"{'.'.join(map(str, first['loc'])) or 'action'}: {first['msg']}"[:300]
