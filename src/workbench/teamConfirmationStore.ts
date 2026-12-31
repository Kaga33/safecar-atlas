import type { Env, Session } from './teamAuth';
import { check, isId, only, record, text, visibleText, type Payload } from './teamContract';
import { answers, checkPrompt, conflictPrompts, decisions, type Prompt } from './teamConfirmation';
import { maxBytes, maxParts, maxStagedParts, pieceLength, stagingLifetimeSeconds, validHash } from './teamGallery';
import { fromBase64, imageHash, jpeg, toBase64 } from './teamImage';

const missing = '没有这项确认记录，或账号状态已变化。';
const stale = '这项确认已有变化，请重新核对。';
const invalid = '请核对原稿、项目和确认内容。';
const isOwner = (u: Session) => u.id === 'owner' && u.role === 'admin';
const grant = (u: Session) => [u.hash,u.id,u.generation,u.role];
const session = `EXISTS (SELECT 1 FROM sessions s JOIN members m ON s.member=m.id
  WHERE s.hash=? AND s.expires>unixepoch() AND s.generation=m.generation AND m.active=1
  AND m.id=? AND m.generation=? AND m.role=?)`;
const reader = `EXISTS (SELECT 1 FROM gallery_readers g
  WHERE g.member=c.recipient AND g.generation=c.generation)`;
const recipient = 'c.recipient=? AND c.generation=?';
const who = (u: Session) => [u.id,u.generation];
const scope = (u: Session) => isOwner(u) ? session : session+' AND '+recipient;
const viewer = (u: Session) => isOwner(u) ? grant(u) : [...grant(u),...who(u)];
const projection = `c.id,c.draft,c.rev,json_extract(r.payload,'$.title') AS title,a.name,
  (a.active=1 AND a.generation=c.generation) AS available,c.origin,c.topic,c.question,c.evidence,
  c.asked,c.deferred,c.answer,c.note,c.answered,c.sha,c.decision,c.closed`;
const source = `FROM team_confirmations c JOIN revisions r ON r.id=c.draft AND r.rev=c.rev
  JOIN members a ON a.id=c.recipient AND a.id=r.author`;
function clean(x: unknown, limit: number, required=false) {
  const t = text(x,limit,required).trim();
  check(!/[\ud800-\udfff]/u.test(t) && (!t || !!visibleText(t)),invalid);
  return t;
}
async function get(env: Env,u: Session,id: string) {
  const item = await env.DB.prepare(`SELECT ${projection} ${source} WHERE c.id=? AND ${scope(u)}`)
    .bind(id,...viewer(u)).first<Prompt>();
  check(item,missing,404);
  checkPrompt(item,id);
  return item;
}

export async function readConfirmations(env: Env,u: Session,params: URLSearchParams) {
  const mode=params.get('confirm');
  const id=params.get('id');
  if (mode==='one' || mode==='image') {
    check(isId(id) && params.size===2,invalid);
    if (mode==='one') return Response.json(await get(env,u,id));
    const pic=await env.DB.prepare(`SELECT c.id,c.sha,c.photo AS content ${source}
      WHERE c.id=? AND c.photo IS NOT NULL AND ${scope(u)} ${isOwner(u)?'':'AND '+reader}`)
      .bind(id,...viewer(u)).first();
    check(pic,missing,404);
    return Response.json(pic);
  }
  const offset=Number(params.get('offset') ?? 0);
  check(mode==='inbox' && Number.isSafeInteger(offset) && offset>=0 &&
    [...params.keys()].every(k=>k==='confirm'||k==='offset'),invalid);
  const rows=await env.DB.prepare(`SELECT ${projection},
    sum(c.answer IS NULL AND c.deferred IS NULL AND a.generation=c.generation AND a.active=1) OVER () AS waiting,
    sum(c.answer IS NOT NULL AND c.decision IS NULL) OVER () AS returned,
    sum(c.answer IS NULL AND c.deferred IS NOT NULL AND a.generation=c.generation AND a.active=1) OVER () AS paused
    ${source} WHERE ${scope(u)}
    ORDER BY CASE WHEN c.closed IS NOT NULL THEN 4
      WHEN c.answered IS NOT NULL THEN ${isOwner(u)?0:3}
      WHEN a.active=0 OR a.generation<>c.generation THEN 3
      WHEN c.deferred IS NOT NULL THEN 2 ELSE 1 END,
      coalesce(c.closed,c.answered,c.deferred,c.asked) DESC,c.id DESC LIMIT 21 OFFSET ?`)
    .bind(...viewer(u),offset).all<Prompt & {waiting:number; returned:number; paused:number}>();
  const items=rows.results.slice(0,20).map(({waiting,returned,paused,...p})=>{ checkPrompt(p); return p; });
  const first=rows.results[0];
  return Response.json({items,more:rows.results.length>20,waiting:first?.waiting??0,
    returned:first?.returned??0,deferred:first?.paused??0});
}

type Ask = { id:string; generation:number; draft:string; rev:number; base:string; topic:string; question:string;
  evidence:string; origin:Prompt['origin'] };
// The sender never specifies a recipient. The accepted revision determines identity,
// generation and the field. Do not reopen a closed question without new evidence.
async function create(env: Env,u: Session,q: Ask) {
  const {id,draft,rev,base,topic,question,evidence,origin}=q;
  const result=await env.DB.prepare(`INSERT INTO team_confirmations
    (id,draft,rev,recipient,generation,origin,topic,question,evidence,asked)
    SELECT ?,r.id,r.rev,r.author,a.generation,?,?,?,?,unixepoch()
    FROM revisions r JOIN members a ON a.id=r.author
    WHERE r.id=? AND r.rev=? AND r.base=? AND r.kind IN ('new_car','edit_car')
      AND r.action='accept' AND r.status='accepted' AND r.actor='owner' AND r.actor<>r.author
      AND a.active=1 AND a.generation=? AND a.role='contributor' AND ${session}
      AND NOT EXISTS (SELECT 1 FROM revisions n WHERE r.id=n.id AND n.rev>r.rev)
      AND (?='@draft' OR (?='@images' AND json_array_length(r.payload,'$.images')>0)
        OR EXISTS (SELECT 1 FROM json_each(r.payload,'$.fields') f WHERE f.key=?))
      AND NOT EXISTS (SELECT 1 FROM team_confirmations old
        JOIN revisions prev ON prev.id=old.draft AND prev.rev=old.rev
        WHERE old.recipient=r.author AND (prev.id=r.id OR
          (prev.kind='edit_car' AND r.kind='edit_car' AND prev.target=r.target))
        AND (old.topic=? OR old.question=?)
        AND ((old.closed IS NULL AND (old.generation=a.generation OR old.answered IS NOT NULL))
          OR ?='' OR old.evidence=?))
    ON CONFLICT DO NOTHING`)
    .bind(id,origin,topic,question,evidence,draft,rev,base,q.generation,...grant(u),
      topic,topic,topic,topic,question,evidence,evidence).run();
  return result.meta.changes===1;
}

export async function suggestAfterAcceptance(env: Env,u: Session,draft:string,rev:number,base:string,payload: Payload,generation?:number) {
  if (!isOwner(u)) return;
  const prompts=conflictPrompts(payload);
  if (!prompts.length || !generation) return;
  let sent=false;
  for (const tip of prompts) {
    if (await create(env,u,{...tip,generation,id:crypto.randomUUID(),draft,rev,base,origin:'rule',evidence:''})) sent=true;
  }
  return sent ? 'sent' : 'unchanged';
}

// Reuse the same private, expiring transport quota. A non-UUID namespace and a
// content hash prevent these chunks being attached to (or read as) a draft.
const fresh=`updated>unixepoch()-${stagingLifetimeSeconds}`;
const partsKey=`actor=? AND generation=? AND draft=? AND photo=?`;
const key=(u: Session,id:string,sha:string)=>[...who(u),'confirm:'+id,sha];
const photoAccess=`EXISTS (SELECT 1 FROM team_confirmations c WHERE c.id=? AND c.answer IS NULL
  AND ${recipient} AND ${reader} AND ${session})`;
async function stage(env:Env,u:Session,id:string,v: Record<string,unknown>) {
  only(v,['id','action','part','chunk','sha','checked']);
  const {part,chunk,sha}=v;
  check(v.checked===true && validHash(sha) && typeof part==='number' && Number.isInteger(part) &&
    part>=0 && part<maxParts && typeof chunk==='string' && chunk.length>=4 && chunk.length<=pieceLength &&
    chunk.length%4===0 && /^[A-Za-z0-9+/]+={0,2}$/.test(chunk),'请核对预览、隐私和图片分段。');
  const auth=[id,...who(u),...grant(u)];
  await env.DB.prepare(`DELETE FROM gallery_staging WHERE NOT (${fresh}) AND ${photoAccess}`).bind(...auth).run();
  // There is a single optional photo per answer. Replacing it abandons only
  // this member's previous, incomplete transfer for this question.
  if (part===0) await env.DB.prepare(`DELETE FROM gallery_staging WHERE actor=? AND generation=? AND draft=?
    AND photo<>? AND ${photoAccess}`).bind(...key(u,id,sha),...auth).run();
  const result=await env.DB.prepare(`INSERT INTO gallery_staging(rowid,actor,generation,draft,photo,part,chunk,updated)
    SELECT 1+(random() & 4503599627370495),?,?,?,?,?,?,unixepoch() WHERE ${photoAccess}
    AND (SELECT count(*) FROM gallery_staging WHERE ${partsKey} AND ${fresh} AND part<?)=?
    AND (SELECT count(*) FROM gallery_staging WHERE actor=? AND ${fresh}
      AND NOT (generation=? AND draft=? AND photo=? AND part=?))<?
    ON CONFLICT(actor,generation,draft,photo,part) DO UPDATE SET updated=excluded.updated
      WHERE gallery_staging.chunk=excluded.chunk`)
    .bind(...key(u,id,sha),part,chunk,...auth,...key(u,id,sha),part,part,...key(u,id,sha),part,maxStagedParts).run();
  check(result.meta.changes===1,'未能暂存，请核对图片权限、答复进度或暂存额度。',409);
  return Response.json({id,sha,part});
}
async function readPicture(env:Env,u:Session,id:string,sha:string) {
  const rows=await env.DB.prepare(`SELECT part,chunk,CAST(rowid AS TEXT) AS marker FROM gallery_staging
    WHERE ${partsKey} AND ${fresh} AND ${photoAccess} ORDER BY part LIMIT ?`)
    .bind(...key(u,id,sha),id,...who(u),...grant(u),maxParts+1).all<{part:number;chunk:string;marker:string}>();
  check(rows.results.length>0 && rows.results.length<=maxParts &&
    rows.results.every((r,i)=>r.part===i && (i===rows.results.length-1 || r.chunk.length===pieceLength)),
    '图片暂存不完整，请重新预览并上传。',409);
  const content=rows.results.map(r=>r.chunk).join('');
  check(/^[A-Za-z0-9+/]+={0,2}$/.test(content),invalid);
  const bytes=fromBase64(content);
  check(bytes.length<=maxBytes && toBase64(bytes)===content && await imageHash(bytes)===sha,'预览图不一致，请重新选择。');
  jpeg(bytes);
  return {stamp:rows.results.map(r=>r.marker).join(','),length:content.length};
}

export async function writeConfirmation(env:Env,u:Session,body:unknown) {
  check(record(body) && isId(body.id),invalid);
  const {id,action}=body;
  if (action==='ask') {
    check(isOwner(u),'仅站长可发起确认。',403);
    only(body,['id','action','draft','rev','base','generation','topic','origin','question','evidence']);
    const {draft,rev,base,generation,origin}=body;
    check(isId(draft) && typeof rev==='number' && Number.isSafeInteger(rev) && rev>0 &&
      typeof generation==='number' && Number.isSafeInteger(generation) && generation>0 &&
      validHash(base) && (origin==='owner'||origin==='ai'),invalid);
    const topic=clean(body.topic,128,true),question=visibleText(clean(body.question,600,true));
    const evidence=visibleText(clean(body.evidence,360));
    const created=await create(env,u,{id,draft,rev,base,generation,topic,origin,question,evidence});
    if (!created) {
      const previous=await env.DB.prepare(`SELECT c.id ${source} WHERE c.id=? AND c.draft=? AND c.rev=?
        AND r.base=? AND c.generation=? AND c.topic=? AND c.origin=? AND c.question=? AND c.evidence=? AND ${session}`)
        .bind(id,draft,rev,base,generation,topic,origin,question,evidence,...grant(u)).first();
      check(previous,'未重复发送。请核对已采纳稿件、作者和已有确认。同一问题结案后仅凭新依据再次发起。',409);
    }
  } else if (action==='close') {
    only(body,['id','action','decision','answered']);
    const {decision,answered}=body;
    check(isOwner(u),'仅站长可登记处理结果。',403);
    check(typeof decision==='string' && Object.hasOwn(decisions,decision) &&
      typeof answered==='number' && Number.isSafeInteger(answered),invalid);
    await env.DB.prepare(`UPDATE team_confirmations SET decision=?,closed=unixepoch()
      WHERE id=? AND answered=? AND decision IS NULL AND ${session}`)
      .bind(decision,id,answered,...grant(u)).run();
    const p=await get(env,u,id);
    check(p.answered===answered && p.decision===decision,stale,409);
    return Response.json(p);
  } else {
    check(u.role==='contributor',missing,403);
    if (action==='part') return stage(env,u,id,body);
    if (action==='later') {
      only(body,['id','action']);
      await env.DB.prepare(`UPDATE team_confirmations AS c SET deferred=unixepoch()
        WHERE id=? AND answer IS NULL AND deferred IS NULL AND ${scope(u)}`)
        .bind(id,...viewer(u)).run();
      const p=await get(env,u,id);
      check(p.deferred && !p.answer,stale,409);
      return Response.json(p);
    }
    only(body,['id','action','note','sha','checked']);
    check(typeof action==='string' && Object.hasOwn(answers,action),invalid);
    const sha=body.sha??null;
    if (sha!==null) check(action==='add' && body.checked===true && validHash(sha),invalid);
    else check(body.checked===undefined,invalid);
    const note=clean(body.note,800,action!=='keep' && !sha);
    const before=await get(env,u,id);
    if (!before.answer) {
      const image=sha?await readPicture(env,u,id,sha):null;
      const parts=`FROM gallery_staging WHERE ${partsKey} AND ${fresh} ORDER BY part`;
      const assembled=`(SELECT group_concat(chunk,'') FROM (SELECT chunk ${parts}))`;
      const guard=`AND ${reader} AND (SELECT coalesce(sum(length(photo)),0) FROM team_confirmations)+?<=20000000
        AND (SELECT group_concat(marker) FROM (SELECT rowid AS marker ${parts}))=?`;
      const sql=`UPDATE team_confirmations AS c SET answer=?,note=?,answered=unixepoch(),sha=?,photo=${sha?assembled:'NULL'},
        decision=CASE WHEN ?='keep' THEN 'retain' END,closed=CASE WHEN ?='keep' THEN unixepoch() END
        WHERE c.id=? AND c.answer IS NULL AND ${scope(u)} ${sha?guard:''}`;
      const photoKey=sha?key(u,id,sha):[];
      const change=await env.DB.prepare(sql)
        .bind(action,note,sha,...photoKey,action,action,id,...viewer(u),
          ...(image?[image.length,...photoKey,image.stamp]:[])).run();
      if (change.meta.changes===1) {
        // Never turn an already saved answer into a retry if cleanup is interrupted.
        await env.DB.prepare(`DELETE FROM gallery_staging WHERE actor=? AND generation=? AND draft=? AND ${session}`)
          .bind(...who(u),'confirm:'+id,...grant(u)).run().catch(()=>undefined);
      }
    }
    const after=await get(env,u,id);
    check(after.answer===action && after.note===note && after.sha===sha,
      sha?'答复未匹配，请核对图片权限、空间及已有答复。':stale,409);
    return Response.json(after);
  }
  return Response.json(await get(env,u,id));
}
