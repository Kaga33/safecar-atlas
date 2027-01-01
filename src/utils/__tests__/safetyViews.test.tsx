import { act, Children, isValidElement, type ReactNode } from 'react';
import { renderToStaticMarkup as render } from 'react-dom/server';
import { describe, expect, it, vi } from 'vitest';
import { cars, originalCars } from './catalogCohort';
import { FakeEvent, installFakeDom } from '../../workbench/__tests__/domTestHarness';
import { GENERAL_PRETENSIONER, type CarModel, type CrashTestRecord } from '../../types/car';
import { CarCard, CarSummary } from '../../components/CarCard';
import { CarDetailDrawer } from '../../components/CarDetailDrawer';
import { CompareModal } from '../../components/CompareModal';
import { FilterBar } from '../../components/FilterBar';
import { NcapBreakdown, OfficialLink, OverseasNotice, Stars } from '../../components/OverseasNotice';
import { EvidenceBadge } from '../../components/SafetyMetaBadges';
import { DEFAULT_FILTERS, energyDisplay, filterAndSortCars, getFilterGaps, getPrimaryCrashTest } from '../carFilters';
import { euroProtocol } from '../crashReportDisplay';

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

describe('核验与选购建议分开', () => {
  it('同源手册或图注明确限版本时保留原文，明确标出旧档说法', () => {
    const car = structuredClone(find('geely-preface-2025'));
    car.id = 'older-belt-claim';
    const note = '全系标配后排预紧限力安全带。';
    car.groupAdvice.oneLiner = note;
    car.hardware.seatbelts.rear = { type: '火药预紧限力', dlt: 'unknown', note };
    car.evidenceImages = [{
      category: 'seatbelt', url: '/example.webp', caption: '后排外侧带星号，仅适用于部分车型。',
    }];
    for (const view of [card(car), drawer(car), compare(car, find('geely-preface-2025'))]) {
      expect(text(view)).toContain('原档说法（后排预紧适用版本待核实）· ' + note);
      expect(text(view)).toContain('资料有分歧，适用版本待核实');
    }
    expect(text(drawer(car))).not.toContain('后排预紧安全带');
    expect(car.groupAdvice.oneLiner).toBe(note);
  });

  it('后排适用版本不明时，卡片、抽屉与对比标出范围，详情撤下肯定徽章', () => {
    const car = structuredClone(find('toyota-corolla-l-18-hev'));
    car.id = 'sample-limited-belt';
    car.verificationStatus = 'community-verified';
    car.safetyTags = ['rear-pretensioner'];
    car.hardware.seatbelts.rear = {
      type: '火药预紧限力', dlt: 'unknown',
      trimWarning: '后排外侧自动张紧器仅部分车型配备。', note: '中座与限力待核实。',
    };
    for (const view of [card(car), drawer(car), compare(car, find('geely-preface-2025'))]) {
      expect(text(view)).toContain('适用版本待核实');
      expect(text(view)).toContain('后排外侧自动张紧器仅部分车型配备。');
      expect(text(view)).not.toContain('安全带低配差异：后排外侧');
    }
    expect(text(drawer(car))).not.toContain('后排预紧安全带');
    expect(text(drawer(car))).toContain('中座与限力待核实');
    expect(text(drawer(find('geely-preface-2025')))).toContain('后排预紧安全带');
  });

  it('通用预紧限力保留原厂说明、座位范围与未知动态锁舌，未细分的机构不判优', () => {
    const car = structuredClone(find('toyota-corolla-l-18-hev'));
    car.id = 'example-general-belt';
    car.verificationStatus = 'community-verified';
    car.verifiedAt = '2026-12-21';
    car.groupAdvice.consensusLevel = 'unrated';
    car.safetyTags = ['rear-pretensioner'];
    const { front, rear } = car.hardware.seatbelts;
    front.type = rear.type = GENERAL_PRETENSIONER;
    const peer = structuredClone(car);
    peer.id = 'example-other-belt';
    peer.hardware.seatbelts = {
      front: { type: '火药双预紧限力', dlt: 'yes' },
      rear: { type: '普通锁止式', dlt: 'no' },
    };
    peer.safetyTags = [];
    const pk = compare(car, peer);
    for (const html of [card(car), drawer(car), pk]) {
      const words = text(html);
      expect(words.split(GENERAL_PRETENSIONER)).toHaveLength(3);
      expect(words).toContain('动态锁舌（DLT）待核实');
      expect(words).toContain(rear.note);
      expect(words).not.toMatch(/中间座位也有|全排预紧/);
    }
    expect(text(drawer(car))).toContain(front.note);
    expect(text(card(car))).not.toMatch(/火药|电机|单预紧|双预紧/);
    for (const label of ['前排安全带', '后排安全带', '前排 DLT', '后排 DLT']) {
      expect(pk.split(label + '</th>')[1].split('</tr>')[0]).not.toContain('>优<');
    }
    delete rear.note;
    for (const html of [card(car), drawer(car), compare(car, peer)]) {
      expect(text(html)).toContain('适用座位另核');
    }
    expect(text(compare(car, peer))).not.toContain('通常指左右外侧');
  });

  it('未评级、无报告的已核验车型正常进入列表，后排无预紧标签也保留适用座位', async () => {
    const sample = structuredClone(find('haval-big-dog-2026'));
    expect(sample.crashTests).toHaveLength(0);
    expect(sample.safetyTags).not.toContain('rear-pretensioner');
    const rear = sample.hardware.seatbelts.rear;
    expect(rear.note).toContain('后排中座');
    const content = text(card(sample));
    expect(content).toContain('后排安全带 · ' + rear.type);
    expect(content.split(rear.note!)).toHaveLength(2);
    sample.id = 'sample-maintainer';
    sample.model = '合成无报告车型';
    sample.verificationSource = 'maintainer-verified';
    sample.groupAdvice.consensusLevel = 'unrated';
    const pending = find('toyota-corolla-l-18-hev');
    vi.doMock('virtual:active-catalog', () => ({
      default: { cars: [pending, sample], version: 'test', disclaimer: '' }, sharedPhotos: new Set(),
    }));
    try {
      const { App } = await import('../../App');
      const home = render(<App />);
      expect(home).toContain('toggle-compare-' + sample.id);
      expect(home).not.toContain('toggle-compare-' + pending.id);
      expect(text(home)).toContain('资料已核验');
      expect(text(home)).toContain('已核验车型共 1 台 · 另有 1 台待核验车型已折叠');
      expect(text(home)).not.toMatch(/群友核验|未评级/);
      expect(text(home)).toContain('全库 2 台 · 0 台有碰撞报告');
      const result = text(render(<App initialQuery="资料待核验" />));
      expect(result).toContain('展开待核验车型（1 台）');
      expect(result).toContain('暂未收录对应碰撞成绩');
      expect(result).not.toContain('均有碰撞报告');
      expect(text(card(pending))).toContain('待复核原注 · ' + pending.hardware.seatbelts.rear.note);
    } finally {
      vi.doUnmock('virtual:active-catalog');
    }
  });

  it('后排适用座位有备注时就近解释不判优，范围明确时保留安全带和 DLT 各自的比较', () => {
    const left = structuredClone(find('haval-big-dog-2026'));
    const right = structuredClone(left);
    right.id = 'sample-peer';
    left.hardware.seatbelts.rear = { type: '火药预紧限力', dlt: 'yes', note: '仅左右外侧座位' };
    right.hardware.seatbelts.rear = { type: '普通锁止式', dlt: 'no' };
    const row = (html: string, label: string) => html.split(label + '</th>')[1].split('</tr>')[0];
    const scoped = compare(left, right);
    expect(text(scoped)).toContain('后排预紧通常指左右外侧，中间座看各车说明。');
    expect(text(scoped)).toContain('安全带和动态锁舌（DLT）暂不判优。后排安全带');
    delete left.hardware.seatbelts.rear.note;
    const clear = compare(left, right);
    expect(text(clear)).not.toContain('座位范围可能不同');
    for (const label of ['后排安全带', '后排 DLT']) {
      expect(row(scoped, label)).not.toContain('>优<');
      expect(row(clear, label)).toContain('>优<');
    }
  });

  it('历史推荐等级和未评级共用相同界面，保留原建议、价格条件与警示', () => {
    const sample = structuredClone(cars.find(c => c.verificationStatus === 'community-verified' &&
      c.groupAdvice.pitfalls.length && c.price.quotes?.length)!);
    const peer = find('vw-lavida-pro-2026');
    sample.id = 'sample-advice';
    const renderViews = () => [card(sample), drawer(sample), compare(sample, peer)];
    const original = renderViews();
    for (const level of ['warning', 'benchmark', 'caution-low-trim', 'reliable', 'unrated'] as const) {
      sample.groupAdvice.consensusLevel = level;
      expect(renderViews()).toEqual(original);
    }
    for (const [i, view] of original.entries()) {
      const content = text(view);
      expect(content).not.toMatch(/安全标杆|稳妥推荐|慎选低配|避坑预警|群内共识|未评级/);
      expect(content.match(/资料已核验/g)).toHaveLength(i === 2 ? 2 : 1);
      expect(view).toContain(sample.verifiedAt);
      if (i !== 2) expect(content).toContain(sample.groupAdvice.oneLiner);
      expect(content).toContain(sample.groupAdvice.recommendedTrim);
      if (i !== 0) {
        for (const detail of sample.groupAdvice.pitfalls) expect(content).toContain(detail);
      }
    }
    // 服务端首屏只渲染最新报价与明细入口，其他报价条件在浏览器展开后核对。
    expect(text(original[1])).toContain(sample.price.quotes![0].priceText);
    expect(original[1]).toContain('data-testid="toggle-price-quotes"');
    expect(text(original[1])).toContain('展开明细');
  });

  it('模拟整车通过后仍区分国内与海外、后排外侧和中间位，送测零值与布尔占位均不外推', () => {
    const sample = structuredClone(find('toyota-rav4-gen6-20'));
    sample.id = 'sample-domestic-two-trims';
    sample.model = '合成车型';
    sample.verificationStatus = 'community-verified';
    sample.verifiedAt = '2026-01-02';
    sample.groupAdvice.consensusLevel = 'unrated';
    sample.hardware.airbags.testedCount = 0;
    sample.hardware.airbags.rearSide = false;
    sample.hardware.seatbelts.rear.note = '仅后排左右外侧。中间位规格待核实。';
    const peer = structuredClone(sample);
    peer.id = 'sample-peer';
    peer.hardware.seatbelts.rear = { type: '普通锁止式', dlt: 'no' };
    const pk = compare(sample, peer);
    for (const view of [card(sample), drawer(sample), pk]) {
      expect(text(view)).toContain('资料已核验');
      expect(text(view)).toContain(sample.hardware.seatbelts.rear.note);
      expect(text(view)).not.toContain('确认未配备（见原注）');
      expect(text(view)).toMatch(/海外|美规/);
      expect(text(view)).toContain('未知');
      expect(text(view)).not.toMatch(/档案记录(气囊)?\s*0 个/);
    }
    for (const html of [drawer(sample), pk]) {
      expect(text(html)).toContain('后排座椅侧气囊暂无资料');
      expect(text(html)).not.toMatch(/后排座椅侧气囊(?:⊖|确认未配备|✓|已标配)/);
    }
    const rearRow = pk.split('后排安全带</th>')[1].split('</tr>')[0];
    expect(rearRow).toContain(sample.hardware.seatbelts.rear.note);
    expect(rearRow).not.toContain('>优<');
    expect(text(pk)).toContain('档案记录气囊未知未知');
  });
});

it('人工投稿无报告时保留来源，卡片、详情和对比均不推断成绩', () => {
  const car: CarModel = { ...find('buick-gl8-phev-2024'), verificationSource: 'community-submission',
    dataSourceNote: '限投稿所列配置' };
  expect(car.crashTests).toHaveLength(0);
  for (const view of [card(car), drawer(car)]) {
    expect(text(view)).toContain('人工投稿 · 暂未收录对应碰撞成绩');
    expect(text(view)).toContain('限投稿所列配置');
    expect(text(view)).toContain('待核验');
  }
  expect(compare(car, cars[0])).toContain('未收录碰撞报告');
});

describe('车型图片的适用范围', () => {
  it('原档案封面只作参考，无封面时标注通用轮廓，保留原资料来源标识', () => {
    const car = { ...find('honda-civic-2023'), id: 'example-reference' };
    const normal = card(car);
    const outline = card({ ...car, imageUrl: null });
    expect(normal).toContain('车型参考图');
    expect(normal).toContain(car.imageUrl!);
    expect(normal).not.toContain('通用轮廓示意');
    expect(outline).toContain('通用轮廓示意');
    expect(outline).not.toContain('车型参考图');
    expect(card(find('haval-big-dog-2026'))).toContain('alt="哈弗 大狗"');
    for (const id of ['haval-big-dog-2026', 'toyota-corolla-l-18-hev', 'vw-lavida-xr-2023',
      'li-auto-l6-2024', 'li-auto-l9-2026', 'nio-es8-2025', 'audi-q6l-e-tron-2025']) {
      const cover = card(find(id));
      expect(cover).toContain('AI 生成示意图');
      expect(cover).toContain('/images/cars/' + id + '-illustration.webp');
      expect(cover).not.toContain('车型参考图');
    }
    for (const html of [normal, outline]) {
      expect(html).not.toMatch(/OFFICIAL|CHASSIS/);
      expect(html).toContain(car.code);
    }
  });

  it('只有对应的资料图带跨车提示，保留原图注和其他图', () => {
    const car = find('haval-big-dog-2026');
    const before = structuredClone(car);
    const chosen = car.evidenceImages![0];
    const gallery = render(<CarDetailDrawer {...props} car={car} onClose={noop} sharedPhotos={new Set([chosen.url])} />);
    expect(text(gallery)).toContain('车型资料图');
    expect(text(gallery)).toContain('共用图片也出现在其他车型档案中');
    expect(text(gallery).match(/跨车共用/g)).toHaveLength(1);
    expect(gallery.split('data-testid="evidence-thumb-1"')[0]).toContain('跨车共用');
    for (const image of car.evidenceImages!) expect(text(gallery)).toContain(image.caption);
    expect(text(drawer(car))).not.toMatch(/共用图片|跨车共用/);
    expect(car).toEqual(before);
  });
});

describe('车型核验、送测版本与筛选', () => {
  const g90 = find('maxus-g90-2024');
  const et = find('exeed-sterra-et-2024');
  const evFilters = { ...DEFAULT_FILTERS, energyTypes: [g90.energyType] };
  const mixed = ['leapmotor-c16-2024', 'aito-m9-2024', 'shangjie-h5-2025', 'aito-m7-2022'];

  it('国内送测动力冲突只提示核对，不改档案、不算纯电或推断成混动', () => {
    const before = structuredClone(g90);
    expect(g90.energyType).toBe('ev');
    expect(energyDisplay(g90)).toMatchObject({ conflict: true, label: '动力待核实' });
    for (const view of [card(g90), drawer(g90), compare(g90, et)]) {
      expect(text(view)).toContain('动力待核实');
      expect(text(view)).toContain('C-NCAP 送测配置写有 2.0T');
    }
    expect(filterAndSortCars([g90, et], evFilters)).toEqual([et]);
    expect(getFilterGaps([g90, et], evFilters)).toEqual([{ car: g90, reasons: ['动力待核实'] }]);
    for (const other of ['ice', 'hybrid'] as const) {
      const filters = { ...DEFAULT_FILTERS, energyTypes: [other] };
      expect(filterAndSortCars([g90], filters)).toHaveLength(0);
      expect(getFilterGaps([g90], filters)).toHaveLength(0);
    }
    for (const query of ['G90', '2.0T', '动力待核实']) {
      expect(filterAndSortCars([g90], { ...DEFAULT_FILTERS, query })).toEqual([g90]);
    }
    expect(filterAndSortCars([g90], { ...DEFAULT_FILTERS, query: '纯电' })).toHaveLength(0);
    expect(g90).toEqual(before);
  });

  it('动力缺口保留筛选范围，其他明确不满足的条件仍排除', () => {
    const filters = { ...evFilters, query: 'G90' };
    const html = render(<FilterBar filters={filters} gaps={getFilterGaps([g90, et], filters)}
      resultCount={0} verifiedResultCount={0} reportResultCount={0} onChange={noop} onReset={noop} onOpenDetail={noop} />);
    expect(text(html)).toContain('当前符合 0 台｜另有 1 台');
    expect(text(html)).toContain('大通 G90动力待核实');
    expect(getFilterGaps([g90], { ...filters, query: '其他车型' })).toHaveLength(0);
    expect(getFilterGaps([g90], { ...filters, priceRange: 'under-10' })).toHaveLength(0);
    expect(getFilterGaps([g90], { ...filters, bodyTypes: ['sedan'] })).toHaveLength(0);
  });

  it('混动档案提示纯电送测范围，保留原有分类和报告', () => {
    const group = mixed.map(find);
    for (const car of group) {
      const report = car.crashTests.find(t => t.testedTrim.includes('纯电'))!;
      const note = report.agency + ' 报告含纯电版，成绩不能直接套用到混动版。';
      expect(energyDisplay(car)).toEqual({ label: '混动', conflict: false, note });
      for (const view of [card(car), drawer(car, report), compare(car, g90)]) {
        expect(text(view)).toContain(note);
      }
    }
    const filters = { ...DEFAULT_FILTERS, energyTypes: [group[0].energyType] };
    expect(filterAndSortCars(group, filters)).toHaveLength(4);
    expect(getFilterGaps(group, filters)).toHaveLength(0);
  });

  it('不按车名子串、海外车型、推演、无效链接或续航描述判断动力', () => {
    const test = g90.crashTests[0];
    for (const car of [
      { ...g90, model: 'G9 2.0T', crashTests: [] },
      { ...g90, crashTests: [{ ...euro(et), testedTrim: '2.0T' }] },
      { ...g90, crashTests: [{ ...test, reportUrl: null }] },
      { ...g90, crashTests: [{ ...test, testedTrim: 'G9X2.0T 纯电版' }] },
      { ...g90, dataSourceType: 'trim-inferred' as const },
      { ...g90, verificationStatus: 'community-verified' as const },
      { ...g90, energyType: 'hybrid' as const, crashTests: [{ ...test, testedTrim: '纯电续航 200km' }] },
    ]) {
      expect(energyDisplay(car).note).toBeNull();
    }
  });

  it('分项名称依据中汽测评规程，不能按测评年份猜测', () => {
    const sample = g90.crashTests[0];
    expect(sample.testYear).toBe(2024);
    expect(sample.protocolVersion).toBe('2021版规程');
    const display = (test: CrashTestRecord) => text(render(<NcapBreakdown test={test} />));
    expect(display(sample)).toContain('行人保护');
    expect(display({ ...sample, protocolVersion: '2024版规程' })).toContain('弱势道路使用者（VRU）');
    expect(display({ ...sample, protocolVersion: '待定' })).toContain('行人或 VRU（待核实）');
    expect(text(drawer(et))).toContain('弱势道路使用者（VRU）');
    expect(text(compare(g90, et))).toContain('行人保护');
  });

  it.each([9, 10])('待核验最低配气囊为 %i 个时，数值和原注均带复核提示', baseCount => {
    const car = structuredClone(find('vw-passat-2024'));
    car.id = 'example-pending-airbags';
    car.verificationStatus = 'unverified';
    delete car.verifiedAt;
    car.groupAdvice.consensusLevel = 'pending-review';
    // 用同一送测数量覆盖最低配与送测版配置不同、相同两种情况。
    car.hardware.airbags = {
      ...car.hardware.airbags, baseCount, testedCount: 10, note: '购车前核对具体版本的气囊配置。',
    };
    for (const view of [card(car), drawer(car), compare(car, et)]) {
      const words = text(view);
      expect(words).toContain(`${baseCount} 个（待核实）`);
      expect(words).toContain('待复核原注 · ' + car.hardware.airbags.note);
    }
  });

  it('气囊未记录保持未知，已核验车型不显示待复核原注', () => {
    expect(text(card(g90))).toContain('气囊未知');
    expect(text(drawer(cars[0]))).not.toContain('待复核原注');
  });

  it('核验与待核验各报各的数量，保留筛选命中总数', () => {
    const html = render(<FilterBar filters={DEFAULT_FILTERS} gaps={[]}
      resultCount={7} verifiedResultCount={2} reportResultCount={4} onChange={noop} onReset={noop} onOpenDetail={noop} />);
    expect(text(html)).toContain('共 7 台 · 4 台有碰撞报告');
    expect(text(html)).toContain('资料已核验 2 台 · 待核验 5 台');
  });
});

describe('卡片到抽屉', () => {
  it('原 31 台及新增车型的欧规入口只传临时报告，常规详情仍用首选', () => {
    const group = cars.filter(c => euro(c) && euro(c) !== getPrimaryCrashTest(c));
    expect(group.filter(c => originalCars.includes(c))).toHaveLength(31);
    for (const car of group) {
      const open = vi.fn();
      const actions = buttons(CarCard({ ...props, car, onOpenDetail: open }));
      const click = (match: string) => actions.find(b => render(<>{b.children}</>).includes(match))!.onClick();
      click('含 Euro NCAP 海外测试');
      expect(open).toHaveBeenLastCalledWith(car, euro(car));
      click('碰撞细项与避坑');
      expect(open).toHaveBeenLastCalledWith(car);
      expect(card(car)).toContain('查看 ' + car.crashTests.length + ' 份报告');
    }
    expect(card(find('tesla-model-y-2024'))).toContain('查看 4 份报告');
  });

  it('3 台仅欧规卡保留实测版、警示、星级与儿童等四格', () => {
    const group = originalCars.filter(car => getPrimaryCrashTest(car)?.agency === 'Euro-NCAP');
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

  it('所有新规只展原注一次，无综合或旧分项，切车回到各自主报告', () => {
    const modern = cars.filter(c => euro(c) && euroProtocol(euro(c)) === 'new');
    expect(modern).toEqual(expect.arrayContaining([find('xpeng-x9-2024'), find('bmw-x5-2022')]));
    for (const car of modern) {
      const report = euro(car);
      const html = drawer(car, report);
      expect(html).toContain('新规四项 · 档案原注');
      expect(html.split(report.details!.additionalNotes!)).toHaveLength(2);
      expect(html).not.toMatch(/综合得分|成人乘员|儿童乘员|弱势道路使用者（VRU）/);
      expect(html.indexOf('海外版成绩')).toBeLessThan(html.indexOf('新规四项'));
      expect(html).toContain('href="' + report.reportUrl + '" target="_blank" rel="noopener noreferrer">查看 Euro NCAP 官方报告');
      if (getPrimaryCrashTest(car) !== report) expect(drawer(car)).not.toContain('新规四项 · 档案原注');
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
  it('三车对比只在横向操作结束后对齐两列，保留纵向阅读位置和浏览器快捷键', async () => {
    const dom = installFakeDom();
    const { createRoot } = await import('react-dom/client');
    const root = createRoot(dom.container as unknown as HTMLElement);
    vi.useFakeTimers();
    Object.assign(window, { setTimeout, clearTimeout });
    try {
      await act(async () => root.render(<CompareModal open cars={cars.slice(0, 3)} onClose={noop} onRemoveCar={noop} />));
      const table = Object.assign(dom.container.querySelector('table')!.parentElement!, {
        clientWidth: 320, scrollWidth: 438, scrollLeft: 0, scrollTop: 620,
      });
      const scroll = (x: number) => act(() => {
        table.scrollLeft = x;
        table.dispatchEvent(new FakeEvent('scroll'));
      });
      const key = (key: string, altKey = false) => {
        const event = Object.assign(new FakeEvent('keydown', { bubbles: true, cancelable: true }), { key, altKey });
        table.dispatchEvent(event);
        return event.defaultPrevented;
      };
      table.dispatchEvent(Object.assign(new FakeEvent('touchstart'), { touches: [{}] }));
      scroll(80);
      vi.advanceTimersByTime(500);
      expect(table.scrollLeft).toBe(80);
      table.dispatchEvent(Object.assign(new FakeEvent('touchend'), { touches: [] }));
      vi.advanceTimersByTime(500);
      expect(table.scrollLeft).toBe(118);
      for (const x of [95, 72, 49, 26]) {
        scroll(x);
        table.dispatchEvent(new FakeEvent('scrollend'));
        vi.advanceTimersByTime(35);
        expect(table.scrollLeft).toBe(x);
      }
      vi.advanceTimersByTime(500);
      expect(table.scrollLeft).toBe(0);
      expect(key('ArrowRight')).toBe(true);
      expect(table.scrollLeft).toBe(118);
      expect(key('ArrowLeft', true)).toBe(false);
      expect(table.scrollLeft).toBe(118);
      expect(key('ArrowLeft')).toBe(true);
      expect(table.scrollLeft).toBe(0);
      expect(table.scrollTop).toBe(620);
    } finally {
      await act(async () => root.unmount());
      vi.useRealTimers();
      dom.cleanup();
    }
  });

  it('卡片、详情与对比同时标出送测车指导价，保留原注和金额精度', () => {
    const sample = { ...find('vw-lavida-xr-2023'), price: {
      msrpMin: 10.999, msrpMax: 10.999,
      note: '中保研送测车型官方新车指导价（全系指导价区间及终端行情待群友补充）',
    } };
    for (const view of [card(sample), drawer(sample), compare(sample, find('toyota-camry-2024'))]) {
      expect(text(view)).toMatch(/送测车指导价\s*10\.999 万/);
      expect(text(view)).toContain(sample.price.note);
    }
  });

  it('车档的送测价格标出机构，切换主报告后仍按原注显示，不借用当前配置或价格', () => {
    // 固定只有送测价时的历史场景，补录上市价格后仍验证两份报告切换。
    const car = { ...find('onvo-l90-2026'), price: {
      msrpMin: 27.98, msrpMax: 27.98, note: '中保研送测车型官方新车指导价（全系指导价区间及终端行情待群友补充）',
    } };
    const other = car.crashTests.find(report => report.agency === 'C-NCAP')!;
    const shown = (html: string) => text(html.replace(/<(dialog|details)\b[^>]*>[\s\S]*?<\/\1>/g, ''));
    for (const html of [card(car), drawer(car), drawer(car, other), compare(car, find('nissan-sylphy-2024'))]) {
      const content = shown(html);
      expect(content).toMatch(/全系指导价\s*待补充[\s\S]*中保研送测车指导价\s*27\.98 万/);
      expect(content).not.toContain('C-NCAP送测车指导价');
    }
    const detail = shown(drawer(car, other));
    expect(detail).toContain('Pro六座版');
    expect(detail).toContain('切换报告时保持不变');
    const summary = card(car).split('class="card-price"')[1].split('</button>')[0];
    expect(summary).not.toContain('<strong>27.98');
  });

  it('仅收录送测价格时，完整区间也单列。普通指导价不声称覆盖全系', () => {
    const sample = { ...find('vw-lavida-xr-2023'), price: {
      msrpMin: 13.2108, msrpMax: 18.42, note: 'C-NCAP 送测车型官方指导价（全系区间及终端行情待群友补充）',
    } };
    const regular = { ...sample, price: { ...sample.price, note: '仅含燃油两款' } };
    const visible = (html: string) => text(html.replace(/<dialog\b[^>]*>[\s\S]*?<\/dialog>/g, ''));
    expect(visible(card(sample))).toMatch(/C-NCAP送测车指导价\s*13\.2108–18\.42 万/);
    expect(visible(card(regular))).toContain('指导价13.2108–18.42 万');
    expect(visible(card(regular))).not.toMatch(/全系指导价|送测车指导价/);
  });

  it('车友报价先显示线索日期，不把旧记录描述成当前报价', () => {
    const car = structuredClone(find('nissan-sylphy-2024'));
    car.price.quotes = [{ date: '2023-05-09', source: '车友', conditions: '当地报价', priceText: '10.9 万' }];
    const detail = text(drawer(car));
    expect(detail).toContain('车友报价线索（1 条）2023-05-09 · 10.9 万');
    expect(detail).not.toMatch(/近期群内行情线索|最新 10.9 万/);
  });

  it('卡片、详情与对比无需展开备注就能区分指导价和历史落地价', () => {
    const sample = { ...find('haval-h6-classic-2024'), price: {
      msrpMin: 12.19, msrpMax: 12.19, referenceOtdMin: 10, referenceOtdMax: 11,
      note: '9.59 万元为上市限时权益价。原视频提及的终端 9 万多、落地 10 万出头仅供历史参考。',
    } };
    for (const view of [card(sample), drawer(sample), compare(sample, find('toyota-camry-2024'))]) {
      const visible = text(view.replace(/<details\b[^>]*>[\s\S]*?<\/details>/g, ''));
      expect(visible).toContain('记录指导价');
      expect(visible).toContain('12.19 万');
      expect(visible).toMatch(/历史落地约 10–11\s万/);
      expect(text(view)).toContain(sample.price.note);
    }
  });

  it('对比的优标记跟随指导价标题，给指导价与落地价各自保留整行宽度', () => {
    const a = { ...find('vw-lavida-pro-2026'), price: {
      msrpMin: 9.97, msrpMax: 12.37, referenceOtdMin: 10.5, referenceOtdMax: 13,
    } };
    const b = { ...a, id: 'sample-price', price: { msrpMin: 14, msrpMax: 16 } };
    const row = compare(a, b).split('指导价</th>')[1].split('</tr>')[0];
    const bestCell = row.split('</td>')[0];
    expect(bestCell).toMatch(/指导价[\s\S]*>优<[\s\S]*9\.97–12\.37 万[\s\S]*落地约/);
    expect(bestCell).toContain('>10.5–13.0 万</span>');
    expect(row.match(/>优</g)).toHaveLength(1);
  });

  it('即使区间有上下限且两台车都已核验，送测车价格也不参与标优', () => {
    const a = { ...find('vw-lavida-pro-2026'), price: { msrpMin: 12, msrpMax: 14 } };
    const b = { ...a, id: 'sample-price', price: { msrpMin: 14, msrpMax: 16 } };
    const row = (car: CarModel) => compare(car, b).split('指导价</th>')[1].split('</tr>')[0];
    expect(row(a)).toContain('>优<');
    const note = 'C-NCAP 送测车型官方指导价（全系区间及终端行情待群友补充）';
    expect(row({ ...a, price: { ...a.price, note } })).not.toContain('>优<');
  });

  it('仅在预算和价格排序时说明当前结果中送测车价格的范围', () => {
    const view = (changes: Partial<typeof DEFAULT_FILTERS>, count = 2) =>
      text(render(<FilterBar filters={{ ...DEFAULT_FILTERS, ...changes }} gaps={[]} resultCount={3}
        verifiedResultCount={1} testedPriceCount={count} reportResultCount={2}
        onChange={noop} onReset={noop} onOpenDetail={noop} />));
    expect(view({})).not.toContain('送测车指导价');
    expect(view({ priceRange: '10-15' })).toContain('预算 10-15万，按已收录指导价匹配');
    expect(view({ priceRange: '10-15' })).toContain('2 台仅收录送测车指导价');
    expect(view({ priceRange: '10-15' }, 0)).not.toContain('送测车指导价');
    for (const sortBy of ['price-asc', 'price-desc'] as const) {
      expect(view({ sortBy })).toContain('2 台仅收录送测车指导价');
      expect(view({ sortBy })).toContain('指导价的下限排序');
    }
  });

  it('折叠缺项提供独立计数与入口，含多标签 AND', () => {
    const filters: typeof DEFAULT_FILTERS = { ...DEFAULT_FILTERS, safetyTags: ['standard-aeb', 'standard-curtain-airbag'] };
    const view = (pool: CarModel[]) => render(<FilterBar filters={filters} gaps={getFilterGaps(pool, filters)}
      resultCount={filterAndSortCars(pool, filters).length} verifiedResultCount={3}
      reportResultCount={filterAndSortCars(pool, filters).filter(c => c.crashTests.length > 0).length} onChange={noop} onReset={noop} onOpenDetail={noop} />);
    const html = view(originalCars);
    expect(text(view(cars))).toContain('当前符合 ' + filterAndSortCars(cars, filters).length + ' 台｜另有 ' +
      getFilterGaps(cars, filters).length + ' 台');
    expect(html).toContain('按档案标签筛选');
    expect(text(html)).toContain('当前符合 14 台｜另有 145 台');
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
    const group = cars.filter(({ hardware: { airbags } }) => airbags.baseCount === 0 && airbags.testedCount === 0);
    expect(group.filter(c => originalCars.includes(c))).toHaveLength(52);
    for (const car of group) {
      expect(text(card(car))).toContain('气囊未知');
      expect(card(car)).not.toMatch(/气囊低配差异|全系 0 气囊/);
      const html = compare(cars[0], car);
      expect(html).not.toMatch(/>优<|非全系标配|部分配置提供/);
      expect(html).toContain('暂无资料');
      const bsm = html.split('盲区预警</th>')[1].split('</tr>')[0];
      expect(bsm).toContain('暂无资料');
      expect(bsm).not.toMatch(/已标配|确认未配备|>优</);
    }
  });

  it('只有送测气囊数量时，最低配保持未知，对比不判优', () => {
    const fixture = structuredClone(cars.find(c => c.verificationStatus === 'unverified')!);
    fixture.id = 'example-tested-only';
    fixture.hardware.airbags.baseCount = 0;
    fixture.hardware.airbags.testedCount = 6;
    const group = cars.filter(({ hardware: { airbags } }) => airbags.baseCount === 0 && airbags.testedCount > 0);
    for (const car of [fixture, ...group]) {
      const count = car.hardware.airbags.testedCount;
      const summary = text(card(car));
      expect(summary).toContain('最低配气囊未知');
      expect(summary).not.toMatch(/气囊低配差异|全系 0 气囊/);
      expect(text(drawer(car))).toContain(`最低配 未知 · 档案记录 ${count} 个`);
      const html = compare(car, cars[0]);
      const row = (label: string) => html.split(label + '</th>')[1].split('</tr>')[0];
      expect(text(row('最低配气囊'))).toMatch(/^未知/);
      expect(text(row('档案记录气囊'))).toMatch(new RegExp('^' + count + ' 个'));
      expect(row('最低配气囊') + row('档案记录气囊')).not.toContain('>优<');
    }
  });

  it('完整显示低配警示，DLT 未知不造成对方获优，不再列出两个车身比例', () => {
    const a = structuredClone(cars.find(c => c.hardware.seatbelts.rear.trimWarning)!);
    const b = structuredClone(a);
    b.id = 'b';
    a.hardware.seatbelts.front.dlt = 'yes';
    b.hardware.seatbelts.front.dlt = 'unknown';
    a.hardware.bodyStructure.highStrengthSteelRatio = 0;
    b.hardware.bodyStructure.highStrengthSteelRatio = null;
    a.hardware.bodyStructure.hotFormedSteelRatio = 36.27;
    b.hardware.bodyStructure.hotFormedSteelRatio = null;
    b.groupAdvice.consensusLevel = 'pending-review';
    const html = compare(a, b);
    expect(html).toContain(a.hardware.seatbelts.rear.trimWarning);
    expect(html).not.toMatch(/>高强钢铝<|>热成型钢<|暂无比例|>0%<|>36\.27%<|>优</);
    expect(html).toContain('前防撞梁');
    expect(html).toContain('后防撞梁');
  });

  it('历史钢材标签不再生成筛选项、检索词或详情徽章，仍可检索编辑原文', () => {
    const car = structuredClone(find('haval-big-dog-2026'));
    car.safetyTags = ['high-strength-steel-80', 'standard-aeb'];
    const filter = render(<FilterBar filters={DEFAULT_FILTERS} gaps={[]} resultCount={1}
      verifiedResultCount={1} reportResultCount={1} onChange={noop} onReset={noop} onOpenDetail={noop} />);
    expect(filter).not.toContain('高强钢铝');
    expect(filter).toContain('标配 AEB（限本档）');
    expect(drawer(car)).not.toContain('高强钢铝');
    expect(filterAndSortCars([car], { ...DEFAULT_FILTERS, query: '高强钢铝' })).toEqual([]);
    expect(filterAndSortCars([car], { ...DEFAULT_FILTERS, query: '热成型门环' })).toEqual([car]);
    expect(car.safetyTags).toEqual(['high-strength-steel-80', 'standard-aeb']);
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
    expect(text(html)).not.toContain('标配 AEB（限本档）');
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
