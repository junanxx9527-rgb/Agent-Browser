from __future__ import annotations

import os
import json
import sqlite3
import tempfile
import threading
import time
import unittest
import urllib.error
import urllib.request
from dataclasses import replace
from datetime import datetime, timedelta, timezone
from pathlib import Path

from agent_browser.cli import build_parser
from agent_browser.auth import create_api_key
from agent_browser.client import AgentBrowserClient
from agent_browser.database import connect, ensure_db
from agent_browser.guardian import (
    ProbeDefinition,
    evaluate_guardian_observations,
    link_guardian_incident_workflow,
    list_guardian_incidents,
    list_guardian_incident_workflow_links,
    run_probe_dag,
    run_guardian_check,
    transition_guardian_incident,
    upsert_guardian_incident,
)
from agent_browser.mcp_server import LocalAgentBrowserBackend, McpDispatcher
from agent_browser import server as server_module
from agent_browser.guardian_analytics import (
    build_guardian_calibration_report,
    create_guardian_screening_outcome,
    create_shadow_guardian_analysis,
    guardian_screening_outcome_calibration,
    guardian_workflow_version_recurrence_stats,
    list_guardian_commonness_assessments,
    list_guardian_screening_recommendations,
    list_guardian_screening_outcomes,
    validate_guardian_screening_outcome_aggregate,
)
from agent_browser.guardian_protocol import (
    create_guardian_screening_envelope,
    evaluate_guardian_shadow_eligibility,
    guardian_signing_status,
    verify_guardian_screening_envelope,
)
from agent_browser.repository import create_execution_report, get_workflow
from agent_browser.prevalence import (
    assess_problem_commonness,
    assess_problem_commonness_from_aggregate,
    build_screening_recommendation,
    rank_screening_recommendations,
    validate_commonness_aggregate,
    wilson_score_interval,
)


class GuardianTests(unittest.TestCase):
    def setUp(self) -> None:
        self._previous_db_path = os.environ.get("AGENT_BROWSER_DB_PATH")
        self._tmp = tempfile.TemporaryDirectory()
        os.environ["AGENT_BROWSER_DB_PATH"] = str(Path(self._tmp.name) / "guardian-test.sqlite3")

    def tearDown(self) -> None:
        if self._previous_db_path is None:
            os.environ.pop("AGENT_BROWSER_DB_PATH", None)
        else:
            os.environ["AGENT_BROWSER_DB_PATH"] = self._previous_db_path
        self._tmp.cleanup()

    def _observation(
        self,
        *,
        host_id: str,
        collected_at: datetime,
        write_rate: int = 0,
        free_bytes: int = 500,
        free_ratio: float = 0.5,
        physical_disks: list[dict] | None = None,
    ) -> dict:
        return {
            "host_id": host_id,
            "source": "synthetic_test",
            "collected_at": collected_at.isoformat(),
            "metrics": {
                "target_path_anchor": "T:\\",
                "disk_capacity_bytes": 1000,
                "disk_free_bytes": free_bytes,
                "disk_free_ratio": free_ratio,
                "disk_write_bytes_per_sec": write_rate,
                "top_writer": {
                    "process_name": "writer.exe",
                    "pid": 42,
                    "write_bytes_per_sec": write_rate,
                },
                "physical_disks": physical_disks or [],
            },
        }

    def _aggregate(self) -> dict:
        return {
            "schema_version": "guardian.commonness-aggregate.v1",
            "problem_id": "problem-storage-write",
            "risk_class": "irreversible",
            "cohort": {
                "id": "windows-11-agent-v2",
                "selector": {
                    "os": "Windows",
                    "agent_version": "2.x",
                    "storage": "ssd",
                },
            },
            "window": {
                "start": "2026-07-01T00:00:00+00:00",
                "end": "2026-07-31T00:00:00+00:00",
            },
            "eligible_subject_count": 100,
            "deduplicated_affected_subject_count": 12,
            "channel_counts": {
                "guardian_incident": 8,
                "workflow_invocation": 9,
            },
            "previous_window": {
                "eligible_subject_count": 100,
                "deduplicated_affected_subject_count": 3,
            },
            "recurrence": {
                "resolved_episode_count": 10,
                "recurring_episode_count": 2,
            },
        }

    def _outcome_payload(
        self,
        recommendation_id: str,
        *,
        evaluation_id: str = "evaluation-1",
        start: str = "2026-07-01T00:00:00+00:00",
        end: str = "2026-07-02T00:00:00+00:00",
        source_type: str = "human_review",
        selection_method: str = "random_cohort",
        counts: dict | None = None,
    ) -> dict:
        return {
            "schema_version": "guardian.screening-outcome-aggregate.v1",
            "evaluation_id": evaluation_id,
            "recommendation_id": recommendation_id,
            "cohort_id": "windows-11-agent-v2",
            "window": {"start": start, "end": end},
            "evidence_source": {
                "type": source_type,
                "selection_method": selection_method,
                "reviewer_count": 2,
                "consent_scope": "team_aggregate",
            },
            "counts": counts or {
                "screened_subject_count": 400,
                "true_positive_count": 100,
                "false_positive_count": 2,
                "true_negative_count": 298,
                "false_negative_count": 0,
                "inconclusive_count": 0,
            },
        }

    def _create_gray_candidate_recommendation(self, detector_id: str = "signed-storage-check") -> str:
        analysis = create_shadow_guardian_analysis(
            {
                "aggregate": self._aggregate(),
                "detector": {"id": detector_id, "version": "1.0", "read_only": True},
            }
        )
        recommendation_id = analysis["screening_recommendation"]["id"]
        for index, source_type in enumerate(
            ["human_review", "external_audit", "human_review"],
            start=1,
        ):
            create_guardian_screening_outcome(
                self._outcome_payload(
                    recommendation_id,
                    evaluation_id=f"{detector_id}-{index}",
                    start=f"2026-07-0{index}T00:00:00+00:00",
                    end=f"2026-07-0{index + 1}T00:00:00+00:00",
                    source_type=source_type,
                    selection_method="random_cohort" if index != 2 else "stratified_cohort",
                )
            )
        return recommendation_id

    def test_old_database_adds_columns_before_dependent_indexes(self) -> None:
        db_path = Path(os.environ["AGENT_BROWSER_DB_PATH"])
        raw = sqlite3.connect(db_path)
        try:
            raw.execute(
                """
                CREATE TABLE resolution_contributions (
                    id TEXT PRIMARY KEY,
                    bundle_version TEXT NOT NULL,
                    contribution_type TEXT NOT NULL,
                    title TEXT NOT NULL,
                    status TEXT NOT NULL,
                    digest TEXT NOT NULL UNIQUE,
                    bundle_json TEXT NOT NULL,
                    validation_json TEXT NOT NULL,
                    preview_json TEXT NOT NULL,
                    linked_object_type TEXT,
                    linked_object_id TEXT,
                    owner_id TEXT,
                    visibility TEXT NOT NULL DEFAULT 'local',
                    team_id TEXT,
                    reviewer TEXT,
                    review_notes TEXT,
                    reviewed_at TEXT,
                    published_at TEXT,
                    last_verified_at TEXT,
                    supersedes_id TEXT,
                    source_type TEXT NOT NULL DEFAULT 'agent',
                    created_at TEXT NOT NULL,
                    updated_at TEXT NOT NULL
                )
                """
            )
            raw.commit()
        finally:
            raw.close()
        with ensure_db(connect()) as conn:
            columns = {
                row["name"]
                for row in conn.execute("PRAGMA table_info(resolution_contributions)").fetchall()
            }
            indexes = {
                row["name"]
                for row in conn.execute("PRAGMA index_list(resolution_contributions)").fetchall()
            }
        self.assertIn("semantic_fingerprint", columns)
        self.assertIn("idx_resolution_contributions_semantic_fingerprint", indexes)

    def test_one_observation_fans_out_to_all_matching_risk_rules(self) -> None:
        now = datetime(2026, 7, 23, tzinfo=timezone.utc)
        observations = [
            self._observation(
                host_id="fanout-host",
                collected_at=now + timedelta(minutes=index),
                write_rate=100,
                free_bytes=10 - index,
                free_ratio=0.01,
                physical_disks=[{"FriendlyName": "Test SSD", "HealthStatus": "Warning"}],
            )
            for index in range(3)
        ]
        findings = evaluate_guardian_observations(
            observations,
            {
                "sustained_write_bytes_per_sec": 50,
                "sustained_write_min_samples": 3,
                "space_exhaustion_hours": 4,
            },
        )
        risk_types = {finding["risk_type"] for finding in findings}
        self.assertIn("storage_health_degraded", risk_types)
        self.assertIn("disk_space_critically_low", risk_types)
        self.assertIn("disk_space_exhaustion_imminent", risk_types)
        self.assertIn("sustained_disk_write", risk_types)

    def test_probe_dag_runs_independent_probes_in_parallel_and_merges_snapshot(self) -> None:
        barrier = threading.Barrier(2)

        def first_probe(_: Path) -> tuple[dict, list[str]]:
            barrier.wait(timeout=1)
            return {"first_metric": 1, "shared_observation": "first"}, []

        def second_probe(_: Path) -> tuple[dict, list[str]]:
            barrier.wait(timeout=1)
            return {"second_metric": 2}, []

        result = run_probe_dag(
            [
                ProbeDefinition("first", first_probe, timeout_seconds=1),
                ProbeDefinition("second", second_probe, timeout_seconds=1),
            ],
            target_path=self._tmp.name,
            max_workers=2,
        )
        self.assertEqual(1, result["metrics"]["first_metric"])
        self.assertEqual(2, result["metrics"]["second_metric"])
        self.assertEqual(["first", "second"], [item["probe_id"] for item in result["probe_results"]])
        self.assertTrue(all(item["status"] == "ok" for item in result["probe_results"]))

    def test_probe_failure_and_timeout_do_not_block_other_results(self) -> None:
        def good_probe(_: Path) -> tuple[dict, list[str]]:
            return {"usable_metric": 7}, []

        def failed_probe(_: Path) -> tuple[dict, list[str]]:
            raise RuntimeError("synthetic failure")

        def slow_probe(_: Path) -> tuple[dict, list[str]]:
            time.sleep(0.08)
            return {"late_metric": 9}, []

        started = time.monotonic()
        result = run_probe_dag(
            [
                ProbeDefinition("good", good_probe, timeout_seconds=1),
                ProbeDefinition("failed", failed_probe, timeout_seconds=1),
                ProbeDefinition("slow", slow_probe, timeout_seconds=0.01),
            ],
            target_path=self._tmp.name,
            max_workers=3,
        )
        elapsed = time.monotonic() - started
        self.assertEqual(7, result["metrics"]["usable_metric"])
        self.assertNotIn("late_metric", result["metrics"])
        self.assertLess(elapsed, 0.07)
        statuses = {item["probe_id"]: item["status"] for item in result["probe_results"]}
        self.assertEqual("ok", statuses["good"])
        self.assertEqual("failed", statuses["failed"])
        self.assertEqual("timed_out", statuses["slow"])

    def test_guardian_requires_sustained_samples_before_write_incident(self) -> None:
        now = datetime(2026, 7, 23, tzinfo=timezone.utc)
        policy = {
            "sustained_write_bytes_per_sec": 50,
            "sustained_write_min_samples": 3,
            "space_exhaustion_hours": 0,
        }
        first = run_guardian_check(
            observation=self._observation(host_id="sustained-host", collected_at=now, write_rate=100),
            policy=policy,
        )
        second = run_guardian_check(
            observation=self._observation(
                host_id="sustained-host",
                collected_at=now + timedelta(minutes=1),
                write_rate=100,
            ),
            policy=policy,
        )
        third = run_guardian_check(
            observation=self._observation(
                host_id="sustained-host",
                collected_at=now + timedelta(minutes=2),
                write_rate=100,
            ),
            policy=policy,
        )
        self.assertEqual([], first["incidents"])
        self.assertEqual([], second["incidents"])
        self.assertEqual("sustained_disk_write", third["incidents"][0]["risk_type"])
        self.assertEqual("observe_only", third["mode"])
        self.assertFalse(third["automatic_system_changes"])

    def test_incident_queue_has_hard_risk_class_priority(self) -> None:
        base = {
            "severity": "critical",
            "status": "confirmed",
            "confidence": 0.9,
            "summary": "test",
            "evidence": [],
        }
        upsert_guardian_incident(
            "priority-host",
            {**base, "risk_type": "common", "risk_class": "common", "title": "Common", "subject": "a"},
        )
        upsert_guardian_incident(
            "priority-host",
            {
                **base,
                "risk_type": "high",
                "risk_class": "common_high_risk",
                "title": "High",
                "subject": "b",
            },
        )
        upsert_guardian_incident(
            "priority-host",
            {
                **base,
                "risk_type": "irreversible",
                "risk_class": "irreversible",
                "title": "Irreversible",
                "subject": "c",
            },
        )
        incidents = list_guardian_incidents()
        self.assertEqual(
            ["irreversible", "common_high_risk", "common"],
            [incident["risk_class"] for incident in incidents],
        )

    def test_repeated_finding_updates_active_incident_instead_of_duplicating(self) -> None:
        finding = {
            "risk_type": "sustained_disk_write",
            "risk_class": "irreversible",
            "severity": "high",
            "status": "confirmed",
            "confidence": 0.9,
            "title": "持续写盘",
            "summary": "test",
            "subject": "writer.exe",
            "evidence": [],
        }
        first = upsert_guardian_incident("dedupe-host", finding)
        second = upsert_guardian_incident("dedupe-host", finding)
        self.assertEqual(first["id"], second["id"])
        self.assertEqual(2, second["occurrence_count"])
        self.assertEqual(1, len(list_guardian_incidents()))

    def test_high_distinct_workflow_usage_is_common_but_screening_is_separate(self) -> None:
        eligible = {f"user-{index}" for index in range(100)}
        workflow_users = {f"user-{index}" for index in range(30)}
        assessment = assess_problem_commonness(
            problem_id="problem-common",
            risk_class="common",
            eligible_subject_ids=eligible,
            affected_subject_ids_by_channel={"workflow_invocation": workflow_users},
        )
        self.assertTrue(assessment["is_common"])
        self.assertEqual("widespread", assessment["state"])
        self.assertEqual(70, assessment["unaffected_subject_count"])
        self.assertEqual(0.3, assessment["affected_ratio"])
        recommendation = build_screening_recommendation(
            assessment,
            detector_id="detector-common",
            detector_version="1.0",
            read_only=True,
        )
        self.assertTrue(recommendation["recommended"])
        self.assertEqual("scheduled", recommendation["intensity"])

    def test_repeated_events_are_deduplicated_by_subject(self) -> None:
        eligible = {f"user-{index}" for index in range(100)}
        assessment = assess_problem_commonness(
            problem_id="problem-repeated",
            risk_class="common",
            eligible_subject_ids=eligible,
            affected_subject_ids_by_channel={
                "workflow_invocation": ["user-1"] * 100,
            },
        )
        self.assertFalse(assessment["is_common"])
        self.assertEqual(1, assessment["affected_subject_count"])
        self.assertEqual("insufficient_data", assessment["state"])

    def test_multiple_independent_channels_can_establish_commonness(self) -> None:
        eligible = {f"user-{index}" for index in range(100)}
        assessment = assess_problem_commonness(
            problem_id="problem-multisignal",
            risk_class="common_high_risk",
            eligible_subject_ids=eligible,
            affected_subject_ids_by_channel={
                "related_query": {f"user-{index}" for index in range(20)},
                "independent_report": {f"user-{index}" for index in range(15, 35)},
            },
        )
        self.assertTrue(assessment["is_common"])
        self.assertEqual(35, assessment["affected_subject_count"])
        self.assertEqual(2, assessment["independent_channel_count"])

    def test_same_raw_ratio_has_different_confidence_by_sample_size(self) -> None:
        small_lower, _ = wilson_score_interval(1, 10)
        medium_lower, _ = wilson_score_interval(10, 100)
        large_lower, _ = wilson_score_interval(1000, 10000)
        self.assertLess(small_lower, medium_lower)
        self.assertLess(medium_lower, large_lower)

        small = assess_problem_commonness(
            problem_id="small",
            risk_class="common",
            eligible_subject_ids={f"s-{index}" for index in range(10)},
            affected_subject_ids_by_channel={"workflow_invocation": {"s-0"}},
        )
        medium = assess_problem_commonness(
            problem_id="medium",
            risk_class="common",
            eligible_subject_ids={f"m-{index}" for index in range(100)},
            affected_subject_ids_by_channel={
                "workflow_invocation": {f"m-{index}" for index in range(10)}
            },
        )
        large = assess_problem_commonness(
            problem_id="large",
            risk_class="common",
            eligible_subject_ids={f"l-{index}" for index in range(10000)},
            affected_subject_ids_by_channel={
                "workflow_invocation": {f"l-{index}" for index in range(1000)}
            },
        )
        self.assertEqual("insufficient_data", small["state"])
        self.assertEqual("common", medium["state"])
        self.assertEqual("widespread", large["state"])

    def test_commonness_bands_are_calibration_policy_not_global_constants(self) -> None:
        eligible = {f"user-{index}" for index in range(100)}
        affected = {f"user-{index}" for index in range(10)}
        default_assessment = assess_problem_commonness(
            problem_id="policy-default",
            risk_class="common",
            eligible_subject_ids=eligible,
            affected_subject_ids_by_channel={"workflow_invocation": affected},
        )
        conservative_assessment = assess_problem_commonness(
            problem_id="policy-conservative",
            risk_class="common",
            eligible_subject_ids=eligible,
            affected_subject_ids_by_channel={"workflow_invocation": affected},
            policy={
                "emerging_lower_bound": 0.01,
                "common_lower_bound": 0.08,
                "widespread_lower_bound": 0.2,
            },
        )
        self.assertEqual("common", default_assessment["state"])
        self.assertEqual("emerging", conservative_assessment["state"])

    def test_assessment_preserves_cohort_metadata_without_subject_ids(self) -> None:
        assessment = assess_problem_commonness(
            problem_id="cohort-problem",
            risk_class="common",
            cohort_id="windows-11-app-v2",
            cohort_selector={"os": "Windows", "app_version": "2.x"},
            window_start="2026-07-01T00:00:00+00:00",
            window_end="2026-07-31T00:00:00+00:00",
            eligible_subject_ids={f"user-{index}" for index in range(100)} | {None, " "},
            affected_subject_ids_by_channel={
                "workflow_invocation": {f"user-{index}" for index in range(10)} | {None, " "}
            },
        )
        self.assertEqual("windows-11-app-v2", assessment["cohort_id"])
        self.assertEqual("Windows", assessment["cohort_selector"]["os"])
        self.assertEqual(100, assessment["eligible_subject_count"])
        self.assertNotIn("eligible_subject_ids", assessment)

    def test_count_only_aggregate_matches_commonness_engine_without_raw_ids(self) -> None:
        aggregate = self._aggregate()
        validation = validate_commonness_aggregate(aggregate)
        self.assertTrue(validation["valid"])
        assessment = assess_problem_commonness_from_aggregate(aggregate)
        self.assertEqual(100, assessment["eligible_subject_count"])
        self.assertEqual(12, assessment["affected_subject_count"])
        self.assertEqual(0.09, assessment["growth_percentage_points"])
        self.assertEqual("common", assessment["state"])
        self.assertNotIn("subject_ids", json.dumps(assessment))

    def test_aggregate_rejects_raw_identity_lists(self) -> None:
        aggregate = self._aggregate()
        aggregate["eligible_subject_ids"] = ["user-1", "user-2"]
        validation = validate_commonness_aggregate(aggregate)
        self.assertFalse(validation["valid"])
        self.assertFalse(validation["privacy_safe_aggregate"])
        with self.assertRaises(ValueError):
            assess_problem_commonness_from_aggregate(aggregate)

        disguised = self._aggregate()
        disguised["cohort"]["selector"]["members"] = ["user-1", "user-2"]
        disguised_validation = validate_commonness_aggregate(disguised)
        self.assertFalse(disguised_validation["valid"])
        self.assertFalse(disguised_validation["privacy_safe_aggregate"])

    def test_shadow_analysis_is_persisted_idempotently_and_never_activated(self) -> None:
        payload = {
            "aggregate": self._aggregate(),
            "detector": {
                "id": "windows-storage-observer",
                "version": "1.0",
                "read_only": True,
                "estimated_cost": "low",
                "cooldown_hours": 168,
            },
        }
        created = create_shadow_guardian_analysis(payload)
        replay = create_shadow_guardian_analysis(payload)
        assessment_record = created["commonness_assessment"]
        recommendation_record = created["screening_recommendation"]
        self.assertFalse(created["idempotent_replay"])
        self.assertTrue(replay["idempotent_replay"])
        self.assertEqual(
            assessment_record["id"],
            replay["commonness_assessment"]["id"],
        )
        self.assertEqual("shadow", assessment_record["mode"])
        self.assertEqual("shadow", recommendation_record["status"])
        self.assertEqual(1, len(list_guardian_commonness_assessments()))
        self.assertEqual(1, len(list_guardian_screening_recommendations()))

    def test_screening_outcome_is_count_only_idempotent_and_immutable_by_evaluation(self) -> None:
        analysis = create_shadow_guardian_analysis(
            {
                "aggregate": self._aggregate(),
                "detector": {"id": "storage-check", "version": "1.0", "read_only": True},
            }
        )
        recommendation_id = analysis["screening_recommendation"]["id"]
        payload = self._outcome_payload(recommendation_id)
        created = create_guardian_screening_outcome(payload)
        replay = create_guardian_screening_outcome(payload)
        self.assertFalse(created["idempotent_replay"])
        self.assertTrue(replay["idempotent_replay"])
        self.assertEqual(1, len(list_guardian_screening_outcomes()))
        conflicting = json.loads(json.dumps(payload))
        conflicting["counts"]["false_positive_count"] = 3
        conflicting["counts"]["true_negative_count"] = 297
        with self.assertRaisesRegex(ValueError, "different outcome content"):
            create_guardian_screening_outcome(conflicting)

    def test_screening_outcome_rejects_identity_lists_and_inconsistent_matrix(self) -> None:
        payload = self._outcome_payload("recommendation")
        payload["user_ids"] = ["user-1"]
        validation = validate_guardian_screening_outcome_aggregate(payload)
        self.assertFalse(validation["valid"])
        self.assertFalse(validation["privacy_safe_aggregate"])
        payload = self._outcome_payload(
            "recommendation",
            counts={
                "screened_subject_count": 10,
                "true_positive_count": 2,
                "false_positive_count": 1,
                "true_negative_count": 5,
                "false_negative_count": 1,
                "inconclusive_count": 0,
            },
        )
        validation = validate_guardian_screening_outcome_aggregate(payload)
        self.assertFalse(validation["valid"])
        self.assertIn(
            "confusion-matrix counts plus inconclusive_count must equal screened_subject_count",
            validation["errors"],
        )

    def test_only_representative_multi_window_evidence_can_reach_human_gray_review(self) -> None:
        analysis = create_shadow_guardian_analysis(
            {
                "aggregate": self._aggregate(),
                "detector": {"id": "storage-check", "version": "1.0", "read_only": True},
            }
        )
        recommendation_id = analysis["screening_recommendation"]["id"]
        create_guardian_screening_outcome(
            self._outcome_payload(
                recommendation_id,
                evaluation_id="biased-perfect",
                selection_method="incident_followup",
            )
        )
        biased = guardian_screening_outcome_calibration()[0]
        self.assertEqual("insufficient_data", biased["readiness_state"])
        self.assertEqual(0, biased["representative_evaluated_count"])
        for index, source_type in enumerate(
            ["human_review", "external_audit", "human_review"],
            start=1,
        ):
            create_guardian_screening_outcome(
                self._outcome_payload(
                    recommendation_id,
                    evaluation_id=f"representative-{index}",
                    start=f"2026-07-0{index}T00:00:00+00:00",
                    end=f"2026-07-0{index + 1}T00:00:00+00:00",
                    source_type=source_type,
                    selection_method="random_cohort" if index != 2 else "stratified_cohort",
                )
            )
        calibrated = guardian_screening_outcome_calibration()[0]
        self.assertEqual("human_gray_review_candidate", calibrated["readiness_state"])
        self.assertTrue(calibrated["eligible_for_human_gray_review"])
        self.assertFalse(calibrated["automatic_activation"])
        self.assertEqual(3, calibrated["representative_window_count"])
        self.assertEqual(2, calibrated["independent_source_type_count"])
        self.assertEqual(0.95, calibrated["thresholds"]["minimum_recall_lower_bound"])

    def test_sufficient_but_low_quality_evidence_is_not_gray_review_ready(self) -> None:
        analysis = create_shadow_guardian_analysis(
            {
                "aggregate": self._aggregate(),
                "detector": {"id": "noisy-check", "version": "1.0", "read_only": True},
            }
        )
        recommendation_id = analysis["screening_recommendation"]["id"]
        poor_counts = {
            "screened_subject_count": 400,
            "true_positive_count": 50,
            "false_positive_count": 50,
            "true_negative_count": 250,
            "false_negative_count": 50,
            "inconclusive_count": 0,
        }
        for index, source_type in enumerate(
            ["human_review", "external_audit", "human_review"],
            start=1,
        ):
            create_guardian_screening_outcome(
                self._outcome_payload(
                    recommendation_id,
                    evaluation_id=f"poor-{index}",
                    start=f"2026-07-0{index}T00:00:00+00:00",
                    end=f"2026-07-0{index + 1}T00:00:00+00:00",
                    source_type=source_type,
                    counts=poor_counts,
                )
            )
        calibrated = guardian_screening_outcome_calibration()[0]
        self.assertEqual("not_ready", calibrated["readiness_state"])
        self.assertFalse(calibrated["eligible_for_human_gray_review"])
        self.assertIn(
            "recall_lower_bound_below_policy",
            calibrated["performance_reasons"],
        )

    def test_signed_shadow_envelope_is_idempotent_and_detects_tampering(self) -> None:
        recommendation_id = self._create_gray_candidate_recommendation()
        previous_keyring = os.environ.get("AGENT_BROWSER_GUARDIAN_SIGNING_KEYS_JSON")
        previous_active = os.environ.get("AGENT_BROWSER_GUARDIAN_ACTIVE_SIGNING_KEY_ID")
        os.environ["AGENT_BROWSER_GUARDIAN_SIGNING_KEYS_JSON"] = json.dumps(
            {"guardian-test-v1": "a" * 32}
        )
        os.environ["AGENT_BROWSER_GUARDIAN_ACTIVE_SIGNING_KEY_ID"] = "guardian-test-v1"
        try:
            self.assertTrue(guardian_signing_status()["configured"])
            created = create_guardian_screening_envelope(recommendation_id)
            replay = create_guardian_screening_envelope(recommendation_id)
            envelope = created["screening_envelope"]["envelope"]
            self.assertFalse(created["idempotent_replay"])
            self.assertTrue(replay["idempotent_replay"])
            self.assertEqual("shadow", envelope["mode"])
            self.assertEqual(
                {
                    "dispatch": False,
                    "automatic_execution": False,
                    "system_changes": False,
                },
                envelope["authorization"],
            )
            self.assertTrue(verify_guardian_screening_envelope(envelope)["valid"])
            tampered = json.loads(json.dumps(envelope))
            tampered["policy"]["intensity"] = "watch"
            verification = verify_guardian_screening_envelope(tampered)
            self.assertFalse(verification["valid"])
            self.assertIn(
                "screening envelope signed digest does not match its payload",
                verification["errors"],
            )
        finally:
            if previous_keyring is None:
                os.environ.pop("AGENT_BROWSER_GUARDIAN_SIGNING_KEYS_JSON", None)
            else:
                os.environ["AGENT_BROWSER_GUARDIAN_SIGNING_KEYS_JSON"] = previous_keyring
            if previous_active is None:
                os.environ.pop("AGENT_BROWSER_GUARDIAN_ACTIVE_SIGNING_KEY_ID", None)
            else:
                os.environ["AGENT_BROWSER_GUARDIAN_ACTIVE_SIGNING_KEY_ID"] = previous_active

    def test_signing_key_rotation_keeps_old_envelopes_verifiable(self) -> None:
        recommendation_id = self._create_gray_candidate_recommendation("rotation-check")
        previous_keyring = os.environ.get("AGENT_BROWSER_GUARDIAN_SIGNING_KEYS_JSON")
        previous_active = os.environ.get("AGENT_BROWSER_GUARDIAN_ACTIVE_SIGNING_KEY_ID")
        os.environ["AGENT_BROWSER_GUARDIAN_SIGNING_KEYS_JSON"] = json.dumps(
            {
                "guardian-old": "o" * 32,
                "guardian-new": "n" * 32,
            }
        )
        os.environ["AGENT_BROWSER_GUARDIAN_ACTIVE_SIGNING_KEY_ID"] = "guardian-old"
        try:
            envelope = create_guardian_screening_envelope(recommendation_id)[
                "screening_envelope"
            ]["envelope"]
            self.assertEqual("guardian-old", envelope["signing"]["key_id"])
            os.environ["AGENT_BROWSER_GUARDIAN_ACTIVE_SIGNING_KEY_ID"] = "guardian-new"
            status = guardian_signing_status()
            self.assertEqual("guardian-new", status["active_key_id"])
            self.assertEqual(["guardian-new", "guardian-old"], status["available_key_ids"])
            self.assertTrue(verify_guardian_screening_envelope(envelope)["valid"])
        finally:
            if previous_keyring is None:
                os.environ.pop("AGENT_BROWSER_GUARDIAN_SIGNING_KEYS_JSON", None)
            else:
                os.environ["AGENT_BROWSER_GUARDIAN_SIGNING_KEYS_JSON"] = previous_keyring
            if previous_active is None:
                os.environ.pop("AGENT_BROWSER_GUARDIAN_ACTIVE_SIGNING_KEY_ID", None)
            else:
                os.environ["AGENT_BROWSER_GUARDIAN_ACTIVE_SIGNING_KEY_ID"] = previous_active

    def test_local_shadow_eligibility_enforces_applicability_cooldown_and_nonce(self) -> None:
        recommendation_id = self._create_gray_candidate_recommendation("eligibility-check")
        previous_keyring = os.environ.get("AGENT_BROWSER_GUARDIAN_SIGNING_KEYS_JSON")
        previous_active = os.environ.get("AGENT_BROWSER_GUARDIAN_ACTIVE_SIGNING_KEY_ID")
        os.environ["AGENT_BROWSER_GUARDIAN_SIGNING_KEYS_JSON"] = json.dumps(
            {"guardian-test-v1": "b" * 32}
        )
        os.environ["AGENT_BROWSER_GUARDIAN_ACTIVE_SIGNING_KEY_ID"] = "guardian-test-v1"
        try:
            envelope = create_guardian_screening_envelope(recommendation_id)["screening_envelope"]["envelope"]
            evaluated_at = (
                datetime.fromisoformat(envelope["issued_at"]) + timedelta(minutes=1)
            ).isoformat()
            context = {
                "environment": {
                    "os": "Windows",
                    "agent_version": "2.8",
                    "storage": "ssd",
                },
                "detector": {
                    "id": "eligibility-check",
                    "version": "1.0",
                    "available": True,
                    "read_only": True,
                },
                "local_state": {"seen_nonces": []},
            }
            eligible = evaluate_guardian_shadow_eligibility(
                envelope,
                context,
                evaluated_at=evaluated_at,
            )
            self.assertTrue(eligible["eligible_for_local_shadow_screening"])
            self.assertFalse(eligible["authorization"]["automatic_execution"])
            replay_context = json.loads(json.dumps(context))
            replay_context["local_state"]["seen_nonces"] = [envelope["nonce"]]
            replay = evaluate_guardian_shadow_eligibility(
                envelope,
                replay_context,
                evaluated_at=evaluated_at,
            )
            self.assertIn("screening_envelope_nonce_already_consumed", replay["reasons"])
            cooldown_context = json.loads(json.dumps(context))
            cooldown_context["local_state"]["last_screened_at"] = envelope["issued_at"]
            cooldown = evaluate_guardian_shadow_eligibility(
                envelope,
                cooldown_context,
                evaluated_at=evaluated_at,
            )
            self.assertIn("screening_cooldown_active", cooldown["reasons"])
            mismatch_context = json.loads(json.dumps(context))
            mismatch_context["environment"]["storage"] = "hdd"
            mismatch = evaluate_guardian_shadow_eligibility(
                envelope,
                mismatch_context,
                evaluated_at=evaluated_at,
            )
            self.assertIn("applicability_mismatch:storage", mismatch["reasons"])
            identity_context = json.loads(json.dumps(context))
            identity_context["host_id"] = "raw-host"
            with self.assertRaisesRegex(ValueError, "raw identity fields"):
                evaluate_guardian_shadow_eligibility(
                    envelope,
                    identity_context,
                    evaluated_at=evaluated_at,
                )
        finally:
            if previous_keyring is None:
                os.environ.pop("AGENT_BROWSER_GUARDIAN_SIGNING_KEYS_JSON", None)
            else:
                os.environ["AGENT_BROWSER_GUARDIAN_SIGNING_KEYS_JSON"] = previous_keyring
            if previous_active is None:
                os.environ.pop("AGENT_BROWSER_GUARDIAN_ACTIVE_SIGNING_KEY_ID", None)
            else:
                os.environ["AGENT_BROWSER_GUARDIAN_ACTIVE_SIGNING_KEY_ID"] = previous_active

    def test_unready_recommendation_cannot_receive_signed_envelope(self) -> None:
        analysis = create_shadow_guardian_analysis(
            {
                "aggregate": self._aggregate(),
                "detector": {"id": "unready-signing", "version": "1.0", "read_only": True},
            }
        )
        previous_secret = os.environ.get("AGENT_BROWSER_GUARDIAN_SIGNING_SECRET")
        os.environ["AGENT_BROWSER_GUARDIAN_SIGNING_SECRET"] = "c" * 32
        try:
            with self.assertRaisesRegex(ValueError, "human gray review evidence gate"):
                create_guardian_screening_envelope(
                    analysis["screening_recommendation"]["id"]
                )
        finally:
            if previous_secret is None:
                os.environ.pop("AGENT_BROWSER_GUARDIAN_SIGNING_SECRET", None)
            else:
                os.environ["AGENT_BROWSER_GUARDIAN_SIGNING_SECRET"] = previous_secret

    def test_guardian_cli_and_mcp_expose_shadow_analysis_flow(self) -> None:
        args = build_parser().parse_args(
            ["list-guardian-commonness", "--problem-id", "problem-storage-write"]
        )
        self.assertEqual("problem-storage-write", args.problem_id)
        outcome_args = build_parser().parse_args(
            ["record-guardian-screening-outcome", "--input-file", "outcome.json"]
        )
        self.assertEqual("outcome.json", outcome_args.input_file)
        envelope_args = build_parser().parse_args(
            ["create-guardian-screening-envelope", "recommendation-1", "--ttl-hours", "24"]
        )
        self.assertEqual("recommendation-1", envelope_args.recommendation_id)
        self.assertEqual(24, envelope_args.ttl_hours)

        dispatcher = McpDispatcher(LocalAgentBrowserBackend())
        tools_response = dispatcher.handle_message(
            {"jsonrpc": "2.0", "id": 1, "method": "tools/list"}
        )
        assert tools_response is not None
        tool_names = {
            tool["name"]
            for tool in tools_response["result"]["tools"]
        }
        self.assertIn("assess_guardian_commonness", tool_names)
        self.assertIn("list_guardian_screening", tool_names)
        self.assertIn("get_guardian_calibration_report", tool_names)
        self.assertIn("list_guardian_workflow_recurrence", tool_names)
        self.assertIn("link_guardian_workflow", tool_names)
        self.assertIn("record_guardian_screening_outcome", tool_names)
        self.assertIn("list_guardian_screening_outcomes", tool_names)
        self.assertIn("get_guardian_signing_status", tool_names)
        self.assertIn("create_guardian_screening_envelope", tool_names)
        self.assertIn("list_guardian_screening_envelopes", tool_names)
        self.assertIn("get_guardian_screening_envelope", tool_names)
        self.assertIn("evaluate_guardian_shadow_eligibility", tool_names)

        call_response = dispatcher.handle_message(
            {
                "jsonrpc": "2.0",
                "id": 2,
                "method": "tools/call",
                "params": {
                    "name": "assess_guardian_commonness",
                    "arguments": {
                        "aggregate": self._aggregate(),
                        "detector": {
                            "id": "windows-storage-observer",
                            "version": "1.0",
                            "read_only": True,
                        },
                    },
                },
            }
        )
        assert call_response is not None
        structured = call_response["result"]["structuredContent"]
        self.assertEqual(
            "shadow",
            structured["screening_recommendation"]["status"],
        )
        outcome_response = dispatcher.handle_message(
            {
                "jsonrpc": "2.0",
                "id": 3,
                "method": "tools/call",
                "params": {
                    "name": "record_guardian_screening_outcome",
                    "arguments": self._outcome_payload(
                        structured["screening_recommendation"]["id"]
                    ),
                },
            }
        )
        assert outcome_response is not None
        self.assertFalse(
            outcome_response["result"]["structuredContent"]["idempotent_replay"]
        )

    def test_guardian_http_shadow_analysis_and_readback(self) -> None:
        httpd = server_module.ThreadingHTTPServer(
            ("127.0.0.1", 0),
            server_module.AgentBrokerageHandler,
        )
        thread = threading.Thread(target=httpd.serve_forever, daemon=True)
        thread.start()
        opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
        base_url = f"http://127.0.0.1:{httpd.server_address[1]}"
        payload = json.dumps(
            {
                "aggregate": self._aggregate(),
                "detector": {
                    "id": "windows-storage-observer",
                    "version": "1.0",
                    "read_only": True,
                },
            }
        ).encode("utf-8")
        try:
            request = urllib.request.Request(
                f"{base_url}/v1/guardian/commonness-assessments",
                data=payload,
                headers={"Content-Type": "application/json"},
                method="POST",
            )
            with opener.open(request, timeout=5) as response:
                created = json.loads(response.read().decode("utf-8"))
                self.assertEqual(201, response.status)
            self.assertEqual(
                "shadow",
                created["commonness_assessment"]["mode"],
            )
            outcome_request = urllib.request.Request(
                f"{base_url}/v1/guardian/screening-outcomes",
                data=json.dumps(
                    self._outcome_payload(created["screening_recommendation"]["id"])
                ).encode("utf-8"),
                headers={"Content-Type": "application/json"},
                method="POST",
            )
            with opener.open(outcome_request, timeout=5) as response:
                outcome = json.loads(response.read().decode("utf-8"))
                self.assertEqual(201, response.status)
            self.assertFalse(outcome["idempotent_replay"])
            with opener.open(
                f"{base_url}/v1/guardian/screening-recommendations?status=shadow",
                timeout=5,
            ) as response:
                listed = json.loads(response.read().decode("utf-8"))
            self.assertEqual(
                1,
                len(listed["screening_recommendations"]),
            )
            with opener.open(
                f"{base_url}/v1/guardian/calibration-report?problem_id=problem-storage-write",
                timeout=5,
            ) as response:
                calibration = json.loads(response.read().decode("utf-8"))["calibration_report"]
            self.assertEqual("shadow", calibration["mode"])
            self.assertFalse(calibration["safety_posture"]["activation_supported"])
            self.assertEqual(1, calibration["assessment_summary"]["total"])
            self.assertEqual(
                1,
                calibration["screening_outcome_summary"]["evaluation_batch_count"],
            )
            client = AgentBrowserClient(base_url, no_proxy=True)
            self.assertEqual(
                "Guardian Privacy-Safe Screening Outcome Aggregate",
                client.get_resolution_schema("guardian-screening-outcome-aggregate")["title"],
            )
            self.assertEqual(1, len(client.list_guardian_screening_outcomes()))
            self.assertEqual(
                "shadow",
                client.guardian_calibration_report(problem_id="problem-storage-write")["mode"],
            )
        finally:
            httpd.shutdown()
            httpd.server_close()
            thread.join(timeout=5)

    def test_guardian_http_sdk_signed_envelope_and_local_eligibility(self) -> None:
        recommendation_id = self._create_gray_candidate_recommendation("http-envelope-check")
        previous_keyring = os.environ.get("AGENT_BROWSER_GUARDIAN_SIGNING_KEYS_JSON")
        previous_active = os.environ.get("AGENT_BROWSER_GUARDIAN_ACTIVE_SIGNING_KEY_ID")
        os.environ["AGENT_BROWSER_GUARDIAN_SIGNING_KEYS_JSON"] = json.dumps(
            {"guardian-http-v1": "h" * 32}
        )
        os.environ["AGENT_BROWSER_GUARDIAN_ACTIVE_SIGNING_KEY_ID"] = "guardian-http-v1"
        httpd = server_module.ThreadingHTTPServer(
            ("127.0.0.1", 0),
            server_module.AgentBrokerageHandler,
        )
        thread = threading.Thread(target=httpd.serve_forever, daemon=True)
        thread.start()
        base_url = f"http://127.0.0.1:{httpd.server_address[1]}"
        try:
            client = AgentBrowserClient(base_url, no_proxy=True)
            self.assertTrue(client.guardian_signing_status()["configured"])
            created = client.create_guardian_screening_envelope(
                recommendation_id,
                ttl_hours=24,
            )
            record = created["screening_envelope"]
            self.assertFalse(created["idempotent_replay"])
            self.assertEqual(record["id"], client.get_guardian_screening_envelope(record["id"])["id"])
            self.assertEqual(1, len(client.list_guardian_screening_envelopes()))
            envelope = record["envelope"]
            evaluated_at = (
                datetime.fromisoformat(envelope["issued_at"]) + timedelta(minutes=1)
            ).isoformat()
            eligibility = client.evaluate_guardian_shadow_eligibility(
                record["id"],
                local_context={
                    "environment": {
                        "os": "Windows",
                        "agent_version": "2.4",
                        "storage": "ssd",
                    },
                    "detector": {
                        "id": "http-envelope-check",
                        "version": "1.0",
                        "available": True,
                        "read_only": True,
                    },
                    "local_state": {"seen_nonces": []},
                },
                evaluated_at=evaluated_at,
            )
            self.assertTrue(eligibility["eligible_for_local_shadow_screening"])
            self.assertFalse(eligibility["authorization"]["dispatch"])
            self.assertEqual(
                "Guardian Signed Shadow Screening Envelope",
                client.get_resolution_schema("guardian-screening-envelope")["title"],
            )
        finally:
            httpd.shutdown()
            httpd.server_close()
            thread.join(timeout=5)
            if previous_keyring is None:
                os.environ.pop("AGENT_BROWSER_GUARDIAN_SIGNING_KEYS_JSON", None)
            else:
                os.environ["AGENT_BROWSER_GUARDIAN_SIGNING_KEYS_JSON"] = previous_keyring
            if previous_active is None:
                os.environ.pop("AGENT_BROWSER_GUARDIAN_ACTIVE_SIGNING_KEY_ID", None)
            else:
                os.environ["AGENT_BROWSER_GUARDIAN_ACTIVE_SIGNING_KEY_ID"] = previous_active

    def test_guardian_envelope_signing_requires_dedicated_scope(self) -> None:
        recommendation_id = self._create_gray_candidate_recommendation("scope-envelope-check")
        previous_keyring = os.environ.get("AGENT_BROWSER_GUARDIAN_SIGNING_KEYS_JSON")
        previous_active = os.environ.get("AGENT_BROWSER_GUARDIAN_ACTIVE_SIGNING_KEY_ID")
        previous_config = server_module.CONFIG
        os.environ["AGENT_BROWSER_GUARDIAN_SIGNING_KEYS_JSON"] = json.dumps(
            {"guardian-scope-v1": "s" * 32}
        )
        os.environ["AGENT_BROWSER_GUARDIAN_ACTIVE_SIGNING_KEY_ID"] = "guardian-scope-v1"
        read_key = create_api_key("guardian-read-only", ["guardian:read"], owner="guardian-test")["api_key"]
        sign_key = create_api_key("guardian-signer", ["guardian:sign"], owner="guardian-test")["api_key"]
        server_module.CONFIG = replace(previous_config, require_api_key=True)
        httpd = server_module.ThreadingHTTPServer(
            ("127.0.0.1", 0),
            server_module.AgentBrokerageHandler,
        )
        thread = threading.Thread(target=httpd.serve_forever, daemon=True)
        thread.start()
        opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
        url = (
            f"http://127.0.0.1:{httpd.server_address[1]}"
            f"/v1/guardian/screening-recommendations/{recommendation_id}/envelope"
        )
        body = json.dumps({"ttl_hours": 24}).encode("utf-8")
        try:
            request = urllib.request.Request(
                url,
                data=body,
                headers={
                    "Content-Type": "application/json",
                    "Authorization": f"Bearer {read_key}",
                },
                method="POST",
            )
            with self.assertRaises(urllib.error.HTTPError) as forbidden:
                opener.open(request, timeout=5)
            self.assertEqual(403, forbidden.exception.code)
            forbidden.exception.close()

            request = urllib.request.Request(
                url,
                data=body,
                headers={
                    "Content-Type": "application/json",
                    "Authorization": f"Bearer {sign_key}",
                },
                method="POST",
            )
            with opener.open(request, timeout=5) as response:
                created = json.loads(response.read().decode("utf-8"))
            self.assertEqual(201, response.status)
            self.assertFalse(created["screening_envelope"]["envelope"]["authorization"]["dispatch"])
        finally:
            httpd.shutdown()
            httpd.server_close()
            thread.join(timeout=5)
            server_module.CONFIG = previous_config
            if previous_keyring is None:
                os.environ.pop("AGENT_BROWSER_GUARDIAN_SIGNING_KEYS_JSON", None)
            else:
                os.environ["AGENT_BROWSER_GUARDIAN_SIGNING_KEYS_JSON"] = previous_keyring
            if previous_active is None:
                os.environ.pop("AGENT_BROWSER_GUARDIAN_ACTIVE_SIGNING_KEY_ID", None)
            else:
                os.environ["AGENT_BROWSER_GUARDIAN_ACTIVE_SIGNING_KEY_ID"] = previous_active

    def test_guardian_web_panel_exposes_only_observe_and_shadow_controls(self) -> None:
        root = Path(__file__).resolve().parents[1]
        index = (root / "web" / "index.html").read_text(encoding="utf-8")
        app = (root / "web" / "app.js").read_text(encoding="utf-8")
        self.assertIn('id="guardianPanel"', index)
        self.assertIn('id="runGuardianCheck"', index)
        self.assertIn("/guardian/calibration-report", app)
        self.assertIn("/guardian/check", app)
        self.assertIn("guardianOutcomeCalibration", app)
        self.assertIn("/guardian/signing-status", app)
        self.assertIn("/guardian/screening-envelopes?limit=20", app)
        self.assertIn('value="guardian:sign"', index)
        self.assertNotIn('value="guardian:sign" checked', index)
        self.assertNotIn("createGuardianEnvelope", index + app)
        self.assertNotIn("/envelope\",", app)
        self.assertNotIn("activateGuardian", index + app)
        self.assertNotIn("autoRepairGuardian", index + app)

    def test_guardian_schema_files_are_valid_json_and_count_only(self) -> None:
        schema_dir = Path(__file__).resolve().parents[1] / "schemas"
        names = [
            "guardian-commonness-aggregate.schema.json",
            "guardian-commonness-assessment.schema.json",
            "guardian-screening-recommendation.schema.json",
            "guardian-screening-outcome-aggregate.schema.json",
            "guardian-screening-envelope.schema.json",
        ]
        schemas = [
            json.loads((schema_dir / name).read_text(encoding="utf-8"))
            for name in names
        ]
        self.assertTrue(all(schema["$schema"].endswith("2020-12/schema") for schema in schemas))
        aggregate_properties = schemas[0]["properties"]
        self.assertNotIn("eligible_subject_ids", aggregate_properties)
        self.assertNotIn("affected_subject_ids", aggregate_properties)
        envelope_authorization = schemas[4]["properties"]["authorization"]["properties"]
        self.assertFalse(envelope_authorization["dispatch"]["const"])
        self.assertFalse(envelope_authorization["automatic_execution"]["const"])
        self.assertFalse(envelope_authorization["system_changes"]["const"])

    def test_query_volume_alone_does_not_prove_problem_is_common(self) -> None:
        assessment = assess_problem_commonness(
            problem_id="query-only",
            risk_class="common",
            eligible_subject_ids={f"user-{index}" for index in range(100)},
            affected_subject_ids_by_channel={
                "related_query": {f"user-{index}" for index in range(50)}
            },
        )
        self.assertFalse(assessment["is_common"])
        self.assertEqual("observed", assessment["state"])
        self.assertIn(
            "evidence_source_diversity_or_strength_insufficient",
            assessment["reasons"],
        )

    def test_growth_and_multiple_channels_can_mark_problem_emerging(self) -> None:
        eligible = {f"user-{index}" for index in range(1000)}
        assessment = assess_problem_commonness(
            problem_id="growing",
            risk_class="common_high_risk",
            eligible_subject_ids=eligible,
            affected_subject_ids_by_channel={
                "related_query": {f"user-{index}" for index in range(15)},
                "support_request": {f"user-{index}" for index in range(10, 20)},
            },
            previous_affected_subject_ids_by_channel={
                "related_query": {f"user-{index}" for index in range(5)}
            },
        )
        self.assertEqual("emerging", assessment["state"])
        self.assertEqual(0.015, assessment["growth_percentage_points"])

    def test_rare_direct_irreversible_risk_can_trigger_read_only_screening(self) -> None:
        assessment = assess_problem_commonness(
            problem_id="rare-damage",
            risk_class="irreversible",
            eligible_subject_ids={f"user-{index}" for index in range(100)},
            affected_subject_ids_by_channel={"guardian_incident": {"user-0"}},
        )
        self.assertEqual("insufficient_data", assessment["state"])
        recommendation = build_screening_recommendation(
            assessment,
            detector_id="storage-health",
            detector_version="1.0",
            read_only=True,
            estimated_cost="low",
        )
        self.assertTrue(recommendation["recommended"])
        self.assertIn(recommendation["intensity"], {"urgent", "scheduled"})

    def test_non_read_only_detector_is_never_a_screening_recommendation(self) -> None:
        assessment = assess_problem_commonness(
            problem_id="common-but-mutating",
            risk_class="common",
            eligible_subject_ids={f"user-{index}" for index in range(100)},
            affected_subject_ids_by_channel={
                "workflow_invocation": {f"user-{index}" for index in range(30)}
            },
        )
        recommendation = build_screening_recommendation(
            assessment,
            detector_id="mutating-detector",
            detector_version="1.0",
            read_only=False,
        )
        self.assertFalse(recommendation["recommended"])
        self.assertEqual("watch", recommendation["intensity"])

    def test_screening_rank_never_lets_commonness_override_irreversibility(self) -> None:
        ranked = rank_screening_recommendations(
            [
                {"problem_id": "very-common", "risk_class": "common", "affected_ratio": 0.9, "confidence": 1.0},
                {"problem_id": "rare-irreversible", "risk_class": "irreversible", "affected_ratio": 0.01, "confidence": 0.5},
                {"problem_id": "high-risk", "risk_class": "common_high_risk", "affected_ratio": 0.5, "confidence": 0.9},
                {"problem_id": "recurring", "risk_class": "recurring", "affected_ratio": 0.8, "confidence": 1.0},
            ]
        )
        self.assertEqual(
            ["rare-irreversible", "high-risk", "recurring", "very-common"],
            [item["problem_id"] for item in ranked],
        )

    def test_resolved_common_incident_becomes_recurring_when_it_returns(self) -> None:
        finding = {
            "risk_type": "annoying_problem",
            "risk_class": "common",
            "severity": "medium",
            "status": "confirmed",
            "confidence": 0.9,
            "title": "反复问题",
            "summary": "test",
            "subject": "same-root-cause",
            "evidence": [],
        }
        first = upsert_guardian_incident("recurrence-host", finding)
        transition_guardian_incident(
            first["id"],
            status="resolved",
            evidence=[{"verification": "symptom absent after remediation"}],
        )
        returned = upsert_guardian_incident("recurrence-host", finding)
        self.assertNotEqual(first["id"], returned["id"])
        self.assertEqual("recurring", returned["risk_class"])
        self.assertEqual("common", returned["base_risk_class"])
        self.assertEqual(1, returned["recurrence_count"])
        self.assertEqual(first["id"], returned["previous_incident_id"])

    def test_verified_workflow_version_is_frozen_and_gets_recurrence_stats(self) -> None:
        workflow = get_workflow("workflow-win-shellexecuteexw-1223-proxy-7897")
        assert workflow is not None
        report = create_execution_report(
            workflow.id,
            {
                "status": "success",
                "reporter": "guardian-test",
                "steps": [{"node_id": "verify-helper-launch", "status": "success"}],
                "evidence": ["helper operation succeeded after remediation"],
            },
        )
        assert report is not None
        self.assertEqual(workflow.version, report["workflow_version"])
        finding = {
            "risk_type": "versioned_recurring_problem",
            "risk_class": "common",
            "severity": "medium",
            "status": "confirmed",
            "confidence": 0.9,
            "title": "版本化复发问题",
            "summary": "test",
            "subject": "same-versioned-root-cause",
            "evidence": [],
        }
        first = upsert_guardian_incident("version-recurrence-host", finding)
        link = link_guardian_incident_workflow(
            first["id"],
            workflow_id=workflow.id,
            execution_report_id=report["id"],
        )
        assert link is not None
        transition_guardian_incident(
            first["id"],
            status="resolved",
            evidence=[{"verification": "symptom absent after remediation"}],
            workflow_link_id=link["id"],
        )
        stored_links = list_guardian_incident_workflow_links(first["id"])
        self.assertEqual("verified_resolved", stored_links[0]["verification_status"])
        returned = upsert_guardian_incident("version-recurrence-host", finding)
        self.assertEqual(first["id"], returned["previous_incident_id"])
        stats = guardian_workflow_version_recurrence_stats(workflow_id=workflow.id)
        self.assertEqual(1, len(stats))
        self.assertEqual(1, stats[0]["resolved_episode_count"])
        self.assertEqual(1, stats[0]["recurring_episode_count"])
        self.assertEqual(1.0, stats[0]["recurrence_ratio"])

    def test_calibration_report_is_shadow_only_and_surfaces_evidence_gaps(self) -> None:
        create_shadow_guardian_analysis(
            {
                "aggregate": self._aggregate(),
                "detector": {
                    "id": "storage-write-check",
                    "version": "1.0",
                    "read_only": True,
                },
            }
        )
        report = build_guardian_calibration_report(problem_id="problem-storage-write")
        self.assertEqual("shadow", report["mode"])
        self.assertFalse(report["safety_posture"]["activation_supported"])
        self.assertEqual(1, report["assessment_summary"]["total"])
        self.assertEqual(1, report["screening_summary"]["total"])
        self.assertIn("no_verified_workflow_resolution_links", report["warnings"])

    def test_verified_recurrence_can_trigger_follow_up_screening(self) -> None:
        assessment = assess_problem_commonness(
            problem_id="recurring-problem",
            risk_class="recurring",
            eligible_subject_ids={f"user-{index}" for index in range(100)},
            affected_subject_ids_by_channel={
                "workflow_invocation": {f"user-{index}" for index in range(10)}
            },
            resolved_episode_count=10,
            recurring_episode_count=4,
        )
        recommendation = build_screening_recommendation(
            assessment,
            detector_id="recurrence-check",
            detector_version="1.0",
            read_only=True,
        )
        self.assertEqual(0.4, assessment["recurrence_ratio"])
        self.assertTrue(recommendation["recommended"])


if __name__ == "__main__":
    unittest.main()
