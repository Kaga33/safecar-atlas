import { useEffect, useRef, useState } from 'react';
import {
  BODY_LABELS,
  ENERGY_LABELS,
  type BodyType,
  type CarModel,
  type EnergyType,
  type FilterState,
  type FilterTagId,
  type PriceRangeId,
  type SortOption,
} from '../types/car';
import { countActiveFilters, PRICE_RANGES, PUBLIC_TAG_LABELS, REPORT_QUERY, type FilterGap } from '../utils/carFilters';
import { CORE_SCOPE, PARITY_SCOPE, VerificationGuide } from './ReadingGuide';
import {
  ArrowRightIcon,
  CheckIcon,
  ChevronDownIcon,
  CloseIcon,
  FilterIcon,
  ResetIcon,
  SearchIcon,
} from './Icons';

interface FilterBarProps {
  gaps: FilterGap[];
  onOpenDetail: (car: CarModel) => void;
  filters: FilterState;
  verifiedResultCount: number;
  resultCount: number;
  testedPriceCount?: number;
  reportResultCount: number;
  onChange: (next: FilterState) => void;
  onReset: () => void;
  onBrowseVersions?: () => void;
}

const ENERGY_OPTIONS: EnergyType[] = ['ice', 'hybrid', 'ev'];
const BODY_OPTIONS: BodyType[] = ['sedan', 'suv', 'mpv'];
const SAFETY_TAG_OPTIONS: FilterTagId[] = [
  'ciasi-core-all-g',
  'ciasi-all-g-plus',
  'safety-parity',
  'rear-pretensioner',
  'standard-curtain-airbag',
  'standard-center-airbag',
  'standard-aeb',
];

const SORT_OPTIONS: { value: SortOption; label: string }[] = [
  { value: 'default', label: '默认排序' },
  { value: 'price-asc', label: '指导价从低到高' },
  { value: 'price-desc', label: '指导价从高到低' },
  { value: 'verified-desc', label: '最新核验日期' },
];

function toggleItem<T>(list: T[], item: T): T[] {
  return list.includes(item) ? list.filter((i) => i !== item) : [...list, item];
}

export function FilterBar({
  filters,
  gaps,
  onOpenDetail,
  verifiedResultCount,
  resultCount,
  testedPriceCount = 0,
  reportResultCount,
  onChange,
  onReset,
  onBrowseVersions,
}: FilterBarProps) {
  const [mobileExpanded, setMobileExpanded] = useState(false);
  const [sortOpen, setSortOpen] = useState(false);
  const sortMenuRef = useRef<HTMLDivElement>(null);
  const activeCount = countActiveFilters(filters);
  const budget = PRICE_RANGES.find(range => range.id === filters.priceRange);
  const sortByPrice = filters.sortBy === 'price-asc' || filters.sortBy === 'price-desc';
  const counts = (
    <span role="status" className="flex flex-wrap gap-x-3 gap-y-0.5 tabular-nums text-xs leading-relaxed text-[var(--text-secondary)] xl:flex-col xl:items-end">
      <span className={activeCount ? 'whitespace-nowrap' : 'whitespace-nowrap lg:hidden'}>
        {activeCount ? '找到' : '共'} <strong className="text-[var(--text-primary)]">{resultCount}</strong> 台 · {reportResultCount} 台有碰撞报告
      </span>
      <span className="whitespace-nowrap">资料已核验 <strong className="text-[var(--text-primary)]">{verifiedResultCount}</strong> 台 · 待核验 {resultCount - verifiedResultCount} 台</span>
    </span>
  );

  const currentSortLabel =
    SORT_OPTIONS.find((opt) => opt.value === filters.sortBy)?.label ?? '默认排序';

  useEffect(() => {
    if (!sortOpen) return;
    const onKeyDown = (e: KeyboardEvent) => {
      if (e.key === 'Escape') setSortOpen(false);
    };
    const onPointerDown = (e: MouseEvent) => {
      if (sortMenuRef.current && !sortMenuRef.current.contains(e.target as Node)) {
        setSortOpen(false);
      }
    };
    document.addEventListener('keydown', onKeyDown);
    document.addEventListener('mousedown', onPointerDown);
    return () => {
      document.removeEventListener('keydown', onKeyDown);
      document.removeEventListener('mousedown', onPointerDown);
    };
  }, [sortOpen]);

  const chipClass = (active: boolean) =>
    `min-h-[44px] min-w-11 px-2.5 sm:px-3 py-1 rounded-[2px] text-xs font-medium transition-colors whitespace-nowrap cursor-pointer ${
      active
        ? 'bg-[var(--accent)] text-white'
        : 'bg-[var(--bg-subtle)] text-[var(--text-secondary)] hover:bg-[#E2E6EC] hover:text-[var(--text-primary)]'
    }`;

  return (
    <section
      aria-label="车型检索与筛选"
      className="bg-[var(--bg-surface)] border-b border-[var(--border-default)]"
    >
      <div className="max-w-[1360px] mx-auto px-4 sm:px-6 py-2.5 sm:py-3 space-y-2.5">
        {/* 第一行：搜索框 + 自定义排序菜单 + 移动端筛选开关 */}
        <div className="flex flex-col md:flex-row md:items-center gap-2">
          <div className="relative flex-1 min-w-0">
            <SearchIcon className="w-4 h-4 text-[var(--text-muted)] absolute left-3 top-1/2 -translate-y-1/2 pointer-events-none" />
            <input
              id="catalog-search"
              type="search"
              value={filters.query}
              onChange={(e) => onChange({ ...filters, query: e.target.value })}
              placeholder="搜车型、机构或安全配置关键词"
              aria-label="搜索车型或安全关键词"
              className="w-full h-11 pl-9 pr-11 placeholder-shown:pr-3 rounded-[2px] border border-[var(--border-default)] bg-[var(--bg-canvas)] focus:bg-[var(--bg-surface)] focus:border-[var(--accent)] text-base md:text-sm text-[var(--text-primary)] transition-colors"
            />
            {filters.query && (
              <button
                type="button"
                onClick={() => onChange({ ...filters, query: '' })}
                aria-label="清空搜索关键词"
                className="w-11 h-11 absolute right-0 top-1/2 -translate-y-1/2 inline-flex items-center justify-center text-[var(--text-muted)] hover:text-[var(--text-primary)] cursor-pointer"
              >
                <CloseIcon className="w-4 h-4" />
              </button>
            )}
          </div>

          <div className="flex items-center gap-2 shrink-0">
            <div className="relative min-w-0 flex-1 md:flex-initial" ref={sortMenuRef}>
              <button
                type="button"
                data-testid="sort-menu-button"
                aria-haspopup="listbox"
                aria-expanded={sortOpen}
                onClick={() => setSortOpen((v) => !v)}
                className="w-full md:w-auto h-11 px-3 max-[440px]:px-2 max-[440px]:gap-1 rounded-[2px] border border-[var(--border-default)] bg-[var(--bg-surface)] hover:border-[var(--border-strong)] text-sm font-medium text-[var(--text-primary)] inline-flex items-center justify-between gap-2.5 cursor-pointer transition-colors"
              >
                <span className="truncate"><span className="max-[440px]:hidden">排序：</span>{currentSortLabel}</span>
                <ChevronDownIcon
                  className={`w-4 h-4 text-[var(--text-muted)] shrink-0 transition-transform duration-150 ${
                    sortOpen ? 'rotate-180' : ''
                  }`}
                />
              </button>

              {sortOpen && (
                <ul
                  role="listbox"
                  aria-label="选择排序方式"
                  className="absolute left-0 md:left-auto md:right-0 top-[calc(100%+4px)] w-48 z-30 bg-[var(--bg-surface)] border border-[var(--border-default)] rounded-[4px] shadow-[0_10px_28px_rgba(17,20,24,0.14)] py-1"
                >
                  {SORT_OPTIONS.map((opt) => {
                    const selected = filters.sortBy === opt.value;
                    return (
                      <li key={opt.value} role="option" aria-selected={selected}>
                        <button
                          type="button"
                          onClick={() => {
                            onChange({ ...filters, sortBy: opt.value });
                            setSortOpen(false);
                          }}
                          className={`w-full min-h-[44px] min-w-11 px-3 py-2 text-left text-sm inline-flex items-center justify-between gap-2 cursor-pointer transition-colors ${
                            selected
                              ? 'bg-[var(--accent-soft)] text-[var(--accent)] font-semibold'
                              : 'text-[var(--text-primary)] hover:bg-[var(--bg-canvas)]'
                          }`}
                        >
                          <span>{opt.label}</span>
                          {selected && <CheckIcon className="w-4 h-4 shrink-0" />}
                        </button>
                      </li>
                    );
                  })}
                </ul>
              )}
            </div>

            {onBrowseVersions && (
              <button type="button" aria-haspopup="dialog" aria-label="查送测记录"
                className="inline-flex min-h-11 shrink-0 cursor-pointer items-center justify-center gap-1 rounded-[2px] border border-[var(--border-default)] px-2 text-sm font-semibold text-[var(--accent)] hover:bg-[var(--accent-soft)] sm:px-3"
                onClick={event => {
                  // WebKit doesn't focus a tapped button. Give the dialog a return target.
                  event.currentTarget.focus({ preventScroll: true });
                  setMobileExpanded(false);
                  onBrowseVersions();
                }}>
                <span className="max-[360px]:hidden">查送测记录</span><span className="min-[360px]:hidden">查送测</span>
                <ArrowRightIcon className="h-4 w-4 max-[400px]:hidden" />
              </button>
            )}
            <button
              type="button"
              data-testid="toggle-mobile-filters"
              onClick={() => setMobileExpanded((v) => !v)}
              aria-expanded={mobileExpanded}
              className={`md:hidden h-11 px-3.5 max-[360px]:px-2 rounded-[2px] border inline-flex items-center gap-1.5 text-sm font-medium shrink-0 cursor-pointer transition-colors ${
                mobileExpanded || activeCount > 0
                  ? 'border-[var(--accent)] bg-[var(--accent-soft)] text-[var(--accent)]'
                  : 'border-[var(--border-default)] bg-[var(--bg-surface)] text-[var(--text-primary)]'
              }`}
            >
              <FilterIcon className="w-4 h-4" />
              <span>筛选</span>
              {activeCount > 0 && (
                <span className="font-mono-num text-xs font-bold">
                  ({activeCount})
                </span>
              )}
            </button>
          </div>
        </div>

        {/* 多维快捷筛选区：统一左锚线对齐 */}
        <div className={`${mobileExpanded ? 'block' : 'hidden'} md:block space-y-2.5 pt-1`}>
          {/* 预算 + 能源 + 车身 */}
          <div className="flex flex-col md:flex-row md:flex-wrap md:items-center gap-2.5 md:gap-x-5">
            <div className="flex flex-col md:flex-row md:items-center gap-1.5">
              <span className="text-xs font-semibold text-[var(--text-muted)] shrink-0">
                预算
              </span>
              <div className="flex flex-wrap gap-1.5">
                {PRICE_RANGES.map((range) => (
                  <button
                    key={range.id}
                    type="button"
                    onClick={() =>
                      onChange({
                        ...filters,
                        priceRange: range.id as PriceRangeId,
                      })
                    }
                    aria-pressed={filters.priceRange === range.id}
                    className={chipClass(filters.priceRange === range.id)}
                  >
                    {range.label}
                  </button>
                ))}
              </div>
            </div>

            <div className="grid grid-cols-2 md:flex md:items-center gap-2.5 md:gap-5">
              <div className="flex flex-col md:flex-row md:items-center gap-1.5">
                <span className="text-xs font-semibold text-[var(--text-muted)] shrink-0">
                  能源
                </span>
                <div className="flex flex-wrap gap-1.5">
                  {ENERGY_OPTIONS.map((energy) => (
                    <button
                      key={energy}
                      type="button"
                      onClick={() =>
                        onChange({
                          ...filters,
                          energyTypes: toggleItem(filters.energyTypes, energy),
                        })
                      }
                      aria-pressed={filters.energyTypes.includes(energy)}
                      className={chipClass(filters.energyTypes.includes(energy))}
                    >
                      {ENERGY_LABELS[energy]}
                    </button>
                  ))}
                </div>
              </div>

              <div className="flex flex-col md:flex-row md:items-center gap-1.5">
                <span className="text-xs font-semibold text-[var(--text-muted)] shrink-0">
                  车身
                </span>
                <div className="flex flex-wrap gap-1.5">
                  {BODY_OPTIONS.map((body) => (
                    <button
                      key={body}
                      type="button"
                      onClick={() =>
                        onChange({
                          ...filters,
                          bodyTypes: toggleItem(filters.bodyTypes, body),
                        })
                      }
                      aria-pressed={filters.bodyTypes.includes(body)}
                      className={chipClass(filters.bodyTypes.includes(body))}
                    >
                      {BODY_LABELS[body]}
                    </button>
                  ))}
                </div>
              </div>
            </div>
          </div>

          {/* 客观硬核标签 + 命中计数与收起/重置 */}
          <div className="flex flex-col xl:flex-row xl:items-center justify-between gap-2 pt-2 border-t border-[var(--border-subtle)]">
            <div className="flex flex-col md:flex-row md:items-center gap-1.5">
              <span className="text-xs font-semibold text-[var(--text-muted)] shrink-0">
                安全配置与评级
              </span>
              <div className="flex flex-wrap gap-1.5">
                {SAFETY_TAG_OPTIONS.map((tag) => (
                  <button
                    key={tag}
                    type="button"
                    onClick={() =>
                      onChange({
                        ...filters,
                        safetyTags: toggleItem(filters.safetyTags, tag),
                      })
                    }
                    aria-pressed={filters.safetyTags.includes(tag)}
                    className={chipClass(filters.safetyTags.includes(tag))}
                  >
                    {PUBLIC_TAG_LABELS[tag]}
                  </button>
                ))}
              </div>
            </div>

            <div className="flex flex-wrap items-center justify-between gap-2 pt-1 md:pt-0 xl:shrink-0">
              <div className="flex items-center gap-2 sm:gap-3">
                {counts}
                <VerificationGuide />
              </div>
              <div className="flex items-center gap-2">
                {activeCount > 0 && (
                  <button
                    type="button"
                    onClick={onReset}
                    className="min-h-[44px] min-w-11 px-2.5 inline-flex items-center gap-1 text-xs font-medium text-[var(--accent)] hover:underline cursor-pointer"
                  >
                    <ResetIcon className="w-3.5 h-3.5" />
                    <span>重置</span>
                  </button>
                )}
                <button
                  type="button"
                  onClick={() => setMobileExpanded(false)}
                  className="md:hidden min-h-[44px] min-w-11 px-3 rounded-[2px] bg-[#111418] text-white text-xs font-medium cursor-pointer"
                >
                  查看结果（{resultCount} 台）
                </button>
              </div>
            </div>
          </div>
        </div>

        {/* 移动端收起状态下的精简状态条 */}
        {!mobileExpanded && (
          <div className="md:hidden flex items-center justify-between gap-1 text-xs pt-1 border-t border-[var(--border-subtle)]">
            <div className="flex items-center gap-2 sm:gap-3">
              {counts}
              <VerificationGuide />
            </div>
            {activeCount > 0 && (
              <button
                type="button"
                onClick={onReset}
                className="min-h-[44px] min-w-11 shrink-0 inline-flex items-center justify-center gap-1 text-xs font-medium text-[var(--accent)] cursor-pointer"
              >
                <ResetIcon className="w-3.5 h-3.5" />
                <span className="max-[370px]:sr-only">重置</span>
              </button>
            )}
          </div>
        )}
        <div className="text-xs leading-relaxed text-[var(--text-secondary)]">
          {!activeCount && <span className="block text-[13px] font-medium text-[var(--text-primary)] sm:mr-3 sm:inline">
            查碰撞成绩，核对你想买的版本与送测车的差异。
          </span>}
          {filters.sortBy === 'default' && <span>已核验资料优先，排序不代表跨机构安全排名。 </span>}
          {filters.query.trim() && <span>{filters.query.trim() === REPORT_QUERY
            ? '仅显示已收录碰撞报告的车型，成绩适用范围请核对送测版本。' : '检索含备注提及，请核对档案。'} </span>}
          {budget && budget.id !== 'all' && <span>预算 {budget.label}，按已收录指导价匹配。 </span>}
          {sortByPrice && <span>各组按已收录指导价的下限排序。 </span>}
          {testedPriceCount > 0 && (filters.priceRange !== 'all' || sortByPrice) && (
            <p>{testedPriceCount} 台仅收录送测车指导价，其他配置价格待核实。</p>
          )}
          {filters.safetyTags.length > 0 && (
            <p>按档案标签筛选 · {filters.safetyTags.map(t => PUBLIC_TAG_LABELS[t]).join('、')}，标签范围请查阅原注。</p>
          )}
          {filters.safetyTags.some(t => t.startsWith('ciasi-')) && <p>{CORE_SCOPE}</p>}
          {filters.safetyTags.includes('safety-parity') && <p>{PARITY_SCOPE}</p>}
          {gaps.length > 0 && <>
            <p className="font-semibold tabular-nums">
              <span className="hidden md:inline">当前符合 {resultCount} 台｜</span>另有 {gaps.length} 台因资料不足或范围待核实未计入
            </p>
            <details key={JSON.stringify(filters)}>
              <summary className="min-h-11 py-3 font-semibold text-[var(--accent)] cursor-pointer">
                查看资料不足车型
              </summary>
              <ul className="max-h-[45dvh] overflow-y-auto divide-y divide-[var(--border-subtle)]">
                {gaps.map(({ car, reasons }) => (
                  <li key={car.id} className="flex flex-wrap items-center gap-x-3 py-1">
                    <button type="button" className="min-h-11 min-w-11 text-left text-[var(--accent)] cursor-pointer"
                      onClick={() => onOpenDetail(car)}>{car.brand} {car.model}</button>
                    <span>{reasons.join('、')}</span>
                  </li>
                ))}
              </ul>
            </details>
          </>}
        </div>
      </div>
    </section>
  );
}
