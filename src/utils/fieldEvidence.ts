import sharedRules from '../../scripts/shared_rules.json';
import {
  safetyHardwareKeys, type CarModel, type CrashTestRecord, type SafetyClaim,
  type SafetyClaimScope, type SafetyClaimTarget, type SafetyHardwareKey, type SafetyProfileV1,
  type SafetyReviewState, type SafetySource, type SafetySubject, type SafetyTagId,
  type SaleVersion, type SampleLink, type TestAgency,
} from '../types/car';

// 规则统一读取自 scripts/shared_rules.json（与 Python catalog_guard / validate_cars 共享单一事实来源）。
// safetyProfile（阶段 05）当前处于冻结观察期：保留前端只读解析与展示，不新增业务写入。
const paths = Object.fromEntries(
  Object.entries(sharedRules.reportPaths).map(([agency, [host, pattern]]) => [
    agency,
    [host, new RegExp(`^${pattern}$`)],
  ]),
) as Record<TestAgency, [string, RegExp]>;

export function officialReport({ agency, reportUrl }: Pick<CrashTestRecord, 'agency' | 'reportUrl'>) {
  if (!Object.hasOwn(paths, agency) || typeof reportUrl !== 'string' || !reportUrl || /[\x00-\x20\x7f?#\\]/.test(reportUrl)) return null;
  const parts = /^https:\/\/([^/]+)(\/.*)$/i.exec(reportUrl);
  const [host, pattern] = paths[agency];
  if (!parts || parts[1].toLowerCase() !== host) return null;
  const path = parts[2].replace(/%([\da-f]{2})/gi, (original, hex) => {
    const char = String.fromCharCode(parseInt(hex, 16));
    return /^[A-Za-z0-9._~-]$/.test(char) ? char : original;
  });
  if (path.split('/').some(part => part === '.' || part === '..')) return null;
  const match = pattern.exec(path);
  return match ? { url: reportUrl, key: agency + ':' + match[1] } : null;
}

const hosts = new Set<string>(sharedRules.officialEvidenceHosts);
const evidenceUrlForbiddenPathRe = new RegExp(sharedRules.evidenceUrlForbiddenPathPattern, 'i');
const publicTextForbiddenRe = new RegExp(sharedRules.publicTextForbiddenPattern);
const publicTextVagueRe = new RegExp(sharedRules.publicTextVaguePattern);

export function publicEvidenceUrl(url: string) {
  const match = typeof url === 'string' && /^https:\/\/([a-z0-9.-]+)(\/[A-Za-z0-9_./~-]*)?$/.exec(url);
  return !!match && hosts.has(match[1]) && url.length <= 1024 &&
    !evidenceUrlForbiddenPathRe.test(match[2] ?? '');
}

const carIdRe = new RegExp('^' + sharedRules.carIdPattern + '$');
const catalogImageUrlRe = new RegExp('^' + sharedRules.catalogImagePathPattern + '(?:\\?v=[0-9]+)?$');

// Verify the original spelling and kind before removing the numeric cache version.
export function catalogImagePath(url: string, kind: 'cars' | 'evidence') {
  const match = typeof url === 'string' && catalogImageUrlRe.exec(url);
  if (!match || match[0] !== url || match[1].split('/')[0] !== kind ||
      (kind === 'cars' && match[2].endsWith('-illustration.webp')) ||
      /\/(?:aux|con|nul|prn|com[1-9]|lpt[1-9])(?:\.|\/)/.test(url)) return;
  return url.split('?')[0].slice(1);
}

export function evidencePhoto(car: CarModel, url: string) {
  // A frozen field reference must still point to this car's exact, unversioned photo.
  return typeof url === 'string' && !url.includes('?') && typeof car.id === 'string' && carIdRe.test(car.id) &&
    catalogImagePath(url, 'evidence')?.split('/')[2] === car.id;
}

function check(condition: unknown): asserts condition {
  if (!condition) throw new Error('字段证据、版本范围或原始引用不一致');
}

function object(value: object, required: string, optional = '') {
  check(value && typeof value === 'object' && Object.getPrototypeOf(value) === Object.prototype);
  const keys = required.split(' ').filter(Boolean);
  const allowed = [...keys, ...optional.split(' ').filter(Boolean)];
  check(keys.every(key => Object.hasOwn(value, key)) && Object.keys(value).every(key => allowed.includes(key)));
}

function id(key: string, prefix: string) {
  check(typeof key === 'string' && key.startsWith(prefix + '-') &&
    /^[a-z0-9][a-z0-9_-]{0,47}$/.test(key.slice(prefix.length + 1)) &&
    !['constructor', 'prototype', 'tostring', 'valueof'].includes(key.slice(prefix.length + 1)));
}

function entities<T>(map: Record<string, T>, prefix: string) {
  check(map && Object.getPrototypeOf(map) === Object.prototype && Object.keys(map).length);
  for (const key of Object.keys(map)) id(key, prefix);
  return Object.values(map);
}

function refs<T>(ids: string[], pool: Record<string, T>) {
  check(Array.isArray(ids) && ids.length && new Set(ids).size === ids.length);
  return ids.map(key => {
    check(typeof key === 'string' && Object.hasOwn(pool, key));
    return pool[key];
  });
}

function positive(n: number) {
  check(Number.isSafeInteger(n) && n > 0);
}

function year(n: number | 'unknown') {
  check(n === 'unknown' || (Number.isInteger(n) && n >= 1000 && n <= 9999));
}

function safeText(value: string, limit = 120) {
  check(typeof value === 'string' && value.trim() === value && value && [...value].length <= limit);
  // Keep the excerpt intact. Only the comparison uses the same folding as shared_rules.py.
  const folded = value.normalize('NFKC').replace(/[İı]/g, 'i').toLowerCase();
  check(!publicTextForbiddenRe.test(folded) && !publicTextVagueRe.test(folded.replace(/\s+/g, '')));
}

function review(r: SafetyReviewState) {
  if (r.status === 'pending') return object(r, 'status');
  object(r, 'status checkedAt');
  check(r.status === 'checked' && typeof r.checkedAt === 'string' && /^(?!0000)\d{4}-\d\d-\d\d$/.test(r.checkedAt)
    && new Date(r.checkedAt).toISOString().slice(0, 10) === r.checkedAt);
}

function subject(p: SafetyProfileV1, s: SafetySubject, sale = false) {
  object(s, sale ? 'kind versionId scope' : 'versionId scope');
  const [v] = refs([s.versionId], p.versions);
  const scope = s.scope;
  if (scope.kind === 'all' || scope.kind === 'unknown') {
    object(scope, 'kind');
    return [s.versionId, scope.kind];
  }
  check('trimIds' in scope && ['entry', 'mid_high', 'specific', 'package'].includes(scope.kind));
  object(scope, scope.kind === 'package' ? 'kind trimIds packageId' : 'kind trimIds');
  refs(scope.trimIds, v.trims);
  if (scope.kind === 'package') {
    const [pkg] = refs([scope.packageId], v.packages ?? {});
    check(scope.trimIds.every(key => pkg.trimIds.includes(key)));
  }
  return [s.versionId, scope.kind, [...scope.trimIds].sort(), scope.kind === 'package' ? scope.packageId : null];
}

function validateVersion(p: SafetyProfileV1, v: SaleVersion) {
  object(v, 'market modelYear generationId revisionId trims basisSourceIds', 'packages');
  check(v.market === 'CN');
  year(v.modelYear);
  if (v.generationId !== 'unknown') id(v.generationId, 'g');
  if (v.revisionId !== 'unknown') id(v.revisionId, 'rev');
  for (const name of entities(v.trims, 't')) safeText(name);
  if ('packages' in v) {
    for (const pkg of entities(v.packages!, 'pkg')) {
      object(pkg, 'name trimIds');
      safeText(pkg.name);
      refs(pkg.trimIds, v.trims);
    }
  }
  for (const src of refs(v.basisSourceIds, p.sources)) {
    check(src.ref.type === 'link' && src.subject.kind === 'sale' && p.versions[src.subject.versionId] === v);
  }
}

function validateSource(car: CarModel, p: SafetyProfileV1, tests: Map<string, CrashTestRecord>, src: SafetySource) {
  object(src, 'kind ref locator subject credit review');
  const { locator, ref, subject: s, kind } = src;
  review(src.review);
  check(['official', 'agency', 'anonymous'].includes(src.credit));
  object(locator, '', 'page section excerpt region');
  check(Object.keys(locator).length);
  for (const [k, value] of Object.entries(locator)) {
    if (k === 'page') {
      check(typeof value === 'number');
      positive(value);
    } else {
      check(typeof value === 'string');
      safeText(value, k === 'excerpt' ? 160 : 120);
    }
  }
  if (s.kind === 'sale') subject(p, s, true);
  else {
    object(s, 'kind reportKey');
    check(s.kind === 'sample' && tests.has(s.reportKey));
  }
  if (ref.type === 'link') {
    object(ref, 'type url linkType');
    check(['manual', 'spec', 'notice'].includes(kind) && s.kind === 'sale' && publicEvidenceUrl(ref.url) &&
      ['official-spec', 'other'].includes(ref.linkType) &&
      car.referenceLinks.filter(l => l.type === ref.linkType && l.url === ref.url).length === 1 &&
      (locator.section || locator.excerpt || (locator.page && /\.pdf$/i.test(ref.url))));
  } else if (ref.type === 'image') {
    object(ref, 'type url sha256');
    // File bytes are authenticated by validate_cars and the trusted snapshot.
    check(kind === 'photo' && locator.region && evidencePhoto(car, ref.url) &&
      car.evidenceImages?.filter(i => i.url === ref.url).length === 1 &&
      typeof ref.sha256 === 'string' && /^[a-f0-9]{64}$/.test(ref.sha256));
  } else {
    object(ref, 'type reportKey');
    check(ref.type === 'report' && kind === 'crash' && s.kind === 'sample' && s.reportKey === ref.reportKey);
  }
}

function supports(src: SafetySource, dest: SafetySubject, report?: string) {
  const s = src.subject;
  if (s.kind === 'sample') return s.reportKey === report;
  if (s.versionId !== dest.versionId) return false;
  const a = s.scope, b = dest.scope;
  if (a.kind === 'all') return true;
  if (a.kind !== b.kind || (a.kind === 'package' && b.kind === 'package' && a.packageId !== b.packageId)) return false;
  return !('trimIds' in b) || ('trimIds' in a && b.trimIds.every(t => a.trimIds.includes(t)));
}

const checked = (s: SafetySource) => s.review.status === 'checked';
const original = (s: SafetySource) => s.kind === 'crash';
const domestic = (s: SafetySource) => s.ref.type === 'link';
const sampleKeys: readonly string[] = sharedRules.sampleKeys;

function validateSample(p: SafetyProfileV1, link: SampleLink) {
  object(link, 'reportKey testMarket sampleModelYear sampleTrim comparedTo relation comparedFields sourceIds');
  check(['CN', 'EU', 'US', 'unknown'].includes(link.testMarket));
  year(link.sampleModelYear);
  safeText(link.sampleTrim);
  subject(p, link.comparedTo);
  const sources = refs(link.sourceIds, p.sources);
  check(sources.some(original) && sources.every(s => supports(s, link.comparedTo, link.reportKey)));
  const fields = link.comparedFields;
  check(Array.isArray(fields) && fields.every(f => safetyHardwareKeys.includes(f)) &&
    new Set(fields).size === fields.length && (fields.length || link.relation !== 'matched_fields'));
  check(['unknown', 'different', 'matched_fields'].includes(link.relation));
  if (link.relation !== 'unknown') {
    const v = p.versions[link.comparedTo.versionId];
    check(sources.every(checked) && sources.some(domestic) && refs(v.basisSourceIds, p.sources).every(checked)
      && ![v.modelYear, link.sampleModelYear, link.sampleTrim, link.testMarket, link.comparedTo.scope.kind].includes('unknown'));
  }
}

function validateResult({ target, appliesTo: { scope }, result: r }: SafetyClaim) {
  const f = target.fieldKey;
  check(r.kind === (f.startsWith('crashTests') ? 'report' : f.endsWith('Count') ? 'count' :
    f.endsWith('curtainType') ? 'shape' : 'availability'));
  if (r.kind === 'count' && r.value === 'known') {
    object(r, 'kind value count');
    positive(r.count);
  } else if (r.kind === 'availability' && r.value === 'partial') {
    object(r, 'kind value mode');
    check('trimIds' in scope && ['high_trim', 'option', 'package'].includes(r.mode) &&
      (r.mode === 'package') === (scope.kind === 'package') && !(r.mode === 'high_trim' && scope.kind === 'entry'));
  } else {
    object(r, 'kind value');
    const values: Record<string, string[]> = { report: ['confirmed'], count: [], shape: ['full', 'short'],
      availability: ['standard', 'absent'] };
    check(r.value === 'unknown' || values[r.kind].includes(r.value));
  }
}

function officialBasis(src: SafetySource, value: SafetyClaim['result']['value']) {
  const { section, excerpt } = src.locator;
  if (src.credit !== 'official' || !section || !excerpt || /如配备|如有配备|若配备|if equipped/i.test(excerpt)) return false;
  if (value === 'standard' && !/标配|标准配置|standard/i.test(excerpt)) return false;
  if (src.kind === 'notice') return value !== 'absent';
  if (!/图例|符号|legend|[●○—]/i.test(excerpt)) return false;
  return src.kind === 'spec' && src.ref.type === 'link' && src.ref.linkType === 'official-spec' &&
    (value !== 'absent' || /无|未配备|不提供/.test(excerpt));
}

const tags: Partial<Record<SafetyHardwareKey, SafetyTagId>> = {
  'hardware.airbags.curtainStandard': 'standard-curtain-airbag',
  'hardware.airbags.curtainType': 'standard-curtain-airbag',
  'hardware.airbags.center': 'standard-center-airbag',
  'hardware.activeSafety.aebStandard': 'standard-aeb',
};

function legacyCompatible(car: CarModel, field: SafetyHardwareKey, result: SafetyClaim['result']) {
  const { airbags, activeSafety } = car.hardware;
  const old: Record<string, unknown> = { ...airbags, ...activeSafety };
  const key = field.split('.')[2];
  const tag = tags[field];
  if (tag && car.safetyTags.includes(tag)) {
    check(result.value === (key === 'curtainType' ? 'full' : 'standard'));
  }
  if (result.kind === 'count' && result.value === 'known') check(old[key] === result.count);
  if (result.kind === 'shape') {
    check(old[key] === undefined || old[key] === 'unknown' || old[key] === result.value);
    if (result.value === 'full') check(airbags.curtainStandard === true);
    else check(typeof airbags.curtainStandard === 'boolean');
  }
  if (result.kind === 'availability') {
    check(old[key] === (result.value === 'standard'));
    if (key === 'curtainStandard' && airbags.curtainType !== undefined) {
      if (airbags.curtainType === 'short' && car.safetyTags.includes('standard-curtain-airbag')) {
        check(false);
      }
      check((result.value === 'standard' ? ['full', 'short', 'unknown']
        : result.value === 'absent' ? ['none', 'unknown']
        : ['short', 'high-trim-only', 'unknown']).includes(airbags.curtainType));
    }
  }
}

function overlaps(a: SafetyClaimScope, b: SafetyClaimScope) {
  return !('trimIds' in a && 'trimIds' in b) || a.trimIds.some(t => b.trimIds.includes(t));
}

function validateClaim(car: CarModel, p: SafetyProfileV1, claim: SafetyClaim, sample?: SampleLink) {
  object(claim, 'target appliesTo result sourceIds review');
  const { target, appliesTo: dest, result, sourceIds } = claim;
  const { fieldKey: field, reportKey } = target;
  object(target, sampleKeys.includes(field) ? 'fieldKey reportKey' : 'fieldKey');
  const scope = subject(p, dest);
  if (sampleKeys.includes(field)) {
    check(sample && JSON.stringify(scope) === JSON.stringify(subject(p, sample.comparedTo)));
    if (field === 'crashTests.domesticDiffNote') {
      check(car.crashTests.find(t => officialReport(t)?.key === reportKey)?.domesticDiffNote?.trim());
    }
  } else check(safetyHardwareKeys.includes(field as SafetyHardwareKey));
  const sources = refs(sourceIds, p.sources);
  check(sources.every(src => supports(src, dest, reportKey)));
  review(claim.review);
  validateResult(claim);
  const v = p.versions[dest.versionId];
  if (claim.review.status === 'pending') check(result.value === 'unknown');
  else check(sources.every(checked) && refs(v.basisSourceIds, p.sources).every(checked) &&
    (!sample || refs(sample.sourceIds, p.sources).every(checked)));
  if (result.value === 'unknown') return;
  check(v.modelYear !== 'unknown' && dest.scope.kind !== 'unknown');
  if (dest.versionId === p.currentVersionId && !field.startsWith('crashTests')) {
    legacyCompatible(car, field as SafetyHardwareKey, result);
  }
  if (sample) {
    check(sources.some(original) &&
      ![sample.testMarket, sample.sampleModelYear, sample.sampleTrim].includes('unknown'));
    if (field === 'crashTests.domesticDiffNote') {
      check(['EU', 'US'].includes(sample.testMarket) && sample.relation !== 'unknown' && sources.some(domestic));
    }
  } else {
    if (result.value === 'standard') check(dest.versionId === p.currentVersionId && dest.scope.kind === 'all');
    if (field.endsWith('baseCount')) check(dest.scope.kind === 'entry');
    if (dest.scope.kind === 'package') check(result.value === 'partial' || result.kind === 'shape');
    check(sources.some(s => officialBasis(s, result.value)));
  }
}

function validate(car: CarModel, p: SafetyProfileV1) {
  object(p, 'schemaVersion seriesId currentVersionId versions sources claims', 'reports');
  check(p.schemaVersion === 1);
  id(p.seriesId, 'series');
  refs([p.currentVersionId], p.versions);
  const tests = new Map<string, CrashTestRecord>();
  for (const test of car.crashTests) {
    const key = officialReport(test)?.key;
    check(key && !tests.has(key));
    tests.set(key, test);
  }
  for (const v of entities(p.versions, 'v')) validateVersion(p, v);
  for (const s of entities(p.sources, 's')) validateSource(car, p, tests, s);
  const reports = new Map<string, SampleLink>();
  if ('reports' in p) {
    for (const sample of entities(p.reports!, 'r')) {
      validateSample(p, sample);
      check(tests.has(sample.reportKey) && !reports.has(sample.reportKey));
      reports.set(sample.reportKey, sample);
    }
  }
  const claims: SafetyClaim[] = [];
  const seen = new Set<string>();
  for (const c of entities(p.claims, 'c')) {
    const { fieldKey, reportKey } = c.target;
    validateClaim(car, p, c, reportKey ? reports.get(reportKey) : undefined);
    const key = JSON.stringify([subject(p, c.appliesTo), fieldKey, reportKey]);
    check(!seen.has(key));
    seen.add(key);
    for (const other of claims) {
      if (c.appliesTo.versionId !== other.appliesTo.versionId || reportKey !== other.target.reportKey) continue;
      const overlap = overlaps(c.appliesTo.scope, other.appliesTo.scope);
      if (fieldKey === other.target.fieldKey && (overlap || c.sourceIds.some(k => other.sourceIds.includes(k)))) {
        check(Object.entries(c.result).every(([k, v]) => Reflect.get(other.result, k) === v));
      }
      if (overlap && fieldKey !== other.target.fieldKey &&
          [fieldKey, other.target.fieldKey].every(f => f.startsWith('hardware.airbags.curtain'))) {
        const pair = [c.result.value, other.result.value];
        check((!pair.includes('absent') || pair.includes('unknown')) &&
          !(pair.includes('partial') && pair.includes('full')));
      }
    }
    claims.push(c);
  }
  return { claims, reports };
}

type Field = SafetyClaimTarget['fieldKey'];
export interface FieldEvidence {
  reason: string;
  state: SafetyClaim['result']['value'];
  entries: { claim: SafetyClaim; version: SaleVersion; sources: SafetySource[] }[];
  sample?: { link: SampleLink; version: SaleVersion; sources: SafetySource[] };
}

function unresolved(reason: string): FieldEvidence {
  return { state: 'unknown', reason, entries: [] };
}

// null is reserved for an uncovered target. No inferred year, primary sample,
// mutable cache or array position participates in identity.
function resolve(car: CarModel, field?: Field, key?: string): FieldEvidence | null {
  if (!Object.hasOwn(car, 'safetyProfile')) return null;
  try {
    const p = car.safetyProfile!;
    // A broken source on one field cannot erase unrelated legacy facts.
    // Unknown envelopes or unrecognizable targets remain fail-closed.
    if (field && p.schemaVersion === 1) {
      const targets = entities(p.claims, 'c').map(c => c.target.fieldKey);
      if (targets.every(f => safetyHardwareKeys.includes(f as SafetyHardwareKey) || sampleKeys.includes(f))
        && !targets.includes(field)) return null;
    }
    const { claims, reports } = validate(car, p);
    if (field && sampleKeys.includes(field) && !key) {
      return claims.some(c => c.target.fieldKey === field) ? unresolved('需要指定对应的送测报告') : null;
    }
    const link = key && reports.get(key);
    const sample = link ? { link, version: p.versions[link.comparedTo.versionId],
      sources: refs(link.sourceIds, p.sources) } : undefined;
    const matches = claims.filter(c =>
      (field ? c.target.fieldKey === field : c.target.fieldKey.startsWith('crashTests')) &&
      (c.target.reportKey ? c.target.reportKey === key : c.appliesTo.versionId === p.currentVersionId));
    if (!matches.length && (field || !sample)) return null;
    const entries = matches.map(claim => ({ claim, version: p.versions[claim.appliesTo.versionId],
      sources: refs(claim.sourceIds, p.sources) }));
    const first = matches[0]?.result.value;
    const unknown = !first || matches.some(c => c.result.value !== first || c.review.status !== 'checked') ||
      (!field && link && (link.comparedTo.versionId !== p.currentVersionId || link.relation === 'unknown'));
    const state = unknown ? 'unknown' : first;
    return { state, entries, sample, reason: state === 'unknown'
      ? '证据待核或适用范围尚未确认' : '按所列版本及来源核对' };
  } catch {
    return unresolved('版本、来源或结论冲突，无法核对');
  }
}

export function resolveFieldEvidence(car: CarModel, field: Field, reportKey?: string) {
  return resolve(car, field, reportKey);
}

export function resolveReportEvidence(car: CarModel, reportKey: string) {
  return resolve(car, undefined, reportKey);
}

export function reportUncertain(car: CarModel, test: CrashTestRecord) {
  const key = officialReport(test)?.key;
  if (!Object.hasOwn(car, 'safetyProfile')) return false;
  if (!key) return true;
  const evidence = resolveReportEvidence(car, key);
  return !!evidence && (evidence.state === 'unknown' || evidence.sample?.link.relation !== 'matched_fields'
    || /^(?:unknown|未知|待核实)$/i.test(test.protocolVersion.trim()));
}

export function effectiveSafetyTags(car: CarModel) {
  const curtainConflict =
    !car.hardware.airbags.curtainStandard ||
    car.hardware.airbags.curtainType === 'short' ||
    car.hardware.airbags.curtainType === 'none' ||
    car.hardware.airbags.curtainType === 'high-trim-only';
  const baseTags = curtainConflict
    ? car.safetyTags.filter(tag => tag !== 'standard-curtain-airbag')
    : car.safetyTags;
  if (!Object.hasOwn(car, 'safetyProfile')) return baseTags;
  return baseTags.filter(tag => {
    if (tag === 'safety-parity') return !resolveFieldEvidence(car, 'hardware.airbags.testedCount') &&
      resolveFieldEvidence(car, 'hardware.airbags.baseCount')?.state !== 'unknown';
    if (tag.startsWith('ciasi-')) return !car.crashTests.some(t => t.agency === 'C-IASI' && reportUncertain(car, t));
    return safetyHardwareKeys.every(field => {
      if (tags[field] !== tag) return true;
      const e = resolveFieldEvidence(car, field);
      return !e || (e.state === 'standard' || e.state === 'full');
    });
  });
}
