"""Run the agent API: ``python -m securefl_agent.api`` (binds 127.0.0.1 only)."""

from __future__ import annotations

import uvicorn

from ..config import load_settings
from ..llm.redaction import install_log_redaction
from .app import create_app


def main() -> None:
    settings = load_settings()
    app = create_app(settings)
    install_log_redaction()
    uvicorn.run(app, host="127.0.0.1", port=settings.api_port, log_level="info",
                server_header=False)


if __name__ == "__main__":
    main()
