import { createHash } from 'node:crypto';
import { readFileSync } from 'node:fs';
import { renderToStaticMarkup } from 'react-dom/server';
import { describe, expect, it } from 'vitest';
import active from 'virtual:active-catalog';
import { CarSilhouette } from '../../components/CarSilhouette';
import { carCover } from '../../config/illustrations';
import { checkIllustrations, firstCover, publicImages } from '../../config/publicCatalog';
import type { CarModel } from '../../types/car';

const find = (id: string) => active.cars.find(car => car.id === id)!;
const toyota = find('toyota-corolla-l-18-hev');
const haval = find('haval-big-dog-2026');
const render = (car: CarModel) => renderToStaticMarkup(<CarSilhouette compact car={car} />);

describe('已核准的主站插画封面', () => {
  it('只有两个准确的档案编号使用插画，保留原档案与资料图', () => {
    expect(active.cars.filter(c => carCover(c).kind === 'illustration').map(c => c.id).sort())
      .toEqual([haval.id, toyota.id]);
    expect(toyota.imageUrl).toBeNull();
    expect(haval.imageUrl).toBe('/images/cars/haval-big-dog-2026.webp');
    const files = publicImages(active.cars);
    expect(files.has(haval.imageUrl!.slice(1))).toBe(false);
    for (const car of active.cars) {
      for (const evidence of car.evidenceImages ?? [])
        expect(files.has(evidence.url.split('?')[0].slice(1))).toBe(true);
    }
    for (const car of [toyota, haval]) {
      const cover = carCover(car);
      const path = 'images/cars/' + car.id + '-illustration.webp';
      expect(cover.url).toBe('/' + path);
      expect(files.has(path)).toBe(true);
      const bytes = readFileSync('public/' + path);
      expect(createHash('sha256').update(bytes).digest('hex')).toBe(cover.sha256);
      expect(publicImages(active.cars.filter(c => c.id !== car.id)).has(path)).toBe(false);
    }
  });

  it('主卡和原档案查询分别标明插画、普通参考图与缺图轮廓', () => {
    for (const car of [toyota, haval]) {
      const markup = render(car);
      expect(markup).toContain('AI 生成示意图');
      expect(markup).toContain('src="' + carCover(car).url + '"');
      expect(markup).toContain('h-[128px]');
      expect(markup).not.toContain('车型参考图');
      expect(markup).not.toContain('通用轮廓示意');
    }
    for (const car of [find('haval-big-dog-plus-2026'), find('toyota-corolla-2019')]) {
      expect(carCover(car)).toEqual({ kind: 'reference', url: car.imageUrl });
      expect(render(car)).toContain('车型参考图');
      expect(render(car)).not.toContain('AI 生成示意图');
    }
    const unknown = { ...toyota, id: toyota.id + '-other' };
    expect(render(unknown)).toContain('通用轮廓示意');
    expect(publicImages([unknown]).size).toBe(0);
  });

  it('拒绝串图和替换，普通封面不参与插画核对', () => {
    expect(() => checkIllustrations([haval], () => carCover(toyota).sha256!)).toThrow(haval.id);
    expect(() => checkIllustrations([toyota], () => '0'.repeat(64))).toThrow(toyota.id);
    checkIllustrations([find('haval-big-dog-plus-2026')], () => { throw Error('不应读取普通封面'); });
  });

  it('首图预取与实际卡片一致，未核验投稿不会触发预取', () => {
    expect(firstCover([haval])).toBe(carCover(haval).url);
    expect(firstCover([toyota])).toBeUndefined();
  });

  it('不能借用插画作为实拍或证据，也不能借插画隐藏不合法的原图路径', () => {
    const url = carCover(haval).url!;
    const other = find('haval-big-dog-plus-2026');
    expect(() => publicImages([{ ...other, imageUrl: url + '?v=4' }])).toThrow();
    expect(() => publicImages([{ ...other, evidenceImages: [{ ...haval.evidenceImages![0], url }] }])).toThrow();
    expect(() => publicImages([{ ...haval, imageUrl: '/images/cars/../x.webp' }])).toThrow();
  });
});
