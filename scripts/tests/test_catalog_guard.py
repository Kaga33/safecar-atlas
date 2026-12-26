import base64
from collections import Counter
import contextlib
import hashlib
import re
import textwrap
import copy
from datetime import datetime, timedelta, timezone
import json
import os
from pathlib import Path
import shutil
import stat
import shlex
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch
import zipfile

sys.path.append(str(Path(__file__).resolve().parents[1]))
import backup_catalog as backup
import catalog_guard as guard


def ordinary_fixture_policy():
    """Keep V1 fixtures self-contained even when the checkout has a separate V2 owner."""
    policy = guard.parse_approval_policy(Path(guard.APPROVAL_POLICY_PATH).read_bytes())
    policy.pop("versionRelease", None)
    policy.pop("wholeCarVerification", None)
    policy["policyVersion"] = 1
    return policy


def ordinary_approval_snapshots():
    files = guard.git_files(guard.INITIAL, guard.CATALOG, guard.IMAGES)
    old = guard.snapshot(files, guard.INITIAL)
    data = json.loads(files[guard.CATALOG])
    data["cars"][0]["hardware"]["airbags"]["baseCount"] += 1
    new_files = dict(files)
    new_files[guard.CATALOG] = guard.encoded(data)
    new = guard.snapshot(new_files, "a" * 40)
    modes = {p: "100644" for p in files}
    changes = guard.compare(old, new)
    return old, new, modes, changes


def empty_registry():
    policy = ordinary_fixture_policy()
    policy["approvers"] = {}
    return guard.encoded(policy), b"# empty fixture registry\n"


def assert_secret_boundary(case, text):
    # Pin the actual job/step/env hierarchy of this workflow's block-style YAML.
    # Reject every other secrets context (including bracket syntax and toJSON).
    lines = text.splitlines()
    def block(parent, header):
        case.assertEqual(parent.count(header), 1)
        start = parent.index(header) + 1
        indent = len(header) - len(header.lstrip())
        end = next((i for i in range(start, len(parent))
                    if parent[i].strip() and len(parent[i]) - len(parent[i].lstrip()) <= indent), len(parent))
        return parent[start:end]

    job = block(block(lines, "jobs:"), "  validate-test-build:")
    steps = block(job, "    steps:")
    gate = block(steps, "      - name: Check catalog against trusted Git history")
    mapping = block(gate, "        env:")
    binding = "          CATALOG_APPROVAL_BUNDLE: ${{ secrets.CATALOG_APPROVAL_BUNDLE }}"
    case.assertEqual(mapping, [
        "          BASE_SHA: ${{ github.event.pull_request.base.sha || github.event.before }}",
        "          TARGET_SHA: ${{ github.sha }}", binding,
    ])
    run = block(gate, "        run: |")
    case.assertIn('              gate(os.environ["BASE_SHA"], os.environ["TARGET_SHA"])', run)
    case.assertEqual([line for line in lines if re.search(r"(?i)\bsecrets\b", line)], [binding])
    case.assertNotRegex(text, r"(?i)\bvars\b|\bGITHUB_(?:ENV|OUTPUT)\b|(?m:^\s*environment:)")
    case.assertEqual([line for line in lines if "CATALOG_APPROVAL_BUNDLE" in line], [
        binding, '              env.pop("CATALOG_APPROVAL_BUNDLE", None)',
        '              transport = os.environ.pop("CATALOG_APPROVAL_BUNDLE", "")',
    ])


class WorkflowGate(unittest.TestCase):
    """Run the workflow's embedded gate with synthetic Git events, without commits or network."""
    base = "1" * 40
    head = "2" * 40
    policy = "scripts/catalog_guard.py"
    workflow = ".github/workflows/ci.yml"

    def setUp(self):
        import textwrap
        from unittest.mock import Mock
        code = Path(self.workflow).read_text(encoding="utf8").split("<<'PY'\n", 1)[1]
        code = textwrap.dedent(code.split("\n          PY\n", 1)[0])
        namespace = {}
        exec(code.split('\ntry:\n    gate(os.environ', 1)[0], namespace)
        self.gate = namespace["gate"]
        self.real_git = namespace["git"]
        self.paths = []
        self.run = Mock()
        namespace["subprocess"] = Mock(run=self.run)
        namespace["git"] = self.git

    def git(self, *args):
        if args[0] == "diff":
            self.assertEqual(args[-2:], (self.base, self.head))
            return "\0".join(self.paths).encode()
        if args[0] == "ls-tree":
            if args[2:] == (self.base, "--", guard.VERSIONS):
                return b""  # Legacy fixture without a version snapshot.
            return b"".join(f"100644 blob {'a' * 40}\t{name}\0".encode() for name in args[4:])
        if args[0] == "show":
            if args[1] == self.head + ":" + guard.APPROVAL_POLICY_PATH:
                return empty_registry()[0]
            if args[1] == self.head + ":" + guard.APPROVAL_PUBKEYS_PATH:
                return empty_registry()[1]
            if args[1] == self.base + ":" + self.policy:
                return b"trusted base program"
            if args[1] == self.base + ":" + guard.APPROVAL_POLICY_PATH:
                return Path(guard.APPROVAL_POLICY_PATH).read_bytes()
            if args[1] == self.base + ":" + guard.APPROVAL_PUBKEYS_PATH:
                return Path(guard.APPROVAL_PUBKEYS_PATH).read_bytes()
            raise AssertionError(f"unexpected git show: {args[1]!r}")
        self.assertIn(args[0], ("cat-file", "merge-base"))

    def test_bootstrap_exact_base(self):
        self.base = guard.INITIAL
        self.paths = [self.workflow, self.policy, "scripts/candidate_output.py"]
        self.gate(self.base, self.head)
        self.run.assert_not_called()
        for path in (guard.CATALOG, "public/images/cars/x.webp", "src/App.tsx"):
            self.paths = [self.policy, path]
            with self.assertRaises(SystemExit):
                self.gate(self.base, self.head)

    def test_pr1_bootstrap_exact_base_and_8_files(self):
        self.base = guard.PR1_BOOTSTRAP_BASE
        self.paths = [self.policy, guard.APPROVAL_POLICY_PATH, guard.APPROVAL_PUBKEYS_PATH,
                      self.workflow, "scripts/backup_catalog.py", "scripts/tests/test_catalog_guard.py",
                      "DEVELOPMENT.md", "docs/HANDOFF.md"]
        self.gate(self.base, self.head)
        self.run.assert_called_once()
        self.assertEqual(self.run.call_args.args[0][1:], ["-I", "-B", "-X", "utf8", "-", "compare", self.base, self.head])
        self.assertEqual(self.run.call_args.kwargs, {
            "input": b"trusted base program", "check": True, "timeout": 300,
            "env": self.gate.__globals__["child_env"](),
        })
        self.run.reset_mock()
        for bad_paths in (
            self.paths[:3], self.paths[:-1], self.paths + ["README.md"],
            [self.policy, guard.APPROVAL_POLICY_PATH, guard.APPROVAL_PUBKEYS_PATH, guard.CATALOG],
            [self.policy, guard.APPROVAL_POLICY_PATH, guard.APPROVAL_PUBKEYS_PATH, "public/images/cars/a.webp"],
            [self.policy, guard.APPROVAL_POLICY_PATH, guard.APPROVAL_PUBKEYS_PATH, "src/App.tsx"],
            [self.policy, guard.APPROVAL_POLICY_PATH, guard.APPROVAL_PUBKEYS_PATH, "scripts/validate_cars.py"],
            [self.policy, guard.APPROVAL_POLICY_PATH],
            [self.policy, guard.APPROVAL_PUBKEYS_PATH],
        ):
            with self.subTest(bad_paths=bad_paths), self.assertRaisesRegex(SystemExit, "PR-1 approval bootstrap"):
                self.paths = bad_paths
                self.gate(self.base, self.head)
        self.run.assert_not_called()

    def test_bootstrap_files_and_empty_enrollment(self):
        self.base = guard.PR1_BOOTSTRAP_BASE
        self.paths = [self.policy, guard.APPROVAL_POLICY_PATH, guard.APPROVAL_PUBKEYS_PATH,
                      self.workflow, "scripts/backup_catalog.py", "scripts/tests/test_catalog_guard.py",
                      "DEVELOPMENT.md", "docs/HANDOFF.md"]
        for bad in ("missing", "mode", "link", "key", "approver", "duplicate"):
            def altered(*args):
                value = self.git(*args)
                if args[0] == "ls-tree":
                    if bad == "missing":
                        return b""
                    if bad in ("mode", "link"):
                        return value.replace(b"100644", b"100755" if bad == "mode" else b"120000", 1)
                if args[0] == "show" and args[1].startswith(self.head):
                    if bad == "key" and args[1].endswith(".pub"):
                        return b"active line"
                    if args[1].endswith(".json"):
                        if bad == "approver":
                            return b'{"approvers":{"qa":[]}}'
                        if bad == "duplicate":
                            return b'{"approvers":{},"approvers":{}}'
                return value
            with self.subTest(bad=bad), patch.dict(self.gate.__globals__, {"git": altered}):
                with self.assertRaises(SystemExit):
                    self.gate(self.base, self.head)
        self.run.assert_not_called()

    def test_gate_git_and_comparator_timeouts(self):
        expired = subprocess.TimeoutExpired("git", 60)
        child = self.gate.__globals__["subprocess"]
        child.DEVNULL = subprocess.DEVNULL
        child.check_output.side_effect = expired
        with patch.dict(os.environ, {"CATALOG_APPROVAL_BUNDLE": "qa"}):
            with self.assertRaises(subprocess.TimeoutExpired):
                self.real_git("rev-parse", "HEAD")
        kw = child.check_output.call_args.kwargs
        self.assertEqual((kw["timeout"], kw["stdin"]), (60, subprocess.DEVNULL))
        self.assertNotIn("CATALOG_APPROVAL_BUNDLE", kw["env"])
        self.assertEqual(kw["env"]["GIT_TERMINAL_PROMPT"], "0")
        self.run.side_effect = subprocess.TimeoutExpired("python", 300)
        with self.assertRaises(subprocess.TimeoutExpired):
            self.gate(self.base, self.head)
        self.assertEqual(self.run.call_args.kwargs["timeout"], 300)
        with patch.object(subprocess, "run", side_effect=expired) as call:
            with self.assertRaises(subprocess.TimeoutExpired):
                guard.git("rev-parse", "HEAD")
            self.assertEqual(call.call_args.kwargs["timeout"], 60)

    def test_non_bootstrap_missing_policy_or_pubkeys_fails_closed(self):
        from unittest.mock import Mock
        for missing_path in (guard.APPROVAL_POLICY_PATH, guard.APPROVAL_PUBKEYS_PATH):
            with self.subTest(missing=missing_path):
                def fail_show(*args, _target=missing_path):
                    if args[0] == "show" and args[1].endswith(":" + _target):
                        raise subprocess.CalledProcessError(1, "git")
                    return self.git(*args)
                with patch.dict(self.gate.__globals__, {"git": Mock(side_effect=fail_show)}):
                    with self.assertRaises(subprocess.CalledProcessError):
                        self.gate(self.base, self.head)
                def empty_show(*args, _target=missing_path):
                    if args[0] == "show" and args[1].endswith(":" + _target):
                        return b"   \n"
                    return self.git(*args)
                with patch.dict(self.gate.__globals__, {"git": Mock(side_effect=empty_show)}):
                    with self.assertRaisesRegex(SystemExit, "Missing trusted guard"):
                        self.gate(self.base, self.head)
        self.run.assert_not_called()

    def test_approval_bundle_scoped_to_gate_step_only(self):
        text = Path(self.workflow).read_text(encoding="utf8")
        gate_section, after_gate = text.split("- name: Test protection logic", 1)
        assert_secret_boundary(self, text)
        self.assertNotIn("CATALOG_APPROVAL_BUNDLE", after_gate)
        self.assertNotIn("vars.", after_gate)
        self.assertNotIn("CATALOG_APPROVAL_BUNDLE", text.split("- name: Check catalog", 1)[0])

    def test_candidate_baseline_ignored(self):
        self.paths = ["baseline.json"]
        with patch.dict(os.environ, {"CATALOG_APPROVAL_BUNDLE": base64.b64encode(b"dummy-bundle").decode()}):
            self.gate(self.base, self.head)
        self.assertEqual(self.run.call_args.kwargs["input"], b"trusted base program")
        self.assertTrue(self.run.call_args.kwargs["check"])
        self.assertNotIn("CATALOG_APPROVAL_BUNDLE", self.run.call_args.kwargs["env"])
        self.assertEqual(self.run.call_args.kwargs["timeout"], 300)
        cmd = self.run.call_args.args[0][1:]
        self.assertEqual(cmd[:7], ["-I", "-B", "-X", "utf8", "-", "compare", self.base])
        self.assertEqual(cmd[7], self.head)
        self.assertEqual(cmd[8], "--approval-policy")
        self.assertEqual(cmd[10], "--approval-pubkeys")
        self.assertEqual(cmd[12], "--approval-bundle-file")
        self.paths.append(guard.CATALOG)
        with self.assertRaisesRegex(SystemExit, "Separate policy"):
            self.gate(self.base, self.head)

    def test_guard_and_workflow_tampering(self):
        for path in (self.policy, self.workflow):
            with self.subTest(path=path):
                self.paths = [path, guard.CATALOG]
                with self.assertRaisesRegex(SystemExit, "Separate policy"):
                    self.gate(self.base, self.head)
                self.paths = [path]
                self.gate(self.base, self.head)
                self.assertEqual(self.run.call_args.kwargs["input"], b"trusted base program")

    def test_missing_or_unrelated_base(self):
        from unittest.mock import Mock
        for ref in ("", "0" * 40, "HEAD"):
            with self.assertRaises(SystemExit):
                self.gate(ref, self.head)
        for step in ("cat-file", "merge-base", "show"):
            def fail(*args):
                if args[0] == step:
                    raise subprocess.CalledProcessError(1, "git")
                return self.git(*args)
            self.gate.__globals__["git"] = Mock(side_effect=fail)
            with self.assertRaises(subprocess.CalledProcessError):
                self.gate(self.base, self.head)
        self.run.assert_not_called()

    def test_policy_dependencies_separate_from_data(self):
        for dep in ("scripts/validate_cars.py", "scripts/candidate_output.py", "scripts/backup_catalog.py",
                    "scripts/helper", ".github/CODEOWNERS", ".github/unlisted", "public/_headers",
                    "other/utility.PY", "test.py", "src/feature/__tests__/cases.json", "nested/tests/helper",
                    "scripts/tests/support/data.txt", "custom/build.conf", "README.md", "src/logic.ts",
                    "scripts/discontinued_blacklist.json", "scripts/requirements-test.txt",
                    "scripts/tests/test_sync_guards.py",
                    "scripts/sync_cncap.py", "scripts/fetch_car_images.py",
                    "package.json", "package-lock.json", ".npmrc", "vite.config.ts",
                    "vitest.config.mjs", "tsconfig.node.json", "edgeone.json", "src/utils/__tests__/x.test.ts"):
            for data in (guard.CATALOG, "public/images/cars/x.webp"):
                with self.subTest(dep=dep, data=data), self.assertRaisesRegex(SystemExit, "Separate policy"):
                    self.paths = [dep, data]
                    self.gate(self.base, self.head)
        self.run.assert_not_called()

    def test_only_canonical_data_paths(self):
        self.paths = [guard.CATALOG, "public/images/cars/test-1.webp", "public/images/evidence/test-1/01-detail.webp"]
        self.gate(self.base, self.head)
        self.run.assert_called_once()
        for name in ("SRC/Data/cars.json", "public/Images/cars/X.webp", "public/images/cars/test.py",
                     "src/data/other.json", "public/images/evidence/a/tests/helper.webp",
                     "public/images/evidence/tests/data.webp", "public/images/evidence/__tests__/data.webp",
                     "public/images/cars/other.webp.py", "public/images/cars/.hidden.webp"):
            with self.subTest(name=name), self.assertRaisesRegex(SystemExit, "Separate policy"):
                self.paths = [name]
                self.gate(self.base, self.head)

    def test_ci_python_isolated_subprocesses(self):
        # Join shell line continuations so multi-line commands (e.g. pip install) parse intact.
        raw_lines = Path(self.workflow).read_text(encoding="utf8").splitlines()
        lines = []
        buf = ""
        for line in raw_lines:
            part = line.strip()
            if buf:
                part = f"{buf} {part}"
                buf = ""
            if part.endswith("\\"):
                buf = part[:-1].rstrip()
            else:
                lines.append(part)
        if buf:
            lines.append(buf)
        raw_commands = []
        for stripped in lines:
            if stripped.startswith(("python ", "run: python ", '"$RUNNER_TEMP/test-venv/bin/python" ')):
                raw_commands.append(shlex.split(stripped.removeprefix("run: ").split(" <<")[0]))
        self.assertEqual(len(raw_commands), 7)
        for cmd in raw_commands:
            with self.subTest(all_python_command=cmd):
                self.assertEqual(cmd[1:5], ["-I", "-B", "-X", "utf8"])

        stdlib_commands = [cmd for cmd in raw_commands
                           if cmd[0] == "python" and cmd[5:7] != ["-m", "venv"]]
        self.assertEqual(len(stdlib_commands), 3)
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            tests = root / "scripts/tests"
            tests.mkdir(parents=True)
            for directory in (root, root / "scripts"):
                (directory / "local_isolation_marker.py").write_text("# fixture\n", encoding="utf8")
            probe = ("import sys, importlib.util\n"
                     "assert importlib.util.find_spec('local_isolation_marker') is None\n"
                     "assert sys.flags.isolated and sys.flags.utf8_mode\n"
                     "assert sys.stdout.encoding.lower() == 'utf-8'\n"
                     "print('isolated-ok')\n")
            (root / "scripts/validate_cars.py").write_text(probe, encoding="utf8")
            (tests / "test_probe.py").write_text(probe + "import unittest\n"
                    "class Probe(unittest.TestCase):\n    def test_discovered(self): pass\n", encoding="utf8")
            env = dict(os.environ, PYTHONPATH=folder, PYTHONUTF8="0")
            for cmd in stdlib_commands:
                with self.subTest(command=cmd):
                    self.assertEqual(cmd[1:5], ["-I", "-B", "-X", "utf8"])
                    result = subprocess.run([sys.executable, *cmd[1:]], cwd=root, env=env,
                                            input=probe.encode(), capture_output=True, timeout=60)
                    self.assertEqual(result.returncode, 0, result.stderr)
                    self.assertIn(b"isolated-ok", result.stdout)
                    if "unittest" in cmd:
                        self.assertIn(b"Ran 1 test", result.stderr)

    def test_ci_security_order_and_offline_deps(self):
        import re
        text = Path(self.workflow).read_text(encoding="utf8")
        # Permissions and trigger boundary must stay minimal and read-only.
        self.assertIn("validate-test-build:", text)
        self.assertIn("permissions:\n  contents: read", text)
        self.assertIn("persist-credentials: false", text)
        self.assertNotIn("pull_request_target", text)
        assert_secret_boundary(self, text)
        self.assertIsNone(re.search(r":\s*write\b", text))

        # Trusted base comparison must execute before candidate tests, validator, venv, pip, or npm.
        gate_pos = text.index("Check catalog against trusted Git history")
        for later in ("-m unittest discover", "scripts/validate_cars.py", "-m venv", "-m pip install", "npm ci"):
            self.assertLess(gate_pos, text.index(later), f"gate must run before {later}")
        self.assertLess(text.index("scripts/validate_cars.py"), text.index("-m venv"))
        self.assertLess(text.index("-m venv"), text.index("-m pip install"))
        self.assertLess(text.index("-m pip install"), text.index("-m pip check"))
        self.assertLess(text.index("-m pip check"), text.index("<<'OFFLINE_PY'"))

        # Isolated temporary venv + strict wheel-only hash-verified pip install.
        self.assertIn('python -I -B -X utf8 -m venv "$RUNNER_TEMP/test-venv"', text)
        install_block = text.split("-m pip install", 1)[1].split("-m pip check", 1)[0]
        for flag in ("--no-deps", "--require-hashes", "--only-binary=:all:", "-r scripts/requirements-test.txt"):
            self.assertIn(flag, install_block)

        # Verify requirements-test.txt structure: exact pins and SHA-256 hashes only.
        req_lines = Path("scripts/requirements-test.txt").read_text(encoding="utf8").splitlines()
        entries = {}
        current = None
        for raw in req_lines:
            line = raw.strip()
            if not line or line.startswith("#"):
                continue
            if line.startswith("--hash="):
                self.assertIsNotNone(current)
                hash_val = line.rstrip("\\").strip()
                self.assertRegex(hash_val, r"^--hash=sha256:[0-9a-f]{64}$")
                entries[current].append(hash_val)
            else:
                spec = line.rstrip("\\").strip()
                self.assertRegex(spec, r"^[A-Za-z0-9._-]+==[A-Za-z0-9._+-]+$")
                pkg = spec.split("==", 1)[0].lower()
                self.assertNotIn(pkg, entries)
                entries[pkg] = []
                current = pkg
        self.assertTrue({"beautifulsoup4", "httpx", "pillow"}.issubset(entries))
        for pkg, hashes in entries.items():
            self.assertGreaterEqual(len(hashes), 1, f"{pkg} missing sha256 hash")

    def test_ci_offline_runner_enforces_coverage_and_skips(self):
        import io
        import textwrap
        import types
        from unittest.mock import MagicMock
        text = Path(self.workflow).read_text(encoding="utf8")
        code = text.split("<<'OFFLINE_PY'\n", 1)[1]
        code = textwrap.dedent(code.split("\n          OFFLINE_PY", 1)[0])

        def build_suite(*, total_other=104, e2e_count=20, approval_count=20, transport_count=7, skip_junction=False,
                        skip_offline=False, expected_failure=False, unexpected_success=False, include_offline=True):
            loader = unittest.TestLoader()
            suites = []
            if include_offline:
                ciasi_attrs = {}
                e2e_attrs = {}
                approval_attrs = {}
                for i in range(5):
                    def _ok(self):
                        pass
                    if skip_offline and i == 0:
                        _ok = unittest.skip("missing dep")(_ok)
                    ciasi_attrs[f"test_{i}"] = _ok
                for i in range(e2e_count):
                    e2e_attrs[f"test_e2e_{i}"] = lambda self: None
                for i in range(approval_count):
                    approval_attrs[f"test_approval_{i}"] = lambda self: None
                ApprovalTransport = type("ApprovalTransport", (unittest.TestCase,), {
                    "__module__": "test_catalog_guard",
                    "__qualname__": "ApprovalTransport",
                    **{f"test_wire_{i}": lambda self: None for i in range(transport_count)},
                })
                OfflineCiasi = type("OfflineCiasi", (unittest.TestCase,), {
                    "__module__": "test_sync_guards",
                    "__qualname__": "OfflineCiasi",
                    **ciasi_attrs,
                })
                OfflineCiasiEndToEnd = type("OfflineCiasiEndToEnd", (unittest.TestCase,), {
                    "__module__": "test_ciasi_sync",
                    "__qualname__": "OfflineCiasiEndToEnd",
                    **e2e_attrs,
                })
                OfflineWebP = type("OfflineWebP", (unittest.TestCase,), {
                    "__module__": "test_sync_guards",
                    "__qualname__": "OfflineWebP",
                    "test_real_conversion_and_decode": lambda self: None,
                })
                TrustedApprovalEndToEnd = type("TrustedApprovalEndToEnd", (unittest.TestCase,), {
                    "__module__": "test_catalog_guard",
                    "__qualname__": "TrustedApprovalEndToEnd",
                    **approval_attrs,
                })
                suites.extend([
                    loader.loadTestsFromTestCase(OfflineCiasi),
                    loader.loadTestsFromTestCase(OfflineCiasiEndToEnd),
                    loader.loadTestsFromTestCase(OfflineWebP),
                    loader.loadTestsFromTestCase(TrustedApprovalEndToEnd),
                    loader.loadTestsFromTestCase(ApprovalTransport),
                ])

            def _junction(self):
                pass
            if skip_junction:
                _junction = unittest.skip("Windows junction")(_junction)
            Isolated = type("Isolated", (unittest.TestCase,), {
                "__module__": "test_sync_guards",
                "__qualname__": "Isolated",
                "test_junction": _junction,
            })
            suites.append(loader.loadTestsFromTestCase(Isolated))

            other_attrs = {}
            extra_count = int(expected_failure) + int(unexpected_success)
            for i in range(max(0, total_other - extra_count)):
                other_attrs[f"test_ok_{i}"] = lambda self: None
            if expected_failure:
                @unittest.expectedFailure
                def _ef(self):
                    self.fail("masked real failure")
                other_attrs["test_masked_failure"] = _ef
            if unexpected_success:
                @unittest.expectedFailure
                def _us(self):
                    pass
                other_attrs["test_unexpected_success"] = _us
            Other = type("Other", (unittest.TestCase,), {
                "__module__": "test_catalog_guard",
                "__qualname__": "Other",
                **other_attrs,
            })
            suites.append(loader.loadTestsFromTestCase(Other))
            return unittest.TestSuite(suites)

        def run_script(suite, *, webp_ok=True, ssh_keygen_ok=True, os_name="posix"):
            real_unittest = unittest
            fake_loader = types.SimpleNamespace(discover=lambda _path: suite)
            runner_err = io.StringIO()
            fake_unittest = types.SimpleNamespace(
                TestSuite=real_unittest.TestSuite,
                defaultTestLoader=fake_loader,
                TextTestRunner=lambda verbosity=2: real_unittest.TextTestRunner(stream=runner_err, verbosity=0),
            )
            fake_features = MagicMock()
            fake_features.check.return_value = webp_ok
            fake_pil = types.SimpleNamespace(Image=types.SimpleNamespace(__version__="12.1.1"), features=fake_features)
            fake_sys = types.SimpleNamespace(flags=types.SimpleNamespace(isolated=1, utf8_mode=1))
            fake_shutil = types.SimpleNamespace(which=lambda name: "/usr/bin/ssh-keygen" if ssh_keygen_ok else None)
            modules = {
                "sys": fake_sys,
                "shutil": fake_shutil,
                "unittest": fake_unittest,
                "bs4": types.SimpleNamespace(__version__="4.14.3"),
                "httpx": types.SimpleNamespace(__version__="0.28.1"),
                "PIL": fake_pil,
            }
            buf = io.StringIO()
            with patch.object(os, "name", os_name), patch.object(sys, "stdout", buf), patch.dict(sys.modules, modules):
                exec(compile(code, "ci_offline_runner", "exec"), {})
            return buf.getvalue()

        # 1. Normal tests all pass (Windows, 0 skips) -> PASS (exit 0).
        out_win = run_script(build_suite(total_other=104, skip_junction=False), os_name="nt")
        self.assertIn("OFFLINE_TESTS_PASS total=158 skipped=[]", out_win)

        with self.assertRaisesRegex(SystemExit, "Missing expected offline"):
            run_script(build_suite(total_other=105, e2e_count=19), os_name="nt")
        with self.assertRaisesRegex(SystemExit, "Missing expected offline"):
            run_script(build_suite(total_other=105, approval_count=19), os_name="nt")
        with self.assertRaisesRegex(SystemExit, "Missing expected offline"):
            run_script(build_suite(total_other=105, transport_count=6), os_name="nt")
        with self.assertRaisesRegex(SystemExit, "ssh-keygen"):
            run_script(build_suite(total_other=104), ssh_keygen_ok=False, os_name="nt")
        with self.assertRaises(SystemExit):
            run_script(build_suite(total_other=103), os_name="nt")

        # 2. expectedFailure wrapping an actually failing test -> FAIL (non-zero).
        with self.assertRaisesRegex(SystemExit, "Unexpected expectedFailures"):
            run_script(build_suite(total_other=104, expected_failure=True), os_name="nt")

        # 3. unexpectedSuccess -> FAIL (non-zero).
        with self.assertRaises(SystemExit) as cm:
            run_script(build_suite(total_other=104, unexpected_success=True), os_name="nt")
        self.assertNotEqual(cm.exception.code, 0)

        # 4. Simulated Linux with ONLY allowed Windows junction test skipped -> PASS (exit 0).
        out_linux = run_script(build_suite(total_other=104, skip_junction=True), os_name="posix")
        self.assertIn("OFFLINE_TESTS_PASS total=158 skipped=['test_sync_guards.Isolated.test_junction']", out_linux)

        # 5. Simulated Linux with BOTH valid junction skip AND expectedFailure -> FAIL (non-zero).
        with self.assertRaisesRegex(SystemExit, "Unexpected expectedFailures"):
            run_script(build_suite(total_other=104, skip_junction=True, expected_failure=True), os_name="posix")

        # 6. Original failure paths remain blocked.
        with self.assertRaisesRegex(SystemExit, "WebP"):
            run_script(build_suite(total_other=104, skip_junction=True), webp_ok=False, os_name="posix")
        with self.assertRaisesRegex(SystemExit, "Unexpected skipped"):
            run_script(build_suite(total_other=104, skip_junction=True, skip_offline=True), os_name="posix")
        with self.assertRaisesRegex(SystemExit, "Unexpected skipped"):
            run_script(build_suite(total_other=104, skip_junction=True), os_name="nt")
        with self.assertRaisesRegex(SystemExit, "Missing expected offline"):
            run_script(build_suite(total_other=126, skip_junction=True, include_offline=False), os_name="posix")
        with self.assertRaises(SystemExit) as cm_low:
            run_script(build_suite(total_other=70, skip_junction=False), os_name="nt")
        self.assertNotEqual(cm_low.exception.code, 0)


class IsolatedGitGate(unittest.TestCase):
    def test_real_base_merge_and_missing_history(self):
        """Unreferenced fixture objects only, in a disposable bare object store."""
        import textwrap
        code = Path(WorkflowGate.workflow).read_text(encoding="utf8").split("<<'PY'\n", 1)[1]
        program = textwrap.dedent(code.split("\n          PY\n", 1)[0]).encode()
        data = json.loads(guard.git_files(guard.INITIAL, guard.CATALOG)[guard.CATALOG])
        with tempfile.TemporaryDirectory() as folder:
            env = {k: v for k, v in os.environ.items() if not k.startswith("GIT_")}
            def git(*args, body=b""):
                return subprocess.check_output(["git", *args], cwd=folder, env=dict(env, GIT_TERMINAL_PROMPT="0"),
                                               input=body, timeout=60).decode().strip()

            git("init", "--bare", "--quiet")
            def tree(content):
                lines = []
                for name, value in content.items():
                    if isinstance(value, dict):
                        oid = tree(value)
                        entry = "040000 tree"
                    else:
                        oid = git("hash-object", "-w", "--stdin", body=value)
                        entry = "100644 blob"
                    lines.append(f"{entry} {oid}\t{name}\n")
                return git("mktree", body="".join(lines).encode())

            def fixture(label, parents=(), policy=Path(guard.__file__).read_bytes(), extra=None):
                content = {
                    "scripts": {
                        "catalog_guard.py": policy,
                        "approval_policy.json": Path(guard.APPROVAL_POLICY_PATH).read_bytes(),
                        "trusted_approvers.pub": Path(guard.APPROVAL_PUBKEYS_PATH).read_bytes(),
                    },
                    "src": {"data": {"cars.json": guard.encoded(data)}},
                }
                for path, blob in (extra or {}).items():
                    *dirs, name = path.split("/")
                    dest = content
                    for part in dirs:
                        dest = dest.setdefault(part, {})
                    dest[name] = blob
                root = tree(content)
                who = "Fixture <fixture@example.invalid> 1700000000 +0000"
                header = f"tree {root}\n" + "".join(f"parent {p}\n" for p in parents)
                body = f"{header}author {who}\ncommitter {who}\n\n{label}\n".encode()
                return git("hash-object", "-t", "commit", "-w", "--stdin", body=body)

            def gate(base, head):
                return subprocess.run([sys.executable, "-I", "-B", "-X", "utf8", "-"], cwd=folder,
                                      env=dict(env, BASE_SHA=base, TARGET_SHA=head),
                                      input=program, capture_output=True, timeout=360)

            base = fixture("base")
            head = fixture("head", [base])
            good = gate(base, fixture("merge", [base, head]))
            self.assertEqual(good.returncode, 0, good.stderr)
            self.assertIn(b"PASS", good.stdout)
            policy = gate(base, fixture("policy", [base], b"raise SystemExit(99)"))
            self.assertEqual(policy.returncode, 0, policy.stderr)
            self.assertIn(b"PASS", policy.stdout)
            self.assertNotEqual(gate("1" * 40, head).returncode, 0)
            self.assertNotEqual(gate(head, base).returncode, 0)
            prior = fixture("prior", [base], extra={"scripts/helper.py": b"# fixture"})
            car = next(c for c in data["cars"] if c["verificationStatus"] == "unverified")
            car["keywords"].append("fixture")
            image = "public/images/cars/fixture.webp"
            sample = "public/images/cars/aito-m7-2022.webp"
            blob = guard.git_files(guard.INITIAL, sample)[sample]
            ordinary = gate(base, fixture("ordinary", [base], extra={image: blob}))
            self.assertEqual(ordinary.returncode, 0, ordinary.stderr)
            self.assertIn(b"IMAGE_ADDED", ordinary.stdout)
            for label, parent, extra in (
                    ("add", base, {"scripts/local.py": b"# fixture"}),
                    ("delete", prior, {}),
                    ("rename", prior, {"other/helpers.py": b"# fixture"}),
                    ("case", prior, {"Scripts/Helper.PY": b"# fixture"}),
                    ("metadata", base, {"public/_headers": b"# fixture"}),
                    ("owners", base, {".github/CODEOWNERS": b"# fixture"}),
                    ("helper", base, {"other/__tests__/fixture.txt": b"fixture"})):
                with self.subTest(label=label):
                    mixed = gate(parent, fixture(label, [parent], extra=extra))
                    self.assertNotEqual(mixed.returncode, 0)
                    self.assertIn(b"Separate policy", mixed.stderr)
            data["cars"][0]["crashTests"].pop()
            bad = gate(base, fixture("changed merge", [base, head]))
            self.assertNotEqual(bad.returncode, 0)
            self.assertIn(b"REPORT_REMOVED", bad.stdout)


class Differences(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.files = guard.git_files(guard.INITIAL, guard.CATALOG, guard.IMAGES)
        cls.old = guard.snapshot(cls.files, guard.INITIAL)

    def setUp(self):
        self.new = self.files.copy()
        self.data = json.loads(self.files[guard.CATALOG])
        self.cars = self.data["cars"]
        self.verified = self.cars[0]
        self.unverified = [c for c in self.cars if c["verificationStatus"] == "unverified"]

    def changes(self):
        self.new[guard.CATALOG] = guard.encoded(self.data)
        return guard.compare(self.old, guard.snapshot(self.new, None))

    def blocked(self, code):
        found = [x for x in self.changes() if x["block"] and x["code"] == code]
        self.assertTrue(found, code)
        return found

    def test_85_reports_from_audit(self):
        mapped = {"li-auto-l6-2024", "xiaomi-su7-2024", "aito-m9-2024", "vw-passat-2024",
                  "zeekr-001-2024", "leapmotor-c16-2024", "tesla-model-y-2024",
                  "honda-civic-2023", "nissan-sylphy-2024"}
        for car in self.cars:
            if car["id"] not in mapped:
                car["crashTests"] = [t for t in car["crashTests"] if t["agency"] != "C-IASI"]
                car["referenceLinks"] = [r for r in car["referenceLinks"] if r["type"] != "ciasi"]
        lost = self.blocked("REPORT_REMOVED")
        self.assertEqual(len(lost), 85)
        self.assertEqual(len({item["target"] for item in lost}), 84)
        self.assertEqual(len(self.blocked("LINK_REMOVED")), 85)
        self.check_rejected_cli("REPORT_REMOVED", 85)

    def check_rejected_cli(self, code, number):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            for name, blob in self.new.items():
                dest = root / name
                dest.parent.mkdir(parents=True, exist_ok=True)
                dest.write_bytes(blob)
            # Resolve only the reference via Git. Read the candidate from the temporary copy.
            result = subprocess.run([sys.executable, "-I", "-B", "-X", "utf8", guard.__file__, "compare",
                                     guard.INITIAL, "--json"], cwd=root, capture_output=True,
                                    stdin=subprocess.DEVNULL, timeout=300,
                                    env={**os.environ, "GIT_DIR": guard.git("rev-parse", "--absolute-git-dir").decode().strip()})
            self.assertEqual(result.returncode, 1, result.stderr)
            report = json.loads(result.stdout)
            self.assertEqual(report["result"], "BLOCKED")
            self.assertEqual(sum(i["code"] == code for i in report["changes"]), number)

    def test_one_report_each_agency(self):
        for agency in self.old["agencyCounts"]:
            car = next(c for c in self.unverified if any(t["agency"] == agency for t in c["crashTests"]))
            record = next(t for t in car["crashTests"] if t["agency"] == agency)
            car["crashTests"].remove(record)
            self.assertEqual([i["before"] for i in self.blocked("REPORT_REMOVED")], [guard.report_key(record)])
            if agency == "C-IASI":
                self.check_rejected_cli("REPORT_REMOVED", 1)
            car["crashTests"].append(record)

    def test_candidate_approval_flag_cannot_authorize(self):
        self.data["approved"] = True
        self.verified["hardware"]["airbags"]["baseCount"] += 1
        self.blocked("VERIFIED_FIELD")
        self.verified["hardware"]["airbags"]["baseCount"] += 1
        self.blocked("VERIFIED_FIELD")

    def test_missing_url(self):
        self.verified["crashTests"][0].pop("reportUrl")
        self.blocked("REPORT_URL_MISSING")

    def test_link_only(self):
        self.verified["referenceLinks"].pop()
        self.blocked("LINK_REMOVED")

    def test_reassigned_equal_counts(self):
        a, b = [c for c in self.unverified if len(c["crashTests"]) == 1][:2]
        a["crashTests"], b["crashTests"] = b["crashTests"], a["crashTests"]
        self.assertEqual(len(self.blocked("REPORT_REASSIGNED")), 2)

    def test_shared(self):
        self.assertFalse(any(row["block"] for row in self.changes()))
        record = next(t for c in self.cars for t in c["crashTests"] if guard.report_key(t) == "Euro-NCAP:1021")
        self.unverified[0]["crashTests"].append(record)
        self.blocked("REPORT_REASSIGNED")

    def test_duplicate_identity(self):
        self.verified["crashTests"] *= 2
        with self.assertRaisesRegex(ValueError, "duplicate report"):
            self.changes()

    def test_report_revision(self):
        self.verified["crashTests"][0]["protocolVersion"] = "fixture"
        self.blocked("REPORT_CHANGED")

    def test_rename_and_removal(self):
        self.unverified[0]["id"] = "new-fixture-id"
        self.blocked("CAR_REMOVED_OR_RENAMED")
        self.cars.pop()
        self.assertEqual(len(self.blocked("CAR_REMOVED_OR_RENAMED")), 2)

    def test_image_content_and_removal(self):
        path = "public" + self.verified["evidenceImages"][0]["url"].split("?")[0]
        self.new[path] = b"other"
        self.blocked("IMAGE_REPLACED")
        self.new.pop(path)
        self.blocked("IMAGE_REMOVED")
        self.verified["evidenceImages"].pop(0)
        self.blocked("EVIDENCE_REMOVED")
        self.blocked("IMAGE_REMOVED")

    def test_verified(self):
        self.verified["hardware"]["airbags"]["baseCount"] += 1
        self.blocked("VERIFIED_FIELD")
        for key in ("verifiedAt", "verificationSource", "verificationStatus", "contributors"):
            value = self.verified.pop(key)
            self.blocked("VERIFICATION")
            self.verified[key] = value

    def test_low_volume_safety_change_reported(self):
        car = self.unverified[0]
        car["hardware"]["airbags"]["baseCount"] += 1
        changes = self.changes()
        self.assertFalse(any(i["block"] for i in changes))
        self.assertEqual([(i["code"], i["path"]) for i in changes],
                         [("SAFETY", "hardware.airbags.baseCount")])
        self.assertEqual(car["verificationStatus"], "unverified")

    def test_ordinary_addition(self):
        added = copy.deepcopy(next(c for c in self.unverified if not c["crashTests"]))
        added["id"] = "fixture-new"
        self.cars.append(added)
        result = self.changes()
        self.assertFalse(any(i["block"] for i in result))
        self.assertIn("NEW_SAFETY", [i["code"] for i in result])

    def test_bulk_and_clear(self):
        for car in self.unverified[:5]:
            car["hardware"]["airbags"]["baseCount"] = 0
        self.blocked("BULK_CLEAR")
        for car in self.unverified[5:9]:
            car["hardware"]["airbags"]["baseCount"] += 1
        self.blocked("BULK_SAFETY")

    def test_formatting_only(self):
        self.assertEqual([i["code"] for i in self.changes()], ["FORMATTING"])

    def test_reorder(self):
        self.cars.reverse()
        self.assertEqual([i["code"] for i in self.changes()], ["ORDER"])

    def test_report_container_and_elements(self):
        car = next(c for c in self.cars if not c["crashTests"] and c["id"] in self.old["verified"])
        for invalid in ({}, "", None, [None], [42], [{}]):
            with self.subTest(value=invalid), self.assertRaises(ValueError):
                car["crashTests"] = invalid
                self.changes()

    def test_other_containers(self):
        for key in ("hardware", "price", "referenceLinks", "groupAdvice", "safetyTags",
                    "keywords", "contributors", "evidenceImages"):
            with self.subTest(key=key), patch.dict(self.verified, {key: ""}), self.assertRaises(ValueError):
                self.changes()

    def test_required_report_scores(self):
        for key in ("summary", "iihsSummary", "ncapScores"):
            report = next(t for c in self.cars for t in c["crashTests"] if key in t)
            for invalid in ([], {}, None):
                with self.subTest(key=key, value=invalid), patch.dict(report, {key: invalid}), self.assertRaises(ValueError):
                    self.changes()

    def test_unexplained_digest_change_is_not_formatting(self):
        other = dict(self.old, rawSha256="a" * 64, jsonSha256="b" * 64)
        changes = guard.compare(self.old, other)
        self.assertTrue(any(i["block"] for i in changes))
        self.assertNotIn("FORMATTING", [i["code"] for i in changes])

    def test_verified_report_reorder(self):
        car = next(c for c in self.cars if len(c["crashTests"]) > 1 and c["id"] in self.old["verified"])
        car["crashTests"].reverse()
        self.blocked("REPORT_ORDER_OR_SET")

    def test_history_reorder(self):
        car = next(c for c in self.unverified if sum(t["agency"] == "C-IASI" for t in c["crashTests"]) > 1)
        car["crashTests"].reverse()
        self.blocked("REPORT_ORDER_OR_SET")

    def test_bulk_report_reorder(self):
        for car in self.unverified:
            car["crashTests"].reverse()
        self.assertEqual(len(self.blocked("BULK_SAFETY")[0]["after"]), 59)

    def test_iihs_equivalence_and_duplicate(self):
        car, record = next((c, t) for c in self.unverified for t in c["crashTests"]
                           if t["agency"] == "IIHS" and "/volvo/" in t["reportUrl"])
        alias = dict(record, reportUrl=record["reportUrl"].replace("/volvo/", "/%76olvo/") + "/")
        self.assertEqual(guard.report_key(alias), guard.report_key(record))
        next(c for c in self.unverified if not c["crashTests"])["crashTests"].append(alias)
        self.assertEqual(self.blocked("REPORT_REASSIGNED")[0]["after"]["reportUrl"], alias["reportUrl"])
        car["crashTests"].append(alias)
        with self.assertRaisesRegex(ValueError, "duplicate report"):
            self.changes()

    def test_iihs_bad_url(self):
        url = "https://www.iihs.org/ratings/vehicle/volvo/xc60-4-door-suv/2024"
        for invalid in [url.replace("volvo", slug) for slug in ("", ".", "%2e.", "a%2Fb", "a%3Fb", "a%b", "a+b")] + [
                url + "//", url + "?other", url + "#other", url.replace("org/", "org.example/"),
                url.replace("https", "http"), url.replace("volvo", "vo\nlvo")]:
            with self.subTest(url=invalid):
                self.assertIn(":url:", guard.report_key({"agency": "IIHS", "reportUrl": invalid}))

    def test_iihs_path_case_requires_review(self):
        record = next(t for c in self.cars for t in c["crashTests"]
                      if t["agency"] == "IIHS" and "/volvo/" in t["reportUrl"])
        dest = next(c for c in self.unverified if not c["crashTests"])
        url = record["reportUrl"]
        host_case = dict(record, reportUrl=url.replace("www.iihs.org", "WWW.IIHS.ORG"))
        self.assertEqual(guard.report_key(host_case), guard.report_key(record))
        for original, variant in (("volvo", "Volvo"), ("volvo", "%56olvo"), ("xc60", "XC60")):
            with self.subTest(variant=variant):
                dest["crashTests"] = [dict(record, reportUrl=url.replace(original, variant))]
                self.blocked("UNRECOGNIZED_REPORT_URL")

    def test_historical_report_insert_affecting_comparison(self):
        tests = next(c["crashTests"] for c in self.unverified if len(c["crashTests"]) == 1
                     and c["crashTests"][0]["agency"] == "C-IASI")
        prior = tests[0]
        extra = dict(prior, testYear=prior["testYear"] - 1,
                     reportUrl="https://www.ciasi.org.cn/products/show-99999999.html")
        tests.append(extra)
        self.assertFalse(any(i["block"] for i in self.changes()))
        tests.reverse()
        self.assertIn("comparison", [i["path"] for i in self.blocked("PREFERRED_REPORT_CHANGED")])
        tests.reverse()
        extra["testYear"] = prior["testYear"] + 1
        self.assertIn("primary", [i["path"] for i in self.blocked("PREFERRED_REPORT_CHANGED")])

    def test_primary_report_tie_priority_and_first_addition(self):
        tests = next(c["crashTests"] for c in self.unverified if len(c["crashTests"]) == 1
                     and c["crashTests"][0]["agency"] == "C-NCAP")
        extra = dict(tests[0], reportUrl="https://www.c-ncap.org.cn/evaluation/fixture")
        tests.append(extra)
        self.assertFalse(any(i["block"] for i in self.changes()))
        tests.reverse()
        self.blocked("PREFERRED_REPORT_CHANGED")
        tests.remove(extra)
        empty = next(c for c in self.unverified if not c["crashTests"])
        empty["crashTests"].append(extra)
        self.assertFalse(any(i["block"] for i in self.changes()))
        ciasi = next(t for c in self.cars for t in c["crashTests"] if t["agency"] == "C-IASI")
        tests.append(dict(ciasi, reportUrl="https://www.ciasi.org.cn/products/show-99999999.html"))
        self.blocked("PREFERRED_REPORT_CHANGED")

    def test_mixed_zero_and_categories(self):
        bodies = [c["hardware"]["bodyStructure"] for c in self.unverified
                  if c["hardware"]["bodyStructure"]["highStrengthSteelRatio"]]
        for body, zero in zip(bodies, (0, 0.0, -0.0, 0, 0)):
            body["highStrengthSteelRatio"] = zero
        self.blocked("BULK_CLEAR")
        categories = {guard.clear_kind(x) for x in (guard.ABSENT, False, 0, None, "", [], {})}
        self.assertEqual(len(categories), 7)
        self.assertNotIn(None, categories)
        self.assertIsNone(guard.clear_kind(True))

    def test_safety_parent_and_leaf_types(self):
        hw = next(c["hardware"] for c in self.unverified if c["hardware"]["batterySafety"])
        for obj, key, invalid in ((hw, "batterySafety", []), (hw, "airbags", False),
                                  (hw["seatbelts"], "rear", []), (hw["airbags"], "baseCount", False),
                                  (hw["activeSafety"], "aebStandard", 0)):
            with self.subTest(key=key), patch.dict(obj, {key: invalid}), self.assertRaises(ValueError):
                self.changes()
        with patch.dict(hw, {"batterySafety": None}):
            self.blocked("SAFETY_FIELD_REMOVED")
        with patch.dict(hw["bodyStructure"], {"hotFormedSteelRatio": None}):
            self.assertFalse(any(i["block"] for i in self.changes()))
        with patch.dict(hw["batterySafety"]):
            del hw["batterySafety"]["chemistry"]
            with self.assertRaisesRegex(ValueError, "chemistry"):
                self.changes()
        del hw["batterySafety"]["cellSupplier"]
        self.blocked("SAFETY_FIELD_REMOVED")

    def test_battery_required_fields_and_nullable_structure(self):
        hw = next(c["hardware"] for c in self.unverified if c["hardware"]["batterySafety"] is None)
        spec = next(c["hardware"]["batterySafety"] for c in self.unverified if c["hardware"]["batterySafety"])
        required = {k: spec[k] for k in ("chemistry", "packProtection")}
        for invalid in ({}, {"chemistry": spec["chemistry"]}, {"packProtection": spec["packProtection"]},
                        dict(required, chemistry=False), dict(required, packProtection=[]),
                        dict(required, cellSupplier=0), dict(required, note=None)):
            with self.subTest(value=invalid), patch.dict(hw, batterySafety=invalid), self.assertRaises(ValueError):
                self.changes()
        with patch.dict(hw, batterySafety=required):
            self.assertFalse(any(i["block"] for i in self.changes()))


class Baseline(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.files = guard.git_files(guard.INITIAL, guard.CATALOG, guard.IMAGES)
        cls.old = guard.snapshot(cls.files, guard.INITIAL)

    def test_original_inventory(self):
        s = self.old
        self.assertEqual((len(s["cars"]), len(s["verified"]), len(s["images"]),
                          sum(map(len, s["links"].values()))), (161, 14, 211, 248))
        self.assertEqual(s["agencyCounts"], {"C-IASI": 95, "C-NCAP": 80, "IIHS": 27, "Euro-NCAP": 34})
        self.assertEqual(len(s["reports"]), 235)
        self.assertFalse([k for k in s["reports"] if ":url:" in k])
        self.assertEqual(set(s["reports"]["Euro-NCAP:1021"]), {"vw-passat-2024", "vw-magotan-2024"})
        for cid, car in s["cars"].items():
            self.assertEqual(car["url"], "https://www.safecar.dpdns.org/?car=" + cid)
        self.assertEqual(s, guard.read_snapshot(guard.INITIAL))

    def test_newlines(self):
        files = self.files.copy()
        files[guard.CATALOG] = files[guard.CATALOG].replace(b"\n", b"\r\n")
        other = guard.snapshot(files, guard.INITIAL)
        self.assertNotEqual(other["rawSha256"], self.old["rawSha256"])
        self.assertEqual(other["jsonSha256"], self.old["jsonSha256"])

    def test_private_and_unsafe_names(self):
        self.assertTrue(backup.allowed("scripts/requirements-test.txt"))
        self.assertTrue(backup.allowed("scripts/approval_policy.json"))
        self.assertTrue(backup.allowed("scripts/trusted_approvers.pub"))
        for name in ("inbox/1.csv", ".env", ".git/config", "private.key", ".edgeone/token",
                     "public/images/cars/a.csv", "src/data/private.json", "scripts/private.zip",
                     "requirements.txt", "scripts/requirements-extra.txt", "scripts/approver.key"):
            self.assertFalse(backup.allowed(name))
        for name in ("../README.md", "/README.md", "C:/README.md", "src/../README.md",
                     "src\\..\\README.md", "NUL", "public/images/cars/a.webp:extra"):
            with self.assertRaises(ValueError):
                backup.allowed(name)

    def test_private_output_rejects_other_worktrees_before_writing(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp).resolve()
            for kind in ("checkout", "linked"):
                other = root / kind
                nested = other / "nested"
                nested.mkdir(parents=True)
                marker = other / ".git"
                marker.mkdir() if kind == "checkout" else marker.touch()
                with self.subTest(kind=kind), self.assertRaises(ValueError):
                    guard.write_bundle_files(nested / "synthetic.json", b"{}")
                self.assertEqual(list(nested.iterdir()), [])
            ordinary = root / "outside.json"
            guard.write_bundle_files(ordinary, b"{}")
            self.assertEqual(ordinary.read_bytes(), b"{}")
            self.assertEqual((root / "outside.json.b64").read_bytes(), base64.b64encode(b"{}"))

    def test_reserved_names_on_windows_and_posix_even_without_313_ntpath(self):
        for implementation in (guard.ntpath, object()):
            with patch.object(guard, "ntpath", implementation):
                for part in ("Nul", "conin$.log", "CONOUT$", "pRn .png", "AUX", "COM¹", "lpt².bin",
                             "com9.log", "LPT3", "name.", "name ", "bad?", "bad*", "bad|", "bad\x01"):
                    with self.subTest(part=part), self.assertRaises(ValueError):
                        guard.check_path(f"public/images/{part}/a.webp")
                for part in ("content", "lpt20", "auxiliary", "com0", "index", ".gitignore"):
                    guard.check_path(f"docs/{part}")

    def test_backup_and_restore_includes_approval_policy_and_pubkeys(self):
        policy_bytes = Path(guard.APPROVAL_POLICY_PATH).read_bytes()
        pubkeys_bytes = Path(guard.APPROVAL_PUBKEYS_PATH).read_bytes()
        base_files = backup.source(guard.INITIAL)
        base_files["scripts/requirements-test.txt"] = Path("scripts/requirements-test.txt").read_bytes()
        base_files[guard.APPROVAL_POLICY_PATH] = policy_bytes
        base_files[guard.APPROVAL_PUBKEYS_PATH] = pubkeys_bytes
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            repo = root / "bare.git"
            out = root / "backups"
            env = {k: v for k, v in os.environ.items() if not k.startswith("GIT_")}
            env["GIT_DIR"] = str(repo)
            repo.mkdir()
            env["GIT_TERMINAL_PROMPT"] = "0"
            subprocess.check_output(["git", "init", "--bare", "--quiet"], cwd=repo, env=env,
                                    stdin=subprocess.DEVNULL, timeout=60)

            def git_cmd(*args, body=b""):
                return subprocess.check_output(["git", *args], cwd=repo, env=dict(env, GIT_TERMINAL_PROMPT="0"),
                                               input=body, timeout=60).decode().strip()

            def build_tree(node):
                rows = []
                for name, val in sorted(node.items()):
                    if isinstance(val, dict):
                        oid = build_tree(val)
                        rows.append(f"040000 tree {oid}\t{name}\n")
                    else:
                        oid = git_cmd("hash-object", "-w", "--stdin", body=val)
                        rows.append(f"100644 blob {oid}\t{name}\n")
                return git_cmd("mktree", body="".join(rows).encode())

            nested = {}
            for path_str, content in base_files.items():
                *dirs, leaf = path_str.split("/")
                cur = nested
                for part in dirs:
                    cur = cur.setdefault(part, {})
                cur[leaf] = content
            tree_oid = build_tree(nested)
            who = "Fixture <fixture@example.invalid> 1700000000 +0000"
            rev = git_cmd(
                "hash-object", "-t", "commit", "-w", "--stdin",
                body=f"tree {tree_oid}\nauthor {who}\ncommitter {who}\n\nwith approval files\n".encode(),
            )
            worker = (
                "import sys, zipfile; from pathlib import Path; "
                "sys.path.insert(0, 'scripts'); "
                "import backup_catalog as b, catalog_guard as g; "
                "rev, out = sys.argv[1], Path(sys.argv[2]); "
                "arc = b.create(out, rev); "
                "zf = zipfile.ZipFile(arc / 'source.zip'); "
                "assert g.APPROVAL_POLICY_PATH in zf.namelist(); "
                "assert g.APPROVAL_PUBKEYS_PATH in zf.namelist(); "
                "assert zf.read(g.APPROVAL_POLICY_PATH) == Path(g.APPROVAL_POLICY_PATH).read_bytes(); "
                "assert zf.read(g.APPROVAL_PUBKEYS_PATH) == Path(g.APPROVAL_PUBKEYS_PATH).read_bytes(); "
                "zf.close(); b.rehearse(arc, rev)"
            )
            res = subprocess.run(
                [sys.executable, "-I", "-B", "-X", "utf8", "-c", worker, rev, str(out)],
                env=env, capture_output=True, check=True, stdin=subprocess.DEVNULL, timeout=300,
            )
            self.assertIn(b"RESTORE_PASS", res.stdout)

    def test_workbench_allowlist_and_private_runtime_rejection(self):
        for good in (
            "src/workbench/WorkbenchApp.tsx",
            "src/workbench/api.ts",
            "src/workbench/stateHelpers.ts",
            "src/workbench/components/StructuredDiffView.tsx",
            "src/workbench/__tests__/workbench.test.ts",
            "workbench_server/__init__.py",
            "workbench_server/service.py",
            "workbench_server/tests/__init__.py",
            "workbench_server/tests/test_workbench_e2e.py",
        ):
            self.assertTrue(backup.allowed(good), f"expected allowlist to permit {good}")

        for bad in (
            "workbench_server/workbench.sqlite3",
            "workbench_server/workbench.sqlite3-wal",
            "workbench_server/workbench.sqlite3-shm",
            "workbench_server/workbench.db",
            "workbench_server/audit_anchor.json",
            "workbench_server/release_ledger.json",
            "workbench_server/staging/abc.webp",
            "workbench_server/exports/export-sub_1-v1/src/data/cars.json",
            "workbench_server/exports/bundle.zip",
            "workbench_server/runtime/state.sqlite3",
            "workbench_server/server.lock",
            "workbench_server/audit_anchor.lock",
            "workbench_server/release_ledger.lock",
            "workbench_server/.workbench_hmac.key",
            "workbench_server/trusted_rules/catalog_guard.py",
            "workbench_server/temp.tmp",
            "workbench_server/.env",
            "workbench_server/.hidden.py",
            "workbench_server/__pycache__/service.cpython-314.pyc",
            "src/workbench/.env.ts",
            "src/workbench/private.json",
            "src/workbench/staging/a.webp",
            "src/workbench/workbench.sqlite3",
            "src/workbench/nested/deep/file.ts",
        ):
            self.assertFalse(backup.allowed(bad), f"expected allowlist to reject {bad}")

    def test_backup_and_restore_includes_workbench_dirs_and_rejects_runtime_db(self):
        base_files = backup.source(guard.INITIAL)
        wb_tracked = {
            "src/workbench/WorkbenchApp.tsx": Path("src/workbench/WorkbenchApp.tsx").read_bytes(),
            "src/workbench/components/SessionBar.tsx": Path("src/workbench/components/SessionBar.tsx").read_bytes(),
            "src/workbench/__tests__/workbench.test.ts": Path("src/workbench/__tests__/workbench.test.ts").read_bytes(),
            "workbench_server/__init__.py": Path("workbench_server/__init__.py").read_bytes(),
            "workbench_server/service.py": Path("workbench_server/service.py").read_bytes(),
            "workbench_server/tests/test_workbench_e2e.py": Path("workbench_server/tests/test_workbench_e2e.py").read_bytes(),
        }
        base_files.update(wb_tracked)

        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            repo = root / "bare.git"
            out = root / "backups"
            env = {k: v for k, v in os.environ.items() if not k.startswith("GIT_")}
            env["GIT_DIR"] = str(repo)
            env["GIT_TERMINAL_PROMPT"] = "0"
            repo.mkdir()
            subprocess.check_output(["git", "init", "--bare", "--quiet"], cwd=repo, env=env,
                                    stdin=subprocess.DEVNULL, timeout=60)

            def git_cmd(*args, body=b""):
                return subprocess.check_output(["git", *args], cwd=repo, env=dict(env, GIT_TERMINAL_PROMPT="0"),
                                               input=body, timeout=60).decode().strip()

            def build_tree(node):
                rows = []
                for name, val in sorted(node.items()):
                    if isinstance(val, dict):
                        oid = build_tree(val)
                        rows.append(f"040000 tree {oid}\t{name}\n")
                    else:
                        oid = git_cmd("hash-object", "-w", "--stdin", body=val)
                        rows.append(f"100644 blob {oid}\t{name}\n")
                return git_cmd("mktree", body="".join(rows).encode())

            def commit_files(files_map, msg):
                nested = {}
                for path_str, content in files_map.items():
                    *dirs, leaf = path_str.split("/")
                    cur = nested
                    for part in dirs:
                        cur = cur.setdefault(part, {})
                    cur[leaf] = content
                tree_oid = build_tree(nested)
                who = "Fixture <fixture@example.invalid> 1700000000 +0000"
                return git_cmd(
                    "hash-object", "-t", "commit", "-w", "--stdin",
                    body=f"tree {tree_oid}\nauthor {who}\ncommitter {who}\n\n{msg}\n".encode(),
                )

            good_rev = commit_files(base_files, "with workbench source dirs")
            worker = (
                "import sys, zipfile; from pathlib import Path; "
                "sys.path.insert(0, 'scripts'); "
                "import backup_catalog as b; "
                "rev, out = sys.argv[1], Path(sys.argv[2]); "
                "arc = b.create(out, rev); "
                "zf = zipfile.ZipFile(arc / 'source.zip'); "
                "names = set(zf.namelist()); "
                "assert 'src/workbench/WorkbenchApp.tsx' in names; "
                "assert 'workbench_server/service.py' in names; "
                "assert 'workbench_server/tests/test_workbench_e2e.py' in names; "
                "zf.close(); b.rehearse(arc, rev)"
            )
            res = subprocess.run(
                [sys.executable, "-I", "-B", "-X", "utf8", "-c", worker, good_rev, str(out)],
                env=env, capture_output=True, check=True, stdin=subprocess.DEVNULL, timeout=300,
            )
            self.assertIn(b"RESTORE_PASS", res.stdout)

            # Adding a private runtime SQLite file into a commit MUST cause backup.create() to fail closed!
            bad_files = dict(base_files)
            bad_files["workbench_server/workbench.sqlite3"] = b"SQLite format 3\x00"
            bad_rev = commit_files(bad_files, "polluted with private sqlite")
            bad_worker = (
                "import sys; from pathlib import Path; "
                "sys.path.insert(0, 'scripts'); "
                "import backup_catalog as b; "
                "b.create(Path(sys.argv[2]), sys.argv[1])"
            )
            bad_res = subprocess.run(
                [sys.executable, "-I", "-B", "-X", "utf8", "-c", bad_worker, bad_rev, str(out)],
                env=env, capture_output=True, check=False, stdin=subprocess.DEVNULL, timeout=120,
            )
            self.assertNotEqual(bad_res.returncode, 0)
            self.assertIn(b"allowlist", bad_res.stderr)

    @contextlib.contextmanager
    def _lockfile_repo(self):
        lock_path = "scripts/requirements-test.txt"
        lock_bytes = Path(lock_path).read_bytes()
        base_files = backup.source(guard.INITIAL)
        base_files[lock_path] = lock_bytes
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            repo = root / "bare.git"
            out = root / "backups"
            env = dict(os.environ, GIT_DIR=str(repo))

            def git_cmd(*args, body=b""):
                return subprocess.check_output(["git", *args], cwd=repo, env=dict(env, GIT_TERMINAL_PROMPT="0"),
                                               input=body, timeout=60).decode().strip()

            repo.mkdir()
            git_cmd("init", "--bare", "--quiet")

            def build_tree(node):
                rows = []
                for name, val in sorted(node.items()):
                    if isinstance(val, dict):
                        oid = build_tree(val)
                        rows.append(f"040000 tree {oid}\t{name}\n")
                    else:
                        oid = git_cmd("hash-object", "-w", "--stdin", body=val)
                        rows.append(f"100644 blob {oid}\t{name}\n")
                return git_cmd("mktree", body="".join(rows).encode())

            nested = {}
            for path_str, content in base_files.items():
                *dirs, leaf = path_str.split("/")
                cur = nested
                for part in dirs:
                    cur = cur.setdefault(part, {})
                cur[leaf] = content
            tree_oid = build_tree(nested)
            who = "Fixture <fixture@example.invalid> 1700000000 +0000"
            rev = git_cmd(
                "hash-object", "-t", "commit", "-w", "--stdin",
                body=f"tree {tree_oid}\nauthor {who}\ncommitter {who}\n\nwith lockfile\n".encode(),
            )
            yield repo, rev, out

    def _verify_lockfile_backup(self, rev, out):
        lock_path = "scripts/requirements-test.txt"
        lock_bytes = Path(lock_path).read_bytes()
        archive_dir = backup.create(Path(out), rev)
        with zipfile.ZipFile(archive_dir / "source.zip") as zf:
            self.assertIn(lock_path, zf.namelist())
            self.assertEqual(zf.read(lock_path), lock_bytes)
        hashes = (archive_dir / "files.sha256").read_text(encoding="utf8").splitlines()
        self.assertIn(f"{guard.digest(lock_bytes)}  {lock_path}", hashes)
        backup.rehearse(archive_dir, rev)

    @staticmethod
    def _run_lockfile_backup(repo, rev, out):
        # Only the worker receives the temporary repository. Never rewrite the caller's environment.
        worker = ("import sys; sys.path.insert(0, 'scripts/tests'); "
                  "from test_catalog_guard import Baseline; "
                  "Baseline()._verify_lockfile_backup(*sys.argv[1:])")
        result = subprocess.run(
            [sys.executable, "-I", "-B", "-X", "utf8", "-c", worker, rev, str(out)],
            env=dict(os.environ, GIT_DIR=str(repo)), capture_output=True, check=True,
            stdin=subprocess.DEVNULL, timeout=300,
        )
        return result.stdout

    def test_backup_and_restore_includes_requirements_lockfile(self):
        with self._lockfile_repo() as (repo, rev, out):
            self.assertIn(b"RESTORE_PASS", self._run_lockfile_backup(repo, rev, out))

    def _check_git_inheritance(self, repo, rev, out):
        # Inherit the native environment without passing Python's cached mapping back to the probe.
        probe = ("import json, os; print(json.dumps([os.getenv(k) for k in "
                 "('GIT_DIR', 'GIT_CONFIG_COUNT', 'GIT_CONFIG_KEY_0', 'GIT_CONFIG_VALUE_0')]))")

        def observe():
            inherited = subprocess.check_output([sys.executable, "-I", "-B", "-X", "utf8", "-c", probe],
                                                stdin=subprocess.DEVNULL, timeout=60)
            git = subprocess.run(["git", "rev-parse", "--git-dir"], capture_output=True,
                                 env=dict(os.environ, GIT_TERMINAL_PROMPT="0"), stdin=subprocess.DEVNULL, timeout=60)
            return json.loads(inherited), git.returncode, git.stdout, git.stderr

        original = os.environ.get("GIT_DIR")
        before = observe()
        self.assertEqual(before[0], [original, "1", "safecar.testMarker", ""])
        if original != "":
            self.assertEqual(before[1], 0, before[3])
        self.assertIn(b"RESTORE_PASS", self._run_lockfile_backup(repo, rev, out))
        self.assertEqual(observe(), before)
        # A missing fixture revision must fail in the worker and propagate to its caller.
        with self.assertRaises(subprocess.CalledProcessError) as failed:
            self._run_lockfile_backup(repo, "0" * 40, out)
        self.assertNotEqual(failed.exception.returncode, 0)
        self.assertEqual(observe(), before)
        if original != "":
            suite = unittest.TestSuite([Baseline("test_original_inventory")])
            result = suite.run(unittest.TestResult())
            self.assertEqual(result.testsRun, 1)
            self.assertTrue(result.wasSuccessful(), result.errors + result.failures)
        print("GIT_ENV_SUBPROCESS_OK", repr(original), before[1])

    def test_backup_lockfile_preserves_git_env_in_subprocess(self):
        script = ("import sys; sys.path.insert(0, 'scripts/tests'); "
                  "from test_catalog_guard import Baseline; "
                  "Baseline()._check_git_inheritance(*sys.argv[1:])")
        project_git = guard.git("rev-parse", "--absolute-git-dir").decode().strip()
        with self._lockfile_repo() as (repo, rev, out):
            for original in (None, "", project_git):
                with self.subTest(git_dir=original):
                    env = dict(os.environ, GIT_CONFIG_COUNT="1", GIT_CONFIG_KEY_0="safecar.testMarker",
                               GIT_CONFIG_VALUE_0="")
                    if original is None:
                        env.pop("GIT_DIR", None)
                    else:
                        env["GIT_DIR"] = original
                    res = subprocess.run(
                        [sys.executable, "-I", "-B", "-X", "utf8", "-c", script, str(repo), rev, str(out)],
                        env=env, capture_output=True, encoding="utf8", stdin=subprocess.DEVNULL, timeout=420,
                    )
                    self.assertEqual(res.returncode, 0, res.stderr)
                    self.assertIn(f"GIT_ENV_SUBPROCESS_OK {original!r} ", res.stdout)

    def test_exclusive_backups_and_corruption(self):
        with tempfile.TemporaryDirectory() as folder:
            base = Path(folder)
            first = backup.create(base, guard.INITIAL)
            original = (first / "source.zip").read_bytes()
            second = backup.create(base, guard.INITIAL)
            self.assertNotEqual(first, second)
            self.assertEqual(original, (first / "source.zip").read_bytes())
            with (second / "source.zip").open("ab") as stream:
                stream.write(b"changed")
            with self.assertRaisesRegex(ValueError, "archive digest"):
                backup.rehearse(second, guard.INITIAL)

    def test_missing_restore_dependencies(self):
        names = guard.git("ls-tree", "-rz", "--name-only", guard.INITIAL).split(b"\0")
        for name in (b"scripts/validate_cars.py", b"scripts/discontinued_blacklist.json", b"src/data/cars.json"):
            listing = b"\0".join(n for n in names if n != name)
            with self.subTest(name=name), patch.object(backup, "git", return_value=listing), \
                 patch.object(backup, "git_files") as read, self.assertRaisesRegex(ValueError, "missing"):
                backup.source(guard.INITIAL)
            read.assert_not_called()

    def test_full_restore(self):
        with tempfile.TemporaryDirectory() as folder:
            backup.rehearse(backup.create(Path(folder), guard.INITIAL), guard.INITIAL)

    def test_backup_missing_referenced_assets(self):
        for prefix in ("public/images/cars/", "public/images/evidence/"):
            files = self.files.copy()
            del files[next(n for n in files if n.startswith(prefix))]
            with tempfile.TemporaryDirectory() as folder, patch.object(backup, "source", return_value=files):
                with self.subTest(prefix=prefix), self.assertRaisesRegex(ValueError, "missing restore image"):
                    backup.create(Path(folder), guard.INITIAL)
                self.assertEqual(list(Path(folder).iterdir()), [])

    def test_reject_link_and_replaced_file(self):
        with tempfile.TemporaryDirectory() as folder:
            for kind in (stat.S_IFLNK, stat.S_IFREG):
                archive = Path(folder, str(kind) + ".zip")
                info = zipfile.ZipInfo("README.md")
                info.external_attr = (kind | 0o644) << 16
                with zipfile.ZipFile(archive, "x") as stream:
                    stream.writestr(info, b"evil")
                with self.assertRaises(ValueError):
                    backup.extract(archive, Path(folder), {"README.md": b"good"})


class TrustedApprovalPolicyAndParsing(unittest.TestCase):
    def test_formal_policy_and_empty_pubkeys_files_valid(self):
        policy_bytes = Path(guard.APPROVAL_POLICY_PATH).read_bytes()
        pubkeys_bytes = Path(guard.APPROVAL_PUBKEYS_PATH).read_bytes()
        policy = guard.parse_approval_policy(policy_bytes)
        signers = guard.parse_allowed_signers(pubkeys_bytes, policy)
        expected = set(policy["approvers"])
        if "versionRelease" in policy:
            self.assertEqual(policy["policyVersion"], 2)
            slot = policy["versionRelease"]
            self.assertEqual(slot["scope"], "version-initial-add")
            self.assertEqual(slot["signatureNamespace"], "safecar-atlas-version-release")
            self.assertNotIn(slot["ownerId"], expected)
            self.assertIn(' namespaces="safecar-atlas-version-release" ', signers[slot["ownerId"]])
            expected.add(slot["ownerId"])
        else:
            self.assertEqual(policy["policyVersion"], 1)
        self.assertEqual(policy["signatureNamespace"], "safecar-atlas-catalog-approval")
        self.assertEqual(expected, set(signers))
        owner = policy.get("wholeCarVerification", {}).get("ownerId")
        if owner:
            self.assertIn(owner, policy["approvers"])
            self.assertEqual(policy["wholeCarVerification"]["scope"], "whole-car-verification")
            self.assertEqual(policy["wholeCarVerification"]["signatureNamespace"],
                             "safecar-atlas-whole-car-verification")
        for principal in policy["approvers"]:
            namespace = "safecar-atlas-catalog-approval"
            if principal == owner:
                namespace += ",safecar-atlas-whole-car-verification"
            self.assertIn(f' namespaces="{namespace}" ', signers[principal])
        guard.validate_registry(policy_bytes, pubkeys_bytes)
        empty_policy, empty_signers = guard.validate_registry(*empty_registry())
        self.assertEqual(empty_policy["approvers"], {})
        self.assertEqual(empty_signers, {})
        self.assertTrue(guard.CORE_NEVER_APPROVABLE.issubset(set(policy["neverApprovableBlockCodes"])))
        self.assertNotIn("testMode", policy)
        self.assertNotIn("bypass", policy)

    def test_all_18_permanent_blocks_are_excluded_from_every_scope(self):
        codes = {
            "CAR_REMOVED_OR_RENAMED", "CAR_ADDED", "VERIFICATION", "IDENTITY", "IMAGE_REFERENCE",
            "LINK_REMOVED", "EVIDENCE_REMOVED", "REPORT_ORDER_OR_SET", "PREFERRED_REPORT_CHANGED",
            "REPORT_CHANGED", "REPORT_REMOVED", "REPORT_REASSIGNED", "REPORT_ADDED",
            "REPORT_URL_MISSING", "UNRECOGNIZED_REPORT_URL", "UNEXPLAINED_JSON_CHANGE",
            "IMAGE_REMOVED", "IMAGE_REPLACED",
        }
        policy = json.loads(Path(guard.APPROVAL_POLICY_PATH).read_bytes())
        self.assertEqual(len(codes), 18)
        self.assertEqual(guard.CORE_NEVER_APPROVABLE, codes)
        self.assertCountEqual(policy["neverApprovableBlockCodes"], codes)
        for name, scope in policy["scopes"].items():
            for code in sorted(codes):
                with self.subTest(scope=name, code=code):
                    if name in (guard.CIASI_ASSIST_NOTE, guard.D19_TRIM) and code == "REPORT_CHANGED":
                        self.assertEqual(scope["allowedBlockCodes"], ["REPORT_CHANGED"])
                    else:
                        self.assertNotIn(code, scope["allowedBlockCodes"])

    def test_scope_and_registry_contract(self):
        raw, keys = empty_registry()
        policy, _ = guard.validate_registry(raw, keys)
        self.assertTrue(guard.REQUIRED_SCOPES <= set(policy["scopes"]) <= guard.ACTIVE_SCOPES)
        for name, sdef in policy["scopes"].items():
            self.assertEqual(set(map(tuple, sdef["allowedCarFieldPaths"])), set(guard.SCOPE_FIELDS[name]))
        for mutate in (
            lambda p: p["scopes"].update({"data-rollback": p["scopes"][guard.CORRECTION]}),
            lambda p: p["approvers"].update({"reviewer": ["data-rollback"]}),
            lambda p: p["scopes"][guard.MIGRATION]["allowedCarFieldPaths"].append(["hardware", "market"]),
            lambda p: p["scopes"][guard.MIGRATION]["allowedCarFieldPaths"].append(["groupAdvice", "consensusLevel"]),
            lambda p: p["scopes"][guard.CORRECTION]["allowedCarFieldPaths"].append(["hardware", "airbags", "*"]),
        ):
            obj = copy.deepcopy(policy)
            mutate(obj)
            with self.assertRaisesRegex(guard.ApprovalError, "APPROVAL_POLICY_INVALID"):
                guard.parse_approval_policy(guard.encoded(obj))

    def test_typed_fields_and_diff_boundaries(self):
        for a, b in (({}, {"k": None}), ({"k": None}, {"k": False}), ({"k": False}, {"k": 0}), ({"k": 0}, {})):
            self.assertEqual(len(list(guard._walk_struct_diff(a, b))), 1)
        for path, value in ((["safetyTags"], [{}]), (["groupAdvice", "highlights"], [False]),
                            (["hardware", "airbags", "note"], []), (["hardware", "airbags", "center"], 0),
                            (["hardware", "airbags", "baseCount"], True)):
            with self.assertRaisesRegex(guard.ApprovalError, "APPROVAL_DISALLOWED_CHANGE"):
                guard._check_field_values(guard.CORRECTION, {"path": path, "after": value})

    def test_policy_validation_rejects_tampering(self):
        base_policy = ordinary_fixture_policy()

        def assert_bad(mutator_or_raw):
            if isinstance(mutator_or_raw, bytes):
                raw = mutator_or_raw
            else:
                obj = copy.deepcopy(base_policy)
                mutator_or_raw(obj)
                raw = json.dumps(obj).encode("utf8")
            with self.assertRaises(guard.ApprovalError) as cm:
                guard.parse_approval_policy(raw)
            self.assertEqual(cm.exception.code, "APPROVAL_POLICY_INVALID")

        assert_bad(b"")
        assert_bad(b'{"policyVersion": 1, "policyVersion": 1}')
        assert_bad(b'{"policyVersion": NaN}')
        assert_bad(lambda o: o.update({"testMode": True}))
        assert_bad(lambda o: o.update({"policyVersion": 2}))
        assert_bad(lambda o: o.update({"signatureNamespace": "other-namespace"}))
        assert_bad(lambda o: o.update({"policyVersion": True}))
        assert_bad(lambda o: o.update({"maxTtlHours": 169}))
        assert_bad(lambda o: o.update({"maxBundleBytes": 50000}))
        assert_bad(lambda o: o.update({"allowedKeyTypes": ["ssh-rsa"]}))
        assert_bad(lambda o: o.update({"requiredFileMode": "100755"}))
        assert_bad(lambda o: o["scopes"]["verified-safety-correction"]["allowedBlockCodes"].append("REPORT_REMOVED"))
        assert_bad(lambda o: o["scopes"]["verified-safety-correction"]["allowedBlockCodes"].append("*"))
        assert_bad(lambda o: o["scopes"]["verified-safety-correction"]["allowedInfoCodes"].append("*"))
        assert_bad(lambda o: o["scopes"]["verified-safety-correction"]["allowedCarFieldPaths"].append(["crashTests"]))
        assert_bad(lambda o: o["scopes"]["verified-safety-correction"]["allowedCarFieldPaths"].append(["*"]))
        assert_bad(lambda o: o["scopes"]["verified-safety-correction"]["allowedCarFieldPaths"].append(["hardware.airbags"]))
        assert_bad(lambda o: o["scopes"]["verified-safety-correction"]["allowedCatalogMetadata"].append("disclaimer"))
        assert_bad(lambda o: o["approvers"].update({"bad@email.com": ["verified-safety-correction"]}))
        assert_bad(lambda o: o["approvers"].update({"approver-1": ["nonexistent-scope"]}))

    def test_pubkeys_validation_distinguishes_invalid_empty_untrusted(self):
        policy = ordinary_fixture_policy()
        valid_wire = guard.ED25519_WIRE_PREFIX + b"\x11" * 32
        valid_b64 = base64.b64encode(valid_wire).decode("ascii")
        ns_opt = f'namespaces="{policy["signatureNamespace"]}"'
        good_line = f"approver-k1 {ns_opt} ssh-ed25519 {valid_b64}"
        self.assertEqual(guard.parse_allowed_signers(b"# comment only\n\n", policy), {})
        self.assertEqual(guard.parse_allowed_signers((good_line + "\n").encode("utf8"), policy),
                         {"approver-k1": good_line})

        for bad in (
            (good_line + " user@example.com\n").encode("utf8"),
            f'approver-k1 namespaces="other-ns" ssh-ed25519 {valid_b64}\n'.encode("utf8"),
            f"approver-k1 {ns_opt} ssh-rsa {valid_b64}\n".encode("utf8"),
            f"bad@email {ns_opt} ssh-ed25519 {valid_b64}\n".encode("utf8"),
            f"* {ns_opt} ssh-ed25519 {valid_b64}\n".encode("utf8"),
            f"approver-k1 {ns_opt} ssh-ed25519 not-base64!!!\n".encode("utf8"),
            f"approver-k1 {ns_opt} ssh-ed25519 {base64.b64encode(b'short').decode()}\n".encode("utf8"),
            f"approver-k1\t{ns_opt} ssh-ed25519 {valid_b64}\n".encode("utf8"),
            (good_line + "\n" + good_line + "\n").encode("utf8"),
            (good_line + "\n" + good_line.replace("approver-k1", "approver-k2") + "\n").encode("utf8"),
            b"\xff\xfe",
        ):
            with self.subTest(bad=bad[:40]), self.assertRaises(guard.ApprovalError) as cm:
                guard.parse_allowed_signers(bad, policy)
            self.assertEqual(cm.exception.code, "APPROVAL_PUBKEYS_INVALID")

    def test_bundle_and_payload_input_hardening(self):
        policy_obj = ordinary_fixture_policy()
        policy_obj["approvers"] = {"approver-k1": ["verified-safety-correction"]}
        policy_bytes = guard.encoded(policy_obj)
        valid_wire = guard.ED25519_WIRE_PREFIX + b"\x22" * 32
        pubkeys_bytes = (
            f'approver-k1 namespaces="{policy_obj["signatureNamespace"]}" '
            f'ssh-ed25519 {base64.b64encode(valid_wire).decode("ascii")}\n'
        ).encode("utf8")
        old, new, modes, changes = ordinary_approval_snapshots()
        now = datetime(2026, 12, 13, 12, 0, 0, tzinfo=timezone.utc)
        payload, _ = guard.build_approval_payload(
            old, new, modes, modes, policy_bytes,
            approver_id="approver-k1", scope_name="verified-safety-correction",
            reason="fix verified airbag count",
            evidence_refs=[{"type": "official-source", "ref": "https://example.com/spec", "summary": "spec"}],
            ttl_hours=24, now=now,
        )
        fake_sig = b"-----BEGIN SSH SIGNATURE-----\nAAAA\n-----END SSH SIGNATURE-----\n"

        def verify_raw(raw_bundle, expected_code):
            with self.assertRaises(guard.ApprovalError) as cm:
                guard.verify_approval(old, new, modes, modes, changes,
                                      policy_bytes=policy_bytes, pubkeys_bytes=pubkeys_bytes,
                                      bundle_raw=raw_bundle, now=now)
            self.assertEqual(cm.exception.code, expected_code)

        verify_raw(None, "APPROVAL_MISSING")
        verify_raw(b"   ", "APPROVAL_MISSING")
        verify_raw(b"x" * (policy_obj["maxBundleBytes"] + 1), "APPROVAL_EXCEEDS_MAX_SIZE")
        verify_raw(b'{"bundleVersion":1,"bundleVersion":1,"payloadBase64":"QQ==","signatureBase64":"QQ=="}',
                   "APPROVAL_FORMAT_ERROR")
        verify_raw(b'{"bundleVersion":1,"payloadBase64":"QQ==","signatureBase64":"QQ=="} trailing',
                   "APPROVAL_FORMAT_ERROR")
        verify_raw(b'{"bundleVersion":true,"payloadBase64":"QQ==","signatureBase64":"QQ=="}',
                   "APPROVAL_FORMAT_ERROR")
        verify_raw(b'{"bundleVersion":1,"payloadBase64":"QQ==","signatureBase64":"QQ==","extra":1}',
                   "APPROVAL_FORMAT_ERROR")
        verify_raw(b'{"bundleVersion":1,"payloadBase64":"!!!","signatureBase64":"QQ=="}',
                   "APPROVAL_FORMAT_ERROR")

        def bundle_of(p_bytes, s_bytes=fake_sig):
            return guard.encoded({
                "bundleVersion": 1,
                "payloadBase64": base64.b64encode(p_bytes).decode("ascii"),
                "signatureBase64": base64.b64encode(s_bytes).decode("ascii"),
            })

        # Non-canonical signed bytes (whitespace) must be rejected before signature check.
        verify_raw(bundle_of(json.dumps(payload, indent=2).encode("utf8")), "APPROVAL_FORMAT_ERROR")
        verify_raw(bundle_of(guard.encoded(payload), fake_sig + b"trailing"), "APPROVAL_FORMAT_ERROR")
        verify_raw(bundle_of(b'{"a":NaN}'), "APPROVAL_FORMAT_ERROR")

        for mut, expected in (
            (lambda p: p.update({"extraKey": 1}), "APPROVAL_FORMAT_ERROR"),
            (lambda p: p.update({"issuedAt": "2026-02-30T00:00:00Z"}), "APPROVAL_FORMAT_ERROR"),
            (lambda p: p.update({"expiresAt": p["issuedAt"]}), "APPROVAL_FORMAT_ERROR"),
            (lambda p: p.update({"expiresAt": "2027-01-01T00:00:00Z"}), "APPROVAL_TTL_EXCEEDED"),
            (lambda p: p.update({"issuedAt": "2026-12-13T12:10:00Z"}), "APPROVAL_FUTURE_ISSUED"),
            (lambda p: p.update({"blockingDiffCount": 99}), "APPROVAL_FORMAT_ERROR"),
            (lambda p: p.update({"reason": "bad\nline"}), "APPROVAL_FORMAT_ERROR"),
            (lambda p: p.update({"evidenceRefs": []}), "APPROVAL_FORMAT_ERROR"),
        ):
            bad_p = copy.deepcopy(payload)
            mut(bad_p)
            verify_raw(bundle_of(guard.encoded(bad_p)), expected)

    def test_structural_diff_catches_nested_parent_and_boundary_attacks(self):
        policy = guard.parse_approval_policy(Path(guard.APPROVAL_POLICY_PATH).read_bytes())
        files = guard.git_files(guard.INITIAL, guard.CATALOG, guard.IMAGES)
        old = guard.snapshot(files, guard.INITIAL)
        modes = {p: "100644" for p in files}

        # 1. Exact field-boundary check: 'hardware.airbagsEvil.x' must NOT match ['hardware', 'airbags', '*'].
        self.assertFalse(guard._match_path_pattern(["hardware", "airbagsEvil", "x"], [["hardware", "airbags", "*"]]))
        self.assertFalse(guard._match_path_pattern(["hardware", "airbags"], [["hardware", "airbags", "*"]]))
        self.assertFalse(guard._match_path_pattern(["hardware", "airbags", "a", "b"], [["hardware", "airbags", "*"]]))
        path = ["hardware", "airbags", "baseCount"]
        self.assertFalse(guard._match_path_pattern(path, [["hardware", "airbags", "*"]]))
        self.assertTrue(guard._match_path_pattern(path, [path]))

        # 2. Parent replacement (batterySafety dict -> None) disallowed in stage03-unknown-migration.
        data = json.loads(files[guard.CATALOG])
        ev_car = next(c for c in data["cars"] if c["hardware"]["batterySafety"] is not None)
        ev_car["hardware"]["batterySafety"] = None
        new_files = dict(files)
        new_files[guard.CATALOG] = guard.encoded(data)
        new = guard.snapshot(new_files, "b" * 40)
        sdiffs = guard.structural_business_diffs(old, new, modes, modes)
        paths = [tuple(d["path"]) for d in sdiffs if d["kind"] == "car_field"]
        self.assertIn(("hardware", "batterySafety"), paths)
        self.assertIn(("hardware", "batterySafety", "chemistry"), paths)
        with self.assertRaises(guard.ApprovalError) as cm:
            guard.check_scope_authorization(policy, "stage03-unknown-migration", guard.compare(old, new),
                                            sdiffs, [ev_car["id"]])
        self.assertEqual(cm.exception.code, "APPROVAL_DISALLOWED_CHANGE")

        # 3. Nested dict smuggled under hardware.airbags leaf rejected by depth check.
        data2 = json.loads(files[guard.CATALOG])
        data2["cars"][0]["hardware"]["airbags"]["smuggled"] = {"nested": True}
        new_files2 = dict(files)
        new_files2[guard.CATALOG] = guard.encoded(data2)
        new2 = guard.snapshot(new_files2, "c" * 40)
        sdiffs2 = guard.structural_business_diffs(old, new2, modes, modes)
        self.assertIn(("hardware", "airbags", "smuggled", "nested"),
                      [tuple(d["path"]) for d in sdiffs2 if d["kind"] == "car_field"])
        with self.assertRaises(guard.ApprovalError) as cm2:
            guard.check_scope_authorization(policy, "verified-safety-correction", guard.compare(old, new2),
                                            sdiffs2, [data2["cars"][0]["id"]])
        self.assertEqual(cm2.exception.code, "APPROVAL_DISALLOWED_CHANGE")

        # 4. Metadata semantic validation rejects bad date, unauthorized disclaimer, and approved flag.
        for bad_meta in ({"updatedAt": "2026-02-30"}, {"updatedAt": "not-a-date"},
                         {"disclaimer": "changed"}, {"approved": True}):
            data3 = json.loads(files[guard.CATALOG])
            data3.update(bad_meta)
            nf3 = dict(files)
            nf3[guard.CATALOG] = guard.encoded(data3)
            n3 = guard.snapshot(nf3, "d" * 40)
            with self.subTest(bad_meta=bad_meta), self.assertRaises(guard.ApprovalError) as cm3:
                guard.check_scope_authorization(policy, "verified-safety-correction", guard.compare(old, n3),
                                                guard.structural_business_diffs(old, n3, modes, modes), [])
            self.assertEqual(cm3.exception.code, "APPROVAL_DISALLOWED_CHANGE")


class TrustedApprovalEndToEnd(unittest.TestCase):
    """Real OpenSSH ssh-keygen + real bare Git repository approval tests (never skipped)."""

    @classmethod
    def setUpClass(cls):
        cls.ssh_keygen = guard.find_ssh_keygen()
        cls.base_files = guard.git_files(guard.INITIAL, guard.CATALOG, guard.IMAGES)
        cls.base_catalog = json.loads(cls.base_files[guard.CATALOG])
        import textwrap
        code = Path(WorkflowGate.workflow).read_text(encoding="utf8").split("<<'PY'\n", 1)[1]
        cls.gate_program = textwrap.dedent(code.split("\n          PY\n", 1)[0]).encode("utf8")
        cls.guard_source = Path(guard.__file__).read_bytes()

    def _gen_temp_key(self, folder: Path, name: str = "approver") -> tuple[Path, str]:
        key_dir = Path(tempfile.mkdtemp(prefix=f"key-{name}-", dir=folder))
        key_path = key_dir / "id_ed25519"
        subprocess.run(
            [self.ssh_keygen, "-q", "-t", "ed25519", "-N", "", "-C", "", "-f", str(key_path)],
            stdin=subprocess.DEVNULL, check=True, capture_output=True,
            env=guard._minimal_subprocess_env(), timeout=30,
        )
        pub_parts = (key_dir / "id_ed25519.pub").read_text(encoding="ascii").strip().split()
        self.assertEqual(pub_parts[0], "ssh-ed25519")
        return key_path, pub_parts[1]

    def _sign_payload(self, key_path: Path, payload_file: Path, namespace: str) -> Path:
        # Always sign inside a fresh exclusive directory so .sig can never collide or prompt to overwrite.
        sign_dir = Path(tempfile.mkdtemp(prefix="sign-", dir=payload_file.parent))
        isolated_payload = sign_dir / "payload.json"
        with isolated_payload.open("xb") as f:
            f.write(payload_file.read_bytes())
        sig_path = Path(str(isolated_payload) + ".sig")
        self.assertFalse(sig_path.exists())
        subprocess.run(
            [self.ssh_keygen, "-Y", "sign", "-f", str(key_path), "-n", namespace, str(isolated_payload)],
            stdin=subprocess.DEVNULL, check=True, capture_output=True,
            env=guard._minimal_subprocess_env(), timeout=30,
        )
        self.assertTrue(sig_path.is_file())
        return sig_path

    @contextlib.contextmanager
    def _bare_repo(self, policy_bytes: bytes, pubkeys_bytes: bytes):
        with tempfile.TemporaryDirectory(prefix="safecar-e2e-") as tmp:
            root = Path(tmp)
            repo = root / "bare.git"
            repo.mkdir()
            env = {k: v for k, v in os.environ.items() if not k.startswith("GIT_")}
            env["GIT_DIR"] = str(repo)
            env["GIT_TERMINAL_PROMPT"] = "0"
            subprocess.check_output(
                ["git", "init", "--bare", "--quiet"],
                cwd=repo, env=env, stdin=subprocess.DEVNULL, timeout=60,
            )

            def git_cmd(*args, body=None):
                kwargs = {"cwd": repo, "env": env, "timeout": 60}
                if body is None:
                    kwargs["stdin"] = subprocess.DEVNULL
                else:
                    kwargs["input"] = body
                return subprocess.check_output(["git", *args], **kwargs).decode().strip()

            blob_cache: dict[tuple[str, str], str] = {}
            tree_cache: dict[tuple, str] = {}

            def hash_blob(blob: bytes) -> str:
                key = ("blob", guard.digest(blob))
                oid = blob_cache.get(key)
                if oid is None:
                    oid = git_cmd("hash-object", "-w", "--stdin", body=blob)
                    blob_cache[key] = oid
                return oid

            def build_tree(node):
                rows = []
                sig = []
                for name, val in sorted(node.items()):
                    if isinstance(val, dict):
                        oid = build_tree(val)
                        rows.append(f"040000 tree {oid}\t{name}\n")
                        sig.append(("t", name, oid))
                    else:
                        mode, blob = val if isinstance(val, tuple) else ("100644", val)
                        oid = hash_blob(blob)
                        rows.append(f"{mode} blob {oid}\t{name}\n")
                        sig.append(("b", mode, name, oid))
                tkey = tuple(sig)
                toid = tree_cache.get(tkey)
                if toid is None:
                    toid = git_cmd("mktree", body="".join(rows).encode())
                    tree_cache[tkey] = toid
                return toid

            def commit_tree(label, catalog_bytes, parents=(), *, extra=None, cat_mode="100644",
                            p_bytes=policy_bytes, k_bytes=pubkeys_bytes, img_overrides=None):
                files_map = dict(self.base_files)
                files_map[guard.CATALOG] = (cat_mode, catalog_bytes)
                for p, v in (img_overrides or {}).items():
                    if v is None:
                        files_map.pop(p, None)
                    else:
                        files_map[p] = v
                files_map["scripts/catalog_guard.py"] = self.guard_source
                files_map[guard.APPROVAL_POLICY_PATH] = p_bytes
                files_map[guard.APPROVAL_PUBKEYS_PATH] = k_bytes
                for p, v in (extra or {}).items():
                    files_map[p] = v
                nested = {}
                for path_str, val in files_map.items():
                    *dirs, leaf = path_str.split("/")
                    cur = nested
                    for part in dirs:
                        cur = cur.setdefault(part, {})
                    cur[leaf] = val
                tree_oid = build_tree(nested)
                who = "Fixture <fixture@example.invalid> 1700000000 +0000"
                header = f"tree {tree_oid}\n" + "".join(f"parent {p}\n" for p in parents)
                return git_cmd(
                    "hash-object", "-t", "commit", "-w", "--stdin",
                    body=f"{header}author {who}\ncommitter {who}\n\n{label}\n".encode(),
                )

            def run_gate(base_sha, head_sha, bundle_str="", *, transport=None):
                run_env = dict(env, BASE_SHA=base_sha, TARGET_SHA=head_sha)
                if transport is not None:
                    run_env["CATALOG_APPROVAL_BUNDLE"] = transport
                elif bundle_str:
                    run_env["CATALOG_APPROVAL_BUNDLE"] = base64.b64encode(bundle_str.encode("utf8")).decode("ascii")
                else:
                    run_env.pop("CATALOG_APPROVAL_BUNDLE", None)
                return subprocess.run(
                    [sys.executable, "-I", "-B", "-X", "utf8", "-"],
                    cwd=repo, env=run_env, input=self.gate_program, capture_output=True, timeout=360,
                )

            yield root, repo, env, commit_tree, run_gate

    def _make_policy_and_keys(self, tmp_dir: Path, approver_id="approver-test-k1",
                              scopes=("verified-safety-correction", "stage03-unknown-migration")):
        key_path, pub_b64 = self._gen_temp_key(tmp_dir, approver_id)
        policy = ordinary_fixture_policy()
        policy["approvers"] = {approver_id: list(scopes)}
        policy_bytes = guard.encoded(policy)
        ns = policy["signatureNamespace"]
        pubkeys_bytes = f'{approver_id} namespaces="{ns}" ssh-ed25519 {pub_b64}\n'.encode("utf8")
        return key_path, policy, policy_bytes, pubkeys_bytes

    def _cli_sign_and_bundle(self, root: Path, env: dict, base_sha: str, cand_sha: str,
                             key_path: Path, approver_id: str, scope: str, name: str = "a1") -> bytes:
        ev_file = root / f"{name}-evidence.json"
        ev_file.write_text(json.dumps([
            {"type": "official-source", "ref": "https://example.com/official-spec", "summary": "verified spec"}
        ]), encoding="utf8")
        out_dir = root / f"{name}-prep"
        bundle_out = root / f"{name}-bundle.txt"
        prep = subprocess.run(
            [sys.executable, "-I", "-B", "-X", "utf8", guard.__file__, "prepare-approval",
             base_sha, cand_sha, "--out-dir", str(out_dir), "--approver", approver_id,
             "--scope", scope, "--reason", "Stage 03 verified safety correction",
             "--evidence-file", str(ev_file), "--ttl-hours", "24"],
            cwd=root, env=env, stdin=subprocess.DEVNULL, capture_output=True, timeout=60,
        )
        self.assertEqual(prep.returncode, 0, prep.stderr.decode("utf8", "replace"))
        self.assertIn(b"APPROVAL_PREPARED", prep.stdout)
        self.assertTrue((out_dir / "diff-manifest.json").is_file())
        sig_file = self._sign_payload(key_path, out_dir / "approval-payload.json", "safecar-atlas-catalog-approval")
        bun = subprocess.run(
            [sys.executable, "-I", "-B", "-X", "utf8", guard.__file__, "bundle-approval",
             "--payload", str(out_dir / "approval-payload.json"), "--sig", str(sig_file),
             "--out", str(bundle_out), "--verify-base", base_sha, "--verify-candidate", cand_sha],
            cwd=root, env=env, stdin=subprocess.DEVNULL, capture_output=True, timeout=60,
        )
        self.assertEqual(bun.returncode, 0, bun.stderr.decode("utf8", "replace"))
        self.assertIn(b"LOCAL_APPROVAL_VERIFY_PASS", bun.stdout)
        raw = bundle_out.read_bytes()
        wire = Path(str(bundle_out) + ".b64").read_bytes()
        self.assertEqual(wire, base64.b64encode(raw))
        for value in (raw, wire):
            self.assertNotIn(value, bun.stdout + bun.stderr)
            self.assertIn(hashlib.sha256(value).hexdigest().encode(), bun.stdout)
        return raw

    def test_e2e_real_ssh_sign_pr_merge_and_main_merge_and_squash(self):
        with tempfile.TemporaryDirectory(prefix="safecar-keys-") as kdir:
            key_path, _policy, p_bytes, k_bytes = self._make_policy_and_keys(Path(kdir))
            with self._bare_repo(p_bytes, k_bytes) as (root, _repo, env, commit_tree, run_gate):
                base_sha = commit_tree("base", self.base_files[guard.CATALOG])
                mod = copy.deepcopy(self.base_catalog)
                mod["updatedAt"] = "2026-12-13"
                mod["cars"][0]["hardware"]["airbags"]["baseCount"] += 1
                mod_bytes = guard.encoded(mod)
                pr_head = commit_tree("pr-head", mod_bytes, parents=[base_sha])
                synthetic_pr_merge = commit_tree("pr-merge", mod_bytes, parents=[base_sha, pr_head])
                main_merge = commit_tree("main-merge", mod_bytes, parents=[base_sha, pr_head])
                main_squash = commit_tree("main-squash", mod_bytes, parents=[base_sha])

                # Without bundle -> BLOCKED.
                no_bundle = run_gate(base_sha, synthetic_pr_merge)
                self.assertNotEqual(no_bundle.returncode, 0)
                self.assertIn(b"APPROVAL_MISSING", no_bundle.stdout)

                bundle = self._cli_sign_and_bundle(
                    root, env, base_sha, pr_head, key_path, "approver-test-k1", "verified-safety-correction"
                )
                bundle_str = bundle.decode("utf8")
                # Same bundle passes synthetic PR merge, regular main merge, and main squash merge.
                for label, target in (("pr_merge", synthetic_pr_merge),
                                      ("main_merge", main_merge),
                                      ("main_squash", main_squash)):
                    with self.subTest(mode=label):
                        res = run_gate(base_sha, target, bundle_str)
                        self.assertEqual(res.returncode, 0, res.stderr.decode("utf8", "replace") + res.stdout.decode("utf8", "replace"))
                        self.assertIn(b"PASS_APPROVED", res.stdout)
                        self.assertNotIn(bundle, res.stdout)
                        self.assertNotIn(bundle, res.stderr)
                        self.assertNotIn(b"BEGIN SSH SIGNATURE", res.stdout)

    def test_e2e_empty_formal_pubkeys_blocks_high_risk_allows_ordinary_pr(self):
        p_bytes, k_bytes = empty_registry()
        with self._bare_repo(p_bytes, k_bytes) as (_root, _repo, _env, commit_tree, run_gate):
            base_sha = commit_tree("base", self.base_files[guard.CATALOG])
            # 1. Ordinary low-risk PR passes even when stale/garbage bundle env is present.
            low = copy.deepcopy(self.base_catalog)
            unv = next(c for c in low["cars"] if c["verificationStatus"] == "unverified")
            unv["keywords"].append("ordinary-pr-ok")
            low_sha = commit_tree("low-risk", guard.encoded(low), parents=[base_sha])
            res_low = run_gate(base_sha, low_sha, "stale-or-garbage-bundle")
            self.assertEqual(res_low.returncode, 0, res_low.stderr)
            self.assertIn(b"PASS", res_low.stdout)
            self.assertIn(b"IGNORED_NO_BLOCKING_CHANGES", res_low.stdout)

            # 2. High-risk change is BLOCKED with APPROVAL_NO_TRUSTED_APPROVERS (empty formal pubkey list).
            high = copy.deepcopy(self.base_catalog)
            high["cars"][0]["hardware"]["airbags"]["baseCount"] += 1
            high_sha = commit_tree("high-risk", guard.encoded(high), parents=[base_sha])
            res_high = run_gate(base_sha, high_sha, '{"bundleVersion":1}')
            self.assertNotEqual(res_high.returncode, 0)
            self.assertIn(b"APPROVAL_NO_TRUSTED_APPROVERS", res_high.stdout)

    def test_e2e_raw_git_blob_drift_invalidates_approval(self):
        with tempfile.TemporaryDirectory(prefix="safecar-keys-") as kdir:
            key_path, _policy, p_bytes, k_bytes = self._make_policy_and_keys(Path(kdir))
            with self._bare_repo(p_bytes, k_bytes) as (root, _repo, env, commit_tree, run_gate):
                base_sha = commit_tree("base", self.base_files[guard.CATALOG])
                mod = copy.deepcopy(self.base_catalog)
                mod["cars"][0]["hardware"]["airbags"]["baseCount"] += 1
                compact_bytes = guard.encoded(mod)
                pretty_bytes = (json.dumps(mod, ensure_ascii=False, indent=2) + "\n").encode("utf8")
                self.assertNotEqual(guard.digest(compact_bytes), guard.digest(pretty_bytes))
                pr_head = commit_tree("pr-compact", compact_bytes, parents=[base_sha])
                drifted = commit_tree("pr-pretty", pretty_bytes, parents=[base_sha])
                bundle = self._cli_sign_and_bundle(
                    root, env, base_sha, pr_head, key_path, "approver-test-k1", "verified-safety-correction"
                )
                self.assertEqual(run_gate(base_sha, pr_head, bundle.decode("utf8")).returncode, 0)
                res_drift = run_gate(base_sha, drifted, bundle.decode("utf8"))
                self.assertNotEqual(res_drift.returncode, 0)
                self.assertIn(b"APPROVAL_RAW_CATALOG_MISMATCH", res_drift.stdout)

    def test_e2e_post_approval_commit_and_base_advance_and_bundle_delete_replace(self):
        with tempfile.TemporaryDirectory(prefix="safecar-keys-") as kdir:
            key_path, _policy, p_bytes, k_bytes = self._make_policy_and_keys(Path(kdir))
            with self._bare_repo(p_bytes, k_bytes) as (root, _repo, env, commit_tree, run_gate):
                base1 = commit_tree("base1", self.base_files[guard.CATALOG])
                mod1 = copy.deepcopy(self.base_catalog)
                mod1["cars"][0]["hardware"]["airbags"]["baseCount"] += 1
                pr1 = commit_tree("pr1", guard.encoded(mod1), parents=[base1])
                b1 = self._cli_sign_and_bundle(
                    root, env, base1, pr1, key_path, "approver-test-k1", "verified-safety-correction", "p1"
                )
                # (a) Post-approval extra commit changing another field.
                mod1_after = copy.deepcopy(mod1)
                mod1_after["cars"][0]["hardware"]["airbags"]["note"] = "edited after sign"
                pr1_after = commit_tree("pr1-after", guard.encoded(mod1_after), parents=[pr1])
                res_post = run_gate(base1, pr1_after, b1.decode("utf8"))
                self.assertNotEqual(res_post.returncode, 0)
                self.assertIn(b"APPROVAL_RAW_CATALOG_MISMATCH", res_post.stdout)

                # (b) main advances to base2 -> original approval fails with APPROVAL_BASE_MISMATCH.
                base2_cat = copy.deepcopy(self.base_catalog)
                base2_cat["updatedAt"] = "2026-12-12"
                base2 = commit_tree("base2", guard.encoded(base2_cat), parents=[base1])
                pr1_on_base2 = commit_tree("pr1-on-base2", guard.encoded(mod1), parents=[base2])
                res_base = run_gate(base2, pr1_on_base2, b1.decode("utf8"))
                self.assertNotEqual(res_base.returncode, 0)
                self.assertIn(b"APPROVAL_BASE_MISMATCH", res_base.stdout)

                # (c) Bundle deleted -> APPROVAL_MISSING.
                res_del = run_gate(base1, pr1, "")
                self.assertNotEqual(res_del.returncode, 0)
                self.assertIn(b"APPROVAL_MISSING", res_del.stdout)

                # (d) Bundle replaced with another PR's valid bundle -> BLOCKED.
                mod2 = copy.deepcopy(self.base_catalog)
                mod2["cars"][1]["hardware"]["airbags"]["baseCount"] += 1
                pr2 = commit_tree("pr2", guard.encoded(mod2), parents=[base1])
                b2 = self._cli_sign_and_bundle(
                    root, env, base1, pr2, key_path, "approver-test-k1", "verified-safety-correction", "p2"
                )
                res_rep = run_gate(base1, pr1, b2.decode("utf8"))
                self.assertNotEqual(res_rep.returncode, 0)
                self.assertIn(b"APPROVAL_RAW_CATALOG_MISMATCH", res_rep.stdout)

    def _manually_sign_exact_candidate(self, root: Path, old: dict, new: dict, old_modes: dict, new_modes: dict,
                                       policy: dict, policy_bytes: bytes, key_path: Path,
                                       approver_id: str, scope: str, *, ttl_hours: int = 24,
                                       now: datetime | None = None, namespace_override: str | None = None) -> bytes:
        all_changes = guard.canonical_changes(guard.compare(old, new))
        blocking = [r for r in all_changes if r["block"]]
        sdiffs = guard.structural_business_diffs(old, new, old_modes, new_modes)
        affected = guard.collect_affected_cars(old, new, all_changes, sdiffs)
        items = guard.blocking_items_summary(blocking)
        img_m = guard.images_manifest(new, new_modes, policy["requiredFileMode"])
        issued = (now or datetime.now(timezone.utc)).astimezone(timezone.utc).replace(microsecond=0)
        expires = issued + timedelta(hours=ttl_hours)
        payload = {
            "schemaVersion": 1,
            "policyVersion": policy["policyVersion"],
            "policySha256": guard.digest(policy_bytes),
            "baseCommit": old["commit"],
            "candidateCatalogMode": new_modes[guard.CATALOG],
            "candidateRawCatalogSha256": new["rawSha256"],
            "candidateCanonicalCatalogSha256": new["jsonSha256"],
            "candidateImagesCount": len(img_m),
            "candidateImagesManifestSha256": guard.digest(guard.encoded(img_m)),
            "allDiffCount": len(all_changes),
            "allDiffSha256": guard.digest(guard.encoded(all_changes)),
            "blockingDiffCount": len(blocking),
            "blockingDiffSha256": guard.digest(guard.encoded(blocking)),
            "blockingCodeCounts": dict(sorted(Counter(r["code"] for r in blocking).items())),
            "approvedItemsDigest": guard.digest(guard.encoded(items)),
            "approvedItems": items if len(items) <= policy["inlineItemsLimit"] else None,
            "structuralDiffCount": len(sdiffs),
            "structuralDiffSha256": guard.digest(guard.encoded(sdiffs)),
            "affectedCarCount": len(affected),
            "affectedCarsSha256": guard.digest(guard.encoded(affected)),
            "approverId": approver_id,
            "scope": scope,
            "reason": "adversarial signed test",
            "evidenceRefs": [{"type": "official-source", "ref": "https://example.com/a", "summary": "test"}],
            "issuedAt": issued.strftime("%Y-%m-%dT%H:%M:%SZ"),
            "expiresAt": expires.strftime("%Y-%m-%dT%H:%M:%SZ"),
        }
        call_dir = Path(tempfile.mkdtemp(prefix="manual-", dir=root))
        pfile = call_dir / "payload.json"
        p_raw = guard.encoded(payload)
        with pfile.open("xb") as f:
            f.write(p_raw)
        sfile = self._sign_payload(key_path, pfile, namespace_override or policy["signatureNamespace"])
        if scope in guard.ACTIVE_SCOPES:
            return guard.create_approval_bundle(p_raw, sfile.read_bytes(), max_bundle_bytes=policy["maxBundleBytes"])
        # The production packer refuses disabled scopes. Exercise the verifier independently.
        return guard.encoded({"bundleVersion": 1, "payloadBase64": base64.b64encode(p_raw).decode(),
                              "signatureBase64": base64.b64encode(sfile.read_bytes()).decode()})

    def test_e2e_signed_out_of_scope_info_change_rejected_atomically(self):
        with tempfile.TemporaryDirectory(prefix="safecar-keys-") as kdir:
            key_path, policy, p_bytes, k_bytes = self._make_policy_and_keys(Path(kdir))
            with self._bare_repo(p_bytes, k_bytes) as (root, _repo, env, commit_tree, run_gate):
                base_sha = commit_tree("base", self.base_files[guard.CATALOG])
                sample_img = "public/images/cars/aito-m7-2022.webp"
                img_blob = self.base_files[sample_img]

                def make_case(label, mutator, img_extra=None):
                    mod = copy.deepcopy(self.base_catalog)
                    mod["cars"][0]["hardware"]["airbags"]["baseCount"] += 1  # legal verified safety change
                    mutator(mod)  # out-of-scope INFO change!
                    cand_sha = commit_tree(label, guard.encoded(mod), parents=[base_sha], img_overrides=img_extra)
                    old_s = guard.snapshot(self.base_files, base_sha)
                    new_files = dict(self.base_files)
                    new_files[guard.CATALOG] = guard.encoded(mod)
                    for k, v in (img_extra or {}).items():
                        new_files[k] = v
                    new_s = guard.snapshot(new_files, cand_sha)
                    old_m = {p: "100644" for p in self.base_files}
                    new_m = {p: "100644" for p in new_files}
                    bundle = self._manually_sign_exact_candidate(
                        root, old_s, new_s, old_m, new_m, policy, p_bytes,
                        key_path, "approver-test-k1", "verified-safety-correction",
                    )
                    res = run_gate(base_sha, cand_sha, bundle.decode("utf8"))
                    self.assertNotEqual(res.returncode, 0, label)
                    self.assertIn(b"APPROVAL_DISALLOWED_CHANGE", res.stdout, label)

                make_case("info-keywords", lambda m: next(c for c in m["cars"] if c["verificationStatus"] == "unverified")["keywords"].append("sneak"))
                make_case("info-price", lambda m: next(c for c in m["cars"] if c["verificationStatus"] == "unverified")["price"].update({"msrpMin": 99}))
                make_case("info-ref-link", lambda m: next(c for c in m["cars"] if c["verificationStatus"] == "unverified")["referenceLinks"].append({"label": "x", "url": "https://example.com/x", "type": "other"}))
                make_case("info-order", lambda m: m["cars"].reverse())
                make_case("info-disclaimer", lambda m: m.update({"disclaimer": "tampered"}))
                make_case("info-image-add", lambda _m: None, img_extra={"public/images/cars/sneak-extra.webp": img_blob})
                make_case("info-report-add", lambda m: next(c for c in m["cars"] if c["verificationStatus"] == "unverified" and not c["crashTests"])["crashTests"].append({
                    "agency": "C-NCAP", "testYear": 2025, "protocolVersion": "2024版规程",
                    "testedTrim": "sneak", "reportUrl": "https://www.c-ncap.org.cn/evaluation/sneak123",
                    "ncapScores": {"stars": 5, "occupantRate": 90, "pedestrianRate": 80, "activeSafetyRate": 90},
                }))

    def test_e2e_signed_forbidden_report_or_parent_change_rejected_atomically(self):
        with tempfile.TemporaryDirectory(prefix="safecar-keys-") as kdir:
            key_path, policy, p_bytes, k_bytes = self._make_policy_and_keys(Path(kdir))
            with self._bare_repo(p_bytes, k_bytes) as (root, _repo, _env, commit_tree, run_gate):
                base_sha = commit_tree("base", self.base_files[guard.CATALOG])
                old_s = guard.snapshot(self.base_files, base_sha)
                old_m = {p: "100644" for p in self.base_files}

                def check_forbidden(label, mutator, scope="stage03-unknown-migration", img_overrides=None):
                    mod = copy.deepcopy(self.base_catalog)
                    mod["cars"][0]["hardware"]["airbags"]["baseCount"] += 1
                    mutator(mod)
                    cand_sha = commit_tree(label, guard.encoded(mod), parents=[base_sha], img_overrides=img_overrides)
                    nf = dict(self.base_files)
                    nf[guard.CATALOG] = guard.encoded(mod)
                    for k, v in (img_overrides or {}).items():
                        nf[k] = v
                    new_s = guard.snapshot(nf, cand_sha)
                    new_m = {p: "100644" for p in nf}
                    bundle = self._manually_sign_exact_candidate(
                        root, old_s, new_s, old_m, new_m, policy, p_bytes,
                        key_path, "approver-test-k1", scope,
                    )
                    res = run_gate(base_sha, cand_sha, bundle.decode("utf8"))
                    self.assertNotEqual(res.returncode, 0, label)
                    self.assertIn(b"APPROVAL_DISALLOWED_CHANGE", res.stdout, label)

                check_forbidden("report-removed", lambda m: m["cars"][0]["crashTests"].pop())
                check_forbidden("report-changed", lambda m: m["cars"][0]["crashTests"][0].update({"protocolVersion": "altered"}))
                check_forbidden("report-reorder", lambda m: next(c for c in m["cars"] if len(c["crashTests"]) > 1 and c["verificationStatus"] == "community-verified")["crashTests"].reverse())
                check_forbidden("car-removed", lambda m: m["cars"].pop())
                check_forbidden("battery-wiped", lambda m: next(c for c in m["cars"] if c["hardware"]["batterySafety"] is not None)["hardware"].update({"batterySafety": None}))
                check_forbidden("image-replaced", lambda _m: None, img_overrides={"public/images/cars/aito-m7-2022.webp": b"not-same"})

    def test_e2e_unauthorized_key_wrong_namespace_wrong_scope_expired_mode_and_tamper(self):
        with tempfile.TemporaryDirectory(prefix="safecar-keys-") as kdir:
            kpath = Path(kdir)
            key_path, policy, p_bytes, k_bytes = self._make_policy_and_keys(
                kpath, scopes=("verified-safety-correction",)
            )
            rogue_key, _ = self._gen_temp_key(kpath, "rogue")
            with self._bare_repo(p_bytes, k_bytes) as (root, _repo, _env, commit_tree, run_gate):
                base_sha = commit_tree("base", self.base_files[guard.CATALOG])
                mod = copy.deepcopy(self.base_catalog)
                mod["cars"][0]["hardware"]["airbags"]["baseCount"] += 1
                mod_bytes = guard.encoded(mod)
                cand_sha = commit_tree("cand", mod_bytes, parents=[base_sha])
                old_s = guard.snapshot(self.base_files, base_sha)
                nf = dict(self.base_files)
                nf[guard.CATALOG] = mod_bytes
                new_s = guard.snapshot(nf, cand_sha)
                modes = {p: "100644" for p in self.base_files}

                # (a) Rogue key not in trusted_approvers.pub.
                b_rogue = self._manually_sign_exact_candidate(
                    root, old_s, new_s, modes, modes, policy, p_bytes,
                    rogue_key, "approver-test-k1", "verified-safety-correction",
                )
                r1 = run_gate(base_sha, cand_sha, b_rogue.decode("utf8"))
                self.assertNotEqual(r1.returncode, 0)
                self.assertIn(b"APPROVAL_SIGNATURE_INVALID", r1.stdout)

                # (b) Authorized key signed with wrong OpenSSH namespace ('git').
                b_ns = self._manually_sign_exact_candidate(
                    root, old_s, new_s, modes, modes, policy, p_bytes,
                    key_path, "approver-test-k1", "verified-safety-correction",
                    namespace_override="git",
                )
                r2 = run_gate(base_sha, cand_sha, b_ns.decode("utf8"))
                self.assertNotEqual(r2.returncode, 0)
                self.assertIn(b"APPROVAL_SIGNATURE_INVALID", r2.stdout)

                # (c) Authorized key signing a scope not granted to this approver.
                b_scope = self._manually_sign_exact_candidate(
                    root, old_s, new_s, modes, modes, policy, p_bytes,
                    key_path, "approver-test-k1", "stage03-unknown-migration",
                )
                r3 = run_gate(base_sha, cand_sha, b_scope.decode("utf8"))
                self.assertNotEqual(r3.returncode, 0)
                self.assertIn(b"APPROVAL_SCOPE_DENIED", r3.stdout)

                # (d) Expired approval.
                past = datetime.now(timezone.utc) - timedelta(hours=48)
                b_exp = self._manually_sign_exact_candidate(
                    root, old_s, new_s, modes, modes, policy, p_bytes,
                    key_path, "approver-test-k1", "verified-safety-correction",
                    ttl_hours=1, now=past,
                )
                r4 = run_gate(base_sha, cand_sha, b_exp.decode("utf8"))
                self.assertNotEqual(r4.returncode, 0)
                self.assertIn(b"APPROVAL_EXPIRED", r4.stdout)

                # (e) Executable Git blob mode 100755 on cars.json rejected.
                exec_sha = commit_tree("exec-mode", mod_bytes, parents=[base_sha], cat_mode="100755")
                b_ok = self._manually_sign_exact_candidate(
                    root, old_s, new_s, modes, modes, policy, p_bytes,
                    key_path, "approver-test-k1", "verified-safety-correction",
                )
                r5 = run_gate(base_sha, exec_sha, b_ok.decode("utf8"))
                self.assertNotEqual(r5.returncode, 0)
                self.assertIn(b"APPROVAL_INVALID_FILE_MODE", r5.stdout)

                # (f) Candidate tampering with trusted_approvers.pub in same PR as cars.json blocked by path gate.
                tamper_sha = commit_tree("tamper-pub", mod_bytes, parents=[base_sha], k_bytes=b"# tampered\n")
                r6 = run_gate(base_sha, tamper_sha, b_ok.decode("utf8"))
                self.assertNotEqual(r6.returncode, 0)
                self.assertIn(b"Separate policy", r6.stderr)

    def test_e2e_bulk_migration_exceeds_inline_limit_and_stays_under_32_kib(self):
        with tempfile.TemporaryDirectory(prefix="safecar-keys-") as kdir:
            key_path, policy, p_bytes, k_bytes = self._make_policy_and_keys(Path(kdir))
            with self._bare_repo(p_bytes, k_bytes) as (root, _repo, env, commit_tree, run_gate):
                base_sha = commit_tree("base", self.base_files[guard.CATALOG])
                mod = copy.deepcopy(self.base_catalog)
                mod["updatedAt"] = "2026-12-13"
                # Touch all 14 verified cars (2 fields each = 28 VERIFIED_FIELD > inlineItemsLimit=20) + BULK_SAFETY.
                for car in mod["cars"]:
                    if car["verificationStatus"] == "community-verified":
                        car["hardware"]["airbags"]["baseCount"] += 1
                        car["hardware"]["airbags"]["note"] = "stage03 bulk test"
                cand_sha = commit_tree("bulk-28", guard.encoded(mod), parents=[base_sha])
                bundle = self._cli_sign_and_bundle(
                    root, env, base_sha, cand_sha, key_path, "approver-test-k1", "stage03-unknown-migration", "bulk"
                )
                self.assertLess(len(bundle), policy["maxBundleBytes"])
                outer = json.loads(bundle)
                payload = json.loads(base64.b64decode(outer["payloadBase64"]))
                self.assertGreater(payload["blockingDiffCount"], policy["inlineItemsLimit"])
                self.assertIsNone(payload["approvedItems"])
                res = run_gate(base_sha, cand_sha, bundle.decode("utf8"))
                self.assertEqual(res.returncode, 0, res.stderr.decode("utf8", "replace") + res.stdout.decode("utf8", "replace"))
                self.assertIn(b"PASS_APPROVED", res.stdout)

    def test_e2e_prepare_approval_rejects_worktree_and_repo_output_and_missing_ssh_keygen(self):
        with tempfile.TemporaryDirectory(prefix="safecar-prep-") as tmp:
            tmp_dir = Path(tmp)
            ev = tmp_dir / "ev.json"
            ev.write_text('[{"type":"official-source","ref":"https://example.com","summary":"s"}]', encoding="utf8")
            # Rejects WORKTREE candidate.
            bad_wt = subprocess.run(
                [sys.executable, "-I", "-B", "-X", "utf8", guard.__file__, "prepare-approval",
                 guard.INITIAL, "WORKTREE", "--out-dir", str(tmp_dir / "out"),
                 "--approver", "approver-1", "--scope", "verified-safety-correction",
                 "--reason", "r", "--evidence-file", str(ev)],
                stdin=subprocess.DEVNULL, capture_output=True, timeout=30,
            )
            self.assertNotEqual(bad_wt.returncode, 0)
            # Rejects output path inside repo.
            with self.assertRaisesRegex(ValueError, "outside|overlaps"):
                guard._check_outside_repo(Path.cwd().resolve() / "inside-approval")
            # Missing ssh-keygen fails closed.
            with patch.object(shutil, "which", return_value=None), patch.object(os, "name", "posix"):
                with self.assertRaises(guard.ApprovalError) as cm:
                    guard.find_ssh_keygen()
                self.assertEqual(cm.exception.code, "APPROVAL_SSH_KEYGEN_MISSING")

    def test_e2e_deterministic_repeat_sign_same_payload_and_fixed_timestamp(self):
        """HANG-04: repeated signing of identical payload bytes in the same UTC second never collides."""
        fixed_now = datetime(2026, 12, 13, 12, 0, 0, tzinfo=timezone.utc)
        with tempfile.TemporaryDirectory(prefix="safecar-repeat-") as tmp:
            root = Path(tmp)
            key_ok, policy, p_bytes, k_bytes = self._make_policy_and_keys(root, "approver-test-k1")
            key_rogue, _ = self._gen_temp_key(root, "rogue")
            mod = copy.deepcopy(self.base_catalog)
            mod["cars"][0]["hardware"]["airbags"]["baseCount"] += 1
            mod_bytes = guard.encoded(mod)
            old_s = guard.snapshot(self.base_files, guard.INITIAL)
            nf = dict(self.base_files)
            nf[guard.CATALOG] = mod_bytes
            new_s = guard.snapshot(nf, "a" * 40)
            modes = {p: "100644" for p in self.base_files}
            changes = guard.compare(old_s, new_s)

            # All 3 calls sign byte-for-byte identical payload (fixed_now -> identical issuedAt/expiresAt).
            b_valid = self._manually_sign_exact_candidate(
                root, old_s, new_s, modes, modes, policy, p_bytes,
                key_ok, "approver-test-k1", "verified-safety-correction", now=fixed_now,
            )
            b_rogue = self._manually_sign_exact_candidate(
                root, old_s, new_s, modes, modes, policy, p_bytes,
                key_rogue, "approver-test-k1", "verified-safety-correction", now=fixed_now,
            )
            b_wrong_ns = self._manually_sign_exact_candidate(
                root, old_s, new_s, modes, modes, policy, p_bytes,
                key_ok, "approver-test-k1", "verified-safety-correction", now=fixed_now,
                namespace_override="git",
            )
            # Confirm all 3 bundles wrap the exact same payload bytes.
            p1 = json.loads(b_valid)["payloadBase64"]
            self.assertEqual(p1, json.loads(b_rogue)["payloadBase64"])
            self.assertEqual(p1, json.loads(b_wrong_ns)["payloadBase64"])

            # Direct repeat calls to _sign_payload on the exact same payload file also never collide.
            shared_payload = root / "same-payload.json"
            shared_payload.write_bytes(base64.b64decode(p1))
            sig_a = self._sign_payload(key_ok, shared_payload, policy["signatureNamespace"])
            sig_b = self._sign_payload(key_ok, shared_payload, "git")
            self.assertNotEqual(sig_a, sig_b)

            ok_res = guard.verify_approval(
                old_s, new_s, modes, modes, changes,
                policy_bytes=p_bytes, pubkeys_bytes=k_bytes, bundle_raw=b_valid, now=fixed_now,
            )
            self.assertTrue(ok_res["verified"])
            for bad_bundle in (b_rogue, b_wrong_ns):
                with self.assertRaises(guard.ApprovalError) as cm:
                    guard.verify_approval(
                        old_s, new_s, modes, modes, changes,
                        policy_bytes=p_bytes, pubkeys_bytes=k_bytes, bundle_raw=bad_bundle, now=fixed_now,
                    )
                self.assertEqual(cm.exception.code, "APPROVAL_SIGNATURE_INVALID")

    def test_e2e_subprocess_and_verify_timeout_fail_closed(self):
        """HANG-04: verify timeout fails closed without leaking payload; test subprocess timeout fails loudly."""
        self.assertEqual(guard.SSH_VERIFY_TIMEOUT_SECONDS, 30)
        fixed_now = datetime(2026, 12, 13, 12, 0, 0, tzinfo=timezone.utc)
        with tempfile.TemporaryDirectory(prefix="safecar-timeout-") as tmp:
            root = Path(tmp)
            key_ok, policy, p_bytes, k_bytes = self._make_policy_and_keys(root, "approver-test-k1")
            mod = copy.deepcopy(self.base_catalog)
            mod["cars"][0]["hardware"]["airbags"]["baseCount"] += 1
            mod_bytes = guard.encoded(mod)
            old_s = guard.snapshot(self.base_files, guard.INITIAL)
            nf = dict(self.base_files)
            nf[guard.CATALOG] = mod_bytes
            new_s = guard.snapshot(nf, "b" * 40)
            modes = {p: "100644" for p in self.base_files}
            changes = guard.compare(old_s, new_s)
            bundle = self._manually_sign_exact_candidate(
                root, old_s, new_s, modes, modes, policy, p_bytes,
                key_ok, "approver-test-k1", "verified-safety-correction", now=fixed_now,
            )

            # (a) Formal verification timeout fails closed with APPROVAL_SIGNATURE_TIMEOUT and passes timeout=30.
            seen_timeout = []

            def fake_timeout(*args, **kwargs):
                seen_timeout.append(kwargs.get("timeout"))
                raise subprocess.TimeoutExpired(cmd=args[0], timeout=kwargs.get("timeout", 30))

            with patch.object(guard.subprocess, "run", side_effect=fake_timeout):
                with self.assertRaises(guard.ApprovalError) as cm:
                    guard.verify_approval(
                        old_s, new_s, modes, modes, changes,
                        policy_bytes=p_bytes, pubkeys_bytes=k_bytes, bundle_raw=bundle, now=fixed_now,
                    )
            self.assertEqual(cm.exception.code, "APPROVAL_SIGNATURE_TIMEOUT")
            self.assertEqual(seen_timeout, [30])
            self.assertNotIn("payloadBase64", str(cm.exception))
            self.assertNotIn("BEGIN SSH SIGNATURE", str(cm.exception))

            # (b) Test signing subprocess timeout fails explicitly (never swallowed).
            pfile = root / "p.json"
            pfile.write_bytes(b"{}")
            with patch.object(subprocess, "run", side_effect=subprocess.TimeoutExpired(cmd="ssh-keygen", timeout=30)):
                with self.assertRaises(subprocess.TimeoutExpired):
                    self._sign_payload(key_ok, pfile, policy["signatureNamespace"])

    @contextlib.contextmanager
    def _registry_fixture(self):
        # Keep the real catalog and omit unchanged image blobs in these registry-only fixtures.
        with tempfile.TemporaryDirectory(prefix="registry-test-") as tmp:
            self.base_files = {guard.CATALOG: self.base_files[guard.CATALOG]}
            key, policy, pb, kb = self._make_policy_and_keys(Path(tmp))
            with self._bare_repo(pb, kb) as (root, repo, env, commit, gate):
                raw = self.base_files[guard.CATALOG]
                ep, ek = empty_registry()
                empty = commit("empty", raw, p_bytes=ep, k_bytes=ek)
                base = commit("register", raw, [empty])
                data = copy.deepcopy(self.base_catalog)
                data["cars"][0]["hardware"]["airbags"]["note"] = "fixture correction"
                candidate = commit("candidate", guard.encoded(data), [base])
                modes = {guard.CATALOG: "100644"}

                def sign(after=data, scope=guard.CORRECTION, *, signer=key, rev=base, principal="approver-test-k1"):
                    old = guard.snapshot(self.base_files, rev)
                    new = guard.snapshot({guard.CATALOG: guard.encoded(after)}, candidate)
                    return self._manually_sign_exact_candidate(
                        root, old, new, modes, modes, policy, pb, signer, principal, scope).decode()

                yield root, env, commit, gate, empty, base, candidate, data, sign, pb, kb

    def _expect_gate(self, result, marker=None):
        output = result.stdout + result.stderr
        if marker is None:
            self.assertEqual(result.returncode, 0)
            self.assertIn(b"PASS", result.stdout)
        else:
            self.assertNotEqual(result.returncode, 0)
            self.assertIn(marker.encode(), output)

    @staticmethod
    def _canonical_sha256(value):
        raw = json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":"), allow_nan=False)
        return hashlib.sha256(raw.encode("utf8")).hexdigest()

    def _check_prepared_manifest(self, root, env, commit, gate, base, data, key, expected_blocks):
        name = f"manifest-{expected_blocks}"
        candidate = commit(name, guard.encoded(data), [base])
        bundle = self._cli_sign_and_bundle(
            root, env, base, candidate, key, "approver-test-k1", guard.MIGRATION, name)
        directory = root / f"{name}-prep"
        manifest = json.loads((directory / "diff-manifest.json").read_bytes())
        raw = (directory / "approval-payload.json").read_bytes()
        self.assertEqual(raw, base64.b64decode(json.loads(bundle)["payloadBase64"], validate=True))
        payload = json.loads(raw)
        self.assertEqual(manifest["candidateCommit"], candidate)
        self.assertNotIn("candidateCommit", payload)  # Only the manifest identifies the candidate commit.
        self.assertEqual(payload["baseCommit"], base)
        for group, count, digest in (
            ("allChanges", "allDiffCount", "allDiffSha256"),
            ("blockingChanges", "blockingDiffCount", "blockingDiffSha256"),
            ("blockingItems", "blockingDiffCount", "approvedItemsDigest"),
            ("structuralDiffs", "structuralDiffCount", "structuralDiffSha256"),
            ("affectedCars", "affectedCarCount", "affectedCarsSha256"),
        ):
            with self.subTest(group=group):
                rows = manifest[group]
                self.assertTrue(rows)
                self.assertEqual(payload[count], len(rows))
                self.assertEqual(payload[digest], self._canonical_sha256(rows))
        blocks = [row for row in manifest["allChanges"] if row["block"]]
        self.assertEqual(manifest["blockingChanges"], blocks)
        self.assertEqual(payload["blockingCodeCounts"], Counter(row["code"] for row in blocks))
        items = manifest["blockingItems"]
        self.assertEqual(len(items), expected_blocks)
        self.assertEqual(items, [
            {"code": row["code"], "target": row["target"], "path": row["path"],
             "itemDigest": self._canonical_sha256(row)} for row in blocks
        ])
        if expected_blocks <= 20:
            self.assertEqual(payload["approvedItems"], items)
        else:
            self.assertIsNone(payload["approvedItems"])
        result = gate(base, candidate, bundle.decode())
        self._expect_gate(result)
        self.assertIn(b"PASS_APPROVED", result.stdout)
        return payload

    @contextlib.contextmanager
    def _manifest_fixture(self):
        with tempfile.TemporaryDirectory(prefix="manifest-keys-") as tmp:
            key, _, pb, kb = self._make_policy_and_keys(Path(tmp))
            self.base_files = {guard.CATALOG: self.base_files[guard.CATALOG]}
            with self._bare_repo(pb, kb) as (root, _, env, commit, gate):
                base = commit("base", self.base_files[guard.CATALOG])

                def check(data, expected_blocks):
                    return self._check_prepared_manifest(root, env, commit, gate, base, data, key, expected_blocks)

                yield check

    def test_manifest_five_digests_counts_and_candidate_commit(self):
        with self._manifest_fixture() as check:
            data = copy.deepcopy(self.base_catalog)
            data["updatedAt"] = "2026-12-13"  # Include INFO in allChanges alongside a BLOCK.
            data["cars"][0]["hardware"]["airbags"]["note"] = "合成测试"
            payload = check(data, 1)
            self.assertEqual(payload["allDiffCount"], 2)

    def test_approved_items_inline_at_20_digest_only_at_21(self):
        with self._manifest_fixture() as check:
            for count, count_edits in ((20, 9), (21, 10)):
                with self.subTest(blocks=count):
                    data = copy.deepcopy(self.base_catalog)
                    verified = [c for c in data["cars"] if c["verificationStatus"] == "community-verified"]
                    # Ten notes, nine or ten counts, and one BULK_SAFETY block.
                    for i, car in enumerate(verified[:10]):
                        airbags = car["hardware"]["airbags"]
                        airbags["note"] = "inline limit fixture"
                        if i < count_edits:
                            airbags["baseCount"] += 1
                    payload = check(data, count)
                    self.assertEqual(payload["blockingCodeCounts"], {"VERIFIED_FIELD": count - 1, "BULK_SAFETY": 1})

    def test_two_approvers_single_signatures_are_scope_isolated(self):
        with tempfile.TemporaryDirectory(prefix="two-approvers-") as tmp:
            key_a, policy, _, signer_a = self._make_policy_and_keys(Path(tmp), "approver-a", (guard.CORRECTION,))
            key_b, _, _, signer_b = self._make_policy_and_keys(Path(tmp), "approver-b", (guard.MIGRATION,))
            policy["approvers"]["approver-b"] = [guard.MIGRATION]
            pb, kb = guard.encoded(policy), signer_a + signer_b
            self.assertEqual(policy["approvers"], {"approver-a": ["verified-safety-correction"],
                                                   "approver-b": ["stage03-unknown-migration"]})
            self.base_files = {guard.CATALOG: self.base_files[guard.CATALOG]}
            with self._bare_repo(pb, kb) as (root, _, _, commit, gate):
                # Both scopes allow the same edit, so only the signer's grant varies.
                base = commit("base", self.base_files[guard.CATALOG])
                data = copy.deepcopy(self.base_catalog)
                data["cars"][0]["hardware"]["airbags"]["note"] = "scope fixture"
                raw = guard.encoded(data)
                candidate = commit("candidate", raw, [base])
                old = guard.snapshot(self.base_files, base)
                new = guard.snapshot({guard.CATALOG: raw}, candidate)
                modes = {guard.CATALOG: "100644"}
                for principal, key, allowed, denied in (
                    ("approver-a", key_a, guard.CORRECTION, guard.MIGRATION),
                    ("approver-b", key_b, guard.MIGRATION, guard.CORRECTION),
                ):
                    for scope in (allowed, denied, "stage03-verified-correction"):
                        with self.subTest(principal=principal, scope=scope):
                            bundle = self._manually_sign_exact_candidate(
                                root, old, new, modes, modes, policy, pb, key, principal, scope)
                            result = gate(base, candidate, bundle.decode())
                            if scope == allowed:
                                self._expect_gate(result)
                                self.assertIn(b"PASS_APPROVED", result.stdout)
                            else:
                                self._expect_gate(result, "APPROVAL_SCOPE_DENIED")

    @contextlib.contextmanager
    def _fixed_clock_approval(self):
        with tempfile.TemporaryDirectory(prefix="approval-clock-") as tmp:
            root = Path(tmp)
            key, policy, pb, kb = self._make_policy_and_keys(root)
            data = copy.deepcopy(self.base_catalog)
            data["cars"][0]["hardware"]["airbags"]["note"] = "clock fixture"
            old = guard.snapshot({guard.CATALOG: self.base_files[guard.CATALOG]}, guard.INITIAL)
            new = guard.snapshot({guard.CATALOG: guard.encoded(data)}, "a" * 40)
            modes = {guard.CATALOG: "100644"}
            changes = guard.compare(old, new)

            def prepare(hours):
                payload, _ = guard.build_approval_payload(
                    old, new, modes, modes, pb, approver_id="approver-test-k1", scope_name=guard.CORRECTION,
                    reason="fixture", evidence_refs=[{"type": "official-source", "ref": "fixture",
                                                      "summary": "fixture"}], ttl_hours=hours)
                return payload

            def sign(payload):
                path = root / "payload.json"
                raw = guard.encoded(payload)
                path.write_bytes(raw)
                signature = self._sign_payload(key, path, policy["signatureNamespace"])
                return guard.create_approval_bundle(raw, signature.read_bytes())

            def verify(bundle):
                return guard.verify_approval(old, new, modes, modes, changes, policy_bytes=pb,
                                             pubkeys_bytes=kb, bundle_raw=bundle)

            with patch.object(guard, "datetime", wraps=datetime) as clock:
                clock.now.return_value = datetime(2026, 12, 13, 12, tzinfo=timezone.utc)
                yield clock, prepare, sign, verify

    def test_resigned_single_manifest_field_mismatches(self):
        with self._fixed_clock_approval() as (_, prepare, sign, verify):
            payload = prepare(24)
            self.assertTrue(verify(sign(payload))["verified"])
            # Re-sign each change so signature failure cannot mask a missing summary comparison.
            for field, error in (
                ("allDiffSha256", "APPROVAL_ALL_DIFF_MISMATCH"),
                ("allDiffCount", "APPROVAL_ALL_DIFF_MISMATCH"),
                ("blockingDiffSha256", "APPROVAL_BLOCKING_DIFF_MISMATCH"),
                ("blockingDiffCount", "APPROVAL_FORMAT_ERROR"),  # No longer sums to blockingCodeCounts.
                ("approvedItemsDigest", "APPROVAL_BLOCKING_DIFF_MISMATCH"),
                ("approvedItems", "APPROVAL_BLOCKING_DIFF_MISMATCH"),
                ("structuralDiffSha256", "APPROVAL_STRUCTURAL_DIFF_MISMATCH"),
                ("structuralDiffCount", "APPROVAL_STRUCTURAL_DIFF_MISMATCH"),
                ("affectedCarsSha256", "APPROVAL_TARGETS_MISMATCH"),
                ("affectedCarCount", "APPROVAL_TARGETS_MISMATCH"),
            ):
                with self.subTest(field=field):
                    if field == "approvedItems":
                        changed = None
                    elif field.endswith("Count"):
                        changed = payload[field] + 1
                    else:
                        changed = "0" * 64
                    self.assertNotEqual(payload[field], changed)
                    bundle = sign({**payload, field: changed})
                    with self.assertRaisesRegex(guard.ApprovalError, error):
                        verify(bundle)

    def test_fixed_clock_ttl_hours_boundaries(self):
        with self._fixed_clock_approval() as (_, prepare, sign, verify):
            for hours, expiry in ((1, "2026-12-13T13:00:00Z"), (168, "2026-12-20T12:00:00Z")):
                with self.subTest(hours=hours):
                    payload = prepare(hours)
                    self.assertEqual(payload["issuedAt"], "2026-12-13T12:00:00Z")
                    self.assertEqual(payload["expiresAt"], expiry)
                    self.assertTrue(verify(sign(payload))["verified"])
            for hours in (0, 169):
                with self.subTest(hours=hours), self.assertRaisesRegex(guard.ApprovalError, "APPROVAL_TTL_EXCEEDED"):
                    prepare(hours)
            for expiry, error in (("2026-12-13T12:00:00Z", "APPROVAL_FORMAT_ERROR"),
                                  ("2026-12-20T13:00:00Z", "APPROVAL_TTL_EXCEEDED")):
                with self.subTest(expiresAt=expiry):
                    bundle = sign(dict(prepare(1), expiresAt=expiry))
                    with self.assertRaisesRegex(guard.ApprovalError, error):
                        verify(bundle)

    def test_fixed_clock_future_issued_at_and_exact_expiry(self):
        with self._fixed_clock_approval() as (clock, prepare, sign, verify):
            issued = clock.now.return_value
            bundle = sign(prepare(1))
            expires = issued + timedelta(hours=1)
            clock.now.return_value = issued - timedelta(seconds=300)
            self.assertTrue(verify(bundle)["verified"])
            clock.now.return_value = issued - timedelta(seconds=301)
            with self.assertRaisesRegex(guard.ApprovalError, "APPROVAL_FUTURE_ISSUED"):
                verify(bundle)
            clock.now.return_value = expires
            self.assertTrue(verify(bundle)["verified"])
            clock.now.return_value = expires + timedelta(seconds=1)
            with self.assertRaisesRegex(guard.ApprovalError, "APPROVAL_EXPIRED"):
                verify(bundle)

    def test_signature_bytes_changed_with_identical_payload(self):
        with self._fixed_clock_approval() as (_, prepare, sign, verify):
            bundle = sign(prepare(1))
            self.assertTrue(verify(bundle)["verified"])
            original = json.loads(bundle)
            # Flip a bit in the final Ed25519 signature byte, preserving the SSH armor and both Base64 layers.
            lines = base64.b64decode(original["signatureBase64"], validate=True).splitlines(keepends=True)
            body = bytearray(base64.b64decode(b"".join(line.strip() for line in lines[1:-1]), validate=True))
            body[-1] ^= 1
            encoded = base64.b64encode(body)
            width = len(lines[1].strip())
            armor = lines[0] + b"".join(encoded[i:i + width] + b"\n" for i in range(0, len(encoded), width)) + lines[-1]
            changed = dict(original, signatureBase64=base64.b64encode(armor).decode())
            self.assertNotEqual(changed["signatureBase64"], original["signatureBase64"])
            self.assertEqual(changed["payloadBase64"], original["payloadBase64"])
            with self.assertRaisesRegex(guard.ApprovalError, "APPROVAL_SIGNATURE_INVALID"):
                verify(guard.encoded(changed))

    def test_disabled_rollback_real_signatures_and_cli(self):
        with self._registry_fixture() as (root, env, commit, gate, empty, base, cand, data, sign, pb, kb):
            scope = "data-rollback"
            raw = self.base_files[guard.CATALOG]
            for car in [c for c in data["cars"] if c["verificationStatus"] == "community-verified"][:6]:
                car["hardware"]["airbags"]["note"] = "six new fixture notes"
            six = commit("new notes", guard.encoded(data), [base])
            self._expect_gate(gate(base, six, sign(data)), "APPROVAL_SCOPE_LIMIT_EXCEEDED")
            bundle = sign(data, scope)
            self._expect_gate(gate(base, six, bundle), "APPROVAL_SCOPE_DENIED")
            restored = commit("existing history value", raw, [six])
            self._expect_gate(gate(six, restored, sign(self.base_catalog, scope, rev=six)), "APPROVAL_SCOPE_DENIED")
            ev = root / "ev"
            ev.write_bytes(guard.encoded([{"type": "official-source", "ref": "fixture", "summary": "fixture"}]))
            obj = json.loads(bundle)
            payload, sig = root / "payload", root / "sig"
            payload.write_bytes(base64.b64decode(obj["payloadBase64"]))
            sig.write_bytes(base64.b64decode(obj["signatureBase64"]))
            guard._verify_ssh_signature(payload.read_bytes(), sig.read_bytes(), kb.decode().strip(),
                                        "approver-test-k1", "safecar-atlas-catalog-approval")
            out = root / "denied"
            for args in (["prepare-approval", base, six, "--out-dir", str(out), "--scope", scope,
                          "--approver", "approver-test-k1", "--reason", "fixture", "--evidence-file", str(ev)],
                         ["bundle-approval", "--payload", str(payload), "--sig", str(sig), "--out", str(out)]):
                proc = subprocess.run([sys.executable, "-I", "-B", "-X", "utf8", guard.__file__, *args],
                                      cwd=root, env=env, stdin=subprocess.DEVNULL, capture_output=True, timeout=300)
                self._expect_gate(proc, "APPROVAL_SCOPE_DENIED")
                self.assertFalse(out.exists())

    def test_signed_field_types_parent_and_arrays(self):
        with self._registry_fixture() as (_, _, commit, gate, _, base, cand, data, sign, pb, kb):
            modes = {guard.CATALOG: "100644"}
            old = guard.snapshot(self.base_files, base)
            for scope in (guard.CORRECTION, guard.MIGRATION):
                def verify(obj):
                    new = guard.snapshot({guard.CATALOG: guard.encoded(obj)}, cand)
                    return guard.verify_approval(old, new, modes, modes, guard.compare(old, new),
                                                 policy_bytes=pb, pubkeys_bytes=kb, bundle_raw=sign(obj, scope).encode())
                for field, value in (("undefined", 0), ("undefined", []), ("undefined", {}),
                                     ("undefined", [{"label": "fixture"}]), ("note", [{"label": "fixture"}])):
                    bad = copy.deepcopy(data)
                    bad["cars"][0]["hardware"]["airbags"][field] = value
                    with self.subTest(scope=scope, field=field, value=value):
                        with self.assertRaisesRegex(guard.ApprovalError, "APPROVAL_DISALLOWED_CHANGE"):
                            verify(bad)
                bad = copy.deepcopy(data)
                car = next(c for c in bad["cars"] if c["hardware"]["batterySafety"] is None)
                car["hardware"]["batterySafety"] = {"chemistry": "fixture", "packProtection": "fixture",
                                                    "unknown": [{"label": "fixture"}]}
                with self.assertRaisesRegex(guard.ApprovalError, "APPROVAL_DISALLOWED_CHANGE"):
                    verify(bad)
                good = copy.deepcopy(data)
                good["cars"][0]["groupAdvice"]["highlights"].append("fixture")
                self.assertTrue(verify(good)["verified"])
                target = commit("array", guard.encoded(good), [base])
                self._expect_gate(gate(base, target, sign(good, scope)))

    def test_registration_rotation_and_revocation(self):
        with self._registry_fixture() as (root, _, commit, gate, empty, base, cand, data, sign, pb, kb):
            raw = self.base_files[guard.CATALOG]
            ep, ek = empty_registry()
            self._expect_gate(gate(empty, base))
            signed = sign()
            self._expect_gate(gate(base, cand, signed))
            self._expect_gate(gate(base, cand, sign(principal="not-registered")), "APPROVAL_UNTRUSTED_APPROVER")
            new_key, _, new_policy, new_keys = self._make_policy_and_keys(root)
            self.assertEqual(new_policy, pb)
            rotated = commit("rotate", raw, [base], k_bytes=new_keys)
            self._expect_gate(gate(base, rotated))
            after = commit("after rotation", guard.encoded(data), [rotated], k_bytes=new_keys)
            self._expect_gate(gate(rotated, after, signed), "APPROVAL_SIGNATURE_INVALID")
            self._expect_gate(gate(rotated, after, sign(rev=rotated)), "APPROVAL_SIGNATURE_INVALID")
            fresh = sign(signer=new_key, rev=rotated)
            self._expect_gate(gate(rotated, after, fresh))
            revoked = commit("revoke", raw, [rotated], p_bytes=ep, k_bytes=ek)
            self._expect_gate(gate(rotated, revoked))
            final = commit("after revoke", guard.encoded(data), [revoked], p_bytes=ep, k_bytes=ek)
            self._expect_gate(gate(revoked, final, fresh), "APPROVAL_NO_TRUSTED_APPROVERS")

    def test_trusted_registration_gate_rejects_mixed_and_invalid_entries(self):
        with self._registry_fixture() as (_, _, commit, gate, empty, base, _, _, _, pb, kb):
            raw = self.base_files[guard.CATALOG]
            ep, ek = empty_registry()
            reduced = json.loads(pb)
            reduced["approvers"]["approver-test-k1"] = [guard.CORRECTION]
            self._expect_gate(gate(base, commit("narrow", raw, [base], p_bytes=guard.encoded(reduced))))
            for path in ("src/App.tsx", ".github/workflows/ci.yml", "scripts/tests/test_catalog_guard.py",
                         "edgeone.json", "scripts/catalog_guard.py", "README.md", "Scripts/Approval_Policy.json"):
                with self.subTest(path=path):
                    mixed = commit("mixed", raw, [empty], extra={path: b"fixture"})
                    self._expect_gate(gate(empty, mixed), "Registration changes")
            for policy, keys, marker in (
                (pb, ek, "APPROVAL_REGISTRY_INVALID"), (ep, kb, "APPROVAL_REGISTRY_INVALID"),
                (pb, kb + kb, "APPROVAL_PUBKEYS_INVALID"), (pb, b"bad", "APPROVAL_PUBKEYS_INVALID"),
                (("100755", pb), kb, "regular 100644"), (pb, ("120000", kb), "regular 100644"),
                (guard.encoded(dict(reduced, approvers={"approver-test-k1": ["data-rollback"]})),
                 kb, "APPROVAL_POLICY_INVALID"),
            ):
                target = commit("invalid", raw, [empty], p_bytes=policy, k_bytes=keys)
                self._expect_gate(gate(empty, target), marker)

    def test_approval_errors_never_print_payload(self):
        with self._registry_fixture() as (_, _, _, gate, _, base, cand, _, sign, _, _):
            obj = json.loads(sign())
            original = json.loads(base64.b64decode(obj["payloadBase64"]))
            for case in ("unicode", "overflow", "type"):
                payload = copy.deepcopy(original)
                payload["reason"] = "QA_REDACTION_CHECK"
                payload["evidenceRefs"][0]["summary"] = "QA_EVIDENCE_CHECK"
                if case == "unicode":
                    payload["evidenceRefs"][0]["summary"] += chr(0xd800)
                if case == "type":
                    payload["evidenceRefs"][0]["type"] = []
                buf = json.dumps(payload, sort_keys=True, separators=(",", ":"), ensure_ascii=True).encode()
                if case == "overflow":
                    buf = buf.replace(b'"schemaVersion":1', b'"schemaVersion":1e9999')
                obj["payloadBase64"] = base64.b64encode(buf).decode()
                result = gate(base, cand, guard.encoded(obj).decode())
                self._expect_gate(result, "APPROVAL_FORMAT_ERROR")
                for marker in (b"QA_REDACTION_CHECK", b"QA_EVIDENCE_CHECK", obj["signatureBase64"].encode(),
                               obj["payloadBase64"].encode(), b"BEGIN SSH SIGNATURE"):
                    self.assertNotIn(marker, result.stdout + result.stderr)

    def test_real_gate_children_do_not_inherit_bundle(self):
        audit = b"""import sys, os
def audit(event, args):
    if event == 'subprocess.Popen':
        env = args[3] if args[3] is not None else os.environ
        if 'CATALOG_APPROVAL_BUNDLE' in env:
            raise RuntimeError('unexpected approval environment')
        print('child checked')
sys.addaudithook(audit)
"""
        self.gate_program = audit + self.gate_program
        with self._registry_fixture() as (_, _, _, gate, _, base, cand, _, sign, _, _):
            bundle = sign()
            result = gate(base, cand, bundle)
            self._expect_gate(result)
            self.assertGreaterEqual(result.stdout.count(b"child checked"), 8)
            self.assertNotIn(bundle.encode(), result.stdout + result.stderr)
            self.assertNotIn(base64.b64encode(bundle.encode()), result.stdout + result.stderr)
            self.assertIn(guard.digest(bundle.encode()).encode(), result.stdout)
        with patch.dict(os.environ, {"CATALOG_APPROVAL_BUNDLE": "fixture"}):
            self.assertNotIn("CATALOG_APPROVAL_BUNDLE", guard._minimal_subprocess_env())
            with patch.object(guard.subprocess, "run") as call:
                guard.git("status")
                self.assertNotIn("CATALOG_APPROVAL_BUNDLE", call.call_args.kwargs["env"])

    def test_wire_signed_digests_and_tampering(self):
        with self._registry_fixture() as (_, _, _, gate, _, base, cand, _, sign, _, _):
            raw = sign().encode()
            wire = base64.b64encode(raw)
            result = gate(base, cand, transport=wire.decode())
            self._expect_gate(result)
            self.assertIn(b"PASS_APPROVED", result.stdout)
            for key, value in (("approvalBundleSha256", raw), ("transportSha256", wire)):
                self.assertIn(key.encode(), result.stdout)
                self.assertIn(hashlib.sha256(value).hexdigest().encode(), result.stdout)
                self.assertNotIn(value, result.stdout + result.stderr)
            obj = json.loads(raw)
            payload = json.loads(base64.b64decode(obj["payloadBase64"]))
            payload["reason"] = "QA_TRANSPORT_TAMPER"
            obj["payloadBase64"] = base64.b64encode(guard.encoded(payload)).decode()
            changed = guard.encoded(obj)
            for buf, code in ((changed, "APPROVAL_SIGNATURE_INVALID"), (raw + b"\n", "APPROVAL_FORMAT_ERROR")):
                wire = base64.b64encode(buf)
                result = gate(base, cand, transport=wire.decode())
                self._expect_gate(result, code)
                for marker in (buf, wire, obj["signatureBase64"].encode(), obj["payloadBase64"].encode(),
                               b"QA_TRANSPORT_TAMPER", b"Traceback"):
                    self.assertNotIn(marker, result.stdout + result.stderr)

    def test_wire_invalid_fails_closed_without_echo(self):
        with self._registry_fixture() as (_, _, _, gate, _, base, cand, _, _, _, _):
            for bad in ("QA_SECRET_DO_NOT_LOG!", "QR==", base64.b64encode(b"QA_PRIVATE\xff").decode()):
                result = gate(base, cand, transport=bad)
                self._expect_gate(result, "APPROVAL_TRANSPORT_INVALID")
                for marker in (bad.encode(), b"QA_SECRET", b"QA_PRIVATE", b"Traceback"):
                    self.assertNotIn(marker, result.stdout + result.stderr)

    def test_wire_missing_empty_and_irrelevant_on_registration_and_ordinary_pr(self):
        with self._registry_fixture() as (_, _, commit, gate, empty, base, cand, _, _, _, _):
            data = copy.deepcopy(self.base_catalog)
            next(c for c in data["cars"] if c["verificationStatus"] == "unverified")["keywords"].append("qa")
            low = commit("ordinary", guard.encoded(data), [base])
            for wire in (None, ""):
                self._expect_gate(gate(base, low, transport=wire))
                self._expect_gate(gate(base, cand, transport=wire), "APPROVAL_MISSING")
            for wire in ("malformed !", "e30="):
                result = gate(base, low, transport=wire)
                self._expect_gate(result)
                self.assertIn(b"IGNORED_NO_BLOCKING_CHANGES", result.stdout)
                self._expect_gate(gate(empty, base, transport=wire))


class ApprovalTransport(unittest.TestCase):
    def setUp(self):
        self.workflow = Path(WorkflowGate.workflow).read_text(encoding="utf8")
        self.fixture = WorkflowGate()
        self.fixture.setUp()
        self.decode = self.fixture.gate.__globals__["decode_transport"]

    def test_wire_exact_bytes_and_digests(self):
        raw = guard.encoded({"qa": "\u6d4b\u8bd5"})
        wire = guard.encode_transport(raw)
        self.assertEqual(wire, base64.b64encode(raw))
        self.assertEqual(self.decode(wire.decode("ascii")), raw)
        self.assertEqual(guard.bundle_digests(raw), {
            "approvalBundleSha256": hashlib.sha256(raw).hexdigest(),
            "transportSha256": hashlib.sha256(wire).hexdigest(),
        })

    def test_capacity_before_and_after_decoding(self):
        self.assertEqual((guard.MAX_BUNDLE_BYTES, guard.MAX_TRANSPORT_BYTES), (32768, 43692))
        raw = b"x" * 32768
        wire = guard.encode_transport(raw)
        self.assertEqual(len(wire), 43692)
        self.assertEqual(self.decode(wire.decode()), raw)
        larger = base64.b64encode(raw + b"x")
        self.assertEqual(len(larger), len(wire))
        self.assertIsNone(self.decode(larger.decode()))
        with self.assertRaises(guard.ApprovalError):
            guard.encode_transport(raw + b"x")
        with patch.object(base64, "b64decode") as decoder:
            self.assertIsNone(self.decode("A" * 43693))
            decoder.assert_not_called()

    def test_strict_alphabet_padding_whitespace_and_utf8(self):
        self.assertEqual(self.decode("QQ=="), b"A")
        for value in ("", "QR==", "QUJ=", "QQ=", "QQ===", "=QQ=", "QUJD=", "QQ==QQ==", "Q-Q_",
                      "QQ!=", "QQ== ", " QQ==", "Q\tQ==", "QQ==\n", "QQ==\r\n", "\ufeffQQ==", "/w=="):
            with self.subTest(value=value):
                self.assertIsNone(self.decode(value))
        with self.assertRaises(guard.ApprovalError):
            guard.encode_transport(b"\xff")

    def test_policy_and_generator_hard_limit(self):
        import inspect
        policy = guard.parse_approval_policy(Path(guard.APPROVAL_POLICY_PATH).read_bytes())
        self.assertEqual(policy["maxBundleBytes"], 32768)
        with self.assertRaises(guard.ApprovalError) as error:
            guard.parse_approval_policy(guard.encoded(dict(policy, maxBundleBytes=32769)))
        self.assertEqual(error.exception.code, "APPROVAL_POLICY_INVALID")
        create = guard.create_approval_bundle
        self.assertEqual(inspect.signature(create).parameters["max_bundle_bytes"].default, 32768)
        payload = guard.encoded({"scope": guard.CORRECTION, "qa": "x" * 25000})
        sig = b"-----BEGIN SSH SIGNATURE-----\nAAAA\n-----END SSH SIGNATURE-----\n"
        for args in ((), (65536,)):
            with self.assertRaises(guard.ApprovalError) as error:
                create(payload, sig, *args)
            self.assertEqual(error.exception.code, "APPROVAL_EXCEEDS_MAX_SIZE")

    def test_sidecar_no_newline_and_no_overwrite(self):
        with tempfile.TemporaryDirectory() as tmp:
            target = Path(tmp) / "bundle.json"
            sidecar = Path(str(target) + ".b64")
            raw = b'{"qa":1}'
            guard.write_bundle_files(target, raw)
            self.assertEqual(target.read_bytes(), raw)
            self.assertEqual(sidecar.read_bytes(), base64.b64encode(raw))
            if os.name == "posix":
                for path in (target, sidecar):
                    self.assertEqual(stat.S_IMODE(path.stat().st_mode), 0o600)
            target.unlink()
            with self.assertRaises((FileExistsError, guard.ApprovalError, ValueError)):
                guard.write_bundle_files(target, b"{}")
            self.assertFalse(target.exists())
            self.assertEqual(sidecar.read_bytes(), base64.b64encode(raw))

    def test_workflow_rejects_misplaced_or_additional_secret(self):
        text = self.workflow
        assert_secret_boundary(self, text)
        line = next(row for row in text.splitlines() if "secrets." in row)
        removed = text.replace(line + "\n", "")
        for bad in (removed, removed.replace("    steps:", "    env:\n" + line[4:] + "\n    steps:"),
                    removed.replace("      - name: Test protection", "      - name: Other\n        env:\n" +
                                    line + "\n        run: true\n      - name: Test protection"),
                    text.replace("        env:", "        with:"),
                    text.replace("secrets.", "vars."), text.replace("secrets.", "secrets.EXTRA_"),
                    text + "\nenv:\n  OTHER: ${{ secrets['OTHER'] }}\n",
                    text + "\nenv:\n  OTHER: ${{ toJSON(secrets) }}\n"):
            with self.assertRaises(AssertionError):
                assert_secret_boundary(self, bad)

    def test_private_temp_cleanup_and_no_child_inheritance(self):
        wf = self.fixture
        raw = b'{"qa":"temporary_secret"}'
        wire = base64.b64encode(raw).decode()
        seen = []

        def inspect_child(cmd, **kwargs):
            self.assertNotIn("CATALOG_APPROVAL_BUNDLE", os.environ)
            self.assertNotIn("CATALOG_APPROVAL_BUNDLE", kwargs["env"])
            for secret in (wire, raw.decode()):
                self.assertNotIn(secret, repr(cmd))
                self.assertNotIn(secret, repr(kwargs["env"]))
                self.assertNotIn(secret.encode(), kwargs["input"])
            path = Path(cmd[cmd.index("--approval-bundle-file") + 1])
            seen.append(path)
            self.assertEqual(path.read_bytes(), raw)
            if os.name == "posix":
                self.assertEqual(stat.S_IMODE(path.stat().st_mode), 0o600)
                self.assertEqual(stat.S_IMODE(path.parent.stat().st_mode), 0o700)
            if failure:
                raise failure

        wf.run.side_effect = inspect_child
        for failure in (None, subprocess.TimeoutExpired("python", 300), subprocess.CalledProcessError(1, "python")):
            with patch.dict(os.environ, {"CATALOG_APPROVAL_BUNDLE": wire}):
                with self.assertRaises(type(failure)) if failure else contextlib.nullcontext():
                    wf.gate(wf.base, wf.head)
                self.assertNotIn("CATALOG_APPROVAL_BUNDLE", os.environ)
            self.assertFalse(seen[-1].parent.exists())
        self.assertEqual(len(seen), 3)


class ProfileGuard(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        from test_validate_cars import profile_car, add_photo, add_sample
        cls.photo = staticmethod(add_photo)
        cls.sample = staticmethod(add_sample)
        cls.template = profile_car()
        cls.template.update({
            "brand": "合成品牌", "model": "合成样车", "code": "SYN-01",
            "keywords": [], "price": {}, "imageUrl": None, "groupAdvice": {"highlights": [], "pitfalls": []},
        })
        cls.template["hardware"]["airbags"].update(knee=False, rearSide=False)
        row = {"type": "待核实", "dlt": "unknown"}
        cls.template["hardware"].update(
            activeSafety={"aebStandard": False, "l2Standard": False}, seatbelts={"front": row, "rear": row},
            bodyStructure={"highStrengthSteelRatio": None, "hotFormedSteelRatio": None}, batterySafety=None)

    def setUp(self):
        self.car = copy.deepcopy(self.template)
        self.p = self.car["safetyProfile"]
        self.images = {}

    def snap(self, cars=None):
        data = {"cars": cars if cars is not None else [self.car], "version": "2.0.0", "updatedAt": "2026-01-01"}
        return guard.snapshot({guard.CATALOG: guard.encoded(data), **self.images}, None)

    def protected(self, old):
        changes = guard.compare(old, self.snap())
        self.assertIn("PROFILE_PROTECTED_CHANGE", [c["code"] for c in changes if c["block"]])
        return changes

    def test_existing_format_identity_and_stdin(self):
        snap = guard.read_snapshot("HEAD")
        self.assertEqual(snap["format"], 1)
        head_raw = guard.git("show", "HEAD:" + guard.CATALOG)
        self.assertEqual(snap["jsonSha256"], hashlib.sha256(guard.encoded(json.loads(head_raw))).hexdigest())
        self.assertEqual(snap["rawSha256"], hashlib.sha256(head_raw).hexdigest())
        self.assertEqual(guard.read_snapshot(guard.INITIAL)["jsonSha256"],
                         "0234d3ff7ea1e957d54bc013681f7a6d76f4ef12e17898ce82b1e25f32b6a0d6")
        for item in snap["cars"].values():
            self.assertEqual(item["sha256"], hashlib.sha256(guard.encoded(item["record"])).hexdigest())
        for args in (["verify"], ["compare", "HEAD"]):
            result = subprocess.run([sys.executable, "-I", "-B", "-X", "utf8", "-", *args],
                                    input=Path(guard.__file__).read_bytes(), capture_output=True)
            self.assertEqual(result.returncode, 0, result.stderr)
        for path in ["src/utils/fieldEvidence.ts", "src/components/FieldEvidenceDetails.tsx",
                     "scripts/tests/test_validate_cars.py", "src/utils/__tests__/fieldEvidence.test.ts"]:
            self.assertTrue(backup.allowed(path))

    def test_pending_increment_and_bulk_edges(self):
        for size, limit in [(161, 9), (300, 10)]:
            cars = [dict(self.car, id=f"car-{i}") for i in range(size)]
            for car in cars:
                del car["safetyProfile"]
            old = self.snap(cars)
            for i in range(limit):
                cars[i]["safetyProfile"] = self.p
                if i + 1 in (1, limit - 1, limit):
                    diff = guard.compare(old, self.snap(cars))
                    self.assertEqual([x["code"] for x in diff if x["block"]],
                                     [] if i + 1 < limit else ["BULK_SAFETY"])
                    self.assertEqual(sum(x["code"] == "SAFETY" for x in diff), i + 1)

    def test_new_car_verified_and_conclusions(self):
        new = self.protected(self.snap([]))
        self.assertIn("NEW_SAFETY", [x["code"] for x in new if x["path"] == "safetyProfile"])
        base = dict(self.car)
        del base["safetyProfile"]
        self.car["verificationStatus"] = base["verificationStatus"] = "community-verified"
        self.assertIn("VERIFIED_FIELD", [x["code"] for x in self.protected(self.snap([base]))])
        self.car["verificationStatus"] = base["verificationStatus"] = "unverified"
        old = self.snap([base])
        for entity in [self.p["claims"]["c-a"], self.p["sources"]["s-a"]]:
            with patch.dict(entity, review={"status": "checked", "checkedAt": "2026-02-01"}):
                self.protected(old)
        self.p["claims"]["c-a"]["result"]["value"] = "standard"
        changes = self.protected(old)
        policy = guard.parse_approval_policy(empty_registry()[0])
        self.assertEqual(policy["approvers"], {})
        for scope in guard.ACTIVE_SCOPES:
            with self.assertRaises(guard.ApprovalError):
                guard.check_scope_authorization(policy, scope, changes, [], ["test-car"])

    def test_old_entities_and_new_nested_assertions(self):
        old = self.snap()
        p = self.p
        for obj, change in [(p, {"seriesId": "series-z"}),
                            (p["versions"]["v-1"], {"modelYear": 2027}),
                            (p["sources"]["s-a"], {"locator": {"page": 8}}),
                            (p["claims"]["c-a"], {"target": {"fieldKey": "hardware.airbags.knee"}}),
                            (self.car["referenceLinks"][0], {"label": "更改图注"}),
                            (self.car["hardware"]["airbags"], {"center": False}),
                            (self.car, {"safetyTags": ["standard-center-airbag"]})]:
            with patch.dict(obj, change):
                self.protected(old)
        p["sources"]["s-b"] = copy.deepcopy(p["sources"]["s-a"])
        p["sources"]["s-b"]["subject"]["versionId"] = "v-2"
        p["versions"]["v-2"] = dict(p["versions"]["v-1"], basisSourceIds=["s-b"])
        self.assertNotIn("PROFILE_PROTECTED_CHANGE", [r["code"] for r in guard.compare(old, self.snap())])
        with patch.dict(p, currentVersionId="v-2"):
            self.protected(old)
        with patch.dict(p["sources"]["s-b"], review={"status": "checked", "checkedAt": "2026-02-01"}):
            self.protected(old)
        p["claims"]["c-new"] = p["claims"].pop("c-a")
        self.protected(old)
        del self.car["safetyProfile"]
        self.protected(old)

    def test_reference_boundaries_and_same_url_replacement(self):
        url = self.photo(self.car, b"photo")
        self.images["public" + url] = b"photo"
        self.sample(self.car)
        old = self.snap()
        for row, change in [(self.car["evidenceImages"][0], {"caption": "不同描述"}),
                            (self.car["crashTests"][0], {"testedTrim": "换版"}),
                            (self.p["reports"]["r-a"], {"sampleTrim": "重新绑定"})]:
            with patch.dict(row, change):
                self.protected(old)
        self.images["public" + url] = b"other"
        self.protected(old)
        for key in ["evidenceImages", "referenceLinks", "crashTests"]:
            with patch.dict(self.car, {key: []}), self.assertRaisesRegex(ValueError, "PROFILE_PROTECTED_CHANGE"):
                self.snap()
        for change in [{"schemaVersion": True}, {"extra": 1}, {"claims": {"constructor": {}}}]:
            with patch.dict(self.p, change), self.assertRaisesRegex(ValueError, "PROFILE_PROTECTED_CHANGE"):
                self.snap()

    def test_clear_aggregates_different_ids_by_field(self):
        cars = [dict(copy.deepcopy(self.car), id=f"car-{i}") for i in range(161)]
        for i, car in enumerate(cars[:5]):
            claims = car["safetyProfile"]["claims"]
            claims[f"c-{i}"] = dict(claims["c-a"], target={"fieldKey": "hardware.airbags.knee"})
        old = self.snap(cars)
        for i in range(5):
            del cars[i]["safetyProfile"]["claims"][f"c-{i}"]
            rows = [r for r in guard.compare(old, self.snap(cars)) if r["code"] == "BULK_CLEAR"]
            self.assertEqual(bool(rows), i == 4)
        self.assertTrue(any(r["path"] == "safetyProfile.claims.hardware.airbags.knee" for r in rows))

    def test_public_text_spaced_slash_and_path_boundaries(self):
        allowed = [
            "Side chest / pelvis airbag",
            "Side head airbag Side chest / pelvis airbag Centre airbag",
            "Isofix / i-Size",
            "标配 / 选装",
            "标配/选装",
            "前排 / 后排",
            "2024 / 2025",
            "标配\u3000/\u3000选装",
            "Side\u00a0/\u00a0pelvis",
        ]
        for text in allowed:
            with self.subTest(allowed=text):
                guard._public_text(text)
                with patch.dict(self.p["sources"]["s-a"]["locator"], {"excerpt": text}):
                    self.snap()
        blocked = [
            "/",
            "/ a",
            "a /",
            "a / /",
            "/etc/passwd",
            "see /etc/passwd",
            " /Users/alice/report.pdf",
            "see /Users/alice/report.pdf",
            " /private/secret",
            "see /private/a",
            "//server/share",
            "see //server/share",
            "../secret",
            "see ../a",
            " ./local.json",
            "./local.json",
            "see ./local.json",
            "C:\\Users\\alice\\doc.pdf",
            "file:///C:/a",
        ]
        for text in blocked:
            with self.subTest(blocked=text):
                with self.assertRaises(ValueError):
                    guard._public_text(text)
                with patch.dict(self.p["sources"]["s-a"]["locator"], {"excerpt": text}), \
                        self.assertRaisesRegex(ValueError, "PROFILE_PROTECTED_CHANGE"):
                    self.snap()

    def test_decoupled_curtain_standard_and_type_guarded(self):
        base = copy.deepcopy(self.car)
        del base["safetyProfile"]
        base["hardware"]["airbags"]["curtainStandard"] = True
        for shape in (None, "full", "short", "unknown"):
            car = copy.deepcopy(base)
            if shape is None:
                car["hardware"]["airbags"].pop("curtainType", None)
            else:
                car["hardware"]["airbags"]["curtainType"] = shape
            snap = self.snap([car])
            self.assertIn("test-car", snap["cars"])

        # safetyProfile with decoupled standard + short claims is structurally valid and still protected
        self.car["hardware"]["airbags"]["curtainStandard"] = True
        self.car["hardware"]["airbags"]["curtainType"] = "short"
        self.p["claims"]["c-a"]["target"]["fieldKey"] = "hardware.airbags.curtainStandard"
        self.p["claims"]["c-a"]["result"] = {"kind": "availability", "value": "standard"}
        self.p["claims"]["c-b"] = {
            "target": {"fieldKey": "hardware.airbags.curtainType"},
            "appliesTo": {"versionId": "v-1", "scope": {"kind": "all"}},
            "sourceIds": ["s-a"],
            "review": {"status": "pending"},
            "result": {"kind": "shape", "value": "short"},
        }
        old = self.snap([base])
        self.protected(old)


class NumericEquivalenceTests(unittest.TestCase):
    @staticmethod
    def _synthetic_float_catalog() -> dict:
        """Self-contained minimal valid catalog with explicit baseline floats (decoupled from src/data/cars.json)."""
        return {
            "version": "2.0.0",
            "updatedAt": "2026-12-08",
            "disclaimer": "Synthetic numeric equivalence fixture.",
            "cars": [
                {
                    "id": "synth-float-suv-2026",
                    "brand": "合成品牌",
                    "model": "浮点基线车",
                    "code": "SYN-FLT-26",
                    "imageUrl": None,
                    "energyType": "hybrid",
                    "bodyType": "suv",
                    "dataSourceType": "community-untested",
                    "verificationStatus": "unverified",
                    "price": {
                        "msrpMin": 15.58,
                        "msrpMax": 18.58,
                        "referenceOtdMin": 15.9,
                        "referenceOtdMax": 19.0,
                        "note": "原始价格说明",
                    },
                    "safetyTags": [],
                    "keywords": ["浮点测试"],
                    "crashTests": [],
                    "hardware": {
                        "airbags": {
                            "baseCount": 6,
                            "testedCount": 6,
                            "curtainStandard": True,
                            "curtainType": "full",
                            "knee": False,
                            "center": False,
                            "rearSide": False,
                        },
                        "seatbelts": {
                            "front": {"type": "火药预紧限力", "dlt": "unknown"},
                            "rear": {"type": "火药预紧限力", "dlt": "unknown"},
                        },
                        "bodyStructure": {
                            "highStrengthSteelRatio": 75.0,
                            "hotFormedSteelRatio": 16.0,
                            "frontBumperMaterial": "铝合金前防撞梁",
                        },
                        "activeSafety": {
                            "aebStandard": True,
                            "l2Standard": True,
                            "blindSpotWarning": True,
                        },
                        "batterySafety": {
                            "chemistry": "磷酸铁锂",
                            "packProtection": "高强钢护板",
                        },
                    },
                    "groupAdvice": {
                        "oneLiner": "合成测试样本",
                        "consensusLevel": "pending-review",
                        "recommendedTrim": "标准版",
                        "highlights": [],
                        "pitfalls": [],
                    },
                    "referenceLinks": [],
                }
            ],
        }

    @staticmethod
    def _snap(catalog: dict) -> dict:
        raw = (json.dumps(catalog, ensure_ascii=False, indent=2) + "\n").encode("utf-8")
        return guard.snapshot({guard.CATALOG: raw}, None)

    def test_version_binding_preserves_json_types(self):
        catalog = self._synthetic_float_catalog()
        car = catalog["cars"][0]
        versions = {"catalog": {"mappings": [{"carId": car["id"]}]}}
        before = dict(self._snap(catalog), versions=versions)
        after = copy.deepcopy(before)
        # New snapshots reject both non-string codes. Also keep the independent
        # binding check for historical records already loaded by older parsers.
        for value, snapshot in ((1, before), (True, after)):
            with self.subTest(value=value), patch.dict(car, code=value), self.assertRaisesRegex(ValueError, "code"):
                self._snap(catalog)
            snapshot["cars"][car["id"]]["record"]["code"] = value
        self.assertIn("VERSION_BINDING_CHANGED", {c["code"] for c in guard.compare(before, after) if c["block"]})

    def test_finite_float_int_equivalence_produces_zero_diff(self):
        base_catalog = self._synthetic_float_catalog()
        old = self._snap(base_catalog)
        target = base_catalog["cars"][0]
        cid = target["id"]
        self.assertIs(type(target["price"]["referenceOtdMax"]), float)
        self.assertIs(type(target["hardware"]["bodyStructure"]["highStrengthSteelRatio"]), float)
        self.assertIs(type(target["hardware"]["bodyStructure"]["hotFormedSteelRatio"]), float)

        # Case 1: Only float -> mathematically equal int (simulating browser JSON roundtrip).
        only_repr = copy.deepcopy(base_catalog)
        car1 = only_repr["cars"][0]
        car1["price"]["referenceOtdMax"] = 19
        car1["hardware"]["bodyStructure"]["highStrengthSteelRatio"] = 75
        car1["hardware"]["bodyStructure"]["hotFormedSteelRatio"] = 16
        self.assertEqual(list(guard.fields(target, car1)), [])
        self.assertEqual(list(guard._walk_struct_diff(target, car1)), [])
        self.assertTrue(guard._json_values_equal(-0.0, 0))
        self.assertTrue(guard._json_values_equal(0.0, 0))

        snap1 = self._snap(only_repr)
        changes1 = guard.compare(old, snap1)
        self.assertFalse(any(c["block"] for c in changes1), changes1)
        self.assertEqual([c for c in changes1 if c["code"] != "FORMATTING"], [])
        self.assertEqual(guard.structural_business_diffs(old, snap1, {}, {}), [])

        # Case 2: Float -> equal int PLUS a real low-risk edit on price.note -> only price.note diff, zero SAFETY!
        with_edit = copy.deepcopy(only_repr)
        with_edit["cars"][0]["price"]["note"] = "补充终端优惠说明"
        snap2 = self._snap(with_edit)
        changes2 = guard.compare(old, snap2)
        self.assertEqual(
            [(c["code"], c["target"], c["path"]) for c in changes2],
            [("FIELD", cid, "price.note")],
        )
        struct2 = guard.structural_business_diffs(old, snap2, {}, {})
        self.assertEqual(
            [(d["kind"], d["target"], d["path"]) for d in struct2],
            [("car_field", cid, ["price", "note"])],
        )

    def test_strict_type_and_value_distinctions_preserved(self):
        pairs = [
            (0, False),
            (0.0, False),
            (1, True),
            (1.0, True),
            (75, "75"),
            (75.0, "75"),
            (75, None),
            (75.0, None),
            (75, 75.5),
            (75.0, 75.5),
            (75, 76),
            (75.0, 76),
            (float("nan"), float("nan")),
            (float("inf"), float("inf")),
            (float("-inf"), float("-inf")),
            (10 ** 400, 10 ** 400),
            (0, -(10 ** 400)),
            (2**53 + 1, float(2**53 + 1)),
        ]
        for before, after in pairs:
            with self.subTest(before=before, after=after):
                self.assertFalse(guard._json_values_equal(before, after))
                self.assertEqual(len(list(guard.fields({"v": before}, {"v": after}))), 1)
                self.assertEqual(len(list(guard._walk_struct_diff({"v": before}, {"v": after}))), 1)

        # Non-finite JSON tokens remain strictly rejected by loads_strict.
        for bad_json in ('{"x": NaN}', '{"x": Infinity}', '{"x": -Infinity}', '{"x": 1e999}',
                         '{"x": -1e999}', json.dumps({"x": 10 ** 400})):
            with self.subTest(bad_json=bad_json), self.assertRaises(ValueError):
                guard.loads_strict(bad_json)

        # Real numeric changes (75.0 -> 75.5 / 76 / None, 19.0 -> 19.5) still emit expected diffs on synthetic fixture.
        base_catalog = self._synthetic_float_catalog()
        old = self._snap(base_catalog)
        cid = base_catalog["cars"][0]["id"]
        for new_val in (75.5, 76, None):
            with self.subTest(new_val=new_val):
                mod = copy.deepcopy(base_catalog)
                mod["cars"][0]["hardware"]["bodyStructure"]["highStrengthSteelRatio"] = new_val
                changes = guard.compare(old, self._snap(mod))
                self.assertIn(
                    ("SAFETY", cid, "hardware.bodyStructure.highStrengthSteelRatio"),
                    [(c["code"], c["target"], c["path"]) for c in changes],
                )
        mod_price = copy.deepcopy(base_catalog)
        mod_price["cars"][0]["price"]["referenceOtdMax"] = 19.5
        self.assertIn(
            ("FIELD", cid, "price.referenceOtdMax"),
            [(c["code"], c["target"], c["path"]) for c in guard.compare(old, self._snap(mod_price))],
        )


class SyntheticApprovalSigner:
    def _make_key_and_signer(self, root: Path, principal: str):
        key_path = root / f"{principal}_ed25519"
        subprocess.run(
            [guard.find_ssh_keygen(), "-q", "-t", "ed25519", "-N", "", "-C", "", "-f", str(key_path)],
            check=True, stdin=subprocess.DEVNULL, capture_output=True,
            timeout=30, env=guard._minimal_subprocess_env(),
        )
        pub_parts = (key_path.with_suffix(".pub")).read_text(encoding="utf-8").strip().split()
        signer_line = (
            f'{principal} namespaces="{self.base_policy["signatureNamespace"]}" '
            f"{pub_parts[0]} {pub_parts[1]}\n"
        ).encode("utf-8")
        return key_path, signer_line

    def _sign(self, key_path: Path, payload_bytes: bytes, root: Path, name: str = "payload.json") -> bytes:
        pfile = root / name
        pfile.write_bytes(payload_bytes)
        sig_file = Path(str(pfile) + ".sig")
        if sig_file.exists():
            sig_file.unlink()
        subprocess.run(
            [guard.find_ssh_keygen(), "-Y", "sign", "-f", str(key_path),
             "-n", self.base_policy["signatureNamespace"], str(pfile)],
            check=True, stdin=subprocess.DEVNULL, capture_output=True,
            timeout=30, env=guard._minimal_subprocess_env(),
        )
        sig_bytes = sig_file.read_bytes()
        return guard.create_approval_bundle(payload_bytes, sig_bytes)


class CiasiAssistNoteApprovalTests(SyntheticApprovalSigner, unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        repo_root = Path(__file__).resolve().parents[2]
        catalog = json.loads((repo_root / guard.CATALOG).read_bytes().decode("utf-8"))
        # Pin fixture baselines in memory so tests stay independent of future pure-data updates.
        l6 = next(c for c in catalog["cars"] if c["id"] == "li-auto-l6-2024")
        next(r for r in l6["crashTests"] if r["agency"] == "C-IASI")["details"]["additionalNotes"] = (
            "官方实测细项：AEB车对车 41/44分，辅助安全得分率 89.01%。"
        )
        civic = next(c for c in catalog["cars"] if c["id"] == "honda-civic-2023")
        next(r for r in civic["crashTests"] if r["agency"] == "C-IASI")["details"]["additionalNotes"] = (
            "官方实测细项：辅助安全得分率 86%。"
        )
        cls.base_catalog = catalog
        cls.base_files = {guard.CATALOG: guard.encoded(catalog)}
        cls.base_policy = ordinary_fixture_policy()

    def _policy_with_ciasi_scope(self, *, max_cars=1, approver="maintainer-k1"):
        policy = copy.deepcopy(self.base_policy)
        policy["scopes"][guard.CIASI_ASSIST_NOTE] = {
            "description": "Targeted C-IASI assist-safety percentage note correction only.",
            "maxAffectedCars": max_cars,
            "allowedBlockCodes": ["REPORT_CHANGED"],
            "allowedInfoCodes": ["CATALOG"],
            "allowedCatalogMetadata": ["updatedAt"],
            "allowedCarFieldPaths": [["crashTests"]],
            "allowCarAdditions": False,
            "allowCarRemovals": False,
            "allowCarReorder": False,
            "allowImageChanges": False,
        }
        if approver:
            policy["approvers"] = {approver: [guard.CIASI_ASSIST_NOTE]}
        return policy

    def test_policy_validation_and_backwards_compatibility(self):
        # Disk policy must be valid both before and after PR-2 registration.
        parsed_disk = guard.parse_approval_policy(Path(guard.APPROVAL_POLICY_PATH).read_bytes())
        self.assertTrue(guard.REQUIRED_SCOPES <= set(parsed_disk["scopes"]) <= guard.ACTIVE_SCOPES)

        # Synthetic 2-scope policy remains backwards-compatible.
        old_policy = copy.deepcopy(self.base_policy)
        # The original pair is fixed, independent of later one-off registrations.
        old_policy["scopes"] = {name: old_policy["scopes"][name]
                                for name in (guard.CORRECTION, guard.MIGRATION)}
        old_policy["approvers"] = {}
        parsed_old = guard.parse_approval_policy(guard.encoded(old_policy))
        self.assertEqual(set(parsed_old["scopes"]), guard.REQUIRED_SCOPES)

        # 3-scope policy with ciasi-assist-note-correction (max 1..8) is valid.
        parsed_new = guard.parse_approval_policy(guard.encoded(self._policy_with_ciasi_scope(max_cars=8)))
        self.assertIn(guard.CIASI_ASSIST_NOTE, parsed_new["scopes"])

        # Reject > 8 cars, bool/0/None limit, version metadata, extra block/info codes, or REPORT_CHANGED in other scopes.
        bad_policies = []
        bad_policies.append(("over_max_cars", self._policy_with_ciasi_scope(max_cars=9)))
        bad_policies.append(("zero_max_cars", self._policy_with_ciasi_scope(max_cars=0)))
        bad_policies.append(("bool_max_cars", self._policy_with_ciasi_scope(max_cars=True)))
        bad_policies.append(("none_max_cars", self._policy_with_ciasi_scope(max_cars=None)))
        p_ver = self._policy_with_ciasi_scope()
        p_ver["scopes"][guard.CIASI_ASSIST_NOTE]["allowedCatalogMetadata"] = ["version"]
        bad_policies.append(("version_meta", p_ver))
        p_extra_block = self._policy_with_ciasi_scope()
        p_extra_block["scopes"][guard.CIASI_ASSIST_NOTE]["allowedBlockCodes"] = ["REPORT_CHANGED", "VERIFIED_FIELD"]
        bad_policies.append(("extra_block", p_extra_block))
        p_safety_info = self._policy_with_ciasi_scope()
        p_safety_info["scopes"][guard.CIASI_ASSIST_NOTE]["allowedInfoCodes"] = ["CATALOG", "SAFETY"]
        bad_policies.append(("safety_info", p_safety_info))
        p_leak_corr = self._policy_with_ciasi_scope()
        p_leak_corr["scopes"][guard.CORRECTION]["allowedBlockCodes"].append("REPORT_CHANGED")
        bad_policies.append(("leak_to_correction", p_leak_corr))
        p_leak_mig = self._policy_with_ciasi_scope()
        p_leak_mig["scopes"][guard.MIGRATION]["allowedBlockCodes"].append("REPORT_CHANGED")
        bad_policies.append(("leak_to_migration", p_leak_mig))
        p_no_never = self._policy_with_ciasi_scope()
        p_no_never["neverApprovableBlockCodes"].remove("REPORT_CHANGED")
        bad_policies.append(("drop_from_never", p_no_never))

        for label, bad in bad_policies:
            with self.subTest(label=label), self.assertRaisesRegex(guard.ApprovalError, "APPROVAL_POLICY_INVALID"):
                guard.parse_approval_policy(guard.encoded(bad))

    def _d19_policy(self):
        policy = copy.deepcopy(self.base_policy)
        policy["scopes"][guard.D19_TRIM] = dict(
            description="D19 #1016 fixture", maxAffectedCars=1, allowedBlockCodes=["REPORT_CHANGED"],
            allowedInfoCodes=[], allowedCatalogMetadata=[], allowedCarFieldPaths=[["crashTests"]],
            allowCarAdditions=False, allowCarRemovals=False, allowCarReorder=False, allowImageChanges=False)
        policy["approvers"] = {"test-d19": [guard.D19_TRIM]}
        return policy

    def test_d19_policy_is_optional_and_cannot_expand(self):
        policy = self._d19_policy()
        guard.parse_approval_policy(guard.encoded(policy))
        for field, value in (("maxAffectedCars", True), ("maxAffectedCars", 2), ("maxAffectedCars", None),
                             ("allowedBlockCodes", ["REPORT_CHANGED", "VERIFIED_FIELD"]),
                             ("allowedInfoCodes", ["CATALOG"]), ("allowedCatalogMetadata", ["updatedAt"]),
                             ("allowedCarFieldPaths", [["crashTests", "testedTrim"]]), ("allowImageChanges", True)):
            altered = copy.deepcopy(policy)
            altered["scopes"][guard.D19_TRIM][field] = value
            with self.subTest(field=field, value=value), self.assertRaises(guard.ApprovalError):
                guard.parse_approval_policy(guard.encoded(altered))
        del policy["scopes"][guard.D19_TRIM]
        policy["approvers"] = {}
        guard.parse_approval_policy(guard.encoded(policy))

    def _d19_snapshots(self):
        # Pin the original Git blob independently of later catalog revisions.
        original = guard.git("show", "553e70148d1ddd4bab4bfa22b9d728c4adb50b6a:" + guard.CATALOG)
        self.assertEqual(original.count(b"FFZ6530BEVWD19A"), 1)
        fixed = original.replace(b"FFZ6530BEVWD19A", b"FZ6530BEVWD19A")
        return (guard.snapshot({guard.CATALOG: original}, "1" * 40),
                guard.snapshot({guard.CATALOG: fixed}, "2" * 40))

    def test_d19_signed_roundtrip_and_scope_isolation(self):
        old, new = self._d19_snapshots()
        modes = {guard.CATALOG: "100644"}
        policy = self._d19_policy()
        pb = guard.encoded(policy)
        changes = guard.compare(old, new)
        self.assertEqual([c["path"] for c in changes], ["crashTests[C-IASI:1016].testedTrim"])
        with tempfile.TemporaryDirectory(prefix="d19-scope-") as tmp:
            root = Path(tmp)
            key, kb = self._make_key_and_signer(root, "test-d19")
            def prepare(base, candidate, scope=guard.D19_TRIM, policy_bytes=pb):
                return guard.build_approval_payload(
                    base, candidate, modes, modes, policy_bytes, approver_id="test-d19",
                    scope_name=scope, reason="D19 fixture", ttl_hours=1,
                    evidence_refs=[dict(type="official-source", ref="https://www.ciasi.org.cn/products/show-1016.html",
                                        summary="model correction fixture")])[0]
            payload = prepare(old, new)
            bundle = self._sign(key, guard.encoded(payload), root)
            def verify(candidate, raw):
                return guard.verify_approval(old, candidate, modes, modes, changes, policy_bytes=pb,
                                             pubkeys_bytes=kb, bundle_raw=raw)
            self.assertTrue(verify(new, bundle)["verified"])
            with self.assertRaises(guard.ApprovalError):
                verify(new, None)
            with self.assertRaises(guard.ApprovalError):
                prepare(new, old)
            with self.assertRaises(guard.ApprovalError):
                verify(dict(new, rawSha256="0" * 64), bundle)
            for other in guard.ACTIVE_SCOPES - {guard.D19_TRIM}:
                policy["approvers"]["test-d19"] = [other]
                other_policy = guard.encoded(policy)
                with self.subTest(scope=other), self.assertRaises(guard.ApprovalError):
                    prepare(old, new, other, other_policy)
                with self.assertRaises(guard.ApprovalError):
                    prepare(old, new, guard.D19_TRIM, other_policy)

    def test_d19_rejects_mixed_and_forged_diffs(self):
        policy = self._d19_policy()
        old, new = self._d19_snapshots()
        changes = guard.compare(old, new)
        diffs = guard.structural_business_diffs(old, new, {}, {})
        cars = [guard.D19_CAR]
        def check(rows=changes, structural=diffs, affected=cars, hashes=guard.D19_CATALOG_HASHES):
            guard.check_scope_authorization(policy, guard.D19_TRIM, rows, structural, affected,
                                            catalog_hashes=hashes)
        check()
        for altered in (dict(rows=[]), dict(rows=changes * 2), dict(structural=[]),
                        dict(structural=diffs * 2), dict(affected=cars + ["leapmotor-c16-2024"]),
                        dict(hashes=None), dict(hashes=("0" * 64, new["rawSha256"]))):
            with self.assertRaises(guard.ApprovalError):
                check(**altered)
        for field, value in (("path", "crashTests[C-IASI:906].testedTrim"), ("target", "leapmotor-c16-2024"),
                             ("block", 1), ("before", guard.D19_AFTER), ("after", guard.D19_AFTER + " ")):
            with self.subTest(field=field), self.assertRaises(guard.ApprovalError):
                check(rows=[{**changes[0], field: value}])
        for mutate in (lambda r: r.reverse(), lambda r: r.pop(), lambda r: r[1].update(testYear=2027),
                       lambda r: r[0].update(testedTrim=guard.D19_AFTER.replace("620", "720")),
                       lambda r: r[0].update(trimWarning="changed"), lambda r: r[0].update(reportUrl="changed"),
                       lambda r: r[0]["details"].update(additionalNotes="changed")):
            edited = copy.deepcopy(diffs)
            mutate(edited[0]["after"])
            with self.assertRaises(guard.ApprovalError):
                check(structural=edited)

    def test_ciasi_assist_note_e2e_l6_and_verified_car(self):
        with tempfile.TemporaryDirectory(prefix="ciasi-note-ok-") as tmp:
            root = Path(tmp)
            key_path, kb = self._make_key_and_signer(root, "maintainer-k1")
            policy = self._policy_with_ciasi_scope(max_cars=2)
            pb = guard.encoded(policy)
            old = guard.snapshot(self.base_files, "1" * 40)
            modes = {guard.CATALOG: "100644"}

            # 1) Unverified ideal L6 #974: 89.01% -> 95.9%
            mod = copy.deepcopy(self.base_catalog)
            l6 = next(c for c in mod["cars"] if c["id"] == "li-auto-l6-2024")
            l6_ciasi = next(r for r in l6["crashTests"] if r["agency"] == "C-IASI")
            self.assertIn("89.01%", l6_ciasi["details"]["additionalNotes"])
            l6_ciasi["details"]["additionalNotes"] = l6_ciasi["details"]["additionalNotes"].replace("89.01%", "95.9%")

            new = guard.snapshot({guard.CATALOG: guard.encoded(mod)}, "2" * 40)
            changes = guard.compare(old, new)
            self.assertEqual([c["code"] for c in changes if c["block"]], ["REPORT_CHANGED"])

            payload, _ = guard.build_approval_payload(
                old, new, modes, modes, pb, approver_id="maintainer-k1",
                scope_name=guard.CIASI_ASSIST_NOTE, reason="L6 #974 official C-IASI assist rate 95.9%",
                evidence_refs=[{"type": "official-source", "ref": "https://www.ciasi.org.cn/products/show-974.html",
                                "summary": "79.62/83 = 95.9%"}],
                ttl_hours=24,
            )
            bundle = self._sign(key_path, guard.encoded(payload), root)
            res = guard.verify_approval(old, new, modes, modes, changes, policy_bytes=pb, pubkeys_bytes=kb, bundle_raw=bundle)
            self.assertTrue(res["verified"])
            self.assertEqual(res["scope"], guard.CIASI_ASSIST_NOTE)

            # 2) Also works for a community-verified car (civic #743) without changing verificationStatus.
            mod_v = copy.deepcopy(self.base_catalog)
            civic = next(c for c in mod_v["cars"] if c["id"] == "honda-civic-2023")
            self.assertEqual(civic["verificationStatus"], "community-verified")
            civic_ciasi = next(r for r in civic["crashTests"] if r["agency"] == "C-IASI")
            civic_ciasi["details"]["additionalNotes"] = civic_ciasi["details"]["additionalNotes"].replace("86%", "95.6%")
            new_v = guard.snapshot({guard.CATALOG: guard.encoded(mod_v)}, "3" * 40)
            changes_v = guard.compare(old, new_v)
            self.assertEqual([c["code"] for c in changes_v if c["block"]], ["REPORT_CHANGED"])
            payload_v, _ = guard.build_approval_payload(
                old, new_v, modes, modes, pb, approver_id="maintainer-k1",
                scope_name=guard.CIASI_ASSIST_NOTE, reason="Civic #743 official C-IASI assist rate 95.6%",
                evidence_refs=[{"type": "official-source", "ref": "https://www.ciasi.org.cn/products/show-743.html",
                                "summary": "108.93/114 = 95.6%"}],
                ttl_hours=24,
            )
            bundle_v = self._sign(key_path, guard.encoded(payload_v), root)
            res_v = guard.verify_approval(old, new_v, modes, modes, changes_v, policy_bytes=pb, pubkeys_bytes=kb, bundle_raw=bundle_v)
            self.assertTrue(res_v["verified"])

    def test_ciasi_assist_note_rejects_out_of_scope_mutations(self):
        policy = guard.parse_approval_policy(guard.encoded(self._policy_with_ciasi_scope(max_cars=1)))
        old = guard.snapshot(self.base_files, "1" * 40)
        modes = {guard.CATALOG: "100644"}

        def run_check(mutator, expected_err="APPROVAL_DISALLOWED_CHANGE"):
            mod = copy.deepcopy(self.base_catalog)
            mutator(mod)
            new = guard.snapshot({guard.CATALOG: guard.encoded(mod)}, "2" * 40)
            all_changes = guard.canonical_changes(guard.compare(old, new))
            struct_diffs = guard.structural_business_diffs(old, new, modes, modes)
            affected = guard.collect_affected_cars(old, new, all_changes, struct_diffs)
            with self.assertRaisesRegex(guard.ApprovalError, expected_err):
                guard.check_scope_authorization(policy, guard.CIASI_ASSIST_NOTE, all_changes, struct_diffs, affected)

        def get_l6_ciasi(mod):
            l6 = next(c for c in mod["cars"] if c["id"] == "li-auto-l6-2024")
            return l6, next(r for r in l6["crashTests"] if r["agency"] == "C-IASI")

        # Mutate summary grade alongside note
        def mut_grade(mod):
            _, r = get_l6_ciasi(mod)
            r["details"]["additionalNotes"] = r["details"]["additionalNotes"].replace("89.01%", "95.9%")
            r["summary"]["safetyAssist"] = "A"
        run_check(mut_grade)

        # Mutate extra text outside the single percentage
        def mut_extra_text(mod):
            _, r = get_l6_ciasi(mod)
            r["details"]["additionalNotes"] = r["details"]["additionalNotes"].replace("89.01%", "95.9%") + "（补充）"
        run_check(mut_extra_text)

        # Out-of-range, non-ASCII Unicode digits, leading zeros, >2 decimals, or separator changes
        for bad_pct in ("100.01%", "105.0%", "089.01%", "00%", "95.901%", "9５.９%", "9\u0665.9%"):
            with self.subTest(bad_pct=bad_pct):
                def mut_bad_pct(mod, rep=bad_pct):
                    _, r = get_l6_ciasi(mod)
                    r["details"]["additionalNotes"] = r["details"]["additionalNotes"].replace("89.01%", rep)
                run_check(mut_bad_pct)

        def mut_separator(mod):
            _, r = get_l6_ciasi(mod)
            r["details"]["additionalNotes"] = r["details"]["additionalNotes"].replace("辅助安全得分率 89.01%", "辅助安全得分率：95.9%")
        run_check(mut_separator)

        # Cross-scope isolation: CORRECTION and MIGRATION must still reject L6 #974 REPORT_CHANGED.
        mod_l6 = copy.deepcopy(self.base_catalog)
        _, r_l6 = get_l6_ciasi(mod_l6)
        r_l6["details"]["additionalNotes"] = r_l6["details"]["additionalNotes"].replace("89.01%", "95.9%")
        new_l6 = guard.snapshot({guard.CATALOG: guard.encoded(mod_l6)}, "2" * 40)
        changes_l6 = guard.canonical_changes(guard.compare(old, new_l6))
        sdiffs_l6 = guard.structural_business_diffs(old, new_l6, modes, modes)
        aff_l6 = guard.collect_affected_cars(old, new_l6, changes_l6, sdiffs_l6)
        for other_scope in (guard.CORRECTION, guard.MIGRATION):
            with self.subTest(other_scope=other_scope), self.assertRaisesRegex(guard.ApprovalError, "APPROVAL_DISALLOWED_CHANGE"):
                guard.check_scope_authorization(policy, other_scope, changes_l6, sdiffs_l6, aff_l6)

        # ASCII-only regex check against trailing newline and non-ASCII report IDs.
        self.assertFalse(bool(guard.CIASI_ASSIST_NOTE_PATH_RE.fullmatch("crashTests[C-IASI:９７４].details.additionalNotes")))
        self.assertFalse(bool(guard.CIASI_ASSIST_NOTE_PATH_RE.fullmatch("crashTests[C-IASI:974].details.additionalNotes\n")))
        self.assertIsNone(guard._parse_ciasi_percent("95.9\n"))
        self.assertEqual(guard._parse_ciasi_percent("0"), 0.0)
        self.assertEqual(guard._parse_ciasi_percent("100.00"), 100.0)

        # Cosmetic no-op numeric value (89.01% -> 89.01% vs 89% -> 89.0%)
        def mut_noop_zero(mod):
            civic = next(c for c in mod["cars"] if c["id"] == "honda-civic-2023")
            r = next(x for x in civic["crashTests"] if x["agency"] == "C-IASI")
            r["details"]["additionalNotes"] = r["details"]["additionalNotes"].replace("86%", "86.0%")
        run_check(mut_noop_zero)

        # Piggyback another field on same car
        def mut_piggyback(mod):
            l6, r = get_l6_ciasi(mod)
            r["details"]["additionalNotes"] = r["details"]["additionalNotes"].replace("89.01%", "95.9%")
            l6["price"]["note"] = "tampered"
        run_check(mut_piggyback)

        # Mutate a non-C-IASI report (C-NCAP)
        def mut_cncap(mod):
            l6 = next(c for c in mod["cars"] if c["id"] == "li-auto-l6-2024")
            cncap = next(r for r in l6["crashTests"] if r["agency"] == "C-NCAP")
            cncap["details"]["additionalNotes"] = "辅助安全得分率 95.9%"
        run_check(mut_cncap)

        # Exceed maxAffectedCars (2 cars when limit is 1)
        def mut_two_cars(mod):
            _, r1 = get_l6_ciasi(mod)
            r1["details"]["additionalNotes"] = r1["details"]["additionalNotes"].replace("89.01%", "95.9%")
            civic = next(c for c in mod["cars"] if c["id"] == "honda-civic-2023")
            r2 = next(x for x in civic["crashTests"] if x["agency"] == "C-IASI")
            r2["details"]["additionalNotes"] = r2["details"]["additionalNotes"].replace("86%", "95.6%")
        run_check(mut_two_cars, expected_err="APPROVAL_SCOPE_LIMIT_EXCEEDED")


class FixedConfigurationApprovalTests(SyntheticApprovalSigner, unittest.TestCase):
    """Only synthetic car records, test digests and a disposable test signer."""

    def setUp(self):
        self.scope = guard.CONFIG_20261219
        self.base_policy = ordinary_fixture_policy()
        self.base_policy["scopes"][self.scope] = dict(
            description="Synthetic configuration fixture", maxAffectedCars=3,
            allowedBlockCodes=["VERIFIED_FIELD"], allowedInfoCodes=[], allowedCatalogMetadata=[],
            allowedCarFieldPaths=[list(k) for k in sorted(guard.SCOPE_FIELDS[self.scope])],
            allowCarAdditions=False, allowCarRemovals=False, allowCarReorder=False, allowImageChanges=False)
        self.base_policy["approvers"] = {"fixture-config": [self.scope]}
        self.refs = [dict(type="official-source", ref=f"https://example.invalid/{i}", summary="fixture")
                     for i in range(10)]

    def test_optional_rule_cannot_expand_or_shrink(self):
        policy = self.base_policy
        guard.parse_approval_policy(guard.encoded(policy))
        definition = policy["scopes"][self.scope]
        paths = definition["allowedCarFieldPaths"]
        self.assertEqual(len(paths), 8)
        for field, value in (("maxAffectedCars", True), ("maxAffectedCars", 4), ("maxAffectedCars", 2),
                             ("allowedBlockCodes", ["VERIFIED_FIELD", "SAFETY_FIELD_REMOVED"]),
                             ("allowedBlockCodes", ["REPORT_CHANGED"]), ("allowedInfoCodes", ["SAFETY"]),
                             ("allowedCatalogMetadata", ["updatedAt"]), ("allowImageChanges", True),
                             ("allowedCarFieldPaths", paths[:-1]), ("allowedCarFieldPaths", paths + [["price"]]),
                             ("allowedCarFieldPaths", paths + [["groupAdvice", "highlights"]])):
            edited = copy.deepcopy(policy)
            edited["scopes"][self.scope][field] = value
            with self.subTest(field=field, value=value), self.assertRaises(guard.ApprovalError):
                guard.parse_approval_policy(guard.encoded(edited))
        del policy["scopes"][self.scope]
        with self.assertRaises(guard.ApprovalError):
            guard.parse_approval_policy(guard.encoded(policy))
        policy["approvers"] = {}
        guard.parse_approval_policy(guard.encoded(policy))

    def _sample(self):
        belt = dict(type="unknown", dlt="unknown")
        fixture = dict(
            brand="合成品牌", model="合成配置", code="SYN-CONFIG",
            verificationStatus="community-verified", price={}, imageUrl=None, crashTests=[], referenceLinks=[],
            keywords=[], safetyTags=[], groupAdvice=dict(highlights=[], pitfalls=["old"], oneLiner="old",
                                                         recommendedTrim="old"),
            hardware=dict(airbags=dict(baseCount=4, testedCount=6, curtainStandard=False, knee=False,
                                       center=False, rearSide=False, note="old"),
                          activeSafety=dict(aebStandard=False, l2Standard=False),
                          seatbelts=dict(front=belt, rear=belt), batterySafety=None,
                          bodyStructure=dict(highStrengthSteelRatio=None, hotFormedSteelRatio=None)))
        # Stay under the separate bulk-change threshold.
        cars = [dict(copy.deepcopy(fixture), id=f"fixture-{i:02}") for i in range(65)]
        old = guard.snapshot({guard.CATALOG: guard.encoded({"cars": cars})}, "1" * 40)
        for car in cars[:3]:
            car["hardware"]["airbags"]["curtainType"] = "unknown"
            car["groupAdvice"]["recommendedTrim"] = "new"
        for car in cars[:2]:
            car["groupAdvice"].update(oneLiner="new", pitfalls=["new"])
        cars[0]["hardware"]["airbags"].update(baseCount=6, curtainStandard=True, note="new")
        cars[1]["hardware"]["activeSafety"]["aebStandard"] = True
        new = guard.snapshot({guard.CATALOG: guard.encoded({"cars": cars})}, "2" * 40)
        modes = {guard.CATALOG: "100644"}
        rows = guard.canonical_changes(guard.compare(old, new))
        diffs = guard.structural_business_diffs(old, new, modes, modes)
        self.assertEqual(len(rows), 14)
        self.assertEqual(len(diffs), 14)
        pins = {
            "catalogs": (old["rawSha256"], new["rawSha256"]),
            "changes": guard.digest(guard.encoded(rows)),
            "structure": guard.digest(guard.encoded(diffs)),
            "images": guard.digest(guard.encoded([])),
            "evidence": guard.digest(guard.encoded(self.refs)),
        }
        return old, new, modes, rows, diffs, pins

    def test_no_subset_extra_fields_reassigned_cars_or_alternate_inputs(self):
        old, new, _, rows, diffs, pins = self._sample()
        cars = guard.collect_affected_cars(old, new, rows, diffs)
        args = dict(all_changes=rows, struct_diffs=diffs, affected_cars=cars, catalog_hashes=pins["catalogs"],
                    image_manifest=[], evidence_refs=self.refs)

        def check(**changes):
            guard.check_scope_authorization(self.base_policy, self.scope, **{**args, **changes})

        # The fixture must never pass the actual production constraints.
        with self.assertRaises(guard.ApprovalError):
            check()
        with patch.object(guard, "CONFIG_20261219_PINS", pins):
            check()
            for change in (
                dict(all_changes=rows[1:]), dict(all_changes=rows + [rows[0]]),
                dict(all_changes=[dict(rows[0], after="other"), *rows[1:]]),
                dict(struct_diffs=[dict(diffs[0], target=cars[1]), *diffs[1:]]),
                dict(struct_diffs=[dict(diffs[0], after="other"), *diffs[1:]]),
                dict(struct_diffs=diffs[:-1]), dict(affected_cars=cars + ["other"]),
                dict(affected_cars=["other", *cars[1:]]), dict(catalog_hashes=None),
                dict(catalog_hashes=pins["catalogs"][::-1]), dict(image_manifest=None),
                dict(image_manifest=[["extra"]]), dict(evidence_refs=None),
                dict(evidence_refs=self.refs[:-1]), dict(evidence_refs=self.refs[::-1]),
            ):
                with self.subTest(invalid=list(change)), self.assertRaises(guard.ApprovalError):
                    check(**change)

    def test_prepare_and_verify_enforce_the_same_pins(self):
        old, new, modes, rows, _, pins = self._sample()
        policy = guard.encoded(self.base_policy)

        def prepare(refs):
            return guard.build_approval_payload(
                old, new, modes, modes, policy, approver_id="fixture-config", scope_name=self.scope,
                reason="Synthetic fixture", evidence_refs=refs, ttl_hours=1)[0]

        with tempfile.TemporaryDirectory(prefix="atlas-config-test-") as tmp:
            root = Path(tmp)
            key, signer = self._make_key_and_signer(root, "fixture-config")

            def verify(raw):
                return guard.verify_approval(old, new, modes, modes, rows, policy_bytes=policy,
                                             pubkeys_bytes=signer, bundle_raw=raw)

            with patch.object(guard, "CONFIG_20261219_PINS", pins):
                payload = prepare(self.refs)
                self.assertEqual(payload["blockingCodeCounts"], {"VERIFIED_FIELD": 14})
                bundle = self._sign(key, guard.encoded(payload), root)
                self.assertTrue(verify(bundle)["verified"])
                with self.assertRaises(guard.ApprovalError):
                    verify(None)
                with self.assertRaisesRegex(guard.ApprovalError, "APPROVAL_DISALLOWED_CHANGE"):
                    prepare(self.refs[::-1])
                # Even a correctly signed fixture must fail for substituted evidence.
                other = self._sign(key, guard.encoded(dict(payload, evidenceRefs=self.refs[::-1])), root)
                with self.assertRaisesRegex(guard.ApprovalError, "APPROVAL_DISALLOWED_CHANGE"):
                    verify(other)
            with self.assertRaisesRegex(guard.ApprovalError, "APPROVAL_DISALLOWED_CHANGE"):
                verify(bundle)


class CamryConfigurationApprovalTests(SyntheticApprovalSigner, unittest.TestCase):
    """Synthetic values and keys only. Neither historic grants nor the candidate grant are assumed."""

    def setUp(self):
        self.scope = guard.CAMRY_20261220
        self.principal = "fixture-camry"
        self.base_policy = ordinary_fixture_policy()
        self.paths = [["hardware", "airbags", "curtainType"], ["hardware", "airbags", "note"],
                      ["groupAdvice", "oneLiner"]]
        self.base_policy["scopes"][self.scope] = dict(
            description="Synthetic one-car scope", maxAffectedCars=1, allowedBlockCodes=["VERIFIED_FIELD"],
            allowedInfoCodes=[], allowedCatalogMetadata=[], allowedCarFieldPaths=self.paths,
            allowCarAdditions=False, allowCarRemovals=False, allowCarReorder=False, allowImageChanges=False)
        self.base_policy["approvers"] = {self.principal: [self.scope]}
        self.refs = [dict(type="official-source", ref=f"https://example.invalid/fixture/{n}", summary="fixture")
                     for n in range(4)]

    def test_exact_policy_and_separate_registration(self):
        guard.parse_approval_policy(guard.encoded(self.base_policy))
        for field, value in (
            ("maxAffectedCars", True), ("maxAffectedCars", 2), ("maxAffectedCars", None),
            ("allowedInfoCodes", ["SAFETY"]), ("allowedCatalogMetadata", ["updatedAt"]),
            ("allowedBlockCodes", ["VERIFIED_FIELD", "SAFETY_TYPE_CHANGED"]),
            ("allowedCarFieldPaths", self.paths[:-1]), ("allowedCarFieldPaths", self.paths * 2),
            ("allowedCarFieldPaths", self.paths + [["hardware", "airbags", "baseCount"]]),
            ("allowedCarFieldPaths", [*self.paths[1:], ["price", "msrpMin"]]),
            ("allowImageChanges", True), ("allowCarAdditions", True), ("allowCarReorder", True),
        ):
            policy = copy.deepcopy(self.base_policy)
            policy["scopes"][self.scope][field] = value
            with self.subTest(field=field, value=value), self.assertRaises(guard.ApprovalError):
                guard.parse_approval_policy(guard.encoded(policy))
        del self.base_policy["scopes"][self.scope]
        with self.assertRaises(guard.ApprovalError):
            guard.parse_approval_policy(guard.encoded(self.base_policy))
        self.base_policy["approvers"] = {}
        guard.parse_approval_policy(guard.encoded(self.base_policy))

    def _sample(self):
        belt = dict(type="unknown", dlt="unknown")
        sample = dict(
            brand="合成品牌", model="合成样车", code="SYN-ONE",
            verificationStatus="community-verified", price={}, imageUrl=None, crashTests=[], referenceLinks=[],
            keywords=[], safetyTags=[], groupAdvice=dict(highlights=[], pitfalls=[], oneLiner="old"),
            hardware=dict(airbags=dict(baseCount=6, testedCount=6, curtainStandard=True, knee=False,
                                       center=False, rearSide=False, note="old"),
                          activeSafety=dict(aebStandard=False, l2Standard=False),
                          seatbelts=dict(front=belt, rear=belt), batterySafety=None,
                          bodyStructure=dict(highStrengthSteelRatio=None, hotFormedSteelRatio=None)))
        cars = [dict(copy.deepcopy(sample), id=f"example-{i:02}") for i in range(24)]
        cars[0]["id"] = "toyota-camry-2024"
        old = guard.snapshot({guard.CATALOG: guard.encoded({"cars": cars})}, "1" * 40)
        cars[0]["hardware"]["airbags"].update(curtainType="full", note="fixture-note")
        cars[0]["groupAdvice"]["oneLiner"] = "fixture-advice"
        new = guard.snapshot({guard.CATALOG: guard.encoded({"cars": cars})}, "2" * 40)
        modes = {guard.CATALOG: "100644"}
        rows = guard.canonical_changes(guard.compare(old, new))
        diffs = guard.structural_business_diffs(old, new, modes, modes)
        pins = dict(catalogs=(old["rawSha256"], new["rawSha256"]), images=guard.digest(guard.encoded([])),
                    changes=guard.digest(guard.encoded(rows)), structure=guard.digest(guard.encoded(diffs)),
                    evidence=guard.digest(guard.encoded(self.refs)))
        return old, new, modes, rows, diffs, pins

    def test_review_rejects_other_car_scope_order_values_and_resources(self):
        old, new, _, rows, diffs, pins = self._sample()
        cars = guard.collect_affected_cars(old, new, rows, diffs)
        args = dict(all_changes=rows, struct_diffs=diffs, affected_cars=cars, catalog_hashes=pins["catalogs"],
                    image_manifest=[], evidence_refs=self.refs)

        def check(**updates):
            guard.check_scope_authorization(self.base_policy, self.scope, **{**args, **updates})

        with self.assertRaises(guard.ApprovalError):
            check()
        with patch.object(guard, "CAMRY_20261220_PINS", pins):
            check()
            for update in (
                dict(all_changes=rows[1:]), dict(all_changes=rows + [rows[0]]), dict(all_changes=rows[::-1]),
                dict(all_changes=[dict(rows[0], block=False), *rows[1:]]),
                dict(all_changes=[dict(rows[0], after="other"), *rows[1:]]),
                dict(struct_diffs=diffs[:-1]), dict(struct_diffs=[dict(diffs[0], target="other"), *diffs[1:]]),
                dict(struct_diffs=[dict(diffs[0], after="other"), *diffs[1:]]),
                dict(affected_cars=["other"]), dict(affected_cars=cars + ["other"]),
                dict(catalog_hashes=None), dict(catalog_hashes=pins["catalogs"][::-1]),
                dict(image_manifest=None), dict(image_manifest=[["extra"]]), dict(evidence_refs=None),
                dict(evidence_refs=self.refs[1:]), dict(evidence_refs=self.refs[::-1]),
                dict(evidence_refs=[dict(self.refs[0], summary="changed"), *self.refs[1:]]),
            ):
                with self.subTest(invalid=list(update)), self.assertRaises(guard.ApprovalError):
                    check(**update)

    def test_signing_and_verification_are_both_bound_to_the_single_transition(self):
        old, new, modes, rows, _, pins = self._sample()
        policy = guard.encoded(self.base_policy)

        def prepare(source=policy, refs=None):
            return guard.build_approval_payload(
                old, new, modes, modes, source, approver_id=self.principal, scope_name=self.scope,
                reason="Fixture only", evidence_refs=self.refs if refs is None else refs, ttl_hours=1)[0]

        with tempfile.TemporaryDirectory(prefix="atlas-one-car-") as tmp:
            root = Path(tmp)
            key, public = self._make_key_and_signer(root, self.principal)

            def verify(blob):
                return guard.verify_approval(old, new, modes, modes, rows, policy_bytes=policy,
                                             pubkeys_bytes=public, bundle_raw=blob)

            with patch.object(guard, "CAMRY_20261220_PINS", pins):
                unregistered = dict(self.base_policy, approvers={})
                with self.assertRaises(guard.ApprovalError):
                    prepare(guard.encoded(unregistered))
                with self.assertRaises(guard.ApprovalError):
                    prepare(refs=self.refs[::-1])
                payload = prepare()
                self.assertEqual(payload["blockingCodeCounts"], {"VERIFIED_FIELD": 3})
                blob = self._sign(key, guard.encoded(payload), root)
                self.assertTrue(verify(blob)["verified"])
                with self.assertRaises(guard.ApprovalError):
                    verify(None)
                replaced = self._sign(key, guard.encoded(dict(payload, evidenceRefs=self.refs[::-1])), root)
                with self.assertRaisesRegex(guard.ApprovalError, "APPROVAL_DISALLOWED_CHANGE"):
                    verify(replaced)
            with self.assertRaisesRegex(guard.ApprovalError, "APPROVAL_DISALLOWED_CHANGE"):
                verify(blob)


class Rav4PhotoApprovalTests(SyntheticApprovalSigner, unittest.TestCase):
    """Only synthetic galleries, a disposable registry and test-only content pins."""

    def setUp(self):
        self.scope = guard.RAV4_PHOTO
        self.principal = "fixture-gallery"
        self.base_policy = ordinary_fixture_policy()
        self.base_policy["scopes"][self.scope] = dict(
            description="Synthetic gallery append", maxAffectedCars=1,
            allowedBlockCodes=["VERIFIED_FIELD"], allowedInfoCodes=["IMAGE_ADDED"],
            allowedCatalogMetadata=[], allowedCarFieldPaths=[["evidenceImages"]],
            allowCarAdditions=False, allowCarRemovals=False, allowCarReorder=False, allowImageChanges=True)
        self.base_policy["approvers"] = {self.principal: [self.scope]}
        self.refs = [dict(type=kind, ref=f"https://example.invalid/{kind}", summary="fixture")
                     for kind in ("community-evidence", "official-source")]
        self.cid = guard.RAV4_PHOTO_CAR
        folder = f"/images/evidence/{self.cid}/"
        gallery = [dict(url=f"{folder}old-{i}.webp", caption=str(i)) for i in range(4)]
        self.files = {"public" + item["url"]: item["caption"].encode() for item in gallery}
        belt = dict(type="unknown", dlt="unknown")
        car = dict(
            id=self.cid, verificationStatus="community-verified", price={}, crashTests=[], referenceLinks=[],
            brand="Example", model="Gallery fixture", code="sample", imageUrl=None,
            evidenceImages=gallery, keywords=[], safetyTags=[], groupAdvice=dict(highlights=[], pitfalls=[]),
            hardware=dict(airbags=dict(baseCount=6, testedCount=6, curtainStandard=True, knee=False,
                                       center=False, rearSide=False),
                          activeSafety=dict(aebStandard=False, l2Standard=False),
                          seatbelts=dict(front=belt, rear=belt), batterySafety=None,
                          bodyStructure=dict(highStrengthSteelRatio=None, hotFormedSteelRatio=None)))
        self.files[guard.CATALOG] = guard.encoded({"cars": [car]})
        self.photo = b"synthetic photo"
        url = f"{folder}review-{guard.digest(self.photo)[:24]}.webp"
        self.path = "public" + url
        gallery.append(dict(url=url, caption="fixture", source="fixture credit", category="spec-sheet"))
        self.files_after = {**self.files, self.path: self.photo, guard.CATALOG: guard.encoded({"cars": [car]})}
        self.modes = {p: "100644" for p in self.files}
        self.after_modes = {**self.modes, self.path: "100644"}
        self.old = guard.snapshot(self.files, "1" * 40)
        self.new = guard.snapshot(self.files_after, "2" * 40)
        self.rows = guard.canonical_changes(guard.compare(self.old, self.new))
        self.diffs = guard.structural_business_diffs(self.old, self.new, self.modes, self.after_modes)
        self.images = guard.images_manifest(self.new, self.after_modes, "100644")
        self.pins = dict(catalogs=(self.old["rawSha256"], self.new["rawSha256"]),
                         images=guard.digest(guard.encoded(self.images)), changes=guard.digest(guard.encoded(self.rows)),
                         structure=guard.digest(guard.encoded(self.diffs)), evidence=guard.digest(guard.encoded(self.refs)))

    def test_scope_is_optional_and_grants_no_generic_image_authority(self):
        policy = copy.deepcopy(self.base_policy)
        policy["approvers"] = {}
        guard.parse_approval_policy(guard.encoded(policy))
        del policy["scopes"][self.scope]
        guard.parse_approval_policy(guard.encoded(policy))
        with self.assertRaisesRegex(guard.ApprovalError, "APPROVAL_SCOPE_DENIED"):
            guard.check_scope_authorization(policy, self.scope, self.rows, self.diffs, [self.cid])
        for name in policy["scopes"]:
            for key, val in (("allowImageChanges", True), ("allowedInfoCodes", ["IMAGE_ADDED"]),
                             ("allowedCarFieldPaths", [["evidenceImages"]])):
                p = copy.deepcopy(policy)
                p["scopes"][name][key] = val
                with self.subTest(other=name, field=key), self.assertRaises(guard.ApprovalError):
                    guard.parse_approval_policy(guard.encoded(p))
        guard.parse_approval_policy(guard.encoded(self.base_policy))
        for key, val in (
            ("allowImageChanges", False), ("allowImageChanges", 1), ("maxAffectedCars", True),
            ("maxAffectedCars", None), ("maxAffectedCars", 2), ("allowCarAdditions", True),
            ("allowCarRemovals", True), ("allowCarReorder", True), ("allowedCatalogMetadata", ["updatedAt"]),
            ("allowedBlockCodes", ["VERIFIED_FIELD", "IMAGE_REPLACED"]), ("allowedInfoCodes", []),
            ("allowedInfoCodes", ["IMAGE_ADDED", "CATALOG"]), ("allowedCarFieldPaths", [["imageUrl"]]),
            ("allowedCarFieldPaths", [["evidenceImages"], ["safetyTags"]]),
        ):
            p = copy.deepcopy(self.base_policy)
            p["scopes"][self.scope][key] = val
            with self.subTest(field=key, value=val), self.assertRaisesRegex(guard.ApprovalError, "APPROVAL_POLICY_INVALID"):
                guard.parse_approval_policy(guard.encoded(p))

    def test_only_two_pinned_differences_and_ordered_evidence(self):
        args = dict(all_changes=self.rows, struct_diffs=self.diffs, affected_cars=[self.cid],
                    catalog_hashes=self.pins["catalogs"], image_manifest=self.images, evidence_refs=self.refs)

        def check(**updates):
            guard.check_scope_authorization(self.base_policy, self.scope, **{**args, **updates})

        with self.assertRaises(guard.ApprovalError):
            check()
        with patch.object(guard, "RAV4_PHOTO_PINS", self.pins):
            check()
            for change in (
                dict(all_changes=self.rows[:1]), dict(all_changes=self.rows[1:]), dict(all_changes=self.rows[::-1]),
                dict(all_changes=[*self.rows, self.rows[0]]), dict(affected_cars=["other"]),
                dict(affected_cars=[self.cid, "other"]), dict(catalog_hashes=None),
                dict(catalog_hashes=self.pins["catalogs"][::-1]), dict(image_manifest=None),
                dict(image_manifest=self.images[1:]), dict(image_manifest=self.images[::-1]),
                dict(evidence_refs=None), dict(evidence_refs=self.refs[:1]), dict(evidence_refs=self.refs[::-1]),
                dict(evidence_refs=[self.refs[0], dict(self.refs[1], summary="other")]),
                dict(struct_diffs=self.diffs[:1]), dict(struct_diffs=self.diffs[::-1]),
                dict(struct_diffs=[self.diffs[0], dict(self.diffs[1], before=None)]),
                dict(struct_diffs=[self.diffs[0], dict(self.diffs[1], after=dict(self.diffs[1]["after"], size=True))]),
                dict(all_changes=[dict(self.rows[0], block=0), self.rows[1]]),
                dict(all_changes=[self.rows[0], dict(self.rows[1], block=1)]),
            ):
                with self.subTest(change=list(change)), self.assertRaises(guard.ApprovalError):
                    check(**change)
            for other in self.base_policy["scopes"].keys() - {self.scope}:
                with self.subTest(scope=other), self.assertRaises(guard.ApprovalError):
                    guard.check_scope_authorization(self.base_policy, other, **args)

    def test_reject_gallery_or_catalog_edits_in_scope_check(self):
        clean = guard.loads_strict(self.files_after[guard.CATALOG])["cars"][0]
        for transfer in (
            lambda c, a: a[-1].update(source="other credit"),
            lambda c, a: a[-1].update(caption="different"),
            lambda c, a: a[-1].update(category="other"),
            lambda c, a: a[-1].update(url=a[-1]["url"] + "?v=1"),
            lambda c, a: a[-1].update(extra=True),
            lambda c, a: a[1].update(caption="updated"),
            lambda c, a: a.append(a[0]),
            lambda c, a: a.pop(1),
            lambda c, a: a.reverse(),
            lambda c, a: c["hardware"]["airbags"].update(baseCount=8),
            lambda c, a: c["price"].update(msrpMin=1),
            lambda c, a: c.update(verificationStatus="unverified"),
            lambda c, a: c.update(keywords=["other"]),
        ):
            car = copy.deepcopy(clean)
            transfer(car, car["evidenceImages"])
            data = guard.encoded({"cars": [car]})
            with self.subTest(case=transfer.__code__.co_firstlineno):
                self._reject_files({**self.files_after, guard.CATALOG: data})
        old_file = next(p for p in self.files if p != guard.CATALOG)
        for files in (
            {**self.files_after, self.path: b"changed"},
            {**self.files_after, old_file: b"changed"},
            {**self.files_after, self.path + ".webp": b"extra"},
            {**self.files_after, guard.CATALOG: self.files_after[guard.CATALOG] + b"\n"},
        ):
            self._reject_files(files)
        self._reject_files(self.files_after, {**self.after_modes, self.path: "100755"})

    def _reject_files(self, files, modes=None):
        new = guard.snapshot(files, None)
        modes = modes or {p: "100644" for p in files}
        rows = guard.canonical_changes(guard.compare(self.old, new))
        diffs = guard.structural_business_diffs(self.old, new, self.modes, modes)
        cars = guard.collect_affected_cars(self.old, new, rows, diffs)
        with patch.object(guard, "RAV4_PHOTO_PINS", self.pins), self.assertRaises(guard.ApprovalError):
            guard.check_scope_authorization(
                self.base_policy, self.scope, rows, diffs, cars, catalog_hashes=(self.old["rawSha256"], new["rawSha256"]),
                image_manifest=guard.images_manifest(new, modes, "100644"), evidence_refs=self.refs)

    def test_disposable_signed_transition_checks_the_git_tree_and_base_registration(self):
        policy = guard.encoded(self.base_policy)
        with tempfile.TemporaryDirectory(prefix="atlas-synthetic-photo-") as temp:
            folder = Path(temp)
            key, public = self._make_key_and_signer(folder, self.principal)
            fixture = TrustedApprovalEndToEnd()
            fixture.base_files = self.files
            fixture.guard_source = Path(guard.__file__).read_bytes()
            with fixture._bare_repo(policy, public) as (_, _, env, make, _), patch.dict(os.environ, env, clear=True):
                base = make("base", self.files[guard.CATALOG])
                edit = dict(img_overrides={self.path: self.photo})
                head = make("photo", self.files_after[guard.CATALOG], [base], **edit)
                mixed = make("mixed", self.files_after[guard.CATALOG], [base], extra={"README.md": b"edit"}, **edit)
                old = guard.read_snapshot(base)
                new = guard.read_snapshot(head)
                mixed_snapshot = guard.read_snapshot(mixed)
                unrelated = guard.read_snapshot(make("no shared history", self.files_after[guard.CATALOG], **edit))
                executable = guard.read_snapshot(make("mode", self.files_after[guard.CATALOG], [base],
                                                       img_overrides={self.path: ("100755", self.photo)}))
                modes = guard.git_file_modes(base, guard.CATALOG, guard.IMAGES)

                def prepare(after=new, registration=policy):
                    candidate_modes = guard.git_file_modes(after["commit"], guard.CATALOG, guard.IMAGES)
                    return guard.build_approval_payload(
                        old, after, modes, candidate_modes, registration, approver_id=self.principal,
                        scope_name=self.scope, reason="Synthetic test", evidence_refs=self.refs, ttl_hours=1)[0]

                def verify(bundle, after=new, keys=public):
                    candidate_modes = guard.git_file_modes(after["commit"], guard.CATALOG, guard.IMAGES)
                    return guard.verify_approval(old, after, modes, candidate_modes, guard.compare(old, after),
                                                 policy_bytes=policy, pubkeys_bytes=keys, bundle_raw=bundle)

                with patch.object(guard, "RAV4_PHOTO_PINS", self.pins):
                    with self.assertRaisesRegex(guard.ApprovalError, "APPROVAL_SCOPE_DENIED"):
                        prepare(registration=guard.encoded(dict(self.base_policy, approvers={})))
                    with self.assertRaisesRegex(guard.ApprovalError, "APPROVAL_REGISTRY_INVALID"):
                        prepare(registration=policy + b"\n")
                    with self.assertRaisesRegex(guard.ApprovalError, "APPROVAL_DISALLOWED_CHANGE"):
                        prepare(mixed_snapshot)
                    with self.assertRaisesRegex(guard.ApprovalError, "APPROVAL_BASE_MISMATCH"):
                        prepare(unrelated)
                    with self.assertRaisesRegex(guard.ApprovalError, "APPROVAL_INVALID_FILE_MODE"):
                        prepare(executable)
                    payload = prepare()
                    self.assertEqual(payload["blockingCodeCounts"], {"VERIFIED_FIELD": 1})
                    self.assertEqual((payload["allDiffCount"], payload["structuralDiffCount"]), (2, 2))
                    bundle = self._sign(key, guard.encoded(payload), folder)
                    self.assertTrue(verify(bundle)["verified"])
                    with self.assertRaises(guard.ApprovalError):
                        verify(None)
                    with self.assertRaisesRegex(guard.ApprovalError, "APPROVAL_REGISTRY_INVALID"):
                        verify(bundle, keys=public + b"\n")
                    with self.assertRaisesRegex(guard.ApprovalError, "APPROVAL_DISALLOWED_CHANGE"):
                        verify(bundle, mixed_snapshot)
                    with self.assertRaisesRegex(guard.ApprovalError, "APPROVAL_BASE_MISMATCH"):
                        verify(bundle, unrelated)
                    with self.assertRaisesRegex(guard.ApprovalError, "APPROVAL_INVALID_FILE_MODE"):
                        verify(bundle, executable)
                    wrong_refs = self._sign(key, guard.encoded(dict(payload, evidenceRefs=self.refs[::-1])), folder)
                    with self.assertRaisesRegex(guard.ApprovalError, "APPROVAL_DISALLOWED_CHANGE"):
                        verify(wrong_refs)
                with self.assertRaisesRegex(guard.ApprovalError, "APPROVAL_DISALLOWED_CHANGE"):
                    verify(bundle)


class SylphySpecApprovalTests(SyntheticApprovalSigner, unittest.TestCase):
    """Synthetic content only. The optional rule never registers a new principal."""

    def setUp(self):
        self.scope = guard.SYLPHY_SPEC
        self.cid = guard.SYLPHY_SPEC_CAR
        self.principal = "fixture-spec"
        self.base_policy = ordinary_fixture_policy()
        self.base_policy["scopes"][self.scope] = dict(
            description="Synthetic manufacturer link", maxAffectedCars=1, allowedBlockCodes=["VERIFIED_FIELD"],
            allowedInfoCodes=[], allowedCatalogMetadata=[], allowedCarFieldPaths=[["referenceLinks"]],
            allowCarAdditions=False, allowCarRemovals=False, allowCarReorder=False, allowImageChanges=False)
        self.base_policy["approvers"] = {self.principal: [self.scope]}
        self.refs = [dict(type="official-source", ref=f"https://example.invalid/{n}", summary="fixture")
                     for n in (1, 2)]
        links = [dict(type="other", label=str(n), url=f"https://example.invalid/report-{n}") for n in (1, 2)]
        belt = dict(type="unknown", dlt="unknown")
        record = dict(
            id=self.cid, verificationStatus="community-verified", price={}, crashTests=[], referenceLinks=links,
            brand="Example", model="Spec fixture", code="sample", imageUrl=None,
            keywords=[], safetyTags=[], groupAdvice=dict(highlights=[], pitfalls=[]),
            hardware=dict(airbags=dict(baseCount=6, testedCount=6, curtainStandard=True, knee=False,
                                       center=False, rearSide=False),
                          activeSafety=dict(aebStandard=False, l2Standard=False),
                          seatbelts=dict(front=belt, rear=belt), batterySafety=None,
                          bodyStructure=dict(highStrengthSteelRatio=None, hotFormedSteelRatio=None)))
        self.files = {guard.CATALOG: guard.encoded({"cars": [record]}), "public/images/example.webp": b"fixture"}
        links.append(dict(type="official-spec", label="Fixture", url=guard.SYLPHY_SPEC_URL))
        self.after = {**self.files, guard.CATALOG: guard.encoded({"cars": [record]})}
        self.modes = {p: "100644" for p in self.files}
        self.old = guard.snapshot(self.files, "1" * 40)
        self.new = guard.snapshot(self.after, "2" * 40)
        self.rows = guard.canonical_changes(guard.compare(self.old, self.new))
        self.diffs = guard.structural_business_diffs(self.old, self.new, self.modes, self.modes)
        self.images = guard.images_manifest(self.new, self.modes, "100644")
        self.pins = dict(catalogs=(self.old["rawSha256"], self.new["rawSha256"]),
                         changes=guard.digest(guard.encoded(self.rows)), structure=guard.digest(guard.encoded(self.diffs)),
                         images=guard.digest(guard.encoded(self.images)), evidence=guard.digest(guard.encoded(self.refs)))

    def test_unregistered_and_expanded_link_permissions_rejected(self):
        policy = copy.deepcopy(self.base_policy)
        policy["approvers"] = {}
        del policy["scopes"][self.scope]
        guard.parse_approval_policy(guard.encoded(policy))
        with self.assertRaisesRegex(guard.ApprovalError, "APPROVAL_SCOPE_DENIED"):
            guard.check_scope_authorization(policy, self.scope, self.rows, self.diffs, [self.cid])
        for scope in policy["scopes"]:
            altered = copy.deepcopy(policy)
            altered["scopes"][scope]["allowedCarFieldPaths"] = [["referenceLinks"]]
            with self.subTest(scope=scope), self.assertRaises(guard.ApprovalError):
                guard.parse_approval_policy(guard.encoded(altered))
        for field, value in (
            ("allowedBlockCodes", ["VERIFIED_FIELD", "SAFETY_TYPE_CHANGED"]),
            ("allowedInfoCodes", ["CATALOG"]), ("allowedCatalogMetadata", ["updatedAt"]),
            ("allowedCarFieldPaths", [["referenceLinks"], ["hardware"]]),
            ("allowedCarFieldPaths", [["evidenceImages"]]), ("maxAffectedCars", True), ("maxAffectedCars", 2),
            ("maxAffectedCars", None), ("allowImageChanges", True), ("allowCarAdditions", True),
            ("allowCarReorder", True), ("allowCarRemovals", True),
        ):
            mixed = copy.deepcopy(self.base_policy)
            mixed["scopes"][self.scope][field] = value
            with self.subTest(field=field, value=value), self.assertRaisesRegex(
                    guard.ApprovalError, "APPROVAL_POLICY_INVALID"):
                guard.parse_approval_policy(guard.encoded(mixed))

    def test_exact_append_only_and_no_unrelated_change(self):
        args = dict(all_changes=self.rows, struct_diffs=self.diffs, affected_cars=[self.cid],
                    catalog_hashes=self.pins["catalogs"], image_manifest=self.images, evidence_refs=self.refs)

        def check(**overrides):
            guard.check_scope_authorization(self.base_policy, self.scope, **{**args, **overrides})

        with self.assertRaisesRegex(guard.ApprovalError, "APPROVAL_DISALLOWED_CHANGE"):
            check()
        with patch.object(guard, "SYLPHY_SPEC_PINS", self.pins):
            check()
            for change in (
                dict(affected_cars=[]), dict(affected_cars=["other"]), dict(affected_cars=[self.cid, "other"]),
                dict(catalog_hashes=None), dict(catalog_hashes=self.pins["catalogs"][::-1]),
                dict(all_changes=[]), dict(all_changes=self.rows * 2), dict(struct_diffs=[]),
                dict(struct_diffs=self.diffs * 2), dict(all_changes=[dict(self.rows[0], block=1)]),
                dict(all_changes=[dict(self.rows[0], target="other")]),
                dict(struct_diffs=[dict(self.diffs[0], path=["other"])]),
                dict(struct_diffs=[dict(self.diffs[0], before=None)]),
                dict(all_changes=[*self.rows, {"code": "IMAGE_ADDED", "block": False}]),
                dict(image_manifest=None), dict(image_manifest=[]), dict(evidence_refs=None),
                dict(evidence_refs=self.refs[:1]), dict(evidence_refs=self.refs[::-1]),
                dict(evidence_refs=[self.refs[0], dict(self.refs[1], summary="changed")]),
            ):
                with self.subTest(arg=list(change)), self.assertRaises(guard.ApprovalError):
                    check(**change)
            a, b, spec = self.diffs[0]["after"]
            for links in (
                [b, a, spec], [a, spec], [a, b, spec, spec], [a, dict(b, label="changed"), spec],
                [a, b, dict(spec, url=spec["url"] + "?tracking=yes")],
                [a, b, dict(spec, url=spec["url"].replace("14th", "15th"))],
                [a, b, dict(spec, type="other")], [a, b, dict(spec, label="different")],
                [a, b, dict(spec, extra=True)], [a, b, True],
            ):
                with self.subTest(links=links), self.assertRaises(guard.ApprovalError):
                    check(all_changes=[dict(self.rows[0], after=links)], struct_diffs=[dict(self.diffs[0], after=links)])

    def test_temporary_registry_and_signed_git_transition(self):
        policy = guard.encoded(self.base_policy)
        with tempfile.TemporaryDirectory(prefix="atlas-synthetic-spec-") as temp:
            folder = Path(temp)
            key, public = self._make_key_and_signer(folder, self.principal)
            fixture = TrustedApprovalEndToEnd()
            fixture.base_files = self.files
            fixture.guard_source = Path(guard.__file__).read_bytes()
            with fixture._bare_repo(policy, public) as (_, _, env, make, _), patch.dict(os.environ, env, clear=True):
                base = make("base", self.files[guard.CATALOG])
                catalog = self.after[guard.CATALOG]
                head = make("link", catalog, [base])
                old = guard.read_snapshot(base)
                modes = guard.git_file_modes(base, *guard.DATA_PATHS)

                def prepare(rev=head, registration=policy):
                    return guard.build_approval_payload(
                        old, guard.read_snapshot(rev), modes, guard.git_file_modes(rev, *guard.DATA_PATHS),
                        registration, approver_id=self.principal, scope_name=self.scope,
                        reason="Synthetic test", evidence_refs=self.refs, ttl_hours=1)[0]

                def verify(bundle, rev=head, keys=public):
                    new = guard.read_snapshot(rev)
                    return guard.verify_approval(
                        old, new, modes, guard.git_file_modes(rev, *guard.DATA_PATHS), guard.compare(old, new),
                        policy_bytes=policy, pubkeys_bytes=keys, bundle_raw=bundle)

                with patch.object(guard, "SYLPHY_SPEC_PINS", self.pins):
                    with self.assertRaisesRegex(guard.ApprovalError, "APPROVAL_SCOPE_DENIED"):
                        prepare(registration=guard.encoded(dict(self.base_policy, approvers={})))
                    with self.assertRaisesRegex(guard.ApprovalError, "APPROVAL_REGISTRY_INVALID"):
                        prepare(registration=policy + b"\n")
                    payload = prepare()
                    self.assertEqual(payload["blockingCodeCounts"], {"VERIFIED_FIELD": 1})
                    self.assertEqual((payload["allDiffCount"], payload["structuralDiffCount"]), (1, 1))
                    bundle = self._sign(key, guard.encoded(payload), folder)
                    self.assertTrue(verify(bundle)["verified"])
                    self.assertTrue(verify(bundle, make("merge", catalog, [base, head]))["verified"])
                    with self.assertRaises(guard.ApprovalError):
                        verify(None)
                    with self.assertRaisesRegex(guard.ApprovalError, "APPROVAL_REGISTRY_INVALID"):
                        verify(bundle, keys=public + b"\n")
                    for other, code in (
                        (make("extra", catalog, [base], extra={"README.md": b"edit"}), "DISALLOWED_CHANGE"),
                        (make("policy", catalog, [base], p_bytes=policy + b"\n"), "DISALLOWED_CHANGE"),
                        (make("image", catalog, [base], img_overrides={"public/images/x.webp": b"x"}), "DISALLOWED_CHANGE"),
                        (make("whitespace", catalog + b"\n", [base]), "DISALLOWED_CHANGE"),
                        (make("mode", catalog, [base], cat_mode="100755"), "INVALID_FILE_MODE"),
                        (make("unrelated", catalog), "BASE_MISMATCH"),
                    ):
                        with self.subTest(rev=other), self.assertRaisesRegex(guard.ApprovalError, "APPROVAL_" + code):
                            prepare(other)
                        with self.subTest(rev=other), self.assertRaisesRegex(guard.ApprovalError, "APPROVAL_" + code):
                            verify(bundle, other)
                    changed = self._sign(key, guard.encoded(dict(payload, evidenceRefs=self.refs[::-1])), folder)
                    with self.assertRaisesRegex(guard.ApprovalError, "APPROVAL_DISALLOWED_CHANGE"):
                        verify(changed)
                with self.assertRaisesRegex(guard.ApprovalError, "APPROVAL_DISALLOWED_CHANGE"):
                    verify(bundle)
