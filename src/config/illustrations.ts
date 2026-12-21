import type { CarModel } from '../types/car';

// Only the two reviewed illustrations. Do not discover assets by name, brand or trim.
const approved = new Map([
  ['toyota-corolla-l-18-hev', 'cdbcfb34e49278007cf4e6d8cc788d0d1c3e7f817a7b049d3c56826005b320e5'],
  ['haval-big-dog-2026', 'dd54dc1417e0b60fc029c39bb10ae7ad7eceb6168714b5736cf8117c22b5f131'],
]);

export function carCover(car: Pick<CarModel, 'id' | 'imageUrl'>) {
  const sha256 = approved.get(car.id);
  return sha256
    ? { kind: 'illustration' as const, url: '/images/cars/' + car.id + '-illustration.webp', sha256 }
    : { kind: 'reference' as const, url: car.imageUrl };
}
