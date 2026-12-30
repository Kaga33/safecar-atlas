import { useCallback, useEffect, useLayoutEffect, useRef, useState } from 'react';
import { Problem, type RequestTeam } from './teamSession';
import type { Entry } from './teamContract';
import { catalogConflicts, publicationRequest, siteIssues, type PublishAction, type PublishStatus } from './teamPublish';

const stages = {
  review: ['待核对公开范围', '勾选后会立即在 GitHub 公开仓库创建独立数据 PR 并运行检查。检查通过后，仍需站长手动发布。'],
  checking: ['正在检查公开变更', '检查通过前不能发布。此页会自动核对进度，也可稍后再打开原稿。'],
  ready: ['发布检查已通过', '请核对上方变更。点击发布后会将本次变更合入主线，官网随后更新。'],
  blocked: ['发布已暂停', '请核对数据 PR 的检查结果。若旧分支或主线已有变化，须先对照原稿复核差异，刷新进度不会修改分支。'],
  deploying: ['主线已收录，等待官网更新', '此页会自动核对官网。更新可能需要几分钟，请勿重复发布。'],
  unconfirmed: ['主线已收录，暂时无法核对官网', '请稍后刷新发布进度，无需重复发布。'],
  live: ['已在官网核对', '官网已显示本稿的变更。历史收录明细需在工作台开放登记后另行逐项核对。'],
};
const progressText = {
  status: '正在核对发布进度…',
  prepare: '正在准备公开变更并发起检查，请勿重复操作。',
  publish: '正在提交发布请求，请勿重复操作。',
};
const commit = (value: unknown) => typeof value === 'string' && /^[0-9a-f]{40}$/.test(value);

function validStatus(value: PublishStatus) {
  return value && typeof value.state === 'string' && Object.hasOwn(stages, value.state) &&
    (value.state !== 'unconfirmed' || (typeof value.issue === 'string' && Object.hasOwn(siteIssues, value.issue))) &&
    commit(value.main) && (value.head === undefined || commit(value.head)) &&
    (value.pr === undefined || (Number.isSafeInteger(value.pr) && value.pr > 0)) &&
    (value.state !== 'ready' || (value.pr !== undefined && value.head !== undefined));
}

function readIssue(error: unknown) {
  if (error instanceof Problem) {
    if ([401, 403, 419].includes(error.status)) return '无法确认发布权限，请重新登录站长账号后核对。';
    if (error.status === 409)
      return Object.values(catalogConflicts).find(message => message === error.message) ??
        '原稿、主线或检查结果可能已有变化，请刷新稿件后重新核对。';
    if (error.status === 503) return '暂时无法连接发布服务，请检查网络和仓库授权。';
  }
  return '暂时无法确认发布进度，请恢复连接后重新核对。';
}

// The parent mounts this panel only for an eligible, independently accepted revision.
// Its key changes on every detail load, including a manual reload of the same draft.
export function PublishDesk({ item, api, busy, setWriting }: {
  item: Entry; api: RequestTeam; busy: boolean; setWriting: (writing: boolean) => void;
}) {
  const [status, setStatus] = useState<PublishStatus>();
  const [action, setAction] = useState<PublishAction>();
  const [error, setError] = useState('');
  const active = useRef(false);
  const running = useRef(false);
  const unconfirmed = useRef(false);
  useLayoutEffect(() => {
    active.current = true;
    return () => { active.current = false; };
  }, []);

  const run = useCallback(async (task: PublishAction, observed?: PublishStatus) => {
    const write = task !== 'status';
    if (!active.current || busy || running.current || (write && unconfirmed.current)) return;
    running.current = true;
    setAction(task);
    if (write) {
      unconfirmed.current = true;
      setWriting(true);
    }
    try {
      const body = await publicationRequest(item, task, observed);
      // The user may have changed accounts or left while the browser computed the digest.
      if (!active.current) return;
      const next = await api<PublishStatus>('drafts', body);
      if (!active.current) return;
      if (!validStatus(next) ||
          (task === 'publish' && (next.state !== 'deploying' ||
            (next.pr !== undefined && next.pr !== observed?.pr) ||
            (next.head !== undefined && next.head !== observed?.head))) ||
          (task === 'prepare' && (!['checking', 'ready', 'blocked'].includes(next.state) ||
            next.main !== observed?.main))) throw new Error();
      setStatus(next);
      setError('');
      unconfirmed.current = false;
    } catch (e) {
      if (!active.current) return;
      setError((unconfirmed.current ? '操作结果尚未确认，不会自动重复提交。' : '') + readIssue(e));
    } finally {
      if (active.current) {
        if (write) setWriting(false);
        setAction(undefined);
      }
      running.current = false;
    }
  }, [api, busy, item, setWriting]);

  useEffect(() => {
    if (busy || action || error) return;
    if (!status) {
      void run('status');
      return;
    }
    if (status.state !== 'checking' && status.state !== 'deploying') return;
    const refresh = () => { if (!document.hidden) void run('status'); };
    const timer = setTimeout(refresh, 15000);
    document.addEventListener('visibilitychange', refresh);
    return () => {
      clearTimeout(timer);
      document.removeEventListener('visibilitychange', refresh);
    };
  }, [busy, action, error, status, run]);

  const stage = status && stages[status.state];
  const disabled = busy || !!action;
  return <section aria-label="官网发布" className="min-w-0 space-y-2 rounded-sm border border-slate-300 bg-white p-4 text-sm leading-6">
    <div className="flex flex-wrap items-center justify-between gap-x-3">
      <h3 className="text-base font-bold">官网发布</h3>
      <button type="button" disabled={disabled} onClick={() => run('status')}
        className="min-h-11 cursor-pointer font-semibold text-blue-800 hover:underline disabled:opacity-50">
        {error ? '核对发布进度' : '刷新发布进度'}
      </button>
    </div>
    {error && !action && <p role="alert" className="bg-amber-50 p-3 text-amber-900">{error}</p>}
    <div role="status" className="space-y-1">
      {action ? <p>{progressText[action]}</p> : !error && stage && <>
        <strong className={status.state === 'blocked' || status.state === 'unconfirmed' ? 'text-amber-900' : 'text-blue-900'}>{stage[0]}</strong>
        <p>{status.state === 'unconfirmed' && siteIssues[status.issue]}{stage[1]}</p>
      </>}
    </div>
    {!error && status?.pr && <a className="inline-flex min-h-11 items-center font-semibold text-blue-800 underline"
      target="_blank" rel="noopener noreferrer" href={'https://github.com/Kaga33/safecar-atlas/pull/' + status.pr}>
      查看公开变更 PR #{status.pr} ↗
    </a>}
    {!error && status?.state === 'review' && action !== 'status' && <>
      <p className="text-slate-600">公开内容仅含车型资料变更。申请标题、依据摘要、审核意见、成员身份和附图都不随稿发布。</p>
      <label className="flex min-h-11 cursor-pointer items-center gap-2 bg-blue-50 p-3 text-blue-900">
        <input type="checkbox" className="size-5 shrink-0" disabled={disabled} checked={action === 'prepare'}
          onChange={e => { if (e.target.checked) void run('prepare', status); }} />
        我已核对来源和公开范围，确认这 {Object.keys(item.payload.fields).length} 项变更不含个人信息，同意创建公开 PR 并检查。
      </label>
    </>}
    {!error && status?.state === 'ready' && <button type="button" disabled={disabled}
      className="block min-h-11 w-full cursor-pointer rounded-sm bg-[var(--accent)] px-4 font-semibold text-white disabled:opacity-50 sm:w-auto"
      onClick={() => run('publish', status)}>发布到官网</button>}
    {!error && status?.state === 'live' && <a className="flex min-h-11 items-center font-semibold text-blue-800 underline"
      target="_blank" rel="noopener noreferrer" href={'https://www.safecar.dpdns.org/?car=' + encodeURIComponent(item.target)}>
      查看官网车型资料 ↗
    </a>}
  </section>;
}
