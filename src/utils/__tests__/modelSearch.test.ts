import { act, createElement } from 'react';
import { describe, expect, it, vi } from 'vitest';
import active from 'virtual:active-catalog';
import type { CarModel } from '../../types/car';
import { carTitle } from '../../workbench/carDirectory';
import { clickElement, installFakeDom, setInputValue } from '../../workbench/__tests__/domTestHarness';
import { DEFAULT_FILTERS, filterAndSortCars, getFilterGaps } from '../carFilters';
import { matchConfigurations, testedConfigurations } from '../testedConfigurations';
import { matchVersions, versionDirectory } from '../versionRelease';

function searches(cars: CarModel[]) {
  const directory = versionDirectory(cars, []);
  const samples = testedConfigurations(cars);
  return {
    catalog: (query: string) => filterAndSortCars(cars, { ...DEFAULT_FILTERS, query }).map(c => c.id),
    versions: (query: string) => matchVersions(directory, [], query).flatMap(group => group.rows.map(r => r.v.carId)),
    tested: (query: string) => matchConfigurations(samples, query, '', '', cars).map(r => r.car.id),
  };
}

describe('主站按车型名称查找', () => {
  it('公开车名连写时仍能找到各自的原车和原车报告', () => {
    const search = searches(active.cars);
    for (const car of active.cars) {
      const title = carTitle(car).replace(/\s+/g, '');
      expect(search.catalog(title), title).toContain(car.id);
      expect(search.versions(title), title).toContain(car.id);
      if (car.crashTests.length) expect(search.tested(title), title).toContain(car.id);
    }
  });

  it('独立的碰撞测试条件要求有报告，备注里写暂无成绩不能命中', () => {
    const catalog = searches(active.cars).catalog;
    expect(catalog('碰撞测试').sort()).toEqual(active.cars.filter(c => c.crashTests.length).map(c => c.id).sort());
    const car = {
      ...active.cars[0], id: 'untested', model: '样车', crashTests: [],
      dataSourceNote: '暂无官方碰撞测试成绩，AEB 与 DLT 待核实',
    };
    const find = searches([car]).catalog;
    expect(find('样车 碰撞测试')).toEqual([]);
    expect(find('暂无官方碰撞测试成绩')).toEqual(['untested']);
    expect(find('样车 AEB DLT')).toEqual(['untested']);
  });

  it('分开同系型号，不从代号、排量、报告或别的关键词借用后缀', () => {
    const model = (id: string, name: string, extra: string): CarModel => ({
      ...active.cars[0], id, brand: '大众', model: name, code: 'S-L-300', keywords: ['300TSI', extra],
      crashTests: [{ agency: 'C-IASI', testYear: 2026, protocolVersion: '2023', testedTrim: '300TSI ' + extra }],
    });
    const s = model('s', '速腾 S', '1.5L');
    const l = model('l', '速腾 L', '1.5T');
    const search = searches([s, l]);
    for (const find of Object.values(search)) {
      expect(find('速腾 S')).toEqual(['s']);
      expect(find('大众速腾Ｌ')).toEqual(['l']);
      expect(find('大众　速腾 Ｓ 300TSI')).toEqual(['s']);
      expect(find('速腾 S 1.5T')).toEqual([]);
      expect(find('速腾 Ｌ 1.5T')).toEqual(['l']);
    }
    expect(searches([{ ...s, crashTests: [] }, l]).tested('速腾 S')).toEqual([]);
    const priceFilter = { ...DEFAULT_FILTERS, query: '速腾 S', priceRange: 'under-10' as const };
    const pool = [{ ...s, price: { msrpMin: 0, msrpMax: 0 } }, { ...l, price: { msrpMin: 8, msrpMax: 9 } }];
    expect(filterAndSortCars(pool, priceFilter)).toEqual([]);
    expect(getFilterGaps(pool, priceFilter).map(g => g.car.id)).toEqual(['s']);
  });

  it('保留型号符号和完整品牌别名，同一个缩写可以属于多个品牌', () => {
    const vehicles = ['丰田', '福特'].map((brand, index) => ({
      ...active.cars[0], id: 'sample-' + index, brand, model: index ? '甲7' : '甲7+', keywords: [],
    }));
    const search = searches(vehicles);
    expect(search.catalog('ＦＴ 甲７＋')).toEqual(['sample-0']);
    expect(search.catalog('FT 甲7').sort()).toEqual(['sample-0', 'sample-1']);
    expect(search.catalog('TOYOTA 甲7')).toEqual(['sample-0']);
    expect(search.catalog('丰田甲7+')).toEqual(['sample-0']);
    expect(search.catalog('丰田甲7/')).toEqual([]);
  });

  it('仅允许在车名字母后省略分隔符，排量、特殊型号及送测原文不能改写', () => {
    const models = ['CR-V', 'CX-50', 'ID.4 X', 'Q4 e-tron', 'P7+', '#3', '甲1.5T', '乙X/Y'];
    const search = searches(models.map(model => ({
      ...active.cars[0], id: model, model, brand: '合成', code: 'sample', keywords: [],
      crashTests: [{ agency: 'C-IASI', testYear: 2026, protocolVersion: '2023', testedTrim: 'ABC-12（X/Y）' }],
    })));
    for (const find of Object.values(search)) {
      expect(find('合成CRV')).toEqual(['CR-V']);
      expect(find('合成 ＣＸ５０')).toEqual(['CX-50']);
      expect(find('合成 ID4 X')).toEqual(['ID.4 X']);
      expect(find('合成Q4 etron')).toEqual(['Q4 e-tron']);
      for (const query of ['合成甲15T', '合成乙XY', '合成3', '合成P7-', '合成P7++']) {
        expect(find(query)).toEqual([]);
      }
    }
    expect(search.tested('合成CRV ABC-12 X/Y')).toEqual(['CR-V']);
    expect(search.tested('合成CRV ABC12')).toEqual([]);
    expect(search.tested('合成CRV XY')).toEqual([]);
  });

  it('单独输入的年款与动力仍由版本或送测原文判定', () => {
    const sample: CarModel = {
      ...active.cars[0], model: '甲 2026款 HEV', energyType: 'hybrid',
      crashTests: [{ agency: 'C-IASI', testYear: 2026, protocolVersion: '2023', testedTrim: '甲 PHEV' }],
    };
    const search = searches([sample]);
    for (const q of ['甲 2026', '甲 2026款', '甲 HEV']) {
      expect(search.versions(q)).toEqual([]);
      expect(search.tested(q)).toEqual([]);
    }
    expect(search.tested('甲 PHEV')).toEqual([sample.id]);
  });

  it('送测年款按原文的数字边界查找，前后相邻的型号与排量不能吞掉年款', () => {
    const trims = ['甲-6 ２０２４款 380TSI', '乙（2025款1.5L）', 'AB12024款', 'Z20245', '丙 2026 旗舰'];
    const car: CarModel = {
      ...active.cars[0], brand: '合成', model: '样车',
      crashTests: [{ agency: 'C-IASI', testYear: 2023, protocolVersion: '2022', testedTrim: trims.join(' / ') }],
    };
    const rows = testedConfigurations([car]);
    const find = (q: string) => matchConfigurations(rows, q, '', '', [car])
      .flatMap(row => row.matching.map(trim => trim.text));
    expect(find('样车 2024')).toEqual([trims[0]]);
    expect(find('2024款 380TSI')).toEqual([trims[0]]);
    expect(find('２０２５款')).toEqual([trims[1]]);
    expect(find('2024款 1.5L')).toEqual([]);
    expect(find('2026')).toEqual([trims[4]]);
    expect(find('2026款')).toEqual([]);
  });

  it('每条公开送测配置明写的年款都能单独检索到原始配置', () => {
    const rows = testedConfigurations(active.cars);
    const matches = new Map<string, Set<typeof rows[number]['trims'][number]>>();
    for (const trim of rows.flatMap(row => row.trims)) {
      for (const [, year] of trim.text.normalize('NFKC').matchAll(/(?:^|\D)(20\d\d)\s*款/g)) {
        for (const query of [year, year + '款']) {
          if (!matches.has(query)) {
            const found = matchConfigurations(rows, query, '', '', active.cars);
            matches.set(query, new Set(found.flatMap(r => r.matching)));
          }
          expect(matches.get(query)!.has(trim), query + ' ' + trim.text).toBe(true);
        }
      }
    }
    expect(matches.size).toBeGreaterThan(0);
  });

  it('只清除附加筛选后保留原输入、排序和车单，待核验结果仍须手动展开', async () => {
    const car: CarModel = {
      ...active.cars[0], id: 'sample', brand: '甲', model: '样车 S', verificationStatus: 'unverified',
      price: { msrpMin: 10, msrpMax: 12 }, crashTests: [],
    };
    vi.doMock('virtual:active-catalog', () => ({
      default: { cars: [car], version: 'test', disclaimer: '' }, sharedPhotos: new Set(),
    }));
    const dom = installFakeDom();
    Object.assign(window, { clearTimeout });
    Object.assign(window.location, { pathname: '/', href: window.location.origin + '/?compare=sample', search: '?compare=sample' });
    const { createRoot } = await import('react-dom/client');
    const root = createRoot(dom.container as unknown as HTMLElement);
    const byText = (s: string) => dom.container.querySelectorAll('button').find(el => el.textContent === s);
    const byId = (id: string) => dom.container.querySelector('[data-testid="' + id + '"]');
    const restore = '保留关键词，清除其他筛选';
    try {
      const { App } = await import('../../App');
      const query = '甲样车 Ｓ';
      await act(async () => root.render(createElement(App, { initialQuery: query })));
      const search = dom.container.querySelector('#catalog-search')!;
      await act(async () => clickElement(byId('sort-menu-button')!));
      await act(async () => clickElement(byText('指导价从低到高')!));
      await act(async () => clickElement(byText('20-30万')!));
      expect(dom.container.textContent).toContain('只搜索当前关键词，可以找到 1 台车');
      await act(async () => clickElement(byText(restore)!));
      expect(search.value).toBe(query);
      expect(byId('sort-menu-button')?.textContent).toContain('指导价从低到高');
      expect(dom.container.querySelector('aside')?.textContent).toContain('样车 S');
      expect(dom.container.querySelector('article')).toBeNull();
      expect(byId('unverified-match-prompt')?.textContent).toContain('找到 1 台');
      await act(async () => clickElement(byText('20-30万')!));
      await act(async () => setInputValue(search, '没有此车型'));
      expect(byText(restore)).toBeUndefined();
      expect(byText('重置全部筛选')).toBeDefined();
    } finally {
      await act(async () => root.unmount());
      dom.cleanup();
      vi.doUnmock('virtual:active-catalog');
    }
  });
});
