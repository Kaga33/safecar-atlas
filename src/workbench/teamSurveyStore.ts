import { releases } from './teamPublication';
import { digest, type Env, type Session } from './teamAuth';
import { iihsYearWarning } from './teamReportCorrection';
import { catalog, check, isId, only, teamBase, type Kind, type Status } from './teamContract';
import {
  checkBoard, comparePoints, readable, relationTo, validateBrief, validPicks,
  type Opinion, type RelatedDraft, type SurveyBoard, type SurveyCase,
} from './teamSurvey';

type Source = { number: number; base: string; brief: string };
type Draft = { base:string; id: string; rev: number; author: string; kind: Kind; target: string; status: Status; payload: string };
type Audit = {
  number: number; rev: number; actor: string; context: string; name: string; current: number;
  action: Opinion['action']; picks: string; note: string; based_on: number; updated: number;
};
const conflict = '问卷、关联申请或权限已变化。请刷新后重新核对，未覆盖他人的意见。';
// The grant is specific to both this brief and this active generation of the account.
const access = `EXISTS (SELECT 1 FROM sessions s JOIN members m ON m.id=s.member
  WHERE s.hash=? AND s.member=? AND s.expires>unixepoch() AND m.active=1
  AND s.generation=m.generation AND m.generation=? AND m.role=?
  AND (m.role='admin' OR EXISTS (SELECT 1 FROM survey_readers g
    WHERE g.member=m.id AND g.generation=m.generation AND g.number=b.number)))`;
function credentials(user: Session) {
  return [user.hash, user.id, user.generation, user.role];
}

async function snapshot(env: Env, user: Session) {
  const admin = user.role === 'admin';
  const db = env.DB;
  const { results: sources } = await db.prepare(
    `SELECT b.number,b.base,b.brief FROM survey_briefs b WHERE ${access} ORDER BY b.number`,
  ).bind(...credentials(user)).all<Source>();
  const board: SurveyBoard = { cases: [] };
  if (!sources.length) return { board, sources, clock: 0 };
  const recorded = sources.some(s=>s.base!==teamBase)
    ? await releases(env,'survey').catch(()=>undefined) : undefined;
  const clock = await db.prepare('SELECT coalesce(max(rowid),0) AS n FROM revisions').first<{ n: number }>();
  const { results: drafts } = await db.prepare(
    `SELECT r.base,r.id,r.rev,r.kind,r.target,r.author,r.status,r.payload FROM revisions r
     WHERE (r.base=? OR r.base IN (SELECT base FROM survey_briefs)) AND r.status NOT IN ('cancelled','rejected')
     AND NOT EXISTS (SELECT 1 FROM revisions x WHERE x.id=r.id AND x.rev>r.rev)
     ORDER BY r.id`,
  ).bind(teamBase).all<Draft>();
  const { results: reviews } = await db.prepare(
    `SELECT a.number,a.rev,a.actor,a.context,a.action,a.picks,a.note,a.based_on,a.updated,m.name,
       (m.active=1 AND m.generation=a.generation AND (m.role='admin' OR EXISTS (
         SELECT 1 FROM survey_readers g WHERE g.member=a.actor AND g.number=a.number AND g.generation=a.generation
       ))) AS current
     FROM survey_reviews a JOIN members m ON m.id=a.actor
     JOIN survey_briefs b ON b.number=a.number WHERE ${access} ORDER BY a.number,a.rev`,
  ).bind(...credentials(user)).all<Audit>();
  // A shared origin is relevant only to the owner's assessment of independence.
  const shared = admin ? (await db.prepare(
    'SELECT number,member FROM survey_readers WHERE same_source=1',
  ).all<{ number: number; member: string }>()).results : [];
  const cars = drafts.map(row => ({ row, fields: JSON.parse(row.payload).fields as Record<string, unknown> }));
  for (const source of sources) {
    const { number } = source;
    const brief: unknown = JSON.parse(source.brief);
    validateBrief(brief);
    const same = (id: string) => shared.some(s => s.member === id && s.number === number);
    const related: RelatedDraft[] = [];
    for (const {row, fields} of cars) {
      // Keep the original submissions alongside a frozen survey. Current drafts
      // can still be compared, unrelated catalog revisions must stay out.
      if (row.base!==source.base && row.base!==teamBase) continue;
      const relation = relationTo(brief, row.target, fields);
      if (!relation) continue;
      const car = catalog.find(c => c.id === row.target) ?? fields;
      related.push({
        id: row.id, rev: row.rev, kind: row.kind, status: row.status,
        ...(row.base!==teamBase ? {archived:true} : {}),
        car: [car.brand, car.model].filter(Boolean).join(' ') || brief.car,
        relation, fields: comparePoints(brief, relation, fields),
        yearWarning: iihsYearWarning(fields) || undefined,
        ...(same(row.author) ? { sameSource: true } : {}),
      });
    }
    const context = await digest(JSON.stringify([
      teamBase, source, related.map(r => [r.id, r.rev]),
    ]));
    const item: SurveyCase = {
      number, context, rev: 0, brief, related, suggestions: [],
      frozen: source.base !== teamBase, ...(admin ? { history: [] } : {}),
    };
    const suggestions = new Map<string, Opinion>();
    for (const a of reviews) {
      if (a.number !== number) continue;
      check(a.rev === item.rev + 1, '问卷记录不连续，请联系站长', 409);
      item.rev = a.rev;
      const suggest = a.action === 'suggest_yes' || a.action === 'suggest_no';
      if (!admin && suggest && a.actor !== user.id) continue;
      const opinion: Opinion = {
        rev: a.rev, action: a.action, picks: JSON.parse(a.picks), updated: a.updated,
        name: admin ? a.name : suggest ? '我' : '站长',
        note: admin || suggest ? a.note : '', basedOn: admin ? a.based_on : 0,
        stale: a.context !== context || (suggest && !a.current),
        ...(same(a.actor) ? { sameSource: true } : {}),
      };
      item.history?.push(opinion);
      if (a.action === 'reopen') {
        delete item.final;
        suggestions.clear();
        item.returned = opinion;
      } else if (suggest) suggestions.set(a.actor, opinion);
      else item.final = opinion;
    }
    item.suggestions = Array.from(suggestions.values()).sort((a,b) => b.rev - a.rev);
    if (item.frozen && item.final?.action==='approve' && item.final.rev===item.rev)
      item.release=recorded?.get([source.base,number,item.rev].join(':'));
    board.cases.push(item);
  }
  checkBoard(board);
  return { board, sources, clock: clock!.n };
}

export async function surveyBoard(env: Env, user: Session) {
  return (await snapshot(env, user)).board;
}

// Only the owner can record the final choice. A decision is an append-only record
// for the selected points, never a write to the vehicle or the public byline.
export async function surveyDecision(env: Env, user: Session, raw: unknown) {
  only(raw, ['number','rev','context','operation','action','picks','note','basedOn','checked']);
  const { number, rev, context, operation, action, picks, note, basedOn, checked } = raw;
  check(Number.isSafeInteger(number) && Number.isSafeInteger(rev) && Number.isSafeInteger(basedOn) &&
    isId(operation) && typeof context === 'string' && checked === true, '请确认核对范围和修订号');
  const suggest = action === 'suggest_yes' || action === 'suggest_no';
  check(suggest || action === 'approve' || action === 'reject' || action === 'reopen', '无效的审核动作');
  check(suggest ? user.role === 'contributor' : user.role === 'admin', '无权执行这项审核操作', 403);
  check(readable(note, 360), '请简述核对理由，勿填写个人信息、网址或路径，最多 360 字');
  const { board, sources, clock } = await snapshot(env, user);
  const item = board.cases.find(c => c.number === number);
  check(item, '无权处理此问卷', 403);
  const fingerprint = await digest(JSON.stringify(raw));
  async function replay() {
    const old = await env.DB.prepare('SELECT fingerprint FROM survey_reviews WHERE actor=? AND operation=?')
      .bind(user.id, operation).first<{ fingerprint: string }>();
    if (!old) return false;
    check(old.fingerprint === fingerprint, conflict, 409);
    return true;
  }
  async function receipt() {
    const latest = await surveyBoard(env, user);
    const current = latest.cases.find(c => c.number === number);
    check(current && current.rev > Number(rev), conflict, 409);
    return Response.json({ ...latest, receipt: { number, rev: Number(rev)+1, operation, action } });
  }
  if (await replay()) return receipt();
  check(!item.frozen && rev === item.rev && context === item.context, conflict, 409);
  check(action === 'reopen' ? !!item.final || item.suggestions.length > 0 : !item.final, conflict, 409);
  if (suggest || action === 'approve') {
    check(validPicks(item.brief, picks) && picks.includes('use') === (action !== 'suggest_no'),
      '请逐项核对，通过须有可采纳的项目，缺乏依据的内容不能通过');
  } else check(Array.isArray(picks) && picks.length === 0, '拒绝或退回不能包含采纳项');
  const prior = item.suggestions.find(s => s.rev === basedOn && !s.stale);
  check(basedOn === 0 || (action === 'approve' && prior?.action === 'suggest_yes' &&
    JSON.stringify(picks) === JSON.stringify(prior.picks)), '建议已变化，请重新检查', 409);
  const source = sources.find(s => s.number === number)!;
  const result = await env.DB.prepare(
    `INSERT INTO survey_reviews(number,rev,context,actor,generation,action,picks,note,based_on,operation,fingerprint,updated)
     SELECT b.number,?,?,?,?,?,?,?,?,?,?,unixepoch() FROM survey_briefs b
     WHERE b.number=? AND b.base=? AND b.brief=? AND ${access}
     AND (SELECT coalesce(max(v.rev),0) FROM survey_reviews v WHERE v.number=b.number)=?
     AND (SELECT coalesce(max(rowid),0) FROM revisions)=?
     AND (?=0 OR EXISTS (SELECT 1 FROM survey_reviews a JOIN members m ON m.id=a.actor
       JOIN survey_readers g ON g.member=a.actor AND g.number=a.number
       WHERE a.number=b.number AND a.rev=? AND m.active=1 AND m.generation=a.generation AND g.generation=a.generation))
     ON CONFLICT DO NOTHING`,
  ).bind(item.rev+1, item.context, user.id, user.generation, action, JSON.stringify(picks), note.trim(),
    basedOn, operation, fingerprint, item.number, teamBase, source.brief, ...credentials(user),
    item.rev, clock, basedOn, basedOn).run();
  check(result.meta.changes === 1 || await replay(), conflict, 409);
  return receipt();
}
