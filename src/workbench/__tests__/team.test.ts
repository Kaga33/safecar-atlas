import { DatabaseSync, type SQLInputValue } from 'node:sqlite';
import { afterEach, beforeEach, describe, it, expect, vi } from 'vitest';
import worker from '../teamWorker';
import { gateway } from '../teamGateway';
import { entryPath, mobileCookie } from '../teamTransport';
import { digest, identity, configuration, type Env } from '../teamAuth';
import { migration } from '../teamSchema';
import {
  catalog,
  fieldsFor,
  materialize,
  nextStatus,
  original,
  validatePayload,
  validIdentity,
} from '../teamContract';

vi.hoisted(() => {
  vi.stubGlobal('__TEAM_BASE__', 'a'.repeat(64));
  vi.stubGlobal('__TEAM_HOSTS__', ['www.miit.gov.cn']);
  vi.stubGlobal('__TEAM_STYLE_HASH__', 'fixturehash');
  vi.stubGlobal('__TEAM_PUBLIC_ASSETS__', ['/assets/index-aBcDEfg1.js', '/assets/team-hIJkLmN2.css']);
});
const base = 'a'.repeat(64);
const origin = 'https://team.example.org';
const hosts = ['www.miit.gov.cn'];
const car = catalog.find((c) => c.id === 'leapmotor-c16-2024')!;
const payload = { title: '车型资料', note: '合成依据', fields: { 'price.note': '合成变更' } };
const uid = () => crypto.randomUUID();

describe('团队建议保留原始资料边界', () => {
  it('缺少必要信息或类型异常的会话不能更新登录状态', () => {
    const user = { id: 'editor', name: '合成成员', role: 'contributor', active: 1, generation: 1 };
    const session = { user, base, csrf: 'local', expires: 2000000000 };
    expect(validIdentity(session)).toBe(true);
    for (const invalid of [
      null,
      {},
      [],
      { ...session, base: '' },
      { ...session, csrf: null },
      { ...session, expires: false },
      { ...session, expires: NaN },
      { ...session, expires: Infinity },
      { ...session, user: { ...user, active: 0 } },
      { ...session, user: { ...user, active: true } },
      { ...session, user: { ...user, generation: false } },
      { ...session, user: { ...user, name: {} } },
    ])
      expect(validIdentity(invalid)).toBe(false);
  });
  it('所有原车只读字段可无损回显，不生成空变更', () => {
    for (const c of catalog) {
      expect(fieldsFor('edit_car', c)).toEqual({});
      expect(materialize('edit_car', c.id, {}, hosts)).toEqual(c);
    }
    expect(() => validatePayload('edit_car', car.id, { ...payload, fields: {} }, true, hosts)).toThrow();
  });
  it('未填写的安全配置仍为未知，新车无报告或核验', () => {
    const blank = original('new_car', 'car-' + uid().replaceAll('-', ''));
    const row = materialize(
      'new_car',
      blank.id,
      { brand: '合成', model: '示例', bodyType: 'mpv', energyType: 'hybrid' },
      hosts,
    );
    expect(row.hardware.airbags.knee).toBeNull();
    expect(row.crashTests).toEqual([]);
    expect(row.verificationStatus).toBe('unverified');
    expect(() =>
      validatePayload(
        'new_car',
        row.id,
        { ...payload, fields: { brand: '合成', model: '示例' } },
        true,
        hosts,
      ),
    ).toThrow();
  });
  it('不接收核验状态、报告、图片、署名、字段证据、布尔代替数值或非有限数', () => {
    for (const fields of [
      { verificationStatus: 'community-verified' },
      { safetyProfile: {} },
      { crashTests: [] },
      { contributors: [] },
      { id: 'different' },
      { imageUrl: null },
      { 'price.msrpMin': false },
      { 'price.msrpMax': Infinity },
      { 'hardware.airbags.baseCount': true },
      { 'hardware.airbags.baseCount': NaN },
      { 'hardware.activeSafety.l2Standard': 0 },
    ])
      expect(() => validatePayload('edit_car', car.id, { ...payload, fields }, false, hosts)).toThrow();
  });
  it('短气帘冲突必须由编辑明确处理', () => {
    const c = catalog.find((x) => x.safetyTags.includes('standard-curtain-airbag'))!;
    const fields = { 'hardware.airbags.curtainType': 'short' };
    expect(() => materialize('edit_car', c.id, fields, hosts)).toThrow();
    const tags = c.safetyTags.filter((t) => t !== 'standard-curtain-airbag');
    expect(materialize('edit_car', c.id, { ...fields, safetyTags: tags }, hosts).safetyTags).toEqual(tags);
    expect(c.safetyTags).toContain('standard-curtain-airbag');
  });
  it('气囊数量保留未核实和零的区别，拒绝非整数、越界值及布尔值', () => {
    for (const key of ['baseCount', 'testedCount'] as const) {
      const read = (value: unknown) =>
        materialize('edit_car', car.id, { ['hardware.airbags.' + key]: value }, hosts).hardware.airbags[key];
      for (const value of [null, 0, 1, 50]) expect(read(value)).toBe(value);
      for (const value of [false, true, '1', 1.5, -1, 51, NaN, Infinity]) expect(() => read(value)).toThrow();
    }
  });
  it('仅能新增备案公开来源，不可覆盖既有链接', () => {
    const ref = { type: 'official-spec', label: '资料', url: 'https://www.miit.gov.cn/example' };
    const links = (v: unknown) => materialize('edit_car', car.id, { referenceLinks: v }, hosts);
    expect(links([...car.referenceLinks, ref]).referenceLinks.at(-1)).toEqual(ref);
    const c = catalog.find((x) => x.referenceLinks.length)!;
    expect(() => materialize('edit_car', c.id, { referenceLinks: [] }, hosts)).toThrow();
    expect(() => links([...car.referenceLinks, { ...ref, url: 'https://example.org/manual' }])).toThrow();
  });
  it('版本有依据且不继承原车资料', () => {
    const fields = {
      power: 'HEV',
      modelYear: 'unknown',
      generation: 'unknown',
      trim: null,
      sourceUrl: 'https://www.miit.gov.cn/example',
    };
    const test = (more: object) =>
      validatePayload('version', car.id, { ...payload, fields: { ...fields, ...more } }, true, hosts);
    expect(test({}).fields).toEqual(fields);
    for (const change of [
      { power: 'unknown' },
      { modelYear: true },
      { generation: false },
      { crashTests: [] },
      { sourceUrl: '' },
    ])
      expect(() => test(change)).toThrow();
  });
  it('碰撞线索校验机构和链接，拒收成绩', () => {
    const fields = { agency: 'C-IASI', reportUrl: 'https://www.ciasi.org.cn/products/show-906.html' };
    const test = (more: object) =>
      validatePayload('report', car.id, { ...payload, fields: { ...fields, ...more } }, true, hosts);
    expect(test({}).fields).toEqual(fields);
    expect(() => test({ score: 100 })).toThrow();
    expect(() => test({ agency: 'C-NCAP' })).toThrow();
  });
  it('站长不能自审，作者不能提前核准', () => {
    expect(() => nextStatus('reviewing', 'accept', true, true)).toThrow();
    expect(() => nextStatus('submitted', 'accept', true, false)).toThrow();
    expect(() => nextStatus('submitted', 'save', true, false)).toThrow();
  });
});

// Exercise the Worker's actual SQL in memory. HTTP/OIDC and D1 runtime tests run separately.
function dbAdapter(db: DatabaseSync) {
  return {
    prepare(sql: string) {
      const statement = db.prepare(sql);
      let params: SQLInputValue[] = [];
      return {
        bind(...values: SQLInputValue[]) {
          params = values;
          return this;
        },
        async run() {
          return { meta: statement.run(...params) };
        },
        async all() {
          return { results: statement.all(...params) };
        },
        async first() {
          return statement.get(...params) ?? null;
        },
      };
    },
  } as unknown as Env['DB'];
}
describe('团队工作台 · 账号权限和修订记录', () => {
  let env: Env, db: DatabaseSync;
  const editor = uid(),
    peer = uid();
  const accounts = ['owner', editor, peer];
  const auth = new Map<string, { key: string; csrf: string }>();
  beforeEach(async () => {
    db = new DatabaseSync(':memory:');
    db.exec(migration);
    env = {
      DB: dbAdapter(db),
      ASSETS: { fetch: async () => new Response('UI') },
      TEAM_ORIGIN: origin,
      AUTH_ISSUER: 'https://test.auth0.com/',
      CLIENT_ID: 'local-test',
      CLIENT_SECRET: 'fixture',
      OWNER_SUB: 'auth0|owner',
    };
    for (const id of accounts) {
      db.prepare('INSERT INTO members(id,identity,name,role) VALUES(?,?,?,?)').run(
        id,
        await identity(env, 'auth0|' + id),
        id,
        id === 'owner' ? 'admin' : 'contributor',
      );
      const key = uid(),
        csrf = uid();
      auth.set(id, { key, csrf });
      db.prepare('INSERT INTO sessions VALUES(?,?,1,?,unixepoch()+300)').run(await digest(key), id, csrf);
    }
  });
  afterEach(() => db.close());
  function send(id: string, path: string, body?: object, headers?: Record<string, string>) {
    const session = auth.get(id);
    return worker.fetch(
      new Request(origin + path, {
        method: body ? 'POST' : 'GET',
        headers: {
          Origin: origin,
          'Content-Type': 'application/json',
          Cookie: '__Host-atlas_session=' + session?.key,
          'X-CSRF-Token': session?.csrf ?? '',
          ...headers,
        },
        body: body ? JSON.stringify(body) : undefined,
      }),
      env,
    );
  }
  describe('独立手机入口', () => {
    const mobile = 'https://edit.example.org';
    const upstream = 'https://test.example.workers.dev';
    const token = 'b'.repeat(64);
    const config = () => JSON.stringify({ origin: mobile, upstream, token, issuer: env.AUTH_ISSUER });
    const relay = (url: string, init: RequestInit) => worker.fetch(new Request(url, init), env);
    beforeEach(async () => {
      env.TEAM_ORIGIN = upstream;
      env.TEAM_GATEWAY = JSON.stringify({ origin: mobile, sha256: await digest(token) });
    });
    function enter(path: string, headers: Record<string, string> = {}, data?: object) {
      return gateway(new Request(mobile + path, {
        method: data ? 'POST' : 'GET',
        headers: { Origin: mobile, 'Content-Type': 'application/json', ...headers },
        body: data && JSON.stringify(data),
      }), config(), relay);
    }
    async function mobileAccount(id: string) {
      const key = uid(), csrf = uid();
      db.prepare('INSERT INTO sessions VALUES(?,?,1,?,unixepoch()+300)').run('mobile:' + await digest(key), id, csrf);
      return { Cookie: mobileCookie + 'session=' + key, 'X-CSRF-Token': csrf };
    }
    it('原入口与备用入口分别绑定回调、登录状态、安全 Cookie 和同一身份服务', async () => {
      const login = await enter('/auth/login', {}, {});
      const target = new URL(login.headers.get('Location')!);
      expect(login.status).toBe(303);
      expect(target.origin + '/').toBe(env.AUTH_ISSUER);
      expect(target.searchParams.get('redirect_uri')).toBe(mobile + '/auth/callback');
      expect(target.searchParams.get('code_challenge_method')).toBe('S256');
      expect(login.headers.get('Cache-Control')).toBe('private, no-store');
      expect(login.headers.get('X-Atlas-Result')).toBeNull();
      const cookie = login.headers.get('set-cookie')!;
      expect(cookie).toMatch(/^__Host-atlas_mobile_login=[\w-]+; Path=\/; Max-Age=300; HttpOnly; SameSite=Lax; Secure$/);
      const verifier = cookie.split(';')[0].split('=')[1];
      expect(target.searchParams.get('state')).toBe(await digest(mobile + ':state:' + verifier));
      const primary = await worker.fetch(new Request(upstream + '/auth/login', {
        method: 'POST', headers: { Origin: upstream, 'X-Forwarded-Host': new URL(mobile).host },
      }), env);
      expect(new URL(primary.headers.get('Location')!).searchParams.get('redirect_uri')).toBe(upstream + '/auth/callback');
      expect(primary.headers.get('set-cookie')).toMatch(/^__Host-atlas_login=/);
      expect(env.TEAM_ORIGIN).toBe(upstream);
      const failed = await enter('/auth/callback?error=access_denied&state=test',
        { 'Sec-Fetch-Site': 'cross-site', Cookie: cookie.split(';')[0] });
      expect(failed.status).toBe(303);
      expect(failed.headers.get('Location')).toBe('/?login=failed');
      expect(failed.headers.get('set-cookie')).toContain(mobileCookie + 'login=; Path=/; Max-Age=0');
    });
    it('首页和清单静态文件固定回源，无查询、会话、代理头或入口令牌', async () => {
      const sent: string[] = [];
      const send = async (url: string, init: RequestInit) => {
        expect(init).toEqual({ method: 'GET', redirect: 'manual', credentials: 'omit' });
        sent.push(url);
        return relay(url, init);
      };
      for (const path of ['/?login=failed', '/assets/index-aBcDEfg1.js', '/assets/team-hIJkLmN2.css']) {
        const root = path.startsWith('/?');
        const type = root ? 'text/html' : path.endsWith('.js') ? 'text/javascript' : 'text/css';
        env.ASSETS.fetch = async () => new Response('fixture', { headers: { 'Content-Type': type } });
        const response = await gateway(new Request(mobile + path, {
          headers: { Cookie: 'ignore=1', Authorization: 'ignore', 'X-Forwarded-Host': 'x' },
        }), config(), send);
        expect(response.status).toBe(200);
        expect(response.headers.get('Cache-Control')).toBe(root ? 'private, no-store' : 'private, max-age=31536000, immutable');
        expect(response.headers.get('Referrer-Policy')).toBe(root ? 'same-origin' : 'no-referrer');
        expect(response.headers.get('Access-Control-Allow-Origin')).toBeNull();
        expect(await response.text()).toBe('fixture');
      }
      expect(sent).toEqual([upstream + '/', upstream + '/assets/index-aBcDEfg1.js', upstream + '/assets/team-hIJkLmN2.css']);
    });
    it('内部表单只携带允许的字段，忽略调用方的认证与转发头', async () => {
      const other = await mobileAccount(editor);
      const sent = vi.fn(relay);
      const req = new Request(mobile + '/api/session', { headers: {
        'X-Forwarded-Host': 'example.org', Cookie: 'analytics=a; ' + other.Cookie + '; __Host-atlas_session=old',
        Authorization: 'Bearer browser', 'X-Atlas-Result': 'secret', Referer: mobile + '/?q=1',
      } });
      const res = await gateway(req, config(), sent);
      expect(res.status).toBe(200);
      expect(res.headers.get('X-Atlas-Result')).toBeNull();
      expect(sent).toHaveBeenCalledTimes(1);
      const [url, init] = sent.mock.calls[0];
      expect(url).toBe(upstream + entryPath);
      expect(init.headers).toEqual({ Authorization: 'Bearer ' + token, 'Content-Type': 'application/json' });
      expect(JSON.parse(String(init.body))).toEqual({
        method: 'GET', path: '/api/session', session: other.Cookie.split('=')[1], origin: null,
      });
    });
    it('空配置、其他域名、非 HTTPS、越界路径、跨站写入与超大内容均在入口拒绝', async () => {
      const send = vi.fn(relay);
      const get = (url: string, settings: string | undefined) => gateway(new Request(url), settings, send);
      for (const invalid of [undefined, '', '{}', 'invalid', JSON.stringify({ ...JSON.parse(config()), upstream: 'https://other.test' })])
        expect((await get(mobile, invalid)).ok).toBe(false);
      for (const url of ['http://edit.example.org/', 'https://preview.example.org/', mobile + '//other.test',
        mobile + '/assets/unlisted', mobile + '/assets/index-aBcDEfg1.js?debug=1',
        mobile + '/api/review-file', mobile + '/auth/login', mobile + entryPath, mobile + '/api/session?x=1'])
        expect((await get(url, config())).ok).toBe(false);
      const post = (extra: Record<string, string>, body = '{}') => gateway(new Request(mobile + '/api/drafts', {
        method: 'POST', headers: { 'Content-Type': 'application/json', Origin: mobile, ...extra }, body,
      }), config(), send);
      expect((await post({ Origin: 'null' })).status).toBe(403);
      expect((await post({ 'Sec-Fetch-Site': 'same-site' })).status).toBe(403);
      expect((await post({ Host: 'other.example.org' })).status).toBe(403);
      expect((await post({ 'Content-Type': 'text/plain' })).status).toBe(415);
      expect((await post({ 'Content-Length': '2' }, '字'.repeat(12000))).status).toBe(413);
      expect((await post({ Cookie: mobileCookie + 'session=a; ' + mobileCookie + 'session=b' })).status).toBe(503);
      expect(send).not.toHaveBeenCalled();
    });
    it('兼容平台 ArrayBuffer 分块及跨块中文，按实际字节拒绝过大输入', async () => {
      const who = await mobileAccount(editor);
      const save = draft();
      const encoded = new TextEncoder().encode(JSON.stringify(save));
      const split = encoded.findIndex(n => n > 127) + 1;
      expect(split).toBeGreaterThan(0);
      const post = (chunks: ArrayBuffer[]) => {
        const req = new Request(mobile + '/api/drafts', { method: 'POST',
          headers: { ...who, Origin: mobile, 'Content-Type': 'application/json' } });
        Object.defineProperty(req, 'body', { value: new ReadableStream<ArrayBuffer>({
          start(stream) {
            for (const chunk of chunks) stream.enqueue(chunk);
            stream.close();
          },
        }) });
        return gateway(req, config(), relay);
      };
      expect((await post([new ArrayBuffer(32768), new ArrayBuffer(1)])).status).toBe(413);
      const result = await post([encoded.slice(0, split).buffer, encoded.slice(split).buffer]);
      expect(result.status).toBe(200);
      expect(await result.json()).toMatchObject({ item: { payload: save.payload } });
    });
    it('回调保留两条独立 Cookie，拒绝非预期重定向、头注入和错误页面', async () => {
      const clear = mobileCookie + 'login=; Path=/; Max-Age=0; HttpOnly; SameSite=Lax; Secure';
      const created = mobileCookie + 'session=abcd; Path=/; Max-Age=14400; HttpOnly; SameSite=Lax; Secure';
      const preview = (path: string, location: string, cookies: string[]) => gateway(new Request(mobile + path,
        path === '/auth/login' ? { method: 'POST', headers: { Origin: mobile } } : {}), config(), async () =>
        new Response(null, { headers: {
          'X-Atlas-Result': JSON.stringify({ location, cookies }), 'Content-Type': 'application/json',
          'Access-Control-Allow-Origin': '*', 'Cache-Control': 'public', 'X-Debug': 'test',
        } }));
      const callback = '/auth/callback';
      const ok = await preview(callback, '/', [clear, created]);
      expect(ok.headers.getSetCookie()).toEqual([clear, created]);
      expect(ok.headers.get('cache-control')).toBe('private, no-store');
      expect(ok.headers.get('access-control-allow-origin')).toBeNull();
      expect(ok.headers.get('X-Debug')).toBeNull();
      expect((await preview(callback, '//evil.example', [clear])).status).toBe(502);
      expect((await preview(callback, '/', [clear, created + '; Domain=example.org'])).status).toBe(502);
      for (const to of ['https://evil.example/authorize', env.AUTH_ISSUER + 'authorize?redirect_uri=' + upstream + callback,
        env.AUTH_ISSUER + 'authorize?redirect_uri=' + mobile + callback + '&redirect_uri=' + upstream + callback])
        expect((await preview('/auth/login', to, [clear])).status).toBe(502);
      for (const url of [mobile, mobile + '/api/session']) {
        const fetcher = vi.fn(async () => Response.redirect('https://other.example.org/', 302));
        expect((await gateway(new Request(url), config(), fetcher)).status).toBe(502);
        expect(fetcher).toHaveBeenCalledTimes(1);
        const down = await gateway(new Request(url), config(), async () => { throw Error('private'); });
        expect(down.status).toBe(503);
        expect(await down.text()).not.toContain('private');
      }
    });
    it('拒绝两边手动改名的 Cookie，不影响同一编辑的现有会话', async () => {
      const other = await mobileAccount(editor);
      const primary = (key: string) => worker.fetch(new Request(upstream + '/api/session',
        { headers: { Cookie: '__Host-atlas_session=' + key } }), env);
      expect((await primary(other.Cookie.split('=')[1])).status).toBe(401);
      const first = auth.get(editor)!.key;
      expect((await enter('/api/session', { Cookie: mobileCookie + 'session=' + first })).status).toBe(401);
      expect((await enter('/api/session', other)).status).toBe(200);
      const logout = await enter('/api/logout', other, {});
      expect(logout.status).toBe(200);
      expect(logout.headers.get('Set-Cookie')).toContain(mobileCookie + 'session=; Path=/; Max-Age=0');
      expect((await enter('/api/session', other)).status).toBe(401);
      expect((await primary(first)).status).toBe(200);
    });
    it('两端共享修订，编辑权限、来源、CSRF 校验与停用仍生效', async () => {
      const who = await mobileAccount(editor);
      const save = draft();
      for (const [headers, status] of [[{ Origin: upstream }, 403], [{ 'X-CSRF-Token': 'invalid' }, 419]] as const) {
        expect((await enter('/api/drafts', { ...who, ...headers }, save)).status).toBe(status);
      }
      expect((await enter('/api/members', who)).status).toBe(403);
      expect((await enter('/api/review-file', who, {})).status).toBe(403);
      expect((await enter('/api/drafts', who, save)).status).toBe(200);
      expect((await enter('/api/drafts', who, save)).status).toBe(200);
      expect(db.prepare('SELECT count(*) AS n FROM revisions').get()?.n).toBe(1);
      const read = new Request(upstream + '/api/drafts?id=' + save.id, { headers: {
        Cookie: '__Host-atlas_session=' + auth.get('owner')!.key, 'X-CSRF-Token': auth.get('owner')!.csrf,
      } });
      expect((await worker.fetch(read, env)).status).toBe(200);
      const list = await enter('/api/drafts?filter=mine&offset=0', who);
      expect(await list.json()).toMatchObject({ items: [{ id: save.id, author: editor }] });
      const admin = await mobileAccount('owner');
      expect((await enter('/api/members', admin, { action: 'disable', id: editor, generation: 1 })).status).toBe(200);
      expect((await enter('/api/session', who)).status).toBe(401);
    });
    it('缺少受控配置、令牌不符、伪造来源和内部路径均不触发业务处理', async () => {
      const call = (payload: object, value = token) => worker.fetch(new Request(upstream + entryPath, {
        method: 'POST',
        headers: { Authorization: 'Bearer ' + value, 'Content-Type': 'application/json' },
        body: JSON.stringify(payload),
      }), env);
      const data = { path: '/auth/login', method: 'POST', origin: mobile };
      expect((await call(data, 'c'.repeat(64))).status).toBe(403);
      for (const path of ['/', entryPath, '//other.test', '/assets/a.js', '/api/../auth/login', '/auth/login?x']) {
        expect((await call({ ...data, path })).status).toBe(403);
      }
      expect((await call({ ...data, origin: upstream })).status).toBe(403);
      delete env.TEAM_GATEWAY;
      expect((await call(data)).status).toBe(403);
      expect((await enter('/auth/login', {}, {})).status).toBe(502);
      expect((await worker.fetch(new Request(upstream + '/api/session'), env)).status).toBe(401);
    });
  });
  describe('登录首屏和静态资源缓存', () => {
    const js = '/assets/index-aBcDEfg1.js';
    const css = '/assets/team-hIJkLmN2.css';
    function request(path: string, type: string, status = 200, cookie = false) {
      const headers = new Headers({ 'Content-Type': type, 'Cache-Control': 'public' });
      if (cookie) headers.set('Set-Cookie', 'test=1');
      env.ASSETS.fetch = async () => new Response('fixture', { status, headers });
      return worker.fetch(new Request(origin + path), env);
    }
    it('首页仅允许本次构建的内嵌样式，保留原生登录来源', async () => {
      const res = await request('/?login=failed', 'text/html');
      expect(res.headers.get('cache-control')).toBe('private, no-store');
      const policy = res.headers.get('content-security-policy');
      expect(policy).toContain("style-src 'self' 'sha256-fixturehash'");
      expect(policy).toContain("form-action 'self' " + env.AUTH_ISSUER);
      expect(policy).not.toContain('unsafe-inline');
      expect(res.headers.get('referrer-policy')).toBe('same-origin');
      expect(res.headers.get('x-robots-tag')).toBe('noindex, nofollow');
    });
    it.each([
      [js, 'application/javascript; charset=utf-8'],
      [js, 'text/javascript'],
      [css, 'text/css; charset=utf-8'],
    ])('只在浏览器复用构建清单中的 %s (%s)', async (path, mime) => {
      const res = await request(path, mime);
      expect(res.headers.get('cache-control')).toBe('private, max-age=31536000, immutable');
      expect(res.headers.get('content-security-policy')).not.toContain('fixturehash');
      expect(res.headers.get('x-content-type-options')).toBe('nosniff');
    });
    it.each([
      ['/assets/old-aBcDEfg1.js', 'text/javascript', 200, false],
      [js + '?retry=1', 'text/javascript', 200, false],
      [js, 'text/html', 200, false],
      [css, 'text/javascript', 200, false],
      [js, 'text/css', 200, false],
      [js, 'text/javascript', 302, false],
      [js, 'text/javascript', 404, false],
      [css, 'text/css', 200, true],
    ] as const)('异常或非清单资源禁止存储 %s %s %d %s', async (path, type, status, cookie) => {
      expect((await request(path, type, status, cookie)).headers.get('cache-control')).toBe(
        'private, no-store',
      );
    });
    it('无论登录与否均不缓存会话、业务数据、认证跳转和错误', async () => {
      for (const path of ['/api/session', '/api/drafts', '/api/members']) {
        const denied = await worker.fetch(new Request(origin + path), env);
        expect(denied.status).toBe(401);
        expect(denied.headers.get('cache-control')).toBe('private, no-store');
        const signed = await send('owner', path);
        expect(signed.status).toBe(200);
        expect(signed.headers.get('cache-control')).toBe('private, no-store');
      }
      for (const res of [await send('owner', '/auth/login', {}), await send('owner', '/auth/callback')]) {
        expect(res.status).toBe(303);
        expect(res.headers.get('cache-control')).toBe('private, no-store');
        expect(res.headers.get('set-cookie')).toBeTruthy();
        expect(res.headers.get('referrer-policy')).toBe('no-referrer');
      }
    });
  });
  function draft() {
    return {
      id: uid(),
      operation: uid(),
      kind: 'edit_car',
      target: car.id,
      action: 'save',
      rev: 0,
      base,
      payload,
    };
  }
  const create = (body: object) => send(editor, '/api/drafts', body);
  const action = (id: string, rev: number, action: string, extra: object = {}) => ({
    id,
    rev,
    action,
    base,
    operation: uid(),
    ...extra,
  });
  describe('已有碰撞报告的修正申请', () => {
    const current = catalog.find(c => c.crashTests.length > 1)!;
    const reportAt = (reportIndex: number) => {
      const { agency, reportUrl } = current.crashTests[reportIndex];
      return { ...payload, fields: { agency, reportUrl, reportIndex, 'fix.testedTrim': '合成送测配置' } };
    };
    const correction = () => ({ ...draft(), target: current.id, kind: 'report', payload: reportAt(1) });

    it('原报告和线索类型保持绑定，普通车型稿与独立修正可同时存在', async () => {
      const row = correction();
      expect((await create({ ...draft(), target: current.id })).status).toBe(200);
      expect((await create(row)).status).toBe(200);
      const { agency, reportUrl } = row.payload.fields;
      for (const changed of [reportAt(0), { ...payload, fields: { agency, reportUrl } }]) {
        expect((await create(action(row.id, 1, 'save', { payload: changed }))).status).toBe(400);
      }
      const lead = { ...draft(), target: current.id, kind: 'report', payload: { ...payload, fields: { agency, reportUrl } } };
      expect((await create(lead)).ok).toBe(true);
      expect((await create(action(lead.id, 1, 'save', { payload: row.payload }))).status).toBe(400);
      expect((await send(peer, '/api/drafts', action(row.id, 1, 'save', { payload: row.payload }))).status).toBe(403);
      expect(db.prepare('SELECT count(*) n FROM revisions').get()?.n).toBe(3);
    });

    it('退回修订、审核核对、重试和接收均不会改写原报告或生成可发布复核单', async () => {
      const original = structuredClone(current);
      const row = correction();
      row.payload.note = '';
      const owner = (rev: number, act: string, extras = {}) => send('owner', '/api/drafts', action(row.id, rev, act, extras));
      expect((await create(row)).ok).toBe(true);
      expect((await create(row)).ok).toBe(true);
      expect((await create(action(row.id, 1, 'submit'))).status).toBe(400);
      expect((await create(action(row.id, 1, 'save', { payload: reportAt(1) }))).ok).toBe(true);
      expect((await create(action(row.id, 2, 'submit'))).ok).toBe(true);
      expect((await owner(3, 'start')).ok).toBe(true);
      expect((await owner(4, 'return', { reason: '补充依据' })).ok).toBe(true);
      const changed = reportAt(1);
      changed.fields['fix.testedTrim'] = '另一个合成配置';
      expect((await create(action(row.id, 5, 'save', { payload: changed }))).ok).toBe(true);
      expect((await create(action(row.id, 6, 'submit'))).ok).toBe(true);
      expect((await owner(7, 'start')).ok).toBe(true);
      const checked = Object.keys(changed.fields);
      expect((await owner(8, 'accept', { reason: '核对', checked: checked.slice(0, -1) })).status).toBe(400);
      const result = await owner(8, 'accept', { reason: '核对', checked });
      expect(result.status).toBe(200);
      expect(await result.json()).toMatchObject({ item: { rev: 9, kind: 'report', payload: changed, status: 'accepted' } });
      expect((await send('owner', '/api/review-file', { id: row.id, rev: 9, base })).status).toBe(409);
      expect(current).toEqual(original);
    });
  });

  describe('采纳后的本机复核单', () => {
    async function accept(target = car.id, fields: Record<string, unknown> = payload.fields, kind = 'edit_car') {
      const row = { ...draft(), target, kind, payload: { ...payload, fields } };
      expect((await create(row)).status).toBe(200);
      expect((await create(action(row.id, 1, 'submit'))).status).toBe(200);
      expect((await send('owner', '/api/drafts', action(row.id, 2, 'start'))).status).toBe(200);
      const decision = action(row.id, 3, 'accept', { reason: '非公开的审核意见', checked: Object.keys(fields) });
      expect((await send('owner', '/api/drafts', decision)).status).toBe(200);
      return { id: row.id, rev: 4, base };
    }
    const path = '/api/review-file';
    it('站长可单独交接国内版本身份，不能附带原车核验结论或转交停售车', async () => {
      const target = catalog.find(c => c.verificationStatus !== 'unverified')!.id;
      const fields = { modelYear: 2026, generation: 'unknown', power: 'BEV', trim: null,
        sourceUrl: 'https://www.miit.gov.cn/test' };
      const request = await accept(target, fields, 'version');
      expect((await send(editor, path, request)).status).toBe(403);
      expect((await send('owner', path, { ...request, rev: 3 })).status).toBe(409);
      const response = await send('owner', path, request);
      expect(response.status).toBe(200);
      const contents = JSON.stringify({ schema: 'SafeCarTeamReviewV1', catalogSha256: base, kind: 'version',
        target, fields });
      expect(await response.json()).toEqual({ contents, sha256: await digest(contents) });
      const retired = await accept('exeed-sterra-et-2024', fields, 'version');
      expect((await send('owner', path, retired)).status).toBe(409);
    });
    it('只读查询采纳修订，文件不带人员、内部编号、意见、摘要或无关原车资料', async () => {
      const request = await accept();
      const revisions = () => db.prepare('SELECT * FROM revisions ORDER BY rev').all();
      const before = revisions();
      const response = await send('owner', path, request);
      expect(response.status).toBe(200);
      expect(response.headers.get('cache-control')).toBe('private, no-store');
      const contents = JSON.stringify({
        schema: 'SafeCarTeamReviewV1', catalogSha256: base, kind: 'edit_car', target: car.id, fields: payload.fields,
      });
      const result = { contents, sha256: await digest(contents) };
      expect(await response.json()).toEqual(result);
      expect(await (await send('owner', path, request)).json()).toEqual(result);
      expect(revisions()).toEqual(before);
    });
    it('只允许站长核对当前目录的已采纳申请', async () => {
      const row = draft();
      await create(row);
      const request = { id: row.id, base, rev: 1 };
      expect((await send('owner', path, request)).status).toBe(409);
      expect((await send('guest', path, request)).status).toBe(401);
      expect((await send(editor, path, request)).status).toBe(403);
      expect((await send('owner', path, request, { 'X-CSRF-Token': '' })).status).toBe(419);
      expect((await send('owner', path, request, { Origin: 'https://example.com' })).status).toBe(403);
      expect((await send('owner', path, { ...request, fields: payload.fields })).status).toBe(400);
      expect((await send('owner', path, { ...request, rev: true })).status).toBe(400);
      const newer = await accept(catalog.find((c) => c.verificationStatus === 'unverified' && c.id !== car.id)!.id);
      expect((await send('owner', path, { ...newer, rev: 2 })).status).toBe(409);
      expect((await send('owner', path, { ...newer, base: 'f'.repeat(64) })).status).toBe(409);
    });
    it('已核验车型、退出目录的旧车与掺入安全配置的申请整份停止', async () => {
      const mixed = await accept(car.id, { ...payload.fields, 'hardware.airbags.note': '合成专项建议' });
      const protectedCar = await accept(catalog.find((c) => c.verificationStatus !== 'unverified')!.id);
      const retired = await accept('exeed-sterra-et-2024');
      for (const request of [mixed, protectedCar, retired]) {
        const response = await send('owner', path, request);
        expect(response.status).toBe(409);
        expect(await response.json()).not.toHaveProperty('contents');
      }
    });
  });
  it('未配置或云端指向本地登录时拒绝运行，登录要求同源', async () => {
    expect(() =>
      configuration({ ...env, AUTH_ISSUER: 'http://localhost:9000/' }, new Request(origin)),
    ).toThrow();
    expect(() => configuration({ ...env, CLIENT_SECRET: '' }, new Request(origin))).toThrow();
    expect((await send('guest', '/api/drafts')).status).toBe(401);
    expect((await send('guest', '/auth/login', {}, { Origin: 'https://other.example.org' })).status).toBe(
      403,
    );
    const result = await send('guest', '/auth/login', {});
    expect(result.status).toBe(303);
    const url = new URL(result.headers.get('Location')!);
    expect(url.searchParams.get('code_challenge_method')).toBe('S256');
    expect(result.headers.get('Set-Cookie')).toMatch(/__Host-atlas_login=.*HttpOnly; SameSite=Lax; Secure/);
  });
  it('只允许管理员增补，含站长最多 5 人。并发新增不能超员', async () => {
    const add = (by: string) =>
      send(by, '/api/members', { action: 'add', name: uid().slice(0, 8), subject: 'auth0|' + uid() });
    expect((await add(editor)).status).toBe(403);
    const results = await Promise.all([add('owner'), add('owner'), add('owner')]);
    expect(results.map((r) => r.status).sort()).toEqual([200, 200, 409]);
    const members = await (await send('owner', '/api/members')).json();
    expect(members).toHaveLength(5);
    expect(members[0]).not.toHaveProperty('identity');
  });
  describe('站长修改编辑署名', () => {
    const request = { action: 'rename', id: editor, generation: 1, previousName: '原名', name: '新署名' };
    const rename = (changes: object = {}) => send('owner', '/api/members', { ...request, ...changes });
    beforeEach(() => {
      db.prepare('UPDATE members SET name=? WHERE id=?').run('原名', editor);
      db.prepare('UPDATE members SET name=? WHERE id=?').run('同事', peer);
    });
    it('申请、审核历史和采纳记录按原成员显示新署名，保留修订、权限与登录', async () => {
      const row = draft();
      const { id } = row;
      expect((await create(row)).ok).toBe(true);
      expect((await create(action(id, 1, 'submit'))).ok).toBe(true);
      expect((await send('owner', '/api/drafts', action(id, 2, 'start'))).ok).toBe(true);
      const accept = action(id, 3, 'accept', { reason: '核对', checked: ['price.note'] });
      expect((await send('owner', '/api/drafts', accept)).ok).toBe(true);
      const rows = () => db.prepare('SELECT * FROM revisions ORDER BY rev').all();
      const member = () => db.prepare('SELECT * FROM members WHERE id=?').get(editor);
      const before = rows(),
        originalMember = member();
      const session = await (await send(editor, '/api/session')).json();
      expect((await rename({ name: ' 新署名 ' })).status).toBe(200);
      expect(member()).toEqual({ ...originalMember, name: '新署名' });
      expect(rows()).toEqual(before);
      expect(await (await send(editor, '/api/session')).json()).toEqual({
        ...session,
        user: { ...session.user, name: '新署名' },
      });
      const list = await (await send(peer, '/api/drafts?filter=accepted')).json();
      expect(list.items).toMatchObject([{ id, author: editor, name: '新署名', rev: 4 }]);
      const read = await (await send(editor, '/api/drafts?id=' + id)).json();
      expect(read.item).toMatchObject({ name: '新署名', author: editor, status: 'accepted' });
      expect(read.history).toMatchObject([
        { name: 'owner' },
        { name: 'owner' },
        { name: '新署名' },
        { name: '新署名' },
      ]);
    });
    it('仅站长可改编辑署名，拒绝额外字段、空白、超长、重名和无变化', async () => {
      expect((await send(editor, '/api/members', request)).status).toBe(403);
      expect((await send('owner', '/api/members', request, { 'X-CSRF-Token': '' })).status).toBe(419);
      for (const change of [
        { id: 'owner', previousName: 'owner' },
        { role: 'admin' },
        { subject: 'auth0|other' },
        { generation: true },
        { previousName: undefined },
        { name: '  ' },
        { name: '\u200b' },
        { name: '甲\n乙' },
        { name: '字'.repeat(25) },
        { name: ' 原名 ' },
      ])
        expect((await rename(change)).status).toBe(400);
      for (const name of ['同事', ' owner ']) expect((await rename({ name })).status).toBe(409);
      expect((await rename({ name: '字'.repeat(24) })).ok).toBe(true);
    });
    it('两个窗口同时改同一人的署名，只保存先成功的一次', async () => {
      const results = await Promise.all([rename(), rename({ name: '另一署名' })]);
      expect(results.map((r) => r.status).sort()).toEqual([200, 409]);
      const winner = results[0].ok ? '新署名' : '另一署名';
      expect((await (await send(editor, '/api/session')).json()).user.name).toBe(winner);
    });
    it('停用使旧表单失效，修改已停用成员的署名不会恢复其权限', async () => {
      const row = draft();
      expect((await create(row)).ok).toBe(true);
      expect((await send('owner', '/api/members', { action: 'disable', id: editor, generation: 1 })).ok).toBe(
        true,
      );
      expect((await rename()).status).toBe(409);
      expect((await rename({ generation: 2 })).ok).toBe(true);
      expect((await send(editor, '/api/session')).status).toBe(401);
      const read = await (await send('owner', '/api/drafts?id=' + row.id)).json();
      expect(read.item).toMatchObject({ author: editor, authorActive: 0, name: '新署名', status: 'draft' });
    });
  });
  it('停用后立即失效，恢复不能复用旧登录', async () => {
    const update = (action: string, generation: number) =>
      send('owner', '/api/members', { action, id: editor, generation });
    expect((await update('disable', 1)).ok).toBe(true);
    expect((await create(draft())).status).toBe(401);
    expect((await update('enable', 1)).status).toBe(409);
    expect((await update('enable', 2)).ok).toBe(true);
    expect((await send(editor, '/api/session')).status).toBe(401);
  });
  it('所有成员可读，其他人不能改，换基线和跨站写入均拒绝', async () => {
    const row = draft();
    expect((await create({ ...row, base: '0'.repeat(64) })).status).toBe(409);
    expect((await send(editor, '/api/drafts', row, { 'X-CSRF-Token': '' })).ok).toBe(false);
    expect((await create(row)).status).toBe(200);
    expect((await send(peer, '/api/drafts?id=' + row.id)).ok).toBe(true);
    expect((await send(peer, '/api/drafts', action(row.id, 1, 'save', { payload }))).status).toBe(403);
    expect((await create(action(row.id, 1, 'save', { payload, target: 'other' }))).status).toBe(400);
  });
  it('仅能关闭已停用成员的未送审草稿，释放占用并保留作者', async () => {
    const row = draft();
    expect((await create(row)).ok).toBe(true);
    const close = () => send('owner', '/api/drafts', action(row.id, 1, 'archive', { reason: '停用并关闭' }));
    expect((await close()).status).toBe(403);
    await send('owner', '/api/members', { action: 'disable', id: editor, generation: 1 });
    const result = await (await close()).json();
    expect(result.item).toMatchObject({ name: editor, status: 'cancelled', rev: 2 });
    expect((await send(peer, '/api/drafts', draft())).ok).toBe(true);
  });
  it('退出仅终止当前会话，成员身份不得出现在协作列表中', async () => {
    await create(draft());
    const list = await (await send(peer, '/api/drafts')).json();
    expect(list.items).toHaveLength(1);
    for (const key of ['identity', 'subject', 'csrf', 'hash', 'payload'])
      expect(list.items[0]).not.toHaveProperty(key);
    expect((await send(editor, '/api/logout', {})).ok).toBe(true);
    expect((await send(editor, '/api/session')).status).toBe(401);
    expect((await send(peer, '/api/session')).status).toBe(200);
  });
  it('跨页筛选只看最新进度，待审核和本人的旧申请不会被新草稿挤掉', async () => {
    const row = draft();
    expect((await create(row)).ok).toBe(true);
    expect((await create(action(row.id, 1, 'submit'))).ok).toBe(true);
    for (const other of catalog.filter((c) => c.id !== car.id).slice(0, 41)) {
      expect((await send(peer, '/api/drafts', { ...draft(), target: other.id })).ok).toBe(true);
    }
    const list = async (id: string, filter: string, offset = 0) =>
      (await send(id, '/api/drafts?filter=' + filter + '&offset=' + offset)).json();
    const first = await list('owner', 'all');
    expect(first.items).toHaveLength(40);
    expect(first.more).toBe(true);
    expect(await list(peer, 'mine', 40)).toMatchObject({ items: [{ author: peer }], more: false });
    expect(await list(editor, 'mine')).toMatchObject({ items: [{ id: row.id }], more: false });
    expect((await list('owner', 'review')).items).toMatchObject([{ id: row.id, status: 'submitted' }]);
    await send('owner', '/api/drafts', action(row.id, 2, 'start'));
    expect((await list('owner', 'review')).items).toMatchObject([{ id: row.id, status: 'reviewing' }]);
    await send(
      'owner',
      '/api/drafts',
      action(row.id, 3, 'accept', { reason: '核对', checked: ['price.note'] }),
    );
    expect((await list('owner', 'review')).items).toEqual([]);
    expect((await list('owner', 'accepted')).items).toMatchObject([{ id: row.id, rev: 4 }]);
    expect((await send(editor, '/api/drafts?filter=other')).status).toBe(400);
  });
  it('同车版本申请不能同时创建，碰撞线索保留独立入口', async () => {
    const row = {
      ...draft(),
      kind: 'version',
      payload: {
        ...payload,
        fields: {
          power: 'HEV',
          generation: 'unknown',
          modelYear: 'unknown',
          trim: null,
          sourceUrl: 'https://www.miit.gov.cn/example',
        },
      },
    };
    expect((await create(row)).status).toBe(200);
    expect((await send(peer, '/api/drafts', { ...row, id: uid() })).status).toBe(409);
    expect(
      (
        await send(peer, '/api/drafts', {
          ...draft(),
          kind: 'report',
          payload: {
            ...payload,
            fields: { agency: 'C-IASI', reportUrl: 'https://www.ciasi.org.cn/products/show-906.html' },
          },
        })
      ).status,
    ).toBe(200);
  });
  it('创建和重试只有一条，重复编号不能更换载荷', async () => {
    const row = draft();
    expect((await create(row)).ok).toBe(true);
    expect((await create(row)).ok).toBe(true);
    expect((await create({ ...row, payload: { ...payload, title: '变更' } })).status).toBe(409);
    expect((await create(draft())).status).toBe(409);
    expect(db.prepare('SELECT count(*) n FROM revisions').get()?.n).toBe(1);
  });
  it('两设备保存只接受一个修订，开审与撤回互斥', async () => {
    const row = draft();
    await create(row);
    const writes = await Promise.all(
      ['甲', '乙'].map((title) => create(action(row.id, 1, 'save', { payload: { ...payload, title } }))),
    );
    expect(writes.map((r) => r.status).sort()).toEqual([200, 409]);
    expect((await create(action(row.id, 2, 'submit'))).ok).toBe(true);
    const race = await Promise.all([
      create(action(row.id, 3, 'withdraw')),
      send('owner', '/api/drafts', action(row.id, 3, 'start')),
    ]);
    expect(race.map((r) => r.status).sort()).toEqual([200, 409]);
  });
  it('审核退回再提交必须按新修订核对，采纳后锁定且保留作者', async () => {
    const row = draft();
    const by = (user: string, rev: number, op: string, more: object = {}) =>
      send(user, '/api/drafts', action(row.id, rev, op, more));
    expect((await create(row)).ok).toBe(true);
    expect((await by(editor, 1, 'submit')).ok).toBe(true);
    expect((await by('owner', 2, 'start')).ok).toBe(true);
    expect((await by('owner', 3, 'return', { reason: '核对' })).ok).toBe(true);
    expect((await by(editor, 4, 'save', { payload })).ok).toBe(true);
    expect((await by(editor, 5, 'submit')).ok).toBe(true);
    expect((await by('owner', 6, 'start')).ok).toBe(true);
    const decision = { reason: '通过', checked: ['price.note'] };
    expect((await by('owner', 3, 'accept', decision)).status).toBe(409);
    expect((await by('owner', 7, 'accept', { ...decision, checked: [] })).status).toBe(400);
    const result = await (await by('owner', 7, 'accept', decision)).json();
    expect(result.item).toMatchObject({ name: editor, status: 'accepted', rev: 8 });
    expect(result.history).toHaveLength(8);
    expect((await by(editor, 8, 'save', { payload })).status).toBe(403);
  });
});
