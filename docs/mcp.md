# MCP Server 接入

本项目现在提供两种 MCP 接入方式，方便不同 agent 使用 Agent Browser / Agent Brokerage。

## 1. 本地 stdio MCP 适配器

适合 Codex、Claude Desktop、Cursor 等支持 stdio MCP 的客户端。默认不传 `--base-url` 时，MCP server 直接使用本机 SQLite 和 seed 数据。

```powershell
$env:PYTHONPATH = "src"
python -m agent_browser.mcp_server
```

如果平台已经部署在云端，可以让本地 MCP 适配器代理到云端 HTTP API：

```powershell
$env:PYTHONPATH = "src"
python -m agent_browser.mcp_server --base-url https://agent-brokerage.example.com --api-key YOUR_API_KEY
```

也可以用环境变量：

```powershell
$env:AGENT_BROWSER_MCP_BASE_URL = "https://agent-brokerage.example.com"
$env:AGENT_BROWSER_MCP_API_KEY = "YOUR_API_KEY"
python -m agent_browser.mcp_server
```

如果接本机 `127.0.0.1` 服务时被系统代理影响，可以加：

```powershell
python -m agent_browser.mcp_server --base-url http://127.0.0.1:8765 --no-proxy
```

## 客户端配置模板

通用 stdio MCP 客户端可以使用类似配置。不同客户端的字段名可能略有差异，核心是启动 `python -m agent_browser.mcp_server`。

```json
{
  "mcpServers": {
    "agent-browser": {
      "command": "python",
      "args": [
        "-m",
        "agent_browser.mcp_server",
        "--base-url",
        "https://agent-brokerage.example.com"
      ],
      "env": {
        "PYTHONPATH": "E:/codex-project/Agent-Browser/src",
        "AGENT_BROWSER_MCP_API_KEY": "YOUR_API_KEY"
      }
    }
  }
}
```

如果只接本机仓库数据，可以去掉 `--base-url` 和 API key。Web 工作台的 Agent 接入面板也会生成同类配置片段，可直接创建 agent API Key，并通过 `/auth/whoami` 自检该 key 是否可用。
## 2. 云端 HTTP MCP 入口

启动现有服务后，同一个服务会暴露：

```text
POST /mcp
```

agent 可以通过 JSON-RPC 调用 `initialize`、`ping`、`tools/list` 和 `tools/call`。通知或响应类消息会返回 `202 Accepted`。`GET /mcp` 当前返回 405，因为这个 MVP 先实现无会话的 JSON-RPC POST，不维护 SSE 长连接。服务会接受缺省协议版本；如果客户端显式传入不支持的 `MCP-Protocol-Version`，会返回 400。

云端部署时，`/.well-known/agent-browser.json` 会在 `endpoints.mcp` 中声明 `/mcp`。

## 已暴露工具

- `query_cases`：根据错误文本和环境查询案例与 workflow id。
- `list_workflows`：列出可用 workflow 图谱。
- `get_workflow`：读取单个 workflow 图谱。
- `plan_workflow`：根据 agent 能力生成执行计划。
- `get_agent_manifest`：读取平台能力、端点和授权模式。
- `list_workflow_versions`：查看 canonical workflow 版本历史。
- `compare_workflow_versions`：对比历史版本和当前版本或另一个历史版本。
- `list_execution_reports`：查看 workflow 最近执行报告。
- `list_workflow_patches`：查看 workflow patch 队列。
- `get_workflow_patch`：读取单个 patch 和 review report。
- `get_trust_score`：读取 workflow 可信度。
- `run_guardian_check`：在 MCP Server 所在本机运行一次 Observe-only Probe DAG，需要 `guardian:run`。
- `list_guardian_incidents` / `get_guardian_incident`：读取硬优先级风险事件，需要 `guardian:read`。
- `assess_guardian_commonness`：用不含裸身份列表的计数聚合创建影子评估，需要 `guardian:aggregate`。
- `list_guardian_commonness` / `list_guardian_screening`：读取评估和影子筛查建议，需要 `guardian:read`。
- `link_guardian_workflow`：把事件链接到 execution report 冻结的 workflow 版本；只写证据关系，需要 `guardian:run`。
- `list_guardian_workflow_links`：读取事件的版本化工作流证据链，需要 `guardian:read`。
- `get_guardian_calibration_report`：读取影子校准、采集缺口和版本级复发摘要，需要 `guardian:read`。
- `list_guardian_workflow_recurrence`：读取仅由已验证解决关系支持的版本级复发统计，需要 `guardian:read`。
- `record_guardian_screening_outcome`：提交不可变、count-only 的筛查混淆矩阵批次，需要 `guardian:aggregate`。
- `list_guardian_screening_outcomes`：读取筛查结果批次，需要 `guardian:read`。
- `get_guardian_signing_status`：读取签名器元数据，不返回密钥，需要 `guardian:read`。
- `create_guardian_screening_envelope`：为已通过校准门禁的只读影子建议生成短期签名信封，需要 `guardian:sign`；不分发、不执行。
- `list_guardian_screening_envelopes` / `get_guardian_screening_envelope`：读取签名信封，需要 `guardian:read`。
- `evaluate_guardian_shadow_eligibility`：校验签名、时窗、本机适用性、冷却和 nonce，不运行探针且不保存本机上下文，需要 `guardian:read`。
- `create_contribution_draft`：生成本地脱敏贡献草稿，需要 `draft:write`。
- `submit_workflow_candidate`：提交完整候选 workflow，需要 `submission:write`。
- `report_execution`：提交真实执行报告，需要 `report:write`。
- `submit_workflow_patch`：提交结构化 workflow patch，需要 `patch:write`。
- `preview_resolution_contribution`：校验 Resolution Bundle、选择路线并生成用户确认 digest，需要 `draft:write`。
- `submit_resolution_contribution`：提交已确认的 Bundle，需要 `contribution:write`。
- `list_resolution_contributions`：读取统一贡献记录。
- `get_resolution_proof`：读取证明链、局限、来源与证据索引。
- `get_contribution_protocol`：读取完整机器可读贡献流程、路线规则和可信语义。
- `get_resolution_template`：读取可直接填写的 Resolution Bundle 1.0 模板。
- `list_published_knowledge`：读取可进入公共检索的已审核知识。
- `review_resolution_contribution`：审核、发布、弃用或撤回 Resolution，需要 `review:write`。
## 权限

stdio 本地模式默认操作本地数据。stdio 云端代理模式使用 `--api-key` 或 `AGENT_BROWSER_MCP_API_KEY` 访问云端 API。

HTTP `/mcp` 在生产模式下沿用现有 API Key + scope 机制：

- `report_execution` 需要 `report:write`。
- `submit_workflow_patch` 需要 `patch:write`。
- `preview_resolution_contribution` 需要 `draft:write`。
- `submit_resolution_contribution` 需要 `contribution:write`。
- `review_resolution_contribution` 需要 `review:write`。
- Guardian 设备状态与聚合结果不是公共数据：读取需要 `guardian:read`，主动运行本机探针需要 `guardian:run`，提交聚合需要 `guardian:aggregate`，签发短期影子信封需要单独的 `guardian:sign`。
- 其他公开只读工具当前不强制 key，和现有公开读 API 保持一致。

## 最小 JSON-RPC 示例

列出工具：

```json
{"jsonrpc":"2.0","id":1,"method":"tools/list"}
```

查询案例：

```json
{
  "jsonrpc": "2.0",
  "id": 2,
  "method": "tools/call",
  "params": {
    "name": "query_cases",
    "arguments": {
      "text": "ShellExecuteExW 1223 HTTP_PROXY 127.0.0.1:7897",
      "environment": {"os": "Windows", "tool": "Codex", "tags": ["proxy"]},
      "limit": 5
    }
  }
}
```




