import type { CarModel, CrashTestRecord, SafetyGrade, TestAgency } from '../types/car';

import { getBestSameAgencyGradeIds, getCiasiCrashTest, getPrimaryCrashTest } from './carFilters';
import { officialReport, reportUncertain } from './fieldEvidence';
import { reviewed } from './hardwareDisplay';

export const euroFields = [
  ['occupantRate', '成人乘员'],
  ['childOccupantRate', '儿童乘员'],
  ['pedestrianRate', '弱势道路使用者（VRU）'],
  ['activeSafetyRate', '安全辅助'],
] as const;

export function chinaFields(test: CrashTestRecord) {
  const roadUsers = test.protocolVersion === '2024版规程' ? '弱势道路使用者（VRU）'
    : test.protocolVersion === '2021版规程' ? '行人保护' : '行人或 VRU（待核实）';
  return [
    ['occupantRate', '乘员保护'],
    ['pedestrianRate', roadUsers],
    ['activeSafetyRate', '主动安全'],
  ] as const;
}

export function agencyName(agency: TestAgency) {
  return agency === 'Euro-NCAP' ? 'Euro NCAP' : agency;
}

// 发布年份与评价规程独立。仅识别档案明确列出的两套指标，不从备注提取数值。
export function euroProtocol(test: CrashTestRecord) {
  const scores = test.ncapScores;
  if (test.agency !== 'Euro-NCAP' || !scores) return 'unknown';
  const note = test.details?.additionalNotes ?? '';
  if (/^202[345]版欧规五星规程$/.test(test.protocolVersion) && !note.includes('新四维')) {
    return 'traditional';
  }
  if (test.protocolVersion === '2026版欧规五星规程' &&
      scores.childOccupantRate == null && scores.overallRate == null &&
      ['2026 新四维规程', '碰撞防护', '撞后救援', '碰撞预防', '安全驾驶'].every(k => note.includes(k))) {
    return 'new';
  }
  return 'unknown';
}

export { officialReport } from './fieldEvidence';

export function comparisonReport(car: CarModel) {
  return getCiasiCrashTest(car) ?? getPrimaryCrashTest(car);
}

// 整行先核对来源、身份、规程和配置适用范围，再交给原评级算法。
export function comparableGradeIds(
  cars: CarModel[],
  agency: 'IIHS' | 'C-IASI',
  read: (test: CrashTestRecord) => SafetyGrade | undefined,
) {
  const first = cars.length && comparisonReport(cars[0]);
  const keys = new Set<string>();
  if (!first || !Number.isInteger(first.testYear) || first.testYear <= 0 ||
      !first.protocolVersion.trim()) return new Set<string>();
  return getBestSameAgencyGradeIds(cars, car => {
    const test = comparisonReport(car);
    if (!reviewed(car) || car.dataSourceType !== 'official-tested' ||
        test?.agency !== agency || test.testYear !== first.testYear ||
        test.protocolVersion !== first.protocolVersion || !test.testedTrim.trim() ||
        test.trimWarning || (agency === 'IIHS' && !test.domesticDiffNote?.trim())) return null;
    const grade = read(test);
    const key = officialReport(test)?.key;
    if (!grade || !key || reportUncertain(car, test) || keys.has(key)) return null;
    keys.add(key);
    return { agency, grade };
  });
}
