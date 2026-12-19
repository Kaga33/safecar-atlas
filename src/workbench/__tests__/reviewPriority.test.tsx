import { renderToStaticMarkup } from 'react-dom/server';
import { describe, expect, it } from 'vitest';
import data from '../../data/cars.json';
import type { CarCatalogData } from '../../types/car';
import { CarPicker } from '../components/CarPicker';
import { PriorityOverview } from '../components/ReviewPriority';
import { reviewPriorities } from '../reviewPriority';

// Keep the rules testable when real cars are verified or removed.
function fixture(id = 'vw-passat-2024') {
  const car = structuredClone((data as CarCatalogData).cars.find(c => c.crashTests.length)!);
  car.id = id;
  car.model = '合成车型';
  car.verificationStatus = 'unverified';
  car.groupAdvice.oneLiner = '合成摘要';
  car.price = { msrpMin: 10, msrpMax: 20 };
  Object.assign(car.hardware.airbags, { baseCount: 6, testedCount: 6, curtainStandard: true });
  car.hardware.seatbelts.front.type = car.hardware.seatbelts.rear.type = '普通锁止式';
  return car;
}

describe('工作台优先复核', () => {
  it('只按当前待核验原车给出问题，不给同名、同年款或已核验车继承', () => {
    const car = fixture();
    const input = [car, fixture('different-id'), fixture('aito-m9-2024')];
    const original = structuredClone(input);
    const topics = reviewPriorities(input);
    expect([...topics.keys()]).toEqual([car.id, 'aito-m9-2024']);
    expect(topics.get(car.id)).toContain('龙运版');
    expect(topics.get('aito-m9-2024')).toContain('远端侧气囊');
    expect(input).toEqual(original);
    expect(reviewPriorities([{ ...car, verificationStatus: 'community-verified' }]).size).toBe(0);
    expect(reviewPriorities([{ ...car, crashTests: [] }]).size).toBe(0);
  });

  it('最低配、两排带型、摘要、气帘或价格依据缺失时退出清单', () => {
    const incomplete = [
      ...[0, -1, 6.5, NaN, Infinity, true].map(value => {
        const car = fixture();
        Object.assign(car.hardware.airbags, { baseCount: value });
        return car;
      }),
      ...(['front', 'rear'] as const).map(row => {
        const car = fixture();
        car.hardware.seatbelts[row].type = '待核实';
        return car;
      }),
      ...['  ', '未知（待群友补充）'].map(text => {
        const car = fixture();
        car.groupAdvice.oneLiner = text;
        return car;
      }),
    ];
    const curtain = fixture();
    Object.assign(curtain.hardware.airbags, { curtainStandard: false, curtainType: 'unknown' });
    const price = fixture();
    Object.assign(price.price, { msrpMin: 0, note: '  ' });
    for (const car of [...incomplete, curtain, price]) expect(reviewPriorities([car]).size).toBe(0);
    curtain.hardware.airbags.curtainType = 'short';
    price.price.note = '合成价格说明';
    expect(reviewPriorities([curtain]).size).toBe(1);
    expect(reviewPriorities([price]).size).toBe(1);
    for (const msrpMin of [false, true, -1, NaN, Infinity]) {
      Object.assign(price.price, { msrpMin });
      expect(reviewPriorities([price]).size).toBe(0);
    }
  });

  it('只给车型修订提供入口，站长清单没有选车和写入控件', () => {
    const cars = [fixture(), fixture('unrelated')];
    const priorities = reviewPriorities(cars);
    const onPick = () => { throw new Error('打开入口不得写入草稿'); };
    const edit = renderToStaticMarkup(<CarPicker cars={cars} onPick={onPick} priorities={priorities} />);
    expect(edit).toContain('优先复核');
    expect(edit).toContain('1 台');
    for (const picker of [
      <CarPicker cars={cars} onPick={onPick} />,
      <CarPicker history cars={cars} onPick={onPick} />,
      <CarPicker cars={cars} onPick={onPick} priorities={new Map()} />,
    ]) expect(renderToStaticMarkup(picker)).not.toContain('优先复核');
    const owner = renderToStaticMarkup(<PriorityOverview cars={cars} priorities={priorities} />);
    expect(owner).toContain('龙耀版');
    expect(owner).not.toMatch(/<(?:button|form|input|a)\b/);
    expect(renderToStaticMarkup(<PriorityOverview cars={[]} priorities={new Map()} />)).toBe('');
  });
});
