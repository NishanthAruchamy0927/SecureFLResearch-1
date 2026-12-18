from pathlib import Path

import pytest

import securefl_agent
from securefl_agent.config import EXTENSION_ROOT, ConfigError, load_settings


@pytest.fixture
def fake_project(tmp_path: Path) -> Path:
    root = tmp_path / "original"
    (root / "src" / "securefl").mkdir(parents=True)
    return root


def test_version():
    assert securefl_agent.__version__ == "0.0.1"


def test_defaults(fake_project: Path):
    s = load_settings({"SECUREFL_PROJECT_ROOT": str(fake_project)})
    assert s.project_root == fake_project.resolve()
    assert s.llm_provider == "offline"
    assert (s.api_port, s.frontend_port) == (8100, 5174)
    assert s.data_dir == (EXTENSION_ROOT / "var").resolve()


def test_rejects_non_project_root(tmp_path: Path):
    with pytest.raises(ConfigError, match="src/securefl"):
        load_settings({"SECUREFL_PROJECT_ROOT": str(tmp_path)})


def test_rejects_data_dir_inside_original(fake_project: Path):
    with pytest.raises(ConfigError, match="outside the original"):
        load_settings(
            {
                "SECUREFL_PROJECT_ROOT": str(fake_project),
                "AGENT_DATA_DIR": str(fake_project / "agent_state"),
            }
        )


def test_openai_compatible_not_enabled(fake_project: Path):
    with pytest.raises(ConfigError, match="not available yet"):
        load_settings({"SECUREFL_PROJECT_ROOT": str(fake_project),
                       "AGENT_LLM_PROVIDER": "openai_compatible"})


def test_unknown_provider(fake_project: Path):
    with pytest.raises(ConfigError, match="Unknown"):
        load_settings({"SECUREFL_PROJECT_ROOT": str(fake_project), "AGENT_LLM_PROVIDER": "x"})


@pytest.mark.parametrize("port", ["8000", "5173", "80", "abc"])
def test_rejects_bad_or_conflicting_ports(fake_project: Path, port: str):
    with pytest.raises(ConfigError):
        load_settings({"SECUREFL_PROJECT_ROOT": str(fake_project), "AGENT_API_PORT": port})


def test_extension_is_outside_real_original():
    original = Path(r"D:\SecureFLResearch-main")
    if not original.exists():
        pytest.skip("original project not present on this machine")
    s = load_settings({"SECUREFL_PROJECT_ROOT": str(original)})
    assert s.project_root == original.resolve()
    with pytest.raises(ValueError):
        EXTENSION_ROOT.relative_to(original.resolve())


def test_dotenv_reader(tmp_path: Path):
    from securefl_agent.config import read_dotenv

    env = tmp_path / ".env"
    env.write_text("# comment\n\nANTHROPIC_API_KEY=\"sk-ant-quoted\"\nexport AGENT_LLM_MODEL=claude-x"
                   " # trailing\nBAD KEY=1\nAGENT_LLM_PROVIDER=anthropic\n", encoding="utf-8")
    values = read_dotenv(env)
    assert values == {"ANTHROPIC_API_KEY": "sk-ant-quoted", "AGENT_LLM_MODEL": "claude-x",
                      "AGENT_LLM_PROVIDER": "anthropic"}
    assert read_dotenv(tmp_path / "missing.env") == {}


def test_explicit_env_never_reads_dotenv(fake_project: Path, monkeypatch):
    from securefl_agent import config

    def forbidden(*a, **k):
        raise AssertionError(".env must not be read when an explicit env is given")

    monkeypatch.setattr(config, "read_dotenv", forbidden)
    s = load_settings({"SECUREFL_PROJECT_ROOT": str(fake_project)})
    assert s.llm_provider == "offline" and not s.anthropic_api_key


def test_real_environment_overrides_dotenv(fake_project: Path, monkeypatch):
    from securefl_agent import config

    monkeypatch.setattr(config, "read_dotenv", lambda *a, **k: {
        "SECUREFL_PROJECT_ROOT": str(fake_project), "AGENT_LLM_MODEL": "from-dotenv-x"})
    monkeypatch.setenv("AGENT_LLM_MODEL", "from-env-y")
    monkeypatch.delenv("SECUREFL_PROJECT_ROOT", raising=False)
    assert load_settings().agent.model == "from-env-y"


def test_anthropic_without_key_starts_offline(fake_project: Path):
    s = load_settings({"SECUREFL_PROJECT_ROOT": str(fake_project),
                       "AGENT_LLM_PROVIDER": "anthropic"})
    assert s.llm_provider == "anthropic" and not s.anthropic_api_key
    assert "sk-" not in repr(s)


@pytest.mark.parametrize("name, value", [
    ("AGENT_LLM_MODEL", "Claude Opus!"), ("AGENT_LLM_EFFORT", "extreme"),
    ("AGENT_MAX_TOOL_CALLS", "1000"), ("AGENT_LLM_MAX_OUTPUT_TOKENS", "0"),
    ("AGENT_LLM_FALLBACKS", "maybe"), ("AGENT_ANTHROPIC_AUTH", "password"),
])
def test_invalid_agent_settings(fake_project: Path, name: str, value: str):
    with pytest.raises(ConfigError):
        load_settings({"SECUREFL_PROJECT_ROOT": str(fake_project), name: value})
