"""Proposer wrappers: env scrubbing, reply parsing, disk caching, subprocess, and stdlib HTTP."""

from __future__ import annotations

import hashlib
import json
import os
import re
import subprocess
import time
import urllib.error
import urllib.request
from pathlib import Path
from typing import Any

from ._io import atomic_write_json
from .spec import ProposerProtocol, ProposerReply
from .tree import Tree, normalize_rel

_SECRET_ENV_RE = re.compile(
    r"(?:^|_)(?:KEY|TOKEN|SECRET|PASSWORD|PASSWD|CREDENTIAL|AUTH|API_KEY|BEARER)(?:$|_)",
    re.IGNORECASE,
)
_JSON_FENCE_RE = re.compile(r"```(?:json)?\s*\r?\n(.*?)\r?\n```", re.DOTALL | re.IGNORECASE)
_FILE_BLOCK_RE = re.compile(
    r'<file\s+path=["\']([^"\']+)["\']\s*>\r?\n?(.*?)</file>',
    re.DOTALL | re.IGNORECASE,
)


def scrub_env(extra_strip: tuple[str, ...] = ()) -> dict[str, str]:
    """Return a copy of os.environ with secret/credential variables stripped."""
    strip_set = {k.upper() for k in extra_strip}
    cleaned: dict[str, str] = {}
    for k, v in os.environ.items():
        if k.upper() in strip_set or _SECRET_ENV_RE.search(k):
            continue
        cleaned[k] = v
    return cleaned


def parse_tree_from_reply(text: str, base_tree: Tree | None = None) -> Tree:
    """Extract a normalized Tree from JSON `{"tree": {...}}` or `<file path="...">` blocks."""
    extracted: Tree = {}

    file_matches = list(_FILE_BLOCK_RE.finditer(text))
    if file_matches:
        for m in file_matches:
            rel = normalize_rel(m.group(1))
            extracted[rel] = m.group(2)
    else:
        candidates = [text.strip()]
        candidates.extend(m.group(1).strip() for m in _JSON_FENCE_RE.finditer(text))
        parsed_tree: dict[object, object] | None = None
        for cand in candidates:
            if not cand:
                continue
            try:
                obj = json.loads(cand)
            except json.JSONDecodeError:
                continue
            if isinstance(obj, dict) and isinstance(obj.get("tree"), dict):
                parsed_tree = obj["tree"]
                break
        if parsed_tree is None:
            raise ValueError("Reply does not contain a valid JSON 'tree' or <file> blocks")
        for raw_path, content in parsed_tree.items():
            if not isinstance(raw_path, str) or not isinstance(content, str):
                raise TypeError("Tree entries must map string paths to string contents")
            rel = normalize_rel(raw_path)
            extracted[rel] = content

    if base_tree is not None:
        merged = {normalize_rel(k): v for k, v in base_tree.items()}
        merged.update(extracted)
        return merged
    return extracted


def _reply_from_dict(data: dict[str, Any], raw_text: str = "") -> ProposerReply:
    return ProposerReply(
        tree=dict(data.get("tree", {})),
        raw_text=str(data.get("raw_text", raw_text)),
        rationale=str(data.get("rationale", "")),
        input_tokens=int(data.get("input_tokens", 0)),
        output_tokens=int(data.get("output_tokens", 0)),
        cost_usd=float(data.get("cost_usd", 0.0)),
    )


def _reply_from_text_usage(text: str, in_tok: int, out_tok: int) -> ProposerReply:
    try:
        tree = parse_tree_from_reply(text)
    except ValueError:
        tree = {}
    return ProposerReply(
        tree=tree,
        raw_text=text,
        rationale=text,
        input_tokens=in_tok,
        output_tokens=out_tok,
    )


class CachingProposer:
    """Deterministic SHA-256 disk cache wrapper around any ProposerProtocol."""

    def __init__(self, inner: ProposerProtocol, cache_dir: Path | str) -> None:
        self.inner = inner
        self.cache_dir = Path(cache_dir)
        self.cache_dir.mkdir(parents=True, exist_ok=True)

    def _inner_identity(self) -> str:
        cls_name = type(self.inner).__qualname__
        model = getattr(self.inner, "model", "")
        endpoint = getattr(self.inner, "endpoint", "")
        provider = getattr(self.inner, "provider", "")
        command = getattr(self.inner, "command", "")
        return f"{cls_name}|{provider}|{model}|{endpoint}|{command}"

    def _cache_path(
        self,
        prompt: str,
        stage: str,
        context_dir: Path | None = None,
    ) -> Path:
        ctx_str = str(context_dir) if context_dir is not None else ""
        key_material = f"{self._inner_identity()}\0{stage}\0{ctx_str}\0{prompt}"
        digest = hashlib.sha256(key_material.encode()).hexdigest()
        return self.cache_dir / f"{digest}.json"

    def __call__(
        self,
        prompt: str,
        *,
        stage: str = "",
        context_dir: Path | None = None,
    ) -> ProposerReply:
        cpath = self._cache_path(prompt, stage, context_dir)
        if cpath.exists():
            data = json.loads(cpath.read_text(encoding="utf-8"))
            if isinstance(data, dict):
                return _reply_from_dict(data)

        reply = self.inner(prompt, stage=stage, context_dir=context_dir)
        payload = {
            "stage": stage,
            "tree": reply.tree,
            "raw_text": reply.raw_text,
            "rationale": reply.rationale,
            "input_tokens": reply.input_tokens,
            "output_tokens": reply.output_tokens,
            "cost_usd": reply.cost_usd,
        }
        atomic_write_json(cpath, payload)
        return reply


class SubprocessProposer:
    """Proposer backed by an external CLI command receiving prompt on stdin."""

    def __init__(
        self,
        command: list[str] | tuple[str, ...],
        *,
        timeout: float = 120.0,
        scrub: bool = True,
    ) -> None:
        if not command:
            raise ValueError("command must not be empty")
        self.command = list(command)
        self.timeout = timeout
        self.scrub = scrub

    def __call__(
        self,
        prompt: str,
        *,
        stage: str = "",
        context_dir: Path | None = None,
    ) -> ProposerReply:
        env = scrub_env() if self.scrub else dict(os.environ)
        env["HARNESS2_STAGE"] = stage
        if context_dir is not None:
            env["HARNESS2_CONTEXT_DIR"] = str(context_dir)

        proc = subprocess.run(
            self.command,
            input=prompt,
            capture_output=True,
            text=True,
            encoding="utf-8",
            timeout=self.timeout,
            env=env,
            check=False,
        )
        if proc.returncode != 0:
            raise RuntimeError(
                f"SubprocessProposer failed (exit={proc.returncode}): {proc.stderr.strip()}"
            )
        raw = proc.stdout.strip()
        try:
            data = json.loads(raw)
        except json.JSONDecodeError:
            return ProposerReply(tree={}, raw_text=raw, rationale=raw)

        if isinstance(data, dict):
            return _reply_from_dict(data, raw_text=raw)
        raise RuntimeError("SubprocessProposer JSON output must be an object")


_SUPPORTED_PROVIDERS = frozenset({"custom", "gemini", "openai", "anthropic"})


class StdlibHttpProposer:
    """Pure-stdlib HTTP JSON proposer supporting custom, Gemini, OpenAI, and Anthropic endpoints."""

    def __init__(
        self,
        endpoint: str,
        *,
        model: str,
        provider: str = "custom",
        api_key_env: str = "GEMINI_API_KEY",
        timeout: float = 60.0,
        max_retries: int = 2,
    ) -> None:
        prov = provider.strip().lower()
        if prov not in _SUPPORTED_PROVIDERS:
            raise ValueError(
                f"Unsupported provider {provider!r}; expected one of {sorted(_SUPPORTED_PROVIDERS)}"
            )
        self.endpoint = endpoint
        self.model = model
        self.provider = prov
        self.api_key_env = api_key_env
        self.timeout = timeout
        self.max_retries = max_retries

    def _build_request(
        self,
        prompt: str,
        stage: str,
        context_dir: Path | None,
    ) -> tuple[bytes, dict[str, str]]:
        headers = {"Content-Type": "application/json"}
        api_key = os.environ.get(self.api_key_env, "")

        if self.provider == "gemini":
            if api_key:
                headers["x-goog-api-key"] = api_key
            payload: dict[str, object] = {
                "contents": [{"parts": [{"text": prompt}]}],
            }
        elif self.provider == "openai":
            if api_key:
                headers["Authorization"] = f"Bearer {api_key}"
            payload = {
                "model": self.model,
                "messages": [{"role": "user", "content": prompt}],
            }
        elif self.provider == "anthropic":
            if api_key:
                headers["x-api-key"] = api_key
            headers["anthropic-version"] = "2023-06-01"
            payload = {
                "model": self.model,
                "max_tokens": 4096,
                "messages": [{"role": "user", "content": prompt}],
            }
        else:
            if api_key:
                headers["Authorization"] = f"Bearer {api_key}"
            payload = {
                "model": self.model,
                "stage": stage,
                "prompt": prompt,
                "context_dir": str(context_dir) if context_dir is not None else None,
            }
        return json.dumps(payload).encode("utf-8"), headers

    def _parse_response(self, raw: str) -> ProposerReply:
        data = json.loads(raw)
        if self.provider == "gemini":
            parts = data["candidates"][0]["content"]["parts"]
            text = "".join(str(p.get("text", "")) for p in parts)
            usage = data.get("usageMetadata", {})
            return _reply_from_text_usage(
                text,
                int(usage.get("promptTokenCount", 0)),
                int(usage.get("candidatesTokenCount", 0)),
            )

        if self.provider == "openai":
            text = str(data["choices"][0]["message"]["content"])
            usage = data.get("usage", {})
            return _reply_from_text_usage(
                text,
                int(usage.get("prompt_tokens", 0)),
                int(usage.get("completion_tokens", 0)),
            )

        if self.provider == "anthropic":
            blocks = data.get("content", [])
            text = "".join(
                str(b.get("text", ""))
                for b in blocks
                if isinstance(b, dict) and b.get("type", "text") == "text"
            )
            usage = data.get("usage", {})
            return _reply_from_text_usage(
                text,
                int(usage.get("input_tokens", 0)),
                int(usage.get("output_tokens", 0)),
            )

        return _reply_from_dict(data, raw_text=raw)

    def __call__(
        self,
        prompt: str,
        *,
        stage: str = "",
        context_dir: Path | None = None,
    ) -> ProposerReply:
        body, headers = self._build_request(prompt, stage, context_dir)
        last_err: Exception | None = None
        for attempt in range(self.max_retries + 1):
            req = urllib.request.Request(
                self.endpoint, data=body, headers=headers, method="POST"
            )
            try:
                with urllib.request.urlopen(req, timeout=self.timeout) as resp:
                    raw = resp.read().decode("utf-8")
                return self._parse_response(raw)
            except (urllib.error.URLError, TimeoutError, json.JSONDecodeError, KeyError, IndexError) as exc:
                last_err = exc
                if attempt < self.max_retries:
                    time.sleep(0.1 * (attempt + 1))

        raise RuntimeError(
            f"StdlibHttpProposer failed after {self.max_retries + 1} attempts: {last_err}"
        )
