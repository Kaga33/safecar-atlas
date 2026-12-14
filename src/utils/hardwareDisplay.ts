import { resolveFieldEvidence } from './fieldEvidence';
import type { SafetyHardwareKey, CarModel, DltStatus, PriceInfo, SafetyTagId } from '../types/car';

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

const standardTags: Partial<Record<HardwareField, SafetyTagId>> = {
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

export function hardwareEvidence(car: CarModel, field: HardwareField): Evidence {
  const old = legacyEvidence(car, field);
  const evidence = resolveFieldEvidence(car, hardwareKey(field));
  const shape = field === 'curtainStandard' && resolveFieldEvidence(car, 'hardware.airbags.curtainType');
  if (shape && shape.state === 'unknown') return unknown(shape.reason);
  if (!evidence) return old;
  if (evidence.state === 'unknown') return unknown(evidence.reason);
  // Only details expose new conclusions. Summary badges can only retain or
  // weaken an existing assertion, never promote a boolean.
  if (old.state === 'absent' && evidence.state === 'absent') return old;
  if (old.state === 'present' && (old.scope === evidence.state ||
      (old.scope === 'short' && evidence.state === 'partial'))) return old;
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
    if ((shape && (shape === 'full') !== value) || (tagged && !value)) {
      return unknown('形态与标配记录冲突，覆盖待核实');
    }
    if (shape === 'short') return { state: 'present', scope: 'short', reason: '短气帘 · 非完整贯穿' };
    if (shape === 'none') return { state: 'absent', reason: '档案明确记录无侧气帘' };
    if (shape === 'high-trim-only') return { state: 'present', scope: 'partial', reason: '仅高配' };
    // 两个数量的差值不能确定缺少的是哪一种气囊。
    if (!value) return unknown('覆盖待核实');
  }
  if (value === undefined) return unknown('未记录');
  if (!value) return unknown(tagged ? '标配标签与记录冲突，见原注' : '见原注');
  if (reviewed(car) && tagged) {
    return { state: 'present', scope: 'standard', reason: '按档案标配 · 已核验档案与标配标签' };
  }
  return unknown(field === 'curtainStandard'
    ? '贯穿气帘有记录 · 范围待核实' : '有记录 · 范围待核实');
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

export function airbagText(car: CarModel) {
  const { baseCount, testedCount } = visibleCounts(car);
  if (!positive(baseCount) && !positive(testedCount)) return '未知';
  return `最低配 ${airbagCount(baseCount)} · 档案记录 ${airbagCount(testedCount)}`;
}

export function percentage(value: number | null | undefined, missing = '暂无比例') {
  return typeof value === 'number' && Number.isFinite(value) && value >= 0 && value <= 100
    ? `${value}%` : missing;
}

export function priceLabel(price: PriceInfo) {
  return positive(price.msrpMin) && price.msrpMin === price.msrpMax ? '记录指导价' : '指导价';
}

export function otdText({ referenceOtdMin: min, referenceOtdMax: max }: PriceInfo) {
  return positive(min) && positive(max) && min <= max
    ? `落地约 ${min.toFixed(1)}–${max.toFixed(1)} 万` : null;
}
