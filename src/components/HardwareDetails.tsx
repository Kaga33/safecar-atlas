import type { CarModel } from '../types/car';
import { batteryEvidence, hardwareEvidence, type HardwareField } from '../utils/hardwareDisplay';
import { EvidenceBadge } from './SafetyMetaBadges';

export function HardwareFields({ car, fields }: {
  car: CarModel;
  fields: Partial<Record<HardwareField, string>>;
}) {
  return (
    <dl className="space-y-2 text-xs">
      {Object.entries(fields).map(([field, label]) => (
        <div key={field} className="flex flex-wrap items-center justify-between gap-1">
          <dt>{label}</dt>
          <dd><EvidenceBadge value={hardwareEvidence(car, field as HardwareField)} /></dd>
        </div>
      ))}
    </dl>
  );
}

export function BatteryDetails({ car }: { car: CarModel }) {
  const battery = car.hardware.batterySafety;
  const evidence = batteryEvidence(car);
  return (
    <div className="space-y-1 text-xs leading-relaxed">
      {evidence && <EvidenceBadge value={evidence} />}
      {battery && <>
        <p>化学体系 · {battery.chemistry}</p>
        <p>结构防护 · {battery.packProtection}</p>
        {battery.cellSupplier && <p>电芯来源 · {battery.cellSupplier}</p>}
        {battery.note && <p>{battery.note}</p>}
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
