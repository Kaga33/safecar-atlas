import { useEffect, useLayoutEffect, useRef, useState, type MutableRefObject } from 'react';
import { CarPicker } from './CarPicker';
import { correctionDraft, readInputs, ReportCorrection, ReportHistory, reportTitle, reportValue } from '../teamReportEditor';
import { CarDraftEditor } from './CarDraftEditor';
import { carTitle } from '../carDirectory';
import { REFERENCE_LINK_TYPE_LABELS, type ReferenceLink } from '../../types/car';
import { powerNames } from '../../utils/versionRelease';
import { isActiveCar } from '../../utils/catalogVisibility';
import type { Power } from '../versionContract';
import { formatBeijingTime, formatDiffValueZh, formatFieldPathZh } from '../zhLabels';
import {
  catalog,
  editable,
  fieldsFor,
  invalidEditTextField,
  labels,
  materialize,
  original,
  Problem,
  record,
  teamAirbagLimit,
  teamBase,
  teamPitfallIssue,
  teamPriceLimit,
  teamReferenceIssue,
  validatePayload,
  valueAt,
  type Action,
  type Card,
  type Entry,
  type Identity,
  type Kind,
  type Payload,
  type Revision,
} from '../teamContract';
import type { RequestTeam } from '../team';
import { canAsk } from '../teamConfirmation';
import { ConfirmationDesk, ConfirmationList, type ConfirmationPage } from '../teamConfirmationDesk';
import { isPeerField, publicationGuide, publicationStep, reviewCommand, transferContents, transferIssue } from '../teamTransfer';
import { checkBoard, type SurveyBoard } from '../teamSurvey';
import { SurveyBadges, SurveyDesk, SurveyLinks, SurveySummary } from '../teamSurveyDesk';
import { iihsYearWarning } from '../teamReportCorrection';
import { matchesRelease, releaseText } from '../teamPublication';
import { type Roundup, validRoundup } from '../teamRoundup';
import { BatchLine, Counts, ReceiptForm } from '../teamPublicationDesk';
import { PublishDesk } from '../teamPublishDesk';
import { publishIssue, requiresSpecialReview } from '../teamPublishCandidate';
import { Archive } from '../teamArchive';
import { GalleryDesk } from '../teamGalleryDesk';
import { galleryKey, galleryTitle, publicImages } from '../teamGallery';

// Keep the shared local editor independent of the team modules and their CSS.
const editorClasses = {
  noteField: 'mt-1 block min-h-20 max-h-80 w-full [field-sizing:content] rounded-sm border border-slate-300 bg-white p-2 text-base leading-6',
  editHint: 'border-t border-slate-200 pt-3 text-sm',
  beamSection: 'border-y border-slate-200 text-sm',
  beamInput: 'mt-2 min-h-11 w-full rounded-sm border border-slate-400 px-3 text-base',
};

const btn =
  'min-h-11 cursor-pointer rounded-sm border border-slate-300 bg-white px-3 text-sm font-semibold hover:bg-slate-50 disabled:opacity-50';
const primary =
  'min-h-11 cursor-pointer rounded-sm bg-[var(--accent)] px-4 text-sm font-semibold text-white disabled:opacity-50';
const box = 'rounded-sm border border-slate-300 bg-white p-4';
const field =
  'mt-1 min-w-0 w-full rounded-sm border border-slate-400 px-3 py-2 text-base disabled:bg-slate-50';
const kinds = { edit_car: '车型修订', new_car: '新增车型', report: '碰撞线索', version: '国内版本申请' };
const filters = { all: '全部', mine: '我的', review: '待审核', accepted: '已采纳' };
const specialLabels: Record<string, string> = {
  agency: '测评机构',
  reportUrl: '官方报告链接',
  reportIndex: '对应原报告',
  sourceUrl: '版本来源链接',
  power: '动力',
  trim: '配置名称',
  modelYear: '年款',
  generation: '代际',
};
const actions: Record<Action, { label: string; status: Entry['status'] }> = {
  save: { label: '保存草稿', status: 'draft' },
  submit: { label: '提交人工审核', status: 'submitted' },
  withdraw: { label: '撤回修改', status: 'draft' },
  cancel: { label: '撤销草稿', status: 'cancelled' },
  start: { label: '开始审核', status: 'reviewing' },
  takeover: { label: '接手审核', status: 'reviewing' },
  return: { label: '退回修改', status: 'returned' },
  accept: { label: '确认采纳', status: 'accepted' },
  reject: { label: '不采纳', status: 'rejected' },
  archive: { label: '关闭已停用成员的草稿', status: 'cancelled' },
};
const time = (t: number) => formatBeijingTime(new Date(t * 1000).toISOString(), { includeLabel: false });
type Detail = { item: Entry; history: Revision[]; confirmation?: string; surveys?: SurveyBoard | null };
type Page = { items: Card[]; more: boolean; roundup?: Roundup | null; surveys?: SurveyBoard | null };
type Desk = { me: Identity; api: RequestTeam; dirty: MutableRefObject<boolean> };
type Options = { payload?: Payload; reason?: string; checked?: string[] };
type Pending = { action: Action; payload?: Payload; latest?: Entry };

function validTime(seconds: number) {
  return Number.isSafeInteger(seconds) && seconds > 0 && Number.isFinite(new Date(seconds * 1000).getTime());
}

function validCard(card: Card) {
  return (
    !!card &&
    typeof card.id === 'string' &&
    !!card.id &&
    typeof card.base === 'string' &&
    typeof card.target === 'string' &&
    typeof card.author === 'string' &&
    typeof card.name === 'string' &&
    typeof card.title === 'string' &&
    typeof card.kind === 'string' &&
    Object.hasOwn(kinds, card.kind) &&
    typeof card.status === 'string' &&
    Object.hasOwn(labels, card.status) &&
    Number.isSafeInteger(card.rev) &&
    card.rev > 0 &&
    validTime(card.updated)
  );
}

function consistentRevision({ item, history }: Detail, previous: Card | Entry) {
  const delta = item.rev - previous.rev;
  if (
    delta < 0 ||
    item.target !== previous.target ||
    item.kind !== previous.kind ||
    item.author !== previous.author ||
    (item.kind === 'report' && 'payload' in previous &&
      item.payload.fields.reportIndex !== previous.payload.fields.reportIndex)
  )
    return false;
  // Member names and access can change independently of a particular revision.
  if (
    delta === 0 &&
    (item.status !== previous.status ||
      item.updated !== previous.updated ||
      ('reason' in previous && item.reason !== previous.reason))
  )
    return false;
  // Only a save can change the proposal. Don't extrapolate across a gap in the available history.
  if (delta > history.length || history.slice(0, delta).some((h) => h.action === 'save')) return true;
  return (
    item.title === previous.title &&
    (!('payload' in previous) || JSON.stringify(item.payload) === JSON.stringify(previous.payload))
  );
}

function checkDetail(value: Detail, id: string, previous?: Card | Entry, archive = false) {
  const item = value?.item;
  const invalid = new Problem('未收到完整修订，请稍后核对进度', 0);
  if (
    !validCard(item) ||
    item.id !== id ||
    typeof item.reason !== 'string' ||
    (item.authorActive !== 0 && item.authorActive !== 1) ||
    !record(item.payload?.fields) ||
    item.title !== item.payload.title ||
    !Array.isArray(value.history) ||
    // teamWorker.detail returns the last 80 revisions, newest first.
    value.history.length !== Math.min(80, item.rev) ||
    !value.history.every(
      (h, i) =>
        h &&
        h.rev === item.rev - i &&
        validTime(h.updated) &&
        typeof h.name === 'string' &&
        typeof h.reason === 'string' &&
        typeof h.action === 'string' &&
        (h.rev !== 1 || h.action === 'save') &&
        Object.hasOwn(actions, h.action),
    ) ||
    actions[value.history[0].action].status !== item.status ||
    value.history[0].updated !== item.updated ||
    value.history[0].reason !== item.reason ||
    (previous && !consistentRevision(value, previous))
  )
    throw invalid;
  if (item.base !== teamBase) {
    if (archive && /^[a-f0-9]{64}$/.test(item.base) && (!previous || previous.base===item.base) &&
        typeof item.payload.note==='string' && (item.payload.images===undefined ||
        (Array.isArray(item.payload.images) && item.payload.images.every(img=>typeof img?.caption==='string')))) return;
    throw new Problem('原目录已更新，旧申请暂停编辑和审核', 409);
  }
  // Validate before unmounting a dirty editor. Malformed fields must never reach materialize during render.
  try {
    const submitted = item.status !== 'draft' && item.status !== 'cancelled';
    validatePayload(item.kind, item.target, item.payload, submitted, undefined, 'stored');
  } catch {
    throw invalid;
  }
}

// Only continue editing on the exact next saved copy. Never merge another window's changes.
function savedCopy(previous: Entry, value: Detail, sent: Payload) {
  const { item, history } = value;
  if (item.rev !== previous.rev + 1 || item.status !== 'draft' || history[0].action !== 'save') return false;
  try {
    const expected = validatePayload(previous.kind, previous.target, sent, false);
    return JSON.stringify(expected) === JSON.stringify(item.payload);
  } catch {
    return false;
  }
}

function statusLabel(item: Entry) {
  return item.kind === 'report' && item.status === 'accepted' ? '已接收 · 待专项核实' : labels[item.status];
}

// Read-only details have passed checkDetail and the kind-specific source rules.
// Never turn text being typed, inherited metadata or a contributor's label into a destination.
function SourceAddress({ url, edit }: { url: string; edit: boolean }) {
  if (edit || !/^https:\/\//i.test(url)) return <bdi dir="ltr">{url}</bdi>;
  return (
    <a
      href={url}
      target="_blank"
      rel="noopener noreferrer"
      referrerPolicy="no-referrer"
      className="block min-h-11 break-all py-3 text-[var(--accent)] underline underline-offset-2"
    >
      <bdi dir="ltr">{url}</bdi> <span aria-hidden="true">↗</span>
      <span className="sr-only">（新窗口打开）</span>
    </a>
  );
}

function SourceChanges({
  original,
  proposed,
  edit,
}: {
  original: ReferenceLink[];
  proposed: ReferenceLink[];
  edit: boolean;
}) {
  // Only appends are allowed. Take the old list exclusively from the baseline.
  const added = proposed.slice(original.length);
  return (
    <div className="space-y-2 break-all">
      {original.length > 0 && (
        <details className="bg-slate-50 px-2 text-slate-600">
          <summary className="min-h-11 cursor-pointer py-3">原资料 · 保留 {original.length} 条</summary>
          <p className="whitespace-pre-wrap pb-2">
            {formatDiffValueZh(original, 'referenceLinks', { side: 'before' })}
          </p>
        </details>
      )}
      <div className="bg-blue-50 p-2 text-blue-900">
        <strong>本次新增 {added.length} 条</strong>
        <ol className="divide-y divide-slate-200">
          {added.map((link, index) => (
            <li key={index} className="pt-2">
              <p className="whitespace-pre-wrap">
                {index + 1}. [{REFERENCE_LINK_TYPE_LABELS[link.type]}] <bdi>{link.label}</bdi>
              </p>
              <SourceAddress url={link.url} edit={edit} />
            </li>
          ))}
        </ol>
      </div>
    </div>
  );
}

function blank(me: Identity, kind: Kind, target?: string): Detail {
  const id = crypto.randomUUID();
  const carId = target ?? 'car-' + id.replaceAll('-', '');
  const title = target ? carTitle(original(kind, target)) + ' · ' + kinds[kind] : '';
  return {
    item: {
      id,
      kind,
      rev: 0,
      base: teamBase,
      target: carId,
      author: me.user.id,
      authorActive: 1,
      name: me.user.name,
      title,
      updated: 0,
      status: 'draft',
      payload: { title, note: '', fields: {} },
      reason: '',
    },
    history: [],
  };
}

function ReviewFile({ item, api, busy }: { item: Entry; api: RequestTeam; busy: boolean }) {
  const [ready, setReady] = useState(false);
  const [message, setMessage] = useState('');
  const [reading, setReading] = useState(false);
  const mounted = useRef(false);
  useLayoutEffect(() => {
    mounted.current = true;
    return () => { mounted.current = false; };
  }, []);
  const issue = transferIssue(item);
  if (issue) return <div className="space-y-1 bg-amber-50 p-3 text-sm">
    <strong>后续处理 · 暂不可直接导出</strong>
    <p>{issue}</p>
  </div>;

  async function download() {
    setReading(true);
    setMessage('');
    try {
      const { id, rev, base } = item;
      const { contents } = await api<{ contents: string }>('review-file', { id, rev, base });
      if (contents !== transferContents(item)) throw new Error();
      if (!mounted.current) return;
      const url = URL.createObjectURL(new Blob([contents], { type: 'application/json' }));
      const link = document.createElement('a');
      link.download = 'team-patch-' + item.kind + '-' + Date.now() + '.json';
      link.href = url;
      link.click();
      window.setTimeout(() => URL.revokeObjectURL(url), 30000);
      setMessage(reviewCommand(item.kind, 'fields'));
    } catch {
      setMessage('未能核对采纳记录，请刷新详情后重试。');
    } finally {
      setReading(false);
    }
  }
  return (
    <div className="space-y-2 border-t border-slate-200 pt-3 text-sm">
      <strong>{item.kind === 'version' ? '国内版本变更单导出' : '导出脱敏 JSON 变更单'}</strong>
      <p>{publicationGuide(item)}</p>
      <p>{item.kind === 'version'
        ? '仅带出车型编号、目录摘要、代际、年款、动力、配置和来源，不含审核人、意见或图片。'
        : '仅带出目录摘要、申请类型、目标编号与已核对的变更字段，不含审核人、意见、标题或附图。'}
        请保存到仓外目录，勿提交进代码仓库。</p>
      <label className="flex min-h-11 items-center gap-2">
        <input type="checkbox" className="size-5 shrink-0" disabled={reading || busy} checked={ready}
          onChange={(event) => setReady(event.target.checked)} />
        已核对来源，字段可公开且不含个人信息
      </label>
      <button type="button" className={btn} disabled={!ready || reading || busy} onClick={download}>
        {reading ? '正在核对…' : '导出脱敏变更单'}
      </button>
      <p role="status" className="break-all">{message}</p>
    </div>
  );
}

// The owner keeps the same id in formal editing mode. The preview uses a
// separate id and never submits a real draft. This note grants no access.
function ownerReviewNote(item: Entry, paths: string[], hasImages: boolean, label: (path: string) => string) {
  const car = catalog.find(c => c.id === item.target);
  const outside = paths.find(key => !isPeerField(key, 'ordinary_and_hardware'));
  const reason = item.kind === 'report' && Number.isInteger(item.payload.fields.reportIndex) ? '报告修正' :
    item.kind !== 'edit_car' ? kinds[item.kind] :
    !car || !isActiveCar(car) ? '非在售车型' :
    car.verificationStatus !== 'unverified' ? '已核验车型' :
    hasImages ? '带图稿件' :
    outside ? '「' + label(outside) + '」' : '';
  if (reason) {
    const reserved = item.kind === 'edit_car' && item.rev > 0;
    return reason + '超出编辑代审范围。你不能自审。' +
      (reserved ? '草稿未结时同车不能另开修订，请先和编辑商量分工。' : '请先和编辑确认由谁投稿。');
  }
  if (paths.some(key => !isPeerField(key, 'ordinary')))
    return '含硬件变更，请先确认有硬件审核权限的编辑能独立审核。';
}

function Editor({
  detail,
  api,
  me,
  dirty,
  busy,
  notice,
  pending,
  verify,
  change,
  correct,
  back,
  refresh,
  surveys,
  selectSurvey,
}: Desk & {
  surveys?: SurveyBoard | null;
  selectSurvey: (number: number) => void;
  detail: Detail;
  busy: boolean;
  notice: string;
  pending?: Pending;
  verify: (unchanged: boolean) => void;
  back: () => void;
  refresh: () => void;
  correct: (index: number) => void;
  change: (action: Action, options?: Options) => void;
}) {
  const { item, history } = detail;
  const { kind, target, rev, status, payload } = item;
  const report = kind === 'report';
  const version = kind === 'version';
  const base = original(kind, target);
  const admin = me.user.role === 'admin';
  const mine = me.user.id === item.author;
  const edit = mine && !admin && !item.imagesRestricted && editable(status);
  const [car, setCar] = useState(() =>
    !report && !version ? materialize(kind, target, payload.fields, undefined, 'stored') : base,
  );
  const [title, setTitle] = useState(payload.title);
  const [note, setNote] = useState(payload.note);
  const [agency, setAgency] = useState(String(payload.fields.agency ?? 'C-IASI'));
  const [reportUrl, setUrl] = useState(String(payload.fields.reportUrl ?? ''));
  const [proposals, setProposals] = useState(() => readInputs(payload.fields));
  const reportIndex = report && typeof payload.fields.reportIndex === 'number' ? payload.fields.reportIndex : -1;
  const test = base.crashTests[reportIndex];
  const correction = test ? correctionDraft(test, reportIndex, proposals) : undefined;
  const [year, setYear] = useState(
    typeof payload.fields.modelYear === 'number' ? String(payload.fields.modelYear) : '',
  );
  const [generation, setGeneration] = useState(
    typeof payload.fields.generation === 'number' ? String(payload.fields.generation) : '',
  );
  const [power, setPower] = useState(String(payload.fields.power ?? 'unknown'));
  const [trim, setTrim] = useState(String(payload.fields.trim ?? ''));
  const [sourceUrl, setSource] = useState(String(payload.fields.sourceUrl ?? ''));
  const [reason, setReason] = useState('');
  const [checked, setChecked] = useState<string[]>([]);
  const [changed, setChanged] = useState(kind === 'new_car' && rev === 0);
  const [carIssue, setCarIssue] = useState('');
  const [imageBusy,setImageBusy]=useState(false);
  const [publishing, setPublishing] = useState(false);
  const [imageDirty,setImageDirty]=useState(false);
  const [images,setImages]=useState(()=>payload.images ?? []);
  const originals=publicImages(base);
  const yearIssue = year && !/^[1-9]\d{3}$/.test(year) ? '年款须为四位年份，不确定请留空' : '';
  const generationIssue =
    generation &&
    (!/^\d+$/.test(generation) || !Number.isSafeInteger(Number(generation)) || Number(generation) <= 0)
      ? '代际须为正整数，不确定请留空'
      : '';
  const beamIssue = edit && !report && !version && !car.hardware.bodyStructure.frontBumperMaterial.trim()
    ? '请填写前防撞梁材质，缺少依据时请保留原值或写待核实。' : '';
  const pitfallIssue = edit && kind === 'edit_car' ? teamPitfallIssue(base.groupAdvice.pitfalls, car.groupAdvice.pitfalls) : '';
  const formIssue = beamIssue || pitfallIssue || (imageDirty ? '请先应用本页的图片修改或取消图片编辑。' :
    correction ? correction.issue : version ? yearIssue || generationIssue : carIssue);
  const unsaved = publishing || imageBusy || imageDirty || changed || (!correction && !!formIssue) || !!reason || checked.length > 0 || !!pending;
  useLayoutEffect(() => {
    dirty.current = unsaved;
  }, [dirty, unsaved]);
  function touch() {
    setChanged(true);
  }
  // Never hide old suggestions from reviewers just because a new rule blocks saving them.
  const fields: Payload['fields'] = report
    ? (correction && !edit ? payload.fields : correction?.fields ?? { agency, reportUrl })
    : version
      ? {
          modelYear: yearIssue ? null : year ? Number(year) : 'unknown',
          generation: generationIssue ? null : generation ? Number(generation) : 'unknown',
          power,
          trim: trim.trim() || null,
          sourceUrl,
        }
      : fieldsFor(kind, car);
  const paths = Object.keys(fields);
  const correctionCount = correction && !edit ? paths.filter(key => key.startsWith('fix.')).length : correction?.count;
  const yearWarning = report && iihsYearWarning(fields);
  const reportRow = (key: string) => correction?.rows.find(row => row.key === key);
  const before = (key: string) => {
    const row = reportRow(key);
    if (row) return reportValue(row, row.original);
    return kind === 'edit_car' ? formatDiffValueZh(valueAt(base, key), key, { side: 'before' }) : '—';
  };
  const hardware = paths.filter((key) => key.startsWith('hardware.'));
  const zeroOrNo = (value: unknown) => value === 0 || value === false;
  const originalZeroOrNo = kind === 'edit_car' ? hardware.filter((key) => zeroOrNo(valueAt(base, key))) : [];
  const checkSuggestion = hardware.some((key) => zeroOrNo(fields[key]));
  const originalNote =
    originalZeroOrNo.some((key) => key.startsWith('hardware.airbags.')) &&
    !paths.includes('hardware.airbags.note')
      ? base.hardware.airbags.note
      : '';
  const label = (key: string) => reportRow(key)?.label ?? specialLabels[key] ?? formatFieldPathZh(key);
  const invalidField = !report && !version && invalidEditTextField(fields, base.referenceLinks.length);
  const inputIssue = formIssue || (invalidField && (
    '「' + label(invalidField) + '」含有制表符等不支持的字符。' +
    (edit ? '请重新填写这一项后保存。' :
      status === 'reviewing' ? '请退回修改后再采纳。' : '请保留原稿并联系编辑核对。')
  ));
  function suggestion(key: string) {
    if (key === 'fix.reportUrl' && correction) return <SourceAddress url={String(fields[key])} edit={edit} />;
    const url = key === 'reportUrl' ? reportUrl : key === 'sourceUrl' ? sourceUrl : '';
    return url ? <SourceAddress url={url} edit={edit} /> : display(key);
  }
  function display(key: string, value = fields[key]) {
    if (correction && key === 'reportIndex') return reportTitle(test, reportIndex) + ' · ' + test.testedTrim;
    const row = reportRow(key);
    if (row) return reportValue(row, value);
    if (value === null && key.startsWith('hardware.')) return '未核实';
    if (version) {
      if (key === 'power') return powerNames[value as Power];
      if (key === 'modelYear' || key === 'generation') {
        if (value === null) return '输入有误，请修正';
        return value === 'unknown' ? '待核实' : key === 'modelYear' ? value + ' 款' : '第 ' + value + ' 代';
      }
      if (key === 'trim') return String(value || '待核实');
    }
    return formatDiffValueZh(value, key);
  }
  const draft: Payload = { title, note, fields, ...(images.length ? {images} : {}) };
  const save = () => {
    if (!inputIssue) change('save', { payload: draft });
  };
  const latest = pending?.latest;
  const peer = !admin && !mine && me.user.id !== 'preview' && item.peerReview === true;
  const takeover = !admin && !mine && me.user.id !== 'preview' && item.peerTakeover === true;
  const canReview = !mine && (admin || peer);
  const reviewing = canReview && status === 'reviewing';
  const reviewNote = edit && !pending && item.author === 'owner'
    ? ownerReviewNote(item, paths, images.length > 0, label) : undefined;
  const related = !pending && item.relatedChange === true;
  const heading = car.brand && car.model ? carTitle(car) : '新增车型';
  const ownerReview = admin && me.user.id === 'owner' && me.user.active === 1 && status === 'accepted' && !pending && !invalidField && !correction?.issue &&
    item.base === teamBase && !item.release && !item.receipt;
  const independent = ownerReview && item.independentlyAccepted === true;
  const issue = independent ? publishIssue(item) : '';
  const special = independent && requiresSpecialReview(item);
  const showPublication = independent && !special && !issue;
  const statusText = showPublication ? '已采纳 · 发布进度见下方' : statusLabel(item);
  return (
    <div className="space-y-3">
      {notice && !unsaved && (
        <p role="status" className="bg-green-50 p-3 text-green-900">
          {notice}
        </p>
      )}
      {pending && (
        <section className={box + ' space-y-2 break-all border-amber-500 text-sm'}>
          {latest ? (
            <>
              <p role="status" className="font-semibold">
                服务器已有第 {latest.rev} 次修订 · {statusLabel(latest)}
              </p>
              <p>本页输入已保留。请先核对并记下需要保留的内容，载入后将替换本页。</p>
              <details>
                <summary className="min-h-11 cursor-pointer py-3 font-semibold">查看最新内容</summary>
                <div className="space-y-2 whitespace-pre-wrap">
                  <p>{latest.payload.title}</p>
                  <p>依据摘要　{latest.payload.note || '未填写'}</p>
                  {latest.reason && <p>审核意见　{latest.reason}</p>}
                  {Object.entries(latest.payload.fields).map(([key, value]) => (
                    <p key={key}>
                      {label(key)}　{display(key, value)}
                    </p>
                  ))}
                </div>
              </details>
              {!!latest.payload.images?.length && <p>另有 {latest.payload.images.length} 项图片，请载入后核对。</p>}
              <button className={btn} onClick={refresh} disabled={busy}>
                载入最新修订
              </button>
            </>
          ) : (
            <>
              <p>「{actions[pending.action].label}」的结果待核对。可继续填写，核对时不会发送本页输入。</p>
              <button
                className={btn}
                disabled={busy}
                onClick={() =>
                  verify(!inputIssue && JSON.stringify(draft) === JSON.stringify(pending.payload))
                }
              >
                核对操作结果
              </button>
            </>
          )}
        </section>
      )}
      <div className="flex flex-wrap items-center justify-between gap-2">
        <button className={btn} onClick={back} disabled={busy || imageBusy || publishing}>
          ← 协作列表
        </button>
        {rev > 0 && !pending && (
          <button className={btn} onClick={refresh} disabled={busy || imageBusy || publishing}>
            刷新进度
          </button>
        )}
      </div>
      <div className={box + ' space-y-2 break-words'}>
        <div className="flex flex-wrap justify-between gap-2">
          <h2 className="text-lg font-bold">
            {heading}{' '}<span className="whitespace-nowrap">· {correction ? '报告修正' : kinds[kind]}</span>
          </h2>
          <span className="font-semibold text-blue-800">{statusText}</span>
        </div>
        <p className="text-sm text-slate-600">
          {pending && '本页 · '}
          {rev
            ? item.name + ' · 第 ' + rev + ' 次修订 · ' + time(item.updated)
            : me.user.name + (pending ? ' · 首次保存待核对' : ' · 尚未保存')}
          {peer || takeover ? <span className="inline-block">　交叉审核</span> : !mine && !admin ? ' · 同事的申请，仅可查看' : ''}
        </p>
        {related && <p id="related-change" className="border-l-4 border-amber-500 bg-amber-50 p-3 text-sm text-amber-900">
          <strong>同车另有稿件。</strong> 请先核对协作列表中的车型修订和报告修正。一份先上线后，另一份可能无法直接发布。
        </p>}
        {takeover && <p className="border-l-4 border-blue-700 bg-blue-50 p-3 text-sm">
          原审核人已不能继续本轮。接手后请从头核实，本人提供过相关资料时请交给其他人。
        </p>}
        {peer && <p className="border-l-4 border-blue-700 bg-blue-50 p-3 text-sm">
          你可以独立审核本稿。请逐项核实，相关资料来自本人时请交给其他人。采纳后由负责人决定是否发布。
        </p>}
        {yearWarning && <p role="status" className="border-l-4 border-red-600 bg-red-50 p-3 text-sm text-red-900">
          <strong>报告年份需核对　</strong>{yearWarning}
        </p>}
        {surveys && !pending && <SurveyLinks board={surveys} item={item} fields={fields} editing={edit} busy={busy || publishing} select={selectSurvey} />}
        {item.reason && (
          <p className="border-l-4 border-amber-500 bg-amber-50 p-3">审核意见　{item.reason}</p>
        )}
        {mine && admin && status !== 'accepted' && <p className="bg-amber-50 p-3 text-sm">
          {status === 'submitted' ? '这是你的投稿。不能自审，开审前可切换至正式编辑撤回。' :
            status === 'reviewing' ? '这是你的投稿。请由独立审核人处理，不能自审或撤回。' :
            '这是你的投稿。请切换至正式编辑查看，不能自审。'}
        </p>}
        {mine && !admin && status === 'submitted' && (
          <p className="text-sm">开审前可以撤回修改，开审后将锁定本次提交。</p>
        )}
        {status === 'accepted' && (
          <p className="text-sm">
            {report
              ? '仅记录线索，不生成成绩或署名。'
              : '采纳记录归属 ' + item.name + '。采纳不会自动发布或公开署名。'}
          </p>
        )}
        {ownerReview && (
          independent ? <>
            {mine && <p className="bg-blue-50 p-3 text-sm">你的投稿已由其他成员采纳。</p>}
            {special ? <>
              {!transferIssue(item) && <p className="bg-amber-50 p-3 text-sm text-amber-900">{issue}</p>}
              <ReviewFile item={item} api={api} busy={busy} />
            </> : issue && <p role="alert" className="bg-amber-50 p-3 text-sm text-amber-900">暂不能发布。{issue}</p>}
          </> : <p role="alert" className="bg-amber-50 p-3 text-sm">无法确认由其他成员采纳，暂不能发布。请核对办理记录。</p>
        )}
        {!edit && (
          <div className="space-y-1 border-t border-slate-200 pt-2">
            <strong>{title}</strong>
            <p className="whitespace-pre-wrap text-sm">依据摘要　{note || '未填写'}</p>
          </div>
        )}
      </div>

      <fieldset disabled={busy || imageBusy || publishing} className="min-w-0 space-y-3 [&_input]:scroll-mb-24 [&_select]:scroll-mb-24 [&_textarea]:scroll-mb-24">
        {item.imagesRestricted && <p className="bg-amber-50 p-3 text-sm">本稿附图需要查看权限，请联系站长。原稿和图片已保留。</p>}
        {!pending && <GalleryDesk item={item} admin={admin} edit={edit} api={api} originals={originals}
          changes={images} markBusy={setImageBusy} markDirty={setImageDirty}
          change={v=>{setImages(v);touch();}}/>}
        {(!correction || !edit) && <ReportHistory tests={base.crashTests} blocked={unsaved}
          open={report && !rev}
          correct={!admin && edit && (kind === 'edit_car' || report) ? correct : undefined}
        />}
        {(report || version) && edit && (
          <section className={box + ' grid gap-3 text-sm'}>
            <p>
              {correction ? '只改有依据的项目，保存后再提交审核。接收建议不会改写原报告。' : report
                ? '仅提交公开报告线索，碰撞成绩由专项维护人员核实。'
                : '只登记有依据的国内版本建议，不继承原车报告或安全结论。不要用测试年份推断年款。'}
            </p>
            <label>
              本次提交标题
              <input
                value={title}
                className={field}
                onChange={(e) => {
                  touch();
                  setTitle(e.target.value);
                }}
              />
            </label>
            {correction ? (
              <ReportCorrection test={test} index={reportIndex} inputs={proposals} draft={correction}
                onChange={next => { touch(); setProposals(next); }} />
            ) : report ? (
              <div className="grid gap-3">
                <label>
                  测评机构
                  <select
                    value={agency}
                    className={field}
                    onChange={(e) => {
                      touch();
                      setAgency(e.target.value);
                    }}
                  >
                    {['C-IASI', 'C-NCAP', 'Euro-NCAP', 'IIHS'].map((a) => (
                      <option key={a}>{a}</option>
                    ))}
                  </select>
                </label>
                <label>
                  官方报告链接
                  <input
                    type="url"
                    value={reportUrl}
                    className={field}
                    onChange={(e) => {
                      touch();
                      setUrl(e.target.value);
                    }}
                  />
                </label>
              </div>
            ) : (
              <div className="grid min-w-0 gap-3 sm:grid-cols-2">
                <label>
                  动力
                  <select
                    value={power}
                    className={field}
                    onChange={(e) => {
                      touch();
                      setPower(e.target.value);
                    }}
                  >
                    <option value="unknown">待核实</option>
                    {Object.entries(powerNames)
                      .filter(([id]) => id !== 'unknown')
                      .map(([id, name]) => (
                        <option key={id} value={id}>
                          {name}
                        </option>
                      ))}
                  </select>
                </label>
                <label>
                  年款
                  <input
                    inputMode="numeric"
                    placeholder="不确定请留空"
                    value={year}
                    aria-label="年款"
                    aria-invalid={!!yearIssue}
                    aria-describedby={yearIssue ? 'year-error' : undefined}
                    className={field}
                    onChange={(e) => {
                      touch();
                      setYear(e.target.value);
                    }}
                  />
                  {yearIssue && (
                    <span id="year-error" className="mt-1.5 block text-red-700">
                      {yearIssue}
                    </span>
                  )}
                </label>
                <label>
                  代际
                  <input
                    inputMode="numeric"
                    placeholder="第几代"
                    value={generation}
                    aria-label="代际"
                    aria-invalid={!!generationIssue}
                    aria-describedby={generationIssue ? 'generation-error' : undefined}
                    className={field}
                    onChange={(e) => {
                      touch();
                      setGeneration(e.target.value);
                    }}
                  />
                  {generationIssue && (
                    <span id="generation-error" className="mt-1.5 block text-red-700">
                      {generationIssue}
                    </span>
                  )}
                </label>
                <label>
                  配置名称
                  <input
                    value={trim}
                    className={field}
                    onChange={(e) => {
                      touch();
                      setTrim(e.target.value);
                    }}
                  />
                </label>
                <label className="sm:col-span-2">
                  版本来源链接
                  <input
                    type="url"
                    value={sourceUrl}
                    placeholder="请填备案网站的公开详情页"
                    className={field}
                    onChange={(e) => {
                      touch();
                      setSource(e.target.value);
                    }}
                  />
                </label>
              </div>
            )}
            <label>
              依据摘要{correction && '（提交前必填，请注明原报告页码或分项、理由和适用版本）'}
              <textarea
                value={note}
                className={field}
                maxLength={1200}
                onChange={(e) => {
                  touch();
                  setNote(e.target.value);
                }}
              />
            </label>
          </section>
        )}
        {!report && !version && edit && (
          <CarDraftEditor
            team={{
              classes: editorClasses,
              needsCheck: !!pending || imageDirty || !!pitfallIssue,
              originalLinkCount: base.referenceLinks.length,
              originalCurtainType: base.hardware.airbags.curtainType,
              originalPitfalls: base.groupAdvice.pitfalls,
              airbagLimit: teamAirbagLimit,
              priceLimit: teamPriceLimit,
              referenceIssue: (links) => teamReferenceIssue(base.referenceLinks, links),
            }}
            onInputIssue={setCarIssue}
            kind={kind}
            car={car}
            title={title}
            summaryNote={note}
            busy={busy}
            isNewDraft={!rev}
            isDirty={changed}
            canSubmit={!!rev}
            readOnly={false}
            onChangeCar={(v) => {
              touch();
              // The only permitted tag edit removes a conflicting standard curtain tag.
              // Undo that dependent edit when both curtain controls match the original again.
              const airbags = v.hardware.airbags;
              const undoTagRemoval = kind === 'edit_car' &&
                airbags.curtainType === base.hardware.airbags.curtainType &&
                airbags.curtainStandard === base.hardware.airbags.curtainStandard &&
                airbags.curtainStandard === true && airbags.curtainType !== 'short' &&
                base.safetyTags.includes('standard-curtain-airbag') &&
                !v.safetyTags.includes('standard-curtain-airbag');
              setCar(undoTagRemoval ? { ...v, safetyTags: [...base.safetyTags] } : v);
            }}
            onChangeTitle={(v) => {
              touch();
              setTitle(v);
            }}
            onChangeSummaryNote={(v) => {
              touch();
              setNote(v);
            }}
            onSaveDraft={save}
            onSubmitForReview={() => { if (!imageDirty) change('submit'); }}
          />
        )}
        {version && <section className={box + ' space-y-2 break-words'}>
          <h3 className="font-semibold">申请的国内版本</h3>
          <p className="flex flex-wrap gap-2 text-sm">
            {['generation', 'modelYear', 'power', 'trim'].map(key => (
              <span key={key} className="max-w-full break-all rounded-sm bg-blue-50 px-2 py-1 text-blue-900">
                {label(key)}　{display(key)}
              </span>
            ))}
          </p>
          <p className="text-sm text-slate-600">测试年份不能当作年款。原车价格、成绩、安全配置和核验状态均不沿用。</p>
        </section>}
        <section className={box}>
          <h3 className="font-bold">
            {correction ? '修正对照 · ' + correctionCount + ' 项修改' :
              (report ? '报告线索' : version ? '版本与来源核对' : '变更对照') + ' · ' + paths.length + ' 项'}
            {changed ? '（尚未保存）' : ''}
          </h3>
          {!!images.length && <p className="py-2 text-sm">另有 {images.length} 项图片，请对照上方图集逐张核对。</p>}
          {!paths.length && !images.length && <p className="py-2 text-sm text-slate-600">还没有修改车型资料。</p>}
          {!edit && (originalZeroOrNo.length > 0 || checkSuggestion) && (
            <div className="mt-3 space-y-1 break-all bg-amber-50 p-3 text-sm text-amber-900">
              {originalZeroOrNo.length > 0 && <p>原资料中的 0 或「否」可能是占位值，不能据此认定未配备。</p>}
              {originalNote && <p className="whitespace-pre-wrap">原气囊说明　{originalNote}</p>}
              {checkSuggestion && <p>建议的 0 或「否」须有明确依据，请核对适用年款和配置。</p>}
            </div>
          )}
          {paths.map((key) => (
            <div key={key} className="mt-3 space-y-2 border-t border-slate-200 pt-3 text-sm">
              <div className="flex flex-wrap items-center justify-between gap-2">
                <strong>{label(key)}</strong>
                {reviewing && (
                  <label className="flex min-h-11 items-center gap-2">
                    <input
                      type="checkbox"
                      className="size-5"
                      checked={checked.includes(key)}
                      onChange={(e) =>
                        setChecked(e.target.checked ? [...checked, key] : checked.filter((k) => k !== key))
                      }
                    />
                    已核对{label(key)}
                  </label>
                )}
              </div>
              {key === 'referenceLinks' ? (
                <SourceChanges original={base.referenceLinks} proposed={car.referenceLinks} edit={edit} />
              ) : version || (correction && !reportRow(key)) ? (
                <div className="whitespace-pre-wrap break-all bg-blue-50 p-2 text-blue-900">{suggestion(key)}</div>
              ) : (
                <div className="grid gap-2 whitespace-pre-wrap break-all sm:grid-cols-2">
                  <p className="bg-slate-50 p-2 text-slate-600">原资料　{before(key)}</p>
                  <div className="bg-blue-50 p-2 text-blue-900">建议值　{suggestion(key)}</div>
                </div>
              )}
              {!edit && correction?.issues[key] && <p className="text-red-700">{correction.issues[key]}</p>}
            </div>
          ))}
        </section>
        {reviewing && !!images.length && <section className={box}>
          <h3 className="font-bold">核对图片与用途</h3>
          {images.map((img,i)=><label key={galleryKey(i)} className="flex min-h-11 items-center gap-2 whitespace-pre-wrap break-all text-sm">
            <input type="checkbox" className="size-5 shrink-0" checked={checked.includes(galleryKey(i))}
              onChange={e=>setChecked(e.target.checked?[...checked,galleryKey(i)]:checked.filter(v=>v!==galleryKey(i)))}/>
            已核对图片 {i+1} · {galleryTitle(img)} · {img.caption}
          </label>)}
        </section>}
        {reviewing && (
          <section className={box + ' space-y-3'}>
            <p className="text-sm">请逐项核对来源与适用范围。仅整份采纳，有不确定项请退回修改。</p>
            <label>
              审核意见
              <textarea
                className={field}
                value={reason}
                maxLength={500}
                onChange={(e) => setReason(e.target.value)}
              />
            </label>
            <fieldset disabled={!!pending} className="flex flex-wrap gap-2">
              <button
                className={primary}
                disabled={!!inputIssue || !reason.trim() || checked.length !== paths.length + images.length}
                onClick={() => change('accept', { reason, checked })}
              >
                {correction ? '接收修正建议' : report ? '接收线索' : '确认采纳'}
              </button>
              <button className={btn} disabled={!reason.trim()} onClick={() => change('return', { reason })}>
                退回修改
              </button>
              <button className={btn} disabled={!reason.trim()} onClick={() => change('reject', { reason })}>
                不采纳
              </button>
            </fieldset>
          </section>
        )}
        {inputIssue && <p className={correction && !Object.keys(correction.issues).length
          ? 'text-sm text-slate-600' : 'text-sm text-red-700'}>
          {correction && !edit
            ? reviewing ? '这份旧建议不符合现行规程要求，请退回修改。' : '旧建议已保留，需重新核对后再采纳或导出。'
            : inputIssue}
        </p>}
        {edit && !note.trim() && <p className="text-sm text-amber-900">提交前请填写依据摘要，可先保存草稿。</p>}
        <fieldset disabled={!!pending} className={'flex min-w-0 flex-wrap gap-2 ' +
          (edit ? 'sticky bottom-0 z-10 border-t border-slate-300 bg-white py-2 pb-[max(.5rem,env(safe-area-inset-bottom))]' : '')}>
          {reviewNote && <p role="status" id="review-note" className="w-full text-sm leading-5 text-amber-900">
            {reviewNote}
          </p>}
          {admin && !item.authorActive && editable(status) && (
            <button
              className={btn}
              onClick={() => {
                if (confirm('成员已停用。关闭草稿并释放车型？原记录会保留。'))
                  change('archive', { reason: '成员已停用，站长关闭草稿' });
              }}
            >
              关闭已停用成员的草稿
            </button>
          )}
          {takeover && <button className={primary} onClick={() => change('takeover')}>接手审核</button>}
          {canReview && status === 'submitted' && (
            <button className={primary} onClick={() => change('start')}>
              开始审核
            </button>
          )}
          {!admin && mine && status === 'submitted' && (
            <button className={btn} onClick={() => change('withdraw')}>
              撤回修改
            </button>
          )}
          {edit && (
            <>
              <button className={primary} onClick={save} disabled={!!pending || busy || imageBusy || !!inputIssue || (!!rev && !changed)}>
                {rev ? '保存修改' : '保存为草稿'}
              </button>
              {rev > 0 && (
                <>
                  <button className={btn} disabled={!!pending || busy || imageBusy || changed || !!inputIssue || !note.trim()}
                    aria-describedby={[reviewNote && 'review-note', related && 'related-change'].filter(Boolean).join(' ') || undefined}
                    onClick={() => change('submit')}>
                    提交审核
                  </button>
                  <button
                    className={btn}
                    onClick={() => {
                      if (confirm('撤销这份申请？未保存的输入将丢失。')) change('cancel');
                    }}
                  >
                    撤销草稿
                  </button>
                </>
              )}
            </>
          )}
        </fieldset>
      </fieldset>
      {showPublication && <PublishDesk item={item} api={api} busy={busy || imageBusy} setWriting={setPublishing} />}
      {history.length > 0 && (
        <details className={box}>
          <summary className="cursor-pointer py-2 font-bold">
            协作记录{rev > history.length && `（最近 ${history.length} 条，共 ${rev} 条）`}
          </summary>
          {history.map((h) => (
            <p className="break-all border-t border-slate-200 py-2 text-sm" key={h.rev}>
              {time(h.updated)} · {h.name} · {actions[h.action].label} {h.reason}
            </p>
          ))}
        </details>
      )}
    </div>
  );
}

export function TeamDesk({ api, me, dirty }: Desk) {
  const [page, setPage] = useState<Page>({ items: [], more: false });
  const [surveyNumber, setSurveyNumber] = useState<number>();
  const survey = page.surveys?.cases.find(c => c.number === surveyNumber);
  const [offset, setOffset] = useState(0);
  const [detail, setDetail] = useState<Detail>();
  const [confirmation,setConfirmation] = useState<ConfirmationPage>();
  const [instance, setInstance] = useState(0);
  const [error, setError] = useState('');
  const [busy, setBusy] = useState(false);
  const [notice, setNotice] = useState('');
  const [pending, setPending] = useState<Pending>();
  const [readback, setReadback] = useState('');
  const [filter, setFilter] = useState('all');
  const [newCar, setNewCar] = useState<{ energyType: string; bodyType: string }>();
  const last = useRef({ data: '', operation: '' });
  const delayed = useRef<Payload | undefined>(undefined);
  const admin = me.user.role === 'admin';
  const allowLeave = () => !dirty.current || confirm('放弃未保存的输入？');
  useLayoutEffect(() => {
    // The editor takes over the same leave guard when a request is open.
    if (!detail && !survey && !confirmation) dirty.current = !!(newCar?.energyType || newCar?.bodyType);
  }, [confirmation, detail, dirty, newCar, survey]);
  function enterConfirmation(page:ConfirmationPage) {
    if (busy || !allowLeave()) return;
    dirty.current=false;
    setNewCar(undefined);setError('');setNotice('');setReadback('');setConfirmation(page);
    window.scrollTo(0,0);
  }
  const loading = useRef(false);
  async function run(fn: () => Promise<void>) {
    if (loading.current) return;
    loading.current = true;
    setBusy(true);
    setError('');
    setNotice('');
    setReadback('');
    try {
      await fn();
    } catch (e) {
      setError((e as Error).message);
      window.scrollTo(0, 0);
    } finally {
      loading.current = false;
      setBusy(false);
    }
  }
  function list(start = 0, selected = filter) {
    // Filtering or refreshing the list keeps the new-car selection on screen.
    if ((detail || survey || confirmation) && !allowLeave()) return;
    void run(async () => {
      const rows = await api<Page>('drafts?offset=' + start + '&filter=' + selected + '&surveys=1&roundup=1');
      if (!Array.isArray(rows?.items) || !rows.items.every(validCard) || typeof rows.more !== 'boolean') {
        throw new Problem('未收到完整列表，请重新读取。', 0);
      }
      if (rows.roundup !== undefined && !validRoundup(rows.roundup)) rows.roundup = null;
      for (const row of rows.items) {
        if (row.release && !matchesRelease(row)) delete row.release;
        if (row.batch && (!Array.isArray(row.batch.keys) || !row.batch.keys.every(k => typeof k === 'string') ||
          typeof row.batch.independent !== 'boolean')) delete row.batch;
      }
      if (rows.surveys != null) {
        try { checkBoard(rows.surveys); } catch { rows.surveys = null; }
      }
      setSurveyNumber(undefined);
      setFilter(selected);
      setPage(rows);
      setOffset(start);
      setConfirmation(undefined);
      setDetail(undefined);
      setPending(undefined);
      delayed.current = undefined;
      last.current = { data: '', operation: '' };
      window.scrollTo(0, 0);
    });
  }
  useEffect(() => {
    list();
  }, []);
  function show(next: Detail, msg = '') {
    setInstance((key) => key + 1);
    setSurveyNumber(undefined);
    dirty.current = false;
    setDetail(next);
    setConfirmation(undefined);
    setPending(undefined);
    delayed.current = undefined;
    last.current = { data: '', operation: '' };
    setNewCar(undefined);
    setError('');
    setNotice(msg);
    window.scrollTo(0, 0);
  }
  function showSurvey(board: SurveyBoard, number: number, message = '') {
    const found = board.cases.some(c => c.number === number);
    setSurveyNumber(found ? number : undefined);
    setInstance(key => key + 1);
    setPage(old => ({ ...old, surveys: board }));
    setDetail(undefined);
    setNewCar(undefined);
    setPending(undefined);
    delayed.current = undefined;
    last.current = { data: '', operation: '' };
    dirty.current = false;
    setNotice(message);
    setError(found ? '' : '此问卷已不可用，请刷新协作列表。');
    window.scrollTo(0, 0);
  }
  function selectSurvey(number: number) {
    if (!pending && allowLeave()) void run(async () => {
      const board = await api<SurveyBoard>('drafts?survey=board');
      checkBoard(board);
      showSurvey(board, number);
    });
  }
  function pick(kind: 'edit_car' | 'version' | 'report', id: string) {
    if (allowLeave()) show(blank(me, kind, id));
  }
  function correct(index: number) {
    if (!detail || admin || loading.current || dirty.current || pending) return;
    const target = detail.item.target;
    const car = original('report', target);
    const test = car.crashTests[index];
    if (!test) return;
    const next = blank(me, 'report', target);
    const title = carTitle(car) + ' · ' + test.agency + ' ' + test.testYear + ' 年报告修正';
    next.item.title = title;
    next.item.payload = { title, note: '', fields: { agency: test.agency, reportUrl: test.reportUrl, reportIndex: index } };
    show(next);
  }
  async function readBatch(row: Card) {
    const value = await api<Detail>('drafts?id=' + row.id);
    checkDetail(value, row.id, row, true);
    if (value.item.rev !== row.rev || value.item.status !== 'accepted' || value.item.base !== row.base ||
      JSON.stringify(value.item.release) !== JSON.stringify(row.release)) throw new Problem('申请有变化',409);
    return value.item;
  }
  function open(id: string) {
    if (allowLeave())
      void run(async () => {
        const value = await api<Detail>('drafts?id=' + id + '&surveys=1');
        checkDetail(value, id, detail?.item ?? page.items.find((card) => card.id === id), true);
        if (value.surveys !== undefined) {
          try { checkBoard(value.surveys); } catch { value.surveys = null; }
          setPage(old => ({ ...old, surveys: value.surveys }));
        }
        show(value);
      });
  }
  function verify(unchanged: boolean) {
    if (!detail || !pending) return;
    const previous = detail.item;
    void run(async () => {
      let value: Detail | undefined;
      try {
        value = await api<Detail>('drafts?id=' + previous.id);
        checkDetail(value, previous.id, previous);
      } catch (e) {
        if (!(e instanceof Problem && e.status === 404 && previous.rev === 0)) throw e;
      }
      if (!value || value.item.rev === previous.rev) {
        // A read can overtake a timed-out write. Keep one previous attempt in this tab only.
        delayed.current = pending.payload;
        setPending(undefined);
        setReadback('尚未查到本次更新，输入已保留。请核对后手动重试。');
      } else {
        const matched = pending.payload && savedCopy(previous, value, pending.payload);
        const late = pending.payload && delayed.current && savedCopy(previous, value, delayed.current);
        if (!matched && !late) {
          setPending({ ...pending, latest: value.item });
        } else if (matched && unchanged) {
          show(value, '已核对，草稿已保存');
        } else {
          // Keep the editor mounted. The user may still be typing, including incomplete fields.
          delayed.current = undefined;
          setDetail(value);
          setPending(undefined);
          setReadback('已核对上次保存，后来补充的内容仍需另行保存。');
        }
      }
      window.scrollTo(0, 0);
    });
  }
  function change(action: Action, options: Options = {}) {
    if (!detail || pending || loading.current) return;
    const previous = detail.item;
    const { id, rev, kind, target } = previous;
    const body = { action, id, rev, base: teamBase, ...(rev ? {} : { kind, target }), ...options };
    const data = JSON.stringify(body);
    if (last.current.data !== data) last.current = { data, operation: crypto.randomUUID() };
    void run(async () => {
      const attempt = { action, payload: options.payload };
      let value: Detail;
      try {
        value = await api<Detail>('drafts', { ...body, operation: last.current.operation });
        checkDetail(value, id, previous);
      } catch (e) {
        if (e instanceof Problem) {
          const uncertain = e.status === 0 || e.status === 408 || e.status >= 500;
          if (uncertain || (e.status === 409 && (rev > 0 || delayed.current))) setPending(attempt);
        }
        throw e;
      }
      // Replaying the same operation can return a newer, different revision.
      if (
        value.item.rev !== rev + 1 ||
        value.history[0].action !== action ||
        (options.payload && !savedCopy(previous, value, options.payload))
      ) {
        setPending({ ...attempt, latest: value.item });
        window.scrollTo(0, 0);
        return;
      }
      show(value, action === 'save' ? '草稿已保存' : '进度已更新');
    });
  }
  const receipts = admin && filter === 'accepted' ? page.items.filter(item => matchesRelease(item)) : [];
  return (
    <div className="space-y-3" aria-busy={busy}>
      {readback && (
        <p role="status" className="bg-blue-50 p-3 text-blue-900">
          {readback}
        </p>
      )}
      {error && (
        <p role="alert" className="border-l-4 border-red-600 bg-red-50 p-3 text-red-900">
          {error}
        </p>
      )}
      {!confirmation && admin && detail && !pending && canAsk(detail.item) && (
        <div className={box+' flex flex-wrap items-center justify-between gap-2'}>
          <p className="text-sm text-slate-700">{detail.confirmation==='sent'?'已将稿内配置差异发给原编辑。':
            detail.confirmation==='unavailable'?'稿件已采纳，提醒结果未确认。请先核对编辑确认记录。':
            detail.confirmation==='unchanged'?'没有新增提醒，请先查看已有记录和原作者状态。':
              '仅有具体疑点时联系原编辑，原采纳记录不变。'}</p>
          <button className={btn} disabled={busy} onClick={()=>enterConfirmation({source:detail.item})}>请原编辑确认</button>
        </div>
      )}
      {page.surveys === null && <p role="alert" className="bg-amber-50 p-3 text-sm">
        问卷比对暂不可用，不能据此排除冲突。请返回协作列表刷新后再核对。
      </p>}
      {confirmation ? <ConfirmationDesk {...{api,admin,busy,dirty}} page={confirmation}
        back={()=>list(offset)} original={open}/> : survey && page.surveys ? <>
        {notice && <p className="bg-green-50 p-3 text-green-900" role="status">{notice}</p>}
        <SurveyDesk key={instance} board={page.surveys} item={survey} select={selectSurvey}
          {...{ admin, busy, api, dirty, open }} back={() => list(offset)}
          apply={(board, msg) => showSurvey(board, survey.number, msg)} />
      </> : detail && detail.item.base!==teamBase ? (
        <Archive api={api} key={instance} item={detail.item} history={detail.history} actions={actions} kind={kinds[detail.item.kind]}
          back={()=>list(offset)}
          receipt={<ReceiptForm item={detail.item} admin={admin} leaving={busy} api={api} dirty={dirty}
            verify={next => checkDetail(next, detail.item.id, detail.item, true)} />} />
      ) : detail ? (
        <Editor
          key={instance}
          surveys={page.surveys}
          selectSurvey={selectSurvey}
          {...{ detail, api, me, dirty, busy, change, correct, notice, pending, verify }}
          back={() => list()}
          refresh={() => open(detail.item.id)}
        />
      ) : (
        <>
          {(admin || (me.user.id!=='owner' && me.user.id!=='preview')) &&
            <ConfirmationList key={instance} {...{api,admin,busy}} open={prompt=>enterConfirmation({prompt})}/>}
          <section className={box + ' space-y-3'}>
            <h2 className="text-xl font-bold">{admin ? '稿件进度' : '提交资料'}</h2>
            {admin && page.roundup !== undefined ?
              <Counts data={page.roundup} busy={busy} filter={filter} select={f => list(0,f)} /> :
              <p className="text-sm text-slate-600">{admin
                ? '开审后作者不能撤回。采纳前请逐项核对，采纳后由站长决定是否发布。'
                : '只需填写有依据的变更。仅作者可编辑，开审前可撤回。'}</p>}

            {!admin && (
              <fieldset disabled={busy} className="grid min-w-0 grid-cols-2 gap-2 md:grid-cols-4">
                <CarPicker cars={catalog} label="选择车型修订" onPick={(id) => pick('edit_car', id)} />
                <CarPicker cars={catalog} label="申请国内版本" onPick={(id) => pick('version', id)} />
                <CarPicker cars={catalog} label="提交碰撞线索" onPick={(id) => pick('report', id)} />
                <button
                  className={primary}
                  onClick={() => {
                    if (!newCar) setNewCar({ energyType: '', bodyType: '' });
                    else if (allowLeave()) setNewCar(undefined);
                  }}
                >
                  {newCar ? '取消新增' : '新增车型'}
                </button>
              </fieldset>
            )}
            {!admin && <details className="text-sm text-slate-600">
              <summary className="min-h-11 cursor-pointer py-3 font-semibold">修改已有报告或补充版本差异</summary>
              <p>修改已有安全测试时，点「提交碰撞线索」选车，再点原报告旁的「提出修正」。</p>
              <p>说明高低配差异，直接选「选择车型修订」，写清适用范围。无需为每款配置分别建档。</p>
            </details>}
            {newCar && (
              <fieldset disabled={busy} className="grid min-w-0 grid-cols-1 gap-2 sm:grid-cols-3">
                <select
                  aria-label="新增能源类型"
                  className={field}
                  value={newCar.energyType}
                  onChange={(e) => setNewCar({ ...newCar, energyType: e.target.value })}
                >
                  <option value="">选择能源类型</option>
                  <option value="ev">纯电</option>
                  <option value="ice">燃油</option>
                  <option value="hybrid">混动</option>
                </select>
                <select
                  aria-label="新增车身形式"
                  className={field}
                  value={newCar.bodyType}
                  onChange={(e) => setNewCar({ ...newCar, bodyType: e.target.value })}
                >
                  <option value="">选择车身形式</option>
                  <option value="sedan">轿车</option>
                  <option value="suv">SUV</option>
                  <option value="mpv">MPV</option>
                </select>
                <button
                  className={btn}
                  disabled={!newCar.energyType || !newCar.bodyType}
                  onClick={() => {
                    const value = blank(me, 'new_car');
                    value.item.payload.fields = newCar;
                    show(value);
                  }}
                >
                  开始填写
                </button>
              </fieldset>
            )}
          </section>
          {page.surveys && <SurveySummary board={page.surveys} admin={admin} select={selectSurvey} busy={busy} />}
          <section className={box}>
            <div className="flex flex-wrap items-center justify-between gap-2">
              <h2 className="text-lg font-bold">{filter === 'accepted' && admin ? '发布核对' :
                filter === 'frozen' ? '旧目录 · 只读稿件' : filter === 'writing' ? '草稿与待修改' :
                filter === 'review' ? '待审核稿件' : '协作列表'}</h2>
              <button className={btn} disabled={busy} onClick={() => list()}>
                刷新列表
              </button>
            </div>
            <div className="flex flex-wrap gap-x-4 border-b border-slate-300">
              {Object.entries(filters).filter(([key]) => !admin || !page.roundup || key === 'all' || key === 'mine').map(([f, label]) => (
                <button
                  key={f}
                  className="min-h-11 min-w-11 cursor-pointer border-b-2 border-transparent text-sm aria-pressed:border-blue-700 aria-pressed:font-bold aria-pressed:text-blue-800"
                  aria-pressed={filter === f}
                  disabled={busy}
                  onClick={() => list(0, f)}
                >
                  {label}
                </button>
              ))}
            </div>
            {filter === 'accepted' && <div className="mt-3 space-y-1 border-l-4 border-blue-700 bg-blue-50 p-3 text-sm">
              {admin && <>
                <strong>本页 {page.items.length} 份稿件，匹配历史回执 {receipts.length} 份</strong>
                {receipts.length > 0 && <p>其中 {receipts.filter(i => i.release?.outcome === 'listed').length} 份在登记时有收录。</p>}
                <p>查看普通车型修订是否上线，请打开原稿的「官网发布」。已核验车更正、含车型资料图的稿件和其他类型申请须单独复核。</p>
              </>}
              <p>「已采纳」表示本稿通过审核。已上线的稿件也可能没有匹配当前目录的回执。</p>
            </div>}
            {page.items.map((v) => (
              <div key={[v.id,v.rev,v.base,v.release?.outcome,v.release?.carId].join(':')} className="min-w-0 border-b border-slate-200 last:border-0">
              <button
                className="flex w-full cursor-pointer flex-wrap items-center justify-between gap-x-2 gap-y-1 py-3 text-left hover:bg-blue-50"
                disabled={busy}
                onClick={() => open(v.id)}
              >
                <div className="min-w-0 basis-full break-words sm:flex-1 sm:basis-52">
                  <strong>{v.title}</strong>
                  <p className="mt-1 text-xs text-slate-600">
                    {v.name} · {kinds[v.kind]} · <span className="whitespace-nowrap">{time(v.updated)}</span>{' '}
                    {v.author !== me.user.id && !admin && !['submitted','reviewing'].includes(v.status) ? ' · 只读' : ''}
                  </p>
                  {v.status === 'accepted' && v.release && matchesRelease(v)
                    ? <p className={'mt-1 text-sm font-semibold '+(v.release.outcome==='listed'?'text-green-800':'text-amber-900')}>{releaseText(v.release)}</p>
                    : admin && v.status === 'accepted' && v.base === teamBase &&
                    <p className="mt-1 text-sm font-semibold">{v.batch?.independent === false ? '请核对采纳记录' : publicationStep(v)}</p>}
                  {page.surveys && <SurveyBadges board={page.surveys} id={v.id} />}
                </div>
                <span className="text-sm font-bold text-blue-800">
                  {v.base !== teamBase
                    ? v.status === 'accepted' && !matchesRelease(v) ? '历史稿 · 未匹配回执' : '历史申请 · 只读'
                    : v.kind === 'report' && v.status === 'accepted'
                      ? '已接收'
                      : labels[v.status]}{' '}
                  ›
                </span>
              </button>
              {admin && filter === 'accepted' && v.status === 'accepted' &&
                <BatchLine item={v} load={() => readBatch(v)} />}
              </div>
            ))}
            {!page.items.length && (
              <p className="py-8 text-center text-sm text-slate-600">
                {busy ? '正在读取…' : filter === 'review' && !offset && page.roundup &&
                  page.roundup.submitted + page.roundup.reviewing === 0 ? '当前没有待审核稿件。' : '本页暂无符合条件的申请'}
              </p>
            )}
            {(offset > 0 || page.more) && (
              <div className="mt-3 flex flex-wrap items-center gap-2">
                <button className={btn} disabled={!offset || busy} onClick={() => list(offset - 40)}>
                  上一页
                </button>
                <span>第 {1 + offset / 40} 页</span>
                <button className={btn} disabled={!page.more || busy} onClick={() => list(offset + 40)}>
                  下一页
                </button>
              </div>
            )}
          </section>
        </>
      )}
    </div>
  );
}
