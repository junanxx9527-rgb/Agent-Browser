# Agent-Browser / Agent Brokerage

[English](README.md) · **简体中文**

[直接查看三个排障案例](https://junanxx9527-rgb.github.io/Agent-Browser/#zh) · [MCP Registry](https://registry.modelcontextprotocol.io/v0.1/servers/io.github.junanxx9527-rgb%2Fagent-brokerage-explorer/versions/latest)

**0.6.1 · Python 3.10+ · [MIT](LICENSE)**

[下载只读 MCPB](https://github.com/junanxx9527-rgb/Agent-Browser/releases/download/v0.6.1/agent-brokerage-explorer-0.6.1.mcpb) · [接入指南](EXPLORER.md) · [版本与校验值](https://github.com/junanxx9527-rgb/Agent-Browser/releases/tag/v0.6.1) · [反馈](https://github.com/junanxx9527-rgb/Agent-Browser/issues/new)

**第一次体验**　安装到兼容 MCPB 的客户端，或将文件按 ZIP 解压后在解压目录运行 `python -I -B explorer.py --check`。需要 Python 3.10+，无需 API Key。

> 试着问「搜索 ShellExecuteExW 1223，打开匹配的工作流，说明应先核对哪些证据，不要运行命令。」

Explorer 仅开放三个查询工具，使用临时数据库。随附三个 Windows 排障案例，不会自动修复。下文介绍完整的 40 工具服务，含写入与审核能力。

## 安装排障技能

使用内置案例比较症状与反证，无需服务器。它只提供诊断建议，不执行修复。

```bash
npx skills add junanxx9527-rgb/Agent-Browser --skill triage-windows-workflows --project
```

## 完整服务

先从只读查询开始。克隆到可写目录，保持 `AGENT_BROWSER_MCP_BASE_URL` 和 `AGENT_BROWSER_BASE_URL` 未设置，使用本地 SQLite 和随附数据。

```powershell
git clone https://github.com/junanxx9527-rgb/Agent-Browser.git
cd Agent-Browser
$env:PYTHONPATH = "src"
python -m agent_browser.cli list-workflows
```

macOS 和 Linux 将环境变量赋值改为 `export PYTHONPATH=src`。MCP 客户端配置如下，把路径替换为仓库内 `src` 的绝对路径。Windows 可用正斜杠。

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

先调用 `list_workflows`，选一个 ID 再看 `get_workflow`。此版本提供 40 个工具，包含提交和审核操作。分享前请脱敏并确认预览。

面向 AI agent 的问题解决工作流交换、复现验证与可信贡献网络原型。

这个仓库已经推进到可运行的“投稿—审核—发布—检索”闭环 MVP：Resolution Bundle 是不可变投稿信封，只有审核生成的 Published Knowledge 才进入公共检索；新 workflow 审核后进入 canonical registry，execution report 只有通过版本、canonical 节点和证据门禁后才影响可信度。CLI、Python SDK、MCP、HTTP API 和 Web 治理台共享同一协议。
它仍不是完整的公开多租户生产服务；账号/OAuth、团队级授权、限流、备份监控、独立复现网络和贡献激励仍需继续演进。

[在 Google Colab 打开](https://colab.research.google.com/github/junanxx9527-rgb/Agent-Browser/blob/main/examples/inspect-workflows.ipynb) · [在 GitHub 查看示例与实测输出](examples/inspect-workflows.ipynb)

## 当前定位

- `Agent Browser`：人类用的轻量 inspector，用来查看 workflow 图谱、可信度、执行报告、候选提交和审核结果。
- `Agent Brokerage`：agent、CLI、SDK、MCP Server 调用的工作流交换与调度服务，是项目主入口。
- `Workflow Exchange`：agent 发现某个 workflow 在特定环境下不完整时，提交 workflow patch / candidate branch，补充条件、分支、验证和证据。
- `Validation Network`：平台 agent、风险扫描器、人类审核者和真实 execution report 共同判断一次补充是否安全、合理、可复现。
- 开源仓库：保存协议、模板、案例格式、贡献规范和可自部署代码。
- 在线服务：未来提供统一 API、账号授权、搜索索引、贡献审核、可信度评分、token saved 统计和跨用户案例聚合。

## 快速开始

本项目当前只依赖 Python 标准库，适合先跑通最小闭环。

```powershell
$env:PYTHONPATH = "src"
python -m agent_browser.cli list-cases
python -m agent_browser.cli query --text "ShellExecuteExW 1223 HTTP_PROXY 7897"
python -m agent_browser.cli list-workflows
python -m agent_browser.cli plan-workflow workflow-win-shellexecuteexw-1223-proxy-7897 --capability read_env --capability run_commands
python -m agent_browser.cli submit-workflow --workflow-file data/workflows/shellexecuteexw-1223-proxy-7897.workflow.json --submitter local-agent
python -m agent_browser.cli list-submissions
python -m agent_browser.cli create-api-key --name local-agent --scope submission:write --scope patch:write --scope report:write --scope review:write --scope audit:read
python -m agent_browser.cli list-api-keys
python -m agent_browser.cli review-submission SUBMISSION_ID --action approve-private --reviewer local-maintainer --notes "validated locally"
python -m agent_browser.cli submit-patch workflow-win-shellexecuteexw-1223-proxy-7897 --patch-file patch.json --submitter local-agent --evidence "verified locally"
python -m agent_browser.cli list-patches --workflow-id workflow-win-shellexecuteexw-1223-proxy-7897
python -m agent_browser.cli review-patch PATCH_ID --action approve-public --reviewer local-maintainer --notes "merge preview validated"
python -m agent_browser.cli review-patches --patch-id PATCH_ID --patch-id PATCH_ID_2 --action reject --reviewer local-maintainer --notes "batch triage"
python -m agent_browser.cli list-workflow-versions workflow-win-shellexecuteexw-1223-proxy-7897
python -m agent_browser.cli compare-workflow-versions workflow-win-shellexecuteexw-1223-proxy-7897 --from-version-id WORKFLOW_VERSION_ID
python -m agent_browser.cli request-rollback workflow-win-shellexecuteexw-1223-proxy-7897 --version-id WORKFLOW_VERSION_ID --requester local-agent --reason "restore known-good version"
python -m agent_browser.cli list-rollback-requests --workflow-id workflow-win-shellexecuteexw-1223-proxy-7897
python -m agent_browser.cli review-rollback-request ROLLBACK_REQUEST_ID --action approve --reviewer local-maintainer --notes "preview validated"
python -m agent_browser.cli report-execution workflow-win-shellexecuteexw-1223-proxy-7897 --status success --reporter local-agent --os Windows --tool Codex --tag proxy --evidence "verified locally" --token-usage baseline_estimate=8000 --token-usage after_workflow=2200
python -m agent_browser.cli trust-score workflow-win-shellexecuteexw-1223-proxy-7897
python -m agent_browser.cli list-audit-logs --target-type workflow
python -m agent_browser.cli preview-resolution --bundle-file my-resolution.json
python -m agent_browser.cli contribution-protocol
python -m agent_browser.cli init-resolution --output my-resolution.json
python -m agent_browser.cli submit-resolution --bundle-file my-resolution.json --confirm-digest PREVIEW_DIGEST
python -m agent_browser.cli show-resolution-proof RESOLUTION_ID
python -m agent_browser.cli review-resolution RESOLUTION_ID --action approve-public --reviewer local-maintainer
python -m agent_browser.cli list-published-knowledge
python -m agent_browser.server --host 127.0.0.1 --port 8765
python -m agent_browser.mcp_server
python -m agent_browser.mcp_server --base-url https://agent-brokerage.example.com --api-key YOUR_API_KEY
```

如果没有把 `src` 安装进环境，可以临时这样运行：

```powershell
$env:PYTHONPATH = "src"
python -m agent_browser.cli list-cases
python -m agent_browser.server
```

启动后打开：`http://127.0.0.1:8765/`。这个入口给人类使用；agent 使用 `/.well-known/agent-browser.json`、`/v1/contribution-protocol`、`/v1/resolution-template`、公开 Schema、仓库内 Skill 或 MCP。生产环境默认要求写接口携带 API key。统一贡献预览需要 `draft:write`，确认后提交需要 `contribution:write`，审核发布需要 `review:write`；任何上传都必须先展示精确摘要并取得匹配 digest 的用户确认。

## MCP Server

现在支持 MCP 工具接入。支持两种方式：本地 stdio server 直接读本机 SQLite，或使用 `--base-url` 把 MCP 调用代理到云端 Agent Brokerage API。云端服务也会暴露 `POST /mcp`，并在 `/.well-known/agent-browser.json` 的 `endpoints.mcp` 中声明入口。

当前 MCP 工具覆盖协议/模板发现、查询与类比启发、读取 workflow、规划执行、读取 Resolution Proof、预览/提交/审核 Resolution、读取 Published Knowledge，以及报告/patch/候选接口。详见 [docs/mcp.md](docs/mcp.md) 和 [docs/resolution-bundle.md](docs/resolution-bundle.md)。

Web 端也提供 Agent 接入面板，可粘贴管理员 API Key，创建/查看/撤销 agent key，测试当前 Agent API Key 是否可用，并生成 stdio MCP 客户端配置。生产环境首次管理员 key 仍建议用 CLI bootstrap：`python -m agent_browser.cli create-api-key --name admin --scope admin:write`。

## Python SDK

`AgentBrowserClient` 是 `/v1` API 的零依赖薄封装，适合 agent、脚本或 CI 直接调用平台。

```python
from agent_browser import AgentBrowserClient

client = AgentBrowserClient("http://127.0.0.1:8765", api_key="YOUR_API_KEY", no_proxy=True)
matches = client.query_cases(
    "ShellExecuteExW 1223 HTTP_PROXY 7897",
    environment={"os": "Windows", "tool": "Codex"},
    limit=3,
)
workflow_id = matches[0]["workflow_ids"][0]
plan = client.plan_workflow(workflow_id, agent_capabilities=["read_env", "run_commands"])
guardian_report = client.guardian_calibration_report()
```

详见 [docs/sdk.md](docs/sdk.md)。

## API 草案

- `GET /` / `GET /ui`：人类可访问的问题工作流浏览器。
- `GET /health`：服务健康检查。
- `GET /.well-known/agent-browser.json`：给外部 agent 自动发现服务能力。
- `GET /contribution-protocol` / `GET /resolution-template` / `GET /schemas/resolution-*.schema.json`：远程 Agent 的机器可读贡献入口。
- `GET /published-knowledge`：只列出通过审核且可公开检索的知识投影。
- `GET /auth/whoami`：用当前 API Key 自检 agent 接入是否可用，只返回 key 元数据。
- `GET /cases`：列出本地案例库。
- `GET /workflows`：列出可执行工作流图谱。
- `GET /workflows/{workflow_id}`：读取单个工作流图谱。
- `GET /workflows/{workflow_id}/versions`：读取 canonical workflow 的版本历史。
- `GET /workflows/{workflow_id}/versions/compare`：对比某个历史版本和当前 canonical workflow 或另一个历史版本。
- `POST /workflows/{workflow_id}/rollback-requests`：创建恢复请求，生成目标历史版本与当前 canonical workflow 的差异、校验和风险预览；生产环境需要 `review:write`。
- `GET /rollback-requests` / `GET /rollback-requests/{request_id}`：查看恢复请求队列和单条预览。
- `POST /rollback-requests/{request_id}/review`：审核恢复请求；批准后才会追加新的 rollback 版本记录；生产环境需要 `review:write`。
- `POST /workflows/{workflow_id}/rollback`：维护者低层接口，直接将 canonical workflow 回滚到某个历史版本 payload，并追加 rollback 版本记录；生产环境需要 `review:write`。
- `POST /query`：提交问题文本和环境摘要，返回相似案例、可执行候选、不可自动执行的诊断类比、负面证据与排序解释。
- `POST /resolution-contributions/preview`：校验、脱敏扫描、选择路线并返回用户确认摘要和 digest，不上传。
- `POST /resolution-contributions`：提交带有精确 digest 同意的不可变 Resolution Bundle，并路由到待审核对象；不会自动发布或提升可信度。
- `GET /resolution-contributions` / `GET /resolution-contributions/{resolution_id}`：读取统一贡献记录。
- `GET /resolution-proofs/{resolution_id}`：读取主张、前后证据链、复测、局限与来源。
- `POST /resolution-contributions/{resolution_id}/review`：批准、要求修改、拒绝、弃用或撤回；批准后生成 Published Knowledge。
- `GET /resolution-contributions/{resolution_id}/reviews`：读取 Resolution 审核历史。
- `POST /workflows/{workflow_id}/plan`：根据 agent 能力和风险策略生成执行计划。
- `POST /workflows/{workflow_id}/patches`：提交基于现有 workflow 的结构化补丁，自动生成 review agent report；生产环境需要 `patch:write`。
- `GET /workflows/{workflow_id}/patches` / `GET /patches/{patch_id}`：查看补丁队列和单个补丁审核报告。
- `POST /patches/{patch_id}/review`：人工审核 workflow patch；`approve-public` 会生成 merge preview、应用到 canonical workflow、写入 `workflow_versions` 和 audit log；生产环境需要 `review:write`。
- `POST /patches/review-batch`：批量审核 workflow patch，逐项返回成功或失败；生产环境需要 `review:write`。
- `POST /workflows/{workflow_id}/execution-reports`：提交真实执行报告、复现证据和 token saved 估算；生产环境需要 `report:write`。
- `GET /workflows/{workflow_id}/execution-reports`：查看某个 workflow 的执行报告。
- `GET /workflows/{workflow_id}/trust-score`：查看基于真实报告计算出的可信等级、成功/失败次数和环境覆盖。
- `POST /contributions/draft`：生成本地贡献草稿，不直接公开上传。
- `POST /submissions`：提交候选 workflow，自动运行结构校验和命令风险扫描；生产环境需要 `submission:write`。
- `GET /submissions` / `GET /submissions/{submission_id}`：查看候选 workflow 队列和详情。
- `POST /submissions/{submission_id}/review`：本地审核候选 workflow，支持批准、拒绝或要求继续修改；生产环境需要 `review:write`。
- `GET /audit-logs`：查看本地治理操作审计记录；生产环境需要 `audit:read`。
- `POST /guardian/check`：在服务所在本机运行 Observe-only 并行 Probe DAG；生产环境需要 `guardian:run`。
- `GET /guardian/incidents`：按不可逆、常见高危、复发、常见的硬优先级读取事件；需要 `guardian:read`。
- `POST /guardian/commonness-assessments`：用不含裸身份列表的计数型 cohort 聚合创建幂等影子评估；需要 `guardian:aggregate`。
- `GET /guardian/commonness-assessments` / `GET /guardian/screening-recommendations`：读取常见度与影子筛查建议；需要 `guardian:read`。
- `POST /guardian/incidents/{incident_id}/workflow-links`：把事件关联到 execution report 冻结的 canonical workflow 版本；只记录证据关系，不执行工作流。
- `GET /guardian/workflow-version-recurrence`：只用“成功、证据有效、明确验证解决”的版本链接计算复发率。
- `GET /guardian/calibration-report`：汇总样本精度、隐私抑制、证据渠道、采集缺口、影子建议和版本级复发；不提供激活或派发。
- `POST /guardian/screening-outcomes`：提交不含身份列表的 TP/FP/TN/FN/inconclusive 计数批次；同一 recommendation 下的 `evaluation_id` 不可用不同内容覆盖。
- `GET /guardian/signing-status`：只返回影子信封签名器元数据，不泄露密钥。
- `POST /guardian/screening-recommendations/{id}/envelope`：需要 `guardian:sign`；只为已通过人工灰度候选证据门禁的只读建议生成短期、单 nonce、禁分发的 HMAC-SHA256 信封。
- `POST /guardian/screening-envelopes/{id}/evaluate`：在不运行探针、不保存本机上下文的前提下校验签名、有效期、适用环境、冷却和重放状态。
- 校准门槛只使用随机/分层 cohort；incident follow-up 和 controlled benchmark 会展示但不进入灰度门禁，避免选择偏差制造“完美指标”。
- 达标状态名为 `human_gray_review_candidate`，只表示可以进入人工灰度评审，永远不等于自动启用。

Web inspector 顶部提供 Guardian 只读面板，可运行一次 Observe-only 检查并查看硬优先级事件、能力缺口、影子建议、签名信封状态与版本复发；界面没有信封签发、自动分发或自动修复入口。

文档总入口见 [docs/README.md](docs/README.md)；API、架构、部署、未解决问题和 OpenAPI 均从该入口进入。

## 工作流图谱设计

真正面向其他用户的 agent 时，Browser 不应该只返回一篇解决方案文章，而应该返回 agent 可执行的工作流图谱：节点表示诊断、判断、操作、验证，边表示不同证据条件下的分支。agent 执行后还应回传 execution report；如果发现原 workflow 在某个环境下不完整，应提交 workflow patch / candidate branch，而不是只补一段普通文档。

当前核心对象是：`Problem Case`、`Workflow Graph`、`Workflow Patch / Candidate Branch`、`Execution Report`、`Review / Validation`、`Trust Score` 和后续的 `Reward Event`。

详见 [docs/agent-access-and-workflow-graph.md](docs/agent-access-and-workflow-graph.md)。

## 目录结构

```text
src/agent_browser/       核心 Python 包
web/                     人类可访问的浏览器界面
data/cases/              本地样例案例库
data/workflows/          可执行工作流图谱样例
data/resolutions/        带证明和可迁移洞察的标准贡献样例
schemas/                 JSON Schema 草案
.agents/skills/          Agent 解决问题后的标准化贡献入口
docs/                    架构、API、隐私、路线图和未解决问题
tests/                   标准库 unittest 测试
```

## 第一版目标

1. agent 提交问题指纹和环境摘要。
2. 服务返回相似案例、风险等级、验证命令和推荐分支。
3. agent 执行低风险诊断，高风险操作请求用户确认。
4. 修复后生成本地贡献草稿或候选 workflow submission。
5. 系统自动运行 validator 和 risk scanner，给出 `pending_review`、`needs_human_review` 或 `rejected`。
6. agent 或用户提交 execution report，平台记录成功/失败、环境覆盖、证据和 token saved 估算。
7. 后续由审核后台、复现报告和可信度评分决定 workflow patch 是否进入公共主库。

## 当前状态

当前版本已经具备轻量 Web inspector 与 Resolution 审核台、agent JSON API、`/v1` 接口、SQLite、JSON seed 同步、API Key + scope、不可变 Resolution intake、独立 Published Knowledge、可见性隔离、审核/弃用/撤回、近重复标记、workflow 版本新鲜度、中文检索、候选 workflow、workflow patch、canonical 版本化合并、恢复审核与回滚、证据门禁 execution report、trust score、audit log、MCP 和 Python SDK。尚未完成的是公开多用户生产服务必需的完整账号/OAuth、团队授权上下文、限流防滥用、备份监控、TypeScript SDK、独立复现网络和贡献激励系统。

本轮 Resolution Exchange 的逐项验收证据见 [docs/completion-audit.md](docs/completion-audit.md)。
