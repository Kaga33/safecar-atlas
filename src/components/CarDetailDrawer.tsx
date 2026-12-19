import { FieldEvidenceDetails } from './FieldEvidenceDetails';
import {
  effectiveSafetyTags, evidencePhoto, officialReport, publicEvidenceUrl, resolveFieldEvidence, resolveReportEvidence,
} from '../utils/fieldEvidence';
import { useDialogFocus } from '../utils/useDialogFocus';
import { activeFields, airbagFields, airbagText, otdText, percentage, priceLabel, reviewed } from '../utils/hardwareDisplay';
import { agencyName, euroProtocol } from '../utils/crashReportDisplay';
import { HardwareFields, BatteryDetails } from './HardwareDetails';
import { OverseasNotice, OfficialLink, NcapBreakdown, Stars } from './OverseasNotice';
import { useCallback, useEffect, useLayoutEffect, useRef, useState } from 'react';
import { SUBMISSION_FORM_URL } from '../config/links';
import {
  BODY_LABELS,
  EVIDENCE_CATEGORY_LABELS,
  REFERENCE_LINK_TYPE_LABELS,
  SAFETY_TAG_LABELS,
  type CarModel,
  type CrashTestRecord,
  type SafetyGrade,
} from '../types/car';
import {
  energyDisplay,
  formatMsrp,
  formatVerifiedAt,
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
} from './SafetyMetaBadges';

interface CarDetailDrawerProps {
  car: CarModel | null;
  sharedPhotos?: ReadonlySet<string>;
  initialReport?: CrashTestRecord;
  isCompared: boolean;
  compareFull: boolean;
  onClose: () => void;
  onToggleCompare: (id: string) => void;
}

export function renderActiveTestOverview(test: CrashTestRecord) {
  if (test.agency === 'C-IASI' && test.summary) {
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

  if (test.agency === 'IIHS' && test.iihsSummary) {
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

  if (test.agency === 'Euro-NCAP' || test.agency === 'C-NCAP') {
    return (
      <div className="space-y-2">
        <h3 className="text-sm font-bold">
          {agencyName(test.agency)} 星级评定 {test.ncapScores && <Stars stars={test.ncapScores.stars} />}
        </h3>
        <NcapBreakdown test={test} />
      </div>
    );
  }
  return null;
}

export function CarDetailDrawer({
  car,
  sharedPhotos,
  initialReport,
  isCompared,
  compareFull,
  onClose,
  onToggleCompare,
}: CarDetailDrawerProps) {
  const [copied, setCopied] = useState(false);
  const [correctionCopied, setCorrectionCopied] = useState(false);
  const [selection, selectReport] = useState(initialReport);
  const reportSection = useRef<HTMLElement>(null);
  useEffect(() => {
    if (initialReport && car?.crashTests.includes(initialReport)) {
      reportSection.current?.scrollIntoView({ block: 'start' });
    }
  }, [car, initialReport]);
  const dialog = useDialogFocus(Boolean(car));
  const [quotesExpanded, setQuotesExpanded] = useState(false);
  const [lightboxIndex, selectImage] = useState<number | null>(null);
  const [originalSize, setOriginalSize] = useState(false);
  const photoViewport = useRef<HTMLDivElement>(null);
  const setLightboxIndex = useCallback<typeof selectImage>((index) => {
    setOriginalSize(false);
    selectImage(index);
  }, []);

  const preview = useDialogFocus(lightboxIndex !== null);

  useLayoutEffect(() => {
    const viewport = photoViewport.current;
    if (!originalSize || !viewport) return;
    viewport.scrollTo({ top: 0, left: 0, behavior: 'instant' });
    viewport.focus({ preventScroll: true });
  }, [originalSize]);

  useEffect(() => {
    setCopied(false);
    setCorrectionCopied(false);
    selectReport(initialReport);
    setQuotesExpanded(false);
    setLightboxIndex(null);
  }, [car?.id, initialReport, setLightboxIndex]);

  const evidenceImages = car && Object.hasOwn(car, 'safetyProfile')
    ? car.evidenceImages?.filter(i => evidencePhoto(car, i.url)) ?? [] : car?.evidenceImages ?? [];
  const isShared = (url: string) => sharedPhotos?.has(url) ?? false;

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
  }, [car, onClose, lightboxIndex, evidenceImages.length, setLightboxIndex]);

  if (!car) return null;

  const sortedTests = getSortedCrashTests(car);
  const activeTest = sortedTests.find(test => test === selection) ?? sortedTests[0];
  const reportKey = activeTest && officialReport(activeTest)?.key;
  const tags = effectiveSafetyTags(car);
  const links = Object.hasOwn(car, 'safetyProfile') ? car.referenceLinks.filter(l =>
    publicEvidenceUrl(l.url) || car.crashTests.some(t => officialReport(t)?.url === l.url)) : car.referenceLinks;
  const extraNotes = activeTest?.agency !== 'Euro-NCAP' || euroProtocol(activeTest) === 'traditional'
    ? activeTest?.details?.additionalNotes : undefined;
  const { hardware, groupAdvice } = car;
  const power = energyDisplay(car);
  const consensus = CONSENSUS_META[groupAdvice.consensusLevel] ?? CONSENSUS_META['pending-review'];
  const compareDisabled = !isCompared && compareFull;
  const quotes = car.price.quotes ?? [];
  const msrp = formatMsrp(car.price);

  const detailRows: { label: string; grade: SafetyGrade }[] = activeTest?.agency === 'C-IASI' && activeTest.details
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

  const seatbeltRows = [
    { key: 'front', rowLabel: '前排', spec: hardware.seatbelts.front },
    { key: 'rear', rowLabel: '后排', spec: hardware.seatbelts.rear },
  ];

  return (
    <div
      className="[overflow-wrap:anywhere] fixed inset-0 z-50 flex items-stretch sm:justify-end bg-[#111418]/65"
      ref={dialog}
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
              <span className="text-xs">报告来源 <DataSourceBadge type={car.dataSourceType} /></span>
              <ConsensusBadge level={groupAdvice.consensusLevel} />
              <span className="text-xs text-[var(--text-muted)]">
                {power.label} · {BODY_LABELS[car.bodyType]}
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
                {priceLabel(car.price)} {msrp.rangeText}
                {msrp.hasUnit ? ' 万' : ''}
              </span>
              <span>{otdText(car.price)}</span>
              <span className="text-[var(--text-muted)]">
                车型{car.verificationStatus === 'community-verified'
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
              {power.note && <p className="font-semibold">{power.note}</p>}
              <p className="text-[var(--text-primary)]">
                碰撞成绩只适用于报告列明的版本。最低配气囊数、前后排安全带和年款差异仍需人工复核。可用下方「本车纠错 / 补录」提供依据。
              </p>
            </div>
          )}

          {/* 1. 客观标签 + 价格核验与群内行情线索 */}
          <section className="space-y-2.5">
            {tags.length > 0 && (
              <div className="flex flex-wrap gap-1.5">
                {tags.map((tag) => (
                  <span
                    key={tag}
                    className="px-2 py-0.5 rounded-[2px] bg-[var(--accent-soft)] text-[var(--accent)] text-xs font-medium"
                  >
                    {!reviewed(car) && '待复核 · '}{SAFETY_TAG_LABELS[tag]}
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
                      className="w-full min-h-[44px] flex items-center justify-between gap-2 text-left cursor-pointer"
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
            <section ref={reportSection} className="space-y-3 scroll-mt-3">
              {/* 逐份报告切换 */}
              <div className="flex flex-wrap items-center gap-1.5 border-b border-[var(--border-default)] pb-2">
                {sortedTests.map((test, idx) => {
                  const selected = activeTest === test;
                  const duplicate = sortedTests.some(other => other !== test &&
                    other.agency === test.agency && other.testYear === test.testYear);
                  const overseas = isOverseasAgency(test.agency);
                  return (
                    <button
                      key={`${test.agency}-${test.testYear}-${idx}`}
                      type="button"
                      data-testid={`agency-tab-${test.agency}-${idx}`}
                      aria-pressed={selected}
                      aria-label={`${agencyName(test.agency)} ${test.testYear} ${overseas ? '海外' : '国内'} · ${test.testedTrim} · 第 ${idx + 1} 份`}
                      onClick={() => selectReport(test)}
                      className={`min-h-[44px] px-3 rounded-[2px] text-xs font-semibold inline-flex items-center gap-1.5 transition-colors cursor-pointer ${
                        selected
                          ? 'bg-[#111418] text-white'
                          : 'bg-[var(--bg-subtle)] text-[var(--text-secondary)] hover:text-[var(--text-primary)]'
                      }`}
                    >
                      <span className="font-mono-num">
                        {agencyName(test.agency)} {test.testYear}{duplicate && ` · #${idx + 1}`}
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

              <p className="text-xs text-[var(--text-secondary)]">发布年份与评价规程可能不同，跨规程请分别查看。</p>
              <div className="bg-[var(--bg-subtle)] px-3.5 py-2.5 rounded-[2px] text-xs leading-relaxed space-y-1">
                <div className="font-mono-num text-[var(--text-muted)]">
                  {agencyName(activeTest.agency)} · {activeTest.testYear} 发布 · {activeTest.protocolVersion}
                </div>
                <div className="font-semibold text-[var(--text-primary)]">
                  实测版本 · {activeTest.testedTrim || '未知（待群友补充）'}
                </div>
                {activeTest.trimWarning && (
                  <p className="text-[#9A3412] flex items-start gap-1.5">
                    <AlertIcon className="w-3.5 h-3.5 shrink-0 mt-0.5" />
                    <span>{activeTest.trimWarning}</span>
                  </p>
                )}
              </div>

              <OverseasNotice test={activeTest} car={car} />
              {renderActiveTestOverview(activeTest)}
              <OfficialLink test={activeTest} />
              {reportKey && <>
                <FieldEvidenceDetails car={car} label="报告关联与差异"
                  evidence={resolveReportEvidence(car, reportKey)} />
                <FieldEvidenceDetails car={car} label="样车气囊数"
                  evidence={resolveFieldEvidence(car, 'hardware.airbags.testedCount', reportKey)} />
              </>}

              {/* 细分项目拆解表 */}
              {(detailRows.length > 0 || extraNotes) && (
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

                  {extraNotes && (
                    <p className="text-xs leading-relaxed text-[var(--text-secondary)]">
                      补充：{extraNotes}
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
                {car.verificationSource === 'community-submission' && '人工投稿 · '}暂未收录对应碰撞成绩
              </div>
              <p className="text-[var(--text-secondary)]">
                {car.dataSourceNote ??
                  '下方配置仅限所列版本，不代表碰撞保护表现。'}
              </p>
            </section>
          )}

          {/* 同系配置推演补充说明 */}
          {(!activeTest || !isOverseasAgency(activeTest.agency)) && car.dataSourceType === 'trim-inferred' && car.dataSourceNote && (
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
            <p className="text-sm leading-relaxed">
              {!reviewed(car) && '待复核线索 · '}{groupAdvice.oneLiner}
            </p>
            <div className="text-xs leading-relaxed bg-white/85 px-3 py-2 rounded-[2px]">
              <span className="font-bold text-[var(--text-primary)]">推荐起买版本：</span>
              <span className="text-[var(--text-secondary)]">
                {!reviewed(car) && '待复核线索 · '}{groupAdvice.recommendedTrim || '待群友补充'}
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
                  {airbagText(car)}
                </span>
              </div>
              <FieldEvidenceDetails car={car} label="最低配气囊数"
                evidence={resolveFieldEvidence(car, 'hardware.airbags.baseCount')} />
              <HardwareFields car={car} fields={airbagFields} />
              {hardware.airbags.note && (
                <p className="text-xs leading-relaxed text-[var(--text-secondary)]">
                  {!reviewed(car) && '待复核原注 · '}{hardware.airbags.note}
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
                  {percentage(hardware.bodyStructure.highStrengthSteelRatio)}
                </div>
              </div>
              <div className="bg-[var(--bg-canvas)] p-3 rounded-[2px]">
                <div className="text-[var(--text-muted)]">热成型钢占比</div>
                <div className="font-mono-num text-base font-bold text-[var(--text-primary)] mt-1">
                  {percentage(hardware.bodyStructure.hotFormedSteelRatio)}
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
              <HardwareFields car={car} fields={activeFields} />
            </div>

            <div className="bg-[var(--bg-canvas)] p-3.5 rounded-[2px] space-y-1.5 text-xs">
              <strong>动力电池与电池包防护</strong>
              <BatteryDetails car={car} />
            </div>
          </section>

          {/* 保留原图注和出处，同图跨车展示时另行提示。 */}
          {evidenceImages.length > 0 && (
            <section data-testid="evidence-gallery" className="space-y-2.5">
              <div className="flex items-baseline justify-between gap-2 pb-1 border-b border-[var(--border-subtle)]">
                <h3 className="text-sm font-bold text-[var(--text-primary)]">
                  车型资料图（{evidenceImages.length} 张）
                </h3>
                <span className="text-xs text-[var(--text-muted)]">点击看大图</span>
              </div>
              {evidenceImages.some(img => isShared(img.url)) && (
                <p className="text-xs leading-relaxed text-[var(--text-secondary)]">
                  共用图片也出现在其他车型档案中。请核对图中车型、配置和星号说明。
                </p>
              )}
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
                      <div className="flex flex-wrap gap-1 text-xs font-medium">
                        {img.category && <span className="rounded-[2px] bg-[var(--bg-subtle)] px-1.5 py-0.5 text-[var(--text-secondary)]">
                          {EVIDENCE_CATEGORY_LABELS[img.category]}
                        </span>}
                        {isShared(img.url) && <span className="rounded-[2px] bg-[var(--accent-soft)] px-1.5 py-0.5 text-[var(--accent)]">
                          跨车共用
                        </span>}
                      </div>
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
                className="min-h-[44px] px-2.5 rounded-[2px] border border-[var(--accent)] bg-[var(--accent-soft)] hover:bg-[#BFDBFE] text-[var(--accent)] text-xs font-semibold inline-flex items-center gap-1.5 cursor-pointer transition-colors"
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
            {links.length > 0 ? (
              <div className="grid grid-cols-1 sm:grid-cols-2 gap-2">
                {links.map((link) => (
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
                      <span className="min-w-0">{link.label}</span>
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
          ref={preview}
          role="dialog"
          aria-modal="true"
          aria-label="证据图大图预览"
          className="fixed inset-0 z-[60] bg-[#111418]/96 flex flex-col justify-between p-3 sm:p-6"
          onClick={(e) => {
            if (e.target === e.currentTarget) setLightboxIndex(null);
          }}
        >
          <div className="flex items-center justify-between gap-2 text-white">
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
            <button type="button" onClick={() => setOriginalSize(size => !size)}
              className="ml-auto h-11 shrink-0 cursor-pointer rounded-[2px] bg-white/15 px-3 text-sm hover:bg-white/25">
              {originalSize ? '适应屏幕' : '原尺寸'}
            </button>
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
            className={'relative flex-1 min-h-0 flex items-center justify-center gap-2 sm:gap-4 py-3' +
              (evidenceImages.length > 1 ? ' max-sm:portrait:pb-16' : '')}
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
                className="max-sm:portrait:absolute max-sm:portrait:bottom-2 max-sm:portrait:right-[55%] min-w-[44px] min-h-[44px] px-2.5 rounded-[2px] bg-white/15 hover:bg-white/25 text-white text-sm font-bold cursor-pointer shrink-0"
              >
                ←
              </button>
            )}

            <div ref={photoViewport} tabIndex={originalSize ? 0 : undefined}
              role={originalSize ? 'region' : undefined}
              aria-label={originalSize ? '原尺寸图片，可滚动查看' : undefined}
              onKeyDown={event => {
                if (originalSize && ['ArrowLeft', 'ArrowRight'].includes(event.key)) event.stopPropagation();
              }}
              onClick={event => {
                if (!originalSize && event.target === event.currentTarget) setLightboxIndex(null);
              }}
              className={'flex h-full min-w-0 flex-1 overscroll-contain ' + (originalSize ? 'overflow-auto' : '')}>
              <img
                src={evidenceImages[lightboxIndex].url}
                alt={evidenceImages[lightboxIndex].caption}
                className={'m-auto shrink-0 rounded-[2px] bg-white object-contain shadow-2xl ' +
                  (originalSize ? 'max-w-none' : 'max-h-full max-w-full')}
              />
            </div>

            {evidenceImages.length > 1 && (
              <button
                type="button"
                data-testid="lightbox-next"
                aria-label="下一张"
                onClick={() => setLightboxIndex((lightboxIndex + 1) % evidenceImages.length)}
                className="max-sm:portrait:absolute max-sm:portrait:bottom-2 max-sm:portrait:left-[55%] min-w-[44px] min-h-[44px] px-2.5 rounded-[2px] bg-white/15 hover:bg-white/25 text-white text-sm font-bold cursor-pointer shrink-0"
              >
                →
              </button>
            )}
          </div>

          <div aria-live="polite" aria-atomic="true" className="max-w-3xl w-full mx-auto">
            <div key={lightboxIndex} className="bg-[#1B2028] border border-white/15 rounded-[2px] px-4 py-2.5 text-xs leading-relaxed text-white/90 max-h-[34dvh] overflow-y-auto [overflow-wrap:anywhere]">
              {isShared(evidenceImages[lightboxIndex].url) && (
                <strong className="block text-white">跨车共用 · 请核对图中车型、配置和星号说明</strong>
              )}
              <p>{evidenceImages[lightboxIndex].caption}</p>
              {evidenceImages[lightboxIndex].source && (
                <span className="text-white/75">
                  来源：{evidenceImages[lightboxIndex].source}
                </span>
              )}
            </div>
          </div>
        </div>
      )}
    </div>
  );
}
