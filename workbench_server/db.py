"""SQLite schema, strict state machine transitions, and transactional helpers."""
from __future__ import annotations

from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path
import sqlite3
from typing import Iterator

from .errors import WorkbenchError

ALL_STATUSES = (
    "draft",
    "submitted",
    "changes_requested",
    "human_rejected",
    "human_approved_low_risk_ready",
    "human_approved_blocked_v1_paused",
    "human_approved_blocked_awaiting_03c",
    "human_approved_blocked_policy_redline",
    "validation_failed",
    "stale_conflict",
    "exporting_manual_pr",
    "exported_for_manual_pr",
)

EXPORT_JOB_STATES = (
    "reserved",
    "staged",
    "ledger_committed",
    "cancelled",
    "published",
    "completed",
)

BLOCKED_APPROVED_STATUSES = frozenset({
    "human_approved_blocked_v1_paused",
    "human_approved_blocked_awaiting_03c",
    "human_approved_blocked_policy_redline",
})

EDITABLE_STATUSES = frozenset({"draft", "changes_requested", "validation_failed", "stale_conflict"})

ALLOWED_TRANSITIONS: dict[str, frozenset[str]] = {
    "draft": frozenset({"submitted", "validation_failed"}),
    "validation_failed": frozenset({"draft", "submitted", "validation_failed"}),
    "changes_requested": frozenset({"changes_requested", "submitted", "validation_failed"}),
    "stale_conflict": frozenset({"draft", "human_rejected"}),
    "submitted": frozenset({
        "draft",
        "changes_requested",
        "human_rejected",
        "human_approved_low_risk_ready",
        "human_approved_blocked_v1_paused",
        "human_approved_blocked_awaiting_03c",
        "human_approved_blocked_policy_redline",
        "validation_failed",
        "stale_conflict",
    }),
    "human_approved_low_risk_ready": frozenset({"exporting_manual_pr", "exported_for_manual_pr", "stale_conflict"}),
    "exporting_manual_pr": frozenset({"exported_for_manual_pr"}),
    "human_approved_blocked_v1_paused": frozenset({"stale_conflict"}),
    "human_approved_blocked_awaiting_03c": frozenset({"stale_conflict"}),
    "human_approved_blocked_policy_redline": frozenset({"stale_conflict"}),
    "human_rejected": frozenset(),
    "exported_for_manual_pr": frozenset(),
}

# Local synthetic demo accounts (provider='demo_local', strictly restricted to loopback synthetic_demo_mode).
DEFAULT_LOCAL_USERS = (
    ("contrib_a", "贡献者 A", "contributor", "demo_local", "demo_local:contrib_a"),
    ("contrib_b", "贡献者 B", "contributor", "demo_local", "demo_local:contrib_b"),
    ("reviewer_a", "审核员 A", "admin", "demo_local", "demo_local:reviewer_a"),
    ("reviewer_b", "审核员 B", "admin", "demo_local", "demo_local:reviewer_b"),
)

# Local loopback one-time-token accounts (provider='local_token', strictly restricted to loopback local_token_mode).
# Uses the existing two-role schema ('admin' for maintainer/reviewer, 'contributor' for drafter) to preserve
# strict two-person anti-self-review boundaries without altering schema constraints.
DEFAULT_LOCAL_TOKEN_USERS = (
    ("local_maintainer", "本机维护者", "admin", "local_token", "local_token:local_maintainer"),
    ("local_contributor", "本机贡献者", "contributor", "local_token", "local_token:local_contributor"),
)


def assert_transition_allowed(from_status: str, to_status: str) -> None:
    allowed = ALLOWED_TRANSITIONS.get(from_status, frozenset())
    if to_status not in allowed:
        raise WorkbenchError(
            409,
            "INVALID_STATE",
            f"State transition '{from_status}' -> '{to_status}' is forbidden",
        )


def open_connection(db_path: Path) -> sqlite3.Connection:
    conn = sqlite3.connect(str(db_path), timeout=30.0, isolation_level=None)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")
    conn.execute("PRAGMA journal_mode = WAL")
    conn.execute("PRAGMA synchronous = FULL")
    return conn


@contextmanager
def write_tx(db_path: Path) -> Iterator[sqlite3.Connection]:
    conn = open_connection(db_path)
    try:
        conn.execute("BEGIN IMMEDIATE")
        yield conn
        conn.execute("COMMIT")
    except BaseException:
        try:
            conn.execute("ROLLBACK")
        except sqlite3.Error:
            pass
        raise
    finally:
        conn.close()


@contextmanager
def read_conn(db_path: Path) -> Iterator[sqlite3.Connection]:
    conn = open_connection(db_path)
    try:
        yield conn
    finally:
        conn.close()


def verify_runtime_binding(conn: sqlite3.Connection, binding: dict[str, str]) -> None:
    try:
        actual = dict(conn.execute("SELECT key, value FROM workbench_settings"))
    except sqlite3.DatabaseError as exc:
        raise WorkbenchError(403, "SYNTHETIC_WORKSPACE_REQUIRED", "Cannot verify existing runtime identity") from exc
    if any(actual.get(key) != value for key, value in binding.items()):
        raise WorkbenchError(403, "SYNTHETIC_WORKSPACE_REQUIRED", "Runtime identity or trusted baseline mismatch")


def init_database(
    db_path: Path,
    *,
    default_enabled: bool,
    binding: dict[str, str],
    local_token_mode: bool = False,
) -> None:
    db_path.parent.mkdir(parents=True, exist_ok=True)
    existing = db_path.exists()
    if existing:
        # Never backfill missing identity fields from an unverified workspace.
        with read_conn(db_path) as conn:
            verify_runtime_binding(conn, binding)
    status_check = ", ".join(f"'{s}'" for s in ALL_STATUSES)
    ddl_conn = open_connection(db_path)
    try:
        ddl_conn.executescript(
            f"""
            CREATE TABLE IF NOT EXISTS workbench_settings (
                key TEXT PRIMARY KEY,
                value TEXT NOT NULL,
                updated_at TEXT NOT NULL
            );

            CREATE TABLE IF NOT EXISTS users (
                user_id TEXT PRIMARY KEY,
                display_name TEXT NOT NULL,
                role TEXT NOT NULL CHECK (role IN ('contributor', 'admin')),
                auth_provider TEXT NOT NULL,
                external_subject TEXT UNIQUE NOT NULL,
                active INTEGER NOT NULL DEFAULT 1 CHECK (active IN (0, 1))
            );

            CREATE TABLE IF NOT EXISTS sessions (
                session_id TEXT PRIMARY KEY,
                user_id TEXT NOT NULL REFERENCES users(user_id),
                csrf_token TEXT NOT NULL,
                created_at TEXT NOT NULL,
                expires_at TEXT NOT NULL,
                revoked INTEGER NOT NULL DEFAULT 0 CHECK (revoked IN (0, 1))
            );

            CREATE TABLE IF NOT EXISTS submissions (
                id TEXT PRIMARY KEY,
                kind TEXT NOT NULL CHECK (kind IN ('edit_car', 'new_car')),
                submission_mode TEXT NOT NULL DEFAULT 'standard'
                    CHECK (submission_mode IN ('standard', 'high_risk_proposal')),
                target_car_id TEXT NOT NULL,
                title TEXT NOT NULL,
                summary_note TEXT NOT NULL,
                author_id TEXT NOT NULL REFERENCES users(user_id),
                participant_user_ids_json TEXT NOT NULL,
                status TEXT NOT NULL CHECK (status IN ({status_check})),
                version INTEGER NOT NULL DEFAULT 1 CHECK (version >= 1),
                base_commit TEXT NOT NULL,
                base_catalog_raw_sha256 TEXT NOT NULL,
                base_catalog_json_sha256 TEXT NOT NULL,
                base_car_sha256 TEXT,
                payload_json TEXT NOT NULL,
                frozen_rules_digests_json TEXT,
                frozen_base_raw_sha256 TEXT,
                frozen_target_car_sha256 TEXT,
                frozen_updated_at TEXT,
                frozen_candidate_raw_json TEXT,
                frozen_candidate_raw_sha256 TEXT,
                frozen_candidate_json_sha256 TEXT,
                frozen_images_manifest_json TEXT,
                frozen_images_manifest_sha256 TEXT,
                frozen_evidence_bindings_json TEXT,
                frozen_evidence_bindings_sha256 TEXT,
                frozen_diff_json TEXT,
                frozen_diff_sha256 TEXT,
                frozen_structural_diffs_sha256 TEXT,
                risk_class TEXT,
                risk_reasons_json TEXT,
                eligible_03c_scopes_json TEXT,
                validation_errors_json TEXT,
                validation_warnings_json TEXT,
                human_approved_by TEXT REFERENCES users(user_id),
                human_approved_at TEXT,
                last_review_reason TEXT,
                export_bundle_name TEXT,
                created_at TEXT NOT NULL,
                updated_at TEXT NOT NULL
            );

            CREATE TABLE IF NOT EXISTS evidence_assets (
                asset_id TEXT PRIMARY KEY,
                submission_id TEXT NOT NULL REFERENCES submissions(id) ON DELETE CASCADE,
                car_id TEXT NOT NULL,
                owner_id TEXT NOT NULL REFERENCES users(user_id),
                staging_key TEXT UNIQUE NOT NULL,
                canonical_url TEXT NOT NULL,
                repo_rel_path TEXT NOT NULL,
                sha256 TEXT NOT NULL,
                size_bytes INTEGER NOT NULL,
                width INTEGER NOT NULL,
                height INTEGER NOT NULL,
                caption TEXT NOT NULL,
                category TEXT NOT NULL,
                source_note TEXT NOT NULL,
                bound_field_path TEXT NOT NULL,
                created_at TEXT NOT NULL,
                deleted INTEGER NOT NULL DEFAULT 0 CHECK (deleted IN (0, 1))
            );

            CREATE TABLE IF NOT EXISTS version_requests (
                id TEXT PRIMARY KEY,
                base_commit TEXT NOT NULL,
                car_id TEXT NOT NULL,
                author_id TEXT NOT NULL REFERENCES users(user_id),
                revision INTEGER NOT NULL,
                state TEXT NOT NULL CHECK(state IN
                    ('draft','submitted','reviewing','returned','approved','rejected','cancelled')),
                proposal TEXT NOT NULL,
                reviewer_id TEXT REFERENCES users(user_id),
                reason TEXT NOT NULL DEFAULT '',
                device_digest TEXT,
                lease_until INTEGER NOT NULL DEFAULT 0,
                updated_at TEXT NOT NULL
            );
            CREATE UNIQUE INDEX IF NOT EXISTS one_open_version_request
                ON version_requests(base_commit, car_id)
                WHERE state IN ('draft','submitted','reviewing','returned');
            CREATE TABLE IF NOT EXISTS approved_versions (
                request_id TEXT PRIMARY KEY REFERENCES version_requests(id),
                base_commit TEXT NOT NULL,
                car_id TEXT NOT NULL,
                mapping_revision INTEGER NOT NULL,
                mapping TEXT NOT NULL,
                UNIQUE(base_commit, car_id, mapping_revision)
            );
            CREATE TABLE IF NOT EXISTS draft_devices (
                submission_id TEXT NOT NULL REFERENCES submissions(id),
                user_id TEXT NOT NULL REFERENCES users(user_id),
                digest TEXT NOT NULL,
                expires INTEGER NOT NULL,
                PRIMARY KEY(submission_id, user_id)
            );
            CREATE TABLE IF NOT EXISTS submission_reviewers (
                submission_id TEXT PRIMARY KEY REFERENCES submissions(id),
                reviewer_id TEXT NOT NULL REFERENCES users(user_id)
            );
            CREATE TABLE IF NOT EXISTS submission_versions (
                submission_id TEXT PRIMARY KEY REFERENCES submissions(id),
                version_id TEXT NOT NULL,
                mapping_revision INTEGER NOT NULL
            );

            CREATE TABLE IF NOT EXISTS report_leads (
                id TEXT PRIMARY KEY,
                author_id TEXT NOT NULL REFERENCES users(user_id),
                base_commit TEXT NOT NULL,
                car_id TEXT NOT NULL,
                version_id TEXT NOT NULL,
                agency TEXT NOT NULL,
                kind TEXT NOT NULL,
                report_url TEXT NOT NULL,
                note TEXT NOT NULL,
                created_at TEXT NOT NULL,
                received_at TEXT,
                received_by TEXT REFERENCES users(user_id)
            );
            CREATE TABLE IF NOT EXISTS report_lead_versions (
                lead_id TEXT PRIMARY KEY REFERENCES report_leads(id),
                mapping_revision INTEGER NOT NULL
            );
            CREATE INDEX IF NOT EXISTS report_leads_car ON report_leads(car_id, created_at);

            CREATE TABLE IF NOT EXISTS idempotency_keys (
                user_id TEXT NOT NULL,
                action TEXT NOT NULL,
                target_id TEXT NOT NULL,
                idempotency_key TEXT NOT NULL,
                request_hash TEXT NOT NULL,
                status_code INTEGER NOT NULL,
                response_json TEXT NOT NULL,
                created_at TEXT NOT NULL,
                PRIMARY KEY (user_id, action, target_id, idempotency_key)
            );

            CREATE TABLE IF NOT EXISTS review_events (
                seq INTEGER PRIMARY KEY,
                event_id TEXT UNIQUE NOT NULL,
                submission_id TEXT,
                actor_id TEXT NOT NULL,
                actor_role TEXT NOT NULL,
                action TEXT NOT NULL,
                from_status TEXT,
                to_status TEXT,
                reason TEXT NOT NULL,
                base_commit TEXT NOT NULL,
                candidate_json_sha256 TEXT,
                diff_sha256 TEXT,
                risk_class TEXT,
                submission_version INTEGER,
                metadata_json TEXT NOT NULL,
                created_at TEXT NOT NULL,
                prev_hash TEXT NOT NULL,
                event_hash TEXT NOT NULL
            );

            CREATE TRIGGER IF NOT EXISTS trg_review_events_no_update
            BEFORE UPDATE ON review_events
            BEGIN
                SELECT RAISE(ABORT, 'AUDIT_APPEND_ONLY_UPDATE_FORBIDDEN');
            END;

            CREATE TRIGGER IF NOT EXISTS trg_review_events_no_delete
            BEFORE DELETE ON review_events
            BEGIN
                SELECT RAISE(ABORT, 'AUDIT_APPEND_ONLY_DELETE_FORBIDDEN');
            END;

            CREATE TABLE IF NOT EXISTS release_ledger_mirror (
                base_commit TEXT PRIMARY KEY,
                export_count INTEGER NOT NULL,
                ledger_seal TEXT NOT NULL,
                updated_at TEXT NOT NULL
            );

            CREATE TABLE IF NOT EXISTS export_jobs (
                job_id TEXT PRIMARY KEY,
                submission_id TEXT NOT NULL REFERENCES submissions(id),
                base_commit TEXT NOT NULL,
                actor_id TEXT NOT NULL,
                actor_role TEXT NOT NULL,
                expected_version INTEGER NOT NULL,
                idempotency_key TEXT NOT NULL,
                request_hash TEXT NOT NULL,
                bundle_name TEXT UNIQUE NOT NULL,
                staging_path TEXT NOT NULL,
                final_path TEXT NOT NULL,
                expected_manifest_sha256 TEXT NOT NULL,
                reservation_id TEXT NOT NULL,
                synthetic_demo_only INTEGER NOT NULL DEFAULT 0 CHECK (synthetic_demo_only IN (0, 1)),
                state TEXT NOT NULL CHECK (state IN ('reserved', 'cancelled', 'staged', 'ledger_committed', 'published', 'completed')),
                original_ledger_json TEXT NOT NULL,
                reserved_ledger_json TEXT NOT NULL,
                committed_ledger_json TEXT NOT NULL,
                manual_pr_summary_json TEXT NOT NULL,
                candidate_json_sha256 TEXT NOT NULL,
                diff_sha256 TEXT NOT NULL,
                risk_class TEXT NOT NULL,
                audit_event_seq INTEGER,
                audit_event_count INTEGER,
                audit_event_hash TEXT,
                created_at TEXT NOT NULL,
                updated_at TEXT NOT NULL
            );
            CREATE UNIQUE INDEX IF NOT EXISTS active_export_per_submission
                ON export_jobs(submission_id) WHERE state <> 'cancelled';
            CREATE UNIQUE INDEX IF NOT EXISTS export_event_binding
                ON export_jobs(audit_event_seq) WHERE audit_event_seq IS NOT NULL;

            CREATE TABLE IF NOT EXISTS pending_file_deletions (
                asset_id TEXT PRIMARY KEY REFERENCES evidence_assets(asset_id),
                submission_id TEXT NOT NULL REFERENCES submissions(id),
                file_path TEXT UNIQUE NOT NULL,
                attempts INTEGER NOT NULL DEFAULT 0,
                last_error TEXT,
                created_at TEXT NOT NULL
            );

            CREATE TABLE IF NOT EXISTS pending_anchor_syncs (
                id INTEGER PRIMARY KEY CHECK (id = 1),
                prev_seq INTEGER NOT NULL,
                prev_event_hash TEXT NOT NULL,
                target_seq INTEGER NOT NULL,
                target_event_count INTEGER NOT NULL,
                target_event_hash TEXT NOT NULL,
                action TEXT NOT NULL,
                idempotency_user_id TEXT,
                idempotency_action TEXT,
                idempotency_target_id TEXT,
                idempotency_key TEXT,
                idempotency_request_hash TEXT,
                idempotency_status_code INTEGER,
                idempotency_response_json TEXT,
                created_at TEXT NOT NULL
            );

            CREATE TABLE IF NOT EXISTS ai_candidate_batches (
                batch_id TEXT PRIMARY KEY,
                submission_id TEXT NOT NULL REFERENCES submissions(id) ON DELETE CASCADE,
                car_id TEXT NOT NULL,
                imported_by TEXT NOT NULL REFERENCES users(user_id),
                base_commit TEXT NOT NULL,
                active_base_commit TEXT NOT NULL,
                model_name TEXT NOT NULL,
                prompt_version TEXT NOT NULL,
                adapter_mode TEXT NOT NULL,
                generated_at TEXT NOT NULL,
                bundle_sha256 TEXT NOT NULL,
                item_count INTEGER NOT NULL CHECK (item_count >= 1 AND item_count <= 200),
                created_at TEXT NOT NULL
            );
            CREATE INDEX IF NOT EXISTS idx_ai_candidate_batches_submission
                ON ai_candidate_batches(submission_id, created_at DESC, batch_id DESC);

            CREATE TABLE IF NOT EXISTS ai_candidate_items (
                item_pk TEXT PRIMARY KEY,
                batch_id TEXT NOT NULL REFERENCES ai_candidate_batches(batch_id) ON DELETE CASCADE,
                submission_id TEXT NOT NULL REFERENCES submissions(id) ON DELETE CASCADE,
                item_index INTEGER NOT NULL CHECK (item_index >= 0),
                item_id TEXT NOT NULL,
                question_id TEXT NOT NULL,
                target_field_key TEXT NOT NULL,
                extractability TEXT NOT NULL CHECK (
                    extractability IN ('text_ok', 'visual_icon_table', 'scan_image_pdf', 'garbled_font_map')
                ),
                status TEXT NOT NULL CHECK (
                    status IN ('ready', 'manual_required', 'manual_visual_required')
                ),
                payload_json TEXT NOT NULL,
                disposition TEXT NOT NULL DEFAULT 'pending_review' CHECK (
                    disposition IN ('pending_review', 'adopted_to_form', 'ignored', 'manual_filled')
                ),
                disposition_note TEXT NOT NULL DEFAULT '',
                disposed_by TEXT REFERENCES users(user_id),
                disposed_at TEXT,
                UNIQUE (batch_id, item_id)
            );
            CREATE INDEX IF NOT EXISTS idx_ai_candidate_items_batch
                ON ai_candidate_items(batch_id, item_index ASC);
            CREATE INDEX IF NOT EXISTS idx_ai_candidate_items_submission
                ON ai_candidate_items(submission_id, item_pk);
            """
        )
    finally:
        ddl_conn.close()

    with write_tx(db_path) as conn:
        now = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
        if not existing:
            # A restart must never re-enable an existing runtime with a missing switch.
            conn.execute(
                "INSERT INTO workbench_settings (key, value, updated_at) VALUES ('WORKBENCH_ENABLED', ?, ?)",
                ("true" if default_enabled else "false", now),
            )
            conn.executemany(
                "INSERT INTO workbench_settings (key, value, updated_at) VALUES (?, ?, ?)",
                [(key, value, now) for key, value in binding.items()],
            )
        verify_runtime_binding(conn, binding)
        for uid, name, role, provider, sub in DEFAULT_LOCAL_USERS:
            conn.execute(
                """
                INSERT OR IGNORE INTO users (user_id, display_name, role, auth_provider, external_subject, active)
                VALUES (?, ?, ?, ?, ?, 1)
                """,
                (uid, name, role, provider, sub),
            )
        if local_token_mode:
            for uid, name, role, provider, sub in DEFAULT_LOCAL_TOKEN_USERS:
                conn.execute(
                    """
                    INSERT OR IGNORE INTO users (user_id, display_name, role, auth_provider, external_subject, active)
                    VALUES (?, ?, ?, ?, ?, 1)
                    """,
                    (uid, name, role, provider, sub),
                )
