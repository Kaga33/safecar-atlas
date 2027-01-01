import { configurationView, hasMaterial, hasUnresolvedEvidence, qualifyBeltClaim, seatbeltNeedsDltLabel, type ConfigurationView } from '../utils/configurationDisplay';
import { advicePreview, archiveSource, beltSummary, overseasSummary, testedTrimLines, warningPreview } from '../utils/cardSummary';
import { reportUncertain } from '../utils/fieldEvidence';
import { airbagText, baseAirbagCount, otdText, positive, reviewed, visibleCounts } from '../utils/hardwareDisplay';
import { agencyName } from '../utils/crashReportDisplay';
import { BODY_LABELS, DATA_SOURCE_LABELS, type CarModel, type CrashTestRecord } from '../types/car';
import { energyDisplay, getPriceView, getSortedCrashTests, getPrimaryCrashTest, isOverseasAgency } from '../utils/carFilters';
import { NcapBreakdown, Stars } from './OverseasNotice';
import { FactValue } from './HardwareDetails';
import { CardNote } from './CardNote';
import { ReadingGuide } from './ReadingGuide';
import { CarSilhouette } from './CarSilhouette';
import { GradeBadge } from './GradeBadge';
import { AlertIcon, ArrowRightIcon, CheckIcon, ChevronDownIcon, CompareIcon, InfoIcon, ReportIcon } from './Icons';
import { VerificationBadge, DltBadge } from './SafetyMetaBadges';
import './CarCard.css';

interface CarCardProps {
  car: CarModel;
  isCompared: boolean;
  compareFull: boolean;
  onToggleCompare: (id: string) => void;
  onOpenDetail: (car: CarModel, report?: CrashTestRecord) => void;
}

function TestedTrim({ test, model }: { test: CrashTestRecord; model: string }) {
  const raw = test.testedTrim || '待核实';
  const lines = testedTrimLines(raw);
  if (lines.length === 1 && !lines[0].codes.length) {
    return <p className="card-trim"><span>实测版本</span>{raw}</p>;
  }
  return <CardNote className="card-trim" title={model + ' · 送测型号与配置'} label={<>
    <span>实测版本</span>
    <span>{lines.map(({ name, codes }, i) => (
      <span className="block" key={i}>{name}{codes.length > 1 && <small>（{codes.length} 个型号）</small>}</span>
    ))}</span>
    <span className="card-link"><span className="sr-only">查看送测型号与配置</span>原文<ChevronDownIcon /></span>
  </>}>
    <h4>{agencyName(test.agency)} · {test.testYear} · {test.protocolVersion}</h4>
    <p>{raw}</p>
    {test.trimWarning && <p>{test.trimWarning}</p>}
    {(lines.length > 1 || lines[0].codes.length > 1) && <p>请按原报告核对各项成绩对应的型号与配置。</p>}
  </CardNote>;
}

function CrashMatrix({ test }: { test: CrashTestRecord }) {
  const { summary, iihsSummary } = test;
  const grades = test.agency === 'C-IASI' && summary ? [
    ['低速耐撞与维修', summary.crashworthinessAndRepair],
    ['车内乘员', summary.occupantSafety],
    ['车外行人', summary.pedestrianSafety],
    ['辅助安全', summary.safetyAssist],
  ] as const : test.agency === 'IIHS' && iihsSummary ? [
    ['小偏置', iihsSummary.smallOverlapFront],
    ['中度偏置', iihsSummary.moderateOverlapFront],
    ['新版侧碰', iihsSummary.sideImpact],
    ['前碰预防', iihsSummary.crashPrevention],
  ] as const : null;
  if (!grades) return <NcapBreakdown test={test} compact />;
  return <div className="card-grades">
    {grades.map(([label, grade]) => <div key={label}>{label}<GradeBadge grade={grade} size="sm" /></div>)}
  </div>;
}

function CardPrice({ car }: { car: CarModel }) {
  const { price } = car;
  const { label, amount, tested } = getPriceView(price);
  const otd = otdText(price);
  const content = <>
    <span className="card-amount">
      <span>{label}</span>
      {tested ? <>
        <span className="card-price-missing">{amount}</span>
        <InfoIcon /><span className="sr-only">价格备注</span>
      </> : <strong>{amount}</strong>}
    </span>
    {(tested || otd || price.note) && <span className="card-price-note">
      {tested && <span>
        <span>{tested.source}送测<span className="@max-[367px]:sr-only">车指导</span>价</span>
        <span className="font-mono-num">{tested.amount}</span>
      </span>}
      {otd && <span className="font-mono-num">{otd}</span>}
      {price.note && !tested && <span><InfoIcon /><span className={otd ? 'sr-only' : undefined}>价格备注</span></span>}
    </span>}
  </>;
  return price.note ? (
    <CardNote className="card-price" label={content} title={car.model + ' · 价格备注'}>
      <div>
        <h4>{label} {amount}</h4>
        {tested && <p>{tested.source}{tested.label} {tested.amount}</p>}
        {otd && <p>{otd}</p>}
      </div>
      <p>{tested
        ? '这里只收录了送测车的指导价。其他版本的价格请按年款和配置另行核对。'
        : '指导价按档案收录的年款和配置列出。实际购车费用还会随地区、时间和优惠条件变化。'}</p>
      <div className="border-t border-[var(--border-subtle)] pt-2">
        <h4>档案原注</h4>
        <p>{price.note}</p>
      </div>
    </CardNote>
  ) : <div className="card-price">{content}</div>;
}

function Curtain({ view }: { view: ConfigurationView }) {
  if (view.kind === 'evidence') {
    const fact = view.evidence;
    if (fact.state === 'present') {
      if (fact.scope === 'standard') return <span className="card-standard"><CheckIcon />标配</span>;
      if (fact.scope === 'partial') return <span className="card-partial">{fact.reason}</span>;
      return fact.reason;
    }
    if (fact.state === 'absent') return '确认未配备';
    if (fact.state === 'na') return '不适用';
    return fact.reason.includes('冲突') ? '记录冲突，待核实' : '待核实';
  }
  if (view.kind === 'excerpt') {
    if (view.qualifier === '按版本区分') return <span className="card-partial">分版本</span>;
    return view.qualifier || view.coverage || '见配置说明';
  }
  return view.text;
}

function CardHardware({ car }: { car: CarModel }) {
  const { airbags, seatbelts } = car.hardware;
  const curtain = configurationView(car, 'curtainStandard');
  const note = hasMaterial(airbags.note) &&
    !(curtain.kind === 'excerpt' && curtain.quotes.includes(airbags.note)) ? airbags.note : undefined;
  const belts = (['front', 'rear'] as const).map(key => ({
    key, spec: seatbelts[key], ...beltSummary(car, key),
  }));
  const verified = reviewed(car);
  const { baseCount, testedCount } = visibleCounts(car);
  const fewerAirbags = verified && positive(baseCount) && positive(testedCount) && baseCount < testedCount;
  const pending = verified ? '' : '待复核原注 · ';
  return <section className="card-hardware">
    <div className="card-line">
      <h3>安全硬件</h3>
      <ReadingGuide />
      <CardNote title={car.model + ' · 配置与座位说明'} className="card-scope"
        label={<>{verified ? '限本档所列版本' : '资料待复核'}<span className="sr-only">，查看配置与座位说明</span><ChevronDownIcon /></>}>
        <h4>气囊配置</h4>
        <p>{airbagText(car)}</p>
        <h4>侧气帘</h4>
        <FactValue car={car} view={curtain} />
        {note && <p>{pending}{note}</p>}
        {belts.map(({ key, spec, full }) => (
          <div key={key}>
            <h4>{key === 'front' ? '前排' : '后排'}安全带 · {full}</h4>
            {seatbeltNeedsDltLabel(spec) && <DltBadge status={spec.dlt} />}
            {hasMaterial(spec.note) && <p>{pending}{qualifyBeltClaim(car, spec.note)}</p>}
          </div>
        ))}
      </CardNote>
    </div>
    <dl>
      <div><dt>最低配气囊</dt><dd>{baseAirbagCount(car)}</dd></div>
      <div><dt>侧气帘</dt><dd><Curtain view={curtain} /></dd></div>
      {belts.map(({ key, label, value }) => (
        <div key={key}>
          <dt>{label}</dt>
          <dd>{value}</dd>
        </div>
      ))}
    </dl>
    {fewerAirbags && <p className="card-warning card-difference">
      <strong>已确认差异</strong>最低配有 {baseCount} 个气囊，本档另有 {testedCount} 个气囊的配置。
    </p>}
    {belts.map(({ key, spec }) => spec.trimWarning && (
      <p className="card-warning" key={key}><strong>{verified ? '安全带适用范围' : '安全带待核'}</strong>{spec.trimWarning}</p>
    ))}
    {hasUnresolvedEvidence(car) && <p className="card-warning"><strong>资料待核</strong>部分配置的适用范围待核实，详见车型资料。</p>}
  </section>;
}

export function CarSummary({ car, title = car.model, energy, onOpenDetail }: {
  car: CarModel;
  title?: string;
  energy?: string;
  onOpenDetail?: CarCardProps['onOpenDetail'];
}) {
  const power = energyDisplay(car);
  const [primary, ...others] = getSortedCrashTests(car);
  const euro = others.find(test => test.agency === 'Euro-NCAP');
  const overseas = primary && isOverseasAgency(primary.agency) ? overseasSummary(primary) : null;
  const { pitfalls, oneLiner, recommendedTrim } = car.groupAdvice;
  const verified = reviewed(car);
  const source = !primary ? archiveSource(car) : null;

  return <div className="car-summary">
    <div className="card-title">
      <div>
        <h2>{title}</h2>
        <div className="card-meta">
          <VerificationBadge car={car} />
          <span>{energy ?? power.label} · {BODY_LABELS[car.bodyType]}</span>
        </div>
      </div>
      <CardPrice car={car} />
    </div>

    <section className={primary ? 'card-report' : 'card-report card-source'}>
      <span className="sr-only">报告来源 · {DATA_SOURCE_LABELS[car.dataSourceType]}</span>
      {primary ? <>
        <div className="card-line">
          <h3 title={primary.testedTrim}>
            <ReportIcon />{agencyName(primary.agency)}
            {primary.ncapScores && <Stars stars={primary.ncapScores.stars} />}
            {overseas?.market && ' · ' + overseas.market}
            <small>{primary.testYear} · {primary.protocolVersion}</small>
          </h3>
          {onOpenDetail && (others.length ? (
            <button type="button" className="card-link" onClick={() => onOpenDetail(car, euro)}>
              查看 {others.length + 1} 份报告
              {euro && <span className="sr-only">，含 Euro NCAP 海外测试，点击先看欧规报告</span>}
              <ChevronDownIcon />
            </button>
          ) : (
            <button type="button" className="card-link" onClick={() => onOpenDetail(car, primary)}>
              {overseas ? '查看完整差异' : '查看报告'}<ChevronDownIcon />
            </button>
          ))}
        </div>
        <CrashMatrix test={primary} />
        <TestedTrim test={primary} model={car.model} />
        {overseas && <p className="card-warning card-overseas"><strong>海外测试</strong>{overseas.warning}</p>}
        {primary.trimWarning && <p className="card-warning"><strong>测试范围</strong>{primary.trimWarning}</p>}
        {power.note && <p className="card-warning"><strong>{power.conflict ? '动力待核' : '测试范围'}</strong>{power.note}</p>}
        {reportUncertain(car, primary) && <p className="card-warning"><strong>资料待核</strong>报告适用范围待核实</p>}
      </> : <>
        <div className="card-line">
          <h3><ReportIcon />{car.verificationSource === 'community-submission' && '人工投稿 · '}暂未收录对应碰撞成绩</h3>
          {car.dataSourceNote && <CardNote title={car.model + ' · 资料依据'} label={<>查看依据<ChevronDownIcon /></>}>
            <p>{car.dataSourceNote}</p>
          </CardNote>}
        </div>
        <p className="card-excerpt">{source?.text}{source?.scope && <><br />{source.scope}</>}</p>
      </>}
    </section>

    <CardHardware car={car} />

    <section className="card-cautions">
      {pitfalls.length > 0 && <>
        <div className="card-line">
          <CardNote title={car.model + ' · 买前留意'} className="card-watch"
            label={<><AlertIcon />买前留意{!verified && <small>待复核线索</small>}
              <span className="card-link">查看全部 {pitfalls.length} 条<ChevronDownIcon /></span></>}>
            {!verified && <h4>待复核线索</h4>}
            <ul>{pitfalls.map((text, i) => <li key={i}>{text}</li>)}</ul>
          </CardNote>
        </div>
        <ul>{warningPreview(car).map((text, i) => <li key={i}><span className="card-excerpt">{text}</span></li>)}</ul>
      </>}
    </section>

    <section className="card-advice">
      <div className="card-line">
        <h3>{verified ? '选购提示' : '待复核线索'}</h3>
        <CardNote title={car.model + ' · 选购建议'} label={<>{verified ? '版本怎么选' : '版本信息（待核验）'}<ChevronDownIcon /></>}>
          <h4>{verified ? '选购提示' : '待复核线索'}</h4>
          <p>{qualifyBeltClaim(car, oneLiner)}</p>
          <h4>版本怎么选</h4>
          <p>{recommendedTrim || '待群友补充'}</p>
        </CardNote>
      </div>
      <p className="card-excerpt">{qualifyBeltClaim(car, advicePreview(car))}</p>
    </section>
  </div>;
}

export function CarCard({ car, isCompared, compareFull, onToggleCompare, onOpenDetail }: CarCardProps) {
  const primary = getPrimaryCrashTest(car);
  return <article className={'catalog-card' + (isCompared ? ' compared' : '')}>
    <CarSilhouette car={car} agency={primary?.agency} testYear={primary?.testYear} compact />
    <CarSummary car={car} onOpenDetail={onOpenDetail} />
    <footer className="card-actions">
      <button type="button" className="card-compare" data-testid={'toggle-compare-' + car.id}
        aria-pressed={isCompared} disabled={!isCompared && compareFull} onClick={() => onToggleCompare(car.id)}>
        {isCompared ? <><CheckIcon />已入对比</> : <><CompareIcon />{compareFull ? '对比已满(3/3)' : '加入对比'}</>}
      </button>
      <button type="button" className="card-link" data-testid={'open-detail-' + car.id}
        onClick={() => onOpenDetail(car)}>
        {primary ? '碰撞细项与避坑' : '硬件参数与避坑'}<ArrowRightIcon />
      </button>
    </footer>
  </article>;
}
