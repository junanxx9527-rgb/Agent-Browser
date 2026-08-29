from __future__ import annotations

import hashlib
import json
import threading
import uuid
from collections import Counter
from datetime import datetime, timedelta, timezone
from typing import Any

from .database import connect, ensure_db, utc_now
from .prevalence import (
    assess_problem_commonness_from_aggregate,
    build_screening_recommendation,
    validate_commonness_aggregate,
    wilson_score_interval,
)

SHADOW_ANALYSIS_LOCK = threading.RLock()
OUTCOME_SCHEMA_VERSION = "guardian.screening-outcome-aggregate.v1"
OUTCOME_SOURCE_TYPES = {
    "human_review",
    "controlled_reproduction",
    "support_followup",
    "longitudinal_guardian_verification",
    "external_audit",
}
OUTCOME_SELECTION_METHODS = {
    "random_cohort",
    "stratified_cohort",
    "incident_followup",
    "controlled_benchmark",
}
REPRESENTATIVE_SELECTION_METHODS = {"random_cohort", "stratified_cohort"}
OUTCOME_CONSENT_SCOPES = {"local_only", "team_aggregate", "public_aggregate"}
OUTCOME_COUNT_KEYS = {
    "screened_subject_count",
    "true_positive_count",
    "false_positive_count",
    "true_negative_count",
    "false_negative_count",
    "inconclusive_count",
}
DEFAULT_GRAY_REVIEW_POLICY = {
    "minimum_representative_evaluated_count": 100,
    "minimum_representative_windows": 3,
    "minimum_independent_source_types": 2,
    "maximum_inconclusive_ratio": 0.1,
    "minimum_precision_lower_bound": {
        "irreversible": 0.70,
        "common_high_risk": 0.75,
        "recurring": 0.80,
        "common": 0.85,
    },
    "minimum_recall_lower_bound": {
        "irreversible": 0.95,
        "common_high_risk": 0.90,
        "recurring": 0.85,
        "common": 0.80,
    },
    "maximum_false_positive_rate_upper_bound": {
        "irreversible": 0.15,
        "common_high_risk": 0.10,
        "recurring": 0.08,
        "common": 0.05,
    },
}


def _canonical_digest(value: dict[str, Any]) -> str:
    canonical = json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()


def _assessment_from_row(row: Any) -> dict[str, Any]:
    return {
        "id": row["id"],
        "source_digest": row["source_digest"],
        "problem_id": row["problem_id"],
        "cohort_id": row["cohort_id"],
        "risk_class": row["risk_class"],
        "state": row["state"],
        "window_start": row["window_start"],
        "window_end": row["window_end"],
        "mode": row["mode"],
        "aggregate": json.loads(row["aggregate_json"]),
        "assessment": json.loads(row["assessment_json"]),
        "created_at": row["created_at"],
    }


def _recommendation_from_row(row: Any) -> dict[str, Any]:
    return {
        "id": row["id"],
        "assessment_id": row["assessment_id"],
        "problem_id": row["problem_id"],
        "risk_class": row["risk_class"],
        "status": row["status"],
        "intensity": row["intensity"],
        "detector_id": row["detector_id"],
        "detector_version": row["detector_version"],
        "recommendation": json.loads(row["recommendation_json"]),
        "created_at": row["created_at"],
    }


def _outcome_from_row(row: Any) -> dict[str, Any]:
    return {
        "id": row["id"],
        "source_digest": row["source_digest"],
        "evaluation_id": row["evaluation_id"],
        "recommendation_id": row["recommendation_id"],
        "assessment_id": row["assessment_id"],
        "problem_id": row["problem_id"],
        "risk_class": row["risk_class"],
        "cohort_id": row["cohort_id"],
        "detector_id": row["detector_id"],
        "detector_version": row["detector_version"],
        "window_start": row["window_start"],
        "window_end": row["window_end"],
        "evidence_source_type": row["evidence_source_type"],
        "selection_method": row["selection_method"],
        "outcome": json.loads(row["outcome_json"]),
        "created_at": row["created_at"],
    }


def _array_paths(value: Any, path: str = "$") -> list[str]:
    paths: list[str] = []
    if isinstance(value, dict):
        for key, nested in value.items():
            paths.extend(_array_paths(nested, f"{path}.{key}"))
    elif isinstance(value, list):
        paths.append(path)
    return paths


def _raw_identity_keys(value: Any) -> list[str]:
    findings: list[str] = []
    forbidden = {
        "user_ids",
        "users",
        "device_ids",
        "devices",
        "host_ids",
        "hosts",
        "subject_ids",
        "subjects",
        "affected_subject_ids",
        "eligible_subject_ids",
    }
    if isinstance(value, dict):
        for key, nested in value.items():
            normalized = str(key).casefold()
            if normalized in forbidden or normalized.endswith("_subject_ids"):
                findings.append(str(key))
            findings.extend(_raw_identity_keys(nested))
    elif isinstance(value, list):
        for nested in value:
            findings.extend(_raw_identity_keys(nested))
    return findings


def _parse_timestamp(value: Any, field: str, errors: list[str]) -> datetime | None:
    text = str(value or "").strip()
    if not text:
        errors.append(f"{field} is required")
        return None
    try:
        parsed = datetime.fromisoformat(text.replace("Z", "+00:00"))
        if parsed.tzinfo is None:
            errors.append(f"{field} must include a timezone offset")
            return None
        return parsed
    except ValueError:
        errors.append(f"{field} must be an ISO 8601 timestamp")
        return None


def validate_guardian_screening_outcome_aggregate(payload: dict[str, Any]) -> dict[str, Any]:
    errors: list[str] = []
    allowed = {
        "schema_version",
        "evaluation_id",
        "recommendation_id",
        "cohort_id",
        "window",
        "evidence_source",
        "counts",
    }
    unexpected = sorted(set(payload) - allowed)
    if unexpected:
        errors.append(f"unknown outcome fields: {', '.join(unexpected)}")
    if payload.get("schema_version") != OUTCOME_SCHEMA_VERSION:
        errors.append(f"schema_version must be {OUTCOME_SCHEMA_VERSION}")
    for field in ("evaluation_id", "recommendation_id", "cohort_id"):
        if not str(payload.get(field) or "").strip():
            errors.append(f"{field} is required")
    evaluation_id = str(payload.get("evaluation_id") or "").strip()
    if (
        not evaluation_id.isascii()
        or len(evaluation_id) > 128
        or any(not (char.isalnum() or char in "._:-") for char in evaluation_id)
    ):
        errors.append("evaluation_id must be at most 128 non-identifying token characters")
    window = payload.get("window")
    if not isinstance(window, dict):
        errors.append("window must be an object")
        window = {}
    elif set(window) - {"start", "end"}:
        errors.append(f"unknown window fields: {', '.join(sorted(set(window) - {'start', 'end'}))}")
    start = _parse_timestamp(window.get("start"), "window.start", errors)
    end = _parse_timestamp(window.get("end"), "window.end", errors)
    if start and end and end <= start:
        errors.append("window.end must be after window.start")

    source = payload.get("evidence_source")
    if not isinstance(source, dict):
        errors.append("evidence_source must be an object")
        source = {}
    else:
        unknown_source = sorted(set(source) - {"type", "selection_method", "reviewer_count", "consent_scope"})
        if unknown_source:
            errors.append(f"unknown evidence_source fields: {', '.join(unknown_source)}")
    if source.get("type") not in OUTCOME_SOURCE_TYPES:
        errors.append("evidence_source.type is unsupported")
    if source.get("selection_method") not in OUTCOME_SELECTION_METHODS:
        errors.append("evidence_source.selection_method is unsupported")
    reviewer_count = source.get("reviewer_count")
    if not isinstance(reviewer_count, int) or isinstance(reviewer_count, bool) or reviewer_count < 1:
        errors.append("evidence_source.reviewer_count must be a positive integer")
    if source.get("consent_scope") not in OUTCOME_CONSENT_SCOPES:
        errors.append("evidence_source.consent_scope is unsupported")

    counts = payload.get("counts")
    normalized_counts: dict[str, int] = {}
    if not isinstance(counts, dict):
        errors.append("counts must be an object")
        counts = {}
    else:
        missing_counts = sorted(OUTCOME_COUNT_KEYS - set(counts))
        unknown_counts = sorted(set(counts) - OUTCOME_COUNT_KEYS)
        if missing_counts:
            errors.append(f"missing count fields: {', '.join(missing_counts)}")
        if unknown_counts:
            errors.append(f"unknown count fields: {', '.join(unknown_counts)}")
    for key in OUTCOME_COUNT_KEYS:
        value = counts.get(key)
        if not isinstance(value, int) or isinstance(value, bool) or value < 0:
            errors.append(f"counts.{key} must be a non-negative integer")
        else:
            normalized_counts[key] = value
    screened = normalized_counts.get("screened_subject_count", 0)
    classified = sum(
        normalized_counts.get(key, 0)
        for key in OUTCOME_COUNT_KEYS
        if key != "screened_subject_count"
    )
    if screened < 1:
        errors.append("counts.screened_subject_count must be positive")
    if normalized_counts and classified != screened:
        errors.append("confusion-matrix counts plus inconclusive_count must equal screened_subject_count")
    arrays = sorted(set(_array_paths(payload)))
    identities = sorted(set(_raw_identity_keys(payload)))
    if arrays:
        errors.append(f"outcome aggregate is count-only and cannot contain arrays: {', '.join(arrays)}")
    if identities:
        errors.append(f"outcome aggregate cannot contain raw identity fields: {', '.join(identities)}")
    return {
        "valid": not errors,
        "errors": errors,
        "privacy_safe_aggregate": not arrays and not identities,
        "normalized_counts": normalized_counts,
    }


def get_guardian_commonness_assessment(assessment_id: str) -> dict[str, Any] | None:
    with ensure_db(connect()) as conn:
        row = conn.execute(
            "SELECT * FROM guardian_commonness_assessments WHERE id = ?",
            (assessment_id,),
        ).fetchone()
    return _assessment_from_row(row) if row else None


def get_guardian_screening_recommendation(recommendation_id: str) -> dict[str, Any] | None:
    with ensure_db(connect()) as conn:
        row = conn.execute(
            "SELECT * FROM guardian_screening_recommendations WHERE id = ?",
            (recommendation_id,),
        ).fetchone()
    return _recommendation_from_row(row) if row else None


def _create_shadow_guardian_analysis(payload: dict[str, Any]) -> dict[str, Any]:
    aggregate = payload.get("aggregate")
    detector = payload.get("detector")
    policy = payload.get("policy")
    if not isinstance(aggregate, dict):
        raise ValueError("aggregate object is required")
    if not isinstance(detector, dict):
        raise ValueError("detector object is required")
    validation = validate_commonness_aggregate(aggregate)
    if not validation["valid"]:
        raise ValueError("; ".join(validation["errors"]))

    detector_id = str(detector.get("id") or "").strip()
    detector_version = str(detector.get("version") or "").strip()
    if not detector_id or not detector_version:
        raise ValueError("detector.id and detector.version are required")
    if not isinstance(detector.get("read_only"), bool):
        raise ValueError("detector.read_only must be a boolean")
    estimated_cost = str(detector.get("estimated_cost") or "low")
    cooldown_hours = int(detector.get("cooldown_hours", 168))
    if detector.get("expires_at"):
        expiry_errors: list[str] = []
        parsed_expiry = _parse_timestamp(detector["expires_at"], "detector.expires_at", expiry_errors)
        if expiry_errors or not parsed_expiry:
            raise ValueError("; ".join(expiry_errors))
        if parsed_expiry <= datetime.now(timezone.utc):
            raise ValueError("detector.expires_at must be in the future")
        expires_at = parsed_expiry.astimezone(timezone.utc).isoformat(timespec="seconds")
    else:
        expires_at = (datetime.now(timezone.utc) + timedelta(days=30)).isoformat(timespec="seconds")
    if policy is not None and not isinstance(policy, dict):
        raise ValueError("policy must be an object")

    source = {
        "aggregate": aggregate,
        "detector": detector,
        "policy": policy or {},
    }
    source_digest = _canonical_digest(source)
    with ensure_db(connect()) as conn:
        existing = conn.execute(
            "SELECT id FROM guardian_commonness_assessments WHERE source_digest = ?",
            (source_digest,),
        ).fetchone()
    if existing:
        assessment_record = get_guardian_commonness_assessment(existing["id"])
        with ensure_db(connect()) as conn:
            recommendation_row = conn.execute(
                "SELECT id FROM guardian_screening_recommendations WHERE assessment_id = ?",
                (existing["id"],),
            ).fetchone()
        recommendation_record = (
            get_guardian_screening_recommendation(recommendation_row["id"])
            if recommendation_row
            else None
        )
        return {
            "idempotent_replay": True,
            "validation": validation,
            "commonness_assessment": assessment_record,
            "screening_recommendation": recommendation_record,
        }

    assessment = assess_problem_commonness_from_aggregate(aggregate, policy=policy)
    recommendation = build_screening_recommendation(
        assessment,
        detector_id=detector_id,
        detector_version=detector_version,
        read_only=detector["read_only"],
        estimated_cost=estimated_cost,
        cooldown_hours=cooldown_hours,
        expires_at=expires_at,
    )
    now = utc_now()
    assessment_id = f"gca-{uuid.uuid4().hex}"
    recommendation_id = f"gsr-{uuid.uuid4().hex}"
    cohort = aggregate["cohort"]
    window = aggregate["window"]
    with ensure_db(connect()) as conn:
        conn.execute(
            """
            INSERT INTO guardian_commonness_assessments (
                id, source_digest, problem_id, cohort_id, risk_class, state,
                window_start, window_end, mode, aggregate_json,
                assessment_json, created_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, 'shadow', ?, ?, ?)
            """,
            (
                assessment_id,
                source_digest,
                assessment["problem_id"],
                str(cohort["id"]),
                assessment["risk_class"],
                assessment["state"],
                str(window["start"]),
                str(window["end"]),
                json.dumps(aggregate, ensure_ascii=False),
                json.dumps(assessment, ensure_ascii=False),
                now,
            ),
        )
        conn.execute(
            """
            INSERT INTO guardian_screening_recommendations (
                id, assessment_id, problem_id, risk_class, status, intensity,
                detector_id, detector_version, recommendation_json, created_at
            ) VALUES (?, ?, ?, ?, 'shadow', ?, ?, ?, ?, ?)
            """,
            (
                recommendation_id,
                assessment_id,
                recommendation["problem_id"],
                recommendation["risk_class"],
                recommendation["intensity"],
                detector_id,
                detector_version,
                json.dumps(recommendation, ensure_ascii=False),
                now,
            ),
        )
        conn.execute(
            """
            INSERT INTO audit_logs(id, actor, action, target_type, target_id, payload_json, created_at)
            VALUES (?, ?, ?, ?, ?, ?, ?)
            """,
            (
                uuid.uuid4().hex,
                "guardian-shadow-analyzer",
                "guardian_commonness_assessed",
                "guardian_commonness_assessment",
                assessment_id,
                json.dumps(
                    {
                        "problem_id": assessment["problem_id"],
                        "cohort_id": assessment["cohort_id"],
                        "state": assessment["state"],
                        "recommendation_intensity": recommendation["intensity"],
                        "privacy_safe_aggregate": True,
                    },
                    ensure_ascii=False,
                ),
                now,
            ),
        )
        conn.commit()
    return {
        "idempotent_replay": False,
        "validation": validation,
        "commonness_assessment": get_guardian_commonness_assessment(assessment_id),
        "screening_recommendation": get_guardian_screening_recommendation(recommendation_id),
    }


def create_shadow_guardian_analysis(payload: dict[str, Any]) -> dict[str, Any]:
    with SHADOW_ANALYSIS_LOCK:
        return _create_shadow_guardian_analysis(payload)


def list_guardian_commonness_assessments(
    *,
    problem_id: str | None = None,
    cohort_id: str | None = None,
    limit: int = 100,
) -> list[dict[str, Any]]:
    clauses: list[str] = []
    params: list[Any] = []
    if problem_id:
        clauses.append("problem_id = ?")
        params.append(problem_id)
    if cohort_id:
        clauses.append("cohort_id = ?")
        params.append(cohort_id)
    where = f"WHERE {' AND '.join(clauses)}" if clauses else ""
    params.append(max(1, min(int(limit), 500)))
    with ensure_db(connect()) as conn:
        rows = conn.execute(
            f"""
            SELECT * FROM guardian_commonness_assessments
            {where}
            ORDER BY created_at DESC
            LIMIT ?
            """,
            tuple(params),
        ).fetchall()
    return [_assessment_from_row(row) for row in rows]


def list_guardian_screening_recommendations(
    *,
    status: str | None = None,
    limit: int = 100,
) -> list[dict[str, Any]]:
    params: list[Any] = []
    where = ""
    if status:
        where = "WHERE status = ?"
        params.append(status)
    params.append(max(1, min(int(limit), 500)))
    with ensure_db(connect()) as conn:
        rows = conn.execute(
            f"""
            SELECT * FROM guardian_screening_recommendations
            {where}
            ORDER BY
                CASE risk_class
                    WHEN 'irreversible' THEN 0
                    WHEN 'common_high_risk' THEN 1
                    WHEN 'recurring' THEN 2
                    WHEN 'common' THEN 3
                    ELSE 99
                END,
                CASE intensity
                    WHEN 'urgent' THEN 0
                    WHEN 'scheduled' THEN 1
                    WHEN 'opportunistic' THEN 2
                    WHEN 'watch' THEN 3
                    ELSE 99
                END,
                created_at DESC
            LIMIT ?
            """,
            tuple(params),
        ).fetchall()
    return [_recommendation_from_row(row) for row in rows]


def _create_guardian_screening_outcome(payload: dict[str, Any]) -> dict[str, Any]:
    validation = validate_guardian_screening_outcome_aggregate(payload)
    if not validation["valid"]:
        raise ValueError("; ".join(validation["errors"]))
    recommendation_id = str(payload["recommendation_id"]).strip()
    evaluation_id = str(payload["evaluation_id"]).strip()
    cohort_id = str(payload["cohort_id"]).strip()
    source_digest = _canonical_digest(payload)
    with ensure_db(connect()) as conn:
        link = conn.execute(
            """
            SELECT
                recommendations.id AS recommendation_id,
                recommendations.assessment_id,
                recommendations.problem_id,
                recommendations.risk_class,
                recommendations.detector_id,
                recommendations.detector_version,
                assessments.cohort_id
            FROM guardian_screening_recommendations recommendations
            JOIN guardian_commonness_assessments assessments
              ON assessments.id = recommendations.assessment_id
            WHERE recommendations.id = ?
            """,
            (recommendation_id,),
        ).fetchone()
        if not link:
            raise ValueError("recommendation_id does not reference a stored Guardian recommendation")
        if link["cohort_id"] != cohort_id:
            raise ValueError("outcome cohort_id does not match the recommendation assessment")
        existing = conn.execute(
            """
            SELECT * FROM guardian_screening_outcomes
            WHERE recommendation_id = ? AND evaluation_id = ?
            """,
            (recommendation_id, evaluation_id),
        ).fetchone()
        if existing:
            if existing["source_digest"] != source_digest:
                raise ValueError("evaluation_id already exists with different outcome content")
            return {
                "idempotent_replay": True,
                "validation": validation,
                "screening_outcome": _outcome_from_row(existing),
            }
        now = utc_now()
        outcome_id = f"gso-{uuid.uuid4().hex}"
        window = payload["window"]
        source = payload["evidence_source"]
        conn.execute(
            """
            INSERT INTO guardian_screening_outcomes(
                id, source_digest, evaluation_id, recommendation_id, assessment_id,
                problem_id, risk_class, cohort_id, detector_id, detector_version,
                window_start, window_end, evidence_source_type, selection_method,
                outcome_json, created_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                outcome_id,
                source_digest,
                evaluation_id,
                recommendation_id,
                link["assessment_id"],
                link["problem_id"],
                link["risk_class"],
                cohort_id,
                link["detector_id"],
                link["detector_version"],
                str(window["start"]),
                str(window["end"]),
                str(source["type"]),
                str(source["selection_method"]),
                json.dumps(payload, ensure_ascii=False),
                now,
            ),
        )
        conn.execute(
            """
            INSERT INTO audit_logs(id, actor, action, target_type, target_id, payload_json, created_at)
            VALUES (?, ?, 'guardian_screening_outcome_recorded', 'guardian_screening_outcome', ?, ?, ?)
            """,
            (
                uuid.uuid4().hex,
                f"guardian-calibration:{source['type']}",
                outcome_id,
                json.dumps(
                    {
                        "recommendation_id": recommendation_id,
                        "evaluation_id": evaluation_id,
                        "privacy_safe_aggregate": True,
                        "selection_method": source["selection_method"],
                        "screened_subject_count": validation["normalized_counts"]["screened_subject_count"],
                    },
                    ensure_ascii=False,
                ),
                now,
            ),
        )
        conn.commit()
        row = conn.execute(
            "SELECT * FROM guardian_screening_outcomes WHERE id = ?",
            (outcome_id,),
        ).fetchone()
    return {
        "idempotent_replay": False,
        "validation": validation,
        "screening_outcome": _outcome_from_row(row),
    }


def create_guardian_screening_outcome(payload: dict[str, Any]) -> dict[str, Any]:
    with SHADOW_ANALYSIS_LOCK:
        return _create_guardian_screening_outcome(payload)


def list_guardian_screening_outcomes(
    *,
    recommendation_id: str | None = None,
    detector_id: str | None = None,
    limit: int = 100,
) -> list[dict[str, Any]]:
    clauses: list[str] = []
    params: list[Any] = []
    if recommendation_id:
        clauses.append("recommendation_id = ?")
        params.append(recommendation_id)
    if detector_id:
        clauses.append("detector_id = ?")
        params.append(detector_id)
    where = f"WHERE {' AND '.join(clauses)}" if clauses else ""
    params.append(max(1, min(int(limit), 500)))
    with ensure_db(connect()) as conn:
        rows = conn.execute(
            f"""
            SELECT * FROM guardian_screening_outcomes
            {where}
            ORDER BY created_at DESC
            LIMIT ?
            """,
            tuple(params),
        ).fetchall()
    return [_outcome_from_row(row) for row in rows]


def _rate_interval(successes: int, total: int) -> dict[str, Any]:
    if total <= 0:
        return {"value": None, "lower_bound": None, "upper_bound": None, "numerator": successes, "denominator": total}
    lower, upper = wilson_score_interval(successes, total)
    return {
        "value": round(successes / total, 6),
        "lower_bound": round(lower, 6),
        "upper_bound": round(upper, 6),
        "numerator": successes,
        "denominator": total,
    }


def _combine_outcome_counts(outcomes: list[dict[str, Any]]) -> dict[str, int]:
    combined = {key: 0 for key in OUTCOME_COUNT_KEYS}
    for item in outcomes:
        counts = item["outcome"]["counts"]
        for key in OUTCOME_COUNT_KEYS:
            combined[key] += int(counts[key])
    return combined


def guardian_screening_outcome_calibration(
    *,
    problem_id: str | None = None,
    cohort_id: str | None = None,
    policy: dict[str, Any] | None = None,
) -> list[dict[str, Any]]:
    effective = json.loads(json.dumps(DEFAULT_GRAY_REVIEW_POLICY))
    if policy:
        for key, value in policy.items():
            if isinstance(value, dict) and isinstance(effective.get(key), dict):
                effective[key].update(value)
            else:
                effective[key] = value
    with ensure_db(connect()) as conn:
        clauses: list[str] = []
        params: list[Any] = []
        if problem_id:
            clauses.append("problem_id = ?")
            params.append(problem_id)
        if cohort_id:
            clauses.append("cohort_id = ?")
            params.append(cohort_id)
        where = f"WHERE {' AND '.join(clauses)}" if clauses else ""
        rows = conn.execute(
            f"SELECT * FROM guardian_screening_outcomes {where} ORDER BY created_at ASC",
            tuple(params),
        ).fetchall()
    grouped: dict[tuple[str, str, str, str, str], list[dict[str, Any]]] = {}
    for row in rows:
        item = _outcome_from_row(row)
        key = (
            item["problem_id"],
            item["cohort_id"],
            item["detector_id"],
            item["detector_version"],
            item["risk_class"],
        )
        grouped.setdefault(key, []).append(item)
    reports: list[dict[str, Any]] = []
    for (problem, cohort, detector_id, detector_version, risk_class), outcomes in grouped.items():
        representative = [
            item for item in outcomes
            if item["selection_method"] in REPRESENTATIVE_SELECTION_METHODS
        ]
        all_counts = _combine_outcome_counts(outcomes)
        counts = _combine_outcome_counts(representative)
        evaluated = sum(
            counts[key]
            for key in (
                "true_positive_count",
                "false_positive_count",
                "true_negative_count",
                "false_negative_count",
            )
        )
        screened = counts["screened_subject_count"]
        precision = _rate_interval(
            counts["true_positive_count"],
            counts["true_positive_count"] + counts["false_positive_count"],
        )
        recall = _rate_interval(
            counts["true_positive_count"],
            counts["true_positive_count"] + counts["false_negative_count"],
        )
        false_positive_rate = _rate_interval(
            counts["false_positive_count"],
            counts["false_positive_count"] + counts["true_negative_count"],
        )
        false_negative_rate = _rate_interval(
            counts["false_negative_count"],
            counts["true_positive_count"] + counts["false_negative_count"],
        )
        accuracy = _rate_interval(
            counts["true_positive_count"] + counts["true_negative_count"],
            evaluated,
        )
        inconclusive = _rate_interval(counts["inconclusive_count"], screened)
        windows = {
            (item["cohort_id"], item["window_start"], item["window_end"])
            for item in representative
        }
        source_types = {item["evidence_source_type"] for item in representative}
        coverage_reasons: list[str] = []
        minimum_evaluated = int(effective["minimum_representative_evaluated_count"])
        minimum_windows = int(effective["minimum_representative_windows"])
        minimum_sources = int(effective["minimum_independent_source_types"])
        if evaluated < minimum_evaluated:
            coverage_reasons.append("representative_evaluated_count_below_minimum")
        if len(windows) < minimum_windows:
            coverage_reasons.append("representative_window_count_below_minimum")
        if len(source_types) < minimum_sources:
            coverage_reasons.append("independent_source_type_count_below_minimum")
        if precision["denominator"] <= 0:
            coverage_reasons.append("no_representative_predicted_positive_cases")
        if recall["denominator"] <= 0:
            coverage_reasons.append("no_representative_confirmed_positive_cases")
        if false_positive_rate["denominator"] <= 0:
            coverage_reasons.append("no_representative_confirmed_negative_cases")

        thresholds = {
            "minimum_precision_lower_bound": float(
                effective["minimum_precision_lower_bound"][risk_class]
            ),
            "minimum_recall_lower_bound": float(
                effective["minimum_recall_lower_bound"][risk_class]
            ),
            "maximum_false_positive_rate_upper_bound": float(
                effective["maximum_false_positive_rate_upper_bound"][risk_class]
            ),
            "maximum_inconclusive_ratio": float(effective["maximum_inconclusive_ratio"]),
        }
        performance_reasons: list[str] = []
        if not coverage_reasons:
            if float(precision["lower_bound"]) < thresholds["minimum_precision_lower_bound"]:
                performance_reasons.append("precision_lower_bound_below_policy")
            if float(recall["lower_bound"]) < thresholds["minimum_recall_lower_bound"]:
                performance_reasons.append("recall_lower_bound_below_policy")
            if float(false_positive_rate["upper_bound"]) > thresholds["maximum_false_positive_rate_upper_bound"]:
                performance_reasons.append("false_positive_rate_upper_bound_above_policy")
            if float(inconclusive["value"] or 0) > thresholds["maximum_inconclusive_ratio"]:
                performance_reasons.append("inconclusive_ratio_above_policy")
        readiness_state = (
            "insufficient_data"
            if coverage_reasons
            else "not_ready"
            if performance_reasons
            else "human_gray_review_candidate"
        )
        reports.append(
            {
                "problem_id": problem,
                "cohort_id": cohort,
                "detector_id": detector_id,
                "detector_version": detector_version,
                "risk_class": risk_class,
                "mode": "shadow",
                "readiness_state": readiness_state,
                "eligible_for_human_gray_review": readiness_state == "human_gray_review_candidate",
                "automatic_activation": False,
                "evaluation_batch_count": len(outcomes),
                "representative_batch_count": len(representative),
                "representative_window_count": len(windows),
                "independent_source_type_count": len(source_types),
                "source_types": sorted(source_types),
                "all_selection_methods_counts": dict(Counter(item["selection_method"] for item in outcomes)),
                "all_counts": all_counts,
                "representative_counts": counts,
                "representative_evaluated_count": evaluated,
                "metrics": {
                    "precision": precision,
                    "recall": recall,
                    "false_positive_rate": false_positive_rate,
                    "false_negative_rate": false_negative_rate,
                    "accuracy": accuracy,
                    "inconclusive_ratio": inconclusive,
                },
                "thresholds": thresholds,
                "coverage_reasons": coverage_reasons,
                "performance_reasons": performance_reasons,
                "limitations": [
                    "count_only_batches_cannot_prove_cross_batch_subject_disjointness",
                    "declared_source_independence_is_not_cryptographically_verified",
                    "incident_followup_and_controlled_benchmark_batches_are_excluded_from_readiness_gates",
                    "human_gray_review_candidate_is_not_activation_approval",
                ],
            }
        )
    risk_order = {"irreversible": 0, "common_high_risk": 1, "recurring": 2, "common": 3}
    state_order = {"not_ready": 0, "insufficient_data": 1, "human_gray_review_candidate": 2}
    return sorted(
        reports,
        key=lambda item: (
            risk_order.get(item["risk_class"], 99),
            state_order.get(item["readiness_state"], 99),
            item["detector_id"],
            item["detector_version"],
            item["cohort_id"],
        ),
    )


def guardian_workflow_version_recurrence_stats(
    *,
    workflow_id: str | None = None,
) -> list[dict[str, Any]]:
    where = "AND links.workflow_id = ?" if workflow_id else ""
    params: tuple[Any, ...] = (workflow_id,) if workflow_id else ()
    with ensure_db(connect()) as conn:
        rows = conn.execute(
            f"""
            SELECT
                links.workflow_id,
                links.workflow_version,
                MAX(links.workflow_version_id) AS workflow_version_id,
                COUNT(DISTINCT links.incident_id) AS resolved_episode_count,
                COUNT(DISTINCT CASE
                    WHEN EXISTS (
                        SELECT 1 FROM guardian_incidents recurrence
                        WHERE recurrence.previous_incident_id = links.incident_id
                    )
                    THEN links.incident_id
                END) AS recurring_episode_count,
                MAX(links.verified_at) AS last_verified_at
            FROM guardian_incident_workflow_links links
            WHERE links.verification_status = 'verified_resolved'
            {where}
            GROUP BY links.workflow_id, links.workflow_version
            ORDER BY recurring_episode_count DESC, resolved_episode_count DESC,
                     links.workflow_id, links.workflow_version DESC
            """,
            params,
        ).fetchall()
    result: list[dict[str, Any]] = []
    for row in rows:
        resolved = int(row["resolved_episode_count"])
        recurring = int(row["recurring_episode_count"])
        lower, upper = wilson_score_interval(recurring, resolved)
        result.append(
            {
                "workflow_id": row["workflow_id"],
                "workflow_version": int(row["workflow_version"]),
                "workflow_version_id": row["workflow_version_id"],
                "resolved_episode_count": resolved,
                "recurring_episode_count": recurring,
                "recurrence_ratio": round(recurring / resolved, 6) if resolved else None,
                "recurrence_lower_bound": round(lower, 6),
                "recurrence_upper_bound": round(upper, 6),
                "last_verified_at": row["last_verified_at"],
                "evidence_basis": "verified_resolved_guardian_links",
            }
        )
    return result


def build_guardian_calibration_report(
    *,
    problem_id: str | None = None,
    cohort_id: str | None = None,
) -> dict[str, Any]:
    assessments = list_guardian_commonness_assessments(
        problem_id=problem_id,
        cohort_id=cohort_id,
        limit=500,
    )
    assessment_ids = {item["id"] for item in assessments}
    recommendations = [
        item
        for item in list_guardian_screening_recommendations(status="shadow", limit=500)
        if item["assessment_id"] in assessment_ids
    ]
    state_counts = Counter(item["state"] for item in assessments)
    risk_counts = Counter(item["risk_class"] for item in assessments)
    intensity_counts = Counter(item["intensity"] for item in recommendations)
    interval_widths = [
        float(item["assessment"].get("prevalence_upper_bound") or 0)
        - float(item["assessment"].get("prevalence_lower_bound") or 0)
        for item in assessments
    ]
    privacy_suppressed_count = sum(
        bool(item["assessment"].get("privacy_suppressed"))
        for item in assessments
    )
    inadequate_sample_count = sum(
        "eligible_cohort_below_minimum" in item["assessment"].get("reasons", [])
        for item in assessments
    )
    direct_evidence_count = sum(
        int(item["assessment"].get("direct_channel_count") or 0) > 0
        for item in assessments
    )
    channel_coverage = Counter()
    for item in assessments:
        for channel, count in item["assessment"].get("channel_counts", {}).items():
            if int(count or 0) > 0:
                channel_coverage[channel] += 1
    recommended_count = sum(
        bool(item["recommendation"].get("recommended"))
        for item in recommendations
    )
    with ensure_db(connect()) as conn:
        incident_rows = conn.execute(
            "SELECT risk_class, status, COUNT(*) AS count FROM guardian_incidents GROUP BY risk_class, status"
        ).fetchall()
        observation_rows = conn.execute(
            "SELECT capability_gaps_json FROM guardian_observations ORDER BY collected_at DESC LIMIT 100"
        ).fetchall()
    incident_counts: dict[str, dict[str, int]] = {}
    for row in incident_rows:
        incident_counts.setdefault(row["risk_class"], {})[row["status"]] = int(row["count"])
    capability_gaps = Counter()
    for row in observation_rows:
        capability_gaps.update(str(item) for item in json.loads(row["capability_gaps_json"] or "[]"))
    version_recurrence = guardian_workflow_version_recurrence_stats()
    outcome_calibration = guardian_screening_outcome_calibration(
        problem_id=problem_id,
        cohort_id=cohort_id,
    )
    outcome_count = sum(item["evaluation_batch_count"] for item in outcome_calibration)
    readiness_counts = Counter(item["readiness_state"] for item in outcome_calibration)
    warnings: list[str] = []
    if not assessments:
        warnings.append("no_commonness_assessments")
    if privacy_suppressed_count:
        warnings.append("privacy_suppressed_assessments_present")
    if inadequate_sample_count:
        warnings.append("inadequate_sample_assessments_present")
    if assessments and not direct_evidence_count:
        warnings.append("no_direct_evidence_channel")
    if not version_recurrence:
        warnings.append("no_verified_workflow_resolution_links")
    if not outcome_calibration:
        warnings.append("no_screening_outcome_feedback")
    elif not any(item["eligible_for_human_gray_review"] for item in outcome_calibration):
        warnings.append("no_detector_meets_human_gray_review_gate")
    return {
        "generated_at": utc_now(),
        "mode": "shadow",
        "filters": {"problem_id": problem_id, "cohort_id": cohort_id},
        "safety_posture": {
            "observe_only": True,
            "activation_supported": False,
            "automatic_dispatch": False,
            "automatic_system_changes": False,
        },
        "assessment_summary": {
            "total": len(assessments),
            "by_state": dict(state_counts),
            "by_risk_class": dict(risk_counts),
            "privacy_suppressed_count": privacy_suppressed_count,
            "inadequate_sample_count": inadequate_sample_count,
            "direct_evidence_count": direct_evidence_count,
            "average_prevalence_interval_width": (
                round(sum(interval_widths) / len(interval_widths), 6)
                if interval_widths
                else None
            ),
            "maximum_prevalence_interval_width": (
                round(max(interval_widths), 6) if interval_widths else None
            ),
            "channel_coverage": dict(channel_coverage),
        },
        "screening_summary": {
            "total": len(recommendations),
            "recommended_count": recommended_count,
            "recommendation_rate": (
                round(recommended_count / len(recommendations), 6)
                if recommendations
                else None
            ),
            "by_intensity": dict(intensity_counts),
            "status": "shadow",
        },
        "screening_outcome_summary": {
            "evaluation_batch_count": outcome_count,
            "detector_calibration_count": len(outcome_calibration),
            "by_readiness_state": dict(readiness_counts),
            "human_gray_review_candidate_count": sum(
                item["eligible_for_human_gray_review"]
                for item in outcome_calibration
            ),
            "automatic_activation": False,
        },
        "screening_outcome_calibration": outcome_calibration,
        "gray_review_policy": json.loads(json.dumps(DEFAULT_GRAY_REVIEW_POLICY)),
        "incident_counts": incident_counts,
        "capability_gap_counts": dict(capability_gaps),
        "workflow_version_recurrence": version_recurrence,
        "warnings": warnings,
    }
