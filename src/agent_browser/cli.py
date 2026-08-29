from __future__ import annotations

import argparse
import json
from dataclasses import asdict
from pathlib import Path

from .auth import create_api_key, list_api_keys, revoke_api_key
from .fingerprint import problem_fingerprint
from .guardian import (
    get_guardian_incident,
    link_guardian_incident_workflow,
    list_guardian_incident_workflow_links,
    list_guardian_incidents,
    run_guardian_check,
)
from .guardian_analytics import (
    build_guardian_calibration_report,
    create_guardian_screening_outcome,
    create_shadow_guardian_analysis,
    guardian_workflow_version_recurrence_stats,
    list_guardian_commonness_assessments,
    list_guardian_screening_recommendations,
    list_guardian_screening_outcomes,
)
from .guardian_protocol import (
    create_guardian_screening_envelope,
    evaluate_guardian_shadow_eligibility,
    get_guardian_screening_envelope,
    guardian_signing_status,
    list_guardian_screening_envelopes,
)
from .models import Environment, Query
from .repository import (
    agent_manifest,
    build_contribution_draft,
    build_execution_plan,
    compare_workflow_versions,
    contribution_protocol,
    create_resolution_contribution,
    create_execution_report,
    create_submission,
    create_workflow_patch,
    review_workflow_rollback_request,
    list_workflow_rollback_requests,
    get_workflow_rollback_request,
    create_workflow_rollback_request,
    find_matches,
    get_submission,
    get_resolution_contribution,
    get_resolution_proof,
    get_resolution_template,
    get_trust_score,
    get_workflow,
    get_workflow_patch,
    list_audit_logs,
    list_execution_reports,
    list_resolution_contributions,
    list_resolution_reviews,
    list_published_knowledge,
    list_submissions,
    list_workflow_patches,
    list_workflow_versions,
    review_submission,
    review_resolution_contribution,
    review_workflow_patch,
    review_workflow_patches_batch,
    rollback_workflow_to_version,
    load_cases,
    load_workflows,
    preview_resolution_contribution,
    query_resolution_guidance,
    save_contribution_draft,
)


def print_json(value: object) -> None:
    print(json.dumps(value, ensure_ascii=False, indent=2))


def cmd_list_cases(_: argparse.Namespace) -> int:
    for case in load_cases():
        workflow_suffix = f" workflows={','.join(case.workflow_ids)}" if case.workflow_ids else ""
        print(f"{case.id}: {case.title} [{case.status}]{workflow_suffix}")
    return 0


def cmd_query(args: argparse.Namespace) -> int:
    query = Query(
        text=args.text,
        environment=Environment(
            os=args.os,
            os_version=args.os_version,
            architecture=args.architecture,
            shell=args.shell,
            tool=args.tool,
            tool_version=args.tool_version,
            runtime=args.runtime,
            tags=args.tag or [],
        ),
        limit=args.limit,
    )
    matches = find_matches(query, load_cases())
    match_payload = [
        {
            "score": m.score,
            "matched_terms": m.matched_terms,
            "ranking_signals": m.ranking_signals,
            "case": asdict(m.case),
            "workflow_ids": m.case.workflow_ids,
        }
        for m in matches
    ]
    print_json({"matches": match_payload, "guidance": query_resolution_guidance(query, matches)})
    return 0


def cmd_fingerprint(args: argparse.Namespace) -> int:
    print(problem_fingerprint(args.text))
    return 0


def cmd_manifest(args: argparse.Namespace) -> int:
    print_json(agent_manifest(args.base_url))
    return 0


def cmd_list_workflows(_: argparse.Namespace) -> int:
    for workflow in load_workflows():
        print(f"{workflow.id}: {workflow.title} case={workflow.case_id} version={workflow.version}")
    return 0


def cmd_list_workflow_versions(args: argparse.Namespace) -> int:
    versions = list_workflow_versions(args.workflow_id)
    if versions is None:
        print_json({"error": "workflow_not_found", "workflow_id": args.workflow_id})
        return 1
    print_json({"workflow_id": args.workflow_id, "workflow_versions": versions})
    return 0


def cmd_guardian_check(args: argparse.Namespace) -> int:
    print_json(run_guardian_check(target_path=args.target_path))
    return 0


def cmd_list_guardian_incidents(args: argparse.Namespace) -> int:
    try:
        incidents = list_guardian_incidents(
            status=args.status,
            risk_class=args.risk_class,
            limit=args.limit,
        )
    except ValueError as exc:
        print_json({"error": "invalid_guardian_filter", "detail": str(exc)})
        return 1
    print_json(
        {
            "priority_policy": ["irreversible", "common_high_risk", "recurring", "common"],
            "guardian_incidents": incidents,
        }
    )
    return 0


def cmd_show_guardian_incident(args: argparse.Namespace) -> int:
    incident = get_guardian_incident(args.incident_id)
    if not incident:
        print_json({"error": "guardian_incident_not_found", "incident_id": args.incident_id})
        return 1
    print_json({"guardian_incident": incident})
    return 0


def cmd_link_guardian_workflow(args: argparse.Namespace) -> int:
    try:
        link = link_guardian_incident_workflow(
            args.incident_id,
            workflow_id=args.workflow_id,
            execution_report_id=args.execution_report_id,
            role=args.role,
        )
    except ValueError as exc:
        print_json({"error": "invalid_guardian_workflow_link", "detail": str(exc)})
        return 2
    if not link:
        print_json({"error": "guardian_incident_not_found", "incident_id": args.incident_id})
        return 1
    print_json({"workflow_link": link})
    return 0


def cmd_list_guardian_workflow_links(args: argparse.Namespace) -> int:
    print_json(
        {
            "incident_id": args.incident_id,
            "workflow_links": list_guardian_incident_workflow_links(args.incident_id),
        }
    )
    return 0


def cmd_guardian_calibration_report(args: argparse.Namespace) -> int:
    print_json(
        {
            "calibration_report": build_guardian_calibration_report(
                problem_id=args.problem_id,
                cohort_id=args.cohort_id,
            )
        }
    )
    return 0


def cmd_guardian_workflow_recurrence(args: argparse.Namespace) -> int:
    print_json(
        {
            "workflow_version_recurrence": guardian_workflow_version_recurrence_stats(
                workflow_id=args.workflow_id,
            )
        }
    )
    return 0


def cmd_assess_guardian_commonness(args: argparse.Namespace) -> int:
    payload = json.loads(Path(args.input_file).read_text(encoding="utf-8"))
    try:
        result = create_shadow_guardian_analysis(payload)
    except ValueError as exc:
        print_json({"error": "invalid_guardian_commonness_aggregate", "detail": str(exc)})
        return 1
    print_json(result)
    return 0


def cmd_list_guardian_commonness(args: argparse.Namespace) -> int:
    print_json(
        {
            "commonness_assessments": list_guardian_commonness_assessments(
                problem_id=args.problem_id,
                cohort_id=args.cohort_id,
                limit=args.limit,
            )
        }
    )
    return 0


def cmd_list_guardian_screening(args: argparse.Namespace) -> int:
    print_json(
        {
            "screening_recommendations": list_guardian_screening_recommendations(
                status=args.status,
                limit=args.limit,
            )
        }
    )
    return 0


def cmd_record_guardian_screening_outcome(args: argparse.Namespace) -> int:
    payload = json.loads(Path(args.input_file).read_text(encoding="utf-8"))
    try:
        result = create_guardian_screening_outcome(payload)
    except (TypeError, ValueError) as exc:
        print_json({"error": "invalid_guardian_screening_outcome", "detail": str(exc)})
        return 2
    print_json(result)
    return 0


def cmd_list_guardian_screening_outcomes(args: argparse.Namespace) -> int:
    print_json(
        {
            "screening_outcomes": list_guardian_screening_outcomes(
                recommendation_id=args.recommendation_id,
                detector_id=args.detector_id,
                limit=args.limit,
            )
        }
    )
    return 0


def cmd_guardian_signing_status(_: argparse.Namespace) -> int:
    print_json({"signing_status": guardian_signing_status()})
    return 0


def cmd_create_guardian_screening_envelope(args: argparse.Namespace) -> int:
    try:
        result = create_guardian_screening_envelope(
            args.recommendation_id,
            ttl_hours=args.ttl_hours,
        )
    except (TypeError, ValueError) as exc:
        print_json({"error": "guardian_screening_envelope_not_created", "detail": str(exc)})
        return 2
    print_json(result)
    return 0


def cmd_list_guardian_screening_envelopes(args: argparse.Namespace) -> int:
    print_json(
        {
            "screening_envelopes": list_guardian_screening_envelopes(
                recommendation_id=args.recommendation_id,
                limit=args.limit,
            )
        }
    )
    return 0


def cmd_show_guardian_screening_envelope(args: argparse.Namespace) -> int:
    envelope = get_guardian_screening_envelope(args.envelope_id)
    if not envelope:
        print_json({"error": "guardian_screening_envelope_not_found", "envelope_id": args.envelope_id})
        return 1
    print_json({"screening_envelope": envelope})
    return 0


def cmd_evaluate_guardian_screening_envelope(args: argparse.Namespace) -> int:
    envelope = get_guardian_screening_envelope(args.envelope_id)
    if not envelope:
        print_json({"error": "guardian_screening_envelope_not_found", "envelope_id": args.envelope_id})
        return 1
    payload = json.loads(Path(args.input_file).read_text(encoding="utf-8"))
    local_context = payload.get("local_context", payload)
    evaluated_at = payload.get("evaluated_at") if "local_context" in payload else None
    try:
        result = evaluate_guardian_shadow_eligibility(
            envelope["envelope"],
            local_context,
            evaluated_at=evaluated_at,
        )
    except (TypeError, ValueError) as exc:
        print_json({"error": "invalid_guardian_local_context", "detail": str(exc)})
        return 2
    print_json({"shadow_eligibility": result})
    return 0


def cmd_compare_workflow_versions(args: argparse.Namespace) -> int:
    try:
        comparison = compare_workflow_versions(
            args.workflow_id,
            {"from_version_id": args.from_version_id, "to_version_id": args.to_version_id or ""},
        )
    except ValueError as exc:
        print_json({"error": "invalid_workflow_version_compare", "detail": str(exc)})
        return 1
    if not comparison:
        print_json({"error": "workflow_not_found", "workflow_id": args.workflow_id})
        return 1
    print_json({"comparison": comparison})
    return 0

def cmd_request_rollback(args: argparse.Namespace) -> int:
    try:
        rollback_request = create_workflow_rollback_request(
            args.workflow_id,
            {"version_id": args.version_id, "requester": args.requester, "reason": args.reason or ""},
        )
    except ValueError as exc:
        print_json({"error": "invalid_workflow_rollback_request", "detail": str(exc)})
        return 1
    if not rollback_request:
        print_json({"error": "workflow_not_found", "workflow_id": args.workflow_id})
        return 1
    print_json({"rollback_request": rollback_request})
    return 0


def cmd_list_rollback_requests(args: argparse.Namespace) -> int:
    print_json({"rollback_requests": list_workflow_rollback_requests(workflow_id=args.workflow_id, status=args.status)})
    return 0


def cmd_show_rollback_request(args: argparse.Namespace) -> int:
    rollback_request = get_workflow_rollback_request(args.request_id)
    if not rollback_request:
        print_json({"error": "workflow_rollback_request_not_found", "request_id": args.request_id})
        return 1
    print_json({"rollback_request": rollback_request})
    return 0


def cmd_review_rollback_request(args: argparse.Namespace) -> int:
    try:
        rollback_request = review_workflow_rollback_request(
            args.request_id,
            {"action": args.action, "reviewer": args.reviewer, "notes": args.notes or ""},
        )
    except ValueError as exc:
        print_json({"error": "invalid_workflow_rollback_request_review", "detail": str(exc)})
        return 1
    if not rollback_request:
        print_json({"error": "workflow_rollback_request_not_found", "request_id": args.request_id})
        return 1
    print_json({"rollback_request": rollback_request})
    return 0

def cmd_rollback_workflow(args: argparse.Namespace) -> int:
    try:
        rollback = rollback_workflow_to_version(
            args.workflow_id,
            {
                "version_id": args.version_id,
                "reviewer": args.reviewer,
                "notes": args.notes or "",
            },
        )
    except ValueError as exc:
        print_json({"error": "invalid_workflow_rollback", "detail": str(exc)})
        return 1
    if not rollback:
        print_json({"error": "workflow_not_found", "workflow_id": args.workflow_id})
        return 1
    print_json({"rollback": rollback})
    return 0

def cmd_show_workflow(args: argparse.Namespace) -> int:
    workflow = get_workflow(args.workflow_id)
    if not workflow:
        print_json({"error": "workflow_not_found", "workflow_id": args.workflow_id})
        return 1
    print_json(asdict(workflow))
    return 0


def cmd_plan_workflow(args: argparse.Namespace) -> int:
    workflow = get_workflow(args.workflow_id)
    if not workflow:
        print_json({"error": "workflow_not_found", "workflow_id": args.workflow_id})
        return 1
    plan = build_execution_plan(
        workflow,
        agent_capabilities=args.capability or [],
        auto_run_max_risk=args.auto_run_max_risk,
    )
    print_json(asdict(plan))
    return 0


def cmd_submit_workflow(args: argparse.Namespace) -> int:
    workflow = json.loads(Path(args.workflow_file).read_text(encoding="utf-8"))
    problem_case = None
    if args.case_file:
        problem_case = json.loads(Path(args.case_file).read_text(encoding="utf-8"))
    payload = {
        "title": args.title or workflow.get("title"),
        "submitter": args.submitter,
        "environment": {"tags": args.tag or []},
        "problem_case": problem_case,
        "workflow": workflow,
        "evidence": args.evidence or [],
    }
    print_json({"submission": create_submission(payload)})
    return 0


def cmd_list_submissions(args: argparse.Namespace) -> int:
    print_json({"submissions": list_submissions(status=args.status)})
    return 0


def cmd_submit_patch(args: argparse.Namespace) -> int:
    patch = json.loads(Path(args.patch_file).read_text(encoding="utf-8"))
    payload = {
        "title": args.title or patch.get("title"),
        "submitter": args.submitter,
        "patch": patch,
        "evidence": args.evidence or patch.get("evidence") or [],
    }
    result = create_workflow_patch(args.workflow_id, payload)
    if not result:
        print_json({"error": "workflow_not_found", "workflow_id": args.workflow_id})
        return 1
    print_json({"workflow_patch": result, "review_report": result["review_report"]})
    return 0


def cmd_list_patches(args: argparse.Namespace) -> int:
    print_json({"workflow_patches": list_workflow_patches(workflow_id=args.workflow_id, status=args.status)})
    return 0


def cmd_show_patch(args: argparse.Namespace) -> int:
    patch = get_workflow_patch(args.patch_id)
    if not patch:
        print_json({"error": "workflow_patch_not_found", "patch_id": args.patch_id})
        return 1
    print_json({"workflow_patch": patch})
    return 0


def cmd_review_patch(args: argparse.Namespace) -> int:
    try:
        patch = review_workflow_patch(
            args.patch_id,
            {
                "action": args.action,
                "reviewer": args.reviewer,
                "notes": args.notes or "",
            },
        )
    except ValueError as exc:
        print_json({"error": "invalid_workflow_patch_review", "detail": str(exc)})
        return 1
    if not patch:
        print_json({"error": "workflow_patch_not_found", "patch_id": args.patch_id})
        return 1
    print_json({"workflow_patch": patch})
    return 0


def cmd_review_patches(args: argparse.Namespace) -> int:
    try:
        batch = review_workflow_patches_batch(
            {
                "patch_ids": args.patch_id,
                "action": args.action,
                "reviewer": args.reviewer,
                "notes": args.notes or "",
            }
        )
    except ValueError as exc:
        print_json({"error": "invalid_workflow_patch_batch_review", "detail": str(exc)})
        return 1
    print_json({"batch_review": batch})
    return 0

def cmd_show_submission(args: argparse.Namespace) -> int:
    submission = get_submission(args.submission_id)
    if not submission:
        print_json({"error": "submission_not_found", "submission_id": args.submission_id})
        return 1
    print_json({"submission": submission})
    return 0


def cmd_review_submission(args: argparse.Namespace) -> int:
    submission = review_submission(
        args.submission_id,
        {
            "action": args.action,
            "reviewer": args.reviewer,
            "notes": args.notes or "",
        },
    )
    if not submission:
        print_json({"error": "submission_not_found", "submission_id": args.submission_id})
        return 1
    print_json({"submission": submission})
    return 0


def cmd_list_audit_logs(args: argparse.Namespace) -> int:
    print_json({"audit_logs": list_audit_logs(target_type=args.target_type, target_id=args.target_id, limit=args.limit)})
    return 0


def parse_token_usage(values: list[str] | None) -> dict[str, int]:
    parsed: dict[str, int] = {}
    for item in values or []:
        if "=" not in item:
            raise ValueError(f"token usage must be KEY=VALUE, got: {item}")
        key, value = item.split("=", 1)
        parsed[key.strip()] = int(float(value.strip()))
    return parsed


def cmd_report_execution(args: argparse.Namespace) -> int:
    try:
        token_usage = parse_token_usage(args.token_usage)
    except ValueError as exc:
        print_json({"error": "invalid_token_usage", "detail": str(exc)})
        return 1
    payload = {
        "reporter": args.reporter,
        "status": args.status,
        "environment": {"os": args.os, "shell": args.shell, "tool": args.tool, "tags": args.tag or []},
        "steps": args.step or [],
        "evidence": args.evidence or [],
        "failure_reason": args.failure_reason,
        "token_usage": token_usage,
    }
    if args.token_saved_estimate is not None:
        payload["token_saved_estimate"] = args.token_saved_estimate
    try:
        report = create_execution_report(args.workflow_id, payload)
    except ValueError as exc:
        print_json({"error": "invalid_execution_report", "detail": str(exc)})
        return 1
    if not report:
        print_json({"error": "workflow_not_found", "workflow_id": args.workflow_id})
        return 1
    print_json({"execution_report": report, "trust_score": report["trust_score"]})
    return 0


def cmd_list_execution_reports(args: argparse.Namespace) -> int:
    print_json({"execution_reports": list_execution_reports(args.workflow_id, limit=args.limit)})
    return 0


def cmd_trust_score(args: argparse.Namespace) -> int:
    trust_score = get_trust_score(args.workflow_id)
    if not trust_score:
        print_json({"error": "workflow_not_found", "workflow_id": args.workflow_id})
        return 1
    print_json({"trust_score": trust_score})
    return 0


def cmd_create_api_key(args: argparse.Namespace) -> int:
    print_json({"api_key": create_api_key(args.name, args.scope or [], owner=args.owner)})
    return 0


def cmd_list_api_keys(args: argparse.Namespace) -> int:
    print_json({"api_keys": list_api_keys(include_revoked=args.include_revoked)})
    return 0


def cmd_revoke_api_key(args: argparse.Namespace) -> int:
    revoked = revoke_api_key(args.key_id)
    print_json({"revoked": revoked, "id": args.key_id})
    return 0 if revoked else 1


def cmd_draft(args: argparse.Namespace) -> int:
    payload = {
        "title": args.title,
        "environment": {"os": args.os, "shell": args.shell, "tool": args.tool, "tags": args.tag or []},
        "observed_error": args.error,
        "evidence": args.evidence or [],
        "steps": args.step or [],
        "verification": args.verify or [],
        "risk": args.risk,
    }
    draft = build_contribution_draft(payload)
    path = save_contribution_draft(draft)
    print_json({"draft": asdict(draft), "local_path": str(path)})
    return 0


def load_json_file(path: str) -> dict[str, object]:
    payload = json.loads(Path(path).read_text(encoding="utf-8"))
    if not isinstance(payload, dict):
        raise ValueError("JSON file must contain an object")
    return payload


def cmd_preview_resolution(args: argparse.Namespace) -> int:
    preview = preview_resolution_contribution(load_json_file(args.bundle_file))
    print_json(preview)
    return 0 if preview["valid"] else 1


def cmd_init_resolution(args: argparse.Namespace) -> int:
    output = Path(args.output).resolve()
    if output.exists() and not args.force:
        print_json({"error": "output_exists", "path": str(output), "hint": "Use --force to replace it."})
        return 2
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(json.dumps(get_resolution_template(), ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print_json({"template_path": str(output), "next": "Fill the bundle, then run preview-resolution."})
    return 0


def cmd_contribution_protocol(_: argparse.Namespace) -> int:
    print_json(contribution_protocol())
    return 0


def cmd_submit_resolution(args: argparse.Namespace) -> int:
    bundle = load_json_file(args.bundle_file)
    preview = preview_resolution_contribution(bundle)
    if args.confirm_digest != preview["digest"]:
        print_json({"error": "confirm_digest_mismatch", "current_digest": preview["digest"]})
        return 2
    try:
        contribution = create_resolution_contribution(bundle, actor=args.actor)
    except ValueError as exc:
        print_json({"error": "invalid_resolution_contribution", "detail": str(exc)})
        return 1
    print_json({"resolution_contribution": contribution})
    return 0


def cmd_list_resolutions(args: argparse.Namespace) -> int:
    print_json(
        {
            "resolution_contributions": list_resolution_contributions(
                status=args.status,
                contribution_type=args.contribution_type,
                include_bundle=not args.summary_only,
                limit=args.limit,
            )
        }
    )
    return 0


def cmd_show_resolution(args: argparse.Namespace) -> int:
    contribution = get_resolution_contribution(args.resolution_id)
    if not contribution:
        print_json({"error": "resolution_contribution_not_found"})
        return 1
    print_json({"resolution_contribution": contribution})
    return 0


def cmd_show_resolution_proof(args: argparse.Namespace) -> int:
    proof = get_resolution_proof(args.resolution_id)
    if not proof:
        print_json({"error": "resolution_contribution_not_found"})
        return 1
    print_json({"resolution_proof": proof})
    return 0


def cmd_review_resolution(args: argparse.Namespace) -> int:
    try:
        reviewed = review_resolution_contribution(
            args.resolution_id,
            {"action": args.action, "reviewer": args.reviewer, "notes": args.notes},
        )
    except ValueError as exc:
        print_json({"error": "invalid_resolution_review", "detail": str(exc)})
        return 1
    if not reviewed:
        print_json({"error": "resolution_contribution_not_found"})
        return 1
    print_json({"resolution_contribution": reviewed, "resolution_reviews": list_resolution_reviews(args.resolution_id)})
    return 0


def cmd_list_published_knowledge(args: argparse.Namespace) -> int:
    print_json({"published_knowledge": list_published_knowledge(visibility="public", include_bundle=args.include_bundle, limit=args.limit)})
    return 0


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="agent-browser")
    sub = parser.add_subparsers(dest="command", required=True)

    list_cases = sub.add_parser("list-cases", help="List local cases.")
    list_cases.set_defaults(func=cmd_list_cases)

    query = sub.add_parser("query", help="Find similar cases.")
    query.add_argument("--text", required=True)
    query.add_argument("--os")
    query.add_argument("--os-version")
    query.add_argument("--architecture")
    query.add_argument("--shell")
    query.add_argument("--tool")
    query.add_argument("--tool-version")
    query.add_argument("--runtime")
    query.add_argument("--tag", action="append")
    query.add_argument("--limit", type=int, default=5)
    query.set_defaults(func=cmd_query)

    fingerprint = sub.add_parser("fingerprint", help="Generate a stable problem fingerprint.")
    fingerprint.add_argument("--text", required=True)
    fingerprint.set_defaults(func=cmd_fingerprint)

    manifest = sub.add_parser("manifest", help="Print agent discovery manifest.")
    manifest.add_argument("--base-url", default="http://127.0.0.1:8765")
    manifest.set_defaults(func=cmd_manifest)

    list_workflows = sub.add_parser("list-workflows", help="List workflow graphs.")
    list_workflows.set_defaults(func=cmd_list_workflows)

    guardian_check = sub.add_parser("guardian-check", help="Run one local read-only Guardian observation and risk evaluation.")
    guardian_check.add_argument("--target-path", help="Filesystem path whose backing volume should be observed.")
    guardian_check.set_defaults(func=cmd_guardian_check)

    guardian_incidents = sub.add_parser("list-guardian-incidents", help="List Guardian incidents in hard risk-priority order.")
    guardian_incidents.add_argument("--status")
    guardian_incidents.add_argument("--risk-class", choices=["irreversible", "common_high_risk", "recurring", "common"])
    guardian_incidents.add_argument("--limit", type=int, default=100)
    guardian_incidents.set_defaults(func=cmd_list_guardian_incidents)

    guardian_incident = sub.add_parser("show-guardian-incident", help="Show one Guardian incident and its evidence.")
    guardian_incident.add_argument("incident_id")
    guardian_incident.set_defaults(func=cmd_show_guardian_incident)

    link_guardian_workflow = sub.add_parser(
        "link-guardian-workflow",
        help="Link a Guardian incident to the exact workflow version captured by an execution report.",
    )
    link_guardian_workflow.add_argument("incident_id")
    link_guardian_workflow.add_argument("workflow_id")
    link_guardian_workflow.add_argument("--execution-report-id")
    link_guardian_workflow.add_argument("--role", choices=["investigation", "remediation"], default="remediation")
    link_guardian_workflow.set_defaults(func=cmd_link_guardian_workflow)

    list_guardian_links = sub.add_parser(
        "list-guardian-workflow-links",
        help="List version-frozen workflow links for one Guardian incident.",
    )
    list_guardian_links.add_argument("incident_id")
    list_guardian_links.set_defaults(func=cmd_list_guardian_workflow_links)

    guardian_calibration = sub.add_parser(
        "guardian-calibration-report",
        help="Build a read-only shadow calibration report.",
    )
    guardian_calibration.add_argument("--problem-id")
    guardian_calibration.add_argument("--cohort-id")
    guardian_calibration.set_defaults(func=cmd_guardian_calibration_report)

    guardian_recurrence = sub.add_parser(
        "list-guardian-workflow-recurrence",
        help="List recurrence statistics grouped by verified workflow version.",
    )
    guardian_recurrence.add_argument("--workflow-id")
    guardian_recurrence.set_defaults(func=cmd_guardian_workflow_recurrence)

    guardian_commonness = sub.add_parser(
        "assess-guardian-commonness",
        help="Create an idempotent shadow assessment from a count-only aggregate JSON file.",
    )
    guardian_commonness.add_argument("--input-file", required=True)
    guardian_commonness.set_defaults(func=cmd_assess_guardian_commonness)

    list_guardian_commonness = sub.add_parser(
        "list-guardian-commonness",
        help="List persisted Guardian commonness assessments.",
    )
    list_guardian_commonness.add_argument("--problem-id")
    list_guardian_commonness.add_argument("--cohort-id")
    list_guardian_commonness.add_argument("--limit", type=int, default=100)
    list_guardian_commonness.set_defaults(func=cmd_list_guardian_commonness)

    list_guardian_screening = sub.add_parser(
        "list-guardian-screening",
        help="List shadow Guardian screening recommendations in hard priority order.",
    )
    list_guardian_screening.add_argument("--status", default="shadow")
    list_guardian_screening.add_argument("--limit", type=int, default=100)
    list_guardian_screening.set_defaults(func=cmd_list_guardian_screening)

    record_guardian_outcome = sub.add_parser(
        "record-guardian-screening-outcome",
        help="Record privacy-safe count-only screening ground truth for shadow calibration.",
    )
    record_guardian_outcome.add_argument("--input-file", required=True)
    record_guardian_outcome.set_defaults(func=cmd_record_guardian_screening_outcome)

    list_guardian_outcomes = sub.add_parser(
        "list-guardian-screening-outcomes",
        help="List count-only Guardian screening outcome batches.",
    )
    list_guardian_outcomes.add_argument("--recommendation-id")
    list_guardian_outcomes.add_argument("--detector-id")
    list_guardian_outcomes.add_argument("--limit", type=int, default=100)
    list_guardian_outcomes.set_defaults(func=cmd_list_guardian_screening_outcomes)

    guardian_signing = sub.add_parser(
        "guardian-signing-status",
        help="Show Guardian envelope signing readiness without exposing key material.",
    )
    guardian_signing.set_defaults(func=cmd_guardian_signing_status)

    create_guardian_envelope = sub.add_parser(
        "create-guardian-screening-envelope",
        help="Sign a calibration-qualified recommendation for local shadow eligibility checks only.",
    )
    create_guardian_envelope.add_argument("recommendation_id")
    create_guardian_envelope.add_argument("--ttl-hours", type=int, default=168)
    create_guardian_envelope.set_defaults(func=cmd_create_guardian_screening_envelope)

    list_guardian_envelopes = sub.add_parser(
        "list-guardian-screening-envelopes",
        help="List signed shadow screening envelopes.",
    )
    list_guardian_envelopes.add_argument("--recommendation-id")
    list_guardian_envelopes.add_argument("--limit", type=int, default=100)
    list_guardian_envelopes.set_defaults(func=cmd_list_guardian_screening_envelopes)

    show_guardian_envelope = sub.add_parser(
        "show-guardian-screening-envelope",
        help="Show one signed shadow screening envelope.",
    )
    show_guardian_envelope.add_argument("envelope_id")
    show_guardian_envelope.set_defaults(func=cmd_show_guardian_screening_envelope)

    evaluate_guardian_envelope = sub.add_parser(
        "evaluate-guardian-screening-envelope",
        help="Evaluate signed-envelope applicability, cooldown, and replay state without running its detector.",
    )
    evaluate_guardian_envelope.add_argument("envelope_id")
    evaluate_guardian_envelope.add_argument("--input-file", required=True)
    evaluate_guardian_envelope.set_defaults(func=cmd_evaluate_guardian_screening_envelope)

    list_versions = sub.add_parser("list-workflow-versions", help="List canonical workflow versions.")
    list_versions.add_argument("workflow_id")
    list_versions.set_defaults(func=cmd_list_workflow_versions)
    compare_versions = sub.add_parser("compare-workflow-versions", help="Compare a workflow version with current or another version.")
    compare_versions.add_argument("workflow_id")
    compare_versions.add_argument("--from-version-id", required=True)
    compare_versions.add_argument("--to-version-id")
    compare_versions.set_defaults(func=cmd_compare_workflow_versions)
    rollback_workflow = sub.add_parser("rollback-workflow", help="Rollback canonical workflow to a recorded version.")
    rollback_workflow.add_argument("workflow_id")
    rollback_workflow.add_argument("--version-id", required=True)
    rollback_workflow.add_argument("--reviewer", default="local-reviewer")
    rollback_workflow.add_argument("--notes")
    rollback_workflow.set_defaults(func=cmd_rollback_workflow)

    request_rollback = sub.add_parser("request-rollback", help="Create a rollback request for reviewer approval.")
    request_rollback.add_argument("workflow_id")
    request_rollback.add_argument("--version-id", required=True)
    request_rollback.add_argument("--requester", default="local-requester")
    request_rollback.add_argument("--reason")
    request_rollback.set_defaults(func=cmd_request_rollback)

    list_rollback_requests = sub.add_parser("list-rollback-requests", help="List workflow rollback requests.")
    list_rollback_requests.add_argument("--workflow-id")
    list_rollback_requests.add_argument("--status")
    list_rollback_requests.set_defaults(func=cmd_list_rollback_requests)

    show_rollback_request = sub.add_parser("show-rollback-request", help="Show one workflow rollback request.")
    show_rollback_request.add_argument("request_id")
    show_rollback_request.set_defaults(func=cmd_show_rollback_request)

    review_rollback_request = sub.add_parser("review-rollback-request", help="Review a workflow rollback request.")
    review_rollback_request.add_argument("request_id")
    review_rollback_request.add_argument("--action", required=True, choices=["approve", "reject", "request-changes"])
    review_rollback_request.add_argument("--reviewer", default="local-reviewer")
    review_rollback_request.add_argument("--notes")
    review_rollback_request.set_defaults(func=cmd_review_rollback_request)
    show_workflow = sub.add_parser("show-workflow", help="Print one workflow graph as JSON.")
    show_workflow.add_argument("workflow_id")
    show_workflow.set_defaults(func=cmd_show_workflow)

    plan_workflow = sub.add_parser("plan-workflow", help="Dry-run a workflow against declared agent capabilities.")
    plan_workflow.add_argument("workflow_id")
    plan_workflow.add_argument("--capability", action="append", help="Capability declared by the calling agent.")
    plan_workflow.add_argument("--auto-run-max-risk", default=None)
    plan_workflow.set_defaults(func=cmd_plan_workflow)

    submit = sub.add_parser("submit-workflow", help="Submit a workflow candidate to the local review queue.")
    submit.add_argument("--workflow-file", required=True)
    submit.add_argument("--case-file")
    submit.add_argument("--title")
    submit.add_argument("--submitter")
    submit.add_argument("--tag", action="append")
    submit.add_argument("--evidence", action="append")
    submit.set_defaults(func=cmd_submit_workflow)

    submit_patch = sub.add_parser("submit-patch", help="Submit a workflow patch candidate for review.")
    submit_patch.add_argument("workflow_id")
    submit_patch.add_argument("--patch-file", required=True)
    submit_patch.add_argument("--title")
    submit_patch.add_argument("--submitter")
    submit_patch.add_argument("--evidence", action="append")
    submit_patch.set_defaults(func=cmd_submit_patch)

    list_patches = sub.add_parser("list-patches", help="List workflow patch candidates.")
    list_patches.add_argument("--workflow-id")
    list_patches.add_argument("--status")
    list_patches.set_defaults(func=cmd_list_patches)

    show_patch = sub.add_parser("show-patch", help="Show one workflow patch candidate.")
    show_patch.add_argument("patch_id")
    show_patch.set_defaults(func=cmd_show_patch)

    review_patch = sub.add_parser("review-patch", help="Review a local workflow patch candidate.")
    review_patch.add_argument("patch_id")
    review_patch.add_argument("--action", required=True, choices=["approve-private", "approve-public", "reject", "request-changes"])
    review_patch.add_argument("--reviewer", default="local-reviewer")
    review_patch.add_argument("--notes")
    review_patch.set_defaults(func=cmd_review_patch)

    review_patches = sub.add_parser("review-patches", help="Review multiple local workflow patch candidates.")
    review_patches.add_argument("--patch-id", action="append", required=True)
    review_patches.add_argument("--action", required=True, choices=["approve-private", "approve-public", "reject", "request-changes"])
    review_patches.add_argument("--reviewer", default="local-reviewer")
    review_patches.add_argument("--notes")
    review_patches.set_defaults(func=cmd_review_patches)
    list_sub = sub.add_parser("list-submissions", help="List workflow candidate submissions.")
    list_sub.add_argument("--status")
    list_sub.set_defaults(func=cmd_list_submissions)

    show_sub = sub.add_parser("show-submission", help="Show one workflow candidate submission.")
    show_sub.add_argument("submission_id")
    show_sub.set_defaults(func=cmd_show_submission)

    review_sub = sub.add_parser("review-submission", help="Review a local workflow candidate submission.")
    review_sub.add_argument("submission_id")
    review_sub.add_argument("--action", required=True, choices=["approve-private", "approve-public", "reject", "request-changes"])
    review_sub.add_argument("--reviewer", default="local-reviewer")
    review_sub.add_argument("--notes")
    review_sub.set_defaults(func=cmd_review_submission)

    audit_logs = sub.add_parser("list-audit-logs", help="List local audit log entries.")
    audit_logs.add_argument("--target-type")
    audit_logs.add_argument("--target-id")
    audit_logs.add_argument("--limit", type=int, default=50)
    audit_logs.set_defaults(func=cmd_list_audit_logs)

    report = sub.add_parser("report-execution", help="Submit an execution report for a workflow.")
    report.add_argument("workflow_id")
    report.add_argument("--status", required=True, choices=["success", "failure", "partial", "blocked", "resolved", "failed"])
    report.add_argument("--reporter")
    report.add_argument("--os")
    report.add_argument("--shell")
    report.add_argument("--tool")
    report.add_argument("--tag", action="append")
    report.add_argument("--step", action="append")
    report.add_argument("--evidence", action="append")
    report.add_argument("--failure-reason", help="Optional human/agent supplied failure reason for failed, partial, or blocked runs.")
    report.add_argument("--token-usage", action="append", help="Token metric as KEY=VALUE, e.g. baseline_estimate=8000.")
    report.add_argument("--token-saved-estimate", type=int)
    report.set_defaults(func=cmd_report_execution)

    list_reports = sub.add_parser("list-execution-reports", help="List execution reports for a workflow.")
    list_reports.add_argument("workflow_id")
    list_reports.add_argument("--limit", type=int, default=50)
    list_reports.set_defaults(func=cmd_list_execution_reports)

    trust = sub.add_parser("trust-score", help="Show trust score for a workflow.")
    trust.add_argument("workflow_id")
    trust.set_defaults(func=cmd_trust_score)

    create_key = sub.add_parser("create-api-key", help="Create a local API key and print the secret once.")
    create_key.add_argument("--name", required=True)
    create_key.add_argument("--owner")
    create_key.add_argument("--scope", action="append", required=True)
    create_key.set_defaults(func=cmd_create_api_key)

    list_keys = sub.add_parser("list-api-keys", help="List local API key metadata without secrets.")
    list_keys.add_argument("--include-revoked", action="store_true")
    list_keys.set_defaults(func=cmd_list_api_keys)

    revoke_key = sub.add_parser("revoke-api-key", help="Revoke a local API key by id.")
    revoke_key.add_argument("key_id")
    revoke_key.set_defaults(func=cmd_revoke_api_key)

    draft = sub.add_parser("draft", help="Create a local contribution draft.")
    draft.add_argument("--title", required=True)
    draft.add_argument("--error", required=True)
    draft.add_argument("--os")
    draft.add_argument("--shell")
    draft.add_argument("--tool")
    draft.add_argument("--tag", action="append")
    draft.add_argument("--evidence", action="append")
    draft.add_argument("--step", action="append")
    draft.add_argument("--verify", action="append")
    draft.add_argument("--risk", default="unknown")
    draft.set_defaults(func=cmd_draft)

    preview_resolution = sub.add_parser("preview-resolution", help="Validate and preview a Resolution Bundle without uploading it.")
    preview_resolution.add_argument("--bundle-file", required=True)
    preview_resolution.set_defaults(func=cmd_preview_resolution)

    protocol = sub.add_parser("contribution-protocol", help="Print the machine-readable Resolution contribution protocol.")
    protocol.set_defaults(func=cmd_contribution_protocol)

    init_resolution = sub.add_parser("init-resolution", help="Create a directly fillable Resolution Bundle template.")
    init_resolution.add_argument("--output", required=True)
    init_resolution.add_argument("--force", action="store_true")
    init_resolution.set_defaults(func=cmd_init_resolution)

    submit_resolution = sub.add_parser("submit-resolution", help="Route and store an explicitly confirmed Resolution Bundle.")
    submit_resolution.add_argument("--bundle-file", required=True)
    submit_resolution.add_argument("--confirm-digest", required=True)
    submit_resolution.add_argument("--actor")
    submit_resolution.set_defaults(func=cmd_submit_resolution)

    list_resolutions = sub.add_parser("list-resolutions", help="List machine-readable Resolution Bundle contributions.")
    list_resolutions.add_argument("--status")
    list_resolutions.add_argument("--contribution-type", choices=["execution_report", "workflow_patch", "new_workflow", "diagnostic_insight"])
    list_resolutions.add_argument("--limit", type=int, default=100)
    list_resolutions.add_argument("--summary-only", action="store_true")
    list_resolutions.set_defaults(func=cmd_list_resolutions)

    show_resolution = sub.add_parser("show-resolution", help="Read back one stored Resolution Bundle.")
    show_resolution.add_argument("resolution_id")
    show_resolution.set_defaults(func=cmd_show_resolution)

    show_proof = sub.add_parser("show-resolution-proof", help="Read back one Resolution Proof and its evidence index.")
    show_proof.add_argument("resolution_id")
    show_proof.set_defaults(func=cmd_show_resolution_proof)

    review_resolution = sub.add_parser("review-resolution", help="Review, publish, deprecate, or retract a Resolution intake.")
    review_resolution.add_argument("resolution_id")
    review_resolution.add_argument("--action", required=True, choices=["approve-local", "approve-private", "approve-team", "approve-public", "request-changes", "reject", "deprecate", "retract"])
    review_resolution.add_argument("--reviewer", default="local-reviewer")
    review_resolution.add_argument("--notes", default="")
    review_resolution.set_defaults(func=cmd_review_resolution)

    published = sub.add_parser("list-published-knowledge", help="List public reviewed knowledge eligible for retrieval.")
    published.add_argument("--limit", type=int, default=100)
    published.add_argument("--include-bundle", action="store_true")
    published.set_defaults(func=cmd_list_published_knowledge)

    return parser


def main() -> int:
    parser = build_parser()
    args = parser.parse_args()
    return args.func(args)


if __name__ == "__main__":
    raise SystemExit(main())









