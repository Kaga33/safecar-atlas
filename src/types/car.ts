/** 碰撞测试评级代码 */
export type SafetyGrade = 'G+' | 'G' | 'A' | 'M' | 'P' | 'N/A';

/** 能源类型 */
export type EnergyType = 'ice' | 'hybrid' | 'ev';

/** 车身形式 */
export type BodyType = 'sedan' | 'suv' | 'mpv';

/** 工程蓝图车身精细轮廓类型 */
export type SilhouetteVariant =
  | 'sedan'
  | 'fastback'
  | 'shooting-brake'
  | 'hatchback'
  | 'suv'
  | 'mpv';

/** 权威碰撞测试机构 */
export type TestAgency = 'C-IASI' | 'C-NCAP' | 'IIHS' | 'Euro-NCAP';

/** 历史推荐分级仅供原档复核。已核验但未评级用 unrated，待核验用 pending-review。 */
export type ConsensusLevel =
  | 'benchmark'
  | 'reliable'
  | 'caution-low-trim'
  | 'warning'
  | 'unrated'
  | 'pending-review';

/** 数据来源印记 */
export type DataSourceType = 'official-tested' | 'trim-inferred' | 'community-untested';

/** 车型资料核验状态 */
export type VerificationStatus = 'community-verified' | 'unverified';

/** 核验来源渠道 */
export type VerificationSource = 'community-submission' | 'maintainer-verified' | 'script-sync';

/** 硬核安全筛选标签枚举 */
export type SafetyTagId =
  | 'ciasi-core-all-g'
  | 'ciasi-all-g-plus'
  | 'safety-parity'
  | 'rear-pretensioner'
  | 'high-strength-steel-80'
  | 'standard-curtain-airbag'
  | 'standard-center-airbag'
  | 'standard-aeb';

/** 价格筛选区间 */
export type PriceRangeId = 'all' | 'under-10' | '10-15' | '15-20' | '20-30' | 'over-30';

/** 列表排序方式 */
export type SortOption = 'default' | 'price-asc' | 'price-desc' | 'verified-desc';

/** 匿名群内行情线索 */
export interface MarketQuote {
  date: string;
  source: string;
  priceText: string;
  conditions: string;
}

/** 价格信息（单位：万元） */
export interface PriceInfo {
  /** 官方指导价下限（万元） */
  msrpMin: number;
  /** 官方指导价上限（万元） */
  msrpMax: number;
  /** 群友参考落地价下限（万元） */
  referenceOtdMin?: number;
  /** 群友参考落地价上限（万元） */
  referenceOtdMax?: number;
  /** 价格补充说明（如终端优惠或选装包影响） */
  note?: string;
  /** 近期群内匿名行情线索 */
  quotes?: MarketQuote[];
}

/** C-IASI 四大主项碰撞成绩矩阵 */
export interface CrashSummaryRatings {
  /** 耐撞性与维修经济性指数 */
  crashworthinessAndRepair: SafetyGrade;
  /** 车内乘员安全指数 */
  occupantSafety: SafetyGrade;
  /** 车外行人安全指数 */
  pedestrianSafety: SafetyGrade;
  /** 车辆辅助安全指数 */
  safetyAssist: SafetyGrade;
}

/** C-NCAP / Euro-NCAP 星级与得分率 */
export interface NcapScores {
  /** 星级（5.5 表示 5星+） */
  stars: number;
  /** 综合得分率（%），Euro-NCAP 可省略 */
  overallRate?: number;
  /** 乘员保护得分率（%） */
  occupantRate: number;
  /** 儿童乘员保护得分率（%，Euro-NCAP 常见） */
  childOccupantRate?: number;
  /** 行人/VRU 保护得分率（%） */
  pedestrianRate: number;
  /** 主动安全得分率（%） */
  activeSafetyRate: number;
}

/** IIHS TSP+/TSP 与核心分项评级 */
export interface IihsSummary {
  award: 'TSP+' | 'TSP' | 'None';
  smallOverlapFront: SafetyGrade;
  moderateOverlapFront: SafetyGrade;
  sideImpact: SafetyGrade;
  crashPrevention: SafetyGrade;
  headlights?: SafetyGrade;
}

/** 碰撞细分项评级 */
export interface CrashDetailRatings {
  /** 主驾侧正面 25% 小偏置碰撞 */
  driverSmallOverlap25: SafetyGrade;
  /** 副驾侧正面 25% 小偏置碰撞 */
  passengerSmallOverlap25: SafetyGrade;
  /** 侧面碰撞 */
  sideImpact: SafetyGrade;
  /** 车顶强度 */
  roofStrength: SafetyGrade;
  /** 座椅/头枕鞭打测试 */
  whiplashSeats: SafetyGrade;
  /** AEB 车对车自动紧急制动 */
  aebCarToCar: SafetyGrade;
  /** AEB 车对行人/二轮车（VRU） */
  aebVulnerableRoadUsers: SafetyGrade;
  /** 细项测试补充说明 */
  additionalNotes?: string;
}

/** 碰撞测试完整记录 */
export interface CrashTestRecord {
  /** 测试机构 */
  agency: TestAgency;
  /** 测试发布年份 */
  testYear: number;
  /** 测试规程版本（如 2023版规程 / 2024版规程） */
  protocolVersion: string;
  /** 实际送检/抽检的具体配置版本 */
  testedTrim: string;
  /** 高配测得成绩与低配差异警示 */
  trimWarning?: string;
  /** 海外版与国产版在轴距、气囊数、防撞梁、热成型钢等方面的差异说明 */
  domesticDiffNote?: string;
  /** C-IASI 四大主项评级 */
  summary?: CrashSummaryRatings;
  /** C-NCAP / Euro-NCAP 星级与得分率 */
  ncapScores?: NcapScores;
  /** IIHS 奖项与核心分项评级 */
  iihsSummary?: IihsSummary;
  /** 细分项目评级与补充说明 */
  details?: Partial<CrashDetailRatings> & { additionalNotes?: string };
  /** 官方报告溯源外链 */
  reportUrl?: string | null;
}

/** 精准多溯源链接类型 */
export type ReferenceLinkType =
  | 'ciasi'
  | 'cncap'
  | 'iihs'
  | 'euroncap'
  | 'teardown'
  | 'official-spec'
  | 'other';

/** 群友证据图分类 */
export type EvidenceImageCategory =
  | 'airbag'
  | 'seatbelt'
  | 'body-structure'
  | 'spec-sheet'
  | 'other';

/** 群友实拍/白车身证据图 */
export interface EvidenceImage {
  url: string;
  caption: string;
  category?: EvidenceImageCategory;
  source?: string;
}

/** 群友数据贡献署名（支持同一车型多位贡献者按模块署名） */
export interface ContributorRecord {
  name: string;
  items: string[];
  date?: string;
}

/** 精准多溯源链接 */
export interface ReferenceLink {
  label: string;
  url: string;
  type: ReferenceLinkType;
}

/** 只确认预紧和限力，不表示驱动方式、预紧器数量、动态锁舌或具体座位。 */
export const GENERAL_PRETENSIONER = '预紧限力式（机构未细分）';
export const SEATBELT_TYPES = [
  '火药双预紧限力',
  '电机预紧限力',
  '火药预紧限力',
  GENERAL_PRETENSIONER,
  '仅限力式',
  '普通锁止式',
  '待核实',
] as const;
export type SeatbeltRestraintType = (typeof SEATBELT_TYPES)[number];

/** DLT 动态锁舌配备状态 */
export type DltStatus = 'yes' | 'no' | 'unknown';

/** 单排安全带规格 */
export interface SeatbeltRowSpec {
  type: SeatbeltRestraintType;
  dlt: DltStatus;
  /** 高低配安全带差异警示（低配减配预紧或限力时填写，卡片与抽屉统一高亮提示） */
  trimWarning?: string;
  note?: string;
}

/** 约束安全带系统规格（前/后排分开） */
export interface SeatbeltSpec {
  front: SeatbeltRowSpec;
  rear: SeatbeltRowSpec;
}

/** 侧气帘覆盖形态/配置类型 */
export type CurtainAirbagType = 'full' | 'short' | 'high-trim-only' | 'none' | 'unknown';

/** 气囊配置规格 */
export interface AirbagSpec {
  /** 全系最低配气囊数量 */
  baseCount: number;
  /** 送测版本气囊数量 */
  testedCount: number;
  /** 侧气帘是否全系标配（所有配置均配备侧气帘，与是否前后贯穿形态独立） */
  curtainStandard: boolean;
  /** 侧气帘覆盖形态/配置细分（短气帘、低配减配、无侧气帘等） */
  curtainType?: CurtainAirbagType;
  /** 是否配备膝部气囊 */
  knee: boolean;
  /** 是否配备前排中央（远端）气囊 */
  center: boolean;
  /** 是否配备后排侧气囊 */
  rearSide: boolean;
  /** 气囊配置补充说明 */
  note?: string;
}

/** 车身结构与用料规格 */
export interface BodyStructureSpec {
  /** 高强度钢（或钢铝混合）占比（%），官方未公开精确比例时为 null */
  highStrengthSteelRatio: number | null;
  /** 热成型钢占比（%），官方未公开精确比例时为 null */
  hotFormedSteelRatio: number | null;
  /** 前防撞梁材质与结构说明 */
  frontBumperMaterial: string;
  /** 后防撞梁材质说明 */
  rearBumperMaterial?: string;
}

/** 主动安全硬件标配情况 */
export interface ActiveSafetySpec {
  /** AEB 自动紧急制动是否全系标配 */
  aebStandard: boolean;
  /** L2 级组合辅助驾驶是否全系标配 */
  l2Standard: boolean;
  /** 是否提供盲区监测预警 */
  blindSpotWarning?: boolean;
}

/** 新能源电池安全规格 */
export interface BatterySafetySpec {
  /** 电芯化学体系（如磷酸铁锂 / 三元锂） */
  chemistry: string;
  /** 电池包封装与底盘防护结构 */
  packProtection: string;
  /** 电芯供应商 */
  cellSupplier?: string;
  /** 电池安全补充说明 */
  note?: string;
}

/** 主被动安全硬件汇总 */
export interface SafetyHardware {
  airbags: AirbagSpec;
  seatbelts: SeatbeltSpec;
  bodyStructure: BodyStructureSpec;
  activeSafety: ActiveSafetySpec;
  /** 纯燃油车为 null */
  batterySafety: BatterySafetySpec | null;
}

/** 选购建议与避坑指南 */
export interface GroupAdvice {
  /** 卡片底部一句话总结/避坑提示 */
  oneLiner: string;
  /** 保留历史值，与整车核验状态分开。 */
  consensusLevel: ConsensusLevel;
  /** 推荐起买配置版本 */
  recommendedTrim: string;
  /** 核心安全亮点 */
  highlights: string[];
  /** 重点避坑事项 */
  pitfalls: string[];
}

/** 单台车型完整数据结构 */
export interface CarModel {
  /** 可选的车内证据索引，独立于整车核验。 */
  safetyProfile?: SafetyProfileV1;
  /** 唯一标识（用于对比与 URL 定位） */
  id: string;
  /** 品牌名称 */
  brand: string;
  /** 车型名称 */
  model: string;
  /** 工业代号/图鉴编号（无图占位卡片展示） */
  code: string;
  /** 实车图 URL，暂无或加载失败时自动降级为车身工程轮廓卡片 */
  imageUrl: string | null;
  /** 能源类型 */
  energyType: EnergyType;
  /** 车身类型 */
  bodyType: BodyType;
  /** 可选：工程蓝图精细轮廓类型（缺省时按 bodyType 与能源自动推断） */
  silhouette?: SilhouetteVariant;
  /** 数据来源印记 */
  dataSourceType: DataSourceType;
  /** 同系推演或暂无实测时的资料来源/配置差异说明 */
  dataSourceNote?: string;
  /** 车型资料核验状态（待核验车型默认折叠） */
  verificationStatus: VerificationStatus;
  /** 核验来源渠道（群友提交核验 / 站长核验 / 脚本同步） */
  verificationSource?: VerificationSource;
  /** 手动置顶权重（越大在默认排序越靠前，默认 0） */
  pinPriority?: number;
  /** 脚本最后同步日期（YYYY-MM-DD） */
  syncedAt?: string;
  /** 车型资料核验日期（YYYY-MM-DD，仅已核验车型填写） */
  verifiedAt?: string;
  /** 价格信息 */
  price: PriceInfo;
  /** 客观硬核安全筛选标签 */
  safetyTags: SafetyTagId[];
  /** 搜索别名/关键词（含英文代号、俗称等） */
  keywords: string[];
  /** 多机构碰撞测试报告数组（空数组代表暂无官方碰撞测试） */
  crashTests: CrashTestRecord[];
  /** 主被动安全硬件 */
  hardware: SafetyHardware;
  /** 群友实话与避坑指南 */
  groupAdvice: GroupAdvice;
  /** 精准多溯源链接 */
  referenceLinks: ReferenceLink[];
  /** 实拍/白车身证据图（详情抽屉展示） */
  evidenceImages?: EvidenceImage[];
  /** 群友共创贡献者署名（含具体贡献项） */
  contributors?: ContributorRecord[];
}

/** cars.json 顶层文档结构 */
export interface CarCatalogData {
  version: string;
  updatedAt: string;
  disclaimer: string;
  cars: CarModel[];
}

/** 旧档案可保留钢材标签，主站不再按该标签展示或筛选。 */
export type FilterTagId = Exclude<SafetyTagId, 'high-strength-steel-80'>;

/** 前端筛选与排序状态 */
export interface FilterState {
  query: string;
  priceRange: PriceRangeId;
  energyTypes: EnergyType[];
  bodyTypes: BodyType[];
  safetyTags: FilterTagId[];
  sortBy: SortOption;
}

/** 枚举中文映射字典 */
export const ENERGY_LABELS: Record<EnergyType, string> = {
  ice: '燃油',
  hybrid: '混动',
  ev: '纯电',
};

export const BODY_LABELS: Record<BodyType, string> = {
  sedan: '轿车',
  suv: 'SUV',
  mpv: 'MPV',
};

export const CONSENSUS_LABELS: Record<ConsensusLevel, string> = {
  benchmark: '安全标杆',
  reliable: '稳妥推荐',
  'caution-low-trim': '慎选低配',
  warning: '避坑预警',
  unrated: '未评级',
  'pending-review': '待核验',
};

export const VERIFICATION_LABELS: Record<VerificationStatus, string> = {
  'community-verified': '资料已核验',
  unverified: '资料待核验',
};

export const DATA_SOURCE_LABELS: Record<DataSourceType, string> = {
  'official-tested': '权威实测',
  'trim-inferred': '同系配置推演',
  'community-untested': '群友共创 · 暂无实测',
};

export const SAFETY_TAG_LABELS: Record<SafetyTagId, string> = {
  'ciasi-core-all-g': '中保研全G',
  'ciasi-all-g-plus': '三项全G+',
  'safety-parity': '全系安全平权',
  'rear-pretensioner': '后排预紧安全带',
  'high-strength-steel-80': '高强钢铝>80%',
  'standard-curtain-airbag': '标配侧气帘',
  'standard-center-airbag': '标配中置气囊',
  'standard-aeb': '标配 AEB（限本档）',
};

export const REFERENCE_LINK_TYPE_LABELS: Record<ReferenceLinkType, string> = {
  ciasi: '中保研',
  cncap: 'C-NCAP',
  iihs: 'IIHS',
  euroncap: 'E-NCAP',
  teardown: '拆车实测',
  'official-spec': '官方配置表',
  other: '参考资料',
};

export const EVIDENCE_CATEGORY_LABELS: Record<EvidenceImageCategory, string> = {
  airbag: '气囊/气帘',
  seatbelt: '安全带',
  'body-structure': '白车身',
  'spec-sheet': '配置表',
  other: '实拍资料',
};

export const DLT_LABELS: Record<DltStatus, string> = {
  yes: '配备 DLT',
  no: '无 DLT',
  unknown: 'DLT 未知',
};

export const SEATBELT_WEIGHT: Record<SeatbeltRestraintType, number | null> = {
  电机预紧限力: 5,
  火药双预紧限力: 5,
  火药预紧限力: 4,
  [GENERAL_PRETENSIONER]: null, // 未细分机构，不参与安全带判优。
  仅限力式: 2,
  普通锁止式: 1,
  待核实: 0,
};

export const GRADE_LABELS: Record<SafetyGrade, string> = {
  'G+': '优秀+',
  G: '优秀',
  A: '良好',
  M: '一般',
  P: '较差',
  'N/A': '未测',
};

export const GRADE_WEIGHT: Record<SafetyGrade, number> = {
  'G+': 5,
  G: 4,
  A: 3,
  M: 2,
  P: 1,
  'N/A': 0,
};

export type SafetyReviewState =
  | { status: 'pending'; checkedAt?: never }
  | { status: 'checked'; checkedAt: string };
export type SafetyClaimScope =
  | { kind: 'all' | 'unknown' }
  | { kind: 'entry' | 'mid_high' | 'specific'; trimIds: string[] }
  | { kind: 'package'; trimIds: string[]; packageId: string };
export type SafetySubject = { versionId: string; scope: SafetyClaimScope };
export type SafetySourceSubject =
  | ({ kind: 'sale' } & SafetySubject)
  | { kind: 'sample'; reportKey: string };

export const safetyHardwareKeys = [
  'hardware.airbags.curtainStandard', 'hardware.airbags.curtainType',
  'hardware.airbags.center', 'hardware.airbags.rearSide', 'hardware.airbags.knee',
  'hardware.airbags.baseCount', 'hardware.airbags.testedCount',
  'hardware.activeSafety.aebStandard', 'hardware.activeSafety.l2Standard',
  'hardware.activeSafety.blindSpotWarning',
] as const;
export type SafetyHardwareKey = typeof safetyHardwareKeys[number];
export type SafetyClaimTarget =
  | { fieldKey: Exclude<SafetyHardwareKey, 'hardware.airbags.testedCount'>; reportKey?: never }
  | { fieldKey: 'hardware.airbags.testedCount' | 'crashTests' | 'crashTests.domesticDiffNote'; reportKey: string };
export type SafetyClaimResult =
  | { kind: 'availability'; value: 'standard' | 'absent' | 'unknown' }
  | { kind: 'availability'; value: 'partial'; mode: 'high_trim' | 'option' | 'package' }
  | { kind: 'shape'; value: 'full' | 'short' | 'unknown' }
  | { kind: 'count'; value: 'known'; count: number }
  | { kind: 'count' | 'report'; value: 'unknown' }
  | { kind: 'report'; value: 'confirmed' };

export type SafetyEvidenceLocator = { page?: number; section?: string; excerpt?: string; region?: string };
export type SafetyPublicRef =
  | { type: 'link'; linkType: ReferenceLinkType; url: string }
  | { type: 'report'; reportKey: string }
  | { type: 'image'; url: string; sha256: string };
export interface SafetySource {
  kind: 'manual' | 'spec' | 'crash' | 'photo' | 'notice';
  ref: SafetyPublicRef;
  locator: SafetyEvidenceLocator;
  subject: SafetySourceSubject;
  credit: 'official' | 'agency' | 'anonymous';
  review: SafetyReviewState;
}
export interface SafetyClaim {
  target: SafetyClaimTarget;
  appliesTo: SafetySubject;
  result: SafetyClaimResult;
  sourceIds: string[];
  review: SafetyReviewState;
}
export interface SaleVersion {
  market: 'CN';
  modelYear: number | 'unknown';
  generationId: string;
  revisionId: string;
  trims: Record<string, string>;
  packages?: Record<string, { name: string; trimIds: string[] }>;
  basisSourceIds: string[];
}
export interface SampleLink {
  reportKey: string;
  testMarket: 'CN' | 'EU' | 'US' | 'unknown';
  sampleModelYear: number | 'unknown';
  sampleTrim: string;
  comparedTo: SafetySubject;
  relation: 'unknown' | 'different' | 'matched_fields';
  comparedFields: SafetyHardwareKey[];
  sourceIds: string[];
}
export interface SafetyProfileV1 {
  schemaVersion: 1;
  seriesId: string;
  currentVersionId: string;
  versions: Record<string, SaleVersion>;
  reports?: Record<string, SampleLink>;
  sources: Record<string, SafetySource>;
  claims: Record<string, SafetyClaim>;
}
