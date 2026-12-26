import { DownloadVersion } from './components/VersionExchange';
import { VersionPanel } from './components/VersionPanel';
import { ReportPanel, versionLabel } from './components/ReportPanel';
import { CarPicker } from './components/CarPicker';
import { PriorityNote } from './components/ReviewPriority';
import { reviewPriorities } from './reviewPriority';
import { carTitle, type DirectoryCar } from './carDirectory';
import { isWorkbenchRoute } from './workbenchSwitch';
import { useCallback, useEffect, useLayoutEffect, useMemo, useRef, useState, type RefObject } from 'react';
import {
  clearPendingWrites,
  createSubmission,
  deleteEvidence,
  disposeAiCandidate,
  exportSubmission,
  WorkbenchApiError,
  fetchAiCandidates,
  fetchAuditHistory,
  fetchBaseCatalog,
  fetchHealth,
  fetchSession,
  getSubmission,
  importAiCandidates,
  listSubmissions,
  loginLocal,
  loginWithLocalToken,
  logoutSession,
  rebindVersion,
  reviewSubmission,
  reviewTransition,
  submitDraft,
  toggleKillSwitch,
  updateDraft,
  uploadEvidence,
  validQueue,
} from './api';
import {
  AiCandidatePanel,
  applyAiCandidateToDraft,
  canAdoptCandidateToForm,
  readAdoptableFieldValue,
} from './components/AiCandidatePanel';
import { AuditHistoryTimeline } from './components/AuditHistoryTimeline';
import { CarDraftEditor } from './components/CarDraftEditor';
import { EvidencePanel } from './components/EvidencePanel';
import { ReviewActionPanel } from './components/ReviewActionPanel';
import { confirmExport, type ExportReceipt } from './exportReceipt';
import { ReviewQueue } from './components/ReviewQueue';
import { SessionBar } from './components/SessionBar';
import { StructuredDiffView } from './components/StructuredDiffView';
import {
  classifyDiffGroup,
  createBlankNewCarDraft,
  hasConflictingStandardCurtainTag,
  materializeDraftToCarModel,
  removeConflictingStandardCurtainTag,
} from './formHints';
import {
  canReadSubmission,
  resetStateOnSessionChange,
  shouldAcceptAsyncResponse,
  submissionRevision,
  type WorkbenchTab,
} from './stateHelpers';
import {
  EDITABLE_STATUS_SET,
  type AiCandidateItem,
  type AiCandidateListResponse,
  type AuditChainVerification,
  type CarDraftModel,
  type ReviewEventRecord,
  type SubmissionDetail,
  type SubmissionSummary,
  type WorkbenchHealth,
  type WorkbenchRole,
  type WorkbenchSessionState,
} from './types';
import {
  PLAIN_STATUS_LABELS,
  formatApiErrorZh,
  formatFieldPathZh,
  formatRoleLabel,
  type FormattedApiError,
} from './zhLabels';

const QUEUE_PAGE_SIZE = 20;

interface EvidenceChange {
  id: string;
  version: number;
  assetId: string;
  deleted: boolean;
}

interface WorkbenchAppProps {
  onBackToCatalog: () => void;
  beforeTraverse?: RefObject<(() => boolean) | null>;
}

export function WorkbenchApp({ onBackToCatalog, beforeTraverse }: WorkbenchAppProps) {
  const [health, setHealth] = useState<WorkbenchHealth | null>(null);
  const [healthError, setHealthError] = useState(false);
  const [session, renderSession] = useState<WorkbenchSessionState | null>(null);
  const sessionRef = useRef<WorkbenchSessionState | null>(null);
  const setSession = useCallback((next: WorkbenchSessionState | null) => {
    sessionRef.current = next;
    renderSession(next);
  }, []);
  const [catalog, setCatalog] = useState<Awaited<ReturnType<typeof fetchBaseCatalog>> | null>(null);
  const catalogCars = catalog?.cars ?? [];
  const priorities = useMemo(() => reviewPriorities(
    catalog?.cars.filter(car => !catalog.versionsByCar?.[car.id]?.some(v => v.market === 'CN')) ?? [],
  ), [catalog]);
  const [scope, setScope] = useState({ versionId: '', mappingRevision: 0 });

  // P2-5: Queue filters & pagination state
  const [queue, setQueue] = useState<SubmissionSummary[]>([]);
  const [queueTotal, setQueueTotal] = useState(0);
  const [proposedCars, setProposedCars] = useState<DirectoryCar[]>([]);
  const revisions = useRef(new Map<string, ReturnType<typeof submissionRevision>>());
  const queueSeqRef = useRef(0);
  const applyQueue = useCallback((q: Awaited<ReturnType<typeof listSubmissions>>, confirmed?: SubmissionSummary) => {
    if (!validQueue(q, confirmed))
      throw new WorkbenchApiError(200, 'INVALID_RESPONSE', 'Incomplete or outdated queue');
    if (!q.items.every(item => canReadSubmission(revisions.current.get(item.id), item)))
      throw new WorkbenchApiError(200, 'OUTDATED_RESPONSE', 'Outdated queue');
    for (const item of q.items) {
      const previous = revisions.current.get(item.id);
      // Another tab can start exporting without a version bump. Keep the
      // reviewed copy intact until a fresh detail or a complete receipt arrives.
      if (item.id === selectedSubmissionIdRef.current && previous?.status === 'human_approved_low_risk_ready' &&
          (item.status !== previous.status || item.version !== previous.version)) {
        setPendingExportId(item.id);
        setBannerInfo(null);
      }
      revisions.current.set(item.id, submissionRevision(item));
    }
    setQueue(q.items);
    setQueueTotal(q.total);
    setProposedCars(q.newCars ?? []);
  }, []);
  const [queuePage, setQueuePage] = useState(1);
  const [statusFilter, setStatusFilter] = useState('');
  const [riskFilter, setRiskFilter] = useState('');
  const [carIdFilter, setCarIdFilter] = useState('');

  const [selectedSubmission, setSelectedSubmission] = useState<SubmissionDetail | null>(null);
  const applyDetail = useCallback((item: SubmissionDetail, write = false) => {
    if (write) ++queueSeqRef.current;
    if (!canReadSubmission(revisions.current.get(item.id), item))
      throw new WorkbenchApiError(200, 'OUTDATED_RESPONSE', 'Outdated submission');
    const revision = submissionRevision(item);
    revisions.current.set(item.id, revision);
    setQueue(prev => prev.map(row => row.id === item.id ? { ...row, ...revision, blockingCodes: item.blockingCodes } : row));
    setSelectedSubmission(item);
  }, []);
  const [activeTab, setActiveTab] = useState<WorkbenchTab>('workspace');

  // Editor working state + P2-4 dirty tracking
  const [editorMode, setEditorMode] = useState<'existing_sub' | 'new_edit' | 'new_car'>('existing_sub');
  const [draftCar, setDraftCar] = useState<CarDraftModel | null>(null);
  const versionOptions = draftCar && catalog?.versionsByCar?.[draftCar.id];
  const hasVersions = !!versionOptions?.some(v => v.market === 'CN');
  const boundVersion = selectedSubmission?.versionId && selectedSubmission.versionId !== selectedSubmission.targetCarId;
  const activeVersion = selectedSubmission && catalog && selectedSubmission.baseCommit === catalog.baseCommit &&
    selectedSubmission.mappingRevision === catalog.mappingRevisions?.[selectedSubmission.targetCarId]
    ? versionOptions?.find(v => v.versionId === selectedSubmission.versionId && v.market === 'CN') : undefined;
  const [draftTitle, setDraftTitle] = useState('');
  const [draftNote, setDraftNote] = useState('');
  const [draftChanged, setIsDirty] = useState(false);
  const [editorInstanceKey, setEditorInstanceKey] = useState(0);
  const editorPanel = useRef<HTMLDivElement>(null);
  const focusAfterPick = useRef(false);
  useEffect(() => {
    if (!focusAfterPick.current) return;
    focusAfterPick.current = false;
    const panel = editorPanel.current;
    if (!panel) return;
    panel.focus({ preventScroll: true });
    const top = panel.getBoundingClientRect().top;
    if (top < 0 || top > window.innerHeight / 2) panel.scrollIntoView({ block: 'start' });
  }, [editorInstanceKey]);
  const [incompleteEditor, setIncompleteEditor] = useState<number | null>(null);
  const isDirty = draftChanged || incompleteEditor === editorInstanceKey;
  const [checkedDiffGroups, setCheckedDiffGroups] = useState<Record<string, boolean>>({});
  const [hasEvidenceInput, setHasEvidenceInput] = useState(false);
  const [evidenceEditorKey, setEvidenceEditorKey] = useState(0);
  const [hasReviewInput, setHasReviewInput] = useState(false);
  const hasReviewChanges = hasReviewInput ||
    (selectedSubmission?.status === 'submitted' && Object.values(checkedDiffGroups).some(Boolean));
  const hasLocalInput = isDirty || hasEvidenceInput || hasReviewChanges;
  const [lastExport, setLastExport] = useState<ExportReceipt | null>(null);
  const [pendingExportId, setPendingExportId] = useState<string | null>(null);
  const [pendingEvidence, setPendingEvidence] = useState<EvidenceChange | null>(null);

  // Global audit state
  const [globalAuditEvents, setGlobalAuditEvents] = useState<ReviewEventRecord[]>([]);
  const [auditVerification, setAuditVerification] = useState<AuditChainVerification | null>(null);

  // Stage 08 read-only AI candidates state (collapsed by default when empty)
  const [aiCandidates, setAiCandidates] = useState<AiCandidateListResponse | null>(null);
  const [aiPanelExpanded, setAiPanelExpanded] = useState(false);
  const [aiPanelError, setAiPanelError] = useState<FormattedApiError | null>(null);
  const [adoptingFieldKeys, setAdoptingFieldKeys] = useState<ReadonlySet<string>>(() => new Set());

  const [busy, setBusy] = useState(false);
  const [bannerError, setBannerError] = useState<FormattedApiError | null>(null);
  const [bannerInfo, setBannerInfo] = useState<string | null>(null);
  const [localTokenUserId, setLocalTokenUserId] = useState('');
  const [localTokenInput, setLocalTokenInput] = useState('');
  const [sessionEpoch, setSessionEpoch] = useState(0);
  const [pendingSwitchAction, setPendingSwitchAction] = useState<{
    label: string;
    run: () => void;
  } | null>(null);

  // R2-05: Unified async request isolation state (sessionEpoch + userId + role + submissionId + monotonic seq + busy tokens).
  const sessionEpochRef = useRef(0);
  const selectedSubmissionIdRef = useRef<string | null>(null);
  const abortControllerRef = useRef<AbortController | null>(null);
  const requestSeqRef = useRef(0);
  const selectSeqRef = useRef(0);
  const bootstrapSeqRef = useRef(0);
  const healthSeqRef = useRef(0);
  const aiCandidatesReqSeqRef = useRef(0);
  const adoptingFieldCountsRef = useRef<Map<string, number>>(new Map());
  const draftCarRef = useRef<CarDraftModel | null>(draftCar);
  draftCarRef.current = draftCar;
  const activeBusyTokensRef = useRef<Set<number>>(new Set());

  const clearAdoptingFields = useCallback(() => {
    adoptingFieldCountsRef.current.clear();
    setAdoptingFieldKeys(new Set());
  }, []);

  const lockAdoptingField = useCallback((fieldKey: string) => {
    const counts = adoptingFieldCountsRef.current;
    counts.set(fieldKey, (counts.get(fieldKey) ?? 0) + 1);
    setAdoptingFieldKeys(new Set(counts.keys()));
  }, []);

  const unlockAdoptingField = useCallback((fieldKey: string, reqEpoch: number) => {
    if (reqEpoch !== sessionEpochRef.current) return;
    const counts = adoptingFieldCountsRef.current;
    const next = (counts.get(fieldKey) ?? 0) - 1;
    if (next <= 0) counts.delete(fieldKey);
    else counts.set(fieldKey, next);
    setAdoptingFieldKeys(new Set(counts.keys()));
  }, []);

  const replaceDraftCar = useCallback((next: CarDraftModel | null) => {
    draftCarRef.current = next;
    setDraftCar(next);
  }, []);

  const beginTrackedRequest = useCallback((opts?: { trackBusy?: boolean; submissionId?: string | null }) => {
    const reqId = ++requestSeqRef.current;
    const reqEpoch = sessionEpochRef.current;
    const reqUserId = sessionRef.current?.user?.userId ?? null;
    const reqSubId =
      opts?.submissionId !== undefined ? opts.submissionId : selectedSubmissionIdRef.current;
    if (!abortControllerRef.current || abortControllerRef.current.signal.aborted) {
      abortControllerRef.current = new AbortController();
    }
    const signal = abortControllerRef.current.signal;
    const trackBusy = opts?.trackBusy ?? true;
    if (trackBusy) {
      activeBusyTokensRef.current.add(reqId);
      setBusy(true);
    }
    return { reqId, reqEpoch, reqUserId, reqSubId, signal, trackBusy };
  }, []);

  const endTrackedRequest = useCallback((ctx: { reqId: number; reqEpoch: number; trackBusy: boolean }) => {
    if (!ctx.trackBusy) return;
    // R2-05: A late response from an expired session epoch MUST NEVER clear busy for the new session!
    if (ctx.reqEpoch !== sessionEpochRef.current) {
      return;
    }
    activeBusyTokensRef.current.delete(ctx.reqId);
    setBusy(activeBusyTokensRef.current.size > 0);
  }, []);

  const isTrackedRequestValid = useCallback(
    (
      ctx: { reqEpoch: number; reqUserId: string | null; reqSubId: string | null },
      opts?: {
        requireSubmissionMatch?: boolean;
        requiredRole?: WorkbenchRole;
        requestSeq?: number;
        latestSeq?: number;
        checkUserId?: boolean;
      },
    ) => {
      return shouldAcceptAsyncResponse({
        requestEpoch: ctx.reqEpoch,
        currentEpoch: sessionEpochRef.current,
        currentRole: sessionRef.current?.user?.role ?? null,
        requiredRole: opts?.requiredRole,
        requestUserId: opts?.checkUserId === false ? undefined : ctx.reqUserId,
        currentUserId: opts?.checkUserId === false ? undefined : sessionRef.current?.user?.userId ?? null,
        expectedSubmissionId: opts?.requireSubmissionMatch ? ctx.reqSubId : undefined,
        currentSubmissionId: opts?.requireSubmissionMatch ? selectedSubmissionIdRef.current : undefined,
        requestSeq: opts?.requestSeq,
        latestSeq: opts?.latestSeq,
      });
    },
    [],
  );

  const applySessionCleanup = useCallback(() => {
    clearPendingWrites();
    revisions.current.clear();
    setSession(null);
    setCatalog(null);
    setScope({ versionId: '', mappingRevision: 0 });
    setStatusFilter('');
    setRiskFilter('');
    setCarIdFilter('');
    setEditorMode('existing_sub');
    setBannerInfo(null);
    setBannerError(null);
    setLocalTokenInput('');
    sessionEpochRef.current += 1;
    setSessionEpoch(sessionEpochRef.current);
    selectedSubmissionIdRef.current = null;
    activeBusyTokensRef.current.clear();
    setBusy(false);
    setPendingSwitchAction(null);
    abortControllerRef.current?.abort();
    abortControllerRef.current = new AbortController();
    const clean = resetStateOnSessionChange();
    setActiveTab(clean.activeTab);
    setQueue(clean.queue);
    setProposedCars([]);
    setQueueTotal(clean.queueTotal);
    setQueuePage(1);
    setSelectedSubmission(clean.selectedSubmission);
    replaceDraftCar(clean.draftCar);
    setDraftTitle(clean.draftTitle);
    setDraftNote(clean.draftNote);
    setIsDirty(clean.isDirty);
    setHasEvidenceInput(false);
    setHasReviewInput(false);
    setCheckedDiffGroups(clean.checkedDiffGroups);
    setLastExport(clean.lastExport);
    setPendingExportId(null);
    setPendingEvidence(null);
    setGlobalAuditEvents(clean.globalAuditEvents);
    setAuditVerification(clean.auditVerification);
    aiCandidatesReqSeqRef.current += 1;
    clearAdoptingFields();
    setAiCandidates(null);
    setAiPanelExpanded(false);
    setAiPanelError(null);
    setEditorInstanceKey((k) => k + 1);
  }, [clearAdoptingFields, replaceDraftCar, setSession]);

  const runWithUnsavedGuard = useCallback(
    (label: string, action: () => void) => {
      if (activeBusyTokensRef.current.size) return;
      if (hasLocalInput) {
        setPendingSwitchAction({ label, run: action });
        return;
      }
      setPendingSwitchAction(null);
      action();
    },
    [hasLocalInput],
  );

  useLayoutEffect(() => {
    if (!session?.authenticated || (!busy && !hasLocalInput)) return;
    const url = window.location.href;
    const unload = (e: BeforeUnloadEvent) => { e.preventDefault(); e.returnValue = true; };
    // Same-document Back does not fire beforeunload. The catalog calls this
    // synchronously. Inner dialogs still own their own history entries.
    function mayTraverse() {
      if (isWorkbenchRoute()) return true;
      if (!activeBusyTokensRef.current.size && window.confirm('离开工作台会丢失尚未保存的输入，确定离开？')) return true;
      try {
        window.history.pushState(null, '', url);
      } catch {
        // Keep the editor mounted even if an embedded browser limits history.
        try { window.history.replaceState(null, '', url); } catch { /* No navigation available. */ }
      }
      return false;
    }
    if (beforeTraverse) beforeTraverse.current = mayTraverse;
    window.addEventListener('beforeunload', unload);
    return () => {
      if (beforeTraverse?.current === mayTraverse) beforeTraverse.current = null;
      window.removeEventListener('beforeunload', unload);
    };
  }, [beforeTraverse, busy, hasLocalInput, session?.authenticated]);

  const fetchQueueWithFilters = useCallback(
    async (pageOverride?: number, signal?: AbortSignal) => {
      const targetPage = pageOverride ?? queuePage;
      const res = await listSubmissions(
        {
          status: statusFilter || undefined,
          risk: riskFilter || undefined,
          carId: carIdFilter.trim() || undefined,
          page: targetPage,
          pageSize: QUEUE_PAGE_SIZE,
        },
        signal,
      );
      return res;
    },
    [carIdFilter, queuePage, riskFilter, statusFilter],
  );

  const refreshHealth = useCallback(async (signal: AbortSignal) => {
    const seq = ++healthSeqRef.current;
    try {
      const state = await fetchHealth(signal);
      if (signal.aborted || seq !== healthSeqRef.current) return;
      setHealth(state);
      setHealthError(false);
    } catch {
      if (signal.aborted || seq !== healthSeqRef.current) return;
      setHealth(null);
      setHealthError(true);
    }
  }, []);

  const loadBootstrap = useCallback(async (resetQueue = false) => {
    const bootSeq = ++bootstrapSeqRef.current;
    let queueSeq = ++queueSeqRef.current;
    let ctx = beginTrackedRequest({ trackBusy: false });
    // A slow or failed health check must never delay the server's session decision.
    void refreshHealth(ctx.signal);
    try {
      const s = await fetchSession(ctx.signal);
      if (
        !shouldAcceptAsyncResponse({
          requestEpoch: ctx.reqEpoch,
          currentEpoch: sessionEpochRef.current,
          currentRole: s.user?.role ?? null,
          requestSeq: bootSeq,
          latestSeq: bootstrapSeqRef.current,
        })
      ) {
        return;
      }
      if (s.authenticated && s.user) {
        // A login in a second tab rotates the shared cookie. Clear the old
        // editor, pending actions and requests before using the new credentials.
        const previous = sessionRef.current;
        const changed = previous?.authenticated && (previous.user?.userId !== s.user.userId ||
          previous.user?.role !== s.user.role || previous.csrfToken !== s.csrfToken);
        if (changed) applySessionCleanup();
        setSession(s);
        if (changed) {
          setBannerInfo('登录状态已变化，已清空原会话的编辑区。请核对当前账号，重新打开需要处理的提交单。');
          // Clearing non-default filters schedules a fresh bootstrap below.
          if (queuePage !== 1 || statusFilter || riskFilter || carIdFilter) return;
          ctx = beginTrackedRequest({ trackBusy: false });
          queueSeq = ++queueSeqRef.current;
          void refreshHealth(ctx.signal);
        }
        if (queueSeq !== queueSeqRef.current) return;
        const expectedUid = s.user.userId;
        const [cat, q] = await Promise.all([
          fetchBaseCatalog(ctx.signal),
          resetQueue
            ? listSubmissions({ page: 1, pageSize: QUEUE_PAGE_SIZE }, ctx.signal)
            : fetchQueueWithFilters(queuePage, ctx.signal),
        ]);
        if (
          !shouldAcceptAsyncResponse({
            requestEpoch: ctx.reqEpoch,
            currentEpoch: sessionEpochRef.current,
            currentRole: sessionRef.current?.user?.role ?? null,
            requestUserId: expectedUid,
            currentUserId: sessionRef.current?.user?.userId ?? null,
            requestSeq: bootSeq,
            latestSeq: bootstrapSeqRef.current,
          })
        ) {
          return;
        }
        if (queueSeq !== queueSeqRef.current) return;
        setCatalog(cat);
        applyQueue(q);
      } else {
        if (sessionRef.current?.authenticated) applySessionCleanup();
        const tokenAccs = s.localTokenAccounts ?? [];
        setSession({
          authenticated: false,
          user: null,
          accounts: s.accounts,
          localTokenAuthEnabled: Boolean(s.localTokenAuthEnabled),
          localTokenConsumed: Boolean(s.localTokenConsumed),
          localTokenAccounts: tokenAccs,
        });
        if (tokenAccs.length > 0) {
          setLocalTokenUserId((prev) =>
            tokenAccs.some((a) => a.userId === prev) ? prev : tokenAccs[0].userId,
          );
        }
      }
    } catch (err) {
      if (err instanceof DOMException && err.name === 'AbortError') return;
      if (ctx.reqEpoch !== sessionEpochRef.current || bootSeq !== bootstrapSeqRef.current || queueSeq !== queueSeqRef.current) return;
      setBannerError(formatApiErrorZh(err, '无法连接本地工作台后端服务'));
    }
  }, [applyQueue, applySessionCleanup, beginTrackedRequest, carIdFilter, fetchQueueWithFilters, queuePage,
    refreshHealth, riskFilter, setSession, statusFilter]);

  useEffect(() => {
    // Resetting filters during logout must not start another request with the old cookie.
    if (sessionEpochRef.current === 0 || sessionRef.current?.authenticated) void loadBootstrap();
  }, [loadBootstrap]);

  const executeSelectSubmission = useCallback(
    async (id: string, refreshEvidence?: EvidenceChange) => {
      const change = refreshEvidence ?? (pendingEvidence?.id === id ? pendingEvidence : null);
      const selSeq = ++selectSeqRef.current;
      const ctx = beginTrackedRequest({ trackBusy: true, submissionId: id });
      setBannerError(null);
      try {
        const detail = await getSubmission(id, ctx.signal, selectedSubmission);
        if (
          !isTrackedRequestValid(ctx, {
            requestSeq: selSeq,
            latestSeq: selectSeqRef.current,
          })
        ) {
          return;
        }
        if (change) {
          // A confirmed image change must not be overwritten by a stale detail response.
          const present = detail.evidenceAssets.some(asset => asset.assetId === change.assetId);
          if (detail.version < change.version || (detail.version === change.version && present === change.deleted))
            throw new WorkbenchApiError(200, 'INVALID_RESPONSE', 'Outdated evidence list');
        }
        applyDetail(detail);
        // A confirmed reload discards the old inputs only once it succeeds.
        // Reading back an image change must preserve any other pending file.
        if (!refreshEvidence) setEvidenceEditorKey(k => k + 1);
        if (change) setPendingEvidence(null);
        setLastExport(null);
        setPendingExportId(prev => prev === id ? null : prev);
        setBannerInfo(change ? (change.deleted ? '已移除证据图片。' : '证据图片已清除拍摄隐私信息并压缩存档。') : null);
        selectedSubmissionIdRef.current = detail.id;
        setEditorMode('existing_sub');
        replaceDraftCar(structuredClone(detail.carPayload));
        setDraftTitle(detail.title);
        setDraftNote(detail.summaryNote);
        setIsDirty(false);
        setPendingSwitchAction(null);
        setCheckedDiffGroups({});
        const aiReqSeq = ++aiCandidatesReqSeqRef.current;
        clearAdoptingFields();
        setAiCandidates(null);
        setAiPanelExpanded(false);
        setAiPanelError(null);
        setEditorInstanceKey((k) => k + 1);

        // Best-effort read-only load of imported AI candidates; never blocks manual editing if absent/unavailable.
        void fetchAiCandidates(detail.id, ctx.signal).then(
          (candRes) => {
            if (
              aiReqSeq !== aiCandidatesReqSeqRef.current ||
              !isTrackedRequestValid(ctx, {
                requireSubmissionMatch: true,
                requestSeq: selSeq,
                latestSeq: selectSeqRef.current,
              })
            ) {
              return;
            }
            setAiCandidates(candRes);
            if (candRes.batches.length > 0) {
              setAiPanelExpanded(true);
            }
          },
          () => {
            // Gracefully degrade to pure manual workflow without surfacing errors.
          },
        );
      } catch (err) {
        if (err instanceof DOMException && err.name === 'AbortError') return;
        if (!isTrackedRequestValid(ctx, { requestSeq: selSeq, latestSeq: selectSeqRef.current })) return;
        if (change) setPendingEvidence(change);
        else setBannerError(formatApiErrorZh(err, '加载提交详情失败'));
      } finally {
        endTrackedRequest(ctx);
      }
    },
    [applyDetail, beginTrackedRequest, clearAdoptingFields, endTrackedRequest, isTrackedRequestValid,
      pendingEvidence, replaceDraftCar, selectedSubmission],
  );

  const handleSelectSubmission = useCallback(
    (id: string) => {
      const same = selectedSubmissionIdRef.current === id;
      runWithUnsavedGuard(same ? '重新读取当前提交单' : `切换到提交单 ${id}`, () => {
        void executeSelectSubmission(id);
      });
    },
    [executeSelectSubmission, runWithUnsavedGuard],
  );

  const handleLogin = async (userId: string) => {
    // Only the user's own switch is cancellable. An externally invalidated
    // session must always clear the previous account's data immediately.
    if (hasLocalInput && !window.confirm('切换账号会丢失尚未保存的输入，确定切换？')) return;
    setBannerError(null);
    setBannerInfo(null);
    // R2-05: Immediately clear privileged audit/queue/detail state, bump sessionEpoch, and abort ALL in-flight requests!
    applySessionCleanup();
    const ctx = beginTrackedRequest({ trackBusy: true });
    try {
      const nextSession = await loginLocal(userId);
      if (ctx.reqEpoch !== sessionEpochRef.current) {
        return;
      }
      setSession(nextSession);
      await loadBootstrap(true);
      if (ctx.reqEpoch !== sessionEpochRef.current) {
        return;
      }
      setBannerInfo(`已切换为 ${nextSession.user?.displayName}`);
    } catch (err) {
      if (ctx.reqEpoch !== sessionEpochRef.current) return;
      setBannerError(formatApiErrorZh(err, '登录失败'));
    } finally {
      endTrackedRequest(ctx);
    }
  };

  const handleLocalTokenLogin = async () => {
    const tokenAccs = session?.localTokenAccounts ?? [];
    const targetUserId = tokenAccs.some((a) => a.userId === localTokenUserId)
      ? localTokenUserId
      : (tokenAccs[0]?.userId ?? '');
    const tokenValue = localTokenInput.trim();
    if (!targetUserId) {
      setBannerError({ message: '未检测到可用的本机账号，请确认已通过本地启动脚本运行工作台' });
      return;
    }
    if (!tokenValue) {
      setBannerError({ message: '请输入启动终端打印的本机一次性登录口令' });
      return;
    }
    setBannerError(null);
    setBannerInfo(null);
    const prevUnauthSession = session;
    clearPendingWrites();
    sessionEpochRef.current += 1;
    setSessionEpoch(sessionEpochRef.current);
    abortControllerRef.current?.abort();
    abortControllerRef.current = new AbortController();
    const ctx = beginTrackedRequest({ trackBusy: true });
    try {
      const nextSession = await loginWithLocalToken(targetUserId, tokenValue);
      if (ctx.reqEpoch !== sessionEpochRef.current) {
        return;
      }
      setLocalTokenInput('');
      setSession(nextSession);
      await loadBootstrap(true);
      if (ctx.reqEpoch !== sessionEpochRef.current) {
        return;
      }
      setBannerInfo(`已通过本机一次性令牌登录为 ${nextSession.user?.displayName}`);
    } catch (err) {
      if (ctx.reqEpoch !== sessionEpochRef.current) return;
      if (prevUnauthSession && !prevUnauthSession.authenticated) {
        setSession(prevUnauthSession);
      }
      setBannerError(formatApiErrorZh(err, '本机令牌登录失败'));
    } finally {
      endTrackedRequest(ctx);
    }
  };

  const handleLogout = async () => {
    if (!session?.csrfToken) return;
    if (hasLocalInput && !window.confirm('退出登录会丢失尚未保存的输入，确定退出？')) return;
    const token = session.csrfToken;
    setBannerError(null);
    setBannerInfo(null);
    // R2-05: Clear all privileged state immediately on logout and bump sessionEpoch.
    applySessionCleanup();
    const ctx = beginTrackedRequest({ trackBusy: true });
    try {
      await logoutSession(token);
      if (ctx.reqEpoch !== sessionEpochRef.current) return;
      setSession(null);
      await loadBootstrap();
    } catch (err) {
      if (ctx.reqEpoch !== sessionEpochRef.current) return;
      setBannerError(formatApiErrorZh(err, '登出失败'));
    } finally {
      endTrackedRequest(ctx);
    }
  };

  const handleToggleKillSwitch = async (enabled: boolean) => {
    if (!session?.csrfToken) return;
    const ctx = beginTrackedRequest({ trackBusy: true });
    setBannerError(null);
    setBannerInfo(null);
    try {
      await toggleKillSwitch(
        session.csrfToken,
        enabled,
        enabled ? '管理员手动开启本地工作台写入' : '管理员手动闭锁工作台写入',
        ctx.signal,
      );
      if (!isTrackedRequestValid(ctx, { requiredRole: 'admin' })) return;
      setHealth(prev => prev && { ...prev, enabled });
      void refreshHealth(ctx.signal);
      setBannerInfo(enabled ? '工作台写操作开关已开启' : '工作台写操作开关已闭锁（只读）');
    } catch (err) {
      if (err instanceof DOMException && err.name === 'AbortError') return;
      if (!isTrackedRequestValid(ctx, { requiredRole: 'admin' })) return;
      setBannerError(formatApiErrorZh(err, '切换开关失败'));
      if (err instanceof WorkbenchApiError && err.code === 'SWITCH_UNCONFIRMED') {
        setHealth(null);
        void refreshHealth(ctx.signal);
      }
    } finally {
      endTrackedRequest(ctx);
    }
  };

  const handleStartEditCar = (carId: string, suggestion?: CarDraftModel) => {
    const found = catalogCars.find((c) => c.id === carId);
    if (!found || (suggestion && suggestion.id !== found.id)) return;
    runWithUnsavedGuard(`新建既有车型草稿（${carTitle(found)}）`, () => {
      // Only move to a confirmed selection. Imports have their own notice above the picker.
      focusAfterPick.current = !suggestion;
      selectedSubmissionIdRef.current = null;
      setSelectedSubmission(null);
      setActiveTab('workspace');
      setEditorMode('new_edit');
      const options = catalog?.versionsByCar?.[carId] ?? [];
      setScope({ versionId: options.length === 1 ? options[0].versionId : '',
        mappingRevision: catalog?.mappingRevisions?.[carId] ?? 0 });
      replaceDraftCar(structuredClone(suggestion ?? found));
      setBannerInfo(suggestion ? '已载入团队建议，尚未保存。请核对来源、填写依据并手动保存。' : null);
      setDraftTitle(`修订 ${carTitle(found)} 资料`);
      setDraftNote('');
      setIsDirty(true);
      setPendingSwitchAction(null);
      setLastExport(null);
      setBannerError(null);
      aiCandidatesReqSeqRef.current += 1;
      clearAdoptingFields();
      setAiCandidates(null);
      setAiPanelExpanded(false);
      setAiPanelError(null);
      setEditorInstanceKey((k) => k + 1);
    });
  };

  const handleStartNewCar = () => {
    runWithUnsavedGuard('新增待核验车型提案', () => {
      selectedSubmissionIdRef.current = null;
      setSelectedSubmission(null);
      setActiveTab('workspace');
      setEditorMode('new_car');
      replaceDraftCar(createBlankNewCarDraft());
      setDraftTitle('新增待核验车型提案');
      setDraftNote('');
      setIsDirty(true);
      setPendingSwitchAction(null);
      setLastExport(null);
      setBannerError(null);
      aiCandidatesReqSeqRef.current += 1;
      clearAdoptingFields();
      setAiCandidates(null);
      setAiPanelExpanded(false);
      setAiPanelError(null);
      setEditorInstanceKey((k) => k + 1);
    });
  };

  async function refreshAfterWrite(signal: AbortSignal, current: () => boolean, confirmed: SubmissionSummary, action: string) {
    const queueSeq = queueSeqRef.current;
    try {
      const q = await fetchQueueWithFilters(queuePage, signal);
      if (!current() || queueSeq !== queueSeqRef.current) return;
      if (validQueue(q) && q.items.some(item => item.id === confirmed.id && (item.version > confirmed.version ||
          (item.version === confirmed.version && confirmed.status === 'human_approved_low_risk_ready' &&
            item.status === 'exporting_manual_pr')))) {
        applyQueue(q);
        setBannerInfo(null);
        setBannerError({ message: `${action}，原单已有更新。请先重新打开原单核对最新修订，无需重复操作。` });
        return;
      }
      applyQueue(q, confirmed);
    } catch {
      if (current() && queueSeq === queueSeqRef.current) {
        setBannerError({ message: `${action}，列表暂时无法刷新。请稍后刷新列表，无需重复操作。` });
      }
    }
  }

  const handleSaveDraft = async () => {
    if (!session?.csrfToken || !draftCar || incompleteEditor === editorInstanceKey || activeBusyTokensRef.current.size) return;
    const { car: materialized, missingFields } = materializeDraftToCarModel(draftCar);
    if (!materialized) {
      setBannerError({ message: `请补齐必填项后再保存草稿：${missingFields.join('；')}` });
      return;
    }
    const isExisting = editorMode === 'existing_sub' && selectedSubmission !== null;
    if (!isExisting && editorMode === 'new_edit' && hasVersions && !scope.versionId) {
      setBannerError({ message: '请先选择本次修订适用的版本。' });
      return;
    }
    const targetSubId = isExisting ? selectedSubmission.id : null;
    const ctx = beginTrackedRequest({ trackBusy: true, submissionId: targetSubId });
    setBannerError(null);
    setBannerInfo(null);
    try {
      let savedDetail: SubmissionDetail;
      let infoMsg: string;
      if (isExisting && selectedSubmission) {
        savedDetail = await updateDraft(
          session.csrfToken,
          selectedSubmission.id,
          {
            expectedVersion: selectedSubmission.version,
            title: draftTitle,
            summaryNote: draftNote,
            carPayload: materialized,
          },
          ctx.signal,
        );
        infoMsg = `草稿已保存（v${savedDetail.version}）`;
      } else {
        savedDetail = await createSubmission(
          session.csrfToken,
          {
            kind: editorMode === 'new_car' ? 'new_car' : 'edit_car',
            targetCarId: materialized.id,
            ...(editorMode === 'new_edit' && scope.versionId ? scope : {}),
            title: draftTitle,
            summaryNote: draftNote,
            carPayload: materialized,
          },
          ctx.signal,
        );
        infoMsg = `已创建草稿 · ${carTitle(savedDetail.carPayload)}`;
      }
      if (!isTrackedRequestValid(ctx, { requireSubmissionMatch: true })) {
        return;
      }
      applyDetail(savedDetail, true);
      selectedSubmissionIdRef.current = savedDetail.id;
      setEditorMode('existing_sub');
      replaceDraftCar(structuredClone(savedDetail.carPayload));
      setIsDirty(false);
      setPendingSwitchAction(null);
      setEditorInstanceKey((k) => k + 1);
      setBannerInfo(infoMsg);
      await refreshAfterWrite(ctx.signal, () => isTrackedRequestValid(ctx) &&
        selectedSubmissionIdRef.current === savedDetail.id, savedDetail, '草稿已保存');
    } catch (err) {
      if (err instanceof DOMException && err.name === 'AbortError') return;
      if (!isTrackedRequestValid(ctx, { requireSubmissionMatch: true })) return;
      setBannerError(formatApiErrorZh(err, '保存草稿失败'));
    } finally {
      endTrackedRequest(ctx);
    }
  };

  const handleRebind = async (versionId: string) => {
    if (!selectedSubmission || !session?.csrfToken || !catalog || !versionId || isDirty || busy) return;
    const { id, version, targetCarId } = selectedSubmission;
    if (!window.confirm('已核对草稿内容和来源确实适用于所选版本？重新绑定会清除旧审核快照，需要重新送审。' +
      (hasEvidenceInput ? '本页未上传的图片和说明也会清空。' : ''))) return;
    const ctx = beginTrackedRequest({ trackBusy: true, submissionId: id });
    try {
      const updated = await rebindVersion(session.csrfToken, {
        submissionId: id, expectedVersion: version, baseCommit: catalog.baseCommit,
        oldVersionId: selectedSubmission.versionId ?? targetCarId, oldRevision: selectedSubmission.mappingRevision ?? 0,
        versionId, mappingRevision: catalog.mappingRevisions[targetCarId], confirmed: true,
      }, ctx.signal);
      if (!isTrackedRequestValid(ctx, { requireSubmissionMatch: true })) return;
      applyDetail(updated, true);
      setEvidenceEditorKey(k => k + 1);
      setPendingSwitchAction(null);
      setCheckedDiffGroups({});
      setBannerError(null);
      setBannerInfo('已重新绑定版本，草稿内容保留。请核对后重新送审。');
    } catch (error) {
      if (isTrackedRequestValid(ctx, { requireSubmissionMatch: true })) setBannerError(formatApiErrorZh(error));
    } finally { endTrackedRequest(ctx); }
  };

  const handleSubmitDraft = async (transition?: 'withdraw' | 'open-review' | 'release-review') => {
    if (!session?.csrfToken || !selectedSubmission || activeBusyTokensRef.current.size) return;
    if (isDirty) {
      setBannerError({ message: '存在未保存草稿改动，请先保存草稿后再提交人工审核' });
      return;
    }
    if (!transition && hasEvidenceInput &&
        !window.confirm('本页还有未上传的图片或说明，送审成功后会清空。确定放弃这些内容并送审？')) return;
    if (transition && hasReviewChanges) {
      const action = { withdraw: '撤回修改', 'open-review': '开始审核', 'release-review': '释放审核' }[transition];
      if (!window.confirm(`${action}后会清空本页尚未提交的审核意见和勾选，确定继续？`)) return;
    }
    const targetSubId = selectedSubmission.id;
    const ctx = beginTrackedRequest({ trackBusy: true, submissionId: targetSubId });
    setBannerError(null);
    setBannerInfo(null);
    try {
      const submitted = transition
        ? await reviewTransition(session.csrfToken, targetSubId, transition, selectedSubmission.version, ctx.signal)
        : await submitDraft(
        session.csrfToken,
        targetSubId,
        selectedSubmission.version,
        ctx.signal,
      );
      if (!isTrackedRequestValid(ctx, { requireSubmissionMatch: true })) return;
      applyDetail(submitted, true);
      selectedSubmissionIdRef.current = submitted.id;
      replaceDraftCar(structuredClone(submitted.carPayload));
      setIsDirty(false);
      setPendingSwitchAction(null);
      setCheckedDiffGroups({});
      setEditorInstanceKey((k) => k + 1);
      setBannerInfo(
        transition === 'withdraw' ? '已撤回，修改后请重新送审' :
        transition === 'open-review' ? '已开始审核，作者暂时不能撤回' :
        transition === 'release-review' ? '已释放审核，作者可撤回' :
        submitted.status === 'submitted'
          ? '已提交人工审核，并由系统完成规则校验与修改对照'
          : '提交未通过资料校验，请根据下方提示修正后重新提交',
      );
      await refreshAfterWrite(ctx.signal, () => isTrackedRequestValid(ctx, { requireSubmissionMatch: true }),
        submitted, '申请状态已更新');
    } catch (err) {
      if (err instanceof DOMException && err.name === 'AbortError') return;
      if (!isTrackedRequestValid(ctx, { requireSubmissionMatch: true })) return;
      setBannerError(formatApiErrorZh(err, '提交审核失败'));
    } finally {
      endTrackedRequest(ctx);
    }
  };

  const handleUploadEvidence = async (payload: {
    imageBase64: string;
    caption: string;
    category: string;
    sourceNote: string;
    boundFieldPath: string;
    filenameHint: string;
  }): Promise<boolean> => {
    if (!session?.csrfToken || !selectedSubmission || activeBusyTokensRef.current.size) return false;
    if (isDirty) {
      setBannerError({ message: '请先保存当前草稿后再上传证据图，避免未保存修改被覆盖' });
      return false;
    }
    const targetSubId = selectedSubmission.id;
    const ctx = beginTrackedRequest({ trackBusy: true, submissionId: targetSubId });
    setBannerError(null);
    try {
      setBannerInfo(null);
      const saved = await uploadEvidence(
        session.csrfToken,
        targetSubId,
        {
          ...payload,
          expectedVersion: selectedSubmission.version,
          autoAttach: true,
        },
        ctx.signal,
      );
      if (!isTrackedRequestValid(ctx, { requireSubmissionMatch: true })) return false;
      ++queueSeqRef.current;
      await executeSelectSubmission(targetSubId, {
        id: targetSubId, version: saved.submissionVersion, assetId: saved.assetId, deleted: false,
      });
      return isTrackedRequestValid(ctx, { requireSubmissionMatch: true });
    } catch (err) {
      if (err instanceof DOMException && err.name === 'AbortError') return false;
      if (!isTrackedRequestValid(ctx, { requireSubmissionMatch: true })) return false;
      setBannerError(formatApiErrorZh(err, '上传证据图片失败'));
      return false;
    } finally {
      endTrackedRequest(ctx);
    }
  };

  const handleDeleteEvidence = async (assetId: string) => {
    if (!session?.csrfToken || !selectedSubmission) return;
    if (isDirty) {
      setBannerError({ message: '请先保存当前草稿后再移除证据图' });
      return;
    }
    const targetSubId = selectedSubmission.id;
    const ctx = beginTrackedRequest({ trackBusy: true, submissionId: targetSubId });
    setBannerError(null);
    try {
      setBannerInfo(null);
      const removed = await deleteEvidence(
        session.csrfToken,
        targetSubId,
        assetId,
        selectedSubmission.version,
        ctx.signal,
      );
      if (!isTrackedRequestValid(ctx, { requireSubmissionMatch: true })) return;
      ++queueSeqRef.current;
      await executeSelectSubmission(targetSubId, {
        id: targetSubId, version: removed.submissionVersion, assetId: removed.assetId, deleted: true,
      });
    } catch (err) {
      if (err instanceof DOMException && err.name === 'AbortError') return;
      if (!isTrackedRequestValid(ctx, { requireSubmissionMatch: true })) return;
      setBannerError(formatApiErrorZh(err, '移除证据图片失败'));
    } finally {
      endTrackedRequest(ctx);
    }
  };

  const handleReview = async (action: 'approve_human' | 'request_changes' | 'reject', reason: string): Promise<boolean> => {
    if (!session?.csrfToken || !selectedSubmission || activeBusyTokensRef.current.size) return false;
    const targetSubId = selectedSubmission.id;
    const ctx = beginTrackedRequest({ trackBusy: true, submissionId: targetSubId });
    setBannerError(null);
    setBannerInfo(null);
    try {
      const updated = await reviewSubmission(
        session.csrfToken,
        targetSubId,
        {
          action,
          reason,
          expectedVersion: selectedSubmission.version,
          expectedCandidateSha256: selectedSubmission.frozenCandidateJsonSha256,
        },
        ctx.signal,
      );
      if (!isTrackedRequestValid(ctx, { requireSubmissionMatch: true, requiredRole: 'admin' })) return false;
      applyDetail(updated, true);
      selectedSubmissionIdRef.current = updated.id;
      replaceDraftCar(structuredClone(updated.carPayload));
      setIsDirty(false);
      setPendingSwitchAction(null);
      setEditorInstanceKey((k) => k + 1);
      setBannerInfo(`审核操作已完成，当前状态：${PLAIN_STATUS_LABELS[updated.status]}`);
      await refreshAfterWrite(ctx.signal, () => isTrackedRequestValid(ctx,
        { requiredRole: 'admin', requireSubmissionMatch: true }), updated, '审核操作已完成');
      return true;
    } catch (err) {
      if (err instanceof DOMException && err.name === 'AbortError') return false;
      if (!isTrackedRequestValid(ctx, { requireSubmissionMatch: true, requiredRole: 'admin' })) return false;
      if (err instanceof WorkbenchApiError && err.code === 'STALE_CONFLICT') {
        // The server invalidated this revision. Let the reviewer retain their
        // notes until they explicitly load the replacement.
        setPendingSwitchAction({
          label: '重新读取已变化的原单',
          run: () => void executeSelectSubmission(targetSubId),
        });
      }
      setBannerError(formatApiErrorZh(err, '审核操作失败'));
      return false;
    } finally {
      endTrackedRequest(ctx);
    }
  };

  const handleExport = async () => {
    if (!session?.csrfToken || session.user?.role !== 'admin' || !selectedSubmission ||
        selectedSubmission.status !== 'human_approved_low_risk_ready' || pendingExportId === selectedSubmission.id ||
        activeBusyTokensRef.current.size || !canReadSubmission(revisions.current.get(selectedSubmission.id), selectedSubmission)) return;
    const targetSubId = selectedSubmission.id;
    const ctx = beginTrackedRequest({ trackBusy: true, submissionId: targetSubId });
    const current = () => isTrackedRequestValid(ctx, { requireSubmissionMatch: true, requiredRole: 'admin' });
    setBannerError(null);
    setBannerInfo(null);
    try {
      const res = await exportSubmission(
        session.csrfToken,
        targetSubId,
        selectedSubmission.version,
        ctx.signal,
      );
      if (!current()) return;
      const confirmed = confirmExport(selectedSubmission, res, session.user);
      if (!confirmed) {
        setPendingExportId(targetSubId);
        return;
      }
      applyDetail(confirmed.submission, true);
      setPendingExportId(prev => prev === targetSubId ? null : prev);
      setLastExport(confirmed.receipt);
      setBannerInfo(confirmed.receipt.synthetic ? '已导出演练包，禁止用于正式发布。' : '候选包已导出，主站尚未更新。');
      const queueSeq = queueSeqRef.current;
      try {
        const q = await fetchQueueWithFilters(queuePage, ctx.signal);
        if (!current() || queueSeq !== queueSeqRef.current) return;
        applyQueue(q, confirmed.submission);
      } catch {
        if (current() && queueSeq === queueSeqRef.current)
          setBannerError({ message: '已导出，但列表暂时无法刷新。请稍后刷新列表，无需重新导出。' });
      }
    } catch (err) {
      if (!current()) return;
      setPendingExportId(targetSubId);
      setBannerError(err instanceof WorkbenchApiError && err.code !== 'WRITE_UNCONFIRMED' ? formatApiErrorZh(err)
        : { message: '暂时无法确认导出结果，请先读取原单。' });
    } finally {
      endTrackedRequest(ctx);
    }
  };

  const handleImportAiCandidates = async (rawBundleJson: string): Promise<boolean> => {
    if (!session?.csrfToken || !selectedSubmission) return false;
    const targetSubId = selectedSubmission.id;
    const ctx = beginTrackedRequest({ trackBusy: true, submissionId: targetSubId });
    setAiPanelError(null);
    try {
      const imported = await importAiCandidates(session.csrfToken, targetSubId, rawBundleJson, ctx.signal);
      if (!isTrackedRequestValid(ctx, { requireSubmissionMatch: true })) return false;
      // Invalidate any earlier in-flight GET /ai-candidates, render imported batch immediately,
      // and trigger a version-guarded full refresh so pre-existing historical batches & mismatch warnings are never missed.
      const refreshSeq = ++aiCandidatesReqSeqRef.current;
      setAiCandidates((prev) => {
        const rest = (prev?.batches ?? []).filter((b) => b.batchId !== imported.batch.batchId);
        const batches = [imported.batch, ...rest];
        return {
          submissionId: imported.submissionId,
          targetCarId: imported.targetCarId,
          activeBaseCommit: imported.activeBaseCommit,
          baseCommitMismatch: batches.some((b) => b.baseCommitMismatch),
          batches,
        };
      });
      setAiPanelExpanded(true);
      setBannerInfo(
        imported.baseCommitMismatch
          ? `已导入 AI 候选包（${imported.batch.itemCount} 条），注意：候选包基线与当前工作台基线不一致`
          : `已导入 AI 候选包（${imported.batch.itemCount} 条），请逐条人工核对原文后按需采纳`,
      );
      void fetchAiCandidates(targetSubId, ctx.signal).then(
        (freshList) => {
          if (
            refreshSeq !== aiCandidatesReqSeqRef.current ||
            !isTrackedRequestValid(ctx, { requireSubmissionMatch: true })
          ) {
            return;
          }
          setAiCandidates(freshList);
          if (freshList.batches.length > 0) {
            setAiPanelExpanded(true);
          }
        },
        () => {
          if (
            refreshSeq !== aiCandidatesReqSeqRef.current ||
            !isTrackedRequestValid(ctx, { requireSubmissionMatch: true })
          ) {
            return;
          }
          setAiPanelError({
            message: '新批次已导入，但刷新完整历史批次列表失败，可稍后重新打开草稿查看历史批次。',
          });
        },
      );
      return true;
    } catch (err) {
      if (err instanceof DOMException && err.name === 'AbortError') return false;
      if (!isTrackedRequestValid(ctx, { requireSubmissionMatch: true })) return false;
      setAiPanelError(formatApiErrorZh(err, '导入 AI 候选包失败'));
      return false;
    } finally {
      endTrackedRequest(ctx);
    }
  };

  const applyDisposedItemUpdate = useCallback((updatedItem: AiCandidateItem) => {
    aiCandidatesReqSeqRef.current += 1;
    setAiCandidates((prev) => {
      if (!prev) return prev;
      return {
        ...prev,
        batches: prev.batches.map((b) =>
          b.batchId !== updatedItem.batchId
            ? b
            : {
                ...b,
                items: b.items.map((it) => (it.itemPk === updatedItem.itemPk ? updatedItem : it)),
              },
        ),
      };
    });
  }, []);

  const handleAdoptAiCandidateToForm = async (item: AiCandidateItem, note: string) => {
    const startDraft = draftCarRef.current ?? draftCar;
    if (!session?.csrfToken || !selectedSubmission || !startDraft) return;
    if (!canAdoptCandidateToForm(item)) {
      setAiPanelError({ message: '该条候选不满足一键回填条件，请对照原文手工填写或标记忽略' });
      return;
    }
    const fieldKey = item.target.fieldKey;
    const initialFieldValue = readAdoptableFieldValue(startDraft, fieldKey);
    const targetSubId = selectedSubmission.id;
    const ctx = beginTrackedRequest({ trackBusy: true, submissionId: targetSubId });
    lockAdoptingField(fieldKey);
    setAiPanelError(null);
    try {
      const res = await disposeAiCandidate(
        session.csrfToken,
        targetSubId,
        item.itemPk,
        { disposition: 'adopted_to_form', note },
        ctx.signal,
      );
      if (!isTrackedRequestValid(ctx, { requireSubmissionMatch: true })) return;

      // Merge ONLY the single target field onto the latest draft via functional update; preserve concurrent human edits.
      const latestDraft = draftCarRef.current;
      const hasFieldConflict =
        latestDraft !== null &&
        !Object.is(readAdoptableFieldValue(latestDraft, fieldKey), initialFieldValue);
      const previewApplied = !hasFieldConflict && latestDraft ? applyAiCandidateToDraft(latestDraft, item) : null;
      if (!hasFieldConflict && previewApplied) {
        draftCarRef.current = previewApplied.nextDraft;
      }
      setDraftCar((prev) => {
        if (!prev) return prev;
        if (!Object.is(readAdoptableFieldValue(prev, fieldKey), initialFieldValue)) {
          return prev;
        }
        const applied = applyAiCandidateToDraft(prev, item);
        return applied ? applied.nextDraft : prev;
      });
      setIsDirty(true);
      applyDisposedItemUpdate(res.item);
      if (hasFieldConflict) {
        setAiPanelError({
          message: `采纳冲突已保留人工修改：等待期间「${formatFieldPathZh(fieldKey)}」已被手工修改，表单已保留你当前的输入值，未用 AI 建议覆盖。`,
        });
      } else {
        setBannerInfo(
          previewApplied?.hint ??
            `已将 AI 建议填入「${formatFieldPathZh(fieldKey)}」并标为未保存，请核对后手动保存草稿`,
        );
      }
    } catch (err) {
      if (err instanceof DOMException && err.name === 'AbortError') return;
      if (!isTrackedRequestValid(ctx, { requireSubmissionMatch: true })) return;
      setAiPanelError(formatApiErrorZh(err, '记录采纳处置失败'));
    } finally {
      unlockAdoptingField(fieldKey, ctx.reqEpoch);
      endTrackedRequest(ctx);
    }
  };

  const handleDisposeAiCandidate = async (
    item: AiCandidateItem,
    disposition: 'ignored' | 'manual_filled',
    note: string,
  ) => {
    if (!session?.csrfToken || !selectedSubmission) return;
    const targetSubId = selectedSubmission.id;
    const ctx = beginTrackedRequest({ trackBusy: true, submissionId: targetSubId });
    setAiPanelError(null);
    try {
      const res = await disposeAiCandidate(
        session.csrfToken,
        targetSubId,
        item.itemPk,
        { disposition, note },
        ctx.signal,
      );
      if (!isTrackedRequestValid(ctx, { requireSubmissionMatch: true })) return;
      applyDisposedItemUpdate(res.item);
      setBannerInfo(
        disposition === 'manual_filled'
          ? '已标记该条 AI 建议为「已人工直填」'
          : '已忽略该条 AI 建议',
      );
    } catch (err) {
      if (err instanceof DOMException && err.name === 'AbortError') return;
      if (!isTrackedRequestValid(ctx, { requireSubmissionMatch: true })) return;
      setAiPanelError(formatApiErrorZh(err, '记录人工处置失败'));
    } finally {
      endTrackedRequest(ctx);
    }
  };

  const handleOpenGlobalAudit = async () => {
    if (session?.user?.role !== 'admin') return;
    setActiveTab('global-audit');
    const ctx = beginTrackedRequest({ trackBusy: true });
    setBannerError(null);
    try {
      const res = await fetchAuditHistory(undefined, ctx.signal);
      if (!isTrackedRequestValid(ctx, { requiredRole: 'admin' })) return;
      setGlobalAuditEvents(res.events);
      setAuditVerification(res.chainVerification);
    } catch (err) {
      if (err instanceof DOMException && err.name === 'AbortError') return;
      if (!isTrackedRequestValid(ctx, { requiredRole: 'admin' })) return;
      setBannerError(formatApiErrorZh(err, '加载全局审核历史失败'));
    } finally {
      endTrackedRequest(ctx);
    }
  };

  const diffGroupNames = useMemo(() => {
    const changes = selectedSubmission?.diff?.changes ?? [];
    return Array.from(new Set(changes.map((c) => classifyDiffGroup(c.path, c.code))));
  }, [selectedSubmission]);

  const allGroupsChecked =
    diffGroupNames.length > 0 && diffGroupNames.every((name) => Boolean(checkedDiffGroups[name]));

  const currentUser = session?.authenticated ? session.user : null;
  // Only mask stale "ready" labels. Never promote a list entry to a receipt
  // or feed this display state into revision checks.
  function displayExportState<T extends SubmissionSummary>(item: T) {
    return pendingExportId === item.id && item.status === 'human_approved_low_risk_ready'
      ? { ...item, status: 'exporting_manual_pr' as const } : item;
  }
  const awaitingEvidence = pendingEvidence?.id === selectedSubmission?.id ? pendingEvidence : null;
  const isDraftEditable =
    editorMode !== 'existing_sub' ||
    (selectedSubmission !== null &&
      currentUser !== null &&
      EDITABLE_STATUS_SET.has(selectedSubmission.status) &&
      (selectedSubmission.authorId === currentUser.userId ||
        selectedSubmission.participantUserIds.includes(currentUser.userId)));

  return (
    <div className="workbench min-h-screen flex flex-col bg-[var(--bg-canvas)] text-[var(--text-primary)]">
      <SessionBar
        health={health}
        session={session}
        busy={busy}
        onLogin={(uid) => void handleLogin(uid)}
        onLogout={() => void handleLogout()}
        onToggleKillSwitch={(enabled) => void handleToggleKillSwitch(enabled)}
        onBackToCatalog={() => runWithUnsavedGuard('返回主站目录', onBackToCatalog)}
      />

      <main className="flex-1 max-w-[1360px] w-full mx-auto px-4 sm:px-6 py-5 space-y-4">
        {healthError && (
          <div role="alert" className="text-xs text-[var(--text-secondary)]">
            工作台健康检查失败，暂时无法确认写入开关状态。
            <button type="button" disabled={busy} className="min-h-11 px-2 font-semibold text-[var(--accent)]"
              onClick={() => void refreshHealth(beginTrackedRequest({ trackBusy: false }).signal)}>
              重新读取开关状态
            </button>
          </div>
        )}
        {bannerError && (
          <div
            role="alert"
            className={(pendingSwitchAction || awaitingEvidence ? '' : 'sticky top-0 z-20 ') +
              'flex items-start gap-2 max-h-[34dvh] overflow-y-auto p-3 rounded-[2px] bg-[#FEF2F2] border border-[#FCA5A5] text-xs font-medium text-[#7F1D1D]'}
          >
            <div className="min-w-0 flex-1 space-y-1 break-words">
              <div>{bannerError.message}</div>
              {bannerError.technicalCode && (
                <details className="text-[11px] font-normal text-[#991B1B]">
                  <summary className="cursor-pointer select-none">查看排障错误码</summary>
                  <div className="font-mono-num mt-0.5">
                    [{bannerError.technicalCode}] {bannerError.rawMessage ?? ''}
                  </div>
                </details>
              )}
            </div>
            <button type="button" className="min-h-11 min-w-11 shrink-0 font-semibold cursor-pointer"
              aria-label="收起错误提示" onClick={() => setBannerError(null)}>收起</button>
          </div>
        )}
        {bannerInfo && (
          <div
            data-testid="wb-banner-info"
            role="status"
            className="p-3 rounded-[2px] bg-[#F0FDF4] border border-[#86EFAC] text-xs font-medium text-[#14532D]"
          >
            {bannerInfo}
          </div>
        )}
        {pendingSwitchAction && (
          <div
            data-testid="wb-unsaved-switch-guard"
            role="alert"
            className="sticky top-0 z-20 max-h-[34dvh] overflow-y-auto p-3 rounded-[2px] bg-[#FFFBEB] border border-[#F59E0B] text-xs text-[#78350F] flex flex-wrap items-center justify-between gap-2"
          >
            <span className="font-semibold">
              还有未保存的输入。确认放弃并执行「{pendingSwitchAction.label}」吗？
            </span>
            <div className="flex items-center gap-2">
              <button
                type="button"
                data-testid="wb-cancel-switch-btn"
                onClick={() => setPendingSwitchAction(null)}
                className="min-h-[32px] px-3 rounded-[2px] border border-[#D97706] bg-white text-[#78350F] font-semibold cursor-pointer"
              >
                继续编辑当前草稿
              </button>
              <button
                type="button"
                data-testid="wb-confirm-switch-btn"
                disabled={busy}
                onClick={() => {
                  if (activeBusyTokensRef.current.size) return;
                  const act = pendingSwitchAction;
                  setPendingSwitchAction(null);
                  act.run();
                }}
                className="min-h-[32px] px-3 rounded-[2px] bg-[#B45309] text-white font-semibold cursor-pointer"
              >
                放弃未保存修改并切换
              </button>
            </div>
          </div>
        )}

        {!currentUser ? (
          session?.localTokenAuthEnabled && (session.localTokenAccounts?.length ?? 0) > 0 ? (
            <div
              data-testid="wb-local-token-login-card"
              className="bg-[var(--bg-surface)] border border-[var(--border-default)] rounded-[4px] p-6 space-y-4 max-w-xl mx-auto"
            >
              <div className="space-y-1">
                <h2 className="text-base font-bold text-[var(--text-primary)]">本机一次性令牌登录</h2>
                <p className="text-xs text-[var(--text-secondary)] leading-relaxed">
                  仅限本机访问使用。启动脚本打印的一次性登录口令仅能使用一次，登录后自动作废并清空输入框，不会保存在浏览器本地存储中；如需切换账号或重新登录，请重启本地工作台获取新口令。
                </p>
              </div>
              {session.localTokenConsumed && (
                <div
                  data-testid="wb-local-token-consumed-notice"
                  role="status"
                  className="p-3 rounded-[2px] bg-[#FFFBEB] border border-[#F59E0B] text-xs text-[#78350F] leading-relaxed"
                >
                  本次启动生成的一次性令牌已使用并立即作废（无法重复登录）。如需切换另一枚本机账号或重新登录，请重启本地启动脚本获取新令牌。
                </div>
              )}
              <form
                onSubmit={(e) => {
                  e.preventDefault();
                  void handleLocalTokenLogin();
                }}
                className="space-y-3"
              >
                <div className="space-y-1">
                  <label
                    htmlFor="wb-local-token-account"
                    className="block text-xs font-semibold text-[var(--text-primary)]"
                  >
                    本机账号（保留双人防自审规则）
                  </label>
                  <select
                    id="wb-local-token-account"
                    aria-label="选择本机工作台账号"
                    data-testid="wb-local-token-account-select"
                    value={localTokenUserId || session.localTokenAccounts?.[0]?.userId || ''}
                    disabled={busy || Boolean(session.localTokenConsumed)}
                    onChange={(e) => setLocalTokenUserId(e.target.value)}
                    className="w-full min-h-[38px] px-2.5 rounded-[2px] border border-[var(--border-default)] bg-[var(--bg-canvas)] text-xs text-[var(--text-primary)]"
                  >
                    {(session.localTokenAccounts ?? []).map((acc) => (
                      <option key={acc.userId} value={acc.userId}>
                        {acc.displayName}（{formatRoleLabel(acc.role)}）
                      </option>
                    ))}
                  </select>
                </div>

                <div className="space-y-1">
                  <label
                    htmlFor="wb-local-token-input"
                    className="block text-xs font-semibold text-[var(--text-primary)]"
                  >
                    本机一次性随机令牌
                  </label>
                  <input
                    id="wb-local-token-input"
                    type="password"
                    autoComplete="off"
                    spellCheck={false}
                    aria-label="本机一次性登录令牌"
                    data-testid="wb-local-token-input"
                    value={localTokenInput}
                    disabled={busy || Boolean(session.localTokenConsumed)}
                    placeholder="粘贴启动终端打印的一次性随机令牌"
                    onChange={(e) => setLocalTokenInput(e.target.value)}
                    className="w-full min-h-[38px] px-2.5 rounded-[2px] border border-[var(--border-default)] bg-[var(--bg-canvas)] text-xs font-mono-num text-[var(--text-primary)]"
                  />
                </div>

                <div className="flex items-center justify-between gap-3 pt-1">
                  <span className="text-[11px] text-[var(--text-muted)]">
                    本机登录会话受浏览器安全会话机制保护，退出或关闭后失效。
                  </span>
                  <button
                    type="button"
                    data-testid="wb-local-token-submit-btn"
                    disabled={busy || Boolean(session.localTokenConsumed) || !localTokenInput.trim()}
                    onClick={() => void handleLocalTokenLogin()}
                    className="min-h-[38px] px-4 rounded-[2px] bg-[var(--accent)] hover:bg-[#1E40AF] text-white text-xs font-semibold cursor-pointer disabled:opacity-50"
                  >
                    {busy ? '登录中…' : '使用一次性令牌登录'}
                  </button>
                </div>
              </form>
            </div>
          ) : (
            <div className="bg-[var(--bg-surface)] border border-[var(--border-default)] rounded-[4px] p-8 text-center space-y-2 max-w-xl mx-auto">
              <h2 className="text-base font-bold text-[var(--text-primary)]">请先登录本地工作台账号</h2>
              <p className="text-xs text-[var(--text-secondary)] leading-relaxed">
                所有草稿、私有证据预览、待审核队列与审核历史均需要登录后查看与操作。
              </p>
            </div>
          )
        ) : (
          <>
            <div className="space-y-3 rounded-[4px] border border-[var(--border-default)] bg-[var(--bg-surface)] p-3">
              <div className="flex flex-wrap items-center gap-2">
                <button
                  type="button"
                  onClick={() => setActiveTab('workspace')}
                  className={`min-h-[36px] px-3 rounded-[2px] text-xs font-semibold cursor-pointer ${
                    activeTab === 'workspace'
                      ? 'bg-[#111418] text-white'
                      : 'border border-[var(--border-default)] bg-[var(--bg-canvas)] text-[var(--text-primary)]'
                  }`}
                >
                  编辑与审核队列
                </button>
                {currentUser.role === 'admin' && (
                  <button
                    type="button"
                    disabled={busy}
                    onClick={() => void handleOpenGlobalAudit()}
                    className={`min-h-[36px] px-3 rounded-[2px] text-xs font-semibold cursor-pointer ${
                      activeTab === 'global-audit'
                        ? 'bg-[#111418] text-white'
                        : 'border border-[var(--border-default)] bg-[var(--bg-canvas)] text-[var(--text-primary)]'
                    }`}
                  >
                    全局审核历史
                  </button>
                )}
              </div>

              <fieldset disabled={busy} className="grid min-w-0 grid-cols-2 items-start gap-2 border-t border-[var(--border-subtle)] pt-3 sm:grid-cols-4 [&>details]:col-span-full [&>details]:border-t [&>details]:border-[var(--border-subtle)] lg:[&>details]:col-span-1 lg:[&>details[open]]:col-span-full">
                <CarPicker cars={catalogCars} priorities={priorities} onPick={(id) => handleStartEditCar(id)} />
                {catalog?.versionMappings && session?.csrfToken && (
                  <VersionPanel key={sessionEpoch + '-' + currentUser.userId + '-' + catalog.baseCommit}
                    busy={busy} onLoad={(car) => handleStartEditCar(car.id, car)}
                    catalog={catalog} admin={currentUser.role === 'admin'} csrf={session.csrfToken} update={setCatalog} />
                )}
                {catalog?.versionsByCar && session?.csrfToken && (
                  <ReportPanel key={sessionEpoch + '-' + currentUser.userId + '-' + catalog.baseCommit}
                    catalog={catalog} admin={currentUser.role === 'admin'} csrf={session.csrfToken} />
                )}
                <button
                  type="button"
                  onClick={handleStartNewCar}
                  className="order-first h-full min-h-11 px-1 rounded-[2px] border border-[var(--border-default)] bg-[var(--bg-subtle)] text-[13px] font-semibold cursor-pointer"
                >
                  <span className="text-balance">+ 新增待核验车型提案</span>
                </button>
              </fieldset>
            </div>

            {activeTab === 'global-audit' && currentUser.role === 'admin' && (
              <AuditHistoryTimeline
                events={globalAuditEvents}
                verification={auditVerification}
                title="全局审核历史"
              />
            )}
              <div className={activeTab === 'global-audit' ? 'hidden' : 'grid grid-cols-1 lg:grid-cols-12 gap-4 items-start'}>
                <fieldset disabled={busy} className="min-w-0 lg:col-span-4">
                  <ReviewQueue
                    cars={[...catalogCars, ...proposedCars]}
                    items={pendingExportId ? queue.map(displayExportState) : queue}
                    total={queueTotal}
                    page={queuePage}
                    pageSize={QUEUE_PAGE_SIZE}
                    role={currentUser.role}
                    selectedId={selectedSubmission?.id ?? null}
                    statusFilter={statusFilter}
                    riskFilter={riskFilter}
                    carIdFilter={carIdFilter}
                    onStatusFilterChange={(next) => {
                      setStatusFilter(next);
                      setQueuePage(1);
                    }}
                    onRiskFilterChange={(next) => {
                      setRiskFilter(next);
                      setQueuePage(1);
                    }}
                    onCarIdFilterChange={(next) => {
                      setCarIdFilter(next);
                      setQueuePage(1);
                    }}
                    onPageChange={(nextPage) => setQueuePage(nextPage)}
                    onSelect={(id) => void handleSelectSubmission(id)}
                    onRefresh={() => void loadBootstrap()}
                  />
                </fieldset>

                <div ref={editorPanel} tabIndex={-1} role="region" aria-label="车型编辑区" className="lg:col-span-8 space-y-4">
                  {awaitingEvidence && (
                    <div role="alert" className="sticky top-0 z-20 bg-white p-3 text-sm">
                      图片已{awaitingEvidence.deleted ? '移除' : '上传'}，暂时读不到最新内容。请重新读取原单，无需重复操作。
                      <button type="button" disabled={busy} className="min-h-11 px-2 font-semibold text-[var(--accent)]"
                         onClick={() => void executeSelectSubmission(awaitingEvidence.id, awaitingEvidence)}>重新读取图片变更</button>
                    </div>
                  )}
                  {draftCar ? (
                    <fieldset disabled={!!awaitingEvidence || (busy && adoptingFieldKeys.size === 0)}
                      className="min-w-0 space-y-4">
                      <div
                        className={
                          aiPanelExpanded
                            ? 'grid grid-cols-1 xl:grid-cols-12 gap-4 items-start'
                            : 'space-y-3'
                        }
                      >
                        <div className={aiPanelExpanded ? 'xl:col-span-7' : ''}>
                          {((editorMode === 'new_edit' && hasVersions) ||
                            (editorMode === 'existing_sub' && boundVersion)) &&
                            <p className="bg-white p-3 text-sm">原车资料仅供对照。单版本候选只取新增关键词和改动的价格数值，不沿用原车数据。</p>}
                          {editorMode === 'new_edit' && hasVersions && (
                            <label className="block p-3 text-sm bg-white">本次修订适用版本（仅供审核，暂停整车导出）
                              <select className="mt-1 min-h-11 w-full border text-base" value={scope.versionId}
                                disabled={busy} onChange={e => setScope({ ...scope, versionId: e.target.value })}>
                                <option value="">请选择一个版本</option>
                                {catalog?.versionsByCar[draftCar.id]?.map(v =>
                                  <option key={v.versionId} value={v.versionId}>{versionLabel(v)}</option>)}
                              </select>
                            </label>
                          )}
                          {editorMode === 'existing_sub' && boundVersion && (
                            <p className="break-all bg-white p-3 text-sm">适用版本 · {activeVersion ? versionLabel(activeVersion)
                              : '映射已更新，请核对原申请'} · 暂停整车导出</p>
                          )}
                          {editorMode === 'existing_sub' && selectedSubmission && catalog && hasVersions &&
                            selectedSubmission.baseCommit === catalog.baseCommit &&
                            selectedSubmission.authorId === currentUser.userId &&
                            (['draft', 'validation_failed', 'stale_conflict'].includes(selectedSubmission.status) ||
                              (selectedSubmission.status === 'changes_requested' && !boundVersion && !selectedSubmission.mappingRevision)) &&
                            (!activeVersion ||
                              catalog.versionsByCar[draftCar.id].length > 1) && (
                            <form key={selectedSubmission.id + selectedSubmission.version} className="min-w-0 bg-white p-3 text-sm"
                              onSubmit={event => {
                                event.preventDefault();
                                void handleRebind(String(new FormData(event.currentTarget).get('target') ?? ''));
                              }}>
                              {!activeVersion && <p className="mb-2">原目标已变化，请先核对草稿和来源，选择适用版本后重新送审。</p>}
                              <label>重新绑定草稿 · {carTitle(draftCar)}
                                <select name="target" required defaultValue="" disabled={busy || isDirty}
                                  className="block min-h-11 w-full min-w-0 border text-base">
                                  <option value="">选择目标版本</option>
                                  {catalog.versionsByCar[draftCar.id].map(v => <option key={v.versionId} value={v.versionId}
                                    disabled={selectedSubmission.mappingRevision === catalog.mappingRevisions[draftCar.id] &&
                                      selectedSubmission.versionId === v.versionId}>{versionLabel(v)}</option>)}
                                </select>
                              </label>
                              <button type="submit" className="min-h-11 px-2 font-semibold text-[var(--accent)]"
                                disabled={busy || isDirty}>确认重新绑定</button>
                              {isDirty && <span>仅可重绑已保存的内容，请先保留未保存的输入。</span>}
                            </form>
                          )}
                          {catalog && session?.csrfToken && currentUser.role === 'admin' && selectedSubmission?.versionId &&
                            activeVersion && activeVersion.origin !== 'public' && !!selectedSubmission.mappingRevision &&
                            selectedSubmission.status === 'human_approved_blocked_v1_paused' &&
                            selectedSubmission.riskClass === 'low_risk_ready' ? (
                            <DownloadVersion key={selectedSubmission.id} catalog={catalog} csrf={session.csrfToken} scope={{ carId: selectedSubmission.targetCarId,
                              submissionId: selectedSubmission.id, versionId: selectedSubmission.versionId,
                              mappingRevision: selectedSubmission.mappingRevision, baseCommit: selectedSubmission.baseCommit }} />
                          ) : null}
                          {isDraftEditable && editorMode !== 'new_car' && !boundVersion &&
                            (!selectedSubmission || selectedSubmission.baseCommit === catalog?.baseCommit) &&
                            <PriorityNote topic={priorities.get(draftCar.id)} />}
                          <CarDraftEditor
                            admin={currentUser.role === 'admin'}
                            key={editorInstanceKey}
                            kind={
                              editorMode === 'new_car'
                                ? 'new_car'
                                : selectedSubmission?.kind ?? 'edit_car'
                            }
                            car={draftCar}
                            title={draftTitle}
                            summaryNote={draftNote}
                            readOnly={!isDraftEditable}
                            busy={busy}
                            isDirty={isDirty}
                            onInputIssue={(issue) => setIncompleteEditor(issue ? editorInstanceKey : null)}
                            lockedFieldKeys={adoptingFieldKeys}
                            onChangeTitle={(v) => {
                              setDraftTitle(v);
                              setIsDirty(true);
                            }}
                            onChangeSummaryNote={(v) => {
                              setDraftNote(v);
                              setIsDirty(true);
                            }}
                            onChangeCar={(nextCar) => {
                              replaceDraftCar(nextCar);
                              setIsDirty(true);
                            }}
                            onSaveDraft={() => void handleSaveDraft()}
                            onSubmitForReview={() => void handleSubmitDraft()}
                            canSubmit={
                              editorMode === 'existing_sub' &&
                              selectedSubmission !== null &&
                              (selectedSubmission.status === 'draft' ||
                                selectedSubmission.status === 'changes_requested' ||
                                selectedSubmission.status === 'validation_failed')
                            }
                            isNewDraft={editorMode !== 'existing_sub'}
                          />
                        </div>

                        <div className={aiPanelExpanded ? 'xl:col-span-5' : ''}>
                          <AiCandidatePanel
                            key={`ai-${selectedSubmission?.id ?? editorMode}-${sessionEpoch}`}
                            submissionId={editorMode === 'existing_sub' ? (selectedSubmission?.id ?? null) : null}
                            batches={aiCandidates?.batches ?? []}
                            baseCommitMismatch={aiCandidates?.baseCommitMismatch ?? false}
                            editable={isDraftEditable && editorMode === 'existing_sub'}
                            busy={busy}
                            serverError={aiPanelError?.message ?? null}
                            serverErrorTechnicalCode={aiPanelError?.technicalCode ?? null}
                            expanded={aiPanelExpanded}
                            onExpandedChange={setAiPanelExpanded}
                            onImport={handleImportAiCandidates}
                            onAdoptToForm={handleAdoptAiCandidateToForm}
                            onDispose={handleDisposeAiCandidate}
                            hasConflictingCurtainTag={hasConflictingStandardCurtainTag(draftCar)}
                            onRemoveConflictingCurtainTag={() => {
                              replaceDraftCar(removeConflictingStandardCurtainTag(draftCar));
                              setIsDirty(true);
                              setBannerInfo('已从本地草稿移除冲突的「标配侧气帘」标签，请核对后手动保存草稿');
                            }}
                          />
                        </div>
                      </div>

                      <EvidencePanel
                        key={`ev-${selectedSubmission?.id ?? editorMode}-${sessionEpoch}-${evidenceEditorKey}-${isDraftEditable}`}
                        submissionId={selectedSubmission?.id ?? null}
                        assets={selectedSubmission?.evidenceAssets ?? []}
                        editable={isDraftEditable && editorMode === 'existing_sub'}
                        hasUnsavedChanges={isDirty}
                        onInputChange={setHasEvidenceInput}
                        busy={busy || !!pendingSwitchAction}
                        onUpload={handleUploadEvidence}
                        onDelete={handleDeleteEvidence}
                      />

                      {selectedSubmission && (
                        <>
                          {selectedSubmission.status === 'submitted' && (
                            <div className="flex flex-wrap items-center gap-2 text-sm">
                              {selectedSubmission.assignedReviewerId && <span>审核中，暂不可撤回</span>}
                              {!selectedSubmission.assignedReviewerId && selectedSubmission.authorId === currentUser.userId &&
                                <button disabled={busy} className="min-h-11 px-3 text-[var(--accent)]"
                                  onClick={() => void handleSubmitDraft('withdraw')}>撤回修改</button>}
                              {!selectedSubmission.assignedReviewerId && currentUser.role === 'admin' &&
                                !selectedSubmission.participantUserIds.includes(currentUser.userId) &&
                                selectedSubmission.authorId !== currentUser.userId &&
                                <button disabled={busy} className="min-h-11 px-3 text-[var(--accent)]"
                                  onClick={() => void handleSubmitDraft('open-review')}>开始审核</button>}
                              {selectedSubmission.assignedReviewerId === currentUser.userId &&
                                <button disabled={busy} className="min-h-11 px-3 text-[var(--accent)]"
                                  onClick={() => void handleSubmitDraft('release-review')}>释放审核</button>}
                            </div>
                          )}
                          <StructuredDiffView
                            submission={displayExportState(selectedSubmission)}
                            checkedGroups={checkedDiffGroups}
                            showVerificationCheckboxes={
                              currentUser.role === 'admin' && selectedSubmission.status === 'submitted'
                            }
                            onToggleGroupChecked={(group) =>
                              setCheckedDiffGroups((prev) => ({ ...prev, [group]: !prev[group] }))
                            }
                          />

                          <ReviewActionPanel
                            key={editorInstanceKey}
                            submission={selectedSubmission}
                            currentUser={currentUser}
                            allGroupsChecked={allGroupsChecked}
                            onInputChange={setHasReviewInput}
                            busy={busy}
                            lastExport={lastExport}
                            onCheckExport={pendingExportId === selectedSubmission.id || selectedSubmission.status === 'exporting_manual_pr'
                              ? () => handleSelectSubmission(selectedSubmission.id) : undefined}
                            onReview={handleReview}
                            onExport={handleExport}
                          />

                          <AuditHistoryTimeline
                            events={selectedSubmission.reviewHistory}
                            verification={null}
                            title="本提交审核历史"
                          />
                        </>
                      )}
                    </fieldset>
                  ) : (
                    <div className="bg-[var(--bg-surface)] border border-[var(--border-default)] rounded-[4px] p-10 text-center text-xs text-[var(--text-secondary)]">
                      请从左侧提交列表选择一条记录查看修改对照与审核，或在上方选择车型新建编辑草稿。
                    </div>
                  )}
                </div>
              </div>
          </>
        )}
      </main>
    </div>
  );
}

export default WorkbenchApp;
