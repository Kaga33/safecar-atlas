import type { AuditChainVerification, ReviewEventRecord } from '../types';

interface AuditHistoryTimelineProps {
  events: ReviewEventRecord[];
  verification: AuditChainVerification | null;
  title?: string;
}

export function AuditHistoryTimeline({
  events,
  verification,
  title = '只读审核历史时间线（Append-Only SHA-256 哈希链）',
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
            className={`px-2 py-0.5 rounded-[2px] font-mono-num text-[12px] font-semibold ${
              verification.ok ? 'bg-[#DCFCE7] text-[#14532D]' : 'bg-[#FEE2E2] text-[#7F1D1D]'
            }`}
          >
            {verification.ok
              ? `哈希链与外部锚点校验通过（#${verification.latestSeq} · ${verification.latestEventHash.slice(0, 10)}…）`
              : `哈希链异常：${verification.errors.join('; ')}`}
          </span>
        )}
      </div>

      {events.length === 0 ? (
        <p className="text-xs text-[var(--text-muted)] py-3">暂无审核历史记录</p>
      ) : (
        <ol className="space-y-2">
          {events.map((evt) => (
            <li
              key={evt.eventId}
              className="p-2.5 rounded-[2px] border border-[var(--border-subtle)] bg-[var(--bg-canvas)] text-xs space-y-1"
            >
              <div className="flex flex-wrap items-center justify-between gap-2">
                <span className="font-mono-num font-bold text-[var(--text-primary)]">
                  #{evt.seq} · {evt.action}
                  {evt.fromStatus || evt.toStatus
                    ? ` (${evt.fromStatus ?? '∅'} → ${evt.toStatus ?? '∅'})`
                    : ''}
                </span>
                <span className="font-mono-num text-[12px] text-[var(--text-muted)]">
                  {evt.createdAt} · {evt.actorId} ({evt.actorRole})
                </span>
              </div>
              <div className="text-[var(--text-secondary)]">说明：{evt.reason}</div>
              <div className="font-mono-num text-[12px] text-[var(--text-muted)] flex flex-wrap gap-x-3 gap-y-0.5">
                <span>eventHash: {evt.eventHash.slice(0, 14)}…</span>
                <span>prevHash: {evt.prevHash.slice(0, 14)}…</span>
                {evt.candidateJsonSha256 && <span>candidate: {evt.candidateJsonSha256.slice(0, 12)}…</span>}
                {evt.riskClass && <span>risk: {evt.riskClass}</span>}
              </div>
            </li>
          ))}
        </ol>
      )}
    </section>
  );
}
