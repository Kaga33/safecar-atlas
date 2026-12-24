import { build } from 'vite';
import { describe, expect, it } from 'vitest';
import { publicCatalog } from '../../config/publicCatalog';

// Inspect the emitted lazy chunks as well as the main entry. A hidden button
// alone cannot tell us whether the local editor shipped in a public build.
async function buildApp(flag: string | undefined) {
  const result = await build({
    configFile: false,
    plugins: [publicCatalog()],
    envFile: false,
    publicDir: false,
    logLevel: 'silent',
    esbuild: { jsx: 'automatic' },
    define: {
      'import.meta.env.VITE_WORKBENCH_ENABLED': JSON.stringify(flag) ?? 'undefined',
      'import.meta.env.VITE_WORKBENCH_API_BASE': JSON.stringify('http://127.0.0.1:18471'),
    },
    build: {
      write: false,
      minify: false,
      rollupOptions: { input: 'src/App.tsx', preserveEntrySignatures: 'strict' },
    },
  });
  const modules = new Set<string>();
  const code: string[] = [];
  const assets = new Set<string>();
  for (const bundle of Array.isArray(result) ? result : [result]) {
    if (!('output' in bundle)) throw new Error('Expected a one-shot build');
    for (const item of bundle.output) {
      if (item.type === 'asset') {
        assets.add(item.fileName);
        continue;
      }
      code.push(item.code);
      for (const id of item.moduleIds) modules.add(id.replaceAll('\\', '/').split('/src/').pop()!);
    }
  }
  expect(Array.from(modules).some(id => /workbench\/(team|components\/TeamDesk)/.test(id))).toBe(false);
  expect(modules.has('data/cars.json')).toBe(false);
  expect(assets.has('_headers')).toBe(true);
  expect(assets.has('images/cars/toyota-corolla-2019-illustration.webp')).toBe(true);
  expect(assets.has('images/cars/toyota-corolla-2019.webp')).toBe(false);
  for (const id of ['buick-gl8-phev-2024', 'rox-01-2023']) {
    expect(assets.has('images/cars/' + id + '.webp')).toBe(false);
    expect(assets.has('images/cars/' + id + '-illustration.webp')).toBe(false);
  }
  expect(code.join('\n')).not.toMatch(/\/api\/drafts|\/api\/members|\/auth\/callback|CLIENT_SECRET/);
  return { modules, js: code.join('\n') };
}

describe('公开目录与本机工作台的构建隔离', () => {
  it.each([undefined, 'false', '1'])('开关为 %s 时只包含公开查询功能', async flag => {
    const { modules, js } = await buildApp(flag);
    expect(modules.has('components/VersionBrowser.tsx')).toBe(true);
    expect(modules.has('workbench/WorkbenchApp.tsx')).toBe(false);
    expect(modules.has('workbench/api.ts')).toBe(false);
    expect(js).not.toMatch(/buick-gl8-phev-2024|denza-d9-dmi-2024|byd-qin-plus-dmi-2024|rox-01-2023/);
    expect(js).not.toMatch(/\/api\/workbench\/|127\.0\.0\.1:18471|wb-local-token-input/);
  }, 15000);

  it('明确启用时保留工作台、接口和版本查询', async () => {
    const { modules, js } = await buildApp('true');
    expect(modules.has('components/VersionBrowser.tsx')).toBe(true);
    expect(modules.has('workbench/WorkbenchApp.tsx')).toBe(true);
    expect(modules.has('workbench/api.ts')).toBe(true);
    expect(js).toContain('127.0.0.1:18471');
    expect(js).toContain('wb-local-token-input');
  }, 15000);
});
