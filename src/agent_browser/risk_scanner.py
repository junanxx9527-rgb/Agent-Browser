from __future__ import annotations

import re
from dataclasses import asdict
from typing import Any

from .models import WorkflowGraph


RULES: list[tuple[str, str, str, re.Pattern[str]]] = [
    ("remote_script_execution", "blocked", "remote_execution", re.compile(r"(?i)(curl|wget)\b.+\|\s*(sh|bash|zsh)")),
    ("powershell_remote_execution", "blocked", "remote_execution", re.compile(r"(?i)(irm|iwr|invoke-restmethod|invoke-webrequest)\b.+\|\s*(iex|invoke-expression)")),
    ("recursive_delete", "blocked", "destructive", re.compile(r"(?i)(rm\s+-rf|remove-item\b.+-recurse|del\s+/s|rmdir\s+/s)")),
    ("credential_read", "review_required", "system_config", re.compile(r"(?i)(\.env|id_rsa|id_ed25519|aws_access_key|api[_-]?key|secret|token)")),
    ("registry_write", "review_required", "system_config", re.compile(r"(?i)(reg\s+add|set-itemproperty\b.+registry|HKLM:|HKEY_LOCAL_MACHINE)")),
    ("system_env_change", "review_required", "system_config", re.compile(r"(?i)(setx\b|\[environment\]::setenvironmentvariable|export\s+\w+=)")),
    ("shell_profile_change", "review_required", "system_config", re.compile(r"(?i)(\.bashrc|\.zshrc|profile\.ps1|Microsoft.PowerShell_profile)")),
    ("external_upload", "review_required", "remote_execution", re.compile(r"(?i)(curl|wget|invoke-restmethod|invoke-webrequest)\b.+(-d|--data|--upload-file|PUT|POST)")),
]

SEVERITY_ORDER = {"safe": 0, "review_required": 1, "blocked": 2}


def scan_workflow(workflow: WorkflowGraph | dict[str, Any]) -> dict[str, Any]:
    payload = asdict(workflow) if isinstance(workflow, WorkflowGraph) else workflow
    findings: list[dict[str, Any]] = []
    highest = "safe"

    for node in payload.get("nodes", []) or []:
        for command in node.get("commands", []) or []:
            for rule_id, severity, suggested_risk, pattern in RULES:
                if pattern.search(str(command)):
                    findings.append(
                        {
                            "rule_id": rule_id,
                            "severity": severity,
                            "node_id": node.get("id"),
                            "suggested_risk": suggested_risk,
                            "command": str(command),
                        }
                    )
                    if SEVERITY_ORDER[severity] > SEVERITY_ORDER[highest]:
                        highest = severity

    return {
        "workflow_id": payload.get("id", "<unknown>"),
        "status": highest,
        "findings": findings,
        "finding_count": len(findings),
    }
