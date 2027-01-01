import { beamText, configurationRows, drivingFeatures, hasMaterial, qualifyBeltClaim, seatbeltLabel } from '../utils/configurationDisplay';
import { reportUncertain } from '../utils/fieldEvidence';
import { Fragment, useEffect, useRef, useState, type ReactNode } from 'react';
import {
  BODY_LABELS, GENERAL_PRETENSIONER, type CarModel, type CrashTestRecord, type SafetyGrade,
} from '../types/car';
import {
  energyDisplay, getPriceView, getBestNumberIds, getBestSeatbeltIds,
  getPrimaryCrashTest, getSortedCrashTests, isOverseasAgency,
} from '../utils/carFilters';
import {
  agencyName, comparableGradeIds, comparisonReport, euroFields, euroProtocol, officialReport,
} from '../utils/crashReportDisplay';
import {
  activeFields, airbagCount, airbagFields, baseAirbagCount, formatOtd, isTestedPrice, percentage, positive,
  reviewed, visibleCounts, type HardwareField,
} from '../utils/hardwareDisplay';
import { useDialogFocus } from '../utils/useDialogFocus';
import { buildShareUrl, copyToClipboard } from '../utils/urlState';
import { GradeBadge } from './GradeBadge';
import { ArrowRightIcon, CheckIcon, CloseIcon, ShareIcon } from './Icons';
import { DataSourceBadge, DltBadge, VerificationBadge } from './SafetyMetaBadges';
import { BatteryDetails, FactValue, PriceNote } from './HardwareDetails';
import { NcapBreakdown, OfficialLink, OverseasNotice, Stars } from './OverseasNotice';

interface CompareModalProps {
  open: boolean;
  cars: CarModel[];
  onClose: () => void;
  onRemoveCar: (id: string) => void;
}

interface CompareRow {
  key: string;
  group?: ReactNode;
  label: string;
  bestIds?: Set<string>;
  span?: (car: CarModel) => number;
  render: (car: CarModel) => ReactNode;
  // Use the full cell below the comparison badge, even on narrow screens.
  renderBelow?: (car: CarModel) => ReactNode;
}

const missingReport = '未收录该机构报告';
const missingScore = '分项未收录';

function ReportInfo({ car, test, peers }: {
  car: CarModel;
  test: CrashTestRecord;
  peers: (CrashTestRecord | null | undefined)[];
}) {
  const overseas = isOverseasAgency(test.agency);
  const key = officialReport(test)?.key;
  const shared = overseas && key && peers.filter(t => t && officialReport(t)?.key === key).length > 1;
  return (
    <div className="space-y-1 text-xs leading-relaxed">
      <strong>{agencyName(test.agency)} · {overseas ? '海外测试' : '国内测试'}</strong>
      <p className="font-mono-num">{test.testYear} 发布 · {test.protocolVersion}</p>
      <p>送测版 · {test.testedTrim || '待核实'}</p>
      {test.trimWarning && <p className="text-[var(--overseas-warn-fg)]">{test.trimWarning}</p>}
      {reportUncertain(car, test) && <p>报告适用范围待核实</p>}
      {shared && <strong>同一海外报告</strong>}
      <OverseasNotice car={car} test={test} />
      {test.ncapScores && <Stars stars={test.ncapScores.stars} />}
      <OfficialLink test={test} />
    </div>
  );
}

function gradeRows(cars: CarModel[]): CompareRow[] {
  const rows: CompareRow[] = [];
  const reports = cars.map(comparisonReport);
  function addGrade(
    agency: 'C-IASI' | 'IIHS', label: string,
    read: (test: CrashTestRecord) => SafetyGrade | undefined, group?: string,
  ) {
    rows.push({
      key: agency + label, label, group,
      bestIds: comparableGradeIds(cars, agency, read),
      render: car => {
        const test = comparisonReport(car);
        if (test?.agency !== agency) {
          return car.crashTests.some(t => t.agency === agency) ? '主成绩机构不同' : missingReport;
        }
        const grade = read(test);
        return grade ? <GradeBadge grade={grade} size="sm" showLabel /> : missingScore;
      },
    });
  }
  if (reports.some(t => t?.agency === 'C-IASI')) {
    if (cars.some(car => getPrimaryCrashTest(car) !== comparisonReport(car))) {
      rows.push({
        key: 'benchmark', group: 'C-IASI 对标', label: '对标版本',
        render: car => {
          const test = comparisonReport(car);
          return test?.agency === 'C-IASI' ? <ReportInfo car={car} test={test} peers={reports} /> : missingReport;
        },
      });
    }
    addGrade('C-IASI', '低速耐撞与维修', t => t.summary?.crashworthinessAndRepair, 'C-IASI 主项对标');
    addGrade('C-IASI', '车内乘员', t => t.summary?.occupantSafety);
    addGrade('C-IASI', '车外行人', t => t.summary?.pedestrianSafety);
    addGrade('C-IASI', '辅助安全', t => t.summary?.safetyAssist);
    addGrade('C-IASI', '主驾正面 25% 偏置', t => t.details?.driverSmallOverlap25, 'C-IASI 细分碰撞项目');
    addGrade('C-IASI', '副驾正面 25% 偏置', t => t.details?.passengerSmallOverlap25);
    addGrade('C-IASI', '侧面碰撞', t => t.details?.sideImpact);
    addGrade('C-IASI', '车顶强度', t => t.details?.roofStrength);
    addGrade('C-IASI', '座椅与头枕', t => t.details?.whiplashSeats);
    addGrade('C-IASI', 'AEB 车对车', t => t.details?.aebCarToCar);
    addGrade('C-IASI', 'AEB 行人/骑行者', t => t.details?.aebVulnerableRoadUsers);
  }
  if (reports.some(t => t?.agency === 'IIHS')) {
    addGrade('IIHS', '正面小偏置', t => t.iihsSummary?.smallOverlapFront, 'IIHS 主项对标');
    addGrade('IIHS', '更新中度偏置', t => t.iihsSummary?.moderateOverlapFront);
    addGrade('IIHS', '新版侧碰', t => t.iihsSummary?.sideImpact);
    addGrade('IIHS', '前碰预防', t => t.iihsSummary?.crashPrevention);
  }
  return rows;
}

function euroRows(
  cars: CarModel[], open: boolean, toggle: () => void,
  selections: Record<string, CrashTestRecord>, select: (id: string, test: CrashTestRecord) => void,
): CompareRow[] {
  const choices = new Map(cars.map(car =>
    [car.id, getSortedCrashTests(car).filter(t => t.agency === 'Euro-NCAP')]));
  const current = (car: CarModel) => {
    const tests = choices.get(car.id)!;
    return tests.find(t => t === selections[car.id]) ?? tests[0];
  };
  const peers = cars.map(current);
  if (!peers.some(Boolean)) return [];
  const rows: CompareRow[] = [{
    group: (
      <button type="button" className="min-h-11 text-[var(--accent)] cursor-pointer"
        aria-expanded={open} onClick={toggle}>
        {open ? '收起' : '查看'} Euro NCAP 分项 {open ? '−' : '+'}
      </button>
    ),
    key: 'euro', label: open ? '欧规送测版' : '欧规收录',
    render: car => {
      const test = current(car);
      if (!test) return missingReport;
      const tests = choices.get(car.id)!;
      if (!open) {
        const key = officialReport(test)?.key;
        return key && peers.filter(t => t && officialReport(t)?.key === key).length > 1
          ? '同一海外报告' : `${tests.length} 份海外报告`;
      }
      return <>
        {tests.length > 1 && tests.map((item, index) => (
          <button type="button" key={index} aria-pressed={test === item}
            onClick={() => select(car.id, item)}
            className="min-h-11 px-2 text-xs cursor-pointer aria-pressed:bg-[var(--accent-soft)]">
            Euro NCAP {item.testYear} 海外 #{index + 1}
          </button>
        ))}
        <ReportInfo car={car} test={test} peers={peers} />
        {euroProtocol(test) === 'unknown' && <p>指标口径待核实</p>}
        {euroProtocol(test) === 'traditional' && percentage(test.ncapScores?.overallRate, '') &&
          <p>综合得分率 {percentage(test.ncapScores?.overallRate)}</p>}
      </>;
    },
  }];
  if (!open) return rows;
  if (peers.some(test => test && euroProtocol(test) === 'traditional')) {
    for (const [field, label] of euroFields) {
      rows.push({
        key: 'euro-' + field, label,
        render: car => {
          const test = current(car);
          if (!test) return missingReport;
          return euroProtocol(test) === 'traditional'
            ? <strong className="font-mono-num">{percentage(test.ncapScores?.[field], missingScore)}</strong>
            : '规程不同';
        },
      });
    }
  }
  if (peers.some(test => test && euroProtocol(test) === 'new')) {
    rows.push({
      key: 'new-euro', label: '新规四项 · 档案原注',
      render: car => {
        const test = current(car);
        if (!test) return missingReport;
        return euroProtocol(test) === 'new' ? test.details?.additionalNotes : '规程不同';
      },
    });
  }
  return rows;
}

function hardwareRows(cars: CarModel[]): CompareRow[] {
  // Only share contiguous rows inside a single car's column. Other cars
  // keep their own boundaries and no equipment quotation earns a PK winner.
  function hardware(fields: Partial<Record<HardwareField, string>>): CompareRow[] {
    const columns = new Map(cars.map(car => [car, configurationRows(car, fields, true)]));
    return Object.entries(fields).map(([field, label]) => {
      const group = (car: CarModel) => columns.get(car)!.find(r => r.keys.includes(field as HardwareField))!;
      return {
        key: field, label,
        span: car => group(car).keys[0] === field ? group(car).keys.length : 0,
        render: car => <FactValue car={car} view={group(car).view} />,
      };
    });
  }
  function extraNote(car: CarModel) {
    const note = car.hardware.airbags.note;
    if (!note) return;
    const shown = configurationRows(car, airbagFields)
      .some(({ view }) => view.kind === 'excerpt' && view.quotes.includes(note));
    return shown ? undefined : note;
  }
  const rows: CompareRow[] = [
    {
      key: 'baseAirbags', label: '最低配气囊', group: '安全硬件 · 待核验与推演仅供参考',
      bestIds: getBestNumberIds(cars, car => {
        const { baseCount } = visibleCounts(car);
        return reviewed(car) && positive(baseCount) ? baseCount : null;
      }),
      render: baseAirbagCount,
    },
    { key: 'testedAirbags', label: '档案记录气囊', render: car => airbagCount(visibleCounts(car).testedCount) },
    ...hardware(airbagFields),
    ...(cars.some(extraNote) ? [{
      key: 'note', label: '补充原注',
      render: (car: CarModel) => {
        const note = extraNote(car);
        return note ? <>{!reviewed(car) && '待复核原注 · '}{note}</> : '—';
      },
    }] : []),
  ];
  for (const seat of ['front', 'rear'] as const) {
    const label = seat === 'front' ? '前排' : '后排';
    const get = (car: CarModel) => car.hardware.seatbelts[seat];
    // 后排原注可能限定座位或排数。没有结构化的同范围证据时，保留原文并仅并列展示。
    const generalRear = seat === 'rear' && cars.some(car => get(car).type === GENERAL_PRETENSIONER);
    const rearScopeUncertain = generalRear || (seat === 'rear' && cars.some(car => get(car).note));
    rows.push({
      key: seat, label: label + '安全带',
      group: rearScopeUncertain
        ? <span className="font-normal">
            {generalRear ? '后排预紧的适用座位请按各车说明核对，中间座需另查。' : '后排预紧通常指左右外侧，中间座看各车说明。'}
            座位范围可能不同，安全带和动态锁舌（DLT）暂不判优。
          </span>
        : undefined,
      bestIds: rearScopeUncertain ? undefined : getBestSeatbeltIds(cars, get),
      render: car => {
        const spec = get(car);
        return <>
          <strong>{seatbeltLabel(spec, seat, car.evidenceImages)}</strong>
          {spec.trimWarning && <p className="text-[var(--overseas-warn-fg)]">{spec.trimWarning}</p>}
          {hasMaterial(spec.note) && <p className="mt-1 text-[var(--text-secondary)]">{qualifyBeltClaim(car, spec.note)}</p>}
        </>;
      },
    }, {
      key: seat + '-dlt', label: label + ' DLT',
      bestIds: getBestNumberIds(cars, car => {
        const spec = get(car);
        if (rearScopeUncertain || !reviewed(car) || spec.trimWarning) return null;
        return spec.dlt === 'yes' ? 1 : spec.dlt === 'no' ? 0 : null;
      }),
      render: car => <DltBadge status={get(car).dlt} />,
    });
  }
  return [
    ...rows,
    ...(cars.some(drivingFeatures) ? [{
      key: 'driverFunctions', label: '原档列明的辅助功能',
      render: (car: CarModel) => drivingFeatures(car) || '未单列',
    }] : []),
    ...hardware(activeFields),
    { key: 'frontBeam', label: '前防撞梁', render: car => beamText(car.hardware.bodyStructure.frontBumperMaterial) },
    { key: 'rearBeam', label: '后防撞梁', render: car => beamText(car.hardware.bodyStructure.rearBumperMaterial) },
    { key: 'battery', label: '动力电池', render: car => <BatteryDetails car={car} /> },
    {
      key: 'advice', label: '版本怎么选', group: '选购建议',
      render: car => <>{!reviewed(car) && '待复核线索 · '}{car.groupAdvice.recommendedTrim || '待群友补充'}</>,
    },
    {
      key: 'pitfalls', label: '买前留意',
      render: car => car.groupAdvice.pitfalls.length ? <>
        {!reviewed(car) && <strong>待复核线索</strong>}
        <ul className="space-y-1 list-disc pl-4">
          {car.groupAdvice.pitfalls.map((item, i) => <li key={i}>{item}</li>)}
        </ul>
      </> : '未记录',
    },
  ];
}

export function CompareModal({
  open,
  cars,
  onClose,
  onRemoveCar,
}: CompareModalProps) {
  const dialog = useDialogFocus(open && cars.length >= 2);
  const [euroOpen, setEuroOpen] = useState<boolean>();
  const [selections, setSelections] = useState<Record<string, CrashTestRecord>>({});
  useEffect(() => {
    if (!open) {
      setEuroOpen(undefined);
      setSelections({});
    }
  }, [open]);
  const scrollContainerRef = useRef<HTMLDivElement>(null);
  const [copied, setCopied] = useState(false);
  const [scrolledRight, setScrolledRight] = useState(false);

  useEffect(() => {
    setCopied(false);
    setScrolledRight(false);
    const el = scrollContainerRef.current;
    if (!el) return;
    el.scrollLeft = 0;
    if (cars.length !== 3) return;
    // Native table snapping can restore a previous row when a new swipe starts.
    // Settle only the horizontal axis, after the gesture or momentum has ended.
    let settle: number | undefined;
    let touching = false;
    const defer = () => {
      // A trackpad can emit a separate scrollend for each small step.
      window.clearTimeout(settle);
      const end = el.scrollWidth - el.clientWidth;
      if (touching || el.scrollLeft <= 1 || el.scrollLeft >= end - 1) return;
      settle = window.setTimeout(() => {
        el.scrollLeft = el.scrollLeft > end / 2 ? end : 0;
      }, 160);
    };
    const onTouch = (event: TouchEvent) => {
      touching = event.touches.length > 0;
      defer();
    };
    el.addEventListener('scroll', defer);
    el.addEventListener('touchstart', onTouch, { passive: true });
    el.addEventListener('touchend', onTouch);
    el.addEventListener('touchcancel', onTouch);
    window.addEventListener('resize', defer);
    return () => {
      window.clearTimeout(settle);
      el.removeEventListener('scroll', defer);
      el.removeEventListener('touchstart', onTouch);
      el.removeEventListener('touchend', onTouch);
      el.removeEventListener('touchcancel', onTouch);
      window.removeEventListener('resize', defer);
    };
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

  const primary = cars.map(getPrimaryCrashTest);
  const expanded = euroOpen ?? primary.some(t => t?.agency === 'Euro-NCAP');
  const rows: CompareRow[] = [
    {
      key: 'msrp', group: '价格与车型资料', label: '指导价',
      bestIds: getBestNumberIds(cars, car => {
        const { msrpMin, msrpMax } = car.price;
        return reviewed(car) && !isTestedPrice(car.price) && positive(msrpMin) && positive(msrpMax) && msrpMin < msrpMax
          ? msrpMin : null;
      }, 'min'),
      render: car => <p>{getPriceView(car.price).label}</p>,
      renderBelow: car => {
        const price = getPriceView(car.price);
        const otd = formatOtd(car.price);
        return <>
          {price.tested ? <>
            <p>{price.amount}</p>
            <p className="mt-1 text-[var(--text-secondary)]">
              {price.tested.source}送测车<span className="inline-block">指导价</span>{' '}
              <span className="inline-block max-w-full font-mono-num">{price.tested.amount}</span>
            </p>
          </> : <strong className="font-mono-num">{price.amount}</strong>}
          {otd && <p>{otd.label} <span className="inline-block max-w-full font-mono-num">{otd.amount}</span></p>}
          <PriceNote car={car} />
        </>;
      },
    },
    {
      key: 'verification', label: '核验状态',
      render: car => <VerificationBadge car={car} />,
    },
    { key: 'source', label: '报告来源', render: car => <DataSourceBadge type={car.dataSourceType} compact /> },
    {
      key: 'type', label: '能源 / 车身',
      render: car => {
        const power = energyDisplay(car);
        return <>
          {power.label} · {BODY_LABELS[car.bodyType]}
          {power.note && <p className="text-[var(--overseas-warn-fg)]">{power.note}</p>}
        </>;
      },
    },
    {
      key: 'primary', label: '主测版本', group: '主成绩速览 · NCAP 星级与百分比仅并列展示',
      render: car => {
        const test = getPrimaryCrashTest(car);
        if (!test) return '未收录碰撞报告';
        return <>
          <ReportInfo car={car} test={test} peers={primary} />
          {car.crashTests.length > 1 && <p>另 {car.crashTests.length - 1} 份报告</p>}
          {test.agency === 'C-NCAP' && <div className="[&_.grid]:grid-cols-1 lg:[&_.grid]:grid-cols-3">
            <NcapBreakdown test={test} compact />
          </div>}
          {test.agency === 'IIHS' && test.iihsSummary &&
            <strong>年度奖项 · {test.iihsSummary.award === 'None' ? '未获奖' : test.iihsSummary.award}</strong>}
          {test.agency === 'C-IASI' && test.summary && (
            <div className="flex flex-wrap gap-1 mt-1">
              {(['crashworthinessAndRepair', 'occupantSafety', 'pedestrianSafety', 'safetyAssist'] as const)
                .map((field, i) => <span key={field}>
                  {['维修', '乘员', '行人', '辅助'][i]} <GradeBadge grade={test.summary![field]} size="sm" />
                </span>)}
            </div>
          )}
        </>;
      },
    },
    ...euroRows(cars, expanded, () => setEuroOpen(!expanded), selections,
      (id, test) => setSelections(prev => ({ ...prev, [id]: test }))),
    ...gradeRows(cars),
    ...hardwareRows(cars),
  ];

  const handleToggleHorizontalScroll = () => {
    const el = scrollContainerRef.current;
    if (!el) return;
    el.scrollTo({
      left: scrolledRight ? 0 : el.scrollWidth - el.clientWidth,
      behavior: window.matchMedia('(prefers-reduced-motion: reduce)').matches ? 'instant' : 'smooth',
    });
  };

  const handleTableScroll = () => {
    const el = scrollContainerRef.current;
    if (!el) return;
    setScrolledRight(el.scrollLeft > (el.scrollWidth - el.clientWidth) / 2);
  };

  return (
    <div
      className="fixed inset-0 z-50 flex items-center justify-center p-0 md:p-6 bg-[#111418]/65"
      ref={dialog}
      role="dialog"
      aria-modal="true"
      aria-labelledby="compare-modal-title"
      onClick={(e) => {
        if (e.target === e.currentTarget) onClose();
      }}
    >
      <div className="w-full min-w-0 max-w-[1080px] h-[100dvh] md:h-auto md:max-h-[92dvh] bg-[var(--bg-surface)] md:border border-[var(--border-default)] rounded-none md:rounded-[4px] shadow-[0_20px_50px_rgba(17,20,24,0.25)] flex flex-col animate-slide-up">
        {/* 固定标题栏 */}
        <div className="shrink-0 px-4 md:px-6 py-3 [@media(max-height:480px)]:py-1 border-b border-[var(--border-default)] flex items-center justify-between gap-3">
          <div className="min-w-0">
            <h2
              id="compare-modal-title"
              className="text-base sm:text-lg font-bold text-[var(--text-primary)]"
            >
              多车安全横向 PK 矩阵
            </h2>
            <p className="text-xs leading-relaxed text-[var(--text-muted)] mt-0.5">
              不同机构、年份或规程仅并列展示，不判优。浅绿「优」仅标同口径、整行资料明确的领先项。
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
          <div className="min-[540px]:hidden shrink-0 px-4 py-1.5 bg-[var(--accent-soft)] border-b border-[var(--border-default)] flex items-center justify-between gap-2 text-xs">
            <span className="text-[#1E3A8A] font-medium truncate">
              {scrolledRight
                ? `已滑至第 3 台：${cars[2].model}`
                : `共 3 台对比 · 第 3 台：${cars[2].model}`}
            </span>
            <button
              type="button"
              onClick={handleToggleHorizontalScroll}
              className="min-h-11 inline-flex items-center gap-1 font-semibold text-[var(--accent)] shrink-0 cursor-pointer"
            >
              <span>{scrolledRight ? '← 回到第1台' : '查看第3台'}</span>
              {!scrolledRight && <ArrowRightIcon className="w-3.5 h-3.5" />}
            </button>
          </div>
        )}

        {/* 唯一可滚动正文区 */}
        <div
          ref={scrollContainerRef}
          role="region"
          aria-label="车型对比表"
          tabIndex={0}
          onKeyDown={event => {
            if (event.target !== event.currentTarget || event.altKey || event.ctrlKey || event.metaKey || event.shiftKey) return;
            if (event.key !== 'ArrowLeft' && event.key !== 'ArrowRight') return;
            const el = event.currentTarget;
            if (el.scrollWidth <= el.clientWidth) return;
            event.preventDefault();
            el.scrollLeft = event.key === 'ArrowLeft' ? 0 : el.scrollWidth - el.clientWidth;
          }}
          onScroll={handleTableScroll}
          className="flex-1 overflow-auto relative scroll-pt-32 [overflow-anchor:none] min-[540px]:[scrollbar-gutter:stable] max-[540px]:scroll-pl-[84px]"
        >
          {/* Keep two full cars beside the sticky 84px axis. A third column adds half the remaining width. */}
          <table className={`w-full table-fixed [overflow-wrap:anywhere] border-collapse text-xs sm:text-sm ${cars.length === 3 ? 'max-[540px]:w-[calc(150%-42px)]' : ''}`}>
            <thead className="sticky top-0 z-20 bg-[var(--bg-surface)] border-b border-[var(--border-default)]">
              <tr>
                <th
                  scope="col"
                  className="sticky left-0 z-30 w-[84px] md:w-[128px] lg:w-[190px] bg-[var(--bg-subtle)] text-left px-2 md:px-3 py-2.5 text-xs font-bold text-[var(--text-secondary)] border-r border-[var(--border-default)]"
                >
                  对比维度
                </th>
                {cars.map((car) => (
                  <th
                    key={car.id}
                    scope="col"
                    className="text-left px-2 md:px-3.5 py-2.5 [@media(max-height:480px)]:py-1 bg-[var(--bg-surface)] border-r last:border-r-0 border-[var(--border-subtle)] break-words"
                  >
                    <div className="flex items-start justify-between gap-1.5">
                      <div className="min-w-0">
                        <div className="font-mono-num text-xs text-[var(--text-muted)]">
                          {car.code}
                        </div>
                        <div className="text-xs md:text-sm lg:text-base font-bold text-[var(--text-primary)] leading-snug">
                          {car.model}
                        </div>
                      </div>
                      {cars.length > 2 && (
                        <button
                          type="button"
                          onClick={() => {
                            dialog.current?.querySelector('button')?.focus({ preventScroll: true });
                            onRemoveCar(car.id);
                          }}
                          aria-label={`移出对比 ${car.model}`}
                          className="w-11 h-11 inline-flex items-center justify-center text-[var(--text-muted)] hover:text-[var(--text-primary)] shrink-0 cursor-pointer"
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
                        <span className="sticky left-2 sm:left-3 inline-block max-[540px]:max-w-[calc(100vw-1rem)]">
                          {row.group}
                        </span>
                      </th>
                    </tr>
                  )}
                  <tr className="border-b border-[var(--border-subtle)]">
                    <th
                      scope="row"
                      className="sticky left-0 z-10 bg-[var(--bg-canvas)] text-left px-2 md:px-3 py-2.5 text-xs font-medium text-[var(--text-secondary)] border-r border-[var(--border-default)] align-top"
                    >
                      {row.label}
                    </th>
                    {cars.map((car) => {
                      const span = row.span?.(car) ?? 1;
                      if (!span) return null;
                      const isBest = row.bestIds?.has(car.id);
                      return (
                        <td
                          key={car.id}
                          rowSpan={span > 1 ? span : undefined}
                          className={`px-2 md:px-3.5 py-2.5 align-top border-r last:border-r-0 border-[var(--border-subtle)] break-words ${
                            isBest ? 'bg-[#ECFDF5]' : 'bg-[var(--bg-surface)]'
                          }`}
                        >
                          <div className="flex flex-wrap items-start justify-between gap-1.5">
                            <div className="min-w-0 flex-1">{row.render(car)}</div>
                            {isBest && (
                              <span className="shrink-0 px-1.5 py-0.5 rounded-[2px] bg-[#15803D] text-white text-xs font-bold leading-none">
                                优
                              </span>
                            )}
                          </div>
                          {row.renderBelow?.(car)}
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
        <div className="shrink-0 px-3.5 md:px-6 py-3 [@media(max-height:480px)]:py-1 border-t border-[var(--border-default)] bg-[var(--bg-surface)] flex items-center justify-between gap-2">
          <span className="text-xs text-[var(--text-muted)] leading-snug">
            <span className="hidden sm:inline">对比 </span>
            <span className="font-mono-num font-semibold text-[var(--text-primary)]">{cars.length}</span> 台{cars.length === 3 && <span className="min-[540px]:hidden"> · 可横滑</span>}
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
