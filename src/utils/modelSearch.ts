// Compact one name or an individual tested trim, never a mix of fields.
// The + in P7+ and slashes within model codes are significant.
export const compactSearchText = (text: string) => text.normalize('NFKC').toLowerCase().replace(/\s+/g, '');

// Also accept CRV, CX50 and ID4 X in a public name. A token cannot cross
// the separating space. Do not fold decimals, report codes or free text.
export function modelSearchText(title: string) {
  const name = compactSearchText(title);
  const plain = name.replace(/([a-z])[.-](?=[a-z0-9])/g, '$1');
  return plain === name ? name : name + ' ' + plain;
}

// Match a split model name before applying any filters. Otherwise the S in
// “速腾 S” can match 300TSI on the L, or the 3 in “Model 3” a different report.
// A standalone year or powertrain still needs its own check in each search.
const isPowerTerm = (term: string) => /^(?:ice|hev|phev|reev|erev|bev|燃油|油混|插混|增程|纯电)$/.test(term);
export const isVersionTerm = (term: string) => /^\d{4}款?$/.test(term) || isPowerTerm(term);

// Catalog synonyms are broader than registered power types. Never use them
// to infer the power of a version or to rewrite a tested configuration.
export function normalizePowerToken(term: string) {
  return term.replace(/电动车|电车/g, '纯电').replace(/汽油车|油车/g, '燃油').replace(/混动车|插混|增程/g, '混动');
}

export function isPowerQuery(term: string) {
  const normalized = normalizePowerToken(term);
  return normalized === '混动' || isPowerTerm(normalized);
}

export function modelSearchTerms(query: string, compactNames: readonly string[]): string[] {
  const parts = query.normalize('NFKC').toLowerCase().trim().split(/\s+/).filter(Boolean);
  const terms: string[] = [];
  for (const part of parts) {
    const previous = terms[terms.length - 1];
    if (previous && !isVersionTerm(previous) && !isVersionTerm(part) &&
        compactNames.some(name => name.includes(previous + part))) {
      terms[terms.length - 1] += part;
    } else {
      terms.push(part);
    }
  }
  return terms;
}
