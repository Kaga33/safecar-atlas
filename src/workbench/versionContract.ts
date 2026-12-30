import type { CarModel, CrashTestRecord, EnergyType, TestAgency } from '../types/car';
import { officialReport } from '../utils/fieldEvidence';
import { energyDisplay, type EnergyRecord } from '../utils/vehicleEnergy';

const powers = ['ICE', 'HEV', 'PHEV', 'REEV', 'BEV', 'unknown'] as const;
export type Power = typeof powers[number];
const legacyPower: Record<EnergyType, Power> = { ice: 'ICE', hybrid: 'unknown', ev: 'BEV' };

type LegacyCar = EnergyRecord & Pick<CarModel, 'id' | 'brand' | 'model' | 'safetyProfile'>;

// Independent of safetyProfile. Only explicit, sourced mappings can group public IDs.
export interface VersionMapping {
  carId: string;
  seriesId: string;
  seriesName: string;
  versionId: string;
  market: 'CN';
  modelYear: number | 'unknown';
  generation: number | 'unknown';
  power: Power | 'EREV';
  trim: string | null;
  sourceIds: readonly string[];
}

type Version = Omit<VersionMapping, 'seriesId' | 'seriesName' | 'power' | 'market'> & { power: Power; market: 'CN' | 'unknown' };
type Frozen<T> = { readonly [K in keyof T]: Frozen<T[K]> };

function freezeReport(report: CrashTestRecord): Frozen<CrashTestRecord> {
  const freeze = (value: unknown) => {
    if (value && typeof value === 'object') {
      Object.values(value).forEach(freeze);
      Object.freeze(value);
    }
  };
  const copy = structuredClone(report);
  freeze(copy);
  return copy;
}

function history(car: LegacyCar) {
  const samples = Object.values(car.safetyProfile?.reports ?? {});
  return car.crashTests.map(report => {
    const key = officialReport(report)?.key ?? null;
    const sample = samples.find(s => s.reportKey === key);
    return Object.freeze({
      carId: car.id, key, report: freezeReport(report),
      testMarket: sample?.testMarket ?? 'unknown',
      sampleModelYear: sample?.sampleModelYear ?? 'unknown',
    });
  });
}

interface SeriesBuilder {
  id: string;
  brand: string;
  name: string;
  versions: Version[];
  reports: ReturnType<typeof history>;
}

export type Series = Frozen<SeriesBuilder>;

function validText(value: unknown): value is string {
  return typeof value === 'string' && !!value && value.trim() === value;
}

// Check the original spelling, before a URL parser can discard a port or normalize the host.
export function versionSourceIssue(raw: string, hosts?: readonly string[]) {
  const value = raw.trim();
  if (!value) return '';
  // The Python snapshot contract counts Unicode code points, not UTF-16 units.
  if (value.length > 4096 || (value.length > 2048 && [...value].length > 2048)) return '请缩短公开详情页链接。';
  const parts = /^https:\/\/((?:[a-z0-9-]+\.)+[a-z]+)\/([^\s\\?#]+)$/.exec(value);
  if (!parts) return '请使用 HTTPS 详情页，域名用小写，不带端口、问号或井号。';
  if (hosts && !hosts.includes(parts[1])) return '该来源域名暂未收录，请换用支持的公开来源或联系站长。';
  try {
    const path = decodeURIComponent(parts[2]);
    if (path.replaceAll('/', '').trim() && !/[\\?#%\p{C}\p{Z}]/u.test(path.replaceAll(' ', '')) &&
        !path.split('/').some(s => s === '.' || s === '..')) return '';
  } catch { /* Invalid percent encoding. */ }
  return '请填写有效的公开详情页链接。';
}

export function validVersionSources(values: unknown, hosts?: readonly string[]): boolean {
  return Array.isArray(values) && values.length > 0 &&
    values.every(url => validText(url) && !versionSourceIssue(url, hosts));
}

function readVersion(row: VersionMapping): Version {
  const { carId, versionId, market, modelYear, generation, trim, sourceIds } = row;
  const power = row.power === 'EREV' ? 'REEV' : row.power;
  if (![row.seriesId, row.seriesName, versionId].every(validText) || market !== 'CN' ||
      !powers.includes(power) || (trim !== null && !validText(trim)) ||
      (modelYear !== 'unknown' && (!Number.isInteger(modelYear) || modelYear < 1000 || modelYear > 9999)) ||
      (generation !== 'unknown' && (!Number.isSafeInteger(generation) || generation < 1)) ||
      !validVersionSources(sourceIds)) {
    throw new Error('Invalid version mapping');
  }
  // Project only identity fields. Never spread a draft or an old vehicle into a new version.
  return { carId, versionId, market, modelYear, generation, power, trim, sourceIds: [...sourceIds] };
}

export function buildSeries(cars: readonly LegacyCar[], mappings: readonly VersionMapping[] = []) {
  const byCar = new Map<string, VersionMapping[]>();
  for (const row of mappings) {
    if (!byCar.has(row.carId)) byCar.set(row.carId, []);
    byCar.get(row.carId)!.push(row);
  }
  const seen = new Set<string>();
  const series = new Map<string, SeriesBuilder>();
  for (const car of cars) {
    if (!validText(car.id) || seen.has(car.id)) throw new Error('Duplicate or invalid public ID');
    seen.add(car.id);
    const rows = byCar.get(car.id);
    byCar.delete(car.id);
    const id = rows?.[0].seriesId ?? car.id;
    const name = rows?.[0].seriesName ?? car.model;
    const entry = series.get(id) ?? { id, name, brand: car.brand, versions: [], reports: [] };
    if (entry.brand !== car.brand || entry.name !== name ||
        (series.has(id) && (!rows || entry.versions.some(v => !v.sourceIds.length)))) {
      throw new Error('Ambiguous series');
    }
    const versions: Version[] = rows ? rows.map(readVersion) : [{
      carId: car.id, versionId: car.id, market: 'unknown', modelYear: 'unknown', generation: 'unknown',
      // An unresolved domestic test conflict also excludes this archive from definite power filters.
      power: energyDisplay(car).conflict ? 'unknown' : legacyPower[car.energyType], trim: null, sourceIds: [],
    }];
    if (rows?.some(r => r.seriesId !== id || r.seriesName !== name)) throw new Error('Conflicting series');
    for (const version of versions) {
      if (entry.versions.some(v => v.versionId === version.versionId)) throw new Error('Duplicate version');
      entry.versions.push(version);
    }
    // Preserve unlinked reports too. No report applies to a version by default.
    entry.reports.push(...history(car));
    series.set(id, entry);
  }
  if (byCar.size) throw new Error('Unknown public ID');
  return [...series.values()].map((entry): Series => Object.freeze({ ...entry, reports: Object.freeze(entry.reports) }));
}

export function filterSeries(series: readonly Series[], selected: readonly Power[]) {
  return series.filter(s => !selected.length || s.versions.some(v => selected.includes(v.power)));
}

const kinds = ['new', 'correction', 'historical'] as const;
export type Lead = {
  carId: string;
  versionId: string;
  agency: TestAgency;
  kind: typeof kinds[number];
  reportUrl: string;
  note: string;
};

// A URL matching the existing report rules still requires manual verification.
export function readReportLead(series: { versions: readonly { carId: string; versionId: string }[] }, input: unknown): Lead | null {
  if (!input || typeof input !== 'object' || Array.isArray(input)) return null;
  const fields = ['carId', 'versionId', 'agency', 'kind', 'reportUrl', 'note'] as const;
  if (Object.keys(input).length !== fields.length || !fields.every(k => Object.hasOwn(input, k))) return null;
  const { carId, versionId, agency, kind, reportUrl, note } = input as Lead;
  if (!series.versions.some(v => v.carId === carId && v.versionId === versionId) ||
      !kinds.includes(kind) || !validText(note) || note.length > 1000 || !validText(agency) ||
      !validText(reportUrl) || reportUrl.length > 1024 ||
      !officialReport({ agency, reportUrl })) return null;
  return { carId, versionId, agency, kind, reportUrl, note };
}
