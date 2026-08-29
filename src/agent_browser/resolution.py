from __future__ import annotations

import copy
import hashlib
import json
from dataclasses import asdict
from typing import Any

from .fingerprint import tokenize
from .models import Environment, Match, Query
from .redaction import redact_text
from .risk_scanner import scan_workflow
from .workflow_validator import validate_workflow


BUNDLE_VERSION = "1.0"
CONTRIBUTION_TYPES = {"execution_report", "workflow_patch", "new_workflow", "diagnostic_insight"}
PROOF_LEVELS = {
    "self_reported",
    "instrumented_local",
    "repeated_local",
    "independently_reproduced",
    "contested",
}
PROOF_LEVEL_RANK = {
    "contested": -1,
    "self_reported": 0,
    "instrumented_local": 1,
    "repeated_local": 2,
    "independently_reproduced": 3,
}
CONFIDENCE_LEVELS = {"low", "medium", "high"}
INSIGHT_TYPES = {
    "mechanism_claim",
    "diagnostic_pattern",
    "intervention_pattern",
    "verification_pattern",
    "negative_result",
}
PUBLIC_SCOPES = {"public", "team"}
EVIDENCE_TYPES = {"metric", "log", "command_output", "user_acceptance", "file_digest", "screenshot", "trace", "other"}
VERIFICATION_STATUSES = {"passed", "failed", "partial", "blocked"}
SENSITIVE_FIELD_TERMS = {
    "api_key", "apikey", "access_key", "secret", "secret_key", "password", "passwd", "token",
    "authorization", "cookie", "session", "hostname", "host_name", "computer_name", "device_serial",
    "serial_number", "machine_id", "user_name", "username", "email", "phone",
}
PLACEHOLDER_TEXTS = {
    "trust me", "todo", "tbd", "n/a", "na", "none", "unknown", "placeholder", "test", "lorem ipsum",
    "相信我", "待补充", "不知道", "无", "测试",
}
SEARCH_STOPWORDS = {
    "a", "an", "and", "app", "are", "as", "at", "be", "by", "for", "from", "has", "in", "is",
    "it", "of", "on", "or", "that", "the", "this", "to", "was", "when", "with",
}


def canonical_json(value: Any) -> str:
    return json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":"))


def bundle_digest(bundle: dict[str, Any]) -> str:
    payload = copy.deepcopy(bundle)
    consent = payload.get("consent")
    if isinstance(consent, dict):
        for key in ("confirmed", "confirmed_at", "confirmed_by", "preview_digest"):
            consent.pop(key, None)
    return hashlib.sha256(canonical_json(payload).encode("utf-8")).hexdigest()


def semantic_resolution_fingerprint(bundle: dict[str, Any]) -> str:
    problem = _dict(bundle.get("problem"))
    target = _dict(bundle.get("target"))
    workflow_ref = _dict(bundle.get("workflow_ref"))
    environment = _dict(bundle.get("environment"))
    text = " ".join(
        [
            str(bundle.get("contribution_type") or ""),
            str(problem.get("statement") or problem.get("summary") or ""),
            " ".join(_nonempty_strings(problem.get("symptoms"))),
            " ".join(_nonempty_strings(problem.get("problem_fingerprints"))),
            str(target.get("workflow_id") or workflow_ref.get("workflow_id") or ""),
            str(environment.get("os") or ""),
            str(environment.get("os_version") or ""),
            str(environment.get("tool") or ""),
            str(environment.get("tool_version") or ""),
        ]
    )
    normalized_terms = sorted(set(tokenize(text)))
    return hashlib.sha256(" ".join(normalized_terms).encode("utf-8")).hexdigest()[:24]


def _list(value: Any) -> list[Any]:
    return value if isinstance(value, list) else []


def _dict(value: Any) -> dict[str, Any]:
    return value if isinstance(value, dict) else {}


def _nonempty_strings(value: Any) -> list[str]:
    return [str(item).strip() for item in _list(value) if str(item).strip()]


def _environment_payload(value: Any) -> dict[str, Any]:
    if not isinstance(value, dict):
        return {}
    result = dict(value)
    result["tags"] = [str(tag) for tag in _list(value.get("tags")) if str(tag).strip()]
    return result


def evidence_ids(bundle: dict[str, Any]) -> set[str]:
    return {
        str(item.get("id"))
        for item in _list(bundle.get("evidence_artifacts"))
        if isinstance(item, dict) and item.get("id")
    }


def referenced_evidence_ids(bundle: dict[str, Any]) -> set[str]:
    proof = _dict(bundle.get("proof"))
    references: set[str] = set()
    for key in ("before", "intervention", "after"):
        for item in _list(proof.get(key)):
            if isinstance(item, dict):
                references.update(_nonempty_strings(item.get("evidence_refs")))
    for run in _list(proof.get("verification_runs")):
        if isinstance(run, dict):
            references.update(_nonempty_strings(run.get("evidence_refs")))
    for claim in _list(proof.get("claims")):
        if isinstance(claim, dict):
            references.update(_nonempty_strings(claim.get("evidence_refs")))
    for hypothesis in _list(proof.get("alternative_hypotheses")):
        if isinstance(hypothesis, dict):
            references.update(_nonempty_strings(hypothesis.get("evidence_refs")))
    for insight in _list(bundle.get("insights")):
        if isinstance(insight, dict):
            references.update(_nonempty_strings(insight.get("evidence_refs")))
    return references


def _scan_sensitive_strings(value: Any, path: str = "$") -> list[dict[str, str]]:
    findings: list[dict[str, str]] = []
    if isinstance(value, dict):
        for key, child in value.items():
            if key in {"sha256", "digest", "preview_digest"}:
                continue
            normalized_key = str(key).strip().casefold().replace("-", "_")
            if normalized_key in SENSITIVE_FIELD_TERMS or any(
                normalized_key.endswith(f"_{term}") for term in SENSITIVE_FIELD_TERMS
            ):
                findings.append({"path": f"{path}.{key}", "kind": "sensitive field name"})
            findings.extend(_scan_sensitive_strings(child, f"{path}.{key}"))
    elif isinstance(value, list):
        for index, child in enumerate(value):
            findings.extend(_scan_sensitive_strings(child, f"{path}[{index}]"))
    elif isinstance(value, str):
        safe_value = value.replace("127.0.0.1", "[LOOPBACK]").replace("0.0.0.0", "[UNSPECIFIED_ADDRESS]")
        redacted, notes = redact_text(safe_value)
        if redacted != safe_value:
            findings.extend({"path": path, "kind": note} for note in notes)
    return findings


def _meaningful_text(value: Any, *, minimum: int = 8) -> bool:
    text = " ".join(str(value or "").strip().casefold().split())
    return len(text) >= minimum and text not in PLACEHOLDER_TEXTS


def completeness_score(bundle: dict[str, Any]) -> int:
    """Score structural completeness only; this is not a truth or trust score."""
    proof = _dict(bundle.get("proof"))
    score = 0
    if str(proof.get("claim") or "").strip():
        score += 10
    if _list(proof.get("preconditions")):
        score += 5
    if _list(proof.get("before")):
        score += 10
    if _list(proof.get("intervention")):
        score += 10
    if _list(proof.get("after")):
        score += 10
    runs = [item for item in _list(proof.get("verification_runs")) if isinstance(item, dict)]
    if runs:
        score += 10
    if any(str(item.get("status") or "").casefold() in {"passed", "success", "resolved"} for item in runs):
        score += 10
    if referenced_evidence_ids(bundle):
        score += 10
    if _list(proof.get("alternative_hypotheses")):
        score += 10
    if "limitations" in proof:
        score += 5
    return max(0, min(100, score))


def proof_score(bundle: dict[str, Any]) -> int:
    """Backward-compatible alias for callers that have not migrated yet."""
    return completeness_score(bundle)


def _validate_proof_steps(proof: dict[str, Any], key: str, errors: list[str]) -> None:
    for index, item in enumerate(_list(proof.get(key))):
        path = f"proof.{key}[{index}]"
        if not isinstance(item, dict):
            errors.append(f"{path} must be an object")
            continue
        if not _meaningful_text(item.get("statement")):
            errors.append(f"{path}.statement must be meaningful and not a placeholder")
        if not isinstance(item.get("evidence_refs"), list):
            errors.append(f"{path}.evidence_refs must be an array")


def _validate_verification_runs(proof: dict[str, Any], errors: list[str]) -> list[dict[str, Any]]:
    runs: list[dict[str, Any]] = []
    for index, item in enumerate(_list(proof.get("verification_runs"))):
        path = f"proof.verification_runs[{index}]"
        if not isinstance(item, dict):
            errors.append(f"{path} must be an object")
            continue
        runs.append(item)
        if not str(item.get("id") or "").strip():
            errors.append(f"{path}.id is required")
        if str(item.get("status") or "").casefold() not in VERIFICATION_STATUSES:
            errors.append(f"{path}.status is unsupported")
        for field in ("expected", "actual"):
            if not _meaningful_text(item.get(field)):
                errors.append(f"{path}.{field} must be meaningful and not a placeholder")
        if not isinstance(item.get("evidence_refs"), list):
            errors.append(f"{path}.evidence_refs must be an array")
    return runs


def validate_resolution_bundle(
    bundle: dict[str, Any],
    *,
    require_consent: bool = False,
    existing_workflow_ids: set[str] | None = None,
) -> dict[str, Any]:
    errors: list[str] = []
    warnings: list[str] = []

    if not isinstance(bundle, dict):
        return {"valid": False, "errors": ["resolution bundle must be an object"], "warnings": [], "score": 0}

    required_objects = ("problem", "environment", "investigation", "proof", "privacy", "consent", "provenance")
    if str(bundle.get("bundle_version") or "") != BUNDLE_VERSION:
        errors.append(f"bundle_version must be '{BUNDLE_VERSION}'")
    if not str(bundle.get("id") or "").strip():
        errors.append("id is required")
    if not str(bundle.get("title") or "").strip():
        errors.append("title is required")
    contribution_type = str(bundle.get("contribution_type") or "")
    if contribution_type not in CONTRIBUTION_TYPES:
        errors.append("contribution_type must be execution_report, workflow_patch, new_workflow, or diagnostic_insight")
    for key in required_objects:
        if not isinstance(bundle.get(key), dict):
            errors.append(f"{key} must be an object")
    if not isinstance(bundle.get("evidence_artifacts"), list):
        errors.append("evidence_artifacts must be an array")

    problem = _dict(bundle.get("problem"))
    if not _meaningful_text(problem.get("statement") or problem.get("summary")):
        errors.append("problem.statement must be meaningful and not a placeholder")
    for key in ("symptoms", "problem_fingerprints"):
        if not isinstance(problem.get(key), list):
            errors.append(f"problem.{key} must be an array")
    if not _nonempty_strings(problem.get("symptoms")) and not _nonempty_strings(problem.get("problem_fingerprints")):
        warnings.append("problem should include symptoms or problem_fingerprints")

    environment = _environment_payload(bundle.get("environment"))
    if not any(environment.get(key) for key in ("os", "shell", "tool", "tool_version", "tags")):
        warnings.append("environment does not identify an OS, tool, shell, version, or tag")

    investigation = _dict(bundle.get("investigation"))
    for key in ("hypotheses", "observations", "failed_attempts"):
        if not isinstance(investigation.get(key), list):
            errors.append(f"investigation.{key} must be an array")

    proof = _dict(bundle.get("proof"))
    if not _meaningful_text(proof.get("claim")):
        errors.append("proof.claim must be meaningful and not a placeholder")
    proof_level = str(proof.get("proof_level") or "")
    if proof_level not in PROOF_LEVELS:
        errors.append("proof.proof_level is unsupported")
    if str(proof.get("confidence") or "") not in CONFIDENCE_LEVELS:
        errors.append("proof.confidence must be low, medium, or high")
    for key in ("preconditions", "before", "intervention", "after", "verification_runs", "limitations"):
        if not isinstance(proof.get(key), list):
            errors.append(f"proof.{key} must be an array")
    for key in ("before", "intervention", "after"):
        _validate_proof_steps(proof, key, errors)
    runs = _validate_verification_runs(proof, errors)
    proof_required_keys = ("before", "intervention", "after", "verification_runs")
    if contribution_type in {"execution_report", "workflow_patch", "new_workflow"}:
        for key in proof_required_keys:
            if isinstance(proof.get(key), list) and not proof.get(key):
                errors.append(f"{contribution_type} requires proof.{key} to contain at least one item")
    elif contribution_type == "diagnostic_insight":
        if not _list(proof.get("before")) and not _list(investigation.get("observations")):
            errors.append("diagnostic_insight requires proof.before or investigation.observations")
    if runs and not any(str(item.get("status") or "").casefold() == "passed" for item in runs):
        warnings.append("proof has no passing verification run")
    passed_runs = [item for item in runs if str(item.get("status") or "").casefold() == "passed"]
    if contribution_type in {"execution_report", "workflow_patch", "new_workflow"} and not passed_runs:
        errors.append(f"{contribution_type} requires at least one passing verification run")
    if proof_level == "repeated_local" and len(passed_runs) < 2:
        errors.append("repeated_local proof requires at least two passing verification runs")
    if proof_level == "independently_reproduced":
        principals = {str(item.get("principal") or "").strip() for item in passed_runs if str(item.get("principal") or "").strip()}
        if len(principals) < 2:
            errors.append("independently_reproduced proof requires passing runs from at least two identified principals")
    if proof_level == "self_reported" and proof.get("confidence") == "high":
        warnings.append("self_reported proof should not normally claim high confidence")
    if not _list(proof.get("alternative_hypotheses")):
        warnings.append("proof does not document alternative hypotheses")
    if isinstance(proof.get("limitations"), list) and not proof.get("limitations"):
        warnings.append("proof limitations are empty; confirm the claim is not over-generalized")

    artifact_ids = evidence_ids(bundle)
    if len(artifact_ids) != len(
        [item for item in _list(bundle.get("evidence_artifacts")) if isinstance(item, dict) and item.get("id")]
    ):
        errors.append("evidence artifact ids must be unique")
    for artifact in _list(bundle.get("evidence_artifacts")):
        if not isinstance(artifact, dict):
            errors.append("evidence_artifacts items must be objects")
            continue
        if not artifact.get("id") or not _meaningful_text(artifact.get("summary")):
            errors.append("each evidence artifact requires an id and meaningful, non-placeholder summary")
        if artifact.get("type") not in EVIDENCE_TYPES:
            errors.append(f"evidence artifact '{artifact.get('id', '<missing>')}' has unsupported type")
        if artifact.get("redaction_status") not in {"not_needed", "redacted", "reviewed"}:
            errors.append(f"evidence artifact '{artifact.get('id', '<missing>')}' requires a redaction_status")
    missing_references = sorted(referenced_evidence_ids(bundle) - artifact_ids)
    if missing_references:
        errors.append("unknown evidence references: " + ", ".join(missing_references))
    if not referenced_evidence_ids(bundle):
        warnings.append("proof and insights do not reference evidence artifacts")
    if contribution_type in {"execution_report", "workflow_patch", "new_workflow"} and not referenced_evidence_ids(bundle):
        errors.append(f"{contribution_type} requires evidence-linked proof")

    target = _dict(bundle.get("target"))
    workflow_id = str(target.get("workflow_id") or "").strip()
    if contribution_type in {"execution_report", "workflow_patch"} and not workflow_id:
        errors.append(f"{contribution_type} requires target.workflow_id")
    if contribution_type == "execution_report" and not isinstance(target.get("workflow_version"), int):
        errors.append("execution_report requires target.workflow_version")
    if contribution_type == "workflow_patch" and not isinstance(target.get("base_version"), int):
        errors.append("workflow_patch requires target.base_version")
    if existing_workflow_ids is not None and workflow_id and workflow_id not in existing_workflow_ids:
        errors.append(f"target workflow '{workflow_id}' does not exist")
    if contribution_type == "execution_report":
        execution_report = bundle.get("execution_report")
        if not isinstance(execution_report, dict):
            errors.append("execution_report contribution requires execution_report object")
        else:
            if str(execution_report.get("status") or "").casefold() not in {"success", "resolved", "failure", "failed", "partial", "blocked"}:
                errors.append("execution_report.status is unsupported")
            if not isinstance(execution_report.get("steps"), list) or not execution_report.get("steps"):
                errors.append("execution_report.steps must contain canonical workflow node results")
            for index, step in enumerate(_list(execution_report.get("steps"))):
                if not isinstance(step, dict):
                    errors.append(f"execution_report.steps[{index}] must be an object")
                    continue
                if not str(step.get("node_id") or "").strip():
                    errors.append(f"execution_report.steps[{index}].node_id is required")
                if not str(step.get("status") or "").strip():
                    errors.append(f"execution_report.steps[{index}].status is required")
    if contribution_type == "workflow_patch" and not isinstance(bundle.get("workflow_patch"), dict):
        errors.append("workflow_patch contribution requires workflow_patch object")
    if contribution_type == "new_workflow":
        workflow = bundle.get("workflow")
        workflow_ref = _dict(bundle.get("workflow_ref"))
        if not isinstance(workflow, dict) and not workflow_ref.get("workflow_id"):
            errors.append("new_workflow contribution requires workflow or workflow_ref")
        if not isinstance(workflow, dict) and workflow_ref.get("workflow_id") and not isinstance(workflow_ref.get("version"), int):
            errors.append("new_workflow workflow_ref requires version")
        if existing_workflow_ids is not None and workflow_ref.get("workflow_id") and workflow_ref.get("workflow_id") not in existing_workflow_ids:
            errors.append(f"workflow_ref '{workflow_ref.get('workflow_id')}' does not exist")
        if isinstance(workflow, dict):
            validation = validate_workflow(workflow)
            errors.extend(f"workflow: {message}" for message in validation["errors"])
            warnings.extend(f"workflow: {message}" for message in validation["warnings"])
            risk_scan = scan_workflow(workflow)
            if risk_scan.get("status") == "blocked":
                errors.append("workflow is blocked by the command risk scanner")
            elif risk_scan.get("status") == "review_required":
                warnings.append("workflow requires human risk review")
    if contribution_type == "diagnostic_insight" and not _list(bundle.get("insights")):
        errors.append("diagnostic_insight contribution requires insights")

    for insight in _list(bundle.get("insights")):
        if not isinstance(insight, dict):
            errors.append("insights items must be objects")
            continue
        if insight.get("type") not in INSIGHT_TYPES:
            errors.append(f"insight '{insight.get('id', '<missing>')}' has unsupported type")
        if not str(insight.get("id") or "").strip():
            errors.append("each insight requires id")
        if not _meaningful_text(insight.get("statement")):
            errors.append(f"insight '{insight.get('id', '<missing>')}' requires a meaningful, non-placeholder statement")
        if not isinstance(insight.get("evidence_refs"), list):
            errors.append(f"insight '{insight.get('id', '<missing>')}' evidence_refs must be an array")
        if insight.get("auto_execute") is not False:
            errors.append(f"insight '{insight.get('id', '<missing>')}' must set auto_execute=false")

    privacy = _dict(bundle.get("privacy"))
    scope = str(privacy.get("scope") or "local")
    if scope not in {"local", "private", "team", "public"}:
        errors.append("privacy.scope is unsupported")
    if privacy.get("redaction_status") not in {"not_needed", "redacted", "reviewed"}:
        errors.append("privacy.redaction_status is required")
    sensitive_findings = _scan_sensitive_strings(bundle)
    if sensitive_findings and scope in PUBLIC_SCOPES:
        errors.append("public/team bundle still contains values matched by the redaction policy")
    elif sensitive_findings:
        warnings.append("bundle contains values matched by the redaction policy")

    consent = _dict(bundle.get("consent"))
    digest = bundle_digest(bundle)
    if require_consent:
        if consent.get("confirmed") is not True:
            errors.append("consent.confirmed=true is required before submission")
        if str(consent.get("preview_digest") or "") != digest:
            errors.append("consent.preview_digest must match the current local preview digest")

    provenance = _dict(bundle.get("provenance"))
    for key in ("agent", "source"):
        if not _meaningful_text(provenance.get(key), minimum=2):
            errors.append(f"provenance.{key} is required and must not be a placeholder")

    score = completeness_score(bundle)
    score -= min(40, 15 * len(errors))
    score -= min(20, 3 * len(warnings))
    return {
        "valid": not errors,
        "errors": sorted(set(errors)),
        "warnings": sorted(set(warnings)),
        "score": max(0, min(100, score)),
        "completeness_score": completeness_score(bundle),
        "proof_score": completeness_score(bundle),
        "score_kind": "structural_completeness_not_truth",
        "declared_proof_level": proof_level or None,
        "proof_level": proof_level or None,
        "evidence_strength": "contested" if proof_level == "contested" else "unverified",
        "review_required_for_publication": True,
        "evidence_artifact_count": len(artifact_ids),
        "referenced_evidence_count": len(referenced_evidence_ids(bundle)),
        "sensitive_findings": sensitive_findings,
        "digest": digest,
    }


def contribution_route(contribution_type: str) -> dict[str, str]:
    routes = {
        "execution_report": {"object_type": "execution_report", "required_scope": "contribution:write"},
        "workflow_patch": {"object_type": "workflow_patch", "required_scope": "contribution:write"},
        "new_workflow": {"object_type": "submission", "required_scope": "contribution:write"},
        "diagnostic_insight": {"object_type": "diagnostic_insight", "required_scope": "contribution:write"},
    }
    return routes.get(contribution_type, {"object_type": "unknown", "required_scope": "contribution:write"})


def preview_resolution_bundle(bundle: dict[str, Any], *, existing_workflow_ids: set[str] | None = None) -> dict[str, Any]:
    validation = validate_resolution_bundle(bundle, existing_workflow_ids=existing_workflow_ids)
    proof = _dict(bundle.get("proof"))
    privacy = _dict(bundle.get("privacy"))
    route = contribution_route(str(bundle.get("contribution_type") or ""))
    if bundle.get("contribution_type") == "new_workflow" and not isinstance(bundle.get("workflow"), dict) and _dict(bundle.get("workflow_ref")).get("workflow_id"):
        route = {"object_type": "workflow_reference", "required_scope": "contribution:write"}
    return {
        "digest": validation["digest"],
        "semantic_fingerprint": semantic_resolution_fingerprint(bundle),
        "valid": validation["valid"],
        "validation": validation,
        "route": route,
        "upload_summary": {
            "id": bundle.get("id"),
            "title": bundle.get("title"),
            "contribution_type": bundle.get("contribution_type"),
            "problem": copy.deepcopy(_dict(bundle.get("problem"))),
            "environment": copy.deepcopy(_dict(bundle.get("environment"))),
            "investigation": copy.deepcopy(_dict(bundle.get("investigation"))),
            "privacy_scope": privacy.get("scope", "local"),
            "privacy": copy.deepcopy(privacy),
            "evidence_artifact_count": validation["evidence_artifact_count"],
            "evidence_artifacts": copy.deepcopy(_list(bundle.get("evidence_artifacts"))),
            "proof_level": proof.get("proof_level"),
            "proof_claim": proof.get("claim"),
            "proof_chain": {
                "before": copy.deepcopy(_list(proof.get("before"))),
                "intervention": copy.deepcopy(_list(proof.get("intervention"))),
                "after": copy.deepcopy(_list(proof.get("after"))),
                "verification_runs": copy.deepcopy(_list(proof.get("verification_runs"))),
                "alternative_hypotheses": copy.deepcopy(_list(proof.get("alternative_hypotheses"))),
            },
            "limitations": _list(proof.get("limitations")),
            "provenance": copy.deepcopy(_dict(bundle.get("provenance"))),
            "sensitive_findings": copy.deepcopy(validation["sensitive_findings"]),
            "redaction_removed_fields": copy.deepcopy(_list(privacy.get("removed_fields"))),
        },
        "user_confirmation_required": True,
        "confirmation_instruction": "Set consent.confirmed=true and consent.preview_digest to this digest only after the user approves this exact preview.",
    }


def evidence_summaries(bundle: dict[str, Any]) -> list[str]:
    return [
        str(item.get("summary"))
        for item in _list(bundle.get("evidence_artifacts"))
        if isinstance(item, dict) and str(item.get("summary") or "").strip()
    ]


def _case_environment_mismatches(query_environment: Environment, bundle_environment: dict[str, Any]) -> list[str]:
    mismatches: list[str] = []
    for field in ("os", "os_version", "architecture", "shell", "tool", "tool_version", "runtime"):
        query_value = getattr(query_environment, field)
        bundle_value = bundle_environment.get(field)
        if query_value and bundle_value and str(query_value).casefold() not in str(bundle_value).casefold() and str(bundle_value).casefold() not in str(query_value).casefold():
            mismatches.append(field)
    bundle_attributes = _dict(bundle_environment.get("attributes"))
    for key, query_value in query_environment.attributes.items():
        bundle_value = bundle_attributes.get(key)
        if query_value is not None and bundle_value is not None and str(query_value).casefold() != str(bundle_value).casefold():
            mismatches.append(f"attributes.{key}")
    return mismatches


def _bundle_search_text(bundle: dict[str, Any]) -> str:
    problem = _dict(bundle.get("problem"))
    parts = [
        str(bundle.get("title") or ""),
        str(problem.get("statement") or problem.get("summary") or ""),
        " ".join(_nonempty_strings(problem.get("symptoms"))),
        " ".join(_nonempty_strings(problem.get("problem_fingerprints"))),
    ]
    return " ".join(parts)


def _meaningful_search_term(term: str) -> bool:
    return (len(term) > 2 or any("\u3400" <= char <= "\u9fff" for char in term)) and term not in SEARCH_STOPWORDS


def build_resolution_guidance(query: Query, matches: list[Match], bundles: list[dict[str, Any]]) -> dict[str, Any]:
    execution_candidates: list[dict[str, Any]] = []
    excluded_execution_candidates: list[dict[str, Any]] = []
    for match in matches:
        mismatches = list(match.ranking_signals.get("environment_mismatch") or [])
        trust_level = str(match.ranking_signals.get("trust_level") or "structured")
        meaningful_match_terms = {
            term.casefold()
            for term in match.matched_terms
            if _meaningful_search_term(term.casefold())
        }
        exclusion_reasons: list[str] = []
        if trust_level in {"contested", "rejected", "retracted", "deprecated"}:
            exclusion_reasons.append(f"workflow trust state is {trust_level}")
        if mismatches:
            exclusion_reasons.append("environment mismatch: " + ", ".join(mismatches))
        if (match.score < 6 and float(match.ranking_signals.get("fingerprint_score") or 0) <= 0) or len(meaningful_match_terms) < 2:
            exclusion_reasons.append("insufficient exact-match evidence")
        if exclusion_reasons:
            excluded_execution_candidates.append(
                {
                    "case_id": match.case.id,
                    "title": match.case.title,
                    "workflow_ids": match.case.workflow_ids,
                    "auto_execute": False,
                    "reasons": exclusion_reasons,
                }
            )
            continue
        execution_candidates.append(
            {
                "case_id": match.case.id,
                "title": match.case.title,
                "workflow_ids": match.case.workflow_ids,
                "score": match.score,
                "matched_terms": match.matched_terms,
                "applicability": "candidate",
                "requires_local_plan_and_policy_check": True,
                "trust_level": trust_level,
            }
        )

    query_terms = {term for term in tokenize(query.text) if _meaningful_search_term(term)}
    diagnostic_analogies: list[dict[str, Any]] = []
    negative_evidence: list[dict[str, Any]] = []
    for bundle in bundles:
        bundle_terms = set(tokenize(_bundle_search_text(bundle)))
        base_overlap = query_terms & bundle_terms
        environment = _environment_payload(bundle.get("environment"))
        applicability_gaps = _case_environment_mismatches(query.environment, environment)
        proof = _dict(bundle.get("proof"))
        publication = _dict(bundle.get("_publication"))
        target = _dict(bundle.get("target"))
        workflow_ref = _dict(bundle.get("workflow_ref"))
        for insight in _list(bundle.get("insights")):
            if not isinstance(insight, dict):
                continue
            insight_terms = set(tokenize(str(insight.get("statement") or "")))
            matched_terms = sorted(query_terms & (bundle_terms | insight_terms))
            if len(matched_terms) < 2:
                continue
            score = len(matched_terms) + (0.5 * len(base_overlap)) + max(0, PROOF_LEVEL_RANK.get(str(proof.get("proof_level") or ""), 0))
            item = {
                "id": insight.get("id"),
                "type": insight.get("type"),
                "statement": insight.get("statement"),
                "score": round(score, 3),
                "matched_terms": matched_terms,
                "why_relevant": [f"Shared terms: {', '.join(matched_terms[:8])}"] if matched_terms else [],
                "applicability_gaps": applicability_gaps,
                "auto_execute": False,
                "source": {
                    "resolution_id": bundle.get("id"),
                    "workflow_id": target.get("workflow_id") or workflow_ref.get("workflow_id"),
                    "proof_level": proof.get("proof_level"),
                    "confidence": proof.get("confidence"),
                    "evidence_strength": publication.get("evidence_strength", "unverified"),
                    "freshness": publication.get("freshness", "unknown"),
                    "verified_workflow_version": publication.get("verified_workflow_version"),
                    "canonical_workflow_version": publication.get("canonical_workflow_version"),
                },
            }
            if insight.get("type") == "negative_result":
                negative_evidence.append(item)
            else:
                diagnostic_analogies.append(item)

    diagnostic_analogies.sort(key=lambda item: item["score"], reverse=True)
    negative_evidence.sort(key=lambda item: item["score"], reverse=True)
    if execution_candidates:
        mode = "exact_or_compatible"
    elif diagnostic_analogies or negative_evidence:
        mode = "analogical"
    else:
        mode = "no_match"
    return {
        "mode": mode,
        "execution_candidates": execution_candidates,
        "excluded_execution_candidates": excluded_execution_candidates,
        "diagnostic_analogies": diagnostic_analogies[:10],
        "negative_evidence": negative_evidence[:10],
        "next_questions": [
            "Which exact user interaction or command fails first?",
            "What changed immediately before the problem appeared?",
            "Which environment versions, permissions, proxy, and sandbox conditions are relevant?",
            "What objective before/after signal would prove the original problem is resolved?",
        ] if mode == "no_match" else [],
        "safety_note": "Only execution_candidates may proceed to local planning. Analogies and negative evidence are investigation aids and must never auto-execute.",
    }


def environment_as_dict(environment: Environment) -> dict[str, Any]:
    return asdict(environment)
