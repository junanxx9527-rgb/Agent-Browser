from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any


RiskLevel = str


@dataclass(slots=True)
class Environment:
    os: str | None = None
    os_version: str | None = None
    architecture: str | None = None
    shell: str | None = None
    tool: str | None = None
    tool_version: str | None = None
    runtime: str | None = None
    tags: list[str] = field(default_factory=list)
    attributes: dict[str, Any] = field(default_factory=dict)

    @classmethod
    def from_mapping(cls, value: dict[str, Any] | None) -> "Environment":
        if not value:
            return cls()
        tags = value.get("tags") or []
        return cls(
            os=value.get("os"),
            os_version=value.get("os_version"),
            architecture=value.get("architecture"),
            shell=value.get("shell"),
            tool=value.get("tool"),
            tool_version=value.get("tool_version"),
            runtime=value.get("runtime"),
            tags=[str(tag) for tag in tags],
            attributes=dict(value.get("attributes") or {}) if isinstance(value.get("attributes"), dict) else {},
        )


@dataclass(slots=True)
class Verification:
    command: str
    expected: str


@dataclass(slots=True)
class FixBranch:
    id: str
    title: str
    risk: RiskLevel
    evidence: list[str]
    steps: list[str]
    verify: list[Verification]


@dataclass(slots=True)
class Case:
    id: str
    title: str
    summary: str
    problem_fingerprints: list[str]
    environment: Environment
    branches: list[FixBranch]
    workflow_ids: list[str] = field(default_factory=list)
    tags: list[str] = field(default_factory=list)
    status: str = "draft"


@dataclass(slots=True)
class Query:
    text: str
    environment: Environment = field(default_factory=Environment)
    limit: int = 5


@dataclass(slots=True)
class Match:
    case: Case
    score: float
    matched_terms: list[str]
    ranking_signals: dict[str, Any] = field(default_factory=dict)


@dataclass(slots=True)
class ContributionDraft:
    title: str
    environment: Environment
    observed_error: str
    evidence: list[str]
    steps: list[str]
    verification: list[str]
    risk: RiskLevel
    redaction_notes: list[str]


@dataclass(slots=True)
class WorkflowNode:
    id: str
    type: str
    title: str
    intent: str
    inputs: list[str]
    commands: list[str]
    expected_evidence: list[str]
    risk: RiskLevel
    requires_user_confirmation: bool
    timeout_seconds: int
    success_criteria: list[str]
    failure_capture: list[str]
    privacy_notes: list[str]


@dataclass(slots=True)
class WorkflowEdge:
    id: str
    source_id: str
    target_id: str
    label: str
    condition_type: str
    condition: dict[str, Any]
    priority: int
    on_failure: bool = False
    owner_user_id: str | None = None


@dataclass(slots=True)
class WorkflowPolicy:
    auto_run_max_risk: RiskLevel = "read_only"
    require_confirmation_from: RiskLevel = "system_config"


@dataclass(slots=True)
class WorkflowGraph:
    id: str
    case_id: str
    title: str
    entry_node_id: str
    version: int
    visibility: str
    required_capabilities: list[str]
    default_policy: WorkflowPolicy
    nodes: list[WorkflowNode]
    edges: list[WorkflowEdge]


@dataclass(slots=True)
class WorkflowExecutionPlan:
    workflow_id: str
    entry_node_id: str
    auto_runnable_nodes: list[str]
    confirmation_required_nodes: list[str]
    blocked_nodes: list[str]
    notes: list[str]


@dataclass(slots=True)
class GuardianObservation:
    id: str
    host_id: str
    source: str
    collected_at: str
    metrics: dict[str, Any]
    capability_gaps: list[str] = field(default_factory=list)
    probe_results: list[dict[str, Any]] = field(default_factory=list)


@dataclass(slots=True)
class RiskIncident:
    id: str
    fingerprint: str
    host_id: str
    risk_type: str
    risk_class: str
    base_risk_class: str
    severity: str
    status: str
    confidence: float
    title: str
    summary: str
    evidence: list[dict[str, Any]]
    workflow_ids: list[str] = field(default_factory=list)
    first_seen_at: str = ""
    last_seen_at: str = ""
    occurrence_count: int = 1
    recurrence_count: int = 0
    previous_incident_id: str | None = None


@dataclass(slots=True)
class CommonnessAssessment:
    problem_id: str
    risk_class: str
    cohort_id: str
    cohort_selector: dict[str, Any]
    window_start: str | None
    window_end: str | None
    state: str
    eligible_subject_count: int
    affected_subject_count: int
    unaffected_subject_count: int
    affected_ratio: float
    prevalence_lower_bound: float
    prevalence_upper_bound: float
    previous_affected_ratio: float | None
    growth_percentage_points: float | None
    channel_counts: dict[str, int]
    channel_ratios: dict[str, float]
    channel_lower_bounds: dict[str, float]
    independent_channel_count: int
    direct_channel_count: int
    strong_proxy_channel_count: int
    recurrence_count: int
    resolved_episode_count: int
    recurrence_ratio: float | None
    recurrence_lower_bound: float | None
    privacy_suppressed: bool
    confidence: float
    is_common: bool
    reasons: list[str] = field(default_factory=list)


@dataclass(slots=True)
class ScreeningRecommendation:
    problem_id: str
    risk_class: str
    recommended: bool
    intensity: str
    assessment_state: str
    detector_id: str
    detector_version: str
    read_only: bool
    estimated_cost: str
    cooldown_hours: int
    expires_at: str | None
    reasons: list[str] = field(default_factory=list)

