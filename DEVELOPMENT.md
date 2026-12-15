# 车安图鉴（safecar-atlas）开发与数据录入规范

> 本文档面向后续新对话维护代码、迭代视觉与日常向 `src/data/cars.json` 录入/更新车型数据。视觉与交互边界请同步遵守 [DESIGN.md](./DESIGN.md)。

---

## 1. 技术栈与项目目录架构

- **核心技术栈**：React 19 + TypeScript 5.8（严格模式）+ Vite 6 + Tailwind CSS v4（纯静态构建产物，无后端依赖）。
- **常用命令（Windows PowerShell 注意使用 `npm.cmd`）**：
  - `npm.cmd run dev`：启动本地 Vite 开发服务
  - `npm.cmd run validate`：运行全库数据与核验闸门验收脚本（`scripts/validate_cars.py`）
  - `npm.cmd run typecheck`：执行 `tsc --noEmit` 类型检查
  - `npm.cmd test`：执行 Vitest 单元测试（7 个测试文件，覆盖检索/PK/URL/硬件与碰撞展示/字段证据/工作台前端）
  - `npm.cmd run build`：执行 `tsc --noEmit && vite build` 生成 `dist/`（不依赖 Python，保持 EdgeOne Pages 兼容）

### 目录与文件职责
| 路径 | 职责说明 |
| --- | --- |
| `src/types/car.ts` | 核心领域模型（`CarModel`、`CrashTestRecord`、`SafetyHardware`、`SafetyProfileV1` 等）与中文枚举字典 |
| `src/data/cars.json` | 唯一车型数据源（当前 `version: "2.0.0"`，默认推荐序见第 5.1 节分层权重） |
| `src/config/links.ts` | 外部协作链接集中配置（`SUBMISSION_FORM_URL`：顶栏「提交车型 / 纠错」表单链接） |
| `src/index.css` | CSS 设计变量（语义色、评级色块、共识色条、来源印记、警示色）与 `.engineering-grid-bg` 网格底纹 |
| `src/utils/carFilters.ts` | 机构优先级排序、同义词检索（`WeakMap` 缓存）、价格格式化（`formatMsrp`）、多维过滤、列表排序与 PK 优胜项计算 |
| `src/utils/urlState.ts` | URL 直达解析（`?car=` / `?compare=`）、历史栈返回键关闭与 `localStorage` 持久化 |
| `src/utils/hardwareDisplay.ts` | 阶段 04/PR #20 硬件五态语义解析与侧气帘标配/覆盖形态解耦展示辅助（`getCurtainAirbagStatus` 等） |
| `src/utils/crashReportDisplay.ts` | 阶段 04 多机构碰撞成绩与 Euro NCAP 2023–2025 / 2026 新四维分规程展示辅助 |
| `src/utils/fieldEvidence.ts` | 阶段 05 `SafetyProfileV1` 字段级证据解析与公开文本安全校验（与后端四端一致） |
| `src/utils/useDialogFocus.ts` | 抽屉与弹窗的焦点陷阱、无障碍键盘关闭与焦点还原 Hook |
| `src/components/HeaderBar.tsx` | 单行顶栏、碰撞评级与来源说明浮层、「提交车型 / 纠错」按钮 |
| `src/components/FilterBar.tsx` | 搜索框、排序菜单、多维芯片筛选及移动端折叠抽屉 |
| `src/components/CarSilhouette.tsx` | 白底实车图 `mix-blend-multiply` 正片叠底融合与无图工程蓝图降级、右上角来源印记 |
| `src/components/SafetyMetaBadges.tsx` | 群内共识徽章、数据来源印记徽章、DLT 动态锁舌徽章、星级格式化与语义配色（`getNcapStarStyle`） |
| `src/components/GradeBadge.tsx` | 六级碰撞评级徽章（`G+`/`G`/`A`/`M`/`P`/`N/A`） |
| `src/components/HardwareDetails.tsx` | 详情抽屉与未测聚焦态硬件规格、五态配置语义与侧气帘形态分项展示组件 |
| `src/components/OverseasNotice.tsx` | IIHS / Euro-NCAP 海外测试成绩国产版差异统一警示组件 |
| `src/components/FieldEvidenceDetails.tsx` | 阶段 05 `SafetyProfileV1` 字段级证据与适用年款/市场展示组件 |
| `src/components/CarCard.tsx` | 车型主卡片（实测/海外警示/未测硬件聚焦态、客观标签、核验日期、共识总结） |
| `src/components/CarDetailDrawer.tsx` | 详情抽屉（多机构 Tab、海外差异警示、行情线索折叠、安全带模块、字段证据、多溯源按钮组、贡献者致谢） |
| `src/components/CompareDock.tsx` | 底部悬浮已选对比栏（1–3 台） |
| `src/components/CompareModal.tsx` | 多车横向 PK 弹窗（含群内共识、前/后排安全带对比、移动端 3 车双向横滑） |
| `src/workbench/` | 懒加载本地编辑与人工审核工作台前端（含 `WorkbenchApp.tsx`、大白话集中映射层 `zhLabels.ts`、`formHints.ts`、`workbenchSwitch.ts`、`components/{AiCandidatePanel,StructuredDiffView,AuditHistoryTimeline,CarDraftEditor,EvidencePanel,ReviewActionPanel,ReviewQueue,SessionBar}.tsx` 及 `src/workbench/__tests__/`） |
| `workbench_server/` | 100% 离线单机审核工作台后端（`http_server.py`、`service.py`、`rules_engine.py`、`ai_candidates.py`、`auth.py`、`config.py`、`db.py`、`evidence.py`、`exporter.py`、`audit.py` 及 `workbench_server/tests/`；零上游写凭据、零外网请求） |
| `public/images/cars/` | 本地实车左前 45° 白底官图存放目录（WebP / PNG） |
| `public/images/evidence/<car-id>/` | 审核通过的群友实拍/白车身证据图（去水印、去 EXIF、转 WebP，详情抽屉缩略图+Lightbox 展示） |
| `scripts/catalog_guard.py` | 阶段 0/03/05 可信版本快照、结构差异比对、高风险阻断与离线 Ed25519 审批验签引擎（纯标准库） |
| `scripts/backup_catalog.py` | 可信提交公开白名单（`allowed()`）、仓外备份归档与隔离恢复演练脚本（纯标准库） |
| `scripts/candidate_output.py` | 机构采集与抓图脚本统一的仓外隔离候选目录输出模块 |
| `scripts/approval_policy.json` | 阶段 03-C 高风险变更人工审批策略（当前 `approvers: {}`，03-C 关闭态） |
| `scripts/trusted_approvers.pub` | 阶段 03-C 可信审批人 Ed25519 公钥清单（当前 0 条有效公钥） |
| `scripts/trial_contract.py` / `trial_extract.py` / `trial_score.py` | 阶段 06 离线 AI 资料提取契约、试验提取与五项硬门槛盲测评分台（纯标准库） |
| `scripts/ai_extract_pipeline.py` | 阶段 08 仓外离线 AI 提取、按页四态分流、规则降级与 `Stage08CandidateBundleV1` 候选包打包/校验流水线（纯标准库） |
| `scripts/start_local_workbench.py` | 阶段 07 本机回环一键启动器与 256-bit 一次性随机令牌注入脚本（支持 `--check` 只读预检） |
| `scripts/sync_ciasi.py` | C-IASI 中保研只读核对与人工审核候选输出脚本（基于可信 `report_key` 索引，保留全部既有车型与历史报告不变，新增与冲突全入审核队列） |
| `scripts/sync_cncap.py` | C-NCAP 2021/2024 版规程自动化采集与多机构合并脚本 |
| `scripts/sync_overseas.py` | Euro-NCAP 与 IIHS（2023–2026 年国内在售车型）海外实测采集与国产差异警示合并脚本 |
| `scripts/fetch_car_images.py` | 实车官图增量抓取脚本（有驾主源含品牌全称别名与子车系车款下钻 + 汽车之家透明图备用 + 标题校验 Bing 兜底，支持 `--id` 定向重抓与 `--source` 选源） |
| `scripts/discontinued_blacklist.json` | 国内已停售/品牌退市/换代淘汰旧款黑名单，同步与验收脚本自动跳过 |
| `scripts/import_survey_csv.py` | 腾讯问卷原始导出 CSV 解析、逐条核验、`=Hyperlink` 提取、歧义提醒与只读清理清单脚本（默认仓外收件目录） |
| `scripts/validate_cars.py` | 全库四组硬性验收脚本（`npm.cmd run validate`） |
| `scripts/tests/` | 脚本与保护核心自动化测试集（310 项，含标准库回归、离线解析/WebP、03-C 审批、阶段 06/08 与启动器单测） |
| `src/utils/__tests__/` | 前端核心工具与视图单元测试（`carFilters`、`crashReportDisplay`、`fieldEvidence`、`hardwareDisplay`、`safetyViews`、`urlState`） |
| `scripts/requirements-test.txt` | 离线解析与 WebP 回归测试所需的最小第三方依赖锁文件（精确版本 + wheel SHA-256 哈希，供 CI 隔离虚拟环境使用） |
| `.github/workflows/ci.yml` | GitHub Actions 自动校验（可信基础版本比较、标准库保护回归、`validate_cars.py`、隔离虚拟环境 `scripts/tests` 与 `workbench_server/tests` 离线测试、`typecheck`、`test` 与 `build`） |
| `edgeone.json` | EdgeOne Pages 构建命令、输出目录 `dist`、SPA 回退重写与缓存/安全响应头配置 |

---

## 2. `src/types/car.ts` 核心数据结构与枚举速查

### 2.1 `CarModel` 顶层字段
| 字段 | 类型 | 必填 | 说明 |
| --- | --- | --- | --- |
| `id` | `string` | 是 | 全局唯一 ID，用于 URL 直达与对比缓存（推荐 `品牌-车型-年份`，如 `li-auto-l6-2024`） |
| `brand` | `string` | 是 | 品牌中文名（如 `理想`） |
| `model` | `string` | 是 | 展示车名（如 `理想 L6`；需区分年款或代际时统一使用全角括号后缀，如 `朗逸Pro（2026款）`、`轩逸（第 14 代）`） |
| `code` | `string` | 是 | 工程卡片左上角短代号（如 `LI-L6-24`） |
| `imageUrl` | `string \| null` | 是 | 实车图路径（如 `"/images/cars/li-auto-l6-2024.webp"`），暂无填 `null` |
| `energyType` | `EnergyType` | 是 | `'ice'`（燃油）\| `'hybrid'`（混动）\| `'ev'`（纯电） |
| `bodyType` | `BodyType` | 是 | `'sedan'`（轿车）\| `'suv'`（SUV）\| `'mpv'`（MPV） |
| `silhouette` | `SilhouetteVariant` | 否 | 蓝图精细轮廓：`'sedan'` \| `'fastback'` \| `'shooting-brake'` \| `'hatchback'` \| `'suv'` \| `'mpv'` |
| `dataSourceType` | `DataSourceType` | 是 | `'official-tested'`（权威实测）\| `'trim-inferred'`（同系配置推演）\| `'community-untested'`（群友共创 · 暂无实测） |
| `dataSourceNote` | `string` | 否 | `trim-inferred` 或 `community-untested` 建议填写，说明推演依据或拆车/白车身资料来源 |
| `verificationStatus` | `VerificationStatus` | 是 | `'community-verified'`（群友/人工已核验，默认首屏展示）\| `'unverified'`（待核验底表，默认折叠进底部加载更多） |
| `verificationSource` | `VerificationSource` | 否 | `'community-submission'`（群友提交核验）\| `'maintainer-verified'`（站长核验）\| `'script-sync'`（仅脚本抓取） |
| `pinPriority` | `number` | 否 | 手动置顶权重（默认 `0`），数值越大在默认推荐序越靠前 |
| `syncedAt` | `string` | 否 | 脚本最后同步日期（`YYYY-MM-DD`） |
| `verifiedAt` | `string` | 否 | **仅已核验车型填写**，严格使用 `YYYY-MM-DD` 格式，卡片展示为 `2026.12 核验`；未核验车型禁止填写，前端展示 `待核验` |
| `price` | `PriceInfo` | 是 | 指导价上下限、参考落地价上下限（万元）、`note` 与可选 `quotes[]` 行情线索 |
| `safetyTags` | `SafetyTagId[]` | 是 | 客观硬核筛选标签数组（见下表） |
| `keywords` | `string[]` | 是 | 搜索别名、英文代号与俗称 |
| `crashTests` | `CrashTestRecord[]` | 是 | 多机构碰撞测试报告数组；**空数组 `[]` 触发未测车型专属卡片与详情态** |
| `hardware` | `SafetyHardware` | 是 | 含 `airbags`、`seatbelts`（`front`/`rear`）、`bodyStructure`、`activeSafety`、`batterySafety`（纯燃油填 `null`） |
| `groupAdvice` | `GroupAdvice` | 是 | 含 `oneLiner`、`consensusLevel`、`recommendedTrim`、`highlights[]`、`pitfalls[]` |
| `referenceLinks` | `ReferenceLink[]` | 是 | 精准溯源链接数组（详情页底部渲染为外链按钮组） |
| `evidenceImages` | `EvidenceImage[]` | 否 | 群友实拍/白车身证据图（`url`、一句话 `caption`、可选 `category` 与 `source`），仅详情抽屉展示并支持 Lightbox 放大 |
| `contributors` | `ContributorRecord[]` | 否 | 群友数据共创者结构化署名列表（`{ name, items[], date? }`），支持同一车型多人按各自贡献模块署名 |
| `safetyProfile` | `SafetyProfileV1` | 否 | 阶段 05 字段级安全证据与适用年款/市场版本体系；受 `catalog_guard.py` 独立阻断码 `PROFILE_PROTECTED_CHANGE` 保护（不纳入 03-C 审批白名单），工作台默认只读保留 |

### 2.2 核心枚举合法取值
- **群内共识 `consensusLevel`**：
  - `'benchmark'` → `安全标杆`
  - `'reliable'` → `稳妥推荐`
  - `'caution-low-trim'` → `慎选低配`
  - `'warning'` → `避坑预警`
  - `'pending-review'` → `待核验`（中性灰徽章，所有 `unverified` 底表车型强制使用此项）
- **侧气帘覆盖形态 `hardware.airbags.curtainType`（`CurtainAirbagType`）**：
  - `'full'`（完整前后贯穿式）| `'short'`（短气帘，覆盖不全）| `'high-trim-only'`（仅高配/选装）| `'none'`（确认无侧气帘）| `'unknown'`（待核实）
  - 与布尔字段 `curtainStandard`（是否全系标配侧气帘）独立表达：允许全系标配短气帘（`curtainStandard: true` + `curtainType: 'short'`），但只要 `curtainType === 'short'` 永久禁止挂 `standard-curtain-airbag` 标签（完整规则见第 3.1 节与第 6.2 节）。
- **客观硬核标签 `safetyTags`**：
  - `'ciasi-core-all-g'`（中保研全G）、`'ciasi-all-g-plus'`（三项全G+）、`'safety-parity'`（全系安全平权）、`'rear-pretensioner'`（后排预紧安全带）、`'high-strength-steel-80'`（高强钢铝>80%）、`'standard-curtain-airbag'`（标配侧气帘，要求 `curtainStandard === true` 且 `curtainType !== 'short'`；仅限全系标配**完整覆盖前后排车窗的贯穿式侧气帘**，短气帘禁止挂此标签）、`'standard-center-airbag'`（标配中置气囊）、`'standard-aeb'`（全系标配AEB）
- **测试机构 `agency` 与评分制**：
  - `'C-IASI'`：填写 `summary`（四大主项 `SafetyGrade`）及可选 `details`
  - `'C-NCAP'` / `'Euro-NCAP'`：填写 `ncapScores`（`stars` 用 `5` 或 `5.5` 表示 5★+、`overallRate`、`occupantRate`、`childOccupantRate`、`pedestrianRate`、`activeSafetyRate`）
  - `'IIHS'`：填写 `iihsSummary`（`award`: `'TSP+' \| 'TSP' \| 'None'` + 四项核心 `SafetyGrade`）及可选 `details`
  - 注意：`IIHS` 与 `Euro-NCAP` 属于海外机构，**务必填写 `domesticDiffNote`** 说明国产版在轴距、气囊、防撞梁与热成型钢上是否同源
- **碰撞评级 `SafetyGrade`**：`'G+' | 'G' | 'A' | 'M' | 'P' | 'N/A'`
- **约束安全带 `seatbelts.front` / `seatbelts.rear`**：
  - `type`：`'火药双预紧限力' | '电机预紧限力' | '火药预紧限力' | '仅限力式' | '普通锁止式' | '待核实'`
  - `dlt`（DLT 动态锁舌）：`'yes' | 'no' | 'unknown'`
  - `trimWarning`（可选）：高低配存在预紧或限力配置差异时必填，卡片与详情抽屉统一以带 `AlertIcon` 的 `12px` 红色警示行高亮提示（例如 `最低配/次低配仅前排预紧，扶摇版及以上升级为前后排预紧限力`）
  - `note`：补充说明（例如碰撞前主动预收紧、后排中间位是否简配等）
- **溯源链接类型 `referenceLinks[].type`**：
  - `'ciasi' | 'cncap' | 'iihs' | 'euroncap' | 'teardown' | 'official-spec' | 'other'`
  - 其中 `'teardown'`（拆车实测）**仅限实体拆车或白车身切割实测**；基于官方维修手册、配置表或白车身宣传图制作的科普/解析视频与图文一律使用 `'other'`（参考资料）。

---

## 3. 日常录入 `src/data/cars.json` 标准模板

> 严禁出现已废弃的 `recommendScore`、`verdictLevel` 或单数 `crashTest` 字段。录入后必须执行 `npm.cmd run typecheck` 验证 JSON 结构通过类型检查。

### 模板 A：国内权威实测 / 多机构测试车（`C-IASI` + `C-NCAP`）
```json
{
  "id": "example-suv-2026",
  "brand": "品牌名",
  "model": "车型全称",
  "code": "BR-MOD-26",
  "imageUrl": null,
  "energyType": "hybrid",
  "bodyType": "suv",
  "dataSourceType": "official-tested",
  "verifiedAt": "2026-12-07",
  "price": {
    "msrpMin": 20.98,
    "msrpMax": 25.98,
    "referenceOtdMin": 20.5,
    "referenceOtdMax": 25.5,
    "note": "含地方补贴或终端优惠说明",
    "quotes": [
      {
        "date": "2026-12-05",
        "source": "群友提车反馈（地区）",
        "priceText": "中配落地 21.8 万",
        "conditions": "全款/分期及保险、选装附加条件"
      }
    ]
  },
  "safetyTags": ["ciasi-core-all-g", "safety-parity", "rear-pretensioner", "standard-curtain-airbag", "standard-aeb"],
  "keywords": ["车型别名", "关键词"],
  "crashTests": [
    {
      "agency": "C-IASI",
      "testYear": 2025,
      "protocolVersion": "2023版规程",
      "testedTrim": "2025款 入门版",
      "trimWarning": "说明送测配置与低配安全配置差异",
      "summary": {
        "crashworthinessAndRepair": "G",
        "occupantSafety": "G+",
        "pedestrianSafety": "G",
        "safetyAssist": "G+"
      },
      "details": {
        "driverSmallOverlap25": "G+",
        "passengerSmallOverlap25": "G+",
        "sideImpact": "G+",
        "roofStrength": "G",
        "whiplashSeats": "G",
        "aebCarToCar": "G+",
        "aebVulnerableRoadUsers": "G",
        "additionalNotes": "测试要点总结"
      }
    },
    {
      "agency": "C-NCAP",
      "testYear": 2025,
      "protocolVersion": "2024版规程",
      "testedTrim": "2025款 高配版",
      "ncapScores": {
        "stars": 5.5,
        "overallRate": 91.2,
        "occupantRate": 93.5,
        "pedestrianRate": 84.0,
        "activeSafetyRate": 92.8
      }
    }
  ],
  "hardware": {
    "airbags": {
      "baseCount": 7,
      "testedCount": 7,
      "curtainStandard": true,
      "knee": false,
      "center": true,
      "rearSide": false,
      "note": "全系 7 气囊说明"
    },
    "seatbelts": {
      "front": { "type": "火药双预紧限力", "dlt": "yes", "note": "全系标配" },
      "rear": { "type": "火药预紧限力", "dlt": "yes", "note": "两侧带预紧+DLT，中间位为普通三点式" }
    },
    "bodyStructure": {
      "highStrengthSteelRatio": 82.0,
      "hotFormedSteelRatio": 28.0,
      "frontBumperMaterial": "双腔铝合金前防撞梁",
      "rearBumperMaterial": "铝合金后防撞梁"
    },
    "activeSafety": { "aebStandard": true, "l2Standard": true, "blindSpotWarning": true },
    "batterySafety": {
      "chemistry": "磷酸铁锂（LFP）",
      "packProtection": "底盘护板及防挤压横梁结构",
      "cellSupplier": "宁德时代"
    }
  },
  "groupAdvice": {
    "oneLiner": "一句话共识与买前提醒",
    "consensusLevel": "benchmark",
    "recommendedTrim": "推荐起买配置版本及理由",
    "highlights": ["安全亮点1", "安全亮点2"],
    "pitfalls": ["避坑提醒1"]
  },
  "referenceLinks": [
    { "label": "C-IASI 官方测评页面", "url": "https://www.ciasi.org.cn/products/show-<id>.html", "type": "ciasi" },
    { "label": "官方参数配置表", "url": "https://example.com", "type": "official-spec" }
  ],
  "evidenceImages": [
    {
      "url": "/images/evidence/example-suv-2026/01-biw.webp",
      "caption": "白车身钢材分布图说明",
      "category": "body-structure",
      "source": "@贡献者昵称 提交"
    }
  ],
  "contributors": [
    { "name": "@贡献者昵称", "items": ["安全带核验", "白车身图"], "date": "2026-12-07" }
  ]
}
```

### 3.1 防幻觉与多机构自动化同步规范
- **收录规程与时间边界**：
  - `C-IASI`：优先收录 `2023版规程` 及 `2020版规程` 已公示成绩的乘用车（跳过皮卡/货车）。
  - `C-NCAP`：优先收录 `2024版规程` 及 `2021版规程` 已公示成绩的乘用车。
  - `IIHS` / `Euro-NCAP`：仅收录 `2023–2026 年` 且国内在售（含国产/进口）的同系车型，**强制填写 `domesticDiffNote`** 提示轴距、气囊与主动安全差异。
- **零幻觉铁律与精修保护**：
  - 严禁填机构首页 URL，所有 `reportUrl` 与 `referenceLinks` 必须为具体车型直达报告页（如 C-IASI `/products/show-<id>.html`、C-NCAP `/evaluation/<id>`、IIHS `/ratings/vehicle/...`、Euro-NCAP `/assessments/...`）。
  - 官网报告未披露的硬件/价格字段必须标记为 `"待核实"` / `"unknown"` / `"未知（待群友补充）"` / `null` / `0`，严禁模型猜测补全；历史脚本可能使用 0 或 false 占位，不可视作明确结论。候选可能包含覆盖、错误归并或移除历史报告的提议，逐项核实后再由维护者录入。
  - **`referenceLinks[].type` 严格区分**：`teardown`（拆车实测）**仅限实体拆车或白车身切割实测**；基于维修手册、官方配置表或白车身宣传图制作的视频/图文解析一律使用 `other`（参考资料）。
  - **同代同平台气囊红线**：严禁将老平台/经典版（如老平台经典轩逸 2 气囊）混填入新一代车型（如第 14 代轩逸 4 气囊）的 `hardware.airbags.baseCount`。
  - **侧气帘标配与形态解耦口径**：`curtainStandard`（是否全系所有配置均配备侧气帘）与 `curtainType`（侧气帘覆盖形态：`full` 完整贯穿 / `short` 短气帘 / `high-trim-only` 仅高配 / `none` 无侧气帘 / `unknown` 待核实）独立表达：`curtainStandard: true` 允许搭配 `full`、`short`（全系标配短气帘）、`unknown` 或省略，仅禁止自相矛盾的 `none` / `high-trim-only`；`curtainStandard: false` 禁止搭配 `full`，允许 `high-trim-only` / `none` / `short`（兼容伊兰特、星瑞等既有记录与仅高配短气帘）/ `unknown` 或省略。**短气帘避坑红线不变**：`standard-curtain-airbag` 标签仅允许在 `curtainStandard === true` 且 `curtainType !== "short"` 时挂载，`curtainType: "short"` 一律禁止挂 `standard-curtain-airbag` 并在备注与避坑中写明。前端卡片、详情抽屉与 PK 矩阵统一通过 `hardwareEvidence` / `getCurtainAirbagStatus` 区分展示完整贯穿、全系/高配短气帘、低配减配、无侧气帘与待核实。
- **联网预览命令**（默认不落盘，保留 `--dry-run` 与 `--limit N`，候选导出见第 7 节）：
  - `python scripts/sync_ciasi.py`
  - `python scripts/sync_cncap.py`
  - `python scripts/sync_overseas.py`

### 模板 B：仅海外测试车型（需补全 `domesticDiffNote`）
将 `crashTests` 设为 `IIHS` 或 `Euro-NCAP` 记录，**必须**提供 `domesticDiffNote`（对照国内版轴距、气囊数、防撞梁、主动刹车差异）。若国内中低配存在减配推演，将 `dataSourceType` 设为 `"trim-inferred"` 并填写 `dataSourceNote`。

### 模板 C：暂无官方碰撞测试（群友共创未测车）
- `dataSourceType`: `"community-untested"`
- `dataSourceNote`: 写明资料来源（如白车身官宣参数、拆车节目、在售配置表）
- `crashTests`: `[]`（空数组）
- `contributors`: 署名贡献群友 ID
- 确保 `hardware.airbags`、`hardware.seatbelts`（`front` / `rear`）与 `bodyStructure` 尽量完整，卡片与详情页会自动聚焦展示硬件规格。

---

## 4. 实车白底官图规范

1. **存放与命名**：将图片放入 `public/images/cars/`，建议按 `<car-id>.webp`（或 `.png`）命名，在 `cars.json` 中填写 `"/images/cars/<filename>"`（如 `"/images/cars/li-auto-l6-2024.webp"`）。也可使用仓库内置的 `scripts/fetch_car_images.py` 辅助整理为白底 WebP（标准画幅 `600×400`）。
2. **画面与纯白底硬性要求**：统一采用**左前 45° 官图视角**、**纯平白底（`#FFFFFF`，四角像素必须为纯白）**、车身四周留白充足且无水印与地面深灰渐变阴影。**严禁将带室外/展厅实景背景的原图直接写入 `public/images/cars/`**；当子车系仅能抓到车款实拍图或群友提供实拍图时，必须先做主体抠图（例如使用 `uv run --python 3.12 --with rembg --with onnxruntime --with pillow --with numpy` 分离主体并去除邻车/背景杂物）、裁除水印并铺纯白 `#FFFFFF` 底，居中规整为 `600×400` WebP 后再入库，同时核查无重复错配官图。对于**指定历史年款或代际建档**（如 `2019款卡罗拉`、`轩逸（第 14 代）` 等多代同堂或已换代车型），严禁直接沿用有驾搜索页默认车系卡（通常对应最新换代/改款造型），必须下钻 `/pic/s-<series_id>` → `/m-<mid>` 检索对应年款/代际车款图并人工目视确认造型一致后再抠图入库。
3. **前端融合与降级机制**：`CarSilhouette.tsx` 在 `.engineering-grid-bg`（`#EDF0F4` 工程方格底色）上对 `<img>` 应用 `mix-blend-multiply`（正片叠底），使纯白背景自动透明融入方格图纸；当 `imageUrl` 为 `null` 或加载失败（`onError`）时，自动无缝降级为对应车身的工程蓝图 SVG 线稿。
4. **自动化抓取脚本（`scripts/fetch_car_images.py`）**：
   - **运行环境**：Python 3.10+，依赖 `httpx` 与 `pillow`（脚本头部已声明 PEP 723 依赖）。
   - **抓取策略（三源分级 + 子车系校验）**：
     - **有驾主源**：预热会话 Cookie 后搜索 SSR 页面 `window.__INITIAL_STATE__.search.aladdin`，自动展开 `BRAND_SEARCH_ALIASES` 品牌全称别名（如 `昊铂` → `广汽昊铂`、`大通` → `上汽大通MAXUS`）；并通过 `_aladdin_title_matches` 校验命中卡标题是否真正包含目标子车系，若父车系覆盖子车系（如 `朗逸新锐` 命中 `大众朗逸`）则拒绝误用父系官图，自动下钻 `/pic/s-<series_id>` 与 `/m-<mid>` 检索在售最新车款无水印原图。
     - **汽车之家透明图备用**：通过 `AjaxIndexCarFind` 精确匹配完整车系/子车系（不回退父车系，跳过 `96x96` 品牌标）并自动将 4:3 透明图居中裁切规整为 `600×400` 白底 WebP。
     - **Bing CN 兜底**：过滤图库水印/无关域名并校验结果 `t` 标题关键词相关性。
   - **防风控与容错**：复用 `httpx.Client` 会话，默认单车间隔 `2.0–4.5s` 随机延时（支持 `--delay-min` / `--delay-max` 调参）；仅在内存转换图片，指定隔离目录才写候选，已移除正式目录检查点；遇 `403`/`429`/`5xx`/网络超时按指数退避最多重试 2 次，单车失败仅跳过并打印原因，不中断整体流程。
   - **图片处理与非白底提醒**：过滤动图、竖图、过小图（`< 400×220`）及异常宽高比（非 `1.1–2.6`），通过 `alpha_composite` 铺纯白底 `(255, 255, 255)`、最大宽度 `800px` 等比缩放存为 `quality=85` 的 `.webp`；若保存后四角存在非纯白像素（`min(rgb) < 245`，常见于车款实拍兜底），输出提示提醒先抠图铺纯白底再提交。
   - **常用命令**：
     - `python scripts/fetch_car_images.py`：默认增量抓取（跳过 `imageUrl` 非空且本地 `.webp` 已存在的车型）
     - `python scripts/fetch_car_images.py --id vw-lavida-xr-2023`：仅定向重抓指定 `car.id`（不会覆盖原图）
     - `python scripts/fetch_car_images.py --id maxus-g90-2024 --source autohome`：指定单一数据源定向重抓
     - `python scripts/fetch_car_images.py --limit 3`：仅抓取前 3 台待更新车型（用于冒烟测试）
     - `python scripts/fetch_car_images.py --delay-min 0.8 --delay-max 1.5`：批量补图时自定义随机延时区间
     - `python scripts/fetch_car_images.py --force`：强制重新抓取全部车型官图，仍只预览或导出候选
5. **静态图片缓存与原地替换约定**：`public/images/` 下的静态图片不带文件名哈希，[edgeone.json](./edgeone.json)、[public/_headers](./public/_headers) 与 [vercel.json](./vercel.json) 已统一为 `/images/*` 配置 `Cache-Control: public, max-age=0, must-revalidate`（基于 `ETag` 走 304 协商缓存，避免 EdgeOne 默认下发 1 年 `max-age=31536000` 强缓存导致旧图长期不更新）。**若对已上线发布的 `public/images/cars/` 或 `public/images/evidence/` 图片执行同名原地覆盖替换**，必须在 `src/data/cars.json` 对应图片路径末尾追加或递增查询版本号（如 `"?v=2"`，或直接改用新文件名），立即穿透已访问端与边缘节点的历史缓存。

---

## 5. 核心前端逻辑与避坑约定

1. **默认推荐序权重规则**：`sortBy: 'default'` 采用确定性分层排序（不再单纯依赖 JSON 顺序）：
   - 第一层（核验与共创层级）：`community-verified` 且来源为 `community-submission` 或含真实 `contributors`（最高） > 其他 `community-verified`（次之） > `unverified`（垫底）；
   - 第二层：`pinPriority` 降序 → 已核验车型证据层级（有碰撞测试成绩 > 无实测但双预紧/电机预紧安全带 > 无实测但单预紧安全带 > 无实测且无预紧）→ 同一证据层级内「避坑预警（`warning`）」沉底 → 主碰撞测试成绩分值降序（`C-NCAP / Euro-NCAP` 按 `stars × 110 + overallRate` 计分，与 `C-IASI` 拉齐跨机构量纲，使 5★ 位于 C-IASI 核心全 G 之后、中差成绩之前） → `CONSENSUS_WEIGHT[consensusLevel]` 降序 → `verifiedAt` 降序 → `cars.json` 原始索引升序。
2. **未核验车型默认折叠机制**：
   - 首屏默认只展示 `verificationStatus === 'community-verified'` 车型（按 `PAGE_SIZE = 24` 分页）；
   - 页面底部【加载更多】区域统一承担折叠 `unverified` 底表职责（支持展开 +24 台、展开全部与一键收起）；
   - 当用户检索词仅命中待核验底表时，空状态提示「已核验车型中暂无匹配 · 待核验底表中找到 N 台」并提供一键展开。
3. **跨年款安全减配维护约定**：同一白车身车系跨年款出现安全配置减配（如零跑 C10 25 款起取消后排预紧），单车系保留一张主卡片并按**当前在售最新款**标注硬件与标签，同时在安全带备注与避坑指南写明送测年款与减配差异；不同白车身车系（如朗逸 Pro / 朗逸新锐）各自独立建卡。
4. **国内停售黑名单（`scripts/discontinued_blacklist.json`）**：品牌退市、长期停产停售或已被新代替换的旧款列入黑名单，三大机构同步脚本与 `validate_cars.py` 均强制跳过/拦截，防止已清理车型回流。
5. **检索同义词与 AEB / DLT / 碰撞测试约定**：`matchesQuery` 对每个检索分词同时匹配原词与同义词归一化词（保留标签原词如「中保研全G」可直接命中）；`getSearchHaystack` 仅对 `aebStandard === true` 注入 `aeb 标配`、仅对 `dlt === 'yes'` 注入 `配备 DLT`、仅对 `crashTests.length > 0` 注入 `碰撞测试`（覆盖四大机构全部已测车型，不命中未测车），避免非标配或未测车型误命中。
6. **价格区间筛选约定**：`matchesPriceRange` 采用车型官方指导价区间（`msrpMin`–`msrpMax`）与预算档位的交集匹配，避免跨档车型（如 `9.98–16` 万）在相邻预算档漏检；`0` 价车型仅在 `不限预算` 下展示并在升降序中置底。
7. **PK 矩阵同机构标优红线**：`CompareModal.tsx` 碰撞评级对标行统一使用 `getBestSameAgencyGradeIds`，仅在有效参比车型属于同一测试机构时高亮绿底「优」标，跨机构对比时不标「优」；细分碰撞项目行严格只读 `getCiasiCrashTest`。
8. **纠错按钮同步弹窗约定**：`CarDetailDrawer.tsx` 纠错按钮在用户点击事件中须同步触发 `window.open`（不可先 `await copyToClipboard` 再弹窗），避免在 iOS Safari 与微信内置浏览器中丢失用户手势上下文而被拦截。
9. **多机构主成绩选择优先级**：`getPrimaryCrashTest` 按 `C-IASI → C-NCAP → IIHS → Euro-NCAP` 优先展示，同机构按 `testYear` 降序。
10. **URL 直达与对比持久化**：
   - 详情直达：`?car=<id>`
   - 横向 PK 直达：`?compare=<id1>,<id2>,<id3>`
   - 已选对比车单持久化在 `localStorage`（键名 `safecar_atlas_compare_ids_v1`）。
   - `handleToggleCompare` 在 `App.tsx` 中直接计算新列表后再同步更新状态与 URL，禁止在 `setState` 更新函数内部执行弹窗或 `history` 副作用。
11. **全局搜索框清除按钮**：`src/index.css` 已禁用 WebKit 原生 `input[type="search"]::-webkit-search-cancel-button`，统一由 `FilterBar.tsx` 渲染单一工程清除按钮。
12. **渐进分页与检索缓存**：`src/App.tsx` 按 `PAGE_SIZE = 24`（1/2/3 列公倍数）渐进加载卡片并在筛选/排序变化时重置窗口；`carFilters.ts` 使用 `WeakMap` 缓存单车搜索文本，保障百台级目录实时检索流畅。
13. **未知价格与未知气囊兼容**：`formatMsrp` 兼容单一指导价与 `0`（展示为 `待补充`，缺价车型不命中特定预算段且在升降序排序中置底）；`airbags.testedCount <= 0` 时展示 `未知`，避免误触发低配减配红字警示或 PK 优胜标。
14. **NCAP 星级与 IIHS 奖项语义色**：`getNcapStarStyle` 与 IIHS 奖项徽章按评级分色（`5★+`/`TSP+` 深绿金框、`5★`/`TSP` 绿标、`4★` 琥珀黄、`3★` 橙、`1★/2★` 红、`None` 中性灰），严禁写死单一绿色。
15. **五态未知配置与 Euro NCAP 分规程展示（阶段 04）**：`hardwareDisplay.ts` 严格区分「已标配 / 选装或高配 / 确认未配备 / 待核实 / 不适用」五态语义，防止将历史脚本占位 `0`/`false` 误展示为确认未配备或在 PK 矩阵误判优胜；`crashReportDisplay.ts` 按规程区分展示 Euro NCAP 2023–2025 年成绩与 2026 年新四维指标（不将 2026 规程误标为旧综合分），并配合 `OverseasNotice.tsx` 强化海外国产差异提示。
16. **四端统一的公开文本安全校验（PR #16）**：`scripts/catalog_guard.py`、`scripts/validate_cars.py`、`scripts/trial_contract.py` 与 `src/utils/fieldEvidence.ts` 统一允许公开说明文本中出现合法的带空格斜杠（如 `A / B`），但继续严格拦截本地路径前缀（`/foo`、`../`、`~/`）及 Windows 盘符，防止隐私或本机路径泄漏进公开目录。

---

## 6. 腾讯问卷纠错/补录工作流与四组硬性验收标准

### 6.1 腾讯问卷纠错/补录标准操作（防误合并、防错车、防脑补）

注意：问卷脚本独立于采集保护，**已全面停用自动删除功能**（`--cleanup` 仅在核验通过后只读输出待人工确认清理清单，脚本绝不删除任何源 CSV、源 ZIP、下载副本、状态文件或解压目录）。
1. **源头带 ID**：群友从详情抽屉点击「本车纠错 / 补录（自动带ID）」时，自动复制 `[车安图鉴纠错] ID: <car.id> | <品牌> <车型>` 并打开问卷。
2. **在仓外保存原始数据**。从腾讯问卷后台「回收数据 → 导出原始数据」下载 CSV，统计分析导出会丢失附件图片超链接与单条提交类型。将 CSV 和同批 ZIP 保存在仅维护者可访问的仓外目录。
   - 脚本默认使用仓库根目录同级的 `.safecar-atlas-survey-inbox/` 作为收件目录，与启动命令的工作目录无关。解压附件放在该目录的 `attachments/` 下，状态和锁分别为该目录下的 `.processed_ids.json` 和 `.processed_ids.json.lock`。
   - 如父目录不可写，或同一父目录下多个工作区需要隔离，请在每次调用时用 `--inbox-dir` 指定同一仓外专用目录。脚本拒绝仓内输出目录及含符号链接或重解析点的输出路径。切换目录会切换去重状态和锁，脚本不会自动读取或迁移旧仓内收件区的历史状态。已有记录须先人工核对。
   - CSV 路径始终由位置参数指定。自动匹配 ZIP 时查找 CSV 所在目录，`--attachments` 可指定输入 ZIP 或已解压目录。以下示例从仓库根目录执行，假设 CSV 和 ZIP 已放入默认收件目录。
3. **先预览逐条审核摘要，再人工核验入库**。普通预览可解压附件，不写状态、不建锁。
   ```bash
   python scripts/import_survey_csv.py "../.safecar-atlas-survey-inbox/28964187_batch.csv"
   ```
   - **逐条独立展示与严格 CSV 校验**：按 CSV 逻辑记录逐条独立展示与保留证据（彻底禁止自动跨行/同人归并，空与纯空白昵称显示为「匿名群友」）。仅接受 `.csv` 文件（拒绝状态/锁文件别名与含悬空链接在内的符号链接），校验文件名前缀问卷 ID 与 `--survey-id`（必须为纯数字）一致；以 `csv.reader(..., strict=True)` 拦截未闭引号、非法字符、空表头与重复表头，物理空行与全空单元格行均隔离为 `CSV_BLANK_ROW`；一旦 CSV 含任何错列/少列行，除对该行零单元格回显（`CSV_EXTRA_COLUMNS`/`CSV_MISSING_COLUMNS`，防 IP/OpenID 泄露）外，全批进入潜在重复隔离模式（禁止任何正常行自动挂图与跳过）。
   - **精确 `car ID` 优先路由（完整 URL 屏蔽 + 最长标签与跨品牌短名冲突）**：先完整划分并屏蔽全部 URL 片段（含任意 `scheme://`、含半角冒号语境下的协议相对 `//host/...` 与站内相对路径 `/?car=...`，支持 `,`/`;`/`'`、成对 `[...]` 与 IPv6 并显式校验端口，安全捕获异常 URL），站外 URL 绝不触发 `ID:`/`car_id=` 声明，站内多参数或畸形 token 绝不截断；核验 Q2/Q3/Q5 标准剪贴板标签时统一 `+` 附近空白并在全目录执行最长车型前缀匹配（更长/更具体车型如 `哈弗 大狗 PLUS`、`小鹏 P7 +` 命中即判冲突），剥离 Q2 显式年款后清理残留空括号并检出跨品牌独立短名冲突（如 Q2 `007` / `007（2024款）` 与 Q3 显式 `ID: dongfeng-epi-007-2024`）、双向长短车名冲突及 Q2/Q3/Q5 显式年款冲突（不以 `car.id` 尾缀年份为准），任一冲突均置空 `targetCarId` 禁止回退模糊匹配；正文做 Markdown 防注入转义，路径与代码片段采用 CommonMark 无损多反引号代码跨度（完整保留含反引号文件名）。
   - **单次不可变读包、独占创建落盘与全局冲突隔离**：扫描 CSV 父目录查找同问卷 ZIP 与竞争 CSV 时直接使用 `os.scandir`，遇 `PermissionError`/`OSError` 直接阻断中止（绝不静默当成无附件继续）。显式 `--attachments <zip>` 带异问卷数字前缀直接拒绝；省略时仅自动接受精确同 `stem` 或明确分卷后缀（`_partN`/`.partN`/`_volN`/`(N)`）且与同目录其他 `.csv` 无竞争的 `<survey_id>_*.zip`，其余全部列为 `UNCONFIRMED_BATCH_ZIP` 阻断推进。每个源 ZIP 先校验符号链接与体积上限，**单次流式分块读入受限不可变 `bytes`**，对同一份不可变字节流计算 SHA-256 并经 `io.BytesIO` 执行全部成员安全检查（优先于目录条目拦截 `ZIP_STORED` 声明/存储体积不一致、目录条目零负载校验、Zip Slip、NUL 含 `orig_filename`、盘符/UNC、Windows 非法字符 `<>:"|?*` 与全套保留名含 `CONIN$`/`CONOUT$`/上标 `COM¹⁻³`/`LPT¹⁻³`、符号链接、条目数上限与真实流式解压字节上限）。预览/标记落盘时在收件目录的 `attachments/` 下新建 `mkdtemp` 独占子目录并以独占创建（`"xb"` / `O_EXCL`）写入成员（绝不覆写既有外部文件）；**单独 `--cleanup` 纯内存核验零落盘、不创建新解压目录也不新建多余锁文件**。按规范化真实路径 `sourceId` 全局汇总冲突并转入「待认领证据」；精确白名单 Q4 附件列原始文本及含 `[]`/逗号/矩阵参数的完整 URL 纳入指纹并与本地图并存展示。确认变更清单后再人工写入 `cars.json` 与 `public/images/evidence/<car-id>/`（去水印、裁除多余 App 界面、去 EXIF 转 WebP）。
4. **歧义绝不脑补，跨进程状态防重、只读清理清单与统一退出码契约**：
   - 未写明 DLT 的统一填 `"unknown"`；未写明 AEB 标配或指导价的按 `false` / `0` 并在备注写明「待核实/待补充」。
   - 入库并核验确认无任何结构化阻断项后，执行状态标记并按需生成只读待人工清理清单：
     ```bash
     python scripts/import_survey_csv.py "../.safecar-atlas-survey-inbox/28964187_batch.csv" --mark-processed --cleanup
     ```
     锁文件（`.processed_ids.json.lock`）与状态文件（`.processed_ids.json`）均通过统一的内核防跟随打开流程（Windows 使用 `CreateFileW(..., FILE_FLAG_OPEN_REPARSE_POINT)` 与 `GetFileInformationByHandle` 校验非重解析点、非目录、硬链接数 `nNumberOfLinks == 1` 且打开前后句柄身份一致；POSIX 使用 `O_NOFOLLOW` 与 `lstat`/`fstat` 比对），严格拦截悬空/有效符号链接、重解析点/目录联接与硬链接，锁文件零写入字节。`--mark-processed`、`--mark-processed --cleanup` 及磁盘已存在锁文件时的单 `--cleanup` 均在**首次读取状态前**即取得同一个跨进程互斥锁并持续复用至最终合并输出 `flush()` 完成：先读取并解析输入，随后二次复核源 CSV 快照、已消费 ZIP、显式目录清单及父目录完整 CSV/ZIP 批次归属集合，重读 `.processed_ids.json`（拒绝重复 JSON 键）逐条核验全部计划跳过记录与待标记记录的双摘要；原子写入状态在 Windows 上通过内核独占句柄完成（`CreateFileW` 以 `CREATE_NEW` 与 `dwShareMode=0` 独占创建、`WriteFile` + `FlushFileBuffers` 刷盘、`SetFileInformationByHandle(FileRenameInfo)` 按句柄原子提交；写入/刷盘/提交任一步失败均用 `FileDispositionInfo` 仅按句柄安全回滚并检查其返回值，极端刷盘中断或句柄回滚同时失败时向 stderr 告警并可能残留未提交临时文件，但历史状态与外部文件不受影响且绝不按路径删除外部文件；POSIX 使用 `0o700` 私有暂存目录 + `fsync` + 身份校验后 `os.replace`），提交完成后在同一锁内**强制重读磁盘状态文件**验证全部历史保留与新记录双摘要均已真实落盘。旧版裸编号状态在预览时提示人工复核（不静默跳过），仅在无阻断项且执行 `--mark-processed` 时迁移为 v2。传入 `--cleanup` 时**不执行任何文件删除**：仍在同一锁内复核本次自建解压子目录身份未变、未越界且无外部新增文件（如 `keep.txt`，路径比较按平台大小写规则规范化），复核全部输入源与下载候选副本并再次重读磁盘状态双摘要，最后在持锁状态下将确认回执与只读「待人工确认清理清单」合并为单次最终输出并 `flush()` 后方释放锁（单 `--cleanup` 在磁盘无锁文件时继续保持零落盘并在合并写出前再次重读核验状态；若状态已写入后检测到源或目标漂移，则撤销清理清单、在 stderr 明确提示并返回退出码 `1`）；显式传入 `--browser-downloads` 且目录无效、为链接或遍历/读取失败时直接返回退出码 `1`（排除与源目录重合或跳过同名异内容文件仍正常退出 `0`）。统一退出码：`0` 预览无阻断或状态写入/只读清理清单核验完成；`1` 输入/路径/问卷 ID/CSV/状态/附件/目录遍历或 `--browser-downloads` 读取失败/链接与硬链接拦截/锁 `OSError`/stdout 短写或返回 `None`/落盘重读失败/TOCTOU 漂移错误；`2` 策略安全阻断（存在阻断项如重复号/空行/错列/待认领/异批 ZIP/空包、并发状态漂移/冲突、未标记记录或未迁移旧裸编号执行 `--cleanup`、无 `csv_path` 执行 `--cleanup`）。

### 6.2 发布前四组硬性验收标准（`npm.cmd run validate`）
每次修改 `src/data/cars.json`、同步脚本或前端代码后，必须全部满足以下四组验收标准（由 `scripts/validate_cars.py` 自动检查）：

1. **核验可见性与防误导红线**：
   - 首屏默认仅展示 `verificationStatus === 'community-verified'` 车型；`unverified` 车型必须折叠在底部加载区，且强制 `consensusLevel === 'pending-review'`、禁止填写 `verifiedAt`；
   - `community-verified` 车型必须具备合法 `verifiedAt`、`consensusLevel !== 'pending-review'`、`airbags.baseCount > 0`、前后排安全带均非 `待核实`、`oneLiner` 不含脚本占位语「待群友补充」，且无建站占位署名；若 `msrpMin <= 0` 须提供非空 `price.note`（触发 `[WARN]` 提醒）。
   - 全库车型需满足 `msrpMin <= msrpMax`、`referenceOtdMin <= referenceOtdMax`、`imageUrl`（剥离 `?v=N` 查询串后）本地文件真实存在，且覆盖 `C-IASI`（含 `details`）、`C-NCAP`、`Euro-NCAP` 与 `IIHS` 成绩字段结构校验。
2. **默认推荐序权重红线**：
   - `sortBy === 'default'` 下所有 `community-verified` 严格排在 `unverified` 前；`community-submission` / 含真实贡献者车型严格优先于其他已核验车型（同步由 Vitest 在真实 `cars.json` 上验证）。
3. **跨字段语义一致性红线**：
   - 后排安全带含「预紧」 ↔ `safetyTags` 必含 `rear-pretensioner`；有后排预紧时文案禁止矛盾出现「无预紧」（明确标注他款减配除外）；
   - `baseCount < testedCount` 禁止挂 `safety-parity`；`curtainStandard === false` 或 `curtainType === "short"` 禁止挂 `standard-curtain-airbag`；`curtainStandard === true` 禁止 `curtainType` 为 `"none" | "high-trim-only"`（允许 `"full" | "short" | "unknown"` 或省略），`curtainStandard === false` 禁止 `curtainType === "full"`，且已核验全系 6+ 气囊但 `curtainStandard === false` 时强制显式声明 `curtainType`（`"short" | "high-trim-only" | "none"`）；`aebStandard === false` 禁止挂 `standard-aeb`；`crashTests` 为空禁止挂 `ciasi-*`；海外机构必须填写 `domesticDiffNote`；禁止机构首页 URL 与黑名单停售车回流。
4. **构建与视觉验收清单**：
   - 若改动界面样式、颜色变量或组件结构，先阅读 [DESIGN.md](./DESIGN.md)，改完后使用所用工具的 `check_design_md.py` 校验 `DESIGN.md` 结构完整无报错。
   - 每次修改数据或代码后，依次运行：
     ```bash
     npm.cmd run validate
     npm.cmd run typecheck
     npm.cmd test
     npm.cmd run build
     ```
   - 若调整了交互组件或新增实车图，启动 `npm.cmd run dev` 在 **桌面端 `1440×900`** 与 **移动端 `390×844`** 实测确认：无横向溢出、折叠底表与抽屉/PK 弹窗操作正常。
   - **CI 与线上发布（EdgeOne Pages）**：推送 `main` 或发起 PR 时由 [.github/workflows/ci.yml](./.github/workflows/ci.yml) 执行版本差异检查、保护回归测试、`validate_cars.py`、`typecheck`、`test` 与 `build`；EdgeOne Pages 直接执行 `npm run build`（不依赖 Python）自动发布。若修改 `edgeone.json`，提交前执行 `edgeone.cmd validate` 确认无报错；若原地覆盖替换了已发布的 `public/images/` 图片，同步在 `src/data/cars.json` 递增 `?v=N` 以穿透已有缓存。

## 7. 阶段 0 数据保护

### 7.1 版本对比

从仓库根目录运行，使用 Git 和 Python 3.10+。保护工具只依赖标准库。将下列命令中的 BASE 替换为经确认的完整 Git 提交。检查已提交的分支时不要把当前分支 HEAD 当作变更前版本。

```text
python scripts/catalog_guard.py snapshot BASE
python scripts/catalog_guard.py snapshot BASE --full
python scripts/catalog_guard.py compare BASE
python scripts/catalog_guard.py compare BASE HEAD --json
python scripts/catalog_guard.py verify BASE
python -I -B -X utf8 -m unittest discover -s scripts/tests -v
python -I -B -X utf8 scripts/validate_cars.py
```

- `snapshot` 生成概要，`--full` 输出完整记录、核验信息、关联和链接。Git 原始摘要与工作区字节摘要可能因 CRLF 不同，规范化 JSON 摘要保留数组顺序。输出清单不要提交。
- `verify` 进行严格的内容及图片一致性验证，`compare` 默认对比工作区。高风险或无法建立可信比较时退出码非零。文本预览会截断长值，`--json` 可查看完整变化。
- 报告按机构与官方 ID 标识，IIHS 使用包含年款的评测路径。另以车型 ID 记录每份报告的归属。允许原有共享关联，未知 URL、缺失链接和重复身份需复核。
- 比较器独立检查关键容器、报告结构及安全对象。只有规范化摘要相同才算格式变化。已核验车型报告重排、同机构历史报告相对顺序变化均阻断。IIHS 路径只解码非保留字符，拒绝异常路径、查询和片段，保留原始链接。
- IIHS 域名按大小写不敏感处理，路径中出现大写字母（含解码后出现）需人工复核。非空电池安全对象必须提供字符串 `chemistry` 和 `packProtection`，可选的 `cellSupplier` 和 `note` 出现时也须为字符串。
- 已有报告的车型新增报告时同时比较卡片主成绩和对比页首选成绩。前者按机构优先级和年份降序选取，同年保持数组顺序，后者优先取首份中保研报告。改变任一既有选择时阻断，首次补充报告或保持选择不变的新增仍按其他规则检查。
- 删除、身份改变、已有碰撞成绩变化、已核验记录修改、核验变化及原图替换均会拦截。改动已有车型安全字段达到 10 台或原总数的 5%，或至少 5 台同一字段改成同一空值、否定值或零时也会拦截。低于阈值仍输出变化。通过检查不代表真实配置已经核实。
- 报告重排计入上述批量统计。数字零包括 `0`、`0.0` 和 `-0.0`。布尔否定、删除、null、空字符串、空数组、空对象分别统计。可空比例的 null 不代表零，清除已有电池安全对象需复核。
- **数值等价比较口径（PR #21）**：`scripts/catalog_guard.py` 通过 `_json_values_equal` 与 `_is_numeric_formatting_only` 将有限非布尔 `int`/`float` 的等值表示（如 `75.0 == 75`、`-0.0 == 0`）视为语义相等（仅当重算规范化 `jsonSha256` 严格匹配双方快照时归为 `FORMATTING`，不触发 `UNEXPLAINED_JSON_CHANGE` 或假字段差异），同时**严格排除 `bool`**（保证 `True != 1`、`False != 0`）与非有限数（`NaN`/`Inf`）。`workbench_server/rules_engine.py` 配套通过 `_preserve_base_numeric_repr` 在编辑既有车型时保留未改动数值字段的基线数字表示，防止浏览器 `JSON.stringify` 将 `75.0` 序列化为 `75` 制造假差异。
- **`safetyProfile` 独立保护（阶段 05）**：任何针对 `CarModel.safetyProfile` 的未授权变更均触发独立阻断码 `PROFILE_PROTECTED_CHANGE`，该阻断码不纳入阶段 03-C 审批白名单。
- 新的安全事实必须有人工确认和原始依据。高风险纠错默认阻断，适用的人工签名审批见第 7.5 节。不要修改保护程序、基线或提交信息来绕过。

### 7.2 隔离候选

三个机构脚本和抓图脚本默认只预览，仍会联网。沿用各脚本声明的采集依赖。需保存时加 `--candidate-dir` 和仓库外全新目录的绝对路径，父目录须已存在。路径不得含父级跳转、符号链接或 Windows junction。使用本人控制、无其他进程写入的目录。示例仅示意命令，实际采集前需确认授权。

```text
python scripts/sync_ciasi.py --limit 1 --candidate-dir D:\Temp\safecar-review-new
```

四个脚本的 `--limit N` 只接受正整数，零和负数均在请求和创建目录前拒绝。省略参数表示不额外限制数量。海外脚本按机构分别应用上限。

`candidate.json` 始终带有 `reviewRequired=true`。查看 `scope` 中对应脚本的机构、规程、年份、来源、指定 ID 和数量限制，以及 `counts` 中的成功、失败、跳过、缺失历史关联数和 `missingAssignments` 详情。成功数按实际采集的报告或图片计，缺失数按车型与报告的历史关联计。主动缩小范围会设置 `limited=true`，范围受限或丢失历史关联时 `incomplete=true`。默认范围仍受现有机构映射、黑名单和增量策略约束。

无法确认分页完整、没有有效评级、选定范围无结果或有采集失败时不生成正常清单。无清单的残留图片视为不完整，脚本不会删除这些文件。其他未完成安全重构的采集脚本（C-NCAP / 海外机构）旧合并算法仍可产生错误，不能直接使用候选中的整份目录。问卷脚本不属于这四个脚本。

**中保研安全同步契约（阶段 1A-PR2）**

- `scripts/sync_ciasi.py` 以 `catalog_guard.report_key()` 识别报告，按每个历史归属分别判断。候选中的 `proposedCatalog` 保持输入目录内容和顺序，不改核验状态、报告、参考链接或时间字段。新车型、新报告只供人工审核。不可把整份候选复制到正式目录。
- 列表按表头映射必需列，区分测评年份、车型年款与规程年份。校验 HTTP 状态、业务响应、分页和数量声明。在解析相对地址前检查原始路径，逐行核对 `href` 和支持的字面量 `onclick` 导航，不执行脚本。逐跳校验官方 HTTPS 域名和详情报告身份。遇到无法解释的导航、无可靠测试年份、报告身份非法或重复、结构错误、可检测截断或详情抓取失败时不生成正常清单。
- `audit.matchedUnchanged` 需要品牌、车型及后缀、列表型号、详情送测版本、规程和可比成绩相符。已知差异进入独立审核队列 `audit.conflicts`。缺少关键证据、存在异常或历史细项不可比时进入 `audit.matchedUnconfirmed`，并用相同的 `unconfirmedId` 关联 `audit.pendingReview`。同时有确认冲突和不足时，冲突记录保留两类原因。固定映射只作提示，新增报告的列表与详情型号冲突标记为 `identity_conflict`。新增车型按组记录于 `audit.newCarCandidates`，逐报告进入待审队列。分组数和待审数不能直接相加。
- 仅识别支持的明确适用声明或有测评结果语义的标题，规程不从年份推断。否定、待发布和不能确认的声明保留于 `protocol.rawDeclarations`。历史 `additionalNotes` 仅比较可直接匹配的带标签成绩，其余文字进入人工复核。候选 `fetched` 或分组内报告保留 `rawSummaryCells`、`rawSubObservations`、`rawScoreObservations`、异常及冲突记录。保留的是解析到的观测，不包含整份网页。
- `testedTrimSafety.trims[].configObservations` 保留配置项目和图标状态，矛盾记录另列 `configConflicts`。安装位置、覆盖范围和类别不能证明物理数量。当前没有直接数量来源，送测气囊数量及下限均为 `null`，数量状态和全系配置为 `unknown`。未知车型类型也保持未知。
- `scope` 与 `completeness.requestedScope` 描述请求范围。扩大默认年份范围不会单独触发 `limited`。应用 `--limit` 前按测试年份降序、报告 ID 升序排序，稳定标识使用 SHA-256。采集状态、上游完整性证明、历史保留及审核状态分别查看 `collectionCompleteness`、`upstreamCompletenessProof`、`existingAssignmentPreservation`、`manualReviewStatus`。即使 `missing == 0`，仍可能有未抓取项目。上游完整性证明保持 `unverifiable`，离线测试无法确认真实接口或排除自洽的静默截断。

下列字段仅用于中保研，`audit` 保存明细，`counts` 中同名字段为对应条数。其他采集器沿用公共契约。

| 字段 | 口径 |
|---|---|
| `unfetchedInRange` | 按历史报告年份在范围内、但未抓取详情的既有关联总表。原因包含未返回、主动排除、上游年份移出范围、车型过滤和黑名单等。 |
| `absentFromUpstreamInRange` | 口径收窄为总表中上游列表确实未返回的关联。旧版该字段的全部明细改查 `unfetchedInRange`。 |
| `excludedByLimit` | 总表中已在列表出现、因主动限制未抓取的关联。与真正未返回的集合互斥。 |
| `absentOutOfRange` | 历史报告年份在请求范围外且未抓取的关联。 |
| `filteredVehicleTypes` | 按被过滤的列表行计，含新增车型，记录原品牌、车型、级别与过滤原因。仅皮卡计入 `counts.skippedPickups`。 |

既有关联总数按一致、冲突、证据不足、范围内未抓及范围外未抓五组核对。上表的子集和按列表行计的过滤数不得重复加入。

### 7.3 备份与恢复演练

```text
python scripts/backup_catalog.py backup BACKUP_ROOT --ref BASE
python scripts/backup_catalog.py restore-check BACKUP_FOLDER --ref BASE
```

BACKUP_ROOT 为仓库外本地目录。第二条命令使用第一条输出的新目录。只归档可信提交中的已允许项目文件。遇新增文件类型，先人工检查允许清单。归档不含 Git 历史、未提交修改、私人资料目录、运行依赖或云配置。代码内不得包含密钥。另行保存可信提交和归档摘要，同盘备份无法应对整盘损坏。

创建前检查正式 JSON、验证器、黑名单和引用图片。`ARCHIVE_CREATED` 只说明归档创建成功。运行 `restore-check` 后，`ARCHIVE_VERIFIED` 表示归档和解压文件摘要校验通过，`RESTORE_PASS` 表示记录、图片及目标版本验证器也已通过。

演练从指定可信 Git 对象核对归档、路径、逐文件摘要和完整记录，在独立临时目录验证通过后才执行目标版本原有校验器。演练需要可信 Git 对象，归档本身可独立取回源码。不要对不可信提交运行恢复演练。实际恢复使用独立恢复分支和经过审批的恢复 PR，禁止覆盖工作区或改写历史。

### 7.4 发布边界

CI 仅取只读仓库权限。面向 main 的 PR 比较 base SHA 与候选合并结果，main push 比较 before 与 after。非祖先、缺少历史或缺少可信保护程序会失败。首次从 `9827e9c` 引入时只允许指定保护工具、采集脚本、工作流及文档变更，必须人工审查。后续由基础提交提供独立 Python 程序，不读取候选基线文件。禁止保护程序或工作流与正式目录数据同改。

控制工作流本身仍受候选 PR 影响。保护逻辑单独变更时需要独立审查，当前警告不强制审批。负责人需在平台启用 main 保护、必要检查及工作流审查，限制绕过与直接部署。push 后的 CI 无法撤回已触发的 EdgeOne 发布。检查生产部署 Commit、构建配置及产物摘要。平台历史产物可用时优先恢复已验证版本，否则走恢复 PR。

非初始化检查按变更范围隔离。普通数据 PR 或 main 推送一旦触及 `src/data/` 或 `public/images/`，全部改动仅可包含以下路径。

- `src/data/cars.json`
- `public/images/cars/<文件名>.webp`
- `public/images/evidence/<车型 ID>/<文件名>.webp`

文件名主体和车型目录仅使用小写英文字母、数字、短横线和下划线，不得使用测试目录。检查以不区分大小写的方式识别数据目录，再严格核对路径拼写。重命名按删除和新增两端检查。可在同一 PR 更新目录和新增规范图片，删除、替换等操作仍需通过基础版本比较。说明文字可写在 PR 描述中。代码、文档、响应头、审核规则、测试及配置等文件另提 PR。新增合法路径前单独审查工作流、备份允许范围和正反例测试，保持首次引入范围不变。

CI 的 Python 命令全部启用隔离、禁写字节码和显式 UTF-8（`-I -B -X utf8`）。现有 `validate-test-build` 作业严格按顺序先以纯标准库执行可信基础版本比较、标准库保护回归和 `scripts/validate_cars.py`，再在仓库外临时目录（`$RUNNER_TEMP/test-venv`）创建隔离虚拟环境，使用 `--no-deps --require-hashes --only-binary=:all:` 按 `scripts/requirements-test.txt` 安装 `beautifulsoup4`、`httpx`、`pillow` 及其传递依赖，并通过 `pip check` 与离线测试套件验收真实 HTML 解析、WebP 编解码及 OpenSSH `ssh-keygen` 真实签名审批能力（现行 `SCRIPTS_MIN_TESTS` 下限为 **310 项**，Linux CI 中仅允许 Windows 专属 `test_junction` 跳过），随后在同一隔离虚拟环境中独立执行 `workbench_server/tests`（`TMPDIR="$RUNNER_TEMP"`，下限 **>= 83 项**且零跳过），最后执行前端 `typecheck`、Vitest（**110 项**，全仓合计 **503 项**测试）与 `build`。任何第三方依赖缺失、WebP 编解码不可用、`ssh-keygen` 缺失、测试数低于下限或非预期跳过均直接失败。哈希锁定仅校验下载产物与 PyPI 元数据的一致性，不代表第三方包代码本身绝对安全；工作流自身修改与跨 PR 信任链风险仍依赖人工审查与平台强制保护。`scripts/requirements-test.txt`、`scripts/approval_policy.json` 与 `scripts/trusted_approvers.pub` 属于策略/保护文件，已纳入 `scripts/backup_catalog.py` 公开允许清单，且不可与正式目录数据同 PR 修改。

### 7.5 高风险变更可信人工审批机制（阶段 03 PR-1）

高风险正式数据变更（触发 `catalog_guard.py` 阻断项，如已核验记录修改、批量安全字段改动、批量清空、安全字段删除或类型变化）默认拒绝，严禁通过放宽保护阈值、关闭保护程序、临时跳过 CI 或在候选 PR 内自声明 `approved=true` 绕过。

#### 安全边界与投递契约
- **可信基线**。除历史初始化外，比较器从 BASE_SHA 取得。仅在 BASE 为 3b6b572755dfcaaf26cd096172ad9f2393077a29 时允许本次引导。实际变更集合必须恰好为工作流列出的八个文件，均须存在且为 100644 普通 blob，审核人映射须为空，公钥文件仅含注释与空行。引导执行旧 BASE 比较器，负责人还需独立审查全部八个文件。
- **正式注册**。引导后，普通比较只使用 BASE 的策略和公钥。任一注册文件变化时，只允许修改 scripts/approval_policy.json 和 scripts/trusted_approvers.pub 中一个或两个文件。BASE 比较器从候选 Git 树读取两份文件作为数据，校验模式、字段和审核人映射。禁止混入任何其他路径。注册内容不能授权本次审批。注册、轮换或撤销应由负责人单独审批，合入后才会成为后续比较的可信基础。
- **空注册**。初始及全部撤销后，策略 approvers 为 {}，公钥文件保留说明注释。无阻断变化正常比较，高风险变化返回 APPROVAL_NO_TRUSTED_APPROVERS。缺少文件、注册表不对应、重复公钥或格式异常均失败。每个匿名标识对应一把不同的 Ed25519 公钥和非空的授权范围列表。
- **唯一投递入口**。只使用 GitHub Actions Repository Secret `CATALOG_APPROVAL_BUNDLE`，一次一份，停用 Repository Variable。仅可信基础门禁步骤的 `env` 绑定该 Secret。保留 `contents: read`、`persist-credentials: false`，禁止改用 `pull_request_target`、PAT、GitHub Environment 或新增写权限。
- **内容限制**。Base64 只编码，不提供加密。凭证仅用匿名标识和可公开的证据摘要，不含姓名、邮箱、问卷、私有证据、附件路径或其他凭据。详细审核记录仅存仓外。签名真实性取决于离线 Ed25519 私钥及可信基础中的公钥，权限取决于基础策略。
- **精确绑定与全量业务差异最小授权**：
  - 审批载荷同时绑定 `policyVersion`、`policySha256`、`baseCommit`、`candidateCatalogMode`（强制 `100644`）、`candidateRawCatalogSha256`（Git 原始 LF blob 字节，拒绝 `WORKTREE`）、`candidateCanonicalCatalogSha256`、`candidateImagesCount`、`candidateImagesManifestSha256`（路径、模式 `100644`、字节摘要与大小）、`allDiffCount`/`allDiffSha256`、`blockingDiffCount`/`blockingDiffSha256`、`blockingCodeCounts`、`approvedItemsDigest`（≤ 20 条时内联 `approvedItems`）、`structuralDiffCount`/`structuralDiffSha256`、`affectedCarCount`/`affectedCarsSha256`、匿名 `approverId`、`scope`、`reason`、`evidenceRefs`、`issuedAt` 与 `expiresAt`（TTL 上限 168 小时）。
  - 签名采用 OpenSSH Ed25519 与固定命名空间 `safecar-atlas-catalog-approval`，验证的字节流与解析使用的规范化载荷字节严格一致。
  - 除对全部 `BLOCK` 项实施白名单校验（未知代码与永久红线代码默认拒绝）外，同步对全部 `INFO` 项与独立完整结构差异（含嵌套对象、数组、父级对象替换、元数据语义与精确字段边界段匹配）执行 `scope` 授权检查：即使合法签名覆盖了超范围 `INFO` 变化或 1 项禁止差异，整份候选仍强制失败。无阻断普通 PR 忽略过期或无关凭证。

#### 阶段 03 PR-1 字段边界

仅支持以下两种 scope。策略与可信比较器同时限制路径，新增未定义字段、使用字段允许类型以外的值或把对象放入字符串数组都会拒绝。两个车身比例字段允许数字或 null，电池安全字段允许对象或 null。字段缺失、null、false 与 0 分别比较。两个范围均禁止车型增删和重排、图片、碰撞报告、链接、车型身份、核验历史、价格、介绍和关键词变化。

| 路径 | 两个范围共有的 24 条车型字段路径 |
|---|---|
| hardware.airbags | baseCount、testedCount、curtainStandard、curtainType、knee、center、rearSide、note |
| hardware.activeSafety | aebStandard、l2Standard、blindSpotWarning |
| hardware.seatbelts.front 和 hardware.seatbelts.rear | 每排分别允许 type、dlt、trimWarning、note |
| safetyTags | 字符串数组 |
| groupAdvice | oneLiner、recommendedTrim、highlights、pitfalls，后两项为字符串数组 |

- **verified-safety-correction** 最多影响 5 台车。除共同字段，允许 hardware.bodyStructure 下 highStrengthSteelRatio、hotFormedSteelRatio、frontBumperMaterial、rearBumperMaterial，hardware.batterySafety 本身及 chemistry、packProtection、cellSupplier、note，还有 groupAdvice.consensusLevel，共 34 条路径。目录元数据只允许 updatedAt。整份电池对象变更会同时检查子字段。
- **stage03-unknown-migration** 仅允许共同字段，可审查批量安全变化和批量清空。目录元数据允许 version 与 updatedAt。范围以现有 v2 模型为限，不包含未定义的 market、applicableModelYear 等未来字段。范围通过不证明数据含义正确，正式迁移须另经负责人复核和授权。
- **data-rollback 暂停**。策略、授权映射、准备、打包和验签均拒绝。未来如启用正式数据签名回滚，必须绑定可信历史提交、历史字段值、恢复范围和完整差异。本项不影响备份恢复演练及 EdgeOne 部署版本回滚。

#### 投递限制与远端验收

规范 UTF-8 JSON bundle 上限为 **32 KiB（32768 字节）**。外层只接受标准单行 ASCII Base64，最大 **43692 字节**。先查传输长度，再严格解码、检查实际字节长度、重编码逐字节比对并校验 UTF-8。拒绝空白、换行、错误填充、非规范编码或非规范 bundle，不裁剪、不修复、不分片。超限停止并交负责人重新审查。签名仍覆盖原有规范 payload 字节。

| 字段 | SHA-256 输入 |
|---|---|
| `approvalBundleSha256` | `--out` 写出的规范 bundle 原始字节 |
| `transportSha256` | `--out` 路径追加 `.b64` 所得文件的实际单行 ASCII 字节，无 BOM、无末尾换行 |

门禁入口立即取出并移除凭证，子进程环境不含凭证。解码后仅以受限临时文件交给 BASE 比较器，命令行仅传路径。POSIX 临时目录 0700、文件 0600，正常结束与异常退出均清理。Windows 需单独核实临时目录和输出目录的 ACL，chmod 无法保证完整隔离。凭证不得写入命令行、日志、GITHUB_ENV、GITHUB_OUTPUT、缓存或构建产物。Git 非交互且限时 60 秒，比较器 300 秒，OpenSSH 验签 30 秒，异常仅报告脱敏错误码。

[GitHub 的 Secret 可用性说明](https://docs.github.com/en/actions/how-tos/write-workflows/choose-what-workflows-do/use-secrets)指出，来自 Fork 的 PR 在默认配置下及 Dependabot 触发的工作流无法使用该 Actions Secret。空值视为缺失。无阻断普通 PR 照常比较，纯注册只检查注册内容，高风险变更缺少有效审批则拒绝。禁止为绕过限制改用高权限事件或在 PR 中携带凭证。

**SEC-03 远端隔离 NOT VERIFIED**。[GitHub 日志脱敏](https://docs.github.com/en/actions/reference/security/secure-use)无法保证覆盖所有结构化或转换后的值。另获授权后仅用无敏感内容的临时测试标记，分别核查新增、替换、删除、过期、损坏及缺失凭证的结果。覆盖新 PR 运行和 main push，检查步骤启动信息、正常与异常日志、下载日志和获准的调试日志，确认没有传输串、解码内容、原因、证据或签名泄漏。泄漏时停止投递。另验 Linux 锁定依赖下 `scripts/tests` 至少 **310 项**测试（保留子套件门槛：`OfflineCiasi >= 5`、`OfflineCiasiEndToEnd >= 20`、`OfflineWebP >= 1`、`TrustedApprovalEndToEnd >= 20`、`ApprovalTransport >= 7`，仅允许 Windows `test_junction` 跳过），以及隔离虚拟环境下 `workbench_server/tests` 至少 **83 项**（零跳过）。

#### 负责人离线审批操作步骤（人工补偿控制）
正式审批私钥永远离线，禁止上传，AI 和 CI 均不得读取。仅由负责人本机独立生成与保管（明确指定独立存放路径，禁止覆盖既有密钥。建议带强口令、`ssh-keygen -t ed25519 -C ""` 无邮箱注释，与日常 Git SSH 密钥隔离），**严禁交给 AI Agent 或由 AI 自动签名**。

```text
# 1. 基于真实已提交的 BASE_SHA 与 PR_HEAD_SHA 生成待签载荷与仓外完整差异清单（拒绝 WORKTREE）
python -I -B -X utf8 scripts/catalog_guard.py prepare-approval BASE_SHA PR_HEAD_SHA \
  --out-dir D:\Temp\approval-review-new \
  --approver <匿名主标识> --scope <scope> \
  --reason "<非敏感变更原因>" --evidence-file D:\Temp\evidence.json --ttl-hours 72

# 2. 人工复核 D:\Temp\approval-review-new\diff-manifest.json 后，本机离线签名（人工输入口令）
ssh-keygen -Y sign -f "<本地私钥路径>" -n safecar-atlas-catalog-approval D:\Temp\approval-review-new\approval-payload.json

# 3. 打包并离线自检，确认输出 LOCAL_APPROVAL_VERIFY_PASS 且 bundle 不超过 32768 字节
python -I -B -X utf8 scripts/catalog_guard.py bundle-approval \
  --payload D:\Temp\approval-review-new\approval-payload.json \
  --sig D:\Temp\approval-review-new\approval-payload.json.sig \
  --out D:\Temp\approval-review-new\approval-bundle.txt \
  --verify-base BASE_SHA --verify-candidate PR_HEAD_SHA
```

上例在仓外排他新建 `approval-bundle.txt` 和 `approval-bundle.txt.b64`。本地分别对两个文件按原始字节计算 SHA-256，与打包结果核对。不要把完整凭证打印到终端，仅手工复制后者的完整单行内容。

#### HARDEN-01 合并前强制人工复核

已成功的检查可能在凭证过期、替换或删除后仍显示绿色。EdgeOne 独立监听 main push，可能先于 push CI 完成部署。负责人必须串行处理每份高风险审批。

1. 复核可信 main、`BASE_SHA` 与签名中的 `baseCommit`、PR HEAD、实际合成候选、全量差异和范围，确认有效期覆盖合并及 main push CI。
2. 确认上一笔已验收并删除临时 Secret。保存本次双摘要，手工将单行文件内容粘贴到唯一 Repository Secret。
3. 设置后以[全新 pull_request 事件](https://docs.github.com/en/actions/reference/workflows-and-actions/events-that-trigger-workflows#pull_request)触发，例如适用时重新打开 PR。核对新 Run ID、事件类型和候选提交。[仓库 Secret 在运行排队时读取](https://docs.github.com/en/actions/reference/security/secrets)，[重跑沿用原 SHA 与 REF](https://docs.github.com/en/actions/how-tos/manage-workflow-runs/re-run-workflows-and-jobs)，不得依赖旧运行重跑证明凭证新鲜度。
4. 核对新门禁的 `PASS_APPROVED`、可信基础、实际候选、范围、有效期和两项摘要，确认最新 `validate-test-build` Required Check 成功。普通 merge 和 squash 仅完成本地内容一致性模拟。
5. 临合并再次核对当前 main、候选差异、凭证双摘要和有效期。发生变化或无法确认则停止并重新审核。通过后由负责人及时人工合并。
6. 分别确认 main push CI 通过和 EdgeOne 生产验收完成，随后删除临时审批 Secret，仓外归档审核记录。

#### 密钥生命周期与信任边界

- 轮换、撤销或丢失恢复均通过独立策略 PR 更新公钥及策略。私钥只用于审批签名。疑似泄露时立即停止审批、删除临时 Secret 并撤销对应公钥。
- 步骤级绑定无法防止同仓库恶意工作流另行读取 Secret。跨策略 PR、过期绿色检查、管理员误操作和 EdgeOne 独立部署窗口仍有风险。继续逐行审查工作流和策略变更，保留生产回滚能力。**扩大协作写权限前必须进一步解决工作流信任边界**，确保未经信任的工作流无法获得审批 Secret。

### 7.6 阶段 08 离线 AI 辅助提取与本地工作台并排人工采纳

阶段 08 采用「仓外离线提取 + 本地工作台只读并排人工采纳」模式。`workbench_server/` 继续保持 **100% 离线、零外网请求、零模型 API Key**；所有 AI 输出均被限制在只读独立层，绝不自动写入草稿、绝不自动提交、绝不解锁 `car.safetyProfile`、也绝不进入公开导出包（`MANUAL_PR_SUMMARY.json` 与 `src/data/cars.json` 候选快照）。

#### 仓外离线提取流水线（零 Key / `dsh` 回放优先）

在仓库外部私有目录（例如 `D:\Temp\stage08-run`）准备脱敏切片与 `manifest.jsonl` 后，依次执行：

```text
# 1. 校验仓外目录与当前动态基线，按页分流（text_ok / visual_icon_table / scan_image_pdf / garbled_font_map）
#    并为每个 text_ok 题目生成独立单题无状态提示文件 prompts/<questionId>.json
python -I -B -X utf8 scripts/ai_extract_pipeline.py prepare D:\Temp\stage08-run

# 2. 使用 dsh 等本地离线工具逐题独立会话生成脱敏 JSON 答案，存入 D:\Temp\stage08-run\replay\<questionId>.json
#    再以默认离线模式执行闭合 Schema 校验与规则降级（单题失败自动转 manual_required，不中断整批）
python -I -B -X utf8 scripts/ai_extract_pipeline.py run D:\Temp\stage08-run --model dsh-deepseek --adapter replay

# 3. 打包并独立复验脱敏只读候选包（Stage08CandidateBundleV1，<= 1 MiB，<= 200 条，全量 review.status="pending"）
python -I -B -X utf8 scripts/ai_extract_pipeline.py pack D:\Temp\stage08-run --out D:\Temp\stage08-bundle.json
```

> 若未来确需在仓外 CLI 使用可选免费/低成本 API（`--adapter gemini|openai`），必须显式附加 `--allow-network`、在任务中标记 `networkApproved: true` 并仅通过进程临时环境变量提供密钥（严禁写入仓库或磁盘配置）；触发 `RPM`/`RPD`/`HTTP_429` 时将自动停止后续外网请求并保留已成功条目。

#### 本地贡献者工作台导入与并排人工采纳

1. 在本地工作台打开可编辑草稿（`draft` / `changes_requested` / `validation_failed` / `stale_conflict`）后，点击默认折叠的 **「导入 AI 候选包（可选）」**，选择本地 `.json` 文件或粘贴候选包 JSON。
2. 工作台后端通过 `POST /api/workbench/submissions/<id>/ai-candidates` 调用 `scripts/ai_extract_pipeline.py::validate_stage08_bundle` 执行零信任二次复验（校验闭合 Schema、重复键、非有限数、≤1 MiB、≤200 条、目标车型一致、`review.status == "pending"`、规则降级完整性与 `safe_text` 隐私/路径/密钥过滤），存入独立辅助表 `ai_candidate_batches` / `ai_candidate_items`，并在 `review_events` 哈希链中记录脱敏摘要。若候选包 `baseCommit` 与当前工作台基线不一致，面板将显示醒目的基线差异警示。
3. 人工对照原文页码、章节与逐字摘录逐条核对：
   - 仅当 `status === "ready"`、无 `ruleFlags` 且结论明确时，允许点击 **「采纳到表单」** 将可映射字段（气囊数量、全系标配/未配备布尔项、侧气帘形态）填入前端 `draftCar` 并标为未保存（`isDirty=true`）；**绝不自动保存或提交**，仍须人工复核后手动保存草稿、提交冻结并走双人防自审与 `validate_cars.py` + `catalog_guard.py` 门禁。
   - 凡触发规则降级、`partial` 部分配置、视觉/扫描/乱码分流页（`visual_icon_table` / `scan_image_pdf` / `garbled_font_map`）或高敏只读字段（`crashTests`、`crashTests.domesticDiffNote`、`blindSpotWarning`、`safetyProfile`），一键回填按钮自动禁用，仅提供原文/页码参考与 **「已人工直填」** / **「忽略」** 处置记录。

#### 无 AI / 断网 / 不可用时的纯人工回退

无 AI 候选包、未配置模型、断网、限流或遇到扫描/图标/乱码 PDF 时，直接保持候选面板折叠或忽略面板，工作台 100% 退化为既有纯人工录入、证据图上传、双人审核与受控导出流程，零阻断、零报错。

#### 本机一键启动与一次性令牌登录（仅限回环地址）

在真实本地仓库上使用工作台时，`demo_local` 演示登录继续严格锁死在 `--synthetic-demo-mode` 合成演练目录；真实仓库仅允许通过本机回环一次性随机令牌登录（`--local-token-mode`）：

```text
# 1. 只读自检（校验仓外运行目录、回环绑定、Git 基线与依赖，不拉起服务、不写文件）
py -3 -B scripts/start_local_workbench.py --check

# 2. 一键同时拉起本地工作台后端（127.0.0.1:8787）与 Vite 前端（127.0.0.1:5173）
py -3 -B scripts/start_local_workbench.py
```

- 启动器默认使用仓外运行目录 `<仓库父目录>/.safecar-atlas-workbench-runtime`（可通过 `--runtime-dir` 指定其他仓外非符号链接目录，拒绝仓内路径与非回环地址），在内存中生成 256-bit 一次性随机令牌并通过后端子进程私有环境变量 `SAFECAR_LOCAL_WORKBENCH_TOKEN` 传递（后端读取后立即从进程环境移除，绝不传入 CLI 参数、不暴露给 Vite、不落盘）。若主干 `HEAD` 更新导致已有运行库绑定基线与当前 `HEAD` 不一致，`--check` 与启动预检均会只读拦截并原样保留旧库，提示改用新基线隔离目录（例如 `--runtime-dir <父目录>/.safecar-atlas-workbench-runtime-<新提交前12位>`）。
- 在浏览器打开终端输出的 URL（默认 `http://127.0.0.1:5173/workbench`，若指定 `--vite-port 80` 则自动省略 `:80` 为 `http://127.0.0.1/workbench`），在「本机一次性令牌登录」卡片中选择 `local_contributor`（贡献者，起草/上传证据/采纳 AI 候选/提交审核）或 `local_maintainer`（维护者/审核员，复核他人提交/导出仓外候选包/控制写开关），粘贴终端打印的一次性令牌即可登录。本机账号分离在审计日志与导出 `MANUAL_PR_SUMMARY.json` 中明确记为 `local_token_account_separation` 且 `realIdentityTwoPersonVerified=false`（绝不伪装为真人双人认证）。
- **严格单次消费**：令牌仅通过常量时间比对校验（60 秒内超过 5 次失败触发 `429 TOO_MANY_ATTEMPTS`），**首次成功登录后立即在服务端作废**（再次复用返回 `401 TOKEN_ALREADY_USED`），前端同步清空输入框且绝不写入 `localStorage`/`sessionStorage`。如需切换另一枚本机账号或重新登录，按 `Ctrl+C` 安全停止并重启启动脚本即可获取新的一次性令牌。

#### 工作台全面大白话中文化与展示红线（PR #21）

- **集中映射层与契约隔离**：工作台前端展示文案统一收敛于 `src/workbench/zhLabels.ts`（涵盖字段中文名、审核状态、阻断/校验错误码、AI 候选状态与分流标签、审计事件与结构差异描述），底层 HTTP API 字段名、枚举值与 JSON 载荷 **100% 保持不变**，严禁因中文化修改接口契约。
- **自由文本防误译红线**：`formatEnumStringZh` 仅允许对显式白名单字段路径执行枚举翻译；所有自由文本字段（如 `price.note`、`groupAdvice.oneLiner`、`dataSourceNote`、`keywords` 等）严禁套用枚举映射，必须原样透传，避免将英文车型名或说明词误译。
- **`before` 侧防串读红线**：`formatImageObjectZh` 渲染变更前（`side === 'before'`）快照时严禁回查新草稿（`draftCar`）中的图片元数据，确保改动前后的真实差异不被掩盖。
- **确定性北京时间**：`formatBeijingTime` 固定按 UTC+8 计算时间戳展示，不依赖宿主机时区或浏览器 Locale，保障跨设备与单测断言一致。
- **技术详情默认折叠**：SHA-256 摘要、审计哈希链、原始 `structuralDiffs` 载荷与技术错误码统一默认折叠进 `<details>`「技术详情」，日常人工审阅直接阅读大白话摘要，需复核零信任证据时可一键展开原始字段。
