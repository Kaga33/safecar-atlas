import { describe, expect, it, vi } from 'vitest';
import { catalog, validatePayload } from '../teamContract';
import { reportFields, validateCorrection } from '../teamReportCorrection';
import { correctionDraft, readInputs } from '../teamReportEditor';
import { euroProtocol } from '../../utils/crashReportDisplay';
import type { CrashTestRecord, TestAgency } from '../../types/car';

vi.hoisted(() => { vi.stubGlobal('__TEAM_BASE__', 'a'.repeat(64)); });

function find(test: (r: CrashTestRecord) => boolean) {
  const car = catalog.find(c => c.crashTests.some(test))!;
  const reportIndex = car.crashTests.findIndex(test);
  const report = car.crashTests[reportIndex];
  const fields = { reportIndex, agency: report.agency, reportUrl: report.reportUrl };
  const validate = (more: Record<string, unknown>) => validatePayload('report', car.id,
    { title: '合成修正', note: '隔离核对', fields: { ...fields, ...more } }, true, []);
  return { car, reportIndex, report, fields, validate };
}

describe('报告修正与正式资料隔离', () => {
  it('原报告现有分项均可查看，逐项打开原值不会产生虚假差异', () => {
    for (const car of catalog) {
      car.crashTests.forEach((test, index) => {
        const rows = reportFields(test);
        const originals = Object.fromEntries(rows
          .filter(row => row.original != null)
          .map(row => [row.key, row.original]));
        const values = Object.entries(test).flatMap(([key, value]) => {
          if (key === 'agency' || value == null) return [];
          if (typeof value !== 'object') return [['fix.' + key, value]];
          return Object.entries(value).filter(([, v]) => v != null).map(([sub, v]) => ['fix.' + key + '.' + sub, v]);
        });
        expect(originals).toEqual(Object.fromEntries(values));
        expect(correctionDraft(test, index, readInputs(originals))).toMatchObject({ count: 0, issues: {} });
      });
    }
  });

  it('完整目录逐份定位、保留原件并往返，收到的修正值不进入原车', () => {
    for (const car of catalog) {
      car.crashTests.forEach((r, index) => {
        const before = structuredClone(r);
        const patch = correctionDraft(r, index, { 'fix.testedTrim': '单元测试配置' });
        expect(patch.issue).toBe('');
        expect(patch.count).toBe(1);
        const payload = { title: '合成修正', note: '测试依据', fields: patch.fields };
        const valid = validatePayload('report', car.id, payload, true, []);
        expect(valid).toEqual(payload);
        expect(correctionDraft(r, index, readInputs(valid.fields)).fields).toEqual(patch.fields);
        expect(r).toEqual(before);
        expect(new Set(patch.rows.map(f => f.key)).size).toBe(patch.rows.length);
        for (const row of patch.rows) {
          if (row.original !== undefined) {
            const initial = correctionDraft(r, index, { [row.key]: String(row.original) });
            expect(initial.count).toBe(0);
            expect(initial.issues).toEqual({});
          }
        }
      });
    }
  });

  it('拒绝空改动、错误定位、跨车、跨机构和受保护原字段', () => {
    const { car, report, fields, validate } = find(r => r.agency === 'IIHS');
    const proposal = { 'fix.testedTrim': '合成' };
    expect(() => validate({})).toThrow();
    expect(() => validate({ 'fix.testedTrim': report.testedTrim })).toThrow();
    for (const v of [true, false, null, -1, '0', 1.5, Infinity, NaN, car.crashTests.length])
      expect(() => validate({ ...proposal, reportIndex: v })).toThrow();
    for (const invalid of [
      { agency: 'C-IASI' }, { reportUrl: 'https://www.iihs.org/ratings/vehicle/other/test/2000' },
      { crashTests: [] }, { 'fix.carId': 'other' }, { 'fix.domesticDiffNote': null },
      { 'fix.testedTrim': ' ' }, { 'fix.protocolVersion': 'x\nz' }, { 'fix.reportUrl': 'javascript:alert(1)' },
      { 'fix.reportUrl': 'https://www.iihs.org/ratings/vehicle/other/test/2000#fragment' },
      { 'fix.reportUrl': 'https://www.ciasi.org.cn/products/show-906.html' },
      { 'fix.details.additionalNotes': '字'.repeat(601) }, { 'fix.summary.occupantSafety': 'G' },
      { 'fix.iihsSummary.award': 'G' }, { 'fix.iihsSummary.sideImpact': 'G+' },
      { 'fix.testYear': false }, { 'fix.testYear': '2025' }, { 'fix.testYear': 2025.5 },
      { 'fix.__proto__': 'x' }, { constructor: 'x' }, { safetyProfile: {} }, { 'fix.details': {} },
    ]) expect(() => validate({ ...proposal, ...invalid })).toThrow();
    const other = catalog.find(c => c.id !== car.id && !c.crashTests.some(t => t.reportUrl === fields.reportUrl))!;
    const change = { title: '合成', note: '合成', fields: { ...fields, ...proposal } };
    expect(() => validatePayload('report', other.id, change, false, [])).toThrow();
    expect(() => validatePayload('edit_car', car.id, change, false, [])).toThrow();
    expect(validate({ 'fix.reportUrl': 'https://www.iihs.org/ratings/vehicle/other/test/2000' }).fields)
      .toMatchObject(fields);
  });

  it('保留数值零和小数，拒绝布尔值、未填、非有限数与越界，恢复原值即移出变更', () => {
    const { report, reportIndex, validate } = find(r => r.agency === 'C-NCAP' && !!r.ncapScores?.overallRate);
    const key = 'fix.ncapScores.overallRate';
    for (const val of [true, false, null, '1', 100.1, -1, Infinity, NaN, 1e-8])
      expect(() => validate({ [key]: val })).toThrow();
    for (const val of ['', ' ', '90.', '1e1', '-0.1', '2.12345', '0x50', 'Infinity', '100.01'])
      expect(correctionDraft(report, reportIndex, { [key]: val }).issues[key]).toBeTruthy();
    for (const val of [0, 63.15]) {
      expect(validate({ [key]: val }).fields[key]).toBe(val);
      expect(correctionDraft(report, reportIndex, { [key]: String(val) }).fields[key]).toBe(val);
    }
    const unchanged = correctionDraft(report, reportIndex, { [key]: String(report.ncapScores!.overallRate) });
    expect(unchanged.count).toBe(0);
    expect(unchanged.issue).toContain('至少');
  });

  it('四家机构按原报告选字段，欧规切换文字不改变历史维度', () => {
    const entries: [TestAgency, string, unknown][] = [
      ['C-IASI', 'fix.summary.occupantSafety', 'G+'],
      ['C-NCAP', 'fix.ncapScores.stars', 5.5],
      ['IIHS', 'fix.iihsSummary.moderateOverlapFront', 'M'],
    ];
    for (const [agency, key, value] of entries) {
      const r = find(t => t.agency === agency && reportFields(t).some(x => x.key === key && x.original !== value));
      expect(r.validate({ [key]: value }).fields[key]).toBe(value);
    }
    const recent = find(t => euroProtocol(t) === 'new');
    const older = find(t => euroProtocol(t) === 'traditional');
    expect(reportFields(recent.report).map(f => f.label)).toEqual(expect.arrayContaining(['碰撞防护','碰撞预防','安全驾驶','细项说明（含撞后救援）']));
    expect(reportFields(older.report).map(f => f.label)).toContain('儿童乘员');
    expect(() => recent.validate({ 'fix.ncapScores.childOccupantRate': 75 })).toThrow();
    expect(() => recent.validate({ 'fix.ncapScores.stars': 5.5 })).toThrow();
    expect(() => recent.validate({ 'fix.ncapScores.overallRate': 50 })).toThrow();
    expect(recent.validate({ 'fix.domesticDiffNote': 'full' }).fields['fix.domesticDiffNote']).toBe('full');
  });

  it('欧规允许跨年发布，修正规程或说明时不能把旧成绩带入未知口径', () => {
    const { report, reportIndex, validate } = find(t => euroProtocol(t) === 'new' && t.testYear !== 2027);
    expect(validate({ 'fix.testYear': 2027 }).fields['fix.testYear']).toBe(2027);
    const futureVersion = '2027版欧规五星规程';
    for (const [key, value] of [
      ['fix.protocolVersion', futureVersion],
      ['fix.details.additionalNotes', '不含原报告分项说明'],
    ]) {
      expect(() => validate({ [key]: value })).toThrow('人工核对');
      expect(correctionDraft(report, reportIndex, { [key]: value }).issues[key]).toContain('人工核对');
    }
    const future = { ...report, testYear: 2027, protocolVersion: futureVersion };
    expect(reportFields(future).some(f => f.key.startsWith('fix.ncapScores.'))).toBe(false);
    expect(correctionDraft(future, reportIndex, { 'fix.protocolVersion': report.protocolVersion })
      .issues['fix.protocolVersion']).toContain('人工核对');
  });

  it('旧稿只读保留欧规原建议，仍核对报告归属、字段和类型，写入按当前规程检查', () => {
    const { car, report, fields, reportIndex } = find(t => euroProtocol(t) === 'new');
    const read = (patch: Record<string, unknown>) => validatePayload('report', car.id, {
      title: '历史修正', note: '合成依据', fields: { ...fields, ...patch },
    }, true, [], 'stored');
    for (const patch of [
      { 'fix.protocolVersion': '规程待核实' },
      { 'fix.details.additionalNotes': '旧稿未列出所有分项' },
    ]) {
      const stored = read(patch);
      expect(stored.fields).toEqual({ ...fields, ...patch });
      for (const submit of [false, true])
        expect(() => validatePayload('report', car.id, stored, submit, [])).toThrow('人工核对');
    }
    for (const invalid of [
      { 'fix.protocolVersion': '规程待核实', reportIndex: reportIndex + 1 },
      { 'fix.details.additionalNotes': false }, { 'fix.protocolVersion': '旧\n规程' },
      { 'fix.ncapScores.overallRate': 42 }, { 'fix.ncapScores.stars': true },
    ]) expect(() => read(invalid)).toThrow();

    const unknown = { ...report, protocolVersion: '未知规程' };
    const old = { ...fields, reportIndex: 0, 'fix.ncapScores.stars': report.ncapScores?.stars === 4 ? 3 : 4 };
    expect(validateCorrection([unknown], old, 'stored')).toEqual(old);
    expect(() => validateCorrection([unknown], { ...old, 'fix.ncapScores.stars': true }, 'stored')).toThrow();
    expect(() => validateCorrection([unknown], old)).toThrow();
    const draft = correctionDraft(unknown, 0, readInputs(old));
    expect(draft.issues['fix.ncapScores.stars']).toContain('规程');
    expect(Object.hasOwn(draft.fields, 'fix.ncapScores.stars')).toBe(false);
    expect(draft.rows.some(row => row.key === 'fix.ncapScores.stars')).toBe(true);
    expect(correctionDraft(unknown, 0, {}).rows.some(row => row.key === 'fix.ncapScores.stars')).toBe(false);
  });
});
