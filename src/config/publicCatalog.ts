import { createHash } from 'node:crypto';
import { lstatSync, readFileSync } from 'node:fs';
import { join, resolve } from 'node:path';
import type { HtmlTagDescriptor, Plugin } from 'vite';
import type { CarCatalogData, CarModel } from '../types/car';
import { isActiveCar } from '../utils/catalogVisibility';
import { carCover } from './illustrations';
import { siteBrandFiles } from './siteBrand';
import { evidencePhoto } from '../utils/fieldEvidence';
import { DEFAULT_FILTERS, filterAndSortCars, isVerifiedCar } from '../utils/carFilters';

export const activeCatalogId = '\0virtual:active-catalog';

// HTML parsing normalizes line endings before the browser checks inline hashes.
// Authorize only the startup panel and the current optional cover preload.
export function startupPolicy(html: string, preload?: string): string {
  const script = [...html.matchAll(/<script>([\s\S]*?)<\/script>/g)];
  const style = [...html.matchAll(/<style>([\s\S]*?)<\/style>/g)];
  if (script.length !== 1 || style.length !== 1 || !script[0][1].includes("getElementById('catalog-start')") ||
      !style[0][1].includes('#catalog-start')) throw Error('请核对首屏脚本、样式与内容安全策略');
  const hash = (text: string) =>
    "'sha256-" + createHash('sha256').update(text.replace(/\r\n?/g, '\n')).digest('base64') + "'";
  return [
    "default-src 'self'",
    "script-src 'self' " + hash(script[0][1]) + (preload ? ' ' + hash(preload) : ''),
    "style-src 'self' " + hash(style[0][1]),
    "img-src 'self' data:",
    "frame-src 'none'", "object-src 'none'", "base-uri 'none'", "form-action 'none'",
  ].join('; ');
}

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
  if (!first) return;
  const cover = carCover(first);
  if (cover.kind === 'illustration') return cover.url;
  return cover.url && imagePath(cover.url, 'cars') ? cover.url : undefined;
}

// Same complete URL and kind as the offline validators. Check the original
// spelling before removing the optional cache version for filesystem access.
function imagePath(url: string, kind: 'cars' | 'evidence') {
  const match = typeof url === 'string' &&
    /^\/images\/(cars|evidence\/(?!tests\/|__tests__\/)[a-z0-9_-]+)\/([a-z0-9_-]+(?:\.[a-z0-9_-]+)*\.webp)(?:\?v=[0-9]+)?$/.exec(url);
  if (!match || match[0] !== url || match[1].split('/')[0] !== kind ||
      (kind === 'cars' && match[2].endsWith('-illustration.webp')) ||
      /\/(?:aux|con|nul|prn|com[1-9]|lpt[1-9])(?:\.|\/)/.test(url)) return;
  return url.split('?')[0].slice(1);
}

function catalogImage(url: string, kind: 'cars' | 'evidence'): string {
  const file = imagePath(url, kind);
  if (!file) throw Error('车型或证据图片路径不符合公开目录规范');
  return file;
}

/** Validate archived paths too. Only the selected cover is shipped. */
export function publicImages(cars: readonly CarModel[]): Set<string> {
  const images = new Set<string>();
  for (const car of cars) {
    const original = car.imageUrl === null ? null : catalogImage(car.imageUrl, 'cars');
    const cover = carCover(car);
    if (cover.kind === 'illustration') images.add(cover.url.slice(1));
    else if (original) images.add(original);
    for (const image of car.evidenceImages ?? []) images.add(catalogImage(image.url, 'evidence'));
  }
  return images;
}

export function checkIllustrations(cars: readonly CarModel[], digest: (file: string) => string) {
  for (const car of cars) {
    const selected = carCover(car);
    if (selected.kind === 'illustration' && digest(selected.url.slice(1)) !== selected.sha256)
      throw Error('插画与已核准的内容不符：' + car.id);
  }
}

// A shared source or filename alone says nothing about the picture. Compare the
// actual files on the build host. Only URLs of visible, shared evidence go to the client.
export function sharedEvidenceUrls(activeCars: readonly CarModel[], digest: (file: string) => string) {
  const groups = new Map<string, { owners: Set<string>; urls: Set<string> }>();
  for (const car of activeCars) {
    for (const { url } of car.evidenceImages ?? []) {
      if (Object.hasOwn(car, 'safetyProfile') && !evidencePhoto(car, url)) continue;
      const key = digest(catalogImage(url, 'evidence'));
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
    const info = lstatSync(path);
    if (info.isSymbolicLink() || (!info.isDirectory() && (!info.isFile() || info.nlink !== 1)))
      throw Error('公开文件只能使用独立普通文件和目录');
  }
  return path;
}

// Keep the complete catalog available to the validators, tests and review history.
// Only this explicit entry point produces the public catalog and its static files.
export function publicCatalog(): Plugin {
  let root: string;
  let localWorkbench = false;
  let assets: Set<string> | undefined;
  const checkedFiles = new Map<string, Buffer>();
  let cover: string | undefined;
  return {
    name: 'public-car-catalog',
    config: () => ({ build: { copyPublicDir: false } }),
    configResolved(config) {
      root = config.root;
      localWorkbench = config.env.VITE_WORKBENCH_ENABLED === 'true';
    },
    configurePreviewServer(server) {
      // Preview can run in a different shell. Only the built entry knows which
      // routes exist, regardless of the preview process's environment.
      const out = resolve(root, server.config.build.outDir);
      const hasWorkbench = readFileSync(join(out, 'index.html'), 'utf8')
        .includes('<meta name="atlas-local-workbench" content="enabled">');
      const missing = readFileSync(join(out, '404.html'));
      // Real files have already been served. The SPA fallback rewrites misses to
      // /index.html, so use the original request to distinguish the catalog.
      return () => {
        server.middlewares.use((req, res, next) => {
          const path = (req.originalUrl ?? req.url)?.split('?')[0];
          if (path === '/' || path === '/index.html' || (req.method !== 'GET' && req.method !== 'HEAD')) return next();
          if (hasWorkbench && path && /^\/workbench(?:\/[\w-]+)*\/?$/.test(path)) return next();
          res.writeHead(404, { 'Content-Type': 'text/html; charset=utf-8', 'Cache-Control': 'no-store' });
          res.end(req.method === 'HEAD' ? undefined : missing);
        });
      };
    },
    resolveId(id) { if (id === 'virtual:active-catalog') return activeCatalogId; },
    load(id) {
      if (id !== activeCatalogId) return;
      const source = join(root, 'src/data/cars.json');
      this.addWatchFile(source);
      const full: CarCatalogData = JSON.parse(readFileSync(source, 'utf8'));
      const cars = full.cars.filter(isActiveCar);
      cover = firstCover(full.cars);
      assets = publicImages(cars);
      checkedFiles.clear();
      // Emit the very same bytes that were checked here, including reviewed illustrations.
      const digest = (file: string) => {
        if (!assets?.has(file)) throw Error('图片未列入公开目录');
        const path = publicFile(root, file);
        this.addWatchFile(path);
        const bytes = checkedFiles.get(file) ?? readFileSync(path);
        checkedFiles.set(file, bytes);
        return createHash('sha256').update(bytes).digest('hex');
      };
      checkIllustrations(cars, digest);
      const shared = sharedEvidenceUrls(cars, digest);
      assets.add('_headers');
      assets.add('404.html');
      for (const file of siteBrandFiles) assets.add(file);
      const json = JSON.stringify({ ...full, cars });
      return 'export default JSON.parse(' + JSON.stringify(json) + ');' +
        'export const sharedPhotos = new Set(' + JSON.stringify(shared) + ');';
    },
    transformIndexHtml(source, ctx) {
      const html = ctx.bundle ? earlyStylesheet(source) : source;
      // Start only the default list's first cover. Deep links need a different image.
      const preload = cover && ("if(location.pathname==='/'&&!location.search){" +
        "const l=document.createElement('link');l.rel='preload';l.as='image';l.href=" +
        JSON.stringify(cover) + ";document.head.append(l)}");
      const tags: HtmlTagDescriptor[] = [];
      if (ctx.bundle && localWorkbench) {
        tags.push({ tag: 'meta', attrs: { name: 'atlas-local-workbench', content: 'enabled' } });
      }
      // A failed import stays in the browser's module map. Record the emitted
      // filename for an explicit retry, without preloading this optional chunk.
      const versions = Object.values(ctx.bundle ?? {}).find(item => item.type === 'chunk' &&
        item.isDynamicEntry && item.moduleIds.some(id => id.endsWith('/src/components/VersionBrowser.tsx')));
      if (versions) tags.push({ tag: 'meta',
        attrs: { name: 'atlas-version-browser', content: '/' + versions.fileName } });
      // frame-ancestors belongs in the HTTP header. The build-specific hashes
      // travel with the HTML, before any preload or script, even during a rollout.
      if (ctx.bundle && !localWorkbench) {
        tags.push({ tag: 'meta', injectTo: 'head-prepend',
          attrs: { 'http-equiv': 'Content-Security-Policy', content: startupPolicy(html, preload) } });
      }
      if (preload) tags.push({ tag: 'script', injectTo: 'head-prepend', children: preload });
      return { html, tags };
    },
    generateBundle() {
      if (!assets) throw Error('公开车型目录未加载');
      for (const fileName of assets) {
        const path = publicFile(root, fileName);
        this.addWatchFile(path);
        this.emitFile({ type: 'asset', fileName, source: checkedFiles.get(fileName) ?? readFileSync(path) });
      }
    },
  };
}
