"""Reopen a stopped synthetic local workbench in a different directory, without HTTP."""
from contextlib import closing
from dataclasses import replace
from pathlib import Path
import shutil
import sqlite3
import sys
import tempfile
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from workbench_server.audit import verify_audit_chain
from workbench_server.config import WorkbenchConfig
from workbench_server.db import read_conn
from workbench_server.errors import WorkbenchError
from workbench_server.exporter import load_and_verify_ledger
from workbench_server.service import WorkbenchService
from workbench_server.tests.fixtures import create_synthetic_repo, make_webp_bytes


class LocalRecovery(unittest.TestCase):
    def test_incomplete_workspace_is_preserved_before_service_initialization(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            repo = root / "repo"
            repo.mkdir()
            for index, name in enumerate(("workbench.sqlite3-wal", "workbench.sqlite3-shm",
                                          "workbench.sqlite3-journal", "audit_anchor.json", "release_ledger.json")):
                with self.subTest(name=name):
                    runtime = root / str(index)
                    runtime.mkdir()
                    artifact = runtime / name
                    artifact.write_bytes(b"original")
                    config = WorkbenchConfig(repo_root=repo, runtime_dir=runtime, base_commit="c" * 40)
                    with self.assertRaises(WorkbenchError) as caught:
                        WorkbenchService(config)
                    self.assertEqual(caught.exception.code, "RUNTIME_DB_MISSING")
                    self.assertEqual(list(runtime.iterdir()), [artifact])
                    self.assertEqual(artifact.read_bytes(), b"original")

    def test_residual_files_block_empty_db_in_default_and_custom_directories(self):
        for folder in ("staging", "exports"):
            for custom, use_default in ((False, True), (True, False), (True, True)):
                with self.subTest(folder=folder, custom=custom, use_default=use_default), tempfile.TemporaryDirectory() as tmp:
                    root = Path(tmp)
                    repo = root / "repo"
                    repo.mkdir()
                    runtime = root / "runtime"
                    config = WorkbenchConfig(
                        repo_root=repo, runtime_dir=runtime, base_commit="c" * 40,
                        staging_dir_override=root / "attachments" if custom else None,
                        export_dir_override=root / "packages" if custom else None,
                    )
                    actual = config.staging_dir if folder == "staging" else config.export_dir
                    target = runtime / folder if use_default else actual
                    artifact = target / "original" / "retained.bin"
                    artifact.parent.mkdir(parents=True)
                    artifact.write_bytes(b"retained")
                    before = {p: p.stat().st_mtime_ns for p in root.rglob("*")}
                    with self.assertRaises(WorkbenchError) as caught:
                        WorkbenchService(config)
                    self.assertEqual(caught.exception.code, "RUNTIME_DB_MISSING")
                    self.assertEqual(caught.exception.status_code, 409)
                    self.assertEqual({p: p.stat().st_mtime_ns for p in root.rglob("*")}, before)
                    self.assertEqual(artifact.read_bytes(), b"retained")

    def test_unreadable_or_invalid_artifact_directory_blocks_initialization(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            repo = root / "repo"
            repo.mkdir()
            config = WorkbenchConfig(repo_root=repo, runtime_dir=root / "runtime", base_commit="c" * 40)
            config.staging_dir.mkdir(parents=True)
            with patch("workbench_server.config.os.scandir", side_effect=PermissionError), \
                    self.assertRaises(WorkbenchError) as caught:
                WorkbenchService(config)
            self.assertEqual(caught.exception.code, "UNSAFE_PATH")
            self.assertFalse(config.export_dir.exists())
            config.export_dir.write_bytes(b"not a directory")
            with self.assertRaises(WorkbenchError) as caught:
                WorkbenchService(config)
            self.assertEqual(caught.exception.code, "UNSAFE_PATH")
            self.assertFalse(config.db_path.exists())
            self.assertEqual(config.export_dir.read_bytes(), b"not a directory")

    def test_recheck_before_database_creation_after_rules_load(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            repo = root / "repo"
            repo.mkdir()
            config = WorkbenchConfig(repo_root=repo, runtime_dir=root / "runtime", base_commit="c" * 40)
            item = config.export_dir / "late.txt"
            with patch("workbench_server.service.TrustedRulesEngine", side_effect=lambda *_: item.write_bytes(b"late")), \
                    self.assertRaises(WorkbenchError) as caught:
                WorkbenchService(config)
            self.assertEqual(caught.exception.code, "RUNTIME_DB_MISSING")
            self.assertFalse(config.db_path.exists())
            self.assertEqual(item.read_bytes(), b"late")

    def test_new_database_appearing_during_startup_is_not_opened(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            repo = root / "repo"
            repo.mkdir()
            config = WorkbenchConfig(repo_root=repo, runtime_dir=root / "runtime", base_commit="c" * 40)
            with patch("workbench_server.service.TrustedRulesEngine", side_effect=lambda *_: config.db_path.write_bytes(b"late")), \
                    patch("workbench_server.service.init_database") as init, self.assertRaises(WorkbenchError) as caught:
                WorkbenchService(config)
            self.assertEqual(caught.exception.code, "RUNTIME_DB_CHANGED")
            init.assert_not_called()
            self.assertEqual(config.db_path.read_bytes(), b"late")

    def test_empty_storage_directories_are_valid_for_first_start(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            repo, base = create_synthetic_repo(root)
            config = WorkbenchConfig(repo_root=repo, runtime_dir=root / "runtime", base_commit=base,
                                     staging_dir_override=root / "attachments", synthetic_demo_mode=True)
            config.staging_dir.mkdir()
            config.export_dir.mkdir(parents=True)
            with closing(WorkbenchService(config)):
                self.assertTrue(config.db_path.is_file())
            (config.staging_dir / "saved.webp").write_bytes(b"saved")
            with closing(WorkbenchService(config)):
                self.assertEqual((config.staging_dir / "saved.webp").read_bytes(), b"saved")

    def test_empty_nested_override_cannot_hide_other_retained_files(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            repo, base = create_synthetic_repo(root)
            for case in ("empty", "ancestor", "leaf"):
                with self.subTest(case=case):
                    runtime = root / case
                    nested = runtime / "exports" / "custom" / "packages"
                    config = WorkbenchConfig(repo_root=repo, runtime_dir=runtime, base_commit=base,
                                             export_dir_override=nested, synthetic_demo_mode=True)
                    if case == "empty":
                        with closing(WorkbenchService(config)):
                            self.assertTrue(nested.is_dir())
                        continue
                    nested.mkdir(parents=True)
                    retained = (nested.parent if case == "ancestor" else nested) / "old.zip"
                    retained.write_bytes(b"retained")
                    with self.assertRaises(WorkbenchError) as caught:
                        WorkbenchService(config)
                    self.assertEqual(caught.exception.code, "RUNTIME_DB_MISSING")
                    self.assertFalse(config.db_path.exists())
                    self.assertEqual(retained.read_bytes(), b"retained")

    def test_reject_linked_sqlite_sidecars_before_opening_database(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            repo = root / "repo"
            repo.mkdir()
            original = root / "independent"
            original.write_bytes(b"reserved")
            for index, suffix in enumerate(("-shm", "-wal", "-journal")):
                with self.subTest(suffix=suffix):
                    runtime = root / str(index)
                    runtime.mkdir()
                    config = WorkbenchConfig(repo_root=repo, runtime_dir=runtime, base_commit="c" * 40)
                    config.db_path.touch()
                    (runtime / (config.db_path.name + suffix)).hardlink_to(original)
                    with self.assertRaises(WorkbenchError) as caught:
                        WorkbenchService(config)
                    self.assertEqual(caught.exception.code, "UNSAFE_PATH")
                    self.assertEqual(original.read_bytes(), b"reserved")
                    self.assertFalse(config.staging_dir.exists())

    def test_reopen_drafts_evidence_audit_and_ledger_in_fresh_directory(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            repo, base = create_synthetic_repo(root)
            config = WorkbenchConfig(repo_root=repo, runtime_dir=root / "before", base_commit=base,
                                     default_enabled=True, synthetic_demo_mode=True)
            with closing(WorkbenchService(config)) as service:
                author = service.auth.login_local("contrib_a")
                cars = {car["id"]: car for car in service.list_base_catalog(author)["cars"]}
                submissions = []
                for body in ("sedan", "suv"):
                    car = cars[f"synth-unverified-{body}-2026"]
                    car["keywords"].append("合成恢复演练")
                    submissions.append(service.create_submission(
                        author, kind="edit_car", target_car_id=car["id"], title=body, summary_note="合成",
                        car_payload=car, idempotency_key="create-" + body))
                pending = submissions[1]
                image = service.upload_evidence(
                    author, submission_id=pending["id"], raw_bytes=make_webp_bytes(), caption="合成",
                    category="spec-sheet", expected_version=pending["version"], bound_field_path="price.note",
                    idempotency_key="recovery-image")
                service.submit_submission(author, submission_id=pending["id"],
                                          expected_version=image["submissionVersion"], idempotency_key="send-test")
                preview = service.get_evidence_preview_bytes(author, image["assetId"])
                original = [service.get_submission(author, item["id"]) for item in submissions]
                self.assertEqual([row["status"] for row in original], ["draft", "submitted"])
                service.auth.revoke_session(author.session_id)
                audit = verify_audit_chain(config.db_path, config.anchor_path, hmac_secret=service.hmac_secret)
                self.assertTrue(audit["ok"])
                self.assertGreater(audit["eventCount"], 0)

            # Only the isolated fixture has default paths, no pending jobs and no outside overrides.
            restored = replace(config, runtime_dir=root / "新机器 副本")
            shutil.copytree(config.runtime_dir, restored.runtime_dir,
                            ignore=shutil.ignore_patterns("workbench.sqlite3*", "*.lock"))
            with closing(sqlite3.connect(config.db_path.as_uri() + "?mode=ro", uri=True)) as src, \
                    closing(sqlite3.connect(restored.db_path)) as dest:
                src.backup(dest)
                self.assertEqual(dest.execute("PRAGMA quick_check").fetchall(), [("ok",)])
                self.assertEqual(dest.execute("PRAGMA foreign_key_check").fetchall(), [])

            # Prove the service is not falling back to the old staging directory.
            config.runtime_dir.rename(root / "offline")
            with closing(WorkbenchService(restored)) as recovered:
                self.assertIsNone(recovered.auth.get_session(author.session_id))
                reader = recovered.auth.login_local("contrib_a")
                self.assertEqual([recovered.get_submission(reader, item["id"]) for item in submissions], original)
                self.assertEqual(recovered.get_evidence_preview_bytes(reader, image["assetId"]), preview)
                self.assertEqual(verify_audit_chain(restored.db_path, restored.anchor_path,
                                                    hmac_secret=recovered.hmac_secret), audit)
                with read_conn(restored.db_path) as conn:
                    self.assertEqual(recovered.get_active_base_commit(conn), base)
                    ledger = load_and_verify_ledger(restored.ledger_path, conn, base_commit=base,
                                                    hmac_secret=recovered.hmac_secret)
                    self.assertEqual(ledger["exportCount"], 0)
