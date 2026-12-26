import { afterEach, describe, expect, it, vi } from 'vitest';
import { buildRelativeUrl, buildShareUrl, parseUrlState, pruneCatalogUrl, writeUrlState } from '../urlState';

const originalWindow = globalThis.window;

function mockWindowUrl(href: string) {
  const url = new URL(href);
  Object.defineProperty(globalThis, 'window', {
    configurable: true,
    writable: true,
    value: {
      location: {
        href: url.href,
        origin: url.origin,
        pathname: url.pathname,
        search: url.search,
        hash: url.hash,
      },
    },
  });
}

afterEach(() => {
  if (originalWindow === undefined) {
    // @ts-expect-error restore undefined window in node test environment
    delete globalThis.window;
  } else {
    Object.defineProperty(globalThis, 'window', {
      configurable: true,
      writable: true,
      value: originalWindow,
    });
  }
});

describe('urlState parsing and URL builders', () => {
  const validIds = new Set(['car-a', 'car-b', 'car-c', 'car-d']);

  it('只有真正改变地址的历史写入才算成功，忽略或拒绝时允许页内关闭', () => {
    mockWindowUrl('https://example.test/?from=wx#top');
    const pushState = vi.fn().mockImplementationOnce(() => { throw Error('restricted'); })
      .mockImplementationOnce(() => {}).mockImplementationOnce(() => { window.location.search = '?from=wx&car=car-b'; });
    const replaceState = vi.fn(() => { throw Error('restricted'); });
    Object.assign(window, { history: { pushState, replaceState } });
    const detail = { carId: 'car-b', compareIds: [], compareOpen: false };
    expect(writeUrlState(detail, 'push')).toBe(false);
    expect(writeUrlState(detail, 'push')).toBe(false);
    expect(writeUrlState(detail, 'push')).toBe(true);
    expect(writeUrlState(detail, 'push')).toBe(false);
    expect(pushState).toHaveBeenCalledTimes(3);
    expect(pushState).toHaveBeenLastCalledWith({ safecarOverlay: true }, '', '/?from=wx&car=car-b#top');
    expect(writeUrlState({ ...detail, carId: null }, 'replace')).toBe(false);
  });

  it('旧链接只去除失效车型，保留历史标记、其余对比项和其他参数', () => {
    mockWindowUrl('https://example.test/?from=wx&car=gone&compare=car-b,gone,car-a#top');
    const state = { atlasVersions: { session: 1, page: 'compare' } };
    const replaceState = vi.fn();
    Object.assign(window, { history: { state, replaceState } });
    pruneCatalogUrl(validIds);
    expect(replaceState).toHaveBeenCalledExactlyOnceWith(
      state, '', 'https://example.test/?from=wx&compare=car-b%2Ccar-a#top');
  });

  it('有效链接不改写，内置浏览器禁止替换时也不会显示退市记录', () => {
    mockWindowUrl('https://example.test/?car=car-a');
    const replaceState = vi.fn(() => { throw Error('blocked'); });
    Object.assign(window, { history: { replaceState } });
    pruneCatalogUrl(validIds);
    expect(replaceState).not.toHaveBeenCalled();
    window.location.href = 'https://example.test/?car=gone&compare=gone';
    window.location.search = '?car=gone&compare=gone';
    pruneCatalogUrl(validIds);
    expect(replaceState).toHaveBeenCalledExactlyOnceWith(undefined, '', 'https://example.test/');
    expect(parseUrlState(validIds)).toEqual({ carId: null, compareIds: [], compareOpen: false });
  });

  it('parses valid ?car= detail link and ignores unknown IDs', () => {
    mockWindowUrl('https://www.safecar.dpdns.org/?car=car-a');
    expect(parseUrlState(validIds)).toEqual({
      carId: 'car-a',
      compareIds: [],
      compareOpen: false,
    });

    mockWindowUrl('https://www.safecar.dpdns.org/?car=not-exist');
    expect(parseUrlState(validIds)).toEqual({
      carId: null,
      compareIds: [],
      compareOpen: false,
    });
  });

  it('parses ?compare= deduplicated up to 3 valid cars and opens modal when >= 2', () => {
    mockWindowUrl('https://www.safecar.dpdns.org/?compare=car-a,car-a,bad,car-b,car-c,car-d');
    expect(parseUrlState(validIds)).toEqual({
      carId: null,
      compareIds: ['car-a', 'car-b', 'car-c'],
      compareOpen: true,
    });

    mockWindowUrl('https://www.safecar.dpdns.org/?compare=car-a');
    expect(parseUrlState(validIds)).toEqual({
      carId: null,
      compareIds: ['car-a'],
      compareOpen: false,
    });
  });

  it('builds relative and share URLs for detail and compare modes', () => {
    mockWindowUrl('https://www.safecar.dpdns.org/?foo=1');
    expect(
      buildRelativeUrl({ carId: 'car-b', compareIds: ['car-a', 'car-c'], compareOpen: false }),
    ).toBe('/?foo=1&car=car-b');
    expect(
      buildRelativeUrl({ carId: null, compareIds: ['car-a', 'car-c'], compareOpen: true }),
    ).toBe('/?foo=1&compare=car-a%2Ccar-c');

    expect(buildShareUrl({ carId: 'car-a' })).toBe('https://www.safecar.dpdns.org/?car=car-a');
    expect(buildShareUrl({ compareIds: ['car-a', 'car-b'] })).toBe(
      'https://www.safecar.dpdns.org/?compare=car-a%2Ccar-b',
    );
  });
});
