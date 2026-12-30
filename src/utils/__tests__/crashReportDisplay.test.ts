import { describe, expect, it } from 'vitest';
import { cars, originalCars } from './catalogCohort';
import type { CarModel, CrashTestRecord } from '../../types/car';
import { getCiasiCrashTest, getPrimaryCrashTest, getSortedCrashTests } from '../carFilters';
import { comparableGradeIds, comparisonReport, euroProtocol, officialReport } from '../crashReportDisplay';

const all = cars.flatMap(car => car.crashTests);
const original = originalCars.flatMap(car => car.crashTests);
const euros = original.filter(t => t.agency === 'Euro-NCAP');

describe('E1–E4 机构、规程与报告身份', () => {
  it('原序首条中保研对标与最新主成绩独立，同年稳定，无原地排序', () => {
    const find = (agency: CrashTestRecord['agency']) => all.find(t => t.agency === agency)!;
    const old = { ...find('C-IASI'), testYear: 2020 };
    const recent = { ...old, testYear: 2025 };
    const car = { ...cars[0], crashTests: [find('Euro-NCAP'), find('IIHS'), find('C-NCAP'), old, recent, { ...recent }] };
    Object.freeze(car.crashTests);
    expect(getSortedCrashTests(car).map(t => t.agency)).toEqual([
      'C-IASI', 'C-IASI', 'C-IASI', 'C-NCAP', 'IIHS', 'Euro-NCAP',
    ]);
    expect(getPrimaryCrashTest(car)).toBe(recent);
    expect(getCiasiCrashTest(car)).toBe(old);
    expect(comparisonReport(car)).toBe(old);
    expect(getPrimaryCrashTest({ ...car, crashTests: car.crashTests.slice(0, 2) })?.agency).toBe('IIHS');
    expect(getPrimaryCrashTest({ ...car, crashTests: [] })).toBeNull();
    for (const item of cars) {
      const before = [...item.crashTests];
      expect(getPrimaryCrashTest(item)).toBe(before[0] ?? null);
      expect(comparisonReport(item)).toBe(before[0] ?? null);
      expect(item.crashTests).toEqual(before);
    }
  });

  it('传统 32 份，发布年不替代规程，缺儿童也不补综合', () => {
    expect(euros.filter(t => euroProtocol(t) === 'traditional')).toHaveLength(32);
    const test = structuredClone(euros[0]);
    test.testYear = 2026;
    delete test.ncapScores!.childOccupantRate;
    expect(euroProtocol(test)).toBe('traditional');
    expect(euroProtocol({ ...test, testYear: 2027 })).toBe('traditional');
    test.protocolVersion = '其他规程';
    expect(euroProtocol(test)).toBe('unknown');
  });

  it('新四维保留历史两份，全量要求原注与字段吻合，缺注、冲突、未来版本均降级', () => {
    const modern = all.filter(t => euroProtocol(t) === 'new');
    expect(modern.filter(t => euros.includes(t)).map(t => officialReport(t)?.key))
      .toEqual(['Euro-NCAP:1231', 'Euro-NCAP:1268']);
    for (const test of modern) {
      expect(euroProtocol({ ...test, testYear: 2027 })).toBe('new');
      expect(test.ncapScores?.overallRate).toBeUndefined();
      expect(test.ncapScores?.childOccupantRate).toBeUndefined();
      expect(euroProtocol({ ...test, details: {} })).toBe('unknown');
      expect(euroProtocol({ ...test, details: { additionalNotes: '2026 新四维规程' } })).toBe('unknown');
      expect(euroProtocol({ ...test, protocolVersion: '2027版欧规五星规程' })).toBe('unknown');
      for (const field of ['childOccupantRate', 'overallRate']) {
        expect(euroProtocol({ ...test, ncapScores: { ...test.ncapScores!, [field]: 0 } })).toBe('unknown');
      }
    }
  });

  it('历史 236 个地址、235 个独立身份，全量保留原始转义且仅共享欧规 1021', () => {
    expect(original).toHaveLength(236);
    for (const test of all) {
      expect(officialReport(test)?.key).toBeTruthy();
      expect(officialReport(test)?.url).toBe(test.reportUrl);
      if (test.agency === 'Euro-NCAP') expect(euroProtocol(test)).not.toBe('unknown');
    }
    expect(new Set(original.map(t => officialReport(t)?.key)).size).toBe(235);
    expect(new Set(all.map(t => officialReport(t)?.key)).size).toBe(all.length - 1);
    expect(euros.filter(t => officialReport(t)?.key === 'Euro-NCAP:1021')).toHaveLength(2);
    expect(euros.some(t => officialReport(t)?.url.includes('%23'))).toBe(true);
    expect(euros.some(t => officialReport(t)?.url.includes('+'))).toBe(true);
  });

  it('拒绝首页、错机构、伪主机、端口、跳转、保留字节与异常路径', () => {
    const base = 'https://www.euroncap.com';
    const path = '/assessments/one/two/12/';
    for (const reportUrl of [null, undefined, base, base + '/', 'http://www.euroncap.com' + path,
      'https://x@www.euroncap.com' + path, base + '.example' + path, base + ':443' + path,
      base + path + '?x', base + path + '#', base + path + '\n', base + path.replace('one', '%2e.'),
      base + path.replace('one', 'a%2fb'), all.find(t => t.agency === 'IIHS')!.reportUrl]) {
      expect(officialReport({ ...euros[0], reportUrl })).toBeNull();
    }
    expect(officialReport({ ...euros[0], reportUrl: base + path.replace('one', '%61') })?.key).toBe('Euro-NCAP:12');
  });
});

describe('P2 整行同口径', () => {
  const make = (id: string, best = false): CarModel => ({
    ...cars[0], id, verificationStatus: 'community-verified', dataSourceType: 'official-tested',
    crashTests: [{
      agency: 'C-IASI', protocolVersion: '合成规程', testedTrim: '合成版', testYear: 2025,
      reportUrl: 'https://www.ciasi.org.cn/products/show-' + id + '.html',
      details: { sideImpact: best ? 'G+' : 'A' },
    }],
  });
  const a = make('1', true), b = make('2');
  const best = (...group: CarModel[]) =>
    [...comparableGradeIds(group, 'C-IASI', t => t.details?.sideImpact)];

  it('明确差异、同分和局部并列', () => {
    expect(best(a, b)).toEqual(['1']);
    expect(best(a, make('3', true))).toEqual([]);
    expect(best(a, b, make('3', true))).toEqual(['1', '3']);
  });

  it('扩展关联解析失败时不产生替代赢家', () => {
    const invalid = Object.assign(structuredClone(a), { safetyProfile: { schemaVersion: 2 } });
    expect(best(invalid, b)).toEqual([]);
  });

  it('第三车任一条件不符时不跳过该列判优', () => {
    const third = make('3');
    for (const patch of [
      { testYear: 2024 }, { protocolVersion: '另一规程' }, { agency: 'IIHS' as const },
      { details: {} }, { details: { sideImpact: 'N/A' as const } }, { trimWarning: '有版本差异' },
      { reportUrl: a.crashTests[0].reportUrl }, { testedTrim: '' },
    ]) {
      expect(best(a, b, { ...third, crashTests: [{ ...third.crashTests[0], ...patch }] })).toEqual([]);
    }
    expect(best(a, b, { ...third, crashTests: [] })).toEqual([]);
    expect(best(a, { ...b, verificationStatus: 'unverified' })).toEqual([]);
    expect(best(a, { ...b, dataSourceType: 'trim-inferred' })).toEqual([]);
  });
});
