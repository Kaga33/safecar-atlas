import type { ExportResult, SubmissionDetail, WorkbenchAccount } from './types';

export interface ExportReceipt {
  submissionId: string;
  version: number;
  bundleName: string;
  touched: number;
  limit: number;
  synthetic: boolean;
}

const record = (x: unknown): x is Record<string, unknown> => !!x && typeof x === 'object' && !Array.isArray(x);
const digest = (x: unknown): x is string => typeof x === 'string' && /^[0-9a-f]{64}$/.test(x);
const singleTarget = (x: unknown, id: string) => Array.isArray(x) && x.length === 1 && x[0] === id;

export function isBundleName(x: unknown): x is string {
  return typeof x === 'string' && /^candidate-pkg-\d{8}T\d{6}Z-[0-9a-f]{12}$/.test(x);
}

// Compare the reply against the reviewed snapshot. This never authorizes a release.
// Keep the working copy and the private export directory out of the receipt.
export function confirmExport(before: SubmissionDetail, result: ExportResult, user: WorkbenchAccount):
    { submission: SubmissionDetail; receipt: ExportReceipt } | null {
  const next = result?.submission;
  const name = result?.exportBundleName;
  if (user.role !== 'admin' || before.status !== 'human_approved_low_risk_ready' ||
      !isBundleName(name) || next?.status !== 'exported_for_manual_pr' || next.exportBundleName !== name ||
      next.id !== before.id || next.targetCarId !== before.targetCarId || next.kind !== before.kind ||
      next.version !== before.version + 1 || next.baseCommit !== before.baseCommit ||
      next.humanApprovedAt !== before.humanApprovedAt || next.humanApprovedBy !== before.humanApprovedBy ||
      !before.humanApprovedAt || !before.humanApprovedBy || !digest(before.frozenCandidateRawSha256) ||
      !digest(before.frozenCandidateJsonSha256) || next.frozenCandidateJsonSha256 !== before.frozenCandidateJsonSha256 ||
      next.frozenCandidateRawSha256 !== before.frozenCandidateRawSha256 || next.frozenDiffSha256 !== before.frozenDiffSha256 ||
      !Array.isArray(next.reviewHistory) || typeof next.updatedAt !== 'string') return null;

  const summary = result.manualPrSummary;
  if (!record(summary) || summary.schemaVersion !== 2 || summary.baseCommit !== before.baseCommit ||
      summary.candidateRawCatalogSha256 !== before.frozenCandidateRawSha256 ||
      summary.candidateCanonicalCatalogSha256 !== before.frozenCandidateJsonSha256 ||
      summary.updatedAt !== before.frozenUpdatedAt || !singleTarget(summary.targetCarIds, before.targetCarId)) return null;
  const { gateChecks, diffSummary, humanReview, syntheticDemoOnly: synthetic } = summary;
  if (!record(gateChecks) || gateChecks.catalogGuard !== 'PASS' || gateChecks.validateCars !== 'PASS' ||
      !record(diffSummary) || diffSummary.blockingCount !== 0 || diffSummary.totalChanges !== before.changeCount ||
      !singleTarget(diffSummary.affectedCars, before.targetCarId) || !record(humanReview) ||
      humanReview.riskClass !== 'low_risk_ready' || humanReview.reviewedAt !== before.humanApprovedAt ||
      typeof synthetic !== 'boolean') return null;
  const mode = humanReview.identityVerificationMode;
  if (synthetic) {
    if (summary.exportMode !== 'synthetic-demo-only-do-not-merge' ||
        mode !== 'synthetic_demo_only' || humanReview.realIdentityTwoPersonVerified !== false) return null;
  } else {
    if (summary.exportMode !== 'manual-pr-candidate-only' || user.authProvider === 'demo_local' ||
        (mode !== 'local_token_account_separation' && mode !== 'external_authenticated_two_person') ||
        (user.authProvider === 'local_token' && mode !== 'local_token_account_separation') ||
        humanReview.realIdentityTwoPersonVerified !== (mode === 'external_authenticated_two_person')) return null;
  }

  const event = next.reviewHistory.at(-1);
  const ledger = result.ledgerSnapshot;
  if (event?.action !== 'exported_for_manual_pr' || event.toStatus !== next.status ||
      event.fromStatus !== 'exporting_manual_pr' || event.actorRole !== 'admin' ||
      event.reason !== 'Exported sanitized candidate bundle ' + name || !Number.isSafeInteger(event.seq) ||
      typeof event.createdAt !== 'string' || typeof event.eventId !== 'string' || event.riskClass !== 'low_risk_ready' ||
      event.actorId !== user.userId || event.submissionId !== before.id || event.submissionVersion !== next.version ||
      event.baseCommit !== before.baseCommit || event.candidateJsonSha256 !== before.frozenCandidateJsonSha256 ||
      event.metadata?.bundleName !== name || event.metadata.syntheticDemoOnly !== synthetic ||
      !Number.isSafeInteger(ledger?.cumulativeTouchedCarCount) || !Number.isSafeInteger(ledger?.maxCumulativeExportedCars) ||
      ledger.cumulativeTouchedCarCount < 1 || ledger.cumulativeTouchedCarCount > ledger.maxCumulativeExportedCars ||
      event.metadata.cumulativeTouchedCars !== ledger.cumulativeTouchedCarCount) return null;
  return {
    submission: {
      ...before, version: next.version, status: next.status, updatedAt: next.updatedAt, exportBundleName: name,
      reviewHistory: [...before.reviewHistory, event],
    },
    receipt: {
      submissionId: before.id, version: next.version, bundleName: name, synthetic,
      touched: ledger.cumulativeTouchedCarCount, limit: ledger.maxCumulativeExportedCars,
    },
  };
}
