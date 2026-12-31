import { Fragment, Suspense, lazy, useCallback, useEffect, useMemo, useRef, useState } from 'react';
import catalog, { sharedPhotos } from 'virtual:active-catalog';
import type { PublicDates } from './config/publicDates';
import type { CarModel, CrashTestRecord, FilterState } from './types/car';
import { countActiveFilters, DEFAULT_FILTERS, filterAndSortCars, getFilterGaps, isVerifiedCar } from './utils/carFilters';
import { isTestedPrice } from './utils/hardwareDisplay';
import {
  buildRelativeUrl,
  loadSavedCompareIds,
  parseUrlState,
  pruneCatalogUrl,
  saveCompareIds,
  writeUrlState,
} from './utils/urlState';
import { useVersionNavigation } from './utils/versionNavigation';
import { HeaderBar } from './components/HeaderBar';
import { FilterBar } from './components/FilterBar';
import { CarCard } from './components/CarCard';
import { CarDetailDrawer } from './components/CarDetailDrawer';
import { FeedbackContact } from './components/FeedbackContact';
import { CompareDock } from './components/CompareDock';
import { CompareModal } from './components/CompareModal';
import { VersionBrowserEntry } from './components/VersionBrowserEntry';
import { ResetIcon } from './components/Icons';
import { WORKBENCH_ENABLED, isWorkbenchRoute } from './workbench/workbenchSwitch';

declare const __ATLAS_UPDATE_DATES__: PublicDates;

const LazyWorkbenchApp = WORKBENCH_ENABLED ? lazy(() => import('./workbench/WorkbenchApp')) : null;

const validCarIds = new Set(catalog.cars.map((c) => c.id));
const carMap = new Map(catalog.cars.map((c) => [c.id, c]));
const totalVerifiedCount = catalog.cars.filter(isVerifiedCar).length;
const PAGE_SIZE = 24;

export function App({ initialQuery = '' }: { initialQuery?: string }) {
  const [workbenchOpen, setWorkbenchOpen] = useState(
    () => WORKBENCH_ENABLED && isWorkbenchRoute(),
  );
  const beforeWorkbenchTraverse = useRef<(() => boolean) | null>(null);
  const [initialUrl] = useState(() => parseUrlState(validCarIds));
  const [filters, setFilters] = useState<FilterState>(() => ({ ...DEFAULT_FILTERS, query: initialQuery }));
  const [initialReport, setInitialReport] = useState<CrashTestRecord>();
  const versionReport = useRef<{ session: number; car: CarModel; report: CrashTestRecord } | null>(null);
  const [detailCar, setDetailCar] = useState<CarModel | null>(() =>
    initialUrl.carId ? carMap.get(initialUrl.carId) ?? null : null,
  );
  const [compareIds, setCompareIds] = useState<string[]>(() =>
    initialUrl.compareIds.length > 0
      ? initialUrl.compareIds
      : loadSavedCompareIds(validCarIds),
  );
  const [compareModalOpen, setCompareModalOpen] = useState(initialUrl.compareOpen);
  const [verifiedVisibleCount, setVerifiedVisibleCount] = useState(PAGE_SIZE);
  const [unverifiedVisibleCount, setUnverifiedVisibleCount] = useState(0);
  const hasPushedOverlayRef = useRef(false);
  const closingOverlay = useRef<number | undefined>(undefined);
  const cancelClose = useCallback(() => {
    window.clearTimeout(closingOverlay.current);
    closingOverlay.current = undefined;
  }, []);

  useEffect(() => pruneCatalogUrl(validCarIds), []);
  useEffect(() => cancelClose, [cancelClose]);

  // 筛选条件或排序变更时重置分页窗口并重新折叠待核验车型
  useEffect(() => {
    setVerifiedVisibleCount(PAGE_SIZE);
    setUnverifiedVisibleCount(0);
  }, [filters]);

  // 持久化已选对比车型，刷新页面不丢失
  useEffect(() => {
    saveCompareIds(compareIds);
  }, [compareIds]);

  // 监听浏览器 / 微信内置浏览器返回键，优先关闭浮层而不直接退出页面
  const onTraverse = useCallback(() => {
    cancelClose();
    if (WORKBENCH_ENABLED) {
      // Check before unmounting the editor. Separate window listeners can
      // run in registration order even with a capture listener on window.
      if (beforeWorkbenchTraverse.current?.() === false) return;
      setWorkbenchOpen(isWorkbenchRoute());
    }
    const next = parseUrlState(validCarIds);
    pruneCatalogUrl(validCarIds);
    hasPushedOverlayRef.current = false;
    const car = next.carId ? carMap.get(next.carId) ?? null : null;
    const marker = window.history.state?.atlasVersions;
    const saved = versionReport.current;
    setInitialReport(saved && saved.car === car && marker?.page === 'detail' && marker.session === saved.session
      ? saved.report : undefined);
    setDetailCar(car);
    if (next.compareIds.length >= 2 && next.compareOpen) {
      setCompareIds(next.compareIds);
      setCompareModalOpen(true);
    } else {
      setCompareModalOpen(false);
    }
  }, [cancelClose]);
  const versions = useVersionNavigation({ onTraverse });

  const gaps = useMemo(() => getFilterGaps(catalog.cars, filters), [filters]);
  const filteredCars = useMemo(
    () => filterAndSortCars(catalog.cars, filters),
    [filters],
  );
  const keywordOnly = useMemo(() => {
    if (filteredCars.length || !filters.query.trim() || countActiveFilters(filters) < 2) return null;
    const next = { ...DEFAULT_FILTERS, query: filters.query, sortBy: filters.sortBy };
    const count = filterAndSortCars(catalog.cars, next).length;
    return count ? { next, count } : null;
  }, [filters, filteredCars.length]);

  const verifiedFiltered = useMemo(
    () => filteredCars.filter(isVerifiedCar),
    [filteredCars],
  );
  const unverifiedFiltered = useMemo(
    () => filteredCars.filter((car) => !isVerifiedCar(car)),
    [filteredCars],
  );

  const visibleVerifiedCars = useMemo(
    () => verifiedFiltered.slice(0, verifiedVisibleCount),
    [verifiedFiltered, verifiedVisibleCount],
  );
  const visibleUnverifiedCars = useMemo(
    () => unverifiedFiltered.slice(0, unverifiedVisibleCount),
    [unverifiedFiltered, unverifiedVisibleCount],
  );

  const remainingVerifiedCount = Math.max(
    0,
    verifiedFiltered.length - visibleVerifiedCars.length,
  );
  const remainingUnverifiedCount = Math.max(
    0,
    unverifiedFiltered.length - visibleUnverifiedCars.length,
  );
  const hasAnyVisible =
    visibleVerifiedCars.length > 0 || visibleUnverifiedCars.length > 0;

  const selectedCars = useMemo(
    () =>
      compareIds
        .map((id) => carMap.get(id))
        .filter((c): c is CarModel => Boolean(c)),
    [compareIds],
  );

  const handleOpenDetail = (car: CarModel, report?: CrashTestRecord) => {
    const url = { carId: car.id, compareIds, compareOpen: false };
    if (versions.page === 'list') {
      if (!versions.enter('detail', buildRelativeUrl(url))) return;
      // Back/forward restores the selected sample in this version session. Shared URLs stay car-only.
      versionReport.current = report ? { session: versions.session, car, report } : null;
    } else {
      hasPushedOverlayRef.current = writeUrlState(url, 'push');
    }
    setInitialReport(report);
    setDetailCar(car);
  };

  const closeOverlay = () => {
    if (closingOverlay.current !== undefined) return;
    const closeLocally = () => {
      hasPushedOverlayRef.current = false;
      setDetailCar(null);
      setCompareModalOpen(false);
      writeUrlState({ carId: null, compareIds, compareOpen: false }, 'replace');
    };
    if (!hasPushedOverlayRef.current) return closeLocally();
    // As in version navigation, a host may reject or ignore back(). Try only once.
    const from = window.location.href;
    closingOverlay.current = window.setTimeout(() => {
      closingOverlay.current = undefined;
      if (window.location.href === from) closeLocally();
    }, 900);
    try {
      window.history.back();
    } catch {
      cancelClose();
      closeLocally();
    }
  };

  const handleCloseDetail = () => {
    if (versions.page === 'detail') versions.back(() => setDetailCar(null));
    else closeOverlay();
  };

  const handleOpenCompareModal = () => {
    if (selectedCars.length < 2) return;
    setCompareModalOpen(true);
    hasPushedOverlayRef.current = writeUrlState({ carId: null, compareIds, compareOpen: true }, 'push');
  };

  const handleToggleCompare = (id: string) => {
    if (compareIds.includes(id)) {
      const next = compareIds.filter((item) => item !== id);
      setCompareIds(next);
      if (compareModalOpen) {
        cancelClose();
        if (next.length < 2) {
          setCompareModalOpen(false);
          hasPushedOverlayRef.current = false;
          writeUrlState({ carId: null, compareIds: next, compareOpen: false }, 'replace');
        } else {
          writeUrlState({ carId: null, compareIds: next, compareOpen: true }, 'replace');
        }
      }
      return;
    }
    if (compareIds.length >= 3) return;
    setCompareIds([...compareIds, id]);
  };

  const handleResetFilters = () => setFilters(DEFAULT_FILTERS);

  const handleOpenWorkbench = () => {
    if (!WORKBENCH_ENABLED) return;
    window.history.pushState(null, '', '/workbench');
    setWorkbenchOpen(true);
  };

  const handleCloseWorkbench = () => {
    window.history.pushState(null, '', '/');
    setWorkbenchOpen(false);
  };

  if (LazyWorkbenchApp && workbenchOpen) {
    return (
      <Suspense
        fallback={
          <div className="min-h-screen flex items-center justify-center bg-[var(--bg-canvas)] text-sm text-[var(--text-secondary)]">
            正在加载协作编辑与人工审核工作台…
          </div>
        }
      >
        <LazyWorkbenchApp onBackToCatalog={handleCloseWorkbench} beforeTraverse={beforeWorkbenchTraverse} />
      </Suspense>
    );
  }

  return (
    <div id="top" className="min-h-screen flex flex-col bg-[var(--bg-canvas)] text-[var(--text-primary)]">
      <HeaderBar
        verifiedCount={totalVerifiedCount}
        totalCount={catalog.cars.length}
        dates={__ATLAS_UPDATE_DATES__}
        onOpenWorkbench={WORKBENCH_ENABLED ? handleOpenWorkbench : undefined}
      />

      <FilterBar
        gaps={gaps}
        onOpenDetail={handleOpenDetail}
        filters={filters}
        verifiedResultCount={verifiedFiltered.length}
        resultCount={filteredCars.length}
        testedPriceCount={filteredCars.filter(car => isTestedPrice(car.price)).length}
        totalCount={catalog.cars.length}
        onChange={setFilters}
        onReset={handleResetFilters}
        onBrowseVersions={versions.open}
      />
      {versions.session !== 0 && <VersionBrowserEntry key={versions.session}
        cars={catalog.cars} navigation={versions} onDetail={handleOpenDetail} />}

      <main
        className={`flex-1 max-w-[1360px] w-full mx-auto px-4 sm:px-6 pt-4 sm:pt-5 ${
          selectedCars.length > 0 ? 'pb-40 sm:pb-28' : 'pb-10'
        }`}
      >
        {hasAnyVisible ? (
          <>
            {visibleVerifiedCars.length > 0 && (
              <div className="grid grid-cols-1 md:grid-cols-2 min-[75rem]:grid-cols-3 gap-4">
                {visibleVerifiedCars.map((car) => (
                  <Fragment key={car.id}>
                    <CarCard
                      car={car}
                      isCompared={compareIds.includes(car.id)}
                      compareFull={compareIds.length >= 3}
                      onToggleCompare={handleToggleCompare}
                      onOpenDetail={handleOpenDetail}
                    />
                  </Fragment>
                ))}
              </div>
            )}

            {visibleUnverifiedCars.length > 0 && (
              <>
                <div
                  data-testid="unverified-divider"
                  className={`${
                    visibleVerifiedCars.length > 0 ? 'mt-6' : ''
                  } mb-4 bg-[var(--bg-surface)] border border-[var(--border-default)] border-l-[3px] border-l-[var(--untested-bar)] rounded-[2px] px-4 py-3 flex flex-col sm:flex-row sm:items-center justify-between gap-2`}
                >
                  <div className="text-xs leading-relaxed text-[var(--text-secondary)]">
                    <strong className="text-[var(--text-primary)] mr-1.5">
                      以下车型资料待核验（已展开 {visibleUnverifiedCars.length} / {unverifiedFiltered.length} 台）
                    </strong>
                    <span>
                      已有的碰撞成绩只适用于报告列明的版本。国内最低配、安全带和年款差异仍需人工复核。
                    </span>
                  </div>
                  <button
                    type="button"
                    onClick={() => setUnverifiedVisibleCount(0)}
                    className="min-h-[44px] px-3 rounded-[2px] border border-[var(--border-default)] bg-[var(--bg-canvas)] hover:border-[var(--border-strong)] text-xs font-medium text-[var(--text-primary)] shrink-0 cursor-pointer transition-colors"
                  >
                    收起待核验
                  </button>
                </div>

                <div className="grid grid-cols-1 md:grid-cols-2 min-[75rem]:grid-cols-3 gap-4">
                  {visibleUnverifiedCars.map((car) => (
                    <Fragment key={car.id}>
                      <CarCard
                        car={car}
                        isCompared={compareIds.includes(car.id)}
                        compareFull={compareIds.length >= 3}
                        onToggleCompare={handleToggleCompare}
                        onOpenDetail={handleOpenDetail}
                      />
                    </Fragment>
                  ))}
                </div>
              </>
            )}

            {(remainingVerifiedCount > 0 || unverifiedFiltered.length > 0 || visibleVerifiedCars.length > PAGE_SIZE) && (
              <div className="bg-[var(--bg-surface)] border border-[var(--border-default)] rounded-[2px] mt-5 px-4 py-3 flex flex-col sm:flex-row items-center justify-between gap-3">
                <span className="font-mono-num text-xs text-[var(--text-secondary)] text-center sm:text-left">
                  {remainingVerifiedCount > 0 ? (
                    <>
                      资料已核验 · 已显示 <strong className="text-[var(--text-primary)]">{visibleVerifiedCars.length}</strong> /{' '}
                      {verifiedFiltered.length} 台
                      {unverifiedFiltered.length > 0 && ` · 另有 ${unverifiedFiltered.length} 台待核验车型已折叠`}
                    </>
                  ) : unverifiedVisibleCount === 0 && unverifiedFiltered.length > 0 ? (
                    <>
                      已核验车型共 <strong className="text-[var(--text-primary)]">{verifiedFiltered.length}</strong> 台 · 另有{' '}
                      <strong className="text-[var(--text-primary)]">{unverifiedFiltered.length}</strong> 台待核验车型已折叠
                    </>
                  ) : (
                    <>
                      资料已核验 <strong className="text-[var(--text-primary)]">{visibleVerifiedCars.length}</strong> 台 · 待核验车型已展开{' '}
                      <strong className="text-[var(--text-primary)]">{visibleUnverifiedCars.length}</strong> /{' '}
                      {unverifiedFiltered.length} 台
                    </>
                  )}
                </span>

                <div className="flex flex-wrap items-center justify-center gap-2 w-full sm:w-auto">
                  {remainingVerifiedCount > 0 ? (
                    <>
                      <button
                        type="button"
                        data-testid="load-more-cars"
                        onClick={() => setVerifiedVisibleCount((n) => n + PAGE_SIZE)}
                        className="flex-1 sm:flex-initial min-h-[44px] px-4 rounded-[2px] bg-[#111418] hover:bg-[#272D35] text-white text-sm font-medium cursor-pointer transition-colors"
                      >
                        加载更多已核验（剩余 {remainingVerifiedCount} 台）
                      </button>
                      <button
                        type="button"
                        data-testid="show-all-cars"
                        onClick={() => setVerifiedVisibleCount(verifiedFiltered.length)}
                        className="min-h-[44px] px-3.5 rounded-[2px] border border-[var(--border-default)] bg-[var(--bg-surface)] hover:border-[var(--border-strong)] text-sm font-medium text-[var(--text-primary)] cursor-pointer transition-colors"
                      >
                        展开全部已核验
                      </button>
                    </>
                  ) : unverifiedFiltered.length > 0 && unverifiedVisibleCount === 0 ? (
                    <>
                      <button
                        type="button"
                        data-testid="load-more-cars"
                        onClick={() => setUnverifiedVisibleCount(PAGE_SIZE)}
                        className="flex-1 sm:flex-initial min-h-[44px] px-4 rounded-[2px] bg-[#111418] hover:bg-[#272D35] text-white text-sm font-medium cursor-pointer transition-colors"
                      >
                        加载待核验车型（+{Math.min(PAGE_SIZE, unverifiedFiltered.length)} 台）
                      </button>
                      <button
                        type="button"
                        data-testid="show-all-cars"
                        onClick={() => setUnverifiedVisibleCount(unverifiedFiltered.length)}
                        className="min-h-[44px] px-3.5 rounded-[2px] border border-[var(--border-default)] bg-[var(--bg-surface)] hover:border-[var(--border-strong)] text-sm font-medium text-[var(--text-primary)] cursor-pointer transition-colors"
                      >
                        展开全部待核验
                      </button>
                    </>
                  ) : remainingUnverifiedCount > 0 ? (
                    <>
                      <button
                        type="button"
                        data-testid="load-more-cars"
                        onClick={() => setUnverifiedVisibleCount((n) => n + PAGE_SIZE)}
                        className="flex-1 sm:flex-initial min-h-[44px] px-4 rounded-[2px] bg-[#111418] hover:bg-[#272D35] text-white text-sm font-medium cursor-pointer transition-colors"
                      >
                        加载更多待核验（剩余 {remainingUnverifiedCount} 台）
                      </button>
                      <button
                        type="button"
                        data-testid="show-all-cars"
                        onClick={() => setUnverifiedVisibleCount(unverifiedFiltered.length)}
                        className="min-h-[44px] px-3.5 rounded-[2px] border border-[var(--border-default)] bg-[var(--bg-surface)] hover:border-[var(--border-strong)] text-sm font-medium text-[var(--text-primary)] cursor-pointer transition-colors"
                      >
                        展开全部
                      </button>
                      <button
                        type="button"
                        onClick={() => setUnverifiedVisibleCount(0)}
                        className="min-h-[44px] px-3.5 rounded-[2px] border border-[var(--border-default)] bg-[var(--bg-surface)] hover:border-[var(--border-strong)] text-sm font-medium text-[var(--text-secondary)] cursor-pointer transition-colors"
                      >
                        收起待核验
                      </button>
                    </>
                  ) : (
                    <>
                      {unverifiedFiltered.length > 0 && (
                        <button
                          type="button"
                          onClick={() => setUnverifiedVisibleCount(0)}
                          className="min-h-[44px] px-3.5 rounded-[2px] border border-[var(--border-default)] bg-[var(--bg-surface)] hover:border-[var(--border-strong)] text-sm font-medium text-[var(--text-secondary)] cursor-pointer transition-colors"
                        >
                          收起待核验
                        </button>
                      )}
                      <a
                        href="#top"
                        className="min-h-[44px] px-3.5 rounded-[2px] border border-[var(--border-default)] bg-[var(--bg-surface)] hover:border-[var(--border-strong)] text-sm font-medium text-[var(--text-primary)] inline-flex items-center no-underline transition-colors"
                      >
                        回到顶部
                      </a>
                    </>
                  )}
                </div>
              </div>
            )}
          </>
        ) : unverifiedFiltered.length > 0 ? (
          <div
            data-testid="unverified-match-prompt"
            className="bg-[var(--bg-surface)] border border-[var(--border-default)] rounded-[4px] py-12 px-6 text-center max-w-lg mx-auto my-6"
          >
            <h2 className="text-base font-bold text-[var(--text-primary)]">
              已核验车型中暂无匹配<span className="hidden sm:inline"> · </span>
              <span className="block sm:inline">待核验车型中找到 {unverifiedFiltered.length} 台</span>
            </h2>
            <p className="text-sm text-[var(--text-secondary)] mt-2 leading-relaxed">
              {unverifiedFiltered.every(car => !car.crashTests.length)
                ? '这些车型来自人工投稿，暂未收录对应碰撞成绩。展开可看配置、资料来源和待核实项。'
                : '展开可看车型配置和资料来源。已有的碰撞成绩仅适用于报告所列版本。'}
            </p>
            <div className="mt-5 flex flex-wrap items-center justify-center gap-2.5">
              <button
                type="button"
                data-testid="expand-unverified-matches"
                onClick={() => setUnverifiedVisibleCount(PAGE_SIZE)}
                className="min-h-[44px] px-4 rounded-[2px] bg-[#111418] hover:bg-[#272D35] text-white text-sm font-medium cursor-pointer transition-colors"
              >
                展开待核验车型（{unverifiedFiltered.length} 台）
              </button>
              <button
                type="button"
                onClick={handleResetFilters}
                className="min-h-[44px] px-4 rounded-[2px] border border-[var(--border-default)] bg-[var(--bg-surface)] hover:border-[var(--border-strong)] text-sm font-medium text-[var(--text-primary)] inline-flex items-center gap-1.5 cursor-pointer transition-colors"
              >
                <ResetIcon className="w-4 h-4" />
                <span>重置筛选</span>
              </button>
            </div>
          </div>
        ) : (
          <div className="bg-[var(--bg-surface)] border border-[var(--border-default)] rounded-[4px] py-14 px-6 text-center max-w-lg mx-auto my-6">
            <h2 className="text-base font-bold text-[var(--text-primary)]">
              当前条件下暂无匹配车型
            </h2>
            <p className="text-sm text-[var(--text-secondary)] mt-2 leading-relaxed">
              {keywordOnly ? `只搜索当前关键词，可以找到 ${keywordOnly.count} 台车。`
                : filters.query.trim() ? '试试缩短关键词，例如只输入车系名称。'
                  : '试试放宽预算，或减少筛选条件。'}
            </p>
            <button
              type="button"
              onClick={() => keywordOnly ? setFilters(keywordOnly.next) : handleResetFilters()}
              className="mt-5 min-h-[44px] px-4 rounded-[2px] bg-[var(--accent)] hover:bg-[#1E40AF] text-white text-sm font-medium inline-flex items-center gap-1.5 cursor-pointer"
            >
              <ResetIcon className="w-4 h-4" />
              <span>{keywordOnly ? '保留关键词，清除其他筛选' : '重置全部筛选'}</span>
            </button>
          </div>
        )}
      </main>

      <footer
        className={`border-t border-[var(--border-default)] bg-[var(--bg-surface)] text-xs text-[var(--text-muted)] ${
          selectedCars.length > 0 ? 'pb-32 sm:pb-20' : ''
        }`}
      >
        <div className="max-w-[1360px] mx-auto px-4 sm:px-6 py-4 flex flex-col sm:flex-row sm:items-center justify-between gap-2 leading-relaxed">
          <div className="min-w-0">
            <p>{catalog.disclaimer}</p>
            <FeedbackContact />
          </div>
          <span className="font-mono-num shrink-0">
            数据版本 v{catalog.version}
          </span>
        </div>
      </footer>

      <CarDetailDrawer
        key={detailCar?.id}
        sharedPhotos={sharedPhotos}
        initialReport={initialReport}
        car={detailCar}
        isCompared={detailCar ? compareIds.includes(detailCar.id) : false}
        compareFull={compareIds.length >= 3}
        onClose={handleCloseDetail}
        onToggleCompare={handleToggleCompare}
      />

      <CompareDock
        compareOpen={compareModalOpen}
        selectedCars={detailCar !== null ? [] : selectedCars}
        onRemove={handleToggleCompare}
        onClear={() => {
          setCompareIds([]);
          setCompareModalOpen(false);
        }}
        onOpenCompare={handleOpenCompareModal}
      />

      <CompareModal
        open={compareModalOpen}
        cars={selectedCars}
        onClose={closeOverlay}
        onRemoveCar={handleToggleCompare}
      />
    </div>
  );
}

export default App;
