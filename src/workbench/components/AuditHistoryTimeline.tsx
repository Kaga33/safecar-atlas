import type { AuditChainVerification, ReviewEventRecord } from '../types';
import {
  formatActorWithRole,
  formatAuditActionZh,
  formatAuditReasonZh,
  formatAuditStatusFlowZh,
  formatBeijingTime,
  formatRiskClassLabel,
} from '../zhLabels';

interface AuditHistoryTimelineProps {
  events: ReviewEventRecord[];
  verification: AuditChainVerification | null;
  title?: string;
}

export function AuditHistoryTimeline({
  events,
  verification,
  title = '本提交审核历史',
}: AuditHistoryTimelineProps) {
  return (
    <section
      data-testid="wb-audit-timeline"
      className="bg-[var(--bg-surface)] border border-[var(--border-default)] rounded-[4px] p-4 space-y-3"
    >
      <div className="flex flex-wrap items-center justify-between gap-2 pb-2 border-b border-[var(--border-subtle)]">
        <h3 className="text-sm font-bold text-[var(--text-primary)]">{title}</h3>
        {verification && (
          <span
            data-testid="wb-audit-chain-badge"
            className={`px-2 py-0.5 rounded-[2px] text-[12px] font-semibold ${
              verification.ok ? 'bg-[#DCFCE7] text-[#14532D]' : 'bg-[#FEE2E2] text-[#7F1D1D]'
            }`}
          >
            {verification.ok
              ? `防篡改校验通过（共 ${verification.eventCount} 条记录）`
              : `防篡改校验异常：${verification.errors.join('；')}`}
          </span>
        )}
      </div>

      {events.length === 0 ? (
        <p className="text-xs text-[var(--text-muted)] py-3">暂无审核历史记录</p>
      ) : (
        <>
          <ol className="space-y-2">
            {events.map((evt) => {
              const actionText = formatAuditActionZh(evt.action, evt.metadata);
              const flowText = formatAuditStatusFlowZh(evt.fromStatus, evt.toStatus);
              return (
                <li
                  key={evt.eventId}
                  className="p-2.5 rounded-[2px] border border-[var(--border-subtle)] bg-[var(--bg-canvas)] text-xs space-y-1"
                >
                  <div className="flex flex-wrap items-center justify-between gap-2">
                    <span className="font-bold text-[var(--text-primary)]">
                      #{evt.seq} · {actionText}
                      {flowText ? `（${flowText}）` : ''}
                    </span>
                    <span className="text-[12px] text-[var(--text-muted)]">
                      {formatBeijingTime(evt.createdAt)} · {formatActorWithRole(evt.actorId, evt.actorRole)}
                    </span>
                  </div>
                  <div className="text-[var(--text-secondary)]">说明：{formatAuditReasonZh(evt)}</div>
                  {evt.riskClass && (
                    <div className="text-[12px] text-[var(--text-muted)]">
                      风险分级：{formatRiskClassLabel(evt.riskClass)}
                    </div>
                  )}
                </li>
              );
            })}
          </ol>

          <details
            data-testid="wb-audit-hash-details"
            className="rounded-[2px] border border-[var(--border-default)] bg-[var(--bg-canvas)] p-2.5 text-xs"
          >
            <summary className="cursor-pointer font-semibold text-[var(--text-secondary)] select-none">
              查看防篡改校验记录（供开发者核验）
            </summary>
            <div className="mt-2 space-y-2 font-mono-num text-[12px] text-[var(--text-muted)]">
              {verification && (
                <div className="p-2 rounded-[2px] border border-[var(--border-subtle)] bg-[var(--bg-surface)] break-all">
                  最新链节点：#{verification.latestSeq} · latestEventHash: {verification.latestEventHash}
                </div>
              )}
              <ul className="space-y-1.5">
                {events.map((evt) => (
                  <li
                    key={`hash-${evt.eventId}`}
                    className="p-2 rounded-[2px] border border-[var(--border-subtle)] bg-[var(--bg-surface)] flex flex-wrap gap-x-3 gap-y-0.5 break-all"
                  >
                    <span className="font-semibold text-[var(--text-primary)]">
                      #{evt.seq} {evt.action}
                    </span>
                    <span>UTC: {evt.createdAt}</span>
                    <span>eventHash: {evt.eventHash}</span>
                    <span>prevHash: {evt.prevHash}</span>
                    {evt.candidateJsonSha256 && <span>candidate: {evt.candidateJsonSha256}</span>}
                    {evt.riskClass && <span>risk: {evt.riskClass}</span>}
                    {formatAuditReasonZh(evt) !== evt.reason && <span>rawReason: {evt.reason}</span>}
                  </li>
                ))}
              </ul>
            </div>
          </details>
        </>
      )}
    </section>
  );
}
