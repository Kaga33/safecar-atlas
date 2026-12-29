import { GENERAL_PRETENSIONER, safetyHardwareKeys, type CarModel, type SeatbeltRowSpec } from '../types/car';
import { effectiveSafetyTags, resolveFieldEvidence } from './fieldEvidence';
import { seatbeltScopeIssue } from './seatbeltScope';
import { editorWording } from './editorNotes';
import { hardwareEvidence, hardwareKey, standardTags, type Evidence, type HardwareField } from './hardwareDisplay';

export type ConfigurationView =
  | { kind: 'evidence'; evidence: Evidence }
  | { kind: 'excerpt'; quotes: string[]; qualifier?: string; coverage?: string }
  | { kind: 'record' | 'missing' | 'uncertain'; text: string };

// This presentation layer cannot feed tags, filters, counts, ranking or PK winners.
// Only the structured evidence model may supply a definitive status badge.
export function configurationView(car: CarModel, field: HardwareField): ConfigurationView {
  const evidence = hardwareEvidence(car, field);
  const direct: ConfigurationView = { kind: 'evidence', evidence };
  if (evidence.state !== 'unknown' || evidence.reason.includes('冲突')) return direct;
  if (resolveFieldEvidence(car, hardwareKey(field)) ||
      (field === 'curtainStandard' && resolveFieldEvidence(car, 'hardware.airbags.curtainType'))) {
    return direct;
  }

  const { airbags, activeSafety } = car.hardware;
  const value = field === 'aebStandard' || field === 'blindSpotWarning' || field === 'l2Standard'
    ? activeSafety[field] : airbags[field];
  const wording = editorWording(car, field);
  if (wording) {
    const coverage = field === 'curtainStandard' && value === true && airbags.curtainType === 'full'
      ? '档案记录侧气帘贯穿前后排' : undefined;
    return { kind: 'excerpt', ...wording, coverage };
  }
  if (field === 'l2Standard' && drivingFeatures(car)) {
    return { kind: 'uncertain', text: '已列辅助功能，等级待核实' };
  }
  if (value === true) {
    if (car.dataSourceType === 'trim-inferred') {
      return { kind: 'record', text: '同系车有记录，本款待核实' };
    }
    if (car.verificationSource === 'community-submission') {
      const tag = standardTags[field];
      if (field === 'blindSpotWarning' || (tag && effectiveSafetyTags(car).includes(tag) && field !== 'curtainStandard')) {
        return { kind: 'record', text: '档案有配备记录（限本档）' };
      }
      if (field === 'curtainStandard' && airbags.curtainType === 'full') {
        return { kind: 'record', text: '记录为前后贯穿，适用版本待核实' };
      }
    }
    return { kind: 'record', text: '有记录，适用版本待核实' };
  }
  // Legacy false often means “unknown”. It is never proof of absence.
  return { kind: 'missing', text: '暂无资料' };
}

// Publish the functions as named by the editor. PCS, DRCC and LTA are not
// sufficient to infer an automation level, standard fit or a different trim.
export function drivingFeatures(car: CarModel): string | undefined {
  if (car.verificationSource !== 'community-submission' || car.dataSourceType === 'trim-inferred' ||
    Object.hasOwn(car, 'safetyProfile')) return;
  return car.groupAdvice.highlights.find(text =>
    /^[两三四五六七八九十\d]{1,3}款(?:双擎)?均列 [A-Z]{2,8} [^。，；]{1,100}。?$/.test(text) &&
    /预碰撞|车道循迹|雷达巡航/.test(text));
}

export function hasUnresolvedEvidence(car: CarModel) {
  return Object.hasOwn(car, 'safetyProfile') &&
    safetyHardwareKeys.some(key => resolveFieldEvidence(car, key)?.state === 'unknown');
}

// Only suppress whole, known placeholders. An otherwise substantive note
// such as “未知（待核实，车身采用…）” must survive intact.
export function hasMaterial(text?: string): text is string {
  return !!text?.trim() && !/^(?:待群友补充|未知(?:（待群友补充）)?|电芯体系与底盘护板细节待群友补充)$/.test(text.trim());
}

export function beamText(text?: string) {
  return hasMaterial(text) ? text : '暂无资料';
}

export function seatbeltNeedsDltLabel(spec: SeatbeltRowSpec) {
  if (spec.dlt !== 'unknown') return true;
  if (spec.type === '待核实' && !hasMaterial(spec.note)) return false;
  return !/(?:DLT|动态锁舌)[^，；。]{0,12}(?:待核实|未知)/i.test(spec.note ?? '');
}

export function rearSeatScope(spec: SeatbeltRowSpec) {
  if (hasMaterial(spec.note)) return ' · 见座位说明';
  return spec.type === GENERAL_PRETENSIONER ? ' · 适用座位另核' : '';
}

// Keep the editorial wording searchable and intact, but distinguish an older
// all-trim claim from the evidence warning shown in the hardware section.
export function qualifyBeltClaim(car: CarModel, text: string) {
  if (/后排[^。；]*预紧/.test(text) && seatbeltScopeIssue(car.hardware.seatbelts.rear, car.evidenceImages) === 'conflict') {
    return '原档说法（后排预紧适用版本待核实）· ' + text;
  }
  return text;
}

// Keep the row's note visible next to this label. A generic manufacturer
// description does not establish whether the tensioner uses a pyrotechnic charge.
export function seatbeltLabel(spec: SeatbeltRowSpec, row: 'front' | 'rear', photos?: CarModel['evidenceImages']) {
  const note = spec.note ?? '';
  if (spec.type === '待核实' && !hasMaterial(note) && !spec.trimWarning) return '暂无资料';
  const issue = seatbeltScopeIssue(spec, photos);
  if (issue === 'historical') return '老款有记录，现款待核实';
  if (issue === 'conflict') return '资料有分歧，适用版本待核实';
  if (issue === 'unresolved') return '适用版本待核实';
  if (spec.trimWarning) return '按配置区分';
  if (row === 'rear' && spec.type === GENERAL_PRETENSIONER && !hasMaterial(note)) {
    return spec.type + ' · 适用座位另核';
  }
  if (spec.type !== '待核实') return spec.type;
  const seat = row === 'front' ? '前排' : '后排';
  if (note === '原厂表列' + seat + '预紧限力式三点安全带，未细分预紧机构。' ||
      note === '原厂表列' + seat + '预紧限力式三点安全带，中央座位的机构需另查。') {
    return '预紧限力式（具体机构待核实）';
  }
  return spec.type;
}

// If a single editorial note explains several fields, show it once with
// all those field names. Typed evidence (including negative results) stays
// on its own row, together with any links and applicable version.
export function configurationRows(car: CarModel, fields: Partial<Record<HardwareField, string>>, adjacentOnly = false) {
  const rows: { keys: HardwareField[]; labels: string[]; view: ConfigurationView }[] = [];
  for (const [key, label] of Object.entries(fields)) {
    const field = key as HardwareField;
    const view = configurationView(car, field);
    const same = view.kind === 'excerpt'
      ? (adjacentOnly ? rows.slice(-1) : rows).find(r => r.view.kind === 'excerpt' && r.view.quotes[0] === view.quotes[0])
      : undefined;
    if (same?.view.kind === 'excerpt' && view.kind === 'excerpt') {
      same.labels.push(label);
      same.keys.push(field);
      same.view.coverage ??= view.coverage;
      same.view.qualifier ??= view.qualifier;
      same.view.quotes = [...new Set([...same.view.quotes, ...view.quotes])];
    } else rows.push({ keys: [field], labels: [label], view });
  }
  return rows;
}
