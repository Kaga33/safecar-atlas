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

function makeIdempotencyKey(prefix: string): string {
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

export function fetchBaseCatalog(signal?: AbortSignal): Promise<{
  baseCommit: string;
  baseCatalogJsonSha256: string;
  version: string;
  updatedAt: string;
  cars: CarModel[];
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
): Promise<{ items: SubmissionSummary[]; total: number; page: number; pageSize: number }> {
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
