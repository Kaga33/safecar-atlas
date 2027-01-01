import { GENERAL_PRETENSIONER, type CarModel, type CrashTestRecord } from '../types/car';
import { hasMaterial, seatbeltLabel } from './configurationDisplay';
import { reviewed } from './hardwareDisplay';

// Use the same separator as the tested-configuration search. An embedded slash
// can be part of a model code. Unrecognised wording stays intact.
export function testedTrimLines(raw: string) {
  const lines: { name: string; codes: string[] }[] = [];
  for (const text of raw.split(/\s+\/\s+/)) {
    // Match a model code and one outer pair enclosing the whole name.
    const match = /^([A-Z]{2,}\d{3}[A-Z0-9./-]*)\s*[（(]([^()（）]+(?:[（(][^()（）]*[)）][^()（）]*)*)[)）]$/.exec(text);
    const last = lines.at(-1);
    if (!match) lines.push({ name: text, codes: [] });
    else if (last?.name === match[2] && last.codes.length && !last.codes.includes(match[1])) {
      // Only count distinct codes on consecutive, exactly identical names.
      last.codes.push(match[1]);
    } else lines.push({ name: match[2], codes: [match[1]] });
  }
  return lines;
}

// Shorten only known categories. Configuration exceptions and old-model caveats
// from seatbeltLabel take priority over the recorded mechanism.
export function beltSummary(car: CarModel, row: 'front' | 'rear') {
  const spec = car.hardware.seatbelts[row];
  const full = seatbeltLabel(spec, row, car.evidenceImages);
  const value = full === '火药双预紧限力' ? '双预紧限力'
    : full === '电机预紧限力' || full === '火药预紧限力' || full === GENERAL_PRETENSIONER
      ? '预紧限力' : full;
  const note = spec.note ?? '';
  const sides = row === 'rear' && reviewed(car) && spec.type !== '待核实' && full === spec.type &&
    /后排(?:左右)?外侧座(?:位|椅)|后排两侧(?:为|升级为|配备|火药|预紧)/.test(note) &&
    !/后排(?:左右)?(?:外侧|两侧)[^，。；、（）]*(?:待核|未知|未确认|存疑)/.test(note);
  return { value, full, label: row === 'front' ? '前排安全带' : sides ? '后排两侧' : '后排安全带' };
}

// A model year on the cover must come from the stated configuration sheet,
// never the public id, the verification date or an overseas test year.
export function archiveSource(car: CarModel) {
  const note = car.dataSourceNote ?? '';
  const sheet = reviewed(car) && note.match(/当前档案基于[^。；]+安全解析及 (20\d{2}) 款官方配置表整理。$/);
  if (!sheet) return { text: note };
  const year = sheet[1];
  const text = '依据 ' + year + ' 款官方配置表及安全解析整理。';
  const unrated = note.match(/\b([A-Z]\d+)，澳洲 ANCAP 画面未读出星级，不作采信/);
  if (unrated) return { year, text, scope: '澳洲 ' + unrated[1] + ' 的星级未核实，未计入本车成绩。' };
  const unassigned = note.match(/澳洲 ANCAP 出现 [^，。；]+ ([A-Z]\d+) 页面但未归属/);
  if (unassigned) return { year, text, scope: '澳洲 ' + unassigned[1] + ' 的测试适用于哪一款，尚未确认。' };
  return { year, text: note };
}

export function overseasSummary(test: CrashTestRecord) {
  const trim = test.testedTrim?.match(/^(美规|欧规) \d{4} [A-Za-z0-9 -]+ Hybrid (四驱|两驱)(?:，|$)/);
  const market = trim && trim[1] + '混动' + trim[2];
  const domestic = test.domesticDiffNote?.match(/国内记录是 (\d+(?:\.\d+)?L 汽油版)，/)?.[1];
  return { market, warning: '海外成绩不直接适用于国内' + (domestic ? ' ' + domestic : '车型') };
}

export function advicePreview(car: CarModel) {
  const { oneLiner, recommendedTrim, highlights } = car.groupAdvice;
  if (!reviewed(car)) return oneLiner;
  const change = highlights[0]?.match(/^(相比[^，。；]{4,22}升级[^，。；]{5,16}安全带)，/);
  if (change) return change[1] + '。';
  if (!hasMaterial(recommendedTrim) || recommendedTrim.length >= oneLiner.length) return oneLiner;
  const entry = recommendedTrim.match(/^([^，。；（）]{2,18}版)起买（补齐([^，。；（）]{3,24})[，）]/);
  if (entry) return entry[1] + '起，补齐' + entry[2] + '。';
  return recommendedTrim;
}

// Keep the full list in the disclosure. Only abbreviate complete, recognisable
// statements, and never rewrite pending submissions or guess from a model id.
function shortWarning(text: string) {
  const side = text.match(/^(美规|欧规)[^，。]+评级为 [A-Z]\+?，(更新版侧碰[^，。]+为 [A-Z]\+?)。$/);
  if (side) return side[1] + side[2] + '。';
  const middle = text.match(/^(后排中间位安全带规格)和[^，。]+(仍需按交付版本确认。)$/);
  if (middle) return middle[1] + middle[2];
  const options = text.match(/^视频未展开具体 ([A-Z0-9/]+) 标配层级/);
  if (options) return options[1].split('/').join(' 和 ') + ' 的配置范围仍需按版本核对。';

  if (/更正|修正|例外|已取消|待核实|未经证实|但(?:实际|现款|仅|不)/.test(text)) return text;
  const lead = text
    .replace(/（无预紧，[^（）]+）/u, '（无预紧）')
    .replace('少了最关键的', '缺少')
    .split(/[，；。]/u)[0];
  const incomplete = /[（「]/.test(lead.replace(/（[^（）]*）|「[^「」]*」/g, ''));
  if (lead.length >= 8 && lead.length <= 30 && !incomplete &&
      /缺少|缺失|无预紧|最低配不含|未配备|仅获|仍无|非全系标配/u.test(lead)) {
    return lead + '。';
  }
  return text;
}

export function warningPreview(car: CarModel) {
  const { pitfalls } = car.groupAdvice;
  if (!reviewed(car)) return pitfalls.slice(0, 2);
  // With an explicit no-report heading, give the two slots to other warnings when possible.
  const distinct = car.crashTests.length ? pitfalls : pitfalls.filter(text => !/^暂无[^。；]*碰撞测试成绩[；。]/.test(text));
  return (distinct.length >= 2 ? distinct : pitfalls).slice(0, 2).map(shortWarning);
}
