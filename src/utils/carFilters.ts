import { effectiveSafetyTags, officialReport, resolveFieldEvidence } from './fieldEvidence';
import { currentBeltType, seatbeltScopeIssue } from './seatbeltScope';
import { hardwareEvidence, positive, reviewed, visibleCounts } from './hardwareDisplay';
import { brandAliases, carTitle } from '../workbench/carDirectory';
import { modelSearchTerms, modelSearchText } from './modelSearch';
import {
  BODY_LABELS,
  DATA_SOURCE_LABELS,
  DLT_LABELS,
  ENERGY_LABELS,
  GENERAL_PRETENSIONER,
  GRADE_WEIGHT,
  SAFETY_TAG_LABELS,
  SEATBELT_WEIGHT,
  VERIFICATION_LABELS,
  type AirbagSpec,
  type CarModel,
  type CrashTestRecord,
  type CurtainAirbagType,
  type FilterState,
  type FilterTagId,
  type PriceInfo,
  type PriceRangeId,
  type SafetyGrade,
  type SeatbeltRowSpec,
  type TestAgency,
} from '../types/car';

// Keep the source tags intact. Badges, search and filters share this public subset.
export function publicSafetyTags(car: CarModel): FilterTagId[] {
  return effectiveSafetyTags(car)
    .filter(tag => tag !== 'high-strength-steel-80')
    .filter(tag => tag !== 'rear-pretensioner' || currentBeltType(car, 'rear')?.includes('预紧'));
}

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

// 只提示国内送测配置与档案之间的疑点。不根据车名、海外配置或备注给车换动力。
export function energyDisplay(car: CarModel) {
  const label = ENERGY_LABELS[car.energyType];
  if (car.verificationStatus === 'unverified' && car.dataSourceType === 'official-tested') {
    for (const test of car.crashTests) {
      if (isOverseasAgency(test.agency) || !officialReport(test)) continue;
      const trim = test.testedTrim ?? '';
      const engine = trim.match(/(?:^|[（(\s])([1-9]\.\dT)(?=[\s)）]|$)/i);
      if (car.energyType === 'ev' && engine) {
        return {
          label: '动力待核实',
          conflict: true,
          note: `${test.agency} 送测配置写有 ${engine[1]}，与档案的纯电标注有出入。请核对年款和动力。`,
        };
      }
      if (car.energyType === 'hybrid' && /(?:^|[（(\s])纯电(?!\s*(?:续航|里程))/.test(trim)) {
        return {
          label,
          conflict: false,
          note: `${test.agency} 报告含纯电版，成绩不能直接套用到混动版。`,
        };
      }
    }
  }
  return { label, conflict: false, note: null };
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

/** 判断车型资料是否已通过人工核验 */
export function isVerifiedCar(car: CarModel): boolean {
  return car.verificationStatus === 'community-verified';
}

function toFiniteNumber(val: unknown): number {
  return typeof val === 'number' && Number.isFinite(val) ? val : 0;
}

// Prices are stored in 万元. Retain precision down to one yuan when supplied.
const msrpAmount = new Intl.NumberFormat('zh-CN', {
  minimumFractionDigits: 2, maximumFractionDigits: 4, useGrouping: false,
}).format;

/** 格式化官方指导价（兼容单价、单边价格与待补充价格） */
export function formatMsrp(price: PriceInfo): { rangeText: string; hasUnit: boolean } {
  const min = toFiniteNumber(price.msrpMin);
  const max = toFiniteNumber(price.msrpMax);
  if (min <= 0 && max <= 0) {
    return { rangeText: '待补充', hasUnit: false };
  }
  if (min > 0 && max <= 0) {
    return { rangeText: `${msrpAmount(min)} 万起`, hasUnit: false };
  }
  if (min <= 0 && max > 0) {
    return { rangeText: `最高 ${msrpAmount(max)} 万`, hasUnit: false };
  }
  if (min === max) {
    return { rangeText: msrpAmount(min), hasUnit: true };
  }
  return {
    rangeText: `${msrpAmount(min)}–${msrpAmount(max)}`,
    hasUnit: true,
  };
}

function matchesPriceRange(car: CarModel, range: PriceRangeId): boolean {
  const min = toFiniteNumber(car.price.msrpMin);
  const rawMax = toFiniteNumber(car.price.msrpMax);
  if (min <= 0 && rawMax <= 0) return range === 'all';
  const low = min > 0 ? min : rawMax;
  const high = rawMax >= low ? rawMax : low;
  switch (range) {
    case 'all':
      return true;
    case 'under-10':
      return low < 10;
    case '10-15':
      return low < 15 && high >= 10;
    case '15-20':
      return low < 20 && high >= 15;
    case '20-30':
      return low < 30 && high >= 20;
    case 'over-30':
      return high >= 30;
  }
}

export const REPORT_QUERY = '碰撞测试';

const QUERY_SYNONYMS: [RegExp, string][] = [
  [/安全气囊/g, '气囊'],
  [/主动刹车/g, 'aeb'],
  [/自动紧急制动/g, 'aeb'],
  [/中保研/g, 'c-iasi'],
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
  const cached = Object.hasOwn(car, 'safetyProfile') ? undefined : searchHaystackCache.get(car);
  if (cached !== undefined) return cached;
  const counts = visibleCounts(car);
  const haystack = [
    car.brand,
    car.model,
    car.code,
    energyDisplay(car).label,
    BODY_LABELS[car.bodyType],
    DATA_SOURCE_LABELS[car.dataSourceType],
    VERIFICATION_LABELS[car.verificationStatus],
    car.dataSourceNote ?? '',
    car.groupAdvice.oneLiner ?? '',
    car.hardware.airbags.note ?? '',
    counts.baseCount > 0 ? `${counts.baseCount}气囊` : '',
    counts.testedCount > 0 ? `${counts.testedCount}气囊` : '',
    currentBeltType(car, 'front'),
    car.hardware.seatbelts.front.dlt === 'yes' ? DLT_LABELS.yes : '',
    car.hardware.seatbelts.front.note ?? '',
    currentBeltType(car, 'rear'),
    car.hardware.seatbelts.rear.dlt === 'yes' ? DLT_LABELS.yes : '',
    car.hardware.seatbelts.rear.note ?? '',
    car.hardware.bodyStructure.frontBumperMaterial ?? '',
    car.hardware.activeSafety.aebStandard &&
      [undefined, 'standard'].includes(resolveFieldEvidence(car, 'hardware.activeSafety.aebStandard')?.state) ? 'aeb 标配' : '',
    car.crashTests.length > 0 ? REPORT_QUERY : '',
    ...publicSafetyTags(car).map((tag) => SAFETY_TAG_LABELS[tag]),
    ...car.crashTests.flatMap((test) => [
      test.agency,
      test.testedTrim ?? '',
      test.protocolVersion,
      test.domesticDiffNote ?? '',
    ]),
    ...(car.contributors ?? []).flatMap((c) => [c.name, ...c.items]),
    ...(car.evidenceImages ?? []).map((img) => img.caption),
    ...car.keywords,
  ]
    .join(' ')
    .normalize('NFKC')
    .toLowerCase();
  if (!Object.hasOwn(car, 'safetyProfile')) searchHaystackCache.set(car, haystack);
  return haystack;
}

// Short equipment requests cannot borrow a positive from the other row or
// from a historical note. Keep literal matches (including entire quotations)
// as a separate requirement so a broad tag never expands a specific query.
function matchesBeltScope(car: CarModel, terms: string[]) {
  const rear = terms.some(t => /^后排(?:(?:左右)?(?:外侧|两侧)(?:座椅|座位)?)?(?:安全带)?$/.test(t));
  for (const term of terms) {
    const request = /^(后排(?:(?:左右)?(?:外侧|两侧)(?:座椅|座位)?)?(?:安全带)?)?(火药双?|电机|双|单)?预张?紧(?:器|限力式?)?(?:安全带)?$/.exec(term);
    if (!request) continue;
    const mechanism = request[2] || terms.find(t => t === '电机' || t === '火药' || t === '双' || t === '单');
    if (!rear && !request[1]) {
      if (mechanism && /^(火药|电机)/.test(mechanism) &&
          !(['front', 'rear'] as const).some(row => currentBeltType(car, row)?.includes(mechanism + '预紧'))) return false;
      continue;
    }
    if (!publicSafetyTags(car).includes('rear-pretensioner')) return false;
    if (mechanism === '单') {
      if (!car.hardware.seatbelts.rear.note?.includes('单预紧')) return false;
    } else if (mechanism && !currentBeltType(car, 'rear')?.includes(mechanism + '预紧')) return false;
  }
  return true;
}

function matchesQuery(car: CarModel, name: string, terms: string[]): boolean {
  const haystack = getSearchHaystack(car);
  if (!matchesBeltScope(car, terms)) return false;
  return terms.every(part => {
    // A note such as “暂无官方碰撞测试成绩” must not count as a report.
    if (part === REPORT_QUERY) return car.crashTests.length > 0;
    if (name.includes(part) || haystack.includes(part) || brandAliases(car.brand).includes(part)) return true;
    const normalized = normalizeSearchToken(part);
    return normalized !== part && haystack.includes(normalized);
  });
}

function getDefaultVerificationTier(car: CarModel): number {
  if (car.verificationStatus !== 'community-verified') return 1;
  if (
    car.verificationSource === 'community-submission' ||
    (car.contributors?.length ?? 0) > 0
  ) {
    return 3;
  }
  return 2;
}

function getVerifiedEvidenceTier(car: CarModel): number {
  if (!isVerifiedCar(car)) return 0;
  if (car.crashTests.length > 0) return 4;
  const frontType = currentBeltType(car, 'front');
  const rearType = currentBeltType(car, 'rear');
  if (
    frontType === '火药双预紧限力' ||
    frontType === '电机预紧限力' ||
    rearType === '火药双预紧限力' ||
    rearType === '电机预紧限力'
  ) {
    return 3;
  }
  // 这一层只确认有预紧限力。机构未细分时不推断驱动方式或预紧器数量。
  if ([frontType, rearType].some(type => type === '火药预紧限力' || type === GENERAL_PRETENSIONER)) {
    return 2;
  }
  return 1;
}

function getCrashTestPerformanceScore(car: CarModel): number {
  if (!isVerifiedCar(car) || car.crashTests.length === 0) return 0;
  const primary = getPrimaryCrashTest(car);
  if (!primary) return 0;
  if (primary.agency === 'C-IASI' && primary.summary) {
    const s = primary.summary;
    return (
      GRADE_WEIGHT[s.occupantSafety] * 100 +
      GRADE_WEIGHT[s.pedestrianSafety] * 30 +
      GRADE_WEIGHT[s.safetyAssist] * 30 +
      GRADE_WEIGHT[s.crashworthinessAndRepair] * 10
    );
  }
  if ((primary.agency === 'C-NCAP' || primary.agency === 'Euro-NCAP') && primary.ncapScores) {
    const ns = primary.ncapScores;
    const rate =
      ns.overallRate ?? (ns.occupantRate + ns.pedestrianRate + ns.activeSafetyRate) / 3;
    return ns.stars * 110 + rate;
  }
  if (primary.agency === 'IIHS' && primary.iihsSummary) {
    const ih = primary.iihsSummary;
    const awardScore = ih.award === 'TSP+' ? 500 : ih.award === 'TSP' ? 400 : 200;
    const detailWeight =
      GRADE_WEIGHT[ih.smallOverlapFront] +
      GRADE_WEIGHT[ih.moderateOverlapFront] +
      GRADE_WEIGHT[ih.sideImpact] +
      GRADE_WEIGHT[ih.crashPrevention];
    return awardScore + detailWeight * 20;
  }
  return 0;
}

// Treat the standalone tag name like the filter chip. Strip only that
// condition from the text query when building the evidence-gap list.
function gapConditions(filters: FilterState): FilterState {
  const query = filters.query.replace(/(^|\s)后排\s*预紧(?:安全带)?(?=\s|$)/g, ' ');
  if (query === filters.query) return filters;
  return {
    ...filters, query: query.trim(),
    safetyTags: filters.safetyTags.includes('rear-pretensioner')
      ? filters.safetyTags : [...filters.safetyTags, 'rear-pretensioner'],
  };
}

export function filterAndSortCars(cars: CarModel[], filters: FilterState): CarModel[] {
  const indexMap = new Map(cars.map((car, idx) => [car.id, idx]));
  const names = filters.query.trim() ? cars.map(car => modelSearchText(carTitle(car))) : [];
  const terms = modelSearchTerms(filters.query, names);

  const filtered = cars.filter((car, index) => {
    if (terms.length && !matchesQuery(car, names[index], terms)) return false;
    if (!matchesPriceRange(car, filters.priceRange)) return false;
    if (filters.energyTypes.length > 0 &&
        (!filters.energyTypes.includes(car.energyType) || energyDisplay(car).conflict)) {
      return false;
    }
    if (filters.bodyTypes.length > 0 && !filters.bodyTypes.includes(car.bodyType)) {
      return false;
    }
    if (
      filters.safetyTags.length > 0 &&
      !filters.safetyTags.every((tag) => publicSafetyTags(car).includes(tag))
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
        return (
          getDefaultVerificationTier(b) - getDefaultVerificationTier(a) ||
          toFiniteNumber(b.pinPriority) - toFiniteNumber(a.pinPriority) ||
          getVerifiedEvidenceTier(b) - getVerifiedEvidenceTier(a) ||
          getCrashTestPerformanceScore(b) - getCrashTestPerformanceScore(a) ||
          (b.verifiedAt ?? '').localeCompare(a.verifiedAt ?? '') ||
          idxA - idxB
        );
      case 'price-asc': {
        const minA = toFiniteNumber(a.price.msrpMin);
        const minB = toFiniteNumber(b.price.msrpMin);
        const aMissing = minA <= 0 ? 1 : 0;
        const bMissing = minB <= 0 ? 1 : 0;
        return aMissing - bMissing || minA - minB || idxA - idxB;
      }
      case 'price-desc': {
        const minA = toFiniteNumber(a.price.msrpMin);
        const minB = toFiniteNumber(b.price.msrpMin);
        const aMissing = minA <= 0 ? 1 : 0;
        const bMissing = minB <= 0 ? 1 : 0;
        return aMissing - bMissing || minB - minA || idxA - idxB;
      }
      case 'verified-desc': {
        const aUnverified = isVerifiedCar(a) && a.verifiedAt ? 0 : 1;
        const bUnverified = isVerifiedCar(b) && b.verifiedAt ? 0 : 1;
        return (
          aUnverified - bUnverified ||
          (b.verifiedAt ?? '').localeCompare(a.verifiedAt ?? '') ||
          idxA - idxB
        );
      }
    }
  });
}

export interface FilterGap {
  car: CarModel;
  reasons: string[];
}

// 缺少标签与明确不满足分开处理。仅使用结构化证据排除，原注不做关键词判定。
function missingTagReason(car: CarModel, tag: FilterTagId): string | null {
  const { seatbelts } = car.hardware;
  const airbags = visibleCounts(car);
  const label = SAFETY_TAG_LABELS[tag];
  switch (tag) {
    case 'standard-curtain-airbag':
    case 'standard-center-airbag':
    case 'standard-aeb': {
      const field = tag === 'standard-curtain-airbag' ? 'curtainStandard'
        : tag === 'standard-center-airbag' ? 'center' : 'aebStandard';
      const evidence = hardwareEvidence(car, field);
      if (evidence.state === 'absent' || evidence.state === 'present') return null;
      return label + ' · ' + (evidence.reason === '见原注' ? '范围待核实' : evidence.reason);
    }
    case 'rear-pretensioner':
      if (seatbeltScopeIssue(seatbelts.rear, car.evidenceImages)) return label + ' · 适用版本待核实';
      if (['仅限力式', '普通锁止式'].includes(seatbelts.rear.type)) return null;
      break;
    case 'safety-parity':
      if (positive(airbags.baseCount) && airbags.baseCount < airbags.testedCount) return null;
      break;
    case 'ciasi-core-all-g':
    case 'ciasi-all-g-plus': {
      const summary = getCiasiCrashTest(car)?.summary;
      const threshold = tag === 'ciasi-all-g-plus' ? GRADE_WEIGHT['G+'] : GRADE_WEIGHT.G;
      if (summary && [summary.occupantSafety, summary.pedestrianSafety, summary.safetyAssist]
        .some(g => GRADE_WEIGHT[g] > 0 && GRADE_WEIGHT[g] < threshold)) return null;
      break;
    }
  }
  return label + ' · 标签资料待核实';
}

export function getFilterGaps(cars: CarModel[], input: FilterState): FilterGap[] {
  const filters = gapConditions(input);
  if (filters.priceRange === 'all' && !filters.safetyTags.length && !filters.energyTypes.length) return [];
  const pool = filterAndSortCars(cars, { ...filters, priceRange: 'all', safetyTags: [], energyTypes: [] });
  const gaps: FilterGap[] = [];
  for (const car of pool) {
    const reasons: string[] = [];
    if (filters.energyTypes.length) {
      if (!filters.energyTypes.includes(car.energyType)) continue;
      const energy = energyDisplay(car);
      if (energy.conflict) reasons.push(energy.label);
    }
    if (!matchesPriceRange(car, filters.priceRange)) {
      if (positive(car.price.msrpMin) || positive(car.price.msrpMax)) continue;
      reasons.push('指导价待补充');
    }
    const excluded = filters.safetyTags.some(tag => {
      if (publicSafetyTags(car).includes(tag)) return false;
      const reason = missingTagReason(car, tag);
      if (!reason) return true;
      reasons.push(reason);
      return false;
    });
    if (!excluded && reasons.length) gaps.push({ car, reasons });
  }
  return gaps;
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
  if (valid.length !== cars.length) return new Set();
  const maxWeight = Math.max(...valid.map((w) => w.weight));
  const minWeight = Math.min(...valid.map((w) => w.weight));
  if (maxWeight <= 0 || maxWeight === minWeight) return new Set();
  return new Set(valid.filter((w) => w.weight === maxWeight).map((w) => w.id));
}

/** 仅在同一测试机构内计算评级最优项；若有效参比车型涉及跨机构或不足 2 台则不标优 */
export function getBestSameAgencyGradeIds(
  cars: CarModel[],
  getter: (car: CarModel) => { agency: TestAgency; grade: SafetyGrade } | null,
): Set<string> {
  if (cars.length < 2) return new Set();
  const valid = cars
    .map((car) => {
      const res = getter(car);
      if (!res) return null;
      const weight = GRADE_WEIGHT[res.grade];
      if (!Number.isFinite(weight) || weight <= 0) return null;
      return { id: car.id, agency: res.agency, weight };
    })
    .filter((item): item is { id: string; agency: TestAgency; weight: number } => item !== null);
  if (valid.length !== cars.length) return new Set();
  if (new Set(valid.map((item) => item.agency)).size !== 1) return new Set();
  const maxWeight = Math.max(...valid.map((w) => w.weight));
  const minWeight = Math.min(...valid.map((w) => w.weight));
  if (maxWeight <= 0 || maxWeight === minWeight) return new Set();
  return new Set(valid.filter((w) => w.weight === maxWeight).map((w) => w.id));
}

/** 计算数值最优项（如气囊数量最多，或价格最低） */
export function getBestNumberIds(
  cars: CarModel[],
  getter: (car: CarModel) => number | null | undefined,
  mode: 'max' | 'min' = 'max',
): Set<string> {
  if (cars.length < 2) return new Set();
  const valid = cars
    .map((car) => ({ id: car.id, val: getter(car) }))
    .filter((item): item is { id: string; val: number } => Number.isFinite(item.val));
  if (valid.length !== cars.length) return new Set();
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

/** 各排只比较已复核且无版本例外的约束类型。DLT 是独立字段。 */
export function getBestSeatbeltIds(
  cars: CarModel[],
  getter: (car: CarModel) => SeatbeltRowSpec,
): Set<string> {
  return getBestNumberIds(cars, car => {
    const spec = getter(car);
    if (!reviewed(car) || spec.trimWarning || seatbeltScopeIssue(spec, car.evidenceImages)) return null;
    return SEATBELT_WEIGHT[spec.type] || null;
  });
}

/** 统一解析侧气帘覆盖形态：仅信任显式填写的 curtainType，缺失时一律返回 unknown，不从标配布尔或气囊数差值猜测形态 */
export function getCurtainAirbagStatus(airbags: AirbagSpec): CurtainAirbagType {
  return airbags.curtainType || 'unknown';
}
