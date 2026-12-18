import { useEffect, useLayoutEffect, useRef, useState } from 'react';
import type { CarModel } from '../../types/car';
import {
  changeVersion, fetchBaseCatalog, makeIdempotencyKey, versionRequests,
  type Proposal, type VersionAction, type VersionRequest,
} from '../api';
import { VersionIdentity } from '../../components/VersionIdentity';
import { powerNames } from '../../utils/versionRelease';
import { carTitle } from '../carDirectory';
import { formatApiErrorZh, formatBeijingTime } from '../zhLabels';
import { DownloadVersion, ImportMapping } from './VersionExchange';
import { TeamImport } from './TeamImport';
import { CarPicker } from './CarPicker';
import { versionLabel } from './ReportPanel';
import { versionPreview, type VersionGroup } from '../versionPreview';
import { VersionGroups, VersionPreview } from './VersionPreview';

type Catalog = Awaited<ReturnType<typeof fetchBaseCatalog>>;
type Props = { catalog: Catalog; csrf: string; admin: boolean; update: (catalog: Catalog) => void };
const labels = {
  recheck: '跨基线复核', initial: '补充首个版本', year: '新增年款', generation: '换代', power: '新增动力', trim: '新增配置', correction: '纠错',
};
const heading = 'border-l-[3px] border-[var(--accent)] pl-2 text-base font-bold';
const states = {
  draft: '草稿', submitted: '待开审', reviewing: '审核中', returned: '已退回', approved: '本机已核准',
  rejected: '已拒绝', cancelled: '已取消',
};
const control = 'mt-1 block disabled:bg-[var(--bg-canvas)] disabled:text-[var(--text-primary)] disabled:opacity-100 min-h-11 w-full min-w-0 rounded-sm border border-[var(--border-strong)] bg-white px-2 text-base';
const button = 'min-h-11 cursor-pointer px-3 text-sm text-[var(--accent)] font-semibold disabled:opacity-50';
const primary = 'min-h-11 flex-1 cursor-pointer whitespace-nowrap rounded-sm bg-[var(--accent)] px-4 font-semibold text-white disabled:opacity-50';
const terminal = (r: VersionRequest) => ['approved', 'rejected', 'cancelled'].includes(r.state);

function tabId() {
  const key = 'workbench-version-tab';
  try {
    const id = sessionStorage.getItem(key) || makeIdempotencyKey('tab');
    sessionStorage.setItem(key, id);
    return id;
  } catch { return makeIdempotencyKey('tab'); }
}

export function VersionPanel({ busy, onLoad, ...props }: Props & { busy: boolean; onLoad: (car: CarModel) => void }) {
  const { catalog, update } = props;
  const [device] = useState(tabId);
  const [items, setItems] = useState<VersionRequest[]>([]);
  const [selected, select] = useState<{ car: CarModel; row?: VersionRequest; imported?: Proposal }>();
  const [reload, refresh] = useState(0);
  const [error, setError] = useState('');
  const [loading, setLoading] = useState(true);

  useEffect(() => {
    if (selected) return;
    const controller = new AbortController();
    const signal = controller.signal;
    setLoading(true);
    Promise.all([versionRequests(signal), reload ? fetchBaseCatalog(signal) : null]).then(([list, latest]) => {
      if (signal.aborted) return;
      if (list.baseCommit !== catalog.baseCommit || (latest && latest.baseCommit !== catalog.baseCommit)) {
        setError('目录基线已更新，请先保留输入并重新载入工作台。');
        return;
      }
      if (latest) update(latest);
      setItems(list.items);
      setError('');
    }).catch(err => { if (!signal.aborted) setError(formatApiErrorZh(err).message); })
      .finally(() => { if (!signal.aborted) setLoading(false); });
    return () => controller.abort();
  }, [selected, reload, catalog.baseCommit, update]);

  function open(id: string, row?: VersionRequest) {
    const car = catalog.cars.find(c => c.id === id);
    if (car) select({ car, row: row ?? items.find(r => r.carId === id && !terminal(r)) });
  }
  return <>
    <TeamImport catalog={catalog} csrf={props.csrf} busy={busy || loading || !!selected} onLoad={onLoad}
      onVersion={(car, imported) => select({ car, imported })} />
    {!loading && !error && <CarPicker label="新增版本或纠错" cars={catalog.cars} onPick={id => open(id)} />}
    {!loading && !error && <ImportMapping csrf={props.csrf} baseCommit={catalog.baseCommit} open={preview => {
      const car = catalog.cars.find(c => c.id === preview.carId);
      if (car) select({ car, imported: preview.proposal });
    }} />}
    <details className="min-w-0 max-w-full text-sm">
      <summary className={button + ' leading-[44px]'}>版本申请（{items.filter(r => !terminal(r)).length}）</summary>
      <button className={button} disabled={loading} onClick={() => refresh(n => n + 1)}>刷新版本列表</button>
      {items.map(row => {
        const car = catalog.cars.find(c => c.id === row.carId);
        return car && <button className={button + ' block w-full break-all border-t border-[var(--border-subtle)] text-left'}
          key={row.id} disabled={loading || !!error} onClick={() => open(row.carId, row)}>
          {carTitle(car)} · {labels[row.proposal.kind]} · {states[row.state]}
          <span className="block text-xs font-normal text-[var(--text-secondary)]">{formatBeijingTime(row.updatedAt)}</span>
        </button>;
      })}
    </details>
    {error && <span role="alert" className="text-sm">{error}</span>}
    {selected && <VersionDialog {...props} {...selected} device={device}
      close={() => { select(undefined); refresh(n => n + 1); }} />}
  </>;
}

function VersionDialog({ catalog, car, row, imported, admin, csrf, device, close }:
  Props & { car: CarModel; row?: VersionRequest; imported?: Proposal; device: string; close: () => void }) {
  const mappings = catalog.versionMappings[car.id] ?? [];
  const first = mappings[0];
  const anchors = catalog.cars.filter(c => c.brand === car.brand && catalog.versionMappings[c.id]?.[0].seriesId === c.id);
  const [record, setRecord] = useState(row);
  const [form, setForm] = useState<Proposal>(row?.proposal ?? imported ?? {
    seriesId: first?.seriesId ?? car.id, seriesName: first?.seriesName ?? '', kind: first ? 'year' : 'initial',
    modelYear: 'unknown', generation: 'unknown', power: 'unknown', trim: null, versionId: null, note: '', sourceUrl: '',
  });
  const [reason, setReason] = useState('');
  const [dirty, setDirty] = useState(!!imported && !imported.origin);
  const [busy, setBusy] = useState(false);
  const [notice, setNotice] = useState('');
  const [failed, setFailed] = useState(false);
  const dialog = useRef<HTMLDialogElement>(null);
  const pending = useRef<AbortController | null>(null);
  const retry = useRef({ json: '', key: '' });
  const editable = !record || (record.mine && ['draft', 'returned'].includes(record.state));
  const review = admin && record && !record.mine;
  const original = form.kind === 'correction' && (!record || !terminal(record))
    ? catalog.versionsByCar[car.id].find(v => v.market === 'CN' && v.versionId === form.versionId) : undefined;
  const [group, setGroup] = useState<VersionGroup>(form.origin ? 'evidence' : 'series');
  const [preview, setPreview] = useState(false);
  const reading = preview || !editable;
  const originalSource = original && mappings.find(v => v.versionId === original.versionId)?.sourceIds[0];
  const view = versionPreview(form, original, originalSource, catalog.versionSourceHosts);
  const anchor = form.seriesId !== car.id && catalog.cars.find(c => c.id === form.seriesId);
  const content = useRef<HTMLDivElement>(null);

  function showGroup(next: VersionGroup) {
    setGroup(next);
    setPreview(false);
    dialog.current?.scrollTo(0, 0);
  }
  useLayoutEffect(() => {
    dialog.current?.scrollTo(0, 0);
    content.current?.focus({ preventScroll: true });
  }, [reading, group]);

  function confirmReset() {
    return !(form.note || form.sourceUrl || form.trim || form.modelYear !== 'unknown' ||
      form.generation !== 'unknown' || form.power !== 'unknown') ||
      window.confirm('切换会重置当前版本资料、来源和依据说明，确定切换？');
  }

  function restore(field: 'modelYear' | 'generation' | 'trim' | 'power') {
    if (!editable || !original || original[field] === form[field]) return null;
    return <button type="button" className="min-h-11 cursor-pointer text-xs text-[var(--accent)]"
      onClick={() => edit({ [field]: original[field] })}>恢复原值</button>;
  }

  useEffect(() => {
    const node = dialog.current!;
    node.showModal();
    return () => { pending.current?.abort(); node.close(); };
  }, []);
  useEffect(() => {
    if (!dirty && !reason) return;
    const guard = (e: BeforeUnloadEvent) => { e.preventDefault(); e.returnValue = true; };
    window.addEventListener('beforeunload', guard);
    return () => window.removeEventListener('beforeunload', guard);
  }, [dirty, reason]);

  function edit(changes: Partial<Proposal>) {
    setForm(prev => ({ ...prev, ...changes }));
    setDirty(true);
    setFailed(false);
    setNotice('');
  }
  function dismiss() {
    if (busy || ((dirty || reason) && !window.confirm('关闭将放弃尚未保存的输入，确定关闭？'))) return false;
    close();
    return true;
  }

  function back() {
    if (preview && editable) {
      showGroup(group);
      return false;
    }
    return dismiss();
  }
  // Returning from /workbench to the catalog is same-document navigation:
  // beforeunload alone cannot protect unsaved inputs. Store no form data here.
  const onBack = useRef(back);
  useLayoutEffect(() => { onBack.current = back; });
  useEffect(() => {
    const url = location.href;
    let active = true;
    function mark() { history.pushState({ versionDialog: true }, '', url); }
    // Let StrictMode finish its setup/cleanup probe before adding the entry.
    queueMicrotask(() => { if (active && !history.state?.versionDialog) mark(); });
    function pop() {
      if (location.href === url && !history.state?.versionDialog && !onBack.current()) mark();
    }
    window.addEventListener('popstate', pop);
    return () => {
      active = false;
      window.removeEventListener('popstate', pop);
      if (location.href === url && history.state?.versionDialog) history.back();
    };
  }, []);
  async function act(action: VersionAction) {
    if (pending.current) return;
    const writing = ['create', 'save', 'submit'].includes(action);
    const decision = ['return', 'approve', 'reject'].includes(action);
    if (writing && view.issue) {
      setNotice(view.issue);
      setFailed(true);
      return;
    }
    if (decision && !reason.trim()) { setNotice('请填写审核意见。'); return; }
    if (action === 'cancel' && !window.confirm('确定取消本次申请？已保存的历史记录将保留。')) return;
    if (action === 'approve' && !window.confirm('已核对国内版本和来源，确认核准本机映射？')) return;
    const controller = new AbortController();
    pending.current = controller;
    setBusy(true);
    setFailed(false);
    const body = {
      action, carId: car.id, baseCommit: catalog.baseCommit, mappingRevision: catalog.mappingRevisions[car.id] ?? 0,
      expectedRevision: record?.revision ?? 0, id: record?.id,
      ...(writing ? { proposal: { ...form, seriesName: form.seriesName.trim(), trim: form.trim?.trim() || null,
        sourceUrl: form.sourceUrl.trim(), note: form.note.trim() } } : {}),
      ...(!decision && action !== 'start' && action !== 'release' ? { device } : {}),
      ...(decision ? { reason: reason.trim() } : {}),
    };
    const json = JSON.stringify(body);
    if (retry.current.json !== json) retry.current = { json, key: makeIdempotencyKey('version') };
    try {
      const result = await changeVersion(csrf, body, retry.current.key, controller.signal);
      if (controller.signal.aborted) return;
      setRecord(result);
      setForm(result.proposal);
      setDirty(false);
      setReason('');
      setNotice(action === 'save' || action === 'create' ? '已保存 · 第 ' + result.revision + ' 次修订' :
        action === 'approve' ? '已核准，关闭后更新本机版本列表。正式车型未变更。' : states[result.state]);
    } catch (err) {
      if (!controller.signal.aborted) {
        setNotice(err instanceof TypeError ? '连接中断，输入仍保留在当前页面。请恢复连接后重试。'
          : formatApiErrorZh(err, '保存失败，输入仍保留，请重试。').message);
        setFailed(true);
      }
    } finally {
      pending.current = null;
      if (!controller.signal.aborted) setBusy(false);
    }
  }
  useEffect(() => {
    if (!record || !editable || !dirty || busy || failed) return;
    const timer = window.setTimeout(() => { void act('save'); }, 1800);
    return () => clearTimeout(timer);
  }, [record, editable, dirty, busy, failed, form]);

  const action = (name: VersionAction, title: string, main = false) =>
    <button type="button" className={main ? primary : button} disabled={busy} onClick={() => void act(name)}>{title}</button>;
  return <dialog ref={dialog} aria-label="版本申请" onCancel={e => { e.preventDefault(); back(); }}
    className="m-auto h-dvh max-h-dvh w-full max-w-xl open:flex flex-col overflow-y-auto scroll-pt-16 scroll-pb-40 overscroll-contain bg-white text-sm tabular-nums text-[var(--text-primary)] backdrop:bg-black/40 sm:h-[90dvh] sm:rounded [overflow-wrap:anywhere]">
    <header className="sticky top-0 z-10 flex shrink-0 items-center justify-between border-b border-[var(--border-default)] bg-white pl-4">
      <h2 className="text-base font-bold">{carTitle(car)} · {record ? states[record.state] : '版本申请'}</h2>
      <button className={button + ' shrink-0'} disabled={busy} onClick={dismiss}>关闭</button>
    </header>
    <div ref={content} tabIndex={-1} aria-label={reading ? '申请预览' : '编辑版本'} role="region"
      className="grow shrink-0 space-y-4 p-4 outline-none">
      {reading ? <h3 className="text-base font-bold">{editable ? '预览修改' : '申请内容'}</h3>
        : <VersionGroups current={group} view={view} select={showGroup} />}
      <section className="space-y-2 rounded-[4px] border border-[var(--border-default)] border-t-[3px] border-t-[var(--accent)] bg-[var(--consensus-reliable-bg)] p-3">
        <p className="text-xs text-[var(--text-secondary)]">主站卡片预览　/　尚未发布</p>
        <h3 className="text-[17px] font-bold">{carTitle({ brand: car.brand, model: form.seriesName.trim() || '车系待填写' })}</h3>
        <VersionIdentity version={form} />
        <p className="text-xs leading-relaxed text-[var(--text-secondary)]">仅限国内版本。原车成绩、硬件和核验状态不沿用。</p>
      </section>
      {record?.reason && <p className="bg-[var(--bg-subtle)] p-2">审核意见 · {record.reason}</p>}
      {form.origin && <section className="space-y-2 bg-[var(--bg-subtle)] p-3">
        <h3 className="font-bold">跨基线复核 · 未沿用旧核验结果</h3>
        <p>{form.origin.changed ? '车型记录已有变化，请逐项核对来源及适用范围。' : '车型记录摘要相同，仍需人工核实来源。'}</p>
        <p>价格、关键词及其他旧资料均不会导入。文件摘要只用于检查完整性。</p>
        <a href={form.sourceUrl} target="_blank" rel="noreferrer" className={button + ' inline-flex items-center'}>核对原始来源</a>
        {admin && <details className="text-xs">
          <summary className="min-h-11 cursor-pointer py-3">技术详情</summary>
          <p className="font-mono-num">{form.origin.baseCommit.slice(0, 12)} → {catalog.baseCommit.slice(0, 12)}</p>
          <p>版本编号 {form.versionId} · 原映射修订 {form.origin.mappingRevision}</p>
        </details>}
      </section>}
      {first && <details>
        <summary className="min-h-11 cursor-pointer py-3 font-semibold">已登记版本（{mappings.length}）</summary>
        {mappings.map((v, i) => <div key={v.versionId} className="border-t border-[var(--border-default)] py-2">
          {versionLabel(catalog.versionsByCar[car.id][i])}
          <a className={button + ' inline-flex items-center'} href={v.sourceIds[0]} target="_blank" rel="noreferrer">查看依据</a>
          {catalog.versionsByCar[car.id][i].origin === 'correction' && <p className="text-[13px]">
            正式版本 · {versionLabel(catalog.publishedMappings[v.versionId])}
            <a className={button + ' inline-flex items-center'} href={catalog.publishedMappings[v.versionId].sourceIds[0]}
              target="_blank" rel="noreferrer">正式依据</a>
          </p>}
        {admin && catalog.versionsByCar[car.id][i].origin !== 'public' && <DownloadVersion catalog={catalog} csrf={csrf} scope={{ carId: car.id, baseCommit: catalog.baseCommit,
            mappingRevision: catalog.mappingRevisions[car.id], versionId: v.versionId, submissionId: null }} />}
        </div>)}
      </details>}
      {reading && <VersionPreview form={form} kind={labels[form.kind]} view={view} admin={admin}
        correction={original && versionLabel(original)}
        target={anchor ? carTitle(anchor) : undefined} edit={editable ? showGroup : undefined} />}
      {!reading && group === 'series' && <fieldset disabled={busy || !!form.origin} className="min-w-0 space-y-3 disabled:text-[var(--text-primary)]">
        <legend className={heading}>车系与申请类型</legend>
        <label className="block">申请类型<select className={control} value={form.kind}
          onChange={e => {
            const kind = e.target.value as Proposal['kind'];
            if ((kind === 'correction' || form.kind === 'correction') && !confirmReset()) return;
            edit({ kind, versionId: null, ...(kind === 'correction' || form.kind === 'correction'
              ? { generation: 'unknown', modelYear: 'unknown', power: 'unknown', trim: null, sourceUrl: '', note: '' } : {}) });
          }}>
          {Object.entries(labels).filter(([k]) => form.origin ? k === 'recheck' : k !== 'recheck' && (!editable || (first ? k !== 'initial' : k === 'initial')))
            .map(([k, v]) => <option value={k} key={k}>{v}</option>)}
        </select></label>
        <p className="text-[13px] leading-relaxed text-[var(--text-secondary)]">
          {form.origin ? '请核对原始来源，填写本次复核依据。' : form.kind === 'correction' ? '可单独更新来源，或补齐待核实项。已登记的信息有误请联系站长复核。'
            : '同一年款可登记多种动力或配置。请填写完整组合，不确定的项目留空。'}
        </p>
        {!first && !!anchors.length && <label className="block">车系归属<select className={control} value={form.seriesId}
          onChange={e => edit({ seriesId: e.target.value, seriesName: catalog.versionMappings[e.target.value]?.[0].seriesName ?? '' })}>
          <option value={car.id}>以当前车型建立车系</option>
          {anchors.map(c => <option value={c.id} key={c.id}>{carTitle(c)} · {catalog.versionMappings[c.id][0].seriesName}</option>)}
        </select></label>}
        <label className="block">车系名称<input className={control} maxLength={100} value={form.seriesName}
          placeholder="不含品牌、年款和配置" disabled={!!first || form.seriesId !== car.id}
          onChange={e => edit({ seriesName: e.target.value })} /></label>
        {form.kind === 'correction' && <label className="block">纠错对象<select value={form.versionId ?? ''} className={control}
          onChange={e => {
            if (!confirmReset()) return;
            const v = catalog.versionsByCar[car.id].find(entry => entry.versionId === e.target.value);
            edit({ versionId: v?.versionId ?? null, generation: v?.generation ?? 'unknown',
              modelYear: v?.modelYear ?? 'unknown', power: v?.power ?? 'unknown', trim: v?.trim ?? null,
              sourceUrl: mappings.find(m => m.versionId === v?.versionId)?.sourceIds[0] ?? '', note: '' });
          }}>
          <option value="">选择要修正的版本</option>
          {catalog.versionsByCar[car.id].map(v => <option key={v.versionId} value={v.versionId}>{versionLabel(v)}</option>)}
        </select></label>}
      </fieldset>}
      {!reading && group === 'identity' && <fieldset disabled={busy || !!form.origin} className="min-w-0 space-y-3">
        <legend className={heading}>年款与动力</legend>
        <p className="text-[13px] leading-relaxed text-[var(--text-secondary)]">年款、代际无依据请留空。测试年份不能当作年款。</p>
        {original && <p className="bg-[var(--bg-subtle)] p-2">原值 · {versionLabel(original)}。仅可补齐待核实项。</p>}
        <div>
          <div className="flex items-center justify-between">
            <span id="proposal-power" className="font-semibold">本次资料适用动力</span>{restore('power')}
          </div>
          <div role="group" aria-labelledby="proposal-power" className="mt-1 grid grid-cols-3 gap-1.5">
            {Object.entries(powerNames).map(([power, label]) => <button key={power} type="button"
              disabled={!!original && original.power !== 'unknown'}
              aria-pressed={form.power === power} onClick={() => { if (form.power !== power) edit({ power: power as Proposal['power'] }); }}
              className="min-h-11 cursor-pointer rounded-[2px] border border-[var(--border-default)] text-[13px] font-medium aria-pressed:border-[var(--accent)] aria-pressed:bg-[var(--accent)] aria-pressed:font-bold aria-pressed:text-white disabled:cursor-default">
              {label}
            </button>)}
          </div>
        </div>
        <div className="grid grid-cols-2 gap-3">
          {(['modelYear', 'generation'] as const).map(field => <div key={field}>
            <div className={'flex items-center justify-between ' + (original ? 'min-h-11' : '')}>
              <label htmlFor={'proposal-' + field}>{field === 'modelYear' ? '年款' : '第几代'}</label>{restore(field)}
            </div>
            <input disabled={!!original && original[field] !== 'unknown'} id={'proposal-' + field} type="number" inputMode="numeric" min={field === 'modelYear' ? 1000 : 1}
              className={control} placeholder="待核实" value={form[field] === 'unknown' ? '' : form[field]}
              onChange={e => edit({ [field]: e.target.value ? Number(e.target.value) : 'unknown' })} />
          </div>)}
        </div>
        <div>
          <div className="flex items-center justify-between"><label htmlFor="proposal-trim">配置名称</label>{restore('trim')}</div>
          <input disabled={original?.trim != null} id="proposal-trim" className={control} maxLength={120} value={form.trim ?? ''} placeholder="待核实"
            onChange={e => edit({ trim: e.target.value || null })} />
        </div>
      </fieldset>}
      {!reading && group === 'evidence' && <fieldset disabled={busy} className="min-w-0 space-y-3">
        <legend className={heading}>来源与依据</legend>
        {originalSource && <p className="text-[13px]">原来源 · <a href={originalSource} target="_blank" rel="noreferrer"
          className="text-[var(--accent)] underline">{originalSource}</a></p>}
        <label className="block">公开来源链接<input type="url" disabled={!!form.origin} className={control} placeholder="https://" value={form.sourceUrl}
          onChange={e => edit({ sourceUrl: e.target.value })} /></label>
        <p role="status" className="text-[13px] text-[var(--text-secondary)]">
          {view.sourceIssue || '请用公开详情页，不要填首页或包含问号、井号的链接。'}
        </p>
        <label className="block">依据说明<textarea rows={3} className={control + ' py-2'} maxLength={1000} value={form.note} placeholder="注明页码或对应段落"
          onChange={e => edit({ note: e.target.value })} /></label>
      </fieldset>}
      {review && record.reviewing && record.state === 'reviewing' && <label className="block">审核意见
        <input className={control} maxLength={500} disabled={busy} value={reason} onChange={e => setReason(e.target.value)} />
      </label>}
    </div>
    <footer className="shrink-0 space-y-1 [@media(min-height:600px)]:sticky bottom-0 border-t border-[var(--border-default)] bg-white px-4 py-2 empty:hidden">
      <p role="status" className="text-[13px] font-semibold empty:hidden">{busy ? '处理中…' : dirty && !failed ? '尚未保存' : notice}</p>
      {editable && <p className="text-xs text-[var(--text-secondary)]">
        {preview && !failed && view.issue || (record ? '停止输入后自动保存。送审前请核对版本及来源。' :
          preview ? '首次手动保存后开启自动保存。提交审核需另行确认。' : '预览后可手动保存草稿，预览不会提交审核。')}
      </p>}
      <div className="flex flex-wrap gap-1 empty:hidden">
        {!reading && <>
          <button type="button" className={button + ' rounded-sm bg-[var(--bg-subtle)]'}
            onClick={() => showGroup(group === 'series' ? 'identity' : group === 'identity' ? 'evidence' : 'series')}>
            {group === 'evidence' ? '回到首组' : '下一组'}
          </button>
          <button type="button" className={primary} onClick={() => setPreview(true)}>预览修改</button>
        </>}
        {reading && editable && <>
          <button type="button" className={button + ' rounded-sm bg-[var(--bg-subtle)]'} onClick={() => showGroup(group)}>返回修改</button>
          {!record ? action('create', '保存版本草稿', true) : <>
            {action('submit', '提交审核', true)}{action('save', '保存修改')}{action('cancel', '取消申请')}
          </>}
        </>}
        {record?.mine && record.state === 'submitted' && action('withdraw', '撤回修改', true)}
        {review && record.state === 'submitted' && action('start', '开始审核', true)}
        {review && record.reviewing && record.state === 'reviewing' && <>
          {action('approve', '核准本机映射', true)}{action('return', '退回修改')}{action('reject', '拒绝申请')}{action('release', '释放审核')}
        </>}
      </div>
    </footer>
  </dialog>;
}
