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
const gt7Id = 'aistaland-gt7-2026';
const reviewed = active.cars.filter(car => carCover(car).kind === 'illustration');
const unlisted = (car: CarModel) => ({ ...car, id: car.id + '-other' });
const render = (car: CarModel) => renderToStaticMarkup(<CarSilhouette compact car={car} />);

describe('已核准的主站插画封面', () => {
  it('按核准的档案编号使用独立插画，保留原档案与资料图', () => {
    expect(reviewed.filter(car => car.id !== gt7Id)).toHaveLength(156);
    expect(reviewed).toHaveLength(157);
    expect(new Set(reviewed.map(car => carCover(car).sha256)).size).toBe(reviewed.length);
    expect(toyota.imageUrl).toBeNull();
    expect(haval.imageUrl).toBe('/images/cars/haval-big-dog-2026.webp');
    const files = publicImages(active.cars);
    expect(files.has(haval.imageUrl!.slice(1))).toBe(false);
    for (const car of active.cars) {
      for (const evidence of car.evidenceImages ?? [])
        expect(files.has(evidence.url.split('?')[0].slice(1))).toBe(true);
    }
    for (const car of reviewed) {
      const cover = carCover(car);
      if (car.imageUrl) expect(files.has(car.imageUrl.split('?')[0].slice(1))).toBe(false);
      const path = 'images/cars/' + car.id + '-illustration.webp';
      expect(cover.url).toBe('/' + path);
      expect(files.has(path)).toBe(true);
      const bytes = readFileSync('public/' + path);
      expect(createHash('sha256').update(bytes).digest('hex')).toBe(cover.sha256);
      expect(publicImages(active.cars.filter(c => c.id !== car.id)).has(path)).toBe(false);
    }
  });

  it('主卡和原档案查询分别标明插画、普通参考图与缺图轮廓', () => {
    for (const car of reviewed) {
      const markup = render(car);
      expect(markup).toContain('AI 生成示意图');
      expect(markup).toContain('src="' + carCover(car).url + '"');
      expect(markup).toContain('h-[128px]');
      expect(markup).not.toContain('车型参考图');
      expect(markup).not.toContain('通用轮廓示意');
    }
    for (const car of [unlisted(find('haval-big-dog-plus-2026')), unlisted(find('toyota-corolla-2019'))]) {
      expect(carCover(car)).toEqual({ kind: 'reference', url: car.imageUrl });
      expect(render(car)).toContain('车型参考图');
      expect(render(car)).not.toContain('AI 生成示意图');
    }
    const unknown = unlisted(toyota);
    expect(render(unknown)).toContain('通用轮廓示意');
    expect(publicImages([unknown]).size).toBe(0);
  });

  it('拒绝串图和替换，普通封面不参与插画核对', () => {
    expect(() => checkIllustrations([haval], () => carCover(toyota).sha256!)).toThrow(haval.id);
    expect(() => checkIllustrations([toyota], () => '0'.repeat(64))).toThrow(toyota.id);
    checkIllustrations([unlisted(haval)], () => { throw Error('不应读取普通封面'); });
  });

  it('相近车型和同车系不同年款保持各自的封面，陌生编号不借用插画', () => {
    for (const [a, b] of [
      ['nissan-sylphy-2024', 'nissan-sylphy-gen15-16'],
      ['toyota-rav4-gen6-20', 'toyota-wildlander-gen2-20'],
      ['vw-lavida-xr-2023', 'vw-lavida-pro-2026'],
      ['haval-big-dog-2026', 'haval-big-dog-plus-2026'],
      ['toyota-corolla-l-18-hev', 'toyota-corolla-2019'],
      ['vw-sagitar-s-2026', 'vw-sagitar-l-2026'],
    ]) {
      const car = find(a);
      const other = find(b);
      expect(carCover(car).kind).toBe('illustration');
      expect(carCover(other).kind).toBe('illustration');
      expect(() => checkIllustrations([car], () => carCover(other).sha256!)).toThrow(a);
      expect(carCover(unlisted(car))).toEqual({ kind: 'reference', url: car.imageUrl });
    }
  });

  it('第 15 代轩逸与换代威兰达保留空的原图字段，同名未登记版本显示通用轮廓', () => {
    for (const id of ['nissan-sylphy-gen15-16', 'toyota-wildlander-gen2-20']) {
      const car = find(id);
      expect(car.imageUrl).toBeNull();
      expect(carCover(car).url).toBe('/images/cars/' + id + '-illustration.webp');
      expect(render(car)).toContain('AI 生成示意图');
      expect(render(unlisted(car))).toContain('通用轮廓示意');
    }
  });

  it('启境 GT7 纯电只用核准插画，其他版本不继承，近似车型不得串图', () => {
    const gt7 = find(gt7Id);
    expect(gt7.imageUrl).toBeNull();
    expect(carCover(gt7)).toEqual({
      kind: 'illustration',
      url: '/images/cars/aistaland-gt7-2026-illustration.webp',
      sha256: 'af7180801603b38dfcd19be727e616f406ca886eb22b3b30e038c8d6bf3fb591',
    });
    expect(render(gt7)).toContain('AI 生成示意图');
    expect(render(unlisted(gt7))).toContain('通用轮廓示意');
    const other = carCover(find('shangjie-z7-2026'));
    expect(other.kind).toBe('illustration');
    expect(() => checkIllustrations([gt7], () => other.sha256!)).toThrow(gt7Id);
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
