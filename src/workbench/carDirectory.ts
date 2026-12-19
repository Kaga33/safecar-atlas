import type { CarModel } from '../types/car';

export type DirectoryCar = Pick<CarModel, 'id' | 'brand' | 'model' | 'bodyType' | 'energyType' | 'code' | 'keywords' | 'verificationStatus'>;
export type DirectoryFilter = 'all' | 'verified' | 'pending';

// The first alias also determines the index letter. Never infer a model year from an ID.
const aliases: Record<string, string> = {
  smart: 'smart', 东风奕派: 'dongfengyipai dfyp', 丰田: 'fengtian ft toyota',
  乐道: 'ledao ld onvo', 享界: 'xiangjie xj stelato', 传祺: 'chuanqi cq trumpchi',
  凯迪拉克: 'kaidilake kdlk cadillac', 别克: 'bieke bk buick', 吉利: 'jili jl geely',
  吉利银河: 'jiliyinhe jlyh yinhe yh galaxy', 哈弗: 'hafu hf haval', 坦克: 'tanke tk tank',
  大众: 'dazhong dz volkswagen vw', 大通: 'datong dt maxus', 奇瑞风云: 'qiruifengyun qrfy chery',
  奔驰: 'benchi bc benz mercedes', 奥迪: 'aodi ad audi', 宝马: 'baoma bm bmw',
  宝骏: 'baojun bj', 小米: 'xiaomi xm', 小鹏: 'xiaopeng xp xpeng', 尚界: 'shangjie sj',
  岚图: 'lantu lt voyah', 方程豹: 'fangchengbao fcb', 日产: 'richan rc nissan',
  昊铂: 'haobo hb hyper', 星途: 'xingtu xt exeed', 智己: 'zhiji zj im', 智界: 'zhijie zj luxeed',
  本田: 'bentian bt honda', 极氪: 'jike jk zeekr', 极狐: 'jihu jh arcfox', 极石: 'jishi js',
  林肯: 'linken lk lincoln', 欧拉: 'oula ol ora', 比亚迪: 'biyadi byd', 江淮: 'jianghuai jh jac',
  沃尔沃: 'woerwo wew volvo', 深蓝: 'shenlan sl deepal', 特斯拉: 'tesila tsl tesla',
  现代: 'xiandai xd hyundai', 理想: 'lixiang lx liauto', 福特: 'fute ft ford',
  红旗: 'hongqi hq', 翼真: 'yizhen yz levc', 腾势: 'tengshi ts denza',
  萤火虫: 'yinghuochong yhc firefly', 蔚来: 'weilai wl nio', 起亚: 'qiya qy kia',
  长安: 'changan ca', 长安启源: 'changanqiyuan caqy qiyuan qy', 问界: 'wenjie wj aito',
  阿维塔: 'aweita awt avatr', 零跑: 'lingpao lp leapmotor', 领克: 'lingke lk lynk',
  马自达: 'mazida mzd mazda', 魏牌: 'weipai wp wey',
};
const collator = new Intl.Collator('zh-Hans-CN-u-co-pinyin', { numeric: true });
const fold = (s: string) => s.normalize('NFKC').toLowerCase().replace(/[\s-]/g, '');
export const brandAliases = (brand: string) => Object.hasOwn(aliases, brand) ? aliases[brand].split(' ') : [];
const yearSuffix = /[（(](\d{4})款[）)]$/;

export function carTitle({ brand, model }: Pick<DirectoryCar, 'brand' | 'model'>) {
  if (brand === '吉利银河' && model.startsWith('银河 ')) return brand + model.slice('银河'.length);
  return model === brand || model.startsWith(brand + ' ') ? model : brand + ' ' + model;
}

function sortName(car: DirectoryCar) {
  return carTitle(car).replace(yearSuffix, '');
}

export function groupCars<T extends DirectoryCar>(cars: readonly T[], query: string, filter: DirectoryFilter) {
  const tokens = query.normalize('NFKC').trim().split(/\s+/).map(fold).filter(Boolean);
  const groups = new Map<string, T[]>();
  for (const car of cars) {
    if (filter !== 'all' && (filter === 'verified') !== (car.verificationStatus === 'community-verified')) continue;
    const names = brandAliases(car.brand);
    const title = carTitle(car);
    const raw = fold(title);
    const prefix = fold(car.brand);
    const model = raw.startsWith(prefix) ? raw.slice(prefix.length) : raw;
    const fields = [title, car.model, car.id, car.code, ...car.keywords].map(fold);
    if (!tokens.every(t => fields.some(f => f.includes(t)) ||
      names.some(a => t === a || (t.startsWith(a) && model.startsWith(t.slice(a.length)))))) continue;
    if (!groups.has(car.brand)) groups.set(car.brand, []);
    groups.get(car.brand)!.push(car);
  }
  return Array.from(groups, ([brand, entries]) => ({
    brand,
    letter: brandAliases(brand)[0]?.[0].toUpperCase() ?? '#',
    entries: entries.sort((a, b) =>
      collator.compare(sortName(a), sortName(b)) ||
      Number(b.model.match(yearSuffix)?.[1] ?? 0) - Number(a.model.match(yearSuffix)?.[1] ?? 0) ||
      collator.compare(a.id, b.id)),
  })).sort((a, b) => a.letter.localeCompare(b.letter) || collator.compare(a.brand, b.brand));
}
