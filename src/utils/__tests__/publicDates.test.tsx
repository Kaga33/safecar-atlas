import { execFileSync } from 'node:child_process';
import { mkdirSync, mkdtempSync, realpathSync, rmSync, writeFileSync } from 'node:fs';
import { tmpdir } from 'node:os';
import { dirname, join } from 'node:path';
import { renderToStaticMarkup } from 'react-dom/server';
import { describe, expect, it } from 'vitest';
import { HeaderBar } from '../../components/HeaderBar';
import { readPublicDates } from '../../config/publicDates';

describe('官网顶部更新日期', () => {
  it('按北京时间分别追踪页面和正式资料，忽略文档、工作台、测试及未提交修改', () => {
    const parent = realpathSync(tmpdir());
    const root = mkdtempSync(join(parent, 'atlas-dates-'));
    const git = (date: string, ...args: string[]) => execFileSync('git', args, {
      cwd: root,
      env: {
        PATH: process.env.PATH, SystemRoot: process.env.SystemRoot,
        GIT_CONFIG_GLOBAL: join(root, 'empty-config'), GIT_CONFIG_NOSYSTEM: '1',
        GIT_AUTHOR_NAME: 'Fixture', GIT_AUTHOR_EMAIL: 'fixture@example.invalid',
        GIT_COMMITTER_NAME: 'Fixture', GIT_COMMITTER_EMAIL: 'fixture@example.invalid',
        GIT_AUTHOR_DATE: date, GIT_COMMITTER_DATE: date,
      },
    });
    const change = (date: string, ...files: string[]) => {
      for (const file of files) {
        mkdirSync(dirname(join(root, file)), { recursive: true });
        writeFileSync(join(root, file), date);
      }
      git(date, 'add', '--', ...files);
      git(date, 'commit', '-qm', 'fixture');
    };
    try {
      expect(readPublicDates(root)).toEqual({ site: null, models: null });
      git('2025-01-01T01:00:00Z', 'init', '-q', '-b', 'main');
      change('2025-01-01T15:59:59Z', 'index.html', 'src/data/cars.json');
      change('2025-01-01T16:00:00Z', 'src/App.tsx');
      expect(readPublicDates(root)).toEqual({ site: '2025-01-02', models: '2025-01-01' });
      change('2025-01-03T10:00:00Z', 'src/data/cars.json');
      expect(readPublicDates(root)).toEqual({ site: '2025-01-02', models: '2025-01-03' });
      change('2025-01-04T10:00:00Z', 'src/data/versions.json');
      change('2025-01-05T10:00:00Z', 'docs/HANDOFF.md', 'src/workbench/team.ts', 'src/utils/__tests__/test.ts');
      writeFileSync(join(root, 'index.html'), 'draft');
      expect(readPublicDates(root)).toEqual({ site: '2025-01-02', models: '2025-01-04' });
      change('2025-01-06T01:00:00Z', 'public/brand/ajian.png');
      expect(readPublicDates(root)).toEqual({ site: '2025-01-06', models: '2025-01-04' });
      change('2025-01-07T01:00:00Z', 'public/404.html');
      expect(readPublicDates(root)).toEqual({ site: '2025-01-07', models: '2025-01-04' });
      const rulesFile = 'scripts/shared_rules.json';
      mkdirSync(join(root, 'scripts'), { recursive: true });
      const saveRules = (date: string, rules: object, indent = 0) => {
        writeFileSync(join(root, rulesFile), JSON.stringify(rules, null, indent));
        git(date, 'add', '--', rulesFile);
        git(date, 'commit', '-qm', 'rules');
      };
      const workbench = { officialSpecRoutes: { example: 'test' }, profileKeys: ['id'] };
      const retired = { offSaleInChina: ['one', 'two'] };
      saveRules('2025-01-08T10:00:00Z', workbench);
      expect(readPublicDates(root)).toEqual({ site: '2025-01-07', models: '2025-01-04' });
      git('2025-01-08T12:00:00Z', 'checkout', '-qb', 'scope');
      saveRules('2025-01-08T13:00:00Z', { ...retired, ...workbench });
      git('2025-01-08T14:00:00Z', 'checkout', '-q', 'main');
      git('2025-01-08T16:01:00Z', 'merge', '--no-ff', '-qm', 'scope merged', 'scope');
      expect(readPublicDates(root)).toEqual({ site: '2025-01-09', models: '2025-01-04' });
      saveRules('2025-01-10T01:00:00Z', { ...workbench, offSaleInChina: ['two', 'one'] }, 2);
      saveRules('2025-01-11T01:00:00Z', { ...retired, officialSpecModelPattern: 'abc' });
      writeFileSync(join(root, rulesFile), '{}');
      expect(readPublicDates(root)).toEqual({ site: '2025-01-09', models: '2025-01-04' });
      saveRules('2025-01-12T01:00:00Z', { ...retired, reportPaths: { agency: ['site', 'path'] } });
      expect(readPublicDates(root)).toEqual({ site: '2025-01-12', models: '2025-01-04' });
      saveRules('2025-01-13T01:00:00Z', workbench);
      expect(readPublicDates(root)).toEqual({ site: '2025-01-13', models: '2025-01-04' });
      change('2025-01-14T01:00:00Z', 'src/App.tsx');
      saveRules('2025-01-15T01:00:00Z', { ...workbench, profileKeys: ['name'] });
      expect(readPublicDates(root)).toEqual({ site: '2025-01-14', models: '2025-01-04' });
      const shallow = join(root, 'copy');
      git('2025-01-06T10:00:00Z', 'clone', '-q', '--no-local', '--depth=1', '.', shallow);
      expect(readPublicDates(shallow)).toEqual({ site: null, models: null });
    } finally {
      if (dirname(realpathSync(root)) === parent) rmSync(root, { recursive: true, force: true });
    }
  }, 20000);

  it('每个日期和名称配对，页头统计有报告的车型，不重复筛选栏的资料核验数', () => {
    const html = renderToStaticMarkup(<HeaderBar reportCount={2} totalCount={7}
      dates={{ site: '2025-02-06', models: '2025-01-30' }} />);
    const text = html.replace(/<[^>]+>/g, '');
    expect(text).toContain('网站更新 2025-02-06');
    expect(text).toContain('车型数据更新 2025-01-30');
    expect(text).toContain('全库 7 台 · 2 台有碰撞报告');
    expect(text).not.toContain('待核验');
    expect(html.match(/<time /g)).toHaveLength(2);
  });

  it('无历史时明确缺失，不能用访问当天的日期代替', () => {
    const html = renderToStaticMarkup(<HeaderBar reportCount={0} totalCount={0}
      dates={{ site: null, models: null }} />);
    expect(html.match(/暂无记录/g)).toHaveLength(2);
    expect(html).not.toContain('<time');
  });
});
