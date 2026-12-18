import { createHash } from 'node:crypto';
import { lstatSync, readFileSync } from 'node:fs';
import { join } from 'node:path';
import type { Plugin } from 'vite';
import type { CarCatalogData, CarModel } from '../types/car';
import { isActiveCar } from '../utils/catalogVisibility';
import { evidencePhoto } from '../utils/fieldEvidence';
import { DEFAULT_FILTERS, filterAndSortCars, isVerifiedCar } from '../utils/carFilters';

export const activeCatalogId = '\0virtual:active-catalog';

// Only the single local entry stylesheet can wait behind the self-contained startup panel.
// Unknown layouts and development builds retain the browser's original blocking behavior.
export function earlyStylesheet(html: string): string {
  if (!html.includes('id="early-search"') || html.match(/<link\b[^>]*\brel=["']stylesheet["']/gi)?.length !== 1) return html;
  const link = /<link rel="stylesheet" crossorigin href="(\/assets\/index-[\w-]+\.css)">/.exec(html);
  if (!link || !html.includes('<div id="catalog-start">')) return html;
  return html.replace(link[0], '').replace('<div id="catalog-start">', '<div id="catalog-start" data-css="' + link[1] + '">');
}

export function firstCover(cars: CarModel[]): string | undefined {
  const first = filterAndSortCars(cars.filter(isActiveCar), DEFAULT_FILTERS).find(isVerifiedCar);
  const url = first?.imageUrl;
  return url && /^\/images\/cars\/[\w.-]+\.webp(?:\?v=\d+)?$/.test(url) ? url : undefined;
}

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

// A shared source or filename alone says nothing about the picture. Compare the
// actual files on the build host. Only URLs of visible, shared evidence go to the client.
export function sharedEvidenceUrls(activeCars: readonly CarModel[], digest: (file: string) => string) {
  const groups = new Map<string, { owners: Set<string>; urls: Set<string> }>();
  for (const car of activeCars) {
    for (const { url } of car.evidenceImages ?? []) {
      if (Object.hasOwn(car, 'safetyProfile') && !evidencePhoto(car, url)) continue;
      const key = digest(url.split('?')[0].slice(1));
      const group = groups.get(key) ?? { owners: new Set<string>(), urls: new Set<string>() };
      group.owners.add(car.id);
      group.urls.add(url);
      groups.set(key, group);
    }
  }
  return [...groups.values()].flatMap(group => group.owners.size > 1 ? [...group.urls] : []);
}

function publicFile(root: string, fileName: string) {
  let path = root;
  for (const segment of ['public', ...fileName.split('/')]) {
    path = join(path, segment);
    if (lstatSync(path).isSymbolicLink()) throw Error('公开文件不能经过符号链接');
  }
  return path;
}

// Keep the complete catalog available to the validators, tests and review history.
// Only this explicit entry point produces the public catalog and its static files.
export function publicCatalog(): Plugin {
  let root: string;
  let assets: Set<string> | undefined;
  const evidence = new Map<string, Buffer>();
  let cover: string | undefined;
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
      cover = firstCover(full.cars);
      assets = publicImages(cars);
      evidence.clear();
      const shared = sharedEvidenceUrls(cars, file => {
        if (!assets?.has(file)) throw Error('证据图未列入公开目录');
        const path = publicFile(root, file);
        this.addWatchFile(path);
        const bytes = evidence.get(file) ?? readFileSync(path);
        evidence.set(file, bytes);
        return createHash('sha256').update(bytes).digest('hex');
      });
      assets.add('_headers');
      const json = JSON.stringify({ ...full, cars });
      return 'export default JSON.parse(' + JSON.stringify(json) + ');' +
        'export const sharedPhotos = new Set(' + JSON.stringify(shared) + ');';
    },
    transformIndexHtml(source, ctx) {
      const html = ctx.bundle ? earlyStylesheet(source) : source;
      // Start only the default list's first cover. Deep links need a different image.
      if (!cover) return html;
      return { html, tags: [{ tag: 'script', injectTo: 'head-prepend', children:
        "if(location.pathname==='/'&&!location.search){" +
        "const l=document.createElement('link');l.rel='preload';l.as='image';l.href=" +
        JSON.stringify(cover) + ";document.head.append(l)}" }] };
    },
    generateBundle() {
      if (!assets) throw Error('公开车型目录未加载');
      for (const fileName of assets) {
        const path = publicFile(root, fileName);
        this.addWatchFile(path);
        this.emitFile({ type: 'asset', fileName, source: evidence.get(fileName) ?? readFileSync(path) });
      }
    },
  };
}
