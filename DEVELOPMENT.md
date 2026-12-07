# 车安图鉴（safecar-atlas）开发与数据录入规范

> 本文档面向后续新对话维护代码、迭代视觉与日常向 `src/data/cars.json` 录入/更新车型数据。视觉与交互边界请同步遵守 [DESIGN.md](./DESIGN.md)。

---

## 1. 技术栈与项目目录架构

- **核心技术栈**：React 19 + TypeScript 5.8（严格模式）+ Vite 6 + Tailwind CSS v4（纯静态构建产物，无后端依赖）。
- **常用命令（Windows PowerShell 注意使用 `npm.cmd`）**：
  - `npm.cmd run dev`：启动本地 Vite 开发服务
  - `npm.cmd run typecheck`：执行 `tsc --noEmit` 类型检查
  - `npm.cmd run build`：执行 `tsc --noEmit && vite build` 生成 `dist/`

### 目录与文件职责
| 路径 | 职责说明 |
| --- | --- |
| `src/types/car.ts` | 核心领域模型（`CarModel`、`CrashTestRecord`、`SafetyHardware` 等）与中文枚举字典 |
| `src/data/cars.json` | 唯一车型数据源（当前 `version: "2.0.0"`，数组顺序即默认推荐序） |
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
| `scripts/sync_ciasi.py` | C-IASI 中保研 2020/2023 版规程自动化采集、去重合并与精准报告链接校验脚本 |
| `scripts/sync_cncap.py` | C-NCAP 2021/2024 版规程自动化采集与多机构合并脚本 |
| `scripts/sync_overseas.py` | Euro-NCAP 与 IIHS（2023–2026 年国内在售车型）海外实测采集与国产差异警示合并脚本 |
| `scripts/fetch_car_images.py` | 实车官图增量抓取脚本（有驾主源 + Bing 备用，支持 `--delay-min`/`--delay-max` 与每 15 台检查点回写） |
| `edgeone.json` | EdgeOne Pages 构建命令、输出目录 `dist`、SPA 回退重写与缓存/安全响应头配置 |

---

## 2. `src/types/car.ts` 核心数据结构与枚举速查

### 2.1 `CarModel` 顶层字段
| 字段 | 类型 | 必填 | 说明 |
| --- | --- | --- | --- |
| `id` | `string` | 是 | 全局唯一 ID，用于 URL 直达与对比缓存（推荐 `品牌-车型-年份`，如 `li-auto-l6-2024`） |
| `brand` | `string` | 是 | 品牌中文名（如 `理想`） |
| `model` | `string` | 是 | 展示车名（如 `理想 L6`） |
| `code` | `string` | 是 | 工程卡片左上角短代号（如 `LI-L6-24`） |
| `imageUrl` | `string \| null` | 是 | 实车图路径（如 `"/images/cars/li-auto-l6-2024.webp"`），暂无填 `null` |
| `energyType` | `EnergyType` | 是 | `'ice'`（燃油）\| `'hybrid'`（混动）\| `'ev'`（纯电） |
| `bodyType` | `BodyType` | 是 | `'sedan'`（轿车）\| `'suv'`（SUV）\| `'mpv'`（MPV） |
| `silhouette` | `SilhouetteVariant` | 否 | 蓝图精细轮廓：`'sedan'` \| `'fastback'` \| `'shooting-brake'` \| `'hatchback'` \| `'suv'` \| `'mpv'` |
| `dataSourceType` | `DataSourceType` | 是 | `'official-tested'`（权威实测）\| `'trim-inferred'`（同系配置推演）\| `'community-untested'`（群友共创 · 暂无实测） |
| `dataSourceNote` | `string` | 否 | `trim-inferred` 或 `community-untested` 建议填写，说明推演依据或拆车/白车身资料来源 |
| `verifiedAt` | `string` | 是 | **严格使用 `YYYY-MM-DD` 格式**（如 `"2026-12-07"`），卡片展示为 `2026.12 核验` 并用于「最新核验日期」排序 |
| `price` | `PriceInfo` | 是 | 指导价上下限、参考落地价上下限（万元）、`note` 与可选 `quotes[]` 行情线索 |
| `safetyTags` | `SafetyTagId[]` | 是 | 客观硬核筛选标签数组（见下表） |
| `keywords` | `string[]` | 是 | 搜索别名、英文代号与俗称 |
| `crashTests` | `CrashTestRecord[]` | 是 | 多机构碰撞测试报告数组；**空数组 `[]` 触发未测车型专属卡片与详情态** |
| `hardware` | `SafetyHardware` | 是 | 含 `airbags`、`seatbelts`（`front`/`rear`）、`bodyStructure`、`activeSafety`、`batterySafety`（纯燃油填 `null`） |
| `groupAdvice` | `GroupAdvice` | 是 | 含 `oneLiner`、`consensusLevel`、`recommendedTrim`、`highlights[]`、`pitfalls[]` |
| `referenceLinks` | `ReferenceLink[]` | 是 | 精准溯源链接数组（详情页底部渲染为外链按钮组） |
| `contributors` | `string[]` | 否 | 群友数据共创者署名列表（如 `["@杭州奶爸老林"]`） |

### 2.2 核心枚举合法取值
- **群内共识 `consensusLevel`**：
  - `'benchmark'` → `安全标杆`
  - `'reliable'` → `稳妥推荐`
  - `'caution-low-trim'` → `慎选低配`
  - `'warning'` → `避坑预警`
- **客观硬核标签 `safetyTags`**：
  - `'ciasi-core-all-g'`（中保研全G）、`'ciasi-all-g-plus'`（三项全G+）、`'safety-parity'`（全系安全平权）、`'rear-pretensioner'`（后排预紧安全带）、`'high-strength-steel-80'`（高强钢铝>80%）、`'standard-curtain-airbag'`（标配侧气帘）、`'standard-center-airbag'`（标配中置气囊）、`'standard-aeb'`（全系标配AEB）
- **测试机构 `agency` 与评分制**：
  - `'C-IASI'`：填写 `summary`（四大主项 `SafetyGrade`）及可选 `details`
  - `'C-NCAP'` / `'Euro-NCAP'`：填写 `ncapScores`（`stars` 用 `5` 或 `5.5` 表示 5★+、`overallRate`、`occupantRate`、`childOccupantRate`、`pedestrianRate`、`activeSafetyRate`）
  - `'IIHS'`：填写 `iihsSummary`（`award`: `'TSP+' \| 'TSP' \| 'None'` + 四项核心 `SafetyGrade`）及可选 `details`
  - 注意：`IIHS` 与 `Euro-NCAP` 属于海外机构，**务必填写 `domesticDiffNote`** 说明国产版在轴距、气囊、防撞梁与热成型钢上是否同源
- **碰撞评级 `SafetyGrade`**：`'G+' | 'G' | 'A' | 'M' | 'P' | 'N/A'`
- **约束安全带 `seatbelts.front` / `seatbelts.rear`**：
  - `type`：`'火药双预紧限力' | '电机预紧限力' | '火药预紧限力' | '仅限力式' | '普通锁止式' | '待核实'`
  - `dlt`（DLT 动态锁舌）：`'yes' | 'no' | 'unknown'`
  - `note`：补充说明（例如碰撞前主动预收紧、后排中间位是否简配等）
- **溯源链接类型 `referenceLinks[].type`**：
  - `'ciasi' | 'cncap' | 'iihs' | 'euroncap' | 'teardown' | 'official-spec' | 'other'`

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
  "contributors": ["@贡献者昵称"]
}
```

### 3.1 防幻觉与多机构自动化同步规范
- **收录规程与时间边界**：
  - `C-IASI`：优先收录 `2023版规程` 及 `2020版规程` 已公示成绩的乘用车（跳过皮卡/货车）。
  - `C-NCAP`：优先收录 `2024版规程` 及 `2021版规程` 已公示成绩的乘用车。
  - `IIHS` / `Euro-NCAP`：仅收录 `2023–2026 年` 且国内在售（含国产/进口）的同系车型，**强制填写 `domesticDiffNote`** 提示轴距、气囊与主动安全差异。
- **零幻觉铁律与精修保护**：
  - 严禁填机构首页 URL，所有 `reportUrl` 与 `referenceLinks` 必须为具体车型直达报告页（如 C-IASI `/products/show-<id>.html`、C-NCAP `/evaluation/<id>`、IIHS `/ratings/vehicle/...`、Euro-NCAP `/assessments/...`）。
  - 官网报告未披露的硬件/价格字段必须标记为 `"待核实"` / `"unknown"` / `"未知（待群友补充）"` / `null` / `0`，严禁模型猜测补全；脚本合入既有车型时仅更新对应机构 `crashTests[]` 与 `referenceLinks[]`，完整保留原有精修硬件、行情线索与避坑指南。
- **常用同步命令**（均支持 `--dry-run` 演练与 `--limit N` 冒烟）：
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

1. **存放与命名**：将图片放入 `public/images/cars/`，建议按 `<car-id>.webp`（或 `.png`）命名，在 `cars.json` 中填写 `"/images/cars/<filename>"`（如 `"/images/cars/li-auto-l6-2024.webp"`）。也可使用仓库内置的 `scripts/fetch_car_images.py` 辅助整理为 800px 宽白底 WebP。
2. **画面要求**：统一采用**左前 45° 官图视角**、**纯平白底（`#FFFFFF`）**、车身四周留白充足且无水印与地面深灰渐变阴影。
3. **前端融合与降级机制**：`CarSilhouette.tsx` 在 `.engineering-grid-bg`（`#EDF0F4` 工程方格底色）上对 `<img>` 应用 `mix-blend-multiply`（正片叠底），使纯白背景自动透明融入方格图纸；当 `imageUrl` 为 `null` 或加载失败（`onError`）时，自动无缝降级为对应车身的工程蓝图 SVG 线稿。
4. **自动化抓取脚本（`scripts/fetch_car_images.py`）**：
   - **运行环境**：Python 3.10+，依赖 `httpx` 与 `pillow`（脚本头部已声明 PEP 723 依赖）。
   - **抓取策略**：优先访问有驾搜索页 SSR（`https://www.yoojia.com/search?query=...` 解析 `window.__INITIAL_STATE__.search.aladdin` 中的透明底 45° 车系官图）；若未匹配或下载校验未通过，自动降级至 Bing CN 备用源。
   - **防风控与容错**：复用 `httpx.Client` 会话并预热有驾首页 Cookie，携带桌面浏览器请求头；默认单车间隔 `2.0–4.5s` 随机延时（支持 `--delay-min` / `--delay-max` 调参）；每保存 `15` 台自动阶段性回写 `src/data/cars.json` 检查点；遇 `403`/`429`/`5xx`/网络超时按指数退避最多重试 2 次，单车失败仅跳过并打印原因，不中断整体流程。
   - **图片处理与回写**：过滤动图、竖图、过小图（`< 400×220`）及异常宽高比（非 `1.1–2.6`），通过 `alpha_composite` 铺纯白底 `(255, 255, 255)`、最大宽度 `800px` 等比缩放后存为 `quality=85` 的 `.webp`，并保留外层结构自动回写 `src/data/cars.json`。
   - **常用命令**：
     - `python scripts/fetch_car_images.py`：默认增量抓取（跳过 `imageUrl` 非空且本地 `.webp` 已存在的车型）
     - `python scripts/fetch_car_images.py --limit 3`：仅抓取前 3 台待更新车型（用于冒烟测试）
     - `python scripts/fetch_car_images.py --delay-min 0.8 --delay-max 1.5`：批量补图时自定义随机延时区间
     - `python scripts/fetch_car_images.py --force`：强制重新抓取全部车型官图

---

## 5. 核心前端逻辑与避坑约定

1. **默认排序规则**：`sortBy: 'default'` 按 `src/data/cars.json` 中 `cars` 数组的自然顺序排列，新增主推/重点标杆车型请直接放到数组靠前位置。
2. **多机构主成绩选择优先级**：`getPrimaryCrashTest` 按 `C-IASI → C-NCAP → IIHS → Euro-NCAP` 优先展示，同机构按 `testYear` 降序。
3. **DLT 同义词检索约定**：`matchesQuery` 仅对 `front.dlt === 'yes'` 或 `rear.dlt === 'yes'` 的车型注入 `配备 DLT`，避免“无 DLT”误命中 `DLT` / `动态锁舌` 搜索。
4. **URL 直达与对比持久化**：
   - 详情直达：`?car=<id>`
   - 横向 PK 直达：`?compare=<id1>,<id2>,<id3>`
   - 已选对比车单持久化在 `localStorage`（键名 `safecar_atlas_compare_ids_v1`）。
5. **全局搜索框清除按钮**：`src/index.css` 已禁用 WebKit 原生 `input[type="search"]::-webkit-search-cancel-button`，统一由 `FilterBar.tsx` 渲染单一工程清除按钮。
6. **渐进分页与检索缓存**：`src/App.tsx` 按 `PAGE_SIZE = 24`（1/2/3 列公倍数）渐进加载卡片并在筛选/排序变化时重置窗口；`carFilters.ts` 使用 `WeakMap` 缓存单车搜索文本，保障百台级目录实时检索流畅。
7. **未知价格与未知气囊兼容**：`formatMsrp` 兼容单一指导价与 `0`（展示为 `待补充`，缺价车型不命中预算段且在升降序排序中置底）；`airbags.testedCount <= 0` 时展示 `未知`，避免误触发低配减配红字警示或 PK 优胜标。
8. **NCAP 星级与 IIHS 奖项语义色**：`getNcapStarStyle` 与 IIHS 奖项徽章按评级分色（`5★+`/`TSP+` 深绿金框、`5★`/`TSP` 绿标、`4★` 琥珀黄、`3★` 橙、`1★/2★` 红、`None` 中性灰），严禁写死单一绿色。

---

## 6. 新对话修改与提交前必检清单

1. 若改动涉及界面样式、颜色变量或组件结构，先阅读 [DESIGN.md](./DESIGN.md)，改完运行：
   ```bash
   python C:\Users\Administrator\.gemini\config\skills\oil-ui-pro\scripts\check_design_md.py DESIGN.md
   ```
2. 每次增删或修改 `src/data/cars.json` 或代码后，必须运行构建与类型检查：
   ```bash
   npm.cmd run build
   ```
3. 若新增了实车图或调整了交互组件，启动 `npm.cmd run dev` 在 **桌面端 `1440×900`** 与 **移动端 `390×844`** 实测确认：无横向溢出、白底图正片叠底融合干净、抽屉与 PK 弹窗操作正常。
4. **线上发布与配置校验（EdgeOne Pages）**：
   - 当前生产站点托管在 EdgeOne Pages（国际站 Global 不含中国大陆免备案区），绑定域名 `https://www.safecar.dpdns.org`（DigitalPlat DNS CNAME 接入，已开启强制 HTTPS），并已关联 GitHub `main` 分支——**推送至 `origin/main` 即自动触发云端重新构建上线**。
   - 若修改了 `edgeone.json`，提交前须执行 `edgeone.cmd validate` 确认输出 `none error in configuration file`。
