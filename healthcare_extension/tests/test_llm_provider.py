"""Anthropic provider through the real SDK with a mocked HTTP transport (no network, no cost)."""

from __future__ import annotations

import httpx2
import pytest
from fake_anthropic import FakeAnthropic, error, message, text, thinking, tool_use

from securefl_agent.config import AgentConfig, Secret, load_settings
from securefl_agent.llm import OfflineProvider, build_provider
from securefl_agent.llm.anthropic_provider import FALLBACK_BETA, AnthropicProvider
from securefl_agent.llm.base import (
    LLMAuthError,
    LLMBadRequest,
    LLMCreditsExhausted,
    LLMModelNotFound,
    LLMNetworkError,
    LLMOverloaded,
    LLMPermissionDenied,
    LLMRateLimited,
    LLMRequestTooLarge,
    LLMTimeout,
    LLMUnavailable,
)
from securefl_agent.llm.redaction import MASK, redact

KEY = "sk-ant-api03-TESTKEY-abcdefghijklmnopqrstuvwxyz0123456789"
MSGS = [{"role": "user", "content": "hello"}]


def provider(fake: FakeAnthropic, **cfg) -> AnthropicProvider:
    return AnthropicProvider(AgentConfig(**cfg), Secret(KEY), client=fake.client(api_key=KEY))


def test_success_request_shape_and_conversion():
    fake = FakeAnthropic(message(thinking("s1"), text("Hello."), tool_use("get_project_status",
                                                                            {}, "toolu_1")))
    r = provider(fake).complete(system="SYS", messages=MSGS, tools=[{"name": "t",
                                "description": "d", "input_schema": {"type": "object"}}])
    body = fake.requests[0]["body"]
    assert body["model"] == "claude-opus-5-5" and body["max_tokens"] == 16000
    assert body["system"] == "SYS" and body["messages"] == MSGS
    assert body["output_config"] == {"effort": "medium"}
    assert body["cache_control"] == {"type": "ephemeral"}
    assert body["fallbacks"] == "default" and "thinking" not in body
    assert FALLBACK_BETA in fake.headers[0].get("anthropic-beta", "")
    assert r.text == "Hello." and r.stop_reason == "tool_use"
    assert [c.name for c in r.tool_calls] == ["get_project_status"]
    assert r.content[0] == {"type": "thinking", "thinking": "", "signature": "s1"}
    assert r.usage.input_tokens == 1200 and r.usage.cache_read_input_tokens == 1000
    assert r.request_id == "req_test" and not r.fell_back


def test_model_effort_tokens_fallbacks_are_configurable(monkeypatch):
    s = load_settings({"SECUREFL_PROJECT_ROOT": r"D:\SecureFLResearch-main",
                       "AGENT_LLM_PROVIDER": "anthropic", "ANTHROPIC_API_KEY": KEY,
                       "AGENT_LLM_MODEL": "claude-sonnet-5-5", "AGENT_LLM_EFFORT": "none",
                       "AGENT_LLM_MAX_OUTPUT_TOKENS": "2048", "AGENT_LLM_FALLBACKS": "false"})
    fake = FakeAnthropic(message(text("ok")))
    p = build_provider(s, client=fake.client(api_key=KEY))
    p.complete(system="s", messages=MSGS, tools=[], allow_tools=False)
    body = fake.requests[0]["body"]
    assert body["model"] == "claude-sonnet-5-5" and body["max_tokens"] == 2048
    assert "output_config" not in body and "fallbacks" not in body
    assert body["tool_choice"] == {"type": "none"}
    assert "anthropic-beta" not in fake.headers[0]


@pytest.mark.parametrize("response, exc_type", [
    (error(401, "authentication_error", "invalid x-api-key"), LLMAuthError),
    (error(403, "permission_error"), LLMPermissionDenied),
    (error(402, "billing_error", "credit balance too low"), LLMCreditsExhausted),
    (error(404, "not_found_error", "model: x"), LLMModelNotFound),
    (error(413, "request_too_large"), LLMRequestTooLarge),
    (error(400, "invalid_request_error", "messages: bad"), LLMBadRequest),
    (error(500, "api_error"), LLMOverloaded),
    (error(529, "overloaded_error"), LLMOverloaded),
    (httpx2.ConnectError("connection refused"), LLMNetworkError),
    (httpx2.ReadTimeout("read timed out"), LLMTimeout),
])
def test_errors_are_mapped(response, exc_type):
    fake = FakeAnthropic(response)
    with pytest.raises(exc_type) as info:
        provider(fake).complete(system="s", messages=MSGS, tools=[])
    assert KEY not in str(info.value)


def test_rate_limit_reports_retry_after():
    fake = FakeAnthropic(error(429, "rate_limit_error", "slow down", {"retry-after": "12"}))
    with pytest.raises(LLMRateLimited) as info:
        provider(fake).complete(system="s", messages=MSGS, tools=[])
    assert info.value.retry_after == 12.0 and "12" in str(info.value)
    assert info.value.request_id == "req_test"


def test_credit_message_never_suggests_purchase_automation():
    fake = FakeAnthropic(error(402, "billing_error"))
    with pytest.raises(LLMCreditsExhausted, match="never purchases"):
        provider(fake).complete(system="s", messages=MSGS, tools=[])


def test_sdk_retries_transient_errors_within_its_own_budget():
    fake = FakeAnthropic(error(529, "overloaded_error", headers={"retry-after-ms": "1"}),
                         message(text("recovered")))
    p = AnthropicProvider(AgentConfig(), Secret(KEY),
                          client=fake.client(api_key=KEY, max_retries=1))
    assert p.complete(system="s", messages=MSGS, tools=[]).text == "recovered"
    assert len(fake.requests) == 2


def test_missing_key_means_offline_without_requests():
    p = AnthropicProvider(AgentConfig(), Secret(None))
    assert not p.available()
    assert p.status()["mode"] == "offline" and "ANTHROPIC_API_KEY" in p.status()["reason"]
    assert p.status()["api_key_configured"] is False
    with pytest.raises(LLMUnavailable):
        p.complete(system="s", messages=MSGS, tools=[])


def test_offline_provider_never_answers():
    p = build_provider(load_settings({"SECUREFL_PROJECT_ROOT": r"D:\SecureFLResearch-main"}))
    assert isinstance(p, OfflineProvider) and not p.available()
    with pytest.raises(LLMUnavailable, match="unavailable"):
        p.complete(system="s", messages=MSGS, tools=[])


def test_refusal_is_reported():
    fake = FakeAnthropic(message(stop_reason="refusal",
                                 stop_details={"type": "refusal", "category": "cyber",
                                               "explanation": "x"}))
    r = provider(fake).complete(system="s", messages=MSGS, tools=[])
    assert r.stop_reason == "refusal" and r.refusal_category == "cyber" and r.content == []


def test_fallback_is_reported_and_declined_blocks_not_echoed():
    usage = {"input_tokens": 10, "output_tokens": 5,
             "iterations": [{"type": "message", "input_tokens": 5, "output_tokens": 1},
                            {"type": "fallback_message", "input_tokens": 5, "output_tokens": 4}]}
    fake = FakeAnthropic(message(
        thinking("declined"), {"type": "fallback", "from": {"model": "claude-opus-5-5"},
                               "to": {"model": "claude-opus-5"}},
        text("answer"), model="claude-opus-5", usage=usage))
    r = provider(fake).complete(system="s", messages=MSGS, tools=[])
    assert r.fell_back and r.served_model == "claude-opus-5"
    assert r.requested_model == "claude-opus-5-5"
    assert [b["type"] for b in r.content] == ["fallback", "text"]


def test_check_uses_models_api():
    fake = FakeAnthropic({"type": "model", "id": "claude-opus-5-5",
                          "display_name": "Claude Opus 5.5", "created_at": "2026-01-01T00:00:00Z"},
                         error(401, "authentication_error"))
    p = provider(fake)
    assert p.check()["reachable"] is True
    assert fake.requests[0]["path"].startswith("/v1/models/claude-opus-5-5")
    with pytest.raises(LLMAuthError):
        p.check()


def test_secret_never_printed_and_redacted():
    s = Secret(KEY)
    assert KEY not in repr(s) and KEY not in str(s) and KEY not in f"{s}"
    AnthropicProvider(AgentConfig(), s, client=FakeAnthropic().client(api_key=KEY))
    for leak in (KEY, f"x-api-key: {KEY}", f"Authorization: Bearer {KEY}",
                 f"ANTHROPIC_API_KEY={KEY}", "sk-ant-api03-unregistered-0123456789abcdef"):
        out = redact(f"error: {leak} end")
        assert "sk-ant-" not in out and MASK in out
    assert KEY not in repr(load_settings({"SECUREFL_PROJECT_ROOT": r"D:\SecureFLResearch-main",
                                          "ANTHROPIC_API_KEY": KEY}))


def test_log_redaction_filter_keeps_formatting(caplog):
    import logging

    from securefl_agent.llm.redaction import RedactingFilter

    logger = logging.getLogger("securefl.test.redaction")
    logger.addFilter(RedactingFilter())
    with caplog.at_level(logging.INFO, logger="securefl.test.redaction"):
        logger.info("%s - %s %d", "client", f"key={KEY}", 503)
        logger.info(f"inline Authorization: Bearer {KEY}")
    text = caplog.text
    assert KEY not in text and "sk-ant-" not in text
    assert "client - key=[REDACTED] 503" in text
