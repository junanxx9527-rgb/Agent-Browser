from __future__ import annotations

import fnmatch
import hashlib
import hmac
import json
import os
import secrets
import uuid
from datetime import datetime, timedelta, timezone
from typing import Any

from .database import connect, ensure_db, utc_now
from .guardian_analytics import guardian_screening_outcome_calibration

ENVELOPE_SCHEMA_VERSION = "guardian.screening-envelope.v1"
ENVELOPE_ALGORITHM = "HMAC-SHA256"
ENVELOPE_FIELDS = {
    "schema_version",
    "id",
    "recommendation_id",
    "assessment_id",
    "problem_id",
    "risk_class",
    "cohort",
    "detector",
    "decision",
    "policy",
    "issued_at",
    "not_before",
    "expires_at",
    "nonce",
    "mode",
    "authorization",
    "signing",
}
IDENTITY_CONTEXT_KEYS = {
    "user_id",
    "user_ids",
    "device_id",
    "device_ids",
    "host_id",
    "host_ids",
    "serial_number",
    "mac_address",
    "ip_address",
    "email",
}


def _canonical_json(value: dict[str, Any]) -> str:
    return json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":"))


def _parse_time(value: Any, field: str) -> datetime:
    text = str(value or "").strip()
    if not text:
        raise ValueError(f"{field} is required")
    try:
        parsed = datetime.fromisoformat(text.replace("Z", "+00:00"))
    except ValueError as exc:
        raise ValueError(f"{field} must be an ISO 8601 timestamp") from exc
    if parsed.tzinfo is None:
        raise ValueError(f"{field} must include a timezone offset")
    return parsed.astimezone(timezone.utc)


def _load_signing_keys() -> tuple[str, dict[str, bytes]]:
    raw_keyring = os.getenv("AGENT_BROWSER_GUARDIAN_SIGNING_KEYS_JSON")
    keys: dict[str, bytes] = {}
    if raw_keyring:
        try:
            parsed = json.loads(raw_keyring)
        except json.JSONDecodeError as exc:
            raise ValueError("AGENT_BROWSER_GUARDIAN_SIGNING_KEYS_JSON must be valid JSON") from exc
        if not isinstance(parsed, dict):
            raise ValueError("Guardian signing keyring must be a JSON object")
        for key_id, secret in parsed.items():
            normalized_id = str(key_id).strip()
            encoded = str(secret).encode("utf-8")
            if not normalized_id or len(encoded) < 32:
                raise ValueError("Guardian signing key ids are required and secrets must be at least 32 bytes")
            keys[normalized_id] = encoded
    else:
        legacy_secret = os.getenv("AGENT_BROWSER_GUARDIAN_SIGNING_SECRET")
        if legacy_secret:
            key_id = os.getenv("AGENT_BROWSER_GUARDIAN_SIGNING_KEY_ID", "guardian-local-v1").strip()
            encoded = legacy_secret.encode("utf-8")
            if not key_id or len(encoded) < 32:
                raise ValueError("Guardian signing key id is required and secret must be at least 32 bytes")
            keys[key_id] = encoded
    if not keys:
        raise ValueError("Guardian signing is unavailable until an explicit signing keyring is configured")
    active_key_id = os.getenv("AGENT_BROWSER_GUARDIAN_ACTIVE_SIGNING_KEY_ID", "").strip()
    if not active_key_id:
        active_key_id = next(iter(keys)) if len(keys) == 1 else ""
    if active_key_id not in keys:
        raise ValueError("AGENT_BROWSER_GUARDIAN_ACTIVE_SIGNING_KEY_ID must reference the configured keyring")
    return active_key_id, keys


def guardian_signing_status() -> dict[str, Any]:
    try:
        active_key_id, keys = _load_signing_keys()
    except ValueError as exc:
        return {
            "configured": False,
            "active_key_id": None,
            "available_key_ids": [],
            "algorithm": ENVELOPE_ALGORITHM,
            "detail": str(exc),
        }
    return {
        "configured": True,
        "active_key_id": active_key_id,
        "available_key_ids": sorted(keys),
        "algorithm": ENVELOPE_ALGORITHM,
        "detail": "signing_key_material_is_environment_only",
    }


def _envelope_from_row(row: Any) -> dict[str, Any]:
    return {
        "id": row["id"],
        "recommendation_id": row["recommendation_id"],
        "assessment_id": row["assessment_id"],
        "nonce": row["nonce"],
        "key_id": row["key_id"],
        "algorithm": row["algorithm"],
        "signed_digest": row["signed_digest"],
        "signature": row["signature"],
        "issued_at": row["issued_at"],
        "not_before": row["not_before"],
        "expires_at": row["expires_at"],
        "status": row["status"],
        "envelope": json.loads(row["envelope_json"]),
        "created_at": row["created_at"],
    }


def get_guardian_screening_envelope(envelope_id: str) -> dict[str, Any] | None:
    with ensure_db(connect()) as conn:
        row = conn.execute(
            "SELECT * FROM guardian_screening_envelopes WHERE id = ?",
            (envelope_id,),
        ).fetchone()
    return _envelope_from_row(row) if row else None


def list_guardian_screening_envelopes(
    *,
    recommendation_id: str | None = None,
    limit: int = 100,
) -> list[dict[str, Any]]:
    where = ""
    params: list[Any] = []
    if recommendation_id:
        where = "WHERE recommendation_id = ?"
        params.append(recommendation_id)
    params.append(max(1, min(int(limit), 500)))
    with ensure_db(connect()) as conn:
        rows = conn.execute(
            f"""
            SELECT * FROM guardian_screening_envelopes
            {where}
            ORDER BY issued_at DESC
            LIMIT ?
            """,
            tuple(params),
        ).fetchall()
    return [_envelope_from_row(row) for row in rows]


def _matching_calibration(
    *,
    problem_id: str,
    cohort_id: str,
    detector_id: str,
    detector_version: str,
    risk_class: str,
) -> dict[str, Any] | None:
    for item in guardian_screening_outcome_calibration(
        problem_id=problem_id,
        cohort_id=cohort_id,
    ):
        if (
            item["detector_id"] == detector_id
            and item["detector_version"] == detector_version
            and item["risk_class"] == risk_class
        ):
            return item
    return None


def create_guardian_screening_envelope(
    recommendation_id: str,
    *,
    ttl_hours: int = 168,
) -> dict[str, Any]:
    if ttl_hours < 1 or ttl_hours > 168:
        raise ValueError("Guardian screening envelope ttl_hours must be between 1 and 168")
    active_key_id, keys = _load_signing_keys()
    now = datetime.now(timezone.utc)
    with ensure_db(connect()) as conn:
        row = conn.execute(
            """
            SELECT
                recommendations.*,
                assessments.cohort_id,
                assessments.aggregate_json
            FROM guardian_screening_recommendations recommendations
            JOIN guardian_commonness_assessments assessments
              ON assessments.id = recommendations.assessment_id
            WHERE recommendations.id = ?
            """,
            (recommendation_id,),
        ).fetchone()
        if not row:
            raise ValueError("Guardian screening recommendation was not found")
        recommendation = json.loads(row["recommendation_json"])
        if row["status"] != "shadow":
            raise ValueError("only shadow recommendations can be signed in this phase")
        if not recommendation.get("recommended"):
            raise ValueError("screening recommendation is not recommended")
        if not recommendation.get("read_only"):
            raise ValueError("non-read-only detectors cannot receive screening envelopes")
        calibration = _matching_calibration(
            problem_id=row["problem_id"],
            cohort_id=row["cohort_id"],
            detector_id=row["detector_id"],
            detector_version=row["detector_version"],
            risk_class=row["risk_class"],
        )
        if not calibration or not calibration["eligible_for_human_gray_review"]:
            raise ValueError("screening recommendation has not passed the human gray review evidence gate")
        # Keep the expensive calibration read outside the write-locked critical
        # section. BEGIN IMMEDIATE then serializes only active-envelope lookup
        # and insertion, preventing duplicate live envelopes without self-locking
        # on the calibration helper's independent read connection.
        conn.execute("BEGIN IMMEDIATE")
        existing = conn.execute(
            """
            SELECT * FROM guardian_screening_envelopes
            WHERE recommendation_id = ? AND expires_at > ?
            ORDER BY issued_at DESC
            LIMIT 1
            """,
            (recommendation_id, now.isoformat(timespec="seconds")),
        ).fetchone()
        if existing:
            return {
                "idempotent_replay": True,
                "screening_envelope": _envelope_from_row(existing),
                "calibration": calibration,
            }

        recommendation_expiry = recommendation.get("expires_at")
        expiry = now + timedelta(hours=ttl_hours)
        if recommendation_expiry:
            expiry = min(expiry, _parse_time(recommendation_expiry, "recommendation.expires_at"))
        if expiry <= now:
            raise ValueError("screening recommendation has expired")
        envelope_id = f"gse-{uuid.uuid4().hex}"
        issued_at = now.isoformat(timespec="seconds")
        expires_at = expiry.isoformat(timespec="seconds")
        aggregate = json.loads(row["aggregate_json"])
        unsigned = {
            "schema_version": ENVELOPE_SCHEMA_VERSION,
            "id": envelope_id,
            "recommendation_id": recommendation_id,
            "assessment_id": row["assessment_id"],
            "problem_id": row["problem_id"],
            "risk_class": row["risk_class"],
            "cohort": {
                "id": row["cohort_id"],
                "selector": (aggregate.get("cohort") or {}).get("selector") or {},
            },
            "detector": {
                "id": row["detector_id"],
                "version": row["detector_version"],
                "read_only": True,
                "estimated_cost": recommendation["estimated_cost"],
            },
            "decision": {
                "recommended": True,
                "assessment_state": recommendation["assessment_state"],
                "reasons": recommendation.get("reasons") or [],
            },
            "policy": {
                "intensity": recommendation["intensity"],
                "cooldown_hours": int(recommendation["cooldown_hours"]),
                "max_runs": 1,
            },
            "issued_at": issued_at,
            "not_before": issued_at,
            "expires_at": expires_at,
            "nonce": secrets.token_hex(24),
            "mode": "shadow",
            "authorization": {
                "dispatch": False,
                "automatic_execution": False,
                "system_changes": False,
            },
        }
        canonical = _canonical_json(unsigned)
        digest = hashlib.sha256(canonical.encode("utf-8")).hexdigest()
        signature = hmac.new(
            keys[active_key_id],
            canonical.encode("utf-8"),
            hashlib.sha256,
        ).hexdigest()
        envelope = {
            **unsigned,
            "signing": {
                "algorithm": ENVELOPE_ALGORITHM,
                "key_id": active_key_id,
                "signed_digest": digest,
                "signature": signature,
            },
        }
        conn.execute(
            """
            INSERT INTO guardian_screening_envelopes(
                id, recommendation_id, assessment_id, nonce, key_id, algorithm,
                signed_digest, signature, issued_at, not_before, expires_at,
                status, envelope_json, created_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 'shadow', ?, ?)
            """,
            (
                envelope_id,
                recommendation_id,
                row["assessment_id"],
                unsigned["nonce"],
                active_key_id,
                ENVELOPE_ALGORITHM,
                digest,
                signature,
                issued_at,
                issued_at,
                expires_at,
                json.dumps(envelope, ensure_ascii=False),
                issued_at,
            ),
        )
        conn.execute(
            """
            INSERT INTO audit_logs(id, actor, action, target_type, target_id, payload_json, created_at)
            VALUES (?, 'guardian-envelope-signer', 'guardian_shadow_envelope_signed',
                    'guardian_screening_envelope', ?, ?, ?)
            """,
            (
                uuid.uuid4().hex,
                envelope_id,
                json.dumps(
                    {
                        "recommendation_id": recommendation_id,
                        "key_id": active_key_id,
                        "algorithm": ENVELOPE_ALGORITHM,
                        "expires_at": expires_at,
                        "dispatch": False,
                        "automatic_execution": False,
                    },
                    ensure_ascii=False,
                ),
                issued_at,
            ),
        )
        conn.commit()
    return {
        "idempotent_replay": False,
        "screening_envelope": get_guardian_screening_envelope(envelope_id),
        "calibration": calibration,
    }


def verify_guardian_screening_envelope(envelope: dict[str, Any]) -> dict[str, Any]:
    errors: list[str] = []
    unexpected = sorted(set(envelope) - ENVELOPE_FIELDS)
    missing = sorted(ENVELOPE_FIELDS - set(envelope))
    if unexpected:
        errors.append(f"unknown envelope fields: {', '.join(unexpected)}")
    if missing:
        errors.append(f"missing envelope fields: {', '.join(missing)}")
    if envelope.get("schema_version") != ENVELOPE_SCHEMA_VERSION:
        errors.append(f"schema_version must be {ENVELOPE_SCHEMA_VERSION}")
    if envelope.get("mode") != "shadow":
        errors.append("screening envelope mode must remain shadow")
    if envelope.get("authorization") != {
        "dispatch": False,
        "automatic_execution": False,
        "system_changes": False,
    }:
        errors.append("screening envelope cannot grant dispatch, automatic execution, or system changes")
    detector = envelope.get("detector")
    if not isinstance(detector, dict) or detector.get("read_only") is not True:
        errors.append("screening envelope detector must be read-only")
    decision = envelope.get("decision")
    if not isinstance(decision, dict) or decision.get("recommended") is not True:
        errors.append("screening envelope decision must remain recommended")
    policy = envelope.get("policy")
    if not isinstance(policy, dict) or policy.get("max_runs") != 1:
        errors.append("screening envelope policy must allow exactly one run")
    signing = envelope.get("signing")
    if not isinstance(signing, dict):
        errors.append("screening envelope signing object is required")
        signing = {}
    if signing.get("algorithm") != ENVELOPE_ALGORITHM:
        errors.append(f"screening envelope algorithm must be {ENVELOPE_ALGORITHM}")
    unsigned = {key: value for key, value in envelope.items() if key != "signing"}
    canonical = _canonical_json(unsigned)
    digest = hashlib.sha256(canonical.encode("utf-8")).hexdigest()
    if not hmac.compare_digest(str(signing.get("signed_digest") or ""), digest):
        errors.append("screening envelope signed digest does not match its payload")
    try:
        _, keys = _load_signing_keys()
    except ValueError as exc:
        errors.append(str(exc))
        keys = {}
    key_id = str(signing.get("key_id") or "")
    if key_id not in keys:
        errors.append("screening envelope key_id is not in the configured verifier keyring")
    else:
        expected = hmac.new(
            keys[key_id],
            canonical.encode("utf-8"),
            hashlib.sha256,
        ).hexdigest()
        if not hmac.compare_digest(str(signing.get("signature") or ""), expected):
            errors.append("screening envelope signature is invalid")
    parsed_times: dict[str, datetime] = {}
    for field in ("issued_at", "not_before", "expires_at"):
        try:
            parsed_times[field] = _parse_time(envelope.get(field), field)
        except ValueError as exc:
            errors.append(str(exc))
    if len(parsed_times) == 3:
        if parsed_times["issued_at"] > parsed_times["not_before"]:
            errors.append("screening envelope not_before cannot precede issued_at")
        if parsed_times["not_before"] >= parsed_times["expires_at"]:
            errors.append("screening envelope expires_at must follow not_before")
    nonce = envelope.get("nonce")
    if not isinstance(nonce, str) or len(nonce) < 32:
        errors.append("screening envelope nonce must be a non-empty high-entropy string")
    return {
        "valid": not errors,
        "errors": errors,
        "algorithm": ENVELOPE_ALGORITHM,
        "key_id": key_id or None,
        "signed_digest": digest,
        "authorization": {
            "dispatch": False,
            "automatic_execution": False,
            "system_changes": False,
        },
    }


def _identity_context_paths(value: Any, path: str = "$") -> list[str]:
    findings: list[str] = []
    if isinstance(value, dict):
        for key, nested in value.items():
            if str(key).casefold() in IDENTITY_CONTEXT_KEYS:
                findings.append(f"{path}.{key}")
            findings.extend(_identity_context_paths(nested, f"{path}.{key}"))
    elif isinstance(value, list):
        for index, nested in enumerate(value):
            findings.extend(_identity_context_paths(nested, f"{path}[{index}]"))
    return findings


def _selector_matches(selector: dict[str, Any], environment: dict[str, Any]) -> tuple[bool, list[str]]:
    mismatches: list[str] = []
    for key, expected in selector.items():
        if expected is None:
            continue
        actual = environment.get(key)
        if actual is None:
            mismatches.append(f"missing_applicability_field:{key}")
            continue
        if isinstance(expected, str):
            pattern = expected.casefold().replace(".x", ".*")
            if not fnmatch.fnmatch(str(actual).casefold(), pattern):
                mismatches.append(f"applicability_mismatch:{key}")
        elif actual != expected:
            mismatches.append(f"applicability_mismatch:{key}")
    return not mismatches, mismatches


def evaluate_guardian_shadow_eligibility(
    envelope: dict[str, Any],
    local_context: dict[str, Any],
    *,
    evaluated_at: str | None = None,
) -> dict[str, Any]:
    identity_paths = _identity_context_paths(local_context)
    if identity_paths:
        raise ValueError(
            "local applicability context cannot contain raw identity fields: "
            + ", ".join(identity_paths)
        )
    verification = verify_guardian_screening_envelope(envelope)
    now = _parse_time(evaluated_at, "evaluated_at") if evaluated_at else datetime.now(timezone.utc)
    reasons: list[str] = []
    if not verification["valid"]:
        reasons.append("screening_envelope_signature_invalid")
    try:
        not_before = _parse_time(envelope.get("not_before"), "not_before")
        expires_at = _parse_time(envelope.get("expires_at"), "expires_at")
        if now < not_before:
            reasons.append("screening_envelope_not_yet_valid")
        if now >= expires_at:
            reasons.append("screening_envelope_expired")
    except ValueError:
        reasons.append("screening_envelope_time_window_invalid")

    environment = local_context.get("environment")
    detector = local_context.get("detector")
    local_state = local_context.get("local_state") or {}
    if not isinstance(environment, dict):
        reasons.append("local_environment_context_required")
        environment = {}
    if not isinstance(detector, dict):
        reasons.append("local_detector_context_required")
        detector = {}
    if not isinstance(local_state, dict):
        raise ValueError("local_state must be an object")
    expected_detector = envelope.get("detector") if isinstance(envelope.get("detector"), dict) else {}
    if not detector.get("available"):
        reasons.append("screening_detector_unavailable")
    if detector.get("id") != expected_detector.get("id"):
        reasons.append("screening_detector_id_mismatch")
    if detector.get("version") != expected_detector.get("version"):
        reasons.append("screening_detector_version_mismatch")
    if detector.get("read_only") is not True:
        reasons.append("local_detector_is_not_read_only")
    cohort = envelope.get("cohort") if isinstance(envelope.get("cohort"), dict) else {}
    selector = cohort.get("selector") if isinstance(cohort.get("selector"), dict) else {}
    _, applicability_reasons = _selector_matches(selector, environment)
    reasons.extend(applicability_reasons)

    seen_nonces = local_state.get("seen_nonces") or []
    if not isinstance(seen_nonces, list) or any(not isinstance(item, str) for item in seen_nonces):
        raise ValueError("local_state.seen_nonces must be a local-only string list")
    if envelope.get("nonce") in seen_nonces:
        reasons.append("screening_envelope_nonce_already_consumed")
    next_eligible_at: str | None = None
    last_screened_at = local_state.get("last_screened_at")
    if last_screened_at:
        last = _parse_time(last_screened_at, "local_state.last_screened_at")
        envelope_policy = envelope.get("policy")
        cooldown_hours = int(
            envelope_policy.get("cooldown_hours") or 0
            if isinstance(envelope_policy, dict)
            else 0
        )
        next_eligible = last + timedelta(hours=cooldown_hours)
        next_eligible_at = next_eligible.isoformat(timespec="seconds")
        if now < next_eligible:
            reasons.append("screening_cooldown_active")
    eligible = not reasons
    return {
        "mode": "shadow",
        "eligible_for_local_shadow_screening": eligible,
        "reasons": reasons or ["signed_shadow_envelope_is_locally_applicable"],
        "evaluated_at": now.isoformat(timespec="seconds"),
        "next_eligible_at": next_eligible_at,
        "consume_nonce_on_success": envelope.get("nonce") if eligible else None,
        "verification": verification,
        "authorization": {
            "dispatch": False,
            "automatic_execution": False,
            "system_changes": False,
        },
        "local_context_persisted": False,
    }
