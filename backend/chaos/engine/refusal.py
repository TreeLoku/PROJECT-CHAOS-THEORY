"""Raised by an action handler to refuse an action without changing anything."""

from decimal import Decimal


class Refused(Exception):
    """`rejected`: the company may not do this. `failed`: allowed, but it could not be carried out."""

    def __init__(self, reason: str, *, failed: bool = False):
        super().__init__(reason)
        self.status = "failed" if failed else "rejected"


def short_of_cash(need: Decimal, have: Decimal) -> Refused:
    return Refused(f"needs {need:,.2f} NCR but holds {have:,.2f}", failed=True)
