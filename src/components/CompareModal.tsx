import { Fragment, useEffect, useRef, useState, type ReactNode } from 'react';
import {
  BODY_LABELS,
  CONSENSUS_WEIGHT,
  ENERGY_LABELS,
  type CarModel,
  type SafetyGrade,
  type SeatbeltRowSpec,
} from '../types/car';
import {
  formatMsrp,
  formatVerifiedAt,
  getBestBooleanIds,
  getBestNumberIds,
  getBestSameAgencyGradeIds,
  getBestSeatbeltIds,
  getCiasiCrashTest,
  getCurtainAirbagStatus,
  getPrimaryCrashTest,
  isOverseasAgency,
} from '../utils/carFilters';
import { buildShareUrl, copyToClipboard } from '../utils/urlState';
import { GradeBadge } from './GradeBadge';
import { ArrowRightIcon, CheckIcon, CloseIcon, ShareIcon } from './Icons';
import {
  ConsensusBadge,
  DataSourceBadge,
  DltBadge,
  formatNcapStars,
  getNcapStarStyle,
} from './SafetyMetaBadges';

interface CompareModalProps {
  open: boolean;
  cars: CarModel[];
  onClose: () => void;
  onRemoveCar: (id: string) => void;
}

interface CompareRow {
  key: string;
  group?: string;
  label: string;
  bestIds: Set<string>;
  render: (car: CarModel) => ReactNode;
}

export function CompareModal({
  open,
  cars,
  onClose,
  onRemoveCar,
}: CompareModalProps) {
  const scrollContainerRef = useRef<HTMLDivElement>(null);
  const [copied, setCopied] = useState(false);
  const [scrolledRight, setScrolledRight] = useState(false);

  useEffect(() => {
    setCopied(false);
    setScrolledRight(false);
    if (scrollContainerRef.current) {
      scrollContainerRef.current.scrollLeft = 0;
    }
  }, [open, cars.length]);

  useEffect(() => {
    if (!open) return;
    const prevOverflow = document.body.style.overflow;
    document.body.style.overflow = 'hidden';
    const onKeyDown = (e: KeyboardEvent) => {
      if (e.key === 'Escape') onClose();
    };
    document.addEventListener('keydown', onKeyDown);
    return () => {
      document.body.style.overflow = prevOverflow;
      document.removeEventListener('keydown', onKeyDown);
    };
  }, [open, onClose]);

  if (!open || cars.length < 2) return null;

  const getCiasiOrPrimary = (car: CarModel) =>
    getCiasiCrashTest(car) ?? getPrimaryCrashTest(car);

  const ciasiDetailRow = (
    key: string,
    label: string,
    getter: (c: CarModel) => SafetyGrade,
    group?: string,
  ): CompareRow => ({
    key,
    group,
    label,
    bestIds: getBestSameAgencyGradeIds(cars, (c) => {
      const t = getCiasiCrashTest(c);
      return t ? { agency: t.agency, grade: getter(c) } : null;
    }),
    render: (car) => <GradeBadge grade={getter(car)} size="sm" showLabel />,
  });

  const seatbeltCompareRow = (
    key: string,
    label: string,
    getter: (c: CarModel) => SeatbeltRowSpec,
  ): CompareRow => ({
    key,
    label,
    bestIds: getBestSeatbeltIds(cars, getter),
    render: (car) => {
      const spec = getter(car);
      return (
        <div className="space-y-1 text-xs leading-relaxed">
          <div className="font-semibold text-[var(--text-primary)]">{spec.type}</div>
          <div>
            <DltBadge status={spec.dlt} />
          </div>
          {spec.note && (
            <div className="text-[var(--text-muted)] line-clamp-2">{spec.note}</div>
          )}
        </div>
      );
    },
  });

  const rows: CompareRow[] = [
    {
      key: 'msrp',
      group: '基础与群内共识',
      label: '官方指导价',
      bestIds: getBestNumberIds(cars, (c) => (c.price.msrpMin > 0 ? c.price.msrpMin : null), 'min'),
      render: (car) => {
        const msrp = formatMsrp(car.price);
        return (
          <div className="space-y-0.5">
            <div className="font-mono-num text-[13px] sm:text-[14px] font-bold text-[var(--text-primary)] whitespace-nowrap">
              {msrp.rangeText}
              {msrp.hasUnit && <span className="font-sans text-xs font-semibold"> 万</span>}
            </div>
            <div className="font-mono-num text-xs text-[var(--text-muted)]">
              {formatVerifiedAt(car.verifiedAt)}
            </div>
          </div>
        );
      },
    },
    {
      key: 'consensus',
      label: '群内共识与来源',
      bestIds: getBestNumberIds(
        cars,
        (c) => CONSENSUS_WEIGHT[c.groupAdvice.consensusLevel],
        'max',
      ),
      render: (car) => (
        <div className="flex flex-col items-start gap-1">
          <ConsensusBadge level={car.groupAdvice.consensusLevel} compact />
          <DataSourceBadge type={car.dataSourceType} compact />
        </div>
      ),
    },
    {
      key: 'type',
      label: '能源 / 车身',
      bestIds: new Set(),
      render: (car) => (
        <span className="text-xs text-[var(--text-secondary)]">
          {ENERGY_LABELS[car.energyType]} · {BODY_LABELS[car.bodyType]}
        </span>
      ),
    },
    {
      key: 'testedTrim',
      label: '主测机构与版本',
      bestIds: new Set(),
      render: (car) => {
        const primary = getPrimaryCrashTest(car);
        if (!primary) {
          return (
            <span className="text-xs font-medium text-[var(--text-muted)]">
              暂无官方碰撞测试
            </span>
          );
        }
        const extraCount = Math.max(0, car.crashTests.length - 1);
        return (
          <div className="space-y-0.5 text-xs leading-relaxed">
            <div className="font-mono-num text-[var(--text-muted)]">
              {primary.agency} · {primary.testYear}测
              {isOverseasAgency(primary.agency) ? '（海外）' : ''}
              {extraCount > 0 ? ` +${extraCount}机构` : ''}
            </div>
            <div className="font-medium text-[var(--text-primary)]">
              {primary.testedTrim}
            </div>
          </div>
        );
      },
    },
    {
      key: 'overallResult',
      label: '主机构成绩速览',
      bestIds: new Set(),
      render: (car) => {
        const primary = getPrimaryCrashTest(car);
        if (!primary) {
          return <GradeBadge grade="N/A" size="sm" />;
        }
        if (primary.summary) {
          return (
            <div className="text-xs leading-relaxed space-y-0.5">
              <div className="font-mono-num font-semibold text-[var(--text-primary)]">
                维修 {primary.summary.crashworthinessAndRepair} · 乘员{' '}
                {primary.summary.occupantSafety}
              </div>
              <div className="font-mono-num text-[var(--text-secondary)]">
                行人 {primary.summary.pedestrianSafety} · 辅助 {primary.summary.safetyAssist}
              </div>
            </div>
          );
        }
        if (primary.iihsSummary) {
          const awardColor =
            primary.iihsSummary.award === 'TSP+'
              ? { bg: '#064E3B', fg: '#FEF3C7' }
              : primary.iihsSummary.award === 'TSP'
                ? { bg: '#15803D', fg: '#FFFFFF' }
                : { bg: '#E5E7EB', fg: '#4B5563' };
          return (
            <div className="text-xs space-y-1">
              <span
                className="inline-flex px-1.5 py-0.5 rounded-[2px] font-mono-num font-bold"
                style={{ backgroundColor: awardColor.bg, color: awardColor.fg }}
              >
                IIHS {primary.iihsSummary.award}
              </span>
              {isOverseasAgency(primary.agency) && (
                <div className="text-[#9A3412]">海外版 · 留意国产差异</div>
              )}
            </div>
          );
        }
        if (primary.ncapScores) {
          const starStyle = getNcapStarStyle(primary.ncapScores.stars);
          return (
            <div className="text-xs space-y-1">
              <div className="flex flex-wrap items-center gap-1.5">
                <span
                  className="inline-flex px-1.5 py-0.5 rounded-[2px] font-mono-num font-bold"
                  style={{
                    backgroundColor: starStyle.bg,
                    color: starStyle.fg,
                    border: starStyle.border ? `1px solid ${starStyle.border}` : undefined,
                  }}
                >
                  {formatNcapStars(primary.ncapScores.stars)}
                </span>
                {typeof primary.ncapScores.overallRate === 'number' && (
                  <span className="font-mono-num font-semibold text-[var(--text-primary)]">
                    综合 {primary.ncapScores.overallRate}%
                  </span>
                )}
              </div>
              <div className="font-mono-num text-[var(--text-secondary)]">
                乘员 {primary.ncapScores.occupantRate}% / 辅助 {primary.ncapScores.activeSafetyRate}%
              </div>
            </div>
          );
        }
        return <GradeBadge grade="N/A" size="sm" />;
      },
    },
    {
      key: 'crashworthinessAndRepair',
      group: '分项评级对标（优先 C-IASI / 兼容海外）',
      label: '耐撞与维修经济性',
      bestIds: getBestSameAgencyGradeIds(cars, (c) => {
        const t = getCiasiOrPrimary(c);
        return t?.summary ? { agency: t.agency, grade: t.summary.crashworthinessAndRepair } : null;
      }),
      render: (car) => {
        const test = getCiasiOrPrimary(car);
        if (test?.summary) {
          return (
            <GradeBadge
              grade={test.summary.crashworthinessAndRepair}
              size="sm"
              showLabel
            />
          );
        }
        return (
          <span className="text-xs text-[var(--text-muted)]">
            {test ? `${test.agency} 不测此项` : '未测'}
          </span>
        );
      },
    },
    {
      key: 'occupantSafety',
      label: '车内乘员安全',
      bestIds: getBestSameAgencyGradeIds(cars, (c) => {
        const t = getCiasiOrPrimary(c);
        if (t?.summary) return { agency: t.agency, grade: t.summary.occupantSafety };
        if (t?.iihsSummary) return { agency: t.agency, grade: t.iihsSummary.smallOverlapFront };
        return null;
      }),
      render: (car) => {
        const t = getCiasiOrPrimary(car);
        if (t?.summary) {
          return <GradeBadge grade={t.summary.occupantSafety} size="sm" showLabel />;
        }
        if (t?.iihsSummary) {
          return (
            <div className="flex items-center gap-1 text-xs">
              <GradeBadge grade={t.iihsSummary.smallOverlapFront} size="sm" />
              <span className="text-[var(--text-muted)]">IIHS偏置</span>
            </div>
          );
        }
        if (t?.ncapScores) {
          return (
            <span className="font-mono-num text-xs font-bold text-[var(--text-primary)]">
              乘员 {t.ncapScores.occupantRate}%
            </span>
          );
        }
        return <GradeBadge grade="N/A" size="sm" />;
      },
    },
    {
      key: 'pedestrianSafety',
      label: '车外行人安全',
      bestIds: getBestSameAgencyGradeIds(cars, (c) => {
        const t = getCiasiOrPrimary(c);
        return t?.summary ? { agency: t.agency, grade: t.summary.pedestrianSafety } : null;
      }),
      render: (car) => {
        const t = getCiasiOrPrimary(car);
        if (t?.summary) {
          return <GradeBadge grade={t.summary.pedestrianSafety} size="sm" showLabel />;
        }
        if (t?.ncapScores) {
          return (
            <span className="font-mono-num text-xs font-bold text-[var(--text-primary)]">
              行人 {t.ncapScores.pedestrianRate}%
            </span>
          );
        }
        return <GradeBadge grade="N/A" size="sm" />;
      },
    },
    {
      key: 'safetyAssist',
      label: '车辆辅助安全',
      bestIds: getBestSameAgencyGradeIds(cars, (c) => {
        const t = getCiasiOrPrimary(c);
        if (t?.summary) return { agency: t.agency, grade: t.summary.safetyAssist };
        if (t?.iihsSummary) return { agency: t.agency, grade: t.iihsSummary.crashPrevention };
        return null;
      }),
      render: (car) => {
        const t = getCiasiOrPrimary(car);
        if (t?.summary) {
          return <GradeBadge grade={t.summary.safetyAssist} size="sm" showLabel />;
        }
        if (t?.iihsSummary) {
          return (
            <div className="flex items-center gap-1 text-xs">
              <GradeBadge grade={t.iihsSummary.crashPrevention} size="sm" />
              <span className="text-[var(--text-muted)]">前碰预防</span>
            </div>
          );
        }
        if (t?.ncapScores) {
          return (
            <span className="font-mono-num text-xs font-bold text-[var(--text-primary)]">
              辅助 {t.ncapScores.activeSafetyRate}%
            </span>
          );
        }
        return <GradeBadge grade="N/A" size="sm" />;
      },
    },
    ciasiDetailRow(
      'driverSmallOverlap25',
      '主驾正面 25% 偏置',
      (c) => getCiasiCrashTest(c)?.details?.driverSmallOverlap25 ?? 'N/A',
      'C-IASI 细分碰撞项目',
    ),
    ciasiDetailRow(
      'passengerSmallOverlap25',
      '副驾正面 25% 偏置',
      (c) => getCiasiCrashTest(c)?.details?.passengerSmallOverlap25 ?? 'N/A',
    ),
    ciasiDetailRow(
      'sideImpact',
      '侧面碰撞',
      (c) => getCiasiCrashTest(c)?.details?.sideImpact ?? 'N/A',
    ),
    ciasiDetailRow(
      'roofStrength',
      '车顶强度',
      (c) => getCiasiCrashTest(c)?.details?.roofStrength ?? 'N/A',
    ),
    ciasiDetailRow(
      'whiplashSeats',
      '座椅与头枕',
      (c) => getCiasiCrashTest(c)?.details?.whiplashSeats ?? 'N/A',
    ),
    ciasiDetailRow(
      'aebCarToCar',
      'AEB 车对车',
      (c) => getCiasiCrashTest(c)?.details?.aebCarToCar ?? 'N/A',
    ),
    ciasiDetailRow(
      'aebVulnerableRoadUsers',
      'AEB 行人/骑行者',
      (c) => getCiasiCrashTest(c)?.details?.aebVulnerableRoadUsers ?? 'N/A',
    ),
    {
      key: 'baseAirbags',
      group: '核心主被动安全硬件',
      label: '全系最低配气囊',
      bestIds: getBestNumberIds(
        cars,
        (c) => (c.hardware.airbags.baseCount > 0 ? c.hardware.airbags.baseCount : null),
        'max',
      ),
      render: (car) => {
        const base = typeof car.hardware.airbags.baseCount === 'number' ? car.hardware.airbags.baseCount : 0;
        const tested = typeof car.hardware.airbags.testedCount === 'number' ? car.hardware.airbags.testedCount : 0;
        if (tested <= 0 && base <= 0) {
          return <span className="font-mono-num text-sm font-semibold">未知</span>;
        }
        if (base <= 0) {
          return (
            <span className="font-mono-num text-sm font-semibold">
              低配未知 <span className="font-sans text-xs text-[var(--text-muted)]">(高配{tested}个)</span>
            </span>
          );
        }
        return (
          <span className="font-mono-num text-sm font-semibold">
            {base} 个
            {tested > base && (
              <span className="font-sans text-xs text-[#B91C1C] ml-1">
                (高配{tested}个)
              </span>
            )}
          </span>
        );
      },
    },
    {
      key: 'curtainStandard',
      label: '贯穿侧气帘标配',
      bestIds: getBestBooleanIds(cars, (c) => c.hardware.airbags.curtainStandard),
      render: (car) => {
        const status = getCurtainAirbagStatus(car.hardware.airbags);
        const display =
          status === 'full'
            ? { label: '全系标配', cls: 'font-semibold text-[#15803D]' }
            : status === 'short'
              ? { label: '短气帘', cls: 'font-semibold text-[#B91C1C]' }
              : status === 'high-trim-only'
                ? { label: '低配减配', cls: 'font-semibold text-[#B91C1C]' }
                : status === 'none'
                  ? { label: '无侧气帘', cls: 'font-semibold text-[#B91C1C]' }
                  : { label: '待核实', cls: 'text-[var(--text-muted)]' };
        return <span className={`text-xs ${display.cls}`}>{display.label}</span>;
      },
    },
    {
      key: 'centerAirbag',
      label: '前排中置气囊',
      bestIds: getBestBooleanIds(cars, (c) => c.hardware.airbags.center),
      render: (car) => (
        <span
          className={`text-xs ${
            car.hardware.airbags.center
              ? 'font-semibold text-[#15803D]'
              : 'text-[var(--text-muted)]'
          }`}
        >
          {car.hardware.airbags.center ? '配备' : '无'}
        </span>
      ),
    },
    seatbeltCompareRow('frontSeatbelt', '前排安全带', (c) => c.hardware.seatbelts.front),
    seatbeltCompareRow('rearSeatbelt', '后排安全带', (c) => c.hardware.seatbelts.rear),
    {
      key: 'highStrengthSteel',
      label: '高强度钢/钢铝比',
      bestIds: getBestNumberIds(
        cars,
        (c) => c.hardware.bodyStructure.highStrengthSteelRatio,
        'max',
      ),
      render: (car) => (
        <span className="font-mono-num text-sm font-semibold">
          {typeof car.hardware.bodyStructure.highStrengthSteelRatio === 'number'
            ? `${car.hardware.bodyStructure.highStrengthSteelRatio}%`
            : '未公布'}
        </span>
      ),
    },
    {
      key: 'hotFormedSteel',
      label: '热成型钢占比',
      bestIds: getBestNumberIds(
        cars,
        (c) => c.hardware.bodyStructure.hotFormedSteelRatio,
        'max',
      ),
      render: (car) => (
        <span className="font-mono-num text-sm font-semibold">
          {typeof car.hardware.bodyStructure.hotFormedSteelRatio === 'number'
            ? `${car.hardware.bodyStructure.hotFormedSteelRatio}%`
            : '未公布'}
        </span>
      ),
    },
    {
      key: 'frontBumper',
      label: '前防撞梁材质',
      bestIds: new Set(),
      render: (car) => (
        <span className="text-xs leading-relaxed text-[var(--text-secondary)]">
          {car.hardware.bodyStructure.frontBumperMaterial || '未知（待群友补充）'}
        </span>
      ),
    },
    {
      key: 'aebStandard',
      label: 'AEB 全系标配',
      bestIds: getBestBooleanIds(cars, (c) => c.hardware.activeSafety.aebStandard),
      render: (car) => (
        <span
          className={`text-xs font-semibold ${
            car.hardware.activeSafety.aebStandard
              ? 'text-[#15803D]'
              : 'text-[#B91C1C]'
          }`}
        >
          {car.hardware.activeSafety.aebStandard ? '全系标配' : '非全系标配'}
        </span>
      ),
    },
    {
      key: 'batterySafety',
      label: '三电/电池包防护',
      bestIds: new Set(),
      render: (car) =>
        car.hardware.batterySafety ? (
          <div className="text-xs leading-relaxed text-[var(--text-secondary)]">
            <div className="font-medium text-[var(--text-primary)]">
              {car.hardware.batterySafety.chemistry}
            </div>
            <div>{car.hardware.batterySafety.packProtection}</div>
          </div>
        ) : (
          <span className="text-xs text-[var(--text-muted)]">纯燃油车型（无动力电池）</span>
        ),
    },
    {
      key: 'recommendedTrim',
      label: '群友建议起买版',
      bestIds: new Set(),
      render: (car) => (
        <span className="text-xs leading-relaxed text-[var(--text-primary)]">
          {car.groupAdvice.recommendedTrim || '待群友补充'}
        </span>
      ),
    },
  ];

  const handleToggleHorizontalScroll = () => {
    const el = scrollContainerRef.current;
    if (!el) return;
    if (scrolledRight) {
      el.scrollTo({ left: 0, behavior: 'smooth' });
    } else {
      el.scrollTo({ left: el.scrollWidth - el.clientWidth, behavior: 'smooth' });
    }
  };

  const handleTableScroll = () => {
    const el = scrollContainerRef.current;
    if (!el) return;
    setScrolledRight(el.scrollLeft > 40);
  };

  return (
    <div
      className="fixed inset-0 z-50 flex items-center justify-center p-0 sm:p-6 bg-[#111418]/65"
      role="dialog"
      aria-modal="true"
      aria-labelledby="compare-modal-title"
      onClick={(e) => {
        if (e.target === e.currentTarget) onClose();
      }}
    >
      <div className="w-full max-w-[1080px] h-[100dvh] sm:h-auto sm:max-h-[92dvh] bg-[var(--bg-surface)] sm:border border-[var(--border-default)] rounded-none sm:rounded-[4px] shadow-[0_20px_50px_rgba(17,20,24,0.25)] flex flex-col animate-slide-up">
        {/* 固定标题栏 */}
        <div className="shrink-0 px-4 sm:px-6 py-3 border-b border-[var(--border-default)] flex items-center justify-between gap-3">
          <div className="min-w-0">
            <h2
              id="compare-modal-title"
              className="text-base sm:text-lg font-bold text-[var(--text-primary)]"
            >
              多车安全横向 PK 矩阵
            </h2>
            <p className="text-xs leading-relaxed text-[var(--text-muted)] mt-0.5">
              绿底「优」标表示该行参比车型中的领先项（同机构对比时标优，跨机构不标优；含前/后排安全带对比）
            </p>
          </div>
          <button
            type="button"
            onClick={onClose}
            aria-label="关闭对比弹窗"
            className="w-11 h-11 -mr-2 inline-flex items-center justify-center rounded-[2px] text-[var(--text-secondary)] hover:text-[var(--text-primary)] hover:bg-[var(--bg-subtle)] shrink-0 cursor-pointer"
          >
            <CloseIcon className="w-5 h-5" />
          </button>
        </div>

        {/* 移动端 3 车对比时的双向横滑提示条 */}
        {cars.length === 3 && (
          <div className="sm:hidden shrink-0 px-4 py-1.5 bg-[var(--accent-soft)] border-b border-[var(--border-default)] flex items-center justify-between gap-2 text-xs">
            <span className="text-[#1E3A8A] font-medium truncate">
              {scrolledRight
                ? `已滑至第 3 台：${cars[2].model}`
                : `共 3 台对比 · 第 3 台：${cars[2].model}`}
            </span>
            <button
              type="button"
              onClick={handleToggleHorizontalScroll}
              className="inline-flex items-center gap-1 font-semibold text-[var(--accent)] shrink-0 cursor-pointer"
            >
              <span>{scrolledRight ? '← 回到第1台' : '右滑看第3台'}</span>
              {!scrolledRight && <ArrowRightIcon className="w-3.5 h-3.5" />}
            </button>
          </div>
        )}

        {/* 唯一可滚动正文区 */}
        <div
          ref={scrollContainerRef}
          onScroll={handleTableScroll}
          style={{ scrollbarGutter: 'stable' }}
          className="flex-1 overflow-auto relative"
        >
          <table className="w-full border-collapse text-sm">
            <thead className="sticky top-0 z-20 bg-[var(--bg-surface)] border-b border-[var(--border-default)]">
              <tr>
                <th
                  scope="col"
                  className="sticky left-0 z-30 w-[84px] min-w-[84px] max-w-[84px] sm:w-[190px] sm:min-w-[190px] sm:max-w-none bg-[var(--bg-subtle)] text-left px-2 sm:px-3 py-2.5 text-xs font-bold text-[var(--text-secondary)] border-r border-[var(--border-default)]"
                >
                  对比维度
                </th>
                {cars.map((car) => (
                  <th
                    key={car.id}
                    scope="col"
                    className="text-left px-2 sm:px-3.5 py-2.5 w-[142px] min-w-[142px] max-w-[142px] sm:w-auto sm:min-w-[200px] sm:max-w-none bg-[var(--bg-surface)] border-r last:border-r-0 border-[var(--border-subtle)] break-words"
                  >
                    <div className="flex items-start justify-between gap-1.5">
                      <div className="min-w-0">
                        <div className="font-mono-num text-xs text-[var(--text-muted)]">
                          {car.code}
                        </div>
                        <div className="text-xs sm:text-base font-bold text-[var(--text-primary)] leading-snug">
                          {car.model}
                        </div>
                      </div>
                      {cars.length > 2 && (
                        <button
                          type="button"
                          onClick={() => onRemoveCar(car.id)}
                          aria-label={`移出对比 ${car.model}`}
                          className="w-7 h-7 -mr-1 inline-flex items-center justify-center text-[var(--text-muted)] hover:text-[var(--text-primary)] shrink-0 cursor-pointer"
                        >
                          <CloseIcon className="w-3.5 h-3.5" />
                        </button>
                      )}
                    </div>
                  </th>
                ))}
              </tr>
            </thead>
            <tbody>
              {rows.map((row) => (
                <Fragment key={row.key}>
                  {row.group && (
                    <tr className="bg-[var(--bg-subtle)]">
                      <th
                        colSpan={cars.length + 1}
                        scope="colgroup"
                        className="text-left px-2 sm:px-3 py-1.5 text-xs font-bold text-[var(--text-secondary)] border-y border-[var(--border-default)]"
                      >
                        <span className="sticky left-2 sm:left-3 inline-block">
                          {row.group}
                        </span>
                      </th>
                    </tr>
                  )}
                  <tr className="border-b border-[var(--border-subtle)]">
                    <th
                      scope="row"
                      className="sticky left-0 z-10 w-[84px] min-w-[84px] max-w-[84px] sm:w-[190px] sm:min-w-[190px] sm:max-w-none bg-[var(--bg-canvas)] text-left px-2 sm:px-3 py-2.5 text-xs font-medium text-[var(--text-secondary)] border-r border-[var(--border-default)] align-top"
                    >
                      {row.label}
                    </th>
                    {cars.map((car) => {
                      const isBest = row.bestIds.has(car.id);
                      return (
                        <td
                          key={car.id}
                          className={`px-2 sm:px-3.5 py-2.5 w-[142px] min-w-[142px] max-w-[142px] sm:w-auto sm:max-w-none align-top border-r last:border-r-0 border-[var(--border-subtle)] break-words ${
                            isBest ? 'bg-[#ECFDF5]' : 'bg-[var(--bg-surface)]'
                          }`}
                        >
                          <div className="flex items-start justify-between gap-1.5">
                            <div className="min-w-0 flex-1">{row.render(car)}</div>
                            {isBest && (
                              <span className="shrink-0 px-1.5 py-0.5 rounded-[2px] bg-[#15803D] text-white text-xs font-bold leading-none">
                                优
                              </span>
                            )}
                          </div>
                        </td>
                      );
                    })}
                  </tr>
                </Fragment>
              ))}
            </tbody>
          </table>
        </div>

        {/* 固定底栏 */}
        <div className="shrink-0 px-3.5 sm:px-6 py-3 border-t border-[var(--border-default)] bg-[var(--bg-surface)] flex items-center justify-between gap-2">
          <span className="text-xs text-[var(--text-muted)] leading-snug">
            <span className="hidden sm:inline">对比 </span>
            <span className="font-mono-num font-semibold text-[var(--text-primary)]">{cars.length}</span> 台 · 可横滑
          </span>
          <div className="flex items-center gap-2 shrink-0">
            <button
              type="button"
              data-testid="share-compare-link"
              onClick={async () => {
                const ok = await copyToClipboard(
                  buildShareUrl({ compareIds: cars.map((c) => c.id) }),
                );
                if (ok) {
                  setCopied(true);
                  window.setTimeout(() => setCopied(false), 2000);
                }
              }}
              className="min-h-[44px] px-3 sm:px-4 rounded-[2px] border border-[var(--border-default)] bg-[var(--bg-surface)] hover:border-[var(--border-strong)] text-sm font-medium text-[var(--text-primary)] inline-flex items-center gap-1.5 whitespace-nowrap cursor-pointer transition-colors"
            >
              {copied ? (
                <>
                  <CheckIcon className="w-4 h-4 text-[#15803D]" />
                  <span className="text-[#15803D]">已复制链接</span>
                </>
              ) : (
                <>
                  <ShareIcon className="w-4 h-4 text-[var(--accent)]" />
                  <span>复制 PK 链接</span>
                </>
              )}
            </button>
            <button
              type="button"
              onClick={onClose}
              className="min-h-[44px] px-4 sm:px-5 rounded-[2px] bg-[#111418] hover:bg-[#272D35] text-white text-sm font-medium whitespace-nowrap shrink-0 cursor-pointer"
            >
              关闭对比
            </button>
          </div>
        </div>
      </div>
    </div>
  );
}
