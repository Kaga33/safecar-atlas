import { execFileSync } from 'node:child_process';
import { createHash } from 'node:crypto';
import { readdirSync } from 'node:fs';
import { fileURLToPath } from 'node:url';
import { defineConfig, type Plugin } from 'vite';
import react from '@vitejs/plugin-react';
import tailwindcss from '@tailwindcss/vite';
import { activeCatalogId, publicCatalog } from './src/config/publicCatalog';
import { publicDates } from './src/config/publicDates';

// The optional input is fixed. Never search the runtime directory or accept a candidate path.
function publicVersions(): Plugin {
  const root = fileURLToPath(new URL('.', import.meta.url));
  let asset: { bytes: Buffer; fileName: string } | undefined;
  let building = false;
  return {
    name: 'public-version-snapshot',
    config(_, env) {
      building = env.command === 'build';
      const names = readdirSync(new URL('./src/data/', import.meta.url))
        .filter(name => name.toLowerCase() === 'versions.json');
      if (names.length && (names.length !== 1 || names[0] !== 'versions.json'))
        throw new Error('版本目录文件名必须为 versions.json');
      let manifest = null;
      if (names.length) {
        const [program, ...prefix] = process.platform === 'win32' ? ['py', '-3'] : ['python3'];
        const bytes = execFileSync(program, [...prefix, '-I', '-B', '-X', 'utf8', 'scripts/build_versions.py'],
          { cwd: root, timeout: 30000, maxBuffer: 4 * 1024 * 1024 });
        const sha256 = createHash('sha256').update(bytes).digest('hex');
        asset = { bytes, fileName: 'assets/versions-' + sha256 + '.json' };
        manifest = { sha256, size: bytes.length };
      }
      return { define: { __ATLAS_VERSIONS__: JSON.stringify(manifest) } };
    },
    buildStart() {
      if (building && asset) this.emitFile({ type: 'asset', fileName: asset.fileName, source: asset.bytes });
    },
    configureServer(server) {
      const current = asset;
      if (current) server.middlewares.use('/' + current.fileName, (_, res) => {
        res.setHeader('Content-Type', 'application/json');
        res.end(current.bytes);
      });
    },
  };
}

export default defineConfig({
  plugins: [react(), {
    name: 'exclude-team-styles',
    enforce: 'pre',
    transform(source, id) {
      if (id.endsWith('/src/index.css')) {
        return source + '\n@source not "./workbench/team*.ts*";\n' +
          '@source not "./workbench/components/TeamDesk.tsx";\n@source not "./workbench/__tests__/team.test.ts";';
      }
    },
  }, tailwindcss(), publicCatalog(), publicVersions(), publicDates(fileURLToPath(new URL('.', import.meta.url)))],
  build: {
    rollupOptions: {
      output: {
        manualChunks(id) {
          if (id === activeCatalogId) return 'cars-data';
          if (id.includes('node_modules')) return 'vendor';
        },
      },
    },
  },
});
