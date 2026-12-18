import type { CarModel, TestAgency } from '../types/car';
import { brandAliases, carTitle } from '../workbench/carDirectory';

const normalize = (value: string) => value.normalize('NFKC').toLowerCase().replace(/\s+/g, '');

// Keep the original object for the detail drawer. A shared link can belong to several cars.
// Only spaced slashes separate configurations. A slash within a model code is significant.
// The public catalog has already removed archived rows at build time.
export function testedConfigurations(activeCars: readonly CarModel[]) {
  return activeCars.flatMap(car => {
    const title = carTitle(car);
    const names = [title, ...brandAliases(car.brand)].map(normalize);
    return car.crashTests.map((report, index) => ({
      car, title, names, report, index,
      trims: report.testedTrim.split(/\s+\/\s+/).map(text => ({ text, term: normalize(text) })),
    }));
  }).sort((a, b) => b.report.testYear - a.report.testYear);
}

export function matchConfigurations(rows: ReturnType<typeof testedConfigurations>, query: string,
  agency: TestAgency | '', year: string) {
  const terms = query.normalize('NFKC').toLowerCase().trim().split(/\s+/).filter(Boolean);
  return rows.flatMap(row => {
    if ((agency && row.report.agency !== agency) || (year && String(row.report.testYear) !== year)) return [];
    // Dates here must be literal configuration text. Never search the public ID, publication
    // year, protocol, free-form notes, car keywords, registered versions or a different sample.
    const required = terms.filter(t => /^\d{4}款?$/.test(t) || !row.names.some(name => name.includes(t)));
    const matching = row.trims.filter(({ term, text }) => required.every(t => {
      if (/^\d{4}款?$/.test(t)) return new RegExp('(?:^|[^0-9])' + t + '(?![0-9])').test(term);
      if (/^(ice|hev|phev|reev|erev|bev)$/.test(t)) return new RegExp('(?:^|[^a-z])' + t + '(?![a-z])', 'i').test(text.normalize('NFKC'));
      return term.includes(t);
    }));
    return matching.length ? [{ ...row, matching }] : [];
  });
}
