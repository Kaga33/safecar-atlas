import type { CarModel, CrashTestRecord } from '../types/car';
import { isOverseasAgency } from '../utils/carFilters';
import { agencyName, chinaFields, euroFields, euroProtocol, officialReport } from '../utils/crashReportDisplay';
import { percentage } from '../utils/hardwareDisplay';
import { AlertIcon } from './Icons';
import { formatNcapStars, getNcapStarStyle } from './SafetyMetaBadges';

interface ReportProps {
  test: CrashTestRecord;
  car: CarModel;
  compact?: boolean;
}

export function OverseasNotice({ test, car, compact }: ReportProps) {
  if (!isOverseasAgency(test.agency)) return null;
  return (
    <div className="border-l-[3px] border-[var(--overseas-warn-bar)] bg-[var(--overseas-warn-bg)] text-[var(--overseas-warn-fg)] px-2.5 py-2 space-y-1 text-xs leading-relaxed">
      <strong className="flex items-start gap-1">
        <AlertIcon className="w-4 h-4 shrink-0" />
        海外版成绩 · 请核对国产版差异
      </strong>
      <p>本成绩只对应所列海外送测版本，不代表国内低配同样标配。</p>
      <p className={compact ? 'line-clamp-2' : ''}>{test.domesticDiffNote?.trim() || '差异资料待补'}</p>
      {car.dataSourceType === 'trim-inferred' && <p>{car.dataSourceNote}</p>}
    </div>
  );
}

export function OfficialLink({ test }: { test: CrashTestRecord }) {
  const report = officialReport(test);
  if (!report) return <p className="text-xs text-[var(--text-muted)]">本报告链接待核实</p>;
  return (
    <a className="inline-flex items-center min-h-11 text-xs font-semibold text-[var(--accent)] hover:underline"
      href={report.url} target="_blank" rel="noopener noreferrer">
      查看 {agencyName(test.agency)} 官方报告 ↗
    </a>
  );
}

export function Stars({ stars }: { stars: number }) {
  const { bg, fg, border } = getNcapStarStyle(stars);
  return (
    <span className="px-2 py-0.5 rounded-[2px] font-mono-num text-xs font-bold"
      style={{ backgroundColor: bg, color: fg, border: border && '1px solid ' + border }}>
      {formatNcapStars(stars)}
    </span>
  );
}

export function NcapBreakdown({ test, compact }: { test: CrashTestRecord; compact?: boolean }) {
  const euro = test.agency === 'Euro-NCAP';
  const protocol = euroProtocol(test);
  const scores = test.ncapScores;
  if (!scores || (euro && protocol === 'unknown')) return <p className="text-sm">指标口径待核实</p>;
  if (protocol === 'new') {
    return compact ? <p className="text-sm">新规分项见报告</p> : (
      <div className="text-sm leading-relaxed">
        <strong>新规四项 · 档案原注</strong>
        <p>{test.details?.additionalNotes}</p>
      </div>
    );
  }
  const fields = euro ? euroFields : chinaFields(test);
  const overall = percentage(scores.overallRate, '');
  return (
    <div className="text-xs space-y-2">
      {overall && <strong className="font-mono-num">综合得分率 {overall}</strong>}
      <div className={`grid gap-1.5 ${euro ? 'grid-cols-2 sm:grid-cols-4' : 'grid-cols-3'}`}>
        {fields.map(([key, label]) => {
          const value = percentage(scores[key], '');
          return (
            <div key={key} className="flex flex-col gap-1 justify-between bg-[var(--bg-canvas)] p-2 rounded-[2px]">
              <span className="text-[var(--text-secondary)]">{label}</span>
              <strong className="font-mono-num">{value || '分项未收录'}</strong>
              {value && !compact && (
                <div aria-hidden="true" className="h-1 w-full bg-[var(--border-subtle)]">
                  <div className="h-full bg-[var(--text-secondary)]" style={{ width: value }} />
                </div>
              )}
            </div>
          );
        })}
      </div>
    </div>
  );
}
