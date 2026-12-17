import type { Proposal } from '../api';
import { versionGroups, type VersionGroup, type versionPreview } from '../versionPreview';

type Summary = ReturnType<typeof versionPreview>;
const link = 'min-h-11 cursor-pointer px-2 text-sm font-semibold text-[var(--accent)]';

export function VersionGroups({ current, view, select }: {
  current: VersionGroup; view: Summary; select: (group: VersionGroup) => void;
}) {
  return <nav aria-label="版本申请分组" className="grid grid-cols-3 gap-1.5">
    {(Object.keys(versionGroups) as VersionGroup[]).map(group => (
      <button key={group} type="button" aria-pressed={group === current} onClick={() => select(group)}
        className="min-h-11 cursor-pointer rounded-[2px] border border-[var(--border-default)] bg-[var(--bg-canvas)] px-1 py-1 text-[13px] aria-pressed:border-[var(--accent)] aria-pressed:bg-[var(--accent)] aria-pressed:font-bold aria-pressed:text-white">
        {versionGroups[group]}
        <span className="block text-xs">{group === 'identity' && !view.missing.identity
          ? (view.comparing ? '已改 ' : '已填 ') + view.count + ' 项'
          : view.missing[group] ? '待补充' : '已填写'}</span>
      </button>
    ))}
  </nav>;
}

export function VersionPreview({ form, kind, target, correction, view, edit, admin }: {
  admin: boolean;
  form: Proposal; kind: string; target?: string; correction?: string; view: Summary; edit?: (group: VersionGroup) => void;
}) {
  function title(group: VersionGroup) {
    return <div className="flex min-h-11 items-center justify-between">
      <h3 className="border-l-[3px] border-[var(--accent)] pl-2 text-base font-bold">{versionGroups[group]}</h3>
      {edit && <button type="button" className={link} aria-label={'修改' + versionGroups[group]}
        onClick={() => edit(group)}>修改</button>}
    </div>;
  }
  return <>
    <div>
      {title('series')}
      <p>{kind} · {form.seriesName.trim() || '车系待填写'}</p>
      {target && <p className="mt-1 text-[var(--text-secondary)]">车系归属 · {target}</p>}
      {correction && <p className="mt-1 text-[var(--text-secondary)]">纠错对象 · {correction}</p>}
      {admin && form.kind === 'correction' && form.versionId && !correction && <details>
        <summary className="min-h-11 cursor-pointer py-3">查看纠错版本编号</summary>
        <p>{form.versionId}</p>
      </details>}
      {view.missing.series && <p className="font-semibold">{view.missing.series}</p>}
    </div>
    <div>
      {title('identity')}
      <p className="mb-2 text-[13px] text-[var(--text-secondary)]">
        {view.comparing ? (view.count ? '与已登记版本对照，已改 ' + view.count + ' 项。' : '四项资料与已登记版本一致。')
          : form.kind === 'correction' ? '无可对照的原值，仅显示申请内容。'
          : form.origin ? '以下为跨基线复核的版本资料。' : '本次申请新增版本，未填写的项目保留待核实。'}
      </p>
      {view.missing.identity && <p className="font-semibold">{view.missing.identity}</p>}
      {!(view.sourceChanged && !view.count) && view.rows.map(row => <div key={row.field} className="space-y-1.5 border-t border-[var(--border-default)] py-2.5">
        <h4 className="font-semibold">{row.label}</h4>
        {view.comparing && row.changed && <p className="flex gap-3 text-[var(--text-secondary)]">
          <span className="shrink-0">原资料</span><span>{row.before}</span>
        </p>}
        <p className="flex gap-3">
          <span className="shrink-0 text-[var(--text-secondary)]">{view.comparing && !row.changed ? '未修改' : '建议值'}</span>
          <span className={row.changed ? 'font-semibold text-[var(--accent)]' : ''}>{row.after}</span>
        </p>
      </div>)}
    </div>
    <div className="space-y-1">
      {title('evidence')}
      {view.sourceChanged && <p>原来源 · {view.previousSource}</p>}
      <p className="text-[var(--text-secondary)]">{view.sourceChanged ? '新来源链接' : '公开来源链接'}</p>
      <p>{form.sourceUrl.trim() || '未填写'}</p>
      <p className="pt-2 text-[var(--text-secondary)]">依据说明</p>
      <p className="whitespace-pre-wrap">{form.note.trim() || '未填写'}</p>
      {view.missing.evidence && <p className="font-semibold">{view.missing.evidence}</p>}
      {!edit && form.sourceUrl && <a className={link + ' inline-flex items-center'} href={form.sourceUrl}
        target="_blank" rel="noreferrer">打开申请来源</a>}
    </div>
  </>;
}
