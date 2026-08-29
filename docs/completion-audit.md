# Resolution Exchange 完成性审计

审计日期：2026-07-18  
审计范围：用户提出的“Agent 解决问题后，按标准模板保存问题、环境、过程、证明与证据；平台可审核、发布、查询、筛选，并在没有精确答案时提供不可自动执行的启发”。

## 结论

本轮目标在本地闭环 MVP 范围内已经完成。投稿事实、治理状态和可检索知识已经分离；没有经过审核的 Bundle 不会进入公共检索，也不会提升 workflow 可信度。剩余项目属于公开多用户生产化、独立复现网络和检索质量规模化，不应被误写成当前已经具备。

## 需求与证据

| 需求 | 当前机制 | 验收状态 |
|---|---|---|
| Agent 一读即懂的标准入口 | `/v1/contribution-protocol`、模板、两份 JSON Schema、CLI、SDK、MCP 和仓库 Skill | 通过 |
| 保存问题与机器状态 | `problem`、扩展后的 `environment`、适用/排除条件 | 通过 |
| 保存完整调查与解决过程 | observations、hypotheses、attempts、intervention、after、limitations | 通过 |
| 证明方案确实满足条件 | before/intervention/after、证据引用、验证运行、替代假设；强路线必须有成功验证 | 通过 |
| 不把自报证明等级当真值 | `completeness_score` 只表示结构完整度；证据强度由审核与复现产生 | 通过 |
| 投稿前隐私和精确同意 | 敏感字段名/值扫描、完整上传摘要、精确 digest、内容改变后重新确认 | 通过 |
| 投稿不等于公开 | 不可变 `resolution_contributions` intake 与独立 `published_knowledge` 投影 | 通过 |
| 人工治理与生命周期 | approve local/private/team/public、request changes、reject、deprecate、retract、审核历史和 audit log | 通过 |
| 防止伪报告污染可信度 | 当前 canonical workflow 版本、真实节点、验证节点和证据四重门禁；提交阶段不涨分 | 通过 |
| 新 workflow / patch 进入正式图谱 | 审核后建立或更新 canonical workflow、单调版本、merge preview、恢复请求与 rollback | 通过 |
| 精确查询与环境筛选 | 问题指纹、错误码、环境维度、可信状态、新鲜度和可解释排序 | 通过 |
| 没有精确答案时仍有启发 | diagnostic analogy、negative evidence 与排除原因；固定 `auto_execute=false` | 通过 |
| 中文问题可检索 | CJK bigram/trigram 与端到端中文类比召回测试 | 通过 |
| 人与 Agent 都能使用 | Web 治理台、HTTP API、CLI、Python SDK、MCP | 通过 |

## 最终验证

- `python -m unittest discover -s tests`：68 项测试通过。
- `python -m compileall -q src tests`：通过。
- `node --check web/app.js`：通过。
- 空 SQLite 初始化：核心投稿、审核、Published Knowledge、workflow 版本和 execution report 表均建立，公开 seed 可读。
- CLI：协议可读、模板可生成，审核与 Published Knowledge 命令可发现。
- OpenAPI：40 条路径、45 个操作的路径/方法唯一性、外部 Schema 引用及 Markdown 本地链接检查通过。项目保持标准库优先，因此当前没有引入第三方 OpenAPI 全规范校验器。
- 攻击回归覆盖：占位证明、敏感 key、未审核公开、private 越权、伪节点成功报告、contested 自动执行、重复并发路由及旧 workflow 版本新鲜度。

## 明确保留的生产化工作

这些项目不会阻断本地闭环，但公开运营前仍需完成：

1. 独立复现与反证审核对象、贡献者 reputation、与证据质量绑定的 reward/credit。
2. OAuth、完整账号体系、团队成员授权上下文、限流与滥用防护。
3. PostgreSQL、跨进程事务/outbox、备份、监控和灾难恢复演练。
4. 更大的中英文真实问题评测集、混合/向量召回和量化检索指标。
5. 多 Patch 冲突自动分组、合并顺序和更完整的可解释 merge policy。

这些边界也同步记录在 `AGENTS.md`、`roadmap.md` 和 `unresolved-issues.md`，后续迭代应以真实复现数据优先，而不是继续堆叠字段。
