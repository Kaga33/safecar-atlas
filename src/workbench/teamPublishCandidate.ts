import rules from '../../scripts/shared_rules.json';
import {
  catalog, check, materialize, Problem, record, validatePayload, valueAt, visibleText, type Entry,
} from './teamContract';
import { transferIssue } from './teamTransfer';
import { catalogConflicts, type SiteCheck } from './teamPublish';

// Match the guard's JSON semantics. Object order and 75 vs 75.0 do not
// matter, but array order, missing keys, false, 0 and null all do.
function same(left: unknown, right: unknown): boolean {
  if (typeof left === 'number') return Number.isFinite(left) && left === right;
  if (Array.isArray(left))
    return Array.isArray(right) && left.length === right.length && left.every((v, i) => same(v, right[i]));
  if (record(left))
    return record(right) && Object.keys(left).length === Object.keys(right).length &&
      Object.keys(left).every(k => Object.hasOwn(right, k) && same(left[k], right[k]));
  return left === right;
}

const privateText = new RegExp(rules.publicTextForbiddenPattern, 'i');
const unknownHardware = /^(?:未知|待核实|待核验|未核实|未记录|未提供|待(?:群友)?补充|unknown|n\/a)(?:$|[（(，。·：:\s])/i;
function checkText(value: unknown) {
  if (typeof value === 'string') {
    // Screen full-width digits and punctuation without rewriting the public text.
    for (const line of value.split('\n')) {
      const folded = visibleText(line.normalize('NFKC')).replace(/[İı]/g, 'i');
      check(!privateText.test(line) && !privateText.test(folded), '请先核对新增文字，移除私人信息或非公开内容。');
    }
  }
}

// Only the Worker can establish independent acceptance. Neither the request
// body nor any private draft metadata is merged into the public catalog.
function proposal(item: Entry) {
  check(item.kind === 'edit_car', '一键发布仅支持已有车型修订，其他申请请另行复核。', 409);
  check(item.independentlyAccepted === true, '请先由其他成员独立审核并采纳。', 409);
  check(!item.imagesRestricted && !item.payload.images?.some(i => i.usage === 'gallery'),
    '本稿涉及资料图，请先逐图核对授权和公开范围，暂不能一键发布。', 409);
  const issue = transferIssue(item);
  check(!issue, issue, 409);
  const matches = catalog.filter(c => c.id === item.target);
  check(matches.length === 1, '无法在原目录中唯一定位该车型。', 409);
  const before = matches[0];
  check(before.verificationStatus === 'unverified', '已核验车型更正须单独进行高风险复核。', 409);
  const { fields } = validatePayload(item.kind, item.target, item.payload, true);
  check(same(fields, item.payload.fields), '已采纳的变更与原目录不一致，请重新核对。', 409);
  for (const [key, value] of Object.entries(fields)) {
    if (key === 'keywords' && Array.isArray(value)) {
      for (const word of value) if (!before.keywords.includes(word)) checkText(word);
    } else if (key === 'referenceLinks' && Array.isArray(value)) {
      for (const link of value.slice(before.referenceLinks.length)) checkText(link.label);
    } else checkText(value);
    if (key.startsWith('hardware.'))
      check(value !== null && !(typeof value === 'string' && unknownHardware.test(value.trim())),
        '不能用未核实的硬件信息覆盖原车配置。');
  }
  const after = materialize(item.kind, item.target, fields);
  check(after.groupAdvice.oneLiner.trim() && after.groupAdvice.recommendedTrim.trim(), '购车建议和推荐配置不能为空。');
  const bags = after.hardware.airbags;
  check(bags.curtainType !== 'full' || bags.curtainStandard === true, '完整气帘须有明确的全系标配依据。');
  return { before, after, fields };
}

export function publishIssue(item: Entry): string {
  try {
    proposal(item);
    return '';
  } catch (error) {
    return error instanceof Problem ? error.message : '无法核对已采纳的车型修订，请刷新原稿。';
  }
}

// Only these cases have a separate review process. A privacy, eligibility or
// consistency failure on a regular edit must never enable a download fallback.
export function requiresSpecialReview(item: Entry) {
  return item.kind !== 'edit_car' || item.payload.images?.some(image => image.usage === 'gallery') === true ||
    catalog.some(car => car.id === item.target && car.verificationStatus !== 'unverified');
}

const badCatalog = '目录格式异常或无法唯一定位车型，请重新核对。';
type Span = { key: number; start: number; end: number };

// JSON.parse validates the syntax. Walk its value tree alongside the raw
// tokens to locate the selected car's leaves without reserializing numbers,
// escapes or unrelated records. An extra (duplicate) key fails the end check.
function locate(source: string, target: string, allowList = false) {
  let data: unknown;
  try { data = JSON.parse(source); } catch { throw new Problem(badCatalog, 409); }
  const cars = record(data) ? data.cars : allowList ? data : undefined;
  check(Array.isArray(cars), badCatalog, 409);
  const matches = cars.filter(car => record(car) && car.id === target);
  check(matches.length === 1, badCatalog, 409);
  const car: unknown = matches[0];
  const spans = new Map<string, Span>();
  const tokens = /"(?:[^"\\]|\\.)*"|[{}\[\]]|[^\s,:{}\[\]"]+/g;
  function take() {
    const token = tokens.exec(source);
    check(token, badCatalog, 409);
    return token;
  }
  function walk(value: unknown, key = 0, path?: string) {
    const first = take();
    if (value === car) path = '';
    if (Array.isArray(value)) {
      check(first[0] === '[', badCatalog, 409);
      for (let i = 0; i < value.length; i++) {
        walk(value[i], 0, path === 'groupAdvice.pitfalls' ? path + '.' + i : undefined);
      }
      check(take()[0] === ']', badCatalog, 409);
    } else if (record(value)) {
      check(first[0] === '{', badCatalog, 409);
      for (let i = Object.keys(value).length; i > 0; i--) {
        const token = take();
        const name = token[0].includes('\\') ? JSON.parse(token[0]) : token[0].slice(1, -1);
        check(Object.hasOwn(value, name), badCatalog, 409);
        walk(value[name], token.index, path === undefined ? undefined : path ? path + '.' + name : name);
      }
      check(take()[0] === '}', badCatalog, 409);
    } else {
      check(!'[]{}'.includes(first[0]) && (typeof value !== 'number' || Number.isFinite(value)), badCatalog, 409);
    }
    if (path !== undefined) spans.set(path, { key, start: first.index, end: tokens.lastIndex });
  }
  // Both Git's indented catalog and the compact public build normally put
  // id first. A single unescaped occurrence pins this object unambiguously.
  // For other layouts keep the full walk, including duplicate-key checks.
  const id = JSON.stringify(target);
  const at = source.indexOf(id);
  const carsKey = source.indexOf('"cars"');
  const prefix = ['{\n      "id": ', '{"id":'].find(p => at >= p.length && source.startsWith(p, at - p.length));
  if (prefix && source.indexOf(id, at + id.length) < 0 && !source.includes('\\u') &&
      source.indexOf('"cars"', carsKey + 1) < 0) {
    tokens.lastIndex = at - prefix.length;
    walk(car);
  } else walk(data);
  return { car, spans };
}

// A retry after an uncertain response must distinguish an exact landing
// from a stale proposal without parsing the main catalog a second time.
export function resolveCandidate(item: Entry, source: string): string | null {
  const { before, after, fields } = proposal(item);
  const { car, spans } = locate(source, item.target);
  if (same(car, after)) return null;
  check(same(car, before), record(car) && car.verificationStatus === 'community-verified'
    ? catalogConflicts.verified : catalogConflicts.car, 409);
  const edits: { start: number; end: number; text: string }[] = [];
  const indentAt = (pos: number) => source.slice(source.lastIndexOf('\n', pos) + 1, pos).match(/^ */)![0];
  const appendAt = (span: Span) => span.start + source.slice(span.start, span.end - 1).trimEnd().length;
  for (const path of Object.keys(fields)) {
    const span = spans.get(path);
    const old = valueAt(before, path);
    const value = valueAt(after, path);
    if (span && path === 'dataSourceNote' && value === undefined) {
      // This is the sole optional deletion permitted by materialize().
      const left = source.lastIndexOf(',', span.key);
      if (left > spans.get('')!.start) edits.push({ start: left, end: span.end, text: '' });
      else {
        const right = source.indexOf(',', span.end);
        check(right > 0, badCatalog, 409);
        edits.push({ start: span.key, end: right + 1 + /^\s*/.exec(source.slice(right + 1))![0].length, text: '' });
      }
    } else if (span && Array.isArray(old) && old.length && Array.isArray(value) &&
        old.length < value.length && old.every((v, i) => same(v, value[i]))) {
      // Appended aliases and links keep even the spelling of the existing
      // entries (escapes, whitespace and object key order) from main.
      const indent = indentAt(span.key);
      const start = appendAt(span);
      const suffix = JSON.stringify(value.slice(old.length), null, indent ? 2 : 0).slice(1, -1).trimEnd();
      edits.push({ start, end: start, text: ',' + suffix.replaceAll('\n', '\n' + indent) });
    } else if (span) {
      const indent = indentAt(span.key);
      const text = indent ? JSON.stringify(value, null, 2).replaceAll('\n', '\n' + indent) : JSON.stringify(value);
      edits.push({ ...span, text });
    } else {
      const parts = path.split('.');
      const name = parts.pop()!;
      const parent = spans.get(parts.join('.'));
      check(parent, badCatalog, 409);
      const start = appendAt(parent);
      const indent = indentAt(parent.start);
      const text = (indent ? ',\n' + indent + '  ' : ',') + JSON.stringify(name) +
        (indent ? ': ' : ':') + JSON.stringify(value);
      edits.push({ start, end: start, text });
    }
  }
  const row = spans.get('')!;
  let result = '', cursor = row.start;
  for (const edit of edits.sort((a, b) => a.start - b.start)) {
    check(edit.start >= cursor, badCatalog, 409);
    result += source.slice(cursor, edit.start) + edit.text;
    cursor = edit.end;
  }
  result += source.slice(cursor, row.end);
  check(same(JSON.parse(result), after), '候选车型与已采纳的变更不符，已停止发布。', 409);
  return source.slice(0, row.start) + result + source.slice(row.end);
}

export function buildCandidate(item: Entry, source: string): string {
  const result = resolveCandidate(item, source);
  check(result !== null, '主线已收录本稿，请勿重复发布。', 409);
  return result;
}

export function checkPublishedTarget(item: Entry, source: string): SiteCheck {
  try {
    const { before, after } = proposal(item);
    const { car } = locate(source, item.target, true);
    if (same(after, car)) return { state: 'live' };
    if (same(before, car)) return { state: 'deploying' };
    return { state: 'unconfirmed', issue: 'different' };
  } catch {
    return { state: 'unconfirmed', issue: 'target' };
  }
}
