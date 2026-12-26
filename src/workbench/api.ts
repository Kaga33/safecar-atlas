import { readReportLead, type Lead, type Power, type VersionMapping } from './versionContract';
import { versionSourceIssue } from './versionPreview';
import { powerNames } from '../utils/versionRelease';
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
import { STATUS_LABELS, type WorkbenchStatus } from './types';
import { isBundleName } from './exportReceipt';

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

// Only unresolved writes in the current page can be retried. Never keep the
// request body, CSRF token, uploaded images or AI package in browser storage.
let pendingWrites = new Map<string, string>();

export function clearPendingWrites() {
  // Late replies from a previous login must not affect the current map.
  pendingWrites = new Map();
}

async function writeReceipt(prefix: string, url: string, method: string, csrf: string, body: string, initialKey?: string) {
  const active = pendingWrites;
  const bytes = new TextEncoder().encode(JSON.stringify([csrf, method, url, prefix]) + '\n' + body);
  const hash = new Uint8Array(await crypto.subtle.digest('SHA-256', bytes));
  if (active !== pendingWrites) throw new DOMException('Session ended', 'AbortError');
  const fingerprint = Array.from(hash, b => b.toString(16).padStart(2, '0')).join('');
  const pending = active.get(fingerprint);
  const key = pending ?? initialKey ?? makeIdempotencyKey(prefix);
  active.set(fingerprint, key);
  return {
    key,
    pending: pending !== undefined,
    finish() {
      if (active.get(fingerprint) === key) active.delete(fingerprint);
    },
  };
}

type WriteCheck<T> = { prefix: string; matches: (response: T) => boolean; automatic?: boolean };
const nonempty = (value: unknown) => typeof value === 'string' && value.length > 0;
const strings = (value: unknown) => Array.isArray(value) && value.every(item => typeof item === 'string');
const positiveInt = (value: number) => Number.isSafeInteger(value) && value > 0;
const timestamp = (value: string) => nonempty(value) && Number.isFinite(Date.parse(value));

// A replay may reorder object keys. Preserve array order, explicit nulls and
// primitive types. Undefined object properties were omitted on the wire.
function sameJson(received: unknown, sent: unknown): boolean {
  if (received === sent) return typeof received !== 'number' || Number.isFinite(received);
  if (Array.isArray(received) || Array.isArray(sent)) {
    return Array.isArray(received) && Array.isArray(sent) && received.length === sent.length &&
      received.every((value, i) => sameJson(value, sent[i]));
  }
  if (!received || !sent || typeof received !== 'object' || typeof sent !== 'object') return false;
  const actual = received as Record<string, unknown>, expected = sent as Record<string, unknown>;
  const keys = Object.keys(expected).filter(key => expected[key] !== undefined);
  return keys.length === Object.keys(actual).length &&
    keys.every(key => Object.hasOwn(actual, key) && sameJson(actual[key], expected[key]));
}

function validSummary(item: SubmissionSummary) {
  return nonempty(item?.id) && nonempty(item.targetCarId) && positiveInt(item.version) &&
    (item.kind === 'edit_car' || item.kind === 'new_car') && typeof item.status === 'string' &&
    Object.hasOwn(STATUS_LABELS, item.status) && strings(item.participantUserIds) && strings(item.blockingCodes) &&
    typeof item.title === 'string' && typeof item.summaryNote === 'string' && nonempty(item.authorId);
}

function validCar(car: CarModel) {
  return nonempty(car?.id) && [car.brand, car.model, car.code, car.groupAdvice?.oneLiner,
    car.groupAdvice?.recommendedTrim].every(v => typeof v === 'string') && strings(car.keywords) &&
    Array.isArray(car.referenceLinks) && car.referenceLinks.every(link => nonempty(link?.url)) &&
    !!car.price && !!car.hardware?.airbags && !!car.hardware.seatbelts?.front &&
    !!car.hardware.seatbelts.rear && !!car.hardware.activeSafety && !!car.hardware.bodyStructure &&
    !!car.groupAdvice && Array.isArray(car.crashTests) && Array.isArray(car.safetyTags);
}

function validDetail(item: SubmissionDetail) {
  return validSummary(item) && Array.isArray(item.reviewHistory) && Array.isArray(item.evidenceAssets) &&
    [item.validationErrors, item.validationWarnings, item.riskReasons, item.eligible03cScopes].every(Array.isArray) &&
    validCar(item.carPayload) && item.carPayload.id === item.targetCarId;
}

function matchesDraft(item: SubmissionDetail, draft: { title?: string; summaryNote?: string; carPayload?: CarModel }) {
  // The service trims only title and summaryNote. Never replace the form with
  // an unrelated saved copy for the same car and revision.
  return (draft.title === undefined || item.title === draft.title.trim()) &&
    (draft.summaryNote === undefined || item.summaryNote === draft.summaryNote.trim()) &&
    (!draft.carPayload || sameJson(item.carPayload, draft.carPayload));
}

function submissionCheck(prefix: string, id: string | null, previous: number, states: WorkbenchStatus[],
  extra?: (item: SubmissionDetail) => boolean): WriteCheck<SubmissionDetail> {
  return { prefix, matches: item => validDetail(item) && (id === null || item.id === id) &&
    item.version === previous + 1 && states.includes(item.status) && (!extra || extra(item)) };
}

export function validQueue(queue: { items: SubmissionSummary[]; total: number; newCars?: import('./carDirectory').DirectoryCar[] },
  confirmed?: SubmissionSummary) {
  return Array.isArray(queue?.items) && Number.isSafeInteger(queue.total) && queue.total >= queue.items.length &&
    (queue.newCars === undefined || (Array.isArray(queue.newCars) && queue.newCars.every(car =>
      nonempty(car?.id) && [car.brand, car.model, car.code].every(v => typeof v === 'string') && strings(car.keywords)))) &&
    new Set(queue.items.map(item => item?.id)).size === queue.items.length &&
    queue.items.every(item => validSummary(item) && (item.id !== confirmed?.id ||
      (item.status === confirmed.status && item.version === confirmed.version && item.targetCarId === confirmed.targetCarId)));
}

async function requestJson<T>(
  path: string,
  options: {
    method?: 'GET' | 'POST' | 'PUT' | 'DELETE';
    body?: unknown;
    rawBody?: string;
    csrfToken?: string;
    idempotencyKey?: string;
    retry?: WriteCheck<T>;
    validate?: (response: T) => boolean;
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
  const method = options.method ?? 'GET';
  const body = options.rawBody ?? JSON.stringify(options.body);
  const receipt = options.retry
    ? await writeReceipt(options.retry.prefix, base + path, method, options.csrfToken ?? '', body, options.idempotencyKey) : null;
  if (receipt) headers['Idempotency-Key'] = receipt.key;
  const uncertain = () => new WorkbenchApiError(0, 'WRITE_UNCONFIRMED', 'Incomplete write receipt');
  // Closing and reopening the editor must not turn a pending manual retry
  // into an automatic write. Keep its original key available for the user.
  if (receipt?.pending && options.retry?.automatic) throw uncertain();
  let resp: Response;
  try {
    resp = await fetch(base + path, {
      method, credentials: 'include', redirect: options.redirect, headers, signal: options.signal, body,
    });
  } catch (error) {
    if (!receipt || options.signal?.aborted) throw error;
    throw uncertain();
  }
  const data = await resp.json().catch(() => null);
  if (!resp.ok) {
    const err = data?.error ?? {};
    if (receipt) {
      if (!err.code || err.code === 'INTERNAL_ERROR' || resp.status === 408) throw uncertain();
      // These errors can precede a cached reply to an earlier, committed request.
      if (!receipt.pending && resp.status < 500 && err.code !== 'AUDIT_ANCHOR_FROZEN') receipt.finish();
    }
    throw new WorkbenchApiError(
      resp.status,
      String(err.code || 'REQUEST_FAILED'),
      String(err.message || `HTTP ${resp.status}`),
      err.details,
    );
  }
  if (!data || typeof data !== 'object' || Array.isArray(data) ||
      (options.retry && !options.retry.matches(data)) || (options.validate && !options.validate(data))) {
    if (receipt) throw uncertain();
    throw new WorkbenchApiError(resp.status, 'INVALID_RESPONSE', 'Incomplete response');
  }
  receipt?.finish();
  return data as T;
}

export function fetchHealth(signal?: AbortSignal): Promise<WorkbenchHealth> {
  return requestJson<WorkbenchHealth>('/api/workbench/health', { signal, validate: health =>
    typeof health.enabled === 'boolean' && nonempty(health.baseCommit) && nonempty(health.catalogVersion) &&
    Number.isSafeInteger(health.carCount) && Number.isSafeInteger(health.verifiedCount) &&
    health.verifiedCount >= 0 && health.carCount >= health.verifiedCount });
}

export function fetchSession(signal?: AbortSignal): Promise<WorkbenchSessionState> {
  return requestJson<WorkbenchSessionState>('/api/workbench/session', { signal, validate: session =>
    Array.isArray(session.accounts) && (session.localTokenAccounts === undefined || Array.isArray(session.localTokenAccounts)) &&
    (session.authenticated === false ? session.user === null : session.authenticated === true &&
      nonempty(session.user?.userId) && nonempty(session.csrfToken) &&
      (session.user?.role === 'admin' || session.user?.role === 'contributor')) });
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

export async function toggleKillSwitch(
  csrfToken: string,
  enabled: boolean,
  reason: string,
  signal?: AbortSignal,
): Promise<{ enabled: boolean; updatedAt: string }> {
  // This endpoint has no replay key. Read the actual state before any new action.
  try {
    return await requestJson<{ enabled: boolean; updatedAt: string }>('/api/workbench/admin/kill-switch', {
      method: 'POST', csrfToken, signal, body: { enabled, reason },
      validate: result => result.enabled === enabled && timestamp(result.updatedAt),
    });
  } catch (error) {
    if (signal?.aborted || (error instanceof WorkbenchApiError && error.status >= 400 && error.status < 500 &&
        error.status !== 408 && error.code !== 'AUDIT_ANCHOR_FROZEN' && error.code !== 'REQUEST_FAILED')) throw error;
    throw new WorkbenchApiError(0, 'SWITCH_UNCONFIRMED', 'Switch state unknown');
  }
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

// Mirror versions.apply. A correction or a cross-baseline recheck names an
// existing version. In an ordinary request the server assigns the ID later.
const versionState: Record<VersionAction, VersionRequest['state']> = {
  create: 'draft', save: 'draft', submit: 'submitted', withdraw: 'draft', cancel: 'cancelled',
  start: 'reviewing', return: 'returned', reject: 'rejected', approve: 'approved', release: 'submitted',
};

function validIdentity(p: Pick<Proposal, 'modelYear' | 'generation' | 'power' | 'trim'>) {
  return typeof p.power === 'string' && Object.hasOwn(powerNames, p.power) &&
    (p.modelYear === 'unknown' || (Number.isInteger(p.modelYear) && p.modelYear >= 1000 && p.modelYear <= 9999)) &&
    (p.generation === 'unknown' || positiveInt(p.generation)) && (p.trim === null || nonempty(p.trim));
}

function validProposal(p: Proposal) {
  if (!nonempty(p?.seriesId) || !nonempty(p.seriesName) || typeof p.note !== 'string' ||
      !nonempty(p.sourceUrl) || versionSourceIssue(p.sourceUrl) || !validIdentity(p) ||
      !['initial', 'year', 'generation', 'power', 'trim', 'correction', 'recheck'].includes(p.kind)) return false;
  if (p.kind !== 'recheck') return p.origin === undefined && (p.kind === 'correction' ? nonempty(p.versionId) : p.versionId === null);
  const origin = p.origin;
  return nonempty(p.versionId) && !!origin && nonempty(origin.baseCommit) && positiveInt(origin.mappingRevision) &&
    [origin.carSha256, origin.catalogSha256, origin.mappingSha256].every(nonempty) && typeof origin.changed === 'boolean';
}

function validVersion(item: VersionRequest) {
  return nonempty(item?.id) && nonempty(item.carId) && positiveInt(item.revision) &&
    Object.values(versionState).includes(item.state) && typeof item.mine === 'boolean' &&
    typeof item.reviewing === 'boolean' && typeof item.reason === 'string' && timestamp(item.updatedAt) &&
    validProposal(item.proposal) && nonempty(item.proposal.note);
}

export function versionRequests(signal: AbortSignal, previous?: VersionRequest) {
  return requestJson<{ items: VersionRequest[]; baseCommit: string }>('/api/workbench/versions', {
    signal, validate: list => {
      if (!nonempty(list.baseCommit) || !Array.isArray(list.items) || !list.items.every(validVersion)) return false;
      if (!previous) return true;
      const current = list.items.find(row => row.id === previous.id);
      // The author always sees their own requests. Returned or withdrawn
      // requests need not remain in a reviewer's list.
      if (!current) return !previous.mine;
      return current.carId === previous.carId && current.mine === previous.mine &&
        (current.revision > previous.revision || sameJson(current, previous));
    },
  });
}

export function changeVersion(csrfToken: string, body: {
  baseCommit: string; carId: string; mappingRevision: number; expectedRevision: number; action: VersionAction;
  id?: string; proposal?: Proposal; device?: string; reason?: string;
}, idempotencyKey: string, signal: AbortSignal, mode: 'manual' | 'automatic' = 'manual') {
  return requestJson<VersionRequest>('/api/workbench/versions', {
    method: 'POST', csrfToken, body, idempotencyKey, signal,
    retry: { prefix: 'version', automatic: mode === 'automatic',
      matches: item => validVersion(item) && item.carId === body.carId &&
      (body.action === 'create' || item.id === body.id) && item.revision === body.expectedRevision + 1 &&
      item.state === versionState[body.action] && item.mine === (body.device !== undefined) &&
      item.reviewing === ['start', 'return', 'approve', 'reject'].includes(body.action) &&
      (body.reason === undefined || item.reason === body.reason) &&
      (!body.proposal || sameJson(item.proposal, body.proposal)) },
  });
}

export interface VersionScope {
  baseCommit: string;
  versionId: string;
  mappingRevision: number;
}
export interface VersionPreview { carId: string; proposal: Proposal; excludedChanges: string[] }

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
  return requestJson<VersionPreview>('/api/workbench/versions/preview', {
    method: 'POST', csrfToken: csrf, body: { baseCommit, raw }, signal,
    validate: data => nonempty(data.carId) && validProposal(data.proposal) &&
      data.proposal.kind === 'recheck' && strings(data.excludedChanges),
  });
}

export function versionPackage(csrf: string, body: VersionScope & { carId: string; submissionId: string | null },
  signal: AbortSignal) {
  return requestJson<{ contents: string; sha256: string }>('/api/workbench/versions/package', {
    method: 'POST', csrfToken: csrf, body, signal, retry: { prefix: 'package',
      matches: data => nonempty(data.contents) && typeof data.sha256 === 'string' && /^[a-f0-9]{64}$/.test(data.sha256) },
  });
}

export function rebindVersion(csrf: string, body: VersionScope & { submissionId: string; expectedVersion: number;
  oldVersionId: string; oldRevision: number; confirmed: true }, signal: AbortSignal) {
  return requestJson<SubmissionDetail>('/api/workbench/versions/rebind', {
    method: 'POST', csrfToken: csrf, body, signal,
    retry: submissionCheck('rebind', body.submissionId, body.expectedVersion, ['draft', 'changes_requested'],
      item => item.versionId === body.versionId && item.mappingRevision === body.mappingRevision),
  });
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
  return requestJson<{ pending: PendingCount[] }>(leadPath, {
    signal, validate: list => Array.isArray(list.pending) &&
      list.pending.every(item => nonempty(item?.carId) && positiveInt(item.count)),
  });
}

export function listReportLeads(id: string, signal: AbortSignal, previous?: LeadReceipt) {
  return requestJson<{ items: ReportLead[] }>(leadPath + '?carId=' + encodeURIComponent(id), {
    signal, validate: list => Array.isArray(list.items) && (!previous || list.items.some(item =>
      item?.id === previous.id && (previous.status === 'received' ? !!item.receivedAt && item.mine === 0 : item.mine === 1))) &&
    list.items.every(item => {
      if (!nonempty(item?.id) || item.carId !== id || !nonempty(item.versionId) ||
          !Number.isSafeInteger(item.mappingRevision) || item.mappingRevision < 0 ||
          (item.mine !== 0 && item.mine !== 1) || !timestamp(item.createdAt) ||
          (item.receivedAt !== null && !timestamp(item.receivedAt))) return false;
      // Old rows may refer to a superseded mapping. Check the original target here.
      const { carId, versionId, agency, kind, reportUrl, note } = item;
      return !!readReportLead({ versions: [item] }, { carId, versionId, agency, kind, reportUrl, note });
    }),
  });
}

export type LeadReceipt = { id: string; status: 'pending' | 'received' };

export function sendReportLead(csrfToken: string, body: Lead & { baseCommit: string; mappingRevision: number },
  idempotencyKey: string, signal: AbortSignal) {
  return requestJson<LeadReceipt>(leadPath, {
    method: 'POST', csrfToken, body, idempotencyKey, signal,
    retry: { prefix: 'lead', matches: result => nonempty(result.id) && result.status === 'pending' },
  });
}

export function receiveReportLead(csrfToken: string, id: string, signal: AbortSignal) {
  return requestJson<LeadReceipt>(leadPath + '/' + encodeURIComponent(id) + '/receive', {
    method: 'POST', csrfToken, body: {}, idempotencyKey: 'receive-' + id, signal,
    retry: { prefix: 'receive', matches: result => result.id === id && result.status === 'received' },
  });
}

interface BaseCatalog {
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
}

function validCatalog(catalog: BaseCatalog) {
  if (!Array.isArray(catalog.cars) || !catalog.cars.every(validCar)) return false;
  const { versionsByCar, versionMappings, mappingRevisions, publishedMappings } = catalog;
  // Older catalogs expose only cars. Once version controls are enabled,
  // every picker needs a target and each mapped version needs a source.
  if (versionsByCar === undefined && versionMappings === undefined) return true;
  if (!nonempty(catalog.baseCommit) || !strings(catalog.versionSourceHosts) ||
      ![versionsByCar, versionMappings, mappingRevisions, publishedMappings]
        .every(value => value && typeof value === 'object' && !Array.isArray(value))) return false;
  return catalog.cars.every(({ id }) => {
    const targets = versionsByCar[id], mappings = versionMappings[id];
    if (!Array.isArray(targets) || !targets.length ||
        !targets.every(target => nonempty(target?.versionId) && validIdentity(target))) return false;
    if (mappings === undefined) return targets.length === 1 && targets[0].market === 'unknown' && targets[0].versionId === id;
    return Array.isArray(mappings) && mappings.length === targets.length &&
      Number.isSafeInteger(mappingRevisions[id]) && mappingRevisions[id] >= 0 &&
      mappings.every((row, i) => row?.carId === id && row.versionId === targets[i].versionId && targets[i].market === 'CN' &&
        nonempty(row.seriesId) && nonempty(row.seriesName) && nonempty(row.sourceIds?.[0]) &&
        (targets[i].origin !== 'correction' || nonempty(publishedMappings[row.versionId]?.sourceIds?.[0])));
  });
}

export function fetchBaseCatalog(signal?: AbortSignal): Promise<BaseCatalog> {
  return requestJson('/api/workbench/catalog', { signal, validate: validCatalog });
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

export async function getSubmission(id: string, signal?: AbortSignal, previous?: SubmissionDetail | null): Promise<SubmissionDetail> {
  const item = await requestJson<SubmissionDetail>(`/api/workbench/submissions/${encodeURIComponent(id)}`, { signal });
  if (!validDetail(item) || item.id !== id) throw new WorkbenchApiError(200, 'INVALID_RESPONSE', 'Incomplete submission');
  // Audit history can grow without a draft edit. The draft itself cannot change at the same revision.
  if (previous?.id === id && previous.version === item.version &&
      (previous.versionId !== item.versionId || previous.mappingRevision !== item.mappingRevision ||
        !sameJson(previous.carPayload, item.carPayload))) {
    throw new WorkbenchApiError(200, 'OUTDATED_RESPONSE', 'Inconsistent draft');
  }
  return item;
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
    retry: submissionCheck('create', null, 0, ['draft'],
      item => item.targetCarId === payload.targetCarId && item.kind === payload.kind && matchesDraft(item, payload) &&
        (!payload.versionId || (item.versionId === payload.versionId && item.mappingRevision === payload.mappingRevision))),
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
    retry: submissionCheck('update', id, payload.expectedVersion, ['draft', 'changes_requested'],
      item => matchesDraft(item, payload)),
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
): Promise<Omit<EvidenceAssetSummary, 'createdAt'> & {
  submissionId: string; submissionVersion: number; repoRelPath: string;
}> {
  return requestJson(`/api/workbench/submissions/${encodeURIComponent(submissionId)}/evidence`, {
    method: 'POST',
    csrfToken,
    retry: { prefix: 'ev-upload', matches: data => data.submissionId === submissionId &&
      data.submissionVersion === payload.expectedVersion + 1 && nonempty(data.carId) &&
      nonempty(data.assetId) && nonempty(data.previewUrl) && nonempty(data.canonicalUrl) && nonempty(data.repoRelPath) &&
      typeof data.sha256 === 'string' && /^[a-f0-9]{64}$/.test(data.sha256) &&
      [data.sizeBytes, data.width, data.height].every(positiveInt) &&
      data.caption === payload.caption.trim() && data.category === (payload.category || 'other') &&
      data.sourceNote === (payload.sourceNote ?? '').trim() &&
      data.boundFieldPath === (payload.boundFieldPath || 'evidenceImages') },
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
      retry: { prefix: 'ev-delete', matches: data => data.assetId === assetId && data.deleted === true &&
        data.submissionVersion === expectedVersion + 1 },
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
    retry: submissionCheck('submit', submissionId, expectedVersion, ['submitted', 'validation_failed']),
    signal,
    body: { expectedVersion },
  });
}

export function reviewTransition(csrfToken: string, id: string, action: 'withdraw' | 'open-review' | 'release-review',
  expectedVersion: number, signal: AbortSignal) {
  return requestJson<SubmissionDetail>('/api/workbench/submissions/' + encodeURIComponent(id) + '/' + action, {
    method: 'POST', csrfToken, body: { expectedVersion }, signal,
    retry: submissionCheck(action, id, expectedVersion, [action === 'withdraw' ? 'draft' : 'submitted']),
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
    retry: submissionCheck(`review-${payload.action}`, submissionId, payload.expectedVersion,
      payload.action === 'request_changes' ? ['changes_requested'] : payload.action === 'reject' ? ['human_rejected'] :
        ['human_approved_low_risk_ready', 'human_approved_blocked_v1_paused', 'human_approved_blocked_awaiting_03c',
          'human_approved_blocked_policy_redline', 'validation_failed']),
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
    retry: { prefix: 'export', matches: data => isBundleName(data.exportBundleName) &&
      validDetail(data.submission) && data.submission.id === submissionId &&
      data.submission.exportBundleName === data.exportBundleName && data.submission.version === expectedVersion + 1 &&
      data.submission.status === 'exported_for_manual_pr' },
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
      retry: { prefix: 'ai-import', matches: data => data.submissionId === submissionId &&
        data.batch?.submissionId === submissionId && nonempty(data.batch.batchId) && nonempty(data.targetCarId) &&
        data.batch.carId === data.targetCarId && Array.isArray(data.batch.items) &&
        data.batch.itemCount === data.batch.items.length &&
        data.batch.items.every(item => nonempty(item?.itemPk) && item.batchId === data.batch.batchId) },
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
      retry: { prefix: `ai-dispose-${payload.disposition}`, matches: data =>
        data.submissionId === submissionId && data.item?.itemPk === itemPk && data.item.disposition === payload.disposition },
      signal,
      body: payload,
    },
  );
}
