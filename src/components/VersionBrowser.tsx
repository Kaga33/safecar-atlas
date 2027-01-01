import { useEffect, useLayoutEffect, useMemo, useRef, useState } from 'react';
import { loadPublicVersions, publicManifest, type PublicVersions } from '../utils/publicVersions';
import type { VersionNavigation } from '../utils/versionNavigation';
import type { CarModel, CrashTestRecord } from '../types/car';
import { CarSummary } from './CarCard';
import { VersionDialog } from './VersionDialog';
import type { Power, VersionMapping, Series } from '../workbench/versionContract';
import {
  type Candidate, type DirectoryRow, type Version, powerNames, priceNames, sameVersion, titleOf,
  matchVersions, versionDirectory,
} from '../utils/versionRelease';
import { officialReport } from '../utils/fieldEvidence';
import { getPrimaryCrashTest, isOverseasAgency } from '../utils/carFilters';
import { agencyName } from '../utils/crashReportDisplay';
import { ArrowRightIcon, CheckIcon, CloseIcon, CompareIcon, FilterIcon, ResetIcon, SearchIcon } from './Icons';
import { CarSilhouette, RecordOutline } from './CarSilhouette';
import { carTitle } from '../workbench/carDirectory';
import { OverseasNotice } from './OverseasNotice';
import { VersionIdentity, identityFields } from './VersionIdentity';
import { TestedConfigurations } from './TestedConfigurations';
import { initialReportFilters } from '../utils/testedConfigurations';

const empty: VersionMapping[] = [];
const action = 'inline-flex min-h-11 min-w-11 cursor-pointer items-center justify-center gap-1 px-2 text-sm font-semibold text-[var(--accent)] hover:underline disabled:opacity-40';
const primary = 'min-h-11 cursor-pointer rounded-[2px] bg-[var(--accent)] px-3 font-semibold text-white disabled:opacity-50';

function Price({ candidate, v }: { candidate?: Candidate; v: Version }) {
  if (!candidate?.price || !sameVersion(candidate, v)) return null;
  return <dl className="space-y-1">
    {Object.entries(candidate.price).map(([field, value]) => <div key={field} className="flex flex-wrap justify-between gap-x-1">
      <dt className="text-xs">{priceNames[field as keyof typeof priceNames]}</dt>
      <dd className="font-mono-num text-[15px] font-bold">{value ? value + ' 万' : '待补充'}</dd>
    </div>)}
  </dl>;
}

function RecordImage({ car, eager }: { car: CarModel; eager: boolean }) {
  const test = getPrimaryCrashTest(car);
  return <CarSilhouette compact eager={eager} car={car} agency={test?.agency} testYear={test?.testYear} />;
}

function History({ series, byId }: { series: Series; byId: Map<string, CarModel> }) {
  const reports = series.reports;
  if (!reports.length) return <p className="flex min-h-11 items-center text-xs text-[var(--text-secondary)]">暂未收录历史报告</p>;
  return <details>
    <summary className="min-h-11 cursor-pointer py-3 text-[13px] font-semibold">
      原车历史报告（{reports.length}）<span className="text-xs font-normal text-[var(--text-secondary)]">
        {Array.from(new Set(reports.map(({ report }) => agencyName(report.agency)))).join(' / ')}
      </span>
    </summary>
    <p className="pb-2 text-xs">仅对应原车型送测配置，不能外推到其他年款或市场。</p>
    {reports.map(({ report, carId }, index) => {
      const car = byId.get(carId)!;
      return <div key={index} className="space-y-1 border-t border-[var(--border-subtle)] py-2 text-xs leading-relaxed">
        <strong>{agencyName(report.agency)} · {report.testYear} 发布 · {report.protocolVersion}</strong>
        <p>送测配置 · {report.testedTrim}</p>
        {report.trimWarning && <p>{report.trimWarning}</p>}
        {isOverseasAgency(report.agency) ? <OverseasNotice test={report} car={car} /> :
          report.domesticDiffNote && <p>{report.domesticDiffNote}</p>}
        <p className="text-[var(--text-muted)]">原车型 · {carTitle(car)} · {car.code}</p>
        {officialReport(report) && <a className={action} target="_blank" rel="noreferrer" href={report.reportUrl!}>查看官方报告</a>}
      </div>;
    })}
  </details>;
}

type Detail = (car: CarModel, report?: CrashTestRecord) => void;

function VersionSwitch({ rows, selected, archive, choose }: {
  rows: DirectoryRow[]; selected: Version; archive: boolean; choose: (row: DirectoryRow | null) => void;
}) {
  const name = titleOf(rows[0].series);
  const option = 'min-h-[52px] min-w-0 cursor-pointer px-1 py-1 text-center text-xs text-[var(--text-secondary)] hover:bg-[var(--bg-canvas)] aria-pressed:bg-[var(--accent-soft)] aria-pressed:text-[var(--accent)] aria-pressed:shadow-[inset_0_-3px_0_var(--accent)] focus-visible:-outline-offset-2';
  const labels = rows.map(({ v }) => identityFields(v));
  return <div role="group" aria-label={name + ' · 切换版本'}
    className="grid grid-flow-col auto-cols-fr divide-x divide-[var(--border-default)] border-b border-[var(--border-default)]">
    <button type="button" className={option} aria-pressed={archive} onClick={() => choose(null)}>
      <strong className="block text-[13px]">原车档案</strong>未分版本
    </button>
    {rows.length <= 2 ? rows.map((row, i) => {
      const field = labels[i];
      const similar = labels.find((f, j) => i !== j && field.动力 === f.动力 && field.年款 === f.年款);
      return <button key={row.v.versionId} type="button" className={option}
        aria-label={Object.values(field).join(' ')} aria-pressed={!archive && sameVersion(selected, row.v)}
        onClick={() => choose(row)}>
        <strong className="block text-[13px]">{field.动力}</strong>
        {field.年款}{similar && ' · ' + (similar.配置 === field.配置 ? field.代际 : field.配置)}
      </button>;
    }) : <select aria-label={name + ' · 选择登记版本'} className={'col-span-2 min-w-0 cursor-pointer truncate px-2 text-base font-semibold md:text-sm ' +
      (archive ? 'text-[var(--text-secondary)]' : 'bg-[var(--accent-soft)] text-[var(--accent)]')}
      value={archive ? '' : selected.versionId} onChange={event => choose(rows.find(r => r.v.versionId === event.target.value) ?? null)}>
      <option disabled value="">选择版本（{rows.length}）</option>
      {rows.map(({ v }, i) => <option key={v.versionId} value={v.versionId}>
        {[labels[i].年款, labels[i].动力, v.trim, v.generation !== 'unknown' && labels[i].代际].filter(Boolean).join(' · ')}
      </option>)}
    </select>}
  </div>;
}

function SeriesCard({ rows, byId, candidate, compare, toggle, onDetail, startWithArchive, unavailable, eager }: {
  unavailable: boolean; eager: boolean;
  rows: DirectoryRow[]; byId: Map<string, CarModel>; candidate?: Candidate;
  compare: DirectoryRow[]; toggle: (row: DirectoryRow) => void; onDetail?: Detail; startWithArchive: boolean;
}) {
  const { series } = rows[0];
  const legacy = !rows[0].v.sourceIds.length;
  const target = candidate && rows.find(row => sameVersion(candidate, row.v));
  const [picked, pick] = useState((target ?? rows[0]).v.versionId);
  const [archive, showArchive] = useState(legacy || (!target && startWithArchive));
  const row = rows.find(r => r.v.versionId === picked) ?? rows[0];
  const { v } = row;
  const car = byId.get(v.carId)!;
  const chosen = (!archive || legacy) && compare.some(x => sameVersion(x.v, v));
  const oneCar = series.versions.every(version => version.carId === car.id);
  const current = candidate && sameVersion(candidate, v) ? candidate : undefined;
  return <article data-scope={archive ? 'archive' : 'version'}
    className={'min-w-0 overflow-hidden rounded-[4px] border-t-[3px] bg-[var(--bg-surface)] transition-shadow duration-150 ' +
      (chosen ? 'border-[var(--accent)] shadow-[0_0_0_2px_var(--accent)]' :
        'border-[var(--text-primary)] shadow-[0_1px_3px_rgba(17,20,24,0.08),0_0_0_1px_var(--border-default)]')}>
    {archive ? <RecordImage key={'image-' + car.id} car={car} eager={eager} /> :
      <div className="engineering-grid-bg flex h-[128px] flex-col items-center justify-between border-b border-[var(--border-subtle)] px-3.5 py-2 text-xs text-[var(--text-secondary)]">
        <div className="flex w-full justify-between gap-2"><strong>国内版本</strong><span>外观待核实</span></div>
        {oneCar && <RecordOutline bodyType={car.bodyType} silhouette={car.silhouette} />}
        <span>{oneCar ? '原车型轮廓示意' : '暂无该版本图片'}</span>
      </div>}
    {legacy ? <p className="border-b border-[var(--border-subtle)] px-3.5 py-2 text-xs text-[var(--text-secondary)]">
      原车档案 · {unavailable ? '版本资料暂不可用' : '尚未登记独立版本'}
    </p> : <VersionSwitch rows={rows} selected={v} archive={archive} choose={next => {
      if (next) pick(next.v.versionId);
      showArchive(!next);
    }} />}
    <span className="sr-only" aria-live="polite">{archive ? '原车档案 · ' + carTitle(car) : Object.values(identityFields(v)).join(' ')}</span>
    {archive ? <CarSummary key={'summary-' + car.id} car={car} title={carTitle(car)}
      energy={car.energyType === 'hybrid' ? '混动 · 细类待核实' : undefined} onOpenDetail={onDetail} /> :
      <div className="space-y-3 p-3.5 sm:p-4">
        <h3 className="text-[17px] font-bold">{titleOf(series)}</h3>
        <VersionIdentity version={v} neutral />
        {current && <div className="space-y-2 border-l-[3px] border-[var(--accent)] bg-[var(--consensus-reliable-bg)] p-3 text-[13px]">
          <strong>单版本候选资料 · 未发布</strong>
          <Price candidate={current} v={v} />
          {current.keywords && <p>关键词 · {current.keywords.join('、')}</p>}
        </div>}
        <dl className="divide-y divide-[var(--border-subtle)] border-y border-[var(--border-subtle)]">
          {[...(!current?.price ? ['价格'] : []), '碰撞成绩', '安全配置'].map(label =>
            <div className="flex justify-between py-2.5" key={label}>
              <dt>{label}</dt><dd className="text-[var(--text-muted)]">待核实</dd>
            </div>)}
        </dl>
        <p className="text-[13px] leading-relaxed text-[var(--text-secondary)]">原车档案中的价格、实测结果和安全配置仅对应原记录。</p>
        <div className="flex flex-wrap gap-1">
          {v.sourceIds.map((url, i) => <a key={i} className={action} href={url} target="_blank" rel="noreferrer">
            版本依据{v.sourceIds.length > 1 && ' ' + (i + 1)} ↗
          </a>)}
        </div>
      </div>}
    <div className="border-t border-[var(--border-subtle)] px-3.5 sm:px-4">
      <div className="flex flex-wrap items-center justify-between gap-1 py-2">
        {(!archive || legacy) && <button className="inline-flex min-h-11 cursor-pointer items-center gap-1.5 rounded-[2px] bg-[var(--bg-subtle)] px-3 font-medium aria-pressed:bg-[var(--accent)] aria-pressed:text-white disabled:opacity-45"
          aria-pressed={chosen} disabled={!chosen && compare.length >= 3} onClick={() => toggle(row)}>
          {chosen ? <CheckIcon /> : <CompareIcon />}{chosen ? '移出对比' : '加入对比'}
        </button>}
        {archive && !legacy && <button className={action} onClick={() => showArchive(false)}>返回登记版本</button>}
        {onDetail && <button className={action} onClick={() => onDetail(car)}>查看原车型详情<ArrowRightIcon /></button>}
      </div>
      <History series={series} byId={byId} />
    </div>
  </article>;
}

function Comparison({ compare, candidate, remove }: {
  compare: DirectoryRow[]; candidate?: Candidate; remove: (row: DirectoryRow) => void;
}) {
  const scroller = useRef<HTMLDivElement>(null);
  const [atEnd, setEnd] = useState(false);
  const rows = compare.map(({ v, series }) => ({
    title: titleOf(series), fields: identityFields(v), v,
  }));
  const three = compare.length === 3;
  const cell = 'border-b border-r border-[var(--border-default)] p-2 text-left sm:p-4';
  const label = cell + ' sticky left-0 bg-[var(--bg-subtle)] text-xs font-semibold text-[var(--text-secondary)]';
  return <div role="region" aria-label="版本对比内容" tabIndex={0}
    className="min-h-0 overflow-y-auto overscroll-contain p-3 sm:p-5">
    <p className="mb-2 text-[13px] text-[var(--text-secondary)]">仅对照版本资料。原车型的碰撞成绩、硬件和核验结果不适用于其他版本。</p>
    {three && <div className="flex items-center justify-between sm:hidden">
      <span className="text-xs">左右滑动查看 3 条记录</span>
      <button className={action} onClick={() => {
        const node = scroller.current!;
        node.scrollTo({ left: atEnd ? 0 : node.scrollWidth, behavior: matchMedia('(prefers-reduced-motion: reduce)').matches ? 'instant' : 'smooth' });
      }}>{atEnd ? '← 回到第 1 列' : '查看第 3 列 →'}</button>
    </div>}
    <div key={compare.length} className="overflow-x-auto border-l border-t border-[var(--border-default)]" ref={scroller}
      onScroll={e => setEnd(e.currentTarget.scrollLeft > 20)}>
      <table className={'w-full table-fixed border-separate border-spacing-0 bg-[var(--bg-surface)] ' + (three ? 'max-sm:w-[calc(150%-36px)]' : '')}>
        <thead><tr>
          <th className={label + ' w-[72px] sm:w-32'}>车系</th>
          {rows.map(({ title, v }) => <th key={v.carId + ':' + v.versionId} className={cell + ' align-top text-[15px]'}>
            {title}<span className="mt-1 block text-xs font-normal text-[var(--text-secondary)]">
              {candidate && sameVersion(candidate, v) ? '本机候选 · 未发布' : v.sourceIds.length ? '登记版本' : '原车型记录'}
            </span>
          </th>)}
        </tr></thead>
        <tbody>
          {(Object.keys(rows[0].fields) as (keyof typeof rows[0]['fields'])[]).map(field =>
            <tr key={field}><th scope="row" className={label}>{field}</th>
              {rows.map(({ fields, v }) => <td key={v.carId + ':' + v.versionId} className={cell}>{fields[field]}</td>)}
            </tr>)}
          {rows.some(({ v }) => v.sourceIds.length) && ['碰撞成绩', '安全配置'].map(field =>
            <tr key={field}><th scope="row" className={label}>{field}</th>
              {rows.map(({ v }) => <td key={v.carId + ':' + v.versionId} className={cell}>
                {v.sourceIds.length ? '待核实' : '见原车档案'}
              </td>)}
            </tr>)}
          {candidate?.price && rows.some(({ v }) => sameVersion(candidate, v)) &&
            <tr><th scope="row" className={label}>候选价格</th>
              {rows.map(({ v }) => <td key={v.carId + ':' + v.versionId} className={cell}>
                {sameVersion(candidate, v) ? <Price candidate={candidate} v={v} /> : '—'}
              </td>)}
            </tr>}
          <tr><th className={label} scope="row">操作</th>
            {compare.map(row => <td className={cell} key={row.v.carId + ':' + row.v.versionId}>
              <button className={action} onClick={() => remove(row)}>移出对比</button>
            </td>)}
          </tr>
        </tbody>
      </table>
    </div>
  </div>;
}

type BrowserProps = { cars: CarModel[]; navigation: VersionNavigation; onDetail?: Detail; initialQuery?: string };

// A query session owns its snapshot. A back/forward traversal preserves the same rows.
export function PublicVersionBrowser(props: BrowserProps) {
  const [snapshot, setSnapshot] = useState<PublicVersions | undefined>(
    publicManifest ? { status: 'loading' } : undefined);
  const pending = snapshot?.status === 'loading' && props.navigation.page !== 'closed';
  useEffect(() => {
    if (!publicManifest || !pending) return;
    const controller = new AbortController();
    void loadPublicVersions(props.cars, publicManifest, controller.signal).then(result => {
      if (!controller.signal.aborted) setSnapshot(result);
    });
    return () => controller.abort();
  }, [pending, props.cars]);
  return <VersionBrowser {...props} snapshot={snapshot} />;
}

type Source = { snapshot?: PublicVersions; mappings?: never; candidate?: never }
  | { snapshot?: never; mappings: VersionMapping[]; candidate?: Candidate };

export default function VersionBrowser({ cars, mappings = empty, candidate, navigation, onDetail, snapshot, initialQuery = '' }:
  BrowserProps & Source) {
  const preview = candidate !== undefined || mappings !== empty;
  const canSearchTests = !preview && !!onDetail;
  const seriesTab = useRef<HTMLButtonElement>(null);
  const seriesInput = useRef<HTMLInputElement>(null);
  const reportsTab = useRef<HTMLButtonElement>(null);
  const list = useRef<HTMLDivElement>(null);
  const returnButton = useRef<HTMLButtonElement>(null);
  const previous = useRef<HTMLElement | null>(null);
  const position = useRef(0);
  const [query, setQuery] = useState(canSearchTests ? initialQuery : '');
  const [powers, select] = useState<Power[]>([]);
  const [compare, setCompare] = useState<DirectoryRow[]>([]);
  const [limit, setLimit] = useState(24);
  // Delay the full archive cards until first use, then keep each tab's edits.
  const [seriesVisited, visitSeries] = useState(!canSearchTests);
  const [testing, showTests] = useState(canSearchTests);
  const [testSeed, setTestSeed] = useState(() => ({
    ...initialReportFilters(canSearchTests ? initialQuery : ''), revision: 0,
  }));
  const { page, enter, back } = navigation;
  const showCompare = page === 'compare' && compare.length >= 2;
  const title = showCompare ? '版本对比' : testing ? '查送测记录' : '按版本查找';
  const visible = page === 'list' || showCompare;
  const loading = snapshot?.status === 'loading';
  const unavailable = snapshot?.status === 'unavailable';
  const directory = useMemo(() => !seriesVisited || loading ? [] : snapshot?.status === 'ready' ?
    snapshot.directory : versionDirectory(cars, mappings), [seriesVisited, cars, mappings, snapshot, loading]);
  const [focusCandidate, setFocusCandidate] = useState(!!candidate);
  const [expanded, setExpanded] = useState(false);
  const byId = useMemo(() => new Map(cars.map(car => [car.id, car])), [cars]);
  const scope = useMemo(() => !focusCandidate || !candidate ? directory :
    directory.filter(({ rows }) => rows.some(({ v }) => sameVersion(candidate, v))), [directory, focusCandidate, candidate]);
  const results = useMemo(() => matchVersions(scope, powers, query, candidate), [scope, powers, query, candidate]);
  // A forward traversal can revisit a comparison after a row was removed.
  useEffect(() => {
    if (page === 'compare' && !showCompare) back();
  }, [page, showCompare, back]);
  useLayoutEffect(() => {
    if (!visible) {
      // Back can leave the list without visiting a detail or comparison.
      // Capture it before VersionDialog closes the native dialog.
      if (list.current?.clientHeight) position.current = list.current.scrollTop;
      return;
    }
    const frame = requestAnimationFrame(() => {
      if (showCompare) {
        returnButton.current?.focus({ preventScroll: true });
        return;
      }
      const target = previous.current;
      if (target?.isConnected && !target.matches(':disabled')) target.focus({ preventScroll: true });
      else if (target) returnButton.current?.focus({ preventScroll: true });
      if (list.current) list.current.scrollTop = position.current;
    });
    return () => cancelAnimationFrame(frame);
  }, [visible, showCompare]);

  function rememberList() {
    position.current = list.current?.scrollTop ?? 0;
    previous.current = document.activeElement instanceof HTMLElement ? document.activeElement : null;
  }
  function toggle(row: DirectoryRow) {
    setCompare(old => old.some(x => sameVersion(x.v, row.v)) ? old.filter(x => !sameVersion(x.v, row.v)) :
      old.length >= 3 ? old : [...old, row]);
  }
  function reset() {
    setQuery(''); select([]); setLimit(24); setFocusCandidate(false);
  }
  function switchMode(tests: boolean, carryQuery?: string) {
    if (testing === tests) return;
    if (!tests) visitSeries(true);
    // Only an explicit cross-search replaces the other tab's filters.
    if (carryQuery !== undefined) {
      if (tests) setTestSeed({ query: carryQuery, agency: '', revision: testSeed.revision + 1 });
      else {
        setQuery(carryQuery); select([]); setLimit(24);
      }
    }
    if (list.current) list.current.scrollTop = 0;
    position.current = 0;
    previous.current = null;
    (tests ? reportsTab : seriesTab).current?.focus({ preventScroll: true });
    showTests(tests);
  }
  return <VersionDialog label={title} visible={visible} back={back}
    className="m-auto h-dvh max-h-dvh w-full max-w-[1360px] overflow-hidden bg-[var(--bg-canvas)] text-[var(--text-primary)] backdrop:bg-black/40 min-[87rem]:h-[94dvh] min-[87rem]:rounded">
    <div className="flex h-full flex-col pt-[env(safe-area-inset-top)] pb-[env(safe-area-inset-bottom)] text-sm tabular-nums [overflow-wrap:anywhere]">
      <header className="flex shrink-0 items-center justify-between gap-2 border-b border-[var(--border-default)] bg-[var(--bg-surface)] pl-4 sm:pl-6">
        <h2 className="flex flex-wrap items-center gap-x-3 text-base font-bold">{title}
          {preview && <span className="rounded-[2px] bg-[var(--accent-soft)] px-2 py-1 text-xs text-[var(--accent)]">本机预览 · 未发布</span>}</h2>
        <button ref={returnButton} type="button" className={action} onClick={() => back()} aria-label={showCompare ? '返回版本列表' : '关闭版本查询'}>
          {showCompare ? '返回' : <CloseIcon className="h-5 w-5" />}</button>
      </header>
      {showCompare && <Comparison compare={compare} candidate={candidate} remove={row => {
        returnButton.current?.focus({ preventScroll: true });
        toggle(row);
        if (compare.length === 2) back();
      }} />}
      {/* Contain absolutely positioned screen-reader labels within the scrolling list. */}
      <div ref={list} hidden={showCompare} role="region" aria-label="版本查询内容" tabIndex={0}
        className="relative min-h-0 flex-1 overflow-y-auto overscroll-contain">
        {canSearchTests && <div role="group" aria-label="查找范围"
          className="flex border-b border-[var(--border-default)] bg-white px-4 sm:px-6">
          {[true, false].map(tests => <button key={String(tests)} ref={tests ? reportsTab : seriesTab}
            className="min-h-11 flex-1 cursor-pointer px-3 font-semibold text-[var(--text-secondary)] aria-pressed:text-[var(--accent)] aria-pressed:shadow-[inset_0_-3px_0_var(--accent)] sm:flex-initial"
            aria-pressed={testing === tests} onClick={() => switchMode(tests)}>{tests ? '送测配置' : '车系与版本'}</button>)}
        </div>}
        {canSearchTests && <div hidden={!testing}>
          <TestedConfigurations key={testSeed.revision} cars={cars} initialQuery={testSeed.query} initialAgency={testSeed.agency}
            searchSeries={term => switchMode(false, term)}
            open={(car, report) => { rememberList(); onDetail(car, report); }} />
        </div>}
        {!testing && loading && <p role="status" className="p-4">正在核对版本资料…</p>}
        {!testing && unavailable && <p role="status" className="border-b border-[var(--border-default)] bg-white px-4 py-2 text-[13px]">
          版本资料暂不可用，仍可查原车档案。关闭后重新打开可重试。
        </p>}
        <div hidden={testing || loading} className="border-b border-[var(--border-default)] bg-[var(--bg-surface)] px-4 pt-3 sm:px-6">
          <div className="flex items-center gap-2">
            <div className="relative min-w-0 flex-1">
              <SearchIcon className="pointer-events-none absolute top-3.5 left-3 h-4 w-4 text-[var(--text-muted)]" />
              <input className="h-11 w-full [&:not(:placeholder-shown)]:pr-11 rounded-[2px] border border-[var(--border-default)] bg-[var(--bg-canvas)] pr-3 pl-9 text-base focus:bg-white md:text-sm"
                ref={seriesInput} aria-label="搜索车系或配置" type="search" placeholder="车系、年款或配置" value={query}
                onChange={e => { setQuery(e.target.value); setFocusCandidate(false); setLimit(24); }} />
              {query && <button className={action + ' absolute top-0 right-0'} aria-label="清空搜索关键词"
                onClick={() => { setQuery(''); setLimit(24); seriesInput.current?.focus({ preventScroll: true }); }}><CloseIcon /></button>}
            </div>
            <button type="button" className="inline-flex min-h-11 items-center gap-1 rounded-[2px] border border-[var(--border-default)] px-2 aria-expanded:bg-[var(--accent-soft)] md:hidden"
              aria-expanded={expanded} onClick={() => setExpanded(!expanded)}><FilterIcon />动力{!!powers.length && <span className="text-xs font-bold">{powers.length}</span>}</button>
          </div>
          <div className={(expanded ? 'block' : 'hidden') + ' mt-2.5 md:flex md:flex-wrap md:items-center md:gap-3'}>
            <div className="grid grid-cols-3 gap-1.5 md:flex md:flex-wrap md:items-center">
              <span className="hidden text-xs font-semibold text-[var(--text-muted)] md:inline">动力 · 多选</span>
              {(Object.keys(powerNames) as Power[]).map(power => <button key={power} aria-pressed={powers.includes(power)}
                className="min-h-11 cursor-pointer rounded-[2px] bg-[var(--bg-subtle)] px-1 text-xs font-medium text-[var(--text-secondary)] aria-pressed:bg-[var(--accent)] aria-pressed:text-white md:px-3"
                onClick={() => { select(powers.includes(power) ? powers.filter(p => p !== power) : [...powers, power]); setLimit(24); }}>
                {powerNames[power]}
              </button>)}
            </div>
            <p className="py-2 text-xs text-[var(--text-secondary)]">混动细类不明或动力资料有出入时，选「待核实」。</p>
            <button className={primary + ' w-full md:hidden'} onClick={() => setExpanded(false)}>查看结果（{results.length}）</button>
          </div>
          <div className="flex items-center justify-between gap-x-2 py-1">
            <div className="flex min-w-0 flex-col text-xs sm:flex-row sm:items-center sm:gap-x-3">
              <strong role="status" className="text-sm">{results.length} 个车系 · {results.reduce((n, r) => n + r.rows.length, 0)} 条记录</strong>
              <span className="text-[var(--text-secondary)]">{unavailable ? '仅显示原车档案' : focusCandidate ? '当前候选所在车系' : '年款仅匹配已登记版本'}</span>
            </div>
            <button className={action + ' shrink-0'} onClick={reset}><ResetIcon />清空筛选</button>
          </div>
          {!!powers.length && !expanded && <p className="pb-2 text-xs text-[var(--accent)] md:hidden">{powers.map(p => powerNames[p]).join(' · ')}</p>}
        </div>
        <div hidden={testing || loading} className="px-4 py-4 sm:px-6 sm:py-5">
          {!results.length && <div className="space-y-2 py-8 text-center">
            <p className="font-bold">暂无符合条件的版本记录</p>
            <p className="text-[var(--text-secondary)]">{unavailable ?
              '暂不能按登记年款查询，请尝试品牌或原车型名称。' : '年款需单独登记，原车名或报告中的年份不会用于匹配。'}</p>
            {canSearchTests && <button className={action} onClick={() => switchMode(true, query)}>改查送测配置<ArrowRightIcon /></button>}
          </div>}
          <div className="grid grid-cols-1 items-start gap-4 md:grid-cols-2 min-[75rem]:grid-cols-3">
            {results.slice(0, limit).map(({ series, rows }, index) =>
              <SeriesCard key={JSON.stringify([series.id, ...rows.map(({ v }) => [v.carId, v.versionId]), !!powers.length || !!query.trim()])}
                eager={canSearchTests && !testing && page === 'list' && index === 0}
                unavailable={unavailable} rows={rows} byId={byId} candidate={candidate} compare={compare} toggle={toggle}
                startWithArchive={!!onDetail && !candidate && !powers.length && !query.trim()}
                onDetail={onDetail && ((car, report) => { rememberList(); onDetail(car, report); })} />
            )}
          </div>
          {limit < results.length && <button className={action + ' mt-4 w-full border border-[var(--border-default)] bg-white'}
            onClick={() => setLimit(limit + 24)}>加载更多车系</button>}
        </div>
      </div>
      {!testing && !showCompare && !!compare.length && <footer className="animate-slide-up flex shrink-0 flex-wrap items-center justify-between gap-x-3 gap-y-1 border-t border-[var(--border-default)] bg-[var(--bg-surface)] px-3 py-2">
        <ol aria-label="已选对比记录" className="max-h-20 w-full overflow-y-auto text-xs leading-5 text-[var(--text-secondary)] md:min-w-0 md:flex-1">
          {compare.map(({ series, v }, i) => {
            const fields = identityFields(v);
            return <li key={v.carId + ':' + v.versionId}>
              <strong>{i + 1}. {titleOf(series)}</strong> · {v.sourceIds.length
                ? [fields.年款, fields.动力, v.trim, v.generation !== 'unknown' && fields.代际].filter(Boolean).join(' · ') : '原车档案'}
            </li>;
          })}
        </ol>
        <button className={action} onClick={() => {
          returnButton.current?.focus({ preventScroll: true });
          setCompare([]);
        }}>清空对比</button>
        <button className={primary + ' inline-flex items-center gap-1'}
          disabled={compare.length < 2} onClick={() => { rememberList(); enter('compare'); }}>
          <CompareIcon />版本对比（{compare.length}/3）
        </button>
      </footer>}
    </div>
  </VersionDialog>;
}
