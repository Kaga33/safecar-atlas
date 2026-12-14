import { useEffect, useRef, useState, type ChangeEvent } from 'react';
import { EVIDENCE_CATEGORY_LABELS, type EvidenceImageCategory } from '../../types/car';
import type { EvidenceAssetSummary } from '../types';
import { getWorkbenchApiBase } from '../workbenchSwitch';

const CATEGORIES: EvidenceImageCategory[] = ['spec-sheet', 'airbag', 'seatbelt', 'body-structure', 'other'];

const BOUND_FIELD_OPTIONS: { value: string; label: string }[] = [
  { value: 'price.note', label: 'price.note（价格说明）' },
  { value: 'evidenceImages', label: 'evidenceImages（通用实拍证据）' },
  { value: 'hardware.airbags.note', label: 'hardware.airbags.note（气囊说明）' },
  { value: 'hardware.seatbelts.front.type', label: 'hardware.seatbelts.front.type（前排安全带）' },
  { value: 'hardware.seatbelts.rear.type', label: 'hardware.seatbelts.rear.type（后排安全带）' },
  { value: 'hardware.bodyStructure.frontBumperMaterial', label: 'hardware.bodyStructure.frontBumperMaterial（前防撞梁）' },
  { value: 'dataSourceNote', label: 'dataSourceNote（资料来源说明）' },
];

interface EvidencePanelProps {
  submissionId: string | null;
  assets: EvidenceAssetSummary[];
  editable: boolean;
  hasUnsavedChanges: boolean;
  busy: boolean;
  onUpload: (payload: {
    imageBase64: string;
    caption: string;
    category: string;
    sourceNote: string;
    boundFieldPath: string;
    filenameHint: string;
  }) => Promise<void>;
  onDelete: (assetId: string) => Promise<void>;
}

export function EvidencePanel({
  submissionId,
  assets,
  editable,
  hasUnsavedChanges,
  busy,
  onUpload,
  onDelete,
}: EvidencePanelProps) {
  const [caption, setCaption] = useState('');
  const [category, setCategory] = useState<EvidenceImageCategory>('spec-sheet');
  const [sourceNote, setSourceNote] = useState('');
  const [boundFieldPath, setBoundFieldPath] = useState('price.note');
  const [selectedFile, setSelectedFile] = useState<File | null>(null);
  const [localError, setLocalError] = useState<string | null>(null);
  const apiBase = getWorkbenchApiBase();

  // R2-06: Track active FileReader, submission identity, and mount state to prevent cross-submission leaks.
  const fileInputRef = useRef<HTMLInputElement | null>(null);
  const activeReaderRef = useRef<FileReader | null>(null);
  const readTokenRef = useRef(0);
  const mountedRef = useRef(true);
  const latestSubmissionIdRef = useRef<string | null>(submissionId);
  latestSubmissionIdRef.current = submissionId;

  useEffect(() => {
    mountedRef.current = true;
    return () => {
      mountedRef.current = false;
      readTokenRef.current += 1;
      try {
        activeReaderRef.current?.abort();
      } catch {
        // Ignore abort errors on already-settled FileReader
      }
      activeReaderRef.current = null;
    };
  }, []);

  useEffect(() => {
    // Belt-and-suspenders reset whenever submissionId changes (in addition to React key remounting).
    readTokenRef.current += 1;
    try {
      activeReaderRef.current?.abort();
    } catch {
      // Ignore abort errors
    }
    activeReaderRef.current = null;
    setCaption('');
    setCategory('spec-sheet');
    setSourceNote('');
    setBoundFieldPath('price.note');
    setSelectedFile(null);
    setLocalError(null);
    if (fileInputRef.current) {
      fileInputRef.current.value = '';
    }
  }, [submissionId]);

  const handleFileChange = (e: ChangeEvent<HTMLInputElement>) => {
    setLocalError(null);
    const f = e.target.files?.[0] ?? null;
    if (f && f.size > 5 * 1024 * 1024) {
      setLocalError('单张图片不能超过 5 MiB');
      setSelectedFile(null);
      return;
    }
    setSelectedFile(f);
  };

  const handleUploadClick = async () => {
    if (hasUnsavedChanges) {
      setLocalError('请先保存当前草稿修改后再上传证据图，避免未保存字段被覆盖');
      return;
    }
    if (!submissionId) {
      setLocalError('请先保存草稿后再上传证据图');
      return;
    }
    if (!selectedFile) {
      setLocalError('请选择 JPEG / PNG / WebP 图片文件');
      return;
    }
    if (!caption.trim()) {
      setLocalError('请填写图片说明（caption）');
      return;
    }
    setLocalError(null);
    const targetSubId = submissionId;
    const myToken = ++readTokenRef.current;
    const capturedCaption = caption.trim();
    const capturedCategory = category;
    const capturedSourceNote = sourceNote.trim();
    const capturedBoundFieldPath = boundFieldPath.trim() || 'evidenceImages';
    const capturedFilename = selectedFile.name;

    let base64: string | null = null;
    try {
      base64 = await new Promise<string | null>((resolve, reject) => {
        const reader = new FileReader();
        activeReaderRef.current = reader;
        reader.onload = () => {
          if (activeReaderRef.current === reader) {
            activeReaderRef.current = null;
          }
          const result = String(reader.result || '');
          const comma = result.indexOf(',');
          resolve(comma >= 0 ? result.slice(comma + 1) : result);
        };
        reader.onabort = () => {
          if (activeReaderRef.current === reader) {
            activeReaderRef.current = null;
          }
          resolve(null);
        };
        reader.onerror = () => {
          if (activeReaderRef.current === reader) {
            activeReaderRef.current = null;
          }
          reject(new Error('读取图片文件失败'));
        };
        reader.readAsDataURL(selectedFile);
      });
    } catch (err) {
      if (mountedRef.current && readTokenRef.current === myToken && latestSubmissionIdRef.current === targetSubId) {
        setLocalError(err instanceof Error ? err.message : '读取图片文件失败');
      }
      return;
    }

    // R2-06: Discard result immediately if panel unmounted, reader was aborted, or submission switched mid-read!
    if (
      base64 === null ||
      !mountedRef.current ||
      readTokenRef.current !== myToken ||
      latestSubmissionIdRef.current !== targetSubId
    ) {
      return;
    }

    await onUpload({
      imageBase64: base64,
      caption: capturedCaption,
      category: capturedCategory,
      sourceNote: capturedSourceNote,
      boundFieldPath: capturedBoundFieldPath,
      filenameHint: capturedFilename,
    });

    if (mountedRef.current && readTokenRef.current === myToken && latestSubmissionIdRef.current === targetSubId) {
      setCaption('');
      setSourceNote('');
      setSelectedFile(null);
      if (fileInputRef.current) {
        fileInputRef.current.value = '';
      }
    }
  };

  return (
    <section className="bg-[var(--bg-surface)] border border-[var(--border-default)] rounded-[4px] p-4 space-y-3">
      <div className="flex flex-wrap items-center justify-between gap-2 pb-2 border-b border-[var(--border-subtle)]">
        <h3 className="text-xs font-bold text-[var(--text-primary)]">
          证据图片管理与字段绑定（服务端强制剥离 EXIF 重编码 WebP · 私有暂存鉴权预览 · CAS 乐观锁）
        </h3>
        <span className="font-mono-num text-[12px] text-[var(--text-muted)]">
          已暂存 {assets.length} 张
        </span>
      </div>

      {editable && hasUnsavedChanges && (
        <div
          data-testid="wb-evidence-dirty-lock"
          className="p-2.5 rounded-[2px] bg-[#FFFBEB] border border-[#FCD34D] text-xs text-[#78350F]"
        >
          检测到未保存草稿改动：请先保存草稿，再上传或移除证据图片，防止覆盖未保存修改。
        </div>
      )}

      {editable && (
        <div className="grid grid-cols-1 sm:grid-cols-12 gap-2 items-end bg-[var(--bg-canvas)] p-3 rounded-[2px] border border-[var(--border-subtle)]">
          <label className="sm:col-span-3 block text-xs">
            <span className="text-[var(--text-secondary)]">选择图片（≤5 MiB）</span>
            <input
              ref={fileInputRef}
              type="file"
              data-testid="wb-evidence-file-input"
              accept="image/jpeg,image/png,image/webp"
              disabled={hasUnsavedChanges}
              onChange={handleFileChange}
              className="mt-1 block w-full text-xs text-[var(--text-primary)]"
            />
          </label>
          <label className="sm:col-span-3 block text-xs">
            <span className="text-[var(--text-secondary)]">图片说明 *</span>
            <input
              type="text"
              data-testid="wb-evidence-caption-input"
              disabled={hasUnsavedChanges}
              value={caption}
              onChange={(e) => setCaption(e.target.value)}
              placeholder="例如：2026款配置表截图"
              className="mt-1 w-full min-h-[38px] px-2.5 rounded-[2px] border border-[var(--border-default)] bg-[var(--bg-surface)] text-xs"
            />
          </label>
          <label className="sm:col-span-2 block text-xs">
            <span className="text-[var(--text-secondary)]">证据分类</span>
            <select
              data-testid="wb-evidence-category-select"
              disabled={hasUnsavedChanges}
              value={category}
              onChange={(e) => setCategory(e.target.value as EvidenceImageCategory)}
              className="mt-1 w-full min-h-[38px] px-2 rounded-[2px] border border-[var(--border-default)] bg-[var(--bg-surface)] text-xs"
            >
              {CATEGORIES.map((c) => (
                <option key={c} value={c}>
                  {EVIDENCE_CATEGORY_LABELS[c]}
                </option>
              ))}
            </select>
          </label>
          <label className="sm:col-span-2 block text-xs">
            <span className="text-[var(--text-secondary)]">语义绑定字段</span>
            <select
              data-testid="wb-evidence-bound-field-select"
              disabled={hasUnsavedChanges}
              value={boundFieldPath}
              onChange={(e) => setBoundFieldPath(e.target.value)}
              className="mt-1 w-full min-h-[38px] px-2 rounded-[2px] border border-[var(--border-default)] bg-[var(--bg-surface)] font-mono-num text-xs"
            >
              {BOUND_FIELD_OPTIONS.map((opt) => (
                <option key={opt.value} value={opt.value}>
                  {opt.label}
                </option>
              ))}
            </select>
          </label>
          <button
            type="button"
            disabled={busy || !submissionId || hasUnsavedChanges}
            data-testid="wb-upload-evidence-btn"
            onClick={() => void handleUploadClick()}
            className="sm:col-span-2 min-h-[38px] px-3 rounded-[2px] bg-[#111418] hover:bg-[#272D35] text-white text-xs font-semibold cursor-pointer disabled:opacity-50"
          >
            上传并清洗 WebP
          </button>
          <label className="sm:col-span-12 block text-xs">
            <span className="text-[var(--text-secondary)]">图片来源说明（可选）</span>
            <input
              type="text"
              data-testid="wb-evidence-source-input"
              disabled={hasUnsavedChanges}
              value={sourceNote}
              onChange={(e) => setSourceNote(e.target.value)}
              placeholder="例如：官网公开配置表 / 车主实拍"
              className="mt-1 w-full min-h-[36px] px-2.5 rounded-[2px] border border-[var(--border-default)] bg-[var(--bg-surface)] text-xs"
            />
          </label>
        </div>
      )}

      {localError && (
        <p data-testid="wb-evidence-local-error" className="text-xs text-[#B91C1C] font-medium">
          {localError}
        </p>
      )}

      {assets.length > 0 ? (
        <div className="grid grid-cols-1 md:grid-cols-2 gap-2.5">
          {assets.map((asset) => (
            <div
              key={asset.assetId}
              className="flex items-start gap-3 p-2.5 rounded-[2px] border border-[var(--border-default)] bg-[var(--bg-canvas)]"
            >
              <img
                src={`${apiBase}${asset.previewUrl}`}
                alt={asset.caption}
                className="w-20 h-16 object-cover rounded-[2px] border border-[var(--border-subtle)] bg-white shrink-0"
              />
              <div className="min-w-0 flex-1 text-xs space-y-0.5">
                <div className="font-semibold text-[var(--text-primary)] truncate">{asset.caption}</div>
                <div className="font-mono-num text-[12px] text-[var(--text-muted)] truncate">
                  {asset.canonicalUrl}
                </div>
                <div className="font-mono-num text-[12px] text-[var(--text-secondary)]">
                  绑定：{asset.boundFieldPath} · {asset.width}×{asset.height} · {(asset.sizeBytes / 1024).toFixed(1)} KB
                </div>
                <div className="font-mono-num text-[12px] text-[var(--text-muted)] truncate">
                  SHA-256: {asset.sha256.slice(0, 16)}…
                </div>
              </div>
              {editable && (
                <button
                  type="button"
                  disabled={busy || hasUnsavedChanges}
                  onClick={() => void onDelete(asset.assetId)}
                  className="min-h-[32px] px-2 rounded-[2px] border border-[#FECACA] bg-[#FEF2F2] text-[#B91C1C] text-xs font-medium cursor-pointer disabled:opacity-50"
                >
                  移除
                </button>
              )}
            </div>
          ))}
        </div>
      ) : (
        <p className="text-xs text-[var(--text-muted)]">尚未上传关联证据图片</p>
      )}
    </section>
  );
}
