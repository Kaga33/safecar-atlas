"""Cross-submission anti-split ledger (reserve -> stage -> commit -> exclusive publish) and sanitized opaque bundle exporter."""
from __future__ import annotations

from datetime import datetime, timezone
import hashlib
import hmac
import json
import os
from pathlib import Path
import re
import secrets
import shutil
import sqlite3
import stat
from typing import Any

from .audit import canonical_json_bytes
from .auth import classify_review_identity
from .config import WorkbenchConfig, check_no_links_in_path, validate_outside_repo_no_links
from .errors import WorkbenchError
from .rules_engine import TrustedRulesEngine


def _seal_ledger(body: dict[str, Any], secret: bytes) -> str:
    return hmac.new(secret, canonical_json_bytes(body), hashlib.sha256).hexdigest()


def _check_regular_path(path: Path) -> None:
    check_no_links_in_path(path, allow_missing_leaf=False)
    st = path.lstat()
    if not stat.S_ISREG(st.st_mode):
        raise WorkbenchError(409, "LEDGER_FROZEN", f"Non-regular ledger file rejected: {path.name}")


def _write_ledger_atomic(ledger_path: Path, data: dict[str, Any]) -> None:
    check_no_links_in_path(ledger_path, allow_missing_leaf=True)
    raw = (json.dumps(data, ensure_ascii=False, indent=2, sort_keys=True) + "\n").encode("utf-8")
    tmp = ledger_path.with_name(f".{ledger_path.name}.{secrets.token_hex(6)}.tmp")
    tmp.write_bytes(raw)
    try:
        os.replace(tmp, ledger_path)
    finally:
        if tmp.exists():
            tmp.unlink(missing_ok=True)


def _db_has_prior_exports(conn: sqlite3.Connection, base_commit: str) -> bool:
    mirror = conn.execute(
        "SELECT export_count FROM release_ledger_mirror WHERE base_commit = ?", (base_commit,)
    ).fetchone()
    if mirror is not None and int(mirror["export_count"]) > 0:
        return True
    exported_rows = int(
        conn.execute(
            """
            SELECT COUNT(*) FROM submissions
            WHERE status IN ('exporting_manual_pr', 'exported_for_manual_pr') OR export_bundle_name IS NOT NULL
            """
        ).fetchone()[0]
    )
    return exported_rows > 0


def init_release_ledger_if_brand_new(
    ledger_path: Path,
    conn: sqlite3.Connection,
    *,
    base_commit: str,
    hmac_secret: bytes | None,
) -> None:
    """Initialize an empty release ledger ONLY when the DB has ZERO prior exports and no existing mirror/ledger.
    If DB has prior exports while ledger or HMAC key is missing, do NOT recreate or zero — stay frozen fail-closed!"""
    ledger_path.parent.mkdir(parents=True, exist_ok=True)
    if ledger_path.exists():
        # Do not touch existing ledger on startup; export path will verify it fail-closed.
        return
    if _db_has_prior_exports(conn, base_commit):
        # Prior exports exist in DB, yet external ledger file is missing -> DO NOT recreate or zero!
        return
    existing_mirror = conn.execute(
        "SELECT 1 FROM release_ledger_mirror WHERE base_commit = ?", (base_commit,)
    ).fetchone()
    if existing_mirror is not None:
        return
    if hmac_secret is None:
        return

    now = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    body = {
        "schemaVersion": 2,
        "baseCommit": base_commit,
        "exportCount": 0,
        "exportedSubmissionIds": [],
        "cumulativeTouchedCarIds": [],
        "cumulativeSafetyTouchedCarIds": [],
        "cumulativeClearedByField": {},
        "pendingReservations": {},
        "updatedAt": now,
    }
    seal = _seal_ledger(body, hmac_secret)
    full = {**body, "seal": seal}
    _write_ledger_atomic(ledger_path, full)
    conn.execute(
        """
        INSERT INTO release_ledger_mirror (base_commit, export_count, ledger_seal, updated_at)
        VALUES (?, ?, ?, ?)
        """,
        (base_commit, 0, seal, now),
    )


def _read_signed_ledger(ledger_path: Path, base_commit: str, hmac_secret: bytes | None) -> dict[str, Any]:
    if hmac_secret is None:
        raise WorkbenchError(
            409,
            "LEDGER_FROZEN",
            "Release ledger HMAC key missing or corrupted; exports frozen fail-closed. Restore out-of-repo key file.",
        )
    if not ledger_path.exists():
        raise WorkbenchError(
            409,
            "LEDGER_FROZEN",
            "Release ledger file missing; exports frozen fail-closed. Restore release_ledger.json matching DB history.",
        )
    try:
        _check_regular_path(ledger_path)
        data = json.loads(ledger_path.read_text(encoding="utf-8"))
    except Exception:
        raise WorkbenchError(409, "LEDGER_FROZEN", "Release ledger JSON corrupted; exports frozen") from None
    if not isinstance(data, dict):
        raise WorkbenchError(409, "LEDGER_FROZEN", "Release ledger malformed; exports frozen")

    seal = data.get("seal")
    body = {k: v for k, v in data.items() if k != "seal"}
    try:
        expected_seal = _seal_ledger(body, hmac_secret)
    except (ValueError, RecursionError):
        raise WorkbenchError(409, "LEDGER_FROZEN", "Release ledger cannot be canonicalized") from None
    if not isinstance(seal, str) or not seal.isascii() or not hmac.compare_digest(seal, expected_seal):
        raise WorkbenchError(409, "LEDGER_FROZEN", "Release ledger integrity seal mismatch; exports frozen")

    if body.get("baseCommit") != base_commit:
        raise WorkbenchError(409, "LEDGER_FROZEN", "Release ledger baseCommit mismatch; exports frozen")
    return data


def load_and_verify_ledger(
    ledger_path: Path,
    conn: sqlite3.Connection,
    *,
    base_commit: str,
    hmac_secret: bytes | None,
) -> dict[str, Any]:
    """Require the exact mirror after a ledger transaction has committed."""
    data = _read_signed_ledger(ledger_path, base_commit, hmac_secret)
    mirror = conn.execute(
        "SELECT export_count, ledger_seal, updated_at FROM release_ledger_mirror WHERE base_commit = ?",
        (base_commit,),
    ).fetchone()
    if (mirror is None or mirror["export_count"] != data["exportCount"]
            or mirror["ledger_seal"] != data["seal"] or mirror["updated_at"] != data["updatedAt"]):
        raise WorkbenchError(409, "LEDGER_FROZEN", "Release ledger diverges from DB mirror; exports frozen")

    # Cross-check against actual exported submission rows in DB so ledger can never silently under-count.
    db_exported_count = int(
        conn.execute(
            "SELECT COUNT(*) FROM submissions WHERE status = 'exported_for_manual_pr' AND base_commit = ?",
            (base_commit,),
        ).fetchone()[0]
    )
    if data["exportCount"] < db_exported_count:
        raise WorkbenchError(
            409,
            "LEDGER_FROZEN",
            "Release ledger export count is lower than DB exported submissions; exports frozen fail-closed.",
        )

    return data


def _compute_prospective_unions(
    ledger: dict[str, Any],
    *,
    submission_id: str,
    affected_cars: list[str],
    safety_touched_cars: list[str],
    cleared_fields: dict[str, list[str]],
) -> tuple[list[str], list[str], dict[str, list[str]]]:
    touched = set(ledger["cumulativeTouchedCarIds"]) | set(affected_cars)
    safety = set(ledger["cumulativeSafetyTouchedCarIds"]) | set(safety_touched_cars)
    cleared: dict[str, set[str]] = {
        k: set(v) for k, v in ledger["cumulativeClearedByField"].items()
    }
    for k, v in cleared_fields.items():
        cleared.setdefault(k, set()).update(v)

    # Include any other in-flight reservations so parallel/crashed attempts cannot exceed anti-split caps.
    for res_sub_id, res in (ledger.get("pendingReservations") or {}).items():
        if res_sub_id == submission_id:
            continue
        touched.update(res.get("affectedCars", []))
        safety.update(res.get("safetyTouchedCars", []))
        for k, v in (res.get("clearedFields") or {}).items():
            cleared.setdefault(k, set()).update(v)

    return sorted(touched), sorted(safety), {k: sorted(v) for k, v in sorted(cleared.items())}


def export_staging_path(export_root: Path, job_id: str) -> Path:
    if not re.fullmatch(r"job_[0-9a-f]{16}", job_id):
        raise WorkbenchError(409, "EXPORT_RECOVERY_CONFLICT", "Invalid staging job identity")
    path = export_root / ".staging" / f".export-stage-{job_id}"
    check_no_links_in_path(path, allow_missing_leaf=True)
    return path


def job_ledgers(job: sqlite3.Row, base_commit: str, secret: bytes | None) -> tuple[dict, dict, dict]:
    """Bind all three signed snapshots to a single reservation and submission."""
    try:
        original, reserved, committed = [
            json.loads(job[f"{name}_ledger_json"]) for name in ("original", "reserved", "committed")
        ]
        for snapshot in (original, reserved, committed):
            body = {k: v for k, v in snapshot.items() if k != "seal"}
            if not secret or body["baseCommit"] != base_commit or snapshot["seal"] != _seal_ledger(body, secret):
                raise ValueError
        sid = job["submission_id"]
        reservation = reserved["pendingReservations"][sid]
        expected = dict(reserved)
        expected.update(pendingReservations=dict(reserved["pendingReservations"]),
                        updatedAt=original["updatedAt"], seal=original["seal"])
        del expected["pendingReservations"][sid]
        if (job["base_commit"] != base_commit or expected != original
                or reservation["reservationId"] != job["reservation_id"]
                or reservation["bundleName"] != job["bundle_name"]
                or committed["exportedSubmissionIds"] != [*original["exportedSubmissionIds"], sid]
                or committed["exportCount"] != original["exportCount"] + 1
                or committed["pendingReservations"] != original["pendingReservations"]):
            raise ValueError
        return original, reserved, committed
    except (ValueError, KeyError, TypeError, AttributeError) as exc:
        raise WorkbenchError(409, "LEDGER_FROZEN", "Invalid ledger snapshots for export job") from exc


def verify_ledger_for_recovery(
    ledger_path: Path,
    conn: sqlite3.Connection,
    *,
    base_commit: str,
    hmac_secret: bytes | None,
    reserved_ledger: dict[str, Any],
    committed_ledger: dict[str, Any],
    original_ledger: dict[str, Any] | None = None,
) -> str:
    """Accept only a signed intent's disk/mirror pair, including a crash between file and SQL writes.
    With an original snapshot, recovery is cancelling a reservation and can itself be interrupted."""

    data = _read_signed_ledger(ledger_path, base_commit, hmac_secret)
    mirror = conn.execute(
        "SELECT export_count, ledger_seal, updated_at FROM release_ledger_mirror WHERE base_commit = ?",
        (base_commit,),
    ).fetchone()
    if mirror is None:
        raise WorkbenchError(409, "LEDGER_FROZEN", "Release ledger DB mirror missing during export recovery; frozen fail-closed")

    snapshots = {"reserved": reserved_ledger}
    if original_ledger is None:
        snapshots["committed"] = committed_ledger
    else:
        snapshots["original"] = original_ledger
    for state, snapshot in snapshots.items():
        if data != snapshot:
            continue
        for mirror_state, expected in snapshots.items():
            if original_ledger is None and state == "reserved" and mirror_state == "committed":
                continue
            if (mirror["ledger_seal"] == expected["seal"] and mirror["updated_at"] == expected["updatedAt"]
                    and mirror["export_count"] == expected["exportCount"]):
                return state

    raise WorkbenchError(
        409,
        "LEDGER_FROZEN",
        "Release ledger state diverges from persisted export recovery record; frozen fail-closed",
    )


def build_reserved_and_committed_ledgers(
    ledger: dict[str, Any],
    *,
    submission_id: str,
    opaque_bundle_name: str,
    reservation_id: str,
    affected_cars: list[str],
    safety_touched_cars: list[str],
    cleared_fields: dict[str, list[str]],
    config: WorkbenchConfig,
    hmac_secret: bytes,
) -> tuple[dict[str, Any], dict[str, Any]]:
    """Validate cumulative quotas and return (reserved_ledger, committed_ledger)."""
    exported_ids = list(ledger["exportedSubmissionIds"])
    if submission_id in exported_ids:
        raise WorkbenchError(409, "INVALID_STATE", "Submission already recorded in release ledger")

    touched_union, safety_union, cleared_union = _compute_prospective_unions(
        ledger,
        submission_id=submission_id,
        affected_cars=affected_cars,
        safety_touched_cars=safety_touched_cars,
        cleared_fields=cleared_fields,
    )

    if len(touched_union) > config.max_cumulative_exported_cars:
        raise WorkbenchError(
            409,
            "QUOTA_EXCEEDED",
            f"Cumulative exported cars ({len(touched_union)}) exceeds anti-split cap ({config.max_cumulative_exported_cars})",
            {"cumulativeTouchedCars": len(touched_union), "limit": config.max_cumulative_exported_cars},
        )
    if len(safety_union) > config.max_cumulative_safety_cars:
        raise WorkbenchError(
            409,
            "QUOTA_EXCEEDED",
            f"Cumulative safety-touched cars ({len(safety_union)}) exceeds anti-split cap ({config.max_cumulative_safety_cars})",
            {"cumulativeSafetyCars": len(safety_union), "limit": config.max_cumulative_safety_cars},
        )
    for field_key, car_ids in cleared_union.items():
        if len(car_ids) > config.max_cumulative_cleared_per_field:
            raise WorkbenchError(
                409,
                "QUOTA_EXCEEDED",
                f"Cumulative cleared cars for '{field_key}' ({len(car_ids)}) exceeds anti-split cap ({config.max_cumulative_cleared_per_field})",
                {"field": field_key, "count": len(car_ids), "limit": config.max_cumulative_cleared_per_field},
            )

    now = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    pending = dict(ledger.get("pendingReservations") or {})
    pending[submission_id] = {
        "reservationId": reservation_id,
        "bundleName": opaque_bundle_name,
        "affectedCars": sorted(affected_cars),
        "safetyTouchedCars": sorted(safety_touched_cars),
        "clearedFields": {k: sorted(v) for k, v in sorted(cleared_fields.items())},
        "reservedAt": now,
    }
    reserved_body = {
        "schemaVersion": 2,
        "baseCommit": ledger["baseCommit"],
        "exportCount": int(ledger["exportCount"]),
        "exportedSubmissionIds": exported_ids,
        "cumulativeTouchedCarIds": list(ledger["cumulativeTouchedCarIds"]),
        "cumulativeSafetyTouchedCarIds": list(ledger["cumulativeSafetyTouchedCarIds"]),
        "cumulativeClearedByField": dict(ledger["cumulativeClearedByField"]),
        "pendingReservations": pending,
        "updatedAt": now,
    }
    reserved_ledger = {**reserved_body, "seal": _seal_ledger(reserved_body, hmac_secret)}

    # Committed ledger removes this submission from pendingReservations and merges into committed totals.
    committed_pending = {k: v for k, v in pending.items() if k != submission_id}
    committed_touched = sorted(set(ledger["cumulativeTouchedCarIds"]) | set(affected_cars))
    committed_safety = sorted(set(ledger["cumulativeSafetyTouchedCarIds"]) | set(safety_touched_cars))
    committed_cleared: dict[str, list[str]] = {
        k: list(v) for k, v in ledger["cumulativeClearedByField"].items()
    }
    for k, v in cleared_fields.items():
        committed_cleared[k] = sorted(set(committed_cleared.get(k, [])) | set(v))

    committed_body = {
        "schemaVersion": 2,
        "baseCommit": ledger["baseCommit"],
        "exportCount": int(ledger["exportCount"]) + 1,
        "exportedSubmissionIds": [*exported_ids, submission_id],
        "cumulativeTouchedCarIds": committed_touched,
        "cumulativeSafetyTouchedCarIds": committed_safety,
        "cumulativeClearedByField": committed_cleared,
        "pendingReservations": committed_pending,
        "updatedAt": now,
    }
    committed_ledger = {**committed_body, "seal": _seal_ledger(committed_body, hmac_secret)}
    return reserved_ledger, committed_ledger


def generate_opaque_bundle_name() -> str:
    """P3: Generate an opaque export directory name containing NO internal submission_id."""
    ts = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    return f"candidate-pkg-{ts}-{secrets.token_hex(6)}"


def _bundle_manifest(bundle_dir: Path) -> list[list[Any]]:
    """Read each file once in deterministic order, rejecting links and reparse points."""
    check_no_links_in_path(bundle_dir, allow_missing_leaf=False)
    st_root = bundle_dir.lstat()
    if not stat.S_ISDIR(st_root.st_mode):
        raise WorkbenchError(409, "EXPORT_RECOVERY_CONFLICT", f"Bundle path is not a directory: {bundle_dir.name}")
    entries: list[list[Any]] = []
    for fp in sorted(bundle_dir.rglob("*"), key=lambda p: p.relative_to(bundle_dir).as_posix()):
        check_no_links_in_path(fp, allow_missing_leaf=False)
        st = fp.lstat()
        if stat.S_ISDIR(st.st_mode):
            continue
        if not stat.S_ISREG(st.st_mode):
            raise WorkbenchError(409, "EXPORT_RECOVERY_CONFLICT", f"Non-regular file inside export bundle: {fp.name}")
        raw = fp.read_bytes()
        rel = fp.relative_to(bundle_dir).as_posix()
        entries.append([rel, len(raw), hashlib.sha256(raw).hexdigest()])
    return entries


def compute_bundle_dir_manifest_sha256(bundle_dir: Path) -> str:
    return hashlib.sha256(canonical_json_bytes(_bundle_manifest(bundle_dir))).hexdigest()


def verify_bundle_dir_integrity(bundle_dir: Path, expected_manifest_sha256: str) -> dict[str, tuple[int, str]]:
    """Return verified file sizes and digests for comparison with the reviewed submission."""
    try:
        entries = _bundle_manifest(bundle_dir)
        actual = hashlib.sha256(canonical_json_bytes(entries)).hexdigest()
    except (OSError, ValueError, RecursionError):
        raise WorkbenchError(409, "EXPORT_RECOVERY_CONFLICT", "Unable to verify export files") from None
    if (not isinstance(expected_manifest_sha256, str) or not re.fullmatch(r"[a-f0-9]{64}", expected_manifest_sha256)
            or not hmac.compare_digest(actual, expected_manifest_sha256)):
        raise WorkbenchError(
            409,
            "EXPORT_RECOVERY_CONFLICT",
            f"Export bundle integrity manifest mismatch for '{bundle_dir.name}'",
        )
    return {path: (size, digest) for path, size, digest in entries}


def cleanup_empty_export_staging_root(export_root: Path) -> None:
    """Remove internal export_dir/.staging directory if empty so export_dir contains only published bundles."""
    staging_parent = export_root / ".staging"
    try:
        if staging_parent.exists() and not staging_parent.is_symlink():
            staging_parent.rmdir()
    except OSError:
        pass


def stage_sanitized_export_bundle(
    *,
    config: WorkbenchConfig,
    rules_engine: TrustedRulesEngine,
    opaque_bundle_name: str,
    job_id: str,
    base_commit: str,
    candidate_raw_bytes: bytes,
    candidate_raw_sha256: str,
    candidate_json_sha256: str,
    candidate_updated_at: str,
    staged_images: dict[str, bytes],
    affected_cars: list[str],
    changes: list[dict[str, Any]],
    reviewed_at: str,
    synthetic_demo_only: bool,
    identity_verification: dict[str, Any] | None = None,
) -> tuple[Path, Path, dict[str, Any], str]:
    """P1-R2-01: Build sanitized candidate bundle inside same-filesystem hidden staging area
    `export_dir/.staging/<tmp>` (checked against symlinks/junctions), verify manifest SHA-256,
    and return (private_tmp_dir, final_bundle_dir, summary, expected_manifest_sha256)."""
    export_root = validate_outside_repo_no_links(config.export_dir, config.repo_root, label="export_dir")
    export_root.mkdir(parents=True, exist_ok=True)
    check_no_links_in_path(export_root, allow_missing_leaf=False)

    final_bundle_raw = export_root / opaque_bundle_name
    check_no_links_in_path(final_bundle_raw, allow_missing_leaf=True)
    final_bundle_dir = final_bundle_raw.resolve()
    if not final_bundle_dir.is_relative_to(export_root):
        raise WorkbenchError(400, "UNSAFE_PATH", "Export bundle path escapes export_dir")
    if final_bundle_raw.exists() or final_bundle_raw.is_symlink():
        raise WorkbenchError(409, "EXPORT_EXISTS", f"Refusing to overwrite existing export bundle: {opaque_bundle_name}")

    if hashlib.sha256(candidate_raw_bytes).hexdigest() != candidate_raw_sha256:
        raise WorkbenchError(409, "STALE_CONFLICT", "Frozen candidate bytes failed final integrity check")

    staging_parent_raw = export_root / ".staging"
    check_no_links_in_path(staging_parent_raw, allow_missing_leaf=True)
    staging_parent_raw.mkdir(parents=False, exist_ok=True)
    check_no_links_in_path(staging_parent_raw, allow_missing_leaf=False)

    private_tmp_dir = export_staging_path(export_root, job_id)
    private_tmp_dir.mkdir(parents=False, exist_ok=False)
    try:
        cars_out = private_tmp_dir / "src" / "data" / "cars.json"
        cars_out.parent.mkdir(parents=True, exist_ok=True)
        cars_out.write_bytes(candidate_raw_bytes)

        added_images_summary: list[dict[str, Any]] = []
        for rel_path, img_bytes in sorted(staged_images.items()):
            rules_engine._guard.check_path(rel_path)
            if not rel_path.startswith("public/images/evidence/") or not rel_path.endswith(".webp"):
                raise WorkbenchError(400, "INVALID_PATH", f"Disallowed export image path: {rel_path}")
            target_raw = private_tmp_dir / rel_path
            check_no_links_in_path(target_raw, allow_missing_leaf=True)
            target = target_raw.resolve()
            if not target.is_relative_to(private_tmp_dir.resolve()):
                raise WorkbenchError(400, "INVALID_PATH", f"Image path escapes staging bundle dir: {rel_path}")
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_bytes(img_bytes)
            added_images_summary.append({
                "path": rel_path,
                "mode": "100644",
                "sha256": hashlib.sha256(img_bytes).hexdigest(),
                "size": len(img_bytes),
            })

        code_counts: dict[str, int] = {}
        for row in changes:
            c = str(row["code"])
            code_counts[c] = code_counts.get(c, 0) + 1

        # P1-R2-04 & P1-01: Never claim realIdentityTwoPersonVerified=True for demo_local OR local_token accounts!
        if synthetic_demo_only:
            id_meta = classify_review_identity("demo_local")
        elif identity_verification is not None:
            id_meta = {
                "identityVerificationMode": str(identity_verification["identityVerificationMode"]),
                "realIdentityTwoPersonVerified": bool(identity_verification["realIdentityTwoPersonVerified"]),
                "demoAccountSeparationVerified": bool(identity_verification["demoAccountSeparationVerified"]),
            }
        else:
            id_meta = classify_review_identity("external")

        human_review: dict[str, Any] = {
            **id_meta,
            "riskClass": "low_risk_ready",
            "reviewedAt": reviewed_at,
        }

        # Strictly sanitized manual PR summary — ZERO submission_id, event_id, asset_id, staging_key, or private indexes.
        summary: dict[str, Any] = {
            "schemaVersion": 2,
            "exportMode": "synthetic-demo-only-do-not-merge" if synthetic_demo_only else "manual-pr-candidate-only",
            "syntheticDemoOnly": bool(synthetic_demo_only),
            "exportedAt": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
            "baseCommit": base_commit,
            "candidateRawCatalogSha256": candidate_raw_sha256,
            "candidateCanonicalCatalogSha256": candidate_json_sha256,
            "updatedAt": candidate_updated_at,
            "targetCarIds": sorted(affected_cars),
            "addedImages": added_images_summary,
            "diffSummary": {
                "totalChanges": len(changes),
                "blockingCount": sum(1 for r in changes if r.get("block")),
                "changeCodes": dict(sorted(code_counts.items())),
                "affectedCars": sorted(affected_cars),
            },
            "humanReview": human_review,
            "gateChecks": {
                "catalogGuard": "PASS",
                "validateCars": "PASS",
            },
        }
        if synthetic_demo_only:
            summary["syntheticDemoWarning"] = (
                "SYNTHETIC_DEMO_ONLY: Generated with local demo accounts against an isolated synthetic workspace. "
                "Real-person identity verification was NOT performed. DO NOT merge into the formal catalog."
            )
            notice_text = (
                "SYNTHETIC DEMO ONLY - DO NOT MERGE INTO PRODUCTION CATALOG\n"
                "This package was generated in loopback synthetic demo mode.\n"
                "realIdentityTwoPersonVerified = false\n"
                "demoAccountSeparationVerified = true\n"
            )
            (private_tmp_dir / "SYNTHETIC_DEMO_ONLY_NOTICE.txt").write_text(notice_text, encoding="utf-8")

        summary_bytes = (json.dumps(summary, ensure_ascii=False, indent=2) + "\n").encode("utf-8")
        (private_tmp_dir / "MANUAL_PR_SUMMARY.json").write_bytes(summary_bytes)

        expected_manifest_sha256 = compute_bundle_dir_manifest_sha256(private_tmp_dir)
    except BaseException:
        shutil.rmtree(private_tmp_dir, ignore_errors=True)
        cleanup_empty_export_staging_root(export_root)
        raise

    return private_tmp_dir, final_bundle_dir, summary, expected_manifest_sha256


def publish_staged_bundle_exclusively(
    private_tmp_dir: Path,
    final_bundle_dir: Path,
    expected_manifest_sha256: str,
) -> None:
    """P1-R2-01: Atomically publish verified same-filesystem staged bundle into export_dir
    via os.rename ONLY (zero copytree partial-bundle fallback, never overwriting existing dir)."""
    check_no_links_in_path(final_bundle_dir.parent, allow_missing_leaf=False)
    check_no_links_in_path(final_bundle_dir, allow_missing_leaf=True)
    if final_bundle_dir.exists() or final_bundle_dir.is_symlink():
        raise WorkbenchError(409, "EXPORT_EXISTS", f"Export target already exists: {final_bundle_dir.name}")
    verify_bundle_dir_integrity(private_tmp_dir, expected_manifest_sha256)
    try:
        os.rename(private_tmp_dir, final_bundle_dir)
    except OSError as exc:
        raise WorkbenchError(
            500,
            "EXPORT_PUBLISH_FAILED",
            f"Atomic rename failed publishing export bundle '{final_bundle_dir.name}': {exc}",
        ) from exc
    verify_bundle_dir_integrity(final_bundle_dir, expected_manifest_sha256)
    cleanup_empty_export_staging_root(final_bundle_dir.parent)


def persist_ledger_and_mirror(
    ledger_path: Path,
    conn: sqlite3.Connection,
    ledger_data: dict[str, Any],
) -> None:
    _write_ledger_atomic(ledger_path, ledger_data)
    conn.execute(
        """
        INSERT OR REPLACE INTO release_ledger_mirror (base_commit, export_count, ledger_seal, updated_at)
        VALUES (?, ?, ?, ?)
        """,
        (
            ledger_data["baseCommit"],
            int(ledger_data["exportCount"]),
            ledger_data["seal"],
            ledger_data["updatedAt"],
        ),
    )
