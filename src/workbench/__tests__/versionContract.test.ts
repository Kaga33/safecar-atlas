import { describe, expect, it, vi } from 'vitest';
import { changeVersion, clearPendingWrites, reviewTransition, sendReportLead } from '../api';
import { formatApiErrorZh } from '../zhLabels';
import { energyDisplay } from '../../utils/vehicleEnergy';
import catalog from '../../data/cars.json';
import type { CarCatalogData, CrashTestRecord } from '../../types/car';
import { buildSeries, filterSeries, readReportLead, type VersionMapping } from '../versionContract';

const report: CrashTestRecord = {
  agency: 'IIHS', testYear: 2025, protocolVersion: '示例', testedTrim: '海外样车',
  domesticDiffNote: '不可外推', details: { additionalNotes: '样例' },
  reportUrl: 'https://www.iihs.org/ratings/vehicle/example/sample/2025',
};
const car = {
  id: 'example-2024', brand: '示例', model: '甲（2023款）', energyType: 'hybrid' as const,
  verificationStatus: 'community-verified' as const, dataSourceType: 'official-tested' as const,
  crashTests: [report, { ...report, reportUrl: null }],
};
const row: VersionMapping = {
  carId: car.id, seriesId: 'example', seriesName: '甲', versionId: 'a', market: 'CN',
  modelYear: 2023, generation: 1, power: 'PHEV', trim: '基础', sourceIds: ['https://example.com/source-a'],
};
const next = { ...row, versionId: 'b', power: 'EREV', sourceIds: ['https://example.com/source-b'] } as const;

describe('车系与版本只读视图', () => {
  it('旧目录逐项保留公开 ID、报告次序及原文，混动不猜子类', () => {
    const { cars } = catalog as CarCatalogData;
    const series = buildSeries(cars);
    expect(series.map(s => s.id)).toEqual(cars.map(c => c.id));
    expect(series.map(s => s.reports.map(r => r.report))).toEqual(cars.map(c => c.crashTests));
    expect(series.map(s => s.versions[0].power)).toEqual(cars.map(c =>
      energyDisplay(c).conflict || c.energyType === 'hybrid' ? 'unknown' : c.energyType === 'ev' ? 'BEV' : 'ICE'));
  });

  it('不从名称、ID、机构或测试年推断适用范围，不丢失无链接报告', () => {
    const [s] = buildSeries([car]);
    expect(s.versions[0]).toMatchObject({ market: 'unknown', modelYear: 'unknown', generation: 'unknown' });
    expect(s.reports.map(r => r.key)).toEqual(['IIHS:/ratings/vehicle/example/sample/2025', null]);
    expect(s.reports[0]).toMatchObject({ testMarket: 'unknown', sampleModelYear: 'unknown' });
    expect(Object.isFrozen(s.reports)).toBe(true);
    expect(Object.isFrozen(s.reports[0].report.details)).toBe(true);
    expect(Object.isFrozen(report.details)).toBe(false);
  });

  it('显式归组跨年款、换代及多动力，多选只返回一次，版本不继承安全数据', () => {
    const newer = { ...car, id: 'another', crashTests: [report] };
    const third = { ...row, carId: newer.id, versionId: 'c', generation: 2, modelYear: 2026,
      power: 'BEV' as const, sourceIds: ['https://example.com/source-c'], verificationStatus: 'community-verified',
      crashTests: [report], hardware: {}, contributors: [], safetyProfile: {} };
    const series = buildSeries([car, newer], [row, next, third]);
    expect(filterSeries(series, ['REEV', 'BEV'])).toHaveLength(1);
    expect(filterSeries(series, ['HEV', 'unknown'])).toHaveLength(0);
    expect(filterSeries(series, [])).toHaveLength(1);
    expect(series[0].versions.map(v => v.power)).toEqual(['PHEV', 'REEV', 'BEV']);
    expect(series[0].versions[2]).toEqual({ carId: newer.id, versionId: 'c', generation: 2,
      modelYear: 2026, power: 'BEV', trim: '基础', sourceIds: ['https://example.com/source-c'], market: 'CN' });
    expect(series[0].reports.map(r => r.carId)).toEqual([car.id, car.id, newer.id]);
  });

  it('拒绝歧义归组、重复版本和不存在的公开 ID', () => {
    expect(() => buildSeries([car, car])).toThrow();
    expect(() => buildSeries([car], [row, row])).toThrow();
    expect(() => buildSeries([car], [row, { ...next, seriesId: 'other' }])).toThrow();
    expect(() => buildSeries([], [row])).toThrow();
    expect(() => buildSeries([car, { ...car, id: row.seriesId, model: row.seriesName }], [row])).toThrow();
  });

  it('按公开快照的字符数和解码后可打印范围核对来源', () => {
    const prefix = 'https://example.com/';
    const make = (path: string) => buildSeries([car], [{ ...row, sourceIds: [prefix + path] }]);
    for (const path of ['a%C2%A0b', 'a%E3%80%80b', 'a%E2%80%A8b']) expect(() => make(path)).toThrow();
    expect(make('a%20b')).toHaveLength(1);
    const limit = '𠮷'.repeat(2048 - prefix.length);
    expect(make(limit)).toHaveLength(1);
    expect(() => make(limit + 'a')).toThrow();
  });

  it.each([{ generation: true }, { generation: Infinity }, { modelYear: NaN }, { modelYear: 2024.5 },
    { power: 'hybrid' }, { sourceIds: [] }, { sourceIds: [' '] }, { market: 'US' },
    { sourceIds: ['http://example.com/a'] }, { sourceIds: [...row.sourceIds, 'no-url'] },
    { sourceIds: ['https://user@example.com/path'] }, { sourceIds: ['https://example.com:443/item'] },
    { sourceIds: ['https://example.com/%2e%2e/item'] }])(
    '拒绝错误版本字段 %j', patch => {
      expect(() => buildSeries([car], [{ ...row, ...patch } as VersionMapping])).toThrow();
    });
});

describe('工作台版本与审核请求', () => {
  it.each([
    { base: undefined, prefix: '' },
    { base: 'http://127.0.0.1:18471/', prefix: 'http://127.0.0.1:18471' },
  ])('接口地址为 $base 时版本、线索和撤回保留映射修订号和请求标识', async ({ base, prefix }) => {
    const signal = new AbortController().signal;
    const fetch = vi.spyOn(globalThis, 'fetch').mockImplementation(async () => Response.json({}));
    try {
      vi.stubEnv('VITE_WORKBENCH_API_BASE', base);
      const scope = { carId: car.id, baseCommit: 'synthetic', mappingRevision: 3 };
      // The stub records each write. An empty body cannot confirm any of them.
      await expect(changeVersion('csrf', { ...scope, action: 'withdraw', id: 'vr_1', device: 'tab', expectedRevision: 5 },
        'retry', signal)).rejects.toMatchObject({ code: 'WRITE_UNCONFIRMED' });
      await expect(sendReportLead('csrf', { ...scope, versionId: 'v_1', agency: 'IIHS', kind: 'new',
        note: '合成线索', reportUrl: report.reportUrl! }, 'lead', signal)).rejects.toMatchObject({ code: 'WRITE_UNCONFIRMED' });
      await expect(reviewTransition('csrf', 'sub_1', 'withdraw', 7, signal))
        .rejects.toMatchObject({ code: 'WRITE_UNCONFIRMED' });
      expect(fetch.mock.calls.map(([url]) => url)).toEqual([
        `${prefix}/api/workbench/versions`,
        `${prefix}/api/workbench/report-leads`,
        `${prefix}/api/workbench/submissions/sub_1/withdraw`,
      ]);
      const requests = fetch.mock.calls.map(([, options]) => options!);
      for (const options of requests) {
        expect(options.signal).toBe(signal);
        expect(options.headers).toMatchObject({ 'X-CSRF-Token': 'csrf', 'Idempotency-Key': expect.any(String) });
      }
      expect(requests[0].headers).toMatchObject({ 'Idempotency-Key': 'retry' });
      const bodies = requests.map(options => JSON.parse(String(options.body)));
      expect(bodies[0]).toMatchObject({ ...scope, expectedRevision: 5 });
      expect(bodies[1]).toMatchObject({ ...scope, versionId: 'v_1' });
      expect(bodies[2]).toEqual({ expectedVersion: 7 });
    } finally {
      clearPendingWrites();
      vi.unstubAllEnvs();
      fetch.mockRestore();
    }
  });

  it.each([['DEVICE_BUSY', '另一设备'], ['APPLICATION_BUSY', '已有'], ['REVIEW_BUSY', '开审'],
    ['VERSION_CONFLICT', '刷新']])('冲突提示 %s', async (code, message) => {
    const fetch = vi.spyOn(globalThis, 'fetch').mockResolvedValue(Response.json({ error: { code } }, { status: 409 }));
    try {
      const result = await reviewTransition('csrf', 'sub', 'open-review', 5, new AbortController().signal)
        .catch(err => formatApiErrorZh(err).message);
      expect(result).toContain(message);
    } finally { fetch.mockRestore(); }
  });
});

describe('独立报告线索', () => {
  const [series] = buildSeries([car], [row, next]);
  const lead = { carId: car.id, versionId: 'a', kind: 'historical', note: '请核对送测版本',
    agency: report.agency, reportUrl: report.reportUrl };

  it.each([
    ['C-IASI', 'https://www.ciasi.org.cn/products/show-123.html', 'new'],
    ['C-NCAP', 'https://www.c-ncap.org.cn/evaluation/abc', 'correction'],
    ['IIHS', report.reportUrl, 'historical'],
    ['Euro-NCAP', 'https://www.euroncap.com/assessments/example/sample/123/', 'new'],
  ])('仅接收 %s 线索，不写入报告', (agency, reportUrl, kind) => {
    const before = structuredClone(series);
    const input = { ...lead, agency, reportUrl, kind };
    expect(readReportLead(series, input)).toEqual(input);
    expect(series).toEqual(before);
  });

  it.each([{ versionId: 'missing' }, { carId: 'other' }, { versionId: ['a', 'b'] },
    { agency: 'C-IASI' }, { reportUrl: 'https://www.iihs.org.example/test' }, { note: ' ' },
    { note: '长'.repeat(1001) }, { reportUrl: 'https://www.iihs.org/ratings/vehicle/' + 'a'.repeat(1024) + '/sample/2025' },
    { kind: 'approve' }, { summary: {} }, { crashTests: [] }, { contributors: [] }])(
    '拒绝错配、越界或夹带字段 %j', patch => {
      expect(readReportLead(series, { ...lead, ...patch })).toBeNull();
    });
});
