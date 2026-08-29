from __future__ import annotations

import argparse
import json
import os
import sys
import urllib.error
import urllib.parse
import urllib.request
from dataclasses import asdict
from typing import Any, Callable

from . import __version__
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
    find_matches,
    get_resolution_proof,
    get_resolution_schema,
    get_resolution_template,
    get_trust_score,
    get_workflow,
    get_workflow_patch,
    list_execution_reports,
    list_resolution_contributions,
    list_published_knowledge,
    list_resolution_reviews,
    list_workflow_patches,
    list_workflow_versions,
    load_cases,
    load_workflows,
    preview_resolution_contribution,
    query_resolution_guidance,
    review_resolution_contribution,
    save_contribution_draft,
)


PROTOCOL_VERSION = "2025-06-18"
SUPPORTED_PROTOCOL_VERSIONS = {PROTOCOL_VERSION, "2025-03-26"}
SERVER_NAME = "agent-browser"
SERVER_TITLE = "Agent Browser / Agent Brokerage"

JSONRPC_PARSE_ERROR = -32700
JSONRPC_INVALID_REQUEST = -32600
JSONRPC_METHOD_NOT_FOUND = -32601
JSONRPC_INVALID_PARAMS = -32602
JSONRPC_INTERNAL_ERROR = -32603

AuthorizeScope = Callable[[str], dict[str, Any] | None]


class ToolError(Exception):
    def __init__(self, message: str, data: dict[str, Any] | None = None) -> None:
        super().__init__(message)
        self.message = message
        self.data = data or {}


def environment_schema() -> dict[str, Any]:
    return {
        "type": "object",
        "description": "Execution environment summary.",
        "properties": {
            "os": {"type": "string", "description": "Operating system, for example Windows or Linux."},
            "os_version": {"type": "string"},
            "architecture": {"type": "string"},
            "shell": {"type": "string", "description": "Shell name, for example PowerShell or bash."},
            "tool": {"type": "string", "description": "Calling agent or tool, for example Codex."},
            "tool_version": {"type": "string"},
            "runtime": {"type": "string"},
            "tags": {"type": "array", "items": {"type": "string"}, "description": "Environment tags."},
            "attributes": {"type": "object"},
        },
        "additionalProperties": True,
    }


def resolution_bundle_input_schema() -> dict[str, Any]:
    schema = get_resolution_schema("resolution-bundle") or {"type": "object"}
    proof_schema = get_resolution_schema("resolution-proof") or {"type": "object"}
    schema = json.loads(json.dumps(schema))
    schema.pop("$schema", None)
    schema.pop("$id", None)
    schema.setdefault("properties", {})["proof"] = proof_schema
    return schema


TOOL_DEFINITIONS: list[dict[str, Any]] = [
    {
        "name": "query_cases",
        "title": "Query Problem Cases",
        "description": "Find known problem cases and related workflow ids from error text and environment.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "text": {"type": "string", "description": "Observed error, log snippet, or problem description."},
                "environment": environment_schema(),
                "limit": {"type": "integer", "minimum": 1, "maximum": 20, "default": 5},
            },
            "required": ["text"],
            "additionalProperties": False,
        },
        "annotations": {"readOnlyHint": True, "destructiveHint": False, "openWorldHint": False},
    },
    {
        "name": "list_workflows",
        "title": "List Workflows",
        "description": "List available workflow graphs for agent planning.",
        "inputSchema": {"type": "object", "properties": {}, "additionalProperties": False},
        "annotations": {"readOnlyHint": True, "destructiveHint": False, "openWorldHint": False},
    },
    {
        "name": "run_guardian_check",
        "title": "Run Local Guardian Check",
        "description": "Collect one read-only local device observation, fan it out across all risk rules, and persist resulting incidents.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "target_path": {
                    "type": "string",
                    "description": "Optional local path whose backing volume should be observed.",
                }
            },
            "additionalProperties": False,
        },
        "annotations": {"readOnlyHint": False, "destructiveHint": False, "openWorldHint": False},
        "x-agent-browser-required-scope": "guardian:run",
    },
    {
        "name": "list_guardian_incidents",
        "title": "List Guardian Incidents",
        "description": "List detected device risks using the hard priority order irreversible, common high-risk, then common.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "status": {"type": "string"},
                "risk_class": {
                    "type": "string",
                    "enum": ["irreversible", "common_high_risk", "recurring", "common"],
                },
                "limit": {"type": "integer", "minimum": 1, "maximum": 500, "default": 100},
            },
            "additionalProperties": False,
        },
        "annotations": {"readOnlyHint": True, "destructiveHint": False, "openWorldHint": False},
        "x-agent-browser-required-scope": "guardian:read",
    },
    {
        "name": "get_guardian_incident",
        "title": "Get Guardian Incident",
        "description": "Read one Guardian incident, evidence snapshot, and matched workflow ids.",
        "inputSchema": {
            "type": "object",
            "properties": {"incident_id": {"type": "string"}},
            "required": ["incident_id"],
            "additionalProperties": False,
        },
        "annotations": {"readOnlyHint": True, "destructiveHint": False, "openWorldHint": False},
        "x-agent-browser-required-scope": "guardian:read",
    },
    {
        "name": "assess_guardian_commonness",
        "title": "Assess Guardian Commonness in Shadow Mode",
        "description": "Persist an idempotent shadow commonness assessment and screening recommendation from count-only cohort aggregates. Raw identity lists are rejected.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "aggregate": {
                    "type": "object",
                    "description": "guardian.commonness-aggregate.v1 count-only payload.",
                },
                "detector": {
                    "type": "object",
                    "properties": {
                        "id": {"type": "string"},
                        "version": {"type": "string"},
                        "read_only": {"type": "boolean"},
                        "estimated_cost": {"enum": ["low", "medium", "high"]},
                        "cooldown_hours": {"type": "integer", "minimum": 1},
                        "expires_at": {"type": "string"},
                    },
                    "required": ["id", "version", "read_only"],
                    "additionalProperties": False,
                },
                "policy": {"type": "object"},
            },
            "required": ["aggregate", "detector"],
            "additionalProperties": False,
        },
        "annotations": {"readOnlyHint": False, "destructiveHint": False, "openWorldHint": False},
        "x-agent-browser-required-scope": "guardian:aggregate",
    },
    {
        "name": "list_guardian_commonness",
        "title": "List Guardian Commonness Assessments",
        "description": "List persisted count-only commonness assessments.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "problem_id": {"type": "string"},
                "cohort_id": {"type": "string"},
                "limit": {"type": "integer", "minimum": 1, "maximum": 500, "default": 100},
            },
            "additionalProperties": False,
        },
        "annotations": {"readOnlyHint": True, "destructiveHint": False, "openWorldHint": False},
        "x-agent-browser-required-scope": "guardian:read",
    },
    {
        "name": "list_guardian_screening",
        "title": "List Guardian Screening Recommendations",
        "description": "List shadow screening recommendations in irreversible, common high-risk, recurring, then common order.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "status": {"type": "string", "default": "shadow"},
                "limit": {"type": "integer", "minimum": 1, "maximum": 500, "default": 100},
            },
            "additionalProperties": False,
        },
        "annotations": {"readOnlyHint": True, "destructiveHint": False, "openWorldHint": False},
        "x-agent-browser-required-scope": "guardian:read",
    },
    {
        "name": "record_guardian_screening_outcome",
        "title": "Record Guardian Screening Outcome Aggregate",
        "description": "Store one immutable count-only confusion-matrix evaluation batch for shadow calibration. Raw identity lists are rejected.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "schema_version": {"const": "guardian.screening-outcome-aggregate.v1"},
                "evaluation_id": {"type": "string"},
                "recommendation_id": {"type": "string"},
                "cohort_id": {"type": "string"},
                "window": {"type": "object"},
                "evidence_source": {"type": "object"},
                "counts": {"type": "object"},
            },
            "required": [
                "schema_version",
                "evaluation_id",
                "recommendation_id",
                "cohort_id",
                "window",
                "evidence_source",
                "counts",
            ],
            "additionalProperties": False,
        },
        "annotations": {"readOnlyHint": False, "destructiveHint": False, "openWorldHint": False},
        "x-agent-browser-required-scope": "guardian:aggregate",
    },
    {
        "name": "list_guardian_screening_outcomes",
        "title": "List Guardian Screening Outcome Aggregates",
        "description": "List privacy-safe count-only screening evaluation batches.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "recommendation_id": {"type": "string"},
                "detector_id": {"type": "string"},
                "limit": {"type": "integer", "minimum": 1, "maximum": 500, "default": 100},
            },
            "additionalProperties": False,
        },
        "annotations": {"readOnlyHint": True, "destructiveHint": False, "openWorldHint": False},
        "x-agent-browser-required-scope": "guardian:read",
    },
    {
        "name": "get_guardian_signing_status",
        "title": "Get Guardian Signing Status",
        "description": "Report whether the shadow-envelope signer is configured, without exposing key material.",
        "inputSchema": {"type": "object", "properties": {}, "additionalProperties": False},
        "annotations": {"readOnlyHint": True, "destructiveHint": False, "openWorldHint": False},
        "x-agent-browser-required-scope": "guardian:read",
    },
    {
        "name": "create_guardian_screening_envelope",
        "title": "Create Signed Guardian Shadow Envelope",
        "description": "Sign a calibration-qualified read-only recommendation. The envelope explicitly grants no dispatch, automatic execution, or system change.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "recommendation_id": {"type": "string"},
                "ttl_hours": {"type": "integer", "minimum": 1, "maximum": 168, "default": 168},
            },
            "required": ["recommendation_id"],
            "additionalProperties": False,
        },
        "annotations": {"readOnlyHint": False, "destructiveHint": False, "openWorldHint": False},
        "x-agent-browser-required-scope": "guardian:sign",
    },
    {
        "name": "list_guardian_screening_envelopes",
        "title": "List Guardian Shadow Envelopes",
        "description": "List signed shadow envelopes and their expiry and authorization metadata.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "recommendation_id": {"type": "string"},
                "limit": {"type": "integer", "minimum": 1, "maximum": 500, "default": 100},
            },
            "additionalProperties": False,
        },
        "annotations": {"readOnlyHint": True, "destructiveHint": False, "openWorldHint": False},
        "x-agent-browser-required-scope": "guardian:read",
    },
    {
        "name": "get_guardian_screening_envelope",
        "title": "Get Guardian Shadow Envelope",
        "description": "Read one signed shadow screening envelope.",
        "inputSchema": {
            "type": "object",
            "properties": {"envelope_id": {"type": "string"}},
            "required": ["envelope_id"],
            "additionalProperties": False,
        },
        "annotations": {"readOnlyHint": True, "destructiveHint": False, "openWorldHint": False},
        "x-agent-browser-required-scope": "guardian:read",
    },
    {
        "name": "evaluate_guardian_shadow_eligibility",
        "title": "Evaluate Local Guardian Shadow Eligibility",
        "description": "Verify signature, expiry, local applicability, cooldown, and nonce state. This does not run the detector or persist local context.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "envelope_id": {"type": "string"},
                "local_context": {"type": "object"},
                "evaluated_at": {"type": "string"},
            },
            "required": ["envelope_id", "local_context"],
            "additionalProperties": False,
        },
        "annotations": {"readOnlyHint": True, "destructiveHint": False, "openWorldHint": False},
        "x-agent-browser-required-scope": "guardian:read",
    },
    {
        "name": "link_guardian_workflow",
        "title": "Link Guardian Incident to Workflow Version",
        "description": "Attach an investigation or remediation to the exact workflow version frozen in an execution report. This does not execute or activate anything.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "incident_id": {"type": "string"},
                "workflow_id": {"type": "string"},
                "execution_report_id": {"type": "string"},
                "role": {"enum": ["investigation", "remediation"], "default": "remediation"},
            },
            "required": ["incident_id", "workflow_id"],
            "additionalProperties": False,
        },
        "annotations": {"readOnlyHint": False, "destructiveHint": False, "openWorldHint": False},
        "x-agent-browser-required-scope": "guardian:run",
    },
    {
        "name": "list_guardian_workflow_links",
        "title": "List Guardian Workflow Links",
        "description": "List version-frozen workflow links for one Guardian incident.",
        "inputSchema": {
            "type": "object",
            "properties": {"incident_id": {"type": "string"}},
            "required": ["incident_id"],
            "additionalProperties": False,
        },
        "annotations": {"readOnlyHint": True, "destructiveHint": False, "openWorldHint": False},
        "x-agent-browser-required-scope": "guardian:read",
    },
    {
        "name": "get_guardian_calibration_report",
        "title": "Get Guardian Shadow Calibration Report",
        "description": "Summarize prevalence precision, evidence gaps, shadow recommendations, capability gaps, and version-level recurrence.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "problem_id": {"type": "string"},
                "cohort_id": {"type": "string"},
            },
            "additionalProperties": False,
        },
        "annotations": {"readOnlyHint": True, "destructiveHint": False, "openWorldHint": False},
        "x-agent-browser-required-scope": "guardian:read",
    },
    {
        "name": "list_guardian_workflow_recurrence",
        "title": "List Guardian Workflow Version Recurrence",
        "description": "List recurrence statistics backed only by verified resolved incident links.",
        "inputSchema": {
            "type": "object",
            "properties": {"workflow_id": {"type": "string"}},
            "additionalProperties": False,
        },
        "annotations": {"readOnlyHint": True, "destructiveHint": False, "openWorldHint": False},
        "x-agent-browser-required-scope": "guardian:read",
    },
    {
        "name": "get_workflow",
        "title": "Get Workflow",
        "description": "Read one executable workflow graph by id.",
        "inputSchema": {
            "type": "object",
            "properties": {"workflow_id": {"type": "string", "description": "Workflow id."}},
            "required": ["workflow_id"],
            "additionalProperties": False,
        },
        "annotations": {"readOnlyHint": True, "destructiveHint": False, "openWorldHint": False},
    },
    {
        "name": "plan_workflow",
        "title": "Plan Workflow",
        "description": "Classify workflow nodes into auto-runnable, confirmation-required, and blocked groups.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "workflow_id": {"type": "string", "description": "Workflow id."},
                "agent_capabilities": {
                    "type": "array",
                    "items": {"type": "string"},
                    "description": "Capabilities declared by the calling agent.",
                },
                "auto_run_max_risk": {
                    "type": "string",
                    "description": "Highest risk level the agent may run without confirmation.",
                },
            },
            "required": ["workflow_id"],
            "additionalProperties": False,
        },
        "annotations": {"readOnlyHint": True, "destructiveHint": False, "openWorldHint": False},
    },
    {
        "name": "get_trust_score",
        "title": "Get Trust Score",
        "description": "Read success/failure counts, environment coverage, and trust level for a workflow.",
        "inputSchema": {
            "type": "object",
            "properties": {"workflow_id": {"type": "string", "description": "Workflow id."}},
            "required": ["workflow_id"],
            "additionalProperties": False,
        },
        "annotations": {"readOnlyHint": True, "destructiveHint": False, "openWorldHint": False},
    },
    {
        "name": "get_agent_manifest",
        "title": "Get Agent Manifest",
        "description": "Read Agent Browser discovery metadata, capabilities, endpoints, and auth mode.",
        "inputSchema": {
            "type": "object",
            "properties": {"base_url": {"type": "string", "description": "Optional public base URL for local manifest rendering."}},
            "additionalProperties": False,
        },
        "annotations": {"readOnlyHint": True, "destructiveHint": False, "openWorldHint": False},
    },
    {
        "name": "list_workflow_versions",
        "title": "List Workflow Versions",
        "description": "List canonical version history for a workflow.",
        "inputSchema": {
            "type": "object",
            "properties": {"workflow_id": {"type": "string", "description": "Workflow id."}},
            "required": ["workflow_id"],
            "additionalProperties": False,
        },
        "annotations": {"readOnlyHint": True, "destructiveHint": False, "openWorldHint": False},
    },
    {
        "name": "compare_workflow_versions",
        "title": "Compare Workflow Versions",
        "description": "Compare a workflow version with current canonical workflow or another version.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "workflow_id": {"type": "string", "description": "Workflow id."},
                "from_version_id": {"type": "string", "description": "Source workflow version id."},
                "to_version_id": {"type": "string", "description": "Optional target workflow version id. Omit to compare against current."},
            },
            "required": ["workflow_id", "from_version_id"],
            "additionalProperties": False,
        },
        "annotations": {"readOnlyHint": True, "destructiveHint": False, "openWorldHint": False},
    },
    {
        "name": "list_execution_reports",
        "title": "List Execution Reports",
        "description": "List recent execution reports for a workflow.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "workflow_id": {"type": "string", "description": "Workflow id."},
                "limit": {"type": "integer", "minimum": 1, "maximum": 500, "default": 50},
            },
            "required": ["workflow_id"],
            "additionalProperties": False,
        },
        "annotations": {"readOnlyHint": True, "destructiveHint": False, "openWorldHint": False},
    },
    {
        "name": "list_workflow_patches",
        "title": "List Workflow Patches",
        "description": "List workflow patch candidates, optionally filtered by workflow id or status.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "workflow_id": {"type": "string", "description": "Optional workflow id filter."},
                "status": {"type": "string", "description": "Optional patch status filter."},
            },
            "additionalProperties": False,
        },
        "annotations": {"readOnlyHint": True, "destructiveHint": False, "openWorldHint": False},
    },
    {
        "name": "get_workflow_patch",
        "title": "Get Workflow Patch",
        "description": "Read one workflow patch candidate and its review report.",
        "inputSchema": {
            "type": "object",
            "properties": {"patch_id": {"type": "string", "description": "Workflow patch id."}},
            "required": ["patch_id"],
            "additionalProperties": False,
        },
        "annotations": {"readOnlyHint": True, "destructiveHint": False, "openWorldHint": False},
    },
    {
        "name": "submit_workflow_candidate",
        "title": "Submit Workflow Candidate",
        "description": "Submit a complete candidate workflow for validation and human review.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "title": {"type": "string", "description": "Submission title."},
                "submitter": {"type": "string", "description": "Agent, user, or maintainer id."},
                "workflow": {"type": "object", "description": "Candidate workflow graph payload."},
                "workflow_graph": {"type": "object", "description": "Alias for workflow."},
                "problem_case": {"type": "object", "description": "Optional problem case draft."},
                "environment": environment_schema(),
                "evidence": {"type": "array", "items": {"type": "string"}, "description": "Redacted evidence snippets."},
            },
            "required": ["workflow"],
            "additionalProperties": False,
        },
        "annotations": {"readOnlyHint": False, "destructiveHint": False, "openWorldHint": False},
        "x-agent-browser-required-scope": "submission:write",
    },
    {
        "name": "create_contribution_draft",
        "title": "Create Contribution Draft",
        "description": "Create a redacted local contribution draft from observed error, evidence, steps, and verification notes.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "title": {"type": "string", "description": "Draft title."},
                "environment": environment_schema(),
                "observed_error": {"type": "string", "description": "Observed error or log snippet."},
                "evidence": {"type": "array", "items": {"type": "string"}, "description": "Evidence snippets to redact."},
                "steps": {"type": "array", "items": {"type": "string"}, "description": "Resolution steps."},
                "verification": {"type": "array", "items": {"type": "string"}, "description": "Verification notes."},
                "risk": {"type": "string", "description": "Risk level."},
            },
            "required": ["title", "observed_error"],
            "additionalProperties": False,
        },
        "annotations": {"readOnlyHint": False, "destructiveHint": False, "openWorldHint": False},
        "x-agent-browser-required-scope": "draft:write",
    },    {
        "name": "report_execution",
        "title": "Report Execution",
        "description": "Submit a real workflow execution result and refresh the workflow trust score.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "workflow_id": {"type": "string", "description": "Workflow id."},
                "status": {
                    "type": "string",
                    "enum": ["success", "failure", "partial", "blocked", "resolved", "failed"],
                    "description": "Execution status.",
                },
                "reporter": {"type": "string", "description": "Agent, user, or maintainer id."},
                "environment": environment_schema(),
                "steps": {"type": "array", "items": {}, "description": "Per-node execution step results."},
                "evidence": {"type": "array", "items": {"type": "string"}, "description": "Redacted evidence snippets."},
                "failure_reason": {"type": "string", "description": "Optional supplied failure reason for failed, partial, or blocked runs."},
                "token_usage": {"type": "object", "description": "Token metrics used for token saved estimation."},
                "token_saved_estimate": {"type": "integer", "minimum": 0},
            },
            "required": ["workflow_id", "status"],
            "additionalProperties": False,
        },
        "annotations": {"readOnlyHint": False, "destructiveHint": False, "openWorldHint": False},
        "x-agent-browser-required-scope": "report:write",
    },
    {
        "name": "submit_workflow_patch",
        "title": "Submit Workflow Patch",
        "description": "Submit a structured workflow patch for validation and human review.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "workflow_id": {"type": "string", "description": "Base workflow id."},
                "title": {"type": "string", "description": "Patch title."},
                "submitter": {"type": "string", "description": "Agent, user, or maintainer id."},
                "patch": {"type": "object", "description": "Workflow patch payload."},
                "evidence": {"type": "array", "items": {"type": "string"}, "description": "Redacted verification evidence."},
            },
            "required": ["workflow_id", "patch"],
            "additionalProperties": False,
        },
        "annotations": {"readOnlyHint": False, "destructiveHint": False, "openWorldHint": False},
        "x-agent-browser-required-scope": "patch:write",
    },
    {
        "name": "get_contribution_protocol",
        "title": "Get Resolution Contribution Protocol",
        "description": "Read the complete machine-readable Resolution Bundle workflow, route profiles, consent rule, trust semantics, and resource URLs.",
        "inputSchema": {"type": "object", "properties": {}, "additionalProperties": False},
        "annotations": {"readOnlyHint": True, "destructiveHint": False, "openWorldHint": False},
    },
    {
        "name": "get_resolution_template",
        "title": "Get Resolution Bundle Template",
        "description": "Return a directly fillable Resolution Bundle 1.0 template.",
        "inputSchema": {"type": "object", "properties": {}, "additionalProperties": False},
        "annotations": {"readOnlyHint": True, "destructiveHint": False, "openWorldHint": False},
    },
    {
        "name": "preview_resolution_contribution",
        "title": "Preview Resolution Contribution",
        "description": "Validate a proof-linked Resolution Bundle, select its route, scan privacy, and return the exact confirmation digest without uploading.",
        "inputSchema": {
            "type": "object",
            "properties": {"bundle": resolution_bundle_input_schema()},
            "required": ["bundle"],
            "additionalProperties": False,
        },
        "annotations": {"readOnlyHint": True, "destructiveHint": False, "openWorldHint": False},
        "x-agent-browser-required-scope": "draft:write",
    },
    {
        "name": "submit_resolution_contribution",
        "title": "Submit Resolution Contribution",
        "description": "Submit a user-confirmed Resolution Bundle and route it to an execution report, workflow patch, new-workflow review, or diagnostic insight.",
        "inputSchema": {
            "type": "object",
            "properties": {"bundle": resolution_bundle_input_schema()},
            "required": ["bundle"],
            "additionalProperties": False,
        },
        "annotations": {"readOnlyHint": False, "destructiveHint": False, "openWorldHint": False},
        "x-agent-browser-required-scope": "contribution:write",
    },
    {
        "name": "list_resolution_contributions",
        "title": "List Resolution Contributions",
        "description": "List stored Resolution Bundles and their routed objects.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "status": {"type": "string"},
                "contribution_type": {"type": "string"},
                "limit": {"type": "integer", "minimum": 1, "maximum": 500, "default": 100}
            },
            "additionalProperties": False,
        },
        "annotations": {"readOnlyHint": True, "destructiveHint": False, "openWorldHint": False},
    },
    {
        "name": "get_resolution_proof",
        "title": "Get Resolution Proof",
        "description": "Read a claim, before/intervention/after chain, verification runs, limitations, provenance, and evidence index.",
        "inputSchema": {
            "type": "object",
            "properties": {"resolution_id": {"type": "string"}},
            "required": ["resolution_id"],
            "additionalProperties": False,
        },
        "annotations": {"readOnlyHint": True, "destructiveHint": False, "openWorldHint": False},
    },
    {
        "name": "list_published_knowledge",
        "title": "List Published Knowledge",
        "description": "List public, reviewed knowledge projections that are eligible for retrieval.",
        "inputSchema": {
            "type": "object",
            "properties": {"limit": {"type": "integer", "minimum": 1, "maximum": 500, "default": 100}},
            "additionalProperties": False,
        },
        "annotations": {"readOnlyHint": True, "destructiveHint": False, "openWorldHint": False},
    },
    {
        "name": "review_resolution_contribution",
        "title": "Review Resolution Contribution",
        "description": "Approve, request changes, reject, deprecate, or retract an immutable Resolution intake.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "resolution_id": {"type": "string"},
                "action": {"type": "string", "enum": ["approve_local", "approve_private", "approve_team", "approve_public", "request_changes", "reject", "deprecate", "retract"]},
                "reviewer": {"type": "string"},
                "notes": {"type": "string"},
            },
            "required": ["resolution_id", "action"],
            "additionalProperties": False,
        },
        "annotations": {"readOnlyHint": False, "destructiveHint": False, "openWorldHint": False},
        "x-agent-browser-required-scope": "review:write",
    },
]


def required_string(arguments: dict[str, Any], key: str) -> str:
    value = arguments.get(key)
    if not isinstance(value, str) or not value.strip():
        raise ToolError(f"{key} is required")
    return value.strip()


def optional_string(arguments: dict[str, Any], key: str) -> str | None:
    value = arguments.get(key)
    if value is None:
        return None
    return str(value)


def optional_list(arguments: dict[str, Any], key: str) -> list[Any]:
    value = arguments.get(key)
    return value if isinstance(value, list) else []


def optional_dict(arguments: dict[str, Any], key: str) -> dict[str, Any]:
    value = arguments.get(key)
    return value if isinstance(value, dict) else {}


def required_dict(arguments: dict[str, Any], key: str) -> dict[str, Any]:
    value = arguments.get(key)
    if not isinstance(value, dict):
        raise ToolError(f"{key} must be an object")
    return value


class LocalAgentBrowserBackend:
    def query_cases(self, arguments: dict[str, Any]) -> dict[str, Any]:
        limit = int(arguments.get("limit", 5))
        query = Query(
            text=required_string(arguments, "text"),
            environment=Environment.from_mapping(optional_dict(arguments, "environment")),
            limit=max(1, min(limit, 20)),
        )
        matches = find_matches(query, load_cases())
        return {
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
            "guidance": query_resolution_guidance(query, matches),
        }

    def list_workflows(self, _: dict[str, Any]) -> dict[str, Any]:
        return {"workflows": [asdict(workflow) for workflow in load_workflows()]}

    def run_guardian_check(self, arguments: dict[str, Any]) -> dict[str, Any]:
        return run_guardian_check(target_path=optional_string(arguments, "target_path"))

    def list_guardian_incidents(self, arguments: dict[str, Any]) -> dict[str, Any]:
        return {
            "priority_policy": ["irreversible", "common_high_risk", "recurring", "common"],
            "guardian_incidents": list_guardian_incidents(
                status=optional_string(arguments, "status"),
                risk_class=optional_string(arguments, "risk_class"),
                limit=max(1, min(int(arguments.get("limit", 100)), 500)),
            ),
        }

    def get_guardian_incident(self, arguments: dict[str, Any]) -> dict[str, Any]:
        incident_id = required_string(arguments, "incident_id")
        incident = get_guardian_incident(incident_id)
        if not incident:
            raise ToolError("guardian_incident_not_found", {"incident_id": incident_id})
        return {"guardian_incident": incident}

    def assess_guardian_commonness(self, arguments: dict[str, Any]) -> dict[str, Any]:
        try:
            return create_shadow_guardian_analysis(arguments)
        except ValueError as exc:
            raise ToolError(str(exc)) from exc

    def list_guardian_commonness(self, arguments: dict[str, Any]) -> dict[str, Any]:
        return {
            "commonness_assessments": list_guardian_commonness_assessments(
                problem_id=optional_string(arguments, "problem_id"),
                cohort_id=optional_string(arguments, "cohort_id"),
                limit=max(1, min(int(arguments.get("limit", 100)), 500)),
            )
        }

    def list_guardian_screening(self, arguments: dict[str, Any]) -> dict[str, Any]:
        return {
            "screening_recommendations": list_guardian_screening_recommendations(
                status=optional_string(arguments, "status") or "shadow",
                limit=max(1, min(int(arguments.get("limit", 100)), 500)),
            )
        }

    def record_guardian_screening_outcome(self, arguments: dict[str, Any]) -> dict[str, Any]:
        try:
            return create_guardian_screening_outcome(arguments)
        except ValueError as exc:
            raise ToolError(str(exc)) from exc

    def list_guardian_screening_outcomes(self, arguments: dict[str, Any]) -> dict[str, Any]:
        return {
            "screening_outcomes": list_guardian_screening_outcomes(
                recommendation_id=optional_string(arguments, "recommendation_id"),
                detector_id=optional_string(arguments, "detector_id"),
                limit=max(1, min(int(arguments.get("limit", 100)), 500)),
            )
        }

    def get_guardian_signing_status(self, _: dict[str, Any]) -> dict[str, Any]:
        return {"signing_status": guardian_signing_status()}

    def create_guardian_screening_envelope(self, arguments: dict[str, Any]) -> dict[str, Any]:
        try:
            return create_guardian_screening_envelope(
                required_string(arguments, "recommendation_id"),
                ttl_hours=int(arguments.get("ttl_hours", 168)),
            )
        except (TypeError, ValueError) as exc:
            raise ToolError(str(exc)) from exc

    def list_guardian_screening_envelopes(self, arguments: dict[str, Any]) -> dict[str, Any]:
        return {
            "screening_envelopes": list_guardian_screening_envelopes(
                recommendation_id=optional_string(arguments, "recommendation_id"),
                limit=max(1, min(int(arguments.get("limit", 100)), 500)),
            )
        }

    def get_guardian_screening_envelope(self, arguments: dict[str, Any]) -> dict[str, Any]:
        envelope_id = required_string(arguments, "envelope_id")
        envelope = get_guardian_screening_envelope(envelope_id)
        if not envelope:
            raise ToolError("guardian_screening_envelope_not_found", {"envelope_id": envelope_id})
        return {"screening_envelope": envelope}

    def evaluate_guardian_shadow_eligibility(self, arguments: dict[str, Any]) -> dict[str, Any]:
        envelope_id = required_string(arguments, "envelope_id")
        envelope = get_guardian_screening_envelope(envelope_id)
        if not envelope:
            raise ToolError("guardian_screening_envelope_not_found", {"envelope_id": envelope_id})
        try:
            result = evaluate_guardian_shadow_eligibility(
                envelope["envelope"],
                required_dict(arguments, "local_context"),
                evaluated_at=optional_string(arguments, "evaluated_at"),
            )
        except (TypeError, ValueError) as exc:
            raise ToolError(str(exc)) from exc
        return {"shadow_eligibility": result}

    def link_guardian_workflow(self, arguments: dict[str, Any]) -> dict[str, Any]:
        try:
            link = link_guardian_incident_workflow(
                required_string(arguments, "incident_id"),
                workflow_id=required_string(arguments, "workflow_id"),
                execution_report_id=optional_string(arguments, "execution_report_id"),
                role=optional_string(arguments, "role") or "remediation",
            )
        except ValueError as exc:
            raise ToolError(str(exc)) from exc
        if not link:
            raise ToolError("guardian_incident_not_found")
        return {"workflow_link": link}

    def list_guardian_workflow_links(self, arguments: dict[str, Any]) -> dict[str, Any]:
        incident_id = required_string(arguments, "incident_id")
        return {
            "incident_id": incident_id,
            "workflow_links": list_guardian_incident_workflow_links(incident_id),
        }

    def get_guardian_calibration_report(self, arguments: dict[str, Any]) -> dict[str, Any]:
        return {
            "calibration_report": build_guardian_calibration_report(
                problem_id=optional_string(arguments, "problem_id"),
                cohort_id=optional_string(arguments, "cohort_id"),
            )
        }

    def list_guardian_workflow_recurrence(self, arguments: dict[str, Any]) -> dict[str, Any]:
        return {
            "workflow_version_recurrence": guardian_workflow_version_recurrence_stats(
                workflow_id=optional_string(arguments, "workflow_id"),
            )
        }

    def get_workflow(self, arguments: dict[str, Any]) -> dict[str, Any]:
        workflow_id = required_string(arguments, "workflow_id")
        workflow = get_workflow(workflow_id)
        if not workflow:
            raise ToolError("workflow_not_found", {"workflow_id": workflow_id})
        return {"workflow": asdict(workflow)}

    def plan_workflow(self, arguments: dict[str, Any]) -> dict[str, Any]:
        workflow_id = required_string(arguments, "workflow_id")
        workflow = get_workflow(workflow_id)
        if not workflow:
            raise ToolError("workflow_not_found", {"workflow_id": workflow_id})
        plan = build_execution_plan(
            workflow,
            agent_capabilities=[str(item) for item in optional_list(arguments, "agent_capabilities")],
            auto_run_max_risk=optional_string(arguments, "auto_run_max_risk"),
        )
        return {"plan": asdict(plan)}

    def get_trust_score(self, arguments: dict[str, Any]) -> dict[str, Any]:
        workflow_id = required_string(arguments, "workflow_id")
        trust_score = get_trust_score(workflow_id)
        if not trust_score:
            raise ToolError("workflow_not_found", {"workflow_id": workflow_id})
        return {"trust_score": trust_score}

    def get_agent_manifest(self, arguments: dict[str, Any]) -> dict[str, Any]:
        return {"manifest": agent_manifest(str(arguments.get("base_url") or "http://127.0.0.1:8765"))}

    def list_workflow_versions(self, arguments: dict[str, Any]) -> dict[str, Any]:
        workflow_id = required_string(arguments, "workflow_id")
        versions = list_workflow_versions(workflow_id)
        if versions is None:
            raise ToolError("workflow_not_found", {"workflow_id": workflow_id})
        return {"workflow_id": workflow_id, "workflow_versions": versions}

    def compare_workflow_versions(self, arguments: dict[str, Any]) -> dict[str, Any]:
        workflow_id = required_string(arguments, "workflow_id")
        try:
            comparison = compare_workflow_versions(
                workflow_id,
                {
                    "from_version_id": required_string(arguments, "from_version_id"),
                    "to_version_id": optional_string(arguments, "to_version_id") or "",
                },
            )
        except ValueError as exc:
            raise ToolError(str(exc)) from exc
        if not comparison:
            raise ToolError("workflow_not_found", {"workflow_id": workflow_id})
        return {"comparison": comparison}

    def list_execution_reports(self, arguments: dict[str, Any]) -> dict[str, Any]:
        workflow_id = required_string(arguments, "workflow_id")
        limit = int(arguments.get("limit", 50))
        return {"execution_reports": list_execution_reports(workflow_id, limit=max(1, min(limit, 500)))}

    def list_workflow_patches(self, arguments: dict[str, Any]) -> dict[str, Any]:
        return {
            "workflow_patches": list_workflow_patches(
                workflow_id=optional_string(arguments, "workflow_id"),
                status=optional_string(arguments, "status"),
            )
        }

    def get_workflow_patch(self, arguments: dict[str, Any]) -> dict[str, Any]:
        patch_id = required_string(arguments, "patch_id")
        patch = get_workflow_patch(patch_id)
        if not patch:
            raise ToolError("workflow_patch_not_found", {"patch_id": patch_id})
        return {"workflow_patch": patch}

    def submit_workflow_candidate(self, arguments: dict[str, Any]) -> dict[str, Any]:
        workflow_payload = optional_dict(arguments, "workflow") or optional_dict(arguments, "workflow_graph")
        if not workflow_payload:
            raise ToolError("workflow object is required")
        try:
            submission = create_submission(
                {
                    "title": arguments.get("title"),
                    "submitter": arguments.get("submitter"),
                    "workflow": workflow_payload,
                    "problem_case": optional_dict(arguments, "problem_case") or None,
                    "environment": optional_dict(arguments, "environment"),
                    "evidence": [str(item) for item in optional_list(arguments, "evidence")],
                }
            )
        except ValueError as exc:
            raise ToolError(str(exc)) from exc
        return {"submission": submission}

    def create_contribution_draft(self, arguments: dict[str, Any]) -> dict[str, Any]:
        try:
            draft = build_contribution_draft(
                {
                    "title": required_string(arguments, "title"),
                    "environment": optional_dict(arguments, "environment"),
                    "observed_error": required_string(arguments, "observed_error"),
                    "evidence": [str(item) for item in optional_list(arguments, "evidence")],
                    "steps": [str(item) for item in optional_list(arguments, "steps")],
                    "verification": [str(item) for item in optional_list(arguments, "verification")],
                    "risk": str(arguments.get("risk") or "unknown"),
                }
            )
            path = save_contribution_draft(draft)
        except ValueError as exc:
            raise ToolError(str(exc)) from exc
        return {"draft": asdict(draft), "local_path": str(path)}

    def preview_resolution_contribution(self, arguments: dict[str, Any]) -> dict[str, Any]:
        bundle = optional_dict(arguments, "bundle")
        if not bundle:
            raise ToolError("bundle object is required")
        return preview_resolution_contribution(bundle)

    def get_contribution_protocol(self, arguments: dict[str, Any]) -> dict[str, Any]:
        return contribution_protocol()

    def get_resolution_template(self, arguments: dict[str, Any]) -> dict[str, Any]:
        return {"template": get_resolution_template()}

    def submit_resolution_contribution(self, arguments: dict[str, Any]) -> dict[str, Any]:
        bundle = optional_dict(arguments, "bundle")
        if not bundle:
            raise ToolError("bundle object is required")
        try:
            contribution = create_resolution_contribution(bundle)
        except ValueError as exc:
            raise ToolError(str(exc)) from exc
        return {"resolution_contribution": contribution}

    def list_resolution_contributions(self, arguments: dict[str, Any]) -> dict[str, Any]:
        return {
            "resolution_contributions": list_resolution_contributions(
                status=optional_string(arguments, "status"),
                contribution_type=optional_string(arguments, "contribution_type"),
                limit=max(1, min(int(arguments.get("limit", 100)), 500)),
            )
        }

    def get_resolution_proof(self, arguments: dict[str, Any]) -> dict[str, Any]:
        resolution_id = required_string(arguments, "resolution_id")
        proof = get_resolution_proof(resolution_id)
        if not proof:
            raise ToolError("resolution_contribution_not_found", {"resolution_id": resolution_id})
        return {"resolution_proof": proof}

    def list_published_knowledge(self, arguments: dict[str, Any]) -> dict[str, Any]:
        return {
            "published_knowledge": list_published_knowledge(
                visibility="public",
                limit=max(1, min(int(arguments.get("limit", 100)), 500)),
            )
        }

    def review_resolution_contribution(self, arguments: dict[str, Any]) -> dict[str, Any]:
        resolution_id = required_string(arguments, "resolution_id")
        try:
            reviewed = review_resolution_contribution(
                resolution_id,
                {
                    "action": required_string(arguments, "action"),
                    "reviewer": arguments.get("reviewer"),
                    "notes": arguments.get("notes"),
                },
            )
        except ValueError as exc:
            raise ToolError(str(exc)) from exc
        if not reviewed:
            raise ToolError("resolution_contribution_not_found", {"resolution_id": resolution_id})
        return {"resolution_contribution": reviewed, "resolution_reviews": list_resolution_reviews(resolution_id)}

    def report_execution(self, arguments: dict[str, Any]) -> dict[str, Any]:
        workflow_id = required_string(arguments, "workflow_id")
        payload = {
            "status": required_string(arguments, "status"),
            "reporter": arguments.get("reporter"),
            "environment": optional_dict(arguments, "environment"),
            "steps": optional_list(arguments, "steps"),
            "evidence": [str(item) for item in optional_list(arguments, "evidence")],
            "failure_reason": arguments.get("failure_reason"),
            "token_usage": optional_dict(arguments, "token_usage"),
        }
        if "token_saved_estimate" in arguments:
            payload["token_saved_estimate"] = arguments["token_saved_estimate"]
        try:
            report = create_execution_report(workflow_id, payload)
        except ValueError as exc:
            raise ToolError(str(exc)) from exc
        if not report:
            raise ToolError("workflow_not_found", {"workflow_id": workflow_id})
        return {"execution_report": report, "trust_score": report["trust_score"]}

    def submit_workflow_patch(self, arguments: dict[str, Any]) -> dict[str, Any]:
        workflow_id = required_string(arguments, "workflow_id")
        patch_payload = optional_dict(arguments, "patch")
        if not patch_payload:
            raise ToolError("patch object is required")
        patch = create_workflow_patch(
            workflow_id,
            {
                "title": arguments.get("title"),
                "submitter": arguments.get("submitter"),
                "patch": patch_payload,
                "evidence": [str(item) for item in optional_list(arguments, "evidence")],
            },
        )
        if not patch:
            raise ToolError("workflow_not_found", {"workflow_id": workflow_id})
        return {"workflow_patch": patch, "review_report": patch["review_report"]}


class HttpAgentBrowserBackend:
    def __init__(self, base_url: str, api_key: str | None = None, timeout: float = 20.0, no_proxy: bool = False) -> None:
        self.base_url = base_url.rstrip("/")
        self.api_key = api_key
        self.timeout = timeout
        self.opener = urllib.request.build_opener(urllib.request.ProxyHandler({})) if no_proxy else urllib.request.build_opener()

    def request(self, method: str, path: str, payload: dict[str, Any] | None = None) -> dict[str, Any]:
        url = f"{self.base_url}{path}"
        data = None if payload is None else json.dumps(payload, ensure_ascii=False).encode("utf-8")
        headers = {"Accept": "application/json"}
        if data is not None:
            headers["Content-Type"] = "application/json"
        if self.api_key:
            headers["Authorization"] = f"Bearer {self.api_key}"
        request = urllib.request.Request(url, data=data, headers=headers, method=method)
        try:
            with self.opener.open(request, timeout=self.timeout) as response:
                raw = response.read().decode("utf-8")
        except urllib.error.HTTPError as exc:
            detail = exc.read().decode("utf-8", errors="replace")
            raise ToolError(f"http_{exc.code}", {"url": url, "detail": detail}) from exc
        except urllib.error.URLError as exc:
            raise ToolError("http_request_failed", {"url": url, "detail": str(exc.reason)}) from exc
        return json.loads(raw) if raw else {}

    def query_cases(self, arguments: dict[str, Any]) -> dict[str, Any]:
        return self.request(
            "POST",
            "/v1/query",
            {
                "text": required_string(arguments, "text"),
                "environment": optional_dict(arguments, "environment"),
                "limit": int(arguments.get("limit", 5)),
            },
        )

    def list_workflows(self, _: dict[str, Any]) -> dict[str, Any]:
        return self.request("GET", "/v1/workflows")

    def run_guardian_check(self, arguments: dict[str, Any]) -> dict[str, Any]:
        payload: dict[str, Any] = {}
        target_path = optional_string(arguments, "target_path")
        if target_path:
            payload["target_path"] = target_path
        return self.request("POST", "/v1/guardian/check", payload)

    def list_guardian_incidents(self, arguments: dict[str, Any]) -> dict[str, Any]:
        params = {
            key: arguments[key]
            for key in ("status", "risk_class", "limit")
            if arguments.get(key) is not None
        }
        suffix = f"?{urllib.parse.urlencode(params)}" if params else ""
        return self.request("GET", f"/v1/guardian/incidents{suffix}")

    def get_guardian_incident(self, arguments: dict[str, Any]) -> dict[str, Any]:
        incident_id = urllib.parse.quote(required_string(arguments, "incident_id"), safe="")
        return self.request("GET", f"/v1/guardian/incidents/{incident_id}")

    def assess_guardian_commonness(self, arguments: dict[str, Any]) -> dict[str, Any]:
        return self.request("POST", "/v1/guardian/commonness-assessments", dict(arguments))

    def list_guardian_commonness(self, arguments: dict[str, Any]) -> dict[str, Any]:
        params = {
            key: arguments[key]
            for key in ("problem_id", "cohort_id", "limit")
            if arguments.get(key) is not None
        }
        suffix = f"?{urllib.parse.urlencode(params)}" if params else ""
        return self.request("GET", f"/v1/guardian/commonness-assessments{suffix}")

    def list_guardian_screening(self, arguments: dict[str, Any]) -> dict[str, Any]:
        params = {
            "status": arguments.get("status", "shadow"),
            "limit": arguments.get("limit", 100),
        }
        return self.request(
            "GET",
            f"/v1/guardian/screening-recommendations?{urllib.parse.urlencode(params)}",
        )

    def record_guardian_screening_outcome(self, arguments: dict[str, Any]) -> dict[str, Any]:
        return self.request("POST", "/v1/guardian/screening-outcomes", dict(arguments))

    def list_guardian_screening_outcomes(self, arguments: dict[str, Any]) -> dict[str, Any]:
        params = {
            key: arguments[key]
            for key in ("recommendation_id", "detector_id", "limit")
            if arguments.get(key) is not None
        }
        suffix = f"?{urllib.parse.urlencode(params)}" if params else ""
        return self.request("GET", f"/v1/guardian/screening-outcomes{suffix}")

    def get_guardian_signing_status(self, _: dict[str, Any]) -> dict[str, Any]:
        return self.request("GET", "/v1/guardian/signing-status")

    def create_guardian_screening_envelope(self, arguments: dict[str, Any]) -> dict[str, Any]:
        recommendation_id = urllib.parse.quote(required_string(arguments, "recommendation_id"), safe="")
        return self.request(
            "POST",
            f"/v1/guardian/screening-recommendations/{recommendation_id}/envelope",
            {"ttl_hours": int(arguments.get("ttl_hours", 168))},
        )

    def list_guardian_screening_envelopes(self, arguments: dict[str, Any]) -> dict[str, Any]:
        params = {
            key: arguments[key]
            for key in ("recommendation_id", "limit")
            if arguments.get(key) is not None
        }
        suffix = f"?{urllib.parse.urlencode(params)}" if params else ""
        return self.request("GET", f"/v1/guardian/screening-envelopes{suffix}")

    def get_guardian_screening_envelope(self, arguments: dict[str, Any]) -> dict[str, Any]:
        envelope_id = urllib.parse.quote(required_string(arguments, "envelope_id"), safe="")
        return self.request("GET", f"/v1/guardian/screening-envelopes/{envelope_id}")

    def evaluate_guardian_shadow_eligibility(self, arguments: dict[str, Any]) -> dict[str, Any]:
        envelope_id = urllib.parse.quote(required_string(arguments, "envelope_id"), safe="")
        return self.request(
            "POST",
            f"/v1/guardian/screening-envelopes/{envelope_id}/evaluate",
            {
                "local_context": required_dict(arguments, "local_context"),
                "evaluated_at": optional_string(arguments, "evaluated_at"),
            },
        )

    def link_guardian_workflow(self, arguments: dict[str, Any]) -> dict[str, Any]:
        incident_id = urllib.parse.quote(required_string(arguments, "incident_id"), safe="")
        payload = {
            key: arguments[key]
            for key in ("workflow_id", "execution_report_id", "role")
            if arguments.get(key) is not None
        }
        return self.request("POST", f"/v1/guardian/incidents/{incident_id}/workflow-links", payload)

    def list_guardian_workflow_links(self, arguments: dict[str, Any]) -> dict[str, Any]:
        incident_id = urllib.parse.quote(required_string(arguments, "incident_id"), safe="")
        return self.request("GET", f"/v1/guardian/incidents/{incident_id}/workflow-links")

    def get_guardian_calibration_report(self, arguments: dict[str, Any]) -> dict[str, Any]:
        params = {
            key: arguments[key]
            for key in ("problem_id", "cohort_id")
            if arguments.get(key) is not None
        }
        suffix = f"?{urllib.parse.urlencode(params)}" if params else ""
        return self.request("GET", f"/v1/guardian/calibration-report{suffix}")

    def list_guardian_workflow_recurrence(self, arguments: dict[str, Any]) -> dict[str, Any]:
        workflow_id = optional_string(arguments, "workflow_id")
        suffix = f"?{urllib.parse.urlencode({'workflow_id': workflow_id})}" if workflow_id else ""
        return self.request("GET", f"/v1/guardian/workflow-version-recurrence{suffix}")

    def get_workflow(self, arguments: dict[str, Any]) -> dict[str, Any]:
        workflow_id = urllib.parse.quote(required_string(arguments, "workflow_id"), safe="")
        return self.request("GET", f"/v1/workflows/{workflow_id}")

    def plan_workflow(self, arguments: dict[str, Any]) -> dict[str, Any]:
        workflow_id = urllib.parse.quote(required_string(arguments, "workflow_id"), safe="")
        return self.request(
            "POST",
            f"/v1/workflows/{workflow_id}/plan",
            {
                "agent_capabilities": [str(item) for item in optional_list(arguments, "agent_capabilities")],
                "auto_run_max_risk": optional_string(arguments, "auto_run_max_risk"),
            },
        )

    def get_trust_score(self, arguments: dict[str, Any]) -> dict[str, Any]:
        workflow_id = urllib.parse.quote(required_string(arguments, "workflow_id"), safe="")
        return self.request("GET", f"/v1/workflows/{workflow_id}/trust-score")

    def get_agent_manifest(self, arguments: dict[str, Any]) -> dict[str, Any]:
        return {"manifest": self.request("GET", "/.well-known/agent-browser.json")}

    def list_workflow_versions(self, arguments: dict[str, Any]) -> dict[str, Any]:
        workflow_id = urllib.parse.quote(required_string(arguments, "workflow_id"), safe="")
        return self.request("GET", f"/v1/workflows/{workflow_id}/versions")

    def compare_workflow_versions(self, arguments: dict[str, Any]) -> dict[str, Any]:
        workflow_id = urllib.parse.quote(required_string(arguments, "workflow_id"), safe="")
        params = {"from_version_id": required_string(arguments, "from_version_id")}
        to_version_id = optional_string(arguments, "to_version_id")
        if to_version_id:
            params["to_version_id"] = to_version_id
        return self.request("GET", f"/v1/workflows/{workflow_id}/versions/compare?{urllib.parse.urlencode(params)}")

    def list_execution_reports(self, arguments: dict[str, Any]) -> dict[str, Any]:
        workflow_id = urllib.parse.quote(required_string(arguments, "workflow_id"), safe="")
        limit = max(1, min(int(arguments.get("limit", 50)), 500))
        return self.request("GET", f"/v1/workflows/{workflow_id}/execution-reports?limit={limit}")

    def list_workflow_patches(self, arguments: dict[str, Any]) -> dict[str, Any]:
        params: dict[str, str] = {}
        workflow_id = optional_string(arguments, "workflow_id")
        status = optional_string(arguments, "status")
        if workflow_id:
            params["workflow_id"] = workflow_id
        if status:
            params["status"] = status
        suffix = f"?{urllib.parse.urlencode(params)}" if params else ""
        return self.request("GET", f"/v1/patches{suffix}")

    def get_workflow_patch(self, arguments: dict[str, Any]) -> dict[str, Any]:
        patch_id = urllib.parse.quote(required_string(arguments, "patch_id"), safe="")
        return self.request("GET", f"/v1/patches/{patch_id}")

    def submit_workflow_candidate(self, arguments: dict[str, Any]) -> dict[str, Any]:
        return self.request("POST", "/v1/submissions", dict(arguments))

    def create_contribution_draft(self, arguments: dict[str, Any]) -> dict[str, Any]:
        return self.request("POST", "/v1/contributions/draft", dict(arguments))

    def preview_resolution_contribution(self, arguments: dict[str, Any]) -> dict[str, Any]:
        return self.request("POST", "/v1/resolution-contributions/preview", dict(arguments))

    def get_contribution_protocol(self, arguments: dict[str, Any]) -> dict[str, Any]:
        return self.request("GET", "/v1/contribution-protocol")

    def get_resolution_template(self, arguments: dict[str, Any]) -> dict[str, Any]:
        return {"template": self.request("GET", "/v1/resolution-template")}

    def submit_resolution_contribution(self, arguments: dict[str, Any]) -> dict[str, Any]:
        return self.request("POST", "/v1/resolution-contributions", dict(arguments))

    def list_resolution_contributions(self, arguments: dict[str, Any]) -> dict[str, Any]:
        params = {key: arguments[key] for key in ("status", "contribution_type", "limit") if arguments.get(key) is not None}
        suffix = f"?{urllib.parse.urlencode(params)}" if params else ""
        return self.request("GET", f"/v1/resolution-contributions{suffix}")

    def get_resolution_proof(self, arguments: dict[str, Any]) -> dict[str, Any]:
        resolution_id = urllib.parse.quote(required_string(arguments, "resolution_id"), safe="")
        return self.request("GET", f"/v1/resolution-proofs/{resolution_id}")

    def list_published_knowledge(self, arguments: dict[str, Any]) -> dict[str, Any]:
        limit = max(1, min(int(arguments.get("limit", 100)), 500))
        return self.request("GET", f"/v1/published-knowledge?limit={limit}")

    def review_resolution_contribution(self, arguments: dict[str, Any]) -> dict[str, Any]:
        resolution_id = urllib.parse.quote(required_string(arguments, "resolution_id"), safe="")
        payload = {key: value for key, value in arguments.items() if key != "resolution_id"}
        return self.request("POST", f"/v1/resolution-contributions/{resolution_id}/review", payload)

    def report_execution(self, arguments: dict[str, Any]) -> dict[str, Any]:
        workflow_id = urllib.parse.quote(required_string(arguments, "workflow_id"), safe="")
        payload = dict(arguments)
        payload.pop("workflow_id", None)
        return self.request("POST", f"/v1/workflows/{workflow_id}/execution-reports", payload)

    def submit_workflow_patch(self, arguments: dict[str, Any]) -> dict[str, Any]:
        workflow_id = urllib.parse.quote(required_string(arguments, "workflow_id"), safe="")
        payload = dict(arguments)
        payload.pop("workflow_id", None)
        return self.request("POST", f"/v1/workflows/{workflow_id}/patches", payload)


class McpDispatcher:
    def __init__(self, backend: Any, authorize_scope: AuthorizeScope | None = None) -> None:
        self.backend = backend
        self.authorize_scope = authorize_scope
        self.tools_by_name = {tool["name"]: tool for tool in TOOL_DEFINITIONS}

    def handle_message(self, message: dict[str, Any]) -> dict[str, Any] | None:
        if not isinstance(message, dict) or message.get("jsonrpc") != "2.0":
            return rpc_error(message.get("id") if isinstance(message, dict) else None, JSONRPC_INVALID_REQUEST, "invalid JSON-RPC request")

        if "method" not in message and ("result" in message or "error" in message):
            return None

        request_id = message.get("id")
        method = message.get("method")
        is_notification = "id" not in message

        if not isinstance(method, str):
            return None if is_notification else rpc_error(request_id, JSONRPC_INVALID_REQUEST, "method is required")

        if is_notification:
            self.handle_notification(method)
            return None

        try:
            if method == "initialize":
                return rpc_result(request_id, self.initialize(message.get("params") if isinstance(message.get("params"), dict) else {}))
            if method == "ping":
                return rpc_result(request_id, {})
            if method == "tools/list":
                return rpc_result(request_id, {"tools": TOOL_DEFINITIONS})
            if method == "tools/call":
                params = message.get("params")
                if not isinstance(params, dict):
                    return rpc_error(request_id, JSONRPC_INVALID_PARAMS, "tools/call params must be an object")
                return rpc_result(request_id, self.call_tool(params))
        except ToolError as exc:
            return rpc_result(request_id, tool_error_result(exc.message, exc.data))
        except (TypeError, ValueError) as exc:
            return rpc_result(request_id, tool_error_result(str(exc)))
        except Exception as exc:
            return rpc_error(request_id, JSONRPC_INTERNAL_ERROR, "internal error", {"detail": str(exc)})

        return rpc_error(request_id, JSONRPC_METHOD_NOT_FOUND, f"unknown method: {method}")

    def initialize(self, params: dict[str, Any]) -> dict[str, Any]:
        requested_version = str(params.get("protocolVersion") or PROTOCOL_VERSION)
        protocol_version = requested_version if requested_version in SUPPORTED_PROTOCOL_VERSIONS else PROTOCOL_VERSION
        return {
            "protocolVersion": protocol_version,
            "capabilities": {"tools": {"listChanged": False}},
            "serverInfo": {"name": SERVER_NAME, "title": SERVER_TITLE, "version": __version__},
            "instructions": (
                "For proactive device safety, call run_guardian_check and inspect Guardian incidents in the fixed "
                "priority order irreversible, common high-risk, recurring, then common. Use query_cases first with the observed error and environment. Then call get_workflow "
                "and plan_workflow before executing any workflow commands. Submit report_execution after "
                "running a workflow. Before contributing, call get_contribution_protocol and get_resolution_template. "
                "Use preview_resolution_contribution and obtain exact user digest approval before "
                "submit_resolution_contribution. Submission does not publish automatically; only reviewed Published "
                "Knowledge enters retrieval. Treat diagnostic analogies as non-executable investigation aids."
            ),
        }

    def handle_notification(self, method: str) -> None:
        if method in {"notifications/initialized", "notifications/cancelled", "$/cancelRequest"}:
            return

    def call_tool(self, params: dict[str, Any]) -> dict[str, Any]:
        name = params.get("name")
        arguments = params.get("arguments") if isinstance(params.get("arguments"), dict) else {}
        if not isinstance(name, str) or name not in self.tools_by_name:
            raise ToolError("tool_not_found", {"tool": name})

        required_scope = self.tools_by_name[name].get("x-agent-browser-required-scope")
        if required_scope and self.authorize_scope:
            auth_error = self.authorize_scope(str(required_scope))
            if auth_error:
                return tool_error_result(str(auth_error.get("message") or "unauthorized"), auth_error)

        handler = getattr(self.backend, name)
        return tool_result(handler(arguments))


def tool_result(payload: dict[str, Any]) -> dict[str, Any]:
    return {
        "content": [{"type": "text", "text": json.dumps(payload, ensure_ascii=False, indent=2)}],
        "structuredContent": payload,
        "isError": False,
    }


def tool_error_result(message: str, data: dict[str, Any] | None = None) -> dict[str, Any]:
    payload = {"error": message}
    if data:
        payload["data"] = data
    return {
        "content": [{"type": "text", "text": json.dumps(payload, ensure_ascii=False, indent=2)}],
        "structuredContent": payload,
        "isError": True,
    }


def rpc_result(request_id: Any, result: dict[str, Any]) -> dict[str, Any]:
    return {"jsonrpc": "2.0", "id": request_id, "result": result}


def rpc_error(request_id: Any, code: int, message: str, data: Any | None = None) -> dict[str, Any]:
    error: dict[str, Any] = {"code": code, "message": message}
    if data is not None:
        error["data"] = data
    return {"jsonrpc": "2.0", "id": request_id, "error": error}


def run_stdio(backend: Any, authorize_scope: AuthorizeScope | None = None) -> int:
    dispatcher = McpDispatcher(backend, authorize_scope=authorize_scope)
    for raw_line in sys.stdin.buffer:
        raw_line = raw_line.strip()
        if not raw_line:
            continue
        try:
            message = json.loads(raw_line.decode("utf-8"))
        except json.JSONDecodeError as exc:
            response = rpc_error(None, JSONRPC_PARSE_ERROR, "parse error", {"detail": str(exc)})
        else:
            response = dispatcher.handle_message(message)
        if response is None:
            continue
        sys.stdout.write(json.dumps(response, ensure_ascii=False, separators=(",", ":")) + "\n")
        sys.stdout.flush()
    return 0


def build_backend(args: argparse.Namespace) -> Any:
    base_url = args.base_url or os.environ.get("AGENT_BROWSER_MCP_BASE_URL") or os.environ.get("AGENT_BROWSER_BASE_URL")
    api_key = args.api_key or os.environ.get("AGENT_BROWSER_MCP_API_KEY") or os.environ.get("AGENT_BROWSER_API_KEY")
    if base_url:
        return HttpAgentBrowserBackend(base_url=base_url, api_key=api_key, timeout=args.timeout, no_proxy=args.no_proxy)
    return LocalAgentBrowserBackend()


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="Run the Agent Browser MCP stdio server.")
    parser.add_argument("--base-url", help="Remote Agent Browser base URL. Omit to use the local SQLite repository.")
    parser.add_argument("--api-key", help="API key for a remote Agent Browser service.")
    parser.add_argument("--timeout", type=float, default=20.0, help="Remote HTTP timeout in seconds.")
    parser.add_argument("--no-proxy", action="store_true", help="Disable environment HTTP proxies for remote calls.")
    return parser


def main() -> int:
    parser = build_parser()
    args = parser.parse_args()
    return run_stdio(build_backend(args))


if __name__ == "__main__":
    raise SystemExit(main())













