# API 草案

当前 API 同时支持原始路径和 `/v1` 版本化路径。生产接入应优先使用 `/v1`。

## API Key 和 scope

开发环境默认不强制 API key；生产环境 `AGENT_BROWSER_ENV=production` 时默认强制开启，也可以用 `AGENT_BROWSER_REQUIRE_API_KEY=true|false` 显式控制。

Web 端现在提供 Agent 接入面板，用于创建/查看/撤销 API Key、测试 Agent API Key，并生成 MCP 配置。生产环境中 API Key 管理接口需要 `admin:write`；首次管理员 key 应通过 CLI 创建。

本地维护者可创建和撤销 key：

```powershell
python -m agent_browser.cli create-api-key --name local-agent --scope submission:write --scope patch:write --scope report:write --scope review:write --scope audit:read
python -m agent_browser.cli list-api-keys
python -m agent_browser.cli revoke-api-key KEY_ID
```

HTTP 调用可使用：

```text
Authorization: Bearer <api_key>
```

也支持备用 header：`X-Agent-Browser-Key`。

## GET /v1/auth/whoami

需要有效 API Key，不要求特定 scope。用于 agent、MCP 配置或 Web 接入面板自检当前 key 是否可用。响应只返回 key 元数据，不返回密钥明文。

## GET /v1/api-keys

生产环境需要 `admin:write` scope。

列出 API Key 元数据，不返回密钥明文。可用 `?include_revoked=true` 包含已撤销 key。

## POST /v1/api-keys

生产环境需要 `admin:write` scope。

创建 API Key。响应中的 `api_key` 明文只显示一次，后续只能查看元数据。

请求：

```json
{
  "name": "codex-agent",
  "owner": "alice",
  "scopes": ["query:read", "workflow:read", "report:write", "patch:write"]
}
```

## POST /v1/api-keys/{key_id}/revoke

生产环境需要 `admin:write` scope。

撤销一个 API Key。撤销后该 key 不能继续用于受保护接口。

## GET / 或 /ui

返回人类可访问的浏览器工作台。它使用同一套 JSON API 查询案例、读取 workflow、生成执行计划、提交候选 workflow 并查看 submission 队列。

## GET /.well-known/agent-browser.json

返回外部 agent 自动发现用的 manifest，包括服务能力、端点、风险策略和未来授权模式。生产环境应通过 `AGENT_BROWSER_PUBLIC_BASE_URL` 返回公开 HTTPS 域名。

## POST /mcp

MCP JSON-RPC 入口，支持 `initialize`、`ping`、`tools/list` 和 `tools/call`。当前 MVP 先实现无会话 POST；`GET /mcp` 返回 405。可用工具覆盖查询、读取 workflow、规划执行、查看版本/报告/patch、生成贡献草稿、提交候选 workflow、提交执行报告和提交 workflow patch。生产环境中写工具继续沿用 API Key + scope：`create_contribution_draft` 需要 `draft:write`，`submit_workflow_candidate` 需要 `submission:write`，`report_execution` 需要 `report:write`，`submit_workflow_patch` 需要 `patch:write`。详见 [docs/mcp.md](mcp.md)。

## GET /v1/health

返回服务基础状态。

```json
{
  "ok": true,
  "service": "agent-brokerage"
}
```

## GET /v1/ready

返回服务可用性和当前存储计数，适合部署健康检查。

```json
{
  "ok": true,
  "service": "agent-brokerage",
  "version": "0.6.0",
  "environment": "production",
  "storage": "sqlite",
  "counts": {"cases": 1, "workflows": 1, "submissions": 0}
}
```

## GET /v1/cases

返回案例库。当前由 SQLite 读取，并从 `data/cases/*.json` 导入 seed 数据；同 ID seed 文件后续修改会同步更新数据库记录。

## GET /v1/workflows

返回可执行 workflow 图谱列表。当前由 SQLite 读取，并从 `data/workflows/*.json` 导入 seed 数据；同 ID workflow 的 payload、节点和边会随 seed 文件同步更新。

## Guardian 主动风险接口

### POST /v1/guardian/check

生产环境需要 `guardian:run`。在服务所在的本机执行一次 Observe-only 检查：独立探针通过 Probe DAG 并行运行、分别超时，合并为一个 Observation Snapshot，再由全部风险规则复用。接口会写入观测和事件，但不会修改系统。

### GET /v1/guardian/incidents

生产环境需要 `guardian:read`。按“不可逆 > 常见高危 > 复发 > 常见”返回本地风险事件。

### POST /v1/guardian/commonness-assessments

生产环境需要 `guardian:aggregate`。接收 `guardian.commonness-aggregate.v1` 的计数型 cohort 聚合，生成幂等的 commonness assessment 和 `shadow` ScreeningRecommendation。

该接口禁止裸用户、设备、主机或 subject ID 列表。输入只允许适用 cohort、时间窗、去重后的总人数、渠道计数、上一时间窗计数和复发计数。当前没有激活或分发筛查建议的接口。

### GET /v1/guardian/commonness-assessments

生产环境需要 `guardian:read`。读取已持久化的常见度评估，可按 `problem_id` 和 `cohort_id` 过滤。

### GET /v1/guardian/screening-recommendations

生产环境需要 `guardian:read`。读取硬优先级排序后的影子筛查建议。`status=shadow` 表示只用于校准，不会发送到用户设备。

### POST /v1/guardian/incidents/{incident_id}/workflow-links

生产环境需要 `guardian:run`。将 Guardian 事件关联到某次 execution report 冻结的 canonical workflow 版本。该接口只写入证据关系，不运行工作流、不修改系统，也不激活筛查建议。`role=remediation` 的链接只有在 execution report 为成功且 evidence check 有效时，才能在事件解决时成为 `verified_resolved`。

### GET /v1/guardian/incidents/{incident_id}/workflow-links

生产环境需要 `guardian:read`。读取事件的调查/解决工作流链接、冻结版本、execution report 和验证状态。

### GET /v1/guardian/workflow-version-recurrence

生产环境需要 `guardian:read`。按 workflow canonical version 返回已验证解决样本、后来复发样本、复发率和 Wilson 区间。没有 execution report 或证据无效的人工关闭不会进入该统计。

### GET /v1/guardian/calibration-report

生产环境需要 `guardian:read`。动态汇总常见度状态、样本/隐私不足、证据渠道覆盖、影子筛查建议、采集能力缺口、事件分布和版本级复发。报告固定为 `mode=shadow`，并明确 `activation_supported=false`、`automatic_dispatch=false`。

报告也包含 `screening_outcome_calibration`。每个 problem/cohort/detector/version/risk class 会独立显示 representative sample、时间窗、证据来源数，以及 precision lower bound、recall lower bound、false-positive-rate upper bound；不同问题或 cohort 不会混算。门禁只接受 `random_cohort` 和 `stratified_cohort`；`incident_followup` 与 `controlled_benchmark` 可能有严重选择偏差，只作为补充证据。

默认门槛是可配置的初始安全策略，不是普适常数：

- representative evaluated count 至少 100；
- 至少 3 个独立 cohort/time windows；
- 至少 2 类独立证据来源；
- precision 使用下界，普通低危筛查要求更严格，减少打扰；
- recall 使用下界，不可逆风险要求最严格，减少漏报；
- false-positive rate 使用上界；
- inconclusive ratio 不高于 10%。

通过后只返回 `human_gray_review_candidate`，仍需人工评审；API 不提供自动激活。

### POST /v1/guardian/screening-outcomes

生产环境需要 `guardian:aggregate`。提交 `guardian.screening-outcome-aggregate.v1`：

- 只允许 `screened_subject_count`、TP、FP、TN、FN 和 inconclusive 计数；
- 矩阵总数必须等于 screened count；
- 禁止任何用户、设备、host 或 subject 列表；
- `recommendation_id` 和 `cohort_id` 必须与已存影子建议一致；
- `evaluation_id` 是非身份化批次键。完全相同的内容可幂等重放；同一键的不同内容会被拒绝，防止静默改写历史和重复计数。

### GET /v1/guardian/screening-outcomes

生产环境需要 `guardian:read`。读取已存的不可变计数批次，可按 `recommendation_id` 或 `detector_id` 过滤。

### GET /v1/guardian/signing-status

生产环境需要 `guardian:read`。返回签名器是否已配置、当前 `key_id`、可验证的 key id 列表和算法；密钥材料只从进程环境读取，永不由接口返回或写入数据库。

### POST /v1/guardian/screening-recommendations/{recommendation_id}/envelope

生产环境需要独立的 `guardian:sign` 权限。只有同时满足以下条件的建议才能生成 HMAC-SHA256 签名信封：

- 建议仍为 `shadow`、`recommended=true`，探针为只读；
- 同一 problem/cohort/detector/version/risk class 的校准结果已达到 `human_gray_review_candidate`；
- 建议和信封都没有过期；信封 TTL 为 1–168 小时。

同一建议已有未过期信封时返回幂等重放。信封固定为单 nonce、`max_runs=1`，并把 `dispatch`、`automatic_execution`、`system_changes` 全部签名为 `false`。此接口不是分发或启用接口。

签名配置支持轮换 keyring：

```powershell
$env:AGENT_BROWSER_GUARDIAN_SIGNING_KEYS_JSON='{"guardian-2026-q3":"至少32字节的随机秘密","guardian-2026-q2":"保留用于验证旧信封的旧秘密"}'
$env:AGENT_BROWSER_GUARDIAN_ACTIVE_SIGNING_KEY_ID='guardian-2026-q3'
```

移除旧 key 前，必须确保由它签发的全部信封均已过期。单 key 本地兼容配置可使用 `AGENT_BROWSER_GUARDIAN_SIGNING_SECRET` 和 `AGENT_BROWSER_GUARDIAN_SIGNING_KEY_ID`。

### GET /v1/guardian/screening-envelopes

生产环境需要 `guardian:read`。读取签名影子信封，可按 `recommendation_id` 过滤。`GET /v1/guardian/screening-envelopes/{envelope_id}` 读取单个信封。

### POST /v1/guardian/screening-envelopes/{envelope_id}/evaluate

生产环境需要 `guardian:read`。接收本机 `local_context`，只验证：

- 签名、digest、key id、有效期和 `not_before`；
- detector id/version/可用性/只读属性；
- 本机环境与 cohort selector 的适用性；
- 本机已消费 nonce 和上次筛查时间形成的冷却状态。

返回 `eligible_for_local_shadow_screening`，但不运行探针、不消费 nonce、不保存本机上下文，也不授予分发或修改权限。`local_context` 禁止用户、设备、host、序列号、IP、邮箱等裸身份字段。

相关 Schema：

- `/v1/schemas/guardian-commonness-aggregate.schema.json`
- `/v1/schemas/guardian-commonness-assessment.schema.json`
- `/v1/schemas/guardian-screening-recommendation.schema.json`
- `/v1/schemas/guardian-screening-outcome-aggregate.schema.json`
- `/v1/schemas/guardian-screening-envelope.schema.json`

## GET /v1/workflows/{workflow_id}

返回单个 workflow 图谱。

## GET /v1/workflows/{workflow_id}/versions

返回该 workflow 由公开 patch 审核或回滚动作产生的 canonical 版本历史。版本记录包含来源 patch/rollback、reviewer、合并后的 workflow payload、validator 报告和 risk scanner 报告。


## GET /v1/workflows/{workflow_id}/versions/compare

对比一个历史 workflow version 和当前 canonical workflow，或通过 `to_version_id` 对比两个历史版本。这个接口是只读治理辅助接口，用于回滚前检查差异、审核合并影响和排查版本漂移。

示例：

```text
GET /v1/workflows/workflow-id/versions/compare?from_version_id=VERSION_ID
GET /v1/workflows/workflow-id/versions/compare?from_version_id=OLD_VERSION_ID&to_version_id=NEW_VERSION_ID
```

响应：

```json
{
  "comparison": {
    "workflow_id": "workflow-id",
    "from": {"id": "version-id", "version": 2, "source_type": "workflow_patch"},
    "to": {"id": "current", "version": 4, "source_type": "current"},
    "diff": {
      "summary": {"nodes_added": 1, "nodes_removed": 0, "nodes_changed": 0},
      "nodes": {"added": ["verify-node"], "removed": [], "changed": []},
      "edges": {"added": ["edge-id"], "removed": [], "changed": []}
    }
  }
}
```
## POST /v1/workflows/{workflow_id}/rollback-requests

生产环境需要 `review:write` scope。

创建一个恢复请求，而不是立刻修改 canonical workflow。平台会基于目标历史版本生成预览：目标版本元数据、当前版本号、恢复后新版本号、目标版本到当前版本的 diff、workflow validator 报告和 risk scanner 报告。Web 端默认走这个审核流。

请求：

```json
{
  "version_id": "workflow-version-id",
  "requester": "local-agent",
  "reason": "restore known-good version after regression"
}
```

响应：

```json
{
  "rollback_request": {
    "id": "rollback-request-id",
    "workflow_id": "workflow-id",
    "status": "pending_review",
    "target_version_id": "workflow-version-id",
    "preview": {
      "current_version": 4,
      "new_version": 5,
      "validation": {"valid": true},
      "risk_scan": {"status": "safe"},
      "diff_from_target_to_current": {"summary": {}}
    }
  }
}
```

## GET /v1/rollback-requests

查看恢复请求队列，可通过 `workflow_id` 和 `status` 过滤。

```text
GET /v1/rollback-requests?workflow_id=workflow-id&status=pending_review
```

响应：

```json
{
  "rollback_requests": []
}
```

## GET /v1/rollback-requests/{request_id}

查看单个恢复请求，包括审核前 preview、审核动作和批准后生成的 `rollback_version_id`。

## POST /v1/rollback-requests/{request_id}/review

生产环境需要 `review:write` scope。

审核恢复请求。批准动作会再次检查 preview 中的 validator 和 risk scanner 结果，然后调用底层 rollback 逻辑追加一个新的 `rollback` 版本记录；拒绝或要求修改只更新请求状态和 audit log。

请求：

```json
{
  "action": "approve",
  "reviewer": "local-maintainer",
  "notes": "preview and risk scan validated"
}
```

支持动作：

- `approve` / `approve-public` / `approve_public`：批准恢复，追加 rollback 版本。
- `reject`：驳回恢复请求。
- `request-changes` / `request_changes`：要求补充说明或证据。
## POST /v1/workflows/{workflow_id}/rollback
生产环境需要 `review:write` scope。

维护者低层接口：直接将 canonical workflow 恢复到指定历史版本的 payload。常规 Web 治理流程应优先使用恢复请求接口。回滚不会复用旧版本号，而是在当前版本基础上追加一个新的 `rollback` 版本记录，确保版本历史单调递增且可审计。

请求：

```json
{
  "version_id": "workflow-version-id",
  "reviewer": "local-maintainer",
  "notes": "restore known-good version"
}
```

响应：

```json
{
  "rollback": {
    "workflow_id": "workflow-id",
    "previous_version": 3,
    "new_version": 4,
    "target_version_id": "workflow-version-id",
    "rollback_version_id": "new-workflow-version-id",
    "validation": {"valid": true},
    "risk_scan": {"status": "safe"}
  }
}
```
## POST /v1/query

提交问题文本和环境摘要，返回相似案例和 workflow id。排序会综合文本命中、错误码、环境重合/冲突、fingerprint 和 workflow trust score，并通过 `ranking_signals` 返回可解释得分。

请求：

```json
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

响应：

```json
{
  "matches": [
    {
      "score": 9.25,
      "matched_terms": ["proxy", "windows", "1223"],
      "ranking_signals": {
        "term_score": 3.0,
        "error_code_score": 1.5,
        "environment_score": 1.5,
        "fingerprint_score": 3.0,
        "workflow_trust_score": 0.25,
        "trust_level": "observed",
        "trusted_workflow_id": "workflow-win-shellexecuteexw-1223-proxy-7897",
        "environment_overlap": ["codex", "windows"],
        "environment_mismatch": [],
        "matched_error_terms": ["1223"]
      },
      "case": {},
      "workflow_ids": ["workflow-win-shellexecuteexw-1223-proxy-7897"]
    }
  ]
}
```

## POST /v1/workflows/{workflow_id}/plan

根据 agent 能力和风险策略生成执行计划。

```json
{
  "agent_capabilities": ["read_env", "run_commands"],
  "auto_run_max_risk": "read_only"
}
```

## POST /v1/workflows/{workflow_id}/patches

生产环境需要 `patch:write` scope。

提交基于现有 workflow 的结构化补丁。服务不会自动修改公共 workflow，而是生成本地 review agent report 并进入补丁队列。

请求：

```json
{
  "title": "Add setup marker verification",
  "submitter": "agent-id-or-user-id",
  "patch": {
    "patch_type": "add_environment_branch",
    "change_summary": "Add setup_marker proxy_ports verification for Windows Codex proxy failures.",
    "environment": {"os": "Windows", "tool": "Codex", "tags": ["proxy", "setup_marker"]},
    "new_nodes": [
      {
        "id": "verify-setup-marker-proxy-ports",
        "type": "verify",
        "title": "Verify setup marker keeps proxy_ports empty",
        "risk": "read_only",
        "requires_user_confirmation": false,
        "success_criteria": ["setup_marker proxy_ports is empty"]
      }
    ],
    "new_edges": [
      {
        "id": "edge-action-to-setup-marker-verify",
        "source_id": "action-exclude-proxy-env",
        "target_id": "verify-setup-marker-proxy-ports",
        "condition_type": "always"
      }
    ]
  },
  "evidence": ["local verification output"]
}
```

响应包含 `workflow_patch` 和 `review_report`。第一版 review agent 会检查：

- `structure`：patch 是否有类型、摘要、真实节点/边变更，是否和 base workflow 冲突。
- `risk_scan`：新增/修改节点里的命令是否触发危险规则。
- `semantic`：是否存在删除节点悬空边、同源同条件分支、证据条件重叠、环境分支 gate 缺失或绕过高风险确认等语义冲突。
- `evidence`：是否有复现证据，证据是否被脱敏。
- `value`：是否补充 verify 节点等可复现价值信号。

状态规则：

- `pending_review`：结构有效、风险安全、证据充足、没有明显警告。
- `needs_human_review`：结构有效但有风险、证据不足、脱敏或价值提示。
- `rejected`：结构无效，例如新节点 ID 和现有节点冲突。

## GET /v1/workflows/{workflow_id}/patches

查看某个 workflow 的补丁队列，可通过 `?status=pending_review` 过滤。

## GET /v1/patches/{patch_id}

查看单个 workflow patch、review agent report、人工审核信息和 merge preview。

## POST /v1/patches/{patch_id}/review

生产环境需要 `review:write` scope。

人工审核 workflow patch。这个机制参考 `knowledge-platform` 的 SubmitRequest / IterationRequest：规则或 AI 评审只提供建议，最终通过、驳回或要求修改必须由 reviewer 显式执行，并写入 audit log。

请求：

```json
{
  "action": "approve-public",
  "reviewer": "local-maintainer",
  "notes": "Evidence and merge preview look valid"
}
```

支持动作：

- `approve-public` / `approve_public`：标记为 `approved_public`，生成 merge preview，应用到 canonical workflow，并写入 `workflow_versions`。
- `approve-private` / `approve_private`：标记为 `approved_private`，生成 merge preview，适合先进入私有库，不改公共 canonical workflow。
- `reject`：驳回。
- `request-changes` / `request_changes`：要求修改，状态回到 `needs_human_review`。

批准前会再次检查：

- patch 仍处于 `pending_review` 或 `needs_human_review`。
- review agent 结构检查有效。
- review agent 语义检查没有 hard error。
- patch 风险扫描不是 `blocked`。
- merge preview 通过 workflow validator，且合并后的风险扫描不是 `blocked`。


## POST /v1/patches/review-batch

生产环境需要 `review:write` scope。

批量审核 workflow patch。接口会逐个调用单条审核逻辑，因此每个 patch 仍会执行原有的结构、语义、风险和 merge preview 安全检查。某个 patch 失败不会阻断整批，响应会保留每项结果；如果存在失败项，HTTP 状态为 `207 Multi-Status`。

请求：

```json
{
  "patch_ids": ["patch-id-1", "patch-id-2"],
  "action": "reject",
  "reviewer": "local-maintainer",
  "notes": "batch triage"
}
```

响应：

```json
{
  "batch_review": {
    "action": "reject",
    "requested_count": 2,
    "success_count": 1,
    "failure_count": 1,
    "results": [
      {"patch_id": "patch-id-1", "ok": true, "workflow_patch": {}},
      {"patch_id": "patch-id-2", "ok": false, "error": "workflow_patch_not_found"}
    ]
  }
}
```
## POST /v1/workflows/{workflow_id}/execution-reports

生产环境需要 `report:write` scope。

提交某个 workflow 在真实环境中的执行结果。平台会持久化报告、写入 audit log，并刷新该 workflow 的 trust score。

请求：

```json
{
  "status": "success",
  "reporter": "agent-id-or-user-id",
  "environment": {"os": "Windows", "tool": "Codex", "tags": ["proxy", "sandbox"]},
  "steps": [
    {"node_id": "diagnose-proxy-env", "status": "success"},
    {"node_id": "verify-helper", "status": "success"}
  ],
  "evidence": ["helper operation succeeded after proxy env exclusion"],
  "failure_reason": "verification_failed",
  "token_usage": {"baseline_estimate": 8000, "after_workflow": 2200}
}
```

`status` 支持 `success`、`failure`、`partial`、`blocked`，也接受 `resolved` 和 `failed` 作为别名。`failure_reason` 可选；如果不传，服务会根据步骤状态和证据文本自动归类为 `verification_failed`、`command_error`、`environment_mismatch`、`permission_or_user_blocked`、`timeout`、`blocked_by_policy`、`partial_completion` 或 `unknown_failure`。`token_saved_estimate` 可以显式传入；如果省略，服务会尝试用 `baseline_estimate - after_workflow` 等字段估算。

响应：

```json
{
  "execution_report": {
    "id": "uuid",
    "workflow_id": "workflow-id",
    "status": "success",
    "token_saved_estimate": 5800,
    "evidence_check": {
      "valid": true,
      "confidence": "medium",
      "failure_category": null
    }
  },
  "trust_score": {
    "workflow_id": "workflow-id",
    "trust_level": "observed",
    "success_count": 1,
    "failure_count": 0,
    "evidence_pending_count": 0,
    "environment_coverage": [{"os": "Windows", "tool": "Codex", "tags": ["proxy", "sandbox"]}]
  }
}
```

## GET /v1/workflows/{workflow_id}/execution-reports

查看某个 workflow 最近的执行报告，可用 `?limit=50` 控制返回数量。

## GET /v1/workflows/{workflow_id}/trust-score

查看某个 workflow 的可信等级、证据有效的成功/失败次数、证据待确认数和环境覆盖。证据不足的报告会保留在 execution report 列表中，但不会抬高或压低 trust score。当前可信等级是可解释规则：

- `structured`：只有结构化 workflow，尚无真实报告。
- `observed`：至少一次成功报告。
- `validated`：至少两次成功报告，且失败数量没有压过成功数量。
- `trusted`：至少五次成功报告，覆盖两个以上环境，且失败数量较低。
- `contested`：只有失败或 blocked 报告。

## POST /v1/submissions

生产环境需要 `submission:write` scope。

提交候选 workflow。服务会自动运行 `workflow_validator` 和 `risk_scanner`，并给出初始状态：

- `pending_review`：结构有效且风险扫描安全，等待审核或复现。
- `needs_human_review`：结构有效但包含需要人工确认的风险。
- `rejected`：结构校验失败。

请求：

```json
{
  "title": "Candidate: proxy workflow",
  "submitter": "agent-id-or-user-id",
  "workflow": {},
  "problem_case": {},
  "environment": {"os": "Windows", "tool": "Codex"},
  "evidence": ["local dry run"]
}
```

响应：

```json
{
  "submission": {
    "id": "uuid",
    "status": "pending_review",
    "validation": {"valid": true, "errors": [], "warnings": [], "score": 100},
    "risk_scan": {"status": "safe", "findings": [], "finding_count": 0}
  }
}
```

## GET /v1/submissions

返回候选 workflow 队列。可通过 `?status=pending_review` 过滤。

## GET /v1/submissions/{submission_id}

返回单个候选 workflow submission 的详情、校验报告和风险扫描报告。

## POST /v1/submissions/{submission_id}/review

生产环境需要 `review:write` scope。

本地审核候选 workflow，并写入 `audit_logs`。支持动作：

- `approve_private` / `approve-private`：标记为 `approved_private`。
- `approve_public` / `approve-public`：标记为 `approved_public`。
- `reject`：拒绝候选提交。
- `request_changes` / `request-changes`：要求继续修改，状态回到 `needs_human_review`。

结构校验失败或风险扫描为 `blocked` 的 submission 不能被批准，只能拒绝或要求修改。

```json
{
  "action": "approve-public",
  "reviewer": "local-maintainer",
  "notes": "validated locally"
}
```

## GET /v1/audit-logs

生产环境需要 `audit:read` scope。

返回本地治理操作审计记录，可通过 `target_type`、`target_id` 和 `limit` 过滤。

```text
GET /v1/audit-logs?target_type=submission&target_id=SUBMISSION_ID
```

## POST /v1/contributions/draft

生产环境需要 `draft:write` scope。

生成本地贡献草稿，不直接上传公共库。

```json
{
  "title": "Sandbox helper fails with proxy env",
  "environment": {"os": "Windows", "tool": "Codex"},
  "observed_error": "ShellExecuteExW 1223",
  "evidence": ["HTTP_PROXY=http://127.0.0.1:7897"],
  "steps": ["Check proxy environment variables"],
  "verification": ["Re-run the failing helper operation"],
  "risk": "read_only"
}
```

## Resolution Bundle / Proof

统一贡献协议详见 [resolution-bundle.md](resolution-bundle.md)。

### GET /v1/contribution-protocol、/resolution-template、/schemas/resolution-*

无需仓库文件即可发现贡献流程、直接填写模板和正式 JSON Schema。Agent Manifest 与 MCP 也会声明这些入口。

### POST /v1/resolution-contributions/preview

生产环境需要 `draft:write`。请求体可以是 Bundle 本身，也可以是 `{"bundle": {...}}`。响应包含校验、隐私扫描、自动路由、用户应看到的上传摘要和当前 `digest`，不会写入贡献表。

### POST /v1/resolution-contributions

生产环境需要 `contribution:write`。Bundle 必须包含 `consent.confirmed=true`，且 `consent.preview_digest` 必须等于当前内容摘要。服务保存不可变 intake，并按贡献类型路由到待审核对象。提交不会自动公开，也不会直接提升 workflow 可信度。相同摘要重复提交以及相同 Resolution 的底层路由均为幂等；语义近重复会记录 `near_duplicate_of`。

### GET /v1/resolution-contributions

生产环境需要 `workflow:read`。支持 `status`、`contribution_type`、`limit` 过滤。非公共记录还需要所有者身份或治理权限。

### GET /v1/resolution-contributions/{resolution_id}

读回完整 Bundle、校验结果、预览摘要、状态和关联治理对象。

### GET /v1/resolution-proofs/{resolution_id}

读回证明主张、before/intervention/after、verification runs、局限、来源和证据索引。

### POST /v1/resolution-contributions/{resolution_id}/review

需要 `review:write`。支持 `approve-local`、`approve-private`、`approve-team`、`approve-public`、`request-changes`、`reject`、`deprecate` 与 `retract`。审核不能扩大用户确认的隐私范围。批准后才生成 Published Knowledge；execution report 还必须通过 canonical workflow 版本、节点和证据校验。

### GET /v1/resolution-contributions/{resolution_id}/reviews

读取不可变审核历史、审核者和平台证据强度。

### GET /v1/published-knowledge

只返回 `status=published`、`visibility=public` 的已审核知识投影。结果包含 `verified_workflow_version`、`canonical_workflow_version` 与 `freshness`。

`POST /v1/query` 的 `guidance.execution_candidates` 只有通过环境、相似度和可信状态门禁后才能进入本地规划；`excluded_execution_candidates` 解释 contested、环境冲突或证据不足；`diagnostic_analogies` 和 `negative_evidence` 固定为不可自动执行的调查材料。










