"""Shared fixtures.

* ``real_root``: the original project (read-only). Tests needing it are skipped when
  it is absent.
* ``registry``: the 11 tools over the real project, auditing into a temp directory.
* ``mini_project``: a temporary copy of a FEW real files from the original project
  (copied read-only into tmp_path) that tests may then delete or corrupt. It is test
  scaffolding for failure handling, never used to produce results.
"""

from __future__ import annotations

import shutil
from pathlib import Path

import pytest

from securefl_agent.audit import AuditLog
from securefl_agent.config import Settings
from securefl_agent.sandbox import ProjectSandbox
from securefl_agent.tools import TOOL_SPECS, build_registry
from securefl_agent.tools.base import ToolRegistry

REAL_ROOT = Path(r"D:\SecureFLResearch-main")


@pytest.fixture(scope="session")
def real_root() -> Path:
    if not (REAL_ROOT / "src" / "securefl").is_dir():
        pytest.skip("original SecureFLResearch project not present")
    return REAL_ROOT


@pytest.fixture
def registry(real_root: Path, tmp_path: Path) -> ToolRegistry:
    settings = Settings(project_root=real_root, data_dir=tmp_path / "agent_var",
                        llm_provider="offline", api_port=8100, frontend_port=5174)
    return build_registry(settings)


MINI_FILES = (
    "FINAL_RESULTS.csv",
    "AGGREGATOR_COMPARISON.csv",
    "ATTACK_ANALYSIS.csv",
    "CLIENT_SELECTION_ANALYSIS.csv",
    "LIMITATIONS.md",
    "README.md",
    "reports/protocol_v2/run_log.csv",
    "reports/protocol_v2/runs_not_completed.csv",
    "reports/protocol_v2/reproducibility_check.csv",
    "results_v2/v2_iid_fedavg_scale_s43/metrics.csv",
    "results_v2/v2_iid_fedavg_scale_s43/config.json",
    "results_v2/v2_iid_fedavg_scale_s43/summary.json",
    "results_v2/v2_iid_fedavg_scale_s43/run_status.json",
    "src/securefl/validation.py",
)


@pytest.fixture
def mini_project(real_root: Path, tmp_path: Path) -> Path:
    root = tmp_path / "mini"
    for rel in MINI_FILES:
        target = root / rel
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(real_root / rel, target)
    return root


def make_registry(root: Path, tmp_path: Path) -> ToolRegistry:
    registry = ToolRegistry(ProjectSandbox(root), AuditLog(tmp_path / "audit.jsonl"))
    for spec in TOOL_SPECS:
        registry.register(spec)
    return registry


# ---------------------------------------------------------------- RAG fixtures
EXTENSION_MODELS = Path(__file__).resolve().parents[1] / "var" / "models"


def rag_settings(project_root: Path, data_dir: Path) -> Settings:
    return Settings(project_root=project_root, data_dir=data_dir, llm_provider="offline",
                    api_port=8100, frontend_port=5174)


@pytest.fixture(scope="session")
def models_root() -> Path:
    from securefl_agent.rag.config import load_rag_config
    from securefl_agent.rag.embeddings import verify_model_files

    status = verify_model_files(load_rag_config().embedding_model, EXTENSION_MODELS)
    if any(v != "ok" for v in status.values()):
        pytest.skip(f"embedding model not downloaded ({status}); run "
                    "'python -m securefl_agent.rag download-model'")
    return EXTENSION_MODELS


@pytest.fixture(scope="session")
def provider(models_root):
    from securefl_agent.rag.config import load_rag_config
    from securefl_agent.rag.embeddings import OnnxBgeProvider

    return OnnxBgeProvider(load_rag_config().embedding_model, models_root)


@pytest.fixture(scope="session")
def real_engine(real_root, provider, tmp_path_factory):
    """Index of the REAL project, built once per session into a temp data dir."""
    from securefl_agent.rag import RagEngine

    data_dir = tmp_path_factory.mktemp("rag_real")
    engine = RagEngine(rag_settings(real_root, data_dir), provider=provider)
    engine.build_report = engine.update_index()
    return engine


# ---------------------------------------------------------------- Stage 4 agent fixtures
TEST_KEY = "sk-ant-api03-TESTKEY-abcdefghijklmnopqrstuvwxyz0123456789"


@pytest.fixture
def make_agent(real_root, tmp_path):
    """Agent over the REAL read-only tools with a scripted (mocked) Anthropic API."""
    from dataclasses import replace

    from securefl_agent.agent import ResearchAgent
    from securefl_agent.config import AgentConfig, Secret
    from securefl_agent.llm.anthropic_provider import AnthropicProvider

    def make(fake, *, rag=None, key=TEST_KEY, **cfg):
        cfg.setdefault("rag_prefetch", rag is not None)
        settings = replace(rag_settings(real_root, tmp_path / "agent_var"),
                           llm_provider="anthropic", anthropic_api_key=Secret(key),
                           agent=AgentConfig(**cfg))
        registry = build_registry(settings)
        if rag is not None:
            registry.services["rag"] = rag
        provider = AnthropicProvider(settings.agent, settings.anthropic_api_key,
                                     client=fake.client(api_key=key or TEST_KEY))
        return ResearchAgent(settings, registry, provider)
    return make
