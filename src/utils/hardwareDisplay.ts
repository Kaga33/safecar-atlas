import { resolveFieldEvidence, type FieldEvidence } from './fieldEvidence';
import type {
  CarModel,
  DltStatus,
  PriceInfo,
  SafetyClaimScope,
  SafetyHardwareKey,
  SafetyTagId,
} from '../types/car';

export type Evidence =
  | { state: 'present'; scope: 'standard' | 'partial' | 'short' | 'row'; reason: string }
  | { state: 'absent' | 'unknown' | 'na'; reason: string };

export const airbagFields = {
  curtainStandard: '侧气帘',
  center: '前排远端中置气囊',
  knee: '前排膝部气囊',
  rearSide: '后排座椅侧气囊',
} as const;
export const activeFields = {
  aebStandard: 'AEB 自动紧急制动',
  l2Standard: 'L2 辅助驾驶',
  blindSpotWarning: '盲区预警',
} as const;
export type HardwareField = keyof typeof airbagFields | keyof typeof activeFields;

export const standardTags: Partial<Record<HardwareField, SafetyTagId>> = {
  curtainStandard: 'standard-curtain-airbag',
  center: 'standard-center-airbag',
  aebStandard: 'standard-aeb',
};

export function reviewed(car: CarModel) {
  return car.verificationStatus === 'community-verified' && car.dataSourceType !== 'trim-inferred';
}

function unknown(reason: string): Evidence {
  return { state: 'unknown', reason };
}

export function hardwareKey(field: HardwareField): SafetyHardwareKey {
  return field === 'aebStandard' || field === 'l2Standard' || field === 'blindSpotWarning'
    ? `hardware.activeSafety.${field}` : `hardware.airbags.${field}`;
}

function coversScope(outer: SafetyClaimScope, inner: SafetyClaimScope): boolean {
  if (outer.kind === 'all') return true;
  if (outer.kind !== inner.kind) return false;
  if (outer.kind === 'package' && inner.kind === 'package' && outer.packageId !== inner.packageId) {
    return false;
  }
  if (!('trimIds' in outer) || !('trimIds' in inner)) return false;
  return inner.trimIds.every(t => outer.trimIds.includes(t));
}

function shapeScopeMatches(shape: FieldEvidence, availability: FieldEvidence | null): boolean {
  if (shape.state !== 'short' || shape.entries.length === 0) return false;
  if (shape.entries.some(e => e.claim.appliesTo.scope.kind === 'all')) return true;
  if (!availability || availability.state !== 'partial' || availability.entries.length === 0) return false;
  return availability.entries.every(avail =>
    shape.entries.some(sh =>
      sh.claim.appliesTo.versionId === avail.claim.appliesTo.versionId &&
      coversScope(sh.claim.appliesTo.scope, avail.claim.appliesTo.scope),
    ),
  );
}

export function hardwareEvidence(car: CarModel, field: HardwareField): Evidence {
  const old = legacyEvidence(car, field);
  const evidence = resolveFieldEvidence(car, hardwareKey(field));
  const shape = field === 'curtainStandard' ? resolveFieldEvidence(car, 'hardware.airbags.curtainType') : null;
  if (shape && shape.state === 'unknown') {
    if (old.state === 'unknown' && old.reason.includes('短气帘与贯穿标配标签冲突')) return old;
    return unknown(shape.reason);
  }
  if (field === 'curtainStandard' && shape && shapeScopeMatches(shape, evidence)) {
    if (evidence && evidence.state === 'unknown') return unknown(evidence.reason);
    if (car.safetyTags.includes('standard-curtain-airbag')) {
      return unknown('短气帘与贯穿标配标签冲突，见原注');
    }
    if (evidence?.state === 'standard') {
      return { state: 'present', scope: 'short', reason: '全系标配 · 短气帘（非完整贯穿）' };
    }
    if (old.state === 'present' && old.scope === 'short') return old;
    return { state: 'present', scope: 'short', reason: '短气帘 · 非完整贯穿' };
  }
  if (!evidence) return old;
  if (evidence.state === 'unknown') return unknown(evidence.reason);
  // Only details expose new conclusions. Summary badges can only retain or
  // weaken an existing assertion, never promote a boolean.
  if (old.state === 'absent' && evidence.state === 'absent') return old;
  if (old.state === 'present' && (old.scope === evidence.state ||
      (old.scope === 'short' && (evidence.state === 'partial' || evidence.state === 'standard')))) return old;
  return unknown('具体配置范围见字段证据');
}

function legacyEvidence(car: CarModel, field: HardwareField): Evidence {
  const { airbags, activeSafety } = car.hardware;
  const value = field === 'aebStandard' || field === 'l2Standard' || field === 'blindSpotWarning'
    ? activeSafety[field] : airbags[field];
  const tag = standardTags[field];
  const tagged = tag && car.safetyTags.includes(tag);

  if (field === 'curtainStandard') {
    const shape = airbags.curtainType;
    if (value) {
      if (shape === 'none' || shape === 'high-trim-only') {
        return unknown('形态与标配记录冲突，覆盖待核实');
      }
      if (shape === 'short') {
        if (tagged) return unknown('短气帘与贯穿标配标签冲突，见原注');
        return { state: 'present', scope: 'short', reason: '全系标配 · 短气帘（非完整贯穿）' };
      }
    } else {
      if (shape === 'full' || tagged) {
        return unknown('形态与标配记录冲突，覆盖待核实');
      }
      if (shape === 'short') return { state: 'present', scope: 'short', reason: '短气帘 · 非完整贯穿' };
      if (shape === 'none') return { state: 'absent', reason: '档案明确记录无侧气帘' };
      if (shape === 'high-trim-only') return { state: 'present', scope: 'partial', reason: '仅高配' };
      // 两个数量的差值不能确定缺少的是哪一种气囊。
      return unknown('覆盖待核实');
    }
  }
  if (value === undefined) return unknown('未记录');
  if (!value) return unknown(tagged ? '标配标签与记录冲突，见原注' : '见原注');
  if (reviewed(car) && tagged) {
    return { state: 'present', scope: 'standard', reason: '限本档所列版本' };
  }
  return unknown(field === 'curtainStandard'
    ? '侧气帘有记录 · 覆盖待核实' : '有记录 · 范围待核实');
}

export function dltEvidence(status: DltStatus): Evidence {
  if (status === 'yes') return { state: 'present', scope: 'row', reason: '配备 DLT' };
  if (status === 'no') return { state: 'absent', reason: 'DLT' };
  return unknown('DLT 状态未知');
}

export function batteryEvidence(car: CarModel): Evidence | null {
  const battery = car.hardware.batterySafety;
  if (!battery) return car.energyType === 'ice'
    ? { state: 'na', reason: '纯燃油车型' } : unknown('电池资料未提供');
  if (car.energyType === 'ice') return unknown('能源类型与电池记录冲突');
  if (battery.chemistry === '未知' && battery.packProtection === '待群友补充') {
    return unknown('电池资料待核实');
  }
  return null;
}

export function positive(n?: number): n is number {
  return typeof n === 'number' && Number.isFinite(n) && n > 0;
}

export function airbagCount(n: number) {
  return positive(n) ? `${n} 个` : '未知';
}

export function visibleCounts(car: CarModel) {
  const { baseCount, testedCount } = car.hardware.airbags;
  return {
    baseCount: resolveFieldEvidence(car, 'hardware.airbags.baseCount')?.state === 'unknown' ? 0 : baseCount,
    testedCount: resolveFieldEvidence(car, 'hardware.airbags.testedCount') ? 0 : testedCount,
  };
}

function formatBaseCount(car: CarModel, baseCount: number) {
  return positive(baseCount) && !reviewed(car) ? `${airbagCount(baseCount)}（待核实）` : airbagCount(baseCount);
}

export function baseAirbagCount(car: CarModel) {
  return formatBaseCount(car, visibleCounts(car).baseCount);
}

export function airbagText(car: CarModel) {
  const { baseCount, testedCount } = visibleCounts(car);
  if (!positive(baseCount) && !positive(testedCount)) return '未知';
  return `最低配 ${formatBaseCount(car, baseCount)} · 档案记录 ${airbagCount(testedCount)}`;
}

export function percentage(value: number | null | undefined, missing = '暂无比例') {
  return typeof value === 'number' && Number.isFinite(value) && value >= 0 && value <= 100
    ? `${value}%` : missing;
}

// Only the explicit catalog notes below identify a tested vehicle's price.
// A single value, a report, or a passing mention of a test cannot establish that scope.
function testedPriceSource({ msrpMin, msrpMax, note }: PriceInfo) {
  if (!positive(msrpMin) || !positive(msrpMax) || msrpMin > msrpMax || !note) return null;
  if (note === '中保研送测车型官方新车指导价（全系指导价区间及终端行情待群友补充）') return '中保研';
  if (note === 'C-NCAP 送测车型官方指导价（全系区间及终端行情待群友补充）') return 'C-NCAP';
  const sample = /^中保研送测车（[^（）\r\n]+）官方指导价 (\d+(?:\.\d+)?) 万元；全系指导价区间及终端行情待群友补充$/.exec(note);
  return sample && msrpMin === msrpMax && Number(sample[1]) === msrpMin ? '中保研' : null;
}

export function isTestedPrice(price: PriceInfo) {
  return testedPriceSource(price) !== null;
}

export function priceBasis(price: PriceInfo) {
  const source = testedPriceSource(price);
  const single = positive(price.msrpMin) && price.msrpMin === price.msrpMax;
  return { source, label: source ? '送测车指导价' : single ? '记录指导价' : '指导价' };
}

export function priceLabel(price: PriceInfo) {
  return priceBasis(price).label;
}

export function formatOtd({ referenceOtdMin: min, referenceOtdMax: max, note }: PriceInfo) {
  if (!positive(min) || !positive(max) || min > max) return null;
  // Only qualify an explicit on-road price note. A quoted starting amount must match this range.
  const history = note?.match(/(?:^|[。、，；])落地(?:价|\s*(\d+(?:\.\d+)?)\s*万出头)仅供历史参考。?$/);
  const historical = history && (!history[1] || Number(history[1]) === min);
  return historical
    ? { label: '历史落地约', amount: `${min}–${max} 万` }
    : { label: '落地约', amount: `${min.toFixed(1)}–${max.toFixed(1)} 万` };
}

export function otdText(price: PriceInfo) {
  const otd = formatOtd(price);
  return otd ? `${otd.label} ${otd.amount}` : null;
}
