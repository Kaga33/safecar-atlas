import type { CarModel } from '../types/car';
import { isActiveCar } from '../utils/catalogVisibility';

// Questions for this batch of domestic records, never assertions or draft field values.
const topics = new Map([
  ['leapmotor-c16-2024', '分开核对增程和纯电入门版的气帘覆盖范围、二排安全带预紧与限力。'],
  ['aito-m9-2024', '按动力和座位数核对远端侧气囊与前排中间气囊是否指同一项，再查各排安全带。'],
  ['vw-passat-2024', '对照 380TSI 龙运版和龙耀版，核对后排侧气囊、气囊总数及各座位安全带。'],
  ['li-auto-l6-2024', '先查 Pro 版各座位的安全带预紧方式和限力配置。'],
  ['xiaomi-su7-2024', '核对对应年款前排是否双预紧，再查二排预紧方式和动态锁舌。'],
  ['volvo-xc60-2024', '按生产日期核对国产 B5 前排主动预紧、二排外侧和中间座位的安全带与锁舌。'],
  ['geely-galaxy-e5-2024', '分开核对 440 公里和 530 公里各款的安全带、动态锁舌和前排中间气囊。'],
  ['zeekr-001-2024', '核对国内对应版本的前排远端气囊、各排预紧方式和二排动态锁舌。'],
  ['tesla-model-y-2024', '按国产年款核对二排外侧与中间座位的安全带预紧和限力方式。'],
  ['geely-xingyue-l-2024', '单独核对长风版前后排安全带预紧、限力和动态锁舌。'],
  ['bmw-3-series-2024', '按生产月份查国产长轴版前排主动收紧、后排预紧限力及动态锁舌，区分选装包。'],
  ['byd-seagull-2024', '分开核对荣耀版 305 公里入门款和 405 公里飞翔版的侧气囊、气囊总数及主动安全。'],
]);

// Use the catalog snapshot only. A proposal, even a complete one, cannot qualify another car.
export function reviewPriorities(cars: readonly CarModel[]): ReadonlyMap<string, string> {
  const current = new Map<string, string>();
  for (const car of cars) {
    const topic = topics.get(car.id);
    // These specific follow-ups depend on the original report. A new
    // untested submission may be listed without inheriting such a prompt.
    if (!topic || car.verificationStatus !== 'unverified' || !car.crashTests.length || !isActiveCar(car)) continue;
    const { airbags, seatbelts } = car.hardware;
    const summary = car.groupAdvice.oneLiner.trim();
    if (!Number.isInteger(airbags.baseCount) || airbags.baseCount <= 0 ||
        [seatbelts.front, seatbelts.rear].some(row => !row.type || row.type === '待核实') ||
        !summary || summary.includes('待群友补充')) continue;
    if (airbags.baseCount >= 6 && airbags.baseCount === airbags.testedCount && !airbags.curtainStandard &&
        !['short', 'high-trim-only', 'none'].includes(airbags.curtainType ?? '')) continue;
    const { msrpMin, note } = car.price;
    if (!Number.isFinite(msrpMin) || msrpMin < 0 || (msrpMin === 0 && !note?.trim())) continue;
    current.set(car.id, topic);
  }
  return current;
}
