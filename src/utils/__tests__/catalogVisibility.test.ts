import { describe, expect, it } from 'vitest';
import active, { sharedPhotos } from 'virtual:active-catalog';
import { testedConfigurations } from '../testedConfigurations';
import raw from '../../data/cars.json';
import type { CarCatalogData, CarModel } from '../../types/car';
import { earlyStylesheet, firstCover, publicImages, sharedEvidenceUrls } from '../../config/publicCatalog';
import { carCover } from '../../config/illustrations';
import { DEFAULT_FILTERS, filterAndSortCars, isVerifiedCar } from '../carFilters';
import { isActiveCar } from '../catalogVisibility';

const full = raw as CarCatalogData;
const offSale = [
  'byd-song-plus-dmi-2024', 'hongqi-hs7-2023', 'rox-01-2023',
  'byd-seal-2023', 'li-auto-l7-2023', 'byd-sealion-07-2024', 'exeed-sterra-et-2024',
  'xiaomi-su7-2024',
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
  it('保留在售人工投稿、实测和已核验档案的原顺序、字段和历史报告', () => {
    const expected = full.cars.filter(car => !offSale.includes(car.id) &&
      (car.verificationStatus === 'community-verified' || car.crashTests.length !== 0 ||
        car.verificationSource === 'community-submission'));
    expect(active).toEqual({ ...full, cars: expected });
    expect(full.cars.filter(isActiveCar)).toEqual(expected);
    for (const id of offSale) {
      expect(full.cars.find(car => car.id === id)?.crashTests.length).toBeGreaterThan(0);
    }
  });

  it('新车可先收录人工投稿，不给批量记录开例外，不影响停售和核验分组', () => {
    const pending = { ...full.cars[0], id: 'sample', crashTests: [], verificationStatus: 'unverified' as const,
      verificationSource: 'community-submission' as const, dataSourceType: 'community-untested' as const };
    expect(isActiveCar(pending)).toBe(true);
    expect(isVerifiedCar(pending)).toBe(false);
    expect(testedConfigurations([pending])).toEqual([]);
    expect(isActiveCar({ ...pending, id: offSale[0] })).toBe(false);
    expect(isActiveCar({ ...pending, verificationSource: 'script-sync' })).toBe(false);
    expect(isActiveCar({ ...pending, verificationSource: undefined })).toBe(false);
    expect(isActiveCar({ ...pending, verificationStatus: 'community-verified' })).toBe(true);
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

  it('首代 SU7 保留两份历史报告和原图，按档案编号退出公开列表', () => {
    const first = full.cars.find(c => c.id === 'xiaomi-su7-2024')!;
    expect(first.crashTests.map(t => [t.agency, t.testYear, t.reportUrl])).toEqual([
      ['C-IASI', 2024, 'https://www.ciasi.org.cn/products/show-881.html'],
      ['C-NCAP', 2024, 'https://www.c-ncap.org.cn/evaluation/dd1ed8cc231d34f7265e089fd4d5aceb'],
    ]);
    expect(first.imageUrl).toBe('/images/cars/xiaomi-su7-2024.webp');
    expect(carCover(first).kind).toBe('illustration');
    expect(isActiveCar(first)).toBe(false);
    expect(isActiveCar({ ...first, id: 'xiaomi-su7-successor' })).toBe(true);
    expect(active.cars.some(c => c.id === 'xiaomi-yu7-2025')).toBe(true);
    const files = publicImages(active.cars);
    expect(files.has('images/cars/xiaomi-su7-2024.webp')).toBe(false);
    expect(files.has('images/cars/xiaomi-su7-2024-illustration.webp')).toBe(false);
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

  it('只预取默认首张已核验卡片的选定封面，普通图保留版本参数', () => {
    const first = filterAndSortCars(active.cars, DEFAULT_FILTERS).find(isVerifiedCar)!;
    const hidden = { ...first, id: 'exeed-sterra-et-2024', pinPriority: 9999 };
    const cover = { ...first, id: 'example-reference', imageUrl: '/images/cars/example.webp?v=3' };
    expect(firstCover(full.cars)).toBe(carCover(first).url ?? undefined);
    expect(firstCover([hidden, cover])).toBe(cover.imageUrl);
    expect(firstCover([hidden])).toBeUndefined();
    expect(firstCover(active.cars.filter((car) => !isVerifiedCar(car)))).toBeUndefined();
    for (const imageUrl of [null, 'https://example.com/car.webp', '/images/cars/a.webp?invalid=1',
      '/images/cars/a.webp?v=3</script>']) {
      expect(firstCover([{ ...cover, imageUrl }])).toBeUndefined();
    }
  });

  it('只标出不同车型共用的证据内容，保留查询版本、同车重复和同源异图的区别', () => {
    const photo = (id: string, image: string) => ({
      ...full.cars[0], id, imageUrl: '/images/cars/common.webp',
      evidenceImages: [{ url: '/images/evidence/' + id + '/' + image, caption: '同一标题', source: '同一来源' }],
    });
    const a = photo('a', 'one.webp?v=3');
    a.evidenceImages.push(photo('a', 'two.webp').evidenceImages[0]);
    const b = photo('b', 'other.webp');
    const c = photo('c', 'copy.webp');
    const digest = (file: string) => {
      expect(file).toMatch(/^images\/evidence\/[abc]\/\w+\.webp$/);
      return file.endsWith('other.webp') ? 'different' : 'same';
    };
    expect(sharedEvidenceUrls([a, b], digest)).toEqual([]);
    expect(sharedEvidenceUrls([a, b, c], digest)).toEqual([
      '/images/evidence/a/one.webp?v=3', '/images/evidence/a/two.webp', '/images/evidence/c/copy.webp',
    ]);
    expect(sharedEvidenceUrls([a, b], () => 'updated')).toHaveLength(3);
  });

  it('同一路径的多车引用只记一次，字段证据不允许展示的路径不参与标记', () => {
    const url = '/images/evidence/a/one.webp';
    const a: CarModel = { ...full.cars[0], id: 'a', evidenceImages: [{ url, caption: 'A' }] };
    const b = { ...a, id: 'b' };
    expect(sharedEvidenceUrls([a, b], () => 'same')).toEqual([url]);
    expect(sharedEvidenceUrls([a, { ...b, safetyProfile: undefined }], () => 'same')).toEqual([]);
  });

  it('公开索引从在售档案计算，覆盖同图跨车异名，保留普通图', () => {
    const shown = new Set(active.cars.flatMap(c => c.evidenceImages?.map(i => i.url) ?? []));
    expect([...sharedPhotos].every(url => shown.has(url))).toBe(true);
    expect(sharedPhotos.has('/images/evidence/honda-civic-2023/02-seatbelt-pretensioner.webp')).toBe(true);
    expect(sharedPhotos.has('/images/evidence/honda-integra-2022/02-seatbelt-pretensioner-ref.webp')).toBe(true);
    expect(sharedPhotos.has('/images/evidence/haval-big-dog-2026/02-airbag-spec.webp')).toBe(false);
  });

  it('在售图片按文件去重，保留版本参数和在用的共享图片', () => {
    const car = { ...full.cars[0], id: 'example-reference', imageUrl: '/images/cars/common.webp?v=2', evidenceImages: [] };
    expect([...publicImages([car, { ...car, imageUrl: '/images/cars/common.webp' }])])
      .toEqual(['images/cars/common.webp']);
    expect(car.imageUrl).toBe('/images/cars/common.webp?v=2');
    expect(publicImages([{ ...car, imageUrl: null }]).size).toBe(0);
    expect(() => publicImages([{ ...car, imageUrl: '/images/cars/../../local.webp' }])).toThrow();
    expect(() => publicImages([{ ...car, imageUrl: 'https://example.test/image.webp' }])).toThrow();
  });

  it('公开构建核对完整图片地址、图片类别和文件名，保留有依据的共享资料', () => {
    const car = { ...full.cars[0], id: 'checked', imageUrl: '/images/cars/common.webp?v=2' };
    const photo = (url: string) => ({ ...car, evidenceImages: [{ url, category: 'other' as const, caption: '合成' }] });
    expect(publicImages([photo('/images/evidence/another/image.webp?v=12')]))
      .toContain('images/evidence/another/image.webp');
    expect(publicImages([photo('/images/evidence/tests-1/detail_v2.webp?v=1')]))
      .toContain('images/evidence/tests-1/detail_v2.webp');
    for (const url of ['/images/cars/a.webp?other=1', '/images/cars/a.webp?v=3\n', '/images/cars/a.webp?v=0#x',
      '/images/cars/a.webp?v=-1', '/images/cars/aux.webp', '/images/cars/a..b.webp', '/images/cars/.a.webp',
      '/images/cars/vw-id.4.webp?v=1', '/images/cars/Upper.webp', '/images/cars/合成.webp',
      '/images/cars/image-illustration.webp', '/images/evidence/example/image.webp']) {
      expect(() => publicImages([{ ...car, imageUrl: url }])).toThrow();
    }
    for (const url of ['/images/cars/image.webp', '/images/evidence/tests/image.webp', '/images/evidence/aux/x.webp',
      '/images/evidence/car/detail.v2.webp', '/images/evidence/目录/file.webp', '/images/evidence/Upper/file.webp',
      '/images/evidence/example/image.webp?x=3', '/images/evidence/__tests__/image.webp']) {
      expect(() => publicImages([photo(url)])).toThrow();
    }
  });
});
