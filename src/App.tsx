import { Fragment, useEffect, useMemo, useRef, useState } from 'react';
import rawCatalog from './data/cars.json';
import type { CarCatalogData, CarModel, FilterState } from './types/car';
import { DEFAULT_FILTERS, filterAndSortCars } from './utils/carFilters';
import {
  loadSavedCompareIds,
  parseUrlState,
  saveCompareIds,
  writeUrlState,
} from './utils/urlState';
import { HeaderBar } from './components/HeaderBar';
import { FilterBar } from './components/FilterBar';
import { CarCard } from './components/CarCard';
import { CarDetailDrawer } from './components/CarDetailDrawer';
import { CompareDock } from './components/CompareDock';
import { CompareModal } from './components/CompareModal';
import { ResetIcon } from './components/Icons';

const catalog = rawCatalog as CarCatalogData;
const validCarIds = new Set(catalog.cars.map((c) => c.id));
const carMap = new Map(catalog.cars.map((c) => [c.id, c]));
const PAGE_SIZE = 24;

export function App() {
  const [initialUrl] = useState(() => parseUrlState(validCarIds));
  const [filters, setFilters] = useState<FilterState>(DEFAULT_FILTERS);
  const [detailCar, setDetailCar] = useState<CarModel | null>(() =>
    initialUrl.carId ? carMap.get(initialUrl.carId) ?? null : null,
  );
  const [compareIds, setCompareIds] = useState<string[]>(() =>
    initialUrl.compareIds.length > 0
      ? initialUrl.compareIds
      : loadSavedCompareIds(validCarIds),
  );
  const [compareModalOpen, setCompareModalOpen] = useState(initialUrl.compareOpen);
  const [visibleCount, setVisibleCount] = useState(PAGE_SIZE);
  const hasPushedOverlayRef = useRef(false);

  // 筛选条件或排序变更时重置分页窗口，确保首屏响应流畅
  useEffect(() => {
    setVisibleCount(PAGE_SIZE);
  }, [filters]);

  // 持久化已选对比车型，刷新页面不丢失
  useEffect(() => {
    saveCompareIds(compareIds);
  }, [compareIds]);

  // 监听浏览器 / 微信内置浏览器返回键，优先关闭浮层而不直接退出页面
  useEffect(() => {
    const onPopState = () => {
      const next = parseUrlState(validCarIds);
      hasPushedOverlayRef.current = false;
      setDetailCar(next.carId ? carMap.get(next.carId) ?? null : null);
      if (next.compareIds.length >= 2 && next.compareOpen) {
        setCompareIds(next.compareIds);
        setCompareModalOpen(true);
      } else {
        setCompareModalOpen(false);
      }
    };
    window.addEventListener('popstate', onPopState);
    return () => window.removeEventListener('popstate', onPopState);
  }, []);

  const filteredCars = useMemo(
    () => filterAndSortCars(catalog.cars, filters),
    [filters],
  );

  const visibleCars = useMemo(
    () => filteredCars.slice(0, visibleCount),
    [filteredCars, visibleCount],
  );
  const remainingCount = Math.max(0, filteredCars.length - visibleCars.length);

  const selectedCars = useMemo(
    () =>
      compareIds
        .map((id) => carMap.get(id))
        .filter((c): c is CarModel => Boolean(c)),
    [compareIds],
  );

  const handleOpenDetail = (car: CarModel) => {
    setDetailCar(car);
    writeUrlState({ carId: car.id, compareIds, compareOpen: false }, 'push');
    hasPushedOverlayRef.current = true;
  };

  const handleCloseDetail = () => {
    if (hasPushedOverlayRef.current) {
      hasPushedOverlayRef.current = false;
      window.history.back();
    } else {
      setDetailCar(null);
      writeUrlState({ carId: null, compareIds, compareOpen: false }, 'replace');
    }
  };

  const handleOpenCompareModal = () => {
    if (selectedCars.length < 2) return;
    setCompareModalOpen(true);
    writeUrlState({ carId: null, compareIds, compareOpen: true }, 'push');
    hasPushedOverlayRef.current = true;
  };

  const handleCloseCompareModal = () => {
    if (hasPushedOverlayRef.current) {
      hasPushedOverlayRef.current = false;
      window.history.back();
    } else {
      setCompareModalOpen(false);
      writeUrlState({ carId: null, compareIds, compareOpen: false }, 'replace');
    }
  };

  const handleToggleCompare = (id: string) => {
    setCompareIds((prev) => {
      if (prev.includes(id)) {
        const next = prev.filter((item) => item !== id);
        if (compareModalOpen) {
          if (next.length < 2) {
            setCompareModalOpen(false);
            hasPushedOverlayRef.current = false;
            writeUrlState({ carId: null, compareIds: next, compareOpen: false }, 'replace');
          } else {
            writeUrlState({ carId: null, compareIds: next, compareOpen: true }, 'replace');
          }
        }
        return next;
      }
      if (prev.length >= 3) return prev;
      return [...prev, id];
    });
  };

  const handleResetFilters = () => setFilters(DEFAULT_FILTERS);

  return (
    <div id="top" className="min-h-screen flex flex-col bg-[var(--bg-canvas)] text-[var(--text-primary)]">
      <HeaderBar totalCount={catalog.cars.length} updatedAt={catalog.updatedAt} />

      <FilterBar
        filters={filters}
        resultCount={filteredCars.length}
        totalCount={catalog.cars.length}
        onChange={setFilters}
        onReset={handleResetFilters}
      />

      <main
        className={`flex-1 max-w-[1360px] w-full mx-auto px-4 sm:px-6 pt-4 sm:pt-5 ${
          selectedCars.length > 0 ? 'pb-28' : 'pb-10'
        }`}
      >
        {filteredCars.length > 0 ? (
          <>
            <div className="grid grid-cols-1 md:grid-cols-2 xl:grid-cols-3 gap-4">
              {visibleCars.map((car) => (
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

            {filteredCars.length > PAGE_SIZE && (
              <div className="bg-[var(--bg-surface)] border border-[var(--border-default)] rounded-[2px] mt-5 px-4 py-3 flex flex-col sm:flex-row items-center justify-between gap-3">
                <span className="font-mono-num text-xs text-[var(--text-secondary)]">
                  已显示 <strong className="text-[var(--text-primary)]">{visibleCars.length}</strong> /{' '}
                  {filteredCars.length} 台车型
                </span>
                <div className="flex flex-wrap items-center justify-center gap-2 w-full sm:w-auto">
                  {remainingCount > 0 ? (
                    <>
                      <button
                        type="button"
                        data-testid="load-more-cars"
                        onClick={() => setVisibleCount((n) => n + PAGE_SIZE)}
                        className="flex-1 sm:flex-initial min-h-[44px] px-4 rounded-[2px] bg-[#111418] hover:bg-[#272D35] text-white text-sm font-medium cursor-pointer transition-colors"
                      >
                        加载更多（剩余 {remainingCount} 台）
                      </button>
                      <button
                        type="button"
                        data-testid="show-all-cars"
                        onClick={() => setVisibleCount(filteredCars.length)}
                        className="min-h-[44px] px-3.5 rounded-[2px] border border-[var(--border-default)] bg-[var(--bg-surface)] hover:border-[var(--border-strong)] text-sm font-medium text-[var(--text-primary)] cursor-pointer transition-colors"
                      >
                        展开全部
                      </button>
                    </>
                  ) : (
                    <a
                      href="#top"
                      className="min-h-[44px] px-3.5 rounded-[2px] border border-[var(--border-default)] bg-[var(--bg-surface)] hover:border-[var(--border-strong)] text-sm font-medium text-[var(--text-primary)] inline-flex items-center no-underline transition-colors"
                    >
                      回到顶部
                    </a>
                  )}
                </div>
              </div>
            )}
          </>
        ) : (
          <div className="bg-[var(--bg-surface)] border border-[var(--border-default)] rounded-[4px] py-14 px-6 text-center max-w-lg mx-auto my-6">
            <h2 className="text-base font-bold text-[var(--text-primary)]">
              当前条件下暂无匹配车型
            </h2>
            <p className="text-sm text-[var(--text-secondary)] mt-2 leading-relaxed">
              可能是多维硬核安全门槛叠加过严，可放宽部分条件或重置全部筛选后重新查看。
            </p>
            <button
              type="button"
              onClick={handleResetFilters}
              className="mt-5 min-h-[44px] px-4 rounded-[2px] bg-[var(--accent)] hover:bg-[#1E40AF] text-white text-sm font-medium inline-flex items-center gap-1.5 cursor-pointer"
            >
              <ResetIcon className="w-4 h-4" />
              <span>重置全部筛选</span>
            </button>
          </div>
        )}
      </main>

      <footer
        className={`border-t border-[var(--border-default)] bg-[var(--bg-surface)] text-xs text-[var(--text-muted)] ${
          selectedCars.length > 0 ? 'pb-24 sm:pb-20' : ''
        }`}
      >
        <div className="max-w-[1360px] mx-auto px-4 sm:px-6 py-4 flex flex-col sm:flex-row sm:items-center justify-between gap-2 leading-relaxed">
          <p>{catalog.disclaimer}</p>
          <span className="font-mono-num shrink-0">
            数据版本 v{catalog.version} · {catalog.updatedAt}
          </span>
        </div>
      </footer>

      <CarDetailDrawer
        car={detailCar}
        isCompared={detailCar ? compareIds.includes(detailCar.id) : false}
        compareFull={compareIds.length >= 3}
        onClose={handleCloseDetail}
        onToggleCompare={handleToggleCompare}
      />

      <CompareDock
        selectedCars={compareModalOpen || detailCar !== null ? [] : selectedCars}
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
        onClose={handleCloseCompareModal}
        onRemoveCar={handleToggleCompare}
      />
    </div>
  );
}

export default App;
