import { Children, isValidElement, type ReactNode } from 'react';
import { renderToStaticMarkup as render } from 'react-dom/server';
import { describe, expect, it, vi } from 'vitest';
import raw from '../../data/cars.json';
import type { CarCatalogData, CarModel, CrashTestRecord } from '../../types/car';
import { CarCard, CarSummary } from '../../components/CarCard';
import { CarDetailDrawer } from '../../components/CarDetailDrawer';
import { CompareModal } from '../../components/CompareModal';
import { FilterBar } from '../../components/FilterBar';
import { NcapBreakdown, OfficialLink, OverseasNotice, Stars } from '../../components/OverseasNotice';
import { EvidenceBadge } from '../../components/SafetyMetaBadges';
import { DEFAULT_FILTERS, filterAndSortCars, getFilterGaps, getPrimaryCrashTest } from '../carFilters';
import { euroProtocol } from '../crashReportDisplay';

const { cars } = raw as CarCatalogData;
const find = (id: string) => cars.find(car => car.id === id)!;
const euro = (car: CarModel) => car.crashTests.find(t => t.agency === 'Euro-NCAP')!;
const noop = () => {};
const props = { isCompared: false, compareFull: false, onToggleCompare: noop };
const card = (car: CarModel) => render(<CarCard {...props} car={car} onOpenDetail={noop} />);
const drawer = (car: CarModel, initialReport?: CrashTestRecord) =>
  render(<CarDetailDrawer {...props} car={car} initialReport={initialReport} onClose={noop} />);
const compare = (...group: CarModel[]) =>
  render(<CompareModal open cars={group} onClose={noop} onRemoveCar={noop} />);
const text = (html: string) => html.replace(/<[^>]*>/g, '');

// 无 DOM 依赖，调用卡片实际生成的两个入口，验证向 App 传递的参数。
function buttons(tree: ReactNode): { children: ReactNode; onClick: () => void }[] {
  return Children.toArray(tree).flatMap(node => {
    if (isValidElement<Parameters<typeof CarSummary>[0]>(node) && node.type === CarSummary) {
      return buttons(CarSummary(node.props));
    }
    if (!isValidElement<{ children: ReactNode; onClick: () => void }>(node)) return [];
    return node.type === 'button' ? [node.props] : buttons(node.props.children);
  });
}

describe('卡片到抽屉', () => {
  it('31 台国内主成绩的欧规入口只传临时报告，常规详情仍用首选', () => {
    const group = cars.filter(c => euro(c) && euro(c) !== getPrimaryCrashTest(c));
    expect(group).toHaveLength(31);
    for (const car of group) {
      const open = vi.fn();
      const actions = buttons(CarCard({ ...props, car, onOpenDetail: open }));
      const click = (match: string) => actions.find(b => render(<>{b.children}</>).includes(match))!.onClick();
      click('含 Euro NCAP 海外测试');
      expect(open).toHaveBeenLastCalledWith(car, euro(car));
      click('碰撞细项与避坑');
      expect(open).toHaveBeenLastCalledWith(car);
      expect(card(car)).toContain('另 ' + (car.crashTests.length - 1) + ' 份报告');
    }
    expect(card(find('tesla-model-y-2024'))).toContain('另 3 份报告');
  });

  it('3 台仅欧规卡保留实测版、警示、星级与儿童等四格', () => {
    const group = cars.filter(car => getPrimaryCrashTest(car)?.agency === 'Euro-NCAP');
    expect(group).toHaveLength(3);
    for (const car of group) {
      const test = euro(car);
      const html = text(card(car));
      for (const value of ['海外测试', test.testedTrim, test.protocolVersion, '查看完整差异',
        '成人乘员', '儿童乘员', '弱势道路使用者（VRU）', '安全辅助', '5★']) {
        expect(html).toContain(value);
      }
    }
  });

  it('2 台新规只展原注一次，无综合或旧分项，切车回到各自主报告', () => {
    for (const car of [find('xpeng-x9-2024'), find('bmw-x5-2022')]) {
      const report = euro(car);
      const html = drawer(car, report);
      expect(html).toContain('新规四项 · 档案原注');
      expect(html.split(report.details!.additionalNotes!)).toHaveLength(2);
      expect(html).not.toMatch(/综合得分|成人乘员|儿童乘员|弱势道路使用者（VRU）/);
      expect(html.indexOf('海外版成绩')).toBeLessThan(html.indexOf('新规四项'));
      expect(html).toContain('href="' + report.reportUrl + '" target="_blank" rel="noopener noreferrer">查看 Euro NCAP 官方报告');
      expect(drawer(car)).not.toContain('新规四项 · 档案原注');
      expect(card({ ...car, crashTests: [report] })).toContain('新规分项见报告');
    }
  });

  it('传统分项缺失、0%、真实综合与星级独立，未知规程不画条', () => {
    const report = structuredClone(euro(find('honda-cr-v-2023')));
    report.ncapScores!.occupantRate = 0;
    delete report.ncapScores!.childOccupantRate;
    report.ncapScores!.overallRate = 78;
    const html = render(<NcapBreakdown test={report} />);
    expect(html).toContain('>0%<');
    expect(html).toContain('分项未收录');
    expect(html.match(/综合得分率/g)).toHaveLength(1);
    expect(html.match(/aria-hidden="true"/g)).toHaveLength(3);
    expect(render(<Stars stars={report.ncapScores!.stars} />)).toContain('4★');
    expect(render(<Stars stars={5.5} />)).toContain('5★+');
    report.protocolVersion = '待查';
    expect(text(render(<NcapBreakdown test={report} />))).toBe('指标口径待核实');
    const china = cars.flatMap(c => c.crashTests).find(t => t.agency === 'C-NCAP')!;
    const domestic = render(<NcapBreakdown test={china} />);
    expect(domestic).not.toContain('儿童');
    expect(domestic.match(/综合得分率/g)).toHaveLength(1);
  });

  it('IIHS 与欧规共用声明，缺链与缺注不借其他报告', () => {
    const car = find('tesla-model-y-2024');
    const test = car.crashTests.find(t => t.agency === 'IIHS')!;
    expect(drawer(car, test)).toContain('查看 IIHS 官方报告');
    expect(drawer(car, test)).toContain(test.domesticDiffNote);
    const missing = { ...test, domesticDiffNote: '', reportUrl: null };
    expect(render(<OverseasNotice test={missing} car={car} />)).toContain('差异资料待补');
    expect(text(render(<OfficialLink test={missing} />))).toBe('本报告链接待核实');
    const html = drawer(car);
    expect(new Set(html.match(/data-testid="agency-tab-[^"]+"/g)).size).toBe(4);
  });
});

describe('筛选和 PK', () => {
  it('折叠缺项提供独立计数与入口，含多标签 AND', () => {
    const filters = { ...DEFAULT_FILTERS, safetyTags: ['standard-aeb', 'standard-curtain-airbag'] as CarModel['safetyTags'] };
    const html = render(<FilterBar filters={filters} gaps={getFilterGaps(cars, filters)}
      resultCount={filterAndSortCars(cars, filters).length} verifiedResultCount={3}
      totalCount={cars.length} onChange={noop} onReset={noop} onOpenDetail={noop} />);
    expect(html).toContain('按档案标签筛选');
    expect(html).toContain('当前符合 14 台｜另有 145 台');
    expect(html).toContain('查看资料不足车型');
    expect(html.match(/aria-pressed="true"/g)).toHaveLength(3);
  });

  it('五类文案均有文字与符号', () => {
    const html = render(<>
      <EvidenceBadge value={{ state: 'present', scope: 'standard', reason: '证据' }} />
      <EvidenceBadge value={{ state: 'present', scope: 'partial', reason: '高配' }} />
      <EvidenceBadge value={{ state: 'absent', reason: '明确否定' }} />
      <EvidenceBadge value={{ state: 'unknown', reason: '未记录' }} />
      <EvidenceBadge value={{ state: 'na', reason: '纯燃油车型' }} />
    </>);
    for (const label of ['✓ 已标配', '◐ 选装 / 高配', '⊖ 确认未配备', '? 待核实', '— 不适用']) {
      expect(html).toContain(label);
    }
  });

  it('52 台双零逐台渲染，不触发数量警示或裸布尔判优', () => {
    const group = cars.filter(car => car.hardware.airbags.baseCount === 0);
    expect(group).toHaveLength(52);
    for (const car of group) {
      expect(text(card(car))).toContain('气囊未知');
      expect(card(car)).not.toMatch(/气囊低配差异|全系 0 气囊/);
      const html = compare(cars[0], car);
      expect(html).not.toMatch(/>优<|非全系标配|部分配置提供/);
      expect(html).toContain('待核实（未记录）');
    }
  });

  it('完整显示低配警示，DLT 未知不造成对方获优，钢材缺值不补零', () => {
    const a = structuredClone(cars.find(c => c.hardware.seatbelts.rear.trimWarning)!);
    const b = structuredClone(a);
    b.id = 'b';
    a.hardware.seatbelts.front.dlt = 'yes';
    b.hardware.seatbelts.front.dlt = 'unknown';
    a.hardware.bodyStructure.highStrengthSteelRatio = 0;
    b.hardware.bodyStructure.highStrengthSteelRatio = null;
    b.groupAdvice.consensusLevel = 'pending-review';
    const html = compare(a, b);
    expect(html).toContain(a.hardware.seatbelts.rear.trimWarning);
    expect(html).toContain('暂无比例');
    expect(html).toContain('>0%<');
    expect(html).not.toContain('>优<');
  });

  it('1021 两列保留各自差异，跨新旧规程分开，第三车缺报告不误判', () => {
    const a = find('vw-passat-2024'), b = find('vw-magotan-2024');
    const closed = compare(a, b);
    expect(closed).toContain('查看 Euro NCAP 分项');
    expect(closed).toContain('同一海外报告');
    const primary = { ...a, crashTests: [euro(a)] };
    const html = compare(primary, b, find('xpeng-x9-2024'));
    expect(html).toContain('收起 Euro NCAP 分项');
    expect(html).toContain('同一海外报告');
    expect(html).toContain(euro(a).domesticDiffNote);
    expect(html).toContain(euro(b).domesticDiffNote);
    expect(html).toContain('规程不同');
    expect(html).toContain('撞后救援');
    expect(html).toContain('儿童乘员');
    expect(html).not.toContain('>优<');
    const unknown = { ...euro(a), protocolVersion: '未知版本' };
    expect(euroProtocol(unknown)).toBe('unknown');
    expect(compare({ ...primary, crashTests: [unknown] }, cars[0])).toContain('指标口径待核实');
  });
});

it('卡片、抽屉和 PK 同步降级，原文只读，禁止私有 URL 和 HTML 进入页面', () => {
  const car = structuredClone(cars[0]);
  car.hardware.activeSafety.aebStandard = true;
  car.safetyTags = ['standard-aeb'];
  const url = 'https://www.miit.gov.cn/synthetic/spec.pdf';
  car.referenceLinks = [{ url, label: '合成资料', type: 'official-spec' }];
  car.safetyProfile = {
    schemaVersion: 1, seriesId: 'series-a', currentVersionId: 'v-1',
    versions: { 'v-1': { market: 'CN', modelYear: 2026, generationId: 'unknown', revisionId: 'unknown',
      trims: { 't-a': '示例版' }, basisSourceIds: ['s-a'] } },
    sources: { 's-a': { kind: 'spec', locator: { page: 14, section: '合成定位' }, credit: 'official',
      ref: { type: 'link', url, linkType: 'official-spec' }, review: { status: 'pending' },
      subject: { kind: 'sale', versionId: 'v-1', scope: { kind: 'all' } } } },
    claims: { 'c-a': { target: { fieldKey: 'hardware.activeSafety.aebStandard' },
      appliesTo: { versionId: 'v-1', scope: { kind: 'all' } }, review: { status: 'pending' },
      sourceIds: ['s-a'], result: { kind: 'availability', value: 'unknown' } } },
  };
  expect(text(drawer(car))).toContain('第 14 页 · 合成定位');
  expect(drawer(car)).toContain('href="' + url + '"');
  expect(text(drawer(car))).toContain('中国大陆 · 2026 款 · 全系');
  for (const html of [card(car), drawer(car), compare(car, cars[1])]) {
    expect(text(html)).not.toContain('全系标配AEB');
    expect(text(html)).toContain('待核实');
  }
  car.safetyProfile.sources['s-a'].locator.excerpt = '<script>private-secret</script>';
  expect(drawer(car)).not.toContain('private-secret');
  for (const unsafe of ['https://localhost/a', 'https://www.miit.gov.cn/a?token=private', 'file:///secret']) {
    car.referenceLinks[0].url = unsafe;
    Object.assign(car.safetyProfile.sources['s-a'].ref, { url: unsafe });
    expect(drawer(car)).not.toContain(unsafe);
  }
});

it('抽屉按选中报告读取来源，不借同机构另一份报告的页码', () => {
  const car = structuredClone(cars[0]);
  const url = 'https://www.miit.gov.cn/synthetic/spec.pdf';
  car.referenceLinks = [{ url, label: '合成资料', type: 'official-spec' }];
  car.safetyProfile = {
    schemaVersion: 1, seriesId: 'series-a', currentVersionId: 'v-1',
    versions: { 'v-1': { market: 'CN', modelYear: 2026, generationId: 'unknown', revisionId: 'unknown',
      trims: { 't-a': '示例版' }, basisSourceIds: ['s-a'] } },
    sources: { 's-a': { kind: 'spec', locator: { page: 14, section: '合成定位' }, credit: 'official',
      ref: { type: 'link', url, linkType: 'official-spec' }, review: { status: 'pending' },
      subject: { kind: 'sale', versionId: 'v-1', scope: { kind: 'all' } } } },
    claims: { 'c-a': { target: { fieldKey: 'hardware.activeSafety.aebStandard' },
      appliesTo: { versionId: 'v-1', scope: { kind: 'all' } }, review: { status: 'pending' },
      sourceIds: ['s-a'], result: { kind: 'availability', value: 'unknown' } } },
  };
  car.crashTests = [];
  car.safetyProfile.reports = {};
  for (const n of [42, 43]) {
    const reportKey = 'C-IASI:' + n;
    car.crashTests.push({
      agency: 'C-IASI', protocolVersion: '合成规程', testedTrim: '合成版', testYear: 2025,
      reportUrl: 'https://www.ciasi.org.cn/products/show-' + n + '.html',
    });
    car.safetyProfile.sources['s-' + n] = {
      kind: 'crash', ref: { type: 'report', reportKey }, credit: 'agency',
      subject: { kind: 'sample', reportKey }, review: { status: 'pending' }, locator: { page: n },
    };
    car.safetyProfile.reports['r-' + n] = {
      reportKey, testMarket: 'CN', sampleModelYear: 2025, sampleTrim: '样车' + n,
      comparedTo: { versionId: 'v-1', scope: { kind: 'all' } }, relation: 'unknown',
      comparedFields: [], sourceIds: ['s-' + n],
    };
  }
  car.crashTests.reverse();
  const html = text(drawer(car, car.crashTests[0]));
  expect(html).toContain('第 43 页');
  expect(html).not.toContain('第 42 页');
});
