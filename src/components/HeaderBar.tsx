import { useEffect, useRef, useState } from 'react';
import bookCar from '../brand/book-car.svg?inline';
import { SUBMISSION_FORM_URL } from '../config/links';
import type { PublicDates } from '../config/publicDates';
import { GradeKey, SafetyTerms } from './ReadingGuide';
import { CloseIcon, InfoIcon, PlusSquareIcon } from './Icons';

interface HeaderBarProps {
  reportCount: number;
  totalCount: number;
  dates: PublicDates;
  onOpenWorkbench?: () => void;
}

function UpdateDate({ label, date, title }: { label: string; date: string | null; title: string }) {
  return (
    <span className="whitespace-nowrap" title={title}>
      {label}{' '}
      {date ? <time className="tabular-nums text-[var(--text-secondary)]" dateTime={date}>{date}</time> : '暂无记录'}
    </span>
  );
}

export function HeaderBar({
  reportCount,
  totalCount,
  dates,
  onOpenWorkbench,
}: HeaderBarProps) {
  const [legendOpen, setLegendOpen] = useState(false);
  const legendTrigger = useRef<HTMLButtonElement>(null);
  const legendPanel = useRef<HTMLDivElement>(null);
  const popoverRef = useRef<HTMLDivElement>(null);

  useEffect(() => {
    if (!legendOpen) return;
    legendPanel.current?.focus({ preventScroll: true });
    const onKeyDown = (e: KeyboardEvent) => {
      if (e.key === 'Escape') {
        setLegendOpen(false);
        legendTrigger.current?.focus({ preventScroll: true });
      }
    };
    const dismissOutside = (e: Event) => {
      if (popoverRef.current && !popoverRef.current.contains(e.target as Node)) {
        setLegendOpen(false);
      }
    };
    document.addEventListener('keydown', onKeyDown);
    document.addEventListener('pointerdown', dismissOutside);
    document.addEventListener('focusin', dismissOutside);
    return () => {
      document.removeEventListener('keydown', onKeyDown);
      document.removeEventListener('pointerdown', dismissOutside);
      document.removeEventListener('focusin', dismissOutside);
    };
  }, [legendOpen]);

  return (
    <header className="bg-[var(--bg-surface)] border-b border-[var(--border-default)]">
      <div className="max-w-[1360px] mx-auto px-4 sm:px-6 grid grid-cols-[minmax(0,1fr)_auto] lg:grid-cols-[auto_minmax(0,1fr)_auto] items-center gap-x-2 sm:gap-x-3 lg:gap-x-5">
        <a
          href="#top"
          className="flex items-center gap-2 min-w-0 w-fit h-14 text-[var(--text-primary)] no-underline"
        >
          <img src={bookCar} width={32} height={32} alt="" className="shrink-0" />
          <span className="flex items-baseline gap-2 min-w-0">
            <span className="text-base sm:text-lg font-bold tracking-tight whitespace-nowrap">
              车安图鉴
            </span>
            <span className="hidden sm:inline font-mono-num text-xs font-semibold tracking-wider text-[var(--text-muted)] whitespace-nowrap">
              SAFECAR ATLAS
            </span>
          </span>
        </a>

        <div className="col-span-2 row-start-2 pb-2 text-xs leading-4 text-[var(--text-muted)] lg:col-span-1 lg:col-start-2 lg:row-start-1 lg:pb-0 lg:pl-5 lg:border-l lg:border-[var(--border-default)] lg:flex lg:flex-col lg:gap-1 xl:flex-row xl:justify-between xl:items-center">
          <div className="flex flex-wrap gap-x-3 gap-y-1 sm:gap-x-5">
            <UpdateDate label="网站更新" date={dates.site} title="官网功能与界面最近更新日期（北京时间）" />
            <UpdateDate label="车型数据更新" date={dates.models} title="正式车型与版本资料最近更新日期（北京时间）" />
          </div>
          <span className="hidden lg:inline tabular-nums">
            全库 <strong className="text-[var(--text-primary)]">{totalCount}</strong> 台 · {reportCount} 台有碰撞报告
          </span>
        </div>

        <div className={'flex items-center gap-1.5 sm:gap-2.5 shrink-0 relative ' +
          (onOpenWorkbench
            ? 'max-[390px]:[&>button>svg]:hidden max-[390px]:[&>a>svg]:hidden max-[390px]:[&>button]:px-1.5 max-[390px]:[&>button]:min-w-11 max-[390px]:[&>button]:justify-center max-[390px]:[&>a]:px-1.5'
            : 'max-[350px]:[&>button>svg]:hidden max-[350px]:[&>a>svg]:hidden')} ref={popoverRef}>
          <button
            type="button"
            onClick={() => setLegendOpen((v) => !v)}
            ref={legendTrigger}
            aria-expanded={legendOpen}
            aria-haspopup="dialog"
            className="min-h-[44px] px-2.5 sm:px-3 inline-flex items-center gap-1.5 rounded-[2px] border border-[var(--border-default)] bg-[var(--bg-surface)] hover:border-[var(--border-strong)] text-xs sm:text-sm font-medium text-[var(--text-primary)] transition-colors cursor-pointer whitespace-nowrap"
          >
            <InfoIcon className="w-4 h-4 text-[var(--accent)] shrink-0" />
            <span className="sm:hidden">{onOpenWorkbench ? '评级' : '评级与术语'}</span>
            <span className="hidden sm:inline">评级与术语</span>
          </button>

          {onOpenWorkbench && (
            <button
              type="button"
              data-testid="open-workbench-btn"
              onClick={onOpenWorkbench}
              className="min-h-[44px] px-2.5 sm:px-3 inline-flex items-center rounded-[2px] border border-[var(--border-strong)] bg-[var(--bg-canvas)] hover:bg-[var(--bg-subtle)] text-xs sm:text-sm font-medium text-[var(--text-primary)] transition-colors cursor-pointer whitespace-nowrap"
            >
              协作台
            </button>
          )}

          <a
            href={SUBMISSION_FORM_URL}
            target="_blank"
            rel="noopener noreferrer"
            data-testid="submit-car-link"
            className="min-h-[44px] px-2.5 sm:px-3.5 inline-flex items-center gap-1.5 rounded-[2px] bg-[var(--accent)] hover:bg-[#1E40AF] text-white text-xs sm:text-sm font-semibold no-underline transition-colors whitespace-nowrap"
          >
            <PlusSquareIcon className="w-4 h-4 shrink-0" />
            <span className="sm:hidden">提交/纠错</span>
            <span className="hidden sm:inline">提交车型 / 纠错</span>
          </a>

          {legendOpen && (
            <div
              ref={legendPanel}
              tabIndex={0}
              role="dialog"
              aria-label="评级、核验与术语说明"
              style={{ maxHeight: 'calc(100dvh - 80px)' }}
              className="absolute right-0 top-[calc(100%+8px)] w-[min(calc(100vw-32px),420px)] overflow-y-auto overscroll-contain z-40 bg-[var(--bg-surface)] border border-[var(--border-default)] rounded-[4px] shadow-[0_12px_32px_rgba(17,20,24,0.14)] p-4"
            >
              <div className="sticky -top-4 z-10 -mt-4 flex items-center justify-between bg-[var(--bg-surface)] py-1.5 mb-3 border-b border-[var(--border-subtle)]">
                <h2 className="flex items-center gap-2 text-sm font-bold text-[var(--text-primary)]">
                  <img src="/brand/ajian-120.png" width={40} height={40} alt="" className="shrink-0" />
                  评级、核验与术语说明
                </h2>
                <button
                  type="button"
                  onClick={() => {
                    setLegendOpen(false);
                    legendTrigger.current?.focus({ preventScroll: true });
                  }}
                  aria-label="关闭评级说明"
                  className="w-11 h-11 -mr-1.5 inline-flex items-center justify-center text-[var(--text-secondary)] hover:text-[var(--text-primary)] cursor-pointer"
                >
                  <CloseIcon className="w-4 h-4" />
                </button>
              </div>
              <div className="space-y-3 text-sm leading-relaxed text-[var(--text-secondary)]">
                <div>
                  <h3 className="font-semibold text-[var(--text-primary)]">资料核验和碰撞报告分开看</h3>
                  <p>「已核验」指车型资料经过人工复核。待核验的车也能查到已收录的报告，成绩只适用于报告所列的版本和项目。</p>
                  <p className="mt-1">来源标记说明资料来自权威实测、同系配置推演，还是群友提供的硬件资料。</p>
                </div>
                <div>
                  <GradeKey />
                  <p className="mt-2">中汽测评和 Euro NCAP 看星级与分项，IIHS 看分项和年度奖项。比较前请核对机构、年份和规程。</p>
                </div>
                <div className="border-t border-[var(--border-subtle)] pt-3">
                  <SafetyTerms />
                </div>
              </div>
            </div>
          )}
        </div>
      </div>
    </header>
  );
}
