from __future__ import annotations

import json
import sqlite3
import threading
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from .config import load_config

ROOT = Path(__file__).resolve().parents[2]
CASE_DIR = ROOT / "data" / "cases"
WORKFLOW_DIR = ROOT / "data" / "workflows"
RESOLUTION_DIR = ROOT / "data" / "resolutions"
DB_INIT_LOCK = threading.RLock()


class ManagedConnection(sqlite3.Connection):
    def __exit__(self, exc_type: Any, exc_value: Any, traceback: Any) -> bool | None:
        try:
            return super().__exit__(exc_type, exc_value, traceback)
        finally:
            self.close()



def utc_now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def connect(db_path: Path | None = None) -> sqlite3.Connection:
    path = db_path or load_config().database_path
    path.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(path, factory=ManagedConnection)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")
    return conn


def init_db(conn: sqlite3.Connection) -> None:
    conn.executescript(
        """
        CREATE TABLE IF NOT EXISTS problem_cases (
            id TEXT PRIMARY KEY,
            title TEXT NOT NULL,
            status TEXT NOT NULL DEFAULT 'draft',
            payload_json TEXT NOT NULL,
            created_at TEXT NOT NULL,
            updated_at TEXT NOT NULL
        );

        CREATE TABLE IF NOT EXISTS workflow_graphs (
            id TEXT PRIMARY KEY,
            case_id TEXT NOT NULL,
            title TEXT NOT NULL,
            version INTEGER NOT NULL DEFAULT 1,
            visibility TEXT NOT NULL DEFAULT 'public',
            payload_json TEXT NOT NULL,
            created_at TEXT NOT NULL,
            updated_at TEXT NOT NULL,
            FOREIGN KEY(case_id) REFERENCES problem_cases(id) ON DELETE CASCADE
        );

        CREATE TABLE IF NOT EXISTS workflow_versions (
            id TEXT PRIMARY KEY,
            workflow_id TEXT NOT NULL,
            version INTEGER NOT NULL,
            source_type TEXT NOT NULL,
            source_id TEXT,
            actor TEXT,
            payload_json TEXT NOT NULL,
            validation_json TEXT NOT NULL DEFAULT '{}',
            risk_scan_json TEXT NOT NULL DEFAULT '{}',
            created_at TEXT NOT NULL,
            FOREIGN KEY(workflow_id) REFERENCES workflow_graphs(id) ON DELETE CASCADE
        );
        CREATE TABLE IF NOT EXISTS workflow_nodes (
            workflow_id TEXT NOT NULL,
            node_id TEXT NOT NULL,
            node_type TEXT NOT NULL,
            risk TEXT NOT NULL,
            requires_user_confirmation INTEGER NOT NULL DEFAULT 1,
            title TEXT NOT NULL,
            payload_json TEXT NOT NULL,
            PRIMARY KEY(workflow_id, node_id),
            FOREIGN KEY(workflow_id) REFERENCES workflow_graphs(id) ON DELETE CASCADE
        );

        CREATE TABLE IF NOT EXISTS workflow_edges (
            workflow_id TEXT NOT NULL,
            edge_id TEXT NOT NULL,
            source_id TEXT NOT NULL,
            target_id TEXT NOT NULL,
            condition_type TEXT NOT NULL,
            payload_json TEXT NOT NULL,
            PRIMARY KEY(workflow_id, edge_id),
            FOREIGN KEY(workflow_id) REFERENCES workflow_graphs(id) ON DELETE CASCADE
        );

        CREATE TABLE IF NOT EXISTS submissions (
            id TEXT PRIMARY KEY,
            source_resolution_id TEXT,
            status TEXT NOT NULL,
            title TEXT NOT NULL,
            submitter TEXT,
            problem_case_id TEXT,
            workflow_id TEXT,
            environment_json TEXT NOT NULL DEFAULT '{}',
            problem_case_json TEXT,
            workflow_json TEXT,
            evidence_json TEXT NOT NULL DEFAULT '[]',
            validation_json TEXT NOT NULL,
            risk_scan_json TEXT NOT NULL,
            created_at TEXT NOT NULL,
            updated_at TEXT NOT NULL
        );

        CREATE TABLE IF NOT EXISTS api_keys (
            id TEXT PRIMARY KEY,
            name TEXT NOT NULL,
            owner TEXT,
            key_hash TEXT NOT NULL UNIQUE,
            scopes_json TEXT NOT NULL DEFAULT '[]',
            created_at TEXT NOT NULL,
            last_used_at TEXT,
            revoked_at TEXT
        );

        CREATE TABLE IF NOT EXISTS execution_reports (
            id TEXT PRIMARY KEY,
            source_resolution_id TEXT,
            workflow_id TEXT NOT NULL,
            workflow_version INTEGER,
            workflow_version_id TEXT,
            reporter TEXT,
            environment_json TEXT NOT NULL DEFAULT '{}',
            status TEXT NOT NULL,
            steps_json TEXT NOT NULL DEFAULT '[]',
            evidence_json TEXT NOT NULL DEFAULT '[]',
            evidence_check_json TEXT NOT NULL DEFAULT '{}',
            token_usage_json TEXT NOT NULL DEFAULT '{}',
            token_saved_estimate INTEGER NOT NULL DEFAULT 0,
            created_at TEXT NOT NULL
        );

        CREATE TABLE IF NOT EXISTS workflow_patches (
            id TEXT PRIMARY KEY,
            source_resolution_id TEXT,
            workflow_id TEXT NOT NULL,
            status TEXT NOT NULL,
            title TEXT NOT NULL,
            submitter TEXT,
            patch_type TEXT NOT NULL,
            environment_json TEXT NOT NULL DEFAULT '{}',
            patch_json TEXT NOT NULL,
            evidence_json TEXT NOT NULL DEFAULT '[]',
            review_report_json TEXT NOT NULL,
            reviewer TEXT,
            review_action TEXT,
            review_notes TEXT,
            reviewed_at TEXT,
            merge_preview_json TEXT,
            created_at TEXT NOT NULL,
            updated_at TEXT NOT NULL,
            FOREIGN KEY(workflow_id) REFERENCES workflow_graphs(id) ON DELETE CASCADE
        );


        CREATE TABLE IF NOT EXISTS workflow_rollback_requests (
            id TEXT PRIMARY KEY,
            workflow_id TEXT NOT NULL,
            status TEXT NOT NULL,
            requester TEXT,
            target_version_id TEXT NOT NULL,
            reason TEXT NOT NULL DEFAULT '',
            preview_json TEXT NOT NULL,
            reviewer TEXT,
            review_action TEXT,
            review_notes TEXT,
            reviewed_at TEXT,
            rollback_version_id TEXT,
            created_at TEXT NOT NULL,
            updated_at TEXT NOT NULL,
            FOREIGN KEY(workflow_id) REFERENCES workflow_graphs(id) ON DELETE CASCADE
        );
        CREATE TABLE IF NOT EXISTS trust_scores (
            workflow_id TEXT PRIMARY KEY,
            trust_level TEXT NOT NULL DEFAULT 'unverified',
            success_count INTEGER NOT NULL DEFAULT 0,
            failure_count INTEGER NOT NULL DEFAULT 0,
            evidence_pending_count INTEGER NOT NULL DEFAULT 0,
            environment_coverage_json TEXT NOT NULL DEFAULT '[]',
            updated_at TEXT NOT NULL
        );

        CREATE TABLE IF NOT EXISTS reward_events (
            id TEXT PRIMARY KEY,
            contributor_id TEXT,
            workflow_id TEXT,
            event_type TEXT NOT NULL,
            points INTEGER NOT NULL DEFAULT 0,
            reason TEXT NOT NULL DEFAULT '',
            status TEXT NOT NULL DEFAULT 'pending',
            created_at TEXT NOT NULL
        );

        CREATE TABLE IF NOT EXISTS audit_logs (
            id TEXT PRIMARY KEY,
            actor TEXT,
            action TEXT NOT NULL,
            target_type TEXT NOT NULL,
            target_id TEXT NOT NULL,
            payload_json TEXT NOT NULL DEFAULT '{}',
            created_at TEXT NOT NULL
        );

        CREATE TABLE IF NOT EXISTS resolution_contributions (
            id TEXT PRIMARY KEY,
            bundle_version TEXT NOT NULL,
            contribution_type TEXT NOT NULL,
            title TEXT NOT NULL,
            status TEXT NOT NULL,
            digest TEXT NOT NULL UNIQUE,
            semantic_fingerprint TEXT,
            near_duplicate_of TEXT,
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
        );
        CREATE INDEX IF NOT EXISTS idx_resolution_contributions_status_type
            ON resolution_contributions(status, contribution_type);
        CREATE TABLE IF NOT EXISTS resolution_reviews (
            id TEXT PRIMARY KEY,
            contribution_id TEXT NOT NULL,
            action TEXT NOT NULL,
            previous_status TEXT NOT NULL,
            new_status TEXT NOT NULL,
            reviewer TEXT NOT NULL,
            notes TEXT NOT NULL DEFAULT '',
            evidence_strength TEXT NOT NULL DEFAULT 'unverified',
            created_at TEXT NOT NULL,
            FOREIGN KEY(contribution_id) REFERENCES resolution_contributions(id) ON DELETE CASCADE
        );
        CREATE INDEX IF NOT EXISTS idx_resolution_reviews_contribution
            ON resolution_reviews(contribution_id, created_at DESC);

        CREATE TABLE IF NOT EXISTS published_knowledge (
            id TEXT PRIMARY KEY,
            contribution_id TEXT NOT NULL UNIQUE,
            knowledge_type TEXT NOT NULL,
            title TEXT NOT NULL,
            status TEXT NOT NULL DEFAULT 'published',
            visibility TEXT NOT NULL DEFAULT 'public',
            owner_id TEXT,
            team_id TEXT,
            workflow_id TEXT,
            verified_workflow_version INTEGER,
            version INTEGER NOT NULL DEFAULT 1,
            source_digest TEXT NOT NULL,
            bundle_json TEXT NOT NULL,
            evidence_strength TEXT NOT NULL DEFAULT 'reviewed',
            review_json TEXT NOT NULL DEFAULT '{}',
            last_verified_at TEXT,
            created_at TEXT NOT NULL,
            updated_at TEXT NOT NULL,
            FOREIGN KEY(contribution_id) REFERENCES resolution_contributions(id) ON DELETE CASCADE
        );
        CREATE INDEX IF NOT EXISTS idx_published_knowledge_discovery
            ON published_knowledge(status, visibility, knowledge_type);

        CREATE TABLE IF NOT EXISTS guardian_observations (
            id TEXT PRIMARY KEY,
            host_id TEXT NOT NULL,
            source TEXT NOT NULL,
            collected_at TEXT NOT NULL,
            metrics_json TEXT NOT NULL DEFAULT '{}',
            capability_gaps_json TEXT NOT NULL DEFAULT '[]',
            probe_results_json TEXT NOT NULL DEFAULT '[]',
            created_at TEXT NOT NULL
        );
        CREATE INDEX IF NOT EXISTS idx_guardian_observations_host_time
            ON guardian_observations(host_id, collected_at DESC);

        CREATE TABLE IF NOT EXISTS guardian_incidents (
            id TEXT PRIMARY KEY,
            fingerprint TEXT NOT NULL,
            host_id TEXT NOT NULL,
            risk_type TEXT NOT NULL,
            risk_class TEXT NOT NULL,
            base_risk_class TEXT NOT NULL,
            severity TEXT NOT NULL,
            status TEXT NOT NULL,
            confidence REAL NOT NULL DEFAULT 0,
            title TEXT NOT NULL,
            summary TEXT NOT NULL,
            evidence_json TEXT NOT NULL DEFAULT '[]',
            workflow_ids_json TEXT NOT NULL DEFAULT '[]',
            first_seen_at TEXT NOT NULL,
            last_seen_at TEXT NOT NULL,
            occurrence_count INTEGER NOT NULL DEFAULT 1,
            recurrence_count INTEGER NOT NULL DEFAULT 0,
            previous_incident_id TEXT,
            created_at TEXT NOT NULL,
            updated_at TEXT NOT NULL
        );
        CREATE INDEX IF NOT EXISTS idx_guardian_incidents_priority
            ON guardian_incidents(status, risk_class, severity, last_seen_at DESC);
        CREATE UNIQUE INDEX IF NOT EXISTS idx_guardian_incidents_active_fingerprint
            ON guardian_incidents(host_id, fingerprint)
            WHERE status NOT IN ('resolved', 'dismissed');

        CREATE TABLE IF NOT EXISTS guardian_incident_workflow_links (
            id TEXT PRIMARY KEY,
            source_digest TEXT NOT NULL UNIQUE,
            incident_id TEXT NOT NULL,
            workflow_id TEXT NOT NULL,
            workflow_version INTEGER NOT NULL,
            workflow_version_id TEXT,
            execution_report_id TEXT,
            role TEXT NOT NULL DEFAULT 'remediation',
            verification_status TEXT NOT NULL DEFAULT 'linked',
            linked_at TEXT NOT NULL,
            verified_at TEXT,
            FOREIGN KEY(incident_id) REFERENCES guardian_incidents(id) ON DELETE CASCADE,
            FOREIGN KEY(workflow_id) REFERENCES workflow_graphs(id) ON DELETE CASCADE,
            FOREIGN KEY(execution_report_id) REFERENCES execution_reports(id) ON DELETE SET NULL
        );
        CREATE INDEX IF NOT EXISTS idx_guardian_workflow_links_version
            ON guardian_incident_workflow_links(workflow_id, workflow_version, verification_status);
        CREATE INDEX IF NOT EXISTS idx_guardian_workflow_links_incident
            ON guardian_incident_workflow_links(incident_id, linked_at DESC);
        CREATE UNIQUE INDEX IF NOT EXISTS idx_guardian_verified_resolution_per_incident
            ON guardian_incident_workflow_links(incident_id)
            WHERE verification_status = 'verified_resolved';

        CREATE TABLE IF NOT EXISTS guardian_commonness_assessments (
            id TEXT PRIMARY KEY,
            source_digest TEXT NOT NULL UNIQUE,
            problem_id TEXT NOT NULL,
            cohort_id TEXT NOT NULL,
            risk_class TEXT NOT NULL,
            state TEXT NOT NULL,
            window_start TEXT NOT NULL,
            window_end TEXT NOT NULL,
            mode TEXT NOT NULL DEFAULT 'shadow',
            aggregate_json TEXT NOT NULL,
            assessment_json TEXT NOT NULL,
            created_at TEXT NOT NULL
        );
        CREATE INDEX IF NOT EXISTS idx_guardian_commonness_problem_cohort
            ON guardian_commonness_assessments(problem_id, cohort_id, created_at DESC);

        CREATE TABLE IF NOT EXISTS guardian_screening_recommendations (
            id TEXT PRIMARY KEY,
            assessment_id TEXT NOT NULL,
            problem_id TEXT NOT NULL,
            risk_class TEXT NOT NULL,
            status TEXT NOT NULL DEFAULT 'shadow',
            intensity TEXT NOT NULL,
            detector_id TEXT NOT NULL,
            detector_version TEXT NOT NULL,
            recommendation_json TEXT NOT NULL,
            created_at TEXT NOT NULL,
            FOREIGN KEY(assessment_id) REFERENCES guardian_commonness_assessments(id) ON DELETE CASCADE
        );
        CREATE UNIQUE INDEX IF NOT EXISTS idx_guardian_screening_assessment
            ON guardian_screening_recommendations(assessment_id);

        CREATE TABLE IF NOT EXISTS guardian_screening_outcomes (
            id TEXT PRIMARY KEY,
            source_digest TEXT NOT NULL UNIQUE,
            evaluation_id TEXT NOT NULL,
            recommendation_id TEXT NOT NULL,
            assessment_id TEXT NOT NULL,
            problem_id TEXT NOT NULL,
            risk_class TEXT NOT NULL,
            cohort_id TEXT NOT NULL,
            detector_id TEXT NOT NULL,
            detector_version TEXT NOT NULL,
            window_start TEXT NOT NULL,
            window_end TEXT NOT NULL,
            evidence_source_type TEXT NOT NULL,
            selection_method TEXT NOT NULL,
            outcome_json TEXT NOT NULL,
            created_at TEXT NOT NULL,
            FOREIGN KEY(recommendation_id) REFERENCES guardian_screening_recommendations(id) ON DELETE CASCADE,
            FOREIGN KEY(assessment_id) REFERENCES guardian_commonness_assessments(id) ON DELETE CASCADE
        );
        CREATE UNIQUE INDEX IF NOT EXISTS idx_guardian_outcome_evaluation
            ON guardian_screening_outcomes(recommendation_id, evaluation_id);
        CREATE INDEX IF NOT EXISTS idx_guardian_outcome_detector
            ON guardian_screening_outcomes(detector_id, detector_version, risk_class, created_at DESC);

        CREATE TABLE IF NOT EXISTS guardian_screening_envelopes (
            id TEXT PRIMARY KEY,
            recommendation_id TEXT NOT NULL,
            assessment_id TEXT NOT NULL,
            nonce TEXT NOT NULL UNIQUE,
            key_id TEXT NOT NULL,
            algorithm TEXT NOT NULL,
            signed_digest TEXT NOT NULL,
            signature TEXT NOT NULL,
            issued_at TEXT NOT NULL,
            not_before TEXT NOT NULL,
            expires_at TEXT NOT NULL,
            status TEXT NOT NULL DEFAULT 'shadow',
            envelope_json TEXT NOT NULL,
            created_at TEXT NOT NULL,
            FOREIGN KEY(recommendation_id) REFERENCES guardian_screening_recommendations(id) ON DELETE CASCADE,
            FOREIGN KEY(assessment_id) REFERENCES guardian_commonness_assessments(id) ON DELETE CASCADE
        );
        CREATE INDEX IF NOT EXISTS idx_guardian_envelopes_recommendation
            ON guardian_screening_envelopes(recommendation_id, issued_at DESC);
        """
    )
    ensure_column(conn, "execution_reports", "evidence_check_json", "TEXT NOT NULL DEFAULT '{}'")
    ensure_column(conn, "execution_reports", "source_resolution_id", "TEXT")
    ensure_column(conn, "submissions", "source_resolution_id", "TEXT")
    ensure_column(conn, "workflow_patches", "source_resolution_id", "TEXT")
    ensure_column(conn, "trust_scores", "evidence_pending_count", "INTEGER NOT NULL DEFAULT 0")
    ensure_column(conn, "execution_reports", "token_usage_json", "TEXT NOT NULL DEFAULT '{}'")
    ensure_column(conn, "execution_reports", "token_saved_estimate", "INTEGER NOT NULL DEFAULT 0")
    ensure_column(conn, "execution_reports", "workflow_version", "INTEGER")
    ensure_column(conn, "execution_reports", "workflow_version_id", "TEXT")
    ensure_column(conn, "workflow_patches", "reviewer", "TEXT")
    ensure_column(conn, "workflow_patches", "review_action", "TEXT")
    ensure_column(conn, "workflow_patches", "review_notes", "TEXT")
    ensure_column(conn, "workflow_patches", "reviewed_at", "TEXT")
    ensure_column(conn, "workflow_patches", "merge_preview_json", "TEXT")
    ensure_column(conn, "workflow_patches", "applied_workflow_version", "INTEGER")
    ensure_column(conn, "workflow_patches", "applied_workflow_version_id", "TEXT")
    ensure_column(conn, "resolution_contributions", "owner_id", "TEXT")
    ensure_column(conn, "resolution_contributions", "visibility", "TEXT NOT NULL DEFAULT 'local'")
    ensure_column(conn, "resolution_contributions", "team_id", "TEXT")
    ensure_column(conn, "resolution_contributions", "reviewer", "TEXT")
    ensure_column(conn, "resolution_contributions", "review_notes", "TEXT")
    ensure_column(conn, "resolution_contributions", "reviewed_at", "TEXT")
    ensure_column(conn, "resolution_contributions", "published_at", "TEXT")
    ensure_column(conn, "resolution_contributions", "last_verified_at", "TEXT")
    ensure_column(conn, "resolution_contributions", "supersedes_id", "TEXT")
    ensure_column(conn, "resolution_contributions", "semantic_fingerprint", "TEXT")
    ensure_column(conn, "resolution_contributions", "near_duplicate_of", "TEXT")
    ensure_column(conn, "published_knowledge", "verified_workflow_version", "INTEGER")
    ensure_column(conn, "guardian_incidents", "base_risk_class", "TEXT NOT NULL DEFAULT 'common'")
    ensure_column(conn, "guardian_incidents", "recurrence_count", "INTEGER NOT NULL DEFAULT 0")
    ensure_column(conn, "guardian_incidents", "previous_incident_id", "TEXT")
    ensure_column(conn, "guardian_observations", "probe_results_json", "TEXT NOT NULL DEFAULT '[]'")
    conn.execute(
        "CREATE INDEX IF NOT EXISTS idx_resolution_contributions_semantic_fingerprint "
        "ON resolution_contributions(semantic_fingerprint)"
    )
    conn.execute("CREATE UNIQUE INDEX IF NOT EXISTS idx_submissions_source_resolution ON submissions(source_resolution_id) WHERE source_resolution_id IS NOT NULL")
    conn.execute("CREATE UNIQUE INDEX IF NOT EXISTS idx_patches_source_resolution ON workflow_patches(source_resolution_id) WHERE source_resolution_id IS NOT NULL")
    conn.execute("CREATE UNIQUE INDEX IF NOT EXISTS idx_reports_source_resolution ON execution_reports(source_resolution_id) WHERE source_resolution_id IS NOT NULL")
    conn.commit()


def ensure_column(conn: sqlite3.Connection, table: str, column: str, definition: str) -> None:
    columns = {row["name"] for row in conn.execute(f"PRAGMA table_info({table})").fetchall()}
    if column not in columns:
        conn.execute(f"ALTER TABLE {table} ADD COLUMN {column} {definition}")


def ensure_db(
    conn: sqlite3.Connection | None = None,
    case_dir: Path = CASE_DIR,
    workflow_dir: Path = WORKFLOW_DIR,
    resolution_dir: Path = RESOLUTION_DIR,
) -> sqlite3.Connection:
    owned = conn is None
    conn = conn or connect()
    with DB_INIT_LOCK:
        init_db(conn)
        seed_from_json(conn, case_dir=case_dir, workflow_dir=workflow_dir, resolution_dir=resolution_dir)
    if owned:
        return conn
    return conn


def table_count(conn: sqlite3.Connection, table: str) -> int:
    return int(conn.execute(f"SELECT COUNT(*) FROM {table}").fetchone()[0])


def replace_workflow_payload(conn: sqlite3.Connection, payload: dict[str, Any], now: str | None = None) -> None:
    now = now or utc_now()
    workflow_id = payload["id"]
    conn.execute(
        """
        INSERT INTO workflow_graphs(id, case_id, title, version, visibility, payload_json, created_at, updated_at)
        VALUES (?, ?, ?, ?, ?, ?, ?, ?)
        ON CONFLICT(id) DO UPDATE SET
            case_id = excluded.case_id,
            title = excluded.title,
            version = excluded.version,
            visibility = excluded.visibility,
            payload_json = excluded.payload_json,
            updated_at = excluded.updated_at
        """,
        (
            workflow_id,
            payload["case_id"],
            payload.get("title", workflow_id),
            int(payload.get("version", 1)),
            payload.get("visibility", "public"),
            json.dumps(payload, ensure_ascii=False),
            now,
            now,
        ),
    )
    conn.execute("DELETE FROM workflow_nodes WHERE workflow_id = ?", (workflow_id,))
    conn.execute("DELETE FROM workflow_edges WHERE workflow_id = ?", (workflow_id,))
    for node in payload.get("nodes", []):
        conn.execute(
            """
            INSERT INTO workflow_nodes(workflow_id, node_id, node_type, risk, requires_user_confirmation, title, payload_json)
            VALUES (?, ?, ?, ?, ?, ?, ?)
            """,
            (
                workflow_id,
                node["id"],
                node.get("type", "unknown"),
                node.get("risk", "unknown"),
                1 if node.get("requires_user_confirmation", True) else 0,
                node.get("title", node["id"]),
                json.dumps(node, ensure_ascii=False),
            ),
        )
    for edge in payload.get("edges", []):
        conn.execute(
            """
            INSERT INTO workflow_edges(workflow_id, edge_id, source_id, target_id, condition_type, payload_json)
            VALUES (?, ?, ?, ?, ?, ?)
            """,
            (
                workflow_id,
                edge["id"],
                edge["source_id"],
                edge["target_id"],
                edge.get("condition_type", "always"),
                json.dumps(edge, ensure_ascii=False),
            ),
        )
    conn.execute(
        """
        INSERT OR IGNORE INTO trust_scores(workflow_id, trust_level, updated_at)
        VALUES (?, 'structured', ?)
        """,
        (workflow_id, now),
    )

def seed_from_json(
    conn: sqlite3.Connection,
    case_dir: Path = CASE_DIR,
    workflow_dir: Path = WORKFLOW_DIR,
    resolution_dir: Path = RESOLUTION_DIR,
) -> None:
    now = utc_now()
    for path in sorted(case_dir.glob("*.json")):
        payload = json.loads(path.read_text(encoding="utf-8"))
        conn.execute(
            """
            INSERT INTO problem_cases(id, title, status, payload_json, created_at, updated_at)
            VALUES (?, ?, ?, ?, ?, ?)
            ON CONFLICT(id) DO UPDATE SET
                title = excluded.title,
                status = excluded.status,
                payload_json = excluded.payload_json,
                updated_at = excluded.updated_at
            WHERE
                problem_cases.title != excluded.title OR
                problem_cases.status != excluded.status OR
                problem_cases.payload_json != excluded.payload_json
            """,
            (
                payload["id"],
                payload.get("title", payload["id"]),
                payload.get("status", "draft"),
                json.dumps(payload, ensure_ascii=False),
                now,
                now,
            ),
        )

    for path in sorted(workflow_dir.glob("*.json")):
        payload = json.loads(path.read_text(encoding="utf-8"))
        workflow_id = payload["id"]
        seed_version = int(payload.get("version", 1))
        current = conn.execute("SELECT version FROM workflow_graphs WHERE id = ?", (workflow_id,)).fetchone()
        if current and int(current["version"]) > seed_version:
            continue
        replace_workflow_payload(conn, payload, now=now)

    from .resolution import bundle_digest, semantic_resolution_fingerprint

    for path in sorted(resolution_dir.glob("*.json")):
        payload = json.loads(path.read_text(encoding="utf-8"))
        digest = bundle_digest(payload)
        semantic_fingerprint = semantic_resolution_fingerprint(payload)
        workflow_ref = payload.get("workflow_ref") or {}
        target = payload.get("target") or {}
        linked_object_id = workflow_ref.get("workflow_id") or target.get("workflow_id")
        privacy = payload.get("privacy") if isinstance(payload.get("privacy"), dict) else {}
        visibility = str(privacy.get("scope") or "public")
        conn.execute(
            """
            INSERT INTO resolution_contributions(
                id, bundle_version, contribution_type, title, status, digest, semantic_fingerprint,
                bundle_json, validation_json, preview_json,
                linked_object_type, linked_object_id, owner_id, visibility,
                source_type, published_at, last_verified_at, created_at, updated_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 'seed', ?, ?, ?, ?)
            ON CONFLICT(id) DO UPDATE SET
                bundle_version = excluded.bundle_version,
                contribution_type = excluded.contribution_type,
                title = excluded.title,
                status = excluded.status,
                digest = excluded.digest,
                semantic_fingerprint = excluded.semantic_fingerprint,
                bundle_json = excluded.bundle_json,
                validation_json = excluded.validation_json,
                preview_json = excluded.preview_json,
                linked_object_type = excluded.linked_object_type,
                linked_object_id = excluded.linked_object_id,
                visibility = excluded.visibility,
                published_at = excluded.published_at,
                last_verified_at = excluded.last_verified_at,
                updated_at = excluded.updated_at
            WHERE resolution_contributions.source_type = 'seed'
            """,
            (
                payload["id"],
                payload.get("bundle_version", "1.0"),
                payload["contribution_type"],
                payload.get("title", payload["id"]),
                payload.get("publication_status", "published"),
                digest,
                semantic_fingerprint,
                json.dumps(payload, ensure_ascii=False),
                json.dumps({"valid": True, "source": "seed"}, ensure_ascii=False),
                json.dumps({"digest": digest, "source": "seed"}, ensure_ascii=False),
                "workflow" if linked_object_id else None,
                linked_object_id,
                "seed-maintainer",
                visibility,
                now,
                now,
                now,
                now,
            ),
        )
        conn.execute(
            """
            INSERT INTO published_knowledge(
                id, contribution_id, knowledge_type, title, status, visibility,
                owner_id, workflow_id, verified_workflow_version, version, source_digest, bundle_json,
                evidence_strength, review_json, last_verified_at, created_at, updated_at
            ) VALUES (?, ?, ?, ?, 'published', ?, 'seed-maintainer', ?, ?, 1, ?, ?, 'reviewed_seed', ?, ?, ?, ?)
            ON CONFLICT(contribution_id) DO UPDATE SET
                title = excluded.title,
                status = excluded.status,
                visibility = excluded.visibility,
                workflow_id = excluded.workflow_id,
                verified_workflow_version = excluded.verified_workflow_version,
                source_digest = excluded.source_digest,
                bundle_json = excluded.bundle_json,
                evidence_strength = excluded.evidence_strength,
                review_json = excluded.review_json,
                last_verified_at = excluded.last_verified_at,
                updated_at = excluded.updated_at
            """,
            (
                f"knowledge-{payload['id']}",
                payload["id"],
                payload["contribution_type"],
                payload.get("title", payload["id"]),
                visibility,
                linked_object_id,
                workflow_ref.get("version") or target.get("workflow_version"),
                digest,
                json.dumps(payload, ensure_ascii=False),
                json.dumps({"source": "curated_seed", "reviewed": True}, ensure_ascii=False),
                now,
                now,
                now,
            ),
        )
    conn.commit()


def fetch_json_rows(conn: sqlite3.Connection, query: str, params: tuple[Any, ...] = ()) -> list[dict[str, Any]]:
    rows = conn.execute(query, params).fetchall()
    return [json.loads(row["payload_json"]) for row in rows]




