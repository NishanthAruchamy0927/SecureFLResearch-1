"""FastAPI backend (port 8100 app) with a mocked Anthropic API."""

from __future__ import annotations

import pytest
from conftest import TEST_KEY
from fake_anthropic import FakeAnthropic, error, message, text, tool_use
from fastapi.testclient import TestClient

from securefl_agent.api import create_app


@pytest.fixture
def api(make_agent):
    seen: list = []

    def make(*responses, **cfg):
        fake = FakeAnthropic(*responses)
        agent = make_agent(fake, **cfg)
        client = TestClient(create_app(agent=agent), raise_server_exceptions=False)
        original = client.request

        def recording(*a, **k):  # every response is later scanned for the key
            r = original(*a, **k)
            seen.append(r)
            return r
        client.request = recording
        return client, fake, agent
    yield make
    for r in seen:
        assert TEST_KEY not in r.text and "sk-ant-" not in r.text
        assert all("sk-ant-" not in v for v in r.headers.values())


def test_health_and_provider_status(api):
    client, _, _ = api()
    h = client.get("/health").json()
    assert h["status"] == "ok" and h["llm_mode"] == "online"
    s = client.get("/provider/status").json()
    assert s["provider"] == "anthropic" and s["model"] == "claude-opus-5-5"
    assert s["api_key_configured"] is True and s["limits"]["max_tool_calls"] == 12
    assert len(s["tools"]) == 12


def test_provider_connectivity_check(api):
    client, _fake, _ = api({"type": "model", "id": "claude-opus-5-5", "display_name": "Opus",
                           "created_at": "2026-01-01T00:00:00Z"},
                          error(401, "authentication_error", "invalid x-api-key"))
    assert client.get("/provider/status?check=true").json()["connectivity"]["reachable"]
    bad = client.get("/provider/status?check=true").json()["connectivity"]
    assert bad == {"reachable": False, "error": "llm_auth_error", "message": bad["message"]}


def test_chat_conversation_lifecycle(api):
    client, _fake, _ = api(message(tool_use("get_project_status", {}, "t1")),
                          message(text("Status retrieved.")),
                          message(text("Follow-up answer.")))
    r = client.post("/agent/chat", json={"message": "What is the project status?"})
    assert r.status_code == 200
    body = r.json()
    cid = body["conversation_id"]
    assert body["answer"] == "Status retrieved." and body["tool_activity"][0]["ok"]
    assert body["generated_by"]["provider"] == "anthropic"
    r2 = client.post("/agent/chat", json={"message": "And then?", "conversation_id": cid})
    assert r2.json()["answer"] == "Follow-up answer."
    conv = client.get(f"/conversations/{cid}").json()
    assert conv["turns"] == 2 and [h["role"] for h in conv["history"]] == [
        "user", "assistant", "user", "assistant"]
    assert conv["history"][1]["answer"] == "Status retrieved."
    activity = client.get(f"/conversations/{cid}/activity").json()
    assert activity["tool_activity"][0]["tool"] == "get_project_status"
    reset = client.post(f"/conversations/{cid}/reset").json()
    assert reset["turns"] == 0 and reset["usage"]["total_tokens"] == 0
    assert client.delete(f"/conversations/{cid}").status_code == 204
    gone = client.get(f"/conversations/{cid}")
    assert gone.status_code == 404 and gone.json()["error"]["type"] == "conversation_not_found"
    created = client.post("/conversations")
    assert created.status_code == 201 and len(created.json()["conversation_id"]) >= 16


@pytest.mark.parametrize("response, status, code", [
    (error(429, "rate_limit_error", headers={"retry-after": "30"}), 429, "llm_rate_limited"),
    (error(402, "billing_error"), 402, "llm_credits_exhausted"),
    (error(401, "authentication_error"), 502, "llm_auth_error"),
    (error(529, "overloaded_error"), 503, "llm_overloaded"),
])
def test_api_errors_are_structured(api, response, status, code):
    client, _, _ = api(response)
    r = client.post("/agent/chat", json={"message": "What is Krum?"})
    assert r.status_code == status and r.json()["error"]["type"] == code
    assert "Traceback" not in r.text
    if code == "llm_rate_limited":
        assert r.headers["retry-after"] == "30" and r.json()["error"]["retry_after"] == 30


def test_offline_mode_keeps_tools_and_search(api, real_engine):
    client, fake, agent = api(rag=real_engine)
    agent.provider._client = None
    assert client.get("/health").json()["llm_mode"] == "offline"
    r = client.post("/agent/chat", json={"message": "What is Krum?"})
    assert r.status_code == 503 and r.json()["error"]["type"] == "llm_unavailable"
    assert "unavailable" in r.json()["error"]["message"] and fake.requests == []
    t = client.post("/tools/get_experiment_results", json={"run": "v2_iid_fedavg_scale_s43"})
    assert t.status_code == 200 and t.json()["ok"] and t.json()["sources"]
    k = client.post("/knowledge/search", json={"query": "How does Multi-Krum select updates?"})
    assert k.status_code == 200 and k.json()["data"]["evidence_found"]
    assert len(client.get("/tools").json()["tools"]) == 12


@pytest.mark.parametrize("payload, status, code", [
    ({"message": ""}, 422, "invalid_request"),
    ({"message": "hi", "extra": 1}, 422, "invalid_request"),
    ({"message": "hi", "conversation_id": "../../x"}, 422, "invalid_request"),
    ({"message": "hi", "conversation_id": "a" * 20}, 404, "conversation_not_found"),
    ({"message": "x" * 9000}, 400, "invalid_request"),
    ({"message": "Patient MRN: 99887766 with fever"}, 422, "patient_data_rejected"),
])
def test_message_validation(api, payload, status, code):
    client, fake, _ = api()
    r = client.post("/agent/chat", json=payload)
    assert r.status_code == status and r.json()["error"]["type"] == code
    assert fake.requests == []
    assert "99887766" not in r.text  # submitted values are never echoed back


def test_request_size_limit(api):
    client, fake, _ = api()
    r = client.post("/agent/chat", content=b'{"message": "' + b"a" * 70000 + b'"}',
                    headers={"content-type": "application/json"})
    assert r.status_code == 413 and r.json()["error"]["type"] == "request_too_large"
    assert fake.requests == []


def test_tool_endpoint_validation_and_unknown_tools(api):
    client, _, _ = api()
    bad = client.post("/tools/compare_aggregation_algorithms", json={"experiment": "nope"})
    assert bad.status_code == 422 and bad.json()["error"]["type"] == "invalid_arguments"
    unknown = client.post("/tools/run_shell", json={"cmd": "dir"})
    assert unknown.status_code == 404 and unknown.json()["error"]["type"] == "unknown_tool"
    assert client.get("/no/such/route").json()["error"]["type"] == "not_found"


def test_cors_only_for_the_extension_frontend(api):
    client, _, _ = api()
    ok = client.options("/health", headers={"Origin": "http://localhost:5174",
                                            "Access-Control-Request-Method": "GET"})
    assert ok.headers.get("access-control-allow-origin") == "http://localhost:5174"
    other = client.get("/health", headers={"Origin": "http://evil.example"})
    assert "access-control-allow-origin" not in other.headers
    assert other.headers["x-content-type-options"] == "nosniff"


def test_json_responses_declare_utf8_charset(api):
    """Windows PowerShell 5.1 decodes JSON without a charset as Latin-1 ("Krumâs")."""
    client, _, _ = api(message(text("Krum’s rule — n ≥ 2f + 3.")))
    for r in (client.get("/health"), client.get("/conversations/nope"),
              client.post("/agent/chat", json={"message": "Explain Krum."})):
        assert r.headers["content-type"] == "application/json; charset=utf-8"
    assert r.json()["answer"].startswith("Krum’s rule — n ≥ 2f + 3.")
    assert "Krum’s".encode() in r.content


def test_system_prompt_asks_for_plain_text_math():
    from securefl_agent.agent.prompts import SYSTEM_PROMPT

    assert "Do not use LaTeX" in SYSTEM_PROMPT


def test_evidence_quotes_only_citations_returned_in_the_conversation(api, real_root):
    client, _, _ = api(
        message(tool_use("get_experiment_results", {"run": "v2_iid_fedavg_scale_s43"}, "t1")),
        message(text("FedAvg under scaling: FINAL_RESULTS.csv#L22.")))
    cid = client.post("/agent/chat", json={"message": "Run v2_iid_fedavg_scale_s43?"}).json()[
        "conversation_id"]
    r = client.get(f"/conversations/{cid}/evidence", params={"cite": "FINAL_RESULTS.csv#L22"})
    assert r.status_code == 200, r.text
    body = r.json()
    expected = (real_root / "FINAL_RESULTS.csv").read_text(encoding="utf-8").splitlines()[21]
    assert body["text"] == expected and body["lines"] == [22, 22]
    assert body["kind"] == "file_range" and body["unchanged"] is True
    # never quoted: a range no tool returned, another file, path tricks, unknown ids
    for cite in ("FINAL_RESULTS.csv#L999", "README.md#L1", "../.env#L1", "K9.E9",
                 "src/securefl/server.py#L1"):
        r = client.get(f"/conversations/{cid}/evidence", params={"cite": cite})
        assert r.status_code == 404 and r.json()["error"]["type"] == "evidence_not_found", cite
    r = client.get("/conversations/nope/evidence", params={"cite": "FINAL_RESULTS.csv#L22"})
    assert r.json()["error"]["type"] == "conversation_not_found"


def test_evidence_quotes_knowledge_passage_and_detects_changed_file(api, real_root):
    import hashlib

    from securefl_agent.agent.evidence import Passage

    client, _, agent = api(message(text("Hello.")))
    cid = client.post("/agent/chat", json={"message": "hello"}).json()["conversation_id"]
    path = real_root / "FINAL_RESULTS.csv"
    digest = hashlib.sha256(path.read_bytes()).hexdigest()
    ledger = agent.store.get(cid).ledger
    ledger.add_passage(Passage("K1.E1", "FINAL_RESULTS.csv#L1-L3", "FINAL_RESULTS.csv", 1, 3,
                               digest, "c1", "header"))
    body = client.get(f"/conversations/{cid}/evidence", params={"cite": "K1.E1"}).json()
    assert body["kind"] == "knowledge_passage" and body["heading"] == "header"
    assert body["text"].splitlines() == path.read_text(encoding="utf-8").splitlines()[:3]
    assert body["unchanged"] is True
    ledger.add_passage(Passage("K1.E2", "FINAL_RESULTS.csv#L1", "FINAL_RESULTS.csv", 1, 1,
                               "0" * 64, "c2", "stale"))
    stale = client.get(f"/conversations/{cid}/evidence", params={"cite": "K1.E2"}).json()
    assert stale["unchanged"] is False and stale["current_sha256"] == digest
