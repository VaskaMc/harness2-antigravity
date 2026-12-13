"""Blind candidate selection and anti-verdict experience reflection."""

from __future__ import annotations

import hashlib
import random
import re
from collections.abc import Iterable
from dataclasses import dataclass, field

from . import prompts
from .context import assert_no_grader_verdicts
from .spec import BenchSpec, ProposerProtocol, RunView
from .tree import Tree

_CHOICE_RE = re.compile(r"\bCHOICE\s*:\s*([A-Z]+)\b", re.IGNORECASE)


@dataclass(frozen=True)
class Selection:
    """Result of blind selection among anonymized candidate trees."""

    tag: str
    tree: Tree
    index: int
    rationale: str = ""
    id_map: dict[str, int] = field(default_factory=dict)


def _tag_for_index(idx: int) -> str:
    """Convert 0-based index to spreadsheet-style label A..Z, AA.."""
    chars: list[str] = []
    n = idx
    while True:
        chars.append(chr(ord("A") + (n % 26)))
        n = (n // 26) - 1
        if n < 0:
            break
    return "".join(reversed(chars))


def assign_ids(
    candidates: list[Tree], *, seed: str = "harness2"
) -> tuple[dict[str, Tree], dict[str, int]]:
    """Deterministically shuffle *candidates* with SHA-1(seed) and assign A..Z, AA.. tags."""
    if not candidates:
        raise ValueError("candidates must not be empty")
    digest = hashlib.sha1(seed.encode("utf-8")).digest()
    rng = random.Random(int.from_bytes(digest, "big"))
    indices = list(range(len(candidates)))
    rng.shuffle(indices)

    tagged: dict[str, Tree] = {}
    id_map: dict[str, int] = {}
    for pos, orig_idx in enumerate(indices):
        tag = _tag_for_index(pos)
        tagged[tag] = candidates[orig_idx]
        id_map[tag] = orig_idx
    return tagged, id_map


def parse_choice(text: str, valid_tags: Iterable[str]) -> str:
    """Extract the chosen candidate tag from *text*, validating against *valid_tags*."""
    valid = {t.upper(): t for t in valid_tags}
    if not valid:
        raise ValueError("valid_tags must not be empty")

    m = _CHOICE_RE.search(text)
    if m:
        tag = m.group(1).upper()
        if tag in valid:
            return valid[tag]
        raise ValueError(f"Chosen tag {tag!r} is not in valid tags {sorted(valid)}")

    tokens = [tok.upper() for tok in re.findall(r"\b[A-Z]{1,4}\b", text)]
    matched = [valid[t] for t in tokens if t in valid]
    unique_matched = list(dict.fromkeys(matched))
    if len(unique_matched) == 1:
        return unique_matched[0]
    raise ValueError(f"Could not unambiguously parse choice from reply: {text!r}")


def parse_experience(text: str) -> dict[str, str]:
    """Parse reflection output into structured experience fields, rejecting grader verdicts."""
    assert_no_grader_verdicts(text)
    cleaned = text.strip()
    if not cleaned:
        raise ValueError("Experience reflection text must not be empty")

    confidence = "medium"
    m_conf = re.search(r"\bconfidence\s*:\s*(low|medium|high)\b", cleaned, re.IGNORECASE)
    if m_conf:
        confidence = m_conf.group(1).lower()

    return {
        "summary": cleaned,
        "confidence": confidence,
    }


def select_final(
    spec: BenchSpec,
    candidates: list[Tree],
    proposer: ProposerProtocol,
    *,
    runs: list[RunView] = (),
    seed: str = "harness2",
) -> Selection:
    """Run blind selection over *candidates* and return the winning Selection."""
    tagged, id_map = assign_ids(candidates, seed=seed)
    prompt = prompts.select(spec, tagged_candidates=tagged, runs=list(runs))
    reply = proposer(prompt, stage="select")
    reply_text = reply.raw_text or reply.rationale
    chosen_tag = parse_choice(reply_text, tagged.keys())
    return Selection(
        tag=chosen_tag,
        tree=tagged[chosen_tag],
        index=id_map[chosen_tag],
        rationale=reply.rationale or reply.raw_text,
        id_map=id_map,
    )


def reflect_experience(
    spec: BenchSpec,
    before: Tree,
    after: Tree,
    proposer: ProposerProtocol,
    *,
    runs: list[RunView] = (),
) -> dict[str, str]:
    """Ask *proposer* to distill a reusable experience note from a before/after transition."""
    prompt = prompts.experience(spec, before=before, after=after, runs=list(runs))
    reply = proposer(prompt, stage="experience")
    text = reply.raw_text or reply.rationale
    return parse_experience(text)
