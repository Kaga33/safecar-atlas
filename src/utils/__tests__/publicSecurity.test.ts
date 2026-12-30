import { createHash } from 'node:crypto';
import { mkdtempSync, readFileSync, rmSync, writeFileSync } from 'node:fs';
import { tmpdir } from 'node:os';
import { join } from 'node:path';
import { runInNewContext } from 'node:vm';
import { describe, expect, it, vi } from 'vitest';
import { preview } from 'vite';
import { publicCatalog, startupPolicy } from '../../config/publicCatalog';

const read = (path: string) => readFileSync(path, 'utf8').replace(/\r\n/g, '\n');
const source = read('index.html');
const boot = /<script>([\s\S]+?)<\/script>/.exec(source)![1];
const styles = /<style>([\s\S]+?)<\/style>/.exec(source)![1];
const digest = (text: string) => "'sha256-" + createHash('sha256').update(text).digest('base64') + "'";
const security = {
  'X-Content-Type-Options': 'nosniff',
  'Referrer-Policy': 'strict-origin-when-cross-origin',
  'X-Frame-Options': 'DENY',
  'Content-Security-Policy': "frame-ancestors 'none'; object-src 'none'; base-uri 'none'; form-action 'none'",
};

describe('静态主站响应头和首屏', () => {
  it('所有托管配置覆盖根路径和直达入口，保留资源各自的缓存策略', () => {
    type Rule = { source: string; headers: { key: string; value: string }[] };
    const edge = JSON.parse(read('edgeone.json'));
    const vercel = JSON.parse(read('vercel.json'));
    for (const config of [edge, vercel]) expect(config.rewrites ?? []).toEqual([]);
    expect(edge.installCommand).toBe('npm ci');
    expect(edge.buildCommand).toContain('ATLAS_REQUIRE_DATES=1');
    const pages = read('public/_headers').trim().split('\n\n').map(block => {
      const [source, ...rows] = block.split('\n');
      return { source, headers: rows.map(row => {
        const [key, value] = row.trim().split(': ');
        return { key, value };
      }) };
    });
    const rules: [Rule[], string][] = [
      [edge.headers, '*'], [vercel.headers, '(.*)'], [pages, '*'],
    ];
    for (const [config, all] of rules) {
      const headers = (source: string) => Object.fromEntries(
        config.filter(r => r.source === source).flatMap(r => r.headers.map(h => [h.key, h.value])));
      expect(headers('/' + all)).toMatchObject(security);
      if (config !== edge.headers) expect(headers('/assets/' + all)['Cache-Control']).toContain('immutable');
      expect(headers('/404.html')['Cache-Control']).toBe('no-store');
      for (const path of ['/images/' + all, '/', '/index.html'])
        expect(headers(path)['Cache-Control']).toBe('public, max-age=0, must-revalidate');
      const manifest = '/site.webmanifest';
      expect(config.filter(r => r.source === manifest).flatMap(r => r.headers)).toEqual([
        { key: 'Content-Type', value: 'application/manifest+json' },
      ]);
      for (const rule of config) {
        if (rule.source === '/' + all || rule.source === manifest) continue;
        for (const { key } of rule.headers) expect(key).toBe('Cache-Control');
      }
    }
  });

  it('EdgeOne 的脚本和样式复用前须验证，避免带摘要的 404 被长期缓存', () => {
    const { headers } = JSON.parse(read('edgeone.json'));
    const rules = headers.filter(({ source }: { source: string }) => source.startsWith('/assets/'));
    expect(rules).toEqual([{
      source: '/assets/*',
      headers: [{ key: 'Cache-Control', value: 'public, max-age=0, must-revalidate' }],
    }]);
  });

  it('入口由 Vite 打包，避免 EdgeOne 按带 src 的独立模块入口回退到首页', () => {
    const modules = [...source.matchAll(/<script\b([^>]*\btype=["']module["'][^>]*)>([\s\S]*?)<\/script>/gi)];
    expect(modules).toHaveLength(1);
    expect(modules[0][1]).not.toMatch(/\bsrc\s*=/i);
    expect(modules[0][2].trim()).toMatch(/^import\s+["']\/src\/main\.tsx["'];?$/);
  });

  it('缺失文件使用独立错误页，无外部资源依赖，保留回首页入口', () => {
    const page = read('public/404.html');
    expect(page).toContain('404');
    expect(page).toContain('content="noindex"');
    // WebKit may otherwise skip links when tabbing from the error page.
    expect(page).toContain('<a href="/" tabindex="0">');
    expect(page).not.toMatch(/<(?:script|link|img|iframe)\b|url\s*\(|@import|https?:\/\//i);
  });

  it.each([
    { workbench: false, flag: undefined }, { workbench: false, flag: 'true' },
    { workbench: true, flag: undefined }, { workbench: true, flag: 'true' },
  ])('按实际构建识别预览路由，缺失资源返回 404（工作台 $workbench，预览开关 $flag）', async ({ workbench, flag }) => {
    const outDir = mkdtempSync(join(tmpdir(), 'atlas-preview-'));
    const missing = read('public/404.html');
    const entry = workbench ? '<meta name="atlas-local-workbench" content="enabled">catalog' : 'catalog';
    try {
      vi.stubEnv('VITE_WORKBENCH_ENABLED', flag);
      writeFileSync(join(outDir, 'index.html'), entry);
      writeFileSync(join(outDir, '404.html'), missing);
      writeFileSync(join(outDir, 'app.js'), 'app()');
      const server = await preview({
        configFile: false, envFile: false, plugins: [publicCatalog()], build: { outDir },
        preview: { host: '127.0.0.1', port: 0, open: false },
      });
      try {
        const url = server.resolvedUrls!.local[0];
        const routes = ['workbench', 'workbench/', 'workbench/submissions?x=1'];
        for (const path of ['', 'index.html', '?car=test', '?compare=one,two', 'app.js', ...(workbench ? routes : [])]) {
          const response = await fetch(url + path);
          expect(response.status, path).toBe(200);
          expect(await response.text()).toBe(path === 'app.js' ? 'app()' : entry);
        }
        for (const path of ['assets/missing.js?retry=1', 'unknown', 'missing.css', 'workbench/missing.js',
          'workbench-other', ...(workbench ? [] : routes)]) {
          const response = await fetch(url + path);
          expect(response.status, path).toBe(404);
          expect(response.headers.get('cache-control')).toBe('no-store');
          expect(await response.text()).toBe(missing);
        }
        const head = await fetch(url + 'assets/missing.js', { method: 'HEAD' });
        expect(head.status).toBe(404);
        expect(await head.text()).toBe('');
      } finally { await server.close(); }
    } finally {
      vi.unstubAllEnvs();
      rmSync(outDir, { recursive: true, force: true });
    }
  });

  it('仅为首屏原文与本次预加载脚本生成哈希，兼容 Windows 换行和无封面目录', () => {
    const preload = "document.createElement('link')";
    const policy = startupPolicy(source, preload);
    expect(policy).toContain("script-src 'self' " + digest(boot) + ' ' + digest(preload));
    expect(policy).toContain("style-src 'self' " + digest(styles));
    expect(policy).not.toMatch(/unsafe-|frame-ancestors/);
    expect(startupPolicy(source.replace(/\n/g, '\r\n'), preload)).toBe(policy);
    expect(startupPolicy(source)).not.toContain(digest(preload));
    expect(startupPolicy(source, preload + ' ')).not.toContain(digest(preload));
    expect(() => startupPolicy(source + '<script>extra()</script>')).toThrow('首屏');
    expect(() => startupPolicy(source.replace(styles, ''))).toThrow('首屏');
  });

  it.each(['error', 'empty', 'slow', 'loaded'])('样式请求 %s 时保留搜索词并正确显示重试', result => {
    const status = { textContent: '' };
    const retry = { hidden: true, addEventListener: vi.fn() };
    const input = { value: '', parentElement: { hidden: true }, addEventListener: vi.fn() };
    const panel = {
      isConnected: true, dataset: { css: '/assets/index-test.css' },
      querySelector: (q: string) => q === 'input' ? input : q === 'a' ? retry : status,
    };
    const listeners: Record<string, () => void> = {};
    const link = { addEventListener: (name: string, cb: () => void) => { listeners[name] = cb; } };
    let timer: (() => void) | undefined;
    runInNewContext(boot, {
      document: { getElementById: () => panel, querySelectorAll: () => [], createElement: () => link, head: { append() {
        expect(listeners.error).toBeTypeOf('function');
      } } },
      location: { pathname: '/', search: '' },
      getComputedStyle: () => ({ getPropertyValue: () => result === 'empty' ? '' : '#fff' }),
      setTimeout: (cb: () => void, delay: number) => { expect(delay).toBe(10000); timer = cb; },
      clearTimeout: () => { timer = undefined; },
    });
    expect(input.parentElement.hidden).toBe(false);
    input.value = '荣放';
    if (result !== 'slow') listeners[result === 'error' ? 'error' : 'load']();
    expect(retry.hidden).toBe(result === 'slow' || result === 'loaded');
    if (result === 'loaded') panel.isConnected = false;
    timer?.();
    expect(input.value).toBe('荣放');
    expect(retry.hidden).toBe(result === 'loaded');
    expect(status.textContent).toContain(result === 'loaded' ? '正在加载' : result === 'slow' ? '时间较长' : '样式加载失败');
  });

  it.each(['dependency', 'entry', 'both', 'all', 'recovered'])('脚本故障 %s 只在手动重试时刷新站内资源', async result => {
    const status = { textContent: '' };
    const retry = { hidden: true, addEventListener: vi.fn() };
    const input = { value: '荣放', parentElement: { hidden: true }, addEventListener: vi.fn() };
    const panel = {
      isConnected: true, dataset: {},
      querySelector: (q: string) => q === 'input' ? input : q === 'a' ? retry : status,
    };
    const asset = (path: string, rel = 'modulepreload') => ({
      rel, getAttribute: (attr: string) => attr === (rel ? 'href' : 'src') ? path : null, addEventListener: vi.fn(),
    });
    const entry = asset('/assets/index-App.js', '');
    const data = asset('/assets/cars-data-Cars.js');
    const vendor = asset('/assets/vendor-React.js');
    const other = [asset('https://example.org/code.js'), asset('/assets/other.js'), asset('/assets/index-x.js?test')];
    const fetch = vi.fn(async () => new Response('not executable'));
    const reload = vi.fn();
    runInNewContext(boot, {
      document: { getElementById: () => panel, querySelectorAll: () => [entry, data, vendor, ...other] },
      location: { pathname: '/', search: '', reload }, fetch, AbortController, setTimeout, clearTimeout,
    });
    for (const file of other) expect(file.addEventListener).not.toHaveBeenCalled();
    if (result !== 'entry') data.addEventListener.mock.calls[0][1]();
    if (result === 'all') vendor.addEventListener.mock.calls[0][1]();
    if (result !== 'dependency') entry.addEventListener.mock.calls[0][1]();
    expect(status.textContent).toContain('页面加载失败');
    expect(retry.hidden).toBe(false);
    expect(fetch).not.toHaveBeenCalled();
    const click = retry.addEventListener.mock.calls[0][1];
    const event = { preventDefault: vi.fn() };
    await click({ ...event, ctrlKey: true });
    expect(event.preventDefault).not.toHaveBeenCalled();
    const first = click(event);
    if (result === 'recovered') panel.isConnected = false;
    await Promise.all([first, click(event)]);
    expect(fetch).toHaveBeenCalledTimes(result === 'dependency' ? 1 : 3);
    const options = { mode: 'same-origin', cache: 'reload', redirect: 'error' };
    if (result !== 'dependency') {
      expect(fetch).toHaveBeenCalledWith('/assets/index-App.js', expect.objectContaining({ ...options, method: 'GET' }));
      expect(fetch).toHaveBeenCalledWith('/assets/vendor-React.js',
        expect.objectContaining({ ...options, method: result === 'all' ? 'GET' : 'HEAD' }));
    }
    expect(fetch).toHaveBeenCalledWith('/assets/cars-data-Cars.js',
      expect.objectContaining({ ...options, method: result === 'entry' ? 'HEAD' : 'GET' }));
    expect(input.value).toBe('荣放');
    expect(reload).toHaveBeenCalledTimes(result === 'recovered' ? 0 : 1);
  });
});
