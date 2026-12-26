import { act, StrictMode } from 'react';
import { afterEach, describe, expect, it, vi } from 'vitest';
import { build } from 'vite';
import { createBrowserLoader, VersionBrowserEntry, versionRetryUrl } from '../../components/VersionBrowserEntry';
import { publicCatalog } from '../../config/publicCatalog';
import { clickElement, installFakeDom } from '../../workbench/__tests__/domTestHarness';

const success = { PublicVersionBrowser: () => <p>已加载查询</p> };
const deferred = () => {
  let finish!: (value: typeof success) => void;
  const promise = new Promise<typeof success>(resolve => { finish = resolve; });
  return { promise, finish };
};

afterEach(() => vi.useRealTimers());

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

async function mount(request: Parameters<typeof createBrowserLoader>[0], modal = true) {
  const dom = installFakeDom();
  const { createRoot } = await import('react-dom/client');
  const caught = vi.fn();
  const root = createRoot(dom.container as unknown as HTMLElement, { onCaughtError: caught });
  const create = dom.document.createElement.bind(dom.document);
  const locks = new Set<string>();
  Object.assign(dom.document.body, { classList: {
    contains: (v: string) => locks.has(v), add: (v: string) => locks.add(v), remove: (v: string) => locks.delete(v),
  } });
  if (modal) dom.document.createElement = tag => Object.assign(create(tag), { showModal() {}, close() {} });
  const loader = createBrowserLoader(request);
  const back = vi.fn();
  const render = (page: 'closed' | 'list', session = 1) => act(async () => {
    root.render(<StrictMode>
      <input id="catalog-search" defaultValue="荣放" />
      <VersionBrowserEntry key={session} cars={[]} loader={loader} navigation={{ page, back, enter: () => true }} />
    </StrictMode>);
  });
  const button = (label: string) => dom.container.querySelectorAll('button').find(el => el.textContent === label)!;
  return { ...dom, caught, back, render, locks, button,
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
      await app.click('重新加载');
      expect(app.document.activeElement).toBe(app.button('返回车型列表'));
      expect(app.container.textContent).toContain('加载失败');
      await app.click('重新加载');
      expect(app.container.textContent).toBe('已加载查询');
      expect(app.locks.size).toBe(0);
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
      await act(async () => module.finish(success));
      expect(app.container.textContent).toBe('');
      expect(app.locks.has('overflow-hidden')).toBe(true);
      await app.render('list');
      expect(app.container.textContent).toBe('已加载查询');
      expect(request).toHaveBeenCalledOnce();
    } finally { await app.close(); }
  });

  it.each(['弹窗不可用', '查询渲染报错'])('%s 时提供返回入口，不清空目录或遗留滚动锁', async issue => {
    const broken = { PublicVersionBrowser: () => { throw Error('unsupported'); } };
    const app = await mount(async () => issue === '弹窗不可用' ? Promise.reject(Error('offline')) : broken,
      issue !== '弹窗不可用');
    try {
      await app.render('list');
      expect(app.container.textContent).toContain('暂时无法打开版本查询');
      expect(app.container.querySelector('#catalog-search')).not.toBeNull();
      expect(app.locks.size).toBe(0);
      await app.click('返回');
      expect(app.back).toHaveBeenCalledOnce();
      await app.render('closed');
      expect(app.container.textContent).toBe('');
    } finally { await app.close(); }
  });
});
