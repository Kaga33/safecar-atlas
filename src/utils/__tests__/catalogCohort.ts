import raw from '../../data/cars.json';
import type { CarCatalogData } from '../../types/car';

export const { cars } = raw as CarCatalogData;
// Historical totals describe a specific population. Check its ID digest in
// fieldEvidence.test.ts and run the general invariants on every appended row.
export const originalCars = cars.slice(0, 161);
