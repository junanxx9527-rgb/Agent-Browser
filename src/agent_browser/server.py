from __future__ import annotations

import argparse
import json
import mimetypes
from dataclasses import asdict
from http import HTTPStatus
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any
from urllib.parse import urlparse

from . import __version__
from .auth import create_api_key, list_api_keys, revoke_api_key, scope_allows, verify_api_key
from .config import load_config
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
from .mcp_server import LocalAgentBrowserBackend, McpDispatcher, SUPPORTED_PROTOCOL_VERSIONS
from .models import Environment, Query
from .repository import (
    ROOT,
    agent_manifest,
    build_contribution_draft,
    build_execution_plan,
    compare_workflow_versions,
    contribution_protocol,
    create_resolution_contribution,
    create_execution_report,
    create_workflow_patch,
    review_workflow_rollback_request,
    list_workflow_rollback_requests,
    get_workflow_rollback_request,
    create_workflow_rollback_request,
    find_matches,
    create_submission,
    get_submission,
    get_resolution_contribution,
    get_resolution_proof,
    get_resolution_schema,
    get_resolution_template,
    get_trust_score,
    get_workflow,
    get_workflow_patch,
    get_workflows_for_case,
    load_cases,
    load_workflows,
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
    rollback_workflow_to_version,
    review_workflow_patch,
    review_workflow_patches_batch,
    preview_resolution_contribution,
    query_resolution_guidance,
    save_contribution_draft,
)

WEB_DIR = ROOT / "web"
CONFIG = load_config()


def api_path(path: str) -> str:
    if path == "/v1":
        return "/"
    if path.startswith("/v1/"):
        return path.removeprefix("/v1")
    return path


def base_url_for(handler: BaseHTTPRequestHandler) -> str:
    if CONFIG.public_base_url:
        return CONFIG.public_base_url.rstrip("/")
    forwarded_proto = handler.headers.get("X-Forwarded-Proto")
    forwarded_host = handler.headers.get("X-Forwarded-Host")
    if forwarded_host:
        return f"{forwarded_proto or 'https'}://{forwarded_host}".rstrip("/")
    host = handler.headers.get("Host", "127.0.0.1:8765")
    return f"http://{host}".rstrip("/")


def send_bytes(handler: BaseHTTPRequestHandler, status: int, body: bytes, content_type: str) -> None:
    handler.send_response(status)
    handler.send_header("Content-Type", content_type)
    handler.send_header("Access-Control-Allow-Origin", CONFIG.cors_origin)
    handler.send_header("Access-Control-Allow-Methods", "GET, POST, OPTIONS")
    handler.send_header("Access-Control-Allow-Headers", "Content-Type, Authorization, X-Agent-Browser-Key, X-Agent-Browser-Client")
    handler.send_header("X-Content-Type-Options", "nosniff")
    handler.send_header("Referrer-Policy", "no-referrer")
    handler.send_header("X-Frame-Options", "DENY")
    handler.send_header("Cross-Origin-Resource-Policy", "same-origin")
    if content_type.startswith("text/html"):
        handler.send_header(
            "Content-Security-Policy",
            "default-src 'self'; script-src 'self'; style-src 'self'; img-src 'self' data:; connect-src 'self'; base-uri 'none'; frame-ancestors 'none'",
        )
    handler.send_header("Content-Length", str(len(body)))
    handler.end_headers()
    if body:
        handler.wfile.write(body)


def json_response(handler: BaseHTTPRequestHandler, status: int, payload: dict[str, Any]) -> None:
    body = json.dumps(payload, ensure_ascii=False, indent=2).encode("utf-8")
    send_bytes(handler, status, body, "application/json; charset=utf-8")


def api_key_from_headers(handler: BaseHTTPRequestHandler) -> str | None:
    explicit = handler.headers.get("X-Agent-Browser-Key")
    if explicit:
        return explicit.strip()
    authorization = handler.headers.get("Authorization", "")
    if authorization.casefold().startswith("bearer "):
        return authorization[7:].strip()
    return None


def require_scope(handler: BaseHTTPRequestHandler, scope: str) -> bool:
    if not CONFIG.require_api_key:
        return True
    api_key = api_key_from_headers(handler)
    record = verify_api_key(api_key)
    if not record:
        json_response(handler, HTTPStatus.UNAUTHORIZED, {"error": "api_key_required", "required_scope": scope})
        return False
    if not scope_allows(record.scopes, scope):
        json_response(handler, HTTPStatus.FORBIDDEN, {"error": "insufficient_scope", "required_scope": scope})
        return False
    return True


def resolution_read_allowed(handler: BaseHTTPRequestHandler, contribution: dict[str, Any]) -> bool:
    if not CONFIG.require_api_key:
        return True
    record = verify_api_key(api_key_from_headers(handler))
    if not record:
        return False
    if contribution.get("status") == "published" and contribution.get("visibility") == "public":
        return True
    if contribution.get("owner_id") and contribution.get("owner_id") == record.owner:
        return True
    return scope_allows(record.scopes, "review:write") or scope_allows(record.scopes, "audit:read")


def valid_mcp_protocol_header(handler: BaseHTTPRequestHandler) -> bool:
    protocol_version = handler.headers.get("MCP-Protocol-Version")
    if not protocol_version:
        return True
    if protocol_version not in SUPPORTED_PROTOCOL_VERSIONS:
        json_response(handler, HTTPStatus.BAD_REQUEST, {"error": "unsupported_mcp_protocol_version", "supported": sorted(SUPPORTED_PROTOCOL_VERSIONS)})
        return False
    return True


def mcp_scope_authorizer(handler: BaseHTTPRequestHandler):
    def authorize(scope: str) -> dict[str, Any] | None:
        if not CONFIG.require_api_key:
            return None
        api_key = api_key_from_headers(handler)
        record = verify_api_key(api_key)
        if not record:
            return {"error": "api_key_required", "message": "api_key_required", "required_scope": scope}
        if not scope_allows(record.scopes, scope):
            return {"error": "insufficient_scope", "message": "insufficient_scope", "required_scope": scope}
        return None

    return authorize


def static_response(handler: BaseHTTPRequestHandler, raw_path: str) -> bool:
    if raw_path in {"/", "/ui", "/ui/"}:
        target = WEB_DIR / "index.html"
    elif raw_path.startswith("/web/"):
        target = WEB_DIR / raw_path.removeprefix("/web/")
    else:
        return False

    try:
        resolved = target.resolve()
        web_root = WEB_DIR.resolve()
        resolved.relative_to(web_root)
    except (FileNotFoundError, ValueError):
        json_response(handler, HTTPStatus.NOT_FOUND, {"error": "static_not_found"})
        return True

    if not resolved.is_file():
        json_response(handler, HTTPStatus.NOT_FOUND, {"error": "static_not_found"})
        return True

    content_type = mimetypes.guess_type(str(resolved))[0] or "application/octet-stream"
    if resolved.suffix == ".js":
        content_type = "text/javascript; charset=utf-8"
    elif resolved.suffix in {".html", ".css"}:
        content_type = f"text/{resolved.suffix[1:]}; charset=utf-8"
    send_bytes(handler, HTTPStatus.OK, resolved.read_bytes(), content_type)
    return True


def service_status() -> dict[str, Any]:
    cases = load_cases()
    workflows = load_workflows()
    submissions = list_submissions()
    report_count = sum(len(list_execution_reports(workflow.id, limit=500)) for workflow in workflows)
    patch_count = len(list_workflow_patches())
    resolution_count = len(list_resolution_contributions(include_bundle=False, limit=500))
    return {
        "ok": True,
        "service": "agent-brokerage",
        "version": __version__,
        "environment": CONFIG.environment,
        "storage": "sqlite",
        "counts": {
            "cases": len(cases),
            "workflows": len(workflows),
            "submissions": len(submissions),
            "execution_reports": report_count,
            "workflow_patches": patch_count,
            "resolution_contributions": resolution_count,
        },
    }


class AgentBrokerageHandler(BaseHTTPRequestHandler):
    server_version = f"AgentBrokerage/{__version__.rsplit('.', 1)[0]}"

    def do_OPTIONS(self) -> None:
        json_response(self, HTTPStatus.OK, {"ok": True})

    def do_DELETE(self) -> None:
        parsed = urlparse(self.path)
        path = api_path(parsed.path.rstrip("/") or "/")
        if path == "/mcp":
            send_bytes(self, HTTPStatus.METHOD_NOT_ALLOWED, b"", "application/json; charset=utf-8")
            return
        json_response(self, HTTPStatus.NOT_FOUND, {"error": "not_found"})

    def do_GET(self) -> None:
        parsed = urlparse(self.path)
        raw_path = parsed.path.rstrip("/") or "/"
        path = api_path(raw_path)

        if static_response(self, parsed.path):
            return
        if path == "/favicon.ico":
            send_bytes(self, HTTPStatus.NO_CONTENT, b"", "image/x-icon")
            return
        if path == "/health":
            json_response(self, HTTPStatus.OK, {"ok": True, "service": "agent-brokerage"})
            return
        if path == "/mcp":
            send_bytes(self, HTTPStatus.METHOD_NOT_ALLOWED, b"", "application/json; charset=utf-8")
            return
        if path == "/ready":
            json_response(self, HTTPStatus.OK, service_status())
            return
        if path in {"/agent-manifest.json", "/.well-known/agent-browser.json"}:
            json_response(self, HTTPStatus.OK, agent_manifest(base_url=base_url_for(self), api_key_required=CONFIG.require_api_key))
            return
        if path == "/contribution-protocol":
            json_response(self, HTTPStatus.OK, contribution_protocol(base_url_for(self)))
            return
        if path == "/resolution-template":
            json_response(self, HTTPStatus.OK, get_resolution_template())
            return
        if path.startswith("/schemas/"):
            schema = get_resolution_schema(path.removeprefix("/schemas/").strip("/"))
            if not schema:
                json_response(self, HTTPStatus.NOT_FOUND, {"error": "schema_not_found"})
                return
            json_response(self, HTTPStatus.OK, schema)
            return
        if path == "/published-knowledge":
            from urllib.parse import parse_qs
            try:
                limit = int((parse_qs(parsed.query).get("limit") or ["100"])[0])
            except ValueError:
                json_response(self, HTTPStatus.BAD_REQUEST, {"error": "invalid_limit"})
                return
            json_response(self, HTTPStatus.OK, {"published_knowledge": list_published_knowledge(visibility="public", limit=limit)})
            return
        if path == "/cases":
            cases = load_cases()
            json_response(self, HTTPStatus.OK, {"cases": [asdict(case) for case in cases]})
            return
        if path == "/workflows":
            workflows = load_workflows()
            json_response(self, HTTPStatus.OK, {"workflows": [asdict(workflow) for workflow in workflows]})
            return
        if path == "/guardian/incidents":
            if not require_scope(self, "guardian:read"):
                return
            from urllib.parse import parse_qs
            query = parse_qs(parsed.query)
            status = (query.get("status") or [None])[0]
            risk_class = (query.get("risk_class") or [None])[0]
            try:
                limit = int((query.get("limit") or ["100"])[0])
                incidents = list_guardian_incidents(status=status, risk_class=risk_class, limit=limit)
            except ValueError as exc:
                json_response(self, HTTPStatus.BAD_REQUEST, {"error": "invalid_guardian_filter", "detail": str(exc)})
                return
            json_response(
                self,
                HTTPStatus.OK,
                {
                    "priority_policy": ["irreversible", "common_high_risk", "recurring", "common"],
                    "guardian_incidents": incidents,
                },
            )
            return
        if path.startswith("/guardian/incidents/") and path.endswith("/workflow-links"):
            if not require_scope(self, "guardian:read"):
                return
            incident_id = path.removeprefix("/guardian/incidents/").removesuffix("/workflow-links").strip("/")
            if not get_guardian_incident(incident_id):
                json_response(self, HTTPStatus.NOT_FOUND, {"error": "guardian_incident_not_found"})
                return
            json_response(
                self,
                HTTPStatus.OK,
                {"workflow_links": list_guardian_incident_workflow_links(incident_id)},
            )
            return
        if path.startswith("/guardian/incidents/"):
            if not require_scope(self, "guardian:read"):
                return
            incident_id = path.removeprefix("/guardian/incidents/").strip("/")
            incident = get_guardian_incident(incident_id)
            if not incident:
                json_response(self, HTTPStatus.NOT_FOUND, {"error": "guardian_incident_not_found"})
                return
            json_response(self, HTTPStatus.OK, {"guardian_incident": incident})
            return
        if path == "/guardian/calibration-report":
            if not require_scope(self, "guardian:read"):
                return
            from urllib.parse import parse_qs
            query = parse_qs(parsed.query)
            json_response(
                self,
                HTTPStatus.OK,
                {
                    "calibration_report": build_guardian_calibration_report(
                        problem_id=(query.get("problem_id") or [None])[0],
                        cohort_id=(query.get("cohort_id") or [None])[0],
                    )
                },
            )
            return
        if path == "/guardian/workflow-version-recurrence":
            if not require_scope(self, "guardian:read"):
                return
            from urllib.parse import parse_qs
            query = parse_qs(parsed.query)
            json_response(
                self,
                HTTPStatus.OK,
                {
                    "workflow_version_recurrence": guardian_workflow_version_recurrence_stats(
                        workflow_id=(query.get("workflow_id") or [None])[0],
                    )
                },
            )
            return
        if path == "/guardian/commonness-assessments":
            if not require_scope(self, "guardian:read"):
                return
            from urllib.parse import parse_qs
            query = parse_qs(parsed.query)
            problem_id = (query.get("problem_id") or [None])[0]
            cohort_id = (query.get("cohort_id") or [None])[0]
            try:
                limit = int((query.get("limit") or ["100"])[0])
            except ValueError:
                json_response(self, HTTPStatus.BAD_REQUEST, {"error": "invalid_limit"})
                return
            json_response(
                self,
                HTTPStatus.OK,
                {
                    "commonness_assessments": list_guardian_commonness_assessments(
                        problem_id=problem_id,
                        cohort_id=cohort_id,
                        limit=limit,
                    )
                },
            )
            return
        if path == "/guardian/screening-recommendations":
            if not require_scope(self, "guardian:read"):
                return
            from urllib.parse import parse_qs
            query = parse_qs(parsed.query)
            status = (query.get("status") or ["shadow"])[0]
            try:
                limit = int((query.get("limit") or ["100"])[0])
            except ValueError:
                json_response(self, HTTPStatus.BAD_REQUEST, {"error": "invalid_limit"})
                return
            json_response(
                self,
                HTTPStatus.OK,
                {
                    "screening_recommendations": list_guardian_screening_recommendations(
                        status=status,
                        limit=limit,
                    )
                },
            )
            return
        if path == "/guardian/screening-outcomes":
            if not require_scope(self, "guardian:read"):
                return
            from urllib.parse import parse_qs
            query = parse_qs(parsed.query)
            try:
                limit = int((query.get("limit") or ["100"])[0])
            except ValueError:
                json_response(self, HTTPStatus.BAD_REQUEST, {"error": "invalid_limit"})
                return
            json_response(
                self,
                HTTPStatus.OK,
                {
                    "screening_outcomes": list_guardian_screening_outcomes(
                        recommendation_id=(query.get("recommendation_id") or [None])[0],
                        detector_id=(query.get("detector_id") or [None])[0],
                        limit=limit,
                    )
                },
            )
            return
        if path == "/guardian/signing-status":
            if not require_scope(self, "guardian:read"):
                return
            json_response(self, HTTPStatus.OK, {"signing_status": guardian_signing_status()})
            return
        if path == "/guardian/screening-envelopes":
            if not require_scope(self, "guardian:read"):
                return
            from urllib.parse import parse_qs
            query = parse_qs(parsed.query)
            try:
                limit = int((query.get("limit") or ["100"])[0])
            except ValueError:
                json_response(self, HTTPStatus.BAD_REQUEST, {"error": "invalid_limit"})
                return
            json_response(
                self,
                HTTPStatus.OK,
                {
                    "screening_envelopes": list_guardian_screening_envelopes(
                        recommendation_id=(query.get("recommendation_id") or [None])[0],
                        limit=limit,
                    )
                },
            )
            return
        if path.startswith("/guardian/screening-envelopes/"):
            if not require_scope(self, "guardian:read"):
                return
            envelope_id = path.removeprefix("/guardian/screening-envelopes/").strip("/")
            envelope = get_guardian_screening_envelope(envelope_id)
            if not envelope:
                json_response(self, HTTPStatus.NOT_FOUND, {"error": "guardian_screening_envelope_not_found"})
                return
            json_response(self, HTTPStatus.OK, {"screening_envelope": envelope})
            return
        if path == "/auth/whoami":
            record = verify_api_key(api_key_from_headers(self))
            if not record:
                json_response(self, HTTPStatus.UNAUTHORIZED, {"error": "api_key_required"})
                return
            json_response(
                self,
                HTTPStatus.OK,
                {
                    "api_key": {
                        "id": record.id,
                        "name": record.name,
                        "owner": record.owner,
                        "scopes": record.scopes,
                        "created_at": record.created_at,
                        "last_used_at": record.last_used_at,
                    }
                },
            )
            return
        if path == "/api-keys":
            if not require_scope(self, "admin:write"):
                return
            from urllib.parse import parse_qs
            include_revoked = (parse_qs(parsed.query).get("include_revoked") or ["false"])[0].casefold() in {"1", "true", "yes"}
            json_response(self, HTTPStatus.OK, {"api_keys": list_api_keys(include_revoked=include_revoked)})
            return
        if path == "/submissions":
            from urllib.parse import parse_qs
            status = (parse_qs(parsed.query).get("status") or [None])[0]
            json_response(self, HTTPStatus.OK, {"submissions": list_submissions(status=status)})
            return
        if path == "/audit-logs":
            if not require_scope(self, "audit:read"):
                return
            from urllib.parse import parse_qs
            query = parse_qs(parsed.query)
            target_type = (query.get("target_type") or [None])[0]
            target_id = (query.get("target_id") or [None])[0]
            try:
                limit = int((query.get("limit") or ["50"])[0])
            except ValueError:
                json_response(self, HTTPStatus.BAD_REQUEST, {"error": "invalid_limit"})
                return
            json_response(self, HTTPStatus.OK, {"audit_logs": list_audit_logs(target_type=target_type, target_id=target_id, limit=limit)})
            return
        if path == "/rollback-requests":
            from urllib.parse import parse_qs
            query = parse_qs(parsed.query)
            workflow_id = (query.get("workflow_id") or [None])[0]
            status = (query.get("status") or [None])[0]
            json_response(self, HTTPStatus.OK, {"rollback_requests": list_workflow_rollback_requests(workflow_id=workflow_id, status=status)})
            return
        if path == "/resolution-contributions":
            if not require_scope(self, "workflow:read"):
                return
            from urllib.parse import parse_qs
            query = parse_qs(parsed.query)
            status = (query.get("status") or [None])[0]
            contribution_type = (query.get("contribution_type") or [None])[0]
            try:
                limit = int((query.get("limit") or ["100"])[0])
            except ValueError:
                json_response(self, HTTPStatus.BAD_REQUEST, {"error": "invalid_limit"})
                return
            contributions = list_resolution_contributions(status, contribution_type, limit=limit)
            contributions = [item for item in contributions if resolution_read_allowed(self, item)]
            json_response(self, HTTPStatus.OK, {"resolution_contributions": contributions})
            return
        if path.startswith("/resolution-contributions/") and path.endswith("/reviews"):
            if not require_scope(self, "workflow:read"):
                return
            contribution_id = path.removeprefix("/resolution-contributions/").removesuffix("/reviews").strip("/")
            contribution = get_resolution_contribution(contribution_id)
            if not contribution:
                json_response(self, HTTPStatus.NOT_FOUND, {"error": "resolution_contribution_not_found"})
                return
            if not resolution_read_allowed(self, contribution):
                json_response(self, HTTPStatus.FORBIDDEN, {"error": "resolution_visibility_denied"})
                return
            json_response(self, HTTPStatus.OK, {"resolution_reviews": list_resolution_reviews(contribution_id)})
            return
        if path.startswith("/resolution-proofs/"):
            if not require_scope(self, "workflow:read"):
                return
            contribution_id = path.removeprefix("/resolution-proofs/").strip("/")
            proof = get_resolution_proof(contribution_id)
            if not proof:
                json_response(self, HTTPStatus.NOT_FOUND, {"error": "resolution_contribution_not_found"})
                return
            contribution = get_resolution_contribution(contribution_id)
            if contribution and not resolution_read_allowed(self, contribution):
                json_response(self, HTTPStatus.FORBIDDEN, {"error": "resolution_visibility_denied"})
                return
            json_response(self, HTTPStatus.OK, {"resolution_proof": proof})
            return
        if path.startswith("/resolution-contributions/"):
            if not require_scope(self, "workflow:read"):
                return
            contribution_id = path.removeprefix("/resolution-contributions/").strip("/")
            contribution = get_resolution_contribution(contribution_id)
            if not contribution:
                json_response(self, HTTPStatus.NOT_FOUND, {"error": "resolution_contribution_not_found"})
                return
            if not resolution_read_allowed(self, contribution):
                json_response(self, HTTPStatus.FORBIDDEN, {"error": "resolution_visibility_denied"})
                return
            json_response(self, HTTPStatus.OK, {"resolution_contribution": contribution})
            return
        if path.startswith("/rollback-requests/"):
            request_id = path.removeprefix("/rollback-requests/").strip("/")
            rollback_request = get_workflow_rollback_request(request_id)
            if not rollback_request:
                json_response(self, HTTPStatus.NOT_FOUND, {"error": "workflow_rollback_request_not_found"})
                return
            json_response(self, HTTPStatus.OK, {"rollback_request": rollback_request})
            return
        if path == "/patches":
            from urllib.parse import parse_qs
            query = parse_qs(parsed.query)
            status = (query.get("status") or [None])[0]
            workflow_id = (query.get("workflow_id") or [None])[0]
            json_response(self, HTTPStatus.OK, {"workflow_patches": list_workflow_patches(workflow_id=workflow_id, status=status)})
            return
        if path.startswith("/patches/"):
            patch_id = path.removeprefix("/patches/").strip("/")
            patch = get_workflow_patch(patch_id)
            if not patch:
                json_response(self, HTTPStatus.NOT_FOUND, {"error": "workflow_patch_not_found"})
                return
            json_response(self, HTTPStatus.OK, {"workflow_patch": patch})
            return
        if path.startswith("/submissions/"):
            submission_id = path.removeprefix("/submissions/").strip("/")
            submission = get_submission(submission_id)
            if not submission:
                json_response(self, HTTPStatus.NOT_FOUND, {"error": "submission_not_found"})
                return
            json_response(self, HTTPStatus.OK, {"submission": submission})
            return
        if path.startswith("/workflows/") and path.endswith("/versions/compare"):
            from urllib.parse import parse_qs
            workflow_id = path.removeprefix("/workflows/").removesuffix("/versions/compare").strip("/")
            query = parse_qs(parsed.query)
            try:
                comparison = compare_workflow_versions(
                    workflow_id,
                    {
                        "from_version_id": (query.get("from_version_id") or query.get("version_id") or [""])[0],
                        "to_version_id": (query.get("to_version_id") or [""])[0],
                    },
                )
            except ValueError as exc:
                json_response(self, HTTPStatus.BAD_REQUEST, {"error": "invalid_workflow_version_compare", "detail": str(exc)})
                return
            if not comparison:
                json_response(self, HTTPStatus.NOT_FOUND, {"error": "workflow_not_found"})
                return
            json_response(self, HTTPStatus.OK, {"comparison": comparison})
            return
        if path.startswith("/workflows/") and path.endswith("/versions"):
            workflow_id = path.removeprefix("/workflows/").removesuffix("/versions").strip("/")
            versions = list_workflow_versions(workflow_id)
            if versions is None:
                json_response(self, HTTPStatus.NOT_FOUND, {"error": "workflow_not_found"})
                return
            json_response(self, HTTPStatus.OK, {"workflow_id": workflow_id, "workflow_versions": versions})
            return

        if path.startswith("/workflows/") and path.endswith("/patches"):
            from urllib.parse import parse_qs
            workflow_id = path.removeprefix("/workflows/").removesuffix("/patches").strip("/")
            if not get_workflow(workflow_id):
                json_response(self, HTTPStatus.NOT_FOUND, {"error": "workflow_not_found"})
                return
            query = parse_qs(parsed.query)
            status = (query.get("status") or [None])[0]
            json_response(self, HTTPStatus.OK, {"workflow_patches": list_workflow_patches(workflow_id=workflow_id, status=status)})
            return
        if path.startswith("/workflows/") and path.endswith("/execution-reports"):
            from urllib.parse import parse_qs
            workflow_id = path.removeprefix("/workflows/").removesuffix("/execution-reports").strip("/")
            if not get_workflow(workflow_id):
                json_response(self, HTTPStatus.NOT_FOUND, {"error": "workflow_not_found"})
                return
            query = parse_qs(parsed.query)
            try:
                limit = int((query.get("limit") or ["50"])[0])
            except ValueError:
                json_response(self, HTTPStatus.BAD_REQUEST, {"error": "invalid_limit"})
                return
            json_response(self, HTTPStatus.OK, {"execution_reports": list_execution_reports(workflow_id, limit=limit)})
            return
        if path.startswith("/workflows/") and path.endswith("/trust-score"):
            workflow_id = path.removeprefix("/workflows/").removesuffix("/trust-score").strip("/")
            trust_score = get_trust_score(workflow_id)
            if not trust_score:
                json_response(self, HTTPStatus.NOT_FOUND, {"error": "workflow_not_found"})
                return
            json_response(self, HTTPStatus.OK, {"trust_score": trust_score})
            return
        if path.startswith("/cases/") and path.endswith("/workflows"):
            case_id = path.removeprefix("/cases/").removesuffix("/workflows").strip("/")
            workflows = get_workflows_for_case(case_id)
            json_response(self, HTTPStatus.OK, {"case_id": case_id, "workflows": [asdict(workflow) for workflow in workflows]})
            return
        if path.startswith("/workflows/"):
            workflow_id = path.removeprefix("/workflows/")
            workflow = get_workflow(workflow_id)
            if not workflow:
                json_response(self, HTTPStatus.NOT_FOUND, {"error": "workflow_not_found"})
                return
            json_response(self, HTTPStatus.OK, {"workflow": asdict(workflow)})
            return
        json_response(self, HTTPStatus.NOT_FOUND, {"error": "not_found"})

    def do_POST(self) -> None:
        parsed = urlparse(self.path)
        path = api_path(parsed.path.rstrip("/") or "/")
        try:
            payload = self.read_json()
        except ValueError as exc:
            json_response(self, HTTPStatus.BAD_REQUEST, {"error": "invalid_json", "detail": str(exc)})
            return

        if path == "/mcp":
            if not valid_mcp_protocol_header(self):
                return
            dispatcher = McpDispatcher(LocalAgentBrowserBackend(), authorize_scope=mcp_scope_authorizer(self))
            response = dispatcher.handle_message(payload)
            if response is None:
                send_bytes(self, HTTPStatus.ACCEPTED, b"", "application/json; charset=utf-8")
                return
            json_response(self, HTTPStatus.OK, response)
            return

        if path == "/guardian/check":
            if not require_scope(self, "guardian:run"):
                return
            target_path = payload.get("target_path")
            try:
                result = run_guardian_check(target_path=str(target_path) if target_path else None)
            except (OSError, ValueError) as exc:
                json_response(self, HTTPStatus.BAD_REQUEST, {"error": "guardian_check_failed", "detail": str(exc)})
                return
            json_response(self, HTTPStatus.CREATED, result)
            return

        if path.startswith("/guardian/incidents/") and path.endswith("/workflow-links"):
            if not require_scope(self, "guardian:run"):
                return
            incident_id = path.removeprefix("/guardian/incidents/").removesuffix("/workflow-links").strip("/")
            try:
                link = link_guardian_incident_workflow(
                    incident_id,
                    workflow_id=str(payload.get("workflow_id") or "").strip(),
                    execution_report_id=(
                        str(payload["execution_report_id"]).strip()
                        if payload.get("execution_report_id")
                        else None
                    ),
                    role=str(payload.get("role") or "remediation"),
                )
            except ValueError as exc:
                json_response(self, HTTPStatus.BAD_REQUEST, {"error": "invalid_guardian_workflow_link", "detail": str(exc)})
                return
            if not link:
                json_response(self, HTTPStatus.NOT_FOUND, {"error": "guardian_incident_not_found"})
                return
            json_response(self, HTTPStatus.CREATED, {"workflow_link": link})
            return

        if path == "/guardian/commonness-assessments":
            if not require_scope(self, "guardian:aggregate"):
                return
            try:
                result = create_shadow_guardian_analysis(payload)
            except (TypeError, ValueError) as exc:
                json_response(
                    self,
                    HTTPStatus.BAD_REQUEST,
                    {"error": "invalid_guardian_commonness_aggregate", "detail": str(exc)},
                )
                return
            json_response(
                self,
                HTTPStatus.OK if result["idempotent_replay"] else HTTPStatus.CREATED,
                result,
            )
            return

        if path == "/guardian/screening-outcomes":
            if not require_scope(self, "guardian:aggregate"):
                return
            try:
                result = create_guardian_screening_outcome(payload)
            except (TypeError, ValueError) as exc:
                json_response(
                    self,
                    HTTPStatus.BAD_REQUEST,
                    {"error": "invalid_guardian_screening_outcome", "detail": str(exc)},
                )
                return
            json_response(
                self,
                HTTPStatus.OK if result["idempotent_replay"] else HTTPStatus.CREATED,
                result,
            )
            return

        if path.startswith("/guardian/screening-recommendations/") and path.endswith("/envelope"):
            if not require_scope(self, "guardian:sign"):
                return
            recommendation_id = (
                path.removeprefix("/guardian/screening-recommendations/")
                .removesuffix("/envelope")
                .strip("/")
            )
            try:
                result = create_guardian_screening_envelope(
                    recommendation_id,
                    ttl_hours=int(payload.get("ttl_hours", 168)),
                )
            except (TypeError, ValueError) as exc:
                json_response(
                    self,
                    HTTPStatus.BAD_REQUEST,
                    {"error": "guardian_screening_envelope_not_created", "detail": str(exc)},
                )
                return
            json_response(
                self,
                HTTPStatus.OK if result["idempotent_replay"] else HTTPStatus.CREATED,
                result,
            )
            return

        if path.startswith("/guardian/screening-envelopes/") and path.endswith("/evaluate"):
            if not require_scope(self, "guardian:read"):
                return
            envelope_id = (
                path.removeprefix("/guardian/screening-envelopes/")
                .removesuffix("/evaluate")
                .strip("/")
            )
            record = get_guardian_screening_envelope(envelope_id)
            if not record:
                json_response(self, HTTPStatus.NOT_FOUND, {"error": "guardian_screening_envelope_not_found"})
                return
            local_context = payload.get("local_context")
            if not isinstance(local_context, dict):
                json_response(
                    self,
                    HTTPStatus.BAD_REQUEST,
                    {"error": "invalid_guardian_local_context", "detail": "local_context must be an object"},
                )
                return
            try:
                result = evaluate_guardian_shadow_eligibility(
                    record["envelope"],
                    local_context,
                    evaluated_at=(
                        str(payload["evaluated_at"]).strip()
                        if payload.get("evaluated_at")
                        else None
                    ),
                )
            except (TypeError, ValueError) as exc:
                json_response(
                    self,
                    HTTPStatus.BAD_REQUEST,
                    {"error": "invalid_guardian_local_context", "detail": str(exc)},
                )
                return
            json_response(self, HTTPStatus.OK, {"shadow_eligibility": result})
            return

        if path == "/api-keys":
            if not require_scope(self, "admin:write"):
                return
            scopes = payload.get("scopes") if isinstance(payload.get("scopes"), list) else payload.get("scope")
            if isinstance(scopes, str):
                scopes = [scopes]
            if not isinstance(scopes, list):
                json_response(self, HTTPStatus.BAD_REQUEST, {"error": "invalid_api_key", "detail": "scopes must be a list"})
                return
            try:
                api_key = create_api_key(
                    name=str(payload.get("name") or "agent-key"),
                    owner=str(payload.get("owner")) if payload.get("owner") is not None else None,
                    scopes=[str(scope) for scope in scopes],
                )
            except ValueError as exc:
                json_response(self, HTTPStatus.BAD_REQUEST, {"error": "invalid_api_key", "detail": str(exc)})
                return
            json_response(self, HTTPStatus.CREATED, {"api_key": api_key})
            return
        if path.startswith("/api-keys/") and path.endswith("/revoke"):
            if not require_scope(self, "admin:write"):
                return
            key_id = path.removeprefix("/api-keys/").removesuffix("/revoke").strip("/")
            if not key_id:
                json_response(self, HTTPStatus.BAD_REQUEST, {"error": "invalid_api_key", "detail": "key id is required"})
                return
            revoked = revoke_api_key(key_id)
            if not revoked:
                json_response(self, HTTPStatus.NOT_FOUND, {"error": "api_key_not_found", "id": key_id})
                return
            json_response(self, HTTPStatus.OK, {"revoked": True, "id": key_id})
            return
        if path == "/query":
            query = Query(
                text=str(payload.get("text", "")),
                environment=Environment.from_mapping(payload.get("environment")),
                limit=int(payload.get("limit", 5)),
            )
            matches = find_matches(query, load_cases())
            guidance = query_resolution_guidance(query, matches)
            json_response(
                self,
                HTTPStatus.OK,
                {
                    "matches": [
                        {
                            "score": match.score,
                            "matched_terms": match.matched_terms,
                            "ranking_signals": match.ranking_signals,
                            "case": asdict(match.case),
                            "workflow_ids": match.case.workflow_ids,
                        }
                        for match in matches
                    ],
                    "guidance": guidance,
                },
            )
            return

        if path == "/resolution-contributions/preview":
            if not require_scope(self, "draft:write"):
                return
            bundle = payload.get("bundle") if isinstance(payload.get("bundle"), dict) else payload
            preview = preview_resolution_contribution(bundle)
            json_response(self, HTTPStatus.OK, preview)
            return

        if path == "/resolution-contributions":
            if not require_scope(self, "contribution:write"):
                return
            bundle = payload.get("bundle") if isinstance(payload.get("bundle"), dict) else payload
            actor = None
            api_key = verify_api_key(api_key_from_headers(self)) if api_key_from_headers(self) else None
            if api_key:
                actor = api_key.owner or api_key.name
            try:
                contribution = create_resolution_contribution(bundle, actor=actor)
            except ValueError as exc:
                json_response(self, HTTPStatus.BAD_REQUEST, {"error": "invalid_resolution_contribution", "detail": str(exc)})
                return
            status = HTTPStatus.OK if contribution.get("duplicate") else HTTPStatus.CREATED
            json_response(self, status, {"resolution_contribution": contribution})
            return

        if path.startswith("/resolution-contributions/") and path.endswith("/review"):
            if not require_scope(self, "review:write"):
                return
            contribution_id = path.removeprefix("/resolution-contributions/").removesuffix("/review").strip("/")
            api_key = verify_api_key(api_key_from_headers(self)) if api_key_from_headers(self) else None
            review_payload = dict(payload)
            if api_key and not review_payload.get("reviewer"):
                review_payload["reviewer"] = api_key.owner or api_key.name
            try:
                reviewed = review_resolution_contribution(contribution_id, review_payload)
            except ValueError as exc:
                json_response(self, HTTPStatus.BAD_REQUEST, {"error": "invalid_resolution_review", "detail": str(exc)})
                return
            if not reviewed:
                json_response(self, HTTPStatus.NOT_FOUND, {"error": "resolution_contribution_not_found"})
                return
            json_response(self, HTTPStatus.OK, {"resolution_contribution": reviewed})
            return


        if path.startswith("/workflows/") and path.endswith("/rollback-requests"):
            if not require_scope(self, "review:write"):
                return
            workflow_id = path.removeprefix("/workflows/").removesuffix("/rollback-requests").strip("/")
            try:
                rollback_request = create_workflow_rollback_request(workflow_id, payload)
            except ValueError as exc:
                json_response(self, HTTPStatus.BAD_REQUEST, {"error": "invalid_workflow_rollback_request", "detail": str(exc)})
                return
            if not rollback_request:
                json_response(self, HTTPStatus.NOT_FOUND, {"error": "workflow_not_found"})
                return
            json_response(self, HTTPStatus.CREATED, {"rollback_request": rollback_request})
            return
        if path.startswith("/rollback-requests/") and path.endswith("/review"):
            if not require_scope(self, "review:write"):
                return
            request_id = path.removeprefix("/rollback-requests/").removesuffix("/review").strip("/")
            try:
                rollback_request = review_workflow_rollback_request(request_id, payload)
            except ValueError as exc:
                json_response(self, HTTPStatus.BAD_REQUEST, {"error": "invalid_workflow_rollback_request_review", "detail": str(exc)})
                return
            if not rollback_request:
                json_response(self, HTTPStatus.NOT_FOUND, {"error": "workflow_rollback_request_not_found"})
                return
            json_response(self, HTTPStatus.OK, {"rollback_request": rollback_request})
            return
        if path.startswith("/workflows/") and path.endswith("/rollback"):
            if not require_scope(self, "review:write"):
                return
            workflow_id = path.removeprefix("/workflows/").removesuffix("/rollback").strip("/")
            try:
                rollback = rollback_workflow_to_version(workflow_id, payload)
            except ValueError as exc:
                json_response(self, HTTPStatus.BAD_REQUEST, {"error": "invalid_workflow_rollback", "detail": str(exc)})
                return
            if not rollback:
                json_response(self, HTTPStatus.NOT_FOUND, {"error": "workflow_not_found"})
                return
            json_response(self, HTTPStatus.OK, {"rollback": rollback})
            return
        if path.startswith("/workflows/") and path.endswith("/patches"):
            if not require_scope(self, "patch:write"):
                return
            workflow_id = path.removeprefix("/workflows/").removesuffix("/patches").strip("/")
            patch = create_workflow_patch(workflow_id, payload)
            if not patch:
                json_response(self, HTTPStatus.NOT_FOUND, {"error": "workflow_not_found"})
                return
            json_response(self, HTTPStatus.CREATED, {"workflow_patch": patch, "review_report": patch["review_report"]})
            return

        if path.startswith("/workflows/") and path.endswith("/execution-reports"):
            if not require_scope(self, "report:write"):
                return
            workflow_id = path.removeprefix("/workflows/").removesuffix("/execution-reports").strip("/")
            try:
                report = create_execution_report(workflow_id, payload)
            except ValueError as exc:
                json_response(self, HTTPStatus.BAD_REQUEST, {"error": "invalid_execution_report", "detail": str(exc)})
                return
            if not report:
                json_response(self, HTTPStatus.NOT_FOUND, {"error": "workflow_not_found"})
                return
            json_response(self, HTTPStatus.CREATED, {"execution_report": report, "trust_score": report["trust_score"]})
            return

        if path.startswith("/workflows/") and path.endswith("/plan"):
            workflow_id = path.removeprefix("/workflows/").removesuffix("/plan").strip("/")
            workflow = get_workflow(workflow_id)
            if not workflow:
                json_response(self, HTTPStatus.NOT_FOUND, {"error": "workflow_not_found"})
                return
            plan = build_execution_plan(
                workflow,
                agent_capabilities=[str(item) for item in payload.get("agent_capabilities", [])],
                auto_run_max_risk=payload.get("auto_run_max_risk"),
            )
            json_response(self, HTTPStatus.OK, {"plan": asdict(plan)})
            return

        if path == "/patches/review-batch":
            if not require_scope(self, "review:write"):
                return
            try:
                batch = review_workflow_patches_batch(payload)
            except ValueError as exc:
                json_response(self, HTTPStatus.BAD_REQUEST, {"error": "invalid_workflow_patch_batch_review", "detail": str(exc)})
                return
            status = HTTPStatus.MULTI_STATUS if batch["failure_count"] else HTTPStatus.OK
            json_response(self, status, {"batch_review": batch})
            return
        if path.startswith("/patches/") and path.endswith("/review"):
            if not require_scope(self, "review:write"):
                return
            patch_id = path.removeprefix("/patches/").removesuffix("/review").strip("/")
            try:
                patch = review_workflow_patch(patch_id, payload)
            except ValueError as exc:
                json_response(self, HTTPStatus.BAD_REQUEST, {"error": "invalid_workflow_patch_review", "detail": str(exc)})
                return
            if not patch:
                json_response(self, HTTPStatus.NOT_FOUND, {"error": "workflow_patch_not_found"})
                return
            json_response(self, HTTPStatus.OK, {"workflow_patch": patch})
            return

        if path.startswith("/submissions/") and path.endswith("/review"):
            if not require_scope(self, "review:write"):
                return
            submission_id = path.removeprefix("/submissions/").removesuffix("/review").strip("/")
            try:
                submission = review_submission(submission_id, payload)
            except ValueError as exc:
                json_response(self, HTTPStatus.BAD_REQUEST, {"error": "invalid_review", "detail": str(exc)})
                return
            if not submission:
                json_response(self, HTTPStatus.NOT_FOUND, {"error": "submission_not_found"})
                return
            json_response(self, HTTPStatus.OK, {"submission": submission})
            return

        if path == "/submissions":
            if not require_scope(self, "submission:write"):
                return
            try:
                submission = create_submission(payload)
            except ValueError as exc:
                json_response(self, HTTPStatus.BAD_REQUEST, {"error": "invalid_submission", "detail": str(exc)})
                return
            json_response(self, HTTPStatus.CREATED, {"submission": submission})
            return

        if path == "/contributions/draft":
            if not require_scope(self, "draft:write"):
                return
            draft = build_contribution_draft(payload)
            path_out = save_contribution_draft(draft)
            json_response(self, HTTPStatus.CREATED, {"draft": asdict(draft), "local_path": str(path_out)})
            return

        json_response(self, HTTPStatus.NOT_FOUND, {"error": "not_found"})

    def read_json(self) -> dict[str, Any]:
        length = int(self.headers.get("Content-Length", "0"))
        if length > CONFIG.max_body_bytes:
            raise ValueError(f"request body too large; max={CONFIG.max_body_bytes} bytes")
        raw = self.rfile.read(length)
        if not raw:
            return {}
        return json.loads(raw.decode("utf-8"))

    def log_message(self, format: str, *args: Any) -> None:
        return


def run(host: str = "127.0.0.1", port: int = 8765) -> None:
    httpd = ThreadingHTTPServer((host, port), AgentBrokerageHandler)
    print(f"Agent Brokerage listening on http://{host}:{port}")
    httpd.serve_forever()


def main() -> None:
    parser = argparse.ArgumentParser(description="Run the Agent Brokerage prototype API and web UI.")
    parser.add_argument("--host", default="127.0.0.1")
    parser.add_argument("--port", default=8765, type=int)
    args = parser.parse_args()
    run(args.host, args.port)


if __name__ == "__main__":
    main()

















