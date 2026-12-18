"""Settings for the extension, read from environment variables and ``healthcare_extension/.env``.

* The original project is located read-only; the extension's state stays outside it.
* LLM settings (Stage 4): the provider is ``offline``, ``gemini`` (Google Gemini, the
  configured default) or ``anthropic``. The API key is read here, held in a :class:`Secret`
  that never prints its value, and is used only by the backend's provider. A missing key
  (or, for Gemini, a missing model) means offline mode, never an error at start.
* ``load_settings()`` with no argument reads ``os.environ`` plus the ``.env`` file
  (real environment variables win). With an explicit ``env`` dict only that dict is used,
  so tests never pick up a developer's ``.env``.
"""

from __future__ import annotations

import os
import re
from dataclasses import dataclass, field
from pathlib import Path

EXTENSION_ROOT = Path(__file__).resolve().parents[2]
DEFAULT_PROJECT_ROOT = Path(r"D:\SecureFLResearch-main")
DOTENV_PATH = EXTENSION_ROOT / ".env"
ENABLED_PROVIDERS = {"offline", "gemini", "anthropic"}
KNOWN_PROVIDERS = {"offline", "gemini", "anthropic", "openai_compatible"}
DEFAULT_MODEL = "claude-opus-5-5"  # Anthropic only; override with AGENT_LLM_MODEL
# Gemini has no built-in default: GEMINI_MODEL (or AGENT_LLM_MODEL) must name the model.
EFFORT_LEVELS = {"low", "medium", "high", "xhigh", "max", "none"}
_MODEL_ID = re.compile(r"^[a-z0-9][a-z0-9.\-]{2,79}$")


class ConfigError(ValueError):
    """Raised when the extension's configuration is unsafe or invalid."""


class Secret:
    """A credential that never appears in repr, str, logs or JSON."""

    __slots__ = ("_value",)

    def __init__(self, value: str | None):
        self._value = (value or "").strip() or None

    def get(self) -> str | None:
        return self._value

    def __bool__(self) -> bool:
        return self._value is not None

    def __repr__(self) -> str:
        return "Secret(set)" if self._value else "Secret(unset)"

    __str__ = __repr__

    def __eq__(self, other: object) -> bool:
        return isinstance(other, Secret) and other._value == self._value

    def __hash__(self) -> int:
        return hash(("Secret", bool(self._value)))


@dataclass(frozen=True)
class AgentConfig:
    """LLM and agent-loop limits. Every value can be overridden from the environment."""

    model: str = DEFAULT_MODEL
    effort: str = "medium"
    max_output_tokens: int = 16000
    request_timeout_s: float = 120.0
    max_retries: int = 2
    fallbacks: bool = True
    max_llm_rounds: int = 6
    max_tool_calls: int = 12
    tool_timeout_s: float = 30.0
    tool_result_max_chars: int = 24000
    max_message_chars: int = 8000
    max_turns: int = 30
    max_conversations: int = 100
    conversation_ttl_min: int = 120
    max_tokens_per_conversation: int = 600_000
    rag_prefetch: bool = True
    rag_prefetch_top_k: int = 5
    anthropic_auth: str = "api_key"  # api_key | profile (``ant auth login``)


@dataclass(frozen=True)
class Settings:
    project_root: Path
    data_dir: Path
    llm_provider: str
    api_port: int
    frontend_port: int
    anthropic_api_key: Secret = field(default_factory=lambda: Secret(None), repr=False)
    gemini_api_key: Secret = field(default_factory=lambda: Secret(None), repr=False)
    agent: AgentConfig = field(default_factory=AgentConfig)


def _is_within(child: Path, parent: Path) -> bool:
    try:
        child.relative_to(parent)
    except ValueError:
        return False
    return True


def read_dotenv(path: Path = DOTENV_PATH) -> dict[str, str]:
    """Minimal KEY=VALUE reader: comments, blank lines, optional quotes; no expansion."""
    if not path.is_file():
        return {}
    values: dict[str, str] = {}
    for raw in path.read_text(encoding="utf-8-sig").splitlines():
        line = raw.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, _, value = line.partition("=")
        key = key.strip()
        if key.startswith("export "):
            key = key[7:].strip()
        if not re.fullmatch(r"[A-Za-z_][A-Za-z0-9_]*", key):
            continue
        value = value.strip()
        if len(value) >= 2 and value[0] == value[-1] and value[0] in "\"'":
            value = value[1:-1]
        elif " #" in value:
            value = value.split(" #", 1)[0].rstrip()
        values[key] = value
    return values


def _int(env: dict[str, str], name: str, default: int, lo: int, hi: int) -> int:
    raw = env.get(name) or str(default)
    try:
        value = int(raw)
    except ValueError as exc:
        raise ConfigError(f"{name} must be an integer, got {raw!r}.") from exc
    if not lo <= value <= hi:
        raise ConfigError(f"{name} must be between {lo} and {hi}.")
    return value


def _float(env: dict[str, str], name: str, default: float, lo: float, hi: float) -> float:
    raw = env.get(name) or str(default)
    try:
        value = float(raw)
    except ValueError as exc:
        raise ConfigError(f"{name} must be a number, got {raw!r}.") from exc
    if not lo <= value <= hi:
        raise ConfigError(f"{name} must be between {lo} and {hi}.")
    return value


def _bool(env: dict[str, str], name: str, default: bool) -> bool:
    raw = (env.get(name) or "").strip().lower()
    if not raw:
        return default
    if raw in {"1", "true", "yes", "on", "default"}:
        return True
    if raw in {"0", "false", "no", "off", "none"}:
        return False
    raise ConfigError(f"{name} must be true or false, got {raw!r}.")


def load_agent_config(env: dict[str, str], provider: str = "anthropic") -> AgentConfig:
    if provider == "gemini":
        model = (env.get("AGENT_LLM_MODEL") or env.get("GEMINI_MODEL") or "").strip()
    else:
        model = (env.get("AGENT_LLM_MODEL") or DEFAULT_MODEL).strip()
    if model and not _MODEL_ID.fullmatch(model):
        raise ConfigError(f"Model id {model!r} (AGENT_LLM_MODEL / GEMINI_MODEL) is not valid.")
    effort = (env.get("AGENT_LLM_EFFORT") or "medium").strip().lower()
    if effort not in EFFORT_LEVELS:
        raise ConfigError(f"AGENT_LLM_EFFORT must be one of {sorted(EFFORT_LEVELS)}.")
    auth = (env.get("AGENT_ANTHROPIC_AUTH") or "api_key").strip().lower()
    if auth not in {"api_key", "profile"}:
        raise ConfigError("AGENT_ANTHROPIC_AUTH must be 'api_key' or 'profile'.")
    return AgentConfig(
        model=model,
        effort=effort,
        max_output_tokens=_int(env, "AGENT_LLM_MAX_OUTPUT_TOKENS", 16000, 256, 64000),
        request_timeout_s=_float(env, "AGENT_LLM_TIMEOUT_S", 120.0, 5.0, 900.0),
        max_retries=_int(env, "AGENT_LLM_MAX_RETRIES", 2, 0, 5),
        fallbacks=_bool(env, "AGENT_LLM_FALLBACKS", True),
        max_llm_rounds=_int(env, "AGENT_MAX_LLM_ROUNDS", 6, 1, 20),
        max_tool_calls=_int(env, "AGENT_MAX_TOOL_CALLS", 12, 0, 50),
        tool_timeout_s=_float(env, "AGENT_TOOL_TIMEOUT_S", 30.0, 1.0, 300.0),
        tool_result_max_chars=_int(env, "AGENT_TOOL_RESULT_MAX_CHARS", 24000, 2000, 200000),
        max_message_chars=_int(env, "AGENT_MAX_MESSAGE_CHARS", 8000, 100, 32000),
        max_turns=_int(env, "AGENT_MAX_TURNS", 30, 1, 200),
        max_conversations=_int(env, "AGENT_MAX_CONVERSATIONS", 100, 1, 10000),
        conversation_ttl_min=_int(env, "AGENT_CONVERSATION_TTL_MIN", 120, 1, 10080),
        max_tokens_per_conversation=_int(env, "AGENT_MAX_TOKENS_PER_CONVERSATION", 600_000,
                                         10_000, 50_000_000),
        rag_prefetch=_bool(env, "AGENT_RAG_PREFETCH", True),
        rag_prefetch_top_k=_int(env, "AGENT_RAG_PREFETCH_TOP_K", 5, 1, 10),
        anthropic_auth=auth,
    )


def load_settings(env: dict[str, str] | None = None) -> Settings:
    if env is None:
        env = {**read_dotenv(), **os.environ}  # real environment wins over .env
    else:
        env = dict(env)

    project_root = Path(env.get("SECUREFL_PROJECT_ROOT") or DEFAULT_PROJECT_ROOT).resolve()
    if not (project_root / "src" / "securefl").is_dir():
        raise ConfigError(
            f"SECUREFL_PROJECT_ROOT={project_root} does not contain src/securefl; "
            "point it at the original SecureFLResearch project."
        )

    data_dir = Path(env.get("AGENT_DATA_DIR") or EXTENSION_ROOT / "var").resolve()
    # Anything written inside the original repo would break its provenance gate.
    if _is_within(data_dir, project_root):
        raise ConfigError("AGENT_DATA_DIR must be outside the original project.")
    if _is_within(EXTENSION_ROOT, project_root):
        raise ConfigError("The extension must not live inside the original project.")

    provider = (env.get("AGENT_LLM_PROVIDER") or "offline").strip().lower()
    if provider not in KNOWN_PROVIDERS:
        raise ConfigError(
            f"Unknown AGENT_LLM_PROVIDER {provider!r}; expected one of {sorted(KNOWN_PROVIDERS)}."
        )
    if provider not in ENABLED_PROVIDERS:
        raise ConfigError(
            f"AGENT_LLM_PROVIDER={provider!r} is not available yet; "
            f"enabled: {sorted(ENABLED_PROVIDERS)}."
        )

    def port(name: str, default: int) -> int:
        value = _int(env, name, default, 1024, 65535)
        if value in (8000, 5173):
            raise ConfigError(f"{name}={value} is used by the original project.")
        return value

    return Settings(
        project_root=project_root,
        data_dir=data_dir,
        llm_provider=provider,
        api_port=port("AGENT_API_PORT", 8100),
        frontend_port=port("AGENT_FRONTEND_PORT", 5174),
        anthropic_api_key=Secret(env.get("ANTHROPIC_API_KEY")),
        gemini_api_key=Secret(env.get("GEMINI_API_KEY")),
        agent=load_agent_config(env, provider),
    )
