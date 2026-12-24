"""The provider interface. A provider turns a brief into an unvalidated decision; `service.py` does the rest."""

from dataclasses import dataclass
from decimal import Decimal
from typing import Any, Protocol

from ..brief import Brief


@dataclass(frozen=True, slots=True)
class Reply:
    """One provider call. `data` is untrusted JSON, and None when the call failed; then `error` says why."""

    provider: str
    model: str
    data: dict[str, Any] | None
    error: str | None = None
    retryable: bool = True  # False when asking again cannot help (bad key, unknown model)
    input_tokens: int = 0  # all input, cached or not
    output_tokens: int = 0
    cost_usd: Decimal = Decimal(0)
    latency_ms: int = 0
    sent: bool = True  # False when no request left this computer
    cache_read_tokens: int = 0  # part of input_tokens
    cache_write_tokens: int = 0  # part of input_tokens
    usage_estimated: bool = False  # no usage was reported; tokens and cost are an assumed worst case


class CeoProvider(Protocol):
    name: str

    def decide(self, brief: Brief, feedback: str | None = None) -> Reply:
        """Never raises for a provider failure. `feedback` explains why the previous answer was refused."""
        ...
