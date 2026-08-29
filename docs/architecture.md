# 架构草案

## 目标

Agent Browser / Agent Brokerage 要把真实世界中的错误、诊断、修复、复测与失败路径沉淀成可复用、可验证、可演进的 agent 工作流网络。

项目主形态不是重型网页浏览器，而是 **Agent Workflow Exchange**：agent 遇到重复且可复现的问题时，可以查询 workflow、按风险策略执行、回传执行报告；当发现原 workflow 对某些环境不完整时，可以提交 workflow patch / candidate branch，由平台 agent、规则扫描和人类审核共同判断是否合入公共知识库。

## 产品形态

```text
Agent / CLI / MCP / SDK
        |
        v
Agent Brokerage API / Local Sidecar
        |
        +-- problem matching
        +-- workflow registry
        +-- workflow patch queue
        +-- execution reports
        +-- resolution bundles and proofs
        +-- validation and review
        +-- trust score
        +-- reward events
        |
        v
Human Web Inspector
```

Web 界面是 inspector 和治理台，用来查看图谱、可信度、执行报告、候选提交和审核结果；主入口应该是 agent 原生协议、CLI、MCP Server 和 SDK。

## 核心对象

### Problem Case

表示一个可复现的问题族，保存问题指纹、症状、环境匹配条件、关联 workflow 和当前状态。

### Workflow Graph

表示 agent 可执行的解决流程。节点是诊断、判断、操作、验证、回滚或说明；边是带条件的分支。

### Workflow Patch / Candidate Branch

表示 agent 对现有 workflow 的补充。它不是普通文档，而是一次结构化变更：新增适用环境、新判断条件、新节点、新边、新验证步骤、证据和风险声明。当前 MVP 先通过 `submissions` 接收候选 workflow，后续需要把“基于哪个 workflow 的 patch、改了什么分支、影响哪些环境”显式建模。

### Execution Report

表示某个 agent 或用户在真实环境中执行 workflow 后的反馈。它至少包含状态、环境、执行步骤、证据和 token saved 估算。成功报告先作为候选；只有审核时通过当前 canonical 版本、真实节点、验证节点和证据门禁后才提升可信度。失败或 blocked 报告用于暴露环境缺口或风险问题。

### Resolution Bundle / Proof

Resolution Bundle 是 Agent 解决或调查问题后的统一贡献信封，包含问题、相关环境、复现、调查假设、失败尝试、证明、证据索引、隐私、来源和用户同意。它按事实路由为 execution report、workflow patch、new workflow 或 diagnostic insight。

Bundle 是不可变 intake，不直接充当搜索索引。校验、隐私、近重复和人工审核通过后，系统生成带所有者、可见性、证据强度、验证版本、新鲜度和生命周期的 Published Knowledge 投影；公共检索只读取 public + published 投影。这样投稿事实、治理状态和面向检索的知识不会互相覆盖。

Resolution Proof 不是布尔成功标记，而是 before / intervention / after / verification / alternatives / limitations 的条件论证。只有 execution candidate 能进入本地规划；diagnostic insight、analogy 和 negative evidence 永远不可自动执行。

### Review / Validation

平台 agent 和规则系统先做结构校验、风险扫描、证据检查、隐私检查和冲突检查；高价值或高风险提交再进入人类审核。

### Trust Score

基于真实执行报告计算可信等级。当前规则先保持可解释：成功次数、失败次数、环境覆盖。后续可以引入更细的权重，例如报告者声誉、复现证据质量、版本新鲜度和失败原因。

### Reward Event

记录贡献激励事件。早期建议先用贡献积分、声誉和平台 credit，不急着直接发行代币；等平台出现真实 API 额度、审核成本、企业采购或赏金市场，再考虑 token 化。

## 当前初始化形态

```text
agent / CLI / human
        |
        v
Agent Brokerage API
        |
        +-- local case repository
        +-- matcher
        +-- workflow graph registry
        +-- submission queue
        +-- validator / risk scanner
        +-- execution report store
        +-- trust score store
        +-- contribution draft builder
        +-- resolution validator / router
        +-- redaction guard
```

当前版本先用本地 JSON seed、SQLite 和标准库 HTTP 服务跑通闭环。

## 治理闭环

```text
agent 发现问题
  -> 查询 Problem Case 和 Workflow Graph
  -> 若无精确命中，读取不可执行的类比与负面证据
  -> 生成 Execution Plan
  -> 自动执行 read_only / 低风险节点
  -> 高风险节点请求用户确认
  -> 回传 Execution Report
  -> 读取 contribute-resolution Skill，生成并本地预览 Resolution Bundle
  -> 用户确认精确 digest 后路由为报告、Patch、新工作流或诊断洞察
  -> 平台 validator、risk scanner、review agent 和人类审核
  -> 通过后提升公共 workflow 版本
  -> trust score 和 reward event 更新
```

## 未来模块

- MCP Server：让 Codex、Claude Code、Cursor 等 agent 以工具形式查询和回传 workflow。
- SDK：提供 Python / TypeScript 客户端，降低 agent 接入成本。
- Workflow patch 合并模型：显式记录 base workflow、变更范围、环境条件和冲突检查。
- 审核后台：处理高风险方案、低可信贡献、重复案例和系统级修改。
- 索引服务：从简单关键词匹配演进到向量检索、图谱检索和环境匹配。
- 私有库：支持用户或团队内部 workflow，不进入公共知识库。
- 激励系统：先做贡献积分、声誉、平台 credit，再评估 token 化。

## 关键原则

- agent 不直接污染公共主库，候选 workflow 和 patch 必须先进入审核队列。
- 上传前必须本地草稿优先，公开前必须脱敏预览和用户确认。
- 公共案例优先保存证据链、环境条件和验证结果，而不是只保存结论。
- 高风险操作必须显式标记，并在 agent 执行前请求用户确认。
- trust score 必须能解释，不用黑盒分数替代证据。
- token saved 是价值指标之一，但早期只能估算，不能作为唯一奖励依据。
- 开源版本保证自由、透明、可审计；在线服务负责共同积累和即时可用。
