"""Read-only version targets and private report tips. Never construct a catalog patch."""
from __future__ import annotations

from typing import Any

from .errors import WorkbenchError


def _text(value: Any) -> bool:
    return isinstance(value, str) and bool(value) and value == value.strip() and value.isprintable()


def version_targets(car: dict, mappings: tuple[dict, ...] = (), source_ids: frozenset[str] = frozenset()) -> list[dict]:
    """Only server-owned mappings with evidence from this car may replace its legacy target."""
    if not mappings:
        return [{"versionId": car["id"], "generation": "unknown", "modelYear": "unknown",
                 "power": {"ice": "ICE", "ev": "BEV", "hybrid": "unknown"}[car["energyType"]],
                 "market": "unknown", "trim": None}]
    fields = {"carId", "seriesId", "seriesName", "versionId", "market", "modelYear", "generation",
              "power", "trim", "sourceIds"}
    result = []
    seen = set()
    for row in mappings:
        if not isinstance(row, dict) or set(row) != fields:
            raise WorkbenchError(400, "VALIDATION_ERROR", "Invalid version fields")
        year, generation, sources = row["modelYear"], row["generation"], row["sourceIds"]
        if (row["carId"] != car["id"] or row["market"] != "CN"
                or not all(_text(row[k]) for k in ("seriesId", "seriesName", "versionId"))
                or any(row[k] != mappings[0][k] for k in ("seriesId", "seriesName"))
                or row["versionId"] in seen
                or (year != "unknown" and not (type(year) is int and 1000 <= year <= 9999))
                or (generation != "unknown" and not (type(generation) is int and 1 <= generation < 2**53))
                or row["power"] not in ("ICE", "HEV", "PHEV", "REEV", "EREV", "BEV", "unknown")
                or (row["trim"] is not None and not _text(row["trim"]))
                or not isinstance(sources, list) or not sources
                or not all(_text(s) and s in source_ids for s in sources)):
            raise WorkbenchError(400, "VALIDATION_ERROR", "Invalid version or evidence binding")
        seen.add(row["versionId"])
        target = {key: row[key] for key in ("versionId", "generation", "modelYear", "market", "trim", "power")}
        if target["power"] == "EREV":
            target["power"] = "REEV"
        result.append(target)
    return result


def validate_lead(body: dict, car: dict, guard: Any) -> None:
    fields = {"baseCommit", "carId", "versionId", "agency", "kind", "reportUrl", "note"}
    if (set(body) != fields or not all(_text(body[k]) for k in fields - {"note"})
            or not isinstance(body["note"], str) or not 1 <= len(body["note"]) <= 1000
            or not _text(body["note"].replace("\n", " ")) or body["note"] != body["note"].strip()
            or body["carId"] != car["id"]
            or not _text(body["versionId"])
            or body["kind"] not in ("new", "correction", "historical")
            or body["agency"] not in guard.REPORT_PATHS or len(body["reportUrl"]) > 1024):
        raise WorkbenchError(400, "VALIDATION_ERROR", "Invalid report lead or version")
    try:
        key = guard.report_key(body)
    except ValueError:
        key = ""
    if not key or key.startswith(body["agency"] + ":url:"):
        raise WorkbenchError(400, "VALIDATION_ERROR", "Expected an official report URL for this agency")
