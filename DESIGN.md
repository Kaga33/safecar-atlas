# 车安图鉴（safecar-atlas）设计规范

更新：2026-12-15

## 方向
参照「中保研 C-IASI 碰撞检测报告表 + 瑞士工程参数手册（Swiss Engineering Spec Sheet）」。冷灰工业纸面底色、1px 锐利网格线、高对比度语义评级色块与表格对齐数字；无首屏海报和口号，页头压缩为单行，首屏直接呈现紧凑筛选条与完整车型卡片。

## 品牌资产（不动）
- 站名「车安图鉴」与副标 `SAFECAR ATLAS`，顶栏左上角单行紧凑展示，不与大标题上下堆叠（用户确认）
- 六级碰撞评级体系：`G+`（优秀+）、`G`（优秀）、`A`（良好）、`M`（一般）、`P`（较差）、未测；所有徽章必须同时渲染等级代码字符与色块，严禁仅靠颜色区分（用户确认）
- 数字排版：价格、年份、钢材占比、气囊数量、得分率等数字统一使用等宽表格对齐数字 `tabular-nums`（用户确认）

## 语义角色
所有 CSS 变量定义在 `src/index.css`：
- 表面与线框：`--bg-canvas` 只作全页底色，`--bg-surface` 用于卡片、顶栏与浮层，`--bg-subtle` 用于参数槽与表头，`--border-default` 与 `--border-subtle` 负责 1px 发丝分隔（Agent 推断）
- 文字与强调：`--text-primary`、`--text-secondary`、`--text-muted` 承担三级信息层级；`--accent`（工程蓝）与 `--accent-soft` 只用于激活筛选、对比主按钮、提交纠错入口、详情入口与聚焦环（Agent 推断）
- 评级徽章角色：`--grade-g-plus-bg` 配合 `--grade-g-plus-border` 金框与 `--grade-g-plus-fg` 表示 `G+`，`--grade-g-bg`、`--grade-a-bg`、`--grade-m-bg`、`--grade-p-bg` 与 `--grade-na-bg` 各自配对高对比文字色（用户确认）
- 群内共识色条：`--consensus-benchmark-bar`、`--consensus-reliable-bar`、`--consensus-caution-bar`、`--consensus-warning-bar`、`--consensus-pending-bar` 配合对应 `--consensus-*-bg`、`--consensus-*-fg` 与 `--consensus-*-pill-bg`，仅用左侧 3px 实线或徽章传递群内共识等级（含中性灰「待核验」），严禁使用主观 0–100 打分（用户确认）
- 数据来源印记与警示角色：`--source-official-bg`/`--source-official-fg`（权威实测绿标）、`--source-inferred-bg`/`--source-inferred-fg`（同系配置推演蓝标）、`--source-untested-bg`/`--source-untested-fg`（群友共创·暂无实测紫标）；海外差异警示使用 `--overseas-warn-bar`/`--overseas-warn-bg`/`--overseas-warn-fg`；未测车型占位条使用 `--untested-bar`/`--untested-bg`/`--untested-fg`（用户确认）
- 字体层级：中文使用 `--font-sans` 无衬线黑体栈，数字与代号使用 `--font-mono`；车名 17px Bold、价格 15px Bold、正文与共识提示 14px（行高 1.55）、辅助与标签 12–13px，全站最小字号不低于 12px（Agent 推断）
- 形状与表面：卡片与抽屉圆角 4px，评级徽章、共识徽章与筛选项圆角 2px；普通卡片使用顶缘 3px 识别条加轻投影轮廓，避免网格内多卡边框过重（Agent 推断）
- 图标与实车图融合降级：全站统一使用 1.5px 描边、直角端点的工程几何 SVG 图标；白底左前 45° 官图在工程方格底色上应用 `mix-blend-multiply` 正片叠底透明融合，缺图或加载失败时降级为分车型正交线稿蓝图（用户确认）
- 布局与移动端优先：390×844 单列卡片且无横向溢出，768–1199px 两列，1440×900 三列；移动端输入框 16px 防放大，可点控件点击区至少 44×44px，筛选面板默认收起、底部单一主确认按钮收起与统一左锚线芯片（用户确认）
- 浮层与对比交互：详情抽屉在桌面端右侧滑出（640px）、移动端全屏贴顶展示，支持多机构 Tab 切换、行情线索折叠、微信/浏览器返回键关闭与 URL 参数直达；多车 PK 弹窗 390px 下两列完整不截断、第 3 台车双向横滑指示与 `localStorage` 持久化对比车单（用户确认）
- 动效规范：卡片轮廓过渡 150ms、抽屉与对比栏入场 200ms ease-out，支持 `prefers-reduced-motion` 减弱动效（Agent 推断）

## 可用组件
- `src/config/links.ts`：外链配置常量（`SUBMISSION_FORM_URL` 提交车型/纠错表单入口）
- `src/components/Icons.tsx`：全站统一 1.5px 直角几何 SVG 图标集
- `src/components/GradeBadge.tsx`：六级碰撞语义评级徽章
- `src/components/SafetyMetaBadges.tsx`：群内共识分级徽章、数据来源印记徽章、DLT 动态锁舌徽章、星级格式化与 NCAP 星级语义配色
- `src/components/CarSilhouette.tsx`：白底实车图 `mix-blend-multiply` 融合与无图工程蓝图降级组件（含右上角数据来源印记）
- `src/components/HeaderBar.tsx`：单行顶栏、碰撞评级与来源说明浮层、提交车型/纠错外链入口
- `src/components/FilterBar.tsx`：搜索、排序（默认序/价格/最新核验日期）与多维筛选控制条
- `src/components/CarCard.tsx`：车型主卡片（共识徽章、客观标签、价格核验日期、多机构主成绩/海外警示/未测硬件占位态）
- `src/components/CarDetailDrawer.tsx`：多机构碰撞 Tab 切换、海外国产差异警示、行情线索列表、前/后排约束安全带独立模块与多溯源链接按钮组
- `src/components/HardwareDetails.tsx`：硬件规格、五态配置语义与侧气帘形态分项展示组件
- `src/components/OverseasNotice.tsx`：海外测试成绩国产版差异统一警示组件
- `src/components/FieldEvidenceDetails.tsx`：字段级安全证据与适用年款/市场展示组件
- `src/components/CompareDock.tsx`：底部悬浮已选对比栏（1–3 台）
- `src/components/CompareModal.tsx`：多车横向 PK 对比矩阵弹窗（含群内共识、多机构速览、前/后排安全带对比与优胜项高亮）
- `src/utils/carFilters.ts`：关键词同义词检索、价格格式化、多维过滤、排序、机构优先级与优胜项计算
- `src/utils/hardwareDisplay.ts`：五态硬件未知配置语义解析与侧气帘标配/覆盖形态解耦展示辅助
- `src/utils/crashReportDisplay.ts`：多机构成绩与 Euro NCAP 2023–2025 / 2026 新四维分规程展示辅助
- `src/utils/fieldEvidence.ts`：字段级证据解析与公开文本安全校验辅助
- `src/utils/useDialogFocus.ts`：抽屉与弹窗无障碍焦点陷阱与焦点还原 Hook
- `src/utils/urlState.ts`：URL 直达参数解析、历史栈返回关闭与对比车单持久化

## 样板页面
- `src/App.tsx`：车安图鉴主目录（24 台/页渐进加载与展开全部）、筛选、详情抽屉与多车安全 PK 完整流程样板页面，数据源独立绑定 `src/data/cars.json` 与 `src/types/car.ts`

## 用户取舍
- 2026-12-07：移除 0–100 主观推荐度数字，改用四级群内共识徽章（`安全标杆`/`稳妥推荐`/`慎选低配`/`避坑预警`）+ 客观硬核标签，排序保留默认推荐序、指导价升降序与最新核验日期（用户确认）
- 2026-12-07：区分三类数据来源印记（`权威实测`绿标、`同系配置推演`蓝标、`群友共创 · 暂无实测`紫标），未测车型卡片中部替换为中性灰硬件聚焦态（用户确认）
- 2026-12-07：支持多机构碰撞成绩（`C-IASI`、`C-NCAP`、`IIHS`、`Euro-NCAP`）Tab 切换，海外成绩强制显示「海外版成绩 · 请核对国产版差异」警示条与 `domesticDiffNote`（用户确认）
- 2026-12-07：硬件区与多车 PK 新增前/后排分开的「约束安全带配置」（约束类型、`DLT 动态锁舌` 与备注）（用户确认）
- 2026-12-07：顶栏右侧新增集中外链入口「提交车型 / 纠错」，搜索框屏蔽浏览器原生清除图标仅保留自定义清除按钮且 390px 占位文案不截断（用户确认）
- 2026-12-07：全库批量扩展至四大机构实测，采用 24 台/页渐进分页条（1px 线框、`rounded-[2px]`、`tabular-nums`，无渐变）并将 C-NCAP/Euro-NCAP 星级与 IIHS 奖项徽章纳入统一语义色体系（用户确认）
- 2026-12-07：新增群友核验闸门（`verificationStatus`）与默认推荐序分层权重（群友核验最高）；未核验底表车型强制标中性灰「待核验」并默认折叠进底部【加载更多】控制栏，详情抽屉提供「本车纠错 / 补录（自动带ID）」入口，并支持紧凑证据图网格（点击全屏 Lightbox 放大）与按人分项的贡献者署名（用户确认）
- 2026-12-14：阶段 04 引入五态硬件配置语义（已标配 / 选装或高配 / 确认未配备 / 待核实 / 不适用），避免将历史占位 `0`/`false` 误判为确认未配备或 PK 优胜；Euro NCAP 按规程区分 2023–2025 成绩与 2026 新四维展示，禁止误标旧综合分（用户确认）
- 2026-12-15：侧气帘全系标配（`curtainStandard`）与覆盖形态（`curtainType`）解耦展示，明确区分完整贯穿、全系/高配短气帘、低配减配、无侧气帘与待核实；短气帘绝不显示绿色贯穿标配徽章或挂 `standard-curtain-airbag` 标签（用户确认）

## 不要做
- 禁止使用 0–100 主观推荐度数字打分，统一使用群内共识分级与客观硬核标签（用户确认）
- 禁止在卡片、顶栏或按钮中使用渐变底色、霓虹发光、重毛玻璃层叠与通用 SaaS 宣传首屏（用户确认）
- 禁止隐去测试年份、具体测试配置版本与海外/国内版本差异警示，防止以顶配或海外成绩误导买家（用户确认）
- 禁止在已加框卡片内再套多层带边框子卡片，卡片内部分组仅用留白、背景色块与单条 1px 水平细线（Agent 推断）
- 禁止仅靠颜色传递碰撞等级、数据来源或共识严重度，必须附带文字前缀或代号（Agent 推断）
- 禁止在多车 PK 矩阵中跨不同测试机构（如 C-IASI 与 IIHS）混比碰撞评级并标「优」；仅同一机构内比较才高亮「优」，细分碰撞项目仅限 C-IASI 数据（用户确认）
