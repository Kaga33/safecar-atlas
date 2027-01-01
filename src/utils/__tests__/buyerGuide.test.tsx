import { renderToStaticMarkup as render } from 'react-dom/server';
import { afterEach, describe, expect, it, vi } from 'vitest';
import { SUBMISSION_FORM_URL } from '../../config/links';
import { FeedbackContact } from '../../components/FeedbackContact';
import { FilterBar } from '../../components/FilterBar';
import { GradeKey, ReadingGuide, SafetyTerms, VerificationStandards } from '../../components/ReadingGuide';
import type { CarModel, FilterTagId } from '../../types/car';
import { DEFAULT_FILTERS, filterAndSortCars, PUBLIC_TAG_LABELS, publicSafetyTags } from '../carFilters';
import { isActiveCar } from '../catalogVisibility';
import { cars } from './catalogCohort';

const noop = () => {};
const text = (html: string) => html.replace(/<[^>]*>/g, '');
const pool = cars.filter(isActiveCar);

describe('报告收录与车型资料核验分别统计', () => {
  afterEach(() => {
    vi.doUnmock('virtual:active-catalog');
    vi.resetModules();
  });

  async function pendingPage(n: number, reported: number) {
    const sample = pool.find(c => c.verificationStatus === 'unverified' && c.crashTests.length >= 2)!;
    const records: CarModel[] = Array.from({ length: n }, (_, i) => ({
      ...sample, id: 'sample-' + i, crashTests: i < reported ? sample.crashTests : [],
    }));
    vi.doMock('virtual:active-catalog', () => ({
      default: { cars: records, version: 'test', disclaimer: '' }, sharedPhotos: new Set(),
    }));
    const { App } = await import('../../App');
    return text(render(<App />));
  }

  it('一车多份报告只算一台，未展开时不渲染待核验卡片', async () => {
    const page = await pendingPage(25, 25);
    expect(page).toContain('全库 25 台 · 25 台有碰撞报告');
    expect(page).toContain('资料已核验 0 台 · 待核验 25 台');
    expect(page).toContain('找到 25 台车型，资料待核验');
    expect(page).toContain('均有碰撞报告');
    expect(page).toContain('查看前 24 台');
    expect(page).not.toContain('加入对比');
  });

  it('有报告与无报告混合时不将碰撞成绩推及所有结果', async () => {
    const page = await pendingPage(3, 1);
    expect(page).toContain('其中 1 台有碰撞报告');
    expect(page).not.toContain('均有碰撞报告');
    expect(page).toContain('展开待核验车型（3 台）');
  });
});

describe('新手阅读入口', () => {
  it('核验入口随桌面和手机计数显示，页尾使用同一份说明和原问卷', () => {
    const filters = render(<FilterBar filters={DEFAULT_FILTERS} resultCount={7} verifiedResultCount={2}
      reportResultCount={6} gaps={[]} onOpenDetail={noop} onChange={noop} onReset={noop} onBrowseVersions={noop} />);
    expect(filters).toContain('aria-label="查送测记录"');
    expect(text(filters).match(/核验说明/g)).toHaveLength(2);
    expect(text(render(<FeedbackContact />))).toContain('关于图鉴与核验标准');
    expect(text(render(<FeedbackContact car={pool[0]} />))).not.toContain('关于图鉴与核验标准');
    const guide = render(<VerificationStandards />);
    expect(guide).toContain('href="' + SUBMISSION_FORM_URL + '"');
    for (const term of ['国内年款', '最低配气囊数量', '前后排安全带', '核验月份', '待核实', '有碰撞报告', '匿名']) {
      expect(text(guide)).toContain(term);
    }
    expect(text(filters)).not.toContain('核验月份');
  });

  it('点击术语才渲染图例与释义，避免将通用说明混进单车事实', () => {
    const trigger = render(<ReadingGuide />);
    expect(trigger).toContain('术语说明');
    expect(trigger).not.toContain('预紧限力安全带');
    const legend = text(render(<GradeKey />));
    for (const label of ['G+优秀+', 'G优秀', 'A良好', 'M一般', 'P较差', '未测']) expect(legend).toContain(label);
    const terms = text(render(<SafetyTerms />));
    for (const term of ['低速耐撞与维修', '车内乘员', '双预紧', '动态锁舌', '中置气囊', '自动紧急制动']) {
      expect(terms).toContain(term);
    }
  });

  it('筛选时直接解释三项范围和一致性边界，结果标签与筛选保留原规则', () => {
    const tags: FilterTagId[] = ['ciasi-core-all-g', 'ciasi-all-g-plus', 'safety-parity'];
    for (const tag of tags) {
      const filters = { ...DEFAULT_FILTERS, safetyTags: [tag] };
      const results = filterAndSortCars(pool, filters);
      expect(results).toHaveLength(pool.filter(car => publicSafetyTags(car).includes(tag)).length);
      const html = render(<FilterBar filters={filters} resultCount={results.length}
        verifiedResultCount={results.filter(c => c.verificationStatus === 'community-verified').length}
        reportResultCount={results.filter(c => c.crashTests.length > 0).length}
        gaps={[]} onOpenDetail={noop} onChange={noop} onReset={noop} />);
      expect(html).toContain(PUBLIC_TAG_LABELS[tag]);
      expect(html).toContain(tag === 'safety-parity' ? '仅限档案原注' : '低速耐撞与维修单独评级');
      expect(html).not.toContain('全系安全平权');
    }
  });
});
