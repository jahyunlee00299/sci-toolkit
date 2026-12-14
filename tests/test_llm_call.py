"""llm_call (optional helper): API path, claude -p fallback, kill switch, log line."""
import json
import sys
import urllib.error
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
import llm_call as L  # noqa: E402


@pytest.fixture(autouse=True)
def env(monkeypatch, tmp_path):
    monkeypatch.setenv("ANTHROPIC_API_KEY", "test-key")
    monkeypatch.delenv("LLM_CALL_API", raising=False)
    monkeypatch.setenv("LLM_CALL_LOG", str(tmp_path / "log.jsonl"))
    return tmp_path / "log.jsonl"


def _ok(url, headers, body, timeout):
    return {"content": [{"type": "text", "text": "PONG"}], "usage": {"input_tokens": 3, "output_tokens": 1}}


def test_api_path(env, monkeypatch):
    monkeypatch.setattr(L, "_http_post", _ok)
    monkeypatch.setattr(L, "_run_cli", lambda *a: pytest.fail("cli must not run"))
    assert L.complete("x") == "PONG"
    assert json.loads(env.read_text(encoding="utf-8").splitlines()[0])["path"] == "api"


def test_no_key_uses_cli(monkeypatch):
    monkeypatch.delenv("ANTHROPIC_API_KEY")
    monkeypatch.setattr(L, "_http_post", lambda *a: pytest.fail("no api"))
    monkeypatch.setattr(L, "_run_cli", lambda *a: "CLI")
    assert L.complete("x") == "CLI"


def test_http_error_uses_cli(monkeypatch):
    def boom(*a):
        raise urllib.error.HTTPError("u", 400, "credit", {}, None)
    monkeypatch.setattr(L, "_http_post", boom)
    monkeypatch.setattr(L, "_run_cli", lambda *a: "CLI")
    assert L.complete("x") == "CLI"


def test_kill_switch(monkeypatch):
    monkeypatch.setenv("LLM_CALL_API", "0")
    monkeypatch.setattr(L, "_http_post", lambda *a: pytest.fail("no api"))
    monkeypatch.setattr(L, "_run_cli", lambda *a: "CLI")
    assert L.complete("x") == "CLI"


def test_all_paths_fail(monkeypatch):
    monkeypatch.delenv("ANTHROPIC_API_KEY")
    def no_cli(*a):
        raise L.LLMCallError("no cli")
    monkeypatch.setattr(L, "_run_cli", no_cli)
    with pytest.raises(L.LLMCallError):
        L.complete("x")
    with pytest.raises(L.LLMCallError):
        L.complete("x", allow_cli=False)


# ---- request body: thinking switch is Haiku-only -----------------------------

def _capture_body(monkeypatch):
    seen = {}

    def grab(url, headers, body, timeout):
        seen["body"] = body
        return _ok(url, headers, body, timeout)
    monkeypatch.setattr(L, "_http_post", grab)
    return seen


def test_haiku_body_disables_thinking(monkeypatch):
    seen = _capture_body(monkeypatch)
    L.complete("x", model="claude-haiku-5-5")
    assert seen["body"]["thinking"] == {"type": "disabled"}


def test_non_haiku_body_has_no_thinking_key(monkeypatch):
    # Only Haiku accepts {"type": "disabled"}; sending it to Opus is a 400 that would
    # push every such call onto the CLI fallback.
    seen = _capture_body(monkeypatch)
    L.complete("x", model="claude-opus-5-5")
    assert "thinking" not in seen["body"]


# ---- error detail ------------------------------------------------------------

def test_http_error_detail_reaches_the_final_message(monkeypatch):
    monkeypatch.setattr(L, "_http_post", lambda *a: (_ for _ in ()).throw(
        L.sci_http.HttpError(400, "u", "Bad Request", b'{"error":{"message":"credit balance too low"}}')))
    def no_cli(*a, **k):
        raise L.LLMCallError("no cli")
    monkeypatch.setattr(L, "_run_cli", no_cli)
    with pytest.raises(L.LLMCallError) as ei:
        L.complete("x")
    assert "credit balance too low" in str(ei.value)


# ---- claude -p fallback: json output, system prompt flag, error results --------

class _Proc:
    def __init__(self, out, rc=0, err=""):
        self.stdout, self.returncode, self.stderr = out, rc, err


def _fake_cli(monkeypatch, out, rc=0):
    seen = {}

    def run(cmd, **kw):
        seen["cmd"] = cmd
        return _Proc(out, rc)
    monkeypatch.setattr(L.shutil, "which", lambda n: "claude")
    monkeypatch.setattr(L.subprocess, "run", run)
    return seen


def test_cli_asks_for_json_and_passes_system_separately(monkeypatch):
    seen = _fake_cli(monkeypatch, json.dumps({"result": "OK", "is_error": False}))
    assert L._run_cli("question", "claude-haiku-5-5", 30, system="be brief") == "OK"
    cmd = seen["cmd"]
    assert cmd[cmd.index("--output-format") + 1] == "json"
    assert cmd[cmd.index("--append-system-prompt") + 1] == "be brief"
    assert "be brief" not in cmd[cmd.index("-p") + 1]


def test_cli_exit_zero_but_error_result_is_a_failure(monkeypatch):
    # claude -p can exit 0 with is_error=true and the error text as "result".
    _fake_cli(monkeypatch, json.dumps({"result": "Credit balance is too low", "is_error": True}))
    with pytest.raises(L.LLMCallError):
        L._run_cli("q", "claude-haiku-5-5", 30)


def test_cli_plain_text_output_is_still_accepted(monkeypatch):
    _fake_cli(monkeypatch, "just text\n")
    assert L._run_cli("q", "claude-haiku-5-5", 30) == "just text"


def test_find_claude_probes_user_bin_when_path_lacks_it(monkeypatch, tmp_path):
    # cron / launchd PATH omits ~/.local/bin; the helper must still find the CLI there.
    exe = tmp_path / ".local" / "bin" / "claude"
    exe.parent.mkdir(parents=True)
    exe.write_text("#!/bin/sh\n")
    monkeypatch.setattr(L.shutil, "which", lambda n: None)
    monkeypatch.setattr(L.Path, "home", classmethod(lambda cls: tmp_path))
    assert L._find_claude() == str(exe)


# ---- log: truncation flag ------------------------------------------------------

def test_log_marks_a_truncated_answer(env, monkeypatch):
    monkeypatch.setattr(L, "_http_post", lambda *a: {
        "content": [{"type": "text", "text": "cut"}], "stop_reason": "max_tokens",
        "usage": {"input_tokens": 3, "output_tokens": 5}})
    L.complete("x", max_tokens=5)
    assert json.loads(env.read_text(encoding="utf-8").splitlines()[0])["truncated"] is True


# ---- Batch API (50 % cheaper, asynchronous, API key only) ----------------------

def test_batch_submit_posts_one_request_per_item(monkeypatch):
    seen = {}

    def post(url, headers, body, timeout):
        seen.update(url=url, body=body)
        return {"id": "msgbatch_1"}
    monkeypatch.setattr(L, "_http_post", post)
    bid = L.batch_submit([("a", "one"), ("b", "two")], model="claude-haiku-5-5")
    assert bid == "msgbatch_1"
    assert seen["url"].endswith("/v1/messages/batches")
    reqs = seen["body"]["requests"]
    assert [r["custom_id"] for r in reqs] == ["a", "b"]
    assert reqs[0]["params"]["messages"][0]["content"] == "one"


def test_batch_submit_needs_a_key(monkeypatch):
    monkeypatch.delenv("ANTHROPIC_API_KEY")
    with pytest.raises(L.LLMCallError):
        L.batch_submit([("a", "one")])


def test_batch_poll_returns_results_only_when_ended(monkeypatch):
    monkeypatch.setattr(L, "_http_get", lambda url, headers, timeout: json.dumps({"processing_status": "in_progress"}))
    assert L.batch_poll("b1") == {"status": "in_progress", "results": {}}

    line_ok = json.dumps({"custom_id": "a", "result": {"type": "succeeded", "message": {
        "content": [{"type": "text", "text": "ANS"}]}}})
    line_err = json.dumps({"custom_id": "b", "result": {"type": "errored"}})
    monkeypatch.setattr(L, "_http_get", lambda url, headers, timeout: (
        json.dumps({"processing_status": "ended", "results_url": "https://example.invalid/r"})
        if url.endswith("/b1") else "\n".join([line_ok, "", line_err])))
    out = L.batch_poll("b1")
    assert out["status"] == "ended"
    assert out["results"] == {"a": "ANS"}   # errored items are absent, never empty strings
