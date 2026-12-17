import type {
  ActiveSafetySpec,
  AirbagSpec,
  CarModel,
  SafetyHardware,
} from '../types/car';

export type WorkbenchRole = 'contributor' | 'admin';

export type WorkbenchStatus =
  | 'draft'
  | 'submitted'
  | 'changes_requested'
  | 'human_rejected'
  | 'human_approved_low_risk_ready'
  | 'human_approved_blocked_v1_paused'
  | 'human_approved_blocked_awaiting_03c'
  | 'human_approved_blocked_policy_redline'
  | 'validation_failed'
  | 'stale_conflict'
  | 'exporting_manual_pr'
  | 'exported_for_manual_pr';

export type WorkbenchRiskClass =
  | 'low_risk_ready'
  | 'v1_paused'
  | 'awaiting_03c'
  | 'policy_redline'
  | 'validation_failed';

/**
 * P1-7: Draft editing model allowing nullable unverified safety fields for new cars
 * so the UI NEVER pre-fills groundless counts (like 6) or false safety booleans.
 */
export type DraftAirbagSpec = Omit<
  AirbagSpec,
  'baseCount' | 'testedCount' | 'curtainStandard' | 'knee' | 'center' | 'rearSide'
> & {
  baseCount: number | null;
  testedCount: number | null;
  curtainStandard: boolean | null;
  knee: boolean | null;
  center: boolean | null;
  rearSide: boolean | null;
};

export type DraftActiveSafetySpec = Omit<
  ActiveSafetySpec,
  'aebStandard' | 'l2Standard' | 'blindSpotWarning'
> & {
  aebStandard: boolean | null;
  l2Standard: boolean | null;
  blindSpotWarning?: boolean | null;
};

export type DraftSafetyHardware = Omit<SafetyHardware, 'airbags' | 'activeSafety'> & {
  airbags: DraftAirbagSpec;
  activeSafety: DraftActiveSafetySpec;
};

export type CarDraftModel = Omit<CarModel, 'hardware'> & {
  hardware: DraftSafetyHardware;
};

export interface WorkbenchAccount {
  userId: string;
  displayName: string;
  role: WorkbenchRole;
  authProvider: string;
  externalSubject?: string;
}

export interface WorkbenchSessionState {
  authenticated: boolean;
  user: WorkbenchAccount | null;
  csrfToken?: string;
  expiresAt?: string;
  accounts: WorkbenchAccount[];
  localTokenAuthEnabled?: boolean;
  localTokenConsumed?: boolean;
  localTokenAccounts?: WorkbenchAccount[];
}

export interface WorkbenchHealth {
  enabled: boolean;
  baseCommit: string;
  catalogVersion: string;
  catalogUpdatedAt: string;
  carCount: number;
  verifiedCount: number;
  v1Policy: string;
  syntheticDemoMode?: boolean;
  localTokenAuthEnabled?: boolean;
  localTokenConsumed?: boolean;
  localTokenAccounts?: WorkbenchAccount[];
}

export interface WorkbenchDiffChange {
  code: string;
  target: string;
  path: string;
  block: boolean;
  before?: unknown;
  after?: unknown;
}

export interface WorkbenchStructuralDiff {
  kind: string;
  target: string;
  path: string[];
  before?: unknown;
  after?: unknown;
}

export interface WorkbenchDiffPayload {
  changes: WorkbenchDiffChange[];
  structuralDiffs: WorkbenchStructuralDiff[];
  riskClass?: WorkbenchRiskClass;
  affectedCars: string[];
  blockingCodes: string[];
  safetyTouchedCars: string[];
  clearedFields: Record<string, string[]>;
}

export interface EvidenceAssetSummary {
  assetId: string;
  carId: string;
  canonicalUrl: string;
  sha256: string;
  sizeBytes: number;
  width: number;
  height: number;
  caption: string;
  category: string;
  sourceNote: string;
  boundFieldPath: string;
  previewUrl: string;
  createdAt: string;
}

export interface ReviewEventRecord {
  seq: number;
  eventId: string;
  submissionId: string | null;
  actorId: string;
  actorRole: string;
  action: string;
  fromStatus: string | null;
  toStatus: string | null;
  reason: string;
  baseCommit: string;
  candidateJsonSha256: string | null;
  diffSha256: string | null;
  riskClass: string | null;
  submissionVersion: number | null;
  metadata: Record<string, unknown>;
  createdAt: string;
  prevHash: string;
  eventHash: string;
}

export interface AuditChainVerification {
  ok: boolean;
  eventCount: number;
  latestSeq: number;
  latestEventHash: string;
  errors: string[];
}

export interface SubmissionSummary {
  id: string;
  kind: 'edit_car' | 'new_car';
  submissionMode: 'standard' | 'high_risk_proposal';
  targetCarId: string;
  title: string;
  summaryNote: string;
  authorId: string;
  participantUserIds: string[];
  status: WorkbenchStatus;
  version: number;
  baseCommit: string;
  riskClass: WorkbenchRiskClass | null;
  blockingCodes: string[];
  changeCount: number;
  humanApprovedBy: string | null;
  humanApprovedAt: string | null;
  lastReviewReason: string | null;
  exportBundleName: string | null;
  createdAt: string;
  updatedAt: string;
}

export interface SubmissionDetail extends SubmissionSummary {
  versionId?: string;
  mappingRevision?: number;
  assignedReviewerId?: string | null;
  carPayload: CarModel;
  baseCatalogJsonSha256: string;
  baseCarSha256: string | null;
  frozenBaseRawSha256?: string | null;
  frozenTargetCarSha256?: string | null;
  frozenUpdatedAt: string | null;
  frozenCandidateRawSha256: string | null;
  frozenCandidateJsonSha256: string | null;
  frozenImagesManifestSha256: string | null;
  frozenEvidenceBindingsSha256?: string | null;
  frozenDiffSha256: string | null;
  frozenStructuralDiffsSha256?: string | null;
  diff: WorkbenchDiffPayload | null;
  riskReasons: string[];
  eligible03cScopes: string[];
  validationErrors: string[];
  validationWarnings: string[];
  evidenceAssets: EvidenceAssetSummary[];
  reviewHistory: ReviewEventRecord[];
}

export interface ExportResult {
  submission: SubmissionDetail;
  exportBundleName: string;
  exportPath: string;
  manualPrSummary: Record<string, unknown>;
  ledgerSnapshot: {
    exportCount: number;
    cumulativeTouchedCarCount: number;
    maxCumulativeExportedCars: number;
  };
}

export const STATUS_LABELS: Record<WorkbenchStatus, string> = {
  draft: '草稿中',
  submitted: '待人工审核',
  changes_requested: '退回修改',
  human_rejected: '已驳回',
  human_approved_low_risk_ready: '人工通过 · 低风险可导出',
  human_approved_blocked_v1_paused: '人工通过 · 首版暂停发布（硬阻塞）',
  human_approved_blocked_awaiting_03c: '人工通过 · 待03-C正式签名（硬阻塞）',
  human_approved_blocked_policy_redline: '人工通过 · 策略永久红线（硬阻塞）',
  validation_failed: '校验未通过',
  stale_conflict: '基线漂移 · 需重提重审',
  exporting_manual_pr: '候选包导出提交中',
  exported_for_manual_pr: '已导出受控候选包',
};

export const BLOCKED_STATUS_SET = new Set<WorkbenchStatus>([
  'human_approved_blocked_v1_paused',
  'human_approved_blocked_awaiting_03c',
  'human_approved_blocked_policy_redline',
]);

export const EDITABLE_STATUS_SET = new Set<WorkbenchStatus>([
  'draft',
  'changes_requested',
  'validation_failed',
  'stale_conflict',
]);

// ── Stage 08 Read-Only AI Candidate Types ────────────────────────────────────

export type AiExtractability =
  | 'text_ok'
  | 'visual_icon_table'
  | 'scan_image_pdf'
  | 'garbled_font_map';

export type AiCandidateItemStatus = 'ready' | 'manual_required' | 'manual_visual_required';

export type AiCandidateDisposition =
  | 'pending_review'
  | 'adopted_to_form'
  | 'ignored'
  | 'manual_filled';

export type AiActionableDisposition = Exclude<AiCandidateDisposition, 'pending_review'>;

export type AiCandidateResult =
  | { kind: 'availability'; value: 'standard' | 'absent' | 'unknown' }
  | { kind: 'availability'; value: 'partial'; mode: 'high_trim' | 'option' | 'package' }
  | { kind: 'shape'; value: 'full' | 'short' | 'unknown' }
  | { kind: 'count'; value: 'known'; count: number }
  | { kind: 'count'; value: 'unknown' }
  | { kind: 'report'; value: 'confirmed' | 'unknown' };

export interface AiCandidateLocator {
  page: number;
  section: string;
  excerpt: string;
  region?: string;
}

export interface AiCandidateReportFacts {
  testMarket: 'EU' | 'CN' | 'US' | 'unknown';
  testYear: number | 'unknown';
  sampleModelYear: number | 'unknown';
  sampleTrim: string;
  protocolVersion: string;
  dimensions: string[];
}

export interface AiCandidateTarget {
  fieldKey: string;
  reportKey?: string;
}

export interface AiCandidateItem {
  itemPk: string;
  batchId: string;
  itemId: string;
  questionId: string;
  targetFieldKey: string;
  extractability: AiExtractability;
  status: AiCandidateItemStatus;
  target: AiCandidateTarget;
  appliesTo: Record<string, unknown> | null;
  effectiveResult: AiCandidateResult;
  rawResult: AiCandidateResult | null;
  locator: AiCandidateLocator | null;
  reportFacts: AiCandidateReportFacts | null;
  ruleFlags: string[];
  conflictReasons: string[];
  review: { status: 'pending' };
  fallbackMessage: string | null;
  disposition: AiCandidateDisposition;
  dispositionNote: string;
  disposedBy: string | null;
  disposedAt: string | null;
  adoptableToForm: boolean;
}

export interface AiCandidateBatch {
  batchId: string;
  submissionId: string;
  carId: string;
  importedBy: string;
  baseCommit: string;
  importedActiveBaseCommit: string;
  activeBaseCommit: string;
  baseCommitMismatch: boolean;
  modelName: string;
  promptVersion: string;
  adapterMode: 'replay' | 'manual' | 'gemini' | 'openai';
  generatedAt: string;
  bundleSha256: string;
  itemCount: number;
  createdAt: string;
  items: AiCandidateItem[];
}

export interface AiCandidateListResponse {
  submissionId: string;
  targetCarId: string;
  activeBaseCommit: string;
  baseCommitMismatch: boolean;
  batches: AiCandidateBatch[];
}

export interface AiCandidateImportResponse {
  submissionId: string;
  targetCarId: string;
  activeBaseCommit: string;
  baseCommitMismatch: boolean;
  batch: AiCandidateBatch;
}
