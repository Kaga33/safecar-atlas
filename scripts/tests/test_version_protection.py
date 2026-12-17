"""Real gate and backup exercises on disconnected objects in a temporary bare Git store."""
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import textwrap
import unittest
from unittest.mock import patch
import zipfile

sys.path.append(str(Path(__file__).resolve().parents[1]))
import backup_catalog as backup
import build_versions
import catalog_guard as guard
import version_catalog as rules


V = guard.VERSIONS
RULE = guard.VERSION_RULE
GUARD = "scripts/catalog_guard.py"
ROOT = Path(__file__).resolve().parents[2]


class VersionProtection(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        tmp = tempfile.TemporaryDirectory(prefix="safecar-version-fixture-")
        cls.addClassCleanup(tmp.cleanup)
        cls.folder = Path(tmp.name)
        cls.repo = cls.folder / "objects.git"
        cls.env = {k: v for k, v in os.environ.items()
                   if not k.startswith("GIT_") and k != "CATALOG_APPROVAL_BUNDLE"}
        cls.git("init", "--quiet", "--bare", str(cls.repo))
        cls.objects = {}
        workflow = (ROOT / ".github/workflows/ci.yml").read_text(encoding="utf8")
        cls.program = textwrap.dedent(workflow.split("<<'PY'\n", 1)[1].split("\n          PY\n", 1)[0]).encode()
        # Copy a legacy record unchanged. All version declarations are synthetic, in memory only.
        data = json.loads(guard.git_files(guard.INITIAL, guard.CATALOG)[guard.CATALOG])
        car = next(c for c in data["cars"] if c.get("imageUrl") and not c.get("evidenceImages")
                   and c["verificationStatus"] == "unverified")
        cls.data = dict(data, cars=[car])
        cls.image = "public" + car["imageUrl"]
        cls.files = {name: (ROOT / name).read_bytes() for name in (
            GUARD, RULE, guard.APPROVAL_POLICY_PATH, guard.APPROVAL_PUBKEYS_PATH,
            "scripts/validate_cars.py", "scripts/discontinued_blacklist.json")}
        cls.files.update(guard.git_files(guard.INITIAL, cls.image))
        cls.files[guard.CATALOG] = guard.encoded(cls.data)
        cls.row = dict(carId=car["id"], seriesId=car["id"], seriesName="合成归组",
                       versionId="v_" + "1"*24, market="CN", modelYear="unknown",
                       generation="unknown", power="unknown", trim="仅供隔离测试",
                       sourceIds=["https://www.miit.gov.cn/synthetic"], revision=1)
        cls.payload = guard.encoded(dict(schema=rules.SCHEMA, revision=1, mappings=[cls.row]))
        cls.old = cls.fixture(None, {RULE: None})
        cls.ready = cls.fixture(cls.old, {})
        cls.present = cls.fixture(cls.ready, {V: cls.payload})
        cls.deleted = cls.fixture(cls.present, {})

    @classmethod
    def git(cls, *args, body=b""):
        return subprocess.check_output(["git", *args], input=body, timeout=60, env=cls.env,
                                       cwd=cls.repo if cls.repo.exists() else cls.folder).decode().strip()

    @classmethod
    def fixture(cls, parent, overrides):
        entries = {}
        for path, value in {**cls.files, **overrides}.items():
            if value is None:
                continue
            mode, raw = value if isinstance(value, tuple) else ("100644", value)
            if raw not in cls.objects:
                cls.objects[raw] = cls.git("hash-object", "-w", "--stdin", body=raw)
            *dirs, leaf = path.split("/")
            dest = entries
            for part in dirs:
                dest = dest.setdefault(part, {})
            dest[leaf] = f"{mode} blob {cls.objects[raw]}"

        def tree(items):
            lines = []
            for name, value in items.items():
                entry = "040000 tree " + tree(value) if isinstance(value, dict) else value
                lines.append(f"{entry}\t{name}\n")
            raw = "".join(lines).encode()
            if raw not in cls.objects:
                cls.objects[raw] = cls.git("mktree", body=raw)
            return cls.objects[raw]

        header = "tree " + tree(entries) + "\n" + (f"parent {parent}\n" if parent else "")
        who = "Fixture <fixture@example.invalid> 1700000000 +0000"
        return cls.git("hash-object", "-w", "-t", "commit", "--stdin",
                       body=f"{header}author {who}\ncommitter {who}\n\nfixture\n".encode())

    def gate(self, base, head):
        result = subprocess.run([sys.executable, "-I", "-B", "-X", "utf8", "-"], cwd=self.repo,
                                env=dict(self.env, BASE_SHA=base, TARGET_SHA=head),
                                input=self.program, capture_output=True, timeout=360)
        return result.returncode, result.stdout + result.stderr

    def test_public_build_emits_only_validated_catalog(self):
        with tempfile.TemporaryDirectory(dir=self.folder) as tmp:
            root = Path(tmp)
            path = root / V
            path.parent.mkdir(parents=True)
            (root / guard.CATALOG).write_bytes(self.files[guard.CATALOG])
            path.write_bytes(b"  " + self.payload)
            self.assertEqual(build_versions.build(root), self.payload)
            self.assertEqual(path.read_bytes(), b"  " + self.payload)
            for row in (dict(self.row, changes={}), dict(self.row, carId="absent"),
                        dict(self.row, generation=True), dict(self.row, sourceIds=[])):
                path.write_bytes(guard.encoded(dict(schema=rules.SCHEMA, revision=1, mappings=[row])))
                with self.assertRaises(ValueError):
                    build_versions.build(root)

    def test_exact_path_and_modes(self):
        self.assertTrue(backup.allowed(V))
        for path in ("src/data/Versions.json", V + ".bak", V + "/file", "src/data/other.json"):
            self.assertFalse(backup.allowed(path))
            rc, log = self.gate(self.ready, self.fixture(self.ready, {path: self.payload}))
            self.assertNotEqual(rc, 0)
            self.assertIn(b"Separate policy", log)
        for mode in ("100755", "120000"):
            rev = self.fixture(self.ready, {V: (mode, self.payload)})
            self.assertNotEqual(self.gate(self.ready, rev)[0], 0)
            with patch.dict(os.environ, GIT_DIR=str(self.repo)), self.assertRaises(ValueError):
                backup.source(rev)

    def test_version_pr_alone_never_authorizes(self):
        rc, log = self.gate(self.ready, self.present)
        self.assertNotEqual(rc, 0)
        self.assertIn(b"VERSION_RELEASE_PENDING", log)
        for path in (guard.CATALOG, self.image, "README.md", "src/App.tsx", RULE,
                     ".github/workflows/ci.yml", guard.APPROVAL_POLICY_PATH):
            rev = self.fixture(self.ready, {V: self.payload, path: b"synthetic"})
            with self.subTest(path=path):
                rc, log = self.gate(self.ready, rev)
                self.assertNotEqual(rc, 0)
                self.assertIn(b"only file", log)

    def test_guard_and_helper_both_pinned(self):
        head = self.fixture(self.present, {V: self.payload, GUARD: b"raise SystemExit(99)",
                                          RULE: b"raise SystemExit(98)"})
        rc, log = self.gate(self.present, head)
        self.assertEqual(rc, 0, log)
        self.assertIn(b"PASS", log)
        self.assertNotEqual(self.gate(self.old, self.fixture(self.old, {V: self.payload, RULE: None}))[0], 0)
        bad = self.fixture(self.present, {RULE: ("100755", self.files[RULE]), V: self.payload})
        with patch.dict(os.environ, GIT_DIR=str(self.repo)), self.assertRaises(ValueError):
            backup.source(bad)
        rc, log = self.gate(self.present, bad)
        self.assertNotEqual(rc, 0)
        self.assertIn(b"regular 100644", log)

    def test_identity_change_and_missing_history(self):
        changed = dict(self.data, cars=[dict(self.data["cars"][0], model="不同车型")])
        head = self.fixture(self.present, {V: self.payload, guard.CATALOG: guard.encoded(changed)})
        rc, log = self.gate(self.present, head)
        self.assertNotEqual(rc, 0)
        self.assertIn(b"VERSION_BINDING_CHANGED", log)
        self.assertNotEqual(self.gate(self.present, self.deleted)[0], 0)
        with patch.dict(os.environ, GIT_DIR=str(self.repo)), self.assertRaisesRegex(ValueError, "missing"):
            backup.source(self.deleted)
        with patch.object(guard, "git", return_value=b"true\n"), self.assertRaisesRegex(ValueError, "history"):
            guard.check_version_history(self.ready, False)

    def test_worktree_verify_and_non_version_changes(self):
        with patch.dict(os.environ, GIT_DIR=str(self.repo)):
            snap = guard.read_snapshot(self.present)
            self.assertEqual(snap["versions"]["catalog"]["mappings"], [self.row])
            before = guard.read_snapshot(self.ready)
            with patch("builtins.print"):
                for left, right in ((before, snap), (snap, before)):
                    self.assertEqual(guard.display(left, right, guard.compare(left, right), False,
                                                   approval_result={"verified": True}), 1)
            with tempfile.TemporaryDirectory() as tmp:
                root = Path(tmp)
                for name, blob in {**self.files, V: self.payload}.items():
                    (root / name).parent.mkdir(exist_ok=True, parents=True)
                    (root / name).write_bytes(blob)
                self.assertEqual(guard.snapshot(guard.local_files(root), self.present), snap)
                (root / V).write_bytes(b"{}")
                with self.assertRaises(ValueError):
                    guard.snapshot(guard.local_files(root), self.present)
        changed = dict(self.data, cars=[dict(self.data["cars"][0], keywords=["synthetic"])])
        head = self.fixture(self.present, {V: self.payload, guard.CATALOG: guard.encoded(changed)})
        rc, log = self.gate(self.present, head)
        self.assertEqual(rc, 0, log)
        self.assertIn(b"PASS", log)

    def test_restore_legacy_and_versioned_and_detect_damage(self):
        with patch.dict(os.environ, GIT_DIR=str(self.repo)):
            for rev in (self.old, self.present):
                folder = backup.create(self.folder / "backups", rev)
                backup.rehearse(folder, rev)
                manifest = json.loads((folder / "baseline.json").read_bytes())
                self.assertEqual("versions" in manifest, rev == self.present)
            self.assertEqual(manifest["versions"]["rawSha256"], guard.digest(self.payload))
            archive = folder / "source.zip"
            with zipfile.ZipFile(archive) as source:
                files = {name: source.read(name) for name in source.namelist()}
            for altered in (None, b"{}"):
                with zipfile.ZipFile(archive, "w") as stream:
                    for name, raw in files.items():
                        if name != V or altered is not None:
                            stream.writestr(name, altered if name == V else raw)
                # Recomputed untrusted metadata must not substitute for the trusted Git tree.
                meta = folder / "backup-metadata.json"
                meta.write_bytes(guard.encoded(dict(json.loads(meta.read_bytes()),
                                                    archive=guard.digest(archive.read_bytes()))))
                with self.assertRaisesRegex(ValueError, "archive member"):
                    backup.rehearse(folder, rev)

    def test_invalid_snapshot_and_replacement(self):
        wrong = dict(self.row, revision=2, trim="替换")
        raw = guard.encoded(dict(schema=rules.SCHEMA, revision=2, mappings=[wrong]))
        head = self.fixture(self.present, {V: raw})
        rc, log = self.gate(self.present, head)
        self.assertNotEqual(rc, 0)
        self.assertIn(b"VERSION_INVALID_CHANGE", log)
        with patch.dict(os.environ, GIT_DIR=str(self.repo)):
            bad = self.fixture(self.ready, {V: b"{}"})
            with self.assertRaises(ValueError):
                backup.create(self.folder / "invalid", bad)
            self.assertFalse((self.folder / "invalid").exists())
