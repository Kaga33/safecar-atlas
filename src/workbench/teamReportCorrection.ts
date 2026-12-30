import type { CrashTestRecord } from '../types/car';
import { chinaFields, euroFields, euroProtocol } from '../utils/crashReportDisplay';
import { officialReport } from '../utils/fieldEvidence';
import { check } from './teamSession';

// A correction remains a report lead. Only checked changes can enter the separate review file.
type Input = 'text' | 'note' | 'year' | 'rate' | 'grade' | 'award' | 'stars' | 'url';
type Purpose = 'write' | 'stored';
export type ReportField = {
  key: string;
  label: string;
  input: Input;
  original: string | number | undefined;
  choices?: readonly (string | number)[];
  storedOnly?: boolean;
};
const grades = ['G', 'A', 'M', 'P', 'N/A'];
const ciasiGrades = ['G+', ...grades];
const award = ['TSP+', 'TSP', 'None'];

// IIHS URLs contain a vehicle model year. The release year can legitimately
// differ, so highlight the comparison without changing either field.
export function iihsYearWarning(fields: Record<string, unknown>): string {
  if (fields.agency !== 'IIHS' || !Object.hasOwn(fields, 'reportIndex')) return '';
  const year = (value: unknown) => typeof value === 'string'
    ? /^https:\/\/www\.iihs\.org\/ratings\/vehicle\/[\w.~-]+\/[\w.~-]+\/(\d{4})\/?$/.exec(value)?.[1]
    : undefined;
  const previous = year(fields.reportUrl);
  const current = year(fields['fix.reportUrl'] ?? fields.reportUrl);
  const proposed = fields['fix.testYear'];
  if (!previous || !current) return '';
  if (previous !== current)
    return 'IIHS 报告从 ' + previous + ' 款指向 ' + current + ' 款。先核对代际与适用年份，不同报告应分别保留。';
  if (typeof proposed !== 'number' || !Number.isInteger(proposed) || proposed === Number(current)) return '';
  return 'IIHS 链接指向 ' + current + ' 款，建议发布年份为 ' + proposed +
    ' 年。年款和发布年份可能不同，请核对送测车、代际和各分项，避免用另一年款的成绩覆盖原报告。';
}

export function reportFields(test: CrashTestRecord, purpose: Purpose = 'write'): ReportField[] {
  const rows: ReportField[] = [];
  function add(key: string, label: string, input: Input, original: ReportField['original'],
    choices?: ReportField['choices']) {
    rows.push({ key: 'fix.' + key, label, input, original, choices });
  }
  const { agency, summary, ncapScores: scores, iihsSummary: iihs, details } = test;
  const overseas = agency === 'IIHS' || agency === 'Euro-NCAP';
  add('testedTrim', '送测配置', 'text', test.testedTrim);
  add('testYear', '测试发布年份', 'year', test.testYear);
  add('protocolVersion', '测评规程', 'text', test.protocolVersion);
  if (agency === 'C-IASI' && summary) {
    add('summary.crashworthinessAndRepair', '耐撞性与维修经济性', 'grade', summary.crashworthinessAndRepair, ciasiGrades);
    add('summary.occupantSafety', '车内乘员安全', 'grade', summary.occupantSafety, ciasiGrades);
    add('summary.pedestrianSafety', '车外行人安全', 'grade', summary.pedestrianSafety, ciasiGrades);
    add('summary.safetyAssist', '车辆辅助安全', 'grade', summary.safetyAssist, ciasiGrades);
  }
  if (agency === 'IIHS' && iihs) {
    add('iihsSummary.award', 'IIHS 奖项', 'award', iihs.award, award);
    add('iihsSummary.smallOverlapFront', '正面小重叠碰撞', 'grade', iihs.smallOverlapFront, grades);
    add('iihsSummary.moderateOverlapFront', '正面中等重叠碰撞', 'grade', iihs.moderateOverlapFront, grades);
    add('iihsSummary.sideImpact', '侧面碰撞', 'grade', iihs.sideImpact, grades);
    add('iihsSummary.crashPrevention', '前碰撞预防', 'grade', iihs.crashPrevention, grades);
    add('iihsSummary.headlights', '前照灯', 'grade', iihs.headlights, grades);
  }
  const euro = euroProtocol(test);
  if (scores && (agency === 'C-NCAP' || agency === 'Euro-NCAP')) {
    // Older drafts allowed a star correction even when the Euro protocol was unknown.
    const storedOnly = agency === 'Euro-NCAP' && euro === 'unknown';
    if (!storedOnly || purpose === 'stored') rows.push({
      key: 'fix.ncapScores.stars', label: '星级', input: 'stars', original: scores.stars, storedOnly,
      choices: agency === 'C-NCAP' ? [0, 1, 2, 3, 4, 5, 5.5] : [0, 1, 2, 3, 4, 5],
    });
    if (agency === 'C-NCAP') {
      add('ncapScores.overallRate', '综合得分率', 'rate', scores.overallRate);
      for (const [key, label] of chinaFields(test)) add('ncapScores.' + key, label, 'rate', scores[key]);
    } else if (euro === 'traditional') {
      for (const [key, label] of euroFields) add('ncapScores.' + key, label, 'rate', scores[key]);
    } else if (euro === 'new') {
      add('ncapScores.occupantRate', '碰撞防护', 'rate', scores.occupantRate);
      add('ncapScores.pedestrianRate', '碰撞预防', 'rate', scores.pedestrianRate);
      add('ncapScores.activeSafetyRate', '安全驾驶', 'rate', scores.activeSafetyRate);
    }
  }
  if (agency === 'C-IASI' && details) {
    for (const [key, label] of [
      ['driverSmallOverlap25', '主驾 25% 偏置碰撞'], ['passengerSmallOverlap25', '副驾 25% 偏置碰撞'],
      ['sideImpact', '侧面碰撞'], ['roofStrength', '车顶强度'], ['whiplashSeats', '座椅鞭打测试'],
      ['aebCarToCar', 'AEB 车对车'], ['aebVulnerableRoadUsers', 'AEB 车对行人和骑行者'],
    ] as const) {
      if (details[key] != null) add('details.' + key, label, 'grade', details[key], grades);
    }
  }
  add('details.additionalNotes', euro === 'new' ? '细项说明（含撞后救援）' : '细项说明', 'note', details?.additionalNotes);
  add('trimWarning', '高低配差异提示', 'note', test.trimWarning);
  if (overseas) add('domesticDiffNote', '国产版差异说明', 'note', test.domesticDiffNote);
  add('reportUrl', '报告链接修正', 'url', test.reportUrl ?? undefined);
  return rows;
}

export function fieldLimit(input: Input) {
  return input === 'url' ? 1024 : input === 'text' ? 240 : 600;
}

export function correctionIssue(test: CrashTestRecord, field: ReportField, value: unknown, purpose: Purpose = 'write'): string {
  if (field.storedOnly && purpose === 'write') return '欧规指标口径未确认，请人工核对原规程后另提建议';
  if (field.choices) return field.choices.some(v => v === value) ? '' : '请选择列表中的建议值';
  if (field.input === 'year') return typeof value === 'number' && Number.isInteger(value) &&
    value >= 1000 && value <= 9999 ? '' : '请填写四位发布年份';
  if (field.input === 'rate') return typeof value === 'number' && Number.isFinite(value) &&
    value >= 0 && value <= 100 && /^\d+(?:\.\d{1,4})?$/.test(String(value))
    ? '' : '请输入 0 至 100 的得分率，最多四位小数';
  if (typeof value !== 'string' || !value.trim() || value !== value.trim() ||
    value.length > fieldLimit(field.input) || /[\x00-\x09\x0b-\x1f\x7f]/.test(value) ||
    (field.input !== 'note' && /[\n\r]/.test(value))) return '请填写有效建议，不要清空原资料';
  if (field.input === 'url' && !officialReport({ agency: test.agency, reportUrl: value }))
    return '请填写同一机构的官方报告详情链接';
  if (purpose === 'write' && test.agency === 'Euro-NCAP' && test.ncapScores &&
      (field.key === 'fix.protocolVersion' || field.key === 'fix.details.additionalNotes')) {
    const original = euroProtocol(test);
    const proposed = field.key === 'fix.protocolVersion'
      ? { ...test, protocolVersion: value }
      : { ...test, details: { ...test.details, additionalNotes: value } };
    if (original === 'unknown' || euroProtocol(proposed) !== original)
      return '欧规指标口径未确认或发生变化，请人工核对原规程和全部成绩';
  }
  return '';
}

export function validateCorrection(tests: CrashTestRecord[], fields: Record<string, unknown>, purpose: Purpose = 'write') {
  const index = fields.reportIndex;
  check(typeof index === 'number' && Number.isSafeInteger(index) && index >= 0 && index < tests.length,
    '找不到这份原报告，请重新选择');
  const test = tests[index];
  check(fields.agency === test.agency && fields.reportUrl === test.reportUrl && officialReport(test),
    '报告与原车型不一致，请重新选择');
  const result: Record<string, unknown> = { agency: test.agency, reportUrl: test.reportUrl, reportIndex: index };
  const allowed = reportFields(test, purpose);
  for (const key of Object.keys(fields)) {
    if (Object.hasOwn(result, key)) continue;
    const field = allowed.find(f => f.key === key);
    check(field, '只能建议修正这份报告的指定项目');
    const issue = correctionIssue(test, field, fields[key], purpose);
    check(!issue, field.label + ' · ' + issue);
    check(fields[key] !== field.original, field.label + '与原资料相同');
    result[key] = fields[key];
  }
  check(Object.keys(result).length > 3, '请至少修改一项报告内容');
  return result;
}
