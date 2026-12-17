"""Synthetic fixtures only. No catalog, credentials, network or filesystem writes."""
import hashlib
import json
from pathlib import Path
import sys
import unittest

sys.path.append(str(Path(__file__).resolve().parents[1]))
import version_catalog as rules


HOSTS = frozenset({"www.example.com"})
CARS = {key: {"record": {"brand": brand}, "sha256": key * 64}
        for key, brand in (("a", "甲"), ("b", "甲"), ("c", "乙"))}
BASE = {"commit": "d" * 40, "jsonSha256": "e" * 64, "cars": CARS}
URL = "https://www.example.com/model"
ROW = dict(carId="a", seriesId="a", seriesName="合成车系", versionId="v_" + "1" * 24,
           market="CN", modelYear=2025, generation="unknown", power="REEV", trim="A 版",
           sourceIds=[URL], revision=1)
SECOND = dict(ROW, versionId="v_" + "2" * 24, carId="b", power="BEV", modelYear=2026)


def dump(value):
    return json.dumps(value, sort_keys=True, ensure_ascii=False, separators=(",", ":")).encode()


def catalog(*rows, **extra):
    return dump({"schema": rules.SCHEMA, "revision": sum(r["revision"] for r in rows),
                 "mappings": rows, **extra})


def candidate_mapping(row):
    return {k: v for k, v in row.items() if k != "revision"}


def candidate(row, **extra):
    data = {"schema": "SafeCarVersionV1", "mappingRevision": 7, "baseCommit": BASE["commit"],
            "catalogSha256": BASE["jsonSha256"], "carSha256": CARS[row["carId"]]["sha256"],
            "mapping": candidate_mapping(row), "changes": {}, **extra}
    return dump(dict(data, sha256=hashlib.sha256(dump(data)).hexdigest()))


def check(old, new, package):
    return rules.review_binding(BASE, old, new, package, HOSTS)


class VersionCatalogTests(unittest.TestCase):
    def test_first_and_linked_addition(self):
        first = check(None, catalog(ROW), candidate(ROW))
        self.assertIsNone(first["previousSha256"])
        self.assertEqual((first["operation"], first["previousRevision"], first["revision"]), ("add", 0, 1))
        self.assertEqual(first["mappingRevision"], 7)
        self.assertNotIn("mapping", first)
        other = check(catalog(ROW), catalog(ROW, SECOND), candidate(SECOND))
        self.assertEqual(other["carId"], "b")
        self.assertEqual(other["catalogRevision"], 2)
        self.assertEqual(first["proposedSha256"], other["previousSha256"])
        self.assertNotEqual(other["proposedSha256"],
                            check(catalog(ROW), catalog(ROW, SECOND) + b"\n", candidate(SECOND))["proposedSha256"])

    def test_frozen_review_drift(self):
        old, new, package = catalog(ROW), catalog(ROW, SECOND), candidate(SECOND)
        record = check(old, new, package)
        frozen = dump(record)
        rules.check_review_drift(frozen, BASE, old, new, package, HOSTS)
        for args in ((frozen, BASE, old, new, candidate(SECOND, mappingRevision=8)),
                     (frozen, BASE, old + b" ", new, package), (frozen, BASE, old, new + b" ", package),
                     (dump(dict(record, revision=True)), BASE, old, new, package),
                     (dump(dict(record, approved=True)), BASE, old, new, package),
                     (frozen, dict(BASE, commit="1"*40), old, new, candidate(SECOND, baseCommit="1"*40))):
            with self.assertRaisesRegex(ValueError, "binding changed"):
                rules.check_review_drift(*args, HOSTS)

    def test_source_correction_and_fill(self):
        for delta in (dict(sourceIds=[URL + "/new"]), dict(generation=2)):
            changed = dict(ROW, revision=2, **delta)
            binding = check(catalog(ROW, SECOND), catalog(changed, SECOND), candidate(changed))
            self.assertEqual((binding["previousRevision"], binding["operation"]), (1, "correct"))

    def test_envelope_and_numeric_types(self):
        raw = catalog(ROW)
        for bad in (None, b"", b"\xff", b"[]", b"null", raw + raw, raw.replace(b'{"mappings"', b'{"revision":1,"mappings"'),
                    raw.replace(b"2025", b"NaN"), raw.replace(b"2025", b"Infinity"), raw.replace(b"2025", b"1e500"),
                    catalog(), catalog(ROW, schema="SafeCarVersionV1"), catalog(ROW, revision=True),
                    catalog(ROW, revision=2), catalog(ROW, reviewer="private")):
            with self.subTest(bad=str(bad)[:45]), self.assertRaises(ValueError):
                rules.read_catalog(bad, CARS, HOSTS)

    def test_closed_fields(self):
        for delta in (dict(revision=True), dict(modelYear=False), dict(generation=True), dict(generation=1.0),
                      dict(generation=2**53), dict(modelYear=999), dict(generation=0), dict(power="EREV"),
                      dict(power="unknown", trim=None, modelYear="unknown"), dict(trim=" "), dict(market="US"),
                      dict(carId="missing"), dict(seriesId="missing"), dict(versionId="a"), dict(seriesName="\n"),
                      *({field: []} for field in ("safetyProfile", "crashTests", "images", "verificationStatus",
                                                  "price", "keywords", "contributors", "note", "authorId"))):
            with self.subTest(delta=delta), self.assertRaises(ValueError):
                rules.read_catalog(catalog(dict(ROW, **delta)), CARS, HOSTS)

    def test_binding_and_series_integrity(self):
        for rows in ((ROW, ROW), (SECOND,), (SECOND, ROW), (ROW, dict(SECOND, carId="c")),
                     (ROW, dict(SECOND, seriesName="另一车系")), (dict(ROW, seriesId="b"), SECOND),
                     (ROW, dict(SECOND, carId="a", seriesId="b")),
                     (ROW, dict(SECOND, power="REEV", modelYear=2025, trim="ａ  版"))):
            with self.subTest(rows=rows), self.assertRaises(ValueError):
                rules.read_catalog(catalog(*rows), CARS, HOSTS)

    def test_exact_source(self):
        for sources in ([], [URL, URL], ["https://www.example.com/"], ["http://www.example.com/info"],
                        ["https://www.example.com/%20"], ["https://www.example.com/%20/%20"],
                        [URL + "#"], [URL + "?"], [URL + "/%2e%2e"], [URL + "/%252e%252e"],
                        ["https://www.example.com.invalid/info"], ["https://user@www.example.com/info"],
                        ["https://www.example.com:8443/info"], [None]):
            with self.subTest(sources=sources), self.assertRaises(ValueError):
                rules.read_catalog(catalog(dict(ROW, sourceIds=sources)), CARS, HOSTS)

    def test_package_scope(self):
        for delta in (dict(mappingRevision=False), dict(mappingRevision=0), dict(catalogSha256="a"*64),
                      dict(carSha256="b"*64), dict(baseCommit="b"*40), dict(changes={"keywords": ["测试"]}),
                      dict(changes={"price": {"msrpMin": 0}}), dict(author="private"),
                      dict(mapping={**candidate_mapping(ROW), "generation": True})):
            with self.subTest(delta=delta), self.assertRaises(ValueError):
                check(None, catalog(ROW), candidate(ROW, **delta))
        with self.assertRaises(ValueError):
            check(None, catalog(ROW), candidate(ROW).replace(b"2025", b"2024"))
        with self.assertRaises(ValueError):
            check(None, catalog(dict(ROW, generation=1)), candidate(dict(ROW, generation=True)))

    def test_no_deletion_no_bulk_change_no_revision_replay(self):
        old = catalog(ROW, SECOND)
        edited = dict(ROW, generation=1, revision=2)
        for proposed in (None, old, catalog(edited), catalog(dict(edited, revision=3)),
                         catalog(edited, dict(SECOND, revision=2, trim="B")),
                         catalog(dict(ROW, revision=2), SECOND), catalog(edited, SECOND, revision=5)):
            with self.subTest(proposed=proposed), self.assertRaises(ValueError):
                check(old, proposed, candidate(edited))
        with self.assertRaises(ValueError):
            check(b"", catalog(ROW), candidate(ROW))

    def test_cannot_repurpose_id(self):
        for delta in (dict(modelYear=2026), dict(trim=None), dict(power="BEV"), dict(seriesName="重命名"),
                      dict(carId="b", seriesId="b"), dict(revision=2)):
            row = {**ROW, "revision": 2, **delta}
            with self.subTest(delta=delta), self.assertRaises(ValueError):
                check(catalog(ROW), catalog(row), candidate(row))
