import sharedRules from '../../scripts/shared_rules.json';
import { check, only, record, type Kind, type Status } from './teamContract';

// The server supplies curated briefs. No answer text, uploads or respondent metadata.
export type Pick = 'use' | 'hold' | 'skip';
export type SurveyAction = 'suggest_yes' | 'suggest_no' | 'approve' | 'reject' | 'reopen';
export type Observation = {
  label: string;
  summary: string;
  scope: 'limited' | 'missing' | 'reference' | 'comparable';
  fields: string[];
  // Only for a like-for-like observation. Never a value to insert in a car.
  expected?: number | string | boolean;
};
export type Brief = {
  car: string;
  topic: string;
  scope: string;
  legacy: boolean;
  overseas: boolean;
  targets: string[];
  separate: string[];
  names: string[];
  points: Observation[];
  links: { label: string; url: string }[];
};
export type RelatedDraft = {
  archived?: boolean;
  id: string;
  rev: number;
  kind: Kind;
  status: Status;
  car: string;
  relation: 'target' | 'possible' | 'separate' | 'overseas';
  yearWarning?: string;
  sameSource?: boolean;
  fields: { point: number; path: string; value: string | number | boolean | null;
    result: 'different' | 'matches' | 'limited' | 'check' }[];
};
export type Opinion = {
  rev: number;
  name: string;
  action: SurveyAction;
  picks: Pick[];
  note: string;
  basedOn: number;
  updated: number;
  stale: boolean;
  sameSource?: boolean;
};
export type SurveyCase = {
  number: number;
  rev: number;
  context: string;
  brief: Brief;
  related: RelatedDraft[];
  suggestions: Opinion[];
  final?: Opinion;
  returned?: Opinion;
  history?: Opinion[];
  frozen: boolean;
  release?: import('./teamPublication').Release;
};
export type SurveyBoard = { cases: SurveyCase[] };
export type SurveyReceipt = { number: number; rev: number; operation: string; action: SurveyAction };

const allowedFields = new Set([
  'price.msrpMin', 'price.msrpMax', 'hardware.airbags.baseCount', 'hardware.airbags.testedCount',
  'hardware.airbags.curtainStandard', 'hardware.airbags.curtainType', 'hardware.airbags.knee',
  'hardware.airbags.center', 'hardware.airbags.rearSide', 'hardware.seatbelts.front.type',
  'hardware.seatbelts.rear.type', 'hardware.activeSafety.aebStandard', 'hardware.activeSafety.l2Standard',
  'energyType', 'modelYear', 'generation', 'agency',
  'fix.testYear', 'fix.iihsSummary.smallOverlapFront', 'fix.iihsSummary.moderateOverlapFront',
  'fix.iihsSummary.sideImpact', 'fix.iihsSummary.crashPrevention', 'fix.iihsSummary.headlights',
]);

const sourceHosts = new Set([
  'www.ftms.com.cn', 'www.dongfeng-nissan.com.cn', 'www.nissanusa.com',
  ...Object.values(sharedRules.reportPaths).map(([host]) => host),
]);
export function sourceAllowed(raw: unknown): raw is string {
  if (typeof raw !== 'string' || raw.length > 420 ||
    !/^https:\/\/[a-z0-9.-]+\/[A-Za-z0-9./_-]+(?:#page=[1-9]\d{0,3})?$/.test(raw)) return false;
  try {
    const url = new URL(raw);
    return raw === url.href && sourceHosts.has(url.hostname) &&
      url.pathname.length > 1 && !url.pathname.includes('//') && (!url.hash || url.pathname.endsWith('.pdf'));
  } catch {
    return false;
  }
}

export function readable(value: unknown, limit: number): value is string {
  return typeof value === 'string' && value.length <= limit && !!value.trim() &&
    !/[\x00-\x09\x0b-\x1f\x7f\u202a-\u202e\u2066-\u2069]|[@＠]|(?:\d[\s-]*){11}|https?:\/\/|www\.|[\\/]{2}|[a-z]:[\\/]/i.test(value);
}

export function validateBrief(value: unknown): asserts value is Brief {
  const invalid = '核对单格式不正确，请联系站长';
  only(value, ['car','topic','scope','legacy','overseas','targets','separate','names','points','links']);
  check(readable(value.car, 65) && readable(value.topic, 70) && readable(value.scope, 240) &&
    typeof value.legacy === 'boolean' && typeof value.overseas === 'boolean', invalid);
  for (const list of [value.targets, value.separate, value.names]) {
    check(Array.isArray(list) && list.length <= 20 && list.every(t => readable(t, 96)) &&
      new Set(list).size === list.length, invalid);
  }
  check(Array.isArray(value.points) && value.points.length > 0 && value.points.length <= 16, invalid);
  for (const point of value.points) {
    only(point, ['label','summary','scope','fields','expected']);
    check(readable(point.label, 52) && readable(point.summary, 360) &&
      typeof point.scope === 'string' && ['missing','limited','reference','comparable'].includes(point.scope) &&
      Array.isArray(point.fields) && point.fields.length <= 8 &&
      point.fields.every(key => typeof key === 'string' && allowedFields.has(key)) &&
      new Set(point.fields).size === point.fields.length, invalid);
    const v = point.expected;
    if (point.scope === 'comparable') {
      check(point.fields.length === 1 && !value.overseas && (typeof v === 'boolean' ||
        (typeof v === 'number' && Number.isFinite(v)) || readable(v, 40)), invalid);
    } else check(v === undefined, invalid);
  }
  check(Array.isArray(value.links) && value.links.length > 0 && value.links.length <= 8, invalid);
  for (const link of value.links) {
    only(link, ['label','url']);
    check(readable(link.label, 84) && sourceAllowed(link.url), invalid);
  }
}

export function validPicks(brief: Brief, picks: unknown): picks is Pick[] {
  return Array.isArray(picks) && picks.length === brief.points.length &&
    brief.points.every((point, i) => picks[i] === 'hold' || picks[i] === 'skip' ||
      (picks[i] === 'use' && point.scope !== 'missing'));
}

function folded(name: string) {
  return name.normalize('NFKC').toLowerCase().replace(/[\s·()_-]/g, '');
}
export function relationTo(brief: Brief, target: string, fields: Record<string, unknown>) {
  if (brief.separate.includes(target)) return 'separate';
  if (brief.targets.includes(target)) return brief.overseas ? 'overseas' : 'target';
  if (typeof fields.brand !== 'string' || typeof fields.model !== 'string') return;
  const make = folded(fields.brand), model = folded(fields.model);
  const name = model.startsWith(make) ? model : make + model;
  if (make && model && brief.names.some(alias => folded(alias) === name))
    return brief.overseas ? 'overseas' : 'possible';
}

export function comparePoints(brief: Brief, relation: RelatedDraft['relation'], fields: Record<string, unknown>) {
  const matches: RelatedDraft['fields'] = [];
  if (relation === 'separate') return matches;
  brief.points.forEach((point, i) => {
    for (const key of point.fields) {
      if (!Object.hasOwn(fields, key)) continue;
      const value = fields[key];
      if (value !== null && typeof value !== 'boolean' && typeof value !== 'string' &&
        !(typeof value === 'number' && Number.isFinite(value))) continue;
      const comparable = relation === 'target' && point.scope === 'comparable' &&
        value !== null && value !== 'unknown' && value !== '待核实';
      const result = comparable ? (value === point.expected ? 'matches' : 'different')
        : point.scope === 'missing' || point.scope === 'limited' ? 'limited' : 'check';
      matches.push({ point: i, path: key, value, result });
    }
  });
  return matches;
}

export function relatedLabel(row: RelatedDraft): string {
  if (row.relation === 'separate') return '年款或版本不同';
  if (row.yearWarning) return '报告年份需核对';
  if (row.relation === 'overseas') return '跨市场参考';
  if (row.fields.some(f => f.result === 'different')) return '同项数值不同';
  if (row.fields.some(f => f.result === 'limited')) return '证据范围不足';
  if (row.relation === 'possible') return '同车系待核';
  return row.fields.length ? '相同字段待核' : '同车其他资料';
}

export function stage(item: SurveyCase) {
  if (item.frozen && item.final?.action==='approve' && item.release)
    return item.release.outcome==='listed' ? '已收录 · 历史问卷' : '已通过 · 待专项复核';
  if (item.frozen) return '目录已变化';
  if (item.final) return item.final.stale ? '资料变化需重核' :
    item.final.action === 'approve' ? '已通过 · 收录待核对' : '已拒绝';
  const usable = item.suggestions.filter(s => !s.stale);
  if (usable.length) return '待站长决定';
  if (item.suggestions.length) return '需重新初审';
  return item.returned ? '已退回初审' : '待初审';
}

// The owner resolves each number against the original consent on the offline device.
// A suggestion, a stale decision, and a reopened item confer no publishing credit.
export function creditedPoints(item: SurveyCase) {
  const decision = item.final;
  if (item.frozen || decision?.action !== 'approve' || decision.stale) return [];
  return item.brief.points.filter((_, i) => decision.picks[i] === 'use').map(p => p.label);
}

export function creditManifest(board: SurveyBoard) {
  return {
    schema: 'SafeCarSurveyCreditsV1',
    asOf: new Date().toISOString(),
    approved: board.cases.flatMap(item => {
      const labels = creditedPoints(item);
      return labels.length ? [{ number: item.number, rev: item.rev, labels }] : [];
    }),
  };
}

export function checkBoard(raw: unknown): asserts raw is SurveyBoard {
  const invalid = '问卷信息不完整，请刷新核对';
  check(record(raw) && Array.isArray(raw.cases), invalid);
  const seen = new Set<number>();
  for (const c of raw.cases) {
    check(c && Number.isSafeInteger(c.number) && c.number > 0 && !seen.has(c.number) &&
      Number.isSafeInteger(c.rev) && c.rev >= 0 && typeof c.frozen === 'boolean' &&
      typeof c.context === 'string' && /^[0-9a-f]{64}$/.test(c.context) &&
      Array.isArray(c.related) && Array.isArray(c.suggestions), invalid);
    seen.add(c.number);
    validateBrief(c.brief);
    for (const row of c.related) {
      check(row && typeof row.id === 'string' && typeof row.car === 'string' &&
        (row.yearWarning === undefined || readable(row.yearWarning, 180)) &&
        Number.isSafeInteger(row.rev) && row.rev > 0 && Array.isArray(row.fields) &&
        ['target','possible','separate','overseas'].includes(row.relation), invalid);
      for (const f of row.fields) {
        check(f && Number.isInteger(f.point) && c.brief.points[f.point]?.fields.includes(f.path) &&
          ['different','matches','limited','check'].includes(f.result) &&
          (f.value === null || ['string','boolean','number'].includes(typeof f.value)), invalid);
      }
    }
    if (c.final) check(['approve','reject'].includes(c.final.action), invalid);
    if (c.release !== undefined) check(c.frozen && c.final?.action === 'approve' && c.final.rev === c.rev &&
      record(c.release) && ['listed','protected','year'].includes(c.release.outcome) &&
      typeof c.release.carId === 'string' && /^[a-z0-9_-]{1,90}$/.test(c.release.carId),invalid);
    if (c.returned) check(c.returned.action === 'reopen', invalid);
    check(!c.history || Array.isArray(c.history), invalid);
    for (const s of c.suggestions) check(s && ['suggest_yes','suggest_no'].includes(s.action), invalid);
    const opinions = [...c.suggestions, ...(c.history ?? [])];
    if (c.final) opinions.push(c.final);
    if (c.returned) opinions.push(c.returned);
    for (const opinion of opinions) {
      check(opinion && Number.isSafeInteger(opinion.rev) && opinion.rev > 0 && opinion.rev <= c.rev &&
        typeof opinion.stale === 'boolean' && typeof opinion.name === 'string' &&
        typeof opinion.note === 'string' && Array.isArray(opinion.picks) &&
        ['approve','reject','reopen','suggest_yes','suggest_no'].includes(opinion.action), invalid);
      if (opinion.action === 'approve' || opinion.action === 'suggest_yes' || opinion.action === 'suggest_no') {
        check(validPicks(c.brief, opinion.picks) &&
          opinion.picks.includes('use') === (opinion.action !== 'suggest_no'), invalid);
      } else check(!opinion.picks.length, invalid);
    }
  }
}
