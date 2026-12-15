"""Zero-trust Stage 08 AI candidate bundle validation, isolated persistence, and disposition state machine.

Strictly offline, zero third-party dependencies, zero model API keys.
Reuses scripts/ai_extract_pipeline.py::validate_stage08_bundle as the single
authoritative validator so untrusted external bundles are never trusted blindly.
"""
from __future__ import annotations

import hashlib
import importlib.util
import json
from pathlib import Path
import secrets
import sqlite3
import threading
from types import ModuleType
from typing import Any

from .audit import canonical_json_bytes
from .errors import WorkbenchError

MAX_BUNDLE_BYTES = 1024 * 1024  # 1 MiB
MAX_BUNDLE_ITEMS = 200
MAX_DISPOSITION_NOTE_CHARS = 120

VALID_DISPOSITIONS = ("pending_review", "adopted_to_form", "ignored", "manual_filled")
ACTIONABLE_DISPOSITIONS = frozenset({"adopted_to_form", "ignored", "manual_filled"})

ADOPTABLE_COUNT_FIELDS = frozenset({
    "hardware.airbags.baseCount",
    "hardware.airbags.testedCount",
})
ADOPTABLE_AVAILABILITY_FIELDS = frozenset({
    "hardware.airbags.curtainStandard",
    "hardware.airbags.knee",
    "hardware.airbags.center",
    "hardware.airbags.rearSide",
    "hardware.activeSafety.aebStandard",
    "hardware.activeSafety.l2Standard",
})
ADOPTABLE_SHAPE_FIELDS = frozenset({
    "hardware.airbags.curtainType",
})

_PIPELINE_LOCK = threading.Lock()
_PIPELINE_MOD: ModuleType | None = None


def _load_stage08_pipeline() -> ModuleType:
    """Safely load scripts/ai_extract_pipeline.py without relying on PYTHONPATH.

    Works under `python -I -B -X utf8` and isolated virtualenvs, and resolves
    relative to the codebase root where workbench_server lives.
    """
    global _PIPELINE_MOD
    if _PIPELINE_MOD is not None:
        return _PIPELINE_MOD
    with _PIPELINE_LOCK:
        if _PIPELINE_MOD is not None:
            return _PIPELINE_MOD
        pipeline_path = Path(__file__).resolve().parents[1] / "scripts" / "ai_extract_pipeline.py"
        if not pipeline_path.is_file():
            raise WorkbenchError(
                500,
                "PIPELINE_UNAVAILABLE",
                "Stage 08 candidate validation module is unavailable",
            )
        spec = importlib.util.spec_from_file_location("_safecar_stage08_pipeline", str(pipeline_path))
        if spec is None or spec.loader is None:
            raise WorkbenchError(
                500,
                "PIPELINE_UNAVAILABLE",
                "Failed to load Stage 08 candidate validation module",
            )
        module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)
        _PIPELINE_MOD = module
        return module


def _classify_validation_error(exc: Exception) -> tuple[int, str, str, str]:
    """Map validation exceptions to fixed sanitized HTTP errors (never echoing raw secrets/paths)."""
    if isinstance(exc, (UnicodeDecodeError, json.JSONDecodeError)):
        return 400, "INVALID_CANDIDATE", "MALFORMED_JSON", "Malformed UTF-8 JSON in AI candidate bundle"
    msg = str(exc)
    if "bundle exceeds size limit" in msg:
        return 413, "PAYLOAD_TOO_LARGE", "BUNDLE_TOO_LARGE", "AI candidate bundle exceeds 1 MiB limit"
    if "duplicate JSON key" in msg:
        return 400, "INVALID_CANDIDATE", "DUPLICATE_JSON_KEY", "AI candidate bundle contains duplicate JSON keys"
    if "non-finite JSON number" in msg or "non-JSON or non-finite" in msg:
        return 400, "INVALID_CANDIDATE", "NON_FINITE_NUMBER", "AI candidate bundle contains non-finite numbers"
    if "targetCarId mismatch" in msg:
        return (
            400,
            "INVALID_CANDIDATE",
            "CROSS_CAR_CANDIDATE",
            "AI candidate bundle targetCarId does not match submission targetCarId",
        )
    if "review must be pending only" in msg or ".review" in msg:
        return (
            400,
            "INVALID_CANDIDATE",
            "NON_PENDING_REVIEW",
            "AI candidate items must strictly have review.status='pending' without checkedAt",
        )
    if (
        "downgraded or non-ready item must be unknown" in msg
        or "downgraded or non-ready item must not carry reportFacts" in msg
    ):
        return (
            400,
            "INVALID_CANDIDATE",
            "UNDOWNGRADED_RULE_FLAGS",
            "AI candidate items with ruleFlags or non-ready status must downgrade effectiveResult to unknown",
        )
    if "private text" in msg or "unsafe or vague public text" in msg:
        return (
            400,
            "INVALID_CANDIDATE",
            "PRIVATE_OR_UNSAFE_TEXT",
            "AI candidate bundle rejected by safe_text privacy/path/credential filter",
        )
    if "invalid items count" in msg:
        return (
            400,
            "INVALID_CANDIDATE",
            "INVALID_ITEMS_COUNT",
            f"AI candidate bundle must contain between 1 and {MAX_BUNDLE_ITEMS} items",
        )
    return (
        400,
        "INVALID_CANDIDATE",
        "SCHEMA_VALIDATION_FAILED",
        "AI candidate bundle failed strict Stage 08 schema validation",
    )


def validate_and_parse_bundle(
    raw_bytes: bytes | str,
    *,
    expected_car_id: str,
    max_items: int = MAX_BUNDLE_ITEMS,
) -> tuple[dict[str, Any], str]:
    """Independently verify raw Stage08CandidateBundleV1 bytes and return (validated_bundle, canonical_sha256)."""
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

    pipeline = _load_stage08_pipeline()
    try:
        validated = pipeline.validate_stage08_bundle(
            payload_bytes,
            expected_car_id=expected_car_id,
            max_items=max_items,
        )
    except (ValueError, TypeError, KeyError, RecursionError) as exc:
        status, code, reason_code, message = _classify_validation_error(exc)
        raise WorkbenchError(status, code, message, {"reasonCode": reason_code}) from None

    bundle_sha256 = hashlib.sha256(canonical_json_bytes(validated)).hexdigest()
    return validated, bundle_sha256


def validate_disposition_input(disposition: Any, note: Any = "") -> tuple[str, str]:
    """Validate manual disposition target state and optional sanitized short note."""
    if not isinstance(disposition, str) or disposition not in ACTIONABLE_DISPOSITIONS:
        raise WorkbenchError(
            400,
            "VALIDATION_ERROR",
            "disposition must be one of 'adopted_to_form', 'ignored', or 'manual_filled'",
        )
    if note is None:
        note_clean = ""
    elif isinstance(note, str):
        note_clean = note.strip()
    else:
        raise WorkbenchError(400, "VALIDATION_ERROR", "note must be a string")

    if note_clean:
        if len(note_clean) > MAX_DISPOSITION_NOTE_CHARS:
            raise WorkbenchError(
                400,
                "VALIDATION_ERROR",
                f"Disposition note must not exceed {MAX_DISPOSITION_NOTE_CHARS} characters",
            )
        pipeline = _load_stage08_pipeline()
        try:
            pipeline.safe_text(note_clean, MAX_DISPOSITION_NOTE_CHARS)
        except ValueError:
            raise WorkbenchError(
                400,
                "INVALID_DISPOSITION_NOTE",
                "Disposition note rejected by safe_text privacy/path/credential filter",
                {"reasonCode": "PRIVATE_OR_UNSAFE_TEXT"},
            ) from None

    return disposition, note_clean


def is_item_adoptable_to_form(item_payload: dict[str, Any]) -> bool:
    """Strict server-side mirror of frontend form adoption eligibility."""
    if item_payload.get("status") != "ready":
        return False
    rule_flags = item_payload.get("ruleFlags")
    if not isinstance(rule_flags, list) or len(rule_flags) > 0:
        return False
    eff = item_payload.get("effectiveResult")
    if not isinstance(eff, dict) or eff.get("value") == "unknown":
        return False
    target = item_payload.get("target")
    if not isinstance(target, dict):
        return False
    field_key = target.get("fieldKey")
    if not isinstance(field_key, str):
        return False

    if field_key in ADOPTABLE_COUNT_FIELDS:
        count = eff.get("count")
        return eff.get("kind") == "count" and eff.get("value") == "known" and type(count) is int and count >= 0
    if field_key in ADOPTABLE_AVAILABILITY_FIELDS:
        return eff.get("kind") == "availability" and eff.get("value") in ("standard", "absent")
    if field_key in ADOPTABLE_SHAPE_FIELDS:
        return eff.get("kind") == "shape" and eff.get("value") in ("full", "short")
    return False


def serialize_item_row(row: sqlite3.Row) -> dict[str, Any]:
    """Serialize a persisted ai_candidate_items row into a clean read-only API dict."""
    payload = json.loads(str(row["payload_json"]))
    return {
        "itemPk": str(row["item_pk"]),
        "batchId": str(row["batch_id"]),
        "itemId": str(row["item_id"]),
        "questionId": str(row["question_id"]),
        "targetFieldKey": str(row["target_field_key"]),
        "extractability": str(row["extractability"]),
        "status": str(row["status"]),
        "target": payload["target"],
        "appliesTo": payload["appliesTo"],
        "effectiveResult": payload["effectiveResult"],
        "rawResult": payload["rawResult"],
        "locator": payload["locator"],
        "reportFacts": payload["reportFacts"],
        "ruleFlags": payload["ruleFlags"],
        "conflictReasons": payload["conflictReasons"],
        "review": payload["review"],
        "fallbackMessage": payload["fallbackMessage"],
        "disposition": str(row["disposition"]),
        "dispositionNote": str(row["disposition_note"]),
        "disposedBy": row["disposed_by"],
        "disposedAt": row["disposed_at"],
        "adoptableToForm": is_item_adoptable_to_form(payload),
    }


def serialize_batch_row(
    batch_row: sqlite3.Row,
    item_rows: list[sqlite3.Row],
    *,
    active_base_commit: str,
) -> dict[str, Any]:
    bundle_base = str(batch_row["base_commit"])
    return {
        "batchId": str(batch_row["batch_id"]),
        "submissionId": str(batch_row["submission_id"]),
        "carId": str(batch_row["car_id"]),
        "importedBy": str(batch_row["imported_by"]),
        "baseCommit": bundle_base,
        "importedActiveBaseCommit": str(batch_row["active_base_commit"]),
        "activeBaseCommit": active_base_commit,
        "baseCommitMismatch": bundle_base != active_base_commit,
        "modelName": str(batch_row["model_name"]),
        "promptVersion": str(batch_row["prompt_version"]),
        "adapterMode": str(batch_row["adapter_mode"]),
        "generatedAt": str(batch_row["generated_at"]),
        "bundleSha256": str(batch_row["bundle_sha256"]),
        "itemCount": int(batch_row["item_count"]),
        "createdAt": str(batch_row["created_at"]),
        "items": [serialize_item_row(r) for r in item_rows],
    }


def insert_candidate_batch_in_tx(
    conn: sqlite3.Connection,
    *,
    submission_id: str,
    car_id: str,
    imported_by: str,
    active_base_commit: str,
    validated_bundle: dict[str, Any],
    bundle_sha256: str,
    created_at: str,
) -> dict[str, Any]:
    """Persist validated Stage 08 batch and items in isolated read-only tables inside an active write_tx."""
    batch_id = f"aib_{secrets.token_hex(10)}"
    items = validated_bundle["items"]
    conn.execute(
        """
        INSERT INTO ai_candidate_batches (
            batch_id, submission_id, car_id, imported_by, base_commit, active_base_commit,
            model_name, prompt_version, adapter_mode, generated_at, bundle_sha256,
            item_count, created_at
        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        """,
        (
            batch_id,
            submission_id,
            car_id,
            imported_by,
            str(validated_bundle["baseCommit"]),
            active_base_commit,
            str(validated_bundle["modelName"]),
            str(validated_bundle["promptVersion"]),
            str(validated_bundle["adapterMode"]),
            str(validated_bundle["generatedAt"]),
            bundle_sha256,
            len(items),
            created_at,
        ),
    )
    for idx, item in enumerate(items):
        item_pk = f"aii_{secrets.token_hex(10)}"
        conn.execute(
            """
            INSERT INTO ai_candidate_items (
                item_pk, batch_id, submission_id, item_index, item_id, question_id,
                target_field_key, extractability, status, payload_json,
                disposition, disposition_note, disposed_by, disposed_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 'pending_review', '', NULL, NULL)
            """,
            (
                item_pk,
                batch_id,
                submission_id,
                idx,
                str(item["itemId"]),
                str(item["questionId"]),
                str(item["target"]["fieldKey"]),
                str(item["extractability"]),
                str(item["status"]),
                json.dumps(item, ensure_ascii=False, allow_nan=False),
            ),
        )

    batch_row = conn.execute(
        "SELECT * FROM ai_candidate_batches WHERE batch_id = ?",
        (batch_id,),
    ).fetchone()
    assert batch_row is not None
    item_rows = conn.execute(
        "SELECT * FROM ai_candidate_items WHERE batch_id = ? ORDER BY item_index ASC",
        (batch_id,),
    ).fetchall()
    return serialize_batch_row(batch_row, item_rows, active_base_commit=active_base_commit)


def list_candidate_batches(
    conn: sqlite3.Connection,
    *,
    submission_id: str,
    active_base_commit: str,
) -> list[dict[str, Any]]:
    batch_rows = conn.execute(
        """
        SELECT * FROM ai_candidate_batches
        WHERE submission_id = ?
        ORDER BY created_at DESC, batch_id DESC
        """,
        (submission_id,),
    ).fetchall()
    result: list[dict[str, Any]] = []
    for b_row in batch_rows:
        item_rows = conn.execute(
            """
            SELECT * FROM ai_candidate_items
            WHERE batch_id = ?
            ORDER BY item_index ASC
            """,
            (str(b_row["batch_id"]),),
        ).fetchall()
        result.append(serialize_batch_row(b_row, item_rows, active_base_commit=active_base_commit))
    return result
