import type {
  ActiveSafetySpec,
  AirbagSpec,
  CarModel,
  SafetyHardware,
} from '../types/car';

export type WorkbenchRole = 'contributor' | 'admin';

// Keep stored status codes stable for old drafts, even after the approval process changes.
export const WORKBENCH_STATUSES = [
  'submitted',
  'draft',
  'changes_requested',
  'human_approved_low_risk_ready',
  'human_approved_blocked_v1_paused',
  'human_approved_blocked_awaiting_03c',
  'human_approved_blocked_policy_redline',
  'stale_conflict',
  'validation_failed',
  'human_rejected',
  'exporting_manual_pr',
  'exported_for_manual_pr',
] as const;
export type WorkbenchStatus = (typeof WORKBENCH_STATUSES)[number];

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
