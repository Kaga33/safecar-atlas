import { useEffect, useState } from 'react';
import { SUBMISSION_FORM_URL } from '../config/links';
import {
  BODY_LABELS,
  ENERGY_LABELS,
  EVIDENCE_CATEGORY_LABELS,
  REFERENCE_LINK_TYPE_LABELS,
  SAFETY_TAG_LABELS,
  type CarModel,
  type CrashTestRecord,
  type SafetyGrade,
} from '../types/car';
import {
  formatMsrp,
  formatVerifiedAt,
  getCurtainAirbagStatus,
  getSortedCrashTests,
  isOverseasAgency,
} from '../utils/carFilters';
import { buildShareUrl, copyToClipboard } from '../utils/urlState';
import { GradeBadge } from './GradeBadge';
import {
  AlertIcon,
  CheckIcon,
  ChevronDownIcon,
  CloseIcon,
  CompareIcon,
  ExternalLinkIcon,
  PlusSquareIcon,
  SeatbeltIcon,
  ShareIcon,
  ShieldIcon,
} from './Icons';
import {
  CONSENSUS_META,
  ConsensusBadge,
  DataSourceBadge,
  DltBadge,
  formatNcapStars,
  getNcapStarStyle,
} from './SafetyMetaBadges';

interface CarDetailDrawerProps {
  car: CarModel | null;
  isCompared: boolean;
  compareFull: boolean;
  onClose: () => void;
  onToggleCompare: (id: string) => void;
}

function renderActiveTestOverview(test: CrashTestRecord) {
  if (test.summary) {
    const items = [
      { label: '耐撞与维修', grade: test.summary.crashworthinessAndRepair },
      { label: '车内乘员安全', grade: test.summary.occupantSafety },
      { label: '车外行人安全', grade: test.summary.pedestrianSafety },
      { label: '车辆辅助安全', grade: test.summary.safetyAssist },
    ];
    return (
      <div className="space-y-2">
        <h3 className="text-sm font-bold text-[var(--text-primary)] pb-1 border-b border-[var(--border-subtle)]">
          C-IASI 四大主项碰撞评级
        </h3>
        <div className="grid grid-cols-2 sm:grid-cols-4 gap-2">
          {items.map((item) => (
            <div
              key={item.label}
              className="bg-[var(--bg-canvas)] rounded-[2px] p-2.5 flex flex-col items-start gap-1.5"
            >
              <span className="text-xs text-[var(--text-secondary)]">{item.label}</span>
              <GradeBadge grade={item.grade} size="md" showLabel />
            </div>
          ))}
        </div>
      </div>
    );
  }

  if (test.iihsSummary) {
    const awardBg =
      test.iihsSummary.award === 'TSP+'
        ? { bg: '#064E3B', fg: '#FEF3C7', text: 'Top Safety Pick+' }
        : test.iihsSummary.award === 'TSP'
          ? { bg: '#15803D', fg: '#FFFFFF', text: 'Top Safety Pick' }
          : { bg: '#E5E7EB', fg: '#4B5563', text: '未获年度奖' };

    const items: { label: string; grade: SafetyGrade }[] = [
      { label: '正面小偏置', grade: test.iihsSummary.smallOverlapFront },
      { label: '更新中度偏置', grade: test.iihsSummary.moderateOverlapFront },
      { label: '新版侧碰', grade: test.iihsSummary.sideImpact },
      { label: '前碰预防', grade: test.iihsSummary.crashPrevention },
    ];

    return (
      <div className="space-y-2.5">
        <div className="flex flex-wrap items-center justify-between gap-2 pb-1 border-b border-[var(--border-subtle)]">
          <h3 className="text-sm font-bold text-[var(--text-primary)]">
            IIHS 年度评定与核心分项
          </h3>
          <span
            className="px-2 py-0.5 rounded-[2px] font-mono-num text-xs font-bold"
            style={{ backgroundColor: awardBg.bg, color: awardBg.fg }}
          >
            {test.iihsSummary.award} · {awardBg.text}
          </span>
        </div>
        <div className="grid grid-cols-2 sm:grid-cols-4 gap-2">
          {items.map((item) => (
            <div
              key={item.label}
              className="bg-[var(--bg-canvas)] rounded-[2px] p-2.5 flex flex-col items-start gap-1.5"
            >
              <span className="text-xs text-[var(--text-secondary)]">{item.label}</span>
              <GradeBadge grade={item.grade} size="md" showLabel />
            </div>
          ))}
        </div>
      </div>
    );
  }

  if (test.ncapScores) {
    const ncap = test.ncapScores;
    const starStyle = getNcapStarStyle(ncap.stars);
    const rateCards = [
      { label: '成人/乘员保护', value: ncap.occupantRate },
      typeof ncap.childOccupantRate === 'number'
        ? { label: '儿童乘员保护', value: ncap.childOccupantRate }
        : { label: '综合得分率', value: ncap.overallRate ?? ncap.occupantRate },
      { label: '车外行人/VRU', value: ncap.pedestrianRate },
      { label: '主动安全辅助', value: ncap.activeSafetyRate },
    ];

    return (
      <div className="space-y-2.5">
        <div className="flex flex-wrap items-center justify-between gap-2 pb-1 border-b border-[var(--border-subtle)]">
          <h3 className="text-sm font-bold text-[var(--text-primary)]">
            {test.agency} 星级评定与分项得分率
          </h3>
          <div className="flex items-center gap-2">
            <span
              className="px-2 py-0.5 rounded-[2px] font-mono-num text-xs font-bold"
              style={{
                backgroundColor: starStyle.bg,
                color: starStyle.fg,
                border: starStyle.border ? `1px solid ${starStyle.border}` : undefined,
              }}
            >
              {formatNcapStars(ncap.stars)}
            </span>
            {typeof ncap.overallRate === 'number' && (
              <span className="font-mono-num text-xs font-bold text-[var(--text-primary)]">
                综合 {ncap.overallRate}%
              </span>
            )}
          </div>
        </div>
        <div className="grid grid-cols-2 sm:grid-cols-4 gap-2">
          {rateCards.map((card) => {
            const barColor =
              card.value >= 80
                ? 'var(--grade-g-bg)'
                : card.value >= 60
                  ? 'var(--grade-a-bg)'
                  : 'var(--grade-p-bg)';
            return (
              <div
                key={card.label}
                className="bg-[var(--bg-canvas)] rounded-[2px] p-2.5 space-y-1.5"
              >
                <div className="text-xs text-[var(--text-secondary)]">{card.label}</div>
                <div className="font-mono-num text-base font-bold text-[var(--text-primary)]">
                  {card.value}%
                </div>
                <div className="h-1.5 w-full bg-[var(--border-subtle)] rounded-[1px] overflow-hidden">
                  <div
                    className="h-full"
                    style={{
                      width: `${Math.min(100, Math.max(0, card.value))}%`,
                      backgroundColor: barColor,
                    }}
                  />
                </div>
              </div>
            );
          })}
        </div>
      </div>
    );
  }

  return null;
}

export function CarDetailDrawer({
  car,
  isCompared,
  compareFull,
  onClose,
  onToggleCompare,
}: CarDetailDrawerProps) {
  const [copied, setCopied] = useState(false);
  const [correctionCopied, setCorrectionCopied] = useState(false);
  const [activeAgencyIndex, setActiveAgencyIndex] = useState(0);
  const [quotesExpanded, setQuotesExpanded] = useState(false);
  const [lightboxIndex, setLightboxIndex] = useState<number | null>(null);

  useEffect(() => {
    setCopied(false);
    setCorrectionCopied(false);
    setActiveAgencyIndex(0);
    setQuotesExpanded(false);
    setLightboxIndex(null);
  }, [car?.id]);

  const evidenceImages = car?.evidenceImages ?? [];

  useEffect(() => {
    if (!car) return;
    const prevOverflow = document.body.style.overflow;
    document.body.style.overflow = 'hidden';
    const onKeyDown = (e: KeyboardEvent) => {
      if (e.key === 'Escape') {
        if (lightboxIndex !== null) {
          setLightboxIndex(null);
        } else {
          onClose();
        }
        return;
      }
      if (lightboxIndex !== null && evidenceImages.length > 1) {
        if (e.key === 'ArrowLeft') {
          setLightboxIndex((idx) =>
            idx === null ? null : (idx - 1 + evidenceImages.length) % evidenceImages.length,
          );
        } else if (e.key === 'ArrowRight') {
          setLightboxIndex((idx) =>
            idx === null ? null : (idx + 1) % evidenceImages.length,
          );
        }
      }
    };
    document.addEventListener('keydown', onKeyDown);
    return () => {
      document.body.style.overflow = prevOverflow;
      document.removeEventListener('keydown', onKeyDown);
    };
  }, [car, onClose, lightboxIndex, evidenceImages.length]);

  if (!car) return null;

  const sortedTests = getSortedCrashTests(car);
  const activeTest =
    sortedTests[Math.min(activeAgencyIndex, Math.max(0, sortedTests.length - 1))] ?? null;
  const { hardware, groupAdvice } = car;
  const consensus = CONSENSUS_META[groupAdvice.consensusLevel] ?? CONSENSUS_META['pending-review'];
  const baseAirbags = typeof hardware.airbags.baseCount === 'number' ? hardware.airbags.baseCount : 0;
  const testedAirbags = typeof hardware.airbags.testedCount === 'number' ? hardware.airbags.testedCount : 0;
  const compareDisabled = !isCompared && compareFull;
  const quotes = car.price.quotes ?? [];
  const msrp = formatMsrp(car.price);

  const detailRows: { label: string; grade: SafetyGrade }[] = activeTest?.details
    ? (
        [
          { label: '主驾正面 25% 小偏置碰撞', grade: activeTest.details.driverSmallOverlap25 },
          { label: '副驾正面 25% 小偏置碰撞', grade: activeTest.details.passengerSmallOverlap25 },
          { label: '侧面碰撞（移动壁障/柱碰）', grade: activeTest.details.sideImpact },
          { label: '车顶抗压强度', grade: activeTest.details.roofStrength },
          { label: '座椅与头枕鞭打测试', grade: activeTest.details.whiplashSeats },
          { label: 'AEB 车对车自动紧急制动', grade: activeTest.details.aebCarToCar },
          { label: 'AEB 车对行人/骑行者保护', grade: activeTest.details.aebVulnerableRoadUsers },
        ] as { label: string; grade?: SafetyGrade }[]
      ).filter((item): item is { label: string; grade: SafetyGrade } => Boolean(item.grade))
    : [];

  const curtainStatus = getCurtainAirbagStatus(hardware.airbags);
  const curtainDisplay =
    curtainStatus === 'full'
      ? { valueText: '有', tone: 'positive' as const }
      : curtainStatus === 'short'
        ? { valueText: '短气帘', tone: 'danger' as const }
        : curtainStatus === 'high-trim-only'
          ? { valueText: '低配无', tone: 'danger' as const }
          : curtainStatus === 'none'
            ? { valueText: '无', tone: 'muted' as const }
            : { valueText: '待核实', tone: 'muted' as const };

  const airbagItems: {
    label: string;
    valueText: string;
    tone: 'positive' | 'danger' | 'muted';
  }[] = [
    { label: '贯穿式侧气帘全系标配', ...curtainDisplay },
    {
      label: '前排远端中置气囊',
      valueText: hardware.airbags.center ? '有' : '无',
      tone: hardware.airbags.center ? 'positive' : 'muted',
    },
    {
      label: '前排膝部气囊',
      valueText: hardware.airbags.knee ? '有' : '无',
      tone: hardware.airbags.knee ? 'positive' : 'muted',
    },
    {
      label: '后排座椅侧气囊',
      valueText: hardware.airbags.rearSide ? '有' : '无',
      tone: hardware.airbags.rearSide ? 'positive' : 'muted',
    },
  ];

  const seatbeltRows = [
    { key: 'front', rowLabel: '前排', spec: hardware.seatbelts.front },
    { key: 'rear', rowLabel: '后排', spec: hardware.seatbelts.rear },
  ];

  return (
    <div
      className="fixed inset-0 z-50 flex items-stretch sm:justify-end bg-[#111418]/65"
      role="dialog"
      aria-modal="true"
      aria-labelledby="detail-drawer-title"
      onClick={(e) => {
        if (e.target === e.currentTarget) onClose();
      }}
    >
      <div className="w-full sm:w-[640px] h-[100dvh] sm:h-full bg-[var(--bg-surface)] sm:border-l border-[var(--border-default)] shadow-[0_16px_48px_rgba(17,20,24,0.22)] flex flex-col animate-slide-up sm:animate-slide-left">
        {/* 固定标题栏 */}
        <div className="shrink-0 px-4 sm:px-6 py-3 border-b border-[var(--border-default)] flex items-start justify-between gap-3 bg-[var(--bg-surface)]">
          <div className="min-w-0">
            <div className="flex flex-wrap items-center gap-1.5">
              <span className="font-mono-num text-xs font-semibold px-1.5 py-0.5 bg-[var(--bg-subtle)] text-[var(--text-secondary)] rounded-[2px]">
                {car.code}
              </span>
              <DataSourceBadge type={car.dataSourceType} />
              <ConsensusBadge level={groupAdvice.consensusLevel} />
              <span className="text-xs text-[var(--text-muted)]">
                {ENERGY_LABELS[car.energyType]} · {BODY_LABELS[car.bodyType]}
              </span>
            </div>
            <h2
              id="detail-drawer-title"
              className="text-lg sm:text-xl font-bold text-[var(--text-primary)] mt-1.5"
            >
              {car.model}
            </h2>
            <div className="flex flex-wrap items-center gap-x-2.5 gap-y-0.5 font-mono-num text-xs text-[var(--text-secondary)] mt-0.5">
              <span>
                指导价 {msrp.rangeText}
                {msrp.hasUnit ? ' 万' : ''}
              </span>
              {typeof car.price.referenceOtdMin === 'number' &&
                typeof car.price.referenceOtdMax === 'number' && (
                  <span>
                    落地约 {car.price.referenceOtdMin.toFixed(1)}–{car.price.referenceOtdMax.toFixed(1)} 万
                  </span>
                )}
              <span className="text-[var(--text-muted)]">
                {car.verificationStatus === 'community-verified'
                  ? formatVerifiedAt(car.verifiedAt)
                  : '待核验'}
              </span>
            </div>
          </div>
          <button
            type="button"
            onClick={onClose}
            aria-label="关闭车型详情"
            className="w-11 h-11 -mr-2 inline-flex items-center justify-center rounded-[2px] text-[var(--text-secondary)] hover:text-[var(--text-primary)] hover:bg-[var(--bg-subtle)] shrink-0 cursor-pointer"
          >
            <CloseIcon className="w-5 h-5" />
          </button>
        </div>

        {/* 唯一滚动正文区 */}
        <div className="flex-1 overflow-y-auto px-4 sm:px-6 py-4 space-y-5">
          {car.verificationStatus === 'unverified' && (
            <div
              data-testid="unverified-drawer-notice"
              className="border-l-[3px] px-3.5 py-2.5 text-xs leading-relaxed space-y-1"
              style={{
                borderLeftColor: 'var(--overseas-warn-bar)',
                backgroundColor: 'var(--overseas-warn-bg)',
                color: 'var(--overseas-warn-fg)',
              }}
            >
              <div className="font-bold flex items-center gap-1.5">
                <AlertIcon className="w-4 h-4 shrink-0" />
                <span>待核验底表车型 · 尚未经群友复核</span>
              </div>
              <p className="text-[var(--text-primary)]">
                当前条目仅收录公开碰撞成绩或基础档案，低配气囊减配、前后排安全带预紧/DLT 及年款改动尚未经群友核验。欢迎使用下方「本车纠错 / 补录」协助完善。
              </p>
            </div>
          )}

          {/* 1. 客观标签 + 价格核验与群内行情线索 */}
          <section className="space-y-2.5">
            {car.safetyTags.length > 0 && (
              <div className="flex flex-wrap gap-1.5">
                {car.safetyTags.map((tag) => (
                  <span
                    key={tag}
                    className="px-2 py-0.5 rounded-[2px] bg-[var(--accent-soft)] text-[var(--accent)] text-xs font-medium"
                  >
                    {SAFETY_TAG_LABELS[tag]}
                  </span>
                ))}
              </div>
            )}

            {(car.price.note || quotes.length > 0) && (
              <div className="bg-[var(--bg-canvas)] rounded-[2px] p-3 space-y-2 text-xs">
                {car.price.note && (
                  <div className="flex flex-wrap items-baseline justify-between gap-2 text-[var(--text-secondary)] leading-relaxed">
                    <span>{car.price.note}</span>
                    <span className="font-mono-num text-[var(--text-muted)] shrink-0">
                      {formatVerifiedAt(car.verifiedAt)}
                    </span>
                  </div>
                )}

                {quotes.length > 0 && (
                  <div className="pt-2 border-t border-[var(--border-subtle)]">
                    <button
                      type="button"
                      data-testid="toggle-price-quotes"
                      onClick={() => setQuotesExpanded((v) => !v)}
                      aria-expanded={quotesExpanded}
                      className="w-full min-h-[36px] flex items-center justify-between gap-2 text-left cursor-pointer"
                    >
                      <span className="font-semibold text-[var(--text-primary)]">
                        近期群内行情线索（{quotes.length} 条 · 最新 {quotes[0].priceText}）
                      </span>
                      <span className="inline-flex items-center gap-1 text-[var(--accent)] font-medium shrink-0">
                        <span>{quotesExpanded ? '收起' : '展开明细'}</span>
                        <ChevronDownIcon
                          className={`w-4 h-4 transition-transform duration-150 ${
                            quotesExpanded ? 'rotate-180' : ''
                          }`}
                        />
                      </span>
                    </button>

                    {quotesExpanded && (
                      <ul className="mt-2 divide-y divide-[var(--border-subtle)] border-t border-[var(--border-subtle)]">
                        {quotes.map((q, idx) => (
                          <li
                            key={`${q.date}-${idx}`}
                            className="py-2 flex flex-col sm:flex-row sm:items-baseline justify-between gap-1 leading-relaxed"
                          >
                            <div className="min-w-0">
                              <span className="font-mono-num text-[var(--text-muted)] mr-2">
                                {q.date}
                              </span>
                              <span className="font-medium text-[var(--text-secondary)] mr-2">
                                {q.source}
                              </span>
                              <span className="text-[var(--text-muted)]">{q.conditions}</span>
                            </div>
                            <span className="font-mono-num font-bold text-[var(--text-primary)] shrink-0">
                              {q.priceText}
                            </span>
                          </li>
                        ))}
                      </ul>
                    )}
                  </div>
                )}
              </div>
            )}
          </section>

          {/* 2. 多机构碰撞成绩切换 / 未测车型说明 */}
          {sortedTests.length > 0 && activeTest ? (
            <section className="space-y-3">
              {/* 机构切换 Tab */}
              <div className="flex flex-wrap items-center gap-1.5 border-b border-[var(--border-default)] pb-2">
                {sortedTests.map((test, idx) => {
                  const selected = idx === activeAgencyIndex;
                  const overseas = isOverseasAgency(test.agency);
                  return (
                    <button
                      key={`${test.agency}-${test.testYear}-${idx}`}
                      type="button"
                      data-testid={`agency-tab-${test.agency}`}
                      onClick={() => setActiveAgencyIndex(idx)}
                      className={`min-h-[40px] px-3 rounded-[2px] text-xs font-semibold inline-flex items-center gap-1.5 transition-colors cursor-pointer ${
                        selected
                          ? 'bg-[#111418] text-white'
                          : 'bg-[var(--bg-subtle)] text-[var(--text-secondary)] hover:text-[var(--text-primary)]'
                      }`}
                    >
                      <span className="font-mono-num">
                        {test.agency} {test.testYear}
                      </span>
                      {overseas && (
                        <span
                          className={`px-1 py-0.5 rounded-[2px] text-xs font-semibold leading-none ${
                            selected
                              ? 'bg-[#FEF3C7] text-[#92400E]'
                              : 'bg-[var(--overseas-warn-bg)] text-[var(--overseas-warn-fg)]'
                          }`}
                        >
                          海外
                        </span>
                      )}
                    </button>
                  );
                })}
              </div>

              {/* 海外版防误导警示 */}
              {isOverseasAgency(activeTest.agency) && (
                <div
                  className="border-l-[3px] px-3.5 py-2.5 text-xs leading-relaxed space-y-1"
                  style={{
                    borderLeftColor: 'var(--overseas-warn-bar)',
                    backgroundColor: 'var(--overseas-warn-bg)',
                    color: 'var(--overseas-warn-fg)',
                  }}
                >
                  <div className="font-bold flex items-center gap-1.5">
                    <AlertIcon className="w-4 h-4 shrink-0" />
                    <span>海外版成绩 · 请核对国产版差异（{activeTest.agency}）</span>
                  </div>
                  {activeTest.domesticDiffNote ? (
                    <p className="text-[var(--text-primary)]">{activeTest.domesticDiffNote}</p>
                  ) : (
                    <p className="text-[var(--text-secondary)]">
                      该成绩来自海外测试机构，购车前请务必核对国产版在轴距、气囊数、防撞梁及热成型钢比例上是否与海外同源。
                    </p>
                  )}
                </div>
              )}

              {/* 送测版本说明 */}
              <div className="bg-[var(--bg-subtle)] px-3.5 py-2.5 rounded-[2px] text-xs leading-relaxed space-y-1">
                <div className="font-mono-num text-[var(--text-muted)]">
                  {activeTest.agency} · {activeTest.testYear}测 · {activeTest.protocolVersion}
                </div>
                <div className="font-semibold text-[var(--text-primary)]">
                  实测版本：{activeTest.testedTrim || '未知（待群友补充）'}
                </div>
                {activeTest.trimWarning && (
                  <p className="text-[#9A3412] flex items-start gap-1.5">
                    <AlertIcon className="w-3.5 h-3.5 shrink-0 mt-0.5" />
                    <span>{activeTest.trimWarning}</span>
                  </p>
                )}
              </div>

              {/* 机构主项概览 */}
              {renderActiveTestOverview(activeTest)}

              {/* 细分项目拆解表 */}
              {(detailRows.length > 0 || activeTest.details?.additionalNotes) && (
                <div className="space-y-2">
                  {detailRows.length > 0 && (
                    <>
                      <h3 className="text-sm font-bold text-[var(--text-primary)] pb-1 border-b border-[var(--border-subtle)]">
                        碰撞细分项目拆解
                      </h3>
                      <div className="border border-[var(--border-subtle)] rounded-[2px] overflow-hidden">
                        <table className="w-full text-sm border-collapse">
                          <tbody>
                            {detailRows.map((row, idx) => (
                              <tr
                                key={row.label}
                                className={
                                  idx % 2 === 0
                                    ? 'bg-[var(--bg-surface)]'
                                    : 'bg-[var(--bg-canvas)]'
                                }
                              >
                                <td className="py-2 px-3 text-[var(--text-secondary)]">
                                  {row.label}
                                </td>
                                <td className="py-2 px-3 text-right">
                                  <GradeBadge grade={row.grade} size="sm" showLabel />
                                </td>
                              </tr>
                            ))}
                          </tbody>
                        </table>
                      </div>
                    </>
                  )}

                  {activeTest.details?.additionalNotes && (
                    <p className="text-xs leading-relaxed text-[var(--text-secondary)]">
                      补充：{activeTest.details.additionalNotes}
                    </p>
                  )}
                </div>
              )}
            </section>
          ) : (
            <section
              className="border-l-[3px] px-3.5 py-3 text-xs leading-relaxed space-y-1.5"
              style={{
                borderLeftColor: 'var(--untested-bar)',
                backgroundColor: 'var(--untested-bg)',
                color: 'var(--untested-fg)',
              }}
            >
              <div className="text-sm font-bold">
                暂无官方碰撞测试 · 仅基于硬件与拆车资料
              </div>
              <p className="text-[var(--text-secondary)]">
                {car.dataSourceNote ??
                  '该车型暂未收录权威机构完整碰撞测试报告，以下展示均源自车企公开白车身参数、拆车实录及配置表核验。'}
              </p>
            </section>
          )}

          {/* 同系配置推演补充说明 */}
          {car.dataSourceType === 'trim-inferred' && car.dataSourceNote && (
            <div
              className="border-l-[3px] px-3.5 py-2.5 text-xs leading-relaxed"
              style={{
                borderLeftColor: '#1D4ED8',
                backgroundColor: '#EFF6FF',
                color: '#1E3A8A',
              }}
            >
              <span className="font-bold mr-1">同系配置推演说明：</span>
              <span className="text-[var(--text-secondary)]">{car.dataSourceNote}</span>
            </div>
          )}

          {/* 3. 群内共识与避坑指南 */}
          <section
            className="border-l-[3px] px-3.5 py-3 space-y-2.5"
            style={{
              borderLeftColor: consensus.barColor,
              backgroundColor: consensus.bgColor,
            }}
          >
            <div className="flex items-center gap-2">
              <ShieldIcon className="w-4 h-4" style={{ color: consensus.barColor }} />
              <h3 className="text-sm font-bold" style={{ color: consensus.textColor }}>
                群内实话与避坑指南（{consensus.label}）
              </h3>
            </div>
            <div className="text-xs leading-relaxed bg-white/85 px-3 py-2 rounded-[2px]">
              <span className="font-bold text-[var(--text-primary)]">推荐起买版本：</span>
              <span className="text-[var(--text-secondary)]">
                {groupAdvice.recommendedTrim || '待群友补充'}
              </span>
            </div>
            <div className="grid grid-cols-1 sm:grid-cols-2 gap-3 text-xs leading-relaxed">
              <div>
                <div className="font-bold text-[#14532D] mb-1">安全亮点</div>
                <ul className="space-y-1 text-[var(--text-secondary)] list-disc pl-4">
                  {groupAdvice.highlights.map((item) => (
                    <li key={item}>{item}</li>
                  ))}
                </ul>
              </div>
              <div>
                <div className="font-bold text-[#991B1B] mb-1">避坑留意</div>
                <ul className="space-y-1 text-[var(--text-secondary)] list-disc pl-4">
                  {groupAdvice.pitfalls.map((item) => (
                    <li key={item}>{item}</li>
                  ))}
                </ul>
              </div>
            </div>
          </section>

          {/* 4. 主被动安全硬件规格 */}
          <section className="space-y-3">
            <h3 className="text-sm font-bold text-[var(--text-primary)] pb-1 border-b border-[var(--border-subtle)]">
              主被动安全硬件规格
            </h3>

            {/* 气囊配置 */}
            <div className="bg-[var(--bg-canvas)] p-3.5 rounded-[2px] space-y-2.5">
              <div className="flex flex-wrap items-baseline justify-between gap-2">
                <span className="text-xs font-bold text-[var(--text-primary)]">
                  安全气囊配置
                </span>
                <span className="font-mono-num text-xs font-semibold text-[var(--text-primary)]">
                  {testedAirbags > 0
                    ? baseAirbags <= 0
                      ? `入门版未知 / 高配 ${testedAirbags} 个`
                      : car.crashTests.length === 0
                        ? baseAirbags === testedAirbags
                          ? `全系 ${baseAirbags} 个`
                          : `入门版 ${baseAirbags} 个 / 高配 ${testedAirbags} 个`
                        : `入门版 ${baseAirbags} 个 / 送测版 ${testedAirbags} 个`
                    : baseAirbags > 0
                      ? `全系 ${baseAirbags} 个`
                      : '未知（待核实）'}
                </span>
              </div>
              <div className="grid grid-cols-2 gap-2 text-xs">
                {airbagItems.map((item) => (
                  <div
                    key={item.label}
                    className={`px-2.5 py-1.5 rounded-[2px] flex items-center justify-between gap-2 ${
                      item.tone === 'positive'
                        ? 'bg-[#ECFDF5] text-[#14532D]'
                        : item.tone === 'danger'
                          ? 'bg-[#FEF2F2] text-[#991B1B]'
                          : 'bg-[var(--bg-surface)] text-[var(--text-muted)]'
                    }`}
                  >
                    <span>{item.label}</span>
                    <span className="font-mono-num font-bold">{item.valueText}</span>
                  </div>
                ))}
              </div>
              {hardware.airbags.note && (
                <p className="text-xs leading-relaxed text-[var(--text-secondary)]">
                  {hardware.airbags.note}
                </p>
              )}
            </div>

            {/* 约束安全带配置（与气囊平级，严格按前排/后排两行分开展示） */}
            <div
              data-testid="seatbelt-spec-card"
              className="bg-[var(--bg-canvas)] p-3.5 rounded-[2px] space-y-2.5"
            >
              <div className="flex items-center gap-1.5">
                <SeatbeltIcon className="w-4 h-4 text-[var(--accent)]" />
                <span className="text-xs font-bold text-[var(--text-primary)]">
                  约束安全带配置
                </span>
              </div>
              <div className="divide-y divide-[var(--border-subtle)] border-t border-[var(--border-subtle)]">
                {seatbeltRows.map(({ key, rowLabel, spec }) => (
                  <div key={key} className="py-2.5 first:pt-2 last:pb-0 space-y-1 text-xs">
                    <div className="flex flex-wrap items-center justify-between gap-2">
                      <div className="flex items-center gap-2">
                        <span className="px-1.5 py-0.5 rounded-[2px] bg-[var(--bg-surface)] font-semibold text-[var(--text-primary)]">
                          {rowLabel}
                        </span>
                        <span className="font-bold text-[var(--text-primary)]">
                          {spec.type}
                        </span>
                      </div>
                      <DltBadge status={spec.dlt} />
                    </div>
                    {spec.trimWarning && (
                      <p className="text-[#B91C1C] font-semibold flex items-start gap-1.5 leading-relaxed">
                        <AlertIcon className="w-3.5 h-3.5 shrink-0 mt-0.5" />
                        <span>安全带低配差异：{spec.trimWarning}</span>
                      </p>
                    )}
                    {spec.note && (
                      <p className="text-[var(--text-secondary)] leading-relaxed">
                        {spec.note}
                      </p>
                    )}
                  </div>
                ))}
              </div>
            </div>

            <div className="grid grid-cols-2 gap-2.5 text-xs">
              <div className="bg-[var(--bg-canvas)] p-3 rounded-[2px]">
                <div className="text-[var(--text-muted)]">高强度钢（或钢铝）占比</div>
                <div className="font-mono-num text-base font-bold text-[var(--text-primary)] mt-1">
                  {typeof hardware.bodyStructure.highStrengthSteelRatio === 'number'
                    ? `${hardware.bodyStructure.highStrengthSteelRatio}%`
                    : '未公布'}
                </div>
              </div>
              <div className="bg-[var(--bg-canvas)] p-3 rounded-[2px]">
                <div className="text-[var(--text-muted)]">热成型钢占比</div>
                <div className="font-mono-num text-base font-bold text-[var(--text-primary)] mt-1">
                  {typeof hardware.bodyStructure.hotFormedSteelRatio === 'number'
                    ? `${hardware.bodyStructure.hotFormedSteelRatio}%`
                    : '未公布'}
                </div>
              </div>
            </div>

            <div className="space-y-1.5 text-xs leading-relaxed bg-[var(--bg-canvas)] p-3.5 rounded-[2px]">
              <div>
                <span className="font-semibold text-[var(--text-primary)]">前防撞梁：</span>
                <span className="text-[var(--text-secondary)]">
                  {hardware.bodyStructure.frontBumperMaterial || '未知（待群友补充）'}
                </span>
              </div>
              {hardware.bodyStructure.rearBumperMaterial && (
                <div>
                  <span className="font-semibold text-[var(--text-primary)]">后防撞梁：</span>
                  <span className="text-[var(--text-secondary)]">
                    {hardware.bodyStructure.rearBumperMaterial}
                  </span>
                </div>
              )}
              <div>
                <span className="font-semibold text-[var(--text-primary)]">主动安全：</span>
                <span className="text-[var(--text-secondary)]">
                  AEB 自动刹车{hardware.activeSafety.aebStandard ? '全系标配' : '非全系标配'} · L2 辅助驾驶
                  {hardware.activeSafety.l2Standard ? '全系标配' : '部分配置提供'}
                </span>
              </div>
            </div>

            {hardware.batterySafety && (
              <div className="bg-[var(--bg-canvas)] p-3.5 rounded-[2px] space-y-1.5 text-xs leading-relaxed">
                <div className="font-bold text-[var(--text-primary)]">
                  三电与电池包防护（{hardware.batterySafety.chemistry}）
                </div>
                <div className="text-[var(--text-secondary)]">
                  结构防护：{hardware.batterySafety.packProtection}
                </div>
                {hardware.batterySafety.cellSupplier && (
                  <div className="text-[var(--text-secondary)]">
                    电芯来源：{hardware.batterySafety.cellSupplier}
                  </div>
                )}
                {hardware.batterySafety.note && (
                  <div className="text-[var(--text-muted)]">
                    说明：{hardware.batterySafety.note}
                  </div>
                )}
              </div>
            )}
          </section>

          {/* 4.5 实拍与白车身证据图（点击放大） */}
          {evidenceImages.length > 0 && (
            <section data-testid="evidence-gallery" className="space-y-2.5">
              <div className="flex items-baseline justify-between gap-2 pb-1 border-b border-[var(--border-subtle)]">
                <h3 className="text-sm font-bold text-[var(--text-primary)]">
                  实拍与白车身证据图（{evidenceImages.length} 张）
                </h3>
                <span className="text-xs text-[var(--text-muted)]">点击看大图</span>
              </div>
              <div className="grid grid-cols-2 sm:grid-cols-3 gap-2.5">
                {evidenceImages.map((img, idx) => (
                  <button
                    key={img.url}
                    type="button"
                    data-testid={`evidence-thumb-${idx}`}
                    onClick={() => setLightboxIndex(idx)}
                    className="group bg-[var(--bg-canvas)] rounded-[2px] overflow-hidden text-left hover:ring-1 hover:ring-[var(--accent)] transition-shadow cursor-pointer flex flex-col"
                  >
                    <div className="aspect-[16/10] w-full bg-white overflow-hidden flex items-center justify-center">
                      <img
                        src={img.url}
                        alt={img.caption}
                        loading="lazy"
                        className="w-full h-full object-contain group-hover:scale-[1.02] transition-transform duration-150"
                      />
                    </div>
                    <div className="p-2 space-y-1 flex-1 flex flex-col justify-between">
                      {img.category && (
                        <span className="self-start px-1.5 py-0.5 rounded-[2px] bg-[var(--bg-subtle)] text-[var(--text-secondary)] text-xs font-medium leading-none">
                          {EVIDENCE_CATEGORY_LABELS[img.category]}
                        </span>
                      )}
                      <p className="text-xs text-[var(--text-primary)] leading-snug line-clamp-2">
                        {img.caption}
                      </p>
                    </div>
                  </button>
                ))}
              </div>
            </section>
          )}

          {/* 5. 精准多溯源报告与群友纠错 */}
          <section className="space-y-2.5">
            <div className="flex flex-wrap items-center justify-between gap-2 pb-1 border-b border-[var(--border-subtle)]">
              <h3 className="text-sm font-bold text-[var(--text-primary)]">
                数据溯源与群友纠错
              </h3>
              <button
                type="button"
                data-testid="correct-car-button"
                onClick={() => {
                  const tag = `[车安图鉴纠错] ID: ${car.id} | ${car.brand} ${car.model}`;
                  const copyPromise = copyToClipboard(tag);
                  window.open(SUBMISSION_FORM_URL, '_blank', 'noopener,noreferrer');
                  void copyPromise.then((ok) => {
                    if (ok) {
                      setCorrectionCopied(true);
                      window.setTimeout(() => setCorrectionCopied(false), 3000);
                    }
                  });
                }}
                className="min-h-[36px] px-2.5 rounded-[2px] border border-[var(--accent)] bg-[var(--accent-soft)] hover:bg-[#BFDBFE] text-[var(--accent)] text-xs font-semibold inline-flex items-center gap-1.5 cursor-pointer transition-colors"
              >
                {correctionCopied ? (
                  <>
                    <CheckIcon className="w-3.5 h-3.5" />
                    <span>已复制车型ID并打开问卷</span>
                  </>
                ) : (
                  <>
                    <PlusSquareIcon className="w-3.5 h-3.5" />
                    <span>本车纠错 / 补录（自动带ID）</span>
                  </>
                )}
              </button>
            </div>
            {car.referenceLinks.length > 0 ? (
              <div className="grid grid-cols-1 sm:grid-cols-2 gap-2">
                {car.referenceLinks.map((link) => (
                  <a
                    key={`${link.type}-${link.label}`}
                    href={link.url}
                    target="_blank"
                    rel="noopener noreferrer"
                    className="min-h-[44px] px-3 py-2 rounded-[2px] bg-[var(--bg-canvas)] hover:bg-[var(--bg-subtle)] text-xs font-medium text-[var(--text-primary)] inline-flex items-center justify-between gap-2 no-underline transition-colors"
                  >
                    <span className="min-w-0 flex items-center gap-1.5">
                      <span className="px-1.5 py-0.5 rounded-[2px] bg-[var(--bg-surface)] text-[var(--text-muted)] font-mono-num shrink-0">
                        {REFERENCE_LINK_TYPE_LABELS[link.type]}
                      </span>
                      <span className="truncate">{link.label}</span>
                    </span>
                    <ExternalLinkIcon className="w-3.5 h-3.5 text-[var(--accent)] shrink-0" />
                  </a>
                ))}
              </div>
            ) : (
              <p className="text-xs text-[var(--text-muted)] leading-relaxed">
                暂无公开机构溯源外链，点击「本车纠错 / 补录」按钮可自动复制本车 ID 并跳转纠错/补录问卷。
              </p>
            )}
          </section>

          {/* 6. 群友贡献者署名（按人列出具体贡献数据项） */}
          {car.contributors && car.contributors.length > 0 && (
            <section
              data-testid="contributor-credits"
              className="pt-3 border-t border-[var(--border-subtle)] space-y-2 text-xs"
            >
              <div className="font-semibold text-[var(--text-secondary)]">
                群友数据共创致谢
              </div>
              <ul className="space-y-1.5">
                {car.contributors.map((contrib) => (
                  <li
                    key={`${contrib.name}-${contrib.date ?? ''}`}
                    className="bg-[var(--bg-canvas)] px-2.5 py-2 rounded-[2px] flex flex-wrap items-center justify-between gap-2"
                  >
                    <div className="flex flex-wrap items-center gap-1.5 min-w-0">
                      <span className="font-bold text-[var(--text-primary)] shrink-0">
                        {contrib.name}
                      </span>
                      {contrib.items.map((item) => (
                        <span
                          key={item}
                          className="px-1.5 py-0.5 rounded-[2px] bg-[var(--bg-subtle)] text-[var(--text-secondary)]"
                        >
                          {item}
                        </span>
                      ))}
                    </div>
                    {contrib.date && (
                      <span className="font-mono-num text-[var(--text-muted)] shrink-0">
                        {contrib.date}
                      </span>
                    )}
                  </li>
                ))}
              </ul>
            </section>
          )}
        </div>

        {/* 固定底部操作栏 */}
        <div className="shrink-0 px-3.5 sm:px-6 py-3 border-t border-[var(--border-default)] bg-[var(--bg-surface)] flex items-center justify-between gap-2">
          <div className="flex items-center gap-2">
            <button
              type="button"
              disabled={compareDisabled}
              onClick={() => onToggleCompare(car.id)}
              className={`min-h-[44px] px-3 sm:px-4 rounded-[2px] inline-flex items-center gap-1.5 text-sm font-medium whitespace-nowrap cursor-pointer disabled:opacity-45 disabled:cursor-not-allowed transition-colors ${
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
              data-testid="share-detail-link"
              onClick={async () => {
                const ok = await copyToClipboard(buildShareUrl({ carId: car.id }));
                if (ok) {
                  setCopied(true);
                  window.setTimeout(() => setCopied(false), 2000);
                }
              }}
              className="min-h-[44px] px-3 rounded-[2px] border border-[var(--border-default)] bg-[var(--bg-surface)] hover:border-[var(--border-strong)] text-sm font-medium text-[var(--text-primary)] inline-flex items-center gap-1.5 whitespace-nowrap cursor-pointer transition-colors"
            >
              {copied ? (
                <>
                  <CheckIcon className="w-4 h-4 text-[#15803D]" />
                  <span className="text-[#15803D]">已复制</span>
                </>
              ) : (
                <>
                  <ShareIcon className="w-4 h-4 text-[var(--accent)]" />
                  <span>分享</span>
                </>
              )}
            </button>
          </div>

          <button
            type="button"
            onClick={onClose}
            className="min-h-[44px] px-4 rounded-[2px] bg-[#111418] hover:bg-[#272D35] text-white text-sm font-medium whitespace-nowrap cursor-pointer"
          >
            关闭详情
          </button>
        </div>
      </div>

      {/* 证据图全屏 Lightbox 放大查看 */}
      {lightboxIndex !== null && evidenceImages[lightboxIndex] && (
        <div
          data-testid="evidence-lightbox"
          role="dialog"
          aria-modal="true"
          aria-label="证据图大图预览"
          className="fixed inset-0 z-[60] bg-[#111418]/88 flex flex-col justify-between p-3 sm:p-6"
          onClick={(e) => {
            if (e.target === e.currentTarget) setLightboxIndex(null);
          }}
        >
          <div className="flex items-center justify-between gap-3 text-white">
            <div className="flex items-center gap-2 text-xs font-mono-num">
              <span className="px-2 py-0.5 rounded-[2px] bg-white/15">
                {lightboxIndex + 1} / {evidenceImages.length}
              </span>
              {evidenceImages[lightboxIndex].category && (
                <span className="px-2 py-0.5 rounded-[2px] bg-white/15 font-sans">
                  {EVIDENCE_CATEGORY_LABELS[evidenceImages[lightboxIndex].category]}
                </span>
              )}
            </div>
            <button
              type="button"
              data-testid="close-lightbox"
              aria-label="关闭大图预览"
              onClick={() => setLightboxIndex(null)}
              className="w-11 h-11 inline-flex items-center justify-center rounded-[2px] bg-white/10 hover:bg-white/20 text-white cursor-pointer"
            >
              <CloseIcon className="w-5 h-5" />
            </button>
          </div>

          <div
            className="flex-1 min-h-0 flex items-center justify-center gap-2 sm:gap-4 py-3"
            onClick={(e) => {
              if (e.target === e.currentTarget) setLightboxIndex(null);
            }}
          >
            {evidenceImages.length > 1 && (
              <button
                type="button"
                data-testid="lightbox-prev"
                aria-label="上一张"
                onClick={() =>
                  setLightboxIndex(
                    (lightboxIndex - 1 + evidenceImages.length) % evidenceImages.length,
                  )
                }
                className="min-w-[44px] min-h-[44px] px-2.5 rounded-[2px] bg-white/15 hover:bg-white/25 text-white text-sm font-bold cursor-pointer shrink-0"
              >
                ←
              </button>
            )}

            <img
              src={evidenceImages[lightboxIndex].url}
              alt={evidenceImages[lightboxIndex].caption}
              className="max-h-[75dvh] max-w-[calc(100vw-140px)] sm:max-w-[82vw] object-contain bg-white rounded-[2px] shadow-2xl"
            />

            {evidenceImages.length > 1 && (
              <button
                type="button"
                data-testid="lightbox-next"
                aria-label="下一张"
                onClick={() => setLightboxIndex((lightboxIndex + 1) % evidenceImages.length)}
                className="min-w-[44px] min-h-[44px] px-2.5 rounded-[2px] bg-white/15 hover:bg-white/25 text-white text-sm font-bold cursor-pointer shrink-0"
              >
                →
              </button>
            )}
          </div>

          <div className="max-w-3xl w-full mx-auto bg-[#1B2028] border border-white/15 rounded-[2px] px-4 py-2.5 text-xs text-white/90 flex flex-col sm:flex-row sm:items-center justify-between gap-1.5">
            <p className="leading-relaxed">{evidenceImages[lightboxIndex].caption}</p>
            {evidenceImages[lightboxIndex].source && (
              <span className="text-white/60 shrink-0">
                来源：{evidenceImages[lightboxIndex].source}
              </span>
            )}
          </div>
        </div>
      )}
    </div>
  );
}
