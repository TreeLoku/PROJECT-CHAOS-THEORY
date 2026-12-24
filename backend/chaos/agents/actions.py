"""Everything a CEO can ask for. This is the contract between the agents and the economic engine.

A decision is data, never code: each action is one of the closed set of models below, with bounded fields.
An action is a *request*. The engine decides whether it happens and what it leads to, so no model carries a
result (revenue, market share, company status) and none can touch a balance.

Rules that need the state of the company ("is this product yours?") live in `validation.py`. Rules that need
the state of the whole economy at execution time ("is that workshop still free?") live in the engine.
"""

import math
from decimal import Decimal
from typing import Annotated, Any, Literal, get_args

from pydantic import (
    AfterValidator,
    BaseModel,
    BeforeValidator,
    ConfigDict,
    Field,
    TypeAdapter,
    WithJsonSchema,
)

from ..money import money
from ..sanitize import clean_text

MAX_ACTIONS = 10
MAX_AMOUNT = Decimal("100000000")


def _to_money(value: Any) -> Decimal:
    if isinstance(value, bool) or not isinstance(value, int | float | str | Decimal):
        raise ValueError("must be a number")
    try:
        number = Decimal(str(value))
    except ArithmeticError:
        raise ValueError("must be a number") from None
    if not number.is_finite() or abs(number) > MAX_AMOUNT:
        raise ValueError(f"must be a finite amount of at most {MAX_AMOUNT}")
    return money(number)


def _finite(value: float) -> float:
    if not math.isfinite(value):
        raise ValueError("must be a finite number")
    return value


def text(max_length: int, *, min_length: int = 0) -> Any:
    """Agent-written text, reduced to one plain line (see `sanitize.py`) and cut to size."""

    def clean(value: str) -> str:
        cleaned = clean_text(value, max_length)
        if len(cleaned) < min_length:
            raise ValueError(f"needs at least {min_length} readable characters")
        return cleaned

    return Annotated[str, AfterValidator(clean), WithJsonSchema({"type": "string"})]


Amount = Annotated[Decimal, BeforeValidator(_to_money), Field(gt=0), WithJsonSchema({"type": "number"})]
Percent = Annotated[float, AfterValidator(_finite)]
Id = Annotated[int, Field(gt=0, strict=True)]
Units = Annotated[int, Field(ge=0, le=100_000, strict=True)]
Key = Annotated[str, Field(min_length=1, max_length=60, pattern=r"^[a-z0-9_-]+$")]
Tier = Literal["economy", "standard", "premium"]
PropertyKind = Literal["studio", "workshop", "factory", "outlet"]
Name = text(60, min_length=2)
Message = text(280)


class ActionModel(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)


# --- company and strategy -------------------------------------------------------------------------------------


class FoundCompany(ActionModel):
    """Establish the business. Required before anything else, and possible only once."""

    type: Literal["found_company"] = "found_company"
    name: Name
    mission: text(240, min_length=5)
    home_region: Key
    focus_market: Key


class SetStrategy(ActionModel):
    """Restate the strategy and goals, and move the focus to another market if needed."""

    type: Literal["set_strategy"] = "set_strategy"
    strategy: text(400, min_length=5)
    goals: Annotated[list[text(160, min_length=3)], Field(min_length=1, max_length=4)]
    focus_market: Key


class ExpandRegion(ActionModel):
    """Start selling in another region."""

    type: Literal["expand_region"] = "expand_region"
    region: Key


class OpenMarket(ActionModel):
    """Create a new product category derived from an existing one."""

    type: Literal["open_market"] = "open_market"
    name: Name
    description: text(240, min_length=5)
    parent_market: Key


# --- products -------------------------------------------------------------------------------------------------


class CreateProduct(ActionModel):
    """Launch a product. `daily_units` is the production target per day."""

    type: Literal["create_product"] = "create_product"
    name: Name
    description: text(240)
    market: Key
    tier: Tier
    price: Amount
    daily_units: Units


class SetPrice(ActionModel):
    type: Literal["set_price"] = "set_price"
    product_id: Id
    price: Amount


class SetProduction(ActionModel):
    """Change how many units per day to make. Zero pauses production."""

    type: Literal["set_production"] = "set_production"
    product_id: Id
    daily_units: Units


class DiscontinueProduct(ActionModel):
    type: Literal["discontinue_product"] = "discontinue_product"
    product_id: Id


class InvestInResearch(ActionModel):
    """Spend on improving one product's quality."""

    type: Literal["invest_in_research"] = "invest_in_research"
    product_id: Id
    budget: Amount


class RunMarketing(ActionModel):
    """Spend on advertising to raise awareness of the company."""

    type: Literal["run_marketing"] = "run_marketing"
    budget: Amount
    message: Message


# --- people --------------------------------------------------------------------------------------------------


class HireEmployees(ActionModel):
    """Recruit in the home region at an offered daily salary. People who expect more will decline."""

    type: Literal["hire_employees"] = "hire_employees"
    count: Annotated[int, Field(ge=1, le=50, strict=True)]
    daily_salary: Amount


class DismissEmployees(ActionModel):
    type: Literal["dismiss_employees"] = "dismiss_employees"
    count: Annotated[int, Field(ge=1, le=500, strict=True)]


class AdjustSalaries(ActionModel):
    """Raise or cut every salary by a percentage."""

    type: Literal["adjust_salaries"] = "adjust_salaries"
    change_pct: Annotated[Percent, Field(ge=-25, le=25)]


# --- procurement and premises --------------------------------------------------------------------------------


class BuyMaterials(ActionModel):
    type: Literal["buy_materials"] = "buy_materials"
    supplier_id: Id
    quantity: Annotated[int, Field(ge=1, le=100_000, strict=True)]


class NegotiateSupplierContract(ActionModel):
    """Ask a supplier for a discount in return for committing to a daily volume."""

    type: Literal["negotiate_supplier_contract"] = "negotiate_supplier_contract"
    supplier_id: Id
    discount_pct: Annotated[Percent, Field(gt=0, le=30)]
    daily_volume: Annotated[int, Field(ge=1, le=100_000, strict=True)]
    duration_days: Annotated[int, Field(ge=5, le=90, strict=True)]
    message: Message


class LeaseProperty(ActionModel):
    type: Literal["lease_property"] = "lease_property"
    kind: PropertyKind
    region: Key


class EndLease(ActionModel):
    type: Literal["end_lease"] = "end_lease"
    property_id: Id


# --- finance -------------------------------------------------------------------------------------------------


class TakeLoan(ActionModel):
    type: Literal["take_loan"] = "take_loan"
    amount: Amount
    term_days: Annotated[int, Field(ge=10, le=180, strict=True)]


class RepayLoan(ActionModel):
    type: Literal["repay_loan"] = "repay_loan"
    loan_id: Id
    amount: Amount


class PayDividend(ActionModel):
    type: Literal["pay_dividend"] = "pay_dividend"
    amount: Amount


# --- deals between companies ---------------------------------------------------------------------------------


class ProposePartnership(ActionModel):
    type: Literal["propose_partnership"] = "propose_partnership"
    target_company_id: Id
    kind: Literal["co_marketing", "joint_procurement"]
    duration_days: Annotated[int, Field(ge=5, le=90, strict=True)]
    message: Message


class ProposeInvestment(ActionModel):
    """Offer to buy newly issued shares worth `stake_pct` of the target after the deal."""

    type: Literal["propose_investment"] = "propose_investment"
    target_company_id: Id
    amount: Amount
    stake_pct: Annotated[Percent, Field(ge=1, le=49)]
    message: Message


class ProposeAcquisition(ActionModel):
    type: Literal["propose_acquisition"] = "propose_acquisition"
    target_company_id: Id
    amount: Amount
    message: Message


class RespondToProposal(ActionModel):
    type: Literal["respond_to_proposal"] = "respond_to_proposal"
    proposal_id: Id
    accept: Annotated[bool, Field(strict=True)]
    message: Message


Action = Annotated[
    FoundCompany | SetStrategy | ExpandRegion | OpenMarket
    | CreateProduct | SetPrice | SetProduction | DiscontinueProduct | InvestInResearch | RunMarketing
    | HireEmployees | DismissEmployees | AdjustSalaries
    | BuyMaterials | NegotiateSupplierContract | LeaseProperty | EndLease
    | TakeLoan | RepayLoan | PayDividend
    | ProposePartnership | ProposeInvestment | ProposeAcquisition | RespondToProposal,
    Field(discriminator="type"),
]
ACTION_MODELS: dict[str, type[ActionModel]] = {
    model.model_fields["type"].default: model for model in get_args(get_args(Action)[0])
}
ACTION_ADAPTER: TypeAdapter[Any] = TypeAdapter(Action)

DecisionType = Literal[
    "found_company", "launch_product", "pricing", "growth", "efficiency", "finance", "deal", "strategy_change",
    "crisis_response", "hold",
]
RiskLevel = Literal["low", "medium", "high"]


class DecisionEnvelope(BaseModel):
    """The non-action part of a decision."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    decision_type: DecisionType
    reasoning_summary: text(500, min_length=3)
    expected_outcome: text(300, min_length=3)
    risk_assessment: RiskLevel


class CeoDecision(DecisionEnvelope):
    """One CEO's decision for one virtual day. An empty action list means "hold course"."""

    actions: Annotated[list[Action], Field(max_length=MAX_ACTIONS)]


def load_action(kind: str, parameters: dict[str, Any]) -> Any:
    """Rebuild a typed action from a stored `decision_actions` row."""
    return ACTION_ADAPTER.validate_python({**parameters, "type": kind})


def dump_action(action: ActionModel) -> dict[str, Any]:
    """The `parameters` column for an action: JSON-safe, with money as decimal strings."""
    return action.model_dump(mode="json", exclude={"type"})
