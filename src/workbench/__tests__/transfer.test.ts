import { describe, expect, it, vi } from 'vitest';
import { readFileSync } from 'node:fs';
import { digest } from '../teamAuth';
import { catalog, teamBase, validatePayload, type Entry } from '../teamContract';
import { NEW_CAR_EXPORT_TARGET, publicationGuide, reviewCommand, transferContents, transferIssue } from '../teamTransfer';
import { releaseText } from '../teamPublication';
import { readTeamReview } from '../components/TeamImport';
import { isActiveCar } from '../../utils/catalogVisibility';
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
  it('只为已有车型修订提示原目录提交，原申请和历史回执不代表官网当前状态', () => {
    expect(reviewCommand('edit_car', 'fields')).not.toContain('--source-ref');
    expect(reviewCommand('new_car', 'fields')).toContain('--public-id <公开编号> --dry-run');
    vi.stubGlobal('__TEAM_SOURCE_REF__', 'a'.repeat(40));
    try {
      expect(reviewCommand('edit_car', 'fields')).toContain('--source-ref ' + 'a'.repeat(40) + ' --dry-run');
      expect(reviewCommand('edit_car', 'gallery')).toContain('--source-ref ' + 'a'.repeat(40));
      for (const kind of ['new_car', 'version', 'report'] as const) {
        expect(reviewCommand(kind, 'fields')).toContain('逐项核对');
      }
      expect(publicationGuide({ ...item, base: 'b'.repeat(64) })).toContain('原目录');
      expect(releaseText({ outcome: 'listed', carId: car.id })).toContain('登记时');
    } finally {
      vi.stubGlobal('__TEAM_SOURCE_REF__', '');
    }
  });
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
  it('有附图时变更单仅导出脱敏字段不含图片，资料图和仅供核对的图片分开提示；纯图片单不导 JSON 变更单', () => {
    const picture = { category:'other' as const, usage:'proof' as const, photo:crypto.randomUUID(),
      caption:'核对图', source:'资料说明' };
    const proof:Entry={ ...item, payload:{...item.payload,images:[picture]} };
    const suggestion:Entry={ ...item, payload:{...item.payload,images:[{...picture,usage:'gallery'}]} };
    expect(publicationGuide(proof)).toContain('仅供核对');
    expect(publicationGuide({ ...proof, kind: 'version' })).toContain('四项资料');
    expect(publicationGuide({ ...proof, kind: 'version', payload: { ...proof.payload, fields: version } }))
      .toContain('附图不随变更单导出');
    expect(publicationGuide(suggestion)).toContain('资料图复核包');
    for (const entry of [proof, suggestion]) {
      const raw = transferContents(entry);
      expect(raw).not.toContain('images');
      expect(raw).not.toContain(picture.photo);
    }
    const imageOnly: Entry = { ...item, payload: { ...item.payload, fields: {}, images: [picture] } };
    expect(transferIssue(imageOnly)).toContain('未修改车型字段');
    expect(() => transferContents(imageOnly)).toThrow();
  });
  it('站长可导出安全配置、已核验车更正、新车与报告变更单且不含隐私，但仍拦截旧修订、未采纳与已退市车', () => {
    const safety = transferContents({
      ...item,
      payload: { ...item.payload, fields: { 'price.note': 'unknown', 'hardware.airbags.baseCount': 4 } },
    });
    expect(JSON.parse(safety)).toMatchObject({ schema: 'SafeCarTeamReviewV1', kind: 'edit_car', target: car.id });
    expect(safety).not.toMatch(/私有|编辑署名|private/);

    const verifiedCar = catalog.find((c) => c.verificationStatus === 'community-verified')!;
    const verifiedRaw = transferContents({
      ...item,
      target: verifiedCar.id,
      payload: { ...item.payload, fields: { 'price.note': '已核验车备注修订' } },
    });
    expect(JSON.parse(verifiedRaw)).toMatchObject({ kind: 'edit_car', target: verifiedCar.id });

    const reqUuid = '12345678-9abc-4def-8012-3456789abcde';
    const strippedUuid = reqUuid.replaceAll('-', '');
    const newCarId = 'car-' + strippedUuid;
    const newCarRaw = transferContents({
      ...item,
      id: reqUuid,
      kind: 'new_car',
      target: newCarId,
      payload: {
        ...item.payload,
        fields: { brand: '合成', model: '新车', energyType: 'ev', bodyType: 'suv' },
      },
    });
    expect(JSON.parse(newCarRaw)).toMatchObject({ kind: 'new_car', target: NEW_CAR_EXPORT_TARGET });
    expect(newCarRaw).not.toContain(reqUuid);
    expect(newCarRaw).not.toContain(strippedUuid);
    expect(newCarRaw).not.toContain('SC-' + strippedUuid.slice(0, 8).toUpperCase());

    // B5 visibility contract: new car landed with verificationSource='community-submission' is visible in active catalog.
    expect(isActiveCar({
      id: 'synth-brand-new-2026',
      verificationStatus: 'unverified',
      verificationSource: 'community-submission',
      crashTests: [],
    })).toBe(true);
    expect(isActiveCar({
      id: 'synth-brand-new-2026',
      verificationStatus: 'unverified',
      crashTests: [],
    })).toBe(false);

    const reportRaw = transferContents({
      ...item,
      kind: 'report',
      payload: {
        ...item.payload,
        fields: { agency: 'C-IASI', reportUrl: 'https://www.ciasi.org.cn/products/show-906.html' },
      },
    });
    expect(JSON.parse(reportRaw)).toMatchObject({ kind: 'report', target: car.id });

    for (const patch of [
      { base: 'another' },
      { status: 'reviewing' },
      { target: 'exeed-sterra-et-2024' },
      { kind: 'version' },
    ] as Partial<Entry>[]) {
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

  it('B4 跨端共用合成测试向量：团队校验与本机 apply_team_patch.py 接受/拒绝完全一致', () => {
    const vectors = JSON.parse(readFileSync('scripts/tests/team_patch_vectors.json', 'utf8')) as {
      allowedHosts: string[];
      targets: {
        linkCarId: string;
        curtainCarId: string;
        reports: Record<string, { carId: string; reportIndex: number }>;
      };
      existingTargets: { name: string; kind: 'edit_car' | 'report'; carId: string; fields?: Record<string, unknown>; issue?: string; expect: 'accept' | 'reject' }[];
      newCarCurtains: { name: string; fields: Record<string, unknown>; expect: 'accept' | 'reject' }[];
      referenceLinks: { name: string; link: { type: string; label: string; url: string }; expect: 'accept' | 'reject' }[];
      safetyTags: { name: string; removeStandardCurtain: boolean; extraFields: Record<string, unknown>; expect: 'accept' | 'reject' }[];
      reportCorrections: { name: string; agency: string; useOriginalTestedTrim?: boolean; fix: Record<string, unknown>; expect: 'accept' | 'reject' }[];
    };
    const hosts = vectors.allowedHosts;
    for (const vec of vectors.existingTargets) {
      const target = catalog.find(c => c.id === vec.carId)!;
      const report = target.crashTests[0];
      const fields = vec.kind === 'report'
        ? { reportIndex: 0, agency: report.agency, reportUrl: report.reportUrl,
            'fix.testedTrim': report.testedTrim + '（合成修正）' }
        : vec.fields ?? { 'price.note': '合成价格说明更新' };
      // Historical entries and unknowns stay readable even when direct export is disallowed.
      const payload = validatePayload(vec.kind, target.id, { ...item.payload, fields }, true, hosts);
      const transfer = () => transferContents({ ...item, kind: vec.kind, target: target.id, payload });
      if (vec.expect === 'accept') {
        expect(JSON.parse(transfer()), vec.name).toMatchObject({ kind: vec.kind, target: target.id });
      } else {
        expect(transfer, vec.name).toThrow(vec.issue ?? '退出公开目录');
        expect(publicationGuide({ ...item, kind: vec.kind, target: target.id, payload })).not.toContain('可导出');
      }
    }
    const newTarget = 'car-' + 'a'.repeat(32);
    const identity = { brand: '合成', model: '新车', energyType: 'ev', bodyType: 'suv' };
    for (const vec of vectors.newCarCurtains) {
      const payload = { ...item.payload, fields: { ...identity, ...vec.fields } };
      const submit = () => validatePayload('new_car', newTarget, payload, true, hosts);
      const transfer = () => transferContents({ ...item, kind: 'new_car', target: newTarget, payload });
      if (vec.expect === 'accept') {
        expect(submit, vec.name).not.toThrow();
        expect(JSON.parse(transfer()).fields, vec.name).toEqual(payload.fields);
      } else {
        expect(submit, vec.name).toThrow(/气帘/);
        expect(transfer, vec.name).toThrow(/气帘/);
        if (vec.fields['hardware.airbags.curtainStandard'] == null) {
          expect(() => validatePayload('new_car', newTarget, payload, false, hosts), vec.name).not.toThrow();
          expect(() => validatePayload('new_car', newTarget, payload, true, hosts, 'stored'), vec.name).not.toThrow();
        }
      }
    }

    const linkCar = catalog.find(c => c.id === vectors.targets.linkCarId)!;
    for (const vec of vectors.referenceLinks) {
      const payload = {
        title: '向量测试',
        note: '合成依据',
        fields: { referenceLinks: [...linkCar.referenceLinks, vec.link] },
      };
      if (vec.expect === 'accept') {
        expect(() => validatePayload('edit_car', linkCar.id, payload, true, hosts), vec.name).not.toThrow();
      } else {
        expect(() => validatePayload('edit_car', linkCar.id, payload, true, hosts), vec.name).toThrow();
      }
    }

    const curtainCar = catalog.find(c => c.id === vectors.targets.curtainCarId)!;
    for (const vec of vectors.safetyTags) {
      const fields: Record<string, unknown> = { ...vec.extraFields };
      if (vec.removeStandardCurtain) {
        fields.safetyTags = curtainCar.safetyTags.filter(t => t !== 'standard-curtain-airbag');
      }
      const payload = { title: '向量测试', note: '合成依据', fields };
      if (vec.expect === 'accept') {
        expect(() => validatePayload('edit_car', curtainCar.id, payload, true, hosts), vec.name).not.toThrow();
      } else {
        expect(() => validatePayload('edit_car', curtainCar.id, payload, true, hosts), vec.name).toThrow();
      }
    }

    for (const vec of vectors.reportCorrections) {
      const info = vectors.targets.reports[vec.agency];
      const reportCar = catalog.find(c => c.id === info.carId)!;
      const rep = reportCar.crashTests[info.reportIndex];
      const fields: Record<string, unknown> = {
        reportIndex: info.reportIndex,
        agency: rep.agency,
        reportUrl: rep.reportUrl,
        ...vec.fix,
      };
      if (vec.useOriginalTestedTrim) fields['fix.testedTrim'] = rep.testedTrim;
      const payload = { title: '向量测试', note: '合成依据', fields };
      if (vec.expect === 'accept') {
        expect(() => validatePayload('report', reportCar.id, payload, true, hosts), vec.name).not.toThrow();
      } else {
        expect(() => validatePayload('report', reportCar.id, payload, true, hosts), vec.name).toThrow();
      }
    }
  });
});
