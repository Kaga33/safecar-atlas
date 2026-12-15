import { classifyDiffGroup, formatDiffValueDetail, isHighRiskDiffChange } from '../formHints';
import {
  BLOCKED_STATUS_SET,
  type SubmissionDetail,
  type WorkbenchDiffChange,
} from '../types';
import {
  PLAIN_STATUS_LABELS,
  formatDiffCodeDetail,
  formatDiffCodeLabel,
  formatDiffValueDetailZh,
  formatFieldPathZh,
  formatRiskClassLabel,
  formatRiskReasonZh,
  type DiffFormatContext,
} from '../zhLabels';

interface StructuredDiffViewProps {
  submission: SubmissionDetail;
  checkedGroups: Record<string, boolean>;
  onToggleGroupChecked?: (group: string) => void;
  showVerificationCheckboxes: boolean;
  defaultExpandLongValues?: boolean;
}

function DiffValueCell({
  value,
  fieldPath,
  context,
  defaultOpen,
  rawMode = false,
}: {
  value: unknown;
  fieldPath?: string;
  context?: DiffFormatContext;
  defaultOpen?: boolean;
  rawMode?: boolean;
}) {
  const { preview, full, truncated } = rawMode
    ? formatDiffValueDetail(value)
    : formatDiffValueDetailZh(value, fieldPath, 220, context);
  if (!truncated) {
    return <span className="whitespace-pre-wrap break-all">{full}</span>;
  }
  return (
    <div className="space-y-1">
      <div className="break-all text-[var(--text-secondary)]">{preview}</div>
      <details open={defaultOpen} data-testid="wb-diff-full-details">
        <summary className="cursor-pointer text-[var(--accent)] font-semibold select-none">
          展开查看完整内容（共 {full.length} 字）
        </summary>
        <pre
          data-testid="wb-diff-full-value"
          className="mt-1 p-2 rounded-[2px] bg-[var(--bg-canvas)] border border-[var(--border-subtle)] text-[12px] whitespace-pre-wrap break-all max-h-64 overflow-auto"
        >
          {full}
        </pre>
      </details>
    </div>
  );
}

export function StructuredDiffView({
  submission,
  checkedGroups,
  onToggleGroupChecked,
  showVerificationCheckboxes,
  defaultExpandLongValues = false,
}: StructuredDiffViewProps) {
  const diff = submission.diff;
  const changes = diff?.changes ?? [];
  const structuralDiffs = diff?.structuralDiffs ?? [];

  const grouped = new Map<string, WorkbenchDiffChange[]>();
  for (const ch of changes) {
    const group = classifyDiffGroup(ch.path, ch.code);
    const list = grouped.get(group) ?? [];
    list.push(ch);
    grouped.set(group, list);
  }

  const isBlocked =
    BLOCKED_STATUS_SET.has(submission.status) ||
    submission.riskClass === 'v1_paused' ||
    submission.riskClass === 'awaiting_03c' ||
    submission.riskClass === 'policy_redline';

  const isLowRisk = submission.riskClass === 'low_risk_ready';
  const hasTechDetails =
    Boolean(submission.frozenCandidateJsonSha256) ||
    Boolean(submission.frozenDiffSha256) ||
    changes.length > 0 ||
    structuralDiffs.length > 0 ||
    submission.eligible03cScopes.length > 0;

  return (
    <section
      data-testid="wb-structured-diff"
      className="bg-[var(--bg-surface)] border border-[var(--border-default)] rounded-[4px] p-4 space-y-4"
    >
      <div className="flex flex-wrap items-center justify-between gap-2 pb-2 border-b border-[var(--border-subtle)]">
        <div>
          <h3 className="text-sm font-bold text-[var(--text-primary)]">修改前后对照清单</h3>
          <p className="text-[12px] text-[var(--text-muted)] mt-0.5">
            当前状态：{PLAIN_STATUS_LABELS[submission.status]} · 第 {submission.version} 版
          </p>
        </div>
        <span
          data-testid="wb-risk-class-badge"
          className={`px-2 py-1 rounded-[2px] text-xs font-bold ${
            isLowRisk
              ? 'bg-[#DCFCE7] text-[#14532D]'
              : isBlocked
                ? 'bg-[#FEE2E2] text-[#7F1D1D]'
                : 'bg-[#FEF3C7] text-[#78350F]'
          }`}
        >
          {formatRiskClassLabel(submission.riskClass)}
        </span>
      </div>

      {submission.riskReasons.length > 0 && (
        <div
          data-testid="wb-risk-banner"
          className={`p-3 rounded-[2px] border-l-[3px] text-xs leading-relaxed space-y-1 ${
            isLowRisk
              ? 'bg-[#F0FDF4] border-l-[#15803D] text-[#14532D]'
              : isBlocked
                ? 'bg-[#FEF2F2] border-l-[#B91C1C] text-[#7F1D1D]'
                : 'bg-[#FFFBEB] border-l-[#D97706] text-[#78350F]'
          }`}
        >
          <div className="font-bold">
            {submission.riskClass === 'low_risk_ready' &&
              '低风险变更：经双人人工复核通过后可导出纯数据候选包'}
            {submission.riskClass === 'v1_paused' &&
              '涉及核心安全/共识字段（首版仅可人工复核，暂缓自动发布）'}
            {submission.riskClass === 'awaiting_03c' &&
              '高风险变更（需正式双人复核签名）：人工内容复核不等于密码学签名放行，本工作台不提供直接放行或签名入口'}
            {submission.riskClass === 'policy_redline' &&
              '触发保护红线：禁止导出或绕过安全保护规则'}
            {submission.riskClass === 'validation_failed' &&
              '资料格式或规则校验未通过，请按提示修正后重新提交'}
          </div>
          <ul className="list-disc pl-4 space-y-0.5">
            {submission.riskReasons.map((r) => (
              <li key={r}>{formatRiskReasonZh(r)}</li>
            ))}
          </ul>
        </div>
      )}

      {submission.validationErrors.length > 0 && (
        <div className="p-3 rounded-[2px] bg-[#FEF2F2] border border-[#FECACA] text-xs text-[#7F1D1D] space-y-1">
          <div className="font-bold">校验未通过项（共 {submission.validationErrors.length} 项）：</div>
          <ul className="list-disc pl-4 space-y-0.5">
            {submission.validationErrors.map((err) => (
              <li key={err}>{err}</li>
            ))}
          </ul>
        </div>
      )}

      {changes.length === 0 ? (
        <p className="text-xs text-[var(--text-muted)] py-4 text-center">
          提交草稿后，系统将自动生成修改前后对照清单供审核员逐项核对。
        </p>
      ) : (
        <div className="space-y-3">
          {Array.from(grouped.entries()).map(([groupName, rows]) => {
            const hasHighRisk = rows.some(isHighRiskDiffChange);
            return (
              <div
                key={groupName}
                className={`rounded-[2px] border ${
                  hasHighRisk ? 'border-[#FCA5A5]' : 'border-[var(--border-default)]'
                }`}
              >
                <div
                  className={`px-3 py-2 flex flex-wrap items-center justify-between gap-2 text-xs ${
                    hasHighRisk ? 'bg-[#FEF2F2] text-[#7F1D1D]' : 'bg-[var(--bg-subtle)] text-[var(--text-primary)]'
                  }`}
                >
                  <span className="font-bold">
                    {groupName}（{rows.length} 项）
                    {hasHighRisk && ' · 含安全或高风险变动'}
                  </span>
                  {showVerificationCheckboxes && onToggleGroupChecked && (
                    <label className="inline-flex items-center gap-1.5 cursor-pointer font-medium">
                      <input
                        type="checkbox"
                        checked={Boolean(checkedGroups[groupName])}
                        onChange={() => onToggleGroupChecked(groupName)}
                      />
                      <span>我已逐项核对本组原始证据与修改前后值</span>
                    </label>
                  )}
                </div>

                <div className="overflow-x-auto">
                  <table className="w-full text-left border-collapse text-xs">
                    <thead>
                      <tr className="border-b border-[var(--border-subtle)] bg-[var(--bg-canvas)] text-[var(--text-secondary)]">
                        <th className="py-2 px-2.5 font-semibold w-28">变更类型</th>
                        <th className="py-2 px-2.5 font-semibold w-52">修改字段</th>
                        <th className="py-2 px-2.5 font-semibold">修改前</th>
                        <th className="py-2 px-2.5 font-semibold">修改后</th>
                      </tr>
                    </thead>
                    <tbody>
                      {rows.map((row, idx) => {
                        const risky = isHighRiskDiffChange(row);
                        const badgeText = row.block ? '高风险' : formatDiffCodeLabel(row.code);
                        const detailText = formatDiffCodeDetail(row.code);
                        return (
                          <tr
                            key={`${row.code}-${row.target}-${row.path}-${idx}`}
                            className={`border-b border-[var(--border-subtle)] last:border-b-0 ${
                              risky ? 'bg-[#FFF5F5]' : 'bg-[var(--bg-surface)]'
                            }`}
                          >
                            <td className="py-2 px-2.5 align-top whitespace-nowrap">
                              <span
                                className={`inline-block px-1.5 py-0.5 rounded-[2px] text-[12px] font-bold ${
                                  row.block
                                    ? 'bg-[#B91C1C] text-white'
                                    : risky
                                      ? 'bg-[#F59E0B] text-[#18181B]'
                                      : 'bg-[#E2E8F0] text-[#334155]'
                                }`}
                              >
                                {badgeText}
                              </span>
                              {detailText !== badgeText && (
                                <div className="text-[11px] text-[var(--text-muted)] mt-0.5">{detailText}</div>
                              )}
                            </td>
                            <td className="py-2 px-2.5 align-top font-medium text-[var(--text-primary)] break-words">
                              {formatFieldPathZh(row.path, row.target)}
                            </td>
                            <td className="py-2 px-2.5 align-top text-[var(--text-secondary)]">
                              <DiffValueCell
                                value={row.before}
                                fieldPath={row.path}
                                context={{
                                  side: 'before',
                                  code: row.code,
                                  target: row.target,
                                }}
                                defaultOpen={defaultExpandLongValues}
                              />
                            </td>
                            <td className="py-2 px-2.5 align-top text-[var(--text-primary)] font-medium">
                              <DiffValueCell
                                value={row.after}
                                fieldPath={row.path}
                                context={{
                                  side: 'after',
                                  code: row.code,
                                  target: row.target,
                                  evidenceAssets: submission.evidenceAssets,
                                  carEvidenceImages: submission.carPayload?.evidenceImages,
                                }}
                                defaultOpen={defaultExpandLongValues}
                              />
                            </td>
                          </tr>
                        );
                      })}
                    </tbody>
                  </table>
                </div>
              </div>
            );
          })}
        </div>
      )}

      {/* Default-collapsed technical details for developer troubleshooting */}
      {hasTechDetails && (
        <details
          open={defaultExpandLongValues}
          data-testid="wb-structural-diffs-section"
          className="rounded-[2px] border border-[var(--border-default)] bg-[var(--bg-canvas)] p-3 text-xs"
        >
          <summary className="cursor-pointer font-semibold text-[var(--text-secondary)] select-none">
            查看技术详情（供开发者排障：校验摘要与原始字段路径）
          </summary>
          <div className="mt-2.5 space-y-3 font-mono-num text-[12px] text-[var(--text-secondary)]">
            <div className="space-y-1 p-2 rounded-[2px] border border-[var(--border-subtle)] bg-[var(--bg-surface)]">
              {submission.riskClass && <div>riskClass: {submission.riskClass}</div>}
              {submission.frozenCandidateJsonSha256 && (
                <div className="break-all">冻结候选 SHA-256: {submission.frozenCandidateJsonSha256}</div>
              )}
              {submission.frozenDiffSha256 && (
                <div className="break-all">差异摘要 SHA-256: {submission.frozenDiffSha256}</div>
              )}
              {submission.eligible03cScopes.length > 0 && (
                <div>匹配 03-C 策略范围：{submission.eligible03cScopes.join(', ')}</div>
              )}
            </div>

            {changes.length > 0 && (
              <div className="space-y-1">
                <div className="font-semibold text-[var(--text-primary)]">
                  原始规则差异码（共 {changes.length} 项）
                </div>
                <ul className="space-y-1">
                  {changes.map((row, idx) => (
                    <li
                      key={`raw-${row.code}-${row.target}-${row.path}-${idx}`}
                      className="p-1.5 rounded-[2px] border border-[var(--border-subtle)] bg-[var(--bg-surface)] space-y-1 break-all"
                    >
                      <div className="font-semibold text-[var(--text-primary)]">
                        [{row.block ? 'BLOCK' : 'INFO'} · {row.code}] {row.target}
                        {row.path ? `.${row.path}` : ''}
                      </div>
                      {(row.before !== undefined || row.after !== undefined) && (
                        <div className="grid grid-cols-1 md:grid-cols-2 gap-2">
                          <div>
                            <span className="text-[var(--text-muted)]">Before: </span>
                            <DiffValueCell value={row.before} defaultOpen={defaultExpandLongValues} rawMode />
                          </div>
                          <div>
                            <span className="text-[var(--text-muted)]">After: </span>
                            <DiffValueCell value={row.after} defaultOpen={defaultExpandLongValues} rawMode />
                          </div>
                        </div>
                      )}
                    </li>
                  ))}
                </ul>
              </div>
            )}

            {structuralDiffs.length > 0 && (
              <div className="space-y-1.5">
                <div className="font-semibold text-[var(--text-primary)]">
                  完整结构化差异清单（structuralDiffs 共 {structuralDiffs.length} 项）
                </div>
                <ul className="space-y-2">
                  {structuralDiffs.map((sd, idx) => (
                    <li
                      key={`${sd.kind}-${sd.target}-${sd.path.join('.')}-${idx}`}
                      className="p-2 rounded-[2px] border border-[var(--border-subtle)] bg-[var(--bg-surface)] space-y-1"
                    >
                      <div className="font-semibold text-[var(--text-primary)]">
                        [{sd.kind}] {sd.target}
                        {sd.path.length > 0 ? `.${sd.path.join('.')}` : ''}
                      </div>
                      <div className="grid grid-cols-1 md:grid-cols-2 gap-2">
                        <div>
                          <span className="text-[var(--text-muted)]">Before: </span>
                          <DiffValueCell value={sd.before} defaultOpen={defaultExpandLongValues} rawMode />
                        </div>
                        <div>
                          <span className="text-[var(--text-muted)]">After: </span>
                          <DiffValueCell value={sd.after} defaultOpen={defaultExpandLongValues} rawMode />
                        </div>
                      </div>
                    </li>
                  ))}
                </ul>
              </div>
            )}
          </div>
        </details>
      )}
    </section>
  );
}
