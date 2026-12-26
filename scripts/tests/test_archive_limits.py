"""Use small ordinary fixtures to check archiving, import and directory policies."""
import os
from pathlib import Path, PureWindowsPath
import sys
import tempfile
import unittest
from unittest.mock import patch
import zipfile

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "scripts"))
import backup_catalog as backup
from external_paths import _check_windows_path, external_path
import import_survey_csv as survey
import prepare_team_gallery as gallery


class ArchiveLimits(unittest.TestCase):
    def setUp(self):
        work = tempfile.TemporaryDirectory()
        self.addCleanup(work.cleanup)
        self.root = Path(work.name)
        self.archive = self.root / "source.zip"
        self.dest = self.root / "output"

    def test_allowed_archives_use_only_bounded_reads_and_exact_bytes(self):
        trusted = {"README.md": b"data" * 40000, "AGENTS.md": b""}
        for method in (zipfile.ZIP_STORED, zipfile.ZIP_DEFLATED):
            with self.subTest(method=method):
                with zipfile.ZipFile(self.archive, "w", compression=method) as z:
                    for name, body in trusted.items():
                        z.writestr(name, body)
                dest = self.dest / str(method)
                read = zipfile.ZipExtFile.read

                def bounded(file, n=-1):
                    self.assertTrue(0 < n <= 65536)
                    return read(file, n)

                with patch.object(zipfile.ZipExtFile, "read", bounded):
                    backup.extract(self.archive, dest, trusted)
                self.assertEqual({name: (dest / name).read_bytes() for name in trusted}, trusted)

    def test_other_methods_are_rejected_before_opening_files_or_directories(self):
        for method in (zipfile.ZIP_BZIP2, zipfile.ZIP_LZMA):
            with self.subTest(method=method):
                with zipfile.ZipFile(self.archive, "w", compression=method) as z:
                    z.writestr("README.md", b"sample")
                    z.writestr("images/", b"")
                with patch.object(zipfile.ZipFile, "open", side_effect=AssertionError("unexpected read")):
                    with self.assertRaisesRegex(ValueError, "invalid archive member"):
                        backup.extract(self.archive, self.dest, {"README.md": b"sample"})
                    report = survey.extract_or_scan_attachments([self.archive], self.dest)
                self.assertEqual(len(report["securityIssues"]), 2)
                self.assertEqual(report["files"], [])
                self.assertFalse(self.dest.exists())

    def test_container_limit_is_based_on_trusted_source(self):
        self.archive.write_bytes(b"x" * (2 * backup.CHUNK))
        with self.assertRaisesRegex(ValueError, "trusted size"):
            backup.archive_digest(self.archive, {"README.md": b"sample"})

    def test_paths_reject_other_checkouts_ancestors_and_shared_files(self):
        repo = self.root / "repo"
        repo.mkdir()
        other = self.root / "other"
        other.mkdir()
        (other / ".git").touch()
        self.archive.touch()
        alias = self.root / "alias"
        os.link(self.archive, alias)
        for path in (repo, self.root, repo / "inside", other / "new", alias, Path("//remote/share")):
            with self.subTest(path=path), self.assertRaises(ValueError):
                external_path(path, repo)
        with self.assertRaises(ValueError):
            gallery.prepare(alias, self.dest, root=repo)
        with self.assertRaises(ValueError):
            backup.rehearse(other, "unused")
        self.assertFalse(self.dest.exists())

    def test_device_names_rejected_before_path_inspection(self):
        root = PureWindowsPath("C:/offline")
        for name in ("input.csv", "COM10", "contacts/合成资料.txt"):
            _check_windows_path(root / name)
        for name in ("aux.csv", "COM1", "nul.txt", "conin$", "input\x01.txt", "LPT²/file.txt", "name."):
            with self.subTest(name=name), patch.object(Path, "lstat") as inspect:
                with self.assertRaisesRegex(ValueError, "普通路径"):
                    _check_windows_path(root / name)
                if os.name == "nt":
                    with self.assertRaisesRegex(ValueError, "普通路径"):
                        external_path(self.root / name, ROOT)
                inspect.assert_not_called()

    def test_output_inspection_error_stops_before_writing(self):
        with patch.object(Path, "lstat", side_effect=PermissionError()):
            with self.assertRaises(survey.StateFileError):
                survey._validate_output_directory(self.dest, survey.StateFileError)
        with patch.object(os, "lstat", side_effect=PermissionError()):
            self.assertTrue(survey._is_reparse_or_symlink(self.dest))
        self.assertFalse(self.dest.exists())

    def test_parent_steps_cannot_hide_a_link(self):
        sibling = self.root / "remote-copy"
        sibling.mkdir()
        marker = self.root / "link"
        real = Path.lstat

        def redirected(path):
            if path == marker:
                return os.stat_result((0o120777,) + (0,) * 9)
            return real(path)

        with patch.object(Path, "lstat", redirected):
            with self.assertRaisesRegex(survey.StateFileError, "符号链接"):
                survey._validate_output_directory(marker / ".." / "new", survey.StateFileError)
        self.assertFalse((self.root / "new").exists())
