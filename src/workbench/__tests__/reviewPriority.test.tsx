import { renderToStaticMarkup } from 'react-dom/server';
import { describe, expect, it } from 'vitest';
import { CarPicker } from '../components/CarPicker';
import { catalog } from '../teamContract';
import { groupCars } from '../carDirectory';

describe('撤下固定优先复核清单', () => {
  it('普通修订、历史报告选车都不再展示旧入口', () => {
    const onPick = () => { throw new Error('选车前不写入'); };
    for (const picker of [<CarPicker cars={catalog} onPick={onPick}/>, <CarPicker history cars={catalog} onPick={onPick}/>]) {
      const html = renderToStaticMarkup(picker);
      expect(html).not.toMatch(/优先复核|车型补充建议/);
      expect(html).toContain('待核验');
      expect(html).toContain('已核验');
      expect(html).toContain('选择车型');
    }
  });
  it('之前推荐的车型仍可从普通待核验目录找到', () => {
    const car = catalog.find(v => v.id === 'leapmotor-c16-2024')!;
    const before = JSON.stringify(car);
    const pending = groupCars([car], 'C16', 'pending');
    expect(pending.flatMap(g=>g.entries).map(e=>e.id)).toEqual([car.id]);
    expect(JSON.stringify(car)).toBe(before);
  });
});
