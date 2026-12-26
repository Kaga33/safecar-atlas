import { useEffect, useState } from 'react';
import { isBundleName, type ExportReceipt } from '../exportReceipt';
import {
  BLOCKED_STATUS_SET,
  type SubmissionDetail,
  type WorkbenchAccount,
} from '../types';
import { PLAIN_STATUS_LABELS, formatActorLabel } from '../zhLabels';

interface ReviewActionPanelProps {
  submission: SubmissionDetail;
  currentUser: WorkbenchAccount;
  allGroupsChecked: boolean;
  onInputChange?: (hasInput: boolean) => void;
  busy: boolean;
  lastExport: ExportReceipt | null;
  onCheckExport?: () => void;
  onReview: (action: 'approve_human' | 'request_changes' | 'reject', reason: string) => Promise<boolean>;
  onExport: () => Promise<void>;
}

export function ReviewActionPanel({
  submission,
  currentUser,
  allGroupsChecked,
  onInputChange,
  busy,
  lastExport,
  onCheckExport,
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
  const canReviewState = submission.status === 'submitted' &&
    (submission.assignedReviewerId === undefined || submission.assignedReviewerId === currentUser.userId);
  const hasInput = canReviewState && !!reason;
  useEffect(() => {
    onInputChange?.(hasInput);
    return () => onInputChange?.(false);
  }, [hasInput, onInputChange]);
  const isBlockedApproved = BLOCKED_STATUS_SET.has(submission.status);
  const canExport = isAdmin && submission.status === 'human_approved_low_risk_ready';
  const receipt = isAdmin && lastExport?.submissionId === submission.id && lastExport.version === submission.version &&
    lastExport.bundleName === submission.exportBundleName ? lastExport : null;
  const demo = currentUser.authProvider === 'demo_local' || receipt?.synthetic === true ||
    submission.reviewHistory.some(e => e.action === 'exported_for_manual_pr' && e.metadata?.syntheticDemoOnly === true);

  const handleAction = async (action: 'approve_human' | 'request_changes' | 'reject') => {
    if (!reason.trim()) {
      setLocalError('请填写必填审核理由或修改指引');
      return;
    }
    if (action === 'approve_human' && !allGroupsChecked) {
      setLocalError('请先在上方修改对照清单中勾选全部变更分组的「已核对原始证据」确认框');
      return;
    }
    setLocalError(null);
    if (await onReview(action, reason.trim())) {
      setReason(current => current === reason ? '' : current);
    }
  };

  return (
    <section
      data-testid="wb-review-action-panel"
      className="bg-[var(--bg-surface)] border border-[var(--border-default)] rounded-[4px] p-4 space-y-3"
    >
      <h3 className="text-sm font-bold text-[var(--text-primary)] pb-2 border-b border-[var(--border-subtle)]">
        人工审核与候选包导出
      </h3>

      {!isAdmin && (
        <p className="text-xs text-[var(--text-secondary)]">
          当前账号为资料维护员角色，仅管理员或审核员可执行批准、退回修改、驳回或导出操作。
        </p>
      )}

      {isAdmin && isParticipant && (
        <div
          data-testid="wb-self-review-guard"
          className="p-3 rounded-[2px] bg-[#FEF2F2] border-l-[3px] border-l-[#B91C1C] text-xs text-[#7F1D1D] font-medium"
        >
          双人复核防自审拦截：你是本提交的创建人或编辑参与者（
          {submission.participantUserIds.map((id) => formatActorLabel(id)).join('、')}
          ），不能自行批准、退回或驳回，请切换至另一位未参与编辑的审核员账号。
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
              disabled={busy}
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
          <div className="font-bold">高风险 / 首版暂缓发布拦截（无直接导出入口）</div>
          <p>
            本条记录已完成人工内容复核（复核人：{formatActorLabel(submission.humanApprovedBy)}），当前处于「
            {PLAIN_STATUS_LABELS[submission.status]}」状态。系统已自动拦截导出，工作台不提供直接放行或在线签名开关。
          </p>
        </div>
      )}

      {/* Controlled low-risk candidate bundle export */}
      {isAdmin && onCheckExport && (
        <div role="alert" className="space-y-2 text-sm">
          <p>{submission.status === 'exporting_manual_pr' ? '尚未确认导出完成。请重新读取进度。若仍未完成，请保留运行目录和候选包，核对审计记录。'
            : '还不能确认是否已导出。请先读取原单，核对最新状态和仓外目录，避免重复操作。'}</p>
          <button type="button" disabled={busy} onClick={onCheckExport}
            className="min-h-11 px-3 rounded-sm border border-[var(--border-default)] font-semibold">
            重新读取导出状态
          </button>
        </div>
      )}
      {canExport && !onCheckExport && (
        <div className="p-3 rounded-[2px] bg-[#F0FDF4] border border-[#86EFAC] space-y-2">
          <div className="text-xs text-[#14532D] font-semibold">
            {demo ? '当前为演练环境。只可导出演练包，禁止合入正式目录。'
              : '这份提交单已审核，符合低风险导出范围。导出只会在仓外生成候选包。'}
            {currentUser.authProvider === 'local_token' && <p>本机只核对了不同账号。请另行确认编辑与审核由两人完成。</p>}
          </div>
          <button
            type="button"
            disabled={busy}
            data-testid="wb-export-btn"
            onClick={() => void onExport()}
            className="min-h-[40px] px-4 rounded-[2px] bg-[#111418] hover:bg-[#272D35] text-white text-xs font-semibold cursor-pointer disabled:opacity-50"
          >
            {demo ? '导出演练包' : '导出纯数据候选包'}
          </button>
        </div>
      )}

      {submission.status === 'exported_for_manual_pr' && (
        <div className="p-3 rounded-[2px] bg-[#EFF6FF] border border-[#BFDBFE] text-sm text-[#1E3A8A] space-y-3">
          <div className="font-bold">{demo ? '仅供演练，禁止合入正式目录' : '已导出候选包，发布进度需另行核对'}</div>
          {isBundleName(submission.exportBundleName) && <p className="break-all">{submission.exportBundleName}</p>}
          {isAdmin && !demo && (
            <>
              <p>请对照仓外包中的 <span className="break-all">MANUAL_PR_SUMMARY.json</span>，再核实审核身份与资料来源。</p>
              <dl className="space-y-2">
                <div><dt className="font-semibold">车型编号</dt><dd className="break-all">{submission.targetCarId}</dd></div>
                <div><dt className="font-semibold">审核基线</dt><dd className="break-all">{submission.baseCommit}</dd></div>
                <div><dt className="font-semibold">审核时的 cars.json SHA-256</dt>
                  <dd className="break-all">{submission.frozenCandidateRawSha256 || '待核对'}</dd></div>
              </dl>
              <p>仅将核实过的资料单独提交审核。请勿复制整个目录或提交摘要文件。</p>
            </>
          )}
          {receipt && <p>本批累计涉及 {receipt.touched} / {receipt.limit} 台车。</p>}
        </div>
      )}
    </section>
  );
}
