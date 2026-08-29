# 项目协作记忆

## 沟通

- 本项目默认使用中文沟通。
- 不确定的实现细节先验证再下结论；改动后必须运行可用的测试或命令。

## 项目定位
- `Agent Browser` 偏向用户认知：给人类使用的轻量 workflow inspector，用来查看图谱、执行报告、可信度、候选提交和审核结果。
- `Agent Brokerage` 偏向系统能力：给 agent、CLI、SDK、MCP Server 使用的工作流交换与调度服务，是项目主入口。
- 项目主线是 Agent Workflow Exchange / Validation Network：解决 agent 使用过程中重复且可复现问题的工作流传输、补丁提交、复现验证、可信度增长和未来贡献激励。
- 当前初始化优先使用 Python 标准库，避免项目早期被依赖安装和框架选择卡住。
- Web 端不是重型浏览器主产品，而是治理/检查台；主入口应优先发展 API、CLI、MCP Server 和 SDK。

## 当前工程边界

- `src/agent_browser/`：核心模型、检索、脱敏、API 和 CLI。
- `data/cases/`：本地公开样例案例。
- `data/workflows/`：工作流图谱样例，节点代表诊断/判断/操作/验证，边代表条件分支。
- `schemas/`：案例、贡献草稿、workflow、workflow patch 和 execution report JSON Schema。
- `docs/`：架构、API、隐私和路线图。
- `tests/`：标准库 `unittest` 测试。
- `.agents/skills/contribute-resolution/`：Agent 解决或调查问题后必须优先读取的标准贡献 Skill；先生成本地 Resolution Bundle、验证和预览，用户确认精确 digest 后才提交。
- `data/resolutions/`：已发布 Resolution Bundle 样例，包含问题、适用环境、调查过程、Resolution Proof、证据索引、局限和不可自动执行的迁移洞察。

## 统一贡献协议

- 新贡献统一使用 Resolution Bundle 1.0，再按事实路由为 `execution_report`、`workflow_patch`、`new_workflow` 或 `diagnostic_insight`。
- 证明必须包含 before / intervention / after / verification runs / alternative hypotheses / limitations；多项干预一起发生时不得声称单项因果。
- `diagnostic_insight` 和查询返回的 analogy / negative evidence 永远 `auto_execute=false`，只能帮助调查。
- 默认先本地预览；公开或团队提交必须通过脱敏扫描，并由用户确认当前 preview digest。任何内容变更都要重新确认。

## 参考项目映射

- `junanxx9527-rgb/knowledge-platform` 的 `Module` / `ModuleEdge` / `SubmitRequest` / `IterationRequest` 思路可映射到本项目的 `WorkflowNode` / `WorkflowEdge` / `ContributionDraft` / `WorkflowVersion`。
- 后续实现图谱界面时，优先参考其 React Flow 的模块嵌套、连线、私有/公共图谱和审核流设计。

## 当前实现状态

- 本地查询、匹配、贡献草稿、脱敏、WorkflowGraph、SQLite、Web inspector、候选 submission、workflow patch、review agent report、patch 人工审核动作、Web patch 详情页、audit log 过滤面板、patch 批量审核入口、版本时间线、版本对比入口和 diff 可视化、merge preview、canonical workflow 版本化合并、workflow rollback API/CLI/Web 入口、恢复请求审核 API/CLI/Web 队列、基础语义冲突提示、validator、risk scanner、execution report、trust score、本地 review API/CLI、audit log、API Key + scope 已跑通。
- Resolution Bundle / Proof 1.0、四类贡献自动路由、精确 digest 同意、证明读回、Agent Skill、API/CLI/SDK/MCP 接入，以及 execution candidate / diagnostic analogy / negative evidence 三层查询已跑通；Web 会明确把类比标成不可自动执行。
- Resolution Bundle 现在是不可变 intake；只有审核产生的 Published Knowledge 才进入公共检索。已补 Resolution 审核历史、public/private/team/local 可见性、弃用/撤回、near-duplicate 标记和 workflow 版本新鲜度。
- execution report 投稿不会在审核前影响 trust；批准时必须匹配 canonical workflow 版本和真实 verify 节点。contested workflow 会被执行候选门禁排除。
- 新 workflow 的 Resolution 审核批准会创建/确认 Problem Case、写入 canonical workflow 和初始 workflow version；旧 submission/patch 审核入口也会同步 Resolution 状态。
- 远程 Agent 可通过 `/v1/contribution-protocol`、模板/Schema 端点或 MCP 工具直接发现贡献协议；中文查询已支持 CJK bigram/trigram。Web 已有 Resolution 隐私预览、证据链和生命周期审核入口。
- JSON seed 数据会按 ID 同步更新到 SQLite；但当数据库中的 workflow 版本高于 seed 文件版本时，旧 seed 不会覆盖已审核合并的 canonical workflow。修改 `data/cases` 或 `data/workflows` 后应跑测试确认数据库读路径读到新内容。
- 公开贡献仍必须默认本地草稿优先，上传前需要用户确认和脱敏预览。
- Proactive Risk Guardian 已跑通 Observe-only 纵向骨架：并行 Probe DAG、独立超时/失败隔离、Windows 无管理员 PDH 总写入指标、Observation/Incident、硬优先级和复发关联；G0/G2 已有 cohort/时间窗、主体和渠道去重、Wilson 比例区间、趋势/复发证据、五级状态、count-only aggregate Schema、影子持久化及 CLI/API/MCP。
- execution report 现在会冻结提交时的 canonical workflow version；Guardian 事件可以链接该报告，只有成功、evidence check 有效且在事件解决时明确验证的 remediation link 才进入版本级复发统计。Web 已有只读 Guardian 面板和影子校准报告，但仍未接入真实跨用户聚合，也没有筛查激活/分发或自动修复入口。
- Guardian 影子校准支持不可变的 count-only evaluation batch：TP/FP/TN/FN/inconclusive 总数必须守恒，禁止裸身份列表；同一 recommendation + evaluation_id 的不同内容必须拒绝，不能静默覆盖或重复计数。
- 灰度门禁只使用 random/stratified cohort，incident follow-up 与 controlled benchmark 因选择偏差只作补充证据。指标使用 precision/recall 下界和 FPR 上界，并按风险类配置；通过后只能标记 `human_gray_review_candidate`，不构成自动启用许可。
- G3 协议准备已加入短期 HMAC-SHA256 签名影子信封：轮换 keyring 只来自环境变量，密钥不入库/不出接口；信封固定禁分发、禁自动执行、禁系统修改，并用有效期、单 nonce、detector 版本、cohort 适用性和冷却做本机资格判断。
- 当前没有筛查分发、detector 执行或 nonce 消费入口；Web 只读展示签名状态。下一步必须先用真实影子数据完成人工灰度评审，再单独设计 nonce 原子消费、只读执行和阳性转 Incident。
- SQLite 旧库迁移必须先 `ensure_column` 再创建依赖新列的索引，并通过进程内初始化锁避免 Web 并发首屏请求竞争迁移；新增列或索引时要覆盖旧库升级路径，不能只测全新临时库。

## 下一步优先级

1. 用更多真实问题建立中英文检索评测集，验证 Resolution Bundle 可填写性、类比召回率、误召回率和版本新鲜度。
2. 增加独立复现/反证审核对象，把平台 evidence strength 从人工 reviewed 继续提升为可审计的 reproduction 状态。
3. Workflow Patch 更完整的多 Patch 合并策略与冲突自动分组。
4. 完整账号体系 / OAuth / 团队授权上下文，基于当前 API Key + scope 和可见性隔离继续演进。
5. 贡献积分 / reputation / platform credit，把奖励绑定到证明质量和独立复现，而不是提交数量。

## Proactive Risk Guardian 长期原则

- 主动发现队列使用不可跨越的硬优先级：不可逆风险 > 常见高危问题 > 反复复发问题 > 常见问题；常见度再高也不能把普通问题提升到可信不可逆风险之前。
- 复发只指已有验证证据并标记 resolved 后，相同问题指纹再次出现；同一未解决事件持续命中只增加 occurrence，不增加 recurrence。不可逆或高危问题复发时仍保留其更高风险层级。
- 探针遵守“一次采集、多路排查”：独立探针可以并行并分别超时，同一昂贵命令的结果应形成 Observation Snapshot 供所有相关规则复用，单个探针失败不能阻塞其他结果。
- 问题是否常见不能由 30%、10% 或任何单一固定比例决定。必须使用适用 cohort、活跃分母、去重主体、多渠道证据、样本量/比例置信下界、时间趋势、环境集中度、复发率和筛查阳性/阴性共同判断。
- 工作流调用只是常见度代理信号之一；同一用户重复调用不能重复计数，没调用平台也不能推断为没有问题。
- “判为常见”和“向其余用户发起筛查”是两个决策。筛查建议必须包含适用环境、探针/规则版本、证据摘要、强度、有效期、冷却、资源成本和隐私边界；本机先判断适用性，原始设备证据默认不上报。
- Guardian 默认 observe-only。发现可以自主，永久修改仍必须遵守 workflow 风险策略；不得因单一指标自动结束外部进程或删除未知文件。
- workflow 版本复发统计不能使用“推荐匹配”或普通关闭事件作分母；必须有版本冻结的成功 execution report、有效验证证据和明确的 verified resolution 关系。
- 正式设计入口为 `docs/proactive-risk-guardian-plan.md`；G0–G2 与 G3 签名/本机资格协议准备已完成，但仍没有分发或执行。下一轮先用真实影子数据做独立人工灰度评审，再设计 nonce 原子消费、只读执行和阳性转 Incident。

## 本机环境备注

- 项目的正式名称和文件夹路径是 `Agent-Browser` / `E:\codex-project\Agent-Browser`；历史误拼 `Agent-Brower` 仅作为关键词兼容别名，不得再用于可执行路径、MCP 配置或新文档入口。
- 当前环境已验证 `HTTP_PROXY` / `HTTPS_PROXY` 指向 `127.0.0.1:7897`，本地 HTTP smoke test 需要显式设置 `NO_PROXY=127.0.0.1,localhost` 或在 Python 中禁用代理，否则可能得到 502。
- `apply_patch` 可能受同一代理/沙箱问题影响触发 `ShellExecuteExW 1223`；遇到时先按全局已知环境问题验证代理和 `verge-mihomo`，必要时用受控脚本精确修改并读回验证。

## Windows Realtek HAP 音频时钟卡死案例

- 2026-08-12：若内置 Realtek 扬声器在浏览器、本地视频和音乐应用中共同无声并拖慢视频，而蓝牙耳机连接后声音和画面速度同时立即恢复，应先按“默认音频端点时钟/缓冲链路”排查，不要优先修改网络、浏览器或显卡。
- 已验证指纹包括：Realtek `HAP AcpAllocateBufferWithNotification` 返回 `0xC000009A`、`Audiosrv` AppHangB1/7031、活动驱动实例 `DCH_HAP=1` 与 `HAPACPI=1`，以及 WASAPI 共享模式中 48,000 Hz 的 48,000 帧缓冲约 2 秒才耗尽。
- 已验证单机修复是：先备份活动 Realtek 类实例，再把 `DCH_HAP` 与 `HAPACPI` 同时设为 `0`，完整重启 Windows；重启后同一缓冲约 1 秒耗尽，用户在断开蓝牙后确认内置声音、本地视频和在线视频恢复正常。
- 这是 OEM 系统配置变更，必须根据 PnP 设备关联解析实际类实例，禁止写死 `0001`；系统修改、重启和回退都要求用户确认。证据只证明“两项置零 + 完整重启”的组合在一个 Realtek 6.0.9882.1 环境有效，不能推广为所有 Realtek 设备的通用修复。
- 详细说明在 `docs/cases/windows-realtek-hap-audio-clock-stall.md`，静音时钟探针在 `scripts/windows/Test-WasapiSharedClock.ps1`，未获摘要指纹同意前的 Resolution Bundle 位于 `contributions/drafts/2026-08-12-windows-realtek-hap-audio-clock-stall.resolution.json`。





