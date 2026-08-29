from __future__ import annotations

from dataclasses import asdict
from typing import Any

from .models import WorkflowGraph

HIGH_RISK_LEVELS = {"system_config", "destructive", "remote_execution", "unknown"}


def validate_workflow(workflow: WorkflowGraph | dict[str, Any]) -> dict[str, Any]:
    payload = asdict(workflow) if isinstance(workflow, WorkflowGraph) else workflow
    errors: list[str] = []
    warnings: list[str] = []

    workflow_id = str(payload.get("id", "<unknown>"))
    entry_node_id = payload.get("entry_node_id")
    nodes = payload.get("nodes") or []
    edges = payload.get("edges") or []
    node_ids = {node.get("id") for node in nodes}

    if not payload.get("id"):
        errors.append("workflow.id is required")
    if not payload.get("case_id"):
        errors.append("workflow.case_id is required")
    if not entry_node_id:
        errors.append("workflow.entry_node_id is required")
    elif entry_node_id not in node_ids:
        errors.append(f"entry_node_id '{entry_node_id}' does not exist in nodes")
    if not nodes:
        errors.append("workflow.nodes must contain at least one node")

    verify_nodes = [node for node in nodes if node.get("type") == "verify"]
    if not verify_nodes:
        errors.append("workflow must contain at least one verify node")

    for node in nodes:
        node_id = node.get("id", "<missing>")
        node_type = node.get("type")
        risk = node.get("risk", "unknown")
        if not node.get("id"):
            errors.append("node.id is required")
        if not node_type:
            errors.append(f"node '{node_id}' is missing type")
        if not node.get("title"):
            warnings.append(f"node '{node_id}' is missing title")
        if node.get("commands") and risk == "unknown":
            errors.append(f"node '{node_id}' has commands but unknown risk")
        if node_type == "action" and not node.get("success_criteria"):
            errors.append(f"action node '{node_id}' must define success_criteria")
        if risk in HIGH_RISK_LEVELS and not node.get("requires_user_confirmation", False):
            errors.append(f"high-risk node '{node_id}' must require user confirmation")
        if node_type in {"action", "diagnose"} and not node.get("failure_capture"):
            warnings.append(f"node '{node_id}' should define failure_capture")

    for edge in edges:
        edge_id = edge.get("id", "<missing>")
        source_id = edge.get("source_id")
        target_id = edge.get("target_id")
        if not edge.get("id"):
            errors.append("edge.id is required")
        if source_id not in node_ids:
            errors.append(f"edge '{edge_id}' source_id '{source_id}' does not exist")
        if target_id not in node_ids:
            errors.append(f"edge '{edge_id}' target_id '{target_id}' does not exist")
        if not edge.get("condition_type"):
            warnings.append(f"edge '{edge_id}' should define condition_type")

    reachable = reachable_nodes(str(entry_node_id), edges) if entry_node_id in node_ids else set()
    unreachable = sorted(str(node_id) for node_id in node_ids if node_id and node_id not in reachable)
    for node_id in unreachable:
        warnings.append(f"node '{node_id}' is not reachable from entry_node_id")

    score = 100
    score -= 18 * len(errors)
    score -= 4 * len(warnings)
    score = max(0, min(100, score))

    return {
        "workflow_id": workflow_id,
        "valid": not errors,
        "errors": errors,
        "warnings": warnings,
        "score": score,
    }


def reachable_nodes(entry_node_id: str, edges: list[dict[str, Any]]) -> set[str]:
    adjacency: dict[str, list[str]] = {}
    for edge in edges:
        adjacency.setdefault(str(edge.get("source_id")), []).append(str(edge.get("target_id")))
    seen: set[str] = set()
    stack = [entry_node_id]
    while stack:
        node_id = stack.pop()
        if node_id in seen:
            continue
        seen.add(node_id)
        stack.extend(adjacency.get(node_id, []))
    return seen
