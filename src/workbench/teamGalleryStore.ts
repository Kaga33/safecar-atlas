import { type Env, type Session } from './teamAuth';
import { check, editable, isId, only, teamBase, type Entry, type Payload } from './teamContract';
import { maxBytes, pieceLength, validHash, type FileRow } from './teamGallery';
import { fromBase64, imageHash, jpeg } from './teamImage';

const active = `s.hash=? AND s.expires>unixepoch() AND m.id=? AND m.generation=?
  AND m.active=1 AND s.generation=m.generation`;
const readers = `EXISTS (SELECT 1 FROM sessions s JOIN members m ON s.member=m.id
  WHERE ${active} AND (m.role='admin' OR EXISTS (
    SELECT 1 FROM gallery_readers g WHERE g.member=m.id AND g.generation=m.generation)))`;
const current = `NOT EXISTS (SELECT 1 FROM revisions v WHERE v.id=r.id AND v.rev>r.rev)`;
const authoring = `EXISTS (SELECT 1 FROM revisions r WHERE r.id=? AND r.rev=? AND r.author=? AND r.base=?
  AND r.status IN ('draft','returned') AND ${current})`;
const denied = '图片不可用，请核对成员权限和稿件状态';
const stale = '资料或权限已变化，请刷新后再添加图片';
const grant = (u: Session) => [u.hash,u.id,u.generation];
const chunkPattern = /^[A-Za-z0-9+/]+={0,2}$/;

export async function allowedGallery(env: Env, user: Session) {
  const record = await env.DB.prepare(`SELECT 1 AS ok WHERE ${readers}`).bind(...grant(user)).first();
  return !!record;
}

// A survey grant and a draft grant are deliberately independent.
export async function surveyViews(env: Env, user: Session, num: string, image: string | null, cursor: string | null) {
  const number = Number(num);
  check(Number.isSafeInteger(number) && number>0 && String(number) === num,denied);
  const access = `EXISTS (SELECT 1 FROM sessions s JOIN members m ON s.member=m.id WHERE ${active}
    AND (m.role='admin' OR EXISTS (
      SELECT 1 FROM survey_readers g WHERE g.number=v.number AND g.member=m.id AND g.generation=m.generation)))`;
  if (image === null) {
    check(cursor === null,denied);
    const rows = await env.DB.prepare(
      `SELECT v.position,v.width,v.height,v.caption,v.sha,v.preview FROM survey_views v
       WHERE v.number=? AND ${access} ORDER BY v.position`,
    ).bind(number,...grant(user)).all();
    return Response.json({number, images: rows.results});
  }
  const position = Number(image);
  check(Number.isSafeInteger(position) && position>0 && String(position)===image, denied);
  // Keep large lossless comparisons out of a single Worker / gateway response.
  const start = Number(cursor ?? '0');
  check(Number.isInteger(start) && start>=0 && start<80 && String(start)===(cursor ?? '0'),denied);
  const parts = await env.DB.prepare(
    `SELECT v.sha,v.bytes,p.part,p.chunk FROM survey_views v JOIN survey_view_parts p USING(number,position)
     WHERE v.number=? AND v.position=? AND p.part>=? AND ${access} ORDER BY p.part LIMIT 8`,
  ).bind(number,position,start,...grant(user)).all<{sha:string;bytes:number;part:number;chunk:string}>();
  check(parts.results.length,denied,404);
  check(parts.results.every((p,i)=>p.part===start+i && p.chunk.length<=80000),denied,409);
  const { sha, bytes } = parts.results[0];
  return Response.json({number,position,sha,bytes,start,next:parts.results[7]?.part ?? null,
    content:parts.results.slice(0,7).map(x=>x.chunk).join('')});
}

export async function getGalleryFile(env: Env, user: Session, id: string, draft: string | null) {
  check(isId(id) && isId(draft),denied);
  const file = await env.DB.prepare(
    `SELECT f.photo,f.sha,f.width,f.height,f.content FROM gallery_files f
     WHERE f.photo=? AND f.draft=? AND ${readers} AND EXISTS (
       SELECT 1 FROM revisions r WHERE r.id=f.draft AND r.author=f.actor AND r.base=f.base
       AND r.kind=f.kind AND r.target=f.target AND ${current} AND
       ((r.author=? AND r.base=? AND r.status IN ('draft','returned')) OR EXISTS (
         SELECT 1 FROM json_each(r.payload,'$.images') j WHERE json_extract(j.value,'$.photo')=f.photo
       )))`,
  ).bind(id,draft,...grant(user),user.id,teamBase).first<FileRow>();
  check(file,denied,404);
  return Response.json(file);
}

// Only the owner of a saved draft can attach a new, explicitly reviewed preview.
// Split uploads stay under the existing 32 KiB limit on both gateways.
export async function uploadPart(env: Env,user: Session,item: Entry | null,raw: unknown) {
  only(raw,['draft','rev','base','photo','part','count','chunk','sha','checked']);
  const { draft,rev,base,photo,part,count,chunk,sha,checked } = raw;
  check(item && user.id===item.author && item.id===draft && editable(item.status),
    denied,403);
  check(rev===item.rev && item.base===teamBase && base===teamBase && !!teamBase,stale,409);
  check(checked===true && isId(photo) && validHash(sha) && typeof part==='number' && Number.isSafeInteger(part) &&
    typeof count==='number' && Number.isSafeInteger(count) && count>0 && count<=maxBytes*4/3/pieceLength &&
    part>=0 && part<count && typeof chunk==='string' && chunk.length<=pieceLength && chunk.length%4===0 &&
    chunkPattern.test(chunk) && (part===count-1 || (chunk.length===pieceLength && !chunk.includes('='))),
    '图片分段不完整，请重新选择');
  const db=env.DB;
  const auth = [...grant(user),item.id,item.rev,item.author,teamBase];
  const key = [user.id,user.generation,item.id,photo];
  const duplicate = await db.prepare(
    `SELECT photo,width,height,sha FROM gallery_files WHERE actor=? AND draft=? AND sha=? AND ${readers} AND ${authoring}`,
  ).bind(user.id,item.id,sha,...auth).first();
  if (duplicate) return Response.json({ ready: duplicate });
  if (part===0) {
    check(await allowedGallery(env,user),denied,403);
    // Only expired transport fragments, never original files or revision history.
    await db.prepare('DELETE FROM gallery_staging WHERE updated < unixepoch()-86400').run();
  }
  const saved=await db.prepare(
    `INSERT INTO gallery_staging(actor,generation,draft,photo,part,chunk,updated)
     SELECT ?,?,?,?,?,?,unixepoch() WHERE ${readers} AND ${authoring}
       AND (SELECT count(*) FROM gallery_staging WHERE actor=?)<96
       AND (SELECT count(*) FROM gallery_files WHERE draft=?)<36
       AND (SELECT coalesce(sum(bytes),0) FROM gallery_files) < 150000000
     ON CONFLICT(actor,generation,draft,photo,part) DO UPDATE SET updated=unixepoch()
       WHERE gallery_staging.chunk=excluded.chunk`,
  ).bind(...key,part,chunk,...auth,user.id,item.id).run();
  check(saved.meta.changes===1,'分段未保存，请刷新核对稿件、权限或图片容量',409);
  if (part!==count-1) return Response.json({part,photo});
  const rows=await db.prepare(
    'SELECT part,chunk FROM gallery_staging WHERE actor=? AND generation=? AND draft=? AND photo=? ORDER BY part',
  ).bind(...key).all<{part:number;chunk:string}>();
  check(rows.results.length===count && rows.results.every((row,i)=>row.part===i), '缺少图片分段，请重试');
  const content=rows.results.map(p=>p.chunk).join('');
  const data=fromBase64(content);
  check(data.length<=maxBytes && await imageHash(data)===sha, '图片传输不完整');
  const {width,height}=jpeg(data);
  const added=await db.prepare(
    `INSERT INTO gallery_files(photo,actor,draft,target,kind,base,sha,bytes,width,height,content,updated)
     SELECT ?,?,?,?,?,?,?,?,?,?,?,unixepoch() WHERE ${readers} AND ${authoring}
      AND (SELECT count(*) FROM gallery_files WHERE draft=?)<36
      AND (SELECT coalesce(sum(bytes),0) FROM gallery_files)+? <= 150000000
     ON CONFLICT DO NOTHING`,
  ).bind(photo,user.id,item.id,item.target,item.kind,teamBase,sha,data.length,width,height,content,
    ...auth,item.id,data.length).run();
  check(added.meta.changes===1,stale,409);
  await db.prepare('DELETE FROM gallery_staging WHERE actor=? AND generation=? AND draft=? AND photo=?').bind(...key).run();
  return Response.json({ready:{photo,width,height,sha}});
}

export async function verifyAttachments(env:Env, author:string, id:string, kind:string, target:string, payload:Payload) {
  const ids = payload.images?.flatMap(i => i.photo ? [i.photo] : []) ?? [];
  if (!ids.length) return;
  const found=await env.DB.prepare(
    `SELECT photo FROM gallery_files WHERE actor=? AND draft=? AND kind=? AND target=? AND base=?`,
  ).bind(author,id,kind,target,teamBase).all<{photo:string}>();
  check(ids.every(photo=>found.results.some(r=>r.photo===photo)), '图片不属于当前申请，请重新选择',409);
}
