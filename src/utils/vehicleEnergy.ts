import { ENERGY_LABELS, type CarModel, type TestAgency } from '../types/car';
import { officialReport } from './fieldEvidence';

export type EnergyRecord = Pick<CarModel, 'energyType' | 'crashTests' | 'verificationStatus' | 'dataSourceType'>;

/** 判断是否为海外测试机构（需叠加国产差异警示） */
export function isOverseasAgency(agency: TestAgency): boolean {
  return agency === 'IIHS' || agency === 'Euro-NCAP';
}

// 只提示国内送测配置与档案之间的疑点。不根据车名、海外配置或备注给车换动力。
export function energyDisplay(car: EnergyRecord) {
  const label = ENERGY_LABELS[car.energyType];
  if (car.verificationStatus === 'unverified' && car.dataSourceType === 'official-tested') {
    for (const test of car.crashTests) {
      if (isOverseasAgency(test.agency) || !officialReport(test)) continue;
      const trim = test.testedTrim ?? '';
      const engine = trim.match(/(?:^|[（(\s])([1-9]\.\dT)(?=[\s)）]|$)/i);
      if (car.energyType === 'ev' && engine) {
        return {
          label: '动力待核实',
          conflict: true,
          note: `${test.agency} 送测配置写有 ${engine[1]}，与档案的纯电标注有出入。请核对年款和动力。`,
        };
      }
      if (car.energyType === 'hybrid' && /(?:^|[（(\s])纯电(?!\s*(?:续航|里程))/.test(trim)) {
        return {
          label,
          conflict: false,
          note: `${test.agency} 报告含纯电版，成绩不能直接套用到混动版。`,
        };
      }
    }
  }
  return { label, conflict: false, note: null };
}
