import { useEffect, useState } from 'react';
import {
  BLOCKED_STATUS_SET,
  type ExportResult,
  type SubmissionDetail,
  type WorkbenchAccount,
} from '../types';

interface ReviewActionPanelProps {
  submission: SubmissionDetail;
  currentUser: WorkbenchAccount;
  allGroupsChecked: boolean;
  busy: boolean;
  lastExport: ExportResult | null;
  onReview: (action: 'approve_human' | 'request_changes' | 'reject', reason: string) => Promise<void>;
  onExport: () => Promise<void>;
}

export function ReviewActionPanel({
  submission,
  currentUser,
  allGroupsChecked,
  busy,
  lastExport,
  onReview,
  onExport,
}: ReviewActionPanelProps) {
  const [reason, setReason] = useState('');
  const [localError, setLocalError] = useState<string | null>(null);

  // R2-06: Belt-and-suspenders reset on submission switch (alongside React key remounting).
  useEffect(() => {
    setReason('');
    setLocalError(null);
  }, [submission.id]);

  const isAdmin = currentUser.role === 'admin';
  const isParticipant =
    submission.authorId === currentUser.userId ||
    submission.participantUserIds.includes(currentUser.userId);
  const canReviewState = submission.status === 'submitted';
  const isBlockedApproved = BLOCKED_STATUS_SET.has(submission.status);
  const canExport = isAdmin && submission.status === 'human_approved_low_risk_ready';

  const handleAction = async (action: 'approve_human' | 'request_changes' | 'reject') => {
    if (!reason.trim()) {
      setLocalError('请填写必填审核理由或修改指引');
      return;
    }
    if (action === 'approve_human' && !allGroupsChecked) {
      setLocalError('请先在上方 Diff 表格中勾选全部差异分组的“已核对原始证据”确认框');
      return;
    }
    setLocalError(null);
    await onReview(action, reason.trim());
    setReason('');
  };

  return (
    <section
      data-testid="wb-review-action-panel"
      className="bg-[var(--bg-surface)] border border-[var(--border-default)] rounded-[4px] p-4 space-y-3"
    >
      <h3 className="text-sm font-bold text-[var(--text-primary)] pb-2 border-b border-[var(--border-subtle)]">
        人工审核决策与受控候选包导出台
      </h3>

      {!isAdmin && (
        <p className="text-xs text-[var(--text-secondary)]">
          当前账号为贡献者角色（contributor），仅审核员（admin）可执行批准、退回修改、驳回或导出操作。
        </p>
      )}

      {isAdmin && isParticipant && (
        <div
          data-testid="wb-self-review-guard"
          className="p-3 rounded-[2px] bg-[#FEF2F2] border-l-[3px] border-l-[#B91C1C] text-xs text-[#7F1D1D] font-medium"
        >
          严格双人审核防自审拦截：你是本提交的作者或编辑参与者（{submission.participantUserIds.join(', ')}
          ），禁止对本提交执行批准、退回或驳回，请切换至另一位未参与编辑的审核员账号。
        </div>
      )}

      {isAdmin && !isParticipant && canReviewState && (
        <div className="space-y-3">
          <label className="block text-xs">
            <span className="font-semibold text-[var(--text-primary)]">
              审核理由 / 退回修改批注（所有审核动作必填）*
            </span>
            <textarea
              rows={3}
              data-testid="wb-review-reason-input"
              value={reason}
              onChange={(e) => setReason(e.target.value)}
              placeholder="请写明核对依据、批准结论或要求补充的具体证据..."
              className="mt-1 w-full p-2.5 rounded-[2px] border border-[var(--border-default)] bg-[var(--bg-surface)] text-sm text-[var(--text-primary)]"
            />
          </label>

          {localError && (
            <p data-testid="wb-review-local-error" className="text-xs text-[#B91C1C] font-medium">
              {localError}
            </p>
          )}

          <div className="flex flex-wrap items-center gap-2">
            <button
              type="button"
              disabled={busy}
              data-testid="wb-approve-btn"
              onClick={() => void handleAction('approve_human')}
              className="min-h-[40px] px-4 rounded-[2px] bg-[#15803D] hover:bg-[#166534] text-white text-xs font-semibold cursor-pointer disabled:opacity-50"
            >
              人工复核通过
            </button>
            <button
              type="button"
              disabled={busy}
              data-testid="wb-request-changes-btn"
              onClick={() => void handleAction('request_changes')}
              className="min-h-[40px] px-4 rounded-[2px] bg-[#D97706] hover:bg-[#B45309] text-white text-xs font-semibold cursor-pointer disabled:opacity-50"
            >
              退回修改
            </button>
            <button
              type="button"
              disabled={busy}
              data-testid="wb-reject-btn"
              onClick={() => void handleAction('reject')}
              className="min-h-[40px] px-4 rounded-[2px] bg-[#B91C1C] hover:bg-[#991B1B] text-white text-xs font-semibold cursor-pointer disabled:opacity-50"
            >
              驳回提交（终态）
            </button>
          </div>
        </div>
      )}

      {/* High-risk hard block banner — NO unlock button! */}
      {isBlockedApproved && (
        <div
          data-testid="wb-high-risk-hard-block"
          className="p-3 rounded-[2px] bg-[#FEF2F2] border border-[#FCA5A5] text-xs text-[#7F1D1D] space-y-1"
        >
          <div className="font-bold">高风险 / 首版暂停发布硬阻塞（无解锁入口）</div>
          <p>
            本条记录已完成人工内容复核（复核人：{submission.humanApprovedBy}），但处于阻塞状态「
            {submission.status}」。服务端导出接口对全部阻塞状态强制返回 409 HIGH_RISK_RELEASE_BLOCKED，
            工作台绝不提供在线私钥签名或放行开关。
          </p>
        </div>
      )}

      {/* Controlled low-risk candidate bundle export */}
      {canExport && (
        <div className="p-3 rounded-[2px] bg-[#F0FDF4] border border-[#86EFAC] space-y-2">
          <div className="text-xs text-[#14532D] font-semibold">
            双人人工复核通过且满足首版低风险白名单条件：可导出受控纯数据候选包，由授权维护者复核后手工创建纯数据 PR（Web 端零仓库写凭据）。
          </div>
          <button
            type="button"
            disabled={busy}
            data-testid="wb-export-btn"
            onClick={() => void onExport()}
            className="min-h-[40px] px-4 rounded-[2px] bg-[#111418] hover:bg-[#272D35] text-white text-xs font-semibold cursor-pointer disabled:opacity-50"
          >
            导出受控纯数据候选包
          </button>
        </div>
      )}

      {submission.status === 'exported_for_manual_pr' && (
        <div className="p-3 rounded-[2px] bg-[#EFF6FF] border border-[#BFDBFE] text-xs text-[#1E3A8A] space-y-1">
          <div className="font-bold">已导出受控候选包：{submission.exportBundleName}</div>
          <p>
            候选包仅包含经冻结验证的 cars.json、新增规范 .webp 证据图及脱敏人工复核摘要，不含任何内部事件 ID 或私有索引。
          </p>
          {lastExport && (
            <p className="font-mono-num text-[12px]">
              跨单累计防拆单账本：已触及 {lastExport.ledgerSnapshot.cumulativeTouchedCarCount} /{' '}
              {lastExport.ledgerSnapshot.maxCumulativeExportedCars} 台车
            </p>
          )}
        </div>
      )}
    </section>
  );
}
