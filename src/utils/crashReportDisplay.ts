import type { CarModel, CrashTestRecord, SafetyGrade, TestAgency } from '../types/car';

import { getBestSameAgencyGradeIds, getCiasiCrashTest, getPrimaryCrashTest } from './carFilters';
import { reviewed } from './hardwareDisplay';

export const euroFields = [
  ['occupantRate', '成人乘员'],
  ['childOccupantRate', '儿童乘员'],
  ['pedestrianRate', '弱势道路使用者（VRU）'],
  ['activeSafetyRate', '安全辅助'],
] as const;

export const chinaFields = [
  ['occupantRate', '乘员保护'],
  ['pedestrianRate', '行人保护'],
  ['activeSafetyRate', '主动安全'],
] as const;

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

// 与 catalog_guard.report_key 一致。只解码非保留字符用于匹配，链接原样返回。
const paths: Record<TestAgency, [string, RegExp]> = {
  'Euro-NCAP': ['www.euroncap.com', /^\/assessments\/(?:[A-Za-z0-9._+-]|%23)+\/(?:[A-Za-z0-9._+-]|%23)+\/([0-9]+)\/?$/],
  IIHS: ['www.iihs.org', /^(\/ratings\/vehicle\/[a-z0-9._~-]+\/[a-z0-9._~-]+\/[0-9]{4})\/?$/],
  'C-IASI': ['www.ciasi.org.cn', /^\/products\/show-([0-9]+)\.html$/],
  'C-NCAP': ['www.c-ncap.org.cn', /^\/evaluation\/([A-Za-z0-9]+)\/?$/],
};

export function officialReport({ agency, reportUrl }: CrashTestRecord) {
  if (!reportUrl || /[\x00-\x20\x7f?#\\]/.test(reportUrl)) return null;
  const parts = /^https:\/\/([^/]+)(\/.*)$/i.exec(reportUrl);
  const [host, pattern] = paths[agency];
  if (!parts || parts[1].toLowerCase() !== host) return null;
  const path = parts[2].replace(/%([\da-f]{2})/gi, (original, hex) => {
    const char = String.fromCharCode(parseInt(hex, 16));
    return /^[A-Za-z0-9._~-]$/.test(char) ? char : original;
  });
  if (path.split('/').some(part => part === '.' || part === '..')) return null;
  const match = pattern.exec(path);
  return match ? { url: reportUrl, key: agency + ':' + match[1] } : null;
}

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
    if (!grade || !key || keys.has(key)) return null;
    keys.add(key);
    return { agency, grade };
  });
}
