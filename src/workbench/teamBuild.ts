import { execFileSync } from 'node:child_process';
import { createHash } from 'node:crypto';
import { realpathSync, mkdirSync, existsSync, readFileSync, writeFileSync } from 'node:fs';
import { basename, dirname, isAbsolute, join, relative } from 'node:path';
import { defineConfig } from 'vite';
import react from '@vitejs/plugin-react';
import tailwind from '@tailwindcss/vite';
import { migration } from './teamSchema';

// Separate entry points: no localhost API, demo users, evidence files, or secret injection.
export default defineConfig(({ mode, command }) => {
  const root = process.cwd();
  const out = process.env.SAFECAR_TEAM_OUT;
  if (!out || !isAbsolute(out) || command !== 'build' || !['team-site', 'team-worker'].includes(mode)) {
    throw Error('请将 SAFECAR_TEAM_OUT 设为仓外全新目录的绝对路径');
  }
  const site = mode === 'team-site';
  const target = site ? join(realpathSync(dirname(out)), basename(out)) : realpathSync(out);
  const rel = relative(realpathSync(root), target);
  if (!rel || (!isAbsolute(rel) && !rel.startsWith('..' + (process.platform === 'win32' ? '\\' : '/')))) {
    throw Error('团队构建必须在仓外');
  }
  if (existsSync('src/data/versions.json')) throw Error('请先适配正式版本绑定，暂停团队目录更新');
  const bytes = readFileSync('src/data/cars.json', 'utf8').replaceAll('\r\n', '\n');
  const digest = createHash('sha256').update(bytes).digest('hex');
  const windows = process.platform === 'win32';
  const domains = JSON.parse(
    execFileSync(
      windows ? 'py' : 'python3',
      [
        ...(windows ? ['-3'] : []),
        '-I',
        '-B',
        '-X',
        'utf8',
        '-c',
        "import json,sys;sys.path.insert(0,'.');from workbench_server.config import DEFAULT_ALLOWED_REFERENCE_DOMAINS as hosts;print(json.dumps(hosts))",
      ],
      { encoding: 'utf8' },
    ),
  );
  const common = {
    publicDir: false as const,
    envDir: false as const,
    define: { __TEAM_BASE__: JSON.stringify(digest), __TEAM_HOSTS__: JSON.stringify(domains) },
  };
  if (site) {
    mkdirSync(target);
    mkdirSync(join(target, 'migrations'));
    writeFileSync(join(target, 'migrations/0001_team.sql'), migration, { flag: 'wx' });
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
        react(),
        tailwind(),
        {
          name: 'team-html',
          transformIndexHtml: {
            order: 'pre',
            handler: () =>
              '<!doctype html><html lang="zh-CN"><head><meta charset="UTF-8"><meta name="viewport" content="width=device-width, initial-scale=1"><meta name="robots" content="noindex,nofollow"><title>车安图鉴 · 团队工作台</title></head><body><div id="root"></div><script type="module" src="/src/workbench/team.tsx"></script></body></html>',
          },
        },
      ],
      build: { outDir: join(target, 'site'), emptyOutDir: false },
    };
  }
  if (
    readFileSync(join(target, 'catalog.sha256'), 'utf8') !== digest ||
    existsSync(join(target, 'worker.mjs'))
  ) {
    throw Error('目录变动或输出已存在，请重新构建');
  }
  return {
    ...common,
    build: {
      outDir: target,
      emptyOutDir: false,
      target: 'es2022',
      lib: { entry: 'src/workbench/teamWorker.ts', formats: ['es'], fileName: () => 'worker.mjs' },
    },
  };
});
