import { describe, expect, it } from 'vitest';
import { createElement } from 'react';
import { renderToStaticMarkup } from 'react-dom/server';
import VersionBrowser from '../../components/VersionBrowser';
import { TestedConfigurations } from '../../components/TestedConfigurations';
import raw from '../../data/cars.json';
import type { CarCatalogData, CrashTestRecord } from '../../types/car';
import { isActiveCar } from '../catalogVisibility';
import { DEFAULT_FILTERS, filterAndSortCars } from '../carFilters';
import { initialReportFilters, matchConfigurations, testedConfigurations } from '../testedConfigurations';
import type { VersionMapping } from '../../workbench/versionContract';
import { matchVersions, readCandidate, versionDirectory } from '../versionRelease';

const navigation = { page: 'list' as const, enter: () => true, back: () => true };
const base = (raw as CarCatalogData).cars[0];
const car = { ...base, id: 'legacy-2022', brand: '合成', model: '甲', energyType: 'hybrid' as const,
  keywords: ['增程', '2022款', 'HEV'] };
const mapping: VersionMapping = { carId: car.id, seriesId: car.id, seriesName: '甲', versionId: 'v_a',
  market: 'CN', modelYear: 2025, generation: 1, trim: '基础', power: 'PHEV', sourceIds: ['https://example.com/a'] };
const next = { ...mapping, versionId: 'v_b', power: 'EREV' as const, modelYear: 2026 };
const catalog = { cars: [car], versionSourceHosts: ['example.com'], baseCommit: 'a'.repeat(40), baseCatalogJsonSha256: 'b'.repeat(64),
  mappingRevisions: { [car.id]: 2 }, versionMappings: { [car.id]: [mapping, next] } };
const data = { schema: 'SafeCarVersionV1', baseCommit: catalog.baseCommit, catalogSha256: catalog.baseCatalogJsonSha256,
  carSha256: 'c'.repeat(64), mappingRevision: 2, mapping, changes: { keywords: ['合成关键词'], price: { msrpMin: 19 } } };

async function pack(values: unknown) {
  const raw = JSON.stringify(values).replace('"msrpMin":19}', '"msrpMin":19.0}');
  const digest = new Uint8Array(await crypto.subtle.digest('SHA-256', new TextEncoder().encode(raw)));
  const sha256 = Array.from(digest, b => b.toString(16).padStart(2, '0')).join('');
  return { contents: raw.slice(0, -1) + ',"sha256":"' + sha256 + '"}', sha256 };
}

describe('旧档案的动力在两种查询中保持一致', () => {
  const cars = (raw as CarCatalogData).cars.filter(isActiveCar);
  const directory = versionDirectory(cars, []);
  it.each([['ev', 'BEV'], ['ice', 'ICE']] as const)('逐辆核对首页 %s 与版本 %s', (type, power) => {
    const main = filterAndSortCars(cars, { ...DEFAULT_FILTERS, energyTypes: [type] });
    expect(matchVersions(directory, [power], '').map(s => s.series.id).sort())
      .toEqual(main.map(c => c.id).sort());
  });
  it('国内送测信息与纯电标注冲突时，保留车档、报告和单独有据的版本，不猜动力', () => {
    const original = cars.find(c => c.id === 'maxus-g90-2024')!;
    const conflict = { ...original, id: car.id, brand: car.brand, model: car.model };
    const legacy = versionDirectory([conflict], []);
    expect(matchVersions(legacy, ['unknown'], '甲')[0].series.reports.map(r => r.report)).toEqual(original.crashTests);
    expect(matchVersions(legacy, ['BEV', 'ICE', 'PHEV', 'HEV', 'REEV'], '')).toHaveLength(0);
    expect(matchVersions(directory, [], 'G90').some(s => s.series.id === original.id)).toBe(true);
    expect(matchVersions(directory, [], 'G90 动力待核实').some(s => s.series.id === original.id)).toBe(true);
    for (const query of ['G90 纯电', 'G90 BEV'])
      expect(matchVersions(directory, [], query).some(s => s.series.id === original.id)).toBe(false);
    expect(matchVersions(versionDirectory([conflict], [mapping]), ['PHEV'], '甲')).toHaveLength(1);
  });
  it('动力存疑时不能由旧关键词或备注命中独立动力条件，仍可查阅完整原注', () => {
    const original = cars.find(c => c.id === 'maxus-g90-2024')!;
    const terms = ['纯电', 'ＢＥＶ', '燃油', '混动', '电车', '电动车', '油车', '汽油车', '混动车', '插混', '增程'];
    const noted = { ...original, keywords: terms.map(t => t + '标注待核实') };
    const directory = versionDirectory([noted], []);
    for (const term of terms) {
      const query = 'G90 ' + term;
      expect(filterAndSortCars([noted], { ...DEFAULT_FILTERS, query }), query).toHaveLength(0);
      expect(matchVersions(directory, [], query), query).toHaveLength(0);
      const quote = term + '标注待核实';
      expect(filterAndSortCars([noted], { ...DEFAULT_FILTERS, query: quote })).toEqual([noted]);
      expect(matchVersions(directory, [], quote)).toHaveLength(1);
    }
  });
  it('混动细类未知的旧档仍能按原关键词找到，不推断为具体混动类型', () => {
    const hybrid = { ...car, keywords: ['混动车'] };
    const directory = versionDirectory([hybrid], []);
    expect(matchVersions(directory, ['unknown'], '甲 混动')).toHaveLength(1);
    expect(matchVersions(directory, ['PHEV', 'HEV', 'REEV'], '甲 混动')).toHaveLength(0);
  });
});

describe('仅在首页进入时转换报告条件', () => {
  it.each([
    ['碰撞测试', '', ''], ['中保研', '', 'C-IASI'], ['c-iasi', '', 'C-IASI'],
    ['轩逸 中保研', '轩逸', 'C-IASI'], ['中保研 C-IASI 2024', '2024', 'C-IASI'],
    ['速腾 S 碰撞测试', '速腾 S', ''], ['Ｃ－ＮＣＡＰ　Ｘ１２/１３', 'Ｘ１２/１３', 'C-NCAP'],
    ['中汽测评', '', 'C-NCAP'], ['iihs 轩逸', '轩逸', 'IIHS'],
    ['Euro NCAP', '', 'Euro-NCAP'], ['euro   ncap 甲 2026款', '甲 2026款', 'Euro-NCAP'],
    ['甲 Euro-NCAP 碰撞测试', '甲', 'Euro-NCAP'],
  ])('将 %s 转为原词和单一机构', (input, query, agency) => {
    expect(initialReportFilters(input)).toEqual({ query, agency });
  });
  it('不拆长词、型号和原注，不推测多机构或裸年份', () => {
    for (const query of ['2022', '2022款', 'AEB', '中保研全G', '暂无碰撞测试', '轩逸中保研', 'C-IASI/X',
      'CX-5  甲', 'NCAP', 'Euro', '中保研 IIHS', '中保研 碰撞测试 轩逸 C-NCAP', 'Euro NCAP IIHS']) {
      expect(initialReportFilters(query)).toEqual({ query, agency: '' });
    }
  });
});

describe('原车送测配置独立查询', () => {
  const local: CrashTestRecord = { agency: 'C-IASI', testYear: 2026, protocolVersion: '2023版规程',
    testedTrim: 'X12/13（2024款 纯电 旗舰） / X14（PHEV 标准版）',
    trimWarning: '分项可能采用不同配置', reportUrl: 'https://www.ciasi.org.cn/products/show-1016.html' };
  const abroad: CrashTestRecord = { agency: 'Euro-NCAP', testYear: 2025, protocolVersion: '海外规程',
    testedTrim: 'Sample 2.0', domesticDiffNote: '海外样车说明', reportUrl: 'https://example.invalid/details' };
  const vehicle = { ...car, id: 'sample-2021', brand: '大众', model: '甲', code: 'other',
    keywords: ['2020款', '增程'], crashTests: [abroad, local] };
  const rows = testedConfigurations([vehicle]);
  const find = (q: string) => matchConfigurations(rows, q, '', '');
  it('归一化大小写和全角字符，型号内斜杠原样保留，逐项独立匹配', () => {
    const hit = find('VW 甲 Ｘ１２/１３ 2024款 旗舰');
    expect(hit).toHaveLength(1);
    expect(hit[0].matching.map(t => t.text)).toEqual(['X12/13（2024款 纯电 旗舰）']);
    expect(hit[0].trims).toHaveLength(2);
    expect(hit[0].report).toBe(local);
    expect(hit[0].car).toBe(vehicle);
    expect(find('phev 标准版')).toHaveLength(1);
    for (const q of ['HEV', '纯电 标准版', '甲 2024 X14', '旗舰 sample', '其他配置', '增程', 'other', '海外样车说明'])
      expect(find(q)).toHaveLength(0);
  });
  it('报告发布日期、规程与送测原文分开，搜索送测配置不会新增登记年款', () => {
    for (const q of ['2020款', '2021', '2023', '2025', '2026']) expect(find(q)).toHaveLength(0);
    expect(matchConfigurations(rows, '2024', 'C-IASI', '2026')).toHaveLength(1);
    expect(matchConfigurations(rows, '2024', 'C-IASI', '2024')).toHaveLength(0);
    expect(matchConfigurations(rows, '2024', 'Euro-NCAP', '')).toHaveLength(0);
    expect(matchVersions(versionDirectory([vehicle], []), [], '2024')).toHaveLength(0);
  });
  it('同一报告在不同车型分别保留，跳过无报告车型，不更改原车顺序', () => {
    const cars = [vehicle, { ...vehicle, id: 'other', crashTests: [local] },
      { ...vehicle, id: 'empty', crashTests: [] }];
    const before = structuredClone(cars);
    const list = testedConfigurations(cars);
    expect(list.map(r => r.car.id)).toEqual([vehicle.id, 'other', vehicle.id]);
    expect(list[0].index).toBe(1);
    expect(list[2].index).toBe(0);
    expect(cars).toEqual(before);
  });
  it('只显示原文、差异提示和机构白名单链接，不附带原车安全评价', () => {
    const html = renderToStaticMarkup(createElement(TestedConfigurations, {
      cars: [vehicle], initialQuery: '', open() {},
    }));
    expect(html).toContain('1 台车 · 2 条送测记录');
    expect(html).toContain('海外版成绩 · 请核对国产版差异');
    expect(html).toContain('海外样车说明');
    expect(html).toContain('分项可能采用不同配置');
    expect(html).toContain('本报告链接待核实');
    expect(html).toContain(local.reportUrl);
    expect(html).not.toMatch(/example.invalid|侧气帘|已核验|安全标杆|sample-2021/);
  });
  it('主站先查送测原文，登记版本尚在核对或不可用时仍能查报告', () => {
    const props = { cars: [vehicle], navigation, initialQuery: '甲 2024款', onDetail() {} };
    for (const snapshot of [undefined, { status: 'loading' } as const, { status: 'unavailable' } as const]) {
      const html = renderToStaticMarkup(createElement(VersionBrowser, { ...props, snapshot }));
      expect(html).toContain('aria-label="查送测记录"');
      expect(html).toMatch(/aria-pressed="true">送测配置.*aria-pressed="false">车系与版本/);
      expect(html).toContain('1 台车 · 1 条送测记录');
      expect(html).toContain('2026 年发布');
      expect(html).toContain('2024款 纯电 旗舰');
      expect(html).toContain('X14（PHEV 标准版）');
      expect(html).not.toMatch(/尚未登记独立版本|正在核对版本资料|版本资料暂不可用|海外样车说明/);
    }
  });
  it('无报告车型可转查车系或清空看全部，不借其他车的实测配置', () => {
    const cars = [vehicle, { ...vehicle, id: 'empty', model: '乙', crashTests: [] }];
    const html = renderToStaticMarkup(createElement(VersionBrowser, {
      cars, navigation, initialQuery: '乙', onDetail() {},
    }));
    expect(html).toContain('未找到对应送测记录');
    expect(html).toContain('送测配置原文未匹配，不代表该车型没有报告');
    expect(html).toContain('改查车系与版本');
    expect(html).toContain('查看全部送测记录');
    expect(html).not.toContain(local.testedTrim);
    expect(html).not.toContain('查看报告详情');
  });
  it('首页机构词只应用于送测页的初值，送测页原文匹配逻辑不变', () => {
    const html = renderToStaticMarkup(createElement(VersionBrowser, {
      cars: [vehicle], navigation, initialQuery: '甲 中保研', onDetail() {},
    }));
    expect(html).toContain('1 台车 · 1 条送测记录');
    expect(html).toContain('value="C-IASI" selected');
    expect(html).toContain('value="甲 中保研"');
    expect(html).not.toContain('海外样车说明');
    expect(find('甲 中保研')).toHaveLength(0);
    expect(find('碰撞测试')).toHaveLength(0);
  });
  it('本机候选不显示送测页签，不带入公开检索词', () => {
    const html = renderToStaticMarkup(createElement(VersionBrowser, {
      cars: [vehicle], navigation, initialQuery: '首页检索词', mappings: [], onDetail() {},
    }));
    expect(html).toContain('aria-label="按版本查找"');
    expect(html).toContain('原车档案');
    expect(html).not.toMatch(/查找范围|查送测记录|首页检索词/);
  });
});

describe('主站版本查询和工作台候选隔离', () => {
  it('原记录显示原车识别层，混动细类与独立版本保持未知', () => {
    const html = renderToStaticMarkup(createElement(VersionBrowser, { cars: [car], navigation }));
    expect(html).toContain('engineering-grid-bg');
    expect(html).toContain('混动 · 细类待核实');
    expect(html).toContain('尚未登记独立版本');
    expect(html).toContain('原车档案');
    expect(html).toContain('报告来源');
    expect(html).toContain('侧气帘');
    expect(html).not.toContain('切换版本');
    expect(html).not.toContain('本机预览');
    expect(html).not.toContain(car.id);
  });
  it('同车系多版本共用标题，仅目标版本带候选资料，不使用原车图和核验状态', () => {
    const html = renderToStaticMarkup(createElement(VersionBrowser, {
      cars: [car], mappings: [mapping, next], navigation,
      candidate: { carId: car.id, versionId: mapping.versionId, ...data.changes },
    }));
    expect(html.match(/<article/g)).toHaveLength(1);
    expect(html).toContain('原车型轮廓示意');
    expect(html).not.toMatch(/<img|原车已核验|原车待核验/);
    expect(html).toContain('本机预览 · 未发布');
    expect(html.match(/合成关键词/g)).toHaveLength(1);
    expect(html).toMatch(/aria-label="第1代 2025款 插混 PHEV 基础" aria-pressed="true"/);
    expect(html).toMatch(/aria-label="第1代 2026款 增程 REEV 基础" aria-pressed="false"/);
    expect(html).toMatch(/单版本候选资料.*指导价下限.*19 万/);
    expect(html).not.toMatch(/报告来源|侧气帘|车型待核验/);
  });
  it('原车档案与版本切换共用一张卡，原车默认展示完整资料', () => {
    const html = renderToStaticMarkup(createElement(VersionBrowser, {
      cars: [car], mappings: [mapping, next], navigation, onDetail() {},
    }));
    expect(html.match(/<article/g)).toHaveLength(1);
    expect(html).toContain('data-scope="archive"');
    expect(html).toContain('切换版本');
    expect(html).toContain('侧气帘');
    expect(html).not.toMatch(/版本依据|单版本候选资料/);
  });
  it('候选不是第一项时直接定位目标，多个版本使用选择框且只展示目标依据', () => {
    const last = { ...next, versionId: 'v_c', trim: '另一款', sourceIds: ['https://example.com/c'] };
    const html = renderToStaticMarkup(createElement(VersionBrowser, {
      cars: [car], mappings: [mapping, next, last], navigation,
      candidate: { carId: car.id, versionId: last.versionId, ...data.changes },
    }));
    expect(html).toContain('选择版本（3）');
    expect(html).toMatch(/<option value="v_c" selected/);
    expect(html).toContain('https://example.com/c');
    expect(html).not.toContain('https://example.com/a');
    expect(html).toContain('合成关键词');
    expect(html).not.toMatch(/侧气帘|报告来源|<img/);
  });
  it('同车系跨原车型归组时不使用任意一台的轮廓', () => {
    const other = { ...car, id: 'legacy-b' };
    const html = renderToStaticMarkup(createElement(VersionBrowser, {
      cars: [car, other], mappings: [mapping, { ...next, carId: other.id }], navigation,
    }));
    expect(html).not.toMatch(/<img|原车型轮廓示意/);
    expect(html.match(/<article/g)).toHaveLength(1);
  });
  it('不凭旧目录关键词、车型编号或测试年猜测动力和年款', () => {
    const directory = versionDirectory([car], []);
    expect(matchVersions(directory, ['unknown'], '')).toHaveLength(1);
    for (const token of ['2022', '2022款', 'HEV', '增程', 'PHEV']) {
      expect(matchVersions(directory, [], token)).toHaveLength(0);
    }
  });
  it('可用品牌拼音和别名缩小范围，同时保留单版本年款和动力条件', () => {
    const directory = versionDirectory([{ ...car, brand: '丰田' }], [mapping, next]);
    for (const brand of ['ft', 'fengtian', 'toyota']) {
      expect(matchVersions(directory, ['PHEV'], brand + ' 甲 2025')).toHaveLength(1);
      expect(matchVersions(directory, ['REEV'], brand + ' 甲 2025')).toHaveLength(0);
    }
  });
  it('按单一版本同时匹配查询，车系去重且精确区分 HEV 与 PHEV', () => {
    const directory = versionDirectory([car], [mapping, next]);
    expect(matchVersions(directory, ['PHEV', 'REEV'], '')).toHaveLength(1);
    expect(matchVersions(directory, [], 'HEV')).toHaveLength(0);
    expect(matchVersions(directory, ['PHEV'], '2026')).toHaveLength(0);
    expect(matchVersions(directory, [], 'EREV 2026款')[0].rows[0].v.versionId).toBe('v_b');
  });
  it('保留候选包数字原文校验，候选关键词只匹配目标版本', async () => {
    const before = structuredClone(catalog);
    const candidate = await readCandidate(catalog, mapping, await pack(data));
    const directory = versionDirectory([car], [mapping, next]);
    expect(matchVersions(directory, [], '合成关键词', candidate)[0].rows.map(r => r.v.versionId)).toEqual(['v_a']);
    expect(matchVersions(directory, [], '合成关键词')).toHaveLength(0);
    expect(candidate.price?.msrpMin).toBe(19);
    expect(catalog).toEqual(before);
  });
  it('预览前核对目录允许的来源，非目标版本的异常链接也不能进入预览', async () => {
    const result = await pack(data);
    for (const versionSourceHosts of [[], ['other.test']]) {
      await expect(readCandidate({ ...catalog, versionSourceHosts }, mapping, result)).rejects.toThrow();
    }
    for (const sourceIds of [['http://example.com/a'], ['https://example.com:443/a'], ['https://other.test/a']]) {
      const versionMappings = { [car.id]: [mapping, { ...next, sourceIds }] };
      await expect(readCandidate({ ...catalog, versionMappings }, mapping, result)).rejects.toThrow();
    }
  });
  it('拒绝篡改、过时、错车及额外字段，即便重新计算摘要也不会注入安全内容', async () => {
    const original = await pack(data);
    await expect(readCandidate(catalog, mapping, { ...original, contents: original.contents.replace('19.0', '18.0') })).rejects.toThrow();
    for (const change of [{ mappingRevision: 1 }, { baseCommit: 'wrong' }, { catalogSha256: 'wrong' },
      { mapping: next }, { mapping: { ...mapping, verificationStatus: 'verified' } }, { actor: 'someone' },
      { changes: { crashTests: [] } }, { changes: { price: { msrpMin: true } } }]) {
      await expect(readCandidate(catalog, mapping, await pack({ ...data, ...change }))).rejects.toThrow();
    }
  });
});
