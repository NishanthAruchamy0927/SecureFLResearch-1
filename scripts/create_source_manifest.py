from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from securefl.provenance import source_manifest_path, verify_source_manifest, write_source_manifest


def main() -> int:
    parser = argparse.ArgumentParser(
        description="Create or verify the source-content manifest without including generated outputs."
    )
    parser.add_argument(
        "--output",
        type=Path,
        help="Manifest output path (default: reports/SOURCE_REVISION_MANIFEST.json)",
    )
    parser.add_argument(
        "--verify",
        action="store_true",
        help="Verify manifest paths and hashes without changing any file.",
    )
    parser.add_argument(
        "--preserve-existing",
        type=Path,
        help="Archive an existing output manifest here before replacing it.",
    )
    args = parser.parse_args()
    output = args.output.resolve() if args.output else source_manifest_path(ROOT)

    if args.verify:
        if args.preserve_existing:
            parser.error("--preserve-existing cannot be used with --verify")
        result = verify_source_manifest(ROOT, output)
        print(json.dumps(result, indent=2, sort_keys=True))
        return 0 if result["valid"] else 1

    path = write_source_manifest(
        ROOT,
        output,
        preserve_existing_to=args.preserve_existing,
    )
    result = verify_source_manifest(ROOT, path)
    print(json.dumps(result, indent=2, sort_keys=True))
    return 0 if result["valid"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
