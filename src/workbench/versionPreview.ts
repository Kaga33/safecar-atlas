import { powerNames } from '../utils/versionRelease';
import type { Proposal, ReportTarget, TeamVersion } from './api';

export const versionGroups = { series: '车系与申请', identity: '年款与动力', evidence: '来源与依据' };
export type VersionGroup = keyof typeof versionGroups;

const fields = { power: '适用动力', modelYear: '年款', generation: '代际', trim: '配置名称' };
type Field = keyof typeof fields;

function display(v: Pick<Proposal, Field>, field: Field) {
  switch (field) {
    case 'power': return powerNames[v.power];
    case 'modelYear': return v.modelYear === 'unknown' ? '待核实' : v.modelYear + '款';
    case 'generation': return v.generation === 'unknown' ? '待核实' : '第' + v.generation + '代';
    case 'trim': return v.trim?.trim() || '待核实';
  }
}

// Check the original spelling, before a URL parser can discard a port or normalize the host.
export function versionSourceIssue(raw: string, hosts?: readonly string[]) {
  const value = raw.trim();
  if (!value) return '';
  const parts = /^https:\/\/([a-z0-9.-]+)\/([^\s\\?#]+)$/.exec(value);
  if (!parts) return '请使用 HTTPS 详情页，域名用小写，不带端口、问号或井号。';
  if (hosts && !hosts.includes(parts[1])) return '该来源域名暂未收录，请换用支持的公开来源或联系站长。';
  try {
    const path = decodeURIComponent(parts[2]);
    if (path.replaceAll('/', '').trim() && !/[\\?#%\p{C}]/u.test(path) &&
        !path.split('/').some(s => s === '.' || s === '..')) return '';
  } catch { /* Invalid percent encoding. */ }
  return '请填写有效的公开详情页链接。';
}

// A review file is an exact projection, never a partial version or a car patch.
export function isTeamVersion(fields: Record<string, unknown>, hosts?: readonly string[]): fields is TeamVersion {
  const { generation, modelYear, power, trim, sourceUrl } = fields;
  return Object.keys(fields).length === 5 &&
    (generation === 'unknown' || (typeof generation === 'number' && Number.isSafeInteger(generation) && generation > 0)) &&
    (modelYear === 'unknown' || (typeof modelYear === 'number' && Number.isInteger(modelYear) && modelYear >= 1000 && modelYear <= 9999)) &&
    typeof power === 'string' && Object.hasOwn(powerNames, power) &&
    (trim === null || (typeof trim === 'string' && !!trim && trim === trim.trim() && trim.length <= 120 &&
      !/[\p{C}\p{Z}]/u.test(trim.replaceAll(' ', '')))) &&
    (generation !== 'unknown' || modelYear !== 'unknown' || power !== 'unknown' || trim !== null) &&
    typeof sourceUrl === 'string' && !!sourceUrl && sourceUrl === sourceUrl.trim() && sourceUrl.length <= 1024 &&
    !versionSourceIssue(sourceUrl, hosts);
}

// Only an active correction has a comparable, registered version. Saved drafts
// and the current catalog after a decision cannot establish historical values.
export function versionPreview(form: Proposal, original?: ReportTarget, source?: string, hosts?: readonly string[]) {
  const before = form.kind === 'correction' && original?.market === 'CN' &&
    original.versionId === form.versionId ? original : undefined;
  const rows = (Object.keys(fields) as Field[]).map(field => {
    const value = field === 'trim' ? form.trim?.trim() || null : form[field];
    return {
      field, label: fields[field], before: before && display(before, field), after: display(form, field),
      changed: before ? before[field] !== value : field === 'trim' ? value !== null : value !== 'unknown',
    };
  });
  const count = rows.filter(row => row.changed).length;
  const missing: Partial<Record<VersionGroup, string>> = {};
  if (!form.seriesName.trim()) missing.series = '请填写车系名称';
  if (form.kind === 'correction' && !form.versionId) missing.series = '请选择纠错对象';
  const previousSource = before ? source : undefined;
  const sourceChanged = !!previousSource && !!form.sourceUrl.trim() && previousSource !== form.sourceUrl.trim();
  const required = { year: 'modelYear', generation: 'generation', power: 'power', trim: 'trim' } as const;
  const dimension = form.kind === 'initial' || form.kind === 'recheck' || form.kind === 'correction'
    ? undefined : required[form.kind];
  if (!count && form.kind !== 'correction') missing.identity = '请至少填写一项有依据的版本资料';
  else if (dimension && !rows.find(row => row.field === dimension)?.changed)
    missing.identity = '请填写本次新增的' + fields[dimension];
  if (before && rows.some(row => row.changed && before[row.field] !== (row.field === 'trim' ? null : 'unknown')))
    missing.identity = '已登记的版本项不能替换或清空。请新增版本，或联系站长复核。';
  const sourceIssue = versionSourceIssue(form.sourceUrl, hosts);
  if (sourceIssue) missing.evidence = sourceIssue;
  else if (!form.sourceUrl.trim() || !form.note.trim()) {
    missing.evidence = !form.sourceUrl.trim() && !form.note.trim() ? '请填写来源链接和依据说明'
      : !form.sourceUrl.trim() ? '请填写来源链接' : '请填写依据说明';
  } else if (previousSource && !count && !sourceChanged) missing.evidence = '资料未变更，请更新来源或补齐待核实项';
  return { rows, count, comparing: !!before, missing, previousSource, sourceChanged, sourceIssue,
    issue: missing.series || missing.identity || missing.evidence };
}
