import type { Env } from './teamAuth';
import { catalog, teamBase } from './teamContract';
import { isActiveCar } from '../utils/catalogVisibility';

export type Release = { outcome: 'listed' | 'protected' | 'year'; carId: string };
type Receipt = Release & { source: string; ref: string; rev: number };

// These are manually recorded after checking the public site. An acceptance,
// a title match or a local preview must never produce a publication badge.
export function releaseText(release: Release) {
  return release.outcome === 'listed' ? '官网已收录 · 以公开版本为准' :
    release.outcome === 'year' ? '未发布 · 需分开核对年款' : '未发布 · 已核验车专项更正';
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

export async function annotateDrafts<T extends {id:string;status:string;base:string;rev:number;release?:Release}>(
  env:Env, items:T[],
) {
  const archived=items.filter(item=>item.status==='accepted' && item.base!==teamBase);
  if (!archived.length) return;
  const found=await releases(env,'draft').catch(()=>undefined);
  for (const item of archived) {
    const result=found?.get([item.base,item.id,item.rev].join(':'));
    if (result) item.release=result;
  }
}
