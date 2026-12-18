import data from '../data/cars.json';
import type { CarCatalogData, ReferenceLink, TestAgency } from '../types/car';
import { officialReport } from '../utils/fieldEvidence';
import { powerNames } from '../utils/versionRelease';
import { versionSourceIssue } from './versionPreview';
import {
  createBlankNewCarDraft,
  hasConflictingStandardCurtainTag,
  validateReferenceUrlHint,
} from './formHints';
import type { CarDraftModel } from './types';

declare const __TEAM_BASE__: string;
declare const __TEAM_HOSTS__: string[];
export const catalog = (data as CarCatalogData).cars;
export const teamBase = typeof __TEAM_BASE__ === 'string' ? __TEAM_BASE__ : '';
export type Member = {
  id: string;
  name: string;
  role: 'admin' | 'contributor';
  active: number;
  generation: number;
};
export type Identity = { user: Member; csrf: string; expires: number; base: string };
export type Kind = 'edit_car' | 'new_car' | 'report' | 'version';
export type Status = 'draft' | 'submitted' | 'reviewing' | 'returned' | 'accepted' | 'rejected' | 'cancelled';
export type Action =
  'save' | 'submit' | 'withdraw' | 'start' | 'return' | 'accept' | 'reject' | 'cancel' | 'archive';
export const labels: Record<Status, string> = {
  draft: '草稿',
  submitted: '待开审',
  reviewing: '审核中',
  returned: '待修改',
  accepted: '已采纳 · 未发布',
  rejected: '未采纳',
  cancelled: '已撤销',
};
export type Payload = { title: string; note: string; fields: Record<string, unknown> };
export type Card = {
  id: string;
  rev: number;
  base: string;
  kind: Kind;
  target: string;
  author: string;
  name: string;
  title: string;
  status: Status;
  updated: number;
};
export type Entry = Card & { payload: Payload; reason: string; authorActive: number };
export type Revision = { rev: number; action: Action; name: string; reason: string; updated: number };

export class Problem extends Error {
  constructor(
    message: string,
    readonly status = 400,
  ) {
    super(message);
  }
}
export function check(condition: unknown, message: string, status = 400): asserts condition {
  if (!condition) throw new Problem(message, status);
}
export function record(val: unknown): val is Record<string, unknown> {
  return typeof val === 'object' && val !== null && !Array.isArray(val);
}
export function validMember(val: unknown): val is Member {
  return (
    record(val) &&
    typeof val.id === 'string' &&
    !!val.id &&
    typeof val.name === 'string' &&
    !!val.name.trim() &&
    (val.role === 'admin' || val.role === 'contributor') &&
    (val.active === 1 || val.active === 0) &&
    typeof val.generation === 'number' &&
    Number.isSafeInteger(val.generation) &&
    val.generation > 0
  );
}
export function validIdentity(val: unknown): val is Identity {
  return (
    record(val) &&
    validMember(val.user) &&
    val.user.active === 1 &&
    typeof val.base === 'string' &&
    !!val.base &&
    typeof val.csrf === 'string' &&
    !!val.csrf &&
    typeof val.expires === 'number' &&
    Number.isSafeInteger(val.expires) &&
    val.expires > 0
  );
}
export function only(value: unknown, names: string[]): asserts value is Record<string, unknown> {
  check(record(value) && Object.keys(value).every((k) => names.includes(k)), '包含不支持的字段');
}
export function text(value: unknown, limit: number, required = false): string {
  check(
    typeof value === 'string' &&
      value.length <= limit &&
      !/[\x00-\x09\x0b-\x1f\x7f]/.test(value) &&
      (!required || value.trim()),
    '请填写有效内容，最多 ' + limit + ' 字',
  );
  return value;
}
export function isId(v: unknown): v is string {
  return (
    typeof v === 'string' && /^[a-f0-9]{8}-[a-f0-9]{4}-4[a-f0-9]{3}-[89ab][a-f0-9]{3}-[a-f0-9]{12}$/.test(v)
  );
}
export const editable = (s: Status) => s === 'draft' || s === 'returned';
export function nextStatus(
  status: Status,
  action: Action,
  own: boolean,
  admin: boolean,
  authorActive = true,
): Status {
  if (own && !admin) {
    if (editable(status)) {
      if (action === 'save') return 'draft';
      if (action === 'submit') return 'submitted';
      if (action === 'cancel') return 'cancelled';
    }
    if (status === 'submitted' && action === 'withdraw') return 'draft';
  }
  if (!own && admin) {
    if (!authorActive && editable(status) && action === 'archive') return 'cancelled';
    if (status === 'submitted' && action === 'start') return 'reviewing';
    if (status === 'reviewing') {
      if (action === 'return') return 'returned';
      if (action === 'accept') return 'accepted';
      if (action === 'reject') return 'rejected';
    }
  }
  throw new Problem('当前身份或进度不允许此操作，请刷新', 403);
}

// Only the editable leaves travel to D1. Never accept a client-supplied catalog snapshot.
type Rule = (v: unknown) => boolean;
const oneOf =
  (...choices: unknown[]): Rule =>
  (v) =>
    choices.includes(v);
const tri = oneOf(true, false, null);
const short: Rule = (v) => typeof v === 'string' && v.length <= 500;
export const teamAirbagLimit = 50;
const count: Rule = (v) =>
  v === null || (typeof v === 'number' && Number.isInteger(v) && v >= 0 && v <= teamAirbagLimit);
export const teamPriceLimit = 100000;
const money: Rule = (v) => typeof v === 'number' && Number.isFinite(v) && v >= 0 && v <= teamPriceLimit;
const belt = oneOf('火药双预紧限力', '电机预紧限力', '火药预紧限力', '仅限力式', '普通锁止式', '待核实');
const common: Record<string, Rule> = {
  'price.msrpMin': money,
  'price.msrpMax': money,
  'price.note': short,
  keywords: (v) =>
    Array.isArray(v) && v.length <= 60 && v.every((s) => typeof s === 'string' && s.trim() && s.length <= 80),
  dataSourceNote: (v) => v === null || short(v),
  'hardware.airbags.baseCount': count,
  'hardware.airbags.testedCount': count,
  'hardware.airbags.curtainStandard': tri,
  'hardware.airbags.knee': tri,
  'hardware.airbags.center': tri,
  'hardware.airbags.rearSide': tri,
  'hardware.airbags.curtainType': oneOf('full', 'short', 'high-trim-only', 'none', 'unknown'),
  'hardware.airbags.note': short,
  'hardware.seatbelts.front.type': belt,
  'hardware.seatbelts.rear.type': belt,
  'hardware.activeSafety.aebStandard': tri,
  'hardware.activeSafety.l2Standard': tri,
  'groupAdvice.oneLiner': short,
  'groupAdvice.recommendedTrim': short,
  safetyTags: Array.isArray,
  referenceLinks: Array.isArray,
};
const identity: Record<string, Rule> = {
  brand: short,
  model: short,
  energyType: oneOf('ice', 'hybrid', 'ev'),
  bodyType: oneOf('sedan', 'suv', 'mpv'),
};
function rules(kind: Kind) {
  return kind === 'new_car' ? { ...identity, ...common } : common;
}
export function original(kind: Kind, target: string) {
  if (kind === 'new_car') {
    check(/^car-[a-f0-9]{32}$/.test(target) && !catalog.some((c) => c.id === target), '新增车型编号无效');
    return createBlankNewCarDraft(target.slice(4));
  }
  const car = catalog.find((c) => c.id === target);
  check(car, '未找到该车型');
  return car as CarDraftModel;
}
export function valueAt(car: CarDraftModel, path: string): unknown {
  return path.split('.').reduce<unknown>((x, k) => (record(x) ? x[k] : undefined), car);
}
const same = (a: unknown, b: unknown) => JSON.stringify(a) === JSON.stringify(b);
export function fieldsFor(kind: Kind, car: CarDraftModel): Payload['fields'] {
  const base = original(kind, car.id);
  const fields: Payload['fields'] = {};
  for (const key of Object.keys(rules(kind))) {
    const value = valueAt(car, key);
    if (!same(value, valueAt(base, key)) || (kind === 'new_car' && Object.hasOwn(identity, key))) {
      fields[key] = value ?? null;
    }
  }
  return fields;
}
function validateLinks(before: ReferenceLink[], after: ReferenceLink[], hosts: readonly string[]) {
  check(after.length <= before.length + 10, '每份申请最多新增 10 条来源');
  check(same(before, after.slice(0, before.length)), '原有来源不能删除或替换');
  for (const item of after.slice(before.length)) {
    only(item, ['url', 'label', 'type']);
    text(item.label, 100, true);
    const url = text(item.url, 1024, true);
    check(
      oneOf('official-spec', 'ciasi', 'cncap', 'iihs', 'euroncap', 'teardown', 'other')(item.type),
      '请选择外链类型',
    );
    const issue = validateReferenceUrlHint(url) || versionSourceIssue(url, hosts);
    check(!issue, issue);
  }
}
export function teamReferenceIssue(before: ReferenceLink[], after: ReferenceLink[]) {
  try {
    validateLinks(before, after, __TEAM_HOSTS__);
    return '';
  } catch (error) {
    if (error instanceof Problem) return error.message;
    throw error;
  }
}
export function materialize(
  kind: Kind,
  target: string,
  fields: Payload['fields'],
  hosts: readonly string[] = __TEAM_HOSTS__,
) {
  const before = original(kind, target);
  const car = structuredClone(before);
  const permitted = rules(kind);
  only(fields, Object.keys(permitted));
  for (const [path, value] of Object.entries(fields)) {
    check(permitted[path](value), '资料格式或数值不正确，请检查表单');
    const parts = path.split('.');
    const end = parts.pop()!;
    const part = parts.reduce(
      (obj, k) => obj[k] as Record<string, unknown>,
      car as unknown as Record<string, unknown>,
    );
    if (path === 'dataSourceNote' && value === null) delete part[end];
    else part[end] = value;
  }
  if ('referenceLinks' in fields) validateLinks(before.referenceLinks, car.referenceLinks, hosts);
  if ('safetyTags' in fields) {
    check(
      before.safetyTags.includes('standard-curtain-airbag') &&
        same(
          car.safetyTags,
          before.safetyTags.filter((t) => t !== 'standard-curtain-airbag'),
        ) &&
        hasConflictingStandardCurtainTag({ ...car, safetyTags: before.safetyTags }),
      '不可修改核验标签',
    );
  }
  const ab = car.hardware.airbags;
  check(!hasConflictingStandardCurtainTag(car), '请先移除冲突的标配气帘标签');
  check(
    !(ab.curtainStandard && ['none', 'high-trim-only'].includes(ab.curtainType ?? '')) &&
      !(ab.curtainStandard === false && ab.curtainType === 'full'),
    '请核对气帘形态和标配状态',
  );
  check(!car.price.msrpMax || car.price.msrpMin <= car.price.msrpMax, '指导价下限不能大于上限');
  return car;
}
export function validatePayload(
  kind: Kind,
  target: string,
  raw: unknown,
  submit: boolean,
  hosts: readonly string[] = __TEAM_HOSTS__,
): Payload {
  only(raw, ['title', 'note', 'fields']);
  const title = text(raw.title, 100, true).trim();
  const note = text(raw.note, 1200, submit).trim();
  const fields = raw.fields;
  check(record(fields), '请填写变更');
  if (kind === 'version') {
    original(kind, target);
    only(fields, ['modelYear', 'generation', 'power', 'trim', 'sourceUrl']);
    const { modelYear, generation, power, trim } = fields;
    check(
      modelYear === 'unknown' ||
        (typeof modelYear === 'number' &&
          Number.isInteger(modelYear) &&
          modelYear >= 1000 &&
          modelYear <= 9999),
      '年款须为四位年份，不确定请留空',
    );
    check(
      generation === 'unknown' ||
        (typeof generation === 'number' && Number.isSafeInteger(generation) && generation > 0),
      '代际须为正整数，不确定请留空',
    );
    check(typeof power === 'string' && Object.hasOwn(powerNames, power), '请选择动力类型');
    const config = trim === null ? null : text(trim, 120, true).trim();
    const sourceUrl = text(fields.sourceUrl, 1024, submit).trim();
    const issue = versionSourceIssue(sourceUrl, hosts);
    check(!issue, issue);
    check(
      !submit || modelYear !== 'unknown' || generation !== 'unknown' || power !== 'unknown' || config,
      '请至少填写一项有依据的版本资料',
    );
    return { title, note, fields: { modelYear, generation, power, trim: config, sourceUrl } };
  }
  if (kind === 'report') {
    original(kind, target);
    only(fields, ['agency', 'reportUrl']);
    const agency = text(fields.agency, 20, true) as TestAgency;
    const reportUrl = text(fields.reportUrl, 1024, true);
    check(officialReport({ agency, reportUrl }), '请选择对应机构并填写该机构的官方报告详情链接');
    return { title, note, fields: { agency, reportUrl } };
  }
  const car = materialize(kind, target, fields, hosts);
  if (kind === 'new_car') {
    check(
      Object.keys(identity).every((k) => Object.hasOwn(fields, k)) && car.brand.trim() && car.model.trim(),
      '新车型请明确填写品牌、车型、能源和车身形式',
    );
  }
  const safe = fieldsFor(kind, car);
  check(!submit || Object.keys(safe).length > 0, '未修改车型资料，请补充后再提交');
  return { title, note, fields: safe };
}
