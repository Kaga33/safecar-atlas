import { describe, expect, it } from 'vitest';
import rawCatalog from '../../data/cars.json';
import { GENERAL_PRETENSIONER, type CarCatalogData, type CarModel, type FilterState } from '../../types/car';
import {
  DEFAULT_FILTERS,
  filterAndSortCars,
  getBestSameAgencyGradeIds,
  getCurtainAirbagStatus,
  getFilterGaps,
  getBestSeatbeltIds,
  publicSafetyTags,
  isVerifiedCar,
} from '../carFilters';

const catalog = rawCatalog as CarCatalogData;

function makeCar(overrides: Partial<CarModel> = {}): CarModel {
  return {
    id: overrides.id ?? 'test-car-1',
    brand: overrides.brand ?? '测试品牌',
    model: overrides.model ?? '测试车型',
    code: overrides.code ?? 'TST-01',
    imageUrl: null,
    energyType: overrides.energyType ?? 'ev',
    bodyType: overrides.bodyType ?? 'suv',
    dataSourceType: overrides.dataSourceType ?? 'official-tested',
    verificationStatus: overrides.verificationStatus ?? 'community-verified',
    verifiedAt: overrides.verifiedAt ?? '2026-12-01',
    price: overrides.price ?? { msrpMin: 15, msrpMax: 20 },
    safetyTags: overrides.safetyTags ?? [],
    keywords: overrides.keywords ?? [],
    crashTests: overrides.crashTests ?? [
      {
        agency: 'C-IASI',
        testYear: 2024,
        protocolVersion: '2023版规程',
        testedTrim: '2024款 入门版',
        summary: {
          crashworthinessAndRepair: 'G',
          occupantSafety: 'G+',
          pedestrianSafety: 'G',
          safetyAssist: 'G',
        },
      },
    ],
    hardware: overrides.hardware ?? {
      airbags: {
        baseCount: 6,
        testedCount: 6,
        curtainStandard: true,
        knee: false,
        center: false,
        rearSide: false,
      },
      seatbelts: {
        front: { type: '火药预紧限力', dlt: 'yes' },
        rear: { type: '火药预紧限力', dlt: 'unknown' },
      },
      bodyStructure: {
        highStrengthSteelRatio: 80,
        hotFormedSteelRatio: 25,
        frontBumperMaterial: '铝合金前防撞梁',
      },
      activeSafety: {
        aebStandard: true,
        l2Standard: false,
      },
      batterySafety: null,
    },
    groupAdvice: overrides.groupAdvice ?? {
      oneLiner: '测试安全总结',
      consensusLevel: 'reliable',
      recommendedTrim: '入门版',
      highlights: [],
      pitfalls: [],
    },
    referenceLinks: overrides.referenceLinks ?? [],
    ...overrides,
  };
}

function queryCars(cars: CarModel[], query: string): string[] {
  const filters: FilterState = { ...DEFAULT_FILTERS, query };
  return filterAndSortCars(cars, filters).map((c) => c.id);
}

describe('carFilters search & synonym matching', () => {
  it('检索资料核验状态不推断核验人，保留原文中的实际署名', () => {
    const verified = makeCar({ id: 'verified', verificationSource: 'maintainer-verified' });
    const pending = makeCar({ id: 'pending', verificationStatus: 'unverified',
      groupAdvice: { ...verified.groupAdvice, consensusLevel: 'pending-review' } });
    delete pending.verifiedAt;
    const sample = [pending, verified];
    expect(queryCars(sample, '资料已核验')).toEqual([verified.id]);
    expect(queryCars(sample, '资料待核验')).toEqual([pending.id]);
    expect(queryCars(sample, '群友核验')).toEqual([]);
    const prose = makeCar({ groupAdvice: { ...verified.groupAdvice, oneLiner: '此项由群友核验' } });
    expect(queryCars([prose], '群友核验')).toEqual([prose.id]);
  });

  it('matches AEB / 主动刹车 / 自动紧急制动 only when aebStandard is true', () => {
    const withAeb = makeCar({
      id: 'with-aeb',
      hardware: {
        ...makeCar().hardware,
        activeSafety: { aebStandard: true, l2Standard: false },
      },
    });
    const withoutAeb = makeCar({
      id: 'without-aeb',
      hardware: {
        ...makeCar().hardware,
        activeSafety: { aebStandard: false, l2Standard: false },
      },
    });

    for (const q of ['AEB', '主动刹车', '自动紧急制动']) {
      expect(queryCars([withAeb, withoutAeb], q)).toEqual(['with-aeb']);
    }
  });

  it('matches both original filter tag text and synonym-normalized tokens', () => {
    const ciasiAllG = makeCar({
      id: 'ciasi-g',
      safetyTags: ['ciasi-core-all-g'],
      crashTests: [
        {
          agency: 'C-IASI',
          testYear: 2024,
          protocolVersion: '2023版规程',
          testedTrim: '入门版',
        },
      ],
    });
    const cncapCar = makeCar({
      id: 'cncap-only',
      safetyTags: [],
      crashTests: [
        {
          agency: 'C-NCAP',
          testYear: 2024,
          protocolVersion: '2024版规程',
          testedTrim: '标准版',
        },
      ],
    });

    for (const label of ['中保研全G', '中保研核心三项≥G']) {
      expect(queryCars([ciasiAllG, cncapCar], label)).toEqual(['ciasi-g']);
    }
    expect(queryCars([ciasiAllG, cncapCar], '中保研')).toEqual(['ciasi-g']);
    expect(queryCars([ciasiAllG, cncapCar], '动态锁舌')).toEqual(['ciasi-g', 'cncap-only']);
    expect(queryCars([ciasiAllG, cncapCar], 'DLT')).toEqual(['ciasi-g', 'cncap-only']);
  });

  it('matches 碰撞测试 across all tested agencies and excludes untested cars', () => {
    const ciasi = makeCar({
      id: 'car-ciasi',
      crashTests: [{ agency: 'C-IASI', testYear: 2024, protocolVersion: '2023', testedTrim: 'A' }],
    });
    const cncap = makeCar({
      id: 'car-cncap',
      crashTests: [{ agency: 'C-NCAP', testYear: 2024, protocolVersion: '2024', testedTrim: 'B' }],
    });
    const iihs = makeCar({
      id: 'car-iihs',
      crashTests: [{ agency: 'IIHS', testYear: 2024, protocolVersion: '2024', testedTrim: 'C' }],
    });
    const euroncap = makeCar({
      id: 'car-euro',
      crashTests: [{ agency: 'Euro-NCAP', testYear: 2024, protocolVersion: '2024', testedTrim: 'D' }],
    });
    const untested = makeCar({
      id: 'car-untested',
      crashTests: [],
    });

    expect(queryCars([ciasi, cncap, iihs, euroncap, untested], '碰撞测试')).toEqual([
      'car-ciasi',
      'car-cncap',
      'car-iihs',
      'car-euro',
    ]);
  });
});

describe('carFilters price range intersection', () => {
  it('matches overlapping MSRP ranges and excludes 0-price cars from specific buckets', () => {
    const spanCar = makeCar({ id: 'span-9-16', price: { msrpMin: 9.98, msrpMax: 16 } });
    const midCar = makeCar({ id: 'mid-18-22', price: { msrpMin: 18, msrpMax: 22 } });
    const unknownCar = makeCar({ id: 'unknown-0', price: { msrpMin: 0, msrpMax: 0 } });
    const cars = [spanCar, midCar, unknownCar];

    expect(
      filterAndSortCars(cars, { ...DEFAULT_FILTERS, priceRange: 'under-10' }).map((c) => c.id),
    ).toEqual(['span-9-16']);
    expect(
      filterAndSortCars(cars, { ...DEFAULT_FILTERS, priceRange: '10-15' }).map((c) => c.id),
    ).toEqual(['span-9-16']);
    expect(
      filterAndSortCars(cars, { ...DEFAULT_FILTERS, priceRange: '15-20' }).map((c) => c.id),
    ).toEqual(['span-9-16', 'mid-18-22']);
    expect(
      filterAndSortCars(cars, { ...DEFAULT_FILTERS, priceRange: 'all' }).map((c) => c.id),
    ).toEqual(['span-9-16', 'mid-18-22', 'unknown-0']);
  });
});

describe('getBestSameAgencyGradeIds', () => {
  it('highlights winner within same agency and suppresses highlights across agencies or ties', () => {
    const ciasiGPlus = makeCar({
      id: 'ciasi-gp',
      crashTests: [
        {
          agency: 'C-IASI',
          testYear: 2024,
          protocolVersion: '2023',
          testedTrim: 'A',
          summary: {
            crashworthinessAndRepair: 'G',
            occupantSafety: 'G+',
            pedestrianSafety: 'G',
            safetyAssist: 'G',
          },
        },
      ],
    });
    const ciasiG = makeCar({
      id: 'ciasi-g',
      crashTests: [
        {
          agency: 'C-IASI',
          testYear: 2024,
          protocolVersion: '2023',
          testedTrim: 'B',
          summary: {
            crashworthinessAndRepair: 'G',
            occupantSafety: 'G',
            pedestrianSafety: 'G',
            safetyAssist: 'G',
          },
        },
      ],
    });
    const iihsG = makeCar({
      id: 'iihs-g',
      crashTests: [
        {
          agency: 'IIHS',
          testYear: 2024,
          protocolVersion: '2024',
          testedTrim: 'C',
          iihsSummary: {
            award: 'TSP+',
            smallOverlapFront: 'G',
            moderateOverlapFront: 'G',
            sideImpact: 'G',
            crashPrevention: 'G',
          },
        },
      ],
    });

    const getOcc = (car: CarModel) => {
      const t = car.crashTests[0];
      if (!t) return null;
      if (t.summary) return { agency: t.agency, grade: t.summary.occupantSafety };
      if (t.iihsSummary) return { agency: t.agency, grade: t.iihsSummary.smallOverlapFront };
      return null;
    };

    expect([...getBestSameAgencyGradeIds([ciasiGPlus, ciasiG], getOcc)]).toEqual(['ciasi-gp']);
    expect([...getBestSameAgencyGradeIds([ciasiGPlus, iihsG], getOcc)]).toEqual([]);
    expect([...getBestSameAgencyGradeIds([ciasiG, ciasiG], getOcc)]).toEqual([]);
  });
});

describe('后排预紧的适用范围', () => {
  const filter: FilterState = { ...DEFAULT_FILTERS, safetyTags: ['rear-pretensioner'] };
  const tagged = () => makeCar({ safetyTags: ['rear-pretensioner'] });
  const scope = (car: CarModel) => car.hardware.seatbelts.rear;

  it('老款暂标、未明确版本和资料冲突的车仅列入资料不足，原始标签和完整原注仍保留', () => {
    const old = tagged();
    scope(old).note = '后排预紧安全带按老款暂标，现售两款待核实。';
    const partial = tagged();
    scope(partial).trimWarning = '手册注明后排外侧自动张紧器仅部分车型配备。';
    const conflict = tagged();
    scope(conflict).note = '全系标配后排预紧限力式安全带。';
    conflict.evidenceImages = [{
      category: 'seatbelt', url: '/sample.webp', caption: '后排外侧带星号，仅适用于部分车型。图中列出安全带自动张紧器。',
    }];
    const shared = tagged();
    scope(shared).note = '参照其他车型同源手册，后排外侧座椅配备预紧限力式安全带。';
    shared.evidenceImages = [{
      category: 'seatbelt', url: '/other.webp', caption: '配置需按版本核实。后排外侧安全带自动张紧器带有星号。',
    }];
    for (const car of [old, partial, conflict, shared]) {
      const original = structuredClone(car);
      expect(publicSafetyTags(car)).not.toContain('rear-pretensioner');
      expect(filterAndSortCars([car], filter)).toEqual([]);
      const gap = getFilterGaps([car], filter);
      expect(gap.map(g => g.car)).toEqual([car]);
      expect(gap[0].reasons[0]).toMatch(/后排预紧安全带.*待核实/);
      for (const q of ['后排预紧安全带', '后排预紧', '后排 预紧', '测试车型 后排预紧限力式', '后排 火药预紧限力',
        '后排 双预紧', '后排外侧 预紧', '后排 预紧器', '后排安全带 预紧']) {
        expect(queryCars([car], q)).toEqual([]);
      }
      expect(queryCars([car], '测试车型')).toEqual([car.id]);
      expect(queryCars([car], '火药预紧限力')).toEqual([car.id]); // 独立的前排记录
      expect(car).toEqual(original);
      const basic = makeCar({ id: 'basic' });
      scope(basic).type = '普通锁止式';
      expect(getBestSeatbeltIds([car, basic], scope).size).toBe(0);
    }
    conflict.hardware.seatbelts.rear.trimWarning = 'DLT 需另查。';
    expect(publicSafetyTags(conflict)).not.toContain('rear-pretensioner');
    expect(queryCars([old], '后排预紧安全带按老款暂标')).toEqual([old.id]);
    for (const f of [filter, DEFAULT_FILTERS]) {
      const query = '测试车型 后排预紧安全带';
      expect(getFilterGaps([old], { ...f, query }).map(g => g.car)).toEqual([old]);
      expect(getFilterGaps([old], { ...f, query: '别的车 后排预紧' })).toEqual([]);
    }
    expect(getFilterGaps([old], { ...filter, priceRange: 'under-10' })).toEqual([]);
  });

  it('不把暂标的旧机构拼进搜索或用于无报告车型的排序', () => {
    const car = tagged();
    car.crashTests = [];
    car.hardware.seatbelts.front.note = '前排预紧机构沿用旧款待核。';
    scope(car).trimWarning = '后排预紧适用版本待核实。';
    scope(car).note = '原档记录为火药预紧限力，机构待核实。';
    const basic = makeCar({ id: 'basic', crashTests: [] });
    basic.hardware.seatbelts.front.type = basic.hardware.seatbelts.rear.type = '普通锁止式';
    expect(queryCars([car], '火药预紧限力')).toEqual([]);
    expect(queryCars([car], '原档记录为火药预紧限力')).toEqual([car.id]);
    expect(filterAndSortCars([basic, car], DEFAULT_FILTERS)).toEqual([basic, car]);
  });

  it('明确到具体高配的记录、仅中座待核、其他项目的星号和前排警示不影响后排', () => {
    const car = tagged();
    car.hardware.seatbelts.front.trimWarning = '适用版本待核实。';
    scope(car).trimWarning = '最低配仅前排预紧，豪华版起配备后排预紧。';
    scope(car).note = '后排两侧预紧，后排中座及 DLT 待核实。';
    car.evidenceImages = [{ category: 'airbag', url: '/sample.webp', caption: '后排外侧带星号，仅适用于部分车型。' }];
    expect(filterAndSortCars([car], filter)).toEqual([car]);
    expect(queryCars([car], '后排预紧安全带')).toEqual([car.id]);
    expect(queryCars([car], '后排预紧限力式安全带')).toEqual([]);
    for (const warning of ['仅部分车型配备，豪华版及以上配备后排预紧。', '后排中座仅部分车型配备。']) {
      scope(car).trimWarning = warning;
      expect(publicSafetyTags(car)).toContain('rear-pretensioner');
    }
    expect(getFilterGaps([car], filter)).toEqual([]);
  });

  it('后排只匹配自身机构，前排有具体配置的原文仍可检索', () => {
    const car = tagged();
    car.hardware.seatbelts.front = { type: '电机预紧限力', dlt: 'unknown', note: '前排单预紧器。' };
    scope(car).note = '后排外侧预紧限力式安全带。';
    for (const q of ['后排 单预紧', '后排 电机 预紧', '后排 预紧 电机', '后排外侧 电机预紧限力']) {
      expect(queryCars([car], q)).toEqual([]);
    }
    expect(queryCars([car], '后排 火药预紧限力')).toEqual([car.id]);
    const named = makeCar();
    named.hardware.seatbelts.front = { type: '待核实', dlt: 'unknown', note: '豪华版列配前排预紧限力安全带。' };
    expect(queryCars([named], '前排预紧限力安全带')).toEqual([named.id]);
  });

  it('明确仅限力的后排不进入资料不足，不能因出现同名词自动补标签', () => {
    const car = makeCar();
    scope(car).type = '仅限力式';
    scope(car).note = '非后排预紧安全带。';
    expect(queryCars([car], '后排预紧安全带')).toEqual([]);
    expect(filterAndSortCars([car], filter)).toEqual([]);
    expect(getFilterGaps([car], filter)).toEqual([]);
  });
});

describe('carFilters default sort weight for verified cars', () => {
  it('未细分机构只按已确认预紧限力排序，检索不会带出单、双预紧、具体机构或动态锁舌', () => {
    const sample = (id: string, front: CarModel['hardware']['seatbelts']['front']['type'],
      rear: CarModel['hardware']['seatbelts']['rear']['type'] = '仅限力式') => {
      const car = makeCar({ id, crashTests: [], safetyTags: rear.includes('预紧') ? ['rear-pretensioner'] : [] });
      car.hardware.seatbelts = { front: { type: front, dlt: 'unknown' }, rear: { type: rear, dlt: 'unknown' } };
      return car;
    };
    const general = sample('general', GENERAL_PRETENSIONER);
    const rear = sample('rear', '仅限力式', GENERAL_PRETENSIONER);
    const rows = [sample('basic', '普通锁止式'), general, sample('specific', '火药预紧限力'), rear,
      sample('dual', '火药双预紧限力')];
    expect(filterAndSortCars(rows, DEFAULT_FILTERS).map(c => c.id))
      .toEqual(['dual', 'general', 'specific', 'rear', 'basic']);
    expect(queryCars([general, rear], '预紧限力')).toEqual(['general', 'rear']);
    for (const query of ['火药', '电机', '单预紧', '双预紧', 'DLT', '中间座']) {
      expect(queryCars([general, rear], query)).toEqual([]);
    }
    expect(filterAndSortCars([general, rear], { ...DEFAULT_FILTERS, safetyTags: ['rear-pretensioner'] }))
      .toEqual([rear]);
  });

  it('orders verified cars by crashTests (high->low) > dual-pretensioner > single-pretensioner > no-pretensioner', () => {
    const highTested = makeCar({
      id: 'high-tested',
      crashTests: [
        {
          agency: 'C-IASI',
          testYear: 2024,
          protocolVersion: '2023版规程',
          testedTrim: '入门版',
          summary: {
            crashworthinessAndRepair: 'G',
            occupantSafety: 'G+',
            pedestrianSafety: 'G',
            safetyAssist: 'G',
          },
        },
      ],
    });
    const lowTested = makeCar({
      id: 'low-tested',
      crashTests: [
        {
          agency: 'C-IASI',
          testYear: 2022,
          protocolVersion: '2020版规程',
          testedTrim: '入门版',
          summary: {
            crashworthinessAndRepair: 'P',
            occupantSafety: 'G',
            pedestrianSafety: 'A',
            safetyAssist: 'A',
          },
        },
      ],
    });
    const dualUntested = makeCar({
      id: 'dual-untested',
      crashTests: [],
      hardware: {
        ...makeCar().hardware,
        seatbelts: {
          front: { type: '火药双预紧限力', dlt: 'unknown' },
          rear: { type: '火药预紧限力', dlt: 'unknown' },
        },
      },
    });
    const singleUntested = makeCar({
      id: 'single-untested',
      crashTests: [],
      hardware: {
        ...makeCar().hardware,
        seatbelts: {
          front: { type: '火药预紧限力', dlt: 'unknown' },
          rear: { type: '火药预紧限力', dlt: 'unknown' },
        },
      },
    });
    const noPreUntested = makeCar({
      id: 'no-pre-untested',
      crashTests: [],
      hardware: {
        ...makeCar().hardware,
        seatbelts: {
          front: { type: '仅限力式', dlt: 'no' },
          rear: { type: '普通锁止式', dlt: 'no' },
        },
      },
    });

    const sorted = filterAndSortCars(
      [noPreUntested, singleUntested, lowTested, dualUntested, highTested],
      DEFAULT_FILTERS,
    ).map((c) => c.id);

    expect(sorted).toEqual([
      'high-tested',
      'low-tested',
      'dual-untested',
      'single-untested',
      'no-pre-untested',
    ]);
  });

  it('uses the primary results, preserving input order for equal scores regardless of legacy grades', () => {
    const ciasiAllG = makeCar({
      id: 'ciasi-core-g',
      crashTests: [
        {
          agency: 'C-IASI',
          testYear: 2022,
          protocolVersion: '2020版规程',
          testedTrim: '入门版',
          summary: {
            crashworthinessAndRepair: 'P',
            occupantSafety: 'G',
            pedestrianSafety: 'G',
            safetyAssist: 'G',
          },
        },
      ],
    });
    const cncapFiveStar = makeCar({
      id: 'cncap-5star',
      crashTests: [
        {
          agency: 'C-NCAP',
          testYear: 2024,
          protocolVersion: '2021版规程',
          testedTrim: '尊贵版',
          ncapScores: {
            stars: 5,
            overallRate: 88.9,
            occupantRate: 89.21,
            pedestrianRate: 80.46,
            activeSafetyRate: 93.02,
          },
        },
      ],
    });
    const ciasiMidNonWarning = makeCar({
      id: 'ciasi-mid',
      crashTests: [
        {
          agency: 'C-IASI',
          testYear: 2022,
          protocolVersion: '2020版规程',
          testedTrim: '入门版',
          summary: {
            crashworthinessAndRepair: 'P',
            occupantSafety: 'G',
            pedestrianSafety: 'A',
            safetyAssist: 'A',
          },
        },
      ],
    });
    const warningTested = makeCar({
      id: 'warning-tested',
      groupAdvice: {
        ...makeCar().groupAdvice,
        consensusLevel: 'warning',
      },
      crashTests: [
        {
          agency: 'C-IASI',
          testYear: 2022,
          protocolVersion: '2020版规程',
          testedTrim: '入门版',
          summary: {
            crashworthinessAndRepair: 'P',
            occupantSafety: 'G',
            pedestrianSafety: 'G',
            safetyAssist: 'G',
          },
        },
      ],
    });

    const sorted = filterAndSortCars(
      [warningTested, ciasiMidNonWarning, cncapFiveStar, ciasiAllG],
      DEFAULT_FILTERS,
    ).map((c) => c.id);

    expect(sorted).toEqual(['warning-tested', 'ciasi-core-g', 'cncap-5star', 'ciasi-mid']);
  });

  it('ignores all recommendation grades in search and every sort without hiding original prose', () => {
    const levels = ['warning', 'unrated', 'caution-low-trim', 'reliable', 'benchmark'] as const;
    const cars = levels.map((level, i) => makeCar({
      id: 'sample-' + i,
      groupAdvice: { ...makeCar().groupAdvice, consensusLevel: level },
    }));
    for (const term of ['安全标杆', '稳妥推荐', '慎选低配', '避坑预警', '未评级', 'unrated']) {
      expect(queryCars(cars, term)).toEqual([]);
    }
    for (const sortBy of ['default', 'price-asc', 'price-desc', 'verified-desc'] as const) {
      expect(filterAndSortCars(cars, { ...DEFAULT_FILTERS, sortBy })).toEqual(cars);
    }
    const prose = makeCar({ groupAdvice: { ...cars[0].groupAdvice, oneLiner: '慎选低配，缺少低速制动' } });
    expect(queryCars([prose], '慎选低配')).toEqual([prose.id]);
  });

  it('keeps reviewed contributions before pinned cars, then pin weight, date and original order', () => {
    const first = makeCar({ id: 'original' });
    const cars = [
      first,
      makeCar({ id: 'tie' }),
      makeCar({ id: 'recent', verifiedAt: '2026-12-02',
        groupAdvice: { ...first.groupAdvice, consensusLevel: 'unrated' } }),
      makeCar({ id: 'pinned', pinPriority: 0.5 }),
      makeCar({ id: 'source', verificationSource: 'community-submission' }),
      makeCar({ id: 'credit', contributors: [{ name: '合成示例', items: ['配置'] }] }),
      makeCar({ id: 'pending', verificationStatus: 'unverified', pinPriority: 10,
        groupAdvice: { ...first.groupAdvice, consensusLevel: 'pending-review' } }),
    ];
    delete cars[6].verifiedAt;
    expect(filterAndSortCars(cars, DEFAULT_FILTERS).map(car => car.id))
      .toEqual(['source', 'credit', 'pinned', 'recent', 'original', 'tie', 'pending']);
    for (const pin of [true, false, '2', NaN, Infinity, -Infinity]) {
      const neutral = [first, makeCar({ id: 'invalid', pinPriority: pin as number }), cars[1]];
      expect(filterAndSortCars(neutral, DEFAULT_FILTERS)).toEqual(neutral);
    }
  });
});

describe('catalog default sort invariant on real cars.json', () => {
  it('places all verified cars before unverified, and community-submission/contributors first', () => {
    const sorted = filterAndSortCars(catalog.cars, DEFAULT_FILTERS);
    expect(sorted.length).toBe(catalog.cars.length);

    let seenUnverified = false;
    let seenNonSubmissionVerified = false;
    for (const car of sorted) {
      if (!isVerifiedCar(car)) {
        seenUnverified = true;
        continue;
      }
      expect(seenUnverified).toBe(false);
      const isCommunitySub =
        car.verificationSource === 'community-submission' || (car.contributors?.length ?? 0) > 0;
      if (!isCommunitySub) {
        seenNonSubmissionVerified = true;
      } else {
        expect(seenNonSubmissionVerified).toBe(false);
      }
    }
  });

  it('orders 5-star C-NCAP Camry and Hongqi H5 ahead of Elantra without a recommendation penalty', () => {
    const sortedIds = filterAndSortCars(catalog.cars, DEFAULT_FILTERS).map((c) => c.id);
    const camryIdx = sortedIds.indexOf('toyota-camry-2024');
    const h5Idx = sortedIds.indexOf('hongqi-h5-2022');
    const elantraIdx = sortedIds.indexOf('hyundai-elantra-2022');

    expect(camryIdx).toBeGreaterThanOrEqual(0);
    expect(h5Idx).toBeGreaterThanOrEqual(0);
    expect(elantraIdx).toBeGreaterThan(camryIdx);
    expect(elantraIdx).toBeGreaterThan(h5Idx);
  });
});

describe('getCurtainAirbagStatus', () => {
  it('prefers explicit curtainType and falls back accurately when omitted', () => {
    expect(
      getCurtainAirbagStatus({
        baseCount: 6,
        testedCount: 6,
        curtainStandard: false,
        curtainType: 'short',
        knee: false,
        center: false,
        rearSide: false,
      }),
    ).toBe('short');

    expect(
      getCurtainAirbagStatus({
        baseCount: 4,
        testedCount: 4,
        curtainStandard: false,
        curtainType: 'none',
        knee: false,
        center: false,
        rearSide: false,
      }),
    ).toBe('none');

    expect(
      getCurtainAirbagStatus({
        baseCount: 6,
        testedCount: 6,
        curtainStandard: true,
        curtainType: 'full',
        knee: false,
        center: false,
        rearSide: false,
      }),
    ).toBe('full');

    expect(
      getCurtainAirbagStatus({
        baseCount: 4,
        testedCount: 6,
        curtainStandard: false,
        curtainType: 'high-trim-only',
        knee: false,
        center: false,
        rearSide: false,
      }),
    ).toBe('high-trim-only');

    expect(
      getCurtainAirbagStatus({
        baseCount: 6,
        testedCount: 6,
        curtainStandard: true,
        knee: false,
        center: false,
        rearSide: false,
      }),
    ).toBe('unknown');

    expect(
      getCurtainAirbagStatus({
        baseCount: 6,
        testedCount: 6,
        curtainStandard: true,
        curtainType: 'short',
        knee: false,
        center: false,
        rearSide: false,
      }),
    ).toBe('short');

    expect(
      getCurtainAirbagStatus({
        baseCount: 6,
        testedCount: 6,
        curtainStandard: true,
        curtainType: 'unknown',
        knee: false,
        center: false,
        rearSide: false,
      }),
    ).toBe('unknown');

    expect(
      getCurtainAirbagStatus({
        baseCount: 4,
        testedCount: 6,
        curtainStandard: false,
        knee: false,
        center: false,
        rearSide: false,
      }),
    ).toBe('unknown');

    expect(
      getCurtainAirbagStatus({
        baseCount: 0,
        testedCount: 0,
        curtainStandard: false,
        knee: false,
        center: false,
        rearSide: false,
      }),
    ).toBe('unknown');

    expect(
      getCurtainAirbagStatus({
        baseCount: 6,
        testedCount: 6,
        curtainStandard: false,
        knee: false,
        center: false,
        rearSide: false,
      }),
    ).toBe('unknown');
  });

  it('distinguishes explicitly declared short curtain cars from omitted curtainType cars in real catalog', () => {
    const byId = new Map(catalog.cars.map((car) => [car.id, car]));
    const elantra = byId.get('hyundai-elantra-2022');
    const preface = byId.get('geely-preface-2025');
    const lavidaXr = byId.get('vw-lavida-xr-2023');

    expect(elantra).toBeDefined();
    expect(preface).toBeDefined();
    expect(lavidaXr).toBeDefined();

    expect(getCurtainAirbagStatus(elantra!.hardware.airbags)).toBe('short');
    expect(getCurtainAirbagStatus(preface!.hardware.airbags)).toBe('short');
    const supplied = lavidaXr!.hardware.airbags;
    expect(supplied.curtainStandard).toBe(true);
    // Replay the same equipment before and after a reviewed shape is supplied.
    const original = { ...supplied };
    delete original.curtainType;
    expect(getCurtainAirbagStatus(original)).toBe('unknown');
    expect(getCurtainAirbagStatus({ ...original, curtainType: 'full' })).toBe('full');
  });

  it('全目录中未记录形态的标配气帘都不能推定为贯穿式', () => {
    const unspecified = catalog.cars.filter(({ hardware: { airbags } }) =>
      airbags.curtainStandard && airbags.curtainType === undefined,
    );
    expect(unspecified.length).toBeGreaterThan(0);
    for (const car of unspecified) {
      expect(getCurtainAirbagStatus(car.hardware.airbags), car.id).toBe('unknown');
    }
  });
});

it('旧档案短气帘与贯穿标配标签冲突时不得命中标配侧气帘筛选', () => {
  const conflictCar = makeCar({ safetyTags: ['standard-curtain-airbag', 'standard-aeb'] });
  conflictCar.hardware.airbags.curtainStandard = true;
  conflictCar.hardware.airbags.curtainType = 'short';
  expect(
    filterAndSortCars([conflictCar], { ...DEFAULT_FILTERS, safetyTags: ['standard-curtain-airbag'] }),
  ).toEqual([]);
  expect(
    filterAndSortCars([conflictCar], { ...DEFAULT_FILTERS, safetyTags: ['standard-aeb'] }),
  ).toHaveLength(1);
});

it('待核 AEB 同时撤下标配标签和裸布尔搜索注入', () => {
  const car = makeCar({ safetyTags: ['standard-aeb'] });
  car.hardware.activeSafety.aebStandard = true;
  const filtered = () => filterAndSortCars([car], { ...DEFAULT_FILTERS, safetyTags: ['standard-aeb'] });
  const searched = () => filterAndSortCars([car], { ...DEFAULT_FILTERS, query: 'AEB 标配' });
  expect(filtered()).toHaveLength(1);
  expect(searched()).toHaveLength(1);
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
  expect(filtered()).toEqual([]);
  expect(searched()).toEqual([]);
});

it('getFilterGaps 严格按 packageId 区分选装包短气帘证据，跨包不误排除待核实', () => {
  const url = 'https://www.miit.gov.cn/synthetic/pkg-gap.pdf';
  const checked = { status: 'checked', checkedAt: '2026-12-10' } as const;
  const makePkgCar = (availPkg: 'pkg-a' | 'pkg-b', shapePkg: 'pkg-a' | 'all') => {
    const car = makeCar({ safetyTags: [] });
    car.crashTests = [];
    car.hardware.airbags.curtainStandard = false;
    delete car.hardware.airbags.curtainType;
    car.referenceLinks = [{ url, label: '选装包配置表', type: 'official-spec' }];
    car.safetyProfile = {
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
          basisSourceIds: ['s-a'],
        },
      },
      sources: {
        's-a': {
          kind: 'spec',
          ref: { type: 'link', url, linkType: 'official-spec' },
          credit: 'official',
          subject: { kind: 'sale', versionId: 'v-1', scope: { kind: 'all' } },
          review: checked,
          locator: { page: 2, section: '选装包气帘', excerpt: '图例 ● 标配，○ 选装，— 无。侧气帘说明' },
        },
      },
      claims: {
        'c-avail': {
          target: { fieldKey: 'hardware.airbags.curtainStandard' },
          appliesTo: { versionId: 'v-1', scope: { kind: 'package', packageId: availPkg, trimIds: ['t-b'] } },
          sourceIds: ['s-a'],
          review: checked,
          result: { kind: 'availability', value: 'partial', mode: 'package' },
        },
        'c-shape': {
          target: { fieldKey: 'hardware.airbags.curtainType' },
          appliesTo: {
            versionId: 'v-1',
            scope: shapePkg === 'all' ? { kind: 'all' } : { kind: 'package', packageId: shapePkg, trimIds: ['t-b'] },
          },
          sourceIds: ['s-a'],
          review: checked,
          result: { kind: 'shape', value: 'short' },
        },
      },
    };
    return car;
  };

  const samePkg = makePkgCar('pkg-a', 'pkg-a');
  const crossPkg = makePkgCar('pkg-b', 'pkg-a');
  const allScope = makePkgCar('pkg-b', 'all');

  expect(getFilterGaps([samePkg], { ...DEFAULT_FILTERS, safetyTags: ['standard-curtain-airbag'] })).toEqual([]);
  expect(getFilterGaps([crossPkg], { ...DEFAULT_FILTERS, safetyTags: ['standard-curtain-airbag'] })).toHaveLength(1);
  expect(getFilterGaps([allScope], { ...DEFAULT_FILTERS, safetyTags: ['standard-curtain-airbag'] })).toEqual([]);
});
