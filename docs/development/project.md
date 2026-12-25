# 工程结构与本机命令

[开发指南](../../DEVELOPMENT.md) · [当前交接](../HANDOFF.md)

先按[协作规则](../../AGENTS.md)确认工作树、可改范围和工具选项。启动入口见[使用说明](../../README.md)。

## 1. 技术栈与项目目录架构

- **核心技术栈**：React 19 + TypeScript 5.8（严格模式）+ Vite 6 + Tailwind CSS v4。公开主站为纯静态构建，启用本机工作台时另需回环后端。
- **常用命令（Windows PowerShell 注意使用 `npm.cmd`）**：
  - `npm.cmd run dev`：启动本地 Vite 开发服务
  - `py -3 -I -B -X utf8 scripts/validate_cars.py` 在 Windows 上直接执行全库数据与核验检查，使用与 `npm run validate` 相同的脚本。
  - `npm.cmd run typecheck`：执行 `tsc --noEmit` 类型检查
  - `npm.cmd test` 运行 Vitest，覆盖检索、PK、URL、硬件与碰撞展示、字段证据和工作台前端。各阶段实测数量见[当前交接](../HANDOFF.md)与[历史验收记录](../HANDOFF-ARCHIVE.md)。
  - `npm.cmd run build`：执行 `tsc --noEmit && vite build` 生成 `dist/`。没有正式版本目录时主站构建无需 Python。存在 `src/data/versions.json` 时须按 [7.10](versions.md#710-阶段-07-b5--主站只读加载与整包回退本地实现) 调用隔离的 Python 3 生成版本快照。

Windows 命令遵循 [AGENTS.md](../../AGENTS.md)，在对应工作树根目录使用 `npm.cmd` 和 `py -3 -I -B -X utf8`。各专题以 `python` 开头的示例用于说明其他环境下的参数。隔离模式不会自动加载脚本同目录的模块。对依赖同目录模块的备份、采集及抓图脚本，可在已核对的工作树中显式指定 `scripts` 目录。例如只查看备份帮助时使用以下命令。

```powershell
py -3 -I -B -X utf8 -c "import runpy,sys; sys.path.insert(0,'scripts'); runpy.run_module('backup_catalog',run_name='__main__',alter_sys=True)" --help
```

### 目录与文件职责
| 路径 | 职责说明 |
| --- | --- |
| `src/types/car.ts` | 核心领域模型（`CarModel`、`CrashTestRecord`、`SafetyHardware`、`SafetyProfileV1` 等）与中文枚举字典 |
| `src/data/cars.json` | 唯一车型数据源（当前 `version: "2.0.0"`，默认推荐序见[第 5 节第 1 条](site.md#5-核心前端逻辑与避坑约定)） |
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
| `src/components/CarSilhouette.tsx` | 区分核准插画、普通参考图与通用轮廓，缺图时保留轮廓。选图见[插画清单](../../src/config/illustrations.ts) |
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
| `public/images/cars/` | 主站车型参考图，按公开目录引用打包 WebP。图片来源与许可另行核对 |
| `public/images/evidence/<car-id>/` | 审核通过的群友实拍/白车身证据图（去水印、去 EXIF、转 WebP，详情抽屉缩略图+Lightbox 展示） |
| `scripts/catalog_guard.py` | 阶段 0/03/05 可信版本快照、结构差异比对、高风险阻断与离线 Ed25519 审批验签引擎（纯标准库） |
| `scripts/backup_catalog.py` | 可信提交公开白名单（`allowed()`）、仓外备份归档与隔离恢复演练脚本（纯标准库） |
| `scripts/candidate_output.py` | 机构采集与抓图脚本统一的仓外隔离候选目录输出模块 |
| `scripts/approval_policy.json` | 阶段 03-C 人工审批策略。按[登记与适用范围](approvals.md#当前登记与适用范围)核对当次可信提交，专项权限不得扩用 |
| `scripts/trusted_approvers.pub` | 可信审批公钥清单。通用审批和正式版本签发均无可用公钥 |
| `scripts/trial_contract.py` / `trial_extract.py` / `trial_score.py` | 阶段 06 离线 AI 资料提取契约、试验提取与五项硬门槛盲测评分台（纯标准库） |
| `scripts/ai_extract_pipeline.py` | 阶段 08 仓外离线 AI 提取、按页四态分流、规则降级与 `Stage08CandidateBundleV1` 候选包打包/校验流水线（纯标准库） |
| `scripts/start_local_workbench.py` | 阶段 07 本机回环启动器，支持只读预检、按提交隔离、打开浏览器及 256-bit 一次性随机令牌 |
| `scripts/build_team_direct.py` | 在仓外生成两份限团队原地址的 Windows 直连入口 |
| `scripts/sync_ciasi.py` | C-IASI 中保研只读核对与人工审核候选输出脚本（基于可信 `report_key` 索引，保留全部既有车型与历史报告不变，新增与冲突全入审核队列） |
| `scripts/sync_cncap.py` | C-NCAP 2021/2024 版规程只读核对，记录送测车原始字段与动力疑点 |
| `scripts/sync_overseas.py` | 按映射只读核对 Euro NCAP 与 IIHS 2023–2026 年报告，分车型保留历史归属 |
| `scripts/fetch_car_images.py` | 实车官图增量抓取脚本（有驾主源含品牌全称别名与子车系车款下钻 + 汽车之家透明图备用 + 标题校验 Bing 兜底，支持 `--id` 定向重抓与 `--source` 选源） |
| `scripts/discontinued_blacklist.json` | 国内已停售/品牌退市/换代淘汰旧款黑名单，同步与验收脚本自动跳过 |
| `scripts/import_survey_csv.py` | 腾讯问卷原始导出 CSV 解析、逐条核验、`=Hyperlink` 提取、歧义提醒与只读清理清单脚本（默认仓外收件目录） |
| `scripts/validate_cars.py` | 全库四组硬性验收脚本 |
| `scripts/tests/` | 脚本与保护核心自动化测试集（含标准库回归、离线解析/WebP、03-C 审批、阶段 06/08 与启动器单测） |
| `src/utils/__tests__/` | 前端核心工具与视图单元测试（`carFilters`、`crashReportDisplay`、`fieldEvidence`、`hardwareDisplay`、`safetyViews`、`urlState`） |
| `scripts/requirements-test.txt` | 离线解析与 WebP 回归测试所需的最小第三方依赖锁文件（精确版本 + wheel SHA-256 哈希，供 CI 隔离虚拟环境使用） |
| `.github/workflows/ci.yml` | GitHub Actions 自动校验（可信基础版本比较、标准库保护回归、`validate_cars.py`、隔离虚拟环境 `scripts/tests` 与 `workbench_server/tests` 离线测试、`typecheck`、`test` 与 `build`） |
| `edgeone.json` | EdgeOne Pages 构建命令、输出目录 `dist`、SPA 回退重写与缓存/安全响应头配置 |
