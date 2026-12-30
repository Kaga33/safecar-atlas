"""Offline unit tests for scripts/start_local_workbench.py (pure stdlib, zero network, zero repo writes)."""
from __future__ import annotations

import hashlib
import io
import os
from pathlib import Path
import secrets
import sqlite3
import sys
import tempfile
import unittest
from unittest.mock import MagicMock, patch

REPO_ROOT = Path(__file__).resolve().parents[2]
SCRIPTS_DIR = Path(__file__).resolve().parents[1]
for p in (str(REPO_ROOT), str(SCRIPTS_DIR)):
    if p not in sys.path:
        sys.path.insert(0, p)

import start_local_workbench as launcher
from workbench_server.config import LOCAL_TOKEN_ENV_VAR, format_http_origin
from workbench_server.db import init_database
from workbench_server.errors import WorkbenchError
from workbench_server.http_server import build_config_from_cli_args


class StartLocalWorkbenchTests(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory(prefix="safecar-launcher-test-")
        self.tmp_root = Path(self._tmp.name)

    def tearDown(self) -> None:
        self._tmp.cleanup()

    def test_01_default_runtime_dir_resolves_outside_repo(self) -> None:
        default_rt = launcher.resolve_default_runtime_dir(REPO_ROOT)
        self.assertEqual(default_rt, REPO_ROOT.resolve().parent / ".safecar-atlas-workbench-runtime")
        self.assertFalse(default_rt.is_relative_to(REPO_ROOT.resolve()))

        cfg = launcher.validate_launch_options(
            repo_root=REPO_ROOT,
            runtime_dir=None,
            host="127.0.0.1",
            port=8787,
            vite_port=5173,
        )
        self.assertEqual(cfg.runtime_dir, default_rt)
        self.assertEqual(cfg.workbench_url, "http://127.0.0.1:5173/workbench")
        self.assertEqual(cfg.backend_base_url, "http://127.0.0.1:8787")

    def test_02_rejects_in_repo_runtime_dir(self) -> None:
        for inside in (REPO_ROOT, REPO_ROOT / ".workbench-runtime", REPO_ROOT / "src" / "tmp"):
            with self.subTest(runtime_dir=str(inside)):
                with self.assertRaises(WorkbenchError):
                    launcher.validate_launch_options(
                        repo_root=REPO_ROOT,
                        runtime_dir=inside,
                        host="127.0.0.1",
                        port=8787,
                        vite_port=5173,
                    )

    def test_03_rejects_non_loopback_host_and_invalid_ports(self) -> None:
        for bad_host in ("0.0.0.0", "192.168.0.10", "example.com", "127.0.0.2", ""):
            with self.subTest(host=bad_host):
                with self.assertRaises(ValueError):
                    launcher.validate_launch_options(
                        repo_root=REPO_ROOT,
                        runtime_dir=self.tmp_root / "rt",
                        host=bad_host,
                        port=8787,
                        vite_port=5173,
                    )

        with self.assertRaises(ValueError):
            launcher.validate_launch_options(
                repo_root=REPO_ROOT,
                runtime_dir=self.tmp_root / "rt",
                host="127.0.0.1",
                port=8787,
                vite_port=8787,
            )

        with self.assertRaises(ValueError):
            launcher.validate_launch_options(
                repo_root=REPO_ROOT,
                runtime_dir=self.tmp_root / "rt",
                host="127.0.0.1",
                port=0,
                vite_port=5173,
            )

    def test_04_backend_command_has_no_plaintext_token_and_uses_private_env(self) -> None:
        cfg = launcher.validate_launch_options(
            repo_root=REPO_ROOT,
            runtime_dir=self.tmp_root / "rt-backend",
            host="127.0.0.1",
            port=8787,
            vite_port=5173,
        )
        token = launcher.generate_one_time_token()
        self.assertGreaterEqual(len(token), 32)

        cmd = launcher.build_backend_command(cfg, python_executable="/usr/bin/python3")
        self.assertEqual(cmd[1:5], ["-B", "-X", "utf8", "-m"])
        self.assertIn("--local-token-mode", cmd)
        self.assertIn("--enable", cmd)
        self.assertNotIn("--synthetic-demo-mode", cmd)
        self.assertFalse(any("--token" in arg for arg in cmd))
        self.assertFalse(any(token in arg for arg in cmd))

        env = launcher.build_backend_env(token, base_env={"PATH": "/usr/bin"})
        self.assertEqual(env[LOCAL_TOKEN_ENV_VAR], token)
        self.assertRegex(env[launcher.LAUNCH_ID_ENV_VAR], r"^[a-f0-9]{32}$")
        self.assertNotEqual(env[launcher.LAUNCH_ID_ENV_VAR], token)
        self.assertNotEqual(env[launcher.LAUNCH_ID_ENV_VAR], launcher.build_backend_env(token)[launcher.LAUNCH_ID_ENV_VAR])
        self.assertEqual(env["PYTHONDONTWRITEBYTECODE"], "1")
        # Parent environment is never mutated
        self.assertNotIn(LOCAL_TOKEN_ENV_VAR, os.environ)

    def test_05_vite_env_never_receives_local_token_and_platform_command(self) -> None:
        cfg = launcher.validate_launch_options(
            repo_root=REPO_ROOT,
            runtime_dir=self.tmp_root / "rt-vite",
            host="127.0.0.1",
            port=8787,
            vite_port=5173,
        )
        token = launcher.generate_one_time_token()
        vite_env = launcher.build_vite_env(
            cfg,
            base_env={"PATH": "/usr/bin", LOCAL_TOKEN_ENV_VAR: token, launcher.LAUNCH_ID_ENV_VAR: "stale"},
        )
        self.assertNotIn(LOCAL_TOKEN_ENV_VAR, vite_env)
        self.assertNotIn(launcher.LAUNCH_ID_ENV_VAR, vite_env)
        self.assertEqual(vite_env["VITE_WORKBENCH_ENABLED"], "true")
        self.assertEqual(vite_env["VITE_WORKBENCH_API_BASE"], "http://127.0.0.1:8787")

        win_cmd = launcher.build_vite_command(cfg, is_windows=True)
        posix_cmd = launcher.build_vite_command(cfg, is_windows=False)
        self.assertEqual(win_cmd[:7], ["npm.cmd", "run", "dev", "--", "--host", "127.0.0.1", "--port"])
        self.assertEqual(posix_cmd[:7], ["npm", "run", "dev", "--", "--host", "127.0.0.1", "--port"])
        self.assertFalse(any(token in arg for arg in win_cmd + posix_cmd))

    def test_browser_opt_in_only_opens_the_fixed_workbench_path(self) -> None:
        cfg = launcher.validate_launch_options(
            repo_root=REPO_ROOT, runtime_dir=self.tmp_root / "rt-browser",
            host="127.0.0.1", port=8788, vite_port=5174,
        )
        for win in (True, False):
            default = launcher.build_vite_command(cfg, is_windows=win)
            self.assertEqual(default[-2:], ["5174", "--strictPort"])
            self.assertNotIn("--open", default)
            self.assertEqual(
                launcher.build_vite_command(cfg, is_windows=win, open_browser=True),
                [*default, "--open", "/workbench"],
            )
        self.assertFalse(launcher.parse_args([]).open_browser)
        self.assertTrue(launcher.parse_args(["--open-browser"]).open_browser)

    def test_check_does_not_open_browser_or_start_processes(self) -> None:
        target = self.tmp_root / "check-browser"
        with patch.object(launcher, "run_self_check", return_value={
            "host": "127.0.0.1", "port": 8787, "vitePort": 5173, "baseCommit": "a" * 40,
            "runtimeDir": str(target), "changedRules": [],
        }), patch.object(launcher.subprocess, "Popen") as popen, patch("sys.stdout", io.StringIO()):
            self.assertEqual(launcher.main(["--check", "--open-browser", "--runtime-dir", str(target)]), 0)
            popen.assert_not_called()
        self.assertFalse(target.exists())

    def test_browser_launch_uses_default_handler_without_token_or_script(self) -> None:
        with (
            patch.object(launcher.socket, "socket"),
            patch.dict(os.environ, {"BROWSER": "example.js", "BROWSER_ARGS": "--example"}),
            patch.object(launcher, "checked_head", return_value="a" * 40),
            patch.object(launcher.TrustedRulesEngine, "working_rule_changes", return_value=["scripts/validate_cars.py"]),
            patch("sys.stderr", io.StringIO()) as warnings,
            patch.object(launcher.shutil, "which", return_value="/mock/npm"),
            patch.object(launcher.subprocess, "Popen") as spawn,
            patch.object(launcher, "wait_for_backend_health", return_value={"baseCommit": "a" * 40}),
            patch.object(launcher, "print_usage_banner"),
            patch.object(launcher, "terminate_process_tree"),
            patch("sys.stdout", io.StringIO()),
        ):
            spawn.return_value.poll.side_effect = KeyboardInterrupt
            self.assertEqual(launcher.main(["--open-browser", "--runtime-dir", str(self.tmp_root / "rt")]), 0)
            self.assertEqual(os.environ["BROWSER"], "example.js")
        backend, vite = spawn.call_args_list
        self.assertIn("RULES_BASELINE_MISMATCH", warnings.getvalue())
        self.assertIn("scripts/validate_cars.py", warnings.getvalue())
        token = backend.kwargs["env"][LOCAL_TOKEN_ENV_VAR]
        self.assertEqual(vite.args[0][-3:], ["--strictPort", "--open", "/workbench"])
        self.assertNotIn(token, str(vite.args))
        for name in ("BROWSER", "BROWSER_ARGS"):
            self.assertEqual(vite.kwargs["env"][name], "")
        self.assertNotIn(LOCAL_TOKEN_ENV_VAR, vite.kwargs["env"])

    def test_health_has_to_belong_to_this_live_child(self) -> None:
        expected = "a" * 32
        url = "http://127.0.0.1:8787/api/workbench/health"
        with patch.object(launcher.urllib.request, "build_opener") as make:
            process = MagicMock()
            process.poll.return_value = None
            response = make.return_value.open.return_value.__enter__.return_value
            response.status = 200
            response.read.return_value = b'{"localTokenAuthEnabled": true}'
            for headers in ({}, {launcher.LAUNCH_ID_HEADER: "b" * 32}):
                response.headers = headers
                with self.assertRaisesRegex(RuntimeError, "本次启动"):
                    launcher.wait_for_backend_health(url, process, launch_id=expected)
            response.read.assert_not_called()
            response.headers = {launcher.LAUNCH_ID_HEADER: expected}
            response.read.return_value = b'{"localTokenAuthEnabled": true}'.ljust(65537)
            with self.assertRaisesRegex(RuntimeError, "自检响应超限"):
                launcher.wait_for_backend_health(url, process, launch_id=expected)
            response.read.assert_called_with(65537)
            response.read.return_value = b'{"localTokenAuthEnabled": true}'
            self.assertTrue(launcher.wait_for_backend_health(url, process, launch_id=expected)["localTokenAuthEnabled"])
            process.poll.side_effect = [None, 1]
            with self.assertRaisesRegex(RuntimeError, "自检期间退出"):
                launcher.wait_for_backend_health(url, process, launch_id=expected)
            with self.assertRaisesRegex(RuntimeError, "跳转"):
                make.call_args.args[1].redirect_request(None, None, 302, "", {}, "https://example.invalid/")

    def test_repeated_launch_stops_before_new_token_or_browser(self) -> None:
        for port in (8787, 5173):
            with (
                self.subTest(port=port),
                patch.object(launcher, "checked_head", return_value="a" * 40),
                patch.object(launcher.socket, "socket") as socket_factory,
                patch.object(launcher, "generate_one_time_token") as token,
                patch.object(launcher.subprocess, "Popen") as spawn,
                patch("sys.stderr", io.StringIO()) as err,
            ):
                busy = OSError(launcher.errno.EADDRINUSE, "busy")
                bind = socket_factory.return_value.__enter__.return_value.bind
                bind.side_effect = [busy] if port == 8787 else [None, busy]
                self.assertEqual(launcher.main(["--open-browser", "--runtime-dir", str(self.tmp_root / "rt")]), 1)
                self.assertIn(f"端口 {port} 已被占用", err.getvalue())
                token.assert_not_called()
                spawn.assert_not_called()

    def test_06_custom_vite_port_adds_loopback_allowed_origin(self) -> None:
        cfg = launcher.validate_launch_options(
            repo_root=REPO_ROOT,
            runtime_dir=self.tmp_root / "rt-custom-port",
            host="127.0.0.1",
            port=8788,
            vite_port=5174,
        )
        cmd = launcher.build_backend_command(cfg)
        self.assertIn("--allowed-origin", cmd)
        self.assertIn("http://127.0.0.1:5174", cmd)
        self.assertIn("http://localhost:5174", cmd)

    def test_07_check_mode_succeeds_read_only_without_creating_runtime_dir(self) -> None:
        rt_dir = self.tmp_root / "never-created-runtime"
        buf = io.StringIO()
        with patch.object(launcher.shutil, "which", return_value="/mock/npm"), patch("sys.stdout", buf):
            rc = launcher.main([
                "--repo-root", str(REPO_ROOT),
                "--runtime-dir", str(rt_dir),
                "--host", "127.0.0.1",
                "--port", "8787",
                "--vite-port", "5173",
                "--check",
            ])
        self.assertEqual(rc, 0)
        self.assertIn("LOCAL_WORKBENCH_CHECK_PASS", buf.getvalue())
        self.assertFalse(rt_dir.exists(), "--check must be strictly read-only and never create runtime_dir")

    def test_08_cli_rejects_bad_host_or_in_repo_runtime_with_exit_code_2(self) -> None:
        err_buf = io.StringIO()
        with patch("sys.stderr", err_buf):
            rc_host = launcher.main(["--host", "0.0.0.0", "--runtime-dir", str(self.tmp_root / "rt"), "--check"])
        self.assertEqual(rc_host, 2)
        self.assertIn("non-loopback", err_buf.getvalue())

        err_buf2 = io.StringIO()
        with patch("sys.stderr", err_buf2):
            rc_inrepo = launcher.main(["--runtime-dir", str(REPO_ROOT / "inside-rt"), "--check"])
        self.assertEqual(rc_inrepo, 2)
        self.assertIn("outside repo_root", err_buf2.getvalue())

    def test_09_existing_runtime_db_matching_head_passes_check_read_only(self) -> None:
        head_sha = launcher.resolve_git_head(REPO_ROOT)
        rt_dir = self.tmp_root / "rt-matching-head"
        db_path = rt_dir / "workbench.sqlite3"
        init_database(
            db_path,
            default_enabled=True,
            binding={"ACTIVE_BASE_COMMIT": head_sha, "WORKSPACE_MODE": "external"},
            local_token_mode=True,
        )
        before_sha = hashlib.sha256(db_path.read_bytes()).hexdigest()

        out_buf = io.StringIO()
        with patch.object(launcher.shutil, "which", return_value="/mock/npm"), patch("sys.stdout", out_buf):
            rc = launcher.main([
                "--repo-root", str(REPO_ROOT),
                "--runtime-dir", str(rt_dir),
                "--check",
            ])
        self.assertEqual(rc, 0)
        self.assertIn("LOCAL_WORKBENCH_CHECK_PASS", out_buf.getvalue())
        self.assertEqual(hashlib.sha256(db_path.read_bytes()).hexdigest(), before_sha)
        self.assertEqual(list(rt_dir.iterdir()), [db_path])

    def test_10_existing_runtime_db_stale_base_commit_fails_check_and_startup_without_modifying_db(self) -> None:
        head_sha = launcher.resolve_git_head(REPO_ROOT)
        stale_sha = "a" * 40 if head_sha != "a" * 40 else "b" * 40
        rt_dir = self.tmp_root / "rt-stale-head"
        db_path = rt_dir / "workbench.sqlite3"
        init_database(
            db_path,
            default_enabled=True,
            binding={"ACTIVE_BASE_COMMIT": stale_sha, "WORKSPACE_MODE": "external"},
            local_token_mode=True,
        )
        before_bytes = db_path.read_bytes()
        expected_suggestion = str(rt_dir.parent / f"{launcher.DEFAULT_RUNTIME_DIRNAME}-{head_sha[:12]}")

        # (a) --check MUST fail non-zero with clear guidance and zero DB mutation
        err_check = io.StringIO()
        with patch.object(launcher.shutil, "which", return_value="/mock/npm"), patch("sys.stderr", err_check):
            rc_check = launcher.main([
                "--repo-root", str(REPO_ROOT),
                "--runtime-dir", str(rt_dir),
                "--check",
            ])
        self.assertNotEqual(rc_check, 0)
        msg_check = err_check.getvalue()
        self.assertIn(str(db_path), msg_check)
        self.assertIn(stale_sha, msg_check)
        self.assertIn(head_sha, msg_check)
        self.assertIn(expected_suggestion, msg_check)
        self.assertEqual(db_path.read_bytes(), before_bytes)

        # (b) Normal startup preflight MUST also fail non-zero BEFORE spawning any server subprocess and without touching DB
        err_start = io.StringIO()
        with (
            patch.object(launcher, "resolve_git_head", return_value=head_sha),
            patch.object(launcher.subprocess, "Popen") as mock_popen,
            patch("sys.stderr", err_start),
        ):
            rc_start = launcher.main([
                "--repo-root", str(REPO_ROOT),
                "--runtime-dir", str(rt_dir),
            ])
        self.assertNotEqual(rc_start, 0)
        mock_popen.assert_not_called()
        msg_start = err_start.getvalue()
        self.assertIn(str(db_path), msg_start)
        self.assertIn(stale_sha, msg_start)
        self.assertIn(head_sha, msg_start)
        self.assertIn(expected_suggestion, msg_start)
        self.assertEqual(db_path.read_bytes(), before_bytes)
        self.assertEqual(list(rt_dir.iterdir()), [db_path])

    def test_check_does_not_ignore_pending_wal_or_touch_its_index(self) -> None:
        head = launcher.resolve_git_head(REPO_ROOT)
        runtime = self.tmp_root / "pending"
        db = runtime / "workbench.sqlite3"
        init_database(db, default_enabled=True, binding={
            "ACTIVE_BASE_COMMIT": head, "WORKSPACE_MODE": "external",
        }, local_token_mode=True)
        writer = sqlite3.connect(db)
        try:
            # Only the log contains the new binding. Reading the main file alone
            # would wrongly accept HEAD. Leave the writer open without checkpointing.
            other = "f" * 40 if head != "f" * 40 else "e" * 40
            writer.execute("UPDATE workbench_settings SET value=? WHERE key='ACTIVE_BASE_COMMIT'", (other,))
            writer.commit()
            before = {p.name: p.read_bytes() for p in runtime.iterdir()}
            self.assertTrue(before["workbench.sqlite3-wal"])
            with patch("sys.stderr", io.StringIO()) as err:
                self.assertEqual(launcher.main(["--runtime-dir", str(runtime), "--check"]), 1)
            self.assertIn("WAL", err.getvalue())
            self.assertEqual({p.name: p.read_bytes() for p in runtime.iterdir()}, before)
            # A normal launch still lets SQLite inspect the full transaction log.
            with patch.object(launcher, "checked_head", return_value=head), \
                    patch.object(launcher.subprocess, "Popen") as spawn, patch("sys.stderr", io.StringIO()) as err:
                self.assertEqual(launcher.main(["--runtime-dir", str(runtime)]), 1)
                self.assertIn(other, err.getvalue())
                spawn.assert_not_called()
        finally:
            writer.close()

    def test_read_only_probe_respects_a_closed_wal_and_rechecks_file_state(self) -> None:
        runtime = self.tmp_root / "closed"
        db = runtime / "workbench.sqlite3"
        init_database(db, default_enabled=True, binding={
            "ACTIVE_BASE_COMMIT": "f" * 40, "WORKSPACE_MODE": "external",
        }, local_token_mode=True)
        # Earlier launcher versions left empty logs and the WAL index behind.
        (runtime / "workbench.sqlite3-wal").touch()
        (runtime / "workbench.sqlite3-shm").write_bytes(b"retained")
        before = {p.name: p.read_bytes() for p in runtime.iterdir()}
        self.assertEqual(launcher.check_existing_runtime_db(runtime, "f" * 40)["baseCommit"], "f" * 40)
        state = launcher.inspect_runtime_database(db)
        with patch.object(launcher, "inspect_runtime_database", side_effect=[state, {"": state[""]}]):
            with self.assertRaisesRegex(RuntimeError, "变化"):
                launcher.check_existing_runtime_db(runtime, "f" * 40)
        self.assertEqual({p.name: p.read_bytes() for p in runtime.iterdir()}, before)

    def test_missing_mode_is_not_a_matching_external_workspace(self) -> None:
        runtime = self.tmp_root / "no-mode"
        db = runtime / "workbench.sqlite3"
        init_database(db, default_enabled=True, binding={"ACTIVE_BASE_COMMIT": "c" * 40}, local_token_mode=True)
        before = db.read_bytes()
        with self.assertRaisesRegex(RuntimeError, "模式不匹配"):
            launcher.check_existing_runtime_db(runtime, "c" * 40)
        self.assertEqual(list(runtime.iterdir()), [db])
        self.assertEqual(db.read_bytes(), before)

    def test_check_and_start_refuse_orphaned_database_files(self) -> None:
        for name in ("workbench.sqlite3-wal", "workbench.sqlite3-shm", "workbench.sqlite3-journal",
                     "audit_anchor.json", "release_ledger.json"):
            with self.subTest(name=name):
                runtime = self.tmp_root / name
                runtime.mkdir()
                leftover = runtime / name
                leftover.write_bytes(b"retained")
                with patch.object(launcher, "checked_head", return_value="a" * 40), \
                        patch.object(launcher.subprocess, "Popen") as spawn, patch("sys.stderr", io.StringIO()):
                    for mode in (["--check"], []):
                        self.assertEqual(launcher.main(["--runtime-dir", str(runtime), *mode]), 1)
                    spawn.assert_not_called()
                self.assertEqual(list(runtime.iterdir()), [leftover])
                self.assertEqual(leftover.read_bytes(), b"retained")

    def test_check_and_start_preserve_orphaned_attachments_and_exports(self) -> None:
        for folder, name in (("staging", "draft/image.webp"), ("exports", "bundle/candidate.json"),
                             ("exports", ".pending"), ("staging", "only-directory/")):
            with self.subTest(folder=folder, name=name), tempfile.TemporaryDirectory() as tmp:
                runtime = Path(tmp)
                item = runtime / folder / name
                if name.endswith("/"):
                    item.mkdir(parents=True)
                else:
                    item.parent.mkdir(parents=True)
                    item.write_bytes(b"retained")
                before = {p: p.stat().st_mtime_ns for p in runtime.rglob("*")}
                for mode in (["--check"], []):
                    with patch.object(launcher, "checked_head", return_value="a" * 40), \
                            patch.object(launcher, "generate_one_time_token") as token, \
                            patch.object(launcher.subprocess, "Popen") as spawn, patch("sys.stderr", io.StringIO()) as err:
                        self.assertEqual(launcher.main(["--runtime-dir", tmp, *mode]), 1)
                        self.assertIn("RUNTIME_DB_MISSING", err.getvalue())
                        self.assertNotIn(item.name, err.getvalue())
                        spawn.assert_not_called()
                        token.assert_not_called()
                self.assertEqual({p: p.stat().st_mtime_ns for p in runtime.rglob("*")}, before)
                if item.is_file():
                    self.assertEqual(item.read_bytes(), b"retained")

    def test_working_rule_diagnostic_never_executes_rules_or_creates_cache(self) -> None:
        repo = self.tmp_root / "checkout"
        runtime = self.tmp_root / "runtime"
        (repo / "src/data").mkdir(parents=True)
        (repo / "src/data/cars.json").write_bytes(b"{}")
        (repo / "package.json").write_bytes(b"{}")
        (repo / "scripts").mkdir()
        rules = {"scripts/catalog_guard.py": b"raise RuntimeError()\n",
                 "scripts/validate_cars.py": b"raise SystemExit()\n"}
        for name, content in rules.items():
            (repo / name).write_bytes(content.replace(b"\n", b"\r\n"))
        for changed in (False, True):
            if changed:
                for name in rules:
                    (repo / name).write_bytes(b"raise AssertionError()\n")
            with (
                self.subTest(changed=changed),
                patch.object(launcher, "checked_head", return_value="d" * 40),
                patch.object(launcher.TrustedRulesEngine, "_read_rules_from_git_commit", return_value=rules),
                patch.object(launcher.shutil, "which", return_value="/mock/npm"),
                patch("sys.stdout", io.StringIO()) as out, patch("sys.stderr", io.StringIO()) as err,
            ):
                self.assertEqual(launcher.main(["--repo-root", str(repo), "--runtime-dir", str(runtime), "--check"]), 0)
                self.assertIn("working_rules=modified" if changed else "working_rules=match", out.getvalue())
                if changed:
                    self.assertIn("RULES_BASELINE_MISMATCH", err.getvalue())
                    for name in rules:
                        self.assertIn(name, err.getvalue())
                    self.assertNotIn(str(repo), err.getvalue())
                else:
                    self.assertEqual(err.getvalue(), "")
                self.assertFalse(runtime.exists())

    def test_11_canonical_http_origin_consistency_across_ports_and_loopback_hosts(self) -> None:
        head_sha = launcher.resolve_git_head(REPO_ROOT)
        prev = os.environ.pop(LOCAL_TOKEN_ENV_VAR, None)
        try:
            for host in ("127.0.0.1", "localhost", "::1"):
                host_label = "[::1]" if host == "::1" else host
                for vite_port in (80, 5173, 5174, 7300):
                    with self.subTest(host=host, vite_port=vite_port):
                        backend_port = 8787
                        cfg = launcher.validate_launch_options(
                            repo_root=REPO_ROOT,
                            runtime_dir=self.tmp_root / f"rt-orig-{host.replace(':', '_')}-{vite_port}",
                            host=host,
                            port=backend_port,
                            vite_port=vite_port,
                        )
                        expected_origin = f"http://{host_label}" if vite_port == 80 else f"http://{host_label}:{vite_port}"
                        self.assertEqual(format_http_origin(host, vite_port), expected_origin)
                        self.assertEqual(cfg.workbench_origin, expected_origin)
                        self.assertEqual(cfg.workbench_url, f"{expected_origin}/workbench")
                        if vite_port == 80:
                            self.assertNotIn(":80", cfg.workbench_origin)
                            self.assertNotIn(":80", cfg.workbench_url)

                        # Build backend CLI command and parse it with real http_server.build_config_from_cli_args
                        cmd = launcher.build_backend_command(cfg)
                        cli_args = cmd[cmd.index("workbench_server.http_server") + 1 :]
                        os.environ[LOCAL_TOKEN_ENV_VAR] = secrets.token_urlsafe(32)
                        backend_cfg, _ = build_config_from_cli_args([*cli_args, "--base-commit", head_sha])
                        self.assertIn(
                            cfg.workbench_origin,
                            backend_cfg.allowed_origins,
                            f"Origin {cfg.workbench_origin} missing from {backend_cfg.allowed_origins}",
                        )
                        if host in ("127.0.0.1", "localhost"):
                            self.assertIn(format_http_origin("127.0.0.1", vite_port), backend_cfg.allowed_origins)
                            self.assertIn(format_http_origin("localhost", vite_port), backend_cfg.allowed_origins)
        finally:
            os.environ.pop(LOCAL_TOKEN_ENV_VAR, None)
            if prev is not None:
                os.environ[LOCAL_TOKEN_ENV_VAR] = prev

    def test_12_per_commit_selects_a_stable_external_path_and_pins_full_backend_base(self) -> None:
        parent = self.tmp_root / launcher.DEFAULT_RUNTIME_DIRNAME
        with patch.object(launcher, "resolve_default_runtime_dir", return_value=parent), \
                patch.object(launcher.TrustedRulesEngine, "working_rule_changes", return_value=[]) as probe:
            for sha in ("a" * 40, "b" * 40):
                with self.subTest(sha=sha), patch.object(launcher, "resolve_git_head", return_value=sha):
                    cfg = launcher.validate_launch_options(
                        repo_root=REPO_ROOT, runtime_dir=None, host="127.0.0.1",
                        port=8787, vite_port=5173, per_commit=True,
                    )
                    self.assertEqual(cfg.runtime_dir, self.tmp_root / f"{parent.name}-{sha[:12]}")
                    cmd = launcher.build_backend_command(cfg)
                    self.assertEqual(cmd[cmd.index("--base-commit") + 1], sha)
                    with patch.object(launcher.shutil, "which", return_value="/mock/npm"):
                        summary = launcher.run_self_check(cfg)
                    self.assertFalse(summary["existingRuntimeDb"])
                    self.assertEqual(summary["baseCommit"], sha)
                    probe.assert_called_with(REPO_ROOT, sha)
                    self.assertFalse(cfg.runtime_dir.exists())
        self.assertFalse(parent.exists())

    def test_13_per_commit_never_migrates_and_rejects_a_colliding_short_hash(self) -> None:
        parent = self.tmp_root / launcher.DEFAULT_RUNTIME_DIRNAME
        sha = "b" * 40
        old_db = parent / "workbench.sqlite3"
        new_db = launcher.runtime_for_commit(parent.parent, sha) / "workbench.sqlite3"
        for path, commit in ((old_db, "a" * 40), (new_db, sha)):
            init_database(
                path, default_enabled=True,
                binding={"ACTIVE_BASE_COMMIT": commit, "WORKSPACE_MODE": "external"},
                local_token_mode=True,
            )
        original = [path.read_bytes() for path in (old_db, new_db)]
        with (
            patch.object(launcher, "resolve_default_runtime_dir", return_value=parent),
            patch.object(launcher.TrustedRulesEngine, "working_rule_changes", return_value=[]),
            patch.object(launcher.shutil, "which", return_value="/mock/npm"),
            patch.object(launcher.subprocess, "Popen") as spawn,
            patch("sys.stdout", io.StringIO()) as out, patch("sys.stderr", io.StringIO()) as err,
        ):
            with patch.object(launcher, "resolve_git_head", return_value=sha):
                self.assertEqual(launcher.main(["--check"]), 1)
                self.assertIn("--per-commit", err.getvalue())
                self.assertEqual(launcher.main(["--per-commit", "--check"]), 0)
                self.assertIn(str(new_db.parent), out.getvalue())
            clash = sha[:12] + "c" * 28
            with patch.object(launcher, "resolve_git_head", return_value=clash):
                self.assertEqual(launcher.main(["--per-commit", "--check"]), 1)
                self.assertEqual(launcher.main(["--per-commit"]), 1)
                self.assertIn(f"{parent.name}-{clash}", err.getvalue())
            spawn.assert_not_called()
        self.assertEqual([path.read_bytes() for path in (old_db, new_db)], original)

    def test_14_per_commit_rejects_conflicting_options_and_a_moving_head(self) -> None:
        with (
            patch.object(launcher, "resolve_default_runtime_dir", return_value=self.tmp_root / "rt"),
            patch.object(launcher.subprocess, "Popen") as spawn,
            patch("sys.stderr", io.StringIO()) as err,
        ):
            self.assertEqual(launcher.main(["--per-commit", "--runtime-dir", str(self.tmp_root)]), 2)
            self.assertIn("--runtime-dir", err.getvalue())
            for mode in (["--check"], []):
                with patch.object(launcher, "resolve_git_head", side_effect=["a" * 40, "b" * 40]):
                    self.assertEqual(launcher.main(["--per-commit", *mode]), 1)
            self.assertIn("HEAD", err.getvalue())
            spawn.assert_not_called()

    def test_15_per_commit_health_mismatch_stops_before_vite_and_login(self) -> None:
        with (
            patch.object(launcher, "resolve_default_runtime_dir", return_value=self.tmp_root / "rt"),
            patch.object(launcher, "resolve_git_head", return_value="b" * 40),
            patch.object(launcher.TrustedRulesEngine, "working_rule_changes", return_value=[]),
            patch.object(launcher.shutil, "which", return_value="/mock/npm"),
            patch.object(launcher.subprocess, "Popen") as spawn,
            patch.object(launcher, "wait_for_backend_health", return_value={"baseCommit": "a" * 40}),
            patch.object(launcher, "terminate_process_tree") as stop,
            patch.object(launcher, "print_usage_banner") as show,
            patch("sys.stdout", io.StringIO()), patch("sys.stderr", io.StringIO()),
        ):
            self.assertEqual(launcher.main(["--per-commit"]), 1)
            spawn.assert_called_once()
            stop.assert_any_call(spawn.return_value)
            show.assert_not_called()


if __name__ == "__main__":
    unittest.main()
