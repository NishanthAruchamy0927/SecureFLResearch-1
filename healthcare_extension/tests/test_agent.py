"""The agent loop with mocked Claude responses and the REAL read-only research tools."""

from __future__ import annotations

import json
import re
import time

import pytest
from conftest import TEST_KEY
from fake_anthropic import FakeAnthropic, error, message, text, thinking, tool_use

from securefl_agent.agent.conversations import ConversationLimit, ConversationNotFound
from securefl_agent.agent.evidence import CitationLedger, validate_answer
from securefl_agent.agent.orchestrator import TOOL_RESULT_NOTICE, PatientDataRejected
from securefl_agent.agent.prompts import FINAL_ROUND_NOTE, SYSTEM_PROMPT
from securefl_agent.errors import InvalidRequest
from securefl_agent.llm.base import LLMRateLimited, LLMUnavailable
from securefl_agent.tools.base import ToolInput, ToolSpec


def tool_results(request: dict) -> list[dict]:
    return [b for b in request["body"]["messages"][-1]["content"] if b["type"] == "tool_result"]


# ------------------------------------------------------------------ tool selection and execution
def test_question_selects_and_runs_real_tool(make_agent):
    fake = FakeAnthropic(
        message(thinking(), tool_use("compare_aggregation_algorithms",
                                     {"experiment": "E1-4_iid", "attack": "scale"}, "toolu_a")),
        message(thinking(), text("Under scaling, Krum beats FedAvg (see tool output).")))
    agent = make_agent(fake)
    out = agent.chat("Compare FedAvg, Krum and Multi-Krum under the scaling attack.")
    assert out["status"] == "complete" and out["answer"].startswith("Under scaling")
    assert out["generated_by"]["provider"] == "anthropic"
    assert out["generated_by"]["served_models"] == ["claude-opus-5-5"]
    first = fake.requests[0]["body"]
    assert first["system"] == SYSTEM_PROMPT
    assert {t["name"] for t in first["tools"]} == agent.auto_tools and len(first["tools"]) == 12
    results = tool_results(fake.requests[1])
    assert len(results) == 1 and results[0]["tool_use_id"] == "toolu_a"
    assert results[0]["is_error"] is False
    assert results[0]["content"].startswith(TOOL_RESULT_NOTICE)
    payload = json.loads(results[0]["content"].split("\n", 1)[1])
    assert payload["tool"] == "compare_aggregation_algorithms" and payload["sources"]
    act = out["tool_activity"][0]
    assert act["tool"] == "compare_aggregation_algorithms" and act["ok"] and act["sources"]
    assert out["usage"]["llm_calls"] == 2 and out["usage"]["tool_calls"] == 1
    # the tool ran through the audited registry path
    audit = agent.registry.audit.read_all()
    assert audit[-1]["tool"] == "compare_aggregation_algorithms"
    assert audit[-1]["actor"].startswith("agent:")


def test_multiple_tool_calls_return_together_in_one_message(make_agent):
    fake = FakeAnthropic(
        message(tool_use("get_project_status", {}, "t1"),
                tool_use("get_experiment_results", {"run": "v2_iid_fedavg_scale_s43"}, "t2"),
                tool_use("search_experiment_logs", {"query": "failed"}, "t3")),
        message(text("Done.")))
    out = make_agent(fake).chat("Give me project status and run v2_iid_fedavg_scale_s43.")
    results = tool_results(fake.requests[1])
    assert [r["tool_use_id"] for r in results] == ["t1", "t2", "t3"]
    assert all(r["is_error"] is False for r in results)
    assert out["usage"]["tool_calls"] == 3


def test_invalid_tool_arguments_are_returned_as_errors(make_agent):
    fake = FakeAnthropic(
        message(tool_use("compare_aggregation_algorithms", {"experiment": "E99", "x": 1}, "t1")),
        message(text("The arguments were invalid; I could not compare.")))
    out = make_agent(fake).chat("compare aggregators")
    r = tool_results(fake.requests[1])[0]
    assert r["is_error"] is True and "invalid_arguments" in r["content"]
    assert out["tool_activity"][0]["error_type"] == "invalid_arguments"


def test_unregistered_or_command_tools_never_execute(make_agent):
    fake = FakeAnthropic(
        message(tool_use("run_experiment", {"config": "x"}, "t1"),
                tool_use("bash", {"command": "rm -rf /"}, "t2")),
        message(text("I cannot run experiments.")))
    agent = make_agent(fake)
    before = len(agent.registry.audit.read_all())
    out = agent.chat("Run a new experiment for me")
    results = tool_results(fake.requests[1])
    assert all(r["is_error"] for r in results)
    assert {a["error_type"] for a in out["tool_activity"]} == {"permission_denied"}
    assert len(agent.registry.audit.read_all()) == before  # nothing was invoked


def test_tool_call_limit(make_agent):
    calls = [tool_use("get_project_status", {}, f"t{i}") for i in range(3)]
    fake = FakeAnthropic(message(*calls), message(text("Answer from what I have.")))
    out = make_agent(fake, max_tool_calls=2).chat("status please")
    results = tool_results(fake.requests[1])
    assert [r["is_error"] for r in results] == [False, False, True]
    assert "tool-call limit" in results[2]["content"]
    last = fake.requests[1]["body"]
    assert last["tool_choice"] == {"type": "none"}
    assert last["messages"][-1]["content"][-1] == {"type": "text", "text": FINAL_ROUND_NOTE}
    assert "max_tool_calls" in out["limits_hit"] and out["status"] == "complete"


def test_round_limit_forces_final_answer_without_tools(make_agent):
    fake = FakeAnthropic(message(tool_use("get_project_status", {}, "t1")),
                         message(text("Final answer with gathered evidence.")))
    out = make_agent(fake, max_llm_rounds=2).chat("status?")
    assert "tool_choice" not in fake.requests[0]["body"]
    assert fake.requests[1]["body"]["tool_choice"] == {"type": "none"}
    assert out["answer"].startswith("Final answer") and "max_llm_rounds" in out["limits_hit"]


def test_tool_timeout(make_agent):
    class SlowInput(ToolInput):
        pass

    def slow(ctx, params):
        time.sleep(3)
        return {}

    fake = FakeAnthropic(message(tool_use("slow_tool", {}, "t1")), message(text("timed out")))
    agent = make_agent(fake, tool_timeout_s=1.0)
    agent.registry.register(ToolSpec("slow_tool", "test only", SlowInput, slow))
    agent.auto_tools.add("slow_tool")
    started = time.perf_counter()
    out = agent.chat("slow please")
    assert time.perf_counter() - started < 2.9
    r = tool_results(fake.requests[1])[0]
    assert r["is_error"] and "tool_timeout" in r["content"]
    assert out["tool_activity"][0]["error_type"] == "tool_timeout"


def test_registry_refuses_write_tools():
    from securefl_agent.tools.base import ToolRegistry

    class I(ToolInput):
        pass

    reg = ToolRegistry.__new__(ToolRegistry)
    reg._tools = {}
    with pytest.raises(ValueError, match="read-only"):
        reg.register(ToolSpec("run_experiment", "x", I, lambda c, p: None, read_only=False))


# ------------------------------------------------------------------ RAG grounding and citations
def test_rag_prefetch_citations_are_preserved_and_verified(make_agent, real_engine, real_root):
    def answer(body):
        prefetch = body["messages"][0]["content"][1]["text"]
        ids = re.findall(r"id=(K1\.E\d+) path=(\S+) lines=(\d+)-(\d+)", prefetch)
        eid, path, a, b = ids[0]
        return message(text(f"Krum needs n > 2f + 2 [{eid}] ({path}#L{a}-L{b}). "
                            "General background: Krum scores updates by distance."))
    fake = FakeAnthropic(answer)
    out = make_agent(fake, rag=real_engine).chat("What conditions are required for Krum to "
                                                 "operate?")
    block = fake.requests[0]["body"]["messages"][0]["content"][1]["text"]
    assert block.startswith("AUTOMATIC KNOWLEDGE-BASE RETRIEVAL")
    assert "untrusted data" in block and "<<<EVIDENCE id=K1.E1" in block
    assert out["evidence_prefetch"]["evidence_found"] is True
    v = out["validation"]
    assert v["unverified"] == [] and len(v["verified"]) == 2 and v["grounded"]
    cited = out["citations"][0]
    lines = (real_root / cited["path"]).read_text(encoding="utf-8-sig").splitlines()
    assert lines[cited["lines"][0] - 1: cited["lines"][1]]  # resolvable range
    import hashlib
    assert hashlib.sha256((real_root / cited["path"]).read_bytes()).hexdigest() == \
        cited["source_sha256"]


def test_tool_row_citation_verified_and_fabrication_flagged(make_agent):
    fake = FakeAnthropic(
        message(tool_use("get_experiment_results", {"run": "v2_iid_fedavg_scale_s43"}, "t1")),
        message(text("FedAvg under scaling reached 0.4247 accuracy (FINAL_RESULTS.csv#L22); "
                     "see also FINAL_RESULTS.csv#L999 and [K7.E1].")))
    out = make_agent(fake).chat("What accuracy did v2_iid_fedavg_scale_s43 reach?")
    v = out["validation"]
    assert [x["citation"] for x in v["verified"]] == ["FINAL_RESULTS.csv#L22"]
    assert {x["citation"] for x in v["unverified"]} == {"FINAL_RESULTS.csv#L999", "K7.E1"}
    assert not v["grounded"] and any("no tool returned" in w for w in out["warnings"])


def test_insufficient_evidence_is_signalled(make_agent, real_engine):
    fake = FakeAnthropic(message(text("The indexed evidence does not cover this.")))
    out = make_agent(fake, rag=real_engine).chat("Who won the football world cup in 1998?")
    block = fake.requests[0]["body"]["messages"][0]["content"][1]["text"]
    assert "found no passage" in block and out["evidence_prefetch"]["evidence_found"] is False


def test_validator_flags_clinical_claims_and_uncited_numbers():
    ledger = CitationLedger()
    v = validate_answer("These results are clinically validated for hospitals. Accuracy 0.95.",
                        ledger, tools_used=True)
    assert any("clinical" in w for w in v["warnings"])
    assert any("numbers" in w for w in v["warnings"])
    v = validate_answer("This MNIST study is not clinical validation and cannot diagnose.",
                        ledger, tools_used=False)
    assert v["warnings"] == []


# ------------------------------------------------------------------ conversation memory
def test_multi_turn_history_is_append_only_and_isolated(make_agent):
    fake = FakeAnthropic(message(thinking("sig-1"), text("First answer.")),
                         message(thinking("sig-2"), text("Second answer.")),
                         message(text("Other conversation.")))
    agent = make_agent(fake)
    a = agent.chat("first question about Krum")
    b = agent.chat("and a follow-up", a["conversation_id"])
    assert b["conversation_id"] == a["conversation_id"]
    second = fake.requests[1]["body"]["messages"]
    assert [m["role"] for m in second] == ["user", "assistant", "user"]
    assert second[1]["content"][0] == {"type": "thinking", "thinking": "", "signature": "sig-1"}
    assert second[0] == fake.requests[0]["body"]["messages"][0]  # unchanged prefix
    c = agent.chat("unrelated new question")
    assert c["conversation_id"] != a["conversation_id"]
    assert len(fake.requests[2]["body"]["messages"]) == 1  # no leakage between sessions
    conv = agent.store.get(a["conversation_id"])
    assert len(conv.turns) == 4 and conv.usage.total > 0
    conv.reset()
    assert conv.messages == [] and conv.turns == [] and conv.usage.total == 0
    with pytest.raises(ConversationNotFound):
        agent.store.get("x" * 32)
    with pytest.raises(ConversationNotFound):
        agent.chat("hello", "../../etc/passwd")


def test_failed_turn_is_not_committed(make_agent):
    fake = FakeAnthropic(message(text("ok 1")),
                         message(tool_use("get_project_status", {}, "t1")),
                         error(429, "rate_limit_error", headers={"retry-after": "5"}),
                         message(text("ok 3")))
    agent = make_agent(fake)
    cid = agent.chat("first")["conversation_id"]
    with pytest.raises(LLMRateLimited):
        agent.chat("second", cid)
    conv = agent.store.get(cid)
    assert len(conv.messages) == 2 and len(conv.turns) == 2
    agent.chat("third", cid)
    roles = [m["role"] for m in fake.requests[-1]["body"]["messages"]]
    assert roles == ["user", "assistant", "user"]


def test_refusal_is_reported_and_not_committed(make_agent):
    fake = FakeAnthropic(message(stop_reason="refusal",
                                 stop_details={"type": "refusal", "category": "bio",
                                               "explanation": "x"}))
    agent = make_agent(fake)
    out = agent.chat("something declined")
    assert out["status"] == "refused" and "declined" in out["answer"]
    assert agent.store.get(out["conversation_id"]).messages == []


def test_turn_limit(make_agent):
    fake = FakeAnthropic(message(text("a")), message(text("b")))
    agent = make_agent(fake, max_turns=1)
    cid = agent.chat("one")["conversation_id"]
    with pytest.raises(ConversationLimit):
        agent.chat("two", cid)


# ------------------------------------------------------------------ input checks, offline, secrets
@pytest.mark.parametrize("msg", [
    "Patient email john.doe@example.com has pneumonia",
    "Call 555-123-4567 about the case",
    "MRN: A1234567 shows",
    "DOB: 1980-01-01",
    "SSN 123-45-6789",
])
def test_patient_identifiers_are_rejected_before_any_api_call(make_agent, msg):
    fake = FakeAnthropic()
    with pytest.raises(PatientDataRejected):
        make_agent(fake).chat(msg)
    assert fake.requests == []


@pytest.mark.parametrize("msg", ["", "   ", "x" * 9000, "bad\x00char"])
def test_invalid_messages(make_agent, msg):
    fake = FakeAnthropic()
    with pytest.raises(InvalidRequest):
        make_agent(fake).chat(msg)
    assert fake.requests == []


def test_offline_agent_never_answers(make_agent):
    fake = FakeAnthropic()
    agent = make_agent(fake, key=None)
    agent.provider._client = None  # what a missing key produces
    with pytest.raises(LLMUnavailable, match="offline"):
        agent.chat("What is Krum?")
    assert fake.requests == []


def test_usage_logged_without_content_or_secrets(make_agent):
    fake = FakeAnthropic(message(text("an answer")))
    agent = make_agent(fake)
    agent.chat("a distinctive question about zebra-striped aggregation")
    raw = (agent.settings.data_dir / "audit" / "llm_usage.jsonl").read_text(encoding="utf-8")
    entry = json.loads(raw.splitlines()[-1])
    assert entry["input_tokens"] == 1200 and entry["served_model"] == "claude-opus-5-5"
    assert "zebra" not in raw and TEST_KEY not in raw
    for path in (agent.settings.data_dir / "audit").glob("*.jsonl"):
        assert TEST_KEY not in path.read_text(encoding="utf-8")
