"""Blind candidate selection and anti-verdict experience reflection."""

from __future__ import annotations

import hashlib
import random
import re
from collections.abc import Iterable, Sequence
from dataclasses import dataclass, field

from . import prompts
from .context import assert_no_grader_verdicts
from .ledger import Ledger
from .spec import BenchSpec, ProposerProtocol, RunView
from .tree import Tree

_CHOICE_LINE_RE = re.compile(r"^\s*CHOICE\s*:\s*([A-Z0-9_]+)\s*$", re.IGNORECASE | re.MULTILINE)
_CHOICE_FENCE_RE = re.compile(
    r"```choice\s*\r?\n\s*([A-Z0-9_]+)\s*\r?\n\s*```", re.IGNORECASE
)
_TAG_LINE_RE = re.compile(r"^\s*([A-Z]{1,4}|KEEP_BASE)\s*$")
_TAG_BLOCK_RE = {
    "edits": re.compile(r"<edits>(.*?)</edits>", re.DOTALL | re.IGNORECASE),
    "experience": re.compile(r"<experience>(.*?)</experience>", re.DOTALL | re.IGNORECASE),
}


@dataclass(frozen=True)
class Selection:
    """Result of blind selection among anonymized candidate trees."""

    tag: str
    tree: Tree
    index: int
    rationale: str = ""
    id_map: dict[str, int] = field(default_factory=dict)
    kept_base: bool = False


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


def parse_choice(
    text: str,
    valid_tags: Iterable[str],
    *,
    allow_keep_base: bool = False,
) -> str:
    """Strictly parse CHOICE: <TAG>, ```choice``` fence, or standalone single-line tag."""
    valid = {t.upper(): t for t in valid_tags}
    if not valid:
        raise ValueError("valid_tags must not be empty")
    if allow_keep_base:
        valid["KEEP_BASE"] = "KEEP_BASE"

    for pat in (_CHOICE_LINE_RE, _CHOICE_FENCE_RE):
        matches = [m.group(1).upper() for m in pat.finditer(text)]
        if matches:
            unique = list(dict.fromkeys(matches))
            if len(unique) != 1:
                raise ValueError(f"Ambiguous choice tags {unique} in reply")
            tag = unique[0]
            if tag in valid:
                return valid[tag]
            raise ValueError(f"Chosen tag {tag!r} is not in valid tags {sorted(valid)}")

    lines = [ln.strip() for ln in text.splitlines() if ln.strip()]
    if len(lines) == 1:
        m = _TAG_LINE_RE.match(lines[0])
        if m:
            tag = m.group(1).upper()
            if tag in valid:
                return valid[tag]

    raise ValueError(f"Could not unambiguously parse choice from reply: {text!r}")


def parse_experience(text: str) -> dict[str, str]:
    """Parse reflection output (<edits>, <experience>, NO_ENTRY), rejecting grader verdicts."""
    assert_no_grader_verdicts(text)
    cleaned = text.strip()
    if not cleaned:
        raise ValueError("Experience reflection text must not be empty")

    if re.fullmatch(r"NO_ENTRY", cleaned, re.IGNORECASE) or re.search(
        r"^\s*NO_ENTRY\s*$", cleaned, re.MULTILINE | re.IGNORECASE
    ):
        return {"status": "no_entry", "summary": "", "confidence": "low"}

    result: dict[str, str] = {"status": "ok"}
    edits_m = _TAG_BLOCK_RE["edits"].search(cleaned)
    if edits_m:
        result["edits"] = edits_m.group(1).strip()

    exp_m = _TAG_BLOCK_RE["experience"].search(cleaned)
    body = exp_m.group(1).strip() if exp_m else cleaned

    for key in ("cue", "lesson", "evidence", "confidence"):
        km = re.search(rf"^\s*{key}\s*:\s*(.+)$", body, re.MULTILINE | re.IGNORECASE)
        if km:
            val = km.group(1).strip()
            result[key] = val.lower() if key == "confidence" else val

    if "confidence" not in result or result["confidence"] not in ("low", "medium", "high"):
        result["confidence"] = "medium"

    if "lesson" in result and "summary" not in result:
        result["summary"] = result["lesson"]
    elif "summary" not in result:
        result["summary"] = body

    return result


def select_final(
    spec: BenchSpec,
    candidates: list[Tree],
    proposer: ProposerProtocol,
    *,
    runs: Sequence[RunView] = (),
    candidate_runs: Sequence[Sequence[RunView]] | None = None,
    base_tree: Tree | None = None,
    base_runs: Sequence[RunView] | None = None,
    seed: str = "harness2",
    ledger: Ledger | None = None,
) -> Selection:
    """Run blind selection over *candidates* and return the winning Selection."""
    tagged, id_map = assign_ids(candidates, seed=seed)
    tagged_runs: dict[str, Sequence[RunView]] | None = None
    if candidate_runs is not None:
        tagged_runs = {}
        for tag, orig_idx in id_map.items():
            if orig_idx < len(candidate_runs):
                tagged_runs[tag] = candidate_runs[orig_idx]

    prompt = prompts.select(
        spec,
        tagged_candidates=tagged,
        runs=runs,
        candidate_runs=tagged_runs,
        base_tree=base_tree,
        base_runs=base_runs,
    )
    reply = proposer(prompt, stage="select")
    if ledger is not None:
        ledger.session(
            f"select:{seed}",
            kind="select",
            input_tokens=reply.input_tokens,
            output_tokens=reply.output_tokens,
            cost_usd=reply.cost_usd,
        )

    reply_text = reply.raw_text or reply.rationale
    allow_keep = base_tree is not None
    chosen_tag = parse_choice(reply_text, tagged.keys(), allow_keep_base=allow_keep)
    if chosen_tag == "KEEP_BASE":
        assert base_tree is not None
        return Selection(
            tag="KEEP_BASE",
            tree=dict(base_tree),
            index=-1,
            rationale=reply.rationale or reply.raw_text,
            id_map=id_map,
            kept_base=True,
        )

    return Selection(
        tag=chosen_tag,
        tree=tagged[chosen_tag],
        index=id_map[chosen_tag],
        rationale=reply.rationale or reply.raw_text,
        id_map=id_map,
        kept_base=False,
    )


def reflect_experience(
    spec: BenchSpec,
    before: Tree,
    after: Tree,
    proposer: ProposerProtocol,
    *,
    runs: Sequence[RunView] = (),
    ledger: Ledger | None = None,
) -> dict[str, str]:
    """Ask *proposer* to distill a reusable experience note from a before/after transition."""
    prompt = prompts.experience(spec, before=before, after=after, runs=runs)
    reply = proposer(prompt, stage="experience")
    if ledger is not None:
        ledger.session(
            "reflect:experience",
            kind="reflect",
            input_tokens=reply.input_tokens,
            output_tokens=reply.output_tokens,
            cost_usd=reply.cost_usd,
        )
    text = reply.raw_text or reply.rationale
    return parse_experience(text)
