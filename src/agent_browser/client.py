from __future__ import annotations

import json
from typing import Any
from urllib.error import HTTPError, URLError
from urllib.parse import urlencode
from urllib.request import Request, build_opener, ProxyHandler


class AgentBrowserError(RuntimeError):
    def __init__(self, message: str, *, status_code: int | None = None, payload: dict[str, Any] | None = None) -> None:
        super().__init__(message)
        self.status_code = status_code
        self.payload = payload or {}


class AgentBrowserClient:
    def __init__(self, base_url: str = "http://127.0.0.1:8765", *, api_key: str | None = None, timeout: float = 10.0, no_proxy: bool = False) -> None:
        self.base_url = self._normalize_base_url(base_url)
        self.api_key = api_key
        self.timeout = timeout
        self.opener = build_opener(ProxyHandler({})) if no_proxy else build_opener()

    @staticmethod
    def _normalize_base_url(base_url: str) -> str:
        normalized = base_url.rstrip("/")
        return normalized if normalized.endswith("/v1") else f"{normalized}/v1"

    def _request(self, method: str, path: str, *, payload: dict[str, Any] | None = None, query: dict[str, Any] | None = None) -> dict[str, Any]:
        clean_path = path if path.startswith("/") else f"/{path}"
        url = f"{self.base_url}{clean_path}"
        if query:
            filtered = {key: value for key, value in query.items() if value is not None}
            if filtered:
                url = f"{url}?{urlencode(filtered, doseq=True)}"
        headers = {
            "Accept": "application/json",
            "User-Agent": "agent-browser-python-sdk/0.1",
        }
        data = None
        if payload is not None:
            data = json.dumps(payload, ensure_ascii=False).encode("utf-8")
            headers["Content-Type"] = "application/json"
        if self.api_key:
            headers["Authorization"] = f"Bearer {self.api_key}"
        request = Request(url, data=data, headers=headers, method=method.upper())
        try:
            with self.opener.open(request, timeout=self.timeout) as response:
                body = response.read()
        except HTTPError as exc:
            error_payload = self._read_error_payload(exc)
            message = str(error_payload.get("detail") or error_payload.get("error") or exc.reason or f"HTTP {exc.code}")
            raise AgentBrowserError(message, status_code=exc.code, payload=error_payload) from exc
        except URLError as exc:
            raise AgentBrowserError(str(exc.reason), payload={"error": "connection_failed"}) from exc
        if not body:
            return {}
        try:
            return json.loads(body.decode("utf-8"))
        except json.JSONDecodeError as exc:
            raise AgentBrowserError("invalid_json_response") from exc

    @staticmethod
    def _read_error_payload(exc: HTTPError) -> dict[str, Any]:
        try:
            body = exc.read()
        finally:
            exc.close()
        if not body:
            return {"error": f"http_{exc.code}"}
        try:
            payload = json.loads(body.decode("utf-8"))
        except json.JSONDecodeError:
            return {"error": f"http_{exc.code}", "body": body.decode("utf-8", errors="replace")}
        return payload if isinstance(payload, dict) else {"error": f"http_{exc.code}", "payload": payload}

    def health(self) -> dict[str, Any]:
        return self._request("GET", "/health")

    def ready(self) -> dict[str, Any]:
        return self._request("GET", "/ready")

    def agent_manifest(self) -> dict[str, Any]:
        return self._request("GET", "/.well-known/agent-browser.json")

    def whoami(self) -> dict[str, Any]:
        return self._request("GET", "/auth/whoami")["api_key"]

    def create_api_key(self, name: str, scopes: list[str], *, owner: str | None = None) -> dict[str, Any]:
        return self._request("POST", "/api-keys", payload={"name": name, "owner": owner, "scopes": scopes})["api_key"]

    def list_api_keys(self, *, include_revoked: bool = False) -> list[dict[str, Any]]:
        return self._request("GET", "/api-keys", query={"include_revoked": str(include_revoked).lower()})["api_keys"]

    def revoke_api_key(self, key_id: str) -> dict[str, Any]:
        return self._request("POST", f"/api-keys/{key_id}/revoke", payload={})

    def list_cases(self) -> list[dict[str, Any]]:
        return self._request("GET", "/cases")["cases"]

    def query_cases(self, text: str, *, environment: dict[str, Any] | None = None, limit: int = 5) -> list[dict[str, Any]]:
        return self._request("POST", "/query", payload={"text": text, "environment": environment or {}, "limit": limit})["matches"]

    def query_guidance(self, text: str, *, environment: dict[str, Any] | None = None, limit: int = 5) -> dict[str, Any]:
        return self._request("POST", "/query", payload={"text": text, "environment": environment or {}, "limit": limit})

    def preview_resolution_contribution(self, bundle: dict[str, Any]) -> dict[str, Any]:
        return self._request("POST", "/resolution-contributions/preview", payload={"bundle": bundle})

    def get_contribution_protocol(self) -> dict[str, Any]:
        return self._request("GET", "/contribution-protocol")

    def get_resolution_template(self) -> dict[str, Any]:
        return self._request("GET", "/resolution-template")

    def get_resolution_schema(self, name: str = "resolution-bundle") -> dict[str, Any]:
        allowed = {
            "resolution-bundle",
            "resolution-proof",
            "guardian-commonness-aggregate",
            "guardian-commonness-assessment",
            "guardian-screening-recommendation",
            "guardian-screening-outcome-aggregate",
            "guardian-screening-envelope",
        }
        if name not in allowed:
            raise ValueError(f"name must be one of {', '.join(sorted(allowed))}")
        return self._request("GET", f"/schemas/{name}.schema.json")

    def submit_resolution_contribution(self, bundle: dict[str, Any]) -> dict[str, Any]:
        return self._request("POST", "/resolution-contributions", payload={"bundle": bundle})["resolution_contribution"]

    def list_resolution_contributions(
        self,
        *,
        status: str | None = None,
        contribution_type: str | None = None,
        limit: int = 100,
    ) -> list[dict[str, Any]]:
        return self._request(
            "GET",
            "/resolution-contributions",
            query={"status": status, "contribution_type": contribution_type, "limit": limit},
        )["resolution_contributions"]

    def get_resolution_contribution(self, contribution_id: str) -> dict[str, Any]:
        return self._request("GET", f"/resolution-contributions/{contribution_id}")["resolution_contribution"]

    def get_resolution_proof(self, contribution_id: str) -> dict[str, Any]:
        return self._request("GET", f"/resolution-proofs/{contribution_id}")["resolution_proof"]

    def review_resolution_contribution(self, contribution_id: str, review: dict[str, Any]) -> dict[str, Any]:
        return self._request("POST", f"/resolution-contributions/{contribution_id}/review", payload=review)["resolution_contribution"]

    def list_resolution_reviews(self, contribution_id: str) -> list[dict[str, Any]]:
        return self._request("GET", f"/resolution-contributions/{contribution_id}/reviews")["resolution_reviews"]

    def list_published_knowledge(self, *, limit: int = 100) -> list[dict[str, Any]]:
        return self._request("GET", "/published-knowledge", query={"limit": limit})["published_knowledge"]

    def list_workflows(self) -> list[dict[str, Any]]:
        return self._request("GET", "/workflows")["workflows"]

    def run_guardian_check(self, *, target_path: str | None = None) -> dict[str, Any]:
        payload = {"target_path": target_path} if target_path else {}
        return self._request("POST", "/guardian/check", payload=payload)

    def list_guardian_incidents(
        self,
        *,
        status: str | None = None,
        risk_class: str | None = None,
        limit: int = 100,
    ) -> list[dict[str, Any]]:
        return self._request(
            "GET",
            "/guardian/incidents",
            query={"status": status, "risk_class": risk_class, "limit": limit},
        )["guardian_incidents"]

    def get_guardian_incident(self, incident_id: str) -> dict[str, Any]:
        return self._request("GET", f"/guardian/incidents/{incident_id}")["guardian_incident"]

    def link_guardian_workflow(
        self,
        incident_id: str,
        *,
        workflow_id: str,
        execution_report_id: str | None = None,
        role: str = "remediation",
    ) -> dict[str, Any]:
        return self._request(
            "POST",
            f"/guardian/incidents/{incident_id}/workflow-links",
            payload={
                "workflow_id": workflow_id,
                "execution_report_id": execution_report_id,
                "role": role,
            },
        )["workflow_link"]

    def list_guardian_workflow_links(self, incident_id: str) -> list[dict[str, Any]]:
        return self._request(
            "GET",
            f"/guardian/incidents/{incident_id}/workflow-links",
        )["workflow_links"]

    def assess_guardian_commonness(self, payload: dict[str, Any]) -> dict[str, Any]:
        return self._request("POST", "/guardian/commonness-assessments", payload=payload)

    def list_guardian_commonness(
        self,
        *,
        problem_id: str | None = None,
        cohort_id: str | None = None,
        limit: int = 100,
    ) -> list[dict[str, Any]]:
        return self._request(
            "GET",
            "/guardian/commonness-assessments",
            query={"problem_id": problem_id, "cohort_id": cohort_id, "limit": limit},
        )["commonness_assessments"]

    def list_guardian_screening_recommendations(
        self,
        *,
        status: str = "shadow",
        limit: int = 100,
    ) -> list[dict[str, Any]]:
        return self._request(
            "GET",
            "/guardian/screening-recommendations",
            query={"status": status, "limit": limit},
        )["screening_recommendations"]

    def record_guardian_screening_outcome(self, payload: dict[str, Any]) -> dict[str, Any]:
        return self._request("POST", "/guardian/screening-outcomes", payload=payload)

    def list_guardian_screening_outcomes(
        self,
        *,
        recommendation_id: str | None = None,
        detector_id: str | None = None,
        limit: int = 100,
    ) -> list[dict[str, Any]]:
        return self._request(
            "GET",
            "/guardian/screening-outcomes",
            query={
                "recommendation_id": recommendation_id,
                "detector_id": detector_id,
                "limit": limit,
            },
        )["screening_outcomes"]

    def guardian_signing_status(self) -> dict[str, Any]:
        return self._request("GET", "/guardian/signing-status")["signing_status"]

    def create_guardian_screening_envelope(
        self,
        recommendation_id: str,
        *,
        ttl_hours: int = 168,
    ) -> dict[str, Any]:
        return self._request(
            "POST",
            f"/guardian/screening-recommendations/{recommendation_id}/envelope",
            payload={"ttl_hours": ttl_hours},
        )

    def list_guardian_screening_envelopes(
        self,
        *,
        recommendation_id: str | None = None,
        limit: int = 100,
    ) -> list[dict[str, Any]]:
        return self._request(
            "GET",
            "/guardian/screening-envelopes",
            query={"recommendation_id": recommendation_id, "limit": limit},
        )["screening_envelopes"]

    def get_guardian_screening_envelope(self, envelope_id: str) -> dict[str, Any]:
        return self._request(
            "GET",
            f"/guardian/screening-envelopes/{envelope_id}",
        )["screening_envelope"]

    def evaluate_guardian_shadow_eligibility(
        self,
        envelope_id: str,
        *,
        local_context: dict[str, Any],
        evaluated_at: str | None = None,
    ) -> dict[str, Any]:
        return self._request(
            "POST",
            f"/guardian/screening-envelopes/{envelope_id}/evaluate",
            payload={"local_context": local_context, "evaluated_at": evaluated_at},
        )["shadow_eligibility"]

    def guardian_calibration_report(
        self,
        *,
        problem_id: str | None = None,
        cohort_id: str | None = None,
    ) -> dict[str, Any]:
        return self._request(
            "GET",
            "/guardian/calibration-report",
            query={"problem_id": problem_id, "cohort_id": cohort_id},
        )["calibration_report"]

    def list_guardian_workflow_recurrence(
        self,
        *,
        workflow_id: str | None = None,
    ) -> list[dict[str, Any]]:
        return self._request(
            "GET",
            "/guardian/workflow-version-recurrence",
            query={"workflow_id": workflow_id},
        )["workflow_version_recurrence"]

    def get_workflow(self, workflow_id: str) -> dict[str, Any]:
        return self._request("GET", f"/workflows/{workflow_id}")["workflow"]

    def plan_workflow(self, workflow_id: str, *, agent_capabilities: list[str] | None = None, auto_run_max_risk: str | None = None) -> dict[str, Any]:
        payload = {"agent_capabilities": agent_capabilities or [], "auto_run_max_risk": auto_run_max_risk}
        return self._request("POST", f"/workflows/{workflow_id}/plan", payload=payload)["plan"]

    def list_workflow_versions(self, workflow_id: str) -> list[dict[str, Any]]:
        return self._request("GET", f"/workflows/{workflow_id}/versions")["workflow_versions"]

    def compare_workflow_versions(self, workflow_id: str, from_version_id: str, *, to_version_id: str | None = None) -> dict[str, Any]:
        return self._request(
            "GET",
            f"/workflows/{workflow_id}/versions/compare",
            query={"from_version_id": from_version_id, "to_version_id": to_version_id},
        )["comparison"]

    def list_execution_reports(self, workflow_id: str, *, limit: int = 50) -> list[dict[str, Any]]:
        return self._request("GET", f"/workflows/{workflow_id}/execution-reports", query={"limit": limit})["execution_reports"]

    def report_execution(self, workflow_id: str, report: dict[str, Any]) -> dict[str, Any]:
        return self._request("POST", f"/workflows/{workflow_id}/execution-reports", payload=report)

    def get_trust_score(self, workflow_id: str) -> dict[str, Any]:
        return self._request("GET", f"/workflows/{workflow_id}/trust-score")["trust_score"]

    def list_workflow_patches(self, *, workflow_id: str | None = None, status: str | None = None) -> list[dict[str, Any]]:
        path = f"/workflows/{workflow_id}/patches" if workflow_id else "/patches"
        return self._request("GET", path, query={"status": status})["workflow_patches"]

    def get_workflow_patch(self, patch_id: str) -> dict[str, Any]:
        return self._request("GET", f"/patches/{patch_id}")["workflow_patch"]

    def submit_workflow_patch(self, workflow_id: str, patch: dict[str, Any], *, evidence: list[str] | None = None, submitter: str | None = None) -> dict[str, Any]:
        payload: dict[str, Any] = {"patch": patch, "evidence": evidence or []}
        if submitter:
            payload["submitter"] = submitter
        return self._request("POST", f"/workflows/{workflow_id}/patches", payload=payload)

    def create_contribution_draft(self, draft: dict[str, Any]) -> dict[str, Any]:
        return self._request("POST", "/contributions/draft", payload=draft)

    def submit_workflow_candidate(self, submission: dict[str, Any]) -> dict[str, Any]:
        return self._request("POST", "/submissions", payload=submission)["submission"]

    def list_submissions(self, *, status: str | None = None) -> list[dict[str, Any]]:
        return self._request("GET", "/submissions", query={"status": status})["submissions"]

    def get_submission(self, submission_id: str) -> dict[str, Any]:
        return self._request("GET", f"/submissions/{submission_id}")["submission"]

    def review_submission(self, submission_id: str, review: dict[str, Any]) -> dict[str, Any]:
        return self._request("POST", f"/submissions/{submission_id}/review", payload=review)["submission"]

    def list_audit_logs(self, *, target_type: str | None = None, target_id: str | None = None, limit: int = 50) -> list[dict[str, Any]]:
        return self._request("GET", "/audit-logs", query={"target_type": target_type, "target_id": target_id, "limit": limit})["audit_logs"]

    def create_rollback_request(self, workflow_id: str, request_payload: dict[str, Any]) -> dict[str, Any]:
        return self._request("POST", f"/workflows/{workflow_id}/rollback-requests", payload=request_payload)["rollback_request"]

    def list_rollback_requests(self, *, workflow_id: str | None = None, status: str | None = None) -> list[dict[str, Any]]:
        return self._request("GET", "/rollback-requests", query={"workflow_id": workflow_id, "status": status})["rollback_requests"]

    def get_rollback_request(self, request_id: str) -> dict[str, Any]:
        return self._request("GET", f"/rollback-requests/{request_id}")["rollback_request"]

    def review_rollback_request(self, request_id: str, review: dict[str, Any]) -> dict[str, Any]:
        return self._request("POST", f"/rollback-requests/{request_id}/review", payload=review)["rollback_request"]
