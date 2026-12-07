import {
  BODY_LABELS,
  CONSENSUS_LABELS,
  DATA_SOURCE_LABELS,
  DLT_LABELS,
  ENERGY_LABELS,
  GRADE_WEIGHT,
  SAFETY_TAG_LABELS,
  SEATBELT_WEIGHT,
  type CarModel,
  type CrashTestRecord,
  type FilterState,
  type PriceInfo,
  type PriceRangeId,
  type SafetyGrade,
  type SeatbeltRowSpec,
  type TestAgency,
} from '../types/car';

export interface PriceRangeOption {
  id: PriceRangeId;
  label: string;
}

export const PRICE_RANGES: PriceRangeOption[] = [
  { id: 'all', label: '不限预算' },
  { id: 'under-10', label: '10万内' },
  { id: '10-15', label: '10-15万' },
  { id: '15-20', label: '15-20万' },
  { id: '20-30', label: '20-30万' },
  { id: 'over-30', label: '30万+' },
];

export const DEFAULT_FILTERS: FilterState = {
  query: '',
  priceRange: 'all',
  energyTypes: [],
  bodyTypes: [],
  safetyTags: [],
  sortBy: 'default',
};

const AGENCY_PRIORITY: Record<TestAgency, number> = {
  'C-IASI': 1,
  'C-NCAP': 2,
  IIHS: 3,
  'Euro-NCAP': 4,
};

/** 判断是否为海外测试机构（需叠加国产差异警示） */
export function isOverseasAgency(agency: TestAgency): boolean {
  return agency === 'IIHS' || agency === 'Euro-NCAP';
}

/** 机构优先级数字（越小越靠前：C-IASI -> C-NCAP -> IIHS -> Euro-NCAP） */
export function getAgencyPriority(agency: TestAgency): number {
  return AGENCY_PRIORITY[agency];
}

/** 按国内优先、同机构按测试年份降序排列测试报告 */
export function getSortedCrashTests(car: CarModel): CrashTestRecord[] {
  if (!car.crashTests || car.crashTests.length === 0) return [];
  return [...car.crashTests].sort(
    (a, b) =>
      getAgencyPriority(a.agency) - getAgencyPriority(b.agency) ||
      b.testYear - a.testYear,
  );
}

/** 获取卡片默认展示的主碰撞测试成绩 */
export function getPrimaryCrashTest(car: CarModel): CrashTestRecord | null {
  const sorted = getSortedCrashTests(car);
  return sorted.length > 0 ? sorted[0] : null;
}

/** 获取中保研实测记录（用于横向矩阵中保研标准对齐） */
export function getCiasiCrashTest(car: CarModel): CrashTestRecord | null {
  return car.crashTests.find((t) => t.agency === 'C-IASI') ?? null;
}

/** 格式化核验日期，如 2026-12-06 -> 2026.12 核验 */
export function formatVerifiedAt(isoDate: string): string {
  const match = isoDate.match(/^(\d{4})-(\d{2})/);
  if (!match) return `${isoDate} 核验`;
  return `${match[1]}.${match[2]} 核验`;
}

/** 格式化官方指导价（兼容单价与待补充价格） */
export function formatMsrp(price: PriceInfo): { rangeText: string; hasUnit: boolean } {
  if (price.msrpMin <= 0 && price.msrpMax <= 0) {
    return { rangeText: '待补充', hasUnit: false };
  }
  if (Math.abs(price.msrpMin - price.msrpMax) < 0.005) {
    return { rangeText: price.msrpMin.toFixed(2), hasUnit: true };
  }
  return {
    rangeText: `${price.msrpMin.toFixed(2)}–${price.msrpMax.toFixed(2)}`,
    hasUnit: true,
  };
}

function matchesPriceRange(car: CarModel, range: PriceRangeId): boolean {
  const min = car.price.msrpMin;
  if (min <= 0) return range === 'all';
  switch (range) {
    case 'all':
      return true;
    case 'under-10':
      return min < 10;
    case '10-15':
      return min >= 10 && min < 15;
    case '15-20':
      return min >= 15 && min < 20;
    case '20-30':
      return min >= 20 && min < 30;
    case 'over-30':
      return min >= 30;
  }
}

const QUERY_SYNONYMS: [RegExp, string][] = [
  [/安全气囊/g, '气囊'],
  [/主动刹车/g, 'aeb'],
  [/自动紧急制动/g, 'aeb'],
  [/中保研/g, 'c-iasi'],
  [/碰撞测试/g, 'c-iasi'],
  [/电动车|电车/g, '纯电'],
  [/汽油车|油车/g, '燃油'],
  [/混动车|插混|增程/g, '混动'],
  [/动态锁舌/g, 'dlt'],
];

function normalizeSearchToken(token: string): string {
  let result = token;
  for (const [pattern, replacement] of QUERY_SYNONYMS) {
    result = result.replace(pattern, replacement);
  }
  return result;
}

const searchHaystackCache = new WeakMap<CarModel, string>();

function getSearchHaystack(car: CarModel): string {
  const cached = searchHaystackCache.get(car);
  if (cached !== undefined) return cached;
  const haystack = [
    car.brand,
    car.model,
    car.code,
    ENERGY_LABELS[car.energyType],
    BODY_LABELS[car.bodyType],
    CONSENSUS_LABELS[car.groupAdvice.consensusLevel],
    DATA_SOURCE_LABELS[car.dataSourceType],
    car.dataSourceNote ?? '',
    car.groupAdvice.oneLiner,
    car.hardware.airbags.note ?? '',
    car.hardware.airbags.baseCount > 0 ? `${car.hardware.airbags.baseCount}气囊` : '',
    car.hardware.airbags.testedCount > 0 ? `${car.hardware.airbags.testedCount}气囊` : '',
    car.hardware.seatbelts.front.type,
    car.hardware.seatbelts.front.dlt === 'yes' ? DLT_LABELS.yes : '',
    car.hardware.seatbelts.front.note ?? '',
    car.hardware.seatbelts.rear.type,
    car.hardware.seatbelts.rear.dlt === 'yes' ? DLT_LABELS.yes : '',
    car.hardware.seatbelts.rear.note ?? '',
    car.hardware.bodyStructure.frontBumperMaterial,
    car.hardware.activeSafety.aebStandard ? 'aeb 标配' : 'aeb',
    ...car.safetyTags.map((tag) => SAFETY_TAG_LABELS[tag]),
    ...car.crashTests.flatMap((test) => [
      test.agency,
      test.testedTrim,
      test.protocolVersion,
      test.domesticDiffNote ?? '',
    ]),
    ...(car.contributors ?? []),
    ...car.keywords,
  ]
    .join(' ')
    .toLowerCase();
  searchHaystackCache.set(car, haystack);
  return haystack;
}

function matchesQuery(car: CarModel, rawQuery: string): boolean {
  const q = rawQuery.trim().toLowerCase();
  if (!q) return true;
  const haystack = getSearchHaystack(car);

  return q
    .split(/\s+/)
    .map(normalizeSearchToken)
    .every((part) => haystack.includes(part));
}

export function filterAndSortCars(cars: CarModel[], filters: FilterState): CarModel[] {
  const indexMap = new Map(cars.map((car, idx) => [car.id, idx]));

  const filtered = cars.filter((car) => {
    if (!matchesQuery(car, filters.query)) return false;
    if (!matchesPriceRange(car, filters.priceRange)) return false;
    if (filters.energyTypes.length > 0 && !filters.energyTypes.includes(car.energyType)) {
      return false;
    }
    if (filters.bodyTypes.length > 0 && !filters.bodyTypes.includes(car.bodyType)) {
      return false;
    }
    if (
      filters.safetyTags.length > 0 &&
      !filters.safetyTags.every((tag) => car.safetyTags.includes(tag))
    ) {
      return false;
    }
    return true;
  });

  return [...filtered].sort((a, b) => {
    const idxA = indexMap.get(a.id) ?? 0;
    const idxB = indexMap.get(b.id) ?? 0;
    switch (filters.sortBy) {
      case 'default':
        return idxA - idxB;
      case 'price-asc': {
        const aMissing = a.price.msrpMin <= 0 ? 1 : 0;
        const bMissing = b.price.msrpMin <= 0 ? 1 : 0;
        return aMissing - bMissing || a.price.msrpMin - b.price.msrpMin || idxA - idxB;
      }
      case 'price-desc': {
        const aMissing = a.price.msrpMin <= 0 ? 1 : 0;
        const bMissing = b.price.msrpMin <= 0 ? 1 : 0;
        return aMissing - bMissing || b.price.msrpMin - a.price.msrpMin || idxA - idxB;
      }
      case 'verified-desc':
        return b.verifiedAt.localeCompare(a.verifiedAt) || idxA - idxB;
    }
  });
}

export function countActiveFilters(filters: FilterState): number {
  let count = 0;
  if (filters.query.trim()) count += 1;
  if (filters.priceRange !== 'all') count += 1;
  count += filters.energyTypes.length;
  count += filters.bodyTypes.length;
  count += filters.safetyTags.length;
  return count;
}

/** 计算一组参比车型中评级最高的车型 ID（有效实测车不足 2 台或全员同分时不标记优势） */
export function getBestGradeIds(
  cars: CarModel[],
  getter: (car: CarModel) => SafetyGrade,
): Set<string> {
  if (cars.length < 2) return new Set();
  const valid = cars
    .map((car) => ({ id: car.id, weight: GRADE_WEIGHT[getter(car)] }))
    .filter((item) => item.weight > 0);
  if (valid.length < 2) return new Set();
  const maxWeight = Math.max(...valid.map((w) => w.weight));
  const minWeight = Math.min(...valid.map((w) => w.weight));
  if (maxWeight <= 0 || maxWeight === minWeight) return new Set();
  return new Set(valid.filter((w) => w.weight === maxWeight).map((w) => w.id));
}

/** 计算数值最优项（如气囊数量最多、高强钢比例最高，或价格最低） */
export function getBestNumberIds(
  cars: CarModel[],
  getter: (car: CarModel) => number | null | undefined,
  mode: 'max' | 'min' = 'max',
): Set<string> {
  if (cars.length < 2) return new Set();
  const valid = cars
    .map((car) => ({ id: car.id, val: getter(car) }))
    .filter((item): item is { id: string; val: number } => typeof item.val === 'number');
  if (valid.length < 2) return new Set();
  const values = valid.map((v) => v.val);
  const target = mode === 'max' ? Math.max(...values) : Math.min(...values);
  const opposite = mode === 'max' ? Math.min(...values) : Math.max(...values);
  if (target === opposite) return new Set();
  return new Set(valid.filter((v) => v.val === target).map((v) => v.id));
}

/** 计算布尔优胜项（仅当同时存在 true 与 false 时高亮 true） */
export function getBestBooleanIds(
  cars: CarModel[],
  getter: (car: CarModel) => boolean,
): Set<string> {
  if (cars.length < 2) return new Set();
  const trues = cars.filter((car) => getter(car));
  if (trues.length === 0 || trues.length === cars.length) return new Set();
  return new Set(trues.map((c) => c.id));
}

/** 计算约束安全带优胜项（综合约束类型权重与 DLT 动态锁舌） */
export function getBestSeatbeltIds(
  cars: CarModel[],
  getter: (car: CarModel) => SeatbeltRowSpec,
): Set<string> {
  if (cars.length < 2) return new Set();
  const valid = cars
    .map((car) => {
      const spec = getter(car);
      const base = SEATBELT_WEIGHT[spec.type];
      const dltBonus = spec.dlt === 'yes' ? 0.5 : 0;
      return { id: car.id, score: base > 0 ? base + dltBonus : 0 };
    })
    .filter((item) => item.score > 0);
  if (valid.length < 2) return new Set();
  const maxScore = Math.max(...valid.map((v) => v.score));
  const minScore = Math.min(...valid.map((v) => v.score));
  if (maxScore === minScore) return new Set();
  return new Set(valid.filter((v) => v.score === maxScore).map((v) => v.id));
}
