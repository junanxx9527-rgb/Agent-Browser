from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path


def project_root() -> Path:
    for parent in Path(__file__).resolve().parents:
        if (parent / "src" / "agent_browser").is_dir():
            return parent
    raise RuntimeError("Run this script from an Agent Browser checkout")


ROOT = project_root()
sys.path.insert(0, str(ROOT / "src"))

from agent_browser.repository import load_workflows  # noqa: E402
from agent_browser.resolution import validate_resolution_bundle  # noqa: E402


def main() -> int:
    parser = argparse.ArgumentParser(description="Validate an Agent Browser Resolution Bundle.")
    parser.add_argument("bundle", type=Path)
    parser.add_argument("--require-consent", action="store_true")
    args = parser.parse_args()
    payload = json.loads(args.bundle.read_text(encoding="utf-8"))
    result = validate_resolution_bundle(
        payload,
        require_consent=args.require_consent,
        existing_workflow_ids={item.id for item in load_workflows()},
    )
    print(json.dumps(result, ensure_ascii=False, indent=2))
    return 0 if result["valid"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
