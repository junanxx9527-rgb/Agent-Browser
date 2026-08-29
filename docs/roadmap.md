# 路线图

## v0.1 初始化

- [x] 项目骨架。
- [x] 本地 JSON 案例库。
- [x] 标准库 HTTP API。
- [x] CLI 查询和贡献草稿。
- [x] 最小脱敏器。
- [x] 基础测试。

## v0.2 人类与 Agent 双入口

- [x] 人类 Web UI。
- [x] Agent discovery manifest。
- [x] workflow 图谱数据结构。
- [x] `/v1` 版本化 API。
- [x] `/v1/ready` 健康检查。
- [x] 生产部署骨架：Dockerfile、Caddyfile、systemd、`.env.example`。

## v0.3 可信提交闭环

目标：agent 可以提交候选 workflow，但不能直接污染公共主库。

- [x] SQLite schema。
- [x] JSON seed import。
- [x] `POST /v1/submissions`。
- [x] `GET /v1/submissions` / `GET /v1/submissions/{id}`。
- [x] submission 自动初判状态机。
- [x] workflow validator。
- [x] risk scanner。
- [x] `POST /v1/submissions/{id}/review` 审核动作。
- [x] audit log 写入和查询。
- [x] API Key scope 保护写入、审核和审计接口。

## v0.4 复现和可信度

目标：workflow 的可信度可以通过真实执行反馈增长。

- [x] `POST /v1/workflows/{id}/execution-reports`。
- [x] `GET /v1/workflows/{id}/execution-reports`。
- [x] `GET /v1/workflows/{id}/trust-score`。
- [x] trust score。
- [x] environment coverage。
- [x] success/failure 统计。
- [x] token saved 估算字段。
- [x] execution report evidence check 和失败原因归类。
- [x] Web 展示可信等级和最近报告。
- [x] API Key `report:write` scope。

## v0.5 Workflow Patch 和平台审核 Agent

目标：agent 发现原 workflow 在某些环境下不完整时，可以提交结构化补丁；平台 agent 能立刻检查这次修改是否合理、安全、可复现。

- [x] workflow patch schema：patch type、环境条件、新增/修改节点和边、证据、验证。
- [x] `POST /v1/workflows/{id}/patches`。
- [x] `GET /v1/workflows/{id}/patches` / `GET /v1/patches/{id}`。
- [x] 基础 patch conflict check：节点/边 ID 冲突、引用不存在、删除不存在。
- [x] 基础 evidence/privacy check：证据数量和脱敏提示。
- [x] review agent report：结构、风险、证据、价值四类检查。
- [x] `POST /v1/patches/{id}/review` 人工审核动作、merge preview 和 audit log。
- [x] `approve-public` 应用到 canonical workflow，并写入 `workflow_versions`。
- [x] `POST /v1/workflows/{id}/rollback`、CLI 和维护者低层回滚入口。
- [x] 恢复请求审核流：`rollback-requests` API / CLI / Web 队列，批准后才应用 rollback。
- [x] 基础语义冲突提示：重复 always 分支、同源同条件分支、删除节点悬空边。
- [x] Web patch 队列的基础审核按钮。
- [x] 深层 patch conflict check：检测同源条件冲突、证据条件重叠、环境分支 gate 缺失和高风险确认绕过。
- [ ] 更完整的合并策略：多 patch 顺序、冲突自动分组、可解释 merge policy。
- [x] Web patch 详情页：展示 merge preview、证据链、版本历史和审核历史。
- [x] Web audit log 过滤面板：按 target type / target id 查看治理记录。
- [x] Patch 批量审核 API / CLI / Web 入口。
- [x] Workflow version compare API / CLI / Web 入口。
- [x] Web 版本时间线：展示历史版本、对比当前版本和发起恢复请求。

## v0.6 贡献激励

目标：鼓励高质量、可复现、有证据链的 workflow 贡献。

- [ ] reward events。
- [ ] contributor reputation。
- [x] Resolution Bundle / Proof 基础规则、证据引用、等级校验和精确 digest 同意。
- [ ] 将 Resolution Proof 质量、独立复现和反证状态接入 reward events。
- [ ] token saved / time saved / attempts avoided 综合价值估算。
- [ ] platform credit：API 额度、私有库容量、优先审核、模型验证额度。
- [ ] bounty 草案。
- [ ] 贡献者主页。

## v0.7 Agent 原生接入

目标：Codex、Claude、Cursor 等 agent 可以通过工具协议直接使用 Browser。当前已具备 MCP 基础接入，后续继续补 SDK 和更完整示例。

- [x] MCP Server：stdio 适配器、云端 HTTP `/mcp` 入口和基础工具集。
- [x] 查询结果返回可解释 `ranking_signals`，错误码、环境匹配和 trust score 参与排序。
- [x] 查询结果区分 execution candidate、diagnostic analogy 和 negative evidence；类比永不自动执行。
- [x] Python SDK：零依赖 `/v1` HTTP client。
- [x] Agent 可直接读取的 `contribute-resolution` Skill、模板、校验和提交脚本。
- [ ] TypeScript SDK。
- [x] API Key scope。
- [x] Resolution Bundle Agent 使用示例。

## v0.8 完整公共服务

目标：用户无需安装即可直接访问生产服务，企业和团队可使用私有库。

- [ ] 账号系统。
- [x] 本地 API Key 管理。
- [x] Web API Key 管理。
- [ ] PostgreSQL 迁移路径。
- [x] 本地 Web 治理台与 Resolution 生命周期审核。
- [ ] 公开多用户管理员后台与队列分派。
- [x] private/team/public/local 数据模型与检索隔离。
- [ ] 完整团队成员授权上下文。
- [ ] 备份、监控、限流、滥用防护。
- [ ] 隐私政策、贡献条款、安全政策。

## v0.9 Proactive Risk Guardian

目标：从“用户发现问题后查询工作流”扩展为“本机主动发现风险、形成证据事件、再接入工作流”，同时保证检测本身不会造成额外伤害。

- [ ] 固化硬优先级：不可逆风险 > 常见高危 > 反复复发 > 常见。
- [ ] Windows Observe-only 探针：持续写盘、空间快速耗尽、存储健康异常。
- [x] Probe DAG：独立探针可并行、分别超时；一次观测快照供多条规则复用。
- [x] Guardian Observation / Risk Incident / lifecycle / recurrence 数据模型。
- [x] CLI、HTTP、MCP 的本地检查与事件读取入口。
- [x] cohort + 去重主体 + 多渠道证据 + 时间趋势的常见度模型。
- [x] 使用比例置信下界，禁止把 30% 或 10% 写成全局唯一阈值。
- [ ] workflow 版本级复发率与“修复不充分/升级覆盖/根因错误”分类。
- [x] ScreeningRecommendation Schema、影子记录：适用环境、规则版本、强度、有效期、冷却和隐私边界；尚未激活或分发。
- [ ] 影子模式和灰度筛查；阳性进入本地事件，原始设备证据默认不上报。
- [ ] 受控止损：先覆盖 Agent 自己管理的任务，再评估外部进程和系统配置。

G0 已完成的策略核心：

- [x] 可配置 cohort、时间窗、主体/渠道去重和 Wilson 比例区间函数。
- [x] `insufficient_data / observed / emerging / common / widespread` 可解释判定。
- [x] 常见度评估与 ScreeningRecommendation 分离。
- [x] 罕见但有直接证据的不可逆风险可以独立触发只读筛查。
- [x] 小样本、重复调用、单一查询信号、多渠道、趋势和复发模拟测试。

完整设计见 [proactive-risk-guardian-plan.md](proactive-risk-guardian-plan.md)。








