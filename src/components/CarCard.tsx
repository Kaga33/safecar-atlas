import {
  BODY_LABELS,
  ENERGY_LABELS,
  SAFETY_TAG_LABELS,
  type CarModel,
  type CrashTestRecord,
} from '../types/car';
import {
  formatMsrp,
  formatVerifiedAt,
  getCurtainAirbagStatus,
  getPrimaryCrashTest,
  isOverseasAgency,
} from '../utils/carFilters';
import { CarSilhouette } from './CarSilhouette';
import { GradeBadge } from './GradeBadge';
import { AlertIcon, ArrowRightIcon, CheckIcon, CompareIcon } from './Icons';
import {
  CONSENSUS_META,
  ConsensusBadge,
  DltBadge,
  formatNcapStars,
  getNcapStarStyle,
} from './SafetyMetaBadges';

interface CarCardProps {
  car: CarModel;
  isCompared: boolean;
  compareFull: boolean;
  onToggleCompare: (id: string) => void;
  onOpenDetail: (car: CarModel) => void;
}

function renderCrashMatrix(test: CrashTestRecord) {
  if (test.summary) {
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

  if (test.iihsSummary) {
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

  if (test.ncapScores) {
    const { stars, occupantRate, pedestrianRate, activeSafetyRate } = test.ncapScores;
    const starStyle = getNcapStarStyle(stars);
    return (
      <div className="grid grid-cols-4 gap-1.5 text-center">
        <div className="bg-[var(--bg-canvas)] rounded-[2px] py-1.5 px-1 flex flex-col items-center gap-1">
          <span className="text-xs text-[var(--text-secondary)] whitespace-nowrap">
            星级评定
          </span>
          <span
            className="h-6 min-w-[38px] px-1.5 rounded-[2px] font-mono-num text-xs font-bold inline-flex items-center justify-center"
            style={{
              backgroundColor: starStyle.bg,
              color: starStyle.fg,
              border: starStyle.border ? `1px solid ${starStyle.border}` : undefined,
            }}
          >
            {formatNcapStars(stars)}
          </span>
        </div>
        <div className="bg-[var(--bg-canvas)] rounded-[2px] py-1.5 px-1 flex flex-col items-center gap-1">
          <span className="text-xs text-[var(--text-secondary)] whitespace-nowrap">
            乘员保护
          </span>
          <span className="h-6 inline-flex items-center font-mono-num text-xs font-bold text-[var(--text-primary)]">
            {occupantRate}%
          </span>
        </div>
        <div className="bg-[var(--bg-canvas)] rounded-[2px] py-1.5 px-1 flex flex-col items-center gap-1">
          <span className="text-xs text-[var(--text-secondary)] whitespace-nowrap">
            行人保护
          </span>
          <span className="h-6 inline-flex items-center font-mono-num text-xs font-bold text-[var(--text-primary)]">
            {pedestrianRate}%
          </span>
        </div>
        <div className="bg-[var(--bg-canvas)] rounded-[2px] py-1.5 px-1 flex flex-col items-center gap-1">
          <span className="text-xs text-[var(--text-secondary)] whitespace-nowrap">
            主动安全
          </span>
          <span className="h-6 inline-flex items-center font-mono-num text-xs font-bold text-[var(--text-primary)]">
            {activeSafetyRate}%
          </span>
        </div>
      </div>
    );
  }

  return null;
}

export function CarCard({
  car,
  isCompared,
  compareFull,
  onToggleCompare,
  onOpenDetail,
}: CarCardProps) {
  const consensus =
    CONSENSUS_META[car.groupAdvice.consensusLevel] ?? CONSENSUS_META['pending-review'];
  const primaryTest = getPrimaryCrashTest(car);
  const extraAgencyCount = Math.max(0, car.crashTests.length - 1);
  const { airbags, seatbelts, bodyStructure } = car.hardware;
  const compareDisabled = !isCompared && compareFull;
  const baseAirbags = typeof airbags.baseCount === 'number' ? airbags.baseCount : 0;
  const testedAirbags = typeof airbags.testedCount === 'number' ? airbags.testedCount : 0;
  const curtainStatus = getCurtainAirbagStatus(airbags);
  const hasAirbagCut =
    testedAirbags > 0 &&
    ((baseAirbags > 0 && baseAirbags < testedAirbags) || !airbags.curtainStandard);
  const overseasPrimary = primaryTest ? isOverseasAgency(primaryTest.agency) : false;
  const msrp = formatMsrp(car.price);

  const highTrimLabel = primaryTest ? '送测' : '高配';
  const seatbeltWarnings = [
    seatbelts.front.trimWarning,
    seatbelts.rear.trimWarning,
  ].filter((w): w is string => Boolean(w && w.trim()));

  const curtainReminderText =
    curtainStatus === 'short'
      ? `侧气帘提醒：全系 ${baseAirbags} 气囊（已核实为短气帘，非完整贯穿）`
      : curtainStatus === 'none'
        ? `侧气帘提醒：全系 ${baseAirbags} 气囊（无侧气帘）`
        : curtainStatus === 'high-trim-only'
          ? '侧气帘提醒：低配未标配贯穿侧气帘'
          : `侧气帘提醒：全系 ${baseAirbags} 气囊（侧气帘覆盖待核实）`;

  const airbagWarningText =
    baseAirbags > 0 && baseAirbags < testedAirbags
      ? `气囊低配差异：最低配 ${baseAirbags} 个（${highTrimLabel} ${testedAirbags} 个）`
      : baseAirbags <= 0 && testedAirbags > 0
        ? `气囊低配差异：低配未知（${highTrimLabel} ${testedAirbags} 个）`
        : !airbags.curtainStandard
          ? curtainReminderText
          : `气囊配置：${baseAirbags} 个全系标配`;

  const airbagCompactText =
    baseAirbags <= 0 && testedAirbags <= 0
      ? '未知'
      : baseAirbags <= 0
        ? `高配 ${testedAirbags} 个`
        : testedAirbags <= 0 || baseAirbags === testedAirbags
          ? `${baseAirbags} 个`
          : `低${baseAirbags}/高${testedAirbags} 个`;

  const visibleTags = car.safetyTags.slice(0, 3);
  const extraTagCount = Math.max(0, car.safetyTags.length - 3);

  return (
    <article
      className={`bg-[var(--bg-surface)] rounded-[4px] transition-shadow duration-150 flex flex-col overflow-hidden ${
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

      <div className="p-3.5 sm:p-4 flex-1 flex flex-col gap-3">
        {/* 车名、群内共识与价格 */}
        <div className="flex items-start justify-between gap-2">
          <div className="min-w-0">
            <h2 className="text-[17px] font-bold text-[var(--text-primary)] leading-snug">
              {car.model}
            </h2>
            <div className="flex flex-wrap items-center gap-1.5 mt-1">
              <ConsensusBadge level={car.groupAdvice.consensusLevel} compact />
              <span className="text-xs text-[var(--text-muted)] whitespace-nowrap">
                {ENERGY_LABELS[car.energyType]} · {BODY_LABELS[car.bodyType]}
              </span>
            </div>
          </div>
          <div className="text-right shrink-0">
            <div className="font-mono-num text-[15px] font-bold text-[var(--text-primary)] whitespace-nowrap">
              {msrp.rangeText}
              {msrp.hasUnit && <span className="font-sans text-xs font-semibold"> 万</span>}
            </div>
            {typeof car.price.referenceOtdMin === 'number' &&
              typeof car.price.referenceOtdMax === 'number' && (
                <div className="font-mono-num text-xs text-[var(--text-muted)] whitespace-nowrap">
                  落地约 {car.price.referenceOtdMin.toFixed(1)}–{car.price.referenceOtdMax.toFixed(1)} 万
                </div>
              )}
            <div className="font-mono-num text-xs text-[var(--text-muted)] whitespace-nowrap">
              {car.verificationStatus === 'community-verified'
                ? formatVerifiedAt(car.verifiedAt)
                : '待核验'}
            </div>
          </div>
        </div>

        {/* 客观硬核标签 */}
        {visibleTags.length > 0 && (
          <div className="flex flex-wrap items-center gap-1">
            {visibleTags.map((tag) => (
              <span
                key={tag}
                className="px-1.5 py-0.5 rounded-[2px] bg-[var(--bg-subtle)] text-[var(--text-secondary)] text-xs font-medium whitespace-nowrap"
              >
                {SAFETY_TAG_LABELS[tag]}
              </span>
            ))}
            {extraTagCount > 0 && (
              <span className="px-1.5 py-0.5 rounded-[2px] bg-[var(--bg-canvas)] font-mono-num text-xs text-[var(--text-muted)] whitespace-nowrap">
                +{extraTagCount}
              </span>
            )}
          </div>
        )}

        {/* 碰撞测试区 / 未测车型专属态 */}
        {primaryTest ? (
          <>
            <div className="bg-[var(--bg-subtle)] rounded-[2px] px-2.5 py-2 text-xs leading-relaxed">
              <div className="flex items-center justify-between gap-2">
                <span className="font-mono-num text-[var(--text-muted)]">
                  {primaryTest.agency} · {primaryTest.testYear}测 · {primaryTest.protocolVersion}
                </span>
                {extraAgencyCount > 0 && (
                  <span className="px-1.5 py-0.5 rounded-[2px] bg-[var(--accent-soft)] text-[var(--accent)] font-mono-num text-xs font-semibold whitespace-nowrap">
                    +{extraAgencyCount} 项其他机构
                  </span>
                )}
              </div>
              <div className="font-medium text-[var(--text-primary)] mt-0.5 [text-wrap:pretty]">
                实测：{primaryTest.testedTrim || '未知（待群友补充）'}
              </div>
              {hasAirbagCut && (
                <div className="mt-1 flex items-start gap-1 text-[#B91C1C] font-semibold">
                  <AlertIcon className="w-3.5 h-3.5 shrink-0 mt-0.5" />
                  <span>{airbagWarningText}</span>
                </div>
              )}
              {seatbeltWarnings.map((warning) => (
                <div
                  key={warning}
                  className="mt-1 flex items-start gap-1 text-[#B91C1C] font-semibold"
                >
                  <AlertIcon className="w-3.5 h-3.5 shrink-0 mt-0.5" />
                  <span>安全带低配差异：{warning}</span>
                </div>
              ))}
            </div>

            {overseasPrimary && (
              <div
                className="border-l-[3px] px-2.5 py-2 text-xs leading-relaxed"
                style={{
                  borderLeftColor: 'var(--overseas-warn-bar)',
                  backgroundColor: 'var(--overseas-warn-bg)',
                  color: 'var(--overseas-warn-fg)',
                }}
              >
                <div className="font-bold flex items-center gap-1">
                  <AlertIcon className="w-3.5 h-3.5 shrink-0" />
                  <span>海外版成绩 · 请核对国产版差异</span>
                </div>
                {primaryTest.domesticDiffNote && (
                  <p className="mt-0.5 text-[var(--text-secondary)] line-clamp-2">
                    {primaryTest.domesticDiffNote}
                  </p>
                )}
              </div>
            )}

            <div>
              {renderCrashMatrix(primaryTest)}

              {/* 硬件速览数字条 */}
              <div className="mt-2.5 pt-2.5 border-t border-[var(--border-subtle)] grid grid-cols-3 gap-2 text-xs">
                <div className="min-w-0">
                  <div className="text-[var(--text-muted)]">全系气囊</div>
                  <div className="font-mono-num font-semibold text-[var(--text-primary)] truncate">
                    {airbagCompactText}
                  </div>
                </div>
                <div className="min-w-0">
                  <div className="text-[var(--text-muted)]">高强钢铝</div>
                  <div className="font-mono-num font-semibold text-[var(--text-primary)]">
                    {typeof bodyStructure.highStrengthSteelRatio === 'number'
                      ? `${bodyStructure.highStrengthSteelRatio}%`
                      : '未公布'}
                  </div>
                </div>
                <div className="min-w-0">
                  <div className="text-[var(--text-muted)]">热成型钢</div>
                  <div className="font-mono-num font-semibold text-[var(--text-primary)]">
                    {typeof bodyStructure.hotFormedSteelRatio === 'number'
                      ? `${bodyStructure.hotFormedSteelRatio}%`
                      : '未公布'}
                  </div>
                </div>
              </div>
            </div>
          </>
        ) : (
          <div className="space-y-2.5">
            <div
              className="border-l-[3px] px-3 py-2 text-xs leading-relaxed"
              style={{
                borderLeftColor: 'var(--untested-bar)',
                backgroundColor: 'var(--untested-bg)',
                color: 'var(--untested-fg)',
              }}
            >
              <div className="font-bold">暂无官方碰撞测试 · 基于硬件与公开资料</div>
              {car.dataSourceNote && (
                <p className="mt-0.5 text-[var(--text-secondary)] line-clamp-2">
                  {car.dataSourceNote}
                </p>
              )}
            </div>

            {/* 未测车型将视觉重心留给气囊、钢材与安全带参数 */}
            <div className="bg-[var(--bg-canvas)] rounded-[2px] p-2.5 space-y-2">
              <div className="grid grid-cols-3 gap-2 text-xs">
                <div className="min-w-0">
                  <div className="text-[var(--text-muted)]">全系气囊</div>
                  <div className="font-mono-num font-bold text-[var(--text-primary)]">
                    {airbagCompactText}
                  </div>
                </div>
                <div className="min-w-0">
                  <div className="text-[var(--text-muted)]">高强钢铝</div>
                  <div className="font-mono-num font-bold text-[var(--text-primary)]">
                    {typeof bodyStructure.highStrengthSteelRatio === 'number'
                      ? `${bodyStructure.highStrengthSteelRatio}%`
                      : '未公布'}
                  </div>
                </div>
                <div className="min-w-0">
                  <div className="text-[var(--text-muted)]">热成型钢</div>
                  <div className="font-mono-num font-bold text-[var(--text-primary)]">
                    {typeof bodyStructure.hotFormedSteelRatio === 'number'
                      ? `${bodyStructure.hotFormedSteelRatio}%`
                      : '未公布'}
                  </div>
                </div>
              </div>
              <div className="pt-2 border-t border-[var(--border-subtle)] space-y-1 text-xs">
                <div className="flex items-center justify-between gap-2">
                  <span className="text-[var(--text-secondary)]">
                    前排安全带：<strong className="text-[var(--text-primary)]">{seatbelts.front.type}</strong>
                  </span>
                  <DltBadge status={seatbelts.front.dlt} />
                </div>
                <div className="flex items-center justify-between gap-2">
                  <span className="text-[var(--text-secondary)]">
                    后排安全带：<strong className="text-[var(--text-primary)]">{seatbelts.rear.type}</strong>
                  </span>
                  <DltBadge status={seatbelts.rear.dlt} />
                </div>
                {(hasAirbagCut || seatbeltWarnings.length > 0) && (
                  <div className="pt-2 border-t border-[var(--border-subtle)] space-y-1 text-xs">
                    {hasAirbagCut && (
                      <div className="flex items-start gap-1 text-[#B91C1C] font-semibold leading-relaxed">
                        <AlertIcon className="w-3.5 h-3.5 shrink-0 mt-0.5" />
                        <span>{airbagWarningText}</span>
                      </div>
                    )}
                    {seatbeltWarnings.map((warning) => (
                      <div
                        key={warning}
                        className="flex items-start gap-1 text-[#B91C1C] font-semibold leading-relaxed"
                      >
                        <AlertIcon className="w-3.5 h-3.5 shrink-0 mt-0.5" />
                        <span>安全带低配差异：{warning}</span>
                      </div>
                    ))}
                  </div>
                )}
              </div>
            </div>
          </div>
        )}

        {/* 群友一句话共识 */}
        <div
          className="border-l-[3px] px-3 py-2 text-sm leading-relaxed mt-auto [text-wrap:pretty]"
          style={{
            borderLeftColor: consensus.barColor,
            backgroundColor: consensus.bgColor,
            color: consensus.textColor,
          }}
        >
          <span className="font-bold mr-1.5">[{consensus.label}]</span>
          <span className="text-[var(--text-primary)]">{car.groupAdvice.oneLiner}</span>
        </div>
      </div>

      {/* 底部操作栏 */}
      <div className="px-4 py-2.5 border-t border-[var(--border-subtle)] bg-[var(--bg-surface)] flex items-center justify-between gap-2">
        <button
          type="button"
          data-testid={`toggle-compare-${car.id}`}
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
