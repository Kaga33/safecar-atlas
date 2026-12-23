import {
  BODY_LABELS,
  CONSENSUS_LABELS,
  DATA_SOURCE_LABELS,
  ENERGY_LABELS,
  EVIDENCE_CATEGORY_LABELS,
  REFERENCE_LINK_TYPE_LABELS,
  SAFETY_TAG_LABELS,
  type CurtainAirbagType,
  type EvidenceImageCategory,
  type ReferenceLinkType,
} from '../types/car';
import { WorkbenchApiError } from './api';
import { isBundleName } from './exportReceipt';
import type { EvidenceAssetSummary, ReviewEventRecord, WorkbenchRiskClass, WorkbenchStatus } from './types';

/**
 * Centralized plain-Chinese UI display mappings and deterministic Beijing-time formatting
 * for the local SafeCar Atlas workbench. Underlying API field names, enum values, and JSON
 * payload contracts remain 100% unchanged.
 */

const BEIJING_OFFSET_MS = 8 * 60 * 60 * 1000;

function ownLabel(table: Readonly<Record<string, string>>, value: string, fallback = value): string {
  return Object.hasOwn(table, value) ? table[value] : fallback;
}

function pad2(n: number): string {
  return String(n).padStart(2, '0');
}

/**
 * Deterministically convert an ISO-8601 UTC/offset timestamp to Beijing time (UTC+8)
 * without relying on host OS timezone or locale settings.
 */
export function formatBeijingTime(
  isoTimestamp: string | null | undefined,
  options?: { includeLabel?: boolean },
): string {
  if (!isoTimestamp || typeof isoTimestamp !== 'string') return '';
  const trimmed = isoTimestamp.trim();
  const parsedMs = Date.parse(trimmed);
  if (!Number.isFinite(parsedMs)) return trimmed;

  const bj = new Date(parsedMs + BEIJING_OFFSET_MS);
  const formatted =
    `${bj.getUTCFullYear()}-${pad2(bj.getUTCMonth() + 1)}-${pad2(bj.getUTCDate())} ` +
    `${pad2(bj.getUTCHours())}:${pad2(bj.getUTCMinutes())}:${pad2(bj.getUTCSeconds())}`;
  return options?.includeLabel === false ? formatted : `${formatted}（北京时间）`;
}

export const ROLE_LABELS: Record<string, string> = {
  admin: '管理员',
  reviewer: '审核员',
  editor: '资料维护员',
  contributor: '资料维护员',
};

export function formatRoleLabel(role: string | null | undefined): string {
  if (!role) return '未知角色';
  return ownLabel(ROLE_LABELS, role);
}

export const ACTOR_ID_LABELS: Record<string, string> = {
  local_maintainer: '本地维护员',
  local_reviewer: '本地审核员',
  local_contributor: '本地资料维护员',
  contrib_a: '资料维护员 A',
  contrib_b: '资料维护员 B',
  reviewer_a: '审核员 A',
  reviewer_b: '审核员 B',
};

export function formatActorLabel(actorId: string | null | undefined): string {
  if (!actorId) return '未知操作人';
  return ownLabel(ACTOR_ID_LABELS, actorId);
}

export function formatActorWithRole(
  actorId: string | null | undefined,
  actorRole?: string | null,
): string {
  const name = formatActorLabel(actorId);
  if (!actorRole) return name;
  return `${name}（${formatRoleLabel(actorRole)}）`;
}

export const VERIFICATION_STATUS_LABELS: Record<string, string> = {
  unverified: '待核验',
  verified: '已核验',
  'community-verified': '已核验',
};

export function formatVerificationStatus(status: string | null | undefined): string {
  if (!status) return '待核验';
  return ownLabel(VERIFICATION_STATUS_LABELS, status);
}

export const VERIFICATION_SOURCE_LABELS: Record<string, string> = {
  'community-submission': '群友提交核验',
  'maintainer-verified': '维护员核验',
  'script-sync': '自动同步待核',
};

export const CURTAIN_TYPE_LABELS: Record<CurtainAirbagType, string> = {
  full: '前后贯穿式全覆盖',
  short: '短气帘（非完整贯穿）',
  'high-trim-only': '仅高配车型配备',
  none: '无侧气帘',
  unknown: '形态待核实',
};

export const CURTAIN_TYPE_OPTIONS: { value: CurtainAirbagType; label: string }[] = [
  { value: 'unknown', label: CURTAIN_TYPE_LABELS.unknown },
  { value: 'full', label: CURTAIN_TYPE_LABELS.full },
  { value: 'short', label: CURTAIN_TYPE_LABELS.short },
  { value: 'high-trim-only', label: CURTAIN_TYPE_LABELS['high-trim-only'] },
  { value: 'none', label: CURTAIN_TYPE_LABELS.none },
];

export function formatCurtainType(val: string | null | undefined): string {
  if (!val) return CURTAIN_TYPE_LABELS.unknown;
  return ownLabel(CURTAIN_TYPE_LABELS, val);
}

export const SILHOUETTE_LABELS: Record<string, string> = {
  sedan: '三厢轿车',
  fastback: '溜背轿车',
  'shooting-brake': '猎装车',
  hatchback: '两厢车',
  suv: 'SUV',
  mpv: 'MPV',
};

export const DLT_VALUE_LABELS: Record<string, string> = {
  yes: '配备动态锁舌',
  no: '未配备动态锁舌',
  unknown: '待核实',
};

export const RISK_CLASS_LABELS: Record<string, string> = {
  low: '低风险（复核通过后可导出）',
  low_risk_ready: '低风险（复核通过后可导出）',
  v1_paused: '涉及核心安全/共识字段（首版仅可人工复核，暂缓自动发布）',
  high: '高风险（需正式双人复核签名）',
  awaiting_03c: '高风险（需正式双人复核签名）',
  policy_redline: '触发保护红线（禁止导出）',
  validation_failed: '资料校验未通过（需修正）',
};

export const RISK_CLASS_SHORT_LABELS: Record<WorkbenchRiskClass, string> = {
  low_risk_ready: '低风险可导出',
  v1_paused: '涉及核心安全/共识（首版暂缓发布）',
  awaiting_03c: '高风险（待正式复核签名）',
  policy_redline: '触发保护红线',
  validation_failed: '校验未通过',
};

export function formatRiskClassLabel(riskClass: string | null | undefined): string {
  if (!riskClass) return '草稿尚未生成修改对照';
  return ownLabel(RISK_CLASS_LABELS, riskClass);
}

export const DIFF_CODE_LABELS: Record<string, string> = {
  CATALOG: '目录信息',
  FORMATTING: '格式整理',
  FIELD: '基础资料',
  SAFETY: '安全配置',
  NEW_SAFETY: '安全配置',
  HIGH: '高风险',
  VERIFIED_FIELD: '高风险',
  VERIFICATION: '红线拦截',
  IDENTITY: '红线拦截',
  SAFETY_FIELD_REMOVED: '高风险',
  SAFETY_TYPE_CHANGED: '高风险',
  PROFILE_PROTECTED_CHANGE: '红线拦截',
  CAR_ADDED: '新增车型',
  CAR_REMOVED_OR_RENAMED: '红线拦截',
  ORDER: '排序调整',
  IMAGE_ADDED: '新增图片',
  IMAGE_REMOVED: '红线拦截',
  IMAGE_REPLACED: '红线拦截',
  IMAGE_REFERENCE: '红线拦截',
  LINK_REMOVED: '红线拦截',
  EVIDENCE_REMOVED: '红线拦截',
  REPORT_ADDED: '碰撞报告',
  REPORT_CHANGED: '红线拦截',
  REPORT_REMOVED: '红线拦截',
  REPORT_REASSIGNED: '红线拦截',
  REPORT_ORDER_OR_SET: '碰撞报告',
  PREFERRED_REPORT_CHANGED: '红线拦截',
  BULK_SAFETY: '高风险',
  BULK_CLEAR: '高风险',
  UNEXPLAINED_JSON_CHANGE: '红线拦截',
};

export const DIFF_CODE_DETAIL_LABELS: Record<string, string> = {
  CATALOG: '目录信息更新',
  FORMATTING: '文件格式整理',
  FIELD: '基础资料修改',
  SAFETY: '安全配置修改',
  NEW_SAFETY: '新增车型安全配置',
  VERIFIED_FIELD: '已核验车型资料修改',
  VERIFICATION: '核验状态变动',
  IDENTITY: '基础身份变动',
  SAFETY_FIELD_REMOVED: '安全字段被移除',
  SAFETY_TYPE_CHANGED: '安全字段类型变更',
  PROFILE_PROTECTED_CHANGE: '只读证据档案变动',
  CAR_ADDED: '新增待核验车型',
  CAR_REMOVED_OR_RENAMED: '删除或更名既有车型',
  ORDER: '车型展示排序调整',
  IMAGE_ADDED: '新增图片资料',
  IMAGE_REMOVED: '删除既有图片',
  IMAGE_REPLACED: '替换既有图片',
  IMAGE_REFERENCE: '修改封面图引用',
  LINK_REMOVED: '删除既有溯源外链',
  EVIDENCE_REMOVED: '删除既有证据图',
  REPORT_ADDED: '新增碰撞测试报告',
  REPORT_CHANGED: '修改既有碰撞报告',
  REPORT_REMOVED: '删除既有碰撞报告',
  REPORT_REASSIGNED: '跨车转移碰撞报告',
  REPORT_ORDER_OR_SET: '碰撞报告顺序或集合变动',
  PREFERRED_REPORT_CHANGED: '首选展示报告变动',
  BULK_SAFETY: '批量安全配置变动',
  BULK_CLEAR: '批量清空字段',
  UNEXPLAINED_JSON_CHANGE: '未解释的数据变动',
};

export function formatDiffCodeLabel(code: string): string {
  return ownLabel(DIFF_CODE_LABELS, code, '高风险');
}

export function formatDiffCodeDetail(code: string): string {
  return ownLabel(DIFF_CODE_DETAIL_LABELS, code, '其他变更');
}

export const FIELD_PATH_LABELS: Record<string, string> = {
  // Catalog metadata
  'catalog.updatedAt': '资料更新日期',
  'catalog.version': '目录版本号',
  'catalog.disclaimer': '免责声明',
  updatedAt: '资料更新日期',
  version: '目录版本号',
  disclaimer: '免责声明',

  // Top-level car fields
  id: '车型编号',
  brand: '品牌',
  model: '车型名称',
  code: '车型代号',
  imageUrl: '车型封面图',
  energyType: '能源类型',
  bodyType: '车身形式',
  silhouette: '车身轮廓样式',
  dataSourceType: '数据来源类型',
  dataSourceNote: '资料来源补充说明',
  dataNote: '资料补充说明',
  verificationStatus: '核验状态',
  verificationSource: '核验来源',
  pinPriority: '置顶权重',
  syncedAt: '同步日期',
  verifiedAt: '核验日期',
  safetyTags: '安全特色标签',
  keywords: '搜索关键词',
  searchKeywords: '搜索关键词',
  referenceLinks: '外链溯源资料',
  sources: '外链溯源资料',
  evidenceImages: '证据图片',
  contributors: '贡献者署名',
  safetyProfile: '字段级证据档案（只读）',
  crashTests: '碰撞测试报告',

  // Price
  price: '价格信息',
  'price.msrpMin': '指导价下限（万元）',
  'price.msrpMax': '指导价上限（万元）',
  'price.referenceOtdMin': '参考落地价下限（万元）',
  'price.referenceOtdMax': '参考落地价上限（万元）',
  'price.note': '价格补充说明',
  'price.quotes': '行情报价线索',

  // Airbags
  'hardware.airbags': '安全气囊配置',
  'hardware.airbags.baseCount': '最低配气囊数量',
  'hardware.airbags.testedCount': '送测版本气囊数量',
  'hardware.airbags.curtainStandard': '侧气帘是否全系标配',
  'hardware.airbags.curtainType': '侧气帘形态',
  'hardware.airbags.knee': '膝部气囊',
  'hardware.airbags.center': '前排中央气囊',
  'hardware.airbags.rearSide': '后排侧气囊',
  'hardware.airbags.note': '气囊配置说明',

  // Seatbelts
  'hardware.seatbelts': '安全带配置',
  'hardware.seatbelts.front': '前排安全带',
  'hardware.seatbelts.front.type': '前排安全带类型',
  'hardware.seatbelts.front.dlt': '前排动态锁舌（DLT）',
  'hardware.seatbelts.front.trimWarning': '前排安全带高低配差异提示',
  'hardware.seatbelts.front.note': '前排安全带说明',
  'hardware.seatbelts.rear': '后排安全带',
  'hardware.seatbelts.rear.type': '后排安全带类型',
  'hardware.seatbelts.rear.dlt': '后排动态锁舌（DLT）',
  'hardware.seatbelts.rear.trimWarning': '后排安全带高低配差异提示',
  'hardware.seatbelts.rear.note': '后排安全带说明',

  // Body structure
  'hardware.bodyStructure': '车身结构与用料',
  'hardware.bodyStructure.highStrengthSteelRatio': '高强度钢占比（%）',
  'hardware.bodyStructure.hotFormedSteelRatio': '热成型钢占比（%）',
  'hardware.bodyStructure.frontBumperMaterial': '前防撞梁材质',
  'hardware.bodyStructure.rearBumperMaterial': '后防撞梁材质',

  // Active safety / ADAS
  'hardware.activeSafety': '主动安全配置',
  'hardware.activeSafety.aebStandard': '自动紧急制动（AEB）是否全系标配',
  'hardware.activeSafety.l2Standard': 'L2 组合辅助驾驶是否全系标配',
  'hardware.activeSafety.blindSpotWarning': '盲区监测预警',
  'hardware.adas': '主动安全与辅助驾驶配置',
  'hardware.adas.aebStandard': '自动紧急制动（AEB）是否全系标配',
  'hardware.adas.l2Standard': 'L2 组合辅助驾驶是否全系标配',
  'hardware.adas.blindSpotWarning': '盲区监测预警',

  // Battery safety
  'hardware.batterySafety': '动力电池安全',
  'hardware.batterySafety.chemistry': '电芯化学体系',
  'hardware.batterySafety.packProtection': '电池包防护结构',
  'hardware.batterySafety.cellSupplier': '电芯供应商',
  'hardware.batterySafety.note': '电池安全说明',

  // Group advice
  groupAdvice: '群内共识与选购建议',
  'groupAdvice.oneLiner': '一句话总结 / 避坑提示',
  'groupAdvice.consensusLevel': '群内共识评级',
  'groupAdvice.recommendedTrim': '推荐起买配置版本',
  'groupAdvice.highlights': '核心安全亮点',
  'groupAdvice.pitfalls': '重点避坑事项',

  // Crash test subfields
  'crashTests.agency': '碰撞报告 · 测评机构',
  'crashTests.testYear': '碰撞报告 · 测试年份',
  'crashTests.protocolVersion': '碰撞报告 · 测评规程',
  'crashTests.testedTrim': '碰撞报告 · 送测配置版本',
  'crashTests.trimWarning': '碰撞报告 · 高低配差异提示',
  'crashTests.domesticDiffNote': '碰撞报告 · 国内外配置差异说明',
  'crashTests.reportUrl': '碰撞报告 · 官方报告链接',
  'crashTests.summary': '碰撞报告 · 中保研主项评级',
  'crashTests.summary.crashworthinessAndRepair': '碰撞报告 · 耐撞性与维修经济性',
  'crashTests.summary.occupantSafety': '碰撞报告 · 车内乘员安全',
  'crashTests.summary.pedestrianSafety': '碰撞报告 · 车外行人安全',
  'crashTests.summary.safetyAssist': '碰撞报告 · 车辆辅助安全',
  'crashTests.ncapScores': '碰撞报告 · NCAP 星级与得分率',
  'crashTests.ncapScores.stars': '碰撞报告 · 星级评定',
  'crashTests.ncapScores.overallRate': '碰撞报告 · 综合得分率（%）',
  'crashTests.ncapScores.occupantRate': '碰撞报告 · 乘员保护得分率（%）',
  'crashTests.ncapScores.childOccupantRate': '碰撞报告 · 儿童乘员保护得分率（%）',
  'crashTests.ncapScores.pedestrianRate': '碰撞报告 · 行人保护得分率（%）',
  'crashTests.ncapScores.activeSafetyRate': '碰撞报告 · 主动安全得分率（%）',
  'crashTests.iihsSummary': '碰撞报告 · IIHS 评级摘要',
  'crashTests.iihsSummary.award': '碰撞报告 · IIHS 奖项',
  'crashTests.iihsSummary.smallOverlapFront': '碰撞报告 · 正面小偏置碰撞',
  'crashTests.iihsSummary.moderateOverlapFront': '碰撞报告 · 正面中度偏置碰撞',
  'crashTests.iihsSummary.sideImpact': '碰撞报告 · 侧面碰撞',
  'crashTests.iihsSummary.crashPrevention': '碰撞报告 · 前碰撞预防',
  'crashTests.iihsSummary.headlights': '碰撞报告 · 大灯评级',
  'crashTests.details': '碰撞报告 · 细分项成绩',
  'crashTests.details.driverSmallOverlap25': '碰撞报告 · 主驾 25% 偏置碰撞',
  'crashTests.details.passengerSmallOverlap25': '碰撞报告 · 副驾 25% 偏置碰撞',
  'crashTests.details.sideImpact': '碰撞报告 · 侧面碰撞',
  'crashTests.details.roofStrength': '碰撞报告 · 车顶强度',
  'crashTests.details.whiplashSeats': '碰撞报告 · 座椅鞭打测试',
  'crashTests.details.aebCarToCar': '碰撞报告 · AEB 车对车',
  'crashTests.details.aebVulnerableRoadUsers': '碰撞报告 · AEB 车对行人/骑行者',
  'crashTests.details.additionalNotes': '碰撞报告 · 细项补充说明',
};

const KNOWN_TOP_SECTIONS = new Set([
  'catalog',
  'price',
  'hardware',
  'groupAdvice',
  'crashTests',
  'safetyTags',
  'keywords',
  'searchKeywords',
  'referenceLinks',
  'sources',
  'evidenceImages',
  'contributors',
  'safetyProfile',
  'id',
  'brand',
  'model',
  'code',
  'imageUrl',
  'energyType',
  'bodyType',
  'silhouette',
  'dataSourceType',
  'dataSourceNote',
  'dataNote',
  'verificationStatus',
  'verificationSource',
  'pinPriority',
  'syncedAt',
  'verifiedAt',
  'updatedAt',
  'version',
  'disclaimer',
]);

function normalizeFieldPath(rawPath: string, target?: string): string {
  const trimmed = (rawPath || '').trim();
  if (!trimmed) {
    if (target === 'cars') return '车型列表顺序';
    if (target?.startsWith('public/images/')) return '图片文件';
    return '';
  }
  if (target === 'catalog' && !trimmed.startsWith('catalog.')) {
    return `catalog.${trimmed}`;
  }
  // Strip leading "<carId>." when someone passes a full target+path string
  const firstDot = trimmed.indexOf('.');
  if (firstDot > 0) {
    const prefix = trimmed.slice(0, firstDot);
    const rest = trimmed.slice(firstDot + 1);
    if (!KNOWN_TOP_SECTIONS.has(prefix) && !prefix.startsWith('crashTests[')) {
      const restTop = rest.split(/[.[]/, 1)[0];
      if (KNOWN_TOP_SECTIONS.has(restTop)) {
        return rest;
      }
    }
  }
  return trimmed;
}

export function formatFieldPathZh(rawPath: string, target?: string): string {
  const normalized = normalizeFieldPath(rawPath, target);
  if (!normalized) {
    if (target === 'cars') return '车型列表顺序';
    if (target?.startsWith('public/images/')) return '证据/车型图片文件';
    return '整车资料';
  }
  if (Object.hasOwn(FIELD_PATH_LABELS, normalized)) {
    return FIELD_PATH_LABELS[normalized];
  }
  // Handle crashTests[agency:id].subpath
  const crashMatch = /^crashTests\[[^\]]+\]\.(.+)$/.exec(normalized);
  if (crashMatch) {
    const sub = `crashTests.${crashMatch[1]}`;
    if (Object.hasOwn(FIELD_PATH_LABELS, sub)) return FIELD_PATH_LABELS[sub];
    return `碰撞测试报告（${crashMatch[1]}）`;
  }
  if (normalized.startsWith('crashTests[')) {
    return '碰撞测试报告';
  }
  if (normalized.startsWith('safetyProfile.')) {
    return '字段级证据档案（只读）';
  }
  if (normalized.startsWith('public/images/evidence/')) {
    return '新增证据图片文件';
  }
  if (normalized.startsWith('public/images/cars/')) {
    return '车型封面图片文件';
  }
  // Fallback for nested array index paths like price.quotes[0].priceText
  const strippedIdx = normalized.replace(/\[\d+\]/g, '');
  if (Object.hasOwn(FIELD_PATH_LABELS, strippedIdx)) {
    return FIELD_PATH_LABELS[strippedIdx];
  }
  const top = strippedIdx.split('.', 1)[0];
  if (Object.hasOwn(FIELD_PATH_LABELS, top)) {
    return `${FIELD_PATH_LABELS[top]}（其他子项）`;
  }
  return `其他资料项（${normalized}）`;
}

export interface DiffFormatContext {
  side?: 'before' | 'after';
  code?: string;
  target?: string;
  evidenceAssets?: EvidenceAssetSummary[];
  carEvidenceImages?: { url?: string; caption?: string; category?: string; source?: string }[];
}

function normalizeEnumPath(fieldPath?: string): string {
  if (!fieldPath) return '';
  return normalizeFieldPath(fieldPath).replace(/\[\d+\]/g, '');
}

/**
 * Strictly allowlisted enum translation: ONLY translate string values when the field path
 * is an explicit enum field, using that field's dedicated mapping table.
 * Free-text fields (e.g. price.note, groupAdvice.oneLiner, dataSourceNote, keywords)
 * MUST always return their original string verbatim.
 */
function formatEnumStringZh(val: string, fieldPath?: string): string {
  const path = normalizeEnumPath(fieldPath);
  if (!path) return val;

  switch (path) {
    case 'hardware.airbags.curtainType':
      return ownLabel(CURTAIN_TYPE_LABELS, val);
    case 'hardware.seatbelts.front.dlt':
    case 'hardware.seatbelts.rear.dlt':
      return ownLabel(DLT_VALUE_LABELS, val);
    case 'energyType':
      return ownLabel(ENERGY_LABELS, val);
    case 'bodyType':
      return ownLabel(BODY_LABELS, val);
    case 'silhouette':
      return ownLabel(SILHOUETTE_LABELS, val);
    case 'verificationStatus':
      return ownLabel(VERIFICATION_STATUS_LABELS, val);
    case 'verificationSource':
      return ownLabel(VERIFICATION_SOURCE_LABELS, val);
    case 'groupAdvice.consensusLevel':
      return ownLabel(CONSENSUS_LABELS, val);
    case 'dataSourceType':
      return ownLabel(DATA_SOURCE_LABELS, val);
    case 'safetyTags':
      return ownLabel(SAFETY_TAG_LABELS, val);
    case 'referenceLinks.type':
    case 'sources.type':
      return ownLabel(REFERENCE_LINK_TYPE_LABELS, val);
    case 'evidenceImages.category':
      return ownLabel(EVIDENCE_CATEGORY_LABELS, val);
    case 'status':
    case 'reviewStatus':
      return ownLabel(AUDIT_STATUS_LABELS, val);
    case 'riskClass':
      return ownLabel(RISK_CLASS_LABELS, val);
    default:
      return val;
  }
}

function formatByteSizeZh(bytes: unknown): string | null {
  if (typeof bytes !== 'number' || !Number.isFinite(bytes) || bytes < 0) return null;
  if (bytes < 1024) return `${bytes} B`;
  return `${(bytes / 1024).toFixed(1)} KB`;
}

function isPlainObject(val: unknown): val is Record<string, unknown> {
  return Boolean(val) && typeof val === 'object' && !Array.isArray(val);
}

function isImageManifestOrAssetObject(val: Record<string, unknown>, context?: DiffFormatContext): boolean {
  if (
    context?.code === 'IMAGE_ADDED' ||
    context?.code === 'IMAGE_REMOVED' ||
    context?.code === 'IMAGE_REPLACED'
  ) {
    return true;
  }
  const hasShaAndSize = typeof val.sha256 === 'string' && ('size' in val || 'sizeBytes' in val || 'references' in val);
  const hasEvidenceFields =
    ('caption' in val || 'boundFieldPath' in val || 'fieldKey' in val || 'targetField' in val) &&
    ('url' in val || 'canonicalUrl' in val || 'sha256' in val || 'stagingPath' in val || 'hash' in val);
  return hasShaAndSize || hasEvidenceFields;
}

function formatImageObjectZh(rec: Record<string, unknown>, context?: DiffFormatContext): string {
  const sha = typeof rec.sha256 === 'string' ? rec.sha256 : undefined;
  const rawUrl =
    typeof rec.canonicalUrl === 'string'
      ? rec.canonicalUrl
      : typeof rec.url === 'string'
        ? rec.url
        : undefined;
  const targetUrl =
    context?.target && context.target.startsWith('public/')
      ? context.target.slice('public'.length)
      : undefined;

  let refUrl = rawUrl ?? targetUrl;
  if (!refUrl && Array.isArray(rec.references)) {
    for (const pair of rec.references) {
      if (Array.isArray(pair) && typeof pair[1] === 'string') {
        refUrl = pair[1];
        break;
      }
    }
  }

  // NEVER pull metadata from the new draft when rendering the "before" side,
  // otherwise adding a source/caption to an existing image would mask the real diff.
  const allowLiveLookup = context?.side === 'after';
  const matchedAsset = allowLiveLookup
    ? context?.evidenceAssets?.find(
        (a) => (sha && a.sha256 === sha) || (refUrl && a.canonicalUrl === refUrl),
      )
    : undefined;
  const matchedCarImg = allowLiveLookup
    ? context?.carEvidenceImages?.find((img) => refUrl && img.url === refUrl)
    : undefined;

  const isCover =
    (context?.target?.startsWith('public/images/cars/') ?? false) ||
    (refUrl?.startsWith('/images/cars/') ?? false);

  const catRaw =
    (typeof rec.category === 'string' ? rec.category : undefined) ??
    matchedAsset?.category ??
    matchedCarImg?.category;
  const catLabel =
    catRaw && Object.hasOwn(EVIDENCE_CATEGORY_LABELS, catRaw)
      ? EVIDENCE_CATEGORY_LABELS[catRaw as EvidenceImageCategory]
      : undefined;

  const caption =
    (typeof rec.caption === 'string' && rec.caption.trim() ? rec.caption.trim() : undefined) ??
    (matchedAsset?.caption?.trim() || undefined) ??
    (matchedCarImg?.caption?.trim() || undefined);

  const fieldRaw =
    (typeof rec.boundFieldPath === 'string' && rec.boundFieldPath.trim() ? rec.boundFieldPath.trim() : undefined) ??
    (typeof rec.fieldKey === 'string' && rec.fieldKey.trim() ? rec.fieldKey.trim() : undefined) ??
    (typeof rec.targetField === 'string' && rec.targetField.trim() ? rec.targetField.trim() : undefined) ??
    (matchedAsset?.boundFieldPath?.trim() || undefined);

  const sourceText =
    (typeof rec.sourceNote === 'string' && rec.sourceNote.trim() ? rec.sourceNote.trim() : undefined) ??
    (typeof rec.source === 'string' && rec.source.trim() ? rec.source.trim() : undefined) ??
    (typeof rec.origin === 'string' && rec.origin.trim() ? rec.origin.trim() : undefined) ??
    (matchedAsset?.sourceNote?.trim() || undefined) ??
    (matchedCarImg?.source?.trim() || undefined);

  const width = typeof rec.width === 'number' ? rec.width : matchedAsset?.width;
  const height = typeof rec.height === 'number' ? rec.height : matchedAsset?.height;
  const sizeText = formatByteSizeZh(rec.sizeBytes ?? rec.size ?? matchedAsset?.sizeBytes);

  const parts: string[] = [];
  if (isCover) {
    parts.push('车型封面图');
  } else {
    const titlePrefix = catLabel ? `[${catLabel}] ` : '证据图片：';
    parts.push(`${titlePrefix}${caption ?? '已上传图片'}`);
  }
  if (fieldRaw) {
    parts.push(`关联字段：${formatFieldPathZh(fieldRaw)}`);
  }
  if (sourceText) {
    parts.push(`来源：${sourceText}`);
  }
  if (typeof width === 'number' && typeof height === 'number') {
    parts.push(`尺寸：${width}×${height}`);
  }
  if (sizeText) {
    parts.push(`大小：${sizeText}`);
  }
  return parts.join(' · ');
}

function isCarRecordObject(val: Record<string, unknown>, context?: DiffFormatContext): boolean {
  if (context?.code === 'CAR_ADDED' || context?.code === 'CAR_REMOVED_OR_RENAMED') {
    return true;
  }
  return (
    typeof val.id === 'string' &&
    typeof val.brand === 'string' &&
    (typeof val.model === 'string' || typeof val.name === 'string') &&
    ('hardware' in val || 'verificationStatus' in val || 'price' in val)
  );
}

function formatCarSummaryZh(rec: Record<string, unknown>): string {
  const lines: string[] = [];
  const brand = typeof rec.brand === 'string' ? rec.brand : '';
  const model =
    typeof rec.model === 'string' ? rec.model : typeof rec.name === 'string' ? rec.name : '';
  if (brand || model) {
    lines.push(`车型：${[brand, model].filter(Boolean).join(' ')}`);
  }
  const energy =
    typeof rec.energyType === 'string'
      ? (ownLabel(ENERGY_LABELS, rec.energyType))
      : '';
  const body =
    typeof rec.bodyType === 'string'
      ? (ownLabel(BODY_LABELS, rec.bodyType))
      : '';
  if (energy || body) {
    lines.push(`能源与车身：${[energy, body].filter(Boolean).join(' · ')}`);
  }
  if (isPlainObject(rec.price)) {
    const min = rec.price.msrpMin;
    const max = rec.price.msrpMax;
    if (typeof min === 'number' && typeof max === 'number') {
      lines.push(min === 0 && max === 0 ? '指导价：待补充' : `指导价：${min}–${max} 万元`);
    }
  }
  if (typeof rec.verificationStatus === 'string') {
    lines.push(`核验状态：${formatVerificationStatus(rec.verificationStatus)}`);
  }
  if (isPlainObject(rec.hardware) && isPlainObject(rec.hardware.airbags)) {
    const ab = rec.hardware.airbags;
    const parts: string[] = [];
    if (typeof ab.baseCount === 'number') parts.push(`最低配 ${ab.baseCount} 气囊`);
    if (typeof ab.testedCount === 'number') parts.push(`送测 ${ab.testedCount} 气囊`);
    if (typeof ab.curtainStandard === 'boolean') {
      parts.push(ab.curtainStandard ? '全系标配侧气帘' : '非全系标配侧气帘');
    }
    if (typeof ab.curtainType === 'string') {
      parts.push(`形态：${formatCurtainType(ab.curtainType)}`);
    }
    if (parts.length > 0) {
      lines.push(`气囊配置：${parts.join('，')}`);
    }
  }
  if (isPlainObject(rec.groupAdvice) && typeof rec.groupAdvice.oneLiner === 'string' && rec.groupAdvice.oneLiner.trim()) {
    lines.push(`一句话总结：${rec.groupAdvice.oneLiner.trim()}`);
  }
  return lines.length > 0 ? lines.join('\n') : '整车资料记录';
}

function formatQuoteItemZh(rec: Record<string, unknown>): string {
  const date = typeof rec.date === 'string' && rec.date.trim() ? rec.date.trim() : '';
  let priceDisplay = '';
  if (typeof rec.priceText === 'string' && rec.priceText.trim()) {
    priceDisplay = rec.priceText.trim();
  } else if (typeof rec.price === 'number' && Number.isFinite(rec.price)) {
    priceDisplay = `${rec.price} 万`;
  } else if (typeof rec.price === 'string' && rec.price.trim()) {
    priceDisplay = rec.price.trim();
  }
  const conditions =
    (typeof rec.conditions === 'string' && rec.conditions.trim() ? rec.conditions.trim() : '') ||
    (typeof rec.note === 'string' && rec.note.trim() ? rec.note.trim() : '');
  const source = typeof rec.source === 'string' && rec.source.trim() ? rec.source.trim() : '';
  const parts = [date, priceDisplay, conditions, source].filter(Boolean);
  return parts.length > 0 ? parts.join(' · ') : '行情报价记录';
}

function formatStructuredSubObjectZh(val: Record<string, unknown>, path: string): string | null {
  if (path === 'hardware') {
    const parts: string[] = [];
    if (isPlainObject(val.airbags)) {
      const ab = val.airbags;
      const abText: string[] = [];
      if (typeof ab.baseCount === 'number') abText.push(`最低配 ${ab.baseCount} 气囊`);
      if (typeof ab.curtainStandard === 'boolean') {
        abText.push(ab.curtainStandard ? '标配侧气帘' : '非标配侧气帘');
      }
      if (typeof ab.curtainType === 'string') {
        abText.push(`形态：${formatCurtainType(ab.curtainType)}`);
      }
      if (abText.length > 0) parts.push(`气囊（${abText.join('、')}）`);
    }
    if (isPlainObject(val.activeSafety)) {
      const act = val.activeSafety;
      const actText: string[] = [];
      if (typeof act.aebStandard === 'boolean') actText.push(`AEB：${act.aebStandard ? '标配' : '非标配'}`);
      if (typeof act.l2Standard === 'boolean') actText.push(`L2：${act.l2Standard ? '标配' : '非标配'}`);
      if (actText.length > 0) parts.push(`主动安全（${actText.join('、')}）`);
    }
    if (isPlainObject(val.bodyStructure)) {
      const bs = val.bodyStructure;
      const bsText: string[] = [];
      if (typeof bs.highStrengthSteelRatio === 'number') bsText.push(`高强钢 ${bs.highStrengthSteelRatio}%`);
      if (typeof bs.hotFormedSteelRatio === 'number') bsText.push(`热成型钢 ${bs.hotFormedSteelRatio}%`);
      if (bsText.length > 0) parts.push(`车身（${bsText.join('、')}）`);
    }
    return parts.length > 0 ? parts.join('；') : '主被动安全硬件配置';
  }
  if (path === 'groupAdvice') {
    const lines: string[] = [];
    if (typeof val.consensusLevel === 'string') {
      lines.push(`共识评级：${ownLabel(CONSENSUS_LABELS, val.consensusLevel)}`);
    }
    if (typeof val.oneLiner === 'string' && val.oneLiner.trim()) {
      lines.push(`一句话总结：${val.oneLiner.trim()}`);
    }
    if (typeof val.recommendedTrim === 'string' && val.recommendedTrim.trim()) {
      lines.push(`推荐版本：${val.recommendedTrim.trim()}`);
    }
    return lines.length > 0 ? lines.join('\n') : '群内共识与起买建议';
  }
  if (path === 'hardware.batterySafety') {
    const parts: string[] = [];
    if (typeof val.chemistry === 'string' && val.chemistry) parts.push(`电芯：${val.chemistry}`);
    if (typeof val.packProtection === 'string' && val.packProtection) parts.push(`防护：${val.packProtection}`);
    if (typeof val.cellSupplier === 'string' && val.cellSupplier) parts.push(`供应商：${val.cellSupplier}`);
    return parts.length > 0 ? parts.join(' · ') : '动力电池安全配置';
  }
  return null;
}

/**
 * Format a diff before/after value into plain Chinese while keeping numbers, dates,
 * free-text prose, and full array contents intact, and hiding SHA-256 / internal paths / raw JSON
 * from reviewer-facing cells.
 */
export function formatDiffValueZh(
  val: unknown,
  fieldPath?: string,
  context?: DiffFormatContext,
): string {
  if (val === undefined) return '（未设置）';
  if (val === null) return '未填写';
  if (typeof val === 'boolean') return val ? '是' : '否';
  if (typeof val === 'number') return String(val);
  if (typeof val === 'string') {
    if (val === '') return '（空）';
    return formatEnumStringZh(val, fieldPath);
  }
  const path = normalizeEnumPath(fieldPath);
  if (Array.isArray(val)) {
    if (val.length === 0) return '（空列表）';
    if (context?.code === 'EVIDENCE_REMOVED') {
      const count = typeof val[2] === 'number' ? val[2] : 1;
      return `移除了 ${count} 张既有证据图片`;
    }
    if (val.every((item) => typeof item === 'string')) {
      const mapped = (val as string[]).map((item) =>
        path === 'safetyTags' ? (ownLabel(SAFETY_TAG_LABELS, item)) : item,
      );
      return mapped.join('、');
    }
    if (path === 'referenceLinks' || path === 'sources') {
      return val
        .map((item) => {
          if (isPlainObject(item)) {
            const typeText =
              typeof item.type === 'string' && Object.hasOwn(REFERENCE_LINK_TYPE_LABELS, item.type)
                ? REFERENCE_LINK_TYPE_LABELS[item.type as ReferenceLinkType]
                : '';
            const label = typeof item.label === 'string' ? item.label : '';
            const url = typeof item.url === 'string' ? item.url : '';
            return `${typeText ? `[${typeText}] ` : ''}${label}${url ? `（${url}）` : ''}`;
          }
          return String(item);
        })
        .join('\n');
    }
    if (path === 'price.quotes') {
      return val
        .map((item) => (isPlainObject(item) ? formatQuoteItemZh(item) : String(item)))
        .join('\n');
    }
    if (path === 'evidenceImages' || val.every((item) => isPlainObject(item) && isImageManifestOrAssetObject(item))) {
      return val
        .map((item) => (isPlainObject(item) ? formatImageObjectZh(item, context) : String(item)))
        .join('\n');
    }
    if (path === 'crashTests') {
      return val
        .map((item) => {
          if (isPlainObject(item)) {
            const agency = typeof item.agency === 'string' ? item.agency : '测评机构';
            const year = typeof item.testYear === 'number' ? `${item.testYear}年` : '';
            const trim = typeof item.testedTrim === 'string' ? item.testedTrim : '';
            return [agency, year, trim].filter(Boolean).join(' · ');
          }
          return String(item);
        })
        .join('\n');
    }
    return `共 ${val.length} 条明细（可在下方技术详情展开查看原始数据）`;
  }
  if (isPlainObject(val)) {
    if (path === 'price.quotes') {
      return formatQuoteItemZh(val);
    }
    if (isCarRecordObject(val, context)) {
      return formatCarSummaryZh(val);
    }
    if (isImageManifestOrAssetObject(val, context)) {
      return formatImageObjectZh(val, context);
    }
    const subSummary = formatStructuredSubObjectZh(val, path);
    if (subSummary) {
      return subSummary;
    }
    return '结构化资料对象（可在下方技术详情展开查看原始数据）';
  }
  return String(val);
}

export function formatDiffValueDetailZh(
  val: unknown,
  fieldPath?: string,
  previewLimit = 220,
  context?: DiffFormatContext,
): { preview: string; full: string; truncated: boolean } {
  const full = formatDiffValueZh(val, fieldPath, context);
  if (full.length <= previewLimit) {
    return { preview: full, full, truncated: false };
  }
  return {
    preview: `${full.slice(0, previewLimit - 3)}...`,
    full,
    truncated: true,
  };
}

/**
 * Translate backend risk reason sentences (which may embed raw dot paths or script names)
 * into readable plain Chinese for reviewers.
 */
export function formatRiskReasonZh(reason: string): string {
  const trimmed = reason.trim();

  const safetyMatch = /^修改安全字段\s+([^\s（(]+)(?:（[^）]*）)?$/.exec(trimmed);
  if (safetyMatch) {
    return `修改了「${formatFieldPathZh(safetyMatch[1])}」（首版暂缓自动发布）`;
  }

  const nonWhitelistMatch = /^修改非首版白名单字段\s+([^\s（(]+)(?:（[^）]*）)?$/.exec(trimmed);
  if (nonWhitelistMatch) {
    return `修改了「${formatFieldPathZh(nonWhitelistMatch[1])}」（首版暂缓自动发布）`;
  }

  const crashMatch = /^新增或变更碰撞报告\s+'([^']+)'/.exec(trimmed);
  if (crashMatch) {
    return '新增或调整了碰撞测试报告（首版暂缓自动发布）';
  }

  const addCarMatch = /^新增车型\s+'([^']+)'/.exec(trimmed);
  if (addCarMatch) {
    return `新增待核验车型提案「${addCarMatch[1]}」（首版暂缓自动发布）`;
  }

  const delCarMatch = /^删除车型\s+'([^']+)'/.exec(trimmed);
  if (delCarMatch) {
    return `禁止删除既有车型「${delCarMatch[1]}」（触发保护红线）`;
  }

  const metaMatch = /^修改目录元数据\s+([^\s（(]+)/.exec(trimmed);
  if (metaMatch) {
    return `修改了「${formatFieldPathZh(metaMatch[1], 'catalog')}」（首版暂缓自动发布）`;
  }

  if (trimmed.includes('catalog_guard 0 BLOCK') && trimmed.includes('validate_cars PASS')) {
    return '仅修改了待核验车型的基础资料或新增合规证据，全部规则校验均已通过，经双人复核后可导出候选包';
  }

  if (trimmed.startsWith('数据契约或 validate_cars.py 校验未通过')) {
    return trimmed.replace('数据契约或 validate_cars.py 校验未通过', '资料格式或规则校验未通过');
  }

  if (trimmed.includes('命中 catalog_guard 策略永久红线')) {
    return '涉及受保护红线字段（如删除既有记录或修改锁定身份），系统已拦截导出';
  }

  if (trimmed.includes('人工审核不等于 03-C 密码学签名审批')) {
    return '涉及已核验车型或高风险字段变更：人工内容复核不等于正式双人签名放行，首版暂不支持直接导出';
  }

  return trimmed
    .replace(/catalog_guard\.py|catalog_guard/g, '安全规则检查')
    .replace(/validate_cars\.py|validate_cars/g, '资料校验规则');
}

export const AUDIT_ACTION_LABELS: Record<string, string> = {
  report_lead_created: '提交碰撞报告线索',
  report_lead_received: '接收碰撞报告线索',
  'open-review': '开始审核', 'release-review': '释放审核', withdraw: '撤回修改',
  version_package: '生成单版本候选包', version_rebind: '重新绑定草稿版本',
  version_release: '释放版本审核', version_create: '创建版本草稿', version_save: '保存版本草稿', version_submit: '提交版本申请',
  version_withdraw: '撤回版本申请', version_cancel: '取消版本申请', version_start: '开始审核版本',
  version_return: '退回版本申请', version_approve: '核准本机版本映射', version_reject: '拒绝版本申请',
  draft_created: '创建草稿',
  draft_saved: '保存草稿',
  draft_updated: '保存草稿',
  submitted: '提交待审核',
  submit_validation_failed: '提交校验未通过',
  approved: '审核通过',
  review_approved: '审核通过',
  approve_human: '审核通过',
  rejected: '驳回提交',
  review_rejected: '驳回提交',
  reject: '驳回提交',
  returned: '退回修改',
  request_changes: '退回修改',
  exported: '导出候选包',
  exported_for_manual_pr: '导出候选包',
  export_blocked_high_risk: '高风险导出已拦截',
  evidence_uploaded: '上传证据图片',
  evidence_deleted: '移除证据图片',
  stale_conflict_detected: '状态校验冲突',
  kill_switch_updated: '调整写入开关',
  ai_candidates_imported: '导入 AI 辅助候选',
  ai_candidate_adopted: '采纳 AI 建议到草稿',
  ai_candidate_dismissed: '忽略 AI 建议',
  ai_candidate_disposed: '处置 AI 建议',
};

const AI_DISPOSITION_ACTION_LABELS: Record<string, string> = {
  adopted_to_form: '采纳 AI 建议到草稿',
  ignored: '忽略 AI 建议',
  dismissed: '忽略 AI 建议',
  manual_filled: '标记已人工直填',
  pending: '重置 AI 建议为待处理',
  pending_review: '重置 AI 建议为待处理',
};

const AI_DISPOSITION_RESULT_LABELS: Record<string, string> = {
  adopted_to_form: '已采纳到草稿',
  ignored: '已忽略',
  dismissed: '已忽略',
  manual_filled: '已人工直填',
  pending: '待处理',
  pending_review: '待处理',
};

export function formatAuditActionZh(
  action: string,
  metadata?: Record<string, unknown> | null,
): string {
  if (action === 'ai_candidate_disposed' && metadata) {
    const disp =
      typeof metadata.toDisposition === 'string'
        ? metadata.toDisposition
        : typeof metadata.disposition === 'string'
          ? metadata.disposition
          : undefined;
    if (disp && Object.hasOwn(AI_DISPOSITION_ACTION_LABELS, disp)) {
      return AI_DISPOSITION_ACTION_LABELS[disp];
    }
  }
  return ownLabel(AUDIT_ACTION_LABELS, action);
}

/**
 * Translate backend-generated English system audit notes into clear plain Chinese
 * while strictly preserving all human-authored review comments and submission notes verbatim.
 */
export function formatAuditReasonZh(
  evt: Pick<ReviewEventRecord, 'action' | 'reason' | 'metadata'>,
): string {
  const raw = (evt.reason ?? '').trim();
  const meta = evt.metadata ?? {};

  if (evt.action === 'ai_candidate_disposed' && /^Disposed AI candidate\b/.test(raw)) {
    const match = /^Disposed AI candidate\s+\S+\s+\(([^)]+)\):\s*\S+\s*->\s*(\S+)/.exec(raw);
    const fieldKey =
      (typeof meta.targetFieldKey === 'string' && meta.targetFieldKey) ||
      (typeof meta.fieldPath === 'string' && meta.fieldPath) ||
      match?.[1] ||
      '';
    const disp =
      (typeof meta.toDisposition === 'string' && meta.toDisposition) ||
      (typeof meta.disposition === 'string' && meta.disposition) ||
      match?.[2] ||
      '';
    const fieldLabel = fieldKey ? formatFieldPathZh(fieldKey) : '目标字段';
    const dispLabel = ownLabel(AI_DISPOSITION_RESULT_LABELS, disp);
    return `已将「${fieldLabel}」的 AI 建议标记为：${dispLabel}`;
  }

  if (evt.action === 'ai_candidates_imported' && /^Imported AI candidate batch\b/.test(raw)) {
    const countMatch = /\((\d+)\s+items/.exec(raw);
    const modelMatch = /model=([^)]+)\)/.exec(raw);
    const count = typeof meta.itemCount === 'number' ? meta.itemCount : countMatch ? Number(countMatch[1]) : undefined;
    const model =
      (typeof meta.modelName === 'string' && meta.modelName) || (modelMatch ? modelMatch[1] : undefined);
    const countPart = count !== undefined ? `${count} 条` : '一批';
    return `已导入 ${countPart} AI 辅助建议${model ? `（来源模型：${model}）` : ''}`;
  }

  if (evt.action === 'evidence_uploaded' && /^Uploaded evidence\s*\(/.test(raw)) {
    const match = /^Uploaded evidence\s*\(([^)]+)\):\s*(.*)$/.exec(raw);
    const fieldPath =
      (typeof meta.boundFieldPath === 'string' && meta.boundFieldPath) || match?.[1] || 'evidenceImages';
    const caption = match?.[2]?.trim() || '';
    return `已上传证据图片（关联「${formatFieldPathZh(fieldPath)}」）${caption ? `：${caption}` : ''}`;
  }

  if (evt.action === 'evidence_deleted' && /^Deleted staged evidence\b/.test(raw)) {
    return '已移除一张已暂存的证据图片';
  }

  if (evt.action === 'exported_for_manual_pr' && /^Exported sanitized candidate bundle\b/.test(raw)) {
    // The audit record can precede both anchor synchronization and the receipt.
    const bundleName =
      (typeof meta.bundleName === 'string' && meta.bundleName) ||
      raw.replace(/^Exported sanitized candidate bundle\s+/, '').trim();
    const name = isBundleName(bundleName) ? `（${bundleName}）` : '';
    return `请核对原单和候选包${name}，确认导出是否完成。`;
  }

  if (evt.action === 'export_blocked_high_risk' && /^Blocked export attempt for status\b/.test(raw)) {
    const blockedStatus =
      (typeof meta.blockedStatus === 'string' && meta.blockedStatus) ||
      raw.replace(/^Blocked export attempt for status\s+/, '').trim();
    return `当前处于「${formatAuditStatusZh(blockedStatus)}」状态，系统已拦截导出操作`;
  }

  if (evt.action === 'stale_conflict_detected') {
    // Preserve custom Chinese notes verbatim; classify backend English/technical conflict messages accurately.
    if (/[\u4e00-\u9fff]/.test(raw)) {
      return evt.reason;
    }
    // 1. Catalog baseline updated (normal upstream commit/catalog advance)
    if (
      /^(Active baseCommit moved|Repository HEAD moved|Base catalog (?:raw|JSON) SHA-256 drifted|Target car base SHA-256 drifted)\b/i.test(
        raw,
      )
    ) {
      return '正式目录基线已更新，需基于最新目录重新核对提交';
    }
    // 2. Evidence file missing or integrity check failed
    if (
      /^(Frozen evidence bindings|Evidence bindings drifted|Staged evidence|Evidence file|Non-regular file)/i.test(
        raw,
      ) ||
      /\bevidence\b.*(missing|corrupt|mismatch|drifted|diverges|failed)/i.test(raw)
    ) {
      return '关联证据文件缺失或校验失败，请重新核对上传';
    }
    // 3. Validation rules or release policy changed
    if (
      /^(Rule script verification failed|Trusted rule scripts drifted|Risk classification drifted|validate_cars\.py or data contract no longer passes)\b/i.test(
        raw,
      ) ||
      /\b(rule scripts?|policy|allowlist|whitelist)\b.*(drifted|changed|failed|mismatch)/i.test(raw)
    ) {
      return '目录校验规则或发布策略已变更，需重新复核';
    }
    // 4. Frozen snapshot corrupted or digest mismatch
    if (
      /^(Missing required frozen snapshot field|Frozen (?:candidate|images manifest|diff|structuralDiffs)|Candidate (?:raw|canonical JSON|images manifest) SHA-256 drifted|Authoritative (?:diff|structuralDiffs) SHA-256 drifted)/i.test(
        raw,
      ) ||
      /\b(corrupted|digest mismatch|diverges from|failed canonical encoding)\b/i.test(raw)
    ) {
      return '冻结候选快照异常损坏，请联系开发者核查';
    }
    // 5. Fallback for unrecognized English/technical system interruption (never mislabel as normal baseline update)
    return '系统检测到异常阻断，请展开下方技术详情供开发者核查';
  }

  return evt.reason;
}

export const AUDIT_STATUS_LABELS: Record<string, string> = {
  draft: '草稿',
  submitted: '待审核',
  changes_requested: '退回修改',
  human_rejected: '已驳回',
  human_approved_low_risk_ready: '审核通过（可导出）',
  human_approved_blocked_v1_paused: '审核通过（首版暂缓发布）',
  human_approved_blocked_awaiting_03c: '审核通过（待正式签名）',
  human_approved_blocked_policy_redline: '审核通过（红线拦截）',
  validation_failed: '校验未通过',
  stale_conflict: '底表已更新',
  exporting_manual_pr: '导出待确认',
  exported_for_manual_pr: '已记录导出操作',
  true: '已开启',
  false: '已关闭',
};

export function formatAuditStatusZh(status: string | null | undefined): string {
  if (status === null || status === undefined || status === '') return '新建';
  return ownLabel(AUDIT_STATUS_LABELS, status);
}

export function formatAuditStatusFlowZh(
  fromStatus: string | null | undefined,
  toStatus: string | null | undefined,
): string {
  if (!fromStatus && !toStatus) return '';
  const fromText = formatAuditStatusZh(fromStatus);
  const toText = toStatus ? formatAuditStatusZh(toStatus) : '无';
  return `${fromText} → ${toText}`;
}

export const PLAIN_STATUS_LABELS: Record<WorkbenchStatus, string> = {
  draft: '草稿中',
  submitted: '待人工审核',
  changes_requested: '退回修改',
  human_rejected: '已驳回',
  human_approved_low_risk_ready: '人工复核通过 · 低风险可导出',
  human_approved_blocked_v1_paused: '人工复核通过 · 首版暂缓发布',
  human_approved_blocked_awaiting_03c: '人工复核通过 · 待正式复核签名',
  human_approved_blocked_policy_redline: '人工复核通过 · 触发保护红线',
  validation_failed: '校验未通过',
  stale_conflict: '底表已更新 · 需重新提交审核',
  exporting_manual_pr: '导出待确认',
  exported_for_manual_pr: '已导出候选包',
};

const AI_REASON_MESSAGES: Record<string, string> = {
  CROSS_CAR_CANDIDATE: '该 AI 候选包对应的是其他车型，请先切换到对应车型草稿后再导入',
  BUNDLE_TOO_LARGE: '候选包体积超出 1 MB 上限，无法导入',
  EMPTY_BUNDLE: '候选包内容为空，请确认文件完整后重试',
  MALFORMED_JSON: '候选包文件格式不正确，无法解析',
  DUPLICATE_JSON_KEY: '候选包中存在重复字段，已拒绝导入',
  PRIVATE_OR_UNSAFE_TEXT: '候选包包含不合规或敏感文本（如本机路径、联系方式等），已拒绝导入',
  NON_PENDING_REVIEW: '候选包中的条目必须为待人工核对状态，已拒绝导入',
  SCHEMA_VALIDATION_FAILED: '候选包格式不符合规范，请确认来源文件是否正确',
  UNDOWNGRADED_RULE_FLAGS: '候选包中存在未按规则降级的风险条目，已拒绝导入',
  INVALID_ITEMS_COUNT: '候选包条目数量超出限制（最多 200 条）',
  NON_FINITE_NUMBER: '候选包包含无效数值，已拒绝导入',
};

const API_ERROR_MESSAGES: Record<string, string> = {
  WRITE_UNCONFIRMED: '暂时无法确认操作结果。请保留本页输入，先核对原单。若需重试，请在本页用相同内容重试。',
  SWITCH_UNCONFIRMED: '没有收到完整的开关回执。请先核对页顶的当前写入状态，状态未知时请重新读取。',
  INVALID_RESPONSE: '收到的资料不完整，请保留当前输入并重新读取。',
  OUTDATED_RESPONSE: '返回的资料与已读取的修订不符。请保留本页输入，刷新列表后重新打开原单核对。',
  WORKBENCH_DISABLED: '工作台写入开关当前已关闭，请先由管理员在顶部开启写入后再操作',
  INVALID_TOKEN: '一次性登录口令无效，请核对启动终端中显示的口令后重试',
  TOKEN_ALREADY_USED: '本次启动生成的一次性登录口令已使用并作废，请重启本地工作台获取新口令',
  TOO_MANY_ATTEMPTS: '尝试次数过多，请稍后再试或重启本地工作台',
  UNAUTHENTICATED: '登录状态已失效，请重新登录',
  FORBIDDEN: '当前账号没有执行该操作的权限',
  IDOR_FORBIDDEN: '你没有权限编辑或查看这条草稿记录',
  SELF_REVIEW_FORBIDDEN: '为确保双人核验，不能审核自己参与编辑的提交，请切换其他审核员账号',
  VERSION_CONFLICT: '记录已更新，请保留当前输入并刷新核对最新版本',
  REVIEW_BUSY: '已有审核员开审，请刷新查看最新状态。',
  BASE_RECHECK_FAILED: '无法核对原基线、车型身份或摘要，请检查来源文件。',
  TEAM_FILE_INVALID: '复核单格式、车型或范围不符，请从已采纳的普通修订或国内版本申请重新下载。',
  TEAM_CATALOG_CHANGED: '团队与本机的车型目录不同，请对照最新档案重新复核。',
  TEAM_CHECK_FAILED: '未通过正式目录校验或涉及受保护字段，已停止交接。',
  REBIND_PROTECTED: '含安全改动、证据图或 AI 候选的草稿不能直接换版本，请保留原稿并另建草稿。',
  VERSION_SOURCE_INVALID: '请核对来源，使用受支持的小写域名和完整的 HTTPS 详情页，不带端口、参数或片段。',
  VERSION_DUPLICATE: '这个车系已有相同的年款、代际、动力和配置组合，请核对已登记版本。',
  VERSION_IDENTITY_CHANGED: '纠错只能补齐待核实项或更新来源。新版本请另行登记，原资料有误请联系站长复核。',
  VERSION_UNCHANGED: '版本资料和来源均未变化，请核对后再保存。',
  VERSION_NO_NEW_KEYWORDS: '没有独立新增的版本关键词。请填写该版本专用词，或保留原车关键词不变。',
  VERSION_ALREADY_MAPPED: '这个版本已经登记，请使用纠错入口。',
  DEVICE_BUSY: '另一设备正在编辑此草稿。请停止在该设备上保存，两分钟后再试。',
  APPLICATION_BUSY: '该车已有进行中的申请，请等待处理完成或先撤回原申请。',
  CAR_ALREADY_LISTED: '已有同名车型或申请。请先查找车型或查看草稿，补充年款、动力或配置请使用「新增版本或纠错」。',
  CAR_IDENTIFIER_CONFLICT: '系统分配的编号发生冲突，请保留填写内容并联系管理员。',
  VERSION_EXPORT_BLOCKED: '当前版本资料暂不支持按整车导出。',
  STALE_CONFLICT: '底表车型资料已更新，请重新核对草稿并重新提交审核',
  HIGH_RISK_RELEASE_BLOCKED: '本提交涉及高风险或首版暂缓发布字段，系统已拦截导出',
  LOCKED_FIELD: '该字段由系统红线锁定，当前模式下不允许修改',
  UNKNOWN_FIELD: '提交内容包含未识别的字段，请刷新页面后重试',
  UNTRUSTED_DOMAIN: '该外链域名不在官方与权威测评备案白名单内，请更换合规来源链接',
  INVALID_URL: '外链地址格式无效，请输入完整的官方或测评报告网址',
  CROSS_CAR_PATH: '车型编号或图片路径与当前编辑车型不一致，已拦截',
  UNSTAGED_EVIDENCE_PATH: '新增证据图片必须通过下方上传按钮提交，不能直接填写图片路径',
  IMAGE_TOO_LARGE: '图片体积超出 5 MB 限制，请压缩后重新上传',
  PAYLOAD_TOO_LARGE: '提交内容体积超出限制，请精简后重试',
  INVALID_IMAGE: '图片文件损坏或格式不支持，请上传有效的图片文件',
  IMAGE_COLLISION: '图片文件名与现有资料冲突，请重试上传',
  IMAGE_DECODE_BUSY: '图片正在处理中，请稍候几秒再试',
  IMAGE_DECODE_TIMEOUT: '图片处理超时，请换一张较小的图片重试',
  QUOTA_EXCEEDED: '已达到单次防拆单累计导出上限，请先合入已有候选包后再继续',
  CSRF_INVALID: '页面安全校验已过期，请刷新页面后重试',
  ORIGIN_INVALID: '请求来源地址校验未通过，请通过本地工作台页面正常访问',
  INVALID_CANDIDATE: 'AI 候选包校验未通过，请确认文件完整且与当前车型匹配',
  ADOPTION_NOT_ALLOWED: '该条 AI 建议不满足一键回填条件，请对照原文手工填写',
  INVALID_DISPOSITION_NOTE: '核对说明格式不合规或包含敏感内容，请修改后重试',
  NOT_FOUND: '未找到对应记录，请刷新列表后重试',
  INVALID_STATE: '当前记录状态不允许执行此操作，请刷新页面查看最新状态',
  VALIDATION_ERROR: '填写内容未通过校验，请核对必填项与格式要求',
  LEDGER_FROZEN: '导出防篡改账本状态异常，系统已自动冻结导出以保护数据安全',
  AUDIT_ANCHOR_FROZEN: '审核历史防篡改校验异常，系统已自动冻结写入操作',
  RULES_BASELINE_MISMATCH: '本地规则文件与当前基线版本不一致，系统已自动保护拦截',
  DEMO_IDENTITY_EXPORT_FORBIDDEN: '演示账号仅用于本地体验，不能直接导出正式候选包',
};

export interface FormattedApiError {
  message: string;
  technicalCode?: string;
  rawMessage?: string;
}

export function formatApiErrorZh(err: unknown, fallback = '操作失败，请稍后重试'): FormattedApiError {
  if (err instanceof WorkbenchApiError) {
    const reasonCode =
      err.details && typeof err.details.reasonCode === 'string' ? err.details.reasonCode : undefined;
    const technicalCode = reasonCode ? `${err.code}:${reasonCode}` : err.code;
    if (reasonCode && Object.hasOwn(AI_REASON_MESSAGES, reasonCode)) {
      return {
        message: AI_REASON_MESSAGES[reasonCode],
        technicalCode,
        rawMessage: err.message,
      };
    }
    if (Object.hasOwn(API_ERROR_MESSAGES, err.code)) {
      return {
        message: API_ERROR_MESSAGES[err.code],
        technicalCode,
        rawMessage: err.message,
      };
    }
    return {
      message: fallback,
      technicalCode,
      rawMessage: err.message,
    };
  }
  if (err instanceof Error && err.message) {
    return { message: err.message };
  }
  return { message: fallback };
}
