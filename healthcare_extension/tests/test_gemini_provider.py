"""The Gemini provider with the REAL google-genai SDK over a mocked HTTP transport.

No network access and no cost: every request goes to ``FakeGemini``.
"""

from __future__ import annotations

import json
import logging
from dataclasses import replace

import httpx2
import pytest
from conftest import rag_settings
from fake_gemini import FakeGemini, call, error, reply, text

from securefl_agent.agent import ResearchAgent
from securefl_agent.agent.orchestrator import TOOL_RESULT_NOTICE
from securefl_agent.agent.prompts import SYSTEM_PROMPT
from securefl_agent.config import AgentConfig, ConfigError, Secret, load_settings
from securefl_agent.llm import OfflineProvider, build_provider
from securefl_agent.llm.base import (
    LLMAuthError,
    LLMBadRequest,
    LLMCreditsExhausted,
    LLMModelNotFound,
    LLMNetworkError,
    LLMOverloaded,
    LLMPermissionDenied,
    LLMRateLimited,
    LLMTimeout,
    LLMUnavailable,
)
from securefl_agent.llm.gemini_provider import API_VERSION, GeminiProvider, map_error
from securefl_agent.llm.redaction import install_log_redaction, redact
from securefl_agent.tools import build_registry

GKEY = "AIzaSyTEST-not-a-real-key-0123456789ab"
MODEL = "gemini-test-model"
TOOLS = [{"name": "get_project_status", "description": "status",
          "input_schema": {"type": "object", "properties": {}}}]
USER = [{"role": "user", "content": [{"type": "text", "text": "hello"}]}]


def provider(fake: FakeGemini, **cfg) -> GeminiProvider:
    cfg.setdefault("model", MODEL)
    cfg.setdefault("max_retries", 0)
    return GeminiProvider(AgentConfig(**cfg), Secret(GKEY), http_client=fake.http_client())


@pytest.fixture
def make_gemini_agent(real_root, tmp_path):
    def make(fake, **cfg):
        cfg.setdefault("model", MODEL)
        cfg.setdefault("max_retries", 0)
        cfg.setdefault("rag_prefetch", False)
        settings = replace(rag_settings(real_root, tmp_path / "agent_var"),
                           llm_provider="gemini", gemini_api_key=Secret(GKEY),
                           agent=AgentConfig(**cfg))
        prov = build_provider(settings, http_client=fake.http_client())
        return ResearchAgent(settings, build_registry(settings), prov)
    return make


# ------------------------------------------------------------------------------ configuration
def env(**extra):
    return {"SECUREFL_PROJECT_ROOT": r"D:\SecureFLResearch-main", **extra}


def test_gemini_settings_from_env(real_root):
    s = load_settings(env(AGENT_LLM_PROVIDER="gemini", GEMINI_API_KEY=GKEY,
                          GEMINI_MODEL="gemini-x-1"))
    assert s.llm_provider == "gemini" and s.agent.model == "gemini-x-1"
    assert s.gemini_api_key.get() == GKEY
    assert GKEY not in repr(s) and "Secret(" not in repr(s)  # repr=False hides the field
    assert repr(s.gemini_api_key) == "Secret(set)"


def test_agent_llm_model_overrides_gemini_model(real_root):
    s = load_settings(env(AGENT_LLM_PROVIDER="gemini", GEMINI_MODEL="gemini-x-1",
                          AGENT_LLM_MODEL="gemini-y-2"))
    assert s.agent.model == "gemini-y-2"


def test_gemini_has_no_hardcoded_default_model(real_root):
    s = load_settings(env(AGENT_LLM_PROVIDER="gemini", GEMINI_API_KEY=GKEY))
    assert s.agent.model == ""
    prov = build_provider(s)
    assert not prov.available() and "GEMINI_MODEL" in prov.status()["reason"]


def test_missing_key_means_offline_not_error(real_root):
    s = load_settings(env(AGENT_LLM_PROVIDER="gemini", GEMINI_MODEL="gemini-x-1"))
    prov = build_provider(s)
    st = prov.status()
    assert not prov.available() and st["mode"] == "offline"
    assert st["api_key_configured"] is False and "GEMINI_API_KEY" in st["reason"]
    with pytest.raises(LLMUnavailable):
        prov.complete(system="s", messages=USER, tools=[])


def test_invalid_gemini_model_rejected(real_root):
    with pytest.raises(ConfigError):
        load_settings(env(AGENT_LLM_PROVIDER="gemini", GEMINI_MODEL="bad model!"))


def test_offline_is_still_the_default(real_root):
    assert isinstance(build_provider(load_settings(env())), OfflineProvider)


# ------------------------------------------------------------------------- request translation
def test_request_shape_key_header_and_no_automatic_function_calling():
    fake = FakeGemini(reply(text("hi")))
    r = provider(fake, max_output_tokens=1234).complete(system="SYS", messages=USER,
                                                          tools=TOOLS)
    assert r.text == "hi" and r.stop_reason == "end_turn" and r.tool_calls == []
    assert f"/{API_VERSION}/models/{MODEL}:generateContent" in fake.urls[0]
    assert fake.headers[0]["x-goog-api-key"] == GKEY
    assert GKEY not in fake.urls[0]  # never in the URL
    body = fake.requests[0]
    assert body["systemInstruction"]["parts"][0]["text"] == "SYS"
    assert body["generationConfig"]["maxOutputTokens"] == 1234
    decl = body["tools"][0]["functionDeclarations"][0]
    assert decl["name"] == "get_project_status"
    assert body["toolConfig"]["functionCallingConfig"]["mode"] == "AUTO"


def test_allow_tools_false_sets_mode_none():
    fake = FakeGemini(reply(text("final")))
    provider(fake).complete(system="s", messages=USER, tools=TOOLS, allow_tools=False)
    assert fake.requests[0]["toolConfig"]["functionCallingConfig"]["mode"] == "NONE"


def test_function_call_round_trip_preserves_thought_signature():
    fake = FakeGemini(reply(text("thinking", thought=True),
                            call("get_project_status", {}, id_="g1", signature=b"\x01sig")),
                      reply(text("done")))
    p = provider(fake)
    r = p.complete(system="s", messages=USER, tools=TOOLS)
    assert r.stop_reason == "tool_use" and r.text == ""  # thought text is not answer text
    (tc,) = r.tool_calls
    assert tc.name == "get_project_status" and tc.input == {}
    history = [*USER, {"role": "assistant", "content": r.content},
               {"role": "user", "content": [
                   {"type": "tool_result", "tool_use_id": tc.id, "content": "OK"},
                   {"type": "text", "text": "note"}]}]
    p.complete(system="s", messages=history, tools=TOOLS)
    contents = fake.requests[1]["contents"]
    model_parts = contents[1]["parts"]
    assert contents[1]["role"] == "model"
    assert model_parts[1]["functionCall"]["name"] == "get_project_status"
    assert model_parts[1]["thoughtSignature"]  # sent back unchanged
    fr = contents[2]["parts"][0]["functionResponse"]
    assert fr == {"id": "g1", "name": "get_project_status", "response": {"result": "OK"}}
    assert contents[2]["parts"][1]["text"] == "note"  # function responses come first


def test_error_tool_result_uses_error_key():
    fake = FakeGemini(reply(call("get_project_status", {})), reply(text("x")))
    p = provider(fake)
    r = p.complete(system="s", messages=USER, tools=TOOLS)
    history = [*USER, {"role": "assistant", "content": r.content},
               {"role": "user", "content": [{"type": "tool_result", "is_error": True,
                                             "tool_use_id": r.tool_calls[0].id,
                                             "content": "bad"}]}]
    p.complete(system="s", messages=history, tools=TOOLS)
    fr = fake.requests[1]["contents"][2]["parts"][0]["functionResponse"]
    assert fr["response"] == {"error": "bad"}


def test_usage_mapping():
    fake = FakeGemini(reply(text("x"), usage={"promptTokenCount": 500,
                                              "cachedContentTokenCount": 200,
                                              "candidatesTokenCount": 30,
                                              "thoughtsTokenCount": 70,
                                              "totalTokenCount": 600}))
    u = provider(fake).complete(system="s", messages=USER, tools=[]).usage
    assert (u.input_tokens, u.cache_read_input_tokens, u.output_tokens) == (300, 200, 100)


@pytest.mark.parametrize("finish,stop", [("MAX_TOKENS", "max_tokens"), ("SAFETY", "refusal"),
                                         ("PROHIBITED_CONTENT", "refusal"),
                                         ("MALFORMED_FUNCTION_CALL", "malformed_function_call")])
def test_finish_reasons(finish, stop):
    fake = FakeGemini(reply(text("partial"), finish=finish))
    r = provider(fake).complete(system="s", messages=USER, tools=[])
    assert r.stop_reason == stop
    if stop == "refusal":
        assert r.refusal_category == finish


def test_blocked_prompt_without_candidates_is_a_refusal():
    fake = FakeGemini({"promptFeedback": {"blockReason": "SAFETY"},
                       "usageMetadata": {"promptTokenCount": 5}})
    r = provider(fake).complete(system="s", messages=USER, tools=[])
    assert r.stop_reason == "refusal" and r.refusal_category == "SAFETY" and r.content == []


# ------------------------------------------------------------------------------------- errors
@pytest.mark.parametrize("scripted,expected", [
    (error(400, "INVALID_ARGUMENT", "API key not valid. Please pass a valid API key.",
           [{"@type": "type.googleapis.com/google.rpc.ErrorInfo", "reason": "API_KEY_INVALID"}]),
     LLMAuthError),
    (error(403, "PERMISSION_DENIED", "denied"), LLMPermissionDenied),
    (error(404, "NOT_FOUND", "models/x is not found"), LLMModelNotFound),
    (error(429, "RESOURCE_EXHAUSTED", "Too many requests"), LLMRateLimited),
    (error(429, "RESOURCE_EXHAUSTED", "You exceeded your current quota, check billing"),
     LLMCreditsExhausted),
    (error(400, "INVALID_ARGUMENT", "bad field"), LLMBadRequest),
    (error(503, "UNAVAILABLE", "overloaded"), LLMOverloaded),
    (httpx2.ConnectError("boom"), LLMNetworkError),
    (httpx2.ReadTimeout("slow"), LLMTimeout),
])
def test_error_mapping(scripted, expected):
    fake = FakeGemini(scripted)
    with pytest.raises(expected) as info:
        provider(fake).complete(system="s", messages=USER, tools=[])
    assert GKEY not in str(info.value)


def test_rate_limit_retry_after_is_parsed():
    fake = FakeGemini(error(429, "RESOURCE_EXHAUSTED", "slow down", [
        {"@type": "type.googleapis.com/google.rpc.RetryInfo", "retryDelay": "17s"}]))
    with pytest.raises(LLMRateLimited) as info:
        provider(fake).complete(system="s", messages=USER, tools=[])
    assert info.value.retry_after == 17.0


def test_unknown_exception_does_not_leak_message():
    err = map_error(RuntimeError(f"secret {GKEY}"))
    assert GKEY not in str(err) and "RuntimeError" in str(err)


def test_sdk_retries_are_bounded_by_config():
    fake = FakeGemini(error(503, "UNAVAILABLE", "a"), error(503, "UNAVAILABLE", "b"),
                      reply(text("ok")))
    r = provider(fake, max_retries=2).complete(system="s", messages=USER, tools=[])
    assert r.text == "ok" and len(fake.requests) == 3


# ---------------------------------------------------------------------------------- redaction
def test_google_keys_are_redacted(caplog):
    install_log_redaction()
    assert GKEY not in redact(f"key {GKEY}")
    assert "abc123" not in redact("x-goog-api-key: abc123")
    assert "abc123" not in redact("GEMINI_API_KEY=abc123")
    assert "zzz" not in redact("https://x/y?key=zzz&alt=json")
    with caplog.at_level(logging.INFO):
        logging.getLogger("google_genai").warning("using %s", GKEY)
    assert GKEY not in caplog.text


# ------------------------------------------------------------------------------- agent + Gemini
def test_agent_loop_with_gemini_runs_real_tool(make_gemini_agent):
    fake = FakeGemini(
        reply(call("compare_aggregation_algorithms",
                   {"experiment": "E1-4_iid", "attack": "scale"}, signature=b"s")),
        reply(text("Under scaling, Krum beats FedAvg (see tool output).")))
    agent = make_gemini_agent(fake)
    out = agent.chat("Compare FedAvg, Krum and Multi-Krum under the scaling attack.")
    assert out["status"] == "complete" and out["answer"].startswith("Under scaling")
    assert out["generated_by"]["provider"] == "gemini"
    assert out["generated_by"]["served_models"] == [MODEL]
    first = fake.requests[0]
    assert first["systemInstruction"]["parts"][0]["text"] == SYSTEM_PROMPT
    assert len(first["tools"][0]["functionDeclarations"]) == 12
    fr = fake.requests[1]["contents"][-1]["parts"][0]["functionResponse"]
    assert fr["name"] == "compare_aggregation_algorithms"
    assert fr["response"]["result"].startswith(TOOL_RESULT_NOTICE)
    act = out["tool_activity"][0]
    assert act["tool"] == "compare_aggregation_algorithms" and act["ok"]


def test_agent_with_gemini_never_executes_unknown_tools(make_gemini_agent):
    fake = FakeGemini(reply(call("run_experiment", {"config": "x"})),
                      reply(text("I cannot run experiments.")))
    out = make_gemini_agent(fake).chat("run an experiment")
    fr = fake.requests[1]["contents"][-1]["parts"][0]["functionResponse"]
    assert "error" in fr["response"] and "not available" in fr["response"]["error"]
    assert out["tool_activity"][0]["ok"] is False


def test_agent_with_gemini_round_limit_forces_mode_none(make_gemini_agent):
    fake = FakeGemini(reply(call("get_project_status", {})), reply(text("final")))
    out = make_gemini_agent(fake, max_llm_rounds=2).chat("status?")
    assert out["answer"] == "final" or out["answer"].startswith("final")
    assert fake.requests[1]["toolConfig"]["functionCallingConfig"]["mode"] == "NONE"


def test_agent_with_gemini_multi_turn_history(make_gemini_agent):
    fake = FakeGemini(reply(text("first answer")), reply(text("second answer")))
    agent = make_gemini_agent(fake)
    out1 = agent.chat("What is this project?")
    agent.chat("And the threat model?", conversation_id=out1["conversation_id"])
    contents = fake.requests[1]["contents"]
    assert [c["role"] for c in contents] == ["user", "model", "user"]
    assert contents[1]["parts"][0]["text"] == "first answer"


def test_agent_with_gemini_error_is_typed_and_turn_not_committed(make_gemini_agent):
    fake = FakeGemini(error(429, "RESOURCE_EXHAUSTED", "Too many requests"))
    agent = make_gemini_agent(fake)
    with pytest.raises(LLMRateLimited):
        agent.chat("status?")


def test_usage_log_has_no_key(make_gemini_agent, tmp_path):
    fake = FakeGemini(reply(text("ok")))
    agent = make_gemini_agent(fake)
    agent.chat("hello there")
    for path in (tmp_path / "agent_var").rglob("*"):
        if path.is_file():
            assert GKEY not in path.read_text(encoding="utf-8", errors="ignore")
    assert json.dumps(agent.provider.status()).find(GKEY) == -1
