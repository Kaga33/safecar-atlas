import type { CarModel, TestAgency } from '../types/car';
import { brandAliases, carTitle } from '../workbench/carDirectory';
import { compactSearchText, isVersionTerm, modelSearchTerms, modelSearchText } from './modelSearch';

// Keep the original object for the detail drawer. A shared link can belong to several cars.
// Only spaced slashes separate configurations. A slash within a model code is significant.
// The public catalog has already removed archived rows at build time.
export function testedConfigurations(activeCars: readonly CarModel[]) {
  return activeCars.flatMap(car => {
    const title = carTitle(car);
    const names = [modelSearchText(title), ...brandAliases(car.brand)];
    return car.crashTests.map((report, index) => ({
      car, title, names, report, index,
      trims: report.testedTrim.split(/\s+\/\s+/).map(text => ({ text, term: compactSearchText(text) })),
    }));
  }).sort((a, b) => b.report.testYear - a.report.testYear);
}

export function matchConfigurations(rows: ReturnType<typeof testedConfigurations>, query: string,
  agency: TestAgency | '', year: string, cars?: readonly CarModel[]) {
  // A known model with no report (e.g. 卡罗拉 L) must not fall through to
  // a different model whose tested trim mentions a displacement in L.
  const titles = cars ? cars.map(car => modelSearchText(carTitle(car))) : rows.map(row => row.names[0]);
  const terms = modelSearchTerms(query, titles);
  return rows.flatMap(row => {
    if ((agency && row.report.agency !== agency) || (year && String(row.report.testYear) !== year)) return [];
    // Dates here must be literal configuration text. Never search the public ID, publication
    // year, protocol, free-form notes, car keywords, registered versions or a different sample.
    const required = terms.filter(t => isVersionTerm(t) || !row.names.some(name => name.includes(t)));
    const matching = row.trims.filter(({ term, text }) => required.every(t => {
      // Keep the spaces in “EZ-6 2024款 380TSI”. Only the four digits need
      // boundaries, and the following trim may start immediately after 款.
      const year = /^(\d{4})(款?)$/.exec(t);
      if (year) {
        const suffix = year[2] ? '\\s*款' : '(?!\\d)';
        return new RegExp('(?:^|\\D)' + year[1] + suffix).test(text.normalize('NFKC'));
      }
      if (/^(ice|hev|phev|reev|erev|bev)$/.test(t)) return new RegExp('(?:^|[^a-z])' + t + '(?![a-z])', 'i').test(text.normalize('NFKC'));
      return term.includes(t);
    }));
    return matching.length ? [{ ...row, matching }] : [];
  });
}
