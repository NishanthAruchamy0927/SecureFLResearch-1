"""ONE small, real LLM API call through the full agent (may cost real money or free quota).

Works with the configured provider (gemini or anthropic). Run only after explicit approval,
with AGENT_LLM_PROVIDER plus that provider's key (and GEMINI_MODEL for Gemini) in
healthcare_extension/.env:

    .venv\\Scripts\\python.exe scripts\\live_smoke_test.py --i-approve-a-paid-api-call

Limits for this run: at most 3 model rounds, 3 tool calls, 2,000 output tokens (low effort for Claude).
Prints the answer, tool activity, citation check and token usage. Writes nothing except
the normal extension audit logs under var/audit/.
"""

from __future__ import annotations

import argparse
import json
import sys
from dataclasses import replace

from securefl_agent.agent import build_agent
from securefl_agent.config import load_settings
from securefl_agent.errors import AgentError

QUESTION = ("In two or three sentences: what condition on the number of clients n and assumed "
            "attackers f does this project require for Krum? Cite the evidence.")
PRICES = {"claude-opus-5-5": (4.0, 20.0), "claude-sonnet-5-5": (2.0, 10.0),
          "claude-haiku-5-5": (0.10, 0.50)}


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--i-approve-a-paid-api-call", action="store_true", dest="approved")
    args = parser.parse_args()
    if not args.approved:
        print("Refusing to call the paid API without --i-approve-a-paid-api-call.")
        return 2
    settings = load_settings()
    if settings.llm_provider == "offline":
        print("Set AGENT_LLM_PROVIDER=gemini, GEMINI_API_KEY and GEMINI_MODEL in "
              "healthcare_extension/.env")
        return 2
    settings = replace(settings, agent=replace(settings.agent, max_llm_rounds=3,
                                               max_tool_calls=3, max_output_tokens=2000,
                                               effort="low"))
    agent = build_agent(settings)
    status = agent.provider.status()
    if not agent.provider.available():
        print(json.dumps({"offline": status.get("reason")}, indent=2))
        return 2
    try:
        out = agent.chat(QUESTION)
    except AgentError as exc:
        print(json.dumps({"error": exc.code, "message": str(exc)}, indent=2))
        return 1
    usage = out["usage"]["turn"]
    model = settings.agent.model
    # Prices are known here only for Claude models; Gemini pricing depends on model and plan.
    price_in, price_out = PRICES.get(model, (None, None))
    cost = None
    if price_in is not None:
        cost = ((usage["input_tokens"] + usage["cache_creation_input_tokens"] * 1.25
                 + usage["cache_read_input_tokens"] * 0.1) * price_in
                + usage["output_tokens"] * price_out) / 1e6
    print(json.dumps({
        "answer": out["answer"], "status": out["status"], "generated_by": out["generated_by"],
        "tool_activity": [{k: a.get(k) for k in ("kind", "tool", "ok", "error_type")}
                          for a in out["tool_activity"]],
        "citations_verified": [v["citation"] for v in out["validation"]["verified"]],
        "citations_unverified": [v["citation"] for v in out["validation"]["unverified"]],
        "warnings": out["warnings"], "usage": out["usage"],
        "estimated_cost_usd": round(cost, 4) if cost is not None else "not estimated (see your provider's pricing)",
    }, indent=2, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    sys.exit(main())
