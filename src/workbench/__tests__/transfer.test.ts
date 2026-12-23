import { describe, expect, it, vi } from 'vitest';
import { digest } from '../teamAuth';
import { catalog, teamBase, type Entry } from '../teamContract';
import { publicationGuide, transferContents, transferIssue } from '../teamTransfer';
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
  cars: [car], mappingRevisions: {}, versionMappings: {}, publishedMappings: {}, versionSourceHosts: ['www.miit.gov.cn'],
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
    if (!draft) throw new Error('Expected an ordinary draft');
    expect(draft).toEqual({ ...car, price: { ...car.price, note: 'unknown' }, keywords: fields.keywords,
      dataSourceNote: fields.dataSourceNote, referenceLinks: fields.referenceLinks });
    expect(draft.crashTests).not.toBe(car.crashTests);
    expect(car).toEqual(before);
  });
  it('广汽丰田官方配置表可随普通复核单载入，保留原始链接、换行和合法的补充字符', async () => {
    const prefix = 'https://www.gac-toyota.com.cn/specs';
    const links = ['/4', '?car=威兰达', '?car=%E5%A8%81%E5%85%B0%E8%BE%BE'].map(suffix =>
      ({ type: 'official-spec', label: '配置表', url: prefix + suffix }));
    const changes = {
      'price.note': '第一行\n第二行', keywords: ['🚘'.repeat(40)], referenceLinks: [...car.referenceLinks, ...links],
    };
    const before = structuredClone(car);
    const raw = transferContents({ ...item, payload: { ...item.payload, fields: changes } });
    const result = { ...JSON.parse(raw), baseCommit: local.baseCommit, sha256: await digest(raw), warnings: 0 };
    expect(result.fields).toEqual(changes);
    const { draft } = await readTeamReview(local, raw, result);
    expect(draft?.referenceLinks).toEqual(changes.referenceLinks);
    expect(draft?.keywords).toEqual(changes.keywords);
    expect(draft?.price.note).toBe(changes['price.note']);
    expect(car).toEqual(before);
    for (const link of links) {
      for (const type of ['ciasi', 'other']) {
        const fields = { referenceLinks: [...car.referenceLinks, { ...link, type }] };
        expect(() => transferContents({ ...item, payload: { ...item.payload, fields } })).toThrow();
      }
    }
  });
  it('拒绝无法由本机接收的控制字符、残缺代理对和超长文本', () => {
    for (const bad of ['A\tB', 'A\rB', 'A\x7fB', 'A\x00B', 'A\ud800B', '🚘'.repeat(251)]) {
      const link = { type: 'official-spec', label: bad, url: 'https://www.gac-toyota.com.cn/specs/4' };
      for (const fields of [{ keywords: [bad] }, { dataSourceNote: bad }, { 'price.note': bad },
        { referenceLinks: [...car.referenceLinks, link] }]) {
        expect(() => transferContents({ ...item, payload: { ...item.payload, fields } })).toThrow();
      }
    }
  });
  it('有附图时整单留在团队核对，资料图和仅供核对的图片分开提示', () => {
    const picture = { category:'other' as const, usage:'proof' as const, photo:crypto.randomUUID(),
      caption:'核对图', source:'资料说明' };
    const proof:Entry={ ...item, payload:{...item.payload,images:[picture]} };
    const suggestion:Entry={ ...item, payload:{...item.payload,images:[{...picture,usage:'gallery'}]} };
    expect(publicationGuide(proof)).toContain('仅供核对');
    expect(publicationGuide({...proof,kind:'version'})).toContain('人工登记');
    expect(publicationGuide(suggestion)).toContain('资料图复核包');
    for (const entry of [proof,suggestion]) expect(()=>transferContents(entry)).toThrow();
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

  const version = { modelYear: 2026, generation: 'unknown', power: 'REEV', trim: 'unknown',
    sourceUrl: 'https://www.miit.gov.cn/example' };
  async function versionFile() {
    const raw = transferContents({ ...item, kind: 'version', payload: { ...item.payload, fields: version } });
    const result = { ...JSON.parse(raw), baseCommit: local.baseCommit, sha256: await digest(raw), mappingRevision: 0 };
    return { raw, result };
  }
  it('版本申请整单隔离，保留自由文本，不会产生普通车型草稿', async () => {
    const { raw, result } = await versionFile();
    expect(JSON.parse(raw)).toEqual({ schema: 'SafeCarTeamReviewV1', kind: 'version', catalogSha256: teamBase,
      target: car.id, fields: version });
    const preview = await readTeamReview(local, raw, result);
    expect(preview.result.fields).toEqual(version);
    expect(preview.draft).toBeUndefined();
    expect(raw).not.toMatch(/私有|编辑署名|private|verification|price|crashTests|v_id|note/);
  });
  it('文件与回执都必须绑定原目录、本机版本修订及已知对象', async () => {
    const { raw, result } = await versionFile();
    for (const patch of [{ kind: 'edit_car', warnings: 0 }, { catalogSha256: 'b'.repeat(64) },
      { mappingRevision: false }, { mappingRevision: 1 }, { mappingRevision: -1 }]) {
      await expect(readTeamReview(local, raw, { ...result, ...patch })).rejects.toThrow();
    }
    await expect(readTeamReview({ ...local, versionsByCar: {} }, raw, result)).rejects.toThrow();
    await expect(readTeamReview({ ...local, mappingRevisions: { [car.id]: 1 } }, raw, result)).rejects.toThrow();
    const entry = { carId: car.id, seriesId: car.id, seriesName: '合成车系', market: 'CN' as const,
      versionId: 'v_a', sourceIds: [version.sourceUrl], generation: 1, modelYear: 2025, trim: null, power: 'BEV' as const };
    const mapped = { ...local, versionMappings: { [car.id]: [entry] }, mappingRevisions: { [car.id]: 1 },
      versionsByCar: { [car.id]: [entry] } };
    await expect(readTeamReview(mapped, raw, result)).rejects.toThrow();
    await expect(readTeamReview(mapped, raw, { ...result, mappingRevision: 1 })).resolves.toMatchObject({ original: car });
    await expect(readTeamReview({ ...mapped, versionsByCar: local.versionsByCar }, raw,
      { ...result, mappingRevision: 1 })).rejects.toThrow();
  });
  it('版本只接收四项身份和白名单公开详情页，不收其他身份、状态或价格', async () => {
    const { raw, result } = await versionFile();
    for (const patch of [{ generation: true }, { generation: 0 }, { modelYear: '2025' }, { power: 'EREV' },
      { trim: '\n' }, { trim: '' }, { versionId: 'v_a' }, { generation: 1, market: 'CN' }, { 'price.note': '0' },
      { power: 'unknown', modelYear: 'unknown', trim: null }, { verificationStatus: 'unverified' },
      { sourceUrl: 'https://www.miit.gov.cn/' }, { sourceUrl: 'https://example.org/page' }]) {
      const fields = { ...version, ...patch };
      const file = JSON.stringify({ ...JSON.parse(raw), fields });
      const altered = { ...result, fields, sha256: await digest(file) };
      await expect(readTeamReview(local, file, altered)).rejects.toThrow();
      expect(() => transferContents({ ...item, kind: 'version', payload: { ...item.payload, fields } })).toThrow();
    }
  });
});
