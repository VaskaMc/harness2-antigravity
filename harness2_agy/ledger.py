"""Thread-safe cost and rollout/session budget ledger."""

from __future__ import annotations

import threading
from dataclasses import asdict, dataclass, field
from typing import Any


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


_AUX_SESSION_KINDS = frozenset({"repair", "select", "reflect"})
_ALL_SESSION_KINDS = frozenset({"propose"}) | _AUX_SESSION_KINDS


@dataclass(frozen=True)
class Entry:
    """Single recorded rollout or session call."""

    kind: str  # "rollout", "propose", "repair", "select", "reflect"
    label: str
    tokens: int = 0
    input_tokens: int = 0
    output_tokens: int = 0
    cost_usd: float = 0.0
    note: str = ""


@dataclass
class Ledger:
    """Tracks rollouts, proposer/aux sessions, token/USD caps, and always-on deltas."""

    k: int
    max_usd: float | None = None
    max_tokens: int | None = None
    entries: list[Entry] = field(default_factory=list)
    always_on_deltas: list[tuple[str, int]] = field(default_factory=list)
    _lock: threading.Lock = field(default_factory=threading.Lock, init=False, repr=False)

    def __post_init__(self) -> None:
        if self.k < 1:
            raise ValueError(f"k must be >= 1, got {self.k}")

    def _check_caps_locked(self) -> None:
        if self.max_usd is not None:
            total_usd = sum(e.cost_usd for e in self.entries)
            if total_usd > self.max_usd:
                raise BudgetError(
                    f"USD budget exceeded: {total_usd:.6f} > {self.max_usd:.6f}"
                )
        if self.max_tokens is not None:
            total_tok = sum(e.tokens + e.input_tokens + e.output_tokens for e in self.entries)
            if total_tok > self.max_tokens:
                raise BudgetError(
                    f"Token budget exceeded: {total_tok} > {self.max_tokens}"
                )

    def rollout(
        self,
        label: str,
        *,
        tokens: int = 0,
        cost_usd: float = 0.0,
        note: str = "",
    ) -> None:
        """Record a rollout entry under *label*."""
        with self._lock:
            self.entries.append(
                Entry(
                    kind="rollout",
                    label=label,
                    tokens=tokens,
                    cost_usd=cost_usd,
                    note=note,
                )
            )
            self._check_caps_locked()

    def session(
        self,
        label: str,
        *,
        kind: str = "propose",
        input_tokens: int = 0,
        output_tokens: int = 0,
        cost_usd: float = 0.0,
        note: str = "",
    ) -> None:
        """Record a proposer or auxiliary session entry under *label*."""
        if kind not in _ALL_SESSION_KINDS:
            raise ValueError(f"Unknown session kind {kind!r}; expected one of {sorted(_ALL_SESSION_KINDS)}")
        with self._lock:
            self.entries.append(
                Entry(
                    kind=kind,
                    label=label,
                    input_tokens=input_tokens,
                    output_tokens=output_tokens,
                    cost_usd=cost_usd,
                    note=note,
                )
            )
            self._check_caps_locked()

    def record_always_on_delta(self, label: str, delta_bytes: int) -> None:
        """Record a change in always-on rule bytes."""
        with self._lock:
            self.always_on_deltas.append((label, delta_bytes))

    @property
    def R(self) -> int:
        """Total number of recorded rollouts."""
        with self._lock:
            return sum(1 for e in self.entries if e.kind == "rollout")

    @property
    def P(self) -> int:
        """Total number of recorded primary proposer sessions (kind='propose')."""
        with self._lock:
            return sum(1 for e in self.entries if e.kind == "propose")

    @property
    def aux_sessions(self) -> int:
        """Total number of auxiliary sessions (repair/select/reflect)."""
        with self._lock:
            return sum(1 for e in self.entries if e.kind in _AUX_SESSION_KINDS)

    @property
    def total_sessions(self) -> int:
        """Total number of all sessions (propose + aux)."""
        with self._lock:
            return sum(1 for e in self.entries if e.kind in _ALL_SESSION_KINDS)

    @property
    def total_tokens(self) -> int:
        """Total tokens across all rollouts and sessions."""
        with self._lock:
            return sum(e.tokens + e.input_tokens + e.output_tokens for e in self.entries)

    @property
    def usd(self) -> float:
        """Total recorded USD spend."""
        with self._lock:
            return sum(e.cost_usd for e in self.entries)

    def assert_identity(self, k: int | None = None) -> None:
        """Verify no duplicate labels and exact 4*k rollouts / 3*k propose sessions.

        Duplicate labels are checked BEFORE counts so a duplicate-label failure
        is never masked by a count mismatch.
        """
        target_k = self.k if k is None else k
        with self._lock:
            rollout_labels = [e.label for e in self.entries if e.kind == "rollout"]
            if len(rollout_labels) != len(set(rollout_labels)):
                seen: set[str] = set()
                dups = [lbl for lbl in rollout_labels if lbl in seen or seen.add(lbl)]  # type: ignore[func-returns-value]
                raise BudgetError(f"Duplicate rollout labels: {dups}")

            propose_labels = [e.label for e in self.entries if e.kind == "propose"]
            if len(propose_labels) != len(set(propose_labels)):
                seen_p: set[str] = set()
                dups_p = [lbl for lbl in propose_labels if lbl in seen_p or seen_p.add(lbl)]  # type: ignore[func-returns-value]
                raise BudgetError(f"Duplicate session labels: {dups_p}")

            exp_r = expected_rollouts(target_k)
            exp_p = expected_sessions(target_k)
            r_count = len(rollout_labels)
            p_count = len(propose_labels)
            if r_count != exp_r:
                raise BudgetError(f"Expected {exp_r} rollouts (4*{target_k}), got {r_count}")
            if p_count != exp_p:
                raise BudgetError(f"Expected {exp_p} sessions (3*{target_k}), got {p_count}")

    def to_dict(self) -> dict[str, object]:
        """Serialize ledger state to a JSON-compatible dictionary."""
        with self._lock:
            r_count = sum(1 for e in self.entries if e.kind == "rollout")
            p_count = sum(1 for e in self.entries if e.kind == "propose")
            aux_count = sum(1 for e in self.entries if e.kind in _AUX_SESSION_KINDS)
            tot_tokens = sum(e.tokens + e.input_tokens + e.output_tokens for e in self.entries)
            tot_usd = sum(e.cost_usd for e in self.entries)
            return {
                "k": self.k,
                "max_usd": self.max_usd,
                "max_tokens": self.max_tokens,
                "R": r_count,
                "P": p_count,
                "aux_sessions": aux_count,
                "total_sessions": p_count + aux_count,
                "expected_R": expected_rollouts(self.k),
                "expected_P": expected_sessions(self.k),
                "total_tokens": tot_tokens,
                "usd": round(tot_usd, 6),
                "always_on_deltas": [
                    {"label": lbl, "delta_bytes": delta}
                    for lbl, delta in self.always_on_deltas
                ],
                "entries": [asdict(e) for e in self.entries],
            }

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> Ledger:
        """Restore a Ledger from a serialized dictionary produced by *to_dict*."""
        k_val = int(data.get("k", 1))
        max_usd_raw = data.get("max_usd")
        max_tok_raw = data.get("max_tokens")
        max_usd = float(max_usd_raw) if max_usd_raw is not None else None
        max_tokens = int(max_tok_raw) if max_tok_raw is not None else None

        entries: list[Entry] = []
        for raw_entry in data.get("entries", []):
            if not isinstance(raw_entry, dict):
                continue
            entries.append(
                Entry(
                    kind=str(raw_entry.get("kind", "rollout")),
                    label=str(raw_entry.get("label", "")),
                    tokens=int(raw_entry.get("tokens", 0)),
                    input_tokens=int(raw_entry.get("input_tokens", 0)),
                    output_tokens=int(raw_entry.get("output_tokens", 0)),
                    cost_usd=float(raw_entry.get("cost_usd", 0.0)),
                    note=str(raw_entry.get("note", "")),
                )
            )

        deltas: list[tuple[str, int]] = []
        for raw_delta in data.get("always_on_deltas", []):
            if isinstance(raw_delta, dict):
                deltas.append(
                    (str(raw_delta.get("label", "")), int(raw_delta.get("delta_bytes", 0)))
                )
            elif isinstance(raw_delta, (list, tuple)) and len(raw_delta) == 2:
                deltas.append((str(raw_delta[0]), int(raw_delta[1])))

        return cls(
            k=k_val,
            max_usd=max_usd,
            max_tokens=max_tokens,
            entries=entries,
            always_on_deltas=deltas,
        )
