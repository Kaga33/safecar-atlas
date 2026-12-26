# SafeCar Atlas 当前交接
> **2026-12-26 合入进展**　#108、#117–#123 已按序合入。#120 已清理旧审批文件。#123 经补充兼容修复后通过 PR 校验，合并提交为 `4e8b9fb`。下方原提交号和本地状态仅记录准备时的情况。

## 2026-12-26 P2-PR1：云端团队工作台全类型脱敏变更单直出与轻量本机落盘脚本（本地待审）

基于 `p1-pr3-prune-zero-output`（`8418eab`）在独立本地分支 `p2-pr1-team-patch-direct` 完成，未推送、未部署；按 Q6=6a 平滑方案**完整保留本机工作台 `workbench_server/`**，零触碰 `src/data/`、`public/images/`、`scripts/approval_policy.json` 与 `scripts/trusted_approvers.pub`。

- **云端团队工作台直出升级与零 UUID 泄露（B3）**：放宽 `src/workbench/teamTransfer.ts` 与 `src/workbench/components/TeamDesk.tsx` 的导出限制，站长可对所有在售已采纳类型导出统一脱敏 `SafeCarTeamReviewV1` JSON 变更单（剥离审核人、意见、标题、依据与图片元数据，保持站长鉴权与非本人投稿限制）；新车型导出改用与申请 UUID 完全无关的固定占位 `target: "new-car-proposal"`（内部 UUID 关联仅留服务端 `teamWorker.ts`）。
- **本机落盘与公开目录（B3–B6）**　`scripts/apply_team_patch.py` 上限读取 65,537 字节，超出 64 KiB 即拒绝。新车公开代号取 `--code` 或公开 ID，来源标记为 `community-submission`。修订及报告修正按原记录核验在售资格。配置页仅允许规定域名和路径，广汽丰田编号仅允许 ASCII 数字。完整气帘要求明确标配依据，标签仅在冲突时可移除。各报告按机构和规程限制可更正项。既有车的硬件未核实值可供人工核对，不得直接覆盖正式数值或布尔值。Python 与团队工作台共享 44 条校验向量。
- **并发与回滚（B6）**　仓库级补丁锁覆盖读取至复核和回滚。正向写入与回滚均先同步同目录临时文件，再复核路径与目标字节后立即原子替换。11 项补丁测试通过，包括两个进程竞争、同步时外部修改、路径变化和同步失败。操作时仍应避免使用外部编辑器并行改动目录。
- **团队恢复审计补强（I7）**：`scripts/check_team_recovery.py` 补充两项稳定 Worker 限制检查（编辑互审禁止修改 `groupAdvice.oneLiner` 等超范围字段、接收及退回/拒绝/归档审核意见不可为空），并在 `scripts/tests/test_team_recovery.py` 补齐内存数据库单测。

## 2026-12-25 P1-PR3：止损移除零产出子系统（07-B 跨云演练与阶段 06/08 离线 AI 流水线，本地待审）

基于 `p1-pr2-shared-rules-ssot`（`2235e30`）在独立本地分支 `p1-pr3-prune-zero-output` 完成，未推送、未部署；`src/data/`、`public/images/`、`scripts/approval_policy.json` 与 `scripts/trusted_approvers.pub` 零改动。

- **Q4=4a（移除 07-B 跨云演练与冗余门禁，保留主站能力）**：删除 `workbench_server/version_release.py` 及 `workbench_server/tests/test_version_release.py`，移除 `scripts/version_catalog.py`、`scripts/catalog_guard.py`、`workbench_server/service.py` 与 `.github/workflows/ci.yml` 中仅用于跨云演练/专用门禁的残留代码，将 `docs/development/release.md` 7.12–7.19 精简为[常规版本快照发布指南](development/release.md)；**完整保留前端 `VersionBrowser` 与 `versions.json` 静态加载器**以及 `VERSION_*` 护栏。
- **Q5=5a（彻底移除阶段 06/08 离线 AI 提取流水线）**：删除 `scripts/trial_contract.py`、`scripts/trial_extract.py`、`scripts/trial_score.py`、`scripts/ai_extract_pipeline.py`、`workbench_server/ai_candidates.py`、`src/workbench/components/AiCandidatePanel.tsx` 及全部对应测试文件；清理 `workbench_server/{db,http_server,service,version_exchange}.py` 与 `src/workbench/{WorkbenchApp,api,types}` 中的 AI 候选接口/路由/状态，同步更新 `AGENTS.md`（明确普通车型草稿仅手动保存、国内版本申请草稿仅首次手动保存建档后于本机草稿库启用防丢自动保存且绝不自动送审的边界）、`DEVELOPMENT.md`、`src/workbench/components/VersionPanel.tsx` 与相关专题文档。

## 2026-12-26 P1-PR2：跨端规则单一事实来源与 `safetyProfile` 冻结去重（本地待审）

基于 `p1-pr1-ci-test-cleanup`（`42bd105`）在独立本地分支 `p1-pr2-shared-rules-ssot` 完成，未推送、未部署；`src/data/`、`public/images/`、`scripts/approval_policy.json` 与 `scripts/trusted_approvers.pub` 零改动。

- **共享规则**　官方报告、来源和公开文本规则集中在 `scripts/shared_rules.json` 与 `scripts/shared_rules.py`。公开文本仅在检查时进行 NFKC 归一化并统一大小写，保留原文。正则不依赖后顾断言，拦截 `accessToken`、`clientSecret` 等复合敏感字段。Python 和 TypeScript 各 12 项专项测试及类型检查通过，共用文本向量覆盖 58 例，包括用户目录和带盘符的正斜杠路径。
- **#123 过渡兼容**　首次 CI 中阶段 06/08 的调用方缺少共享校验函数。修复提交 `1b92ee8` 补齐七个入口，纯净克隆的 410 项脚本测试通过。P1-PR3 随旧调用方一起清理这些临时入口，底层规则仍由 `shared_rules.py` 维护。
- **`safetyProfile` 冻结观察与隔离兼容**：按 Q4=4a 保留前端类型定义、只读解析展示与 `PROFILE_PROTECTED_CHANGE` 硬红线，严格阻断包括待核验车型新增在内的任何 `safetyProfile` 写入（不再留纯待审定位信息例外），去除 `catalog_guard.py` 与 `validate_cars.py` 双份手写校验，并在 `catalog.md` / `protection.md` 同步冻结口径；适配 `.github/workflows/ci.yml`（过渡期兼容旧基线）、`workbench_server/rules_engine.py` 与 `scripts/backup_catalog.py` 白名单。

## 2026-12-25 P1-PR1：CI 瘦身与历史 161 车排序哈希解绑（本地待审）

基于 `docs/illustration-spec`（`787b9a5`）在独立本地分支 `p1-pr1-ci-test-cleanup` 完成，未推送、未部署；`src/data/`、`public/images/`、`scripts/approval_policy.json` 与 `scripts/trusted_approvers.pub` 零改动。

- **CI 合并重复测试**：`.github/workflows/ci.yml` 移除与隔离 venv 重复的独立 stdlib `scripts/tests` 步骤，统一在 `$RUNNER_TEMP/test-venv` 中单次执行全量 `scripts/tests` 与 `workbench_server/tests`（并在 `test_catalog_guard.py` 增加防复发断言）。
- **测试解绑历史快照**：`scripts/tests/test_validate_cars.py` 移除写死前 161 台车 ID 排序 SHA-256 的刚性断言，改为 ID 唯一性、计数守恒与四组校验零报错等结构不变量检查，同步更新 `docs/development/protection.md`。

## 2026-12-25 公开沉淀银灰车型插画规范与提示词模板（本地待审）

基于 `p0-pr2-guard-simplify`（`d8d484d`）在独立本地分支 `docs/illustration-spec` 完成纯文档补充，未推送、未部署；`src/data/`、`public/images/` 及任何第三方图片/离线工具包均零入库、零改动。

- **新增专题文档**：[docs/development/illustrations.md](development/illustrations.md) 整理银灰工程图鉴插画的核心视觉口径（3:2 横幅纯白纸面、左前 45° 车头朝左、车宽 80%–86%、石墨排线、深灰透光玻璃、车底软影、全车无标无字无背景）、审校流程、五套标准提示词模板（01 Flow 直接绘制 / 02 交给 agent 全流程 / 03 另开对话盲认 / 04 对照目标图复审 / 05 局部修正）以及 `600×400` WebP 与 `src/config/illustrations.ts` 上架衔接；第三方参考图、原件、试稿及离线 HTML 工具包继续留在仓外。
- **自动发现路由**：在 [DEVELOPMENT.md](../DEVELOPMENT.md#任务索引) 新增「制作、重绘、编写提示词或审校车型插画」路由，并在 [DESIGN.md](../DESIGN.md) 与 [docs/development/catalog.md](development/catalog.md#4-车型参考图与证据图) 补齐交叉引用；新文档自动命中 P0-PR1 放宽后的 `docs/development/[a-z0-9-]+\.md` 备份白名单正则，无需修改 `scripts/backup_catalog.py`。

## 2026-12-26 P0-PR2：方案 A 高风险护栏重构、死代码清理与 CI 减负（本地待审）

基于 `p0-pr1-docs-allowlist`（`1444c1a`）在独立本地分支 `p0-pr2-guard-simplify` 完成，未推送、未部署；严格遵守过渡期隔离规则，**零触碰** `src/data/`、`public/images/`、`scripts/approval_policy.json` 与 `scripts/trusted_approvers.pub`。

- **高风险护栏重构（方案 A）**：`scripts/catalog_guard.py` 清理 5 个已失效一次性硬编码 scope（`D19_TRIM`、`CONFIG_20261219`、`CAMRY_20261220`、`RAV4_PHOTO`、`SYLPHY_SPEC`）以及全套离线 Ed25519 签验 / `CATALOG_APPROVAL_BUNDLE` 传输链路；保留完整的高风险 diff 检测，显式区分为**硬红线（`HARD_REDLINE_CODES`，始终阻断）**与**人工复核项（`MANUAL_REVIEW_CODES`，默认阻断，经站长核对 `--summary-file` 生成的 GitHub Actions Job Summary 前后对照表后，确认无未解决的 `changes_requested` 后在最新提交上添加 PR 标签 `maintainer-approved-high-risk` 放行）**。Job Summary 按「硬红线 → 人工复核 → 常规变更」优先展示，超过 80 行时按类别分别统计未展开项（严禁将人工复核或硬红线误标为常规差异），并对长字段截断提供提示及 `--json` 全量核对指引。
- **单站长 PR 标签最新提交绑定校验**：`.github/workflows/ci.yml` 以只读 `GITHUB_TOKEN`（`contents: read`、`issues: read`、`pull-requests: read`）在 `pull_request` 上核对：① `maintainer-approved-high-risk` 标签存在且最新 `labeled` 事件由具备仓库 `admin` 或 `maintain` 权限的账号触发（受限 Fork PR 返回 403 时仅允许个人仓库所有者账号本身兜底）；② `synchronize` 一律失效并阻断，且最新 `labeled` 必须发生在当前 `head.sha` 进入时间线之后、其后无任何 `committed`/`head_ref_force_pushed`/`base_ref_changed`/`base_ref_force_pushed`/`reopened`/`unlabeled` 变更事件（若打标后推送新提交须复核后移除并重打标签）。
- **单站长复核**　无需自审 `APPROVED`。审查提交、编辑与撤销均触发重新检查。逐页核对每位审查人的有效决定，未解决的 `changes_requested` 或无法读取审查记录时，标签不能放行人工复核项。
- **合并 P0-PR2 前必须核验的 GitHub 分支保护清单**：① `main` 禁止直推（所有变更必须走 PR）；② 强制要求 CI 检查 `validate-test-build` 通过（建议开启要求同步最新主线）；③ 管理员同样受分支保护约束（禁止 `--admin` 绕过与自动合并）；④ 禁止对 `main` 强推或删除分支。详见 [docs/development/approvals.md](development/approvals.md)。
- **本地验证**　护栏测试 72 项与文档测试 3 项通过。审查状态及标签以合成 API 响应验证，GitHub 实际分支保护和远端 CI 仍需合入前核实。
- **清理离线审批辅助与测试**：移除 `review_verified_corrections.py`、`preview_car_verification.py`、`review_car_verification.py` 及其 5 个离线签验测试文件，精简 `test_catalog_guard.py` 中已废弃的离线签验用例并补齐方案 A 分级门禁、标签提交绑定离线单测与 >80 条人工复核项 Job Summary 回归测试；`workbench_server/rules_engine.py` 解除对 `scripts/approval_policy.json` 的强依赖。
- **CI 门禁减负**：`.github/workflows/ci.yml` 移除 `CATALOG_APPROVAL_BUNDLE` Secret 与历史一次性 bootstrap 分支，允许数据 PR 同步包含 `docs/HANDOFF.md`，并在 `pull_request` 监听 `labeled`/`unlabeled` 事件以支持标签放行；取消刚性 `SCRIPTS_MIN_TESTS` / 子套件精确条数下限（保留全绿、非空、无非预期跳过）。同步更新 `docs/development/approvals.md`、`protection.md`、`AGENTS.md` 与 `DEVELOPMENT.md`。
- **P0-PR3 清理范围**　移除已停用的审批策略和公钥，删除 `scripts/backup_catalog.py` 白名单条目、`workbench_server/tests/fixtures.py` 的合成仓库复制项，以及 `scripts/tests/test_catalog_guard.py` 中仅适用于旧文件的断言和归档测试。两级护栏与工作台保留。
- **P0-PR3 本地验证**　护栏 71 项、工作台后端 215 项、文档 3 项和车型四组校验通过。两条已有指导价提醒保留。按提交运行的备份与隔离恢复结果见本次 PR。
- **发布边界**　站长已确认主线保护生效、仓库无旧审批 Secret。复核标签已创建。本轮未修改分支保护和 Secret，未验证线上部署。后续依次接插画规范、P1 与 P2，正式车型和图片保持不变。

## 2026-12-25 P0-PR1：文档归档规则、备份白名单与本机命令减负（本地待审）

基于本地分支 `codex/audit-site-20261225`（`5ae5a38`，其父提交为 PR #108 `1bee46a`）在独立分支 `p0-pr1-docs-allowlist` 完成本地准备，未推送、未部署、未改动 `src/data/`、`public/images/`、审批策略或 `.github/workflows/ci.yml`。

- **备份白名单放宽**：`scripts/backup_catalog.py` 移除 `PUBLIC_FILES` 中逐篇硬编码的 10 个 `docs/development/*.md` 条目，改由安全正则 `docs/development/[a-z0-9-]+\.md` 统一放行，继续拦截子目录、大写后缀、备份后缀与根目录未登记 `.md`。
- **文档规则与测试减负**：`scripts/tests/test_documentation.py` 移除对 `HANDOFF-ARCHIVE.md` / `DEVELOPMENT-ARCHIVE.md` 的逐字节 SHA-256 锁死测试，保留团队恢复表同步校验并升级专题白名单与核心文档相对链接校验；`AGENTS.md` 明确历史追溯以 Git 提交为准，允许数据 PR 同步更新 `docs/HANDOFF.md`（配套 CI 规则随 P0-PR2 落地），并将 Windows 本机日常 Python 命令由 `py -3 -I -B -X utf8` 放宽为 `py -3 -B -X utf8`（同步更新 `DEVELOPMENT.md` 与 `project.md` / `protection.md` / `catalog.md`）。
- **待合入顺序**：PR #108（`1bee46a`）→ `codex/audit-site-20261225`（`5ae5a38`）→ 本分支 `p0-pr1-docs-allowlist` → 随后推进 P0-PR2（审批机制去离线私钥化、清理 5 个一次性历史 scope、放宽 CI 路径与测试条数门槛）。

## 2026-12-25 主站安全响应头与首屏容错整理（本地待审）

基于 [PR #108](https://github.com/Kaga33/safecar-atlas/pull/108)（`1bee46a`）在本地分支 `codex/audit-site-20261225` 整理完成，未推送、未部署、未改动 `src/data/`、`public/images/`、审批策略或 CI。

- **主站安全与首屏**：`edgeone.json`、`vercel.json`、`public/_headers` 统一补全全路径安全响应头（`X-Content-Type-Options: nosniff`、`X-Frame-Options: DENY`、`Referrer-Policy`、`Content-Security-Policy`），`edgeone.json` 安装命令改用 `npm ci`；`src/config/publicCatalog.ts` 为公开生产包注入首屏内联脚本与样式的 SHA-256 CSP；`index.html` 在样式表加载失败或空白时立即显示重试提示；新增 `src/utils/__tests__/publicSecurity.test.ts`。
- **工具与工作台**：`package.json` 的 `validate` 脚本适配 Windows/POSIX 跨平台运行；`workbench_server/_image_worker.py` 脱敏未预期异常文案；`src/workbench/WorkbenchApp.tsx` 在存在未保存输入时对主动切换账号或退出增加确认提示，并补齐前后端单测。
- **待合入顺序**：先由负责人在 GitHub 确认并合入 PR #108（`1bee46a`），再审阅推送本分支并在主站部署后复核响应头、缓存与移动端首屏加载。以下保留 `1bee46a` 原交接基线。

更新于 2026-12-25。接手先读[协作规则](../AGENTS.md)，核对当前工作树、主线和本次授权，再按[任务索引](../DEVELOPMENT.md#任务索引)查阅。早期工作树可能仍停在文档拆分前。下列记录不授予后续发布权限。

## 当前基线和发布顺序

- [#116](https://github.com/Kaga33/safecar-atlas/pull/116) 已合入主线 [0bf0375](https://github.com/Kaga33/safecar-atlas/commit/0bf03759f0f91939935fb6f3cd17360ede294abb)。本次回读[官网](https://www.safecar.dpdns.org/)车型包，与该提交公开子集的内容、顺序一致。原档 165 份，公开 155 款，整车已核验 15 款，待核验 140 款，公开报告关联 226 条。网站更新 12 月 24 日，车型数据更新 12 月 25 日。
- [#108](https://github.com/Kaga33/safecar-atlas/pull/108) 已在本地对齐到上述基线。保留插画、荣放和轩逸三批发布记录，合并前的两份[并行交接](HANDOFF-ARCHIVE.md#2026-12-25-工程对齐前的两份交接)已归档。提交复核和合入后的主站验收分开记录。
- <a name="车型插画本地录入"></a>[#109](https://github.com/Kaga33/safecar-atlas/pull/109) 新增 153 张插画，[#110](https://github.com/Kaga33/safecar-atlas/pull/110) 将它们与先前两张核准稿一起启用。本地核对 155 个公开编号和文件摘要，当前另有 55 张资料图。插画仅供辨认车型，不用于证明安全配置。见[逐款核准规则](development/catalog.md#4-车型参考图与证据图)。

## 本次提交复核

- 工作台保护编辑中的附件与审核意见，拒绝在残留旧附件或导出包时直接创建空库。导出状态不明时先核对原单、审计与台账。团队副本按[十张持久表](development/team.md#协作列表与恢复演练)核对。另补全问卷指定编号预览和归档白名单检查。
- 路径检查不再依赖 Python 3.15 移除的方法。Windows 无创建符号链接权限时模拟该项文件属性，另测真实目录联接，保留 Linux 符号链接用例。未降低 CI 下限。
- 对照 `0bf0375` 核对，车型、图片、审批登记、公钥与 CI 均未改动。官网随主线自动构建，后续须核对实际生产响应与构建摘要。团队服务不随本次发布更新。

## 本地联测

整合提交 `f39da4a` 在 Windows Python 3.14.2 通过 509 项脚本测试、223 项后端测试、507 项前端测试、类型检查、四组车型校验、目录比较及主站、本机、团队、手机入口四套构建。保留两条指导价提醒与构建体积提示。随后独立复核发现两份一致的副本也可能包含不成立的审核记录。已补上账号代次上限、送审说明、报告编号绑定和问卷范围检查。团队恢复测试 36 项全过，另有第三、第四次迁移合成记录的 48 次交叉核对。未在本机实跑 Python 3.15。

## 新工作区复测

按提交隔离的只读启动自检已通过。运行库绑定完整提交号，旧稿和附件留在原基线，禁止为更新代码直接改绑。换版本先运行 `py -3 -I -B -X utf8 scripts/start_local_workbench.py --per-commit --check`，参见[中断恢复](development/workbench.md#本机写入与中断恢复)。此前联测、演练与线上实测的区别见[原交接](HANDOFF-ARCHIVE.md#轩逸配置表发布后)。

## 第 14 代轩逸配置表

[#114](https://github.com/Kaga33/safecar-atlas/pull/114)、[#115](https://github.com/Kaga33/safecar-atlas/pull/115) 和 [#116](https://github.com/Kaga33/safecar-atlas/pull/116) 仅为[第 14 代轩逸](https://www.safecar.dpdns.org/?car=nissan-sylphy-2024)追加[东风日产 1.6L CVT 配置表](https://www.dongfeng-nissan.com.cn/car/sylphy-14th/detail)。未据此推断气帘长度、预紧级数或材料强度。上次发布的[主线检查](https://github.com/Kaga33/safecar-atlas/actions/runs/51642192448)及官网验收见[归档](HANDOFF-ARCHIVE.md#轩逸配置表发布后)。

## 车型资料待人工复核

- [第六代荣放](https://www.safecar.dpdns.org/?car=toyota-rav4-gen6-20) 按 [#107](https://github.com/Kaga33/safecar-atlas/pull/107) 仅核验国内 2.0L 汽油豪华版、四驱豪华版，保持无评级。后排预紧仅指左右外侧，中座和动态锁舌未知，保留海外混动报告。[#113](https://github.com/Kaga33/safecar-atlas/pull/113) 已追加第五张图，展车参数牌未注明年款。保留 [#100](https://github.com/Kaga33/safecar-atlas/pull/100) 和[凯美瑞三项](https://github.com/Kaga33/safecar-atlas/pull/97)已发内容，避免重复收录。
- 以档案 `msrpMin` 排查，正数且不超过 15 万元共 24 款，待核验 14 款。超过 15 万元至 20 万元共 30 款，待核验 27 款。另有 3 款价格未知。上述 41 款待核验档案中有 33 款注明送测车价格，不能当作全系起价。核对具体年款、动力和配置后再判断低配差异。
- 卡罗拉 L 只核对已取得的 1.8L 双擎三列，机构与中座待补。速腾 S、速腾 L 分开核对各配置的前排限力和后排外侧预紧、限力。L 须先确认舒享时尚版适用年款。见[原始核对范围](HANDOFF-ARCHIVE.md#轩逸配置表发布后)。
- 7 份问卷 27 张原件与 18 份编辑上传分开处理。上次核对编辑上传中已有 4 份公开，其余 14 份仍须按授权和稿件状态处理。逐项确认使用依据、出处与提供者，署名意愿不能代替图片授权。不要清理原件。

## 未结事项与授权

- 正式团队服务上次交接为第 16 版，沿用原协作目录与手机入口。真实成员登录、互审、实体手机、问卷去重、署名与回执仍需验收。换目录将影响旧稿。操作前另获许可，核对在编、待审稿及未结上传，做好停写、独立加密备份和隔离恢复。采纳与官网收录逐项核对。
- 高风险数据复核自 P0-PR2 起按[方案 A 分级护栏](development/approvals.md)执行，硬红线始终阻断，人工复核项由站长核对 Job Summary 与原始依据，在最新提交上添加 `maintainer-approved-high-risk` 标签。无需自审 `APPROVED`，若仍有未解决的 `changes_requested` 审查意见则禁止放行。正式版本签发仍关闭，`data-rollback` 冻结。此次未获授权变更车型、发布团队服务、迁移数据库、推送远端或更改平台权限。
