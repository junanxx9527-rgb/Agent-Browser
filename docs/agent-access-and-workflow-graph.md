# 外部 Agent 接入与工作流图谱设计

## 目标场景

Agent Browser / Agent Brokerage 的核心不是让用户手动查资料，而是让 agent 在执行任务过程中主动识别“我遇到了已知问题”，随后调用 Browser 获取可执行工作流，并在低风险路径上自动推进问题解决。

理想闭环：

1. agent 运行任务时发现错误、异常日志、环境冲突或反复失败。
2. agent 提取问题指纹、环境摘要、当前步骤、失败证据。
3. agent 调用 Agent Brokerage 查询相似问题。
4. Browser 返回一个或多个适用工作流：包含诊断节点、判断节点、操作节点、验证节点和风险标记。
5. agent 按工作流自动执行只读诊断和低风险修复。
6. 遇到高风险操作时暂停，请用户确认。
7. 修复后 agent 回传执行轨迹、验证结果和失败分支，生成本地贡献草稿。
8. 用户确认后，草稿经脱敏和审核进入公共案例库。

## 让其他用户的 Agent 可以访问，需要什么

### 1. 稳定的公共访问层

- 公共 HTTPS API 域名。
- 版本化 API，例如 `/v1/query`、`/v1/workflows/{id}`。
- OpenAPI 文档，方便任意 agent、SDK、MCP Server 自动接入。
- 低延迟查询路径：问题指纹、关键词、环境标签和向量检索应分层处理。
- 限流和缓存：匿名读、登录读、贡献写入要有不同额度。

### 2. Agent 接入协议

每个 agent 至少要能发送：

- 当前任务目标。
- 当前失败步骤。
- 错误日志摘要。
- 环境摘要：OS、shell、工具、版本、代理、权限、项目类型。
- 可执行能力声明：是否允许读文件、改配置、运行命令、联网、删除文件。
- 用户授权范围：只读查询、生成草稿、匿名统计、公开贡献。

Browser 返回：

- 匹配到的案例。
- 推荐工作流。
- 每个节点的风险级别。
- 每一步的执行命令或动作说明。
- 每一步的验证条件。
- 需要用户确认的边界。
- 失败后可走的分支。

### 3. 身份、授权和安全

- API Key / OAuth App 风格授权。
- agent 连接页：像 GitHub 授权应用一样展示权限。
- Token 可撤销、可设置作用域、可按设备/agent 单独管理。
- 高风险节点必须显式标记，默认不能被 agent 静默执行。
- 上传前强制本地草稿、脱敏预览和用户确认。

### 4. 公共库和私有库

- 公共库：审核通过、可被所有 agent 查询。
- 用户私有库：只对用户自己的 agent 可见，保存本机验证过的路径和私有经验。
- 团队私有库：企业或团队共享，但不进入公共库。
- 本地缓存：网络异常时仍可查询已验证案例。

### 5. 贡献与审核系统

- agent 不直接提交“结论”，只提交执行记录。
- 平台把多次执行记录聚合成可信工作流。
- 贡献需要记录环境、证据、步骤、验证结果和失败分支。
- 高风险命令、系统级修改、远程脚本、删除操作进入人工审核。
- 工作流需要版本化，旧版本可回滚。

## 从 Knowledge Platform 迁移过来的图谱思想

参考 `knowledge-platform` 的核心结构：

- `Module`：知识模块节点。
- `ModuleEdge`：模块之间的有向依赖边。
- `parent_id`：模块嵌套。
- `owner_user_id = NULL`：公共图谱。
- `owner_user_id != NULL`：用户私有图谱。
- `SubmitRequest` / `IterationRequest`：私有内容提交为公共内容、公共内容迭代审核。

Agent Browser 中可以对应为：

| Knowledge Platform | Agent Browser |
|---|---|
| Module | WorkflowNode / OperationNode |
| ModuleEdge | WorkflowEdge / ConditionalTransition |
| parent_id | 子流程 / 阶段 / 复合操作 |
| module_type | node_type：task / diagnose / decision / action / verify / note |
| private module | 用户私有修复节点或本地经验 |
| public module | 公共可复用工作流节点 |
| submit request | 将本地修复记录申请进入公共库 |
| iteration request | 对公共工作流发起修订 |
| AI review | 对贡献进行风险、脱敏、证据链和可复现性评分 |

## Browser 内部数据应该如何排布

推荐不要只存“案例文章”，而是分成四层。

### 第一层：Problem Case

表示“一个问题族”。

例子：`Codex Windows sandbox helper fails with ShellExecuteExW 1223 when proxy points to 127.0.0.1:7897`

字段：

- `id`
- `title`
- `summary`
- `problem_fingerprints`
- `symptoms`
- `environment_matchers`
- `risk_profile`
- `workflow_ids`
- `status`
- `versions`

### 第二层：Workflow Graph

表示一个可执行排障流程。

字段：

- `id`
- `case_id`
- `title`
- `entry_node_id`
- `nodes`
- `edges`
- `required_capabilities`
- `default_policy`
- `version`
- `visibility`

### 第三层：Workflow Node

表示流程中的一步。它不是普通笔记，而是 agent 可理解、可执行、可验证的单元。

节点类型：

- `task`：总任务或子任务。
- `diagnose`：只读诊断。
- `decision`：根据证据判断走哪条分支。
- `action`：执行修复操作。
- `verify`：验证是否修好。
- `rollback`：失败回滚。
- `note`：解释、风险说明、人工提示。

节点字段：

- `id`
- `type`
- `title`
- `intent`
- `inputs`
- `commands`
- `expected_evidence`
- `risk`
- `requires_user_confirmation`
- `timeout_seconds`
- `success_criteria`
- `failure_capture`
- `privacy_notes`

### 第四层：Workflow Edge

表示从一个节点到另一个节点的连接，核心是“什么情况下走这条边”。

边字段：

- `id`
- `source_id`
- `target_id`
- `condition`
- `condition_type`
- `priority`
- `label`
- `on_failure`
- `owner_user_id`

边的条件类型：

- `always`
- `evidence_contains`
- `exit_code_equals`
- `file_exists`
- `env_var_equals`
- `port_owned_by_process`
- `manual_choice`
- `model_judgement`

## 一个可执行图谱示例

问题：`ShellExecuteExW 1223 / 127.0.0.1:7897 proxy`

```text
task: 修复 Codex sandbox helper 启动失败
  -> diagnose: 读取 HTTP_PROXY / HTTPS_PROXY
  -> decision: 是否指向 127.0.0.1:7897
      true  -> diagnose: 检查 7897 是否由 verge-mihomo 占用
      false -> note: 转入其他 ShellExecuteExW 1223 分支
  -> action: 为后端进程排除代理环境变量
  -> verify: 重跑之前失败的文件助手操作
      success -> note: 记录本地修复并生成贡献草稿
      failure -> rollback/note: 收集 setup_marker.json 和后端日志
```

## Agent 自动执行策略

Agent 不能拿到工作流后无条件全自动跑完。建议按风险分层：

| 风险 | 例子 | 默认策略 |
|---|---|---|
| `read_only` | 读取环境变量、检查端口、读取日志 | 可自动执行 |
| `local_config` | 修改本项目配置、写本地草稿 | 可自动执行或轻提示 |
| `system_config` | 改系统环境变量、改全局代理、重启服务 | 必须用户确认 |
| `destructive` | 删除文件、清空缓存、重置仓库 | 必须用户确认并展示回滚方案 |
| `remote_execution` | 运行远程脚本、上传日志 | 默认禁止，除非用户显式授权 |

## 最小 MVP 数据库表

当前已经有 SQLite MVP，JSON 作为 seed 数据导入。后续迁移 PostgreSQL 时，完整表可以扩展为：

- `users`
- `agents`
- `agent_tokens`
- `problem_cases`
- `workflow_graphs`
- `workflow_nodes`
- `workflow_edges`
- `submissions`
- `execution_reports`
- `trust_scores`
- `reward_events`
- `audit_logs`
- `workflow_versions`

其中 `workflow_nodes` 和 `workflow_edges` 是核心，直接继承知识平台的模块和连线思想。

## 近期实现建议

1. 增加 API Key 和 scope，控制公开提交权限。
2. 增加 submission 审核动作和 audit log 写入。
3. 增加 execution reports，让 workflow 可信度可增长。
4. 增加 MCP Server，让 agent 通过工具协议读取和提交。
5. 后续再引入 Web 图谱编辑器，可直接复用 Knowledge Platform 的 React Flow 交互思路。
