from __future__ import annotations

import hashlib
import json
import os
import platform
import shutil
import subprocess
import time
import uuid
from concurrent.futures import FIRST_COMPLETED, ThreadPoolExecutor, wait
from dataclasses import asdict
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Callable

from .database import connect, ensure_db, utc_now
from .models import Environment, GuardianObservation, Query, RiskIncident


RISK_CLASS_ORDER = {
    "irreversible": 0,
    "common_high_risk": 1,
    "recurring": 2,
    "common": 3,
}
SEVERITY_ORDER = {
    "critical": 0,
    "high": 1,
    "medium": 2,
    "low": 3,
}
ACTIVE_INCIDENT_STATUSES = {"observed", "suspected", "confirmed", "contained", "diagnosed", "remediated"}
DEFAULT_POLICY: dict[str, Any] = {
    "sustained_write_bytes_per_sec": 64 * 1024 * 1024,
    "sustained_write_min_samples": 3,
    "low_disk_free_ratio": 0.05,
    "critical_disk_free_ratio": 0.02,
    "space_exhaustion_hours": 4.0,
    "history_limit": 24,
}
ProbeCollector = Callable[[Path], tuple[dict[str, Any], list[str]]]


class ProbeDefinition:
    __slots__ = ("id", "collector", "timeout_seconds")

    def __init__(self, probe_id: str, collector: ProbeCollector, timeout_seconds: float = 15.0) -> None:
        if not probe_id.strip():
            raise ValueError("probe id is required")
        if timeout_seconds <= 0:
            raise ValueError("probe timeout must be positive")
        self.id = probe_id
        self.collector = collector
        self.timeout_seconds = float(timeout_seconds)


def _parse_time(value: str) -> datetime:
    parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=timezone.utc)
    return parsed


def _safe_float(value: Any) -> float | None:
    try:
        number = float(value)
    except (TypeError, ValueError):
        return None
    return number if number >= 0 else None


def _local_host_id() -> str:
    name = platform.node().strip() or "local-host"
    return hashlib.sha256(name.encode("utf-8")).hexdigest()[:16]


def _collect_windows_metrics() -> tuple[dict[str, Any], list[str]]:
    script = r"""
$probeGaps = @()
$writer = $null
try {
    $writer = Get-CimInstance -ClassName Win32_PerfFormattedData_PerfProc_Process -ErrorAction Stop |
        Where-Object { $_.IDProcess -gt 0 -and $_.Name -notin @('_Total', 'Idle') } |
        Sort-Object -Property IOWriteBytesPersec -Descending |
        Select-Object -First 1 Name, IDProcess, IOWriteBytesPersec
} catch {
    $probeGaps += 'windows_process_io_unavailable'
}
$physical = @()
try {
    $physical = @(Get-PhysicalDisk |
        Select-Object FriendlyName, HealthStatus, OperationalStatus)
} catch {
    $probeGaps += 'windows_storage_health_unavailable'
}
[pscustomobject]@{
    top_writer = if ($writer) {
        [pscustomobject]@{
            process_name = [string]$writer.Name
            pid = [int]$writer.IDProcess
            write_bytes_per_sec = [double]$writer.IOWriteBytesPersec
        }
    } else { $null }
    physical_disks = $physical
    capability_gaps = $probeGaps
} | ConvertTo-Json -Depth 5 -Compress
"""
    metrics: dict[str, Any] = {}
    gaps: list[str] = []
    write_rate, write_gap = _collect_windows_disk_write_rate()
    if write_rate is not None:
        metrics["disk_write_bytes_per_sec"] = write_rate
    if write_gap:
        gaps.append(write_gap)
    try:
        completed = subprocess.run(
            ["powershell.exe", "-NoProfile", "-NonInteractive", "-Command", script],
            capture_output=True,
            check=False,
            text=True,
            timeout=15,
        )
    except (OSError, subprocess.TimeoutExpired) as exc:
        gaps.append(f"windows_storage_metadata_probe_unavailable:{type(exc).__name__}")
        return metrics, gaps
    if completed.returncode != 0 or not completed.stdout.strip():
        gaps.append("windows_storage_metadata_probe_failed")
        return metrics, gaps
    try:
        payload = json.loads(completed.stdout)
    except json.JSONDecodeError:
        gaps.append("windows_storage_metadata_probe_invalid_json")
        return metrics, gaps
    if not isinstance(payload, dict):
        gaps.append("windows_storage_metadata_probe_invalid_payload")
        return metrics, gaps
    powershell_gaps = payload.pop("capability_gaps", [])
    if isinstance(powershell_gaps, str):
        powershell_gaps = [powershell_gaps]
    gaps.extend(str(item) for item in powershell_gaps)
    metrics.update(payload)
    return metrics, list(dict.fromkeys(gaps))


def _collect_windows_disk_write_rate() -> tuple[float | None, str | None]:
    try:
        import ctypes
        from ctypes import wintypes

        pdh = ctypes.WinDLL("pdh.dll")
        query = wintypes.HANDLE()
        counter = wintypes.HANDLE()

        class PdhValueUnion(ctypes.Union):
            _fields_ = [
                ("longValue", wintypes.LONG),
                ("doubleValue", ctypes.c_double),
                ("largeValue", ctypes.c_longlong),
            ]

        class PdhFmtCounterValue(ctypes.Structure):
            _anonymous_ = ("value",)
            _fields_ = [
                ("CStatus", wintypes.DWORD),
                ("value", PdhValueUnion),
            ]

        pdh.PdhOpenQueryW.argtypes = [wintypes.LPCWSTR, ctypes.c_size_t, ctypes.POINTER(wintypes.HANDLE)]
        pdh.PdhOpenQueryW.restype = wintypes.LONG
        pdh.PdhAddEnglishCounterW.argtypes = [
            wintypes.HANDLE,
            wintypes.LPCWSTR,
            ctypes.c_size_t,
            ctypes.POINTER(wintypes.HANDLE),
        ]
        pdh.PdhAddEnglishCounterW.restype = wintypes.LONG
        pdh.PdhCollectQueryData.argtypes = [wintypes.HANDLE]
        pdh.PdhCollectQueryData.restype = wintypes.LONG
        pdh.PdhGetFormattedCounterValue.argtypes = [
            wintypes.HANDLE,
            wintypes.DWORD,
            ctypes.POINTER(wintypes.DWORD),
            ctypes.POINTER(PdhFmtCounterValue),
        ]
        pdh.PdhGetFormattedCounterValue.restype = wintypes.LONG
        pdh.PdhCloseQuery.argtypes = [wintypes.HANDLE]
        pdh.PdhCloseQuery.restype = wintypes.LONG

        if pdh.PdhOpenQueryW(None, 0, ctypes.byref(query)) != 0:
            return None, "windows_pdh_open_query_failed"
        try:
            path = r"\PhysicalDisk(_Total)\Disk Write Bytes/sec"
            if pdh.PdhAddEnglishCounterW(query, path, 0, ctypes.byref(counter)) != 0:
                return None, "windows_pdh_disk_counter_unavailable"
            if pdh.PdhCollectQueryData(query) != 0:
                return None, "windows_pdh_initial_sample_failed"
            time.sleep(0.2)
            if pdh.PdhCollectQueryData(query) != 0:
                return None, "windows_pdh_second_sample_failed"
            value = PdhFmtCounterValue()
            if pdh.PdhGetFormattedCounterValue(counter, 0x00000200, None, ctypes.byref(value)) != 0:
                return None, "windows_pdh_format_failed"
            return max(0.0, float(value.doubleValue)), None
        finally:
            pdh.PdhCloseQuery(query)
    except Exception as exc:
        return None, f"windows_pdh_probe_failed:{type(exc).__name__}"


def _collect_capacity_metrics(path: Path) -> tuple[dict[str, Any], list[str]]:
    usage = shutil.disk_usage(path)
    return (
        {
            "target_path_anchor": path.resolve().anchor,
            "disk_capacity_bytes": usage.total,
            "disk_used_bytes": usage.used,
            "disk_free_bytes": usage.free,
            "disk_free_ratio": (usage.free / usage.total) if usage.total else None,
        },
        [],
    )


def _collect_platform_storage_metrics(_: Path) -> tuple[dict[str, Any], list[str]]:
    if os.name == "nt":
        return _collect_windows_metrics()
    return (
        {},
        [
            "process_disk_attribution_not_implemented_for_platform",
            "storage_health_probe_not_implemented_for_platform",
        ],
    )


def default_guardian_probes() -> list[ProbeDefinition]:
    return [
        ProbeDefinition("filesystem_capacity", _collect_capacity_metrics, timeout_seconds=5),
        ProbeDefinition("platform_storage", _collect_platform_storage_metrics, timeout_seconds=20),
    ]


def run_probe_dag(
    probes: list[ProbeDefinition],
    *,
    target_path: str | Path | None = None,
    max_workers: int = 4,
) -> dict[str, Any]:
    if not probes:
        return {"metrics": {}, "capability_gaps": ["no_guardian_probes_configured"], "probe_results": []}
    ids = [probe.id for probe in probes]
    if len(set(ids)) != len(ids):
        raise ValueError("guardian probe ids must be unique")
    path = Path(target_path or Path.cwd())
    worker_count = max(1, min(int(max_workers), len(probes)))
    executor = ThreadPoolExecutor(max_workers=worker_count, thread_name_prefix="guardian-probe")
    submitted: dict[Any, tuple[ProbeDefinition, float]] = {
        executor.submit(probe.collector, path): (probe, time.monotonic())
        for probe in probes
    }
    pending = set(submitted)
    results_by_id: dict[str, dict[str, Any]] = {}
    metrics: dict[str, Any] = {}
    capability_gaps: list[str] = []
    try:
        while pending:
            now = time.monotonic()
            expired = [
                future
                for future in pending
                if now - submitted[future][1] >= submitted[future][0].timeout_seconds
            ]
            for future in expired:
                pending.remove(future)
                probe, started = submitted[future]
                future.cancel()
                gap = f"probe_timeout:{probe.id}"
                capability_gaps.append(gap)
                results_by_id[probe.id] = {
                    "probe_id": probe.id,
                    "status": "timed_out",
                    "duration_ms": round((now - started) * 1000, 3),
                    "metric_keys": [],
                    "capability_gaps": [gap],
                }
            if not pending:
                break
            now = time.monotonic()
            nearest_deadline = min(
                max(0.0, submitted[future][0].timeout_seconds - (now - submitted[future][1]))
                for future in pending
            )
            done, _ = wait(pending, timeout=nearest_deadline, return_when=FIRST_COMPLETED)
            for future in done:
                pending.remove(future)
                probe, started = submitted[future]
                probe_gaps: list[str] = []
                probe_metrics: dict[str, Any] = {}
                status = "ok"
                try:
                    raw_metrics, raw_gaps = future.result()
                    if not isinstance(raw_metrics, dict) or not isinstance(raw_gaps, list):
                        raise TypeError("probe must return (dict metrics, list capability_gaps)")
                    probe_metrics = raw_metrics
                    probe_gaps = [str(item) for item in raw_gaps]
                    if probe_gaps:
                        status = "partial" if probe_metrics else "unavailable"
                except Exception as exc:
                    status = "failed"
                    probe_gaps = [f"probe_failed:{probe.id}:{type(exc).__name__}"]
                for key, value in probe_metrics.items():
                    if key in metrics:
                        collision = f"probe_metric_collision:{key}:{probe.id}"
                        probe_gaps.append(collision)
                        continue
                    metrics[key] = value
                capability_gaps.extend(probe_gaps)
                results_by_id[probe.id] = {
                    "probe_id": probe.id,
                    "status": status,
                    "duration_ms": round((time.monotonic() - started) * 1000, 3),
                    "metric_keys": sorted(probe_metrics),
                    "capability_gaps": probe_gaps,
                }
    finally:
        executor.shutdown(wait=False, cancel_futures=True)
    return {
        "metrics": metrics,
        "capability_gaps": list(dict.fromkeys(capability_gaps)),
        "probe_results": [results_by_id[probe.id] for probe in probes if probe.id in results_by_id],
    }


def collect_guardian_observation(
    target_path: str | Path | None = None,
    *,
    probes: list[ProbeDefinition] | None = None,
    max_workers: int = 4,
) -> GuardianObservation:
    collected_at = utc_now()
    result = run_probe_dag(
        probes or default_guardian_probes(),
        target_path=target_path,
        max_workers=max_workers,
    )
    return GuardianObservation(
        id=f"gobs-{uuid.uuid4().hex}",
        host_id=_local_host_id(),
        source="local_read_only_probe",
        collected_at=collected_at,
        metrics=result["metrics"],
        capability_gaps=result["capability_gaps"],
        probe_results=result["probe_results"],
    )


def observation_from_mapping(payload: dict[str, Any]) -> GuardianObservation:
    return GuardianObservation(
        id=str(payload.get("id") or f"gobs-{uuid.uuid4().hex}"),
        host_id=str(payload.get("host_id") or _local_host_id()),
        source=str(payload.get("source") or "provided_observation"),
        collected_at=str(payload.get("collected_at") or utc_now()),
        metrics=dict(payload.get("metrics") or {}),
        capability_gaps=[str(item) for item in payload.get("capability_gaps") or []],
        probe_results=[
            dict(item)
            for item in payload.get("probe_results") or []
            if isinstance(item, dict)
        ],
    )


def save_guardian_observation(observation: GuardianObservation) -> dict[str, Any]:
    payload = asdict(observation)
    with ensure_db(connect()) as conn:
        conn.execute(
            """
            INSERT INTO guardian_observations (
                id, host_id, source, collected_at, metrics_json,
                capability_gaps_json, probe_results_json, created_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                observation.id,
                observation.host_id,
                observation.source,
                observation.collected_at,
                json.dumps(observation.metrics, ensure_ascii=False),
                json.dumps(observation.capability_gaps, ensure_ascii=False),
                json.dumps(observation.probe_results, ensure_ascii=False),
                utc_now(),
            ),
        )
        conn.commit()
    return payload


def list_guardian_observations(host_id: str, limit: int = 24) -> list[dict[str, Any]]:
    safe_limit = max(1, min(int(limit), 500))
    with ensure_db(connect()) as conn:
        rows = conn.execute(
            """
            SELECT * FROM guardian_observations
            WHERE host_id = ?
            ORDER BY collected_at DESC
            LIMIT ?
            """,
            (host_id, safe_limit),
        ).fetchall()
    observations: list[dict[str, Any]] = []
    for row in reversed(rows):
        observations.append(
            {
                "id": row["id"],
                "host_id": row["host_id"],
                "source": row["source"],
                "collected_at": row["collected_at"],
                "metrics": json.loads(row["metrics_json"]),
                "capability_gaps": json.loads(row["capability_gaps_json"]),
                "probe_results": json.loads(row["probe_results_json"]),
            }
        )
    return observations


def _top_writer(metrics: dict[str, Any]) -> dict[str, Any]:
    writer = metrics.get("top_writer")
    return writer if isinstance(writer, dict) else {}


def evaluate_guardian_observations(
    observations: list[dict[str, Any]],
    policy: dict[str, Any] | None = None,
) -> list[dict[str, Any]]:
    if not observations:
        return []
    effective = {**DEFAULT_POLICY, **(policy or {})}
    ordered = sorted(observations, key=lambda item: _parse_time(str(item["collected_at"])))
    current = ordered[-1]
    metrics = dict(current.get("metrics") or {})
    findings: list[dict[str, Any]] = []

    physical_disks = metrics.get("physical_disks") or []
    if isinstance(physical_disks, dict):
        physical_disks = [physical_disks]
    unhealthy = [
        disk
        for disk in physical_disks
        if isinstance(disk, dict)
        and str(disk.get("HealthStatus", disk.get("health_status", ""))).lower()
        not in {"", "healthy", "unknown"}
    ]
    if unhealthy:
        findings.append(
            {
                "risk_type": "storage_health_degraded",
                "risk_class": "irreversible",
                "severity": "critical",
                "status": "confirmed",
                "confidence": 0.98,
                "title": "存储设备健康状态异常",
                "summary": "设备报告了非 Healthy 的存储健康状态，应优先备份并诊断。",
                "subject": ",".join(
                    str(item.get("FriendlyName", item.get("friendly_name", "disk"))) for item in unhealthy
                ),
                "evidence": [{"physical_disks": unhealthy, "collected_at": current["collected_at"]}],
            }
        )

    free_ratio = _safe_float(metrics.get("disk_free_ratio"))
    if free_ratio is not None and free_ratio <= float(effective["low_disk_free_ratio"]):
        critical = free_ratio <= float(effective["critical_disk_free_ratio"])
        findings.append(
            {
                "risk_type": "disk_space_critically_low" if critical else "disk_space_low",
                "risk_class": "common_high_risk" if critical else "common",
                "severity": "critical" if critical else "medium",
                "status": "confirmed",
                "confidence": 1.0,
                "title": "磁盘剩余空间严重不足" if critical else "磁盘剩余空间不足",
                "summary": f"当前磁盘可用空间比例为 {free_ratio:.2%}。",
                "subject": str(metrics.get("target_path_anchor") or "disk"),
                "evidence": [
                    {
                        "disk_free_bytes": metrics.get("disk_free_bytes"),
                        "disk_capacity_bytes": metrics.get("disk_capacity_bytes"),
                        "disk_free_ratio": free_ratio,
                        "collected_at": current["collected_at"],
                    }
                ],
            }
        )

    if len(ordered) >= 2:
        first = ordered[0]
        elapsed = (_parse_time(str(current["collected_at"])) - _parse_time(str(first["collected_at"]))).total_seconds()
        first_free = _safe_float((first.get("metrics") or {}).get("disk_free_bytes"))
        current_free = _safe_float(metrics.get("disk_free_bytes"))
        if elapsed > 0 and first_free is not None and current_free is not None and current_free < first_free:
            drain_per_second = (first_free - current_free) / elapsed
            hours_remaining = current_free / drain_per_second / 3600 if drain_per_second > 0 else None
            if hours_remaining is not None and hours_remaining <= float(effective["space_exhaustion_hours"]):
                findings.append(
                    {
                        "risk_type": "disk_space_exhaustion_imminent",
                        "risk_class": "common_high_risk",
                        "severity": "critical",
                        "status": "confirmed",
                        "confidence": min(0.99, 0.65 + min(len(ordered), 6) * 0.05),
                        "title": "磁盘空间正在快速耗尽",
                        "summary": f"按当前下降速度估算，约 {hours_remaining:.2f} 小时后磁盘可能写满。",
                        "subject": str(metrics.get("target_path_anchor") or "disk"),
                        "evidence": [
                            {
                                "window_seconds": elapsed,
                                "free_bytes_before": first_free,
                                "free_bytes_after": current_free,
                                "drain_bytes_per_second": drain_per_second,
                                "estimated_hours_remaining": hours_remaining,
                            }
                        ],
                    }
                )

    minimum_samples = max(2, int(effective["sustained_write_min_samples"]))
    recent = ordered[-minimum_samples:]
    threshold = float(effective["sustained_write_bytes_per_sec"])
    write_rates = [
        _safe_float((item.get("metrics") or {}).get("disk_write_bytes_per_sec"))
        for item in recent
    ]
    if len(recent) >= minimum_samples and all(rate is not None and rate >= threshold for rate in write_rates):
        writer = _top_writer(metrics)
        process_name = str(writer.get("process_name") or "unknown-process")
        findings.append(
            {
                "risk_type": "sustained_disk_write",
                "risk_class": "irreversible",
                "severity": "high",
                "status": "confirmed",
                "confidence": min(0.97, 0.70 + minimum_samples * 0.06),
                "title": "检测到持续高强度磁盘写入",
                "summary": f"磁盘写入连续 {minimum_samples} 次采样超过阈值，当前主要写入进程为 {process_name}。",
                "subject": process_name,
                "evidence": [
                    {
                        "sample_count": minimum_samples,
                        "write_rates_bytes_per_sec": write_rates,
                        "threshold_bytes_per_sec": threshold,
                        "top_writer": writer,
                        "first_sample_at": recent[0]["collected_at"],
                        "last_sample_at": recent[-1]["collected_at"],
                    }
                ],
            }
        )

    return sorted(
        findings,
        key=lambda item: (
            RISK_CLASS_ORDER.get(str(item["risk_class"]), 99),
            SEVERITY_ORDER.get(str(item["severity"]), 99),
            -float(item.get("confidence", 0)),
        ),
    )


def _incident_fingerprint(host_id: str, finding: dict[str, Any]) -> str:
    material = "|".join(
        [
            host_id,
            str(finding.get("risk_type", "")),
            str(finding.get("subject", "")),
        ]
    )
    return hashlib.sha256(material.encode("utf-8")).hexdigest()[:24]


def _match_workflows(finding: dict[str, Any]) -> list[str]:
    try:
        from .repository import find_matches, load_cases

        text = " ".join(
            [
                str(finding.get("risk_type", "")),
                str(finding.get("title", "")),
                str(finding.get("summary", "")),
                json.dumps(finding.get("evidence") or [], ensure_ascii=False),
            ]
        )
        matches = find_matches(Query(text=text, environment=Environment(os=platform.system()), limit=3), load_cases())
    except Exception:
        return []
    return list(dict.fromkeys(workflow_id for match in matches for workflow_id in match.case.workflow_ids))


def upsert_guardian_incident(host_id: str, finding: dict[str, Any]) -> dict[str, Any]:
    now = utc_now()
    fingerprint = _incident_fingerprint(host_id, finding)
    workflow_ids = _match_workflows(finding)
    with ensure_db(connect()) as conn:
        existing = conn.execute(
            """
            SELECT * FROM guardian_incidents
            WHERE host_id = ? AND fingerprint = ?
              AND status NOT IN ('resolved', 'dismissed')
            LIMIT 1
            """,
            (host_id, fingerprint),
        ).fetchone()
        if existing:
            incident_id = existing["id"]
            occurrence_count = int(existing["occurrence_count"]) + 1
            merged_workflows = sorted(set(json.loads(existing["workflow_ids_json"])) | set(workflow_ids))
            conn.execute(
                """
                UPDATE guardian_incidents
                SET severity = ?, status = ?, confidence = ?, title = ?, summary = ?,
                    evidence_json = ?, workflow_ids_json = ?, last_seen_at = ?,
                    occurrence_count = ?, updated_at = ?
                WHERE id = ?
                """,
                (
                    finding["severity"],
                    finding["status"],
                    float(finding["confidence"]),
                    finding["title"],
                    finding["summary"],
                    json.dumps(finding.get("evidence") or [], ensure_ascii=False),
                    json.dumps(merged_workflows, ensure_ascii=False),
                    now,
                    occurrence_count,
                    now,
                    incident_id,
                ),
            )
        else:
            previous = conn.execute(
                """
                SELECT * FROM guardian_incidents
                WHERE host_id = ? AND fingerprint = ?
                ORDER BY last_seen_at DESC
                LIMIT 1
                """,
                (host_id, fingerprint),
            ).fetchone()
            base_risk_class = str(finding["risk_class"])
            recurrence_count = 0
            previous_incident_id = None
            effective_risk_class = base_risk_class
            if previous and previous["status"] == "resolved":
                previous_incident_id = previous["id"]
                recurrence_count = int(previous["recurrence_count"] or 0) + 1
                if base_risk_class == "common":
                    effective_risk_class = "recurring"
            incident_id = f"ginc-{uuid.uuid4().hex}"
            occurrence_count = 1
            merged_workflows = workflow_ids
            conn.execute(
                """
                INSERT INTO guardian_incidents (
                    id, fingerprint, host_id, risk_type, risk_class, base_risk_class, severity,
                    status, confidence, title, summary, evidence_json,
                    workflow_ids_json, first_seen_at, last_seen_at,
                    occurrence_count, recurrence_count, previous_incident_id,
                    created_at, updated_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    incident_id,
                    fingerprint,
                    host_id,
                    finding["risk_type"],
                    effective_risk_class,
                    base_risk_class,
                    finding["severity"],
                    finding["status"],
                    float(finding["confidence"]),
                    finding["title"],
                    finding["summary"],
                    json.dumps(finding.get("evidence") or [], ensure_ascii=False),
                    json.dumps(merged_workflows, ensure_ascii=False),
                    now,
                    now,
                    occurrence_count,
                    recurrence_count,
                    previous_incident_id,
                    now,
                    now,
                ),
            )
        conn.commit()
    incident = get_guardian_incident(incident_id)
    if not incident:
        raise RuntimeError("guardian incident was not persisted")
    return incident


def _incident_from_row(row: Any) -> dict[str, Any]:
    return asdict(
        RiskIncident(
            id=row["id"],
            fingerprint=row["fingerprint"],
            host_id=row["host_id"],
            risk_type=row["risk_type"],
            risk_class=row["risk_class"],
            base_risk_class=row["base_risk_class"],
            severity=row["severity"],
            status=row["status"],
            confidence=float(row["confidence"]),
            title=row["title"],
            summary=row["summary"],
            evidence=json.loads(row["evidence_json"]),
            workflow_ids=json.loads(row["workflow_ids_json"]),
            first_seen_at=row["first_seen_at"],
            last_seen_at=row["last_seen_at"],
            occurrence_count=int(row["occurrence_count"]),
            recurrence_count=int(row["recurrence_count"]),
            previous_incident_id=row["previous_incident_id"],
        )
    )


def list_guardian_incidents(
    *,
    status: str | None = None,
    risk_class: str | None = None,
    limit: int = 100,
) -> list[dict[str, Any]]:
    clauses: list[str] = []
    params: list[Any] = []
    if status:
        clauses.append("status = ?")
        params.append(status)
    if risk_class:
        if risk_class not in RISK_CLASS_ORDER:
            raise ValueError(f"unknown guardian risk_class: {risk_class}")
        clauses.append("risk_class = ?")
        params.append(risk_class)
    where = f"WHERE {' AND '.join(clauses)}" if clauses else ""
    safe_limit = max(1, min(int(limit), 500))
    params.append(safe_limit)
    with ensure_db(connect()) as conn:
        rows = conn.execute(
            f"""
            SELECT * FROM guardian_incidents
            {where}
            ORDER BY
                CASE risk_class
                    WHEN 'irreversible' THEN 0
                    WHEN 'common_high_risk' THEN 1
                    WHEN 'recurring' THEN 2
                    WHEN 'common' THEN 3
                    ELSE 99
                END,
                CASE severity
                    WHEN 'critical' THEN 0
                    WHEN 'high' THEN 1
                    WHEN 'medium' THEN 2
                    WHEN 'low' THEN 3
                    ELSE 99
                END,
                confidence DESC,
                last_seen_at DESC
            LIMIT ?
            """,
            tuple(params),
        ).fetchall()
    return [_incident_from_row(row) for row in rows]


def get_guardian_incident(incident_id: str) -> dict[str, Any] | None:
    with ensure_db(connect()) as conn:
        row = conn.execute("SELECT * FROM guardian_incidents WHERE id = ?", (incident_id,)).fetchone()
    return _incident_from_row(row) if row else None


def _workflow_link_from_row(row: Any) -> dict[str, Any]:
    return {
        "id": row["id"],
        "incident_id": row["incident_id"],
        "workflow_id": row["workflow_id"],
        "workflow_version": int(row["workflow_version"]),
        "workflow_version_id": row["workflow_version_id"],
        "execution_report_id": row["execution_report_id"],
        "role": row["role"],
        "verification_status": row["verification_status"],
        "linked_at": row["linked_at"],
        "verified_at": row["verified_at"],
    }


def list_guardian_incident_workflow_links(incident_id: str) -> list[dict[str, Any]]:
    with ensure_db(connect()) as conn:
        rows = conn.execute(
            """
            SELECT * FROM guardian_incident_workflow_links
            WHERE incident_id = ?
            ORDER BY linked_at DESC, id DESC
            """,
            (incident_id,),
        ).fetchall()
    return [_workflow_link_from_row(row) for row in rows]


def link_guardian_incident_workflow(
    incident_id: str,
    *,
    workflow_id: str,
    execution_report_id: str | None = None,
    role: str = "remediation",
) -> dict[str, Any] | None:
    normalized_role = str(role).strip().casefold().replace("-", "_")
    if normalized_role not in {"investigation", "remediation"}:
        raise ValueError("guardian workflow link role must be investigation or remediation")
    now = utc_now()
    with ensure_db(connect()) as conn:
        incident = conn.execute(
            "SELECT id FROM guardian_incidents WHERE id = ?",
            (incident_id,),
        ).fetchone()
        if not incident:
            return None
        workflow = conn.execute(
            "SELECT version FROM workflow_graphs WHERE id = ?",
            (workflow_id,),
        ).fetchone()
        if not workflow:
            raise ValueError("guardian workflow link references an unknown workflow")
        workflow_version = int(workflow["version"])
        workflow_version_id: str | None = None
        report_id = str(execution_report_id).strip() if execution_report_id else None
        if report_id:
            report = conn.execute(
                """
                SELECT workflow_id, workflow_version, workflow_version_id
                FROM execution_reports
                WHERE id = ?
                """,
                (report_id,),
            ).fetchone()
            if not report:
                raise ValueError("guardian workflow link references an unknown execution report")
            if report["workflow_id"] != workflow_id:
                raise ValueError("execution report workflow does not match guardian workflow link")
            if report["workflow_version"] is None:
                raise ValueError("execution report predates workflow version capture and cannot prove a version")
            workflow_version = int(report["workflow_version"])
            workflow_version_id = report["workflow_version_id"]
        else:
            version_row = conn.execute(
                """
                SELECT id FROM workflow_versions
                WHERE workflow_id = ? AND version = ?
                ORDER BY created_at DESC
                LIMIT 1
                """,
                (workflow_id, workflow_version),
            ).fetchone()
            workflow_version_id = version_row["id"] if version_row else None
        source_material = {
            "incident_id": incident_id,
            "workflow_id": workflow_id,
            "workflow_version": workflow_version,
            "execution_report_id": report_id,
            "role": normalized_role,
        }
        source_digest = hashlib.sha256(
            json.dumps(source_material, sort_keys=True, separators=(",", ":")).encode("utf-8")
        ).hexdigest()
        existing = conn.execute(
            "SELECT * FROM guardian_incident_workflow_links WHERE source_digest = ?",
            (source_digest,),
        ).fetchone()
        if existing:
            return _workflow_link_from_row(existing)
        link_id = f"giwl-{uuid.uuid4().hex}"
        conn.execute(
            """
            INSERT INTO guardian_incident_workflow_links(
                id, source_digest, incident_id, workflow_id, workflow_version,
                workflow_version_id, execution_report_id, role,
                verification_status, linked_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, 'linked', ?)
            """,
            (
                link_id,
                source_digest,
                incident_id,
                workflow_id,
                workflow_version,
                workflow_version_id,
                report_id,
                normalized_role,
                now,
            ),
        )
        conn.commit()
        row = conn.execute(
            "SELECT * FROM guardian_incident_workflow_links WHERE id = ?",
            (link_id,),
        ).fetchone()
    return _workflow_link_from_row(row)


def transition_guardian_incident(
    incident_id: str,
    *,
    status: str,
    evidence: list[dict[str, Any]] | None = None,
    workflow_link_id: str | None = None,
) -> dict[str, Any] | None:
    allowed = ACTIVE_INCIDENT_STATUSES | {"resolved", "dismissed"}
    if status not in allowed:
        raise ValueError(f"unknown guardian incident status: {status}")
    if status == "resolved" and not evidence:
        raise ValueError("resolved guardian incident requires verification evidence")
    if workflow_link_id and status != "resolved":
        raise ValueError("workflow_link_id can only be verified while resolving an incident")
    with ensure_db(connect()) as conn:
        row = conn.execute("SELECT * FROM guardian_incidents WHERE id = ?", (incident_id,)).fetchone()
        if not row:
            return None
        merged_evidence = json.loads(row["evidence_json"])
        if evidence:
            merged_evidence.extend(evidence)
        now = utc_now()
        if workflow_link_id:
            workflow_link = conn.execute(
                """
                SELECT links.id, links.role, links.execution_report_id,
                       reports.status AS report_status,
                       reports.evidence_check_json
                FROM guardian_incident_workflow_links links
                LEFT JOIN execution_reports reports ON reports.id = links.execution_report_id
                WHERE links.id = ? AND links.incident_id = ?
                """,
                (workflow_link_id, incident_id),
            ).fetchone()
            if not workflow_link:
                raise ValueError("guardian workflow link does not belong to this incident")
            if workflow_link["role"] != "remediation":
                raise ValueError("only remediation workflow links can prove resolution")
            if not workflow_link["execution_report_id"]:
                raise ValueError("verified remediation requires a version-captured execution report")
            evidence_check = json.loads(workflow_link["evidence_check_json"] or "{}")
            if workflow_link["report_status"] != "success" or not evidence_check.get("valid"):
                raise ValueError("verified remediation requires a successful execution report with valid evidence")
            existing_verified = conn.execute(
                """
                SELECT id FROM guardian_incident_workflow_links
                WHERE incident_id = ? AND verification_status = 'verified_resolved' AND id != ?
                LIMIT 1
                """,
                (incident_id, workflow_link_id),
            ).fetchone()
            if existing_verified:
                raise ValueError("guardian incident already has a verified resolution workflow version")
            conn.execute(
                """
                UPDATE guardian_incident_workflow_links
                SET verification_status = 'verified_resolved', verified_at = ?
                WHERE id = ?
                """,
                (now, workflow_link_id),
            )
        conn.execute(
            """
            UPDATE guardian_incidents
            SET status = ?, evidence_json = ?, updated_at = ?
            WHERE id = ?
            """,
            (status, json.dumps(merged_evidence, ensure_ascii=False), now, incident_id),
        )
        conn.commit()
    return get_guardian_incident(incident_id)


def run_guardian_check(
    *,
    observation: GuardianObservation | dict[str, Any] | None = None,
    target_path: str | Path | None = None,
    policy: dict[str, Any] | None = None,
) -> dict[str, Any]:
    current = (
        collect_guardian_observation(target_path)
        if observation is None
        else observation
        if isinstance(observation, GuardianObservation)
        else observation_from_mapping(observation)
    )
    saved = save_guardian_observation(current)
    effective = {**DEFAULT_POLICY, **(policy or {})}
    history = list_guardian_observations(current.host_id, limit=int(effective["history_limit"]))
    findings = evaluate_guardian_observations(history, effective)
    incidents = [upsert_guardian_incident(current.host_id, finding) for finding in findings]
    return {
        "mode": "observe_only",
        "priority_policy": ["irreversible", "common_high_risk", "recurring", "common"],
        "observation": saved,
        "findings": findings,
        "incidents": incidents,
        "automatic_system_changes": False,
    }
