# Agent 接入与公开服务架构

这份文档回答一个核心问题：如何让其他用户的 agent 自动读取 Agent Browser / Agent Brokerage，并在遇到问题时拿到可执行工作流、回传执行报告、提交工作流补丁。

## 最小可用接入链路

```text
External Agent
  |
  | 1. GET /.well-known/agent-browser.json
  v
Agent Browser Manifest
  |
  | 2. POST /query
  v
ProblemCase matches
  |
  | 3. GET /workflows/{workflow_id}
  v
WorkflowGraph
  |
  | 4. POST /workflows/{workflow_id}/plan
  v
ExecutionPlan
  |
  | 5. agent 自动执行 read_only 节点，高风险节点请求用户确认
  v
Execution result
  |
  | 6. POST /workflows/{workflow_id}/execution-reports
  v
TrustScore update
  |
  | 7. 如果发现 workflow 缺陷，POST /workflows/{workflow_id}/patches
  v
Patch Review queue
  |
  | 8. 维护者或平台审核 agent 辅助执行 POST /patches/{patch_id}/review
  v
Merge preview / Audit log
```

## Discovery：让 agent 知道怎么读

公开服务需要固定提供：

- `GET /.well-known/agent-browser.json`
- `GET /agent-manifest.json`

manifest 至少包含：

- 服务名和描述。
- `base_url`。
- agent 能力：查询案例、读取工作流、规划执行、提交执行报告、读取可信度、生成贡献草稿、提交候选 workflow。
- endpoint 列表。
- 风险策略。
- 授权模式。

本地当前已经实现这两个入口。

## Query：agent 主动发现已知问题

agent 在任务失败时调用：

```http
POST /query
Content-Type: application/json

{
  "text": "ShellExecuteExW 1223 HTTP_PROXY 127.0.0.1:7897",
  "environment": {
    "os": "Windows",
    "shell": "PowerShell",
    "tool": "Codex",
    "tags": ["proxy", "sandbox"]
  },
  "limit": 5
}
```

响应里的每个 match 会带上 `workflow_ids`。agent 不需要阅读长文章，可以直接取 workflow。

## Workflow：agent 读取可执行图谱

```http
GET /workflows/workflow-win-shellexecuteexw-1223-proxy-7897
```

返回：

- `nodes`：诊断、判断、操作、验证等节点。
- `edges`：节点之间的条件分支。
- `required_capabilities`：agent 需要声明自己能做什么。
- `default_policy`：默认可自动执行到哪个风险等级。

## Plan：执行前先规划

```http
POST /workflows/workflow-win-shellexecuteexw-1223-proxy-7897/plan
Content-Type: application/json

{
  "agent_capabilities": ["read_env", "run_commands"],
  "auto_run_max_risk": "read_only"
}
```

响应会把节点分成：

- `auto_runnable_nodes`：agent 可以自动执行。
- `confirmation_required_nodes`：必须暂停并请用户确认。
- `blocked_nodes`：当前 agent 能力不足，不能执行。
- `notes`：缺失能力或策略说明。

## Report：执行后回传真实反馈

agent 执行 workflow 后应尽量回传 execution report。报告先进入候选状态；只有审核时确认目标仍是当前 canonical workflow 版本、步骤引用真实 canonical 节点、验证节点成功且证据存在，成功报告才会提升可信度。失败或 blocked 报告用于暴露环境缺口，不会被包装成成功证据。

```http
POST /workflows/workflow-win-shellexecuteexw-1223-proxy-7897/execution-reports
Content-Type: application/json

{
  "status": "success",
  "reporter": "agent-id",
  "environment": {"os": "Windows", "tool": "Codex", "tags": ["proxy"]},
  "steps": [{"node_id": "verify-helper", "status": "success"}],
  "evidence": ["failing helper operation now succeeds"],
  "token_usage": {"baseline_estimate": 8000, "after_workflow": 2200}
}
```

## Patch：发现缺陷时提交补充分支

当 agent 发现现有 workflow 只在特定环境下成立，或者需要新增判断分支时，不应该只提交一段普通文档。推荐提交结构化 patch：

```text
base_workflow_id: workflow-win-shellexecuteexw-1223-proxy-7897
patch_type: add_environment_branch
applicable_environment: Windows + Codex + HTTP_PROXY=127.0.0.1:7897
change_summary: 新增 7897 端口归属检查和代理排除验证
new_nodes: diagnose / decision / action / verify
evidence: 错误日志、环境摘要、复测结果
risk_notes: local_config，需要用户确认
```

当前已支持 `POST /workflows/{workflow_id}/patches` 接收基础 workflow patch，并由本地 review agent 生成结构、语义、风险、证据/隐私和价值检查报告。维护者可以通过 `POST /patches/{patch_id}/review` 做人工终审；`approve-public` 会生成 merge preview、重新跑 validator/risk scanner、应用到 canonical workflow、写入 `workflow_versions` 和 audit log。若合并后发现问题，Web 默认通过 `POST /workflows/{workflow_id}/rollback-requests` 创建恢复请求，先生成 diff、validator 和 risk scanner 预览，再由 `POST /rollback-requests/{request_id}/review` 批准后追加新的 rollback 版本记录。底层 `POST /workflows/{workflow_id}/rollback` 仍保留给维护者直接操作。JSON seed 仍是初始化来源；当数据库里的 workflow 版本高于 seed 版本时，不再被旧 seed 覆盖。

## 当前本地已实现的接口

- `GET /health`
- `GET /.well-known/agent-browser.json`
- `GET /agent-manifest.json`
- `GET /cases`
- `GET /workflows`
- `GET /workflows/{workflow_id}`
- `GET /workflows/{workflow_id}/versions`
- `GET /workflows/{workflow_id}/versions/compare`
- `GET /cases/{case_id}/workflows`
- `POST /query`
- `GET /contribution-protocol`
- `GET /resolution-template`
- `GET /schemas/resolution-bundle.schema.json`
- `GET /schemas/resolution-proof.schema.json`
- `POST /workflows/{workflow_id}/plan`
- `POST /workflows/{workflow_id}/patches`
- `GET /workflows/{workflow_id}/patches`
- `GET /patches/{patch_id}`
- `POST /patches/{patch_id}/review`
- `POST /patches/review-batch`
- `POST /workflows/{workflow_id}/rollback-requests`
- `GET /rollback-requests`
- `GET /rollback-requests/{request_id}`
- `POST /rollback-requests/{request_id}/review`
- `POST /workflows/{workflow_id}/execution-reports`
- `GET /workflows/{workflow_id}/execution-reports`
- `GET /workflows/{workflow_id}/trust-score`
- `POST /contributions/draft`
- `POST /resolution-contributions/preview`
- `POST /resolution-contributions`
- `GET /resolution-contributions`
- `GET /resolution-contributions/{resolution_id}`
- `GET /resolution-contributions/{resolution_id}/proof`
- `GET /resolution-contributions/{resolution_id}/reviews`
- `POST /resolution-contributions/{resolution_id}/review`
- `GET /published-knowledge`
- `POST /submissions`
- `GET /submissions`
- `GET /submissions/{submission_id}`
- `POST /submissions/{submission_id}/review`
- `GET /audit-logs`

## 真正公开给其他用户还需要什么

### 1. 部署层

- HTTPS 域名，例如 `https://api.agent-browser.dev`。
- 反向代理：Caddy / Nginx / Cloudflare。
- 健康检查和日志。
- CORS 策略。
- 服务版本路径：`/v1/...`。

### 2. 数据层

当前已升级为 SQLite MVP，并从 JSON seed 数据导入初始案例和 workflow。公开多人服务下一步应补齐：

- PostgreSQL：多人公开服务。
- 搜索索引：先关键词，后续向量/图谱检索。
- workflow 版本表、版本对比、恢复请求审批和回滚 API 已完成；公开服务后续需要更细的恢复确认体验和长期归档策略。
- submission、Resolution 和 patch 的审核记录、review API、audit log 与本地 Web 治理台已完成；公开多人服务后续补账号化管理员后台、队列策略和长期归档。

### 3. 授权层

当前已支持本地 API Key + scope；开发环境默认不强制，生产环境默认强制。公开服务后续需要：

- Web/API Key 管理界面。
- OAuth App 风格授权：让用户明确授权某个 agent。
- Token scope：当前已支持 `draft:write`、`contribution:write`、`submission:write`、`report:write`、`review:write`、`audit:read`。
- 令牌撤销和设备管理。

### 4. 安全层

- 高风险节点默认不允许静默执行。
- 上传日志前脱敏。
- 贡献草稿必须用户确认。
- 对命令节点做风险扫描，当前已实现基础规则引擎。
- 禁止公共 workflow 默认包含远程脚本执行。

### 5. Agent SDK / MCP Server

为了让其他 agent 接入更简单，需要提供：

- Python SDK：已覆盖查询、workflow、规划、Resolution 协议/模板/投稿/审核和 Published Knowledge。
- TypeScript SDK：给前端 agent 或 Node 环境使用。
- MCP Server：已覆盖协议发现、查询、workflow 规划、Resolution 投稿/审核、Published Knowledge，以及原有 draft/report/patch 工具。

## 推荐下一步实现顺序

1. 补齐 Workflow Patch 更完整的合并策略：多 patch 顺序、冲突分组和可解释 merge policy。
2. 继续增强 Web 治理界面，补更完整的恢复确认体验、审批策略细节和长期归档。
3. 做图谱编辑能力，后续可复用 Knowledge Platform 的模块连接设计。
4. 增加 MCP Server，让 Codex/Claude/Cursor 类 agent 能以工具方式读取和回传。
5. 补齐 Web/API Key 管理、团队授权和 OAuth。
6. 增加 agent 使用示例和 SDK。






