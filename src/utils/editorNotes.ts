import type { CarModel } from '../types/car';
import type { HardwareField } from './hardwareDisplay';

// Index whole public editorial entries. Do not split sentences, assemble a
// new claim, or use a match as a verdict about availability or standard fit.
const topics: Record<HardwareField, RegExp> = {
  curtainStandard: /气帘|帘式气囊|窗帘式气囊/,
  center: /中央(?:远端)?气囊|中间气囊|远端中置气囊|前排中置气囊/,
  knee: /膝部|双膝/,
  rearSide: /(?:前后排|后排)(?:座椅)?侧(?:面)?气囊|后排侧[）与、/]|后侧[、/）]/,
  aebStandard: /AEB|主动刹车|自动紧急制动/i,
  l2Standard: /\bL2(?!\d)|辅助驾驶等级/i,
  blindSpotWarning: /BSM|盲区(?:监测|预警)|盲点监测/i,
};

const limitation = /更正|修正|冲突|有误|不适用|除外|仅限(?!力)|以.+为准|不能套用|另行核对|仅适用|只适用/;
const difference = /低配|高配|入门|次低配|补齐|起配备|非全系|部分版本|不同配置/;

export interface ReportedText {
  quotes: string[];
  qualifier?: '按版本区分' | '参照同系车' | '核对适用范围';
}

export function editorWording(car: CarModel, field: HardwareField): ReportedText | null {
  if ((car.verificationSource !== 'community-submission' && car.verificationSource !== 'maintainer-verified') ||
      car.dataSourceType === 'trim-inferred') return null;

  const { oneLiner, highlights, pitfalls, recommendedTrim } = car.groupAdvice;
  const note = car.hardware.airbags.note;
  const airbag = field === 'center' || field === 'knee' || field === 'rearSide' || field === 'curtainStandard';
  const topic = topics[field];
  // Fragments are only used for indexing. The displayed item is never cut.
  const referenced = (text: string) => text.split(/[。；]/u)
    .some(part => topic.test(part) && !/未提及|未提供|未披露|未展开/.test(part));
  const sourceNote = airbag && note && referenced(note) ? note : undefined;
  const entries = [...new Set([...(sourceNote ? [sourceNote] : []),
    ...highlights, recommendedTrim, ...pitfalls, oneLiner])].filter(t => t && topic.test(t));
  if (!entries.length) return null;

  // Prefer the original equipment note. An unrelated mention of a test or
  // sister model is not a reason to present that equipment as a domestic fact.
  const specific = entries.filter(t => t === sourceNote ||
    (!/海外|美规|欧规|美版|欧版|北美|澳洲|出口|进口|国外|IIHS|NCAP/i.test(t) &&
     !/位置不同|未提及|未提供|未披露|未展开/.test(t)));
  if (!specific.length) return null;
  const paired = !airbag && field !== 'blindSpotWarning' &&
    specific.find(t => topics.aebStandard.test(t) && topics.l2Standard.test(t));
  const primary = paired || specific[0];
  const selected = new Set([primary]);
  // In buying advice, a benefit and the entry-trim exception are often in
  // separate list items. Include both, along with any explicit corrections.
  const exception = /更正|取消|不含|缺少|缺席|未配|未装|少了|没有|不带|无(?!区别)|非全系|仅高配|不标配|减配/;
  for (const t of entries) {
    const restricts = t.split(/[。；，]/u).some(part => topic.test(part) && exception.test(part));
    if (limitation.test(t) || restricts || /适用.*款|非全系/.test(t)) selected.add(t);
  }
  const quotes = [...selected];
  const qualifier = /同源|参照/.test(note || '') ? '参照同系车'
    : quotes.some(t => limitation.test(t)) ? '核对适用范围'
    : quotes.length > 1 && quotes.some(t => difference.test(t)) ? '按版本区分'
    : undefined;
  return { quotes, qualifier };
}
