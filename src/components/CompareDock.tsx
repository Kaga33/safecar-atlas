import { useEffect, useRef } from 'react';
import type { CarModel } from '../types/car';
import { CloseIcon, CompareIcon } from './Icons';

interface CompareDockProps {
  compareOpen: boolean;
  selectedCars: CarModel[];
  onRemove: (id: string) => void;
  onClear: () => void;
  onOpenCompare: () => void;
}

export function CompareDock({
  compareOpen,
  selectedCars,
  onRemove,
  onClear,
  onOpenCompare,
}: CompareDockProps) {
  const launcher = useRef<HTMLButtonElement>(null);
  const chips = useRef<HTMLDivElement>(null);
  const wasOpen = useRef(false);
  useEffect(() => {
    // A shared URL or browser Forward can open the modal without a click.
    const closed = wasOpen.current && !compareOpen;
    wasOpen.current = compareOpen;
    if (closed && launcher.current && (!document.activeElement || document.activeElement === document.body)) {
      const target = launcher.current.disabled ? chips.current?.querySelector('button') : launcher.current;
      target?.focus({ preventScroll: true });
    }
  }, [compareOpen]);

  if (compareOpen || selectedCars.length === 0) return null;

  const canCompare = selectedCars.length >= 2;
  // Only keyboard/assistive activation should summon the search keyboard on a phone.
  const returnToSearch = (detail: number) => {
    if (!detail) document.querySelector<HTMLInputElement>('#catalog-search')?.focus();
  };

  return (
    <aside
      aria-label="已选安全对比车型栏"
      className="fixed bottom-0 inset-x-0 z-30 bg-[var(--bg-surface)] border-t border-[var(--border-strong)] shadow-[0_-8px_28px_rgba(17,20,24,0.12)] animate-slide-up"
    >
      <div className="max-w-[1360px] mx-auto px-4 sm:px-6 py-2.5 flex flex-col sm:flex-row sm:items-center justify-between gap-2.5">
        <div ref={chips} className="flex items-center gap-2 overflow-x-auto pb-0.5 sm:pb-0">
          {selectedCars.map((car, i) => (
            <div
              key={car.id}
              className="shrink-0 inline-flex items-center gap-1.5 bg-[var(--bg-subtle)] pl-2.5 pr-1 py-1 rounded-[2px] text-xs font-medium text-[var(--text-primary)]"
            >
              <span className="truncate max-w-[110px] sm:max-w-[160px]">{car.model}</span>
              <button
                type="button"
                onClick={event => {
                  const buttons = chips.current?.querySelectorAll('button');
                  const next = buttons?.[i + 1] ?? buttons?.[i - 1];
                  if (next) next.focus();
                  else returnToSearch(event.detail);
                  onRemove(car.id);
                }}
                aria-label={`从对比中移除 ${car.model}`}
                className="w-11 h-11 inline-flex items-center justify-center text-[var(--text-muted)] hover:text-[var(--text-primary)] cursor-pointer"
              >
                <CloseIcon className="w-3.5 h-3.5" />
              </button>
            </div>
          ))}
          {selectedCars.length < 3 && (
            <span className="shrink-0 text-xs text-[var(--text-muted)] px-1">
              {selectedCars.length === 1 ? '再选 1–2 台即可 PK' : `还可加 ${3 - selectedCars.length} 台`}
            </span>
          )}
        </div>

        <div className="flex items-center justify-between sm:justify-end gap-2 shrink-0">
          <button
            type="button"
            onClick={event => { returnToSearch(event.detail); onClear(); }}
            className="min-h-[44px] px-3 rounded-[2px] text-xs font-medium text-[var(--text-secondary)] hover:text-[var(--text-primary)] hover:bg-[var(--bg-subtle)] cursor-pointer"
          >
            清空
          </button>

          <button
            type="button"
            data-testid="open-compare-modal"
            disabled={!canCompare}
            ref={launcher}
            onClick={onOpenCompare}
            className="min-h-[44px] px-4 rounded-[2px] bg-[var(--accent)] hover:bg-[#1E40AF] disabled:bg-[#94A3B8] text-white text-sm font-semibold inline-flex items-center gap-1.5 cursor-pointer disabled:cursor-not-allowed transition-colors"
          >
            <CompareIcon className="w-4 h-4" />
            <span>
              开始安全 PK（<span className="font-mono-num">{selectedCars.length}/3</span>）
            </span>
          </button>
        </div>
      </div>
    </aside>
  );
}
