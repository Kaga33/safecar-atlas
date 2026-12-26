import { computeQueuePagination } from '../stateHelpers';
import { carTitle, type DirectoryCar } from '../carDirectory';
import { CarPicker } from './CarPicker';
import {
  BLOCKED_STATUS_SET,
  type SubmissionSummary,
  type WorkbenchRole,
  type WorkbenchStatus,
} from '../types';
import { PLAIN_STATUS_LABELS, RISK_CLASS_SHORT_LABELS, formatActorLabel } from '../zhLabels';

interface ReviewQueueProps {
  cars?: readonly DirectoryCar[];
  items: SubmissionSummary[];
  total: number;
  page: number;
  pageSize: number;
  role: WorkbenchRole;
  selectedId: string | null;
  statusFilter: string;
  riskFilter: string;
  carIdFilter: string;
  onStatusFilterChange: (next: string) => void;
  onRiskFilterChange: (next: string) => void;
  onCarIdFilterChange: (next: string) => void;
  onPageChange: (nextPage: number) => void;
  onSelect: (id: string) => void;
  onRefresh: () => void;
}

const FILTER_OPTIONS: { value: string; label: string }[] = [
  { value: '', label: '全部状态' },
  { value: 'submitted', label: '待人工审核' },
  { value: 'draft', label: '草稿中' },
  { value: 'changes_requested', label: '退回修改' },
  { value: 'human_approved_low_risk_ready', label: '低风险可导出' },
  { value: 'human_approved_blocked_v1_paused', label: '首版暂缓发布' },
  { value: 'human_approved_blocked_awaiting_03c', label: '待正式复核签名' },
  { value: 'human_approved_blocked_policy_redline', label: '触发保护红线' },
  { value: 'stale_conflict', label: '底表已更新（需重审）' },
  { value: 'validation_failed', label: '校验未通过' },
  { value: 'human_rejected', label: '已驳回' },
  { value: 'exporting_manual_pr', label: PLAIN_STATUS_LABELS.exporting_manual_pr },
  { value: 'exported_for_manual_pr', label: '已导出候选包' },
];

const RISK_OPTIONS: { value: string; label: string }[] = [
  { value: '', label: '全部风险分级' },
  { value: 'low_risk_ready', label: RISK_CLASS_SHORT_LABELS.low_risk_ready },
  { value: 'v1_paused', label: RISK_CLASS_SHORT_LABELS.v1_paused },
  { value: 'awaiting_03c', label: RISK_CLASS_SHORT_LABELS.awaiting_03c },
  { value: 'policy_redline', label: RISK_CLASS_SHORT_LABELS.policy_redline },
  { value: 'validation_failed', label: RISK_CLASS_SHORT_LABELS.validation_failed },
];

function statusTone(status: WorkbenchStatus): string {
  if (status === 'human_approved_low_risk_ready' || status === 'exported_for_manual_pr') {
    return 'bg-[#DCFCE7] text-[#14532D]';
  }
  if (BLOCKED_STATUS_SET.has(status) || status === 'validation_failed' || status === 'human_rejected') {
    return 'bg-[#FEE2E2] text-[#7F1D1D]';
  }
  if (status === 'submitted' || status === 'changes_requested' || status === 'stale_conflict' || status === 'exporting_manual_pr') {
    return 'bg-[#FEF3C7] text-[#78350F]';
  }
  return 'bg-[#E2E8F0] text-[#334155]';
}

export function ReviewQueue({
  cars = [],
  items,
  total,
  page,
  pageSize,
  role,
  selectedId,
  statusFilter,
  riskFilter,
  carIdFilter,
  onStatusFilterChange,
  onRiskFilterChange,
  onCarIdFilterChange,
  onPageChange,
  onSelect,
  onRefresh,
}: ReviewQueueProps) {
  const { totalPages, currentPage, hasPrev, hasNext } = computeQueuePagination(total, page, pageSize);
  const names = new Map(cars.map(car => [car.id, carTitle(car)]));

  return (
    <aside
      data-testid="wb-review-queue"
      className="bg-[var(--bg-surface)] border border-[var(--border-default)] rounded-[4px] p-3 space-y-3"
    >
      <div className="flex items-center justify-between gap-2 pb-2 border-b border-[var(--border-subtle)]">
        <h2 className="text-sm font-bold text-[var(--text-primary)]">
          {role === 'admin' ? '待审核与全量提交队列' : '我的草稿与提交记录'}
        </h2>
        <button
          type="button"
          onClick={onRefresh}
          className="min-h-[32px] px-2.5 rounded-[2px] border border-[var(--border-default)] bg-[var(--bg-canvas)] text-xs font-medium cursor-pointer"
        >
          刷新
        </button>
      </div>

      {/* P2-5: Combined status + risk + carId filters */}
      <div className="space-y-2">
        <select
          aria-label="按状态筛选提交"
          data-testid="wb-queue-status-filter"
          value={statusFilter}
          onChange={(e) => onStatusFilterChange(e.target.value)}
          className="w-full min-h-[36px] px-2.5 rounded-[2px] border border-[var(--border-default)] bg-[var(--bg-surface)] text-xs text-[var(--text-primary)]"
        >
          {FILTER_OPTIONS.map((opt) => (
            <option key={opt.value} value={opt.value}>
              {opt.label}
            </option>
          ))}
        </select>

        <select
          aria-label="按风险分级筛选提交"
          data-testid="wb-queue-risk-filter"
          value={riskFilter}
          onChange={(e) => onRiskFilterChange(e.target.value)}
          className="w-full min-h-[36px] px-2.5 rounded-[2px] border border-[var(--border-default)] bg-[var(--bg-surface)] text-xs text-[var(--text-primary)]"
        >
          {RISK_OPTIONS.map((opt) => (
            <option key={opt.value} value={opt.value}>
              {opt.label}
            </option>
          ))}
        </select>

        <div data-testid="wb-queue-carid-filter" className="grid grid-cols-[1fr_auto] gap-1">
          <CarPicker history cars={cars} label={carIdFilter ? names.get(carIdFilter) ?? '切换车型' : '按车型筛选'}
            onPick={onCarIdFilterChange} />
          {carIdFilter && <button type="button" className="min-h-11 cursor-pointer px-2 text-sm text-[var(--accent)]"
            onClick={() => onCarIdFilterChange('')}>清除筛选</button>}
        </div>
      </div>

      {items.length === 0 ? (
        <p className="text-xs text-[var(--text-muted)] py-6 text-center">当前筛选条件下暂无提交记录</p>
      ) : (
        <ul className="space-y-2">
          {items.map((item) => {
            const active = item.id === selectedId;
            return (
              <li key={item.id}>
                <button
                  type="button"
                  data-testid={`wb-queue-item-${item.id}`}
                  onClick={() => onSelect(item.id)}
                  className={`w-full text-left p-2.5 rounded-[2px] border transition-colors cursor-pointer ${
                    active
                      ? 'border-[var(--accent)] bg-[#EFF6FF]'
                      : 'border-[var(--border-default)] bg-[var(--bg-surface)] hover:border-[var(--border-strong)]'
                  }`}
                >
                  <div className="flex items-center justify-between gap-2">
                    <span className="text-xs font-bold text-[var(--text-primary)] truncate">
                      {item.title}
                    </span>
                    <span className="font-mono-num text-[12px] text-[var(--text-muted)] shrink-0">
                      v{item.version}
                    </span>
                  </div>
                  <div className="text-[12px] text-[var(--text-secondary)] mt-1 truncate">
                    {names.get(item.targetCarId) ?? '车型待核对'} · 提交人 {formatActorLabel(item.authorId)}
                  </div>
                  <div className="flex flex-wrap items-center gap-1.5 mt-1.5">
                    <span className={`px-1.5 py-0.5 rounded-[2px] text-[12px] font-semibold ${statusTone(item.status)}`}>
                      {PLAIN_STATUS_LABELS[item.status]}
                    </span>
                    {item.blockingCodes.length > 0 && (
                      <span className="px-1.5 py-0.5 rounded-[2px] text-[12px] font-semibold bg-[#B91C1C] text-white">
                        需拦截 ×{item.blockingCodes.length}
                      </span>
                    )}
                  </div>
                </button>
              </li>
            );
          })}
        </ul>
      )}

      {/* P2-5: Pagination controls */}
      <div
        data-testid="wb-queue-pagination"
        className="pt-2 border-t border-[var(--border-subtle)] flex items-center justify-between gap-2 text-xs"
      >
        <span className="font-mono-num text-[var(--text-secondary)]">
          第 {currentPage} / {totalPages} 页 · 共 {total} 条
        </span>
        <div className="flex items-center gap-1.5">
          <button
            type="button"
            data-testid="wb-queue-prev"
            disabled={!hasPrev}
            onClick={() => onPageChange(currentPage - 1)}
            className="min-h-[32px] px-2.5 rounded-[2px] border border-[var(--border-default)] bg-[var(--bg-canvas)] text-xs font-medium cursor-pointer disabled:opacity-40"
          >
            上一页
          </button>
          <button
            type="button"
            data-testid="wb-queue-next"
            disabled={!hasNext}
            onClick={() => onPageChange(currentPage + 1)}
            className="min-h-[32px] px-2.5 rounded-[2px] border border-[var(--border-default)] bg-[var(--bg-canvas)] text-xs font-medium cursor-pointer disabled:opacity-40"
          >
            下一页
          </button>
        </div>
      </div>
    </aside>
  );
}
