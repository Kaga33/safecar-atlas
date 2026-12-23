import type { ExportReceipt } from './exportReceipt';
import type {
  AuditChainVerification,
  CarDraftModel,
  ReviewEventRecord,
  SubmissionDetail,
  SubmissionSummary,
  WorkbenchRole,
} from './types';

export type WorkbenchTab = 'workspace' | 'global-audit';

export interface WorkbenchViewSlice {
  activeTab: WorkbenchTab;
  queue: SubmissionSummary[];
  queueTotal: number;
  selectedSubmission: SubmissionDetail | null;
  draftCar: CarDraftModel | null;
  draftTitle: string;
  draftNote: string;
  isDirty: boolean;
  checkedDiffGroups: Record<string, boolean>;
  lastExport: ExportReceipt | null;
  globalAuditEvents: ReviewEventRecord[];
  auditVerification: AuditChainVerification | null;
}

/**
 * P1-3: Immediately clear all privileged audit/queue/detail state and reset activeTab
 * to a role-safe tab whenever the user switches accounts or logs out.
 */
export function resetStateOnSessionChange(): WorkbenchViewSlice {
  return {
    activeTab: 'workspace',
    queue: [],
    queueTotal: 0,
    selectedSubmission: null,
    draftCar: null,
    draftTitle: '',
    draftNote: '',
    isDirty: false,
    checkedDiffGroups: {},
    lastExport: null,
    globalAuditEvents: [],
    auditVerification: null,
  };
}

/**
 * R2-05: Discard stale/in-flight async responses from a previous session epoch,
 * different userId (including same-role user switch), different role, mismatched submissionId,
 * or superseded request sequence.
 */
export function shouldAcceptAsyncResponse(params: {
  requestEpoch: number;
  currentEpoch: number;
  currentRole: WorkbenchRole | null;
  requiredRole?: WorkbenchRole;
  requestUserId?: string | null;
  currentUserId?: string | null;
  expectedSubmissionId?: string | null;
  currentSubmissionId?: string | null;
  requestSeq?: number;
  latestSeq?: number;
}): boolean {
  if (params.requestEpoch !== params.currentEpoch) {
    return false;
  }
  if (params.requestUserId !== undefined && params.requestUserId !== params.currentUserId) {
    return false;
  }
  if (params.requiredRole && params.currentRole !== params.requiredRole) {
    return false;
  }
  if (
    params.expectedSubmissionId !== undefined &&
    params.expectedSubmissionId !== params.currentSubmissionId
  ) {
    return false;
  }
  if (
    params.requestSeq !== undefined &&
    params.latestSeq !== undefined &&
    params.requestSeq !== params.latestSeq
  ) {
    return false;
  }
  return true;
}

// Keep only the fields needed to identify a revision across filtered queue
// pages. Never retain previous drafts, images or review histories here.
export function submissionRevision(item: SubmissionSummary) {
  const { kind, targetCarId, authorId, baseCommit, version, status, title, summaryNote, exportBundleName } = item;
  return { kind, targetCarId, authorId, baseCommit, version, status, title, summaryNote, exportBundleName };
}

export function canReadSubmission(previous: ReturnType<typeof submissionRevision> | undefined, next: SubmissionSummary) {
  if (!previous) return true;
  if (previous.kind !== next.kind || previous.targetCarId !== next.targetCarId ||
      previous.authorId !== next.authorId || previous.baseCommit !== next.baseCommit) return false;
  if (next.version !== previous.version) return next.version > previous.version;
  if (previous.title !== next.title || previous.summaryNote !== next.summaryNote) return false;
  // Staging an export sets its name and status before the final version bump.
  if (previous.status === 'human_approved_low_risk_ready' && next.status === 'exporting_manual_pr') return true;
  return previous.status === next.status && previous.exportBundleName === next.exportBundleName;
}

/**
 * P2-5: Pure helper computing pagination metadata and clamping page bounds.
 */
export function computeQueuePagination(total: number, page: number, pageSize: number): {
  totalPages: number;
  currentPage: number;
  hasPrev: boolean;
  hasNext: boolean;
} {
  const safeSize = Math.max(1, pageSize);
  const totalPages = Math.max(1, Math.ceil(Math.max(0, total) / safeSize));
  const currentPage = Math.min(totalPages, Math.max(1, page));
  return {
    totalPages,
    currentPage,
    hasPrev: currentPage > 1,
    hasNext: currentPage < totalPages,
  };
}
