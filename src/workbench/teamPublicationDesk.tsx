import { useLayoutEffect, useRef, useState, type MutableRefObject } from 'react';
import { type Card, type Entry, teamBase, valueAt, type Revision } from './teamContract';
import type { RequestTeam } from './teamSession';
import { galleryTitle, publicImages } from './teamGallery';
import { matchesRelease, releaseText } from './teamPublication';
import { formatBeijingTime, formatDiffValueZh, formatFieldPathZh } from './zhLabels';
import { publicationGuide } from './teamTransfer';
import { publishIssue, requiresSpecialReview } from './teamPublishCandidate';
import type { Roundup } from './teamRoundup';
import {
  comparisonRows, decisionText, targetCar, validMarks, type Decision, type ReceiptMark,
} from './teamReleaseCheck';

const btn = 'min-h-11 rounded-sm border border-slate-300 bg-white px-3 text-sm font-semibold hover:bg-slate-50 disabled:opacity-60';
const control = 'mt-1 w-full min-w-0 rounded-sm border border-slate-400 bg-white px-2 text-base min-h-11';
const href = (id: string) => 'https://www.safecar.dpdns.org/?car=' + encodeURIComponent(id);

export function Counts({ data, busy, filter, select }: {
  data: Roundup | null; busy: boolean; filter: string; select: (key: string) => void;
}) {
  if (!data) return <p role="alert" className="mt-2 text-sm text-amber-900">
    暂时无法清点稿件。请刷新后核对，切换目录前先保留原稿。
  </p>;
  const options = [
    ['review', '待审核', data.submitted + data.reviewing],
    ['writing', '在编与退回', data.drafts + data.returned],
    ['accepted', '已采纳', data.accepted + data.historicalAccepted],
  ] as const;
  const risk = data.drafts + data.returned + data.submitted + data.reviewing;
  return <>
    <div className="grid grid-cols-3 divide-x divide-slate-200 border-y border-slate-200">
      {options.map(([id, title, count]) => <button key={id} disabled={busy} onClick={() => select(id)}
        aria-pressed={filter === id} aria-label={title + ' ' + count + ' 份'}
        className="min-h-16 px-1 py-2 text-center text-sm hover:bg-slate-50 aria-pressed:bg-blue-50 aria-pressed:text-blue-800">
        <span className="block text-xl font-bold tabular-nums">{count}</span>{title}
      </button>)}
    </div>
    <div className="text-sm leading-6 text-slate-600">
      {risk > 0 && <p className="flex flex-wrap gap-x-4">
        {data.submitted > 0 && <span>待开审 {data.submitted}</span>}
        {data.reviewing > 0 && <span>审核中 {data.reviewing}</span>}
        {data.drafts > 0 && <span>草稿 {data.drafts}</span>}
        {data.returned > 0 && <span>待修改 {data.returned}</span>}
      </p>}
      {risk > 0 && <p>换目录会锁住这 {risk} 份稿件，请先处理。</p>}
      {!!data.uploads && <div className="font-semibold text-amber-900">
        <p>还有 {data.uploads} 项图片暂存。请先与作者核对，换目录前确认暂存已清空。</p>
        {!!data.expiredParts && <p>其中 {data.expiredParts} 个分段已过期，无法续传，不占额度。下次上传时会回收过期分段。</p>}
      </div>}
      {!!data.historicalOpen && <button className="min-h-11 text-left font-semibold text-blue-800 underline" disabled={busy}
        onClick={() => select('frozen')}>查看旧目录中未处理的 {data.historicalOpen} 份稿件</button>}
    </div>
  </>;
}

function humanValue(key: string, value: unknown) {
  if (value == null) return '未记录';
  if (key === 'hardware.airbags.testedCount' && value === 0) return '未知（原档占位）';
  const text = formatDiffValueZh(value, key, { side: 'after' });
  return key.startsWith('hardware.') && (value === false || value === 0)
    ? text + '（可能是占位，须另核依据）' : text;
}

// A one-page reading aid, not a second copy of the draft or an approval.
// Do not load the whole team's notes and protected image metadata into the list.
export function BatchLine({ item, load }: { item: Card; load: () => Promise<Entry> }) {
  const [entry, setEntry] = useState<Entry>();
  const [reading, setReading] = useState(false);
  const [error, setError] = useState(false);
  const [open, setOpen] = useState(false);
  const car = entry && entry.kind === 'edit_car' ? targetCar(entry) : undefined;
  const active = item.base === teamBase;
  const keys = item.batch?.keys || [];
  const supported = item.kind === 'edit_car';
  const guide = entry && active && !entry.release && !entry.receipt &&
    (entry.independentlyAccepted && requiresSpecialReview(entry)
      ? '本稿须单独复核。' + publicationGuide(entry)
      : publishIssue(entry) || '仅在原稿提示「待核对公开范围」时，由站长勾选确认。勾选即创建公开 PR 并发起检查。已上线的稿件无需重复操作。');
  async function expand() {
    if (reading) return;
    if (open) { setOpen(false); return; }
    setError(false);
    setReading(true);
    try {
      const result = await load();
      setEntry(result);
      setOpen(true);
    } catch { setError(true); }
    finally { setReading(false); }
  }
  return <div className="pb-3 text-sm">
    {item.batch && <p className="break-words text-slate-600">
      {item.batch.independent ? '由其他成员采纳' : '请核对审核人'}
      {supported && keys.length > 0 && ' · ' + keys.slice(0,3).map(k => formatFieldPathZh(k)).join('、')}
      {supported && keys.length > 3 && ' 等 ' + keys.length + ' 项'}
    </p>}
    <button type="button" className="min-h-11 font-semibold text-blue-800 hover:underline"
      aria-expanded={open} disabled={reading} onClick={expand}>
      {reading ? '正在核对…' : open ? '收起对照' : active ? '对照原档与建议' : '对照原稿与当前目录'}
      <span className="sr-only">　{item.title}</span>
    </button>
    {error && <p role="alert" className="text-amber-900">稿件或收录进度可能有变化，请刷新列表后再核对。</p>}
    {open && entry && <div className="min-w-0 space-y-2 break-words bg-slate-50 p-3 leading-6">
      <p className="font-semibold">第 {entry.rev} 次修订 · {matchesRelease(entry) ? releaseText(entry.release!) :
        active ? '已采纳' : '未匹配当前目录的回执'}</p>
      <p className="whitespace-pre-wrap break-all"><strong>依据　</strong>{entry.payload.note || '尚未说明'}</p>
      <p className="whitespace-pre-wrap break-all"><strong>审核意见　</strong>{entry.reason || '未填写'}</p>
      {car && <>
        <p>{active ? '以下是这次修改的原文和建议。' : '仅对照当前目录，不能据此判断建议是否已上线。'}</p>
        {Object.entries(entry.payload.fields).map(([key, value]) => <div key={key} className="border-t border-slate-200 pt-2">
          <p className="font-semibold">{formatFieldPathZh(key)}</p>
          <div className="grid gap-2 whitespace-pre-wrap break-all sm:grid-cols-2">
            <p><span className="text-slate-600">{active ? '原档' : '当前目录'}　</span>{humanValue(key,valueAt(car,key))}</p>
            <p><span className="text-blue-800">编辑原稿　</span>{humanValue(key,value)}</p>
          </div>
        </div>)}
      </>}
      {entry.imagesRestricted ? <p>附图权限不足，请联系资料管理员。</p> :
        !!entry.payload.images?.length && <p>另有 {entry.payload.images.length} 项图片，请打开原稿核对用途和署名。</p>}
      {guide && <p>{guide}</p>}
    </div>}
  </div>;
}

// Checking a receipt after an interrupted request is strictly read-only.
export function confirmedReceipt(previous: Entry, next: Entry, marks: ReceiptMark[]) {
  return next.id === previous.id && next.rev === previous.rev && next.target === previous.target &&
    next.base === previous.base && next.author === previous.author && next.kind === previous.kind &&
    JSON.stringify(previous.payload) === JSON.stringify(next.payload) &&
    matchesRelease(next) && next.release?.outcome === 'listed' && !!next.receipt &&
    Number.isSafeInteger(next.receipt.recordedAt) && next.receipt.recordedAt > 0 &&
    validMarks(next, next.receipt.marks) && next.receipt.marks.length === marks.length &&
    next.receipt.marks.every((v,i) => v.key === marks[i]?.key && v.decision === marks[i].decision &&
      v.publishedIndex === marks[i].publishedIndex);
}

type DraftMark = Partial<Omit<ReceiptMark, 'key'>>;
type ResponseBody = { item: Entry; history: Revision[] };
type RegistrationProps = {
  item: Entry; admin: boolean; leaving: boolean; api: RequestTeam; dirty: MutableRefObject<boolean>;
  verify: (value: ResponseBody) => void;
};
export function ReceiptForm({ item, admin, leaving, api, dirty, verify }: RegistrationProps) {
  const [picks, setPicks] = useState<Record<string, DraftMark>>({});
  const [seen, setSeen] = useState(false);
  const [busy, setBusy] = useState(false);
  const [uncertain, setUncertain] = useState(false);
  const [message, setMessage] = useState('');
  const currentAttempt = useRef(false);
  const [confirmed, setConfirmed] = useState<Entry>();
  const rows = comparisonRows(item);
  const car = targetCar(item);
  const shown = confirmed || item;
  const notes = matchesRelease(shown) && shown.release?.outcome === 'listed' && shown.receipt &&
    validMarks(shown, shown.receipt.marks) ? shown.receipt : undefined;
  const eligible = admin && item.canRecord === true && !shown.release;
  const pending = eligible && (!!Object.keys(picks).length || seen || uncertain || busy);
  useLayoutEffect(() => {
    dirty.current = pending;
    return () => { dirty.current = false; };
  }, [pending, dirty]);
  if (!rows.length || !car || (!eligible && !notes)) return null;
  const photos = publicImages(car);
  const marks = rows.map(({ key }) => ({ key, ...picks[key] }));
  const complete = validMarks(item, marks);
  function choose(key: string, data: DraftMark) {
    setSeen(false);
    setPicks(prev => ({...prev, [key]: data}));
  }
  async function checkResult(write: boolean) {
    if (leaving || currentAttempt.current || !eligible || !validMarks(item,marks)) return;
    currentAttempt.current = true;
    setBusy(true);
    setMessage('');
    const { id, rev, base: source, target: carId } = item;
    try {
      if (write) {
        if (!seen || uncertain) return;
        setUncertain(true);
        await api('drafts', { receipt: { id, rev, source, snapshot: teamBase, carId, confirmed: true, marks }});
      }
      const value = await api<ResponseBody>('drafts?id=' + id);
      verify(value);
      if (!value?.item || !confirmedReceipt(item,value.item,marks)) {
        if (!write && value.item?.canRecord === true && !value.item.release) {
          setUncertain(false);
          setMessage('尚未查到登记，已保留选择。请重新确认官网结果后再登记。');
          setSeen(false);
        } else setMessage('记录有变化或没有完整明细，请核对。没有覆盖已有记录。');
        return;
      }
      setConfirmed(value.item);
      setUncertain(false);
      setMessage('收录明细已登记并重新核对。没有改动原稿或官网。');
    } catch {
      setMessage('无法确认登记结果。请先重新核对记录，不要重复提交。');
    } finally { currentAttempt.current = false; setBusy(false); }
  }
  return <section className="space-y-3 rounded-sm border border-slate-300 bg-white p-4 text-sm">
    <h3 className="font-bold">{notes ? '官网收录明细' : '核对官网收录'} · 第 {item.rev} 次修订</h3>
    <p>{notes ? '登记于 ' + formatBeijingTime(new Date(notes.recordedAt * 1000).toISOString()) :
      '请对照官网和变更时间。投稿前已有的内容不能归入本稿。登记后不能在此修改，有疑问请暂缓整份登记。'}</p>
    <a className="inline-flex min-h-11 items-center font-semibold text-blue-800 underline" target="_blank"
       rel="noopener noreferrer" href={href(item.target)}>打开官网核对 {car.brand} {car.model} ↗</a>
    <fieldset className="min-w-0 divide-y divide-slate-200" disabled={leaving || busy || uncertain}>
      {rows.map(({key, image, proposed, current, choices}, i) => {
        const saved = notes?.marks[i];
        const pick = saved || picks[key] || {};
        const adopted = !!image && !!pick.decision && !['held','proof'].includes(pick.decision);
        return <div key={key} className="space-y-2 break-words py-3">
          <p className="font-semibold">{image ? galleryTitle(image) : formatFieldPathZh(key)}</p>
          <p className="whitespace-pre-wrap break-all">编辑原稿　{humanValue(key,proposed)}</p>
          {!image && <p className="whitespace-pre-wrap break-all">当前目录　{humanValue(key,current)}</p>}
          {key === 'hardware.seatbelts.rear.type' && car.hardware?.seatbelts?.rear?.note &&
            <p className="text-slate-600">后排适用范围　{car.hardware.seatbelts.rear.note}</p>}
          {saved ? <p className="font-semibold text-blue-800">{decisionText[saved.decision]}</p> :
            <label className="block">实际收录情况
              <select className={control} value={pick.decision || ''} onChange={e => choose(key,
                e.target.value ? { decision: e.target.value as Decision } : {})}>
                <option value="">待核对，暂不登记</option>
                {choices.map(v => <option key={v} value={v}>{decisionText[v]}</option>)}
              </select>
            </label>}
          {adopted && !saved && <label className="block">对应的官网资料图
            <select className={control} value={pick.publishedIndex ?? ''} onChange={e =>
              choose(key,e.target.value ? { ...pick, publishedIndex: Number(e.target.value) } : { decision: pick.decision })}>
              <option value="">请核对图号、来源和图注</option>
              {photos.map((photo,index) => photo.source === image?.source &&
                (pick.decision !== 'same' || (photo.caption === image.caption && photo.category === image.category)) &&
                <option key={index} value={index}>第 {index+1} 张 · {photo.caption}</option>)}
            </select>
          </label>}
          {adopted && pick.publishedIndex !== undefined && <p className="whitespace-pre-wrap break-all">第 {pick.publishedIndex+1} 张　{photos[pick.publishedIndex]?.caption}</p>}
        </div>;
      })}
      {eligible && <>
        {!complete && <p className="py-2 text-amber-900">请逐项确认。有疑问时留待核对。须有实际收录，不能只凭占位或「否」登记，同一张图只对应一次。</p>}
        <label className="flex min-h-11 items-center gap-2 py-2"><input className="size-5 shrink-0" type="checkbox"
          disabled={!complete} checked={seen} onChange={e => setSeen(e.target.checked)} />
          我已逐项核对官网、原稿、版本、图片许可和署名。</label>
        <button type="button" disabled={!seen || !complete}
          className="min-h-11 rounded-sm bg-[var(--accent)] px-4 font-semibold text-white disabled:opacity-50"
          onClick={() => checkResult(true)}>{busy ? '正在核对…' : '登记本次收录'}</button>
      </>}
    </fieldset>
    {message && <p role="status" className="bg-blue-50 p-3">{message}</p>}
    {uncertain && !busy && <button className={btn} disabled={leaving} onClick={() => checkResult(false)}>重新核对登记结果</button>}
  </section>;
}
