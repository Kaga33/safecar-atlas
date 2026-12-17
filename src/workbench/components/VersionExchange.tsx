import { useEffect, useRef, useState } from 'react';
import VersionBrowser from '../../components/VersionBrowser';
import { useVersionNavigation } from '../../utils/versionNavigation';
import { readCandidate, type CatalogSource, type Candidate } from '../../utils/versionRelease';
import { previewMapping, versionPackage, type VersionPreview, type VersionScope } from '../api';
import { formatApiErrorZh } from '../zhLabels';

const button = 'min-h-11 px-2 text-sm font-semibold text-[var(--accent)] disabled:opacity-50';

function useExchange() {
  const pending = useRef<AbortController | null>(null);
  const [message, setMessage] = useState('');
  const [busy, setBusy] = useState(false);
  useEffect(() => () => pending.current?.abort(), []);
  async function run(task: (signal: AbortSignal) => Promise<string>) {
    if (pending.current) return;
    const controller = new AbortController();
    pending.current = controller;
    setBusy(true);
    setMessage('');
    try {
      const result = await task(controller.signal);
      if (!controller.signal.aborted) setMessage(result);
    } catch (error) {
      if (!controller.signal.aborted) setMessage(formatApiErrorZh(error).message);
    } finally {
      pending.current = null;
      if (!controller.signal.aborted) setBusy(false);
    }
  }
  return { busy, run, message };
}

export function ImportMapping({ csrf, baseCommit, open }: {
  csrf: string; baseCommit: string; open: (preview: VersionPreview) => void;
}) {
  const { busy, run, message } = useExchange();
  return <details className="min-w-0 max-w-full text-sm">
    <summary className={button + ' leading-[44px]'}>跨基线复核</summary>
    <p className="max-w-sm">选择旧基线的单版本候选包。仅提取版本身份和来源，仍需重新核对并送审。</p>
    <label className="block py-2">版本文件（JSON，最多 64 KB）
      <input type="file" accept=".json,application/json" disabled={busy}
        className="block min-h-11 w-full min-w-0 max-w-xs py-2 text-base" onChange={event => {
          const file = event.target.files?.[0];
          event.target.value = '';
          if (!file) return;
          void run(async signal => {
            if (file.size > 65536) return '文件超过 64 KB。';
            const preview = await previewMapping(csrf, baseCommit, await file.text(), signal);
            if (!signal.aborted) open(preview);
            return '';
          });
        }} />
    </label>
    <span role="status">{busy ? '正在核对基线…' : message}</span>
  </details>;
}

export function DownloadVersion({ csrf, scope, catalog }: {
  catalog: CatalogSource;
  csrf: string; scope: VersionScope & { carId: string; submissionId: string | null };
}) {
  const { busy, run, message } = useExchange();
  const [candidate, setCandidate] = useState<Candidate>();
  const navigation = useVersionNavigation({ privatePreview: true });
  useEffect(() => {
    if (navigation.page === 'closed') setCandidate(undefined);
  }, [navigation.page]);
  return <div className="min-w-0 text-sm">
    <button type="button" className={button} disabled={busy} onClick={() => void run(async signal => {
      const result = await versionPackage(csrf, scope, signal);
      const data = await readCandidate(catalog, scope, result);
      if (!signal.aborted) {
        setCandidate(data);
        navigation.open();
      }
      return '';
    })}>主站版本预览</button>
    {candidate && <VersionBrowser cars={catalog.cars} mappings={Object.values(catalog.versionMappings).flat()}
      candidate={candidate} navigation={navigation} />}
    <button type="button" className={button} disabled={busy} onClick={() => void run(async signal => {
      const result = await versionPackage(csrf, scope, signal);
      if (signal.aborted) return '';
      const url = URL.createObjectURL(new Blob([result.contents], { type: 'application/json' }));
      const anchor = document.createElement('a');
      anchor.download = scope.carId + '-' + scope.versionId + '-' + result.sha256.slice(0, 10) + '.json';
      anchor.href = url;
      anchor.click();
      window.setTimeout(() => URL.revokeObjectURL(url), 30000);
      return '已生成候选包，未发布。摘要 ' + result.sha256.slice(0, 12);
    })}>{scope.submissionId ? '下载单版本资料候选包' : '下载版本映射候选包'}</button>
    <span role="status" className="block break-all text-xs">{busy ? '核对中…' : message}</span>
  </div>;
}
