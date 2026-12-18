"""Error types shared by the sandbox, data layer and tools."""

from __future__ import annotations


class AgentError(Exception):
    """Base class. ``code`` is the stable machine-readable error type."""

    code = "internal_error"


class AccessDenied(AgentError):
    """A path is outside the approved, read-only research files."""

    code = "access_denied"


class DataUnavailable(AgentError):
    """An approved file or record does not exist."""

    code = "data_unavailable"


class DataInvalid(AgentError):
    """An approved file exists but cannot be parsed or fails validation."""

    code = "data_invalid"


class InvalidRequest(AgentError):
    """Arguments are well-typed but describe something that cannot be answered."""

    code = "invalid_request"
