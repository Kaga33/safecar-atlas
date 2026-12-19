import { effectiveSafetyTags, reportUncertain } from '../utils/fieldEvidence';
import { airbagText, hardwareEvidence, otdText, percentage, priceLabel, reviewed } from '../utils/hardwareDisplay';
import { agencyName } from '../utils/crashReportDisplay';
import { NcapBreakdown, OverseasNotice, Stars } from './OverseasNotice';
import { PriceNote } from './HardwareDetails';
import {
  BODY_LABELS,
  DATA_SOURCE_LABELS,
  SAFETY_TAG_LABELS,
  type CarModel,
  type CrashTestRecord,
} from '../types/car';
import {
  energyDisplay,
  formatMsrp,
  formatVerifiedAt,
  getSortedCrashTests,
  getPrimaryCrashTest,
  isOverseasAgency,
} from '../utils/carFilters';
import { CarSilhouette } from './CarSilhouette';
import { GradeBadge } from './GradeBadge';
import { ArrowRightIcon, CheckIcon, CompareIcon } from './Icons';
import {
  CONSENSUS_META,
  ConsensusBadge,
  DltBadge,
  EvidenceBadge,
} from './SafetyMetaBadges';

interface CarCardProps {
  car: CarModel;
  isCompared: boolean;
  compareFull: boolean;
  onToggleCompare: (id: string) => void;
  onOpenDetail: (car: CarModel, report?: CrashTestRecord) => void;
}

function renderCrashMatrix(test: CrashTestRecord) {
  if (test.agency === 'C-IASI' && test.summary) {
    const items = [
      { label: '耐撞维修', grade: test.summary.crashworthinessAndRepair },
      { label: '车内乘员', grade: test.summary.occupantSafety },
      { label: '车外行人', grade: test.summary.pedestrianSafety },
      { label: '辅助安全', grade: test.summary.safetyAssist },
    ];
    return (
      <div className="grid grid-cols-4 gap-1.5 text-center">
        {items.map((item) => (
          <div
            key={item.label}
            className="bg-[var(--bg-canvas)] rounded-[2px] py-1.5 px-1 flex flex-col items-center gap-1"
          >
            <span className="text-xs text-[var(--text-secondary)] whitespace-nowrap">
              {item.label}
            </span>
            <GradeBadge grade={item.grade} size="sm" />
          </div>
        ))}
      </div>
    );
  }

  if (test.agency === 'IIHS' && test.iihsSummary) {
    const awardColor =
      test.iihsSummary.award === 'TSP+'
        ? { bg: '#064E3B', fg: '#FEF3C7' }
        : test.iihsSummary.award === 'TSP'
          ? { bg: '#15803D', fg: '#FFFFFF' }
          : { bg: '#E5E7EB', fg: '#4B5563' };

    return (
      <div className="grid grid-cols-4 gap-1.5 text-center">
        <div className="bg-[var(--bg-canvas)] rounded-[2px] py-1.5 px-1 flex flex-col items-center gap-1">
          <span className="text-xs text-[var(--text-secondary)] whitespace-nowrap">
            年度奖项
          </span>
          <span
            className="h-6 min-w-[38px] px-1.5 rounded-[2px] font-mono-num text-xs font-bold inline-flex items-center justify-center"
            style={{ backgroundColor: awardColor.bg, color: awardColor.fg }}
          >
            {test.iihsSummary.award}
          </span>
        </div>
        <div className="bg-[var(--bg-canvas)] rounded-[2px] py-1.5 px-1 flex flex-col items-center gap-1">
          <span className="text-xs text-[var(--text-secondary)] whitespace-nowrap">
            正面偏置
          </span>
          <GradeBadge grade={test.iihsSummary.smallOverlapFront} size="sm" />
        </div>
        <div className="bg-[var(--bg-canvas)] rounded-[2px] py-1.5 px-1 flex flex-col items-center gap-1">
          <span className="text-xs text-[var(--text-secondary)] whitespace-nowrap">
            新版侧碰
          </span>
          <GradeBadge grade={test.iihsSummary.sideImpact} size="sm" />
        </div>
        <div className="bg-[var(--bg-canvas)] rounded-[2px] py-1.5 px-1 flex flex-col items-center gap-1">
          <span className="text-xs text-[var(--text-secondary)] whitespace-nowrap">
            前碰预防
          </span>
          <GradeBadge grade={test.iihsSummary.crashPrevention} size="sm" />
        </div>
      </div>
    );
  }

  return <NcapBreakdown test={test} compact />;
}

export function CarSummary({ car, title = car.model, energy, onOpenDetail }: {
  car: CarModel;
  title?: string;
  energy?: string;
  onOpenDetail?: CarCardProps['onOpenDetail'];
}) {
  const consensus =
    CONSENSUS_META[car.groupAdvice.consensusLevel] ?? CONSENSUS_META['pending-review'];
  const power = energyDisplay(car);
  const primaryTest = getPrimaryCrashTest(car);
  const otherCount = car.crashTests.length - 1;
  const euro = getSortedCrashTests(car).find(t => t.agency === 'Euro-NCAP' && t !== primaryTest);
  const { seatbelts, bodyStructure } = car.hardware;
  const overseasPrimary = primaryTest ? isOverseasAgency(primaryTest.agency) : false;
  const msrp = formatMsrp(car.price);

  const tags = effectiveSafetyTags(car);
  const visibleTags = tags.slice(0, 3);
  const extraTagCount = Math.max(0, tags.length - 3);

  return (
    <div className="p-3.5 sm:p-4 flex-1 flex flex-col gap-3">
      {/* 车名、群内共识与价格 */}
      <div className="flex items-start justify-between gap-2">
        <div className="min-w-0">
          <h2 className="text-[17px] font-bold text-[var(--text-primary)] leading-snug">
            {title}
          </h2>
          <div className="flex flex-wrap items-center gap-1.5 mt-1">
            <ConsensusBadge level={car.groupAdvice.consensusLevel} compact />
            <span className="text-xs text-[var(--text-muted)]">
              {energy ?? power.label} · {BODY_LABELS[car.bodyType]}
            </span>
          </div>
        </div>
        <div className="text-right shrink-0">
          <div className="font-mono-num text-[15px] font-bold text-[var(--text-primary)] whitespace-nowrap">
            <span className="block text-xs text-[var(--text-secondary)]">{priceLabel(car.price)}</span>
            {msrp.rangeText}
            {msrp.hasUnit && <span className="font-sans text-xs font-semibold"> 万</span>}
          </div>
          <div className="font-mono-num text-xs text-[var(--text-muted)]">{otdText(car.price)}</div>
          <div className="font-mono-num text-xs text-[var(--text-muted)] whitespace-nowrap">
            车型{car.verificationStatus === 'community-verified'
              ? formatVerifiedAt(car.verifiedAt)
              : '待核验'}
          </div>
        </div>
      </div>

      <div className="flex flex-wrap justify-between items-center gap-x-2 text-xs text-[var(--text-secondary)]">
        <span>报告来源 · {DATA_SOURCE_LABELS[car.dataSourceType]}</span>
        <PriceNote car={car} />
      </div>
      {visibleTags.length > 0 && (
        <div className="flex flex-wrap items-center gap-1">
          {visibleTags.map((tag) => (
            <span
              key={tag}
              className="px-1.5 py-0.5 rounded-[2px] bg-[var(--bg-subtle)] text-[var(--text-secondary)] text-xs font-medium whitespace-nowrap"
            >
              {!reviewed(car) && '待复核 · '}{SAFETY_TAG_LABELS[tag]}
            </span>
          ))}
          {extraTagCount > 0 && (
            <span className="px-1.5 py-0.5 rounded-[2px] bg-[var(--bg-canvas)] font-mono-num text-xs text-[var(--text-muted)] whitespace-nowrap">
              +{extraTagCount}
            </span>
          )}
        </div>
      )}

      {primaryTest ? (
        <>
          <div className="bg-[var(--bg-subtle)] rounded-[2px] px-2.5 py-2 text-xs leading-relaxed">
            <div className="flex flex-wrap items-center gap-2 font-semibold">
              {agencyName(primaryTest.agency)}
              {primaryTest.ncapScores && <Stars stars={primaryTest.ncapScores.stars} />}
              {overseasPrimary && (
                <span className="bg-[var(--overseas-warn-bg)] text-[var(--overseas-warn-fg)] px-1.5">海外测试</span>
              )}
            </div>
            <p className="font-mono-num text-[var(--text-secondary)]">
              {primaryTest.testYear} 发布 · {primaryTest.protocolVersion}
            </p>
            <p>实测版本 · {primaryTest.testedTrim || '待核实'}</p>
            {power.note && <p className="text-[var(--overseas-warn-fg)] font-semibold">{power.note}</p>}
            {onOpenDetail && otherCount > 0 && (
              <button type="button" className="min-h-11 text-left text-[var(--accent)] font-semibold cursor-pointer"
                onClick={() => onOpenDetail(car, euro)}>
                另 {otherCount} 份报告{euro && ' · 含 Euro NCAP 海外测试'}
              </button>
            )}
          </div>
          {overseasPrimary && (
            <div>
              <OverseasNotice car={car} test={primaryTest} compact />
              {onOpenDetail && <button type="button" className="min-h-11 text-xs text-[var(--accent)] font-semibold cursor-pointer"
                onClick={() => onOpenDetail(car, primaryTest)}>查看完整差异与报告</button>}
            </div>
          )}
          {reportUncertain(car, primaryTest) && <p className="text-xs">报告适用范围待核实</p>}
          {renderCrashMatrix(primaryTest)}
        </>
      ) : (
        <div className="border-l-[3px] border-[var(--untested-bar)] bg-[var(--untested-bg)] text-[var(--untested-fg)] px-3 py-2 text-xs leading-relaxed">
          <strong>{car.verificationSource === 'community-submission' && '人工投稿 · '}暂未收录对应碰撞成绩</strong>
          <p>{car.dataSourceNote}</p>
        </div>
      )}

      <div className="pt-2 border-t border-[var(--border-subtle)] text-xs space-y-2">
        <div className="flex flex-wrap gap-1">
          <span>气囊</span>
          <strong className="font-mono-num">{airbagText(car)}</strong>
        </div>
        <div>侧气帘 <EvidenceBadge value={hardwareEvidence(car, 'curtainStandard')} /></div>
        <div className="grid grid-cols-2 gap-2 font-mono-num">
          <span>高强钢铝 <strong>{percentage(bodyStructure.highStrengthSteelRatio)}</strong></span>
          <span>热成型钢 <strong>{percentage(bodyStructure.hotFormedSteelRatio)}</strong></span>
        </div>
        {[seatbelts.front, seatbelts.rear].map((spec, i) => primaryTest && !spec.trimWarning ? null : (
          <div key={i}>
            {!primaryTest && (
              <div className="flex flex-wrap items-center justify-between gap-1">
                <span>{i === 0 ? '前排' : '后排'}安全带 · {spec.type}</span>
                <DltBadge status={spec.dlt} />
              </div>
            )}
            {spec.trimWarning && <p className="text-[var(--overseas-warn-fg)]">安全带低配差异 · {spec.trimWarning}</p>}
          </div>
        ))}
      </div>

      {/* 群友一句话共识 */}
      <div
        className="border-l-[3px] px-3 py-2 text-sm leading-relaxed mt-auto [text-wrap:pretty]"
        style={{
          borderLeftColor: consensus.barColor,
          backgroundColor: consensus.bgColor,
          color: consensus.textColor,
        }}
      >
        <span className="font-bold mr-1.5">[{reviewed(car) ? consensus.label : '待复核线索'}]</span>
        <span className="text-[var(--text-primary)]">{car.groupAdvice.oneLiner}</span>
        {car.crashTests.some(t => isOverseasAgency(t.agency)) && (
          <p className="text-xs">海外结果仅供参考，国内配置请另核对。</p>
        )}
      </div>
    </div>
  );
}

export function CarCard({
  car,
  isCompared,
  compareFull,
  onToggleCompare,
  onOpenDetail,
}: CarCardProps) {
  const primaryTest = getPrimaryCrashTest(car);
  const compareDisabled = !isCompared && compareFull;

  return (
    <article
      className={`[overflow-wrap:anywhere] bg-[var(--bg-surface)] rounded-[4px] transition-shadow duration-150 flex flex-col overflow-hidden ${
        isCompared
          ? 'shadow-[0_0_0_2px_var(--accent)]'
          : 'shadow-[0_1px_3px_rgba(17,20,24,0.08),0_0_0_1px_rgba(216,221,228,0.85)] hover:shadow-[0_4px_12px_rgba(17,20,24,0.10),0_0_0_1px_var(--border-strong)]'
      }`}
    >
      {/* 顶部 3px 工业识别色带 */}
      <div
        className="h-[3px] w-full shrink-0"
        style={{
          backgroundColor: isCompared ? 'var(--accent)' : '#111418',
        }}
      />

      <CarSilhouette
        imageUrl={car.imageUrl}
        bodyType={car.bodyType}
        silhouette={car.silhouette}
        energyType={car.energyType}
        dataSourceType={car.dataSourceType}
        brand={car.brand}
        model={car.model}
        code={car.code}
        agency={primaryTest?.agency}
        testYear={primaryTest?.testYear}
        compact
      />

      <CarSummary car={car} onOpenDetail={onOpenDetail} />

      {/* 底部操作栏 */}
      <div className="px-4 py-2.5 border-t border-[var(--border-subtle)] bg-[var(--bg-surface)] flex items-center justify-between gap-2">
        <button
          type="button"
          data-testid={`toggle-compare-${car.id}`}
          aria-pressed={isCompared}
          disabled={compareDisabled}
          onClick={() => onToggleCompare(car.id)}
          className={`min-h-[44px] px-3 rounded-[2px] inline-flex items-center gap-1.5 text-sm font-medium transition-colors cursor-pointer disabled:opacity-45 disabled:cursor-not-allowed ${
            isCompared
              ? 'bg-[var(--accent)] text-white'
              : 'bg-[var(--bg-subtle)] text-[var(--text-primary)] hover:bg-[#E2E6EC]'
          }`}
        >
          {isCompared ? (
            <>
              <CheckIcon className="w-4 h-4" />
              <span>已入对比</span>
            </>
          ) : (
            <>
              <CompareIcon className="w-4 h-4" />
              <span>{compareFull ? '对比已满(3/3)' : '加入对比'}</span>
            </>
          )}
        </button>

        <button
          type="button"
          data-testid={`open-detail-${car.id}`}
          onClick={() => onOpenDetail(car)}
          className="min-h-[44px] px-3.5 rounded-[2px] inline-flex items-center gap-1.5 text-sm font-semibold text-[var(--accent)] hover:bg-[var(--accent-soft)] transition-colors cursor-pointer"
        >
          <span>{primaryTest ? '碰撞细项与避坑' : '硬件参数与避坑'}</span>
          <ArrowRightIcon className="w-4 h-4" />
        </button>
      </div>
    </article>
  );
}
