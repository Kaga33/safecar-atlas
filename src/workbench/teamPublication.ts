import type { Env } from './teamAuth';
import { catalog, teamBase, type Card } from './teamContract';
import { isActiveCar } from '../utils/catalogVisibility';

export type Release = { outcome: 'listed' | 'protected' | 'year'; carId: string };
type Receipt = Release & { source: string; ref: string; rev: number };

// These are manually recorded after checking the public site. An acceptance,
// a title match or a local preview must never produce a publication badge.
export function releaseText(release: Release) {
  return release.outcome === 'listed' ? '登记时有收录 · 当前内容请核对官网' :
    release.outcome === 'year' ? '登记时未收录 · 需分开核对年款' : '登记时未收录 · 已核验车专项更正';
}

export function releaseCar(value?: Release) {
  if (!value || !['listed','protected','year'].includes(value.outcome)) return;
  return catalog.find(c => c.id === value.carId && isActiveCar(c));
}

export async function releases(env: Env, kind: 'draft' | 'survey') {
  const records = new Map<string,Release>();
  const { results } = await env.DB.prepare(
    'SELECT source,ref,rev,car_id AS carId,outcome FROM team_publications WHERE snapshot=? AND kind=?',
  ).bind(teamBase,kind).all<Receipt>();
  for (const r of results) {
    if (releaseCar(r)) records.set([r.source,r.ref,r.rev].join(':'),{outcome:r.outcome,carId:r.carId});
  }
  return records;
}

// A pre-existing edit must link back to the exact car. Newly created cars
// historically received a different public ID after an independent review.
export function matchesRelease(item: Card, release = item.release) {
  return !!release && item.base !== teamBase && item.status === 'accepted' &&
    (item.kind === 'new_car' || item.target === release.carId) && !!releaseCar(release);
}

export async function annotateDrafts<T extends Card>(
  env:Env, items:T[],
) {
  const archived=items.filter(item=>item.status==='accepted' && item.base!==teamBase);
  if (!archived.length) return;
  const found=await releases(env,'draft').catch(()=>undefined);
  for (const item of archived) {
    const result=found?.get([item.base,item.id,item.rev].join(':'));
    if (result && matchesRelease(item, result)) item.release=result;
  }
}
