"""Core specifications, protocols, and run/proposer data structures."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Protocol, runtime_checkable

from .surface import ANTIGRAVITY_SURFACE, SurfaceSpec
from .tree import Tree

_FORBIDDEN_PROMPT_TERMS = ("benchmark", "evaluation", "grader", "rubric", "score")


@dataclass(frozen=True)
class BenchPrompts:
    """Domain prompts and guidance, validated to exclude grader/benchmark terms."""

    work: str
    inv_levers: str
    dom_levers: str
    yardstick: str
    domain_guidance: str = ""
    selection_checks: str = ""

    def __post_init__(self) -> None:
        fields_to_check = (
            ("work", self.work),
            ("inv_levers", self.inv_levers),
            ("dom_levers", self.dom_levers),
            ("yardstick", self.yardstick),
            ("domain_guidance", self.domain_guidance),
            ("selection_checks", self.selection_checks),
        )
        for fname, value in fields_to_check:
            lowered = value.lower()
            for term in _FORBIDDEN_PROMPT_TERMS:
                if term in lowered:
                    raise ValueError(
                        f"BenchPrompts.{fname} must not contain forbidden term {term!r}"
                    )


@dataclass(frozen=True)
class BenchSpec:
    """Specification of a target domain/workload for harness evolution."""

    name: str
    domain: str
    prompts: BenchPrompts
    tasks: tuple[object, ...] = ()
    surface: SurfaceSpec = ANTIGRAVITY_SURFACE
    metadata: dict[str, object] = field(default_factory=dict)


@dataclass(frozen=True)
class RunView:
    """Sanitized view of a single rollout execution."""

    task_id: str
    prompt: str
    output: str = ""
    trace: str = ""
    passed: bool | None = None
    error: str = ""
    tool_calls: int = 0
    tokens: int = 0
    latency_s: float = 0.0
    metadata: dict[str, object] = field(default_factory=dict)


@dataclass(frozen=True)
class ProposerReply:
    """Output of a proposer invocation."""

    tree: Tree
    raw_text: str = ""
    rationale: str = ""
    input_tokens: int = 0
    output_tokens: int = 0
    cost_usd: float = 0.0


@runtime_checkable
class ProposerProtocol(Protocol):
    """Callable protocol for LLM/proposer backends."""

    def __call__(self, prompt: str, *, stage: str = "") -> ProposerReply:
        """Execute *prompt* for *stage* and return a ProposerReply."""
        ...


@runtime_checkable
class TaskAdapter(Protocol):
    """Adapter protocol for running a domain task against a candidate Tree."""

    def run(self, task: object, tree: Tree, *, seed: int = 0) -> RunView:
        """Run *task* using *tree* and return a RunView."""
        ...
