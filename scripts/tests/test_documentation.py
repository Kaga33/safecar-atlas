"""Guard documentation index consistency, links, and offline backup allowlist."""
from pathlib import Path
import re
import sys
import unittest

ROOT = Path(__file__).resolve().parents[2]
sys.path.append(str(ROOT / "scripts"))
import backup_catalog


class Documentation(unittest.TestCase):
    def test_site_brand_backup_is_limited_to_public_files(self):
        for path in (
            "src/brand/book-car.svg", "public/favicon.svg", "public/favicon.ico", "public/404.html",
            "public/apple-touch-icon.png", "public/site.webmanifest",
            "public/brand/ajian.png", "public/brand/ajian-120.png",
            "public/brand/icon-192.png", "public/brand/icon-512.png",
        ):
            with self.subTest(path=path):
                self.assertTrue((ROOT / path).is_file())
                self.assertTrue(backup_catalog.allowed(path))
        for path in ("src/brand/draft.svg", "public/brand/raw.png", "public/favicon.svg.bak", "public/404.html.bak",
                     "public/brand/private/ajian.png", "public/site-preview.webmanifest"):
            with self.subTest(path=path):
                self.assertFalse(backup_catalog.allowed(path))

    def test_team_recovery_guide_follows_migrations_and_uses_local_export(self):
        guide = (ROOT / "docs/development/team.md").read_text(encoding="utf-8")
        chapter = guide.split("### 协作列表与恢复演练\n", 1)[1].split("\n### ", 1)[0]
        schemas = (ROOT / "src/workbench").glob("team*Schema.ts")
        migrated = [table for file in schemas for table in
                    re.findall(r"^CREATE TABLE (\w+) ", file.read_text(encoding="utf-8"), re.MULTILINE)]
        rows = [line for line in chapter.splitlines() if line.startswith("|")]
        listed = re.findall(r"`([a-z_]+)`", "\n".join(rows))
        self.assertEqual(len(listed), 11)
        self.assertIn("$teamTables.Count -ne 11", chapter)
        self.assertCountEqual(migrated, listed + ["sessions", "gallery_staging"])
        self.assertIn("`sessions` 和 `gallery_staging` 仅建结构", chapter)
        self.assertIn("scripts/check_team_recovery.py", chapter)
        self.assertIn("$teamTables = @(py -3 -I -B -X utf8 $teamCheck --tables)", chapter)
        self.assertIn('foreach ($table in $teamTables) { $teamArgs += "--table=$table" }', chapter)
        self.assertIn("wrangler d1 export DB --local --no-schema --output=./team-data.sql @teamArgs", chapter)
        self.assertIn("$teamCheck $sourceCopy $restoredCopy", chapter)
        self.assertIn("$teamCheck --check-catalog $catalogHash $sourceCopy", chapter)
        self.assertNotIn("--remote", chapter)

    def test_topics_are_indexed_and_allowed_by_safe_regex(self):
        index = (ROOT / "DEVELOPMENT.md").read_text(encoding="utf-8")
        topics = set(re.findall(r"\]\((docs/development/[a-z0-9-]+\.md)(?:#[^)]*)?\)", index))
        on_disk = {p.relative_to(ROOT).as_posix() for p in (ROOT / "docs/development").glob("*.md")}
        self.assertTrue(topics)
        self.assertEqual(topics, on_disk)
        for path in topics | {"docs/HANDOFF-ARCHIVE.md", "DEVELOPMENT-ARCHIVE.md"}:
            with self.subTest(path=path):
                self.assertTrue((ROOT / path).is_file())
                self.assertTrue(backup_catalog.allowed(path))
        self.assertTrue(backup_catalog.allowed("docs/development/new-topic-01.md"))
        for path in (
            "docs/development/team.md.bak",
            "docs/development/local/team.md",
            "docs/development/team.MD",
            "docs/development/Upper.md",
            "docs/development/bad name.md",
            "docs/HANDOFF-ARCHIVE-old.md",
            "DEVELOPMENT-DRAFT.md",
            "CLAUDE.md",
        ):
            with self.subTest(path=path):
                self.assertFalse(backup_catalog.allowed(path))

    def test_core_doc_relative_links_exist(self):
        link_re = re.compile(r"\]\((?!https?://|mailto:|#)([^)\s#]+)")
        for rel in ("AGENTS.md", "DEVELOPMENT.md", "README.md", "docs/HANDOFF.md"):
            doc = ROOT / rel
            text = doc.read_text(encoding="utf-8")
            for target in link_re.findall(text):
                with self.subTest(doc=rel, target=target):
                    resolved = (doc.parent / target).resolve()
                    self.assertTrue(resolved.is_relative_to(ROOT.resolve()))
                    self.assertTrue(resolved.exists())
