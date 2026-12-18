import { describe, expect, it, vi } from 'vitest';
import { digest } from '../teamAuth';
import { catalog, teamBase, type Entry } from '../teamContract';
import { transferContents, transferIssue } from '../teamTransfer';
import { readTeamReview } from '../components/TeamImport';
import type { ReportTarget } from '../api';

vi.hoisted(() => {
  vi.stubGlobal('__TEAM_BASE__', 'a'.repeat(64));
  vi.stubGlobal('__TEAM_HOSTS__', ['www.miit.gov.cn']);
});

const car = catalog.find((c) => c.id === 'leapmotor-c16-2024')!;
const fields = {
  'price.note': 'unknown',
  keywords: ['待核实', 'hybrid'],
  dataSourceNote: '仅供演练',
  referenceLinks: [...car.referenceLinks, {
    type: 'official-spec', label: '演练', url: 'https://www.miit.gov.cn/example',
  }],
};
const item: Entry = {
  id: 'private', base: teamBase, kind: 'edit_car', reason: '私有审核意见', title: '私有标题',
  status: 'accepted', updated: 100, author: 'author', name: '编辑署名', authorActive: 1,
  target: car.id, rev: 4, payload: { title: '私有标题', note: '私有说明', fields },
};
const legacy: ReportTarget = {
  versionId: car.id, market: 'unknown', modelYear: 'unknown', generation: 'unknown', trim: null, power: 'unknown',
};
const local = {
  baseCommit: 'e'.repeat(40), baseCatalogJsonSha256: 'b'.repeat(64), version: '1', updatedAt: '',
  cars: [car], mappingRevisions: {}, versionMappings: {}, publishedMappings: {}, versionSourceHosts: [],
  versionsByCar: { [car.id]: [legacy] },
};
async function transfer() {
  const raw = transferContents(item);
  const result = { ...JSON.parse(raw), baseCommit: local.baseCommit, sha256: await digest(raw), warnings: 2 };
  return { raw, result };
}

describe('团队复核单与本机草稿隔离', () => {
  it('只能通过展示的原值和建议建立独立草稿，原始车、报告和状态保持不变', async () => {
    const { raw, result } = await transfer();
    expect(raw).not.toMatch(/私有|编辑署名|private|crashTests/);
    const before = structuredClone(car);
    const { draft } = await readTeamReview(local, raw, result);
    expect(draft).toEqual({ ...car, price: { ...car.price, note: 'unknown' }, keywords: fields.keywords,
      dataSourceNote: fields.dataSourceNote, referenceLinks: fields.referenceLinks });
    expect(draft.crashTests).not.toBe(car.crashTests);
    expect(car).toEqual(before);
  });
  it('旧修订、未采纳、受保护内容和专项线索不能走普通传递', () => {
    for (const patch of [{ base: 'another' }, { status: 'reviewing' }, { kind: 'new_car' },
      { kind: 'version' }, { kind: 'report' }, { payload: { ...item.payload,
        fields: { ...fields, 'hardware.airbags.baseCount': 4 } } }] as Partial<Entry>[]) {
      expect(transferIssue({ ...item, ...patch })).toBeTruthy();
      expect(() => transferContents({ ...item, ...patch })).toThrow();
    }
  });
  it('核对摘要、对象、变更内容和本机版本范围，识别错误的回执', async () => {
    const { raw, result } = await transfer();
    for (const patch of [{ sha256: '0'.repeat(64) }, { warnings: true }, { baseCommit: 'stale' },
      { target: 'wrong' }, { fields: { 'price.note': 'changed' } }]) {
      await expect(readTeamReview(local, raw, { ...result, ...patch })).rejects.toThrow();
    }
    await expect(readTeamReview({ ...local, mappingRevisions: { [car.id]: 1 } }, raw, result)).rejects.toThrow();
    await expect(readTeamReview({ ...local, versionsByCar: {} }, raw, result)).rejects.toThrow();
  });
  it('文件与回复一致时仍拦截禁止的字段或值', async () => {
    const { raw, result } = await transfer();
    for (const fields of [{ verificationStatus: 'community-verified' }, { 'price.msrpMin': false },
      { 'price.msrpMax': '1' }, { keywords: [1] }, { referenceLinks: [] }]) {
      const file = JSON.stringify({ ...JSON.parse(raw), fields });
      const altered = { ...result, fields, sha256: await digest(file) };
      await expect(readTeamReview(local, file, altered)).rejects.toThrow();
    }
  });
});
