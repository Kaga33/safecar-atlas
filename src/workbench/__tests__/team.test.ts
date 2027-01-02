import { DatabaseSync, type SQLInputValue } from 'node:sqlite';
import { afterEach, beforeEach, describe, it, expect, vi } from 'vitest';
import worker from '../teamWorker';
import { publicationRequest } from '../teamPublish';
import { gateway } from '../teamGateway';
import { entryPath, mobileCookie } from '../teamTransport';
import { digest, identity, configuration, type Env } from '../teamAuth';
import { migration } from '../teamSchema';
import { confirmationMigration } from '../teamConfirmationSchema';
import type { Prompt, Inbox } from '../teamConfirmation';
import type { Entry } from '../teamContract';
import { galleryMigration, reviewMigration } from '../teamGallerySchema';
import { galleryPackage, imageSource, maxBytes, pieceLength, sourceChoices, validateImages, type PendingUpload } from '../teamGallery';
import { confirmedJpeg, fromBase64, imageHash, jpeg, prefixDigest, toBase64 } from '../teamImage';
import { surveyMigration } from '../teamSurveySchema';
import { iihsYearWarning } from '../teamReportCorrection';
import { euroProtocol } from '../../utils/crashReportDisplay';
import { isActiveCar } from '../../utils/catalogVisibility';
import {
  checkBoard, comparePoints, creditedPoints, creditManifest, relationTo, stage, validateBrief,
  type Brief, type SurveyCase,
} from '../teamSurvey';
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
  it('买前留意仅传已有条目的改动，恢复后不生成字段，原车不变', () => {
    const target = catalog.find(c => c.groupAdvice.pitfalls.length >= 2)!;
    const original = [...target.groupAdvice.pitfalls];
    const fields = { 'groupAdvice.pitfalls.1': '核对具体版本\n再看实车' };
    const updated = materialize('edit_car', target.id, fields, hosts);
    expect(updated.groupAdvice.pitfalls).toEqual([original[0], fields['groupAdvice.pitfalls.1'], ...original.slice(2)]);
    expect(fieldsFor('edit_car', updated)).toEqual(fields);
    expect(target.groupAdvice.pitfalls).toEqual(original);
    updated.groupAdvice.pitfalls[1] = original[1];
    expect(fieldsFor('edit_car', updated)).toEqual({});
  });
  it('拒绝整组替换、删除、移动、重复、越界或给新车指定买前留意', () => {
    const target = catalog.find(c => c.groupAdvice.pitfalls.length === 2)!;
    const first = 'groupAdvice.pitfalls.0', second = 'groupAdvice.pitfalls.1';
    const [a,b] = target.groupAdvice.pitfalls;
    const write = (fields: Record<string, unknown>) => materialize('edit_car', target.id, fields, hosts);
    for (const suffix of ['', '.2', '.01', '.-1', '[0]', '.0.x', '.length', '.__proto__', '.１']) {
      expect(() => write({ ['groupAdvice.pitfalls' + suffix]: '合成原稿' })).toThrow();
    }
    for (const value of [null, 1, false, [], {}, ' ', '\n　', '\u2060', '\u00ad', '\ufe0f', '含\t制表符', '\ud800', '🚗'.repeat(251)]) {
      expect(() => write({ [first]: value })).toThrow();
    }
    for (const fields of [
      { 'groupAdvice.pitfalls': [a, b] }, { [first]: b, [second]: a },
      { [first]: ' ' + b, [second]: '另一个建议' }, { [first]: '同文', [second]: '同文　' },
      { [first]: '\u2060' + b }, { [first]: '甲 乙', [second]: '甲\n 乙' },
    ]) expect(() => write(fields)).toThrow();
    expect(() => write({ [first]: '🚗'.repeat(250) })).not.toThrow();
    expect(() => materialize('new_car', 'car-' + 'a'.repeat(32), { [first]: '新建议' }, hosts)).toThrow();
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
    expect(row.hardware.seatbelts).toEqual({
      front: { type: '待核实', dlt: 'unknown' }, rear: { type: '待核实', dlt: 'unknown' },
    });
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
  it('两排安全带只接受精确枚举，不改原注、锁舌、标签或核验状态', () => {
    const before = original('edit_car', 'toyota-corolla-l-18-hev');
    const general = '预紧限力式（机构未细分）';
    for (const side of ['front', 'rear'] as const) {
      const path = 'hardware.seatbelts.' + side + '.type';
      for (const type of ['火药双预紧限力', '电机预紧限力', '火药预紧限力', general, '仅限力式', '普通锁止式', '待核实'] as const) {
        const expected = structuredClone(before);
        expected.hardware.seatbelts[side].type = type;
        expect(materialize('edit_car', before.id, { [path]: type }, hosts)).toEqual(expected);
      }
      for (const value of ['预紧限力', general + ' ', '预紧限力式（具体机构待核实）', false, 1, null, {}, []]) {
        expect(() => materialize('edit_car', before.id, { [path]: value }, hosts)).toThrow();
      }
    }
    const fields = { 'hardware.seatbelts.rear.type': general };
    for (const extra of [{ safetyTags: ['rear-pretensioner'] }, { 'hardware.seatbelts.rear.dlt': 'yes' },
      { 'hardware.seatbelts.rear.note': '全排' }, { verificationStatus: 'community-verified' }]) {
      expect(() => materialize('edit_car', before.id, { ...fields, ...extra }, hosts)).toThrow();
    }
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
  it('广汽丰田的车型参数只可用于官方配置表，保留原始地址', () => {
    const prefix = 'https://www.gac-toyota.com.cn/specs';
    const add = (url: string, type = 'official-spec') => materialize('edit_car', car.id, {
      referenceLinks: [...car.referenceLinks, { type, label: '配置表', url }],
    }, hosts);
    for (const suffix of ['/4', '?car=威兰达', '?car=%E5%A8%81%E5%85%B0%E8%BE%BE']) {
      const url = prefix + suffix;
      expect(add(url).referenceLinks.at(-1)?.url).toBe(url);
      expect(() => add(url, 'other')).toThrow();
      expect(() => validatePayload('version', car.id, { ...payload, fields: {
        modelYear: 2026, generation: 1, power: 'HEV', trim: null, sourceUrl: url,
      } }, true, hosts)).toThrow();
    }
    for (const suffix of [
      '', '/0', '/4?car=A', '?car=', '?car=A&car=B', '?car=A&token=1', '?car=A#x',
      '?car=%23', '?car=%26token%3D1', '?car=%2526', '?car=%E5%A8', '?car=%00',
      '?car=../secret', '?car=小车%0a', '?car=https%3A%2F%2Fexample.org', '?q=A',
    ]) expect(() => add(prefix + suffix)).toThrow();
    for (const url of [
      'https://www.gac-toyota.com.cn.example.org/specs?car=A',
      'https://www.gac-toyota.com.cn:443/specs?car=A',
      'https://www.miit.gov.cn/specs?car=A',
      'https://www.gac-toyota.com.cn/other?car=A',
    ]) expect(() => add(url)).toThrow();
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
function dbAdapter(db: DatabaseSync, beforeAppend?: () => void, beforeCleanup?: () => void) {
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
          if (sql.startsWith('INSERT INTO revisions') || sql.startsWith('INSERT INTO team_publications') ||
              sql.startsWith('UPDATE team_confirmations AS c SET answer') ||
              sql.startsWith('INSERT INTO gallery_files'))
            beforeAppend?.();
          if (sql.startsWith('DELETE FROM gallery_staging WHERE actor=')) beforeCleanup?.();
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
      for (const value of ['session=private1; ' + mobileCookie + 'session=private2', 'session=private!']) {
        const invalid = await post({ Cookie: mobileCookie + value });
        expect(invalid.status).toBe(419);
        expect(invalid.headers.get('X-Atlas-Session')).toBe('invalid-cookie');
        expect(invalid.headers.get('Set-Cookie')).toBeNull();
        const message = await invalid.text();
        expect(message).toContain('清除此站点的 Cookie');
        expect(message).not.toContain('private');
      }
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
    it('手机入口沿用服务端交叉审核范围，编辑可拒绝但不能下载', async () => {
      db.exec(surveyMigration + galleryMigration + reviewMigration);
      grantReview(peer);
      const author = await mobileAccount(editor), reviewer = await mobileAccount(peer);
      const row = draft();
      expect((await enter('/api/drafts', author, row)).ok).toBe(true);
      expect((await enter('/api/drafts', author, action(row.id, 1, 'submit'))).ok).toBe(true);
      const claim = action(row.id, 2, 'start');
      expect((await enter('/api/drafts', author, claim)).status).toBe(403);
      const started = await enter('/api/drafts', reviewer, claim);
      expect(await started.json()).toMatchObject({ item: { rev: 3, peerReview: true } });
      const rejected = await enter('/api/drafts', reviewer, action(row.id, 3, 'reject', { reason: '依据不足' }));
      expect(await rejected.json()).toMatchObject({ item: { rev: 4, status: 'rejected' } });
      expect((await enter('/api/review-file', reviewer, { id: row.id, rev: 4, base })).status).toBe(403);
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
  function grantReview(...ids: string[]) {
    env.TEAM_PEER_REVIEW = JSON.stringify({ enabled: true, reviewers: ids.map(id => ({ id, generation: 1 })) });
  }
  describe('编辑交叉审核', () => {
    const by = (actor: string, id: string, rev: number, op: string, extra: object = {}) =>
      send(actor, '/api/drafts', action(id, rev, op, extra));
    const detail = async (id: string, actor: string = peer) => {
      const response = await send(actor, '/api/drafts?id=' + id);
      expect(response.status).toBe(200);
      return (await response.json()).item;
    };
    const decision = { reason: '合成核对意见', checked: ['price.note'] };
    async function submitted(overrides: object = {}, author: string = editor) {
      const extra = author === 'owner' ? { ownerEdit: true } : {};
      const row = { ...draft(), ...overrides, ...extra };
      expect((await send(author, '/api/drafts', row)).status).toBe(200);
      expect((await by(author, row.id, 1, 'submit', extra)).status).toBe(200);
      return row.id;
    }
    it('旧稿可退回、撤销或修正，原文留在原修订，未经修正不能保存、送审或采纳', async () => {
      db.exec(surveyMigration + galleryMigration + reviewMigration);
      grantReview(peer);
      const old = { ...payload, fields: { 'price.note': '合成\t旧说明' } };
      const seed = (id: string, author: string, rev: number, status: 'draft' | 'submitted') => {
        db.prepare('INSERT INTO revisions ' +
          '(id,rev,base,target,kind,author,actor,action,status,payload,reason,operation,fingerprint,updated) ' +
          'VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,unixepoch())').run(
          id, rev, base, car.id, 'edit_car', author, author, rev === 1 ? 'save' : 'submit',
          status, JSON.stringify(old), '', uid(), 'legacy');
      };
      const first = uid();
      seed(first, editor, 1, 'draft');
      expect((await detail(first, editor)).payload).toEqual(old);
      expect((await by(editor, first, 1, 'save', { payload: old })).status).toBe(400);
      expect((await by(editor, first, 1, 'submit')).status).toBe(400);
      expect((await by(editor, first, 1, 'cancel')).ok).toBe(true);
      expect(await detail(first, editor)).toMatchObject({ payload: old, rev: 2, status: 'cancelled' });

      const id = uid();
      seed(id, 'owner', 1, 'draft');
      seed(id, 'owner', 2, 'submitted');
      expect((await by(editor, id, 2, 'start')).status).toBe(403);
      expect((await by(peer, id, 2, 'start')).ok).toBe(true);
      expect((await by(peer, id, 3, 'accept', decision)).status).toBe(400);
      expect((await by(peer, id, 3, 'return', { reason: '请修正文字' })).ok).toBe(true);
      expect(await detail(id, 'owner')).toMatchObject({ payload: old, rev: 4, status: 'returned' });
      expect((await by('owner', id, 4, 'save', { ownerEdit: true, payload })).ok).toBe(true);
      expect((await by('owner', id, 5, 'submit', { ownerEdit: true })).ok).toBe(true);
      expect(await detail(id, 'owner')).toMatchObject({ payload, rev: 6, status: 'submitted' });
      const history = db.prepare('SELECT payload FROM revisions WHERE id=? AND rev<=4').all(id);
      expect(history.map(row => JSON.parse(String(row.payload)))).toEqual([old, old, old, old]);
    });
    it('缺少问卷核对表时不开放，仍可读稿和由站长开审', async () => {
      grantReview(peer);
      const id = await submitted();
      expect(await detail(id)).not.toHaveProperty('peerReview');
      expect((await by(peer, id, 2, 'start')).status).toBe(403);
      expect((await by('owner', id, 2, 'start')).status).toBe(200);
    });
    it('默认关闭，配置须整表有效，客户端不能指定身份或扩大范围', async () => {
      db.exec(surveyMigration + galleryMigration + reviewMigration);
      const id = await submitted();
      const grant = { id: peer, generation: 1 };
      const config = { enabled: true, reviewers: [grant] };
      for (const raw of [
        undefined, '{', JSON.stringify({ ...config, enabled: 'true' }), JSON.stringify({ ...config, extra: true }),
        ...[[], [{ ...grant, id: editor }], [{ ...grant, generation: 2 }], [{ ...grant, generation: true }],
          [grant, grant], [grant, { id: 'owner', generation: 1 }], [{ ...grant, scope: 'all' }],
        ].map(reviewers => JSON.stringify({ enabled: true, reviewers })),
      ]) {
        env.TEAM_PEER_REVIEW = raw;
        expect(await detail(id)).not.toHaveProperty('peerReview');
        expect((await by(peer, id, 2, 'start')).status).toBe(403);
      }
      for (const extra of [{ peerReview: true }, { reviewers: [grant] }, { scope: 'ordinary_and_hardware' }])
        expect((await by(peer, id, 2, 'start', extra)).status).toBe(400);
      grantReview(peer, editor);
      expect((await by(peer, id, 2, 'start', { ownerEdit: true })).status).toBe(403);
      expect((await by(editor, id, 2, 'start')).status).toBe(403);
      expect((await by(peer, id, 2, 'accept', decision)).status).toBe(403);
      expect((await by(peer, id, 2, 'withdraw')).status).toBe(403);
      for (const actor of [editor, 'owner']) expect(await detail(id, actor)).not.toHaveProperty('peerReview');
      for (const path of ['/api/session', '/api/drafts?filter=review']) {
        const raw = await (await send(peer, path)).text();
        expect(raw).not.toMatch(/peerReview|reviewers|TEAM_PEER_REVIEW/);
      }
      const item = await detail(id);
      expect(item.peerReview).toBe(true);
      expect(JSON.stringify(item)).not.toContain(peer);
      expect((await send(peer, '/api/members')).status).toBe(403);
    });
    it('按项核对、必填意见与重试沿用原规则，采纳保留作者且仅站长可取普通复核单', async () => {
      db.exec(surveyMigration + galleryMigration + reviewMigration);
      grantReview(peer, editor);
      const id = await submitted();
      const start = action(id, 2, 'start');
      for (let i = 0; i < 2; i++) {
        const response = await send(peer, '/api/drafts', start);
        expect(await response.json()).toMatchObject({ item: { rev: 3, status: 'reviewing', peerReview: true } });
      }
      expect((await by(editor, id, 3, 'withdraw')).status).toBe(403);
      expect((await by(editor, id, 3, 'accept', decision)).status).toBe(403);
      for (const op of ['return', 'reject', 'accept'])
        expect((await by(peer, id, 3, op, { reason: ' ' })).status).toBe(400);
      for (const checked of [[], ['wrong'], ['price.note', 'price.note']])
        expect((await by(peer, id, 3, 'accept', { ...decision, checked })).status).toBe(400);
      const accept = action(id, 3, 'accept', decision);
      const result = await (await send(peer, '/api/drafts', accept)).json();
      expect(result.item).toMatchObject({ status: 'accepted', rev: 4, author: editor });
      expect(result.item).not.toHaveProperty('peerReview');
      expect(result.history[0]).toMatchObject({ name: peer, action: 'accept', reason: decision.reason });
      expect(await (await send(peer, '/api/drafts', accept)).json()).toEqual(result);
      expect((await send(peer, '/api/drafts', { ...accept, reason: '另一份意见' })).status).toBe(409);
      expect(db.prepare('SELECT count(*) n FROM revisions').get()?.n).toBe(4);
      const request = { id, base, rev: 4 };
      expect((await send(peer, '/api/review-file', request)).status).toBe(403);
      expect((await send('owner', '/api/review-file', request)).status).toBe(200);
    });
    it('站长投稿不能自审，两位编辑仅一人开审，退回重修后须按新一轮核对', async () => {
      db.exec(surveyMigration + galleryMigration + reviewMigration);
      grantReview(editor, peer);
      const id = await submitted({}, 'owner');
      expect((await by('owner', id, 2, 'start')).status).toBe(403);
      const results = await Promise.all([editor, peer].map(actor => by(actor, id, 2, 'start')));
      expect(results.map(r => r.status).sort()).toEqual([200, 409]);
      const [first, other] = results[0].ok ? [editor, peer] : [peer, editor];
      expect(await detail(id, first)).toHaveProperty('peerReview', true);
      for (const actor of ['owner', other]) {
        expect(await detail(id, actor)).not.toHaveProperty('peerReview');
        expect((await by(actor, id, 3, 'accept', decision)).status).toBe(403);
      }
      expect((await by(first, id, 3, 'return', { reason: '补资料' })).ok).toBe(true);
      expect(await detail(id, first)).not.toHaveProperty('peerReview');
      const revised = { ...payload, fields: { 'price.note': '重修', keywords: ['合成词'] } };
      expect((await by('owner', id, 4, 'save', { ownerEdit: true, payload: revised })).ok).toBe(true);
      expect((await by('owner', id, 5, 'submit', { ownerEdit: true })).ok).toBe(true);
      expect((await by(other, id, 6, 'start')).ok).toBe(true);
      expect((await by(first, id, 3, 'accept', decision)).status).toBe(409);
      expect((await by(first, id, 7, 'accept', decision)).status).toBe(403);
      expect((await by(other, id, 7, 'accept', decision)).status).toBe(400);
      expect((await by(other, id, 7, 'accept', { ...decision, checked: Object.keys(revised.fields) })).ok).toBe(true);
      expect((await send('owner', '/api/review-file', { id, rev: 7, base })).status).toBe(409);
      const file = await send('owner', '/api/review-file', { id, rev: 8, base });
      expect(file.status).toBe(200);
      expect(JSON.parse((await file.json()).contents).fields).toEqual(revised.fields);
    });
    it('发布接口必须核对站长、独立采纳、当次修订、内容摘要与明确动作，缺少单仓授权时关闭', async () => {
      db.exec(surveyMigration + galleryMigration + reviewMigration);
      grantReview(peer);
      const inspire = catalog.find(c => c.id === 'honda-inspire-2023')!;
      const fields = { keywords: [...inspire.keywords, '辅助检索词'] };
      const id = await submitted({ target: inspire.id, payload: { ...payload, fields } }, 'owner');
      const endpoint = '/api/drafts';
      const pending = { id, rev: 2, base, action: 'status', fingerprint: 'b'.repeat(64) };
      expect((await send('owner', endpoint, { publication: pending })).status).toBe(409);
      expect((await by(peer, id, 2, 'start')).ok).toBe(true);
      const checked = { ...decision, checked: ['keywords'] };
      expect((await by('owner', id, 3, 'accept', checked)).status).toBe(403);
      expect((await by(peer, id, 3, 'accept', checked)).ok).toBe(true);
      const item = await detail(id, 'owner');
      const body = await publicationRequest(item, 'status');
      const { publication } = body;
      for (const who of [peer, editor]) expect((await send(who, endpoint, body)).status).toBe(403);
      expect((await send('owner', endpoint, body, { 'X-CSRF-Token': 'stale' })).status).toBe(419);
      expect((await send('owner', endpoint, { ...body, ownerEdit: true })).status).toBe(400);
      for (const extra of [{ fields }, { action: 'prepare' }, { action: 'publish', confirmed: true },
        { action: 'status', confirmed: true }, { head: '1'.repeat(40) }, { target: car.id }]) {
        expect((await send('owner', endpoint, { publication: { ...publication, ...extra } })).status).toBe(400);
      }
      for (const extra of [{ rev: 3 }, { base: 'c'.repeat(64) }, { fingerprint: 'b'.repeat(64) }]) {
        expect((await send('owner', endpoint, { publication: { ...publication, ...extra } })).status).toBe(409);
      }
      const ready = { state: 'ready' as const, main: '1'.repeat(40), head: '2'.repeat(40), pr: 1 };
      const publish = await publicationRequest(item, 'publish', ready);
      for (const request of [body, await publicationRequest(item, 'prepare', { ...ready, state: 'review' }), publish]) {
        expect((await send('owner', endpoint, request)).status).toBe(503);
      }
      env.TEAM_PUBLISH_APP = 'configured';
      expect((await send('owner', '/api/review-file', { id, base, rev: 4 })).status).toBe(409);
      expect(db.prepare('SELECT rev FROM revisions WHERE id=?').all(id)).toHaveLength(4);
      expect(db.prepare('SELECT * FROM team_publications').all()).toEqual([]);
      db.prepare('UPDATE revisions SET actor=author WHERE id=? AND rev=4').run(id);
      expect((await send('owner', endpoint, publish)).status).toBe(409);
      db.prepare('UPDATE revisions SET actor=? WHERE id=? AND rev=4').run(peer, id);
      db.prepare('UPDATE revisions SET actor=? WHERE id=? AND rev=3').run(editor, id);
      expect((await send('owner', endpoint, publish)).status).toBe(409);
    });
    it('站长投稿仅在他人采纳后可导出，导出不改原稿，也不给编辑发布权限', async () => {
      db.exec(surveyMigration + galleryMigration + reviewMigration);
      grantReview(peer);
      const fields = { keywords: [...car.keywords, '合成检索词'] };
      const id = await submitted({ payload: { ...payload, fields } }, 'owner');
      const file = (rev: number, who = 'owner') => send(who, '/api/review-file', { id, rev, base });
      expect((await file(2)).status).toBe(409);
      expect((await by(peer, id, 2, 'start')).ok).toBe(true);
      const checked = { ...decision, checked: ['keywords'] };
      expect((await by('owner', id, 3, 'accept', checked)).status).toBe(403);
      expect((await by('owner', id, 3, 'accept', { ...checked, ownerEdit: true })).status).toBe(403);
      expect((await file(3)).status).toBe(409);
      expect((await by(peer, id, 3, 'accept', checked)).ok).toBe(true);
      const revisions = () => db.prepare('SELECT * FROM revisions WHERE id=? ORDER BY rev').all(id);
      const before = revisions();
      delete env.TEAM_PEER_REVIEW;
      expect(await detail(id, 'owner')).toMatchObject({ independentlyAccepted: true, author: 'owner', rev: 4 });
      const list = await (await send('owner', '/api/drafts?filter=accepted&roundup=1')).json();
      expect(list.items[0].batch).toEqual({ keys: ['keywords'], independent: true });
      expect((await file(4, peer)).status).toBe(403);
      expect((await file(4, editor)).status).toBe(403);
      expect((await file(3)).status).toBe(409);
      const contents = JSON.stringify({
        schema: 'SafeCarTeamReviewV1', catalogSha256: base, kind: 'edit_car', target: car.id, fields,
      });
      const response = await file(4);
      expect(response.status).toBe(200);
      expect(await response.json()).toEqual({ contents, sha256: await digest(contents) });
      expect(revisions()).toEqual(before);
      expect(db.prepare('SELECT * FROM team_publications').all()).toEqual([]);
      // A display status alone is insufficient, even for an otherwise valid accepted revision.
      for (const [actor, author, action] of [
        ['owner', 'owner', 'accept'], [peer, peer, 'accept'], [peer, 'owner', 'start'], [editor, 'owner', 'accept'],
      ]) {
        db.prepare('UPDATE revisions SET actor=?,author=?,action=? WHERE id=? AND rev=4').run(actor, author, action, id);
        expect(await detail(id, 'owner')).not.toHaveProperty('independentlyAccepted');
        expect((await file(4)).status).toBe(409);
      }
    });
    it('撤回和开审互斥，站长开审后他人不能接手', async () => {
      db.exec(surveyMigration + galleryMigration + reviewMigration);
      grantReview(peer);
      const id = await submitted();
      const race = await Promise.all([by(editor, id, 2, 'withdraw'), by(peer, id, 2, 'start')]);
      expect(race.map(r => r.status).sort()).toEqual([200, 409]);
      if (race[1].ok) expect((await by(peer, id, 3, 'return', { reason: '重核' })).ok).toBe(true);
      const rev = race[1].ok ? 4 : 3;
      expect(await detail(id)).not.toHaveProperty('peerReview');
      expect((await by(editor, id, rev, 'submit')).ok).toBe(true);
      expect((await by('owner', id, rev + 1, 'start')).ok).toBe(true);
      expect(await detail(id)).not.toHaveProperty('peerReview');
      expect((await by(peer, id, rev + 2, 'reject', { reason: '抢审' })).status).toBe(403);
    });
    it('开审后仍复核账号代际，停用和恢复不继承授权，站长可直接处理他人稿件', async () => {
      db.exec(surveyMigration + galleryMigration + reviewMigration);
      grantReview(peer);
      const id = await submitted();
      expect((await by(peer, id, 2, 'start')).ok).toBe(true);
      for (const [op, generation] of [['disable', 1], ['enable', 2]]) {
        expect((await send('owner', '/api/members', { action: op, id: peer, generation })).ok).toBe(true);
        expect((await by(peer, id, 3, 'accept', decision)).status).toBe(401);
      }
      const key = uid(), csrf = uid();
      auth.set(peer, { key, csrf });
      db.prepare('INSERT INTO sessions VALUES(?,?,3,?,unixepoch()+300)').run(await digest(key), peer, csrf);
      expect(await detail(id)).not.toHaveProperty('peerReview');
      expect((await by(peer, id, 3, 'accept', decision)).status).toBe(403);
      const result = await by('owner', id, 3, 'reject', { reason: '站长复核' });
      expect(await result.json()).toMatchObject({ item: { rev: 4, status: 'rejected' } });
    });
    it('新代际即使重新获权也不能直接结束旧轮次，接手会增加一条记录', async () => {
      db.exec(surveyMigration + galleryMigration + reviewMigration);
      grantReview(peer);
      const id = await submitted({}, 'owner');
      expect((await by(peer,id,2,'start')).ok).toBe(true);
      db.prepare('UPDATE members SET generation=3 WHERE id=?').run(peer);
      db.prepare('UPDATE sessions SET generation=3 WHERE member=?').run(peer);
      env.TEAM_PEER_REVIEW = JSON.stringify({ enabled: true, reviewers: [{ id: peer, generation: 3 }] });
      expect((await by(peer,id,3,'accept',decision)).status).toBe(403);
      expect(await detail(id)).toHaveProperty('peerTakeover',true);
      expect((await by(peer,id,3,'takeover')).ok).toBe(true);
      const result = await (await by(peer,id,4,'accept',decision)).json();
      expect(result.history.slice(0,3).map((r: { action: string }) => r.action)).toEqual(['accept','takeover','start']);
      expect(result.item).toMatchObject({ author: 'owner', rev: 5, status: 'accepted' });
      expect((await send('owner','/api/review-file',{ id, rev: 5, base })).status).toBe(200);
    });
    it('站长自投时原审核人停用，须由另一编辑重新开审，授权恢复竞态不能抢审', async () => {
      db.exec(surveyMigration + galleryMigration + reviewMigration);
      grantReview(peer,editor);
      const id = await submitted({}, 'owner');
      expect((await by(peer,id,2,'start')).ok).toBe(true);
      expect((await by(editor,id,3,'takeover')).status).toBe(403);
      expect((await by('owner',id,3,'takeover')).status).toBe(403);
      expect((await by('owner',id,3,'accept',decision)).status).toBe(403);
      db.prepare('UPDATE members SET active=0 WHERE id=?').run(peer);
      const next = await detail(id,editor);
      expect(next.peerTakeover).toBe(true);
      expect(next.peerReview).toBeUndefined();
      expect((await by(editor,id,3,'return',{ reason:'不能直接给意见' })).status).toBe(403);
      env.DB = dbAdapter(db, () => db.prepare('UPDATE members SET active=1 WHERE id=?').run(peer));
      expect((await by(editor,id,3,'takeover')).status).toBe(409);
      expect(await detail(id,editor)).not.toHaveProperty('peerTakeover');
      grantReview(editor);
      expect((await by(editor,id,3,'takeover')).ok).toBe(true);
      grantReview(peer,editor);
      expect((await by(peer,id,4,'accept',decision)).status).toBe(403);
      expect((await by(editor,id,4,'accept',decision)).ok).toBe(true);
    });
    it('旧结构不能开交叉审，原有站长审批可用', async () => {
      db.exec(surveyMigration + galleryMigration);
      grantReview(peer);
      const id = await submitted();
      expect((await by(peer,id,2,'start')).status).toBe(403);
      expect((await by('owner',id,2,'start')).ok).toBe(true);
      expect((await by('owner',id,3,'accept',decision)).ok).toBe(true);
    });
    it('作者状态在写入前变化时停止，不能代站长归档停用成员的稿件', async () => {
      db.exec(surveyMigration + galleryMigration + reviewMigration);
      grantReview(peer);
      const id = await submitted();
      const second = { ...draft(), kind: 'version', payload: { ...payload, fields: {
        generation: 1, modelYear: 'unknown', power: 'BEV', trim: null, sourceUrl: 'https://www.miit.gov.cn/test',
      } } };
      expect((await create(second)).ok).toBe(true);
      env.DB = dbAdapter(db, () =>
        db.prepare('UPDATE members SET active=0, generation=generation+1 WHERE id=?').run(editor));
      expect((await by(peer, id, 2, 'start')).status).toBe(409);
      expect(await detail(id)).not.toHaveProperty('peerReview');
      expect((await by(peer, id, 2, 'start')).status).toBe(403);
      expect((await by(peer, second.id, 1, 'archive', { reason: '归档' })).status).toBe(403);
    });
    it('两条买前留意必须由他人逐条核对，勾选其中一条不能采纳', async () => {
      db.exec(surveyMigration + galleryMigration + reviewMigration);
      env.TEAM_PEER_REVIEW = JSON.stringify({
        enabled: true, reviewers: [{ id: peer, generation: 1, scope: 'ordinary_and_hardware' }],
      });
      const target = catalog.find(c => c.groupAdvice.pitfalls.length >= 2 && c.verificationStatus === 'unverified')!;
      const fields = { 'groupAdvice.pitfalls.0': '核对版型', 'groupAdvice.pitfalls.1': '核对市场' };
      const id = await submitted({ target: target.id, payload: { ...payload, fields } });
      expect((await by(editor, id, 2, 'start')).status).toBe(403);
      expect(await detail(id)).not.toHaveProperty('peerReview');
      expect((await by(peer, id, 2, 'start')).status).toBe(403);
      expect((await by('owner', id, 2, 'start')).ok).toBe(true);
      const keys = Object.keys(fields);
      for (const checked of [[keys[0]], [keys[0], keys[0]], ['groupAdvice.pitfalls']])
        expect((await by('owner', id, 3, 'accept', { ...decision, checked })).status).toBe(400);
      expect((await by('owner', id, 3, 'accept', { ...decision, checked: keys })).ok).toBe(true);
      expect(await detail(id, 'owner')).toMatchObject({ status: 'accepted', payload: { fields } });
    });
    it('新车、碰撞、版本、已核验、退出公开目录、旧目录及购车建议均不能交叉审', async () => {
      db.exec(surveyMigration + galleryMigration + reviewMigration);
      env.TEAM_PEER_REVIEW = JSON.stringify({
        enabled: true, reviewers: [{ id: peer, generation: 1, scope: 'ordinary_and_hardware' }],
      });
      const newId = uid();
      for (const row of [
        { id: newId, kind: 'new_car', target: 'car-' + newId.replaceAll('-', ''), payload: { ...payload,
          fields: { brand: '合成', model: '样车', bodyType: 'mpv', energyType: 'hybrid' } } },
        { kind: 'report', payload: { ...payload,
          fields: { agency: 'C-IASI', reportUrl: 'https://www.ciasi.org.cn/products/show-906.html' } } },
        { kind: 'version', payload: { ...payload, fields: {
          generation: 1, modelYear: 'unknown', power: 'BEV', trim: null, sourceUrl: 'https://www.miit.gov.cn/test',
        } } },
        { target: catalog.find(c => c.verificationStatus !== 'unverified')!.id },
        { target: 'exeed-sterra-et-2024' },
        { payload: { ...payload, fields: { ...payload.fields, 'groupAdvice.oneLiner': '合成建议' } } },
      ]) {
        const id = await submitted(row);
        expect(await detail(id)).not.toHaveProperty('peerReview');
        expect((await by(peer, id, 2, 'start')).status).toBe(403);
      }
      db.prepare('UPDATE revisions SET base=?').run('b'.repeat(64));
      const id = await submitted();
      db.prepare('UPDATE revisions SET base=? WHERE id=?').run('b'.repeat(64), id);
      expect(await detail(id)).not.toHaveProperty('peerReview');
      expect((await by(peer, id, 2, 'start')).status).toBe(409);
    });
    it('硬件建议需要本人额外范围，撤销后不能继续，交叉采纳后站长可导出脱敏变更单', async () => {
      db.exec(surveyMigration + galleryMigration + reviewMigration);
      grantReview(editor, peer);
      const fields = { ...payload.fields, 'hardware.airbags.note': '合成说明',
        'hardware.bodyStructure.frontBumperMaterial': '合成的前梁核对说明' };
      const id = await submitted({ payload: { ...payload, fields } });
      const expanded = JSON.stringify({ enabled: true, reviewers: [
        { id: editor, generation: 1 }, { id: peer, generation: 1, scope: 'ordinary_and_hardware' },
      ] });
      expect(await detail(id)).not.toHaveProperty('peerReview');
      expect((await by(peer, id, 2, 'start')).status).toBe(403);
      env.TEAM_PEER_REVIEW = expanded;
      expect((await by(peer, id, 2, 'start')).ok).toBe(true);
      grantReview(peer);
      expect(await detail(id)).not.toHaveProperty('peerReview');
      expect((await by(peer, id, 3, 'return', { reason: '核对' })).status).toBe(403);
      env.TEAM_PEER_REVIEW = expanded;
      expect((await by(peer, id, 3, 'accept', { ...decision, checked: Object.keys(fields) })).ok).toBe(true);
      const reviewResp = await send('owner', '/api/review-file', { id, rev: 4, base });
      expect(reviewResp.status).toBe(200);
      const { contents } = await reviewResp.json();
      expect(JSON.parse(contents)).toMatchObject({ schema: 'SafeCarTeamReviewV1', kind: 'edit_car', fields });
      expect(contents).not.toMatch(/author|reason|title/);
    });
  });
  // A 32 x 16 solid colour, baseline JPEG with APP0 removed.
  const chunk = [
    '/9j/2wBDAAgGBgcGBQgHBwcJCQgKDBQNDAsLDBkSEw8UHRofHh0aHBwgJC',
    '4nICIsIxwcKDcpLDAxNDQ0Hyc5PTgyPC4zNDL/2wBDAQkJCQwLDBgNDRgy',
    'IRwhMjIyMjIyMjIyMjIyMjIyMjIyMjIyMjIyMjIyMjIyMjIyMjIyMjIyMj',
    'IyMjIyMjIyMjL/wAARCAAQACADASIAAhEBAxEB/8QAFQABAQAAAAAAAAAA',
    'AAAAAAAAAAX/xAAUEAEAAAAAAAAAAAAAAAAAAAAA/8QAFQEBAQAAAAAAAA',
    'AAAAAAAAAAAAX/xAAUEQEAAAAAAAAAAAAAAAAAAAAA/9oADAMBAAIRAxEA',
    'PwCoAuIIAD//2Q==',
  ].join('');
  describe('已采纳车稿的原编辑确认',()=>{
    beforeEach(()=>{
      db.exec(surveyMigration + galleryMigration + reviewMigration + confirmationMigration);
      db.prepare("UPDATE members SET name='编辑甲' WHERE id=?").run(editor);
    });
    const post=(actor:string,confirmation:object)=>send(actor,'/api/drafts',{confirmation});
    const list=(actor:string,offset=0)=>send(actor,'/api/drafts?confirm=inbox&offset='+offset);
    const get=(actor:string,id:string,mode='one')=>send(actor,'/api/drafts?confirm='+mode+'&id='+id);
    const ask=(draft:string)=>({action:'ask',id:uid(),draft,rev:4,base,generation:1,topic:'price.note',
      question:'这两项对应的版本是否相同？',evidence:'',origin:'ai'});
    async function approved(fields:Record<string,unknown>=payload.fields) {
      const row={...draft(),target:'nissan-sylphy-2024',payload:{...payload,fields}};
      expect((await create(row)).status).toBe(200);
      expect((await create(action(row.id,1,'submit'))).status).toBe(200);
      expect((await send('owner','/api/drafts',action(row.id,2,'start'))).status).toBe(200);
      const accept=action(row.id,3,'accept',{reason:'已逐条核对',checked:Object.keys(fields)});
      const result=await send('owner','/api/drafts',accept);
      expect(result.status).toBe(200);
      return {q:ask(row.id),row,accept,reply:await result.json() as {confirmation?:string;item:Entry}};
    }
    it('只询问已采纳的原编辑。问答不进入共享原稿、同事列表或原修订',async()=>{
      const {q,reply}=await approved();
      expect(reply.item.authorGeneration).toBe(1);
      const saved=()=>db.prepare('SELECT * FROM revisions').all();
      const before=saved();
      expect((await post(editor,q)).status).toBe(403);
      expect((await post('owner',{...q,recipient:peer})).status).toBe(400);
      for (const patch of [{generation:3},{rev:2},{base:'b'.repeat(64)},{topic:'hardware.airbags.note'},{topic:'@images'}]) {
        expect((await post('owner',{...q,...patch})).status).toBe(409);
      }
      expect((await post('owner',q)).status).toBe(200);
      expect((await post('owner',q)).status).toBe(200);
      expect((await post('owner',{...q,id:uid(),evidence:'另一张表'})).status).toBe(409);
      expect((await list(editor)).status).toBe(200);
      expect(await (await list(editor)).json()).toMatchObject({waiting:1,items:[{id:q.id,origin:'ai'}]});
      expect(await (await list(peer)).json()).toMatchObject({items:[],waiting:0});
      expect((await get(peer,q.id)).status).toBe(404);
      const keep={id:q.id,action:'keep',note:''};
      expect((await post(peer,keep)).status).toBe(404);
      expect((await post('owner',keep)).status).toBe(403);
      expect((await send(editor,'/api/drafts',{ownerEdit:true,confirmation:keep})).status).toBe(400);
      for(const op of [keep,keep]) expect(await (await post(editor,op)).json()).toMatchObject({answer:'keep',decision:'retain'});
      expect((await post(editor,{...keep,action:'revise',note:'后发的更改'})).status).toBe(409);
      expect(await (await list('owner')).json()).toMatchObject({waiting:0,returned:0});
      expect((await post('owner',{...q,id:uid()})).status).toBe(409);
      expect(await (await send(peer,'/api/drafts?id='+q.draft)).text()).not.toContain(q.question);
      expect(await (await send(peer,'/api/drafts?offset=0&filter=all&roundup=1')).text()).not.toContain(q.question);
      expect(saved()).toEqual(before);
    });
    it('暂缓后仍可补充或提出修订，登记结果不改稿，结案后同一依据不再提醒',async()=>{
      const {q}=await approved();
      q.evidence='第一份 资料';
      expect((await post('owner',q)).ok).toBe(true);
      expect((await post(editor,{id:q.id,action:'later'})).ok).toBe(true);
      expect(await (await list(editor)).json()).toMatchObject({waiting:0,deferred:1});
      expect((await post(editor,{id:q.id,action:'revise',note:' '})).status).toBe(400);
      const r=await (await post(editor,{id:q.id,action:'revise',note:'建议按年款拆开'})).json() as Prompt;
      expect(r.answer).toBe('revise');
      expect(await (await list('owner')).json()).toMatchObject({waiting:0,deferred:0,returned:1});
      const close={action:'close',id:q.id,answered:r.answered,decision:'review'};
      expect((await post(editor,close)).status).toBe(403);
      expect((await post('owner',{...close,answered:9})).status).toBe(409);
      expect((await post('owner',close)).status).toBe(200);
      expect((await post('owner',{...close,decision:'corrected'})).status).toBe(409);
      expect((await post('owner',{...q,id:uid(),evidence:'第一份 \n 资\u200b料'})).status).toBe(409);
      expect((await post('owner',{...q,id:uid(),evidence:'新增同年款出厂清单'})).status).toBe(200);
      expect((await post('owner',{...q,id:uid(),evidence:'又一份清单'})).status).toBe(409);
      expect(db.prepare('SELECT count(*) n FROM revisions').get()?.n).toBe(4);
    });
    it('账号代次变化不能接收旧私信，站长须核对新代次和新依据',async()=>{
      const {q}=await approved();
      expect((await post('owner',q)).ok).toBe(true);
      db.prepare('UPDATE members SET generation=3 WHERE id=?').run(editor);
      db.prepare('UPDATE sessions SET generation=3 WHERE member=?').run(editor);
      expect((await get(editor,q.id)).status).toBe(404);
      expect(await (await list(editor)).json()).toMatchObject({items:[]});
      expect(await (await list('owner')).json()).toMatchObject({waiting:0,items:[{available:0}]});
      expect((await post('owner',{...q,id:uid(),evidence:'新出处'})).status).toBe(409);
      expect((await post('owner',{...q,id:uid(),generation:3})).status).toBe(409);
      expect((await post('owner',{...q,id:uid(),generation:3,evidence:'新出处'})).status).toBe(200);
    });
    it('同稿明确矛盾仅在站长采纳时自动送达一次，保留意见后同一车型同一项目不再追问',async()=>{
      const fields={'hardware.activeSafety.aebStandard':true,'groupAdvice.oneLiner':'仅高配配备 AEB。'};
      const {accept,reply}=await approved(fields);
      expect(reply.confirmation).toBe('sent');
      expect((await send('owner','/api/drafts',accept)).ok).toBe(true);
      const data=await (await list(editor)).json() as Inbox;
      expect(data.items).toHaveLength(1);
      expect(data.items[0].origin).toBe('rule');
      expect((await post(editor,{action:'keep',id:data.items[0].id,note:''})).ok).toBe(true);
      expect((await approved(fields)).reply.confirmation).toBe('unchanged');
      expect((await (await list(editor)).json() as Inbox).items).toHaveLength(1);
    });
    it('一份稿件里两种明确矛盾分开核对，互不代答',async()=>{
      const fields={'hardware.activeSafety.aebStandard':true,'groupAdvice.oneLiner':'只有顶配有AEB。',
        'hardware.airbags.rearSide':true,'hardware.airbags.note':'全系不配备后排侧气囊。'};
      expect((await approved(fields)).reply.confirmation).toBe('sent');
      const data=await (await list(editor)).json() as Inbox;
      expect(data.items.map(r=>r.topic).sort()).toEqual(['hardware.activeSafety.aebStandard','hardware.airbags.rearSide']);
      expect((await post(editor,{action:'keep',id:data.items[0].id,note:''})).ok).toBe(true);
      expect(await (await list(editor)).json()).toMatchObject({waiting:1});
    });
    it('没有原厂信息或仅有外观记录不自动追问，提醒服务不可用也不重写采纳',async()=>{
      expect((await approved({'groupAdvice.oneLiner':'现场检查，未找到官方资料。'})).reply.confirmation).toBeUndefined();
      expect((await (await list(editor)).json() as Inbox).items).toHaveLength(0);
      db.exec('DROP TABLE team_confirmations');
      const {reply}=await approved({'hardware.activeSafety.aebStandard':true,'groupAdvice.oneLiner':'只有顶配有AEB。'});
      expect(reply.item.status).toBe('accepted');
      expect(reply.confirmation).toBe('unavailable');
    });
    it('补充图仅供本人和站长核对，校验分段、权限和内容，不进入原稿图库或公开文件',async()=>{
      const {q}=await approved();
      expect((await post('owner',q)).ok).toBe(true);
      const sha=await imageHash(fromBase64(chunk));
      const part={action:'part',id:q.id,sha,chunk,part:0,checked:true};
      expect((await post(editor,part)).ok).toBe(false);
      db.prepare('INSERT INTO gallery_readers VALUES (?,1),(?,1)').run(editor,peer);
      expect((await post(peer,part)).ok).toBe(false);
      expect((await post(editor,{...part,part:1})).ok).toBe(false);
      expect((await post(editor,part)).status).toBe(200);
      expect((await post(editor,part)).status).toBe(200);
      const add={action:'add',id:q.id,note:'',sha,checked:true};
      expect((await post(editor,{...add,checked:false})).status).toBe(400);
      expect((await post(editor,{...add,sha:'b'.repeat(64)})).status).toBe(409);
      expect((await post(editor,add)).status).toBe(200);
      expect((await post(editor,add)).status).toBe(200);
      expect((await get(peer,q.id,'image')).status).toBe(404);
      for(const actor of [editor,'owner']) {
        expect(await (await get(actor,q.id,'image')).json()).toEqual({id:q.id,sha,content:chunk});
        expect(await (await list(actor)).text()).not.toContain(chunk);
      }
      db.prepare('DELETE FROM gallery_readers WHERE member=?').run(editor);
      expect((await get(editor,q.id,'image')).status).toBe(404);
      expect(await (await send(peer,'/api/drafts?id='+q.draft)).text()).not.toContain(sha);
      expect(db.prepare('SELECT count(*) n FROM gallery_files').get()?.n).toBe(0);
      expect(db.prepare('SELECT count(*) n FROM gallery_staging').get()?.n).toBe(0);
    });
    it('答复被暂存替换时拒绝写入，放弃上传改文字可释放暂存',async()=>{
      const {q}=await approved();
      await post('owner',q);
      db.prepare('INSERT INTO gallery_readers VALUES (?,1)').run(editor);
      const sha=await imageHash(fromBase64(chunk));
      const part={id:q.id,sha,part:0,chunk,action:'part',checked:true};
      expect((await post(editor,part)).ok).toBe(true);
      const swap=()=>db.exec('UPDATE gallery_staging SET rowid=rowid+1');
      env.DB=dbAdapter(db,swap);
      expect((await post(editor,{id:q.id,sha,action:'add',note:'',checked:true})).status).toBe(409);
      env.DB=dbAdapter(db);
      expect((await post(editor,{...part,sha:'a'.repeat(64)})).ok).toBe(true);
      expect(db.prepare('SELECT count(*) n FROM gallery_staging').get()?.n).toBe(1);
      expect((await post(editor,{id:q.id,action:'comment',note:'仅提供说明'})).ok).toBe(true);
      expect(db.prepare('SELECT count(*) n FROM gallery_staging').get()?.n).toBe(0);
    });
  });

  describe('团队图片、站长编辑与旧目录回执', () => {
    const proposal = (photo: string) => ({
      usage: 'gallery' as const, photo, category: 'other' as const,
      source: imageSource(sourceChoices[0], '合成图', 'gallery'), caption: '图注',
    });
    const post = (actor: string, body: object) => send(actor, '/api/drafts', body);
    const file = (actor: string, draft: string, photo: string) =>
      send(actor, '/api/drafts?photo='+photo+'&draft='+draft);
    const prepare = async (draft: string) => ({
      draft, rev: 1, base, photo: uid(), part: 0, count: 1, checked: true, chunk,
      sha: await imageHash(fromBase64(chunk)),
    });
    const pending = (actor: string, id: string, rev=1) =>
      send(actor,'/api/drafts?gallery=pending&draft='+id+'&rev='+rev+'&base='+base);
    const release = (draft: string, {photo,parts,updated,stamp}: PendingUpload) => ({
      draft, rev:1, base, photo, checked:true, discard:{parts,updated,stamp},
    });
    beforeEach(() => {
      db.exec(surveyMigration);
      db.exec(galleryMigration);
      db.prepare('INSERT INTO gallery_readers VALUES (?,1)').run(editor);
    });
    it('同车提示忽略无改动和仅供核对的图片，展示图只提示有查看权限的成员', async () => {
      const first = draft();
      expect((await create(first)).ok).toBe(true);
      expect((await create(action(first.id, 1, 'submit'))).ok).toBe(true);
      expect((await post('owner', action(first.id, 2, 'start'))).ok).toBe(true);
      expect((await post('owner', action(first.id, 3, 'accept', { checked: ['price.note'], reason: '核对' }))).ok).toBe(true);
      const second = { ...draft(), payload: { ...payload, fields: {} } };
      const hint = async (id: string, actor: string = editor) =>
        (await (await send(actor, '/api/drafts?id=' + id)).json()).item.relatedChange;
      expect((await create(second)).ok).toBe(true);
      expect(await hint(first.id)).toBeUndefined();
      expect(await hint(second.id)).toBeUndefined();
      const upload = await prepare(second.id);
      expect((await create({ upload })).ok).toBe(true);
      for (const [i, usage] of (['proof', 'gallery', 'proof'] as const).entries()) {
        const picture = { ...proposal(upload.photo), usage, source: imageSource(sourceChoices[0], '合成图', usage) };
        const data = { ...second.payload, images: [picture] };
        const saved = await create(action(second.id, i + 1, 'save', { payload: data }));
        expect(saved.ok).toBe(true);
        const expected = usage === 'gallery' ? true : undefined;
        expect(await hint(first.id)).toBe(expected);
        expect(await hint(second.id, 'owner')).toBe(expected);
        expect(await hint(first.id, peer)).toBeUndefined();
        expect(await hint(second.id, peer)).toBeUndefined();
      }
    });

    it('多行图注从保存到送审、复核包保留原文，跨行隐私和多行来源不能入稿', async () => {
      const row=draft();
      expect((await create(row)).ok).toBe(true);
      const upload=await prepare(row.id);
      expect((await create({upload})).ok).toBe(true);
      const pic=proposal(upload.photo);
      const save=(caption:string,source=pic.source)=>create(action(row.id,1,'save',{
        payload:{...payload,images:[{...pic,caption,source}]},
      }));
      for (const caption of ['123 45\r\n67-8901','１２３４５\n６７８９０１','12345\n\u00a0678901',
        'htt \n ps:','ww\nw.','C:\n\\tmp','/\n/','甲\n＠乙','甲\n\t乙',
        '甲\t乙','甲\r乙','甲\u202e乙','甲\n'+'图'.repeat(179)]) {
        expect((await save(caption)).status,caption).toBe(400);
      }
      expect((await save('图注',pic.source+'\n说明')).status).toBe(400);
      const caption='甲\n'+'图'.repeat(178);
      expect((await save(caption)).ok).toBe(true);
      expect((await create(action(row.id,2,'submit'))).ok).toBe(true);
      const detail=await (await send('owner','/api/drafts?id='+row.id)).json();
      expect(detail.item.payload.images).toEqual([{...pic,caption}]);
      const image=await (await file('owner',row.id,upload.photo)).json();
      const pack=galleryPackage('edit_car',car.id,detail.item.payload.images,[],[image]);
      expect(pack.proposals[0].caption).toBe(caption);
    });
    it('兼容旧稿的分隔符和全角数字，只在回读时沿用旧规则', () => {
      const pic=proposal(uid());
      for(const patch of [{caption:'１２３４５６７８９０１'},{source:'旧稿\u2028说明'}]){
        const data={...payload,images:[{...pic,...patch}]};
        expect(validatePayload('edit_car',car.id,data,false,hosts,'stored').images).toEqual(data.images);
        expect(()=>validatePayload('edit_car',car.id,data,false,hosts)).toThrow();
      }
      const separated={...pic,caption:'第一行\u2028第二行\u2029第三行'};
      expect(validateImages([separated],[],true)).toEqual([separated]);
    });
    it('同图按修订回读来源，改用途不能升级核对图，取得授权可单独申请展示', async () => {
      const row=draft();
      await create(row);
      const upload=await prepare(row.id);
      await create({upload});
      const save=(rev:number,source:string,usage:'proof'|'gallery')=>create(action(row.id,rev,'save',{
        payload:{...payload,images:[{...proposal(upload.photo),usage,source}]},
      }));
      let rev=1;
      for (const choice of sourceChoices) {
        const source=imageSource(choice,'合成作品','proof');
        const result=await save(rev++,source,'proof');
        expect(result.ok).toBe(true);
        const detail=await (await send(editor,'/api/drafts?id='+row.id)).json();
        expect(detail.item.payload.images).toEqual([{...proposal(upload.photo),usage:'proof',source}]);
        expect((await save(rev,source,'gallery')).status).toBe(400);
      }
      for (const source of ['旧版任意署名','已获得权利人授权','来自允许转载的公开资料'])
        expect((await save(rev,source,'gallery')).status).toBe(400);
      for (const choice of sourceChoices.filter(c=>c.display)) {
        const source=imageSource(choice,'合成作品','gallery');
        expect((await save(rev++,source,'gallery')).ok).toBe(true);
        const detail=await (await send('owner','/api/drafts?id='+row.id)).json();
        expect(detail.item.payload.images).toEqual([{...proposal(upload.photo),source}]);
        const image=await (await file('owner',row.id,upload.photo)).json();
        const pack=galleryPackage('edit_car',car.id,detail.item.payload.images,[],[image]);
        expect(pack.proposals).toEqual([{source,category:'other',caption:'图注',jpeg:chunk,sha256:upload.sha}]);
      }
      expect((await create(action(row.id,rev,'submit'))).ok).toBe(true);
    });
    it('旧稿仅保留上次已申请展示的原图和来源，撤回展示后不能沿用旧许可', async () => {
      const row=draft();
      await create(row);
      const upload=await prepare(row.id);
      await create({upload});
      const old={...proposal(upload.photo),source:'旧稿署名'};
      const prior={...payload,images:[old]};
      db.prepare('UPDATE revisions SET payload=? WHERE id=? AND rev=1').run(JSON.stringify(prior),row.id);
      const read=await (await send(editor,'/api/drafts?id='+row.id)).json();
      expect(read.item.payload).toEqual(prior);
      const save=(rev:number,images:unknown[])=>create(action(row.id,rev,'save',{payload:{...payload,images}}));
      expect((await save(1,[{...old,source:'另一署名'}])).status).toBe(400);
      expect((await save(1,[old])).ok).toBe(true);
      const image=await (await file('owner',row.id,upload.photo)).json();
      expect(()=>galleryPackage('edit_car',car.id,[old],[],[image])).toThrow();
      expect(galleryPackage('edit_car',car.id,[old],[],[image],true).proposals[0].source).toBe('旧稿署名');
      expect((await save(2,[{...old,usage:'proof'}])).ok).toBe(true);
      expect((await save(3,[old])).status).toBe(400);
    });
    it('站长须单独启用编辑身份，不能自审，同事也不能代开', async () => {
      const row = draft();
      expect((await post('owner',row)).status).toBe(403);
      expect((await create({...row, ownerEdit:true})).status).toBe(403);
      expect((await post('owner',{...row, ownerEdit:false})).status).toBe(403);
      expect((await post('owner',{...row, ownerEdit:true})).status).toBe(200);
      expect((await post('owner',action(row.id,1,'submit'))).status).toBe(403);
      const upload=await prepare(row.id);
      expect((await post('owner',{upload})).status).toBe(403);
      expect((await post('owner',{ownerEdit:true,upload})).status).toBe(200);
      expect((await post('owner',action(row.id,1,'submit',{ownerEdit:true}))).status).toBe(200);
      for (const more of [{},{ownerEdit:true}])
        expect((await post('owner',action(row.id,2,'start',more))).status).toBe(403);
      expect((await post('owner',action(row.id,2,'withdraw',{ownerEdit:true}))).status).toBe(200);
      expect((await post('owner',action(row.id,3,'cancel',{ownerEdit:true}))).status).toBe(200);
      expect((await file('owner',row.id,upload.photo)).status).toBe(404);
    });
    it('只收规范预览图，清除元数据并校验尺寸、摘要与文件尾', async () => {
      const bytes=fromBase64(chunk);
      const extra=new Uint8Array([255,216,255,225,0,4,1,2,...bytes.slice(2)]);
      expect(()=>jpeg(extra)).toThrow();
      expect(toBase64(jpeg(extra,true).bytes)).toBe(chunk);
      expect(()=>jpeg(new Uint8Array([...bytes,0]))).toThrow();
      const img={photo:uid(),sha:await imageHash(bytes),width:32,height:16,content:chunk};
      expect(await confirmedJpeg(img)).toEqual(bytes);
      await expect(confirmedJpeg({...img,width:16})).rejects.toThrow();
      await expect(confirmedJpeg({...img,sha:'0'.repeat(64)})).rejects.toThrow();
    });
    it('允许只改图注，保留原链接和来源，核对图及内部编号不进入资料图复核包', async () => {
      const originals=[{url:'/images/evidence/example/demo.webp',caption:'原注',source:'原来源',category:'other' as const}];
      const change={usage:'gallery' as const,index:0,caption:'新注',source:'原来源',category:'other' as const};
      const item=proposal(uid());
      const proof={...item,usage:'proof' as const,photo:uid(),caption:'仅用于查证'};
      const img={photo:item.photo,sha:await imageHash(fromBase64(chunk)),width:32,height:16,content:chunk};
      const out=galleryPackage('edit_car',car.id,[change,item,proof],originals,[img]);
      expect(out.proposals).toHaveLength(2);
      expect(out.proposals[0]).toMatchObject({original:originals[0].url,source:'原来源',caption:'新注'});
      expect(out.proposals[1]).toMatchObject({jpeg:chunk,sha256:img.sha});
      for(const text of [item.photo,proof.photo,proof.caption]) expect(JSON.stringify(out)).not.toContain(text);
      expect(()=>galleryPackage('edit_car',car.id,[proof],originals,[])).toThrow();
      expect(()=>validateImages([item],[],false)).toThrow();
      expect(validateImages([proof],[],false)).toEqual([proof]);
      const multiline={...proof,caption:'第一行\r\n第二行'};
      expect(validateImages([multiline],[],false)).toEqual([multiline]);
      const updated={...change,caption:'第一行\n第二行'};
      expect(validateImages([updated],originals,true)).toEqual([updated]);
      for (const rows of [
        [change,change], [item,item], [change,{...change,caption:'重复'}], [{...change,caption:'原注'}],
        [{...change,index:true}], [{...change,source:'其他来源'}], [{...change,photo:item.photo}],
        [{...item,href:'external'}], [{...item,category:'constructor'}], [{...item,caption:'含@符号'}],
        [{...item,source:'https://example.org'}], [{...item,source:'123 4567 8901'}],
        Array.from({length:13},()=>proposal(uid())),
      ]) expect(()=>validateImages(rows,originals,true)).toThrow();
    });
    it('图片逐段校验权限、明确确认、当前版本和完整性，重试返回同一张图', async () => {
      const row=draft();
      expect((await create(row)).status).toBe(200);
      const upload=await prepare(row.id);
      expect((await post(peer,{upload})).status).toBe(403);
      for(const change of [{checked:false},{count:17},{part:false},{chunk:'aaaa'},{count:2},{sha:'0'.repeat(64)}])
        expect((await create({upload:{...upload,photo:uid(),...change}})).status).toBeGreaterThanOrEqual(400);
      expect((await create({upload:{...upload,rev:2}})).status).toBe(409);
      for(const photo of [upload.photo,uid()]) {
        const response=await create({upload:{...upload,photo}});
        expect(await response.json()).toMatchObject({ready:{photo:upload.photo,sha:upload.sha,width:32,height:16}});
      }
      expect(db.prepare('SELECT count(*) AS n FROM gallery_files').get()).toEqual({n:1});
      expect((await file(editor,row.id,upload.photo)).status).toBe(200);
      expect((await file('owner',row.id,upload.photo)).status).toBe(404);
      expect((await file(editor,uid(),upload.photo)).status).toBe(404);
    });
    it('首段按整张图预检配额，重试不重复占用，释放指定传输后即可重新上传', async () => {
      const {id}=await savedDraft();
      const stage=db.prepare('INSERT INTO gallery_staging VALUES (?,1,?,?,?,\'AAAA\',unixepoch())');
      for(let i=0;i<6;i++){
        const photo=uid();
        for(let part=0;part<15;part++)stage.run(editor,id,photo,part);
      }
      const upload={...await prepare(id),count:16,bytes:maxBytes,chunk:'A'.repeat(pieceLength)};
      const blocked=await create({upload});
      expect(blocked.status).toBe(409);
      expect((await blocked.json()).error).toMatch(/需 16 段，当前可用 6 段/);
      const {uploads}=await (await pending(editor,id)).json();
      expect(uploads).toHaveLength(6);
      expect(Object.keys(uploads[0]).sort()).toEqual(['parts','photo','stamp','updated']);
      const discard=release(id,uploads[0]);
      expect(await (await create({upload:discard})).json()).toEqual({draft:id,rev:1,photo:discard.photo,removed:15});
      for(const part of [0,1,0,1]){
        expect(await (await create({upload:{...upload,part}})).json()).toEqual({photo:upload.photo,part});
      }
      const current=await (await pending(editor,id)).json();
      expect(current.uploads).toHaveLength(6);
      expect(current.uploads).toContainEqual(expect.objectContaining({photo:upload.photo,parts:2}));
    });

    async function savedDraft(){
      const row=draft();
      expect((await create(row)).ok).toBe(true);
      return row;
    }
    it('拒绝跨人、跨稿、过期授权或进度已变化的清理，保留已完成图片和旧代次分段', async () => {
      const {id}=await savedDraft();
      const complete=await prepare(id);
      expect((await create({upload:complete})).ok).toBe(true);
      const upload={...await prepare(id),sha:'0'.repeat(64),count:3,chunk:'A'.repeat(pieceLength)};
      expect((await create({upload})).ok).toBe(true);
      const {uploads}=await (await pending(editor,id)).json();
      const chosen=release(id,uploads[0]);
      db.prepare('INSERT INTO gallery_readers VALUES (?,1)').run(peer);
      for(const other of [peer,'owner']){
        expect((await pending(other,id)).status).toBe(403);
        expect((await post(other,{upload:chosen,...(other==='owner'?{ownerEdit:true}:{})})).status).toBe(403);
      }
      for(const diff of [{rev:2},{base:'b'.repeat(64)},{draft:uid()},{photo:complete.photo},{checked:false},
        {part:0},{discard:{parts:true,updated:1}},{discard:{...chosen.discard,updated:1}}]){
        expect((await create({upload:{...chosen,...diff}})).ok).toBe(false);
      }
      expect((await create({upload:{...upload,part:1}})).ok).toBe(true);
      expect((await create({upload:chosen})).status).toBe(409);
      const latest=release(id,(await (await pending(editor,id)).json()).uploads[0]);
      db.prepare('UPDATE gallery_readers SET generation=2 WHERE member=?').run(editor);
      expect((await pending(editor,id)).status).toBe(403);
      expect((await create({upload:latest})).ok).toBe(false);
      db.prepare('UPDATE gallery_readers SET generation=1 WHERE member=?').run(editor);
      const stage=db.prepare('INSERT INTO gallery_staging VALUES (?,?,?,?,0,\'AAAA\',unixepoch())');
      stage.run(peer,1,id,upload.photo);
      stage.run(editor,2,id,upload.photo);
      stage.run(editor,1,uid(),upload.photo);
      expect((await create({upload:latest})).ok).toBe(true);
      expect((await create({upload:{...upload,part:1}})).status).toBe(409);
      expect((await (await pending(editor,id)).json()).uploads).toEqual([]);
      expect(db.prepare('SELECT count(*) AS n FROM gallery_staging').get()).toEqual({n:3});
      expect((await file(editor,id,complete.photo)).ok).toBe(true);
      expect(db.prepare('SELECT count(*) AS n FROM revisions').get()).toEqual({n:1});
    });
    it('站长释放仅限正式编辑，清理随修订和可编辑状态核对', async () => {
      const row=draft();
      const edit=(upload:object)=>post('owner',{ownerEdit:true,upload});
      expect((await post('owner',{...row,ownerEdit:true})).ok).toBe(true);
      const upload={...await prepare(row.id),sha:'0'.repeat(64)};
      expect((await edit(upload)).ok).toBe(false);
      const request=release(row.id,(await (await pending('owner',row.id)).json()).uploads[0]);
      expect((await post('owner',{upload:request})).status).toBe(403);
      expect((await post('owner',action(row.id,1,'save',{ownerEdit:true,payload}))).ok).toBe(true);
      expect((await edit(request)).status).toBe(409);
      expect((await pending('owner',row.id,2)).ok).toBe(true);
      expect((await post('owner',action(row.id,2,'submit',{ownerEdit:true}))).ok).toBe(true);
      expect((await edit({...request,rev:3})).status).toBe(403);
      expect((await pending('owner',row.id,3)).status).toBe(403);
      expect(db.prepare('SELECT count(*) AS n FROM gallery_staging').get()).toEqual({n:1});
    });
    it('整图大小预检不放宽成图限制，可在暂存已满时重试最后一段', async () => {
      const {id}=await savedDraft();
      const upload=await prepare(id);
      const bytes=fromBase64(chunk).length;
      db.prepare("INSERT INTO gallery_files VALUES (?,?,?,'car','edit_car',?,?,?,32,16,'AAAA',unixepoch())")
        .run(uid(),peer,uid(),base,'0'.repeat(64),150000000-bytes+1);
      const large={...upload,bytes:maxBytes,count:16,chunk:'A'.repeat(pieceLength)};
      expect((await (await create({upload:large})).json()).error).toContain('团队图片空间不足');
      expect((await create({upload:{...upload,bytes}})).status).toBe(409);
      expect((await (await pending(editor,id)).json()).uploads).toEqual([]);
      expect((await create({upload:{...upload,bytes:bytes-1}})).ok).toBe(false);
      expect(db.prepare('SELECT count(*) AS n FROM gallery_files').get()).toEqual({n:1});
      db.exec('UPDATE gallery_files SET bytes=bytes-1');
      const stage=db.prepare('INSERT INTO gallery_staging VALUES (?,1,?,?,0,\'AAAA\',unixepoch())');
      for(let i=0;i<95;i++)stage.run(editor,id,uid());
      expect(db.prepare('SELECT count(*) AS n FROM gallery_staging').get()).toEqual({n:96});
      expect((await create({upload:{...upload,bytes}})).ok).toBe(true);
      expect(db.prepare('SELECT count(*) AS n FROM gallery_staging').get()).toEqual({n:95});
    });
    it('图片校验期间若另一窗口已释放暂存，迟到的请求不能生成成图', async () => {
      const {id}=await savedDraft();
      const upload=await prepare(id);
      env.DB=dbAdapter(db,()=>db.prepare('DELETE FROM gallery_staging WHERE photo=?').run(upload.photo));
      expect((await create({upload})).status).toBe(409);
      expect(db.prepare('SELECT count(*) AS n FROM gallery_files').get()).toEqual({n:0});
      env.DB=dbAdapter(db);
      expect((await create({upload})).ok).toBe(true);
    });
    it('刷新后按连续前缀续传 16 段，旧进度、越权和乱序请求不能覆盖', async () => {
      const {id}=await savedDraft();
      const upload=await prepare(id);
      // Repeat the fixture's own quantization table to exercise the last
      // full-size request without a large binary file or external decoder.
      const sample=fromBase64(chunk);
      const table=sample.slice(2,4+sample[4]*256+sample[5]);
      const repeats=Math.floor((maxBytes-sample.length)/table.length);
      const bytes=new Uint8Array(sample.length+table.length*repeats);
      bytes.set(sample.subarray(0,2));
      for(let i=0;i<repeats;i++)bytes.set(table,2+i*table.length);
      bytes.set(sample.subarray(2),2+table.length*repeats);
      const content=toBase64(bytes),sha=await imageHash(bytes);
      const write=(part:number,stamp:string)=>create({upload:{...upload,part,count:16,sha,bytes:bytes.length,stamp,
        chunk:content.slice(part*pieceLength,(part+1)*pieceLength)}});
      const read=(actor=editor,rev=1)=>send(actor,'/api/drafts?gallery=pending&draft='+id+'&rev='+rev+'&base='+base+'&resume='+upload.photo);
      db.prepare('INSERT INTO gallery_readers VALUES (?,1)').run(peer);
      let stamp='';
      for(let i=0;i<15;i++){
        const result=await write(i,stamp);
        expect(result.ok).toBe(true);
        const {marker}=await result.json();
        expect(marker).toMatch(/^[1-9][0-9]*$/);
        stamp=stamp?stamp+','+marker:marker;
        if(!i){
          expect((await read(peer)).status).toBe(403);
          expect((await read(editor,2)).status).toBe(403);
          expect((await write(1,marker+'1')).status).toBe(409);
          expect((await write(2,marker)).status).toBe(409);
        }
      }
      const progress=await (await read()).json();
      expect(progress).toEqual({draft:id,rev:1,base,photo:upload.photo,parts:15,stamp,
        digest:await prefixDigest(content.slice(0,15*pieceLength))});
      expect((await (await write(15,progress.stamp)).json()).ready).toEqual({photo:upload.photo,sha,width:32,height:16});
      expect(db.prepare('SELECT sha,bytes FROM gallery_files').get()).toEqual({sha,bytes:bytes.length});
      expect(await (await read()).json()).toMatchObject({parts:0,stamp:'',digest:await prefixDigest('')});
      expect((await write(0,'')).ok).toBe(true);
      expect(db.prepare('SELECT count(*) AS n FROM gallery_files').get()).toEqual({n:1});
    });
    it('续传不被过期分段占满配额，查询不写库，超时的首段不能继续使用', async () => {
      const {id}=await savedDraft();
      const a={...await prepare(id),count:3,chunk:'A'.repeat(pieceLength),stamp:''};
      const b={...a,photo:uid(),count:2};
      const stage=db.prepare("INSERT INTO gallery_staging VALUES (?,1,?,?,0,'AAAA',unixepoch())");
      for(let i=0;i<93;i++)stage.run(editor,id,uid());
      const first=await (await create({upload:a})).json();
      const second=await (await create({upload:b})).json();
      expect([first.part,second.part]).toEqual([0,0]);
      db.prepare('UPDATE gallery_staging SET updated=unixepoch()-86401 WHERE photo NOT IN (?,?)').run(a.photo,b.photo);
      const count=()=>db.prepare('SELECT count(*) AS n FROM gallery_staging').get()?.n;
      expect((await (await pending(editor,id)).json()).uploads).toHaveLength(2);
      expect(count()).toBe(95);
      expect((await create({upload:{...a,part:1,stamp:first.marker}})).ok).toBe(true);
      expect(count()).toBe(3);
      db.prepare('UPDATE gallery_staging SET updated=unixepoch()-86400 WHERE photo=?').run(b.photo);
      const progress=await send(editor,'/api/drafts?gallery=pending&draft='+id+'&rev=1&base='+base+'&resume='+b.photo);
      expect(await progress.json()).toMatchObject({parts:0,stamp:''});
      expect(count()).toBe(3);
      expect((await create({upload:{...b,part:1,stamp:second.marker}})).status).toBe(409);
      expect(count()).toBe(2);
    });
    it('前段已过期时只提示核对剩余暂存，释放末段后仍能清点未回收的物理行', async () => {
      const {id}=await savedDraft();
      const upload={...await prepare(id),count:3,chunk:'A'.repeat(pieceLength)};
      for(const part of [0,1])expect((await create({upload:{...upload,part}})).ok).toBe(true);
      db.exec('UPDATE gallery_staging SET updated=unixepoch()-86400 WHERE part=0');
      const tally=async()=>(await (await send('owner','/api/drafts?roundup=1')).json()).roundup;
      expect(await tally()).toMatchObject({uploads:1,expiredParts:1});
      const {uploads}=await (await pending(editor,id)).json();
      expect(uploads).toEqual([expect.objectContaining({photo:upload.photo,parts:1,hasGap:true})]);
      const progress=await send(editor,'/api/drafts?gallery=pending&draft='+id+'&rev=1&base='+base+'&resume='+upload.photo);
      expect(progress.status).toBe(409);
      expect((await create({upload:release(id,uploads[0])})).ok).toBe(true);
      expect((await (await pending(editor,id)).json()).uploads).toEqual([]);
      expect(await tally()).toMatchObject({uploads:1,expiredParts:1});
      expect(db.prepare('SELECT part FROM gallery_staging').all()).toEqual([{part:0}]);
    });
    it('同编号同秒重传相同段数时，旧窗口的释放确认失效', async () => {
      const {id}=await savedDraft();
      const upload={...await prepare(id),count:2,chunk:'A'.repeat(pieceLength)};
      const read=async()=>release(id,(await (await pending(editor,id)).json()).uploads[0]);
      expect((await create({upload})).ok).toBe(true);
      const stale=await read();
      expect((await create({upload:stale})).ok).toBe(true);
      expect((await create({upload:{...upload,chunk:'B'.repeat(pieceLength)}})).ok).toBe(true);
      db.prepare('UPDATE gallery_staging SET updated=?').run(stale.discard.updated);
      const fresh=await read();
      expect(fresh.discard.stamp).not.toBe(stale.discard.stamp);
      expect((await create({upload:stale})).status).toBe(409);
      expect(await read()).toEqual(fresh);
      expect((await create({upload:fresh})).ok).toBe(true);
    });
    it.each(['重传','内容变化','已成图'] as const)('成图过程中同编号的分段已%s，保留新内容', async phase => {
      const {id}=await savedDraft();
      const upload=await prepare(id);
      const replace=()=>{
        if(phase==='内容变化'){
          db.prepare("UPDATE gallery_staging SET chunk='AAAA' WHERE photo=?").run(upload.photo);
          return;
        }
        db.prepare('DELETE FROM gallery_staging WHERE photo=?').run(upload.photo);
        db.prepare("INSERT INTO gallery_staging VALUES (?,1,?,?,0,'AAAA',unixepoch())").run(editor,id,upload.photo);
      };
      env.DB=phase==='已成图'?dbAdapter(db,undefined,replace):dbAdapter(db,replace);
      const result=await create({upload});
      if(phase==='已成图'){
        expect(result.ok).toBe(true);
        expect(db.prepare('SELECT content FROM gallery_files').get()).toEqual({content:chunk});
      }else{
        expect(result.status).toBe(409);
        expect(db.prepare('SELECT count(*) AS n FROM gallery_files').get()).toEqual({n:0});
      }
      expect(db.prepare('SELECT chunk FROM gallery_staging').get()).toEqual({chunk:'AAAA'});
    });
    it('图片绑定到本稿。只补图片也须逐张核对，匿名、跨稿及授权失效均不可取图', async () => {
      const row=draft();
      await create(row);
      const upload=await prepare(row.id);
      await create({upload});
      const body={...payload,fields:{},images:[proposal(upload.photo)]};
      const second={...draft(),target:catalog.find(c=>c.id!==car.id)!.id,payload:body};
      expect((await create(second)).status).toBe(409);
      expect((await create(action(row.id,1,'save',{payload:body}))).status).toBe(200);
      expect((await file(uid(),row.id,upload.photo)).status).toBe(401);
      expect((await file(peer,row.id,upload.photo)).status).toBe(404);
      const visible=await (await send(peer,'/api/drafts?id='+row.id)).json();
      expect(visible).toMatchObject({item:{imagesRestricted:true}});
      expect(JSON.stringify(visible)).not.toContain(upload.photo);
      expect((await file('owner',row.id,upload.photo)).status).toBe(200);
      db.prepare('UPDATE members SET generation=2 WHERE id=?').run(editor);
      db.prepare('UPDATE sessions SET generation=2 WHERE member=?').run(editor);
      expect((await file(editor,row.id,upload.photo)).status).toBe(404);
      expect((await create(action(row.id,2,'save',{payload}))).status).toBe(403);
      db.prepare('UPDATE gallery_readers SET generation=2 WHERE member=?').run(editor);
      expect((await create(action(row.id,2,'submit'))).status).toBe(200);
      expect((await post('owner',action(row.id,3,'start'))).status).toBe(200);
      for(const checked of [[],['image.1'],['image.0','image.0'],['image.0']]){
        const response=await post('owner',action(row.id,4,'accept',{reason:'已查对',checked}));
        expect(response.status).toBe(checked.length===1 && checked[0]==='image.0'?200:400);
      }
      expect((await create({upload})).status).toBe(403);
    });
    it('图文稿在隐藏图片和获许查看两种情况下均不能交叉审', async () => {
      grantReview(peer);
      const row = draft();
      expect((await create(row)).ok).toBe(true);
      const upload = await prepare(row.id);
      expect((await create({ upload })).ok).toBe(true);
      const body = { ...payload, images: [proposal(upload.photo)] };
      expect((await create(action(row.id, 1, 'save', { payload: body }))).ok).toBe(true);
      expect((await create(action(row.id, 2, 'submit'))).ok).toBe(true);
      for (const allowed of [false, true]) {
        if (allowed) db.prepare('INSERT INTO gallery_readers VALUES (?,1)').run(peer);
        const { item } = await (await send(peer, '/api/drafts?id=' + row.id)).json();
        expect(!!item.imagesRestricted).toBe(!allowed);
        expect(item).not.toHaveProperty('peerReview');
        expect((await post(peer, action(row.id, 3, 'start'))).status).toBe(403);
      }
    });
    it('问卷缩略图和分段原尺寸图按对应编号授权，独立于团队图片权限', async () => {
      db.prepare("INSERT INTO survey_briefs VALUES (1,?,'{}')").run(base);
      db.prepare('INSERT INTO survey_readers VALUES (1,?,1,0)').run(peer);
      db.prepare("INSERT INTO survey_views VALUES (1,1,'核对图',?,27,32,16,?)").run(base,chunk);
      for (let i=0;i<9;i++) db.prepare("INSERT INTO survey_view_parts VALUES (1,1,?,'aGVs')").run(i);
      const view=(actor:string,query='')=>send(actor,'/api/drafts?views=1'+query);
      expect(await (await view(editor)).json()).toEqual({number:1,images:[]});
      expect((await view(editor,'&position=1')).status).toBe(404);
      for(const id of ['owner',peer]){
        expect(await (await view(id)).json()).toMatchObject({images:[{preview:chunk}]});
        const query='&position=1';
        expect(await (await view(id,query)).json()).toMatchObject({next:7,content:'aGVs'.repeat(7)});
        expect(await (await view(id,query+'&from=7')).json()).toMatchObject({next:null,content:'aGVsaGVs'});
        expect((await view(id,query+'&from=-1')).status).toBe(400);
      }
      db.prepare('UPDATE survey_readers SET generation=2 WHERE member=?').run(peer);
      expect((await view(peer,'&position=1')).status).toBe(404);
    });
    describe('站长逐项登记收录明细', () => {
      const source = 'f'.repeat(64);
      const detail = async (id: string, actor = 'owner') => {
        const response = await send(actor, '/api/drafts?id=' + id);
        expect(response.status).toBe(200);
        return (await response.json()).item;
      };
      const record = (receipt: object, actor = 'owner') => post(actor, { receipt });
      const records = () => db.prepare('SELECT * FROM team_publications').all();
      async function historical(image?: 'proof' | 'gallery') {
        const target = image === 'gallery' ? 'gallery-receipt-fixture' : car.id;
        const fields = { 'price.msrpMin': 1, 'price.note': '合成历史说明' };
        const row = { ...draft(), target, payload: { ...payload, fields } };
        const id = row.id;
        expect((await create(row)).ok).toBe(true);
        let rev = 1;
        if (image) {
          const upload = await prepare(id);
          expect((await create({ upload })).ok).toBe(true);
          const published = catalog.find(c => c.id === target)!.evidenceImages?.[0];
          const picture = image === 'gallery' ? {
            usage: image, photo: upload.photo, category: published!.category,
            caption: published!.caption, source: published!.source,
          } : { ...proposal(upload.photo), usage: image };
          const body = { ...row.payload, images: [picture] };
          expect((await create(action(id, rev++, 'save', { payload: body }))).ok).toBe(true);
        }
        expect((await create(action(id, rev++, 'submit'))).ok).toBe(true);
        expect((await post('owner', action(id, rev++, 'start'))).ok).toBe(true);
        const checked = [...Object.keys(fields), ...(image ? ['image.0'] : [])];
        expect((await post('owner', action(id, rev++, 'accept', { reason: '合成意见', checked }))).ok).toBe(true);
        // Stand in for a previous deployment without writing a second catalog.
        db.prepare('UPDATE revisions SET base=? WHERE id=?').run(source, id);
        db.prepare('UPDATE gallery_files SET base=? WHERE draft=?').run(source, id);
        const marks = [
          { key: 'price.msrpMin', decision: 'held' }, { key: 'price.note', decision: 'edited' },
          ...(image === 'proof' ? [{ key: 'image.0', decision: 'proof' }] : []),
          ...(image === 'gallery' ? [{ key: 'image.0', decision: 'same', publishedIndex: 0 }] : []),
        ];
        return { id, rev, source, snapshot: base, carId: target, confirmed: true, marks };
      }
      it('旧库可读且不可写，升级后不补造或替换旧回执', async () => {
        env.TEAM_RECEIPT_SNAPSHOT = base;
        const request = await historical();
        expect(await detail(request.id)).not.toHaveProperty('canRecord');
        expect((await record(request)).status).toBe(409);
        db.prepare("INSERT INTO team_publications VALUES (?,'draft',?,?,?,?,'listed')")
          .run(base, source, request.id, request.rev, request.carId);
        expect(await detail(request.id)).toHaveProperty('release.outcome', 'listed');
        db.exec(reviewMigration);
        const item = await detail(request.id);
        expect(item).not.toHaveProperty('canRecord');
        expect(item).not.toHaveProperty('receipt');
        expect((await record(request)).status).toBe(409);
        expect(records()).toMatchObject([{ details: null }]);
      });
      it('仅精确启用当前摘要的站长可新增，保留所有修订，关闭后已有明细仍可读', async () => {
        db.exec(reviewMigration);
        const request = await historical();
        const revisions = () => db.prepare('SELECT * FROM revisions ORDER BY rev').all();
        const before = revisions();
        for (const snapshot of [undefined, '', source, base + ' ']) {
          env.TEAM_RECEIPT_SNAPSHOT = snapshot;
          expect(await detail(request.id)).not.toHaveProperty('canRecord');
          expect((await record(request)).status).toBe(403);
        }
        env.TEAM_RECEIPT_SNAPSHOT = base;
        grantReview(editor, peer);
        for (const actor of [editor, peer]) {
          expect(await detail(request.id, actor)).not.toHaveProperty('canRecord');
          expect((await record(request, actor)).status).toBe(403);
        }
        expect((await send('owner', '/api/drafts', { receipt: request }, { 'X-CSRF-Token': '' })).status).toBe(419);
        expect(await detail(request.id)).toHaveProperty('canRecord', true);
        const response = await record(request);
        expect(response.status).toBe(200);
        const { item } = await response.json();
        expect(item).not.toHaveProperty('canRecord');
        expect(item.release).toMatchObject({ outcome: 'listed', carId: request.carId });
        expect(item.receipt).toEqual({ marks: request.marks, recordedAt: expect.any(Number) });
        expect(Number.isSafeInteger(item.receipt.recordedAt)).toBe(true);
        expect(records()).toEqual([{ snapshot: base, kind: 'draft', source, ref: request.id,
          rev: request.rev, car_id: request.carId, outcome: 'listed', details: JSON.stringify(item.receipt) }]);
        expect(revisions()).toEqual(before);
        expect((await record(request)).status).toBe(409);
        expect(await (await send('owner', '/api/drafts?filter=accepted')).text()).not.toMatch(/canRecord|receipt|marks/);
        delete env.TEAM_RECEIPT_SNAPSHOT;
        expect((await detail(request.id, peer)).receipt).toEqual(item.receipt);
        expect((await create(action(request.id, request.rev, 'save', { payload }))).status).toBe(409);
      });
      it('拒绝混合请求、错车、原稿错位、漏项、错序、全保留和不符的公开值', async () => {
        db.exec(reviewMigration);
        env.TEAM_RECEIPT_SNAPSHOT = base;
        const request = await historical();
        const [price, note] = request.marks;
        const other = catalog.find(c => c.id !== car.id)!;
        expect((await post('owner', { receipt: request, action: 'accept' })).status).toBe(400);
        for (const extra of [
          { confirmed: 1 }, { confirmed: false }, { rev: true }, { actor: editor }, { outcome: 'listed' },
          { marks: [price] }, { marks: [note, price] }, { marks: [price, price] },
          { marks: [price, { ...note, decision: 'held' }] }, { marks: [{ ...price, decision: 'same' }, note] },
          { marks: [price, { ...note, actor: editor }] }, { marks: [price, { ...note, publishedIndex: 0 }] },
        ]) expect((await record({ ...request, ...extra })).status).toBe(400);
        for (const extra of [
          { id: uid() }, { rev: request.rev - 1 }, { snapshot: source }, { source: base },
          { source: 'e'.repeat(64) }, { source: '非摘要' }, { carId: other.id },
        ]) expect((await record({ ...request, ...extra })).status).toBe(409);
        expect(records()).toEqual([]);
      });
      it('只认独立采纳的最后修订，站长或编辑自审均不允许登记', async () => {
        db.exec(reviewMigration);
        env.TEAM_RECEIPT_SNAPSHOT = base;
        const request = await historical();
        for (const [status, op, actor, author, expected] of [
          ['accepted', 'save', 'owner', editor, 409], ['reviewing', 'accept', 'owner', editor, 409],
          ['accepted', 'accept', editor, editor, 409], ['accepted', 'accept', 'owner', 'owner', 409],
          ['accepted', 'accept', editor, 'owner', 409], // Last row disagrees with the actual review round.
        ] as const) {
          db.prepare('UPDATE revisions SET status=?,action=?,actor=?,author=? WHERE rev=?')
            .run(status, op, actor, author, request.rev);
          expect(await detail(request.id)).not.toHaveProperty('canRecord');
          expect((await record(request)).status).toBe(expected);
        }
        expect(records()).toEqual([]);
      });
      it('站长可为他人采纳的本人稿件登记，仅在换目录后按实际收录项登记一次', async ({ onTestFinished }) => {
        db.exec(reviewMigration);
        grantReview(peer);
        const sample = { ...structuredClone(car), id: 'owner-receipt-fixture' };
        catalog.push(sample);
        onTestFinished(() => {
          const index = catalog.indexOf(sample);
          if (index >= 0) catalog.splice(index, 1);
        });
        const fields = { keywords: [...sample.keywords, '合成检索词'] };
        const row = { ...draft(), target: sample.id, payload: { ...payload, fields }, ownerEdit: true };
        const { id } = row;
        expect((await post('owner', row)).ok).toBe(true);
        expect((await post('owner', action(id, 1, 'submit', { ownerEdit: true }))).ok).toBe(true);
        expect((await post(peer, action(id, 2, 'start'))).ok).toBe(true);
        expect((await post(peer, action(id, 3, 'accept', { reason: '合成意见', checked: ['keywords'] }))).ok).toBe(true);
        const marks = [{ key: 'keywords', decision: 'same' }];
        const request = { id, rev: 4, source, snapshot: base, carId: sample.id, confirmed: true, marks };
        env.TEAM_RECEIPT_SNAPSHOT = base;
        expect(await detail(id)).not.toHaveProperty('canRecord');
        expect((await record(request)).status).toBe(409);
        db.prepare('UPDATE revisions SET base=? WHERE id=?').run(source, id);
        expect((await record(request)).status).toBe(400);
        sample.keywords = fields.keywords;
        const revisions = () => db.prepare('SELECT * FROM revisions WHERE id=? ORDER BY rev').all(id);
        const before = revisions();
        expect((await send('owner', '/api/review-file', { id, rev: 4, base })).status).toBe(409);
        expect(await detail(id, peer)).not.toHaveProperty('canRecord');
        expect((await record(request, peer)).status).toBe(403);
        expect(await detail(id)).toHaveProperty('canRecord', true);
        expect((await record({ ...request, confirmed: false })).status).toBe(400);
        expect((await record(request)).ok).toBe(true);
        expect((await record(request)).status).toBe(409);
        expect((await detail(id)).receipt.marks).toEqual(marks);
        expect(records()).toHaveLength(1);
        expect(revisions()).toEqual(before);
      });
      it('两个窗口只能新增一次，损坏的明细不能展示或覆盖', async () => {
        db.exec(reviewMigration);
        env.TEAM_RECEIPT_SNAPSHOT = base;
        const request = await historical();
        const alternate = { ...request, marks: [request.marks[0], { ...request.marks[1], decision: 'scope' }] };
        const results = await Promise.all([record(request), record(alternate)]);
        expect(results.map(r => r.status).sort()).toEqual([200, 409]);
        const winner = results[0].ok ? request : alternate;
        const { receipt } = await detail(request.id);
        expect(receipt.marks).toEqual(winner.marks);
        expect(records()).toHaveLength(1);
        for (const bad of [
          { ...receipt, actor: peer }, { ...receipt, recordedAt: false }, { ...receipt, marks: [] },
        ]) {
          db.prepare('UPDATE team_publications SET details=?').run(JSON.stringify(bad));
          const item = await detail(request.id);
          expect(item).not.toHaveProperty('receipt');
          expect(item).not.toHaveProperty('canRecord');
          expect((await record(request)).status).toBe(409);
        }
      });
      it('资料图须逐张核对公开位置和来源，明细同原稿图权一起失效', async ({ onTestFinished }) => {
        // Exercise both a valid index and a real but mismatched second photo
        // without depending on the deployment date of any production photo.
        const sample = structuredClone(car);
        sample.id = 'gallery-receipt-fixture';
        sample.evidenceImages = ['a', 'b'].map(k => ({
          url: '/images/evidence/' + sample.id + '/' + k + '.webp',
          category: 'other', caption: '合成图注 ' + k, source: imageSource(sourceChoices[1], '合成署名 ' + k, 'gallery'),
        }));
        expect(catalog.some(c => c.id === sample.id)).toBe(false);
        catalog.push(sample);
        onTestFinished(() => {
          const at = catalog.indexOf(sample);
          if (at >= 0) catalog.splice(at, 1);
        });
        db.exec(reviewMigration);
        env.TEAM_RECEIPT_SNAPSHOT = base;
        const request = await historical('gallery');
        const [price, note, image] = request.marks;
        for (const publishedIndex of [undefined, true, -1, 1]) {
          const marks = [price, note, { ...image, publishedIndex }];
          expect((await record({ ...request, marks })).status).toBe(400);
        }
        expect((await record(request)).ok).toBe(true);
        expect((await detail(request.id, editor)).receipt.marks).toEqual(request.marks);
        db.prepare('UPDATE gallery_readers SET generation=2 WHERE member=?').run(editor);
        for (const actor of [peer, editor]) {
          const item = await detail(request.id, actor);
          expect(item.imagesRestricted).toBe(true);
          expect(item).not.toHaveProperty('receipt');
          expect(item.payload).not.toHaveProperty('images');
          expect(JSON.stringify(item)).not.toContain('publishedIndex');
        }
      });
      it('核对图不能标成公开图，写入前图片归属改变时拒绝登记', async () => {
        db.exec(reviewMigration);
        env.TEAM_RECEIPT_SNAPSHOT = base;
        const request = await historical('proof');
        const marks = [...request.marks.slice(0, 2), { key: 'image.0', decision: 'same', publishedIndex: 0 }];
        expect((await record({ ...request, marks })).status).toBe(400);
        expect(await detail(request.id)).toHaveProperty('canRecord', true);
        env.DB = dbAdapter(db, () => db.prepare('UPDATE gallery_files SET base=?').run(base));
        expect((await record(request)).status).toBe(409);
        expect(await detail(request.id)).not.toHaveProperty('canRecord');
        expect(records()).toEqual([]);
      });
      it('写入前站长会话失效时原子拒绝', async () => {
        db.exec(reviewMigration);
        env.TEAM_RECEIPT_SNAPSHOT = base;
        const request = await historical();
        env.DB = dbAdapter(db, () => db.prepare("UPDATE sessions SET expires=0 WHERE member='owner'").run());
        expect((await record(request)).status).toBe(409);
        expect((await record(request)).status).toBe(401);
        expect(records()).toEqual([]);
      });
    });
    it('仅在已采纳原稿和当前目录回执完全对应时标注，历史上传图可读、旧稿不可改',async()=>{
      const row=draft();
      await create(row);
      const upload=await prepare(row.id);
      await create({upload});
      const body={...payload,images:[proposal(upload.photo)]};
      await create(action(row.id,1,'save',{payload:body}));
      const old='f'.repeat(64);
      db.prepare("UPDATE revisions SET base=?,status='accepted' WHERE id=?").run(old,row.id);
      db.prepare('UPDATE gallery_files SET base=? WHERE draft=?').run(old,row.id);
      const detail=async()=> (await send(editor,'/api/drafts?id='+row.id)).json();
      const record=(snapshot:string,source:string,ref:string,rev:number,carId:string)=>
        db.prepare("INSERT INTO team_publications VALUES (?,'draft',?,?,?,?,'listed')").run(snapshot,source,ref,rev,carId);
      record(old,old,row.id,2,car.id);
      record(base,base,row.id,2,car.id);
      record(base,old,row.id,1,car.id);
      record(base,old,uid(),2,car.id);
      expect(await detail()).not.toHaveProperty('item.release');
      record(base,old,row.id,2,car.id);
      const release={outcome:'listed',carId:car.id};
      expect(await detail()).toMatchObject({item:{release}});
      expect(await (await send(editor,'/api/drafts?filter=accepted')).json()).toMatchObject({items:[{release}]});
      expect((await file(editor,row.id,upload.photo)).status).toBe(200);
      expect((await file(peer,row.id,upload.photo)).status).toBe(404);
      expect((await create(action(row.id,2,'save',{payload}))).status).toBe(409);
      db.prepare("UPDATE team_publications SET car_id='absent'").run();
      expect(await detail()).not.toHaveProperty('item.release');
    });
  });
  describe('问卷初审与站长决定', () => {
    const brief: Brief = {
      car: '合成车', topic: '版本核对', scope: '单一版本', legacy: true, overseas: false,
      targets: [car.id], separate: ['different'], names: ['合成样车'],
      points: [
        { label: '原厂表', summary: '合成价格', scope: 'comparable', fields: ['price.msrpMin'], expected: 1 },
        { label: '覆盖', summary: '待补原件', scope: 'missing', fields: ['hardware.airbags.curtainType'] },
      ],
      links: [{ label: '公开依据', url: 'https://www.iihs.org/fixture/' }],
    };
    const board = async (actor: string = editor) => {
      const response = await send(actor, '/api/drafts?survey=board');
      expect(response.status).toBe(200);
      const data = await response.json();
      checkBoard(data);
      return data;
    };
    const read = async (actor: string = editor) => (await board(actor)).cases[0];
    const data = ({ number, rev, context }: SurveyCase, more: object = {}) => ({
      number, rev, context, operation: uid(), action: 'suggest_yes', picks: ['use','hold'], checked: true,
      basedOn: 0, note: '核对原厂表', ...more,
    });
    const submit = (actor: string, survey: object) => send(actor, '/api/drafts', { survey });
    beforeEach(() => {
      db.exec(surveyMigration);
      db.prepare('INSERT INTO survey_briefs VALUES(1,?,?)').run(base,JSON.stringify(brief));
      db.prepare('INSERT INTO survey_readers VALUES(1,?,1,1)').run(editor);
    });
    const grantSecond = () => db.prepare('INSERT INTO survey_readers VALUES(1,?,1,0)').run(peer);
    it('交叉审排除双方历史同源、车型别名和无从定位的线索，不向编辑返回冲突详情', async () => {
      db.exec(galleryMigration + reviewMigration);
      grantReview(peer);
      const row = draft();
      expect((await create(row)).ok).toBe(true);
      expect((await create(action(row.id, 1, 'submit'))).ok).toBe(true);
      const readDraft = async () => (await send(peer, '/api/drafts?id=' + row.id)).json();
      const blocked = async () => {
        const result = await readDraft();
        expect(result.item).not.toHaveProperty('peerReview');
        expect(JSON.stringify(result)).not.toMatch(/sameSource|same_source|合成车|reviewers/);
        expect((await send(peer, '/api/drafts', action(row.id, 2, 'start'))).status).toBe(403);
      };
      await blocked();
      db.prepare('UPDATE survey_briefs SET base=?').run('b'.repeat(64));
      db.prepare('UPDATE survey_readers SET member=?,generation=7').run(peer);
      const setBrief = (value: object) => db.prepare('UPDATE survey_briefs SET brief=?').run(JSON.stringify(value));
      for (const source of [
        brief, { ...brief, targets: [], names: ['零跑·Ｃ１６'] },
        { ...brief, targets: ['elsewhere'], separate: [car.id] }, { ...brief, targets: [], names: [] }, {},
      ]) {
        setBrief(source);
        await blocked();
      }
      setBrief({ ...brief, targets: ['elsewhere'] });
      expect((await readDraft()).item.peerReview).toBe(true);
      expect((await send(peer, '/api/drafts', action(row.id, 2, 'start'))).ok).toBe(true);
    });
    it('审核人参与过同车问卷初审时不能再作为独立编辑开审', async () => {
      db.exec(galleryMigration + reviewMigration);
      grantReview(peer);
      grantSecond();
      db.prepare('UPDATE survey_readers SET same_source=0').run();
      const row = draft();
      expect((await create(row)).ok).toBe(true);
      expect((await create(action(row.id, 1, 'submit'))).ok).toBe(true);
      expect((await submit(peer, data(await read(peer)))).ok).toBe(true);
      expect((await send(peer, '/api/drafts', action(row.id, 2, 'start'))).status).toBe(403);
    });
    it('采纳写入前新增同源标记时停止，保留原开审记录', async () => {
      db.exec(galleryMigration + reviewMigration);
      grantReview(peer);
      db.prepare('UPDATE survey_readers SET same_source=0').run();
      const row = draft();
      expect((await create(row)).ok).toBe(true);
      expect((await create(action(row.id, 1, 'submit'))).ok).toBe(true);
      expect((await send(peer, '/api/drafts', action(row.id, 2, 'start'))).ok).toBe(true);
      env.DB = dbAdapter(db, () => db.prepare('UPDATE survey_readers SET same_source=1').run());
      const decide = action(row.id, 3, 'accept', { reason: '已复核', checked: ['price.note'] });
      expect((await send(peer, '/api/drafts', decide)).status).toBe(409);
      expect((await send(peer, '/api/drafts', decide)).status).toBe(403);
      const { item } = await (await send(peer, '/api/drafts?id=' + row.id)).json();
      expect(item).toMatchObject({ rev: 3, status: 'reviewing' });
      expect(item).not.toHaveProperty('peerReview');
    });
    it('按编号和账号代际授权，列表不默认传送问卷', async () => {
      db.prepare('INSERT INTO survey_briefs VALUES(2,?,?)').run(base,JSON.stringify(brief));
      expect((await board('owner')).cases.length).toBe(2);
      expect((await board()).cases.length).toBe(1);
      expect((await board(peer)).cases).toEqual([]);
      const task = await read();
      expect((await submit(peer, data(task))).status).toBe(403);
      expect((await submit(editor, data(task, { number: 2 }))).status).toBe(403);
      expect(await (await send(editor, '/api/drafts')).json()).not.toHaveProperty('surveys');
      expect(await (await send(editor, '/api/drafts?surveys=1')).json()).toMatchObject({surveys:{cases:[task]}});
      db.prepare('UPDATE members SET generation=2 WHERE id=?').run(editor);
      db.prepare('UPDATE sessions SET generation=2 WHERE member=?').run(editor);
      expect((await board()).cases).toEqual([]);
      expect((await submit(editor, data(task))).status).toBe(403);
      expect((await send(editor, '/api/drafts?survey=board', undefined, { 'X-CSRF-Token': '' })).status).toBe(419);
    });
    it('隔离同源标记和其他编辑的记录，只有站长可决定，重复提交不重复计贡献', async () => {
      grantSecond();
      const task = await read();
      const recommendation = data(task);
      expect((await submit(editor, data(task,{action:'approve'}))).status).toBe(403);
      expect((await submit('owner', recommendation)).status).toBe(403);
      expect((await submit(editor, recommendation)).ok).toBe(true);
      expect((await submit(editor, recommendation)).ok).toBe(true);
      expect((await submit(editor, {...recommendation,note:'另一份理由'})).status).toBe(409);
      expect((await submit(peer, data(task))).status).toBe(409);
      const other = await read(peer);
      expect(other.rev).toBe(1);
      expect(other.suggestions).toEqual([]);
      expect(other.history).toBeUndefined();
      expect((await read()).suggestions[0]).not.toHaveProperty('sameSource');
      expect((await submit(peer, data(other, {action:'suggest_no', picks:['skip','hold'], note:'需补证'}))).ok).toBe(true);
      const review = await read('owner');
      expect(review.suggestions).toMatchObject([{action:'suggest_no'}, {sameSource:true, action:'suggest_yes'}]);
      expect(creditedPoints(review)).toEqual([]);
      expect((await submit('owner', data(review, {action:'approve',basedOn:2}))).status).toBe(409);
      const decision = data(review,{action:'approve',basedOn:1,note:'站长核对完成'});
      expect((await submit('owner', decision)).ok).toBe(true);
      expect(await (await submit('owner', decision)).json()).toMatchObject({
        receipt: {number:1,rev:3,operation:decision.operation,action:'approve'},
      });
      const accepted = await read('owner');
      expect(accepted.history).toHaveLength(3);
      expect(accepted.final?.basedOn).toBe(1);
      const manifest = creditManifest(await board('owner'));
      expect(manifest.approved).toEqual([{number:1,rev:3,labels:['原厂表']}]);
      expect(JSON.stringify(manifest)).not.toMatch(/核对|站长|同源|https/);
      const visible = JSON.stringify(await read(peer));
      for (const word of [editor, 'sameSource','核对原厂表','站长核对完成']) expect(visible).not.toContain(word);
      expect((await submit(editor,data(accepted))).status).toBe(409);
      expect((await submit('owner', data(accepted, {action:'reject', picks:[]}))).status).toBe(409);
      expect((await submit('owner', data(accepted, {action:'reopen', picks:[]}))).ok).toBe(true);
      const reopened = await read('owner');
      expect(reopened.suggestions).toHaveLength(0);
      expect(creditedPoints(reopened)).toEqual([]);
      expect((await submit('owner', data(reopened, {action:'reject', picks:[]}))).ok).toBe(true);
      expect(stage(await read())).toBe('已拒绝');
      expect((await read('owner')).history).toHaveLength(5);
      expect(creditManifest(await board('owner')).approved).toEqual([]);
      expect(db.prepare('SELECT count(*) AS n FROM revisions').get()).toMatchObject({n:0});
    });
    it('按同车申请更新比对上下文，过期建议不能复用，过期结论暂停署名', async () => {
      const task = await read();
      expect((await submit(editor,data(task))).ok).toBe(true);
      const row = {...draft(), target:car.id, payload:{...payload,fields:{'price.msrpMin':2}}};
      expect((await create(row)).ok).toBe(true);
      const changed = await read('owner');
      expect(changed.related[0]).toMatchObject({sameSource:true,fields:[{result:'different',value:2}]});
      expect((await read()).related[0]).not.toHaveProperty('sameSource');
      expect((await read()).context).toBe(changed.context);
      expect(changed.suggestions[0].stale).toBe(true);
      expect((await submit(editor, data(changed,{context:task.context}))).status).toBe(409);
      expect((await submit('owner',data(changed,{action:'approve',basedOn:1}))).status).toBe(409);
      expect((await submit('owner',data(changed,{action:'approve'}))).ok).toBe(true);
      expect(creditedPoints(await read('owner'))).toEqual(['原厂表']);
      expect((await create(action(row.id,1,'save',{payload}))).ok).toBe(true);
      const current = await read('owner');
      expect(creditedPoints(current)).toEqual([]);
      expect(current.final?.stale).toBe(true);
      expect((await submit('owner',data(current,{action:'reopen',picks:[]}))).ok).toBe(true);
    });
    it('并发建议只追加一次，停用后旧建议保留但不可直接采用', async () => {
      grantSecond();
      const task = await read();
      const results = await Promise.all([submit(editor,data(task)), submit(peer,data(task))]);
      expect(results.map(r => r.status).sort()).toEqual([200,409]);
      const actor = results[0].ok ? editor : peer;
      const current = await read('owner');
      expect(current.history).toHaveLength(1);
      db.prepare('UPDATE members SET active=0,generation=generation+1 WHERE id=?').run(actor);
      expect((await read('owner')).suggestions[0].stale).toBe(true);
      expect((await submit('owner',data(current,{action:'approve',basedOn:1}))).status).toBe(409);
      expect((await submit(actor,data(current))).status).toBe(401);
    });
    it('打开和刷新申请时重读同车问卷，其他车辆的修订不改变核对范围', async () => {
      const row = {...draft(),target:car.id};
      expect((await create(row)).ok).toBe(true);
      const before = await read();
      const unrelated = catalog.find(c => c.id !== car.id)!;
      expect((await create({...draft(), target: unrelated.id})).ok).toBe(true);
      expect((await read()).context).toBe(before.context);
      expect((await submit(editor,data(before))).ok).toBe(true);
      const visible = await (await send('owner','/api/drafts?id='+row.id+'&surveys=1')).json();
      expect(visible).toMatchObject({surveys:{cases:[{rev:1,related:[{id:row.id,rev:1}]}]}});
      expect(await (await send(peer,'/api/drafts?id='+row.id+'&surveys=1')).json())
        .toMatchObject({surveys:{cases:[]}});
    });
    it('冻结后原关联与署名决定可读，只按原单号、版本和线上回执标注，不重复记入新清单', async () => {
      db.exec(galleryMigration);
      const row = {...draft(),payload:{...payload,fields:{'price.msrpMin':2}}};
      expect((await create(row)).ok).toBe(true);
      expect((await submit('owner',data(await read('owner'),{action:'approve'}))).ok).toBe(true);
      expect(creditManifest(await board('owner')).approved).toHaveLength(1);
      const source='f'.repeat(64);
      db.prepare('UPDATE survey_briefs SET base=?').run(source);
      db.prepare('UPDATE revisions SET base=? WHERE id=?').run(source,row.id);
      const receipt=db.prepare("INSERT INTO team_publications VALUES (?,'survey',?,'1',?,?,'listed')");
      receipt.run(base,source,2,car.id);
      const unmatched=await read();
      expect(unmatched.frozen).toBe(true);
      expect(unmatched.release).toBeUndefined();
      expect(unmatched.related[0]).toMatchObject({id:row.id,archived:true});
      expect(unmatched.related[0]).not.toHaveProperty('sameSource');
      expect((await read('owner')).related[0]).toMatchObject({sameSource:true});
      receipt.run(base,source,1,car.id);
      const item=await read('owner');
      expect(item.release).toEqual({outcome:'listed',carId:car.id});
      expect(stage(item)).toBe('已收录 · 历史问卷');
      expect(item.final?.picks).toEqual(['use','hold']);
      expect(creditManifest(await board('owner')).approved).toEqual([]);
      expect((await submit('owner',data(item,{action:'reopen',picks:[]}))).status).toBe(409);
      for(const override of [{frozen:false},{rev:2},{release:{outcome:'other',carId:car.id}}])
        expect(()=>checkBoard({cases:[{...item,...override}]})).toThrow();
    });
    it('拒收自由附件、隐私、其他输入、空采纳、不完整选择和目录错配', async () => {
      const task = await read();
      for (const change of [{picks:['use']},{picks:['use','use']},{picks:['hold','skip']},{picks:[true,0]},
        {checked:1},{basedOn:true},{note:' '},{note:'https://example.org/'},{note:'a@example.org'},
        {note:'12345678901'},{attachments:[]},{nickname:'私人'},{action:'suggest_no'},{action:'save'}]) {
        expect((await submit(editor,data(task,change))).status).toBe(400);
      }
      expect((await send(editor,'/api/drafts',{survey:data(task),payload})).status).toBe(400);
      db.exec("UPDATE survey_briefs SET base='different'");
      const frozen = await read();
      expect(frozen.frozen).toBe(true);
      expect((await submit(editor,data(frozen))).status).toBe(409);
      expect((await read()).rev).toBe(0);
    });
    it('不向问卷传输非白名单字段或原文，非法链接不影响正常的协作列表', async () => {
      for (const url of ['https://www.iihs.org@localhost/x', 'https://www.iihs.org/x?name=test',
        'https://www.iihs.org/x#me', 'file:///private', 'https://www.iihs.org.evil.test/x']) {
        expect(() => validateBrief({...brief, links:[{url,label:'依据'}]})).toThrow();
      }
      for (const value of [
        {...brief, names: [true]}, {...brief, overseas:true}, {...brief, nickname:'匿名'},
        {...brief, points:[{...brief.points[0],fields:['hardware.airbags.note']}]},
        {...brief, points:[{...brief.points[0],expected:Infinity}]},
      ]) expect(() => validateBrief(value)).toThrow();
      db.prepare('UPDATE survey_briefs SET brief=?').run(JSON.stringify({...brief,raw:'禁止传输'}));
      const page = await send(editor, '/api/drafts?surveys=1');
      expect(await page.json()).toEqual({items:[],more:false,surveys:null});
      expect((await send(editor,'/api/drafts?survey=board')).ok).toBe(false);
    });
    it('同名车只提示，版本分离，海外和未知不判相符，布尔值与数字严格区分', () => {
      expect(relationTo(brief,'x',{brand:'合成', model:'样车'})).toBe('possible');
      expect(relationTo(brief,'x',{brand:'其它', model:'样车'})).toBeUndefined();
      expect(relationTo(brief,'x',{brand:'合成', model:'样车L'})).toBeUndefined();
      expect(relationTo(brief,'different',{brand:'合成', model:'样车'})).toBe('separate');
      const values = (v: unknown, mode: 'target'|'possible'|'separate'|'overseas' = 'target') =>
        comparePoints(brief, mode, {'price.msrpMin':v, 'price.note':'说明'})[0]?.result;
      expect(values(1)).toBe('matches');
      expect(values(true)).toBe('different');
      expect(values(null)).toBe('check');
      expect(values(Infinity)).toBeUndefined();
      expect(values(1,'possible')).toBe('check');
      expect(values(1,'overseas')).toBe('check');
      expect(values(1,'separate')).toBeUndefined();
    });
  });
  describe('已有碰撞报告的修正申请', () => {
    it('旧欧规建议只读留档，作者可撤销，站长可退回，不能原样重存、送审、接收或导出', async () => {
      const car = catalog.find(c => isActiveCar(c) && c.crashTests.some(t => euroProtocol(t) === 'new'))!;
      const reportIndex = car.crashTests.findIndex(t => euroProtocol(t) === 'new');
      const { agency, reportUrl } = car.crashTests[reportIndex];
      const valid = { agency, reportUrl, reportIndex, 'fix.testedTrim': '合成修正' };
      const old = { ...payload, fields: { ...valid, 'fix.protocolVersion': '待人工核对的旧规程' } };
      const seed = (rev: number) => {
        const id = uid();
        const insert = db.prepare('INSERT INTO revisions ' +
          '(id,rev,base,target,kind,author,actor,action,status,payload,reason,operation,fingerprint,updated) ' +
          'VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,unixepoch())');
        for (const [i, [op, status]] of [['save', 'draft'], ['submit', 'submitted'],
          ['start', 'reviewing'], ['accept', 'accepted']].slice(0, rev).entries())
          insert.run(id, i+1, base, car.id, 'report', editor, i<2 ? editor : 'owner',
            op, status, JSON.stringify(old), op === 'accept' ? '旧意见' : '', uid(), 'legacy');
        return id;
      };
      const draft = seed(1);
      expect((await create(action(draft, 1, 'save', { payload: old }))).status).toBe(400);
      expect((await create(action(draft, 1, 'submit'))).status).toBe(400);
      expect((await (await create(action(draft, 1, 'cancel'))).json()).item)
        .toMatchObject({ payload: old, status: 'cancelled' });
      const submitted = seed(2);
      const review = (op: string, extra = {}) => send('owner', '/api/drafts',
        action(submitted, op === 'start' ? 2 : 3, op, extra));
      expect((await review('start')).ok).toBe(true);
      const decision = { reason: '请核实', checked: Object.keys(old.fields) };
      expect((await review('accept', decision)).status).toBe(400);
      const back = await review('return', { reason: decision.reason });
      expect((await back.json()).item).toMatchObject({ payload: old, status: 'returned' });
      expect((await create(action(submitted, 4, 'save', { payload: { ...payload, fields: valid } }))).ok).toBe(true);
      expect((await create(action(submitted, 5, 'submit'))).ok).toBe(true);
      const history = db.prepare('SELECT payload FROM revisions WHERE id=? AND rev<=4').all(submitted);
      expect(history.map(r => JSON.parse(String(r.payload)))).toEqual([old, old, old, old]);
      const exportReply = await send('owner', '/api/review-file', { id: seed(4), rev: 4, base });
      expect(exportReply.status).toBe(400);
      expect((await exportReply.json()).error).toContain('人工核对原规程');
    });

    it('区分 IIHS 链接的车型年与发布年，提示跨年替换但不改原记录', () => {
      const url = 'https://www.iihs.org/ratings/vehicle/test/fixture/2023/';
      const fields = { agency: 'IIHS', reportIndex: 0, reportUrl: url, 'fix.testYear': 2022 };
      expect(iihsYearWarning(fields)).toContain('2023 款');
      expect(iihsYearWarning(fields)).toContain('2022 年');
      expect(iihsYearWarning({ ...fields, 'fix.reportUrl':url.replace('2023','2021') })).toContain('2021 款');
      expect(iihsYearWarning({ ...fields, 'fix.testYear':2023 })).toBe('');
      expect(iihsYearWarning({ ...fields, 'fix.testYear':true })).toBe('');
      expect(iihsYearWarning({ ...fields, agency:'C-IASI' })).toBe('');
      expect(iihsYearWarning({ ...fields, reportUrl:'https://example.org/2022' })).toBe('');
      expect(fields.reportUrl).toBe(url);
    });
    const current = catalog.find(c => c.crashTests.length > 1)!;
    const reportAt = (reportIndex: number) => {
      const { agency, reportUrl } = current.crashTests[reportIndex];
      return { ...payload, fields: { agency, reportUrl, reportIndex, 'fix.testedTrim': '合成送测配置' } };
    };
    const correction = () => ({ ...draft(), target: current.id, kind: 'report', payload: reportAt(1) });

    it('同车提示仅比较同目录的车型修订和报告修正，忽略线索、撤销、过期修订和其他目录', async () => {
      const row = { ...draft(), target: current.id };
      const report = correction();
      const { agency, reportUrl } = report.payload.fields;
      const lead = { ...draft(), target: current.id, kind: 'report', payload: { ...payload, fields: { agency, reportUrl } } };
      const read = async (id: string) => (await (await send(peer, '/api/drafts?id=' + id)).json()).item;
      expect((await create(row)).ok).toBe(true);
      expect((await create(lead)).ok).toBe(true);
      expect(await read(row.id)).not.toHaveProperty('relatedChange');
      expect(await read(lead.id)).not.toHaveProperty('relatedChange');
      const saved = await (await create(report)).json();
      expect(saved.item.relatedChange).toBe(true);
      expect((await read(row.id)).relatedChange).toBe(true);
      expect(await read(lead.id)).not.toHaveProperty('relatedChange');
      expect((await create(action(row.id, 1, 'save', { payload: { ...payload, fields: {} } }))).ok).toBe(true);
      expect(await read(report.id)).not.toHaveProperty('relatedChange');
      expect(await read(row.id)).not.toHaveProperty('relatedChange');
      expect((await create(action(row.id, 2, 'save', { payload }))).ok).toBe(true);
      expect((await read(report.id)).relatedChange).toBe(true);
      expect((await create(action(report.id, 1, 'cancel'))).ok).toBe(true);
      expect(await read(row.id)).not.toHaveProperty('relatedChange');
      const other = correction();
      expect((await create(other)).ok).toBe(true);
      db.prepare('UPDATE revisions SET base=? WHERE id=?').run('b'.repeat(64), other.id);
      expect(await read(row.id)).not.toHaveProperty('relatedChange');
      expect(await read(other.id)).not.toHaveProperty('relatedChange');
      expect((await create({ ...draft(), target: current.id })).status).toBe(409);
    });

    it('同车已采纳后仍可写新建议，只返回提醒，不带出另一稿的内容或改变审核权限', async () => {
      const row = draft();
      const first = { ...row, payload: { ...payload, title: '先前的申请', note: '内部材料不要带出' } };
      expect((await create(first)).ok).toBe(true);
      expect((await create(action(row.id, 1, 'submit'))).ok).toBe(true);
      expect((await send('owner', '/api/drafts', action(row.id, 2, 'start'))).ok).toBe(true);
      expect((await send('owner', '/api/drafts', action(row.id, 3, 'accept', {
        checked: ['price.note'], reason: '先前的审核意见',
      }))).ok).toBe(true);
      const second = { ...draft(), payload: { ...payload, fields: { 'groupAdvice.oneLiner': '合成选购提示' } } };
      const saved = await (await send(peer, '/api/drafts', second)).json();
      expect(saved.item.relatedChange).toBe(true);
      expect(JSON.stringify(saved)).not.toContain(row.id);
      expect(JSON.stringify(saved)).not.toMatch(/先前的申请|内部材料不要带出|先前的审核意见/);
      expect(saved.item.payload).toEqual(second.payload);
      const sent = await send(peer, '/api/drafts', action(second.id, 1, 'submit'));
      expect((await sent.json()).item.relatedChange).toBe(true);
      expect((await send(peer, '/api/drafts', action(second.id, 2, 'start'))).status).toBe(403);
      expect((await send(editor, '/api/drafts', action(second.id, 2, 'start'))).status).toBe(403);
      expect((await create({ ...draft(), target: catalog.find(c => c.id !== car.id)!.id })).ok).toBe(true);
      expect(db.prepare('SELECT count(*) n FROM revisions').get()?.n).toBe(7);
    });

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
      const exported = await send('owner', '/api/review-file', { id: row.id, rev: 9, base });
      expect(exported.status).toBe(200);
      expect(JSON.parse((await exported.json()).contents)).toMatchObject({
        schema: 'SafeCarTeamReviewV1', kind: 'report', target: current.id, fields: changed.fields,
      });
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
    it('编辑可提交前后排通用选项，采纳后站长可导出脱敏变更单且不改写原档', async () => {
      const sample = structuredClone(car);
      const target = 'example-general-pretensioner';
      sample.id = target;
      sample.hardware.seatbelts.front.type = sample.hardware.seatbelts.rear.type = '待核实';
      sample.safetyTags = [];
      const originalCar = structuredClone(sample);
      const fields = {
        'hardware.seatbelts.front.type': '预紧限力式（机构未细分）',
        'hardware.seatbelts.rear.type': '预紧限力式（机构未细分）',
      };
      catalog.push(sample);
      try {
        const request = await accept(target, fields);
        const saved = await (await send(editor, '/api/drafts?id=' + request.id)).json();
        expect(saved.item.payload.fields).toEqual(fields);
        expect(saved.item.status).toBe('accepted');
        const exported = await send('owner', path, request);
        expect(exported.status).toBe(200);
        expect(JSON.parse((await exported.json()).contents)).toMatchObject({
          schema: 'SafeCarTeamReviewV1', kind: 'edit_car', target, fields,
        });
        expect(original('edit_car', target)).toEqual(originalCar);
      } finally {
        const index = catalog.indexOf(sample);
        if (index >= 0) catalog.splice(index, 1);
      }
    });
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
    it('新车完整气帘标配未知时保留草稿并拒绝送审，旧单须退回补证才能采纳导出', async () => {
      const id = uid();
      const target = 'car-' + id.replaceAll('-', '');
      const fields = { brand: '合成', model: '新车', energyType: 'ev', bodyType: 'suv',
        'hardware.airbags.curtainType': 'full' };
      const proposal = { ...payload, fields };
      const row = action(id, 0, 'save', { kind: 'new_car', target, payload: proposal });
      expect((await create(row)).status).toBe(200);
      expect((await create(action(id, 1, 'submit'))).status).toBe(400);
      const saved = await (await send(editor, '/api/drafts?id=' + id)).json();
      expect(saved.item).toMatchObject({ status: 'draft', rev: 1 });
      expect(saved.item.payload.fields).toEqual(fields);

      // Simulate an uncorrected submission made before the new validation rule.
      db.prepare('INSERT INTO revisions ' +
        '(id,rev,base,target,kind,author,actor,action,status,payload,reason,operation,fingerprint,updated) ' +
        'VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,unixepoch())').run(
        id, 2, base, target, 'new_car', editor, editor, 'submit', 'submitted', JSON.stringify(proposal), '', uid(), 'legacy');
      const review = (rev: number, op: string, extra: object = {}) =>
        send('owner', '/api/drafts', action(id, rev, op, extra));
      expect((await review(2, 'start')).status).toBe(200);
      expect((await review(3, 'accept', { reason: '核对', checked: Object.keys(fields) })).status).toBe(400);
      expect((await review(3, 'return', { reason: '请核实气帘标配情况' })).status).toBe(200);
      const fixed = { ...fields, 'hardware.airbags.curtainStandard': true };
      expect((await create(action(id, 4, 'save', { payload: { ...payload, fields: fixed } }))).status).toBe(200);
      expect((await create(action(id, 5, 'submit'))).status).toBe(200);
      expect((await review(6, 'start')).status).toBe(200);
      expect((await review(7, 'accept', { reason: '已核实', checked: Object.keys(fixed) })).status).toBe(200);
      const exported = await send('owner', path, { id, rev: 8, base });
      expect(exported.status).toBe(200);
      expect(JSON.parse((await exported.json()).contents).fields).toEqual(fixed);
    });
    it('新车型导出使用与申请 UUID 无关的占位 target，不泄露原 UUID、去连字符 UUID 及派生代号', async () => {
      const reqId = uid();
      const stripped = reqId.replaceAll('-', '');
      const fields = { brand: '合成品牌', model: '合成新车', energyType: 'ev', bodyType: 'suv' };
      const body = { id: reqId, rev: 0, base, operation: uid(), action: 'save', kind: 'new_car',
        target: 'car-' + stripped, payload: { ...payload, fields } };
      expect((await create(body)).status).toBe(200);
      expect((await create(action(reqId, 1, 'submit'))).status).toBe(200);
      expect((await send('owner', '/api/drafts', action(reqId, 2, 'start'))).status).toBe(200);
      const acceptReq = action(reqId, 3, 'accept', { reason: '确认采纳新车提案', checked: Object.keys(fields) });
      expect((await send('owner', '/api/drafts', acceptReq)).status).toBe(200);
      const response = await send('owner', path, { id: reqId, rev: 4, base });
      expect(response.status).toBe(200);
      const { contents } = await response.json();
      expect(JSON.parse(contents)).toMatchObject({
        schema: 'SafeCarTeamReviewV1',
        catalogSha256: base,
        kind: 'new_car',
        target: 'new-car-proposal',
        fields,
      });
      expect(contents).not.toContain(reqId);
      expect(contents).not.toContain(stripped);
      expect(contents).not.toContain('SC-' + stripped.slice(0, 8).toUpperCase());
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
    it('安全配置与已核验车更正均开放脱敏变更单导出，退出公开目录的旧车仍禁止导出', async () => {
      const mixed = await accept(car.id, { ...payload.fields, 'hardware.airbags.note': '合成专项建议' });
      const protectedCar = await accept(catalog.find((c) => c.verificationStatus !== 'unverified')!.id);
      const retired = await accept('exeed-sterra-et-2024');
      for (const request of [mixed, protectedCar]) {
        const response = await send('owner', path, request);
        expect(response.status).toBe(200);
        const body = await response.json();
        expect(body.contents).not.toMatch(/非公开的审核意见|author/);
      }
      const retiredResp = await send('owner', path, retired);
      expect(retiredResp.status).toBe(409);
      expect(await retiredResp.json()).not.toHaveProperty('contents');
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
