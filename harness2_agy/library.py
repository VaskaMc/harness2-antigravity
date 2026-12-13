"""Persistent harness & experience library with deterministic token-overlap query."""

from __future__ import annotations

import json
import re
import shutil
from pathlib import Path
from typing import Iterable

from .surface import ANTIGRAVITY_SURFACE, SurfaceSpec
from .tree import Tree, read_tree, write_tree

_CONFIDENCE_RANK = {"low": 1, "medium": 2, "high": 3}
_CONFIDENCE_WEIGHT = {"low": 1.0, "medium": 1.5, "high": 2.0}
_TOKEN_RE = re.compile(r"[a-z0-9]+")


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
        return bool(exp.get("summary") or any(exp.values()))
    if isinstance(exp, str):
        return bool(exp.strip())
    return False


def _tokenize(text: str) -> set[str]:
    return set(_TOKEN_RE.findall(text.lower()))


class Library:
    """Disk-backed store of validated harness trees and experience lessons."""

    def __init__(self, root: Path | str) -> None:
        self.root = Path(root)
        self.root.mkdir(parents=True, exist_ok=True)
        self.index_path = self.root / "index.json"

    def _load_index(self) -> list[dict[str, object]]:
        if not self.index_path.exists():
            return []
        data = json.loads(self.index_path.read_text(encoding="utf-8"))
        return data if isinstance(data, list) else []

    def _save_index(self, items: list[dict[str, object]]) -> None:
        self.index_path.write_text(
            json.dumps(items, indent=2, sort_keys=True),
            encoding="utf-8",
        )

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
        """Persist a harness *tree* and optional *experience* under *domain*."""
        conf = confidence.lower()
        if conf not in _CONFIDENCE_RANK:
            raise ValueError(f"Invalid confidence {confidence!r}; expected low/medium/high")

        dom_slug = slug(domain)
        entry_id = f"{dom_slug}/{slug(name)}"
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
        }
        entry_path.mkdir(parents=True, exist_ok=True)
        (entry_path / "meta.json").write_text(
            json.dumps(meta, indent=2, sort_keys=True),
            encoding="utf-8",
        )

        items = [e for e in self._load_index() if e.get("id") != entry_id]
        items.append(meta)
        items.sort(key=lambda e: str(e.get("id", "")))
        self._save_index(items)
        return meta

    def entries(self, domain: str | None = None) -> list[dict[str, object]]:
        """Return all indexed entries, optionally filtered by *domain*."""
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
        """Return the on-disk directory for *entry_id*."""
        if "/" in entry_id:
            return self.root / entry_id
        if domain is not None:
            return domain_dir(self.root, domain) / slug(entry_id)
        for entry in self._load_index():
            if entry.get("name") == entry_id or entry.get("id") == entry_id:
                return self.root / str(entry["id"])
        raise KeyError(f"Entry {entry_id!r} not found")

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
        """Remove *entry_id* from disk and index; return True if removed."""
        try:
            cdir = self.context_dir(entry_id, domain=domain)
        except KeyError:
            return False
        if cdir.exists():
            shutil.rmtree(cdir)
        items = self._load_index()
        rel_id = cdir.relative_to(self.root).as_posix()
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
            if eid not in keep and ename not in keep:
                if self.forget(eid):
                    removed.append(eid)
        return removed

    def rebuild_index(self) -> list[dict[str, object]]:
        """Rebuild index.json by scanning meta.json files under *self.root*."""
        items: list[dict[str, object]] = []
        for meta_path in sorted(self.root.glob("*/*/meta.json")):
            data = json.loads(meta_path.read_text(encoding="utf-8"))
            if isinstance(data, dict):
                items.append(data)
        items.sort(key=lambda e: str(e.get("id", "")))
        self._save_index(items)
        return items

    def query(
        self,
        task_text: str,
        *,
        top_k: int = 5,
        min_confidence: str = "low",
        domain: str | None = None,
    ) -> list[dict[str, object]]:
        """Rank entries by deterministic token overlap weighted by confidence."""
        min_conf = min_confidence.lower()
        if min_conf not in _CONFIDENCE_RANK:
            raise ValueError(f"Invalid min_confidence {min_confidence!r}")
        min_rank = _CONFIDENCE_RANK[min_conf]
        query_tokens = _tokenize(task_text)

        scored: list[tuple[float, str, dict[str, object]]] = []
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
            doc_tokens = _tokenize(doc_text)
            if not query_tokens or not doc_tokens:
                overlap = 0.0
            else:
                overlap = len(query_tokens & doc_tokens) / len(query_tokens)

            weight = _CONFIDENCE_WEIGHT.get(conf, 1.0)
            score = overlap * weight
            scored.append((score, str(entry.get("id", "")), entry))

        scored.sort(key=lambda item: (-item[0], item[1]))
        return [item[2] for item in scored[:top_k]]
