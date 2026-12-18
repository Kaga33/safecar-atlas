import { useEffect, useRef, useState, type MutableRefObject } from 'react';
import { CarPicker } from './CarPicker';
import { CarDraftEditor } from './CarDraftEditor';
import { carTitle } from '../carDirectory';
import { powerNames } from '../../utils/versionRelease';
import type { Power } from '../versionContract';
import { formatBeijingTime, formatDiffValueZh, formatFieldPathZh } from '../zhLabels';
import {
  catalog,
  editable,
  fieldsFor,
  labels,
  materialize,
  original,
  teamBase,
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
  sourceUrl: '版本来源链接',
  power: '动力',
  trim: '配置名称',
  modelYear: '年款',
  generation: '代际',
};
const actions: Record<Action, string> = {
  save: '保存草稿',
  submit: '提交人工审核',
  withdraw: '撤回修改',
  cancel: '撤销草稿',
  start: '开始审核',
  return: '退回修改',
  accept: '确认采纳',
  reject: '不采纳',
  archive: '关闭已停用成员的草稿',
};
const time = (t: number) => formatBeijingTime(new Date(t * 1000).toISOString(), { includeLabel: false });
type Detail = { item: Entry; history: Revision[] };
type Page = { items: Card[]; more: boolean };
type Desk = { me: Identity; api: RequestTeam; dirty: MutableRefObject<boolean> };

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

function Editor({
  detail,
  me,
  dirty,
  busy,
  change,
  back,
  refresh,
}: Pick<Desk, 'me' | 'dirty'> & {
  detail: Detail;
  busy: boolean;
  back: () => void;
  refresh: () => void;
  change: (action: Action, options?: object) => void;
}) {
  const { item, history } = detail;
  const { kind, target, rev, status, payload } = item;
  const report = kind === 'report';
  const version = kind === 'version';
  const base = original(kind, target);
  const admin = me.user.role === 'admin';
  const mine = me.user.id === item.author;
  const edit = mine && editable(status);
  const [car, setCar] = useState(() =>
    !report && !version ? materialize(kind, target, payload.fields) : base,
  );
  const [title, setTitle] = useState(payload.title);
  const [note, setNote] = useState(payload.note);
  const [agency, setAgency] = useState(String(payload.fields.agency ?? 'C-IASI'));
  const [reportUrl, setUrl] = useState(String(payload.fields.reportUrl ?? ''));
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
  const [changed, setChanged] = useState(false);
  function touch() {
    dirty.current = true;
    setChanged(true);
  }
  const fields: Payload['fields'] = report
    ? { agency, reportUrl }
    : version
      ? {
          modelYear: year ? Number(year) : 'unknown',
          generation: generation ? Number(generation) : 'unknown',
          power,
          trim: trim.trim() || null,
          sourceUrl,
        }
      : fieldsFor(kind, car);
  const paths = Object.keys(fields);
  const before = (key: string) => (kind === 'edit_car' ? formatDiffValueZh(valueAt(base, key), key) : '—');
  const label = (key: string) => specialLabels[key] ?? formatFieldPathZh(key);
  function display(key: string) {
    const value = fields[key];
    if (version) {
      if (key === 'power') return powerNames[value as Power];
      if (key === 'modelYear' || key === 'generation')
        return value === 'unknown' ? '待核实' : key === 'modelYear' ? value + ' 款' : '第 ' + value + ' 代';
      if (key === 'trim') return trim || '待核实';
    }
    return formatDiffValueZh(value, key);
  }
  const save = () => {
    const draft: Payload = { title, note, fields };
    change('save', { payload: draft });
  };
  const reviewing = admin && status === 'reviewing';
  const heading = car.brand && car.model ? carTitle(car) : '新增车型';
  const statusText = report && status === 'accepted' ? '已接收 · 待专项核实' : labels[status];
  return (
    <div className="space-y-3">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <button className={btn} onClick={back} disabled={busy}>
          ← 协作列表
        </button>
        {rev > 0 && (
          <button className={btn} onClick={refresh} disabled={busy}>
            刷新进度
          </button>
        )}
      </div>
      <div className={box + ' space-y-2 break-words'}>
        <div className="flex flex-wrap justify-between gap-2">
          <h2 className="text-lg font-bold">
            {heading} · {kinds[kind]}
          </h2>
          <span className="font-semibold text-blue-800">{statusText}</span>
        </div>
        <p className="text-sm text-slate-600">
          {rev ? item.name + ' · 第 ' + rev + ' 次修订 · ' + time(item.updated) : me.user.name + ' · 尚未保存'}
          {!mine && !admin ? ' · 同事的申请，仅可查看' : ''}
        </p>
        {item.reason && (
          <p className="border-l-4 border-amber-500 bg-amber-50 p-3">审核意见　{item.reason}</p>
        )}
        {mine && status === 'submitted' && (
          <p className="text-sm">站长开审前可以撤回修改，开审后将锁定本次提交。</p>
        )}
        {status === 'accepted' && (
          <p className="text-sm">
            {report
              ? '仅记录线索，不生成成绩或署名。'
              : '采纳记录归属 ' + item.name + '。本次仅记录建议，不更改主站或公开署名。'}
          </p>
        )}
        {!edit && (
          <div className="space-y-1 border-t border-slate-200 pt-2">
            <strong>{title}</strong>
            <p className="whitespace-pre-wrap text-sm">依据摘要　{note || '未填写'}</p>
          </div>
        )}
      </div>

      <fieldset disabled={busy} className="min-w-0 space-y-3">
        {(report || version) && edit && (
          <section className={box + ' grid gap-3 text-sm'}>
            <p>
              {report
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
            {report ? (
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
                    maxLength={4}
                    className={field}
                    onChange={(e) => {
                      touch();
                      setYear(e.target.value.replace(/\D/g, ''));
                    }}
                  />
                </label>
                <label>
                  代际
                  <input
                    inputMode="numeric"
                    placeholder="第几代"
                    value={generation}
                    maxLength={4}
                    className={field}
                    onChange={(e) => {
                      touch();
                      setGeneration(e.target.value.replace(/\D/g, ''));
                    }}
                  />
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
              依据摘要
              <textarea
                value={note}
                className={field}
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
            team={{ originalLinkCount: base.referenceLinks.length }}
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
              setCar(v);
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
            onSubmitForReview={() => change('submit')}
          />
        )}
        {!version && base.crashTests.length > 0 && (
          <details className={box}>
            <summary className="cursor-pointer py-2 font-semibold">
              原车历史报告（{base.crashTests.length}）· 只读
            </summary>
            {base.crashTests.map((r, i) => (
              <p className="py-1 text-sm" key={i}>
                {r.agency} · {r.testYear} · {r.testedTrim}
              </p>
            ))}
          </details>
        )}
        <section className={box}>
          <h3 className="font-bold">
            {report ? '报告线索' : '变更对照'} · {paths.length} 项{changed ? '（尚未保存）' : ''}
          </h3>
          {!paths.length && <p className="py-2 text-sm text-slate-600">还没有修改车型资料。</p>}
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
              <div className="grid gap-2 whitespace-pre-wrap break-all sm:grid-cols-2">
                <p className="bg-slate-50 p-2 text-slate-600">原资料　{before(key)}</p>
                <p className="bg-blue-50 p-2 text-blue-900">建议值　{display(key)}</p>
              </div>
            </div>
          ))}
        </section>
        {reviewing && (
          <section className={box + ' space-y-3'}>
            <p className="text-sm">请逐项核对来源与适用范围。仅整份采纳，有不确定项请退回修改。</p>
            <label>
              审核意见
              <textarea
                className={field}
                value={reason}
                maxLength={500}
                onChange={(e) => {
                  dirty.current = true;
                  setReason(e.target.value);
                }}
              />
            </label>
            <div className="flex flex-wrap gap-2">
              <button
                className={primary}
                disabled={!reason.trim() || checked.length !== paths.length}
                onClick={() => change('accept', { reason, checked })}
              >
                {report ? '接收线索' : '确认采纳'}
              </button>
              <button className={btn} disabled={!reason.trim()} onClick={() => change('return', { reason })}>
                退回修改
              </button>
              <button className={btn} disabled={!reason.trim()} onClick={() => change('reject', { reason })}>
                不采纳
              </button>
            </div>
          </section>
        )}
        <div className="flex flex-wrap gap-2">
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
          {admin && status === 'submitted' && (
            <button className={primary} onClick={() => change('start')}>
              开始审核
            </button>
          )}
          {mine && status === 'submitted' && (
            <button className={btn} onClick={() => change('withdraw')}>
              撤回修改
            </button>
          )}
          {edit && (
            <>
              <button className={primary} onClick={save} disabled={!!rev && !changed}>
                {rev ? '保存修改' : '保存为草稿'}
              </button>
              {rev > 0 && (
                <>
                  <button className={btn} disabled={changed} onClick={() => change('submit')}>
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
        </div>
      </fieldset>
      {history.length > 0 && (
        <details className={box}>
          <summary className="cursor-pointer py-2 font-bold">协作记录</summary>
          {history.map((h) => (
            <p className="break-all border-t border-slate-200 py-2 text-sm" key={h.rev}>
              {time(h.updated)} · {h.name} · {actions[h.action]} {h.reason}
            </p>
          ))}
        </details>
      )}
    </div>
  );
}

export function TeamDesk({ api, me, dirty }: Desk) {
  const [page, setPage] = useState<Page>({ items: [], more: false });
  const [offset, setOffset] = useState(0);
  const [detail, setDetail] = useState<Detail>();
  const [instance, setInstance] = useState(0);
  const [error, setError] = useState('');
  const [busy, setBusy] = useState(false);
  const [notice, setNotice] = useState('');
  const [filter, setFilter] = useState('all');
  const [adding, setAdding] = useState(false);
  const [energy, setEnergy] = useState('');
  const [body, setBody] = useState('');
  const last = useRef({ data: '', operation: '' });
  const admin = me.user.role === 'admin';
  const allowLeave = () => !dirty.current || confirm('放弃未保存的输入？');
  const loading = useRef(false);
  async function run(fn: () => Promise<void>) {
    if (loading.current) return;
    loading.current = true;
    setBusy(true);
    setError('');
    setNotice('');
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
    if (!allowLeave()) return;
    void run(async () => {
      const rows = await api<Page>('drafts?offset=' + start + '&filter=' + selected);
      setFilter(selected);
      setPage(rows);
      setOffset(start);
      setDetail(undefined);
      dirty.current = false;
      window.scrollTo(0, 0);
    });
  }
  useEffect(() => {
    list();
  }, []);
  function show(next: Detail, msg = '') {
    setInstance((key) => key + 1);
    dirty.current = false;
    setDetail(next);
    setAdding(false);
    setError('');
    setNotice(msg);
    window.scrollTo(0, 0);
  }
  function open(id: string) {
    if (allowLeave())
      void run(async () => {
        const value = await api<Detail>('drafts?id=' + id);
        if (value.item.base !== teamBase) throw Error('原目录已更新，旧申请暂停编辑和审核');
        show(value);
      });
  }
  function change(action: Action, options: object = {}) {
    if (!detail) return;
    const { id, rev, kind, target } = detail.item;
    const body = { action, id, rev, base: teamBase, ...(rev ? {} : { kind, target }), ...options };
    const data = JSON.stringify(body);
    if (last.current.data !== data) last.current = { data, operation: crypto.randomUUID() };
    void run(async () => {
      const value = await api<Detail>('drafts', { ...body, operation: last.current.operation });
      show(value, action === 'save' ? '草稿已保存' : '进度已更新');
    });
  }
  return (
    <div className="space-y-3" aria-busy={busy}>
      {error && (
        <p role="alert" className="border-l-4 border-red-600 bg-red-50 p-3 text-red-900">
          {error}
        </p>
      )}
      {notice && (
        <p role="status" className="bg-green-50 p-3 text-green-900">
          {notice}
        </p>
      )}
      {detail ? (
        <Editor
          key={instance}
          {...{ detail, me, dirty, busy, change }}
          back={() => list()}
          refresh={() => open(detail.item.id)}
        />
      ) : (
        <>
          <section className={box + ' space-y-3'}>
            <h2 className="text-xl font-bold">{admin ? '审核工作台' : '提交资料'}</h2>
            <p className="text-sm text-slate-600">
              {admin
                ? '开审后作者不能撤回。采纳前请逐项核对，所有决定仅保留在工作台。'
                : '团队可查看草稿，只有作者能修改。开审前可撤回。请只填写可公开的资料。'}
            </p>
            {!admin && (
              <fieldset disabled={busy} className="grid min-w-0 grid-cols-2 gap-2 md:grid-cols-4">
                <CarPicker
                  cars={catalog}
                  label="选择车型修订"
                  onPick={(id) => show(blank(me, 'edit_car', id))}
                />
                <CarPicker
                  cars={catalog}
                  label="申请国内版本"
                  onPick={(id) => show(blank(me, 'version', id))}
                />
                <CarPicker
                  cars={catalog}
                  label="提交碰撞线索"
                  onPick={(id) => show(blank(me, 'report', id))}
                />
                <button className={primary} onClick={() => setAdding(!adding)}>
                  {adding ? '取消新增' : '新增车型'}
                </button>
              </fieldset>
            )}
            {adding && (
              <div className="grid grid-cols-1 gap-2 sm:grid-cols-3">
                <select
                  aria-label="新增能源类型"
                  className={field}
                  value={energy}
                  onChange={(e) => setEnergy(e.target.value)}
                >
                  <option value="">选择能源类型</option>
                  <option value="ev">纯电</option>
                  <option value="ice">燃油</option>
                  <option value="hybrid">混动</option>
                </select>
                <select
                  aria-label="新增车身形式"
                  className={field}
                  value={body}
                  onChange={(e) => setBody(e.target.value)}
                >
                  <option value="">选择车身形式</option>
                  <option value="sedan">轿车</option>
                  <option value="suv">SUV</option>
                  <option value="mpv">MPV</option>
                </select>
                <button
                  className={btn}
                  disabled={!energy || !body || busy}
                  onClick={() => {
                    const value = blank(me, 'new_car');
                    value.item.payload.fields = { energyType: energy, bodyType: body };
                    setEnergy('');
                    setBody('');
                    show(value);
                  }}
                >
                  开始填写
                </button>
              </div>
            )}
          </section>
          <section className={box}>
            <div className="flex flex-wrap items-center justify-between gap-2">
              <h2 className="text-lg font-bold">协作列表</h2>
              <button className={btn} disabled={busy} onClick={() => list()}>
                刷新列表
              </button>
            </div>
            <div className="flex flex-wrap gap-x-4 border-b border-slate-300">
              {Object.entries(filters).map(([f, label]) => (
                <button
                  key={f}
                  className="min-h-11 cursor-pointer border-b-2 border-transparent text-sm aria-pressed:border-blue-700 aria-pressed:font-bold aria-pressed:text-blue-800"
                  aria-pressed={filter === f}
                  disabled={busy}
                  onClick={() => list(0, f)}
                >
                  {label}
                </button>
              ))}
            </div>
            {page.items.map((v) => (
              <button
                key={v.id}
                className="flex w-full cursor-pointer flex-wrap items-center justify-between gap-2 border-b border-slate-200 py-4 text-left hover:bg-blue-50"
                disabled={busy}
                onClick={() => open(v.id)}
              >
                <div className="min-w-0 flex-1 basis-52 break-all">
                  <strong>{v.title}</strong>
                  <p className="mt-1 text-xs text-slate-600">
                    {v.name} · {kinds[v.kind]} · {time(v.updated)}{' '}
                    {v.author !== me.user.id && !admin ? ' · 只读' : ''}
                  </p>
                </div>
                <span className="text-sm font-bold text-blue-800">
                  {v.base !== teamBase
                    ? '基线已更新'
                    : v.kind === 'report' && v.status === 'accepted'
                      ? '已接收'
                      : labels[v.status]}{' '}
                  ›
                </span>
              </button>
            ))}
            {!page.items.length && (
              <p className="py-8 text-center text-sm text-slate-600">
                {busy ? '正在读取…' : '本页暂无符合条件的申请'}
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
