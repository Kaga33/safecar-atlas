import { readFileSync } from 'node:fs';
import { build } from 'vite';
import { expect, it } from 'vitest';
import { publicCatalog } from '../../config/publicCatalog';
import { siteBrandFiles } from '../../config/siteBrand';

it('主站只发布登记的品牌文件，首屏与交互顶栏共用内联站标', async () => {
  const result = await build({
    configFile: false, envFile: false, plugins: [publicCatalog()], logLevel: 'silent',
    esbuild: { jsx: 'automatic' }, build: { write: false, minify: false },
  });
  if (Array.isArray(result) || !('output' in result)) throw Error('需要单次生产构建');
  const files = result.output;
  const asset = (name: string) => {
    const file = files.find(item => item.fileName === name);
    if (file?.type !== 'asset') throw Error('未生成 ' + name);
    return Buffer.from(file.source);
  };
  const staticFiles = files.map(file => file.fileName)
    .filter(name => !/^(?:images\/|assets\/|index\.html$|404\.html$|_headers$)/.test(name));
  expect(asset('404.html').equals(readFileSync('public/404.html'))).toBe(true);
  expect(staticFiles.sort()).toEqual([...siteBrandFiles].sort());
  for (const name of siteBrandFiles) {
    expect(asset(name).equals(readFileSync('public/' + name)), name).toBe(true);
  }

  const html = asset('index.html').toString();
  expect(html).not.toContain('atlas-local-workbench');
  for (const name of ['favicon.ico', 'favicon.svg', 'apple-touch-icon.png', 'site.webmanifest']) {
    expect(html).toContain('href="/' + name + '"');
  }
  expect(html).toContain('property="og:image" content="https://www.safecar.dpdns.org/brand/ajian.png"');
  expect(JSON.parse(asset('site.webmanifest').toString()).icons).toEqual([
    { src: '/brand/icon-192.png', sizes: '192x192', type: 'image/png' },
    { src: '/brand/icon-512.png', sizes: '512x512', type: 'image/png' },
  ]);
  const mark = /<header>[\s\S]*?<img src="(data:image\/svg\+xml,[^"]+)" width="32" height="32" alt=""/.exec(html)?.[1];
  if (!mark) throw Error('首屏缺少内联站标');
  const entry = files.find(file => file.type === 'chunk' && file.isEntry);
  if (entry?.type !== 'chunk') throw Error('缺少主站脚本');
  expect(html).toContain('src="/' + entry.fileName + '"');
  expect(html).not.toContain('/src/main.tsx');
  expect(entry.code.includes(mark)).toBe(true);
  expect(entry.code.includes('/brand/ajian-120.png')).toBe(true);
  expect(html).not.toContain('/brand/ajian-120.png');
}, 20000);
