import { useLayoutEffect, useRef, useState, type MutableRefObject } from 'react';
import type { RequestTeam } from './teamSession';
import { releaseCar, releaseText } from './teamPublication';
import { SurveyViews } from './teamViewer';
import { labels, type Entry } from './teamContract';
import { formatBeijingTime, formatDiffValueZh, formatFieldPathZh } from './zhLabels';
import {
  checkBoard, comparePoints, creditedPoints, creditManifest, readable, relatedLabel, relationTo, stage,
  type Opinion, type Pick, type RelatedDraft, type SurveyAction, type SurveyBoard, type SurveyCase, type SurveyReceipt,
} from './teamSurvey';

const btn = 'min-h-11 rounded-sm border border-slate-300 bg-white px-3 py-2 font-semibold text-slate-800 hover:bg-slate-50 disabled:opacity-50';
const primary = 'min-h-11 rounded-sm bg-[var(--accent)] px-4 py-2 font-semibold text-white disabled:opacity-50';
const box = 'space-y-3 rounded-sm border border-slate-300 bg-white p-4';
const actionLabel = {
  suggest_yes: '建议通过', suggest_no: '建议拒绝', approve: '确认通过', reject: '拒绝整份', reopen: '退回初审',
};
const pickLabel = { use: '采纳', hold: '待补证', skip: '不采用' };
const scopeLabel = { limited: '限定范围', missing: '依据不足', reference: '仅供参考', comparable: '同口径比对' };
const caption = { different: '同项数值不同', matches: '同项数值相同', limited: '不能据此确认', check: '需核对口径' };
const date = (seconds: number) => formatBeijingTime(new Date(seconds*1000).toISOString(), { includeLabel: false });
const reportLabels: Record<string, string> = {
  agency: '测评机构', 'fix.testYear': '建议发布年份', 'fix.iihsSummary.smallOverlapFront': '小重叠正碰',
  'fix.iihsSummary.moderateOverlapFront': '中等重叠正碰', 'fix.iihsSummary.sideImpact': '侧面碰撞',
  'fix.iihsSummary.crashPrevention': '前碰撞预防', 'fix.iihsSummary.headlights': '前照灯',
};

function Comparison({ row, only }: { row: RelatedDraft; only?: number }) {
  return <div className="space-y-1">
    {row.fields.filter(f => only === undefined || only === f.point).map(f =>
      <p key={f.point + f.path} className={f.result === 'different' ? 'font-bold text-red-800' : 'text-amber-950'}>
        {only !== undefined && <span>{row.car} · </span>}
        {reportLabels[f.path] ?? formatFieldPathZh(f.path)}　{f.value === null ? '未核实' : formatDiffValueZh(f.value, f.path)}
        <strong> · {caption[f.result]}</strong>
      </p>)}
  </div>;
}

type Nav = { board: SurveyBoard; busy: boolean; select: (number: number) => void };
export function SurveyLinks({ board, busy, select, item, fields, editing }: Nav & {
  item: Entry; fields: Entry['payload']['fields']; editing: boolean;
}) {
  const cards = board.cases.map(c => {
    const relation = relationTo(c.brief, item.target, fields);
    if (!relation) return null;
    const saved = c.related.find(r => r.id === item.id);
    const row: RelatedDraft = { ...item, car: c.brief.car, relation, fields: comparePoints(c.brief, relation, fields) };
    return <div key={c.number} className="border-t border-amber-200 pt-2">
      <button className="min-h-11 text-left font-bold text-blue-800 underline" type="button" disabled={busy}
        onClick={() => select(c.number)}>问卷 {c.number} · {c.brief.topic} ›</button>
      <p>{relatedLabel(row)} · {item.rev > 0 && saved?.rev !== item.rev
        ? '申请有变化，请刷新进度后核对' : stage(c)}{saved?.sameSource && ' · 投稿与申请同源'}</p>
      {relation !== 'separate' && <Comparison row={row} />}
    </div>;
  });
  if (!cards.some(Boolean)) return null;
  return <aside className="space-y-2 border-l-4 border-amber-500 bg-amber-50 p-3 text-sm">
    <strong>有相关问卷，请比对版本和证据</strong>
    {cards}
    {editing && <p>按当前填写项比对。打开问卷前请先保存，未保存的修改不会带过去。</p>}
  </aside>;
}

export function SurveyBadges({ board, id }: { board: SurveyBoard; id: string }) {
  return <>{board.cases.map(c => {
    const row = c.related.find(r => r.id === id);
    return row && <span key={c.number} className="mt-1 mr-1 inline-block rounded-sm bg-amber-50 px-2 py-1 text-xs font-semibold text-amber-950">
      问卷 {c.number} · {relatedLabel(row)}
    </span>;
  })}</>;
}

export function SurveySummary({ board, busy, select, admin }: Nav & { admin: boolean }) {
  if (!board.cases.length) return null;
  const open = board.cases.filter(c => !c.frozen && (!c.final || c.final.stale));
  const pending = open.filter(c => c.suggestions.some(s => !s.stale));
  const historical = board.cases.filter(c=>c.frozen).length;
  const next = (admin ? pending[0] : open.find(c => !pending.includes(c))) ?? open[0] ?? board.cases[0];
  return <section className={box + ' flex flex-wrap items-center justify-between gap-3 space-y-0 text-sm'}>
    <div className="min-w-0 space-y-1">
      <h2 className="text-lg font-bold">{admin ? '问卷审核' : '问卷初审'}</h2>
      <p>共 {board.cases.length} 份 · {admin ? '已有建议' : '我已建议'} {pending.length} 份 · 待处理 {open.length - pending.length} 份</p>
      <p className="text-slate-600">{historical===board.cases.length ? '历史问卷只读，可查看图片、审核记录与收录情况。' :
        admin ? '核对同车申请，决定采纳项并登记投稿贡献。' : '逐项核对公开依据，给出通过或拒绝建议。'}</p>
    </div>
    <button className={primary} disabled={busy} onClick={() => select(next.number)}>
      {admin ? '进入问卷审核' : '进入问卷初审'} ›
    </button>
  </section>;
}

function Review({ opinion, item, adopt }: {
  opinion: Opinion; item: SurveyCase; adopt?: () => void;
}) {
  return <div className="space-y-2 border-l-2 border-slate-300 pl-3">
    <p><strong>{opinion.name} · {actionLabel[opinion.action]}</strong>　#{opinion.rev} · {date(opinion.updated)}</p>
    {opinion.sameSource && <p className="font-semibold text-amber-900">与投稿同源 · 只作补充说明，仍需独立核对</p>}
    {opinion.stale && !item.frozen && <p className="font-semibold text-red-800">关联资料或审核资格有变化，需重核</p>}
    {opinion.basedOn > 0 && <p>采用第 {opinion.basedOn} 次建议</p>}
    {opinion.picks.map((v, i) => <p key={i}>{pickLabel[v]} · {item.brief.points[i].label}</p>)}
    {opinion.note && <p className="whitespace-pre-wrap text-slate-700">{opinion.note}</p>}
    {adopt && <button className={btn} onClick={adopt}>按这份建议选择</button>}
  </div>;
}

function approvedFile(board: SurveyBoard) {
  const data = creditManifest(board);
  if (!data.approved.length) return false;
  const url = URL.createObjectURL(new Blob([JSON.stringify(data)], { type: 'application/json' }));
  const link = document.createElement('a');
  link.href = url;
  link.download = 'survey-credits-' + data.asOf.slice(0,10) + '.json';
  link.click();
  window.setTimeout(() => URL.revokeObjectURL(url), 30000);
  return true;
}
type DeskProps = Nav & {
  item: SurveyCase; admin: boolean; api: RequestTeam; dirty: MutableRefObject<boolean>;
  back: () => void; open: (id: string) => void; apply: (value: SurveyBoard, message: string) => void;
};
export function SurveyDesk({ board, busy, select, item, admin, api, dirty, back, open, apply }: DeskProps) {
  const { brief, number, rev, context } = item;
  const [picks, setPicks] = useState<Array<Pick | ''>>(() => brief.points.map(() => ''));
  const [basedOn, setBasedOn] = useState(0);
  const [note, setNote] = useState('');
  const [checked, setChecked] = useState(false);
  const [reading, setReading] = useState(false);
  const [message, setMessage] = useState('');
  const pending = useRef({ key: '', operation: '' });
  const running = useRef(false);
  const mounted = useRef(false);
  const issue = useRef<HTMLParagraphElement>(null);
  const changed = picks.some(Boolean) || !!note || checked;
  const credit = creditedPoints(item);
  const archived = board.cases.filter(c=>c.frozen && c.final?.action==='approve' && c.release);
  const activeCredits = board.cases.filter(c=>creditedPoints(c).length);
  const canChoose = !item.frozen && !item.final;
  const locked = busy || reading;
  useLayoutEffect(() => {
    mounted.current = true;
    return () => { mounted.current = false; };
  }, []);
  useLayoutEffect(() => { dirty.current = changed; }, [changed, dirty]);
  useLayoutEffect(() => { if (message) issue.current?.focus(); }, [message]);
  function choose(index: number, value: Pick) {
    setPicks(previous => previous.map((x,i) => i === index ? value : x));
    setBasedOn(0);
    setChecked(false);
    setMessage('');
  }
  async function request(action: SurveyAction | 'credits') {
    if (running.current || locked) return;
    const write = action !== 'credits';
    const choosing = action === 'suggest_yes' || action === 'suggest_no' || action === 'approve';
    if (choosing) {
      const missing = picks.indexOf('');
      if (missing >= 0) return setMessage('请先选择「' + brief.points[missing].label + '」的处理方式。');
      if ((action === 'suggest_no') === picks.includes('use'))
        return setMessage(action === 'suggest_no' ? '建议拒绝时请逐项改为待补证或不采用。' : '通过前请至少选一项有依据的内容。');
    }
    if (write) {
      if (!readable(note, 360)) return setMessage('请填写核对理由，勿填写个人信息、网址或路径。');
      if (!checked) return setMessage('请先勾选已核对资料及适用范围。');
      const used = brief.points.filter((_,i) => picks[i] === 'use').map(p => p.label);
      const detail = choosing && used.length ? '拟采纳「' + used.join('、') + '」' :
        action === 'reopen' ? '将撤销本次结论和待署名记录，历史仍保留' : '整份不采纳';
      if (!confirm('问卷 ' + number + ' · ' + actionLabel[action] + '？\n' + detail + '。本操作不会发布到官网。')) return;
    }
    running.current = true;
    setReading(true);
    setMessage('');
    try {
      if (!write) {
        const value = await api<SurveyBoard>('drafts?survey=board');
        checkBoard(value);
        if (!mounted.current) return;
        setMessage(approvedFile(value)
          ? '已按服务器最新有效结论生成清单。请在本机问卷原件页核对署名，发布前请重新下载。'
          : '目前没有可署名的有效通过项，请刷新后核对。');
        return;
      }
      const data = { number, rev, context, action, picks: choosing ? picks : [], note: note.trim(),
        basedOn: action === 'approve' ? basedOn : 0, checked };
      const key = JSON.stringify(data);
      if (pending.current.key !== key) pending.current = { key, operation: crypto.randomUUID() };
      const operation = pending.current.operation;
      const value = await api<SurveyBoard & { receipt: SurveyReceipt }>(
        'drafts', { survey: { ...data, operation } });
      checkBoard(value);
      const current = value.cases.find(c => c.number === number);
      const receipt = value.receipt;
      if (!current || current.rev <= rev || receipt?.number !== number || receipt.rev !== rev+1 ||
        receipt.operation !== operation || receipt.action !== action) throw new Error('没有收到完整的审核结果，请刷新核对。');
      if (!mounted.current) return;
      dirty.current = false;
      apply(value, '已记录「' + actionLabel[action] + '」。' + (current.rev > rev+1 ? '随后还有更新。' : '') +
        '当前状态为「' + stage(current) + '」。');
    } catch (error) {
      setMessage((error as Error).message + (write ? ' 输入已保留。连接中断时可原样重试，或刷新查看最新记录。' : ''));
    } finally {
      running.current = false;
      setReading(false);
    }
  }

  return <div className="space-y-3 break-words text-sm">
    <div className="flex flex-wrap justify-between gap-2">
      <button className={btn} disabled={locked} onClick={back}>← 协作列表</button>
      <button className={btn} disabled={locked} onClick={() => select(number)}>刷新问卷</button>
    </div>
    <section className={box}>
      <h2 className="text-xl font-bold">{admin ? '问卷审核' : '问卷初审'}</h2>
      <label className="block sm:hidden">切换问卷 · 共 {board.cases.length} 份
        <select disabled={locked} value={number} onChange={e => select(Number(e.target.value))}
          className="mt-1 min-h-11 w-full min-w-0 rounded-sm border border-slate-400 bg-white px-2 text-base">
          {board.cases.map(c => <option value={c.number} key={c.number}>
            {c.number} · {c.brief.car} · {c.brief.topic} · {stage(c)}
          </option>)}
        </select>
      </label>
      <nav className="hidden min-w-0 gap-2 sm:grid sm:grid-cols-2 lg:grid-cols-3" aria-label="选择问卷">
        {board.cases.map(c => <button key={c.number} disabled={locked} aria-pressed={c.number === number}
          onClick={() => { if (c.number !== number) select(c.number); }}
          className={btn + ' min-w-0 text-left aria-pressed:border-blue-700 aria-pressed:bg-blue-50'}>
          <span className="block">{c.number} · {c.brief.car}</span>
          <span className="block text-xs font-normal">{c.brief.topic} · {stage(c)}</span>
        </button>)}
      </nav>
      {admin && <details>
        <summary className="min-h-11 cursor-pointer py-3 font-semibold">贡献署名 · {archived.length>0 && <>历史已通过 {archived.length} 份</>}
          {(!archived.length || activeCredits.length>0) && <> {archived.length>0?'· 本期':''}已通过 {activeCredits.length} 份</>}</summary>
        <p>只登记有效通过项的投稿贡献。初审单独留痕。同一人对同一项既投稿又编辑，公开时只署一次名。</p>
        {!!archived.length && <p className="my-2">历史问卷中 {archived.filter(c=>c.release?.outcome==='listed').length} 份已用于建档。逐份查看站长结论和公开版本，历史记录不会重复进入新清单。</p>}
        {(!archived.length || activeCredits.length>0) && <>
          <p className="my-2">清单只含编号、修订号、采纳项名称和生成时间。用本机问卷原件页核对署名意愿，公开署名另行审查。</p>
          <button className={btn} disabled={locked} onClick={() => request('credits')}>下载贡献核对清单</button>
        </>}
      </details>}
    </section>
    <section className={box}>
      <div className="flex flex-wrap items-center justify-between gap-2">
        <h3 className="text-lg font-bold">问卷 {number} · {brief.car} · {brief.topic}</h3>
        <strong className="text-blue-800">{stage(item)}</strong>
      </div>
      {brief.legacy && <p className="text-slate-600">重构前投稿 · 核对原年款，现行网页可能已更新。</p>}
      <p>{brief.scope}</p>
      {brief.overseas && <p className="font-semibold text-amber-900">采纳也仅限海外资料，不能据此修改国内车型结论。</p>}
      <div className="flex flex-wrap gap-2">
        {brief.links.map(link => <a className={btn + ' inline-flex items-center text-blue-800 underline'}
          key={link.url} href={link.url} rel="noopener noreferrer" referrerPolicy="no-referrer" target="_blank">
          {link.label} ↗</a>)}
      </div>
      <p className="text-xs text-slate-600">遇到版本不符或无法核实的内容，请标为待补证。</p>
      <SurveyViews key={number} number={number} api={api} />
    </section>
    <section className={box}>
      <h3 className="font-bold">相关申请 · {item.related.length}</h3>
      {item.related.length === 0 && <p>当前未匹配到在办或已采纳的申请。仍需核对别名、年款和配置。</p>}
      {item.related.map(row => <div key={row.id} className="border-l-4 border-amber-500 bg-amber-50 p-3">
        <strong>{row.car} · {relatedLabel(row)}</strong>
        <p>{row.archived ? '历史申请 · 只读' : labels[row.status]} · 第 {row.rev} 次修订</p>
        {row.yearWarning && <p className="font-semibold text-red-900">{row.yearWarning}</p>}
        {row.sameSource && <p>与投稿同源，勿重复计证或署名。</p>}
        {row.relation === 'separate' && <p>另一个版本，不能相互覆盖。</p>}
        <button className="min-h-11 font-semibold text-blue-800 underline" disabled={locked}
          onClick={() => open(row.id)}>查看申请详情 ›</button>
      </div>)}
      {item.related.length > 0 && <p>下方只并列可比对的结构化字段。没有标记的文字、报告和配置仍需人工检查。</p>}
    </section>
    {item.suggestions.length > 0 && <section className={box}>
      <h3 className="font-bold">{admin ? '编辑建议' : '我的建议'}</h3>
      {item.suggestions.map(s => <Review key={s.rev} opinion={s} item={item}
        adopt={admin && !locked && canChoose && !s.stale && s.action === 'suggest_yes' ? () => {
          if (picks.some(Boolean) && !confirm('用这份建议替换当前选项？')) return;
          setPicks([...s.picks]); setBasedOn(s.rev); setChecked(false); setMessage('');
        } : undefined} />)}
    </section>}
    {item.final && <section className={box}>
      <h3 className="font-bold">站长结论</h3>
      <Review opinion={item.final} item={item} />
      {credit.length > 0 && <p className="bg-green-50 p-3 text-green-900">
        已记投稿贡献 · {credit.join('、')}。仅限上述范围。官网收录情况另行核对，署名以原问卷意愿为准。
      </p>}
      {item.final.stale && !item.frozen && <p>旧结论暂停用于发布和署名，请站长退回重核。</p>}
    </section>}
    {item.frozen && (item.release && item.final?.action==='approve' && releaseCar(item.release) ?
      <section className={box}>
        <h3 className="font-bold">{releaseText(item.release)}</h3>
        <p>{item.release.outcome==='listed'?'本次建档已登记贡献。':'贡献记录已保留，登记时未更改官网原档。'}原审核记录只读。未采纳项不列入贡献。</p>
        <a className="inline-flex min-h-11 items-center font-semibold text-blue-800 underline" target="_blank"
          rel="noopener noreferrer" href={'https://www.safecar.dpdns.org/?car='+encodeURIComponent(item.release.carId)}>查看官网车型 ↗</a>
      </section> :
      <p role="alert" className="bg-amber-50 p-3">车辆目录已更新，本份问卷只读，须先核对新版目录。</p>)}
    <fieldset className={box + ' min-w-0'} disabled={locked}>
      <h3 className="font-bold">逐项核对 · {canChoose ? picks.filter(Boolean).length + ' / ' : ''}{brief.points.length}</h3>
      {brief.points.map((point,i) => <div className="space-y-2 border-t border-slate-200 pt-3" key={i}>
        <p><strong>{i+1}. {point.label}</strong>　<span className="text-slate-600">{scopeLabel[point.scope]}</span></p>
        <p className="leading-6">{point.summary}</p>
        {item.related.map(row => <Comparison row={row} key={row.id} only={i} />)}
        {canChoose && <div role="group" aria-label={point.label} className="flex flex-wrap gap-2">
          {(['use', 'hold', 'skip'] as const).map(v => <button key={v} aria-pressed={picks[i] === v}
            className={btn + ' grow aria-pressed:border-blue-700 aria-pressed:bg-blue-50 aria-pressed:text-blue-900'}
            disabled={v === 'use' && point.scope === 'missing'}
            onClick={() => choose(i, v)}>{picks[i] === v && '✓ '}{pickLabel[v]}</button>)}
        </div>}
      </div>)}
    </fieldset>
    {!item.frozen && (admin || !item.final) && <fieldset className={box + ' min-w-0'} disabled={locked}>
      <h3 className="font-bold">{admin ? '站长决定' : '提交初审建议'}</h3>
      {canChoose && <p>只采纳证据能支持的部分。待补证和不采用的项目不会记为通过。</p>}
      {basedOn > 0 && <p>已按第 {basedOn} 次建议选择，请独立核对后确认。</p>}
      {admin && <p>通过时按采纳项登记问卷提交者的贡献。退回初审会撤销当前结论并保留历史。</p>}
      <label className="block font-semibold">核对理由
        <textarea className="mt-1 w-full rounded-sm border border-slate-400 p-2 text-base font-normal" rows={3}
          value={note} maxLength={360} placeholder="写明核对范围、依据或缺口，勿粘贴原文或个人信息"
          onChange={e => { setNote(e.target.value); setMessage(''); }} />
      </label>
      <label className="flex min-h-11 items-center gap-2">
        <input className="size-5 shrink-0" type="checkbox" checked={checked}
          onChange={e => { setChecked(e.target.checked); setMessage(''); }} />
        已核对资料及适用范围，确认本次操作不会发布到官网
      </label>
      <div className="flex flex-wrap gap-2">
        {canChoose && <button className={primary} onClick={() => request(admin ? 'approve' : 'suggest_yes')}>
          {admin ? '确认通过所选项' : '建议通过'}</button>}
        {canChoose && <button className={btn} onClick={() => request(admin ? 'reject' : 'suggest_no')}>
          {admin ? '拒绝整份' : '建议拒绝'}</button>}
        {admin && (item.final || item.suggestions.length > 0) &&
          <button className={btn} onClick={() => request('reopen')}>退回初审</button>}
      </div>
    </fieldset>}
    {message && <p className="border-l-4 border-amber-500 bg-amber-50 p-3" role="status" ref={issue} tabIndex={-1}>{message}</p>}
    {admin && !!item.history?.length && <details className={box}>
      <summary className="min-h-11 cursor-pointer py-3 font-semibold">历次处理 · {item.history.length} 条</summary>
      {[...item.history].reverse().map(s => <Review opinion={s} item={item} key={s.rev} />)}
    </details>}
  </div>;
}
