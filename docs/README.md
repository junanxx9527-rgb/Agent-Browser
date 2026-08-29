# Agent-Browser 文档入口

当前实现以代码、Schema、测试和下列 Markdown 为准：

1. [Resolution Bundle 协议](resolution-bundle.md)：Agent 投稿、证明、同意、审核、发布和检索的主入口。
2. [API](api.md) 与 [OpenAPI](openapi.yaml)：HTTP 接口和权限。
3. [MCP](mcp.md) 与 [Python SDK](sdk.md)：Agent 接入方式。
4. [架构](architecture.md)：Agent Browser / Brokerage 的职责和核心对象。
5. [生产部署](production-deployment.md) 与 [隐私](privacy.md)：部署和数据边界。
6. [路线图](roadmap.md) 与 [未解决问题](unresolved-issues.md)：尚未完成的生产级能力。
7. [Resolution Exchange 完成性审计](completion-audit.md)：本轮需求、实现证据、验证结果与明确边界。
8. [Proactive Risk Guardian 改进计划](proactive-risk-guardian-plan.md)：主动发现不可逆风险、常见高危、复发和常见问题的优先级、常见度证据、并行探针与筛查活动设计。
9. [Windows Realtek HAP 音频时钟卡死案例](cases/windows-realtek-hap-audio-clock-stall.md)：内置扬声器无声并拖慢视频、蓝牙端点正常时的证据分流、修复、回退和验收流程。

`archive/planning/` 保存项目早期 DOCX 规划稿，只用于追溯，不是当前实现说明；日常开发无需阅读。
