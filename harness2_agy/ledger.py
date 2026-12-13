"""Cost and rollout/session budget ledger."""

from __future__ import annotations

from dataclasses import asdict, dataclass, field


def expected_rollouts(k: int) -> int:
    """Return the exact rollout count (4*k) for recursion depth/branch factor *k*."""
    if k < 1:
        raise ValueError(f"k must be >= 1, got {k}")
    return 4 * k


def expected_sessions(k: int) -> int:
    """Return the exact session count (3*k) for recursion depth/branch factor *k*."""
    if k < 1:
        raise ValueError(f"k must be >= 1, got {k}")
    return 3 * k


class BudgetError(RuntimeError):
    """Raised when rollout/session identity or budget invariants are violated."""


@dataclass(frozen=True)
class Entry:
    """Single recorded rollout or session call."""

    kind: str  # "rollout" or "session"
    key: str
    input_tokens: int = 0
    output_tokens: int = 0
    cost_usd: float = 0.0
    note: str = ""


@dataclass
class Ledger:
    """Tracks rollouts, sessions, token/USD spend, and always-on byte deltas."""

    k: int
    entries: list[Entry] = field(default_factory=list)
    always_on_deltas: list[tuple[str, int]] = field(default_factory=list)
    _seen_rollouts: set[str] = field(default_factory=set, init=False, repr=False)
    _seen_sessions: set[str] = field(default_factory=set, init=False, repr=False)

    def rollout(
        self,
        key: str,
        *,
        input_tokens: int = 0,
        output_tokens: int = 0,
        cost_usd: float = 0.0,
        note: str = "",
    ) -> None:
        """Record a rollout entry under *key*."""
        self.entries.append(
            Entry(
                kind="rollout",
                key=key,
                input_tokens=input_tokens,
                output_tokens=output_tokens,
                cost_usd=cost_usd,
                note=note,
            )
        )
        self._seen_rollouts.add(key)

    def session(
        self,
        key: str,
        *,
        input_tokens: int = 0,
        output_tokens: int = 0,
        cost_usd: float = 0.0,
        note: str = "",
    ) -> None:
        """Record a proposer/session entry under *key*."""
        self.entries.append(
            Entry(
                kind="session",
                key=key,
                input_tokens=input_tokens,
                output_tokens=output_tokens,
                cost_usd=cost_usd,
                note=note,
            )
        )
        self._seen_sessions.add(key)

    def record_always_on_delta(self, label: str, delta_bytes: int) -> None:
        """Record a change in always-on rule bytes."""
        self.always_on_deltas.append((label, delta_bytes))

    @property
    def R(self) -> int:
        """Total number of recorded rollouts."""
        return sum(1 for e in self.entries if e.kind == "rollout")

    @property
    def P(self) -> int:
        """Total number of recorded sessions."""
        return sum(1 for e in self.entries if e.kind == "session")

    @property
    def usd(self) -> float:
        """Total recorded USD spend."""
        return sum(e.cost_usd for e in self.entries)

    def assert_identity(self) -> None:
        """Verify no duplicate keys and exact 4*k rollouts / 3*k sessions.

        Duplicate keys are checked BEFORE counts so a duplicate-key failure
        is never masked by a count mismatch.
        """
        rollout_keys = [e.key for e in self.entries if e.kind == "rollout"]
        if len(rollout_keys) != len(set(rollout_keys)):
            seen: set[str] = set()
            dups = [k for k in rollout_keys if k in seen or seen.add(k)]  # type: ignore[func-returns-value]
            raise BudgetError(f"Duplicate rollout keys: {dups}")

        session_keys = [e.key for e in self.entries if e.kind == "session"]
        if len(session_keys) != len(set(session_keys)):
            seen_s: set[str] = set()
            dups_s = [k for k in session_keys if k in seen_s or seen_s.add(k)]  # type: ignore[func-returns-value]
            raise BudgetError(f"Duplicate session keys: {dups_s}")

        exp_r = expected_rollouts(self.k)
        exp_p = expected_sessions(self.k)
        if self.R != exp_r:
            raise BudgetError(f"Expected {exp_r} rollouts (4*{self.k}), got {self.R}")
        if self.P != exp_p:
            raise BudgetError(f"Expected {exp_p} sessions (3*{self.k}), got {self.P}")

    def to_dict(self) -> dict[str, object]:
        """Serialize ledger state to a JSON-compatible dictionary."""
        return {
            "k": self.k,
            "R": self.R,
            "P": self.P,
            "expected_R": expected_rollouts(self.k),
            "expected_P": expected_sessions(self.k),
            "usd": round(self.usd, 6),
            "always_on_deltas": [
                {"label": lbl, "delta_bytes": delta}
                for lbl, delta in self.always_on_deltas
            ],
            "entries": [asdict(e) for e in self.entries],
        }
