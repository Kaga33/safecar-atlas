import {
  callback,
  configuration,
  digest,
  getSession,
  identity,
  logout,
  now,
  startLogin,
  type Env,
  type Session,
} from './teamAuth';
import {
  check,
  isId,
  nextStatus,
  only,
  Problem,
  record,
  teamBase,
  text,
  validatePayload,
  type Action,
  type Entry,
  type Kind,
  type Member,
  type Payload,
  type Status,
} from './teamContract';
import { transferContents } from './teamTransfer';
import { publishIssue, requiresSpecialReview } from './teamPublishCandidate';
import { publishGitHub } from './teamPublishGitHub';
import { publishRecord, type Instruction } from './teamPublishRepo';
import { peerReviewAccess } from './teamPeer';
import { annotateReceipt, independentAcceptance, recordReceipt } from './teamReceipt';
import { annotateDrafts } from './teamPublication';
import { getRoundup, summarize } from './teamRoundup';
import { surveyBoard, surveyDecision } from './teamSurveyStore';
import { allowedGallery, getGalleryFile, pendingUploads, surveyViews, uploadPart, verifyAttachments } from './teamGalleryStore';
import { galleryKey } from './teamGallery';
import { readConfirmations, suggestAfterAcceptance, writeConfirmation } from './teamConfirmationStore';
import { bodyLimit, entryOrigin, entryPath, mobileCookie, readBytes, routeAllowed, tokenPattern } from './teamTransport';

declare const __TEAM_STYLE_HASH__: string;
declare const __TEAM_PUBLIC_ASSETS__: string[];

const activeSession = `EXISTS (SELECT 1 FROM sessions s JOIN members m ON m.id=s.member
  WHERE s.hash=? AND s.expires>unixepoch() AND s.generation=m.generation AND m.active=1)`;
const capacity = '(SELECT count(*) FROM members WHERE active=1)<5';
const conflict = '资料或权限已变化，请刷新后核对。未覆盖其他人的修改。';
const summary = `r.id,r.rev,r.base,r.kind,r.target,r.author,m.name,r.status,r.updated,
  json_extract(r.payload,'$.title') AS title`;
const latest = 'NOT EXISTS (SELECT 1 FROM revisions v WHERE v.id=r.id AND v.rev>r.rev)';
const filters = {
  all: '',
  mine: ' AND r.author=?',
  review: " AND r.base=? AND r.status IN ('submitted','reviewing')",
  writing: " AND r.base=? AND r.status IN ('draft','returned')",
  frozen: " AND r.base<>? AND r.status IN ('draft','returned','submitted','reviewing')",
  accepted: " AND r.status='accepted'",
};
async function readBody(req: Request, limit = bodyLimit) {
  check(req.headers.get('Content-Type')?.split(';')[0] === 'application/json' && req.body, '仅支持 JSON');
  const bytes = await readBytes(req, limit);
  check(bytes, '请求过大', 413);
  let body: unknown;
  try {
    body = JSON.parse(new TextDecoder('utf-8', { fatal: true }).decode(bytes));
  } catch {
    throw new Problem('无法读取请求');
  }
  check(record(body), '请求格式不正确');
  return body;
}

function memberName(value: unknown) {
  const name = text(value, 24, true).trim();
  check(!/[\n\u2028\u2029]/.test(name) && /[^\s\p{Cf}]/u.test(name), '请填写单行可见的署名');
  return name;
}

async function members(env: Env, user: Session, req: Request) {
  check(user.role === 'admin', '仅站长可管理成员', 403);
  const db = env.DB;
  if (req.method === 'POST') {
    const body = await readBody(req);
    if (body.action === 'add') {
      only(body, ['action', 'name', 'subject']);
      const name = memberName(body.name);
      const subject = await identity(env, text(body.subject, 128, true).trim());
      const added = await db
        .prepare(
          `INSERT INTO members(id,identity,name,role)
        SELECT ?,?,?,'contributor' WHERE ${capacity} AND ${activeSession} ON CONFLICT DO NOTHING`,
        )
        .bind(crypto.randomUUID(), subject, name, user.hash)
        .run();
      check(added.meta.changes === 1, '请核对成员名、用户编号是否重复，或是否已满 5 人', 409);
    } else if (body.action === 'rename') {
      only(body, ['action', 'id', 'generation', 'previousName', 'name']);
      check(isId(body.id) && Number.isSafeInteger(body.generation), '成员信息不正确');
      const previous = text(body.previousName, 24, true);
      const name = memberName(body.name);
      check(name !== previous, '请填写新的署名');
      // Compare both fields atomically. A rename must not invalidate the editor's session.
      const renamed = await db
        .prepare(
          `UPDATE OR IGNORE members SET name=?
        WHERE id=? AND role='contributor' AND generation=? AND name=? AND ${activeSession}`,
        )
        .bind(name, body.id, body.generation, previous, user.hash)
        .run();
      check(renamed.meta.changes === 1, '署名已占用或成员资料已变化，请换个署名或刷新后核对', 409);
    } else {
      only(body, ['action', 'id', 'generation']);
      const enable = body.action === 'enable';
      check(
        (enable || body.action === 'disable') && isId(body.id) && Number.isSafeInteger(body.generation),
        '成员信息不正确',
      );
      // Bump generation in the same statement so re-enabling never revives old sessions.
      const changed = await db
        .prepare(
          `UPDATE members SET active=?, generation=generation+1
        WHERE id=? AND role='contributor' AND active<>? AND generation=? AND ${activeSession}
        ${enable ? 'AND ' + capacity : ''}`,
        )
        .bind(+enable, body.id, +enable, body.generation, user.hash)
        .run();
      check(changed.meta.changes === 1, '成员状态有变化或已满 5 人，请刷新', 409);
    }
  }
  const rows = await db
    .prepare('SELECT id,name,active,generation,role FROM members ORDER BY rowid')
    .all<Member>();
  return Response.json(rows.results);
}

// Only detail reads need this hint. Field changes and corrections (2) take
// precedence over gallery-only proposals (1), which require image access.
const relatedChange = `CASE WHEN r.status NOT IN ('cancelled','rejected') AND r.kind IN ('edit_car','report')
  THEN (SELECT max(CASE
      WHEN other.kind='report' AND json_type(other.payload,'$.fields.reportIndex')='integer' THEN 2
      WHEN other.kind='edit_car' AND EXISTS (SELECT 1 FROM json_each(other.payload,'$.fields')) THEN 2
      WHEN other.kind='edit_car' AND EXISTS (SELECT 1 FROM json_each(other.payload,'$.images') img
        WHERE img.type='object' AND json_extract(img.value,'$.usage')='gallery') THEN 1 END)
    FROM revisions other
    WHERE other.base=r.base AND other.target=r.target AND other.id<>r.id
    AND other.status NOT IN ('cancelled','rejected')
    AND NOT EXISTS (SELECT 1 FROM revisions v WHERE v.id=other.id AND v.rev>other.rev))
  END`;

async function lookup(env: Env, id: string, viewer?: Session) {
  const row = await env.DB.prepare(
    `SELECT ${summary}, r.payload,r.reason,m.active AS authorActive,m.generation AS authorGeneration,(${independentAcceptance}) AS independent
    ${viewer ? ', ' + relatedChange + ' AS related' : ''} FROM revisions r
    JOIN members m ON m.id=r.author WHERE r.id=? ORDER BY r.rev DESC LIMIT 1`,
  )
    .bind(id)
    .first<Omit<Entry, 'payload'> & { payload: string; independent: number; related?: number }>();
  if (!row) return null;
  const { independent, related, ...fields } = row;
  const item: Entry = { ...fields, payload: JSON.parse(fields.payload) as Payload };
  if (independent === 1) item.independentlyAccepted = true;
  if (viewer) {
    if (viewer.role!=='admin' || viewer.id!=='owner') delete item.authorGeneration;
    const seeImages = (!!item.payload.images || related === 1) && await allowedGallery(env, viewer);
    if (item.payload.images && !seeImages) {
      delete item.payload.images;
      item.imagesRestricted = true;
    }
    if (item.base === teamBase && (related === 2 || (related === 1 && seeImages))) {
      const { fields, images } = item.payload;
      if ((item.kind === 'report' && Number.isInteger(fields.reportIndex)) ||
          (item.kind === 'edit_car' && (Object.keys(fields).length || images?.some(i => i.usage === 'gallery'))))
        item.relatedChange = true;
    }
  }
  return item;
}
async function detail(env: Env, id: string, user: Session, withSurveys = false,
  confirmation?: 'sent' | 'unchanged' | 'unavailable') {
  const item = await lookup(env, id, user);
  check(item, '未找到该条记录', 404);
  await annotateDrafts(env,[item]);
  const peer = await peerReviewAccess(env, user, item);
  if (peer?.takeover) item.peerTakeover = true;
  else if (peer) item.peerReview = true;
  await annotateReceipt(env, user, item);
  const history = await env.DB.prepare(
    `SELECT r.rev,r.action,m.name,r.reason,r.updated FROM revisions r
    JOIN members m ON m.id=r.actor WHERE r.id=? AND r.rev<=? ORDER BY r.rev DESC LIMIT 80`,
  )
    .bind(id, item.rev)
    .all();
  const surveys = withSurveys ? await surveyBoard(env, user).catch(() => null) : undefined;
  return Response.json({ item, history: history.results, surveys, confirmation });
}

async function reviewFile(env: Env, user: Session, req: Request) {
  check(user.id === 'owner' && user.role === 'admin', '仅站长可下载复核单', 403);
  const body = await readBody(req);
  only(body, ['id', 'rev', 'base']);
  check(isId(body.id) && Number.isSafeInteger(body.rev) && Number(body.rev) > 0, '请核对采纳记录');
  check(body.base === teamBase, conflict, 409);
  const item = await lookup(env, body.id);
  check(item && item.independentlyAccepted === true && item.rev === body.rev, conflict, 409);
  if (item.kind === 'new_car') check(item.target === 'car-' + item.id.replaceAll('-', ''), conflict, 409);
  if (!requiresSpecialReview(item)) {
    check(!env.TEAM_PUBLISH_APP, '请回到已采纳的原稿，在工作台核对并发布。', 409);
    const issue = publishIssue(item);
    check(!issue, issue, 409);
  }
  const contents = transferContents(item);
  return Response.json({ contents, sha256: await digest(contents) });
}

async function publication(env: Env, req: Request, user: Session, input: unknown) {
  check(user.id === 'owner' && user.role === 'admin', '仅站长可发布', 403);
  check(record(input), '请核对发布请求');
  const { action, id, rev, base, fingerprint, confirmed, main, head, pr } = input;
  const names = ['action', 'id', 'rev', 'base', 'fingerprint'];
  check(isId(id) && Number.isSafeInteger(rev) && Number(rev) > 0 &&
    typeof fingerprint === 'string' && /^[a-f0-9]{64}$/.test(fingerprint), '请核对采纳记录');
  check(!!teamBase && base === teamBase, conflict, 409);
  let command: Instruction;
  if (action === 'status') {
    only(input, names);
    command = { action };
  } else {
    check(confirmed === true && typeof main === 'string' && /^[a-f0-9]{40}$/.test(main), '请先核对公开范围');
    names.push('confirmed', 'main');
    if (action === 'prepare') {
      only(input, names);
      command = { action, main };
    } else {
      only(input, [...names, 'head', 'pr']);
      check(action === 'publish' && typeof head === 'string' && /^[a-f0-9]{40}$/.test(head) &&
        typeof pr === 'number' && Number.isSafeInteger(pr) && pr > 0, '请先核对待发布版本');
      command = { action, main, head, pr };
    }
  }
  async function accepted(key: string) {
    const item = await lookup(env, key);
    check(item && item.base === base && item.rev === rev && item.independentlyAccepted === true, conflict, 409);
    const issue = publishIssue(item);
    check(!issue, issue, 409);
    check(await digest(transferContents(item)) === fingerprint, conflict, 409);
    return item;
  }
  const item = await accepted(id);
  const git = await publishGitHub(env.TEAM_PUBLISH_APP, command.action);
  return Response.json(await publishRecord(git, item, fingerprint, command, async () => {
    const active = await getSession(env, req);
    check(active.id === 'owner' && active.role === 'admin' && active.hash === user.hash &&
      active.csrf === user.csrf && active.generation === user.generation, conflict, 403);
    await accepted(id);
  }));
}

async function revise(env: Env, user: Session, body: Record<string, unknown>, ownerEdit = false) {
  only(body, ['id', 'rev', 'base', 'operation', 'action', 'kind', 'target', 'payload', 'reason', 'checked']);
  const { id, rev, operation, base } = body;
  check(isId(id) && isId(operation) && Number.isSafeInteger(rev) && Number(rev) >= 0, '申请或修订号不正确');
  check(base === teamBase && !!base, '目录已更新，请刷新页面并重新核对', 409);
  const fingerprint = await digest(JSON.stringify(body));
  const db = env.DB;
  async function replay() {
    const old = await db
      .prepare('SELECT fingerprint FROM revisions WHERE actor=? AND operation=?')
      .bind(user.id, operation)
      .first<{ fingerprint: string }>();
    if (old) check(old.fingerprint === fingerprint, '请求编号已用于其他内容', 409);
    return !!old;
  }
  if (await replay()) return detail(env, id, user);
  const prior = await lookup(env, id);
  check((prior?.rev ?? 0) === rev && (!prior || prior.base === base), conflict, 409);
  const action = text(body.action, 12, true) as Action;
  let kind: Kind, target: string, status: Status, payload: Payload;
  const author = prior?.author ?? user.id;
  const review = ['return', 'accept', 'reject', 'archive'].includes(action);
  const reason = review ? text(body.reason, 500, true).trim() : '';
  check(action === 'accept' || body.checked === undefined, '此操作无需勾选记录');
  check(review || body.reason === undefined, '此操作无需审核意见');
  const peer = prior && !ownerEdit && ['start', 'takeover', 'return', 'accept', 'reject'].includes(action)
    ? await peerReviewAccess(env, user, prior) : undefined;
  if (!prior) {
    check((user.role === 'contributor' || ownerEdit) && action === 'save', '仅编辑可创建草稿', 403);
    check(
      body.kind === 'new_car' ||
        body.kind === 'edit_car' ||
        body.kind === 'report' ||
        body.kind === 'version',
      '请选择申请类型',
    );
    kind = body.kind;
    target = text(body.target, 90, true);
    if (kind === 'new_car') check(target === 'car-' + id.replaceAll('-', ''), '车型编号不一致');
    status = 'draft';
    payload = validatePayload(kind, target, body.payload, false);
  } else {
    check(body.kind === undefined && body.target === undefined, '不能更换车型或申请类型');
    kind = prior.kind;
    target = prior.target;
    check(!peer?.takeover || action === 'takeover', '请先接手并独立核对本次申请', 403);
    status = nextStatus(
      prior.status,
      action,
      author === user.id,
      (user.role === 'admin' && !ownerEdit) || !!peer,
      !!prior.authorActive,
      !!peer?.takeover,
    );
    check(action === 'save' || body.payload === undefined, '请先单独保存再提交或审核');
    payload = action === 'save' ? validatePayload(kind, target, body.payload, false) : prior.payload;
    if (action === 'save' && kind === 'report')
      check(prior.payload.fields.reportIndex === payload.fields.reportIndex,
        '不能改换原报告或申请类型，请单独提出修正');
    if (action === 'submit' || action === 'accept') validatePayload(kind, target, payload, true);
    if (action === 'accept') {
      const { checked } = body;
      const keys = [...Object.keys(payload.fields), ...(payload.images ?? []).map((_,i) => galleryKey(i))];
      check(
        Array.isArray(checked) && checked.length === keys.length && keys.every((k) => checked.includes(k)),
        '请逐项核对本次变更',
      );
    }
  }

  if ((payload.images || prior?.payload.images) && (action === 'save' || action === 'submit' || action === 'accept')) {
    check(await allowedGallery(env,user),'未获图片编辑权限',403);
    await verifyAttachments(env,author,id,kind,target,payload);
  }
  // Competing transitions append the same next revision. Only one can win, including withdraw vs start.
  // Concurrent editors of an existing car share a single active request, never each other's write access.
  const reserve = !prior && (kind === 'edit_car' || kind === 'version');
  const insert = await db
    .prepare(
      `INSERT INTO revisions
    (id,rev,base,target,kind,author,actor,action,status,payload,reason,operation,fingerprint,updated${peer ? ',review_generation' : ''})
    SELECT ?,?,?,?,?,?,?,?,?,?,?,?,?,?${peer ? ',?' : ''} WHERE ${activeSession}
    ${peer?.sql ?? ''}
    ${action === 'archive' ? 'AND EXISTS (SELECT 1 FROM members WHERE id=? AND active=0)' : ''}
    ${
      reserve
        ? `AND NOT EXISTS (SELECT 1 FROM revisions r WHERE r.target=? AND r.kind=?
      AND r.base=? AND r.status IN ('draft','submitted','reviewing','returned') AND ${latest})`
        : ''
    }
    ON CONFLICT DO NOTHING`,
    )
    .bind(
      id,
      Number(rev) + 1,
      base,
      target,
      kind,
      author,
      user.id,
      action,
      status,
      JSON.stringify(payload),
      reason,
      operation,
      fingerprint,
      now(),
      ...(peer ? [user.generation] : []),
      user.hash,
      ...(peer?.args ?? []),
      ...(action === 'archive' ? [author] : []),
      ...(reserve ? [target, kind, base] : []),
    )
    .run();
  if (insert.meta.changes !== 1 && !(await replay())) {
    throw new Problem(reserve ? '此车型已有进行中的申请，请在协作列表中查看' : conflict, 409);
  }
  // Acceptance stays final even if delivery is unavailable. Never retry or send a
  // follow-up on an ordinary detail read, an operation replay, or an old draft.
  const confirmation = insert.meta.changes === 1 && action === 'accept' &&
    (kind === 'edit_car' || kind === 'new_car')
      ? await suggestAfterAcceptance(env,user,id,Number(rev)+1,base,payload,prior?.authorGeneration).catch(() => 'unavailable' as const)
      : undefined;
  return detail(env, id, user, false, confirmation);
}

// Fixed, authenticated server-to-server POST. No client-controlled targets, redirect following,
// forwarding headers or browser session cookies on the outer request.
async function mobileRequest(req: Request, env: Env) {
  const denied = '入口不可用';
  configuration(env, req);
  const token = req.headers.get('Authorization')?.match(/^Bearer ([a-f0-9]{64})$/)?.[1];
  check(req.method === 'POST' && !new URL(req.url).search && env.TEAM_GATEWAY && token, denied, 403);
  const settings: unknown = JSON.parse(env.TEAM_GATEWAY);
  check(record(settings) && typeof settings.origin === 'string' && entryOrigin.test(settings.origin) &&
    settings.origin !== env.TEAM_ORIGIN && settings.sha256 === await digest(token), denied, 403);
  const origin = settings.origin;
  // The envelope includes JSON escaping and the OIDC query. The inner 32 KiB limit stays in force.
  const data = await readBody(req, bodyLimit * 3);
  only(data, ['method', 'path', 'origin', 'login', 'session', 'csrf', 'body']);
  const { method, path, body, csrf, login, session } = data;
  check(typeof path === 'string' && path.startsWith('/') && typeof method === 'string', denied, 403);
  const url = new URL(origin + path);
  check(url.origin === origin && path === url.pathname + url.search && routeAllowed(url, method), denied, 403);
  const headers = new Headers();
  if (method === 'POST') {
    check(data.origin === origin, '请在工作台内操作', 403);
    headers.set('Origin', origin);
  }
  const cookies = [];
  for (const [name, value] of Object.entries({ login, session })) {
    if (value === undefined) continue;
    check(typeof value === 'string' && tokenPattern.test(value), denied);
    cookies.push(mobileCookie + name + '=' + value);
  }
  if (cookies.length) headers.set('Cookie', cookies.join('; '));
  if (csrf !== undefined) {
    check(typeof csrf === 'string' && tokenPattern.test(csrf), denied);
    headers.set('X-CSRF-Token', csrf);
  }
  if (body !== undefined) {
    check(method === 'POST' && typeof body === 'string', denied);
    headers.set('Content-Type', 'application/json');
  }
  const inner = new Request(url, { method, headers, body });
  const mobile: Env = { ...env, TEAM_ORIGIN: origin, mobile: true };
  const response = await route(inner, mobile).catch(problemResponse);
  // Send redirects as metadata. No upstream Authorization or cookie can follow them.
  const result = JSON.stringify({
    location: response.headers.get('Location'),
    cookies: response.headers.getSetCookie(),
  });
  return new Response(response.body, {
    status: response.status === 303 ? 200 : response.status,
    headers: { 'Content-Type': 'application/json', 'X-Atlas-Result': result },
  });
}

function problemResponse(e: unknown) {
  const problem = e instanceof Problem ? e : new Problem('服务暂不可用，请稍后刷新核对', 503);
  return Response.json({ error: problem.message }, { status: problem.status });
}

async function route(req: Request, env: Env) {
  configuration(env, req);
  const url = new URL(req.url);
  const path = url.pathname;
  const get = req.method === 'GET';
  check(get || req.method === 'POST', '请求方式不支持', 405);
  if (!get) check(req.headers.get('Origin') === env.TEAM_ORIGIN, '请在工作台内操作', 403);
  if (path === '/auth/login' && !get) return startLogin(env);
  if (path === '/auth/callback' && get) return callback(env, req);
  if (path === '/favicon.ico' && get) return new Response(null, { status: 204 });
  if (get && (path === '/' || path.startsWith('/assets/'))) return env.ASSETS.fetch(req);
  const session = await getSession(env, req);
  const { id, name, role, generation, active, csrf, expires } = session;
  if (path === '/api/session' && get)
    return Response.json({ user: { id, name, role, generation, active }, csrf, expires, base: teamBase });
  check(req.headers.get('X-CSRF-Token') === csrf, '登录状态有变化，请重新进入', 419);
  if (path === '/api/logout' && !get) return logout(env, session);
  if (path === '/api/members') return members(env, session, req);
  if (path === '/api/review-file' && !get) return reviewFile(env, session, req);
  if (path === '/api/drafts') {
    if (!get) {
      const body = await readBody(req);
      if (Object.hasOwn(body, 'confirmation')) {
        only(body, ['confirmation']);
        return writeConfirmation(env,session,body.confirmation);
      }
      if (Object.hasOwn(body, 'publication')) {
        only(body, ['publication']);
        return publication(env, req, session, body.publication);
      }
      const ownerEdit = Object.hasOwn(body,'ownerEdit');
      if (ownerEdit) {
        check(session.role==='admin' && session.id==='owner' && body.ownerEdit===true &&
          (Object.hasOwn(body,'upload') || ['save','submit','cancel','withdraw'].includes(String(body.action))),
          '仅站长可切换编辑视角，不能以编辑身份审核',403);
        delete body.ownerEdit;
      }
      if (Object.hasOwn(body, 'upload')) {
        only(body, ['upload']);
        check(record(body.upload) && isId(body.upload.draft), '申请编号不正确');
        check(ownerEdit || session.role === 'contributor','请先切换到正式编辑',403);
        return uploadPart(env, session, await lookup(env,body.upload.draft), body.upload);
      }
      if (Object.hasOwn(body, 'survey')) {
        only(body, ['survey']);
        return surveyDecision(env, session, body.survey);
      }
      if (Object.hasOwn(body, 'receipt')) {
        only(body, ['receipt']);
        const id = await recordReceipt(env, session, body.receipt, key => lookup(env, key));
        return detail(env, id, session);
      }
      return revise(env, session, body, ownerEdit);
    }
    if (url.searchParams.has('confirm')) return readConfirmations(env,session,url.searchParams);
    if (url.search === '?survey=board') return Response.json(await surveyBoard(env, session));
    if (url.search === '?gallery=access') return Response.json({ allowed: await allowedGallery(env,session) });
    if (url.searchParams.get('gallery') === 'pending') return pendingUploads(env, session, url.searchParams);
    if (url.searchParams.has('views'))
      return surveyViews(env, session, url.searchParams.get('views')!, url.searchParams.get('position'), url.searchParams.get('from'));
    if (url.searchParams.has('photo'))
      return getGalleryFile(env, session, url.searchParams.get('photo')!, url.searchParams.get('draft'));
    const key = url.searchParams.get('id');
    if (key !== null) {
      check(isId(key), '无效的申请编号');
      return detail(env, key, session, url.searchParams.get('surveys') === '1');
    }
    const offset = Number(url.searchParams.get('offset') ?? 0);
    check(Number.isSafeInteger(offset) && offset >= 0, '无效页码');
    const filter = url.searchParams.get('filter') ?? 'all';
    check(Object.hasOwn(filters, filter), '无效筛选条件');
    const clause = filters[filter as keyof typeof filters];
    const wantCounts = url.searchParams.get('roundup') === '1';
    const forBatch = wantCounts && filter === 'accepted' && session.role === 'admin';
    const hints = forBatch ? `,
      (SELECT json_group_array(k.key) FROM json_each(r.payload,'$.fields') k) AS draftKeys,
      (${independentAcceptance}) AS independent` : '';
    const rows = await env.DB.prepare(
      `SELECT ${summary}${hints} FROM revisions r JOIN members m ON m.id=r.author
      WHERE ${latest}${clause} ORDER BY r.rowid DESC LIMIT 41 OFFSET ?`,
    )
      .bind(...(filter === 'mine' ? [id] : ['review', 'writing', 'frozen'].includes(filter) ? [teamBase] : []), offset)
      .all<import('./teamContract').Card & { draftKeys?: string; independent?: number }>();
    const items = rows.results.slice(0, 40).map(row => {
      const { draftKeys, independent, ...card } = row;
      if (forBatch) card.batch = summarize({ ...card, draftKeys, independent });
      return card;
    });
    await annotateDrafts(env, items);
    const roundup = wantCounts ? await getRoundup(env, role === 'admin').catch(() => null) : undefined;
    const surveys = url.searchParams.get('surveys') === '1'
      ? await surveyBoard(env, session).catch(() => null) : undefined;
    return Response.json({ items, more: rows.results.length > 40, surveys, roundup });
  }
  throw new Problem('没有此功能', 404);
}

export default {
  async fetch(req: Request, env: Env): Promise<Response> {
    const url = new URL(req.url);
    const handler = url.pathname === entryPath ? mobileRequest : route;
    const res = await handler(req, env).catch(problemResponse);
    const result = new Response(res.body, res);
    const contentType = (res.headers.get('Content-Type') || '').split(';')[0].trim().toLowerCase();
    const asset =
      req.method === 'GET' &&
      !url.search &&
      res.status === 200 &&
      !res.headers.has('Set-Cookie') &&
      typeof __TEAM_PUBLIC_ASSETS__ !== 'undefined' &&
      __TEAM_PUBLIC_ASSETS__.includes(url.pathname) &&
      (url.pathname.endsWith('.css')
        ? contentType === 'text/css'
        : contentType === 'text/javascript' || contentType === 'application/javascript');
    result.headers.set('Cache-Control', asset ? 'private, max-age=31536000, immutable' : 'private, no-store');
    result.headers.set('X-Content-Type-Options', 'nosniff');
    // Login is a same-origin form POST. Suppressing its Origin makes the browser send "null".
    result.headers.set('Referrer-Policy', url.pathname === '/' ? 'same-origin' : 'no-referrer');
    result.headers.set('X-Robots-Tag', 'noindex, nofollow');
    result.headers.set(
      'Content-Security-Policy',
      "default-src 'self'; base-uri 'none'; frame-ancestors 'none'; object-src 'none'; " +
        "img-src 'self' blob: https://www.safecar.dpdns.org/images/evidence/; " +
        (url.pathname === '/' && typeof __TEAM_STYLE_HASH__ !== 'undefined'
          ? "style-src 'self' 'sha256-" + __TEAM_STYLE_HASH__ + "'; "
          : '') +
        "form-action 'self' " +
        (env.AUTH_ISSUER || '').replace(/[^a-zA-Z0-9.:/-]/g, ''),
    );
    return result;
  },
};
