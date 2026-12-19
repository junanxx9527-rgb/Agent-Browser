import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest


class ExplorerTest(unittest.TestCase):
    def test_stdio(self):
        entry = Path(__file__).resolve().parents[1] / "explorer.py"
        calls = [
            ("initialize", {"protocolVersion": "2025-06-18", "capabilities": {}}),
            ("tools/list", {}),
            ("tools/call", {"name": "list_workflows", "arguments": {}}),
            ("tools/call", {"name": "query_cases", "arguments": {"text": "ShellExecuteExW 1223"}}),
            ("tools/call", {"name": "get_workflow", "arguments": {
                "workflow_id": "workflow-win-shellexecuteexw-1223-proxy-7897"}}),
            ("tools/call", {"name": "run_guardian_check", "arguments": {}}),
            ("tools/call", {"name": "submit_resolution_contribution", "arguments": {}}),
        ]
        data = "".join(json.dumps(dict(jsonrpc="2.0", id=i, method=m, params=p)) + "\n"
                       for i, (m, p) in enumerate(calls))
        with tempfile.TemporaryDirectory() as temp:
            db = Path(temp) / "do-not-touch.db"
            proc = subprocess.run([sys.executable, "-I", "-B", str(entry)], cwd=temp,
                input=data, capture_output=True, text=True, timeout=30, check=True,
                env=dict(os.environ, AGENT_BROWSER_DB_PATH=str(db),
                         AGENT_BROWSER_MCP_BASE_URL="http://127.0.0.1:1"))
            self.assertFalse(db.exists())
        results = [json.loads(line)["result"] for line in proc.stdout.splitlines()]
        self.assertEqual(len(results), len(calls))
        self.assertEqual({t["name"] for t in results[1]["tools"]},
                         {"query_cases", "list_workflows", "get_workflow"})
        self.assertGreaterEqual(len(results[2]["structuredContent"]["workflows"]), 3)
        found = results[3]["structuredContent"]["matches"][0]["workflow_ids"]
        self.assertIn(results[4]["structuredContent"]["workflow"]["id"], found)
        for denied in results[5:]:
            self.assertEqual(denied["structuredContent"]["error"], "tool_not_found")

