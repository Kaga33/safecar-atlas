"""Stage 08 PR-2 E2E, security, isolation, audit-chain, and zero-leak export tests for AI candidate import."""
from __future__ import annotations

import copy
import json
from pathlib import Path
import sqlite3
import subprocess
import sys
import tempfile
import threading
import unittest
from unittest.mock import patch
from urllib.error import HTTPError
from urllib.request import Request

REPO_ROOT = Path(__file__).resolve().parents[2]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from workbench_server.ai_candidates import MAX_BUNDLE_BYTES
from workbench_server.audit import verify_audit_chain
from workbench_server.config import WorkbenchConfig
from workbench_server.http_server import create_workbench_server
from workbench_server.service import WorkbenchService
from workbench_server.tests.fixtures import create_synthetic_repo
from workbench_server.tests.test_workbench_e2e import HttpTestClient, ORIGIN


def _make_ready_count_item(
    *,
    item_id: str = "cand_001",
    question_id: str = "q_base_airbags",
    count: int = 7,
    excerpt: str = "最低配车型标配 7 个安全气囊 / 含前排侧气囊",
) -> dict:
    return {
        "itemId": item_id,
        "questionId": question_id,
        "extractability": "text_ok",
        "status": "ready",
        "target": {"fieldKey": "hardware.airbags.baseCount"},
        "appliesTo": {"versionId": "v-2026-cn", "scope": {"kind": "entry", "trimIds": ["t-base"]}},
        "effectiveResult": {"kind": "count", "value": "known", "count": count},
        "rawResult": {"kind": "count", "value": "known", "count": count},
        "locator": {"page": 4, "section": "安全配置 / 气囊参数", "excerpt": excerpt},
        "reportFacts": None,
        "ruleFlags": [],
        "conflictReasons": [],
        "review": {"status": "pending"},
        "fallbackMessage": None,
    }


def _make_ready_availability_item(
    *,
    item_id: str = "cand_002",
    question_id: str = "q_curtain_std",
    field_key: str = "hardware.airbags.curtainStandard",
    value: str = "standard",
    mode: str | None = None,
    excerpt: str = "前排 / 后排贯穿式头部气帘全系标配",
) -> dict:
    if value == "partial":
        res = {"kind": "availability", "value": "partial", "mode": mode or "high_trim"}
        scope = {"kind": "mid_high", "trimIds": ["t-top"]}
    elif value == "absent":
        res = {"kind": "availability", "value": "absent"}
        scope = {"kind": "all"}
    else:
        res = {"kind": "availability", "value": "standard"}
        scope = {"kind": "all"}
    return {
        "itemId": item_id,
        "questionId": question_id,
        "extractability": "text_ok",
        "status": "ready",
        "target": {"fieldKey": field_key},
        "appliesTo": {"versionId": "v-2026-cn", "scope": scope},
        "effectiveResult": res,
        "rawResult": copy.deepcopy(res),
        "locator": {"page": 5, "section": "气囊配置表", "excerpt": excerpt},
        "reportFacts": None,
        "ruleFlags": [],
        "conflictReasons": [],
        "review": {"status": "pending"},
        "fallbackMessage": None,
    }


def _make_ready_shape_item(
    *,
    item_id: str = "cand_003",
    question_id: str = "q_curtain_type",
    shape: str = "full",
) -> dict:
    return {
        "itemId": item_id,
        "questionId": question_id,
        "extractability": "text_ok",
        "status": "ready",
        "target": {"fieldKey": "hardware.airbags.curtainType"},
        "appliesTo": {"versionId": "v-2026-cn", "scope": {"kind": "all"}},
        "effectiveResult": {"kind": "shape", "value": shape},
        "rawResult": {"kind": "shape", "value": shape},
        "locator": {"page": 5, "section": "气囊配置表", "excerpt": "前后排一体贯穿式侧气帘"},
        "reportFacts": None,
        "ruleFlags": [],
        "conflictReasons": [],
        "review": {"status": "pending"},
        "fallbackMessage": None,
    }


def _make_ready_report_item(
    *,
    item_id: str = "cand_004",
    question_id: str = "q_crash_report",
) -> dict:
    return {
        "itemId": item_id,
        "questionId": question_id,
        "extractability": "text_ok",
        "status": "ready",
        "target": {"fieldKey": "crashTests", "reportKey": "Euro-NCAP:54321"},
        "appliesTo": None,
        "effectiveResult": {"kind": "report", "value": "confirmed"},
        "rawResult": {"kind": "report", "value": "confirmed"},
        "locator": {"page": 1, "section": "Rating Overview", "excerpt": "UNIQUE_EXCERPT_MARKER_EU_2026"},
        "reportFacts": {
            "testMarket": "EU",
            "testYear": 2026,
            "sampleModelYear": 2026,
            "sampleTrim": "Synth SUV 2WD Pro",
            "protocolVersion": "Euro NCAP 2026",
            "dimensions": ["碰撞防护", "撞后救援", "碰撞预防", "安全驾驶"],
        },
        "ruleFlags": [],
        "conflictReasons": [],
        "review": {"status": "pending"},
        "fallbackMessage": None,
    }


def _make_downgraded_item(
    *,
    item_id: str = "cand_005",
    question_id: str = "q_downgraded_aeb",
) -> dict:
    return {
        "itemId": item_id,
        "questionId": question_id,
        "extractability": "text_ok",
        "status": "ready",
        "target": {"fieldKey": "hardware.activeSafety.aebStandard"},
        "appliesTo": None,
        "effectiveResult": {"kind": "availability", "value": "unknown"},
        "rawResult": {"kind": "availability", "value": "standard"},
        "locator": {"page": 8, "section": "主动安全", "excerpt": "如配备自动紧急制动系统"},
        "reportFacts": None,
        "ruleFlags": ["CONDITIONAL"],
        "conflictReasons": ["CONDITIONAL"],
        "review": {"status": "pending"},
        "fallbackMessage": "已触发规则降级，请对照原件第8页人工核对",
    }


def _make_visual_item(
    *,
    item_id: str = "cand_006",
    question_id: str = "q_visual_table",
    mode: str = "visual_icon_table",
) -> dict:
    return {
        "itemId": item_id,
        "questionId": question_id,
        "extractability": mode,
        "status": "manual_visual_required",
        "target": {"fieldKey": "hardware.airbags.knee"},
        "appliesTo": None,
        "effectiveResult": {"kind": "availability", "value": "unknown"},
        "rawResult": None,
        "locator": None,
        "reportFacts": None,
        "ruleFlags": [],
        "conflictReasons": [mode.upper()],
        "review": {"status": "pending"},
        "fallbackMessage": "本页为图标或色点装备表且缺少可解析符号映射，已跳过纯文本提取，请打开原件第12页人工核填",
    }


def _make_bundle(
    *,
    base_commit: str,
    car_id: str = "synth-unverified-suv-2026",
    items: list[dict] | None = None,
    model_name: str = "dsh-deepseek-marker",
    prompt_version: str = "stage08-v1",
    adapter_mode: str = "replay",
) -> dict:
    return {
        "schemaVersion": 1,
        "bundleKind": "stage08-ai-candidates",
        "baseCommit": base_commit,
        "targetCarId": car_id,
        "generatedAt": "2026-12-15T02:00:00Z",
        "modelName": model_name,
        "promptVersion": prompt_version,
        "adapterMode": adapter_mode,
        "items": items if items is not None else [
            _make_ready_count_item(),
            _make_ready_availability_item(),
            _make_ready_shape_item(),
            _make_ready_report_item(),
            _make_downgraded_item(),
            _make_visual_item(),
        ],
    }


def _send_raw_request(
    client: HttpTestClient,
    method: str,
    path: str,
    raw_bytes: bytes,
    *,
    origin: str | None = ORIGIN,
    csrf: str | None = None,
    use_csrf: bool = True,
    idempotency_key: str | None = None,
    include_cookie: bool = True,
) -> tuple[int, dict, bytes]:
    headers: dict[str, str] = {"Content-Type": "application/json"}
    if origin is not None:
        headers["Origin"] = origin
    if include_cookie and client.session_cookie:
        headers["Cookie"] = f"{client.cookie_name}={client.session_cookie}"
    if method in ("POST", "PUT", "DELETE"):
        if csrf is not None:
            headers["X-CSRF-Token"] = csrf
        elif use_csrf and client.csrf_token:
            headers["X-CSRF-Token"] = client.csrf_token
    if idempotency_key is not None:
        headers["Idempotency-Key"] = idempotency_key
    req = Request(f"{client.base_url}{path}", data=raw_bytes, headers=headers, method=method)
    try:
        with client.opener.open(req, timeout=30) as resp:
            status = resp.status
            body = resp.read()
    except HTTPError as err:
        with err:
            status = err.code
            body = err.read()
    parsed = json.loads(body.decode("utf-8")) if body else {}
    return status, parsed, body


class Stage08AiCandidatesE2ETests(unittest.TestCase):
    """20 offline E2E & security tests covering Stage 08 PR-2 backend."""

    def setUp(self) -> None:
        self.tmp = Path(tempfile.mkdtemp(prefix="safecar-wb-ai-test-"))
        self.repo_root, self.base_commit = create_synthetic_repo(self.tmp)
        self.runtime_dir = self.tmp / "runtime"
        self.config = WorkbenchConfig(
            repo_root=self.repo_root,
            runtime_dir=self.runtime_dir,
            base_commit=self.base_commit,
            default_enabled=True,
            synthetic_demo_mode=True,
        )
        self.service = WorkbenchService(self.config)
        self.server = create_workbench_server(self.service, host="127.0.0.1", port=0)
        self.port = int(self.server.server_address[1])
        self.thread = threading.Thread(target=self.server.serve_forever, daemon=True)
        self.thread.start()
        self.base_url = f"http://127.0.0.1:{self.port}"

    def tearDown(self) -> None:
        self.server.shutdown()
        self.server.server_close()
        self.service.close()
        self.thread.join(timeout=5)
        import shutil

        shutil.rmtree(self.tmp, ignore_errors=True)

    def _client(self, user_id: str | None = None) -> HttpTestClient:
        c = HttpTestClient(self.base_url)
        if user_id is not None:
            c.login(user_id)
        return c

    def _get_car(self, client: HttpTestClient, car_id: str = "synth-unverified-suv-2026") -> dict:
        status, cat, _ = client.json("GET", "/api/workbench/catalog")
        self.assertEqual(status, 200)
        for car in cat["cars"]:
            if car["id"] == car_id:
                return copy.deepcopy(car)
        self.fail(f"Car {car_id} not found")

    def _create_draft(
        self,
        client: HttpTestClient,
        *,
        car_id: str = "synth-unverified-suv-2026",
        title: str = "AI 辅助核对草稿",
        idem: str = "create-ai-draft-1",
    ) -> dict:
        car = self._get_car(client, car_id)
        status, sub, _ = client.json(
            "POST",
            "/api/workbench/submissions",
            json_body={
                "kind": "edit_car",
                "targetCarId": car_id,
                "title": title,
                "summaryNote": "人工核对说明",
                "carPayload": car,
            },
            idempotency_key=idem,
        )
        self.assertEqual(status, 201, sub)
        return sub

    def _import_bundle(
        self,
        client: HttpTestClient,
        sub_id: str,
        bundle: dict,
        *,
        idem: str = "ai-import-1",
    ) -> tuple[int, dict, bytes]:
        raw = json.dumps(bundle, ensure_ascii=False).encode("utf-8")
        return _send_raw_request(
            client,
            "POST",
            f"/api/workbench/submissions/{sub_id}/ai-candidates",
            raw,
            idempotency_key=idem,
        )

    # 1. Happy path import + read-back + draft isolation + mid-text spaced slash
    def test_01_import_valid_bundle_and_read_back_without_mutating_draft(self) -> None:
        contrib = self._client("contrib_a")
        sub = self._create_draft(contrib)
        sub_id = sub["id"]
        original_payload = copy.deepcopy(sub["carPayload"])

        bundle = _make_bundle(base_commit=self.base_commit)
        status, imported, _ = self._import_bundle(contrib, sub_id, bundle)
        self.assertEqual(status, 201, imported)
        self.assertEqual(imported["submissionId"], sub_id)
        self.assertEqual(imported["targetCarId"], "synth-unverified-suv-2026")
        self.assertFalse(imported["baseCommitMismatch"])
        batch = imported["batch"]
        self.assertEqual(batch["itemCount"], 6)
        self.assertEqual(len(batch["items"]), 6)

        adoptable_by_id = {it["itemId"]: it["adoptableToForm"] for it in batch["items"]}
        self.assertTrue(adoptable_by_id["cand_001"])   # baseCount known
        self.assertTrue(adoptable_by_id["cand_002"])   # curtainStandard standard
        self.assertTrue(adoptable_by_id["cand_003"])   # curtainType full
        self.assertFalse(adoptable_by_id["cand_004"])  # crashTests read-only
        self.assertFalse(adoptable_by_id["cand_005"])  # ruleFlags downgraded
        self.assertFalse(adoptable_by_id["cand_006"])  # visual_icon_table

        # Read back via GET
        g_status, listed, _ = contrib.json("GET", f"/api/workbench/submissions/{sub_id}/ai-candidates")
        self.assertEqual(g_status, 200)
        self.assertFalse(listed["baseCommitMismatch"])
        self.assertEqual(len(listed["batches"]), 1)
        self.assertEqual(listed["batches"][0]["batchId"], batch["batchId"])

        # Submission payload & version must be 100% untouched
        s_status, refreshed, _ = contrib.json("GET", f"/api/workbench/submissions/{sub_id}")
        self.assertEqual(s_status, 200)
        self.assertEqual(refreshed["version"], sub["version"])
        self.assertEqual(refreshed["carPayload"], original_payload)

    # 2. Idempotency replay & conflict
    def test_02_import_idempotency_replay_and_conflict(self) -> None:
        contrib = self._client("contrib_a")
        sub = self._create_draft(contrib)
        sub_id = sub["id"]
        bundle = _make_bundle(base_commit=self.base_commit, items=[_make_ready_count_item()])

        # Missing Idempotency-Key rejected
        raw = json.dumps(bundle, ensure_ascii=False).encode("utf-8")
        st_missing, err_missing, _ = _send_raw_request(
            contrib, "POST", f"/api/workbench/submissions/{sub_id}/ai-candidates", raw, idempotency_key=None
        )
        self.assertEqual(st_missing, 400)
        self.assertEqual(err_missing["error"]["code"], "IDEMPOTENCY_REQUIRED")

        # First import
        st1, res1, _ = self._import_bundle(contrib, sub_id, bundle, idem="idem-batch-1")
        self.assertEqual(st1, 201)

        # Exact replay returns same batchId without inserting second batch
        st2, res2, _ = self._import_bundle(contrib, sub_id, bundle, idem="idem-batch-1")
        self.assertEqual(st2, 201)
        self.assertEqual(res2["batch"]["batchId"], res1["batch"]["batchId"])

        g_st, listed, _ = contrib.json("GET", f"/api/workbench/submissions/{sub_id}/ai-candidates")
        self.assertEqual(g_st, 200)
        self.assertEqual(len(listed["batches"]), 1)

        # Different payload with same Idempotency-Key rejected
        bundle2 = _make_bundle(base_commit=self.base_commit, items=[_make_ready_count_item(count=8)])
        st3, err3, _ = self._import_bundle(contrib, sub_id, bundle2, idem="idem-batch-1")
        self.assertEqual(st3, 400)
        self.assertEqual(err3["error"]["code"], "IDEMPOTENCY_CONFLICT")

    # 3. Cross-car bundle rejected
    def test_03_reject_cross_car_bundle(self) -> None:
        contrib = self._client("contrib_a")
        sub = self._create_draft(contrib, car_id="synth-unverified-suv-2026")
        wrong_bundle = _make_bundle(base_commit=self.base_commit, car_id="synth-unverified-sedan-2026")
        st, err, _ = self._import_bundle(contrib, sub["id"], wrong_bundle, idem="cross-car-1")
        self.assertEqual(st, 400)
        self.assertEqual(err["error"]["code"], "INVALID_CANDIDATE")
        self.assertEqual(err["error"]["details"]["reasonCode"], "CROSS_CAR_CANDIDATE")

        _, listed, _ = contrib.json("GET", f"/api/workbench/submissions/{sub['id']}/ai-candidates")
        self.assertEqual(listed["batches"], [])

    # 4. Non-pending review / checkedAt rejected
    def test_04_reject_non_pending_review_or_checked_at(self) -> None:
        contrib = self._client("contrib_a")
        sub = self._create_draft(contrib)
        for bad_review in (
            {"status": "checked", "checkedAt": "2026-12-15"},
            {"status": "pending", "checkedAt": "2026-12-15"},
        ):
            item = _make_ready_count_item()
            item["review"] = bad_review
            bundle = _make_bundle(base_commit=self.base_commit, items=[item])
            st, err, _ = self._import_bundle(contrib, sub["id"], bundle, idem=f"rev-{bad_review['status']}")
            self.assertEqual(st, 400)
            self.assertEqual(err["error"]["code"], "INVALID_CANDIDATE")
            self.assertEqual(err["error"]["details"]["reasonCode"], "NON_PENDING_REVIEW")

    # 5. Tampered ruleFlags / non-ready item without unknown downgrade rejected
    def test_05_reject_undowngraded_rule_flags_or_non_ready_item(self) -> None:
        contrib = self._client("contrib_a")
        sub = self._create_draft(contrib)

        # Case A: ruleFlags non-empty but effectiveResult kept standard
        tampered_flag = _make_ready_availability_item()
        tampered_flag["ruleFlags"] = ["CONDITIONAL"]
        st1, err1, _ = self._import_bundle(
            contrib, sub["id"], _make_bundle(base_commit=self.base_commit, items=[tampered_flag]), idem="tamp-flag"
        )
        self.assertEqual(st1, 400)
        self.assertEqual(err1["error"]["code"], "INVALID_CANDIDATE")
        self.assertEqual(err1["error"]["details"]["reasonCode"], "UNDOWNGRADED_RULE_FLAGS")

        # Case B: status != ready but effectiveResult kept known
        tampered_status = _make_visual_item()
        tampered_status["effectiveResult"] = {"kind": "availability", "value": "standard"}
        st2, err2, _ = self._import_bundle(
            contrib, sub["id"], _make_bundle(base_commit=self.base_commit, items=[tampered_status]), idem="tamp-vis"
        )
        self.assertEqual(st2, 400)
        self.assertEqual(err2["error"]["code"], "INVALID_CANDIDATE")
        self.assertEqual(err2["error"]["details"]["reasonCode"], "UNDOWNGRADED_RULE_FLAGS")

    # 6. Private paths, API keys, lone slashes rejected without echoing secret
    def test_06_reject_private_path_api_key_and_lone_slash_text(self) -> None:
        contrib = self._client("contrib_a")
        sub = self._create_draft(contrib)
        forbidden_samples = [
            ("winpath", r"C:\Users\alice\Desktop\secret.pdf"),
            ("posixpath", "/home/alice/private/spec.pdf"),
            ("apikey", "sk-secretkey1234567890abcdef"),
            ("loneslash", "/leading-slash-config"),
        ]
        for tag, bad_text in forbidden_samples:
            item = _make_ready_count_item(excerpt=bad_text)
            bundle = _make_bundle(base_commit=self.base_commit, items=[item])
            st, err, raw_resp = self._import_bundle(contrib, sub["id"], bundle, idem=f"priv-{tag}")
            self.assertEqual(st, 400, f"{tag}: {err}")
            self.assertEqual(err["error"]["code"], "INVALID_CANDIDATE")
            self.assertEqual(err["error"]["details"]["reasonCode"], "PRIVATE_OR_UNSAFE_TEXT")
            self.assertNotIn(bad_text.encode("utf-8"), raw_resp)

    # 7. Duplicate JSON key, extra field, and NaN rejected over raw HTTP
    def test_07_reject_duplicate_json_key_extra_field_and_non_finite_number(self) -> None:
        contrib = self._client("contrib_a")
        sub = self._create_draft(contrib)
        valid = _make_bundle(base_commit=self.base_commit, items=[_make_ready_count_item()])

        # Duplicate JSON key
        dup_raw = (
            '{"schemaVersion":1,"schemaVersion":1,"bundleKind":"stage08-ai-candidates",'
            f'"baseCommit":"{self.base_commit}","targetCarId":"synth-unverified-suv-2026",'
            '"generatedAt":"2026-12-15T02:00:00Z","modelName":"dsh","promptVersion":"stage08-v1",'
            f'"adapterMode":"replay","items":{json.dumps(valid["items"], ensure_ascii=False)}}}'
        ).encode("utf-8")
        st_dup, err_dup, _ = _send_raw_request(
            contrib, "POST", f"/api/workbench/submissions/{sub['id']}/ai-candidates", dup_raw, idempotency_key="dup-key"
        )
        self.assertEqual(st_dup, 400)
        self.assertEqual(err_dup["error"]["details"]["reasonCode"], "DUPLICATE_JSON_KEY")

        # Extra unknown field
        extra = copy.deepcopy(valid)
        extra["unexpectedExtra"] = "nope"
        st_ext, err_ext, _ = self._import_bundle(contrib, sub["id"], extra, idem="extra-key")
        self.assertEqual(st_ext, 400)
        self.assertEqual(err_ext["error"]["code"], "INVALID_CANDIDATE")

        # Non-finite NaN
        nan_raw = json.dumps(valid, ensure_ascii=False).replace('"count": 7', '"count": NaN').encode("utf-8")
        st_nan, err_nan, _ = _send_raw_request(
            contrib, "POST", f"/api/workbench/submissions/{sub['id']}/ai-candidates", nan_raw, idempotency_key="nan-key"
        )
        self.assertEqual(st_nan, 400)
        self.assertEqual(err_nan["error"]["details"]["reasonCode"], "NON_FINITE_NUMBER")

    # 8. Oversized bundle (> 1 MiB) rejected
    def test_08_reject_oversized_bundle_over_1mib(self) -> None:
        contrib = self._client("contrib_a")
        sub = self._create_draft(contrib)
        oversized = b"{" + b" " * (MAX_BUNDLE_BYTES + 16) + b"}"
        st, err, _ = _send_raw_request(
            contrib, "POST", f"/api/workbench/submissions/{sub['id']}/ai-candidates", oversized, idempotency_key="too-big"
        )
        self.assertEqual(st, 413)
        self.assertEqual(err["error"]["code"], "PAYLOAD_TOO_LARGE")

    # 9. Over 200 items rejected
    def test_09_reject_over_200_items(self) -> None:
        contrib = self._client("contrib_a")
        sub = self._create_draft(contrib)
        items = [
            _make_ready_count_item(item_id=f"cand_{i:03d}", question_id=f"q_{i:03d}")
            for i in range(1, 202)
        ]
        bundle = _make_bundle(base_commit=self.base_commit, items=items)
        st, err, _ = self._import_bundle(contrib, sub["id"], bundle, idem="too-many-items")
        self.assertEqual(st, 400)
        self.assertEqual(err["error"]["code"], "INVALID_CANDIDATE")
        self.assertEqual(err["error"]["details"]["reasonCode"], "INVALID_ITEMS_COUNT")

    # 10. IDOR isolation
    def test_10_idor_isolation_blocks_other_contributor_read_import_dispose(self) -> None:
        contrib_a = self._client("contrib_a")
        contrib_b = self._client("contrib_b")
        reviewer_a = self._client("reviewer_a")

        sub = self._create_draft(contrib_a)
        sub_id = sub["id"]
        bundle = _make_bundle(base_commit=self.base_commit, items=[_make_ready_count_item()])
        st, imported, _ = self._import_bundle(contrib_a, sub_id, bundle, idem="idor-imp-a")
        self.assertEqual(st, 201)
        item_pk = imported["batch"]["items"][0]["itemPk"]

        # contrib_b cannot GET, POST import, or POST dispose
        st_b_get, err_b_get, _ = contrib_b.json("GET", f"/api/workbench/submissions/{sub_id}/ai-candidates")
        self.assertEqual(st_b_get, 403)
        self.assertEqual(err_b_get["error"]["code"], "IDOR_FORBIDDEN")

        st_b_imp, err_b_imp, _ = self._import_bundle(contrib_b, sub_id, bundle, idem="idor-imp-b")
        self.assertEqual(st_b_imp, 403)
        self.assertEqual(err_b_imp["error"]["code"], "IDOR_FORBIDDEN")

        st_b_disp, err_b_disp, _ = contrib_b.json(
            "POST",
            f"/api/workbench/submissions/{sub_id}/ai-candidates/{item_pk}/dispose",
            json_body={"disposition": "ignored"},
            idempotency_key="idor-disp-b",
        )
        self.assertEqual(st_b_disp, 403)
        self.assertEqual(err_b_disp["error"]["code"], "IDOR_FORBIDDEN")

        # Admin reviewer_a CAN read GET (for review transparency), CANNOT mutate (import/dispose)
        st_r_get, r_listed, _ = reviewer_a.json("GET", f"/api/workbench/submissions/{sub_id}/ai-candidates")
        self.assertEqual(st_r_get, 200)
        self.assertEqual(len(r_listed["batches"]), 1)

        st_r_imp, err_r_imp, _ = self._import_bundle(reviewer_a, sub_id, bundle, idem="idor-imp-r")
        self.assertEqual(st_r_imp, 403)
        self.assertEqual(err_r_imp["error"]["code"], "IDOR_FORBIDDEN")

        st_r_disp, err_r_disp, _ = reviewer_a.json(
            "POST",
            f"/api/workbench/submissions/{sub_id}/ai-candidates/{item_pk}/dispose",
            json_body={"disposition": "ignored"},
            idempotency_key="idor-disp-r",
        )
        self.assertEqual(st_r_disp, 403)
        self.assertEqual(err_r_disp["error"]["code"], "IDOR_FORBIDDEN")

    # 11. Origin, Session, and CSRF guards
    def test_11_origin_session_and_csrf_guards_enforced(self) -> None:
        contrib = self._client("contrib_a")
        sub = self._create_draft(contrib)
        sub_id = sub["id"]
        raw = json.dumps(_make_bundle(base_commit=self.base_commit, items=[_make_ready_count_item()])).encode("utf-8")

        # Unauthenticated GET
        anon = self._client(None)
        st_anon, _, _ = anon.json("GET", f"/api/workbench/submissions/{sub_id}/ai-candidates")
        self.assertEqual(st_anon, 401)

        # Bad Origin
        st_orig, err_orig, _ = _send_raw_request(
            contrib, "POST", f"/api/workbench/submissions/{sub_id}/ai-candidates", raw,
            origin="https://evil.example", idempotency_key="csrf-1"
        )
        self.assertEqual(st_orig, 403)
        self.assertEqual(err_orig["error"]["code"], "ORIGIN_INVALID")

        # Missing CSRF token
        st_csrf, err_csrf, _ = _send_raw_request(
            contrib, "POST", f"/api/workbench/submissions/{sub_id}/ai-candidates", raw,
            use_csrf=False, idempotency_key="csrf-2"
        )
        self.assertEqual(st_csrf, 403)
        self.assertEqual(err_csrf["error"]["code"], "CSRF_INVALID")

    # 12. Non-editable states (submitted / approved) reject import & dispose, changes_requested allows
    def test_12_reject_import_and_dispose_in_non_editable_states(self) -> None:
        contrib = self._client("contrib_a")
        reviewer = self._client("reviewer_a")
        sub = self._create_draft(contrib)
        sub_id = sub["id"]

        bundle = _make_bundle(base_commit=self.base_commit, items=[_make_ready_count_item()])
        st, imported, _ = self._import_bundle(contrib, sub_id, bundle, idem="st-imp-1")
        self.assertEqual(st, 201)
        item_pk = imported["batch"]["items"][0]["itemPk"]

        # Make a valid low-risk edit and submit
        car = copy.deepcopy(sub["carPayload"])
        car["price"]["note"] = "提交测试价格说明"
        st_upd, updated, _ = contrib.json(
            "PUT",
            f"/api/workbench/submissions/{sub_id}",
            json_body={"expectedVersion": sub["version"], "carPayload": car},
            idempotency_key="st-upd-1",
        )
        self.assertEqual(st_upd, 200)
        st_sub, submitted, _ = contrib.json(
            "POST",
            f"/api/workbench/submissions/{sub_id}/submit",
            json_body={"expectedVersion": updated["version"]},
            idempotency_key="st-sub-1",
        )
        self.assertEqual(st_sub, 200)
        self.assertEqual(submitted["status"], "submitted")

        # In submitted state: import & dispose MUST return 409 INVALID_STATE, GET returns 200
        st_imp_sub, err_imp_sub, _ = self._import_bundle(contrib, sub_id, bundle, idem="st-imp-submitted")
        self.assertEqual(st_imp_sub, 409)
        self.assertEqual(err_imp_sub["error"]["code"], "INVALID_STATE")

        st_disp_sub, err_disp_sub, _ = contrib.json(
            "POST",
            f"/api/workbench/submissions/{sub_id}/ai-candidates/{item_pk}/dispose",
            json_body={"disposition": "ignored"},
            idempotency_key="st-disp-submitted",
        )
        self.assertEqual(st_disp_sub, 409)
        self.assertEqual(err_disp_sub["error"]["code"], "INVALID_STATE")

        st_get_sub, _, _ = contrib.json("GET", f"/api/workbench/submissions/{sub_id}/ai-candidates")
        self.assertEqual(st_get_sub, 200)

        # Reviewer requests changes -> editable again!
        st_rc, req_chg, _ = reviewer.json(
            "POST",
            f"/api/workbench/submissions/{sub_id}/review",
            json_body={
                "action": "request_changes",
                "reason": "请补充配置核对",
                "expectedVersion": submitted["version"],
                "expectedCandidateSha256": submitted["frozenCandidateJsonSha256"],
            },
            idempotency_key="st-rc-1",
        )
        self.assertEqual(st_rc, 200)
        self.assertEqual(req_chg["status"], "changes_requested")

        st_disp_rc, disp_rc, _ = contrib.json(
            "POST",
            f"/api/workbench/submissions/{sub_id}/ai-candidates/{item_pk}/dispose",
            json_body={"disposition": "manual_filled", "note": "已对照官网补填"},
            idempotency_key="st-disp-rc",
        )
        self.assertEqual(st_disp_rc, 200)
        self.assertEqual(disp_rc["item"]["disposition"], "manual_filled")

        # Re-submit and approve -> approved state MUST also reject writes with 409
        st_sub2, submitted2, _ = contrib.json(
            "POST",
            f"/api/workbench/submissions/{sub_id}/submit",
            json_body={"expectedVersion": req_chg["version"]},
            idempotency_key="st-sub-2",
        )
        self.assertEqual(st_sub2, 200)
        st_app, approved, _ = reviewer.json(
            "POST",
            f"/api/workbench/submissions/{sub_id}/review",
            json_body={
                "action": "approve_human",
                "reason": "低风险价格备注核验通过",
                "expectedVersion": submitted2["version"],
                "expectedCandidateSha256": submitted2["frozenCandidateJsonSha256"],
            },
            idempotency_key="st-app-1",
        )
        self.assertEqual(st_app, 200)
        self.assertEqual(approved["status"], "human_approved_low_risk_ready")

        st_imp_app, err_imp_app, _ = self._import_bundle(contrib, sub_id, bundle, idem="st-imp-approved")
        self.assertEqual(st_imp_app, 409)
        self.assertEqual(err_imp_app["error"]["code"], "INVALID_STATE")

    # 13. Kill switch disables writes (503) while preserving read-only GET (200)
    def test_13_kill_switch_blocks_writes_but_allows_readonly_get(self) -> None:
        contrib = self._client("contrib_a")
        admin = self._client("reviewer_a")
        sub = self._create_draft(contrib)
        sub_id = sub["id"]

        bundle = _make_bundle(base_commit=self.base_commit, items=[_make_ready_count_item()])
        st, imported, _ = self._import_bundle(contrib, sub_id, bundle, idem="ks-imp-1")
        self.assertEqual(st, 201)
        item_pk = imported["batch"]["items"][0]["itemPk"]

        # Disable workbench via kill-switch
        st_ks, _, _ = admin.json(
            "POST",
            "/api/workbench/admin/kill-switch",
            json_body={"enabled": False, "reason": "维护闭锁测试"},
        )
        self.assertEqual(st_ks, 200)

        # Writes fail with 503 WORKBENCH_DISABLED
        st_imp, err_imp, _ = self._import_bundle(contrib, sub_id, bundle, idem="ks-imp-2")
        self.assertEqual(st_imp, 503)
        self.assertEqual(err_imp["error"]["code"], "WORKBENCH_DISABLED")

        st_disp, err_disp, _ = contrib.json(
            "POST",
            f"/api/workbench/submissions/{sub_id}/ai-candidates/{item_pk}/dispose",
            json_body={"disposition": "ignored"},
            idempotency_key="ks-disp-1",
        )
        self.assertEqual(st_disp, 503)
        self.assertEqual(err_disp["error"]["code"], "WORKBENCH_DISABLED")

        # Read-only GET still works!
        st_get, listed, _ = contrib.json("GET", f"/api/workbench/submissions/{sub_id}/ai-candidates")
        self.assertEqual(st_get, 200)
        self.assertEqual(len(listed["batches"]), 1)

    # 14. baseCommit mismatch warning recorded & surfaced
    def test_14_base_commit_mismatch_warning_recorded_and_surfaced(self) -> None:
        contrib = self._client("contrib_a")
        sub = self._create_draft(contrib)
        sub_id = sub["id"]

        other_commit = "a" * 40 if self.base_commit != "a" * 40 else "b" * 40
        bundle = _make_bundle(base_commit=other_commit, items=[_make_ready_count_item()])
        st, imported, _ = self._import_bundle(contrib, sub_id, bundle, idem="base-mismatch-1")
        self.assertEqual(st, 201)
        self.assertTrue(imported["baseCommitMismatch"])
        self.assertEqual(imported["activeBaseCommit"], self.base_commit)
        self.assertEqual(imported["batch"]["baseCommit"], other_commit)
        self.assertEqual(imported["batch"]["importedActiveBaseCommit"], self.base_commit)
        self.assertTrue(imported["batch"]["baseCommitMismatch"])

        st_get, listed, _ = contrib.json("GET", f"/api/workbench/submissions/{sub_id}/ai-candidates")
        self.assertEqual(st_get, 200)
        self.assertTrue(listed["baseCommitMismatch"])
        self.assertTrue(listed["batches"][0]["baseCommitMismatch"])

        # Verify DB columns stored both commits
        conn = sqlite3.connect(str(self.config.db_path))
        row = conn.execute(
            "SELECT base_commit, active_base_commit FROM ai_candidate_batches WHERE batch_id = ?",
            (imported["batch"]["batchId"],),
        ).fetchone()
        conn.close()
        self.assertEqual(row, (other_commit, self.base_commit))

        # Audit metadata records baseCommitMismatch=True
        st_aud, aud, _ = contrib.json("GET", f"/api/workbench/submissions/{sub_id}/audit")
        self.assertEqual(st_aud, 200)
        imp_events = [e for e in aud["events"] if e["action"] == "ai_candidates_imported"]
        self.assertEqual(len(imp_events), 1)
        self.assertTrue(imp_events[0]["metadata"]["baseCommitMismatch"])
        self.assertEqual(imp_events[0]["metadata"]["bundleBaseCommit"], other_commit)

    # 15. Disposition transitions + idempotency + audit hash chain verification (sanitized metadata)
    def test_15_disposition_lifecycle_idempotency_and_audit_chain_verification(self) -> None:
        contrib = self._client("contrib_a")
        sub = self._create_draft(contrib)
        sub_id = sub["id"]
        bundle = _make_bundle(base_commit=self.base_commit)
        st, imported, _ = self._import_bundle(contrib, sub_id, bundle, idem="disp-imp-1")
        self.assertEqual(st, 201)
        items = {it["itemId"]: it for it in imported["batch"]["items"]}

        # Adopt cand_001
        st1, d1, _ = contrib.json(
            "POST",
            f"/api/workbench/submissions/{sub_id}/ai-candidates/{items['cand_001']['itemPk']}/dispose",
            json_body={"disposition": "adopted_to_form", "note": "核对官网参数表一致"},
            idempotency_key="disp-1",
        )
        self.assertEqual(st1, 200)
        self.assertEqual(d1["item"]["disposition"], "adopted_to_form")
        self.assertEqual(d1["item"]["dispositionNote"], "核对官网参数表一致")
        self.assertEqual(d1["item"]["disposedBy"], "contrib_a")

        # Idempotent replay
        st1_rep, d1_rep, _ = contrib.json(
            "POST",
            f"/api/workbench/submissions/{sub_id}/ai-candidates/{items['cand_001']['itemPk']}/dispose",
            json_body={"disposition": "adopted_to_form", "note": "核对官网参数表一致"},
            idempotency_key="disp-1",
        )
        self.assertEqual(st1_rep, 200)
        self.assertEqual(d1_rep["item"]["disposedAt"], d1["item"]["disposedAt"])

        # Ignore cand_005 (downgraded)
        st2, d2, _ = contrib.json(
            "POST",
            f"/api/workbench/submissions/{sub_id}/ai-candidates/{items['cand_005']['itemPk']}/dispose",
            json_body={"disposition": "ignored", "note": "条件表述不采纳"},
            idempotency_key="disp-2",
        )
        self.assertEqual(st2, 200)
        self.assertEqual(d2["item"]["disposition"], "ignored")

        # Manual fill cand_006 (visual table)
        st3, d3, _ = contrib.json(
            "POST",
            f"/api/workbench/submissions/{sub_id}/ai-candidates/{items['cand_006']['itemPk']}/dispose",
            json_body={"disposition": "manual_filled", "note": "已对照原件第12页手填"},
            idempotency_key="disp-3",
        )
        self.assertEqual(st3, 200)
        self.assertEqual(d3["item"]["disposition"], "manual_filled")

        # Audit chain & anchor verify cleanly; no raw excerpt leaked into review_events
        verification = verify_audit_chain(
            self.config.db_path, self.config.anchor_path, hmac_secret=self.service.hmac_secret
        )
        self.assertTrue(verification["ok"], verification)

        st_aud, aud, _ = contrib.json("GET", f"/api/workbench/submissions/{sub_id}/audit")
        self.assertEqual(st_aud, 200)
        actions = [e["action"] for e in aud["events"]]
        self.assertIn("ai_candidates_imported", actions)
        self.assertEqual(actions.count("ai_candidate_disposed"), 3)
        aud_text = json.dumps(aud["events"], ensure_ascii=False)
        self.assertNotIn("UNIQUE_EXCERPT_MARKER_EU_2026", aud_text)
        self.assertNotIn("最低配车型标配 7 个安全气囊", aud_text)

    # 16. Reject adoption of downgraded, visual, partial, and read-only items
    def test_16_reject_adoption_of_downgraded_visual_partial_and_readonly_items(self) -> None:
        contrib = self._client("contrib_a")
        sub = self._create_draft(contrib)
        sub_id = sub["id"]
        bundle = _make_bundle(
            base_commit=self.base_commit,
            items=[
                _make_downgraded_item(item_id="cand_001", question_id="q1"),
                _make_visual_item(item_id="cand_002", question_id="q2"),
                _make_ready_availability_item(item_id="cand_003", question_id="q3", value="partial"),
                _make_ready_report_item(item_id="cand_004", question_id="q4"),
                _make_ready_availability_item(
                    item_id="cand_005",
                    question_id="q5",
                    field_key="hardware.activeSafety.blindSpotWarning",
                    value="standard",
                ),
            ],
        )
        st, imported, _ = self._import_bundle(contrib, sub_id, bundle, idem="non-adopt-imp")
        self.assertEqual(st, 201)
        for idx, item in enumerate(imported["batch"]["items"]):
            self.assertFalse(item["adoptableToForm"], item["itemId"])
            st_d, err_d, _ = contrib.json(
                "POST",
                f"/api/workbench/submissions/{sub_id}/ai-candidates/{item['itemPk']}/dispose",
                json_body={"disposition": "adopted_to_form"},
                idempotency_key=f"non-adopt-{idx}",
            )
            self.assertEqual(st_d, 400, f"{item['itemId']} should block adopted_to_form")
            self.assertEqual(err_d["error"]["code"], "ADOPTION_NOT_ALLOWED")

    # 17. Reject invalid disposition values & unsafe disposition notes
    def test_17_reject_unsafe_disposition_note_and_invalid_disposition_value(self) -> None:
        contrib = self._client("contrib_a")
        sub = self._create_draft(contrib)
        sub_id = sub["id"]
        st, imported, _ = self._import_bundle(
            contrib, sub_id, _make_bundle(base_commit=self.base_commit, items=[_make_ready_count_item()]), idem="n-imp"
        )
        self.assertEqual(st, 201)
        item_pk = imported["batch"]["items"][0]["itemPk"]

        # Invalid disposition value
        for bad_disp in ("pending_review", "checked", ""):
            st_b, err_b, _ = contrib.json(
                "POST",
                f"/api/workbench/submissions/{sub_id}/ai-candidates/{item_pk}/dispose",
                json_body={"disposition": bad_disp},
                idempotency_key=f"bad-disp-{bad_disp or 'empty'}",
            )
            self.assertEqual(st_b, 400)
            self.assertEqual(err_b["error"]["code"], "VALIDATION_ERROR")

        # Unsafe note containing secret / path
        secret = "sk-secretkey1234567890abcdef"
        st_s, err_s, raw_s = _send_raw_request(
            contrib,
            "POST",
            f"/api/workbench/submissions/{sub_id}/ai-candidates/{item_pk}/dispose",
            json.dumps({"disposition": "ignored", "note": secret}).encode("utf-8"),
            idempotency_key="bad-note-secret",
        )
        self.assertEqual(st_s, 400)
        self.assertEqual(err_s["error"]["code"], "INVALID_DISPOSITION_NOTE")
        self.assertNotIn(secret.encode("utf-8"), raw_s)

        # Invalid itemPk path returns 404
        st_404, _, _ = contrib.json(
            "POST",
            f"/api/workbench/submissions/{sub_id}/ai-candidates/not_a_valid_pk/dispose",
            json_body={"disposition": "ignored"},
            idempotency_key="bad-pk",
        )
        self.assertEqual(st_404, 404)

    # 18. Exported MANUAL_PR_SUMMARY.json & candidate cars.json have ZERO AI internal fields
    def test_18_export_bundle_contains_zero_ai_internal_fields(self) -> None:
        contrib = self._client("contrib_a")
        reviewer = self._client("reviewer_a")
        sub = self._create_draft(contrib)
        sub_id = sub["id"]

        bundle = _make_bundle(base_commit=self.base_commit)
        st, imported, _ = self._import_bundle(contrib, sub_id, bundle, idem="exp-ai-imp")
        self.assertEqual(st, 201)
        batch_id = imported["batch"]["batchId"]
        first_item_pk = imported["batch"]["items"][0]["itemPk"]

        # Record a manual disposition
        st_d, _, _ = contrib.json(
            "POST",
            f"/api/workbench/submissions/{sub_id}/ai-candidates/{first_item_pk}/dispose",
            json_body={"disposition": "ignored", "note": "仅作参考未修改安全字段"},
            idempotency_key="exp-ai-disp",
        )
        self.assertEqual(st_d, 200)

        # Contributor makes a low-risk edit (price.note), saves, and submits
        car = copy.deepcopy(sub["carPayload"])
        car["price"]["note"] = "2026款官网指导价说明"
        st_u, updated, _ = contrib.json(
            "PUT",
            f"/api/workbench/submissions/{sub_id}",
            json_body={"expectedVersion": sub["version"], "carPayload": car},
            idempotency_key="exp-upd",
        )
        self.assertEqual(st_u, 200)

        st_s, submitted, _ = contrib.json(
            "POST",
            f"/api/workbench/submissions/{sub_id}/submit",
            json_body={"expectedVersion": updated["version"]},
            idempotency_key="exp-sub",
        )
        self.assertEqual(st_s, 200)
        self.assertEqual(submitted["status"], "submitted")
        self.assertEqual(submitted["riskClass"], "low_risk_ready")

        # Second-person reviewer approves & exports
        st_a, approved, _ = reviewer.json(
            "POST",
            f"/api/workbench/submissions/{sub_id}/review",
            json_body={
                "action": "approve_human",
                "reason": "双人复核低风险价格说明通过",
                "expectedVersion": submitted["version"],
                "expectedCandidateSha256": submitted["frozenCandidateJsonSha256"],
            },
            idempotency_key="exp-app",
        )
        self.assertEqual(st_a, 200)
        self.assertEqual(approved["status"], "human_approved_low_risk_ready")

        st_e, exported, _ = reviewer.json(
            "POST",
            f"/api/workbench/submissions/{sub_id}/export",
            json_body={"expectedVersion": approved["version"]},
            idempotency_key="exp-run",
        )
        self.assertEqual(st_e, 200, exported)

        export_dir = Path(exported["exportPath"])
        summary_text = (export_dir / "MANUAL_PR_SUMMARY.json").read_text(encoding="utf-8")
        cars_text = (export_dir / "src" / "data" / "cars.json").read_text(encoding="utf-8")

        forbidden_tokens = (
            batch_id,
            first_item_pk,
            "batch_id",
            "batchId",
            "item_pk",
            "itemPk",
            "promptVersion",
            "rawResult",
            "effectiveResult",
            "adapterMode",
            "ruleFlags",
            "ai_candidate",
            "dsh-deepseek-marker",
            "UNIQUE_EXCERPT_MARKER_EU_2026",
            "cand_001",
            "aib_",
            "aii_",
        )
        for token in forbidden_tokens:
            self.assertNotIn(token, summary_text, f"Leaked '{token}' into MANUAL_PR_SUMMARY.json")
            self.assertNotIn(token, cars_text, f"Leaked '{token}' into exported cars.json")

        verification = verify_audit_chain(
            self.config.db_path, self.config.anchor_path, hmac_secret=self.service.hmac_secret
        )
        self.assertTrue(verification["ok"], verification)

    # 19. safetyProfile remains strictly locked even after AI candidates are imported
    def test_19_safety_profile_remains_strictly_locked(self) -> None:
        contrib = self._client("contrib_a")
        sub = self._create_draft(contrib)
        sub_id = sub["id"]
        st, _, _ = self._import_bundle(
            contrib, sub_id, _make_bundle(base_commit=self.base_commit, items=[_make_ready_count_item()]), idem="sp-imp"
        )
        self.assertEqual(st, 201)

        car = copy.deepcopy(sub["carPayload"])
        car["safetyProfile"] = {"schemaVersion": 1}
        st_u, err_u, _ = contrib.json(
            "PUT",
            f"/api/workbench/submissions/{sub_id}",
            json_body={"expectedVersion": sub["version"], "carPayload": car},
            idempotency_key="sp-upd",
        )
        self.assertEqual(st_u, 400)
        self.assertEqual(err_u["error"]["code"], "LOCKED_FIELD")

    # 20. Isolated -I -B loader works cleanly without PYTHONPATH
    def test_20_isolated_loader_works_without_pythonpath(self) -> None:
        bundle = _make_bundle(base_commit=self.base_commit, items=[_make_ready_count_item()])
        payload_json = json.dumps(bundle, ensure_ascii=False)
        code = (
            "import sys; from pathlib import Path; "
            f"sys.path.insert(0, {str(REPO_ROOT)!r}); "
            "from workbench_server.ai_candidates import validate_and_parse_bundle; "
            f"b, sha = validate_and_parse_bundle({payload_json!r}, expected_car_id='synth-unverified-suv-2026'); "
            "assert len(b['items']) == 1 and len(sha) == 64; "
            "print('ISOLATED_LOADER_OK')"
        )
        res = subprocess.run(
            [sys.executable, "-I", "-B", "-X", "utf8", "-c", code],
            capture_output=True,
            text=True,
            stdin=subprocess.DEVNULL,
            timeout=30,
            check=True,
        )
        self.assertIn("ISOLATED_LOADER_OK", res.stdout)

    # 21. Blocker-01 regression: import_ai_candidates anchor sync failure recovers cleanly without freezing or dup audit
    def test_21_import_anchor_sync_failure_recovers_without_freezing_or_dup_audit(self) -> None:
        contrib = self._client("contrib_a")
        sub = self._create_draft(contrib)
        sub_id = sub["id"]
        bundle = _make_bundle(base_commit=self.base_commit, items=[_make_ready_count_item()])

        # Inject real audit_anchor.json write failure after DB commit
        with patch("workbench_server.service.write_anchor_file", side_effect=OSError("simulated anchor write failure")):
            st_fail, err_fail, _ = self._import_bundle(contrib, sub_id, bundle, idem="anchor-fail-imp")
        self.assertEqual(st_fail, 500, err_fail)

        # Verify durable pending_anchor_syncs record exists and idempotency key was NOT prematurely cached
        conn = sqlite3.connect(str(self.config.db_path))
        try:
            pending_row = conn.execute("SELECT action, idempotency_key FROM pending_anchor_syncs WHERE id = 1").fetchone()
            self.assertEqual(pending_row, ("import_ai_candidates", "anchor-fail-imp"))
            idem_row = conn.execute(
                "SELECT 1 FROM idempotency_keys WHERE action = 'import_ai_candidates' AND idempotency_key = ?",
                ("anchor-fail-imp",),
            ).fetchone()
            self.assertIsNone(idem_row)
        finally:
            conn.close()

        # Retry with same Idempotency-Key -> reconciles anchor, caches replay, returns original 201 without duplicating batch/event
        st_retry, res_retry, _ = self._import_bundle(contrib, sub_id, bundle, idem="anchor-fail-imp")
        self.assertEqual(st_retry, 201, res_retry)
        self.assertEqual(res_retry["batch"]["itemCount"], 1)

        conn = sqlite3.connect(str(self.config.db_path))
        try:
            self.assertIsNone(conn.execute("SELECT 1 FROM pending_anchor_syncs WHERE id = 1").fetchone())
            batch_cnt = int(
                conn.execute("SELECT COUNT(*) FROM ai_candidate_batches WHERE submission_id = ?", (sub_id,)).fetchone()[0]
            )
            imp_evt_cnt = int(
                conn.execute(
                    "SELECT COUNT(*) FROM review_events WHERE submission_id = ? AND action = 'ai_candidates_imported'",
                    (sub_id,),
                ).fetchone()[0]
            )
            self.assertEqual(batch_cnt, 1)
            self.assertEqual(imp_evt_cnt, 1)
        finally:
            conn.close()

        # Subsequent independent write MUST succeed (no 409 AUDIT_ANCHOR_FROZEN)
        car = copy.deepcopy(sub["carPayload"])
        car["price"]["note"] = "锚点恢复后的独立写操作"
        st_next, updated, _ = contrib.json(
            "PUT",
            f"/api/workbench/submissions/{sub_id}",
            json_body={"expectedVersion": sub["version"], "carPayload": car},
            idempotency_key="after-imp-anchor-recovery",
        )
        self.assertEqual(st_next, 200, updated)

        verification = verify_audit_chain(
            self.config.db_path, self.config.anchor_path, hmac_secret=self.service.hmac_secret
        )
        self.assertTrue(verification["ok"], verification)

    # 22. Blocker-01 regression: dispose_ai_candidate anchor sync failure recovers cleanly without freezing or dup audit
    def test_22_dispose_anchor_sync_failure_recovers_without_freezing_or_dup_audit(self) -> None:
        contrib = self._client("contrib_a")
        sub = self._create_draft(contrib)
        sub_id = sub["id"]
        bundle = _make_bundle(
            base_commit=self.base_commit,
            items=[_make_ready_count_item(), _make_ready_availability_item()],
        )
        st_imp, imported, _ = self._import_bundle(contrib, sub_id, bundle, idem="disp-rec-imp")
        self.assertEqual(st_imp, 201)
        item1_pk = imported["batch"]["items"][0]["itemPk"]
        item2_pk = imported["batch"]["items"][1]["itemPk"]

        # Inject anchor write failure during dispose_ai_candidate
        with patch("workbench_server.service.write_anchor_file", side_effect=OSError("simulated anchor write failure")):
            st_fail, err_fail, _ = contrib.json(
                "POST",
                f"/api/workbench/submissions/{sub_id}/ai-candidates/{item1_pk}/dispose",
                json_body={"disposition": "adopted_to_form", "note": "锚点故障恢复测试"},
                idempotency_key="anchor-fail-disp",
            )
        self.assertEqual(st_fail, 500, err_fail)

        conn = sqlite3.connect(str(self.config.db_path))
        try:
            pending_row = conn.execute("SELECT action, idempotency_key FROM pending_anchor_syncs WHERE id = 1").fetchone()
            self.assertEqual(pending_row, ("dispose_ai_candidate", "anchor-fail-disp"))
            idem_row = conn.execute(
                "SELECT 1 FROM idempotency_keys WHERE action = 'dispose_ai_candidate' AND idempotency_key = ?",
                ("anchor-fail-disp",),
            ).fetchone()
            self.assertIsNone(idem_row)
        finally:
            conn.close()

        # Retry with same Idempotency-Key -> reconciles anchor and returns exact 200 response with strictly 1 audit event
        st_retry, res_retry, _ = contrib.json(
            "POST",
            f"/api/workbench/submissions/{sub_id}/ai-candidates/{item1_pk}/dispose",
            json_body={"disposition": "adopted_to_form", "note": "锚点故障恢复测试"},
            idempotency_key="anchor-fail-disp",
        )
        self.assertEqual(st_retry, 200, res_retry)
        self.assertEqual(res_retry["item"]["disposition"], "adopted_to_form")

        conn = sqlite3.connect(str(self.config.db_path))
        try:
            self.assertIsNone(conn.execute("SELECT 1 FROM pending_anchor_syncs WHERE id = 1").fetchone())
            disp_evt_cnt = int(
                conn.execute(
                    "SELECT COUNT(*) FROM review_events WHERE submission_id = ? AND action = 'ai_candidate_disposed'",
                    (sub_id,),
                ).fetchone()[0]
            )
            self.assertEqual(disp_evt_cnt, 1)
        finally:
            conn.close()

        # Subsequent independent write (disposing second item + draft update) MUST succeed without 409 AUDIT_ANCHOR_FROZEN
        st_next, res_next, _ = contrib.json(
            "POST",
            f"/api/workbench/submissions/{sub_id}/ai-candidates/{item2_pk}/dispose",
            json_body={"disposition": "ignored", "note": "恢复后独立处置"},
            idempotency_key="after-disp-anchor-recovery",
        )
        self.assertEqual(st_next, 200, res_next)
        self.assertEqual(res_next["item"]["disposition"], "ignored")

        verification = verify_audit_chain(
            self.config.db_path, self.config.anchor_path, hmac_secret=self.service.hmac_secret
        )
        self.assertTrue(verification["ok"], verification)


if __name__ == "__main__":
    unittest.main()
