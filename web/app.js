const state = {
  matches: [],
  guidance: null,
  selectedWorkflowId: null,
  selectedWorkflow: null,
  plan: null,
  trustScore: null,
  executionReports: [],
  workflowPatches: [],
  workflowVersions: [],
  versionComparison: null,
  rollbackRequests: [],
  selectedPatchId: null,
  selectedPatch: null,
  selectedPatchIds: new Set(),
  patchAuditLogs: [],
  auditLogs: [],
  apiKeys: [],
  createdApiKey: null,
  agentKeyStatus: null,
  manifest: null,
  submissions: [],
  resolutionContributions: [],
  selectedResolution: null,
  resolutionReviews: [],
  guardian: {
    incidents: [],
    assessments: [],
    screening: [],
    screeningEnvelopes: [],
    signingStatus: null,
    calibration: null,
    lastCheck: null,
    error: null,
  },
  mode: "human",
  language: "zh",
};

const qs = (selector) => document.querySelector(selector);
const UI_TRANSLATIONS = {
  zh: {
    appTitle: "Agent 工作流交换台",
    modeHuman: "人类",
    modeAgent: "智能体",
    checking: "检查中",
    queryTitle: "查询",
    problemText: "问题文本",
    osLabel: "操作系统",
    toolLabel: "工具",
    tagsLabel: "标签",
    queryWorkflow: "查询工作流",
    matchingCases: "匹配案例",
    queryGuidance: "诊断启发",
    proofDetail: "证明详情",
    selectProof: "选择一条启发以读取证据链",
    referenceOnly: "仅供调查参考",
    noAutoExecute: "类比与负面证据绝不自动执行",
    noExecutableCandidate: "没有通过环境与相似度门槛的可执行候选；请先使用诊断启发继续调查。",
    workflowGraph: "工作流图谱",
    waitingQuery: "等待查询结果",
    refresh: "刷新",
    executionPlan: "执行计划",
    planButton: "规划",
    capReadEnv: "读取环境",
    capRunCommands: "运行命令",
    capWriteFiles: "写入文件",
    trustScore: "可信度",
    recordSuccess: "记录成功",
    refreshReports: "刷新报告",
    versionTimeline: "版本时间线",
    rollbackRequests: "恢复请求",
    patchReview: "补丁审核",
    submitSamplePatch: "提交样例补丁",
    refreshPatches: "刷新补丁",
    batchApprove: "批量通过",
    batchReject: "批量驳回",
    candidateSubmissions: "候选提交",
    submitCandidate: "提交候选",
    refreshQueue: "刷新队列",
    auditLogs: "审计记录",
    typeLabel: "类型",
    workflowValue: "工作流",
    workflowPatchValue: "工作流补丁",
    submissionValue: "候选提交",
    resolutionValue: "Resolution 投稿",
    resolutionReview: "Resolution 审核",
    refreshResolutions: "刷新 Resolution",
    contributionProtocol: "贡献协议",
    noResolutions: "暂无 Resolution 投稿",
    immutableIntake: "不可变投稿信封",
    publishPublic: "公开发布",
    publishPrivate: "私有发布",
    publishTeam: "团队发布",
    publishLocal: "仅本机发布",
    requestChanges: "要求修改",
    deprecate: "弃用",
    retract: "撤回",
    privacyPreview: "隐私与上传预览",
    proofChain: "证明与证据链",
    reviewHistory: "审核历史",
    targetId: "目标 ID",
    agentManifest: "Agent 清单",
    noMatchingCase: "没有匹配案例",
    noMatchingCaseMeta: "当前样例库可能还没有这个问题族。",
    matchScore: "匹配分数",
    confirm: "需确认",
    waitingPlan: "等待计划",
    autoRunnable: "可自动执行",
    needsConfirmation: "需要确认",
    blocked: "已阻止",
    notes: "说明",
    noWorkflowSelected: "未选择工作流",
    noWorkflowPatchesSelected: "未选择工作流补丁",
    noReports: "暂无报告",
    emptyReports: "报告列表为空",
    unknownEnv: "未知环境",
    anonymous: "匿名",
    saved: "节省",
    recordedFromInspector: "从工作流检查台记录",
    rollbackRequestedReason: "从版本时间线请求恢复",
    reviewedFromInspector: "从检查台审核",
    noRollbackRequests: "暂无恢复请求",
    emptyRollbackQueue: "恢复请求队列为空",
    targetVersion: "目标版本",
    approveRollback: "批准恢复",
    reject: "驳回",
    noVersionHistory: "暂无历史版本",
    emptyVersionTimeline: "版本时间线为空",
    compareCurrent: "对比当前",
    requestRollback: "请求恢复",
    noPatches: "暂无补丁",
    emptyPatchQueue: "补丁队列为空",
    semanticError: "语义错误",
    semanticWarning: "语义警告",
    semanticOk: "语义正常",
    mergeValid: "合并有效",
    riskLabel: "风险",
    details: "详情",
    approve: "通过",
    nodes: "节点",
    edges: "边",
    changed: "已变更",
    nodesAdded: "新增节点",
    nodesRemoved: "删除节点",
    edgesAdded: "新增边",
    edgesRemoved: "删除边",
    nodeAdded: "节点新增",
    nodeRemoved: "节点删除",
    nodeChanged: "节点变更",
    edgeAdded: "边新增",
    edgeRemoved: "边删除",
    edgeChanged: "边变更",
    versionCompare: "版本对比",
    noStructuralDiff: "无结构差异",
    newNodes: "新增节点",
    updatedNodes: "更新节点",
    removedNodes: "删除节点",
    newEdges: "新增边",
    updatedEdges: "更新边",
    removedEdges: "删除边",
    noPatchSelected: "未选择补丁",
    applied: "已应用",
    notApplied: "未应用",
    patchDiff: "补丁差异",
    mergePreview: "合并预览",
    canonicalVersion: "Canonical 版本",
    noCandidates: "暂无候选",
    emptyQueue: "候选队列为空",
    error: "错误",
    system: "系统",
    none: "无",
    agentAccess: "Agent 接入",
    adminApiKey: "管理员 API Key",
    keyName: "Key 名称",
    keyOwner: "Owner",
    createKey: "创建 Key",
    refreshKeys: "刷新 Key",
    secretShownOnce: "密钥只显示一次",
    agentApiKey: "Agent API Key",
    testAgentKey: "测试 Key",
    keyValid: "Key 可用",
    keyInvalid: "Key 不可用",
    agentApiKeyRequired: "请先填写 Agent API Key",
    noApiKeys: "暂无 API Key",
    emptyApiKeys: "当前列表为空或需要管理员 Key",
    revoked: "已撤销",
    revoke: "撤销",
    mcpConfig: "MCP 配置",
    guardianTitle: "Guardian 主动风险守护",
    guardianPosture: "只读观察 · 影子推荐 · 不自动修复",
    runGuardianCheck: "运行只读检查",
    refreshGuardian: "刷新守护视图",
    guardianNoIncidents: "暂无风险事件",
    guardianIncidents: "风险事件",
    guardianCalibration: "影子校准",
    guardianRecommendations: "筛查建议",
    guardianCommonnessWhy: "常见度依据",
    guardianOutcomeCalibration: "筛查结果校准",
    guardianNoOutcomeCalibration: "暂无真/假阳性校准数据",
    guardianEnvelopeProtocol: "签名影子信封",
    guardianNoEnvelopes: "暂无签名信封",
    guardianSigningReady: "签名器已配置",
    guardianSigningUnavailable: "签名器未配置",
    guardianNoActivation: "仅供本机资格判断，不授予分发、自动执行或系统修改权限",
    guardianGrayCandidate: "可进入人工灰度评审，不代表启用许可",
    guardianNotGrayReady: "尚未达到人工灰度评审门槛",
    guardianGaps: "采集能力缺口",
    guardianRecurrence: "版本级复发",
    guardianObserveOnly: "只读观察",
    guardianErrorHint: "请确认服务可用，并填写具有 Guardian 权限的 API Key 后重试。"
  },
  en: {
    appTitle: "Agent Workflow Exchange",
    modeHuman: "Human",
    modeAgent: "Agent",
    checking: "checking",
    queryTitle: "Query",
    problemText: "Problem text",
    osLabel: "OS",
    toolLabel: "Tool",
    tagsLabel: "Tags",
    queryWorkflow: "Query workflow",
    matchingCases: "Matching cases",
    queryGuidance: "Diagnostic guidance",
    proofDetail: "Proof detail",
    selectProof: "Select an insight to read its evidence chain",
    referenceOnly: "Investigation reference only",
    noAutoExecute: "Analogies and negative evidence never auto-execute",
    noExecutableCandidate: "No execution candidate passed the environment and similarity gates. Continue with diagnostic guidance.",
    workflowGraph: "Workflow graph",
    waitingQuery: "Waiting for query results",
    refresh: "Refresh",
    executionPlan: "Execution plan",
    planButton: "Plan",
    capReadEnv: "read_env",
    capRunCommands: "run_commands",
    capWriteFiles: "write_files",
    trustScore: "Trust score",
    recordSuccess: "Record success",
    refreshReports: "Refresh reports",
    versionTimeline: "Version timeline",
    rollbackRequests: "Rollback requests",
    patchReview: "Patch review",
    submitSamplePatch: "Submit sample patch",
    refreshPatches: "Refresh patches",
    batchApprove: "Batch approve",
    batchReject: "Batch reject",
    candidateSubmissions: "Candidate submissions",
    submitCandidate: "Submit candidate",
    refreshQueue: "Refresh queue",
    auditLogs: "Audit logs",
    typeLabel: "Type",
    workflowValue: "workflow",
    workflowPatchValue: "workflow_patch",
    submissionValue: "submission",
    resolutionValue: "resolution contribution",
    resolutionReview: "Resolution review",
    refreshResolutions: "Refresh resolutions",
    contributionProtocol: "Contribution protocol",
    noResolutions: "No Resolution contributions",
    immutableIntake: "Immutable intake envelope",
    publishPublic: "Publish public",
    publishPrivate: "Publish private",
    publishTeam: "Publish to team",
    publishLocal: "Publish locally",
    requestChanges: "Request changes",
    deprecate: "Deprecate",
    retract: "Retract",
    privacyPreview: "Privacy and upload preview",
    proofChain: "Proof and evidence chain",
    reviewHistory: "Review history",
    targetId: "Target ID",
    agentManifest: "Agent Manifest",
    noMatchingCase: "No matching case",
    noMatchingCaseMeta: "The current sample library may not contain this problem family yet.",
    matchScore: "score",
    confirm: "confirm",
    waitingPlan: "Waiting for plan",
    autoRunnable: "Auto runnable",
    needsConfirmation: "Needs confirmation",
    blocked: "Blocked",
    notes: "Notes",
    noWorkflowSelected: "No workflow selected",
    noWorkflowPatchesSelected: "No workflow patches selected",
    noReports: "No reports",
    emptyReports: "empty reports",
    unknownEnv: "unknown env",
    anonymous: "anonymous",
    saved: "saved",
    recordedFromInspector: "Recorded from the workflow inspector",
    rollbackRequestedReason: "Requested from version timeline",
    reviewedFromInspector: "Reviewed from inspector",
    noRollbackRequests: "No rollback requests",
    emptyRollbackQueue: "empty rollback request queue",
    targetVersion: "target",
    approveRollback: "Approve rollback",
    reject: "Reject",
    noVersionHistory: "No version history",
    emptyVersionTimeline: "empty version timeline",
    compareCurrent: "Compare current",
    requestRollback: "Request rollback",
    noPatches: "No patches",
    emptyPatchQueue: "empty patch queue",
    semanticError: "semantic error",
    semanticWarning: "semantic warning",
    semanticOk: "semantic ok",
    mergeValid: "merge valid",
    riskLabel: "risk",
    details: "Details",
    approve: "Approve",
    nodes: "nodes",
    edges: "edges",
    changed: "changed",
    nodesAdded: "nodes added",
    nodesRemoved: "nodes removed",
    edgesAdded: "edges added",
    edgesRemoved: "edges removed",
    nodeAdded: "node added",
    nodeRemoved: "node removed",
    nodeChanged: "node changed",
    edgeAdded: "edge added",
    edgeRemoved: "edge removed",
    edgeChanged: "edge changed",
    versionCompare: "version compare",
    noStructuralDiff: "no structural diff",
    newNodes: "new nodes",
    updatedNodes: "updated nodes",
    removedNodes: "removed nodes",
    newEdges: "new edges",
    updatedEdges: "updated edges",
    removedEdges: "removed edges",
    noPatchSelected: "No patch selected",
    applied: "applied",
    notApplied: "not applied",
    patchDiff: "Patch Diff",
    mergePreview: "merge preview",
    canonicalVersion: "canonical version",
    noCandidates: "No candidates",
    emptyQueue: "empty queue",
    error: "Error",
    system: "system",
    none: "none",
    agentAccess: "Agent access",
    adminApiKey: "Admin API Key",
    keyName: "Key name",
    keyOwner: "Owner",
    createKey: "Create key",
    refreshKeys: "Refresh keys",
    secretShownOnce: "Secret shown once",
    agentApiKey: "Agent API Key",
    testAgentKey: "Test key",
    keyValid: "Key is valid",
    keyInvalid: "Key is invalid",
    agentApiKeyRequired: "Enter an Agent API Key first",
    noApiKeys: "No API keys",
    emptyApiKeys: "The list is empty or needs an admin key",
    revoked: "revoked",
    revoke: "Revoke",
    mcpConfig: "MCP config",
    guardianTitle: "Guardian proactive risk protection",
    guardianPosture: "Read-only observation · shadow recommendations · no automatic repair",
    runGuardianCheck: "Run read-only check",
    refreshGuardian: "Refresh Guardian",
    guardianNoIncidents: "No risk incidents",
    guardianIncidents: "Risk incidents",
    guardianCalibration: "Shadow calibration",
    guardianRecommendations: "Screening recommendations",
    guardianCommonnessWhy: "Commonness evidence",
    guardianOutcomeCalibration: "Screening outcome calibration",
    guardianNoOutcomeCalibration: "No labeled screening outcome data",
    guardianEnvelopeProtocol: "Signed shadow envelopes",
    guardianNoEnvelopes: "No signed envelopes",
    guardianSigningReady: "Signer configured",
    guardianSigningUnavailable: "Signer not configured",
    guardianNoActivation: "Local eligibility only; grants no dispatch, automatic execution, or system change",
    guardianGrayCandidate: "Eligible for human gray review; this is not activation approval",
    guardianNotGrayReady: "Not yet eligible for human gray review",
    guardianGaps: "Collection capability gaps",
    guardianRecurrence: "Version recurrence",
    guardianObserveOnly: "Observe only",
    guardianErrorHint: "Confirm the service is available and retry with an API key that has Guardian scopes."
  }
};

function t(key) {
  return UI_TRANSLATIONS[state.language]?.[key] || UI_TRANSLATIONS.zh[key] || key;
}
const TEXT_TRANSLATIONS = {
  "Codex Windows sandbox helper fails with ShellExecuteExW 1223 when proxy points to 127.0.0.1:7897": "当代理指向 127.0.0.1:7897 时，Codex Windows 沙箱 helper 因 ShellExecuteExW 1223 失败",
  "Diagnose and fix Codex sandbox helper failure caused by local proxy env": "诊断并修复由本地代理环境变量引发的 Codex sandbox helper 失败",
  "Fix ShellExecuteExW 1223 sandbox helper failure": "修复 ShellExecuteExW 1223 沙箱 helper 失败",
  "Determine whether the failure is caused by proxy environment variables being inherited by the sandbox helper backend.": "判断失败是否由代理环境变量被沙箱 helper 后端继承导致。",
  "Read HTTP proxy environment variables": "读取 HTTP 代理环境变量",
  "Check whether HTTP_PROXY or HTTPS_PROXY points to the local proxy port.": "检查 HTTP_PROXY 或 HTTPS_PROXY 是否指向本地代理端口。",
  "Proxy points to 127.0.0.1:7897?": "代理是否指向 127.0.0.1:7897？",
  "Choose the proxy-related branch only when the known local proxy signature is present.": "仅在出现已知本地代理特征时进入代理相关分支。",
  "Check whether 7897 is owned by Clash Verge / verge-mihomo": "检查 7897 是否由 Clash Verge / verge-mihomo 占用",
  "Confirm the proxy process that owns or relates to the local proxy port.": "确认拥有或关联本地代理端口的代理进程。",
  "Exclude proxy variables from the affected backend": "从受影响后端排除代理变量",
  "Prevent the sandbox helper backend from inheriting HTTP_PROXY and HTTPS_PROXY.": "防止沙箱 helper 后端继承 HTTP_PROXY 和 HTTPS_PROXY。",
  "Re-run the previously failing helper operation": "重新运行此前失败的 helper 操作",
  "Verify that ShellExecuteExW 1223 no longer occurs.": "验证 ShellExecuteExW 1223 不再出现。",
  "Route to non-proxy ShellExecuteExW 1223 branches": "转入非代理原因的 ShellExecuteExW 1223 分支",
  "The known 7897 proxy signature is absent; collect more evidence before changing configuration.": "未出现已知 7897 代理特征；在更改配置前继续收集证据。",
  "start diagnostics": "开始诊断",
  "inspect output": "检查输出",
  "7897 proxy found": "发现 7897 代理",
  "7897 proxy absent": "未发现 7897 代理",
  "proxy ownership confirmed": "已确认代理进程归属",
  "after user-approved config change": "用户批准配置更改后",
  "Add setup_marker proxy_ports verification for Windows Codex proxy failures.": "为 Windows Codex 代理故障补充 setup_marker proxy_ports 验证。",
  "Add setup marker verification": "补充 setup marker 验证",
  "Verify setup marker keeps proxy_ports empty": "验证 setup marker 保持 proxy_ports 为空",
  "Confirm the backend no longer records inherited proxy ports after the fix.": "确认修复后后端不再记录继承来的代理端口。",
  "Capture setup_marker proxy fields": "采集 setup_marker 代理字段",
  "Review local paths before sharing setup_marker snippets.": "共享 setup_marker 片段前先检查本地路径。",
  "setup_marker proxy_ports is empty": "setup_marker 的 proxy_ports 为空",
  "proxy_ports is []": "proxy_ports 为 []",
  "verify proxy_ports": "验证 proxy_ports"
};

const VALUE_TRANSLATIONS = {
  online: "在线",
  offline: "离线",
  task: "任务",
  diagnose: "诊断",
  decision: "判断",
  action: "操作",
  verify: "验证",
  note: "备注",
  rollback: "回滚",
  read_only: "只读",
  local_config: "本地配置",
  configuration_change: "配置变更",
  system_config: "系统配置",
  destructive: "破坏性操作",
  remote_execution: "远程执行",
  unknown: "未知",
  structured: "已结构化",
  observed: "已观测",
  validated: "已验证",
  trusted: "可信",
  contested: "有争议",
  success: "成功",
  failure: "失败",
  partial: "部分完成",
  blocked: "已阻止",
  pending_review: "待审核",
  needs_human_review: "需人工审核",
  needs_changes: "需修改",
  approved: "已批准",
  approved_public: "已公开批准",
  approved_private: "已私有批准",
  rejected: "已驳回",
  human_review_required: "需要人工审核",
  safe: "安全",
  review_required: "需要审核",
  valid: "有效",
  invalid: "无效",
  high: "高",
  medium: "中",
  low: "低",
  insufficient: "不足",
  verification_failed: "验证失败",
  blocked_by_policy: "策略阻止",
  partial_completion: "部分完成",
  permission_or_user_blocked: "权限或用户阻止",
  environment_mismatch: "环境不匹配",
  command_error: "命令错误",
  unknown_failure: "未知失败",
  clear: "无异常",
  current: "当前",
  workflow_patch: "工作流补丁",
  workflow: "工作流",
  submission: "候选提交",
  workflow_rollback_request: "恢复请求",
  always: "总是",
  evidence_contains: "证据包含",
  added: "新增",
  updated: "更新",
  removed: "删除",
  structure: "结构",
  semantic: "语义",
  risk: "风险",
  evidence: "证据",
  irreversible: "不可逆",
  common_high_risk: "常见高危",
  recurring: "复发",
  common: "常见",
  emerging: "上升中",
  widespread: "广泛",
  insufficient_data: "证据不足",
  not_ready: "未达门槛",
  human_gray_review_candidate: "可人工灰度评审",
  urgent: "紧急",
  scheduled: "计划执行",
  opportunistic: "机会执行",
  watch: "观察",
  representative_evaluated_count_below_minimum: "代表性已评估样本不足",
  representative_window_count_below_minimum: "代表性时间窗不足",
  independent_source_type_count_below_minimum: "独立证据来源不足",
  no_representative_predicted_positive_cases: "缺少代表性预测阳性样本",
  no_representative_confirmed_positive_cases: "缺少代表性确认阳性样本",
  no_representative_confirmed_negative_cases: "缺少代表性确认阴性样本",
  precision_lower_bound_below_policy: "精确率置信下界未达门槛",
  recall_lower_bound_below_policy: "召回率置信下界未达门槛",
  false_positive_rate_upper_bound_above_policy: "误报率置信上界超过门槛",
  inconclusive_ratio_above_policy: "无法判定比例超过门槛"
};

function bi(zh, en) {
  return state.language === "en" ? en : zh;
}

function splitStoredBilingual(text) {
  const marker = " / ";
  const index = text.indexOf(marker);
  if (index <= 0) return null;
  const zh = text.slice(0, index);
  if (!/[\u4e00-\u9fff]/.test(zh)) return null;
  return { zh, en: text.slice(index + marker.length) };
}

function translateText(value) {
  const text = String(value ?? "");
  const stored = splitStoredBilingual(text);
  if (stored) return bi(stored.zh, stored.en);
  if (state.language === "zh") return TEXT_TRANSLATIONS[text] || text;
  return text;
}

function translateValue(value) {
  const text = String(value ?? "");
  const stored = splitStoredBilingual(text);
  if (stored) return bi(stored.zh, stored.en);
  const zh = VALUE_TRANSLATIONS[text];
  return zh ? bi(zh, text) : text;
}

function displayActor(value) {
  return value ? String(value) : t("system");
}

function displayNone() {
  return t("none");
}

function countLabel(count, zh, en) {
  return `${Number(count || 0)} ${bi(zh, en)}`;
}

async function api(path, options = {}) {
  const res = await fetch(path, {
    ...options,
    headers: {
      "Content-Type": "application/json; charset=utf-8",
      ...(options.headers || {}),
    },
  });
  if (!res.ok) {
    const text = await res.text();
    throw new Error(`${res.status} ${text}`);
  }
  return res.json();
}

function adminAuthHeaders() {
  const key = qs("#adminApiKey")?.value.trim();
  return key ? { Authorization: `Bearer ${key}` } : {};
}

async function adminApi(path, options = {}) {
  return api(path, {
    ...options,
    headers: {
      ...adminAuthHeaders(),
      ...(options.headers || {}),
    },
  });
}

async function loadGuardianPanel() {
  const [incidents, assessments, screening, calibration, signing, envelopes] = await Promise.all([
    adminApi("/guardian/incidents?limit=20"),
    adminApi("/guardian/commonness-assessments?limit=20"),
    adminApi("/guardian/screening-recommendations?status=shadow&limit=20"),
    adminApi("/guardian/calibration-report"),
    adminApi("/guardian/signing-status"),
    adminApi("/guardian/screening-envelopes?limit=20"),
  ]);
  state.guardian.incidents = incidents.guardian_incidents || [];
  state.guardian.assessments = assessments.commonness_assessments || [];
  state.guardian.screening = screening.screening_recommendations || [];
  state.guardian.calibration = calibration.calibration_report || null;
  state.guardian.signingStatus = signing.signing_status || null;
  state.guardian.screeningEnvelopes = envelopes.screening_envelopes || [];
  state.guardian.error = null;
  renderGuardianPanel();
}

async function runGuardianReadOnlyCheck() {
  const result = await adminApi("/guardian/check", {
    method: "POST",
    body: JSON.stringify({}),
  });
  state.guardian.lastCheck = result;
  await loadGuardianPanel();
}

function guardianEmpty(label) {
  return `<div class="guardian-empty">${escapeHtml(label)}</div>`;
}

function renderGuardianPanel() {
  const root = qs("#guardianPanel");
  if (!root) return;
  const guardian = state.guardian;
  if (guardian.error) {
    root.innerHTML = `<div class="guardian-error"><strong>${t("error")}</strong><br>${escapeHtml(guardian.error)}<br>${t("guardianErrorHint")}</div>`;
    return;
  }
  const calibration = guardian.calibration || {};
  const assessment = calibration.assessment_summary || {};
  const screeningSummary = calibration.screening_summary || {};
  const probeResults = guardian.lastCheck?.observation?.probe_results || [];
  const incidents = guardian.incidents.slice(0, 5).map((item) => `
    <article class="guardian-incident" data-risk="${escapeHtml(item.risk_class)}">
      <div class="guardian-row-head">
        <strong>${escapeHtml(item.title)}</strong>
        <span>${escapeHtml(translateValue(item.risk_class))}</span>
      </div>
      <div class="guardian-meta">${escapeHtml(translateValue(item.severity))} · ${escapeHtml(translateValue(item.status))} · ${Math.round(Number(item.confidence || 0) * 100)}%</div>
      <div class="guardian-meta">${escapeHtml(item.summary)}</div>
    </article>
  `).join("");
  const recommendations = guardian.screening.slice(0, 4).map((item) => {
    const recommendation = item.recommendation || {};
    return `<div class="guardian-line">
      <strong>${escapeHtml(item.problem_id)}</strong>
      <span>${escapeHtml(translateValue(item.risk_class))} · ${escapeHtml(translateValue(item.intensity))} · ${recommendation.recommended ? "shadow ✓" : "watch"}</span>
    </div>`;
  }).join("");
  const outcomeCalibration = (calibration.screening_outcome_calibration || []).slice(0, 4).map((item) => {
    const metrics = item.metrics || {};
    const precision = metrics.precision?.lower_bound;
    const recall = metrics.recall?.lower_bound;
    const falsePositive = metrics.false_positive_rate?.upper_bound;
    const reasons = [...(item.coverage_reasons || []), ...(item.performance_reasons || [])];
    const percent = (value) => value == null ? "?" : `${(Number(value) * 100).toFixed(1)}%`;
    return `<article class="guardian-readiness" data-state="${escapeHtml(item.readiness_state)}">
      <div class="guardian-row-head">
        <strong>${escapeHtml(item.detector_id)} · ${escapeHtml(item.detector_version)}</strong>
        <span>${escapeHtml(translateValue(item.readiness_state))}</span>
      </div>
      <div class="guardian-meta">${escapeHtml(item.problem_id)} · ${escapeHtml(item.cohort_id)} · ${escapeHtml(translateValue(item.risk_class))}</div>
      <div class="guardian-metric-strip">
        <span>n ${Number(item.representative_evaluated_count || 0)}</span>
        <span>${bi("精确率下界", "precision LB")} ${percent(precision)}</span>
        <span>${bi("召回率下界", "recall LB")} ${percent(recall)}</span>
        <span>${bi("误报率上界", "FPR UB")} ${percent(falsePositive)}</span>
      </div>
      <div class="guardian-meta">${Number(item.representative_window_count || 0)} ${bi("时间窗", "windows")} · ${Number(item.independent_source_type_count || 0)} ${bi("来源", "sources")}</div>
      <div class="guardian-readiness-note">${item.eligible_for_human_gray_review ? t("guardianGrayCandidate") : t("guardianNotGrayReady")}</div>
      ${reasons.length ? `<div class="guardian-meta">${escapeHtml(reasons.map(translateValue).join("；"))}</div>` : ""}
    </article>`;
  }).join("");
  const commonnessEvidence = guardian.assessments.slice(0, 4).map((item) => {
    const detail = item.assessment || {};
    const lower = (Number(detail.prevalence_lower_bound || 0) * 100).toFixed(1);
    const upper = (Number(detail.prevalence_upper_bound || 0) * 100).toFixed(1);
    const reasons = (detail.reasons || []).join(", ") || displayNone();
    return `<div class="guardian-line guardian-evidence-line">
      <strong>${escapeHtml(item.problem_id)} · ${escapeHtml(translateValue(item.state))}</strong>
      <span>${lower}%–${upper}%<br>${escapeHtml(reasons)}</span>
    </div>`;
  }).join("");
  const gaps = Object.entries(calibration.capability_gap_counts || {})
    .sort((left, right) => Number(right[1]) - Number(left[1]))
    .slice(0, 5)
    .map(([name, count]) => `<span class="guardian-chip">${escapeHtml(name)} · ${Number(count)}</span>`)
    .join("");
  const recurrence = (calibration.workflow_version_recurrence || []).slice(0, 4).map((item) => `
    <div class="guardian-line">
      <strong>${escapeHtml(item.workflow_id)} · v${Number(item.workflow_version)}</strong>
      <span>${Number(item.recurring_episode_count)}/${Number(item.resolved_episode_count)} · ${(Number(item.recurrence_ratio || 0) * 100).toFixed(1)}%</span>
    </div>
  `).join("");
  const probes = probeResults.map((item) => `
    <span class="guardian-chip" data-status="${escapeHtml(item.status)}">${escapeHtml(item.probe_id)} · ${escapeHtml(item.status)}</span>
  `).join("");
  const signingStatus = guardian.signingStatus || {};
  const signingLabel = signingStatus.configured ? t("guardianSigningReady") : t("guardianSigningUnavailable");
  const signedEnvelopes = guardian.screeningEnvelopes.slice(0, 4).map((item) => {
    const envelope = item.envelope || {};
    const authorization = envelope.authorization || {};
    const locked = authorization.dispatch === false
      && authorization.automatic_execution === false
      && authorization.system_changes === false;
    return `<article class="guardian-readiness" data-state="${locked ? "human_gray_review_candidate" : "not_ready"}">
      <div class="guardian-row-head">
        <strong>${escapeHtml(item.recommendation_id)} · ${escapeHtml(item.key_id)}</strong>
        <span>${escapeHtml(item.status)} · ${escapeHtml(item.algorithm)}</span>
      </div>
      <div class="guardian-meta">${escapeHtml(item.id)} · ${escapeHtml(item.expires_at)}</div>
      <div class="guardian-readiness-note">${escapeHtml(t("guardianNoActivation"))}</div>
    </article>`;
  }).join("");
  const envelopeProtocol = `
    <div class="guardian-chip-row">
      <span class="guardian-chip" data-status="${signingStatus.configured ? "ok" : "failed"}">${escapeHtml(signingLabel)} · ${escapeHtml(signingStatus.algorithm || "HMAC-SHA256")}</span>
      ${signingStatus.active_key_id ? `<span class="guardian-chip">${escapeHtml(signingStatus.active_key_id)}</span>` : ""}
    </div>
    <div class="guardian-meta">${escapeHtml(t("guardianNoActivation"))}</div>
    ${signedEnvelopes || guardianEmpty(t("guardianNoEnvelopes"))}`;
  root.innerHTML = `
    <div class="guardian-summary-grid">
      <div><strong>${guardian.incidents.length}</strong><span>${t("guardianIncidents")}</span></div>
      <div><strong>${Number(assessment.total || 0)}</strong><span>${t("guardianCalibration")}</span></div>
      <div><strong>${Number(screeningSummary.recommended_count || 0)}</strong><span>${t("guardianRecommendations")}</span></div>
    </div>
    ${probes ? `<div class="guardian-chip-row">${probes}</div>` : ""}
    <section class="guardian-block"><h3>${t("guardianIncidents")}</h3>${incidents || guardianEmpty(t("guardianNoIncidents"))}</section>
    <section class="guardian-block"><h3>${t("guardianCommonnessWhy")}</h3>${commonnessEvidence || guardianEmpty(displayNone())}</section>
    <section class="guardian-block"><h3>${t("guardianOutcomeCalibration")}</h3>${outcomeCalibration || guardianEmpty(t("guardianNoOutcomeCalibration"))}</section>
    <section class="guardian-block"><h3>${t("guardianEnvelopeProtocol")}</h3>${envelopeProtocol}</section>
    <section class="guardian-block"><h3>${t("guardianRecommendations")}</h3>${recommendations || guardianEmpty(displayNone())}</section>
    <section class="guardian-block"><h3>${t("guardianGaps")}</h3><div class="guardian-chip-row">${gaps || guardianEmpty(displayNone())}</div></section>
    <section class="guardian-block"><h3>${t("guardianRecurrence")}</h3>${recurrence || guardianEmpty(displayNone())}</section>
  `;
}

function selectedApiKeyScopes() {
  return [...document.querySelectorAll(".scope-grid input:checked")].map((item) => item.value);
}

function activeAgentApiKey() {
  const manualKey = qs("#agentApiKey")?.value.trim();
  return manualKey || state.createdApiKey?.api_key || "YOUR_API_KEY";
}

function renderMcpConfig() {
  const root = qs("#mcpConfig");
  if (!root) return;
  const baseUrl = state.manifest?.base_url || window.location.origin;
  const config = {
    mcpServers: {
      "agent-browser": {
        command: "python",
        args: ["-m", "agent_browser.mcp_server", "--base-url", baseUrl],
        env: {
          AGENT_BROWSER_MCP_API_KEY: activeAgentApiKey(),
        },
      },
    },
  };
  root.textContent = JSON.stringify(config, null, 2);
}

function renderCreatedApiKey() {
  const root = qs("#createdApiKey");
  if (!root) return;
  if (!state.createdApiKey?.api_key) {
    root.innerHTML = "";
    return;
  }
  root.innerHTML = `<div class="secret-title">${t("secretShownOnce")}</div><code>${escapeHtml(state.createdApiKey.api_key)}</code>`;
}

function renderAgentKeyStatus() {
  const root = qs("#agentKeyStatus");
  if (!root) return;
  const status = state.agentKeyStatus;
  if (!status) {
    root.innerHTML = "";
    root.removeAttribute("data-valid");
    return;
  }
  root.dataset.valid = status.ok ? "true" : "false";
  if (!status.ok) {
    root.innerHTML = `<div class="connection-title">${t("keyInvalid")}</div><div class="api-key-meta">${escapeHtml(status.error || "")}</div>`;
    return;
  }
  const identity = status.apiKey || {};
  const scopes = (identity.scopes || []).join(", ") || "-";
  root.innerHTML = `<div class="connection-title">${t("keyValid")}</div>
    <div class="api-key-meta">${escapeHtml(identity.name || identity.id || "-")} · ${escapeHtml(identity.owner || "-")}</div>
    <div class="api-key-meta">${escapeHtml(scopes)}</div>`;
}

async function testAgentApiKey() {
  const key = activeAgentApiKey();
  if (!key || key === "YOUR_API_KEY") {
    throw new Error(t("agentApiKeyRequired"));
  }
  const data = await api("/auth/whoami", { headers: { Authorization: `Bearer ${key}` } });
  state.agentKeyStatus = { ok: true, apiKey: data.api_key };
  renderAgentKeyStatus();
}

async function loadApiKeys() {
  const root = qs("#apiKeys");
  try {
    const data = await adminApi("/api-keys");
    state.apiKeys = data.api_keys || [];
    renderApiKeys();
  } catch (error) {
    if (root) {
      root.innerHTML = `<div class="api-key-item"><div class="api-key-title">${t("error")}</div><div class="api-key-meta">${escapeHtml(error.message)}</div></div>`;
    }
  }
}

async function createWebApiKey() {
  const payload = {
    name: qs("#apiKeyName")?.value.trim() || "agent-key",
    owner: qs("#apiKeyOwner")?.value.trim() || "web-ui",
    scopes: selectedApiKeyScopes(),
  };
  const data = await adminApi("/api-keys", { method: "POST", body: JSON.stringify(payload) });
  state.createdApiKey = data.api_key;
  const input = qs("#agentApiKey");
  if (input && state.createdApiKey?.api_key) {
    input.value = state.createdApiKey.api_key;
  }
  state.agentKeyStatus = null;
  renderCreatedApiKey();
  renderAgentKeyStatus();
  renderMcpConfig();
  await loadApiKeys();
}

async function revokeWebApiKey(keyId) {
  const currentSecret = state.createdApiKey?.id === keyId ? state.createdApiKey.api_key : null;
  await adminApi(`/api-keys/${encodeURIComponent(keyId)}/revoke`, { method: "POST", body: JSON.stringify({}) });
  if (currentSecret) {
    state.createdApiKey = null;
    const input = qs("#agentApiKey");
    if (input?.value.trim() === currentSecret) {
      input.value = "";
    }
    state.agentKeyStatus = null;
    renderCreatedApiKey();
    renderAgentKeyStatus();
    renderMcpConfig();
  }
  await loadApiKeys();
}

function renderApiKeys() {
  const root = qs("#apiKeys");
  if (!root) return;
  if (!state.apiKeys.length) {
    root.innerHTML = `<div class="api-key-item"><div class="api-key-title">${t("noApiKeys")}</div><div class="api-key-meta">${t("emptyApiKeys")}</div></div>`;
    return;
  }
  root.innerHTML = state.apiKeys.slice(0, 8).map((item) => {
    const revoked = Boolean(item.revoked_at);
    return `<article class="api-key-item" data-revoked="${revoked}">
      <div class="api-key-title">${escapeHtml(item.name)}${revoked ? ` · ${t("revoked")}` : ""}</div>
      <div class="api-key-meta">${escapeHtml(item.id)} · ${escapeHtml(item.owner || "-")} · ${escapeHtml((item.scopes || []).join(", "))}</div>
      <div class="api-key-meta">${escapeHtml(item.created_at)}${item.last_used_at ? ` · ${escapeHtml(item.last_used_at)}` : ""}</div>
      ${revoked ? "" : `<button class="ghost-btn compact" data-revoke-key="${escapeHtml(item.id)}">${t("revoke")}</button>`}
    </article>`;
  }).join("");
  root.querySelectorAll("[data-revoke-key]").forEach((button) => {
    button.addEventListener("click", () => revokeWebApiKey(button.dataset.revokeKey).catch(showError));
  });
}
function escapeHtml(value) {
  return String(value ?? "")
    .replaceAll("&", "&amp;")
    .replaceAll("<", "&lt;")
    .replaceAll(">", "&gt;")
    .replaceAll('"', "&quot;");
}

function setHealth(ok) {
  const el = qs("#health");
  el.textContent = ok ? translateValue("online") : translateValue("offline");
  el.className = `status-pill ${ok ? "ok" : "bad"}`;
}

function selectedCapabilities() {
  return [...document.querySelectorAll(".capability-row input:checked")].map((item) => item.value);
}

async function loadManifest() {
  const manifest = await api("/.well-known/agent-browser.json");
  state.manifest = manifest;
  qs("#manifest").textContent = JSON.stringify(manifest, null, 2);
  renderMcpConfig();
}
async function checkHealth() {
  try {
    await api("/health");
    setHealth(true);
  } catch {
    setHealth(false);
  }
}

async function runQuery() {
  const tags = qs("#envTags").value.split(",").map((tag) => tag.trim()).filter(Boolean);
  const payload = {
    text: qs("#queryText").value,
    environment: {
      os: qs("#envOs").value,
      tool: qs("#envTool").value,
      tags,
    },
    limit: 6,
  };
  const data = await api("/query", { method: "POST", body: JSON.stringify(payload) });
  state.matches = data.matches || [];
  state.guidance = data.guidance || null;
  renderMatches();
  renderGuidance();
  const firstWorkflow = state.guidance?.execution_candidates?.[0]?.workflow_ids?.[0];
  if (firstWorkflow) {
    await loadWorkflow(firstWorkflow);
  } else {
    state.selectedWorkflowId = null;
    state.selectedWorkflow = null;
    qs("#workflowTitle").textContent = t("workflowGraph");
    qs("#workflowMeta").textContent = t("noExecutableCandidate");
    qs("#graphCanvas").innerHTML = `<div class="empty-state">${escapeHtml(t("noExecutableCandidate"))}</div>`;
    renderMatches();
  }
}

function renderMatches() {
  const root = qs("#matches");
  if (!state.matches.length) {
    root.innerHTML = `<div class="match-item"><div class="match-title">${t("noMatchingCase")}</div><div class="match-meta">${t("noMatchingCaseMeta")}</div></div>`;
    return;
  }
  root.innerHTML = state.matches.map((match) => {
    const workflowId = match.workflow_ids?.[0] || "";
    const active = workflowId && workflowId === state.selectedWorkflowId;
    const signals = match.ranking_signals || {};
    const trust = signals.trust_level ? translateValue(signals.trust_level) : translateValue("structured");
    const mismatch = (signals.environment_mismatch || []).length ? ` · mismatch ${escapeHtml(signals.environment_mismatch.join(", "))}` : "";
    const errorTerms = (signals.matched_error_terms || []).length ? ` · error ${escapeHtml(signals.matched_error_terms.join(", "))}` : "";
    return `<button class="match-item ${active ? "active" : ""}" data-workflow="${escapeHtml(workflowId)}">
      <div class="match-title">${escapeHtml(translateText(match.case.title))}</div>
      <div class="match-meta">${t("matchScore")} ${Number(match.score).toFixed(2)} · ${escapeHtml((match.matched_terms || []).join(", "))}</div>
      <div class="match-meta">${escapeHtml(trust)} · trust ${Number(signals.workflow_trust_score || 0).toFixed(2)}${errorTerms}${mismatch}</div>
    </button>`;
  }).join("");

  root.querySelectorAll("[data-workflow]").forEach((item) => {
    item.addEventListener("click", () => {
      const workflowId = item.getAttribute("data-workflow");
      if (workflowId) loadWorkflow(workflowId);
    });
  });
}

function renderGuidance() {
  const root = qs("#guidance");
  const guidance = state.guidance || {};
  const analogies = guidance.diagnostic_analogies || [];
  const negatives = guidance.negative_evidence || [];
  const items = [...analogies, ...negatives];
  if (!items.length) {
    root.innerHTML = `<div class="guidance-item"><div class="match-title">${escapeHtml(guidance.mode || "no_match")}</div><div class="match-meta">${escapeHtml((guidance.next_questions || []).join(" · "))}</div></div>`;
    return;
  }
  root.innerHTML = `<div class="guidance-mode" role="note"><strong>${escapeHtml(t("referenceOnly"))}</strong><span>${escapeHtml(t("noAutoExecute"))}</span><small>${escapeHtml(guidance.mode || "analogical")} · ${escapeHtml(guidance.safety_note || "")}</small></div>` + items.map((item) => {
    const resolutionId = item.source?.resolution_id || "";
    return `<button type="button" class="guidance-item ${item.type === "negative_result" ? "negative" : ""}" data-resolution="${escapeHtml(resolutionId)}" aria-label="${escapeHtml(item.statement || "")}">
      <div class="insight-type">${escapeHtml(item.type || "insight")} · ${Number(item.score || 0).toFixed(2)}</div>
      <div class="match-title">${escapeHtml(item.statement || "")}</div>
      <div class="match-meta">${escapeHtml((item.matched_terms || []).join(", "))} · auto_execute=false</div>
    </button>`;
  }).join("");
  root.querySelectorAll("[data-resolution]").forEach((item) => {
    item.addEventListener("click", async () => {
      const resolutionId = item.getAttribute("data-resolution");
      if (!resolutionId) return;
      try {
        const data = await api(`/resolution-proofs/${encodeURIComponent(resolutionId)}`);
        qs("#proofDetail").removeAttribute("data-i18n");
        qs("#proofDetail").textContent = JSON.stringify(data.resolution_proof, null, 2);
      } catch (error) {
        showError(error);
      }
    });
  });
}
async function loadWorkflow(workflowId) {
  const data = await api(`/workflows/${workflowId}`);
  state.selectedWorkflowId = workflowId;
  state.selectedWorkflow = data.workflow;
  state.plan = null;
  state.trustScore = null;
  state.executionReports = [];
  state.workflowPatches = [];
  state.workflowVersions = [];
  state.versionComparison = null;
  state.rollbackRequests = [];
  state.selectedPatchId = null;
  state.selectedPatch = null;
  state.patchAuditLogs = [];
  state.selectedPatchIds = new Set();
  state.auditLogs = [];
  setAuditTarget("workflow", workflowId);
  renderAuditLogs();
  renderMatches();
  renderWorkflow();
  renderTrustScore();
  renderExecutionReports();
  renderWorkflowPatches();
  renderWorkflowVersions();
  renderRollbackRequests();
  renderPatchDetail();
  await Promise.all([planWorkflow(), loadTrustScore(), loadExecutionReports(), loadWorkflowPatches(), loadWorkflowVersions(), loadRollbackRequests(), loadAuditLogs()]);
}

function layoutNodes(nodes) {
  const byType = {
    task: 0,
    diagnose: 1,
    decision: 2,
    action: 3,
    verify: 4,
    note: 5,
    rollback: 5,
  };
  const lanes = new Map();
  return nodes.map((node) => {
    const col = byType[node.type] ?? 1;
    const count = lanes.get(col) || 0;
    lanes.set(col, count + 1);
    return {
      ...node,
      x: 34 + col * 285,
      y: 40 + count * 162,
      w: 220,
      h: 116,
    };
  });
}

function renderWorkflow() {
  const workflow = state.selectedWorkflow;
  if (!workflow) return;
  qs("#workflowTitle").textContent = translateText(workflow.title);
  qs("#workflowMeta").textContent = `${workflow.id} · ${countLabel(workflow.nodes.length, "节点", "nodes")} · ${countLabel(workflow.edges.length, "边", "edges")} · v${workflow.version}`;

  const nodes = layoutNodes(workflow.nodes);
  const nodeById = new Map(nodes.map((node) => [node.id, node]));
  const maxX = Math.max(...nodes.map((node) => node.x + node.w), 860) + 80;
  const maxY = Math.max(...nodes.map((node) => node.y + node.h), 640) + 80;
  const autoSet = new Set(state.plan?.auto_runnable_nodes || []);

  const edges = workflow.edges.map((edge) => {
    const source = nodeById.get(edge.source_id);
    const target = nodeById.get(edge.target_id);
    if (!source || !target) return "";
    const x1 = source.x + source.w;
    const y1 = source.y + source.h / 2;
    const x2 = target.x;
    const y2 = target.y + target.h / 2;
    const mid = Math.max(24, (x2 - x1) / 2);
    const labelX = x1 + mid;
    const labelY = (y1 + y2) / 2 - 8;
    return `<path class="edge-line" d="M ${x1} ${y1} C ${x1 + mid} ${y1}, ${x2 - mid} ${y2}, ${x2} ${y2}" />
      <text class="edge-label" x="${labelX}" y="${labelY}" text-anchor="middle">${escapeHtml(edge.label ? translateText(edge.label) : translateValue(edge.condition_type))}</text>`;
  }).join("");

  const cards = nodes.map((node) => `
    <article class="node-card" data-risk="${escapeHtml(node.risk)}" data-agent-auto="${autoSet.has(node.id)}" style="left:${node.x}px;top:${node.y}px;">
      <span class="node-type">${escapeHtml(translateValue(node.type))}</span>
      <div class="node-title">${escapeHtml(translateText(node.title))}</div>
      <div class="node-intent">${escapeHtml(translateText(node.intent))}</div>
      <div class="node-risk">${escapeHtml(translateValue(node.risk))}${node.requires_user_confirmation ? " · " + t("confirm") : ""}</div>
    </article>
  `).join("");

  qs("#graphCanvas").innerHTML = `<div class="workflow-stage" style="width:${maxX}px;height:${maxY}px;">
    <svg class="edge-layer" viewBox="0 0 ${maxX} ${maxY}" aria-hidden="true">
      <defs>
        <marker id="arrow" markerWidth="10" markerHeight="10" refX="8" refY="3" orient="auto" markerUnits="strokeWidth">
          <path d="M0,0 L0,6 L9,3 z" fill="#8aa4c5"></path>
        </marker>
      </defs>
      ${edges}
    </svg>
    ${cards}
  </div>`;
}

async function planWorkflow() {
  if (!state.selectedWorkflowId) return;
  const payload = {
    agent_capabilities: selectedCapabilities(),
    auto_run_max_risk: "read_only",
  };
  const data = await api(`/workflows/${state.selectedWorkflowId}/plan`, { method: "POST", body: JSON.stringify(payload) });
  state.plan = data.plan;
  renderPlan();
  renderWorkflow();
}

function listItems(items) {
  if (!items?.length) return `<li>${displayNone()}</li>`;
  return items.map((item) => `<li>${escapeHtml(item)}</li>`).join("");
}

function renderPlan() {
  const plan = state.plan;
  if (!plan) {
    qs("#plan").innerHTML = `<div class="plan-group"><h3>${t("waitingPlan")}</h3><ul><li>${displayNone()}</li></ul></div>`;
    return;
  }
  qs("#plan").innerHTML = `
    <section class="plan-group"><h3>${t("autoRunnable")}</h3><ul>${listItems(plan.auto_runnable_nodes)}</ul></section>
    <section class="plan-group"><h3>${t("needsConfirmation")}</h3><ul>${listItems(plan.confirmation_required_nodes)}</ul></section>
    <section class="plan-group"><h3>${t("blocked")}</h3><ul>${listItems(plan.blocked_nodes)}</ul></section>
    <section class="plan-group"><h3>${t("notes")}</h3><ul>${listItems(plan.notes)}</ul></section>
  `;
}

async function loadTrustScore() {
  if (!state.selectedWorkflowId) return;
  const data = await api(`/workflows/${state.selectedWorkflowId}/trust-score`);
  state.trustScore = data.trust_score;
  renderTrustScore();
}

function renderTrustScore() {
  const root = qs("#trustScore");
  if (!root) return;
  const score = state.trustScore;
  if (!score) {
    root.innerHTML = `<div class="trust-level">${translateValue("structured")}</div><div class="trust-meta">${countLabel(0, "成功", "success")} · ${countLabel(0, "失败", "failure")} · ${countLabel(0, "待证据", "pending")} · ${countLabel(0, "环境", "env")}</div>`;
    return;
  }
  const coverage = score.environment_coverage?.length || 0;
  root.innerHTML = `
    <div class="trust-level">${escapeHtml(translateValue(score.trust_level))}</div>
    <div class="trust-grid">
      <span>${countLabel(score.success_count, "成功", "success")}</span>
      <span>${countLabel(score.failure_count, "失败", "failure")}</span>
      <span>${countLabel(score.evidence_pending_count, "待证据", "pending")}</span>
      <span>${countLabel(coverage, "环境", "env")}</span>
    </div>
  `;
}
async function submitExecutionReport() {
  if (!state.selectedWorkflowId) {
    throw new Error(t("noWorkflowSelected"));
  }
  const tags = qs("#envTags").value.split(",").map((tag) => tag.trim()).filter(Boolean);
  const payload = {
    reporter: "web-ui",
    status: "success",
    environment: {
      os: qs("#envOs").value,
      tool: qs("#envTool").value,
      tags,
    },
    steps: (state.plan?.auto_runnable_nodes || []).map((nodeId) => ({ node_id: nodeId, status: "success" })),
    evidence: [t("recordedFromInspector"), "workflow execution succeeded"],
    token_usage: {
      baseline_estimate: 8000,
      after_workflow: 2200,
    },
  };
  const data = await api(`/workflows/${state.selectedWorkflowId}/execution-reports`, { method: "POST", body: JSON.stringify(payload) });
  state.trustScore = data.trust_score;
  renderTrustScore();
  await loadExecutionReports();
}

async function loadExecutionReports() {
  if (!state.selectedWorkflowId) return;
  const data = await api(`/workflows/${state.selectedWorkflowId}/execution-reports?limit=5`);
  state.executionReports = data.execution_reports || [];
  renderExecutionReports();
}

function renderExecutionReports() {
  const root = qs("#executionReports");
  if (!root) return;
  if (!state.executionReports.length) {
    root.innerHTML = `<div class="report-item"><div class="report-title">${t("noReports")}</div><div class="report-meta">${t("emptyReports")}</div></div>`;
    return;
  }
  root.innerHTML = state.executionReports.map((item) => {
    const env = [item.environment?.os, item.environment?.tool].filter(Boolean).join(" / ") || t("unknownEnv");
    const saved = Number(item.token_saved_estimate || 0);
    const check = item.evidence_check || {};
    const evidenceState = check.valid === false ? "invalid" : "valid";
    const failure = check.failure_category ? ` · ${translateValue(check.failure_category)}` : "";
    const version = item.workflow_version ? `v${Number(item.workflow_version)}` : "v?";
    return `<article class="report-item" data-status="${escapeHtml(item.status)}">
      <div class="report-title">${escapeHtml(translateValue(item.status))} · ${version} · ${escapeHtml(item.reporter || t("anonymous"))}</div>
      <div class="report-meta">${escapeHtml(env)} · ${t("saved")} ${saved.toLocaleString()} tokens</div>
      <div class="report-meta">${escapeHtml(translateValue(evidenceState))} · ${escapeHtml(translateValue(check.confidence || "unknown"))}${escapeHtml(failure)}</div>
    </article>`;
  }).join("");
}
function samplePatchPayload() {
  const suffix = Date.now().toString(36);
  return {
    patch_type: "add_environment_branch",
    change_summary: "Add setup_marker proxy_ports verification for Windows Codex proxy failures.",
    environment: {
      os: qs("#envOs").value,
      tool: qs("#envTool").value,
      tags: qs("#envTags").value.split(",").map((tag) => tag.trim()).filter(Boolean),
    },
    new_nodes: [
      {
        id: `verify-setup-marker-proxy-ports-${suffix}`,
        type: "verify",
        title: "Verify setup marker keeps proxy_ports empty",
        intent: "Confirm the backend no longer records inherited proxy ports after the fix.",
        inputs: ["setup_marker.json"],
        commands: [],
        expected_evidence: ["proxy_ports is []"],
        risk: "read_only",
        requires_user_confirmation: false,
        timeout_seconds: 10,
        success_criteria: ["setup_marker proxy_ports is empty"],
        failure_capture: ["Capture setup_marker proxy fields"],
        privacy_notes: ["Review local paths before sharing setup_marker snippets."],
      },
    ],
    new_edges: [
      {
        id: `edge-action-to-setup-marker-verify-${suffix}`,
        source_id: "action-exclude-proxy-env",
        target_id: `verify-setup-marker-proxy-ports-${suffix}`,
        label: "verify proxy_ports",
        condition_type: "always",
        condition: {},
        priority: 15,
        on_failure: false,
      },
    ],
  };
}

async function submitWorkflowPatch() {
  if (!state.selectedWorkflowId) {
    throw new Error(t("noWorkflowSelected"));
  }
  const payload = {
    title: translateText("Add setup marker verification"),
    submitter: "web-ui",
    patch: samplePatchPayload(),
    evidence: [t("recordedFromInspector"), "workflow execution succeeded"],
  };
  const data = await api(`/workflows/${state.selectedWorkflowId}/patches`, { method: "POST", body: JSON.stringify(payload) });
  state.workflowPatches = [data.workflow_patch, ...state.workflowPatches.filter((item) => item.id !== data.workflow_patch.id)];
  await loadPatchDetail(data.workflow_patch.id);
}

async function loadWorkflowPatches() {
  if (!state.selectedWorkflowId) return;
  const data = await api(`/workflows/${state.selectedWorkflowId}/patches`);
  state.workflowPatches = data.workflow_patches || [];
  renderWorkflowPatches();
}

async function loadWorkflowVersions() {
  if (!state.selectedWorkflowId) return;
  const data = await api(`/workflows/${state.selectedWorkflowId}/versions`);
  state.workflowVersions = data.workflow_versions || [];
  renderWorkflowVersions();
}

async function loadRollbackRequests() {
  if (!state.selectedWorkflowId) return;
  const data = await api(`/rollback-requests?workflow_id=${encodeURIComponent(state.selectedWorkflowId)}`);
  state.rollbackRequests = data.rollback_requests || [];
  renderRollbackRequests();
}

async function requestWorkflowRollback(versionId) {
  if (!state.selectedWorkflowId) return;
  await api(`/workflows/${state.selectedWorkflowId}/rollback-requests`, {
    method: "POST",
    body: JSON.stringify({ version_id: versionId, requester: "web-ui", reason: t("rollbackRequestedReason") }),
  });
  await loadRollbackRequests();
  setAuditTarget("workflow", state.selectedWorkflowId);
  await loadAuditLogs();
}

async function reviewRollbackRequest(requestId, action) {
  const data = await api(`/rollback-requests/${requestId}/review`, {
    method: "POST",
    body: JSON.stringify({ action, reviewer: "web-ui", notes: t("reviewedFromInspector") }),
  });
  state.rollbackRequests = state.rollbackRequests.map((item) => item.id === requestId ? data.rollback_request : item);
  renderRollbackRequests();
  setAuditTarget("workflow_rollback_request", requestId);
  await loadAuditLogs();
  if (action === "approve" && state.selectedWorkflowId) {
    await loadWorkflow(state.selectedWorkflowId);
  }
}

function renderRollbackRequests() {
  const root = qs("#rollbackRequests");
  if (!root) return;
  if (!state.rollbackRequests.length) {
    root.innerHTML = `<div class="rollback-request-item"><div class="version-title">${t("noRollbackRequests")}</div><div class="version-meta">${t("emptyRollbackQueue")}</div></div>`;
    return;
  }
  root.innerHTML = state.rollbackRequests.slice(0, 6).map((item) => {
    const reviewable = ["pending_review", "needs_human_review", "needs_changes"].includes(item.status);
    const preview = item.preview || {};
    const diff = preview.diff_from_target_to_current?.summary || {};
    return `<article class="rollback-request-item" data-status="${escapeHtml(item.status)}">
      <div class="version-title">${escapeHtml(translateValue(item.status))} · ${t("targetVersion")} v${Number(preview.target_version?.version || 0)}</div>
      <div class="version-meta">${escapeHtml(displayActor(item.requester))} · ${escapeHtml(item.reason || "")}</div>
      <div class="version-meta">+${countLabel(diff.nodes_added, "节点", "nodes")} · -${countLabel(diff.nodes_removed, "节点", "nodes")} · ${countLabel(diff.nodes_changed, "已变更", "changed")}</div>
      ${reviewable ? `<div class="version-actions"><button class="ghost-btn compact" data-review-rollback-request="${escapeHtml(item.id)}" data-action="approve">${t("approveRollback")}</button><button class="ghost-btn compact" data-review-rollback-request="${escapeHtml(item.id)}" data-action="reject">${t("reject")}</button></div>` : ""}
    </article>`;
  }).join("");
  root.querySelectorAll("[data-review-rollback-request]").forEach((button) => {
    button.addEventListener("click", () => reviewRollbackRequest(button.dataset.reviewRollbackRequest, button.dataset.action).catch(showError));
  });
}
function renderWorkflowVersions() {
  const root = qs("#workflowVersions");
  if (!root) return;
  if (!state.workflowVersions.length) {
    root.innerHTML = `<div class="version-item"><div class="version-title">${t("noVersionHistory")}</div><div class="version-meta">${t("emptyVersionTimeline")}</div></div>`;
    return;
  }
  root.innerHTML = state.workflowVersions.slice(0, 6).map((item) => `
    <article class="version-item">
      <div class="version-title">v${Number(item.version)} · ${escapeHtml(translateValue(item.source_type || "unknown"))}</div>
      <div class="version-meta">${escapeHtml(displayActor(item.actor))} · ${escapeHtml(item.created_at || "")} · ${escapeHtml(item.source_id || "")}</div>
      <div class="version-actions">
        <button class="ghost-btn compact" data-timeline-compare="${escapeHtml(item.id)}">${t("compareCurrent")}</button>
        <button class="ghost-btn compact" data-timeline-request-rollback="${escapeHtml(item.id)}">${t("requestRollback")}</button>
      </div>
    </article>
  `).join("");
  root.querySelectorAll("[data-timeline-compare]").forEach((button) => {
    button.addEventListener("click", () => compareWorkflowVersion(button.dataset.timelineCompare).catch(showError));
  });
  root.querySelectorAll("[data-timeline-request-rollback]").forEach((button) => {
    button.addEventListener("click", () => requestWorkflowRollback(button.dataset.timelineRequestRollback).catch(showError));
  });
}
function setAuditTarget(targetType, targetId) {
  const typeInput = qs("#auditTargetType");
  const idInput = qs("#auditTargetId");
  if (typeInput) typeInput.value = targetType || "workflow";
  if (idInput) idInput.value = targetId || "";
}

async function loadAuditLogs() {
  const type = qs("#auditTargetType")?.value || "workflow";
  const targetId = qs("#auditTargetId")?.value.trim() || "";
  const params = new URLSearchParams({ target_type: type, limit: "20" });
  if (targetId) params.set("target_id", targetId);
  const data = await api(`/audit-logs?${params.toString()}`);
  state.auditLogs = data.audit_logs || [];
  renderAuditLogs();
}

function renderAuditLogs() {
  const root = qs("#auditLogs");
  if (!root) return;
  if (!state.auditLogs.length) {
    root.innerHTML = `<div class="audit-empty">${displayNone()}</div>`;
    return;
  }
  root.innerHTML = state.auditLogs.slice(0, 8).map((item) => `
    <article class="audit-item">
      <div class="audit-title">${escapeHtml(item.action)} · ${escapeHtml(displayActor(item.actor))}</div>
      <div class="audit-meta">${escapeHtml(item.target_type)} / ${escapeHtml(item.target_id)} · ${escapeHtml(item.created_at)}</div>
    </article>
  `).join("");
}
async function loadPatchAuditLogs(patchId) {
  const data = await api(`/audit-logs?target_type=workflow_patch&target_id=${encodeURIComponent(patchId)}&limit=20`);
  state.patchAuditLogs = data.audit_logs || [];
}

async function loadPatchDetail(patchId) {
  const [patchData] = await Promise.all([
    api(`/patches/${patchId}`),
    loadWorkflowVersions(),
    loadPatchAuditLogs(patchId),
  ]);
  state.selectedPatchId = patchId;
  state.selectedPatch = patchData.workflow_patch;
  state.workflowPatches = state.workflowPatches.map((item) => item.id === patchId ? state.selectedPatch : item);
  setAuditTarget("workflow_patch", patchId);
  await loadAuditLogs();
  renderWorkflowPatches();
  renderPatchDetail();
}

async function reviewWorkflowPatch(patchId, action) {
  const data = await api(`/patches/${patchId}/review`, {
    method: "POST",
    body: JSON.stringify({ action, reviewer: "web-ui", notes: t("reviewedFromInspector") }),
  });
  const updated = data.workflow_patch;
  state.workflowPatches = state.workflowPatches.map((item) => item.id === updated.id ? updated : item);
  state.selectedPatchId = updated.id;
  state.selectedPatch = updated;
  await loadWorkflowVersions();
  await loadPatchAuditLogs(updated.id);
  renderWorkflowPatches();
  renderPatchDetail();
  if (action === "approve-public" && state.selectedWorkflowId) {
    const reviewedPatchId = updated.id;
    await loadWorkflow(state.selectedWorkflowId);
    await loadPatchDetail(reviewedPatchId);
  }
}

async function batchReviewPatches(action) {
  const patchIds = [...state.selectedPatchIds];
  if (!patchIds.length) {
    throw new Error(t("noWorkflowPatchesSelected"));
  }
  const data = await api("/patches/review-batch", {
    method: "POST",
    body: JSON.stringify({ patch_ids: patchIds, action, reviewer: "web-ui", notes: "Batch reviewed from inspector" }),
  });
  const updated = new Map(
    (data.batch_review?.results || [])
      .filter((item) => item.ok && item.workflow_patch)
      .map((item) => [item.patch_id, item.workflow_patch])
  );
  state.workflowPatches = state.workflowPatches.map((item) => updated.get(item.id) || item);
  state.selectedPatchIds = new Set();
  renderWorkflowPatches();
  if (state.selectedWorkflowId) {
    await loadWorkflowPatches();
    if (action === "approve-public") {
      await loadWorkflow(state.selectedWorkflowId);
    }
  }
  await loadAuditLogs();
}
function renderWorkflowPatches() {
  const root = qs("#workflowPatches");
  if (!root) return;
  if (!state.workflowPatches.length) {
    root.innerHTML = `<div class="patch-item"><div class="patch-title">${t("noPatches")}</div><div class="patch-meta">${t("emptyPatchQueue")}</div></div>`;
    return;
  }
  root.innerHTML = state.workflowPatches.slice(0, 6).map((item) => {
    const report = item.review_report || {};
    const risk = report.risk_scan?.status || "unknown";
    const semantic = report.semantic?.valid === false ? t("semanticError") : report.semantic?.warnings?.length ? t("semanticWarning") : t("semanticOk");
    const recommendation = report.recommendation || "unknown";
    const merge = item.merge_preview?.validation?.valid === true ? ` · ${t("mergeValid")}` : "";
    const reviewable = ["pending_review", "needs_human_review"].includes(item.status);
    const active = item.id === state.selectedPatchId;
    return `<article class="patch-item ${active ? "active" : ""}" data-status="${escapeHtml(item.status)}">
      <div class="patch-row-head">
        <input type="checkbox" data-select-patch="${escapeHtml(item.id)}" ${state.selectedPatchIds.has(item.id) ? "checked" : ""} ${reviewable ? "" : "disabled"} aria-label="${t("details")}" />
        <div>
          <div class="patch-title">${escapeHtml(item.title)}</div>
          <div class="patch-meta">${escapeHtml(translateValue(item.status))} · ${escapeHtml(translateValue(recommendation))} · ${t("riskLabel")} ${escapeHtml(translateValue(risk))} · ${escapeHtml(semantic)}${merge}</div>
        </div>
      </div>
      ${reviewable ? `<div class="patch-actions">
        <button class="ghost-btn compact" data-show-patch="${escapeHtml(item.id)}">${t("details")}</button>
        <button class="ghost-btn compact" data-review-patch="${escapeHtml(item.id)}" data-action="approve-public">${t("approve")}</button>
        <button class="ghost-btn compact" data-review-patch="${escapeHtml(item.id)}" data-action="reject">${t("reject")}</button>
      </div>` : `<div class="patch-actions"><button class="ghost-btn compact" data-show-patch="${escapeHtml(item.id)}">${t("details")}</button></div>`}
    </article>`;
  }).join("");
  root.querySelectorAll("[data-select-patch]").forEach((input) => {
    input.addEventListener("change", () => {
      if (input.checked) {
        state.selectedPatchIds.add(input.dataset.selectPatch);
      } else {
        state.selectedPatchIds.delete(input.dataset.selectPatch);
      }
    });
  });
  root.querySelectorAll("[data-show-patch]").forEach((button) => {
    button.addEventListener("click", () => loadPatchDetail(button.dataset.showPatch).catch(showError));
  });
  root.querySelectorAll("[data-review-patch]").forEach((button) => {
    button.addEventListener("click", () => reviewWorkflowPatch(button.dataset.reviewPatch, button.dataset.action).catch(showError));
  });
}
async function compareWorkflowVersion(versionId) {
  if (!state.selectedWorkflowId) return;
  const params = new URLSearchParams({ from_version_id: versionId });
  const data = await api(`/workflows/${state.selectedWorkflowId}/versions/compare?${params.toString()}`);
  state.versionComparison = data.comparison;
  renderPatchDetail();
}

function renderVersionComparison(comparison) {
  if (!comparison) return "";
  const diff = comparison.diff || {};
  const summary = diff.summary || {};
  const nodeLines = [
    `${countLabel(summary.nodes_added, "新增节点", "nodes added")}`,
    `${countLabel(summary.nodes_removed, "删除节点", "nodes removed")}`,
    `${countLabel(summary.nodes_changed, "变更", "changed")}`,
  ].join(" · ");
  const edgeLines = [
    `${countLabel(summary.edges_added, "新增边", "edges added")}`,
    `${countLabel(summary.edges_removed, "删除边", "edges removed")}`,
    `${countLabel(summary.edges_changed, "变更", "changed")}`,
  ].join(" · ");
  const detail = [
    ...(diff.nodes?.added || []).map((id) => `${bi("节点新增", "node added")} ${id}`),
    ...(diff.nodes?.removed || []).map((id) => `${bi("节点删除", "node removed")} ${id}`),
    ...(diff.nodes?.changed || []).map((id) => `${bi("节点变更", "node changed")} ${id}`),
    ...(diff.edges?.added || []).map((id) => `${bi("边新增", "edge added")} ${id}`),
    ...(diff.edges?.removed || []).map((id) => `${bi("边删除", "edge removed")} ${id}`),
    ...(diff.edges?.changed || []).map((id) => `${bi("边变更", "edge changed")} ${id}`),
  ].slice(0, 8);
  return `<div class="version-compare">
    <div class="diff-head"><span>${t("versionCompare")}</span><strong>v${Number(comparison.from?.version || 0)} -> v${Number(comparison.to?.version || 0)}</strong></div>
    <div class="patch-meta">${escapeHtml(nodeLines)} · ${escapeHtml(edgeLines)}</div>
    <ul>${detail.length ? detail.map((item) => `<li>${escapeHtml(item)}</li>`).join("") : `<li>${t("noStructuralDiff")}</li>`}</ul>
  </div>`;
}
async function rollbackWorkflowVersion(versionId) {
  if (!state.selectedWorkflowId) return;
  await api(`/workflows/${state.selectedWorkflowId}/rollback`, {
    method: "POST",
    body: JSON.stringify({
      version_id: versionId,
      reviewer: "web-ui",
      notes: state.language === "zh" ? "从补丁详情恢复" : "Rollback from patch detail",
    }),
  });
  const selectedPatchId = state.selectedPatchId;
  await loadWorkflow(state.selectedWorkflowId);
  await loadWorkflowVersions();
  if (selectedPatchId) await loadPatchDetail(selectedPatchId);
}
function statusLines(title, report) {
  const errors = report?.errors || [];
  const warnings = report?.warnings || [];
  const valid = report?.valid === false ? "invalid" : "valid";
  const detail = [...errors, ...warnings].slice(0, 4);
  return `<section class="review-signal" data-valid="${escapeHtml(valid)}">
    <div class="signal-head"><span>${escapeHtml(translateValue(title))}</span><strong>${escapeHtml(translateValue(valid))}</strong></div>
    <ul>${detail.length ? detail.map((item) => `<li>${escapeHtml(item)}</li>`).join("") : `<li>${translateValue("clear")}</li>`}</ul>
  </section>`;
}

function summarizePatchChanges(patch) {
  return [
    `${countLabel(patch?.new_nodes?.length, "新增节点", "new nodes")}`,
    `${countLabel(patch?.updated_nodes?.length, "更新节点", "updated nodes")}`,
    `${countLabel(patch?.removed_node_ids?.length, "删除节点", "removed nodes")}`,
    `${countLabel(patch?.new_edges?.length, "新增边", "new edges")}`,
  ].join(" · ");
}

function shortJson(value) {
  if (!value || (typeof value === "object" && !Object.keys(value).length)) return "";
  return JSON.stringify(value);
}

function patchDiffGroup(title, kind, items) {
  const rows = items.length ? items.map((item) => {
    const label = typeof item === "string" ? item : (item.id || item.node_id || item.edge_id || "<missing>");
    const meta = typeof item === "string" ? "" : [item.type, item.condition_type, item.risk, shortJson(item.condition)].filter(Boolean).join(" · ");
    return `<li><strong>${escapeHtml(label)}</strong>${meta ? `<span>${escapeHtml(meta)}</span>` : ""}</li>`;
  }).join("") : `<li><strong>${displayNone()}</strong></li>`;
  return `<section class="diff-group" data-kind="${escapeHtml(kind)}">
    <div class="diff-head"><span>${escapeHtml(title)}</span><strong>${items.length}</strong></div>
    <ul>${rows}</ul>
  </section>`;
}

function renderPatchDiff(patch) {
  const payload = patch || {};
  return `<div class="patch-diff">
    ${patchDiffGroup(bi("新增节点", "new nodes"), "added", payload.new_nodes || [])}
    ${patchDiffGroup(bi("更新节点", "updated nodes"), "updated", payload.updated_nodes || [])}
    ${patchDiffGroup(bi("删除节点", "removed nodes"), "removed", payload.removed_node_ids || [])}
    ${patchDiffGroup(bi("新增边", "new edges"), "added", payload.new_edges || [])}
    ${patchDiffGroup(bi("更新边", "updated edges"), "updated", payload.updated_edges || [])}
    ${patchDiffGroup(bi("删除边", "removed edges"), "removed", payload.removed_edge_ids || [])}
  </div>`;
}
function renderPatchDetail() {
  const root = qs("#patchDetail");
  if (!root) return;
  const patch = state.selectedPatch;
  if (!patch) {
    root.innerHTML = `<div class="empty-detail">${t("noPatchSelected")}</div>`;
    return;
  }
  const report = patch.review_report || {};
  const merge = patch.merge_preview || {};
  const appliedVersion = patch.applied_workflow_version_id
    ? state.workflowVersions.find((item) => item.id === patch.applied_workflow_version_id)
    : null;
  const versionText = patch.applied_workflow_version ? `${bi("已应用", "applied")} v${patch.applied_workflow_version}` : bi("未应用", "not applied");
  const auditItems = state.patchAuditLogs.length
    ? state.patchAuditLogs.map((item) => `<li>${escapeHtml(item.action)} · ${escapeHtml(item.actor || "system")} · ${escapeHtml(item.created_at)}</li>`).join("")
    : `<li>${displayNone()}</li>`;
  const riskFindings = report.risk_scan?.findings || [];
  root.innerHTML = `
    <div class="detail-head">
      <div>
        <div class="patch-title">${escapeHtml(patch.title)}</div>
        <div class="patch-meta">${escapeHtml(patch.status)} · ${escapeHtml(versionText)} · ${escapeHtml(summarizePatchChanges(patch.patch))}</div>
      </div>
      <button class="ghost-btn compact" id="refreshPatchDetail">${t("refresh")}</button>
    </div>
    <div class="signal-grid">
      ${statusLines("structure", report.structure)}
      ${statusLines("semantic", report.semantic)}
      <section class="review-signal" data-valid="${escapeHtml(report.risk_scan?.status || "unknown")}">
        <div class="signal-head"><span>${t("riskLabel")}</span><strong>${escapeHtml(translateValue(report.risk_scan?.status || "unknown"))}</strong></div>
        <ul>${riskFindings.length ? riskFindings.slice(0, 4).map((item) => `<li>${escapeHtml(item.message || item)}</li>`).join("") : `<li>${translateValue("clear")}</li>`}</ul>
      </section>
      <section class="review-signal" data-valid="${escapeHtml(report.evidence?.valid === false ? "invalid" : "valid")}">
        <div class="signal-head"><span>${translateValue("evidence")}</span><strong>${Number(report.evidence?.evidence_count || 0)}</strong></div>
        <ul>${report.evidence?.warnings?.length ? report.evidence.warnings.map((item) => `<li>${escapeHtml(item)}</li>`).join("") : `<li>${translateValue("clear")}</li>`}</ul>
      </section>
    </div>
    <div class="section-title">${t("patchDiff")}</div>
    ${renderPatchDiff(patch.patch)}
    <div class="merge-summary"><span>${t("mergePreview")}</span><strong>${merge.validation?.valid === true ? translateValue("valid") : merge.validation ? translateValue("invalid") : displayNone()}</strong><small>${escapeHtml(String(merge.workflow?.nodes?.length ?? "-"))} ${t("nodes")} · ${escapeHtml(String(merge.workflow?.edges?.length ?? "-"))} ${t("edges")}</small></div>
    ${renderVersionComparison(state.versionComparison)}
    ${appliedVersion ? `<div class="merge-summary"><span>${t("canonicalVersion")}</span><strong>v${Number(appliedVersion.version)}</strong><small>${escapeHtml(translateValue(appliedVersion.source_type))} · ${escapeHtml(displayActor(appliedVersion.actor))}</small><button class="ghost-btn compact" data-compare-version="${escapeHtml(appliedVersion.id)}">${t("compareCurrent")}</button><button class="ghost-btn compact" data-request-rollback-version="${escapeHtml(appliedVersion.id)}">${t("requestRollback")}</button></div>` : ""}
    <div class="section-title">${t("auditLogs")}</div>
    <ul class="audit-list">${auditItems}</ul>
    <pre class="code-box compact-code">${escapeHtml(JSON.stringify({ patch: patch.patch, merge_validation: merge.validation || null, applied_workflow_version_id: patch.applied_workflow_version_id }, null, 2))}</pre>
  `;
  qs("#refreshPatchDetail")?.addEventListener("click", () => loadPatchDetail(patch.id).catch(showError));
  root.querySelector("[data-compare-version]")?.addEventListener("click", (event) => {
    compareWorkflowVersion(event.currentTarget.dataset.compareVersion).catch(showError);
  });
  root.querySelector("[data-request-rollback-version]")?.addEventListener("click", (event) => {
    requestWorkflowRollback(event.currentTarget.dataset.requestRollbackVersion).catch(showError);
  });
}

async function submitSelectedWorkflow() {
  if (!state.selectedWorkflow) {
    throw new Error(t("noWorkflowSelected"));
  }
  const tags = qs("#envTags").value.split(",").map((tag) => tag.trim()).filter(Boolean);
  const payload = {
    title: `${t("submitCandidate")}: ${state.selectedWorkflow.title}`,
    submitter: "web-ui",
    workflow: state.selectedWorkflow,
    environment: {
      os: qs("#envOs").value,
      tool: qs("#envTool").value,
      tags,
    },
    evidence: [state.language === "zh" ? "从人类浏览工作台提交" : "Submitted from the human browser workbench"],
  };
  await api("/submissions", { method: "POST", body: JSON.stringify(payload) });
  await loadSubmissions();
}

async function loadSubmissions() {
  const data = await api("/submissions");
  state.submissions = data.submissions || [];
  renderSubmissions();
}

function renderSubmissions() {
  const root = qs("#submissions");
  if (!root) return;
  if (!state.submissions.length) {
    root.innerHTML = `<div class="submission-item"><div class="submission-title">${t("noCandidates")}</div><div class="submission-meta">${t("emptyQueue")}</div></div>`;
    return;
  }
  root.innerHTML = state.submissions.slice(0, 6).map((item) => {
    const risk = item.risk_scan?.status || "unknown";
    const valid = item.validation?.valid ? "valid" : "invalid";
    return `<article class="submission-item" data-status="${escapeHtml(item.status)}">
      <div class="submission-title">${escapeHtml(item.title)}</div>
      <div class="submission-meta">${escapeHtml(translateValue(item.status))} · ${escapeHtml(translateValue(valid))} · ${t("riskLabel")} ${escapeHtml(translateValue(risk))}</div>
    </article>`;
  }).join("");
}

async function loadResolutionContributions() {
  let data;
  try {
    data = await adminApi("/resolution-contributions?limit=100");
  } catch (error) {
    state.resolutionContributions = [];
    const root = qs("#resolutionContributions");
    if (root) root.innerHTML = `<div class="resolution-item"><div class="resolution-title">${t("error")}</div><div class="resolution-meta">${escapeHtml(error.message)}</div></div>`;
    return;
  }
  state.resolutionContributions = data.resolution_contributions || [];
  if (state.selectedResolution) {
    state.selectedResolution = state.resolutionContributions.find((item) => item.id === state.selectedResolution.id) || null;
  }
  renderResolutionContributions();
  renderResolutionDetail();
}

function resolutionApprovalButtons(item) {
  const visibility = item.visibility || "local";
  const actions = [];
  if (visibility === "public") actions.push(["approve-public", t("publishPublic")]);
  if (visibility === "public" || visibility === "team") actions.push(["approve-team", t("publishTeam")]);
  if (["public", "team", "private"].includes(visibility)) actions.push(["approve-private", t("publishPrivate")]);
  if (visibility === "local") actions.push(["approve-local", t("publishLocal")]);
  return actions.map(([action, label]) => `<button class="ghost-btn compact" data-review-resolution="${escapeHtml(item.id)}" data-action="${action}">${escapeHtml(label)}</button>`).join("");
}

function renderResolutionContributions() {
  const root = qs("#resolutionContributions");
  if (!root) return;
  if (!state.resolutionContributions.length) {
    root.innerHTML = `<div class="resolution-item"><div class="resolution-title">${t("noResolutions")}</div></div>`;
    return;
  }
  root.innerHTML = state.resolutionContributions.map((item) => {
    const active = state.selectedResolution?.id === item.id;
    const reviewable = ["pending_review", "needs_changes"].includes(item.status);
    const lifecycle = item.status === "published"
      ? `<button class="ghost-btn compact" data-review-resolution="${escapeHtml(item.id)}" data-action="deprecate">${t("deprecate")}</button><button class="ghost-btn compact" data-review-resolution="${escapeHtml(item.id)}" data-action="retract">${t("retract")}</button>`
      : "";
    return `<article class="resolution-item ${active ? "active" : ""}" data-status="${escapeHtml(item.status)}">
      <button class="resolution-open" data-show-resolution="${escapeHtml(item.id)}">
        <span class="resolution-title">${escapeHtml(item.title)}</span>
        <span class="resolution-meta">${escapeHtml(item.contribution_type)} · ${escapeHtml(item.status)} · ${escapeHtml(item.visibility || "local")}</span>
        <span class="resolution-meta">${escapeHtml(t("immutableIntake"))} · ${escapeHtml(item.digest.slice(0, 12))}</span>
      </button>
      <div class="resolution-actions">${reviewable ? resolutionApprovalButtons(item) : ""}${reviewable ? `<button class="ghost-btn compact" data-review-resolution="${escapeHtml(item.id)}" data-action="request-changes">${t("requestChanges")}</button><button class="ghost-btn compact" data-review-resolution="${escapeHtml(item.id)}" data-action="reject">${t("reject")}</button>` : lifecycle}</div>
    </article>`;
  }).join("");
  root.querySelectorAll("[data-show-resolution]").forEach((button) => {
    button.addEventListener("click", () => selectResolution(button.dataset.showResolution).catch(showError));
  });
  root.querySelectorAll("[data-review-resolution]").forEach((button) => {
    button.addEventListener("click", () => reviewResolution(button.dataset.reviewResolution, button.dataset.action).catch(showError));
  });
}

async function selectResolution(resolutionId) {
  const [detail, reviews] = await Promise.all([
    adminApi(`/resolution-contributions/${encodeURIComponent(resolutionId)}`),
    adminApi(`/resolution-contributions/${encodeURIComponent(resolutionId)}/reviews`),
  ]);
  state.selectedResolution = detail.resolution_contribution;
  state.resolutionReviews = reviews.resolution_reviews || [];
  setAuditTarget("resolution_contribution", resolutionId);
  renderResolutionContributions();
  renderResolutionDetail();
}

async function reviewResolution(resolutionId, action) {
  const confirmed = window.confirm(`${t("resolutionReview")}: ${action}\n${resolutionId}`);
  if (!confirmed) return;
  const data = await adminApi(`/resolution-contributions/${encodeURIComponent(resolutionId)}/review`, {
    method: "POST",
    body: JSON.stringify({ action, reviewer: "web-ui", notes: t("reviewedFromInspector") }),
  });
  state.selectedResolution = data.resolution_contribution;
  const reviews = await adminApi(`/resolution-contributions/${encodeURIComponent(resolutionId)}/reviews`);
  state.resolutionReviews = reviews.resolution_reviews || [];
  await loadResolutionContributions();
  renderResolutionDetail();
}

function renderResolutionDetail() {
  const root = qs("#resolutionDetail");
  if (!root) return;
  const item = state.selectedResolution;
  if (!item) {
    root.innerHTML = `<div class="empty-detail">${t("noResolutions")}</div>`;
    return;
  }
  const validation = item.validation || {};
  const upload = item.preview?.upload_summary || {};
  const bundle = item.bundle || {};
  const reviewItems = state.resolutionReviews.length
    ? state.resolutionReviews.map((review) => `<li>${escapeHtml(review.action)} · ${escapeHtml(review.reviewer)} · ${escapeHtml(review.created_at)} · ${escapeHtml(review.evidence_strength)}</li>`).join("")
    : `<li>${escapeHtml(displayNone())}</li>`;
  root.innerHTML = `<div class="detail-head"><div><div class="resolution-title">${escapeHtml(item.title)}</div><div class="resolution-meta">${escapeHtml(item.status)} · ${escapeHtml(item.visibility)} · ${escapeHtml(item.digest)}</div></div></div>
    <div class="signal-grid">
      <div class="review-signal" data-valid="${validation.valid ? "valid" : "invalid"}"><div class="signal-head"><span>validation</span><strong>${validation.valid ? "valid" : "invalid"}</strong></div><div class="resolution-meta">${escapeHtml(validation.score_kind || "-")} · ${Number(validation.completeness_score || validation.proof_score || 0)}</div><ul>${(validation.errors || []).map((error) => `<li>${escapeHtml(error)}</li>`).join("") || `<li>${escapeHtml(displayNone())}</li>`}</ul></div>
      <div class="review-signal" data-valid="${(validation.sensitive_findings || []).length ? "blocked" : "valid"}"><div class="signal-head"><span>${t("privacyPreview")}</span><strong>${escapeHtml(item.visibility)}</strong></div><div class="resolution-meta">${escapeHtml(bundle.privacy?.redaction_status || "-")}</div><ul>${(validation.sensitive_findings || []).map((finding) => `<li>${escapeHtml(finding.path)} · ${escapeHtml(finding.kind)}</li>`).join("") || `<li>${escapeHtml(displayNone())}</li>`}</ul></div>
    </div>
    <div class="section-title">${t("privacyPreview")}</div>
    <pre class="code-box compact-code">${escapeHtml(JSON.stringify(upload, null, 2))}</pre>
    <div class="section-title">${t("proofChain")}</div>
    <pre class="code-box compact-code">${escapeHtml(JSON.stringify({ proof: bundle.proof || {}, evidence_artifacts: bundle.evidence_artifacts || [], provenance: bundle.provenance || {} }, null, 2))}</pre>
    <div class="section-title">${t("reviewHistory")}</div><ul class="audit-list">${reviewItems}</ul>`;
}

async function showContributionProtocol() {
  const protocol = await api("/contribution-protocol");
  state.selectedResolution = null;
  state.resolutionReviews = [];
  qs("#resolutionDetail").innerHTML = `<pre class="code-box">${escapeHtml(JSON.stringify(protocol, null, 2))}</pre>`;
}


function applyStaticLanguage() {
  document.documentElement.lang = state.language === "zh" ? "zh-CN" : "en";
  document.querySelectorAll("[data-i18n]").forEach((item) => {
    item.textContent = t(item.dataset.i18n);
  });
  document.querySelectorAll(".language").forEach((button) => {
    button.classList.toggle("active", button.dataset.lang === state.language);
  });
}

function rerenderLanguage() {
  applyStaticLanguage();
  renderMatches();
  renderGuidance();
  renderWorkflow();
  renderPlan();
  renderTrustScore();
  renderExecutionReports();
  renderWorkflowVersions();
  renderRollbackRequests();
  renderWorkflowPatches();
  renderPatchDetail();
  renderSubmissions();
  renderResolutionContributions();
  renderResolutionDetail();
  renderAuditLogs();
  renderCreatedApiKey();
  renderApiKeys();
  renderAgentKeyStatus();
  renderMcpConfig();
  renderGuardianPanel();
  checkHealth().catch(() => {});
}
function setLanguage(language) {
  if (!UI_TRANSLATIONS[language] || state.language === language) return;
  state.language = language;
  rerenderLanguage();
}
function bindEvents() {
  qs("#runQuery").addEventListener("click", () => runQuery().catch(showError));
  qs("#refreshWorkflow").addEventListener("click", () => state.selectedWorkflowId && loadWorkflow(state.selectedWorkflowId).catch(showError));
  qs("#planWorkflow").addEventListener("click", () => planWorkflow().catch(showError));
  qs("#reportSuccess").addEventListener("click", () => submitExecutionReport().catch(showError));
  qs("#refreshReports").addEventListener("click", () => Promise.all([loadTrustScore(), loadExecutionReports()]).catch(showError));
  qs("#runGuardianCheck").addEventListener("click", () => runGuardianReadOnlyCheck().catch((error) => {
    state.guardian.error = error.message;
    renderGuardianPanel();
  }));
  qs("#refreshGuardian").addEventListener("click", () => loadGuardianPanel().catch((error) => {
    state.guardian.error = error.message;
    renderGuardianPanel();
  }));
  qs("#submitPatch").addEventListener("click", () => submitWorkflowPatch().catch(showError));
  qs("#refreshPatches").addEventListener("click", () => loadWorkflowPatches().catch(showError));
  qs("#batchApprovePatches").addEventListener("click", () => batchReviewPatches("approve-public").catch(showError));
  qs("#batchRejectPatches").addEventListener("click", () => batchReviewPatches("reject").catch(showError));
  qs("#submitWorkflow").addEventListener("click", () => submitSelectedWorkflow().catch(showError));
  qs("#refreshSubmissions").addEventListener("click", () => loadSubmissions().catch(showError));
  qs("#refreshResolutions").addEventListener("click", () => loadResolutionContributions().catch(showError));
  qs("#showContributionProtocol").addEventListener("click", () => showContributionProtocol().catch(showError));
  qs("#refreshAuditLogs").addEventListener("click", () => loadAuditLogs().catch(showError));
  qs("#createApiKey").addEventListener("click", () => createWebApiKey().catch(showError));
  qs("#refreshApiKeys").addEventListener("click", () => loadApiKeys().catch(showError));
  qs("#testAgentKey").addEventListener("click", () => testAgentApiKey().catch((error) => {
    state.agentKeyStatus = { ok: false, error: error.message };
    renderAgentKeyStatus();
  }));
  qs("#agentApiKey").addEventListener("input", () => {
    state.agentKeyStatus = null;
    renderAgentKeyStatus();
    renderMcpConfig();
  });
  qs("#adminApiKey").addEventListener("change", () => Promise.all([loadApiKeys(), loadResolutionContributions(), loadGuardianPanel()]).catch(() => {}));
  document.querySelectorAll(".capability-row input").forEach((item) => item.addEventListener("change", () => planWorkflow().catch(showError)));
  document.querySelectorAll(".language").forEach((button) => {
    button.addEventListener("click", () => setLanguage(button.dataset.lang));
  });
  document.querySelectorAll(".mode").forEach((button) => {
    button.addEventListener("click", () => {
      state.mode = button.dataset.mode;
      document.body.classList.toggle("agent-mode", state.mode === "agent");
      document.querySelectorAll(".mode").forEach((item) => item.classList.toggle("active", item === button));
    });
  });
}
function showError(error) {
  qs("#plan").innerHTML = `<div class="plan-group"><h3>${t("error")}</h3><ul><li>${escapeHtml(error.message)}</li></ul></div>`;
}

async function boot() {
  bindEvents();
  applyStaticLanguage();
  renderPlan();
  renderGuardianPanel();
  await Promise.all([
    checkHealth(),
    loadManifest(),
    loadSubmissions(),
    loadResolutionContributions(),
    loadApiKeys(),
    loadGuardianPanel().catch((error) => {
      state.guardian.error = error.message;
      renderGuardianPanel();
    }),
  ]);
  await runQuery();
}

boot().catch(showError);
























