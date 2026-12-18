import { useEffect, useRef, useState } from 'react';
import type { CarModel } from '../../types/car';
import { isActiveCar } from '../../utils/catalogVisibility';
import { previewTeamReview, WorkbenchApiError, type fetchBaseCatalog, type TeamReview } from '../api';
import { carTitle } from '../carDirectory';
import { getWorkbenchApiBase } from '../workbenchSwitch';
import { formatApiErrorZh, formatDiffValueZh, formatFieldPathZh } from '../zhLabels';

type Catalog = Awaited<ReturnType<typeof fetchBaseCatalog>>;
type Preview = { result: TeamReview; original: CarModel; draft: CarModel };

function requireFile(valid: unknown): asserts valid {
  if (!valid) throw new Error('Invalid review');
}

// Only ever apply the few fields actually shown, to a fresh copy of this local catalog entry.
export async function readTeamReview(catalog: Catalog, raw: string, result: TeamReview): Promise<Preview> {
  const data = JSON.parse(raw);
  const bytes = new TextEncoder().encode(raw);
  const sha = new Uint8Array(await crypto.subtle.digest('SHA-256', bytes));
  requireFile(result.sha256 === Array.from(sha, (b) => b.toString(16).padStart(2, '0')).join('') &&
    data.schema === 'SafeCarTeamReviewV1' && data.kind === 'edit_car' && result.target === data.target &&
    result.baseCommit === catalog.baseCommit && Number.isSafeInteger(result.warnings) && result.warnings >= 0 &&
    JSON.stringify(result.fields) === JSON.stringify(data.fields) && Object.keys(result.fields).length);
  const original = catalog.cars.find((row) => row.id === result.target);
  requireFile(original && isActiveCar(original) && original.verificationStatus === 'unverified' &&
    catalog.versionsByCar[original.id]?.length === 1 &&
    catalog.versionsByCar[original.id][0].versionId === original.id && !catalog.mappingRevisions[original.id]);
  const draft = structuredClone(original);
  for (const [key, value] of Object.entries(result.fields)) {
    switch (key) {
      case 'price.msrpMin':
      case 'price.msrpMax':
        requireFile(typeof value === 'number' && Number.isFinite(value) && value >= 0 && value <= 100000);
        draft.price[key === 'price.msrpMin' ? 'msrpMin' : 'msrpMax'] = value;
        break;
      case 'price.note':
        requireFile(typeof value === 'string');
        draft.price.note = value;
        break;
      case 'keywords':
        requireFile(Array.isArray(value) && value.every((word) => typeof word === 'string'));
        draft.keywords = value;
        break;
      case 'dataSourceNote':
        requireFile(value === null || typeof value === 'string');
        if (value === null) delete draft.dataSourceNote;
        else draft.dataSourceNote = value;
        break;
      case 'referenceLinks': {
        const count = original.referenceLinks.length;
        requireFile(Array.isArray(value) && value.length > count &&
          JSON.stringify(value.slice(0, count)) === JSON.stringify(original.referenceLinks));
        draft.referenceLinks = value;
        break;
      }
      default:
        throw new Error('Unexpected field');
    }
  }
  return { result, original, draft };
}

function changeText(car: CarModel, key: string, side: 'before' | 'after') {
  const value = key.split('.').reduce<unknown>((row, part) => (row as Record<string, unknown>)[part], car);
  return formatDiffValueZh(value, key, { side });
}

export function TeamImport({ catalog, csrf, busy, onLoad }: {
  catalog: Catalog; csrf: string; busy: boolean; onLoad: (car: CarModel) => void;
}) {
  const pending = useRef<AbortController | null>(null);
  const picker = useRef<HTMLInputElement>(null);
  const [review, setReview] = useState<Preview>();
  const [confirmed, setConfirmed] = useState(false);
  const [reading, setReading] = useState(false);
  const [message, setMessage] = useState('');
  useEffect(() => () => pending.current?.abort(), []);
  const current = review && catalog.cars.includes(review.original) && !catalog.versionMappings[review.original.id]?.length
    ? review : undefined;

  async function read(file: File) {
    if (pending.current) return;
    const controller = new AbortController();
    const { signal } = controller;
    pending.current = controller;
    setReview(undefined);
    setConfirmed(false);
    setReading(true);
    setMessage('');
    try {
      const url = new URL(getWorkbenchApiBase() || '/', window.location.href);
      requireFile(['127.0.0.1', 'localhost', '[::1]'].includes(url.hostname));
      requireFile(file.size > 0 && file.size <= 65536);
      const raw = new TextDecoder('utf-8', { fatal: true, ignoreBOM: true }).decode(await file.arrayBuffer());
      requireFile(JSON.parse(raw)?.schema === 'SafeCarTeamReviewV1');
      const result = await previewTeamReview(csrf, catalog.baseCommit, raw, signal);
      const value = await readTeamReview(catalog, raw, result);
      if (!signal.aborted) setReview(value);
    } catch (error) {
      const fallback = '请核对复核单、当前在售车型与本机目录。';
      if (!signal.aborted) setMessage(error instanceof WorkbenchApiError ? formatApiErrorZh(error, fallback).message : fallback);
    } finally {
      pending.current = null;
      if (!signal.aborted) setReading(false);
    }
  }

  return (
    <details className="min-w-0 space-y-3 text-sm">
      <summary className="min-h-11 cursor-pointer py-3 font-semibold">团队复核单</summary>
      <p>选择站长私下交接的 JSON 文件，最多 64 KiB。仅在本机核对，不保存、送审或发布。</p>
      <button type="button" className="min-h-11 cursor-pointer rounded-sm border border-[var(--border-default)] px-3 font-semibold"
        disabled={busy || reading} onClick={() => picker.current?.click()}>
        {current ? '更换复核单' : '选择团队复核单'}
      </button>
      <input ref={picker} type="file" accept=".json,application/json" aria-label="选择团队复核单"
        hidden disabled={busy || reading}
        onChange={(event) => {
          const file = event.target.files?.[0];
          event.target.value = '';
          if (file) void read(file);
        }} />
      <p role="status">{reading ? '正在核对目录和变更…' : message}</p>
      {current && (
        <div className="space-y-3 break-words">
          <strong>{carTitle(current.original)} · {current.original.id}</strong>
          <p className="break-all">文件 SHA-256　{current.result.sha256}</p>
          <p>已通过本机目录检查。全库提醒 {current.result.warnings} 项。请向站长核对摘要和依据，文件不能证明审批身份。</p>
          {Object.keys(current.result.fields).map((key) => (
            <section key={key} className="space-y-1 border-t border-[var(--border-subtle)] pt-2">
              <strong>{formatFieldPathZh(key)}</strong>
              <p className="whitespace-pre-wrap break-all">原资料　{changeText(current.original, key, 'before')}</p>
              <p className="whitespace-pre-wrap break-all">建议　{changeText(current.draft, key, 'after')}</p>
            </section>
          ))}
          <label className="flex min-h-11 items-center gap-2">
            <input type="checkbox" className="h-5 w-5 shrink-0" checked={confirmed} onChange={(e) => setConfirmed(e.target.checked)} />
            已与站长核对文件摘要、车型、全部变更和来源
          </label>
          <button type="button" className="min-h-11 rounded-sm bg-[var(--accent)] px-4 font-semibold text-white disabled:opacity-50"
            disabled={busy || !confirmed} onClick={() => {
              setConfirmed(false);
              onLoad(current.draft);
            }}>载入未保存草稿</button>
        </div>
      )}
    </details>
  );
}
