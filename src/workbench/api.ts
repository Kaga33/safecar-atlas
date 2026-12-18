import type { Lead, Power, VersionMapping } from './versionContract';
import type { CarModel } from '../types/car';
import type {
  AiActionableDisposition,
  AiCandidateImportResponse,
  AiCandidateItem,
  AiCandidateListResponse,
  AuditChainVerification,
  EvidenceAssetSummary,
  ExportResult,
  ReviewEventRecord,
  SubmissionDetail,
  SubmissionSummary,
  WorkbenchHealth,
  WorkbenchSessionState,
} from './types';
import { getWorkbenchApiBase } from './workbenchSwitch';

export class WorkbenchApiError extends Error {
  status: number;
  code: string;
  details?: Record<string, unknown>;

  constructor(status: number, code: string, message: string, details?: Record<string, unknown>) {
    super(message);
    this.name = 'WorkbenchApiError';
    this.status = status;
    this.code = code;
    this.details = details;
  }
}

export function makeIdempotencyKey(prefix: string): string {
  if (typeof crypto !== 'undefined' && typeof crypto.randomUUID === 'function') {
    return `${prefix}-${crypto.randomUUID()}`;
  }
  return `${prefix}-${Date.now()}-${Math.random().toString(16).slice(2, 10)}`;
}

async function requestJson<T>(
  path: string,
  options: {
    method?: 'GET' | 'POST' | 'PUT' | 'DELETE';
    body?: unknown;
    rawBody?: string;
    csrfToken?: string;
    idempotencyKey?: string;
    signal?: AbortSignal;
    redirect?: RequestRedirect;
  } = {},
): Promise<T> {
  const base = getWorkbenchApiBase();
  const headers: Record<string, string> = {};
  const hasPayload = options.rawBody !== undefined || options.body !== undefined;
  if (hasPayload) {
    headers['Content-Type'] = 'application/json';
  }
  if (options.csrfToken) {
    headers['X-CSRF-Token'] = options.csrfToken;
  }
  if (options.idempotencyKey) {
    headers['Idempotency-Key'] = options.idempotencyKey;
  }
  const resp = await fetch(`${base}${path}`, {
    method: options.method ?? 'GET',
    credentials: 'include',
    redirect: options.redirect,
    headers,
    signal: options.signal,
    body:
      options.rawBody !== undefined
        ? options.rawBody
        : options.body !== undefined
          ? JSON.stringify(options.body)
          : undefined,
  });
  const data = await resp.json().catch(() => ({}));
  if (!resp.ok) {
    const err = data?.error ?? {};
    throw new WorkbenchApiError(
      resp.status,
      String(err.code || 'REQUEST_FAILED'),
      String(err.message || `HTTP ${resp.status}`),
      err.details,
    );
  }
  return data as T;
}

export function fetchHealth(signal?: AbortSignal): Promise<WorkbenchHealth> {
  return requestJson<WorkbenchHealth>('/api/workbench/health', { signal });
}

export function fetchSession(signal?: AbortSignal): Promise<WorkbenchSessionState> {
  return requestJson<WorkbenchSessionState>('/api/workbench/session', { signal });
}

export function loginLocal(userId: string): Promise<WorkbenchSessionState> {
  return requestJson<WorkbenchSessionState>('/api/workbench/auth/login', {
    method: 'POST',
    body: { userId },
  });
}

export function loginWithLocalToken(
  userId: string,
  token: string,
): Promise<WorkbenchSessionState> {
  return requestJson<WorkbenchSessionState>('/api/workbench/auth/local-token-login', {
    method: 'POST',
    body: { userId, token },
  });
}

export function logoutSession(csrfToken: string): Promise<{ authenticated: false }> {
  return requestJson('/api/workbench/auth/logout', {
    method: 'POST',
    csrfToken,
  });
}

export function toggleKillSwitch(
  csrfToken: string,
  enabled: boolean,
  reason: string,
  signal?: AbortSignal,
): Promise<{ enabled: boolean; updatedAt: string }> {
  return requestJson('/api/workbench/admin/kill-switch', {
    method: 'POST',
    csrfToken,
    signal,
    body: { enabled, reason },
  });
}

export type VersionAction = 'create' | 'save' | 'submit' | 'withdraw' | 'cancel' | 'start' | 'return' | 'reject' | 'approve' | 'release';
export type Proposal = Omit<VersionMapping, 'carId' | 'market' | 'sourceIds' | 'versionId' | 'power'> & {
  kind: 'initial' | 'year' | 'generation' | 'power' | 'trim' | 'correction' | 'recheck';
  origin?: { baseCommit: string; carSha256: string; catalogSha256: string; mappingRevision: number;
    mappingSha256: string; changed: boolean };
  versionId: string | null;
  power: Power;
  sourceUrl: string;
  note: string;
};
export interface VersionRequest {
  id: string;
  revision: number;
  carId: string;
  mine: boolean;
  reviewing: boolean;
  state: 'draft' | 'submitted' | 'reviewing' | 'returned' | 'approved' | 'rejected' | 'cancelled';
  proposal: Proposal;
  reason: string;
  updatedAt: string;
}

export function versionRequests(signal: AbortSignal) {
  return requestJson<{ items: VersionRequest[]; baseCommit: string }>('/api/workbench/versions', { signal });
}

export function changeVersion(csrfToken: string, body: {
  baseCommit: string; carId: string; mappingRevision: number; expectedRevision: number; action: VersionAction;
  id?: string; proposal?: Proposal; device?: string; reason?: string;
}, idempotencyKey: string, signal: AbortSignal) {
  return requestJson<VersionRequest>('/api/workbench/versions',
    { method: 'POST', csrfToken, body, idempotencyKey, signal });
}

export interface VersionScope {
  baseCommit: string;
  versionId: string;
  mappingRevision: number;
}
export interface VersionPreview { carId: string; proposal: Proposal; excludedChanges: string[] }

function exchange<T>(action: 'preview' | 'package' | 'rebind', csrfToken: string, body: unknown, signal: AbortSignal) {
  return requestJson<T>('/api/workbench/versions/' + action, {
    method: 'POST', csrfToken, body, signal, idempotencyKey: makeIdempotencyKey(action),
  });
}

export type TeamVersion = Pick<Proposal, 'generation' | 'modelYear' | 'power' | 'trim' | 'sourceUrl'>;
export type TeamReview = {
  baseCommit: string;
  catalogSha256: string;
  target: string;
  sha256: string;
} & (
  | { kind: 'edit_car'; fields: Record<string, unknown>; warnings: number }
  | { kind: 'version'; fields: TeamVersion; mappingRevision: number }
);

export function previewTeamReview(csrfToken: string, baseCommit: string, raw: string, signal: AbortSignal) {
  return requestJson<TeamReview>('/api/workbench/team-review', {
    method: 'POST', csrfToken, body: { baseCommit, raw }, signal, redirect: 'error',
  });
}

export function previewMapping(csrf: string, baseCommit: string, raw: string, signal: AbortSignal) {
  return exchange<VersionPreview>('preview', csrf, { baseCommit, raw }, signal);
}

export function versionPackage(csrf: string, body: VersionScope & { carId: string; submissionId: string | null },
  signal: AbortSignal) {
  return exchange<{ contents: string; sha256: string }>('package', csrf, body, signal);
}

export function rebindVersion(csrf: string, body: VersionScope & { submissionId: string; expectedVersion: number;
  oldVersionId: string; oldRevision: number; confirmed: true }, signal: AbortSignal) {
  return exchange<SubmissionDetail>('rebind', csrf, body, signal);
}

export interface ReportTarget {
  origin?: 'public' | 'local' | 'correction';
  publicRevision?: number;
  versionId: string;
  generation: number | 'unknown';
  modelYear: number | 'unknown';
  trim: string | null;
  market: 'CN' | 'unknown';
  power: Power;
}

export type ReportLead = Lead & { mappingRevision: number; id: string; mine: number; receivedAt: string | null; createdAt: string };
export type PendingCount = { carId: string; count: number };
const leadPath = '/api/workbench/report-leads';

export function pendingReports(signal: AbortSignal) {
  return requestJson<{ pending: PendingCount[] }>(leadPath, { signal });
}

export function listReportLeads(id: string, signal: AbortSignal) {
  return requestJson<{ items: ReportLead[] }>(leadPath + '?carId=' + encodeURIComponent(id), { signal });
}

export function sendReportLead(csrfToken: string, body: Lead & { baseCommit: string; mappingRevision: number },
  idempotencyKey: string, signal: AbortSignal) {
  return requestJson(leadPath, { method: 'POST', csrfToken, body, idempotencyKey, signal });
}

export function receiveReportLead(csrfToken: string, id: string, signal: AbortSignal) {
  return requestJson(leadPath + '/' + encodeURIComponent(id) + '/receive',
    { method: 'POST', csrfToken, body: {}, idempotencyKey: 'receive-' + id, signal });
}

export function fetchBaseCatalog(signal?: AbortSignal): Promise<{
  baseCommit: string;
  baseCatalogJsonSha256: string;
  version: string;
  updatedAt: string;
  cars: CarModel[];
  versionSourceHosts: string[];
  publishedMappings: Record<string, Omit<VersionMapping, 'power'> & { power: Power; revision: number }>;
  versionsByCar: Record<string, ReportTarget[]>;
  versionMappings: Record<string, VersionMapping[]>;
  mappingRevisions: Record<string, number>;
}> {
  return requestJson('/api/workbench/catalog', { signal });
}

export function listSubmissions(
  params?: {
    status?: string;
    risk?: string;
    carId?: string;
    page?: number;
    pageSize?: number;
  },
  signal?: AbortSignal,
): Promise<{ items: SubmissionSummary[]; total: number; page: number; pageSize: number;
  newCars?: import('./carDirectory').DirectoryCar[] }> {
  const q = new URLSearchParams();
  if (params?.status) q.set('status', params.status);
  if (params?.risk) q.set('risk', params.risk);
  if (params?.carId) q.set('carId', params.carId);
  if (params?.page) q.set('page', String(params.page));
  if (params?.pageSize) q.set('pageSize', String(params.pageSize));
  const qs = q.toString();
  return requestJson(`/api/workbench/submissions${qs ? `?${qs}` : ''}`, { signal });
}

export function getSubmission(id: string, signal?: AbortSignal): Promise<SubmissionDetail> {
  return requestJson(`/api/workbench/submissions/${encodeURIComponent(id)}`, { signal });
}

export function createSubmission(
  csrfToken: string,
  payload: {
    kind: 'edit_car' | 'new_car';
    targetCarId: string;
    versionId?: string;
    mappingRevision?: number;
    title: string;
    summaryNote: string;
    carPayload: CarModel;
    submissionMode?: 'standard' | 'high_risk_proposal';
  },
  signal?: AbortSignal,
): Promise<SubmissionDetail> {
  return requestJson('/api/workbench/submissions', {
    method: 'POST',
    csrfToken,
    idempotencyKey: makeIdempotencyKey('create'),
    signal,
    body: payload,
  });
}

export function updateDraft(
  csrfToken: string,
  id: string,
  payload: {
    expectedVersion: number;
    title?: string;
    summaryNote?: string;
    carPayload?: CarModel;
  },
  signal?: AbortSignal,
): Promise<SubmissionDetail> {
  return requestJson(`/api/workbench/submissions/${encodeURIComponent(id)}`, {
    method: 'PUT',
    csrfToken,
    idempotencyKey: makeIdempotencyKey('update'),
    signal,
    body: payload,
  });
}

export function uploadEvidence(
  csrfToken: string,
  submissionId: string,
  payload: {
    expectedVersion: number;
    imageBase64: string;
    caption: string;
    category: string;
    sourceNote?: string;
    boundFieldPath?: string;
    filenameHint?: string;
    autoAttach?: boolean;
  },
  signal?: AbortSignal,
): Promise<EvidenceAssetSummary & { submissionVersion: number }> {
  return requestJson(`/api/workbench/submissions/${encodeURIComponent(submissionId)}/evidence`, {
    method: 'POST',
    csrfToken,
    idempotencyKey: makeIdempotencyKey('ev-upload'),
    signal,
    body: payload,
  });
}

export function deleteEvidence(
  csrfToken: string,
  submissionId: string,
  assetId: string,
  expectedVersion: number,
  signal?: AbortSignal,
): Promise<{ deleted: boolean; assetId: string; submissionVersion: number }> {
  return requestJson(
    `/api/workbench/submissions/${encodeURIComponent(submissionId)}/evidence/${encodeURIComponent(assetId)}`,
    {
      method: 'DELETE',
      csrfToken,
      idempotencyKey: makeIdempotencyKey('ev-delete'),
      signal,
      body: { expectedVersion },
    },
  );
}

export function submitDraft(
  csrfToken: string,
  submissionId: string,
  expectedVersion: number,
  signal?: AbortSignal,
): Promise<SubmissionDetail> {
  return requestJson(`/api/workbench/submissions/${encodeURIComponent(submissionId)}/submit`, {
    method: 'POST',
    csrfToken,
    idempotencyKey: makeIdempotencyKey('submit'),
    signal,
    body: { expectedVersion },
  });
}

export function reviewTransition(csrfToken: string, id: string, action: 'withdraw' | 'open-review' | 'release-review',
  expectedVersion: number, signal: AbortSignal) {
  return requestJson<SubmissionDetail>('/api/workbench/submissions/' + encodeURIComponent(id) + '/' + action, {
    method: 'POST', csrfToken, idempotencyKey: makeIdempotencyKey(action), body: { expectedVersion }, signal,
  });
}

export function reviewSubmission(
  csrfToken: string,
  submissionId: string,
  payload: {
    action: 'approve_human' | 'reject' | 'request_changes';
    reason: string;
    expectedVersion: number;
    expectedCandidateSha256: string | null;
  },
  signal?: AbortSignal,
): Promise<SubmissionDetail> {
  return requestJson(`/api/workbench/submissions/${encodeURIComponent(submissionId)}/review`, {
    method: 'POST',
    csrfToken,
    idempotencyKey: makeIdempotencyKey(`review-${payload.action}`),
    signal,
    body: payload,
  });
}

export function exportSubmission(
  csrfToken: string,
  submissionId: string,
  expectedVersion: number,
  signal?: AbortSignal,
): Promise<ExportResult> {
  return requestJson(`/api/workbench/submissions/${encodeURIComponent(submissionId)}/export`, {
    method: 'POST',
    csrfToken,
    idempotencyKey: makeIdempotencyKey('export'),
    signal,
    body: { expectedVersion },
  });
}

export function fetchAuditHistory(
  submissionId?: string,
  signal?: AbortSignal,
): Promise<{
  events: ReviewEventRecord[];
  chainVerification: AuditChainVerification;
}> {
  const url = submissionId
    ? `/api/workbench/submissions/${encodeURIComponent(submissionId)}/audit`
    : '/api/workbench/audit';
  return requestJson(url, { signal });
}

export function fetchAiCandidates(
  submissionId: string,
  signal?: AbortSignal,
): Promise<AiCandidateListResponse> {
  return requestJson<AiCandidateListResponse>(
    `/api/workbench/submissions/${encodeURIComponent(submissionId)}/ai-candidates`,
    { signal },
  );
}

export function importAiCandidates(
  csrfToken: string,
  submissionId: string,
  rawBundleJson: string,
  signal?: AbortSignal,
): Promise<AiCandidateImportResponse> {
  return requestJson<AiCandidateImportResponse>(
    `/api/workbench/submissions/${encodeURIComponent(submissionId)}/ai-candidates`,
    {
      method: 'POST',
      csrfToken,
      idempotencyKey: makeIdempotencyKey('ai-import'),
      signal,
      rawBody: rawBundleJson,
    },
  );
}

export function disposeAiCandidate(
  csrfToken: string,
  submissionId: string,
  itemPk: string,
  payload: {
    disposition: AiActionableDisposition;
    note?: string;
  },
  signal?: AbortSignal,
): Promise<{ submissionId: string; item: AiCandidateItem }> {
  return requestJson<{ submissionId: string; item: AiCandidateItem }>(
    `/api/workbench/submissions/${encodeURIComponent(submissionId)}/ai-candidates/${encodeURIComponent(itemPk)}/dispose`,
    {
      method: 'POST',
      csrfToken,
      idempotencyKey: makeIdempotencyKey(`ai-dispose-${payload.disposition}`),
      signal,
      body: payload,
    },
  );
}
