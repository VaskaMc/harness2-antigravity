"""Proposer wrappers: env scrubbing, disk caching, subprocess, and stdlib HTTP."""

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

from .spec import ProposerProtocol, ProposerReply

_SECRET_ENV_RE = re.compile(
    r"(?:^|_)(?:KEY|TOKEN|SECRET|PASSWORD|PASSWD|CREDENTIAL|AUTH|API_KEY|BEARER)(?:$|_)",
    re.IGNORECASE,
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


class CachingProposer:
    """Deterministic SHA-256 disk cache wrapper around any ProposerProtocol."""

    def __init__(self, inner: ProposerProtocol, cache_dir: Path | str) -> None:
        self.inner = inner
        self.cache_dir = Path(cache_dir)
        self.cache_dir.mkdir(parents=True, exist_ok=True)

    def _cache_path(self, prompt: str, stage: str) -> Path:
        digest = hashlib.sha256(f"{stage}\0{prompt}".encode()).hexdigest()
        return self.cache_dir / f"{digest}.json"

    def __call__(
        self,
        prompt: str,
        *,
        stage: str = "",
        context_dir: Path | None = None,
    ) -> ProposerReply:
        cpath = self._cache_path(prompt, stage)
        if cpath.exists():
            data = json.loads(cpath.read_text(encoding="utf-8"))
            return ProposerReply(
                tree=dict(data.get("tree", {})),
                raw_text=str(data.get("raw_text", "")),
                rationale=str(data.get("rationale", "")),
                input_tokens=int(data.get("input_tokens", 0)),
                output_tokens=int(data.get("output_tokens", 0)),
                cost_usd=float(data.get("cost_usd", 0.0)),
            )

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
        tmp = cpath.with_suffix(".tmp")
        tmp.write_text(json.dumps(payload, indent=2, sort_keys=True), encoding="utf-8")
        os.replace(tmp, cpath)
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
            return ProposerReply(
                tree=dict(data.get("tree", {})),
                raw_text=str(data.get("raw_text", raw)),
                rationale=str(data.get("rationale", "")),
                input_tokens=int(data.get("input_tokens", 0)),
                output_tokens=int(data.get("output_tokens", 0)),
                cost_usd=float(data.get("cost_usd", 0.0)),
            )
        raise RuntimeError("SubprocessProposer JSON output must be an object")


class StdlibHttpProposer:
    """Pure-stdlib HTTP JSON proposer with configurable retries."""

    def __init__(
        self,
        endpoint: str,
        *,
        model: str,
        api_key_env: str = "GEMINI_API_KEY",
        timeout: float = 60.0,
        max_retries: int = 2,
    ) -> None:
        self.endpoint = endpoint
        self.model = model
        self.api_key_env = api_key_env
        self.timeout = timeout
        self.max_retries = max_retries

    def __call__(
        self,
        prompt: str,
        *,
        stage: str = "",
        context_dir: Path | None = None,
    ) -> ProposerReply:
        body = json.dumps(
            {
                "model": self.model,
                "stage": stage,
                "prompt": prompt,
                "context_dir": str(context_dir) if context_dir is not None else None,
            }
        ).encode("utf-8")
        headers = {"Content-Type": "application/json"}
        api_key = os.environ.get(self.api_key_env, "")
        if api_key:
            headers["Authorization"] = f"Bearer {api_key}"

        last_err: Exception | None = None
        for attempt in range(self.max_retries + 1):
            req = urllib.request.Request(
                self.endpoint, data=body, headers=headers, method="POST"
            )
            try:
                with urllib.request.urlopen(req, timeout=self.timeout) as resp:
                    raw = resp.read().decode("utf-8")
                data = json.loads(raw)
                return ProposerReply(
                    tree=dict(data.get("tree", {})),
                    raw_text=str(data.get("raw_text", raw)),
                    rationale=str(data.get("rationale", "")),
                    input_tokens=int(data.get("input_tokens", 0)),
                    output_tokens=int(data.get("output_tokens", 0)),
                    cost_usd=float(data.get("cost_usd", 0.0)),
                )
            except (urllib.error.URLError, TimeoutError, json.JSONDecodeError) as exc:
                last_err = exc
                if attempt < self.max_retries:
                    time.sleep(0.1 * (attempt + 1))

        raise RuntimeError(f"StdlibHttpProposer failed after {self.max_retries + 1} attempts: {last_err}")
