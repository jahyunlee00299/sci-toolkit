#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""llm_call — OPTIONAL helper: ask Claude one plain question from a script.

Order of attempts
-----------------
1. The Anthropic API, if the environment variable ``ANTHROPIC_API_KEY`` is set
   (you pay per use from your own API credit).
2. Otherwise (no key, no credit, no network) the ``claude -p`` command, which
   uses your normal Claude Code login.

Set ``LLM_CALL_API=0`` to skip step 1. Set ``LLM_CALL_LOG`` to a file path to
get one JSON line per call (which path was used, token counts, whether the
answer was cut off by ``max_tokens``).

``batch_submit`` / ``batch_poll`` use the asynchronous Batch API (about half the
price, results within 24 h, API key required) for many independent prompts.

This is for plain text in, text out. A job that needs tools, files or skills
should call ``claude -p`` itself. Stdlib only; nothing here is required by
the rest of the toolkit.

    from llm_call import complete
    print(complete("Summarize in one sentence: ...", max_tokens=200))
"""
from __future__ import annotations

import json
import os
import shutil
import subprocess
import time
from pathlib import Path
from typing import Optional

import sci_http  # noqa: E402  (shared HTTP layer; same dir as this file)

DEFAULT_MODEL = "claude-haiku-5-5"
API_URL = "https://api.anthropic.com/v1/messages"
BATCH_URL = "https://api.anthropic.com/v1/messages/batches"
API_VERSION = "2023-06-01"


class LLMCallError(RuntimeError):
    """Every enabled path failed."""


def _http_post(url: str, headers: dict, body: dict, timeout: float) -> dict:
    r = sci_http.request(url, method="POST", headers=headers, timeout=timeout,
                         data=json.dumps(body).encode("utf-8"))
    return json.loads(r.body)


def _http_get(url: str, headers: dict, timeout: float) -> str:
    return sci_http.request(url, headers=headers, timeout=timeout).text()


def _find_claude() -> Optional[str]:
    """PATH first. A cron / launchd PATH omits the user bin dirs, so probe them too."""
    exe = shutil.which("claude")
    if exe:
        return exe
    for d in (".local/bin", ".npm-global/bin"):
        cand = Path.home() / d / "claude"
        if cand.is_file():
            return str(cand)
    return None


def _run_cli(prompt: str, model: str, timeout: float, system: Optional[str] = None) -> str:
    exe = _find_claude()
    if not exe:
        raise LLMCallError("claude command not found")
    cmd = [exe, "-p", prompt, "--model", model, "--output-format", "json"]
    if system:
        cmd += ["--append-system-prompt", system]
    p = subprocess.run(cmd, capture_output=True, text=True, timeout=timeout,
                       encoding="utf-8", errors="replace")
    if p.returncode != 0:
        raise LLMCallError(f"claude -p failed (exit {p.returncode})")
    out = (p.stdout or "").strip()
    try:
        j = json.loads(out)
    except ValueError:
        j = None
    if isinstance(j, dict) and "result" in j:
        # `claude -p` can exit 0 and still report a failure (e.g. no credit) as the result
        if j.get("is_error"):
            raise LLMCallError(f"claude -p error: {str(j.get('result'))[:200]}")
        out = str(j["result"]).strip()
    if not out:
        raise LLMCallError("claude -p returned no text")
    return out


def _headers(key: str) -> dict:
    return {"x-api-key": key, "anthropic-version": API_VERSION,
            "content-type": "application/json"}


def _body(prompt: str, model: str, max_tokens: int, system: Optional[str]) -> dict:
    # Haiku thinks by default and thinking tokens eat max_tokens (an empty text block
    # comes back), so plain completion switches it off. Only Haiku accepts
    # {"type": "disabled"}: other models answer 400, which would silently push every
    # such call onto the CLI fallback.
    body = {"model": model, "max_tokens": max_tokens,
            "messages": [{"role": "user", "content": prompt}]}
    if "haiku" in model:
        body["thinking"] = {"type": "disabled"}
    if system:
        body["system"] = system
    return body


def _log(row: dict) -> None:
    path = os.environ.get("LLM_CALL_LOG", "").strip()
    if not path:
        return
    try:
        with open(path, "a", encoding="utf-8", newline="\n") as f:
            f.write(json.dumps({"ts": time.strftime("%Y-%m-%dT%H:%M:%S"), **row}) + "\n")
    except OSError:
        pass


def complete(prompt: str, model: str = DEFAULT_MODEL, max_tokens: int = 1024,
             system: Optional[str] = None, timeout: float = 120,
             allow_cli: bool = True) -> str:
    """Return the answer text. Raises LLMCallError if every path fails."""
    key = os.environ.get("ANTHROPIC_API_KEY", "").strip()
    use_api = os.environ.get("LLM_CALL_API", "1").strip().lower() not in ("0", "false", "no", "off")
    err = "LLM_CALL_API=0" if not use_api else ("ANTHROPIC_API_KEY not set" if not key else "")
    if use_api and key:
        try:
            r = _http_post(API_URL, _headers(key), _body(prompt, model, max_tokens, system), timeout)
            text = "".join(b.get("text", "") for b in r.get("content", [])
                           if b.get("type") == "text").strip()
            if text:
                u = r.get("usage") or {}
                _log({"path": "api", "model": model, "in": u.get("input_tokens", 0),
                      "out": u.get("output_tokens", 0),
                      "truncated": r.get("stop_reason") == "max_tokens"})
                return text
            err = "empty API answer"
        except sci_http.HttpError as e:
            detail = (e.body or b"")[:160].decode("utf-8", "replace").strip()
            err = f"HTTP {e.status}" + (f" {detail}" if detail else "")
        except Exception as e:  # network, timeout, bad JSON
            err = type(e).__name__
    if not allow_cli:
        raise LLMCallError(f"API path failed and claude -p is disabled: {err}")
    try:
        text = _run_cli(prompt, model, timeout, system)
    except Exception as e:
        raise LLMCallError(f"all paths failed ({err}; {e})") from e
    _log({"path": "cli", "model": model, "api_error": err})
    return text


def batch_submit(items, model: str = DEFAULT_MODEL, max_tokens: int = 1024,
                 system: Optional[str] = None, timeout: float = 60) -> str:
    """Submit ``items`` (iterable of ``(custom_id, prompt)``) as one batch; return its id."""
    key = os.environ.get("ANTHROPIC_API_KEY", "").strip()
    if not key:
        raise LLMCallError("batch needs ANTHROPIC_API_KEY (no claude -p path exists for batches)")
    reqs = [{"custom_id": cid, "params": _body(p, model, max_tokens, system)} for cid, p in items]
    try:
        r = _http_post(BATCH_URL, _headers(key), {"requests": reqs}, timeout)
    except sci_http.HttpError as e:
        detail = (e.body or b"")[:160].decode("utf-8", "replace").strip()
        raise LLMCallError(f"batch submit failed: HTTP {e.status} {detail}".rstrip()) from e
    _log({"path": "batch_submit", "model": model, "n": len(reqs), "batch_id": r.get("id")})
    return r["id"]


def batch_poll(batch_id: str, timeout: float = 60) -> dict:
    """Return ``{"status": ..., "results": {custom_id: text}}``.

    ``results`` is filled only once the batch has ended, and holds only the items
    that succeeded (an errored, expired or cancelled item is simply absent).
    """
    key = os.environ.get("ANTHROPIC_API_KEY", "").strip()
    if not key:
        raise LLMCallError("batch needs ANTHROPIC_API_KEY")
    st = json.loads(_http_get(f"{BATCH_URL}/{batch_id}", _headers(key), timeout))
    out = {"status": st.get("processing_status"), "results": {}}
    url = st.get("results_url")
    if st.get("processing_status") == "ended" and url:
        for line in _http_get(url, _headers(key), timeout).splitlines():
            if not line.strip():
                continue
            j = json.loads(line)
            res = j.get("result", {})
            if res.get("type") == "succeeded":
                out["results"][j["custom_id"]] = "".join(
                    b.get("text", "") for b in res["message"]["content"]
                    if b.get("type") == "text")
    return out


if __name__ == "__main__":
    import sys
    print(complete(" ".join(sys.argv[1:]) or "reply with exactly: PONG", max_tokens=50))
