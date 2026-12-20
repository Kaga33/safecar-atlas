import { useMemo, useRef, useState } from 'react';
import { BODY_LABELS, ENERGY_LABELS, type CarModel } from '../../types/car';
import { isActiveCar } from '../../utils/catalogVisibility';
import { carTitle, groupCars, type DirectoryCar, type DirectoryFilter } from '../carDirectory';
import { PriorityBadge, PriorityShortcut } from './ReviewPriority';

const filters = [['all', '全部'], ['pending', '待核验'], ['verified', '已核验']] as const;
const editFilters = [filters[0], ['priority', '优先复核'], filters[1], filters[2]] as const;
type PickerFilter = DirectoryFilter | 'priority';

type PickerProps = {
  label?: string;
  onPick: (id: string) => void;
} & (
  | { history?: false; cars: readonly CarModel[]; priorities?: ReadonlyMap<string, string> }
  | { history: true; cars: readonly DirectoryCar[]; priorities?: never }
);

export function CarPicker(props: PickerProps) {
  const { onPick, label = '搜索车型并编辑', priorities } = props;
  const cars = useMemo(() => props.history ? props.cars : props.cars.filter(isActiveCar),
    [props.cars, props.history]);
  const dialog = useRef<HTMLDialogElement>(null);
  const list = useRef<HTMLDivElement>(null);
  const [query, setQuery] = useState('');
  const [filter, setFilter] = useState<PickerFilter>('all');
  const [open, setOpen] = useState(false);
  const priorityOnly = filter === 'priority';
  const groups = useMemo(() => {
    if (!open) return [];
    return filter === 'priority'
      ? groupCars(cars.filter(car => priorities?.has(car.id)), query, 'pending')
      : groupCars(cars, query, filter);
  }, [cars, query, filter, open, priorities]);
  const count = groups.reduce((n, g) => n + g.entries.length, 0);
  const resultCount = <span role="status" className="ml-auto text-xs text-[var(--text-secondary)]">{groups.length} 品牌 · {count} 台</span>;
  function show(initial: PickerFilter) {
    setFilter(initial);
    setOpen(true);
    dialog.current?.showModal();
  }
  function reset() {
    setQuery('');
    setFilter('all');
    list.current?.scrollTo(0, 0);
  }

  function row(car: DirectoryCar) {
    const topic = priorities?.get(car.id);
    return (
      <button key={car.id} type="button" onClick={() => { dialog.current?.close(); onPick(car.id); }}
        className="block min-h-14 w-full cursor-pointer border-b border-[var(--border-subtle)] px-4 py-3 text-left hover:bg-[var(--accent-soft)]">
        <span className="flex items-center justify-between gap-2">
          <span className="min-w-0 break-all text-base font-semibold">{carTitle(car)}
            <span className="block text-xs font-normal text-[var(--text-secondary)]">{BODY_LABELS[car.bodyType]} · {ENERGY_LABELS[car.energyType]}</span>
          </span>
          <span className="shrink-0 space-y-1 text-right text-xs text-[var(--text-secondary)]">
            {topic && !priorityOnly && <PriorityBadge />}
            <span className="block">{car.verificationStatus === 'community-verified' ? '已核验 · 更正需审批' : '待核验'} ›</span>
          </span>
        </span>
        {priorityOnly && <span className="wb-review-topic mt-1 block text-sm text-[var(--text-secondary)]">{topic}</span>}
      </button>
    );
  }

  return <>
    {!!priorities?.size && <PriorityShortcut count={priorities.size} onOpen={() => show('priority')} />}
    <button type="button" className="order-first h-full min-h-11 cursor-pointer rounded-[2px] border border-[var(--border-default)] bg-[var(--bg-subtle)] px-1 py-1 text-[13px] font-semibold hover:border-[var(--accent)] hover:text-[var(--accent)]"
      aria-haspopup="dialog" onClick={() => show('all')}>
      <span className="text-balance">{label}</span>
    </button>
    <dialog ref={dialog} aria-label="选择车型" onClose={() => { setOpen(false); reset(); }}
      className="m-auto h-dvh max-h-dvh w-full max-w-xl bg-white text-[var(--text-primary)] backdrop:bg-black/40 sm:h-[80dvh] sm:rounded">
      <div className="flex h-full flex-col">
        <div className="border-b border-[var(--border-default)] px-4 pt-2">
          <div className="flex items-center justify-between gap-2">
            <h2 className="text-lg font-bold">选择车型</h2>
            {!!priorities?.size && resultCount}
            <button type="button" className="min-h-11 min-w-11 cursor-pointer text-sm" onClick={() => dialog.current?.close()}>关闭</button>
          </div>
          <div className='flex gap-2'>
          <input type="search" aria-label="搜索品牌或车型" placeholder="品牌、车型或拼音，如 零跑 C16" value={query}
            className="min-h-11 min-w-0 flex-1 rounded-sm border border-[var(--border-strong)] px-3 text-base focus:outline-[var(--accent)]"
            onChange={e => { setQuery(e.target.value); list.current?.scrollTo(0, 0); }} />
          {query && <button type="button" className="min-h-11 min-w-11 cursor-pointer text-sm text-[var(--accent)]" onClick={() => { setQuery(''); list.current?.scrollTo(0, 0); }}>清空</button>}
          </div>
          <div className={priorities?.size ? 'flex flex-wrap items-center justify-between' : 'flex flex-wrap items-center gap-x-3'}>
            {(priorities?.size ? editFilters : filters).map(([key, label]) => <button type="button" key={key} aria-pressed={filter === key}
              className="min-h-11 min-w-11 cursor-pointer border-b-2 border-transparent text-sm aria-pressed:border-[var(--accent)] aria-pressed:font-bold aria-pressed:text-[var(--accent)]"
              onClick={() => { setFilter(key); list.current?.scrollTo(0, 0); }}>{label}</button>)}
            {!priorities?.size && resultCount}
          </div>
          {!priorityOnly && groups.length > 6 && <label className="flex items-center gap-2 text-sm">快速定位
            <select className="min-h-11 min-w-0 flex-1 text-base" aria-label="按首字母定位品牌" value="" onChange={e => {
              const section = list.current?.children[Number(e.target.value)] as HTMLDetailsElement | undefined;
              if (section) { section.open = true; section.scrollIntoView({ block: 'start' }); section.querySelector('summary')?.focus({ preventScroll: true }); }
            }}>
              <option value="" disabled>按首字母跳到品牌</option>
              {groups.map((g, i) => <option key={g.brand} value={i}>{g.letter} · {g.brand}</option>)}
            </select>
          </label>}
        </div>
        <div ref={list} className="min-h-0 flex-1 overflow-y-auto overscroll-contain pb-6">
          {priorityOnly ? groups.flatMap(g => g.entries.map(row)) : groups.map(({brand, entries}) =>
            <details key={JSON.stringify([brand, query, filter])} open>
              <summary className="min-h-11 cursor-pointer bg-[var(--bg-subtle)] px-4 py-3 text-sm font-bold">{brand} · {entries.length} 台</summary>
              {entries.map(row)}
            </details>)}
          {!count && <div className="p-6 text-center text-sm">
            {cars.length ? '没有匹配车型，请换个关键词' : '车型库暂时为空'}
            <button type="button" onClick={reset} className="mx-auto block min-h-11 text-[var(--accent)]">清空筛选</button>
          </div>}
        </div>
      </div>
    </dialog>
  </>;
}
