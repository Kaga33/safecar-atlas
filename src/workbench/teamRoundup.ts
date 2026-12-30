import type { Env } from './teamAuth';
import { record, teamBase } from './teamSession';
import type { Card } from './teamContract';
import { stagingLifetimeSeconds } from './teamGallery';

const counts = ['drafts','returned','submitted','reviewing','historicalOpen','accepted','historicalAccepted'] as const;
export type Roundup = Record<(typeof counts)[number], number> & { uploads?: number; expiredParts?: number };

export function validRoundup(value: unknown): value is Roundup {
  const count = (n: unknown) => Number.isSafeInteger(n) && Number(n) >= 0;
  return record(value) && counts.every(key => count(value[key])) &&
    (value.uploads === undefined || count(value.uploads)) &&
    (value.expiredParts === undefined || (count(value.expiredParts) && value.uploads !== undefined &&
      (value.expiredParts === 0 || value.uploads !== 0)));
}

// Aggregate in D1 over the latest revision of each application, not over
// the visible page. An open draft is distinct from an item awaiting audit.
export async function getRoundup(env: Env, admin: boolean): Promise<Roundup | null> {
  const data = await env.DB.prepare(`
    WITH head AS (
      SELECT status, base = ? AS current FROM revisions r
      WHERE NOT EXISTS (SELECT 1 FROM revisions newer WHERE newer.id=r.id AND newer.rev>r.rev)
    ) SELECT count(CASE WHEN current AND status='draft' THEN 1 END) AS drafts,
      count(CASE WHEN current AND status='returned' THEN 1 END) AS returned,
      count(CASE WHEN current AND status='submitted' THEN 1 END) AS submitted,
      count(CASE WHEN current AND status='reviewing' THEN 1 END) AS reviewing,
      count(CASE WHEN NOT current AND status IN ('draft','returned','submitted','reviewing') THEN 1 END) AS historicalOpen,
      count(CASE WHEN current AND status='accepted' THEN 1 END) AS accepted,
      count(CASE WHEN NOT current AND status='accepted' THEN 1 END) AS historicalAccepted
      ${admin ? `, (SELECT count(DISTINCT photo) FROM gallery_staging) AS uploads,
        (SELECT count(*) FROM gallery_staging WHERE updated<=unixepoch()-${stagingLifetimeSeconds}) AS expiredParts` : ''}
      FROM head`).bind(teamBase).first<Roundup>();
  return validRoundup(data) ? data : null;
}

// Only field names leave the Worker in the batch listing. The regular
// detail endpoint still checks image access and gates every action.
export type BatchHint = { keys: string[]; independent: boolean };
export function summarize(item: Card & { draftKeys?: string; independent?: number }): BatchHint | undefined {
  if (item.status !== 'accepted' || typeof item.draftKeys !== 'string') return;
  try {
    const keys: unknown = JSON.parse(item.draftKeys);
    if (!Array.isArray(keys) || !keys.every(key => typeof key === 'string' &&
      /^[a-zA-Z][a-zA-Z0-9.]{0,119}$/.test(key))) return;
    return { keys, independent: item.independent === 1 };
  } catch { return; }
}
