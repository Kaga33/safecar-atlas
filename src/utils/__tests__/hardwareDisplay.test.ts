import { describe, expect, it } from 'vitest';
import { cars as catalog, originalCars as cars } from './catalogCohort';
import type { CarModel, FilterState, SafetyClaimScope, SafetyProfileV1 } from '../../types/car';
import {
  DEFAULT_FILTERS, filterAndSortCars, formatMsrp, getBestNumberIds, getBestSeatbeltIds, getFilterGaps,
} from '../carFilters';
import {
  airbagText, batteryEvidence, dltEvidence, hardwareEvidence, isTestedPrice, otdText, percentage, priceLabel,
} from '../hardwareDisplay';

const sample = () => structuredClone(cars[0]);

describe('U1–U3 档案范围与气帘', () => {
  it('不从备注、车型核验或单个真值外推全系', () => {
    const car = sample();
    car.safetyTags = ['standard-center-airbag'];
    car.hardware.airbags.center = true;
    expect(hardwareEvidence(car, 'center')).toMatchObject({ scope: 'standard' });
    car.dataSourceType = 'trim-inferred';
    expect(hardwareEvidence(car, 'center').state).toBe('unknown');
    car.dataSourceType = 'official-tested';
    car.hardware.airbags.center = false;
    expect(hardwareEvidence(car, 'center').reason).toContain('冲突');
    car.safetyTags = [];
    for (const note of ['未说明', '明确未配备', '部分配置提供']) {
      car.hardware.airbags.note = note;
      expect(hardwareEvidence(car, 'center')).toEqual({ state: 'unknown', reason: '见原注' });
    }
    car.hardware.airbags.knee = car.hardware.airbags.rearSide = car.hardware.activeSafety.l2Standard = true;
    for (const field of ['knee', 'rearSide', 'l2Standard'] as const) {
      expect(hardwareEvidence(car, field).reason).toContain('有记录 · 范围待核实');
    }
  });

  it('双零 52 台不把占位当否定，数量单边只报已知侧', () => {
    const empty = cars.filter(c => !c.hardware.airbags.baseCount && !c.hardware.airbags.testedCount);
    expect(empty).toHaveLength(52);
    for (const car of empty) {
      expect(airbagText(car)).toBe('未知');
      for (const key of ['knee', 'rearSide', 'center', 'aebStandard', 'l2Standard', 'blindSpotWarning'] as const) {
        expect(hardwareEvidence(car, key).state).toBe('unknown');
      }
    }
    const car = sample();
    car.crashTests = [];
    car.hardware.airbags.baseCount = 0;
    car.hardware.airbags.testedCount = 7;
    expect(airbagText(car)).toBe('最低配 未知 · 档案记录 7 个');
    car.hardware.airbags.baseCount = 5;
    car.hardware.airbags.testedCount = 0;
    expect(airbagText(car)).toBe('最低配 5 个 · 档案记录 未知');
  });

  it('逐项核对未标配和未确认范围的档案，不从气囊差值推断形态', () => {
    const counts = { short: 0, empty: 0, equal: 0, different: 0, verifiedUnknown: 0 };
    const pool = cars.filter(c => !c.hardware.airbags.curtainStandard ||
      (c.verificationStatus === 'community-verified' && !c.safetyTags.includes('standard-curtain-airbag')));
    // 原有分组只涵盖两个数量同时有值或同时未知的档案。单边记录仍逐车核对。
    const paired = pool.filter(({ hardware: { airbags } }) =>
      (airbags.baseCount > 0) === (airbags.testedCount > 0));
    expect(paired).toHaveLength(81);
    for (const car of pool) {
      const { curtainType, curtainStandard, baseCount, testedCount } = car.hardware.airbags;
      const evidence = hardwareEvidence(car, 'curtainStandard');
      if (curtainType === 'short') {
        expect(evidence).toMatchObject({ state: 'present', scope: 'short' });
        counts.short++;
      } else {
        // A scoped correction can change a raw flag without proving all trims.
        expect(evidence).toEqual({ state: 'unknown', reason: curtainStandard
          ? '侧气帘有记录 · 覆盖待核实' : '覆盖待核实' });
        if (car.verificationStatus === 'community-verified') {
          expect(car.safetyTags).not.toContain('standard-curtain-airbag');
          counts.verifiedUnknown++;
        } else if (!baseCount && testedCount) {
          expect(airbagText(car)).toBe(`最低配 未知 · 档案记录 ${testedCount} 个`);
        } else if (baseCount && !testedCount) {
          expect(airbagText(car)).toBe(`最低配 ${baseCount} 个（待核实） · 档案记录 未知`);
        } else {
          counts[!baseCount && !testedCount ? 'empty' : baseCount === testedCount ? 'equal' : 'different']++;
        }
      }
    }
    expect(counts).toEqual({ short: 2, empty: 52, equal: 21, different: 3, verifiedUnknown: 3 });
  });

  it('显式形态优先，解耦标配与形态且结构冲突回退未知', () => {
    const car = sample();
    const bag = car.hardware.airbags;
    const evidence = () => hardwareEvidence(car, 'curtainStandard');

    // curtainStandard=true + full (reviewed & tagged) -> standard
    bag.curtainStandard = true;
    bag.curtainType = 'full';
    expect(evidence()).toMatchObject({ state: 'present', scope: 'standard' });

    // curtainStandard=true + unknown / undefined (untagged) -> 侧气帘有记录 · 覆盖待核实
    car.safetyTags = [];
    bag.curtainType = 'unknown';
    expect(evidence()).toEqual({ state: 'unknown', reason: '侧气帘有记录 · 覆盖待核实' });
    delete bag.curtainType;
    expect(evidence()).toEqual({ state: 'unknown', reason: '侧气帘有记录 · 覆盖待核实' });

    // curtainStandard=true + short (untagged) -> present(short) 全系标配短气帘提示
    bag.curtainType = 'short';
    expect(evidence()).toEqual({ state: 'present', scope: 'short', reason: '全系标配 · 短气帘（非完整贯穿）' });
    // curtainStandard=true + short + standard-curtain-airbag tag -> conflict unknown
    car.safetyTags = ['standard-curtain-airbag'];
    expect(evidence()).toEqual({ state: 'unknown', reason: '短气帘与贯穿标配标签冲突，见原注' });
    car.safetyTags = [];

    // curtainStandard=true + none / high-trim-only -> conflict unknown
    for (const bad of ['none', 'high-trim-only'] as const) {
      bag.curtainType = bad;
      expect(evidence()).toEqual({ state: 'unknown', reason: '形态与标配记录冲突，覆盖待核实' });
    }

    // curtainStandard=false combinations
    bag.curtainStandard = false;
    bag.curtainType = 'full';
    expect(evidence()).toEqual({ state: 'unknown', reason: '形态与标配记录冲突，覆盖待核实' });
    bag.curtainType = 'short';
    expect(evidence()).toEqual({ state: 'present', scope: 'short', reason: '短气帘 · 非完整贯穿' });
    bag.curtainType = 'none';
    expect(evidence()).toEqual({ state: 'absent', reason: '档案明确记录无侧气帘' });
    bag.curtainType = 'high-trim-only';
    expect(evidence()).toEqual({ state: 'present', scope: 'partial', reason: '仅高配' });
    bag.curtainType = 'unknown';
    expect(evidence()).toEqual({ state: 'unknown', reason: '覆盖待核实' });
    car.safetyTags = ['standard-curtain-airbag'];
    expect(evidence()).toEqual({ state: 'unknown', reason: '形态与标配记录冲突，覆盖待核实' });

    // Full-lineup short curtain car (curtainStandard=true, curtainType='short') is excluded from standard-curtain-airbag filter gaps
    const shortStdCar = sample();
    shortStdCar.safetyTags = [];
    shortStdCar.hardware.airbags.curtainStandard = true;
    shortStdCar.hardware.airbags.curtainType = 'short';
    expect(
      getFilterGaps([shortStdCar], { ...DEFAULT_FILTERS, safetyTags: ['standard-curtain-airbag'] }),
    ).toEqual([]);

    // Conflicting legacy short curtain + standard-curtain-airbag tag: badge falls back to unknown AND filter excludes it
    const conflictShortCar = sample();
    conflictShortCar.safetyTags = ['standard-curtain-airbag'];
    conflictShortCar.hardware.airbags.curtainStandard = true;
    conflictShortCar.hardware.airbags.curtainType = 'short';
    expect(hardwareEvidence(conflictShortCar, 'curtainStandard')).toEqual({
      state: 'unknown',
      reason: '短气帘与贯穿标配标签冲突，见原注',
    });
    expect(
      filterAndSortCars([conflictShortCar], { ...DEFAULT_FILTERS, safetyTags: ['standard-curtain-airbag'] }),
    ).toEqual([]);
  });
});

describe('U4–U6 / P1 数值、适用性和整行判优', () => {
  it('锁舌不改变带型权重，带型未知或有差异警示时整行不可比', () => {
    const a = sample(), b = sample();
    b.id = 'b';
    const get = (c: CarModel) => c.hardware.seatbelts.rear;
    get(a).type = get(b).type = '火药预紧限力';
    get(a).dlt = 'yes';
    for (const dlt of ['yes', 'no', 'unknown'] as const) {
      get(b).dlt = dlt;
      expect(getBestSeatbeltIds([a, b], get).size).toBe(0);
    }
    expect(dltEvidence('no').state).toBe('absent');
    get(b).type = '普通锁止式';
    expect([...getBestSeatbeltIds([a, b], get)]).toEqual([a.id]);
    get(b).trimWarning = '仅高配';
    expect(getBestSeatbeltIds([a, b], get).size).toBe(0);
    get(b).trimWarning = undefined;
    get(b).type = '待核实';
    expect(getBestSeatbeltIds([a, b], get).size).toBe(0);
  });

  it('数值全同、任一缺失或非有限不判优，允许局部并列', () => {
    const group = cars.slice(0, 3);
    const winners = (values: (number | null)[]) =>
      [...getBestNumberIds(group, car => values[group.indexOf(car)])];
    for (const n of [null, NaN, Infinity]) expect(winners([0, 1, n])).toEqual([]);
    expect(winners([1, 1, 1])).toEqual([]);
    expect(winners([1, 1, 0])).toEqual(group.slice(0, 2).map(c => c.id));
  });

  it('比例零有效，盲区缺键、假、真保留不同提示', () => {
    expect(percentage(0)).toBe('0%');
    for (const v of [null, NaN, Infinity, -1, 101]) expect(percentage(v)).toBe('暂无比例');
    const car = sample();
    const read = () => hardwareEvidence(car, 'blindSpotWarning').reason;
    delete car.hardware.activeSafety.blindSpotWarning;
    expect(read()).toBe('未记录');
    car.hardware.activeSafety.blindSpotWarning = false;
    expect(read()).toBe('见原注');
    car.hardware.activeSafety.blindSpotWarning = true;
    expect(read()).toContain('有记录');
  });

  it('电池先看适用性，覆盖占位和能源冲突', () => {
    const car = sample();
    car.hardware.batterySafety = null;
    car.energyType = 'ice';
    expect(batteryEvidence(car)?.state).toBe('na');
    for (const energy of ['hybrid', 'ev'] as const) {
      car.energyType = energy;
      expect(batteryEvidence(car)?.state).toBe('unknown');
    }
    car.hardware.batterySafety = { chemistry: '未知', packProtection: '待群友补充', note: '原注' };
    expect(batteryEvidence(car)?.reason).toBe('电池资料待核实');
    car.energyType = 'ice';
    expect(batteryEvidence(car)?.reason).toContain('冲突');
  });

  it('只认明确的送测车价格原注，单价、区间和核验状态都不决定来源', () => {
    const price = { msrpMin: 11.98, msrpMax: 11.98 };
    const note = '中保研送测车（2019款 D-4T 先锋版）官方指导价 11.98 万元；全系指导价区间及终端行情待群友补充';
    expect(priceLabel({ ...price, note })).toBe('送测车指导价');
    expect(isTestedPrice({ ...price, note: note.replace('11.98', '16.98') })).toBe(false);
    for (const template of [
      '中保研送测车型官方新车指导价（全系指导价区间及终端行情待群友补充）',
      'C-NCAP 送测车型官方指导价（全系区间及终端行情待群友补充）',
    ]) {
      expect(isTestedPrice({ ...price, note: template })).toBe(true);
      expect(isTestedPrice({ ...price, msrpMax: 15, note: template })).toBe(true);
      for (const min of [0, NaN, Infinity, 19]) {
        expect(isTestedPrice({ ...price, msrpMin: min, note: template })).toBe(false);
      }
      expect(isTestedPrice({ ...price, note: '原注已撤销：' + template })).toBe(false);
    }
    expect(priceLabel({ ...price, note: '送测车指导价未披露，另有终端优惠' })).toBe('记录指导价');
    expect(priceLabel({ ...price, msrpMax: 16, note: '全系指导价，送测车另计' })).toBe('指导价');
  });

  it('万元保留到元，不把相近的两个价格显示为同一金额', () => {
    expect(formatMsrp({ msrpMin: 10.999, msrpMax: 10.999 }).rangeText).toBe('10.999');
    expect(formatMsrp({ msrpMin: 18.5288, msrpMax: 18.53 }).rangeText).toBe('18.5288–18.53');
    expect(formatMsrp({ msrpMin: 12, msrpMax: 12 }).rangeText).toBe('12.00');
  });

  it('双零、单边、记录指导价与有序有限落地价', () => {
    const price = { msrpMin: 12, msrpMax: 12 };
    expect(priceLabel(price)).toBe('记录指导价');
    expect(formatMsrp({ msrpMin: 0, msrpMax: 0 }).rangeText).toBe('待补充');
    expect(formatMsrp({ msrpMin: 0, msrpMax: 12 }).rangeText).toContain('最高');
    for (const [min, max] of [[1], [1, Infinity], [NaN, 1], [0, 2], [3, 2]]) {
      expect(otdText({ ...price, referenceOtdMin: min, referenceOtdMax: max })).toBeNull();
    }
    expect(otdText({ ...price, referenceOtdMin: 1, referenceOtdMax: 2 })).toContain('1.0–2.0');
  });

  it('落地价仅按原注的明确限定标出历史参考，不从年款、促销或其他价格推断', () => {
    const price = { msrpMin: 12.19, msrpMax: 12.19, referenceOtdMin: 10, referenceOtdMax: 11 };
    for (const note of [
      '原视频提及的终端 9 万多、落地 10 万出头仅供历史参考。',
      '落地价仅供历史参考',
    ]) {
      expect(otdText({ ...price, note })).toBe('历史落地约 10–11 万');
      expect(otdText({ ...price, note, referenceOtdMax: 0 })).toBeNull();
    }
    for (const note of [
      undefined, '2024 年上市，曾享限时权益价。', '指导价仅供历史参考。', '落地价待核实，旧补贴仅供历史参考。',
      '原注已撤销：落地价仅供历史参考。', '落地价仅供历史参考。现已更新。',
      '当前落地 10 至 11 万。落地 13 万元仅供历史参考。', '落地 13 万出头仅供历史参考。',
    ]) {
      expect(otdText({ ...price, note })).toBe('落地约 10.0–11.0 万');
    }
  });
});

describe('F1–F2 原筛选与独立资料不足集合', () => {
  it('全量车型的命中和资料不足互斥，未核验车无标配断言', () => {
    const f: FilterState = { ...DEFAULT_FILTERS, safetyTags: ['standard-aeb', 'standard-curtain-airbag'] };
    const matches = new Set(filterAndSortCars(catalog, f).map(car => car.id));
    const gaps = getFilterGaps(catalog, f);
    expect(gaps.every(g => !matches.has(g.car.id) && g.car.hardware.airbags.curtainType !== 'short')).toBe(true);
    for (const car of catalog.filter(c => c.verificationStatus === 'unverified')) {
      for (const key of ['curtainStandard', 'center', 'aebStandard'] as const)
        expect(hardwareEvidence(car, key)).not.toMatchObject({ state: 'present', scope: 'standard' });
    }
  });

  it('标签、按档案标配、关键词与报告身份分开统计', () => {
    const results = (filters: Partial<FilterState>) => filterAndSortCars(cars, { ...DEFAULT_FILTERS, ...filters });
    const filter: FilterState = { ...DEFAULT_FILTERS, safetyTags: ['standard-curtain-airbag'] };
    const tagged = catalog.filter(c => c.safetyTags.includes('standard-curtain-airbag'));
    expect(filterAndSortCars(catalog, filter).map(c => c.id).sort()).toEqual(tagged.map(c => c.id).sort());
    expect(results({ safetyTags: ['standard-aeb'] })).toHaveLength(14);
    const standard = (car: CarModel, key: 'curtainStandard' | 'aebStandard') => {
      const e = hardwareEvidence(car, key);
      return e.state === 'present' && e.scope === 'standard';
    };
    expect(cars.filter(c => standard(c, 'curtainStandard'))).toHaveLength(9);
    expect(cars.filter(c => standard(c, 'aebStandard'))).toHaveLength(3);
    const both = cars.filter(c => standard(c, 'curtainStandard') && standard(c, 'aebStandard'));
    const short = cars.filter(c => c.hardware.airbags.curtainType === 'short');
    expect([both.length, short.length, cars.length - both.length - short.length]).toEqual([3, 2, 156]);
    expect(results({ query: 'Euro-NCAP' })).toHaveLength(36);
    expect(results({ query: 'EuroNCAP' })).toHaveLength(0);
    expect(cars.filter(c => c.crashTests.some(t => t.agency === 'Euro-NCAP'))).toHaveLength(34);
    const mentioned = results({ query: 'AEB' }).filter(c => !c.safetyTags.includes('standard-aeb'));
    expect(mentioned).toHaveLength(67);
    for (const car of mentioned) {
      expect(hardwareEvidence(car, 'aebStandard').state, car.id).toBe('unknown');
    }
    expect(results({ query: 'DLT' }).filter(c => !Object.values(c.hardware.seatbelts).some(s => s.dlt === 'yes'))).toHaveLength(17);
  });

  it('撤下标配侧气帘标签后，送测数量和原注不能让待核验车型继续命中', () => {
    const filter: FilterState = { ...DEFAULT_FILTERS, safetyTags: ['standard-curtain-airbag'] };
    const car = sample();
    car.verificationStatus = 'unverified';
    delete car.verifiedAt;
    car.groupAdvice.consensusLevel = 'pending-review';
    car.safetyTags = ['standard-curtain-airbag'];
    car.hardware.airbags = {
      ...car.hardware.airbags, baseCount: 6, testedCount: 6, curtainStandard: true, curtainType: 'unknown',
    };
    expect(filterAndSortCars([car], filter)).toEqual([car]);
    expect(getFilterGaps([car], filter)).toEqual([]);
    expect(hardwareEvidence(car, 'curtainStandard').state).toBe('unknown');

    const corrected = structuredClone(car);
    corrected.safetyTags = [];
    Object.assign(corrected.hardware.airbags, {
      baseCount: 0, curtainStandard: false, note: '部分版本配备侧气帘，最低配数量待核实。',
    });
    expect(filterAndSortCars([corrected], filter)).toEqual([]);
    expect(getFilterGaps([corrected], filter)).toEqual([{ car: corrected, reasons: ['标配侧气帘 · 覆盖待核实'] }]);
    expect(hardwareEvidence(corrected, 'curtainStandard')).toEqual({ state: 'unknown', reason: '覆盖待核实' });
  });

  it('命中与缺项互斥，明确不满足优先，预算和检索限定候选池', () => {
    const filters: FilterState = { ...DEFAULT_FILTERS, safetyTags: ['standard-aeb', 'standard-curtain-airbag'] };
    const matches = filterAndSortCars(cars, filters);
    const gaps = getFilterGaps(cars, filters);
    expect(matches).toHaveLength(14);
    expect(gaps).toHaveLength(145);
    expect(new Set([...matches, ...gaps.map(g => g.car)].map(c => c.id)).size).toBe(159);
    expect(gaps.some(g => g.car.hardware.airbags.curtainType === 'short')).toBe(false);
    expect(gaps.filter(g => g.reasons.length === 2).length).toBeGreaterThan(0);
    expect(getFilterGaps(cars, DEFAULT_FILTERS)).toEqual([]);
    const budget: FilterState = { ...DEFAULT_FILTERS, priceRange: '10-15' };
    const missing = catalog.filter(c => !c.price.msrpMin && !c.price.msrpMax);
    expect(getFilterGaps(catalog, budget).map(g => g.car.id).sort()).toEqual(missing.map(c => c.id).sort());
    expect(getFilterGaps(cars, { ...filters, query: 'no-possible-match' })).toEqual([]);
    const car = sample();
    car.price = { msrpMin: 25, msrpMax: 30 };
    car.safetyTags = [];
    expect(getFilterGaps([car], { ...filters, priceRange: '10-15' })).toEqual([]);
  });

  it('补齐指导价后移出缺项，按价格区间是否与预算相交筛选', () => {
    const budget: FilterState = { ...DEFAULT_FILTERS, priceRange: '10-15' };
    const car = sample();
    car.price = { msrpMin: 0, msrpMax: 0 };
    expect(getFilterGaps([car], budget)).toEqual([{ car, reasons: ['指导价待补充'] }]);
    expect(filterAndSortCars([car], budget)).toEqual([]);
    for (const [msrpMin, msrpMax, hit] of [[9, 12, true], [12, 12, true], [15, 15, false]] as const) {
      car.price = { msrpMin, msrpMax };
      expect(getFilterGaps([car], budget)).toEqual([]);
      expect(filterAndSortCars([car], budget)).toEqual(hit ? [car] : []);
    }
  });
});

it('覆盖后丢失证据或解析失败不得回到更强的档案标配', () => {
  const car = sample();
  car.hardware.activeSafety.aebStandard = true;
  car.safetyTags = ['standard-aeb'];
  expect(hardwareEvidence(car, 'aebStandard')).toMatchObject({ scope: 'standard' });
  for (const safetyProfile of [null, {}, { schemaVersion: 2 }]) {
    Object.assign(car, { safetyProfile });
    expect(hardwareEvidence(car, 'aebStandard')).toMatchObject({ state: 'unknown' });
    expect(airbagText(car)).toBe('未知');
  }
});

describe('选装包（packageId）级短气帘适用范围匹配边界', () => {
  const checked = { status: 'checked', checkedAt: '2026-12-10' } as const;
  const url = 'https://www.miit.gov.cn/synthetic/package-spec.pdf';

  function makePackagedShortCar(
    availScope: SafetyClaimScope,
    availMode: 'package' | 'high_trim' | 'option',
    shapeScope: SafetyClaimScope,
  ): CarModel & { safetyProfile: SafetyProfileV1 } {
    const car = sample();
    car.id = 'synthetic-pkg-curtain';
    car.safetyTags = [];
    car.crashTests = [];
    car.hardware.airbags.curtainStandard = false;
    delete car.hardware.airbags.curtainType;
    car.referenceLinks = [{ url, label: '合成选装包配置表', type: 'official-spec' }];
    const safetyProfile: SafetyProfileV1 = {
      schemaVersion: 1,
      seriesId: 'series-pkg',
      currentVersionId: 'v-1',
      versions: {
        'v-1': {
          market: 'CN',
          modelYear: 2026,
          generationId: 'g-a',
          revisionId: 'rev-a',
          trims: { 't-a': '配置甲', 't-b': '配置乙' },
          packages: {
            'pkg-a': { name: '选装包 A', trimIds: ['t-b'] },
            'pkg-b': { name: '选装包 B', trimIds: ['t-b'] },
          },
          basisSourceIds: ['s-all'],
        },
      },
      sources: {
        's-all': {
          kind: 'spec',
          ref: { type: 'link', url, linkType: 'official-spec' },
          credit: 'official',
          subject: { kind: 'sale', versionId: 'v-1', scope: { kind: 'all' } },
          review: checked,
          locator: { page: 3, section: '选装包与气囊表', excerpt: '图例 ● 标配，○ 选装，— 无。侧气帘选装包说明' },
        },
      },
      claims: {
        'c-avail': {
          target: { fieldKey: 'hardware.airbags.curtainStandard' },
          appliesTo: { versionId: 'v-1', scope: availScope },
          sourceIds: ['s-all'],
          review: checked,
          result: { kind: 'availability', value: 'partial', mode: availMode },
        },
        'c-shape': {
          target: { fieldKey: 'hardware.airbags.curtainType' },
          appliesTo: { versionId: 'v-1', scope: shapeScope },
          sourceIds: ['s-all'],
          review: checked,
          result: { kind: 'shape', value: 'short' },
        },
      },
    };
    return { ...car, safetyProfile };
  }

  it('同配置同选装包（pkg-a === pkg-a）匹配短气帘且筛选缺口为 0', () => {
    const car = makePackagedShortCar(
      { kind: 'package', packageId: 'pkg-a', trimIds: ['t-b'] },
      'package',
      { kind: 'package', packageId: 'pkg-a', trimIds: ['t-b'] },
    );
    expect(hardwareEvidence(car, 'curtainStandard')).toEqual({
      state: 'present',
      scope: 'short',
      reason: '短气帘 · 非完整贯穿',
    });
    expect(getFilterGaps([car], { ...DEFAULT_FILTERS, safetyTags: ['standard-curtain-airbag'] })).toEqual([]);
  });

  it('同配置不同选装包（pkg-a vs pkg-b）不匹配，保持待核实且保留在筛选缺口中', () => {
    const car = makePackagedShortCar(
      { kind: 'package', packageId: 'pkg-b', trimIds: ['t-b'] },
      'package',
      { kind: 'package', packageId: 'pkg-a', trimIds: ['t-b'] },
    );
    expect(hardwareEvidence(car, 'curtainStandard')).toEqual({
      state: 'unknown',
      reason: '具体配置范围见字段证据',
    });
    expect(getFilterGaps([car], { ...DEFAULT_FILTERS, safetyTags: ['standard-curtain-airbag'] })).toHaveLength(1);
  });

  it('不同配置或选装包越界覆盖整配置均不匹配，保持待核实且保留在筛选缺口中', () => {
    // 选装包 A (配置乙) vs 配置甲 (specific t-a)
    const diffTrimCar = makePackagedShortCar(
      { kind: 'specific', trimIds: ['t-a'] },
      'option',
      { kind: 'package', packageId: 'pkg-a', trimIds: ['t-b'] },
    );
    expect(hardwareEvidence(diffTrimCar, 'curtainStandard')).toEqual({
      state: 'unknown',
      reason: '具体配置范围见字段证据',
    });
    expect(getFilterGaps([diffTrimCar], { ...DEFAULT_FILTERS, safetyTags: ['standard-curtain-airbag'] })).toHaveLength(1);

    // 选装包 A (配置乙) 不得越界覆盖整款配置乙 (mid_high t-b，无 packageId)
    const trimWideCar = makePackagedShortCar(
      { kind: 'mid_high', trimIds: ['t-b'] },
      'high_trim',
      { kind: 'package', packageId: 'pkg-a', trimIds: ['t-b'] },
    );
    expect(hardwareEvidence(trimWideCar, 'curtainStandard')).toEqual({
      state: 'unknown',
      reason: '具体配置范围见字段证据',
    });
    expect(getFilterGaps([trimWideCar], { ...DEFAULT_FILTERS, safetyTags: ['standard-curtain-airbag'] })).toHaveLength(1);
  });

  it('全系短气帘证据（scope: all）继续覆盖选装包级配备，显示短气帘且筛选缺口为 0', () => {
    const allShapeCar = makePackagedShortCar(
      { kind: 'package', packageId: 'pkg-a', trimIds: ['t-b'] },
      'package',
      { kind: 'all' },
    );
    expect(hardwareEvidence(allShapeCar, 'curtainStandard')).toEqual({
      state: 'present',
      scope: 'short',
      reason: '短气帘 · 非完整贯穿',
    });
    expect(getFilterGaps([allShapeCar], { ...DEFAULT_FILTERS, safetyTags: ['standard-curtain-airbag'] })).toEqual([]);
  });
});
