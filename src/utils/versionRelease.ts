import type { CarModel } from '../types/car';
import { buildSeries, validVersionSources, type VersionMapping, type Power, type Series } from '../workbench/versionContract';
import { brandAliases, carTitle } from '../workbench/carDirectory';
import { isPowerQuery, isVersionTerm, modelSearchTerms, modelSearchText } from './modelSearch';
import { energyDisplay } from './vehicleEnergy';

export const powerNames: Record<Power, string> = {
  ICE: '燃油 ICE', HEV: '油混 HEV', PHEV: '插混 PHEV', REEV: '增程 REEV', BEV: '纯电 BEV', unknown: '待核实',
};
export type Version = Series['versions'][number];
export type CatalogSource = {
  cars: CarModel[]; baseCommit: string; baseCatalogJsonSha256: string;
  versionMappings: Record<string, VersionMapping[]>; mappingRevisions: Record<string, number>;
  versionSourceHosts: readonly string[];
};
export const priceNames = {
  msrpMin: '指导价下限', msrpMax: '指导价上限', referenceOtdMin: '落地价下限', referenceOtdMax: '落地价上限',
};
export type Candidate = { carId: string; versionId: string;
  price?: Partial<Record<keyof typeof priceNames, number>>; keywords?: string[] };

const object = (v: unknown): v is Record<string, unknown> => !!v && typeof v === 'object' && !Array.isArray(v);
const keys = (v: Record<string, unknown>, names: string[]) =>
  Object.keys(v).every(k => names.includes(k)) && Object.keys(v).length === names.length;
function assert(ok: unknown): asserts ok {
  if (!ok) throw new Error('候选包与当前基线、版本或允许展示的字段不符，请刷新核对。');
}

// Only consume a response from the authenticated package endpoint. A checksum is not approval.
export async function readCandidate(catalog: CatalogSource, scope: { carId: string; versionId: string },
  result: { contents: string; sha256: string }): Promise<Candidate> {
  const { carId, versionId } = scope;
  const { contents, sha256 } = result;
  assert(contents.length <= 65536 && /^[0-9a-f]{64}$/.test(sha256));
  const data = JSON.parse(contents);
  assert(object(data) && keys(data, ['schema', 'baseCommit', 'catalogSha256', 'carSha256', 'mappingRevision',
    'mapping', 'changes', 'sha256']) && data.schema === 'SafeCarVersionV1' && data.sha256 === sha256);
  // Preserve the server's canonical numeric representation (including e.g. 19.0).
  const bytes = new TextEncoder().encode(contents.replace(',"sha256":"' + sha256 + '"', ''));
  const hash = new Uint8Array(await crypto.subtle.digest('SHA-256', bytes));
  assert(Array.from(hash, b => b.toString(16).padStart(2, '0')).join('') === sha256);
  assert(data.baseCommit === catalog.baseCommit && data.catalogSha256 === catalog.baseCatalogJsonSha256 &&
    data.mappingRevision === catalog.mappingRevisions[carId]);
  // The preview displays the whole directory. Reject a bad source before any
  // row is rendered, even if the selected version itself is well formed.
  const hosts = catalog.versionSourceHosts;
  assert(Array.isArray(hosts) && Object.values(catalog.versionMappings).every(rows =>
    Array.isArray(rows) && rows.every(row => validVersionSources(row?.sourceIds, hosts))));
  const mapping = catalog.versionMappings[carId]?.find(v => v.versionId === versionId);
  const incoming = data.mapping;
  assert(mapping && object(incoming) && keys(incoming, Object.keys(mapping)) &&
    Object.entries(mapping).every(([k, v]) => JSON.stringify(incoming[k]) === JSON.stringify(v)));
  const changes = data.changes;
  assert(object(changes) && Object.keys(changes).every(k => k === 'keywords' || k === 'price'));
  const candidate: Candidate = { carId, versionId };
  if ('keywords' in changes) {
    assert(Array.isArray(changes.keywords) && changes.keywords.length > 0 && changes.keywords.length <= 64 &&
      changes.keywords.every(k => typeof k === 'string' && k.length <= 128));
    candidate.keywords = changes.keywords;
  }
  if ('price' in changes) {
    assert(object(changes.price) && Object.keys(changes.price).length > 0 &&
      Object.entries(changes.price).every(([k, v]) => Object.hasOwn(priceNames, k) &&
        typeof v === 'number' && v >= 0 && v < 1000000));
    candidate.price = changes.price;
  }
  return candidate;
}

export const titleOf = (s: Series) => carTitle({ brand: s.brand, model: s.name });
export const sameVersion = (a: Pick<Version, 'carId' | 'versionId'>, b: Pick<Version, 'carId' | 'versionId'>) =>
  a.carId === b.carId && a.versionId === b.versionId;

export function versionDirectory(cars: CarModel[], mappings: VersionMapping[]) {
  const index = new Map(cars.map(c => [c.id, c]));
  const series = buildSeries(cars, mappings);
  return series.map(s => ({
    series: s,
    rows: s.versions.map(v => {
      const car = index.get(v.carId)!;
      const terms = [titleOf(s), ...brandAliases(s.brand), car.code, car.id];
      const legacy = !v.sourceIds.length;
      const energy = legacy && v.power === 'unknown' ? energyDisplay(car) : null;
      if (legacy) terms.push(...car.keywords);
      if (energy?.conflict) terms.push(energy.label);
      return { v, series: s, terms, powerConflict: energy?.conflict ?? false };
    }),
  }));
}

export type DirectoryRow = ReturnType<typeof versionDirectory>[number]['rows'][number];
export function matchVersions(directory: ReturnType<typeof versionDirectory>, powers: Power[], query: string,
  candidate?: Candidate) {
  const names = directory.map(({ series }) => modelSearchText(titleOf(series)));
  const tokens = modelSearchTerms(query, names);
  return directory.flatMap(({ rows, series }, index) => {
    const matches = rows.filter(({ v, terms, powerConflict }) => {
      if (powers.length && !powers.includes(v.power)) return false;
      const haystack = [...terms, v.trim, powerNames[v.power], v.power === 'REEV' ? 'EREV' : '',
        v.modelYear === 'unknown' ? '' : v.modelYear + '款', v.generation === 'unknown' ? '' : '第' + v.generation + '代',
        ...(candidate && sameVersion(v, candidate) ? candidate.keywords ?? [] : [])].join(' ').normalize('NFKC').toLowerCase();
      return tokens.every(t => {
        if (powerConflict && isPowerQuery(t)) return false;
        if (/^\d{4}款?$/.test(t)) return v.modelYear !== 'unknown' && parseInt(t, 10) === v.modelYear;
        if (t === 'erev') return v.power === 'REEV';
        if (isVersionTerm(t))
          return powerNames[v.power].toLowerCase().split(' ').includes(t);
        return names[index].includes(t) || haystack.includes(t);
      });
    });
    return matches.length ? [{ series, rows: matches }] : [];
  });
}
