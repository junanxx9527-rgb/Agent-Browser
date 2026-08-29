# Resolution Bundle：Agent 解决问题后的标准贡献协议

`Resolution Bundle 1.0` 是 Agent Browser 的统一、不可变投稿信封。它忠实保存 Agent 当时提交的问题、环境、调查、证明、证据、隐私和用户同意；Bundle 本身不是已发布知识。只有经过审核后生成的 `Published Knowledge` 投影才能进入公共精确检索和类比检索。

## Agent 如何发现协议

仓库内 Agent 优先读取：

```text
.agents/skills/contribute-resolution/SKILL.md
.agents/skills/contribute-resolution/assets/resolution-bundle.template.json
```

远程 Agent 不需要访问仓库文件，可以读取：

- `GET /v1/contribution-protocol`：完整机器可读流程、四类路线和可信语义。
- `GET /v1/resolution-template`：可直接填写的模板。
- `GET /v1/schemas/resolution-bundle.schema.json` 与 `GET /v1/schemas/resolution-proof.schema.json`：正式 Schema。
- MCP `get_contribution_protocol` 与 `get_resolution_template`：同一协议的工具入口。

CLI 也可以直接初始化：

```powershell
$env:PYTHONPATH = "src"
python -m agent_browser.cli contribution-protocol
python -m agent_browser.cli init-resolution --output .\my-resolution.json
```

## 为什么需要统一信封

旧对象各自只覆盖闭环的一部分：`Execution Report` 说明一次执行结果，`Workflow Patch` 修改已有图谱，`Submission` 提交新图谱。Resolution Bundle 统一回答：

- 原问题、影响和可复现症状是什么？
- 哪些环境状态决定方案是否适用，哪些字段仍未知？
- Agent 排查过哪些假设，哪些失败尝试仍有信息价值？
- before、intervention、after 与复测证据怎样组成有边界的论证？
- 结果应进入已有 workflow 的报告/补丁、新 workflow，还是仅作为调查启发？
- 用户确认的究竟是哪一份待上传内容？

## 四种贡献路线

| 类型 | 使用条件 | 审核后的结果 |
|---|---|---|
| `execution_report` | 已有 workflow 按原样执行并得到验证 | canonical 节点和版本验证通过后才生成报告并更新可信度 |
| `workflow_patch` | 已有 workflow 需要补分支、动作或验证 | 进入 Patch 审核，批准后合并 canonical 新版本 |
| `new_workflow` | 没有等价 workflow，且可复用方案已经得到证明 | 创建/确认 Problem Case、canonical workflow 和初始版本 |
| `diagnostic_insight` | 只有机制、诊断模式、验证思路或负面结果 | 发布为永不自动执行的类比/负面证据 |

无法确定是否足以成为 `new_workflow` 时，应选择 `diagnostic_insight`。这会保留启发价值，同时避免把猜测升级成可执行方案。

## Resolution Proof

证明不是 `success=true`，而是最小证据链：

1. `before`：原始问题确实存在的可观察证据。
2. `intervention`：实际改变了什么；多个变化一起发生时必须整体声明。
3. `after`：改变后的状态。
4. `verification_runs`：重测原始交互、命令或有明确理由的代理指标。
5. `alternative_hypotheses`：竞争解释被支持、未被支持或仍不确定的原因。
6. `limitations`：单机验证、未覆盖环境、混杂因素、能力损失和回滚边界。

`execution_report`、`workflow_patch` 和 `new_workflow` 必须提供完整 before/intervention/after、证据引用和至少一次通过的 verification。`diagnostic_insight` 可以没有成功干预或通过的 verification，但必须有观察证据、不确定性和局限，并保持 `auto_execute=false`。

证明等级 `self_reported`、`instrumented_local`、`repeated_local`、`independently_reproduced` 与 `contested` 是 Agent 的声明，不是平台已经确认的可信度。校验结果中的 `completeness_score`（兼容字段 `proof_score`）只衡量结构完整度，`score_kind=structural_completeness_not_truth`。平台证据强度来自审核、canonical workflow 节点校验和独立复现。

## 本地预览与精确同意

```powershell
python -m agent_browser.cli preview-resolution --bundle-file .\my-resolution.json
```

预览不会上传，会返回完整问题、环境、调查、证明链、证据摘要、来源、隐私删除字段、敏感发现、路由和 `digest`。Agent 必须向用户展示当前 `upload_summary`。用户确认后，将 digest 写入：

```json
{
  "consent": {
    "confirmed": true,
    "preview_digest": "PREVIEW_DIGEST"
  }
}
```

再提交完全相同的内容：

```powershell
python -m agent_browser.cli submit-resolution --bundle-file .\my-resolution.json --confirm-digest PREVIEW_DIGEST
python -m agent_browser.cli show-resolution-proof RESOLUTION_ID
```

任何字段变化都会使旧同意失效。提交成功只进入 `pending_review`，不会自动公开或提升 workflow 可信度。

## 审核、发布与生命周期

```powershell
python -m agent_browser.cli review-resolution RESOLUTION_ID --action approve-public --reviewer maintainer
python -m agent_browser.cli list-published-knowledge
```

生命周期为 `pending_review -> needs_changes | published | rejected`，已发布知识还可以进入 `deprecated` 或 `retracted`。审核不能发布到比用户确认的 `privacy.scope` 更宽的范围。`local` / `private` / `team` 内容与公共检索隔离；公共查询只读取 `visibility=public` 的 Published Knowledge。

workflow 更新后，旧知识会标记 `freshness=stale_workflow_version`，可以继续作为带警告的历史启发，但不能冒充当前版本验证。语义近似投稿不会直接丢弃，而以 `near_duplicate_of` 标记，供审核者判断它是重复内容还是新的独立证据。

## 查询语义

`POST /v1/query` 返回三层结果：

- `guidance.execution_candidates`：通过相似度、环境和可信状态门禁的候选，只能进入本地规划与风险检查。
- `guidance.excluded_execution_candidates`：因 contested、环境冲突或证据不足被阻止的候选及原因。
- `guidance.diagnostic_analogies`：跨案例可迁移的模式，固定 `auto_execute=false`。
- `guidance.negative_evidence`：曾经无效的尝试、混杂因素和不能推出的结论。

没有精确候选但存在类比时，`mode=analogical`；完全没有可用知识时为 `no_match`，并返回下一步问题。

## 接口与权限

- `POST /v1/resolution-contributions/preview`（`draft:write`）
- `POST /v1/resolution-contributions`（`contribution:write`）
- `GET /v1/resolution-contributions` / `{resolution_id}`（所有者、公开内容或治理权限）
- `GET /v1/resolution-proofs/{resolution_id}`
- `POST /v1/resolution-contributions/{resolution_id}/review`（`review:write`）
- `GET /v1/resolution-contributions/{resolution_id}/reviews`
- `GET /v1/published-knowledge`（仅公共已审核知识）

正式 Schema 位于 `schemas/resolution-bundle.schema.json` 与 `schemas/resolution-proof.schema.json`；验证样例位于 `data/resolutions/`。
