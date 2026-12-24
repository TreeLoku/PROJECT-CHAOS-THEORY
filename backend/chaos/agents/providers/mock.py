"""The mock provider: the deterministic offline strategist behind the provider interface. Free, and never fails."""

from ..brief import Brief
from ..strategist import Strategist
from .base import Reply


class MockCeoProvider:
    name = "mock"

    def decide(self, brief: Brief, feedback: str | None = None) -> Reply:
        return Reply(provider=self.name, model="strategist-1", data=Strategist(brief).decide())
