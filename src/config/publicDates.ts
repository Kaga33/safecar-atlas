import { execFileSync } from 'node:child_process';
import { existsSync } from 'node:fs';
import { join } from 'node:path';
import { isDeepStrictEqual } from 'node:util';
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
const rulesPath = 'scripts/shared_rules.json';
type Git = (...args: string[]) => string;
type Rules = Partial<typeof import('../../scripts/shared_rules.json')>;

// Public consumers: catalogVisibility, fieldEvidence and publicVersions.
// Workbench hints and Python-only checks also share this file.
const publicKeys = [
  'reportPaths', 'officialEvidenceHosts', 'agencySourceHosts', 'mediaSourceHosts',
  'evidenceUrlForbiddenPathPattern', 'publicTextForbiddenPattern', 'publicTextVaguePattern',
  'carIdPattern', 'catalogImagePathPattern', 'sampleKeys',
] satisfies (keyof Rules)[];

function publicRules(git: Git, revision: string) {
  const rules: Rules = revision && git('ls-tree', revision, '--', rulesPath)
    ? JSON.parse(git('show', revision + ':' + rulesPath)) : {};
  return {
    offSale: new Set(rules.offSaleInChina),
    values: publicKeys.map(key => rules[key]),
  };
}

const log = ['log', '--first-parent', '--no-show-signature', '--format=%H %ct'];

function lastSiteChange(git: Git) {
  const [page, seconds] = git(...log, '-1', 'HEAD', '--', ...sitePaths).split(' ');
  // Walk only changes after the last site commit. History order, not clock
  // order, determines which change entered the published branch last.
  const edits = git(...log, page ? page + '..HEAD' : 'HEAD', '--', rulesPath);
  if (!edits) return seconds;
  const revisions = edits.split('\n').map(line => line.split(' '));
  let current = publicRules(git, revisions[0][0]);
  for (const [index, [, time]] of revisions.entries()) {
    const previous = publicRules(git, revisions[index + 1]?.[0] ?? page);
    if (!isDeepStrictEqual(current, previous)) return time;
    current = previous;
  }
  return seconds;
}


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
    const date = (seconds?: string) => seconds && /^\d+$/.test(seconds)
      ? beijing.format(Number(seconds) * 1000) : null;
    const [, models] = git(...log, '-1', 'HEAD', '--', ...modelPaths).split(' ');
    return { site: date(lastSiteChange(git)), models: date(models) };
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
