import { useEffect, useLayoutEffect, useRef, useState } from 'react';
import { OverseasNotice } from '../../components/OverseasNotice';
import { isOverseasAgency } from '../../utils/carFilters';
import { renderActiveTestOverview } from '../../components/CarDetailDrawer';
import type { CarModel, TestAgency } from '../../types/car';
import { officialReport } from '../../utils/fieldEvidence';
import {
  type fetchBaseCatalog, type LeadReceipt, type PendingCount, type ReportLead, type ReportTarget,
  listReportLeads, makeIdempotencyKey, pendingReports, receiveReportLead, sendReportLead,
} from '../api';
import { carTitle } from '../carDirectory';
import { readReportLead, type Lead } from '../versionContract';
import { formatApiErrorZh, formatBeijingTime } from '../zhLabels';
import { CarPicker } from './CarPicker';

const agencies: Record<TestAgency, string> = {
  'C-IASI': '中保研 C-IASI', 'C-NCAP': 'C-NCAP', IIHS: 'IIHS', 'Euro-NCAP': 'Euro NCAP',
};
const kinds = { new: '新增报告', correction: '纠错', historical: '历史补录' };
const powers = { ICE: '燃油', HEV: '油混', PHEV: '插混', REEV: '增程', BEV: '纯电', unknown: '动力待核实' };
const control = 'mt-1 block w-full min-w-0 min-h-11 rounded-sm border border-[var(--border-strong)] px-2 text-base bg-white';
const action = 'min-h-11 cursor-pointer px-3 text-sm font-semibold text-[var(--accent)] disabled:opacity-50';
type Props = { catalog: Awaited<ReturnType<typeof fetchBaseCatalog>>; csrf: string; admin: boolean };

// Returning from /workbench to the catalog is same-document navigation.
// Guard browser Back as well as reload without copying any input into history.
export function useDialogNavigation(back: () => boolean, unsaved: boolean) {
  const onBack = useRef(back);
  useLayoutEffect(() => { onBack.current = back; });
  useEffect(() => {
    if (!unsaved) return;
    const guard = (e: BeforeUnloadEvent) => { e.preventDefault(); e.returnValue = true; };
    window.addEventListener('beforeunload', guard);
    return () => window.removeEventListener('beforeunload', guard);
  }, [unsaved]);
  useEffect(() => {
    const { history, location } = window;
    const url = location.href;
    let active = true;
    function mark() { history.pushState({ workbenchDialog: true }, '', url); }
    // Let StrictMode finish its setup/cleanup probe before adding the entry.
    queueMicrotask(() => { if (active && !history.state?.workbenchDialog) mark(); });
    function pop() {
      if (location.href === url && !history.state?.workbenchDialog && !onBack.current()) mark();
    }
    window.addEventListener('popstate', pop);
    return () => {
      active = false;
      window.removeEventListener('popstate', pop);
      if (location.href === url && history.state?.workbenchDialog) history.back();
    };
  }, []);
}

export function versionLabel(v: ReportTarget) {
  const origin = v.origin === 'public' ? '正式版本' : v.origin === 'correction' ? '本机纠错 · 未发布'
    : v.origin === 'local' ? '本机新增 · 未发布' : '';
  return [origin, v.market === 'CN' ? '国内' : '原车型记录', v.modelYear === 'unknown' ? '年款待核实' : v.modelYear + '款',
    v.generation === 'unknown' ? '代际待核实' : '第' + v.generation + '代', powers[v.power], v.trim].filter(Boolean).join(' · ');
}

export function ReportPanel(props: Props) {
  const { catalog, admin } = props;
  const [car, select] = useState<CarModel>();
  const [pending, setPending] = useState<PendingCount[]>();
  const [error, setError] = useState('');
  const [reload, refresh] = useState(0);
  useEffect(() => {
    if (!admin || car) return;
    const controller = new AbortController();
    setPending(undefined);
    setError('');
    pendingReports(controller.signal).then(result => {
      if (!controller.signal.aborted) { setPending(result.pending); setError(''); }
    }).catch(() => { if (!controller.signal.aborted) setError('待接收线索加载失败'); });
    return () => controller.abort();
  }, [admin, car, reload]);
  const pick = (id: string) => select(catalog.cars.find(c => c.id === id));
  return <>
    <CarPicker label="查看碰撞报告或提交线索" cars={catalog.cars} onPick={pick} />
    {admin && <details className="min-w-0 max-w-full text-sm">
      <summary className={action + ' leading-[44px]'}>{error || (pending ?
        '待接收线索（' + pending.reduce((n, p) => n + p.count, 0) + '）' : '正在读取待接收线索…')}</summary>
      <button type="button" className={action} onClick={() => refresh(n => n + 1)}>刷新列表</button>
      {pending?.map(row => {
        const target = catalog.cars.find(c => c.id === row.carId);
        return <button type="button" className={action + ' block break-all'} key={row.carId}
          disabled={!target} onClick={() => pick(row.carId)}>{target ? carTitle(target) : '车型待核对'} · {row.count} 条</button>;
      })}
    </details>}
    {car && <ReportDialog {...props} car={car} close={() => select(undefined)} />}
  </>;
}

function ReportDialog({ catalog, admin, csrf, car, close }: Props & { car: CarModel; close: () => void }) {
  const dialog = useRef<HTMLDialogElement>(null);
  const versions = catalog.versionsByCar[car.id];
  const [versionId, setVersion] = useState(versions.length === 1 ? versions[0].versionId : '');
  const [agency, setAgency] = useState<TestAgency>('C-IASI');
  const [kind, setKind] = useState<Lead['kind']>('new');
  const [url, setUrl] = useState('');
  const [note, setNote] = useState('');
  const [items, setItems] = useState<ReportLead[]>();
  const [reload, refresh] = useState(0);
  const [loadingError, setLoadingError] = useState(false);
  const [message, setMessage] = useState('');
  const [busy, setBusy] = useState(false);
  const pending = useRef<AbortController | null>(null);
  const confirmed = useRef<LeadReceipt | undefined>(undefined);

  useEffect(() => {
    const node = dialog.current!;
    node.showModal();
    return () => { pending.current?.abort(); node.close(); };
  }, []);
  useEffect(() => {
    const controller = new AbortController();
    setItems(undefined);
    setLoadingError(false);
    listReportLeads(car.id, controller.signal, confirmed.current).then(result => {
      if (!controller.signal.aborted) { setItems(result.items); setLoadingError(false); }
    }).catch(() => { if (!controller.signal.aborted) setLoadingError(true); });
    return () => controller.abort();
  }, [car.id, reload]);

  async function save(receiveId?: string) {
    if (pending.current) return;
    const controller = new AbortController();
    pending.current = controller;
    setBusy(true);
    setMessage('');
    try {
      if (receiveId) {
        confirmed.current = await receiveReportLead(csrf, receiveId, controller.signal);
      } else {
        const lead = readReportLead({ versions: versions.map(v => ({ ...v, carId: car.id })) },
          { carId: car.id, versionId, agency, kind, reportUrl: url.trim(), note: note.trim() });
        if (!lead) {
          setMessage('请确认适用版本、说明和对应机构的官方报告详情页链接。');
          return;
        }
        const body = { ...lead, baseCommit: catalog.baseCommit, mappingRevision: catalog.mappingRevisions?.[car.id] ?? 0 };
        confirmed.current = await sendReportLead(csrf, body, makeIdempotencyKey('lead'), controller.signal);
      }
      if (controller.signal.aborted) return;
      if (!receiveId) { setUrl(''); setNote(''); }
      setItems(undefined);
      setMessage(receiveId ? '已接收，仍需专项核实。' : '线索已提交，等待站长接收。');
      refresh(n => n + 1);
    } catch (error) {
      if (!controller.signal.aborted) setMessage(formatApiErrorZh(error).message);
    } finally {
      pending.current = null;
      if (!controller.signal.aborted) setBusy(false);
    }
  }

  function dismiss() {
    if (busy || ((url || note) && !window.confirm('关闭会丢弃未提交的线索，确定关闭？'))) return false;
    close();
    return true;
  }
  useDialogNavigation(dismiss, busy || !!(url || note));
  return <dialog ref={dialog} aria-label="碰撞报告与线索" onCancel={e => { e.preventDefault(); dismiss(); }}
    className="m-auto h-dvh max-h-dvh w-full max-w-xl overflow-y-auto bg-white text-sm text-[var(--text-primary)] backdrop:bg-black/40 sm:h-[86dvh] sm:rounded [overflow-wrap:anywhere]">
    <header className="sticky top-0 z-10 flex items-center justify-between border-b border-[var(--border-default)] bg-white pl-4">
      <h2 className="font-bold text-base">{carTitle(car)}</h2>
      <button type="button" disabled={busy} className={action + ' shrink-0'} onClick={dismiss}>关闭</button>
    </header>
    <div className="space-y-4 p-4">
      <section>
        <h3 className="border-l-[3px] border-[var(--accent)] pl-2 text-base font-bold">历史碰撞报告 · 只读（{car.crashTests.length}）</h3>
        <p className="mt-1 text-xs text-[var(--text-secondary)]">成绩仅对应送测配置，不代表其他年款或国内全系。</p>
        {car.crashTests.map((test, index) => <details key={index} className="border-b border-[var(--border-subtle)]">
          <summary className="min-h-11 cursor-pointer py-3 font-semibold tabular-nums">
            {agencies[test.agency]} · {test.testYear} 发布 · {test.testedTrim}
          </summary>
          <div className="space-y-2 pb-2">
            <p>{test.protocolVersion}</p>
            {test.trimWarning && <p>{test.trimWarning}</p>}
            {isOverseasAgency(test.agency) ? <OverseasNotice test={test} car={car} /> :
              test.domesticDiffNote && <p>{test.domesticDiffNote}</p>}
            {renderActiveTestOverview(test)}
            {officialReport(test) && <a className="inline-flex min-h-11 items-center text-[var(--accent)] underline"
              href={test.reportUrl!} target="_blank" rel="noreferrer">查看官方报告</a>}
          </div>
        </details>)}
      </section>
      <form onSubmit={e => { e.preventDefault(); void save(); }}>
        <fieldset disabled={busy} className="min-w-0 space-y-3">
          <legend className="border-l-[3px] border-[var(--accent)] pl-2 text-base font-bold">提交报告线索</legend>
          <p className="text-xs text-[var(--text-secondary)]">单独送交站长核实，不修改车型草稿或成绩。请勿填写个人信息。</p>
          <label className="block">适用版本
            {versions.length === 1 ? <span className="mt-1 block bg-[var(--bg-subtle)] p-3 text-[13px] font-semibold tabular-nums">{versionLabel(versions[0])}</span> :
              <select className={control} required value={versionId} onChange={e => setVersion(e.target.value)}>
                <option value="">请选择一个版本</option>
                {versions.map(v => <option value={v.versionId} key={v.versionId}>{versionLabel(v)}</option>)}
              </select>}
          </label>
          <label className="block">测评机构<select className={control} value={agency} onChange={e => setAgency(e.target.value as TestAgency)}>
            {Object.entries(agencies).map(([id, name]) => <option value={id} key={id}>{name}</option>)}
          </select></label>
          <label className="block">线索类型<select className={control} value={kind} onChange={e => setKind(e.target.value as Lead['kind'])}>
            {Object.entries(kinds).map(([id, name]) => <option value={id} key={id}>{name}</option>)}
          </select></label>
          <label className="block">官方报告链接<input type="url" required maxLength={1024} value={url} placeholder="https://"
            className={control} onChange={e => setUrl(e.target.value)} /></label>
          <label className="block">线索说明<textarea required maxLength={1000} rows={3} value={note}
            placeholder="请注明年款、送测配置或需纠正的内容" className={control + ' py-2'} onChange={e => setNote(e.target.value)} /></label>
          <button type="submit" className="min-h-11 w-full rounded-sm bg-[var(--accent)] font-bold text-white">提交线索</button>
        </fieldset>
      </form>
      <p role="status" className="font-semibold">{message}</p>
      <h3 className="font-bold">{admin ? '本车线索' : '我提交的线索'}{items && '（' + items.length + '）'}</h3>
      {!items && !loadingError && <p role="status">正在读取线索…</p>}
      {loadingError && <button className={action} onClick={() => refresh(n => n + 1)}>线索加载失败，点击重试</button>}
      {items?.map(item => <article key={item.id} className="border-t border-[var(--border-default)] py-2">
        <p className="font-semibold">{agencies[item.agency]} · {kinds[item.kind]} · {item.receivedAt ? '已接收，待核实' : '待接收'}</p>
        <p className="mt-1 text-xs tabular-nums">{formatBeijingTime(item.createdAt)}</p>
        <p className="mt-1 text-xs">{item.mappingRevision === (catalog.mappingRevisions[car.id] ?? 0) &&
          versions.some(v => v.versionId === item.versionId)
          ? versions.filter(v => v.versionId === item.versionId).map(versionLabel)
          : '原版本已变化，请核对提交时的资料'}</p>
        {admin && <details className="text-xs text-[var(--text-secondary)]">
          <summary className="min-h-11 cursor-pointer py-3">技术详情</summary>
          版本编号 {item.versionId} · 映射修订 {item.mappingRevision ?? 0}
        </details>}
        <p className="mt-2 whitespace-pre-wrap">{item.note}</p>
        <a className="inline-flex min-h-11 items-center underline text-[var(--accent)]" href={item.reportUrl} target="_blank" rel="noreferrer">打开线索链接</a>
        {admin && !item.mine && !item.receivedAt && <button type="button" disabled={busy}
          className={action} onClick={() => void save(item.id)}>确认接收</button>}
      </article>)}
    </div>
  </dialog>;
}
