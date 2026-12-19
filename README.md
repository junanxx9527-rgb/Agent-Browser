# Agent Brokerage · Agent-Browser

**English** · [简体中文](README.zh-CN.md)

[Explore three real workflow examples](https://junanxx9527-rgb.github.io/Agent-Browser/#en) · [MCP Registry](https://registry.modelcontextprotocol.io/v0.1/servers/io.github.junanxx9527-rgb%2Fagent-brokerage-explorer/versions/latest)

**0.6.1 · Python 3.10+ · [MIT](LICENSE)**

[Download the read-only MCPB](https://github.com/junanxx9527-rgb/Agent-Browser/releases/download/v0.6.1/agent-brokerage-explorer-0.6.1.mcpb) · [Setup](EXPLORER.md) · [Release and checksum](https://github.com/junanxx9527-rgb/Agent-Browser/releases/tag/v0.6.1) · [Feedback](https://github.com/junanxx9527-rgb/Agent-Browser/issues/new)

**Try a case first.** Install the bundle in a compatible client or extract it as a ZIP and run `python -I -B explorer.py --check` with Python 3.10+. No API key required.

> Find cases for “ShellExecuteExW 1223”. Open the first matching workflow and tell me what evidence to check. Do not run any commands.

Explorer exposes three lookup tools backed by a temporary database and three Windows examples. The full server below includes 40 tools with additional write and review capabilities.

## Install the triage skill

Compare symptoms with local case cards and identify counterevidence. No server is needed. The skill provides a diagnosis plan and does not perform repairs.

```bash
npx skills add junanxx9527-rgb/Agent-Browser --skill triage-windows-workflows --project
```

## Full server

A support agent finds an old fix. Which environment did it work in? Which steps were verified? Agent Brokerage keeps the case, workflow version and execution evidence together so another agent can check before acting.

[Open in Google Colab](https://colab.research.google.com/github/junanxx9527-rgb/Agent-Browser/blob/main/examples/inspect-workflows.ipynb) · [Read the notebook and saved results on GitHub](examples/inspect-workflows.ipynb)

## Find a workflow locally

Use a writable checkout. The local service uses SQLite and the bundled examples. No model key is required. Leave `AGENT_BROWSER_MCP_BASE_URL` and `AGENT_BROWSER_BASE_URL` unset for local mode.

```powershell
git clone https://github.com/junanxx9527-rgb/Agent-Browser.git
cd Agent-Browser
$env:PYTHONPATH = "src"
python -m agent_browser.cli list-workflows
python -m agent_browser.cli query --text "ShellExecuteExW 1223 HTTP_PROXY 7897"
```

On macOS or Linux use `export PYTHONPATH=src` instead of the PowerShell assignment. Look for `workflow-win-shellexecuteexw-1223-proxy-7897`. Listing a workflow does not run the repair.

## Connect an MCP client

Replace the path with the checkout's **src** directory. Use forward slashes on Windows, e.g. `D:/tools/Agent-Browser/src`. Use an absolute Python executable if the client has a different PATH.

```json
{
  "mcpServers": {
    "agent-brokerage": {
      "command": "python",
      "args": ["-m", "agent_browser.mcp_server"],
      "env": {
        "PYTHONPATH": "/absolute/path/to/Agent-Browser/src",
        "PYTHONUTF8": "1"
      }
    }
  }
}
```

Ask the client to call `list_workflows`, pick an ID and inspect `get_workflow`. The 0.6.1 stdio interface exposes 40 tools, including write and review operations. Start with reads. Review tool permissions, redact logs and confirm the exact preview before sharing a contribution.

## What can enter search?

| Stage | What changes |
| --- | --- |
| Submit | A resolution bundle captures a proposed fix and its evidence. |
| Review | A reviewer checks the proposal and visibility. Public search uses approved knowledge. |
| Reproduce | Execution reports reference versions and workflow nodes. Evidence checks govern changes to trust. |

For the inspector, run `python -m agent_browser.server --host 127.0.0.1 --port 8765` in the same shell and visit [localhost](http://127.0.0.1:8765/). This is a self-hosted MVP. Public multi-tenant identity, abuse controls and operations need additional work.

[MCP reference](docs/mcp.md) · [Resolution bundles](docs/resolution-bundle.md) · [Schemas](schemas)
