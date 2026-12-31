import { execFileSync } from 'node:child_process';
import { createHash } from 'node:crypto';
import { realpathSync, mkdirSync, existsSync, readFileSync, readdirSync, writeFileSync } from 'node:fs';
import { basename, dirname, isAbsolute, join, relative } from 'node:path';
import { defineConfig, normalizePath, type Plugin } from 'vite';
import react from '@vitejs/plugin-react';
import tailwind from '@tailwindcss/vite';
import { migration } from './teamSchema';
import { confirmationMigration } from './teamConfirmationSchema';
import { surveyMigration } from './teamSurveySchema';
import { galleryMigration, reviewMigration } from './teamGallerySchema';
import { teamHtml } from './teamLogin';
import rules from '../../scripts/shared_rules.json';

// Deploy the editor independently of the catalog used by drafts. Read one
// Git blob, never check it out or move the repository's trusted baseline.
function teamCatalog(root: string) {
  const file = 'src/data/cars.json';
  const ref = process.env.SAFECAR_TEAM_CATALOG_REF;
  if (!ref) return readFileSync(file, 'utf8');
  if (!/^[0-9a-f]{40}$/.test(ref)) throw Error('请指定协作目录对应的完整提交号');
  execFileSync('git', ['--no-replace-objects', 'merge-base', '--is-ancestor', ref, 'HEAD']);
  console.info('团队构建沿用协作目录', ref);
  return execFileSync('git', ['--no-replace-objects', 'show', ref + ':' + file],
    { encoding: 'utf8', maxBuffer: 16 * 1024 * 1024, cwd: root });
}

// Separate entry points: no localhost API, demo users, evidence files, or secret injection.
export default defineConfig(({ mode, command }) => {
  const root = process.cwd();
  const out = process.env.SAFECAR_TEAM_OUT;
  if (!out || !isAbsolute(out) || command !== 'build' || !['team-site', 'team-worker', 'team-entry'].includes(mode)) {
    throw Error('请将 SAFECAR_TEAM_OUT 设为仓外全新目录的绝对路径');
  }
  const site = mode === 'team-site';
  const entry = mode === 'team-entry';
  const target = site || entry ? join(realpathSync(dirname(out)), basename(out)) : realpathSync(out);
  const rel = relative(realpathSync(root), target);
  if (!rel || (!isAbsolute(rel) && !rel.startsWith('..' + (process.platform === 'win32' ? '\\' : '/')))) {
    throw Error('团队构建必须在仓外');
  }
  if (existsSync('src/data/versions.json')) throw Error('请先适配正式版本绑定，暂停团队目录更新');
  if (entry) {
    mkdirSync(target);
    const functions = join(target, 'edge-functions');
    writeFileSync(join(target, 'robots.txt'), 'User-agent: *\nDisallow: /\n', { flag: 'wx' });
    writeFileSync(join(target, 'package.json'), JSON.stringify({
      name: 'team-entry', private: true, version: '1.0.0', type: 'module',
    }), { flag: 'wx' });
    return {
      publicDir: false as const,
      envDir: false as const,
      build: {
        outDir: functions,
        emptyOutDir: false,
        target: 'es2022',
        minify: false,
        // The edge router scans for an explicit handler declaration. A minified
        // "export { x as onRequest }" can deploy successfully with no routes.
        lib: { entry: 'src/workbench/teamGateway.ts', name: 'TeamEntry', formats: ['iife'], fileName: () => 'index.js' },
        rollupOptions: {
          output: { footer: 'export async function onRequest(context) { return TeamEntry.onRequest(context); }' },
        },
      },
      plugins: [{
        name: 'team-entry-routes',
        writeBundle() {
          const code = readFileSync(join(functions, 'index.js'), 'utf8');
          if (!/^export async function onRequest\(/m.test(code)) throw Error('手机入口缺少可识别的 onRequest 声明');
          // EdgeOne maps the root and nested paths to separate function files.
          writeFileSync(join(functions, '[[default]].js'), code, { flag: 'wx' });
        },
      }],
    };
  }
  const bytes = teamCatalog(root).replaceAll('\r\n', '\n');
  const digest = createHash('sha256').update(bytes).digest('hex');
  // Preserve the published order of the server's domain list.
  const domains = [...rules.agencySourceHosts, ...rules.officialEvidenceHosts.slice(0, 3),
    ...rules.mediaSourceHosts, ...rules.officialEvidenceHosts.slice(3)];
  const catalogPath = normalizePath(join(root, 'src/data/cars.json'));
  let loaded = false;
  const catalog: Plugin = {
    name: 'team-catalog',
    enforce: 'pre',
    load(id) {
      if (id !== catalogPath) return;
      loaded = true;
      return bytes;
    },
    buildEnd(error) {
      if (!error && !loaded) throw Error('本次团队构建没有载入指定车型目录');
    },
  };
  const common = {
    publicDir: false as const,
    envDir: false as const,
    define: {
      __TEAM_BASE__: JSON.stringify(digest), __TEAM_HOSTS__: JSON.stringify(domains),
      __TEAM_SOURCE_REF__: JSON.stringify(process.env.SAFECAR_TEAM_CATALOG_REF || ''),
    },
  };
  if (site) {
    mkdirSync(target);
    mkdirSync(join(target, 'migrations'));
    writeFileSync(join(target, 'migrations/0001_team.sql'), migration, { flag: 'wx' });
    writeFileSync(join(target, 'migrations/0002_survey.sql'), surveyMigration, { flag: 'wx' });
    writeFileSync(join(target, 'migrations/0003_gallery.sql'), galleryMigration, { flag: 'wx' });
    writeFileSync(join(target, 'migrations/0004_review.sql'), reviewMigration, { flag: 'wx' });
    writeFileSync(join(target, 'migrations/0005_confirmations.sql'), confirmationMigration, { flag: 'wx' });
    writeFileSync(
      join(target, 'wrangler.jsonc'),
      JSON.stringify(
        {
          name: 'safecar-team-local',
          main: 'worker.mjs',
          compatibility_date: '2025-12-01',
          workers_dev: false,
          preview_urls: false,
          observability: { enabled: false },
          assets: { directory: './site', binding: 'ASSETS', run_worker_first: true },
          d1_databases: [
            {
              binding: 'DB',
              database_name: 'team-local',
              database_id: '00000000-0000-0000-0000-000000000000',
            },
          ],
        },
        null,
        2,
      ),
      { flag: 'wx' },
    );
    writeFileSync(join(target, 'catalog.sha256'), digest, { flag: 'wx' });
    return {
      ...common,
      plugins: [
        catalog,
        react(),
        tailwind(),
        {
          name: 'team-html',
          transformIndexHtml: {
            order: 'pre',
            handler: () => teamHtml,
          },
        },
      ],
      build: {
        outDir: join(target, 'site'),
        emptyOutDir: false,
        // Keep the large public catalog reusable across editor-only updates.
        rollupOptions: {
          output: {
            manualChunks(id) {
              if (id.endsWith('/src/data/cars.json')) return 'team-catalog';
            },
          },
        },
      },
    };
  }
  if (
    readFileSync(join(target, 'catalog.sha256'), 'utf8') !== digest ||
    existsSync(join(target, 'worker.mjs'))
  ) {
    throw Error('目录变动或输出已存在，请重新构建');
  }
  // Pin the exact inline style and public, content-addressed assets emitted by this build.
  const html = readFileSync(join(target, 'site/index.html'), 'utf8');
  const styles = [...html.matchAll(/<style>([\s\S]*?)<\/style>/g)];
  const script = html.match(/<script\b[^>]*src="\/assets\/(index-[\w-]{8,}\.js)"/);
  if (
    styles.length !== 1 ||
    !html.includes('action="/auth/login" method="post"') ||
    /<link\b/i.test(html) ||
    html.match(/<script\b/gi)?.length !== 1 ||
    !script
  )
    throw Error('请核对登录首屏和样式');
  const styleHash = createHash('sha256').update(styles[0][1].replaceAll('\r\n', '\n')).digest('base64');
  const assets = readdirSync(join(target, 'site/assets')).sort();
  if (!assets.length || assets.some((name) => !/^[\w-]+-[\w-]{8,}\.(js|css)$/.test(name)))
    throw Error('出现未识别的团队静态资源');
  if (!assets.some(file => /^team-catalog-[\w-]{8,}\.js$/.test(file)) ||
    !assets.some(file => /^team-(?!catalog-)[\w-]{8,}\.js$/.test(file)) ||
    !assets.some(file => file.endsWith('.css')))
    throw Error('工作台缺少编辑器、目录或样式，请检查登录后按需加载的模块');
  if (readFileSync(join(target, 'site/assets', script[1])).length > 12 * 1024)
    throw Error('登录入口脚本超过 12 KiB，请核对是否提前引入了编辑器或车型目录');
  return {
    ...common,
    plugins: [catalog],
    define: {
      ...common.define,
      __TEAM_STYLE_HASH__: JSON.stringify(styleHash),
      __TEAM_PUBLIC_ASSETS__: JSON.stringify(assets.map((file) => '/assets/' + file)),
    },
    build: {
      outDir: target,
      emptyOutDir: false,
      target: 'es2022',
      lib: { entry: 'src/workbench/teamWorker.ts', formats: ['es'], fileName: () => 'worker.mjs' },
    },
  };
});
