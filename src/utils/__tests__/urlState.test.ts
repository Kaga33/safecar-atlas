import { afterEach, describe, expect, it } from 'vitest';
import { buildRelativeUrl, buildShareUrl, parseUrlState } from '../urlState';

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
