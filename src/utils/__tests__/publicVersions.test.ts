import { createHash } from 'node:crypto';
import { createElement } from 'react';
import { renderToStaticMarkup } from 'react-dom/server';
import { afterEach, describe, expect, it, vi } from 'vitest';
import VersionBrowser from '../../components/VersionBrowser';
import raw from '../../data/cars.json';
import type { CarCatalogData } from '../../types/car';
import { loadPublicVersions, type PublicVersions } from '../publicVersions';

const car = { ...(raw as CarCatalogData).cars[0], id: 'synthetic', brand: '合成', model: '甲' };
const mapping = {
  carId: car.id, seriesId: car.id, seriesName: '甲', market: 'CN' as const,
  generation: 1, power: 'BEV' as const, modelYear: 2026, trim: '基础', revision: 1,
  sourceIds: ['https://www.miit.gov.cn/synthetic'], versionId: 'v_' + '1'.repeat(24),
};
const other = { ...mapping, generation: 2, versionId: 'v_' + '2'.repeat(24) };
const catalog = { schema: 'SafeCarVersionCatalogV1', revision: 2, mappings: [mapping, other] };
const valid = JSON.stringify(catalog);
const manifest = (body: string) => ({
  sha256: createHash('sha256').update(body).digest('hex'), size: new TextEncoder().encode(body).length,
});
const load = (body = valid, signal = new AbortController().signal) =>
  loadPublicVersions([car], manifest(body), signal);
const props = { cars: [car], navigation: { page: 'list' as const, enter: () => true, back: () => true } };
const render = (snapshot?: PublicVersions) =>
  renderToStaticMarkup(createElement(VersionBrowser, { ...props, snapshot }));

afterEach(() => {
  vi.unstubAllGlobals();
  vi.useRealTimers();
});

describe('正式版本资源与本机预览', () => {
  it('按构建摘要取同源资源，正式结果不显示候选标识，切换按钮区分同款不同代', async () => {
    const fetch = vi.fn(async () => new Response(valid));
    vi.stubGlobal('fetch', fetch);
    const result = await load();
    expect(fetch).toHaveBeenCalledWith('/assets/versions-' + manifest(valid).sha256 + '.json',
      expect.objectContaining({ credentials: 'omit', redirect: 'error', mode: 'same-origin' }));
    expect(result.status).toBe('ready');
    const html = render(result);
    expect(html).toContain('2026款 · 第1代');
    expect(html).toContain('2026款 · 第2代');
    expect(html).not.toMatch(/未发布|候选|尚未登记|暂不可用/);
    const preview = renderToStaticMarkup(createElement(VersionBrowser, { ...props, mappings: [mapping] }));
    expect(preview).toContain('本机预览 · 未发布');
  });

  it('未登记、核对中和无法读取的提示互不混淆', () => {
    expect(render()).toContain('尚未登记独立版本');
    expect(render({ status: 'loading' })).not.toContain('<article');
    const html = render({ status: 'unavailable' });
    expect(html).toContain('仅显示原车档案');
    expect(html).toContain('侧气帘');
    expect(html).not.toMatch(/尚未登记|未发布|切换版本/);
  });

  it('同长替换、截断、超限、错误页面、错误状态和断网都不能沿用前一次成功结果', async () => {
    const fetch = vi.fn().mockResolvedValueOnce(new Response(valid));
    vi.stubGlobal('fetch', fetch);
    expect((await load()).status).toBe('ready');
    for (const body of [valid.replace('2026', '2027'), valid.slice(1), valid + ' ', '<html>', null]) {
      fetch.mockResolvedValueOnce(new Response(body));
      expect(await load()).toEqual({ status: 'unavailable' });
    }
    fetch.mockResolvedValueOnce(new Response(valid, { status: 404 })).mockRejectedValueOnce(new Error());
    expect(await load()).toEqual({ status: 'unavailable' });
    expect(await load()).toEqual({ status: 'unavailable' });
  });

  it('即使摘要一致，候选格式、空包、无效行、重复版本或第二行指向缺失车型也整包回退', async () => {
    for (const input of ['{', { ...catalog, schema: 'SafeCarVersionV1' }, { ...catalog, mappings: [] },
      ...[null, mapping, { ...other, generation: true }, { ...other, carId: 'absent' },
        { ...other, sourceIds: ['http://www.miit.gov.cn/detail'] },
        { ...other, sourceIds: ['https://example.com/detail'] },
        { ...other, sourceIds: [...mapping.sourceIds, 'https://www.miit.gov.cn/second'] }]
        .map(row => ({ ...catalog, mappings: [mapping, row] }))]) {
      const body = typeof input === 'string' ? input : JSON.stringify(input);
      vi.stubGlobal('fetch', async () => new Response(body));
      expect(await load(body)).toEqual({ status: 'unavailable' });
    }
  });

  it('清单超限和已关闭会话不发请求，超时或关闭中止挂起请求', async () => {
    vi.useFakeTimers();
    const fetch = vi.fn((_url: string, { signal }: RequestInit) =>
      new Promise((_resolve, reject) => signal!.addEventListener('abort', () => reject(new Error()))));
    vi.stubGlobal('fetch', fetch);
    const closed = new AbortController();
    closed.abort();
    await load(valid, closed.signal);
    await loadPublicVersions([car], { ...manifest(valid), size: 4194305 }, new AbortController().signal);
    expect(fetch).not.toHaveBeenCalled();
    const controller = new AbortController();
    const pending = load(valid, controller.signal);
    controller.abort();
    expect(await pending).toEqual({ status: 'unavailable' });
    const slow = load();
    await vi.advanceTimersByTimeAsync(5000);
    expect(await slow).toEqual({ status: 'unavailable' });
    expect(fetch).toHaveBeenCalledTimes(2);
    expect(vi.getTimerCount()).toBe(0);
  });
});
