"""Rebuild the distributable without any user state, drafts or local caches."""
import hashlib
import json
from pathlib import Path
from zipfile import ZipFile, ZipInfo, ZIP_STORED

root = Path(__file__).resolve().parents[1]
manifest = json.loads((root / "manifest.json").read_text(encoding="utf8"))
version = manifest["version"]
out = root / "dist"
out.mkdir(exist_ok=True)
artifact = out / f"agent-brokerage-explorer-{version}.mcpb"
files = [root / name for name in ("manifest.json", "LICENSE", "explorer.py", "EXPLORER.md")]
files.extend((root / "src/agent_browser").glob("*.py"))
files.extend((root / "schemas").glob("*.json"))
for group in ("cases", "workflows", "resolutions"):
    files.extend((root / "data" / group).glob("*.json"))
with ZipFile(artifact, "w", compression=ZIP_STORED) as archive:
    for path in sorted(files, key=lambda p: p.relative_to(root).as_posix()):
        data = path.read_bytes().replace(b"\r\n", b"\n")
        entry = ZipInfo(path.relative_to(root).as_posix())
        entry.create_system = 3
        entry.external_attr = 0o100644 << 16
        archive.writestr(entry, data)
digest = hashlib.sha256(artifact.read_bytes()).hexdigest()
repo = manifest["homepage"]
server = {
    "$schema": "https://static.modelcontextprotocol.io/schemas/2025-12-11/server.schema.json",
    "name": "io.github.junanxx9527-rgb/" + manifest["name"],
    "title": manifest["display_name"],
    "description": manifest["description"],
    "repository": {"url": repo, "source": "github"},
    "version": version,
    "packages": [{
        "registryType": "mcpb",
        "identifier": f"{repo}/releases/download/v{version}/{artifact.name}",
        "fileSha256": digest, "transport": {"type": "stdio"},
    }],
}
(root / "server.json").write_text(json.dumps(server, indent=2) + "\n", encoding="utf8", newline="\n")
print(artifact.name, digest)


