import { now, type Env, type Session } from './teamAuth';
import { check, isId, only, teamBase, type Entry } from './teamContract';
import { validHash } from './teamGallery';
import { canCompare, validMarks, type ReceiptNotes } from './teamReleaseCheck';

const conflict = '原稿、目录或回执已变化，请刷新核对。未覆盖已有记录。';
const owner = "m.id='owner' AND m.role='admin' AND r.author<>m.id";
const enabled = (env: Env, user: Session) => validHash(teamBase) && env.TEAM_RECEIPT_SNAPSHOT === teamBase &&
  user.id === 'owner' && user.role === 'admin' && user.active === 1;

// Recheck the same immutable acceptance, live session and image access in the
// INSERT. Attachments belong to the source catalog, never to the current one.
const matched = `FROM revisions r
  JOIN sessions s ON s.hash=? AND s.member=? AND s.expires>unixepoch()
  JOIN members m ON m.id=s.member AND m.active=1 AND m.generation=s.generation AND m.generation=? AND m.role=?
  LEFT JOIN team_publications p ON p.snapshot=? AND p.kind='draft'
    AND p.source=r.base AND p.ref=r.id AND p.rev=r.rev
  WHERE r.id=? AND r.rev=? AND r.base=? AND r.target=? AND r.author=? AND r.payload=?
  AND r.kind='edit_car' AND r.status='accepted' AND r.action='accept' AND r.actor<>r.author
  AND NOT EXISTS (SELECT 1 FROM revisions n WHERE n.id=r.id AND n.rev>r.rev)
  AND (json_type(r.payload,'$.images') IS NULL OR (
    (m.role='admin' OR EXISTS (
      SELECT 1 FROM gallery_readers g WHERE g.member=m.id AND g.generation=m.generation
    ))
    AND NOT EXISTS (
      SELECT 1 FROM json_each(r.payload,'$.images') i WHERE json_type(i.value,'$.photo') IS NOT NULL
      AND NOT EXISTS (SELECT 1 FROM gallery_files f WHERE f.photo=json_extract(i.value,'$.photo')
        AND f.actor=r.author AND f.draft=r.id AND f.kind=r.kind AND f.target=r.target AND f.base=r.base)
    )
  ))`;

async function receiptRow(env: Env, user: Session, item: Entry) {
  if (!canCompare(item)) return;
  const args = [user.hash, user.id, user.generation, user.role, teamBase, item.id, item.rev,
    item.base, item.target, item.author, JSON.stringify(item.payload)];
  try {
    const row = await env.DB.prepare(
      `SELECT p.ref,p.outcome,p.car_id,p.details,(${owner}) AS independent ${matched}`,
    ).bind(...args).first<{
      ref: string | null; outcome: string | null; car_id: string | null; details: string | null; independent: number;
    }>();
    if (row) return { ...row, args };
  } catch {
    // A pre-migration database can still show the original read-only receipt.
    return;
  }
}

export async function annotateReceipt(env: Env, user: Session, item: Entry) {
  const listed = item.release?.outcome === 'listed' && item.release.carId === item.target;
  const writable = enabled(env, user) && item.author !== user.id;
  if (!listed && !writable) return;
  const row = await receiptRow(env, user, item);
  if (!row) return;
  if (row.ref === null && writable && row.independent === 1 && !item.release) item.canRecord = true;
  if (!listed || row.outcome !== 'listed' || row.car_id !== item.target || !row.details) return;
  try {
    const raw: unknown = JSON.parse(row.details);
    only(raw, ['marks', 'recordedAt']);
    const { marks, recordedAt } = raw;
    if (typeof recordedAt === 'number' && Number.isSafeInteger(recordedAt) && recordedAt > 0 &&
      recordedAt <= 8640000000000 && validMarks(item, marks)) item.receipt = { marks, recordedAt };
  } catch {
    // A partial or malformed record grants neither display nor replacement rights.
  }
}

export async function recordReceipt(
  env: Env, user: Session, raw: unknown, lookup: (id: string) => Promise<Entry | null>,
) {
  check(enabled(env, user), '当前未开放登记，只有站长可在官网验收后登记', 403);
  only(raw, ['id', 'rev', 'source', 'snapshot', 'carId', 'confirmed', 'marks']);
  const { id, rev, source, snapshot, carId, confirmed, marks } = raw;
  check(isId(id) && Number.isSafeInteger(rev) && Number(rev) > 0 && confirmed === true,
    '请先确认已逐项核对官网实际收录情况');
  check(snapshot === teamBase && validHash(source) && source !== snapshot, conflict, 409);
  const item = await lookup(id);
  check(item && item.rev === rev && item.base === source && item.target === carId, conflict, 409);
  check(item.author !== user.id, '不能登记自己的稿件', 403);
  const row = await receiptRow(env, user, item);
  check(row && row.independent === 1 && row.ref === null, conflict, 409);
  check(validMarks(item, marks), '请按原稿顺序逐项核对官网内容和图片，至少要有一项实际收录');
  const details: ReceiptNotes = { marks, recordedAt: now() };
  const result = await env.DB.prepare(
    `INSERT INTO team_publications(snapshot,kind,source,ref,rev,car_id,outcome,details)
     SELECT ?,'draft',r.base,r.id,r.rev,r.target,'listed',? ${matched}
     AND ${owner} AND p.ref IS NULL ON CONFLICT DO NOTHING`,
  ).bind(teamBase, JSON.stringify(details), ...row.args).run();
  check(result.meta.changes === 1, conflict, 409);
  return id;
}
