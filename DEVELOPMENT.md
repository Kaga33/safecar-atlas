# 车安图鉴（safecar-atlas）开发与数据录入规范

> 本文档面向后续新对话维护代码、迭代视觉与日常向 `src/data/cars.json` 录入/更新车型数据。视觉与交互边界请同步遵守 [DESIGN.md](./DESIGN.md)。

---

## 1. 技术栈与项目目录架构

- **核心技术栈**：React 19 + TypeScript 5.8（严格模式）+ Vite 6 + Tailwind CSS v4（纯静态构建产物，无后端依赖）。
- **常用命令（Windows PowerShell 注意使用 `npm.cmd`）**：
  - `npm.cmd run dev`：启动本地 Vite 开发服务
  - `npm.cmd run validate`：运行全库数据与核验闸门验收脚本（`scripts/validate_cars.py`）
  - `npm.cmd run typecheck`：执行 `tsc --noEmit` 类型检查
  - `npm.cmd test`：执行 Vitest 单元测试（`carFilters`、`urlState` 与真实目录排序不变量）
  - `npm.cmd run build`：执行 `tsc --noEmit && vite build` 生成 `dist/`（不依赖 Python，保持 EdgeOne Pages 兼容）

### 目录与文件职责
| 路径 | 职责说明 |
| --- | --- |
| `src/types/car.ts` | 核心领域模型（`CarModel`、`CrashTestRecord`、`SafetyHardware` 等）与中文枚举字典 |
| `src/data/cars.json` | 唯一车型数据源（当前 `version: "2.0.0"`，默认推荐序见第 5.1 节分层权重） |
| `src/config/links.ts` | 外部协作链接集中配置（`SUBMISSION_FORM_URL`：顶栏「提交车型 / 纠错」表单链接） |
| `src/index.css` | CSS 设计变量（语义色、评级色块、共识色条、来源印记、警示色）与 `.engineering-grid-bg` 网格底纹 |
| `src/utils/carFilters.ts` | 机构优先级排序、同义词检索（`WeakMap` 缓存）、价格格式化（`formatMsrp`）、多维过滤、列表排序与 PK 优胜项计算 |
| `src/utils/urlState.ts` | URL 直达解析（`?car=` / `?compare=`）、历史栈返回键关闭与 `localStorage` 持久化 |
| `src/components/HeaderBar.tsx` | 单行顶栏、碰撞评级与来源说明浮层、「提交车型 / 纠错」按钮 |
| `src/components/FilterBar.tsx` | 搜索框、排序菜单、多维芯片筛选及移动端折叠抽屉 |
| `src/components/CarSilhouette.tsx` | 白底实车图 `mix-blend-multiply` 正片叠底融合与无图工程蓝图降级、右上角来源印记 |
| `src/components/SafetyMetaBadges.tsx` | 群内共识徽章、数据来源印记徽章、DLT 动态锁舌徽章、星级格式化与语义配色（`getNcapStarStyle`） |
| `src/components/GradeBadge.tsx` | 六级碰撞评级徽章（`G+`/`G`/`A`/`M`/`P`/`N/A`） |
| `src/components/CarCard.tsx` | 车型主卡片（实测/海外警示/未测硬件聚焦态、客观标签、核验日期、共识总结） |
| `src/components/CarDetailDrawer.tsx` | 详情抽屉（多机构 Tab、海外差异警示、行情线索折叠、安全带模块、多溯源按钮组、贡献者致谢） |
| `src/components/CompareDock.tsx` | 底部悬浮已选对比栏（1–3 台） |
| `src/components/CompareModal.tsx` | 多车横向 PK 弹窗（含群内共识、前/后排安全带对比、移动端 3 车双向横滑） |
| `public/images/cars/` | 本地实车左前 45° 白底官图存放目录（WebP / PNG） |
| `public/images/evidence/<car-id>/` | 审核通过的群友实拍/白车身证据图（去水印、去 EXIF、转 WebP，详情抽屉缩略图+Lightbox 展示） |
| `scripts/sync_ciasi.py` | C-IASI 中保研只读核对与人工审核候选输出脚本（基于可信 `report_key` 索引，保留全部既有车型与历史报告不变，新增与冲突全入审核队列） |
| `scripts/sync_cncap.py` | C-NCAP 2021/2024 版规程自动化采集与多机构合并脚本 |
| `scripts/sync_overseas.py` | Euro-NCAP 与 IIHS（2023–2026 年国内在售车型）海外实测采集与国产差异警示合并脚本 |
| `scripts/fetch_car_images.py` | 实车官图增量抓取脚本（有驾主源含品牌全称别名与子车系车款下钻 + 汽车之家透明图备用 + 标题校验 Bing 兜底，支持 `--id` 定向重抓与 `--source` 选源） |
| `scripts/discontinued_blacklist.json` | 国内已停售/品牌退市/换代淘汰旧款黑名单，同步与验收脚本自动跳过 |
| `scripts/import_survey_csv.py` | 腾讯问卷原始导出 CSV 解析、同人/同车合并去重、`=Hyperlink` 提取与歧义提醒脚本 |
| `scripts/validate_cars.py` | 全库四组硬性验收脚本（`npm.cmd run validate`） |
| `src/utils/__tests__/` | `carFilters` 与 `urlState` 单元测试，及真实 `cars.json` 默认排序不变量验证 |
| `scripts/requirements-test.txt` | 离线解析与 WebP 回归测试所需的最小第三方依赖锁文件（精确版本 + wheel SHA-256 哈希，供 CI 隔离虚拟环境使用） |
| `.github/workflows/ci.yml` | GitHub Actions 自动校验（可信基础版本比较、标准库保护回归、`validate_cars.py`、隔离虚拟环境离线解析/WebP 测试、`typecheck`、`test` 与 `build`） |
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

### 2.2 核心枚举合法取值
- **群内共识 `consensusLevel`**：
  - `'benchmark'` → `安全标杆`
  - `'reliable'` → `稳妥推荐`
  - `'caution-low-trim'` → `慎选低配`
  - `'warning'` → `避坑预警`
  - `'pending-review'` → `待核验`（中性灰徽章，所有 `unverified` 底表车型强制使用此项）
- **客观硬核标签 `safetyTags`**：
  - `'ciasi-core-all-g'`（中保研全G）、`'ciasi-all-g-plus'`（三项全G+）、`'safety-parity'`（全系安全平权）、`'rear-pretensioner'`（后排预紧安全带）、`'high-strength-steel-80'`（高强钢铝>80%）、`'standard-curtain-airbag'`（标配侧气帘，仅限全系标配**完整覆盖前后排车窗的贯穿式侧气帘**）、`'standard-center-airbag'`（标配中置气囊）、`'standard-aeb'`（全系标配AEB）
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
  - **完整贯穿侧气帘口径**：仅全系标配**完整覆盖前后排车窗的贯穿式侧气帘**时 `curtainStandard` 填 `true` 并挂 `standard-curtain-airbag`；虽全系 6 气囊但已证实为「短气帘/无法覆盖车窗前部」（如伊兰特、星瑞）的车型，`curtainStandard` 填 `false` 且**必须显式填写 `hardware.airbags.curtainType: "short"`**（不挂 `standard-curtain-airbag` 并在备注与避坑中写明），无侧气帘填 `"none"`，高配才有填 `"high-trim-only"`，仅高配选测 `*` 待核实可省略或填 `"unknown"`。前端卡片、详情抽屉与 PK 矩阵统一通过 `getCurtainAirbagStatus` 区分展示「短气帘」「低配减配」「无侧气帘」与「待核实」。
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

---

## 6. 腾讯问卷纠错/补录工作流与四组硬性验收标准

### 6.1 腾讯问卷纠错/补录标准操作（防重复、防错车、防脑补）

注意：问卷脚本独立于采集保护。清理会涉及整批 CSV、ZIP 和解压目录，未获独立批准不得执行。
1. **源头带 ID**：群友从详情抽屉点击「本车纠错 / 补录（自动带ID）」时，自动复制 `[车安图鉴纠错] ID: <car.id> | <品牌> <车型>` 并打开问卷。
2. **必须导出「原始数据 CSV」**：从腾讯问卷后台「回收数据 → 导出原始数据」下载 CSV（勿用统计分析导出，否则丢失附件图片超链接与单条提交类型），放入已加入 `.gitignore` 的 `inbox/` 目录。
3. **先跑解析去重脚本再审核落盘**：
   ```bash
   python scripts/import_survey_csv.py inbox/<导出文件>.csv
   ```
   脚本自动按 `(规范化车型, 群内昵称)` 合并同一位群友的追补图片/重复提交，自动解压同目录下附件 `.zip` 按 `<编号>_*` 配对图片，并标注缺失项（如未提 DLT、未提指导价、未明确 AEB 或年款/配置差异）。确认变更清单后再写入 `cars.json` 与 `public/images/evidence/<car-id>/`（去水印、裁除多余 App 界面、去 EXIF 转 WebP）。
4. **歧义绝不脑补，审核完自动清理临时素材**：
   - 未写明 DLT 的统一填 `"unknown"`；未写明 AEB 标配或指导价的按 `false` / `0` 并在备注写明「待核实/待补充」。
   - 入库并核验完成后，再运行标记与清理命令：
     ```bash
     python scripts/import_survey_csv.py inbox/<导出文件>.csv --mark-processed --cleanup
     ```
     （若已单独标记过，也可直接运行 `python scripts/import_survey_csv.py --cleanup`。）脚本会自动从 `src/config/links.ts` 读取默认问卷 ID（支持 `--survey-id` 覆盖）、统一将附件解压至 `inbox/attachments/` 并支持使用 `is_relative_to` 防 Zip Slip；清理时自动删除 `inbox/` 中的原始 CSV（含 IP/UA 隐私）、ZIP 与解压原图，仅保留 `inbox/.processed_ids.json` 防止下次重复拉取。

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
   - `baseCount < testedCount` 禁止挂 `safety-parity`；`curtainStandard === false` 禁止挂 `standard-curtain-airbag`；`curtainType` 与 `curtainStandard` 必须语义一致，且已核验全系 6+ 气囊但 `curtainStandard === false` 时强制显式声明 `curtainType`（`"short" | "high-trim-only" | "none"`）；`aebStandard === false` 禁止挂 `standard-aeb`；`crashTests` 为空禁止挂 `ciasi-*`；海外机构必须填写 `domesticDiffNote`；禁止机构首页 URL 与黑名单停售车回流。
4. **构建与视觉验收清单**：
   - 若改动界面样式、颜色变量或组件结构，先阅读 [DESIGN.md](./DESIGN.md)，改完运行：
     ```bash
     python C:\Users\Administrator\.gemini\config\skills\oil-ui-pro\scripts\check_design_md.py DESIGN.md
     ```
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
- 新的安全事实必须有人工确认和原始依据。高风险纠错暂时保持阻断，不要修改保护程序、基线或提交信息来绕过。

### 7.2 隔离候选

三个机构脚本和抓图脚本默认只预览，仍会联网。沿用各脚本声明的采集依赖。需保存时加 `--candidate-dir` 和仓库外全新目录的绝对路径，父目录须已存在。路径不得含父级跳转、符号链接或 Windows junction。使用本人控制、无其他进程写入的目录。示例仅示意命令，实际采集前需确认授权。

```text
python scripts/sync_ciasi.py --limit 1 --candidate-dir D:\Temp\safecar-review-new
```

四个脚本的 `--limit N` 只接受正整数，零和负数均在请求和创建目录前拒绝。省略参数表示不额外限制数量。海外脚本按机构分别应用上限。

`candidate.json` 始终带有 `reviewRequired=true`。查看 `scope` 中对应脚本的机构、规程、年份、来源、指定 ID 和数量限制，以及 `counts` 中的成功、失败、跳过、缺失历史关联数和 `missingAssignments` 详情。成功数按实际采集的报告或图片计，缺失数按车型与报告的历史关联计。主动缩小范围会设置 `limited=true`，范围受限或丢失历史关联时 `incomplete=true`。默认范围仍受现有机构映射、黑名单和增量策略约束。

无法确认分页完整、没有有效评级、选定范围无结果或有采集失败时不生成正常清单。无清单的残留图片视为不完整，脚本不会删除这些文件。其他未完成安全重构的采集脚本（C-NCAP / 海外机构）旧合并算法仍可产生错误，不能直接使用候选中的整份目录。问卷脚本不属于这四个脚本。

**中保研安全同步契约（阶段 1A-PR2，第二轮本地实现待独立复验）**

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

CI 的 Python 命令全部启用隔离、禁写字节码和显式 UTF-8（`-I -B -X utf8`）。现有 `validate-test-build` 作业严格按顺序先以纯标准库执行可信基础版本比较、标准库保护回归和 `scripts/validate_cars.py`，再在仓库外临时目录（`$RUNNER_TEMP/test-venv`）创建隔离虚拟环境，使用 `--no-deps --require-hashes --only-binary=:all:` 按 `scripts/requirements-test.txt` 安装 `beautifulsoup4`、`httpx`、`pillow` 及其传递依赖，并通过 `pip check` 与离线测试套件验收真实 HTML 解析与 WebP 编解码能力。Linux CI 中仅允许 Windows 专属 `test_junction` 跳过，任何第三方依赖缺失、WebP 编解码不可用或非预期跳过均直接失败。哈希锁定仅校验下载产物与 PyPI 元数据的一致性，不代表第三方包代码本身绝对安全；工作流自身修改与跨 PR 信任链风险仍依赖人工审查与平台强制保护。`scripts/requirements-test.txt` 属于策略/测试依赖文件，已纳入 `scripts/backup_catalog.py` 公开允许清单，且不可与正式目录数据同 PR 修改。

下一阶段正式发布前解决合法高风险审批。计划使用可信审核人复核纠错原因、来源、基础及候选 SHA 和差异摘要，绑定当次运行。内容或基础版本变化后重审，并重新执行完整检查。当前未启用 GitHub Environment，也没有放行参数。
