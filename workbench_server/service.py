"""Core WorkbenchService implementing SQLite state machine, complete snapshot freezing,
stable HMAC key + serialized audit anchor, reserve-first opaque export, and transactional evidence CAS."""
from __future__ import annotations

from datetime import datetime, timezone
import hashlib
import json
from pathlib import Path
import re
import secrets
import shutil
import sqlite3
import stat
from types import SimpleNamespace
import unicodedata
from typing import Any, Callable

from .ai_candidates import (
    MAX_BUNDLE_BYTES,
    MAX_BUNDLE_ITEMS,
    insert_candidate_batch_in_tx,
    is_item_adoptable_to_form,
    list_candidate_batches,
    serialize_batch_row,
    serialize_item_row,
    validate_and_parse_bundle,
    validate_disposition_input,
)
from .audit import (
    GENESIS_PREV_HASH,
    acquire_file_lock,
    append_review_event_in_tx,
    canonical_json_bytes,
    load_or_init_stable_hmac_secret,
    replay_request_digest,
    verify_anchor_for_pending_recovery,
    verify_anchor_matches_db_tip_in_tx,
    verify_audit_chain,
    write_anchor_file,
)
from .auth import (
    AuthManager,
    AuthenticatedSession,
    classify_review_identity,
    enforce_export_identity_policy,
    enforce_no_self_review,
    require_admin,
    session_public_dict,
)
from .config import (
    WorkbenchConfig,
    check_no_links_in_path,
    inspect_runtime_database,
    validate_outside_repo_no_links,
    validate_synthetic_workspace_marker,
)
from .db import (
    BLOCKED_APPROVED_STATUSES,
    EDITABLE_STATUSES,
    assert_transition_allowed,
    init_database,
    read_conn,
    verify_runtime_binding,
    write_tx,
)
from .errors import WorkbenchError
from .report_leads import validate_lead
from . import versions, version_exchange
from .evidence import (
    ImageDecodeLimiter,
    VALID_EVIDENCE_CATEGORIES,
    sanitize_and_reencode_image,
    validate_bound_field_path,
    validate_car_id,
)
from .exporter import (
    _write_ledger_atomic,
    build_reserved_and_committed_ledgers,
    cleanup_empty_export_staging_root,
    export_staging_path,
    generate_opaque_bundle_name,
    init_release_ledger_if_brand_new,
    load_and_verify_ledger,
    job_ledgers,
    persist_ledger_and_mirror,
    publish_staged_bundle_exclusively,
    stage_sanitized_export_bundle,
    verify_bundle_dir_integrity,
    verify_ledger_for_recovery,
)
from .rules_engine import (
    EvaluationResult,
    TrustedRulesEngine,
    validate_car_payload_strict,
    validate_frozen_diff_structure,
)


# The audit describes the outcome. The recovery record uses the caller's operation
# so retries have the same scope as the live request, including older pending rows.
def _pending_action(event_action: str) -> str:
    if event_action in ("approve_human", "request_changes", "reject"):
        return "review:" + event_action
    if event_action.startswith("version_") and event_action not in (
        "version_package", "version_rebind", "version_release_rehearsal",
    ):
        return "version_request"
    return {
        "draft_created": "create_submission",
        "draft_updated": "update_draft",
        "submitted": "submit",
        "submit_validation_failed": "submit",
        "evidence_uploaded": "upload_evidence",
        "evidence_deleted": "delete_evidence",
        "ai_candidates_imported": "import_ai_candidates",
        "ai_candidate_disposed": "dispose_ai_candidate",
        "exported_for_manual_pr": "export_submission",
    }.get(event_action, event_action)


def _utc_now() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def _text_input(value: Any, field: str) -> str:
    # Never turn a JSON object or boolean into an apparently deliberate edit.
    if not isinstance(value, str):
        raise WorkbenchError(400, "VALIDATION_ERROR", f"{field} must be a string")
    return value


# The export event and version bump are durable before the external anchor
# and replay receipt. Filter and paginate by the same state readers will see.
# Either remaining record is enough to withhold success, even if recovery
# froze. Older completed submissions need not have an export_jobs row.
_SUBMISSION_READS = """(
    SELECT s.*, CASE WHEN s.status = 'exported_for_manual_pr' AND (
        EXISTS (SELECT 1 FROM export_jobs j WHERE j.submission_id = s.id
                AND j.state <> 'cancelled' AND j.state <> 'completed')
        OR EXISTS (SELECT 1 FROM pending_anchor_syncs p JOIN review_events e ON e.seq = p.target_seq
                   WHERE p.id = 1 AND e.submission_id = s.id AND e.action = 'exported_for_manual_pr')
    ) THEN 'exporting_manual_pr' ELSE s.status END AS read_status
    FROM submissions s
)"""


def _submission_for_reader(item: dict[str, Any], read_status: str) -> dict[str, Any]:
    if read_status != item["status"]:
        # Keep the pre-completion revision so the eventual receipt advances it.
        # The full stored event remains available through the audit endpoint.
        item["status"] = read_status
        item["version"] -= 1
        if "reviewHistory" in item:
            item["reviewHistory"] = [e for e in item["reviewHistory"] if e["action"] != "exported_for_manual_pr"]
    return item


def _sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def _lead_state_digest(conn: sqlite3.Connection, lead_id: str) -> str:
    # A receipt contains just the ID and state. Check its private source and version
    # as well, without including the submitted text or author in review history.
    row = conn.execute(
        """SELECT l.id, l.author_id, l.base_commit, l.car_id, l.version_id, l.agency, l.kind,
                  l.report_url, l.note, l.created_at, l.received_at, l.received_by, v.mapping_revision
           FROM report_leads l LEFT JOIN report_lead_versions v ON v.lead_id=l.id
           WHERE l.id=?""",
        (lead_id,),
    ).fetchone()
    if not row:
        raise WorkbenchError(409, "AUDIT_ANCHOR_FROZEN", "Missing pending report lead")
    return _sha256_bytes(canonical_json_bytes(dict(row)))


def _upload_receipt(asset: sqlite3.Row, version: int) -> dict[str, Any]:
    return {
        "assetId": asset["asset_id"],
        "submissionId": asset["submission_id"],
        "carId": asset["car_id"],
        "canonicalUrl": asset["canonical_url"],
        "repoRelPath": asset["repo_rel_path"],
        "sha256": asset["sha256"],
        "sizeBytes": asset["size_bytes"],
        "width": asset["width"],
        "height": asset["height"],
        "caption": asset["caption"],
        "category": asset["category"],
        "sourceNote": asset["source_note"],
        "boundFieldPath": asset["bound_field_path"],
        "previewUrl": f"/api/workbench/evidence/{asset['asset_id']}",
        "submissionVersion": version,
    }


def _check_regular_file(path: Path) -> None:
    check_no_links_in_path(path, allow_missing_leaf=False)
    st = path.lstat()
    if not stat.S_ISREG(st.st_mode):
        raise WorkbenchError(409, "STALE_CONFLICT", f"Non-regular file rejected: {path.name}")


def _car_key(text: str) -> str:
    return "".join(unicodedata.normalize("NFKC", text).casefold().split())


def _new_car_identity(car: dict[str, Any]) -> tuple[str, str, str]:
    if not all(isinstance(car.get(k), str) and car[k].strip() for k in ("brand", "model", "code")):
        raise WorkbenchError(400, "VALIDATION_ERROR", "Missing new car identity")
    brand, model, code = (_car_key(car[k]) for k in ("brand", "model", "code"))
    return brand, model.removeprefix(brand) or model, code


def _check_new_car(conn: sqlite3.Connection, catalog: dict, car: dict[str, Any],
                   current_id: str | None = None) -> None:
    """Run inside the save transaction, after replay detection. Never merge by name."""
    brand, model, code = _new_car_identity(car)

    def compare(other: dict[str, Any]) -> None:
        other_brand, other_model, other_code = _new_car_identity(other)
        if (brand, model) == (other_brand, other_model):
            raise WorkbenchError(409, "CAR_ALREADY_LISTED", "Matching car or proposal")
        if car["id"] == other["id"] or code == other_code:
            raise WorkbenchError(409, "CAR_IDENTIFIER_CONFLICT", "Car identifier unavailable")

    for entry in catalog.values():
        compare(entry["record"])
    for row in conn.execute(
        "SELECT id, payload_json, status FROM submissions WHERE kind='new_car'"
    ):
        if row["id"] == current_id:
            continue
        other = json.loads(row["payload_json"])
        if row["status"] == "human_rejected":
            # A fresh proposal may reuse the name, never the rejected submission's identifier.
            if other["id"] == car["id"]:
                raise WorkbenchError(409, "CAR_IDENTIFIER_CONFLICT", "Car identifier unavailable")
            continue
        compare(other)


class WorkbenchService:
    """Single-node isolated editing & human-review service."""

    def __init__(self, config: WorkbenchConfig) -> None:
        self.config = config
        validate_outside_repo_no_links(self.config.runtime_dir, self.config.repo_root, label="runtime_dir")
        validate_outside_repo_no_links(self.config.staging_dir, self.config.repo_root, label="staging_dir")
        validate_outside_repo_no_links(self.config.export_dir, self.config.repo_root, label="export_dir")
        storage = (config.staging_dir, config.export_dir)
        before = inspect_runtime_database(config.db_path, extra_storage=storage)

        self.config.runtime_dir.mkdir(parents=True, exist_ok=True)
        self.config.staging_dir.mkdir(parents=True, exist_ok=True)
        self.config.export_dir.mkdir(parents=True, exist_ok=True)

        marker = validate_synthetic_workspace_marker(config.repo_root, config.base_commit) if config.synthetic_demo_mode else None
        self._binding = {
            "ACTIVE_BASE_COMMIT": config.base_commit,
            "WORKSPACE_MODE": "synthetic" if marker else "external",
        }
        if marker:
            self._binding.update(
                SYNTHETIC_WORKSPACE_ID=str(marker["workspaceId"]),
                SYNTHETIC_WORKSPACE_NAME=str(marker["workspaceName"]),
                SYNTHETIC_WORKSPACE_PATH_SHA256=_sha256_bytes(str(config.repo_root.resolve()).encode("utf-8")),
                SYNTHETIC_CATALOG_SHA256=str(marker["catalogCanonicalSha256"]),
            )
        self.rules = TrustedRulesEngine(config.repo_root, config.base_commit, config.trusted_rules_cache_dir)
        if marker:
            snap, _, _ = self.rules.read_base_snapshot(config.base_commit)
            if marker["catalogCanonicalSha256"] != snap["jsonSha256"]:
                raise WorkbenchError(403, "SYNTHETIC_WORKSPACE_REQUIRED", "Synthetic catalog baseline digest mismatch")
        # Materializing the pinned rules can take time. Recheck before SQLite
        # can create a database in a directory that changed during startup.
        after = inspect_runtime_database(config.db_path, extra_storage=storage)
        if before.get("", ())[2:] != after.get("", ())[2:]:  # device and file ID, or absent
            raise WorkbenchError(409, "RUNTIME_DB_CHANGED", "启动期间主库发生变化，请停止工作台并核对运行目录。")
        init_database(
            config.db_path,
            default_enabled=config.default_enabled,
            binding=self._binding,
            local_token_mode=config.local_token_mode,
        )

        # Determine if DB is genuinely brand new (zero audit events, zero exports, zero mirrors, no anchor/ledger).
        with read_conn(self.config.db_path) as conn:
            event_cnt = int(conn.execute("SELECT COUNT(*) FROM review_events").fetchone()[0])
            mirror_cnt = int(conn.execute("SELECT COUNT(*) FROM release_ledger_mirror").fetchone()[0])
            export_cnt = int(
                conn.execute(
                    "SELECT COUNT(*) FROM submissions WHERE status = 'exported_for_manual_pr' OR export_bundle_name IS NOT NULL"
                ).fetchone()[0]
            )
        is_brand_new = (
            event_cnt == 0
            and mirror_cnt == 0
            and export_cnt == 0
            and not self.config.anchor_path.exists()
            and not self.config.ledger_path.exists()
        )

        # P1-1: Load stable out-of-repo HMAC secret; ONLY create on genuinely brand-new empty DB.
        self._hmac_secret: bytes | None = load_or_init_stable_hmac_secret(
            self.config.secret_key_path,
            explicit_secret=self.config.hmac_secret,
            allow_initial_create=is_brand_new,
        )

        self.auth = AuthManager(self.config)

        self.decode_limiter = ImageDecodeLimiter(
            max_concurrent=self.config.max_concurrent_image_decodes,
            max_waiting=self.config.max_waiting_image_decodes,
        )
        # Optional test hooks for deterministic fault injection (None / 0.0 in normal operation).
        self._test_hook_before_export_commit: Callable[[], None] | None = None
        self._test_hook_before_export_ledger_write: Callable[[], None] | None = None
        self._test_hook_before_export_publish: Callable[[], None] | None = None
        self._test_hook_before_export_anchor_sync: Callable[[], None] | None = None
        self._test_hook_before_upload_commit: Callable[[], None] | None = None
        self._test_hook_before_upload_anchor_sync: Callable[[], None] | None = None
        self._test_hook_before_delete_commit: Callable[[], None] | None = None
        self._test_hook_before_delete_anchor_sync: Callable[[], None] | None = None
        self._test_image_decode_delay_seconds: float = 0.0

        # P1-5: Initialize genesis external anchor ONLY for genuinely brand-new empty DB (never recreate on non-empty DB!).
        if is_brand_new and self._hmac_secret is not None:
            with acquire_file_lock(self.config.anchor_lock_path):
                if not self.config.anchor_path.exists():
                    write_anchor_file(
                        self.config.anchor_path,
                        seq=0,
                        event_count=0,
                        latest_event_hash=GENESIS_PREV_HASH,
                        base_commit=self.config.base_commit,
                        hmac_secret=self._hmac_secret,
                    )

        # P1-1: Initialize empty release ledger ONLY for brand-new DB with zero prior exports.
        with acquire_file_lock(self.config.ledger_lock_path):
            with write_tx(self.config.db_path) as conn:
                init_release_ledger_if_brand_new(
                    self.config.ledger_path,
                    conn,
                    base_commit=self.config.base_commit,
                    hmac_secret=self._hmac_secret,
                )

        # P1-R2-01 & R2-08: Deterministically roll forward any persisted incomplete exports or pending anchor syncs on startup.
        # If external ledger/anchor/key was tampered or deleted, keep fail-closed frozen state without crashing constructor.
        try:
            self.reconcile_incomplete_exports()
        except WorkbenchError:
            pass

    def close(self) -> None:
        self.decode_limiter.shutdown()

    @property
    def hmac_secret(self) -> bytes | None:
        return self._hmac_secret

    # ── Runtime kill switch (fail-closed) ──────────────────────────────────────

    def _is_enabled_in_conn(self, conn: sqlite3.Connection) -> bool:
        try:
            # Do not advertise a switch-on while its audit record is unresolved.
            row = conn.execute(
                """SELECT value FROM workbench_settings WHERE key = 'WORKBENCH_ENABLED'
                   AND NOT EXISTS (SELECT 1 FROM pending_anchor_syncs WHERE action = 'kill_switch_updated')"""
            ).fetchone()
            return row is not None and str(row["value"]) == "true"
        except Exception:
            return False

    def is_enabled(self) -> bool:
        try:
            with read_conn(self.config.db_path) as conn:
                return self._is_enabled_in_conn(conn)
        except Exception:
            return False

    def require_enabled(self, conn: sqlite3.Connection | None = None) -> None:
        ok = self._is_enabled_in_conn(conn) if conn is not None else self.is_enabled()
        if not ok:
            raise WorkbenchError(
                503,
                "WORKBENCH_DISABLED",
                "Workbench write and export operations are disabled (fail-closed kill switch)",
            )

    def set_enabled(self, session: AuthenticatedSession, enabled: bool, reason: str) -> dict[str, Any]:
        require_admin(session)
        if not isinstance(enabled, bool):
            raise WorkbenchError(400, "VALIDATION_ERROR", "enabled must be boolean")
        reason_clean = _text_input(reason, "reason").strip()
        if not reason_clean:
            raise WorkbenchError(400, "VALIDATION_ERROR", "reason is required for kill-switch change")
        now = _utc_now()
        with acquire_file_lock(self.config.anchor_lock_path):
            self._reconcile_pending_anchor_under_lock()
            with write_tx(self.config.db_path) as conn:
                prev_row = conn.execute(
                    "SELECT value FROM workbench_settings WHERE key = 'WORKBENCH_ENABLED'"
                ).fetchone()
                prev_val = str(prev_row["value"]) if prev_row else "false"
                new_val = "true" if enabled else "false"
                conn.execute(
                    """
                    INSERT OR REPLACE INTO workbench_settings (key, value, updated_at)
                    VALUES ('WORKBENCH_ENABLED', ?, ?)
                    """,
                    (new_val, now),
                )
                evt, total_events = append_review_event_in_tx(
                    conn,
                    anchor_path=self.config.anchor_path,
                    hmac_secret=self._hmac_secret,
                    submission_id=None,
                    actor_id=session.user_id,
                    actor_role=session.role,
                    action="kill_switch_updated",
                    from_status=prev_val,
                    to_status=new_val,
                    reason=reason_clean,
                    base_commit=self.get_active_base_commit(conn),
                    metadata={"enabled": enabled},
                )
                self._record_pending_anchor_in_tx(conn, evt=evt, total_events=total_events, action=evt["action"])
            self._finish_pending_anchor_under_lock(required=True)
        return {"enabled": enabled, "updatedAt": now}

    def get_active_base_commit(self, conn: sqlite3.Connection | None = None) -> str:
        if conn is None:
            with read_conn(self.config.db_path) as current:
                return self.get_active_base_commit(current)
        verify_runtime_binding(conn, self._binding)
        return self.config.base_commit

    def _sync_anchor_under_lock(self, seq: int, event_count: int, event_hash: str) -> None:
        assert self._hmac_secret is not None
        write_anchor_file(
            self.config.anchor_path,
            seq=seq,
            event_count=event_count,
            latest_event_hash=event_hash,
            base_commit=self.config.base_commit,
            hmac_secret=self._hmac_secret,
        )

    def _record_pending_anchor_in_tx(
        self,
        conn: sqlite3.Connection,
        *,
        evt: dict[str, Any],
        total_events: int,
        action: str,
        user_id: str | None = None,
        target_id: str | None = None,
        idempotency_key: str | None = None,
        request_hash: str | None = None,
        status_code: int | None = None,
        response: dict[str, Any] | None = None,
    ) -> None:
        """Commit the sync intent and optional replay receipt in the same transaction as the event."""
        if action != _pending_action(evt["action"]):
            raise WorkbenchError(409, "AUDIT_ANCHOR_FROZEN", "Audit action and recovery intent disagree")
        prev_seq = int(evt["seq"]) - 1
        prev_hash = str(evt["prevHash"])
        resp_json = json.dumps(response, ensure_ascii=False, allow_nan=False) if response is not None else None
        conn.execute(
            """
            INSERT INTO pending_anchor_syncs (
                id, prev_seq, prev_event_hash, target_seq, target_event_count, target_event_hash,
                action, idempotency_user_id, idempotency_action, idempotency_target_id,
                idempotency_key, idempotency_request_hash, idempotency_status_code,
                idempotency_response_json, created_at
            ) VALUES (1, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                prev_seq,
                prev_hash,
                int(evt["seq"]),
                int(total_events),
                str(evt["eventHash"]),
                action,
                user_id,
                action if idempotency_key is not None else None,
                target_id,
                idempotency_key,
                request_hash,
                status_code,
                resp_json,
                _utc_now(),
            ),
        )

    def _process_pending_file_deletions(self) -> None:
        """Retry only retired assets after the audit anchor has caught up."""
        with write_tx(self.config.db_path) as conn:
            if conn.execute("SELECT 1 FROM pending_anchor_syncs").fetchone():
                return
            rows = conn.execute(
                """
                SELECT p.*, a.staging_key FROM pending_file_deletions p
                JOIN evidence_assets a ON p.asset_id=a.asset_id AND p.submission_id=a.submission_id
                WHERE a.deleted=1
                """
            ).fetchall()
            for row in rows:
                try:
                    root = validate_outside_repo_no_links(self.config.staging_dir, self.config.repo_root, label="staging_dir")
                    target = Path(row["file_path"])
                    if not re.fullmatch(r"[0-9a-f]{32}\.webp", row["staging_key"]) or target != root / row["staging_key"]:
                        raise WorkbenchError(400, "UNSAFE_PATH", "Retired evidence path mismatch")
                    check_no_links_in_path(target, allow_missing_leaf=True)
                    if target.resolve().parent != root:
                        raise WorkbenchError(400, "UNSAFE_PATH", "Retired evidence outside staging")
                    target.unlink(missing_ok=True)
                    # exists() may suppress access errors. Only ENOENT confirms deletion.
                    try:
                        target.lstat()
                    except FileNotFoundError:
                        conn.execute("DELETE FROM pending_file_deletions WHERE asset_id=?", (row["asset_id"],))
                        continue
                    raise OSError("Evidence file still present")
                except (OSError, WorkbenchError) as exc:
                    conn.execute(
                        "UPDATE pending_file_deletions SET attempts=attempts+1, last_error=? WHERE asset_id=?",
                        (type(exc).__name__, row["asset_id"]),
                    )

    def _reconcile_pending_anchor_under_lock(self, *, required: bool = False) -> dict[str, Any] | None:
        result = self._finish_pending_anchor_under_lock(required=required)
        self._process_pending_file_deletions()
        return result

    def _pending_upload_matches(self, asset: sqlite3.Row) -> bool:
        """A committed upload must still have its exact, independently stored image."""
        if not re.fullmatch(r"[a-f0-9]{32}\.webp", asset["staging_key"]):
            return False
        try:
            root = validate_outside_repo_no_links(self.config.staging_dir, self.config.repo_root, label="staging_dir")
            path = root / asset["staging_key"]
            _check_regular_file(path)
            if path.stat().st_size != asset["size_bytes"]:
                return False
            digest = hashlib.sha256()
            with path.open("rb") as stream:
                for block in iter(lambda: stream.read(65536), b""):
                    digest.update(block)
            return digest.hexdigest() == asset["sha256"]
        except (OSError, WorkbenchError):
            return False

    def _matches_pending_response(self, conn, event, action, metadata, response) -> bool:
        """A pending event is still the DB tip. Check its original result before caching it."""
        sid = event["submission_id"]
        version = event["submission_version"]
        status = event["to_status"]
        if sid is not None and action != "version_package":
            parent = conn.execute(
                "SELECT 1 FROM submissions WHERE id=? AND status=? AND version=? AND base_commit=?",
                (sid, status, version, event["base_commit"]),
            ).fetchone()
            if not parent:
                return False
        if action in ("report_lead_created", "report_lead_received"):
            if _lead_state_digest(conn, metadata["leadId"]) != metadata["leadStateSha256"]:
                return False
            expected = {"id": metadata["leadId"], "status": status}
        elif action == "version_request":
            row = conn.execute(
                "SELECT * FROM version_requests WHERE id=? AND car_id=? AND revision=? AND state=?",
                (metadata["requestId"], metadata["carId"], version, status),
            ).fetchone()
            if not row:
                return False
            # The original actor determines the two viewer-specific fields.
            expected = versions.describe(row, SimpleNamespace(user_id=event["actor_id"]))
        elif action == "version_package":
            # Verify the original package, without re-running the current release rules.
            contents = self.rules._guard.loads_strict(response["contents"])
            digest = metadata["sha256"]
            if (not isinstance(contents, dict) or contents.pop("sha256") != digest
                    or version_exchange.digest(contents) != digest):
                return False
            expected = {"sha256": digest, "contents": version_exchange.encoded({**contents, "sha256": digest}).decode()}
        elif action in ("upload_evidence", "delete_evidence"):
            asset = conn.execute(
                "SELECT * FROM evidence_assets WHERE submission_id=? AND asset_id=? AND deleted=?",
                (sid, metadata["assetId"], int(action == "delete_evidence")),
            ).fetchone()
            if not asset or asset["canonical_url"] != metadata["canonicalUrl"]:
                return False
            if action == "delete_evidence":
                expected = {"deleted": True, "assetId": metadata["assetId"], "submissionVersion": version}
            else:
                if asset["sha256"] != metadata["sha256"] or not self._pending_upload_matches(asset):
                    return False
                expected = _upload_receipt(asset, version)
        elif action == "import_ai_candidates":
            row = conn.execute(
                "SELECT * FROM ai_candidate_batches WHERE submission_id=? AND batch_id=? AND bundle_sha256=?",
                (sid, metadata["batchId"], metadata["bundleSha256"]),
            ).fetchone()
            if not row:
                return False
            items = conn.execute(
                "SELECT * FROM ai_candidate_items WHERE batch_id=? ORDER BY item_index", (row["batch_id"],),
            ).fetchall()
            if len(items) != metadata["itemCount"]:
                return False
            batch = serialize_batch_row(row, items, active_base_commit=event["base_commit"])
            expected = dict(submissionId=sid, targetCarId=row["car_id"], activeBaseCommit=event["base_commit"],
                            baseCommitMismatch=batch["baseCommitMismatch"], batch=batch)
        elif action == "dispose_ai_candidate":
            row = conn.execute(
                "SELECT * FROM ai_candidate_items WHERE submission_id=? AND batch_id=? AND item_pk=? AND disposition=?",
                (sid, metadata["batchId"], metadata["itemPk"], metadata["toDisposition"]),
            ).fetchone()
            if not row:
                return False
            expected = {"submissionId": sid, "item": serialize_item_row(row)}
        else:
            if sid is None:
                return False
            expected = self._build_submission_detail(conn, sid)
        # A Python dict comparison would silently treat true and 1 as the same revision.
        return canonical_json_bytes(response) == canonical_json_bytes(expected)

    def _pending_receipt(self, conn: sqlite3.Connection, event: sqlite3.Row, pending: sqlite3.Row) -> dict | None:
        """Only replay the response for this actor, operation and original target."""
        action = pending["action"]
        if action == "kill_switch_updated":
            setting = conn.execute("SELECT value FROM workbench_settings WHERE key='WORKBENCH_ENABLED'").fetchone()
            state = event["to_status"]
            if (not setting or state not in ("true", "false") or setting["value"] != state
                    or json.loads(event["metadata_json"]).get("enabled") is not (state == "true")):
                raise WorkbenchError(409, "AUDIT_ANCHOR_FROZEN", "Pending switch does not match the stored setting")
        if action in ("export_submission", "export_blocked_high_risk", "stale_conflict_detected",
                      "kill_switch_updated", "version_release_rehearsal"):
            if any(pending[k] is not None for k in pending.keys() if k.startswith("idempotency_")):
                raise WorkbenchError(409, "AUDIT_ANCHOR_FROZEN", "Unexpected pending receipt")
            return None

        metadata = json.loads(event["metadata_json"])
        sid = event["submission_id"]
        target = {
            "create_submission": metadata.get("targetCarId"),
            "version_request": "versions",
            "version_package": "exchange",
            "version_rebind": "exchange",
            "report_lead_created": "inbox",
            "report_lead_received": metadata.get("leadId"),
            "delete_evidence": f"{sid}:{metadata.get('assetId')}",
            "dispose_ai_candidate": f"{sid}:{metadata.get('itemPk')}",
        }.get(action, sid)
        created = action in ("create_submission", "report_lead_created", "upload_evidence", "import_ai_candidates")
        key = pending["idempotency_key"]
        digest = pending["idempotency_request_hash"]
        if (pending["idempotency_user_id"] != event["actor_id"] or pending["idempotency_action"] != action
                or not target or pending["idempotency_target_id"] != target
                or not isinstance(key, str) or not key or len(key) > 128 or key.strip() != key
                or not isinstance(digest, str) or not re.fullmatch(r"[a-f0-9]{64}", digest)
                or metadata.get("digest", digest) != digest or not isinstance(pending["idempotency_response_json"], str)
                or pending["idempotency_status_code"] != (201 if created else 200)):
            raise WorkbenchError(409, "AUDIT_ANCHOR_FROZEN", "Incomplete or inconsistent pending receipt")
        # Only these operations had deferred receipts before replay binding was added.
        legacy = "replayRequestSha256" not in metadata and action in (
            "upload_evidence", "delete_evidence", "import_ai_candidates", "dispose_ai_candidate",
        )
        if not legacy and metadata.get("replayRequestSha256") != replay_request_digest(key, digest):
            raise WorkbenchError(409, "AUDIT_ANCHOR_FROZEN", "Pending receipt does not match the original request")
        try:
            response = self.rules._guard.loads_strict(pending["idempotency_response_json"])
            if not isinstance(response, dict) or not self._matches_pending_response(conn, event, action, metadata, response):
                raise ValueError
        except (KeyError, TypeError, ValueError, RecursionError):
            raise WorkbenchError(409, "AUDIT_ANCHOR_FROZEN", "Unreadable or inconsistent pending receipt") from None
        # The receipt and removal of the pending row commit together. Their coexistence
        # cannot be a legitimate retry, even after a crash following the file replacement.
        prior = conn.execute(
            """SELECT 1 FROM idempotency_keys
               WHERE user_id = ? AND action = ? AND target_id = ? AND idempotency_key = ?""",
            (event["actor_id"], action, target, pending["idempotency_key"]),
        ).fetchone()
        if prior:
            raise WorkbenchError(409, "AUDIT_ANCHOR_FROZEN", "Pending receipt conflicts with cached result")
        return response

    def _finish_pending_anchor_under_lock(self, *, required: bool = False) -> dict[str, Any] | None:
        """Finish the exact audit tail, export and replay record before allowing another append."""
        result = None
        with write_tx(self.config.db_path) as conn:
            pending = conn.execute("SELECT * FROM pending_anchor_syncs WHERE id = 1").fetchone()
            if pending is None:
                if required:
                    raise WorkbenchError(409, "AUDIT_ANCHOR_FROZEN", "Missing pending audit anchor")
                return None
            already_synced = verify_anchor_for_pending_recovery(
                conn,
                anchor_path=self.config.anchor_path,
                hmac_secret=self._hmac_secret,
                prev_seq=pending["prev_seq"],
                prev_event_hash=pending["prev_event_hash"],
                target_seq=pending["target_seq"],
                target_event_count=pending["target_event_count"],
                target_event_hash=pending["target_event_hash"],
                # Only a just-written intent is still under its original writer's lock.
                verify_history=not required,
            )
            event = conn.execute("SELECT * FROM review_events WHERE seq = ?", (pending["target_seq"],)).fetchone()
            is_export = event["action"] == "exported_for_manual_pr"
            if pending["action"] != _pending_action(event["action"]):
                raise WorkbenchError(409, "AUDIT_ANCHOR_FROZEN", "Pending action does not match audit tail")
            response = self._pending_receipt(conn, event, pending)
            if is_export:
                metadata = json.loads(event["metadata_json"])
                job = conn.execute(
                    """
                    SELECT * FROM export_jobs WHERE state = 'published' AND job_id = ? AND submission_id = ?
                    AND audit_event_seq = ? AND audit_event_count = ? AND audit_event_hash = ?
                    AND bundle_name = ? AND actor_id = ? AND expected_version + 1 = ?
                    AND actor_role = ? AND base_commit = ? AND candidate_json_sha256 = ? AND diff_sha256 = ?
                    AND risk_class = ? AND synthetic_demo_only = ?
                    """,
                    (metadata.get("jobId"), event["submission_id"], pending["target_seq"],
                     pending["target_event_count"], pending["target_event_hash"], metadata.get("bundleName"),
                     event["actor_id"], event["submission_version"], event["actor_role"], event["base_commit"],
                     event["candidate_json_sha256"], event["diff_sha256"], event["risk_class"],
                     metadata.get("syntheticDemoOnly")),
                ).fetchone()
                if job is None:
                    raise WorkbenchError(409, "AUDIT_ANCHOR_FROZEN", "Pending export does not match audit tail")
                if (not isinstance(job["idempotency_key"], str) or not isinstance(job["request_hash"], str)
                        or ("replayRequestSha256" in metadata and metadata["replayRequestSha256"] !=
                            replay_request_digest(job["idempotency_key"], job["request_hash"]))):
                    raise WorkbenchError(409, "AUDIT_ANCHOR_FROZEN", "Pending export request changed")
                # File replacement cannot be rolled back by SQLite. Validate the complete
                # receipt first, including recovery triggered by an unrelated draft write.
                result = self._verified_export_receipt(conn, job)

            if not already_synced:
                self._sync_anchor_under_lock(
                    int(pending["target_seq"]), int(pending["target_event_count"]), str(pending["target_event_hash"])
                )

            if is_export:
                self._save_idempotency(
                    conn, user_id=job["actor_id"], action="export", target_id=job["submission_id"],
                    idempotency_key=job["idempotency_key"], request_hash=job["request_hash"],
                    status_code=200, response=result,
                )
                conn.execute(
                    "UPDATE export_jobs SET state = 'completed', updated_at = ? WHERE job_id = ?",
                    (_utc_now(), job["job_id"]),
                )
            elif response is not None:
                self._save_idempotency(
                    conn, user_id=event["actor_id"], action=pending["action"],
                    target_id=pending["idempotency_target_id"], idempotency_key=pending["idempotency_key"],
                    request_hash=pending["idempotency_request_hash"], status_code=pending["idempotency_status_code"],
                    response=response,
                )
            conn.execute("DELETE FROM pending_anchor_syncs WHERE id = 1")
        return result

    def get_health(self) -> dict[str, Any]:
        snap, _, _ = self.rules.read_base_snapshot(self.get_active_base_commit())
        local_token_enabled = self.config.local_token_auth_allowed
        return {
            "enabled": self.is_enabled(),
            "baseCommit": snap["commit"],
            "catalogVersion": snap["metadata"]["version"],
            "catalogUpdatedAt": snap["metadata"]["updatedAt"],
            "carCount": len(snap["cars"]),
            "verifiedCount": len(snap["verified"]),
            "v1Policy": "strict-unverified-non-safety-only",
            "syntheticDemoMode": self.config.synthetic_demo_mode,
            "localTokenAuthEnabled": local_token_enabled,
            "localTokenConsumed": self.auth.local_token_consumed if local_token_enabled else False,
            "localTokenAccounts": self.auth.list_local_token_accounts() if local_token_enabled else [],
        }

    def get_session_state(self, session_id: str | None) -> dict[str, Any]:
        sess = self.auth.get_session(session_id)
        accounts = self.auth.list_local_accounts()
        local_token_enabled = self.config.local_token_auth_allowed
        local_token_consumed = self.auth.local_token_consumed if local_token_enabled else False
        local_token_accounts = self.auth.list_local_token_accounts() if local_token_enabled else []
        if sess is None:
            return {
                "authenticated": False,
                "user": None,
                "accounts": accounts,
                "localTokenAuthEnabled": local_token_enabled,
                "localTokenConsumed": local_token_consumed,
                "localTokenAccounts": local_token_accounts,
            }
        payload = session_public_dict(sess)
        payload["accounts"] = accounts
        payload["localTokenAuthEnabled"] = local_token_enabled
        payload["localTokenConsumed"] = local_token_consumed
        payload["localTokenAccounts"] = local_token_accounts
        return payload

    def _lookup_user_providers(self, conn: sqlite3.Connection, user_ids: set[str]) -> list[str]:
        providers: list[str] = []
        for uid in sorted(user_ids):
            u_row = conn.execute("SELECT auth_provider FROM users WHERE user_id = ?", (uid,)).fetchone()
            providers.append(str(u_row["auth_provider"]) if u_row else "demo_local")
        return providers

    # ── Catalog read for editor ────────────────────────────────────────────────

    def list_base_catalog(self, session: AuthenticatedSession) -> dict[str, Any]:
        _ = session
        with read_conn(self.config.db_path) as conn:
            conn.execute("BEGIN")
            base_commit = self.get_active_base_commit(conn)
            snap, files, _ = self.rules.read_base_snapshot(base_commit)
            index = versions.registry(conn, base_commit, snap)
            revisions = {cid: versions.revision(conn, base_commit, cid) for cid in index}
        cat = self.rules._guard.loads_strict(files[self.rules._guard.CATALOG])
        public = versions.public_rows(snap)
        policy = versions.source_policy(self)
        return {
            "baseCommit": base_commit,
            "baseCatalogJsonSha256": snap["jsonSha256"],
            "version": cat["version"],
            "updatedAt": cat["updatedAt"],
            "cars": cat["cars"],
            "versionSourceHosts": sorted(policy[1]) if policy else [],
            "publishedMappings": public,
            "versionsByCar": {car["id"]: versions.targets(car, index, public) for car in cat["cars"]},
            "versionMappings": {cid: list(rows.values()) for cid, rows in index.items()},
            "mappingRevisions": revisions,
        }

    # ── Idempotency helper ─────────────────────────────────────────────────────

    def _check_idempotency(
        self,
        conn: sqlite3.Connection,
        *,
        user_id: str,
        action: str,
        target_id: str,
        idempotency_key: str | None,
        request_body: Any,
    ) -> tuple[str, str, tuple[int, dict[str, Any]] | None]:
        if not isinstance(idempotency_key, str) or not idempotency_key.strip() or len(idempotency_key.strip()) > 128:
            raise WorkbenchError(400, "IDEMPOTENCY_REQUIRED", "Idempotency-Key header is required (1..128 chars)")
        key = idempotency_key.strip()
        try:
            req_hash = _sha256_bytes(canonical_json_bytes(request_body))
        except (ValueError, RecursionError):
            raise WorkbenchError(400, "INVALID_JSON", "Invalid request data") from None
        row = conn.execute(
            """
            SELECT request_hash, status_code, response_json
            FROM idempotency_keys
            WHERE user_id = ? AND action = ? AND target_id = ? AND idempotency_key = ?
            """,
            (user_id, action, target_id, key),
        ).fetchone()
        if row is not None:
            if str(row["request_hash"]) != req_hash:
                raise WorkbenchError(
                    400,
                    "IDEMPOTENCY_CONFLICT",
                    "Idempotency-Key was already used with a different request payload",
                )
            return key, req_hash, (int(row["status_code"]), json.loads(str(row["response_json"])))
        return key, req_hash, None

    def _save_idempotency(
        self,
        conn: sqlite3.Connection,
        *,
        user_id: str,
        action: str,
        target_id: str,
        idempotency_key: str,
        request_hash: str,
        status_code: int,
        response: dict[str, Any],
    ) -> None:
        conn.execute(
            """
            INSERT INTO idempotency_keys (
                user_id, action, target_id, idempotency_key, request_hash, status_code, response_json, created_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                user_id,
                action,
                target_id,
                idempotency_key,
                request_hash,
                status_code,
                json.dumps(response, ensure_ascii=False),
                _utc_now(),
            ),
        )

    # ── Submissions CRUD ───────────────────────────────────────────────────────

    def list_version_requests(self, session):
        with read_conn(self.config.db_path) as conn:
            self.require_enabled(conn)
            base = self.get_active_base_commit(conn)
            return {"baseCommit": base, "items": versions.list_requests(conn, base, session)}

    def change_version(self, session, body, key):
        with acquire_file_lock(self.config.anchor_lock_path):
            self._reconcile_pending_anchor_under_lock()
            with write_tx(self.config.db_path) as conn:
                self.require_enabled(conn)
                scope = dict(user_id=session.user_id, action="version_request", target_id="versions")
                idem, digest, replay = self._check_idempotency(
                    conn, **scope, idempotency_key=key, request_body=body)
                if replay is not None:
                    return replay[1]
                base = self.get_active_base_commit(conn)
                if body.get("baseCommit") != base or self.rules.current_head_commit() != base:
                    versions.conflict()
                snapshot, _, _ = self.rules.read_base_snapshot(base)
                old, result = versions.apply(conn, session, body, snapshot,
                                             self.config.allowed_reference_domains, _utc_now(),
                                             lambda cid, p: version_exchange.check_origin(
                                                 self.rules, base, snapshot, cid, p), versions.source_policy(self))
                metadata = {"requestId": result["id"], "carId": result["carId"], "digest": digest}
                if body["action"] == "approve":
                    record = version_exchange.approval_record(conn, result["id"])
                    metadata["approvalSha256"] = version_exchange.digest(record)
                evt, count = append_review_event_in_tx(
                    conn, anchor_path=self.config.anchor_path, hmac_secret=self._hmac_secret,
                    submission_id=None, actor_id=session.user_id, actor_role=session.role,
                    action="version_" + body["action"], from_status=old, to_status=result["state"],
                    base_commit=base, reason="", submission_version=result["revision"],
                    replay_request=(idem, digest), metadata=metadata)
                self._record_pending_anchor_in_tx(
                    conn, evt=evt, total_events=count, **scope, idempotency_key=idem, request_hash=digest,
                    status_code=200, response=result)
            self._finish_pending_anchor_under_lock(required=True)
        return result

    def version_exchange(self, session, action, body, key):
        if action == "package":
            require_admin(session)
        with acquire_file_lock(self.config.anchor_lock_path):
            self._reconcile_pending_anchor_under_lock()
            with write_tx(self.config.db_path) as conn:
                self.require_enabled(conn)
                base = self.get_active_base_commit(conn)
                if body.get("baseCommit") != base or self.rules.current_head_commit() != base:
                    versions.conflict()
                snapshot, _, _ = self.rules.read_base_snapshot(base)
                if action == "preview":
                    if set(body) != {"baseCommit", "raw"}:
                        versions.invalid()
                    return version_exchange.preview(self, conn, base, snapshot, body["raw"])
                scope = dict(user_id=session.user_id, action="version_" + action, target_id="exchange")
                idem, digest, replay = self._check_idempotency(
                    conn, **scope, idempotency_key=key, request_body=body)
                if replay is not None:
                    # Older responses may contain inherited keywords or point at a stale mapping.
                    if action == "package" and replay[1] != version_exchange.make_package(self, conn, base, snapshot, body):
                        versions.conflict("VERSION_EXPORT_BLOCKED")
                    return replay[1]
                if action == "package":
                    result = version_exchange.make_package(self, conn, base, snapshot, body)
                    metadata = {"sha256": result["sha256"], "versionId": body["versionId"], "carId": body["carId"]}
                    before = after = None
                elif action == "rebind":
                    before, after, metadata = version_exchange.rebind(self, conn, session, body, snapshot, _utc_now())
                else:
                    versions.invalid()
                evt, count = append_review_event_in_tx(
                    conn, anchor_path=self.config.anchor_path, hmac_secret=self._hmac_secret,
                    submission_id=body.get("submissionId"), actor_id=session.user_id, actor_role=session.role,
                    action="version_" + action, from_status=before, to_status=after,
                    submission_version=body["expectedVersion"] + 1 if action == "rebind" else None,
                    base_commit=base, reason="", replay_request=(idem, digest), metadata=metadata)
                if action == "rebind":
                    result = self._build_submission_detail(conn, body["submissionId"])
                self._record_pending_anchor_in_tx(
                    conn, evt=evt, total_events=count, **scope, idempotency_key=idem, request_hash=digest,
                    status_code=200, response=result)
            self._finish_pending_anchor_under_lock(required=True)
        return result

    def list_report_leads(self, session: AuthenticatedSession, car_id: str) -> dict[str, Any]:
        with read_conn(self.config.db_path) as conn:
            self.require_enabled(conn)
            if not car_id:
                require_admin(session)
                pending = conn.execute("""
                    SELECT car_id AS carId, COUNT(*) AS count FROM report_leads
                    WHERE received_at IS NULL AND author_id != ? GROUP BY car_id ORDER BY MIN(rowid)
                """, (session.user_id,))
                return {"pending": [dict(row) for row in pending]}
            validate_car_id(car_id)
            rows = conn.execute("""
                SELECT id, car_id AS carId, version_id AS versionId, agency, kind, report_url AS reportUrl,
                       note, created_at AS createdAt, received_at AS receivedAt, author_id = ? AS mine,
                       COALESCE((SELECT mapping_revision FROM report_lead_versions WHERE lead_id=report_leads.id), 0)
                           AS mappingRevision
                FROM report_leads WHERE car_id = ? AND (author_id = ? OR ? = 'admin')
                ORDER BY received_at IS NULL DESC, rowid DESC
            """, (session.user_id, car_id, session.user_id, session.role))
            return {"items": [dict(row) for row in rows]}

    def save_report_lead(self, session: AuthenticatedSession, body: dict, key: str | None,
                         *, receive_id: str | None = None) -> dict[str, Any]:
        if receive_id is not None:
            require_admin(session)
            if body:
                raise WorkbenchError(400, "VALIDATION_ERROR", "Receipt accepts no edits")
        action = "report_lead_received" if receive_id is not None else "report_lead_created"
        with acquire_file_lock(self.config.anchor_lock_path):
            self._reconcile_pending_anchor_under_lock()
            with write_tx(self.config.db_path) as conn:
                self.require_enabled(conn)
                scope = dict(user_id=session.user_id, action=action, target_id=receive_id or "inbox")
                idem, digest, replay = self._check_idempotency(
                    conn, **scope, idempotency_key=key, request_body=body)
                if replay is not None:
                    return replay[1]
                now = _utc_now()
                if receive_id is None:
                    base = self.get_active_base_commit(conn)
                    if body.get("baseCommit") != base or self.rules.current_head_commit() != base:
                        raise WorkbenchError(409, "VERSION_CONFLICT", "Refresh catalog before sending a lead")
                    car_id = body.get("carId")
                    validate_car_id(car_id)
                    snapshot, _, _ = self.rules.read_base_snapshot(base)
                    entry = snapshot["cars"].get(car_id)
                    if not entry:
                        raise WorkbenchError(404, "NOT_FOUND", "Unknown car")
                    validate_lead({k: v for k, v in body.items() if k != "mappingRevision"},
                                  entry["record"], self.rules._guard)
                    versions.check_scope(conn, base, entry["record"], body["versionId"],
                                         body.get("mappingRevision", 0), snapshot)
                    lead_id = "lead_" + secrets.token_hex(12)
                    conn.execute("""
                        INSERT INTO report_leads(id, author_id, base_commit, car_id, version_id, agency,
                                                 kind, report_url, note, created_at)
                        VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                    """, (lead_id, session.user_id, base, car_id, body["versionId"], body["agency"],
                          body["kind"], body["reportUrl"], body["note"], now))
                    conn.execute("INSERT INTO report_lead_versions VALUES (?,?)",
                                 (lead_id, body.get("mappingRevision", 0)))
                else:
                    lead_id = receive_id
                    row = conn.execute("SELECT * FROM report_leads WHERE id = ?", (lead_id,)).fetchone()
                    if not row:
                        raise WorkbenchError(404, "NOT_FOUND", "Unknown lead")
                    if row["author_id"] == session.user_id:
                        raise WorkbenchError(403, "FORBIDDEN", "Cannot receive your own lead")
                    if row["received_at"]:
                        raise WorkbenchError(409, "INVALID_STATE", "Already received")
                    base, car_id = row["base_commit"], row["car_id"]
                    conn.execute("UPDATE report_leads SET received_at = ?, received_by = ? WHERE id = ?",
                                 (now, session.user_id, lead_id))
                status = "received" if receive_id else "pending"
                result = {"id": lead_id, "status": status}
                evt, count = append_review_event_in_tx(
                    conn, anchor_path=self.config.anchor_path, hmac_secret=self._hmac_secret,
                    submission_id=None, actor_id=session.user_id, actor_role=session.role, action=action,
                    from_status="pending" if receive_id else None, to_status=status, reason="",
                    base_commit=base, replay_request=(idem, digest),
                    metadata={"leadId": lead_id, "carId": car_id, "digest": digest,
                              "leadStateSha256": _lead_state_digest(conn, lead_id)})
                self._record_pending_anchor_in_tx(
                    conn, evt=evt, total_events=count, **scope, idempotency_key=idem, request_hash=digest,
                    status_code=200 if receive_id else 201, response=result)
            self._finish_pending_anchor_under_lock(required=True)
        return result

    def create_submission(
        self,
        session: AuthenticatedSession,
        *,
        kind: str,
        target_car_id: str,
        title: str,
        summary_note: str,
        car_payload: dict[str, Any],
        submission_mode: str = "standard",
        collaborator_user_ids: list[str] | None = None,
        version_id: str | None = None,
        mapping_revision: int = 0,
        idempotency_key: str | None = None,
    ) -> dict[str, Any]:
        if kind not in ("edit_car", "new_car"):
            raise WorkbenchError(400, "VALIDATION_ERROR", "kind must be 'edit_car' or 'new_car'")
        if type(mapping_revision) is not int:
            versions.invalid("mappingRevision must be an integer")
        validate_car_id(target_car_id)
        title_clean = _text_input(title, "title").strip()
        if not title_clean or len(title_clean) > 200:
            raise WorkbenchError(400, "VALIDATION_ERROR", "title is required (1..200 chars)")
        note_clean = _text_input(summary_note, "summaryNote").strip()
        if len(note_clean) > 2000:
            raise WorkbenchError(400, "VALIDATION_ERROR", "summaryNote exceeds 2000 chars")
        if collaborator_user_ids is not None and (
            not isinstance(collaborator_user_ids, list) or not all(isinstance(uid, str) for uid in collaborator_user_ids)
        ):
            raise WorkbenchError(400, "VALIDATION_ERROR", "collaboratorUserIds must be an array of strings")

        req_fingerprint = {
            "kind": kind,
            "targetCarId": target_car_id,
            "title": title_clean,
            "summaryNote": note_clean,
            "carPayload": car_payload,
            "submissionMode": submission_mode,
            "collaboratorUserIds": sorted(set(collaborator_user_ids or [])),
            "versionId": version_id, "mappingRevision": mapping_revision,
        }

        with acquire_file_lock(self.config.anchor_lock_path):
            self._reconcile_pending_anchor_under_lock()
            with write_tx(self.config.db_path) as conn:
                self.require_enabled(conn)
                idem_key, req_hash, replay = self._check_idempotency(
                    conn,
                    user_id=session.user_id,
                    action="create_submission",
                    target_id=target_car_id,
                    idempotency_key=idempotency_key,
                    request_body=req_fingerprint,
                )
                if replay is not None:
                    return replay[1]

                base_commit = self.get_active_base_commit(conn)
                base_snap, _, _ = self.rules.read_base_snapshot(base_commit)
                base_car_entry = base_snap["cars"].get(target_car_id)
                if kind == "edit_car" and base_car_entry is None:
                    raise WorkbenchError(404, "NOT_FOUND", f"Car '{target_car_id}' not found in base catalog")
                if kind == "new_car" and base_car_entry is not None:
                    raise WorkbenchError(400, "VALIDATION_ERROR", f"Car '{target_car_id}' already exists")

                base_car = base_car_entry["record"] if base_car_entry else None
                validate_car_payload_strict(
                    car_payload,
                    kind=kind,
                    target_car_id=target_car_id,
                    base_car=base_car,
                    staged_evidence_urls=set(),
                    submission_mode=submission_mode,
                    allowed_reference_domains=self.config.allowed_reference_domains,
                )

                if kind == "edit_car":
                    if version_id is None and mapping_revision == 0:
                        version_id = target_car_id
                    versions.check_scope(conn, base_commit, base_car, version_id, mapping_revision, base_snap)
                elif version_id is not None or mapping_revision != 0:
                    versions.invalid()
                else:
                    _check_new_car(conn, base_snap["cars"], car_payload)
                participants = {session.user_id}
                if collaborator_user_ids:
                    for uid in collaborator_user_ids:
                        exists = conn.execute("SELECT 1 FROM users WHERE user_id = ? AND active = 1", (uid,)).fetchone()
                        if not exists:
                            raise WorkbenchError(400, "VALIDATION_ERROR", f"Unknown collaborator user: {uid}")
                        participants.add(uid)

                sub_id = f"sub_{secrets.token_hex(8)}"
                now = _utc_now()
                conn.execute(
                    """
                    INSERT INTO submissions (
                        id, kind, submission_mode, target_car_id, title, summary_note,
                        author_id, participant_user_ids_json, status, version,
                        base_commit, base_catalog_raw_sha256, base_catalog_json_sha256, base_car_sha256,
                        payload_json, created_at, updated_at
                    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, 'draft', 1, ?, ?, ?, ?, ?, ?, ?)
                    """,
                    (
                        sub_id,
                        kind,
                        submission_mode,
                        target_car_id,
                        title_clean,
                        note_clean,
                        session.user_id,
                        json.dumps(sorted(participants)),
                        base_commit,
                        base_snap["rawSha256"],
                        base_snap["jsonSha256"],
                        base_car_entry["sha256"] if base_car_entry else None,
                        json.dumps(car_payload, ensure_ascii=False),
                        now,
                        now,
                    ),
                )
                versions.claim_draft(conn, sub_id, session)
                if kind == "edit_car":
                    conn.execute("INSERT INTO submission_versions VALUES (?, ?, ?)", (sub_id, version_id, mapping_revision))
                evt, total_events = append_review_event_in_tx(
                    conn,
                    anchor_path=self.config.anchor_path,
                    hmac_secret=self._hmac_secret,
                    submission_id=sub_id,
                    actor_id=session.user_id,
                    actor_role=session.role,
                    action="draft_created",
                    replay_request=(idem_key, req_hash),
                    from_status=None,
                    to_status="draft",
                    reason=title_clean,
                    base_commit=base_commit,
                    submission_version=1,
                    metadata={"kind": kind, "targetCarId": target_car_id, "submissionMode": submission_mode,
                              "versionId": version_id, "mappingRevision": mapping_revision},
                )
                detail = self._build_submission_detail(conn, sub_id)
                self._record_pending_anchor_in_tx(
                    conn, evt=evt, total_events=total_events,
                    user_id=session.user_id,
                    action="create_submission",
                    target_id=target_car_id,
                    idempotency_key=idem_key,
                    request_hash=req_hash,
                    status_code=201,
                    response=detail,
                )
            self._finish_pending_anchor_under_lock(required=True)
        return detail

    def update_draft(
        self,
        session: AuthenticatedSession,
        *,
        submission_id: str,
        expected_version: int,
        title: str | None = None,
        summary_note: str | None = None,
        car_payload: dict[str, Any] | None = None,
        add_collaborator_id: str | None = None,
        idempotency_key: str | None = None,
    ) -> dict[str, Any]:
        if type(expected_version) is not int or expected_version < 1:
            raise WorkbenchError(400, "VALIDATION_ERROR", "expectedVersion must be positive integer")
        for field, value in (("title", title), ("summaryNote", summary_note), ("addCollaboratorId", add_collaborator_id)):
            if value is not None:
                _text_input(value, field)

        req_fingerprint = {
            "expectedVersion": expected_version,
            "title": title,
            "summaryNote": summary_note,
            "carPayload": car_payload,
            "addCollaboratorId": add_collaborator_id,
        }

        with acquire_file_lock(self.config.anchor_lock_path):
            self._reconcile_pending_anchor_under_lock()
            with write_tx(self.config.db_path) as conn:
                self.require_enabled(conn)
                idem_key, req_hash, replay = self._check_idempotency(
                    conn,
                    user_id=session.user_id,
                    action="update_draft",
                    target_id=submission_id,
                    idempotency_key=idempotency_key,
                    request_body=req_fingerprint,
                )
                if replay is not None:
                    return replay[1]

                row = conn.execute("SELECT * FROM submissions WHERE id = ?", (submission_id,)).fetchone()
                if row is None:
                    raise WorkbenchError(404, "NOT_FOUND", f"Submission '{submission_id}' not found")

                participants = set(json.loads(str(row["participant_user_ids_json"])))
                if session.user_id != str(row["author_id"]) and session.user_id not in participants:
                    raise WorkbenchError(403, "IDOR_FORBIDDEN", "You are not authorized to edit this draft")

                if int(row["version"]) != expected_version:
                    raise WorkbenchError(
                        409,
                        "VERSION_CONFLICT",
                        f"Version conflict: expected {expected_version}, current is {row['version']}",
                    )
                cur_status = str(row["status"])
                if cur_status not in EDITABLE_STATUSES:
                    raise WorkbenchError(409, "INVALID_STATE", f"Cannot edit submission in status '{cur_status}'")

                next_status = "draft" if cur_status in ("validation_failed", "stale_conflict") else cur_status
                if next_status != cur_status:
                    assert_transition_allowed(cur_status, next_status)

                base_commit = self.get_active_base_commit(conn) if cur_status == "stale_conflict" else str(row["base_commit"])
                base_snap, _, _ = self.rules.read_base_snapshot(base_commit)
                target_car_id = str(row["target_car_id"])
                base_car_entry = base_snap["cars"].get(target_car_id)
                base_car = base_car_entry["record"] if base_car_entry else None

                versions.check_draft(conn, row, base_commit, base_snap)
                versions.claim_draft(conn, submission_id, session)
                new_payload = car_payload if car_payload is not None else json.loads(str(row["payload_json"]))
                staged_urls = {
                    str(r["canonical_url"])
                    for r in conn.execute(
                        "SELECT canonical_url FROM evidence_assets WHERE submission_id = ? AND deleted = 0",
                        (submission_id,),
                    ).fetchall()
                }
                validate_car_payload_strict(
                    new_payload,
                    kind=str(row["kind"]),
                    target_car_id=target_car_id,
                    base_car=base_car,
                    staged_evidence_urls=staged_urls,
                    submission_mode=str(row["submission_mode"]),
                    allowed_reference_domains=self.config.allowed_reference_domains,
                )

                if row["kind"] == "new_car":
                    if new_payload.get("code") != json.loads(row["payload_json"]).get("code"):
                        raise WorkbenchError(400, "LOCKED_FIELD", "Draft code is fixed")
                    _check_new_car(conn, base_snap["cars"], new_payload, submission_id)

                new_title = title.strip() if title is not None else str(row["title"])
                if not new_title or len(new_title) > 200:
                    raise WorkbenchError(400, "VALIDATION_ERROR", "title must be 1..200 chars")
                new_note = summary_note.strip() if summary_note is not None else str(row["summary_note"])
                if len(new_note) > 2000:
                    raise WorkbenchError(400, "VALIDATION_ERROR", "summaryNote exceeds 2000 chars")

                participants.add(session.user_id)
                if add_collaborator_id:
                    if session.user_id != str(row["author_id"]):
                        raise WorkbenchError(403, "FORBIDDEN", "Only draft author can invite a collaborator")
                    exists = conn.execute(
                        "SELECT 1 FROM users WHERE user_id = ? AND active = 1", (add_collaborator_id,)
                    ).fetchone()
                    if not exists:
                        raise WorkbenchError(400, "VALIDATION_ERROR", f"Unknown collaborator: {add_collaborator_id}")
                    participants.add(add_collaborator_id)

                new_version = expected_version + 1
                now = _utc_now()
                updated = conn.execute(
                    """
                    UPDATE submissions
                    SET title = ?, summary_note = ?, payload_json = ?,
                        participant_user_ids_json = ?, status = ?, version = ?,
                        base_commit = ?, base_catalog_raw_sha256 = ?, base_catalog_json_sha256 = ?, base_car_sha256 = ?,
                        human_approved_by = NULL, human_approved_at = NULL,
                        updated_at = ?
                    WHERE id = ? AND version = ?
                    """,
                    (
                        new_title,
                        new_note,
                        json.dumps(new_payload, ensure_ascii=False),
                        json.dumps(sorted(participants)),
                        next_status,
                        new_version,
                        base_commit,
                        base_snap["rawSha256"],
                        base_snap["jsonSha256"],
                        base_car_entry["sha256"] if base_car_entry else None,
                        now,
                        submission_id,
                        expected_version,
                    ),
                )
                if updated.rowcount != 1:
                    raise WorkbenchError(409, "VERSION_CONFLICT", "Concurrent update conflict")

                evt, total_events = append_review_event_in_tx(
                    conn,
                    anchor_path=self.config.anchor_path,
                    hmac_secret=self._hmac_secret,
                    submission_id=submission_id,
                    actor_id=session.user_id,
                    actor_role=session.role,
                    action="draft_updated",
                    replay_request=(idem_key, req_hash),
                    from_status=cur_status,
                    to_status=next_status,
                    reason=new_title,
                    base_commit=base_commit,
                    submission_version=new_version,
                    metadata={"participants": sorted(participants)},
                )
                detail = self._build_submission_detail(conn, submission_id)
                self._record_pending_anchor_in_tx(
                    conn, evt=evt, total_events=total_events,
                    user_id=session.user_id,
                    action="update_draft",
                    target_id=submission_id,
                    idempotency_key=idem_key,
                    request_hash=req_hash,
                    status_code=200,
                    response=detail,
                )
            self._finish_pending_anchor_under_lock(required=True)
        return detail

    # ── P2-2: Transactional Evidence Upload / Delete (CAS + Idempotency + Audit) ──

    def upload_evidence(
        self,
        session: AuthenticatedSession,
        *,
        submission_id: str,
        raw_bytes: bytes,
        caption: str,
        category: str,
        expected_version: int,
        source_note: str = "",
        bound_field_path: str | None = None,
        filename_hint: str | None = None,
        auto_attach: bool = True,
        idempotency_key: str | None = None,
    ) -> dict[str, Any]:
        self.require_enabled()
        if type(expected_version) is not int or expected_version < 1:
            raise WorkbenchError(400, "VALIDATION_ERROR", "expectedVersion must be positive integer")
        if not isinstance(auto_attach, bool):
            raise WorkbenchError(400, "VALIDATION_ERROR", "autoAttach must be boolean")
        caption_clean = _text_input(caption, "caption").strip()
        if not caption_clean or len(caption_clean) > 200:
            raise WorkbenchError(400, "VALIDATION_ERROR", "caption is required (1..200 chars)")
        if not isinstance(category, str) or category not in VALID_EVIDENCE_CATEGORIES:
            raise WorkbenchError(400, "VALIDATION_ERROR", "Invalid evidence category")
        source_clean = _text_input(source_note, "sourceNote").strip()
        if len(source_clean) > 200:
            raise WorkbenchError(400, "VALIDATION_ERROR", "sourceNote exceeds 200 chars")
        bound_path = validate_bound_field_path(bound_field_path)

        req_fingerprint = {
            "submissionId": submission_id,
            "expectedVersion": expected_version,
            "rawSha256": _sha256_bytes(raw_bytes) if isinstance(raw_bytes, (bytes, bytearray)) else "",
            "caption": caption_clean,
            "category": category,
            "sourceNote": source_clean,
            "boundFieldPath": bound_path,
            "filenameHint": filename_hint,
            "autoAttach": auto_attach,
        }

        # Keep recovery, replay lookup and version preflight under the same lock.
        # Otherwise a concurrent upload can commit a new revision between those reads.
        # Decode outside the lock and repeat the checks inside the write transaction.
        with acquire_file_lock(self.config.anchor_lock_path), read_conn(self.config.db_path) as conn:
            self.require_enabled(conn)
            if conn.execute("SELECT 1 FROM pending_anchor_syncs WHERE id = 1").fetchone():
                self._reconcile_pending_anchor_under_lock()
            _, _, replay = self._check_idempotency(
                conn,
                user_id=session.user_id,
                action="upload_evidence",
                target_id=submission_id,
                idempotency_key=idempotency_key,
                request_body=req_fingerprint,
            )
            if replay is not None:
                return replay[1]

            row = conn.execute("SELECT * FROM submissions WHERE id = ?", (submission_id,)).fetchone()
            if row is None:
                raise WorkbenchError(404, "NOT_FOUND", f"Submission '{submission_id}' not found")
            participants = set(json.loads(str(row["participant_user_ids_json"])))
            if session.user_id != str(row["author_id"]) and session.user_id not in participants:
                raise WorkbenchError(403, "IDOR_FORBIDDEN", "Cannot upload evidence to another user's draft")
            if str(row["status"]) not in EDITABLE_STATUSES:
                raise WorkbenchError(409, "INVALID_STATE", f"Cannot upload evidence in status '{row['status']}'")
            if int(row["version"]) != expected_version:
                raise WorkbenchError(
                    409,
                    "VERSION_CONFLICT",
                    f"Version conflict: expected {expected_version}, current is {row['version']}",
                )
            car_id = str(row["target_car_id"])

        sanitized = sanitize_and_reencode_image(
            raw_bytes,
            car_id=car_id,
            filename_hint=filename_hint,
            max_bytes=self.config.max_upload_bytes,
            max_pixels=self.config.max_upload_pixels,
            max_dim=self.config.max_upload_dim,
            max_decode_seconds=self.config.max_decode_seconds,
            limiter=self.decode_limiter,
            test_delay_seconds=self._test_image_decode_delay_seconds,
        )

        staging_root = validate_outside_repo_no_links(self.config.staging_dir, self.config.repo_root, label="staging_dir")
        staging_root.mkdir(parents=True, exist_ok=True)
        staging_path_raw = staging_root / sanitized.staging_key
        check_no_links_in_path(staging_path_raw, allow_missing_leaf=True)
        staging_path = staging_path_raw.resolve()
        if not staging_path.is_relative_to(staging_root):
            raise WorkbenchError(500, "INTERNAL_ERROR", "Staging path escaped staging_dir")
        staging_path.write_bytes(sanitized.webp_bytes)

        asset_id = f"ev_{secrets.token_hex(10)}"
        now = _utc_now()
        # R2-08: Explicit db_committed boundary — NEVER delete staging_path once DB commit succeeds!
        db_committed = False
        try:
            with acquire_file_lock(self.config.anchor_lock_path):
                self._reconcile_pending_anchor_under_lock()
                with write_tx(self.config.db_path) as conn:
                    # P2-2: Re-check kill switch, idempotency, version CAS, and evidence quota INSIDE BEGIN IMMEDIATE!
                    self.require_enabled(conn)
                    idem_key, req_hash, replay = self._check_idempotency(
                        conn,
                        user_id=session.user_id,
                        action="upload_evidence",
                        target_id=submission_id,
                        idempotency_key=idempotency_key,
                        request_body=req_fingerprint,
                    )
                    if replay is not None:
                        staging_path.unlink(missing_ok=True)
                        return replay[1]

                    row = conn.execute("SELECT * FROM submissions WHERE id = ?", (submission_id,)).fetchone()
                    if row is None:
                        raise WorkbenchError(404, "NOT_FOUND", "Submission not found")
                    participants = set(json.loads(str(row["participant_user_ids_json"])))
                    if session.user_id != str(row["author_id"]) and session.user_id not in participants:
                        raise WorkbenchError(403, "IDOR_FORBIDDEN", "Cannot upload evidence to another user's draft")
                    if str(row["status"]) not in EDITABLE_STATUSES:
                        raise WorkbenchError(409, "INVALID_STATE", "Submission is no longer editable")
                    if int(row["version"]) != expected_version:
                        raise WorkbenchError(
                            409,
                            "VERSION_CONFLICT",
                            f"Version conflict: expected {expected_version}, current is {row['version']}",
                        )
                    cnt = int(
                        conn.execute(
                            "SELECT COUNT(*) FROM evidence_assets WHERE submission_id = ? AND deleted = 0",
                            (submission_id,),
                        ).fetchone()[0]
                    )
                    if cnt >= self.config.max_evidence_per_submission:
                        raise WorkbenchError(400, "QUOTA_EXCEEDED", "Maximum evidence image count per submission reached")

                    # R2-10: Enforce no-overwrite rule on identical server-generated canonical_url within submission.
                    dup = conn.execute(
                        "SELECT 1 FROM evidence_assets WHERE submission_id = ? AND canonical_url = ? AND deleted = 0",
                        (submission_id, sanitized.canonical_url),
                    ).fetchone()
                    if dup is not None:
                        raise WorkbenchError(
                            409,
                            "IMAGE_COLLISION",
                            f"Identical evidence image already attached to submission: {sanitized.canonical_url}",
                        )

                    participants.add(session.user_id)
                    conn.execute(
                        """
                        INSERT INTO evidence_assets (
                            asset_id, submission_id, car_id, owner_id, staging_key, canonical_url,
                            repo_rel_path, sha256, size_bytes, width, height, caption, category,
                            source_note, bound_field_path, created_at, deleted
                        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 0)
                        """,
                        (
                            asset_id,
                            submission_id,
                            car_id,
                            str(row["author_id"]),
                            sanitized.staging_key,
                            sanitized.canonical_url,
                            sanitized.repo_rel_path,
                            sanitized.sha256,
                            sanitized.size,
                            sanitized.width,
                            sanitized.height,
                            caption_clean,
                            category,
                            source_clean,
                            bound_path,
                            now,
                        ),
                    )

                    payload = json.loads(str(row["payload_json"]))
                    if auto_attach:
                        ev_list = list(payload.get("evidenceImages") or [])
                        entry: dict[str, Any] = {
                            "url": sanitized.canonical_url,
                            "caption": caption_clean,
                            "category": category,
                        }
                        if source_clean:
                            entry["source"] = source_clean
                        ev_list.append(entry)
                        payload["evidenceImages"] = ev_list

                    new_version = expected_version + 1
                    updated = conn.execute(
                        """
                        UPDATE submissions
                        SET payload_json = ?, participant_user_ids_json = ?, version = ?, updated_at = ?
                        WHERE id = ? AND version = ?
                        """,
                        (
                            json.dumps(payload, ensure_ascii=False),
                            json.dumps(sorted(participants)),
                            new_version,
                            now,
                            submission_id,
                            expected_version,
                        ),
                    )
                    if updated.rowcount != 1:
                        raise WorkbenchError(409, "VERSION_CONFLICT", "Concurrent evidence upload conflict")

                    evt, total_events = append_review_event_in_tx(
                        conn,
                        anchor_path=self.config.anchor_path,
                        hmac_secret=self._hmac_secret,
                        submission_id=submission_id,
                        actor_id=session.user_id,
                        actor_role=session.role,
                        action="evidence_uploaded",
                        replay_request=(idem_key, req_hash),
                        from_status=str(row["status"]),
                        to_status=str(row["status"]),
                        reason=f"Uploaded evidence ({bound_path}): {caption_clean}",
                        base_commit=str(row["base_commit"]),
                        submission_version=new_version,
                        metadata={
                            "assetId": asset_id,
                            "canonicalUrl": sanitized.canonical_url,
                            "sha256": sanitized.sha256,
                            "boundFieldPath": bound_path,
                        },
                    )

                    asset = conn.execute("SELECT * FROM evidence_assets WHERE asset_id = ?", (asset_id,)).fetchone()
                    response = _upload_receipt(asset, new_version)
                    # R2-08: Record pending anchor sync with deferred idempotency caching; DO NOT cache 201 before anchor sync!
                    self._record_pending_anchor_in_tx(
                        conn,
                        evt=evt,
                        total_events=total_events,
                        action="upload_evidence",
                        user_id=session.user_id,
                        target_id=submission_id,
                        idempotency_key=idem_key,
                        request_hash=req_hash,
                        status_code=201,
                        response=response,
                    )
                    if self._test_hook_before_upload_commit is not None:
                        self._test_hook_before_upload_commit()

                # DB commit succeeded! Staging file is now live committed state and MUST NOT be deleted on anchor error!
                db_committed = True
                if self._test_hook_before_upload_anchor_sync is not None:
                    self._test_hook_before_upload_anchor_sync()
                self._reconcile_pending_anchor_under_lock(required=True)
        except BaseException:
            if not db_committed:
                staging_path.unlink(missing_ok=True)
            raise

        return response

    def delete_evidence(
        self,
        session: AuthenticatedSession,
        *,
        submission_id: str,
        asset_id: str,
        expected_version: int,
        idempotency_key: str | None = None,
    ) -> dict[str, Any]:
        if type(expected_version) is not int or expected_version < 1:
            raise WorkbenchError(400, "VALIDATION_ERROR", "expectedVersion must be positive integer")

        req_fingerprint = {
            "submissionId": submission_id,
            "assetId": asset_id,
            "expectedVersion": expected_version,
        }

        with acquire_file_lock(self.config.anchor_lock_path):
            self._reconcile_pending_anchor_under_lock()
            with write_tx(self.config.db_path) as conn:
                self.require_enabled(conn)
                idem_key, req_hash, replay = self._check_idempotency(
                    conn,
                    user_id=session.user_id,
                    action="delete_evidence",
                    target_id=f"{submission_id}:{asset_id}",
                    idempotency_key=idempotency_key,
                    request_body=req_fingerprint,
                )
                if replay is not None:
                    return replay[1]

                sub = conn.execute("SELECT * FROM submissions WHERE id = ?", (submission_id,)).fetchone()
                if sub is None:
                    raise WorkbenchError(404, "NOT_FOUND", "Submission not found")
                participants = set(json.loads(str(sub["participant_user_ids_json"])))
                if session.user_id != str(sub["author_id"]) and session.user_id not in participants:
                    raise WorkbenchError(403, "IDOR_FORBIDDEN", "Cannot delete another user's evidence")
                if str(sub["status"]) not in EDITABLE_STATUSES:
                    raise WorkbenchError(409, "INVALID_STATE", "Cannot delete evidence after submission")
                if int(sub["version"]) != expected_version:
                    raise WorkbenchError(
                        409,
                        "VERSION_CONFLICT",
                        f"Version conflict: expected {expected_version}, current is {sub['version']}",
                    )
                asset = conn.execute(
                    "SELECT * FROM evidence_assets WHERE asset_id = ? AND submission_id = ? AND deleted = 0",
                    (asset_id, submission_id),
                ).fetchone()
                if asset is None:
                    raise WorkbenchError(404, "NOT_FOUND", "Evidence asset not found")

                conn.execute("UPDATE evidence_assets SET deleted = 1 WHERE asset_id = ?", (asset_id,))
                conn.execute(
                    "INSERT INTO pending_file_deletions (asset_id, submission_id, file_path, created_at) VALUES (?, ?, ?, ?)",
                    (asset_id, submission_id, str(self.config.staging_dir.resolve() / asset["staging_key"]), _utc_now()),
                )
                payload = json.loads(str(sub["payload_json"]))
                if isinstance(payload.get("evidenceImages"), list):
                    payload["evidenceImages"] = [
                        e for e in payload["evidenceImages"] if e.get("url") != str(asset["canonical_url"])
                    ]
                new_version = expected_version + 1
                updated = conn.execute(
                    "UPDATE submissions SET payload_json = ?, version = ?, updated_at = ? WHERE id = ? AND version = ?",
                    (json.dumps(payload, ensure_ascii=False), new_version, _utc_now(), submission_id, expected_version),
                )
                if updated.rowcount != 1:
                    raise WorkbenchError(409, "VERSION_CONFLICT", "Concurrent evidence deletion conflict")

                evt, total_events = append_review_event_in_tx(
                    conn,
                    anchor_path=self.config.anchor_path,
                    hmac_secret=self._hmac_secret,
                    submission_id=submission_id,
                    actor_id=session.user_id,
                    actor_role=session.role,
                    action="evidence_deleted",
                    replay_request=(idem_key, req_hash),
                    from_status=str(sub["status"]),
                    to_status=str(sub["status"]),
                    reason=f"Deleted staged evidence {asset['canonical_url']}",
                    base_commit=str(sub["base_commit"]),
                    submission_version=new_version,
                    metadata={"assetId": asset_id, "canonicalUrl": str(asset["canonical_url"])},
                )
                response = {"deleted": True, "assetId": asset_id, "submissionVersion": new_version}
                # R2-08: Defer idempotency caching AND physical file removal until AFTER anchor sync succeeds!
                self._record_pending_anchor_in_tx(
                    conn,
                    evt=evt,
                    total_events=total_events,
                    action="delete_evidence",
                    user_id=session.user_id,
                    target_id=f"{submission_id}:{asset_id}",
                    idempotency_key=idem_key,
                    request_hash=req_hash,
                    status_code=200,
                    response=response,
                )
                if self._test_hook_before_delete_commit is not None:
                    self._test_hook_before_delete_commit()

            if self._test_hook_before_delete_anchor_sync is not None:
                self._test_hook_before_delete_anchor_sync()
            self._reconcile_pending_anchor_under_lock(required=True)
        return response

    def get_evidence_preview_bytes(self, session: AuthenticatedSession, asset_id: str) -> tuple[bytes, str]:
        with read_conn(self.config.db_path) as conn:
            row = conn.execute(
                """
                SELECT e.*, s.author_id, s.participant_user_ids_json
                FROM evidence_assets e
                JOIN submissions s ON s.id = e.submission_id
                WHERE e.asset_id = ? AND e.deleted = 0
                """,
                (asset_id,),
            ).fetchone()
        if row is None:
            raise WorkbenchError(404, "NOT_FOUND", "Evidence asset not found")
        participants = set(json.loads(str(row["participant_user_ids_json"])))
        if session.role != "admin" and session.user_id != str(row["author_id"]) and session.user_id not in participants:
            raise WorkbenchError(403, "IDOR_FORBIDDEN", "Not authorized to preview this private evidence asset")

        staging_root = validate_outside_repo_no_links(self.config.staging_dir, self.config.repo_root, label="staging_dir")
        raw_staging_path = staging_root / str(row["staging_key"])
        check_no_links_in_path(raw_staging_path, allow_missing_leaf=True)
        staging_path = raw_staging_path.resolve()
        if not staging_path.is_relative_to(staging_root) or not staging_path.exists():
            raise WorkbenchError(404, "NOT_FOUND", "Staged evidence file missing")
        _check_regular_file(staging_path)
        data = staging_path.read_bytes()
        if _sha256_bytes(data) != str(row["sha256"]):
            raise WorkbenchError(409, "STALE_CONFLICT", "Staged evidence file digest mismatch")
        return data, "image/webp"

    # ── Submit & Complete Snapshot Freezing (P1-2) ─────────────────────────────

    def _collect_staged_images_for_submission(
        self,
        conn: sqlite3.Connection,
        submission_id: str,
        car_payload: dict[str, Any],
    ) -> tuple[dict[str, bytes], list[dict[str, Any]]]:
        referenced_urls = {
            item["url"]
            for item in (car_payload.get("evidenceImages") or [])
            if isinstance(item, dict) and isinstance(item.get("url"), str)
        }
        rows = conn.execute(
            "SELECT * FROM evidence_assets WHERE submission_id = ? AND deleted = 0 ORDER BY asset_id ASC",
            (submission_id,),
        ).fetchall()
        staging_root = validate_outside_repo_no_links(self.config.staging_dir, self.config.repo_root, label="staging_dir")
        staged_images: dict[str, bytes] = {}
        bindings: list[dict[str, Any]] = []
        for r in rows:
            curl = str(r["canonical_url"])
            if curl not in referenced_urls:
                continue
            raw_fp = staging_root / str(r["staging_key"])
            check_no_links_in_path(raw_fp, allow_missing_leaf=True)
            fp = raw_fp.resolve()
            if not fp.is_relative_to(staging_root) or not fp.exists():
                raise WorkbenchError(409, "STALE_CONFLICT", f"Staged evidence file missing for {curl}")
            _check_regular_file(fp)
            data = fp.read_bytes()
            actual_sha = _sha256_bytes(data)
            if actual_sha != str(r["sha256"]) or len(data) != int(r["size_bytes"]):
                raise WorkbenchError(409, "STALE_CONFLICT", f"Staged evidence bytes drifted for {curl}")
            staged_images[str(r["repo_rel_path"])] = data
            bindings.append({
                "assetId": str(r["asset_id"]),
                "stagingKey": str(r["staging_key"]),
                "canonicalUrl": curl,
                "repoRelPath": str(r["repo_rel_path"]),
                "mode": "100644",
                "sha256": actual_sha,
                "sizeBytes": len(data),
                "boundFieldPath": str(r["bound_field_path"]),
                "caption": str(r["caption"]),
                "category": str(r["category"]),
            })
        bindings.sort(key=lambda b: (b["repoRelPath"], b["assetId"]))
        return staged_images, bindings

    def submit_submission(
        self,
        session: AuthenticatedSession,
        *,
        submission_id: str,
        expected_version: int,
        idempotency_key: str | None = None,
    ) -> dict[str, Any]:
        if type(expected_version) is not int or expected_version < 1:
            raise WorkbenchError(400, "VALIDATION_ERROR", "expectedVersion must be positive integer")

        req_fingerprint = {"submissionId": submission_id, "expectedVersion": expected_version}

        with acquire_file_lock(self.config.anchor_lock_path):
            self._reconcile_pending_anchor_under_lock()
            with write_tx(self.config.db_path) as conn:
                self.require_enabled(conn)
                idem_key, req_hash, replay = self._check_idempotency(
                    conn,
                    user_id=session.user_id,
                    action="submit",
                    target_id=submission_id,
                    idempotency_key=idempotency_key,
                    request_body=req_fingerprint,
                )
                if replay is not None:
                    return replay[1]

                row = conn.execute("SELECT * FROM submissions WHERE id = ?", (submission_id,)).fetchone()
                if row is None:
                    raise WorkbenchError(404, "NOT_FOUND", "Submission not found")
                participants = set(json.loads(str(row["participant_user_ids_json"])))
                if session.user_id != str(row["author_id"]) and session.user_id not in participants:
                    raise WorkbenchError(403, "IDOR_FORBIDDEN", "Cannot submit another user's draft")
                if int(row["version"]) != expected_version:
                    raise WorkbenchError(
                        409,
                        "VERSION_CONFLICT",
                        f"Version conflict: expected {expected_version}, current is {row['version']}",
                    )
                cur_status = str(row["status"])
                if cur_status not in ("draft", "changes_requested", "validation_failed"):
                    raise WorkbenchError(409, "INVALID_STATE", f"Cannot submit from status '{cur_status}'")

                base_commit = self.get_active_base_commit(conn)
                base_snap, _, _ = self.rules.read_base_snapshot(base_commit)
                target_car_id = str(row["target_car_id"])
                base_car_entry = base_snap["cars"].get(target_car_id)
                base_car = base_car_entry["record"] if base_car_entry else None

                car_payload = json.loads(str(row["payload_json"]))
                staged_urls = {
                    str(r["canonical_url"])
                    for r in conn.execute(
                        "SELECT canonical_url FROM evidence_assets WHERE submission_id = ? AND deleted = 0",
                        (submission_id,),
                    ).fetchall()
                }
                validate_car_payload_strict(
                    car_payload,
                    kind=str(row["kind"]),
                    target_car_id=target_car_id,
                    base_car=base_car,
                    staged_evidence_urls=staged_urls,
                    submission_mode=str(row["submission_mode"]),
                    allowed_reference_domains=self.config.allowed_reference_domains,
                )
                versions.check_draft(conn, row, base_commit, base_snap)
                versions.claim_draft(conn, submission_id, session)
                versions.check_available(conn, base_commit, target_car_id, ordinary_id=submission_id)
                conn.execute("DELETE FROM draft_devices WHERE submission_id=?", (submission_id,))
                staged_images, bindings = self._collect_staged_images_for_submission(conn, submission_id, car_payload)
                bindings_sha = _sha256_bytes(canonical_json_bytes(bindings))

                eval_res = self.rules.evaluate_candidate(
                    kind=str(row["kind"]),
                    target_car_id=target_car_id,
                    car_payload=car_payload,
                    staged_images=staged_images,
                    base_commit=base_commit,
                )

                next_status = "submitted" if (eval_res.validation_ok and eval_res.risk_class != "validation_failed") else "validation_failed"
                assert_transition_allowed(cur_status, next_status)

                new_version = expected_version + 1
                now = _utc_now()
                # P1-R2-03: Persist the single canonical 7-key frozen_diff object directly.
                diff_payload = eval_res.frozen_diff
                target_car_sha_sentinel = eval_res.base_car_sha256 if eval_res.base_car_sha256 is not None else "NEW_CAR"
                conn.execute(
                    """
                    UPDATE submissions
                    SET status = ?, version = ?,
                        base_commit = ?, base_catalog_raw_sha256 = ?, base_catalog_json_sha256 = ?, base_car_sha256 = ?,
                        frozen_rules_digests_json = ?,
                        frozen_base_raw_sha256 = ?,
                        frozen_target_car_sha256 = ?,
                        frozen_updated_at = ?,
                        frozen_candidate_raw_json = ?,
                        frozen_candidate_raw_sha256 = ?,
                        frozen_candidate_json_sha256 = ?,
                        frozen_images_manifest_json = ?,
                        frozen_images_manifest_sha256 = ?,
                        frozen_evidence_bindings_json = ?,
                        frozen_evidence_bindings_sha256 = ?,
                        frozen_diff_json = ?,
                        frozen_diff_sha256 = ?,
                        frozen_structural_diffs_sha256 = ?,
                        risk_class = ?,
                        risk_reasons_json = ?,
                        eligible_03c_scopes_json = ?,
                        validation_errors_json = ?,
                        validation_warnings_json = ?,
                        human_approved_by = NULL,
                        human_approved_at = NULL,
                        updated_at = ?
                    WHERE id = ? AND version = ?
                    """,
                    (
                        next_status,
                        new_version,
                        eval_res.base_commit,
                        eval_res.base_catalog_raw_sha256,
                        eval_res.base_catalog_json_sha256,
                        eval_res.base_car_sha256,
                        json.dumps(eval_res.rules_digests, sort_keys=True),
                        eval_res.base_catalog_raw_sha256,
                        target_car_sha_sentinel,
                        eval_res.candidate_updated_at,
                        eval_res.candidate_raw_bytes.decode("utf-8"),
                        eval_res.candidate_raw_sha256,
                        eval_res.candidate_json_sha256,
                        json.dumps(eval_res.candidate_images_manifest, ensure_ascii=False),
                        eval_res.candidate_images_manifest_sha256,
                        json.dumps(bindings, ensure_ascii=False),
                        bindings_sha,
                        json.dumps(diff_payload, ensure_ascii=False),
                        eval_res.diff_sha256,
                        eval_res.structural_diffs_sha256,
                        eval_res.risk_class,
                        json.dumps(eval_res.risk_reasons, ensure_ascii=False),
                        json.dumps(eval_res.eligible_03c_scopes, ensure_ascii=False),
                        json.dumps(eval_res.validation_errors, ensure_ascii=False),
                        json.dumps(eval_res.validation_warnings, ensure_ascii=False),
                        now,
                        submission_id,
                        expected_version,
                    ),
                )
                evt, total_events = append_review_event_in_tx(
                    conn,
                    anchor_path=self.config.anchor_path,
                    hmac_secret=self._hmac_secret,
                    submission_id=submission_id,
                    actor_id=session.user_id,
                    actor_role=session.role,
                    action="submitted" if next_status == "submitted" else "submit_validation_failed",
                    replay_request=(idem_key, req_hash),
                    from_status=cur_status,
                    to_status=next_status,
                    reason=str(row["title"]),
                    base_commit=eval_res.base_commit,
                    candidate_json_sha256=eval_res.candidate_json_sha256,
                    diff_sha256=eval_res.diff_sha256,
                    risk_class=eval_res.risk_class,
                    submission_version=new_version,
                    metadata={
                        "blockingCodes": eval_res.blocking_codes,
                        "validationOk": eval_res.validation_ok,
                        "errorCount": len(eval_res.validation_errors),
                    },
                )
                detail = self._build_submission_detail(conn, submission_id)
                self._record_pending_anchor_in_tx(
                    conn, evt=evt, total_events=total_events,
                    user_id=session.user_id,
                    action="submit",
                    target_id=submission_id,
                    idempotency_key=idem_key,
                    request_hash=req_hash,
                    status_code=200,
                    response=detail,
                )
            self._finish_pending_anchor_under_lock(required=True)
        return detail

    # ── P1-2: Complete Field-by-Field Frozen Snapshot Verification ─────────────

    def _verify_frozen_snapshot_no_drift(
        self,
        conn: sqlite3.Connection,
        row: sqlite3.Row,
    ) -> tuple[bool, str, EvaluationResult | None, dict[str, bytes]]:
        """P1-2: Require every frozen digest to exist and re-verify ALL snapshot fields against authoritative inputs:
        baseCommit, rules digests, baseRawSha256, baseCatalogJsonSha256, targetCarSha256,
        candidateRawSha256, candidateJsonSha256, updatedAt, manifestSha256 + manifest JSON,
        diffSha256 + diff JSON, structuralDiffsSha256, and evidenceBindingsSha256 + bindings JSON + staged files."""
        required_cols = (
            "frozen_rules_digests_json",
            "frozen_base_raw_sha256",
            "frozen_target_car_sha256",
            "frozen_updated_at",
            "frozen_candidate_raw_json",
            "frozen_candidate_raw_sha256",
            "frozen_candidate_json_sha256",
            "frozen_images_manifest_json",
            "frozen_images_manifest_sha256",
            "frozen_evidence_bindings_json",
            "frozen_evidence_bindings_sha256",
            "frozen_diff_json",
            "frozen_diff_sha256",
            "frozen_structural_diffs_sha256",
        )
        for col in required_cols:
            if not row[col]:
                return False, f"Missing required frozen snapshot field: {col}", None, {}

        frozen_base = str(row["base_commit"])
        active_base = self.get_active_base_commit(conn)
        if active_base != frozen_base:
            return False, f"Active baseCommit moved from {frozen_base[:12]} to {active_base[:12]}", None, {}
        try:
            head_commit = self.rules.current_head_commit()
        except WorkbenchError:
            return False, "Unable to verify current repository HEAD commit", None, {}
        if head_commit != frozen_base:
            return False, f"Repository HEAD moved from {frozen_base[:12]} to {head_commit[:12]}", None, {}

        # P1-6: Verify both materialized rules and working tree match pinned baseCommit digests.
        try:
            current_rules = self.rules.verify_rules_unmodified()
        except WorkbenchError as exc:
            if exc.code == "RULES_BASELINE_MISMATCH":
                raise
            return False, f"Rule script verification failed: {exc.message}", None, {}
        frozen_rules = json.loads(str(row["frozen_rules_digests_json"]))
        if current_rules != frozen_rules:
            return False, "Trusted rule scripts drifted since snapshot freeze", None, {}

        # Legacy runtimes could approve an original-car edit without seeing its public versions.
        # Invalidate that approval before reserving an export. A zero local count is not evidence
        # of an unversioned car. The author can rebind the stale draft and submit it again.
        if row["kind"] == "edit_car":
            pinned, _, _ = self.rules.read_base_snapshot(active_base)
            try:
                versions.check_draft(conn, row, active_base, pinned)
            except WorkbenchError as exc:
                if exc.code not in ("VALIDATION_ERROR", "VERSION_CONFLICT"):
                    raise
                return False, "Version target changed; rebind and submit for review", None, {}

        # Check stored candidate raw & canonical JSON.
        raw_bytes = str(row["frozen_candidate_raw_json"]).encode("utf-8")
        if _sha256_bytes(raw_bytes) != str(row["frozen_candidate_raw_sha256"]):
            return False, "Frozen candidate raw bytes digest mismatch", None, {}
        try:
            parsed_cand = self.rules._guard.loads_strict(raw_bytes)
        except Exception:
            return False, "Frozen candidate JSON corrupted", None, {}
        if _sha256_bytes(self.rules._guard.encoded(parsed_cand)) != str(row["frozen_candidate_json_sha256"]):
            return False, "Frozen candidate canonical JSON digest mismatch", None, {}
        if parsed_cand.get("updatedAt") != str(row["frozen_updated_at"]):
            return False, "Frozen candidate updatedAt drifted", None, {}

        # Check stored manifest JSON against its digest.
        try:
            stored_manifest = json.loads(str(row["frozen_images_manifest_json"]))
        except Exception:
            return False, "Frozen images manifest JSON corrupted", None, {}
        if _sha256_bytes(self.rules._guard.encoded(stored_manifest)) != str(row["frozen_images_manifest_sha256"]):
            return False, "Frozen images manifest content diverges from manifestSha256", None, {}

        # P1-R2-03: Strict full-field integrity verification of canonical frozen diff JSON.
        try:
            stored_diff = json.loads(str(row["frozen_diff_json"]))
        except Exception:
            return False, "Frozen diff JSON corrupted", None, {}
        diff_struct_ok, diff_struct_err = validate_frozen_diff_structure(stored_diff)
        if not diff_struct_ok:
            return False, diff_struct_err, None, {}
        if stored_diff["riskClass"] != str(row["risk_class"]):
            return False, "Frozen diff riskClass diverges from submission risk_class", None, {}
        try:
            stored_diff_sha = _sha256_bytes(self.rules._guard.encoded(stored_diff))
            stored_struct_sha = _sha256_bytes(self.rules._guard.encoded(stored_diff["structuralDiffs"]))
        except Exception:
            return False, "Frozen diff JSON failed canonical encoding", None, {}
        if stored_diff_sha != str(row["frozen_diff_sha256"]):
            return False, "Frozen diff payload content diverges from diffSha256", None, {}
        if stored_struct_sha != str(row["frozen_structural_diffs_sha256"]):
            return False, "Frozen structuralDiffs content diverges from structuralDiffsSha256", None, {}

        # Check stored evidence bindings JSON against evidenceBindingsSha256, DB assets, and files on disk.
        try:
            stored_bindings = json.loads(str(row["frozen_evidence_bindings_json"]))
        except Exception:
            return False, "Frozen evidence bindings JSON corrupted", None, {}
        if _sha256_bytes(canonical_json_bytes(stored_bindings)) != str(row["frozen_evidence_bindings_sha256"]):
            return False, "Frozen evidence bindings content diverges from evidenceBindingsSha256", None, {}

        car_payload = json.loads(str(row["payload_json"]))
        # Re-collect authoritative bindings from DB + disk and verify exact match with frozen bindings!
        try:
            live_staged_images, live_bindings = self._collect_staged_images_for_submission(
                conn, str(row["id"]), car_payload
            )
        except WorkbenchError as exc:
            return False, exc.message, None, {}
        if _sha256_bytes(canonical_json_bytes(live_bindings)) != str(row["frozen_evidence_bindings_sha256"]):
            return False, "Evidence bindings drifted compared to live staged assets", None, {}

        # Re-run authoritative rules engine on authoritative inputs.
        eval_res = self.rules.evaluate_candidate(
            kind=str(row["kind"]),
            target_car_id=str(row["target_car_id"]),
            car_payload=car_payload,
            staged_images=live_staged_images,
            candidate_updated_at=str(row["frozen_updated_at"]),
            base_commit=active_base,
        )

        # Field-by-field exact comparison of ALL authoritative digests!
        if eval_res.base_catalog_raw_sha256 != str(row["frozen_base_raw_sha256"]):
            return False, "Base catalog raw SHA-256 drifted", None, {}
        if eval_res.base_catalog_json_sha256 != str(row["base_catalog_json_sha256"]):
            return False, "Base catalog JSON SHA-256 drifted", None, {}
        live_target_car_sha = eval_res.base_car_sha256 if eval_res.base_car_sha256 is not None else "NEW_CAR"
        if live_target_car_sha != str(row["frozen_target_car_sha256"]):
            return False, "Target car base SHA-256 drifted", None, {}
        if eval_res.candidate_raw_sha256 != str(row["frozen_candidate_raw_sha256"]):
            return False, "Candidate raw SHA-256 drifted upon re-synthesis", None, {}
        if eval_res.candidate_json_sha256 != str(row["frozen_candidate_json_sha256"]):
            return False, "Candidate canonical JSON SHA-256 drifted upon re-synthesis", None, {}
        if eval_res.candidate_images_manifest_sha256 != str(row["frozen_images_manifest_sha256"]):
            return False, "Candidate images manifest SHA-256 drifted", None, {}
        if eval_res.diff_sha256 != str(row["frozen_diff_sha256"]):
            return False, "Authoritative diff SHA-256 drifted", None, {}
        if stored_diff != eval_res.frozen_diff:
            return False, "Frozen diff payload drifted field-by-field from authoritative evaluation", None, {}
        if eval_res.structural_diffs_sha256 != str(row["frozen_structural_diffs_sha256"]):
            return False, "Authoritative structuralDiffs SHA-256 drifted", None, {}
        if eval_res.risk_class != str(row["risk_class"]):
            return False, "Risk classification drifted", None, {}
        if not eval_res.validation_ok:
            return False, "validate_cars.py or data contract no longer passes", None, {}

        return True, "", eval_res, live_staged_images

    def _mark_stale_conflict_in_tx(
        self,
        conn: sqlite3.Connection,
        *,
        row: sqlite3.Row,
        actor: AuthenticatedSession,
        drift_reason: str,
    ) -> None:
        cur_status = str(row["status"])
        assert_transition_allowed(cur_status, "stale_conflict")
        new_version = int(row["version"]) + 1
        conn.execute(
            """
            UPDATE submissions
            SET status = 'stale_conflict',
                version = ?,
                human_approved_by = NULL,
                human_approved_at = NULL,
                last_review_reason = ?,
                updated_at = ?
            WHERE id = ?
            """,
            (new_version, f"STALE_CONFLICT: {drift_reason}", _utc_now(), str(row["id"])),
        )
        evt, total_events = append_review_event_in_tx(
            conn,
            anchor_path=self.config.anchor_path,
            hmac_secret=self._hmac_secret,
            submission_id=str(row["id"]),
            actor_id=actor.user_id,
            actor_role=actor.role,
            action="stale_conflict_detected",
            from_status=cur_status,
            to_status="stale_conflict",
            reason=drift_reason,
            base_commit=str(row["base_commit"]),
            candidate_json_sha256=row["frozen_candidate_json_sha256"],
            diff_sha256=row["frozen_diff_sha256"],
            risk_class=row["risk_class"],
            submission_version=new_version,
            metadata={"invalidatedPriorApproval": row["human_approved_by"] is not None},
        )
        self._record_pending_anchor_in_tx(conn, evt=evt, total_events=total_events, action=evt["action"])

    # ── Human Review (approve / reject / request_changes) ──────────────────────

    def transition_review(self, session, submission_id, action, body, key):
        """Opening review and withdrawing compete for the same submitted revision."""
        if (action not in ("open-review", "withdraw", "release-review") or set(body) != {"expectedVersion"}
                or type(body["expectedVersion"]) is not int):
            versions.invalid("Invalid review transition")
        with acquire_file_lock(self.config.anchor_lock_path):
            self._reconcile_pending_anchor_under_lock()
            with write_tx(self.config.db_path) as conn:
                self.require_enabled(conn)
                scope = dict(user_id=session.user_id, action=action, target_id=submission_id)
                idem, digest, replay = self._check_idempotency(
                    conn, **scope, idempotency_key=key, request_body=body)
                if replay is not None:
                    return replay[1]
                row = conn.execute("SELECT * FROM submissions WHERE id=?", (submission_id,)).fetchone()
                if not row:
                    raise WorkbenchError(404, "NOT_FOUND", "Submission not found")
                if action == "withdraw":
                    if session.user_id != row["author_id"]:
                        raise WorkbenchError(403, "FORBIDDEN", "Only the author may withdraw")
                else:
                    enforce_no_self_review(session, row["author_id"], json.loads(row["participant_user_ids_json"]))
                if row["status"] != "submitted" or row["version"] != body["expectedVersion"]:
                    versions.conflict()
                lock = conn.execute("SELECT reviewer_id FROM submission_reviewers WHERE submission_id=?",
                                    (submission_id,)).fetchone()
                if action == "release-review":
                    if not lock or lock[0] != session.user_id:
                        raise WorkbenchError(403, "FORBIDDEN", "Only the assigned reviewer may release")
                    conn.execute("DELETE FROM submission_reviewers WHERE submission_id=?", (submission_id,))
                elif lock:
                    versions.conflict("REVIEW_BUSY")
                elif action == "open-review":
                    conn.execute("INSERT INTO submission_reviewers VALUES (?,?)", (submission_id, session.user_id))
                else:
                    assert_transition_allowed("submitted", "draft")
                    conn.execute("""UPDATE submissions SET status='draft',
                        frozen_rules_digests_json=NULL, frozen_base_raw_sha256=NULL, frozen_target_car_sha256=NULL,
                        frozen_updated_at=NULL, frozen_candidate_raw_json=NULL, frozen_candidate_raw_sha256=NULL,
                        frozen_candidate_json_sha256=NULL, frozen_images_manifest_json=NULL,
                        frozen_images_manifest_sha256=NULL, frozen_evidence_bindings_json=NULL,
                        frozen_evidence_bindings_sha256=NULL, frozen_diff_json=NULL, frozen_diff_sha256=NULL,
                        frozen_structural_diffs_sha256=NULL, risk_class=NULL, risk_reasons_json=NULL,
                        eligible_03c_scopes_json=NULL, validation_errors_json=NULL, validation_warnings_json=NULL
                        WHERE id=?""", (submission_id,))
                conn.execute("UPDATE submissions SET version=version+1, updated_at=? WHERE id=?",
                             (_utc_now(), submission_id))
                evt, count = append_review_event_in_tx(
                    conn, anchor_path=self.config.anchor_path, hmac_secret=self._hmac_secret,
                    submission_id=submission_id, actor_id=session.user_id, actor_role=session.role,
                    action=action, from_status="submitted", to_status="draft" if action=="withdraw" else "submitted",
                    replay_request=(idem, digest),
                    base_commit=row["base_commit"], reason="", submission_version=row["version"]+1,
                    candidate_json_sha256=row["frozen_candidate_json_sha256"])
                result = self._build_submission_detail(conn, submission_id)
                self._record_pending_anchor_in_tx(
                    conn, evt=evt, total_events=count, **scope, idempotency_key=idem, request_hash=digest,
                    status_code=200, response=result)
            self._finish_pending_anchor_under_lock(required=True)
        return result

    def review_submission(
        self,
        session: AuthenticatedSession,
        *,
        submission_id: str,
        action: str,
        reason: str,
        expected_version: int,
        expected_candidate_sha256: str | None = None,
        idempotency_key: str | None = None,
    ) -> dict[str, Any]:
        require_admin(session)
        if action not in ("approve_human", "reject", "request_changes"):
            raise WorkbenchError(400, "VALIDATION_ERROR", "action must be approve_human, reject, or request_changes")
        reason_clean = _text_input(reason, "reason").strip()
        if not reason_clean or len(reason_clean) > 1000:
            raise WorkbenchError(400, "VALIDATION_ERROR", "Non-empty review reason (1..1000 chars) is required")
        if type(expected_version) is not int or expected_version < 1:
            raise WorkbenchError(400, "VALIDATION_ERROR", "expectedVersion must be positive integer")

        req_fingerprint = {
            "submissionId": submission_id,
            "action": action,
            "reason": reason_clean,
            "expectedVersion": expected_version,
            "expectedCandidateSha256": expected_candidate_sha256,
        }

        stale_error: WorkbenchError | None = None
        with acquire_file_lock(self.config.anchor_lock_path):
            self._reconcile_pending_anchor_under_lock()
            with write_tx(self.config.db_path) as conn:
                self.require_enabled(conn)
                idem_key, req_hash, replay = self._check_idempotency(
                    conn,
                    user_id=session.user_id,
                    action=f"review:{action}",
                    target_id=submission_id,
                    idempotency_key=idempotency_key,
                    request_body=req_fingerprint,
                )
                if replay is not None:
                    return replay[1]

                row = conn.execute("SELECT * FROM submissions WHERE id = ?", (submission_id,)).fetchone()
                if row is None:
                    raise WorkbenchError(404, "NOT_FOUND", "Submission not found")

                participants = json.loads(str(row["participant_user_ids_json"]))
                enforce_no_self_review(session, str(row["author_id"]), participants)

                if int(row["version"]) != expected_version:
                    raise WorkbenchError(
                        409,
                        "VERSION_CONFLICT",
                        f"Version conflict: expected {expected_version}, current is {row['version']}",
                    )
                cur_status = str(row["status"])
                if action == "reject":
                    if cur_status not in ("submitted", "stale_conflict"):
                        raise WorkbenchError(409, "INVALID_STATE", f"Cannot reject submission in status '{cur_status}'")
                else:
                    if cur_status != "submitted":
                        raise WorkbenchError(409, "INVALID_STATE", f"Review requires status 'submitted', got '{cur_status}'")

                assigned = conn.execute("SELECT reviewer_id FROM submission_reviewers WHERE submission_id=?",
                                        (submission_id,)).fetchone()
                if assigned:
                    if assigned[0] != session.user_id:
                        versions.conflict("REVIEW_BUSY")
                    conn.execute("DELETE FROM submission_reviewers WHERE submission_id=?", (submission_id,))
                if expected_candidate_sha256 is not None and expected_candidate_sha256 != str(row["frozen_candidate_json_sha256"]):
                    raise WorkbenchError(
                        409,
                        "VERSION_CONFLICT",
                        "Candidate snapshot SHA-256 does not match expectedCandidateSha256",
                    )

                if action == "approve_human":
                    ok, drift_reason, eval_res, _ = self._verify_frozen_snapshot_no_drift(conn, row)
                    if not ok or eval_res is None:
                        self._mark_stale_conflict_in_tx(
                            conn, row=row, actor=session, drift_reason=drift_reason
                        )
                        stale_error = WorkbenchError(
                            409,
                            "STALE_CONFLICT",
                            f"Snapshot drifted and requires re-submission: {drift_reason}",
                        )
                    else:
                        risk_to_status = {
                            "low_risk_ready": "human_approved_low_risk_ready",
                            "v1_paused": "human_approved_blocked_v1_paused",
                            "awaiting_03c": "human_approved_blocked_awaiting_03c",
                            "policy_redline": "human_approved_blocked_policy_redline",
                            "validation_failed": "validation_failed",
                        }
                        next_status = risk_to_status[eval_res.risk_class]
                        if next_status == "human_approved_low_risk_ready" and versions.version_bound(conn, row):
                            next_status = "human_approved_blocked_v1_paused"
                        assert_transition_allowed(cur_status, next_status)
                        now = _utc_now()
                        new_version = expected_version + 1
                        conn.execute(
                            """
                            UPDATE submissions
                            SET status = ?, version = ?,
                                human_approved_by = ?, human_approved_at = ?,
                                last_review_reason = ?, updated_at = ?
                            WHERE id = ? AND version = ?
                            """,
                            (
                                next_status,
                                new_version,
                                session.user_id,
                                now,
                                reason_clean,
                                now,
                                submission_id,
                                expected_version,
                            ),
                        )
                        participant_ids = set(json.loads(str(row["participant_user_ids_json"]))) | {str(row["author_id"])}
                        review_identity_meta = classify_review_identity(
                            *self._lookup_user_providers(conn, participant_ids),
                            session.auth_provider,
                        )
                        evt, total_events = append_review_event_in_tx(
                            conn,
                            anchor_path=self.config.anchor_path,
                            hmac_secret=self._hmac_secret,
                            submission_id=submission_id,
                            actor_id=session.user_id,
                            actor_role=session.role,
                            action="approve_human",
                            replay_request=(idem_key, req_hash),
                            from_status=cur_status,
                            to_status=next_status,
                            reason=reason_clean,
                            base_commit=str(row["base_commit"]),
                            candidate_json_sha256=str(row["frozen_candidate_json_sha256"]),
                            diff_sha256=str(row["frozen_diff_sha256"]),
                            risk_class=eval_res.risk_class,
                            submission_version=new_version,
                            metadata={
                                "blockingCodes": eval_res.blocking_codes,
                                "eligible03cScopes": eval_res.eligible_03c_scopes,
                                **review_identity_meta,
                            },
                        )
                        detail = self._build_submission_detail(conn, submission_id)
                        self._record_pending_anchor_in_tx(
                            conn, evt=evt, total_events=total_events,
                            user_id=session.user_id,
                            action=f"review:{action}",
                            target_id=submission_id,
                            idempotency_key=idem_key,
                            request_hash=req_hash,
                            status_code=200,
                            response=detail,
                        )
                else:
                    next_status = "changes_requested" if action == "request_changes" else "human_rejected"
                    assert_transition_allowed(cur_status, next_status)
                    now = _utc_now()
                    new_version = expected_version + 1
                    conn.execute(
                        """
                        UPDATE submissions
                        SET status = ?, version = ?,
                            human_approved_by = NULL, human_approved_at = NULL,
                            last_review_reason = ?, updated_at = ?
                        WHERE id = ? AND version = ?
                        """,
                        (next_status, new_version, reason_clean, now, submission_id, expected_version),
                    )
                    evt, total_events = append_review_event_in_tx(
                        conn,
                        anchor_path=self.config.anchor_path,
                        hmac_secret=self._hmac_secret,
                        submission_id=submission_id,
                        actor_id=session.user_id,
                        actor_role=session.role,
                        action=action,
                        from_status=cur_status,
                        to_status=next_status,
                        replay_request=(idem_key, req_hash),
                        reason=reason_clean,
                        base_commit=str(row["base_commit"]),
                        candidate_json_sha256=row["frozen_candidate_json_sha256"],
                        diff_sha256=row["frozen_diff_sha256"],
                        risk_class=row["risk_class"],
                        submission_version=new_version,
                        metadata={},
                    )
                    detail = self._build_submission_detail(conn, submission_id)
                    self._record_pending_anchor_in_tx(
                        conn, evt=evt, total_events=total_events,
                        user_id=session.user_id,
                        action=f"review:{action}",
                        target_id=submission_id,
                        idempotency_key=idem_key,
                        request_hash=req_hash,
                        status_code=200,
                        response=detail,
                    )
            self._finish_pending_anchor_under_lock(required=True)

        if stale_error is not None:
            raise stale_error
        return detail

    # ── P1-R2-01: Durable Export State Machine (Phase A vs Phase B) & Recovery ─

    def reconcile_incomplete_exports(self) -> list[dict[str, Any]]:
        """Cancel interrupted reservations and roll staged jobs forward on startup or retry.
        Never double-deducts ledger quotas, never zeroes ledger, never duplicates bundles, never overwrites
        unrelated directories, and fails closed if ledger/anchor/bundle integrity is violated."""
        with acquire_file_lock(self.config.ledger_lock_path):
            with acquire_file_lock(self.config.anchor_lock_path):
                return self._reconcile_incomplete_exports_under_locks()

    def _require_export_history(self) -> None:
        # Both locks are held. A matching last row alone cannot establish
        # that the approval earlier in the chain still has its original data.
        if self._hmac_secret is None or not verify_audit_chain(
            self.config.db_path, self.config.anchor_path, hmac_secret=self._hmac_secret,
        )["ok"]:
            raise WorkbenchError(409, "AUDIT_ANCHOR_FROZEN", "Cannot export with an unverified audit history")

    def _reconcile_incomplete_exports_under_locks(self) -> list[dict[str, Any]]:
        # An interrupted draft (or export) can own the single pending receipt
        # even when its anchor file is already current. Finish it first.
        finished = self._reconcile_pending_anchor_under_lock()
        recovered: list[dict[str, Any]] = []
        with read_conn(self.config.db_path) as conn:
            if finished is not None:
                sid = finished["submission"]["id"]
                name = finished["exportBundleName"]
                job = conn.execute(
                    "SELECT job_id FROM export_jobs WHERE submission_id=? AND bundle_name=? AND state='completed'",
                    (sid, name),
                ).fetchone()
                recovered.append({"jobId": job["job_id"], "submissionId": sid, "exportBundleName": name,
                                  "state": "completed"})
            rows = conn.execute(
                "SELECT * FROM export_jobs WHERE state NOT IN ('completed', 'cancelled') ORDER BY created_at, job_id"
            ).fetchall()
        if rows:
            self._require_export_history()
        for r in rows:
            if r["state"] == "reserved":
                self._cancel_reserved_under_locks(r["job_id"])
                recovered.append({"jobId": r["job_id"], "submissionId": r["submission_id"], "state": "cancelled"})
                continue
            self.require_enabled()
            res = self._advance_export_job_under_locks(str(r["job_id"]))
            recovered.append({
                "jobId": str(r["job_id"]),
                "submissionId": res["submission"]["id"],
                "exportBundleName": res["exportBundleName"],
                "state": "completed",
            })
        return recovered

    def _cancel_reserved_under_locks(self, job_id: str, *, synchronous: bool = False) -> None:
        """Undo only an uncommitted reservation. A crash during undo leaves the intent retryable."""
        with write_tx(self.config.db_path) as conn:
            job = conn.execute("SELECT * FROM export_jobs WHERE job_id=? AND state='reserved'", (job_id,)).fetchone()
            if job is None:
                return
            original, reserved, committed = job_ledgers(job, self.config.base_commit, self._hmac_secret)
            verify_ledger_for_recovery(
                self.config.ledger_path, conn, base_commit=self.config.base_commit, hmac_secret=self._hmac_secret,
                reserved_ledger=reserved, committed_ledger=committed,
                original_ledger=original,
            )
            root = validate_outside_repo_no_links(self.config.export_dir, self.config.repo_root, label="export_dir")
            stage = export_staging_path(root, job_id)
            if stage != Path(job["staging_path"]):
                raise WorkbenchError(409, "EXPORT_RECOVERY_CONFLICT", "Reservation staging path mismatch")
            try:
                try:
                    stage.lstat()
                except FileNotFoundError:
                    pass
                else:
                    shutil.rmtree(stage)
                cleanup_empty_export_staging_root(root)
                persist_ledger_and_mirror(self.config.ledger_path, conn, original)
            except OSError as exc:
                raise WorkbenchError(409, "EXPORT_RECOVERY_CONFLICT", "Reservation cleanup pending") from exc
            if synchronous:
                # A handled pre-commit failure has no outstanding job. Keep crash cancellations for inspection.
                conn.execute("DELETE FROM export_jobs WHERE job_id=?", (job_id,))
            else:
                conn.execute("UPDATE export_jobs SET state='cancelled', updated_at=? WHERE job_id=?", (_utc_now(), job_id))

    def _verify_committed_ledger(self, conn: sqlite3.Connection, job: sqlite3.Row) -> dict[str, Any]:
        _, _, committed = job_ledgers(job, self.config.base_commit, self._hmac_secret)
        disk = load_and_verify_ledger(
            self.config.ledger_path, conn, base_commit=self.config.base_commit, hmac_secret=self._hmac_secret,
        )
        if disk != committed:
            raise WorkbenchError(409, "LEDGER_FROZEN", "Committed ledger does not match export job")
        return disk

    def _export_job_paths(self, job: sqlite3.Row) -> tuple[Path, Path]:
        root = validate_outside_repo_no_links(self.config.export_dir, self.config.repo_root, label="export_dir")
        stage = export_staging_path(root, job["job_id"])
        final = root / job["bundle_name"]
        if (stage != Path(job["staging_path"]) or final != Path(job["final_path"]) or final.parent != root
                or final.name != job["bundle_name"]):
            raise WorkbenchError(409, "EXPORT_RECOVERY_CONFLICT", "Export paths do not match persisted intent")
        return stage, final

    def _verified_export_summary(
        self, conn: sqlite3.Connection, job: sqlite3.Row, bundle: Path, *, finalized: bool,
    ) -> dict[str, Any]:
        """Match the persisted package to its reviewed revision without evaluating today's rules."""
        status = "exported_for_manual_pr" if finalized else "exporting_manual_pr"
        row = conn.execute(
            """SELECT target_car_id, frozen_candidate_raw_sha256, frozen_updated_at, human_approved_at,
                      human_approved_by, participant_user_ids_json, frozen_evidence_bindings_json,
                      frozen_evidence_bindings_sha256
               FROM submissions s WHERE id=? AND status=? AND version=? AND export_bundle_name=?
                 AND base_commit=? AND frozen_candidate_json_sha256=? AND frozen_diff_sha256=?
                 AND risk_class='low_risk_ready' AND author_id<>human_approved_by AND EXISTS (
                   SELECT 1 FROM review_events e WHERE e.submission_id=s.id AND e.action='approve_human'
                     AND e.to_status='human_approved_low_risk_ready' AND e.actor_id=s.human_approved_by
                     AND e.actor_role='admin' AND e.risk_class=s.risk_class
                     AND e.submission_version=? AND e.base_commit=s.base_commit
                     AND e.candidate_json_sha256=s.frozen_candidate_json_sha256 AND e.diff_sha256=s.frozen_diff_sha256
                 )""",
            (job["submission_id"], status, job["expected_version"] + int(finalized), job["bundle_name"],
             job["base_commit"], job["candidate_json_sha256"], job["diff_sha256"], job["expected_version"]),
        ).fetchone()
        if row is None:
            raise WorkbenchError(409, "EXPORT_RECOVERY_CONFLICT", "Export approval or submission changed")
        files = verify_bundle_dir_integrity(bundle, job["expected_manifest_sha256"])
        try:
            participants = self.rules._guard.loads_strict(row["participant_user_ids_json"])
            if (not isinstance(participants, list) or not all(isinstance(uid, str) and uid for uid in participants)
                    or row["human_approved_by"] in participants):
                raise ValueError
            # A matching job manifest alone does not tie the staged files to
            # the submission that was reviewed. Use the original frozen bindings,
            # never paths from the package or a live upload directory.
            bindings = self.rules._guard.loads_strict(row["frozen_evidence_bindings_json"])
            if (not isinstance(bindings, list)
                    or _sha256_bytes(canonical_json_bytes(bindings)) != row["frozen_evidence_bindings_sha256"]):
                raise ValueError
            expected_images = [{"path": item["repoRelPath"], "mode": item["mode"],
                                "sha256": item["sha256"], "size": item["sizeBytes"]} for item in bindings]
            if files.pop("src/data/cars.json")[1] != row["frozen_candidate_raw_sha256"]:
                raise ValueError
            files.pop("MANUAL_PR_SUMMARY.json")
            if job["synthetic_demo_only"]:
                files.pop("SYNTHETIC_DEMO_ONLY_NOTICE.txt")
            images = [{"path": name, "mode": "100644", "sha256": sha, "size": size}
                      for name, (size, sha) in files.items()]
            if canonical_json_bytes(images) != canonical_json_bytes(expected_images):
                raise ValueError
            path = bundle / "MANUAL_PR_SUMMARY.json"
            _check_regular_file(path)
            summary = self.rules._guard.loads_strict(path.read_bytes())
            stored = self.rules._guard.loads_strict(job["manual_pr_summary_json"])
            if (not isinstance(summary, dict) or canonical_json_bytes(stored) != canonical_json_bytes(summary)
                    or canonical_json_bytes(summary["addedImages"]) != canonical_json_bytes(images)
                    or summary["targetCarIds"] != [row["target_car_id"]] or summary["baseCommit"] != job["base_commit"]
                    or summary["candidateRawCatalogSha256"] != row["frozen_candidate_raw_sha256"]
                    or summary["candidateCanonicalCatalogSha256"] != job["candidate_json_sha256"]
                    or summary["updatedAt"] != row["frozen_updated_at"]
                    or summary["humanReview"]["reviewedAt"] != row["human_approved_at"]
                    or summary["humanReview"]["riskClass"] != job["risk_class"]
                    or summary["syntheticDemoOnly"] is not bool(job["synthetic_demo_only"])):
                raise ValueError
        except (OSError, KeyError, ValueError, TypeError, RecursionError, OverflowError):
            raise WorkbenchError(409, "EXPORT_RECOVERY_CONFLICT", "Export summary missing or inconsistent") from None
        return summary

    def _verify_export_request(self, conn: sqlite3.Connection, job: sqlite3.Row) -> None:
        """Check the stored request before it can consume quota or produce a receipt."""
        try:
            if (type(job["expected_version"]) is not int or job["expected_version"] < 1
                    or job["actor_role"] != "admin" or job["risk_class"] != "low_risk_ready"
                    or not conn.execute("SELECT 1 FROM users WHERE user_id=? AND role='admin'",
                                        (job["actor_id"],)).fetchone()):
                raise ValueError
            key, request_hash, replay = self._check_idempotency(
                conn, user_id=job["actor_id"], action="export", target_id=job["submission_id"],
                idempotency_key=job["idempotency_key"],
                request_body={"submissionId": job["submission_id"], "expectedVersion": job["expected_version"]},
            )
            if key != job["idempotency_key"] or request_hash != job["request_hash"] or replay is not None:
                raise ValueError
        except (WorkbenchError, ValueError, KeyError, TypeError, RecursionError, OverflowError):
            raise WorkbenchError(409, "EXPORT_RECOVERY_CONFLICT", "Invalid pending export replay record") from None

    def _advance_export_job_under_locks(self, job_id: str) -> dict[str, Any]:
        """Forward-only idempotent state machine for a Phase-A-committed export job:
        staged -> ledger_committed -> published -> completed."""
        with read_conn(self.config.db_path) as conn:
            job = conn.execute("SELECT * FROM export_jobs WHERE job_id = ?", (job_id,)).fetchone()
            if job is None:
                raise WorkbenchError(404, "NOT_FOUND", f"Export job '{job_id}' not found")
            self._verify_export_request(conn, job)
            # A recorded event is finalized only by the pending receipt path.
            if any(job[field] is not None for field in ("audit_event_seq", "audit_event_count", "audit_event_hash")):
                raise WorkbenchError(409, "EXPORT_RECOVERY_CONFLICT", "Unexpected export audit binding")

        state = str(job["state"])
        submission_id = str(job["submission_id"])
        base_commit = str(job["base_commit"])
        bundle_name = str(job["bundle_name"])
        expected_manifest_sha256 = str(job["expected_manifest_sha256"])
        _, reserved_ledger, committed_ledger = job_ledgers(job, self.config.base_commit, self._hmac_secret)
        staging_path, final_path = self._export_job_paths(job)
        synthetic_demo_only = bool(int(job["synthetic_demo_only"]))
        expected_version = int(job["expected_version"])

        # Step 1: staged -> ledger_committed
        if state == "staged":
            validate_outside_repo_no_links(staging_path, self.config.repo_root, label="export_bundle_staging_path")
            validate_outside_repo_no_links(final_path, self.config.repo_root, label="export_bundle_final_path")
            with write_tx(self.config.db_path) as conn:
                self.require_enabled(conn)
                ledger_state = verify_ledger_for_recovery(
                    self.config.ledger_path,
                    conn,
                    base_commit=base_commit,
                    hmac_secret=self._hmac_secret,
                    reserved_ledger=reserved_ledger,
                    committed_ledger=committed_ledger,
                )
                if ledger_state == "reserved" and self._test_hook_before_export_ledger_write is not None:
                    self._test_hook_before_export_ledger_write()
                verify_anchor_matches_db_tip_in_tx(
                    conn, anchor_path=self.config.anchor_path, hmac_secret=self._hmac_secret,
                )
                if final_path.exists():
                    raise WorkbenchError(409, "EXPORT_RECOVERY_CONFLICT", "Export target already exists before commit")
                self._verified_export_summary(conn, job, staging_path, finalized=False)
                if ledger_state == "reserved":
                    _write_ledger_atomic(self.config.ledger_path, committed_ledger)
                conn.execute(
                    """
                    INSERT OR REPLACE INTO release_ledger_mirror (base_commit, export_count, ledger_seal, updated_at)
                    VALUES (?, ?, ?, ?)
                    """,
                    (
                        committed_ledger["baseCommit"],
                        int(committed_ledger["exportCount"]),
                        committed_ledger["seal"],
                        committed_ledger["updatedAt"],
                    ),
                )
                conn.execute(
                    "UPDATE export_jobs SET state = 'ledger_committed', updated_at = ? WHERE job_id = ?",
                    (_utc_now(), job_id),
                )
            state = "ledger_committed"

        # Step 2: ledger_committed -> published
        if state == "ledger_committed":
            validate_outside_repo_no_links(final_path, self.config.repo_root, label="export_bundle_final_path")
            validate_outside_repo_no_links(staging_path, self.config.repo_root, label="export_bundle_staging_path")
            if not final_path.exists() and self._test_hook_before_export_publish is not None:
                self._test_hook_before_export_publish()
            # Hold the SQLite writer lock from the switch check through the atomic rename.
            with write_tx(self.config.db_path) as conn:
                self.require_enabled(conn)
                verify_anchor_matches_db_tip_in_tx(
                    conn, anchor_path=self.config.anchor_path, hmac_secret=self._hmac_secret,
                )
                self._verify_committed_ledger(conn, job)
                if final_path.exists() or final_path.is_symlink():
                    self._verified_export_summary(conn, job, final_path, finalized=False)
                    cleanup_empty_export_staging_root(final_path.parent)
                else:
                    if not staging_path.exists():
                        raise WorkbenchError(409, "EXPORT_RECOVERY_CONFLICT", "Recoverable staged bundle missing")
                    self._verified_export_summary(conn, job, staging_path, finalized=False)
                    publish_staged_bundle_exclusively(staging_path, final_path, expected_manifest_sha256)
                conn.execute(
                    "UPDATE export_jobs SET state = 'published', updated_at = ? WHERE job_id = ?",
                    (_utc_now(), job_id),
                )
            state = "published"

        # Step 3: record the event and its job binding atomically before syncing the anchor.
        if state == "published":
            with write_tx(self.config.db_path) as conn:
                self._verify_committed_ledger(conn, job)
                self._verified_export_summary(conn, job, final_path, finalized=False)
                sub_row = conn.execute("SELECT status, version FROM submissions WHERE id = ?", (submission_id,)).fetchone()
                if sub_row is None:
                    raise WorkbenchError(409, "EXPORT_RECOVERY_CONFLICT", "Submission missing during export finalization")
                cur_sub_status = str(sub_row["status"])
                if cur_sub_status == "exporting_manual_pr":
                    assert_transition_allowed("exporting_manual_pr", "exported_for_manual_pr")
                    new_version = expected_version + 1
                    now = _utc_now()
                    updated = conn.execute(
                        """
                        UPDATE submissions
                        SET status = 'exported_for_manual_pr',
                            version = ?,
                            export_bundle_name = ?,
                            updated_at = ?
                        WHERE id = ? AND version = ? AND status = 'exporting_manual_pr'
                        """,
                        (new_version, bundle_name, now, submission_id, expected_version),
                    )
                    if updated.rowcount != 1:
                        raise WorkbenchError(409, "EXPORT_RECOVERY_CONFLICT", "Concurrent state change during export finalization")
                    evt, total_events = append_review_event_in_tx(
                        conn,
                        anchor_path=self.config.anchor_path,
                        hmac_secret=self._hmac_secret,
                        submission_id=submission_id,
                        actor_id=str(job["actor_id"]),
                        actor_role=str(job["actor_role"]),
                        action="exported_for_manual_pr",
                        replay_request=(job["idempotency_key"], job["request_hash"]),
                        from_status="exporting_manual_pr",
                        to_status="exported_for_manual_pr",
                        reason=f"Exported sanitized candidate bundle {bundle_name}",
                        base_commit=base_commit,
                        candidate_json_sha256=str(job["candidate_json_sha256"]),
                        diff_sha256=str(job["diff_sha256"]),
                        risk_class=str(job["risk_class"]),
                        submission_version=new_version,
                        metadata={
                            "jobId": job_id,
                            "bundleName": bundle_name,
                            "syntheticDemoOnly": synthetic_demo_only,
                            "cumulativeTouchedCars": len(committed_ledger["cumulativeTouchedCarIds"]),
                        },
                    )
                    audit_seq = int(evt["seq"])
                    audit_cnt = int(total_events)
                    audit_hash = str(evt["eventHash"])
                    conn.execute(
                        """
                        UPDATE export_jobs
                        SET audit_event_seq = ?, audit_event_count = ?, audit_event_hash = ?, updated_at = ?
                        WHERE job_id = ?
                        """,
                        (audit_seq, audit_cnt, audit_hash, now, job_id),
                    )
                    self._record_pending_anchor_in_tx(
                        conn,
                        evt=evt,
                        total_events=total_events,
                        action="export_submission",
                    )
                else:
                    raise WorkbenchError(
                        409,
                        "EXPORT_RECOVERY_CONFLICT",
                        f"Unexpected submission status '{cur_sub_status}' during export finalization",
                    )

            if self._test_hook_before_export_anchor_sync is not None:
                self._test_hook_before_export_anchor_sync()

            result = self._reconcile_pending_anchor_under_lock()
            if result is None or result["submission"]["id"] != submission_id:
                raise WorkbenchError(409, "AUDIT_ANCHOR_FROZEN", "Missing pending export anchor")
            return result
        raise WorkbenchError(409, "EXPORT_RECOVERY_CONFLICT", "Unexpected export job state")

    def _verified_export_receipt(self, conn: sqlite3.Connection, job: sqlite3.Row) -> dict[str, Any]:
        submission_id = job["submission_id"]
        ledger = self._verify_committed_ledger(conn, job)
        _, final_path = self._export_job_paths(job)
        summary = self._verified_export_summary(conn, job, final_path, finalized=True)
        self._verify_export_request(conn, job)
        try:
            submission = self._build_submission_detail(conn, submission_id)
        except (ValueError, KeyError, TypeError, RecursionError, OverflowError):
            raise WorkbenchError(409, "EXPORT_RECOVERY_CONFLICT", "Invalid pending export replay record") from None
        return {
            "submission": submission,
            "exportBundleName": job["bundle_name"],
            "exportPath": str(final_path),
            "manualPrSummary": summary,
            "ledgerSnapshot": {
                "exportCount": ledger["exportCount"],
                "cumulativeTouchedCarCount": len(ledger["cumulativeTouchedCarIds"]),
                "maxCumulativeExportedCars": self.config.max_cumulative_exported_cars,
            },
        }

    def export_submission(
        self,
        session: AuthenticatedSession,
        *,
        submission_id: str,
        expected_version: int,
        idempotency_key: str | None = None,
    ) -> dict[str, Any]:
        require_admin(session)
        if type(expected_version) is not int or expected_version < 1:
            raise WorkbenchError(400, "VALIDATION_ERROR", "expectedVersion must be positive integer")

        req_fingerprint = {"submissionId": submission_id, "expectedVersion": expected_version}
        deferred_error: WorkbenchError | None = None

        # Lock ordering: ledger_lock -> anchor_lock -> SQLite write_tx (always consistent, deadlock-free).
        with acquire_file_lock(self.config.ledger_lock_path):
            with acquire_file_lock(self.config.anchor_lock_path):
                self.require_enabled()
                self._reconcile_incomplete_exports_under_locks()

                intent_id: str | None = None
                export_root = validate_outside_repo_no_links(self.config.export_dir, self.config.repo_root, label="export_dir")

                try:
                    # Phase A (Step 1): Validate state, snapshot, identity policy, and ledger quota.
                    with write_tx(self.config.db_path) as conn:
                        self.require_enabled(conn)
                        idem_key, req_hash, replay = self._check_idempotency(
                            conn,
                            user_id=session.user_id,
                            action="export",
                            target_id=submission_id,
                            idempotency_key=idempotency_key,
                            request_body=req_fingerprint,
                        )
                        if replay is not None:
                            return replay[1]

                        row = conn.execute("SELECT * FROM submissions WHERE id = ?", (submission_id,)).fetchone()
                        if row is None:
                            raise WorkbenchError(404, "NOT_FOUND", "Submission not found")
                        if int(row["version"]) != expected_version:
                            raise WorkbenchError(
                                409,
                                "VERSION_CONFLICT",
                                f"Version conflict: expected {expected_version}, current is {row['version']}",
                            )
                        cur_status = str(row["status"])

                        if versions.version_bound(conn, row):
                            raise WorkbenchError(409, "VERSION_EXPORT_BLOCKED", "Cannot export a version as an entire car")
                        if cur_status in BLOCKED_APPROVED_STATUSES:
                            evt, total_events = append_review_event_in_tx(
                                conn,
                                anchor_path=self.config.anchor_path,
                                hmac_secret=self._hmac_secret,
                                submission_id=submission_id,
                                actor_id=session.user_id,
                                actor_role=session.role,
                                action="export_blocked_high_risk",
                                from_status=cur_status,
                                to_status=cur_status,
                                reason=f"Blocked export attempt for status {cur_status}",
                                base_commit=str(row["base_commit"]),
                                candidate_json_sha256=row["frozen_candidate_json_sha256"],
                                diff_sha256=row["frozen_diff_sha256"],
                                risk_class=row["risk_class"],
                                submission_version=int(row["version"]),
                                metadata={"blockedStatus": cur_status},
                            )
                            self._record_pending_anchor_in_tx(
                                conn, evt=evt, total_events=total_events, action=evt["action"],
                            )
                            deferred_error = WorkbenchError(
                                409,
                                "HIGH_RISK_RELEASE_BLOCKED",
                                f"Export is hard-blocked for status '{cur_status}'; no unlock path exists in v1",
                                {"status": cur_status, "riskClass": row["risk_class"]},
                            )
                        elif cur_status == "stale_conflict":
                            raise WorkbenchError(409, "STALE_CONFLICT", "Submission is stale and must be rebased and re-reviewed")
                        elif cur_status != "human_approved_low_risk_ready":
                            raise WorkbenchError(
                                409,
                                "INVALID_STATE",
                                f"Export requires 'human_approved_low_risk_ready', got '{cur_status}'",
                            )
                        else:
                            approver_id = row["human_approved_by"]
                            participants = set(json.loads(str(row["participant_user_ids_json"])))
                            if not approver_id or str(approver_id) == str(row["author_id"]) or str(approver_id) in participants:
                                raise WorkbenchError(403, "SELF_REVIEW_FORBIDDEN", "Two-person human review invariant violated")
                            approver_row = conn.execute(
                                "SELECT auth_provider FROM users WHERE user_id = ?", (str(approver_id),)
                            ).fetchone()
                            approver_provider = str(approver_row["auth_provider"]) if approver_row else "demo_local"
                            synthetic_demo_only = enforce_export_identity_policy(
                                self.config,
                                exporter=session,
                                approver_provider=approver_provider,
                            )
                            author_and_participants = set(participants) | {str(row["author_id"])}
                            export_identity_meta = classify_review_identity(
                                *self._lookup_user_providers(conn, author_and_participants),
                                approver_provider,
                                session.auth_provider,
                            )

                            ok, drift_reason, eval_res, staged_images = self._verify_frozen_snapshot_no_drift(conn, row)
                            if not ok or eval_res is None:
                                self._mark_stale_conflict_in_tx(
                                    conn, row=row, actor=session, drift_reason=drift_reason
                                )
                                deferred_error = WorkbenchError(
                                    409,
                                    "STALE_CONFLICT",
                                    f"Frozen snapshot drifted before export; prior human approval invalidated: {drift_reason}",
                                )
                            elif eval_res.risk_class != "low_risk_ready" or eval_res.blocking_codes or not eval_res.validation_ok:
                                raise WorkbenchError(
                                    409,
                                    "HIGH_RISK_RELEASE_BLOCKED",
                                    "Final gate re-verification rejected low-risk eligibility",
                                )
                            else:
                                original_ledger = load_and_verify_ledger(
                                    self.config.ledger_path,
                                    conn,
                                    base_commit=str(row["base_commit"]),
                                    hmac_secret=self._hmac_secret,
                                )
                                self._require_export_history()
                                assert self._hmac_secret is not None
                                opaque_bundle_name = generate_opaque_bundle_name()
                                reservation_id = f"res_{secrets.token_hex(8)}"
                                job_id = f"job_{secrets.token_hex(8)}"
                                reserved_ledger, committed_ledger = build_reserved_and_committed_ledgers(
                                    original_ledger,
                                    submission_id=submission_id,
                                    opaque_bundle_name=opaque_bundle_name,
                                    reservation_id=reservation_id,
                                    affected_cars=eval_res.affected_cars,
                                    safety_touched_cars=eval_res.safety_touched_cars,
                                    cleared_fields=eval_res.cleared_fields,
                                    config=self.config,
                                    hmac_secret=self._hmac_secret,
                                )
                                base_commit_for_export = str(row["base_commit"])
                                reviewed_at = str(row["human_approved_at"])
                                staging_path = export_staging_path(export_root, job_id)
                                if staging_path.exists():
                                    raise WorkbenchError(409, "EXPORT_EXISTS", "Staging directory already exists")
                                now = _utc_now()
                                conn.execute(
                                    """
                                    INSERT INTO export_jobs (
                                        job_id, submission_id, base_commit, actor_id, actor_role,
                                        expected_version, idempotency_key, request_hash, bundle_name,
                                        staging_path, final_path, expected_manifest_sha256, reservation_id,
                                        synthetic_demo_only, state, original_ledger_json, reserved_ledger_json,
                                        committed_ledger_json, manual_pr_summary_json, candidate_json_sha256,
                                        diff_sha256, risk_class, created_at, updated_at
                                    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, '', ?, ?, 'reserved', ?, ?, ?, '{}', ?, ?, ?, ?, ?)
                                    """,
                                    (job_id, submission_id, base_commit_for_export, session.user_id, session.role,
                                     expected_version, idem_key, req_hash, opaque_bundle_name, str(staging_path),
                                     str(export_root / opaque_bundle_name), reservation_id, int(synthetic_demo_only),
                                     json.dumps(original_ledger), json.dumps(reserved_ledger), json.dumps(committed_ledger),
                                     eval_res.candidate_json_sha256, eval_res.diff_sha256, eval_res.risk_class, now, now),
                                )

                    if deferred_error is not None:
                        self._finish_pending_anchor_under_lock(required=True)
                        raise deferred_error

                    # Only a committed intent may own a reservation or write a staging directory.
                    intent_id = job_id
                    with write_tx(self.config.db_path) as conn:
                        self.require_enabled(conn)
                        persist_ledger_and_mirror(self.config.ledger_path, conn, reserved_ledger)

                    private_tmp_dir, final_bundle_dir, pr_summary, expected_manifest_sha256 = stage_sanitized_export_bundle(
                        job_id=job_id,
                        config=self.config,
                        rules_engine=self.rules,
                        opaque_bundle_name=opaque_bundle_name,
                        base_commit=base_commit_for_export,
                        candidate_raw_bytes=eval_res.candidate_raw_bytes,
                        candidate_raw_sha256=eval_res.candidate_raw_sha256,
                        candidate_json_sha256=eval_res.candidate_json_sha256,
                        candidate_updated_at=eval_res.candidate_updated_at,
                        staged_images=staged_images,
                        affected_cars=eval_res.affected_cars,
                        changes=eval_res.changes,
                        reviewed_at=reviewed_at,
                        synthetic_demo_only=synthetic_demo_only,
                        identity_verification=export_identity_meta,
                    )

                    # Phase A (Step 3): Persist durable exporting_manual_pr + export_jobs (state='staged')!
                    # DO NOT save idempotency_keys yet! Any failure BEFORE this commit rolls back cleanly.
                    with write_tx(self.config.db_path) as conn:
                        self.require_enabled(conn)
                        assert_transition_allowed("human_approved_low_risk_ready", "exporting_manual_pr")
                        now = _utc_now()
                        updated = conn.execute(
                            """
                            UPDATE submissions
                            SET status = 'exporting_manual_pr',
                                export_bundle_name = ?,
                                updated_at = ?
                            WHERE id = ? AND version = ? AND status = 'human_approved_low_risk_ready'
                            """,
                            (opaque_bundle_name, now, submission_id, expected_version),
                        )
                        if updated.rowcount != 1:
                            raise WorkbenchError(409, "VERSION_CONFLICT", "Concurrent state change during export staging")

                        updated_job = conn.execute(
                            """
                            UPDATE export_jobs SET state='staged', expected_manifest_sha256=?,
                                manual_pr_summary_json=?, updated_at=?
                            WHERE job_id=? AND state='reserved' AND staging_path=? AND final_path=?
                            """,
                            (expected_manifest_sha256, json.dumps(pr_summary, ensure_ascii=False), now,
                             job_id, str(private_tmp_dir), str(final_bundle_dir)),
                        )
                        if updated_job.rowcount != 1:
                            raise WorkbenchError(409, "EXPORT_RECOVERY_CONFLICT", "Staging intent mismatch")
                        if self._test_hook_before_export_commit is not None:
                            self._test_hook_before_export_commit()

                except Exception:
                    if intent_id is not None:
                        self._cancel_reserved_under_locks(intent_id, synchronous=True)
                    raise

                # Staged jobs can only roll forward.
                return self._advance_export_job_under_locks(job_id)

    # ── Read / Query endpoints ─────────────────────────────────────────────────

    def list_submissions(
        self,
        session: AuthenticatedSession,
        *,
        status: str | None = None,
        risk: str | None = None,
        car_id: str | None = None,
        page: int = 1,
        page_size: int = 20,
    ) -> dict[str, Any]:
        page = max(1, int(page))
        page_size = min(100, max(1, int(page_size)))
        clauses: list[str] = []
        params: list[Any] = []

        if session.role != "admin":
            clauses.append("author_id = ?")
            params.append(session.user_id)
        # Include draft-only cars in the picker before pagination, under the same role scope.
        new_where = " AND ".join([*clauses, "kind = 'new_car'"])
        new_params = params.copy()
        if status:
            clauses.append("read_status = ?")
            params.append(status)
        if risk:
            clauses.append("risk_class = ?")
            params.append(risk)
        if car_id:
            clauses.append("target_car_id = ?")
            params.append(car_id)

        where = f"WHERE {' AND '.join(clauses)}" if clauses else ""
        with read_conn(self.config.db_path) as conn:
            # A concurrent receipt must not change the page between count and fetch.
            conn.execute("BEGIN")
            total = int(conn.execute(f"SELECT COUNT(*) FROM {_SUBMISSION_READS} {where}", params).fetchone()[0])
            rows = conn.execute(
                f"SELECT * FROM {_SUBMISSION_READS} {where} ORDER BY updated_at DESC, id DESC LIMIT ? OFFSET ?",
                [*params, page_size, (page - 1) * page_size],
            ).fetchall()
            items = [_submission_for_reader(self._submission_summary_dict(r), r["read_status"]) for r in rows]
            new_cars = {}
            for entry in conn.execute(
                f"SELECT target_car_id, payload_json FROM submissions WHERE {new_where} ORDER BY updated_at DESC, id DESC",
                new_params,
            ):
                draft = json.loads(entry["payload_json"])
                keys = ("brand", "model", "bodyType", "energyType", "code")
                if all(isinstance(draft.get(k), str) for k in keys):
                    cid = entry["target_car_id"]
                    new_cars.setdefault(cid, {**{k: draft[k] for k in keys}, "id": cid,
                                               "verificationStatus": "unverified", "keywords": []})
        return {"items": items, "total": total, "page": page, "pageSize": page_size,
                "newCars": list(new_cars.values())}

    def get_submission(self, session: AuthenticatedSession, submission_id: str) -> dict[str, Any]:
        with read_conn(self.config.db_path) as conn:
            conn.execute("BEGIN")
            row = conn.execute(
                f"SELECT author_id, participant_user_ids_json, read_status FROM {_SUBMISSION_READS} WHERE id = ?",
                (submission_id,),
            ).fetchone()
            if row is None:
                raise WorkbenchError(404, "NOT_FOUND", f"Submission '{submission_id}' not found")
            participants = set(json.loads(str(row["participant_user_ids_json"])))
            if session.role != "admin" and session.user_id != str(row["author_id"]) and session.user_id not in participants:
                raise WorkbenchError(403, "IDOR_FORBIDDEN", "Not authorized to view this submission")
            return _submission_for_reader(self._build_submission_detail(conn, submission_id), row["read_status"])

    def get_audit_history(
        self,
        session: AuthenticatedSession,
        *,
        submission_id: str | None = None,
        limit: int = 200,
        offset: int = 0,
    ) -> dict[str, Any]:
        limit = min(500, max(1, int(limit)))
        offset = max(0, int(offset))
        with read_conn(self.config.db_path) as conn:
            if submission_id is not None:
                sub = conn.execute("SELECT author_id, participant_user_ids_json FROM submissions WHERE id = ?", (submission_id,)).fetchone()
                if sub is None:
                    raise WorkbenchError(404, "NOT_FOUND", "Submission not found")
                participants = set(json.loads(str(sub["participant_user_ids_json"])))
                if session.role != "admin" and session.user_id != str(sub["author_id"]) and session.user_id not in participants:
                    raise WorkbenchError(403, "IDOR_FORBIDDEN", "Not authorized to view this audit history")
                rows = conn.execute(
                    "SELECT * FROM review_events WHERE submission_id = ? ORDER BY seq ASC LIMIT ? OFFSET ?",
                    (submission_id, limit, offset),
                ).fetchall()
            else:
                require_admin(session)
                rows = conn.execute(
                    "SELECT * FROM review_events ORDER BY seq DESC LIMIT ? OFFSET ?",
                    (limit, offset),
                ).fetchall()
        events = [self._event_dict(r) for r in rows]
        verification = verify_audit_chain(
            self.config.db_path, self.config.anchor_path, hmac_secret=self._hmac_secret
        )
        return {"events": events, "chainVerification": verification}

    # ── Stage 08: Read-Only AI Candidate Import, Query, and Manual Disposition ─

    def import_ai_candidates(
        self,
        session: AuthenticatedSession,
        *,
        submission_id: str,
        raw_bytes: bytes | str,
        idempotency_key: str | None = None,
    ) -> dict[str, Any]:
        """Import and independently verify a Stage08CandidateBundleV1 into isolated read-only tables.

        Never mutates submissions.payload_json, submissions.version, or frozen snapshots.
        """
        self.require_enabled()
        if isinstance(raw_bytes, str):
            try:
                payload_bytes = raw_bytes.encode("utf-8")
            except UnicodeEncodeError:
                raise WorkbenchError(
                    400,
                    "INVALID_CANDIDATE",
                    "AI candidate bundle contains invalid UTF-8 characters",
                    {"reasonCode": "MALFORMED_JSON"},
                ) from None
        elif isinstance(raw_bytes, (bytes, bytearray)):
            payload_bytes = bytes(raw_bytes)
        else:
            raise WorkbenchError(
                400,
                "INVALID_CANDIDATE",
                "AI candidate bundle must be raw UTF-8 JSON bytes",
                {"reasonCode": "MALFORMED_JSON"},
            )
        if len(payload_bytes) == 0:
            raise WorkbenchError(
                400,
                "INVALID_CANDIDATE",
                "AI candidate bundle payload must not be empty",
                {"reasonCode": "EMPTY_BUNDLE"},
            )
        if len(payload_bytes) > MAX_BUNDLE_BYTES:
            raise WorkbenchError(
                413,
                "PAYLOAD_TOO_LARGE",
                "AI candidate bundle exceeds 1 MiB limit",
                {"reasonCode": "BUNDLE_TOO_LARGE"},
            )

        req_fingerprint = {
            "submissionId": submission_id,
            "rawSha256": _sha256_bytes(payload_bytes),
        }

        with acquire_file_lock(self.config.anchor_lock_path):
            self._reconcile_pending_anchor_under_lock()
            with write_tx(self.config.db_path) as conn:
                self.require_enabled(conn)
                idem_key, req_hash, replay = self._check_idempotency(
                    conn,
                    user_id=session.user_id,
                    action="import_ai_candidates",
                    target_id=submission_id,
                    idempotency_key=idempotency_key,
                    request_body=req_fingerprint,
                )
                if replay is not None:
                    return replay[1]

                row = conn.execute("SELECT * FROM submissions WHERE id = ?", (submission_id,)).fetchone()
                if row is None:
                    raise WorkbenchError(404, "NOT_FOUND", f"Submission '{submission_id}' not found")

                participants = set(json.loads(str(row["participant_user_ids_json"])))
                if session.user_id != str(row["author_id"]) and session.user_id not in participants:
                    raise WorkbenchError(
                        403,
                        "IDOR_FORBIDDEN",
                        "Not authorized to import AI candidates into another user's draft",
                    )

                cur_status = str(row["status"])
                if cur_status not in EDITABLE_STATUSES:
                    raise WorkbenchError(
                        409,
                        "INVALID_STATE",
                        f"Cannot import AI candidates in status '{cur_status}'",
                    )

                target_car_id = str(row["target_car_id"])
                validated, bundle_sha256 = validate_and_parse_bundle(
                    payload_bytes,
                    expected_car_id=target_car_id,
                    max_items=MAX_BUNDLE_ITEMS,
                )

                active_base_commit = self.get_active_base_commit(conn)
                now = _utc_now()
                batch = insert_candidate_batch_in_tx(
                    conn,
                    submission_id=submission_id,
                    car_id=target_car_id,
                    imported_by=session.user_id,
                    active_base_commit=active_base_commit,
                    validated_bundle=validated,
                    bundle_sha256=bundle_sha256,
                    created_at=now,
                )
                base_commit_mismatch = bool(batch["baseCommitMismatch"])

                # Record sanitized summary ONLY in immutable review_events hash chain (zero raw excerpt / private path).
                evt, total_events = append_review_event_in_tx(
                    conn,
                    anchor_path=self.config.anchor_path,
                    hmac_secret=self._hmac_secret,
                    submission_id=submission_id,
                    actor_id=session.user_id,
                    actor_role=session.role,
                    action="ai_candidates_imported",
                    replay_request=(idem_key, req_hash),
                    from_status=cur_status,
                    to_status=cur_status,
                    reason=f"Imported AI candidate batch ({batch['itemCount']} items, model={batch['modelName']})",
                    base_commit=active_base_commit,
                    submission_version=int(row["version"]),
                    metadata={
                        "batchId": batch["batchId"],
                        "bundleSha256": bundle_sha256,
                        "itemCount": batch["itemCount"],
                        "modelName": batch["modelName"],
                        "promptVersion": batch["promptVersion"],
                        "adapterMode": batch["adapterMode"],
                        "bundleBaseCommit": batch["baseCommit"],
                        "baseCommitMismatch": base_commit_mismatch,
                    },
                )
                result = {
                    "submissionId": submission_id,
                    "targetCarId": target_car_id,
                    "activeBaseCommit": active_base_commit,
                    "baseCommitMismatch": base_commit_mismatch,
                    "batch": batch,
                }
                # Defer idempotency caching until AFTER external audit_anchor.json sync succeeds.
                self._record_pending_anchor_in_tx(
                    conn,
                    evt=evt,
                    total_events=total_events,
                    action="import_ai_candidates",
                    user_id=session.user_id,
                    target_id=submission_id,
                    idempotency_key=idem_key,
                    request_hash=req_hash,
                    status_code=201,
                    response=result,
                )
            self._reconcile_pending_anchor_under_lock(required=True)
        return result

    def list_ai_candidates(
        self,
        session: AuthenticatedSession,
        *,
        submission_id: str,
    ) -> dict[str, Any]:
        """Read-only list of imported AI candidate batches/items (allowed even when WORKBENCH_ENABLED=false)."""
        with read_conn(self.config.db_path) as conn:
            row = conn.execute("SELECT * FROM submissions WHERE id = ?", (submission_id,)).fetchone()
            if row is None:
                raise WorkbenchError(404, "NOT_FOUND", f"Submission '{submission_id}' not found")
            participants = set(json.loads(str(row["participant_user_ids_json"])))
            if session.role != "admin" and session.user_id != str(row["author_id"]) and session.user_id not in participants:
                raise WorkbenchError(
                    403,
                    "IDOR_FORBIDDEN",
                    "Not authorized to view AI candidates for this submission",
                )
            active_base_commit = self.get_active_base_commit(conn)
            batches = list_candidate_batches(
                conn,
                submission_id=submission_id,
                active_base_commit=active_base_commit,
            )
        return {
            "submissionId": submission_id,
            "targetCarId": str(row["target_car_id"]),
            "activeBaseCommit": active_base_commit,
            "baseCommitMismatch": any(bool(b["baseCommitMismatch"]) for b in batches),
            "batches": batches,
        }

    def dispose_ai_candidate(
        self,
        session: AuthenticatedSession,
        *,
        submission_id: str,
        item_pk: str,
        disposition: str,
        note: str = "",
        idempotency_key: str | None = None,
    ) -> dict[str, Any]:
        """Record manual disposition ('adopted_to_form' | 'ignored' | 'manual_filled') on an AI candidate item."""
        self.require_enabled()
        disp_clean, note_clean = validate_disposition_input(disposition, note)

        req_fingerprint = {
            "submissionId": submission_id,
            "itemPk": item_pk,
            "disposition": disp_clean,
            "note": note_clean,
        }

        with acquire_file_lock(self.config.anchor_lock_path):
            self._reconcile_pending_anchor_under_lock()
            with write_tx(self.config.db_path) as conn:
                self.require_enabled(conn)
                idem_key, req_hash, replay = self._check_idempotency(
                    conn,
                    user_id=session.user_id,
                    action="dispose_ai_candidate",
                    target_id=f"{submission_id}:{item_pk}",
                    idempotency_key=idempotency_key,
                    request_body=req_fingerprint,
                )
                if replay is not None:
                    return replay[1]

                sub = conn.execute("SELECT * FROM submissions WHERE id = ?", (submission_id,)).fetchone()
                if sub is None:
                    raise WorkbenchError(404, "NOT_FOUND", f"Submission '{submission_id}' not found")
                participants = set(json.loads(str(sub["participant_user_ids_json"])))
                if session.user_id != str(sub["author_id"]) and session.user_id not in participants:
                    raise WorkbenchError(
                        403,
                        "IDOR_FORBIDDEN",
                        "Not authorized to dispose AI candidates on another user's draft",
                    )

                cur_status = str(sub["status"])
                if cur_status not in EDITABLE_STATUSES:
                    raise WorkbenchError(
                        409,
                        "INVALID_STATE",
                        f"Cannot dispose AI candidate in status '{cur_status}'",
                    )

                item_row = conn.execute(
                    "SELECT * FROM ai_candidate_items WHERE item_pk = ? AND submission_id = ?",
                    (item_pk, submission_id),
                ).fetchone()
                if item_row is None:
                    raise WorkbenchError(404, "NOT_FOUND", f"AI candidate item '{item_pk}' not found")

                item_payload = json.loads(str(item_row["payload_json"]))
                if disp_clean == "adopted_to_form" and not is_item_adoptable_to_form(item_payload):
                    raise WorkbenchError(
                        400,
                        "ADOPTION_NOT_ALLOWED",
                        "This candidate item cannot be adopted directly to the form; use 'ignored' or 'manual_filled'",
                    )

                prev_disposition = str(item_row["disposition"])
                now = _utc_now()
                conn.execute(
                    """
                    UPDATE ai_candidate_items
                    SET disposition = ?, disposition_note = ?, disposed_by = ?, disposed_at = ?
                    WHERE item_pk = ? AND submission_id = ?
                    """,
                    (disp_clean, note_clean, session.user_id, now, item_pk, submission_id),
                )
                updated_row = conn.execute(
                    "SELECT * FROM ai_candidate_items WHERE item_pk = ? AND submission_id = ?",
                    (item_pk, submission_id),
                ).fetchone()
                assert updated_row is not None
                serialized_item = serialize_item_row(updated_row)

                active_base_commit = self.get_active_base_commit(conn)
                evt, total_events = append_review_event_in_tx(
                    conn,
                    anchor_path=self.config.anchor_path,
                    hmac_secret=self._hmac_secret,
                    submission_id=submission_id,
                    actor_id=session.user_id,
                    actor_role=session.role,
                    action="ai_candidate_disposed",
                    replay_request=(idem_key, req_hash),
                    from_status=cur_status,
                    to_status=cur_status,
                    reason=(
                        f"Disposed AI candidate {item_row['item_id']} "
                        f"({item_row['target_field_key']}): {prev_disposition} -> {disp_clean}"
                    ),
                    base_commit=active_base_commit,
                    submission_version=int(sub["version"]),
                    metadata={
                        "batchId": str(item_row["batch_id"]),
                        "itemPk": item_pk,
                        "itemId": str(item_row["item_id"]),
                        "targetFieldKey": str(item_row["target_field_key"]),
                        "fromDisposition": prev_disposition,
                        "toDisposition": disp_clean,
                        "hasNote": bool(note_clean),
                    },
                )
                result = {
                    "submissionId": submission_id,
                    "item": serialized_item,
                }
                # Defer idempotency caching until AFTER external audit_anchor.json sync succeeds.
                self._record_pending_anchor_in_tx(
                    conn,
                    evt=evt,
                    total_events=total_events,
                    action="dispose_ai_candidate",
                    user_id=session.user_id,
                    target_id=f"{submission_id}:{item_pk}",
                    idempotency_key=idem_key,
                    request_hash=req_hash,
                    status_code=200,
                    response=result,
                )
            self._reconcile_pending_anchor_under_lock(required=True)
        return result

    def _safe_parse_frozen_diff(self, raw_diff: Any) -> dict[str, Any] | None:
        if not raw_diff:
            return None
        try:
            parsed = json.loads(str(raw_diff))
            return parsed if isinstance(parsed, dict) else None
        except Exception:
            return None

    def _submission_summary_dict(self, row: sqlite3.Row) -> dict[str, Any]:
        diff_obj = self._safe_parse_frozen_diff(row["frozen_diff_json"])
        blocking_codes = diff_obj.get("blockingCodes") if isinstance(diff_obj, dict) else []
        changes = diff_obj.get("changes") if isinstance(diff_obj, dict) else []
        return {
            "id": str(row["id"]),
            "kind": str(row["kind"]),
            "submissionMode": str(row["submission_mode"]),
            "targetCarId": str(row["target_car_id"]),
            "title": str(row["title"]),
            "summaryNote": str(row["summary_note"]),
            "authorId": str(row["author_id"]),
            "participantUserIds": json.loads(str(row["participant_user_ids_json"])),
            "status": str(row["status"]),
            "version": int(row["version"]),
            "baseCommit": str(row["base_commit"]),
            "riskClass": row["risk_class"],
            "blockingCodes": blocking_codes if isinstance(blocking_codes, list) else [],
            "changeCount": len(changes) if isinstance(changes, list) else 0,
            "humanApprovedBy": row["human_approved_by"],
            "humanApprovedAt": row["human_approved_at"],
            "lastReviewReason": row["last_review_reason"],
            "exportBundleName": row["export_bundle_name"],
            "createdAt": str(row["created_at"]),
            "updatedAt": str(row["updated_at"]),
        }

    def _build_submission_detail(self, conn: sqlite3.Connection, submission_id: str) -> dict[str, Any]:
        row = conn.execute("SELECT * FROM submissions WHERE id = ?", (submission_id,)).fetchone()
        assert row is not None
        summary = self._submission_summary_dict(row)
        assigned = conn.execute("SELECT reviewer_id FROM submission_reviewers WHERE submission_id=?",
                                (submission_id,)).fetchone()
        summary["assignedReviewerId"] = assigned[0] if assigned else None
        binding = conn.execute("SELECT * FROM submission_versions WHERE submission_id=?", (submission_id,)).fetchone()
        if binding:
            summary.update(versionId=binding["version_id"], mappingRevision=binding["mapping_revision"])
        evidence_rows = conn.execute(
            "SELECT * FROM evidence_assets WHERE submission_id = ? AND deleted = 0 ORDER BY created_at ASC",
            (submission_id,),
        ).fetchall()
        events = conn.execute(
            "SELECT * FROM review_events WHERE submission_id = ? ORDER BY seq ASC",
            (submission_id,),
        ).fetchall()
        summary.update({
            "carPayload": json.loads(str(row["payload_json"])),
            "baseCatalogJsonSha256": str(row["base_catalog_json_sha256"]),
            "baseCarSha256": row["base_car_sha256"],
            "frozenBaseRawSha256": row["frozen_base_raw_sha256"],
            "frozenTargetCarSha256": row["frozen_target_car_sha256"],
            "frozenUpdatedAt": row["frozen_updated_at"],
            "frozenCandidateRawSha256": row["frozen_candidate_raw_sha256"],
            "frozenCandidateJsonSha256": row["frozen_candidate_json_sha256"],
            "frozenImagesManifestSha256": row["frozen_images_manifest_sha256"],
            "frozenEvidenceBindingsSha256": row["frozen_evidence_bindings_sha256"],
            "frozenDiffSha256": row["frozen_diff_sha256"],
            "frozenStructuralDiffsSha256": row["frozen_structural_diffs_sha256"],
            "diff": self._safe_parse_frozen_diff(row["frozen_diff_json"]),
            "riskReasons": json.loads(str(row["risk_reasons_json"])) if row["risk_reasons_json"] else [],
            "eligible03cScopes": json.loads(str(row["eligible_03c_scopes_json"])) if row["eligible_03c_scopes_json"] else [],
            "validationErrors": json.loads(str(row["validation_errors_json"])) if row["validation_errors_json"] else [],
            "validationWarnings": json.loads(str(row["validation_warnings_json"])) if row["validation_warnings_json"] else [],
            "evidenceAssets": [
                {
                    "assetId": str(e["asset_id"]),
                    "carId": str(e["car_id"]),
                    "canonicalUrl": str(e["canonical_url"]),
                    "sha256": str(e["sha256"]),
                    "sizeBytes": int(e["size_bytes"]),
                    "width": int(e["width"]),
                    "height": int(e["height"]),
                    "caption": str(e["caption"]),
                    "category": str(e["category"]),
                    "sourceNote": str(e["source_note"]),
                    "boundFieldPath": str(e["bound_field_path"]),
                    "previewUrl": f"/api/workbench/evidence/{e['asset_id']}",
                    "createdAt": str(e["created_at"]),
                }
                for e in evidence_rows
            ],
            "reviewHistory": [self._event_dict(e) for e in events],
        })
        return summary

    def _event_dict(self, row: sqlite3.Row) -> dict[str, Any]:
        return {
            "seq": int(row["seq"]),
            "eventId": str(row["event_id"]),
            "submissionId": row["submission_id"],
            "actorId": str(row["actor_id"]),
            "actorRole": str(row["actor_role"]),
            "action": str(row["action"]),
            "fromStatus": row["from_status"],
            "toStatus": row["to_status"],
            "reason": str(row["reason"]),
            "baseCommit": str(row["base_commit"]),
            "candidateJsonSha256": row["candidate_json_sha256"],
            "diffSha256": row["diff_sha256"],
            "riskClass": row["risk_class"],
            "submissionVersion": row["submission_version"],
            "metadata": json.loads(str(row["metadata_json"])),
            "createdAt": str(row["created_at"]),
            "prevHash": str(row["prev_hash"]),
            "eventHash": str(row["event_hash"]),
        }
