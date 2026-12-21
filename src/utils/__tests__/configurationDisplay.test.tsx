import { renderToStaticMarkup as render } from 'react-dom/server';
import { describe, expect, it } from 'vitest';
import { CarDetailDrawer } from '../../components/CarDetailDrawer';
import { CompareModal } from '../../components/CompareModal';
import { BatteryDetails, ConfigurationFact, HardwareFields } from '../../components/HardwareDetails';
import { GENERAL_PRETENSIONER, type CarModel } from '../../types/car';
import { effectiveSafetyTags } from '../fieldEvidence';
import { activeFields, airbagFields, hardwareEvidence, type HardwareField } from '../hardwareDisplay';
import {
  beamText, configurationRows, configurationView, drivingFeatures, seatbeltLabel, seatbeltNeedsDltLabel,
} from '../configurationDisplay';
import { cars } from './catalogCohort';

const fields = Object.keys({ ...airbagFields, ...activeFields }) as HardwareField[];
const find = (id: string) => structuredClone(cars.find(c => c.id === id)!);
const text = (html: string) => html.replace(/<[^>]*>/g, '');
const display = (car: CarModel, field: HardwareField) => text(render(<ConfigurationFact car={car} field={field} />));
const panel = (car: CarModel) => text(render(<HardwareFields car={car} fields={airbagFields}
  note={car.hardware.airbags.note} />));
const noop = () => {};
const drawer = (car: CarModel) => text(render(<CarDetailDrawer isCompared={false} compareFull={false}
  onToggleCompare={noop} onClose={noop} car={car} />));
const pk = (car: CarModel) => text(render(<CompareModal open cars={[car, cars[1]]}
  onClose={noop} onRemoveCar={noop} />));

describe('按档案原文呈现适用版本', () => {
  it('问卷及后续更正仍按当前原档，未把 2019 卡罗拉套到卡罗拉 L', () => {
    const car = find('toyota-corolla-2019');
    expect(display(car, 'knee')).toContain('2019 款入门先锋版');
    expect(display(car, 'knee')).toContain('主驾膝部气囊');
    const other = find('toyota-corolla-l-18-hev');
    expect(display(other, 'knee')).toBe('暂无资料');
    expect(display(other, 'curtainStandard')).toContain('气帘长度和其他版本的数量仍待核实');
    expect(display(other, 'curtainStandard')).not.toContain('2019');
  });

  it('轩逸保留气帘长度和后排年款限制', () => {
    const car = find('nissan-sylphy-2024');
    expect(display(car, 'curtainStandard')).toContain('舒适版、舒享版');
    expect(display(car, 'curtainStandard')).toContain('气帘展开长度待核实');
    for (const view of [drawer(car), pk(car)]) {
      expect(view).toContain('老款有记录，现款待核实');
      expect(view).toContain(car.hardware.seatbelts.rear.note);
    }
  });

  it('朗逸新锐 AEB 同时保留 2026 年款和 2023 送测边界，未新增标配标签', () => {
    const car = find('vw-lavida-xr-2023');
    const aeb = display(car, 'aebStandard');
    expect(aeb).toContain('2026 款出众新逸版、出众新愿版均标配 AEB');
    expect(aeb).toContain('其他年款请按配置表核对');
    expect(aeb).not.toContain('范围待核实');
    expect(effectiveSafetyTags(car)).not.toContain('standard-aeb');
  });

  it('编辑的气囊与盲区说明按座位和配置完整保留，同一条气囊说明只出现一次', () => {
    const car = find('toyota-camry-2024');
    expect(panel(car).split(car.hardware.airbags.note!)).toHaveLength(2);
    expect(display(car, 'knee')).toContain('主驾膝部');
    expect(display(car, 'knee')).toContain('取消副驾膝部气囊');
    expect(display(car, 'rearSide')).toContain('后排侧');
    expect(display(car, 'l2Standard')).toContain('全系 L2/AEB');
    expect(display(car, 'blindSpotWarning')).toContain('尊贵版补齐 BSM');
    expect(display(car, 'blindSpotWarning')).toContain('精英/豪华版缺少 BSM');
  });

  it('大狗保留拉布拉多、边牧和四驱的配置差别，不把低配缺项判成全系没有', () => {
    const car = find('haval-big-dog-2026');
    const curtain = display(car, 'curtainStandard');
    expect(curtain).toContain('拉布拉多版缺少侧气帘');
    expect(curtain).toContain('边牧版及 2.0T 中华田园犬版');
    expect(display(car, 'center')).toContain('国内版无澳洲同款中央气囊');
    for (const field of ['aebStandard', 'l2Standard'] as const) {
      expect(display(car, field)).toContain('边牧版');
      expect(display(car, field)).toContain('拉布拉多版');
      expect(display(car, field)).not.toMatch(/确认未配备|✓ 已标配/);
    }
  });

  it('保留原厂页和同源限制，不把展示、推演或参数页记录推广到全系', () => {
    const short = find('vw-sagitar-s-2026');
    expect(display(short, 'center')).toContain('舒享时尚版另有前排中间气囊记录');
    expect(display(short, 'center')).toContain('不能据此认定入门车型也有');
    expect(display(short, 'rearSide')).toContain('1.5L 车型参数页');
    const long = find('vw-sagitar-l-2026');
    expect(display(long, 'center')).toContain('品牌页展示中央气囊，时尚版参数未列为标配');
    const related = find('honda-integra-2022');
    expect(display(related, 'center')).toContain('参照十一代思域同源配置');
    expect(display(related, 'center')).not.toContain('⊖ 确认未配备');
  });

  it('途岳新锐、星瑞及 H5 保留次低配、动力和年款，不把起买建议视为首个配备版本', () => {
    const tharu = find('vw-tharu-xr-2027');
    expect(display(tharu, 'center')).toContain('次低配起增加前排中央气囊');
    expect(display(tharu, 'aebStandard')).toContain('待群友补充');
    expect(display(find('geely-preface-2025'), 'l2Standard')).toContain('次低配惊鸿版+');
    const h5 = find('hongqi-h5-2022');
    expect(display(h5, 'knee')).toContain('2.0T 全系标配');
    expect(display(h5, 'knee')).toContain('1.5T 全系最多仅 4 气囊');
    expect(drawer(h5)).toContain('后排左/中/右三座');
  });

  it('同一车相邻两项的说明只出现一次，另一列保留不同范围和空白', () => {
    const camry = find('toyota-camry-2024');
    const dog = find('haval-big-dog-2026');
    const html = render(<CompareModal open cars={[camry, dog]} onClose={noop} onRemoveCar={noop} />);
    const words = text(html);
    expect(words.split(camry.hardware.airbags.note!)).toHaveLength(2);
    expect(words.split(dog.hardware.airbags.note!)).toHaveLength(2);
    const knee = html.split('前排膝部气囊</th>')[1].split('</tr>')[0];
    expect(knee).toMatch(/rowspan="2"/i);
    expect(knee).toContain('暂无资料');
    expect(knee).not.toContain('>优<');
    const side = html.split('后排座椅侧气囊</th>')[1].split('</tr>')[0];
    expect(side.match(/<td/g)).toHaveLength(1);
    expect(side).toContain('暂无资料');
  });

  it('未核验保留国内汽油两款的原注和外侧限制，旧标记不能替代人工核验', () => {
    const car = find('toyota-rav4-gen6-20');
    car.verificationStatus = 'unverified';
    delete car.verifiedAt;
    car.groupAdvice.consensusLevel = 'pending-review';
    car.hardware.activeSafety.blindSpotWarning = true;
    for (const tag of ['standard-curtain-airbag', 'standard-center-airbag', 'standard-aeb'] as const) {
      if (!car.safetyTags.includes(tag)) car.safetyTags.push(tag);
    }
    expect(panel(car)).toContain('待复核原注 · 国内 2.0L 汽油两款');
    expect(display(car, 'knee')).toContain('驾驶席膝部');
    for (const view of [panel(car), pk(car)]) expect(view).toContain('侧气帘贯穿前后排');
    expect(display(car, 'rearSide')).toBe('暂无资料');
    expect(display(car, 'blindSpotWarning')).toContain('配备记录');
    expect(display(car, 'aebStandard')).not.toContain('标配');
    expect(drawer(car)).toContain('两款均指后排左右外侧座位');
    expect(drawer(car)).toContain('资料待核验');
  });

  it('整车核验后无推荐等级，标配仅限本档两款，后排外侧限制和中间位未知仍保留', () => {
    const car = find('toyota-rav4-gen6-20');
    car.verificationStatus = 'community-verified';
    car.verifiedAt = '2026-12-22';
    car.groupAdvice.consensusLevel = 'unrated';
    expect(panel(car)).toContain('国内 2.0L 汽油两款');
    expect(panel(car)).not.toContain('待复核原注');
    for (const field of ['curtainStandard', 'center', 'aebStandard'] as const) {
      expect(display(car, field)).toContain('已标配（限本档所列版本）');
    }
    expect(display(car, 'rearSide')).toBe('暂无资料');
    for (const view of [drawer(car), pk(car)]) {
      expect(view).toContain('资料已核验');
      expect(view).toContain('两款均指后排左右外侧座位');
      expect(view).toContain('后排中间位的预紧和限力规格待核实');
    }
  });

  it('原厂记录能说明配置，不能替代等级、机构与中间座位的核对', () => {
    const car = find('toyota-corolla-l-18-hev');
    expect(drivingFeatures(car)).toContain('三款双擎均列 PCS');
    expect(display(car, 'l2Standard')).toContain('辅助驾驶等级');
    expect(display(car, 'l2Standard')).not.toContain('标配');
    // Exercise both the original note-only record and an explicit editor choice.
    for (const row of Object.values(car.hardware.seatbelts)) {
      expect(['待核实', GENERAL_PRETENSIONER]).toContain(row.type);
      expect(row.dlt).toBe('unknown');
    }
    for (const type of ['待核实', GENERAL_PRETENSIONER] as const) {
      const copy = structuredClone(car);
      copy.hardware.seatbelts.front.type = copy.hardware.seatbelts.rear.type = type;
      const label = type === '待核实' ? '预紧限力式（具体机构待核实）' : GENERAL_PRETENSIONER;
      for (const view of [drawer(copy), pk(copy)]) {
        expect(view.split(label)).toHaveLength(3);
        expect(view).toContain('中央座位的机构需另查');
        expect(view).toContain('DRCC');
      }
      for (const row of Object.values(copy.hardware.seatbelts)) {
        expect(row.type).toBe(type);
        expect(row.dlt).toBe('unknown');
      }
    }
    expect(seatbeltLabel({ type: '待核实', dlt: 'unknown', note: '原厂表列前排预紧限力式三点安全带，但仅限海外。' }, 'front')).toBe('待核实');
  });
});

describe('未知、冲突和旧字段的显示保护', () => {
  it.each([
    '仅限 2023 款。全系标配前排中央气囊。2026 款已取消。',
    '全系标配前排中央气囊。更正，入门版无前排中央气囊。',
    '全系最低配起标配 10 气囊（主驾膝部/后排侧/前排中央气囊），仅适用于 2024 款。',
    '手册提及中央气囊，国内版本是否有这项仍待核对。',
  ])('保留跨句范围与完整更正 %s', note => {
    const car = find('vw-sagitar-s-2026');
    car.hardware.airbags.note = note;
    const view = configurationView(car, 'center');
    expect(view).toMatchObject({ kind: 'excerpt', quotes: [note] });
    expect(display(car, 'center')).not.toMatch(/✓ 已标配|⊖ 确认未配备/);
  });

  it.each(['更正，入门版未配备前排中央气囊。', '入门版未配备前排中央气囊。',
    '国内版无前排中央气囊。', '2026 款取消前排中央气囊。'])('保留其他条目中的限制 %s', exception => {
    const car = find('vw-sagitar-s-2026');
    car.hardware.airbags.note = '全系标配中央气囊。';
    car.groupAdvice.pitfalls = [exception];
    expect(display(car, 'center')).toContain(car.groupAdvice.pitfalls[0]);
    expect(display(car, 'center')).not.toContain('✓ 已标配');
  });

  it('不把脚本、推演、字段冲突或者无效证据当成已核实的硬件', () => {
    const car = find('vw-sagitar-s-2026');
    car.hardware.airbags.note = '海外版全系标配中央气囊。';
    car.verificationSource = 'script-sync';
    expect(configurationView(car, 'center').kind).toBe('record');
    car.verificationSource = 'community-submission';
    car.dataSourceType = 'trim-inferred';
    expect(display(car, 'center')).toContain('同系车');
    car.dataSourceType = 'community-untested';
    car.hardware.airbags.center = false;
    car.safetyTags = ['standard-center-airbag'];
    expect(display(car, 'center')).toContain('冲突');
    car.safetyTags = [];
    car.safetyProfile = {} as NonNullable<CarModel['safetyProfile']>;
    expect(display(car, 'center')).toContain('待核实');
    expect(display(car, 'center')).not.toContain('海外版全系标配');
  });

  it('未提及、假值和缺项不等于未配备，短气帘永不提升为完整贯穿', () => {
    const car = find('haval-h6-classic-2024');
    expect(display(car, 'knee')).toBe('暂无资料');
    expect(panel(car)).toContain('未提及');
    expect(display(car, 'rearSide')).not.toContain('确认未配备');
    for (const id of ['hyundai-elantra-2022', 'geely-preface-2025']) {
      const short = find(id);
      expect(display(short, 'curtainStandard')).toContain('短气帘');
      expect(display(short, 'curtainStandard')).not.toContain('✓ 已标配');
      expect(effectiveSafetyTags(short)).not.toContain('standard-curtain-airbag');
    }
  });

  it('只清理完整占位，保留材料说明、真实电池原注和燃油车型不适用', () => {
    expect(beamText('未知（待群友补充）')).toBe('暂无资料');
    expect(beamText('未知（待核实；车身有结构说明）')).toContain('结构说明');
    const car = find('toyota-corolla-l-18-hev');
    car.hardware.batterySafety = { chemistry: '未知', packProtection: '待群友补充', note: '待群友补充' };
    expect(text(render(<BatteryDetails car={car} />))).toBe('暂无资料');
    car.hardware.batterySafety.note = '保留护板说明';
    expect(text(render(<BatteryDetails car={car} />))).toContain('保留护板说明');
    expect(text(render(<BatteryDetails car={find('vw-sagitar-s-2026')} />))).toContain('不适用');
    expect(seatbeltNeedsDltLabel({ type: '待核实', dlt: 'unknown', note: 'DLT 待核实' })).toBe(false);
    expect(seatbeltNeedsDltLabel({ type: '普通锁止式', dlt: 'no' })).toBe(true);
  });

  it('全档案 7 项逐一核对，引用仅源于当前公开原文，不改数据、核验、标配标签和筛选依据', () => {
    for (const car of cars) {
      const before = JSON.stringify(car);
      const tags = effectiveSafetyTags(car);
      const original = fields.map(field => hardwareEvidence(car, field));
      const { oneLiner, recommendedTrim, highlights, pitfalls } = car.groupAdvice;
      const originals = [car.hardware.airbags.note, oneLiner, recommendedTrim, ...highlights, ...pitfalls];
      const rows = [...configurationRows(car, airbagFields), ...configurationRows(car, activeFields)];
      expect(rows.flatMap(r => r.keys).sort()).toEqual([...fields].sort());
      for (const { view } of rows) {
        if (view.kind !== 'excerpt') continue;
        expect(car.verificationSource).not.toBe('script-sync');
        expect(car.dataSourceType).not.toBe('trim-inferred');
        expect(view.quotes.length).toBeGreaterThan(0);
        for (const q of view.quotes) expect(originals).toContain(q);
      }
      expect(fields.map(field => hardwareEvidence(car, field))).toEqual(original);
      expect(effectiveSafetyTags(car)).toEqual(tags);
      expect(JSON.stringify(car)).toBe(before);
    }
  });
});
