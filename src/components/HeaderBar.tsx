import { useEffect, useRef, useState } from 'react';
import bookCar from '../brand/book-car.svg?inline';
import { SUBMISSION_FORM_URL } from '../config/links';
import type { PublicDates } from '../config/publicDates';
import { GRADE_LABELS, type SafetyGrade } from '../types/car';
import { GradeBadge } from './GradeBadge';
import { CloseIcon, InfoIcon, PlusSquareIcon } from './Icons';

interface HeaderBarProps {
  verifiedCount: number;
  totalCount: number;
  dates: PublicDates;
  onOpenWorkbench?: () => void;
}

const LEGEND_ITEMS: { grade: SafetyGrade; note: string }[] = [
  { grade: 'G+', note: '2023版新增最高等级，代表极高安全冗余' },
  { grade: 'G', note: '优秀，达到中保研最高核心安全标准' },
  { grade: 'A', note: '良好，满足基础防护但存在局部失分' },
  { grade: 'M', note: '一般，存在明显短板或维修成本偏高' },
  { grade: 'P', note: '较差，防护或维修经济性存在硬伤' },
  { grade: 'N/A', note: '该规程年份未测试此细分项目' },
];

function UpdateDate({ label, date, title }: { label: string; date: string | null; title: string }) {
  return (
    <span className="whitespace-nowrap" title={title}>
      {label}{' '}
      {date ? <time className="tabular-nums text-[var(--text-secondary)]" dateTime={date}>{date}</time> : '暂无记录'}
    </span>
  );
}

export function HeaderBar({
  verifiedCount,
  totalCount,
  dates,
  onOpenWorkbench,
}: HeaderBarProps) {
  const [legendOpen, setLegendOpen] = useState(false);
  const popoverRef = useRef<HTMLDivElement>(null);

  useEffect(() => {
    if (!legendOpen) return;
    const onKeyDown = (e: KeyboardEvent) => {
      if (e.key === 'Escape') setLegendOpen(false);
    };
    const onPointerDown = (e: MouseEvent) => {
      if (popoverRef.current && !popoverRef.current.contains(e.target as Node)) {
        setLegendOpen(false);
      }
    };
    document.addEventListener('keydown', onKeyDown);
    document.addEventListener('mousedown', onPointerDown);
    return () => {
      document.removeEventListener('keydown', onKeyDown);
      document.removeEventListener('mousedown', onPointerDown);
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
          <span className="hidden lg:inline font-mono-num">
            已核验 <strong className="text-[var(--text-primary)]">{verifiedCount}</strong> 台 · 待核验{' '}
            {totalCount - verifiedCount} 台 · 共 {totalCount} 台
          </span>
        </div>

        <div className={'flex items-center gap-1.5 sm:gap-2.5 shrink-0 relative ' +
          (onOpenWorkbench
            ? 'max-[390px]:[&>button>svg]:hidden max-[390px]:[&>a>svg]:hidden max-[390px]:[&>button]:px-1.5 max-[390px]:[&>button]:min-w-11 max-[390px]:[&>button]:justify-center max-[390px]:[&>a]:px-1.5'
            : 'max-[350px]:[&>button>svg]:hidden max-[350px]:[&>a>svg]:hidden')} ref={popoverRef}>
          <button
            type="button"
            onClick={() => setLegendOpen((v) => !v)}
            aria-expanded={legendOpen}
            className="min-h-[44px] px-2.5 sm:px-3 inline-flex items-center gap-1.5 rounded-[2px] border border-[var(--border-default)] bg-[var(--bg-surface)] hover:border-[var(--border-strong)] text-xs sm:text-sm font-medium text-[var(--text-primary)] transition-colors cursor-pointer whitespace-nowrap"
          >
            <InfoIcon className="w-4 h-4 text-[var(--accent)] shrink-0" />
            <span className="sm:hidden">{onOpenWorkbench ? '评级' : '碰撞评级'}</span>
            <span className="hidden sm:inline">碰撞评级说明</span>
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
              role="dialog"
              aria-label="碰撞评级色块与来源说明"
              style={{ maxHeight: 'calc(100dvh - 80px)' }}
              className="absolute right-0 top-[calc(100%+8px)] w-[min(92vw,380px)] overflow-y-auto z-40 bg-[var(--bg-surface)] border border-[var(--border-default)] rounded-[4px] shadow-[0_12px_32px_rgba(17,20,24,0.14)] p-4"
            >
              <div className="flex items-center justify-between pb-2.5 mb-3 border-b border-[var(--border-subtle)]">
                <h2 className="flex items-center gap-2 text-sm font-bold text-[var(--text-primary)]">
                  <img src="/brand/ajian-120.png" width={40} height={40} alt="" className="shrink-0" />
                  碰撞评级与数据来源说明
                </h2>
                <button
                  type="button"
                  onClick={() => setLegendOpen(false)}
                  aria-label="关闭评级说明"
                  className="w-11 h-11 -mr-1.5 inline-flex items-center justify-center text-[var(--text-secondary)] hover:text-[var(--text-primary)] cursor-pointer"
                >
                  <CloseIcon className="w-4 h-4" />
                </button>
              </div>
              <ul className="space-y-2">
                {LEGEND_ITEMS.map((item) => (
                  <li key={item.grade} className="flex items-start gap-2.5 text-xs leading-relaxed">
                    <GradeBadge grade={item.grade} size="sm" />
                    <div className="min-w-0">
                      <span className="font-semibold text-[var(--text-primary)]">
                        {GRADE_LABELS[item.grade]}：
                      </span>
                      <span className="text-[var(--text-secondary)]">{item.note}</span>
                    </div>
                  </li>
                ))}
              </ul>
              <div className="mt-3 pt-2.5 border-t border-[var(--border-subtle)] space-y-1.5 text-xs text-[var(--text-secondary)] leading-relaxed">
                <div>
                  <strong className="text-[var(--text-primary)]">C-NCAP / E-NCAP：</strong>
                  采用五星评级与各分项得分率（%）；<strong className="text-[var(--text-primary)]">IIHS：</strong>
                  TSP+ / TSP 年度最高奖及分项评定。
                </div>
                <div>
                  <strong className="text-[var(--text-primary)]">车型核验</strong>
                  <p>“已核验”表示车型资料经过人工复核。待核验车型也可能有碰撞成绩，请核对送测版本。</p>
                  <p>绿标为权威实测，蓝标为同系配置推演，紫标为暂无官方实测的群友硬件共创。</p>
                </div>
              </div>
            </div>
          )}
        </div>
      </div>
    </header>
  );
}
