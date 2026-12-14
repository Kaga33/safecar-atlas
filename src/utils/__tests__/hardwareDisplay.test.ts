import { describe, expect, it } from 'vitest';
import raw from '../../data/cars.json';
import type { CarCatalogData, CarModel, FilterState } from '../../types/car';
import {
  DEFAULT_FILTERS, filterAndSortCars, formatMsrp, getBestNumberIds, getBestSeatbeltIds, getFilterGaps,
} from '../carFilters';
import {
  airbagText, batteryEvidence, dltEvidence, hardwareEvidence, otdText, percentage, priceLabel,
} from '../hardwareDisplay';

const { cars } = raw as CarCatalogData;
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

  it('81 台 false 分成 52 双零、2 短、6 有差及 21 等量', () => {
    const counts = { short: 0, empty: 0, equal: 0, different: 0 };
    const pool = cars.filter(c => !c.hardware.airbags.curtainStandard);
    expect(pool).toHaveLength(81);
    for (const car of pool) {
      const { curtainType, baseCount, testedCount } = car.hardware.airbags;
      const evidence = hardwareEvidence(car, 'curtainStandard');
      if (curtainType === 'short') {
        expect(evidence).toMatchObject({ state: 'present', scope: 'short' });
        counts.short++;
      } else {
        expect(evidence).toEqual({ state: 'unknown', reason: '覆盖待核实' });
        counts[!baseCount && !testedCount ? 'empty' : baseCount === testedCount ? 'equal' : 'different']++;
      }
    }
    expect(counts).toEqual({ short: 2, empty: 52, equal: 21, different: 6 });
  });

  it('显式形态优先，结构冲突回退未知', () => {
    const car = sample();
    const bag = car.hardware.airbags;
    const evidence = () => hardwareEvidence(car, 'curtainStandard');
    bag.curtainType = 'full';
    expect(evidence()).toMatchObject({ scope: 'standard' });
    car.safetyTags = [];
    bag.curtainStandard = false;
    expect(evidence().state).toBe('unknown');
    bag.curtainType = 'none';
    expect(evidence().state).toBe('absent');
    bag.curtainType = 'high-trim-only';
    expect(evidence()).toMatchObject({ scope: 'partial' });
    bag.curtainType = 'unknown';
    expect(evidence().state).toBe('unknown');
    bag.curtainStandard = true;
    bag.curtainType = 'short';
    expect(evidence().state).toBe('unknown');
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
});

describe('F1–F2 原筛选与独立资料不足集合', () => {
  it('标签、按档案标配、关键词与报告身份分开统计', () => {
    const results = (filters: Partial<FilterState>) => filterAndSortCars(cars, { ...DEFAULT_FILTERS, ...filters });
    expect(results({ safetyTags: ['standard-curtain-airbag'] })).toHaveLength(24);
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
    expect(results({ query: 'AEB' }).filter(c => !c.hardware.activeSafety.aebStandard)).toHaveLength(11);
    expect(results({ query: 'DLT' }).filter(c => !Object.values(c.hardware.seatbelts).some(s => s.dlt === 'yes'))).toHaveLength(17);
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
    expect(getFilterGaps(cars, { ...DEFAULT_FILTERS, priceRange: '10-15' })).toHaveLength(3);
    expect(getFilterGaps(cars, { ...filters, query: 'no-possible-match' })).toEqual([]);
    const car = sample();
    car.price = { msrpMin: 25, msrpMax: 30 };
    car.safetyTags = [];
    expect(getFilterGaps([car], { ...filters, priceRange: '10-15' })).toEqual([]);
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
