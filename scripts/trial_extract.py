"""Serial Stage 06 trials, offline unless explicitly authorized.

Use validate-manifest DIR then run DIR --model NAME --round 1 (and 2).
Each manifest row binds questionId, carId, fieldFamily, originalDigest,
sourceDigest (slices/<sha256>.txt), page, section, kind, credit, market,
modelYear, target, appliesTo and, for domestic scope, versionId and version
(V1 without basisSourceIds). Optional seriesId and basis (V1 link source
without review) permit projection. Offline answers live in
{replay,manual}/<round>/<questionId>.json. Use a private, single-writer
directory per frozen trial. Repeated attempts are additive.
"""
import argparse
from abc import ABC, abstractmethod
import hashlib
from http.client import HTTPException
import json
import os
from pathlib import Path
import re
import stat
import sys
import time
from urllib import error, request
from urllib.parse import urlsplit
from uuid import uuid4

sys.path.insert(0, str(Path(__file__).resolve().parent))
import trial_contract as contract
from trial_contract import load_json_strict, require, safe_text

ROOT = Path(__file__).resolve().parents[1]
BASE_SHA256 = "0234d3ff7ea1e957d54bc013681f7a6d76f4ef12e17898ce82b1e25f32b6a0d6"


def _plain_path(path):
    require(path.is_absolute() and ".." not in path.parts, "absolute external path required")
    if os.name == "nt":
        require(re.fullmatch(r"[a-zA-Z]:", path.drive) and all(
            not re.search(r'[:<>|?*"]|[. ]$', p) and not re.fullmatch(
                r"(?i)(?:con|nul|prn|aux|com\d|lpt\d)(?:\..*)?", p) for p in path.parts[1:]),
            "invalid Windows path")
    for item in [*reversed(path.parents), path]:
        try:
            info = item.lstat()
        except FileNotFoundError:
            continue
        require(not stat.S_ISLNK(info.st_mode) and not (
            getattr(info, "st_file_attributes", 0) & stat.FILE_ATTRIBUTE_REPARSE_POINT),
            "links and reparse points forbidden")
        require(stat.S_ISDIR(info.st_mode) or (
            item == path and stat.S_ISREG(info.st_mode) and info.st_nlink == 1), "unsafe file")
    return path.resolve()


def validate_external_run_dir(run_dir, repo_root=ROOT):
    path = Path(run_dir)
    require(not re.search(r"(?:^|[\\/])\.\.(?:[\\/]|$)", str(run_dir)), "path traversal")
    resolved = _plain_path(path)
    repo = Path(repo_root).resolve()
    require(not resolved.is_relative_to(repo) and not repo.is_relative_to(resolved),
            "run directory must be separate from repository")
    require(not resolved.exists() or resolved.is_dir(), "expected directory")
    return resolved


def external(root, *parts):
    root = validate_external_run_dir(root)
    path = _plain_path(root.joinpath(*parts))
    require(path != root and path.is_relative_to(root), "invalid trial file")
    return path


def digest(data):
    return hashlib.sha256(data).hexdigest()


def encode(obj):
    return json.dumps(obj, ensure_ascii=False, sort_keys=True, separators=(",", ":"), allow_nan=False).encode()


def rows(root, name):
    path = external(root, name)
    if not path.exists():
        return []
    with path.open("rb") as stream:
        return [load_json_strict(line) for line in stream if line.strip()]


def append(root, name, obj):
    with external(root, name).open("ab") as stream:
        stream.write(encode(obj) + b"\n")


def baseline():
    snapshot = load_json_strict((ROOT / "src/data/cars.json").read_bytes())
    require(digest(encode(snapshot)) == BASE_SHA256, "baseline SHA-256 mismatch")
    return {car["id"]: car for car in snapshot["cars"]}


def validate_manifest(run_dir, cars):
    root = validate_external_run_dir(run_dir)
    tasks, ids = {}, set()
    manifest = rows(root, "manifest.jsonl")
    require(manifest, "empty manifest")
    frozen = digest(encode(manifest))
    for task in manifest:
        require(type(task) is dict and {
            "questionId", "carId", "fieldFamily", "originalDigest", "sourceDigest", "page", "section",
            "kind", "credit", "market", "modelYear", "target", "appliesTo"
        } <= task.keys(), "missing manifest fields")
        q = task["questionId"]
        require(isinstance(q, str) and re.fullmatch("[a-zA-Z0-9_-]{1,60}", q)
                and q.casefold() not in ids, "invalid or duplicate question")
        ids.add(q.casefold())
        require(task["carId"] in cars, "car absent from snapshot")
        safe_text(task["fieldFamily"])
        for key in ("sourceDigest", "originalDigest"):
            require(re.fullmatch("[0-9a-f]{64}", task[key]), "invalid digest")
        blob = external(root, "slices", task["sourceDigest"] + ".txt").read_bytes()
        require(blob.strip() and digest(blob) == task["sourceDigest"], "slice mismatch")
        text = blob.decode("utf-8")
        contract.v1._positive(task["page"])
        contract.v1._year(task["modelYear"])
        require(task["kind"] in ("manual", "spec", "notice", "photo", "crash")
                and task["credit"] in ("official", "anonymous", "agency"), "source kind or credit")
        for key in ("section", "region", "market", "factKey"):
            if key in task:
                safe_text(task[key])
        for key in ("header", "row", "column", "legend"):
            if key in task:
                require(isinstance(task[key], str) and task[key].strip() and task[key] in text,
                        "unanchored table context")
        contract.check_def(task["target"], "target")
        report = task["target"].get("reportKey")
        if report:
            require(contract.report_record(cars[task["carId"]], report) is not None, "unknown report")
            safe_text(report)
        if task["appliesTo"] is not None:
            contract.check_def(task["appliesTo"], "subject")
            version = task["version"]
            require("basisSourceIds" not in version, "version basis is local only")
            contract.check_def(dict(version, basisSourceIds=["s-basis"]), "version")
            contract.v1._subject(task["appliesTo"], {task["versionId"]: version})
            for name in version["trims"].values():
                safe_text(name)
            for package in version.get("packages", {}).values():
                safe_text(package["name"])
                contract.v1._refs(package["trimIds"], version["trims"])
        tasks[q] = dict(task, text=text, manifestDigest=frozen)
    return tasks


class AdapterFailure(Exception):
    """Fixed codes only. No transport details, URLs or secrets in diagnostics."""


class Adapter(ABC):
    @abstractmethod
    def extract(self, task, slices):
        """Return response bytes, usage mapping and elapsed milliseconds."""


class OfflineReplayAdapter(Adapter):
    folder = "replay"

    def __init__(self, run_dir, round_no=1):
        self.root = validate_external_run_dir(run_dir)
        self.round_no = round_no

    def extract(self, task, slices):
        start = time.monotonic()
        path = external(self.root, self.folder, str(self.round_no), task["questionId"] + ".json")
        return path.read_bytes(), {}, int((time.monotonic() - start) * 1000)


class ManualImportAdapter(OfflineReplayAdapter):
    folder = "manual"


class _NoRedirect(request.HTTPRedirectHandler):
    def redirect_request(self, *args):
        return None


class NetworkAdapter(Adapter):
    key_variable = "OPENAI_API_KEY"

    def __init__(self, run_dir, model, *, allow_network=False, max_rpm=1, max_rpd=20, endpoint=None,
                 input_per_million=None, output_per_million=None):
        self.root = validate_external_run_dir(run_dir)
        self.model = model
        self.enabled = allow_network is True
        self.max_rpm, self.max_rpd = max_rpm, max_rpd
        self.endpoint = endpoint
        self.rates = (input_per_million, output_per_million)
        require(all(rate is None or (contract.number(rate) and rate >= 0) for rate in self.rates),
                "invalid token prices")

    def reserve(self):
        # Shared by every model, round and restart in this trial. Count failures too.
        now = time.time()
        calls = rows(self.root, "requests.jsonl")
        for limit, seconds, code in ((self.max_rpd, 86400, "RPD"), (self.max_rpm, 60, "RPM")):
            if type(limit) is not int or sum(now - row["time"] < seconds for row in calls) >= limit:
                raise AdapterFailure(code)
        append(self.root, "requests.jsonl", {"time": now})

    def extract(self, task, slices):
        if not self.enabled or task.get("networkApproved") is not True:
            raise AdapterFailure("OFFLINE")
        key = os.environ.get(self.key_variable)
        if not key:
            raise AdapterFailure("NO_KEY")
        prompt = {k: task[k] for k in ("questionId", "target", "appliesTo", "page", "section",
                                        "region", "versionId", "version", "factKey") if k in task}
        prompt["slice"] = slices
        text = contract.DEFAULT_PROMPT_TEMPLATE + "\n" + encode(prompt).decode()
        if key in text or re.search(r"(?i)[a-z]:[\\/]|/(users|home|private|tmp)/|api[_ -]?key|"
                                    r"bearer\s|https?://|\\\\|[\w.-]+@[\w.-]+", text):
            raise AdapterFailure("PRIVATE_INPUT")
        req = self.make_request(text, key)
        self.reserve()
        start = time.monotonic()
        try:
            with request.build_opener(_NoRedirect()).open(req, timeout=30) as reply:
                raw = reply.read()
        except error.HTTPError as exc:
            exc.close()
            raise AdapterFailure("HTTP_" + str(exc.code)) from None
        except TimeoutError:
            raise AdapterFailure("TIMEOUT") from None
        except (OSError, ValueError, HTTPException):
            raise AdapterFailure("NETWORK_FAILURE") from None
        if key.encode() in raw:
            raise AdapterFailure("PRIVATE_OUTPUT")
        try:
            content, usage = self.unpack(load_json_strict(raw))
            raw = content.encode("utf-8")
            if key.encode() in raw or key.encode() in encode(usage):
                raise AdapterFailure("PRIVATE_OUTPUT")
            tokens = usage["tokenUsage"]
            contract.check_def(tokens, "usage")
            if None not in self.rates and None not in (tokens["input"], tokens["output"]):
                usage["estimatedCostUsd"] = (tokens["input"] * self.rates[0]
                                             + tokens["output"] * self.rates[1]) / 1_000_000
        except (ValueError, KeyError, TypeError, IndexError, AttributeError, OverflowError):
            # Preserve the bad wire payload, never treat it as a valid model answer.
            usage = {"wireError": True}
        return raw, usage, int((time.monotonic() - start) * 1000)


class GeminiFreeAdapter(NetworkAdapter):
    key_variable = "GEMINI_API_KEY"

    def make_request(self, text, key):
        require(re.fullmatch("[a-zA-Z0-9._-]+", self.model), "invalid model")
        url = f"https://generativelanguage.googleapis.com/v1beta/models/{self.model}:generateContent"
        payload = {"contents": [{"parts": [{"text": text}]}],
                   "generationConfig": {"responseMimeType": "application/json", "temperature": 0}}
        return request.Request(url, encode(payload), {"Content-Type": "application/json", "x-goog-api-key": key})

    def unpack(self, obj):
        meta = obj.get("usageMetadata", {})
        return obj["candidates"][0]["content"]["parts"][0]["text"], {
            "tokenUsage": dict(input=meta.get("promptTokenCount"), output=meta.get("candidatesTokenCount"),
                               total=meta.get("totalTokenCount"))}


class OpenAICompatAdapter(NetworkAdapter):
    def make_request(self, text, key):
        url = urlsplit(self.endpoint or "")
        require(url.scheme == "https" and url.hostname and not (url.username or url.password or
                url.query or url.fragment) and "@" not in url.netloc, "explicit HTTPS endpoint required")
        payload = {"model": self.model, "messages": [{"role": "user", "content": text}], "temperature": 0}
        return request.Request(self.endpoint, encode(payload), {"Content-Type": "application/json",
                                                               "Authorization": "Bearer " + key})

    def unpack(self, obj):
        meta = obj.get("usage", {})
        return obj["choices"][0]["message"]["content"], {
            "tokenUsage": dict(input=meta.get("prompt_tokens"), output=meta.get("completion_tokens"),
                               total=meta.get("total_tokens"))}


def assemble(task, car, raw, log):
    response = load_json_strict(raw)
    contract.validate_response(response)
    pred = response["prediction"]
    flags, effective, reasons = contract.evaluate_prediction_rules(
        pred, task, conflict_reasons=response["conflictReasons"], car=car)
    profile, reasons = contract.build_stage05_projection(car, effective, task, reasons)
    candidate = {key: log[key] for key in ("candidateId", "carId", "sourceDigest", "modelName",
                                           "promptVersion", "latencyMs", "tokenUsage", "estimatedCostUsd")}
    candidate.update(baseCommit=contract.BASE_COMMIT, prediction=effective,
                     rawSnippet=(effective["locator"] or {}).get("excerpt"), conflictReasons=reasons,
                     safetyProfile=profile)
    contract.validate_candidate(candidate, car)
    return candidate, pred, flags


def run_trial(run_dir, adapter, model_name, round_no=1, question=None):
    root = validate_external_run_dir(run_dir)
    safe_text(model_name)
    require(type(round_no) is int and round_no in (1, 2), "round must be 1 or 2")
    cars = baseline()
    tasks = validate_manifest(root, cars)
    require(question is None or question in tasks, "unknown question")
    previous = rows(root, "usage.jsonl")
    require(all(row["manifestDigest"] == next(iter(tasks.values()))["manifestDigest"] for row in previous),
            "manifest changed")
    external(root, "raw").mkdir(exist_ok=True)
    for q, task in tasks.items():
        if question and question != q:
            continue
        cid = uuid4().hex
        log = {k: task[k] for k in ("questionId", "carId", "fieldFamily", "sourceDigest", "manifestDigest")}
        log.update(candidateId=cid, modelName=model_name, promptVersion=contract.PROMPT_VERSION,
                   round=round_no, tokenUsage=None, estimatedCostUsd=None, actualCostUsd=None)
        start = time.monotonic()
        try:
            raw, usage, elapsed = adapter.extract(task, task["text"])
            log.update(latencyMs=elapsed, rawDigest=digest(raw))
            with external(root, "raw", cid + ".json").open("xb") as stream:
                stream.write(raw)
            require(not usage.get("wireError"), "bad provider response")
            log.update(tokenUsage=usage.get("tokenUsage"), estimatedCostUsd=usage.get("estimatedCostUsd"))
            candidate, pred, flags = assemble(task, cars[task["carId"]], raw, log)
            log.update(status="ok", rawRuleFlags=flags, rawPrediction=pred)
        except (AdapterFailure, OSError, ValueError, TypeError, KeyError, RecursionError) as exc:
            code = str(exc) if isinstance(exc, AdapterFailure) else (
                "IO_FAILURE" if isinstance(exc, OSError) else "INVALID_RESPONSE")
            log.update(status="failed", failure=code, manualRequired=True,
                       latencyMs=int((time.monotonic() - start) * 1000))
            append(root, "usage.jsonl", log)
            return 2
        append(root, "candidates.jsonl", candidate)
        append(root, "usage.jsonl", log)
    return 0


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="action", required=True)
    sub.add_parser("validate-manifest").add_argument("directory")
    run = sub.add_parser("run")
    run.add_argument("directory")
    run.add_argument("--model", required=True)
    run.add_argument("--round", type=int, choices=(1, 2), default=1)
    run.add_argument("--question")
    run.add_argument("--adapter", choices=("manual", "replay", "gemini", "openai"), default="replay")
    run.add_argument("--allow-network", action="store_true")
    run.add_argument("--endpoint")
    run.add_argument("--max-rpm", type=int, default=1)
    run.add_argument("--max-rpd", type=int, default=20)
    run.add_argument("--input-per-million", type=float)
    run.add_argument("--output-per-million", type=float)
    args = parser.parse_args()
    try:
        if args.action == "validate-manifest":
            print(len(validate_manifest(args.directory, baseline())), "questions")
            return 0
        if args.adapter in ("manual", "replay"):
            cls = ManualImportAdapter if args.adapter == "manual" else OfflineReplayAdapter
            adapter = cls(args.directory, args.round)
        else:
            cls = GeminiFreeAdapter if args.adapter == "gemini" else OpenAICompatAdapter
            adapter = cls(args.directory, args.model, allow_network=args.allow_network,
                          endpoint=args.endpoint, max_rpm=args.max_rpm, max_rpd=args.max_rpd,
                          input_per_million=args.input_per_million, output_per_million=args.output_per_million)
        result = run_trial(args.directory, adapter, args.model, args.round, args.question)
        if result:
            print("Stopped. Manual review required. See usage.jsonl.", file=sys.stderr)
        return result
    except (OSError, ValueError, TypeError, KeyError, RecursionError):
        print("Invalid trial input or unsafe path.", file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())
