import { useEffect, useRef, useState, type ChangeEvent } from 'react';
import { hasConflictingStandardCurtainTag } from '../formHints';
import type {
  AiCandidateBatch,
  AiCandidateDisposition,
  AiCandidateItem,
  AiCandidateResult,
  AiExtractability,
  CarDraftModel,
} from '../types';

const MAX_BUNDLE_BYTES = 1024 * 1024; // 1 MiB

const FIELD_LABELS: Record<string, string> = {
  'hardware.airbags.baseCount': '最低配气囊数',
  'hardware.airbags.testedCount': '送测气囊数',
  'hardware.airbags.curtainStandard': '标配侧气帘',
  'hardware.airbags.curtainType': '侧气帘形态',
  'hardware.airbags.knee': '膝部气囊',
  'hardware.airbags.center': '前排中央气囊',
  'hardware.airbags.rearSide': '后排侧气囊',
  'hardware.activeSafety.aebStandard': '标配 AEB',
  'hardware.activeSafety.l2Standard': '标配 L2',
  'hardware.activeSafety.blindSpotWarning': '盲区监测（只读参考）',
  crashTests: '碰撞测试报告（只读参考）',
  'crashTests.domesticDiffNote': '国内外差异说明（只读参考）',
};

const EXTRACTABILITY_LABELS: Record<AiExtractability, string> = {
  text_ok: '纯文本可读',
  visual_icon_table: '图标/色点装备表（须人工看图直填）',
  scan_image_pdf: '扫描图片页（须人工看图直填）',
  garbled_font_map: '字体映射缺失/乱码（须对照原件直填）',
};

const DISPOSITION_LABELS: Record<AiCandidateDisposition, string> = {
  pending_review: '待人工核对',
  adopted_to_form: '已采纳到表单',
  ignored: '已忽略',
  manual_filled: '已人工直填',
};

const ADOPTABLE_COUNT_FIELDS = new Set([
  'hardware.airbags.baseCount',
  'hardware.airbags.testedCount',
]);

const ADOPTABLE_AVAILABILITY_FIELDS = new Set([
  'hardware.airbags.curtainStandard',
  'hardware.airbags.knee',
  'hardware.airbags.center',
  'hardware.airbags.rearSide',
  'hardware.activeSafety.aebStandard',
  'hardware.activeSafety.l2Standard',
]);

export function isReadOnlyReferenceField(fieldKey: string): boolean {
  return (
    fieldKey === 'crashTests' ||
    fieldKey === 'crashTests.domesticDiffNote' ||
    fieldKey === 'hardware.activeSafety.blindSpotWarning' ||
    fieldKey === 'safetyProfile' ||
    fieldKey.startsWith('safetyProfile.')
  );
}

export function canAdoptCandidateToForm(item: AiCandidateItem): boolean {
  if (item.status !== 'ready') return false;
  if (item.ruleFlags.length > 0) return false;
  const eff = item.effectiveResult;
  if (!eff || eff.value === 'unknown') return false;
  const fieldKey = item.target.fieldKey;
  if (isReadOnlyReferenceField(fieldKey)) return false;

  if (ADOPTABLE_COUNT_FIELDS.has(fieldKey)) {
    return eff.kind === 'count' && eff.value === 'known' && Number.isInteger(eff.count) && eff.count >= 0;
  }
  if (ADOPTABLE_AVAILABILITY_FIELDS.has(fieldKey)) {
    return eff.kind === 'availability' && (eff.value === 'standard' || eff.value === 'absent');
  }
  if (fieldKey === 'hardware.airbags.curtainType') {
    return eff.kind === 'shape' && (eff.value === 'full' || eff.value === 'short');
  }
  return false;
}

export function readAdoptableFieldValue(draft: CarDraftModel, fieldKey: string): unknown {
  switch (fieldKey) {
    case 'hardware.airbags.baseCount':
      return draft.hardware.airbags.baseCount;
    case 'hardware.airbags.testedCount':
      return draft.hardware.airbags.testedCount;
    case 'hardware.airbags.curtainStandard':
      return draft.hardware.airbags.curtainStandard;
    case 'hardware.airbags.knee':
      return draft.hardware.airbags.knee;
    case 'hardware.airbags.center':
      return draft.hardware.airbags.center;
    case 'hardware.airbags.rearSide':
      return draft.hardware.airbags.rearSide;
    case 'hardware.airbags.curtainType':
      return draft.hardware.airbags.curtainType;
    case 'hardware.activeSafety.aebStandard':
      return draft.hardware.activeSafety.aebStandard;
    case 'hardware.activeSafety.l2Standard':
      return draft.hardware.activeSafety.l2Standard;
    default:
      return undefined;
  }
}

export function applyAiCandidateToDraft(
  draft: CarDraftModel,
  item: AiCandidateItem,
): { nextDraft: CarDraftModel; hint?: string } | null {
  if (!canAdoptCandidateToForm(item)) return null;
  const nextDraft = structuredClone(draft);
  const fieldKey = item.target.fieldKey;
  const eff = item.effectiveResult;

  if (fieldKey === 'hardware.airbags.baseCount' && eff.kind === 'count' && eff.value === 'known') {
    nextDraft.hardware.airbags.baseCount = eff.count;
    return { nextDraft };
  }
  if (fieldKey === 'hardware.airbags.testedCount' && eff.kind === 'count' && eff.value === 'known') {
    nextDraft.hardware.airbags.testedCount = eff.count;
    return { nextDraft };
  }
  if (fieldKey === 'hardware.airbags.curtainStandard' && eff.kind === 'availability') {
    const val = eff.value === 'standard';
    nextDraft.hardware.airbags.curtainStandard = val;
    if (hasConflictingStandardCurtainTag(nextDraft)) {
      return {
        nextDraft,
        hint: '已填入侧气帘标配设置，但草稿仍保留冲突的「标配侧气帘」旧标签（未静默删除），请点击「确认移除冲突标签」后再保存草稿。',
      };
    }
    const hint =
      val && nextDraft.hardware.airbags.curtainType !== 'full'
        ? '已填入「侧气帘全系标配 = 是」，可按原件继续核对侧气帘形态（完整贯穿 / 短气帘 / 待核实）。'
        : undefined;
    return { nextDraft, hint };
  }
  if (fieldKey === 'hardware.airbags.knee' && eff.kind === 'availability') {
    nextDraft.hardware.airbags.knee = eff.value === 'standard';
    return { nextDraft };
  }
  if (fieldKey === 'hardware.airbags.center' && eff.kind === 'availability') {
    nextDraft.hardware.airbags.center = eff.value === 'standard';
    return { nextDraft };
  }
  if (fieldKey === 'hardware.airbags.rearSide' && eff.kind === 'availability') {
    nextDraft.hardware.airbags.rearSide = eff.value === 'standard';
    return { nextDraft };
  }
  if (fieldKey === 'hardware.activeSafety.aebStandard' && eff.kind === 'availability') {
    nextDraft.hardware.activeSafety.aebStandard = eff.value === 'standard';
    return { nextDraft };
  }
  if (fieldKey === 'hardware.activeSafety.l2Standard' && eff.kind === 'availability') {
    nextDraft.hardware.activeSafety.l2Standard = eff.value === 'standard';
    return { nextDraft };
  }
  if (
    fieldKey === 'hardware.airbags.curtainType' &&
    eff.kind === 'shape' &&
    (eff.value === 'full' || eff.value === 'short')
  ) {
    nextDraft.hardware.airbags.curtainType = eff.value;
    if (hasConflictingStandardCurtainTag(nextDraft)) {
      return {
        nextDraft,
        hint: '已填入「短气帘」，但草稿仍保留冲突的「标配侧气帘」旧标签（未静默删除），请点击「确认移除冲突标签」后再保存草稿。',
      };
    }
    return { nextDraft };
  }
  return null;
}

export function formatAiResult(res: AiCandidateResult | null): string {
  if (!res) return '无（未调用纯文本模型）';
  if (res.value === 'unknown') return '待核实';
  if (res.kind === 'count' && res.value === 'known') return `${res.count} 个`;
  if (res.kind === 'availability') {
    if (res.value === 'standard') return '全系标配（是）';
    if (res.value === 'absent') return '确认未配备（否）';
    if (res.value === 'partial') {
      const modeMap = { high_trim: '中高配', option: '选装', package: '选装包' } as const;
      return `部分版本配备（${modeMap[res.mode]} · 需人工核实）`;
    }
  }
  if (res.kind === 'shape') {
    if (res.value === 'full') return '前后贯穿式全覆盖';
    if (res.value === 'short') return '短气帘（非完整贯穿）';
  }
  if (res.kind === 'report' && res.value === 'confirmed') return '碰撞报告已定位（只读参考）';
  return String(res.value);
}

interface AiCandidatePanelProps {
  submissionId: string | null;
  batches: AiCandidateBatch[];
  baseCommitMismatch: boolean;
  editable: boolean;
  busy: boolean;
  serverError: string | null;
  serverErrorTechnicalCode?: string | null;
  expanded: boolean;
  onExpandedChange: (next: boolean) => void;
  onImport: (rawBundleJson: string) => Promise<boolean>;
  onAdoptToForm: (item: AiCandidateItem, note: string) => Promise<void>;
  onDispose: (
    item: AiCandidateItem,
    disposition: 'ignored' | 'manual_filled',
    note: string,
  ) => Promise<void>;
  hasConflictingCurtainTag?: boolean;
  onRemoveConflictingCurtainTag?: () => void;
}

export function AiCandidatePanel({
  submissionId,
  batches,
  baseCommitMismatch,
  editable,
  busy,
  serverError,
  serverErrorTechnicalCode,
  expanded,
  onExpandedChange,
  onImport,
  onAdoptToForm,
  onDispose,
  hasConflictingCurtainTag = false,
  onRemoveConflictingCurtainTag,
}: AiCandidatePanelProps) {
  const [pasteJson, setPasteJson] = useState('');
  const [localError, setLocalError] = useState<string | null>(null);
  const [notesByItem, setNotesByItem] = useState<Record<string, string>>({});

  const fileInputRef = useRef<HTMLInputElement | null>(null);
  const activeReaderRef = useRef<FileReader | null>(null);
  const readTokenRef = useRef(0);
  const mountedRef = useRef(true);
  const latestSubIdRef = useRef<string | null>(submissionId);
  latestSubIdRef.current = submissionId;

  useEffect(() => {
    mountedRef.current = true;
    return () => {
      mountedRef.current = false;
      readTokenRef.current += 1;
      try {
        activeReaderRef.current?.abort();
      } catch {
        // Ignore abort errors on settled FileReader
      }
      activeReaderRef.current = null;
    };
  }, []);

  useEffect(() => {
    readTokenRef.current += 1;
    try {
      activeReaderRef.current?.abort();
    } catch {
      // Ignore abort errors
    }
    activeReaderRef.current = null;
    setPasteJson('');
    setLocalError(null);
    setNotesByItem({});
    if (fileInputRef.current) {
      fileInputRef.current.value = '';
    }
  }, [submissionId]);

  const totalItems = batches.reduce((acc, b) => acc + b.items.length, 0);
  const pendingCount = batches.reduce(
    (acc, b) => acc + b.items.filter((it) => it.disposition === 'pending_review').length,
    0,
  );

  const runImportRaw = async (rawText: string) => {
    const trimmed = rawText.trim();
    if (!trimmed) {
      setLocalError('请先选择 .json 候选包文件或粘贴候选包 JSON 内容');
      return;
    }
    const byteLen = new TextEncoder().encode(rawText).length;
    if (byteLen > MAX_BUNDLE_BYTES) {
      setLocalError('候选包体积超过 1 MiB 上限，已拒绝导入');
      return;
    }
    setLocalError(null);
    const ok = await onImport(rawText);
    if (ok && mountedRef.current) {
      setPasteJson('');
      if (fileInputRef.current) {
        fileInputRef.current.value = '';
      }
    }
  };

  const handleFileChange = (e: ChangeEvent<HTMLInputElement>) => {
    setLocalError(null);
    const file = e.target.files?.[0] ?? null;
    if (!file) return;
    if (file.size > MAX_BUNDLE_BYTES) {
      setLocalError('候选包文件超过 1 MiB 上限，已拒绝导入');
      return;
    }
    const targetSubId = submissionId;
    const myToken = ++readTokenRef.current;
    const reader = new FileReader();
    activeReaderRef.current = reader;
    reader.onload = () => {
      if (activeReaderRef.current === reader) activeReaderRef.current = null;
      if (!mountedRef.current || readTokenRef.current !== myToken || latestSubIdRef.current !== targetSubId) {
        return;
      }
      const text = String(reader.result || '');
      setPasteJson(text);
      void runImportRaw(text);
    };
    reader.onabort = () => {
      if (activeReaderRef.current === reader) activeReaderRef.current = null;
    };
    reader.onerror = () => {
      if (activeReaderRef.current === reader) activeReaderRef.current = null;
      if (mountedRef.current && readTokenRef.current === myToken && latestSubIdRef.current === targetSubId) {
        setLocalError('读取本地候选包 JSON 文件失败');
      }
    };
    reader.readAsText(file, 'utf-8');
  };

  // Collapsed lightweight entry: zero visual disruption to pure manual editing workflow
  if (!expanded) {
    return (
      <section
        data-testid="wb-ai-panel-collapsed"
        className="bg-[var(--bg-surface)] border border-[var(--border-default)] rounded-[4px] px-3.5 py-2.5 flex flex-wrap items-center justify-between gap-2"
      >
        <div className="text-xs text-[var(--text-secondary)]">
          <span className="font-semibold text-[var(--text-primary)]">AI 候选辅助面板（只读可选）</span>
          <span className="ml-2">
            {totalItems > 0
              ? `已导入 ${batches.length} 批 · 共 ${totalItems} 条候选（待核对 ${pendingCount} 条）`
              : '纯人工维护不受影响；如需并排核对仓外离线提取包可展开导入'}
          </span>
        </div>
        <button
          type="button"
          data-testid="wb-ai-toggle-btn"
          onClick={() => onExpandedChange(true)}
          className="min-h-[34px] px-3 rounded-[2px] border border-[var(--border-strong)] bg-[var(--bg-canvas)] hover:bg-[var(--bg-subtle)] text-xs font-semibold text-[var(--text-primary)] cursor-pointer"
        >
          {totalItems > 0 ? '展开 AI 候选面板' : '导入 AI 候选包（可选）'}
        </button>
      </section>
    );
  }

  return (
    <aside
      data-testid="wb-ai-panel"
      className="bg-[var(--bg-surface)] border border-[var(--border-default)] rounded-[4px] p-4 space-y-3"
    >
      <div className="flex flex-wrap items-center justify-between gap-2 pb-2.5 border-b border-[var(--border-subtle)]">
        <div>
          <h3 className="text-xs font-bold text-[var(--text-primary)]">
            AI 候选并排人工核对面板（只读独立层 · 绝不自动保存/提交）
          </h3>
          <p className="text-[12px] text-[var(--text-muted)] mt-0.5">
            后端离线零信任复验 · 仅在人工核对原文后手动回填到草稿表单 · 无 AI 时可随时收起纯人工录入
          </p>
        </div>
        <button
          type="button"
          data-testid="wb-ai-collapse-btn"
          onClick={() => onExpandedChange(false)}
          className="min-h-[32px] px-2.5 rounded-[2px] border border-[var(--border-default)] bg-[var(--bg-canvas)] text-xs text-[var(--text-secondary)] cursor-pointer"
        >
          收起面板
        </button>
      </div>

      {baseCommitMismatch && (
        <div
          data-testid="wb-ai-base-mismatch-warning"
          role="alert"
          className="p-2.5 rounded-[2px] bg-[#FFFBEB] border border-[#F59E0B] text-xs text-[#78350F] font-medium"
        >
          基线差异警示：存在候选包的生成基线与当前工作台活动基线不一致，请逐条核对最新官方原件后再决定是否采纳。
        </div>
      )}

      {(localError || serverError) && (
        <div
          data-testid="wb-ai-error"
          role="alert"
          className="p-2.5 rounded-[2px] bg-[#FEF2F2] border border-[#FCA5A5] text-xs text-[#7F1D1D] font-medium space-y-1"
        >
          <div>{localError || serverError}</div>
          {!localError && serverErrorTechnicalCode && (
            <details className="text-[11px] font-normal text-[#991B1B]">
              <summary className="cursor-pointer select-none">查看排障错误码</summary>
              <div className="font-mono-num mt-0.5">[{serverErrorTechnicalCode}]</div>
            </details>
          )}
        </div>
      )}

      {hasConflictingCurtainTag && (
        <div
          data-testid="wb-ai-curtain-tag-conflict-banner"
          role="alert"
          className="p-2.5 rounded-[2px] bg-[#FEF2F2] border border-[#FCA5A5] text-xs text-[#7F1D1D] space-y-2"
        >
          <p className="font-medium leading-relaxed">
            标签冲突提示：草稿当前包含旧标签「标配侧气帘」，与短气帘或非全系标配设置冲突（采纳不会静默删除旧标签），请确认移除后再保存。
          </p>
          {editable && onRemoveConflictingCurtainTag && (
            <button
              type="button"
              disabled={busy}
              data-testid="wb-ai-remove-curtain-tag-btn"
              onClick={onRemoveConflictingCurtainTag}
              className="min-h-[32px] px-3 rounded-[2px] bg-[#B91C1C] hover:bg-[#991B1B] text-white text-xs font-semibold cursor-pointer disabled:opacity-50"
            >
              确认移除冲突的贯穿标配标签（仅更新本地草稿）
            </button>
          )}
        </div>
      )}

      {/* Import controls */}
      {editable ? (
        submissionId ? (
          <div className="p-3 rounded-[2px] bg-[var(--bg-canvas)] border border-[var(--border-subtle)] space-y-2.5">
            <div className="flex flex-wrap items-center justify-between gap-2">
              <span className="text-xs font-semibold text-[var(--text-primary)]">
                导入离线候选包（不超过 1 MiB · 最多 200 条）
              </span>
              <label className="text-xs text-[var(--accent)] font-medium cursor-pointer">
                <span>选择本地候选包文件</span>
                <input
                  ref={fileInputRef}
                  type="file"
                  accept=".json,application/json"
                  data-testid="wb-ai-file-input"
                  disabled={busy}
                  onChange={handleFileChange}
                  className="ml-2 text-xs text-[var(--text-secondary)]"
                />
              </label>
            </div>
            <textarea
              data-testid="wb-ai-json-input"
              disabled={busy}
              rows={3}
              value={pasteJson}
              onChange={(e) => {
                setPasteJson(e.target.value);
                if (localError) setLocalError(null);
              }}
              placeholder="或直接粘贴离线提取生成的只读候选包内容…"
              className="w-full p-2 rounded-[2px] border border-[var(--border-default)] bg-[var(--bg-surface)] font-mono-num text-xs text-[var(--text-primary)] disabled:bg-[var(--bg-subtle)]"
            />
            <div className="flex items-center justify-between gap-2">
              <span className="text-[11px] text-[var(--text-muted)]">
                纯离线核对；不会自动修改当前草稿内容，也不会改动只读档案
              </span>
              <button
                type="button"
                disabled={busy}
                data-testid="wb-ai-import-btn"
                onClick={() => void runImportRaw(pasteJson)}
                className="min-h-[34px] px-3 rounded-[2px] bg-[#111418] hover:bg-[#272D35] text-white text-xs font-semibold cursor-pointer disabled:opacity-50"
              >
                校验并导入候选包
              </button>
            </div>
          </div>
        ) : (
          <div className="p-2.5 rounded-[2px] bg-[var(--bg-canvas)] border border-[var(--border-subtle)] text-xs text-[var(--text-secondary)]">
            请先点击「创建并保存草稿」生成提交单后，再导入本车型的 AI 候选包（可选）。
          </div>
        )
      ) : (
        <div className="p-2.5 rounded-[2px] bg-[var(--bg-canvas)] border border-[var(--border-subtle)] text-xs text-[var(--text-secondary)]">
          当前提交单处于只读或非可编辑状态，仅可查看已导入的 AI 候选核对记录，不可导入或变更处置。
        </div>
      )}

      {/* Candidate batches & cards */}
      {batches.length === 0 ? (
        <p className="text-xs text-[var(--text-muted)]">
          当前草稿尚未导入任何 AI 候选包，可继续纯人工编辑或上方导入离线候选包。
        </p>
      ) : (
        <div className="space-y-3">
          {batches.map((batch) => (
            <div
              key={batch.batchId}
              data-testid={`wb-ai-batch-${batch.batchId}`}
              className="border border-[var(--border-default)] rounded-[2px] bg-[var(--bg-canvas)] p-3 space-y-2.5"
            >
              <div className="flex flex-wrap items-center justify-between gap-1.5 text-[11px] text-[var(--text-muted)] pb-2 border-b border-[var(--border-subtle)]">
                <span>
                  来源模型：<strong className="text-[var(--text-primary)]">{batch.modelName}</strong> · 共{' '}
                  {batch.itemCount} 条建议
                </span>
                <details className="text-[11px]">
                  <summary className="cursor-pointer select-none">批次技术摘要</summary>
                  <div className="font-mono-num mt-0.5">
                    {batch.adapterMode} · {batch.promptVersion} · 基线 {batch.baseCommit.slice(0, 12)} · SHA:{' '}
                    {batch.bundleSha256.slice(0, 12)}
                  </div>
                </details>
              </div>

              {batch.baseCommitMismatch && (
                <div
                  data-testid={`wb-ai-batch-mismatch-${batch.batchId}`}
                  className="p-2 rounded-[2px] bg-[#FEF3C7] border border-[#F59E0B] text-xs text-[#92400E]"
                >
                  基线不一致：候选包基线 {batch.baseCommit.slice(0, 12)} ≠ 当前工作台基线{' '}
                  {batch.activeBaseCommit.slice(0, 12)}，请谨慎对照最新原件核验。
                </div>
              )}

              <div className="space-y-2.5">
                {batch.items.map((item) => {
                  const adoptable = canAdoptCandidateToForm(item);
                  const isReadOnlyRef = isReadOnlyReferenceField(item.target.fieldKey);
                  const isVisualFallback = item.extractability !== 'text_ok';
                  const hasDowngrade = item.ruleFlags.length > 0 || item.status !== 'ready';
                  const isCurtainStd =
                    item.target.fieldKey === 'hardware.airbags.curtainStandard' &&
                    item.effectiveResult.kind === 'availability' &&
                    item.effectiveResult.value === 'standard';
                  const noteVal = notesByItem[item.itemPk] ?? item.dispositionNote ?? '';
                  const fieldLabel = FIELD_LABELS[item.target.fieldKey] ?? item.target.fieldKey;

                  return (
                    <article
                      key={item.itemPk}
                      data-testid={`wb-ai-item-${item.itemId}`}
                      className="p-3 rounded-[2px] border border-[var(--border-default)] bg-[var(--bg-surface)] space-y-2 text-xs"
                    >
                      <div className="flex flex-wrap items-start justify-between gap-2">
                        <div>
                          <div className="font-bold text-[var(--text-primary)]">
                            {fieldLabel}
                            {item.target.reportKey ? `（${item.target.reportKey}）` : ''}
                          </div>
                          <div className="text-[11px] text-[var(--text-muted)] mt-0.5">
                            {EXTRACTABILITY_LABELS[item.extractability]}
                          </div>
                        </div>
                        <span
                          data-testid={`wb-ai-disp-badge-${item.itemId}`}
                          className={`px-2 py-0.5 rounded-[2px] text-[11px] font-semibold border ${
                            item.disposition === 'adopted_to_form'
                              ? 'bg-[#F0FDF4] border-[#86EFAC] text-[#166534]'
                              : item.disposition === 'manual_filled'
                                ? 'bg-[#EFF6FF] border-[#93C5FD] text-[#1E40AF]'
                                : item.disposition === 'ignored'
                                  ? 'bg-[var(--bg-subtle)] border-[var(--border-default)] text-[var(--text-muted)]'
                                  : 'bg-[#FFFBEB] border-[#FCD34D] text-[#92400E]'
                          }`}
                        >
                          {DISPOSITION_LABELS[item.disposition]}
                        </span>
                      </div>

                      {/* Verbatim locator excerpt */}
                      {item.locator && (
                        <div
                          data-testid={`wb-ai-locator-${item.itemId}`}
                          className="p-2 rounded-[2px] bg-[var(--bg-canvas)] border-l-[3px] border-l-[var(--accent)] text-xs space-y-1"
                        >
                          <div className="font-mono-num text-[11px] text-[var(--text-secondary)]">
                            原文定位：第 {item.locator.page} 页 · {item.locator.section}
                            {item.locator.region ? ` · ${item.locator.region}` : ''}
                          </div>
                          <blockquote className="text-[var(--text-primary)] leading-relaxed">
                            “{item.locator.excerpt}”
                          </blockquote>
                        </div>
                      )}

                      {/* Effective vs Raw Result */}
                      <div className="grid grid-cols-1 sm:grid-cols-2 gap-2 text-xs">
                        <div className="p-2 rounded-[2px] bg-[var(--bg-canvas)] border border-[var(--border-subtle)]">
                          <div className="text-[11px] text-[var(--text-muted)]">规则复验后结论</div>
                          <div className="font-semibold text-[var(--text-primary)] mt-0.5">
                            {formatAiResult(item.effectiveResult)}
                          </div>
                        </div>
                        <div className="p-2 rounded-[2px] bg-[var(--bg-canvas)] border border-[var(--border-subtle)]">
                          <div className="text-[11px] text-[var(--text-muted)]">AI 原始输出</div>
                          <div className="text-[var(--text-secondary)] mt-0.5">
                            {formatAiResult(item.rawResult)}
                          </div>
                        </div>
                      </div>

                      {/* Report facts (for crashTests read-only reference) */}
                      {item.reportFacts && (
                        <div className="p-2 rounded-[2px] bg-[var(--bg-canvas)] border border-[var(--border-subtle)] text-[11px] font-mono-num text-[var(--text-secondary)] space-y-0.5">
                          <div>
                            市场/年份：{item.reportFacts.testMarket} · 测试年 {item.reportFacts.testYear} · 样车年款{' '}
                            {item.reportFacts.sampleModelYear}
                          </div>
                          <div>
                            样车版本：{item.reportFacts.sampleTrim} · 规程：{item.reportFacts.protocolVersion}
                          </div>
                          {item.reportFacts.dimensions.length > 0 && (
                            <div>评估维度：{item.reportFacts.dimensions.join(' / ')}</div>
                          )}
                        </div>
                      )}

                      {/* Visual / Scan / Garbled PDF manual fill alert */}
                      {isVisualFallback && (
                        <div
                          data-testid={`wb-ai-visual-hint-${item.itemId}`}
                          className="p-2 rounded-[2px] bg-[#FFF7ED] border border-[#FDBA74] text-xs text-[#9A3412] font-medium"
                        >
                          人工看图直填提示：{item.fallbackMessage || '本页不适合纯文本提取，请打开官方原件对应页人工看图核填。'}
                        </div>
                      )}

                      {/* Rule downgrade alert */}
                      {!isVisualFallback && (hasDowngrade || item.conflictReasons.length > 0) && (
                        <div
                          data-testid={`wb-ai-downgrade-${item.itemId}`}
                          className="p-2 rounded-[2px] bg-[#FEF2F2] border border-[#FECACA] text-xs text-[#991B1B] space-y-1"
                        >
                          <div className="font-semibold">
                            规则降级 / 人工复核告警（已禁用一键回填）
                          </div>
                          {item.ruleFlags.length > 0 && (
                            <div className="font-mono-num text-[11px]">
                              规则标记：{item.ruleFlags.join(', ')}
                            </div>
                          )}
                          {item.conflictReasons.length > 0 && (
                            <div className="text-[11px]">原因：{item.conflictReasons.join('；')}</div>
                          )}
                          {item.fallbackMessage && <div>{item.fallbackMessage}</div>}
                        </div>
                      )}

                      {/* Read-only reference field notice */}
                      {isReadOnlyRef && (
                        <div
                          data-testid={`wb-ai-readonly-hint-${item.itemId}`}
                          className="p-2 rounded-[2px] bg-[#EFF6FF] border border-[#BFDBFE] text-xs text-[#1E3A8A]"
                        >
                          只读参考，请人工核对后按需填写资料说明（该字段禁止一键回填表单）。
                        </div>
                      )}

                      {/* Partial availability manual notice */}
                      {item.effectiveResult.kind === 'availability' &&
                        item.effectiveResult.value === 'partial' && (
                          <div className="p-2 rounded-[2px] bg-[#FFFBEB] border border-[#FCD34D] text-xs text-[#78350F]">
                            该项为部分配置配备，不能一键回填「是/否」选项，请结合原文人工确认并补充说明。
                          </div>
                        )}

                      {/* Curtain linkage hint */}
                      {isCurtainStd && adoptable && (
                        <div
                          data-testid={`wb-ai-curtain-hint-${item.itemId}`}
                          className="p-2 rounded-[2px] bg-[#F0FDF4] border border-[#BBF7D0] text-xs text-[#166534]"
                        >
                          提示：采纳「标配侧气帘 = 是」后，可按原件核对侧气帘形态（完整贯穿 / 短气帘 / 形态待核实）；两者独立，无需强制设为前后贯穿。
                        </div>
                      )}

                      {/* Manual disposition actions */}
                      {editable && submissionId && (
                        <div className="pt-1.5 border-t border-[var(--border-subtle)] space-y-2">
                          <input
                            type="text"
                            maxLength={120}
                            disabled={busy}
                            data-testid={`wb-ai-note-${item.itemId}`}
                            value={noteVal}
                            onChange={(e) =>
                              setNotesByItem((prev) => ({ ...prev, [item.itemPk]: e.target.value }))
                            }
                            placeholder="可选核对说明（≤120字，禁止本机路径/密钥）"
                            className="w-full min-h-[32px] px-2 rounded-[2px] border border-[var(--border-default)] bg-[var(--bg-canvas)] text-xs"
                          />
                          <div className="flex flex-wrap items-center gap-2">
                            <button
                              type="button"
                              disabled={busy || !adoptable}
                              data-testid={`wb-ai-adopt-${item.itemId}`}
                              onClick={() => void onAdoptToForm(item, noteVal.trim())}
                              className="min-h-[32px] px-3 rounded-[2px] bg-[var(--accent)] hover:bg-[#1E40AF] text-white text-xs font-semibold cursor-pointer disabled:opacity-40 disabled:cursor-not-allowed"
                            >
                              采纳到表单
                            </button>
                            <button
                              type="button"
                              disabled={busy}
                              data-testid={`wb-ai-manual-${item.itemId}`}
                              onClick={() => void onDispose(item, 'manual_filled', noteVal.trim())}
                              className="min-h-[32px] px-2.5 rounded-[2px] border border-[var(--border-strong)] bg-[var(--bg-surface)] hover:bg-[var(--bg-subtle)] text-xs font-medium text-[var(--text-primary)] cursor-pointer disabled:opacity-50"
                            >
                              已人工直填
                            </button>
                            <button
                              type="button"
                              disabled={busy}
                              data-testid={`wb-ai-ignore-${item.itemId}`}
                              onClick={() => void onDispose(item, 'ignored', noteVal.trim())}
                              className="min-h-[32px] px-2.5 rounded-[2px] border border-[var(--border-default)] bg-[var(--bg-canvas)] hover:bg-[var(--bg-subtle)] text-xs text-[var(--text-secondary)] cursor-pointer disabled:opacity-50"
                            >
                              忽略
                            </button>
                          </div>
                        </div>
                      )}
                    </article>
                  );
                })}
              </div>
            </div>
          ))}
        </div>
      )}
    </aside>
  );
}
