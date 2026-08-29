from __future__ import annotations

import math
from dataclasses import asdict, dataclass
from typing import Any, Iterable, Mapping

from .guardian import RISK_CLASS_ORDER
from .models import CommonnessAssessment, ScreeningRecommendation


AGGREGATE_SCHEMA_VERSION = "guardian.commonness-aggregate.v1"
CHANNEL_EVIDENCE_CLASS = {
    "guardian_incident": "direct",
    "screening_positive": "direct",
    "verified_execution_report": "direct",
    "independent_report": "corroborating",
    "workflow_invocation": "strong_proxy",
    "related_query": "proxy",
    "support_request": "proxy",
}
CHANNEL_RELIABILITY = {
    "direct": 1.0,
    "corroborating": 0.8,
    "strong_proxy": 0.7,
    "proxy": 0.4,
}
COMMONNESS_STATES = {
    "insufficient_data",
    "observed",
    "emerging",
    "common",
    "widespread",
}
FORBIDDEN_AGGREGATE_KEYS = {
    "eligible_subject_ids",
    "affected_subject_ids",
    "subject_ids",
    "user_ids",
    "device_ids",
    "host_ids",
}
ALLOWED_AGGREGATE_KEYS = {
    "schema_version",
    "problem_id",
    "risk_class",
    "cohort",
    "window",
    "eligible_subject_count",
    "deduplicated_affected_subject_count",
    "channel_counts",
    "previous_window",
    "recurrence",
}


@dataclass(frozen=True, slots=True)
class CommonnessPolicy:
    confidence_z: float = 1.96
    minimum_eligible_subjects: int = 30
    privacy_minimum_affected_subjects: int = 5
    emerging_lower_bound: float = 0.01
    common_lower_bound: float = 0.03
    widespread_lower_bound: float = 0.08
    rapid_growth_percentage_points: float = 0.02
    minimum_independent_channels: int = 2


def _policy_from_mapping(policy: CommonnessPolicy | Mapping[str, Any] | None) -> CommonnessPolicy:
    if policy is None:
        result = CommonnessPolicy()
    elif isinstance(policy, CommonnessPolicy):
        result = policy
    else:
        known = CommonnessPolicy.__dataclass_fields__
        unexpected = sorted(set(policy) - set(known))
        if unexpected:
            raise ValueError(f"unknown commonness policy fields: {', '.join(unexpected)}")
        result = CommonnessPolicy(**{key: policy[key] for key in policy})
    if result.confidence_z <= 0:
        raise ValueError("confidence_z must be positive")
    if result.minimum_eligible_subjects < 1:
        raise ValueError("minimum_eligible_subjects must be positive")
    if result.privacy_minimum_affected_subjects < 1:
        raise ValueError("privacy_minimum_affected_subjects must be positive")
    thresholds = [
        result.emerging_lower_bound,
        result.common_lower_bound,
        result.widespread_lower_bound,
    ]
    if not all(0 <= value <= 1 for value in thresholds):
        raise ValueError("commonness lower-bound thresholds must be in [0, 1]")
    if thresholds != sorted(thresholds):
        raise ValueError("commonness thresholds must be non-decreasing")
    return result


def wilson_score_interval(successes: int, total: int, *, z: float = 1.96) -> tuple[float, float]:
    if total < 0 or successes < 0 or successes > total:
        raise ValueError("successes and total must satisfy 0 <= successes <= total")
    if z <= 0:
        raise ValueError("z must be positive")
    if total == 0:
        return 0.0, 0.0
    proportion = successes / total
    z_squared = z * z
    denominator = 1 + z_squared / total
    center = (proportion + z_squared / (2 * total)) / denominator
    margin = (
        z
        * math.sqrt(
            proportion * (1 - proportion) / total
            + z_squared / (4 * total * total)
        )
        / denominator
    )
    return max(0.0, center - margin), min(1.0, center + margin)


def _normalize_subjects(subjects: Iterable[str]) -> set[str]:
    normalized: set[str] = set()
    for subject in subjects:
        if subject is None:
            continue
        value = str(subject).strip()
        if value:
            normalized.add(value)
    return normalized


def _deduplicated_channels(
    eligible: set[str],
    affected_subject_ids_by_channel: Mapping[str, Iterable[str]],
) -> dict[str, set[str]]:
    channels = {
        str(channel): _normalize_subjects(subjects) & eligible
        for channel, subjects in affected_subject_ids_by_channel.items()
    }
    return {channel: subjects for channel, subjects in channels.items() if subjects}


def _union_subjects(channels: Mapping[str, set[str]]) -> set[str]:
    return set().union(*channels.values()) if channels else set()


def _channel_class(channel: str) -> str:
    return CHANNEL_EVIDENCE_CLASS.get(channel, "proxy")


def _contains_forbidden_identity_keys(value: Any) -> list[str]:
    findings: list[str] = []
    if isinstance(value, dict):
        for key, nested in value.items():
            normalized = str(key).casefold()
            if normalized in FORBIDDEN_AGGREGATE_KEYS or normalized.endswith("_subject_ids"):
                findings.append(str(key))
            findings.extend(_contains_forbidden_identity_keys(nested))
    elif isinstance(value, list):
        for nested in value:
            findings.extend(_contains_forbidden_identity_keys(nested))
    return findings


def _contains_array_values(value: Any, path: str = "$") -> list[str]:
    findings: list[str] = []
    if isinstance(value, dict):
        for key, nested in value.items():
            findings.extend(_contains_array_values(nested, f"{path}.{key}"))
    elif isinstance(value, list):
        findings.append(path)
    return findings


def validate_commonness_aggregate(payload: Mapping[str, Any]) -> dict[str, Any]:
    errors: list[str] = []
    unexpected_keys = sorted(set(payload) - ALLOWED_AGGREGATE_KEYS)
    if unexpected_keys:
        errors.append(f"unknown aggregate fields: {', '.join(unexpected_keys)}")
    if payload.get("schema_version") != AGGREGATE_SCHEMA_VERSION:
        errors.append(f"schema_version must be {AGGREGATE_SCHEMA_VERSION}")
    problem_id = str(payload.get("problem_id") or "").strip()
    if not problem_id:
        errors.append("problem_id is required")
    risk_class = str(payload.get("risk_class") or "")
    if risk_class not in RISK_CLASS_ORDER:
        errors.append(f"risk_class must be one of {', '.join(RISK_CLASS_ORDER)}")
    cohort = payload.get("cohort")
    if not isinstance(cohort, dict) or not str(cohort.get("id") or "").strip():
        errors.append("cohort.id is required")
    elif set(cohort) - {"id", "selector"}:
        errors.append(
            f"unknown cohort fields: {', '.join(sorted(set(cohort) - {'id', 'selector'}))}"
        )
    if isinstance(cohort, dict):
        selector = cohort.get("selector")
        if not isinstance(selector, dict):
            errors.append("cohort.selector must be an object")
        elif any(
            not isinstance(value, (str, int, float, bool)) and value is not None
            for value in selector.values()
        ):
            errors.append("cohort.selector values must be scalar and non-identifying")
    window = payload.get("window")
    if not isinstance(window, dict) or not window.get("start") or not window.get("end"):
        errors.append("window.start and window.end are required")

    eligible_count = payload.get("eligible_subject_count")
    affected_count = payload.get("deduplicated_affected_subject_count")
    if not isinstance(eligible_count, int) or isinstance(eligible_count, bool) or eligible_count < 0:
        errors.append("eligible_subject_count must be a non-negative integer")
        eligible_count = 0
    if not isinstance(affected_count, int) or isinstance(affected_count, bool) or affected_count < 0:
        errors.append("deduplicated_affected_subject_count must be a non-negative integer")
        affected_count = 0
    if isinstance(eligible_count, int) and isinstance(affected_count, int) and affected_count > eligible_count:
        errors.append("deduplicated_affected_subject_count cannot exceed eligible_subject_count")

    channels = payload.get("channel_counts")
    if not isinstance(channels, dict) or not channels:
        errors.append("channel_counts must be a non-empty object")
        channels = {}
    normalized_channels: dict[str, int] = {}
    if isinstance(channels, dict):
        for channel, count in channels.items():
            name = str(channel).strip()
            if not name:
                errors.append("channel_counts keys cannot be empty")
                continue
            if not isinstance(count, int) or isinstance(count, bool) or count < 0:
                errors.append(f"channel_counts.{name} must be a non-negative integer")
                continue
            if isinstance(eligible_count, int) and count > eligible_count:
                errors.append(f"channel_counts.{name} cannot exceed eligible_subject_count")
            normalized_channels[name] = count
    if normalized_channels and isinstance(affected_count, int):
        if affected_count < max(normalized_channels.values()):
            errors.append("deduplicated affected count cannot be below the largest channel count")
        if affected_count > sum(normalized_channels.values()):
            errors.append("deduplicated affected count cannot exceed the sum of channel counts")

    previous = payload.get("previous_window")
    if previous is not None:
        if not isinstance(previous, dict):
            errors.append("previous_window must be an object")
        else:
            previous_eligible = previous.get("eligible_subject_count")
            previous_affected = previous.get("deduplicated_affected_subject_count")
            if not isinstance(previous_eligible, int) or previous_eligible < 0:
                errors.append("previous_window.eligible_subject_count must be a non-negative integer")
            if not isinstance(previous_affected, int) or previous_affected < 0:
                errors.append("previous_window.deduplicated_affected_subject_count must be a non-negative integer")
            if (
                isinstance(previous_eligible, int)
                and isinstance(previous_affected, int)
                and previous_affected > previous_eligible
            ):
                errors.append("previous_window affected count cannot exceed eligible count")

    recurrence = payload.get("recurrence") or {}
    if not isinstance(recurrence, dict):
        errors.append("recurrence must be an object")
    else:
        resolved = recurrence.get("resolved_episode_count", 0)
        recurring = recurrence.get("recurring_episode_count", 0)
        if not isinstance(resolved, int) or resolved < 0:
            errors.append("recurrence.resolved_episode_count must be a non-negative integer")
        if not isinstance(recurring, int) or recurring < 0:
            errors.append("recurrence.recurring_episode_count must be a non-negative integer")
        if isinstance(resolved, int) and isinstance(recurring, int) and recurring > resolved:
            errors.append("recurring episode count cannot exceed resolved episode count")

    forbidden = sorted(set(_contains_forbidden_identity_keys(payload)))
    array_paths = sorted(set(_contains_array_values(payload)))
    if forbidden:
        errors.append(f"aggregate payload cannot contain raw identity lists: {', '.join(forbidden)}")
    if array_paths:
        errors.append(
            f"aggregate payload is count-only and cannot contain arrays: {', '.join(array_paths)}"
        )
    return {
        "valid": not errors,
        "errors": errors,
        "privacy_safe_aggregate": not forbidden and not array_paths,
        "normalized_channel_counts": normalized_channels,
    }


def _assess_from_counts(
    *,
    problem_id: str,
    risk_class: str,
    cohort_id: str,
    cohort_selector: Mapping[str, Any] | None,
    window_start: str | None,
    window_end: str | None,
    eligible_count: int,
    affected_count: int,
    channel_counts: Mapping[str, int],
    previous_ratio: float | None,
    resolved_episode_count: int,
    recurring_episode_count: int,
    policy: CommonnessPolicy | Mapping[str, Any] | None,
) -> dict[str, Any]:
    effective = _policy_from_mapping(policy)
    affected_ratio = affected_count / eligible_count if eligible_count else 0.0
    prevalence_lower, prevalence_upper = wilson_score_interval(
        affected_count,
        eligible_count,
        z=effective.confidence_z,
    )
    channel_ratios = {
        channel: count / eligible_count if eligible_count else 0.0
        for channel, count in channel_counts.items()
    }
    channel_lower_bounds = {
        channel: wilson_score_interval(count, eligible_count, z=effective.confidence_z)[0]
        for channel, count in channel_counts.items()
    }
    direct_channel_count = sum(
        count > 0 and _channel_class(channel) == "direct"
        for channel, count in channel_counts.items()
    )
    strong_proxy_channel_count = sum(
        count > 0 and _channel_class(channel) == "strong_proxy"
        for channel, count in channel_counts.items()
    )
    independent_channel_count = sum(count > 0 for count in channel_counts.values())
    growth_percentage_points = (
        affected_ratio - previous_ratio if previous_ratio is not None else None
    )

    recurrence_ratio: float | None = None
    recurrence_lower_bound: float | None = None
    if resolved_episode_count:
        recurrence_ratio = recurring_episode_count / resolved_episode_count
        recurrence_lower_bound = wilson_score_interval(
            recurring_episode_count,
            resolved_episode_count,
            z=effective.confidence_z,
        )[0]

    has_direct_evidence = direct_channel_count > 0
    has_strong_proxy = strong_proxy_channel_count > 0
    has_diverse_evidence = independent_channel_count >= effective.minimum_independent_channels
    evidence_gate = has_direct_evidence or has_strong_proxy or has_diverse_evidence
    sample_is_adequate = eligible_count >= effective.minimum_eligible_subjects
    privacy_suppressed = affected_count < effective.privacy_minimum_affected_subjects

    reasons: list[str] = []
    if not sample_is_adequate:
        reasons.append("eligible_cohort_below_minimum")
    if privacy_suppressed:
        reasons.append("affected_count_below_privacy_minimum")
    if has_direct_evidence:
        reasons.append("direct_evidence_channel_present")
    if has_strong_proxy:
        reasons.append("strong_proxy_channel_present")
    if has_diverse_evidence:
        reasons.append("multiple_independent_channels_present")
    if (
        growth_percentage_points is not None
        and growth_percentage_points >= effective.rapid_growth_percentage_points
    ):
        reasons.append("rapid_growth_detected")
    if recurring_episode_count:
        reasons.append("verified_recurrence_present")

    if not sample_is_adequate or privacy_suppressed or not affected_count:
        state = "insufficient_data"
    elif evidence_gate and prevalence_lower >= effective.widespread_lower_bound:
        state = "widespread"
        reasons.append("prevalence_lower_bound_reached_widespread_band")
    elif evidence_gate and prevalence_lower >= effective.common_lower_bound:
        state = "common"
        reasons.append("prevalence_lower_bound_reached_common_band")
    elif evidence_gate and (
        prevalence_lower >= effective.emerging_lower_bound
        or (
            growth_percentage_points is not None
            and growth_percentage_points >= effective.rapid_growth_percentage_points
        )
    ):
        state = "emerging"
        reasons.append("emerging_prevalence_or_growth_signal")
    else:
        state = "observed"
        if not evidence_gate:
            reasons.append("evidence_source_diversity_or_strength_insufficient")
        else:
            reasons.append("prevalence_lower_bound_below_emerging_band")

    interval_width = prevalence_upper - prevalence_lower
    sample_precision = max(0.0, 1.0 - interval_width)
    reliability_values = [
        CHANNEL_RELIABILITY[_channel_class(channel)]
        for channel, count in channel_counts.items()
        if count > 0
    ]
    evidence_reliability = (
        sum(reliability_values) / len(reliability_values)
        if reliability_values
        else 0.0
    )
    diversity_bonus = min(
        1.0,
        independent_channel_count / max(effective.minimum_independent_channels, 1),
    )
    confidence = round(
        sample_precision * evidence_reliability * (0.7 + 0.3 * diversity_bonus),
        4,
    )

    assessment = CommonnessAssessment(
        problem_id=problem_id,
        risk_class=risk_class,
        cohort_id=cohort_id,
        cohort_selector=dict(cohort_selector or {}),
        window_start=window_start,
        window_end=window_end,
        state=state,
        eligible_subject_count=eligible_count,
        affected_subject_count=affected_count,
        unaffected_subject_count=max(0, eligible_count - affected_count),
        affected_ratio=round(affected_ratio, 6),
        prevalence_lower_bound=round(prevalence_lower, 6),
        prevalence_upper_bound=round(prevalence_upper, 6),
        previous_affected_ratio=round(previous_ratio, 6) if previous_ratio is not None else None,
        growth_percentage_points=(
            round(growth_percentage_points, 6)
            if growth_percentage_points is not None
            else None
        ),
        channel_counts=dict(channel_counts),
        channel_ratios={key: round(value, 6) for key, value in channel_ratios.items()},
        channel_lower_bounds={
            key: round(value, 6) for key, value in channel_lower_bounds.items()
        },
        independent_channel_count=independent_channel_count,
        direct_channel_count=direct_channel_count,
        strong_proxy_channel_count=strong_proxy_channel_count,
        recurrence_count=recurring_episode_count,
        resolved_episode_count=resolved_episode_count,
        recurrence_ratio=round(recurrence_ratio, 6) if recurrence_ratio is not None else None,
        recurrence_lower_bound=(
            round(recurrence_lower_bound, 6)
            if recurrence_lower_bound is not None
            else None
        ),
        privacy_suppressed=privacy_suppressed,
        confidence=confidence,
        is_common=state in {"common", "widespread"},
        reasons=reasons,
    )
    return asdict(assessment)


def assess_problem_commonness(
    *,
    problem_id: str,
    risk_class: str,
    eligible_subject_ids: Iterable[str],
    affected_subject_ids_by_channel: Mapping[str, Iterable[str]],
    cohort_id: str = "default",
    cohort_selector: Mapping[str, Any] | None = None,
    window_start: str | None = None,
    window_end: str | None = None,
    previous_affected_subject_ids_by_channel: Mapping[str, Iterable[str]] | None = None,
    resolved_episode_count: int = 0,
    recurring_episode_count: int = 0,
    policy: CommonnessPolicy | Mapping[str, Any] | None = None,
) -> dict[str, Any]:
    if risk_class not in RISK_CLASS_ORDER:
        raise ValueError(f"unknown risk_class: {risk_class}")
    if resolved_episode_count < 0 or recurring_episode_count < 0:
        raise ValueError("episode counts cannot be negative")
    if recurring_episode_count > resolved_episode_count:
        raise ValueError("recurring_episode_count cannot exceed resolved_episode_count")

    eligible = _normalize_subjects(eligible_subject_ids)
    channels = _deduplicated_channels(eligible, affected_subject_ids_by_channel)
    affected = _union_subjects(channels)
    previous_ratio: float | None = None
    if previous_affected_subject_ids_by_channel is not None:
        previous_channels = _deduplicated_channels(
            eligible,
            previous_affected_subject_ids_by_channel,
        )
        previous_count = len(_union_subjects(previous_channels))
        previous_ratio = previous_count / len(eligible) if eligible else 0.0
    return _assess_from_counts(
        problem_id=problem_id,
        risk_class=risk_class,
        cohort_id=str(cohort_id),
        cohort_selector=cohort_selector,
        window_start=window_start,
        window_end=window_end,
        eligible_count=len(eligible),
        affected_count=len(affected),
        channel_counts={channel: len(subjects) for channel, subjects in channels.items()},
        previous_ratio=previous_ratio,
        resolved_episode_count=resolved_episode_count,
        recurring_episode_count=recurring_episode_count,
        policy=policy,
    )


def assess_problem_commonness_from_aggregate(
    payload: Mapping[str, Any],
    *,
    policy: CommonnessPolicy | Mapping[str, Any] | None = None,
) -> dict[str, Any]:
    validation = validate_commonness_aggregate(payload)
    if not validation["valid"]:
        raise ValueError("; ".join(validation["errors"]))
    cohort = dict(payload["cohort"])
    window = dict(payload["window"])
    previous = payload.get("previous_window")
    previous_ratio: float | None = None
    if isinstance(previous, dict):
        previous_eligible = int(previous["eligible_subject_count"])
        previous_affected = int(previous["deduplicated_affected_subject_count"])
        previous_ratio = previous_affected / previous_eligible if previous_eligible else 0.0
    recurrence = payload.get("recurrence") or {}
    return _assess_from_counts(
        problem_id=str(payload["problem_id"]),
        risk_class=str(payload["risk_class"]),
        cohort_id=str(cohort["id"]),
        cohort_selector=cohort.get("selector") if isinstance(cohort.get("selector"), dict) else {},
        window_start=str(window["start"]),
        window_end=str(window["end"]),
        eligible_count=int(payload["eligible_subject_count"]),
        affected_count=int(payload["deduplicated_affected_subject_count"]),
        channel_counts=validation["normalized_channel_counts"],
        previous_ratio=previous_ratio,
        resolved_episode_count=int(recurrence.get("resolved_episode_count", 0)),
        recurring_episode_count=int(recurrence.get("recurring_episode_count", 0)),
        policy=policy,
    )


def build_screening_recommendation(
    assessment: Mapping[str, Any],
    *,
    detector_id: str,
    detector_version: str,
    read_only: bool,
    estimated_cost: str = "low",
    cooldown_hours: int = 168,
    expires_at: str | None = None,
) -> dict[str, Any]:
    risk_class = str(assessment.get("risk_class") or "")
    if risk_class not in RISK_CLASS_ORDER:
        raise ValueError(f"unknown risk_class: {risk_class}")
    if not detector_id or not detector_version:
        raise ValueError("screening recommendation requires detector_id and detector_version")
    if estimated_cost not in {"low", "medium", "high"}:
        raise ValueError("estimated_cost must be low, medium, or high")
    if cooldown_hours < 1:
        raise ValueError("cooldown_hours must be positive")

    state = str(assessment.get("state") or "insufficient_data")
    if state not in COMMONNESS_STATES:
        raise ValueError(f"unknown commonness state: {state}")
    affected_count = int(assessment.get("affected_subject_count") or 0)
    confidence = float(assessment.get("confidence") or 0)
    direct_channels = int(assessment.get("direct_channel_count") or 0)
    recurrence_count = int(assessment.get("recurrence_count") or 0)
    reasons: list[str] = []
    recommended = False
    intensity = "watch"

    if not read_only:
        reasons.append("screening_detector_is_not_read_only")
    elif affected_count == 0:
        reasons.append("no_affected_subjects_observed")
    elif risk_class == "irreversible" and direct_channels > 0:
        recommended = True
        intensity = "urgent" if confidence >= 0.5 and estimated_cost == "low" else "scheduled"
        reasons.append("direct_irreversible_risk_warrants_prevalence_independent_screening")
    elif risk_class == "common_high_risk" and state in {"emerging", "common", "widespread"}:
        recommended = True
        intensity = "urgent" if state == "widespread" and estimated_cost == "low" else "scheduled"
        reasons.append("high_risk_problem_has_sufficient_prevalence_evidence")
    elif risk_class == "recurring" and recurrence_count > 0:
        recommended = True
        intensity = "scheduled" if state in {"common", "widespread"} else "opportunistic"
        reasons.append("verified_recurrence_warrants_follow_up_screening")
    elif risk_class == "common" and state in {"common", "widespread"}:
        recommended = True
        intensity = "scheduled" if estimated_cost == "low" else "opportunistic"
        reasons.append("common_problem_warrants_unaffected_cohort_screening")
    else:
        reasons.append("screening_evidence_threshold_not_met")

    if recommended and estimated_cost == "high" and intensity in {"urgent", "scheduled"}:
        intensity = "opportunistic"
        reasons.append("high_probe_cost_downgraded_screening_intensity")

    return asdict(
        ScreeningRecommendation(
            problem_id=str(assessment.get("problem_id") or ""),
            risk_class=risk_class,
            recommended=recommended,
            intensity=intensity,
            assessment_state=state,
            detector_id=detector_id,
            detector_version=detector_version,
            read_only=read_only,
            estimated_cost=estimated_cost,
            cooldown_hours=cooldown_hours,
            expires_at=expires_at,
            reasons=reasons,
        )
    )


def rank_screening_recommendations(recommendations: Iterable[dict[str, Any]]) -> list[dict[str, Any]]:
    intensity_order = {"urgent": 0, "scheduled": 1, "opportunistic": 2, "watch": 3}
    return sorted(
        recommendations,
        key=lambda item: (
            RISK_CLASS_ORDER.get(str(item.get("risk_class")), 99),
            intensity_order.get(str(item.get("intensity")), 99),
            -float(item.get("prevalence_lower_bound", item.get("affected_ratio", 0))),
            -float(item.get("confidence", 0)),
            str(item.get("problem_id", "")),
        ),
    )
