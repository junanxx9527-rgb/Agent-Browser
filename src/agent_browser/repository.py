from __future__ import annotations

import json
import threading
import uuid
from dataclasses import asdict
from pathlib import Path
from typing import Any

from .database import connect, ensure_db, fetch_json_rows, replace_workflow_payload, utc_now
from .fingerprint import tokenize
from .models import (
    Case,
    ContributionDraft,
    Environment,
    FixBranch,
    Match,
    Query,
    Verification,
    WorkflowEdge,
    WorkflowExecutionPlan,
    WorkflowGraph,
    WorkflowNode,
    WorkflowPolicy,
)
from .redaction import redact_text
from .risk_scanner import scan_workflow
from .resolution import (
    BUNDLE_VERSION,
    build_resolution_guidance,
    bundle_digest,
    evidence_summaries,
    preview_resolution_bundle,
    semantic_resolution_fingerprint,
    validate_resolution_bundle,
)
from .workflow_validator import validate_workflow


ROOT = Path(__file__).resolve().parents[2]
DEFAULT_CASE_DIR = ROOT / "data" / "cases"
DEFAULT_WORKFLOW_DIR = ROOT / "data" / "workflows"
DEFAULT_RESOLUTION_DIR = ROOT / "data" / "resolutions"
DEFAULT_DRAFT_DIR = ROOT / "contributions" / "drafts"
RESOLUTION_MUTATION_LOCK = threading.RLock()

TRUST_LEVEL_WEIGHTS = {
    "structured": 0.0,
    "observed": 0.5,
    "validated": 1.0,
    "trusted": 1.5,
    "contested": -1.0,
}

RISK_ORDER = {
    "read_only": 0,
    "local_config": 1,
    "configuration_change": 1,
    "system_config": 2,
    "destructive": 3,
    "remote_execution": 4,
    "unknown": 99,
}

REVIEW_ACTION_STATUS = {
    "approve_private": "approved_private",
    "approve_public": "approved_public",
    "reject": "rejected",
    "request_changes": "needs_human_review",
}
RESOLUTION_REVIEW_ACTION_STATUS = {
    "approve_local": "published",
    "approve_private": "published",
    "approve_team": "published",
    "approve_public": "published",
    "reject": "rejected",
    "request_changes": "needs_changes",
    "deprecate": "deprecated",
    "retract": "retracted",
}
RESOLUTION_APPROVAL_VISIBILITY = {
    "approve_local": "local",
    "approve_private": "private",
    "approve_team": "team",
    "approve_public": "public",
}
VISIBILITY_RANK = {"local": 0, "private": 1, "team": 2, "public": 3}

PATCH_REVIEW_ACTION_STATUS = {
    "approve_private": "approved_private",
    "approve_public": "approved_public",
    "reject": "rejected",
    "request_changes": "needs_human_review",
}
PATCH_REVIEWABLE_STATUSES = {"pending_review", "needs_human_review"}
ROLLBACK_REQUEST_REVIEW_ACTION_STATUS = {
    "approve": "approved",
    "approve_public": "approved",
    "reject": "rejected",
    "request_changes": "needs_changes",
}
ROLLBACK_REQUEST_REVIEWABLE_STATUSES = {"pending_review", "needs_human_review", "needs_changes"}

EXECUTION_REPORT_STATUSES = {"success", "failure", "partial", "blocked"}
EXECUTION_STATUS_ALIASES = {
    "resolved": "success",
    "succeeded": "success",
    "failed": "failure",
}
TOKEN_BASELINE_KEYS = ("baseline_estimate", "baseline_tokens", "without_workflow")
TOKEN_ACTUAL_KEYS = ("actual_total", "actual_tokens", "after_workflow", "workflow_tokens", "tokens_used")
SUCCESS_EVIDENCE_TERMS = (
    "success",
    "succeeded",
    "resolved",
    "fixed",
    "verified",
    "passed",
    "no error",
    "no shellexecuteexw",
    "operation succeeded",
    "proxy_ports is []",
)
FAILURE_EVIDENCE_TERMS = (
    "failure",
    "failed",
    "error",
    "exception",
    "traceback",
    "still occurs",
    "not resolved",
    "blocked",
    "timeout",
    "denied",
)
FAILURE_REASON_RULES = (
    ("timeout", ("timeout", "timed out", "deadline")),
    ("permission_or_user_blocked", ("permission", "denied", "approval", "confirmation", "unauthorized", "forbidden")),
    ("environment_mismatch", ("not found", "missing", "unsupported", "version", "unavailable", "path not found")),
    ("verification_failed", ("verify", "verification", "assert", "expected", "still occurs", "not resolved")),
    ("command_error", ("exception", "traceback", "exit code", "command failed", "non-zero")),
)
PATCH_TYPES = {
    "add_environment_branch",
    "add_diagnosis",
    "add_verification",
    "modify_action",
    "clarify_condition",
    "deprecate_branch",
}


def load_cases(case_dir: Path = DEFAULT_CASE_DIR) -> list[Case]:
    with ensure_db(connect(), case_dir=case_dir) as conn:
        payloads = fetch_json_rows(conn, "SELECT payload_json FROM problem_cases ORDER BY title")
        workflow_rows = conn.execute("SELECT case_id, id FROM workflow_graphs ORDER BY id").fetchall()
    workflows_by_case: dict[str, list[str]] = {}
    for row in workflow_rows:
        workflows_by_case.setdefault(row["case_id"], []).append(row["id"])

    cases = [case_from_mapping(payload) for payload in payloads]
    for case in cases:
        if not case.workflow_ids:
            case.workflow_ids = sorted(workflows_by_case.get(case.id, []))
    return cases


def load_workflows(workflow_dir: Path = DEFAULT_WORKFLOW_DIR) -> list[WorkflowGraph]:
    with ensure_db(connect(), workflow_dir=workflow_dir) as conn:
        payloads = fetch_json_rows(conn, "SELECT payload_json FROM workflow_graphs ORDER BY title")
    return [workflow_from_mapping(payload) for payload in payloads]


def get_workflow(workflow_id: str, workflow_dir: Path = DEFAULT_WORKFLOW_DIR) -> WorkflowGraph | None:
    with ensure_db(connect(), workflow_dir=workflow_dir) as conn:
        rows = fetch_json_rows(conn, "SELECT payload_json FROM workflow_graphs WHERE id = ?", (workflow_id,))
    return workflow_from_mapping(rows[0]) if rows else None


def get_workflows_for_case(case_id: str, workflow_dir: Path = DEFAULT_WORKFLOW_DIR) -> list[WorkflowGraph]:
    with ensure_db(connect(), workflow_dir=workflow_dir) as conn:
        payloads = fetch_json_rows(conn, "SELECT payload_json FROM workflow_graphs WHERE case_id = ? ORDER BY title", (case_id,))
    return [workflow_from_mapping(payload) for payload in payloads]


def case_from_mapping(payload: dict[str, Any]) -> Case:
    branches = []
    for branch in payload.get("branches", []):
        branches.append(
            FixBranch(
                id=branch["id"],
                title=branch["title"],
                risk=branch["risk"],
                evidence=[str(item) for item in branch.get("evidence", [])],
                steps=[str(item) for item in branch.get("steps", [])],
                verify=[
                    Verification(command=item["command"], expected=item["expected"])
                    for item in branch.get("verify", [])
                ],
            )
        )
    return Case(
        id=payload["id"],
        title=payload["title"],
        summary=payload["summary"],
        problem_fingerprints=[str(item) for item in payload.get("problem_fingerprints", [])],
        environment=Environment.from_mapping(payload.get("environment")),
        branches=branches,
        workflow_ids=[str(item) for item in payload.get("workflow_ids", [])],
        tags=[str(item) for item in payload.get("tags", [])],
        status=payload.get("status", "draft"),
    )


def workflow_from_mapping(payload: dict[str, Any]) -> WorkflowGraph:
    policy_payload = payload.get("default_policy") or {}
    nodes = [
        WorkflowNode(
            id=str(item["id"]),
            type=str(item["type"]),
            title=str(item["title"]),
            intent=str(item.get("intent", "")),
            inputs=[str(value) for value in item.get("inputs", [])],
            commands=[str(value) for value in item.get("commands", [])],
            expected_evidence=[str(value) for value in item.get("expected_evidence", [])],
            risk=str(item.get("risk", "unknown")),
            requires_user_confirmation=bool(item.get("requires_user_confirmation", True)),
            timeout_seconds=int(item.get("timeout_seconds", 0)),
            success_criteria=[str(value) for value in item.get("success_criteria", [])],
            failure_capture=[str(value) for value in item.get("failure_capture", [])],
            privacy_notes=[str(value) for value in item.get("privacy_notes", [])],
        )
        for item in payload.get("nodes", [])
    ]
    edges = [
        WorkflowEdge(
            id=str(item["id"]),
            source_id=str(item["source_id"]),
            target_id=str(item["target_id"]),
            label=str(item.get("label", "")),
            condition_type=str(item.get("condition_type", "always")),
            condition=dict(item.get("condition") or {}),
            priority=int(item.get("priority", 0)),
            on_failure=bool(item.get("on_failure", False)),
            owner_user_id=item.get("owner_user_id"),
        )
        for item in payload.get("edges", [])
    ]
    return WorkflowGraph(
        id=str(payload["id"]),
        case_id=str(payload["case_id"]),
        title=str(payload["title"]),
        entry_node_id=str(payload["entry_node_id"]),
        version=int(payload.get("version", 1)),
        visibility=str(payload.get("visibility", "public")),
        required_capabilities=[str(value) for value in payload.get("required_capabilities", [])],
        default_policy=WorkflowPolicy(
            auto_run_max_risk=str(policy_payload.get("auto_run_max_risk", "read_only")),
            require_confirmation_from=str(policy_payload.get("require_confirmation_from", "system_config")),
        ),
        nodes=nodes,
        edges=edges,
    )


def query_environment_terms(environment: Environment) -> set[str]:
    terms = {str(tag).casefold() for tag in environment.tags if str(tag).strip()}
    for value in (
        environment.os,
        environment.os_version,
        environment.architecture,
        environment.shell,
        environment.tool,
        environment.tool_version,
        environment.runtime,
        *environment.attributes.values(),
    ):
        if value:
            terms.add(str(value).casefold())
    return terms


def case_search_terms(case: Case) -> set[str]:
    haystack = " ".join(
        [
            case.title,
            case.summary,
            " ".join(case.problem_fingerprints),
            " ".join(case.tags),
            case.environment.os or "",
            case.environment.os_version or "",
            case.environment.architecture or "",
            case.environment.shell or "",
            case.environment.tool or "",
            case.environment.tool_version or "",
            case.environment.runtime or "",
            " ".join(str(value) for value in case.environment.attributes.values()),
        ]
    )
    return set(tokenize(haystack))


def error_like_terms(terms: set[str]) -> set[str]:
    return {term for term in terms if any(char.isdigit() for char in term) or "error" in term or "exception" in term}


def load_workflow_trust_signals(workflow_ids: set[str]) -> dict[str, dict[str, Any]]:
    if not workflow_ids:
        return {}
    placeholders = ",".join("?" for _ in workflow_ids)
    with ensure_db(connect()) as conn:
        rows = conn.execute(
            f"SELECT * FROM trust_scores WHERE workflow_id IN ({placeholders})",
            tuple(sorted(workflow_ids)),
        ).fetchall()
    signals: dict[str, dict[str, Any]] = {}
    for row in rows:
        trust_level = str(row["trust_level"] or "structured")
        success_count = int(row["success_count"] or 0)
        failure_count = int(row["failure_count"] or 0)
        evidence_pending_count = int(row["evidence_pending_count"] or 0) if "evidence_pending_count" in row.keys() else 0
        score = TRUST_LEVEL_WEIGHTS.get(trust_level, 0.0)
        score += min(1.0, success_count * 0.2)
        score -= min(1.0, failure_count * 0.25)
        score -= min(0.5, evidence_pending_count * 0.1)
        signals[row["workflow_id"]] = {
            "workflow_id": row["workflow_id"],
            "trust_level": trust_level,
            "success_count": success_count,
            "failure_count": failure_count,
            "evidence_pending_count": evidence_pending_count,
            "score": round(score, 3),
        }
    return signals


def best_case_trust_signal(workflow_ids: list[str], trust_signals: dict[str, dict[str, Any]]) -> dict[str, Any]:
    candidates = [trust_signals[workflow_id] for workflow_id in workflow_ids if workflow_id in trust_signals]
    if not candidates:
        return {
            "workflow_id": None,
            "trust_level": "structured",
            "success_count": 0,
            "failure_count": 0,
            "evidence_pending_count": 0,
            "score": 0.0,
        }
    return max(candidates, key=lambda item: (float(item["score"]), int(item["success_count"]), -int(item["failure_count"])))


def environment_mismatches(query_environment: Environment, case_environment: Environment) -> list[str]:
    mismatches: list[str] = []
    for field in ("os", "os_version", "architecture", "shell", "tool", "tool_version", "runtime"):
        query_value = getattr(query_environment, field)
        case_value = getattr(case_environment, field)
        if query_value and case_value and not values_compatible(query_value, case_value):
            mismatches.append(field)
    for key, query_value in query_environment.attributes.items():
        case_value = case_environment.attributes.get(key)
        if query_value is not None and case_value is not None and not values_compatible(query_value, case_value):
            mismatches.append(f"attributes.{key}")
    return mismatches


def values_compatible(left: Any, right: Any) -> bool:
    left_text = str(left).strip().casefold()
    right_text = str(right).strip().casefold()
    return left_text == right_text or left_text in right_text or right_text in left_text


def find_matches(query: Query, cases: list[Case]) -> list[Match]:
    query_terms = set(tokenize(query.text))
    query_error_terms = error_like_terms(query_terms)
    env_terms = query_environment_terms(query.environment)
    all_workflow_ids = {workflow_id for case in cases for workflow_id in case.workflow_ids}
    trust_signals = load_workflow_trust_signals(all_workflow_ids)

    matches: list[Match] = []
    for case in cases:
        case_terms = case_search_terms(case)
        matched = sorted(query_terms & case_terms)
        matched_error_terms = sorted(query_error_terms & case_terms)
        case_env_terms = query_environment_terms(case.environment)
        env_overlap = sorted(env_terms & case_env_terms)
        mismatches = environment_mismatches(query.environment, case.environment)

        term_score = float(len(matched))
        error_score = 1.5 * len(matched_error_terms)
        environment_score = 0.75 * len(env_overlap) - (1.25 * len(mismatches))
        fingerprint_score = 0.0
        if query_terms and case.problem_fingerprints:
            for fingerprint in case.problem_fingerprints:
                if fingerprint.casefold() in query.text.casefold():
                    fingerprint_score += 3.0
                    matched.append(fingerprint)
        trust_signal = best_case_trust_signal(case.workflow_ids, trust_signals)
        trust_score = float(trust_signal["score"])
        score = term_score + error_score + environment_score + fingerprint_score + trust_score

        if score > 0:
            ranking_signals = {
                "term_score": round(term_score, 3),
                "error_code_score": round(error_score, 3),
                "environment_score": round(environment_score, 3),
                "fingerprint_score": round(fingerprint_score, 3),
                "workflow_trust_score": round(trust_score, 3),
                "trust_level": trust_signal["trust_level"],
                "trusted_workflow_id": trust_signal["workflow_id"],
                "success_count": trust_signal["success_count"],
                "failure_count": trust_signal["failure_count"],
                "evidence_pending_count": trust_signal["evidence_pending_count"],
                "environment_overlap": env_overlap,
                "environment_mismatch": mismatches,
                "matched_error_terms": matched_error_terms,
            }
            matches.append(
                Match(
                    case=case,
                    score=round(score, 3),
                    matched_terms=sorted(set(matched + env_overlap)),
                    ranking_signals=ranking_signals,
                )
            )
    matches.sort(key=lambda item: (item.score, item.ranking_signals.get("workflow_trust_score", 0.0)), reverse=True)
    return matches[: query.limit]

def build_execution_plan(
    workflow: WorkflowGraph,
    agent_capabilities: list[str] | None = None,
    auto_run_max_risk: str | None = None,
) -> WorkflowExecutionPlan:
    capabilities = set(agent_capabilities or [])
    risk_limit = RISK_ORDER.get(auto_run_max_risk or workflow.default_policy.auto_run_max_risk, 0)
    auto_runnable: list[str] = []
    confirmation_required: list[str] = []
    blocked: list[str] = []
    notes: list[str] = []

    missing_capabilities = sorted(set(workflow.required_capabilities) - capabilities)
    if missing_capabilities:
        notes.append("Agent did not declare required capabilities: " + ", ".join(missing_capabilities))

    for node in workflow.nodes:
        node_risk = RISK_ORDER.get(node.risk, RISK_ORDER["unknown"])
        if node.commands and missing_capabilities:
            blocked.append(node.id)
            continue
        if node.requires_user_confirmation or node_risk > risk_limit:
            confirmation_required.append(node.id)
            continue
        auto_runnable.append(node.id)

    return WorkflowExecutionPlan(
        workflow_id=workflow.id,
        entry_node_id=workflow.entry_node_id,
        auto_runnable_nodes=auto_runnable,
        confirmation_required_nodes=confirmation_required,
        blocked_nodes=blocked,
        notes=notes,
    )


def create_submission(payload: dict[str, Any]) -> dict[str, Any]:
    workflow_payload = payload.get("workflow") or payload.get("workflow_graph")
    if not isinstance(workflow_payload, dict):
        raise ValueError("submission requires workflow object")

    problem_case_payload = payload.get("problem_case") if isinstance(payload.get("problem_case"), dict) else None
    validation = validate_workflow(workflow_payload)
    risk_scan = scan_workflow(workflow_payload)
    status = submission_status(validation, risk_scan)
    submission_id = str(uuid.uuid4())
    now = utc_now()
    title = str(payload.get("title") or workflow_payload.get("title") or "Untitled workflow submission")
    environment = payload.get("environment") if isinstance(payload.get("environment"), dict) else {}
    evidence = payload.get("evidence") if isinstance(payload.get("evidence"), list) else []
    source_resolution_id = str(payload.get("source_resolution_id") or "").strip() or None

    record = {
        "id": submission_id,
        "source_resolution_id": source_resolution_id,
        "status": status,
        "title": title,
        "submitter": payload.get("submitter"),
        "problem_case_id": (problem_case_payload or {}).get("id") or workflow_payload.get("case_id"),
        "workflow_id": workflow_payload.get("id"),
        "environment": environment,
        "problem_case": problem_case_payload,
        "workflow": workflow_payload,
        "evidence": evidence,
        "validation": validation,
        "risk_scan": risk_scan,
        "created_at": now,
        "updated_at": now,
    }

    with ensure_db(connect()) as conn:
        if source_resolution_id:
            existing = conn.execute("SELECT * FROM submissions WHERE source_resolution_id = ?", (source_resolution_id,)).fetchone()
            if existing:
                duplicate = submission_from_row(existing)
                duplicate["duplicate"] = True
                return duplicate
        conn.execute(
            """
            INSERT INTO submissions(
                id, source_resolution_id, status, title, submitter, problem_case_id, workflow_id, environment_json,
                problem_case_json, workflow_json, evidence_json, validation_json, risk_scan_json,
                created_at, updated_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                record["id"],
                record["source_resolution_id"],
                record["status"],
                record["title"],
                record["submitter"],
                record["problem_case_id"],
                record["workflow_id"],
                json.dumps(record["environment"], ensure_ascii=False),
                json.dumps(record["problem_case"], ensure_ascii=False),
                json.dumps(record["workflow"], ensure_ascii=False),
                json.dumps(record["evidence"], ensure_ascii=False),
                json.dumps(record["validation"], ensure_ascii=False),
                json.dumps(record["risk_scan"], ensure_ascii=False),
                record["created_at"],
                record["updated_at"],
            ),
        )
        conn.commit()
    return record


def submission_status(validation: dict[str, Any], risk_scan: dict[str, Any]) -> str:
    if not validation.get("valid"):
        return "rejected"
    if risk_scan.get("status") in {"review_required", "blocked"}:
        return "needs_human_review"
    return "pending_review"


def publish_submission_candidate(
    conn: Any,
    submission: dict[str, Any],
    *,
    reviewer: str,
    visibility: str,
    now: str,
) -> dict[str, Any]:
    workflow_payload = submission.get("workflow")
    if not isinstance(workflow_payload, dict):
        raise ValueError("approved submission does not contain a workflow")
    workflow_payload = dict(workflow_payload)
    workflow_id = str(workflow_payload.get("id") or "")
    case_id = str(workflow_payload.get("case_id") or "")
    if not workflow_id or not case_id:
        raise ValueError("approved workflow requires id and case_id")

    problem_case = submission.get("problem_case") if isinstance(submission.get("problem_case"), dict) else None
    existing_case = conn.execute("SELECT id FROM problem_cases WHERE id = ?", (case_id,)).fetchone()
    if not existing_case:
        if not problem_case or str(problem_case.get("id") or "") != case_id:
            raise ValueError("new workflow approval requires a matching problem_case when case_id is not canonical")
        case_payload = dict(problem_case)
        case_payload["status"] = "published" if visibility == "public" else "private"
        conn.execute(
            """
            INSERT INTO problem_cases(id, title, status, payload_json, created_at, updated_at)
            VALUES (?, ?, ?, ?, ?, ?)
            """,
            (
                case_id,
                str(case_payload.get("title") or case_id),
                case_payload["status"],
                json.dumps(case_payload, ensure_ascii=False),
                now,
                now,
            ),
        )

    workflow_payload["visibility"] = visibility
    existing_workflow = conn.execute("SELECT payload_json FROM workflow_graphs WHERE id = ?", (workflow_id,)).fetchone()
    if existing_workflow:
        canonical = asdict(workflow_from_mapping(json.loads(existing_workflow["payload_json"])))
        candidate = asdict(workflow_from_mapping(workflow_payload))
        if canonical != candidate:
            raise ValueError("workflow id already exists with different content; submit a workflow_patch instead")
        return {"workflow_id": workflow_id, "created": False, "version_id": None, "version": int(candidate.get("version", 1))}

    replace_workflow_payload(conn, workflow_payload, now=now)
    version_id = insert_workflow_version(
        conn,
        workflow_id=workflow_id,
        payload=workflow_payload,
        source_type="submission",
        source_id=submission["id"],
        actor=reviewer,
        validation=submission["validation"],
        risk_scan=submission["risk_scan"],
        created_at=now,
    )
    return {
        "workflow_id": workflow_id,
        "created": True,
        "version_id": version_id,
        "version": int(workflow_payload.get("version", 1)),
    }


def sync_linked_resolution_review(
    conn: Any,
    *,
    linked_object_type: str,
    linked_object_id: str,
    action: str,
    reviewer: str,
    notes: str,
    now: str,
) -> None:
    row = conn.execute(
        "SELECT * FROM resolution_contributions WHERE linked_object_type = ? AND linked_object_id = ?",
        (linked_object_type, linked_object_id),
    ).fetchone()
    if not row:
        return
    contribution = resolution_contribution_from_row(row)
    previous_status = contribution["status"]
    if action.startswith("approve"):
        visibility = "public" if action == "approve_public" else "private"
        requested_visibility = str(contribution.get("visibility") or "local")
        if VISIBILITY_RANK[visibility] > VISIBILITY_RANK.get(requested_visibility, 0):
            raise ValueError("linked review cannot publish more broadly than the Resolution consent scope")
        conn.execute(
            """
            UPDATE resolution_contributions
            SET status = 'published', visibility = ?, reviewer = ?, review_notes = ?,
                reviewed_at = ?, published_at = ?, last_verified_at = ?, updated_at = ?
            WHERE id = ?
            """,
            (visibility, reviewer, notes, now, now, now, now, contribution["id"]),
        )
        contribution["visibility"] = visibility
        _upsert_published_knowledge(
            conn,
            contribution,
            visibility=visibility,
            reviewer=reviewer,
            notes=notes,
            evidence_strength="reviewed",
            now=now,
        )
    else:
        status = "rejected" if action == "reject" else "needs_changes"
        conn.execute(
            """
            UPDATE resolution_contributions
            SET status = ?, reviewer = ?, review_notes = ?, reviewed_at = ?, updated_at = ?
            WHERE id = ?
            """,
            (status, reviewer, notes, now, now, contribution["id"]),
        )
    new_status = "published" if action.startswith("approve") else ("rejected" if action == "reject" else "needs_changes")
    review_id = str(uuid.uuid4())
    conn.execute(
        """
        INSERT INTO resolution_reviews(
            id, contribution_id, action, previous_status, new_status,
            reviewer, notes, evidence_strength, created_at
        ) VALUES (?, ?, ?, ?, ?, ?, ?, 'reviewed', ?)
        """,
        (review_id, contribution["id"], action, previous_status, new_status, reviewer, notes, now),
    )
    insert_audit_log(
        conn,
        actor=reviewer,
        action=f"resolution.linked_{action}",
        target_type="resolution_contribution",
        target_id=contribution["id"],
        payload={
            "linked_object_type": linked_object_type,
            "linked_object_id": linked_object_id,
            "previous_status": previous_status,
            "new_status": new_status,
        },
        created_at=now,
    )


def review_submission(submission_id: str, payload: dict[str, Any]) -> dict[str, Any] | None:
    action = str(payload.get("action", "")).strip().casefold().replace("-", "_")
    if action not in REVIEW_ACTION_STATUS:
        allowed = ", ".join(sorted(REVIEW_ACTION_STATUS))
        raise ValueError(f"unsupported review action '{action}'; allowed: {allowed}")

    reviewer = str(payload.get("reviewer") or payload.get("actor") or "local-reviewer")
    notes = str(payload.get("notes") or "")
    now = utc_now()

    with ensure_db(connect()) as conn:
        row = conn.execute("SELECT * FROM submissions WHERE id = ?", (submission_id,)).fetchone()
        if not row:
            return None
        submission = submission_from_row(row)
        if action.startswith("approve"):
            if not submission["validation"].get("valid"):
                raise ValueError("invalid workflow submissions cannot be approved")
            if submission["risk_scan"].get("status") == "blocked":
                raise ValueError("blocked risk scan submissions cannot be approved")

        previous_status = submission["status"]
        new_status = REVIEW_ACTION_STATUS[action]
        publication = None
        if action.startswith("approve"):
            visibility = "public" if action == "approve_public" else "private"
            publication = publish_submission_candidate(
                conn,
                submission,
                reviewer=reviewer,
                visibility=visibility,
                now=now,
            )
        conn.execute(
            "UPDATE submissions SET status = ?, updated_at = ? WHERE id = ?",
            (new_status, now, submission_id),
        )
        audit_log_id = insert_audit_log(
            conn,
            actor=reviewer,
            action=f"submission.{action}",
            target_type="submission",
            target_id=submission_id,
            payload={
                "previous_status": previous_status,
                "new_status": new_status,
                "notes": notes,
            },
            created_at=now,
        )
        if not payload.get("_skip_resolution_sync"):
            sync_linked_resolution_review(
                conn,
                linked_object_type="submission",
                linked_object_id=submission_id,
                action=action,
                reviewer=reviewer,
                notes=notes,
                now=now,
            )
        conn.commit()
        updated = conn.execute("SELECT * FROM submissions WHERE id = ?", (submission_id,)).fetchone()

    reviewed = submission_from_row(updated)
    reviewed["review"] = {
        "action": action,
        "reviewer": reviewer,
        "notes": notes,
        "audit_log_id": audit_log_id,
        "reviewed_at": now,
    }
    return reviewed


def insert_audit_log(
    conn: Any,
    actor: str | None,
    action: str,
    target_type: str,
    target_id: str,
    payload: dict[str, Any],
    created_at: str | None = None,
) -> str:
    audit_log_id = str(uuid.uuid4())
    conn.execute(
        """
        INSERT INTO audit_logs(id, actor, action, target_type, target_id, payload_json, created_at)
        VALUES (?, ?, ?, ?, ?, ?, ?)
        """,
        (
            audit_log_id,
            actor,
            action,
            target_type,
            target_id,
            json.dumps(payload, ensure_ascii=False),
            created_at or utc_now(),
        ),
    )
    return audit_log_id


def list_audit_logs(target_type: str | None = None, target_id: str | None = None, limit: int = 50) -> list[dict[str, Any]]:
    clauses: list[str] = []
    params: list[Any] = []
    if target_type:
        clauses.append("target_type = ?")
        params.append(target_type)
    if target_id:
        clauses.append("target_id = ?")
        params.append(target_id)
    where = f" WHERE {' AND '.join(clauses)}" if clauses else ""
    with ensure_db(connect()) as conn:
        rows = conn.execute(
            f"SELECT * FROM audit_logs{where} ORDER BY created_at DESC LIMIT ?",
            (*params, max(1, min(int(limit), 500))),
        ).fetchall()
    return [audit_log_from_row(row) for row in rows]


def audit_log_from_row(row: Any) -> dict[str, Any]:
    return {
        "id": row["id"],
        "actor": row["actor"],
        "action": row["action"],
        "target_type": row["target_type"],
        "target_id": row["target_id"],
        "payload": json.loads(row["payload_json"] or "{}"),
        "created_at": row["created_at"],
    }


def get_submission(submission_id: str) -> dict[str, Any] | None:
    with ensure_db(connect()) as conn:
        row = conn.execute("SELECT * FROM submissions WHERE id = ?", (submission_id,)).fetchone()
    return submission_from_row(row) if row else None


def list_submissions(status: str | None = None) -> list[dict[str, Any]]:
    with ensure_db(connect()) as conn:
        if status:
            rows = conn.execute("SELECT * FROM submissions WHERE status = ? ORDER BY created_at DESC", (status,)).fetchall()
        else:
            rows = conn.execute("SELECT * FROM submissions ORDER BY created_at DESC").fetchall()
    return [submission_from_row(row) for row in rows]


def submission_from_row(row: Any) -> dict[str, Any]:
    return {
        "id": row["id"],
        "source_resolution_id": row["source_resolution_id"],
        "status": row["status"],
        "title": row["title"],
        "submitter": row["submitter"],
        "problem_case_id": row["problem_case_id"],
        "workflow_id": row["workflow_id"],
        "environment": json.loads(row["environment_json"] or "{}"),
        "problem_case": json.loads(row["problem_case_json"] or "null"),
        "workflow": json.loads(row["workflow_json"] or "null"),
        "evidence": json.loads(row["evidence_json"] or "[]"),
        "validation": json.loads(row["validation_json"]),
        "risk_scan": json.loads(row["risk_scan_json"]),
        "created_at": row["created_at"],
        "updated_at": row["updated_at"],
    }


def list_from_payload(payload: dict[str, Any], key: str) -> list[Any]:
    value = payload.get(key)
    return value if isinstance(value, list) else []


def dict_from_payload(payload: dict[str, Any], key: str) -> dict[str, Any]:
    value = payload.get(key)
    return value if isinstance(value, dict) else {}


def redact_evidence_items(items: list[Any]) -> tuple[list[str], list[str]]:
    redacted_items: list[str] = []
    notes: list[str] = []
    for item in items:
        redacted, item_notes = redact_text(str(item))
        redacted_items.append(redacted)
        notes.extend(item_notes)
    return redacted_items, sorted(set(notes))


def validate_patch_structure(base_workflow: WorkflowGraph, patch: dict[str, Any]) -> dict[str, Any]:
    errors: list[str] = []
    warnings: list[str] = []
    patch_type = str(patch.get("patch_type") or "").strip()
    change_summary = str(patch.get("change_summary") or patch.get("summary") or "").strip()
    new_nodes = list_from_payload(patch, "new_nodes")
    updated_nodes = list_from_payload(patch, "updated_nodes")
    removed_node_ids = [str(item) for item in list_from_payload(patch, "removed_node_ids")]
    new_edges = list_from_payload(patch, "new_edges")
    updated_edges = list_from_payload(patch, "updated_edges")
    removed_edge_ids = [str(item) for item in list_from_payload(patch, "removed_edge_ids")]

    if not patch_type:
        errors.append("patch_type is required")
    elif patch_type not in PATCH_TYPES:
        warnings.append(f"patch_type '{patch_type}' is not in the known patch type list")
    if not change_summary:
        errors.append("change_summary is required")
    if not any([new_nodes, updated_nodes, removed_node_ids, new_edges, updated_edges, removed_edge_ids]):
        errors.append("patch must include at least one node or edge change")

    base_node_ids = {node.id for node in base_workflow.nodes}
    base_edge_ids = {edge.id for edge in base_workflow.edges}
    patch_node_ids = {str(node.get("id")) for node in new_nodes + updated_nodes if isinstance(node, dict) and node.get("id")}

    for node in new_nodes:
        if not isinstance(node, dict):
            errors.append("new_nodes items must be objects")
            continue
        node_id = str(node.get("id") or "")
        if not node_id:
            errors.append("new node id is required")
        elif node_id in base_node_ids:
            errors.append(f"new node '{node_id}' already exists in base workflow")
        if not node.get("type"):
            errors.append(f"new node '{node_id or '<missing>'}' is missing type")
        if node.get("commands") and node.get("risk", "unknown") == "unknown":
            errors.append(f"new node '{node_id or '<missing>'}' has commands but unknown risk")
        if node.get("type") == "action" and not node.get("success_criteria"):
            errors.append(f"new action node '{node_id or '<missing>'}' must define success_criteria")

    for node in updated_nodes:
        if not isinstance(node, dict):
            errors.append("updated_nodes items must be objects")
            continue
        node_id = str(node.get("id") or "")
        if not node_id:
            errors.append("updated node id is required")
        elif node_id not in base_node_ids:
            errors.append(f"updated node '{node_id}' does not exist in base workflow")

    for node_id in removed_node_ids:
        if node_id not in base_node_ids:
            errors.append(f"removed node '{node_id}' does not exist in base workflow")

    available_node_ids = base_node_ids | {node_id for node_id in patch_node_ids if node_id != "None"}
    for edge in new_edges:
        if not isinstance(edge, dict):
            errors.append("new_edges items must be objects")
            continue
        edge_id = str(edge.get("id") or "")
        source_id = str(edge.get("source_id") or "")
        target_id = str(edge.get("target_id") or "")
        if not edge_id:
            errors.append("new edge id is required")
        elif edge_id in base_edge_ids:
            errors.append(f"new edge '{edge_id}' already exists in base workflow")
        if source_id not in available_node_ids:
            errors.append(f"new edge '{edge_id or '<missing>'}' source_id '{source_id}' does not exist")
        if target_id not in available_node_ids:
            errors.append(f"new edge '{edge_id or '<missing>'}' target_id '{target_id}' does not exist")
        if not edge.get("condition_type"):
            warnings.append(f"new edge '{edge_id or '<missing>'}' should define condition_type")

    for edge in updated_edges:
        if not isinstance(edge, dict):
            errors.append("updated_edges items must be objects")
            continue
        edge_id = str(edge.get("id") or "")
        if not edge_id:
            errors.append("updated edge id is required")
        elif edge_id not in base_edge_ids:
            errors.append(f"updated edge '{edge_id}' does not exist in base workflow")

    for edge_id in removed_edge_ids:
        if edge_id not in base_edge_ids:
            errors.append(f"removed edge '{edge_id}' does not exist in base workflow")

    if patch_type == "add_environment_branch":
        environment = dict_from_payload(patch, "environment") or dict_from_payload(patch, "applicable_environment")
        env_values = [environment.get("os"), environment.get("shell"), environment.get("tool"), *(environment.get("tags") or [])]
        if not any(str(value).strip() for value in env_values if value is not None):
            warnings.append("add_environment_branch patches should describe applicable_environment")

    score = 100
    score -= 20 * len(errors)
    score -= 5 * len(warnings)
    score = max(0, min(100, score))
    return {"valid": not errors, "errors": errors, "warnings": warnings, "score": score}


def canonical_condition(value: Any) -> str:
    return json.dumps(value if isinstance(value, dict) else {}, sort_keys=True, ensure_ascii=False)


def normalized_semantic_term(value: Any) -> str:
    return " ".join(str(value).strip().casefold().split())


def condition_terms(value: Any, negative: bool = False) -> tuple[set[str], set[str]]:
    positive_terms: set[str] = set()
    negative_terms: set[str] = set()
    if isinstance(value, dict):
        for key, child in value.items():
            key_negative = normalized_semantic_term(key) in {"not", "none", "absent", "without", "exclude", "excludes"}
            child_positive, child_negative = condition_terms(child, negative=negative or key_negative)
            positive_terms.update(child_positive)
            negative_terms.update(child_negative)
        return positive_terms, negative_terms
    if isinstance(value, list):
        for child in value:
            child_positive, child_negative = condition_terms(child, negative=negative)
            positive_terms.update(child_positive)
            negative_terms.update(child_negative)
        return positive_terms, negative_terms
    term = normalized_semantic_term(value)
    if not term:
        return positive_terms, negative_terms
    if term.startswith("not:"):
        term = normalized_semantic_term(term.removeprefix("not:"))
        negative = True
    if term:
        (negative_terms if negative else positive_terms).add(term)
    return positive_terms, negative_terms


def text_terms(*values: Any) -> set[str]:
    terms: set[str] = set()
    for value in values:
        if isinstance(value, list):
            terms.update(text_terms(*value))
            continue
        if isinstance(value, dict):
            terms.update(text_terms(*value.values()))
            continue
        normalized = normalized_semantic_term(value)
        if normalized:
            terms.add(normalized)
    return terms


def semantic_node_text(node: WorkflowNode | dict[str, Any] | None) -> set[str]:
    if node is None:
        return set()
    if isinstance(node, WorkflowNode):
        return text_terms(node.id, node.type, node.title, node.intent, node.inputs, node.expected_evidence, node.success_criteria)
    return text_terms(
        node.get("id"),
        node.get("type"),
        node.get("title"),
        node.get("intent"),
        node.get("inputs"),
        node.get("expected_evidence"),
        node.get("success_criteria"),
    )


def semantic_node_risk(node: WorkflowNode | dict[str, Any] | None) -> str:
    if node is None:
        return "unknown"
    if isinstance(node, WorkflowNode):
        return node.risk
    return str(node.get("risk") or "unknown")


def semantic_node_type(node: WorkflowNode | dict[str, Any] | None) -> str:
    if node is None:
        return ""
    if isinstance(node, WorkflowNode):
        return node.type
    return str(node.get("type") or "")


def patched_edge_payload(edge_patch: dict[str, Any], base_edges_by_id: dict[str, WorkflowEdge]) -> dict[str, Any]:
    edge_id = str(edge_patch.get("id") or "")
    base_edge = base_edges_by_id.get(edge_id)
    if not base_edge:
        return edge_patch
    return {
        "id": edge_id,
        "source_id": edge_patch.get("source_id", base_edge.source_id),
        "target_id": edge_patch.get("target_id", base_edge.target_id),
        "label": edge_patch.get("label", base_edge.label),
        "condition_type": edge_patch.get("condition_type", base_edge.condition_type),
        "condition": edge_patch.get("condition", base_edge.condition),
        "priority": edge_patch.get("priority", base_edge.priority),
        "on_failure": edge_patch.get("on_failure", base_edge.on_failure),
    }

def patch_semantic_report(base_workflow: WorkflowGraph, patch: dict[str, Any]) -> dict[str, Any]:
    errors: list[str] = []
    warnings: list[str] = []
    removed_node_ids = {str(item) for item in list_from_payload(patch, "removed_node_ids")}
    removed_edge_ids = {str(item) for item in list_from_payload(patch, "removed_edge_ids")}
    new_edges = [edge for edge in list_from_payload(patch, "new_edges") if isinstance(edge, dict)]
    updated_edges = [edge for edge in list_from_payload(patch, "updated_edges") if isinstance(edge, dict)]
    new_nodes_by_id = {str(node.get("id")): node for node in list_from_payload(patch, "new_nodes") if isinstance(node, dict) and node.get("id")}
    updated_nodes_by_id = {str(node.get("id")): node for node in list_from_payload(patch, "updated_nodes") if isinstance(node, dict) and node.get("id")}
    base_nodes_by_id = {node.id: node for node in base_workflow.nodes}
    base_edges_by_id = {edge.id: edge for edge in base_workflow.edges}
    candidate_nodes_by_id: dict[str, WorkflowNode | dict[str, Any]] = {
        **base_nodes_by_id,
        **updated_nodes_by_id,
        **new_nodes_by_id,
    }

    if base_workflow.entry_node_id in removed_node_ids:
        errors.append("patch removes the workflow entry node")

    for node_id in sorted(removed_node_ids):
        dangling_edges = [
            edge.id
            for edge in base_workflow.edges
            if edge.id not in removed_edge_ids and (edge.source_id == node_id or edge.target_id == node_id)
        ]
        if dangling_edges:
            errors.append(f"removed node '{node_id}' still has edges not removed: {', '.join(sorted(dangling_edges))}")

    active_base_edges = [edge for edge in base_workflow.edges if edge.id not in removed_edge_ids]
    candidate_edges = [("new", edge) for edge in new_edges]
    candidate_edges.extend(("updated", patched_edge_payload(edge, base_edges_by_id)) for edge in updated_edges)
    confirmation_threshold = RISK_ORDER.get(base_workflow.default_policy.require_confirmation_from, 2)

    for edge_kind, edge in candidate_edges:
        edge_id = str(edge.get("id") or "<missing>")
        source_id = str(edge.get("source_id") or "")
        target_id = str(edge.get("target_id") or "")
        condition_type = str(edge.get("condition_type") or "always")
        condition_payload = edge.get("condition")
        condition = canonical_condition(condition_payload)
        edge_positive_terms, edge_negative_terms = condition_terms(condition_payload)
        if condition_type != "always" and not edge_positive_terms and not edge_negative_terms:
            warnings.append(f"{edge_kind} edge '{edge_id}' declares condition_type '{condition_type}' without condition terms")
        for base_edge in active_base_edges:
            if base_edge.id == edge.get("id"):
                continue
            if base_edge.source_id != source_id:
                continue
            base_positive_terms, base_negative_terms = condition_terms(base_edge.condition)
            if condition_type == "always" and base_edge.condition_type == "always":
                warnings.append(
                    f"{edge_kind} edge '{edge_id}' adds another always branch from '{source_id}', which may change traversal priority"
                )
            if condition_type == base_edge.condition_type and condition == canonical_condition(base_edge.condition):
                if condition_type != "always" and target_id != base_edge.target_id:
                    errors.append(
                        f"{edge_kind} edge '{edge_id}' duplicates condition of existing edge '{base_edge.id}' from '{source_id}' but targets a different node"
                    )
                else:
                    warnings.append(
                        f"{edge_kind} edge '{edge_id}' has the same source and condition as existing edge '{base_edge.id}'"
                    )
            has_positive_overlap = bool(edge_positive_terms & base_positive_terms)
            has_explicit_complement = bool((edge_positive_terms & base_negative_terms) or (edge_negative_terms & base_positive_terms))
            if condition_type == base_edge.condition_type and has_positive_overlap and not has_explicit_complement:
                if target_id != base_edge.target_id:
                    base_target = candidate_nodes_by_id.get(base_edge.target_id)
                    candidate_target = candidate_nodes_by_id.get(target_id)
                    base_target_risk = RISK_ORDER.get(semantic_node_risk(base_target), 99)
                    candidate_target_risk = RISK_ORDER.get(semantic_node_risk(candidate_target), 99)
                    if base_target_risk >= confirmation_threshold and candidate_target_risk < base_target_risk and not bool(edge.get("on_failure")):
                        errors.append(
                            f"{edge_kind} edge '{edge_id}' overlaps high-risk branch '{base_edge.id}' and may bypass required confirmation"
                        )
                    else:
                        warnings.append(
                            f"{edge_kind} edge '{edge_id}' overlaps evidence terms with existing edge '{base_edge.id}' from '{source_id}'"
                        )

    patch_type = str(patch.get("patch_type") or "")
    if patch_type == "add_environment_branch":
        environment = dict_from_payload(patch, "environment") or dict_from_payload(patch, "applicable_environment")
        env_terms = {
            normalized_semantic_term(value)
            for value in [environment.get("os"), environment.get("shell"), environment.get("tool"), *(environment.get("tags") or [])]
            if normalized_semantic_term(value)
        }
        if env_terms and candidate_edges:
            has_conditioned_edge = any(
                str(edge.get("condition_type") or "always") != "always" or bool(edge.get("condition"))
                for _, edge in candidate_edges
            )
            if not has_conditioned_edge:
                warnings.append("environment branch adds only unconditional edges; reviewer should confirm the branch is gated by prior evidence")
            condition_text = set()
            target_text = set()
            source_types = set()
            for _, edge in candidate_edges:
                edge_positive_terms, edge_negative_terms = condition_terms(edge.get("condition"))
                condition_text.update(edge_positive_terms)
                condition_text.update(edge_negative_terms)
                target_text.update(semantic_node_text(candidate_nodes_by_id.get(str(edge.get("target_id") or ""))))
                source_types.add(semantic_node_type(candidate_nodes_by_id.get(str(edge.get("source_id") or ""))))
            if not any(any(env_term in term or term in env_term for term in condition_text) for env_term in env_terms):
                warnings.append("environment branch conditions do not reference declared environment terms")
            if source_types and "decision" not in source_types and not condition_text:
                warnings.append("environment branch is attached without a decision/gating source node")
            if condition_text and target_text and not any(any(env_term in term or term in env_term for term in target_text) for env_term in env_terms):
                warnings.append("environment branch target nodes do not describe the declared environment")

    score = 100
    score -= 20 * len(errors)
    score -= 5 * len(warnings)
    score = max(0, min(100, score))
    return {"valid": not errors, "errors": sorted(set(errors)), "warnings": sorted(set(warnings)), "score": score}

def patch_risk_scan(workflow_id: str, patch: dict[str, Any]) -> dict[str, Any]:
    nodes = []
    for key in ("new_nodes", "updated_nodes"):
        nodes.extend(node for node in list_from_payload(patch, key) if isinstance(node, dict))
    return scan_workflow({"id": f"{workflow_id}:patch", "nodes": nodes})


def patch_evidence_report(evidence: list[str], redaction_notes: list[str]) -> dict[str, Any]:
    warnings: list[str] = []
    if not evidence:
        warnings.append("patch should include reproduction evidence or verification output")
    if redaction_notes:
        warnings.append("evidence contained values that were redacted before storage")
    return {
        "valid": bool(evidence),
        "warnings": warnings,
        "redaction_notes": redaction_notes,
        "evidence_count": len(evidence),
    }


def patch_value_report(patch: dict[str, Any]) -> dict[str, Any]:
    warnings: list[str] = []
    new_nodes = list_from_payload(patch, "new_nodes")
    updated_nodes = list_from_payload(patch, "updated_nodes")
    has_verify = any(isinstance(node, dict) and node.get("type") == "verify" for node in new_nodes + updated_nodes)
    if not has_verify:
        warnings.append("patch does not add or update a verify node")
    if not (patch.get("change_summary") or patch.get("summary")):
        warnings.append("patch value is harder to review without change_summary")
    return {"warnings": warnings, "adds_or_updates_verify": has_verify}


def build_patch_review_report(base_workflow: WorkflowGraph, patch: dict[str, Any], evidence: list[str], redaction_notes: list[str]) -> dict[str, Any]:
    structure = validate_patch_structure(base_workflow, patch)
    risk_scan = patch_risk_scan(base_workflow.id, patch)
    semantic = patch_semantic_report(base_workflow, patch)
    evidence_report = patch_evidence_report(evidence, redaction_notes)
    value_report = patch_value_report(patch)
    warnings = []
    warnings.extend(structure["warnings"])
    warnings.extend(semantic["warnings"])
    warnings.extend(evidence_report["warnings"])
    warnings.extend(value_report["warnings"])

    if not structure["valid"] or not semantic["valid"]:
        recommendation = "reject"
    elif risk_scan["status"] == "blocked":
        recommendation = "human_review_required"
    elif risk_scan["status"] == "review_required" or semantic["warnings"] or not evidence_report["valid"] or warnings:
        recommendation = "human_review_required"
    else:
        recommendation = "accept_for_review"

    return {
        "review_agent": "local-rule-reviewer.v1",
        "recommendation": recommendation,
        "structure": structure,
        "risk_scan": risk_scan,
        "semantic": semantic,
        "evidence": evidence_report,
        "value": value_report,
        "warnings": sorted(set(warnings)),
    }


def patch_status(review_report: dict[str, Any]) -> str:
    if not review_report["structure"].get("valid") or not review_report.get("semantic", {}).get("valid", True):
        return "rejected"
    if review_report.get("recommendation") == "human_review_required":
        return "needs_human_review"
    return "pending_review"


def create_workflow_patch(workflow_id: str, payload: dict[str, Any]) -> dict[str, Any] | None:
    base_workflow = get_workflow(workflow_id)
    if not base_workflow:
        return None
    patch_payload = dict(payload.get("patch") if isinstance(payload.get("patch"), dict) else payload)
    patch_payload["patch_type"] = str(patch_payload.get("patch_type") or payload.get("patch_type") or "").strip()
    patch_payload["change_summary"] = str(patch_payload.get("change_summary") or payload.get("change_summary") or payload.get("summary") or "")
    environment = dict_from_payload(patch_payload, "environment") or dict_from_payload(payload, "environment") or dict_from_payload(patch_payload, "applicable_environment")
    patch_payload["environment"] = environment
    evidence, redaction_notes = redact_evidence_items(list_from_payload(payload, "evidence") or list_from_payload(patch_payload, "evidence"))
    patch_payload["evidence"] = evidence
    review_report = build_patch_review_report(base_workflow, patch_payload, evidence, redaction_notes)
    status = patch_status(review_report)
    patch_id = str(uuid.uuid4())
    now = utc_now()
    title = str(payload.get("title") or patch_payload.get("title") or patch_payload.get("change_summary") or "Untitled workflow patch")
    submitter = payload.get("submitter") or patch_payload.get("submitter")
    source_resolution_id = str(payload.get("source_resolution_id") or "").strip() or None
    record = {
        "id": patch_id,
        "source_resolution_id": source_resolution_id,
        "workflow_id": workflow_id,
        "status": status,
        "title": title,
        "submitter": submitter,
        "patch_type": patch_payload["patch_type"],
        "environment": normalize_environment_payload(environment),
        "patch": patch_payload,
        "evidence": evidence,
        "review_report": review_report,
        "created_at": now,
        "updated_at": now,
    }

    with ensure_db(connect()) as conn:
        if source_resolution_id:
            existing = conn.execute("SELECT * FROM workflow_patches WHERE source_resolution_id = ?", (source_resolution_id,)).fetchone()
            if existing:
                duplicate = workflow_patch_from_row(existing)
                duplicate["duplicate"] = True
                return duplicate
        conn.execute(
            """
            INSERT INTO workflow_patches(
                id, source_resolution_id, workflow_id, status, title, submitter, patch_type, environment_json,
                patch_json, evidence_json, review_report_json, created_at, updated_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                record["id"],
                record["source_resolution_id"],
                record["workflow_id"],
                record["status"],
                record["title"],
                record["submitter"],
                record["patch_type"],
                json.dumps(record["environment"], ensure_ascii=False),
                json.dumps(record["patch"], ensure_ascii=False),
                json.dumps(record["evidence"], ensure_ascii=False),
                json.dumps(record["review_report"], ensure_ascii=False),
                record["created_at"],
                record["updated_at"],
            ),
        )
        audit_log_id = insert_audit_log(
            conn,
            actor=str(submitter) if submitter else None,
            action="workflow.patch.created",
            target_type="workflow_patch",
            target_id=patch_id,
            payload={
                "workflow_id": workflow_id,
                "status": status,
                "recommendation": review_report["recommendation"],
            },
            created_at=now,
        )
        conn.commit()
    record["audit_log_id"] = audit_log_id
    return record


def apply_workflow_patch_preview(base_workflow: WorkflowGraph, patch: dict[str, Any]) -> dict[str, Any]:
    payload = asdict(base_workflow)
    nodes = [dict(node) for node in payload.get("nodes", [])]
    edges = [dict(edge) for edge in payload.get("edges", [])]

    removed_node_ids = {str(item) for item in list_from_payload(patch, "removed_node_ids")}
    removed_edge_ids = {str(item) for item in list_from_payload(patch, "removed_edge_ids")}
    nodes = [node for node in nodes if str(node.get("id")) not in removed_node_ids]
    edges = [edge for edge in edges if str(edge.get("id")) not in removed_edge_ids]

    nodes_by_id = {str(node.get("id")): node for node in nodes}
    for update in list_from_payload(patch, "updated_nodes"):
        if isinstance(update, dict) and str(update.get("id")) in nodes_by_id:
            nodes_by_id[str(update["id"])].update(update)
    existing_node_ids = {str(node.get("id")) for node in nodes}
    for node in list_from_payload(patch, "new_nodes"):
        if isinstance(node, dict) and str(node.get("id")) not in existing_node_ids:
            nodes.append(dict(node))
            existing_node_ids.add(str(node.get("id")))

    edges_by_id = {str(edge.get("id")): edge for edge in edges}
    for update in list_from_payload(patch, "updated_edges"):
        if isinstance(update, dict) and str(update.get("id")) in edges_by_id:
            edges_by_id[str(update["id"])].update(update)
    existing_edge_ids = {str(edge.get("id")) for edge in edges}
    for edge in list_from_payload(patch, "new_edges"):
        if isinstance(edge, dict) and str(edge.get("id")) not in existing_edge_ids:
            edges.append(dict(edge))
            existing_edge_ids.add(str(edge.get("id")))

    payload["nodes"] = nodes
    payload["edges"] = edges
    payload["version"] = int(payload.get("version", 1)) + 1
    return payload


def build_merge_preview(base_workflow: WorkflowGraph, patch: dict[str, Any]) -> dict[str, Any]:
    workflow = apply_workflow_patch_preview(base_workflow, patch)
    validation = validate_workflow(workflow)
    risk_scan = scan_workflow(workflow)
    return {
        "workflow": workflow,
        "validation": validation,
        "risk_scan": risk_scan,
        "note": "Preview only until a reviewer approves the patch for canonical merge.",
    }


def insert_workflow_version(
    conn: Any,
    workflow_id: str,
    payload: dict[str, Any],
    source_type: str,
    source_id: str | None,
    actor: str,
    validation: dict[str, Any],
    risk_scan: dict[str, Any],
    created_at: str,
) -> str:
    version_id = str(uuid.uuid4())
    conn.execute(
        """
        INSERT INTO workflow_versions(
            id, workflow_id, version, source_type, source_id, actor,
            payload_json, validation_json, risk_scan_json, created_at
        )
        VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        """,
        (
            version_id,
            workflow_id,
            int(payload.get("version", 1)),
            source_type,
            source_id,
            actor,
            json.dumps(payload, ensure_ascii=False),
            json.dumps(validation, ensure_ascii=False),
            json.dumps(risk_scan, ensure_ascii=False),
            created_at,
        ),
    )
    return version_id


def apply_workflow_patch_to_canonical(
    conn: Any,
    patch: dict[str, Any],
    merge_preview: dict[str, Any],
    reviewer: str,
    now: str,
) -> tuple[str, int]:
    workflow_payload = merge_preview["workflow"]
    replace_workflow_payload(conn, workflow_payload, now=now)
    version_id = insert_workflow_version(
        conn,
        workflow_id=patch["workflow_id"],
        payload=workflow_payload,
        source_type="workflow_patch",
        source_id=patch["id"],
        actor=reviewer,
        validation=merge_preview["validation"],
        risk_scan=merge_preview["risk_scan"],
        created_at=now,
    )
    return version_id, int(workflow_payload.get("version", 1))


def _items_by_id(items: Any) -> dict[str, dict[str, Any]]:
    result: dict[str, dict[str, Any]] = {}
    for item in items if isinstance(items, list) else []:
        if isinstance(item, dict) and item.get("id"):
            result[str(item["id"])] = item
    return result


def _diff_items(before_items: Any, after_items: Any) -> dict[str, list[str]]:
    before = _items_by_id(before_items)
    after = _items_by_id(after_items)
    before_ids = set(before)
    after_ids = set(after)
    changed = sorted(item_id for item_id in before_ids & after_ids if before[item_id] != after[item_id])
    return {
        "added": sorted(after_ids - before_ids),
        "removed": sorted(before_ids - after_ids),
        "changed": changed,
    }


def diff_workflow_payloads(before: dict[str, Any], after: dict[str, Any]) -> dict[str, Any]:
    node_diff = _diff_items(before.get("nodes"), after.get("nodes"))
    edge_diff = _diff_items(before.get("edges"), after.get("edges"))
    summary = {
        "nodes_added": len(node_diff["added"]),
        "nodes_removed": len(node_diff["removed"]),
        "nodes_changed": len(node_diff["changed"]),
        "edges_added": len(edge_diff["added"]),
        "edges_removed": len(edge_diff["removed"]),
        "edges_changed": len(edge_diff["changed"]),
    }
    return {"summary": summary, "nodes": node_diff, "edges": edge_diff}


def compare_workflow_versions(workflow_id: str, payload: dict[str, Any]) -> dict[str, Any] | None:
    from_version_id = str(payload.get("from_version_id") or payload.get("version_id") or "").strip()
    to_version_id = str(payload.get("to_version_id") or "").strip()
    if not from_version_id:
        raise ValueError("from_version_id is required")

    with ensure_db(connect()) as conn:
        current_row = conn.execute("SELECT payload_json, version FROM workflow_graphs WHERE id = ?", (workflow_id,)).fetchone()
        if not current_row:
            return None
        from_row = conn.execute(
            "SELECT * FROM workflow_versions WHERE id = ? AND workflow_id = ?",
            (from_version_id, workflow_id),
        ).fetchone()
        if not from_row:
            raise ValueError("from workflow version not found")
        if to_version_id:
            to_row = conn.execute(
                "SELECT * FROM workflow_versions WHERE id = ? AND workflow_id = ?",
                (to_version_id, workflow_id),
            ).fetchone()
            if not to_row:
                raise ValueError("to workflow version not found")
            to_payload = json.loads(to_row["payload_json"])
            to_meta = {
                "id": to_row["id"],
                "version": int(to_row["version"]),
                "source_type": to_row["source_type"],
                "source_id": to_row["source_id"],
                "actor": to_row["actor"],
                "created_at": to_row["created_at"],
            }
        else:
            to_payload = json.loads(current_row["payload_json"])
            to_meta = {
                "id": "current",
                "version": int(current_row["version"]),
                "source_type": "current",
                "source_id": None,
                "actor": None,
                "created_at": None,
            }
        from_payload = json.loads(from_row["payload_json"])
        from_meta = {
            "id": from_row["id"],
            "version": int(from_row["version"]),
            "source_type": from_row["source_type"],
            "source_id": from_row["source_id"],
            "actor": from_row["actor"],
            "created_at": from_row["created_at"],
        }

    return {
        "workflow_id": workflow_id,
        "from": from_meta,
        "to": to_meta,
        "diff": diff_workflow_payloads(from_payload, to_payload),
    }

def rollback_workflow_to_version(workflow_id: str, payload: dict[str, Any]) -> dict[str, Any] | None:
    target_version_id = str(payload.get("version_id") or payload.get("target_version_id") or "").strip()
    if not target_version_id:
        raise ValueError("version_id is required")
    reviewer = str(payload.get("reviewer") or payload.get("actor") or "local-reviewer")
    notes = str(payload.get("notes") or payload.get("review_note") or "")
    now = utc_now()

    with ensure_db(connect()) as conn:
        current_row = conn.execute("SELECT payload_json, version FROM workflow_graphs WHERE id = ?", (workflow_id,)).fetchone()
        if not current_row:
            return None
        version_row = conn.execute(
            "SELECT * FROM workflow_versions WHERE id = ? AND workflow_id = ?",
            (target_version_id, workflow_id),
        ).fetchone()
        if not version_row:
            raise ValueError("target workflow version not found")

        previous_version = int(current_row["version"])
        target_payload = json.loads(version_row["payload_json"])
        rollback_payload = dict(target_payload)
        rollback_payload["version"] = previous_version + 1
        validation = validate_workflow(rollback_payload)
        risk_scan = scan_workflow(rollback_payload)
        if not validation.get("valid"):
            raise ValueError("target workflow version is invalid and cannot be restored")
        if risk_scan.get("status") == "blocked":
            raise ValueError("target workflow version is blocked by risk scan")

        replace_workflow_payload(conn, rollback_payload, now=now)
        rollback_version_id = insert_workflow_version(
            conn,
            workflow_id=workflow_id,
            payload=rollback_payload,
            source_type="rollback",
            source_id=target_version_id,
            actor=reviewer,
            validation=validation,
            risk_scan=risk_scan,
            created_at=now,
        )
        audit_log_id = insert_audit_log(
            conn,
            actor=reviewer,
            action="workflow.rollback",
            target_type="workflow",
            target_id=workflow_id,
            payload={
                "previous_version": previous_version,
                "new_version": rollback_payload["version"],
                "target_version_id": target_version_id,
                "rollback_version_id": rollback_version_id,
                "notes": notes,
            },
            created_at=now,
        )
        conn.commit()

    return {
        "workflow_id": workflow_id,
        "previous_version": previous_version,
        "new_version": rollback_payload["version"],
        "target_version_id": target_version_id,
        "rollback_version_id": rollback_version_id,
        "validation": validation,
        "risk_scan": risk_scan,
        "audit_log_id": audit_log_id,
        "workflow": rollback_payload,
    }


def workflow_rollback_request_from_row(row: Any) -> dict[str, Any]:
    return {
        "id": row["id"],
        "workflow_id": row["workflow_id"],
        "status": row["status"],
        "requester": row["requester"],
        "target_version_id": row["target_version_id"],
        "reason": row["reason"],
        "preview": json.loads(row["preview_json"]),
        "reviewer": row["reviewer"],
        "review_action": row["review_action"],
        "review_notes": row["review_notes"],
        "reviewed_at": row["reviewed_at"],
        "rollback_version_id": row["rollback_version_id"],
        "created_at": row["created_at"],
        "updated_at": row["updated_at"],
    }


def build_rollback_preview(current_row: Any, target_version_row: Any) -> dict[str, Any]:
    current_payload = json.loads(current_row["payload_json"])
    target_payload = json.loads(target_version_row["payload_json"])
    rollback_payload = dict(target_payload)
    rollback_payload["version"] = int(current_row["version"]) + 1
    validation = validate_workflow(rollback_payload)
    risk_scan = scan_workflow(rollback_payload)
    return {
        "current_version": int(current_row["version"]),
        "new_version": rollback_payload["version"],
        "target_version": {
            "id": target_version_row["id"],
            "version": int(target_version_row["version"]),
            "source_type": target_version_row["source_type"],
            "source_id": target_version_row["source_id"],
            "actor": target_version_row["actor"],
            "created_at": target_version_row["created_at"],
        },
        "diff_from_target_to_current": diff_workflow_payloads(target_payload, current_payload),
        "validation": validation,
        "risk_scan": risk_scan,
    }


def create_workflow_rollback_request(workflow_id: str, payload: dict[str, Any]) -> dict[str, Any] | None:
    target_version_id = str(payload.get("version_id") or payload.get("target_version_id") or "").strip()
    if not target_version_id:
        raise ValueError("version_id is required")
    requester = str(payload.get("requester") or payload.get("actor") or payload.get("reviewer") or "local-requester")
    reason = str(payload.get("reason") or payload.get("notes") or "")
    now = utc_now()
    request_id = str(uuid.uuid4())

    with ensure_db(connect()) as conn:
        current_row = conn.execute("SELECT payload_json, version FROM workflow_graphs WHERE id = ?", (workflow_id,)).fetchone()
        if not current_row:
            return None
        target_row = conn.execute(
            "SELECT * FROM workflow_versions WHERE id = ? AND workflow_id = ?",
            (target_version_id, workflow_id),
        ).fetchone()
        if not target_row:
            raise ValueError("target workflow version not found")
        preview = build_rollback_preview(current_row, target_row)
        status = "pending_review"
        if not preview["validation"].get("valid") or preview["risk_scan"].get("status") == "blocked":
            status = "needs_human_review"
        conn.execute(
            """
            INSERT INTO workflow_rollback_requests(
                id, workflow_id, status, requester, target_version_id, reason, preview_json, created_at, updated_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                request_id,
                workflow_id,
                status,
                requester,
                target_version_id,
                reason,
                json.dumps(preview, ensure_ascii=False),
                now,
                now,
            ),
        )
        audit_log_id = insert_audit_log(
            conn,
            actor=requester,
            action="workflow_rollback_request.created",
            target_type="workflow_rollback_request",
            target_id=request_id,
            payload={"workflow_id": workflow_id, "target_version_id": target_version_id, "status": status, "reason": reason},
            created_at=now,
        )
        conn.commit()
        row = conn.execute("SELECT * FROM workflow_rollback_requests WHERE id = ?", (request_id,)).fetchone()
    request = workflow_rollback_request_from_row(row)
    request["audit_log_id"] = audit_log_id
    return request


def list_workflow_rollback_requests(workflow_id: str | None = None, status: str | None = None) -> list[dict[str, Any]]:
    clauses: list[str] = []
    params: list[Any] = []
    if workflow_id:
        clauses.append("workflow_id = ?")
        params.append(workflow_id)
    if status:
        clauses.append("status = ?")
        params.append(status)
    where = f" WHERE {' AND '.join(clauses)}" if clauses else ""
    with ensure_db(connect()) as conn:
        rows = conn.execute(
            f"SELECT * FROM workflow_rollback_requests{where} ORDER BY created_at DESC",
            tuple(params),
        ).fetchall()
    return [workflow_rollback_request_from_row(row) for row in rows]


def get_workflow_rollback_request(request_id: str) -> dict[str, Any] | None:
    with ensure_db(connect()) as conn:
        row = conn.execute("SELECT * FROM workflow_rollback_requests WHERE id = ?", (request_id,)).fetchone()
    return workflow_rollback_request_from_row(row) if row else None


def review_workflow_rollback_request(request_id: str, payload: dict[str, Any]) -> dict[str, Any] | None:
    action = str(payload.get("action", "")).strip().casefold().replace("-", "_")
    if action not in ROLLBACK_REQUEST_REVIEW_ACTION_STATUS:
        allowed = ", ".join(sorted(ROLLBACK_REQUEST_REVIEW_ACTION_STATUS))
        raise ValueError(f"unsupported rollback request review action '{action}'; allowed: {allowed}")
    reviewer = str(payload.get("reviewer") or payload.get("actor") or "local-reviewer")
    notes = str(payload.get("notes") or payload.get("review_note") or "")
    now = utc_now()
    rollback: dict[str, Any] | None = None

    request = get_workflow_rollback_request(request_id)
    if not request:
        return None
    if request["status"] not in ROLLBACK_REQUEST_REVIEWABLE_STATUSES:
        raise ValueError("workflow rollback request has already left the review queue")
    if action.startswith("approve"):
        preview = request["preview"]
        if not preview.get("validation", {}).get("valid"):
            raise ValueError("invalid rollback targets cannot be approved")
        if preview.get("risk_scan", {}).get("status") == "blocked":
            raise ValueError("blocked rollback targets cannot be approved")
        rollback = rollback_workflow_to_version(
            request["workflow_id"],
            {"version_id": request["target_version_id"], "reviewer": reviewer, "notes": notes},
        )
    new_status = ROLLBACK_REQUEST_REVIEW_ACTION_STATUS[action]
    rollback_version_id = (rollback or {}).get("rollback_version_id") or request.get("rollback_version_id")

    with ensure_db(connect()) as conn:
        conn.execute(
            """
            UPDATE workflow_rollback_requests
            SET status = ?, reviewer = ?, review_action = ?, review_notes = ?, reviewed_at = ?,
                rollback_version_id = ?, updated_at = ?
            WHERE id = ?
            """,
            (new_status, reviewer, action, notes, now, rollback_version_id, now, request_id),
        )
        audit_log_id = insert_audit_log(
            conn,
            actor=reviewer,
            action=f"workflow_rollback_request.{action}",
            target_type="workflow_rollback_request",
            target_id=request_id,
            payload={
                "workflow_id": request["workflow_id"],
                "previous_status": request["status"],
                "new_status": new_status,
                "target_version_id": request["target_version_id"],
                "rollback_version_id": rollback_version_id,
                "notes": notes,
            },
            created_at=now,
        )
        conn.commit()
        row = conn.execute("SELECT * FROM workflow_rollback_requests WHERE id = ?", (request_id,)).fetchone()
    reviewed = workflow_rollback_request_from_row(row)
    reviewed["review"] = {"action": action, "reviewer": reviewer, "notes": notes, "audit_log_id": audit_log_id, "reviewed_at": now}
    if rollback:
        reviewed["rollback"] = rollback
    return reviewed
def review_workflow_patch(patch_id: str, payload: dict[str, Any]) -> dict[str, Any] | None:
    action = str(payload.get("action", "")).strip().casefold().replace("-", "_")
    if action not in PATCH_REVIEW_ACTION_STATUS:
        allowed = ", ".join(sorted(PATCH_REVIEW_ACTION_STATUS))
        raise ValueError(f"unsupported workflow patch review action '{action}'; allowed: {allowed}")

    reviewer = str(payload.get("reviewer") or payload.get("actor") or "local-reviewer")
    notes = str(payload.get("notes") or payload.get("review_note") or "")
    now = utc_now()

    with ensure_db(connect()) as conn:
        row = conn.execute("SELECT * FROM workflow_patches WHERE id = ?", (patch_id,)).fetchone()
        if not row:
            return None
        patch = workflow_patch_from_row(row)
        if patch["status"] not in PATCH_REVIEWABLE_STATUSES:
            raise ValueError("workflow patch has already left the review queue")

        workflow_row = conn.execute("SELECT payload_json FROM workflow_graphs WHERE id = ?", (patch["workflow_id"],)).fetchone()
        if not workflow_row:
            raise ValueError("base workflow no longer exists")
        base_workflow = workflow_from_mapping(json.loads(workflow_row["payload_json"]))
        merge_preview: dict[str, Any] | None = None
        applied_workflow_version: int | None = None
        applied_workflow_version_id: str | None = None

        if action.startswith("approve"):
            report = patch["review_report"]
            if not report.get("structure", {}).get("valid"):
                raise ValueError("invalid workflow patches cannot be approved")
            if report.get("risk_scan", {}).get("status") == "blocked":
                raise ValueError("blocked risk scan workflow patches cannot be approved")
            if not report.get("semantic", {}).get("valid", True):
                raise ValueError("semantically conflicting workflow patches cannot be approved")
            merge_preview = build_merge_preview(base_workflow, patch["patch"])
            if not merge_preview["validation"].get("valid"):
                raise ValueError("workflow patch merge preview is invalid and cannot be approved")
            if merge_preview["risk_scan"].get("status") == "blocked":
                raise ValueError("workflow patch merge preview is blocked by risk scan")
            if action == "approve_public":
                applied_workflow_version_id, applied_workflow_version = apply_workflow_patch_to_canonical(
                    conn, patch, merge_preview, reviewer, now
                )

        previous_status = patch["status"]
        new_status = PATCH_REVIEW_ACTION_STATUS[action]
        conn.execute(
            """
            UPDATE workflow_patches
            SET status = ?, reviewer = ?, review_action = ?, review_notes = ?, reviewed_at = ?,
                merge_preview_json = ?, applied_workflow_version = ?, applied_workflow_version_id = ?, updated_at = ?
            WHERE id = ?
            """,
            (
                new_status,
                reviewer,
                action,
                notes,
                now,
                json.dumps(merge_preview, ensure_ascii=False) if merge_preview else None,
                applied_workflow_version,
                applied_workflow_version_id,
                now,
                patch_id,
            ),
        )
        audit_log_id = insert_audit_log(
            conn,
            actor=reviewer,
            action=f"workflow_patch.{action}",
            target_type="workflow_patch",
            target_id=patch_id,
            payload={
                "workflow_id": patch["workflow_id"],
                "previous_status": previous_status,
                "new_status": new_status,
                "notes": notes,
                "merge_preview_valid": (merge_preview or {}).get("validation", {}).get("valid"),
                "applied_workflow_version": applied_workflow_version,
                "applied_workflow_version_id": applied_workflow_version_id,
            },
            created_at=now,
        )
        if not payload.get("_skip_resolution_sync"):
            sync_linked_resolution_review(
                conn,
                linked_object_type="workflow_patch",
                linked_object_id=patch_id,
                action=action,
                reviewer=reviewer,
                notes=notes,
                now=now,
            )
        conn.commit()
        updated = conn.execute("SELECT * FROM workflow_patches WHERE id = ?", (patch_id,)).fetchone()

    reviewed = workflow_patch_from_row(updated)
    reviewed["review"] = {
        "action": action,
        "reviewer": reviewer,
        "notes": notes,
        "audit_log_id": audit_log_id,
        "reviewed_at": now,
    }
    return reviewed


def review_workflow_patches_batch(payload: dict[str, Any]) -> dict[str, Any]:
    patch_ids = [str(item).strip() for item in list_from_payload(payload, "patch_ids") if str(item).strip()]
    if not patch_ids:
        raise ValueError("patch_ids is required")
    action = str(payload.get("action", "")).strip()
    reviewer = str(payload.get("reviewer") or payload.get("actor") or "local-reviewer")
    notes = str(payload.get("notes") or payload.get("review_note") or "")
    results: list[dict[str, Any]] = []
    success_count = 0
    failure_count = 0

    for patch_id in patch_ids:
        try:
            patch = review_workflow_patch(
                patch_id,
                {
                    "action": action,
                    "reviewer": reviewer,
                    "notes": notes,
                },
            )
        except ValueError as exc:
            failure_count += 1
            results.append({"patch_id": patch_id, "ok": False, "error": str(exc)})
            continue
        if not patch:
            failure_count += 1
            results.append({"patch_id": patch_id, "ok": False, "error": "workflow_patch_not_found"})
            continue
        success_count += 1
        results.append({"patch_id": patch_id, "ok": True, "workflow_patch": patch})

    return {
        "action": action,
        "reviewer": reviewer,
        "requested_count": len(patch_ids),
        "success_count": success_count,
        "failure_count": failure_count,
        "results": results,
    }

def workflow_patch_from_row(row: Any) -> dict[str, Any]:
    return {
        "id": row["id"],
        "source_resolution_id": row["source_resolution_id"],
        "workflow_id": row["workflow_id"],
        "status": row["status"],
        "title": row["title"],
        "submitter": row["submitter"],
        "patch_type": row["patch_type"],
        "environment": json.loads(row["environment_json"] or "{}"),
        "patch": json.loads(row["patch_json"]),
        "evidence": json.loads(row["evidence_json"] or "[]"),
        "review_report": json.loads(row["review_report_json"]),
        "reviewer": row["reviewer"],
        "review_action": row["review_action"],
        "review_notes": row["review_notes"],
        "reviewed_at": row["reviewed_at"],
        "merge_preview": json.loads(row["merge_preview_json"] or "null"),
        "applied_workflow_version": row["applied_workflow_version"],
        "applied_workflow_version_id": row["applied_workflow_version_id"],
        "created_at": row["created_at"],
        "updated_at": row["updated_at"],
    }


def workflow_version_from_row(row: Any) -> dict[str, Any]:
    return {
        "id": row["id"],
        "workflow_id": row["workflow_id"],
        "version": int(row["version"]),
        "source_type": row["source_type"],
        "source_id": row["source_id"],
        "actor": row["actor"],
        "workflow": json.loads(row["payload_json"]),
        "validation": json.loads(row["validation_json"] or "{}"),
        "risk_scan": json.loads(row["risk_scan_json"] or "{}"),
        "created_at": row["created_at"],
    }


def list_workflow_versions(workflow_id: str) -> list[dict[str, Any]] | None:
    with ensure_db(connect()) as conn:
        workflow = conn.execute("SELECT id FROM workflow_graphs WHERE id = ?", (workflow_id,)).fetchone()
        if not workflow:
            return None
        rows = conn.execute(
            "SELECT * FROM workflow_versions WHERE workflow_id = ? ORDER BY version DESC, created_at DESC",
            (workflow_id,),
        ).fetchall()
    return [workflow_version_from_row(row) for row in rows]

def list_workflow_patches(workflow_id: str | None = None, status: str | None = None) -> list[dict[str, Any]]:
    clauses: list[str] = []
    params: list[Any] = []
    if workflow_id:
        clauses.append("workflow_id = ?")
        params.append(workflow_id)
    if status:
        clauses.append("status = ?")
        params.append(status)
    where = f" WHERE {' AND '.join(clauses)}" if clauses else ""
    with ensure_db(connect()) as conn:
        rows = conn.execute(f"SELECT * FROM workflow_patches{where} ORDER BY created_at DESC", tuple(params)).fetchall()
    return [workflow_patch_from_row(row) for row in rows]


def get_workflow_patch(patch_id: str) -> dict[str, Any] | None:
    with ensure_db(connect()) as conn:
        row = conn.execute("SELECT * FROM workflow_patches WHERE id = ?", (patch_id,)).fetchone()
    return workflow_patch_from_row(row) if row else None


def normalize_execution_status(value: Any) -> str:
    status = str(value or "").strip().casefold().replace("-", "_")
    status = EXECUTION_STATUS_ALIASES.get(status, status)
    if status not in EXECUTION_REPORT_STATUSES:
        allowed = ", ".join(sorted(EXECUTION_REPORT_STATUSES | set(EXECUTION_STATUS_ALIASES)))
        raise ValueError(f"unsupported execution report status '{status}'; allowed: {allowed}")
    return status


def normalize_environment_payload(value: Any) -> dict[str, Any]:
    environment = Environment.from_mapping(value if isinstance(value, dict) else {})
    return asdict(environment)


def int_from_mapping(payload: dict[str, Any], keys: tuple[str, ...]) -> int | None:
    for key in keys:
        value = payload.get(key)
        if value is None:
            continue
        try:
            return int(float(value))
        except (TypeError, ValueError):
            continue
    return None


def estimate_token_savings(payload: dict[str, Any]) -> int:
    explicit = payload.get("token_saved_estimate")
    if explicit is not None:
        try:
            return max(0, int(float(explicit)))
        except (TypeError, ValueError):
            return 0

    token_usage = payload.get("token_usage") if isinstance(payload.get("token_usage"), dict) else {}
    baseline = int_from_mapping(token_usage, TOKEN_BASELINE_KEYS)
    actual = int_from_mapping(token_usage, TOKEN_ACTUAL_KEYS)
    if baseline is None or actual is None:
        return 0
    return max(0, baseline - actual)


def step_status_counts(steps: list[Any]) -> dict[str, int]:
    counts = {"success": 0, "failure": 0, "blocked": 0, "partial": 0, "unknown": 0}
    for step in steps:
        if isinstance(step, dict):
            status = str(step.get("status") or step.get("result") or "").strip().casefold().replace("-", "_")
        else:
            status = str(step).strip().casefold().replace("-", "_")
        if status in {"success", "succeeded", "passed", "resolved"}:
            counts["success"] += 1
        elif status in {"failure", "failed", "error"}:
            counts["failure"] += 1
        elif status == "blocked":
            counts["blocked"] += 1
        elif status == "partial":
            counts["partial"] += 1
        else:
            counts["unknown"] += 1
    return counts


def step_node_ids_by_status(steps: list[Any], statuses: set[str]) -> set[str]:
    node_ids: set[str] = set()
    for step in steps:
        if not isinstance(step, dict):
            continue
        status = str(step.get("status") or step.get("result") or "").strip().casefold().replace("-", "_")
        if status in statuses and step.get("node_id"):
            node_ids.add(str(step["node_id"]))
    return node_ids


def execution_report_text(steps: list[Any], evidence: list[str], provided_failure_reason: Any = None) -> str:
    parts = [*evidence]
    if provided_failure_reason:
        parts.append(str(provided_failure_reason))
    if steps:
        parts.append(json.dumps(steps, ensure_ascii=False, sort_keys=True))
    return normalized_semantic_term(" ".join(parts))


def matched_report_terms(text: str, terms: tuple[str, ...]) -> list[str]:
    return sorted(term for term in terms if term in text)


def classify_failure_reason(status: str, steps: list[Any], evidence: list[str], provided_failure_reason: Any = None) -> str | None:
    if status == "success":
        return None
    if provided_failure_reason:
        return normalized_semantic_term(provided_failure_reason).replace(" ", "_") or "provided"
    if status == "blocked":
        return "blocked_by_policy"
    if status == "partial":
        return "partial_completion"
    text = execution_report_text(steps, evidence)
    for category, terms in FAILURE_REASON_RULES:
        if any(term in text for term in terms):
            return category
    return "unknown_failure"


def build_execution_evidence_check(
    workflow: WorkflowGraph,
    status: str,
    steps: list[Any],
    evidence: list[str],
    provided_failure_reason: Any = None,
) -> dict[str, Any]:
    warnings: list[str] = []
    text = execution_report_text(steps, evidence, provided_failure_reason)
    step_counts = step_status_counts(steps)
    success_terms = matched_report_terms(text, SUCCESS_EVIDENCE_TERMS)
    failure_terms = matched_report_terms(text, FAILURE_EVIDENCE_TERMS)
    known_node_ids = {node.id for node in workflow.nodes}
    reported_node_ids = {
        str(step.get("node_id"))
        for step in steps
        if isinstance(step, dict) and str(step.get("node_id") or "").strip()
    }
    unknown_node_ids = sorted(reported_node_ids - known_node_ids)
    verify_node_ids = {node.id for node in workflow.nodes if node.type == "verify"}
    successful_verify_nodes = sorted(step_node_ids_by_status(steps, {"success", "succeeded", "passed", "resolved"}) & verify_node_ids)
    failed_node_ids = sorted(step_node_ids_by_status(steps, {"failure", "failed", "error", "blocked"}))

    if not evidence and not steps:
        warnings.append("execution report should include evidence snippets or per-node step results")
    if status == "success" and (step_counts["failure"] or step_counts["blocked"]):
        warnings.append("success report includes failed or blocked steps")
    if status in {"failure", "blocked"} and not (step_counts["failure"] or step_counts["blocked"] or failure_terms or provided_failure_reason):
        warnings.append("failure report does not identify a failed/blocked step or failure evidence")
    if status == "success" and not (success_terms or successful_verify_nodes or step_counts["success"]):
        warnings.append("success report lacks success evidence or successful verify step")
    if status == "success" and verify_node_ids and not successful_verify_nodes:
        warnings.append("success report does not include a successful verify node step")
    if unknown_node_ids:
        warnings.append("execution report references node ids outside the canonical workflow version")

    if status == "success":
        valid = bool(evidence and successful_verify_nodes) and not (
            step_counts["failure"] or step_counts["blocked"] or unknown_node_ids
        )
    elif status in {"failure", "blocked"}:
        valid = bool(evidence or step_counts["failure"] or step_counts["blocked"] or provided_failure_reason) and not unknown_node_ids
    else:
        valid = bool(evidence or steps)

    if successful_verify_nodes and evidence:
        confidence = "high"
    elif valid and (success_terms or failure_terms or failed_node_ids):
        confidence = "medium"
    elif valid:
        confidence = "low"
    else:
        confidence = "insufficient"

    failure_category = classify_failure_reason(status, steps, evidence, provided_failure_reason)
    return {
        "valid": valid,
        "confidence": confidence,
        "warnings": sorted(set(warnings)),
        "evidence_count": len(evidence),
        "step_count": len(steps),
        "step_summary": step_counts,
        "success_terms": success_terms,
        "failure_terms": failure_terms,
        "successful_verify_nodes": successful_verify_nodes,
        "known_node_ids": sorted(known_node_ids),
        "unknown_node_ids": unknown_node_ids,
        "failed_node_ids": failed_node_ids,
        "failure_category": failure_category,
        "provided_failure_reason": str(provided_failure_reason) if provided_failure_reason else None,
    }


def execution_report_evidence_is_valid(row: Any) -> bool:
    check = json.loads(row["evidence_check_json"] or "{}")
    return check.get("valid") is True

def environment_signature(environment: dict[str, Any]) -> str:
    tags = sorted(str(tag).casefold() for tag in environment.get("tags", []) if str(tag).strip())
    normalized = {
        "os": str(environment.get("os") or "").casefold(),
        "os_version": str(environment.get("os_version") or "").casefold(),
        "architecture": str(environment.get("architecture") or "").casefold(),
        "shell": str(environment.get("shell") or "").casefold(),
        "tool": str(environment.get("tool") or "").casefold(),
        "tool_version": str(environment.get("tool_version") or "").casefold(),
        "runtime": str(environment.get("runtime") or "").casefold(),
        "tags": tags,
        "attributes": environment.get("attributes") if isinstance(environment.get("attributes"), dict) else {},
    }
    return json.dumps(normalized, sort_keys=True, ensure_ascii=False)


def trust_level_from_counts(success_count: int, failure_count: int, coverage_count: int) -> str:
    if success_count >= 5 and coverage_count >= 2 and failure_count <= max(1, success_count // 3):
        return "trusted"
    if success_count >= 2 and failure_count <= success_count:
        return "validated"
    if success_count >= 1:
        return "observed"
    if failure_count > 0:
        return "contested"
    return "structured"


def refresh_trust_score(conn: Any, workflow_id: str, updated_at: str | None = None) -> dict[str, Any]:
    rows = conn.execute(
        "SELECT status, environment_json, evidence_check_json FROM execution_reports WHERE workflow_id = ? ORDER BY created_at ASC",
        (workflow_id,),
    ).fetchall()
    trusted_rows = [row for row in rows if execution_report_evidence_is_valid(row)]
    success_count = sum(1 for row in trusted_rows if row["status"] == "success")
    failure_count = sum(1 for row in trusted_rows if row["status"] in {"failure", "blocked"})
    evidence_pending_count = len(rows) - len(trusted_rows)
    coverage: list[dict[str, Any]] = []
    seen: set[str] = set()
    for row in trusted_rows:
        environment = json.loads(row["environment_json"] or "{}")
        signature = environment_signature(environment)
        if signature in seen:
            continue
        seen.add(signature)
        coverage.append(environment)

    now = updated_at or utc_now()
    trust_level = trust_level_from_counts(success_count, failure_count, len(coverage))
    conn.execute(
        """
        INSERT INTO trust_scores(workflow_id, trust_level, success_count, failure_count, evidence_pending_count, environment_coverage_json, updated_at)
        VALUES (?, ?, ?, ?, ?, ?, ?)
        ON CONFLICT(workflow_id) DO UPDATE SET
            trust_level = excluded.trust_level,
            success_count = excluded.success_count,
            failure_count = excluded.failure_count,
            evidence_pending_count = excluded.evidence_pending_count,
            environment_coverage_json = excluded.environment_coverage_json,
            updated_at = excluded.updated_at
        """,
        (workflow_id, trust_level, success_count, failure_count, evidence_pending_count, json.dumps(coverage, ensure_ascii=False), now),
    )
    return {
        "workflow_id": workflow_id,
        "trust_level": trust_level,
        "success_count": success_count,
        "failure_count": failure_count,
        "evidence_pending_count": evidence_pending_count,
        "environment_coverage": coverage,
        "updated_at": now,
    }

def create_execution_report(workflow_id: str, payload: dict[str, Any]) -> dict[str, Any] | None:
    status = normalize_execution_status(payload.get("status"))
    report_id = str(uuid.uuid4())
    now = utc_now()
    environment = normalize_environment_payload(payload.get("environment"))
    steps = payload.get("steps") if isinstance(payload.get("steps"), list) else []
    evidence = [str(item) for item in payload.get("evidence", [])] if isinstance(payload.get("evidence"), list) else []
    token_usage = payload.get("token_usage") if isinstance(payload.get("token_usage"), dict) else {}
    token_saved_estimate = estimate_token_savings(payload)
    reporter = payload.get("reporter") or payload.get("agent") or payload.get("submitter")
    source_resolution_id = str(payload.get("source_resolution_id") or "").strip() or None
    provided_failure_reason = payload.get("failure_reason") or payload.get("failure_category")

    with ensure_db(connect()) as conn:
        if source_resolution_id:
            existing = conn.execute("SELECT * FROM execution_reports WHERE source_resolution_id = ?", (source_resolution_id,)).fetchone()
            if existing:
                duplicate = execution_report_from_row(existing)
                trust_row = conn.execute("SELECT * FROM trust_scores WHERE workflow_id = ?", (workflow_id,)).fetchone()
                duplicate["trust_score"] = trust_score_from_row(trust_row) if trust_row else refresh_trust_score(conn, workflow_id)
                duplicate["duplicate"] = True
                return duplicate
        workflow_row = conn.execute(
            "SELECT version, payload_json FROM workflow_graphs WHERE id = ?",
            (workflow_id,),
        ).fetchone()
        if not workflow_row:
            return None
        workflow_version = int(workflow_row["version"])
        version_row = conn.execute(
            """
            SELECT id FROM workflow_versions
            WHERE workflow_id = ? AND version = ?
            ORDER BY created_at DESC
            LIMIT 1
            """,
            (workflow_id, workflow_version),
        ).fetchone()
        workflow_version_id = version_row["id"] if version_row else None
        workflow = workflow_from_mapping(json.loads(workflow_row["payload_json"]))
        evidence_check = build_execution_evidence_check(workflow, status, steps, evidence, provided_failure_reason)
        record = {
            "id": report_id,
            "source_resolution_id": source_resolution_id,
            "workflow_id": workflow_id,
            "workflow_version": workflow_version,
            "workflow_version_id": workflow_version_id,
            "reporter": reporter,
            "environment": environment,
            "status": status,
            "steps": steps,
            "evidence": evidence,
            "evidence_check": evidence_check,
            "token_usage": token_usage,
            "token_saved_estimate": token_saved_estimate,
            "created_at": now,
        }
        conn.execute(
            """
            INSERT INTO execution_reports(
                id, source_resolution_id, workflow_id, workflow_version, workflow_version_id,
                reporter, environment_json, status, steps_json,
                evidence_json, evidence_check_json, token_usage_json, token_saved_estimate, created_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                record["id"],
                record["source_resolution_id"],
                record["workflow_id"],
                record["workflow_version"],
                record["workflow_version_id"],
                record["reporter"],
                json.dumps(record["environment"], ensure_ascii=False),
                record["status"],
                json.dumps(record["steps"], ensure_ascii=False),
                json.dumps(record["evidence"], ensure_ascii=False),
                json.dumps(record["evidence_check"], ensure_ascii=False),
                json.dumps(record["token_usage"], ensure_ascii=False),
                record["token_saved_estimate"],
                record["created_at"],
            ),
        )
        trust_score = refresh_trust_score(conn, workflow_id, updated_at=now)
        audit_log_id = insert_audit_log(
            conn,
            actor=str(reporter) if reporter else None,
            action="workflow.execution_report.created",
            target_type="workflow",
            target_id=workflow_id,
            payload={
                "execution_report_id": report_id,
                "workflow_version": workflow_version,
                "workflow_version_id": workflow_version_id,
                "status": status,
                "token_saved_estimate": token_saved_estimate,
                "evidence_valid": evidence_check["valid"],
                "evidence_confidence": evidence_check["confidence"],
                "failure_category": evidence_check["failure_category"],
            },
            created_at=now,
        )
        conn.commit()

    record["trust_score"] = trust_score
    record["audit_log_id"] = audit_log_id
    return record

def execution_report_from_row(row: Any) -> dict[str, Any]:
    return {
        "id": row["id"],
        "source_resolution_id": row["source_resolution_id"],
        "workflow_id": row["workflow_id"],
        "workflow_version": int(row["workflow_version"]) if row["workflow_version"] is not None else None,
        "workflow_version_id": row["workflow_version_id"],
        "reporter": row["reporter"],
        "environment": json.loads(row["environment_json"] or "{}"),
        "status": row["status"],
        "steps": json.loads(row["steps_json"] or "[]"),
        "evidence": json.loads(row["evidence_json"] or "[]"),
        "evidence_check": json.loads(row["evidence_check_json"] or "{}"),
        "token_usage": json.loads(row["token_usage_json"] or "{}"),
        "token_saved_estimate": int(row["token_saved_estimate"] or 0),
        "created_at": row["created_at"],
    }


def list_execution_reports(workflow_id: str, limit: int = 50) -> list[dict[str, Any]]:
    with ensure_db(connect()) as conn:
        rows = conn.execute(
            "SELECT * FROM execution_reports WHERE workflow_id = ? ORDER BY created_at DESC LIMIT ?",
            (workflow_id, max(1, min(int(limit), 500))),
        ).fetchall()
    return [execution_report_from_row(row) for row in rows]


def trust_score_from_row(row: Any) -> dict[str, Any]:
    return {
        "workflow_id": row["workflow_id"],
        "trust_level": row["trust_level"],
        "success_count": int(row["success_count"]),
        "failure_count": int(row["failure_count"]),
        "evidence_pending_count": int(row["evidence_pending_count"] or 0),
        "environment_coverage": json.loads(row["environment_coverage_json"] or "[]"),
        "updated_at": row["updated_at"],
    }


def get_trust_score(workflow_id: str) -> dict[str, Any] | None:
    with ensure_db(connect()) as conn:
        row = conn.execute("SELECT * FROM trust_scores WHERE workflow_id = ?", (workflow_id,)).fetchone()
        if row:
            return trust_score_from_row(row)
        workflow = conn.execute("SELECT id FROM workflow_graphs WHERE id = ?", (workflow_id,)).fetchone()
        if not workflow:
            return None
        trust_score = refresh_trust_score(conn, workflow_id)
        conn.commit()
        return trust_score


def resolution_contribution_from_row(row: Any, *, include_bundle: bool = True) -> dict[str, Any]:
    record = {
        "id": row["id"],
        "bundle_version": row["bundle_version"],
        "contribution_type": row["contribution_type"],
        "title": row["title"],
        "status": row["status"],
        "digest": row["digest"],
        "semantic_fingerprint": row["semantic_fingerprint"],
        "near_duplicate_of": row["near_duplicate_of"],
        "validation": json.loads(row["validation_json"] or "{}"),
        "preview": json.loads(row["preview_json"] or "{}"),
        "linked_object_type": row["linked_object_type"],
        "linked_object_id": row["linked_object_id"],
        "owner_id": row["owner_id"],
        "visibility": row["visibility"],
        "team_id": row["team_id"],
        "reviewer": row["reviewer"],
        "review_notes": row["review_notes"],
        "reviewed_at": row["reviewed_at"],
        "published_at": row["published_at"],
        "last_verified_at": row["last_verified_at"],
        "supersedes_id": row["supersedes_id"],
        "source_type": row["source_type"],
        "created_at": row["created_at"],
        "updated_at": row["updated_at"],
    }
    if include_bundle:
        record["bundle"] = json.loads(row["bundle_json"])
    return record


def list_resolution_contributions(
    status: str | None = None,
    contribution_type: str | None = None,
    *,
    include_bundle: bool = True,
    limit: int = 100,
) -> list[dict[str, Any]]:
    clauses: list[str] = []
    params: list[Any] = []
    if status:
        clauses.append("status = ?")
        params.append(status)
    if contribution_type:
        clauses.append("contribution_type = ?")
        params.append(contribution_type)
    where = " WHERE " + " AND ".join(clauses) if clauses else ""
    params.append(max(1, min(int(limit), 500)))
    with ensure_db(connect()) as conn:
        rows = conn.execute(
            f"SELECT * FROM resolution_contributions{where} ORDER BY created_at DESC LIMIT ?",
            tuple(params),
        ).fetchall()
    return [resolution_contribution_from_row(row, include_bundle=include_bundle) for row in rows]


def get_resolution_contribution(contribution_id: str) -> dict[str, Any] | None:
    with ensure_db(connect()) as conn:
        row = conn.execute("SELECT * FROM resolution_contributions WHERE id = ?", (contribution_id,)).fetchone()
    return resolution_contribution_from_row(row) if row else None


def load_resolution_bundles(
    *,
    visibility: str = "public",
    owner_id: str | None = None,
    team_id: str | None = None,
) -> list[dict[str, Any]]:
    clauses = ["published_knowledge.status = 'published'"]
    params: list[Any] = []
    if visibility == "public":
        clauses.append("published_knowledge.visibility = 'public'")
    elif visibility == "owner":
        clauses.append("published_knowledge.visibility IN ('local', 'private') AND published_knowledge.owner_id = ?")
        params.append(owner_id or "")
    elif visibility == "team":
        clauses.append("published_knowledge.visibility = 'team' AND published_knowledge.team_id = ?")
        params.append(team_id or "")
    else:
        raise ValueError("visibility must be public, owner, or team")
    with ensure_db(connect()) as conn:
        rows = conn.execute(
            f"""
            SELECT published_knowledge.*, workflow_graphs.version AS canonical_workflow_version
            FROM published_knowledge
            LEFT JOIN workflow_graphs ON workflow_graphs.id = published_knowledge.workflow_id
            WHERE {' AND '.join(clauses)}
            ORDER BY published_knowledge.updated_at DESC
            """,
            tuple(params),
        ).fetchall()
    bundles: list[dict[str, Any]] = []
    for row in rows:
        bundle = json.loads(row["bundle_json"])
        verified_version = row["verified_workflow_version"]
        canonical_version = row["canonical_workflow_version"]
        freshness = "current"
        if verified_version and canonical_version and int(canonical_version) > int(verified_version):
            freshness = "stale_workflow_version"
        bundle["_publication"] = {
            "id": row["id"],
            "status": row["status"],
            "visibility": row["visibility"],
            "evidence_strength": row["evidence_strength"],
            "verified_workflow_version": verified_version,
            "canonical_workflow_version": canonical_version,
            "freshness": freshness,
            "last_verified_at": row["last_verified_at"],
        }
        bundles.append(bundle)
    return bundles


def list_published_knowledge(
    *,
    visibility: str = "public",
    owner_id: str | None = None,
    team_id: str | None = None,
    include_bundle: bool = False,
    limit: int = 100,
) -> list[dict[str, Any]]:
    clauses = ["published_knowledge.status = 'published'"]
    params: list[Any] = []
    if visibility == "public":
        clauses.append("published_knowledge.visibility = 'public'")
    elif visibility == "owner":
        clauses.append("published_knowledge.visibility IN ('local', 'private') AND published_knowledge.owner_id = ?")
        params.append(owner_id or "")
    elif visibility == "team":
        clauses.append("published_knowledge.visibility = 'team' AND published_knowledge.team_id = ?")
        params.append(team_id or "")
    else:
        raise ValueError("visibility must be public, owner, or team")
    params.append(max(1, min(int(limit), 500)))
    with ensure_db(connect()) as conn:
        rows = conn.execute(
            f"""
            SELECT published_knowledge.*, workflow_graphs.version AS canonical_workflow_version
            FROM published_knowledge
            LEFT JOIN workflow_graphs ON workflow_graphs.id = published_knowledge.workflow_id
            WHERE {' AND '.join(clauses)}
            ORDER BY published_knowledge.updated_at DESC LIMIT ?
            """,
            tuple(params),
        ).fetchall()
    records: list[dict[str, Any]] = []
    for row in rows:
        record = {
            "id": row["id"],
            "contribution_id": row["contribution_id"],
            "knowledge_type": row["knowledge_type"],
            "title": row["title"],
            "status": row["status"],
            "visibility": row["visibility"],
            "owner_id": row["owner_id"],
            "team_id": row["team_id"],
            "workflow_id": row["workflow_id"],
            "verified_workflow_version": row["verified_workflow_version"],
            "canonical_workflow_version": row["canonical_workflow_version"],
            "freshness": "stale_workflow_version" if row["verified_workflow_version"] and row["canonical_workflow_version"] and int(row["canonical_workflow_version"]) > int(row["verified_workflow_version"]) else "current",
            "version": int(row["version"]),
            "source_digest": row["source_digest"],
            "evidence_strength": row["evidence_strength"],
            "review": json.loads(row["review_json"] or "{}"),
            "last_verified_at": row["last_verified_at"],
            "created_at": row["created_at"],
            "updated_at": row["updated_at"],
        }
        if include_bundle:
            record["bundle"] = json.loads(row["bundle_json"])
        records.append(record)
    return records


def preview_resolution_contribution(bundle: dict[str, Any]) -> dict[str, Any]:
    with ensure_db(connect()) as conn:
        workflow_ids = {str(row["id"]) for row in conn.execute("SELECT id FROM workflow_graphs").fetchall()}
    return preview_resolution_bundle(bundle, existing_workflow_ids=workflow_ids)


def _route_resolution_contribution(bundle: dict[str, Any], actor: str | None) -> tuple[str | None, str | None, str]:
    contribution_type = str(bundle["contribution_type"])
    target = bundle.get("target") if isinstance(bundle.get("target"), dict) else {}
    workflow_id = str(target.get("workflow_id") or "")
    evidence = evidence_summaries(bundle)
    environment = bundle.get("environment") if isinstance(bundle.get("environment"), dict) else {}

    if contribution_type == "execution_report":
        return "workflow_execution_candidate", workflow_id, "pending_review"

    if contribution_type == "workflow_patch":
        payload = {
            "source_resolution_id": bundle.get("id"),
            "title": bundle.get("title"),
            "submitter": actor or (bundle.get("provenance") or {}).get("agent"),
            "environment": environment,
            "evidence": evidence,
            "patch": bundle.get("workflow_patch") or {},
        }
        linked = create_workflow_patch(workflow_id, payload)
        if not linked:
            raise ValueError(f"target workflow '{workflow_id}' does not exist")
        return "workflow_patch", linked["id"], "pending_review"

    if contribution_type == "new_workflow":
        workflow = bundle.get("workflow")
        if isinstance(workflow, dict):
            linked = create_submission(
                {
                    "source_resolution_id": bundle.get("id"),
                    "title": bundle.get("title"),
                    "submitter": actor or (bundle.get("provenance") or {}).get("agent"),
                    "environment": environment,
                    "evidence": evidence,
                    "problem_case": bundle.get("problem_case"),
                    "workflow": workflow,
                }
            )
            return "submission", linked["id"], "pending_review"
        workflow_ref = bundle.get("workflow_ref") if isinstance(bundle.get("workflow_ref"), dict) else {}
        return "workflow", workflow_ref.get("workflow_id"), "pending_review"

    return "diagnostic_insight", None, "pending_review"


def _create_resolution_contribution(bundle: dict[str, Any], actor: str | None = None) -> dict[str, Any]:
    preview = preview_resolution_contribution(bundle)
    digest = bundle_digest(bundle)
    semantic_fingerprint = semantic_resolution_fingerprint(bundle)
    with ensure_db(connect()) as conn:
        workflow_ids = {str(row["id"]) for row in conn.execute("SELECT id FROM workflow_graphs").fetchall()}

    validation = validate_resolution_bundle(bundle, require_consent=True, existing_workflow_ids=workflow_ids)
    if not validation["valid"]:
        raise ValueError("invalid resolution bundle: " + "; ".join(validation["errors"]))
    with ensure_db(connect()) as conn:
        duplicate = conn.execute("SELECT * FROM resolution_contributions WHERE digest = ?", (digest,)).fetchone()
        if duplicate:
            record = resolution_contribution_from_row(duplicate)
            record["duplicate"] = True
            return record
        id_conflict = conn.execute("SELECT digest FROM resolution_contributions WHERE id = ?", (bundle.get("id"),)).fetchone()
        if id_conflict:
            raise ValueError("resolution contribution id already exists with different content")
        near_duplicate = conn.execute(
            "SELECT id FROM resolution_contributions WHERE semantic_fingerprint = ? ORDER BY created_at DESC LIMIT 1",
            (semantic_fingerprint,),
        ).fetchone()
    linked_type, linked_id, status = _route_resolution_contribution(bundle, actor)
    now = utc_now()
    contribution_id = str(bundle["id"])
    privacy = bundle.get("privacy") if isinstance(bundle.get("privacy"), dict) else {}
    owner_id = actor or str((bundle.get("provenance") or {}).get("authenticated_principal") or (bundle.get("provenance") or {}).get("agent") or "agent")
    visibility = str(privacy.get("scope") or "local")
    team_id = str(privacy.get("team_id") or "").strip() or None
    supersedes_id = str(bundle.get("supersedes_id") or "").strip() or None
    near_duplicate_of = str(near_duplicate["id"]) if near_duplicate else None
    with ensure_db(connect()) as conn:
        conn.execute(
            """
            INSERT INTO resolution_contributions(
                id, bundle_version, contribution_type, title, status, digest,
                semantic_fingerprint, near_duplicate_of,
                bundle_json, validation_json, preview_json,
                linked_object_type, linked_object_id, owner_id, visibility, team_id,
                supersedes_id, source_type, created_at, updated_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 'agent', ?, ?)
            """,
            (
                contribution_id,
                bundle["bundle_version"],
                bundle["contribution_type"],
                bundle["title"],
                status,
                digest,
                semantic_fingerprint,
                near_duplicate_of,
                json.dumps(bundle, ensure_ascii=False),
                json.dumps(validation, ensure_ascii=False),
                json.dumps(preview, ensure_ascii=False),
                linked_type,
                linked_id,
                owner_id,
                visibility,
                team_id,
                supersedes_id,
                now,
                now,
            ),
        )
        audit_log_id = insert_audit_log(
            conn,
            actor=actor or str((bundle.get("provenance") or {}).get("agent") or "agent"),
            action="resolution.contribution.created",
            target_type="resolution_contribution",
            target_id=contribution_id,
            payload={"digest": digest, "semantic_fingerprint": semantic_fingerprint, "near_duplicate_of": near_duplicate_of, "contribution_type": bundle["contribution_type"], "linked_object_type": linked_type, "linked_object_id": linked_id},
            created_at=now,
        )
        conn.commit()
    record = get_resolution_contribution(contribution_id)
    assert record is not None
    record["audit_log_id"] = audit_log_id
    record["duplicate"] = False
    return record


def create_resolution_contribution(bundle: dict[str, Any], actor: str | None = None) -> dict[str, Any]:
    with RESOLUTION_MUTATION_LOCK:
        return _create_resolution_contribution(bundle, actor=actor)


def execution_payload_from_resolution(bundle: dict[str, Any], actor: str | None) -> dict[str, Any]:
    payload = dict(bundle.get("execution_report") or {})
    payload["source_resolution_id"] = bundle.get("id")
    payload.setdefault("environment", bundle.get("environment") if isinstance(bundle.get("environment"), dict) else {})
    payload.setdefault("evidence", evidence_summaries(bundle))
    payload.setdefault("reporter", actor or (bundle.get("provenance") or {}).get("agent"))
    return payload


def _resolution_link_review_action(action: str) -> str:
    if action in {"approve_public"}:
        return "approve_public"
    if action in {"approve_local", "approve_private", "approve_team"}:
        return "approve_private"
    return action


def _upsert_published_knowledge(
    conn: Any,
    contribution: dict[str, Any],
    *,
    visibility: str,
    reviewer: str,
    notes: str,
    evidence_strength: str,
    now: str,
) -> None:
    bundle = contribution["bundle"]
    workflow_id = (
        contribution.get("linked_object_id")
        if contribution.get("linked_object_type") in {"workflow", "workflow_execution_candidate"}
        else str(
            (bundle.get("target") or {}).get("workflow_id")
            or (bundle.get("workflow_ref") or {}).get("workflow_id")
            or (bundle.get("workflow") or {}).get("id")
            or ""
        ) or None
    )
    current = conn.execute(
        "SELECT version, created_at FROM published_knowledge WHERE contribution_id = ?",
        (contribution["id"],),
    ).fetchone()
    version = int(current["version"]) + 1 if current else 1
    created_at = current["created_at"] if current else now
    review = {
        "reviewer": reviewer,
        "notes": notes,
        "evidence_strength": evidence_strength,
        "reviewed_at": now,
    }
    target = bundle.get("target") if isinstance(bundle.get("target"), dict) else {}
    workflow_ref = bundle.get("workflow_ref") if isinstance(bundle.get("workflow_ref"), dict) else {}
    workflow_payload = bundle.get("workflow") if isinstance(bundle.get("workflow"), dict) else {}
    verified_workflow_version = target.get("workflow_version") or target.get("base_version") or workflow_ref.get("version") or workflow_payload.get("version")
    conn.execute(
        """
        INSERT INTO published_knowledge(
            id, contribution_id, knowledge_type, title, status, visibility,
            owner_id, team_id, workflow_id, verified_workflow_version, version, source_digest, bundle_json,
            evidence_strength, review_json, last_verified_at, created_at, updated_at
        ) VALUES (?, ?, ?, ?, 'published', ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        ON CONFLICT(contribution_id) DO UPDATE SET
            title = excluded.title,
            status = 'published',
            visibility = excluded.visibility,
            owner_id = excluded.owner_id,
            team_id = excluded.team_id,
            workflow_id = excluded.workflow_id,
            verified_workflow_version = excluded.verified_workflow_version,
            version = excluded.version,
            source_digest = excluded.source_digest,
            bundle_json = excluded.bundle_json,
            evidence_strength = excluded.evidence_strength,
            review_json = excluded.review_json,
            last_verified_at = excluded.last_verified_at,
            updated_at = excluded.updated_at
        """,
        (
            f"knowledge-{contribution['id']}",
            contribution["id"],
            contribution["contribution_type"],
            contribution["title"],
            visibility,
            contribution.get("owner_id"),
            contribution.get("team_id"),
            workflow_id,
            verified_workflow_version,
            version,
            contribution["digest"],
            json.dumps(bundle, ensure_ascii=False),
            evidence_strength,
            json.dumps(review, ensure_ascii=False),
            now,
            created_at,
            now,
        ),
    )
    supersedes_id = contribution.get("supersedes_id")
    if supersedes_id:
        conn.execute(
            "UPDATE published_knowledge SET status = 'deprecated', updated_at = ? WHERE contribution_id = ? AND status = 'published'",
            (now, supersedes_id),
        )
        conn.execute(
            "UPDATE resolution_contributions SET status = 'deprecated', updated_at = ? WHERE id = ? AND status = 'published'",
            (now, supersedes_id),
        )


def _review_resolution_contribution(contribution_id: str, payload: dict[str, Any]) -> dict[str, Any] | None:
    action = str(payload.get("action") or "").strip().casefold().replace("-", "_")
    if action not in RESOLUTION_REVIEW_ACTION_STATUS:
        allowed = ", ".join(sorted(RESOLUTION_REVIEW_ACTION_STATUS))
        raise ValueError(f"unsupported resolution review action '{action}'; allowed: {allowed}")
    reviewer = str(payload.get("reviewer") or payload.get("actor") or "local-reviewer")
    notes = str(payload.get("notes") or "")

    contribution = get_resolution_contribution(contribution_id)
    if not contribution:
        return None
    previous_status = contribution["status"]
    if action in RESOLUTION_APPROVAL_VISIBILITY and previous_status not in {"pending_review", "needs_changes"}:
        raise ValueError(f"resolution in status '{previous_status}' cannot be approved")
    if action in {"reject", "request_changes"} and previous_status not in {"pending_review", "needs_changes"}:
        raise ValueError(f"resolution in status '{previous_status}' cannot receive action '{action}'")
    if action in {"deprecate", "retract"} and previous_status != "published":
        raise ValueError(f"only published resolutions can be {action}ed")

    requested_visibility = str(contribution.get("visibility") or "local")
    publication_visibility = RESOLUTION_APPROVAL_VISIBILITY.get(action, requested_visibility)
    if action in RESOLUTION_APPROVAL_VISIBILITY:
        if VISIBILITY_RANK[publication_visibility] > VISIBILITY_RANK.get(requested_visibility, 0):
            raise ValueError("review cannot publish more broadly than the user-approved privacy scope")
        if publication_visibility == "team" and not contribution.get("team_id"):
            raise ValueError("team publication requires privacy.team_id")

    linked_result: dict[str, Any] | None = None
    if action in {"approve_local", "approve_private", "approve_team", "approve_public", "reject", "request_changes"}:
        linked_action = _resolution_link_review_action(action)
        linked_type = contribution.get("linked_object_type")
        linked_id = contribution.get("linked_object_id")
        if linked_type == "workflow_patch" and linked_id:
            linked_result = review_workflow_patch(
                linked_id,
                {"action": linked_action, "reviewer": reviewer, "notes": notes, "_skip_resolution_sync": True},
            )
        elif linked_type == "submission" and linked_id:
            linked_result = review_submission(
                linked_id,
                {"action": linked_action, "reviewer": reviewer, "notes": notes, "_skip_resolution_sync": True},
            )
        elif linked_type == "workflow_execution_candidate" and action in RESOLUTION_APPROVAL_VISIBILITY:
            workflow = get_workflow(str(linked_id or ""))
            if not workflow:
                raise ValueError("target workflow no longer exists")
            target = contribution["bundle"].get("target") if isinstance(contribution["bundle"].get("target"), dict) else {}
            verified_version = target.get("workflow_version")
            if int(verified_version or 0) != workflow.version:
                raise ValueError(
                    f"execution report verified workflow version {verified_version!r}, but canonical version is {workflow.version}; re-run verification before publication"
                )
            execution_payload = execution_payload_from_resolution(contribution["bundle"], contribution.get("owner_id"))
            status = normalize_execution_status(execution_payload.get("status"))
            steps = execution_payload.get("steps") if isinstance(execution_payload.get("steps"), list) else []
            evidence = [str(item) for item in execution_payload.get("evidence", [])] if isinstance(execution_payload.get("evidence"), list) else []
            evidence_check = build_execution_evidence_check(
                workflow,
                status,
                steps,
                evidence,
                execution_payload.get("failure_reason") or execution_payload.get("failure_category"),
            )
            if not evidence_check["valid"]:
                raise ValueError("execution report cannot be published until canonical-node verification evidence is valid: " + "; ".join(evidence_check["warnings"]))
            linked_result = create_execution_report(str(linked_id), execution_payload)
            assert linked_result is not None

    now = utc_now()
    new_status = RESOLUTION_REVIEW_ACTION_STATUS[action]
    evidence_strength = "reviewed"
    if linked_result and isinstance(linked_result.get("evidence_check"), dict):
        evidence_strength = f"reviewed_{linked_result['evidence_check'].get('confidence', 'unverified')}"
    review_id = str(uuid.uuid4())
    with ensure_db(connect()) as conn:
        linked_object_type = contribution.get("linked_object_type")
        linked_object_id = contribution.get("linked_object_id")
        if linked_result and contribution.get("linked_object_type") == "workflow_execution_candidate":
            linked_object_type = "execution_report"
            linked_object_id = linked_result["id"]
        conn.execute(
            """
            UPDATE resolution_contributions
            SET status = ?, visibility = ?, reviewer = ?, review_notes = ?, reviewed_at = ?,
                published_at = CASE WHEN ? = 'published' THEN ? ELSE published_at END,
                last_verified_at = CASE WHEN ? = 'published' THEN ? ELSE last_verified_at END,
                linked_object_type = ?, linked_object_id = ?, updated_at = ?
            WHERE id = ?
            """,
            (
                new_status,
                publication_visibility,
                reviewer,
                notes,
                now,
                new_status,
                now,
                new_status,
                now,
                linked_object_type,
                linked_object_id,
                now,
                contribution_id,
            ),
        )
        conn.execute(
            """
            INSERT INTO resolution_reviews(
                id, contribution_id, action, previous_status, new_status,
                reviewer, notes, evidence_strength, created_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (review_id, contribution_id, action, previous_status, new_status, reviewer, notes, evidence_strength, now),
        )
        contribution["linked_object_type"] = linked_object_type
        contribution["linked_object_id"] = linked_object_id
        contribution["visibility"] = publication_visibility
        if new_status == "published":
            _upsert_published_knowledge(
                conn,
                contribution,
                visibility=publication_visibility,
                reviewer=reviewer,
                notes=notes,
                evidence_strength=evidence_strength,
                now=now,
            )
        elif new_status in {"deprecated", "retracted", "rejected"}:
            conn.execute(
                "UPDATE published_knowledge SET status = ?, updated_at = ? WHERE contribution_id = ?",
                (new_status, now, contribution_id),
            )
        insert_audit_log(
            conn,
            actor=reviewer,
            action=f"resolution.{action}",
            target_type="resolution_contribution",
            target_id=contribution_id,
            payload={
                "previous_status": previous_status,
                "new_status": new_status,
                "visibility": publication_visibility,
                "evidence_strength": evidence_strength,
                "notes": notes,
            },
            created_at=now,
        )
        conn.commit()

    reviewed = get_resolution_contribution(contribution_id)
    assert reviewed is not None
    reviewed["review"] = {
        "id": review_id,
        "action": action,
        "reviewer": reviewer,
        "notes": notes,
        "evidence_strength": evidence_strength,
        "reviewed_at": now,
        "linked_result": linked_result,
    }
    return reviewed


def review_resolution_contribution(contribution_id: str, payload: dict[str, Any]) -> dict[str, Any] | None:
    with RESOLUTION_MUTATION_LOCK:
        return _review_resolution_contribution(contribution_id, payload)


def list_resolution_reviews(contribution_id: str) -> list[dict[str, Any]]:
    with ensure_db(connect()) as conn:
        rows = conn.execute(
            "SELECT * FROM resolution_reviews WHERE contribution_id = ? ORDER BY created_at DESC",
            (contribution_id,),
        ).fetchall()
    return [
        {
            "id": row["id"],
            "contribution_id": row["contribution_id"],
            "action": row["action"],
            "previous_status": row["previous_status"],
            "new_status": row["new_status"],
            "reviewer": row["reviewer"],
            "notes": row["notes"],
            "evidence_strength": row["evidence_strength"],
            "created_at": row["created_at"],
        }
        for row in rows
    ]


def get_resolution_proof(contribution_id: str) -> dict[str, Any] | None:
    record = get_resolution_contribution(contribution_id)
    if not record:
        return None
    bundle = record["bundle"]
    return {
        "resolution_id": contribution_id,
        "title": record["title"],
        "status": record["status"],
        "digest": record["digest"],
        "linked_object_type": record["linked_object_type"],
        "linked_object_id": record["linked_object_id"],
        "proof": bundle.get("proof") or {},
        "evidence_artifacts": bundle.get("evidence_artifacts") or [],
        "provenance": bundle.get("provenance") or {},
    }


def query_resolution_guidance(query: Query, matches: list[Match]) -> dict[str, Any]:
    return build_resolution_guidance(query, matches, load_resolution_bundles())


def get_resolution_template() -> dict[str, Any]:
    path = ROOT / ".agents" / "skills" / "contribute-resolution" / "assets" / "resolution-bundle.template.json"
    return json.loads(path.read_text(encoding="utf-8"))


def get_resolution_schema(schema_name: str) -> dict[str, Any] | None:
    filenames = {
        "resolution-bundle": "resolution-bundle.schema.json",
        "resolution-bundle.schema.json": "resolution-bundle.schema.json",
        "resolution-proof": "resolution-proof.schema.json",
        "resolution-proof.schema.json": "resolution-proof.schema.json",
        "guardian-commonness-aggregate": "guardian-commonness-aggregate.schema.json",
        "guardian-commonness-aggregate.schema.json": "guardian-commonness-aggregate.schema.json",
        "guardian-commonness-assessment": "guardian-commonness-assessment.schema.json",
        "guardian-commonness-assessment.schema.json": "guardian-commonness-assessment.schema.json",
        "guardian-screening-recommendation": "guardian-screening-recommendation.schema.json",
        "guardian-screening-recommendation.schema.json": "guardian-screening-recommendation.schema.json",
        "guardian-screening-outcome-aggregate": "guardian-screening-outcome-aggregate.schema.json",
        "guardian-screening-outcome-aggregate.schema.json": "guardian-screening-outcome-aggregate.schema.json",
        "guardian-screening-envelope": "guardian-screening-envelope.schema.json",
        "guardian-screening-envelope.schema.json": "guardian-screening-envelope.schema.json",
    }
    filename = filenames.get(schema_name)
    if not filename:
        return None
    return json.loads((ROOT / "schemas" / filename).read_text(encoding="utf-8"))


def contribution_protocol(base_url: str = "http://127.0.0.1:8765") -> dict[str, Any]:
    base = base_url.rstrip("/")
    return {
        "protocol": "agent-browser.resolution-bundle",
        "version": BUNDLE_VERSION,
        "principle": "Resolution Bundle is an immutable intake envelope. Only reviewed Published Knowledge enters retrieval.",
        "machine_readable_resources": {
            "template": f"{base}/v1/resolution-template",
            "bundle_schema": f"{base}/v1/schemas/resolution-bundle.schema.json",
            "proof_schema": f"{base}/v1/schemas/resolution-proof.schema.json",
            "preview": f"{base}/v1/resolution-contributions/preview",
            "submit": f"{base}/v1/resolution-contributions",
        },
        "workflow": [
            "Copy the template and record the problem, environment, investigation, evidence, proof, limitations, privacy, and provenance.",
            "Choose the factual route: execution_report, workflow_patch, new_workflow, or diagnostic_insight.",
            "Preview locally and resolve all validation and redaction errors.",
            "Show the complete upload_summary and exact digest to the user.",
            "After explicit approval, set consent.confirmed=true and consent.preview_digest to that digest.",
            "Submit the immutable bundle; publication still requires an independent review action.",
        ],
        "route_profiles": {
            "execution_report": {"requires": ["target workflow", "canonical node steps", "before/intervention/after", "passing verification", "evidence links"]},
            "workflow_patch": {"requires": ["target workflow", "patch", "regression-aware before/intervention/after", "passing verification", "evidence links"]},
            "new_workflow": {"requires": ["workflow or existing workflow_ref", "before/intervention/after", "passing verification", "evidence links"]},
            "diagnostic_insight": {"requires": ["observations or before evidence", "non-executable insight", "uncertainty and limitations"], "successful_intervention_required": False},
        },
        "trust": {
            "agent_declared_proof_level_is_advisory": True,
            "completeness_score_is_not_truth": True,
            "publication_requires_review": True,
            "analogy_and_negative_evidence_auto_execute": False,
        },
        "lifecycle": ["pending_review", "needs_changes", "published", "rejected", "deprecated", "retracted"],
    }


def agent_manifest(base_url: str = "http://127.0.0.1:8765", api_key_required: bool = False) -> dict[str, Any]:
    base = base_url.rstrip("/")
    return {
        "schema_version": "agent-browser.manifest.v1",
        "name": "Agent Browser / Agent Brokerage",
        "description": "Problem-solving workflow graph service for AI agents.",
        "base_url": base,
        "ui_url": f"{base}/",
        "api_version": "v1",
        "capabilities": [
            "query_problem_cases",
            "read_workflow_graphs",
            "read_workflow_versions",
            "compare_workflow_versions",
            "plan_workflow_execution",
            "create_local_contribution_drafts",
            "preview_resolution_bundles",
            "submit_resolution_bundles",
            "read_resolution_proofs",
            "discover_resolution_contribution_protocol",
            "review_resolution_contributions",
            "read_published_knowledge",
            "retrieve_diagnostic_analogies",
            "submit_workflow_candidates",
            "submit_workflow_patches",
            "read_workflow_patch_reviews",
            "review_workflow_patches",
            "review_workflow_patches_batch",
            "rollback_workflow_versions",
            "create_workflow_rollback_requests",
            "read_workflow_rollback_requests",
            "review_workflow_rollback_requests",
            "review_workflow_submissions",
            "submit_execution_reports",
            "read_trust_scores",
            "estimate_token_savings",
            "read_audit_logs",
            "run_local_guardian_checks",
            "read_guardian_incidents",
            "assess_guardian_commonness_from_count_aggregates",
            "read_shadow_screening_recommendations",
            "sign_shadow_screening_envelopes",
            "evaluate_local_shadow_screening_eligibility",
            "api_key_scoped_access",
            "mcp_tools",
        ],
        "endpoints": {
            "health": "/v1/health",
            "ready": "/v1/ready",
            "mcp": "/mcp",
            "query": "/v1/query",
            "cases": "/v1/cases",
            "workflows": "/v1/workflows",
            "workflow_detail": "/v1/workflows/{workflow_id}",
            "workflow_plan": "/v1/workflows/{workflow_id}/plan",
            "workflow_versions": "/v1/workflows/{workflow_id}/versions",
            "workflow_version_compare": "/v1/workflows/{workflow_id}/versions/compare",
            "workflow_rollback": "/v1/workflows/{workflow_id}/rollback",
            "workflow_rollback_requests": "/v1/rollback-requests",
            "workflow_rollback_request_create": "/v1/workflows/{workflow_id}/rollback-requests",
            "workflow_rollback_request_detail": "/v1/rollback-requests/{request_id}",
            "workflow_rollback_request_review": "/v1/rollback-requests/{request_id}/review",
            "workflow_execution_reports": "/v1/workflows/{workflow_id}/execution-reports",
            "workflow_trust_score": "/v1/workflows/{workflow_id}/trust-score",
            "workflow_patches": "/v1/workflows/{workflow_id}/patches",
            "workflow_patch_detail": "/v1/patches/{patch_id}",
            "workflow_patch_review": "/v1/patches/{patch_id}/review",
            "workflow_patch_batch_review": "/v1/patches/review-batch",
            "contribution_draft": "/v1/contributions/draft",
            "resolution_contribution_preview": "/v1/resolution-contributions/preview",
            "resolution_contributions": "/v1/resolution-contributions",
            "resolution_contribution_detail": "/v1/resolution-contributions/{resolution_id}",
            "resolution_proof": "/v1/resolution-proofs/{resolution_id}",
            "resolution_contribution_review": "/v1/resolution-contributions/{resolution_id}/review",
            "resolution_contribution_reviews": "/v1/resolution-contributions/{resolution_id}/reviews",
            "published_knowledge": "/v1/published-knowledge",
            "contribution_protocol": "/v1/contribution-protocol",
            "resolution_template": "/v1/resolution-template",
            "resolution_bundle_schema": "/v1/schemas/resolution-bundle.schema.json",
            "resolution_proof_schema": "/v1/schemas/resolution-proof.schema.json",
            "submissions": "/v1/submissions",
            "submission_detail": "/v1/submissions/{submission_id}",
            "submission_review": "/v1/submissions/{submission_id}/review",
            "audit_logs": "/v1/audit-logs",
            "guardian_check": "/v1/guardian/check",
            "guardian_incidents": "/v1/guardian/incidents",
            "guardian_commonness_assessments": "/v1/guardian/commonness-assessments",
            "guardian_screening_recommendations": "/v1/guardian/screening-recommendations",
            "guardian_screening_outcomes": "/v1/guardian/screening-outcomes",
            "guardian_signing_status": "/v1/guardian/signing-status",
            "guardian_screening_envelopes": "/v1/guardian/screening-envelopes",
            "guardian_screening_envelope_create": "/v1/guardian/screening-recommendations/{recommendation_id}/envelope",
            "guardian_screening_envelope_detail": "/v1/guardian/screening-envelopes/{envelope_id}",
            "guardian_screening_envelope_evaluate": "/v1/guardian/screening-envelopes/{envelope_id}/evaluate",
            "guardian_calibration_report": "/v1/guardian/calibration-report",
            "guardian_workflow_version_recurrence": "/v1/guardian/workflow-version-recurrence",
            "guardian_commonness_aggregate_schema": "/v1/schemas/guardian-commonness-aggregate.schema.json",
            "guardian_commonness_assessment_schema": "/v1/schemas/guardian-commonness-assessment.schema.json",
            "guardian_screening_recommendation_schema": "/v1/schemas/guardian-screening-recommendation.schema.json",
            "guardian_screening_outcome_aggregate_schema": "/v1/schemas/guardian-screening-outcome-aggregate.schema.json",
            "guardian_screening_envelope_schema": "/v1/schemas/guardian-screening-envelope.schema.json",
        },
        "mcp": {
            "endpoint": "/mcp",
            "transport": "streamable_http_json",
            "stdio_command": "python -m agent_browser.mcp_server",
            "tools": [
                "query_cases",
                "list_workflows",
                "get_workflow",
                "plan_workflow",
                "get_agent_manifest",
                "list_workflow_versions",
                "compare_workflow_versions",
                "list_execution_reports",
                "list_workflow_patches",
                "get_workflow_patch",
                "get_trust_score",
                "run_guardian_check",
                "list_guardian_incidents",
                "get_guardian_incident",
                "assess_guardian_commonness",
                "list_guardian_commonness",
                "list_guardian_screening",
                "record_guardian_screening_outcome",
                "list_guardian_screening_outcomes",
                "get_guardian_signing_status",
                "create_guardian_screening_envelope",
                "list_guardian_screening_envelopes",
                "get_guardian_screening_envelope",
                "evaluate_guardian_shadow_eligibility",
                "get_guardian_calibration_report",
                "list_guardian_workflow_recurrence",
                "link_guardian_workflow",
                "list_guardian_workflow_links",
                "create_contribution_draft",
                "get_contribution_protocol",
                "get_resolution_template",
                "preview_resolution_contribution",
                "submit_resolution_contribution",
                "list_resolution_contributions",
                "get_resolution_proof",
                "list_published_knowledge",
                "review_resolution_contribution",
                "submit_workflow_candidate",
                "report_execution",
                "submit_workflow_patch",
            ],
        },        "legacy_endpoints_supported": True,
        "risk_policy": {
            "auto_runnable_by_default": ["read_only"],
            "requires_confirmation": ["local_config", "configuration_change", "system_config", "destructive", "remote_execution", "unknown"],
        },
        "auth": {
            "current_mode": "api_key" if api_key_required else "local-dev-no-auth",
            "api_key_required": api_key_required,
            "header": "Authorization: Bearer <api_key>",
            "alternate_header": "X-Agent-Browser-Key",
            "scopes": [
                "query:read",
                "workflow:read",
                "draft:write",
                "contribution:write",
                "submission:write",
                "patch:write",
                "review:write",
                "report:write",
                "audit:read",
                "guardian:read",
                "guardian:run",
                "guardian:aggregate",
                "guardian:sign",
                "admin:write",
            ],
            "future_modes": ["oauth_app_authorization"],
        },
    }


def build_contribution_draft(payload: dict[str, Any]) -> ContributionDraft:
    observed_error, notes_a = redact_text(str(payload.get("observed_error", "")))
    evidence_raw = [str(item) for item in payload.get("evidence", [])]
    evidence = []
    notes: list[str] = list(notes_a)
    for item in evidence_raw:
        redacted, item_notes = redact_text(item)
        evidence.append(redacted)
        notes.extend(item_notes)
    return ContributionDraft(
        title=str(payload.get("title", "Untitled contribution draft")),
        environment=Environment.from_mapping(payload.get("environment")),
        observed_error=observed_error,
        evidence=evidence,
        steps=[str(item) for item in payload.get("steps", [])],
        verification=[str(item) for item in payload.get("verification", [])],
        risk=str(payload.get("risk", "unknown")),
        redaction_notes=sorted(set(notes)),
    )


def save_contribution_draft(draft: ContributionDraft, draft_dir: Path = DEFAULT_DRAFT_DIR) -> Path:
    draft_dir.mkdir(parents=True, exist_ok=True)
    safe_title = "".join(ch if ch.isalnum() else "-" for ch in draft.title.lower()).strip("-") or "draft"
    path = draft_dir / f"{safe_title}.json"
    path.write_text(json.dumps(asdict(draft), ensure_ascii=False, indent=2), encoding="utf-8")
    return path






















