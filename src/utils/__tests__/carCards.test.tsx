import { renderToStaticMarkup as render } from 'react-dom/server';
import { describe, expect, it } from 'vitest';
import { CarCard, CarSummary } from '../../components/CarCard';
import { CarDetailDrawer } from '../../components/CarDetailDrawer';
import type { CarModel } from '../../types/car';
import { isActiveCar } from '../catalogVisibility';
import { getPrimaryCrashTest, isOverseasAgency } from '../carFilters';
import { baseAirbagCount, reviewed } from '../hardwareDisplay';
import { testedTrimLines } from '../cardSummary';
import { cars } from './catalogCohort';

const noop = () => {};
const props = { isCompared: false, compareFull: false, onToggleCompare: noop };
const card = (car: CarModel) => render(<CarCard {...props} car={car} onOpenDetail={noop} />);
const drawer = (car: CarModel) => render(<CarDetailDrawer {...props} car={car} onClose={noop} />);
const visible = (html: string) => html.replace(/<dialog\b[^>]*>[\s\S]*?<\/dialog>/g, '').replace(/<[^>]*>/g, '');
const sample = (id: string) => structuredClone(cars.find(car => car.id === id)!);

describe('主站紧凑车型卡片', () => {
  it('实测配置先列年款和款名，只有连续同名的不同型号合并计数，原文完整保留', () => {
    const car = sample('vw-lavida-xr-2023');
    const test = getPrimaryCrashTest(car)!;
    test.testedTrim = 'AB1234/A （2023款 基础版） / AB1234B（2023款 特别版） / AB1234C（2023款 特别版）';
    for (const html of [card(car), render(<CarSummary car={car} />)]) {
      const text = visible(html);
      expect(text).toContain('实测版本2023款 基础版2023款 特别版（2 个型号）');
      expect(text).not.toContain('AB1234');
      expect(text).toContain(test.protocolVersion);
      expect(text).toContain('测试范围' + test.trimWarning);
      expect(text).toContain('低速耐撞与维修');
      expect(text).toContain('术语说明');
      expect(html).toContain(test.testedTrim);
    }
    const cover = visible(card(car));
    expect(cover).toContain('C-IASI · ' + test.testYear);
    expect(cover.indexOf('C-IASI · ' + test.testYear)).toBeLessThan(cover.indexOf(car.code));
  });

  it('同型不同配置、型号内斜杠、嵌套括号和未识别的送测原文不混用', () => {
    const raw = 'AB1234/X（2023款 A（含包）） / AB1234/X（B） / AB1234Y（2023款 A（含包））';
    expect(testedTrimLines(raw).map(line => line.name)).toEqual(['2023款 A（含包）', 'B', '2023款 A（含包）']);
    for (const text of ['未登记型号（两驱）', '美规 2024 Example /SUV', '2024款（纯电）', 'AB1234（A）（改款）']) {
      expect(testedTrimLines(text).map(line => line.name)).toEqual([text]);
    }
  });

  it('仅已核实的有效数量差异可直接强调，不能猜测缺少的部件或推断送测配置', () => {
    const car = sample('haval-big-dog-2026');
    const hardware = () => visible(card(car)).split('安全硬件')[1].split('买前留意')[0];
    expect(hardware()).toContain('已确认差异');
    expect(hardware()).not.toMatch(/送测车|未配备/);
    car.hardware.airbags.testedCount = car.hardware.airbags.baseCount;
    expect(hardware()).not.toContain('已确认差异');
    car.hardware.airbags.testedCount = 8;
    for (const n of [0, -1, NaN, Infinity]) {
      car.hardware.airbags.baseCount = n;
      expect(hardware()).not.toContain('已确认差异');
    }
    car.hardware.airbags.baseCount = 4;
    car.verificationStatus = 'unverified';
    expect(hardware()).not.toContain('已确认差异');
    expect(hardware()).toContain('4 个（待核实）');
    car.verificationStatus = 'community-verified';
    car.dataSourceType = 'trim-inferred';
    expect(hardware()).not.toContain('已确认差异');
  });

  it('现有在售档案共用简版，保留原始资料、报告范围和待核验提示', () => {
    for (const car of cars.filter(isActiveCar)) {
      const copy = structuredClone(car);
      const text = visible(card(car));
      expect(text.includes('买前留意'), car.id).toBe(car.groupAdvice.pitfalls.length > 0);
      expect(text).toContain('最低配气囊' + baseAirbagCount(car));
      expect(text).toContain(reviewed(car) ? '选购提示' : '待复核线索');
      const test = getPrimaryCrashTest(car);
      if (!test) expect(text).toContain('暂未收录对应碰撞成绩');
      if (test && isOverseasAgency(test.agency)) expect(text).toContain('海外测试');
      for (const row of Object.values(car.hardware.seatbelts)) {
        if (row.trimWarning) expect(text).toContain(row.trimWarning);
      }
      expect(car).toEqual(copy);
    }
  });

  it('只取本车现有的提醒，待核验与版本查询也能查看完整原文', () => {
    const car = sample('vw-passat-2024');
    car.groupAdvice.pitfalls = ['第一条提示', '第二条提示', '第三条原文'];
    const text = visible(card(car));
    expect(text).toContain('待复核');
    expect(text).toContain('第一条提示');
    expect(text).toContain('第二条提示');
    expect(text).not.toContain('第三条原文');
    expect(text).toContain('全部 3 条');
    expect(visible(render(<CarSummary car={car} />))).toContain('第二条提示');
    for (const value of [...car.groupAdvice.pitfalls, car.groupAdvice.oneLiner, car.groupAdvice.recommendedTrim]) {
      expect(drawer(car)).toContain(value);
      expect(card(car)).toContain(value);
    }
    car.groupAdvice.pitfalls = [];
    expect(visible(card(car))).not.toContain('买前留意');
  });

  it('卡片和详情不列钢材比例，原字段、来源、亮点和气帘限定仍在', () => {
    const car = sample('haval-big-dog-2026');
    car.hardware.bodyStructure.highStrengthSteelRatio = 80.12;
    car.hardware.bodyStructure.hotFormedSteelRatio = 17.34;
    car.groupAdvice.highlights = ['保留有依据的热成型钢部位说明'];
    car.safetyTags.push('high-strength-steel-80');
    const copy = structuredClone(car);
    for (const html of [card(car), drawer(car)]) {
      expect(html).not.toMatch(/80\.12%|17\.34%|高强钢铝|热成型钢占比|高强度钢（或钢铝）占比/);
    }
    const details = drawer(car);
    expect(details).toContain(car.groupAdvice.highlights[0]);
    expect(details).toContain(car.referenceLinks![0].label);
    expect(car).toEqual(copy);
    car.hardware.airbags.curtainType = 'short';
    car.safetyTags = car.safetyTags.filter(tag => tag !== 'standard-curtain-airbag');
    expect(visible(card(car))).toContain('短气帘');
    expect(card(car)).not.toContain('class="card-standard"');
  });

  it('简短的版本建议来自已核验档案，保留完整概述和版本建议，待复核档案不直接推荐', () => {
    const car = sample('haval-big-dog-2026');
    car.groupAdvice.oneLiner = '原档案的第一句和补充说明都保留。';
    car.groupAdvice.recommendedTrim = '原版本建议';
    expect(visible(card(car))).toContain('原版本建议');
    expect(card(car)).toContain(car.groupAdvice.oneLiner);
    car.verificationStatus = 'unverified';
    expect(visible(card(car))).toContain(car.groupAdvice.oneLiner);
    expect(visible(card(car))).not.toContain('原版本建议');
    expect(card(car)).toContain('原版本建议');
    car.verificationStatus = 'community-verified';
    car.groupAdvice.recommendedTrim = '待群友补充';
    expect(visible(card(car))).toContain(car.groupAdvice.oneLiner);
  });

  it('气帘分版本、仅高配、记录冲突和明确缺席分别呈现，不拿占位值作结论', () => {
    const car = sample('haval-big-dog-2026');
    const curtain = () => visible(card(car)).split('侧气帘').at(1)?.split('前排安全带')[0];
    expect(curtain()).toBe('分版本');
    expect(card(car)).toContain(car.hardware.airbags.note);
    car.hardware.airbags.curtainType = 'high-trim-only';
    expect(curtain()).toBe('仅高配');
    car.hardware.airbags.curtainType = 'none';
    expect(curtain()).toBe('确认未配备');
    car.hardware.airbags.curtainStandard = true;
    expect(curtain()).toContain('冲突');
    expect(card(car)).not.toContain('class="card-standard"');
    car.hardware.airbags.curtainStandard = false;
    delete car.hardware.airbags.curtainType;
    expect(curtain()).not.toBe('确认未配备');
  });

  it('卡片只写约束方式，按明确座位标识后排，详情保留具体预紧机构', () => {
    const car = sample('haval-big-dog-2026');
    const hardware = () => visible(card(car)).split('安全硬件')[1].split('买前留意')[0];
    expect(hardware()).toContain('双预紧限力');
    expect(hardware()).toContain('后排两侧');
    expect(hardware()).not.toMatch(/火药|电机|动态锁舌/);
    expect(drawer(car)).toContain('火药双预紧限力');
    car.hardware.seatbelts.front.type = '电机预紧限力';
    car.hardware.seatbelts.rear.note = '后排中间位及两侧具体配置待核实。';
    expect(hardware()).toContain('预紧限力');
    expect(hardware()).not.toMatch(/火药|电机|双预紧|后排两侧/);
    expect(drawer(car)).toContain('电机预紧限力');
    car.hardware.seatbelts.rear.note = '后排两侧预紧范围待核实。';
    expect(hardware()).not.toContain('后排两侧');
    car.hardware.seatbelts.front.trimWarning = '最低配例外，以配置表为准';
    expect(hardware()).toContain('按配置区分');
    expect(hardware()).toContain('最低配例外');
  });

  it('紧凑资料卡只用本车已有说明，原注替换后不沿用此前的年款和来源', () => {
    const car = sample('haval-big-dog-2026');
    expect(visible(card(car))).toContain('2026 款 · 硬件档案');
    expect(visible(card(car))).toContain('依据 2026 款官方配置表及安全解析整理');
    expect(card(car)).toContain(car.dataSourceNote);
    car.dataSourceNote = '本档依据手册，年款另核。';
    const text = visible(card(car));
    expect(text).toContain(car.dataSourceNote);
    expect(text).not.toContain('2026 款 · 硬件档案');
    expect(text).not.toContain('安全解析整理');
  });

  it('提示从本车资料摘取，保留全部原文和后续修正，待核验时不用简写', () => {
    const car = sample('haval-big-dog-plus-2026');
    const html = card(car);
    expect(visible(html)).toContain('AEB 和 L2 的配置范围仍需按版本核对');
    expect(visible(html)).toContain('星级未核实');
    for (const original of car.groupAdvice.pitfalls) expect(html).toContain(original);
    car.groupAdvice.pitfalls = ['旧款最低配缺少这项配置，但现款已更正。', '后排中间位仍待核实。'];
    expect(visible(card(car))).toContain(car.groupAdvice.pitfalls[0]);
    expect(visible(card(car))).not.toContain('AEB 和 L2 的配置范围仍需按版本核对');
    car.verificationStatus = 'unverified';
    expect(visible(card(car))).toContain(car.dataSourceNote);
    expect(visible(card(car))).not.toContain('2026 款 · 硬件档案');
  });

  it('IIHS 中度偏置与小偏置独立列示，海外警告和送测版本始终可读', () => {
    const car = sample('toyota-rav4-gen6-20');
    const test = getPrimaryCrashTest(car)!;
    const text = visible(card(car));
    expect(text).toContain('小偏置' + test.iihsSummary!.smallOverlapFront);
    expect(text).toContain('中度偏置' + test.iihsSummary!.moderateOverlapFront);
    expect(text).toContain('美规混动四驱');
    expect(text).toContain('查看 2 份报告');
    expect(text).toContain('海外成绩不直接适用于国内 2.0L 汽油版');
    expect(drawer(car)).toContain(test.testedTrim);
  });
});
