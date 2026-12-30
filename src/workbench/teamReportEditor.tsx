import { useState } from 'react';
import { GradeBadge } from '../components/GradeBadge';
import { GRADE_LABELS, type CrashTestRecord, type SafetyGrade } from '../types/car';
import { agencyName, euroProtocol } from '../utils/crashReportDisplay';
import { officialReport } from '../utils/fieldEvidence';
import { correctionIssue, fieldLimit, reportFields, type ReportField } from './teamReportCorrection';

const control = 'mt-1 min-h-11 w-full min-w-0 rounded-sm border border-slate-400 bg-white px-3 py-2 text-base';
const button = 'min-h-11 shrink-0 cursor-pointer rounded-sm px-3 text-sm font-bold text-[var(--accent)] disabled:opacity-50';
const box = 'min-w-0 space-y-2 rounded-sm border border-slate-300 bg-white p-4';

export function reportTitle(test: CrashTestRecord, index: number) {
  return '第 ' + (index + 1) + ' 份 · ' + agencyName(test.agency) + ' · ' + test.testYear + ' 年';
}

function formatted(field: ReportField, value: unknown) {
  if (value === undefined || value === '') return '未记录';
  if (field.input === 'award' && value === 'None') return '无奖项';
  if (field.input === 'grade' && value === 'N/A') return '未测';
  if (field.input === 'stars') return value === 5.5 ? '5 星+' : value + ' 星';
  if (field.input === 'rate') return value + '%';
  return String(value);
}

export function reportValue(field: ReportField, value: unknown) {
  if (field.input === 'grade' && typeof value === 'string' && Object.hasOwn(GRADE_LABELS, value))
    return <GradeBadge grade={value as SafetyGrade} size="sm" />;
  return formatted(field, value);
}

type HistoryProps = {
  tests: CrashTestRecord[];
  correct?: (index: number) => void;
  blocked: boolean;
  open: boolean;
};

function ScoreDetails({ test }: { test: CrashTestRecord }) {
  const [visible, setVisible] = useState(false);
  return (
    <details onToggle={e => setVisible(e.currentTarget.open)}>
      <summary className="min-h-11 cursor-pointer py-3 font-semibold text-[var(--accent)]">查看成绩与原报告资料</summary>
      {visible && (
        <dl>
          {reportFields(test, 'stored').filter(row => row.original !== undefined).map(row => (
            <div key={row.key} className="grid min-w-0 gap-1 border-t border-slate-200 py-2 sm:grid-cols-[11rem_minmax(0,1fr)]">
              <dt className="text-slate-600">{row.input === 'url' ? '原报告链接' : row.label}</dt>
              <dd className="whitespace-pre-wrap break-all">{reportValue(row, row.original)}</dd>
            </div>
          ))}
        </dl>
      )}
    </details>
  );
}

export function ReportHistory({ tests, correct, blocked, open }: HistoryProps) {
  if (!tests.length) return null;
  return (
    <details className={box} open={open}>
      <summary className="min-h-11 cursor-pointer py-3 text-sm font-bold">
        原车历史报告（{tests.length}）<span className="whitespace-nowrap">· {correct ? '查看或修正' : '只读'}</span>
      </summary>
      {correct && <p className="text-sm text-slate-600">
        {blocked ? '请先保存当前输入或核对上次操作，再另提修正。' : '每份报告单独提出修正。原成绩保留，修正建议交站长审核。'}
      </p>}
      {tests.map((test, index) => (
        <section key={index} className="min-w-0 space-y-1 border-t border-slate-200 pt-3 text-sm">
          <div className="flex flex-wrap items-center justify-between gap-2">
            <strong>{reportTitle(test, index)}</strong>
            {correct && officialReport(test) && <button
              type="button" className={button + ' bg-blue-50'} disabled={blocked}
              onClick={() => correct(index)}
            >提出修正<span className="sr-only"> · {reportTitle(test, index)}</span></button>}
          </div>
          <p className="break-all">{test.testedTrim}</p>
          <ScoreDetails test={test} />
        </section>
      ))}
    </details>
  );
}

export type ReportInputs = Record<string, string>;

export function readInputs(fields: Record<string, unknown>): ReportInputs {
  return Object.fromEntries(Object.entries(fields)
    .filter(([key]) => key.startsWith('fix.')).map(([key, v]) => [key, String(v)]));
}

// Keep incomplete numbers editable. Empty or malformed input must not coerce to zero.
function proposed(row: ReportField, raw: string) {
  if (row.input === 'year') return /^[1-9]\d{3}$/.test(raw) ? Number(raw) : null;
  if (row.input === 'rate' || row.input === 'stars')
    return /^\d{1,3}(?:\.\d{1,4})?$/.test(raw) ? Number(raw) : null;
  return raw.trim();
}

export function correctionDraft(test: CrashTestRecord, index: number, inputs: ReportInputs) {
  // Show a retired field only while the old proposal is present, so the author can remove it.
  const rows = reportFields(test, 'stored').filter(row => !row.storedOnly || Object.hasOwn(inputs, row.key));
  const fields: Record<string, unknown> = { agency: test.agency, reportUrl: test.reportUrl, reportIndex: index };
  const issues: Record<string, string> = {};
  for (const row of rows) {
    if (!Object.hasOwn(inputs, row.key)) continue;
    const value = proposed(row, inputs[row.key]);
    if (row.original === value) continue;
    const issue = correctionIssue(test, row, value);
    if (issue) issues[row.key] = issue;
    else fields[row.key] = value;
  }
  const count = Object.keys(fields).length - 3;
  const issue = Object.keys(issues).length ? '请修正标出的报告项目' : !count ? '请至少修改一项报告内容' : '';
  return { rows, fields, issues, issue, count };
}

type Props = {
  test: CrashTestRecord;
  index: number;
  inputs: ReportInputs;
  draft: ReturnType<typeof correctionDraft>;
  onChange: (inputs: ReportInputs) => void;
};

export function ReportCorrection({ test, index, inputs, draft, onChange }: Props) {
  function update(key: string, value?: string) {
    const next = { ...inputs };
    if (value === undefined) delete next[key];
    else next[key] = value;
    onChange(next);
  }
  return (
    <section className="min-w-0 space-y-2">
      <div className="space-y-1 break-all bg-slate-50 p-3">
        <strong>{reportTitle(test, index)} · {test.testedTrim}</strong>
        <p>{test.protocolVersion} · 请按原报告规程逐项核对。</p>
        <p className="text-xs text-slate-600">原报告链接　{test.reportUrl}</p>
        {euroProtocol(test) === 'new' && <p>撞后救援记在「细项说明」中，修正时请保留其余项目。</p>}
        {(test.agency === 'IIHS' || test.agency === 'Euro-NCAP') &&
          <p>海外成绩仅供参考，请分清送测市场、年款和国内版本。</p>}
      </div>
      <div className="flex flex-wrap justify-between gap-1 pt-1 font-bold">
        <h3>修改测试资料</h3>
        <span className="text-[var(--accent)]" role="status">已改 {draft.count} 项</span>
      </div>
      {draft.rows.map(row => {
        const key = row.key;
        const editing = Object.hasOwn(inputs, key);
        const issue = draft.issues[key];
        const props = {
          className: control,
          value: inputs[key],
          'aria-invalid': !!issue,
          'aria-describedby': issue ? 'error-' + key : undefined,
          onChange: (e: { target: { value: string } }) => update(key, e.target.value),
        };
        return (
          <div className="min-w-0 space-y-1 border-t border-slate-200 py-2" key={key}>
            <div className="flex items-center justify-between gap-2">
              <strong>{row.label}</strong>
              <button
                type="button" className={button + ' border border-blue-200'}
                aria-expanded={editing}
                onClick={() => update(key, editing ? undefined : String(row.original ?? ''))}
              >{editing ? '恢复原值' : '修改'}<span className="sr-only"> · {row.label}</span></button>
            </div>
            <p className="whitespace-pre-wrap break-all text-slate-600">原值　{reportValue(row, row.original)}</p>
            {editing && <label className="block bg-blue-50 p-2 text-blue-950">
              建议值 · {row.label}{row.input === 'rate' ? '（%）' : ''}
              {row.choices ? (
                <select {...props} disabled={row.storedOnly}>
                  {row.original === undefined && <option value="">请选择</option>}
                  {row.choices.map(v => <option key={v} value={v}>{formatted(row, v)}</option>)}
                </select>
              ) : row.input === 'note' ? (
                <textarea {...props} rows={4} maxLength={fieldLimit(row.input)} />
              ) : (
                <input {...props} type={row.input === 'url' ? 'url' : 'text'} maxLength={fieldLimit(row.input)}
                  inputMode={row.input === 'rate' ? 'decimal' : row.input === 'year' ? 'numeric' : undefined} />
              )}
            </label>}
            {issue && <p id={'error-' + key} className="text-red-700">{issue}</p>}
          </div>
        );
      })}
    </section>
  );
}
