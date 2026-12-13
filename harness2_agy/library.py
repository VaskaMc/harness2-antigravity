"""Persistent harness & experience library with pure-stdlib BM25 retrieval."""

from __future__ import annotations

import json
import math
import os
import re
import shutil
import threading
from collections import Counter
from collections.abc import Iterable
from contextlib import contextmanager
from pathlib import Path

from .context import assert_no_grader_verdicts, assert_tree_has_no_grader_verdicts
from .surface import ANTIGRAVITY_SURFACE, SurfaceSpec
from .tree import Tree, normalize_rel, read_tree, write_tree

_CONFIDENCE_RANK = {"low": 1, "medium": 2, "high": 3}
_CONFIDENCE_WEIGHT = {"low": 1.0, "medium": 1.5, "high": 2.0}
_TOKEN_RE = re.compile(r"[a-z0-9]+")
_STOPWORDS = frozenset(
    {
        "a",
        "an",
        "and",
        "are",
        "as",
        "at",
        "be",
        "by",
        "for",
        "from",
        "has",
        "in",
        "is",
        "it",
        "of",
        "on",
        "or",
        "that",
        "the",
        "to",
        "was",
        "were",
        "with",
    }
)


def slug(text: str) -> str:
    """Convert *text* into a filesystem-safe lowercase slug."""
    s = re.sub(r"[^a-z0-9]+", "-", text.lower()).strip("-")
    return s or "item"


def domain_dir(root: Path | str, domain: str) -> Path:
    """Return the directory path for *domain* under *root*."""
    return Path(root) / slug(domain)


def has_experience(entry: dict[str, object]) -> bool:
    """Return True if *entry* carries a non-empty experience record."""
    exp = entry.get("experience")
    if isinstance(exp, dict):
        if exp.get("status") == "no_entry":
            return False
        return bool(exp.get("summary") or exp.get("lesson") or any(exp.values()))
    if isinstance(exp, str):
        return bool(exp.strip())
    return False


def _tokenize(text: str) -> list[str]:
    return [tok for tok in _TOKEN_RE.findall(text.lower()) if tok not in _STOPWORDS]


def _atomic_write(path: Path, content: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(f".{path.name}.{threading.get_ident()}.tmp")
    tmp.write_text(content, encoding="utf-8")
    os.replace(tmp, path)


def _format_experience_md(meta: dict[str, object]) -> str:
    exp = meta.get("experience")
    lines = [
        f"# {meta.get('name', 'entry')}",
        "",
        f"- **ID**: `{meta.get('id', '')}`",
        f"- **Domain**: `{meta.get('domain', '')}`",
        f"- **Surface**: `{meta.get('surface', 'antigravity')}`",
        f"- **Confidence**: `{meta.get('confidence', 'medium')}`",
        "",
    ]
    if isinstance(exp, dict) and exp:
        for k in ("cue", "lesson", "evidence", "summary", "edits"):
            if exp.get(k):
                lines.append(f"## {k.capitalize()}")
                lines.append(str(exp[k]))
                lines.append("")
    elif isinstance(exp, str) and exp.strip():
        lines.append("## Lesson")
        lines.append(exp.strip())
        lines.append("")
    return "\n".join(lines)


class Library:
    """Thread-safe disk-backed store of validated harness trees and experience lessons."""

    def __init__(self, root: Path | str) -> None:
        self.root = Path(root)
        self.root.mkdir(parents=True, exist_ok=True)
        self.index_path = self.root / "index.json"
        self.lock_path = self.root / ".library.lock"
        self._lock = threading.Lock()

    @contextmanager
    def _locked(self):
        with self._lock:
            self.root.mkdir(parents=True, exist_ok=True)
            self.lock_path.touch(exist_ok=True)
            yield

    def _load_index(self) -> list[dict[str, object]]:
        if not self.index_path.exists():
            return []
        data = json.loads(self.index_path.read_text(encoding="utf-8"))
        return data if isinstance(data, list) else []

    def _save_index(self, items: list[dict[str, object]]) -> None:
        _atomic_write(self.index_path, json.dumps(items, indent=2, sort_keys=True))
        self._write_domain_indexes(items)

    def _write_domain_indexes(self, items: list[dict[str, object]]) -> None:
        by_domain: dict[str, list[dict[str, object]]] = {}
        for item in items:
            dslug = str(item.get("domain_slug") or slug(str(item.get("domain", "default"))))
            by_domain.setdefault(dslug, []).append(item)
        for dslug, d_items in by_domain.items():
            lines = [f"# {dslug} Harness Library", ""]
            for e in sorted(d_items, key=lambda x: str(x.get("id", ""))):
                exp = e.get("experience", {})
                cue = ""
                if isinstance(exp, dict):
                    cue = str(exp.get("cue") or exp.get("summary") or "")
                elif isinstance(exp, str):
                    cue = exp
                lines.append(
                    f"- `{e.get('id')}` (confidence={e.get('confidence', 'medium')}): {cue[:140]}"
                )
            _atomic_write(self.root / dslug / "INDEX.md", "\n".join(lines) + "\n")

    def add(
        self,
        domain: str,
        name: str,
        tree: Tree,
        *,
        surface: SurfaceSpec = ANTIGRAVITY_SURFACE,
        experience: dict[str, str] | str | None = None,
        confidence: str = "medium",
        metadata: dict[str, object] | None = None,
    ) -> dict[str, object]:
        """Persist a sanitized harness *tree* and optional *experience* under *domain*."""
        conf = confidence.lower()
        if conf not in _CONFIDENCE_RANK:
            raise ValueError(f"Invalid confidence {confidence!r}; expected low/medium/high")

        assert_tree_has_no_grader_verdicts(tree)
        if isinstance(experience, str):
            assert_no_grader_verdicts(experience)
        elif isinstance(experience, dict):
            for v in experience.values():
                assert_no_grader_verdicts(str(v))

        dom_slug = slug(domain)
        entry_id = f"{dom_slug}/{slug(name)}"
        with self._locked():
            entry_path = self.root / dom_slug / slug(name)
            tree_path = entry_path / "tree"
            if tree_path.exists():
                shutil.rmtree(tree_path)
            write_tree(tree, tree_path, surface)

            meta: dict[str, object] = {
                "id": entry_id,
                "domain": domain,
                "domain_slug": dom_slug,
                "name": name,
                "surface": surface.name,
                "confidence": conf,
                "experience": experience or {},
                "files": sorted(tree.keys()),
                "metadata": metadata or {},
                "verified_count": 0,
                "rejected_count": 0,
            }
            entry_path.mkdir(parents=True, exist_ok=True)
            _atomic_write(entry_path / "meta.json", json.dumps(meta, indent=2, sort_keys=True))
            _atomic_write(entry_path / "EXPERIENCE.md", _format_experience_md(meta))

            items = [e for e in self._load_index() if e.get("id") != entry_id]
            items.append(meta)
            items.sort(key=lambda e: str(e.get("id", "")))
            self._save_index(items)
            return meta

    def entries(self, domain: str | None = None) -> list[dict[str, object]]:
        """Return all indexed entries, optionally filtered by *domain*."""
        with self._locked():
            items = self._load_index()
        if domain is None:
            return items
        dom_slug = slug(domain)
        return [
            e
            for e in items
            if e.get("domain") == domain or e.get("domain_slug") == dom_slug
        ]

    def context_dir(self, entry_id: str, *, domain: str | None = None) -> Path:
        """Validate *entry_id* against path traversal and return its on-disk directory."""
        root_res = self.root.resolve()
        if "/" in entry_id or "\\" in entry_id:
            rel = normalize_rel(entry_id)
            target = (root_res / rel).resolve()
        elif domain is not None:
            target = (domain_dir(root_res, domain) / slug(entry_id)).resolve()
        else:
            rel = normalize_rel(entry_id)
            found: Path | None = None
            for entry in self._load_index():
                if entry.get("name") == entry_id or entry.get("id") == rel:
                    found = (root_res / normalize_rel(str(entry["id"]))).resolve()
                    break
            if found is None:
                raise KeyError(f"Entry {entry_id!r} not found")
            target = found

        if not target.is_relative_to(root_res) or target == root_res:
            raise ValueError(f"Entry path escapes library root: {entry_id!r}")
        return target

    def tree_of(
        self,
        entry_id: str,
        *,
        domain: str | None = None,
        surface: SurfaceSpec = ANTIGRAVITY_SURFACE,
    ) -> Tree:
        """Load and return the Tree for *entry_id*."""
        cdir = self.context_dir(entry_id, domain=domain)
        tree_path = cdir / "tree"
        if not tree_path.exists():
            raise KeyError(f"Tree for entry {entry_id!r} not found at {tree_path}")
        return read_tree(tree_path, surface)

    def forget(self, entry_id: str, *, domain: str | None = None) -> bool:
        """Safely remove *entry_id* from disk and index; return True if removed."""
        with self._locked():
            try:
                cdir = self.context_dir(entry_id, domain=domain)
            except KeyError:
                return False
            root_res = self.root.resolve()
            if not cdir.resolve().is_relative_to(root_res) or cdir.resolve() == root_res:
                raise ValueError(f"Refusing to delete path outside library root: {cdir}")
            if cdir.exists():
                shutil.rmtree(cdir)
            items = self._load_index()
            rel_id = cdir.resolve().relative_to(root_res).as_posix()
            new_items = [e for e in items if e.get("id") != rel_id and e.get("id") != entry_id]
            removed = len(new_items) != len(items)
            self._save_index(new_items)
            return removed

    def retain(self, domain: str, keep_ids: Iterable[str]) -> list[str]:
        """Keep only *keep_ids* within *domain* and forget all other entries."""
        keep = set(keep_ids)
        removed: list[str] = []
        for entry in self.entries(domain):
            eid = str(entry.get("id", ""))
            ename = str(entry.get("name", ""))
            if eid not in keep and ename not in keep and self.forget(eid):
                removed.append(eid)
        return removed

    def rebuild_index(self) -> list[dict[str, object]]:
        """Rebuild index.json and per-domain INDEX.md by scanning meta.json files."""
        with self._locked():
            items: list[dict[str, object]] = []
            for meta_path in sorted(self.root.glob("*/*/meta.json")):
                data = json.loads(meta_path.read_text(encoding="utf-8"))
                if isinstance(data, dict):
                    items.append(data)
            items.sort(key=lambda e: str(e.get("id", "")))
            self._save_index(items)
            return items

    def record_feedback(self, entry_id: str, *, verified: bool) -> dict[str, object]:
        """Record verification feedback on *entry_id* to adjust future retrieval ranking."""
        with self._locked():
            cdir = self.context_dir(entry_id)
            meta_path = cdir / "meta.json"
            if not meta_path.exists():
                raise KeyError(f"Metadata for {entry_id!r} not found")
            meta = json.loads(meta_path.read_text(encoding="utf-8"))
            if verified:
                meta["verified_count"] = int(meta.get("verified_count", 0)) + 1
            else:
                meta["rejected_count"] = int(meta.get("rejected_count", 0)) + 1
            _atomic_write(meta_path, json.dumps(meta, indent=2, sort_keys=True))

            items = self._load_index()
            updated = [meta if e.get("id") == meta.get("id") else e for e in items]
            self._save_index(updated)
            return meta

    def query(
        self,
        task_text: str,
        *,
        top_k: int = 5,
        min_confidence: str = "low",
        domain: str | None = None,
    ) -> list[dict[str, object]]:
        """Rank entries using pure-stdlib BM25 + confidence/feedback weighting."""
        if top_k < 0:
            raise ValueError(f"top_k must be >= 0, got {top_k}")
        if top_k == 0:
            return []
        min_conf = min_confidence.lower()
        if min_conf not in _CONFIDENCE_RANK:
            raise ValueError(f"Invalid min_confidence {min_confidence!r}")
        min_rank = _CONFIDENCE_RANK[min_conf]
        q_tokens = _tokenize(task_text)
        if not q_tokens:
            return []

        candidates: list[tuple[dict[str, object], list[str]]] = []
        for entry in self.entries(domain):
            conf = str(entry.get("confidence", "medium")).lower()
            if _CONFIDENCE_RANK.get(conf, 0) < min_rank:
                continue
            exp = entry.get("experience", "")
            exp_text = json.dumps(exp, sort_keys=True) if isinstance(exp, dict) else str(exp)
            doc_text = " ".join(
                [
                    str(entry.get("domain", "")),
                    str(entry.get("name", "")),
                    exp_text,
                    " ".join(str(f) for f in entry.get("files", [])),  # type: ignore[union-attr]
                ]
            )
            candidates.append((entry, _tokenize(doc_text)))

        if not candidates:
            return []

        n_docs = len(candidates)
        avg_dl = sum(len(toks) for _, toks in candidates) / n_docs or 1.0
        df: Counter[str] = Counter()
        for _, toks in candidates:
            for t in set(toks):
                df[t] += 1

        k1 = 1.5
        b = 0.75
        scored: list[tuple[float, str, dict[str, object]]] = []
        for entry, toks in candidates:
            if not toks:
                continue
            tf = Counter(toks)
            dl = len(toks)
            bm25 = 0.0
            for qt in set(q_tokens):
                freq = tf.get(qt, 0)
                if freq == 0:
                    continue
                doc_freq = df[qt]
                idf = math.log((n_docs - doc_freq + 0.5) / (doc_freq + 0.5) + 1.0)
                denom = freq + k1 * (1.0 - b + b * dl / avg_dl)
                bm25 += idf * (freq * (k1 + 1.0)) / denom

            if bm25 <= 0.0:
                continue

            conf = str(entry.get("confidence", "medium")).lower()
            weight = _CONFIDENCE_WEIGHT.get(conf, 1.0)
            v_cnt = int(entry.get("verified_count", 0))  # type: ignore[arg-type]
            r_cnt = int(entry.get("rejected_count", 0))  # type: ignore[arg-type]
            fb_mult = max(0.1, 1.0 + 0.1 * v_cnt - 0.15 * r_cnt)
            score = bm25 * weight * fb_mult
            scored.append((score, str(entry.get("id", "")), entry))

        scored.sort(key=lambda item: (-item[0], item[1]))
        return [item[2] for item in scored[:top_k]]
