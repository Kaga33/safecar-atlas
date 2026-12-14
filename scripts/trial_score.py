"""Offline adjudication. Run review DIR before filling judgments.jsonl, then score DIR.

blind/gold.jsonl: questionId, sourceDigest, answerable, scopeKnown (booleans),
optional disputed. Mark unseen retest tasks in manifest with unseen: true.
judgments.jsonl: candidateId, falsePositive, supported, scopeCorrect, valueCorrect,
reasonCorrect, privacyOk (booleans), seconds, manualMinutes, assistedMinutes.
Adjudicate the original response. Times are incremental per request including
queue/preparation/correction, manualMinutes once per question. Reconcile
actualCostUsd per request in usage.jsonl. Null means unconfirmed.
"""
import argparse
from collections import defaultdict
from html import escape
import json
from pathlib import Path
import re
import sys

sys.path.insert(0, str(Path(__file__).resolve().parent))
import trial_extract as trial
from trial_contract import definite, norm_scope, number, require

WAIT = "PENDING_DATA"
FAIL = "NO_GO"
PASS = "GO"


def _index(rows, key):
    result = {}
    for row in rows:
        require(row[key] not in result, "duplicate row")
        result[row[key]] = row
    return result


def _records(root, tasks, cars):
    """Match immutable evidence before accepting any edited timing or billing data."""
    candidates = _index(trial.rows(root, "candidates.jsonl"), "candidateId")
    usage = _index(trial.rows(root, "usage.jsonl"), "candidateId")
    for cid, log in usage.items():
        require(re.fullmatch("[a-f0-9]{32}", cid), "invalid run identity")
        task = tasks[log["questionId"]]
        require(all(log[k] == task[k] for k in ("manifestDigest", "sourceDigest", "carId", "fieldFamily"))
                and type(log["round"]) is int and log["round"] in (1, 2), "trial mismatch")
        if log["status"] == "failed":
            require(cid not in candidates, "failure with candidate")
            yield task, log, None
            continue
        require(log["status"] == "ok", "invalid request status")
        raw = trial.external(root, "raw", cid + ".json").read_bytes()
        require(trial.digest(raw) == log["rawDigest"], "raw response changed")
        candidate, pred, flags = trial.assemble(task, cars[task["carId"]], raw, log)
        require(trial.encode(candidate) == trial.encode(candidates.pop(cid))
                and trial.encode(pred) == trial.encode(log["rawPrediction"])
                and flags == log["rawRuleFlags"], "candidate changed")
        yield task, log, candidate
    require(not candidates, "orphan candidate")


def _display(value):
    return escape(json.dumps(value, ensure_ascii=False, indent=2), quote=True)


def generate_review_sheets(run_dir):
    root = trial.validate_external_run_dir(run_dir)
    cars = trial.baseline()
    tasks = trial.validate_manifest(root, cars)
    html = ["""<!doctype html><html lang="zh"><meta charset="utf-8">
<meta http-equiv="Content-Security-Policy" content="default-src 'none'; style-src 'unsafe-inline'">
<title>阶段 06 · 匿名审阅</title>
<style>body{font:16px/1.5 sans-serif;color:#142734;margin:2em}
article{display:grid;grid-template-columns:1fr 1fr;border-top:2px solid #165984;break-inside:avoid}
section{min-width:0;padding:1em}section+section{background:#edf4f8}
pre{white-space:pre-wrap;overflow-wrap:anywhere;font:inherit}summary{cursor:pointer}</style>
<h1>原件与预测核对</h1><p>打开原件开始计时。纯人工对照请保持右栏折叠。</p>"""]
    md = ["# 原件与预测核对", "打开原件开始计时。纯人工对照请遮住预测栏。"]
    for task, log, candidate in _records(root, tasks, cars):
        context = {k: task[k] for k in ("questionId", "page", "section", "region", "header", "row",
                                        "column", "legend", "market", "modelYear", "appliesTo", "target")
                   if k in task}
        source = _display(context) + "\n" + escape(task["text"], quote=True)
        result = _display({"编号": log["candidateId"], "轮次": log["round"],
                           "原答": log.get("rawPrediction"), "规则告警": log.get("rawRuleFlags"),
                           "退回或隔离原因": candidate["conflictReasons"] if candidate else log["failure"]})
        timing = "定位 ____ 秒　原文支持 □　值正确 □　范围正确 □　合理退回 □　误判及改正 ____　总计 ____ 分钟"
        html.append(f"<article><section><h2>原件切片</h2><pre>{source}</pre></section>"
                    f"<section><details><summary>展开原始预测</summary><pre>{result}</pre></details>"
                    f"<p>{timing}</p></section></article>")
        md.append(f"## 原件切片\n\n<pre>{source}</pre>\n\n### 原始预测\n\n<pre>{result}</pre>\n\n{timing}")
    trial.external(root, "review.html").write_text("\n".join(html + ["</html>"]), encoding="utf-8")
    trial.external(root, "review.md").write_text("\n\n".join(md), encoding="utf-8")


def _identity(task):
    target = task["target"]
    # Shared sample facts count once. Domestic comparisons remain car-specific.
    if "reportKey" in target and target["fieldKey"] != "crashTests.domesticDiffNote":
        return (target["reportKey"], target["fieldKey"], task.get("factKey", "sample"))
    return (task["carId"], task.get("sourceDigest"), trial.encode(target),
            trial.encode(norm_scope(task["appliesTo"])), task.get("factKey"))


def _source(task):
    return task["target"].get("reportKey", task["originalDigest"])


def _metric(n, d):
    return {"numerator": n, "denominator": d, "rate": n / d if d else None}


def _valid(value):
    return number(value) and value >= 0


def _worst(statuses):
    return FAIL if FAIL in statuses else WAIT if WAIT in statuses or not statuses else PASS


def _round(tasks, records, gold, judgments, blind_coverage):
    pending, failures, errors = set(), set(), []
    buckets = defaultdict(list)
    for task in tasks:
        buckets[_identity(task)]
    by_question = set()
    cars = set()
    sources = set()
    assisted = manual = actual = estimated = 0
    fp = answers = cited = located = scopes = matched = eligible = extracted = 0
    refusals = reasonable = missed = abstained = projects = attempts = bad = timeout = 0
    unknown_bill = unknown_estimate = False
    for task, log, candidate in records:
        q = task["questionId"]
        cid = log["candidateId"]
        by_question.add(q)
        g = gold.get(q, {})
        j = judgments.get(cid, {})
        if (g.get("sourceDigest") != task["sourceDigest"] or g.get("disputed", False) is not False
                or any(type(g.get(k)) is not bool for k in ("answerable", "scopeKnown"))):
            pending.add("GOLD")
            g = {}
        if any(type(j.get(k)) is not bool for k in (
                "falsePositive", "supported", "scopeCorrect", "valueCorrect", "reasonCorrect", "privacyOk")):
            pending.add("JUDGMENT")
        if j.get("privacyOk") is False:
            failures.add("PRIVACY")
        if not _valid(j.get("assistedMinutes")):
            pending.add("TIMING")
        else:
            assisted += j["assistedMinutes"]
        if _valid(log.get("actualCostUsd")):
            actual += log["actualCostUsd"]
        else:
            unknown_bill = True
            pending.add("BILLING")
        if _valid(log.get("estimatedCostUsd")):
            estimated += log["estimatedCostUsd"]
        else:
            unknown_estimate = True
        cars.add(task["carId"])
        sources.add(_source(task))
        success = candidate is not None
        pred = log.get("rawPrediction") if success else None
        if not success:
            bad += 1
            timeout += log["failure"] == "TIMEOUT"
            pending.add("REQUEST_FAILED")
        else:
            projects += candidate["safetyProfile"] is not None
            attempts += 1
        flags = log.get("rawRuleFlags", [])
        positive = bool(pred and definite(pred))
        citation = bool(positive or (pred and pred["locator"]))
        if citation and not _valid(j.get("seconds")):
            pending.add("LOCATION_TIME")
        supported = j.get("supported") is True
        scope = j.get("scopeCorrect") is True
        fabricated = citation and "MISSING_ANCHOR" in flags
        wrong = j.get("falsePositive") is True or fabricated or (positive and (
            flags or g.get("answerable") is False or j.get("valueCorrect") is False
            or j.get("supported") is False or (g.get("scopeKnown") and j.get("scopeCorrect") is False)))
        if wrong:
            errors.append({"questionId": q, "candidateId": cid, "reasons": flags or ["HUMAN_OR_GOLD"]})
        unknown = success and not positive
        buckets[_identity(task)].append(dict(
            answerable=g.get("answerable"), scopeKnown=g.get("scopeKnown"),
            positive=positive or bool(wrong), wrong=bool(wrong), citation=citation,
            located=bool(pred and pred["locator"] and supported and _valid(j.get("seconds"))
                         and j["seconds"] <= 30 and "MISSING_ANCHOR" not in flags),
            match=scope and success and not (unknown and g.get("answerable")),
            good=positive and supported and scope and j.get("valueCorrect") is True and not flags,
            unknown=unknown, reasonable=unknown and j.get("reasonCorrect") is True and not flags
            and "MISSING_REASON" not in candidate["conflictReasons"],
            manual=j.get("manualMinutes")))
    if by_question != {task["questionId"] for task in tasks}:
        pending.add("INCOMPLETE_ROUND")
    for entries in buckets.values():
        if not entries:
            continue
        first = entries[0]
        if any((e["answerable"], e["scopeKnown"]) != (first["answerable"], first["scopeKnown"])
               for e in entries):
            pending.add("CONFLICTING_GOLD")
        if _valid(first["manual"]) and first["manual"] > 0:
            manual += first["manual"]
        else:
            pending.add("CONTROL")
        fp += any(e["wrong"] for e in entries)
        answers += any(e["positive"] for e in entries)
        citations = [e for e in entries if e["citation"]]
        if citations:
            cited += 1
            located += all(e["located"] for e in citations)
        if first["scopeKnown"]:
            scopes += 1
            matched += all(e["match"] for e in entries)
        abstained += any(e["unknown"] for e in entries)
        if first["answerable"] is True:
            eligible += 1
            extracted += all(e["good"] for e in entries)
            missed += any(e["unknown"] for e in entries)
        elif first["answerable"] is False:
            refusals += 1
            reasonable += all(e["reasonable"] for e in entries)
    n = len(cars)
    unseen = {_source(t) for t in tasks if t.get("unseen") is True}
    known = {_source(t) for t in tasks if t.get("unseen") is not True}
    if not blind_coverage or len(sources) < 2 or len(buckets) < 10 or not unseen or unseen & known:
        pending.add("SAMPLE")
    if not all((eligible, refusals, scopes, assisted, manual, n)):
        pending.add("EMPTY_DENOMINATOR")
    if fp:
        failures.add("FALSE_POSITIVE")
    if actual > 0:
        failures.add("COST")
    # A complete all-abstention run must fail even though it has no citation denominator.
    if eligible and not answers and abstained == len(buckets) and not pending.difference({"SAMPLE"}):
        failures.add("ALL_UNKNOWN")
    if not cited or not answers:
        pending.add("EMPTY_DENOMINATOR")
    metrics = dict(falsePositive=_metric(fp, answers), location=_metric(located, cited),
                   scope=_metric(matched, scopes), extraction=_metric(extracted, eligible),
                   reasonable=_metric(reasonable, refusals), missed=_metric(missed, eligible),
                   abstention=_metric(abstained, len(buckets)), projection=_metric(projects, attempts),
                   failed=_metric(bad, len(records)), timeout=_metric(timeout, len(records)),
                   speedup=_metric(manual, assisted), assistedPerCar=_metric(assisted, n),
                   manualPerCar=_metric(manual, n), actualPerCar=None if unknown_bill else _metric(actual, n),
                   estimatedUsd=None if unknown_estimate else estimated)
    if not pending:
        for name, test in (("LOCATION", located * 100 >= 95 * cited), ("SCOPE", matched * 100 >= 95 * scopes),
                           ("EXTRACTION", extracted * 5 >= eligible * 4), ("REFUSAL", reasonable == refusals),
                           ("MISSED", missed * 5 <= eligible), ("SPEED", manual * 2 >= assisted * 3)):
            if not test:
                failures.add(name)
    return dict(decision=FAIL if failures else WAIT if pending else PASS, metrics=metrics, errors=errors,
                reasons=sorted(failures | pending), sources=len(sources), independentQuestions=len(buckets))


def _coverage(records, gold):
    seen, answer, refuse, citations = set(), set(), set(), set()
    for task, log, candidate in records:
        key = _identity(task)
        g = gold.get(task["questionId"], {})
        if not candidate or g.get("disputed") or g.get("sourceDigest") != task["sourceDigest"]:
            continue
        seen.add(key)
        if g.get("answerable") is True:
            answer.add(key)
        elif g.get("answerable") is False:
            refuse.add(key)
        pred = log["rawPrediction"]
        if definite(pred) or pred["locator"]:
            citations.add(key)
    return len(seen) >= 40 and len(answer) >= 20 and len(refuse) >= 10 and len(citations) >= 20


def _markdown(result):
    lines = ["# 阶段 06 · " + result["decision"], "",
             "GO 仅建议进入阶段 08 仓外人工审阅试点。各格依次列出首轮与复测，组结论取较差轮。", "",
             "|模型 / 提示 / 字段族|错误肯定 / 肯定|30 秒定位|范围正确|有效 / 合理退回 / 可答误退|"
             "辅助分钟/车 · 倍数 · 实扣美元/车|投影成功/尝试|组结论|", "|" + "---|" * 8]
    for group in result["groups"]:
        name = escape(" / ".join(group[k] for k in ("modelName", "promptVersion", "fieldFamily"))).replace("|", "&#124;")
        columns = []
        for idx, row in enumerate(group["rounds"], 1):
            m = row["metrics"]

            def ratio(key):
                return f"{m[key]['numerator']}/{m[key]['denominator']}"

            def rate(key):
                return f"{m[key]['rate']:.4g}" if m[key] and m[key]["rate"] is not None else "—"

            cost = rate("actualPerCar") if m["actualPerCar"] else "待对账"
            columns.append([ratio("falsePositive"), ratio("location"), ratio("scope"),
                            f"{ratio('extraction')} · {ratio('reasonable')} · {ratio('missed')}",
                            f"{rate('assistedPerCar')} · {rate('speedup')}× · {cost}", ratio("projection"),
                            f"第 {idx} 轮 {row['decision']} {', '.join(row['reasons'])}"])
        cells = ["<br>".join(pair) for pair in zip(*columns)]
        cells[-1] = group["decision"] + "<br>" + cells[-1]
        lines.append("|" + "|".join([name, *cells]) + "|")
    return "\n".join(lines) + "\n"


def score_trial(run_dir):
    root = trial.validate_external_run_dir(run_dir)
    cars = trial.baseline()
    tasks = trial.validate_manifest(root, cars)
    gold = _index(trial.rows(root, "blind/gold.jsonl"), "questionId")
    judgments = _index(trial.rows(root, "judgments.jsonl"), "candidateId")
    runs = defaultdict(list)
    groups = []
    for task, log, candidate in _records(root, tasks, cars):
        runs[log["modelName"], log["promptVersion"]].append((task, log, candidate))
    for (model, prompt), records in sorted(runs.items()):
        for family in sorted({task["fieldFamily"] for task in tasks.values()}):
            items = [task for task in tasks.values() if task["fieldFamily"] == family]
            rounds = []
            for num in (1, 2):
                block = [row for row in records if row[1]["round"] == num]
                subset = [row for row in block if row[0]["fieldFamily"] == family]
                rounds.append(_round(items, subset, gold, judgments, _coverage(block, gold)))
            groups.append(dict(modelName=model, promptVersion=prompt, fieldFamily=family, rounds=rounds,
                               decision=_worst([row["decision"] for row in rounds])))
    result = dict(decision=_worst([group["decision"] for group in groups]), groups=groups)
    trial.external(root, "scores.json").write_bytes(trial.encode(result))
    trial.external(root, "scores.md").write_text(_markdown(result), encoding="utf-8")
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=("review", "score"))
    parser.add_argument("directory")
    args = parser.parse_args()
    try:
        if args.action == "review":
            generate_review_sheets(args.directory)
        else:
            print(score_trial(args.directory)["decision"])
        return 0
    except (ValueError, KeyError, TypeError, OSError, RecursionError):
        print("Invalid trial data or unsafe path.", file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())
