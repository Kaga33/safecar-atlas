import { classifyDiffGroup, formatDiffValueDetail, isHighRiskDiffChange } from '../formHints';
import {
  BLOCKED_STATUS_SET,
  STATUS_LABELS,
  type SubmissionDetail,
  type WorkbenchDiffChange,
} from '../types';

interface StructuredDiffViewProps {
  submission: SubmissionDetail;
  checkedGroups: Record<string, boolean>;
  onToggleGroupChecked?: (group: string) => void;
  showVerificationCheckboxes: boolean;
  defaultExpandLongValues?: boolean;
}

function DiffValueCell({ value, defaultOpen }: { value: unknown; defaultOpen?: boolean }) {
  const { preview, full, truncated } = formatDiffValueDetail(value);
  if (!truncated) {
    return <span className="whitespace-pre-wrap break-all">{full}</span>;
  }
  return (
    <div className="space-y-1">
      <div className="break-all text-[var(--text-secondary)]">{preview}</div>
      <details open={defaultOpen} data-testid="wb-diff-full-details">
        <summary className="cursor-pointer text-[var(--accent)] font-semibold select-none">
          展开查看完整值（共 {full.length} 字符，含全部数组尾项）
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

  return (
    <section
      data-testid="wb-structured-diff"
      className="bg-[var(--bg-surface)] border border-[var(--border-default)] rounded-[4px] p-4 space-y-4"
    >
      <div className="flex flex-wrap items-center justify-between gap-2 pb-2 border-b border-[var(--border-subtle)]">
        <div>
          <h3 className="text-sm font-bold text-[var(--text-primary)]">
            修改前后结构化字段级 Diff（权威来源：服务端 trusted catalog_guard.py + validate_cars.py）
          </h3>
          <p className="font-mono-num text-[12px] text-[var(--text-muted)] mt-0.5">
            状态：{STATUS_LABELS[submission.status]} · 版本 v{submission.version}
            {submission.frozenCandidateJsonSha256 &&
              ` · 冻结候选 SHA-256: ${submission.frozenCandidateJsonSha256.slice(0, 16)}…`}
          </p>
        </div>
        <span
          className={`px-2 py-1 rounded-[2px] text-xs font-bold ${
            isLowRisk
              ? 'bg-[#DCFCE7] text-[#14532D]'
              : isBlocked
                ? 'bg-[#FEE2E2] text-[#7F1D1D]'
                : 'bg-[#FEF3C7] text-[#78350F]'
          }`}
        >
          {submission.riskClass ? `风险分级：${submission.riskClass}` : '草稿尚未冻结计算 Diff'}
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
            {submission.riskClass === 'low_risk_ready' && '低风险通道：人工双人复核通过后可导出受控纯数据候选包'}
            {submission.riskClass === 'v1_paused' && '首版暂停发布（硬阻塞）：允许提案、Diff 与人工复核，但首版禁止自动导出/发布'}
            {submission.riskClass === 'awaiting_03c' &&
              '待 03-C 正式签名审批（硬阻塞）：人工内容复核不等于密码学签名放行，本工作台不提供解锁或签名入口'}
            {submission.riskClass === 'policy_redline' &&
              '触发 catalog_guard 策略永久红线（硬阻塞）：严禁导出或绕过保护规则'}
            {submission.riskClass === 'validation_failed' && 'validate_cars.py 或数据契约校验未通过'}
          </div>
          <ul className="list-disc pl-4 space-y-0.5">
            {submission.riskReasons.map((r) => (
              <li key={r}>{r}</li>
            ))}
          </ul>
          {submission.eligible03cScopes.length > 0 && (
            <div className="font-mono-num text-[12px]">
              匹配 03-C 策略范围（仅标识，仍硬阻塞）：{submission.eligible03cScopes.join(', ')}
            </div>
          )}
        </div>
      )}

      {submission.validationErrors.length > 0 && (
        <div className="p-3 rounded-[2px] bg-[#FEF2F2] border border-[#FECACA] text-xs text-[#7F1D1D] space-y-1">
          <div className="font-bold">校验错误（共 {submission.validationErrors.length} 项）：</div>
          <ul className="list-disc pl-4 space-y-0.5 font-mono-num">
            {submission.validationErrors.map((err) => (
              <li key={err}>{err}</li>
            ))}
          </ul>
        </div>
      )}

      {changes.length === 0 ? (
        <p className="text-xs text-[var(--text-muted)] py-4 text-center">
          提交草稿后，将由后端真实 catalog_guard.py 生成完整字段级差异清单。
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
                    {hasHighRisk && ' · 含高风险/安全字段变更'}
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
                        <th className="py-2 px-2.5 font-semibold w-24">级别 / 代码</th>
                        <th className="py-2 px-2.5 font-semibold w-48">字段路径</th>
                        <th className="py-2 px-2.5 font-semibold">修改前（Before）</th>
                        <th className="py-2 px-2.5 font-semibold">修改后（After）</th>
                      </tr>
                    </thead>
                    <tbody>
                      {rows.map((row, idx) => {
                        const risky = isHighRiskDiffChange(row);
                        return (
                          <tr
                            key={`${row.code}-${row.target}-${row.path}-${idx}`}
                            className={`border-b border-[var(--border-subtle)] last:border-b-0 ${
                              risky ? 'bg-[#FFF5F5]' : 'bg-[var(--bg-surface)]'
                            }`}
                          >
                            <td className="py-2 px-2.5 align-top font-mono-num whitespace-nowrap">
                              <span
                                className={`inline-block px-1.5 py-0.5 rounded-[2px] text-[12px] font-bold mr-1 ${
                                  row.block
                                    ? 'bg-[#B91C1C] text-white'
                                    : risky
                                      ? 'bg-[#F59E0B] text-[#18181B]'
                                      : 'bg-[#E2E8F0] text-[#334155]'
                                }`}
                              >
                                {row.block ? 'BLOCK' : 'INFO'}
                              </span>
                              <div className="text-[12px] text-[var(--text-secondary)] mt-0.5">{row.code}</div>
                            </td>
                            <td className="py-2 px-2.5 align-top font-mono-num text-[var(--text-primary)] break-all">
                              {row.target}
                              {row.path ? `.${row.path}` : ''}
                            </td>
                            <td className="py-2 px-2.5 align-top font-mono-num text-[var(--text-secondary)]">
                              <DiffValueCell value={row.before} defaultOpen={defaultExpandLongValues} />
                            </td>
                            <td className="py-2 px-2.5 align-top font-mono-num text-[var(--text-primary)] font-medium">
                              <DiffValueCell value={row.after} defaultOpen={defaultExpandLongValues} />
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

          {/* P1-8: Full structural_business_diffs expandable inspector matching frozen snapshot */}
          {structuralDiffs.length > 0 && (
            <details
              open={defaultExpandLongValues}
              data-testid="wb-structural-diffs-section"
              className="rounded-[2px] border border-[var(--border-default)] bg-[var(--bg-canvas)] p-3 text-xs"
            >
              <summary className="cursor-pointer font-bold text-[var(--text-primary)] select-none">
                展开完整结构化差异清单（structuralDiffs 共 {structuralDiffs.length} 项 · 与冻结快照逐字节一致）
              </summary>
              <ul className="mt-2 space-y-2">
                {structuralDiffs.map((sd, idx) => (
                  <li
                    key={`${sd.kind}-${sd.target}-${sd.path.join('.')}-${idx}`}
                    className="p-2 rounded-[2px] border border-[var(--border-subtle)] bg-[var(--bg-surface)] font-mono-num space-y-1"
                  >
                    <div className="font-semibold text-[var(--text-primary)]">
                      [{sd.kind}] {sd.target}
                      {sd.path.length > 0 ? `.${sd.path.join('.')}` : ''}
                    </div>
                    <div className="grid grid-cols-1 md:grid-cols-2 gap-2">
                      <div>
                        <span className="text-[var(--text-muted)]">Before: </span>
                        <DiffValueCell value={sd.before} defaultOpen={defaultExpandLongValues} />
                      </div>
                      <div>
                        <span className="text-[var(--text-muted)]">After: </span>
                        <DiffValueCell value={sd.after} defaultOpen={defaultExpandLongValues} />
                      </div>
                    </div>
                  </li>
                ))}
              </ul>
            </details>
          )}
        </div>
      )}
    </section>
  );
}
