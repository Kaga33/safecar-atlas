import contextlib
import copy
import json
import os
from pathlib import Path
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
        exec(code.split('\ngate(os.environ', 1)[0], namespace)
        self.gate = namespace["gate"]
        self.paths = []
        self.run = Mock()
        namespace["subprocess"] = Mock(run=self.run)
        namespace["git"] = self.git

    def git(self, *args):
        if args[0] == "diff":
            self.assertEqual(args[-2:], (self.base, self.head))
            return "\0".join(self.paths).encode()
        if args[0] == "show":
            self.assertEqual(args[1], self.base + ":" + self.policy)
            return b"trusted base program"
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

    def test_candidate_baseline_ignored(self):
        self.paths = ["baseline.json"]
        self.gate(self.base, self.head)
        self.assertEqual(self.run.call_args.kwargs, {"input": b"trusted base program", "check": True})
        self.assertEqual(self.run.call_args.args[0][1:], ["-I", "-B", "-X", "utf8", "-", "compare", self.base, self.head])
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
                                            input=probe.encode(), capture_output=True)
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
        self.assertNotIn("secrets.", text)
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

        def build_suite(*, total_other=91, e2e_count=20, skip_junction=False, skip_offline=False,
                        expected_failure=False, unexpected_success=False, include_offline=True):
            loader = unittest.TestLoader()
            suites = []
            if include_offline:
                ciasi_attrs = {}
                e2e_attrs = {}
                for i in range(5):
                    def _ok(self):
                        pass
                    if skip_offline and i == 0:
                        _ok = unittest.skip("missing dep")(_ok)
                    ciasi_attrs[f"test_{i}"] = _ok
                for i in range(e2e_count):
                    e2e_attrs[f"test_e2e_{i}"] = lambda self: None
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
                suites.extend([
                    loader.loadTestsFromTestCase(OfflineCiasi),
                    loader.loadTestsFromTestCase(OfflineCiasiEndToEnd),
                    loader.loadTestsFromTestCase(OfflineWebP),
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

        def run_script(suite, *, webp_ok=True, os_name="posix"):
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
            modules = {
                "sys": fake_sys,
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
        out_win = run_script(build_suite(total_other=91, skip_junction=False), os_name="nt")
        self.assertIn("OFFLINE_TESTS_PASS total=118 skipped=[]", out_win)

        with self.assertRaisesRegex(SystemExit, "Missing expected offline"):
            run_script(build_suite(total_other=92, e2e_count=19), os_name="nt")
        with self.assertRaises(SystemExit):
            run_script(build_suite(total_other=90), os_name="nt")

        # 2. expectedFailure wrapping an actually failing test -> FAIL (non-zero).
        with self.assertRaisesRegex(SystemExit, "Unexpected expectedFailures"):
            run_script(build_suite(total_other=91, expected_failure=True), os_name="nt")

        # 3. unexpectedSuccess -> FAIL (non-zero).
        with self.assertRaises(SystemExit) as cm:
            run_script(build_suite(total_other=91, unexpected_success=True), os_name="nt")
        self.assertNotEqual(cm.exception.code, 0)

        # 4. Simulated Linux with ONLY allowed Windows junction test skipped -> PASS (exit 0).
        out_linux = run_script(build_suite(total_other=91, skip_junction=True), os_name="posix")
        self.assertIn("OFFLINE_TESTS_PASS total=118 skipped=['test_sync_guards.Isolated.test_junction']", out_linux)

        # 5. Simulated Linux with BOTH valid junction skip AND expectedFailure -> FAIL (non-zero).
        with self.assertRaisesRegex(SystemExit, "Unexpected expectedFailures"):
            run_script(build_suite(total_other=91, skip_junction=True, expected_failure=True), os_name="posix")

        # 6. Original failure paths remain blocked.
        with self.assertRaisesRegex(SystemExit, "WebP"):
            run_script(build_suite(total_other=91, skip_junction=True), webp_ok=False, os_name="posix")
        with self.assertRaisesRegex(SystemExit, "Unexpected skipped"):
            run_script(build_suite(total_other=91, skip_junction=True, skip_offline=True), os_name="posix")
        with self.assertRaisesRegex(SystemExit, "Unexpected skipped"):
            run_script(build_suite(total_other=91, skip_junction=True), os_name="nt")
        with self.assertRaisesRegex(SystemExit, "Missing expected offline"):
            run_script(build_suite(total_other=108, skip_junction=True, include_offline=False), os_name="posix")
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
                return subprocess.check_output(["git", *args], cwd=folder, env=env, input=body).decode().strip()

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
                content = {"scripts": {"catalog_guard.py": policy},
                           "src": {"data": {"cars.json": guard.encoded(data)}}}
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
                                      input=program, capture_output=True)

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
        for name in ("inbox/1.csv", ".env", ".git/config", "private.key", ".edgeone/token",
                     "public/images/cars/a.csv", "src/data/private.json", "scripts/private.zip",
                     "requirements.txt", "scripts/requirements-extra.txt"):
            self.assertFalse(backup.allowed(name))
        for name in ("../README.md", "/README.md", "C:/README.md", "src/../README.md",
                     "src\\..\\README.md", "NUL", "public/images/cars/a.webp:extra"):
            with self.assertRaises(ValueError):
                backup.allowed(name)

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
                return subprocess.check_output(["git", *args], cwd=repo, env=env, input=body).decode().strip()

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
            inherited = subprocess.check_output([sys.executable, "-I", "-B", "-X", "utf8", "-c", probe])
            git = subprocess.run(["git", "rev-parse", "--git-dir"], capture_output=True)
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
                        env=env, capture_output=True, encoding="utf8",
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
