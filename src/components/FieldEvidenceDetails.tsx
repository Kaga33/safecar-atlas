import type { CarModel, SafetyClaim, SafetySource, SafetySubject, SaleVersion } from '../types/car';
import { officialReport, type FieldEvidence } from '../utils/fieldEvidence';

const scopes = {
  all: '全系', unknown: '范围待核实', entry: '入门版', mid_high: '中高配', specific: '指定版型', package: '选装包',
};
const kinds = { spec: '参数表', manual: '手册', crash: '碰撞报告', photo: '同车证据图', notice: '公告' };
const credits = { official: '官方', agency: '机构', anonymous: '匿名' };
const markets = { CN: '中国大陆', EU: '欧洲', US: '美国', unknown: '市场待核实' };
const modes = { high_trim: '仅高配', option: '选装', package: '选装包' };

function range(v: SaleVersion, { scope }: SafetySubject) {
  const trims = 'trimIds' in scope ? scope.trimIds.map(id => v.trims[id]).join('、') : '';
  const pkg = scope.kind === 'package' ? v.packages![scope.packageId].name : '';
  return [markets[v.market], v.modelYear === 'unknown' ? '年款待核实' : v.modelYear + ' 款',
    scopes[scope.kind], trims, pkg].filter(Boolean).join(' · ');
}

function conclusion({ result: r, target }: SafetyClaim) {
  if (r.value === 'unknown') return '待核实';
  if (r.value === 'known') return r.count + ' 个';
  if (r.value === 'partial') return modes[r.mode];
  if (r.value === 'confirmed') return target.fieldKey === 'crashTests' ? '报告关联已核对' : '差异说明已核对';
  return { standard: '已标配', absent: '确认未配备', short: '短气帘', full: '贯穿气帘', na: '不适用' }[r.value];
}

function Sources({ car, sources }: { car: CarModel; sources: SafetySource[] }) {
  return <ul className="space-y-1">
    {sources.map(({ ref, kind, credit, locator, review }, i) => {
      const url = ref.type === 'report'
        ? car.crashTests.map(officialReport).find(r => r?.key === ref.reportKey)?.url : ref.url;
      return <li key={i}>
        <a href={url} target="_blank" rel="noopener noreferrer" className="text-[var(--accent)] underline">
          {credits[credit]} · {kinds[kind]}
        </a>
        {' · '}{review.status === 'checked' ? '来源已核对 ' + review.checkedAt : '来源待核实'}
        <p>{[locator.page && '第 ' + locator.page + ' 页', locator.section, locator.region,
          locator.excerpt && '“' + locator.excerpt + '”'].filter(Boolean).join(' · ')}</p>
      </li>;
    })}
  </ul>;
}

export function FieldEvidenceDetails({ car, label, evidence }: {
  car: CarModel; label: string; evidence: FieldEvidence | null;
}) {
  if (!evidence) return null;
  const { entries, state, sample } = evidence;
  return <details className="w-full break-words text-xs tabular-nums leading-relaxed text-[var(--text-secondary)]">
    <summary className="min-h-11 py-3 cursor-pointer text-[var(--accent)]">
      {label} · 版本与证据{state === 'unknown' && ' · 待核实'}
    </summary>
    {state === 'unknown' && <p>{evidence.reason}</p>}
    {sample && <div className="pb-2">
      <p>送测 · {markets[sample.link.testMarket]} · {sample.link.sampleModelYear === 'unknown'
        ? '年款待核实' : sample.link.sampleModelYear + ' 款'} · {sample.link.sampleTrim === 'unknown'
        ? '版型待核实' : sample.link.sampleTrim}</p>
      <p>对照 · {range(sample.version, sample.link.comparedTo)} · {{
        unknown: '关系待核实', different: '存在差异', matched_fields: '仅所核字段匹配',
      }[sample.link.relation]}</p>
      <Sources car={car} sources={sample.sources} />
    </div>}
    {entries.map(({ claim, version, sources }, i) => <div key={i} className="pb-2">
      <p>{range(version, claim.appliesTo)}</p>
      <p>{conclusion(claim)}{claim.review.status === 'checked' && ' · 字段已核对 ' + claim.review.checkedAt}</p>
      <Sources car={car} sources={sources} />
    </div>)}
  </details>;
}
