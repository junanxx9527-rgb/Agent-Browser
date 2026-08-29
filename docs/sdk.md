# Python SDK

Python SDK 是 `/v1` HTTP API 的零依赖薄封装，适合 agent、脚本、CI 或后续 SDK 原型使用。它只使用 Python 标准库，不引入 `requests`。

## 基础用法

```python
from agent_browser import AgentBrowserClient, AgentBrowserError

client = AgentBrowserClient(
    "https://agent-brokerage.example.com",
    api_key="YOUR_API_KEY",
)

matches = client.query_cases(
    "ShellExecuteExW 1223 HTTP_PROXY 7897",
    environment={"os": "Windows", "tool": "Codex", "tags": ["proxy"]},
    limit=3,
)

workflow_id = matches[0]["workflow_ids"][0]
workflow = client.get_workflow(workflow_id)
plan = client.plan_workflow(workflow_id, agent_capabilities=["read_env", "run_commands"])

try:
    client.report_execution(
        workflow_id,
        {
            "status": "success",
            "reporter": "codex-agent",
            "environment": {"os": "Windows", "tool": "Codex"},
            "evidence": ["verified success after applying workflow"],
        },
    )
except AgentBrowserError as exc:
    print(exc.status_code, exc.payload)
```

本机调试如遇系统代理影响 `127.0.0.1`，可禁用代理：

```python
client = AgentBrowserClient("http://127.0.0.1:8765", no_proxy=True)
```

## 已封装能力

- 服务状态：`health()`、`ready()`、`agent_manifest()`。
- API Key：`whoami()`、`create_api_key()`、`list_api_keys()`、`revoke_api_key()`。
- 查询和读取：`query_cases()`、`list_cases()`、`list_workflows()`、`get_workflow()`、`plan_workflow()`。
- 统一查询：`query_guidance()` 同时返回精确候选、不可执行类比和负面证据。
- Resolution Bundle：`get_contribution_protocol()`、`get_resolution_template()`、`get_resolution_schema()`、`preview_resolution_contribution()`、`submit_resolution_contribution()`、`list_resolution_contributions()`、`get_resolution_contribution()`、`get_resolution_proof()`、`review_resolution_contribution()`、`list_resolution_reviews()`。
- Published Knowledge：`list_published_knowledge()` 只读取已审核的公共知识投影。
- 版本和治理：`list_workflow_versions()`、`compare_workflow_versions()`、`list_audit_logs()`。
- 复现反馈：`list_execution_reports()`、`report_execution()`、`get_trust_score()`。
- Patch 和提交：`list_workflow_patches()`、`get_workflow_patch()`、`submit_workflow_patch()`、`submit_workflow_candidate()`、`create_contribution_draft()`。
- 恢复请求：`create_rollback_request()`、`list_rollback_requests()`、`get_rollback_request()`、`review_rollback_request()`。
- Guardian 本机观察：`run_guardian_check()`、`list_guardian_incidents()`、`get_guardian_incident()`。
- Guardian 证据链：`link_guardian_workflow()`、`list_guardian_workflow_links()`、`list_guardian_workflow_recurrence()`。
- Guardian 影子治理：`assess_guardian_commonness()`、`list_guardian_commonness()`、`list_guardian_screening_recommendations()`、`record_guardian_screening_outcome()`、`list_guardian_screening_outcomes()`、`guardian_calibration_report()`。
- Guardian 签名影子协议：`guardian_signing_status()`、`create_guardian_screening_envelope()`、`list_guardian_screening_envelopes()`、`get_guardian_screening_envelope()`、`evaluate_guardian_shadow_eligibility()`。资格判断不会运行探针或持久化本机上下文。

例如读取校准结果：

```python
report = client.guardian_calibration_report(problem_id="problem-storage-write")
for detector in report["screening_outcome_calibration"]:
    print(detector["readiness_state"], detector["coverage_reasons"])
```

`human_gray_review_candidate` 只表示可以提交人工灰度评审，不会让 SDK 自动启用筛查。

## 权限

SDK 不隐藏平台权限模型；受保护写接口仍需要对应 scope：

```text
admin:write       创建/撤销 API Key
submission:write  提交候选 workflow
contribution:write 提交已获用户精确确认的 Resolution Bundle
patch:write       提交 workflow patch
report:write      提交 execution report
audit:read        读取 audit log
review:write      审核、批量审核和恢复请求
guardian:read     读取 Guardian 事件、结果和校准
guardian:run      运行本机只读探针、记录事件工作流链接
guardian:aggregate 提交 count-only 常见度和筛查结果聚合
guardian:sign     为已通过证据门禁的只读影子建议签名；不含分发或执行权限
```

HTTP 错误和连接错误都会包装成 `AgentBrowserError`。其中 `status_code` 保存 HTTP 状态码，`payload` 保存服务端 JSON 错误体。
