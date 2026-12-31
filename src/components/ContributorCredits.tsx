import type { ContributorRecord } from '../types/car';

export function ContributorCredits({ contributors = [] }: { contributors?: ContributorRecord[] }) {
  // Only the published records describe who contributed what. A nickname
  // (especially an anonymous one) is not a unique identifier.
  const projects = new Map<string, ContributorRecord[]>();
  for (const record of contributors) {
    for (const item of new Set(record.items)) {
      const authors = projects.get(item);
      if (authors) authors.push(record);
      else projects.set(item, [record]);
    }
  }
  if (!projects.size) return null;

  return (
    <section data-testid="contributor-credits" className="space-y-2">
      <h3 className="text-sm font-bold text-[var(--text-primary)]">资料共建</h3>
      <p className="text-xs leading-relaxed text-[var(--text-secondary)]">
        署名只对应所列项目。审核人员的身份不随资料公开。
      </p>
      <dl className="text-xs leading-relaxed [overflow-wrap:anywhere]">
        {Array.from(projects, ([item, authors]) => (
          <div key={item} className="grid grid-cols-2 gap-x-3 border-t border-[var(--border-subtle)] py-2">
            <dt className="font-medium text-[var(--text-primary)]">{item}</dt>
            <dd>
              <ul className="space-y-1.5">
                {authors.map(({ name, date }, index) => (
                  <li key={index} className="flex flex-wrap items-baseline justify-between gap-x-2">
                    <bdi className="font-semibold text-[var(--text-primary)]">{name.trim() || '匿名群友'}</bdi>
                    {date && <time dateTime={date} className="font-mono-num text-[var(--text-muted)]">{date}</time>}
                  </li>
                ))}
              </ul>
            </dd>
          </div>
        ))}
      </dl>
    </section>
  );
}
