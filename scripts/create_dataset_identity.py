from __future__ import annotations

import argparse
import hashlib
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from securefl.data.datasets import verify_dataset_identity, write_manifest


def main() -> int:
    parser = argparse.ArgumentParser(
        description="Fingerprint already-present dataset files without downloading or loading them."
    )
    parser.add_argument("--dataset", required=True, choices=("mnist", "cifar10"))
    parser.add_argument(
        "--root", required=True, type=Path, help="Existing dataset root, such as data/raw"
    )
    args = parser.parse_args()

    root = args.root if args.root.is_absolute() else ROOT / args.root
    try:
        manifest_path = write_manifest(args.dataset, root)
    except (FileExistsError, FileNotFoundError, ValueError) as exc:
        print(json.dumps({"valid": False, "error": str(exc)}, indent=2))
        return 1
    result = verify_dataset_identity(manifest_path, root)
    result["manifest_sha256"] = hashlib.sha256(manifest_path.read_bytes()).hexdigest()
    print(json.dumps(result, indent=2, sort_keys=True))
    return 0 if result["valid"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
