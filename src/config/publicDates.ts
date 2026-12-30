import { execFileSync } from 'node:child_process';
import { existsSync } from 'node:fs';
import { join } from 'node:path';
import type { Plugin } from 'vite';
import { siteBrandFiles } from './siteBrand';

export interface PublicDates {
  site: string | null;
  models: string | null;
}

const sitePaths = [
  'index.html', 'vite.config.ts', 'edgeone.json', 'vercel.json', 'public/_headers', 'public/404.html',
  'scripts/build_versions.py',
  ...siteBrandFiles.map(file => 'public/' + file),
  'src/', ':(exclude)src/data/', ':(exclude)src/workbench/', ':(exclude)src/**/__tests__/**',
];
const modelPaths = ['src/data/cars.json', 'src/data/versions.json'];

const beijing = new Intl.DateTimeFormat('sv-SE', {
  timeZone: 'Asia/Shanghai', year: 'numeric', month: '2-digit', day: '2-digit',
});

/** Use the day a change entered the published branch, even if its author worked on it earlier. */
export function readPublicDates(root: string): PublicDates {
  const unknown = { site: null, models: null };
  if (!existsSync(join(root, '.git'))) return unknown;
  const git = (...args: string[]) => execFileSync('git', ['--no-replace-objects', ...args], {
    cwd: root, encoding: 'utf8', stdio: ['ignore', 'pipe', 'ignore'], timeout: 10000,
  }).trim();
  try {
    // Git treats the oldest shallow commit as the introduction of every file in it.
    if (git('rev-parse', '--is-shallow-repository') !== 'false') return unknown;
    const lastChange = (paths: string[]) => {
      const seconds = git('log', '--first-parent', '-1', '--no-show-signature', '--format=%ct', 'HEAD', '--', ...paths);
      return /^\d+$/.test(seconds) ? beijing.format(Number(seconds) * 1000) : null;
    };
    return { site: lastChange(sitePaths), models: lastChange(modelPaths) };
  } catch {
    return unknown;
  }
}

export function publicDates(root: string): Plugin {
  const dates = readPublicDates(root);
  const time = (date: string | null) => date ? '<time datetime="' + date + '">' + date + '</time>' : '暂无记录';
  return {
    name: 'public-update-dates',
    config(_, env) {
      if (env.command === 'build') {
        if (process.env.ATLAS_REQUIRE_DATES === '1' && (!dates.site || !dates.models))
          throw new Error('官网发布需要完整的 Git 历史以核对两项更新日期');
        console.info('[atlas-dates] site=%s models=%s', dates.site, dates.models);
      }
      return { define: { __ATLAS_UPDATE_DATES__: JSON.stringify(dates) } };
    },
    transformIndexHtml(html) {
      return html.replace('__SITE_UPDATE__', time(dates.site)).replace('__MODEL_UPDATE__', time(dates.models));
    },
  };
}
