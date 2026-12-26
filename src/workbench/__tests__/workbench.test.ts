import { act, createElement, useState } from 'react';
import { renderToStaticMarkup } from 'react-dom/server';
import { describe, expect, it, vi } from 'vitest';
import { HeaderBar } from '../../components/HeaderBar';
import { SUBMISSION_FORM_URL } from '../../config/links';
import type { CarModel } from '../../types/car';
import { WorkbenchApp } from '../WorkbenchApp';
import {
  AiCandidatePanel,
  applyAiCandidateToDraft,
  canAdoptCandidateToForm,
} from '../components/AiCandidatePanel';
import { AuditHistoryTimeline } from '../components/AuditHistoryTimeline';
import { CarDraftEditor } from '../components/CarDraftEditor';
import { EvidencePanel } from '../components/EvidencePanel';
import { ReviewActionPanel } from '../components/ReviewActionPanel';
import { confirmExport } from '../exportReceipt';
import { ReviewQueue } from '../components/ReviewQueue';
import { SessionBar } from '../components/SessionBar';
import { StructuredDiffView } from '../components/StructuredDiffView';
import {
  classifyDiffGroup,
  createBlankNewCarDraft,
  formatDiffValue,
  formatDiffValueFull,
  hasConflictingStandardCurtainTag,
  isHighRiskDiffChange,
  materializeDraftToCarModel,
  removeConflictingStandardCurtainTag,
  validateCarDraftHints,
  validateReferenceUrlHint,
} from '../formHints';
import {
  computeQueuePagination,
  resetStateOnSessionChange,
  shouldAcceptAsyncResponse,
} from '../stateHelpers';
import type {
  AiCandidateBatch,
  AiCandidateItem,
  CarDraftModel,
  ExportResult,
  ReviewEventRecord,
  SubmissionDetail,
  SubmissionSummary,
  WorkbenchAccount,
} from '../types';
import { isWorkbenchFeatureEnabled, isWorkbenchRoute } from '../workbenchSwitch';
import { clearPendingWrites, WorkbenchApiError } from '../api';
import {
  formatApiErrorZh,
  formatActorWithRole,
  formatAuditActionZh,
  formatAuditReasonZh,
  formatAuditStatusFlowZh,
  formatBeijingTime,
  formatDiffCodeLabel,
  formatDiffValueZh,
  formatFieldPathZh,
  formatRiskClassLabel,
  formatRiskReasonZh,
} from '../zhLabels';
import {
  clickElement,
  FakeEvent,
  installFakeDom,
  setFileInput,
  setInputValue,
  setSelectValue,
} from './domTestHarness';

function makeSampleCar(overrides: Partial<CarModel> = {}): CarModel {
  return {
    id: 'synth-ui-car-2026',
    brand: '测试品牌',
    model: '测试车U1',
    code: 'UI-01',
    imageUrl: null,
    energyType: 'ev',
    bodyType: 'sedan',
    dataSourceType: 'community-untested',
    verificationStatus: 'unverified',
    price: { msrpMin: 12.5, msrpMax: 16.5, note: '参考价格' },
    safetyTags: [],
    keywords: ['UI-01'],
    crashTests: [],
    hardware: {
      airbags: {
        baseCount: 6,
        testedCount: 6,
        curtainStandard: false,
        curtainType: 'unknown',
        knee: false,
        center: false,
        rearSide: false,
      },
      seatbelts: {
        front: { type: '待核实', dlt: 'unknown' },
        rear: { type: '待核实', dlt: 'unknown' },
      },
      bodyStructure: {
        highStrengthSteelRatio: null,
        hotFormedSteelRatio: null,
        frontBumperMaterial: '待核实',
      },
      activeSafety: { aebStandard: false, l2Standard: false },
      batterySafety: null,
    },
    groupAdvice: {
      oneLiner: '待群友补充',
      consensusLevel: 'pending-review',
      recommendedTrim: '待核实',
      highlights: [],
      pitfalls: [],
    },
    referenceLinks: [],
    ...overrides,
  };
}

function makeSampleSubmission(overrides: Partial<SubmissionDetail> = {}): SubmissionDetail {
  return {
    id: 'sub_0123456789abcdef',
    kind: 'edit_car',
    submissionMode: 'standard',
    targetCarId: 'synth-ui-car-2026',
    title: '补充价格备注',
    summaryNote: '来自官方配置表',
    authorId: 'contrib_a',
    participantUserIds: ['contrib_a'],
    status: 'submitted',
    version: 2,
    baseCommit: '5802ddcfcb3d169017a32cffdfd0832d294cf108',
    riskClass: 'low_risk_ready',
    blockingCodes: [],
    changeCount: 1,
    humanApprovedBy: null,
    humanApprovedAt: null,
    lastReviewReason: null,
    exportBundleName: null,
    createdAt: '2026-12-14T00:00:00Z',
    updatedAt: '2026-12-14T00:05:00Z',
    carPayload: makeSampleCar(),
    baseCatalogJsonSha256: 'a'.repeat(64),
    baseCarSha256: 'b'.repeat(64),
    frozenUpdatedAt: '2026-12-14',
    frozenCandidateRawSha256: 'c'.repeat(64),
    frozenCandidateJsonSha256: 'd'.repeat(64),
    frozenImagesManifestSha256: 'e'.repeat(64),
    frozenDiffSha256: 'f'.repeat(64),
    diff: {
      changes: [
        {
          code: 'FIELD',
          target: 'synth-ui-car-2026',
          path: 'price.note',
          block: false,
          before: '旧备注',
          after: '新备注',
        },
      ],
      structuralDiffs: [],
      affectedCars: ['synth-ui-car-2026'],
      blockingCodes: [],
      safetyTouchedCars: [],
      clearedFields: {},
    },
    riskReasons: ['仅修改待核验非安全字段'],
    eligible03cScopes: [],
    validationErrors: [],
    validationWarnings: [],
    evidenceAssets: [],
    reviewHistory: [
      {
        seq: 1,
        eventId: 'evt_1234567890abcdef',
        submissionId: 'sub_0123456789abcdef',
        actorId: 'contrib_a',
        actorRole: 'contributor',
        action: 'submitted',
        fromStatus: 'draft',
        toStatus: 'submitted',
        reason: '补充价格备注',
        baseCommit: '5802ddcfcb3d169017a32cffdfd0832d294cf108',
        candidateJsonSha256: 'd'.repeat(64),
        diffSha256: 'f'.repeat(64),
        riskClass: 'low_risk_ready',
        submissionVersion: 2,
        metadata: {},
        createdAt: '2026-12-14T00:05:00Z',
        prevHash: '0'.repeat(64),
        eventHash: '9'.repeat(64),
      },
    ],
    ...overrides,
  };
}

describe('workbench default-off switch and route guard', () => {
  it('defaults to disabled when the build flag is absent', async () => {
    vi.stubEnv('VITE_WORKBENCH_ENABLED', undefined);
    try {
      vi.resetModules();
      const switches = await import('../workbenchSwitch');
      expect(switches.WORKBENCH_ENABLED).toBe(false);
      expect(switches.isWorkbenchFeatureEnabled()).toBe(false);
      expect(switches.isWorkbenchFeatureEnabled(undefined)).toBe(false);
    } finally {
      vi.unstubAllEnvs();
      vi.resetModules();
    }
  });

  it('accepts only explicit true overrides', () => {
    expect(isWorkbenchFeatureEnabled('')).toBe(false);
    expect(isWorkbenchFeatureEnabled('false')).toBe(false);
    expect(isWorkbenchFeatureEnabled('1')).toBe(false);
    expect(isWorkbenchFeatureEnabled('true')).toBe(true);
    expect(isWorkbenchFeatureEnabled(true)).toBe(true);
  });

  it('matches only /workbench paths', () => {
    expect(isWorkbenchRoute('/')).toBe(false);
    expect(isWorkbenchRoute('/cars')).toBe(false);
    expect(isWorkbenchRoute('/workbench')).toBe(true);
    expect(isWorkbenchRoute('/workbench/submissions')).toBe(true);
  });

  it('keeps HeaderBar clean when workbench is disabled and preserves Tencent survey link', () => {
    const htmlOff = renderToStaticMarkup(
      createElement(HeaderBar, {
        verifiedCount: 14,
        totalCount: 161,
        dates: { site: '2026-12-09', models: '2026-12-08' },
      }),
    );
    expect(htmlOff).not.toContain('open-workbench-btn');
    expect(htmlOff).toContain(SUBMISSION_FORM_URL);

    const htmlOn = renderToStaticMarkup(
      createElement(HeaderBar, {
        verifiedCount: 14,
        totalCount: 161,
        dates: { site: '2026-12-09', models: '2026-12-08' },
        onOpenWorkbench: () => {},
      }),
    );
    expect(htmlOn).toContain('open-workbench-btn');
    expect(htmlOn).toContain(SUBMISSION_FORM_URL);
  });
});

describe('workbench advisory form hints & diff helpers', () => {
  it('rejects non-HTTPS, credentials, IP literals, homepage, and sensitive params', () => {
    expect(validateReferenceUrlHint('https://www.example.com/specs/car-1')).toBeNull();
    expect(validateReferenceUrlHint('http://www.example.com/specs/car-1')).not.toBeNull();
    expect(validateReferenceUrlHint('javascript:alert(1)')).not.toBeNull();
    expect(validateReferenceUrlHint('data:text/html,hi')).not.toBeNull();
    expect(validateReferenceUrlHint('https://user:pw@www.example.com/specs/1')).not.toBeNull();
    expect(validateReferenceUrlHint('https://127.0.0.1/specs/1')).not.toBeNull();
    expect(validateReferenceUrlHint('https://localhost/specs/1')).not.toBeNull();
    expect(validateReferenceUrlHint('https://www.example.com/')).not.toBeNull();
    expect(validateReferenceUrlHint('https://www.example.com/specs/1?token=abc')).not.toBeNull();
  });

  it('flags invalid price range and new-car verification violations', () => {
    const bad = makeSampleCar({
      price: { msrpMin: 25, msrpMax: 15 },
      verifiedAt: '2026-12-14',
    });
    const hints = validateCarDraftHints(bad, 'new_car');
    expect(hints.some((h) => h.includes('指导价下限'))).toBe(true);
    expect(hints.some((h) => h.includes('核验日期'))).toBe(true);
  });

  it('classifies diff groups and highlights blocking/safety changes', () => {
    expect(classifyDiffGroup('price.note', 'FIELD')).toBe('价格与行情线索');
    expect(classifyDiffGroup('hardware.airbags.baseCount', 'SAFETY')).toBe('主被动安全硬件');
    expect(classifyDiffGroup('verificationStatus', 'VERIFICATION')).toBe('核验与署名（红线）');
    expect(formatDiffValue(undefined)).toBe('（缺失）');
    expect(
      isHighRiskDiffChange({ code: 'FIELD', target: 'c', path: 'price.note', block: false }),
    ).toBe(false);
    expect(
      isHighRiskDiffChange({ code: 'VERIFIED_FIELD', target: 'c', path: 'price.note', block: true }),
    ).toBe(true);
    expect(
      isHighRiskDiffChange({ code: 'SAFETY', target: 'c', path: 'hardware.airbags.note', block: false }),
    ).toBe(true);
  });
});

describe('导出回执与本机复核', () => {
  const user: WorkbenchAccount = { userId: 'reviewer_a', displayName: '审核员', role: 'admin', authProvider: 'local_token' };
  const before = makeSampleSubmission({
    status: 'human_approved_low_risk_ready', humanApprovedBy: user.userId, humanApprovedAt: '2026-12-14T00:06:00Z',
  });
  const name = 'candidate-pkg-20261214T000700Z-0a123456789b';
  function sample(synthetic = false): ExportResult {
    const event: ReviewEventRecord = {
      eventId: 'demo_export', seq: 3, action: 'exported_for_manual_pr', actorId: user.userId, actorRole: 'admin',
      fromStatus: 'exporting_manual_pr', toStatus: 'exported_for_manual_pr', submissionId: before.id,
      submissionVersion: before.version + 1, baseCommit: before.baseCommit, riskClass: 'low_risk_ready',
      reason: 'Exported sanitized candidate bundle ' + name, createdAt: '2026-12-14T00:07:00Z',
      candidateJsonSha256: before.frozenCandidateJsonSha256, diffSha256: before.frozenDiffSha256,
      metadata: { bundleName: name, syntheticDemoOnly: synthetic, cumulativeTouchedCars: 1 },
      prevHash: '1'.repeat(64), eventHash: '2'.repeat(64),
    };
    return {
      submission: { ...before, status: 'exported_for_manual_pr', version: before.version + 1,
        reviewHistory: [...before.reviewHistory, event], exportBundleName: name, updatedAt: event.createdAt },
      exportBundleName: name, exportPath: 'private-export-folder',
      ledgerSnapshot: { exportCount: 1, cumulativeTouchedCarCount: 1, maxCumulativeExportedCars: 8 },
      manualPrSummary: {
        schemaVersion: 2, syntheticDemoOnly: synthetic, baseCommit: before.baseCommit, updatedAt: before.frozenUpdatedAt,
        exportMode: synthetic ? 'synthetic-demo-only-do-not-merge' : 'manual-pr-candidate-only',
        targetCarIds: [before.targetCarId], candidateRawCatalogSha256: before.frozenCandidateRawSha256,
        candidateCanonicalCatalogSha256: before.frozenCandidateJsonSha256,
        gateChecks: { catalogGuard: 'PASS', validateCars: 'PASS' },
        diffSummary: { blockingCount: 0, totalChanges: 1, affectedCars: [before.targetCarId] },
        humanReview: { riskClass: 'low_risk_ready', reviewedAt: before.humanApprovedAt,
          identityVerificationMode: synthetic ? 'synthetic_demo_only' : 'local_token_account_separation',
          realIdentityTwoPersonVerified: false },
      },
    };
  }

  function panel(submission: SubmissionDetail, overrides: Partial<Parameters<typeof ReviewActionPanel>[0]> = {}) {
    return renderToStaticMarkup(createElement(ReviewActionPanel, {
      submission, currentUser: user, allGroupsChecked: true, busy: false, lastExport: null,
      onReview: async () => true, onExport: async () => {}, ...overrides,
    }));
  }

  it('仅保留与原单匹配的核对信息，保留已审资料，不显示私有路径或声称已核验真人', () => {
    const result = sample();
    result.submission = { ...result.submission, title: '不应替换' };
    const checked = confirmExport(before, result, user)!;
    expect(checked.submission.title).toBe(before.title);
    expect(JSON.stringify(checked)).not.toContain('private-export-folder');
    const html = panel(checked.submission, { lastExport: checked.receipt });
    expect(html).toContain(before.frozenCandidateRawSha256);
    expect(html).toContain('本批累计涉及 1 / 8');
    expect(html).toContain('发布进度需另行核对');
    expect(panel(before)).toContain('本机只核对了不同账号');
    expect(panel(before)).not.toContain('双人人工复核已通过');
    expect(panel(checked.submission, { lastExport: { ...checked.receipt, version: 8 } })).not.toContain('本批累计');
    expect(panel(checked.submission, { currentUser: { ...user, role: 'contributor' } })).not.toContain('SHA-256');
  });

  it('残缺、错单、越版、换基线、错摘要、混入其他车辆、非整数计数和审核身份矛盾均不确认', () => {
    const good = sample();
    for (const patch of [
      { id: 'other' }, { kind: 'new_car' }, { version: before.version }, { status: 'submitted' },
      { targetCarId: 'other' }, { baseCommit: 'b'.repeat(40) }, { frozenCandidateRawSha256: 'a'.repeat(64) },
      { exportBundleName: '../bad-path' }, { reviewHistory: [] }, { reviewHistory: [null] },
    ]) expect(confirmExport(before, { ...good, submission: { ...good.submission, ...patch } } as ExportResult, user)).toBeNull();
    for (const patch of [
      { candidateCanonicalCatalogSha256: 'a'.repeat(64) }, { targetCarIds: [before.targetCarId, 'extra'] },
      { baseCommit: null }, { diffSummary: {} }, { schemaVersion: true }, { syntheticDemoOnly: 1 },
      { humanReview: { ...(good.manualPrSummary.humanReview as object), realIdentityTwoPersonVerified: true } },
      { exportMode: 'synthetic-demo-only-do-not-merge' }, { gateChecks: { catalogGuard: 'PASS' } },
    ]) expect(confirmExport(before, { ...good, manualPrSummary: { ...good.manualPrSummary, ...patch } }, user)).toBeNull();
    expect(confirmExport(before, {} as ExportResult, user)).toBeNull();
    expect(confirmExport(before, good, { ...user, userId: 'other' })).toBeNull();
    for (const n of [NaN, Infinity, 0, 1.5, 9, true]) {
      const result = sample();
      result.ledgerSnapshot.cumulativeTouchedCarCount = n as number;
      expect(confirmExport(before, result, user)).toBeNull();
    }
  });

  it('演练包和重新打开的演练提交单持续显示禁用说明，不能误报为普通候选', () => {
    const demo = { ...user, authProvider: 'demo_local' };
    expect(confirmExport(before, sample(), demo)).toBeNull();
    const approved = confirmExport(before, sample(true), demo)!;
    expect(approved.receipt.synthetic).toBe(true);
    for (const lastExport of [null, approved.receipt]) {
      const html = panel(approved.submission, { lastExport });
      expect(html).toContain('仅供演练，禁止合入正式目录');
      expect(html).not.toContain('MANUAL_PR_SUMMARY');
    }
  });

  it('结果待核对时只提供重读，暂停重复导出', () => {
    const html = panel(before, { onCheckExport: () => {} });
    expect(html).toContain('重新读取导出状态');
    expect(html).not.toContain('wb-export-btn');
    const pending = panel({ ...before, status: 'exporting_manual_pr' }, { onCheckExport: () => {} });
    expect(pending).toContain('尚未确认导出完成');
    expect(pending).toContain('请保留运行目录和候选包，核对审计记录');
    expect(pending).toContain('重新读取导出状态');
    expect(pending).not.toContain('wb-export-btn');
  });

  it('审计链通过只证明记录完整，不能把尚待同步的导出事件当作完成回执', () => {
    const result = sample();
    const html = renderToStaticMarkup(createElement(AuditHistoryTimeline, {
      events: result.submission.reviewHistory.slice(-1),
      verification: { ok: true, eventCount: 3, latestSeq: 3, latestEventHash: 'a'.repeat(64), errors: [] },
    }));
    const display = html.split('<details')[0];
    expect(display).toContain('防篡改校验通过');
    expect(display).toContain('已记录导出操作');
    expect(display).toContain('请核对原单和候选包');
    expect(display).not.toContain('已导出');
    expect(html).toContain('exported_for_manual_pr');
    expect(html).toContain(result.exportBundleName);
  });
});

describe('workbench UI components rendering & safety invariants', () => {
  const reviewerA: WorkbenchAccount = {
    userId: 'reviewer_a',
    displayName: '审核员 A',
    role: 'admin',
    authProvider: 'demo_local',
  };

  it('renders fail-closed kill switch badge in SessionBar when disabled', () => {
    const html = renderToStaticMarkup(
      createElement(SessionBar, {
        health: {
          enabled: false,
          baseCommit: '5802ddcfcb3d169017a32cffdfd0832d294cf108',
          catalogVersion: '2.0.0',
          catalogUpdatedAt: '2026-12-08',
          carCount: 161,
          verifiedCount: 14,
          v1Policy: 'strict-unverified-non-safety-only',
        },
        session: { authenticated: true, user: reviewerA, accounts: [reviewerA] },
        busy: false,
        onLogin: () => {},
        onLogout: () => {},
        onToggleKillSwitch: () => {},
        onBackToCatalog: () => {},
      }),
    );
    expect(html).toContain('写操作开关：已闭锁（默认关闭）');
  });

  it('renders structured diff with BLOCK highlights and verification checkboxes', () => {
    const sub = makeSampleSubmission({
      riskClass: 'awaiting_03c',
      blockingCodes: ['VERIFIED_FIELD'],
      eligible03cScopes: ['verified-safety-correction'],
      riskReasons: ['命中高风险门禁'],
      diff: {
        changes: [
          {
            code: 'VERIFIED_FIELD',
            target: 'synth-verified-sedan-2026',
            path: 'hardware.airbags.note',
            block: true,
            before: '旧说明',
            after: '新说明',
          },
        ],
        structuralDiffs: [],
        affectedCars: ['synth-verified-sedan-2026'],
        blockingCodes: ['VERIFIED_FIELD'],
        safetyTouchedCars: ['synth-verified-sedan-2026'],
        clearedFields: {},
      },
    });
    const html = renderToStaticMarkup(
      createElement(StructuredDiffView, {
        submission: sub,
        checkedGroups: {},
        onToggleGroupChecked: () => {},
        showVerificationCheckboxes: true,
      }),
    );
    expect(html).toContain('BLOCK');
    expect(html).toContain('VERIFIED_FIELD');
    expect(html).toContain('人工内容复核不等于密码学签名放行');
    expect(html).toContain('我已逐项核对本组原始证据与修改前后值');
  });

  it('enforces anti-self-review UI guard and hard-blocks export for blocked statuses with zero unlock button', () => {
    const selfSub = makeSampleSubmission({
      participantUserIds: ['contrib_a', 'reviewer_a'],
    });
    const htmlSelf = renderToStaticMarkup(
      createElement(ReviewActionPanel, {
        submission: selfSub,
        currentUser: reviewerA,
        allGroupsChecked: true,
        busy: false,
        lastExport: null,
        onReview: async () => true,
        onExport: async () => {},
      }),
    );
    expect(htmlSelf).toContain('wb-self-review-guard');
    expect(htmlSelf).not.toContain('wb-approve-btn');

    const blockedSub = makeSampleSubmission({
      status: 'human_approved_blocked_v1_paused',
      riskClass: 'v1_paused',
      humanApprovedBy: 'reviewer_a',
    });
    const htmlBlocked = renderToStaticMarkup(
      createElement(ReviewActionPanel, {
        submission: blockedSub,
        currentUser: reviewerA,
        allGroupsChecked: true,
        busy: false,
        lastExport: null,
        onReview: async () => true,
        onExport: async () => {},
      }),
    );
    expect(htmlBlocked).toContain('wb-high-risk-hard-block');
    expect(htmlBlocked).not.toContain('wb-export-btn');

    const readySub = makeSampleSubmission({
      status: 'human_approved_low_risk_ready',
      riskClass: 'low_risk_ready',
      humanApprovedBy: 'reviewer_a',
    });
    const htmlReady = renderToStaticMarkup(
      createElement(ReviewActionPanel, {
        submission: readySub,
        currentUser: reviewerA,
        allGroupsChecked: true,
        busy: false,
        lastExport: null,
        onReview: async () => true,
        onExport: async () => {},
      }),
    );
    expect(htmlReady).toContain('wb-export-btn');
    expect(htmlReady).not.toContain('wb-high-risk-hard-block');
  });

  it('renders read-only audit timeline with hash chain verification badge', () => {
    const sub = makeSampleSubmission();
    const html = renderToStaticMarkup(
      createElement(AuditHistoryTimeline, {
        events: sub.reviewHistory,
        verification: {
          ok: true,
          eventCount: 1,
          latestSeq: 1,
          latestEventHash: '9'.repeat(64),
          errors: [],
        },
      }),
    );
    expect(html).toContain('wb-audit-timeline');
    expect(html).toContain('防篡改校验通过');
    expect(html).toContain('wb-audit-hash-details');
    expect(html).toContain(`eventHash: ${'9'.repeat(64)}`);
  });
});

// ── Round-1 Fix Regressions (P1-3, P1-7, P1-8, P2-4, P2-5) ────────────────────

describe('P1-3: role switch cleanup and delayed async response discard', () => {
  it('clears audit events, queue, detail, and resets activeTab on account switch/logout', () => {
    const cleaned = resetStateOnSessionChange();
    expect(cleaned.activeTab).toBe('workspace');
    expect(cleaned.globalAuditEvents).toEqual([]);
    expect(cleaned.auditVerification).toBeNull();
    expect(cleaned.queue).toEqual([]);
    expect(cleaned.queueTotal).toBe(0);
    expect(cleaned.selectedSubmission).toBeNull();
    expect(cleaned.draftCar).toBeNull();
    expect(cleaned.isDirty).toBe(false);
  });

  it('strictly discards delayed admin async responses after switching to contributor', () => {
    // Same epoch and admin role -> accepted
    expect(
      shouldAcceptAsyncResponse({
        requestEpoch: 2,
        currentEpoch: 2,
        currentRole: 'admin',
        requiredRole: 'admin',
      }),
    ).toBe(true);

    // Delayed response from previous admin epoch (epoch 2 arriving during epoch 3 contributor session) -> discarded!
    expect(
      shouldAcceptAsyncResponse({
        requestEpoch: 2,
        currentEpoch: 3,
        currentRole: 'contributor',
        requiredRole: 'admin',
      }),
    ).toBe(false);

    // Even if epochs matched, contributor role fails requiredRole='admin' -> discarded!
    expect(
      shouldAcceptAsyncResponse({
        requestEpoch: 3,
        currentEpoch: 3,
        currentRole: 'contributor',
        requiredRole: 'admin',
      }),
    ).toBe(false);
  });
});

describe('P1-7: new car form has no hardcoded ID and no groundless safety defaults', () => {
  it('allocates fresh identifiers without asking editors or inventing safety values', () => {
    const blank = createBlankNewCarDraft();
    expect(blank.id).toMatch(/^car-[a-f0-9]{32}$/);
    expect(blank.code).toMatch(/^SC-[A-F0-9]{12}$/);
    expect(createBlankNewCarDraft().id).not.toBe(blank.id);
    expect(blank.hardware.airbags.baseCount).toBeNull();
    expect(blank.hardware.airbags.testedCount).toBeNull();
    expect(blank.hardware.airbags.curtainStandard).toBeNull();
    expect(blank.hardware.airbags.knee).toBeNull();
    expect(blank.hardware.airbags.center).toBeNull();
    expect(blank.hardware.airbags.rearSide).toBeNull();
    expect(blank.hardware.activeSafety.aebStandard).toBeNull();
    expect(blank.hardware.activeSafety.l2Standard).toBeNull();

    const mat = materializeDraftToCarModel(blank);
    expect(mat.car).toBeNull();
    expect(mat.missingFields.length).toBeGreaterThanOrEqual(7);

    const html = renderToStaticMarkup(
      createElement(CarDraftEditor, {
        kind: 'new_car',
        car: blank,
        title: '新增待核验车型提案',
        summaryNote: '',
        readOnly: false,
        busy: false,
        isDirty: false,
        onChangeTitle: () => {},
        onChangeSummaryNote: () => {},
        onChangeCar: () => {},
        onSaveDraft: () => {},
        onSubmitForReview: () => {},
        canSubmit: false,
        isNewDraft: true,
      }),
    );
    expect(html).not.toContain('wb-new-car-id-input');
    expect(html).not.toContain('wb-car-code-input');
    expect(html).not.toContain(blank.id);
    expect(html).not.toContain(blank.code);
    expect(html).not.toContain('new-unverified-car-2027');
    expect(html).toContain('data-testid="wb-airbags-base-count"');
    expect(html).not.toContain('data-testid="wb-airbags-base-count" disabled="" value="6"');
    expect(html).toContain('value="" selected="">未核实 / 留空');
  });
});

describe('P1-8: full visibility of tail diffs in >220-char long arrays', () => {
  it('renders expandable full value exposing the very last item of a long array (>220 chars)', () => {
    const longPrefix = Array.from({ length: 18 }, (_, i) => `item-prefix-${String(i).padStart(2, '0')}-abcdef`);
    const beforeArr = [...longPrefix, 'OLD_TAIL_VALUE_001'];
    const afterArr = [...longPrefix, 'NEW_TAIL_SECRET_DIFF_999'];
    expect(formatDiffValueFull(afterArr).length).toBeGreaterThan(260);

    const sub = makeSampleSubmission({
      diff: {
        changes: [
          {
            code: 'FIELD',
            target: 'synth-ui-car-2026',
            path: 'keywords',
            block: false,
            before: beforeArr,
            after: afterArr,
          },
        ],
        structuralDiffs: [
          {
            kind: 'car_field',
            target: 'synth-ui-car-2026',
            path: ['keywords'],
            before: beforeArr,
            after: afterArr,
          },
        ],
        affectedCars: ['synth-ui-car-2026'],
        blockingCodes: [],
        safetyTouchedCars: [],
        clearedFields: {},
      },
    });

    const html = renderToStaticMarkup(
      createElement(StructuredDiffView, {
        submission: sub,
        checkedGroups: {},
        showVerificationCheckboxes: true,
        defaultExpandLongValues: true,
      }),
    );
    expect(html).toContain('wb-diff-full-details');
    expect(html).toContain('wb-diff-full-value');
    expect(html).toContain('wb-structural-diffs-section');
    expect(html).toContain('NEW_TAIL_SECRET_DIFF_999');
    expect(html).toContain('OLD_TAIL_VALUE_001');
  });
});

describe('P2-4: dirty draft prevents direct submit and evidence upload overwrite', () => {
  it('renders dirty warning and disables submit & evidence upload buttons when unsaved edits exist', () => {
    const car = makeSampleCar();
    const editorHtml = renderToStaticMarkup(
      createElement(CarDraftEditor, {
        kind: 'edit_car',
        car,
        title: 't',
        summaryNote: 'n',
        readOnly: false,
        busy: false,
        isDirty: true,
        onChangeTitle: () => {},
        onChangeSummaryNote: () => {},
        onChangeCar: () => {},
        onSaveDraft: () => {},
        onSubmitForReview: () => {},
        canSubmit: true,
        isNewDraft: false,
      }),
    );
    expect(editorHtml).toContain('wb-dirty-draft-banner');
    expect(editorHtml).toMatch(/disabled=""[^>]*data-testid="wb-submit-draft-btn"/);

    const evHtml = renderToStaticMarkup(
      createElement(EvidencePanel, {
        submissionId: 'sub_0123456789abcdef',
        assets: [],
        editable: true,
        hasUnsavedChanges: true,
        busy: false,
        onUpload: async () => true,
        onDelete: async () => {},
      }),
    );
    expect(evHtml).toContain('wb-evidence-dirty-lock');
    expect(evHtml).toMatch(/disabled=""[^>]*data-testid="wb-upload-evidence-btn"/);
  });
});

describe('P2-5: review queue pagination and combined risk/carId filters', () => {
  it('paginates 21 items cleanly so item #21 is reachable on page 2 and supports combined filters', () => {
    const allItems: SubmissionSummary[] = Array.from({ length: 21 }, (_, idx) => {
      const n = idx + 1;
      return {
        id: `sub_${String(n).padStart(16, '0')}`,
        kind: 'edit_car',
        submissionMode: 'standard',
        targetCarId: n === 21 ? 'target-car-21-2026' : `car-${n}-2026`,
        title: `提交单 #${n}`,
        summaryNote: '',
        authorId: 'contrib_a',
        participantUserIds: ['contrib_a'],
        status: 'submitted',
        version: 1,
        baseCommit: '5802ddcfcb3d169017a32cffdfd0832d294cf108',
        riskClass: n === 21 ? 'v1_paused' : 'low_risk_ready',
        blockingCodes: [],
        changeCount: 1,
        humanApprovedBy: null,
        humanApprovedAt: null,
        lastReviewReason: null,
        exportBundleName: null,
        createdAt: '2026-12-14T00:00:00Z',
        updatedAt: '2026-12-14T00:00:00Z',
      };
    });

    const p1Meta = computeQueuePagination(21, 1, 20);
    expect(p1Meta).toEqual({ totalPages: 2, currentPage: 1, hasPrev: false, hasNext: true });

    const htmlPage1 = renderToStaticMarkup(
      createElement(ReviewQueue, {
        items: allItems.slice(0, 20),
        total: 21,
        page: 1,
        pageSize: 20,
        role: 'admin',
        selectedId: null,
        statusFilter: 'submitted',
        riskFilter: '',
        carIdFilter: '',
        onStatusFilterChange: () => {},
        onRiskFilterChange: () => {},
        onCarIdFilterChange: () => {},
        onPageChange: () => {},
        onSelect: () => {},
        onRefresh: () => {},
      }),
    );
    expect(htmlPage1).toContain('第 1 / 2 页 · 共 21 条');
    expect(htmlPage1).toContain('wb-queue-risk-filter');
    expect(htmlPage1).toContain('value="exporting_manual_pr">导出待确认');
    expect(htmlPage1).toContain('wb-queue-carid-filter');
    expect(htmlPage1).toContain('提交单 #1');
    expect(htmlPage1).not.toContain('提交单 #21');

    const htmlPage2 = renderToStaticMarkup(
      createElement(ReviewQueue, {
        items: allItems.slice(20, 21),
        cars: [makeSampleCar({ id: 'target-car-21-2026', brand: '合成品牌', model: '示例车型' })],
        total: 21,
        page: 2,
        pageSize: 20,
        role: 'admin',
        selectedId: null,
        statusFilter: 'submitted',
        riskFilter: 'v1_paused',
        carIdFilter: 'target-car-21-2026',
        onStatusFilterChange: () => {},
        onRiskFilterChange: () => {},
        onCarIdFilterChange: () => {},
        onPageChange: () => {},
        onSelect: () => {},
        onRefresh: () => {},
      }),
    );
    expect(htmlPage2).toContain('第 2 / 2 页 · 共 21 条');
    expect(htmlPage2).toContain('提交单 #21');
    expect(htmlPage2).toContain('合成品牌 示例车型');
    expect(htmlPage2).not.toContain('target-car-21-2026');
  });
});

// ── Round-2 Real Component Interaction Tests (P1-R2-02, R2-05, R2-06) ─────────

function makeDeferred<T>() {
  let resolve!: (val: T) => void;
  let reject!: (err: unknown) => void;
  const promise = new Promise<T>((res, rej) => {
    resolve = res;
    reject = rej;
  });
  return { promise, resolve, reject };
}

function makeJsonResponse(status: number, body: unknown): Response {
  return {
    ok: status >= 200 && status < 300,
    status,
    json: async () => body,
  } as unknown as Response;
}

describe('手动填写安全带类型', () => {
  it.each([false, true])('按排选择机构未细分，不改锁舌、原注、标签或核验状态（团队模式 %s）', async team => {
    const dom = installFakeDom();
    const { createRoot } = await import('react-dom/client');
    const root = createRoot(dom.container as unknown as HTMLElement);
    const base = makeSampleCar();
    base.hardware.seatbelts.rear.note = '中间座位另查';
    const expected = structuredClone(base);
    const save = vi.fn();
    let current: CarDraftModel = base;
    const general = '预紧限力式（机构未细分）';
    function Editor() {
      const [car, setCar] = useState<CarDraftModel>(base);
      current = car;
      return createElement(CarDraftEditor, {
        team: team ? {
          originalLinkCount: 0, airbagLimit: 50, priceLimit: 100000, referenceIssue: () => '',
          classes: { noteField: '', editHint: '', beamSection: '', beamInput: '' },
        } : undefined,
        kind: 'edit_car', car, title: '合成安全带核对', summaryNote: '', readOnly: false,
        busy: false, isDirty: true, canSubmit: true, isNewDraft: false,
        onChangeTitle: () => {}, onChangeSummaryNote: () => {}, onChangeCar: setCar,
        onSaveDraft: save, onSubmitForReview: save,
      });
    }
    try {
      await act(async () => { root.render(createElement(Editor)); });
      for (const row of ['front', 'rear'] as const) {
        const select = dom.container.querySelector('[data-testid="wb-seatbelt-' + row + '"]')!;
        expect(select.options.map(o => o.value)).toContain(general);
        expect(select.value).toBe('待核实');
        await act(async () => { setSelectValue(select, general); });
        expected.hardware.seatbelts[row].type = general;
        expect(current).toEqual(expected);
      }
      expect(dom.container.textContent).toContain(team
        ? '可照常送审。后排预紧标签由负责人在发布前核对'
        : '本机可保存草稿。当前缺少后排预紧标签，送审前需由维护者核对补齐');
      expect(dom.container.textContent).not.toContain(team ? '本机可保存草稿' : '可照常送审');
      expect(materializeDraftToCarModel(current).car).toEqual(expected);
      expect(save).not.toHaveBeenCalled();
      expect(base.hardware.seatbelts.front.type).toBe('待核实');
      expect(base.hardware.seatbelts.rear.type).toBe('待核实');
    } finally {
      await act(async () => { root.unmount(); });
      dom.cleanup();
    }
  });
});

describe('P1-R2-02: real interactive CarDraftEditor builds valid new-car candidate via UI controls', () => {
  it('fills blank new-car form strictly via actual DOM controls and validates groupAdvice & curtainType combinations', async () => {
    const dom = installFakeDom();
    const { createRoot } = await import('react-dom/client');
    const root = createRoot(dom.container as unknown as HTMLElement);
    let latestDraft: CarDraftModel = createBlankNewCarDraft();

    function NewCarHarness() {
      const [car, setCar] = useState<CarDraftModel>(() => createBlankNewCarDraft());
      const [title, setTitle] = useState('新增待核验车型提案');
      const [note, setNote] = useState('');
      latestDraft = car;
      return createElement(CarDraftEditor, {
        kind: 'new_car',
        car,
        title,
        summaryNote: note,
        readOnly: false,
        busy: false,
        isDirty: true,
        onChangeTitle: setTitle,
        onChangeSummaryNote: setNote,
        onChangeCar: setCar,
        onSaveDraft: () => {},
        onSubmitForReview: () => {},
        canSubmit: false,
        isNewDraft: true,
      });
    }

    try {
      await act(async () => {
        root.render(createElement(NewCarHarness));
      });

      // The generated identity stays stable while the editor fills in evidence.
      const { id, code } = latestDraft;
      const initMat = materializeDraftToCarModel(latestDraft);
      expect(initMat.car).toBeNull();
      expect(initMat.missingFields.some((m) => m.includes('一句话总结'))).toBe(true);
      expect(initMat.missingFields.some((m) => m.includes('推荐起买配置版本'))).toBe(true);

      // Drive every real DOM control sequentially from blank state (flushing React re-renders between controls).
      const setInp = async (selector: string, val: string) => {
        await act(async () => {
          setInputValue(dom.container.querySelector(selector)!, val);
        });
      };
      const setSel = async (selector: string, val: string) => {
        await act(async () => {
          setSelectValue(dom.container.querySelector(selector)!, val);
        });
      };

      await setInp('[data-testid="wb-car-brand-input"]', '合成新品牌');
      await setInp('[data-testid="wb-car-model-input"]', '实测交互车型M1');
      await setInp('[data-testid="wb-airbags-base-count"]', '6');
      await setInp('[data-testid="wb-airbags-tested-count"]', '6');
      await setSel('[data-testid="wb-bool-curtainStandard"]', 'true');
      await setSel('[data-testid="wb-bool-knee"]', 'false');
      await setSel('[data-testid="wb-bool-center"]', 'false');
      await setSel('[data-testid="wb-bool-rearSide"]', 'false');
      await setSel('[data-testid="wb-bool-aebStandard"]', 'true');
      await setSel('[data-testid="wb-bool-l2Standard"]', 'false');

      // Missing groupAdvice.oneLiner & recommendedTrim only; curtainStandard=true with curtainType='unknown' is NOW allowed!
      const midMat = materializeDraftToCarModel(latestDraft);
      expect(midMat.car).toBeNull();
      expect(midMat.missingFields.some((m) => m.includes('一句话总结'))).toBe(true);
      expect(midMat.missingFields.some((m) => m.includes('推荐起买配置版本'))).toBe(true);
      expect(midMat.missingFields.some((m) => m.includes('侧气帘形态'))).toBe(false);

      // Fill groupAdvice.oneLiner & recommendedTrim while curtainType remains 'unknown' -> succeeds!
      await setInp(
        '[data-testid="wb-advice-oneliner-input"]',
        '通过前端控件填写的待核验车型一句话摘要',
      );
      await setInp(
        '[data-testid="wb-advice-recommended-trim-input"]',
        '待核实推荐起买版本',
      );

      for (const ct of ['unknown', 'short', 'full'] as const) {
        await setSel('[data-testid="wb-curtain-type-select"]', ct);
        const okStdMat = materializeDraftToCarModel(latestDraft);
        expect(okStdMat.missingFields).toEqual([]);
        expect(okStdMat.car).not.toBeNull();
        expect(okStdMat.car?.hardware.airbags.curtainStandard).toBe(true);
        expect(okStdMat.car?.hardware.airbags.curtainType).toBe(ct);
        expect(validateCarDraftHints(latestDraft, 'new_car')).toEqual([]);
      }

      // Contradictory curtainStandard=true with curtainType='none' / 'high-trim-only' -> blocked!
      for (const badCt of ['none', 'high-trim-only'] as const) {
        await setSel('[data-testid="wb-curtain-type-select"]', badCt);
        const badStdMat = materializeDraftToCarModel(latestDraft);
        expect(badStdMat.car).toBeNull();
        expect(badStdMat.missingFields.some((m) => m.includes('不能选择「无侧气帘」或「仅高配车型配备」'))).toBe(true);
        expect(validateCarDraftHints(latestDraft, 'edit_car').some((m) => m.includes('不能选择「无侧气帘」或「仅高配车型配备」'))).toBe(true);
      }

      // Short curtain with standard-curtain-airbag tag -> blocked by both materialize and hints!
      const shortTaggedDraft = structuredClone(latestDraft);
      shortTaggedDraft.hardware.airbags.curtainStandard = true;
      shortTaggedDraft.hardware.airbags.curtainType = 'short';
      shortTaggedDraft.safetyTags = ['standard-curtain-airbag'];
      expect(materializeDraftToCarModel(shortTaggedDraft).car).toBeNull();
      expect(
        materializeDraftToCarModel(shortTaggedDraft).missingFields.some((m) => m.includes('标配侧气帘')),
      ).toBe(true);
      expect(
        validateCarDraftHints(shortTaggedDraft, 'edit_car').some((m) => m.includes('标配侧气帘')),
      ).toBe(true);

      // Select valid curtainType='full' and verify materialized groupAdvice
      await setSel('[data-testid="wb-curtain-type-select"]', 'full');
      const fullMat = materializeDraftToCarModel(latestDraft);
      expect(fullMat.missingFields).toEqual([]);
      expect(fullMat.car).not.toBeNull();
      expect(fullMat.car).toMatchObject({ id, code });
      expect(fullMat.car?.hardware.airbags.curtainStandard).toBe(true);
      expect(fullMat.car?.hardware.airbags.curtainType).toBe('full');
      expect(fullMat.car?.groupAdvice.oneLiner).toBe('通过前端控件填写的待核验车型一句话摘要');
      expect(fullMat.car?.groupAdvice.recommendedTrim).toBe('待核实推荐起买版本');
      expect(validateCarDraftHints(latestDraft, 'new_car')).toEqual([]);

      // Switch curtainStandard=false while curtainType='full' -> cross-field inconsistency caught!
      await act(async () => {
        setSelectValue(dom.container.querySelector('[data-testid="wb-bool-curtainStandard"]')!, 'false');
      });
      const badCombo = materializeDraftToCarModel(latestDraft);
      expect(badCombo.car).toBeNull();
      expect(badCombo.missingFields.some((m) => m.includes('不能选择「前后贯穿式全覆盖」'))).toBe(true);

      // Valid non-standard combinations: 'unknown', 'high-trim-only', 'short', and 'none' all succeed.
      for (const ct of ['unknown', 'high-trim-only', 'short', 'none'] as const) {
        await act(async () => {
          setSelectValue(dom.container.querySelector('[data-testid="wb-curtain-type-select"]')!, ct);
        });
        const okMat = materializeDraftToCarModel(latestDraft);
        expect(okMat.missingFields).toEqual([]);
        expect(okMat.car?.hardware.airbags.curtainStandard).toBe(false);
        expect(okMat.car?.hardware.airbags.curtainType).toBe(ct);
      }
    } finally {
      await act(async () => {
        root.unmount();
      });
      dom.cleanup();
    }
  });
});

describe('R2-05: real WorkbenchApp async session isolation across same-role user switch & logout', () => {
  it('discards delayed write responses after switching contrib_a -> contrib_b and after logout without clobbering busy or UI', async () => {
    const dom = installFakeDom();
    const { createRoot } = await import('react-dom/client');
    const root = createRoot(dom.container as unknown as HTMLElement);
    const origFetch = globalThis.fetch;

    const contribA: WorkbenchAccount = {
      userId: 'contrib_a',
      displayName: '贡献者 A',
      role: 'contributor',
      authProvider: 'demo_local',
    };
    const contribB: WorkbenchAccount = {
      userId: 'contrib_b',
      displayName: '贡献者 B',
      role: 'contributor',
      authProvider: 'demo_local',
    };
    const reviewerA: WorkbenchAccount = {
      userId: 'reviewer_a',
      displayName: '审核员 A',
      role: 'admin',
      authProvider: 'demo_local',
    };
    const accounts = [contribA, contribB, reviewerA];

    const subA = makeSampleSubmission({
      id: 'sub_aaaaaaaaaaaaaaaa',
      title: '贡献者A的草稿单',
      authorId: 'contrib_a',
      participantUserIds: ['contrib_a'],
      status: 'draft',
      version: 1,
    });
    const subB = makeSampleSubmission({
      id: 'sub_bbbbbbbbbbbbbbbb',
      title: '贡献者B的草稿单',
      authorId: 'contrib_b',
      participantUserIds: ['contrib_b'],
      status: 'draft',
      version: 1,
    });

    let activeUser: WorkbenchAccount | null = contribA;
    let activeCsrf = 'csrf-a';
    const deferredPutA = makeDeferred<Response>();
    const deferredGetB = makeDeferred<Response>();

    globalThis.fetch = (async (input: RequestInfo | URL, init?: RequestInit) => {
      const url = String(input);
      const method = (init?.method ?? 'GET').toUpperCase();
      if (url.endsWith('/api/workbench/health')) {
        return makeJsonResponse(200, {
          enabled: true,
          baseCommit: '5802ddcfcb3d169017a32cffdfd0832d294cf108',
          catalogVersion: '2.0.0',
          catalogUpdatedAt: '2026-12-08',
          carCount: 1,
          verifiedCount: 0,
          v1Policy: 'strict-unverified-non-safety-only',
          syntheticDemoMode: true,
        });
      }
      if (url.endsWith('/api/workbench/session')) {
        return makeJsonResponse(200, {
          authenticated: activeUser !== null,
          user: activeUser,
          csrfToken: activeUser ? activeCsrf : undefined,
          accounts,
        });
      }
      if (url.endsWith('/api/workbench/auth/login') && method === 'POST') {
        const parsed = JSON.parse(String(init?.body || '{}'));
        activeUser = accounts.find((a) => a.userId === parsed.userId) ?? null;
        activeCsrf = `csrf-${parsed.userId}`;
        return makeJsonResponse(200, {
          authenticated: true,
          user: activeUser,
          csrfToken: activeCsrf,
          accounts,
        });
      }
      if (url.endsWith('/api/workbench/auth/logout') && method === 'POST') {
        activeUser = null;
        return makeJsonResponse(200, { authenticated: false });
      }
      if (url.endsWith('/api/workbench/catalog')) {
        return makeJsonResponse(200, {
          baseCommit: '5802ddcfcb3d169017a32cffdfd0832d294cf108',
          baseCatalogJsonSha256: 'a'.repeat(64),
          version: '2.0.0',
          updatedAt: '2026-12-08',
          cars: [makeSampleCar()],
        });
      }
      if (url.includes('/api/workbench/submissions?')) {
        const items = activeUser?.userId === 'contrib_a' ? [subA] : activeUser?.userId === 'contrib_b' ? [subB] : [];
        return makeJsonResponse(200, { items, total: items.length, page: 1, pageSize: 20 });
      }
      if (url.endsWith(`/api/workbench/submissions/${subA.id}`) && method === 'GET') {
        return makeJsonResponse(200, subA);
      }
      if (url.endsWith(`/api/workbench/submissions/${subA.id}`) && method === 'PUT') {
        return deferredPutA.promise;
      }
      if (url.endsWith(`/api/workbench/submissions/${subB.id}`) && method === 'GET') {
        return deferredGetB.promise;
      }
      return makeJsonResponse(404, { error: { code: 'NOT_FOUND', message: url } });
    }) as typeof fetch;

    try {
      await act(async () => {
        root.render(createElement(WorkbenchApp, { onBackToCatalog: () => {} }));
      });
      await act(async () => {
        await Promise.resolve();
      });

      // Click subA in contrib_a's queue
      const subABtn = dom.container
        .querySelectorAll('button')
        .find((b) => b.textContent.includes('贡献者A的草稿单'));
      expect(subABtn).toBeTruthy();
      await act(async () => {
        clickElement(subABtn!);
      });
      expect(dom.container.textContent).toContain('贡献者A的草稿单');

      // Start Save Draft for contrib_a -> PUT request stays pending (deferredPutA).
      const saveBtn = dom.container.querySelector('[data-testid="wb-save-draft-btn"]')!;
      await act(async () => {
        clickElement(saveBtn);
      });

      // Switch to SAME-ROLE different user contrib_b while contrib_a's PUT is still pending!
      const accountSelect = dom.container.querySelector('[data-testid="wb-account-switcher"]')!;
      await act(async () => {
        setSelectValue(accountSelect, 'contrib_b');
      });
      expect(dom.container.textContent).toContain('已切换为 贡献者 B');
      expect(dom.container.textContent).not.toContain('贡献者A的草稿单');

      // Now contrib_b clicks subB (GET is pending via deferredGetB so busy=true for contrib_b!).
      // Verify contrib_b's busy state via a second request or save button after subB opens; first check
      // that while deferredGetB is pending, switching contrib_a's delayed PUT does NOT clobber contrib_b!
      const subBBtn = dom.container
        .querySelectorAll('button')
        .find((b) => b.textContent.includes('贡献者B的草稿单'));
      expect(subBBtn).toBeTruthy();
      await act(async () => {
        clickElement(subBBtn!);
      });

      // Late response from contrib_a's PUT arrives NOW while contrib_b's GET is still pending!
      await act(async () => {
        deferredPutA.resolve(
          makeJsonResponse(200, { ...subA, version: 2, title: '迟到的贡献者A保存结果' }),
        );
        await Promise.resolve();
      });

      // MUST NOT restore subA and MUST NOT overwrite contrib_b's banner!
      expect(dom.container.textContent).not.toContain('迟到的贡献者A保存结果');
      expect(dom.container.textContent).not.toContain('草稿已保存（v2）');

      // Now resolve contrib_b's GET -> contrib_b cleanly displays subB and Save Draft button is enabled!
      await act(async () => {
        deferredGetB.resolve(makeJsonResponse(200, subB));
        await Promise.resolve();
      });
      expect(dom.container.textContent).toContain('贡献者B的草稿单');
      expect(dom.container.querySelector('[data-testid="wb-save-draft-btn"]')?.disabled).toBe(false);

      // Logout clears all state cleanly.
      const logoutBtn = dom.container.querySelector('[data-testid="wb-logout-btn"]')!;
      await act(async () => {
        clickElement(logoutBtn);
      });
      expect(dom.container.textContent).toContain('请先登录本地工作台账号');
      expect(dom.container.textContent).not.toContain('贡献者B的草稿单');
    } finally {
      globalThis.fetch = origFetch;
      await act(async () => {
        root.unmount();
      });
      dom.cleanup();
    }
  });

  it('discards delayed write error after user switch and delayed export response after logout', async () => {
    const dom = installFakeDom();
    const { createRoot } = await import('react-dom/client');
    const root = createRoot(dom.container as unknown as HTMLElement);
    const origFetch = globalThis.fetch;

    const reviewerA: WorkbenchAccount = {
      userId: 'reviewer_a',
      displayName: '审核员 A',
      role: 'admin',
      authProvider: 'demo_local',
    };
    const reviewerB: WorkbenchAccount = {
      userId: 'reviewer_b',
      displayName: '审核员 B',
      role: 'admin',
      authProvider: 'demo_local',
    };
    const accounts = [reviewerA, reviewerB];

    const readySub = makeSampleSubmission({
      id: 'sub_cccccccccccccccc',
      title: '可导出低风险单',
      authorId: 'contrib_a',
      participantUserIds: ['contrib_a'],
      status: 'human_approved_low_risk_ready',
      humanApprovedBy: 'reviewer_a',
      version: 3,
    });

    let activeUser: WorkbenchAccount | null = reviewerA;
    const deferredExport = makeDeferred<Response>();

    globalThis.fetch = (async (input: RequestInfo | URL, init?: RequestInit) => {
      const url = String(input);
      const method = (init?.method ?? 'GET').toUpperCase();
      if (url.endsWith('/api/workbench/health')) {
        return makeJsonResponse(200, {
          enabled: true,
          baseCommit: '5802ddcfcb3d169017a32cffdfd0832d294cf108',
          catalogVersion: '2.0.0',
          catalogUpdatedAt: '2026-12-08',
          carCount: 1,
          verifiedCount: 0,
          v1Policy: 'strict-unverified-non-safety-only',
          syntheticDemoMode: true,
        });
      }
      if (url.endsWith('/api/workbench/session')) {
        return makeJsonResponse(200, {
          authenticated: activeUser !== null,
          user: activeUser,
          csrfToken: activeUser ? `csrf-${activeUser.userId}` : undefined,
          accounts,
        });
      }
      if (url.endsWith('/api/workbench/auth/logout') && method === 'POST') {
        activeUser = null;
        return makeJsonResponse(200, { authenticated: false });
      }
      if (url.endsWith('/api/workbench/catalog')) {
        return makeJsonResponse(200, {
          baseCommit: '5802ddcfcb3d169017a32cffdfd0832d294cf108',
          baseCatalogJsonSha256: 'a'.repeat(64),
          version: '2.0.0',
          updatedAt: '2026-12-08',
          cars: [makeSampleCar()],
        });
      }
      if (url.includes('/api/workbench/submissions?')) {
        return makeJsonResponse(200, { items: activeUser ? [readySub] : [], total: activeUser ? 1 : 0, page: 1, pageSize: 20 });
      }
      if (url.endsWith(`/api/workbench/submissions/${readySub.id}`) && method === 'GET') {
        return makeJsonResponse(200, readySub);
      }
      if (url.endsWith(`/api/workbench/submissions/${readySub.id}/export`) && method === 'POST') {
        return deferredExport.promise;
      }
      return makeJsonResponse(404, { error: { code: 'NOT_FOUND', message: url } });
    }) as typeof fetch;

    try {
      await act(async () => {
        root.render(createElement(WorkbenchApp, { onBackToCatalog: () => {} }));
      });
      const subBtn = dom.container.querySelectorAll('button').find((b) => b.textContent.includes('可导出低风险单'));
      await act(async () => {
        clickElement(subBtn!);
      });
      const exportBtn = dom.container.querySelector('[data-testid="wb-export-btn"]')!;
      await act(async () => {
        clickElement(exportBtn);
      });

      // Logout while export POST is still in-flight!
      const logoutBtn = dom.container.querySelector('[data-testid="wb-logout-btn"]')!;
      await act(async () => {
        clickElement(logoutBtn);
      });
      expect(dom.container.textContent).toContain('请先登录本地工作台账号');

      // Now delayed export resolves (and would have updated selectedSubmission + bannerInfo) -> MUST be discarded!
      await act(async () => {
        deferredExport.resolve(
          makeJsonResponse(200, {
            submission: { ...readySub, status: 'exported_for_manual_pr', exportBundleName: 'candidate-pkg-late-999' },
            exportBundleName: 'candidate-pkg-late-999',
            exportPath: '/tmp/late',
            manualPrSummary: {},
            ledgerSnapshot: { exportCount: 1, cumulativeTouchedCarCount: 1, maxCumulativeExportedCars: 8 },
          }),
        );
        await Promise.resolve();
      });

      expect(dom.container.textContent).toContain('请先登录本地工作台账号');
      expect(dom.container.textContent).not.toContain('candidate-pkg-late-999');
      expect(dom.container.querySelector('[role="alert"]')).toBeNull();
    } finally {
      globalThis.fetch = origFetch;
      await act(async () => {
        root.unmount();
      });
      dom.cleanup();
    }
  });
});

describe('R3-06: administrator logout', () => {
  it.each(['HTTP 500', 'network error'])('clears admin UI before health fails with %s', async (failure) => {
    const dom = installFakeDom();
    const { createRoot } = await import('react-dom/client');
    const root = createRoot(dom.container as unknown as HTMLElement);
    const originalFetch = globalThis.fetch;
    const admin: WorkbenchAccount = {
      userId: 'reviewer_a', displayName: '测试管理员', role: 'admin', authProvider: 'demo_local',
    };
    const afterLogout = makeDeferred<Response>();
    let authenticated = false;
    let loggedOut = false;
    let healthRequested = false;
    const session = () => makeJsonResponse(200, {
      authenticated, user: authenticated ? admin : null,
      csrfToken: authenticated ? 'test-token' : undefined, accounts: [admin],
    });
    globalThis.fetch = async (input, init) => {
      const url = String(input);
      if (url.endsWith('/api/workbench/health')) {
        if (loggedOut) {
          healthRequested = true;
          return afterLogout.promise;
        }
        return makeJsonResponse(200, { enabled: true, baseCommit: 'a'.repeat(40), catalogVersion: '2.0.0', carCount: 1, verifiedCount: 0 });
      }
      if (url.endsWith('/api/workbench/session')) return session();
      if (url.endsWith('/api/workbench/auth/login') && init?.method === 'POST') {
        authenticated = true;
        return session();
      }
      if (url.endsWith('/api/workbench/auth/logout') && init?.method === 'POST') {
        authenticated = false;
        loggedOut = true;
        return makeJsonResponse(200, { authenticated: false });
      }
      if (url.endsWith('/api/workbench/catalog')) return makeJsonResponse(200, { cars: [makeSampleCar()] });
      if (url.includes('/api/workbench/submissions?')) {
        return makeJsonResponse(200, { items: [makeSampleSubmission({ title: '管理员私有队列' })], total: 1 });
      }
      return makeJsonResponse(404, {});
    };
    const login = () => dom.container.querySelectorAll('button').find((b) => b.textContent.includes('登录 测试管理员'));
    const expectSignedOut = () => {
      expect(dom.container.textContent).toContain('请先登录本地工作台账号');
      expect(dom.container.querySelector('[data-testid="wb-user-role-badge"]')).toBeNull();
      expect(dom.container.textContent).not.toContain('管理员私有队列');
      expect(dom.container.textContent).not.toContain('已切换为 测试管理员');
      for (const id of ['wb-toggle-kill-switch', 'wb-logout-btn', 'wb-account-switcher']) {
        expect(dom.container.querySelector(`[data-testid="${id}"]`)).toBeNull();
      }
      expect(login()).toBeDefined();
    };
    try {
      await act(async () => { root.render(createElement(WorkbenchApp, { onBackToCatalog: () => {} })); });
      await act(async () => { clickElement(login()!); });
      expect(dom.container.querySelector('[data-testid="wb-user-role-badge"]')?.textContent).toBe('管理员');
      expect(dom.container.textContent).toContain('管理员私有队列');
      expect(dom.container.querySelector('[data-testid="wb-toggle-kill-switch"]')).not.toBeNull();
      await act(async () => { clickElement(dom.container.querySelector('[data-testid="wb-logout-btn"]')!); });
      expect(loggedOut && healthRequested).toBe(true);
      expectSignedOut();
      await act(async () => {
        if (failure === 'HTTP 500') afterLogout.resolve(makeJsonResponse(500, {}));
        else afterLogout.reject(new TypeError('network unavailable'));
      });
      expectSignedOut();
      expect(dom.container.textContent).toContain('工作台健康检查失败');
    } finally {
      globalThis.fetch = originalFetch;
      await act(async () => { root.unmount(); });
      dom.cleanup();
    }
  });
});

describe('R2-06: submission switch resets EvidencePanel & ReviewActionPanel, aborts FileReader, and guards unsaved drafts', () => {
  it('clears evidence/review inputs, cancels mid-flight FileReader on switch, and protects unsaved edits', async () => {
    const dom = installFakeDom();
    const { createRoot } = await import('react-dom/client');
    const root = createRoot(dom.container as unknown as HTMLElement);
    const origFetch = globalThis.fetch;
    const origFileReader = globalThis.FileReader;

    const reviewerA: WorkbenchAccount = {
      userId: 'reviewer_a',
      displayName: '审核员 A',
      role: 'admin',
      authProvider: 'demo_local',
    };

    const subDraftA = makeSampleSubmission({
      id: 'sub_1111111111111111',
      title: '草稿单A',
      authorId: 'reviewer_a',
      participantUserIds: ['reviewer_a'],
      status: 'draft',
      version: 1,
    });
    const subDraftB = makeSampleSubmission({
      id: 'sub_2222222222222222',
      title: '草稿单B',
      authorId: 'reviewer_a',
      participantUserIds: ['reviewer_a'],
      status: 'draft',
      version: 1,
    });
    const subSubmittedA = makeSampleSubmission({
      id: 'sub_3333333333333333',
      title: '待审单A',
      authorId: 'contrib_a',
      participantUserIds: ['contrib_a'],
      status: 'submitted',
      version: 2,
    });
    const subSubmittedB = makeSampleSubmission({
      id: 'sub_4444444444444444',
      title: '待审单B',
      authorId: 'contrib_a',
      participantUserIds: ['contrib_a'],
      status: 'submitted',
      version: 2,
    });

    const allSubs: Record<string, SubmissionDetail> = {
      [subDraftA.id]: subDraftA,
      [subDraftB.id]: subDraftB,
      [subSubmittedA.id]: subSubmittedA,
      [subSubmittedB.id]: subSubmittedB,
    };
    const uploadedTargets: string[] = [];

    // Mock FileReader with deferred completion & abort spy!
    const createdReaders: Array<{
      aborted: boolean;
      onload: (() => void) | null;
      onabort: (() => void) | null;
      onerror: (() => void) | null;
      result: string;
      abort: () => void;
      readAsDataURL: (_f: File) => void;
    }> = [];

    class DeferredFileReader {
      aborted = false;
      onload: (() => void) | null = null;
      onabort: (() => void) | null = null;
      onerror: (() => void) | null = null;
      result = 'data:image/webp;base64,UklGRh4AAABXRUJQVlA4TBEAAAAvAAAAAAfQ//73v/+BiOh/AAA=';
      constructor() {
        createdReaders.push(this);
      }
      abort(): void {
        this.aborted = true;
        this.onabort?.();
      }
      readAsDataURL(_f: File): void {
        // Stays pending until test manually triggers onload or abort!
      }
    }
    (globalThis as Record<string, unknown>).FileReader = DeferredFileReader;

    globalThis.fetch = (async (input: RequestInfo | URL, init?: RequestInit) => {
      const url = String(input);
      const method = (init?.method ?? 'GET').toUpperCase();
      if (url.endsWith('/api/workbench/health')) {
        return makeJsonResponse(200, {
          enabled: true,
          baseCommit: '5802ddcfcb3d169017a32cffdfd0832d294cf108',
          catalogVersion: '2.0.0',
          catalogUpdatedAt: '2026-12-08',
          carCount: 1,
          verifiedCount: 0,
          v1Policy: 'strict-unverified-non-safety-only',
          syntheticDemoMode: true,
        });
      }
      if (url.endsWith('/api/workbench/session')) {
        return makeJsonResponse(200, {
          authenticated: true,
          user: reviewerA,
          csrfToken: 'csrf-rev',
          accounts: [reviewerA],
        });
      }
      if (url.endsWith('/api/workbench/catalog')) {
        return makeJsonResponse(200, {
          baseCommit: '5802ddcfcb3d169017a32cffdfd0832d294cf108',
          baseCatalogJsonSha256: 'a'.repeat(64),
          version: '2.0.0',
          updatedAt: '2026-12-08',
          cars: [makeSampleCar()],
        });
      }
      if (url.includes('/api/workbench/submissions?')) {
        const list = Object.values(allSubs);
        return makeJsonResponse(200, { items: list, total: list.length, page: 1, pageSize: 20 });
      }
      const evMatch = url.match(/\/api\/workbench\/submissions\/(sub_[0-9a-f]+)\/evidence$/);
      if (evMatch && method === 'POST') {
        uploadedTargets.push(evMatch[1]);
        return makeJsonResponse(201, { assetId: 'ev_12345678901234567890', submissionVersion: 2 });
      }
      const subMatch = url.match(/\/api\/workbench\/submissions\/(sub_[0-9a-f]+)$/);
      if (subMatch && method === 'GET') {
        return makeJsonResponse(200, allSubs[subMatch[1]]);
      }
      return makeJsonResponse(404, { error: { code: 'NOT_FOUND', message: url } });
    }) as typeof fetch;

    const clickQueueItem = async (title: string) => {
      const btn = dom.container.querySelectorAll('button').find((b) => b.textContent.includes(title));
      expect(btn).toBeTruthy();
      await act(async () => {
        clickElement(btn!);
      });
    };

    try {
      await act(async () => {
        root.render(createElement(WorkbenchApp, { onBackToCatalog: () => {} }));
      });

      // (1) EvidencePanel fields & mid-flight FileReader isolation on switch draftA -> draftB
      await clickQueueItem('草稿单A');
      const fakeFile = { name: 'a-evidence.webp', size: 128 } as unknown as File;
      await act(async () => {
        setFileInput(dom.container.querySelector('[data-testid="wb-evidence-file-input"]')!, [fakeFile]);
      });
      await act(async () => {
        setInputValue(dom.container.querySelector('[data-testid="wb-evidence-caption-input"]')!, 'A单专属附件说明');
      });
      await act(async () => {
        setSelectValue(dom.container.querySelector('[data-testid="wb-evidence-category-select"]')!, 'airbag');
      });
      await act(async () => {
        setSelectValue(dom.container.querySelector('[data-testid="wb-evidence-bound-field-select"]')!, 'hardware.airbags.note');
      });
      await act(async () => {
        setInputValue(dom.container.querySelector('[data-testid="wb-evidence-source-input"]')!, 'A单来源');
      });

      // Trigger upload -> DeferredFileReader starts reading A's file.
      await act(async () => {
        clickElement(dom.container.querySelector('[data-testid="wb-upload-evidence-btn"]')!);
      });
      expect(createdReaders.length).toBe(1);
      const readerA = createdReaders[0];

      // Starting a switch cancels the read, not the selected file. Staying on
      // this draft must never restart the upload automatically.
      await clickQueueItem('草稿单B');
      expect(readerA.aborted).toBe(true);
      await act(async () => { clickElement(dom.container.querySelector('[data-testid="wb-cancel-switch-btn"]')!); });
      expect(dom.container.querySelector('[data-testid="wb-evidence-file-input"]')?.files?.[0]).toBe(fakeFile);
      expect(dom.container.querySelector('[data-testid="wb-evidence-caption-input"]')?.value).toBe('A单专属附件说明');
      expect(createdReaders).toHaveLength(1);
      await clickQueueItem('草稿单B');
      await act(async () => { clickElement(dom.container.querySelector('[data-testid="wb-confirm-switch-btn"]')!); });

      // readerA MUST have been aborted, and all EvidencePanel inputs on draftB MUST be reset cleanly!
      expect(readerA.aborted).toBe(true);
      expect(dom.container.querySelector('[data-testid="wb-evidence-caption-input"]')?.value).toBe('');
      expect(dom.container.querySelector('[data-testid="wb-evidence-source-input"]')?.value).toBe('');
      expect(dom.container.querySelector('[data-testid="wb-evidence-category-select"]')?.value).toBe('spec-sheet');
      expect(dom.container.querySelector('[data-testid="wb-evidence-bound-field-select"]')?.value).toBe('price.note');

      // Even if readerA's onload fires late after switch, it MUST NOT upload into draftB!
      await act(async () => {
        readerA.onload?.();
        await Promise.resolve();
      });
      expect(uploadedTargets).toEqual([]);

      // (2) ReviewActionPanel reason & localError reset across submittedA -> submittedB
      await clickQueueItem('待审单A');
      await act(async () => {
        setInputValue(dom.container.querySelector('[data-testid="wb-review-reason-input"]')!, 'A单专属审核批注');
        // Click approve without checking diff groups to trigger localError on A
        clickElement(dom.container.querySelector('[data-testid="wb-approve-btn"]')!);
      });
      expect(dom.container.querySelector('[data-testid="wb-review-local-error"]')?.textContent).toContain('已核对原始证据');

      await clickQueueItem('待审单B');
      await act(async () => { clickElement(dom.container.querySelector('[data-testid="wb-cancel-switch-btn"]')!); });
      expect(dom.container.querySelector('[data-testid="wb-review-reason-input"]')?.value).toBe('A单专属审核批注');
      await clickQueueItem('待审单B');
      await act(async () => { clickElement(dom.container.querySelector('[data-testid="wb-confirm-switch-btn"]')!); });
      expect(dom.container.querySelector('[data-testid="wb-review-reason-input"]')?.value).toBe('');
      expect(dom.container.querySelector('[data-testid="wb-review-local-error"]')).toBeNull();

      // (3) Unsaved dirty draft switch protection (cancel preserves edits, confirm switches)
      await clickQueueItem('草稿单A');
      const linkLabel = dom.container.querySelector('[aria-label="链接标题"]')!;
      await act(async () => { setInputValue(linkLabel, '未追加'); });
      expect(dom.container.querySelector('[data-testid="wb-save-draft-btn"]')?.disabled).toBe(true);
      await clickQueueItem('草稿单A');
      expect(dom.container.querySelector('[data-testid="wb-unsaved-switch-guard"]')?.textContent).toContain('重新读取当前提交单');
      await act(async () => { clickElement(dom.container.querySelector('[data-testid="wb-cancel-switch-btn"]')!); });
      expect(dom.container.querySelector('[aria-label="链接标题"]')?.value).toBe('未追加');
      await clickQueueItem('草稿单B');
      expect(dom.container.querySelector('[data-testid="wb-unsaved-switch-guard"]')).not.toBeNull();
      await act(async () => { clickElement(dom.container.querySelector('[data-testid="wb-cancel-switch-btn"]')!); });
      await act(async () => { setInputValue(linkLabel, ''); });
      expect(dom.container.querySelector('[data-testid="wb-dirty-draft-banner"]')).toBeNull();
      expect(dom.container.querySelector('[data-testid="wb-save-draft-btn"]')?.disabled).toBe(false);
      await act(async () => {
        setInputValue(dom.container.querySelector('[data-testid="wb-keywords-input"]')!, '未保存关键词');
      });
      await act(async () => { setInputValue(linkLabel, '再试'); });
      await act(async () => { setInputValue(linkLabel, ''); });
      expect(dom.container.querySelector('[data-testid="wb-dirty-draft-banner"]')).not.toBeNull();

      // Attempt to switch to draftB -> intercepted by unsaved switch guard!
      await clickQueueItem('草稿单B');
      expect(dom.container.querySelector('[data-testid="wb-unsaved-switch-guard"]')).not.toBeNull();
      expect(dom.container.querySelector('[data-testid="wb-keywords-input"]')?.value).toBe('未保存关键词');

      // Cancel switch -> remains on draftA with unsaved edits preserved!
      await act(async () => {
        clickElement(dom.container.querySelector('[data-testid="wb-cancel-switch-btn"]')!);
      });
      expect(dom.container.querySelector('[data-testid="wb-unsaved-switch-guard"]')).toBeNull();
      expect(dom.container.querySelector('[data-testid="wb-keywords-input"]')?.value).toBe('未保存关键词');

      // Attempt again and confirm discard -> switches cleanly to draftB!
      await clickQueueItem('草稿单B');
      await act(async () => {
        clickElement(dom.container.querySelector('[data-testid="wb-confirm-switch-btn"]')!);
      });
      expect(dom.container.querySelector('[data-testid="wb-unsaved-switch-guard"]')).toBeNull();
      expect(dom.container.querySelector('[data-testid="wb-dirty-draft-banner"]')).toBeNull();
      expect(dom.container.querySelector('[data-testid="wb-keywords-input"]')?.value).toBe('UI-01');
    } finally {
      globalThis.fetch = origFetch;
      globalThis.FileReader = origFileReader;
      await act(async () => {
        root.unmount();
      });
      dom.cleanup();
    }
  });
});

it('既有字段证据只读，重建 activeSafety 后保持原值与风险分组', () => {
  const car = makeSampleCar();
  const url = 'https://www.miit.gov.cn/synthetic/spec.pdf';
  car.referenceLinks = [{ url, label: '合成资料', type: 'official-spec' }];
  car.safetyProfile = {
    schemaVersion: 1, seriesId: 'series-a', currentVersionId: 'v-1',
    versions: { 'v-1': { market: 'CN', modelYear: 2026, generationId: 'unknown', revisionId: 'unknown',
      trims: { 't-a': '示例版' }, basisSourceIds: ['s-a'] } },
    sources: { 's-a': { kind: 'spec', locator: { page: 14, section: '合成定位' }, credit: 'official',
      ref: { type: 'link', url, linkType: 'official-spec' }, review: { status: 'pending' },
      subject: { kind: 'sale', versionId: 'v-1', scope: { kind: 'all' } } } },
    claims: { 'c-a': { target: { fieldKey: 'hardware.activeSafety.aebStandard' },
      appliesTo: { versionId: 'v-1', scope: { kind: 'all' } }, review: { status: 'pending' },
      sourceIds: ['s-a'], result: { kind: 'availability', value: 'unknown' } } },
  };
  const before = structuredClone(car.safetyProfile);
  car.hardware.activeSafety.l2Standard = !car.hardware.activeSafety.l2Standard;
  const saved = materializeDraftToCarModel(car).car;
  expect(saved?.safetyProfile).toEqual(before);
  expect(saved?.hardware.activeSafety.l2Standard).toBe(car.hardware.activeSafety.l2Standard);
  expect(classifyDiffGroup('referenceLinks', 'PROFILE_PROTECTED_CHANGE')).toContain('只读');
  expect(isHighRiskDiffChange({ code: 'FIELD', target: car.id, path: 'safetyProfile.claims', block: false })).toBe(true);
  const noop = () => {};
  const html = renderToStaticMarkup(createElement(CarDraftEditor, {
    kind: 'edit_car', car, title: 't', summaryNote: '', readOnly: false, busy: false, isDirty: true,
    onChangeTitle: noop, onChangeSummaryNote: noop, onChangeCar: noop, onSaveDraft: noop,
    onSubmitForReview: noop, canSubmit: true, isNewDraft: false,
  }));
  expect(html).toContain('仅支持只读保留');
  expect(html).not.toContain('合成定位');
});

// ── Stage 08 PR-2: Read-Only AI Candidate Panel & Side-by-Side Adoption ──────

function makeAiItem(overrides: Partial<AiCandidateItem> = {}): AiCandidateItem {
  return {
    itemPk: 'aii_00000000000000000001',
    batchId: 'aib_00000000000000000001',
    itemId: 'cand_001',
    questionId: 'q_base_airbags',
    targetFieldKey: 'hardware.airbags.baseCount',
    extractability: 'text_ok',
    status: 'ready',
    target: { fieldKey: 'hardware.airbags.baseCount' },
    appliesTo: { versionId: 'v-2026-cn', scope: { kind: 'entry', trimIds: ['t-base'] } },
    effectiveResult: { kind: 'count', value: 'known', count: 7 },
    rawResult: { kind: 'count', value: 'known', count: 7 },
    locator: { page: 4, section: '安全配置 / 气囊参数', excerpt: '入门版标配 7 个安全气囊' },
    reportFacts: null,
    ruleFlags: [],
    conflictReasons: [],
    review: { status: 'pending' },
    fallbackMessage: null,
    disposition: 'pending_review',
    dispositionNote: '',
    disposedBy: null,
    disposedAt: null,
    adoptableToForm: true,
    ...overrides,
  };
}

function makeAiBatch(items: AiCandidateItem[], overrides: Partial<AiCandidateBatch> = {}): AiCandidateBatch {
  return {
    batchId: 'aib_00000000000000000001',
    submissionId: 'sub_5555555555555555',
    carId: 'synth-ui-car-2026',
    importedBy: 'contrib_a',
    baseCommit: '1'.repeat(40),
    importedActiveBaseCommit: '5802ddcfcb3d169017a32cffdfd0832d294cf108',
    activeBaseCommit: '5802ddcfcb3d169017a32cffdfd0832d294cf108',
    baseCommitMismatch: true,
    modelName: 'dsh-deepseek',
    promptVersion: 'stage08-v1',
    adapterMode: 'replay',
    generatedAt: '2026-12-15T02:00:00Z',
    bundleSha256: 'f'.repeat(64),
    itemCount: items.length,
    createdAt: '2026-12-15T02:05:00Z',
    items,
    ...overrides,
  };
}

describe('本机工作台写入回执与重新读取', () => {
  const reviewer: WorkbenchAccount = {
    userId: 'reviewer_a', displayName: '审核员', role: 'admin', authProvider: 'demo_local',
  };
  const draft = makeSampleSubmission({
    status: 'draft', version: 1, authorId: reviewer.userId, participantUserIds: [reviewer.userId],
  });
  type Page = Awaited<ReturnType<typeof openPage>>;
  async function openPage(item: SubmissionDetail, request: (path: string, init: RequestInit) => Response | Promise<Response>,
    override?: (path: string) => Response | Promise<Response> | undefined) {
    const dom = installFakeDom();
    const leave = vi.fn();
    const traverse = vi.fn();
    const beforeTraverse: { current: (() => boolean) | null } = { current: null };
    // The catalog listener mounts first, as in the actual app.
    dom.document.addEventListener('popstate', () => {
      if (beforeTraverse.current?.() !== false) traverse();
    });
    Object.assign(window, {
      addEventListener: dom.document.addEventListener.bind(dom.document),
      removeEventListener: dom.document.removeEventListener.bind(dom.document),
      confirm: vi.fn(() => false),
    });
    Object.assign(window.location, { href: 'http://127.0.0.1:5173/workbench' });
    const { createRoot } = await import('react-dom/client');
    const root = createRoot(dom.container as unknown as HTMLElement);
    const original = globalThis.fetch;
    globalThis.fetch = async (input, init = {}) => {
      const path = String(input).replace('/api/workbench/', '');
      const response = override?.(path);
      if (response) return response;
      if (path === 'session') return makeJsonResponse(200, {
        authenticated: true, user: reviewer, accounts: [reviewer], csrfToken: 'test',
      });
      if (path === 'catalog') return makeJsonResponse(200, { baseCommit: item.baseCommit, cars: [item.carPayload] });
      if (path.startsWith('submissions?')) return makeJsonResponse(200, { items: [item], total: 1 });
      if (path.endsWith('/ai-candidates')) return makeJsonResponse(404, {});
      return request(path, init);
    };
    const field = (name: string) => dom.container.querySelector(`[data-testid="wb-${name}"]`)!;
    const click = async (name: string) => { await act(async () => { clickElement(field(name)); }); };
    const close = async () => {
      await act(async () => { root.unmount(); });
      globalThis.fetch = original;
      vi.unstubAllGlobals();
      clearPendingWrites();
      dom.cleanup();
    };
    try {
      await act(async () => { root.render(createElement(WorkbenchApp, { onBackToCatalog: leave, beforeTraverse })); });
      await click('queue-item-' + item.id);
      const refresh = async () => {
        await act(async () => { clickElement(field('review-queue').querySelectorAll('button').find(b => b.textContent === '刷新')!); });
      };
      const back = dom.container.querySelectorAll('button').find(button => button.textContent === '返回主站目录')!;
      return { container: dom.container, field, click, refresh, close, leave, back, traverse, document: dom.document };
    } catch (error) {
      await close();
      throw error;
    }
  }
  const health = (enabled = true) => makeJsonResponse(200, {
    enabled, baseCommit: draft.baseCommit, catalogVersion: '2.0.0', carCount: 1, verifiedCount: 0,
  });
  async function write(page: Page, name: string, keys: string[]) {
    const count = keys.length + 1;
    await act(async () => {
      clickElement(page.field(name));
      await vi.waitFor(() => expect(keys).toHaveLength(count), { interval: 5 });
    });
  }

  const listed = (...items: SubmissionSummary[]) => makeJsonResponse(200, { items, total: items.length });

  it.each(['keywords-input', 'evidence-caption-input', 'review-reason-input'])(
    '返回主站前确认未保存的 %s，取消后输入仍在，确认不会写入', async name => {
      const item = name === 'review-reason-input' ? makeSampleSubmission() : draft;
      const writes: string[] = [];
      const page = await openPage(item, (path, init) => {
        if (init.method && init.method !== 'GET') writes.push(path);
        return path === 'health' ? health() : makeJsonResponse(200, item);
      });
      const leaving = () => page.document.dispatchEvent(new FakeEvent('beforeunload', { cancelable: true }));
      try {
        expect(leaving()).toBe(true);
        await act(async () => setInputValue(page.field(name), '本页尚未保存'));
        expect(leaving()).toBe(false);
        await act(async () => clickElement(page.back));
        expect(page.leave).not.toHaveBeenCalled();
        expect(page.field('unsaved-switch-guard').textContent).toContain('返回主站目录');
        await page.click('cancel-switch-btn');
        expect(page.field(name).value).toBe('本页尚未保存');
        await act(async () => clickElement(page.back));
        await page.click('confirm-switch-btn');
        expect(page.leave).toHaveBeenCalledTimes(1);
        expect(writes).toEqual([]);
      } finally { await page.close(); }
      expect(leaving()).toBe(true);
    });

  it('浏览器后退取消时保留工作台输入，不干预本页弹窗的历史，不把草稿写入历史', async () => {
    const page = await openPage(draft, path => path === 'health' ? health() : makeJsonResponse(200, draft));
    const { traverse } = page;
    const restore = vi.spyOn(window.history, 'pushState').mockImplementation(() => {
      window.location.pathname = '/workbench';
    });
    try {
      await act(async () => setInputValue(page.field('keywords-input'), '不能写入历史'));
      page.document.dispatchEvent(new FakeEvent('popstate'));
      expect(traverse).toHaveBeenCalledTimes(1);
      expect(window.confirm).not.toHaveBeenCalled();
      window.location.pathname = '/';
      page.document.dispatchEvent(new FakeEvent('popstate'));
      expect(traverse).toHaveBeenCalledTimes(1);
      expect(restore).toHaveBeenCalledWith(null, '', 'http://127.0.0.1:5173/workbench');
      expect(page.field('keywords-input').value).toBe('不能写入历史');
      vi.mocked(window.confirm).mockReturnValueOnce(true);
      window.location.pathname = '/';
      page.document.dispatchEvent(new FakeEvent('popstate'));
      expect(traverse).toHaveBeenCalledTimes(2);
      expect(restore).toHaveBeenCalledTimes(1);
    } finally { restore.mockRestore(); await page.close(); }
  });

  it.each(['退出登录', '切换账号'])('主动%s前可取消放弃未保存的输入，确认后清空旧编辑区', async action => {
    const writes: string[] = [];
    const other = { ...reviewer, userId: 'reviewer_b', displayName: '另一位审核员' };
    const page = await openPage(draft, (path, init) => {
      if (path === 'health') return health();
      if (init.method === 'POST') {
        writes.push(path);
        return makeJsonResponse(200, { authenticated: false });
      }
      return makeJsonResponse(200, draft);
    }, path => path === 'session' ? makeJsonResponse(200, {
      authenticated: true, user: reviewer, accounts: [reviewer, other], csrfToken: 'test',
    }) : undefined);
    const leave = () => action === '退出登录' ? page.click('logout-btn') :
      act(async () => { setSelectValue(page.field('account-switcher'), other.userId); });
    try {
      await act(async () => setInputValue(page.field('keywords-input'), '未保存的草稿内容'));
      await leave();
      expect(window.confirm).toHaveBeenCalledWith(expect.stringContaining(action));
      expect(writes).toEqual([]);
      expect(page.field('keywords-input').value).toBe('未保存的草稿内容');
      vi.mocked(window.confirm).mockReturnValueOnce(true);
      await leave();
      expect(writes).toEqual([action === '退出登录' ? 'auth/logout' : 'auth/login']);
      expect(page.field('keywords-input')).toBeNull();
    } finally { await page.close(); }
  });

  it('正在保存时不能直接返回或后退，收到有效回执后解除离开保护', async () => {
    const keys: string[] = [];
    const save = makeDeferred<Response>();
    const saved = { ...draft, version: 2, carPayload: makeSampleCar({ keywords: ['测试修改'] }) };
    const page = await openPage(draft, (path, init) => {
      if (path === 'health') return health();
      if (init.method !== 'PUT') return makeJsonResponse(200, draft);
      keys.push(new Headers(init.headers).get('Idempotency-Key')!);
      return save.promise;
    }, path => path.startsWith('submissions?') ? listed(keys.length ? saved : draft) : undefined);
    try {
      await act(async () => setInputValue(page.field('keywords-input'), '测试修改'));
      await write(page, 'save-draft-btn', keys);
      expect(page.back.disabled).toBe(true);
      const back = new FakeEvent('popstate');
      window.location.pathname = '/';
      page.document.dispatchEvent(back);
      expect(page.traverse).not.toHaveBeenCalled();
      expect(window.confirm).not.toHaveBeenCalled();
      window.location.pathname = '/workbench';
      await act(async () => save.resolve(makeJsonResponse(200, saved)));
      expect(page.document.dispatchEvent(new FakeEvent('beforeunload', { cancelable: true }))).toBe(true);
      page.document.dispatchEvent(new FakeEvent('popstate'));
      expect(page.traverse).toHaveBeenCalledOnce();
      await act(async () => clickElement(page.back));
      expect(page.leave).toHaveBeenCalledOnce();
      expect(keys).toHaveLength(1);
    } finally { await page.close(); }
  });

  it.each(['账号', '角色', '会话'])('刷新发现其他标签页已换%s，清空原编辑区和待执行的切换', async change => {
    let changed = false;
    const newUser = { ...reviewer, displayName: '新登录身份', userId: change === '账号' ? 'other' : reviewer.userId,
      role: change === '角色' ? 'contributor' : reviewer.role };
    const page = await openPage(draft, path => path === 'health' ? health() : makeJsonResponse(200, draft), path => {
      if (!changed) return;
      if (path === 'session') return makeJsonResponse(200, {
        authenticated: true, user: newUser, accounts: [newUser], csrfToken: change === '会话' ? 'rotated' : 'test',
      });
      if (path.startsWith('submissions?')) return listed();
    });
    try {
      await act(async () => { setInputValue(page.field('keywords-input'), '上个会话未保存的内容'); });
      await page.refresh();
      expect(page.field('keywords-input').value).toBe('上个会话未保存的内容');
      await page.click('queue-item-' + draft.id);
      expect(page.field('confirm-switch-btn')).not.toBeNull();
      changed = true;
      await page.refresh();
      expect(page.container.textContent).toContain('新登录身份');
      expect(page.field('confirm-switch-btn')).toBeNull();
      expect(page.field('car-draft-editor')).toBeNull();
      expect(page.field('queue-item-' + draft.id)).toBeNull();
    } finally { await page.close(); }
  });

  it('列表刷新时发现原账号已退出并重新登录，迟到的原会话保存回执不能恢复旧稿', async () => {
    const session = makeDeferred<Response>();
    const save = makeDeferred<Response>();
    const keys: string[] = [];
    let refreshing = false;
    const page = await openPage(draft, (path, init) => {
      if (path === 'health') return health();
      if (init.method !== 'PUT') return makeJsonResponse(200, draft);
      keys.push(new Headers(init.headers).get('Idempotency-Key')!);
      return save.promise;
    }, path => {
      if (!refreshing) return;
      if (path === 'session') return session.promise;
      if (path.startsWith('submissions?')) return listed();
    });
    try {
      refreshing = true;
      await page.refresh();
      await write(page, 'save-draft-btn', keys);
      await act(async () => session.resolve(makeJsonResponse(200, {
        authenticated: true, user: reviewer, accounts: [reviewer], csrfToken: 'new-login',
      })));
      await act(async () => save.resolve(makeJsonResponse(200, { ...draft, version: 2 })));
      expect(page.field('car-draft-editor')).toBeNull();
      expect(page.container.textContent).not.toContain('草稿已保存');
      expect(keys).toHaveLength(1);
    } finally { await page.close(); }
  });

  it('保存前已发出的列表不能撤销写后刷新，回查到旧修订或内容矛盾时保留原页', async () => {
    const delayed = makeDeferred<Response>();
    const keys: string[] = [];
    let detail = draft;
    const saved = { ...draft, version: 2, carPayload: makeSampleCar({ keywords: ['更新后的内容'] }) };
    let lists = 0;
    const page = await openPage(draft, (path, init) => {
      if (path === 'health') return health();
      if (init.method !== 'PUT') return makeJsonResponse(200, detail);
      keys.push(new Headers(init.headers).get('Idempotency-Key')!);
      return makeJsonResponse(200, saved);
    }, path => {
      if (path.startsWith('submissions?')) {
        if (++lists === 2) return delayed.promise;
        if (lists === 3) return listed(saved);
      }
    });
    try {
      await page.refresh();
      await act(async () => { setInputValue(page.field('keywords-input'), '更新后的内容'); });
      await write(page, 'save-draft-btn', keys);
      const row = 'queue-item-' + draft.id;
      expect(page.field(row).textContent).toContain('v2');
      await act(async () => delayed.resolve(listed()));
      expect(page.field(row).textContent).toContain('v2');
      await page.refresh();
      expect(page.field(row).textContent).toContain('v2');
      for (detail of [draft, { ...saved, status: 'submitted' as const }, { ...saved, carPayload: draft.carPayload },
        { ...saved, version: 3, authorId: 'different' }]) {
        await page.click(row);
        expect(page.field('keywords-input').value).toBe('更新后的内容');
        expect(page.field('save-draft-btn')).not.toBeNull();
        expect(page.container.textContent).toContain('已读取的修订');
      }
      detail = { ...saved, version: 3, carPayload: makeSampleCar({ keywords: ['另一窗口的更新'] }) };
      await page.click(row);
      expect(page.field('keywords-input').value).toBe('另一窗口的更新');
      expect(page.field(row).textContent).toContain('v3');
      expect(keys).toHaveLength(1);
    } finally { await page.close(); }
  });

  it('列表已发现新修订时拒绝迟到的旧明细，筛选移出原单也不降低修订下限', async () => {
    const delayed = makeDeferred<Response>();
    let calls = 0;
    let lists = 0;
    const page = await openPage(draft, path => path === 'health' ? health() :
      ++calls === 2 ? delayed.promise : makeJsonResponse(200, draft), path => {
      if (path.startsWith('submissions?')) {
        if (++lists === 2) return listed({ ...draft, version: 2 });
        if (lists === 3) return listed();
      }
    });
    try {
      const row = 'queue-item-' + draft.id;
      await page.refresh();
      await page.click(row);
      await act(async () => delayed.resolve(makeJsonResponse(200, draft)));
      expect(page.container.textContent).toContain('已读取的修订');
      await page.refresh();
      expect(page.field(row)).toBeNull();
      await page.refresh();
      expect(page.field(row)).toBeNull();
    } finally { await page.close(); }
  });

  it('同一修订可进入导出暂存阶段，较晚读回的导出前状态不能恢复导出按钮', async () => {
    const approved = makeSampleSubmission({ status: 'human_approved_low_risk_ready' });
    let detail = approved;
    const methods: string[] = [];
    const page = await openPage(approved, (path, init) => {
      if (path === 'health') return health();
      methods.push(init.method!);
      return makeJsonResponse(200, detail);
    });
    try {
      detail = { ...approved, status: 'exporting_manual_pr', exportBundleName: 'candidate-example' };
      await page.click('queue-item-' + draft.id);
      expect(page.container.textContent).toContain('尚未确认导出完成');
      expect(page.field('export-btn')).toBeNull();
      detail = approved;
      await act(async () => clickElement(page.container.querySelectorAll('button').find(b => b.textContent === '重新读取导出状态')!));
      expect(page.container.textContent).toContain('重新读取导出状态');
      expect(page.field('export-btn')).toBeNull();
      expect(methods).toEqual(['GET', 'GET', 'GET']);
    } finally { await page.close(); }
  });

  it.each(['exporting_manual_pr', 'exported_for_manual_pr'] as const)(
    '列表发现另一窗口的 %s 时，旧详情只能重读，摘要不能代替完成回执', async status => {
      const approved = makeSampleSubmission({ status: 'human_approved_low_risk_ready' });
      const pending = { ...approved, status: 'exporting_manual_pr' as const,
        exportBundleName: 'candidate-pkg-20261214T000700Z-111111111111' };
      const completed = { ...pending, status: 'exported_for_manual_pr' as const, version: approved.version + 1 };
      const latest = status === 'exporting_manual_pr' ? pending : completed;
      let detail = approved;
      let rows: SubmissionSummary[] = [approved];
      const methods: string[] = [];
      const page = await openPage(approved, (path, init) => {
        if (path === 'health') return health();
        methods.push(init.method!);
        return makeJsonResponse(200, detail);
      }, path => path.startsWith('submissions?') ? listed(...rows) : undefined);
      const reread = () => act(async () => clickElement(
        page.container.querySelectorAll('button').find(b => b.textContent === '重新读取导出状态')!));
      const expectReadOnly = () => {
        expect(!!page.field('export-btn')).toBe(false);
        expect(page.field('structured-diff').textContent).toContain('当前状态：导出待确认');
        expect(page.field('review-action-panel').textContent).toContain('重新读取导出状态');
        expect(page.field('review-action-panel').textContent).not.toContain(completed.exportBundleName);
      };
      try {
        expect(page.field('export-btn')).not.toBeNull();
        rows = [latest];
        await page.refresh();
        expectReadOnly();
        await reread(); // The detail endpoint is still behind the list.
        expectReadOnly();
        rows = [];
        await page.refresh();
        expect(page.field('queue-item-' + approved.id)).toBeNull();
        rows = [approved];
        await page.refresh(); // A stale page cannot make the original revision exportable.
        expectReadOnly();
        detail = latest;
        await reread();
        if (status === 'exporting_manual_pr') {
          expectReadOnly();
          rows = [completed];
          await page.refresh();
          expectReadOnly();
          detail = completed;
          await reread();
        }
        expect(page.field('structured-diff').textContent).toContain('当前状态：已导出候选包');
        expect(page.field('review-action-panel').textContent).toContain(completed.exportBundleName);
        expect(page.field('export-btn')).toBeNull();
        expect(page.field('review-action-panel').textContent).not.toContain('重新读取导出状态');
        expect(methods).toEqual(status === 'exporting_manual_pr' ? ['GET', 'GET', 'GET', 'GET'] : ['GET', 'GET', 'GET']);
      } finally { await page.close(); }
    });

  it('复核刚通过就收到同版导出待确认时，只保留重读入口并清除旧提示', async () => {
    const submitted = makeSampleSubmission({ assignedReviewerId: reviewer.userId });
    const approved = { ...submitted, version: submitted.version + 1, status: 'human_approved_low_risk_ready' as const };
    const pending = { ...approved, status: 'exporting_manual_pr' as const,
      exportBundleName: 'candidate-pkg-20261214T000700Z-111111111111' };
    const writes: string[] = [];
    const page = await openPage(submitted, (path, init) => {
      if (path === 'health') return health();
      if (init.method === 'POST') { writes.push(path); return makeJsonResponse(200, approved); }
      return makeJsonResponse(200, writes.length ? pending : submitted);
    }, path => path.startsWith('submissions?') ? listed(writes.length ? pending : submitted) : undefined);
    try {
      const check = page.container.querySelectorAll('input').find(input => input.type === 'checkbox' && !input.disabled)!;
      await act(async () => { check.checked = true; clickElement(check); });
      await act(async () => setInputValue(page.field('review-reason-input'), '本页已核对'));
      await write(page, 'approve-btn', writes);
      expect(page.field('queue-item-' + submitted.id).textContent).toContain('导出待确认');
      expect(page.field('structured-diff').textContent).toContain('当前状态：导出待确认');
      expect(page.field('review-action-panel').textContent).toContain('重新读取导出状态');
      expect(page.field('export-btn')).toBeNull();
      expect(page.field('banner-info')?.textContent ?? '').not.toContain('低风险可导出');
      expect(writes).toEqual(['submissions/' + submitted.id + '/review']);
    } finally { await page.close(); }
  });

  it('本页导出回执丢失后隐藏可导出提示，只有读取原单确认未导出后才恢复按钮', async () => {
    const approved = makeSampleSubmission({ status: 'human_approved_low_risk_ready' });
    const writes: string[] = [];
    const page = await openPage(approved, (path, init) => {
      if (path === 'health') return health();
      if (init.method === 'POST') { writes.push(path); throw new Error('offline'); }
      return makeJsonResponse(200, approved);
    });
    try {
      await write(page, 'export-btn', writes);
      await page.refresh();
      expect(page.field('export-btn')).toBeNull();
      expect(page.field('queue-item-' + approved.id).textContent).toContain('导出待确认');
      expect(page.field('structured-diff').textContent).toContain('当前状态：导出待确认');
      await act(async () => clickElement(page.container.querySelectorAll('button').find(b => b.textContent === '重新读取导出状态')!));
      expect(page.field('export-btn')).not.toBeNull();
      expect(page.field('queue-item-' + approved.id).textContent).toContain('低风险可导出');
      expect(writes).toEqual(['submissions/' + approved.id + '/export']);
    } finally { await page.close(); }
  });

  it('保存保留待上传的图片，送审须确认，失败仍可处理，成功再撤回不能上传隐藏的旧图', async () => {
    let current = draft;
    const writes: string[] = [];
    const page = await openPage(current, (path, init) => {
      if (path === 'health') return health();
      if (init.method !== 'GET') {
        const action = init.method === 'PUT' ? 'save' : path.split('/').at(-1)!;
        writes.push(action);
        if (action === 'submit' && writes.length === 2) throw new Error('offline');
        current = { ...current, version: current.version + 1, status: action === 'submit' ? 'submitted' : 'draft' };
      }
      return makeJsonResponse(200, current);
    }, path => path.startsWith('submissions?') ? listed(current) : undefined);
    try {
      const file = new File(['mock'], 'pending.webp');
      await act(async () => {
        setFileInput(page.field('evidence-file-input'), [file]);
        setInputValue(page.field('evidence-caption-input'), '尚未上传的图注');
      });
      await write(page, 'save-draft-btn', writes);
      expect(page.field('evidence-file-input').files?.[0]).toBe(file);
      await page.click('submit-draft-btn');
      expect(window.confirm).toHaveBeenCalledWith(expect.stringContaining('未上传'));
      expect(page.field('evidence-caption-input').value).toBe('尚未上传的图注');
      expect(writes).toEqual(['save']);
      vi.mocked(window.confirm).mockReturnValueOnce(true);
      await write(page, 'submit-draft-btn', writes);
      expect(page.field('evidence-file-input').files?.[0]).toBe(file);
      expect(page.field('evidence-caption-input').value).toBe('尚未上传的图注');
      vi.mocked(window.confirm).mockReturnValueOnce(true);
      await write(page, 'submit-draft-btn', writes);
      expect(page.field('evidence-file-input')).toBeNull();
      await act(async () => {
        clickElement(page.container.querySelectorAll('button').find(b => b.textContent === '撤回修改')!);
        await vi.waitFor(() => expect(writes).toContain('withdraw'), { interval: 5 });
      });
      expect(page.field('evidence-caption-input').value).toBe('');
      expect(page.field('evidence-file-input').files?.length ?? 0).toBe(0);
      await act(async () => setInputValue(page.field('evidence-caption-input'), '撤回后重填图注'));
      await page.click('upload-evidence-btn');
      expect(page.container.textContent).toContain('请选择常见图片文件');
      expect(writes).toEqual(['save', 'submit', 'submit', 'withdraw']);
    } finally { await page.close(); }
  });

  it('原单重读失败不清空图片来源，确认并成功读取后再清空', async () => {
    let broken = false;
    const page = await openPage(draft, path => path === 'health' ? health() :
      broken ? makeJsonResponse(503, {}) : makeJsonResponse(200, draft));
    try {
      await act(async () => setInputValue(page.field('evidence-source-input'), '本页待处理来源'));
      await act(async () => clickElement(page.container.querySelectorAll('button').find(b => b.textContent.includes('新增待核验车型提案'))!));
      expect(page.field('unsaved-switch-guard').textContent).toContain('新增待核验车型提案');
      await page.click('cancel-switch-btn');
      for (broken of [true, false]) {
        await page.click('queue-item-' + draft.id);
        expect(page.field('evidence-source-input').value).toBe('本页待处理来源');
        await page.click('confirm-switch-btn');
        expect(page.field('evidence-source-input').value).toBe(broken ? '本页待处理来源' : '');
      }
    } finally { await page.close(); }
  });

  it('审核意见不跨同一单的不同修订，取消释放保留原输入', async () => {
    let item = makeSampleSubmission({ assignedReviewerId: reviewer.userId });
    const writes: string[] = [];
    const page = await openPage(item, (path, init) => {
      if (path === 'health') return health();
      if (init.method === 'POST') {
        writes.push(path);
        item = { ...item, version: item.version + 1, assignedReviewerId: null };
      }
      return makeJsonResponse(200, item);
    }, path => path.startsWith('submissions?') ? listed(item) : undefined);
    try {
      const release = () => clickElement(page.container.querySelectorAll('button').find(b => b.textContent === '释放审核')!);
      await act(async () => setInputValue(page.field('review-reason-input'), '仅适用于原修订的意见'));
      await act(async () => release());
      expect(window.confirm).toHaveBeenCalledWith(expect.stringContaining('审核意见'));
      expect(writes).toHaveLength(0);
      expect(page.field('review-reason-input').value).toBe('仅适用于原修订的意见');
      item = { ...item, version: item.version + 4, title: '另一页修订后重新送审' };
      await page.click('queue-item-' + item.id);
      await page.click('confirm-switch-btn');
      expect(page.field('review-reason-input').value).toBe('');
      await act(async () => setInputValue(page.field('review-reason-input'), '本轮暂存的意见'));
      vi.mocked(window.confirm).mockReturnValueOnce(true);
      await act(async () => {
        release();
        await vi.waitFor(() => expect(writes).toHaveLength(1), { interval: 5 });
      });
      expect(page.field('review-reason-input')).toBeNull();
      item = { ...item, version: item.version + 1, assignedReviewerId: reviewer.userId };
      await page.click('queue-item-' + item.id);
      expect(page.field('review-reason-input').value).toBe('');
    } finally { await page.close(); }
  });

  it('单独勾选也受保护，审核快照过期时由审核人决定何时放弃意见并读取新状态', async () => {
    const item = makeSampleSubmission({ assignedReviewerId: reviewer.userId });
    const writes: string[] = [];
    let reads = 0;
    const page = await openPage(item, (path, init) => {
      if (path === 'health') return health();
      if (init.method === 'POST') {
        writes.push(path);
        return makeJsonResponse(409, { error: { code: 'STALE_CONFLICT' } });
      }
      return makeJsonResponse(200, ++reads === 1 ? item : { ...item, version: item.version + 1, status: 'stale_conflict' });
    });
    try {
      const check = page.container.querySelectorAll('input').find(input => input.type === 'checkbox' && !input.disabled)!;
      await act(async () => { check.checked = true; clickElement(check); });
      await page.click('queue-item-' + item.id);
      expect(page.field('unsaved-switch-guard')).not.toBeNull();
      await page.click('cancel-switch-btn');
      expect(check.checked).toBe(true);
      await act(async () => setInputValue(page.field('review-reason-input'), '原快照核对说明'));
      await write(page, 'approve-btn', writes);
      expect(page.field('unsaved-switch-guard').textContent).toContain('重新读取已变化的原单');
      expect(reads).toBe(1);
      expect(check.checked).toBe(true);
      expect(page.field('review-reason-input').value).toBe('原快照核对说明');
      await page.click('confirm-switch-btn');
      expect(reads).toBe(2);
      expect(page.field('review-reason-input')).toBeNull();
      expect(writes).toEqual(['submissions/' + item.id + '/review']);
    } finally { await page.close(); }
  });

  it('图片回执丢失保留原文件和说明，重试成功后拒绝旧详情，只读回查后恢复编辑', async () => {
    const keys: string[] = [];
    const asset = {
      assetId: 'ev_12345678901234567890', carId: draft.targetCarId, category: 'spec-sheet', caption: '核对图',
      boundFieldPath: 'price.note', sourceNote: '资料页', previewUrl: '/api/workbench/evidence/ev_12345678901234567890',
      canonicalUrl: '/images/evidence/synth-ui-car-2026/ev-aaaaaaaaaaaaaaaa.webp',
      repoRelPath: 'public/images/evidence/synth-ui-car-2026/ev-aaaaaaaaaaaaaaaa.webp',
      width: 10, height: 10, sizeBytes: 16, sha256: 'a'.repeat(64), createdAt: draft.updatedAt,
    };
    let updated = false;
    const page = await openPage(draft, (path, init) => {
      if (path === 'health') return health();
      if (path.endsWith('/evidence')) {
        keys.push(new Headers(init.headers).get('Idempotency-Key')!);
        if (keys.length === 1) throw new Error('offline');
        return makeJsonResponse(201, { ...asset, submissionId: draft.id, submissionVersion: 2 });
      }
      return makeJsonResponse(200, updated ? { ...draft, version: 2, evidenceAssets: [asset] } : draft);
    });
    try {
      vi.stubGlobal('FileReader', class {
        result = 'data:image/webp;base64,SGVsbG8=';
        onload?: () => void;
        readAsDataURL() { this.onload?.(); }
      });
      const file = new File(['Hello'], 'demo.webp');
      await act(async () => {
        setFileInput(page.field('evidence-file-input'), [file]);
        setInputValue(page.field('evidence-caption-input'), '核对图');
        setInputValue(page.field('evidence-source-input'), '资料页');
      });
      await write(page, 'upload-evidence-btn', keys);
      expect(page.container.textContent).toContain('暂时无法确认操作结果');
      await act(async () => {
        clickElement(page.container.querySelectorAll('button').find(button => button.getAttribute('aria-label') === '收起错误提示')!);
      });
      expect(page.container.textContent).not.toContain('暂时无法确认操作结果');
      expect(keys).toHaveLength(1);
      expect(page.field('evidence-caption-input').value).toBe('核对图');
      expect(page.field('evidence-source-input').value).toBe('资料页');
      await write(page, 'upload-evidence-btn', keys);
      expect(keys[0]).toMatch(/^ev-upload-/);
      expect(keys[1]).toBe(keys[0]);
      expect(page.field('evidence-caption-input').value).toBe('');
      expect(page.container.textContent).toContain('图片已上传');
      updated = true;
      await act(async () => {
        clickElement(page.container.querySelectorAll('button').find(button => button.textContent === '重新读取图片变更')!);
      });
      expect(page.container.textContent).toContain('已上传 1 张');
      expect(page.container.textContent).not.toContain('重新读取图片变更');
      expect(keys).toHaveLength(2);
    } finally { await page.close(); }
  });

  it('审核回执缺失保留意见，重试同一请求，确认后不再显示旧操作', async () => {
    const keys: string[] = [];
    const submitted = makeSampleSubmission();
    const page = await openPage(submitted, (path, init) => {
      if (path === 'health') return health();
      if (!path.endsWith('/review')) return makeJsonResponse(200, submitted);
      keys.push(new Headers(init.headers).get('Idempotency-Key')!);
      return makeJsonResponse(200, keys.length === 1 ? {} : {
        ...submitted, status: 'changes_requested', version: 3, lastReviewReason: '补充范围',
      });
    });
    try {
      await act(async () => { setInputValue(page.field('review-reason-input'), '补充范围'); });
      await write(page, 'request-changes-btn', keys);
      expect(page.field('review-reason-input').value).toBe('补充范围');
      await write(page, 'request-changes-btn', keys);
      expect(keys[0]).toBeTruthy();
      expect(keys[0]).toBe(keys[1]);
      expect(page.field('review-reason-input')).toBeNull();
      expect(page.container.textContent).toContain('审核操作已完成');
    } finally { await page.close(); }
  });

  it('开关回执丢失时只读核对，失败可再次读取，不自动重复切换', async () => {
    let writes = 0;
    let reads = 0;
    const page = await openPage(draft, path => {
      if (path === 'health') return ++reads === 2 ? makeJsonResponse(200, {}) : health(!writes);
      if (path === 'admin/kill-switch') {
        ++writes;
        return makeJsonResponse(200, {});
      }
      return makeJsonResponse(200, draft);
    });
    try {
      await page.click('toggle-kill-switch');
      expect(page.container.textContent).toContain('没有收到完整的开关回执');
      expect(page.field('kill-switch-badge').textContent).toContain('状态未知');
      expect(page.field('toggle-kill-switch')).toBeNull();
      await act(async () => {
        clickElement(page.container.querySelectorAll('button').find(button => button.textContent === '重新读取开关状态')!);
      });
      expect(page.field('kill-switch-badge').textContent).toContain('已闭锁');
      expect([writes, reads]).toEqual([1, 3]);
    } finally { await page.close(); }
  });
});

describe('Stage 08 PR-2: AiCandidatePanel rules, side-by-side adoption, and pure-manual fallback', () => {
  it('enforces exact field adoption policy and rejects downgraded, partial, visual, and read-only items', () => {
    const baseDraft = makeSampleCar();

    // Ready count -> adoptable
    const countItem = makeAiItem({
      targetFieldKey: 'hardware.airbags.baseCount',
      target: { fieldKey: 'hardware.airbags.baseCount' },
      effectiveResult: { kind: 'count', value: 'known', count: 8 },
    });
    expect(canAdoptCandidateToForm(countItem)).toBe(true);
    const appliedCount = applyAiCandidateToDraft(baseDraft, countItem);
    expect(appliedCount?.nextDraft.hardware.airbags.baseCount).toBe(8);
    expect(baseDraft.hardware.airbags.baseCount).toBe(6); // original untouched

    // Ready curtainStandard=standard -> adopts true and emits gentle curtainType check hint (does NOT force full)
    const curtainItem = makeAiItem({
      targetFieldKey: 'hardware.airbags.curtainStandard',
      target: { fieldKey: 'hardware.airbags.curtainStandard' },
      effectiveResult: { kind: 'availability', value: 'standard' },
    });
    expect(canAdoptCandidateToForm(curtainItem)).toBe(true);
    const appliedCurtain = applyAiCandidateToDraft(baseDraft, curtainItem);
    expect(appliedCurtain?.nextDraft.hardware.airbags.curtainStandard).toBe(true);
    expect(appliedCurtain?.hint).toContain('侧气帘形态');
    expect(appliedCurtain?.hint).toContain('完整贯穿 / 短气帘 / 待核实');
    expect(appliedCurtain?.hint).not.toContain('设为 full');

    // Ready availability absent -> adopts false
    const kneeAbsent = makeAiItem({
      targetFieldKey: 'hardware.airbags.knee',
      target: { fieldKey: 'hardware.airbags.knee' },
      effectiveResult: { kind: 'availability', value: 'absent' },
    });
    expect(canAdoptCandidateToForm(kneeAbsent)).toBe(true);
    expect(applyAiCandidateToDraft(baseDraft, kneeAbsent)?.nextDraft.hardware.airbags.knee).toBe(false);

    // Ready curtainType full/short -> adoptable
    const shapeItem = makeAiItem({
      targetFieldKey: 'hardware.airbags.curtainType',
      target: { fieldKey: 'hardware.airbags.curtainType' },
      effectiveResult: { kind: 'shape', value: 'full' },
    });
    expect(canAdoptCandidateToForm(shapeItem)).toBe(true);
    expect(applyAiCandidateToDraft(baseDraft, shapeItem)?.nextDraft.hardware.airbags.curtainType).toBe('full');

    // Partial availability -> forbidden from one-click adoption
    const partialItem = makeAiItem({
      targetFieldKey: 'hardware.activeSafety.l2Standard',
      target: { fieldKey: 'hardware.activeSafety.l2Standard' },
      effectiveResult: { kind: 'availability', value: 'partial', mode: 'high_trim' },
    });
    expect(canAdoptCandidateToForm(partialItem)).toBe(false);
    expect(applyAiCandidateToDraft(baseDraft, partialItem)).toBeNull();

    // Downgraded with ruleFlags -> forbidden
    const downgraded = makeAiItem({
      ruleFlags: ['CONDITIONAL'],
      effectiveResult: { kind: 'count', value: 'unknown' },
    });
    expect(canAdoptCandidateToForm(downgraded)).toBe(false);

    // Visual icon table -> forbidden
    const visual = makeAiItem({
      extractability: 'visual_icon_table',
      status: 'manual_visual_required',
      effectiveResult: { kind: 'availability', value: 'unknown' },
      rawResult: null,
      locator: null,
    });
    expect(canAdoptCandidateToForm(visual)).toBe(false);

    // Read-only high-sensitivity fields (crashTests, blindSpotWarning, safetyProfile) -> forbidden
    for (const roField of [
      'crashTests',
      'crashTests.domesticDiffNote',
      'hardware.activeSafety.blindSpotWarning',
      'safetyProfile',
    ]) {
      const roItem = makeAiItem({
        targetFieldKey: roField,
        target: roField.startsWith('crashTests') ? { fieldKey: roField, reportKey: 'Euro-NCAP:54321' } : { fieldKey: roField },
        effectiveResult: roField.startsWith('crashTests')
          ? { kind: 'report', value: 'confirmed' }
          : { kind: 'availability', value: 'standard' },
      });
      expect(canAdoptCandidateToForm(roItem)).toBe(false);
    }
  });

  it('defaults to lightweight collapsed entry when no AI candidates exist (zero manual disruption)', () => {
    const html = renderToStaticMarkup(
      createElement(AiCandidatePanel, {
        submissionId: 'sub_5555555555555555',
        batches: [],
        baseCommitMismatch: false,
        editable: true,
        busy: false,
        serverError: null,
        expanded: false,
        onExpandedChange: () => {},
        onImport: async () => true,
        onAdoptToForm: async () => {},
        onDispose: async () => {},
      }),
    );
    expect(html).toContain('wb-ai-panel-collapsed');
    expect(html).toContain('导入 AI 候选包（可选）');
    expect(html).not.toContain('wb-ai-json-input');
  });

  it('supports interactive import, side-by-side adoption marking isDirty without auto-save, disabling non-adoptable items, disposal, and error isolation', async () => {
    const dom = installFakeDom();
    const { createRoot } = await import('react-dom/client');
    const root = createRoot(dom.container as unknown as HTMLElement);
    const origFetch = globalThis.fetch;

    const contribA: WorkbenchAccount = {
      userId: 'contrib_a',
      displayName: '贡献者 A',
      role: 'contributor',
      authProvider: 'demo_local',
    };
    const draftSub = makeSampleSubmission({
      id: 'sub_5555555555555555',
      title: 'AI 并排核对测试草稿',
      authorId: 'contrib_a',
      participantUserIds: ['contrib_a'],
      status: 'draft',
      version: 1,
    });

    const itemCount = makeAiItem({
      itemPk: 'aii_00000000000000000001',
      itemId: 'cand_001',
      questionId: 'q_count',
      targetFieldKey: 'hardware.airbags.baseCount',
      target: { fieldKey: 'hardware.airbags.baseCount' },
      effectiveResult: { kind: 'count', value: 'known', count: 7 },
      rawResult: { kind: 'count', value: 'known', count: 7 },
      locator: { page: 4, section: '安全配置', excerpt: '最低配标配 7 个气囊' },
    });
    const itemCurtain = makeAiItem({
      itemPk: 'aii_00000000000000000002',
      itemId: 'cand_002',
      questionId: 'q_curtain',
      targetFieldKey: 'hardware.airbags.curtainStandard',
      target: { fieldKey: 'hardware.airbags.curtainStandard' },
      effectiveResult: { kind: 'availability', value: 'standard' },
      rawResult: { kind: 'availability', value: 'standard' },
      locator: { page: 5, section: '气囊表', excerpt: '前后排贯穿式侧气帘标配' },
    });
    const itemDowngraded = makeAiItem({
      itemPk: 'aii_00000000000000000003',
      itemId: 'cand_003',
      questionId: 'q_down',
      targetFieldKey: 'hardware.activeSafety.aebStandard',
      target: { fieldKey: 'hardware.activeSafety.aebStandard' },
      effectiveResult: { kind: 'availability', value: 'unknown' },
      rawResult: { kind: 'availability', value: 'standard' },
      ruleFlags: ['CONDITIONAL'],
      conflictReasons: ['CONDITIONAL'],
      fallbackMessage: '已触发规则降级，请对照原件第8页人工核对',
      adoptableToForm: false,
    });
    const itemVisual = makeAiItem({
      itemPk: 'aii_00000000000000000004',
      itemId: 'cand_004',
      questionId: 'q_visual',
      targetFieldKey: 'hardware.airbags.knee',
      target: { fieldKey: 'hardware.airbags.knee' },
      extractability: 'visual_icon_table',
      status: 'manual_visual_required',
      effectiveResult: { kind: 'availability', value: 'unknown' },
      rawResult: null,
      locator: null,
      conflictReasons: ['VISUAL_ICON_TABLE'],
      fallbackMessage: '本页为图标或色点装备表，请打开原件第12页人工核填',
      adoptableToForm: false,
    });
    const itemCrash = makeAiItem({
      itemPk: 'aii_00000000000000000005',
      itemId: 'cand_005',
      questionId: 'q_crash',
      targetFieldKey: 'crashTests',
      target: { fieldKey: 'crashTests', reportKey: 'Euro-NCAP:54321' },
      effectiveResult: { kind: 'report', value: 'confirmed' },
      rawResult: { kind: 'report', value: 'confirmed' },
      locator: { page: 1, section: 'Overview', excerpt: 'Euro NCAP 2026 Test Trim' },
      reportFacts: {
        testMarket: 'EU',
        testYear: 2026,
        sampleModelYear: 2026,
        sampleTrim: 'Test Trim',
        protocolVersion: 'Euro NCAP 2026',
        dimensions: ['碰撞防护', '撞后救援'],
      },
      adoptableToForm: false,
    });

    const allItems = [itemCount, itemCurtain, itemDowngraded, itemVisual, itemCrash];
    let savedBatches: AiCandidateBatch[] = [];
    const disposeCalls: Array<{ itemPk: string; disposition: string; note?: string; csrf?: string; idem?: string }> = [];
    let draftPutCalled = false;
    let draftSubmitCalled = false;

    globalThis.fetch = (async (input: RequestInfo | URL, init?: RequestInit) => {
      const url = String(input);
      const method = (init?.method ?? 'GET').toUpperCase();
      const headers = (init?.headers ?? {}) as Record<string, string>;

      if (url.endsWith('/api/workbench/health')) {
        return makeJsonResponse(200, {
          enabled: true,
          baseCommit: '5802ddcfcb3d169017a32cffdfd0832d294cf108',
          catalogVersion: '2.0.0',
          catalogUpdatedAt: '2026-12-08',
          carCount: 1,
          verifiedCount: 0,
          v1Policy: 'strict-unverified-non-safety-only',
          syntheticDemoMode: true,
        });
      }
      if (url.endsWith('/api/workbench/session')) {
        return makeJsonResponse(200, {
          authenticated: true,
          user: contribA,
          csrfToken: 'csrf-contrib-a',
          accounts: [contribA],
        });
      }
      if (url.endsWith('/api/workbench/catalog')) {
        return makeJsonResponse(200, {
          baseCommit: '5802ddcfcb3d169017a32cffdfd0832d294cf108',
          baseCatalogJsonSha256: 'a'.repeat(64),
          version: '2.0.0',
          updatedAt: '2026-12-08',
          cars: [makeSampleCar()],
        });
      }
      if (url.includes('/api/workbench/submissions?')) {
        return makeJsonResponse(200, { items: [draftSub], total: 1, page: 1, pageSize: 20 });
      }
      if (url.endsWith(`/api/workbench/submissions/${draftSub.id}`) && method === 'GET') {
        return makeJsonResponse(200, draftSub);
      }
      if (url.endsWith(`/api/workbench/submissions/${draftSub.id}`) && method === 'PUT') {
        draftPutCalled = true;
        return makeJsonResponse(200, draftSub);
      }
      if (url.endsWith(`/api/workbench/submissions/${draftSub.id}/submit`) && method === 'POST') {
        draftSubmitCalled = true;
        return makeJsonResponse(200, draftSub);
      }
      if (url.endsWith(`/api/workbench/submissions/${draftSub.id}/ai-candidates`) && method === 'GET') {
        return makeJsonResponse(200, {
          submissionId: draftSub.id,
          targetCarId: draftSub.targetCarId,
          activeBaseCommit: draftSub.baseCommit,
          baseCommitMismatch: savedBatches.some((b) => b.baseCommitMismatch),
          batches: savedBatches,
        });
      }
      if (url.endsWith(`/api/workbench/submissions/${draftSub.id}/ai-candidates`) && method === 'POST') {
        const rawText = String(init?.body ?? '');
        if (rawText.includes('WRONG_CAR_TRIGGER')) {
          return makeJsonResponse(400, {
            error: {
              code: 'INVALID_CANDIDATE',
              message: 'AI candidate bundle targetCarId does not match submission targetCarId',
              details: { reasonCode: 'CROSS_CAR_CANDIDATE' },
            },
          });
        }
        const batch = makeAiBatch(allItems.map((it) => ({ ...it })));
        savedBatches = [batch];
        return makeJsonResponse(201, {
          submissionId: draftSub.id,
          targetCarId: draftSub.targetCarId,
          activeBaseCommit: draftSub.baseCommit,
          baseCommitMismatch: true,
          batch,
        });
      }
      const dispMatch = url.match(/\/ai-candidates\/(aii_[0-9a-f]+)\/dispose$/);
      if (dispMatch && method === 'POST') {
        const itemPk = dispMatch[1];
        const body = JSON.parse(String(init?.body ?? '{}'));
        disposeCalls.push({
          itemPk,
          disposition: body.disposition,
          note: body.note,
          csrf: headers['X-CSRF-Token'],
          idem: headers['Idempotency-Key'],
        });
        const found = allItems.find((it) => it.itemPk === itemPk)!;
        const updated: AiCandidateItem = {
          ...found,
          disposition: body.disposition,
          dispositionNote: body.note ?? '',
          disposedBy: 'contrib_a',
          disposedAt: '2026-12-15T02:10:00Z',
        };
        return makeJsonResponse(200, { submissionId: draftSub.id, item: updated });
      }
      return makeJsonResponse(404, { error: { code: 'NOT_FOUND', message: url } });
    }) as typeof fetch;

    try {
      await act(async () => {
        root.render(createElement(WorkbenchApp, { onBackToCatalog: () => {} }));
      });
      const subBtn = dom.container.querySelectorAll('button').find((b) => b.textContent.includes('AI 并排核对测试草稿'));
      await act(async () => {
        clickElement(subBtn!);
      });

      // (1) Default collapsed when no candidates exist
      expect(dom.container.querySelector('[data-testid="wb-ai-panel-collapsed"]')).not.toBeNull();
      expect(dom.container.querySelector('[data-testid="wb-ai-panel"]')).toBeNull();

      // (2) Expand panel and import valid bundle
      await act(async () => {
        clickElement(dom.container.querySelector('[data-testid="wb-ai-toggle-btn"]')!);
      });
      expect(dom.container.querySelector('[data-testid="wb-ai-panel"]')).not.toBeNull();

      await act(async () => {
        setInputValue(dom.container.querySelector('[data-testid="wb-ai-json-input"]')!, '{"valid":"bundle"}');
      });
      await act(async () => {
        clickElement(dom.container.querySelector('[data-testid="wb-ai-import-btn"]')!);
      });

      // Side-by-side excerpts, baseCommit mismatch warning, downgrade alert, visual hint, read-only hint rendered
      expect(dom.container.querySelector('[data-testid="wb-ai-base-mismatch-warning"]')).not.toBeNull();
      expect(dom.container.querySelector('[data-testid="wb-ai-locator-cand_001"]')?.textContent).toContain('最低配标配 7 个气囊');
      expect(dom.container.querySelector('[data-testid="wb-ai-downgrade-cand_003"]')?.textContent).toContain('CONDITIONAL');
      expect(dom.container.querySelector('[data-testid="wb-ai-visual-hint-cand_004"]')?.textContent).toContain('原件第12页');
      expect(dom.container.querySelector('[data-testid="wb-ai-readonly-hint-cand_005"]')?.textContent).toContain('只读参考');

      // Non-adoptable items MUST have disabled adopt buttons; adoptable items enabled
      expect(dom.container.querySelector('[data-testid="wb-ai-adopt-cand_001"]')?.disabled).toBe(false);
      expect(dom.container.querySelector('[data-testid="wb-ai-adopt-cand_002"]')?.disabled).toBe(false);
      expect(dom.container.querySelector('[data-testid="wb-ai-adopt-cand_003"]')?.disabled).toBe(true);
      expect(dom.container.querySelector('[data-testid="wb-ai-adopt-cand_004"]')?.disabled).toBe(true);
      expect(dom.container.querySelector('[data-testid="wb-ai-adopt-cand_005"]')?.disabled).toBe(true);

      // (3) Adopt baseCount=7 -> updates form input & sets isDirty=true, NEVER auto-saves or auto-submits!
      expect(dom.container.querySelector('[data-testid="wb-airbags-base-count"]')?.value).toBe('6');
      await act(async () => {
        clickElement(dom.container.querySelector('[data-testid="wb-ai-adopt-cand_001"]')!);
      });
      expect(dom.container.querySelector('[data-testid="wb-airbags-base-count"]')?.value).toBe('7');
      expect(dom.container.querySelector('[data-testid="wb-dirty-draft-banner"]')).not.toBeNull();
      expect(draftPutCalled).toBe(false);
      expect(draftSubmitCalled).toBe(false);

      // (4) Adopt curtainStandard=standard -> sets true + displays curtainType=full linkage hint
      await act(async () => {
        clickElement(dom.container.querySelector('[data-testid="wb-ai-adopt-cand_002"]')!);
      });
      expect(dom.container.querySelector('[data-testid="wb-bool-curtainStandard"]')?.value).toBe('true');
      expect(dom.container.querySelector('[data-testid="wb-banner-info"]')?.textContent).toContain('侧气帘形态');
      expect(draftPutCalled).toBe(false);
      expect(draftSubmitCalled).toBe(false);

      // (5) Ignore downgraded item & mark visual item manual_filled -> calls dispose API with CSRF + Idempotency-Key
      await act(async () => {
        setInputValue(dom.container.querySelector('[data-testid="wb-ai-note-cand_003"]')!, '条件表述忽略');
      });
      await act(async () => {
        clickElement(dom.container.querySelector('[data-testid="wb-ai-ignore-cand_003"]')!);
      });
      await act(async () => {
        clickElement(dom.container.querySelector('[data-testid="wb-ai-manual-cand_004"]')!);
      });

      expect(disposeCalls.map((c) => [c.itemPk, c.disposition])).toEqual([
        ['aii_00000000000000000001', 'adopted_to_form'],
        ['aii_00000000000000000002', 'adopted_to_form'],
        ['aii_00000000000000000003', 'ignored'],
        ['aii_00000000000000000004', 'manual_filled'],
      ]);
      for (const call of disposeCalls) {
        expect(call.csrf).toBe('csrf-contrib-a');
        expect(call.idem).toBeTruthy();
      }
      expect(dom.container.querySelector('[data-testid="wb-ai-disp-badge-cand_003"]')?.textContent).toContain('已忽略');
      expect(dom.container.querySelector('[data-testid="wb-ai-disp-badge-cand_004"]')?.textContent).toContain('已人工直填');

      // (6) Import error displays sanitized code clearly WITHOUT corrupting current draft form
      await act(async () => {
        setInputValue(dom.container.querySelector('[data-testid="wb-ai-json-input"]')!, '{"targetCarId":"WRONG_CAR_TRIGGER"}');
      });
      await act(async () => {
        clickElement(dom.container.querySelector('[data-testid="wb-ai-import-btn"]')!);
      });
      expect(dom.container.querySelector('[data-testid="wb-ai-error"]')?.textContent).toContain('INVALID_CANDIDATE:CROSS_CAR_CANDIDATE');
      expect(dom.container.querySelector('[data-testid="wb-airbags-base-count"]')?.value).toBe('7');
      expect(dom.container.querySelector('[data-testid="wb-dirty-draft-banner"]')).not.toBeNull();
    } finally {
      globalThis.fetch = origFetch;
      await act(async () => {
        root.unmount();
      });
      dom.cleanup();
    }
  });

  it('reads local .json candidate file via FileReader and rejects >1 MiB files without mutating draft', async () => {
    const dom = installFakeDom();
    const { createRoot } = await import('react-dom/client');
    const root = createRoot(dom.container as unknown as HTMLElement);
    const origFileReader = globalThis.FileReader;
    const importedPayloads: string[] = [];

    class ImmediateTextFileReader {
      onload: (() => void) | null = null;
      onabort: (() => void) | null = null;
      onerror: (() => void) | null = null;
      result = '';
      abort(): void {
        this.onabort?.();
      }
      readAsText(file: File): void {
        this.result = (file as unknown as { __content?: string }).__content ?? '';
        this.onload?.();
      }
    }
    (globalThis as Record<string, unknown>).FileReader = ImmediateTextFileReader;

    try {
      await act(async () => {
        root.render(
          createElement(AiCandidatePanel, {
            submissionId: 'sub_5555555555555555',
            batches: [],
            baseCommitMismatch: false,
            editable: true,
            busy: false,
            serverError: null,
            expanded: true,
            onExpandedChange: () => {},
            onImport: async (raw) => {
              importedPayloads.push(raw);
              return true;
            },
            onAdoptToForm: async () => {},
            onDispose: async () => {},
          }),
        );
      });

      const fileInput = dom.container.querySelector('[data-testid="wb-ai-file-input"]')!;
      // Oversized > 1 MiB file rejected locally
      const bigFile = { name: 'huge.json', size: 1024 * 1024 + 10 } as unknown as File;
      await act(async () => {
        setFileInput(fileInput, [bigFile]);
      });
      expect(dom.container.querySelector('[data-testid="wb-ai-error"]')?.textContent).toContain('1 MiB');
      expect(importedPayloads).toEqual([]);

      // Valid local .json file read & passed verbatim to onImport
      const okFile = {
        name: 'bundle.json',
        size: 64,
        __content: '{"bundleKind":"stage08-ai-candidates"}',
      } as unknown as File;
      await act(async () => {
        setFileInput(fileInput, [okFile]);
      });
      expect(importedPayloads).toEqual(['{"bundleKind":"stage08-ai-candidates"}']);
      expect(dom.container.querySelector('[data-testid="wb-ai-error"]')).toBeNull();
    } finally {
      globalThis.FileReader = origFileReader;
      await act(async () => {
        root.unmount();
      });
      dom.cleanup();
    }
  });

  it('renders read-only view for submitted/non-editable submissions without import or dispose controls', () => {
    const batch = makeAiBatch([makeAiItem()], { baseCommitMismatch: false });
    const html = renderToStaticMarkup(
      createElement(AiCandidatePanel, {
        submissionId: 'sub_5555555555555555',
        batches: [batch],
        baseCommitMismatch: false,
        editable: false,
        busy: false,
        serverError: null,
        expanded: true,
        onExpandedChange: () => {},
        onImport: async () => true,
        onAdoptToForm: async () => {},
        onDispose: async () => {},
      }),
    );
    expect(html).toContain('仅可查看已导入的 AI 候选核对记录');
    expect(html).toContain('入门版标配 7 个安全气囊');
    expect(html).not.toContain('wb-ai-import-btn');
    expect(html).not.toContain('wb-ai-adopt-cand_001');
  });

  it('Blocker-02 (other field concurrent edit): preserves human edits made while adopt dispose is in-flight', async () => {
    const dom = installFakeDom();
    const { createRoot } = await import('react-dom/client');
    const root = createRoot(dom.container as unknown as HTMLElement);
    const origFetch = globalThis.fetch;

    const contribA: WorkbenchAccount = {
      userId: 'contrib_a',
      displayName: '贡献者 A',
      role: 'contributor',
      authProvider: 'demo_local',
    };
    const draftSub = makeSampleSubmission({
      id: 'sub_6666666666666666',
      title: '并行字段编辑测试草稿',
      authorId: 'contrib_a',
      participantUserIds: ['contrib_a'],
      status: 'draft',
      version: 1,
    });
    const itemBaseCount = makeAiItem({
      itemPk: 'aii_00000000000000000011',
      itemId: 'cand_001',
      targetFieldKey: 'hardware.airbags.baseCount',
      target: { fieldKey: 'hardware.airbags.baseCount' },
      effectiveResult: { kind: 'count', value: 'known', count: 7 },
      rawResult: { kind: 'count', value: 'known', count: 7 },
    });
    const batch = makeAiBatch([itemBaseCount], {
      submissionId: draftSub.id,
      baseCommitMismatch: false,
    });

    const deferredDispose = makeDeferred<Response>();
    let draftPutCalled = false;
    let draftSubmitCalled = false;

    globalThis.fetch = (async (input: RequestInfo | URL, init?: RequestInit) => {
      const url = String(input);
      const method = (init?.method ?? 'GET').toUpperCase();
      if (url.endsWith('/api/workbench/health')) {
        return makeJsonResponse(200, { enabled: true, baseCommit: draftSub.baseCommit, catalogVersion: '2.0.0', carCount: 1, verifiedCount: 0 });
      }
      if (url.endsWith('/api/workbench/session')) {
        return makeJsonResponse(200, {
          authenticated: true,
          user: contribA,
          csrfToken: 'csrf-a',
          accounts: [contribA],
        });
      }
      if (url.endsWith('/api/workbench/catalog')) {
        return makeJsonResponse(200, { cars: [makeSampleCar()] });
      }
      if (url.includes('/api/workbench/submissions?')) {
        return makeJsonResponse(200, { items: [draftSub], total: 1, page: 1, pageSize: 20 });
      }
      if (url.endsWith(`/api/workbench/submissions/${draftSub.id}`) && method === 'GET') {
        return makeJsonResponse(200, draftSub);
      }
      if (url.endsWith(`/api/workbench/submissions/${draftSub.id}`) && method === 'PUT') {
        draftPutCalled = true;
        return makeJsonResponse(200, draftSub);
      }
      if (url.endsWith(`/api/workbench/submissions/${draftSub.id}/submit`) && method === 'POST') {
        draftSubmitCalled = true;
        return makeJsonResponse(200, draftSub);
      }
      if (url.endsWith(`/api/workbench/submissions/${draftSub.id}/ai-candidates`) && method === 'GET') {
        return makeJsonResponse(200, {
          submissionId: draftSub.id,
          targetCarId: draftSub.targetCarId,
          activeBaseCommit: draftSub.baseCommit,
          baseCommitMismatch: false,
          batches: [batch],
        });
      }
      if (url.endsWith(`/ai-candidates/${itemBaseCount.itemPk}/dispose`) && method === 'POST') {
        return deferredDispose.promise;
      }
      return makeJsonResponse(404, {});
    }) as typeof fetch;

    try {
      await act(async () => {
        root.render(createElement(WorkbenchApp, { onBackToCatalog: () => {} }));
      });
      const subBtn = dom.container.querySelectorAll('button').find((b) => b.textContent.includes('并行字段编辑测试草稿'));
      await act(async () => {
        clickElement(subBtn!);
      });

      expect(dom.container.querySelector('[data-testid="wb-airbags-base-count"]')?.value).toBe('6');
      expect(dom.container.querySelector('[data-testid="wb-airbags-tested-count"]')?.value).toBe('6');

      // Click adopt baseCount=7 (stays pending)
      await act(async () => {
        clickElement(dom.container.querySelector('[data-testid="wb-ai-adopt-cand_001"]')!);
      });

      // P1-01: Only the target field (baseCount) is locked while dispose is in-flight;
      // other fields (testedCount) remain editable!
      const baseInputInFlight = dom.container.querySelector('[data-testid="wb-airbags-base-count"]')!;
      const testedInputInFlight = dom.container.querySelector('[data-testid="wb-airbags-tested-count"]')!;
      expect(baseInputInFlight.disabled).toBe(true);
      expect(testedInputInFlight.disabled).toBe(false);

      // Attempting to edit the locked baseCount while in-flight is blocked (prevents UI vs backend audit divergence)
      await act(async () => {
        setInputValue(baseInputInFlight, '8');
      });
      expect(dom.container.querySelector('[data-testid="wb-airbags-base-count"]')?.value).toBe('6');

      // While dispose is in-flight, user edits testedCount -> 9 freely
      await act(async () => {
        setInputValue(testedInputInFlight, '9');
      });
      expect(dom.container.querySelector('[data-testid="wb-airbags-tested-count"]')?.value).toBe('9');

      // Now dispose resolves -> baseCount unlocks & becomes 7 AND human testedCount=9 is preserved!
      await act(async () => {
        deferredDispose.resolve(
          makeJsonResponse(200, {
            submissionId: draftSub.id,
            item: { ...itemBaseCount, disposition: 'adopted_to_form', disposedBy: 'contrib_a' },
          }),
        );
        await Promise.resolve();
      });

      expect(dom.container.querySelector('[data-testid="wb-airbags-base-count"]')?.disabled).toBe(false);
      expect(dom.container.querySelector('[data-testid="wb-airbags-base-count"]')?.value).toBe('7');
      expect(dom.container.querySelector('[data-testid="wb-airbags-tested-count"]')?.value).toBe('9');
      expect(dom.container.querySelector('[data-testid="wb-dirty-draft-banner"]')).not.toBeNull();
      expect(draftPutCalled).toBe(false);
      expect(draftSubmitCalled).toBe(false);
    } finally {
      globalThis.fetch = origFetch;
      await act(async () => {
        root.unmount();
      });
      dom.cleanup();
    }
  });

  it('P1-01 (in-flight lock failure rollback): unlocks target input and keeps original value when dispose fails', async () => {
    const dom = installFakeDom();
    const { createRoot } = await import('react-dom/client');
    const root = createRoot(dom.container as unknown as HTMLElement);
    const origFetch = globalThis.fetch;

    const contribA: WorkbenchAccount = {
      userId: 'contrib_a',
      displayName: '贡献者 A',
      role: 'contributor',
      authProvider: 'demo_local',
    };
    const draftSub = makeSampleSubmission({
      id: 'sub_7777777777777777',
      title: '采纳失败解锁测试草稿',
      authorId: 'contrib_a',
      participantUserIds: ['contrib_a'],
      status: 'draft',
      version: 1,
    });
    const itemBaseCount = makeAiItem({
      itemPk: 'aii_00000000000000000022',
      itemId: 'cand_001',
      targetFieldKey: 'hardware.airbags.baseCount',
      target: { fieldKey: 'hardware.airbags.baseCount' },
      effectiveResult: { kind: 'count', value: 'known', count: 7 },
      rawResult: { kind: 'count', value: 'known', count: 7 },
    });
    const batch = makeAiBatch([itemBaseCount], {
      submissionId: draftSub.id,
      baseCommitMismatch: false,
    });

    const deferredDispose = makeDeferred<Response>();

    globalThis.fetch = (async (input: RequestInfo | URL, init?: RequestInit) => {
      const url = String(input);
      const method = (init?.method ?? 'GET').toUpperCase();
      if (url.endsWith('/api/workbench/health')) {
        return makeJsonResponse(200, { enabled: true, baseCommit: draftSub.baseCommit, catalogVersion: '2.0.0', carCount: 1, verifiedCount: 0 });
      }
      if (url.endsWith('/api/workbench/session')) {
        return makeJsonResponse(200, {
          authenticated: true,
          user: contribA,
          csrfToken: 'csrf-a',
          accounts: [contribA],
        });
      }
      if (url.endsWith('/api/workbench/catalog')) {
        return makeJsonResponse(200, { cars: [makeSampleCar()] });
      }
      if (url.includes('/api/workbench/submissions?')) {
        return makeJsonResponse(200, { items: [draftSub], total: 1, page: 1, pageSize: 20 });
      }
      if (url.endsWith(`/api/workbench/submissions/${draftSub.id}`) && method === 'GET') {
        return makeJsonResponse(200, draftSub);
      }
      if (url.endsWith(`/api/workbench/submissions/${draftSub.id}/ai-candidates`) && method === 'GET') {
        return makeJsonResponse(200, {
          submissionId: draftSub.id,
          targetCarId: draftSub.targetCarId,
          activeBaseCommit: draftSub.baseCommit,
          baseCommitMismatch: false,
          batches: [batch],
        });
      }
      if (url.endsWith(`/ai-candidates/${itemBaseCount.itemPk}/dispose`) && method === 'POST') {
        return deferredDispose.promise;
      }
      return makeJsonResponse(404, {});
    }) as typeof fetch;

    try {
      await act(async () => {
        root.render(createElement(WorkbenchApp, { onBackToCatalog: () => {} }));
      });
      const subBtn = dom.container.querySelectorAll('button').find((b) => b.textContent.includes('采纳失败解锁测试草稿'));
      await act(async () => {
        clickElement(subBtn!);
      });

      // Click adopt baseCount=7 -> target input locked while in-flight
      await act(async () => {
        clickElement(dom.container.querySelector('[data-testid="wb-ai-adopt-cand_001"]')!);
      });
      expect(dom.container.querySelector('[data-testid="wb-airbags-base-count"]')?.disabled).toBe(true);

      // Dispose fails with 503 WORKBENCH_DISABLED -> target input unlocks and retains original value 6!
      await act(async () => {
        deferredDispose.resolve(
          makeJsonResponse(503, {
            error: { code: 'WORKBENCH_DISABLED', message: 'Workbench disabled' },
          }),
        );
        await Promise.resolve();
      });

      expect(dom.container.querySelector('[data-testid="wb-airbags-base-count"]')?.disabled).toBe(false);
      expect(dom.container.querySelector('[data-testid="wb-airbags-base-count"]')?.value).toBe('6');
      expect(dom.container.querySelector('[data-testid="wb-ai-error"]')?.textContent).toContain('WORKBENCH_DISABLED');
    } finally {
      globalThis.fetch = origFetch;
      await act(async () => {
        root.unmount();
      });
      dom.cleanup();
    }
  });

  it('Blocker-03 (out-of-order responses): discards stale GET /ai-candidates resolving after a newer POST import', async () => {
    const dom = installFakeDom();
    const { createRoot } = await import('react-dom/client');
    const root = createRoot(dom.container as unknown as HTMLElement);
    const origFetch = globalThis.fetch;

    const contribA: WorkbenchAccount = {
      userId: 'contrib_a',
      displayName: '贡献者 A',
      role: 'contributor',
      authProvider: 'demo_local',
    };
    const draftSub = makeSampleSubmission({
      id: 'sub_8888888888888888',
      title: '乱序候选列表测试草稿',
      authorId: 'contrib_a',
      participantUserIds: ['contrib_a'],
      status: 'draft',
      version: 1,
    });
    const importedItem = makeAiItem({
      itemPk: 'aii_00000000000000000033',
      batchId: 'aib_00000000000000000033',
      itemId: 'cand_001',
      targetFieldKey: 'hardware.airbags.baseCount',
      target: { fieldKey: 'hardware.airbags.baseCount' },
      effectiveResult: { kind: 'count', value: 'known', count: 7 },
    });
    const importedBatch = makeAiBatch([importedItem], {
      batchId: 'aib_00000000000000000033',
      submissionId: draftSub.id,
      baseCommitMismatch: false,
    });

    const deferredInitialGet = makeDeferred<Response>();
    let aiGetCount = 0;

    globalThis.fetch = (async (input: RequestInfo | URL, init?: RequestInit) => {
      const url = String(input);
      const method = (init?.method ?? 'GET').toUpperCase();
      if (url.endsWith('/api/workbench/health')) {
        return makeJsonResponse(200, { enabled: true, baseCommit: draftSub.baseCommit, catalogVersion: '2.0.0', carCount: 1, verifiedCount: 0 });
      }
      if (url.endsWith('/api/workbench/session')) {
        return makeJsonResponse(200, {
          authenticated: true,
          user: contribA,
          csrfToken: 'csrf-a',
          accounts: [contribA],
        });
      }
      if (url.endsWith('/api/workbench/catalog')) {
        return makeJsonResponse(200, { cars: [makeSampleCar()] });
      }
      if (url.includes('/api/workbench/submissions?')) {
        return makeJsonResponse(200, { items: [draftSub], total: 1, page: 1, pageSize: 20 });
      }
      if (url.endsWith(`/api/workbench/submissions/${draftSub.id}`) && method === 'GET') {
        return makeJsonResponse(200, draftSub);
      }
      if (url.endsWith(`/api/workbench/submissions/${draftSub.id}/ai-candidates`) && method === 'GET') {
        aiGetCount += 1;
        if (aiGetCount === 1) return deferredInitialGet.promise;
        return makeJsonResponse(200, {
          submissionId: draftSub.id,
          targetCarId: draftSub.targetCarId,
          activeBaseCommit: draftSub.baseCommit,
          baseCommitMismatch: false,
          batches: [importedBatch],
        });
      }
      if (url.endsWith(`/api/workbench/submissions/${draftSub.id}/ai-candidates`) && method === 'POST') {
        return makeJsonResponse(201, {
          submissionId: draftSub.id,
          targetCarId: draftSub.targetCarId,
          activeBaseCommit: draftSub.baseCommit,
          baseCommitMismatch: false,
          batch: importedBatch,
        });
      }
      return makeJsonResponse(404, {});
    }) as typeof fetch;

    try {
      await act(async () => {
        root.render(createElement(WorkbenchApp, { onBackToCatalog: () => {} }));
      });
      const subBtn = dom.container.querySelectorAll('button').find((b) => b.textContent.includes('乱序候选列表测试草稿'));
      await act(async () => {
        clickElement(subBtn!);
      });

      // Expand panel and import a new batch while initial GET /ai-candidates is still in-flight!
      await act(async () => {
        clickElement(dom.container.querySelector('[data-testid="wb-ai-toggle-btn"]')!);
      });
      await act(async () => {
        setInputValue(dom.container.querySelector('[data-testid="wb-ai-json-input"]')!, '{"bundleKind":"stage08-ai-candidates"}');
      });
      await act(async () => {
        clickElement(dom.container.querySelector('[data-testid="wb-ai-import-btn"]')!);
      });

      // Newly imported batch & adopt button are visible
      expect(dom.container.querySelector('[data-testid="wb-ai-batch-aib_00000000000000000033"]')).not.toBeNull();
      expect(dom.container.querySelector('[data-testid="wb-ai-adopt-cand_001"]')).not.toBeNull();

      // Now stale initial GET resolves late with an empty batch list -> MUST be discarded!
      await act(async () => {
        deferredInitialGet.resolve(
          makeJsonResponse(200, {
            submissionId: draftSub.id,
            targetCarId: draftSub.targetCarId,
            activeBaseCommit: draftSub.baseCommit,
            baseCommitMismatch: false,
            batches: [],
          }),
        );
        await Promise.resolve();
      });

      // Newly imported batch & adopt button MUST still be intact!
      expect(dom.container.querySelector('[data-testid="wb-ai-batch-aib_00000000000000000033"]')).not.toBeNull();
      expect(dom.container.querySelector('[data-testid="wb-ai-adopt-cand_001"]')).not.toBeNull();
    } finally {
      globalThis.fetch = origFetch;
      await act(async () => {
        root.unmount();
      });
      dom.cleanup();
    }
  });

  it('P1-02 (post-import version-guarded full refresh): keeps both pre-existing mismatch batch A and newly imported batch B', async () => {
    const dom = installFakeDom();
    const { createRoot } = await import('react-dom/client');
    const root = createRoot(dom.container as unknown as HTMLElement);
    const origFetch = globalThis.fetch;

    const contribA: WorkbenchAccount = {
      userId: 'contrib_a',
      displayName: '贡献者 A',
      role: 'contributor',
      authProvider: 'demo_local',
    };
    const draftSub = makeSampleSubmission({
      id: 'sub_9999999999999999',
      title: '历史批次与新批次合并测试草稿',
      authorId: 'contrib_a',
      participantUserIds: ['contrib_a'],
      status: 'draft',
      version: 1,
    });

    const itemA = makeAiItem({
      itemPk: 'aii_000000000000000000aa',
      batchId: 'aib_000000000000000000aa',
      itemId: 'cand_a01',
      questionId: 'q_hist_a',
      targetFieldKey: 'hardware.airbags.curtainStandard',
      target: { fieldKey: 'hardware.airbags.curtainStandard' },
      effectiveResult: { kind: 'availability', value: 'standard' },
      rawResult: { kind: 'availability', value: 'standard' },
    });
    const batchA = makeAiBatch([itemA], {
      batchId: 'aib_000000000000000000aa',
      submissionId: draftSub.id,
      baseCommit: '2'.repeat(40),
      baseCommitMismatch: true,
    });

    const itemB = makeAiItem({
      itemPk: 'aii_000000000000000000bb',
      batchId: 'aib_000000000000000000bb',
      itemId: 'cand_b01',
      questionId: 'q_new_b',
      targetFieldKey: 'hardware.airbags.baseCount',
      target: { fieldKey: 'hardware.airbags.baseCount' },
      effectiveResult: { kind: 'count', value: 'known', count: 7 },
      rawResult: { kind: 'count', value: 'known', count: 7 },
    });
    const batchB = makeAiBatch([itemB], {
      batchId: 'aib_000000000000000000bb',
      submissionId: draftSub.id,
      baseCommit: draftSub.baseCommit,
      baseCommitMismatch: false,
    });

    const deferredInitialGet = makeDeferred<Response>();
    const deferredRefreshGet = makeDeferred<Response>();
    let aiGetCount = 0;

    globalThis.fetch = (async (input: RequestInfo | URL, init?: RequestInit) => {
      const url = String(input);
      const method = (init?.method ?? 'GET').toUpperCase();
      if (url.endsWith('/api/workbench/health')) {
        return makeJsonResponse(200, { enabled: true, baseCommit: draftSub.baseCommit, catalogVersion: '2.0.0', carCount: 1, verifiedCount: 0 });
      }
      if (url.endsWith('/api/workbench/session')) {
        return makeJsonResponse(200, {
          authenticated: true,
          user: contribA,
          csrfToken: 'csrf-a',
          accounts: [contribA],
        });
      }
      if (url.endsWith('/api/workbench/catalog')) {
        return makeJsonResponse(200, { cars: [makeSampleCar()] });
      }
      if (url.includes('/api/workbench/submissions?')) {
        return makeJsonResponse(200, { items: [draftSub], total: 1, page: 1, pageSize: 20 });
      }
      if (url.endsWith(`/api/workbench/submissions/${draftSub.id}`) && method === 'GET') {
        return makeJsonResponse(200, draftSub);
      }
      if (url.endsWith(`/api/workbench/submissions/${draftSub.id}/ai-candidates`) && method === 'GET') {
        aiGetCount += 1;
        return aiGetCount === 1 ? deferredInitialGet.promise : deferredRefreshGet.promise;
      }
      if (url.endsWith(`/api/workbench/submissions/${draftSub.id}/ai-candidates`) && method === 'POST') {
        return makeJsonResponse(201, {
          submissionId: draftSub.id,
          targetCarId: draftSub.targetCarId,
          activeBaseCommit: draftSub.baseCommit,
          baseCommitMismatch: false,
          batch: batchB,
        });
      }
      return makeJsonResponse(404, {});
    }) as typeof fetch;

    try {
      await act(async () => {
        root.render(createElement(WorkbenchApp, { onBackToCatalog: () => {} }));
      });
      const subBtn = dom.container.querySelectorAll('button').find((b) => b.textContent.includes('历史批次与新批次合并测试草稿'));
      await act(async () => {
        clickElement(subBtn!);
      });

      // Initial GET #1 is still in-flight; user expands panel and imports new batch B
      await act(async () => {
        clickElement(dom.container.querySelector('[data-testid="wb-ai-toggle-btn"]')!);
      });
      await act(async () => {
        setInputValue(dom.container.querySelector('[data-testid="wb-ai-json-input"]')!, '{"bundleKind":"stage08-ai-candidates"}');
      });
      await act(async () => {
        clickElement(dom.container.querySelector('[data-testid="wb-ai-import-btn"]')!);
      });

      // Batch B is visible immediately and post-import refresh GET #2 has been dispatched
      expect(aiGetCount).toBe(2);
      expect(dom.container.querySelector('[data-testid="wb-ai-batch-aib_000000000000000000bb"]')).not.toBeNull();
      expect(dom.container.querySelector('[data-testid="wb-ai-adopt-cand_b01"]')).not.toBeNull();

      // Stale initial GET #1 resolves late (with only historical batch A) -> MUST be discarded so B is not lost!
      await act(async () => {
        deferredInitialGet.resolve(
          makeJsonResponse(200, {
            submissionId: draftSub.id,
            targetCarId: draftSub.targetCarId,
            activeBaseCommit: draftSub.baseCommit,
            baseCommitMismatch: true,
            batches: [batchA],
          }),
        );
        await Promise.resolve();
      });
      expect(dom.container.querySelector('[data-testid="wb-ai-batch-aib_000000000000000000bb"]')).not.toBeNull();

      // Post-import version-guarded refresh GET #2 resolves with [batchB, batchA] -> BOTH batches & mismatch warning render!
      await act(async () => {
        deferredRefreshGet.resolve(
          makeJsonResponse(200, {
            submissionId: draftSub.id,
            targetCarId: draftSub.targetCarId,
            activeBaseCommit: draftSub.baseCommit,
            baseCommitMismatch: true,
            batches: [batchB, batchA],
          }),
        );
        await Promise.resolve();
      });

      expect(dom.container.querySelector('[data-testid="wb-ai-batch-aib_000000000000000000aa"]')).not.toBeNull();
      expect(dom.container.querySelector('[data-testid="wb-ai-batch-mismatch-aib_000000000000000000aa"]')).not.toBeNull();
      expect(dom.container.querySelector('[data-testid="wb-ai-base-mismatch-warning"]')).not.toBeNull();
      expect(dom.container.querySelector('[data-testid="wb-ai-batch-aib_000000000000000000bb"]')).not.toBeNull();
      expect(dom.container.querySelector('[data-testid="wb-ai-adopt-cand_b01"]')).not.toBeNull();
    } finally {
      globalThis.fetch = origFetch;
      await act(async () => {
        root.unmount();
      });
      dom.cleanup();
    }
  });
});

describe('local one-time token login UI', () => {
  const localMaintainer: WorkbenchAccount = {
    userId: 'local_maintainer',
    displayName: '本机维护者',
    role: 'admin',
    authProvider: 'local_token',
  };
  const localContributor: WorkbenchAccount = {
    userId: 'local_contributor',
    displayName: '本机贡献者',
    role: 'contributor',
    authProvider: 'local_token',
  };

  function installStorageGuards() {
    const g = globalThis as Record<string, unknown>;
    const prevLocal = g.localStorage;
    const prevSession = g.sessionStorage;
    const writes: Array<{ store: string; key: string; value: string }> = [];
    const makeStore = (store: string) => ({
      getItem: () => null,
      setItem: (key: string, value: string) => {
        writes.push({ store, key, value });
      },
      removeItem: () => {},
      clear: () => {},
    });
    g.localStorage = makeStore('localStorage');
    g.sessionStorage = makeStore('sessionStorage');
    return {
      writes,
      restore: () => {
        if (prevLocal === undefined) delete g.localStorage;
        else g.localStorage = prevLocal;
        if (prevSession === undefined) delete g.sessionStorage;
        else g.sessionStorage = prevSession;
      },
    };
  }

  it('renders one-time token login form with password input when localTokenAuthEnabled=true', async () => {
    const dom = installFakeDom();
    const { createRoot } = await import('react-dom/client');
    const root = createRoot(dom.container as unknown as HTMLElement);
    const origFetch = globalThis.fetch;

    globalThis.fetch = (async (input: RequestInfo | URL) => {
      const url = String(input);
      if (url.endsWith('/api/workbench/health')) {
        return makeJsonResponse(200, {
          enabled: true,
          baseCommit: '23be7d7'.padEnd(40, '0'),
          catalogVersion: '2.0.0',
          catalogUpdatedAt: '2026-12-08',
          carCount: 161,
          verifiedCount: 14,
          v1Policy: 'strict-unverified-non-safety-only',
          syntheticDemoMode: false,
          localTokenAuthEnabled: true,
          localTokenAccounts: [localMaintainer, localContributor],
        });
      }
      if (url.endsWith('/api/workbench/session')) {
        return makeJsonResponse(200, {
          authenticated: false,
          user: null,
          accounts: [],
          localTokenAuthEnabled: true,
          localTokenAccounts: [localMaintainer, localContributor],
        });
      }
      return makeJsonResponse(404, {});
    }) as typeof fetch;

    try {
      await act(async () => {
        root.render(createElement(WorkbenchApp, { onBackToCatalog: () => {} }));
      });
      const card = dom.container.querySelector('[data-testid="wb-local-token-login-card"]');
      expect(card).not.toBeNull();
      expect(card!.textContent).toContain('本机一次性令牌登录');

      const select = dom.container.querySelector('[data-testid="wb-local-token-account-select"]');
      expect(select).not.toBeNull();
      expect(select!.options.map((o) => o.value)).toEqual(['local_maintainer', 'local_contributor']);

      const input = dom.container.querySelector('[data-testid="wb-local-token-input"]');
      expect(input).not.toBeNull();
      expect(input!.getAttribute('type')).toBe('password');
      expect(input!.value).toBe('');

      const submitBtn = dom.container.querySelector('[data-testid="wb-local-token-submit-btn"]');
      expect(submitBtn).not.toBeNull();
      expect(submitBtn!.disabled).toBe(true);
    } finally {
      globalThis.fetch = origFetch;
      await act(async () => {
        root.unmount();
      });
      dom.cleanup();
    }
  });

  it('submits token login, clears input immediately, enters workbench editor, and never writes web storage', async () => {
    const dom = installFakeDom();
    const storage = installStorageGuards();
    const { createRoot } = await import('react-dom/client');
    const root = createRoot(dom.container as unknown as HTMLElement);
    const origFetch = globalThis.fetch;
    const validToken = 'Tok_Valid_0123456789abcdefghijklmnopqrstuvwxyz';

    let authedUser: WorkbenchAccount | null = null;
    let receivedLoginBody: Record<string, unknown> | null = null;

    globalThis.fetch = (async (input: RequestInfo | URL, init?: RequestInit) => {
      const url = String(input);
      const method = (init?.method ?? 'GET').toUpperCase();
      if (url.endsWith('/api/workbench/health')) {
        return makeJsonResponse(200, {
          enabled: true,
          baseCommit: '23be7d7'.padEnd(40, '0'),
          catalogVersion: '2.0.0',
          catalogUpdatedAt: '2026-12-08',
          carCount: 161,
          verifiedCount: 14,
          v1Policy: 'strict-unverified-non-safety-only',
          localTokenAuthEnabled: true,
          localTokenAccounts: [localMaintainer, localContributor],
        });
      }
      if (url.endsWith('/api/workbench/session')) {
        return makeJsonResponse(200, {
          authenticated: authedUser !== null,
          user: authedUser,
          csrfToken: authedUser ? 'csrf-local-tok' : undefined,
          accounts: [],
          localTokenAuthEnabled: true,
          localTokenAccounts: [localMaintainer, localContributor],
        });
      }
      if (url.endsWith('/api/workbench/auth/local-token-login') && method === 'POST') {
        receivedLoginBody = JSON.parse(String(init?.body ?? '{}'));
        authedUser = receivedLoginBody?.userId === 'local_contributor' ? localContributor : localMaintainer;
        return makeJsonResponse(200, {
          authenticated: true,
          user: authedUser,
          csrfToken: 'csrf-local-tok',
          expiresAt: '2026-12-16T00:00:00Z',
          accounts: [],
          localTokenAuthEnabled: true,
          localTokenAccounts: [localMaintainer, localContributor],
        });
      }
      if (url.endsWith('/api/workbench/auth/logout') && method === 'POST') {
        authedUser = null;
        return makeJsonResponse(200, { authenticated: false });
      }
      if (url.endsWith('/api/workbench/catalog')) {
        return makeJsonResponse(200, { cars: [makeSampleCar()] });
      }
      if (url.includes('/api/workbench/submissions?')) {
        return makeJsonResponse(200, { items: [], total: 0, page: 1, pageSize: 20 });
      }
      return makeJsonResponse(404, {});
    }) as typeof fetch;

    try {
      await act(async () => {
        root.render(createElement(WorkbenchApp, { onBackToCatalog: () => {} }));
      });
      await act(async () => {
        setSelectValue(
          dom.container.querySelector('[data-testid="wb-local-token-account-select"]')!,
          'local_contributor',
        );
      });
      await act(async () => {
        setInputValue(dom.container.querySelector('[data-testid="wb-local-token-input"]')!, validToken);
      });
      await act(async () => {
        clickElement(dom.container.querySelector('[data-testid="wb-local-token-submit-btn"]')!);
      });

      expect(receivedLoginBody).toEqual({ userId: 'local_contributor', token: validToken });
      expect(dom.container.querySelector('[data-testid="wb-local-token-login-card"]')).toBeNull();
      expect(dom.container.textContent).toContain('本机贡献者');
      expect(dom.container.textContent).toContain('编辑与审核队列');
      expect(storage.writes).toEqual([]);

      // Logging back out shows the login card with an empty password field (token state was cleared)
      await act(async () => {
        clickElement(dom.container.querySelector('[data-testid="wb-logout-btn"]')!);
      });
      const inputAfterLogout = dom.container.querySelector('[data-testid="wb-local-token-input"]');
      expect(inputAfterLogout).not.toBeNull();
      expect(inputAfterLogout!.value).toBe('');
      expect(storage.writes).toEqual([]);
    } finally {
      globalThis.fetch = origFetch;
      storage.restore();
      await act(async () => {
        root.unmount();
      });
      dom.cleanup();
    }
  });

  it('shows error banner on wrong token and never writes to localStorage or sessionStorage', async () => {
    const dom = installFakeDom();
    const storage = installStorageGuards();
    const { createRoot } = await import('react-dom/client');
    const root = createRoot(dom.container as unknown as HTMLElement);
    const origFetch = globalThis.fetch;

    globalThis.fetch = (async (input: RequestInfo | URL, init?: RequestInit) => {
      const url = String(input);
      const method = (init?.method ?? 'GET').toUpperCase();
      if (url.endsWith('/api/workbench/health')) {
        return makeJsonResponse(200, {
          enabled: true,
          baseCommit: '23be7d7'.padEnd(40, '0'),
          catalogVersion: '2.0.0',
          catalogUpdatedAt: '2026-12-08',
          carCount: 161,
          verifiedCount: 14,
          v1Policy: 'strict-unverified-non-safety-only',
          localTokenAuthEnabled: true,
          localTokenAccounts: [localMaintainer, localContributor],
        });
      }
      if (url.endsWith('/api/workbench/session')) {
        return makeJsonResponse(200, {
          authenticated: false,
          user: null,
          accounts: [],
          localTokenAuthEnabled: true,
          localTokenAccounts: [localMaintainer, localContributor],
        });
      }
      if (url.endsWith('/api/workbench/auth/local-token-login') && method === 'POST') {
        return makeJsonResponse(401, {
          error: { code: 'INVALID_TOKEN', message: 'Invalid local authentication token' },
        });
      }
      return makeJsonResponse(404, {});
    }) as typeof fetch;

    try {
      await act(async () => {
        root.render(createElement(WorkbenchApp, { onBackToCatalog: () => {} }));
      });
      await act(async () => {
        setInputValue(dom.container.querySelector('[data-testid="wb-local-token-input"]')!, 'wrong-token-value');
      });
      await act(async () => {
        clickElement(dom.container.querySelector('[data-testid="wb-local-token-submit-btn"]')!);
      });

      const alertEl = dom.container.querySelector('[role="alert"]');
      expect(alertEl).not.toBeNull();
      expect(alertEl!.textContent).toContain('INVALID_TOKEN');
      expect(dom.container.querySelector('[data-testid="wb-local-token-login-card"]')).not.toBeNull();
      expect(storage.writes).toEqual([]);
    } finally {
      globalThis.fetch = origFetch;
      storage.restore();
      await act(async () => {
        root.unmount();
      });
      dom.cleanup();
    }
  });

  it('shows consumed notice and disables form when one-time token was already used', async () => {
    const dom = installFakeDom();
    const { createRoot } = await import('react-dom/client');
    const root = createRoot(dom.container as unknown as HTMLElement);
    const origFetch = globalThis.fetch;

    globalThis.fetch = (async (input: RequestInfo | URL) => {
      const url = String(input);
      if (url.endsWith('/api/workbench/health')) {
        return makeJsonResponse(200, {
          enabled: true,
          baseCommit: '23be7d7'.padEnd(40, '0'),
          catalogVersion: '2.0.0',
          catalogUpdatedAt: '2026-12-08',
          carCount: 161,
          verifiedCount: 14,
          v1Policy: 'strict-unverified-non-safety-only',
          localTokenAuthEnabled: true,
          localTokenConsumed: true,
          localTokenAccounts: [localMaintainer, localContributor],
        });
      }
      if (url.endsWith('/api/workbench/session')) {
        return makeJsonResponse(200, {
          authenticated: false,
          user: null,
          accounts: [],
          localTokenAuthEnabled: true,
          localTokenConsumed: true,
          localTokenAccounts: [localMaintainer, localContributor],
        });
      }
      return makeJsonResponse(404, {});
    }) as typeof fetch;

    try {
      await act(async () => {
        root.render(createElement(WorkbenchApp, { onBackToCatalog: () => {} }));
      });
      const notice = dom.container.querySelector('[data-testid="wb-local-token-consumed-notice"]');
      expect(notice).not.toBeNull();
      expect(notice!.textContent).toContain('已使用并立即作废');
      expect(dom.container.querySelector('[data-testid="wb-local-token-input"]')!.disabled).toBe(true);
      expect(dom.container.querySelector('[data-testid="wb-local-token-submit-btn"]')!.disabled).toBe(true);
    } finally {
      globalThis.fetch = origFetch;
      await act(async () => {
        root.unmount();
      });
      dom.cleanup();
    }
  });
});

describe('P1-01: conflicting standard-curtain-airbag tag confirmation flow (manual & AI adoption)', () => {
  it('blocks saving when manual edit switches a tagged full-curtain car to short/non-standard until user confirms removing only the conflicting tag', async () => {
    const dom = installFakeDom();
    const { createRoot } = await import('react-dom/client');
    const root = createRoot(dom.container as unknown as HTMLElement);

    const taggedCar = makeSampleCar({
      safetyTags: ['standard-curtain-airbag', 'standard-aeb'],
    });
    taggedCar.hardware.airbags.curtainStandard = true;
    taggedCar.hardware.airbags.curtainType = 'full';

    let latestDraft: CarDraftModel = structuredClone(taggedCar);
    let saveCalls = 0;

    function Harness() {
      const [car, setCar] = useState<CarDraftModel>(() => structuredClone(taggedCar));
      return createElement(CarDraftEditor, {
        kind: 'edit_car',
        car,
        title: '修正气帘形态为短气帘',
        summaryNote: '依据配置表与实拍复核',
        readOnly: false,
        busy: false,
        isDirty: true,
        onChangeTitle: () => {},
        onChangeSummaryNote: () => {},
        onChangeCar: (next) => {
          latestDraft = next;
          setCar(next);
        },
        onSaveDraft: () => {
          saveCalls += 1;
        },
        onSubmitForReview: () => {},
        canSubmit: false,
        isNewDraft: false,
      });
    }

    try {
      await act(async () => {
        root.render(createElement(Harness));
      });

      // Initially valid full-curtain car has no conflict banner
      expect(hasConflictingStandardCurtainTag(latestDraft)).toBe(false);
      expect(dom.container.querySelector('[data-testid="wb-curtain-tag-conflict-banner"]')).toBeNull();

      // Switch curtainType to 'short' -> conflict banner appears, tag is NOT silently dropped, save/materialize is blocked
      await act(async () => {
        setSelectValue(dom.container.querySelector('[data-testid="wb-curtain-type-select"]')!, 'short');
      });
      expect(latestDraft.safetyTags).toEqual(['standard-curtain-airbag', 'standard-aeb']);
      expect(hasConflictingStandardCurtainTag(latestDraft)).toBe(true);
      expect(materializeDraftToCarModel(latestDraft).car).toBeNull();
      expect(
        materializeDraftToCarModel(latestDraft).missingFields.some((m) => m.includes('标配侧气帘')),
      ).toBe(true);
      const banner = dom.container.querySelector('[data-testid="wb-curtain-tag-conflict-banner"]');
      const removeBtn = dom.container.querySelector('[data-testid="wb-remove-curtain-tag-btn"]');
      expect(banner).not.toBeNull();
      expect(removeBtn).not.toBeNull();

      // Click explicit confirmation button -> removes ONLY standard-curtain-airbag in local draft, does NOT auto-save
      await act(async () => {
        clickElement(removeBtn!);
      });
      expect(saveCalls).toBe(0);
      expect(latestDraft.safetyTags).toEqual(['standard-aeb']);
      expect(hasConflictingStandardCurtainTag(latestDraft)).toBe(false);
      expect(dom.container.querySelector('[data-testid="wb-curtain-tag-conflict-banner"]')).toBeNull();
      const materialized = materializeDraftToCarModel(latestDraft);
      expect(materialized.missingFields).toEqual([]);
      expect(materialized.car?.hardware.airbags.curtainStandard).toBe(true);
      expect(materialized.car?.hardware.airbags.curtainType).toBe('short');
      expect(materialized.car?.safetyTags).toEqual(['standard-aeb']);

      // Shared pure helper also catches curtainStandard=false with standard-curtain-airbag
      const falseTagged = structuredClone(taggedCar);
      falseTagged.hardware.airbags.curtainStandard = false;
      falseTagged.hardware.airbags.curtainType = 'high-trim-only';
      expect(hasConflictingStandardCurtainTag(falseTagged)).toBe(true);
      const cleaned = removeConflictingStandardCurtainTag(falseTagged);
      expect(cleaned.safetyTags).toEqual(['standard-aeb']);
      expect(falseTagged.safetyTags).toEqual(['standard-curtain-airbag', 'standard-aeb']); // pure function
    } finally {
      await act(async () => {
        root.unmount();
      });
      dom.cleanup();
    }
  });

  it('surfaces conflict confirmation after AI adoption of curtainType=short without silently dropping tag, then unblocks manual save', async () => {
    const dom = installFakeDom();
    const { createRoot } = await import('react-dom/client');
    const root = createRoot(dom.container as unknown as HTMLElement);
    const origFetch = globalThis.fetch;

    const contribA: WorkbenchAccount = {
      userId: 'contrib_a',
      displayName: '贡献者 A',
      role: 'contributor',
      authProvider: 'demo_local',
    };
    const taggedCar = makeSampleCar({
      safetyTags: ['standard-curtain-airbag', 'standard-aeb'],
    });
    taggedCar.hardware.airbags.curtainStandard = true;
    taggedCar.hardware.airbags.curtainType = 'full';

    let savedDraftCar: CarModel = structuredClone(taggedCar);
    let draftVersion = 1;
    let putCalls = 0;

    const draftSub = makeSampleSubmission({
      id: 'sub_6666666666666666',
      title: 'AI 核对短气帘冲突测试',
      authorId: 'contrib_a',
      participantUserIds: ['contrib_a'],
      status: 'draft',
      version: 1,
      carPayload: structuredClone(taggedCar),
    });

    const itemShort = makeAiItem({
      itemPk: 'aii_00000000000000000099',
      itemId: 'cand_short',
      questionId: 'q_curtain_type',
      targetFieldKey: 'hardware.airbags.curtainType',
      target: { fieldKey: 'hardware.airbags.curtainType' },
      effectiveResult: { kind: 'shape', value: 'short' },
      rawResult: { kind: 'shape', value: 'short' },
      locator: { page: 5, section: '气囊覆盖范围', excerpt: '侧气帘未覆盖前排车窗前部（短气帘）' },
    });

    // Verify pure helper emits conflict hint and does NOT silently remove the tag
    const pureApplied = applyAiCandidateToDraft(taggedCar, itemShort);
    expect(pureApplied?.nextDraft.hardware.airbags.curtainType).toBe('short');
    expect(pureApplied?.nextDraft.safetyTags).toEqual(['standard-curtain-airbag', 'standard-aeb']);
    expect(pureApplied?.hint).toContain('标配侧气帘');
    expect(pureApplied?.hint).toContain('未静默删除');

    let batches: AiCandidateBatch[] = [
      makeAiBatch([itemShort], {
        submissionId: draftSub.id,
        baseCommitMismatch: false,
      }),
    ];

    globalThis.fetch = (async (input: RequestInfo | URL, init?: RequestInit) => {
      const url = String(input);
      const method = (init?.method ?? 'GET').toUpperCase();
      if (url.endsWith('/api/workbench/health')) {
        return makeJsonResponse(200, {
          enabled: true,
          baseCommit: 'e6e0934'.padEnd(40, '0'),
          catalogVersion: '2.0.0',
          catalogUpdatedAt: '2026-12-08',
          carCount: 161,
          verifiedCount: 14,
          v1Policy: 'strict-unverified-non-safety-only',
        });
      }
      if (url.endsWith('/api/workbench/session')) {
        return makeJsonResponse(200, {
          authenticated: true,
          user: contribA,
          csrfToken: 'csrf-p101-token',
          accounts: [contribA],
        });
      }
      if (url.endsWith('/api/workbench/catalog')) {
        return makeJsonResponse(200, {
          baseCommit: 'e6e0934'.padEnd(40, '0'),
          baseCatalogJsonSha256: 'a'.repeat(64),
          version: '2.0.0',
          updatedAt: '2026-12-08',
          cars: [taggedCar],
        });
      }
      if (url.includes('/api/workbench/submissions?')) {
        return makeJsonResponse(200, {
          total: 1,
          page: 1,
          pageSize: 20,
          items: [{ ...draftSub, version: draftVersion, carPayload: structuredClone(savedDraftCar) }],
        });
      }
      if (url.endsWith(`/api/workbench/submissions/${draftSub.id}`) && method === 'GET') {
        return makeJsonResponse(200, { ...draftSub, version: draftVersion, carPayload: structuredClone(savedDraftCar) });
      }
      if (url.endsWith(`/api/workbench/submissions/${draftSub.id}`) && method === 'PUT') {
        putCalls += 1;
        const body = JSON.parse(String(init?.body || '{}')) as { carPayload: CarModel };
        savedDraftCar = body.carPayload;
        draftVersion += 1;
        return makeJsonResponse(200, { ...draftSub, version: draftVersion, carPayload: structuredClone(savedDraftCar) });
      }
      if (url.endsWith(`/api/workbench/submissions/${draftSub.id}/ai-candidates`) && method === 'GET') {
        return makeJsonResponse(200, {
          submissionId: draftSub.id,
          targetCarId: draftSub.targetCarId,
          activeBaseCommit: 'e6e0934'.padEnd(40, '0'),
          baseCommitMismatch: false,
          batches,
        });
      }
      if (url.endsWith(`/api/workbench/submissions/${draftSub.id}/ai-candidates/${itemShort.itemPk}/dispose`) && method === 'POST') {
        const updatedItem: AiCandidateItem = {
          ...itemShort,
          disposition: 'adopted_to_form',
          dispositionNote: '',
          disposedBy: 'contrib_a',
          disposedAt: '2026-12-15T10:00:00Z',
        };
        batches = [
          makeAiBatch([updatedItem], {
            submissionId: draftSub.id,
            baseCommitMismatch: false,
          }),
        ];
        return makeJsonResponse(200, { submissionId: draftSub.id, item: updatedItem });
      }
      return makeJsonResponse(404, {});
    }) as typeof fetch;

    try {
      await act(async () => {
        root.render(createElement(WorkbenchApp, { onBackToCatalog: () => {} }));
      });

      // Select draft submission
      const rowBtn = dom.container.querySelectorAll('button').find((b) => b.textContent.includes(draftSub.title));
      expect(rowBtn).toBeDefined();
      await act(async () => {
        clickElement(rowBtn!);
      });

      // Adopt AI short-curtain suggestion -> tag NOT silently removed, conflict banners appear in both panels
      const adoptBtn = dom.container.querySelector('[data-testid="wb-ai-adopt-cand_short"]');
      expect(adoptBtn).not.toBeNull();
      await act(async () => {
        clickElement(adoptBtn!);
      });

      expect(putCalls).toBe(0);
      expect(dom.container.querySelector('[data-testid="wb-ai-curtain-tag-conflict-banner"]')).not.toBeNull();
      expect(dom.container.querySelector('[data-testid="wb-curtain-tag-conflict-banner"]')).not.toBeNull();

      // Attempting to save BEFORE confirming tag removal is blocked on client
      const saveBtn = dom.container.querySelector('[data-testid="wb-save-draft-btn"]');
      expect(saveBtn).not.toBeNull();
      await act(async () => {
        clickElement(saveBtn!);
      });
      expect(putCalls).toBe(0);

      // Confirm removal inside AI panel -> clears conflict locally (still no auto-save)
      const aiRemoveBtn = dom.container.querySelector('[data-testid="wb-ai-remove-curtain-tag-btn"]');
      expect(aiRemoveBtn).not.toBeNull();
      await act(async () => {
        clickElement(aiRemoveBtn!);
      });
      expect(putCalls).toBe(0);
      expect(dom.container.querySelector('[data-testid="wb-ai-curtain-tag-conflict-banner"]')).toBeNull();
      expect(dom.container.querySelector('[data-testid="wb-curtain-tag-conflict-banner"]')).toBeNull();

      // Now manual save succeeds with curtainType='short' and only 'standard-aeb' preserved
      await act(async () => {
        clickElement(dom.container.querySelector('[data-testid="wb-save-draft-btn"]')!);
      });
      expect(putCalls).toBe(1);
      expect(savedDraftCar.hardware.airbags.curtainStandard).toBe(true);
      expect(savedDraftCar.hardware.airbags.curtainType).toBe('short');
      expect(savedDraftCar.safetyTags).toEqual(['standard-aeb']);
    } finally {
      globalThis.fetch = origFetch;
      await act(async () => {
        root.unmount();
      });
      dom.cleanup();
    }
  });
});

// ── Workbench Plain-Chinese Localization & Collapsed Technical Details ────────

function stripCollapsedDetails(html: string): string {
  // Iteratively remove closed <details>...</details> blocks (including nested ones) to inspect default visible text.
  let out = html;
  const innermostClosedDetails = /<details(?![^>]*\bopen\b)[^>]*>(?:(?!<details\b)[\s\S])*?<\/details>/g;
  let prev = '';
  while (out !== prev) {
    prev = out;
    out = out.replace(innermostClosedDetails, '');
  }
  return out;
}

describe('workbench plain-Chinese labels, Beijing time, and collapsed technical hashes', () => {
  it('maps car field paths, enum values, risk classes, risk reasons, and API error codes to plain Chinese', () => {
    expect(formatFieldPathZh('updatedAt', 'catalog')).toBe('资料更新日期');
    expect(formatFieldPathZh('price.msrpMin')).toBe('指导价下限（万元）');
    expect(formatFieldPathZh('price.referenceOtdMax')).toBe('参考落地价上限（万元）');
    expect(formatFieldPathZh('leapmotor-c16-2024.hardware.bodyStructure.highStrengthSteelRatio')).toBe(
      '高强度钢占比（%）',
    );
    expect(formatFieldPathZh('hardware.bodyStructure.hotFormedSteelRatio')).toBe('热成型钢占比（%）');
    expect(formatFieldPathZh('hardware.airbags.curtainType')).toBe('侧气帘形态');
    expect(formatFieldPathZh('hardware.seatbelts.rear.type')).toBe('后排安全带类型');
    expect(formatFieldPathZh('hardware.adas.aebStandard')).toBe('自动紧急制动（AEB）是否全系标配');
    expect(formatFieldPathZh('groupAdvice.oneLiner')).toBe('一句话总结 / 避坑提示');
    expect(formatFieldPathZh('unknownCustomPath')).toContain('其他资料项');

    expect(formatDiffValueZh('full', 'hardware.airbags.curtainType')).toBe('前后贯穿式全覆盖');
    expect(formatDiffValueZh('short', 'hardware.airbags.curtainType')).toBe('短气帘（非完整贯穿）');
    expect(formatDiffValueZh('unknown', 'hardware.airbags.curtainType')).toBe('形态待核实');
    expect(formatDiffValueZh('high-trim-only', 'hardware.airbags.curtainType')).toBe('仅高配车型配备');
    expect(formatDiffValueZh('none', 'hardware.airbags.curtainType')).toBe('无侧气帘');
    expect(formatDiffValueZh(true, 'hardware.airbags.curtainStandard')).toBe('是');
    expect(formatDiffValueZh(false, 'hardware.airbags.knee')).toBe('否');
    expect(formatDiffValueZh('unverified', 'verificationStatus')).toBe('待核验');
    expect(formatDiffValueZh('verified', 'verificationStatus')).toBe('已核验');
    expect(formatDiffValueZh('ev', 'energyType')).toBe('纯电');
    expect(formatDiffValueZh('suv', 'bodyType')).toBe('SUV');
    expect(formatDiffValueZh(75, 'hardware.bodyStructure.highStrengthSteelRatio')).toBe('75');

    expect(formatDiffCodeLabel('CATALOG')).toBe('目录信息');
    expect(formatDiffCodeLabel('FIELD')).toBe('基础资料');
    expect(formatDiffCodeLabel('SAFETY')).toBe('安全配置');
    expect(formatDiffCodeLabel('VERIFIED_FIELD')).toBe('高风险');

    expect(formatRiskClassLabel('low_risk_ready')).toBe('低风险（复核通过后可导出）');
    expect(formatRiskClassLabel('v1_paused')).toBe('涉及核心安全/共识字段（首版仅可人工复核，暂缓自动发布）');
    expect(formatRiskClassLabel('awaiting_03c')).toBe('高风险（需正式双人复核签名）');

    expect(
      formatRiskReasonZh('修改安全字段 leapmotor-c16-2024.hardware.airbags.curtainType（首版暂停自动导出/发布）'),
    ).toBe('修改了「侧气帘形态」（首版暂缓自动发布）');

    const crossCarErr = formatApiErrorZh(
      new WorkbenchApiError(400, 'INVALID_CANDIDATE', 'cross car', { reasonCode: 'CROSS_CAR_CANDIDATE' }),
    );
    expect(crossCarErr.message).toBe('该 AI 候选包对应的是其他车型，请先切换到对应车型草稿后再导入');
    expect(crossCarErr.technicalCode).toBe('INVALID_CANDIDATE:CROSS_CAR_CANDIDATE');

    expect(formatActorWithRole('local_maintainer', 'admin')).toBe('本地维护员（管理员）');
    expect(formatAuditActionZh('draft_created')).toBe('创建草稿');
    expect(formatAuditStatusFlowZh(null, 'draft')).toBe('新建 → 草稿');
  });

  it('deterministically formats ISO UTC timestamps into Beijing time (UTC+8) including cross-day boundaries', () => {
    expect(formatBeijingTime('2026-12-15T08:25:29Z')).toBe('2026-12-15 16:25:29（北京时间）');
    expect(formatBeijingTime('2026-12-15T18:30:00Z')).toBe('2026-12-16 02:30:00（北京时间）');
    expect(formatBeijingTime('2026-12-31T16:00:00Z')).toBe('2027-01-01 00:00:00（北京时间）');
    expect(formatBeijingTime('2026-12-15T08:25:29Z', { includeLabel: false })).toBe('2026-12-15 16:25:29');
  });

  it('keeps SHA-256, structuralDiffs, and audit hashes collapsed by default while preserving full expandable details', () => {
    const sub = makeSampleSubmission({
      riskClass: 'v1_paused',
      riskReasons: ['修改安全字段 leapmotor-c16-2024.hardware.airbags.curtainType（首版暂停自动导出/发布）'],
      diff: {
        changes: [
          {
            code: 'CATALOG',
            target: 'catalog',
            path: 'updatedAt',
            block: false,
            before: '2026-12-08',
            after: '2026-12-15',
          },
          {
            code: 'SAFETY',
            target: 'leapmotor-c16-2024',
            path: 'hardware.airbags.curtainType',
            block: false,
            before: 'unknown',
            after: 'full',
          },
        ],
        structuralDiffs: [
          {
            kind: 'car_field',
            target: 'leapmotor-c16-2024',
            path: ['hardware', 'airbags', 'curtainType'],
            before: 'unknown',
            after: 'full',
          },
        ],
        affectedCars: ['leapmotor-c16-2024'],
        blockingCodes: [],
        safetyTouchedCars: ['leapmotor-c16-2024'],
        clearedFields: {},
      },
      reviewHistory: [
        {
          seq: 9,
          eventId: 'evt_9999999999999999',
          submissionId: 'sub_0123456789abcdef',
          actorId: 'local_maintainer',
          actorRole: 'admin',
          action: 'draft_created',
          fromStatus: null,
          toStatus: 'draft',
          reason: '新建零跑 C16 草稿',
          baseCommit: '5802ddcfcb3d169017a32cffdfd0832d294cf108',
          candidateJsonSha256: '1ba90d5'.padEnd(64, '0'),
          diffSha256: 'f'.repeat(64),
          riskClass: 'v1_paused',
          submissionVersion: 1,
          metadata: {},
          createdAt: '2026-12-15T08:25:29Z',
          prevHash: '877693bc'.padEnd(64, '0'),
          eventHash: 'a7edb58'.padEnd(64, '0'),
        },
      ],
    });

    const diffHtml = renderToStaticMarkup(
      createElement(StructuredDiffView, {
        submission: sub,
        checkedGroups: {},
        showVerificationCheckboxes: true,
      }),
    );
    // Technical details <details> must NOT have open attribute by default, yet still contain full data inside.
    expect(diffHtml).toMatch(/<details(?![^>]*\bopen\b)[^>]*data-testid="wb-structural-diffs-section"/);
    expect(diffHtml).toContain('冻结候选 SHA-256');
    expect(diffHtml).toContain('structuralDiffs');

    const diffVisible = stripCollapsedDetails(diffHtml);
    expect(diffVisible).toContain('修改前后对照清单');
    expect(diffVisible).toContain('目录信息');
    expect(diffVisible).toContain('安全配置');
    expect(diffVisible).toContain('资料更新日期');
    expect(diffVisible).toContain('侧气帘形态');
    expect(diffVisible).toContain('形态待核实');
    expect(diffVisible).toContain('前后贯穿式全覆盖');
    expect(diffVisible).toContain('修改了「侧气帘形态」（首版暂缓自动发布）');
    for (const jargon of ['v1_paused', 'Before', 'After', 'SHA-256', 'structuralDiffs', 'INFO', 'CATALOG', 'SAFETY']) {
      expect(diffVisible).not.toContain(jargon);
    }

    const auditHtml = renderToStaticMarkup(
      createElement(AuditHistoryTimeline, {
        events: sub.reviewHistory,
        verification: null,
      }),
    );
    expect(auditHtml).toMatch(/<details(?![^>]*\bopen\b)[^>]*data-testid="wb-audit-hash-details"/);
    expect(auditHtml).toContain('eventHash: a7edb58');
    expect(auditHtml).toContain('prevHash: 877693bc');

    const auditVisible = stripCollapsedDetails(auditHtml);
    expect(auditVisible).toContain('#9 · 创建草稿（新建 → 草稿）');
    expect(auditVisible).toContain('2026-12-15 16:25:29（北京时间）');
    expect(auditVisible).toContain('本地维护员（管理员）');
    for (const jargon of ['draft_created', '∅', 'eventHash', 'prevHash', 'v1_paused', 'local_maintainer']) {
      expect(auditVisible).not.toContain(jargon);
    }
  });

  it('removes English code jargon from default visible form, evidence panel, and session bar markup', () => {
    const car = makeSampleCar();
    const editorHtml = renderToStaticMarkup(
      createElement(CarDraftEditor, {
        kind: 'edit_car',
        car,
        title: '修订测试车',
        summaryNote: '来自官网',
        readOnly: false,
        busy: false,
        isDirty: false,
        onChangeTitle: () => {},
        onChangeSummaryNote: () => {},
        onChangeCar: () => {},
        onSaveDraft: () => {},
        onSubmitForReview: () => {},
        canSubmit: true,
        isNewDraft: false,
      }),
    );
    expect(editorHtml).toContain('待核验');
    expect(editorHtml).toContain('前后贯穿式全覆盖');
    expect(editorHtml).toContain('短气帘（非完整贯穿）');
    expect(editorHtml).toContain('仅高配车型配备');
    for (const jargon of [
      'unverified',
      '是 (true)',
      '否 (false)',
      'kebab-case',
      'groupAdvice.oneLiner',
      'groupAdvice.recommendedTrim',
      'curtainType',
      'catalog_guard',
    ]) {
      expect(editorHtml).not.toContain(jargon);
    }

    const evHtml = renderToStaticMarkup(
      createElement(EvidencePanel, {
        submissionId: 'sub_0123456789abcdef',
        assets: [],
        editable: true,
        hasUnsavedChanges: false,
        busy: false,
        onUpload: async () => true,
        onDelete: async () => {},
      }),
    );
    expect(evHtml).toContain('图片上传后自动清除拍摄隐私信息并压缩存档');
    for (const jargon of ['EXIF', 'CAS 乐观锁', 'price.note（']) {
      expect(evHtml).not.toContain(jargon);
    }
  });

  it('P1-01: keeps free-text fields verbatim without mistranslating enum keywords like short/unknown', () => {
    expect(formatDiffValueZh('short', 'price.note')).toBe('short');
    expect(formatDiffValueZh('unknown', 'price.note')).toBe('unknown');
    expect(formatDiffValueZh('full', 'groupAdvice.oneLiner')).toBe('full');
    expect(formatDiffValueZh('unverified', 'dataSourceNote')).toBe('unverified');
    expect(formatDiffValueZh(['short', 'unknown', 'ev'], 'keywords')).toBe('short、unknown、ev');

    // Explicit enum fields still translate strictly by their own domain map.
    expect(formatDiffValueZh('short', 'hardware.airbags.curtainType')).toBe('短气帘（非完整贯穿）');
    expect(formatDiffValueZh('unknown', 'hardware.airbags.curtainType')).toBe('形态待核实');
    expect(formatDiffValueZh('unknown', 'hardware.seatbelts.front.dlt')).toBe('待核实');
    expect(formatDiffValueZh('ev', 'energyType')).toBe('纯电');
    expect(formatDiffValueZh('ev', 'hardware.airbags.curtainType')).toBe('ev');

    const sub = makeSampleSubmission({
      diff: {
        changes: [
          {
            code: 'FIELD',
            target: 'synth-ui-car-2026',
            path: 'price.note',
            block: false,
            before: 'short',
            after: 'unknown',
          },
        ],
        structuralDiffs: [],
        affectedCars: ['synth-ui-car-2026'],
        blockingCodes: [],
        safetyTouchedCars: [],
        clearedFields: {},
      },
    });
    const visible = stripCollapsedDetails(
      renderToStaticMarkup(
        createElement(StructuredDiffView, {
          submission: sub,
          checkedGroups: {},
          showVerificationCheckboxes: false,
        }),
      ),
    );
    expect(visible).toContain('short');
    expect(visible).toContain('unknown');
    expect(visible).not.toContain('短气帘');
    expect(visible).not.toContain('形态待核实');
  });

  it('P1-02: renders clean Chinese summaries for image diffs and new-car objects without leaking SHA-256, internal paths, raw JSON, or unverified', () => {
    const imgSha = 'a1b2c3d4e5f60718'.repeat(4);
    const evUrl = '/images/evidence/synth-ui-car-2026/ev-a1b2c3d4e5f60718.webp';
    const imgPath = `public${evUrl}`;
    const newCar = makeSampleCar({
      id: 'synth-brand-new-2027',
      brand: '星辰汽车',
      model: '星辰 S7',
      verificationStatus: 'unverified',
      price: { msrpMin: 16.98, msrpMax: 21.98, note: '预售价' },
    });

    const sub = makeSampleSubmission({
      carPayload: makeSampleCar({
        evidenceImages: [
          {
            url: evUrl,
            caption: '2026款官网配置表截图',
            category: 'spec-sheet',
            source: '官网公开配置表',
          },
        ],
      }),
      evidenceAssets: [
        {
          assetId: 'ev_001',
          carId: 'synth-ui-car-2026',
          canonicalUrl: evUrl,
          sha256: imgSha,
          sizeBytes: 12480,
          width: 800,
          height: 600,
          caption: '2026款官网配置表截图',
          category: 'spec-sheet',
          sourceNote: '官网公开配置表',
          boundFieldPath: 'price.note',
          previewUrl: '/api/workbench/submissions/sub_0123456789abcdef/evidence/ev_001/preview',
          createdAt: '2026-12-15T08:00:00Z',
        },
      ],
      diff: {
        changes: [
          {
            code: 'IMAGE_ADDED',
            target: imgPath,
            path: '',
            block: false,
            after: {
              sha256: imgSha,
              size: 12480,
              references: [['synth-ui-car-2026', evUrl]],
            },
          },
          {
            code: 'FIELD',
            target: 'synth-ui-car-2026',
            path: 'evidenceImages',
            block: false,
            before: [],
            after: [
              {
                url: evUrl,
                caption: '2026款官网配置表截图',
                category: 'spec-sheet',
                source: '官网公开配置表',
              },
            ],
          },
          {
            code: 'CAR_ADDED',
            target: 'synth-brand-new-2027',
            path: '',
            block: false,
            after: newCar,
          },
          {
            code: 'NEW_SAFETY',
            target: 'synth-brand-new-2027',
            path: 'hardware',
            block: false,
            after: newCar.hardware,
          },
        ],
        structuralDiffs: [
          {
            kind: 'image',
            target: imgPath,
            path: [imgPath],
            after: { sha256: imgSha, size: 12480, mode: '100644' },
          },
          {
            kind: 'car_added',
            target: 'synth-brand-new-2027',
            path: [],
            after: newCar,
          },
        ],
        affectedCars: ['synth-ui-car-2026', 'synth-brand-new-2027'],
        blockingCodes: [],
        safetyTouchedCars: ['synth-brand-new-2027'],
        clearedFields: {},
      },
    });

    const fullHtml = renderToStaticMarkup(
      createElement(StructuredDiffView, {
        submission: sub,
        checkedGroups: {},
        showVerificationCheckboxes: true,
      }),
    );
    const visible = stripCollapsedDetails(fullHtml);

    // Default visible table shows clean Chinese summaries & preserves evidence source and bound field.
    expect(visible).toContain('2026款官网配置表截图');
    expect(visible).toContain('官网公开配置表');
    expect(visible).toContain('价格补充说明');
    expect(visible).toContain('星辰汽车 星辰 S7');
    expect(visible).toContain('核验状态：待核验');
    expect(visible).toContain('16.98–21.98 万元');

    // Default visible table must NEVER leak SHA-256, internal paths, raw JSON keys, or unverified.
    for (const leaked of [imgSha, imgPath, evUrl, 'unverified', '&quot;verificationStatus&quot;', '&quot;sha256&quot;']) {
      expect(visible).not.toContain(leaked);
    }

    // Collapsed technical details retain full raw data for developer troubleshooting.
    expect(fullHtml).toContain(imgSha);
    expect(fullHtml).toContain(imgPath);
    expect(fullHtml).toContain('unverified');
  });

  it('P1-03: reads metadata.toDisposition, translates English system audit reasons to Chinese, and preserves human review notes verbatim', () => {
    const humanNote = '已逐项核对官网 2026 款配置表与车主实拍，确认价格与侧气帘一致';
    const events = [
      {
        seq: 10,
        eventId: 'evt_10',
        submissionId: 'sub_0123456789abcdef',
        actorId: 'local_maintainer',
        actorRole: 'admin',
        action: 'ai_candidate_disposed',
        fromStatus: 'draft',
        toStatus: 'draft',
        reason: 'Disposed AI candidate cand_001 (hardware.airbags.curtainType): pending_review -> adopted_to_form',
        baseCommit: '5059f52'.padEnd(40, '0'),
        candidateJsonSha256: null,
        diffSha256: null,
        riskClass: null,
        submissionVersion: 1,
        metadata: {
          itemId: 'cand_001',
          targetFieldKey: 'hardware.airbags.curtainType',
          fromDisposition: 'pending_review',
          toDisposition: 'adopted_to_form',
        },
        createdAt: '2026-12-15T08:30:00Z',
        prevHash: '1'.repeat(64),
        eventHash: '2'.repeat(64),
      },
      {
        seq: 11,
        eventId: 'evt_11',
        submissionId: 'sub_0123456789abcdef',
        actorId: 'local_maintainer',
        actorRole: 'admin',
        action: 'ai_candidate_disposed',
        fromStatus: 'draft',
        toStatus: 'draft',
        reason: 'Disposed AI candidate cand_002 (hardware.airbags.curtainStandard): pending_review -> dismissed',
        baseCommit: '5059f52'.padEnd(40, '0'),
        candidateJsonSha256: null,
        diffSha256: null,
        riskClass: null,
        submissionVersion: 1,
        metadata: {
          itemId: 'cand_002',
          targetFieldKey: 'hardware.airbags.curtainStandard',
          fromDisposition: 'pending_review',
          toDisposition: 'dismissed',
        },
        createdAt: '2026-12-15T08:31:00Z',
        prevHash: '2'.repeat(64),
        eventHash: '3'.repeat(64),
      },
      {
        seq: 12,
        eventId: 'evt_12',
        submissionId: 'sub_0123456789abcdef',
        actorId: 'local_reviewer',
        actorRole: 'admin',
        action: 'approve_human',
        fromStatus: 'submitted',
        toStatus: 'human_approved_low_risk_ready',
        reason: humanNote,
        baseCommit: '5059f52'.padEnd(40, '0'),
        candidateJsonSha256: 'd'.repeat(64),
        diffSha256: 'f'.repeat(64),
        riskClass: 'low_risk_ready',
        submissionVersion: 2,
        metadata: {},
        createdAt: '2026-12-15T08:35:00Z',
        prevHash: '3'.repeat(64),
        eventHash: '4'.repeat(64),
      },
    ];

    expect(formatAuditActionZh('ai_candidate_disposed', { toDisposition: 'adopted_to_form' })).toBe('采纳 AI 建议到草稿');
    expect(formatAuditActionZh('ai_candidate_disposed', { toDisposition: 'dismissed' })).toBe('忽略 AI 建议');
    expect(formatAuditActionZh('ai_candidate_disposed', { toDisposition: 'pending' })).toBe('重置 AI 建议为待处理');
    expect(formatAuditReasonZh(events[0])).toBe('已将「侧气帘形态」的 AI 建议标记为：已采纳到草稿');
    expect(formatAuditReasonZh(events[1])).toBe('已将「侧气帘是否全系标配」的 AI 建议标记为：已忽略');
    expect(formatAuditReasonZh(events[2])).toBe(humanNote);

    const fullHtml = renderToStaticMarkup(
      createElement(AuditHistoryTimeline, {
        events,
        verification: null,
      }),
    );
    const visible = stripCollapsedDetails(fullHtml);

    expect(visible).toContain('#10 · 采纳 AI 建议到草稿');
    expect(visible).toContain('#11 · 忽略 AI 建议');
    expect(visible).toContain('已将「侧气帘形态」的 AI 建议标记为：已采纳到草稿');
    expect(visible).toContain('已将「侧气帘是否全系标配」的 AI 建议标记为：已忽略');
    expect(visible).toContain(humanNote);
    for (const leaked of ['Disposed AI candidate', 'hardware.airbags.curtainType', 'hardware.airbags.curtainStandard', 'adopted_to_form']) {
      expect(visible).not.toContain(leaked);
    }

    // Raw system reason remains accessible inside the collapsed technical details.
    expect(fullHtml).toContain('Disposed AI candidate cand_001');
  });

  it('Final polish 1.1: keeps before-side evidence image independent of new draft source and expands price.quotes details', () => {
    const evUrl = '/images/evidence/synth-ui-car-2026/ev-old-photo.webp';
    const sub = makeSampleSubmission({
      carPayload: makeSampleCar({
        evidenceImages: [
          {
            url: evUrl,
            caption: '实拍白车身前纵梁',
            category: 'body-structure',
            source: '群友2026拆车实拍补源',
          },
        ],
      }),
      evidenceAssets: [
        {
          assetId: 'ev_old',
          carId: 'synth-ui-car-2026',
          canonicalUrl: evUrl,
          sha256: 'b'.repeat(64),
          sizeBytes: 9800,
          width: 640,
          height: 480,
          caption: '实拍白车身前纵梁',
          category: 'body-structure',
          sourceNote: '群友2026拆车实拍补源',
          boundFieldPath: 'hardware.bodyStructure.frontBumperMaterial',
          previewUrl: '/api/workbench/submissions/sub_0123456789abcdef/evidence/ev_old/preview',
          createdAt: '2026-12-15T08:00:00Z',
        },
      ],
      diff: {
        changes: [
          {
            code: 'FIELD',
            target: 'synth-ui-car-2026',
            path: 'evidenceImages',
            block: false,
            before: [
              {
                url: evUrl,
                caption: '实拍白车身前纵梁',
                category: 'body-structure',
              },
            ],
            after: [
              {
                url: evUrl,
                caption: '实拍白车身前纵梁',
                category: 'body-structure',
                source: '群友2026拆车实拍补源',
              },
            ],
          },
          {
            code: 'FIELD',
            target: 'synth-ui-car-2026',
            path: 'price.quotes',
            block: false,
            before: [
              {
                date: '2026-12-01',
                priceText: '17 万',
                conditions: '置换补贴后',
                source: '群友实测',
              },
            ],
            after: [
              {
                date: '2026-12-01',
                priceText: '18 万',
                conditions: '置换补贴后',
                source: '群友实测',
              },
            ],
          },
        ],
        structuralDiffs: [],
        affectedCars: ['synth-ui-car-2026'],
        blockingCodes: [],
        safetyTouchedCars: [],
        clearedFields: {},
      },
    });

    const visible = stripCollapsedDetails(
      renderToStaticMarkup(
        createElement(StructuredDiffView, {
          submission: sub,
          checkedGroups: {},
          showVerificationCheckboxes: false,
        }),
      ),
    );

    // Extract <td> cells for the evidenceImages row and verify before lacks the newly added source while after shows it.
    const tdCells = Array.from(visible.matchAll(/<td[^>]*>([\s\S]*?)<\/td>/g), (m) => m[1]);
    // Two groups: 价格与行情线索 (4 cells) and 图片与溯源证据 (4 cells) -> find cells by content
    const evBeforeIdx = tdCells.findIndex((c) => c.includes('实拍白车身前纵梁'));
    expect(evBeforeIdx).toBeGreaterThanOrEqual(0);
    const evBeforeCell = tdCells[evBeforeIdx];
    const evAfterCell = tdCells[evBeforeIdx + 1];
    expect(evBeforeCell).not.toContain('群友2026拆车实拍补源');
    expect(evAfterCell).toContain('群友2026拆车实拍补源');
    expect(evBeforeCell).not.toBe(evAfterCell);

    // Verify price.quotes row displays concrete quote details (date, price, conditions, source) instead of "共 1 条明细".
    const quoteBeforeIdx = tdCells.findIndex((c) => c.includes('17 万'));
    expect(quoteBeforeIdx).toBeGreaterThanOrEqual(0);
    const quoteBeforeCell = tdCells[quoteBeforeIdx];
    const quoteAfterCell = tdCells[quoteBeforeIdx + 1];
    expect(quoteBeforeCell).toContain('2026-12-01');
    expect(quoteBeforeCell).toContain('17 万');
    expect(quoteBeforeCell).toContain('置换补贴后');
    expect(quoteBeforeCell).toContain('群友实测');
    expect(quoteAfterCell).toContain('2026-12-01');
    expect(quoteAfterCell).toContain('18 万');
    expect(quoteAfterCell).toContain('置换补贴后');
    expect(quoteAfterCell).toContain('群友实测');
    expect(visible).not.toContain('共 1 条明细');
  });

  it('Final polish 1.2: distinguishes baseline drift, snapshot corruption, evidence failure, rule drift, and unknown system blocks in audit timeline', () => {
    const mkEvt = (seq: number, reason: string) => ({
      seq,
      eventId: `evt_stale_${seq}`,
      submissionId: 'sub_0123456789abcdef',
      actorId: 'local_reviewer',
      actorRole: 'admin',
      action: 'stale_conflict_detected',
      fromStatus: 'submitted',
      toStatus: 'stale_conflict',
      reason,
      baseCommit: '5059f52'.padEnd(40, '0'),
      candidateJsonSha256: null,
      diffSha256: null,
      riskClass: null,
      submissionVersion: 2,
      metadata: {},
      createdAt: '2026-12-15T09:00:00Z',
      prevHash: '1'.repeat(64),
      eventHash: String(seq).repeat(64).slice(0, 64),
    });

    const eBase = mkEvt(1, 'Active baseCommit moved from 5059f52bcc85 to a1b2c3d4e5f6');
    const eHead = mkEvt(2, 'Repository HEAD moved from 5059f52bcc85 to f6e5d4c3b2a1');
    const eCorrupt = mkEvt(3, 'Frozen candidate JSON corrupted');
    const eEvidence = mkEvt(4, 'Evidence bindings drifted compared to live staged assets');
    const eRule = mkEvt(5, 'Trusted rule scripts drifted since snapshot freeze');
    const eUnknown = mkEvt(6, 'Unable to verify current repository HEAD commit');

    expect(formatAuditReasonZh(eBase)).toBe('正式目录基线已更新，需基于最新目录重新核对提交');
    expect(formatAuditReasonZh(eHead)).toBe('正式目录基线已更新，需基于最新目录重新核对提交');
    expect(formatAuditReasonZh(eCorrupt)).toBe('冻结候选快照异常损坏，请联系开发者核查');
    expect(formatAuditReasonZh(eCorrupt)).not.toContain('正式目录基线已更新');
    expect(formatAuditReasonZh(eEvidence)).toBe('关联证据文件缺失或校验失败，请重新核对上传');
    expect(formatAuditReasonZh(eRule)).toBe('目录校验规则或发布策略已变更，需重新复核');
    expect(formatAuditReasonZh(eUnknown)).toBe('系统检测到异常阻断，请展开下方技术详情供开发者核查');
    expect(formatAuditReasonZh(eUnknown)).not.toContain('正式目录基线已更新');

    const fullHtml = renderToStaticMarkup(
      createElement(AuditHistoryTimeline, {
        events: [eBase, eHead, eCorrupt, eEvidence, eRule, eUnknown],
        verification: null,
      }),
    );
    const visible = stripCollapsedDetails(fullHtml);
    expect(visible).toContain('正式目录基线已更新，需基于最新目录重新核对提交');
    expect(visible).toContain('冻结候选快照异常损坏，请联系开发者核查');
    expect(visible).toContain('关联证据文件缺失或校验失败，请重新核对上传');
    expect(visible).toContain('目录校验规则或发布策略已变更，需重新复核');
    expect(visible).toContain('系统检测到异常阻断，请展开下方技术详情供开发者核查');
    for (const rawTech of ['Active baseCommit moved', 'Repository HEAD moved', '5059f52bcc85', 'Frozen candidate JSON corrupted', 'Unable to verify current repository HEAD commit']) {
      expect(visible).not.toContain(rawTech);
      expect(fullHtml).toContain(rawTech);
    }
  });
});
