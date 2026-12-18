import { lstatSync, readFileSync } from 'node:fs';
import { join } from 'node:path';
import type { Plugin } from 'vite';
import type { CarCatalogData, CarModel } from '../types/car';
import { isActiveCar } from '../utils/catalogVisibility';

export const activeCatalogId = '\0virtual:active-catalog';

/** Preserve query versions in the catalog. Emit each referenced file only once. */
export function publicImages(cars: readonly CarModel[]): Set<string> {
  const images = new Set<string>();
  for (const car of cars) {
    for (const url of [car.imageUrl, ...(car.evidenceImages ?? []).map(image => image.url)]) {
      if (url === null) continue;
      const path = url.split('?')[0];
      if (!/^\/images\/(?:cars|evidence\/[\w-]+)\/[\w.-]+\.webp$/.test(path))
        throw Error('车型或证据图片路径不符合公开目录规范');
      images.add(path.slice(1));
    }
  }
  return images;
}

// Keep the complete catalog available to the validators, tests and review history.
// Only this explicit entry point produces the public catalog and its static files.
export function publicCatalog(): Plugin {
  let root: string;
  let assets: Set<string> | undefined;
  return {
    name: 'public-car-catalog',
    config: () => ({ build: { copyPublicDir: false } }),
    configResolved(config) { root = config.root; },
    resolveId(id) { if (id === 'virtual:active-catalog') return activeCatalogId; },
    load(id) {
      if (id !== activeCatalogId) return;
      const source = join(root, 'src/data/cars.json');
      this.addWatchFile(source);
      const full: CarCatalogData = JSON.parse(readFileSync(source, 'utf8'));
      const cars = full.cars.filter(isActiveCar);
      assets = publicImages(cars);
      assets.add('_headers');
      const json = JSON.stringify({ ...full, cars });
      return 'export default JSON.parse(' + JSON.stringify(json) + ');';
    },
    generateBundle() {
      if (!assets) throw Error('公开车型目录未加载');
      for (const fileName of assets) {
        let path = root;
        for (const segment of ['public', ...fileName.split('/')]) {
          path = join(path, segment);
          if (lstatSync(path).isSymbolicLink()) throw Error('公开文件不能经过符号链接');
        }
        this.addWatchFile(path);
        this.emitFile({ type: 'asset', fileName, source: readFileSync(path) });
      }
    },
  };
}
