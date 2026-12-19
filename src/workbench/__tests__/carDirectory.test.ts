import { describe, expect, it } from 'vitest';
import { carTitle, groupCars, type DirectoryCar } from '../carDirectory';

function vehicle(brand: string, model: string, id: string, verified = false): DirectoryCar {
  return { bodyType: 'sedan', energyType: 'ev', brand, model, id, code: 'code-' + id, keywords: ['测试词'],
    verificationStatus: verified ? 'community-verified' : 'unverified' };
}
const cars = [
  vehicle('零跑', '零跑 C16', 'c16', true), vehicle('本田', 'P7', 'hp7'),
  vehicle('零跑', 'C10', 'c10'), vehicle('小鹏', 'P7', 'xp7'), vehicle('比亚迪', '汉', 'han'),
];
describe('工作台车型库', () => {
  it('按品牌聚合、自然排序，保留原始名称和输入顺序', () => {
    const source = structuredClone(cars);
    const groups = groupCars(cars, '', 'all');
    expect(groups.flatMap(g => g.entries.map(c => c.id))).toEqual(['hp7', 'han', 'c10', 'c16', 'xp7']);
    expect(carTitle(cars[0])).toBe('零跑 C16');
    expect(cars).toEqual(source);
  });
  it('区分同名车型，按品牌拼音、车名、型号和关键词匹配', () => {
    for (const q of ['lingpao c16', '零跑Ｃ１６', 'lpC16', 'code-c16', '测试词 零跑 c16']) {
      expect(groupCars(cars, q, 'all').flatMap(g => g.entries)).toEqual([cars[0]]);
    }
    expect(groupCars(cars, 'p7', 'all')).toHaveLength(2);
    expect(groupCars(cars, 'BYD 汉', 'all')[0].entries).toEqual([cars[4]]);
    expect(groupCars(cars, 'lp', 'all')[0].entries).toHaveLength(2);
  });
  it('叠加核验筛选并处理空结果', () => {
    expect(groupCars(cars, '', 'verified')[0].entries).toEqual([cars[0]]);
    expect(groupCars(cars, 'C16', 'pending')).toEqual([]);
    expect(groupCars([], '', 'all')).toEqual([]);
  });
  it('吉利银河不重复显示银河，保留车型原名和品牌别名搜索', () => {
    const car = vehicle('吉利银河', '银河 E5', 'e5');
    expect(carTitle(car)).toBe('吉利银河 E5');
    for (const q of ['吉利银河E5', '银河 E5', 'galaxyE5', 'jlyhE5']) {
      expect(groupCars([car], q, 'pending')[0].entries).toEqual([car]);
    }
    expect(car.model).toBe('银河 E5');
    expect(carTitle({ brand: '其他品牌', model: '银河 E5' })).toBe('其他品牌 银河 E5');
  });
  it('仅按明确标注的年款排序，未知品牌可选，保留版本信息', () => {
    const rows = ['甲', '甲（2022款）', '甲（2024款）'].map((m,i) => vehicle('新品牌', m, 'v' + (2027-i)));
    const group = groupCars(rows, '', 'all')[0];
    expect(group.letter).toBe('#');
    expect(group.entries).toEqual([rows[2], rows[1], rows[0]]);
    expect(carTitle(rows[1])).toBe('新品牌 甲（2022款）');
  });
});
