import { act, StrictMode } from 'react';
import { afterEach, describe, expect, it, vi } from 'vitest';
import { build } from 'vite';
import { createBrowserLoader, VersionBrowserEntry, versionRetryUrl } from '../../components/VersionBrowserEntry';
import { publicCatalog } from '../../config/publicCatalog';
import raw from '../../data/cars.json';
import type { CarCatalogData, CarModel } from '../../types/car';
import { isActiveCar } from '../catalogVisibility';
import { clickElement, installFakeDom, setInputValue } from '../../workbench/__tests__/domTestHarness';

const success = { PublicVersionBrowser: () => <p>已加载查询</p> };
const deferred = () => {
  let finish!: (value: typeof success) => void;
  const promise = new Promise<typeof success>(resolve => { finish = resolve; });
  return { promise, finish };
};

afterEach(() => { vi.useRealTimers(); vi.unstubAllGlobals(); });

describe('按版本查找的独立脚本', () => {
  it.each(['false', 'true'])('工作台开关为 %s 时记录本次构建的版本脚本，首屏不提前请求', async flag => {
    const output = await build({
      configFile: false, envFile: false, plugins: [publicCatalog()], logLevel: 'silent',
      define: { 'import.meta.env.VITE_WORKBENCH_ENABLED': JSON.stringify(flag) },
      esbuild: { jsx: 'automatic' }, build: { write: false, minify: false },
    });
    if (Array.isArray(output) || !('output' in output)) throw Error('需要单次生产构建');
    const html = output.output.find(file => file.fileName === 'index.html');
    const chunk = output.output.find(file => file.type === 'chunk' && file.isDynamicEntry &&
      file.moduleIds.some(id => id.endsWith('/src/components/VersionBrowser.tsx')));
    if (html?.type !== 'asset' || !chunk) throw Error('缺少主站入口或版本查询分块');
    const markup = String(html.source);
    const path = /<meta name="atlas-version-browser" content="([^"]+)"/.exec(markup)?.[1];
    expect(path).toBe('/' + chunk.fileName);
    expect(markup.split(chunk.fileName)).toHaveLength(2);
    if (chunk.type === 'chunk' && flag === 'false') expect(chunk.exports).toContain('PublicVersionBrowser');
    expect(versionRetryUrl(path, 1)).toBe(path + '?retry=1');
  }, 15000);

  it('重试只接受站内版本查询脚本，排除外部地址、原有参数和其他入口', () => {
    for (const path of [undefined, '//example.org/assets/VersionBrowser-ok.js', '/assets/index-ok.js',
      '/assets/VersionBrowser-../file.js', '/assets/VersionBrowser-ok.js?x=1', '/assets/VersionBrowser-ok.js#x',
      '/assets/VersionBrowser-test.js\n', '/src/components/VersionBrowser.tsx'])
      expect(() => versionRetryUrl(path, 1)).toThrow('路径');
  });

  it('合并在途请求，超时后只允许手动重试，迟到的旧模块不能替换成功结果', async () => {
    vi.useFakeTimers();
    const old = deferred();
    const request = vi.fn(async (attempt: number) => attempt === 0 ? old.promise : success);
    const loader = createBrowserLoader(request);
    const first = loader.load();
    expect(loader.load()).toBe(first);
    const timeout = expect(first).rejects.toThrow('超时');
    await vi.advanceTimersByTimeAsync(10000);
    await timeout;
    expect(request).toHaveBeenCalledOnce();
    await expect(loader.load()).resolves.toBe(success.PublicVersionBrowser);
    old.finish({ PublicVersionBrowser: () => <p>过期查询</p> });
    await old.promise;
    expect(loader.ready).toBe(success.PublicVersionBrowser);
    await expect(loader.load()).resolves.toBe(success.PublicVersionBrowser);
    expect(request.mock.calls).toEqual([[0], [1]]);
    expect(vi.getTimerCount()).toBe(0);
  });
});

async function mount(request: Parameters<typeof createBrowserLoader>[0], modal = true, cars: CarModel[] = []) {
  const dom = installFakeDom();
  vi.stubGlobal('requestAnimationFrame', (run: FrameRequestCallback) => { run(0); return 1; });
  vi.stubGlobal('cancelAnimationFrame', vi.fn());
  const { createRoot } = await import('react-dom/client');
  const caught = vi.fn();
  const root = createRoot(dom.container as unknown as HTMLElement, { onCaughtError: caught });
  const create = dom.document.createElement.bind(dom.document);
  const locks = new Set<string>();
  const rootLocks = new Set<string>();
  for (const [element, classes] of [[dom.document.documentElement, rootLocks], [dom.document.body, locks]] as const) {
    Object.assign(element, { classList: {
      contains: (v: string) => classes.has(v), add: (v: string) => classes.add(v), remove: (v: string) => classes.delete(v),
    } });
  }
  if (modal) dom.document.createElement = tag => {
    const node = create(tag);
    if (tag === 'dialog') {
      Object.defineProperty(node, 'open', { get: () => node.getAttribute('open') !== null });
      Object.assign(node, {
        showModal() { node.setAttribute('open', ''); },
        close() { node.removeAttribute('open'); },
      });
    }
    return node;
  };
  const loader = createBrowserLoader(request);
  const back = vi.fn();
  const render = (page: 'closed' | 'list', session = 1, initialQuery = '') => act(async () => {
    root.render(<StrictMode>
      <input id="catalog-search" defaultValue="荣放" />
      <VersionBrowserEntry key={session} cars={cars} loader={loader} initialQuery={initialQuery}
        onDetail={() => {}} navigation={{ page, back, enter: () => true }} />
    </StrictMode>);
  });
  const button = (label: string) => dom.container.querySelectorAll('button').find(el => el.textContent === label)!;
  return { ...dom, caught, back, render, locks, rootLocks, button,
    click: (label: string) => act(async () => clickElement(button(label))),
    close: async () => { await act(async () => root.unmount()); dom.cleanup(); },
  };
}

describe('按版本查找的加载、关闭和恢复', () => {
  it('首次断网、再次返回空模块后仍能重试，不丢焦点，不重建主目录，不额外后退', async () => {
    const request = vi.fn().mockRejectedValueOnce(Error('offline')).mockResolvedValueOnce({}).mockResolvedValue(success);
    const app = await mount(request);
    try {
      await app.render('list');
      const search = app.container.querySelector('#catalog-search');
      expect(app.container.textContent).toContain('加载失败');
      expect(app.container.textContent).not.toContain('尚未登记');
      expect(app.locks.has('overflow-hidden')).toBe(true);
      expect(app.rootLocks.has('overflow-hidden')).toBe(true);
      await app.click('重新加载');
      expect(app.document.activeElement).toBe(app.button('返回车型列表'));
      expect(app.container.textContent).toContain('加载失败');
      await app.click('重新加载');
      expect(app.container.textContent).toBe('已加载查询');
      expect(app.locks.size).toBe(0);
      expect(app.rootLocks.size).toBe(0);
      expect(app.container.querySelector('#catalog-search')).toBe(search);
      expect(app.back).not.toHaveBeenCalled();
      expect(app.caught).not.toHaveBeenCalled();
      expect(request.mock.calls).toEqual([[0], [1], [2]]);
    } finally { await app.close(); }
  });

  it('加载中返回后不再渲染迟到的结果，前进复用模块，保留外层滚动锁', async () => {
    const module = deferred();
    const request = vi.fn(() => module.promise);
    const app = await mount(request);
    try {
      app.locks.add('overflow-hidden');
      await app.render('list');
      expect(app.container.textContent).toContain('正在加载');
      await app.click('返回车型列表');
      expect(app.back).toHaveBeenCalledOnce();
      await app.render('closed');
      expect(app.rootLocks.size).toBe(0);
      await act(async () => module.finish(success));
      expect(app.container.textContent).toBe('');
      expect(app.locks.has('overflow-hidden')).toBe(true);
      await app.render('list');
      expect(app.container.textContent).toBe('已加载查询');
      expect(request).toHaveBeenCalledOnce();
    } finally { await app.close(); }
  });

  it('已有根滚动锁时仅清理版本弹窗自己添加的滚动锁', async () => {
    const app = await mount(async () => { throw Error('offline'); });
    try {
      app.rootLocks.add('overflow-hidden');
      await app.render('list');
      expect(app.locks.has('overflow-hidden')).toBe(true);
      await app.render('closed');
      expect(app.locks.size).toBe(0);
      expect(app.rootLocks.has('overflow-hidden')).toBe(true);
    } finally { await app.close(); }
  });

  it('打开时固定首页关键词，重试和前进保留两页各自输入，新会话重新获取', async () => {
    const browser = await import('../../components/VersionBrowser');
    const app = await mount(vi.fn().mockRejectedValueOnce(Error('offline')).mockResolvedValue(browser));
    try {
      await app.render('list', 1, '轩逸 中保研');
      expect(app.container.textContent).toContain('查送测记录');
      await app.render('list', 1, '重试前的新词');
      await app.click('重新加载');
      const reports = () => app.container.querySelector('[aria-label="搜索车型或送测配置"]')!;
      const series = () => app.container.querySelector('[aria-label="搜索车系或配置"]')!;
      expect(reports().value).toBe('轩逸');
      await act(async () => setInputValue(reports(), '2022款'));
      await app.click('车系与版本');
      expect(series().value).toBe('轩逸 中保研');
      await act(async () => setInputValue(series(), '思域'));
      await app.click('送测配置');
      expect(reports().value).toBe('2022款');
      await app.render('closed');
      await app.render('list', 1, '首页新词');
      expect(reports().value).toBe('2022款');
      await app.click('车系与版本');
      expect(series().value).toBe('思域');
      await app.click('改查送测配置');
      expect(reports().value).toBe('思域');
      await act(async () => setInputValue(reports(), '荣放 中保研'));
      await app.click('改查车系与版本');
      expect(series().value).toBe('荣放 中保研');
      expect(app.document.activeElement).toBe(app.button('车系与版本'));
      await app.click('改查送测配置');
      expect(reports().value).toBe('荣放 中保研');
      await app.render('list', 2, '卡罗拉 L');
      expect(reports().value).toBe('卡罗拉 L');
      expect(app.button('送测配置').getAttribute('aria-pressed')).toBe('true');
      expect(app.caught).not.toHaveBeenCalled();
    } finally { await app.close(); }
  });

  it('在卡片说明打开时后退，关闭内层弹窗，前进恢复列表时不再拦截操作', async () => {
    const browser = await import('../../components/VersionBrowser');
    const car = (raw as CarCatalogData).cars.find(c => c.id === 'nissan-sylphy-2024')!;
    const app = await mount(async () => browser, true, [car]);
    try {
      await app.render('list', 1, '轩逸');
      await app.click('车系与版本');
      const title = car.model + ' · 配置与座位说明';
      const note = app.container.querySelector('dialog[aria-label="' + title + '"]')!;
      const trigger = app.container.querySelector('button[title="' + title + '"]')!;
      await act(async () => clickElement(trigger));
      expect(note.getAttribute('open')).toBe('');
      await app.render('closed');
      expect(note.getAttribute('open')).toBeNull();
      expect(app.rootLocks.size).toBe(0);
      expect(app.locks.size).toBe(0);
      await app.render('list');
      expect(note.getAttribute('open')).toBeNull();
      await act(async () => clickElement(trigger));
      expect(note.getAttribute('open')).toBe('');
    } finally { await app.close(); }
  });

  it('进入车系页才加载原车卡，仅当前页第一张原车图主动加载', async () => {
    const browser = await import('../../components/VersionBrowser');
    const cars = (raw as CarCatalogData).cars.filter(isActiveCar).slice(0, 2);
    const app = await mount(async () => browser, true, cars);
    const loading = () => app.container.querySelectorAll('img').map(image => image.getAttribute('loading'));
    try {
      await app.render('list');
      expect(loading()).toEqual([]);
      await app.click('车系与版本');
      expect(loading()).toEqual(['eager', 'lazy']);
      await app.click('送测配置');
      expect(loading()).toEqual(['lazy', 'lazy']);
      await app.click('车系与版本');
      await app.render('closed');
      expect(loading()).toEqual(['lazy', 'lazy']);
      expect(app.caught).not.toHaveBeenCalled();
    } finally { await app.close(); }
  });

  it('直接离开列表后前进恢复滚动位置，新查询从顶部开始', async () => {
    const browser = await import('../../components/VersionBrowser');
    const app = await mount(async () => browser);
    try {
      await app.render('list');
      const list = () => app.container.querySelector('[aria-label="版本查询内容"]')!;
      const first = Object.assign(list(), { scrollTop: 620, clientHeight: 480 });
      await app.render('closed');
      expect(app.rootLocks.size).toBe(0);
      first.scrollTop = 0;
      await app.render('list');
      expect(list()).toBe(first);
      expect(first.scrollTop).toBe(620);
      expect(app.rootLocks.has('overflow-hidden')).toBe(true);
      await app.render('list', 2);
      expect(list()).not.toBe(first);
      expect(list()).toHaveProperty('scrollTop', 0);
    } finally { await app.close(); }
  });

  it.each(['弹窗不可用', '查询渲染报错'])('%s 时提供返回入口，不清空目录或遗留滚动锁', async issue => {
    const broken = { PublicVersionBrowser: () => { throw Error('unsupported'); } };
    const app = await mount(async () => issue === '弹窗不可用' ? Promise.reject(Error('offline')) : broken,
      issue !== '弹窗不可用');
    try {
      await app.render('list');
      expect(app.container.textContent).toContain('暂时无法打开查询');
      expect(app.container.querySelector('#catalog-search')).not.toBeNull();
      expect(app.locks.size).toBe(0);
      expect(app.rootLocks.size).toBe(0);
      await app.click('返回');
      expect(app.back).toHaveBeenCalledOnce();
      await app.render('closed');
      expect(app.container.textContent).toBe('');
    } finally { await app.close(); }
  });
});
