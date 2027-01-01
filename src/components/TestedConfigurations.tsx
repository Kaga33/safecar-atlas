import { useMemo, useRef, useState } from 'react';
import type { CarModel, CrashTestRecord, TestAgency } from '../types/car';
import { isOverseasAgency } from '../utils/carFilters';
import { agencyName } from '../utils/crashReportDisplay';
import { matchConfigurations, testedConfigurations } from '../utils/testedConfigurations';
import { ArrowRightIcon, CloseIcon, ResetIcon, SearchIcon } from './Icons';
import { OfficialLink, OverseasNotice } from './OverseasNotice';

const agencies: TestAgency[] = ['C-IASI', 'C-NCAP', 'IIHS', 'Euro-NCAP'];
const control = 'min-h-11 w-full min-w-0 rounded-[2px] border border-[var(--border-default)] bg-[var(--bg-canvas)] px-2 text-base focus:bg-white md:text-sm';
const action = 'inline-flex min-h-11 cursor-pointer items-center justify-center gap-1 px-2 text-sm font-semibold text-[var(--accent)] hover:underline';
const pageSize = 24;

export function TestedConfigurations({ cars, initialQuery, initialAgency = '', open, searchSeries }: {
  cars: CarModel[]; initialQuery: string; open: (car: CarModel, report: CrashTestRecord) => void;
  initialAgency?: TestAgency | '';
  searchSeries?: (query: string) => void;
}) {
  const input = useRef<HTMLInputElement>(null);
  const resetButton = useRef<HTMLButtonElement>(null);
  const [query, search] = useState(initialQuery);
  const [agency, select] = useState(initialAgency);
  const [year, choose] = useState('');
  const [limit, show] = useState(pageSize);
  const rows = useMemo(() => testedConfigurations(cars), [cars]);
  const years = useMemo(() => Array.from(new Set(rows.map(r => r.report.testYear))), [rows]);
  const matches = useMemo(() => matchConfigurations(rows, query, agency, year, cars), [rows, query, agency, year, cars]);
  const count = new Set(matches.map(r => r.car.id)).size;
  function reset() {
    search(''); select(''); choose(''); show(pageSize);
  }
  return <>
    <div className="space-y-2 border-b border-[var(--border-default)] bg-white px-4 pt-3 pb-2 sm:px-6">
      <div className="grid grid-cols-2 gap-2 sm:grid-cols-4">
        <div className="relative col-span-2 min-w-0">
          <SearchIcon className="pointer-events-none absolute top-3.5 left-3 h-4 w-4 text-[var(--text-muted)]" />
          <input ref={input} type="search" aria-label="搜索车型或送测配置" placeholder="车型、送测型号或配置名"
            className={control + ' pl-9 [&:not(:placeholder-shown)]:pr-11'} value={query}
            onChange={e => { search(e.target.value); show(pageSize); }} />
          {query && <button className={action + ' absolute top-0 right-0 min-w-11'} aria-label="清空送测关键词"
            onClick={() => { search(''); show(pageSize); input.current?.focus({ preventScroll: true }); }}><CloseIcon /></button>}
        </div>
        <select className={control} aria-label="测评机构" value={agency}
          onChange={e => { select(e.target.value as TestAgency | ''); show(pageSize); }}>
          <option value="">全部机构</option>
          {agencies.map(a => <option key={a} value={a}>{agencyName(a)}</option>)}
        </select>
        <select className={control} aria-label="报告发布年份" value={year}
          onChange={e => { choose(e.target.value); show(pageSize); }}>
          <option value="">发布年份</option>
          {years.map(y => <option key={y} value={y}>{y} 年发布</option>)}
        </select>
      </div>
      <div className="flex flex-wrap items-center justify-between gap-x-2">
        <strong role="status">{count} 台车 · {matches.length} 条送测记录</strong>
        <button ref={resetButton} className={action} onClick={reset}><ResetIcon />清空筛选</button>
      </div>
      <p className="text-xs leading-relaxed text-[var(--text-secondary)]">
        仅带入首页搜索词，其他筛选独立。按车名、送测型号或配置原文查找。发布年份与年款分开查询，同一报告可能涉及多种配置。
      </p>
    </div>
    <div className="px-4 py-4 sm:px-6 sm:py-5">
      {!matches.length && <div className="space-y-2 py-8 text-center">
        <p className="font-bold">未找到对应送测记录</p>
        <p className="text-[var(--text-secondary)]">{agency || year
          ? '请尝试清除机构或发布年份限制。当前条件未匹配，不代表该车型没有报告。'
          : '送测配置原文未匹配，不代表该车型没有报告。可只搜车名，或改查车系档案。'}</p>
        <div className="flex flex-wrap justify-center gap-x-2">
          {searchSeries && <button className={action} onClick={() => searchSeries(query)}>
            改查车系与版本<ArrowRightIcon />
          </button>}
          {!!rows.length && <button className={action} onClick={() => { reset(); resetButton.current?.focus(); }}>
            <ResetIcon />查看全部送测记录
          </button>}
        </div>
      </div>}
      <div className="grid grid-cols-1 items-start gap-4 md:grid-cols-2 min-[75rem]:grid-cols-3">
        {matches.slice(0, limit).map(({ car, title, report, index, matching, trims }) => (
          <article key={car.id + ':' + index} className="min-w-0 space-y-2 rounded-[4px] border border-[var(--border-default)] bg-white px-4 pt-3 pb-1">
            <h3 className="text-[17px] font-bold">{title}</h3>
            <p className="flex flex-wrap items-center gap-x-2 gap-y-1 text-xs text-[var(--text-secondary)]">
              <strong className="font-mono-num text-[var(--text-primary)]">{agencyName(report.agency)}</strong>
              <span>{report.testYear} 年发布</span><span>{report.protocolVersion}</span>
            </p>
            <div className="space-y-1 bg-[var(--bg-canvas)] p-2.5 text-[13px] leading-relaxed">
              <strong className="text-xs text-[var(--text-secondary)]">送测配置{trims.length > 1 && ' · 共 ' + trims.length + ' 项'}</strong>
              {trims.map((part, i) => <p key={i}>{matching.length !== trims.length && matching.includes(part)
                ? <mark className="bg-[var(--accent-soft)] font-semibold text-[var(--accent)]">{part.text}</mark>
                : part.text || '配置待核实'}</p>)}
            </div>
            {report.trimWarning && <p className="text-xs leading-relaxed text-[var(--text-secondary)]">{report.trimWarning}</p>}
            {isOverseasAgency(report.agency) ? <OverseasNotice test={report} car={car} /> :
              report.domesticDiffNote && <p className="text-xs leading-relaxed">{report.domesticDiffNote}</p>}
            <div className="flex flex-wrap items-center justify-between gap-x-1 border-t border-[var(--border-subtle)]">
              <OfficialLink test={report} />
              <button className={action} onClick={() => open(car, report)}>查看报告详情<ArrowRightIcon /></button>
            </div>
          </article>
        ))}
      </div>
      {limit < matches.length &&
        <button className={action + ' mt-4 w-full border border-[var(--border-default)] bg-white'}
          onClick={() => show(limit + pageSize)}>加载更多送测记录</button>}
    </div>
  </>;
}
