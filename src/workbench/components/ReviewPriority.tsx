import { ArrowRightIcon } from '../../components/Icons';
import { carTitle, groupCars, type DirectoryCar } from '../carDirectory';
import '../reviewPriority.css';

export function PriorityBadge() {
  return <span className="inline-flex shrink-0 items-center rounded-[2px] bg-[var(--accent)] px-1.5 py-0.5 text-xs font-semibold text-white">优先复核</span>;
}

export function PriorityNote({ topic, readOnly }: { topic?: string; readOnly?: boolean }) {
  if (!topic) return null;
  return (
    <aside aria-label="复核要点" className="space-y-1 border-l-[3px] border-[var(--accent)] bg-[#EFF6FF] p-3 text-sm leading-relaxed text-[#1E3A8A]">
      <div className="flex flex-wrap items-center gap-2"><PriorityBadge />基础项已填，仍待人工核验</div>
      <p className="wb-review-topic font-semibold">{topic}</p>
      <p>{readOnly ? '核对依据中的国内年款、具体配置和来源，留意最低配与送测车的差别。'
        : '请在依据摘要中写明国内年款、具体配置和来源，区分最低配与送测车。'}</p>
    </aside>
  );
}

const entry = 'wb-review-entry order-first min-h-11 cursor-pointer rounded-sm px-3 py-2 text-left text-sm';

export function PriorityShortcut({ count, onOpen }: { count: number; onOpen: () => void }) {
  return (
    <button type="button" aria-haspopup="dialog" className={entry} onClick={onOpen}>
      <span className="flex items-center justify-between gap-2">
        <span className="flex flex-wrap items-center gap-2">
          <PriorityBadge /><strong>{count} 台</strong>
          <span className="text-xs">基础项已填，请核对年款和配置</span>
        </span>
        <ArrowRightIcon className="h-5 w-5 shrink-0" aria-hidden />
      </span>
    </button>
  );
}

// Owners can see the same checklist, without receiving a picker or a draft action.
export function PriorityOverview({ cars, priorities }: {
  cars: readonly DirectoryCar[]; priorities: ReadonlyMap<string, string>;
}) {
  if (!priorities.size) return null;
  const groups = groupCars(cars.filter(car => priorities.has(car.id)), '', 'pending');
  return (
    <details>
      <summary className={entry}><PriorityBadge />　{priorities.size} 台 · 查看复核要点</summary>
      <p className="py-2 text-sm">基础项已填，仍待人工核验。编辑可从「优先复核」选择车型。</p>
      <ul className="text-sm">
        {groups.flatMap(g => g.entries).map(car => (
          <li key={car.id} className="border-b border-[var(--border-subtle)] py-2">
            <strong>{carTitle(car)}</strong>
            <p className="wb-review-topic mt-1 text-[var(--text-secondary)]">{priorities.get(car.id)}</p>
          </li>
        ))}
      </ul>
    </details>
  );
}
