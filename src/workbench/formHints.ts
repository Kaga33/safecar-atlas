import type { CarModel } from '../types/car';
import type { CarDraftModel, WorkbenchDiffChange } from './types';
import sharedRules from '../../scripts/shared_rules.json';
import { versionSourceIssue } from './versionPreview';

/**
 * Advisory client-side form hints & full-value diff formatters.
 * Authoritative validation & risk classification are ALWAYS executed server-side
 * by trusted scripts/catalog_guard.py and scripts/validate_cars.py.
 */

const SENSITIVE_PARAMS = new Set([
  'token', 'access_token', 'auth', 'apikey', 'api_key', 'key',
  'secret', 'password', 'sig', 'signature', 'session', 'cookie',
]);

const IP_LITERAL_RE = /^(\d{1,3}\.){3}\d{1,3}$|^\[.*\]$/;

export function createBlankNewCarDraft(key = crypto.randomUUID().replaceAll('-', '')): CarDraftModel {
  // Allocate once per new draft. Renaming or reopening must never regenerate identifiers.
  return {
    id: 'car-' + key,
    brand: '',
    model: '',
    code: 'SC-' + key.slice(0, 12).toUpperCase(),
    imageUrl: null,
    energyType: 'ev',
    bodyType: 'sedan',
    dataSourceType: 'community-untested',
    verificationStatus: 'unverified',
    price: { msrpMin: 0, msrpMax: 0, note: '' },
    safetyTags: [],
    keywords: [],
    crashTests: [],
    hardware: {
      airbags: {
        baseCount: null,
        testedCount: null,
        curtainStandard: null,
        curtainType: 'unknown',
        knee: null,
        center: null,
        rearSide: null,
      },
      seatbelts: {
        front: { type: '待核实', dlt: 'unknown' },
        rear: { type: '待核实', dlt: 'unknown' },
      },
      bodyStructure: {
        highStrengthSteelRatio: null,
        hotFormedSteelRatio: null,
        frontBumperMaterial: '待核实',
      },
      activeSafety: {
        aebStandard: null,
        l2Standard: null,
        blindSpotWarning: null,
      },
      batterySafety: null,
    },
    groupAdvice: {
      oneLiner: '',
      consensusLevel: 'pending-review',
      recommendedTrim: '',
      highlights: [],
      pitfalls: [],
    },
    referenceLinks: [],
  };
}

export function hasConflictingStandardCurtainTag(draft: CarDraftModel): boolean {
  if (!draft.safetyTags.includes('standard-curtain-airbag')) return false;
  const { curtainStandard, curtainType } = draft.hardware.airbags;
  return !curtainStandard || curtainType === 'short';
}

export function removeConflictingStandardCurtainTag(draft: CarDraftModel): CarDraftModel {
  if (!hasConflictingStandardCurtainTag(draft)) return draft;
  return {
    ...draft,
    safetyTags: draft.safetyTags.filter((tag) => tag !== 'standard-curtain-airbag'),
  };
}

export function materializeDraftToCarModel(draft: CarDraftModel): {
  car: CarModel | null;
  missingFields: string[];
} {
  const missing: string[] = [];
  if (!/^[a-z0-9][a-z0-9-]{1,80}$/.test(draft.id.trim())) {
    missing.push('车型标识异常，请保留填写内容并联系管理员');
  }
  if (!draft.brand.trim()) missing.push('请填写品牌名称（不可留空）');
  if (!draft.model.trim()) missing.push('请填写车型名称（不可留空）');
  if (!draft.code.trim()) missing.push('车型代号缺失，请联系管理员');

  const ab = draft.hardware.airbags;
  if (ab.baseCount === null) missing.push('请根据实证填写最低配气囊数量（不可留空）');
  if (ab.testedCount === null) missing.push('请根据实证填写送测气囊数量（不可留空）');
  if (ab.curtainStandard === null) missing.push('请选择侧气帘是否全系标配');
  if (ab.curtainStandard === true && (ab.curtainType === 'none' || ab.curtainType === 'high-trim-only')) {
    missing.push(
      '侧气帘已选「全系标配」时，侧气帘形态不能选择「无侧气帘」或「仅高配车型配备」（可选前后贯穿式全覆盖 / 短气帘 / 形态待核实）',
    );
  }
  if (ab.curtainStandard === false && ab.curtainType === 'full') {
    missing.push('侧气帘未全系标配时，侧气帘形态不能选择「前后贯穿式全覆盖」');
  }
  if (ab.curtainType === 'short' && draft.safetyTags.includes('standard-curtain-airbag')) {
    missing.push('侧气帘为短气帘时，不能保留「标配侧气帘」标签');
  }
  if (ab.curtainStandard === false && draft.safetyTags.includes('standard-curtain-airbag')) {
    missing.push('侧气帘非全系标配时，不能保留「标配侧气帘」标签');
  }
  if (ab.knee === null) missing.push('请选择是否配备膝部气囊');
  if (ab.center === null) missing.push('请选择是否配备前排中央气囊');
  if (ab.rearSide === null) missing.push('请选择是否配备后排侧气囊');
  const act = draft.hardware.activeSafety;
  if (act.aebStandard === null) missing.push('请选择自动紧急制动（AEB）是否全系标配');
  if (act.l2Standard === null) missing.push('请选择 L2 组合辅助驾驶是否全系标配');

  if (!draft.groupAdvice.oneLiner.trim()) {
    missing.push('请填写一句话总结 / 避坑提示（不可留空）');
  }
  if (!draft.groupAdvice.recommendedTrim.trim()) {
    missing.push('请填写推荐起买配置版本（不可留空）');
  }

  if (missing.length > 0) {
    return { car: null, missingFields: missing };
  }

  const activeSafety: CarModel['hardware']['activeSafety'] = {
    aebStandard: act.aebStandard as boolean,
    l2Standard: act.l2Standard as boolean,
  };
  if (typeof act.blindSpotWarning === 'boolean') {
    activeSafety.blindSpotWarning = act.blindSpotWarning;
  }

  return {
    car: {
      // 顶层只读 safetyProfile 随原始草稿往返，不从表单或证据绑定推导。
      ...draft,
      id: draft.id.trim(),
      brand: draft.brand.trim(),
      model: draft.model.trim(),
      code: draft.code.trim(),
      hardware: {
        ...draft.hardware,
        airbags: {
          ...ab,
          baseCount: ab.baseCount as number,
          testedCount: ab.testedCount as number,
          curtainStandard: ab.curtainStandard as boolean,
          knee: ab.knee as boolean,
          center: ab.center as boolean,
          rearSide: ab.rearSide as boolean,
        },
        activeSafety,
      },
      groupAdvice: {
        ...draft.groupAdvice,
        oneLiner: draft.groupAdvice.oneLiner.trim(),
        recommendedTrim: draft.groupAdvice.recommendedTrim.trim(),
      },
    },
    missingFields: [],
  };
}

const specRoutes = new Map(Object.entries(sharedRules.officialSpecRoutes)
  .map(([host, route]) => [host, new RegExp('^' + route + '$')]));
const specModel = new RegExp('^' + sharedRules.officialSpecModelPattern + '$');

export function validateReferenceUrlHint(rawUrl: string, type?: string, hosts?: readonly string[]): string | null {
  const trimmed = rawUrl.trim();
  if (!trimmed) return '链接不能为空';
  if (trimmed !== rawUrl) return '链接不能包含首尾空格';
  let parsed: URL;
  try {
    parsed = new URL(trimmed);
  } catch {
    return '链接格式无效，请输入完整 https:// 地址';
  }
  if (parsed.protocol !== 'https:') {
    return '仅支持加密官网链接（https:// 开头），不支持普通网页或本地地址';
  }
  if (parsed.username || parsed.password) {
    return '链接不能包含内嵌账号密码';
  }
  const host = parsed.hostname.toLowerCase();
  if (
    host === 'localhost' ||
    host.endsWith('.local') ||
    host.endsWith('.internal') ||
    IP_LITERAL_RE.test(host)
  ) {
    return '禁止填写 IP 地址或内网地址';
  }
  if (parsed.port && parsed.port !== '443') {
    return '仅支持标准网站链接，请勿包含自定义端口号';
  }
  for (const [k] of parsed.searchParams.entries()) {
    if (SENSITIVE_PARAMS.has(k.toLowerCase())) {
      return `链接包含敏感参数 ${k}，请清除后填写`;
    }
  }
  const route = specRoutes.get(host);
  if (route) {
    if (type !== 'official-spec') return '厂商配置页请选择「官方配置表」。';
    // Match the original URL, including any query or hash. Only GAC Toyota encodes a model name.
    const prefix = 'https://' + host;
    const match = rawUrl.startsWith(prefix) && route.exec(rawUrl.slice(prefix.length));
    if (match) {
      if (!match[1]) return null;
      try {
        const model = decodeURIComponent(match[1]);
        if (model === model.trim() && specModel.test(model)) return null;
      } catch { /* Incomplete encoding. Keep the input so it can be corrected. */ }
    }
    return host === 'www.gac-toyota.com.cn'
      ? '请从广汽丰田官网复制具体车型的配置表链接。保留 car 车型参数，去掉额外参数和井号。'
      : '请复制厂商官网的具体车型配置表链接，去掉额外参数。';
  }
  if (parsed.pathname === '' || parsed.pathname === '/') {
    return '请填写具体报告或参数页地址，不能仅填站点首页';
  }
  return hosts ? versionSourceIssue(rawUrl, hosts) || null : null;
}

export function validateCarDraftHints(car: CarDraftModel, kind: 'edit_car' | 'new_car'): string[] {
  const hints: string[] = [];
  if (!/^[a-z0-9][a-z0-9-]{1,80}$/.test(car.id.trim()) || !car.code.trim()) {
    hints.push('车型标识异常，请保留填写内容并联系管理员');
  }
  if (!car.brand.trim() || !car.model.trim()) {
    hints.push('请填写品牌和车型名称');
  }
  if (car.price.msrpMin < 0 || car.price.msrpMax < 0) {
    hints.push('指导价不能为负数');
  }
  if (car.price.msrpMin > 0 && car.price.msrpMax > 0 && car.price.msrpMin > car.price.msrpMax) {
    hints.push('指导价下限不能大于指导价上限');
  }
  if (
    car.price.referenceOtdMin !== undefined &&
    car.price.referenceOtdMax !== undefined &&
    car.price.referenceOtdMin > 0 &&
    car.price.referenceOtdMax > 0 &&
    car.price.referenceOtdMin > car.price.referenceOtdMax
  ) {
    hints.push('参考落地价下限不能大于上限');
  }
  if (kind === 'new_car') {
    if (car.verificationStatus !== 'unverified') {
      hints.push('新增车型的核验状态必须保持为「待核验」');
    }
    if (car.verifiedAt !== undefined) {
      hints.push('新增车型不能预先填写核验日期');
    }
    if (car.groupAdvice.consensusLevel !== 'pending-review') {
      hints.push('新增待核验车型的共识评级必须保持为「待核验」');
    }
    const { missingFields } = materializeDraftToCarModel(car);
    for (const m of missingFields) {
      if (!hints.includes(m)) hints.push(m);
    }
  }
  if (!car.groupAdvice.oneLiner.trim()) {
    hints.push('一句话总结 / 避坑提示不能为空');
  }
  if (!car.groupAdvice.recommendedTrim.trim()) {
    hints.push('推荐起买配置版本不能为空');
  }
  const pushHint = (msg: string) => {
    if (!hints.includes(msg)) hints.push(msg);
  };
  if (car.hardware.airbags.curtainType === 'full' && car.hardware.airbags.curtainStandard === false) {
    pushHint('侧气帘未全系标配时，侧气帘形态不能选择「前后贯穿式全覆盖」');
  }
  if (
    car.hardware.airbags.curtainStandard === true &&
    (car.hardware.airbags.curtainType === 'none' || car.hardware.airbags.curtainType === 'high-trim-only')
  ) {
    pushHint(
      '侧气帘已选「全系标配」时，侧气帘形态不能选择「无侧气帘」或「仅高配车型配备」（可选前后贯穿式全覆盖 / 短气帘 / 形态待核实）',
    );
  }
  if (car.hardware.airbags.curtainType === 'short' && car.safetyTags.includes('standard-curtain-airbag')) {
    pushHint('侧气帘为短气帘时，不能保留「标配侧气帘」标签');
  }
  if (car.hardware.airbags.curtainStandard === false && car.safetyTags.includes('standard-curtain-airbag')) {
    pushHint('侧气帘非全系标配时，不能保留「标配侧气帘」标签');
  }
  for (const lk of car.referenceLinks) {
    const err = validateReferenceUrlHint(lk.url, lk.type);
    if (err) {
      hints.push(`外链「${lk.label || lk.url}」：${err}`);
    }
  }
  return hints;
}

/** P1-8: Return FULL untruncated string representation alongside optional preview metadata. */
export function formatDiffValueFull(val: unknown): string {
  if (val === undefined) return '（缺失）';
  if (val === null) return 'null';
  if (typeof val === 'string') return val;
  if (typeof val === 'number' || typeof val === 'boolean') return String(val);
  try {
    return JSON.stringify(val, null, 2);
  } catch {
    return String(val);
  }
}

export function formatDiffValueDetail(
  val: unknown,
  previewLimit = 220,
): { preview: string; full: string; truncated: boolean } {
  const full = formatDiffValueFull(val);
  if (full.length <= previewLimit) {
    return { preview: full, full, truncated: false };
  }
  return {
    preview: `${full.slice(0, previewLimit - 3)}...`,
    full,
    truncated: true,
  };
}

export function formatDiffValue(val: unknown): string {
  return formatDiffValueDetail(val).preview;
}

export function classifyDiffGroup(path: string, code: string): string {
  if (code === 'PROFILE_PROTECTED_CHANGE' || path.startsWith('safetyProfile')) return '字段证据与版本（只读）';
  if (code === 'BULK_CLEAR' || code === 'BULK_SAFETY') return '批量安全变更';
  if (code === 'CATALOG' || code === 'FORMATTING') return '目录元数据';
  if (code === 'VERIFICATION' || path.startsWith('verification') || path === 'contributors' || path === 'verifiedAt') {
    return '核验与署名（红线）';
  }
  if (code === 'IDENTITY' || code === 'CAR_ADDED' || code === 'CAR_REMOVED_OR_RENAMED') {
    return '车型基础身份';
  }
  if (code.startsWith('REPORT_') || code === 'PREFERRED_REPORT_CHANGED' || path.startsWith('crashTests')) {
    return '碰撞测试报告';
  }
  if (code.startsWith('SAFETY') || code === 'NEW_SAFETY' || path.startsWith('hardware') || path === 'safetyTags') {
    return '主被动安全硬件';
  }
  if (path.startsWith('groupAdvice')) return '群内共识与避坑';
  if (path.startsWith('price')) return '价格与行情线索';
  if (
    code.startsWith('IMAGE_') ||
    code === 'LINK_REMOVED' ||
    code === 'EVIDENCE_REMOVED' ||
    path.startsWith('evidenceImages') ||
    path.startsWith('referenceLinks') ||
    path === 'imageUrl'
  ) {
    return '图片与溯源证据';
  }
  return '基础资料与检索词';
}

export function isHighRiskDiffChange(change: WorkbenchDiffChange): boolean {
  if (change.block || change.code === 'PROFILE_PROTECTED_CHANGE' || change.path.startsWith('safetyProfile')) return true;
  if (
    change.code === 'SAFETY' ||
    change.code === 'NEW_SAFETY' ||
    change.code === 'CAR_ADDED' ||
    change.code === 'REPORT_ADDED' ||
    change.code === 'REPORT_ORDER_OR_SET'
  ) {
    return true;
  }
  return (
    change.path.startsWith('hardware') ||
    change.path.startsWith('crashTests') ||
    change.path.startsWith('groupAdvice') ||
    change.path === 'safetyTags'
  );
}
