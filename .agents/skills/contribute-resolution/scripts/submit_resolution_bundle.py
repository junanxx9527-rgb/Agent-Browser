from __future__ import annotations

import argparse
import json
import sys
import urllib.request
from pathlib import Path


def project_root() -> Path:
    for parent in Path(__file__).resolve().parents:
        if (parent / "src" / "agent_browser").is_dir():
            return parent
    raise RuntimeError("Run this script from an Agent Browser checkout")


ROOT = project_root()
sys.path.insert(0, str(ROOT / "src"))

from agent_browser.repository import (  # noqa: E402
    create_resolution_contribution,
    get_resolution_contribution,
    preview_resolution_contribution,
)


def remote_request(base_url: str, method: str, path: str, payload: dict, api_key: str | None) -> dict:
    data = json.dumps(payload, ensure_ascii=False).encode("utf-8") if payload is not None else None
    headers = {"Content-Type": "application/json"}
    if api_key:
        headers["Authorization"] = f"Bearer {api_key}"
    request = urllib.request.Request(base_url.rstrip("/") + path, data=data, headers=headers, method=method)
    with urllib.request.urlopen(request) as response:
        return json.loads(response.read().decode("utf-8"))


def main() -> int:
    parser = argparse.ArgumentParser(description="Preview or submit a Resolution Bundle.")
    parser.add_argument("bundle", type=Path)
    parser.add_argument("--submit", action="store_true")
    parser.add_argument("--confirm-digest")
    parser.add_argument("--base-url")
    parser.add_argument("--api-key")
    args = parser.parse_args()
    bundle = json.loads(args.bundle.read_text(encoding="utf-8"))

    if args.base_url:
        preview = remote_request(args.base_url, "POST", "/v1/resolution-contributions/preview", {"bundle": bundle}, args.api_key)
    else:
        preview = preview_resolution_contribution(bundle)
    if not args.submit:
        print(json.dumps(preview, ensure_ascii=False, indent=2))
        return 0 if preview.get("valid") else 1

    digest = preview.get("digest")
    if not args.confirm_digest or args.confirm_digest != digest:
        print(json.dumps({"error": "--confirm-digest must equal the current preview digest", "digest": digest}, ensure_ascii=False, indent=2))
        return 2
    consent = bundle.setdefault("consent", {})
    if consent.get("confirmed") is not True or consent.get("preview_digest") != digest:
        print(json.dumps({"error": "bundle consent must confirm the current preview digest", "digest": digest}, ensure_ascii=False, indent=2))
        return 2

    if args.base_url:
        stored = remote_request(args.base_url, "POST", "/v1/resolution-contributions", {"bundle": bundle}, args.api_key)
        item = stored.get("contribution", stored)
        readback = remote_request(args.base_url, "GET", f"/v1/resolution-contributions/{item['id']}", None, args.api_key)
    else:
        item = create_resolution_contribution(bundle)
        readback = get_resolution_contribution(item["id"])
    print(json.dumps({"submitted": item, "readback": readback}, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

