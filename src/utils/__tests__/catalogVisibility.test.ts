import { describe, expect, it } from 'vitest';
import active from 'virtual:active-catalog';
import { testedConfigurations } from '../testedConfigurations';
import raw from '../../data/cars.json';
import type { CarCatalogData } from '../../types/car';
import { earlyStylesheet, firstCover, publicImages } from '../../config/publicCatalog';
import { DEFAULT_FILTERS, filterAndSortCars, isVerifiedCar } from '../carFilters';
import { isActiveCar } from '../catalogVisibility';

const full = raw as CarCatalogData;
const offSale = [
  'byd-song-plus-dmi-2024', 'hongqi-hs7-2023', 'rox-01-2023',
  'byd-seal-2023', 'li-auto-l7-2023', 'byd-sealion-07-2024', 'exeed-sterra-et-2024',
];

describe('在售车型与原始档案', () => {
  it('只延后一个站内入口样式，保留原文件地址和首屏回退', () => {
    const tag = '<link rel="stylesheet" crossorigin href="/assets/index-Ab_C-9.css">';
    const panel = '<div id="catalog-start"><input id="early-search"></div>';
    const changed = earlyStylesheet(tag + panel);
    expect(changed).not.toContain('<link');
    expect(changed.match(/data-css="\/assets\/index-Ab_C-9\.css"/g)).toHaveLength(1);
    expect(earlyStylesheet(changed)).toBe(changed);
    for (const other of [tag, panel, tag + tag + panel, tag.replace('index-', 'other-') + panel,
      tag.replace('href="/', 'href="https://example.com/') + panel, tag.replace('-9.css', '-9.css?debug') + panel]) {
      expect(earlyStylesheet(other)).toBe(other);
    }
  });
  it('送测配置索引只使用公开目录，保留每条报告关联和原对象', () => {
    const rows = testedConfigurations(active.cars);
    expect(rows).toHaveLength(active.cars.reduce((n, c) => n + c.crashTests.length, 0));
    expect(rows.every(r => !offSale.includes(r.car.id) && r.car.crashTests[r.index] === r.report)).toBe(true);
    expect(new Set(rows.map(r => r.car.id + ':' + r.index)).size).toBe(rows.length);
  });
  it('公开目录只排除已确认停售和未核验且无报告的记录，保留原顺序、字段和历史报告', () => {
    const expected = full.cars.filter(car => !offSale.includes(car.id) &&
      (car.verificationStatus === 'community-verified' || car.crashTests.length !== 0));
    expect(active).toEqual({ ...full, cars: expected });
    expect(full.cars.filter(isActiveCar)).toEqual(expected);
    for (const id of offSale) {
      expect(full.cars.find(car => car.id === id)?.crashTests.length).toBeGreaterThan(0);
    }
  });

  it('没有凭测评年份、动力或车型简称推断停售，保留纯海外报告和已核验未测车', () => {
    const pending = { id: 'other-2018', verificationStatus: 'unverified' as const, crashTests: [] };
    expect(isActiveCar(pending)).toBe(false);
    expect(isActiveCar({ ...pending, verificationStatus: 'community-verified' })).toBe(true);
    const car = full.cars.find(c => c.id === 'volvo-xc60-2024')!;
    expect(car.crashTests.every(r => r.agency === 'IIHS')).toBe(true);
    expect(isActiveCar(car)).toBe(true);
    expect(isActiveCar({ ...car, id: 'hongqi-hs7-2023-phev' })).toBe(true);
    expect(isActiveCar({ ...car, id: 'hongqi-hs7-2023', verificationStatus: 'community-verified' })).toBe(false);
  });

  it('星纪元 ET 原始档案和中欧两份报告留存，星纪元 ES 和其他 ET 车型不受影响', () => {
    const et = full.cars.find(car => car.id === 'exeed-sterra-et-2024')!;
    expect(isActiveCar(et)).toBe(false);
    expect(et.crashTests.map(t => t.agency)).toEqual(expect.arrayContaining(['C-NCAP', 'Euro-NCAP']));
    expect(publicImages(active.cars).has('images/cars/exeed-sterra-et-2024.webp')).toBe(false);
    for (const id of ['exeed-sterra-es-2024', 'nio-et5-2022', 'nio-et7-2022']) {
      expect(active.cars.some(car => car.id === id)).toBe(true);
    }
    expect(isActiveCar({ ...et, id: 'exeed-et5' })).toBe(true);
  });

  it('只预取默认排序下第一张可见已核验卡片的原图，保留图片版本', () => {
    const first = filterAndSortCars(active.cars, DEFAULT_FILTERS).find(isVerifiedCar)!;
    const hidden = { ...first, id: 'exeed-sterra-et-2024', pinPriority: 9999 };
    const cover = { ...first, imageUrl: '/images/cars/example.webp?v=3' };
    expect(firstCover(full.cars)).toEqual(first.imageUrl);
    expect(firstCover([hidden, cover])).toBe(cover.imageUrl);
    expect(firstCover([hidden])).toBeUndefined();
    expect(firstCover(active.cars.filter((car) => !isVerifiedCar(car)))).toBeUndefined();
    for (const imageUrl of [null, 'https://example.com/car.webp', '/images/cars/a.webp?invalid=1',
      '/images/cars/a.webp?v=3</script>']) {
      expect(firstCover([{ ...first, imageUrl }])).toBeUndefined();
    }
  });

  it('在售图片按文件去重，保留版本参数和在用的共享图片', () => {
    const car = { ...full.cars[0], imageUrl: '/images/cars/common.webp?v=2', evidenceImages: [] };
    expect([...publicImages([car, { ...car, imageUrl: '/images/cars/common.webp' }])])
      .toEqual(['images/cars/common.webp']);
    expect(car.imageUrl).toBe('/images/cars/common.webp?v=2');
    expect(publicImages([{ ...car, imageUrl: null }]).size).toBe(0);
    expect(() => publicImages([{ ...car, imageUrl: '/images/cars/../../local.webp' }])).toThrow();
    expect(() => publicImages([{ ...car, imageUrl: 'https://example.test/image.webp' }])).toThrow();
  });
});
