import { powerNames, type Version } from '../utils/versionRelease';

type Identity = Pick<Version, 'generation' | 'modelYear' | 'power' | 'trim'>;

export function identityFields(v: Identity) {
  return {
    代际: v.generation === 'unknown' ? '代际待核实' : '第' + v.generation + '代',
    年款: v.modelYear === 'unknown' ? '年款待核实' : v.modelYear + '款',
    动力: v.power === 'unknown' ? '动力待核实' : powerNames[v.power],
    配置: v.trim?.trim() || '配置待核实',
  };
}

export function VersionIdentity({ version, neutral = false }: { version: Identity; neutral?: boolean }) {
  const values = identityFields(version);
  const tone = neutral ? 'bg-[var(--bg-subtle)] text-[var(--text-secondary)]'
    : 'bg-[var(--accent-soft)] text-[var(--consensus-reliable-fg)]';
  return <div className="flex flex-wrap gap-1.5 text-[13px] font-semibold tabular-nums">
    {Object.entries(values).map(([field, value]) => (
      <span key={field} className={'rounded-[2px] px-2 py-1 ' + tone}>
        {value}
      </span>
    ))}
  </div>;
}
