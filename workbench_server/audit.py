"""Append-only review audit hash chain + serialized external anchor + stable key + offline verifier."""
from __future__ import annotations

from contextlib import contextmanager
from datetime import datetime, timezone
import hashlib
import hmac
import json
import os
from pathlib import Path
import secrets
import sqlite3
import stat
import threading
import time
from typing import Any, Iterable, Iterator

from .config import check_no_links_in_path
from .errors import WorkbenchError

GENESIS_PREV_HASH = "0" * 64

_PROCESS_LOCKS_GUARD = threading.Lock()
_PROCESS_LOCKS: dict[str, threading.RLock] = {}


def _get_process_lock(lock_path: Path) -> threading.RLock:
    key = str(lock_path.resolve())
    with _PROCESS_LOCKS_GUARD:
        lk = _PROCESS_LOCKS.get(key)
        if lk is None:
            lk = threading.RLock()
            _PROCESS_LOCKS[key] = lk
        return lk


@contextmanager
def acquire_file_lock(lock_path: Path, *, timeout_seconds: float = 15.0) -> Iterator[None]:
    """Serialize both threads (RLock) and OS processes (msvcrt/fcntl exclusive file lock)."""
    lock_path.parent.mkdir(parents=True, exist_ok=True)
    check_no_links_in_path(lock_path, allow_missing_leaf=True)
    proc_lock = _get_process_lock(lock_path)
    acquired_thread = proc_lock.acquire(timeout=timeout_seconds)
    if not acquired_thread:
        raise WorkbenchError(503, "LOCK_TIMEOUT", f"Timed out acquiring lock: {lock_path.name}")
    fd: int | None = None
    try:
        fd = os.open(str(lock_path), os.O_CREAT | os.O_RDWR, 0o600)
        deadline = time.monotonic() + timeout_seconds
        while True:
            try:
                if os.name == "nt":
                    import msvcrt

                    os.lseek(fd, 0, os.SEEK_SET)
                    msvcrt.locking(fd, msvcrt.LK_NBLCK, 1)
                else:
                    import fcntl

                    fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
                break
            except OSError:
                if time.monotonic() >= deadline:
                    raise WorkbenchError(503, "LOCK_TIMEOUT", f"Timed out acquiring OS file lock: {lock_path.name}") from None
                time.sleep(0.01)
        try:
            yield
        finally:
            try:
                if os.name == "nt":
                    import msvcrt

                    os.lseek(fd, 0, os.SEEK_SET)
                    msvcrt.locking(fd, msvcrt.LK_UNLCK, 1)
                else:
                    import fcntl

                    fcntl.flock(fd, fcntl.LOCK_UN)
            except OSError:
                pass
    finally:
        if fd is not None:
            try:
                os.close(fd)
            except OSError:
                pass
        proc_lock.release()


def load_or_init_stable_hmac_secret(
    key_path: Path,
    *,
    explicit_secret: bytes | None,
    allow_initial_create: bool,
) -> bytes | None:
    """Load stable HMAC secret from explicit config or out-of-repo protected key file.
    Only creates a brand-new key file when allow_initial_create is True (empty DB with no prior history)."""
    if explicit_secret is not None:
        return explicit_secret

    check_no_links_in_path(key_path, allow_missing_leaf=True)
    if key_path.exists():
        st = key_path.lstat()
        if stat.S_ISLNK(st.st_mode) or getattr(st, "st_file_attributes", 0) & stat.FILE_ATTRIBUTE_REPARSE_POINT:
            return None
        if not stat.S_ISREG(st.st_mode):
            return None
        try:
            raw_hex = key_path.read_text(encoding="ascii").strip()
            secret = bytes.fromhex(raw_hex)
            if len(secret) < 16:
                return None
            return secret
        except Exception:
            return None

    if not allow_initial_create:
        return None

    key_path.parent.mkdir(parents=True, exist_ok=True)
    secret = secrets.token_bytes(32)

    def _opener(path: str, flags: int) -> int:
        return os.open(path, flags, 0o600)

    try:
        with open(key_path, "xb", opener=_opener) as f:
            f.write((secret.hex() + "\n").encode("ascii"))
    except FileExistsError:
        return load_or_init_stable_hmac_secret(key_path, explicit_secret=None, allow_initial_create=False)
    try:
        os.chmod(key_path, 0o600)
    except OSError:
        pass
    return secret


def canonical_json_bytes(value: Any) -> bytes:
    return json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":"), allow_nan=False).encode("utf-8")


def replay_request_digest(key: str, request_hash: str) -> str:
    """Bind the pending replay to its audit event without copying the key into review history."""
    return hashlib.sha256(canonical_json_bytes([key, request_hash])).hexdigest()


def compute_event_hash(
    *,
    seq: int,
    event_id: str,
    submission_id: str | None,
    actor_id: str,
    actor_role: str,
    action: str,
    from_status: str | None,
    to_status: str | None,
    reason: str,
    base_commit: str,
    candidate_json_sha256: str | None,
    diff_sha256: str | None,
    risk_class: str | None,
    submission_version: int | None,
    metadata_json: str,
    created_at: str,
    prev_hash: str,
) -> str:
    payload = {
        "seq": seq,
        "eventId": event_id,
        "submissionId": submission_id,
        "actorId": actor_id,
        "actorRole": actor_role,
        "action": action,
        "fromStatus": from_status,
        "toStatus": to_status,
        "reason": reason,
        "baseCommit": base_commit,
        "candidateJsonSha256": candidate_json_sha256,
        "diffSha256": diff_sha256,
        "riskClass": risk_class,
        "submissionVersion": submission_version,
        "metadataJson": metadata_json,
        "createdAt": created_at,
        "prevHash": prev_hash,
    }
    return hashlib.sha256(canonical_json_bytes(payload)).hexdigest()


def _stored_event_hash(row: sqlite3.Row) -> str:
    return compute_event_hash(
        seq=int(row["seq"]),
        event_id=str(row["event_id"]),
        submission_id=row["submission_id"],
        actor_id=str(row["actor_id"]),
        actor_role=str(row["actor_role"]),
        action=str(row["action"]),
        from_status=row["from_status"],
        to_status=row["to_status"],
        reason=str(row["reason"]),
        base_commit=str(row["base_commit"]),
        candidate_json_sha256=row["candidate_json_sha256"],
        diff_sha256=row["diff_sha256"],
        risk_class=row["risk_class"],
        submission_version=row["submission_version"],
        metadata_json=str(row["metadata_json"]),
        created_at=str(row["created_at"]),
        prev_hash=str(row["prev_hash"]),
    )


def _event_hash_matches(row: sqlite3.Row) -> bool:
    try:
        return _stored_event_hash(row) == row["event_hash"]
    except (TypeError, ValueError, RecursionError, OverflowError):
        return False


def _history_errors(rows: Iterable[sqlite3.Row]) -> Iterator[str]:
    previous = GENESIS_PREV_HASH
    for expected, row in enumerate(rows, 1):
        seq = row["seq"]
        if seq != expected:
            yield f"Non-monotonic or gapped sequence: expected {expected}, got {seq}"
        if row["prev_hash"] != previous:
            yield f"Broken prev_hash link at seq {seq}"
        if not _event_hash_matches(row):
            yield f"Event hash mismatch (tampered row) at seq {seq}"
        previous = row["event_hash"]


def _sign_anchor(anchor_body: dict[str, Any], hmac_secret: bytes) -> str:
    return hmac.new(hmac_secret, canonical_json_bytes(anchor_body), hashlib.sha256).hexdigest()


def _anchor_fields(pairs):
    fields = dict(pairs)
    if len(fields) != len(pairs):
        raise ValueError("Duplicate anchor field")
    return fields


def _read_anchor(anchor_path: Path, hmac_secret: bytes | None) -> tuple[bool, dict[str, Any] | None, str]:
    """Share structural checks with the offline verifier, which can run without a key."""
    if not anchor_path.exists():
        return False, None, "External audit anchor file missing"
    try:
        check_no_links_in_path(anchor_path, allow_missing_leaf=False)
        st = anchor_path.lstat()
        if not stat.S_ISREG(st.st_mode):
            return False, None, "External audit anchor is not a regular file"
        anchor = json.loads(anchor_path.read_text(encoding="utf-8"), object_pairs_hook=_anchor_fields)
    except Exception:
        return False, None, "External audit anchor unreadable or corrupted"
    if not isinstance(anchor, dict):
        return False, None, "External audit anchor is not a JSON object"
    if (type(anchor.get("schemaVersion")) is not int or anchor["schemaVersion"] != 1
            or any(type(anchor.get(field)) is not int or anchor[field] < 0 for field in ("latestSeq", "eventCount"))
            or not isinstance(anchor.get("latestEventHash"), str)):
        return False, None, "Invalid external audit anchor fields"
    anchor_mac = anchor.get("anchorMac")
    if not isinstance(anchor_mac, str) or not anchor_mac.isascii():
        return False, None, "External audit anchor MAC verification failed"
    if hmac_secret is not None:
        body = {k: v for k, v in anchor.items() if k != "anchorMac"}
        try:
            expected_mac = _sign_anchor(body, hmac_secret)
        except (ValueError, RecursionError):
            return False, None, "Invalid external audit anchor fields"
        if not hmac.compare_digest(anchor_mac, expected_mac):
            return False, None, "External audit anchor MAC verification failed"
    return True, anchor, ""


def read_and_verify_anchor(anchor_path: Path, hmac_secret: bytes | None) -> tuple[bool, dict[str, Any] | None, str]:
    if hmac_secret is None:
        return False, None, "Stable HMAC key missing or corrupted; audit anchor frozen fail-closed"
    return _read_anchor(anchor_path, hmac_secret)


def verify_anchor_matches_db_tip_in_tx(
    conn: sqlite3.Connection,
    *,
    anchor_path: Path,
    hmac_secret: bytes | None,
) -> None:
    """Fail-closed check before appending a new audit event.
    If DB already has events (seq > 0), anchor & HMAC key MUST exist and match DB tail exactly."""
    row = conn.execute(
        "SELECT COUNT(*) AS cnt, MAX(seq) AS max_seq FROM review_events"
    ).fetchone()
    cnt = int(row["cnt"])
    max_seq = int(row["max_seq"] or 0)
    if hmac_secret is None:
        raise WorkbenchError(
            409,
            "AUDIT_ANCHOR_FROZEN",
            "Stable HMAC key missing or corrupted; audit writes frozen. Restore the out-of-repo key file before resuming.",
        )

    ok, anchor, reason = read_and_verify_anchor(anchor_path, hmac_secret)
    # Even the first pending write needs the original signed genesis anchor for recovery.
    if not ok or anchor is None:
        raise WorkbenchError(
            409,
            "AUDIT_ANCHOR_FROZEN",
            f"External audit anchor failed verification ({reason}). Manual recovery required.",
        )
    last_row = conn.execute("SELECT event_hash FROM review_events WHERE seq = ?", (max_seq,)).fetchone()
    db_last_hash = str(last_row["event_hash"]) if last_row else GENESIS_PREV_HASH
    if (anchor["latestSeq"] != max_seq or anchor["eventCount"] != cnt
            or anchor["latestEventHash"] != db_last_hash):
        raise WorkbenchError(
            409,
            "AUDIT_ANCHOR_FROZEN",
            "External audit anchor diverges from database tail (possible truncation or tampering); audit writes frozen fail-closed.",
        )


def verify_anchor_for_pending_recovery(
    conn: sqlite3.Connection,
    *,
    anchor_path: Path,
    hmac_secret: bytes | None,
    prev_seq: int,
    prev_event_hash: str,
    target_seq: int,
    target_event_count: int,
    target_event_hash: str,
    verify_history: bool = True,
) -> bool:
    """Fail-closed check before advancing an external audit anchor during crash recovery.
    Returns True if anchor is already synced to target_seq, False if it cleanly matches prev_seq
    and can safely advance to target_seq. Raises 409 AUDIT_ANCHOR_FROZEN on any tampering/corruption."""
    if hmac_secret is None:
        raise WorkbenchError(
            409,
            "AUDIT_ANCHOR_FROZEN",
            "Stable HMAC key missing or corrupted; cannot recover pending audit anchor.",
        )

    if any(type(n) is not int for n in (prev_seq, target_seq, target_event_count)):
        raise WorkbenchError(409, "AUDIT_ANCHOR_FROZEN", "Invalid pending audit counters")
    db_row = conn.execute("SELECT COUNT(*) AS cnt, MAX(seq) AS max_seq FROM review_events").fetchone()
    db_cnt = int(db_row["cnt"])
    db_max_seq = int(db_row["max_seq"] or 0)
    if db_cnt != target_event_count or db_max_seq != target_seq or db_cnt != db_max_seq:
        raise WorkbenchError(
            409,
            "AUDIT_ANCHOR_FROZEN",
            "Database audit tail diverges from pending anchor recovery target; frozen fail-closed.",
        )
    tail_row = conn.execute("SELECT * FROM review_events WHERE seq = ?", (target_seq,)).fetchone()
    previous = conn.execute("SELECT event_hash FROM review_events WHERE seq = ?", (prev_seq,)).fetchone()
    expected_prev = previous["event_hash"] if previous else GENESIS_PREV_HASH
    if (tail_row is None or tail_row["event_hash"] != target_event_hash
            or prev_seq != target_seq - 1 or tail_row["prev_hash"] != prev_event_hash
            or prev_event_hash != expected_prev or not _event_hash_matches(tail_row)):
        raise WorkbenchError(
            409,
            "AUDIT_ANCHOR_FROZEN",
            "Database audit event hash diverges from pending recovery record; frozen fail-closed.",
        )
    if verify_history:
        # A previous process may have left this transaction unfinished. Check the
        # entire prefix, not just its stored last hash, before confirming a receipt.
        prior = conn.execute("SELECT * FROM review_events WHERE seq < ? ORDER BY seq", (target_seq,))
        error = next(_history_errors(prior), None)
        if error:
            raise WorkbenchError(409, "AUDIT_ANCHOR_FROZEN", error)

    ok, anchor, reason = read_and_verify_anchor(anchor_path, hmac_secret)
    if not ok or anchor is None:
        raise WorkbenchError(
            409,
            "AUDIT_ANCHOR_FROZEN",
            f"External audit anchor failed verification during recovery ({reason}); frozen fail-closed.",
        )

    a_seq = anchor.get("latestSeq")
    a_cnt = anchor.get("eventCount")
    a_hash = anchor.get("latestEventHash")
    if a_seq == target_seq and a_cnt == target_event_count and a_hash == target_event_hash:
        return True
    expected_prev_cnt = target_event_count - 1
    if a_seq == prev_seq and a_cnt == expected_prev_cnt and a_hash == prev_event_hash:
        return False

    raise WorkbenchError(
        409,
        "AUDIT_ANCHOR_FROZEN",
        "External audit anchor neither matches previous nor target recovery state; frozen fail-closed.",
    )


def write_anchor_file(
    anchor_path: Path,
    *,
    seq: int,
    event_count: int,
    latest_event_hash: str,
    base_commit: str,
    hmac_secret: bytes,
) -> None:
    anchor_path.parent.mkdir(parents=True, exist_ok=True)
    check_no_links_in_path(anchor_path, allow_missing_leaf=True)
    body = {
        "schemaVersion": 1,
        "baseCommit": base_commit,
        "latestSeq": seq,
        "eventCount": event_count,
        "latestEventHash": latest_event_hash,
        "updatedAt": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
    }
    sealed = {**body, "anchorMac": _sign_anchor(body, hmac_secret)}
    raw = (json.dumps(sealed, ensure_ascii=False, indent=2, sort_keys=True) + "\n").encode("utf-8")

    tmp_path = anchor_path.with_name(f".{anchor_path.name}.{secrets.token_hex(6)}.tmp")
    tmp_path.write_bytes(raw)
    try:
        if anchor_path.exists():
            try:
                os.chmod(anchor_path, stat.S_IWRITE | stat.S_IREAD)
            except OSError:
                pass
        os.replace(tmp_path, anchor_path)
        try:
            os.chmod(anchor_path, stat.S_IREAD)
        except OSError:
            pass
    finally:
        if tmp_path.exists():
            tmp_path.unlink(missing_ok=True)


def append_review_event_in_tx(
    conn: sqlite3.Connection,
    *,
    anchor_path: Path,
    hmac_secret: bytes | None,
    submission_id: str | None,
    actor_id: str,
    actor_role: str,
    action: str,
    from_status: str | None,
    to_status: str | None,
    reason: str,
    base_commit: str,
    candidate_json_sha256: str | None = None,
    diff_sha256: str | None = None,
    risk_class: str | None = None,
    submission_version: int | None = None,
    metadata: dict[str, Any] | None = None,
    replay_request: tuple[str, str] | None = None,
) -> tuple[dict[str, Any], int]:
    """Verify external anchor against DB tip, then append an immutable audit event inside an active BEGIN IMMEDIATE tx."""
    verify_anchor_matches_db_tip_in_tx(conn, anchor_path=anchor_path, hmac_secret=hmac_secret)

    row = conn.execute(
        "SELECT seq, event_hash FROM review_events ORDER BY seq DESC LIMIT 1"
    ).fetchone()
    if row is None:
        next_seq = 1
        prev_hash = GENESIS_PREV_HASH
    else:
        next_seq = int(row["seq"]) + 1
        prev_hash = str(row["event_hash"])

    event_id = f"evt_{secrets.token_hex(12)}"
    created_at = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    if replay_request is not None:
        metadata = {**(metadata or {}), "replayRequestSha256": replay_request_digest(*replay_request)}
    metadata_json = canonical_json_bytes(metadata or {}).decode("utf-8")
    event_hash = compute_event_hash(
        seq=next_seq,
        event_id=event_id,
        submission_id=submission_id,
        actor_id=actor_id,
        actor_role=actor_role,
        action=action,
        from_status=from_status,
        to_status=to_status,
        reason=reason,
        base_commit=base_commit,
        candidate_json_sha256=candidate_json_sha256,
        diff_sha256=diff_sha256,
        risk_class=risk_class,
        submission_version=submission_version,
        metadata_json=metadata_json,
        created_at=created_at,
        prev_hash=prev_hash,
    )
    conn.execute(
        """
        INSERT INTO review_events (
            seq, event_id, submission_id, actor_id, actor_role, action,
            from_status, to_status, reason, base_commit, candidate_json_sha256,
            diff_sha256, risk_class, submission_version, metadata_json,
            created_at, prev_hash, event_hash
        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        """,
        (
            next_seq, event_id, submission_id, actor_id, actor_role, action,
            from_status, to_status, reason, base_commit, candidate_json_sha256,
            diff_sha256, risk_class, submission_version, metadata_json,
            created_at, prev_hash, event_hash,
        ),
    )
    total_events = int(conn.execute("SELECT COUNT(*) FROM review_events").fetchone()[0])
    event_dict = {
        "seq": next_seq,
        "eventId": event_id,
        "submissionId": submission_id,
        "actorId": actor_id,
        "actorRole": actor_role,
        "action": action,
        "fromStatus": from_status,
        "toStatus": to_status,
        "reason": reason,
        "baseCommit": base_commit,
        "candidateJsonSha256": candidate_json_sha256,
        "diffSha256": diff_sha256,
        "riskClass": risk_class,
        "submissionVersion": submission_version,
        "metadata": metadata or {},
        "createdAt": created_at,
        "prevHash": prev_hash,
        "eventHash": event_hash,
    }
    return event_dict, total_events


def verify_audit_chain(
    db_path: Path,
    anchor_path: Path,
    *,
    hmac_secret: bytes | None = None,
) -> dict[str, Any]:
    """Offline verifier that checks DB append-only triggers, sequential SHA-256 hash chain,
    and external anchor consistency (detecting row tampering, truncation, or full chain recomputation)."""
    errors: list[str] = []
    if not db_path.is_file():
        return {"ok": False, "eventCount": 0, "latestSeq": 0, "latestEventHash": GENESIS_PREV_HASH, "errors": ["DB file missing"]}

    conn = sqlite3.connect(str(db_path))
    conn.row_factory = sqlite3.Row
    try:
        triggers = {
            r[0]
            for r in conn.execute(
                "SELECT name FROM sqlite_master WHERE type='trigger' AND tbl_name='review_events'"
            ).fetchall()
        }
        for required_trg in ("trg_review_events_no_update", "trg_review_events_no_delete"):
            if required_trg not in triggers:
                errors.append(f"Missing append-only trigger: {required_trg}")

        rows = conn.execute("SELECT * FROM review_events ORDER BY seq ASC").fetchall()
    finally:
        conn.close()

    errors.extend(_history_errors(rows))
    latest_seq = rows[-1]["seq"] if rows else 0
    latest_hash = rows[-1]["event_hash"] if rows else GENESIS_PREV_HASH

    ok, anchor, reason = _read_anchor(anchor_path, hmac_secret)
    if not ok or anchor is None:
        errors.append(reason)
    else:
        if anchor["eventCount"] != len(rows) or anchor["latestSeq"] != latest_seq:
            errors.append(
                f"Anchor mismatch (truncation/divergence): anchor seq={anchor['latestSeq']} count={anchor['eventCount']}, db seq={latest_seq} count={len(rows)}"
            )
        if anchor["latestEventHash"] != latest_hash:
            errors.append(f"Anchor hash mismatch at seq {latest_seq} (possible DB chain recomputation or tampering)")

    return {
        "ok": len(errors) == 0,
        "eventCount": len(rows),
        "latestSeq": latest_seq,
        "latestEventHash": latest_hash,
        "errors": errors,
    }
