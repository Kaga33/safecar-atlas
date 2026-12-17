"""Private, synthetic-only rehearsal. No signing, external delivery or HTTP endpoint.

The append-only review chain is the sole state store. Its external anchor also
covers cancellation and delivery, so no resettable queue can revive a request.
"""
from datetime import datetime, timedelta, timezone
import json
import re
import uuid

from . import version_exchange as exchange
from .audit import acquire_file_lock, append_review_event_in_tx, verify_audit_chain
from .db import write_tx
from .errors import WorkbenchError
from .versions import conflict


_OWNER = "reviewer_a"  # Fixed demo identity only. Never infer a production owner from a role.
_EVENT = "version_release_rehearsal"
_NEXT = {"frozen": "confirmed", "confirmed": "queued", "queued": "pr_checked", "pr_checked": "main_checked"}
_STOP = {"revoked", "stopped"}


def _now():
    return datetime.now(timezone.utc).replace(microsecond=0)


def _require(ok, code="VERSION_RELEASE_BLOCKED"):
    if not ok:
        conflict(code)


def _owner(conn, session_id):
    # Check session and account in the same writer transaction as the decision.
    active = conn.execute("""SELECT 1 FROM sessions s JOIN users u ON s.user_id=u.user_id
        WHERE s.session_id=? AND s.revoked=0 AND s.expires_at>? AND u.active=1
        AND u.user_id=? AND u.auth_provider='demo_local' AND u.external_subject=?
        AND u.role='admin'""", (session_id, datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
                                _OWNER, "demo_local:" + _OWNER)).fetchone()
    if not active:
        raise WorkbenchError(403, "VERSION_OWNER_REQUIRED", "Demo owner required")


def _freeze_inputs(service, conn, base, request_id, run_id):
    service.rules.verify_rules_unmodified()
    _require(service.rules.current_head_commit() == base)
    record = exchange.approval_record(conn, request_id)
    car = record["car_id"]
    _require(record["base_commit"] == base and record["reviewer_id"] == _OWNER
             and record["author_id"] != _OWNER and record["reason"].strip())
    # Match the actual approval, not merely an earlier approval for this car.
    approvals = []
    editors = {}
    for event in conn.execute("""SELECT * FROM review_events WHERE base_commit=?
            AND action IN ('version_create','version_save','version_submit','version_approve') ORDER BY seq""",
                              (base,)):
        meta = json.loads(event["metadata_json"])
        if event["action"] == "version_approve" and meta.get("carId") == car:
            approvals.append((event, meta))
        elif event["action"] != "version_approve":
            editors.setdefault(meta.get("requestId"), set()).add(event["actor_id"])
    _require(approvals and len(approvals) == record["mapping_revision"])
    decision, meta = approvals[-1]
    _require(meta.get("requestId") == request_id, "VERSION_REVIEW_DRIFT")
    guard = service.rules._guard
    mapping = guard.loads_strict(record["mapping"])
    # A later source-only correction must not conceal who wrote the original identity.
    for counter, (event, item) in enumerate(approvals, 1):
        prior = exchange.approval_record(conn, item["requestId"])
        _require(item.get("approvalSha256") == exchange.digest(prior)
                 and prior["mapping_revision"] == counter and prior["base_commit"] == base
                 and prior["car_id"] == car, "VERSION_REVIEW_DRIFT")
        if guard.loads_strict(prior["mapping"])["versionId"] == mapping["versionId"]:
            _require(editors.get(prior["id"]) == {prior["author_id"]} and prior["author_id"] != _OWNER
                     and prior["reviewer_id"] == event["actor_id"] == _OWNER
                     and event["actor_role"] == "admin" and event["to_status"] == "approved"
                     and event["submission_version"] == prior["revision"], "VERSION_REVIEW_CONFLICT")
    rules = guard.version_rules()
    _require("release_evidence_sha256" in rules)
    snapshot, _, _ = service.rules.read_base_snapshot(base)
    body = dict(baseCommit=base, carId=car, mappingRevision=record["mapping_revision"],
                versionId=mapping["versionId"], submissionId=None)
    package = exchange.make_package(service, conn, base, snapshot, body)
    proposed = guard.encoded(dict(schema=rules["SCHEMA"], revision=1, mappings=[dict(mapping, revision=1)]))
    binding = rules["initial_review_binding"](snapshot, proposed, record["mapping_revision"])
    _require(package["sha256"] == binding["candidateSha256"])
    audit = decision["event_hash"]
    reviewed = decision["created_at"]
    evidence = rules["release_evidence_sha256"](binding, run_id, _OWNER, reviewed, audit)
    # A short local window; never extend it on retries or restart.
    deadline = guard._parse_utc_timestamp(reviewed, "reviewedAt") + timedelta(hours=1)
    return dict(runId=run_id, requestId=request_id, baseCommit=base, reviewedAt=reviewed,
                expiresAt=deadline.strftime("%Y-%m-%dT%H:%M:%SZ"), reviewAuditSha256=audit,
                reviewEvidenceSha256=evidence, reviewSha256=exchange.digest(binding),
                proposedSha256=binding["proposedSha256"], versionId=binding["versionId"])


def _history(conn, base):
    latest = {}
    for row in conn.execute("SELECT * FROM review_events WHERE action=? AND base_commit=? ORDER BY seq",
                            (_EVENT, base)):
        data = json.loads(row["metadata_json"])
        run = data["frozen"]["runId"]
        prior = latest.get(run)
        _require(row["actor_id"] == _OWNER and row["from_status"] == (prior["state"] if prior else None)
                 and row["to_status"] == data["state"])
        latest[run] = data
    return latest


def _check_proof(current, state, proof):
    frozen = current["frozen"]
    expected = dict(runId=frozen["runId"], reviewEvidenceSha256=frozen["reviewEvidenceSha256"],
                    reviewSha256=frozen["reviewSha256"], proposedSha256=frozen["proposedSha256"],
                    baseCommit=frozen["baseCommit"], simulated=True, state=state)
    if state == "confirmed":
        expected["confirmed"] = True
    else:
        expected["deliverySha256"] = current["deliverySha256"]
    if state in ("pr_checked", "main_checked"):
        target = proof.get("targetCommit") if isinstance(proof, dict) else None
        _require(isinstance(target, str) and re.fullmatch("[0-9a-f]{40}", target)
                 and target not in ("0"*40, frozen["baseCommit"]))
        expected.update(targetCommit=target, passed=True)
        if state == "main_checked":
            expected["prTargetCommit"] = current["pr_checked"]
    _require(exchange.encoded(proof) == exchange.encoded(expected), "VERSION_RECEIPT_MISMATCH")


def _transition(service, conn, base, action, key, proof):
    history = _history(conn, base)
    now = _now().strftime("%Y-%m-%dT%H:%M:%SZ")
    if action == "freeze":
        _require(proof is None)
        current = next((r for r in history.values() if r["frozen"]["requestId"] == key), None)
        if current is None:
            _require(all(r["state"] in _STOP for r in history.values()), "VERSION_RELEASE_BUSY")
            run = uuid.uuid4().hex
            _require(run not in history)
            frozen = _freeze_inputs(service, conn, base, key, run)
            _require(frozen["reviewedAt"] <= now < frozen["expiresAt"])
            return None, dict(frozen=frozen, state="frozen", at=now)
    else:
        current = history.get(key)
        _require(current, "VERSION_RUN_UNKNOWN")
    previous, frozen = current["state"], current["frozen"]
    # A recorded main receipt consumes the initial slot permanently, even after expiry.
    if previous == "main_checked":
        _require(action == previous and exchange.digest(proof) == current["proofSha256"], "VERSION_RUN_CLOSED")
        return previous, current
    if action == "revoke":
        _require(proof is None)
        if previous == "revoked":
            return previous, current
        return previous, dict(current, state="revoked", at=now)
    _require(previous not in _STOP, "VERSION_RUN_CLOSED")
    # Persist a stop across clock rollback, repaired inputs and process restarts.
    if not current["at"] <= now < frozen["expiresAt"]:
        return previous, dict(current, state="stopped", at=now, cause="time")
    try:
        actual = _freeze_inputs(service, conn, base, frozen["requestId"], frozen["runId"])
        _require(exchange.encoded(actual) == exchange.encoded(frozen))
    except (WorkbenchError, ValueError, KeyError, TypeError):
        return previous, dict(current, state="stopped", at=now, cause="review")
    if action == "freeze":
        _require(previous == "frozen", "VERSION_RUN_EXISTS")
        return previous, current
    _require(action in (_NEXT.get(previous), previous) and action in _NEXT.values(), "VERSION_RELEASE_ORDER")
    try:
        _check_proof(current, action, proof)
    except (WorkbenchError, TypeError, ValueError):
        if action in ("pr_checked", "main_checked"):
            return previous, dict(current, state="stopped", at=now, cause="receipt")
        raise
    proof_hash = exchange.digest(proof)
    if action == previous:
        if proof_hash != current["proofSha256"]:
            return previous, dict(current, state="stopped", at=now, cause="receipt")
        return previous, current
    result = dict(current, state=action, at=now, proofSha256=proof_hash)
    if action == "confirmed":
        result["deliverySha256"] = exchange.digest(dict(simulated=True, frozen=frozen, confirmation=proof_hash))
    if action in ("pr_checked", "main_checked"):
        result[action] = proof["targetCommit"]
    return previous, result


def rehearse(service, session_id, action, key, proof=None):
    """Use a request ID for freeze, then the returned run ID. Never authorize publication."""
    if not service.config.demo_auth_allowed or not service.hmac_secret:
        raise WorkbenchError(403, "SYNTHETIC_WORKSPACE_REQUIRED", "Isolated rehearsal required")
    _require(isinstance(key, str) and key and isinstance(action, str)
             and action in ("freeze", "revoke", *_NEXT.values()))
    with acquire_file_lock(service.config.anchor_lock_path):
        service._finish_pending_anchor_under_lock()
        with write_tx(service.config.db_path) as conn:
            _owner(conn, session_id)
            if action != "revoke":
                service.require_enabled(conn)
            base = service.get_active_base_commit(conn)
            audit = verify_audit_chain(service.config.db_path, service.config.anchor_path,
                                       hmac_secret=service.hmac_secret)
            _require(audit["ok"], "VERSION_AUDIT_INVALID")
            prior, result = _transition(service, conn, base, action, key, proof)
            changed = prior != result["state"]
            if changed:
                event, count = append_review_event_in_tx(
                    conn, anchor_path=service.config.anchor_path, hmac_secret=service.hmac_secret,
                    submission_id=None, actor_id=_OWNER, actor_role="admin", action=_EVENT,
                    from_status=prior, to_status=result["state"], base_commit=base, reason="", metadata=result)
                service._record_pending_anchor_in_tx(conn, evt=event, total_events=count, action=_EVENT)
        if changed:
            service._finish_pending_anchor_under_lock()
    if result["state"] == "stopped":
        conflict("VERSION_RUN_STOPPED")
    return dict(result, changed=changed, simulated=True, releaseAuthorized=False)
