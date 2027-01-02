import { afterAll, beforeAll, describe, it, expect, vi } from 'vitest';
import { catalog, teamBase, type Entry } from '../teamContract';
import { comparisonRows, validMarks, type ReceiptMark } from '../teamReleaseCheck';
import { matchesRelease } from '../teamPublication';
import { confirmedReceipt } from '../teamPublicationDesk';

vi.hoisted(() => {
  vi.stubGlobal('__TEAM_BASE__', 'a'.repeat(64));
  vi.stubGlobal('__TEAM_HOSTS__', ['www.miit.gov.cn']);
});

// The live desk can still use a catalog from before the website correction.
// Give this suite its own in-memory published state, including two source links.
const car = structuredClone(catalog.find(c => c.id === 'leapmotor-c16-2024')!);
car.id = 'receipt-test-car';
car.groupAdvice.pitfalls = ['甲建议', '乙建议'];
car.hardware.airbags.curtainType = 'full';
// An equal placeholder on both sides must still fail as an adopted value.
car.hardware.airbags.testedCount = 0;
car.hardware.airbags.rearSide = false;
car.hardware.bodyStructure.frontBumperMaterial = '待核实';
car.hardware.seatbelts.rear = { type:'火药预紧限力', dlt:'unknown', note:'合成样例，仅后排左右外侧' };
car.referenceLinks = ['a', 'b'].map(k => ({
  type:'official-spec', label:'合成依据 ' + k, url:'https://www.miit.gov.cn/' + k,
}));
car.evidenceImages = [{
  url:'/images/evidence/receipt-test-car/example.webp', category:'other', caption:'合成图注', source:'合成署名',
}];
beforeAll(() => {
  expect(catalog.some(c => c.id === car.id)).toBe(false);
  catalog.push(car);
});
afterAll(() => {
  const at = catalog.indexOf(car);
  if (at >= 0) catalog.splice(at, 1);
});
const row = (fields: Entry['payload']['fields']): Entry => ({
  kind:'edit_car', id:crypto.randomUUID(), base:'b'.repeat(64), rev:8, author:'member', name:'合成甲',
  authorActive:1, target:car.id, updated:1, status:'accepted', title:'合成演练', reason:'已核对',
  payload:{ title:'合成演练', note:'核对资料', fields },
});
const curtain = 'hardware.airbags.curtainType';
const same = { key:curtain, decision:'same' } as const;

describe('已采纳稿的逐项对照', () => {
  it('历史买前留意只按原位置对照，不凭另一条相同原文认定收录', () => {
    const key = 'groupAdvice.pitfalls.0';
    expect(comparisonRows(row({ [key]: '甲建议' }))[0]).toMatchObject({ current:'甲建议', choices:['same','held'] });
    expect(comparisonRows(row({ [key]: '乙建议', [curtain]:'full' })).map(r => r.choices))
      .toEqual([['held'], ['same','held']]);
    for (const suffix of ['.2', '.01', '', '[0]', '.length']) {
      expect(comparisonRows(row({ ['groupAdvice.pitfalls' + suffix]: '甲建议' }))).toEqual([]);
    }
  });
  it('状态、稿次、来源、车型与实际收录明细必须全部吻合，不能只认标题或成功响应', () => {
    const item = row({ [curtain]:'full' });
    const marks: ReceiptMark[] = [same];
    const listed: Entry = { ...item, release:{ outcome:'listed', carId:car.id }, receipt:{ recordedAt:1234, marks } };
    expect(confirmedReceipt(item, listed, marks)).toBe(true);
    for (const delta of [
      { base:teamBase }, { id:crypto.randomUUID() }, { author:'different' }, { rev:10 }, { target:'different' },
      { status:'submitted' as const }, { kind:'report' as const },
      { release:{ outcome:'listed' as const, carId:'toyota-camry-2024' } },
      { payload:{...item.payload,note:'新稿'} }, { receipt:undefined }, { receipt:{ recordedAt:0,marks } },
      { receipt:{ recordedAt:10,marks:[] } }, { release:undefined },
    ]) expect(confirmedReceipt(item, { ...listed, ...delta }, marks)).toBeFalsy();
    expect(matchesRelease(item)).toBe(false);
    expect(matchesRelease({ ...listed, target:'toyota-camry-2024' })).toBe(false);
  });

  it('禁止用占位、空白、类型混淆和未知字段建立收录记录', () => {
    for (const [key,value] of [
      ['hardware.airbags.testedCount',0], ['hardware.airbags.testedCount',null],
      ['hardware.airbags.testedCount',false], ['hardware.airbags.rearSide',false],
      ['hardware.airbags.rearSide',0], ['hardware.bodyStructure.frontBumperMaterial','待核实'],
      ['price.note',''], ['price.msrpMin',NaN], ['price.msrpMin',Infinity], ['future.value','value'],
    ] as const) {
      const item = row({ [key]:value });
      for (const decision of ['same','scope','edited','held','proof'])
        expect(validMarks(item,[{ key, decision }])).toBe(false);
    }
    expect(validMarks(row({ [curtain]:'full','hardware.airbags.testedCount':null }),[
      same,{ key:'hardware.airbags.testedCount', decision:'held' },
    ])).toBe(true);
  });

  it('未知模板不能作收录依据，不能只靠旧链接重合误认追加项', () => {
    const beam = 'hardware.bodyStructure.frontBumperMaterial';
    const note = 'hardware.airbags.note';
    for (const [key, placeholder] of [
      [beam,'未知（待群友补充）'], [note,'未知（C-NCAP 公开接口未提供气囊明细，待群友补充）'],
    ]) {
      const sample = structuredClone(car);
      if (key === beam) sample.hardware.bodyStructure.frontBumperMaterial = placeholder;
      else sample.hardware.airbags.note = placeholder;
      const index = catalog.indexOf(car);
      try {
        catalog[index] = sample;
        for (const proposed of [placeholder,'合成更正']) {
          const item = row({ [key]:proposed });
          expect(comparisonRows(item)[0].choices).toEqual(['held']);
          for (const decision of ['same','scope','edited']) expect(validMarks(item,[{ key,decision }])).toBe(false);
        }
      } finally { catalog[index] = car; }
    }
    const oldAndNew = row({ referenceLinks:[...car.referenceLinks!,{ url:'https://www.miit.gov.cn/new',
      label:'合成新的来源', type:'official-spec' }] });
    expect(validMarks(oldAndNew,[{ key:'referenceLinks', decision:'scope' }])).toBe(false);
  });

  it('保留座位限定，来源对象键序不影响对照，后续增补的网页不能误报整份一致', () => {
    const key = 'hardware.seatbelts.rear.type';
    const item = row({ [key]:car.hardware.seatbelts.rear.type });
    expect(validMarks(item,[{ key, decision:'scope' }])).toBe(true);
    const links = car.referenceLinks!.map(l => Object.fromEntries(Object.entries(l).reverse()));
    expect(validMarks(row({ referenceLinks:links }),[{ key:'referenceLinks',decision:'same' }])).toBe(true);
    const partial = row({ referenceLinks:links.slice(0,1) });
    expect(comparisonRows(partial)[0].choices).toEqual(['scope','held']);
    expect(validMarks(partial,[{ key:'referenceLinks',decision:'scope' }])).toBe(true);
    expect(validMarks(partial,[{ key:'referenceLinks',decision:'same' }])).toBe(false);
  });

  it('通用预紧限力和已细分机构不能互相认作原稿收录', () => {
    const key = 'hardware.seatbelts.rear.type';
    const general = '预紧限力式（机构未细分）';
    const item = row({ [key]: general });
    expect(comparisonRows(item)[0].choices).toEqual(['held']);
    const index = catalog.indexOf(car);
    const current = structuredClone(car);
    current.hardware.seatbelts.rear.type = general;
    catalog[index] = current;
    try {
      expect(comparisonRows(item)[0].choices).toEqual(['same', 'scope', 'held']);
      for (const old of ['火药预紧限力', '待核实']) {
        expect(comparisonRows(row({ [key]: old }))[0].choices).toEqual(['held']);
      }
    } finally { catalog[index] = car; }
  });

  it('目录尚无对应气帘信息或资料图时，不能提前认定收录', () => {
    const position = catalog.indexOf(car);
    const old = structuredClone(car);
    old.hardware.airbags.curtainType = 'unknown';
    old.evidenceImages = [];
    try {
      catalog[position] = old;
      expect(validMarks(row({ [curtain]:'full' }), [same])).toBe(false);
      const item = row({});
      const image = car.evidenceImages![0];
      item.payload.images = [{ usage:'gallery', photo:crypto.randomUUID(),
        caption:image.caption, category:image.category!, source:image.source! }];
      expect(validMarks(item,[{ key:'image.0', decision:'same', publishedIndex:0 }])).toBe(false);
    } finally { catalog[position] = car; }
  });

  it('历史多行图注可对照，仍须逐字核对，来源不允许换行', () => {
    const item = row({});
    const picture = {usage:'gallery' as const,category:'other' as const,photo:crypto.randomUUID(),
      caption:'合成\n图注',source:'合成署名'};
    item.payload.images = [picture];
    expect(comparisonRows(item)[0]?.proposed).toBe(picture.caption);
    expect(validMarks(item,[{key:'image.0',decision:'same',publishedIndex:0}])).toBe(false);
    item.payload.images = [{...picture,source:'合成\n署名'}];
    expect(comparisonRows(item)).toHaveLength(0);
  });

  it('图号从零开始仍可选择，必须一图一项，原署名和用途不可替换', () => {
    const item = row({});
    const photo = car.evidenceImages![0];
    const picture = { usage:'gallery' as const, caption:photo.caption, category:photo.category!,
      photo:crypto.randomUUID(), source:photo.source! };
    const mark = { key:'image.0', decision:'same', publishedIndex:0 };
    item.payload.images = [picture];
    expect(validMarks(item,[mark])).toBe(true);
    expect(validMarks({ ...item, imagesRestricted:true },[mark])).toBe(false);
    for (const publishedIndex of [false, '0', null, 0.5, -1, 233])
      expect(validMarks(item,[{ ...mark,publishedIndex }])).toBe(false);
    item.payload.images = [picture,{ ...picture,photo:crypto.randomUUID() }];
    expect(validMarks(item,[mark,{ ...mark,key:'image.1' }])).toBe(false);
    expect(validMarks(item,[mark,{ key:'image.1',decision:'held' }])).toBe(true);
    item.payload.images = [{ ...picture,source:'其他署名' }];
    expect(validMarks(item,[{ ...mark,decision:'edited' }])).toBe(false);
    item.payload.images = [{ ...picture,usage:'proof' }];
    expect(validMarks(item,[mark])).toBe(false);
    item.payload.images = [{ ...picture,index:99 }];
    expect(comparisonRows(item)).toHaveLength(0);
  });
});
