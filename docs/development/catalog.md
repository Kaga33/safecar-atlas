# 车型档案、证据与图片

[开发指南](../../DEVELOPMENT.md) · [当前交接](../HANDOFF.md)

先核对[隔离候选](protection.md#72-隔离候选)和[验收标准](review.md#62-发布前四组硬性验收标准scriptsvalidate_carspy)。模板只说明结构，实车信息逐项查证。涉及已核验档案时另读[专项审批](approvals.md)。

## 2. `src/types/car.ts` 核心数据结构与枚举速查

### 2.1 `CarModel` 顶层字段
| 字段 | 类型 | 必填 | 说明 |
| --- | --- | --- | --- |
| `id` | `string` | 是 | 全局唯一，须符合 `[a-z0-9][a-z0-9-]{1,80}`。用于直达与对比，保留已有编号。新编号推荐 `品牌-车型-年份`，如 `li-auto-l6-2024` |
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
| `hardware` | `SafetyHardware` | 是 | 含 `airbags`、`seatbelts`（`front`/`rear`）、`bodyStructure`、`activeSafety`、`batterySafety`。电池项不可省略，燃油或未知时填 `null`。对象的 `chemistry` 和 `packProtection` 须为非空文本，`cellSupplier`、`note` 如提供须为文本 |
| `groupAdvice` | `GroupAdvice` | 是 | 含 `oneLiner`、`consensusLevel`、`recommendedTrim`、`highlights[]`、`pitfalls[]` |
| `referenceLinks` | `ReferenceLink[]` | 是 | 精准溯源链接数组（详情页底部渲染为外链按钮组） |
| `evidenceImages` | `EvidenceImage[]` | 否 | 群友实拍/白车身证据图（`url`、一句话 `caption`、可选 `category` 与 `source`），仅详情抽屉展示并支持 Lightbox 放大 |
| `contributors` | `ContributorRecord[]` | 否 | 群友数据共创者结构化署名列表（`{ name, items[], date? }`），支持同一车型多人按各自贡献模块署名 |
| `safetyProfile` | `SafetyProfileV1` | 否 | 阶段 05 字段级安全证据与适用年款/市场版本体系（**当前冻结观察**：保留既有字段定义、前端展示与 `PROFILE_PROTECTED_CHANGE` 硬红线只读保护，暂不新增业务写入，Python 端统一复用 `scripts/shared_rules.py`） |

### 2.2 核心枚举合法取值
- **群内共识 `consensusLevel`**：
  - `'benchmark'` → `安全标杆`
  - `'reliable'` → `稳妥推荐`
  - `'caution-low-trim'` → `慎选低配`
  - `'warning'` → `避坑预警`
  - `'pending-review'` → `待核验`（中性灰徽章，所有 `unverified` 底表车型强制使用此项）
- **侧气帘覆盖形态 `hardware.airbags.curtainType`（`CurtainAirbagType`）**：
  - `'full'`（完整前后贯穿式）| `'short'`（短气帘，覆盖不全）| `'high-trim-only'`（仅高配/选装）| `'none'`（确认无侧气帘）| `'unknown'`（待核实）
  - 与布尔字段 `curtainStandard`（是否全系标配侧气帘）独立表达：允许全系标配短气帘（`curtainStandard: true` + `curtainType: 'short'`），但只要 `curtainType === 'short'` 永久禁止挂 `standard-curtain-airbag` 标签（完整规则见[第 3.1 节](#31-防幻觉与多机构自动化同步规范)与[第 6.2 节](review.md#62-发布前四组硬性验收标准scriptsvalidate_carspy)）。
- **客观硬核标签 `safetyTags`**：
  - `'ciasi-core-all-g'`（中保研全G）、`'ciasi-all-g-plus'`（三项全G+）、`'safety-parity'`（全系安全平权）、`'rear-pretensioner'`（后排预紧安全带）、`'high-strength-steel-80'`（高强钢铝>80%）、`'standard-curtain-airbag'`（标配侧气帘，要求 `curtainStandard === true` 且 `curtainType !== 'short'`；仅限全系标配**完整覆盖前后排车窗的贯穿式侧气帘**，短气帘禁止挂此标签）、`'standard-center-airbag'`（标配中置气囊）、`'standard-aeb'`（全系标配AEB）
- **测试机构 `agency` 与评分制**：
  - `'C-IASI'`：填写 `summary`（四大主项 `SafetyGrade`）及可选 `details`
  - `'C-NCAP'` / `'Euro-NCAP'`：填写 `ncapScores`（`stars` 用 `5` 或 `5.5` 表示 5★+、`overallRate`、`occupantRate`、`childOccupantRate`、`pedestrianRate`、`activeSafetyRate`）
  - `'IIHS'`：填写 `iihsSummary`（`award`: `'TSP+' \| 'TSP' \| 'None'` + 四项核心 `SafetyGrade`）及可选 `details`
  - 注意：`IIHS` 与 `Euro-NCAP` 属于海外机构，**务必填写 `domesticDiffNote`** 说明国产版在轴距、气囊、防撞梁与热成型钢上是否同源
- **碰撞评级 `SafetyGrade`**：`'G+' | 'G' | 'A' | 'M' | 'P' | 'N/A'`
- **约束安全带 `seatbelts.front` / `seatbelts.rear`**：
  - `type`：`'火药双预紧限力' | '电机预紧限力' | '火药预紧限力' | '预紧限力式（机构未细分）' | '仅限力式' | '普通锁止式' | '待核实'`
  - 资料同时确认预紧和限力、未指明机构时，可选 `预紧限力式（机构未细分）`。仅有预紧、三点式或未系提醒时不能选。不得推断驱动方式、数量、动态锁舌或后排中座，也不参与对比判优。后排预紧标签仍需单独核对。团队版前后端更新后可先送审，本机送审及正式入库须满足原标签校验。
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
  - [海外只读核对](../../scripts/sync_overseas.py)的观察范围可到 2027 年，正式收录边界不随之延长。Euro NCAP 分别记录评级年、发布年和规程年，未确认发布年时不拿评级年补填。只解析已识别的 2023–2025 旧规及 2026 四维规程。IIHS 链接年份按车型年留存，只有报告自身可明确归属的奖项才能提取。缺证据时不填奖项，不能推定未获奖。新规程另取真实样本核实后再适配。
- **零幻觉铁律与精修保护**：
  - 严禁填机构首页 URL，所有 `reportUrl` 与 `referenceLinks` 必须为具体车型直达报告页（如 C-IASI `/products/show-<id>.html`、C-NCAP `/evaluation/<id>`、IIHS `/ratings/vehicle/...`、Euro-NCAP `/assessments/...`）。
  - C-IASI 报告号须为不带前导零的正整数。检查网址时按解码后的路径核对，保留有效的官方原链接。编号异常时回查来源，不自行改号。
  - 官网报告未披露的硬件/价格字段必须标记为 `"待核实"` / `"unknown"` / `"未知（待群友补充）"` / `null` / `0`。历史脚本可能使用 0 或 false 占位，不可视作明确结论。报告定位或成绩核对通过，仍须查清国内年款、送测与最低配的差别。维护者逐项核实后才可录入，禁止由脚本或 AI 代作人工共识、填写核验日期或提升核验状态。
  - **多车型配置表**应同时核对完整表头、目标列、行名和图例。先确认年款、动力、配置及座位数，特别留意同名普通版和 Pro 版、置顶列、选装包。网页复制或 PDF 文本提取可能丢失标配圆点、勾选及分栏。回看原页，避免把相邻列的横线当成本列结论。无法对应时保留待核实。
  - **证据的适用范围**。车辆认证表用于核对型号，分项测试图标用于核对哪款车参加了哪个项目。气囊安装位置不能直接折算总数。安全带未系提醒、预紧、限力、驱动方式与动态锁舌分别查证。保留手册的「视装备而定」等条件，不能把单个座位或版本的结论扩大到全车或全系。
  - **分款数量与送测项目**。气囊数量优先核对厂方同年款各配置列的明确数量、图例与脚注，区分气囊个数和气室数。分别核实最低配和送测版本，同型号的不同配置还要看具体款名。引用[中保研总表](https://www.ciasi.org.cn/products/list-492.html)的高配星号时，核对年度、车型行及表下注释。年度总表供复查脚注，车档外链仍应直接定位到相应车型或报告。星号在行末的位置不能确定哪一项由哪款车参测。分工以对应报告的分项图标为准，详情页未重复脚注也不能据此删除原注。
  - **`referenceLinks[].type` 严格区分**：`teardown`（拆车实测）**仅限实体拆车或白车身切割实测**；基于维修手册、官方配置表或白车身宣传图制作的视频/图文解析一律使用 `other`（参考资料）。
  - **同代同平台气囊红线**：严禁将老平台/经典版（如老平台经典轩逸 2 气囊）混填入新一代车型（如第 14 代轩逸 4 气囊）的 `hardware.airbags.baseCount`。
  - **侧气帘标配与形态解耦口径**：`curtainStandard`（是否全系所有配置均配备侧气帘）与 `curtainType`（侧气帘覆盖形态：`full` 完整贯穿 / `short` 短气帘 / `high-trim-only` 仅高配 / `none` 无侧气帘 / `unknown` 待核实）独立表达：`curtainStandard: true` 允许搭配 `full`、`short`（全系标配短气帘）、`unknown` 或省略，仅禁止自相矛盾的 `none` / `high-trim-only`；`curtainStandard: false` 禁止搭配 `full`，允许 `high-trim-only` / `none` / `short`（兼容伊兰特、星瑞等既有记录与仅高配短气帘）/ `unknown` 或省略。**短气帘避坑红线不变**：`standard-curtain-airbag` 标签仅允许在 `curtainStandard === true` 且 `curtainType !== "short"` 时挂载，`curtainType: "short"` 一律禁止挂 `standard-curtain-airbag` 并在备注与避坑中写明。前端卡片、详情抽屉与 PK 矩阵统一通过 `hardwareEvidence` / `getCurtainAirbagStatus` 区分展示完整贯穿、全系/高配短气帘、低配减配、无侧气帘与待核实。
- **联网预览命令**（默认不落盘，保留 `--dry-run` 与 `--limit N`，候选导出见[第 7 节](protection.md#72-隔离候选)）：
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

## 4. 车型参考图与证据图

按条目保留资料提供者的公开署名和原始出处。提供资料、拍摄图片、出具报告可能是不同的人或机构。原编辑陈述按其适用范围记录，缺少旁证不直接推翻，也不扩展为全系核验。出现明确相反证据时，对照原稿、版本和来源另行更正或撤换，保留追溯记录。截图及转载须核实原作公开许可和署名要求。未经确认的图片仅按许可范围私下核对，不因注明出处、网站免费或尚无异议而公开。

1. **存放与命名**。普通参考图使用 `public/images/cars/<car-id>.webp`，单独核准的 AI 插画使用 `public/images/cars/<car-id>-illustration.webp`，证据图按车型保存在 `public/images/evidence/<car-id>/`。[共享规则](../../scripts/shared_rules.json)仅允许小写 ASCII 字母、数字、连字符和下划线组成的图片名与证据子目录。扩展名固定 `.webp`，排除额外点号和测试目录。插画不得直接写入普通 `imageUrl`。资料中的路径以 `/images/` 开头，保留既有缓存版本参数。本机工作台只允许原样沿用同一车型基线封面的 `?v=数字`，不得新增、改写、删除该参数或跨车套用。原始附件和许可材料留在仓外。
2. **来源与适用范围**。在仓外按文件记录原始页面或原件出处、访问日期、图片摘要、对应年款和配置、可用范围及其依据。分别核对展示、处理、署名和车标使用条件。视频编号、提交记录、资料来源徽章和白底外观均不足以单独确认图片许可。保留历史图片和原始出处。需要授权的素材先核对使用条件，勿以去水印代替授权。版本、车系或车型不同须分别确认，历史款不能用搜索默认返回的最新款代替。
3. **展示与降级**。白底左前 45° 参考图保留纯白四角和车身留白，建议画幅 `600×400`。已有参考图通过 `mix-blend-multiply` 与方格底色融合。无图或加载失败显示「通用轮廓示意」。原创银灰工程插画须另行核准并标明“AI 生成示意图”（完整视觉画风、审校流程与五套提示词模板见[银灰车型插画规范](illustrations.md)）。插画仅辅助辨认车型，不用于证明配置、跨车型共用或替代资料图。不要求成员找图或实拍。

   **独立插画封面**。先以图片 PR 新增 WebP，另以展示代码 PR 在 [插画清单](../../src/config/illustrations.ts) 中按精确公开 ID 和文件 SHA-256 登记。仅启用负责人逐款核准并列入清单的插画。新增档案或同车系的其他版本不自动沿用。构建只输出公开车型选中的封面，核准文件缺失或内容不符时停止。旧图和原 `imageUrl` 保留在档案中，插画加载失败回到通用轮廓。既有 `IMAGE_REPLACED`、`IMAGE_REMOVED` 和核验保护继续生效。
4. [图片候选脚本](../../scripts/fetch_car_images.py)只整理仓外候选，按[第 7.2 节](protection.md#72-隔离候选)核对。请求限登记的 HTTPS 站点，每次跳转重查，最多 3 次。单响应最多 8 MiB，按声明长度和实收字节分别检查，不接收压缩响应。解码限静态 JPEG、PNG、WebP 及本机支持的 AVIF，转换前检查不超过 1200 万像素。来源通过技术检查仍须人工核对车型和使用授权。正式图片变更须与代码和文档隔离。
   - **运行环境**：Python 3.10+，依赖 `httpx` 与 `pillow`（脚本头部已声明 PEP 723 依赖）。
   - **抓取策略（三源分级 + 子车系校验）**：
     - **有驾主源**：预热会话 Cookie 后搜索 SSR 页面 `window.__INITIAL_STATE__.search.aladdin`，自动展开 `BRAND_SEARCH_ALIASES` 品牌全称别名（如 `昊铂` → `广汽昊铂`、`大通` → `上汽大通MAXUS`）；并通过 `_aladdin_title_matches` 校验命中卡标题是否真正包含目标子车系，若父车系覆盖子车系（如 `朗逸新锐` 命中 `大众朗逸`）则拒绝误用父系官图，自动下钻 `/pic/s-<series_id>` 与 `/m-<mid>` 检索在售最新车款无水印原图。
     - **汽车之家透明图备用**：通过 `AjaxIndexCarFind` 精确匹配完整车系/子车系（不回退父车系，跳过 `96x96` 品牌标）并自动将 4:3 透明图居中裁切规整为 `600×400` 白底 WebP。
     - **Bing CN 兜底**：过滤图库水印/无关域名并校验结果 `t` 标题关键词相关性。
   - **防风控与容错**：复用 `httpx.Client` 会话，默认单车间隔 `2.0–4.5s` 随机延时（支持 `--delay-min` / `--delay-max` 调参）；仅在内存转换图片，指定隔离目录才写候选，已移除正式目录检查点；遇 `403`/`429`/`5xx`/网络超时按指数退避最多重试 2 次，单车失败仅跳过并打印原因，不中断整体流程。
   - **图片处理与非白底提醒**。过滤动图、竖图、过小图（低于 `400×220`）及异常宽高比（超出 `1.1–2.6`），通过 `alpha_composite` 铺白底，最大宽度 `800px` 等比缩放，以 `quality=85` 保存 WebP。四角像素检查（`min(rgb) < 245`）仅供筛查，仍需人工核对车型、画面与可用范围。
   - **Windows 下查看参数**。在项目根目录运行下方只读帮助。指定 `--id` 可定位单车，`--source` 指定来源，`--limit` 限制数量。默认跳过已有图，`--force` 重新生成候选。使用 `--candidate-dir` 时指定独立仓外目录，不将候选目录复制进正式目录。

     ```powershell
     py -3 -B -X utf8 scripts/fetch_car_images.py --help
     ```

5. **静态图片缓存**。`public/images/` 下的静态图片不带文件名哈希。[edgeone.json](../../edgeone.json)、[public/_headers](../../public/_headers) 和 [vercel.json](../../vercel.json) 为 `/images/*` 配置 `Cache-Control: public, max-age=0, must-revalidate`。同名替换涉及 `IMAGE_REPLACED` 保护，不能直接覆盖。将来如有获准的图片更新流程，还须核对文件名和查询版本（例如 `?v=2`），并检查浏览器和边缘缓存实际返回的文件摘要。

### 跨车共用图片

`src/config/publicCatalog.ts` 只在公开车型范围内，对可展示的证据图按文件内容计算 SHA-256。不同车型编号对应相同文件内容时，在公开虚拟模块中单独导出涉及的图片地址。原始目录、图片、版本参数、图注和核验状态不变。文件路径复用原有白名单和符号链接检查，打包采用比对时读取的同一份证据图字节。浏览器无需为判断共用关系额外下载证据图。

「跨车共用」只反映图片内容相同。同一车型内多次引用、标题相同或源自同一视频均不单独触发此提示。拼图逐块核对车型，带星号的说明回查完整脚注。只做字节比对，裁切、重编码或外观近似的图片仍需另核。未出现提示也不能证明图片独立或适用于全系。
