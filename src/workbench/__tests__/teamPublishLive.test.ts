import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import { build } from 'vite';
import { catalog, teamBase, type Entry } from '../teamContract';
import { checkPublishedSite } from '../teamPublishLive';

vi.hoisted(() => {
  vi.stubGlobal('__TEAM_BASE__', 'a'.repeat(64));
});

const site = 'https://www.safecar.dpdns.org';
const entry = '<script type="module" crossorigin src="/assets/index-a_B-49xy.js"></script>';
const hint = '<link rel="modulepreload" crossorigin href="/assets/cars-data-X_z-354k.js">';
const html = '<!doctype html><html><head><script>void 0</script>' + entry + hint + '</head><body></body></html>';
const index = 'const d=["assets/cars-data-X_z-354k.js"];import{r as b}from"./vendor-xyz.js";' +
  'import{c as J,s as Vr}from"./cars-data-X_z-354k.js";';
const before = catalog.find(car => car.id === 'honda-inspire-2023')!;
const words = [...before.keywords, before.keywords.includes('东风本田英仕派') ? '回查演练' : '东风本田英仕派'];
const after = { ...before, keywords: words };
const item: Entry = {
  id: 'private-draft', rev: 5, base: teamBase, author: 'private-user', authorActive: 1, name: '合成投稿人',
  status: 'accepted', kind: 'edit_car', target: before.id, title: '内部题目', updated: 1,
  independentlyAccepted: true, reason: '内部决定',
  payload: { title: '内部题目', note: '内部说明', fields: { keywords: words } },
};

function bundle(cars: unknown[] = [after], double = false) {
  const json = JSON.stringify({ cars });
  const literal = double ? JSON.stringify(json) : "'" + json.replace(/['\\]/g, s => '\\' + s) + "'";
  return 'const e=JSON.parse(' + literal + '),t=new Set(["/images/evidence/x/a.webp"]);export{e as c,t as s};\n';
}

const fetchMock = vi.fn<typeof fetch>();
function response(body: BodyInit, type = 'application/javascript', extra: Record<string, string> = {}) {
  return new Response(body, { headers: { 'Content-Type': type + '; charset=utf-8', ...extra } });
}
function mockSite(home = html, main = index, chunk: string | Response = bundle()) {
  fetchMock.mockResolvedValueOnce(response(home, 'text/html'))
    .mockResolvedValueOnce(response(main, 'text/javascript'))
    .mockResolvedValueOnce(typeof chunk === 'string' ? response(chunk) : chunk);
}

describe('官网静态目录只读回查', () => {
  beforeEach(() => {
    fetchMock.mockReset();
    vi.stubGlobal('__TEAM_HOSTS__', []);
    vi.stubGlobal('fetch', fetchMock);
  });
  afterEach(() => {
    vi.useRealTimers();
    vi.unstubAllGlobals();
  });

  it('用真实主站构建验证入口和目录解析，未发布的合成变更仍等待更新', async () => {
    const result = await build({
      configLoader: 'runner', envFile: false, logLevel: 'silent', build: { write: false },
    });
    if (Array.isArray(result) || !('output' in result)) throw Error('需要单次生产构建');
    fetchMock.mockImplementation(async url => {
      const path = String(url).slice(site.length + 1) || 'index.html';
      const file = result.output.find(f => f.fileName === path);
      if (!file) throw Error('未找到构建文件');
      return file.type === 'asset' ? response(String(file.source), 'text/html') : response(file.code);
    });
    expect(await checkPublishedSite(item)).toEqual({ state: 'deploying' });
    expect(fetchMock).toHaveBeenCalledTimes(3);
  }, 30000);

  it('沿当前入口的静态导入逐次回查英仕派，GET 不带凭据、申请字段或可控域名', async () => {
    mockSite();
    expect(await checkPublishedSite(item)).toEqual({ state: 'live' });
    expect(fetchMock.mock.calls.map(([url]) => url)).toEqual([
      site + '/', site + '/assets/index-a_B-49xy.js', site + '/assets/cars-data-X_z-354k.js',
    ]);
    for (const [, init] of fetchMock.mock.calls) {
      expect(init).toEqual({
        method: 'GET', credentials: 'omit', redirect: 'manual', cache: 'no-store',
        headers: { 'Cache-Control': 'no-cache' }, signal: expect.any(AbortSignal),
      });
    }
  });

  it.each([false, true])('无预加载也能定位，正确还原引号和反斜杠（双引号 %s）', async double => {
    mockSite(html.replace(hint, ''), index, bundle([{ id: 'other', text: "甲'乙\"丙\\丁\n戊" }, after], double));
    expect(await checkPublishedSite(item)).toEqual({ state: 'live' });
  });

  it.each([
    ['仍为旧版', [before], { state: 'deploying' }],
    ['关键词相同，其他字段不同', [{ ...after, code: 'changed' }], { state: 'unconfirmed', issue: 'different' }],
    ['目标重复', [after, after], { state: 'unconfirmed', issue: 'target' }],
    ['其他车包含相同关键词', [{ ...after, id: 'another' }], { state: 'unconfirmed', issue: 'target' }],
  ] as const)('%s 时不能确认已发布', async (_, cars, expected) => {
    mockSite(html, index, bundle([...cars]));
    expect(await checkPublishedSite(item)).toEqual(expected);
  });

  it.each([
    html.replace(entry, ''), html.replace(entry, entry + entry), html.replace(entry, '<!--' + entry + '-->'),
    html.replace(entry, '<template>' + entry + '</template>'), '<!--' + html + '-->' + html,
    html.replace('</body>', entry + '</body>'), html.replace(entry, '<base href="https://elsewhere.invalid/">' + entry),
    html.replace('/assets/index-', '//elsewhere.invalid/assets/index-'), html.replace('index-a_B-49xy.js', 'index-x.js?draft=1'),
    html.replace(hint, hint + hint), html.replace(hint, hint.replace('/assets/', 'https://elsewhere.invalid/assets/')),
  ])('不跟随可疑或不唯一的首页引用 %#', async page => {
    mockSite(page);
    expect(await checkPublishedSite(item)).toEqual({ state: 'unconfirmed', issue: 'homepage' });
    expect(fetchMock).toHaveBeenCalledTimes(1);
  });

  it.each([
    index.replaceAll('X_z-354k', 'stale'), index.replace('./cars-data-', 'https://elsewhere.invalid/assets/cars-data-'),
    index.replace('./cars-data-', '../cars-data-'), index + index, '/*;' + index + '*/',
    index.replace('c as J', 's as J'), index.replace('assets/cars-data-X_z-354k', 'assets/cars-data-old'),
    index + 'import{c as K}from"https://elsewhere.invalid/assets/cars-data-X_z-354k.js";',
    'import("./cars-data-X_z-354k.js");', 'const d=["assets/cars-data-X_z-354k.js"];',
  ])('只认一致且唯一的静态导入 %#', async main => {
    mockSite(html, main);
    expect(await checkPublishedSite(item)).toEqual({ state: 'unconfirmed', issue: 'entry' });
    expect(fetchMock).toHaveBeenCalledTimes(2);
  });

  it.each([
    bundle().slice(0, -10), '/*' + bundle() + '*/', bundle() + bundle(),
    bundle().replace('),t=', ' + ""),t='), bundle().replace('e as c', 't as c'),
    bundle().replace('"cars":', '"cars":[],"cars":'), bundle().replace('{"cars"', '{bad,"cars"'),
    bundle() + 'throw Error("unexpected script");',
  ])('拒绝截断、含表达式或不明确的数据产物 %#', async source => {
    mockSite(html, index, source);
    expect(await checkPublishedSite(item)).toMatchObject({ state: 'unconfirmed' });
  });

  it.each([
    () => Response.redirect('https://elsewhere.invalid', 302),
    () => Object.defineProperty(response(html, 'text/html'), 'url', { value: 'https://elsewhere.invalid/' }),
    () => Object.defineProperty(response(html, 'text/html'), 'redirected', { value: true }),
    () => new Response(html, { status: 206, headers: { 'Content-Type': 'text/html' } }),
    () => response(html, 'text/html', { 'Content-Range': 'bytes 0-20/50' }),
    () => response(html, 'text/html', { 'Content-Length': '4' }),
    () => response(html, 'text/html', { 'Content-Length': '65537' }),
    () => response(' '.repeat(65536) + html, 'text/html'),
    () => response(html, 'application/javascript'),
  ])('拒绝跳转、部分响应、超限和错误类型 %#', async failure => {
    fetchMock.mockResolvedValueOnce(failure());
    expect(await checkPublishedSite(item)).toEqual({ state: 'unconfirmed', issue: 'response' });
    expect(fetchMock).toHaveBeenCalledTimes(1);
  });

  it('目录无长度头时也逐块限量，超限取消读取', async () => {
    const cancel = vi.fn();
    const huge = new ReadableStream({
      pull(controller) { controller.enqueue(new Uint8Array(600 * 1024)); },
      cancel,
    });
    mockSite(html, index, response(huge));
    expect(await checkPublishedSite(item)).toEqual({ state: 'unconfirmed', issue: 'response' });
    expect(cancel).toHaveBeenCalledOnce();
  });

  it('遇到资源跳转或损坏的流立即退出，不重试或回退到预加载', async () => {
    fetchMock.mockResolvedValueOnce(response(html, 'text/html'))
      .mockResolvedValueOnce(Response.redirect(site + '/assets/index-alternate.js', 301));
    expect(await checkPublishedSite(item)).toEqual({ state: 'unconfirmed', issue: 'response' });
    expect(fetchMock).toHaveBeenCalledTimes(2);
    mockSite(html, index, response(new ReadableStream({ start(controller) { controller.error(Error('broken')); } })));
    expect(await checkPublishedSite(item)).toEqual({ state: 'unconfirmed', issue: 'response' });
    expect(fetchMock).toHaveBeenCalledTimes(5);
  });

  it('拒绝损坏的 UTF-8 和伪装成目录的 HTML', async () => {
    const damaged = new TextEncoder().encode(bundle([{ id: 'xyz' }, after]));
    damaged[damaged.indexOf(120)] = 255;
    mockSite(html, index, response(damaged));
    expect(await checkPublishedSite(item)).toEqual({ state: 'unconfirmed', issue: 'response' });
    mockSite(html, index, response(bundle(), 'text/html'));
    expect(await checkPublishedSite(item)).toEqual({ state: 'unconfirmed', issue: 'response' });
  });

  it('网络失败返回未确认，整条回查共用一个超时并取消在途请求', async () => {
    vi.useFakeTimers();
    fetchMock.mockRejectedValueOnce(Error('offline'));
    expect(await checkPublishedSite(item)).toEqual({ state: 'unconfirmed', issue: 'response' });
    fetchMock.mockImplementationOnce(() => new Promise(resolve => {
      setTimeout(() => resolve(response(html, 'text/html')), 6000);
    })).mockImplementationOnce(() => new Promise(() => {}));
    const pending = checkPublishedSite(item);
    await vi.advanceTimersByTimeAsync(8000);
    expect(await pending).toEqual({ state: 'unconfirmed', issue: 'timeout' });
    expect(fetchMock).toHaveBeenCalledTimes(3);
    expect(fetchMock.mock.lastCall?.[1]?.signal?.aborted).toBe(true);
    expect(vi.getTimerCount()).toBe(0);
  });
});
