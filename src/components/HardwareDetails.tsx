import type { CarModel } from '../types/car';
import { resolveFieldEvidence } from '../utils/fieldEvidence';
import { FieldEvidenceDetails } from './FieldEvidenceDetails';
import { configurationRows, configurationView, hasMaterial, type ConfigurationView } from '../utils/configurationDisplay';
import { batteryEvidence, hardwareKey, reviewed, type HardwareField } from '../utils/hardwareDisplay';
import { EvidenceBadge } from './SafetyMetaBadges';

export function FactValue({ car, view, compact }: {
  car: CarModel; view: ConfigurationView; compact?: boolean;
}) {
  if (view.kind === 'evidence') return <EvidenceBadge value={view.evidence} />;
  if (view.kind !== 'excerpt') {
    return <span className={view.kind === 'missing'
      ? 'text-[var(--text-muted)]' : 'font-medium text-[var(--text-secondary)]'}>{view.text}</span>;
  }

  const { quotes, qualifier, coverage } = view;
  if (compact && quotes.join('').length > 54) {
    return <span className="text-[var(--text-secondary)]">{coverage || qualifier || '见版本说明'} · 查看详情</span>;
  }
  const quoteLine = (quote: string) => <p key={quote}>
    {!reviewed(car) && <span className="text-[var(--text-secondary)]">待复核原注 · </span>}{quote}
  </p>;
  if (compact) return <span>{coverage || qualifier || quotes[0]}</span>;
  // The primary statement and any correction stay in view. Additional
  // descriptions of a difference already named in the original can expand.
  const original = quotes[0];
  const repeat = /缺少|无中央|无澳洲|未配备|起配备|取消/.test(original);
  const more = quotes.slice(repeat ? 1 : 2);
  const showAll = more.some(q => /更正|修正|取消|例外|适用|不含|未配备|入门版/.test(q));
  const visible = showAll ? quotes : quotes.slice(0, quotes.length - more.length);
  return <div className="space-y-1 break-words text-xs leading-relaxed text-[var(--text-primary)]">
    {coverage && <span className="block font-semibold">{coverage}</span>}
    {qualifier && <span className="font-semibold text-[var(--accent)]">{qualifier}</span>}
    {visible.map(quoteLine)}
    {!showAll && more.length > 0 && <details>
      <summary className="min-h-11 cursor-pointer py-3 text-[var(--accent)]">另有 {more.length} 条相关说明</summary>
      {more.map(quoteLine)}
    </details>}
  </div>;
}

export function ConfigurationFact({ car, field, compact }: {
  car: CarModel; field: HardwareField; compact?: boolean;
}) {
  return <FactValue car={car} view={configurationView(car, field)} compact={compact} />;
}

export function HardwareFields({ car, fields, note }: {
  car: CarModel;
  fields: Partial<Record<HardwareField, string>>;
  note?: string;
}) {
  const rows = configurationRows(car, fields);
  const noteShown = note && rows.some(({ view }) => view.kind === 'excerpt' && view.quotes.includes(note));
  return <>
    <dl className="divide-y divide-[var(--border-subtle)] text-xs">
      {rows.map(({ keys, labels, view }) => (
        <div key={keys[0]} data-config={keys.join(' ')}
          className="flex flex-wrap items-baseline justify-between gap-x-2 gap-y-1 py-2 first:pt-0 last:pb-0">
          <dt className="font-semibold">{labels.join('、')}</dt>
          <dd className={view.kind === 'excerpt' && view.quotes.join('').length > 22
            ? 'w-full border-l-2 border-[var(--border-strong)] pl-2' : 'min-w-0'}>
            <FactValue car={car} view={view} />
          </dd>
          {Object.hasOwn(car, 'safetyProfile') && keys.map((field, index) =>
            <dd key={field} className="w-full empty:hidden">
              <FieldEvidenceDetails car={car} label={labels[index]}
                evidence={resolveFieldEvidence(car, hardwareKey(field))} />
              {field === 'curtainStandard' && <FieldEvidenceDetails car={car} label="气帘形态"
                evidence={resolveFieldEvidence(car, 'hardware.airbags.curtainType')} />}
            </dd>)}
        </div>
      ))}
    </dl>
    {note && !noteShown && <p className="text-xs leading-relaxed text-[var(--text-secondary)]">
      {!reviewed(car) && '待复核原注 · '}{note}
    </p>}
  </>;
}

export function BatteryDetails({ car }: { car: CarModel }) {
  const battery = car.hardware.batterySafety;
  const evidence = batteryEvidence(car);
  if (evidence?.state === 'unknown' && (!battery ||
      (![battery.chemistry, battery.packProtection, battery.cellSupplier, battery.note].some(hasMaterial) &&
       car.energyType !== 'ice'))) {
    return <p className="text-xs text-[var(--text-muted)]">暂无资料</p>;
  }
  return (
    <div className="space-y-1 text-xs leading-relaxed">
      {evidence && <EvidenceBadge value={evidence} />}
      {battery && <>
        {hasMaterial(battery.chemistry) && <p>化学体系 · {battery.chemistry}</p>}
        {hasMaterial(battery.packProtection) && <p>结构防护 · {battery.packProtection}</p>}
        {hasMaterial(battery.cellSupplier) && <p>电芯来源 · {battery.cellSupplier}</p>}
        {hasMaterial(battery.note) && <p>{battery.note}</p>}
      </>}
    </div>
  );
}

export function PriceNote({ car }: { car: CarModel }) {
  return car.price.note ? (
    <details className="text-xs leading-relaxed text-[var(--text-secondary)]">
      <summary className="min-h-11 py-3 cursor-pointer text-[var(--accent)]">价格备注</summary>
      <p>{car.price.note}</p>
    </details>
  ) : null;
}
