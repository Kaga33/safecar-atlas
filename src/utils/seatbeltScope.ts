import type { CarModel, SeatbeltRowSpec } from '../types/car';

// These are grounds to withhold a claim only. They cannot establish absence,
// fitment, a specific mechanism or the coverage of a different seating row.
export function seatbeltScopeIssue(spec: SeatbeltRowSpec, photos?: CarModel['evidenceImages']) {
  if (/按老款暂标|沿用旧款待核/.test(spec.note ?? '')) return 'historical';
  const warning = spec.trimWarning?.trim() ?? '';
  if (/^(?:适用版本待核实|预紧机构需按版本核对)[。]?$/.test(warning) ||
      /(?:前排|后排(?:外侧)?)(?:安全带)?(?:预紧|自动张紧器)(?:适用版本待核实|仅部分车型配备)。?$/.test(warning) ||
      /，预紧机构需按版本核对。?$/.test(warning)) return 'unresolved';

  // A legacy claim may rely on an illustration of a different trim or model.
  // Require both a rear-belt claim and an explicit restriction on that item.
  if (/全系标配后排预紧|同源手册.*后排外侧/.test(spec.note ?? '') &&
      photos?.some(({ category, caption }) => category === 'seatbelt' &&
        /后排外侧[^。；]*星号/.test(caption) && /仅适用于部分车型|需按版本核实/.test(caption))) {
    return 'conflict';
  }
}

export function currentBeltType(car: CarModel, row: 'front' | 'rear') {
  const spec = car.hardware.seatbelts[row];
  return seatbeltScopeIssue(spec, car.evidenceImages) ? undefined : spec.type;
}
