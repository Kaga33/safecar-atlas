import type { CarModel, TestAgency } from '../types/car';
import { brandAliases, carTitle } from '../workbench/carDirectory';
import { REPORT_QUERY } from './carFilters';
import { compactSearchText, isVersionTerm, modelSearchTerms, modelSearchText } from './modelSearch';

const agencyTokens = new Map<string, TestAgency>([
  ['中保研', 'C-IASI'], ['C-IASI', 'C-IASI'], ['CIASI', 'C-IASI'],
  ['中汽测评', 'C-NCAP'], ['C-NCAP', 'C-NCAP'], ['CNCAP', 'C-NCAP'],
  ['IIHS', 'IIHS'],
  ['EURO-NCAP', 'Euro-NCAP'], ['EURONCAP', 'Euro-NCAP'], ['E-NCAP', 'Euro-NCAP'],
]);

// Only translate complete catalog search terms at launch. A report query is
// implicit here. Keep other words (especially years and trim codes) literal.
export function initialReportFilters(query: string): { query: string; agency: TestAgency | '' } {
  const original = query.trim().split(/\s+/);
  const tokens = original.map(word => word.normalize('NFKC').toUpperCase());
  const retained: string[] = [];
  let agency: TestAgency | '' = '';
  for (let i = 0; i < tokens.length; i++) {
    if (tokens[i] === REPORT_QUERY) continue;
    const euro = tokens[i] === 'EURO' && tokens[i + 1] === 'NCAP';
    const match = euro ? 'Euro-NCAP' : agencyTokens.get(tokens[i]);
    if (!match) retained.push(original[i]);
    else {
      // One selector cannot represent conflicting agencies. Keep the input intact.
      if (agency && agency !== match) return { query, agency: '' };
      agency = match;
      if (euro) i++;
    }
  }
  return { query: retained.length === tokens.length ? query : retained.join(' '), agency };
}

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
