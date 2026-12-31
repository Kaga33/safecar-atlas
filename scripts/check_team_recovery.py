"""Check closed, isolated team snapshots and catalog changes without writing or importing SQL."""
import argparse
import base64
from contextlib import closing
import hashlib
from itertools import zip_longest
import math
import os
from pathlib import Path
import re
import sqlite3
import sys

if __name__ == "__main__":
    sys.path.insert(0, str(Path(__file__).resolve().parent))
from catalog_guard import _json_values_equal, loads_strict
from external_paths import external_path

# Dependency order. Account state and access grants are part of the backup.
PERSISTENT = (
    "members", "revisions", "survey_briefs", "survey_readers", "survey_reviews",
    "team_publications", "gallery_readers", "gallery_files", "survey_views", "survey_view_parts",
    "team_confirmations",
)
TRANSIENT = ("sessions", "gallery_staging")
INDEXES = {"one_owner", "session_expiry", "latest_changes", "gallery_pending", "gallery_by_draft", "gallery_sizes"}
# D1 creates its own migration log. Never copy it over the target's log.
METADATA = {"d1_migrations", "_cf_KV", "_cf_METADATA"}
# The two files may both have been made with the wrong migration set. A new
# column requires an explicit decision about how to back it up and restore it.
COLUMNS = {
    "members": "id identity name role active generation",
    "sessions": "hash member generation csrf expires",
    "revisions": "id rev base target kind author actor action status payload reason operation fingerprint updated",
    "survey_briefs": "number base brief",
    "survey_readers": "number member generation same_source",
    "survey_reviews": "number rev context actor generation action picks note based_on operation fingerprint updated",
    "team_publications": "snapshot kind source ref rev car_id outcome",
    "gallery_readers": "member generation",
    "gallery_staging": "actor generation draft photo part chunk updated",
    "gallery_files": "photo actor draft target kind base sha bytes width height content updated",
    "survey_views": "number position caption sha bytes width height preview",
    "survey_view_parts": "number position part chunk",
}
REVIEW_COLUMNS = {**COLUMNS, "revisions": COLUMNS["revisions"] + " review_generation",
                  "team_publications": COLUMNS["team_publications"] + " details"}


CONFIRM_COLUMNS = {**REVIEW_COLUMNS, "team_confirmations":
                   "id draft rev recipient generation origin topic question evidence asked deferred "
                   "answer note answered sha photo decision closed"}


def persistent_tables(db):
    if db.execute("SELECT 1 FROM sqlite_schema WHERE type='table' AND name='team_confirmations'").fetchone():
        return PERSISTENT
    return PERSISTENT[:-1]  # Migrations 1–3 or 1–4, never mix source and destination schemas.


class Mismatch(ValueError):
    """Only fixed messages and known table names may be displayed."""


def schema(db):
    definitions = [(kind, name, sql) for kind, name, table, sql in db.execute(
        "SELECT type,name,tbl_name,sql FROM sqlite_schema ORDER BY type,name")
        if table not in METADATA and not table.startswith("sqlite_")]
    persistent = persistent_tables(db)
    if {name for kind, name, _ in definitions if kind == "table"} != set(persistent + TRANSIENT):
        raise Mismatch("应用表清单不符，请检查迁移和保留范围")
    columns = {table: " ".join(row[1] for row in db.execute(f"PRAGMA table_xinfo({table})"))
               for table in persistent + TRANSIENT}
    has_inbox = persistent == PERSISTENT
    if columns not in ((CONFIRM_COLUMNS,) if has_inbox else (COLUMNS, REVIEW_COLUMNS)):
        raise Mismatch("应用字段超出当前迁移范围或迁移不完整")
    # SQLite also creates implicit indexes for primary keys and UNIQUE constraints.
    indexes = INDEXES | ({"confirmation_inbox"} if has_inbox else set())
    if {name for kind, name, sql in definitions if kind == "index" and sql} != indexes or any(
            kind not in {"table", "index"} for kind, _, _ in definitions):
        raise Mismatch("索引或其他结构超出当前迁移范围")
    if db.execute("PRAGMA quick_check").fetchall() != [("ok",)]:
        raise Mismatch("数据库结构检查未通过")
    if db.execute("PRAGMA foreign_key_check").fetchone() is not None:
        raise Mismatch("外键检查未通过")
    return definitions


def decoded(content):
    if not isinstance(content, str) or not content:
        raise Mismatch("图片内容缺失或类型异常")
    try:
        return base64.b64decode(content, validate=True)
    except (ValueError, TypeError):
        raise Mismatch("图片编码异常") from None


def check_image(content, size, sha):
    raw = decoded(content)
    if not raw or type(size) is not int or len(raw) != size or hashlib.sha256(raw).hexdigest() != sha:
        raise Mismatch("图片长度或摘要不符")


def check_images(db):
    # Match the reader limits in teamGallery.ts, teamImage.ts, teamGalleryStore.ts and teamViewer.tsx.
    # Opening the actual JPEG/WebP files is a separate check on the isolated copy.
    # Historical revisions must keep their own images. An index points to a
    # catalog image, and a completed upload may still be awaiting attachment.
    if db.execute("""SELECT 1 FROM revisions r
            WHERE json_type(r.payload,'$.images') IS NOT NULL AND (
              json_type(r.payload,'$.images')<>'array' OR json_array_length(r.payload,'$.images') NOT BETWEEN 1 AND 12 OR
              EXISTS (SELECT 1 FROM json_each(r.payload,'$.images') i
                WHERE CASE WHEN i.type<>'object' THEN 1
                  WHEN json_type(i.value,'$.photo') IS NULL THEN
                    json_type(i.value,'$.index') IS NOT 'integer' OR
                    json_extract(i.value,'$.index') NOT BETWEEN 0 AND 9007199254740991
                  ELSE json_type(i.value,'$.index') IS NOT NULL OR json_type(i.value,'$.photo')<>'text' OR
                    NOT EXISTS (SELECT 1 FROM gallery_files f WHERE f.photo=json_extract(i.value,'$.photo')
                      AND f.actor=r.author AND f.draft=r.id AND f.kind=r.kind AND f.target=r.target AND f.base=r.base)
                  END)) LIMIT 1""").fetchone():
        raise Mismatch("稿件图片缺失或与原修订不符")
    # uploadPart requires a saved draft even when the author has not attached
    # the finished upload to a revision. The schema has no FK for this relation.
    if db.execute("""SELECT 1 FROM gallery_files f WHERE NOT EXISTS (
            SELECT 1 FROM revisions r WHERE r.id=f.draft AND r.author=f.actor
              AND r.target=f.target AND r.kind=f.kind AND r.base=f.base) LIMIT 1""").fetchone():
        raise Mismatch("稿件图片缺少匹配的原稿")
    for photo, width, height, content, size, sha in db.execute(
            "SELECT photo,width,height,content,bytes,sha FROM gallery_files"):
        if (not isinstance(photo, str) or not re.fullmatch(
                r"[a-f0-9]{8}-[a-f0-9]{4}-4[a-f0-9]{3}-[89ab][a-f0-9]{3}-[a-f0-9]{12}", photo)
                or any(type(n) is not int or not 16 <= n <= 2048 for n in (width, height))):
            raise Mismatch("图库图片编号或尺寸异常")
        if (type(size) is not int or not 64 <= size <= 368640
                or not isinstance(content, str) or len(content) > 4 * 368640 // 3):
            raise Mismatch("图库图片超出读取范围")
        check_image(content, size, sha)
    if db.execute("SELECT 1 FROM survey_views GROUP BY number HAVING COUNT(*)>20 LIMIT 1").fetchone():
        raise Mismatch("问卷图片数量超出读取范围")
    for number, position, size, sha, preview, caption, width, height in db.execute(
            "SELECT number,position,bytes,sha,preview,caption,width,height FROM survey_views"):
        if not isinstance(caption, str) or any(
                type(n) is not int or not 1 <= n < 2**53 for n in (number, position, width, height)):
            raise Mismatch("问卷图片序号、尺寸或图注异常")
        if not isinstance(preview, str) or len(preview) >= 100000 or not decoded(preview):
            raise Mismatch("问卷图片预览异常")
        chunks = []
        length = 0
        for part, chunk in db.execute(
            "SELECT part,chunk FROM survey_view_parts WHERE number=? AND position=? ORDER BY part",
            (number, position),
        ):
            if type(part) is not int or part != len(chunks) or not isinstance(chunk, str) or not chunk:
                raise Mismatch("问卷图片分段不连续")
            length += len(chunk)
            if len(chunk) > 80000 or length > 6000000 or part >= 84:
                raise Mismatch("问卷图片超出读取范围")
            chunks.append(chunk)
        check_image("".join(chunks), size, sha)


def check_owner(db):
    # teamAuth.ts looks up the literal 'owner' when establishing every session.
    # A plausible identity digest cannot establish that the real account still works.
    owners = db.execute("SELECT id,identity,active,generation FROM members WHERE role='admin' LIMIT 2").fetchall()
    if len(owners) != 1:
        raise Mismatch("请核对唯一有效站长和源库")
    member, identity, active, generation = owners[0]
    if (member != "owner" or active != 1 or type(generation) is not int or not 1 <= generation < 2**53
            or not isinstance(identity, str) or not re.fullmatch(r"[a-f0-9]{64}", identity)):
        raise Mismatch("站长记录不符合登录要求")


# teamWorker.revise and teamContract.nextStatus. Only the author writes the
# proposal. Historical permissions cannot be inferred from today's grants.
# Each entry gives the possible previous states, resulting state and ownership.
DRAFT_STEPS = {
    "save": ((None, "draft", "returned"), "draft", True),
    "submit": (("draft", "returned"), "submitted", True),
    "withdraw": (("submitted",), "draft", True),
    "cancel": (("draft", "returned"), "cancelled", True),
    "archive": (("draft", "returned"), "cancelled", False),
    "start": (("submitted",), "reviewing", False),
    "takeover": (("reviewing",), "reviewing", False),
    "return": (("reviewing",), "returned", False),
    "accept": (("reviewing",), "accepted", False),
    "reject": (("reviewing",), "rejected", False),
}


def stored_json(raw):
    try:
        if isinstance(raw, str):
            return loads_strict(raw)
    except (ValueError, RecursionError):
        pass
    raise Mismatch("稿件修订或问卷记录格式异常")


def valid_generation(value, current=2**53 - 1):
    # A later disable/re-enable cannot invalidate history. A future grant or
    # review, on the other hand, cannot have been issued by this snapshot.
    return type(value) is int and 1 <= value <= current < 2**53


PEER_REVIEW_ALLOWED_FIELDS = frozenset({
    "price.msrpMin", "price.msrpMax", "price.note", "keywords", "dataSourceNote", "referenceLinks",
    "hardware.airbags.baseCount", "hardware.airbags.testedCount", "hardware.airbags.curtainStandard",
    "hardware.airbags.knee", "hardware.airbags.center", "hardware.airbags.rearSide",
    "hardware.airbags.curtainType", "hardware.airbags.note",
    "hardware.seatbelts.front.type", "hardware.seatbelts.rear.type",
    "hardware.bodyStructure.frontBumperMaterial",
    "hardware.activeSafety.aebStandard", "hardware.activeSafety.l2Standard",
})
REVIEW_DECISION_ACTIONS = frozenset({"return", "accept", "reject", "archive"})


def check_reviewer(action, actor, author, kind, generation, payload, previous, generations):
    # Only a peer action records review_generation (migration 4). The owner
    # can resolve another author's peer review directly, never take it over.
    if actor in (author, "owner"):
        if generation is not None or action == "takeover":
            raise Mismatch("稿件修订的接手或审核代次异常")
        return None
    fields = payload.get("fields")
    if (action == "archive" or kind != "edit_car" or "images" in payload
            or not isinstance(fields, dict) or not fields
            or any(k not in PEER_REVIEW_ALLOWED_FIELDS for k in fields)
            or not valid_generation(generation, generations.get(actor, 0))):
        raise Mismatch("稿件修订的编辑互审范围或代次异常")
    current = (actor, generation)
    if action == "takeover":
        if previous is None or (previous[0] == actor and generation <= previous[1]):
            raise Mismatch("稿件修订没有可接手的编辑审核轮次")
    elif action != "start" and current != previous:
        raise Mismatch("稿件修订的处理人与本轮开审或接手记录不符")
    return current


def check_draft_steps(db, generations):
    # A copied inconsistency can hide an unfinished draft in BOTH snapshots.
    # Check every step, not just the visible head or last 80 revisions.
    columns = {row[1] for row in db.execute("PRAGMA table_info(revisions)")}
    generation_column = "review_generation" if "review_generation" in columns else "NULL"
    previous_status = previous_payload = reviewer = None
    for rev, action, status, actor, author, kind, raw, reason, generation in db.execute(f"""
            SELECT rev,action,status,actor,author,kind,payload,reason,{generation_column} FROM revisions ORDER BY id,rev"""):
        if rev == 1:
            previous_status = previous_payload = reviewer = None
        step = DRAFT_STEPS.get(action)
        if not step or previous_status not in step[0] or status != step[1] or (actor == author) != step[2]:
            raise Mismatch("稿件修订的操作、进度或操作人与原稿不符")
        if not isinstance(reason, str) or (action in REVIEW_DECISION_ACTIONS and not reason.strip()):
            raise Mismatch("稿件修订的审核意见缺失或异常")
        payload = stored_json(raw)
        if (not isinstance(payload, dict) or not isinstance(payload.get("title"), str)
                or not payload["title"].strip() or not isinstance(payload.get("note"), str)
                or (action in ("submit", "accept") and not payload["note"].strip())
                or not isinstance(payload.get("fields"), dict)):
            raise Mismatch("稿件修订内容不完整")
        if kind == "report" and action == "save":
            # A report tip has no index. Corrections are bound to the same
            # report throughout the draft, even across withdrawal or return.
            fields = payload["fields"]
            index = fields.get("reportIndex")
            if "reportIndex" in fields and (type(index) not in (int, float)
                                              or not 0 <= index < 2**53 or index != int(index)):
                raise Mismatch("稿件修订的报告编号异常")
            if previous_payload is not None and index != previous_payload["fields"].get("reportIndex"):
                raise Mismatch("稿件修订改换了原报告或申请类型")
        reviewer = check_reviewer(action, actor, author, kind, generation, payload, reviewer, generations)
        if action != "save":
            try:
                if not _json_values_equal(previous_payload, payload):
                    raise Mismatch("稿件修订未保存却改变了建议内容")
            except RecursionError:
                raise Mismatch("稿件修订内容嵌套过深") from None
        previous_status, previous_payload = status, payload


def check_survey_steps(db, generations):
    # Mirror surveyDecision's append-only rounds. Only the latest opinion
    # per person in this round can be cited. An independent decision cites 0.
    suggestions = {}
    points = []
    closed = False
    for rev, actor, generation, action, context, raw, based_on, brief in db.execute("""
            SELECT r.rev,r.actor,r.generation,r.action,r.context,r.picks,r.based_on,b.brief
            FROM survey_reviews r JOIN survey_briefs b USING(number) ORDER BY r.number,r.rev"""):
        if not valid_generation(generation, generations.get(actor, 0)):
            raise Mismatch("问卷审核的账号代次异常")
        if rev == 1:
            suggestions.clear()
            closed = False
            source = stored_json(brief)
            points = source.get("points") if isinstance(source, dict) else None
            if not isinstance(points, list) or not 1 <= len(points) <= 16 or not all(
                    isinstance(point, dict) and point.get("scope") in ("missing", "limited", "reference", "comparable")
                    for point in points):
                raise Mismatch("问卷审核缺少原核对项")
        picks = stored_json(raw)
        suggest = action in ("suggest_yes", "suggest_no")
        owner_action = action in ("approve", "reject", "reopen")
        if (not (suggest or owner_action) or (actor == "owner") != owner_action or type(based_on) is not int
                or not isinstance(picks, list) or (action != "approve" and based_on != 0)):
            raise Mismatch("问卷审核人、选择或引用异常")
        if action == "reopen":
            if picks or not (closed or suggestions):
                raise Mismatch("问卷退回与原审核进度不符")
            closed = False
            suggestions.clear()
            continue
        if closed:
            raise Mismatch("问卷终审后缺少退回记录")
        if action == "reject":
            if picks:
                raise Mismatch("问卷拒绝记录含有采纳项")
        elif (len(picks) != len(points) or ("use" in picks) != (action != "suggest_no")
              or any(pick not in ("hold", "skip", "use") or (pick == "use" and point.get("scope") == "missing")
                     for pick, point in zip(picks, points))):
            raise Mismatch("问卷审核与原核对项不符")
        if suggest:
            suggestions[actor] = (rev, context, picks)
        else:
            if based_on and (based_on, context, picks) not in suggestions.values():
                raise Mismatch("问卷终审未对应本轮有效的初审建议")
            closed = True


def check_history(db):
    # Detect a gap already present in both copies. Each Worker action appends
    # one revision. A later reviewer may change, but never the original author.
    if db.execute("""SELECT 1 FROM revisions GROUP BY id
                  HAVING MIN(rev)<>1 OR MAX(rev)<>COUNT(*) OR MAX(typeof(rev)<>'integer')
                  OR COUNT(DISTINCT base)<>1 OR MIN(length(base))=0 OR COUNT(DISTINCT author)<>1
                  OR COUNT(DISTINCT target)<>1 OR COUNT(DISTINCT kind)<>1 LIMIT 1""").fetchone():
        raise Mismatch("稿件修订不连续或原目录、作者、车型、类型不一致，请核对副本")
    if db.execute("""SELECT 1 FROM survey_reviews GROUP BY number
                  HAVING MIN(rev)<>1 OR MAX(rev)<>COUNT(*) OR MAX(typeof(rev)<>'integer') LIMIT 1""").fetchone():
        raise Mismatch("问卷审核修订不连续，请核对副本")
    generations = dict(db.execute("SELECT id,generation FROM members"))
    if any(not valid_generation(value) for value in generations.values()):
        raise Mismatch("成员账号代次数值异常")
    for member, generation in db.execute("""
            SELECT member,generation FROM survey_readers
            UNION ALL SELECT member,generation FROM gallery_readers"""):
        if not valid_generation(generation, generations.get(member, 0)):
            raise Mismatch("问卷或图库授权的账号代次数值异常")
    check_draft_steps(db, generations)
    check_survey_steps(db, generations)


def check_confirmations(db):
    if persistent_tables(db) != PERSISTENT:
        return
    for row in db.execute("""SELECT c.recipient,c.generation,m.generation,c.topic,c.question,c.evidence,
            c.asked,c.deferred,c.answer,c.note,c.answered,c.sha,c.photo,c.decision,c.closed,
            r.author,r.actor,r.status,r.action,r.kind,r.payload,r.updated
        FROM team_confirmations c JOIN revisions r ON r.id=c.draft AND r.rev=c.rev
        JOIN members m ON c.recipient=m.id"""):
        (recipient, generation, active, topic, question, evidence, asked, deferred, answer, note,
         answered, sha, photo, decision, closed, author, actor, status, action, kind, payload, updated) = row
        record = stored_json(payload)
        times = [t for t in (updated, asked, deferred, answered, closed) if t is not None]
        if (recipient != author or actor != 'owner' or actor == author or status != 'accepted' or
                action != 'accept' or kind not in ('edit_car', 'new_car') or
                not valid_generation(generation, active) or
                any(type(t) is not int or t <= 0 for t in times) or times != sorted(times) or
                not isinstance(question, str) or not question.strip() or
                not isinstance(evidence, str) or not isinstance(note, str) or
                (topic != '@draft' and not (topic == '@images' and record.get('images'))
                 and topic not in record.get('fields', {})) or
                (answer in ('comment', 'revise', 'add') and not note.strip() and photo is None) or
                (answer == 'keep' and (decision != 'retain' or closed != answered))):
            raise Mismatch("定向确认的原稿、收件人或处理进度不一致")
        if photo is not None:
            data = decoded(photo)
            if (answer != 'add' or len(data) > 368640 or not data.startswith(b'\xff\xd8')
                    or not data.endswith(b'\xff\xd9') or hashlib.sha256(data).hexdigest() != sha):
                raise Mismatch("定向确认的核对图片不完整")


def verify(source, restored):
    if schema(source) != schema(restored):
        raise Mismatch("应用表或索引定义不一致")
    check_owner(source)
    check_history(source)
    check_confirmations(source)
    if source.execute("SELECT 1 FROM gallery_staging LIMIT 1").fetchone():
        raise Mismatch("源库仍有上传分段，请与作者核对后重新取快照")
    for table in TRANSIENT:
        if restored.execute(f"SELECT 1 FROM {table} LIMIT 1").fetchone():
            raise Mismatch(f"恢复库临时表非空 {table}")
    counts = {}
    for table in persistent_tables(source):
        # Only use allowlisted table names and numeric column positions in SQL.
        keys = sorted((row[5], row[0] + 1) for row in source.execute(f"PRAGMA table_info({table})") if row[5])
        if not keys:
            raise Mismatch(f"缺少主键 {table}")
        # The Worker presents members and latest revisions in insertion order.
        # Row numbers may change during restore, their relative order must not.
        order = "rowid" if table in ("members", "revisions") else ",".join(str(pos) for _, pos in keys)
        query = f"SELECT * FROM {table} ORDER BY {order}"
        counts[table] = 0
        for left, right in zip_longest(source.execute(query), restored.execute(query)):
            if left != right or any(type(a) is not type(b) for a, b in zip(left, right)):
                raise Mismatch(f"记录不一致 {table}")
            if any(isinstance(value, float) and not math.isfinite(value) for value in left):
                raise Mismatch(f"数值异常 {table}")
            counts[table] += 1
    # Equal rows alone do not detect a broken source image or a missing final chunk.
    check_images(restored)
    return counts


def snapshot_path(path):
    try:
        path = external_path(path, Path(__file__).resolve().parents[1])
    except ValueError as exc:
        raise Mismatch("请使用仓外隔离副本和独立普通文件，路径不能含链接") from exc
    if not path.is_file():
        raise FileNotFoundError("missing snapshot")
    if any(os.path.lexists(str(path) + suffix) for suffix in ("-wal", "-shm", "-journal")):
        raise Mismatch("存在数据库旁文件，请用 SQLite 备份接口重新生成独立副本")
    return path


def read_only(path):
    db = sqlite3.connect(path.as_uri() + "?mode=ro&immutable=1", uri=True)
    try:
        db.execute("PRAGMA trusted_schema=OFF")
        db.execute("PRAGMA temp_store=MEMORY")
        db.execute("PRAGMA query_only=ON")
    except sqlite3.Error:
        db.close()
        raise
    return db


def compare_files(before, after):
    before, after = snapshot_path(before), snapshot_path(after)
    if before.samefile(after):
        raise Mismatch("不能将同一个文件作两次输入")

    with closing(read_only(before)) as source, closing(read_only(after)) as restored:
        return verify(source, restored)


def catalog_impact(db, target):
    """Same open statuses and latest-revision rule as teamWorker.ts. No identities or payloads."""
    if not re.fullmatch(r"[a-f0-9]{64}", target):
        raise Mismatch("请使用已核对的团队构建目录摘要")
    schema(db)
    check_owner(db)
    check_history(db)
    check_images(db)
    frozen = dict.fromkeys(("draft", "returned", "submitted", "reviewing"), 0)
    matching = 0
    for base, status, count in db.execute("""
        SELECT base,status,count(*) FROM revisions r
        WHERE NOT EXISTS (SELECT 1 FROM revisions n WHERE n.id=r.id AND n.rev>r.rev)
        GROUP BY base,status"""):
        if status not in frozen:
            if status not in ("accepted", "rejected", "cancelled"):
                raise Mismatch("稿件状态未知")
            continue
        if base == target:
            matching += count
        else:
            frozen[status] += count
    uploads = db.execute("SELECT count(*) FROM gallery_staging").fetchone()[0]
    surveys = db.execute("SELECT count(*) FROM survey_briefs WHERE base<>?", (target,)).fetchone()[0]
    return frozen, matching, uploads, surveys


def catalog_history(db, target):
    """After catalog_impact, count stored rows only. A snapshot match cannot prove publication."""
    receipts = {}
    for kind in ("draft", "survey"):
        receipts[kind] = db.execute("""
            SELECT count(*) FILTER (WHERE snapshot=?), count(*) FILTER (WHERE snapshot<>?)
            FROM team_publications WHERE kind=?""", (target, target, kind)).fetchone()
    # check_images already verified each photo's owner and draft. An older
    # revision still holds its photo even when the latest edit removed it.
    unattached = db.execute("""
        SELECT count(*) FROM gallery_files f WHERE NOT EXISTS (
            SELECT 1 FROM revisions r, json_each(r.payload,'$.images') i
            WHERE r.id=f.draft AND json_extract(i.value,'$.photo')=f.photo
        )""").fetchone()[0]
    return receipts, unattached


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--tables", action="store_true", help="print the durable tables in restore order")
    mode.add_argument("--check-catalog", metavar="SHA256",
                      help="review open drafts, uploads and receipt counts for a candidate catalog")
    parser.add_argument("source", nargs="?", type=Path, help="isolated snapshot of the paused source")
    parser.add_argument("restored", nargs="?", type=Path, help="independent snapshot after the local restore")
    args = parser.parse_args()
    if args.tables:
        if args.source is not None:
            parser.error("--tables does not take a snapshot")
        print(*PERSISTENT, sep="\n")
        return 0
    if args.source is None or (args.check_catalog is None) != (args.restored is not None):
        parser.error("provide a source and restored copy, or one source with --check-catalog")
    try:
        if args.check_catalog is not None:
            with closing(read_only(snapshot_path(args.source))) as source:
                frozen, matching, uploads, surveys = catalog_impact(source, args.check_catalog)
                receipts, unattached = catalog_history(source, args.check_catalog)
            print("TEAM_CATALOG_REVIEW", "待冻结草稿", frozen["draft"], "已退回", frozen["returned"],
                  "待审", frozen["submitted"], "审核中", frozen["reviewing"], "同目录未结", matching,
                  "临时上传分段", uploads, "其他目录问卷", surveys)
            print("TEAM_CATALOG_RECEIPTS", "摘要相符", "稿件", receipts["draft"][0], "问卷", receipts["survey"][0],
                  "摘要不符", "稿件", receipts["draft"][1], "问卷", receipts["survey"][1])
            print("TEAM_CATALOG_IMAGES", "从未挂稿的已上传图片", unattached)
            if any(frozen.values()) or uploads:
                print("TEAM_CATALOG_STOP 请先保留原目录，核对未结稿和上传", file=sys.stderr)
                return 1
            print("本次快照未见新增冻结风险。问卷、回执、署名与真实停写状态仍须人工复核。")
            return 0
        counts = compare_files(args.source, args.restored)
    except Mismatch as exc:
        print("TEAM_RECOVERY_STOP", exc, file=sys.stderr)
        return 1
    except (OSError, sqlite3.Error, ValueError, TypeError):
        print("TEAM_RECOVERY_STOP 无法核对独立副本，已停止", file=sys.stderr)
        return 1
    print("TEAM_RECOVERY_MATCH", len(counts), "tables", sum(counts.values()), "rows")
    return 0


if __name__ == "__main__":
    sys.exit(main())
