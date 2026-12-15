import { useCallback, useEffect, useMemo, useRef, useState } from 'react';
import type { CarModel } from '../types/car';
import {
  WorkbenchApiError,
  createSubmission,
  deleteEvidence,
  disposeAiCandidate,
  exportSubmission,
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
  reviewSubmission,
  submitDraft,
  toggleKillSwitch,
  updateDraft,
  uploadEvidence,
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
  resetStateOnSessionChange,
  shouldAcceptAsyncResponse,
  type WorkbenchTab,
} from './stateHelpers';
import {
  EDITABLE_STATUS_SET,
  type AiCandidateItem,
  type AiCandidateListResponse,
  type AuditChainVerification,
  type CarDraftModel,
  type ExportResult,
  type ReviewEventRecord,
  type SubmissionDetail,
  type SubmissionSummary,
  type WorkbenchHealth,
  type WorkbenchRole,
  type WorkbenchSessionState,
} from './types';

const QUEUE_PAGE_SIZE = 20;

interface WorkbenchAppProps {
  onBackToCatalog: () => void;
}

export function WorkbenchApp({ onBackToCatalog }: WorkbenchAppProps) {
  const [health, setHealth] = useState<WorkbenchHealth | null>(null);
  const [healthError, setHealthError] = useState(false);
  const [session, setSession] = useState<WorkbenchSessionState | null>(null);
  const [catalogCars, setCatalogCars] = useState<CarModel[]>([]);

  // P2-5: Queue filters & pagination state
  const [queue, setQueue] = useState<SubmissionSummary[]>([]);
  const [queueTotal, setQueueTotal] = useState(0);
  const [queuePage, setQueuePage] = useState(1);
  const [statusFilter, setStatusFilter] = useState('');
  const [riskFilter, setRiskFilter] = useState('');
  const [carIdFilter, setCarIdFilter] = useState('');

  const [selectedSubmission, setSelectedSubmission] = useState<SubmissionDetail | null>(null);
  const [activeTab, setActiveTab] = useState<WorkbenchTab>('workspace');

  // Editor working state + P2-4 dirty tracking
  const [editorMode, setEditorMode] = useState<'existing_sub' | 'new_edit' | 'new_car'>('existing_sub');
  const [draftCar, setDraftCar] = useState<CarDraftModel | null>(null);
  const [draftTitle, setDraftTitle] = useState('');
  const [draftNote, setDraftNote] = useState('');
  const [isDirty, setIsDirty] = useState(false);
  const [editorInstanceKey, setEditorInstanceKey] = useState(0);
  const [checkedDiffGroups, setCheckedDiffGroups] = useState<Record<string, boolean>>({});
  const [lastExport, setLastExport] = useState<ExportResult | null>(null);

  // Global audit state
  const [globalAuditEvents, setGlobalAuditEvents] = useState<ReviewEventRecord[]>([]);
  const [auditVerification, setAuditVerification] = useState<AuditChainVerification | null>(null);

  // Stage 08 read-only AI candidates state (collapsed by default when empty)
  const [aiCandidates, setAiCandidates] = useState<AiCandidateListResponse | null>(null);
  const [aiPanelExpanded, setAiPanelExpanded] = useState(false);
  const [aiPanelError, setAiPanelError] = useState<string | null>(null);
  const [adoptingFieldKeys, setAdoptingFieldKeys] = useState<ReadonlySet<string>>(() => new Set());

  const [busy, setBusy] = useState(false);
  const [bannerError, setBannerError] = useState<string | null>(null);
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
  const currentUserIdRef = useRef<string | null>(null);
  const currentRoleRef = useRef<WorkbenchRole | null>(null);
  const selectedSubmissionIdRef = useRef<string | null>(null);
  const abortControllerRef = useRef<AbortController | null>(null);
  const requestSeqRef = useRef(0);
  const selectSeqRef = useRef(0);
  const bootstrapSeqRef = useRef(0);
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
    const reqUserId = currentUserIdRef.current;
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
        currentRole: currentRoleRef.current,
        requiredRole: opts?.requiredRole,
        requestUserId: opts?.checkUserId === false ? undefined : ctx.reqUserId,
        currentUserId: opts?.checkUserId === false ? undefined : currentUserIdRef.current,
        expectedSubmissionId: opts?.requireSubmissionMatch ? ctx.reqSubId : undefined,
        currentSubmissionId: opts?.requireSubmissionMatch ? selectedSubmissionIdRef.current : undefined,
        requestSeq: opts?.requestSeq,
        latestSeq: opts?.latestSeq,
      });
    },
    [],
  );

  const applySessionCleanup = useCallback(() => {
    setSession(null);
    setCatalogCars([]);
    setStatusFilter('');
    setRiskFilter('');
    setCarIdFilter('');
    setEditorMode('existing_sub');
    setBannerInfo(null);
    setBannerError(null);
    setLocalTokenInput('');
    sessionEpochRef.current += 1;
    setSessionEpoch(sessionEpochRef.current);
    currentUserIdRef.current = null;
    currentRoleRef.current = null;
    selectedSubmissionIdRef.current = null;
    activeBusyTokensRef.current.clear();
    setBusy(false);
    setPendingSwitchAction(null);
    abortControllerRef.current?.abort();
    abortControllerRef.current = new AbortController();
    const clean = resetStateOnSessionChange();
    setActiveTab(clean.activeTab);
    setQueue(clean.queue);
    setQueueTotal(clean.queueTotal);
    setQueuePage(1);
    setSelectedSubmission(clean.selectedSubmission);
    replaceDraftCar(clean.draftCar);
    setDraftTitle(clean.draftTitle);
    setDraftNote(clean.draftNote);
    setIsDirty(clean.isDirty);
    setCheckedDiffGroups(clean.checkedDiffGroups);
    setLastExport(clean.lastExport);
    setGlobalAuditEvents(clean.globalAuditEvents);
    setAuditVerification(clean.auditVerification);
    aiCandidatesReqSeqRef.current += 1;
    clearAdoptingFields();
    setAiCandidates(null);
    setAiPanelExpanded(false);
    setAiPanelError(null);
    setEditorInstanceKey((k) => k + 1);
  }, [clearAdoptingFields, replaceDraftCar]);

  const runWithUnsavedGuard = useCallback(
    (label: string, action: () => void) => {
      if (isDirty) {
        setPendingSwitchAction({ label, run: action });
        return;
      }
      setPendingSwitchAction(null);
      action();
    },
    [isDirty],
  );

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

  const loadBootstrap = useCallback(async (resetQueue = false) => {
    const bootSeq = ++bootstrapSeqRef.current;
    const ctx = beginTrackedRequest({ trackBusy: false });
    const isCurrent = () => ctx.reqEpoch === sessionEpochRef.current && bootSeq === bootstrapSeqRef.current;
    // A slow or failed health check must never delay the server's session decision.
    void fetchHealth(ctx.signal).then(
      (nextHealth) => {
        if (!isCurrent()) return;
        setHealth(nextHealth);
        setHealthError(false);
      },
      () => {
        if (!isCurrent() || ctx.signal.aborted) return;
        setHealth(null);
        setHealthError(true);
      },
    );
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
        currentUserIdRef.current = s.user.userId;
        currentRoleRef.current = s.user.role;
        setSession(s);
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
            currentRole: currentRoleRef.current,
            requestUserId: expectedUid,
            currentUserId: currentUserIdRef.current,
            requestSeq: bootSeq,
            latestSeq: bootstrapSeqRef.current,
          })
        ) {
          return;
        }
        setCatalogCars(cat.cars);
        setQueue(q.items);
        setQueueTotal(q.total);
      } else {
        if (currentUserIdRef.current !== null) applySessionCleanup();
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
      if (ctx.reqEpoch !== sessionEpochRef.current || bootSeq !== bootstrapSeqRef.current) return;
      setBannerError(err instanceof Error ? err.message : '无法连接本地工作台后端服务');
    }
  }, [applySessionCleanup, beginTrackedRequest, fetchQueueWithFilters, queuePage]);

  useEffect(() => {
    // Resetting filters during logout must not start another request with the old cookie.
    if (sessionEpochRef.current === 0 || currentUserIdRef.current !== null) void loadBootstrap();
  }, [loadBootstrap]);

  const executeSelectSubmission = useCallback(
    async (id: string) => {
      const selSeq = ++selectSeqRef.current;
      const ctx = beginTrackedRequest({ trackBusy: true, submissionId: id });
      setBannerError(null);
      setLastExport(null);
      try {
        const detail = await getSubmission(id, ctx.signal);
        if (
          !isTrackedRequestValid(ctx, {
            requestSeq: selSeq,
            latestSeq: selectSeqRef.current,
          })
        ) {
          return;
        }
        selectedSubmissionIdRef.current = detail.id;
        setSelectedSubmission(detail);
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
        setBannerError(err instanceof Error ? err.message : '加载提交详情失败');
      } finally {
        endTrackedRequest(ctx);
      }
    },
    [beginTrackedRequest, clearAdoptingFields, endTrackedRequest, isTrackedRequestValid, replaceDraftCar],
  );

  const handleSelectSubmission = useCallback(
    (id: string) => {
      if (selectedSubmissionIdRef.current === id && editorMode === 'existing_sub') {
        void executeSelectSubmission(id);
        return;
      }
      runWithUnsavedGuard(`切换到提交单 ${id}`, () => {
        void executeSelectSubmission(id);
      });
    },
    [editorMode, executeSelectSubmission, runWithUnsavedGuard],
  );

  const handleLogin = async (userId: string) => {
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
      currentUserIdRef.current = nextSession.user?.userId ?? null;
      currentRoleRef.current = nextSession.user?.role ?? null;
      setSession(nextSession);
      await loadBootstrap(true);
      if (ctx.reqEpoch !== sessionEpochRef.current) {
        return;
      }
      setBannerInfo(`已切换为 ${nextSession.user?.displayName}`);
    } catch (err) {
      if (ctx.reqEpoch !== sessionEpochRef.current) return;
      setBannerError(err instanceof Error ? err.message : '登录失败');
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
      setBannerError('未检测到可用的本机账号，请确认后端已启用 --local-token-mode');
      return;
    }
    if (!tokenValue) {
      setBannerError('请输入启动终端打印的本机一次性登录令牌');
      return;
    }
    setBannerError(null);
    setBannerInfo(null);
    const prevUnauthSession = session;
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
      currentUserIdRef.current = nextSession.user?.userId ?? null;
      currentRoleRef.current = nextSession.user?.role ?? null;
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
      setBannerError(
        err instanceof WorkbenchApiError
          ? `[${err.code}] ${err.message}`
          : err instanceof Error
            ? err.message
            : '本机令牌登录失败',
      );
    } finally {
      endTrackedRequest(ctx);
    }
  };

  const handleLogout = async () => {
    if (!session?.csrfToken) return;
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
      setBannerError(err instanceof Error ? err.message : '登出失败');
    } finally {
      endTrackedRequest(ctx);
    }
  };

  const handleToggleKillSwitch = async (enabled: boolean) => {
    if (!session?.csrfToken) return;
    const ctx = beginTrackedRequest({ trackBusy: true });
    setBannerError(null);
    try {
      await toggleKillSwitch(
        session.csrfToken,
        enabled,
        enabled ? '管理员手动开启本地工作台写入' : '管理员手动闭锁工作台写入',
        ctx.signal,
      );
      if (!isTrackedRequestValid(ctx, { requiredRole: 'admin' })) return;
      await loadBootstrap();
      if (!isTrackedRequestValid(ctx, { requiredRole: 'admin' })) return;
      setBannerInfo(enabled ? '工作台写操作开关已开启' : '工作台写操作开关已闭锁（只读）');
    } catch (err) {
      if (err instanceof DOMException && err.name === 'AbortError') return;
      if (!isTrackedRequestValid(ctx, { requiredRole: 'admin' })) return;
      setBannerError(err instanceof Error ? err.message : '切换开关失败');
    } finally {
      endTrackedRequest(ctx);
    }
  };

  const handleStartEditCar = (carId: string) => {
    const found = catalogCars.find((c) => c.id === carId);
    if (!found) return;
    runWithUnsavedGuard(`新建既有车型草稿（${found.brand} ${found.model}）`, () => {
      selectedSubmissionIdRef.current = null;
      setSelectedSubmission(null);
      setEditorMode('new_edit');
      replaceDraftCar(structuredClone(found));
      setDraftTitle(`修订 ${found.brand} ${found.model} 资料`);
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

  const handleSaveDraft = async () => {
    if (!session?.csrfToken || !draftCar) return;
    const { car: materialized, missingFields } = materializeDraftToCarModel(draftCar);
    if (!materialized) {
      setBannerError(`请补齐必填项后再保存草稿：${missingFields.join('；')}`);
      return;
    }
    const isExisting = editorMode === 'existing_sub' && selectedSubmission !== null;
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
            title: draftTitle,
            summaryNote: draftNote,
            carPayload: materialized,
          },
          ctx.signal,
        );
        infoMsg = `草稿已创建（${savedDetail.id}）`;
      }
      if (!isTrackedRequestValid(ctx, { requireSubmissionMatch: isExisting })) {
        return;
      }
      selectedSubmissionIdRef.current = savedDetail.id;
      setSelectedSubmission(savedDetail);
      setEditorMode('existing_sub');
      replaceDraftCar(structuredClone(savedDetail.carPayload));
      setIsDirty(false);
      setPendingSwitchAction(null);
      setEditorInstanceKey((k) => k + 1);
      setBannerInfo(infoMsg);

      const q = await fetchQueueWithFilters(queuePage, ctx.signal);
      if (!isTrackedRequestValid(ctx)) return;
      setQueue(q.items);
      setQueueTotal(q.total);
    } catch (err) {
      if (err instanceof DOMException && err.name === 'AbortError') return;
      if (!isTrackedRequestValid(ctx, { requireSubmissionMatch: isExisting })) return;
      setBannerError(err instanceof WorkbenchApiError ? `[${err.code}] ${err.message}` : '保存草稿失败');
    } finally {
      endTrackedRequest(ctx);
    }
  };

  const handleSubmitDraft = async () => {
    if (!session?.csrfToken || !selectedSubmission) return;
    if (isDirty) {
      setBannerError('存在未保存草稿改动，请先保存草稿后再提交人工审核');
      return;
    }
    const targetSubId = selectedSubmission.id;
    const ctx = beginTrackedRequest({ trackBusy: true, submissionId: targetSubId });
    setBannerError(null);
    setBannerInfo(null);
    try {
      const submitted = await submitDraft(
        session.csrfToken,
        targetSubId,
        selectedSubmission.version,
        ctx.signal,
      );
      if (!isTrackedRequestValid(ctx, { requireSubmissionMatch: true })) return;
      selectedSubmissionIdRef.current = submitted.id;
      setSelectedSubmission(submitted);
      replaceDraftCar(structuredClone(submitted.carPayload));
      setIsDirty(false);
      setCheckedDiffGroups({});
      setEditorInstanceKey((k) => k + 1);
      setBannerInfo(
        submitted.status === 'submitted'
          ? '已提交人工审核并冻结全量快照（已由后端 catalog_guard.py + validate_cars.py 校验）'
          : '提交未通过数据校验，请根据错误提示修正后重新提交',
      );
      const q = await fetchQueueWithFilters(queuePage, ctx.signal);
      if (!isTrackedRequestValid(ctx)) return;
      setQueue(q.items);
      setQueueTotal(q.total);
    } catch (err) {
      if (err instanceof DOMException && err.name === 'AbortError') return;
      if (!isTrackedRequestValid(ctx, { requireSubmissionMatch: true })) return;
      setBannerError(err instanceof WorkbenchApiError ? `[${err.code}] ${err.message}` : '提交审核失败');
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
  }) => {
    if (!session?.csrfToken || !selectedSubmission) return;
    if (isDirty) {
      setBannerError('请先保存当前草稿后再上传证据图，避免未保存修改被覆盖');
      return;
    }
    const targetSubId = selectedSubmission.id;
    const ctx = beginTrackedRequest({ trackBusy: true, submissionId: targetSubId });
    setBannerError(null);
    try {
      await uploadEvidence(
        session.csrfToken,
        targetSubId,
        {
          ...payload,
          expectedVersion: selectedSubmission.version,
          autoAttach: true,
        },
        ctx.signal,
      );
      if (!isTrackedRequestValid(ctx, { requireSubmissionMatch: true })) return;
      await executeSelectSubmission(targetSubId);
      if (!isTrackedRequestValid(ctx, { requireSubmissionMatch: true })) return;
      setBannerInfo('证据图已去 EXIF 重编码为 WebP 并存入私有暂存区');
    } catch (err) {
      if (err instanceof DOMException && err.name === 'AbortError') return;
      if (!isTrackedRequestValid(ctx, { requireSubmissionMatch: true })) return;
      setBannerError(err instanceof WorkbenchApiError ? `[${err.code}] ${err.message}` : '上传证据失败');
    } finally {
      endTrackedRequest(ctx);
    }
  };

  const handleDeleteEvidence = async (assetId: string) => {
    if (!session?.csrfToken || !selectedSubmission) return;
    if (isDirty) {
      setBannerError('请先保存当前草稿后再移除证据图');
      return;
    }
    const targetSubId = selectedSubmission.id;
    const ctx = beginTrackedRequest({ trackBusy: true, submissionId: targetSubId });
    setBannerError(null);
    try {
      await deleteEvidence(
        session.csrfToken,
        targetSubId,
        assetId,
        selectedSubmission.version,
        ctx.signal,
      );
      if (!isTrackedRequestValid(ctx, { requireSubmissionMatch: true })) return;
      await executeSelectSubmission(targetSubId);
    } catch (err) {
      if (err instanceof DOMException && err.name === 'AbortError') return;
      if (!isTrackedRequestValid(ctx, { requireSubmissionMatch: true })) return;
      setBannerError(err instanceof WorkbenchApiError ? `[${err.code}] ${err.message}` : '移除证据失败');
    } finally {
      endTrackedRequest(ctx);
    }
  };

  const handleReview = async (action: 'approve_human' | 'request_changes' | 'reject', reason: string) => {
    if (!session?.csrfToken || !selectedSubmission) return;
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
      if (!isTrackedRequestValid(ctx, { requireSubmissionMatch: true, requiredRole: 'admin' })) return;
      selectedSubmissionIdRef.current = updated.id;
      setSelectedSubmission(updated);
      replaceDraftCar(structuredClone(updated.carPayload));
      setIsDirty(false);
      setEditorInstanceKey((k) => k + 1);
      const q = await fetchQueueWithFilters(queuePage, ctx.signal);
      if (!isTrackedRequestValid(ctx, { requiredRole: 'admin' })) return;
      setQueue(q.items);
      setQueueTotal(q.total);
      setBannerInfo(`审核操作已完成，当前状态：${updated.status}`);
    } catch (err) {
      if (err instanceof DOMException && err.name === 'AbortError') return;
      if (!isTrackedRequestValid(ctx, { requireSubmissionMatch: true, requiredRole: 'admin' })) return;
      setBannerError(err instanceof WorkbenchApiError ? `[${err.code}] ${err.message}` : '审核操作失败');
      await executeSelectSubmission(targetSubId);
    } finally {
      endTrackedRequest(ctx);
    }
  };

  const handleExport = async () => {
    if (!session?.csrfToken || !selectedSubmission) return;
    const targetSubId = selectedSubmission.id;
    const ctx = beginTrackedRequest({ trackBusy: true, submissionId: targetSubId });
    setBannerError(null);
    setBannerInfo(null);
    try {
      const res = await exportSubmission(
        session.csrfToken,
        targetSubId,
        selectedSubmission.version,
        ctx.signal,
      );
      if (!isTrackedRequestValid(ctx, { requireSubmissionMatch: true, requiredRole: 'admin' })) return;
      setLastExport(res);
      selectedSubmissionIdRef.current = res.submission.id;
      setSelectedSubmission(res.submission);
      const q = await fetchQueueWithFilters(queuePage, ctx.signal);
      if (!isTrackedRequestValid(ctx, { requiredRole: 'admin' })) return;
      setQueue(q.items);
      setQueueTotal(q.total);
      setBannerInfo(`已导出受控纯数据候选包：${res.exportBundleName}`);
    } catch (err) {
      if (err instanceof DOMException && err.name === 'AbortError') return;
      if (!isTrackedRequestValid(ctx, { requireSubmissionMatch: true, requiredRole: 'admin' })) return;
      setBannerError(err instanceof WorkbenchApiError ? `[${err.code}] ${err.message}` : '导出失败');
      await executeSelectSubmission(targetSubId);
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
          setAiPanelError('新批次已导入，但刷新完整历史批次列表失败，可稍后重新打开草稿查看历史批次。');
        },
      );
      return true;
    } catch (err) {
      if (err instanceof DOMException && err.name === 'AbortError') return false;
      if (!isTrackedRequestValid(ctx, { requireSubmissionMatch: true })) return false;
      const msg =
        err instanceof WorkbenchApiError
          ? `[${err.code}${err.details?.reasonCode ? `:${String(err.details.reasonCode)}` : ''}] ${err.message}`
          : '导入 AI 候选包失败';
      setAiPanelError(msg);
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
      setAiPanelError('该条候选不满足一键回填条件，请对照原文手工填写或标记忽略');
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
        setAiPanelError(
          `采纳冲突已保留人工修改：等待期间目标字段 ${fieldKey} 已被手工修改，表单已保留你当前的输入值，未用 AI 候选覆盖。`,
        );
      } else {
        setBannerInfo(
          previewApplied?.hint ??
            `已将 AI 候选（${fieldKey}）填入草稿表单并标为未保存，请核对后手动保存草稿`,
        );
      }
    } catch (err) {
      if (err instanceof DOMException && err.name === 'AbortError') return;
      if (!isTrackedRequestValid(ctx, { requireSubmissionMatch: true })) return;
      setAiPanelError(err instanceof WorkbenchApiError ? `[${err.code}] ${err.message}` : '记录采纳处置失败');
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
          ? `已标记 ${item.itemId} 为「已人工直填」`
          : `已忽略 AI 候选 ${item.itemId}`,
      );
    } catch (err) {
      if (err instanceof DOMException && err.name === 'AbortError') return;
      if (!isTrackedRequestValid(ctx, { requireSubmissionMatch: true })) return;
      setAiPanelError(err instanceof WorkbenchApiError ? `[${err.code}] ${err.message}` : '记录人工处置失败');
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
      setBannerError(err instanceof WorkbenchApiError ? `[${err.code}] ${err.message}` : '加载全局审计失败');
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
  const isDraftEditable =
    editorMode !== 'existing_sub' ||
    (selectedSubmission !== null &&
      currentUser !== null &&
      EDITABLE_STATUS_SET.has(selectedSubmission.status) &&
      (selectedSubmission.authorId === currentUser.userId ||
        selectedSubmission.participantUserIds.includes(currentUser.userId)));

  return (
    <div className="min-h-screen flex flex-col bg-[var(--bg-canvas)] text-[var(--text-primary)]">
      <SessionBar
        health={health}
        session={session}
        busy={busy}
        onLogin={(uid) => void handleLogin(uid)}
        onLogout={() => void handleLogout()}
        onToggleKillSwitch={(enabled) => void handleToggleKillSwitch(enabled)}
        onBackToCatalog={onBackToCatalog}
      />

      <main className="flex-1 max-w-[1360px] w-full mx-auto px-4 sm:px-6 py-5 space-y-4">
        {healthError && (
          <div role="alert" className="text-xs text-[var(--text-secondary)]">
            工作台健康检查失败，暂时无法确认写入开关状态。
          </div>
        )}
        {bannerError && (
          <div
            role="alert"
            className="p-3 rounded-[2px] bg-[#FEF2F2] border border-[#FCA5A5] text-xs font-medium text-[#7F1D1D]"
          >
            {bannerError}
          </div>
        )}
        {bannerInfo && (
          <div
            data-testid="wb-banner-info"
            className="p-3 rounded-[2px] bg-[#F0FDF4] border border-[#86EFAC] text-xs font-medium text-[#14532D]"
          >
            {bannerInfo}
          </div>
        )}
        {pendingSwitchAction && (
          <div
            data-testid="wb-unsaved-switch-guard"
            role="alert"
            className="p-3 rounded-[2px] bg-[#FFFBEB] border border-[#F59E0B] text-xs text-[#78350F] flex flex-wrap items-center justify-between gap-2"
          >
            <span className="font-semibold">
              当前草稿存在未保存修改：确认放弃未保存改动并执行「{pendingSwitchAction.label}」吗？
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
                onClick={() => {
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
                  仅限本机回环地址使用。本机启动令牌仅限单次登录使用，登录后立即作废且自动清空输入框，绝不写入
                  localStorage 或 sessionStorage；如需切换账号或重新登录，请按 Ctrl+C 重启启动脚本获取新令牌。
                </p>
              </div>
              {session.localTokenConsumed && (
                <div
                  data-testid="wb-local-token-consumed-notice"
                  role="status"
                  className="p-3 rounded-[2px] bg-[#FFFBEB] border border-[#F59E0B] text-xs text-[#78350F] leading-relaxed"
                >
                  本次启动生成的一次性令牌已使用并立即作废（无法重复登录）。如需切换另一枚本机账号或重新登录，请按
                  Ctrl+C 停止并重启启动脚本获取新令牌。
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
                    本机账号（保留双人防自审红线）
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
                        {acc.displayName} ({acc.userId} · {acc.role === 'admin' ? '维护者/审核员' : '贡献者'})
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
                    会话 Cookie 受 HttpOnly、SameSite=Strict 与 CSRF Token 保护。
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
                所有草稿、私有证据预览、待审核队列与审核历史均受服务端会话认证、同源 Origin 与 CSRF Token 保护。
                本地演示账号仅在回环合成测试模式下可用。
              </p>
            </div>
          )
        ) : (
          <>
            <div className="flex flex-wrap items-center justify-between gap-2 bg-[var(--bg-surface)] border border-[var(--border-default)] rounded-[4px] p-3">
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
                    onClick={() => void handleOpenGlobalAudit()}
                    className={`min-h-[36px] px-3 rounded-[2px] text-xs font-semibold cursor-pointer ${
                      activeTab === 'global-audit'
                        ? 'bg-[#111418] text-white'
                        : 'border border-[var(--border-default)] bg-[var(--bg-canvas)] text-[var(--text-primary)]'
                    }`}
                  >
                    全局审核历史与哈希链验真
                  </button>
                )}
              </div>

              <div className="flex flex-wrap items-center gap-2">
                <select
                  aria-label="选择既有车型发起编辑"
                  defaultValue=""
                  onChange={(e) => {
                    if (e.target.value) {
                      handleStartEditCar(e.target.value);
                      e.target.value = '';
                    }
                  }}
                  className="min-h-[36px] px-2.5 rounded-[2px] border border-[var(--border-default)] bg-[var(--bg-surface)] text-xs"
                >
                  <option value="">+ 选择既有车型新建草稿…</option>
                  {catalogCars.map((c) => (
                    <option key={c.id} value={c.id}>
                      [{c.verificationStatus === 'community-verified' ? '已核验·高风险' : '待核验'}] {c.brand}{' '}
                      {c.model} ({c.id})
                    </option>
                  ))}
                </select>
                <button
                  type="button"
                  onClick={handleStartNewCar}
                  className="min-h-[36px] px-3 rounded-[2px] border border-[var(--border-strong)] bg-[var(--bg-surface)] hover:bg-[var(--bg-subtle)] text-xs font-medium cursor-pointer"
                >
                  + 新增待核验车型提案
                </button>
              </div>
            </div>

            {activeTab === 'global-audit' && currentUser.role === 'admin' ? (
              <AuditHistoryTimeline
                events={globalAuditEvents}
                verification={auditVerification}
                title="全局只读审核历史时间线（管理员视角）"
              />
            ) : (
              <div className="grid grid-cols-1 lg:grid-cols-12 gap-4 items-start">
                <div className="lg:col-span-4">
                  <ReviewQueue
                    items={queue}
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
                </div>

                <div className="lg:col-span-8 space-y-4">
                  {draftCar ? (
                    <>
                      <div
                        className={
                          aiPanelExpanded
                            ? 'grid grid-cols-1 xl:grid-cols-12 gap-4 items-start'
                            : 'space-y-3'
                        }
                      >
                        <div className={aiPanelExpanded ? 'xl:col-span-7' : ''}>
                          <CarDraftEditor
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
                            serverError={aiPanelError}
                            expanded={aiPanelExpanded}
                            onExpandedChange={setAiPanelExpanded}
                            onImport={handleImportAiCandidates}
                            onAdoptToForm={handleAdoptAiCandidateToForm}
                            onDispose={handleDisposeAiCandidate}
                            hasConflictingCurtainTag={hasConflictingStandardCurtainTag(draftCar)}
                            onRemoveConflictingCurtainTag={() => {
                              replaceDraftCar(removeConflictingStandardCurtainTag(draftCar));
                              setIsDirty(true);
                              setBannerInfo('已从本地草稿移除冲突的 standard-curtain-airbag 标签，请核对后手动保存草稿');
                            }}
                          />
                        </div>
                      </div>

                      <EvidencePanel
                        key={`ev-${selectedSubmission?.id ?? editorMode}-${sessionEpoch}`}
                        submissionId={selectedSubmission?.id ?? null}
                        assets={selectedSubmission?.evidenceAssets ?? []}
                        editable={isDraftEditable && editorMode === 'existing_sub'}
                        hasUnsavedChanges={isDirty}
                        busy={busy}
                        onUpload={handleUploadEvidence}
                        onDelete={handleDeleteEvidence}
                      />

                      {selectedSubmission && (
                        <>
                          <StructuredDiffView
                            submission={selectedSubmission}
                            checkedGroups={checkedDiffGroups}
                            showVerificationCheckboxes={
                              currentUser.role === 'admin' && selectedSubmission.status === 'submitted'
                            }
                            onToggleGroupChecked={(group) =>
                              setCheckedDiffGroups((prev) => ({ ...prev, [group]: !prev[group] }))
                            }
                          />

                          <ReviewActionPanel
                            key={`rev-${selectedSubmission.id}-${sessionEpoch}`}
                            submission={selectedSubmission}
                            currentUser={currentUser}
                            allGroupsChecked={allGroupsChecked}
                            busy={busy}
                            lastExport={lastExport}
                            onReview={handleReview}
                            onExport={handleExport}
                          />

                          <AuditHistoryTimeline
                            events={selectedSubmission.reviewHistory}
                            verification={null}
                            title="本提交只读审核历史"
                          />
                        </>
                      )}
                    </>
                  ) : (
                    <div className="bg-[var(--bg-surface)] border border-[var(--border-default)] rounded-[4px] p-10 text-center text-xs text-[var(--text-secondary)]">
                      请从左侧提交队列选择一条记录查看 Diff 与审核，或在上方选择车型新建编辑草稿。
                    </div>
                  )}
                </div>
              </div>
            )}
          </>
        )}
      </main>
    </div>
  );
}

export default WorkbenchApp;
