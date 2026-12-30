"""E2E and security tests for loopback-only one-time local token authentication."""
from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor
from contextlib import redirect_stderr
import copy
import io
import json
import os
from pathlib import Path
import secrets
import subprocess
import sys
import tempfile
import threading
import unittest
from unittest.mock import patch

REPO_ROOT = Path(__file__).resolve().parents[2]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from workbench_server.auth import classify_review_identity
from workbench_server.config import (
    LOCAL_TOKEN_ENV_VAR,
    WorkbenchConfig,
    format_http_origin,
)
from workbench_server.errors import WorkbenchError
from workbench_server.http_server import build_config_from_cli_args, create_workbench_server
from workbench_server.service import WorkbenchService
from workbench_server.tests.fixtures import REAL_REPO_ROOT, create_synthetic_repo
from workbench_server.tests.test_workbench_e2e import HttpTestClient, ORIGIN


class LocalTokenAuthTest(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory(prefix="safecar-local-token-")
        self.tmp_root = Path(self._tmp.name)
        self.repo_dir, self.base_commit = create_synthetic_repo(self.tmp_root)
        self.runtime_dir = self.tmp_root / "runtime"
        self.token = secrets.token_urlsafe(32)
        self._extra_servers: list[tuple[object, threading.Thread, WorkbenchService]] = []
        self.config, self.service, self.server, self._thread, self.base_url = self._start_instance(
            runtime_dir=self.runtime_dir,
            token=self.token,
        )

    def _start_instance(
        self,
        *,
        runtime_dir: Path,
        token: str,
        repo_root: Path | None = None,
        base_commit: str | None = None,
        allowed_origins: tuple[str, ...] | None = None,
    ) -> tuple[WorkbenchConfig, WorkbenchService, object, threading.Thread, str]:
        kwargs: dict = {
            "repo_root": repo_root or self.repo_dir,
            "runtime_dir": runtime_dir,
            "base_commit": base_commit or self.base_commit,
            "default_enabled": True,
            "bind_host": "127.0.0.1",
            "synthetic_demo_mode": False,
            "local_token_mode": True,
            "local_auth_token": token,
        }
        if allowed_origins is not None:
            kwargs["allowed_origins"] = allowed_origins
        cfg = WorkbenchConfig(**kwargs)
        svc = WorkbenchService(cfg)
        srv = create_workbench_server(svc, host="127.0.0.1", port=0)
        port = srv.server_address[1]
        t = threading.Thread(target=srv.serve_forever, daemon=True)
        t.start()
        return cfg, svc, srv, t, f"http://127.0.0.1:{port}"

    def _stop_instance(self, srv: object, t: threading.Thread, svc: WorkbenchService) -> None:
        srv.shutdown()  # type: ignore[attr-defined]
        srv.server_close()  # type: ignore[attr-defined]
        t.join(timeout=5)
        svc.close()

    def tearDown(self) -> None:
        for srv, t, svc in reversed(self._extra_servers):
            self._stop_instance(srv, t, svc)
        self._stop_instance(self.server, self._thread, self.service)
        self._tmp.cleanup()

    def _client(self, base_url: str | None = None) -> HttpTestClient:
        return HttpTestClient(base_url or self.base_url, self.config.session_cookie_name)

    def _login_token(
        self,
        client: HttpTestClient,
        user_id: str,
        token: object,
        *,
        origin: str | None = ORIGIN,
    ) -> tuple[int, dict]:
        status, body, _ = client.json(
            "POST",
            "/api/workbench/auth/local-token-login",
            json_body={"userId": user_id, "token": token},
            origin=origin,
            use_csrf=False,
        )
        if status == 200 and body.get("csrfToken"):
            client.csrf_token = body["csrfToken"]
        return status, body

    def test_health_reuses_only_the_pinned_summary(self) -> None:
        service = self.service
        with patch.object(service.rules, "read_base_snapshot", side_effect=WorkbenchError(409, "BASE_RECHECK_FAILED", "retry")):
            with self.assertRaises(WorkbenchError):
                service.get_health()
        with patch.object(service.rules, "read_base_snapshot", wraps=service.rules.read_base_snapshot) as reads:
            with ThreadPoolExecutor(max_workers=4) as pool:
                states = list(pool.map(lambda _: service.get_health(), range(6)))
            reads.assert_called_once_with(self.base_commit)
            self.assertTrue(all(s["enabled"] and not s["localTokenConsumed"] for s in states))
            self.assertNotIn("approvedMappingsSha256", states[0])
            states[0]["carCount"] = -1
            admin = service.auth.login_local_token("local_maintainer", self.token)
            service.set_enabled(admin, False, "合成测试")
            current = service.get_health()
            self.assertTrue(current["localTokenConsumed"])
            self.assertFalse(current["enabled"])
            self.assertEqual(current["carCount"], states[1]["carCount"])
            with patch.dict(service._binding, ACTIVE_BASE_COMMIT="mismatch"):
                with self.assertRaises(WorkbenchError) as mismatch:
                    service.get_health()
                self.assertEqual(mismatch.exception.code, "SYNTHETIC_WORKSPACE_REQUIRED")
            reads.assert_called_once_with(self.base_commit)
            catalog = service.list_base_catalog(admin)
            self.assertEqual(current["carCount"], len(catalog["cars"]))
            self.assertEqual(reads.call_count, 2)

    # 1. Non-loopback bind_host rejected fail-closed
    def test_01_rejects_non_loopback_bind_host(self) -> None:
        for bad_host in ("0.0.0.0", "::", "192.168.1.5", "example.com", ""):
            with self.subTest(bind_host=bad_host):
                with self.assertRaises(ValueError):
                    WorkbenchConfig(
                        repo_root=self.repo_dir,
                        runtime_dir=self.tmp_root / f"rt-host-{abs(hash(bad_host))}",
                        base_commit=self.base_commit,
                        bind_host=bad_host,
                        local_token_mode=True,
                        local_auth_token=self.token,
                    )

    # 2. production_cookies=True rejected fail-closed
    def test_02_rejects_production_cookies_with_local_token_mode(self) -> None:
        with self.assertRaises(ValueError):
            WorkbenchConfig(
                repo_root=self.repo_dir,
                runtime_dir=self.tmp_root / "rt-prod-cookie",
                base_commit=self.base_commit,
                bind_host="127.0.0.1",
                production_cookies=True,
                local_token_mode=True,
                local_auth_token=self.token,
            )

    # 3. synthetic_demo_mode mutually exclusive with local_token_mode
    def test_03_rejects_synthetic_demo_mode_combination(self) -> None:
        with self.assertRaises(ValueError):
            WorkbenchConfig(
                repo_root=self.repo_dir,
                runtime_dir=self.tmp_root / "rt-synth-combo",
                base_commit=self.base_commit,
                bind_host="127.0.0.1",
                synthetic_demo_mode=True,
                local_token_mode=True,
                local_auth_token=self.token,
            )

    # 4. Weak/missing/non-URL-safe token rejected without echoing token; repr hides token
    def test_04_rejects_invalid_tokens_without_echo_and_hides_in_repr(self) -> None:
        bad_tokens: list[object] = [
            None,
            "",
            "   ",
            "short_token_secret_123",
            "a" * 31,
            "SECRET_WITH_SPACE_" + "a" * 20 + " tail",
            "SECRET_WITH_SYMBOL$" + "a" * 20,
            "中文令牌" + "a" * 32,
            12345678901234567890123456789012,
        ]
        for bad in bad_tokens:
            with self.subTest(bad=type(bad).__name__):
                with self.assertRaises(ValueError) as ctx:
                    WorkbenchConfig(
                        repo_root=self.repo_dir,
                        runtime_dir=self.tmp_root / "rt-bad-tok",
                        base_commit=self.base_commit,
                        bind_host="127.0.0.1",
                        local_token_mode=True,
                        local_auth_token=bad,  # type: ignore[arg-type]
                    )
                if isinstance(bad, str) and bad.strip():
                    self.assertNotIn(bad.strip(), str(ctx.exception))

        # Providing local_auth_token when local_token_mode=False is also rejected
        with self.assertRaises(ValueError):
            WorkbenchConfig(
                repo_root=self.repo_dir,
                runtime_dir=self.tmp_root / "rt-stray-tok",
                base_commit=self.base_commit,
                bind_host="127.0.0.1",
                local_token_mode=False,
                local_auth_token=self.token,
            )

        # repr(config) must NEVER expose the token
        self.assertNotIn(self.token, repr(self.config))
        self.assertTrue(self.config.local_token_auth_allowed)

    # 5. demo_local remains 403 DEMO_AUTH_DISABLED in local_token_mode
    def test_05_demo_local_remains_disabled_in_local_token_mode(self) -> None:
        cli = self._client()
        st, body, _ = cli.json(
            "POST",
            "/api/workbench/auth/login",
            json_body={"userId": "contrib_a"},
            origin=ORIGIN,
            use_csrf=False,
        )
        self.assertEqual(st, 403)
        self.assertEqual(body["error"]["code"], "DEMO_AUTH_DISABLED")

        # Demo account also cannot log in via local-token-login endpoint (and does not consume the token!)
        st2, body2 = self._login_token(cli, "contrib_a", self.token)
        self.assertEqual(st2, 403)
        self.assertEqual(body2["error"]["code"], "INVALID_AUTH_PROVIDER")

        st_sess, sess_body, _ = cli.json("GET", "/api/workbench/session")
        self.assertEqual(st_sess, 200)
        self.assertEqual(sess_body["accounts"], [])
        self.assertTrue(sess_body["localTokenAuthEnabled"])
        self.assertFalse(sess_body["localTokenConsumed"])
        ids = {a["userId"] for a in sess_body["localTokenAccounts"]}
        self.assertEqual(ids, {"local_maintainer", "local_contributor"})

    # 6. Disabled when local_token_mode=False
    def test_06_disabled_when_local_token_mode_false(self) -> None:
        cfg_off = WorkbenchConfig(
            repo_root=self.repo_dir,
            runtime_dir=self.tmp_root / "rt-off",
            base_commit=self.base_commit,
            default_enabled=True,
            bind_host="127.0.0.1",
            local_token_mode=False,
        )
        svc_off = WorkbenchService(cfg_off)
        srv_off = create_workbench_server(svc_off, host="127.0.0.1", port=0)
        t_off = threading.Thread(target=srv_off.serve_forever, daemon=True)
        t_off.start()
        try:
            cli = HttpTestClient(f"http://127.0.0.1:{srv_off.server_address[1]}", cfg_off.session_cookie_name)
            st_h, h, _ = cli.json("GET", "/api/workbench/health")
            self.assertEqual(st_h, 200)
            self.assertFalse(h["localTokenAuthEnabled"])
            self.assertFalse(h["localTokenConsumed"])
            self.assertEqual(h["localTokenAccounts"], [])

            st_s, s, _ = cli.json("GET", "/api/workbench/session")
            self.assertEqual(st_s, 200)
            self.assertFalse(s["localTokenAuthEnabled"])
            self.assertFalse(s["localTokenConsumed"])
            self.assertEqual(s["localTokenAccounts"], [])

            st_l, err, _ = cli.json(
                "POST",
                "/api/workbench/auth/local-token-login",
                json_body={"userId": "local_maintainer", "token": self.token},
                origin=ORIGIN,
                use_csrf=False,
            )
            self.assertEqual(st_l, 403)
            self.assertEqual(err["error"]["code"], "LOCAL_TOKEN_AUTH_DISABLED")
        finally:
            self._stop_instance(srv_off, t_off, svc_off)

    # 7. Missing or disallowed Origin rejected with 403 ORIGIN_INVALID
    def test_07_requires_allowed_origin(self) -> None:
        cli = self._client()
        st_missing, body_missing = self._login_token(cli, "local_maintainer", self.token, origin=None)
        self.assertEqual(st_missing, 403)
        self.assertEqual(body_missing["error"]["code"], "ORIGIN_INVALID")

        st_evil, body_evil = self._login_token(cli, "local_maintainer", self.token, origin="https://evil.example")
        self.assertEqual(st_evil, 403)
        self.assertEqual(body_evil["error"]["code"], "ORIGIN_INVALID")

    # 8. Wrong or non-string token returns 401 INVALID_TOKEN without leaking either token
    def test_08_wrong_or_non_string_token_returns_401_without_leak(self) -> None:
        cli = self._client()
        wrong = "WRONG_TOKEN_VALUE_" + secrets.token_urlsafe(24)
        st, body = self._login_token(cli, "local_maintainer", wrong)
        self.assertEqual(st, 401)
        self.assertEqual(body["error"]["code"], "INVALID_TOKEN")
        raw = json.dumps(body, ensure_ascii=False)
        self.assertNotIn(wrong, raw)
        self.assertNotIn(self.token, raw)

        for non_str in ("", None, 12345, ["bad"], {"t": "bad"}):
            # Reset failure window before each subcase so we specifically verify 401 type handling
            self.service.auth._local_token_failures.clear()
            st_ns, body_ns = self._login_token(cli, "local_maintainer", non_str)
            self.assertEqual(st_ns, 401)
            self.assertEqual(body_ns["error"]["code"], "INVALID_TOKEN")

    # 9. Sliding-window rate limit triggers 429 TOO_MANY_ATTEMPTS after 5 failures and clears on success
    def test_09_rate_limit_triggers_429_and_clears_on_success(self) -> None:
        cli = self._client()
        # 5 consecutive wrong attempts -> 401; 6th attempt hits 429 even with valid token
        for i in range(5):
            st, body = self._login_token(cli, "local_contributor", f"bad-attempt-{i}-" + secrets.token_urlsafe(20))
            self.assertEqual(st, 401, f"attempt {i + 1} should return 401")
            self.assertEqual(body["error"]["code"], "INVALID_TOKEN")

        st_lock, body_lock = self._login_token(cli, "local_maintainer", self.token)
        self.assertEqual(st_lock, 429)
        self.assertEqual(body_lock["error"]["code"], "TOO_MANY_ATTEMPTS")
        self.assertNotIn(self.token, json.dumps(body_lock))

        # On a fresh instance, 2 wrong attempts followed by a valid login succeeds, clears failures, and consumes token
        tok2 = secrets.token_urlsafe(32)
        _, svc2, srv2, t2, url2 = self._start_instance(runtime_dir=self.runtime_dir, token=tok2)
        self._extra_servers.append((srv2, t2, svc2))
        cli2 = self._client(url2)
        for _ in range(2):
            st, body = self._login_token(cli2, "local_maintainer", "wrong-" + secrets.token_urlsafe(24))
            self.assertEqual(st, 401)
            self.assertEqual(body["error"]["code"], "INVALID_TOKEN")
        st_ok, ok_body = self._login_token(cli2, "local_maintainer", tok2)
        self.assertEqual(st_ok, 200)
        self.assertTrue(ok_body["authenticated"])
        self.assertTrue(ok_body["localTokenConsumed"])
        self.assertEqual(len(svc2.auth._local_token_failures), 0)

    # 10. Valid login rotates session_id, revokes previous session across fresh launcher restart, sets HttpOnly SameSite=Strict
    def test_10_valid_login_rotates_session_and_revokes_previous(self) -> None:
        cli = self._client()
        st1, body1 = self._login_token(cli, "local_contributor", self.token)
        self.assertEqual(st1, 200)
        self.assertEqual(body1["user"]["userId"], "local_contributor")
        self.assertEqual(body1["user"]["role"], "contributor")
        self.assertEqual(body1["user"]["authProvider"], "local_token")
        self.assertTrue(body1["localTokenConsumed"])
        self.assertTrue(body1.get("csrfToken"))
        self.assertIn("HttpOnly", cli.last_set_cookie or "")
        self.assertIn("SameSite=Strict", cli.last_set_cookie or "")
        first_sid = cli.session_cookie
        self.assertIsNotNone(first_sid)

        # Reusing the same one-time token on the same process MUST fail with 401 TOKEN_ALREADY_USED
        st_reuse, body_reuse = self._login_token(cli, "local_maintainer", self.token)
        self.assertEqual(st_reuse, 401)
        self.assertEqual(body_reuse["error"]["code"], "TOKEN_ALREADY_USED")
        self.assertEqual(cli.session_cookie, first_sid)

        # Restart launcher/service on the same runtime_dir with a fresh one-time token -> rotates sid & revokes old sid
        token2 = secrets.token_urlsafe(32)
        _, svc2, srv2, t2, url2 = self._start_instance(runtime_dir=self.runtime_dir, token=token2)
        self._extra_servers.append((srv2, t2, svc2))
        cli2 = self._client(url2)
        cli2.session_cookie = first_sid

        st2, body2 = self._login_token(cli2, "local_maintainer", token2)
        self.assertEqual(st2, 200)
        self.assertEqual(body2["user"]["userId"], "local_maintainer")
        self.assertEqual(body2["user"]["role"], "admin")
        self.assertNotEqual(cli2.session_cookie, first_sid)

        old_cli = self._client(url2)
        old_cli.session_cookie = first_sid
        st_old_sess, old_sess, _ = old_cli.json("GET", "/api/workbench/session")
        self.assertEqual(st_old_sess, 200)
        self.assertFalse(old_sess["authenticated"])
        st_old_cat, _, _ = old_cli.json("GET", "/api/workbench/catalog")
        self.assertEqual(st_old_cat, 401)

    # 11. P1-01 + P1-02 E2E: draft -> save -> AI candidate -> submit -> restart w/ new token -> approve -> export -> verify dual identity metadata + anti-self-review
    def test_11_e2e_draft_ai_candidates_review_export_identity_and_anti_self_review(self) -> None:
        contrib = self._client()
        st_c, _ = self._login_token(contrib, "local_contributor", self.token)
        self.assertEqual(st_c, 200)

        st_cat, cat, _ = contrib.json("GET", "/api/workbench/catalog")
        self.assertEqual(st_cat, 200)
        target_car = next(c for c in cat["cars"] if c["id"] == "synth-unverified-suv-2026")
        edited = copy.deepcopy(target_car)
        edited["price"]["note"] = "本机令牌登录补充价格备注"

        st_create, sub, _ = contrib.json(
            "POST",
            "/api/workbench/submissions",
            json_body={
                "kind": "edit_car",
                "targetCarId": target_car["id"],
                "title": "本机令牌测试修订",
                "summaryNote": "验证草稿/保存/AI候选/审核导出链路",
                "carPayload": edited,
            },
            idempotency_key="lt-create-1",
        )
        self.assertEqual(st_create, 201)
        sub_id = sub["id"]

        # Update draft
        edited["price"]["note"] = "本机令牌二次保存备注"
        st_upd, sub_v2, _ = contrib.json(
            "PUT",
            f"/api/workbench/submissions/{sub_id}",
            json_body={
                "expectedVersion": sub["version"],
                "title": "本机令牌测试修订 v2",
                "summaryNote": "已保存",
                "carPayload": edited,
            },
            idempotency_key="lt-upd-1",
        )
        self.assertEqual(st_upd, 200)
        self.assertEqual(sub_v2["version"], 2)

        # Submit for review
        st_sub, submitted, _ = contrib.json(
            "POST",
            f"/api/workbench/submissions/{sub_id}/submit",
            json_body={"expectedVersion": sub_v2["version"]},
            idempotency_key="lt-submit-1",
        )
        self.assertEqual(st_sub, 200)
        self.assertEqual(submitted["status"], "submitted")

        # Switch to local_maintainer via fresh launcher restart & new one-time token on the same runtime_dir
        token_maint = secrets.token_urlsafe(32)
        _, svc_m, srv_m, t_m, url_m = self._start_instance(runtime_dir=self.runtime_dir, token=token_maint)
        self._extra_servers.append((srv_m, t_m, svc_m))
        maint = self._client(url_m)
        st_m, _ = self._login_token(maint, "local_maintainer", token_maint)
        self.assertEqual(st_m, 200)

        # Approve local_contributor's submission
        st_rev, approved, _ = maint.json(
            "POST",
            f"/api/workbench/submissions/{sub_id}/review",
            json_body={
                "action": "approve_human",
                "reason": "本机双账号复核通过",
                "expectedVersion": submitted["version"],
                "expectedCandidateSha256": submitted["frozenCandidateJsonSha256"],
            },
            idempotency_key="lt-rev-1",
        )
        self.assertEqual(st_rev, 200)
        self.assertEqual(approved["status"], "human_approved_low_risk_ready")

        # P1-01 assertion 1: review_events metadata records local_token_account_separation & realIdentityTwoPersonVerified=False
        approve_events = [e for e in approved["reviewHistory"] if e["action"] == "approve_human"]
        self.assertEqual(len(approve_events), 1)
        approve_meta = approve_events[0]["metadata"]
        self.assertEqual(approve_meta["identityVerificationMode"], "local_token_account_separation")
        self.assertIs(approve_meta["realIdentityTwoPersonVerified"], False)
        self.assertIs(approve_meta["demoAccountSeparationVerified"], False)

        # Export candidate package
        st_exp, exp_res, _ = maint.json(
            "POST",
            f"/api/workbench/submissions/{sub_id}/export",
            json_body={"expectedVersion": approved["version"]},
            idempotency_key="lt-exp-1",
        )
        self.assertEqual(st_exp, 200)

        # P1-01 assertion 2: exported MANUAL_PR_SUMMARY.json (response + disk) matches audit metadata 100%
        resp_hr = exp_res["manualPrSummary"]["humanReview"]
        self.assertEqual(resp_hr["identityVerificationMode"], "local_token_account_separation")
        self.assertIs(resp_hr["realIdentityTwoPersonVerified"], False)
        self.assertIs(resp_hr["demoAccountSeparationVerified"], False)

        summary_path = Path(exp_res["exportPath"]) / "MANUAL_PR_SUMMARY.json"
        self.assertTrue(summary_path.is_file())
        disk_summary = json.loads(summary_path.read_text(encoding="utf-8"))
        self.assertEqual(disk_summary["humanReview"]["identityVerificationMode"], "local_token_account_separation")
        self.assertIs(disk_summary["humanReview"]["realIdentityTwoPersonVerified"], False)
        self.assertIs(disk_summary["humanReview"]["demoAccountSeparationVerified"], False)
        # Ensure one-time tokens never leaked into export bundle
        raw_summary = summary_path.read_text(encoding="utf-8")
        self.assertNotIn(self.token, raw_summary)
        self.assertNotIn(token_maint, raw_summary)

        # Anti-self-review redline: local_maintainer CANNOT approve its own draft!
        self_car = copy.deepcopy(target_car)
        self_car["price"]["note"] = "维护者自建草稿"
        st_sc, self_sub, _ = maint.json(
            "POST",
            "/api/workbench/submissions",
            json_body={
                "kind": "edit_car",
                "targetCarId": target_car["id"],
                "title": "维护者自建草稿",
                "summaryNote": "验证防自审",
                "carPayload": self_car,
            },
            idempotency_key="lt-self-create",
        )
        self.assertEqual(st_sc, 201)
        st_ss, self_submitted, _ = maint.json(
            "POST",
            f"/api/workbench/submissions/{self_sub['id']}/submit",
            json_body={"expectedVersion": self_sub["version"]},
            idempotency_key="lt-self-submit",
        )
        self.assertEqual(st_ss, 200)
        st_sr, self_rev_err, _ = maint.json(
            "POST",
            f"/api/workbench/submissions/{self_sub['id']}/review",
            json_body={
                "action": "approve_human",
                "reason": "尝试自审",
                "expectedVersion": self_submitted["version"],
                "expectedCandidateSha256": self_submitted["frozenCandidateJsonSha256"],
            },
            idempotency_key="lt-self-review",
        )
        self.assertEqual(st_sr, 403)
        self.assertEqual(self_rev_err["error"]["code"], "SELF_REVIEW_FORBIDDEN")

    # 12. Token never leaks into health, session, audit, SQLite, or any runtime file
    def test_12_token_never_leaks_anywhere(self) -> None:
        cli = self._client()
        st_l, login_body = self._login_token(cli, "local_maintainer", self.token)
        self.assertEqual(st_l, 200)
        _, health_body, _ = cli.json("GET", "/api/workbench/health")
        _, session_body, _ = cli.json("GET", "/api/workbench/session")
        _, audit_body, _ = cli.json("GET", "/api/workbench/audit")

        for label, payload in (
            ("login", login_body),
            ("health", health_body),
            ("session", session_body),
            ("audit", audit_body),
        ):
            self.assertNotIn(self.token, json.dumps(payload, ensure_ascii=False), f"token leaked in {label}")

        token_bytes = self.token.encode("utf-8")
        for path in self.runtime_dir.rglob("*"):
            if path.is_file():
                raw = path.read_bytes()
                self.assertNotIn(token_bytes, raw, f"token leaked into runtime file {path.name}")

    # 13. CLI env var is popped immediately, auto-generates if unset, and --token flag does not exist
    def test_13_cli_env_var_popped_auto_generated_and_no_cli_token_flag(self) -> None:
        prev = os.environ.pop(LOCAL_TOKEN_ENV_VAR, None)
        try:
            # (a) Passed via env var -> consumed & immediately popped from os.environ
            supplied = secrets.token_urlsafe(32)
            os.environ[LOCAL_TOKEN_ENV_VAR] = f"  {supplied}  "
            cfg, args = build_config_from_cli_args([
                "--repo-root", str(self.repo_dir),
                "--runtime-dir", str(self.tmp_root / "rt-cli-1"),
                "--local-token-mode",
                "--base-commit", self.base_commit,
            ])
            self.assertNotIn(LOCAL_TOKEN_ENV_VAR, os.environ)
            self.assertTrue(cfg.local_token_auth_allowed)
            self.assertEqual(cfg.local_auth_token, supplied)
            self.assertFalse(getattr(args, "_local_token_auto_generated", True))

            # (b) Unset env var -> auto-generates high-entropy in-memory token
            cfg2, args2 = build_config_from_cli_args([
                "--repo-root", str(self.repo_dir),
                "--runtime-dir", str(self.tmp_root / "rt-cli-2"),
                "--local-token-mode",
                "--base-commit", self.base_commit,
            ])
            self.assertTrue(cfg2.local_token_auth_allowed)
            self.assertIsNotNone(cfg2.local_auth_token)
            self.assertGreaterEqual(len(cfg2.local_auth_token or ""), 32)
            self.assertTrue(getattr(args2, "_local_token_auto_generated", False))

            # (c) Weak env var -> popped AND rejected fail-closed
            os.environ[LOCAL_TOKEN_ENV_VAR] = "too-short"
            with self.assertRaises(ValueError):
                build_config_from_cli_args([
                    "--repo-root", str(self.repo_dir),
                    "--runtime-dir", str(self.tmp_root / "rt-cli-3"),
                    "--local-token-mode",
                    "--base-commit", self.base_commit,
                ])
            self.assertNotIn(LOCAL_TOKEN_ENV_VAR, os.environ)

            # (d) --token CLI flag is forbidden (never accepted by argparse)
            with redirect_stderr(io.StringIO()), self.assertRaises(SystemExit) as sys_exit:
                build_config_from_cli_args([
                    "--repo-root", str(self.repo_dir),
                    "--runtime-dir", str(self.tmp_root / "rt-cli-4"),
                    "--local-token-mode",
                    "--token", supplied,
                ])
            self.assertEqual(sys_exit.exception.code, 2)
        finally:
            os.environ.pop(LOCAL_TOKEN_ENV_VAR, None)
            if prev is not None:
                os.environ[LOCAL_TOKEN_ENV_VAR] = prev

    # 14. Existing local_token session is rejected if server restarts without local_token_mode
    def test_14_session_invalidated_when_restarted_without_local_token_mode(self) -> None:
        cli = self._client()
        st, _ = self._login_token(cli, "local_maintainer", self.token)
        self.assertEqual(st, 200)
        sid = cli.session_cookie
        self.assertIsNotNone(sid)
        self.assertIsNotNone(self.service.auth.get_session(sid))

        cfg_disabled = WorkbenchConfig(
            repo_root=self.repo_dir,
            runtime_dir=self.runtime_dir,
            base_commit=self.base_commit,
            default_enabled=True,
            bind_host="127.0.0.1",
            local_token_mode=False,
        )
        svc_disabled = WorkbenchService(cfg_disabled)
        try:
            self.assertIsNone(svc_disabled.auth.get_session(sid))
        finally:
            svc_disabled.close()

    # 15. Real repository works with local_token_mode while keeping demo_local disabled and repo untouched
    def test_15_real_repo_local_token_mode_read_and_auth(self) -> None:
        head_sha = subprocess.check_output(
            ["git", "--no-replace-objects", "rev-parse", "--verify", "HEAD^{commit}"],
            cwd=str(REAL_REPO_ROOT),
            stdin=subprocess.DEVNULL,
            timeout=30,
        ).decode("ascii").strip()
        real_rt = self.tmp_root / "real-repo-runtime"
        real_token = secrets.token_urlsafe(32)
        cfg_real, svc_real, srv_real, t_real, url_real = self._start_instance(
            runtime_dir=real_rt,
            token=real_token,
            repo_root=REAL_REPO_ROOT,
            base_commit=head_sha,
        )
        try:
            cli = HttpTestClient(url_real, cfg_real.session_cookie_name)
            st_h, h, _ = cli.json("GET", "/api/workbench/health")
            self.assertEqual(st_h, 200)
            self.assertTrue(h["localTokenAuthEnabled"])
            self.assertFalse(h["localTokenConsumed"])
            self.assertFalse(h["syntheticDemoMode"])
            self.assertGreaterEqual(h["carCount"], 161)

            st_demo, demo_err, _ = cli.json(
                "POST", "/api/workbench/auth/login", json_body={"userId": "contrib_a"}, origin=ORIGIN, use_csrf=False
            )
            self.assertEqual(st_demo, 403)
            self.assertEqual(demo_err["error"]["code"], "DEMO_AUTH_DISABLED")

            st_lt, lt_body, _ = cli.json(
                "POST",
                "/api/workbench/auth/local-token-login",
                json_body={"userId": "local_maintainer", "token": real_token},
                origin=ORIGIN,
                use_csrf=False,
            )
            self.assertEqual(st_lt, 200)
            self.assertEqual(lt_body["user"]["userId"], "local_maintainer")
            self.assertEqual(lt_body["user"]["role"], "admin")
            self.assertTrue(lt_body["localTokenConsumed"])
            self.assertNotIn(real_token, json.dumps(lt_body))

            # Second login with same token returns 401 TOKEN_ALREADY_USED
            st_lt2, lt_err2, _ = cli.json(
                "POST",
                "/api/workbench/auth/local-token-login",
                json_body={"userId": "local_contributor", "token": real_token},
                origin=ORIGIN,
                use_csrf=False,
            )
            self.assertEqual(st_lt2, 401)
            self.assertEqual(lt_err2["error"]["code"], "TOKEN_ALREADY_USED")
        finally:
            self._stop_instance(srv_real, t_real, svc_real)

    # 16. P1-02: Concurrent race against the same valid one-time token allows AT MOST ONE 200; all others get 401 TOKEN_ALREADY_USED
    def test_16_single_use_token_blocks_reuse_and_concurrent_double_login(self) -> None:
        workers = 8
        barrier = threading.Barrier(workers)
        results: list[tuple[int, dict]] = []
        res_lock = threading.Lock()

        def worker(idx: int) -> None:
            cli = self._client()
            uid = "local_maintainer" if idx % 2 == 0 else "local_contributor"
            barrier.wait(timeout=5)
            st, body = self._login_token(cli, uid, self.token)
            with res_lock:
                results.append((st, body))

        threads = [threading.Thread(target=worker, args=(i,)) for i in range(workers)]
        for t in threads:
            t.start()
        for t in threads:
            t.join(timeout=15)

        self.assertEqual(len(results), workers)
        ok_res = [r for r in results if r[0] == 200]
        used_res = [r for r in results if r[0] == 401 and r[1].get("error", {}).get("code") == "TOKEN_ALREADY_USED"]
        self.assertEqual(len(ok_res), 1, f"Expected exactly 1 winning login, got {results}")
        self.assertEqual(len(used_res), workers - 1)
        for _, body in results:
            self.assertNotIn(self.token, json.dumps(body, ensure_ascii=False))

        # Both /health and /session report localTokenConsumed=True
        probe = self._client()
        _, h, _ = probe.json("GET", "/api/workbench/health")
        _, s, _ = probe.json("GET", "/api/workbench/session")
        self.assertTrue(h["localTokenConsumed"])
        self.assertTrue(s["localTokenConsumed"])

    # 17. P1-04: Canonical HTTP Origin normalization across ports {80, 5173, 5174, 7300} x loopback hosts {127.0.0.1, localhost, ::1}
    def test_17_canonical_http_origin_port_80_and_loopback_hosts(self) -> None:
        prev = os.environ.pop(LOCAL_TOKEN_ENV_VAR, None)
        try:
            for host in ("127.0.0.1", "localhost", "::1"):
                expected_host = "[::1]" if host == "::1" else host
                for port in (80, 5173, 5174, 7300):
                    with self.subTest(host=host, port=port):
                        expected = f"http://{expected_host}" if port == 80 else f"http://{expected_host}:{port}"
                        self.assertEqual(format_http_origin(host, port), expected)

                        os.environ[LOCAL_TOKEN_ENV_VAR] = secrets.token_urlsafe(32)
                        # Pass explicit :80 and bare port-80 origins to verify canonicalization
                        raw_origin = f"http://{expected_host}:{port}"
                        cfg, _ = build_config_from_cli_args([
                            "--repo-root", str(self.repo_dir),
                            "--runtime-dir", str(self.tmp_root / f"rt-orig-{host.replace(':', '_')}-{port}"),
                            "--host", host,
                            "--port", str(port),
                            "--local-token-mode",
                            "--base-commit", self.base_commit,
                            "--allowed-origin", raw_origin,
                        ])
                        self.assertIn(expected, cfg.allowed_origins)
                        if port == 80:
                            self.assertNotIn(f"http://{expected_host}:80", cfg.allowed_origins)
        finally:
            os.environ.pop(LOCAL_TOKEN_ENV_VAR, None)
            if prev is not None:
                os.environ[LOCAL_TOKEN_ENV_VAR] = prev

        # Real HTTP request carrying browser-canonical port-80 Origin ("http://127.0.0.1") succeeds against configured server
        tok80 = secrets.token_urlsafe(32)
        os.environ[LOCAL_TOKEN_ENV_VAR] = tok80
        cfg80, _ = build_config_from_cli_args([
            "--repo-root", str(self.repo_dir),
            "--runtime-dir", str(self.tmp_root / "rt-orig-live-80"),
            "--host", "127.0.0.1",
            "--port", "8787",
            "--local-token-mode",
            "--base-commit", self.base_commit,
            "--allowed-origin", "http://127.0.0.1",
            "--allowed-origin", "http://localhost:80",
            "--allowed-origin", "http://[::1]:80",
        ])
        self.assertIn("http://127.0.0.1", cfg80.allowed_origins)
        self.assertIn("http://localhost", cfg80.allowed_origins)
        self.assertIn("http://[::1]", cfg80.allowed_origins)

        svc80 = WorkbenchService(cfg80)
        srv80 = create_workbench_server(svc80, host="127.0.0.1", port=0)
        t80 = threading.Thread(target=srv80.serve_forever, daemon=True)
        t80.start()
        try:
            cli80 = HttpTestClient(f"http://127.0.0.1:{srv80.server_address[1]}", cfg80.session_cookie_name)
            st_ok, body_ok, _ = cli80.json(
                "POST",
                "/api/workbench/auth/local-token-login",
                json_body={"userId": "local_maintainer", "token": tok80},
                origin="http://127.0.0.1",
                use_csrf=False,
            )
            self.assertEqual(st_ok, 200)
            self.assertTrue(body_ok["authenticated"])

            st_evil, body_evil, _ = cli80.json(
                "POST",
                "/api/workbench/auth/local-token-login",
                json_body={"userId": "local_maintainer", "token": tok80},
                origin="http://evil.example",
                use_csrf=False,
            )
            self.assertEqual(st_evil, 403)
            self.assertEqual(body_evil["error"]["code"], "ORIGIN_INVALID")
        finally:
            self._stop_instance(srv80, t80, svc80)

    # 18. P1-01: Identity classification strictly separates demo_local, local_token, and real external providers
    def test_18_identity_classification_three_modes_consistency(self) -> None:
        self.assertEqual(
            classify_review_identity("demo_local", "demo_local"),
            {
                "identityVerificationMode": "synthetic_demo_only",
                "realIdentityTwoPersonVerified": False,
                "demoAccountSeparationVerified": True,
            },
        )
        self.assertEqual(
            classify_review_identity("demo_local", "github_oauth"),
            {
                "identityVerificationMode": "synthetic_demo_only",
                "realIdentityTwoPersonVerified": False,
                "demoAccountSeparationVerified": True,
            },
        )
        self.assertEqual(
            classify_review_identity("local_token", "local_token"),
            {
                "identityVerificationMode": "local_token_account_separation",
                "realIdentityTwoPersonVerified": False,
                "demoAccountSeparationVerified": False,
            },
        )
        self.assertEqual(
            classify_review_identity("local_token", "github_oauth"),
            {
                "identityVerificationMode": "local_token_account_separation",
                "realIdentityTwoPersonVerified": False,
                "demoAccountSeparationVerified": False,
            },
        )
        self.assertEqual(
            classify_review_identity("github_oauth", "oidc"),
            {
                "identityVerificationMode": "external_authenticated_two_person",
                "realIdentityTwoPersonVerified": True,
                "demoAccountSeparationVerified": False,
            },
        )


if __name__ == "__main__":
    unittest.main()
