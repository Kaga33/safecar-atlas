import { readFileSync } from 'node:fs';
import { beforeAll, describe, expect, it, vi } from 'vitest';
import { isActiveCar } from '../../utils/catalogVisibility';
import { catalog, teamBase, type Entry } from '../teamContract';
import { buildCandidate, publishIssue, resolveCandidate, checkPublishedTarget } from '../teamPublishCandidate';

vi.hoisted(() => {
  vi.stubGlobal('__TEAM_BASE__', 'a'.repeat(64));
  vi.stubGlobal('__TEAM_HOSTS__', ['www.miit.gov.cn']);
});

const inspire = catalog.find(c => c.id === 'honda-inspire-2023')!;
const alias = '东风本田英仕派';
// Keep this fixture stable even when the alias is published on the main site.
const car = structuredClone(inspire);
car.id = 'test-publish-car';
car.verificationStatus = 'unverified';
car.keywords = ['本田', 'INSPIRE', '本田INSPIRE', 'DHW7151CUCSF', '东风本田汽车有限公司', 'C-IASI', '中保研'];
car.price.msrpMin = 12;
car.price.msrpMax = 20;
car.hardware.bodyStructure.highStrengthSteelRatio = 75;
car.hardware.airbags.curtainStandard = false;
delete car.hardware.airbags.curtainType;
delete car.dataSourceNote;
car.safetyTags = [];
car.groupAdvice.pitfalls = ['合成提醒甲', '合成提醒乙'];
const keywords = [...car.keywords, alias];
const source = JSON.stringify({ cars: [car] }, null, 2).replace('"highStrengthSteelRatio": 75,', '"highStrengthSteelRatio": 75.0,') + '\n';

beforeAll(() => {
  catalog.push(car);
  return () => { catalog.splice(catalog.indexOf(car), 1); };
});

function entry(fields: Entry['payload']['fields'] = { keywords }, extra: Partial<Entry> = {}): Entry {
  const title = '内部标题';
  return {
    id: 'f3c2ce1c-d63f-4385-94d6-e7bc060787a1', base: teamBase, kind: 'edit_car', title,
    status: 'accepted', independentlyAccepted: true, updated: 100, author: 'owner', name: '站长',
    target: car.id, rev: 4, reason: '内部审核意见', authorActive: 1,
    payload: { title, note: '内部依据', fields }, ...extra,
  };
}

describe('团队一键发布的目录差异', () => {
  it('同车两稿不能按顺序套用，即使字段不重叠，联合改动也须作为完整的新建议独立采纳', () => {
    const first = entry();
    const fields = { 'groupAdvice.pitfalls.0': '合成提醒修订' };
    const second = entry(fields, { id: '81ce9dba-4461-4e2c-8c2c-d1001d3fc751' });
    const a = buildCandidate(first, source);
    const b = buildCandidate(second, source);
    expect(() => resolveCandidate(second, a)).toThrow(/原车型资料已变化/);
    expect(() => resolveCandidate(first, b)).toThrow(/原车型资料已变化/);
    const together = entry({ ...fields, keywords }, { independentlyAccepted: undefined });
    expect(() => resolveCandidate(together, source)).toThrow(/独立审核/);
    const accepted: Entry = { ...together, independentlyAccepted: true };
    const result = buildCandidate(accepted, source);
    expect(result).toBe(a.replace('合成提醒甲', '合成提醒修订'));
    expect(resolveCandidate(accepted, result)).toBeNull();
    expect(checkPublishedTarget(first, result)).toMatchObject({ state: 'unconfirmed' });
    expect(checkPublishedTarget(second, result)).toMatchObject({ state: 'unconfirmed' });
  });

  it('逐条定位买前留意，保留其他原文、转义和字节，同车变化仍阻断', () => {
    const key = 'groupAdvice.pitfalls.0';
    const item = entry({ [key]: '核对「版本」\n再看订单' });
    const raw = source.replace('合成提醒乙', '合成提醒\\u4e59');
    const updated = buildCandidate(item, raw);
    expect(updated).toBe(raw.replace('合成提醒甲', '核对「版本」\\n再看订单'));
    expect(checkPublishedTarget(item, updated)).toEqual({ state: 'live' });
    expect(resolveCandidate(item, updated)).toBeNull();
    expect(() => buildCandidate(item, source.replace('合成提醒乙','其他更新'))).toThrow(/原车型资料已变化/);
    const both = entry({ [key]: '建议甲', 'groupAdvice.pitfalls.1': '建议乙' });
    expect(buildCandidate(both, source)).toBe(source.replace('合成提醒甲','建议甲').replace('合成提醒乙','建议乙'));
    for (const value of ['请联系 13800000000', '请联系 １３８００００００００', '请联系 138\u206000000000', '仅供核对\n联系 a＠example.com'])
      expect(publishIssue(entry({ [key]: value }))).toMatch(/私人信息/);
    expect(publishIssue({ ...item, independentlyAccepted: undefined })).toMatch(/独立审核/);
  });
  it('英仕派七词只追加一项，整份文件其余字节和原稿不变，不能重复发布', () => {
    const item = entry();
    const snapshot = structuredClone({ item, car });
    expect(publishIssue(item)).toBe('');
    const candidate = buildCandidate(item, source);
    expect(candidate).toBe(source.replace('"中保研"\n      ]', '"中保研",\n        "东风本田英仕派"\n      ]'));
    expect(candidate).toContain('75.0');
    expect(candidate).not.toMatch(/内部|站长|f3c2ce1c/);
    expect({ item, car }).toEqual(snapshot);
    expect(checkPublishedTarget(item, source)).toEqual({ state: 'deploying' });
    expect(checkPublishedTarget(item, candidate)).toEqual({ state: 'live' });
    expect(() => buildCandidate(item, candidate)).toThrow(/重复发布/);
    const escaped = source.replace('"INSPIRE"', '"\\u0049NSPIRE"').replace('"本田INSPIRE"', '"本田\\u0049NSPIRE"');
    expect(buildCandidate(item, escaped)).toContain('"本田\\u0049NSPIRE"');
  });

  it('在真实目录格式中只改目标车字段，其他记录包含的小数和格式均保持不变', () => {
    const main = readFileSync('src/data/cars.json', 'utf8').replaceAll('\r\n', '\n');
    const target = inspire.verificationStatus === 'unverified' && isActiveCar(inspire)
      ? inspire : catalog.find(c => c !== car && c.verificationStatus === 'unverified' && isActiveCar(c))!;
    const extra = target === inspire && !target.keywords.includes(alias) ? alias : '合成检索词';
    const fields = { keywords: [...target.keywords, extra] };
    const item = entry(fields, { target: target.id });
    const rendered = (words: string[]) => JSON.stringify(words, null, 2).replaceAll('\n', '\n      ');
    const candidate = buildCandidate(item, main);
    expect(candidate === main.replace(rendered(target.keywords), rendered(fields.keywords))).toBe(true);
    const publicRows = JSON.parse(candidate).cars.filter(isActiveCar);
    expect(checkPublishedTarget(item, JSON.stringify({ cars: publicRows }))).toEqual({ state: 'live' });
  });

  it('重试只在整车已经按稿收录时返回空值，未收录时生成候选、另有变化时停止', () => {
    const item = entry();
    const candidate = buildCandidate(item, source);
    expect(resolveCandidate(item, source)).toBe(candidate);
    expect(resolveCandidate(item, candidate)).toBeNull();
    const changed = JSON.stringify({ cars: [{ ...car, keywords, code: 'changed' }] });
    expect(() => resolveCandidate(item, changed)).toThrow(/原车型资料已变化/);
    const verified = JSON.stringify({ cars: [{ ...car, keywords, verificationStatus: 'community-verified' }] });
    expect(() => resolveCandidate(item, verified)).toThrow(/已核验.*专项复核/);
  });

  it('主线可有其他变化，公开目录可压缩或调换对象键序，目标车不能少字段或混淆类型', () => {
    const reordered = Object.fromEntries(Object.entries(car).reverse());
    const full = JSON.stringify({ version: '新版本', cars: [{ id: 'other', note: '"keywords": []' }, reordered] });
    const candidate = buildCandidate(entry(), full);
    const expected = { ...reordered, keywords };
    expect(JSON.parse(candidate).cars[1]).toEqual(expected);
    expect(checkPublishedTarget(entry(), JSON.stringify([{ ...car, keywords }]))).toEqual({ state: 'live' });
    for (const diff of [
      { keywords: [...keywords].reverse() }, { crashTests: [] }, { imageUrl: 'changed.webp' }, { code: undefined },
      { hardware: { ...car.hardware, airbags: { ...car.hardware.airbags, curtainStandard: 0 } } },
      { extra: null },
    ]) {
      expect(checkPublishedTarget(entry(), JSON.stringify({ cars: [{ ...expected, ...diff }] }))).toMatchObject({ state: 'unconfirmed' });
      expect(() => buildCandidate(entry(), JSON.stringify({ cars: [{ ...car, ...diff }] }))).toThrow();
    }
  });

  it('拒绝缺失或重复目标、重复 JSON 键、无穷数和截断的目录', () => {
    const bad = (raw: string) => [
      '{"cars":[]}', '{"cars":[],"cars":' + JSON.stringify(JSON.parse(raw).cars) + '}',
      raw.replace('"id":', '"id":"other","id":'), raw.slice(0, -3),
      raw.replace('75.0', '1e999'), JSON.stringify({ cars: Array(2).fill(JSON.parse(raw).cars[0]) }),
    ];
    for (const raw of bad(source)) expect(() => buildCandidate(entry(), raw)).toThrow();
    for (const raw of bad(buildCandidate(entry(), source))) expect(checkPublishedTarget(entry(), raw)).toMatchObject({ state: 'unconfirmed' });
    const { model, ...rest } = car;
    const duplicate = JSON.stringify({ cars: [{ ...rest, keywords, model }] })
      .replace(',"model":', ',"model":{},"model":');
    expect(checkPublishedTarget(entry(), duplicate)).toMatchObject({ state: 'unconfirmed' });
  });

  it('只写入白名单字段，支持新增可选项、嵌套值、追加公开来源和保留仅供核对的私图', () => {
    const link = { label: '演练来源', type: 'official-spec', url: 'https://www.miit.gov.cn/example' };
    const fields = {
      'hardware.airbags.curtainType': 'short', 'hardware.airbags.baseCount': 0,
      'price.note': '第一行\n"第二行"🚘', dataSourceNote: '新增公开说明', 'price.msrpMin': 12.5,
      'hardware.activeSafety.l2Standard': !car.hardware.activeSafety.l2Standard,
      referenceLinks: [...car.referenceLinks, link],
    };
    const item = entry(fields);
    item.payload.images = [{
      usage: 'proof', caption: '内部图片', category: 'airbag', source: '内部出处', photo: item.id,
    }];
    const result = buildCandidate(item, source);
    expect(result).not.toMatch(/内部|f3c2ce1c/);
    expect(JSON.parse(result).cars[0]).toMatchObject({
      price: { msrpMin: 12.5, note: fields['price.note'] }, dataSourceNote: fields.dataSourceNote,
      hardware: { airbags: { curtainType: 'short', baseCount: 0 } }, referenceLinks: fields.referenceLinks,
    });
    expect(checkPublishedTarget(item, result)).toEqual({ state: 'live' });
    item.payload.images[0].usage = 'gallery';
    expect(publishIssue(item)).toContain('资料图');
    expect(() => buildCandidate(item, source)).toThrow();
  });

  it('可单独删除可选来源说明，无论其原本是首项、末项或在中间', () => {
    const note = '原说明';
    car.dataSourceNote = note;
    try {
      const item = entry({ dataSourceNote: null });
      const { id, dataSourceNote, ...rest } = car;
      for (const row of [{ dataSourceNote, id, ...rest }, car, { id, dataSourceNote, ...rest }]) {
        const text = JSON.stringify({ cars: [row] }, null, 2);
        const result = buildCandidate(item, text);
        expect(JSON.parse(result).cars[0]).not.toHaveProperty('dataSourceNote');
        expect(checkPublishedTarget(item, result)).toEqual({ state: 'live' });
      }
    } finally { delete car.dataSourceNote; }
  });

  it('只允许移除确实冲突的标配气帘标签，不能把短气帘标成标准气帘', () => {
    car.safetyTags = ['standard-curtain-airbag'];
    car.hardware.airbags.curtainStandard = true;
    try {
      const text = JSON.stringify({ cars: [car] });
      const fields = { 'hardware.airbags.curtainType': 'short' };
      expect(() => buildCandidate(entry(fields), text)).toThrow(/气帘/);
      const item = entry({ ...fields, safetyTags: [] });
      expect(JSON.parse(buildCandidate(item, text)).cars[0].safetyTags).toEqual([]);
    } finally {
      car.safetyTags = [];
      car.hardware.airbags.curtainStandard = false;
    }
  });

  it('禁止未采纳、自审、跨稿、老目录、已核验、停售及其他类型', () => {
    const verified = catalog.find(c => c.verificationStatus === 'community-verified')!;
    const offSale = catalog.find(c => !isActiveCar(c))!;
    const changes: Partial<Entry>[] = [
      { independentlyAccepted: undefined }, { status: 'reviewing' }, { base: 'd'.repeat(64) },
      { target: verified.id }, { target: offSale.id }, { target: 'absent' }, { imagesRestricted: true },
      { kind: 'version' }, { kind: 'new_car' }, { kind: 'report' },
    ];
    for (const extra of changes) {
      const item = entry({ keywords }, extra);
      expect(publishIssue(item)).not.toBe('');
      expect(() => buildCandidate(item, source)).toThrow();
      expect(checkPublishedTarget(item, source)).toMatchObject({ state: 'unconfirmed' });
    }
  });

  it('未核实硬件、非法字段、私密信息、原有来源改写及无实际变更一律停止', () => {
    for (const fields of [
      {}, { keywords: car.keywords }, { keywords: ['内部名@example.com'] }, { keywords: ['损坏\t文本'] },
      { 'price.note': '请联络 13800000000' }, { 'price.msrpMin': Infinity }, { 'price.msrpMin': 30 },
      { 'hardware.airbags.curtainStandard': 1 }, { 'hardware.airbags.curtainType': 'unknown' },
      { 'hardware.airbags.baseCount': null }, { 'hardware.activeSafety.aebStandard': null },
      { 'hardware.bodyStructure.frontBumperMaterial': '未知' },
      { 'hardware.airbags.curtainType': 'full' }, { 'groupAdvice.oneLiner': '' },
      { 'hardware.airbags.baseCount': false }, { referenceLinks: [{ type: 'other', url: 'file:///test', label: '原文' }] },
      { verificationStatus: 'community-verified' }, { 'safetyProfile.x': true }, { author: '隐私' },
      { 'constructor.prototype.x': true }, { crashTests: [] }, { safetyTags: ['standard-curtain-airbag'] },
    ]) {
      const item = entry(fields);
      expect(publishIssue(item), JSON.stringify(fields)).not.toBe('');
      expect(() => buildCandidate(item, source)).toThrow();
    }
  });
});
