"""How often Supabase, which other apps share, is asked about callers it then does not let in."""

from dataclasses import dataclass, field
from time import monotonic

# Refused checks a caller can cause at once, and how many more each second after that.
MOST_REFUSALS = 60
REFUSALS_A_SECOND = 1


class TooManyRefusals(Exception):
    """Too many checks did not let the caller in."""


@dataclass
class Allowance:
    left: float = MOST_REFUSALS
    counted_at: float = 0.0

    def take(self) -> None:
        now = monotonic()
        earned = (now - self.counted_at) * REFUSALS_A_SECOND
        self.left = min(MOST_REFUSALS, self.left + earned)
        self.counted_at = now
        if self.left < 1:
            raise TooManyRefusals
        self.left -= 1

    def give_back(self) -> None:
        self.left += 1


@dataclass
class Checks:
    """Every check takes from an allowance first, and one that lets the caller in gives it back.

    Callers who were let in before have their own, so that a flood by strangers does not lock them
    out. The caller's address is not used: behind the proxies it can be forged, or be shared.
    """

    strangers: Allowance = field(default_factory=Allowance)
    known: dict[str, Allowance] = field(default_factory=dict)

    def take(self, caller: str | None = None) -> Allowance:
        allowance = self.known.get(caller, self.strangers) if caller else self.strangers
        allowance.take()
        return allowance

    def let_in(self, caller: str, allowance: Allowance) -> None:
        allowance.give_back()
        self.known.setdefault(caller, Allowance())
