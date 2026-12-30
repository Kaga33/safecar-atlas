"""Comprehensive 10-item synthetic E2E, security, RBAC, anti-split, tamper, and Round-1 P1/P2/P3 regression tests."""
from __future__ import annotations

import base64
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
import copy
from dataclasses import replace
from http.cookies import SimpleCookie
import io
import json
import os
from pathlib import Path
import shutil
import sqlite3
import struct
import subprocess
import sys
import tempfile
import threading
import time
import unittest
from unittest.mock import Mock, patch
from urllib.error import HTTPError
from urllib.request import ProxyHandler, Request, build_opener

from PIL import Image

REPO_ROOT = Path(__file__).resolve().parents[2]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from workbench_server.audit import compute_event_hash, verify_audit_chain
from workbench_server.config import SYNTHETIC_WORKSPACE_MARKER, WorkbenchConfig
from workbench_server.errors import WorkbenchError
from workbench_server.http_server import build_config_from_cli_args, create_workbench_server
from workbench_server.rules_engine import TrustedRulesEngine
from workbench_server.service import WorkbenchService
from workbench_server.tests.fixtures import (
    advance_synthetic_repo_commit,
    build_new_unverified_car_payload,
    create_synthetic_repo,
    make_animated_webp_bytes,
    make_jpeg_with_exif,
    make_webp_bytes,
)

ORIGIN = "http://127.0.0.1:5173"


class ImageWorkerErrorTests(unittest.TestCase):
    def test_unexpected_error_never_returns_raw_exception_text(self):
        # Trigger an unexpected conversion error containing an identifiable
        # input in the isolated process, without involving any real upload.
        marker = "synthetic-private-value"
        meta = json.dumps({"testDelaySeconds": marker}).encode()
        worker = REPO_ROOT / "workbench_server" / "_image_worker.py"
        result = subprocess.run([sys.executable, "-I", "-B", "-X", "utf8", str(worker)],
                                input=struct.pack(">I", len(meta)) + meta, capture_output=True,
                                check=True, timeout=20)
        self.assertNotIn(marker.encode(), result.stdout + result.stderr)
        self.assertEqual(struct.unpack(">I", result.stdout[:4])[0], len(result.stdout) - 4)
        self.assertEqual(json.loads(result.stdout[4:]), {
            "ok": False, "status": 500, "code": "SANITIZE_VERIFY_FAILED", "message": "Image sanitization failed",
        })


class ResponseDisconnectTests(unittest.TestCase):
    def setUp(self) -> None:
        self.service = Mock()
        self.service.get_health.return_value = {"enabled": True}
        with create_workbench_server(self.service) as server:
            cls = server.RequestHandlerClass
        handler = self.handler = cls.__new__(cls)
        handler.path = "/api/workbench/health"
        handler.headers = {}
        handler.send_response = Mock()
        handler.send_header = Mock()
        handler.end_headers = Mock()
        handler.wfile = Mock()
        handler.close_connection = False

    def test_disconnect_sending_body_does_not_trigger_a_second_response(self) -> None:
        self.handler.wfile.write.side_effect = ConnectionAbortedError()
        self.handler.do_GET()
        self.service.get_health.assert_called_once()
        self.handler.send_response.assert_called_once_with(200)
        self.handler.wfile.write.assert_called_once()
        self.assertTrue(self.handler.close_connection)

    def test_disconnect_sending_headers_stops_before_writing_bytes(self) -> None:
        for error in (ConnectionResetError, BrokenPipeError):
            with self.subTest(error=error):
                self.handler.close_connection = False
                self.handler.end_headers.side_effect = error()
                self.handler._send_bytes(200, b"image", "image/webp")
                self.handler.wfile.write.assert_not_called()
                self.assertTrue(self.handler.close_connection)

    def test_service_failures_still_return_an_internal_error(self) -> None:
        self.service.get_health.side_effect = ConnectionResetError("private detail")
        self.handler.path += "?value=private"
        with self.assertLogs("workbench_server.http_server", level="ERROR") as observed:
            self.handler.do_GET()
        self.assertEqual([r.getMessage() for r in observed.records], ["workbench failed stage=health category=io"])
        self.assertIsNone(observed.records[0].exc_info)
        self.handler.send_response.assert_called_once_with(500)
        self.assertIn(b"INTERNAL_ERROR", self.handler.wfile.write.call_args.args[0])
        self.assertNotIn(b"private", self.handler.wfile.write.call_args.args[0])

    def test_unexpected_failure_never_logs_a_path_or_exception_text(self) -> None:
        self.handler.path = "/api/workbench/private-id/?name=private"
        self.handler._route = Mock(side_effect=RuntimeError("private detail"))
        with self.assertLogs("workbench_server.http_server", level="ERROR") as observed:
            self.handler.do_GET()
        self.assertEqual([r.getMessage() for r in observed.records], ["workbench failed stage=request category=internal"])
        self.assertNotIn("private", str(observed.output))

    def test_a_closed_idle_connection_stops_before_any_request_or_response(self) -> None:
        self.handler.rfile = Mock()
        self.handler.raw_requestline = b"GET /previous HTTP/1.1\r\n"
        for error in (ConnectionResetError, ConnectionAbortedError):
            with self.subTest(error=error):
                self.handler.close_connection = False
                self.handler.rfile.readline.side_effect = error()
                self.handler.handle_one_request()
                self.assertTrue(self.handler.close_connection)
                self.handler.send_response.assert_not_called()
                self.service.get_health.assert_not_called()

    def test_resets_during_request_processing_are_not_treated_as_idle(self) -> None:
        self.handler.rfile = Mock()
        self.handler.rfile.readline.return_value = b"GET /api/workbench/health HTTP/1.1\r\n"
        self.handler.parse_request = Mock(side_effect=ConnectionResetError())
        with self.assertRaises(ConnectionResetError):
            self.handler.handle_one_request()


class HttpTestClient:
    """Minimal stdlib HTTP client holding a per-user session cookie jar and CSRF token."""

    def __init__(self, base_url: str, cookie_name: str = "safecar_wb_sid") -> None:
        self.base_url = base_url.rstrip("/")
        # These fixtures address a local test server. Keep their session
        # cookies and uploads off any proxy inherited from the shell.
        self.opener = build_opener(ProxyHandler({}))
        self.cookie_name = cookie_name
        self.session_cookie: str | None = None
        self.last_set_cookie: str | None = None
        self.csrf_token: str | None = None

    def request(
        self,
        method: str,
        path: str,
        *,
        json_body: dict | None = None,
        origin: str | None = ORIGIN,
        csrf: str | None = None,
        use_csrf: bool = True,
        idempotency_key: str | None = None,
        include_cookie: bool = True,
    ) -> tuple[int, dict[str, str], bytes]:
        headers: dict[str, str] = {}
        if origin is not None:
            headers["Origin"] = origin
        if include_cookie and self.session_cookie:
            headers["Cookie"] = f"{self.cookie_name}={self.session_cookie}"
        if method in ("POST", "PUT", "DELETE"):
            if csrf is not None:
                headers["X-CSRF-Token"] = csrf
            elif use_csrf and self.csrf_token:
                headers["X-CSRF-Token"] = self.csrf_token
        if idempotency_key is not None:
            headers["Idempotency-Key"] = idempotency_key
        data = None
        if json_body is not None:
            data = json.dumps(json_body, ensure_ascii=False).encode("utf-8")
            headers["Content-Type"] = "application/json"

        req = Request(f"{self.base_url}{path}", data=data, headers=headers, method=method)
        try:
            with self.opener.open(req, timeout=30) as resp:
                status = resp.status
                resp_headers = {k.lower(): v for k, v in resp.headers.items()}
                body = resp.read()
        except HTTPError as err:
            with err:
                status = err.code
                resp_headers = {k.lower(): v for k, v in err.headers.items()}
                body = err.read()

        if "set-cookie" in resp_headers:
            self.last_set_cookie = resp_headers["set-cookie"]
            c: SimpleCookie = SimpleCookie()
            c.load(resp_headers["set-cookie"])
            if self.cookie_name in c:
                val = c[self.cookie_name].value
                self.session_cookie = None if val == "deleted" else val
        return status, resp_headers, body

    def json(self, method: str, path: str, **kwargs) -> tuple[int, dict, dict[str, str]]:
        status, headers, raw = self.request(method, path, **kwargs)
        parsed = json.loads(raw.decode("utf-8")) if raw else {}
        return status, parsed, headers

    def login(self, user_id: str) -> dict:
        status, data, _ = self.json("POST", "/api/workbench/auth/login", json_body={"userId": user_id}, use_csrf=False)
        assert status == 200, f"login failed: {status} {data}"
        self.csrf_token = data["csrfToken"]
        return data


def interrupt_export(window: str, repo: str, runtime: str, base: str, request: str) -> None:
    """Run in a disposable process so even finally blocks cannot clean up the crash."""
    config = WorkbenchConfig(repo_root=Path(repo), runtime_dir=Path(runtime), base_commit=base,
                             synthetic_demo_mode=True, max_cumulative_exported_cars=1)
    def crash(*args, **kwargs):
        os._exit(73)

    if window in ("reserve_mirror", "cancel_mirror"):
        from workbench_server.exporter import _write_ledger_atomic

        def write_then_exit(path, data):
            _write_ledger_atomic(path, data)
            crash()

        patch("workbench_server.exporter._write_ledger_atomic", write_then_exit).start()
    service = WorkbenchService(config)
    admin = service.auth.login_local("reviewer_a")
    if window == "reserved":
        patch("workbench_server.service.stage_sanitized_export_bundle", side_effect=crash).start()
    elif window == "partial":
        write = Path.write_bytes

        def write_then_crash(path, data):
            count = write(path, data)
            if ".staging" in path.parts and path.name == "cars.json":
                crash()
            return count

        patch.object(Path, "write_bytes", write_then_crash).start()
    elif window == "before_commit":
        service._test_hook_before_export_commit = crash
    service.export_submission(admin, **json.loads(request))


class WorkbenchE2ETests(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory(prefix="safecar-w3b-test-")
        self.root = Path(self._tmp.name)
        self.repo_root, self.base_commit = create_synthetic_repo(self.root)
        self.runtime_dir = self.root / "runtime_outside_repo"
        self.config = WorkbenchConfig(
            repo_root=self.repo_root,
            runtime_dir=self.runtime_dir,
            base_commit=self.base_commit,
            default_enabled=True,
            synthetic_demo_mode=True,
            extra_allowed_reference_domains=("www.example.com",),
            max_cumulative_exported_cars=2,
            max_cumulative_safety_cars=2,
            max_cumulative_cleared_per_field=2,
        )
        self.service = WorkbenchService(self.config)
        self.server = create_workbench_server(self.service, host="127.0.0.1", port=0)
        port = self.server.server_address[1]
        self.base_url = f"http://127.0.0.1:{port}"
        self._thread = threading.Thread(target=self.server.serve_forever, daemon=True)
        self._thread.start()

    def tearDown(self) -> None:
        self.server.shutdown()
        self.server.server_close()
        self._thread.join(timeout=5)
        self.service.close()
        # Ensure read-only files inside temp dir are writable before cleanup on Windows.
        for p in self.root.rglob("*"):
            try:
                os.chmod(p, 0o700)
            except OSError:
                pass
        self._tmp.cleanup()

    def _client(self, user_id: str | None = None) -> HttpTestClient:
        c = HttpTestClient(self.base_url, self.config.session_cookie_name)
        if user_id:
            c.login(user_id)
        return c

    def _get_base_car(self, client: HttpTestClient, car_id: str) -> dict:
        status, data, _ = client.json("GET", "/api/workbench/catalog")
        self.assertEqual(status, 200)
        for car in data["cars"]:
            if car["id"] == car_id:
                return copy.deepcopy(car)
        raise AssertionError(f"Car {car_id} not found")

    def _prepare_approved_low_risk_submission(
        self,
        contrib: HttpTestClient,
        reviewer: HttpTestClient,
        *,
        car_id: str = "synth-unverified-sedan-2026",
        keyword: str = "常规低风险修订",
        with_evidence: bool = False,
        tag: str,
    ) -> dict:
        car = self._get_base_car(contrib, car_id)
        car["keywords"].append(keyword)
        st, created, _ = contrib.json(
            "POST",
            "/api/workbench/submissions",
            json_body={
                "kind": "edit_car",
                "targetCarId": car_id,
                "title": f"低风险单 {tag}",
                "summaryNote": f"note {tag}",
                "carPayload": car,
            },
            idempotency_key=f"prep-c-{tag}",
        )
        self.assertEqual(st, 201, created)
        sub_id = created["id"]
        ver = created["version"]

        if with_evidence:
            st_ev, ev_data, _ = contrib.json(
                "POST",
                f"/api/workbench/submissions/{sub_id}/evidence",
                json_body={
                    "expectedVersion": ver,
                    "imageBase64": base64.b64encode(make_webp_bytes()).decode("ascii"),
                    "caption": f"证据图 {tag}",
                    "category": "spec-sheet",
                    "boundFieldPath": "price.note",
                    "autoAttach": True,
                },
                idempotency_key=f"prep-ev-{tag}",
            )
            self.assertEqual(st_ev, 201, ev_data)
            ver = ev_data["submissionVersion"]

        st_sub, submitted, _ = contrib.json(
            "POST",
            f"/api/workbench/submissions/{sub_id}/submit",
            json_body={"expectedVersion": ver},
            idempotency_key=f"prep-s-{tag}",
        )
        self.assertEqual(st_sub, 200, submitted)
        self.assertEqual(submitted["status"], "submitted")

        st_app, approved, _ = reviewer.json(
            "POST",
            f"/api/workbench/submissions/{sub_id}/review",
            json_body={
                "action": "approve_human",
                "reason": f"核对通过 {tag}",
                "expectedVersion": submitted["version"],
                "expectedCandidateSha256": submitted["frozenCandidateJsonSha256"],
            },
            idempotency_key=f"prep-a-{tag}",
        )
        self.assertEqual(st_app, 200, approved)
        self.assertEqual(approved["status"], "human_approved_low_risk_ready")
        return approved

    # ── 1. Full 10-item positive E2E lifecycle + P3 full sanitization ──────────

    def test_01_full_10_capability_positive_e2e_and_real_cli_gates(self) -> None:
        contrib = self._client()
        login_res = contrib.login("contrib_a")
        self.assertEqual(login_res["user"]["role"], "contributor")
        self.assertIn("HttpOnly", contrib.last_set_cookie or "")
        self.assertIn("SameSite=Strict", contrib.last_set_cookie or "")
        first_sid = contrib.session_cookie

        contrib.login("contrib_a")
        self.assertNotEqual(first_sid, contrib.session_cookie)
        old_client = HttpTestClient(self.base_url, self.config.session_cookie_name)
        old_client.session_cookie = first_sid
        st_old, _, _ = old_client.json("GET", "/api/workbench/catalog")
        self.assertEqual(st_old, 401)

        car = self._get_base_car(contrib, "synth-unverified-suv-2026")
        car["price"]["note"] = "2026年12月终端行情参考更新"
        car["keywords"].append("待核SUV别名")
        car["referenceLinks"].append({
            "label": "官方配置表",
            "url": "https://www.example.com/specs/synth-unverified-suv-2026",
            "type": "official-spec",
        })

        st, created, _ = contrib.json(
            "POST",
            "/api/workbench/submissions",
            json_body={
                "kind": "edit_car",
                "targetCarId": "synth-unverified-suv-2026",
                "title": "补充待核SUV价格备注、别名与配置表证据",
                "summaryNote": "依据官方参数页补充非安全信息与实拍图",
                "carPayload": car,
            },
            idempotency_key="create-1",
        )
        self.assertEqual(st, 201, created)
        sub_id = created["id"]
        self.assertEqual(created["status"], "draft")
        self.assertEqual(created["version"], 1)

        # Idempotent replay returns exact same submission without duplicating.
        st_replay, replayed, _ = contrib.json(
            "POST",
            "/api/workbench/submissions",
            json_body={
                "kind": "edit_car",
                "targetCarId": "synth-unverified-suv-2026",
                "title": "补充待核SUV价格备注、别名与配置表证据",
                "summaryNote": "依据官方参数页补充非安全信息与实拍图",
                "carPayload": car,
            },
            idempotency_key="create-1",
        )
        self.assertEqual(st_replay, 201)
        self.assertEqual(replayed["id"], sub_id)

        st_conflict, conflict_data, _ = contrib.json(
            "POST",
            "/api/workbench/submissions",
            json_body={
                "kind": "edit_car",
                "targetCarId": "synth-unverified-suv-2026",
                "title": "不同标题触发幂等冲突",
                "summaryNote": "x",
                "carPayload": car,
            },
            idempotency_key="create-1",
        )
        self.assertEqual(st_conflict, 400)
        self.assertEqual(conflict_data["error"]["code"], "IDEMPOTENCY_CONFLICT")

        # Upload JPEG with EXIF metadata (P2-2: requires expectedVersion + Idempotency-Key).
        raw_jpeg = make_jpeg_with_exif()
        st_ev, ev_data, _ = contrib.json(
            "POST",
            f"/api/workbench/submissions/{sub_id}/evidence",
            json_body={
                "expectedVersion": created["version"],
                "imageBase64": base64.b64encode(raw_jpeg).decode("ascii"),
                "caption": "2026款官网配置单截图",
                "category": "spec-sheet",
                "sourceNote": "官网参数页",
                "boundFieldPath": "price.note",
                "filenameHint": "Spec Sheet 01.jpg",
                "autoAttach": True,
            },
            idempotency_key="ev-upload-1",
        )
        self.assertEqual(st_ev, 201, ev_data)
        self.assertRegex(
            ev_data["canonicalUrl"],
            r"^/images/evidence/synth-unverified-suv-2026/ev-[0-9a-f]{16}\.webp$",
        )
        self.assertNotIn("spec-sheet-01", ev_data["canonicalUrl"].lower())
        self.assertFalse((self.repo_root / "public" / "images" / "evidence").exists())

        st_prev, prev_headers, prev_bytes = contrib.request("GET", ev_data["previewUrl"])
        self.assertEqual(st_prev, 200)
        self.assertEqual(prev_headers.get("content-type"), "image/webp")
        self.assertEqual(prev_headers.get("cache-control"), "no-store")
        self.assertEqual(prev_headers.get("x-content-type-options"), "nosniff")
        with Image.open(io.BytesIO(prev_bytes)) as img:
            self.assertEqual(img.format, "WEBP")
            self.assertEqual(len(img.getexif()), 0)
            self.assertEqual(img.size, (60, 80))

        st_sub, submitted, _ = contrib.json(
            "POST",
            f"/api/workbench/submissions/{sub_id}/submit",
            json_body={"expectedVersion": ev_data["submissionVersion"]},
            idempotency_key="submit-v1",
        )
        self.assertEqual(st_sub, 200, submitted)
        self.assertEqual(submitted["status"], "submitted")
        self.assertEqual(submitted["riskClass"], "low_risk_ready")
        self.assertEqual(submitted["blockingCodes"], [])

        reviewer = self._client("reviewer_a")
        st_q, queue_data, _ = reviewer.json("GET", "/api/workbench/submissions?status=submitted")
        self.assertEqual(st_q, 200)
        self.assertEqual(queue_data["total"], 1)

        st_ver, ver_err, _ = reviewer.json(
            "POST",
            f"/api/workbench/submissions/{sub_id}/review",
            json_body={
                "action": "request_changes",
                "reason": "请补充更明确报价月份",
                "expectedVersion": 999,
                "expectedCandidateSha256": submitted["frozenCandidateJsonSha256"],
            },
            idempotency_key="rev-wrong-ver",
        )
        self.assertEqual(st_ver, 409)
        self.assertEqual(ver_err["error"]["code"], "VERSION_CONFLICT")

        st_rc, rc_data, _ = reviewer.json(
            "POST",
            f"/api/workbench/submissions/{sub_id}/review",
            json_body={
                "action": "request_changes",
                "reason": "请补充更明确报价月份",
                "expectedVersion": submitted["version"],
                "expectedCandidateSha256": submitted["frozenCandidateJsonSha256"],
            },
            idempotency_key="rev-rc-1",
        )
        self.assertEqual(st_rc, 200, rc_data)
        self.assertEqual(rc_data["status"], "changes_requested")

        updated_car = copy.deepcopy(rc_data["carPayload"])
        updated_car["price"]["note"] = "2026年12月中旬终端优惠参考（已按审核意见补充月份）"
        st_upd, upd_data, _ = contrib.json(
            "PUT",
            f"/api/workbench/submissions/{sub_id}",
            json_body={"expectedVersion": rc_data["version"], "carPayload": updated_car},
            idempotency_key="upd-after-rc",
        )
        self.assertEqual(st_upd, 200, upd_data)

        st_resub, resub_data, _ = contrib.json(
            "POST",
            f"/api/workbench/submissions/{sub_id}/submit",
            json_body={"expectedVersion": upd_data["version"]},
            idempotency_key="resub-2",
        )
        self.assertEqual(st_resub, 200, resub_data)
        self.assertEqual(resub_data["status"], "submitted")

        st_app, app_data, _ = reviewer.json(
            "POST",
            f"/api/workbench/submissions/{sub_id}/review",
            json_body={
                "action": "approve_human",
                "reason": "已逐项核对官网参数与实拍图，信息准确",
                "expectedVersion": resub_data["version"],
                "expectedCandidateSha256": resub_data["frozenCandidateJsonSha256"],
            },
            idempotency_key="app-1",
        )
        self.assertEqual(st_app, 200, app_data)
        self.assertEqual(app_data["status"], "human_approved_low_risk_ready")

        st_exp, exp_data, _ = reviewer.json(
            "POST",
            f"/api/workbench/submissions/{sub_id}/export",
            json_body={"expectedVersion": app_data["version"]},
            idempotency_key="exp-1",
        )
        self.assertEqual(st_exp, 200, exp_data)
        self.assertEqual(exp_data["submission"]["status"], "exported_for_manual_pr")
        export_dir = Path(exp_data["exportPath"])
        self.assertTrue((export_dir / "src" / "data" / "cars.json").is_file())
        self.assertTrue((export_dir / ev_data["repoRelPath"]).is_file())
        self.assertTrue((export_dir / "MANUAL_PR_SUMMARY.json").is_file())
        self.assertTrue(exp_data["manualPrSummary"]["syntheticDemoOnly"])
        self.assertIn("syntheticDemoWarning", exp_data["manualPrSummary"])
        hr_summary = exp_data["manualPrSummary"]["humanReview"]
        self.assertNotIn("twoPersonVerified", hr_summary)
        self.assertEqual(hr_summary["identityVerificationMode"], "synthetic_demo_only")
        self.assertFalse(hr_summary["realIdentityTwoPersonVerified"])
        self.assertTrue(hr_summary["demoAccountSeparationVerified"])
        self.assertTrue((export_dir / "SYNTHETIC_DEMO_ONLY_NOTICE.txt").is_file())

        # P3: Strict sanitization check across OUTER DIR NAME, ALL RELATIVE PATHS, and ALL EXPORTED FILE CONTENTS!
        forbidden_tokens = (
            sub_id,
            "sub_",
            "evt_",
            ev_data["assetId"],
            "ev_",
            "staging",
            "boundFieldPath",
            "contrib_a",
            "reviewer_a",
        )
        self.assertTrue(export_dir.name.startswith("candidate-pkg-"))
        for tok in forbidden_tokens:
            self.assertNotIn(tok, export_dir.name, f"Export dir name leaked '{tok}'")
        for fp in export_dir.rglob("*"):
            rel = fp.relative_to(export_dir).as_posix()
            for tok in forbidden_tokens:
                self.assertNotIn(tok, rel, f"Relative path '{rel}' leaked '{tok}'")
            if fp.is_file() and fp.suffix == ".json":
                txt = fp.read_text(encoding="utf-8")
                for tok in forbidden_tokens:
                    self.assertNotIn(tok, txt, f"File '{rel}' leaked '{tok}'")

        # REAL CLI verification: copy exported files into isolated synthetic repo clone and run real validate_cars + catalog_guard!
        verify_clone = self.root / "verify_exported_clone"
        shutil.copytree(self.repo_root, verify_clone)
        shutil.copy2(export_dir / "src" / "data" / "cars.json", verify_clone / "src" / "data" / "cars.json")
        dest_ev = verify_clone / ev_data["repoRelPath"]
        dest_ev.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(export_dir / ev_data["repoRelPath"], dest_ev)

        val_proc = subprocess.run(
            [sys.executable, "-I", "-B", "-X", "utf8", "scripts/validate_cars.py"],
            cwd=str(verify_clone),
            capture_output=True,
            text=True,
            stdin=subprocess.DEVNULL,
            timeout=60,
        )
        self.assertEqual(val_proc.returncode, 0, val_proc.stderr)

        cmp_proc = subprocess.run(
            [sys.executable, "-I", "-B", "-X", "utf8", "scripts/catalog_guard.py", "compare", self.base_commit, "--json"],
            cwd=str(verify_clone),
            capture_output=True,
            text=True,
            stdin=subprocess.DEVNULL,
            timeout=60,
        )
        self.assertEqual(cmp_proc.returncode, 0, cmp_proc.stdout + cmp_proc.stderr)
        cmp_json = json.loads(cmp_proc.stdout)
        self.assertEqual(cmp_json["result"], "PASS")
        self.assertEqual([c for c in cmp_json["changes"] if c["block"]], [])

        st_aud, aud_data, _ = reviewer.json("GET", f"/api/workbench/submissions/{sub_id}/audit")
        self.assertEqual(st_aud, 200)
        self.assertTrue(aud_data["chainVerification"]["ok"])
        actions = [e["action"] for e in aud_data["events"]]
        self.assertEqual(
            actions,
            [
                "draft_created",
                "evidence_uploaded",
                "submitted",
                "request_changes",
                "draft_updated",
                "submitted",
                "approve_human",
                "exported_for_manual_pr",
            ],
        )
        offline_verify = verify_audit_chain(
            self.config.db_path, self.config.anchor_path, hmac_secret=self.service.hmac_secret
        )
        self.assertTrue(offline_verify["ok"], offline_verify)

        st_lo, _, _ = contrib.json("POST", "/api/workbench/auth/logout")
        self.assertEqual(st_lo, 200)
        st_after_lo, _, _ = contrib.json("GET", "/api/workbench/catalog")
        self.assertEqual(st_after_lo, 401)

    # ── 2. High-risk & strictest v1 hard-blocking (ZERO unlock path) ───────────

    def _create_submit_approve_and_verify_blocked(
        self,
        *,
        kind: str,
        target_car_id: str,
        car_payload: dict,
        expected_status: str,
        submission_mode: str = "standard",
        tag: str,
    ) -> dict:
        contrib = self._client("contrib_a")
        reviewer = self._client("reviewer_a")
        st, created, _ = contrib.json(
            "POST",
            "/api/workbench/submissions",
            json_body={
                "kind": kind,
                "targetCarId": target_car_id,
                "title": f"High risk test {tag}",
                "summaryNote": f"Testing {tag}",
                "carPayload": car_payload,
                "submissionMode": submission_mode,
            },
            idempotency_key=f"hr-create-{tag}",
        )
        self.assertEqual(st, 201, created)
        sub_id = created["id"]

        st_sub, submitted, _ = contrib.json(
            "POST",
            f"/api/workbench/submissions/{sub_id}/submit",
            json_body={"expectedVersion": created["version"]},
            idempotency_key=f"hr-sub-{tag}",
        )
        self.assertEqual(st_sub, 200, submitted)
        self.assertEqual(submitted["status"], "submitted", submitted.get("validationErrors"))

        st_app, approved, _ = reviewer.json(
            "POST",
            f"/api/workbench/submissions/{sub_id}/review",
            json_body={
                "action": "approve_human",
                "reason": f"人工复核内容通过 ({tag})",
                "expectedVersion": submitted["version"],
                "expectedCandidateSha256": submitted["frozenCandidateJsonSha256"],
            },
            idempotency_key=f"hr-app-{tag}",
        )
        self.assertEqual(st_app, 200, approved)
        self.assertEqual(approved["status"], expected_status, approved)

        st_exp, exp_err, _ = reviewer.json(
            "POST",
            f"/api/workbench/submissions/{sub_id}/export",
            json_body={"expectedVersion": approved["version"]},
            idempotency_key=f"hr-exp-{tag}",
        )
        self.assertEqual(st_exp, 409, exp_err)
        self.assertEqual(exp_err["error"]["code"], "HIGH_RISK_RELEASE_BLOCKED")
        self.assertIn("本机仅可导出已复核通过的低风险候选包", exp_err["error"]["message"])
        self.assertEqual(exp_err["error"]["details"]["status"], expected_status)
        return approved

    def test_02_all_high_risk_and_v1_paused_hard_blocks(self) -> None:
        contrib = self._client("contrib_a")

        v_car = self._get_base_car(contrib, "synth-verified-sedan-2026")
        v_car["hardware"]["airbags"]["note"] = "全系标配7气囊（含远端气囊核验修订）"
        approved_03c = self._create_submit_approve_and_verify_blocked(
            kind="edit_car",
            target_car_id="synth-verified-sedan-2026",
            car_payload=v_car,
            expected_status="human_approved_blocked_awaiting_03c",
            tag="verified-safety-03c",
        )
        self.assertIn("verified-safety-correction", approved_03c["eligible03cScopes"])

        v_car_price = self._get_base_car(contrib, "synth-verified-sedan-2026")
        v_car_price["price"]["note"] = "修改已核验车价格备注"
        self._create_submit_approve_and_verify_blocked(
            kind="edit_car",
            target_car_id="synth-verified-sedan-2026",
            car_payload=v_car_price,
            expected_status="human_approved_blocked_policy_redline",
            tag="verified-price-redline",
        )

        v_car_contrib = self._get_base_car(contrib, "synth-verified-sedan-2026")
        v_car_contrib["contributors"].append({"name": "@新增测试署名", "items": ["气囊复核"]})
        st_lock, lock_err, _ = contrib.json(
            "POST",
            "/api/workbench/submissions",
            json_body={
                "kind": "edit_car",
                "targetCarId": "synth-verified-sedan-2026",
                "title": "尝试修改署名",
                "summaryNote": "standard mode lock test",
                "carPayload": v_car_contrib,
            },
            idempotency_key="lock-contrib-std",
        )
        self.assertEqual(st_lock, 400)
        self.assertEqual(lock_err["error"]["code"], "LOCKED_FIELD")

        self._create_submit_approve_and_verify_blocked(
            kind="edit_car",
            target_car_id="synth-verified-sedan-2026",
            car_payload=v_car_contrib,
            expected_status="human_approved_blocked_policy_redline",
            submission_mode="high_risk_proposal",
            tag="contributors-redline",
        )

        v_car_status = self._get_base_car(contrib, "synth-verified-sedan-2026")
        v_car_status["verificationStatus"] = "unverified"
        v_car_status.pop("verifiedAt", None)
        v_car_status["groupAdvice"]["consensusLevel"] = "pending-review"
        self._create_submit_approve_and_verify_blocked(
            kind="edit_car",
            target_car_id="synth-verified-sedan-2026",
            car_payload=v_car_status,
            expected_status="human_approved_blocked_policy_redline",
            submission_mode="high_risk_proposal",
            tag="verification-status-redline",
        )

        u_car_safety = self._get_base_car(contrib, "synth-unverified-suv-2026")
        u_car_safety["hardware"]["airbags"]["note"] = "补充安全气囊说明"
        self._create_submit_approve_and_verify_blocked(
            kind="edit_car",
            target_car_id="synth-unverified-suv-2026",
            car_payload=u_car_safety,
            expected_status="human_approved_blocked_v1_paused",
            tag="unverified-safety-v1-paused",
        )

        new_car = build_new_unverified_car_payload("synth-new-ev-2027")
        self._create_submit_approve_and_verify_blocked(
            kind="new_car",
            target_car_id="synth-new-ev-2027",
            car_payload=new_car,
            expected_status="human_approved_blocked_v1_paused",
            tag="new-car-v1-paused",
        )

        u_car_report = self._get_base_car(contrib, "synth-unverified-sedan-2026")
        u_car_report["crashTests"].append({
            "agency": "C-IASI",
            "testYear": 2025,
            "protocolVersion": "2023版规程",
            "testedTrim": "2026款标准版",
            "summary": {
                "crashworthinessAndRepair": "G",
                "occupantSafety": "G",
                "pedestrianSafety": "G",
                "safetyAssist": "G",
            },
            "reportUrl": "https://www.ciasi.org.cn/products/show-990099.html",
        })
        st, error, _ = contrib.json("POST", "/api/workbench/submissions",
            json_body={"kind": "edit_car", "targetCarId": u_car_report["id"], "title": "report",
                       "carPayload": u_car_report, "submissionMode": "high_risk_proposal"},
            idempotency_key="new-report-locked")
        self.assertEqual(st, 400, error)
        self.assertEqual(error["error"]["code"], "LOCKED_FIELD")

    # ── 3. Snapshot drift -> stale_conflict ────────────────────────────────────

    def test_03_snapshot_drift_marks_stale_conflict_and_invalidates_approval(self) -> None:
        contrib = self._client("contrib_a")
        reviewer = self._client("reviewer_a")
        approved = self._prepare_approved_low_risk_submission(contrib, reviewer, tag="drift-head")

        advance_synthetic_repo_commit(self.repo_root, "drift-bump")
        st_exp, exp_err, _ = reviewer.json(
            "POST",
            f"/api/workbench/submissions/{approved['id']}/export",
            json_body={"expectedVersion": approved["version"]},
            idempotency_key="drift-exp-1",
        )
        self.assertEqual(st_exp, 409)
        self.assertEqual(exp_err["error"]["code"], "STALE_CONFLICT")

        st_get, after_drift, _ = reviewer.json("GET", f"/api/workbench/submissions/{approved['id']}")
        self.assertEqual(st_get, 200)
        self.assertEqual(after_drift["status"], "stale_conflict")
        self.assertIsNone(after_drift["humanApprovedBy"])

    def test_04_frozen_candidate_bytes_tamper_triggers_stale_conflict(self) -> None:
        contrib = self._client("contrib_a")
        reviewer = self._client("reviewer_a")
        approved = self._prepare_approved_low_risk_submission(contrib, reviewer, tag="tamper-raw")

        conn = sqlite3.connect(str(self.config.db_path))
        conn.execute(
            "UPDATE submissions SET frozen_candidate_raw_json = frozen_candidate_raw_json || ' ' WHERE id = ?",
            (approved["id"],),
        )
        conn.commit()
        conn.close()

        st_exp, exp_err, _ = reviewer.json(
            "POST",
            f"/api/workbench/submissions/{approved['id']}/export",
            json_body={"expectedVersion": approved["version"]},
            idempotency_key="tamper-e1",
        )
        self.assertEqual(st_exp, 409)
        self.assertEqual(exp_err["error"]["code"], "STALE_CONFLICT")

    # ── 4. Cross-submission anti-split ledger freeze ───────────────────────────

    def test_05_cross_submission_anti_split_quota_and_ledger_corruption_freeze(self) -> None:
        contrib = self._client("contrib_a")
        reviewer = self._client("reviewer_a")
        car_ids = [
            "synth-unverified-suv-2026",
            "synth-unverified-sedan-2026",
            "synth-unverified-mpv-2026",
        ]
        approved_subs = [
            self._prepare_approved_low_risk_submission(
                contrib, reviewer, car_id=cid, keyword=f"防拆单-{idx}", tag=f"split-{idx}"
            )
            for idx, cid in enumerate(car_ids)
        ]

        for idx in (0, 1):
            st_e, res_e, _ = reviewer.json(
                "POST",
                f"/api/workbench/submissions/{approved_subs[idx]['id']}/export",
                json_body={"expectedVersion": approved_subs[idx]["version"]},
                idempotency_key=f"split-e-{idx}",
            )
            self.assertEqual(st_e, 200, res_e)
            self.assertEqual(res_e["ledgerSnapshot"]["cumulativeTouchedCarCount"], idx + 1)

        st_3, err_3, _ = reviewer.json(
            "POST",
            f"/api/workbench/submissions/{approved_subs[2]['id']}/export",
            json_body={"expectedVersion": approved_subs[2]["version"]},
            idempotency_key="split-e-2",
        )
        self.assertEqual(st_3, 409)
        self.assertEqual(err_3["error"]["code"], "QUOTA_EXCEEDED")

        self.config.ledger_path.write_text('{"corrupted": true}', encoding="utf-8")
        st_corrupt, err_corrupt, _ = reviewer.json(
            "POST",
            f"/api/workbench/submissions/{approved_subs[2]['id']}/export",
            json_body={"expectedVersion": approved_subs[2]["version"]},
            idempotency_key="split-e-corrupt",
        )
        self.assertEqual(st_corrupt, 409)
        self.assertEqual(err_corrupt["error"]["code"], "LEDGER_FROZEN")

    # ── 5. Auth, RBAC, IDOR, Anti-Self-Review, CSRF, Origin & Kill Switch ──────

    def test_06_auth_rbac_idor_self_review_csrf_and_kill_switch(self) -> None:
        anon = self._client()
        for path in ("/api/workbench/catalog", "/api/workbench/submissions", "/api/workbench/audit"):
            st, data, _ = anon.json("GET", path)
            self.assertEqual(st, 401)
            self.assertEqual(data["error"]["code"], "UNAUTHENTICATED")

        contrib_a = self._client("contrib_a")
        contrib_b = self._client("contrib_b")
        reviewer_a = self._client("reviewer_a")
        reviewer_b = self._client("reviewer_b")

        car = self._get_base_car(contrib_a, "synth-unverified-suv-2026")
        car["keywords"].append("权限隔离测试")

        st_no_origin, d_no_origin, _ = contrib_a.json(
            "POST",
            "/api/workbench/submissions",
            json_body={"kind": "edit_car", "targetCarId": car["id"], "title": "t", "summaryNote": "n", "carPayload": car},
            origin=None,
            idempotency_key="csrf-1",
        )
        self.assertEqual(st_no_origin, 403)
        self.assertEqual(d_no_origin["error"]["code"], "ORIGIN_INVALID")

        st_evil_origin, d_evil, _ = contrib_a.json(
            "POST",
            "/api/workbench/submissions",
            json_body={"kind": "edit_car", "targetCarId": car["id"], "title": "t", "summaryNote": "n", "carPayload": car},
            origin="https://evil.example.com",
            idempotency_key="csrf-2",
        )
        self.assertEqual(st_evil_origin, 403)
        self.assertEqual(d_evil["error"]["code"], "ORIGIN_INVALID")

        st_no_csrf, d_no_csrf, _ = contrib_a.json(
            "POST",
            "/api/workbench/submissions",
            json_body={"kind": "edit_car", "targetCarId": car["id"], "title": "t", "summaryNote": "n", "carPayload": car},
            use_csrf=False,
            idempotency_key="csrf-3",
        )
        self.assertEqual(st_no_csrf, 403)
        self.assertEqual(d_no_csrf["error"]["code"], "CSRF_INVALID")

        st, created, _ = contrib_a.json(
            "POST",
            "/api/workbench/submissions",
            json_body={
                "kind": "edit_car",
                "targetCarId": car["id"],
                "title": "隔离与协作草稿",
                "summaryNote": "test",
                "carPayload": car,
                "collaboratorUserIds": ["reviewer_b"],
            },
            idempotency_key="idor-create-1",
        )
        self.assertEqual(st, 201)
        sub_id = created["id"]

        st_ev, ev, _ = contrib_a.json(
            "POST",
            f"/api/workbench/submissions/{sub_id}/evidence",
            json_body={
                "expectedVersion": created["version"],
                "imageBase64": base64.b64encode(make_webp_bytes()).decode("ascii"),
                "caption": "私有暂存证据",
                "category": "other",
            },
            idempotency_key="idor-ev-1",
        )
        self.assertEqual(st_ev, 201, ev)

        st_b_get, d_b_get, _ = contrib_b.json("GET", f"/api/workbench/submissions/{sub_id}")
        self.assertEqual(st_b_get, 403)
        self.assertEqual(d_b_get["error"]["code"], "IDOR_FORBIDDEN")

        st_b_list, d_b_list, _ = contrib_b.json("GET", "/api/workbench/submissions")
        self.assertEqual(st_b_list, 200)
        self.assertEqual(d_b_list["total"], 0)

        st_b_put, d_b_put, _ = contrib_b.json(
            "PUT",
            f"/api/workbench/submissions/{sub_id}",
            json_body={"expectedVersion": ev["submissionVersion"], "title": "hijack"},
            idempotency_key="idor-put",
        )
        self.assertEqual(st_b_put, 403)
        self.assertEqual(d_b_put["error"]["code"], "IDOR_FORBIDDEN")

        st_b_del, d_b_del, _ = contrib_b.json(
            "DELETE",
            f"/api/workbench/submissions/{sub_id}/evidence/{ev['assetId']}",
            json_body={"expectedVersion": ev["submissionVersion"]},
            idempotency_key="idor-del",
        )
        self.assertEqual(st_b_del, 403)
        self.assertEqual(d_b_del["error"]["code"], "IDOR_FORBIDDEN")

        st_b_prev, _, _ = contrib_b.request("GET", ev["previewUrl"])
        self.assertEqual(st_b_prev, 403)

        st_anon_prev, _, _ = anon.request("GET", ev["previewUrl"])
        self.assertEqual(st_anon_prev, 401)

        st_v_aud, _, _ = contrib_a.json("GET", "/api/workbench/audit")
        self.assertEqual(st_v_aud, 403)
        st_v_ks, _, _ = contrib_a.json("POST", "/api/workbench/admin/kill-switch", json_body={"enabled": False, "reason": "hack"})
        self.assertEqual(st_v_ks, 403)

        car2 = copy.deepcopy(car)
        car2["keywords"].append("协作者补充")
        car2["evidenceImages"] = [{"url": ev["canonicalUrl"], "caption": "私有暂存证据", "category": "other"}]
        st_co, co_data, _ = reviewer_b.json(
            "PUT",
            f"/api/workbench/submissions/{sub_id}",
            json_body={"expectedVersion": ev["submissionVersion"], "carPayload": car2},
            idempotency_key="co-edit-1",
        )
        self.assertEqual(st_co, 200, co_data)
        self.assertIn("reviewer_b", co_data["participantUserIds"])

        st_sub, submitted, _ = contrib_a.json(
            "POST",
            f"/api/workbench/submissions/{sub_id}/submit",
            json_body={"expectedVersion": co_data["version"]},
            idempotency_key="co-sub-1",
        )
        self.assertEqual(st_sub, 200, submitted)

        st_pr, d_pr, _ = reviewer_b.json(
            "POST",
            f"/api/workbench/submissions/{sub_id}/review",
            json_body={
                "action": "approve_human",
                "reason": "co-editor self-approve",
                "expectedVersion": submitted["version"],
                "expectedCandidateSha256": submitted["frozenCandidateJsonSha256"],
            },
            idempotency_key="pr-1",
        )
        self.assertEqual(st_pr, 403)
        self.assertEqual(d_pr["error"]["code"], "SELF_REVIEW_FORBIDDEN")

        admin_car = self._get_base_car(reviewer_a, "synth-unverified-sedan-2026")
        admin_car["keywords"].append("管理员自建草稿")
        _, a_created, _ = reviewer_a.json(
            "POST",
            "/api/workbench/submissions",
            json_body={
                "kind": "edit_car",
                "targetCarId": admin_car["id"],
                "title": "管理员自建",
                "summaryNote": "admin author",
                "carPayload": admin_car,
            },
            idempotency_key="admin-author-c1",
        )
        _, a_sub, _ = reviewer_a.json(
            "POST",
            f"/api/workbench/submissions/{a_created['id']}/submit",
            json_body={"expectedVersion": a_created["version"]},
            idempotency_key="admin-author-s1",
        )
        st_sr, d_sr, _ = reviewer_a.json(
            "POST",
            f"/api/workbench/submissions/{a_created['id']}/review",
            json_body={
                "action": "approve_human",
                "reason": "self approve",
                "expectedVersion": a_sub["version"],
                "expectedCandidateSha256": a_sub["frozenCandidateJsonSha256"],
            },
            idempotency_key="admin-author-r1",
        )
        self.assertEqual(st_sr, 403)
        self.assertEqual(d_sr["error"]["code"], "SELF_REVIEW_FORBIDDEN")

        st_ok, d_ok, _ = reviewer_b.json(
            "POST",
            f"/api/workbench/submissions/{a_created['id']}/review",
            json_body={
                "action": "approve_human",
                "reason": "双人异人审核通过",
                "expectedVersion": a_sub["version"],
                "expectedCandidateSha256": a_sub["frozenCandidateJsonSha256"],
            },
            idempotency_key="admin-author-r2",
        )
        self.assertEqual(st_ok, 200, d_ok)
        self.assertEqual(d_ok["status"], "human_approved_low_risk_ready")

        st_off, off_res, _ = reviewer_a.json(
            "POST",
            "/api/workbench/admin/kill-switch",
            json_body={"enabled": False, "reason": "紧急演练关闭"},
        )
        self.assertEqual(st_off, 200)
        self.assertFalse(off_res["enabled"])

        st_exp_off, d_exp_off, _ = reviewer_b.json(
            "POST",
            f"/api/workbench/submissions/{a_created['id']}/export",
            json_body={"expectedVersion": d_ok["version"]},
            idempotency_key="exp-when-off",
        )
        self.assertEqual(st_exp_off, 503)
        self.assertEqual(d_exp_off["error"]["code"], "WORKBENCH_DISABLED")

    # ── 6. Evidence, URL, Unknown-field & Path-injection negative tests ────────

    def test_07_evidence_url_schema_and_path_injection_defenses(self) -> None:
        contrib = self._client("contrib_a")
        base_car = self._get_base_car(contrib, "synth-unverified-suv-2026")

        bad_unknown = copy.deepcopy(base_car)
        bad_unknown["injectedField"] = "evil"
        st, d, _ = contrib.json(
            "POST",
            "/api/workbench/submissions",
            json_body={"kind": "edit_car", "targetCarId": base_car["id"], "title": "u", "summaryNote": "u", "carPayload": bad_unknown},
            idempotency_key="bad-unknown",
        )
        self.assertEqual(st, 400)
        self.assertEqual(d["error"]["code"], "UNKNOWN_FIELD")

        bad_cross_img = copy.deepcopy(base_car)
        bad_cross_img["imageUrl"] = "/images/cars/synth-verified-sedan-2026.webp"
        st, d, _ = contrib.json(
            "POST",
            "/api/workbench/submissions",
            json_body={"kind": "edit_car", "targetCarId": base_car["id"], "title": "c", "summaryNote": "c", "carPayload": bad_cross_img},
            idempotency_key="bad-cross-1",
        )
        self.assertEqual(st, 400)
        self.assertEqual(d["error"]["code"], "CROSS_CAR_PATH")

        bad_cross_ev = copy.deepcopy(base_car)
        bad_cross_ev["evidenceImages"] = [{"url": "/images/evidence/other-car/a.webp", "caption": "x"}]
        st, d, _ = contrib.json(
            "POST",
            "/api/workbench/submissions",
            json_body={"kind": "edit_car", "targetCarId": base_car["id"], "title": "c2", "summaryNote": "c2", "carPayload": bad_cross_ev},
            idempotency_key="bad-cross-2",
        )
        self.assertEqual(st, 400)
        self.assertEqual(d["error"]["code"], "CROSS_CAR_PATH")

        bad_vat = copy.deepcopy(base_car)
        bad_vat["verifiedAt"] = "2026-12-14"
        st, d, _ = contrib.json(
            "POST",
            "/api/workbench/submissions",
            json_body={"kind": "edit_car", "targetCarId": base_car["id"], "title": "v", "summaryNote": "v", "carPayload": bad_vat},
            idempotency_key="bad-vat",
        )
        self.assertEqual(st, 400)
        self.assertEqual(d["error"]["code"], "LOCKED_FIELD")

        malicious_urls = [
            "http://www.example.com/spec/1",
            "javascript:alert(1)",
            "data:text/html,<script>alert(1)</script>",
            "file:///etc/passwd",
            "https://user:pass@www.example.com/spec/1",
            "https://127.0.0.1/spec/1",
            "https://10.0.0.5/spec/1",
            "https://169.254.169.254/latest/meta-data",
            "https://[::1]/spec/1",
            "https://localhost/spec/1",
            "https://internal.local/spec/1",
            "https://www.example.com:8443/spec/1",
            "https://www.example.com/",
            "https://www.example.com/spec/1?token=secret123",
        ]
        for idx, bad_url in enumerate(malicious_urls):
            bad_car = copy.deepcopy(base_car)
            bad_car["referenceLinks"] = [{"label": "bad", "url": bad_url, "type": "other"}]
            st, d, _ = contrib.json(
                "POST",
                "/api/workbench/submissions",
                json_body={"kind": "edit_car", "targetCarId": base_car["id"], "title": f"url-{idx}", "summaryNote": "x", "carPayload": bad_car},
                idempotency_key=f"bad-url-{idx}",
            )
            self.assertEqual(st, 400, f"Expected 400 for {bad_url}, got {st} {d}")
            self.assertEqual(d["error"]["code"], "INVALID_URL")

        st, created, _ = contrib.json(
            "POST",
            "/api/workbench/submissions",
            json_body={"kind": "edit_car", "targetCarId": base_car["id"], "title": "img tests", "summaryNote": "x", "carPayload": base_car},
            idempotency_key="img-neg-draft",
        )
        self.assertEqual(st, 201)
        sub_id = created["id"]
        ver = created["version"]

        st, d, _ = contrib.json(
            "POST",
            f"/api/workbench/submissions/{sub_id}/evidence",
            json_body={
                "expectedVersion": ver,
                "imageBase64": base64.b64encode(b"<svg onload=alert(1)></svg>").decode("ascii"),
                "caption": "forged",
                "category": "other",
            },
            idempotency_key="img-forged",
        )
        self.assertEqual(st, 400)
        self.assertEqual(d["error"]["code"], "INVALID_IMAGE")

        st, d, _ = contrib.json(
            "POST",
            f"/api/workbench/submissions/{sub_id}/evidence",
            json_body={
                "expectedVersion": ver,
                "imageBase64": base64.b64encode(b"\xff\xd8\xff\xe0CORRUPT_JPEG_DATA_1234567890").decode("ascii"),
                "caption": "corrupt",
                "category": "other",
            },
            idempotency_key="img-corrupt",
        )
        self.assertEqual(st, 400)
        self.assertEqual(d["error"]["code"], "INVALID_IMAGE")

        st, d, _ = contrib.json(
            "POST",
            f"/api/workbench/submissions/{sub_id}/evidence",
            json_body={
                "expectedVersion": ver,
                "imageBase64": base64.b64encode(make_animated_webp_bytes()).decode("ascii"),
                "caption": "anim",
                "category": "other",
            },
            idempotency_key="img-anim",
        )
        self.assertEqual(st, 400)
        self.assertEqual(d["error"]["code"], "INVALID_IMAGE")

        huge_buf = io.BytesIO()
        Image.new("RGB", (4200, 16), (0, 0, 0)).save(huge_buf, format="PNG")
        st, d, _ = contrib.json(
            "POST",
            f"/api/workbench/submissions/{sub_id}/evidence",
            json_body={
                "expectedVersion": ver,
                "imageBase64": base64.b64encode(huge_buf.getvalue()).decode("ascii"),
                "caption": "huge",
                "category": "other",
            },
            idempotency_key="img-huge",
        )
        self.assertEqual(st, 400)
        self.assertEqual(d["error"]["code"], "IMAGE_DIMENSIONS_EXCEEDED")

        for idx, bad_hint in enumerate(("../../evil.webp", "sub/dir.png", "a\\b.jpg")):
            st, d, _ = contrib.json(
                "POST",
                f"/api/workbench/submissions/{sub_id}/evidence",
                json_body={
                    "expectedVersion": ver,
                    "imageBase64": base64.b64encode(make_webp_bytes()).decode("ascii"),
                    "caption": "trav",
                    "category": "other",
                    "filenameHint": bad_hint,
                },
                idempotency_key=f"img-trav-{idx}",
            )
            self.assertEqual(st, 400, f"Expected 400 for {bad_hint}")
            self.assertEqual(d["error"]["code"], "PATH_TRAVERSAL")

    # ── 7. Audit chain DB triggers & tamper/recompute/truncation detection ─────

    def test_08_audit_append_only_triggers_and_tamper_detection(self) -> None:
        contrib = self._client("contrib_a")
        car = self._get_base_car(contrib, "synth-unverified-suv-2026")
        car["keywords"].append("审计链测试")
        _, created, _ = contrib.json(
            "POST",
            "/api/workbench/submissions",
            json_body={"kind": "edit_car", "targetCarId": car["id"], "title": "audit test", "summaryNote": "x", "carPayload": car},
            idempotency_key="aud-c1",
        )
        _, submitted, _ = contrib.json(
            "POST",
            f"/api/workbench/submissions/{created['id']}/submit",
            json_body={"expectedVersion": created["version"]},
            idempotency_key="aud-s1",
        )
        self.assertEqual(submitted["status"], "submitted")

        res_ok = verify_audit_chain(self.config.db_path, self.config.anchor_path, hmac_secret=self.service.hmac_secret)
        self.assertTrue(res_ok["ok"], res_ok)
        self.assertEqual(res_ok["eventCount"], 2)

        conn = sqlite3.connect(str(self.config.db_path))
        try:
            with self.assertRaises(sqlite3.DatabaseError) as ctx_upd:
                conn.execute("UPDATE review_events SET reason = 'tampered' WHERE seq = 1")
            self.assertIn("AUDIT_APPEND_ONLY_UPDATE_FORBIDDEN", str(ctx_upd.exception))

            with self.assertRaises(sqlite3.DatabaseError) as ctx_del:
                conn.execute("DELETE FROM review_events WHERE seq = 1")
            self.assertIn("AUDIT_APPEND_ONLY_DELETE_FORBIDDEN", str(ctx_del.exception))

            conn.execute("DROP TRIGGER trg_review_events_no_update")
            conn.execute("DROP TRIGGER trg_review_events_no_delete")
            conn.execute("UPDATE review_events SET reason = 'forged-reason' WHERE seq = 1")
            conn.commit()
        finally:
            conn.close()

        res_tampered = verify_audit_chain(
            self.config.db_path, self.config.anchor_path, hmac_secret=self.service.hmac_secret
        )
        self.assertFalse(res_tampered["ok"])
        joined = " | ".join(res_tampered["errors"])
        self.assertIn("Missing append-only trigger", joined)
        self.assertIn("Event hash mismatch", joined)

        # Full chain recomputation in DB MUST still fail against external anchor!
        conn = sqlite3.connect(str(self.config.db_path))
        conn.row_factory = sqlite3.Row
        try:
            rows = conn.execute("SELECT * FROM review_events ORDER BY seq ASC").fetchall()
            prev = "0" * 64
            for r in rows:
                new_h = compute_event_hash(
                    seq=int(r["seq"]),
                    event_id=str(r["event_id"]),
                    submission_id=r["submission_id"],
                    actor_id=str(r["actor_id"]),
                    actor_role=str(r["actor_role"]),
                    action=str(r["action"]),
                    from_status=r["from_status"],
                    to_status=r["to_status"],
                    reason=str(r["reason"]),
                    base_commit=str(r["base_commit"]),
                    candidate_json_sha256=r["candidate_json_sha256"],
                    diff_sha256=r["diff_sha256"],
                    risk_class=r["risk_class"],
                    submission_version=r["submission_version"],
                    metadata_json=str(r["metadata_json"]),
                    created_at=str(r["created_at"]),
                    prev_hash=prev,
                )
                conn.execute(
                    "UPDATE review_events SET prev_hash = ?, event_hash = ? WHERE seq = ?",
                    (prev, new_h, int(r["seq"])),
                )
                prev = new_h
            conn.commit()
        finally:
            conn.close()

        res_recomputed = verify_audit_chain(
            self.config.db_path, self.config.anchor_path, hmac_secret=self.service.hmac_secret
        )
        self.assertFalse(res_recomputed["ok"])
        self.assertIn("Anchor hash mismatch", " | ".join(res_recomputed["errors"]))

        conn = sqlite3.connect(str(self.config.db_path))
        try:
            conn.execute("DELETE FROM review_events WHERE seq = 2")
            conn.commit()
        finally:
            conn.close()
        res_trunc = verify_audit_chain(
            self.config.db_path, self.config.anchor_path, hmac_secret=self.service.hmac_secret
        )
        self.assertFalse(res_trunc["ok"])
        self.assertIn("truncation/divergence", " | ".join(res_trunc["errors"]))

    # ── 8. Production cookie attributes & default fail-closed ──────────────────

    def test_09_production_cookie_mode_and_default_fail_closed(self) -> None:
        runtime2 = self.root / "runtime_prod_cookie"
        cfg2 = WorkbenchConfig(
            repo_root=self.repo_root,
            runtime_dir=runtime2,
            base_commit=self.base_commit,
            default_enabled=False,
            production_cookies=True,
            synthetic_demo_mode=True,
        )
        svc2 = WorkbenchService(cfg2)
        self.assertFalse(svc2.is_enabled())
        srv2 = create_workbench_server(svc2, host="127.0.0.1", port=0)
        t2 = threading.Thread(target=srv2.serve_forever, daemon=True)
        t2.start()
        try:
            url2 = f"http://127.0.0.1:{srv2.server_address[1]}"
            cli2 = HttpTestClient(url2, cookie_name="__Host-safecar_wb_sid")
            cli2.login("reviewer_a")
            self.assertIn("__Host-safecar_wb_sid=", cli2.last_set_cookie or "")
            self.assertIn("Secure", cli2.last_set_cookie or "")
            self.assertIn("HttpOnly", cli2.last_set_cookie or "")
            self.assertIn("SameSite=Strict", cli2.last_set_cookie or "")

            st_h, health, _ = cli2.json("GET", "/api/workbench/health")
            self.assertEqual(st_h, 200)
            self.assertFalse(health["enabled"])

            car = self._get_base_car(cli2, "synth-unverified-suv-2026")
            st_w, err_w, _ = cli2.json(
                "POST",
                "/api/workbench/submissions",
                json_body={"kind": "edit_car", "targetCarId": car["id"], "title": "x", "summaryNote": "y", "carPayload": car},
                idempotency_key="fail-closed-1",
            )
            self.assertEqual(st_w, 503)
            self.assertEqual(err_w["error"]["code"], "WORKBENCH_DISABLED")
        finally:
            srv2.shutdown()
            srv2.server_close()
            t2.join(timeout=5)
            svc2.close()

    def test_10_validation_failed_and_human_rejected_states(self) -> None:
        contrib = self._client("contrib_a")
        reviewer = self._client("reviewer_a")
        car = self._get_base_car(contrib, "synth-unverified-sedan-2026")
        car["price"]["msrpMin"] = 30.0
        car["price"]["msrpMax"] = 10.0
        st, created, _ = contrib.json(
            "POST",
            "/api/workbench/submissions",
            json_body={
                "kind": "edit_car",
                "targetCarId": car["id"],
                "title": "异常价格区间校验测试",
                "summaryNote": "validation_failed test",
                "carPayload": car,
            },
            idempotency_key="valfail-c1",
        )
        self.assertEqual(st, 201)
        sub_id = created["id"]

        st_sub, val_failed, _ = contrib.json(
            "POST",
            f"/api/workbench/submissions/{sub_id}/submit",
            json_body={"expectedVersion": created["version"]},
            idempotency_key="valfail-s1",
        )
        self.assertEqual(st_sub, 200)
        self.assertEqual(val_failed["status"], "validation_failed")
        self.assertTrue(len(val_failed["validationErrors"]) >= 1)

        car["price"]["msrpMin"] = 11.5
        car["price"]["msrpMax"] = 14.5
        st_upd, upd, _ = contrib.json(
            "PUT",
            f"/api/workbench/submissions/{sub_id}",
            json_body={"expectedVersion": val_failed["version"], "carPayload": car},
            idempotency_key="valfail-u1",
        )
        self.assertEqual(st_upd, 200)
        self.assertEqual(upd["status"], "draft")
        self.assertIsNone(upd["frozenDiffSha256"])
        self.assertIsNone(upd["riskClass"])
        self.assertEqual(upd["validationErrors"], [])

        st_s2, sub2, _ = contrib.json(
            "POST",
            f"/api/workbench/submissions/{sub_id}/submit",
            json_body={"expectedVersion": upd["version"]},
            idempotency_key="valfail-s2",
        )
        self.assertEqual(st_s2, 200)
        self.assertEqual(sub2["status"], "submitted")

        st_rej, rej, _ = reviewer.json(
            "POST",
            f"/api/workbench/submissions/{sub_id}/review",
            json_body={
                "action": "reject",
                "reason": "证据来源不足，予以驳回",
                "expectedVersion": sub2["version"],
                "expectedCandidateSha256": sub2["frozenCandidateJsonSha256"],
            },
            idempotency_key="valfail-rej",
        )
        self.assertEqual(st_rej, 200)
        self.assertEqual(rej["status"], "human_rejected")

        st_exp, err_exp, _ = reviewer.json(
            "POST",
            f"/api/workbench/submissions/{sub_id}/export",
            json_body={"expectedVersion": rej["version"]},
            idempotency_key="valfail-exp",
        )
        self.assertEqual(st_exp, 409)
        self.assertEqual(err_exp["error"]["code"], "INVALID_STATE")

    # ── P1-1: Persistent stable key across restarts & missing ledger/key freeze ─

    def test_11_p1_1_restart_preserves_ledger_and_missing_ledger_or_key_freezes(self) -> None:
        rt_persist = self.root / "rt_p1_1_persist"
        cfg1 = WorkbenchConfig(
            repo_root=self.repo_root,
            runtime_dir=rt_persist,
            base_commit=self.base_commit,
            default_enabled=True,
            synthetic_demo_mode=True,
            max_cumulative_exported_cars=5,
        )
        svc1 = WorkbenchService(cfg1)
        try:
            self.assertTrue(cfg1.secret_key_path.is_file())
            contrib_s = svc1.auth.login_local("contrib_a")
            reviewer_s = svc1.auth.login_local("reviewer_a")
            base_cars = svc1.list_base_catalog(contrib_s)["cars"]
            car1 = copy.deepcopy(next(c for c in base_cars if c["id"] == "synth-unverified-suv-2026"))
            car1["keywords"].append("重启保留1")
            d1 = svc1.create_submission(
                contrib_s, kind="edit_car", target_car_id=car1["id"], title="r1", summary_note="n",
                car_payload=car1, idempotency_key="p11-c1",
            )
            s1 = svc1.submit_submission(contrib_s, submission_id=d1["id"], expected_version=d1["version"], idempotency_key="p11-s1")
            a1 = svc1.review_submission(
                reviewer_s, submission_id=d1["id"], action="approve_human", reason="ok",
                expected_version=s1["version"], expected_candidate_sha256=s1["frozenCandidateJsonSha256"], idempotency_key="p11-a1",
            )
            e1 = svc1.export_submission(reviewer_s, submission_id=d1["id"], expected_version=a1["version"], idempotency_key="p11-e1")
            self.assertEqual(e1["ledgerSnapshot"]["exportCount"], 1)
        finally:
            svc1.close()

        # Restart a brand-new WorkbenchService on the same runtime_dir with default config (hmac_secret=None)!
        svc2 = WorkbenchService(cfg1)
        try:
            contrib_s2 = svc2.auth.login_local("contrib_a")
            reviewer_s2 = svc2.auth.login_local("reviewer_a")
            base_cars2 = svc2.list_base_catalog(contrib_s2)["cars"]
            car2 = copy.deepcopy(next(c for c in base_cars2 if c["id"] == "synth-unverified-sedan-2026"))
            car2["keywords"].append("重启保留2")
            d2 = svc2.create_submission(
                contrib_s2, kind="edit_car", target_car_id=car2["id"], title="r2", summary_note="n",
                car_payload=car2, idempotency_key="p11-c2",
            )
            s2 = svc2.submit_submission(contrib_s2, submission_id=d2["id"], expected_version=d2["version"], idempotency_key="p11-s2")
            a2 = svc2.review_submission(
                reviewer_s2, submission_id=d2["id"], action="approve_human", reason="ok",
                expected_version=s2["version"], expected_candidate_sha256=s2["frozenCandidateJsonSha256"], idempotency_key="p11-a2",
            )
            # Export after restart succeeds and preserves cumulative count == 2 (NOT LEDGER_FROZEN, NOT reset)!
            e2 = svc2.export_submission(reviewer_s2, submission_id=d2["id"], expected_version=a2["version"], idempotency_key="p11-e2")
            self.assertEqual(e2["ledgerSnapshot"]["exportCount"], 2)
            self.assertEqual(e2["ledgerSnapshot"]["cumulativeTouchedCarCount"], 2)

            # Prepare a 3rd approved submission to test DB-restore-without-ledger/key freeze!
            car3 = copy.deepcopy(next(c for c in base_cars2 if c["id"] == "synth-unverified-mpv-2026"))
            car3["keywords"].append("缺账本冻结")
            d3 = svc2.create_submission(
                contrib_s2, kind="edit_car", target_car_id=car3["id"], title="r3", summary_note="n",
                car_payload=car3, idempotency_key="p11-c3",
            )
            s3 = svc2.submit_submission(contrib_s2, submission_id=d3["id"], expected_version=d3["version"], idempotency_key="p11-s3")
            a3 = svc2.review_submission(
                reviewer_s2, submission_id=d3["id"], action="approve_human", reason="ok",
                expected_version=s3["version"], expected_candidate_sha256=s3["frozenCandidateJsonSha256"], idempotency_key="p11-a3",
            )
        finally:
            svc2.close()

        # Restore ONLY DB + anchor + key (MISSING release_ledger.json) -> MUST freeze with LEDGER_FROZEN (never zero/recreate)!
        rt_missing_ledger = self.root / "rt_p1_1_no_ledger"
        rt_missing_ledger.mkdir(parents=True)
        shutil.copy2(cfg1.db_path, rt_missing_ledger / "workbench.sqlite3")
        shutil.copy2(cfg1.anchor_path, rt_missing_ledger / "audit_anchor.json")
        shutil.copy2(cfg1.secret_key_path, rt_missing_ledger / ".workbench_hmac.key")
        cfg_nl = WorkbenchConfig(
            repo_root=self.repo_root,
            runtime_dir=rt_missing_ledger,
            base_commit=self.base_commit,
            default_enabled=True,
            synthetic_demo_mode=True,
        )
        svc_nl = WorkbenchService(cfg_nl)
        try:
            self.assertFalse(cfg_nl.ledger_path.exists(), "Must NOT recreate empty ledger when DB has prior exports")
            rev_nl = svc_nl.auth.login_local("reviewer_a")
            with self.assertRaises(WorkbenchError) as ctx:
                svc_nl.export_submission(rev_nl, submission_id=a3["id"], expected_version=a3["version"], idempotency_key="nl-e")
            self.assertEqual(ctx.exception.code, "LEDGER_FROZEN")
        finally:
            svc_nl.close()

        # Restore ONLY DB + ledger (MISSING .workbench_hmac.key) -> MUST freeze with LEDGER_FROZEN (never recreate key)!
        rt_missing_key = self.root / "rt_p1_1_no_key"
        rt_missing_key.mkdir(parents=True)
        shutil.copy2(cfg1.db_path, rt_missing_key / "workbench.sqlite3")
        shutil.copy2(cfg1.ledger_path, rt_missing_key / "release_ledger.json")
        cfg_nk = WorkbenchConfig(
            repo_root=self.repo_root,
            runtime_dir=rt_missing_key,
            base_commit=self.base_commit,
            default_enabled=True,
            synthetic_demo_mode=True,
        )
        svc_nk = WorkbenchService(cfg_nk)
        try:
            self.assertFalse(cfg_nk.secret_key_path.exists(), "Must NOT recreate HMAC key for non-empty DB")
            rev_nk = svc_nk.auth.login_local("reviewer_a")
            with self.assertRaises(WorkbenchError) as ctx:
                svc_nk.export_submission(rev_nk, submission_id=a3["id"], expected_version=a3["version"], idempotency_key="nk-e")
            self.assertEqual(ctx.exception.code, "LEDGER_FROZEN")
        finally:
            svc_nk.close()

    # ── P1-2: Single-field frozen snapshot tamper regression (all 5 fields!) ───

    def test_12_p1_2_single_field_snapshot_tamper_regression(self) -> None:
        contrib = self._client("contrib_a")
        reviewer = self._client("reviewer_a")
        tamper_cases = [
            ("diff_payload", "UPDATE submissions SET frozen_diff_json = ? WHERE id = ?", '{"changes":[],"structuralDiffs":[],"blockingCodes":[]}'),
            ("images_manifest", "UPDATE submissions SET frozen_images_manifest_json = ? WHERE id = ?", "[]"),
            ("base_raw_sha", "UPDATE submissions SET frozen_base_raw_sha256 = ? WHERE id = ?", "f" * 64),
            ("target_car_sha", "UPDATE submissions SET frozen_target_car_sha256 = ? WHERE id = ?", "e" * 64),
            ("evidence_bindings", "UPDATE submissions SET frozen_evidence_bindings_json = ? WHERE id = ?", "[]"),
        ]

        exports_before = set(self.config.export_dir.iterdir())
        for idx, (label, sql, bad_val) in enumerate(tamper_cases):
            approved = self._prepare_approved_low_risk_submission(
                contrib,
                reviewer,
                car_id="synth-unverified-sedan-2026",
                keyword=f"单字段篡改-{label}",
                with_evidence=(label == "evidence_bindings"),
                tag=f"p12-{idx}-{label}",
            )
            conn = sqlite3.connect(str(self.config.db_path))
            conn.execute(sql, (bad_val, approved["id"]))
            conn.commit()
            conn.close()

            st_exp, err, _ = reviewer.json(
                "POST",
                f"/api/workbench/submissions/{approved['id']}/export",
                json_body={"expectedVersion": approved["version"]},
                idempotency_key=f"p12-exp-{label}",
            )
            self.assertEqual(st_exp, 409, f"{label} expected 409, got {st_exp} {err}")
            self.assertEqual(err["error"]["code"], "STALE_CONFLICT", f"{label} got {err}")

            st_get, after, _ = reviewer.json("GET", f"/api/workbench/submissions/{approved['id']}")
            self.assertEqual(st_get, 200)
            self.assertEqual(after["status"], "stale_conflict", f"{label} did not transition to stale_conflict")
            self.assertIsNone(after["humanApprovedBy"], f"{label} did not clear prior human approval")

        exports_after = set(self.config.export_dir.iterdir())
        self.assertEqual(exports_before, exports_after, "Tampered snapshot must NEVER produce an export bundle")

    # ── P1-3: demo_local restricted to loopback synthetic_demo_mode ────────────

    def test_13_p1_3_demo_identity_forbidden_outside_synthetic_mode(self) -> None:
        # (A) Non-synthetic mode: demo_local login forbidden & export forbidden!
        rt_prod = self.root / "rt_p1_3_nonsynth"
        cfg_prod = WorkbenchConfig(
            repo_root=self.repo_root,
            runtime_dir=rt_prod,
            base_commit=self.base_commit,
            default_enabled=True,
            synthetic_demo_mode=False,
        )
        svc_prod = WorkbenchService(cfg_prod)
        try:
            with self.assertRaises(WorkbenchError) as ctx_login:
                svc_prod.auth.login_local("contrib_a")
            self.assertEqual(ctx_login.exception.code, "DEMO_AUTH_DISABLED")
            self.assertEqual(svc_prod.auth.list_local_accounts(), [])

            # Even if a demo_local session existed, exporting real candidate bundle MUST fail with DEMO_IDENTITY_EXPORT_FORBIDDEN!
            demo_contrib = svc_prod.auth.create_external_session("contrib_a")
            demo_reviewer = svc_prod.auth.create_external_session("reviewer_a")
            car = copy.deepcopy(next(c for c in svc_prod.list_base_catalog(demo_contrib)["cars"] if c["id"] == "synth-unverified-sedan-2026"))
            car["keywords"].append("非合成禁导出")
            d = svc_prod.create_submission(
                demo_contrib, kind="edit_car", target_car_id=car["id"], title="t", summary_note="n",
                car_payload=car, idempotency_key="p13-c",
            )
            s = svc_prod.submit_submission(demo_contrib, submission_id=d["id"], expected_version=d["version"], idempotency_key="p13-s")
            a = svc_prod.review_submission(
                demo_reviewer, submission_id=d["id"], action="approve_human", reason="ok",
                expected_version=s["version"], expected_candidate_sha256=s["frozenCandidateJsonSha256"], idempotency_key="p13-a",
            )
            with self.assertRaises(WorkbenchError) as ctx_exp:
                svc_prod.export_submission(demo_reviewer, submission_id=d["id"], expected_version=a["version"], idempotency_key="p13-e")
            self.assertEqual(ctx_exp.exception.status_code, 403)
            self.assertEqual(ctx_exp.exception.code, "DEMO_IDENTITY_EXPORT_FORBIDDEN")
        finally:
            svc_prod.close()

        # (B) Non-loopback bind_host rejects demo_local even when synthetic_demo_mode=True!
        rt_nonloop = self.root / "rt_p1_3_nonloop"
        cfg_nonloop = WorkbenchConfig(
            repo_root=self.repo_root,
            runtime_dir=rt_nonloop,
            base_commit=self.base_commit,
            default_enabled=True,
            bind_host="0.0.0.0",
            synthetic_demo_mode=True,
        )
        svc_nl = WorkbenchService(cfg_nonloop)
        try:
            with self.assertRaises(WorkbenchError) as ctx_nl:
                svc_nl.auth.login_local("contrib_a")
            self.assertEqual(ctx_nl.exception.code, "DEMO_AUTH_DISABLED")
        finally:
            svc_nl.close()

    # ── P1-4: Reserve-first export commit failure recovery + path guards ───────

    def test_14_p1_4_export_commit_failure_recovery_and_path_symlink_guards(self) -> None:
        contrib = self._client("contrib_a")
        reviewer = self._client("reviewer_a")
        approved = self._prepare_approved_low_risk_submission(contrib, reviewer, tag="p14-commit-fail")

        # Inject deterministic failure right before SQLite commit!
        def fail_once():
            raise RuntimeError("Simulated DB commit failure")

        self.service._test_hook_before_export_commit = fail_once
        try:
            st_fail, _, _ = reviewer.json(
                "POST",
                f"/api/workbench/submissions/{approved['id']}/export",
                json_body={"expectedVersion": approved["version"]},
                idempotency_key="p14-exp-attempt-1",
            )
            self.assertEqual(st_fail, 500)
        finally:
            self.service._test_hook_before_export_commit = None

        # ZERO visible export directories, ledger count == 0, status still human_approved_low_risk_ready!
        self.assertEqual(list(self.config.export_dir.iterdir()), [])
        ledger_after_fail = json.loads(self.config.ledger_path.read_text(encoding="utf-8"))
        self.assertEqual(ledger_after_fail["exportCount"], 0)
        self.assertEqual(ledger_after_fail["pendingReservations"], {})
        st_chk, chk_sub, _ = reviewer.json("GET", f"/api/workbench/submissions/{approved['id']}")
        self.assertEqual(st_chk, 200)
        self.assertEqual(chk_sub["status"], "human_approved_low_risk_ready")

        # Retry cleanly -> EXACTLY 1 visible export dir and EXACTLY 1 ledger exportCount!
        st_ok, exp_ok, _ = reviewer.json(
            "POST",
            f"/api/workbench/submissions/{approved['id']}/export",
            json_body={"expectedVersion": approved["version"]},
            idempotency_key="p14-exp-attempt-2",
        )
        self.assertEqual(st_ok, 200, exp_ok)
        visible_dirs = [p for p in self.config.export_dir.iterdir() if p.is_dir()]
        self.assertEqual(len(visible_dirs), 1)
        ledger_after_ok = json.loads(self.config.ledger_path.read_text(encoding="utf-8"))
        self.assertEqual(ledger_after_ok["exportCount"], 1)
        self.assertEqual(ledger_after_ok["pendingReservations"], {})

        # Reject staging_dir or export_dir inside repo_root!
        with self.assertRaises(WorkbenchError) as ctx_in_repo:
            WorkbenchConfig(
                repo_root=self.repo_root,
                runtime_dir=self.root / "rt_ok_path",
                export_dir_override=self.repo_root / "exports_inside_repo",
                base_commit=self.base_commit,
            )
        self.assertEqual(ctx_in_repo.exception.code, "UNSAFE_PATH")

        # Reject Windows junction / symlink as export_dir!
        real_target = self.root / "real_export_target"
        real_target.mkdir()
        link_export = self.root / "link_export_dir"
        link_created = False
        try:
            if os.name == "nt":
                proc = subprocess.run(
                    ["cmd", "/c", "mklink", "/J", str(link_export), str(real_target)],
                    capture_output=True, stdin=subprocess.DEVNULL, timeout=15,
                )
                link_created = proc.returncode == 0
            else:
                os.symlink(real_target, link_export)
                link_created = True
        except OSError:
            link_created = False
        if link_created:
            with self.assertRaises(WorkbenchError) as ctx_link:
                WorkbenchConfig(
                    repo_root=self.repo_root,
                    runtime_dir=self.root / "rt_ok_link",
                    export_dir_override=link_export,
                    base_commit=self.base_commit,
                )
            self.assertEqual(ctx_link.exception.code, "UNSAFE_PATH")

    # ── P1-5: Old DB missing anchor freeze + concurrent audit serialization ────

    def test_15_p1_5_audit_anchor_frozen_and_concurrent_serialization(self) -> None:
        # (A) Concurrent multi-threaded draft creations MUST serialize cleanly with unbroken anchor & chain!
        contrib = self._client("contrib_a")
        base_car = self._get_base_car(contrib, "synth-unverified-suv-2026")

        def worker_create(idx: int) -> int:
            c = copy.deepcopy(base_car)
            c["keywords"].append(f"并发-{idx}")
            st, _, _ = contrib.json(
                "POST",
                "/api/workbench/submissions",
                json_body={"kind": "edit_car", "targetCarId": c["id"], "title": f"并发单{idx}", "summaryNote": "conc", "carPayload": c},
                idempotency_key=f"conc-create-{idx}",
            )
            return st

        with ThreadPoolExecutor(max_workers=6) as pool:
            statuses = list(pool.map(worker_create, range(6)))
        self.assertEqual(statuses, [201] * 6)

        v_res = verify_audit_chain(self.config.db_path, self.config.anchor_path, hmac_secret=self.service.hmac_secret)
        self.assertTrue(v_res["ok"], v_res)
        self.assertEqual(v_res["eventCount"], 6)
        self.assertEqual(v_res["latestSeq"], 6)

        # (B) Delete external anchor on non-empty DB -> restart MUST NOT recreate anchor, next write returns 409 AUDIT_ANCHOR_FROZEN!
        os.chmod(self.config.anchor_path, 0o600)
        self.config.anchor_path.unlink()
        svc_restarted = WorkbenchService(self.config)
        try:
            self.assertFalse(self.config.anchor_path.exists(), "Must NEVER silently recreate anchor for non-empty DB")
            sess = svc_restarted.auth.login_local("contrib_a")
            with self.assertRaises(WorkbenchError) as ctx_af:
                svc_restarted.create_submission(
                    sess, kind="edit_car", target_car_id=base_car["id"], title="should freeze", summary_note="x",
                    car_payload=base_car, idempotency_key="after-anchor-deleted",
                )
            self.assertEqual(ctx_af.exception.status_code, 409)
            self.assertEqual(ctx_af.exception.code, "AUDIT_ANCHOR_FROZEN")
        finally:
            svc_restarted.close()

    # ── P1-6: Rules pinned from baseCommit + working-tree tamper rejection ─────

    def test_16_p1_6_rules_pinned_from_base_commit_and_worktree_tamper_rejected(self) -> None:
        # Confirm executed catalog_guard.py is loaded from runtime_dir/trusted_rules, NOT mutable repo worktree!
        self.assertTrue(
            self.service.rules.executed_guard_path.resolve().is_relative_to(self.config.trusted_rules_cache_dir.resolve())
        )
        contrib = self._client("contrib_a")
        reviewer = self._client("reviewer_a")
        approved = self._prepare_approved_low_risk_submission(contrib, reviewer, tag="p16-rules")

        # Tamper working-tree scripts/validate_cars.py -> export MUST fail closed with 409 RULES_BASELINE_MISMATCH!
        wt_validate = self.repo_root / "scripts" / "validate_cars.py"
        orig = wt_validate.read_bytes()
        wt_validate.write_bytes(orig + b"\n# unauthorized working tree edit\n")
        try:
            st_exp, err, _ = reviewer.json(
                "POST",
                f"/api/workbench/submissions/{approved['id']}/export",
                json_body={"expectedVersion": approved["version"]},
                idempotency_key="p16-exp-tampered",
            )
            self.assertEqual(st_exp, 409)
            self.assertEqual(err["error"]["code"], "RULES_BASELINE_MISMATCH")
            self.assertEqual(list(self.config.export_dir.iterdir()), [])
        finally:
            wt_validate.write_bytes(orig)

    # ── P1-7 & P2-1: Complete quote contract + unknown structuralDiff kind ─────

    def test_17_p1_7_quote_contract_and_p2_1_unknown_struct_diff_fail_closed(self) -> None:
        contrib = self._client("contrib_a")
        car = self._get_base_car(contrib, "synth-unverified-suv-2026")
        # Synthetic quote missing required 'source' and 'conditions' MUST yield validation_failed (NEVER low_risk_ready)!
        car["price"]["quotes"] = [{"date": "2026-12-10", "priceText": "14.2万"}]
        st, created, _ = contrib.json(
            "POST",
            "/api/workbench/submissions",
            json_body={
                "kind": "edit_car",
                "targetCarId": car["id"],
                "title": "残缺报价契约测试",
                "summaryNote": "missing source/conditions",
                "carPayload": car,
            },
            idempotency_key="p17-quote-c1",
        )
        self.assertEqual(st, 201, created)
        st_sub, submitted, _ = contrib.json(
            "POST",
            f"/api/workbench/submissions/{created['id']}/submit",
            json_body={"expectedVersion": created["version"]},
            idempotency_key="p17-quote-s1",
        )
        self.assertEqual(st_sub, 200)
        self.assertEqual(submitted["status"], "validation_failed")
        self.assertEqual(submitted["riskClass"], "validation_failed")
        errs_joined = " | ".join(submitted["validationErrors"])
        self.assertIn("source", errs_joined)
        self.assertIn("conditions", errs_joined)

        # P2-1: Unknown structuralDiffs kind MUST fail closed (policy_redline, NEVER low_risk_ready)!
        base_snap, _, _ = self.service.rules.read_base_snapshot()
        risk_class, reasons, _ = self.service.rules.classify_risk(
            base_snap=base_snap,
            all_changes=[{"code": "FIELD", "target": "synth-unverified-suv-2026", "path": "price.note", "block": False}],
            struct_diffs=[{"kind": "unrecognized_future_diff_kind", "target": "synth-unverified-suv-2026", "path": ["price"]}],
            affected_cars=["synth-unverified-suv-2026"],
            blocking_changes=[],
            val_ok=True,
            val_errors=[],
        )
        self.assertEqual(risk_class, "policy_redline")
        self.assertIn("fail-closed", reasons[0])

    # ── P2-2 & P2-3: Evidence CAS/Idempotency, fieldPath, domain allowlist, timeout, pagination 400 ─

    def test_gac_toyota_reference_is_limited_to_public_model_specifications(self) -> None:
        from workbench_server.evidence import validate_external_reference_url
        from workbench_server.errors import WorkbenchError

        prefix = "https://www.gac-toyota.com.cn/specs"
        for suffix in ("/4", "?car=威兰达", "?car=%E5%A8%81%E5%85%B0%E8%BE%BE"):
            url = prefix + suffix
            self.assertEqual(validate_external_reference_url(url, official_spec=True), url)
            with self.assertRaises(WorkbenchError):
                validate_external_reference_url(url)
        for suffix in ("/0", "?car=", "?car=A&car=B", "?car=%23", "?car=%26token%3D1", "?car=A#x",
                       "?car=A&token=1", "?car=%E5%81", "?car=%2526", "?car=%00", "?car=../B", "?q=A"):
            with self.assertRaises(WorkbenchError):
                validate_external_reference_url(prefix + suffix, official_spec=True)
        contrib = self._client("contrib_a")
        car = self._get_base_car(contrib, "synth-unverified-suv-2026")
        car["referenceLinks"].append({"label": "官方配置表", "url": prefix + "?car=威兰达", "type": "official-spec"})
        status, _, _ = contrib.json(
            "POST", "/api/workbench/submissions",
            json_body={"kind": "edit_car", "targetCarId": car["id"], "title": "spec", "summaryNote": "x", "carPayload": car},
            idempotency_key="gac-spec-table",
        )
        self.assertEqual(status, 201)

    def test_typed_draft_inputs_fail_before_writing_a_revision_or_receipt(self) -> None:
        author = self._client("contrib_a")
        car = self._get_base_car(author, "synth-unverified-suv-2026")
        root = "/api/workbench/submissions"
        request = {"kind": "edit_car", "targetCarId": car["id"], "title": "合成修订", "carPayload": car}
        for field, value in (("collaboratorUserIds", [{}]), ("collaboratorUserIds", "contrib_b"),
                             ("collaboratorUserIds", {"contrib_b": True}), ("collaboratorUserIds", [1, "contrib_b"]),
                             ("title", ["unintended"]), ("summaryNote", False), ("submissionMode", [])):
            with self.subTest(field=field, value=value):
                status, error, _ = author.json("POST", root, json_body={**request, field: value},
                                               idempotency_key="draft-input")
                self.assertEqual(status, 400)
                self.assertEqual(error["error"]["code"], "VALIDATION_ERROR")
        status, created, _ = author.json("POST", root, json_body=request, idempotency_key="draft-input")
        self.assertEqual(status, 201)
        path = root + "/" + created["id"]
        for field in ("title", "summaryNote", "addCollaboratorId"):
            with self.subTest(field=field):
                status, error, _ = author.json("PUT", path, json_body={"expectedVersion": 1, field: {"bad": 1}},
                                               idempotency_key="draft-update-input")
                self.assertEqual(status, 400)
                self.assertEqual(error["error"]["code"], "VALIDATION_ERROR")
        status, updated, _ = author.json("PUT", path, json_body={"expectedVersion": 1, "summaryNote": "修改说明"},
                                         idempotency_key="draft-update-input")
        self.assertEqual(status, 200)
        self.assertEqual(updated["version"], 2)
        self.assertEqual(updated["participantUserIds"], ["contrib_a"])
        self.assertEqual(len(updated["reviewHistory"]), 2)

    def test_evidence_metadata_cannot_coerce_invalid_json_or_attach_on_string_false(self) -> None:
        author = self._client("contrib_a")
        car = self._get_base_car(author, "synth-unverified-suv-2026")
        root = "/api/workbench/submissions"
        status, created, _ = author.json("POST", root,
            json_body={"kind": "edit_car", "targetCarId": car["id"], "title": "图注复核", "carPayload": car},
            idempotency_key="metadata-create")
        self.assertEqual(status, 201)
        path = root + "/" + created["id"]
        request = {"expectedVersion": 1, "caption": "合成演练图",
                   "imageBase64": base64.b64encode(make_webp_bytes()).decode("ascii")}
        for field, value in (("autoAttach", "false"), ("autoAttach", 0), ("autoAttach", 1),
                             ("category", []), ("caption", ["图注"]), ("sourceNote", False)):
            with self.subTest(field=field, value=value):
                status, error, _ = author.json("POST", path + "/evidence",
                    json_body={**request, field: value}, idempotency_key="metadata-image")
                self.assertEqual(status, 400)
                self.assertEqual(error["error"]["code"], "VALIDATION_ERROR")
        original = author.json("GET", path)[1]
        self.assertEqual(original["version"], 1)
        self.assertEqual(original["evidenceAssets"], [])
        status, result, _ = author.json("POST", path + "/evidence",
            json_body={**request, "autoAttach": False}, idempotency_key="metadata-image")
        self.assertEqual(status, 201)
        self.assertEqual(result["category"], "other")
        stored = author.json("GET", path)[1]
        self.assertEqual(stored["version"], 2)
        self.assertEqual(len(stored["evidenceAssets"]), 1)
        self.assertEqual(stored["carPayload"], original["carPayload"])

    def test_review_and_switch_need_text_reasons_before_writing(self) -> None:
        author, reviewer = self._client("contrib_a"), self._client("reviewer_a")
        root = "/api/workbench/submissions"
        car = self._get_base_car(author, "synth-unverified-suv-2026")
        car["keywords"].append("合成测试")
        status, created, _ = author.json("POST", root,
            json_body={"kind": "edit_car", "targetCarId": car["id"], "title": "意见复核", "carPayload": car},
            idempotency_key="reason-create")
        self.assertEqual(status, 201)
        path = root + "/" + created["id"]
        status, submitted, _ = author.json("POST", path + "/submit", json_body={"expectedVersion": 1},
                                            idempotency_key="reason-submit")
        self.assertEqual(status, 200)
        review = {"action": "approve_human", "expectedVersion": submitted["version"],
                  "expectedCandidateSha256": submitted["frozenCandidateJsonSha256"]}
        for endpoint, body in ((path + "/review", {**review, "reason": True}),
                               ("/api/workbench/admin/kill-switch", {"enabled": False, "reason": {"ok": 1}})):
            with self.subTest(endpoint=endpoint):
                status, error, _ = reviewer.json("POST", endpoint, json_body=body, idempotency_key="reason-check")
                self.assertEqual(status, 400)
                self.assertEqual(error["error"]["code"], "VALIDATION_ERROR")
        self.assertEqual(reviewer.json("GET", path)[1]["status"], "submitted")
        self.assertEqual(len(reviewer.json("GET", "/api/workbench/audit")[1]["events"]), 2)
        status, approved, _ = reviewer.json("POST", path + "/review", json_body={**review, "reason": "核对完成"},
                                            idempotency_key="reason-check")
        self.assertEqual(status, 200)
        self.assertEqual(approved["status"], "human_approved_low_risk_ready")

    def test_18_p2_2_and_p2_3_evidence_cas_domain_timeout_and_pagination_400(self) -> None:
        contrib = self._client("contrib_a")
        reviewer = self._client("reviewer_a")
        car = self._get_base_car(contrib, "synth-unverified-suv-2026")

        # P2-3: Untrusted HTTPS domain rejected by positive domain allowlist!
        bad_domain_car = copy.deepcopy(car)
        bad_domain_car["referenceLinks"].append({
            "label": "不可信域名外链",
            "url": "https://untrusted-phish-domain.xyz/specs/car-1",
            "type": "other",
        })
        st_dom, err_dom, _ = contrib.json(
            "POST",
            "/api/workbench/submissions",
            json_body={"kind": "edit_car", "targetCarId": car["id"], "title": "bad domain", "summaryNote": "x", "carPayload": bad_domain_car},
            idempotency_key="p23-bad-domain",
        )
        self.assertEqual(st_dom, 400)
        self.assertEqual(err_dom["error"]["code"], "UNTRUSTED_DOMAIN")

        # Create clean draft for P2-2 evidence CAS & idempotency tests.
        st_c, created, _ = contrib.json(
            "POST",
            "/api/workbench/submissions",
            json_body={"kind": "edit_car", "targetCarId": car["id"], "title": "ev cas", "summaryNote": "x", "carPayload": car},
            idempotency_key="p22-c1",
        )
        self.assertEqual(st_c, 201)
        sub_id = created["id"]
        ver = created["version"]
        img_b64 = base64.b64encode(make_webp_bytes()).decode("ascii")

        # P2-3: Invalid semantic boundFieldPath rejected with 400 INVALID_FIELD_PATH!
        st_fp, err_fp, _ = contrib.json(
            "POST",
            f"/api/workbench/submissions/{sub_id}/evidence",
            json_body={
                "expectedVersion": ver,
                "imageBase64": img_b64,
                "caption": "bad field",
                "category": "other",
                "boundFieldPath": "totally.invalid.fieldPath",
            },
            idempotency_key="p23-bad-fp",
        )
        self.assertEqual(st_fp, 400)
        self.assertEqual(err_fp["error"]["code"], "INVALID_FIELD_PATH")

        # P2-2: Wrong expectedVersion on upload -> 409 VERSION_CONFLICT!
        st_wv, err_wv, _ = contrib.json(
            "POST",
            f"/api/workbench/submissions/{sub_id}/evidence",
            json_body={"expectedVersion": 99, "imageBase64": img_b64, "caption": "wrong ver", "category": "other"},
            idempotency_key="p22-wrong-ver",
        )
        self.assertEqual(st_wv, 409)
        self.assertEqual(err_wv["error"]["code"], "VERSION_CONFLICT")

        # P2-2: Valid upload + idempotent replay produces ONE asset and ONE version bump!
        st_u1, u1, _ = contrib.json(
            "POST",
            f"/api/workbench/submissions/{sub_id}/evidence",
            json_body={"expectedVersion": ver, "imageBase64": img_b64, "caption": "幂等证据", "category": "spec-sheet", "boundFieldPath": "price.note"},
            idempotency_key="p22-upload-idem",
        )
        self.assertEqual(st_u1, 201, u1)
        st_u2, u2, _ = contrib.json(
            "POST",
            f"/api/workbench/submissions/{sub_id}/evidence",
            json_body={"expectedVersion": ver, "imageBase64": img_b64, "caption": "幂等证据", "category": "spec-sheet", "boundFieldPath": "price.note"},
            idempotency_key="p22-upload-idem",
        )
        self.assertEqual(st_u2, 201)
        self.assertEqual(u1["assetId"], u2["assetId"])
        self.assertEqual(u1["submissionVersion"], u2["submissionVersion"])

        # P2-2: Delete requires expectedVersion CAS + Idempotency-Key + writes evidence_deleted audit event!
        st_d1, d1, _ = contrib.json(
            "DELETE",
            f"/api/workbench/submissions/{sub_id}/evidence/{u1['assetId']}",
            json_body={"expectedVersion": u1["submissionVersion"]},
            idempotency_key="p22-del-idem",
        )
        self.assertEqual(st_d1, 200, d1)
        st_aud, aud, _ = contrib.json("GET", f"/api/workbench/submissions/{sub_id}/audit")
        self.assertEqual(st_aud, 200)
        self.assertIn("evidence_uploaded", [e["action"] for e in aud["events"]])
        self.assertIn("evidence_deleted", [e["action"] for e in aud["events"]])

        # P2-3: Genuine worker-thread decode timeout -> 408 IMAGE_DECODE_TIMEOUT!
        rt_to = self.root / "rt_p2_3_timeout"
        cfg_to = WorkbenchConfig(
            repo_root=self.repo_root,
            runtime_dir=rt_to,
            base_commit=self.base_commit,
            default_enabled=True,
            synthetic_demo_mode=True,
            max_decode_seconds=0.15,
        )
        svc_to = WorkbenchService(cfg_to)
        try:
            sess_to = svc_to.auth.login_local("contrib_a")
            d_to = svc_to.create_submission(
                sess_to, kind="edit_car", target_car_id=car["id"], title="timeout", summary_note="x",
                car_payload=car, idempotency_key="to-c1",
            )
            svc_to._test_image_decode_delay_seconds = 0.8
            with self.assertRaises(WorkbenchError) as ctx_to:
                svc_to.upload_evidence(
                    sess_to, submission_id=d_to["id"], raw_bytes=make_webp_bytes(),
                    caption="slow", category="other", expected_version=d_to["version"],
                    idempotency_key="to-ev-1",
                )
            self.assertEqual(ctx_to.exception.status_code, 408)
            self.assertEqual(ctx_to.exception.code, "IMAGE_DECODE_TIMEOUT")
        finally:
            svc_to.close()

        # P2-3: Invalid pagination query parameters return 400 VALIDATION_ERROR (NEVER 500)!
        for bad_path in (
            "/api/workbench/submissions?page=abc",
            "/api/workbench/submissions?page=0",
            "/api/workbench/submissions?pageSize=-1",
            "/api/workbench/audit?limit=abc",
            "/api/workbench/audit?offset=-1",
        ):
            st_p, d_p, _ = reviewer.json("GET", bad_path)
            self.assertEqual(st_p, 400, f"Expected 400 for {bad_path}, got {st_p} {d_p}")
            self.assertEqual(d_p["error"]["code"], "VALIDATION_ERROR")

    # ── Round-2 Fixes (P1-R2-01..04, R2-07..11) ────────────────────────────────

    def test_19_p1_r2_01_export_phase_a_b_fault_injection_and_recovery(self) -> None:
        """P1-R2-01: Deterministic fault injection across ALL 8 acceptance criteria:
        (1) pre-commit failure, (2) Phase-A committed + ledger write fail, (3) ledger committed + publish fail,
        (4) published + anchor sync fail, (5) restart recovery, (6) same-key retry never returns missing bundle,
        (7) zero double-deduction/zeroing/duplicates/partial bundles, (8) 1:1 DB/ledger/bundle/audit consistency."""
        # Use a dedicated isolated runtime with higher cumulative cap so we test all 4 stages in sequence.
        rt = self.root / "rt_r2_01_recovery"
        cfg = WorkbenchConfig(
            repo_root=self.repo_root,
            runtime_dir=rt,
            base_commit=self.base_commit,
            default_enabled=True,
            synthetic_demo_mode=True,
            extra_allowed_reference_domains=("www.example.com",),
            max_cumulative_exported_cars=6,
            max_cumulative_safety_cars=6,
            max_cumulative_cleared_per_field=4,
        )

        def _make_approved(svc: WorkbenchService, car_id: str, tag: str) -> dict:
            c_sess = svc.auth.login_local("contrib_a")
            r_sess = svc.auth.login_local("reviewer_a")
            car = copy.deepcopy(next(c for c in svc.list_base_catalog(c_sess)["cars"] if c["id"] == car_id))
            car["keywords"].append(f"r201-{tag}")
            d = svc.create_submission(
                c_sess, kind="edit_car", target_car_id=car_id, title=f"t-{tag}", summary_note="n",
                car_payload=car, idempotency_key=f"r201-c-{tag}",
            )
            s = svc.submit_submission(c_sess, submission_id=d["id"], expected_version=d["version"], idempotency_key=f"r201-s-{tag}")
            a = svc.review_submission(
                r_sess, submission_id=d["id"], action="approve_human", reason="ok",
                expected_version=s["version"], expected_candidate_sha256=s["frozenCandidateJsonSha256"],
                idempotency_key=f"r201-a-{tag}",
            )
            self.assertEqual(a["status"], "human_approved_low_risk_ready")
            return a

        svc = WorkbenchService(cfg)
        try:
            # Stage (1): Pre-Phase-A DB commit failure -> clean rollback, zero visible bundles, zero ledger change.
            a1 = _make_approved(svc, "synth-unverified-sedan-2026", "stage1")
            r_sess = svc.auth.login_local("reviewer_a")
            svc._test_hook_before_export_commit = lambda: (_ for _ in ()).throw(RuntimeError("inject-phase-a-fail"))
            with self.assertRaises(RuntimeError):
                svc.export_submission(r_sess, submission_id=a1["id"], expected_version=a1["version"], idempotency_key="r201-idem-1")
            svc._test_hook_before_export_commit = None

            self.assertEqual(list(cfg.export_dir.iterdir()), [])
            ledger = json.loads(cfg.ledger_path.read_text(encoding="utf-8"))
            self.assertEqual(ledger["exportCount"], 0)
            self.assertEqual(ledger["pendingReservations"], {})
            self.assertEqual(svc.get_submission(r_sess, a1["id"])["status"], "human_approved_low_risk_ready")
            with closing(sqlite3.connect(str(cfg.db_path))) as conn:
                self.assertEqual(conn.execute("SELECT COUNT(*) FROM export_jobs").fetchone()[0], 0)
                self.assertEqual(
                    conn.execute("SELECT COUNT(*) FROM idempotency_keys WHERE action = 'export' AND idempotency_key = 'r201-idem-1'").fetchone()[0],
                    0,
                )

            # Stage (2): Phase A committed, formal ledger write fails -> NO rollback, staging preserved, NO 200 cached!
            svc._test_hook_before_export_ledger_write = lambda: (_ for _ in ()).throw(RuntimeError("inject-ledger-write-fail"))
            with self.assertRaises(RuntimeError):
                svc.export_submission(r_sess, submission_id=a1["id"], expected_version=a1["version"], idempotency_key="r201-idem-1")
            svc._test_hook_before_export_ledger_write = None

            with closing(sqlite3.connect(str(cfg.db_path))) as conn:
                conn.row_factory = sqlite3.Row
                job1 = conn.execute("SELECT * FROM export_jobs WHERE submission_id = ?", (a1["id"],)).fetchone()
                self.assertIsNotNone(job1)
                self.assertEqual(job1["state"], "staged")
                self.assertTrue(Path(job1["staging_path"]).is_dir(), "Staging dir MUST NOT be deleted after Phase A commit")
                self.assertFalse(Path(job1["final_path"]).exists())
                self.assertEqual(
                    conn.execute("SELECT COUNT(*) FROM idempotency_keys WHERE action = 'export' AND idempotency_key = 'r201-idem-1'").fetchone()[0],
                    0,
                )
            self.assertEqual(svc.get_submission(r_sess, a1["id"])["status"], "exporting_manual_pr")
            ledger_res = json.loads(cfg.ledger_path.read_text(encoding="utf-8"))
            self.assertEqual(ledger_res["exportCount"], 0)
            self.assertIn(a1["id"], ledger_res["pendingReservations"])
        finally:
            svc.close()

        # Restart after Stage (2) crash -> automatic deterministic forward recovery!
        svc2 = WorkbenchService(cfg)
        try:
            r_sess2 = svc2.auth.login_local("reviewer_a")
            sub1_after = svc2.get_submission(r_sess2, a1["id"])
            self.assertEqual(sub1_after["status"], "exported_for_manual_pr")
            # Same-idempotency-key retry returns the EXACT verified published bundle with zero duplicates!
            retry1 = svc2.export_submission(r_sess2, submission_id=a1["id"], expected_version=a1["version"], idempotency_key="r201-idem-1")
            self.assertTrue(Path(retry1["exportPath"]).is_dir())
            self.assertEqual(retry1["exportBundleName"], sub1_after["exportBundleName"])
            visible_after_1 = [p for p in cfg.export_dir.iterdir() if p.is_dir()]
            self.assertEqual(len(visible_after_1), 1)
            ledger_1 = json.loads(cfg.ledger_path.read_text(encoding="utf-8"))
            self.assertEqual(ledger_1["exportCount"], 1)
            self.assertEqual(ledger_1["pendingReservations"], {})
            self.assertTrue(verify_audit_chain(cfg.db_path, cfg.anchor_path, hmac_secret=svc2.hmac_secret)["ok"])

            # Stage (3): Formal ledger committed, atomic publish fails -> NO rollback, NO 200 cached, retry while broken STILL fails!
            a2 = _make_approved(svc2, "synth-unverified-suv-2026", "stage3")
            r_sess2 = svc2.auth.login_local("reviewer_a")
            svc2._test_hook_before_export_publish = lambda: (_ for _ in ()).throw(RuntimeError("inject-publish-fail"))
            with self.assertRaises(RuntimeError):
                svc2.export_submission(r_sess2, submission_id=a2["id"], expected_version=a2["version"], idempotency_key="r201-idem-2")

            with closing(sqlite3.connect(str(cfg.db_path))) as conn:
                conn.row_factory = sqlite3.Row
                job2 = conn.execute("SELECT * FROM export_jobs WHERE submission_id = ?", (a2["id"],)).fetchone()
                self.assertEqual(job2["state"], "ledger_committed")
                self.assertTrue(Path(job2["staging_path"]).is_dir())
                self.assertFalse(Path(job2["final_path"]).exists())
                self.assertEqual(
                    conn.execute("SELECT COUNT(*) FROM idempotency_keys WHERE action = 'export' AND idempotency_key = 'r201-idem-2'").fetchone()[0],
                    0,
                )
            # Retry with same key while publish still fails MUST fail (NEVER return non-existent bundle)!
            with self.assertRaises(RuntimeError):
                svc2.export_submission(r_sess2, submission_id=a2["id"], expected_version=a2["version"], idempotency_key="r201-idem-2")

            # Clear publish failure and retry with SAME idempotency key -> rolls forward cleanly without double-deducting ledger!
            svc2._test_hook_before_export_publish = None
            retry2 = svc2.export_submission(r_sess2, submission_id=a2["id"], expected_version=a2["version"], idempotency_key="r201-idem-2")
            self.assertTrue(Path(retry2["exportPath"]).is_dir())
            ledger_2 = json.loads(cfg.ledger_path.read_text(encoding="utf-8"))
            self.assertEqual(ledger_2["exportCount"], 2)
            self.assertEqual(len(ledger_2["exportedSubmissionIds"]), 2)
            self.assertEqual(len([p for p in cfg.export_dir.iterdir() if p.is_dir()]), 2)
            self.assertTrue(verify_audit_chain(cfg.db_path, cfg.anchor_path, hmac_secret=svc2.hmac_secret)["ok"])

            # Stage (4): Bundle published & DB finalized, audit anchor sync fails -> NO 200 cached!
            a3 = _make_approved(svc2, "synth-unverified-mpv-2026", "stage4")
            r_sess2 = svc2.auth.login_local("reviewer_a")
            svc2._test_hook_before_export_anchor_sync = lambda: (_ for _ in ()).throw(RuntimeError("inject-anchor-sync-fail"))
            with self.assertRaises(RuntimeError):
                svc2.export_submission(r_sess2, submission_id=a3["id"], expected_version=a3["version"], idempotency_key="r201-idem-3")
            svc2._test_hook_before_export_anchor_sync = None

            with closing(sqlite3.connect(str(cfg.db_path))) as conn:
                conn.row_factory = sqlite3.Row
                job3 = conn.execute("SELECT * FROM export_jobs WHERE submission_id = ?", (a3["id"],)).fetchone()
                self.assertEqual(job3["state"], "published")
                self.assertTrue(Path(job3["final_path"]).is_dir())
                self.assertEqual(
                    conn.execute("SELECT COUNT(*) FROM idempotency_keys WHERE action = 'export' AND idempotency_key = 'r201-idem-3'").fetchone()[0],
                    0,
                )
        finally:
            svc2.close()

        # Restart after Stage (4) crash -> syncs anchor, completes job, caches 200, 1:1 consistent!
        svc3 = WorkbenchService(cfg)
        try:
            r_sess3 = svc3.auth.login_local("reviewer_a")
            retry3 = svc3.export_submission(r_sess3, submission_id=a3["id"], expected_version=a3["version"], idempotency_key="r201-idem-3")
            self.assertTrue(Path(retry3["exportPath"]).is_dir())
            ledger_3 = json.loads(cfg.ledger_path.read_text(encoding="utf-8"))
            self.assertEqual(ledger_3["exportCount"], 3)
            self.assertEqual(sorted(ledger_3["exportedSubmissionIds"]), sorted([a1["id"], a2["id"], a3["id"]]))
            self.assertEqual(ledger_3["pendingReservations"], {})
            visible_final = [p for p in cfg.export_dir.iterdir() if p.is_dir()]
            self.assertEqual(len(visible_final), 3)
            with closing(sqlite3.connect(str(cfg.db_path))) as conn:
                db_exported = conn.execute("SELECT COUNT(*) FROM submissions WHERE status = 'exported_for_manual_pr'").fetchone()[0]
                evt_exported = conn.execute("SELECT COUNT(*) FROM review_events WHERE action = 'exported_for_manual_pr'").fetchone()[0]
                incomplete_jobs = conn.execute("SELECT COUNT(*) FROM export_jobs WHERE state != 'completed'").fetchone()[0]
            self.assertEqual(db_exported, 3)
            self.assertEqual(evt_exported, 3)
            self.assertEqual(incomplete_jobs, 0)
            self.assertTrue(verify_audit_chain(cfg.db_path, cfg.anchor_path, hmac_secret=svc3.hmac_secret)["ok"])

            # Fail-closed recovery check: unrelated pre-existing dir at final_path MUST NOT be overwritten!
            a4 = _make_approved(svc3, "synth-unverified-base-04-2026", "stage-conflict")
            r_sess3 = svc3.auth.login_local("reviewer_a")
            svc3._test_hook_before_export_publish = lambda: (_ for _ in ()).throw(RuntimeError("pause-before-publish"))
            with self.assertRaises(RuntimeError):
                svc3.export_submission(r_sess3, submission_id=a4["id"], expected_version=a4["version"], idempotency_key="r201-idem-4")
            svc3._test_hook_before_export_publish = None
            with closing(sqlite3.connect(str(cfg.db_path))) as conn:
                final_p4 = Path(conn.execute("SELECT final_path FROM export_jobs WHERE submission_id = ?", (a4["id"],)).fetchone()[0])
            final_p4.mkdir(parents=False, exist_ok=False)
            sentinel = final_p4 / "UNRELATED_SENTINEL.txt"
            sentinel.write_text("keep-me", encoding="utf-8")
            with self.assertRaises(WorkbenchError) as ctx_rec_conf:
                svc3.reconcile_incomplete_exports()
            self.assertEqual(ctx_rec_conf.exception.status_code, 409)
            self.assertEqual(ctx_rec_conf.exception.code, "EXPORT_RECOVERY_CONFLICT")
            self.assertEqual(sentinel.read_text(encoding="utf-8"), "keep-me")
        finally:
            svc3.close()

    def test_20_r2_08_upload_delete_evidence_post_commit_anchor_recovery(self) -> None:
        """R2-08: Pre-commit upload failure cleans file; post-commit anchor failure retains live evidence file,
        does NOT cache 201 idempotency, and recovers deterministically on restart/retry; same for delete."""
        rt = self.root / "rt_r2_08_evidence"
        cfg = WorkbenchConfig(
            repo_root=self.repo_root,
            runtime_dir=rt,
            base_commit=self.base_commit,
            default_enabled=True,
            synthetic_demo_mode=True,
        )
        svc = WorkbenchService(cfg)
        try:
            c_sess = svc.auth.login_local("contrib_a")
            car = copy.deepcopy(next(c for c in svc.list_base_catalog(c_sess)["cars"] if c["id"] == "synth-unverified-sedan-2026"))
            draft = svc.create_submission(
                c_sess, kind="edit_car", target_car_id=car["id"], title="r2-08", summary_note="n",
                car_payload=car, idempotency_key="r208-c1",
            )
            img1 = make_webp_bytes((11, 22, 33))
            img2 = make_webp_bytes((44, 55, 66))

            # (A) Upload pre-commit failure -> DB rolled back AND staging file deleted!
            svc._test_hook_before_upload_commit = lambda: (_ for _ in ()).throw(RuntimeError("upload-pre-commit-fail"))
            with self.assertRaises(RuntimeError):
                svc.upload_evidence(
                    c_sess, submission_id=draft["id"], raw_bytes=img1, caption="pre-fail",
                    category="spec-sheet", expected_version=draft["version"], idempotency_key="r208-up-pre",
                )
            svc._test_hook_before_upload_commit = None
            self.assertEqual(list(cfg.staging_dir.glob("*.webp")), [])

            # (B) Upload post-commit anchor failure -> staging file RETAINED, NO cached 201, pending_anchor_syncs set!
            svc._test_hook_before_upload_anchor_sync = lambda: (_ for _ in ()).throw(RuntimeError("upload-anchor-fail"))
            with self.assertRaises(RuntimeError):
                svc.upload_evidence(
                    c_sess, submission_id=draft["id"], raw_bytes=img2, caption="post-commit-retain",
                    category="spec-sheet", expected_version=draft["version"], idempotency_key="r208-up-post",
                )
            svc._test_hook_before_upload_anchor_sync = None

            staged_files = list(cfg.staging_dir.glob("*.webp"))
            self.assertEqual(len(staged_files), 1, "Committed evidence file MUST NOT be deleted on anchor sync failure!")
            with closing(sqlite3.connect(str(cfg.db_path))) as conn:
                self.assertEqual(conn.execute("SELECT COUNT(*) FROM evidence_assets WHERE deleted = 0").fetchone()[0], 1)
                self.assertEqual(conn.execute("SELECT COUNT(*) FROM pending_anchor_syncs").fetchone()[0], 1)
                self.assertEqual(
                    conn.execute("SELECT COUNT(*) FROM idempotency_keys WHERE idempotency_key = 'r208-up-post'").fetchone()[0],
                    0,
                )
        finally:
            svc.close()

        # Restart -> heals anchor, caches 201, file intact, preview succeeds, same-key retry returns exact asset!
        svc2 = WorkbenchService(cfg)
        try:
            c_sess2 = svc2.auth.login_local("contrib_a")
            self.assertTrue(verify_audit_chain(cfg.db_path, cfg.anchor_path, hmac_secret=svc2.hmac_secret)["ok"])
            replayed = svc2.upload_evidence(
                c_sess2, submission_id=draft["id"], raw_bytes=img2, caption="post-commit-retain",
                category="spec-sheet", expected_version=draft["version"], idempotency_key="r208-up-post",
            )
            preview_bytes, ctype = svc2.get_evidence_preview_bytes(c_sess2, replayed["assetId"])
            self.assertEqual(ctype, "image/webp")
            self.assertGreater(len(preview_bytes), 12)
            with closing(sqlite3.connect(str(cfg.db_path))) as conn:
                self.assertEqual(conn.execute("SELECT COUNT(*) FROM evidence_assets WHERE deleted = 0").fetchone()[0], 1)

            # (C) Delete pre-commit failure -> live staging file NOT deleted!
            with self.assertRaises(WorkbenchError) as busy:
                svc2.delete_evidence(
                    c_sess2, submission_id=draft["id"], asset_id=replayed["assetId"],
                    expected_version=replayed["submissionVersion"], idempotency_key="r208-del-pre",
                )
            self.assertEqual(busy.exception.code, "DEVICE_BUSY")
            # The old receipt is replayable, but new writes must wait for lease expiry.
            lease_clock = patch("workbench_server.versions.time")
            self.addCleanup(lease_clock.stop)
            lease_clock.start().time.return_value = int(time.time()) + 120
            svc2._test_hook_before_delete_commit = lambda: (_ for _ in ()).throw(RuntimeError("del-pre-commit-fail"))
            with self.assertRaises(RuntimeError):
                svc2.delete_evidence(
                    c_sess2, submission_id=draft["id"], asset_id=replayed["assetId"],
                    expected_version=replayed["submissionVersion"], idempotency_key="r208-del-pre",
                )
            svc2._test_hook_before_delete_commit = None
            self.assertEqual(len(list(cfg.staging_dir.glob("*.webp"))), 1)

            # (D) Delete post-commit anchor failure -> file retained until anchor recovers, NO cached 200!
            svc2._test_hook_before_delete_anchor_sync = lambda: (_ for _ in ()).throw(RuntimeError("del-anchor-fail"))
            with self.assertRaises(RuntimeError):
                svc2.delete_evidence(
                    c_sess2, submission_id=draft["id"], asset_id=replayed["assetId"],
                    expected_version=replayed["submissionVersion"], idempotency_key="r208-del-post",
                )
            svc2._test_hook_before_delete_anchor_sync = None
            self.assertEqual(len(list(cfg.staging_dir.glob("*.webp"))), 1)
            with closing(sqlite3.connect(str(cfg.db_path))) as conn:
                self.assertEqual(conn.execute("SELECT COUNT(*) FROM pending_anchor_syncs").fetchone()[0], 1)
                self.assertEqual(
                    conn.execute("SELECT COUNT(*) FROM idempotency_keys WHERE idempotency_key = 'r208-del-post'").fetchone()[0],
                    0,
                )
        finally:
            svc2.close()

        # Restart -> heals anchor, caches 200, and physically removes retired staging file!
        svc3 = WorkbenchService(cfg)
        try:
            c_sess3 = svc3.auth.login_local("contrib_a")
            self.assertTrue(verify_audit_chain(cfg.db_path, cfg.anchor_path, hmac_secret=svc3.hmac_secret)["ok"])
            self.assertEqual(list(cfg.staging_dir.glob("*.webp")), [])
            del_replay = svc3.delete_evidence(
                c_sess3, submission_id=draft["id"], asset_id=replayed["assetId"],
                expected_version=replayed["submissionVersion"], idempotency_key="r208-del-post",
            )
            self.assertTrue(del_replay["deleted"])
        finally:
            svc3.close()

    def test_21_p1_r2_03_frozen_diff_full_integrity_review_and_export(self) -> None:
        """P1-R2-03: Single-variable tamper of affectedCars, safetyTouchedCars, clearedFields, missing key,
        extra unknown key, and corrupted JSON MUST deterministically transition to stale_conflict on BOTH
        approve_human AND export_submission without ever returning 500 or producing a bundle."""
        contrib = self._client("contrib_a")
        reviewer = self._client("reviewer_a")

        def _make_submitted(tag: str) -> dict:
            car = self._get_base_car(contrib, "synth-unverified-sedan-2026")
            car["keywords"].append(f"r203-{tag}")
            st, created, _ = contrib.json(
                "POST", "/api/workbench/submissions",
                json_body={"kind": "edit_car", "targetCarId": car["id"], "title": f"r203-{tag}", "summaryNote": "n", "carPayload": car},
                idempotency_key=f"r203-c-{tag}",
            )
            self.assertEqual(st, 201, created)
            st_s, sub, _ = contrib.json(
                "POST", f"/api/workbench/submissions/{created['id']}/submit",
                json_body={"expectedVersion": created["version"]},
                idempotency_key=f"r203-s-{tag}",
            )
            self.assertEqual(st_s, 200, sub)
            return sub

        def _mutators() -> list[tuple[str, object]]:
            return [
                ("affectedCars", lambda d: {**d, "affectedCars": ["forged-car-id"]}),
                ("safetyTouchedCars", lambda d: {**d, "safetyTouchedCars": ["synth-unverified-sedan-2026"]}),
                ("clearedFields", lambda d: {**d, "clearedFields": {"hardware.airbags.note|empty": ["synth-unverified-sedan-2026"]}}),
                ("missing_required", lambda d: {k: v for k, v in d.items() if k != "clearedFields"}),
                ("extra_unknown", lambda d: {**d, "unexpectedExtraKey": ["evil"]}),
                ("corrupted_json", lambda _d: "{corrupted-json-not-closed"),
            ]

        exports_before = set(self.config.export_dir.iterdir())
        for path_mode in ("review", "export"):
            for label, mutate in _mutators():
                tag = f"{path_mode}-{label}"
                if path_mode == "review":
                    target = _make_submitted(tag)
                else:
                    target = self._prepare_approved_low_risk_submission(
                        contrib, reviewer, keyword=f"r203-{tag}", tag=tag,
                    )
                conn = sqlite3.connect(str(self.config.db_path))
                raw_diff = conn.execute("SELECT frozen_diff_json FROM submissions WHERE id = ?", (target["id"],)).fetchone()[0]
                parsed = json.loads(raw_diff)
                mutated = mutate(parsed)
                new_val = mutated if isinstance(mutated, str) else json.dumps(mutated, ensure_ascii=False)
                conn.execute("UPDATE submissions SET frozen_diff_json = ? WHERE id = ?", (new_val, target["id"]))
                conn.commit()
                conn.close()

                if path_mode == "review":
                    st, err, _ = reviewer.json(
                        "POST", f"/api/workbench/submissions/{target['id']}/review",
                        json_body={
                            "action": "approve_human",
                            "reason": "attempt approve tampered diff",
                            "expectedVersion": target["version"],
                            "expectedCandidateSha256": target["frozenCandidateJsonSha256"],
                        },
                        idempotency_key=f"r203-act-{tag}",
                    )
                else:
                    st, err, _ = reviewer.json(
                        "POST", f"/api/workbench/submissions/{target['id']}/export",
                        json_body={"expectedVersion": target["version"]},
                        idempotency_key=f"r203-act-{tag}",
                    )
                self.assertEqual(st, 409, f"{tag} expected 409, got {st} {err}")
                self.assertEqual(err["error"]["code"], "STALE_CONFLICT", f"{tag} got {err}")

                st_g, after, _ = reviewer.json("GET", f"/api/workbench/submissions/{target['id']}")
                self.assertEqual(st_g, 200, f"GET after corrupted diff {tag} must not 500")
                self.assertEqual(after["status"], "stale_conflict", tag)
                self.assertIsNone(after["humanApprovedBy"], tag)

        self.assertEqual(exports_before, set(self.config.export_dir.iterdir()))

    def test_22_p1_r2_04_synthetic_workspace_binding_and_demo_summary_semantics(self) -> None:
        """P1-R2-04: Synthetic demo mode requires valid independent synthetic workspace marker;
        ordinary repos or missing/mismatched markers fail closed; non-synthetic mode returns 403;
        demo exports never claim real-person twoPersonVerified=true."""
        # (A) Ordinary repo WITHOUT synthetic marker -> rejected when synthetic_demo_mode=True!
        plain_repo, plain_base = create_synthetic_repo(self.root, repo_name="plain_mock_repo", include_synthetic_marker=False)
        with self.assertRaises(WorkbenchError) as ctx_plain:
            WorkbenchConfig(
                repo_root=plain_repo,
                runtime_dir=self.root / "rt_plain_demo",
                base_commit=plain_base,
                synthetic_demo_mode=True,
            )
        self.assertEqual(ctx_plain.exception.status_code, 403)
        self.assertEqual(ctx_plain.exception.code, "SYNTHETIC_WORKSPACE_REQUIRED")

        # (B) Marker with syntheticOnly=false -> rejected!
        bad_flag_repo, bad_flag_base = create_synthetic_repo(self.root, repo_name="bad_flag_repo", include_synthetic_marker=True)
        m_path = bad_flag_repo / SYNTHETIC_WORKSPACE_MARKER
        m_data = json.loads(m_path.read_text(encoding="utf-8"))
        m_data["syntheticOnly"] = False
        m_path.write_text(json.dumps(m_data), encoding="utf-8")
        with self.assertRaises(WorkbenchError) as ctx_flag:
            WorkbenchConfig(
                repo_root=bad_flag_repo,
                runtime_dir=self.root / "rt_bad_flag",
                base_commit=bad_flag_base,
                synthetic_demo_mode=True,
            )
        self.assertEqual(ctx_flag.exception.code, "SYNTHETIC_WORKSPACE_REQUIRED")

        # (C) Marker with mismatched workspaceName -> rejected!
        m_data["syntheticOnly"] = True
        m_data["workspaceName"] = "other-wrong-workspace"
        m_path.write_text(json.dumps(m_data), encoding="utf-8")
        with self.assertRaises(WorkbenchError) as ctx_name:
            WorkbenchConfig(
                repo_root=bad_flag_repo,
                runtime_dir=self.root / "rt_bad_name",
                base_commit=bad_flag_base,
                synthetic_demo_mode=True,
            )
        self.assertEqual(ctx_name.exception.code, "SYNTHETIC_WORKSPACE_REQUIRED")

        # (D) Marker with mismatched baseCommit -> rejected!
        m_data["workspaceName"] = bad_flag_repo.resolve().name
        m_data["baseCommit"] = "0" * 40
        m_path.write_text(json.dumps(m_data), encoding="utf-8")
        with self.assertRaises(WorkbenchError) as ctx_commit:
            WorkbenchConfig(
                repo_root=bad_flag_repo,
                runtime_dir=self.root / "rt_bad_commit",
                base_commit=bad_flag_base,
                synthetic_demo_mode=True,
            )
        self.assertEqual(ctx_commit.exception.code, "SYNTHETIC_WORKSPACE_REQUIRED")

        # (E) Non-synthetic mode works on plain repo with real external users and emits realIdentityTwoPersonVerified=True!
        rt_real = self.root / "rt_real_ext_users"
        cfg_real = WorkbenchConfig(
            repo_root=plain_repo,
            runtime_dir=rt_real,
            base_commit=plain_base,
            default_enabled=True,
            synthetic_demo_mode=False,
        )
        svc_real = WorkbenchService(cfg_real)
        try:
            with self.assertRaises(WorkbenchError) as ctx_demo_lo:
                svc_real.auth.login_local("contrib_a")
            self.assertEqual(ctx_demo_lo.exception.status_code, 403)
            with closing(sqlite3.connect(str(cfg_real.db_path))) as conn:
                conn.execute(
                    "INSERT INTO users (user_id, display_name, role, auth_provider, external_subject, active) VALUES (?, ?, ?, ?, ?, 1)",
                    ("ext_contrib", "外部贡献者", "contributor", "oidc_github", "github:1001"),
                )
                conn.execute(
                    "INSERT INTO users (user_id, display_name, role, auth_provider, external_subject, active) VALUES (?, ?, ?, ?, ?, 1)",
                    ("ext_reviewer", "外部审核员", "admin", "oidc_github", "github:2002"),
                )
                conn.commit()
            s_c = svc_real.auth.create_external_session("ext_contrib")
            s_r = svc_real.auth.create_external_session("ext_reviewer")
            car = copy.deepcopy(next(c for c in svc_real.list_base_catalog(s_c)["cars"] if c["id"] == "synth-unverified-sedan-2026"))
            car["keywords"].append("外部实名测试")
            d = svc_real.create_submission(s_c, kind="edit_car", target_car_id=car["id"], title="ext", summary_note="n", car_payload=car, idempotency_key="ext-c")
            s = svc_real.submit_submission(s_c, submission_id=d["id"], expected_version=d["version"], idempotency_key="ext-s")
            a = svc_real.review_submission(
                s_r, submission_id=d["id"], action="approve_human", reason="ok",
                expected_version=s["version"], expected_candidate_sha256=s["frozenCandidateJsonSha256"], idempotency_key="ext-a",
            )
            exp = svc_real.export_submission(s_r, submission_id=d["id"], expected_version=a["version"], idempotency_key="ext-e")
            self.assertFalse(exp["manualPrSummary"]["syntheticDemoOnly"])
            self.assertEqual(exp["manualPrSummary"]["humanReview"]["identityVerificationMode"], "external_authenticated_two_person")
            self.assertTrue(exp["manualPrSummary"]["humanReview"]["realIdentityTwoPersonVerified"])
            self.assertFalse(exp["manualPrSummary"]["humanReview"]["demoAccountSeparationVerified"])
            self.assertFalse((Path(exp["exportPath"]) / "SYNTHETIC_DEMO_ONLY_NOTICE.txt").exists())
        finally:
            svc_real.close()

    def test_23_r2_07_subprocess_image_decode_kill_reap_and_bounded_queue(self) -> None:
        """R2-07: Slow decode times out, kills & reaps the isolated subprocess, keeps slot held until reaped,
        enforces bounded waiting queue, leaves zero DB/file residue, and allows subsequent normal decode."""
        rt = self.root / "rt_r2_07_subproc"
        cfg = WorkbenchConfig(
            repo_root=self.repo_root,
            runtime_dir=rt,
            base_commit=self.base_commit,
            default_enabled=True,
            synthetic_demo_mode=True,
            max_decode_seconds=0.35,
            max_concurrent_image_decodes=1,
            max_waiting_image_decodes=1,
        )
        svc = WorkbenchService(cfg)
        try:
            sess = svc.auth.login_local("contrib_a")
            car = copy.deepcopy(next(c for c in svc.list_base_catalog(sess)["cars"] if c["id"] == "synth-unverified-sedan-2026"))
            draft = svc.create_submission(
                sess, kind="edit_car", target_car_id=car["id"], title="subproc", summary_note="n",
                car_payload=car, idempotency_key="r207-c",
            )
            raw_img = make_webp_bytes((10, 120, 200))

            # (A) Single slow decode -> 408 IMAGE_DECODE_TIMEOUT and child process genuinely killed & reaped!
            svc._test_image_decode_delay_seconds = 5.0
            with self.assertRaises(WorkbenchError) as ctx_to:
                svc.upload_evidence(
                    sess, submission_id=draft["id"], raw_bytes=raw_img, caption="slow",
                    category="other", expected_version=draft["version"], idempotency_key="r207-slow-1",
                )
            self.assertEqual(ctx_to.exception.status_code, 408)
            self.assertEqual(ctx_to.exception.code, "IMAGE_DECODE_TIMEOUT")
            self.assertGreaterEqual(len(svc.decode_limiter.killed_pids), 1)
            killed_pid = svc.decode_limiter.killed_pids[-1]

            # Verify OS process is truly gone!
            if os.name == "nt":
                import ctypes

                PROCESS_QUERY_LIMITED_INFORMATION = 0x1000
                STILL_ACTIVE = 259
                handle = ctypes.windll.kernel32.OpenProcess(PROCESS_QUERY_LIMITED_INFORMATION, False, killed_pid)
                if handle:
                    try:
                        exit_code = ctypes.c_ulong(0)
                        if ctypes.windll.kernel32.GetExitCodeProcess(handle, ctypes.byref(exit_code)):
                            self.assertNotEqual(exit_code.value, STILL_ACTIVE, f"Child PID {killed_pid} still running!")
                    finally:
                        ctypes.windll.kernel32.CloseHandle(handle)
            else:
                with self.assertRaises(ProcessLookupError):
                    os.kill(killed_pid, 0)

            self.assertEqual(svc.decode_limiter.active_count, 0)
            self.assertLessEqual(svc.decode_limiter.peak_active_count, 1)
            self.assertEqual(list(cfg.staging_dir.glob("*.webp")), [])
            with closing(sqlite3.connect(str(cfg.db_path))) as conn:
                self.assertEqual(conn.execute("SELECT COUNT(*) FROM evidence_assets").fetchone()[0], 0)

            # (B) Bounded queue: max_concurrent=1 + max_waiting=1 -> 4 simultaneous requests MUST reject overflow with 429!
            def _attempt(i: int) -> str:
                try:
                    svc.upload_evidence(
                        sess, submission_id=draft["id"], raw_bytes=raw_img, caption=f"conc-{i}",
                        category="other", expected_version=draft["version"], idempotency_key=f"r207-conc-{i}",
                    )
                    return "OK"
                except WorkbenchError as exc:
                    return exc.code

            with ThreadPoolExecutor(max_workers=4) as pool:
                codes = list(pool.map(_attempt, range(4)))
            self.assertIn("IMAGE_DECODE_BUSY", codes, f"Expected bounded queue 429, got {codes}")
            self.assertIn("IMAGE_DECODE_TIMEOUT", codes, f"Expected timeout on active worker, got {codes}")
            self.assertLessEqual(svc.decode_limiter.peak_active_count, 1)
            self.assertEqual(svc.decode_limiter.active_count, 0)
            self.assertEqual(list(cfg.staging_dir.glob("*.webp")), [])

            # (C) Subsequent normal decode succeeds cleanly!
            svc._test_image_decode_delay_seconds = 0.0
            ok_res = svc.upload_evidence(
                sess, submission_id=draft["id"], raw_bytes=raw_img, caption="normal-after-timeout",
                category="spec-sheet", expected_version=draft["version"], idempotency_key="r207-ok",
            )
            self.assertEqual(ok_res["width"], 64)
            self.assertEqual(ok_res["height"], 48)
        finally:
            svc.close()

    def test_24_r2_09_pre_resolve_path_and_junction_guards_cli_and_config(self) -> None:
        """R2-09: Raw paths & existing ancestors are checked for symlinks/Windows junctions BEFORE .resolve()
        consistently across CLI build_config_from_cli_args, direct WorkbenchConfig, and TrustedRulesEngine."""
        # Normal directories pass both direct config and CLI entry.
        normal_rt = self.root / "r209_normal_rt"
        cfg_cli, _ = build_config_from_cli_args([
            "--repo-root", str(self.repo_root),
            "--runtime-dir", str(normal_rt),
            "--base-commit", self.base_commit,
            "--synthetic-demo-mode",
        ])
        self.assertEqual(cfg_cli.base_commit, self.base_commit)

        # Create real Windows Junction (no admin required) or POSIX symlink.
        real_dir = self.root / "r209_real_target"
        real_dir.mkdir()
        link_rt = self.root / "r209_link_rt"
        link_repo = self.root / "r209_link_repo"

        def _make_dir_link(link_path: Path, target_path: Path) -> None:
            if os.name == "nt":
                proc = subprocess.run(
                    ["cmd", "/c", "mklink", "/J", str(link_path), str(target_path)],
                    capture_output=True, text=True, stdin=subprocess.DEVNULL, timeout=15,
                )
                if proc.returncode != 0:
                    self.skipTest(f"Unable to create Windows junction in this environment: {proc.stderr}")
            else:
                try:
                    os.symlink(target_path, link_path)
                except OSError as exc:
                    self.skipTest(f"Unable to create symlink in this environment: {exc}")

        _make_dir_link(link_rt, real_dir)
        _make_dir_link(link_repo, self.repo_root)

        # (1) Direct junction as runtime_dir rejected by BOTH CLI and direct WorkbenchConfig!
        with self.assertRaises(WorkbenchError) as ctx_cfg_rt:
            WorkbenchConfig(repo_root=self.repo_root, runtime_dir=link_rt, base_commit=self.base_commit)
        self.assertEqual(ctx_cfg_rt.exception.code, "UNSAFE_PATH")

        with self.assertRaises(WorkbenchError) as ctx_cli_rt:
            build_config_from_cli_args([
                "--repo-root", str(self.repo_root),
                "--runtime-dir", str(link_rt),
                "--base-commit", self.base_commit,
            ])
        self.assertEqual(ctx_cli_rt.exception.code, "UNSAFE_PATH")

        # (2) Ancestor junction (link_rt / "nested" / "runtime") rejected by BOTH CLI and direct WorkbenchConfig!
        ancestor_nested = link_rt / "nested" / "runtime"
        with self.assertRaises(WorkbenchError) as ctx_cfg_anc:
            WorkbenchConfig(repo_root=self.repo_root, runtime_dir=ancestor_nested, base_commit=self.base_commit)
        self.assertEqual(ctx_cfg_anc.exception.code, "UNSAFE_PATH")

        with self.assertRaises(WorkbenchError) as ctx_cli_anc:
            build_config_from_cli_args([
                "--repo-root", str(self.repo_root),
                "--runtime-dir", str(ancestor_nested),
                "--base-commit", self.base_commit,
            ])
        self.assertEqual(ctx_cli_anc.exception.code, "UNSAFE_PATH")

        # (3) Junction as repo_root rejected by CLI, WorkbenchConfig, AND TrustedRulesEngine!
        with self.assertRaises(WorkbenchError) as ctx_cfg_repo:
            WorkbenchConfig(repo_root=link_repo, runtime_dir=normal_rt, base_commit=self.base_commit)
        self.assertEqual(ctx_cfg_repo.exception.code, "UNSAFE_PATH")

        with self.assertRaises(WorkbenchError) as ctx_cli_repo:
            build_config_from_cli_args([
                "--repo-root", str(link_repo),
                "--runtime-dir", str(normal_rt),
                "--base-commit", self.base_commit,
            ])
        self.assertEqual(ctx_cli_repo.exception.code, "UNSAFE_PATH")

        with self.assertRaises(WorkbenchError) as ctx_rules_repo:
            TrustedRulesEngine(link_repo, self.base_commit, normal_rt / "trusted_rules")
        self.assertEqual(ctx_rules_repo.exception.code, "UNSAFE_PATH")

    def test_25_r2_10_server_generated_opaque_evidence_filenames(self) -> None:
        """R2-10: Public evidence filenames are 100% server-generated (ev-<sha256[:16]>.webp),
        never inheriting sensitive client filename text into paths, candidate JSON, or PR summary."""
        contrib = self._client("contrib_a")
        reviewer = self._client("reviewer_a")
        car = self._get_base_car(contrib, "synth-unverified-sedan-2026")
        st, created, _ = contrib.json(
            "POST", "/api/workbench/submissions",
            json_body={"kind": "edit_car", "targetCarId": car["id"], "title": "opaque name", "summaryNote": "n", "carPayload": car},
            idempotency_key="r210-c1",
        )
        self.assertEqual(st, 201)
        sub_id = created["id"]

        sensitive_hint = "INTERNAL-EMP9981-alice_secret_draft_v3.jpg"
        img_b64 = base64.b64encode(make_jpeg_with_exif((20, 140, 80))).decode("ascii")
        st_u, ev_data, _ = contrib.json(
            "POST", f"/api/workbench/submissions/{sub_id}/evidence",
            json_body={
                "expectedVersion": created["version"],
                "imageBase64": img_b64,
                "caption": "官方参数页截图",
                "category": "spec-sheet",
                "boundFieldPath": "price.note",
                "filenameHint": sensitive_hint,
                "autoAttach": True,
            },
            idempotency_key="r210-u1",
        )
        self.assertEqual(st_u, 201, ev_data)
        self.assertRegex(
            ev_data["canonicalUrl"],
            rf"^/images/evidence/{car['id']}/ev-[0-9a-f]{{16}}\.webp$",
        )
        # Uploading identical bytes again with a different idempotency key must not overwrite (409 IMAGE_COLLISION).
        st_dup, dup_err, _ = contrib.json(
            "POST", f"/api/workbench/submissions/{sub_id}/evidence",
            json_body={
                "expectedVersion": ev_data["submissionVersion"],
                "imageBase64": img_b64,
                "caption": "重复图片",
                "category": "spec-sheet",
                "boundFieldPath": "price.note",
                "filenameHint": "other_name.jpg",
                "autoAttach": True,
            },
            idempotency_key="r210-u-dup",
        )
        self.assertEqual(st_dup, 409)
        self.assertEqual(dup_err["error"]["code"], "IMAGE_COLLISION")

        st_s, sub, _ = contrib.json(
            "POST", f"/api/workbench/submissions/{sub_id}/submit",
            json_body={"expectedVersion": ev_data["submissionVersion"]},
            idempotency_key="r210-s1",
        )
        self.assertEqual(st_s, 200, sub)
        st_a, app, _ = reviewer.json(
            "POST", f"/api/workbench/submissions/{sub_id}/review",
            json_body={
                "action": "approve_human",
                "reason": "核对通过",
                "expectedVersion": sub["version"],
                "expectedCandidateSha256": sub["frozenCandidateJsonSha256"],
            },
            idempotency_key="r210-a1",
        )
        self.assertEqual(st_a, 200, app)
        st_e, exp, _ = reviewer.json(
            "POST", f"/api/workbench/submissions/{sub_id}/export",
            json_body={"expectedVersion": app["version"]},
            idempotency_key="r210-e1",
        )
        self.assertEqual(st_e, 200, exp)
        export_dir = Path(exp["exportPath"])
        leaked_tokens = ("internal", "emp9981", "alice", "secret", "draft_v3")
        for fp in export_dir.rglob("*"):
            rel_lower = fp.relative_to(export_dir).as_posix().lower()
            for tok in leaked_tokens:
                self.assertNotIn(tok, rel_lower, f"Sensitive client filename token '{tok}' leaked into path '{rel_lower}'")
            if fp.is_file() and fp.suffix == ".json":
                txt_lower = fp.read_text(encoding="utf-8").lower()
                for tok in leaked_tokens:
                    self.assertNotIn(tok, txt_lower, f"Sensitive client filename token '{tok}' leaked into JSON '{rel_lower}'")

    def test_26_r2_11_pagination_overlong_and_edge_values_never_500(self) -> None:
        """R2-11: Overlong 10,000-digit pagination integers, empty values, negatives, zero, and out-of-range
        all deterministically return 400 VALIDATION_ERROR; exact min/max boundaries return 200."""
        reviewer = self._client("reviewer_a")
        huge_digits = "9" * 10000
        bad_paths = (
            "/api/workbench/submissions?page=abc",
            "/api/workbench/submissions?page=",
            "/api/workbench/submissions?pageSize=",
            "/api/workbench/submissions?page=0",
            "/api/workbench/submissions?page=-5",
            "/api/workbench/submissions?page=10001",
            "/api/workbench/submissions?pageSize=0",
            "/api/workbench/submissions?pageSize=101",
            f"/api/workbench/submissions?page={huge_digits}",
            f"/api/workbench/submissions?pageSize=-{huge_digits}",
            "/api/workbench/audit?limit=",
            "/api/workbench/audit?offset=",
            "/api/workbench/audit?limit=0",
            "/api/workbench/audit?limit=501",
            "/api/workbench/audit?offset=-1",
            "/api/workbench/audit?offset=100001",
            f"/api/workbench/audit?limit={huge_digits}",
            f"/api/workbench/audit?offset={huge_digits}",
        )
        for p in bad_paths:
            st, body, _ = reviewer.json("GET", p)
            self.assertEqual(st, 400, f"Expected 400 for {p[:60]}, got {st} {body}")
            self.assertEqual(body["error"]["code"], "VALIDATION_ERROR")

        ok_paths = (
            "/api/workbench/submissions?page=1&pageSize=1",
            "/api/workbench/submissions?page=10000&pageSize=100",
            "/api/workbench/audit?limit=1&offset=0",
            "/api/workbench/audit?limit=500&offset=100000",
        )
        for p in ok_paths:
            st, body, _ = reviewer.json("GET", p)
            self.assertEqual(st, 200, f"Expected 200 for boundary {p}, got {st} {body}")

    def test_new_car_identity_and_queue_scope(self) -> None:
        author = self._client("contrib_a")
        path = "/api/workbench/submissions"

        def create(car, key):
            return author.json("POST", path, json_body={
                "kind": "new_car", "targetCarId": car["id"], "title": "新增车型", "carPayload": car,
            }, idempotency_key=key)

        car = build_new_unverified_car_payload("car-" + "a" * 32)
        car.update(code="SC-AAAAAAAAAAAA", model="合成新品牌 N1")
        status, saved, _ = create(car, "identity-first")
        self.assertEqual(status, 201, saved)
        self.assertEqual(create(car, "identity-first")[1]["id"], saved["id"])
        self.assertEqual(create(dict(car, id="other-car", code="XX", model="ｎ １"),
                                "identity-name")[1]["error"]["code"], "CAR_ALREADY_LISTED")
        self.assertEqual(create(dict(car, id="other-car", model="N2"),
                                "identity-code")[1]["error"]["code"], "CAR_IDENTIFIER_CONFLICT")
        base = self._get_base_car(author, "synth-unverified-suv-2026")
        self.assertEqual(create(dict(car, brand=base["brand"], model=base["model"], id="existing-car", code="XX"),
                                "identity-base")[1]["error"]["code"], "CAR_ALREADY_LISTED")
        for user in (author, self._client("reviewer_a")):
            result = user.json("GET", path + "?page=2&pageSize=1")[1]
            self.assertEqual(result["items"], [])
            self.assertEqual(result["newCars"][0]["model"], car["model"])
            self.assertNotIn("hardware", result["newCars"][0])
        self.assertEqual(self._client("contrib_b").json("GET", path)[1]["newCars"], [])
        status, updated, _ = author.json("PUT", path + "/" + saved["id"], json_body={
            "expectedVersion": saved["version"], "carPayload": dict(car, model="N2"),
        }, idempotency_key="identity-rename")
        self.assertEqual(status, 200, updated)
        self.assertEqual(updated["carPayload"]["code"], car["code"])
        status, error, _ = author.json("PUT", path + "/" + saved["id"], json_body={
            "expectedVersion": updated["version"], "carPayload": dict(car, code="different"),
        }, idempotency_key="identity-recode")
        self.assertEqual((status, error["error"]["code"]), (400, "LOCKED_FIELD"))

    def test_general_rear_choice_does_not_add_missing_tag_at_local_review(self) -> None:
        editor = self._client("contrib_a")
        car = self._get_base_car(editor, "synth-unverified-suv-2026")
        self.assertNotIn("rear-pretensioner", car["safetyTags"])
        for row in car["hardware"]["seatbelts"].values():
            row["type"] = "预紧限力式（机构未细分）"
        status, draft, _ = editor.json(
            "POST", "/api/workbench/submissions",
            json_body={"kind": "edit_car", "targetCarId": car["id"], "title": "核对前后排安全带",
                       "summaryNote": "确认预紧限力，保留原标签", "carPayload": car},
            idempotency_key="save-belt-no-rear-tag",
        )
        self.assertEqual(status, 201)
        self.assertEqual(draft["carPayload"], car)
        status, result, _ = editor.json(
            "POST", f"/api/workbench/submissions/{draft['id']}/submit",
            json_body={"expectedVersion": draft["version"]},
            idempotency_key="check-belt-no-rear-tag",
        )
        self.assertEqual(status, 200)
        self.assertEqual(result["status"], "validation_failed")
        self.assertIn("rear-pretensioner", str(result["validationErrors"]))
        self.assertEqual(result["carPayload"], car)

    def test_general_pretensioner_is_a_safety_edit_with_no_low_risk_export(self) -> None:
        car_id = "synth-unverified-suv-2026"
        payload = self._get_base_car(self._client("contrib_a"), car_id)
        for row in payload["hardware"]["seatbelts"].values():
            self.assertEqual(row, {"type": "待核实", "dlt": "unknown"})
            row["type"] = "预紧限力式（机构未细分）"
        # The catalog requires the rear tag as a separately reviewed item.
        payload["safetyTags"].append("rear-pretensioner")
        approved = self._create_submit_approve_and_verify_blocked(
            kind="edit_car", target_car_id=car_id, car_payload=payload,
            expected_status="human_approved_blocked_v1_paused", tag="general-belt",
        )
        self.assertEqual(approved["riskClass"], "v1_paused")
        self.assertEqual(approved["carPayload"], payload)

    def test_27_p1_r2_02_frontend_new_car_payload_real_backend_and_validate_cars(self) -> None:
        """P1-R2-02: Valid new-car payloads matching real frontend CarDraftEditor controls (curtainStandard/curtainType
        combinations + groupAdvice.oneLiner & recommendedTrim) pass real validate_cars.py -> submitted ->
        human_approved_blocked_v1_paused -> reject low-risk export."""
        contrib = self._client("contrib_a")
        reviewer = self._client("reviewer_a")

        valid_combos = [
            ("synth-fe-full-2027", True, "full"),
            ("synth-fe-std-unknown-2027", True, "unknown"),
            ("synth-fe-std-short-2027", True, "short"),
            ("synth-fe-unknown-2027", False, "unknown"),
            ("synth-fe-hightrim-2027", False, "high-trim-only"),
        ]
        for car_id, curtain_std, curtain_type in valid_combos:
            payload = build_new_unverified_car_payload(car_id)
            payload.update(model=car_id, code=car_id.upper())
            payload["hardware"]["airbags"]["curtainStandard"] = curtain_std
            payload["hardware"]["airbags"]["curtainType"] = curtain_type
            payload["groupAdvice"]["oneLiner"] = "由前端表单填写的待核验车型一句话摘要"
            payload["groupAdvice"]["recommendedTrim"] = "待核实起买版本"
            approved = self._create_submit_approve_and_verify_blocked(
                kind="new_car",
                target_car_id=car_id,
                car_payload=payload,
                expected_status="human_approved_blocked_v1_paused",
                tag=f"fe-{car_id}",
            )
            self.assertEqual(approved["riskClass"], "v1_paused")

        # Contradictory combinations MUST fail validate_cars.py -> validation_failed!
        bad_combos = [
            ("synth-fe-badnone-2027", True, "none", []),
            ("synth-fe-badhightrim-2027", True, "high-trim-only", []),
            ("synth-fe-badfull-2027", False, "full", []),
            ("synth-fe-badshorttag-2027", True, "short", ["standard-curtain-airbag"]),
        ]
        for idx, (car_id, curtain_std, curtain_type, tags) in enumerate(bad_combos):
            bad_payload = build_new_unverified_car_payload(car_id)
            bad_payload.update(model=car_id, code=car_id.upper())
            bad_payload["hardware"]["airbags"]["curtainStandard"] = curtain_std
            bad_payload["hardware"]["airbags"]["curtainType"] = curtain_type
            bad_payload["safetyTags"] = tags
            st_c, created, _ = contrib.json(
                "POST", "/api/workbench/submissions",
                json_body={
                    "kind": "new_car",
                    "targetCarId": bad_payload["id"],
                    "title": f"bad curtain combo {idx}",
                    "summaryNote": "n",
                    "carPayload": bad_payload,
                },
                idempotency_key=f"r202-bad-c-{idx}",
            )
            self.assertEqual(st_c, 201, created)
            st_s, sub, _ = contrib.json(
                "POST", f"/api/workbench/submissions/{created['id']}/submit",
                json_body={"expectedVersion": created["version"]},
                idempotency_key=f"r202-bad-s-{idx}",
            )
            self.assertEqual(st_s, 200)
            self.assertEqual(sub["status"], "validation_failed")
            self.assertTrue(any("curtainType" in e for e in sub["validationErrors"]), sub["validationErrors"])


    def _export_request(self, tag: str, car: str = "synth-unverified-sedan-2026") -> dict:
        approved = self._prepare_approved_low_risk_submission(
            self._client("contrib_a"), self._client("reviewer_a"), tag=tag, car_id=car,
        )
        return dict(submission_id=approved["id"], expected_version=approved["version"], idempotency_key=tag)

    def test_28_export_anchor_recovered_by_intervening_write(self) -> None:
        request = self._export_request("anchor-interleave")
        admin = self.service.auth.login_local("reviewer_a")
        with patch.object(self.service, "_sync_anchor_under_lock", side_effect=OSError("anchor unavailable")):
            with self.assertRaises(OSError):
                self.service.export_submission(admin, **request)
        self._export_request("intervening-write")
        with closing(sqlite3.connect(self.config.db_path)) as db:
            state, seq = db.execute("SELECT state, audit_event_seq FROM export_jobs").fetchone()
            self.assertEqual(state, "completed")
            self.assertGreater(db.execute("SELECT MAX(seq) FROM review_events").fetchone()[0], seq)
            self.assertEqual(db.execute("SELECT COUNT(*) FROM pending_anchor_syncs").fetchone()[0], 0)
            cached = db.execute("SELECT response_json FROM idempotency_keys WHERE action='export'").fetchone()[0]
        result = self.service.export_submission(admin, **request)
        self.assertEqual(result, json.loads(cached))
        self.assertEqual(list(self.config.export_dir.iterdir()), [Path(result["exportPath"])])
        self.assertEqual(json.loads(self.config.ledger_path.read_text())["exportCount"], 1)
        with closing(sqlite3.connect(self.config.db_path)) as db:
            self.assertEqual(db.execute("SELECT COUNT(*) FROM review_events WHERE action='exported_for_manual_pr'").fetchone()[0], 1)
        self.assertTrue(verify_audit_chain(self.config.db_path, self.config.anchor_path, hmac_secret=self.service.hmac_secret)["ok"])

    def _interrupt_export(self, window: str, request: dict) -> None:
        child = subprocess.run(
            [sys.executable, "-I", "-B", "-X", "utf8", "-c",
             "import sys; sys.path.insert(0, sys.argv[1]); "
             "from workbench_server.tests.test_workbench_e2e import interrupt_export; interrupt_export(*sys.argv[2:])",
             str(REPO_ROOT), window, str(self.repo_root), str(self.runtime_dir), self.base_commit, json.dumps(request)],
            timeout=60, capture_output=True,
        )
        self.assertEqual(child.returncode, 73, child.stderr)

    def _check_reservation_crash(self, window: str) -> None:
        request = self._export_request(window)
        other = self._export_request("other", "synth-unverified-suv-2026")
        config = replace(self.config, max_cumulative_exported_cars=1)
        self._interrupt_export(window, request)
        with closing(sqlite3.connect(config.db_path)) as db:
            state, path = db.execute("SELECT state, staging_path FROM export_jobs").fetchone()
            self.assertEqual(state, "reserved")
        ledger = json.loads(config.ledger_path.read_text())
        self.assertIn(request["submission_id"], ledger["pendingReservations"])
        self.assertEqual(Path(path).exists(), window != "reserved")
        self.assertEqual((Path(path) / "MANUAL_PR_SUMMARY.json").exists(), window == "before_commit")
        with closing(WorkbenchService(config)) as restarted:
            self.assertEqual(restarted.reconcile_incomplete_exports(), [])
            with closing(sqlite3.connect(config.db_path)) as db:
                self.assertEqual(db.execute("SELECT state FROM export_jobs").fetchone()[0], "cancelled")
            self.assertEqual(list(config.export_dir.iterdir()), [])
            ledger = json.loads(config.ledger_path.read_text())
            self.assertEqual(ledger["pendingReservations"], {})
            self.assertEqual(ledger["exportCount"], 0)
            admin = restarted.auth.login_local("reviewer_a")
            self.assertEqual(restarted.get_submission(admin, request["submission_id"])["status"], "human_approved_low_risk_ready")
            result = restarted.export_submission(admin, **other)
            self.assertEqual(result, restarted.export_submission(admin, **other))
            ledger = json.loads(config.ledger_path.read_text())
            self.assertEqual(ledger["exportCount"], 1)
            self.assertEqual(ledger["exportedSubmissionIds"], [other["submission_id"]])
            self.assertEqual(list(config.export_dir.iterdir()), [Path(result["exportPath"])])

    def test_29_crash_after_reservation(self) -> None:
        self._check_reservation_crash("reserved")

    def test_30_crash_during_staging(self) -> None:
        self._check_reservation_crash("partial")

    def test_31_crash_before_staged_commit(self) -> None:
        self._check_reservation_crash("before_commit")


    def _pause_export(self, hook: str) -> tuple:
        request = self._export_request(hook)
        admin = self.service.auth.login_local("reviewer_a")
        with patch.object(self.service, hook, side_effect=RuntimeError("pause")):
            with self.assertRaisesRegex(RuntimeError, "pause"):
                self.service.export_submission(admin, **request)
        return admin, request

    def _assert_unpublished(self) -> None:
        with closing(sqlite3.connect(self.config.db_path)) as db:
            state, stage, final = db.execute("SELECT state, staging_path, final_path FROM export_jobs").fetchone()
            self.assertEqual(state, "ledger_committed")
            self.assertTrue((Path(stage) / "MANUAL_PR_SUMMARY.json").is_file())
            self.assertFalse(Path(final).exists())
            self.assertEqual(db.execute("SELECT COUNT(*) FROM idempotency_keys WHERE action='export'").fetchone()[0], 0)

    def test_32_committed_ledger_reverified_before_publish(self) -> None:
        admin, request = self._pause_export("_test_hook_before_export_publish")
        path = self.config.ledger_path
        original = path.read_bytes()
        bad = json.loads(original)
        bad["exportCount"] += 1
        for fault in ("missing", "malformed", "nonfinite", "bad_seal", "mirror", "job"):
            with self.subTest(fault=fault), patch("workbench_server.service.publish_staged_bundle_exclusively") as publish:
                if fault == "missing":
                    path.unlink()
                elif fault == "malformed":
                    path.write_bytes(b"{")
                elif fault == "nonfinite":
                    path.write_bytes(b'{"exportCount":NaN}')
                elif fault == "bad_seal":
                    path.write_text(json.dumps(bad))
                elif fault == "mirror":
                    with closing(sqlite3.connect(self.config.db_path, isolation_level=None)) as db:
                        db.execute("UPDATE release_ledger_mirror SET export_count=5")
                else:
                    with closing(sqlite3.connect(self.config.db_path, isolation_level=None)) as db:
                        db.execute("UPDATE release_ledger_mirror SET export_count=1")
                        db.execute("UPDATE export_jobs SET committed_ledger_json='{}'")
                with closing(WorkbenchService(self.config)) as restarted:
                    with self.assertRaises(WorkbenchError) as err:
                        restarted.export_submission(admin, **request)
                    self.assertEqual((err.exception.status_code, err.exception.code), (409, "LEDGER_FROZEN"))
                    self._assert_unpublished()
                publish.assert_not_called()
                path.write_bytes(original)

    def test_33_disabled_restart_and_retry_cannot_publish(self) -> None:
        admin, request = self._pause_export("_test_hook_before_export_publish")
        self.service.set_enabled(admin, False, "maintenance")
        with patch("workbench_server.service.publish_staged_bundle_exclusively") as publish:
            with closing(WorkbenchService(self.config)) as restarted:
                with self.assertRaises(WorkbenchError) as err:
                    restarted.export_submission(admin, **request)
                self.assertEqual((err.exception.status_code, err.exception.code), (503, "WORKBENCH_DISABLED"))
                self._assert_unpublished()
                publish.assert_not_called()
        self.service.set_enabled(admin, True, "resume")
        self.assertEqual(self.service.export_submission(admin, **request)["ledgerSnapshot"]["exportCount"], 1)

    def test_34_pending_export_anchor_requires_committed_ledger(self) -> None:
        admin, request = self._pause_export("_test_hook_before_export_anchor_sync")
        self.config.ledger_path.unlink()
        with closing(WorkbenchService(self.config)) as restarted:
            with self.assertRaises(WorkbenchError) as err:
                restarted.export_submission(admin, **request)
            self.assertEqual(err.exception.code, "LEDGER_FROZEN")
            with closing(sqlite3.connect(self.config.db_path)) as db:
                self.assertEqual(db.execute("SELECT state FROM export_jobs").fetchone()[0], "published")
                self.assertEqual(db.execute("SELECT COUNT(*) FROM pending_anchor_syncs").fetchone()[0], 1)
                self.assertEqual(db.execute("SELECT COUNT(*) FROM idempotency_keys WHERE action='export'").fetchone()[0], 0)


    def _assert_binding_rejected(self) -> None:
        with patch.object(WorkbenchService, "reconcile_incomplete_exports") as exports, \
                patch.object(WorkbenchService, "_reconcile_pending_anchor_under_lock") as anchors:
            with self.assertRaises(WorkbenchError) as err:
                WorkbenchService(self.config)
            self.assertEqual((err.exception.status_code, err.exception.code), (403, "SYNTHETIC_WORKSPACE_REQUIRED"))
            exports.assert_not_called()
            anchors.assert_not_called()

    def test_35_synthetic_digest_required_before_recovery(self) -> None:
        path = self.repo_root / SYNTHETIC_WORKSPACE_MARKER
        marker = json.loads(path.read_text(encoding="utf-8"))
        for digest in ("missing", None, "", "A" * 64, "z" * 64, "0" * 63, 1, "0" * 64):
            with self.subTest(digest=digest):
                if digest == "missing":
                    del marker["catalogCanonicalSha256"]
                else:
                    marker["catalogCanonicalSha256"] = digest
                path.write_text(json.dumps(marker), encoding="utf-8")
                self._assert_binding_rejected()

    def test_36_runtime_binding_checked_before_recovery(self) -> None:
        with closing(sqlite3.connect(self.config.db_path, isolation_level=None)) as db:
            for key in ("ACTIVE_BASE_COMMIT", "SYNTHETIC_WORKSPACE_ID", "SYNTHETIC_WORKSPACE_NAME",
                        "SYNTHETIC_WORKSPACE_PATH_SHA256", "SYNTHETIC_CATALOG_SHA256"):
                with self.subTest(key=key):
                    value = db.execute("SELECT value FROM workbench_settings WHERE key=?", (key,)).fetchone()[0]
                    db.execute("UPDATE workbench_settings SET value='mismatch' WHERE key=?", (key,))
                    self._assert_binding_rejected()
                    db.execute("UPDATE workbench_settings SET value=? WHERE key=?", (value, key))
            db.execute("DELETE FROM workbench_settings WHERE key='SYNTHETIC_WORKSPACE_ID'")
            self._assert_binding_rejected()


    def test_37_retired_evidence_permission_error_retried_on_restart(self) -> None:
        user = self.service.auth.login_local("contrib_a")
        car = self._get_base_car(self._client("contrib_a"), "synth-unverified-sedan-2026")
        draft = self.service.create_submission(
            user, kind="edit_car", target_car_id=car["id"], title="retry", summary_note="",
            car_payload=car, idempotency_key="retry-create",
        )
        asset = self.service.upload_evidence(
            user, submission_id=draft["id"], raw_bytes=make_webp_bytes(), caption="retry", category="spec-sheet",
            expected_version=draft["version"], idempotency_key="retry-upload",
        )
        target, = self.config.staging_dir.glob("*.webp")
        request = dict(submission_id=draft["id"], asset_id=asset["assetId"],
                       expected_version=asset["submissionVersion"], idempotency_key="retry-delete")
        unlink = Path.unlink

        def busy(path, *args, **kwargs):
            if path == target:
                raise PermissionError("busy")
            return unlink(path, *args, **kwargs)

        with patch.object(Path, "unlink", busy):
            result = self.service.delete_evidence(user, **request)
            self.assertTrue(result["deleted"])
            self.assertTrue(target.is_file())
            with closing(sqlite3.connect(self.config.db_path)) as db:
                self.assertEqual(db.execute("SELECT deleted FROM evidence_assets").fetchone()[0], 1)
                self.assertEqual(db.execute("SELECT file_path, attempts, last_error FROM pending_file_deletions").fetchone(),
                                 (str(target), 1, "PermissionError"))
        with closing(WorkbenchService(self.config)) as restarted:
            self.assertFalse(target.exists())
            with closing(sqlite3.connect(self.config.db_path)) as db:
                self.assertEqual(db.execute("SELECT COUNT(*) FROM pending_file_deletions").fetchone()[0], 0)
            self.assertEqual(result, restarted.delete_evidence(user, **request))


    def test_38_reserve_and_cancel_mirror_interruptions_allow_same_key_retry(self) -> None:
        request = self._export_request("mirror-interrupt")
        for window in ("reserve_mirror", "cancel_mirror"):
            self._interrupt_export(window, request)
            ledger = json.loads(self.config.ledger_path.read_text())
            self.assertEqual(bool(ledger["pendingReservations"]), window == "reserve_mirror")
            self.assertEqual(ledger["exportCount"], 0)
            with closing(sqlite3.connect(self.config.db_path)) as db:
                self.assertEqual(db.execute("SELECT state FROM export_jobs").fetchone()[0], "reserved")
        with closing(WorkbenchService(self.config)) as restarted:
            admin = restarted.auth.login_local("reviewer_a")
            result = restarted.export_submission(admin, **request)
            self.assertEqual(result, restarted.export_submission(admin, **request))
            self.assertEqual(list(self.config.export_dir.iterdir()), [Path(result["exportPath"])])
            ledger = json.loads(self.config.ledger_path.read_text())
            self.assertEqual(ledger["exportCount"], 1)
            self.assertEqual(ledger["pendingReservations"], {})

    def test_39_pending_export_mismatched_event_cannot_advance_anchor(self) -> None:
        admin, request = self._pause_export("_test_hook_before_export_anchor_sync")
        before = self.config.anchor_path.read_bytes()
        with closing(sqlite3.connect(self.config.db_path, isolation_level=None)) as db:
            db.execute("UPDATE export_jobs SET audit_event_count=audit_event_count+1")
            with self.assertRaises(WorkbenchError) as err:
                self.service.export_submission(admin, **request)
            self.assertEqual(err.exception.code, "AUDIT_ANCHOR_FROZEN")
            self.assertEqual(self.config.anchor_path.read_bytes(), before)
            self.assertEqual(db.execute("SELECT state FROM export_jobs").fetchone()[0], "published")
            self.assertEqual(db.execute("SELECT COUNT(*) FROM pending_anchor_syncs").fetchone()[0], 1)
            self.assertEqual(db.execute("SELECT COUNT(*) FROM idempotency_keys WHERE action='export'").fetchone()[0], 0)


class ProfileWorkbenchTests(unittest.TestCase):
    tearDown = WorkbenchE2ETests.tearDown
    _client = WorkbenchE2ETests._client
    _get_base_car = WorkbenchE2ETests._get_base_car
    _prepare_approved_low_risk_submission = WorkbenchE2ETests._prepare_approved_low_risk_submission
    _create_submit_approve_and_verify_blocked = WorkbenchE2ETests._create_submit_approve_and_verify_blocked
    cid = "synth-unverified-suv-2026"

    def setUp(self):
        import hashlib
        from workbench_server.tests.fixtures import build_synthetic_catalog

        def with_profile():
            catalog = build_synthetic_catalog()
            car = next(c for c in catalog["cars"] if c["id"] == self.cid)
            url = "https://www.miit.gov.cn/synthetic/spec.pdf"
            car["referenceLinks"].append({"type": "official-spec", "url": url, "label": "合成资料"})
            image_url = f"/images/evidence/{self.cid}/test.webp"
            path = self.root / "synthetic_repo" / ("public" + image_url)
            path.parent.mkdir(parents=True)
            content = make_webp_bytes()
            path.write_bytes(content)
            car["evidenceImages"] = [{"url": image_url, "caption": "图示", "category": "other"}]
            sale = {"versionId": "v-1", "scope": {"kind": "all"}}
            subject = {"kind": "sale", **sale}
            pending = {"status": "pending"}
            car["safetyProfile"] = {
                "schemaVersion": 1, "currentVersionId": "v-1", "seriesId": "series-a",
                "versions": {"v-1": {"market": "CN", "modelYear": 2026, "generationId": "unknown",
                                     "revisionId": "unknown", "trims": {"t-a": "甲"}, "basisSourceIds": ["s-a"]}},
                "sources": {
                    "s-a": {"kind": "spec", "ref": {"type": "link", "linkType": "official-spec", "url": url},
                            "locator": {"page": 2}, "subject": subject, "credit": "official", "review": pending},
                    "s-b": {"kind": "photo", "ref": {"type": "image", "url": image_url,
                                                      "sha256": hashlib.sha256(content).hexdigest()},
                            "locator": {"region": "右下角"}, "subject": subject, "credit": "anonymous", "review": pending},
                    "s-c": {"kind": "crash", "ref": {"type": "report", "reportKey": "C-IASI:990002"},
                            "locator": {"page": 1}, "subject": {"kind": "sample", "reportKey": "C-IASI:990002"},
                            "credit": "agency", "review": pending},
                },
                "claims": {"c-a": {"target": {"fieldKey": "hardware.airbags.center"}, "appliesTo": sale,
                                   "result": {"kind": "availability", "value": "unknown"},
                                   "sourceIds": ["s-a", "s-b"], "review": pending}},
            }
            return catalog

        with patch("workbench_server.tests.fixtures.build_synthetic_catalog", with_profile):
            WorkbenchE2ETests.setUp(self)

    def test_profile_roundtrip_and_old_freeze(self):
        contrib, reviewer = self._client("contrib_a"), self._client("reviewer_a")
        car = self._get_base_car(contrib, self.cid)
        for i, cid in enumerate([self.cid, "synth-unverified-sedan-2026"]):
            approved = self._prepare_approved_low_risk_submission(contrib, reviewer, car_id=cid, tag=f"profile-{i}")
            st, result, _ = reviewer.json("POST", f"/api/workbench/submissions/{approved['id']}/export",
                                          json_body={"expectedVersion": approved["version"]},
                                          idempotency_key=f"profile-export-{i}")
            self.assertEqual(st, 200, result)
            raw = (Path(result["exportPath"]) / "src/data/cars.json").read_bytes()
            records = {c["id"]: c for c in json.loads(raw)["cars"]}
            self.assertEqual(records[self.cid]["safetyProfile"], car["safetyProfile"])
            self.assertNotIn("safetyProfile", records["synth-unverified-sedan-2026"])
            guard = self.service.rules._guard
            self.assertEqual(guard.digest(guard.encoded(json.loads(raw))), approved["frozenCandidateJsonSha256"])

    def test_profile_immutable_even_high_risk(self):
        client = self._client("contrib_a")
        base = self._get_base_car(client, self.cid)
        legacy = self._get_base_car(client, "synth-unverified-sedan-2026")
        deleted = copy.deepcopy(base)
        del deleted["safetyProfile"]
        profile = base["safetyProfile"]
        for i, car in enumerate([dict(legacy, safetyProfile=None), dict(legacy, safetyProfile=profile),
                                 deleted, dict(base, safetyProfile=None),
                                 dict(base, safetyProfile=dict(profile, schemaVersion=True)),
                                 dict(base, safetyProfile=dict(profile, seriesId="series-z"))]):
            st, error, _ = client.json("POST", "/api/workbench/submissions",
                json_body={"kind": "edit_car", "targetCarId": car["id"], "title": "锁定测试",
                           "summaryNote": "合成", "carPayload": car, "submissionMode": "high_risk_proposal"},
                idempotency_key=f"lock-profile-{i}")
            self.assertEqual(st, 400, error)
            self.assertEqual(error["error"]["code"], "LOCKED_FIELD")
        with patch.object(self.service.rules._guard, "SAFETY", {"hardware"}), self.assertRaises(WorkbenchError):
            self.service.rules.read_base_snapshot()

    def test_profile_dependencies_block_export(self):
        base = self._get_base_car(self._client("contrib_a"), self.cid)
        for i, group in enumerate(["referenceLinks", "evidenceImages", "crashTests", "hardware", "safetyTags"]):
            car = copy.deepcopy(base)
            if group == "hardware":
                car[group]["airbags"]["note"] = "变更备注"
            elif group == "safetyTags":
                car[group] = []
            else:
                key = {"referenceLinks": "label", "evidenceImages": "caption", "crashTests": "testedTrim"}[group]
                car[group][-1][key] = "不同说明"
            if group == "crashTests":
                st, error, _ = self._client("contrib_a").json("POST", "/api/workbench/submissions",
                    json_body={"kind": "edit_car", "targetCarId": self.cid, "title": "report", "carPayload": car},
                    idempotency_key="profile-report-locked")
                self.assertEqual(st, 400, error)
                self.assertEqual(error["error"]["code"], "LOCKED_FIELD")
                continue
            approved = self._create_submit_approve_and_verify_blocked(
                kind="edit_car", target_car_id=self.cid, car_payload=car,
                expected_status="human_approved_blocked_policy_redline", tag=f"profile-{i}")
            self.assertIn("PROFILE_PROTECTED_CHANGE", json.dumps(approved))


class WorkbenchNumericEquivalenceE2ETests(unittest.TestCase):
    """End-to-end regression for float/int numeric equivalence (75.0 vs 75, 16.0 vs 16, 19.0 vs 19)."""

    tearDown = WorkbenchE2ETests.tearDown
    _client = WorkbenchE2ETests._client
    _get_base_car = WorkbenchE2ETests._get_base_car
    cid = "leapmotor-c16-2024"

    def setUp(self) -> None:
        from workbench_server.tests.fixtures import build_synthetic_catalog as orig_catalog

        def with_float_car():
            catalog = orig_catalog()
            template = copy.deepcopy(catalog["cars"][1])
            template["id"] = self.cid
            template["brand"] = "零跑"
            template["model"] = "零跑 C16"
            template["code"] = "LP-C16-24"
            template["imageUrl"] = None
            template["crashTests"] = []
            template["referenceLinks"] = []
            template["price"] = {
                "msrpMin": 15.58,
                "msrpMax": 18.58,
                "referenceOtdMin": 15.9,
                "referenceOtdMax": 19.0,
                "note": "原始价格说明",
            }
            template["hardware"]["bodyStructure"]["highStrengthSteelRatio"] = 75.0
            template["hardware"]["bodyStructure"]["hotFormedSteelRatio"] = 16.0
            catalog["cars"].append(template)
            return catalog

        with patch("workbench_server.tests.fixtures.build_synthetic_catalog", with_float_car):
            WorkbenchE2ETests.setUp(self)

    def test_leapmotor_c16_float_int_roundtrip_stays_low_risk_and_zero_false_diff(self):
        contrib, reviewer = self._client("contrib_a"), self._client("reviewer_a")
        car = self._get_base_car(contrib, self.cid)

        # Simulate browser JSON.parse -> JSON.stringify converting 19.0 / 75.0 / 16.0 to ints 19 / 75 / 16
        # while the user ONLY edits price.note (an allowed low-risk whitelist field).
        car["price"]["referenceOtdMax"] = 19
        car["hardware"]["bodyStructure"]["highStrengthSteelRatio"] = 75
        car["hardware"]["bodyStructure"]["hotFormedSteelRatio"] = 16
        car["price"]["note"] = "仅补充终端优惠说明，未改动任何安全参数"

        st, created, _ = contrib.json(
            "POST",
            "/api/workbench/submissions",
            json_body={
                "kind": "edit_car",
                "targetCarId": self.cid,
                "title": "补充零跑 C16 价格说明",
                "summaryNote": "仅改价格备注",
                "carPayload": car,
            },
            idempotency_key="numdiff-c16-create",
        )
        self.assertEqual(st, 201, created)

        st_sub, submitted, _ = contrib.json(
            "POST",
            f"/api/workbench/submissions/{created['id']}/submit",
            json_body={"expectedVersion": created["version"]},
            idempotency_key="numdiff-c16-submit",
        )
        self.assertEqual(st_sub, 200, submitted)
        self.assertEqual(submitted["status"], "submitted")
        self.assertEqual(submitted["riskClass"], "low_risk_ready")

        struct_paths = [
            ".".join(item["path"])
            for item in submitted["diff"]["structuralDiffs"]
            if item["kind"] == "car_field"
        ]
        self.assertEqual(struct_paths, ["price.note"])
        for forbidden in (
            "price.referenceOtdMax",
            "hardware.bodyStructure.highStrengthSteelRatio",
            "hardware.bodyStructure.hotFormedSteelRatio",
        ):
            self.assertNotIn(forbidden, struct_paths)

        change_codes_paths = [
            (c["code"], c["path"]) for c in submitted["diff"]["changes"] if c["target"] == self.cid
        ]
        self.assertEqual(change_codes_paths, [("FIELD", "price.note")])

        # Full human review -> export should succeed cleanly and preserve untouched float precision.
        st_app, approved, _ = reviewer.json(
            "POST",
            f"/api/workbench/submissions/{submitted['id']}/review",
            json_body={
                "action": "approve_human",
                "reason": "已核对仅修改价格备注，无安全字段变动",
                "expectedVersion": submitted["version"],
                "expectedCandidateSha256": submitted["frozenCandidateJsonSha256"],
            },
            idempotency_key="numdiff-c16-approve",
        )
        self.assertEqual(st_app, 200, approved)
        self.assertEqual(approved["status"], "human_approved_low_risk_ready")

        st_exp, exported, _ = reviewer.json(
            "POST",
            f"/api/workbench/submissions/{approved['id']}/export",
            json_body={"expectedVersion": approved["version"]},
            idempotency_key="numdiff-c16-export",
        )
        self.assertEqual(st_exp, 200, exported)
        exported_catalog = json.loads((Path(exported["exportPath"]) / "src/data/cars.json").read_text(encoding="utf-8"))
        exported_car = next(c for c in exported_catalog["cars"] if c["id"] == self.cid)
        self.assertEqual(exported_car["price"]["note"], "仅补充终端优惠说明，未改动任何安全参数")
        self.assertEqual(exported_car["price"]["referenceOtdMax"], 19.0)
        self.assertIs(type(exported_car["price"]["referenceOtdMax"]), float)
        self.assertEqual(exported_car["hardware"]["bodyStructure"]["highStrengthSteelRatio"], 75.0)
        self.assertIs(type(exported_car["hardware"]["bodyStructure"]["highStrengthSteelRatio"]), float)
        self.assertEqual(exported_car["hardware"]["bodyStructure"]["hotFormedSteelRatio"], 16.0)
        self.assertIs(type(exported_car["hardware"]["bodyStructure"]["hotFormedSteelRatio"]), float)

        # Verify a genuine numeric change (75.0 -> 75.5) STILL triggers SAFETY & v1_paused!
        real_edit = self._get_base_car(contrib, self.cid)
        real_edit["hardware"]["bodyStructure"]["highStrengthSteelRatio"] = 75.5
        st2, created2, _ = contrib.json(
            "POST",
            "/api/workbench/submissions",
            json_body={
                "kind": "edit_car",
                "targetCarId": self.cid,
                "title": "实改高强度钢占比",
                "summaryNote": "实改 75.5",
                "carPayload": real_edit,
            },
            idempotency_key="numdiff-c16-real-create",
        )
        self.assertEqual(st2, 201, created2)
        st_sub2, submitted2, _ = contrib.json(
            "POST",
            f"/api/workbench/submissions/{created2['id']}/submit",
            json_body={"expectedVersion": created2["version"]},
            idempotency_key="numdiff-c16-real-submit",
        )
        self.assertEqual(st_sub2, 200, submitted2)
        self.assertEqual(submitted2["riskClass"], "v1_paused")
        self.assertIn(
            ("SAFETY", "hardware.bodyStructure.highStrengthSteelRatio"),
            [(c["code"], c["path"]) for c in submitted2["diff"]["changes"] if c["target"] == self.cid],
        )


if __name__ == "__main__":
    unittest.main()
