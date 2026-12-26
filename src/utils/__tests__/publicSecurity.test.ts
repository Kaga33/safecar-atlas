import { createHash } from 'node:crypto';
import { readFileSync } from 'node:fs';
import { runInNewContext } from 'node:vm';
import { describe, expect, it, vi } from 'vitest';
import { startupPolicy } from '../../config/publicCatalog';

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
      [edge.headers, '*'], [JSON.parse(read('vercel.json')).headers, '(.*)'], [pages, '*'],
    ];
    for (const [config, all] of rules) {
      const headers = (source: string) => Object.fromEntries(
        config.filter(r => r.source === source).flatMap(r => r.headers.map(h => [h.key, h.value])));
      expect(headers('/' + all)).toMatchObject(security);
      expect(headers('/assets/' + all)['Cache-Control']).toContain('immutable');
      for (const path of ['/images/' + all, '/index.html'])
        expect(headers(path)['Cache-Control']).toBe('public, max-age=0, must-revalidate');
      for (const { key } of config.filter(r => r.source !== '/' + all).flatMap(r => r.headers))
        expect(key).toBe('Cache-Control');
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
    const retry = { hidden: true };
    const input = { value: '', parentElement: { hidden: true }, addEventListener: vi.fn() };
    const panel = {
      isConnected: true, dataset: { css: '/assets/index-test.css' },
      querySelector: (q: string) => q === 'input' ? input : q === 'a' ? retry : status,
    };
    const listeners: Record<string, () => void> = {};
    const link = { addEventListener: (name: string, cb: () => void) => { listeners[name] = cb; } };
    let timer: (() => void) | undefined;
    runInNewContext(boot, {
      document: { getElementById: () => panel, createElement: () => link, head: { append() {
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
});
