import { type Env, type Session } from './teamAuth';
import { check, editable, isId, only, Problem, teamBase, type Entry, type Payload } from './teamContract';
import { displaySource, legacyGallerySource, maxBytes, maxParts, maxStagedParts, pieceLength, stagingLifetimeSeconds, validHash, validUploadStamp,
  type FileRow, type PendingUpload } from './teamGallery';
import { fromBase64, imageHash, jpeg, prefixDigest } from './teamImage';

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
const transfer = 'actor=? AND generation=? AND draft=? AND photo=?';
const cutoff = 'unixepoch()-' + stagingLifetimeSeconds;
const freshPart = 'updated>'+cutoff;
// SQLite can immediately reuse deleted rowids. Give each staging write a fresh
// safe integer so replacing even a single part in the same second invalidates
// the old snapshot. The marker is a concurrency check, never an access grant.
const freshMarker = '1 + (random() & 4503599627370495)';
const sameUpload = `(SELECT coalesce(group_concat(marker),'')=? FROM (
  SELECT rowid AS marker FROM gallery_staging WHERE ${transfer} AND ${freshPart} ORDER BY part))`;
const draftLimit = 36;
const storageLimit = 150000000;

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

// A reload loses the in-memory upload ID. Show only the author's own transport
// metadata for this editable revision, never the fragments or their contents.
export async function pendingUploads(env: Env, user: Session, query: URLSearchParams) {
  const draft = query.get('draft'), rev = Number(query.get('rev'));
  check(isId(draft) && Number.isSafeInteger(rev) && rev > 0 && String(rev)===query.get('rev') &&
    teamBase && query.get('base') === teamBase, stale, 409);
  const photo=query.get('resume');
  if(photo!==null){
    check(isId(photo),denied);
    const rows=await env.DB.prepare(
      `SELECT p.part,p.chunk,CAST(p.rowid AS TEXT) AS marker
       FROM (SELECT 1 WHERE ${readers} AND ${authoring}) AS permitted
       LEFT JOIN gallery_staging p ON p.actor=? AND p.generation=? AND p.draft=? AND p.photo=? AND p.${freshPart}
       ORDER BY p.part LIMIT ${maxParts+1}`,
    ).bind(...grant(user),draft,rev,user.id,teamBase,user.id,user.generation,draft,photo)
      .all<{part:number|null;chunk:string;marker:string}>();
    check(rows.results.length,denied,403);
    const parts=rows.results.filter(p=>p.part!==null);
    check(parts.length<=maxParts && parts.every((p,i)=>p.part===i),'暂存分段不连续，无法续传。请查看未完成上传，核对后释放剩余暂存并重新上传。',409);
    return Response.json({draft,rev,base:teamBase,photo,parts:parts.length,stamp:parts.map(p=>p.marker).join(','),
      digest:await prefixDigest(parts.map(p=>p.chunk).join(''))});
  }
  const rows = await env.DB.prepare(
    `SELECT p.photo,p.part,p.updated,CAST(p.rowid AS TEXT) AS marker
     FROM (SELECT 1 WHERE ${readers} AND ${authoring}) AS permitted
     LEFT JOIN gallery_staging p ON p.actor=? AND p.generation=? AND p.draft=? AND p.${freshPart}
     ORDER BY p.photo,p.part`,
  ).bind(...grant(user),draft,rev,user.id,teamBase,user.id,user.generation,draft)
    .all<{photo:string|null;part:number;updated:number;marker:string}>();
  check(rows.results.length, denied, 403);
  const uploads:PendingUpload[]=[];
  for (const {photo,part,updated,marker} of rows.results) {
    if(!photo)continue;
    let row=uploads.at(-1);
    if(row?.photo!==photo) {
      row={photo,parts:0,updated,stamp:''};
      uploads.push(row);
    }
    if(part!==row.parts)row.hasGap=true;
    row.stamp+=(row.parts?',':'')+marker;
    row.parts++;
    row.updated=Math.max(updated,row.updated);
  }
  return Response.json({draft,rev,base:teamBase,uploads:uploads.sort((a,b)=>b.updated-a.updated)});
}

// Only the owner of a saved draft can attach a new, explicitly reviewed preview.
// Split uploads stay under the existing 32 KiB limit on both gateways.
export async function uploadPart(env: Env,user: Session,item: Entry | null,raw: unknown) {
  only(raw,['draft','rev','base','photo','part','count','chunk','sha','checked','bytes','discard','stamp']);
  const { draft,rev,base,photo,part,count,chunk,sha,checked,bytes,discard,stamp } = raw;
  check(item && user.id===item.author && item.id===draft && editable(item.status),
    denied,403);
  check(rev===item.rev && item.base===teamBase && base===teamBase && !!teamBase,stale,409);
  check(checked===true && isId(photo),'请核对并确认图片操作');
  const db=env.DB;
  const auth = [...grant(user),item.id,item.rev,item.author,teamBase];
  const key = [user.id,user.generation,item.id,photo];
  if (discard !== undefined) {
    only(raw,['draft','rev','base','photo','checked','discard']);
    only(discard,['parts','updated','stamp']);
    const { parts, updated, stamp } = discard;
    check(typeof parts==='number' && Number.isSafeInteger(parts) && parts>0 && parts<=maxParts &&
      typeof updated==='number' && Number.isSafeInteger(updated) && updated>0 &&
      validUploadStamp(stamp,parts),'请重新查看未完成上传');
    // A different window may have continued this upload since the list was read.
    const removed = await db.prepare(
      `DELETE FROM gallery_staging WHERE ${transfer} AND ${freshPart} AND ${readers} AND ${authoring}
       AND (SELECT count(*)=? AND max(updated)=? FROM gallery_staging WHERE ${transfer} AND ${freshPart})
       AND ${sameUpload}`,
    ).bind(...key,...auth,parts,updated,...key,stamp,...key).run();
    check(removed.meta.changes===parts,'上传进度、稿件或权限已变化，请重新查看未完成上传',409);
    return Response.json({draft,rev,photo,removed:parts});
  }
  check(validHash(sha) && typeof part==='number' && Number.isSafeInteger(part) &&
    typeof count==='number' && Number.isSafeInteger(count) && count>0 && count<=maxParts &&
    part>=0 && part<count && typeof chunk==='string' && chunk.length<=pieceLength && chunk.length%4===0 &&
    chunkPattern.test(chunk) && (part===count-1 || (chunk.length===pieceLength && !chunk.includes('='))),
    '图片分段不完整，请重新选择');
  // Older clients send only a part count. The assembled bytes are always
  // checked again at the write boundary, regardless of the size hint.
  const partBytes = pieceLength * 3 / 4;
  const size = bytes===undefined ? (count-1)*partBytes+1 : bytes;
  check(typeof size==='number' && Number.isSafeInteger(size) && Math.ceil(size / partBytes)===count,
    '图片大小与分段数不符，请重新选择');
  check(stamp===undefined || validUploadStamp(stamp,part) ||
    (part===count-1 && validUploadStamp(stamp,count)),'上传进度已变化，请重新核对',409);
  const duplicate = await db.prepare(
    `SELECT photo,width,height,sha FROM gallery_files WHERE actor=? AND draft=? AND sha=? AND ${readers} AND ${authoring}`,
  ).bind(user.id,item.id,sha,...auth).first();
  if (duplicate) return Response.json({ ready: duplicate });
  if (part===0) check(await allowedGallery(env,user),denied,403);
  // Resuming may skip part zero. Reclaim only expired transport fragments,
  // and only on an authorized write. Progress reads never modify storage.
  await db.prepare(`DELETE FROM gallery_staging WHERE updated<=${cutoff} AND ${readers} AND ${authoring}`)
    .bind(...auth).run();
  // Include every part still needed by this transfer, without double counting
  // an identical retry. Keep the limit in the conditional insert itself.
  const occupied = `(SELECT count(*) FROM gallery_staging WHERE actor=? AND ${freshPart}
    AND NOT (generation=? AND draft=? AND photo=? AND part<?))`;
  const files = '(SELECT count(*) FROM gallery_files WHERE draft=?)';
  const storage = '(SELECT coalesce(sum(bytes),0) FROM gallery_files)';
  const saved=await db.prepare(
    `INSERT INTO gallery_staging(rowid,actor,generation,draft,photo,part,chunk,updated)
     SELECT ${freshMarker},?,?,?,?,?,?,unixepoch() WHERE ${readers} AND ${authoring}
       AND NOT EXISTS (SELECT 1 FROM gallery_files WHERE photo=?)
       AND ${occupied}+? <= ${maxStagedParts}
       AND ${files} < ${draftLimit} AND ${storage}+? <= ${storageLimit}
       AND (SELECT count(*) FROM gallery_staging WHERE ${transfer} AND ${freshPart} AND part<?)=?
       ${stamp===undefined?'':'AND '+sameUpload}
     ON CONFLICT(actor,generation,draft,photo,part) DO UPDATE SET rowid=excluded.rowid,updated=unixepoch()
       WHERE gallery_staging.chunk=excluded.chunk RETURNING CAST(rowid AS TEXT) AS marker`,
  ).bind(...key,part,chunk,...auth,photo,...key,count,count,item.id,size,...key,part,part,
    ...(stamp===undefined?[]:[stamp,...key])).first<{marker:string}>();
  if (!saved) {
    const usage=await db.prepare(
      `SELECT ${occupied} AS used,${files} AS files,${storage} AS bytes WHERE ${readers} AND ${authoring}`,
    ).bind(...key,count,item.id,...auth).first<{used:number;files:number;bytes:number}>();
    check(usage,stale,409);
    const remaining=maxStagedParts-usage.used;
    check(count<=remaining,`本图需 ${count} 段，当前可用 ${remaining} 段。请查看未完成上传，在对应稿件释放暂存，或等分段满 24 小时后重试。`,409);
    check(usage.files<draftLimit,`本稿已累计上传 ${draftLimit} 张图片，请联系站长核对。`,409);
    check(usage.bytes+size<=storageLimit,'团队图片空间不足，请裁小图片或联系站长。',409);
    throw new Problem('分段未保存，请从头重试或重新选择图片',409);
  }
  if (part!==count-1) return Response.json({part,photo,...(stamp===undefined?{}:{marker:saved.marker})});
  const rows=await db.prepare(
    `SELECT part,chunk,CAST(rowid AS TEXT) AS marker FROM gallery_staging WHERE ${transfer} AND ${freshPart} ORDER BY part`,
  ).bind(...key).all<{part:number;chunk:string;marker:string}>();
  check(rows.results.length===count && rows.results.every((row,i)=>row.part===i), '缺少图片分段，请重试');
  const completedStamp=rows.results.map(p=>p.marker).join(',');
  check(rows.results[part].marker===saved.marker &&
    (stamp===undefined || rows.results.slice(0,part).map(p=>p.marker).join(',')===stamp.split(',').slice(0,part).join(',')),
    '上传进度已变化，请重新核对',409);
  const content=rows.results.map(p=>p.chunk).join('');
  const data=fromBase64(content);
  check(data.length<=maxBytes && (bytes===undefined || bytes===data.length) && await imageHash(data)===sha, '图片传输不完整');
  const {width,height}=jpeg(data);
  const added=await db.prepare(
    `INSERT INTO gallery_files(photo,actor,draft,target,kind,base,sha,bytes,width,height,content,updated)
     SELECT ?,?,?,?,?,?,?,?,?,?,assembled.content,unixepoch() FROM (
       SELECT group_concat(chunk,'') AS content,group_concat(marker) AS stamp FROM (
         SELECT rowid AS marker,chunk FROM gallery_staging WHERE ${transfer} AND ${freshPart} ORDER BY part)
     ) AS assembled WHERE ${readers} AND ${authoring}
      AND ${files} < ${draftLimit} AND ${storage}+? <= ${storageLimit}
      AND assembled.stamp=? AND assembled.content=?
     ON CONFLICT DO NOTHING`,
  ).bind(photo,user.id,item.id,item.target,item.kind,teamBase,sha,data.length,width,height,
    ...key,...auth,item.id,data.length,completedStamp,content).run();
  check(added.meta.changes===1,stale,409);
  await db.prepare(`DELETE FROM gallery_staging WHERE ${transfer} AND ${freshPart} AND ${sameUpload}`)
    .bind(...key,completedStamp,...key).run();
  return Response.json({ready:{photo,width,height,sha}});
}

export async function verifyAttachments(env:Env, author:string, id:string, kind:string, target:string, payload:Payload) {
  const ids = payload.images?.flatMap(i => i.photo ? [i.photo] : []) ?? [];
  if (!ids.length) return;
  const found=await env.DB.prepare(
    `SELECT photo FROM gallery_files WHERE actor=? AND draft=? AND kind=? AND target=? AND base=?`,
  ).bind(author,id,kind,target,teamBase).all<{photo:string}>();
  check(ids.every(photo=>found.results.some(r=>r.photo===photo)), '图片不属于当前申请，请重新选择',409);
  // Let an existing proposal with an old free-text credit pass through intact.
  // The latest revision must already propose this specific photo for display.
  // A new upload, a proof or a withdrawn proposal cannot use that exception.
  const legacy = payload.images?.filter(i => i.photo && i.usage==='gallery' && !displaySource(i.source));
  if (!legacy?.length) return;
  const prior = await env.DB.prepare(
    `SELECT json_extract(img.value,'$.photo') AS photo, json_extract(img.value,'$.source') AS source
     FROM (SELECT payload FROM revisions WHERE author=? AND id=? AND kind=? AND target=? AND base=?
           ORDER BY rev DESC LIMIT 1) r, json_each(r.payload,'$.images') img
     WHERE json_extract(img.value,'$.usage')='gallery'`,
  ).bind(author,id,kind,target,teamBase).all<{photo:string;source:string}>();
  check(legacy.every(i => legacyGallerySource(i.source) &&
    prior.results.some(p => p.photo===i.photo && p.source===i.source)),
    '请逐张选择图片来源并确认展示许可，未获授权的图片只能用于核对');
}
