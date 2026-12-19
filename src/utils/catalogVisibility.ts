import type { CarModel } from '../types/car';

// Domestic new-car listings reviewed 2026-12-18. Scope is one recorded product,
// never a brand, model-name prefix, test year or automatic age cut-off.
// Evidence and re-listing rules are in DEVELOPMENT.md, section 5.
const offSaleInChina = new Set([
  'byd-song-plus-dmi-2024',
  'hongqi-hs7-2023',       // Fuel version, not the separately sold PHEV.
  'rox-01-2023',           // Do not transfer the reports to ADAMAS.
  'byd-seal-2023',         // Original BEV, not the numbered Seal models.
  'li-auto-l7-2023',
  'byd-sealion-07-2024',   // EV only.
  'exeed-sterra-et-2024',  // Original ET. ET5, ES and EX7 are separate products.
]);

type Listing = Pick<CarModel, 'id' | 'verificationStatus' | 'verificationSource' | 'crashTests'>;

/** The public list and new workbench selections share one rule. Keep archived records intact. */
export function isActiveCar(car: Listing): boolean {
  if (offSaleInChina.has(car.id)) return false;
  // A reviewed community submission may precede the first test. Its origin
  // does not imply either a rating or a completed whole-car verification.
  return car.verificationStatus === 'community-verified' || car.crashTests.length > 0 ||
    car.verificationSource === 'community-submission';
}
