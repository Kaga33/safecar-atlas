"""Guard the original manuals and their inclusion in offline backups."""
from hashlib import sha256
from pathlib import Path
import re
import sys
import unittest

ROOT = Path(__file__).resolve().parents[2]
sys.path.append(str(ROOT / "scripts"))
import backup_catalog


class Documentation(unittest.TestCase):
    def test_team_recovery_guide_follows_migrations_and_uses_local_export(self):
        guide = (ROOT / "docs/development/team.md").read_text(encoding="utf-8")
        chapter = guide.split("### 协作列表与恢复演练\n", 1)[1].split("\n### ", 1)[0]
        schemas = (ROOT / "src/workbench").glob("team*Schema.ts")
        migrated = [table for file in schemas for table in
                    re.findall(r"^CREATE TABLE (\w+) ", file.read_text(encoding="utf-8"), re.MULTILINE)]
        rows = [line for line in chapter.splitlines() if line.startswith("|")]
        listed = re.findall(r"`([a-z_]+)`", "\n".join(rows))
        self.assertEqual(len(listed), 10)
        self.assertCountEqual(migrated, listed + ["sessions", "gallery_staging"])
        self.assertIn("`sessions` 和 `gallery_staging` 仅建结构", chapter)
        self.assertIn("scripts/check_team_recovery.py", chapter)
        self.assertIn("$teamTables = @(py -3 -I -B -X utf8 $teamCheck --tables)", chapter)
        self.assertIn('foreach ($table in $teamTables) { $teamArgs += "--table=$table" }', chapter)
        self.assertIn("wrangler d1 export DB --local --no-schema --output=./team-data.sql @teamArgs", chapter)
        self.assertIn("$teamCheck $sourceCopy $restoredCopy", chapter)
        self.assertIn("$teamCheck --check-catalog $catalogHash $sourceCopy", chapter)
        self.assertNotIn("--remote", chapter)

    def test_first_archive_keeps_complete_git_blobs(self):
        # Add later entries above the snapshot. Never regenerate these digests on update.
        snapshots = {
            "docs/HANDOFF-ARCHIVE.md": (
                "docs/HANDOFF.md", "2141505cb37922dfc079afbe8c049dd63b101e92e2697bde6a962155799f8665"),
            "DEVELOPMENT-ARCHIVE.md": (
                "DEVELOPMENT.md", "0dd10c88c822566b9c11d25cb92c8327b859e67302aad7fc875ab39f54f106a5"),
        }
        for path, (source, digest) in snapshots.items():
            with self.subTest(path=path):
                data = (ROOT / path).read_bytes().replace(b"\r\n", b"\n")
                marker = (f"<!-- 2026-12-20 | 3a34594a32d0be7f0909aaad22c3c5afefd50d44:{source}"
                          f" | UTF-8 LF | SHA-256 {digest} -->\n\n").encode()
                self.assertEqual(data.count(marker), 1)
                self.assertEqual(sha256(data.partition(marker)[2]).hexdigest(), digest)

    def test_topics_are_indexed_and_backed_up_by_exact_path(self):
        index = (ROOT / "DEVELOPMENT.md").read_text(encoding="utf-8")
        topics = set(re.findall(r"\]\((docs/development/[a-z-]+\.md)(?:#[^)]*)?\)", index))
        registered = {p for p in backup_catalog.PUBLIC_FILES if p.startswith("docs/development/")}
        self.assertTrue(topics)
        self.assertEqual(topics, registered)
        for path in topics | {"docs/HANDOFF-ARCHIVE.md", "DEVELOPMENT-ARCHIVE.md"}:
            with self.subTest(path=path):
                self.assertTrue((ROOT / path).is_file())
                self.assertTrue(backup_catalog.allowed(path))
        for path in ("docs/development/private.md", "docs/development/team.md.bak",
                     "docs/development/local/team.md", "docs/HANDOFF-ARCHIVE-old.md",
                     "DEVELOPMENT-DRAFT.md", "docs/development/team.MD"):
            with self.subTest(path=path):
                self.assertFalse(backup_catalog.allowed(path))
