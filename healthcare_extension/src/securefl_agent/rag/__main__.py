"""Command line: python -m securefl_agent.rag <command>

  download-model        fetch the pinned embedding model (the only networked step)
  status                index, model and freshness status
  update [--rebuild]    incremental index update (or explicit full rebuild)
  search QUERY [...]    hybrid retrieval with citations
  verify                re-read every source and check every chunk citation
"""

from __future__ import annotations

import argparse
import json
import sys

from ..config import load_settings
from ..errors import AgentError
from .config import load_rag_config
from .embeddings import EmbeddingError, download_model, verify_model_files
from .engine import RagEngine, SearchRequest


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="python -m securefl_agent.rag",
                                     description=__doc__.splitlines()[0])
    sub = parser.add_subparsers(dest="command", required=True)
    sub.add_parser("download-model")
    sub.add_parser("status")
    update = sub.add_parser("update")
    update.add_argument("--rebuild", action="store_true")
    search = sub.add_parser("search")
    search.add_argument("query")
    search.add_argument("--top-k", type=int)
    search.add_argument("--mode", choices=["hybrid", "vector", "bm25"], default="hybrid")
    search.add_argument("--source-type", action="append",
                        choices=["document", "release_table", "analysis_table"])
    search.add_argument("--experiment")
    search.add_argument("--full-text", action="store_true")
    sub.add_parser("verify")
    args = parser.parse_args(argv)

    settings = load_settings()
    config = load_rag_config()
    try:
        if args.command == "download-model":
            models = settings.data_dir / "models"
            result = download_model(config.embedding_model, models)
            result["verification"] = verify_model_files(config.embedding_model, models)
            print(json.dumps(result, indent=2))
            return 0
        engine = RagEngine(settings, config=config)
        if args.command == "status":
            status = engine.status()
            status["documents"] = len(status["documents"])
            print(json.dumps(status, indent=2))
        elif args.command == "update":
            print(json.dumps(engine.update_index(rebuild=args.rebuild), indent=2))
        elif args.command == "verify":
            result = engine.verify_citations()
            print(json.dumps(result, indent=2))
            return 0 if not result["failures"] else 1
        elif args.command == "search":
            filters = {k: v for k, v in {"source_types": args.source_type,
                                         "experiment": args.experiment}.items() if v}
            response = engine.search(SearchRequest(query=args.query, top_k=args.top_k,
                                                   mode=args.mode, filters=filters))
            if not args.full_text:
                for r in response["results"]:
                    r["text"] = r["text"][:300] + ("…" if len(r["text"]) > 300 else "")
            print(json.dumps(response, indent=2, ensure_ascii=False))
    except (AgentError, EmbeddingError) as exc:
        print(json.dumps({"error": type(exc).__name__, "message": str(exc)}, indent=2))
        return 2
    return 0


if __name__ == "__main__":
    sys.exit(main())
