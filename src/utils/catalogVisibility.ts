import type { CarModel } from '../types/car';
import sharedRules from '../../scripts/shared_rules.json';

// Retire only the reviewed domestic listing, never a name prefix or model year.
// Evidence and re-listing rules: docs/development/site.md, section 5.1.
const offSaleInChina = new Set(sharedRules.offSaleInChina);

type Listing = Pick<CarModel, 'id' | 'verificationStatus' | 'verificationSource' | 'crashTests'>;

/** The public list and new workbench selections share one rule. Keep archived records intact. */
export function isActiveCar(car: Listing): boolean {
  if (offSaleInChina.has(car.id)) return false;
  // A reviewed community submission may precede the first test. Its origin
  // does not imply either a rating or a completed whole-car verification.
  return car.verificationStatus === 'community-verified' || car.crashTests.length > 0 ||
    car.verificationSource === 'community-submission';
}
