# 未解决问题的优化方案

本文档把当前问题从“问题池”整理为可执行的解决方案。目标是让 Agent Browser / Agent Brokerage 成为用户无需安装、打开网页即可使用，同时 agent 可以通过公开协议自动读取、提交、复现和改进 workflow 的生产级服务。

## 总体判断

当前项目已经具备：

- 人类 Web UI。
- agent discovery manifest。
- `/v1` API。
- workflow 图谱数据结构。
- 本地案例和 workflow 样例。
- 生产部署骨架。
- SQLite MVP 存储和可同步更新的 JSON seed import。
- `POST /v1/submissions`、submission 列表、详情、本地 review API 和 API Key scope。
- workflow validator 和 command risk scanner。
- workflow patch API、review agent report、人工审核动作、merge preview、canonical workflow 版本化合并、恢复请求审核、workflow rollback 和 audit log。
- Web 端候选提交、submission 队列视图、patch 队列基础审核按钮、批量审核入口、版本时间线、版本对比入口、恢复请求队列和 audit log 过滤面板。
- Resolution Bundle 1.0 的机器可读协议、模板、Schema、不可变 intake、精确 digest 同意、人工审核、Published Knowledge 投影、可见性隔离和生命周期治理。
- execution report 的 canonical 版本/节点/证据门禁，以及不可执行类比、负面证据和中文检索。

它已经具备“可接收并筛选候选 workflow”的最小闭环，但还不能算完整公开生产服务，因为后续治理闭环还没完成：

```text
agent 发现问题
  -> 查询 workflow
  -> 执行或规划解决
  -> 提交新 workflow / 执行报告
  -> 系统校验和风险扫描
  -> 人类或维护者审核
  -> 多环境复现
  -> 提升可信度
  -> 发放奖励
  -> 推荐给更多 agent
```

后续所有优化都围绕这个闭环展开。

## 优先级总览

| 优先级 | 问题 | 推荐方案 | 完成后效果 |
|---|---|---|---|
| P0 | 公开服务不可持续运营 | HTTPS + `/v1` + readiness + 部署模板 | 用户无需安装即可访问 |
| P0 | 数据仍是 JSON 文件 | SQLite 起步，保留 PostgreSQL 迁移路径 | 已完成 SQLite MVP 和可同步 seed import，待 PostgreSQL 生产迁移 |
| P0 | agent 不能提交候选 workflow | Resolution Bundle + `POST /v1/submissions` + 审核队列 | 已完成机器可读投稿协议、提交、列表、详情、状态机、本地 Web 治理和审核动作；待公开多用户管理员后台 |
| P0 | 无可信度验证 | validator + risk scanner + execution reports + evidence check | 已完成结构校验、命令风险扫描、执行报告、evidence check 和 trust score，待平台审核 agent 与多环境复现策略 |
| P1 | 无身份和权限 | API Key + scope | 已完成本地 API Key、hash 存储、scope 校验和撤销；待完整账号体系 |
| P1 | workflow patch 仍缺深层合并治理 | deeper semantic conflict check + merge policy | 已完成基础 patch API、review agent report、人工审核动作、merge preview、深层语义规则基线、版本化 canonical merge、恢复请求审核和 rollback，待更完整 merge policy |
| P1 | 无奖励机制 | Proof-of-Resolution + reward events | 激励高质量贡献 |
| P1 | Web 治理仍非完整多用户后台 | 审核页 + 风险页 + Resolution/提交详情 + 账号化队列 | 本地治理闭环已完成，公开服务可分权运营 |
| P2 | agent 接入不够顺手 | MCP Server + SDK | Codex/Claude/Cursor 等可直接调用 |
| P2 | 查询算法粗糙 | 可解释权重匹配，后续向量检索 | 已完成错误码、环境、fingerprint 和 trust score 排序基线，待向量召回 |
| P2 | 治理和合规不足 | policy docs + audit logs | 可公开运营 |

## P0. 公开服务和部署

### 当前问题

项目已经能本地启动，但公开服务仍缺少完整上线标准。用户想“不安装任何东西直接使用”，就必须有稳定 HTTPS 入口和明确部署约束。

### 方案

短期采用单体服务部署：

```text
Browser / Agent
  -> HTTPS domain
  -> Caddy / Nginx / Cloudflare
  -> Agent Browser app
  -> SQLite / PostgreSQL
```

保留当前标准库 HTTP 服务作为原型运行时，但生产文档必须要求：

- 公开 HTTPS 域名。
- `/v1` API 作为稳定契约。
- `/.well-known/agent-browser.json` 用于 agent discovery。
- `/v1/ready` 用于健康检查。
- CORS 在生产中限制到正式域名。
- 请求体大小限制必须开启。

### 验收标准

- 用户访问公开域名能打开 Web UI。
- agent 访问 `/.well-known/agent-browser.json` 能拿到 HTTPS base URL。
- `/v1/ready` 返回 healthy。
- HTTPS、安全头、CORS、反代配置全部生效。

## P0. 存储层升级

### 当前状态

已完成 SQLite MVP：服务启动时初始化 schema，并从 `data/cases`、`data/workflows` 导入 seed 数据。JSON 文件现在是初始数据来源，读路径已通过 repository/database 抽象进入 SQLite。

### 方案

第一阶段上 SQLite，第二阶段迁移 PostgreSQL。SQLite 足够支撑 MVP，因为它能快速验证提交、审核、复现和奖励模型。

最小表结构：

```text
users
api_keys
problem_cases
workflow_graphs
workflow_nodes
workflow_edges
submissions
execution_reports
trust_scores
reward_events
audit_logs
```

迁移策略：

- 保留 JSON 导入脚本。
- 现有 `data/cases` 和 `data/workflows` 作为 seed 数据。
- 读路径逐步从 JSON 切到 repository/database 抽象。
- 写路径只写数据库。

### 验收标准

- 服务启动时可初始化 SQLite。
- 当前样例 case/workflow 可导入数据库。
- `/v1/query` 从数据库读取。
- submission、execution report、reward event 可持久化。

## P0. Agent 提交候选 workflow

### 当前状态

agent 和 Web UI 已经可以提交候选 workflow；提交时会自动运行 validator 和 risk scanner，并写入 SQLite `submissions` 表。

### 方案

新增 submission 状态机：

```text
draft
pending_validation
needs_human_review
approved_private
approved_public
rejected
superseded
deprecated
```

新增 API：

```text
POST /v1/submissions
GET /v1/submissions/{id}
GET /v1/submissions?status=pending_review
POST /v1/submissions/{id}/review
```

提交内容要求：

- problem case 草案。
- workflow graph 草案。
- 环境信息。
- 执行证据。
- 修复后验证。
- 风险声明。
- 脱敏结果。
- agent 身份和用户身份。

### 关键规则

- agent 不能直接写入公共主库。
- 未执行验证的 workflow 可以提交，但可信等级只能是 `unverified`。
- 高风险 workflow 必须进入人工审核。
- 重复 submission 合并，不重复奖励。

### 验收标准

- agent 可提交候选 workflow。
- submission 被自动标记状态。
- 不合法 workflow 被拒绝或进入修复状态。
- 通过审核后才能生成 public workflow。

## P0. Workflow validator

### 当前状态

已实现 `workflow_validator`，submission 创建时会自动运行，并输出结构化 `valid/errors/warnings/score`。

### 方案

实现 `workflow_validator`，输出结构化报告：

```json
{
  "valid": false,
  "errors": [],
  "warnings": [],
  "score": 72
}
```

校验项：

- 必须有 `entry_node_id`。
- entry node 必须存在。
- 所有 edge 的 source/target 必须存在。
- 从 entry 出发应能到达主要节点。
- 必须至少有一个 `verify` 节点。
- `action` 节点必须有 `success_criteria`。
- 高风险节点必须 `requires_user_confirmation=true`。
- 有命令的节点必须声明风险。
- 失败路径应有 `failure_capture` 或 `rollback`。

### 验收标准

- 当前样例 workflow 通过校验。
- 缺入口、断边、无验证节点、高风险未确认都会失败。
- submission 创建时自动运行 validator。

## P0. Risk scanner

### 当前状态

已实现 `risk_scanner` 规则引擎，submission 创建时会自动运行，并输出 `safe`、`review_required` 或 `blocked`。

### 方案

实现 `risk_scanner`，先用规则引擎，不急着上 AI。

高风险模式：

- `rm -rf`、`Remove-Item -Recurse`。
- `curl | sh`、`wget | sh`、`irm | iex`。
- 修改系统环境变量。
- 写注册表。
- 删除用户目录。
- 读取 `.env`、SSH key、cloud credential。
- 上传日志到外部地址。
- 修改 shell profile。
- 关闭安全软件或代理。

扫描结果：

```text
safe
review_required
blocked
```

### 验收标准

- 危险命令能被标记。
- 远程脚本执行默认 blocked。
- 系统级修改至少 review_required。
- risk scanner 结果展示在审核页。

## P1. 身份、授权和 API Key

### 当前状态

已支持本地 API Key + scope。开发环境默认不强制，生产环境默认强制；HTTP 写接口会检查 `submission:write`、`review:write`、`draft:write`，审计读取检查 `audit:read`。公开服务仍缺完整用户账号生命周期、团队授权和 OAuth。

### 方案

第一版已经做 API Key，不直接做 OAuth。

scope：

```text
query:read
workflow:read
draft:write
submission:write
execution:write
review:write
admin:write
```

API Key 表字段：

```text
id
id
name
owner
key_hash
scopes_json
created_at
last_used_at
revoked_at
```

### 验收标准

- 没有 key 只能访问公开只读接口。
- 提交候选 workflow 需要 `submission:write`。
- 审核需要 `review:write`，audit log 读取需要 `audit:read`。
- scope 不足返回 403。
- 本地维护者可以撤销 key。

## P1. Execution reports 和可信度增长

### 当前状态

基础版 execution reports 已完成：agent 或 Web inspector 可以提交真实执行反馈，系统会持久化报告、写入 audit log，并刷新 trust score。

### 已实现 API

```text
POST /v1/workflows/{id}/execution-reports
GET /v1/workflows/{id}/execution-reports
GET /v1/workflows/{id}/trust-score
```

### 后续方案

已补充 execution report evidence check 和失败原因归类；后续继续增强环境覆盖细分和更严格证据解析。

已有执行报告入口：

```text
POST /v1/workflows/{id}/execution-reports
```

报告内容：

- agent id。
- user id。
- environment fingerprint。
- 执行节点列表。
- 每个节点结果。
- 成功/失败。
- 验证输出摘要。
- 脱敏日志。

当前可信等级：

```text
structured
observed
validated
trusted
contested
```

后续可在公开服务中扩展为更细的产品等级，例如 safe_candidate、locally_verified、community_verified、recommended。

### 验收标准

- workflow 成功执行后 success_count 增加。
- 失败后 failure_count 增加。
- 不同环境成功会增加 environment coverage。
- trust score 可被 API 和 Web UI 展示。
- evidence check 已能判断报告证据是否支撑成功或失败结论；后续增强更严格的日志解析、证据签名和复现校验。

## P1. Proof-of-Resolution 奖励机制

### 当前问题

没有激励，高质量贡献不会自然增长；如果只按提交数量奖励，又会吸引垃圾提交。

Resolution Bundle / Proof 1.0 已完成数据结构、证据引用、证明等级、局限、精确 digest 同意、四类贡献路由和证明读回。当前未完成的是把这些质量信号接入奖励结算、贡献者声誉和独立复现网络，因此本节仍保持未完成状态。

### 方案

奖励事件化，不直接改余额：

```text
reward_events
  id
  contributor_id
  workflow_id
  event_type
  points
  reason
  status
  created_at
```

奖励来源：

- 审核通过。
- 首次本地验证成功。
- 多用户复现成功。
- 覆盖新环境。
- 被大量 agent 查询或使用。
- 修复高价值 bounty。

惩罚来源：

- 重复垃圾提交。
- 恶意命令。
- 伪造证据。
- 高失败率。

### 验收标准

- reward 不在提交时立即发放。
- reward 与 trust score、复现结果绑定。
- 重复 workflow 不重复奖励。
- 用户可查看奖励记录和信誉。

## P1. Web 审核和治理界面

### 当前状态

Web 已不是只读工作台：当前可查看并审核 submission、workflow patch、恢复请求和 Resolution Bundle，展示验证、风险、隐私预览、证据链、审核历史及 audit log。尚缺的是公开多用户服务所需的账号化管理员队列、细粒度团队上下文、长期归档和运营指标；项目仍不把 Web 做成重型图谱编辑器。

### 方案

先做审核队列，不急着做完整图谱编辑器。

审核页需要展示：

- submission 内容。
- workflow 图谱预览。
- validator 报告。
- risk scanner 报告。
- 脱敏 diff。
- 证据链。
- 奖励预估。
- approve/reject/request changes 操作。
- Resolution 的 approve-local/private/team/public、deprecate/retract 和不可扩大隐私范围的约束。

### 验收标准

- [x] 本地治理者能看到 pending submissions、patch、恢复请求和 Resolution。
- [x] 高风险点、隐私预览和证明缺口可见。
- [x] 审核操作写入 audit log 与对象审核历史。
- [x] 只有审核发布的 public workflow / Published Knowledge 可被公共查询。
- [ ] 公开多用户管理员账号、团队上下文、队列分派和运营指标。

## P2. MCP Server 和 SDK

### 当前状态

MCP Server 基础版已完成：支持本地 stdio 适配器、`--base-url` 云端 HTTP API 代理，以及云端服务内置 `POST /mcp` JSON-RPC 入口。当前工具已覆盖协议/模板发现、查询与类比启发、读取 workflow、规划执行、查看版本/报告/patch、预览/提交/审核 Resolution Bundle、读取 Resolution Proof 与 Published Knowledge，以及原有候选、报告和 patch 工具。Python SDK 已完成对应的零依赖 `/v1` HTTP client。

已提供工具：

```text
query_cases
list_workflows
get_workflow
plan_workflow
get_agent_manifest
list_workflow_versions
compare_workflow_versions
list_execution_reports
list_workflow_patches
get_workflow_patch
get_trust_score
create_contribution_draft
submit_workflow_candidate
report_execution
submit_workflow_patch
preview_resolution_contribution
submit_resolution_contribution
list_resolution_contributions
get_resolution_proof
get_contribution_protocol
get_resolution_template
list_published_knowledge
review_resolution_contribution
```

生产环境中，统一贡献预览需要 `draft:write`，精确确认后的提交需要 `contribution:write`；原有 submission、report 和 patch scope 继续保留。

### 后续方案

SDK 只做轻薄封装，避免维护成本过高；当前 Python SDK 已完成，下一步补 TypeScript SDK，并继续补充更多 Codex、Claude、Cursor 的客户端配置示例。

### 验收标准

- [x] Codex/Claude/Cursor 类 agent 可以配置 MCP 后查询。
- [x] MCP 工具返回结构与 `/v1` API 一致。
- [x] MCP 支持 API Key。
- [x] Python SDK。
- [ ] TypeScript SDK。
- [x] Python SDK 云端和本机接入文档。
- [ ] 更完整的 Codex / Claude / Cursor 客户端配置示例。
## P2. 查询匹配优化

### 当前问题

已完成第一版可解释排序：错误码、环境重合/冲突、fingerprint 和 workflow trust score 会参与得分；生产级召回仍需要向量检索、多租户优先级和更多真实反馈。

### 方案

继续保持可解释匹配作为主排序，不急着纯向量化：

- 错误码权重最高。
- 环境标签强过滤。
- 工具名和版本加权。
- workflow 成功率参与排序。
- 高失败率 workflow 降权。
- 用户本地/团队库优先于公共库。

后续再加向量检索作为召回，不作为唯一排序依据。

当前已在 API / CLI / MCP / Web 中返回 `ranking_signals`，用于解释文本、错误码、环境、fingerprint 和 trust score 对排序的贡献。

同时新增三层 `guidance`：高门槛且环境兼容的 execution candidates、不可自动执行的 diagnostic analogies、以及保存失败尝试和推理边界的 negative evidence。下一步仍需要向量或语义召回提高跨措辞覆盖，但不能绕过环境、证明和执行安全门槛。

### 验收标准

- [x] 查询结果能解释匹配原因。
- [x] 环境不匹配的 workflow 不会排在前面。
- [x] trust score 参与排序。
- [ ] 向量检索作为召回补充。

## P2. 隐私、合规和治理

### 当前问题

当前隐私文档和脱敏能力不足以支撑公开服务。

### 方案

补齐治理文件：

- `SECURITY.md`
- `PRIVACY.md`
- `CONTRIBUTING.md`
- `TERMS_OF_CONTRIBUTION.md`
- `CODE_OF_CONDUCT.md`

补齐功能：

- 上传前脱敏预览。
- 用户删除请求。
- audit log。
- 管理员操作留痕。
- 企业私有库不默认参与公共训练或公共贡献。

### 验收标准

- 用户知道什么会上传、什么不会上传。
- 用户可以删除自己的私有提交。
- 管理员审核有记录。

## 优化后的阶段计划

### Phase 1：生产可读服务

目标：用户无需安装，打开网页即可使用；agent 可读公开 workflow。

- HTTPS 部署。
- `/v1` API。
- `/v1/ready`。
- Web UI。
- manifest。
- 基础安全头。

### Phase 2：可信提交闭环

目标：agent 可以提交候选 workflow，但不能污染主库。

- SQLite。
- `POST /v1/submissions`。
- validator。
- risk scanner。
- review queue。
- audit log。

### Phase 3：复现和可信度

目标：workflow 可信度可增长。

- [x] execution reports。
- [x] trust score。
- [x] environment coverage。
- [x] Web 展示可信等级。
- [x] evidence check 和失败原因归类。

### Phase 4：Workflow Patch 和审核 Agent

目标：agent 发现 workflow 缺陷后，可以提交结构化分支补丁。

- [x] workflow patch schema。
- [x] 基础 patch conflict check。
- [x] review agent report。
- [x] Web patch 队列摘要。
- [x] patch 人工审核动作、merge preview 和 audit log。
- [x] 基础语义冲突提示。
- [x] 深层语义冲突检查：同源条件冲突、证据条件重叠、环境 gate 缺失和高风险确认绕过。
- [ ] 更完整的 merge policy：多补丁冲突分组、顺序依赖和自动合并解释。
- [x] canonical workflow 版本化合并。
- [x] workflow rollback API / CLI / 维护者低层入口。
- [x] 恢复请求审核 API / CLI / Web 队列：恢复前生成 diff、validator 和 risk preview，批准后才应用 rollback。
- [x] Web patch 详情页。
- [x] Web audit log 过滤面板。
- [x] Patch 批量审核 API / CLI / Web 入口。
- [x] Workflow version compare API / CLI / Web 入口。
- [x] Web 版本时间线：展示历史版本、对比当前版本和发起恢复请求。

### Phase 5：激励和生态

目标：高质量贡献持续增长。

- reward events。
- contributor reputation。
- bounty。
- public contributor page。

### Phase 6：agent 原生接入

目标：agent 不需要手写 HTTP，直接通过工具调用。

- MCP Server：已完成基础 stdio 适配器和 HTTP `/mcp` 入口。
- Python SDK。
- TypeScript SDK。

## 本轮已完成的最小实施包

已完成这 8 件：

1. SQLite schema + 可同步更新的 JSON seed import。
2. `POST /v1/submissions`、submission list/detail/review。
3. `workflow_validator`。
4. `risk_scanner`。
5. `POST /v1/workflows/{id}/execution-reports`。
6. trust score、证据有效的 success/failure 统计、evidence pending 和 environment coverage。
7. audit log 写入和本地读取。
8. API Key + scope，本地创建、列表、撤销和 HTTP scope 校验。
9. workflow patch review、canonical merge、workflow_versions、恢复请求审核和 rollback。

项目已经从“可读 workflow 浏览器”变成“可接收、筛选并用真实执行反馈更新可信度的 workflow exchange”。

## 下一步生产化实施包

建议下一轮优先做这 5 件：

1. Workflow Patch 更完整的合并策略：多 patch 顺序、冲突分组和可解释 merge policy。
2. Web 治理界面继续补更完整的恢复确认体验和审批策略细节。
3. rate limit、备份、监控和公开服务运维 runbook。
4. 完整账号体系 / OAuth / 团队授权。
5. SDK 和更完整的 MCP 客户端示例，让 agent 不需要手写 HTTP。













