"""Offline review only. All input documents and assets are synthetic."""

import base64
from copy import deepcopy
import importlib.util
import io
import json
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

sys.path.append(str(Path(__file__).resolve().parents[1]))
import prepare_team_gallery as images


class GalleryReview(unittest.TestCase):
    def setUp(self):
        self.item = {"url": "/images/evidence/car-a/original.webp", "category": "other",
                     "source": "@示例", "caption": "原说明"}
        self.keep = dict(self.item, url="/images/evidence/car-a/next.webp")
        self.catalog = json.dumps({"cars": [{"id": "car-a", "evidenceImages": [self.item, self.keep]},
                                            {"id": "car-b"}]}).encode()
        self.proposal = {"original": self.item["url"], "category": "seatbelt",
                         "source": self.item["source"], "caption": "修订图注"}
        self.doc = {"schema": "SafeCarGalleryReviewV1", "catalogSha256": images.digest(self.catalog),
                    "target": "car-a", "kind": "edit_car", "proposals": [self.proposal]}

    def test_retains_unedited_photos_and_original_credits(self):
        before = deepcopy(self.doc)
        review, files = images.checklist(self.doc, self.catalog)
        self.assertEqual(files, {})
        self.assertEqual(review["changed"], [self.item["url"]])
        self.assertEqual(review["evidenceImages"],
                         [dict(self.item, caption="修订图注", category="seatbelt"), self.keep])
        self.assertEqual(before, self.doc)

    def test_rejects_invalid_package_type_and_target(self):
        for patch_ in [{"kind": "report"}, {"target": "car-b"}, {"target": "car-a/../car-b"},
                       {"schema": "SafeCarTeamReviewV1"}, {"catalogSha256": "a" * 64},
                       {"author": "editor"}, {"proposals": []}, {"proposals": [self.proposal] * 2},
                       {"proposals": [None]}, {"target": False}]:
            with self.subTest(change=patch_), self.assertRaises(ValueError):
                images.checklist({**self.doc, **patch_}, self.catalog)
        with self.assertRaises(ValueError):
            images.checklist(self.doc, self.catalog, "car-other")

    def test_caption_keeps_internal_lines_in_review(self):
        for caption in ("第一行\n第二行\n第三行", "第一行\r\n第二行", "甲\n" + "图" * 178, "甲\u2028乙\u2029丙"):
            with self.subTest(caption=caption):
                doc = dict(self.doc, proposals=[dict(self.proposal, caption=caption)])
                review, _ = images.checklist(doc, self.catalog)
                self.assertEqual(review["evidenceImages"][0]["caption"], caption)

    def test_rejects_proof_contact_paths_and_changed_credit(self):
        for patch_ in [{"usage": "proof"}, {"source": "替代署名"}, {"original": "/images/evidence/car-b/original.webp"},
                       {"category": "unrecognized"}, {"category": {}}, {"original": "https://example.com/file"},
                       {"category": "other", "caption": "原说明"}, {"original": self.item["url"] + "?cache=0"},
                       {"caption": "photo@invalid.test"}, {"caption": "1 1111 111111"}, {"caption": "x\u202ey"},
                       {"caption": "x\ty"}, {"caption": "x\ry"}, {"caption": " \n "},
                       {"caption": "123 45\r\n67-8901"}, {"caption": "htt \n ps:"}, {"caption": "ww\nw."},
                       {"caption": "１２３４５\n６７８９０１"}, {"caption": "12345\n\u00a0678901"}, {"caption": "甲\n\t乙"},
                       {"caption": "C:\n\\tmp"}, {"caption": "/\n/"}, {"caption": "甲\n＠乙"},
                       {"caption": "甲\n" + "图" * 179}, {"caption": "图" * 181}, {"caption": "😀" * 91}]:
            with self.subTest(change=patch_), self.assertRaises(ValueError):
                images.checklist(dict(self.doc, proposals=[{**self.proposal, **patch_}]), self.catalog)

    def test_rejects_non_json_and_oversize(self):
        for data in [b'{"a":1,"a":2}', b'{"a":NaN}', b'Infinity', b'', b'x' * (images.MAX_PACKAGE + 1)]:
            with self.assertRaises(ValueError):
                images.parse(data)

    def test_review_package_respects_restricted_sources_and_legacy_credits(self):
        def read(source):
            row = dict(self.upload(b"jpeg"), source=source)
            return images.checklist(dict(self.doc, proposals=[row]), self.catalog)
        with patch.object(images, "encoded_photo", return_value=b"jpeg") as decode, \
                patch.object(images, "webp", return_value=b"decoded"):
            for source in ("网络资料，授权情况不确定 · 作品", "仅供内部核对", "来源\n说明",
                           "仅供核对 · 本人拍摄或制作，同意本站免费展示",
                           "已获得权利人授权", "来自允许转载的公开资料 · ？",
                           "已获得权利人授权 · 仅供内部核对"):
                with self.subTest(source=source), self.assertRaises(ValueError):
                    read(source)
            decode.assert_not_called()
            for source in ("旧版署名", "本人拍摄或制作，同意本站免费展示",
                           "已获得权利人授权 · 合成作品", "来自允许转载的公开资料 · 合成报告"):
                with self.subTest(source=source):
                    result, _ = read(source)
                    self.assertEqual(result["evidenceImages"][-1]["source"], source)

    def test_offline_output_must_be_new_and_outside_checkout(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp) / "repo"
            folder = root / "src/data"
            folder.mkdir(parents=True)
            (folder / "cars.json").write_bytes(self.catalog)
            source, output = Path(tmp) / "input.json", Path(tmp) / "review"
            content = json.dumps(self.doc).encode()
            source.write_bytes(content)
            with patch.object(images.subprocess, "check_output", return_value=self.catalog):
                for path in [folder / "new", root, source, output / "nested", root / ".." / root.name / "inside"]:
                    with self.assertRaises(ValueError):
                        images.prepare(source, path, root=root)
                sibling = root / ".."
                self.assertEqual(images.prepare(sibling / source.name, sibling / output.name, root=root), (1, 0))
                self.assertTrue((output / "REVIEW.json").is_file())
                with self.assertRaises(ValueError):
                    images.prepare(source, output, root=root)
                (folder / "cars.json").write_bytes(self.catalog + b"\n")
                with self.assertRaises(ValueError):
                    images.prepare(source, output.with_name("changed"), root=root)
            self.assertEqual(source.read_bytes(), content)

    @staticmethod
    def upload(content):
        return {"jpeg": base64.b64encode(content).decode("ascii"), "sha256": images.digest(content),
                "category": "other", "caption": "演练图片", "source": "合成样本"}

    def test_rejects_bad_binary_before_using_decoder(self):
        row = self.upload(b"not a photo")
        for bad in [row, dict(row, sha256="0" * 64), dict(row, jpeg="*"),
                    self.upload(b"\xff\xd8\xff\xe1\x00\x04ab\xff\xd9"),
                    self.upload(b"\xff\xd8\xff\xc0\x00\x03\xff\xd9"),
                    self.upload(b"x" * (images.MAX_FILE + 1))]:
            with self.assertRaises(ValueError):
                images.encoded_photo(bad)

    def test_new_car_requires_unique_id_and_omits_private_id(self):
        package = dict(self.doc, kind="new_car", target="car-" + "a" * 32,
                       proposals=[self.upload(b"jpeg")])
        with patch.object(images, "encoded_photo", return_value=b"jpeg"), \
                patch.object(images, "webp", return_value=b"decoded"):
            for name in [None, "..", "NUL", "con", "car-a", package["target"], "bad/../path"]:
                with self.assertRaises(ValueError):
                    images.checklist(package, self.catalog, name)
            report, assets = images.checklist(package, self.catalog, "new-id")
            self.assertNotIn(package["target"], str(report))
            self.assertEqual(len(assets), 1)
            self.assertTrue(report["changed"][0].startswith("/images/evidence/new-id/"))
            with self.assertRaises(ValueError):
                images.checklist(dict(package, proposals=package["proposals"] * 2), self.catalog, "new-id")

    if importlib.util.find_spec("PIL"):
        def test_pixel_round_trip_and_reject_app_blocks_and_trailer(self):
            from PIL import Image
            stream = io.BytesIO()
            Image.new("RGB", (32, 16), "gray").save(stream, "JPEG", quality=80)
            original = stream.getvalue()
            with self.assertRaises(ValueError):
                images.encoded_photo(self.upload(original))
            stripped = original[:2] + original[4 + int.from_bytes(original[4:6], "big"):]
            with self.assertRaises(ValueError):
                images.encoded_photo(self.upload(stripped + b"test\xff\xd9"))
            report, assets = images.checklist(dict(self.doc, proposals=[self.upload(stripped)]), self.catalog)
            name = next(iter(assets))
            self.assertEqual(images.digest(assets[name]), report["assets"][name])
            with Image.open(io.BytesIO(assets[name])) as result:
                self.assertEqual(result.format, "WEBP")
                self.assertEqual(result.size, (32, 16))
                self.assertFalse(result.getexif())
