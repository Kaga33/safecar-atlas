# SafeCar Atlas 阶段交接

更新于 2026-12-15。先读 [AGENTS.md](../AGENTS.md)，工程细则与数据保护见 [DEVELOPMENT.md](../DEVELOPMENT.md)，主站 UI 规范见 [DESIGN.md](../DESIGN.md)。本文件面向任意接手模型（Codex / Claude / Antigravity / Gemini / ChatGPT）与人工维护者。

## 2026-12-15 当前状态（PR #21 合入后阶段收口，暂告一段落）

**`main` 基线为 `72f6d72752412c84c3b41a5c91232207a477f11d`。** PR #6–#21 已全部合入 `main` 且云端 PR CI 均通过。当前工作流已补齐「阶段 04 未知值展示 + 阶段 05 字段证据底座 + 阶段 06 离线评测台 + 阶段 07 本机回环一键工作台（全中文）+ 阶段 08 离线 AI 提取与并排人工采纳 + 阶段 09 本地/CI 门禁加固」的完整纯代码底座。

**03-C 正式审批仍关闭，`data-rollback` 继续冻结。** `scripts/approval_policy.json` 中 `approvers` 为 `{}`，`scripts/trusted_approvers.pub` 有效公钥为 0 条。高风险正式数据变更保持 fail-closed 阻断。

### 阶段 00–09 路线图

| 阶段 | 当前状态 | 下一步与前置条件 |
| --- | --- | --- |
| 00–02 | 已完成（含 W3 纠错导入与仓外收件目录隔离） | 继续隔离候选与正式数据，逐项人工复核 |
| 03 | 审批代码与离线边界测试已合入（PR #4、#6）；03-C 保持关闭 | 双离线存储介质备份与恢复演练、远端 `SEC-03` 验证、2 文件公钥注册与工作流信任边界加固均待独立授权 |
| 04 | W4 方案 A 已合入（PR #10）；PR #20 补齐侧气帘标配与形态解耦展示 | 后续展示继续保留五态未知配置、Euro NCAP 分规程与海外差异提示 |
| 05 | 方案 A 纯代码底座已合入（PR #11，`safetyProfile?: SafetyProfileV1`） | 首批 1–3 台已核验车型字段级补证另开独立纯数据 PR 试点 |
| 06 | 离线试验与评测台已合入（PR #12）；PR #16 修复四端公开文本斜杠校验，核心契约已支撑阶段 08 | 如需正式沉淀盲测结论，可用 5 份真实公开原件另行跑通 `trial_score.py` |
| 07 | 本机回环工作台已完整收口（PR #8 MVP + PR #18 AI 面板 + PR #19 一键启动与一次性令牌 + PR #20 侧气帘冲突 + PR #21 全中文与数值假差异修复） | 开展本机真机闭环试跑与首批待核验车型入库；线上托管版与多账号 OAuth 鉴权按负责人决定暂缓 |
| 08 | 离线 AI 提取流水线（PR #17）与工作台并排人工采纳面板（PR #18）均已合入 `main` | 保持零外网/零 Key 优先、只读人工逐条采纳；可用真实公开原件仓外试跑闭环 |
| 09 | P2-1/2/3 已合入（PR #14、#15），CI 测试下限已随 PR #16–#21 演进至 `310 / 83` | 剩余远端 `main push` CI / EdgeOne 生产站目检、GitHub `main` Ruleset 复核及 03-C 启用前置项待负责人核验 |

### PR #6–#21 合并记录

| PR | 合并提交 | 主题与核心成果 |
| --- | --- | --- |
| #6 · W2 | `633b3a3` | `scripts/tests/test_catalog_guard.py` 新增 8 项审批边界与清单摘要常驻单测，另重命名 1 项，未启用 03-C。 |
| #7 · W3 | `328a03b` | `scripts/import_survey_csv.py` 防止贡献者纠错导入时误合并、停用自动删除改为只读清理清单，配套 36 项单测，修复 Linux `O_NOFOLLOW`/`ELOOP` 兼容。 |
| #8 · 阶段 07 | `a88f706` | 本地工作台 MVP（`workbench_server/`、`src/workbench/`）默认关闭，不持有上游仓库写凭据，合入时含 39 项后端端到端测试。 |
| #9 · W5 | `a8a6a80` | 首轮 W5 交接页更新，原文完整保留在下方历史区。 |
| #10 · 阶段 04 | `8480d42` | 仅改 17 个 `src/` 前端文件。硬件配置区分已标配/选装或高配/确认未配备/待核实/不适用五态；Euro NCAP 分规程展示 2023–2025 与 2026 新四维，补全海外差异提示并防 PK 误判。 |
| #11 · 阶段 05 | `ca7adac` | 引入字段级证据与车型版本体系（`CarModel.safetyProfile?: SafetyProfileV1`）；`validate_cars.py` 加严单文件校验，`catalog_guard.py` 新增独立阻断 `PROFILE_PROTECTED_CHANGE`（不纳入 03-C 白名单）。 |
| #12 · 阶段 06 | `271e98d` | 离线 AI 资料提取试验与评测台（`trial_contract.py`、`trial_extract.py`、`trial_score.py` 及单测），纯标准库、默认断网零费用、五项硬门槛 Go/No-Go 评定。 |
| #13 · 交接 | `bf88155` | 纯文档更新 `docs/HANDOFF.md`，同步 PR #12 合入后的基线与路线图。 |
| #14 · 阶段 09 | `affa763` | P2-1 将问卷收件目录、附件、状态和锁默认移至仓外 `../.safecar-atlas-survey-inbox/`（拒绝仓内路径）；P2-2 收窄 `SafetyClaimResult` 的 TypeScript 类型，移除 `availability` 的 `na` 取值。 |
| #15 · 阶段 09 | `9538cf9` | P2-3 在 CI 隔离虚拟环境接入 `workbench_server/tests`（初始下限 42），并将 `scripts/tests` 下限从 158 提至 245。 |
| #16 · 校验修复 | `4b5eed5` | 在 `catalog_guard.py`、`validate_cars.py`、`trial_contract.py`、`fieldEvidence.ts` 四端同步放行公开文本中间合法的带空格斜杠（如 `A / B`），仍严格拦截路径前缀 `/foo`、`../`、`~/` 与盘符。 |
| #17 · 阶段 08 | `b27faf7` | 新增纯标准库仓外离线 AI 提取流水线 `scripts/ai_extract_pipeline.py`（`prepare`/`run`/`pack`/`validate-bundle`、按页四态分流、单题无状态隔离、默认零外网 `replay`/`manual` 优先、配额熔断、`Stage08CandidateBundleV1` 脱敏只读候选包 ≤1 MiB / ≤200 条）与专项单测。 |
| #18 · 阶段 08 | `23be7d7` | 新增工作台 AI 候选导入与并排人工采纳面板：`workbench_server/ai_candidates.py`（零信任二次调用 `validate_stage08_bundle`、只读独立表、100% 离线零 API Key、绝不进入导出包）与默认折叠 `AiCandidatePanel.tsx`（仅 `ready` 且无 `ruleFlags` 允许一键填入 `draftCar` 标为未保存，高敏只读字段禁用自动回填）。 |
| #19 · 阶段 07 | `e6e0934` | 新增本机回环一键启动器 `scripts/start_local_workbench.py`（`--check` 只读预检、仓外 `.safecar-atlas-workbench-runtime`、HEAD 漂移只读拦截、同时拉起 `127.0.0.1:8787` 与 `5173`）与 `--local-token-mode` 256-bit 一次性随机令牌登录（60 秒 5 次 429 限流、首登即作废、导出标 `local_token_account_separation` 与 `realIdentityTwoPersonVerified=false`）。 |
| #20 · 侧气帘解耦 | `5059f52` | 解耦 `curtainStandard`（是否全系标配）与 `curtainType`（覆盖形态），允许全系标配短气帘（`curtainStandard: true` + `curtainType: "short"`），同时保持短气帘禁止挂 `standard-curtain-airbag` 红线，并统一校验、展示、筛选与工作台冲突提醒。 |
| #21 · 工作台收口 | `72f6d72` | 工作台全面大白话中文化（`src/workbench/zhLabels.ts` 集中映射、严格枚举白名单防误译自由文本、`before` 侧防串读、确定性 UTC+8 北京时间、技术哈希 `<details>` 折叠）；修复 `catalog_guard.py` 与 `rules_engine.py` 对 `75.0` vs `75` 的假差异 Bug（有限非布尔数值等价，严格排除 `bool`）；CI 下限同步提至 `310 / 83`。 |

### 正式数据、测试基线与 3 分钟上手命令

- **正式数据基线（`src/data/cars.json`）**：`v2.0.0`（`updatedAt: "2026-12-08"`），共 **161 台车**（14 已核验 / 147 待核验），**236 条碰撞报告关联**（C-IASI 95 / C-NCAP 80 / Euro-NCAP 34 / IIHS 27），**248 条参考链接**，**35 台停售黑名单**，**211 张正式图片**（161 车型图 + 50 证据图）。自 PR #4（`5802ddc`）以来零业务改动；规范化 JSON SHA-256 为 `0234d3ff7ea1e957d54bc013681f7a6d76f4ef12e17898ce82b1e25f32b6a0d6`。
- **现行测试与 CI 基线（共 503 项，0 跳过）**：
  - `scripts/tests`：**310 项**（CI 下限 `SCRIPTS_MIN_TESTS: '310'`，Linux 仅允许跳过 Windows 专属 `test_junction`）；
  - `workbench_server/tests`：**83 项**（CI 下限 `>= 83`，在隔离 venv 中独立运行且 0 跳过）；
  - 前端 Vitest：**110 项**（7 个测试文件：`carFilters`、`crashReportDisplay`、`fieldEvidence`、`hardwareDisplay`、`safetyViews`、`urlState`、`workbench`）。
- **新模型 3 分钟上手最小命令集（Windows PowerShell）**：
  ```powershell
  git status --short --branch
  git log -n 5 --oneline
  py -3 -I -B -X utf8 scripts/validate_cars.py
  py -3 -I -B -X utf8 scripts/catalog_guard.py verify HEAD
  py -3 -I -B -X utf8 scripts/catalog_guard.py compare HEAD
  npm.cmd run typecheck
  npm.cmd test
  ```
  本机启动只读/审核工作台预检：`py -3 -B scripts/start_local_workbench.py --check`。

### 暂告一段落后的后续待办（Next Steps / Roadmap）

#### A. 近期可立即实操项（Ready Now）

1. **本机工作台真机试跑与首批待核验车型推进**：运行 `py -3 -B scripts/start_local_workbench.py --check` 与启动器，在浏览器实测 `local_contributor` 起草/证据上传 → 重启换一次性令牌登录 `local_maintainer` 复核大白话 diff 与折叠技术详情 → 导出仓外候选包；推进首批 1–3 台待核验车型（从 147 台中选取）以独立**纯数据 PR** 合入。
2. **阶段 09 剩余远端与生产站验收**：核对最新 `main`（`72f6d72`）的远端 `main push` CI 状态、EdgeOne 生产站（<https://www.safecar.dpdns.org/>）最新部署 Commit 及桌面端 `1440×900` / 移动端 `390×844` 回归目检，并复核 GitHub `main` Ruleset 完整保护配置。
3. **阶段 03 离线双备份核验（人工运维）**：在两份独立离线存储介质（如双 U 盘）上基于最新可信 `main` 执行 `scripts/backup_catalog.py backup` 与 `restore-check`，仓外留存提交号与归档 SHA-256。
4. **阶段 06 / 08 真实原件试跑（可选）**：用真实公开配置表或手册切片在仓外跑通 `scripts/ai_extract_pipeline.py`（`prepare` → `run` → `pack`）并导入本地工作台并排面板实测人工采纳体验；如需沉淀正式盲测结论可补齐 `scripts/trial_score.py` 评分。

#### B. 中期工程演进项（均须另行授权）

1. **阶段 05 `SafetyProfileV1` 首批车型补证试点**：选取 1–3 台已核验车型补齐字段级证据与适用年款/市场，通过独立**纯数据 PR** 验证前端 `FieldEvidenceDetails`、`validate_cars.py` 加严校验与 `PROFILE_PROTECTED_CHANGE` 保护。
2. **阶段 03-C 正式签名审批启用前置链**：先在授权下完成远端 `SEC-03` 无敏感探针验证，再以严格 2 文件纯注册 PR（仅 `scripts/approval_policy.json` + `scripts/trusted_approvers.pub`）注册离线 Ed25519 公钥；**扩大仓库协作写权限前**须先解决同仓库恶意工作流读取审批 Secret 的信任边界问题。
3. **阶段 07 线上托管版与多账号 OAuth 鉴权（按需启动，当前暂缓）**：待有真实多人远程协作需求时再升级为托管部署 + 真实多账号认证（使导出清单升格为 `realIdentityTwoPersonVerified=true`），此前严禁暴露工作台至非回环地址。
4. **已知 P3 技术债专项清理**：Python 3.15 升级前替换 `PurePath.is_reserved()` 弃用调用；将 `sync_cncap.py` / `sync_overseas.py` 合并算法对齐 `sync_ciasi.py` 安全契约；处理阶段 1A-PR2（`R3-OBS-01`/`R3-OBS-02`）与阶段 03 P3 观察项（纯空白凭证错误码归类、Windows ACL 隔离核查）；推进 WebP 文件头加固、Git 可执行位限制、前端 `getCiasiCrashTest()` 选择规则复核及 `cars.json` 数据分块体积优化。

#### C. 永久不可违背的红线清单

- **PR 绝对隔离**：纯代码/纯文档 PR 严禁触碰 `src/data/` 与 `public/images/`；纯数据 PR 严禁混入代码、文档、CI 或策略文件；03-C 注册 PR 仅限 2 个策略文件。
- **`backup_catalog.allowed()` 白名单硬约束**：新增任何受追踪文件前须先核验 `scripts/backup_catalog.py::allowed()`，禁止在仓内随意新建未登记 `.md`、脚本、临时目录或运行库。
- **零幻觉与零自动入库**：禁止 AI 编造安全配置；未知不等于未配备；AI 候选包永远只读并排供人工逐条采纳，绝不自动保存/提交、绝不解锁 `safetyProfile`、绝不将候选目录复制到正式目录。
- **治理与发布纪律**：未经负责人明确批准，禁止提交、Push、合并、部署、启用 03-C 或清理原始资料；**永久禁止**自动合并 PR、使用 `--admin` 绕过分支保护、放宽 CI 测试下限（`310 / 83`）或修改可信基线。
- **数值等价排除 `bool`**：任何 JSON/字段数值比较必须先排除 `isinstance(v, bool)`（保证 `True != 1`、`False != 0`）并校验 `math.isfinite`，仅对有限非布尔数值视为等价（如 `75.0 == 75`）。
- **工作台翻译与渲染红线**：`src/workbench/zhLabels.ts` 仅对白名单枚举字段做中文映射，所有自由文本严禁套用枚举翻译；`before` 侧严禁回查新草稿元数据；时间统一使用确定性 UTC+8 北京时间；底层 API/JSON 契约保持不变。
- **短气帘红线**：`curtainStandard` 与 `curtainType` 已解耦，允许全系标配短气帘（`curtainStandard: true` + `curtainType: "short"`），但只要 `curtainType === "short"`，**永久禁止**挂 `standard-curtain-airbag` 标签。
- **03-C 与私钥离线**：03-C 当前关闭（0 公钥）、`data-rollback` 冻结；正式审批私钥永远离线，严禁上传或交由 AI/CI 接触。
- **隐私与仓外隔离**：问卷收件目录（默认 `../.safecar-atlas-survey-inbox/`）、工作台运行库（默认 `../.safecar-atlas-workbench-runtime`）、AI 切片原件、私有备份与一次性令牌均严禁入库或写入构建产物；`import_survey_csv.py` 绝不自动删除用户源文件。

---

> **以下为历史快照。** 自 W5 页首起保留原文。下文的“当前状态”、待办、授权及验收结果仅对应记录当时的版本。接手请以上方 PR #21 / `72f6d72` 基线为准。

## 2026-12-14 当前状态（W5 收尾）

**`main` 已依次通过远端 CI 并合入阶段 03 PR-1（PR #4）、W2 审批边界测试（PR #6）、W3 问卷导入防误合并（PR #7）与 W3-B 阶段 2A 编辑与人工审核本地首版（PR #8）；正式审批链 03-C 仍关闭。** W4 未知值语义与 Euro NCAP 展示保持只读设计定稿（尚未实施前端改动）。

### 主线与正式目录

- 最新已合并 `main` 基线为 `a88f706877c23225f01812a2c354704d78626529`（PR #8 合并提交），此前依次合入：
  - PR #4（`5802ddcfcb3d169017a32cffdfd0832d294cf108`，阶段 03 PR-1 审批基线，仅 8 个引导路径）；
  - PR #6（`633b3a34a377e1cb80d1372a8106afef59ac4aca`，W2 纯测试 PR，`main push` CI `49231316141` 通过）；
  - PR #7（`328a03bdaab7e77dfeb0b53cf8dd08b6a9d46e2a`，W3 纯代码/文档 PR，`main push` CI `49233811663` 通过）；
  - PR #8（`a88f706877c23225f01812a2c354704d78626529`，W3-B 阶段 2A 纯代码 PR，PR CI `49233986809` 通过，`main push` CI 与生产构建另行核验）。
- 上述四笔 PR 均严格遵守纯代码/纯测试/纯文档隔离，相对 PR #3 基线 `3b6b572755dfcaaf26cd096172ad9f2393077a29` 零正式数据与图片差异。
- 正式目录 v2.0.0（`updatedAt: "2026-12-08"`）共 161 台车，其中 14 台已核验、147 台待核验。停售黑名单 35 台。
- 236 条碰撞报告关联涉及 235 个独立报告身份。按关联计，C-IASI 95 条、C-NCAP 80 条、Euro NCAP 34 条、IIHS 27 条。另有 248 条参考链接、211 张正式图片（161 张车型图、50 张证据图）。
- 规范化 JSON SHA-256 为 `0234d3ff7ea1e957d54bc013681f7a6d76f4ef12e17898ce82b1e25f32b6a0d6`。
- 03-C 正式注册为 **0 人 / 0 公钥**。`scripts/approval_policy.json` 中的 `approvers` 为 `{}`，`scripts/trusted_approvers.pub` 有效公钥行数为 0。`data-rollback` 继续冻结，高风险目录变更保持阻断（fail-closed）。

### 本轮四阶段成果汇总

- **W2 · 阶段 03-C 审批链核查与边界测试（已合入 `main`，PR #6 / `633b3a34`）**：完成 C01–C10 核查、SOP、SEC-03 签字单与风险盘点；在 `scripts/tests/test_catalog_guard.py` 新增 8 项常驻边界与摘要测试并将 1 项命名对齐 32 KiB 限制；03-C 保持关闭。
- **W3 · 贡献者纠错导入防误合并（已合入 `main`，PR #7 / `328a03bd`）**：更新 `scripts/import_survey_csv.py`、`DEVELOPMENT.md` §6.1 并新增 `scripts/tests/test_import_survey_csv.py`（36 项专项离线单测，兼容 Linux `O_NOFOLLOW` `ELOOP` 断言，远端 Linux CI 全绿）。后续可在 §6.1 顺手收窄 `KeyboardInterrupt` 残留临时文件措辞，不阻断验收。
- **W3-B 阶段 2A · 编辑与人工审核工作台本地首版（已合入 `main`，PR #8 / `a88f7068`）**：交付前端懒加载工作台 `src/workbench/`（写开关默认关闭，主站首屏与原腾讯问卷入口零影响）、单机轻量审核服务端 `workbench_server/`（零正式仓库写凭据、10 项合成验收及跨模型终审通过）及 `scripts/backup_catalog.py` 备份白名单兼容回归。注：现行 CI 默认在 `scripts/tests` 发现 Python 测试，`workbench_server/tests`（39/39 本地全绿）作为独立工作台测试集离线运行。
- **W4 · 未知值语义与 Euro NCAP 展示（只读设计已定稿，未实施代码改动）**：已识别 52 台双零气囊车在 PK 页按裸布尔误判优胜、81 台侧气帘 `false` 需按证据细分、以及 2 份 2026 年 Euro NCAP 新四维报告在详情抽屉误标综合分。推荐按方案 A 分批仅改前端，保持正式数据与安全门禁不变，待后续单独授权实施。

### NOT VERIFIED（本轮未验证，须另行授权）

- **生产站**。待核对 EdgeOne 最新部署提交、产物和 <https://www.safecar.dpdns.org/> 实测结果（及 PR #8 `main push` CI）。下方 PR #3 的生产快照仅适用于当时版本。
- **分支保护与安全设置**。已知 PR 合并受分支更新与必过检查约束，完整 Ruleset 配置与绕过权限仍待负责人核对。
- **远端 `PR1-SEC-03` 与 03-C 正式启用**。待按独立授权验证凭证日志隔离、`PR1-SEC-03` 签字单与 Linux 精确锁定依赖；实体 U 盘双备份待负责人核实两份独立副本可读性与恢复结果。
- **后续产品工作**。W3-B 阶段 2B（线上托管、OAuth、真实多用户与真实浏览器验收）及 W4 前端实施与验收均未开展，须另行授权。

### W5 收尾自检

本纯文档 PR 仅更新 `docs/HANDOFF.md`，完整保留 2026-12-13 历史正文与记录；零修改正式目录、图片、保护脚本、策略或依赖。

---

## 2026-12-13 历史快照（PR #3 合并后、PR #4 合并前）

以下保留原页首和各阶段记录。文中的状态、授权、CI 运行和部署结果仅适用于各记录当时的版本。

2026-12-13，阶段 0（PR #1，合并提交 `47afec26c556b49d6dd9abd11d62a849448a156e`）、阶段 1A-PR1（PR #2，合并提交 `8ae63d9de61d9e5dc559d9044ab85e4ddca14c2c`）与阶段 1A-PR2（PR #3，合并提交 `3b6b572755dfcaaf26cd096172ad9f2393077a29`）均已正式验收、合并并成功部署。

- 最新可信 `main`：`3b6b572755dfcaaf26cd096172ad9f2393077a29`（`main push` CI `49088607800`，Python 完整依赖测试 118 项发现、117 项通过、1 项合法平台跳过）。
- EdgeOne 生产核验：负责人已核对生产部署截图，`3b6b572` 生产部署成功，历史可信部署 `8ae63d9`、`47afec2`、`9827e9c` 均保留。
- 阶段 03 PR-1（分支 `feat/stage-03-trusted-approval`，基线 `3b6b572755dfcaaf26cd096172ad9f2393077a29`）已完成凭证投递方案 A 的本地实施。负责人通报上一轮 SEC-01 至 SEC-08 独立专项复验本地通过。此次变更本地自检 **PASS**，远端尤其 SEC-03 日志隔离 **NOT VERIFIED**，待负责人审阅。工作区 6 修改 + 2 未跟踪，暂存区为空。正式密钥未注册，尚未提交或上线。

正式目录数据仍保持与可信基线 `3b6b572755dfcaaf26cd096172ad9f2393077a29`（及 `9827e9cd0e247e1fcfec129e329d495dcb02342e`）在统一 JSON 换行后逐字节一致，数据 v2.0.0：161 台车，已核验 14 台，待核验 147 台；236 条碰撞报告关联涉及 235 个独立报告身份（中保研 93 台车 95 条报告、C-NCAP 80、Euro-NCAP 34、IIHS 27）；保留 248 条参考链接、161 张车型图及 50 张证据图（共 211 张正式图片），规范化 JSON SHA-256 为 `0234d3ff7ea1e957d54bc013681f7a6d76f4ef12e17898ce82b1e25f32b6a0d6`。正式 JSON、图片、公开 ID、前端、采集脚本、`validate_cars.py` 及锁文件均未改动。

## 2026-12-13 阶段 03 PR-1 审批凭证投递方案 A

恢复时核对原仓外快照和上一轮八文件 SHA-256，全部一致。中断前改动限于比较器、策略、工作流和测试，未发现残留测试进程。续做测试及两份文档，累计只改授权六文件。公钥说明和备份脚本原字节保留，整体仍是精确八文件引导，正式注册为空。下方历史记录中的旧投递方式和测试门槛已被本节取代。

- **契约**。只接受 Repository Secret `CATALOG_APPROVAL_BUNDLE`，停用 Repository Variable。规范 UTF-8 bundle 最大 32 KiB（32768 字节），仓外 `--out` 另附同名追加 `.b64` 的单行 ASCII 文件，最多 43692 字节。严格解码前后限长、重编码一致性与原始规范字节检查，签名规则不变。分别核对原始字节的 `approvalBundleSha256` 与单行 ASCII 字节的 `transportSha256`。Base64 不提供加密。正式私钥永远离线，禁止上传或交由 AI、CI 读取。凭证禁止个人信息、私有证据及其他敏感内容。
- **隔离**。仅可信基础门禁步骤绑定 Secret，入口移除环境值，子进程无凭证继承。受限临时目录及文件随正常或异常退出清理，POSIX 要求 0700 / 0600，Windows ACL 需单独确认。异常只报脱敏错误码。Fork PR 默认和 Dependabot 触发的工作流无法使用该 Actions Secret。普通无阻断变更和纯注册不受无关凭证影响，高风险缺失或无效审批拒绝。
- **HARDEN-01**。负责人按[第 7.5 节](../DEVELOPMENT.md#75-高风险变更可信人工审批机制阶段-03-pr-1)逐笔人工复核。设置临时 Secret 后须以全新 PR 事件核对新 Run ID，不依赖旧运行重跑。合并前复核有效期、可信 main 与 BASE_SHA、PR HEAD 和合成候选全部差异、范围、双摘要、PASS_APPROVED 及最新必需检查。出现变化即停止重审。待 main push CI 通过和生产验收完成后删除临时审批 Secret。
- **远端待验**。不能依赖自动脱敏。经另行授权后以无敏感内容的测试凭证检查新建、替换、删除、过期、损坏、启动与下载日志、PR 和 main push、Linux 权限及精确锁定依赖。保留同仓库恶意工作流、过期绿色检查、管理员误操作和 EdgeOne 独立部署窗口风险。扩大协作写权限前必须进一步解决工作流信任边界。

### 此次本地结果

- 保留原 148 项，新增 7 项传输测试和 3 项真实门禁端到端测试。CI 总数至少 158，真实审批端到端至少 20，传输至少 7，原离线 20/5/1 门槛不变。门禁及传输专项 24/24 通过（7.330 秒），覆盖容量、非法编码、签名篡改、脱敏、清理、子进程隔离及工作流引用位置。
- Windows Python 3.12.13 标准库发现 158、通过 132、预期跳过 26（120.188 秒）。3.14.2 现有完整依赖 158/158（126.623 秒），实际工作流 OFFLINE_PY 158/158（126.406 秒），两者均无跳过。anyio、certifi、idna、soupsieve、typing-extensions 与锁文件版本不同，未安装或调整依赖。
- 两个版本的 validate_cars.py、verify、compare 均通过，仅既有两条指导价提醒和 JSON 换行差异。3.14 报告现有 is_reserved 弃用提示。正式数据、211 张图片和前端 Git 对象不变，未重复前端构建。可信基线 262/262、完整仓外候选 264/264 文件备份及隔离恢复通过。git diff --check 通过。
- 未生成、读取或注册正式密钥，未设置远端 Secret 或变量，未调整平台配置，未暂存、提交、推送、创建 PR、合并、部署或进入下一阶段。等待负责人审阅。

## 2026-12-13 阶段 03 PR-1 独立审查后专项修复（历史记录）

负责人接受首轮独立审查 FAIL（P1 一项、P2 四项、P3 三项）。本轮先核实分支、可信基础和八份原始字节指纹，仓外保存八文件、状态及摘要。修复前快照复现全部八项本地反例。仅改授权集合内七份文件，公钥注释文件原字节保留，正式 approvers 仍为空。

| 编号 | 本轮处理及复测 |
|---|---|
| PR1-SEC-01 | 禁用 data-rollback，策略重声明、审核人分配、准备、打包和验签均拒绝。六台新备注和真实历史值均不能用该权限审批。备份恢复与平台部署回滚不变。 |
| PR1-SEC-02 | 对照 v2 类型和 161 条记录，纠偏限定 34 条路径、迁移限定 24 条。未知字段和对象数组拒绝，字符串数组仍可用。29 个阻断项的有效批量审批通过，附加价格或关键词均拒绝。 |
| PR1-SEC-03 | 首次子进程前清除凭证，临时文件传递，输出凭证摘要。实际引导、普通比较及签名审批各观察到 8 个 Git 和 1 个比较器进程，继承均为 0。Runner 启动日志可能打印步骤环境，远端隔离 NOT VERIFIED，正式投递暂缓，待负责人决定。 |
| PR1-SEC-04 | 注册单独修改策略、公钥之一或两者，可信 BASE 校验候选普通文件、模式、完整性和映射，混入其他路径拒绝。 |
| PR1-SEC-05 | Git 60 秒、比较器 300 秒、验签 30 秒，补齐新增与历史测试调用超时。受控超时明确失败，原签名排他目录与固定时间戳回归通过。 |
| PR1-SEC-06 | 异常 Unicode、数值溢出及证据类型错误被拒绝，输出无原因、证据测试标记或签名原文。 |
| PR1-SEC-07 | 精确基础、八路径完全相等、普通 100644 blob、初始空注册。三文件、缺件、第九文件、业务变化、链接、可执行模式及非空注册均拒绝。 |
| PR1-SEC-08 | 固定空注册夹具，保留正式清单一致性检查。真实临时注册、未注册者拒绝、轮换及撤销回归通过。 |

### 本地自检及下一步

- 保留原 118 项及修复前全部 138 项，新增 10 项。CI 总门槛 148、TrustedApprovalEndToEnd 17，原离线 20/5/1 门槛不变。Windows Python 3.12.13 标准库发现 148、通过 122、预期跳过 26。3.14.2 现有完整依赖执行实际 OFFLINE_PY，当前空注册与仓外合法注册候选各通过 148/148。首次注册夹具缺少本地 .git，清空 GIT_DIR 的原回归失败。补齐独立仓库环境后全套通过，未放宽断言。未安装依赖，anyio、certifi、idna、soupsieve、typing-extensions 与锁文件版本仍有差异。
- 两个 Python 版本的 validate_cars.py 通过，保留两条指导价提醒。verify / compare 通过，仅原有 CRLF/LF 差异。可信基础 262/262、完整仓外候选 264/264 文件备份恢复通过。正式目录统计及摘要同上，211 张图片字节一致，前端未变，未重复构建。git diff --check 通过。
- 未注册正式密钥，未请求真实机构接口，未调整任何平台设置。未暂存、提交、推送、创建 PR、合并、部署或回滚。真实 Linux 锁定环境、GitHub 新运行及旧运行的变量新鲜度、日志和 main push 全链均 NOT VERIFIED。按开发文档第 7.5 节使用新 PR 事件并核对 Run ID、实际内容、凭证摘要和有效期，保留人工并发窗口、工作流自改、跨策略 PR、管理员操作和 EdgeOne 独立部署风险。下一步等待负责人授权独立专项复验。

## 2026-12-13 阶段 03 PR-1 初次实施自检（历史记录，已由上方专项修复记录更新）

- **授权范围与决策落实**：仅修改/新增 8 个授权文件（`scripts/catalog_guard.py`、`scripts/approval_policy.json`、`scripts/trusted_approvers.pub`、`.github/workflows/ci.yml`、`scripts/backup_catalog.py`、`scripts/tests/test_catalog_guard.py`、`DEVELOPMENT.md`、`docs/HANDOFF.md`）。严格落实 G-01（B：正式公钥清单初始为空，仅含格式说明，不含任何真实或测试公钥）与 G-02（A：仅支持单份 `CATALOG_APPROVAL_BUNDLE`，采用串行高风险审批流程）。本轮未生成或读取正式私钥、未注册正式公钥、未修改任何平台配置。
- **核心能力（SEC-01 至 SEC-06 / HARDEN-01 至 HARDEN-06）**：
  - `scripts/catalog_guard.py` 新增离线 Ed25519 OpenSSH 签名审批引擎（固定命名空间 `safecar-atlas-catalog-approval`）、`prepare-approval`、`bundle-approval`、`verify_approval`、独立全结构差异检查 `structural_business_diffs` 与精确段边界路径匹配（禁止裸 `startswith`）。
  - 审批载荷严格绑定 `policyVersion`、`policySha256`、`baseCommit`、`candidateCatalogMode`（强制 `100644`）、`candidateRawCatalogSha256`（Git 原始 LF blob，拒绝 `WORKTREE`）、`candidateCanonicalCatalogSha256`、`candidateImagesCount`、`candidateImagesManifestSha256`、`allDiffCount`/`allDiffSha256`、`blockingDiffCount`/`blockingDiffSha256`、`blockingCodeCounts`、`approvedItemsDigest`（≤20 条内联 `approvedItems`）、`structuralDiffCount`/`structuralDiffSha256`、`affectedCarCount`/`affectedCarsSha256`、匿名 `approverId`、`scope`、`reason`、`evidenceRefs`、`issuedAt`、`expiresAt`（TTL ≤ 168h），并确保 `ssh-keygen -Y verify` 校验的字节与解析载荷字节严格一致。
  - 最小授权覆盖全部 `BLOCK` 与 `INFO` 变化及完整结构差异：即使签名合法，夹带任何超 `scope` 的 `INFO` 变化或 1 项禁止差异均整份失败。空公钥初始状态以 `APPROVAL_NO_TRUSTED_APPROVERS` fail-closed 拦截高风险变更，不影响普通低风险 PR（忽略过期/无关变量）。
  - `.github/workflows/ci.yml` 保持 `permissions: contents: read`、`persist-credentials: false`、无 `pull_request_target`、无 `: write`。初版步骤级变量投递已废止。工作流从 `BASE_SHA` 读取比较器、策略与公钥；保留 `3b6b572` 一次性 8 文件纯策略引导（禁止数据/图片改动）；非引导基线缺少策略或公钥 fail-closed；`OFFLINE_PY` 强制要求 `ssh-keygen` 可用、`TrustedApprovalEndToEnd >= 11`、最低总测试数提至 `138`（保留原 `OfflineCiasi >= 5`、`OfflineCiasiEndToEnd >= 20`、`OfflineWebP >= 1`）。
  - `scripts/backup_catalog.py` 仅将 `scripts/approval_policy.json` 与 `scripts/trusted_approvers.pub` 加入 `PUBLIC_FILES`（不改 `RESTORE_REQUIRED`，保持历史基线恢复兼容）。
  - `DEVELOPMENT.md` 新增第 7.5 节，明确 Repository Variable 非秘密属性、HARDEN-01 合并前 6 步人工补偿流程、EdgeOne 独立部署窗口与密钥全生命周期管理。
- **阻塞专项修复（HANG-01 至 HANG-04）**：
  - 诊断并安全终止了因同秒 `.sig` 同名覆盖提示而卡死的后台任务 `task-163`（PID `23636`/`47228`/`44576`，已全部退出并清理 2 个确认临时目录）。
  - 修复测试签名辅助函数在每次调用均创建独立排他临时子目录（杜绝同秒同 payload `.sig` 冲突），全部测试子进程补充非交互 `stdin=subprocess.DEVNULL`（无 `input` 时）与有限超时；`catalog_guard.py` 中 `_verify_ssh_signature` 增加 30s 超时 fail-closed（`APPROVAL_SIGNATURE_TIMEOUT`），`git()` 增加 `GIT_TERMINAL_PROMPT=0` 与 60s 超时；新增 2 项确定性回归测试（固定时间戳重复签同一载荷、签名/测试超时 fail-closed）。
- **本地离线自检实测（Windows，OpenSSH_for_Windows_9.5p2）**：
  - Python 3.12.13 标准库（`-I -B -X utf8`）：发现 **138** 项，通过 **112** 项，预期跳过 **26** 项（5 `OfflineCiasi` + 20 `OfflineCiasiEndToEnd` + 1 `OfflineWebP`），0 失败/错误（耗时 99.2s）。
  - Python 3.14 现有完整依赖 + 实际 `ci.yml` 内嵌 `OFFLINE_PY`：通过 **138/138**，0 跳过（`OFFLINE_TESTS_PASS total=138 skipped=[] bs4=4.14.3 httpx=0.28.1 pillow=12.1.1`，耗时 106.0s；注：本机 3.14 环境的 `anyio`/`certifi`/`idna`/`soupsieve`/`typing-extensions` 与 `requirements-test.txt` 锁定版本存在差异，精确锁定依赖环境留待远端 CI 验证）。
  - `validate_cars.py`（3.12 与 3.14）、`catalog_guard.py verify/compare 3b6b572` 通过（保留既有 2 条指导价提醒与工作区 CRLF/LF 差异）；`backup_catalog.py` 针对 `3b6b572` 归档与隔离恢复 262/262 文件通过，且单元测试验证包含新增策略与公钥文件的归档及恢复通过。
  - 前端 `npm.cmd run typecheck`、`npm.cmd test`（14/14）、仓外 `vite build`（562.00 kB 数据分块不变）均通过；`src/data/cars.json`、`public/images/`、`src/` 相对 `3b6b572` 均为零变更。
- **未验证事项与后续步骤**：远端 Linux `ubuntu-latest` CI（精确锁定依赖 + Ubuntu OpenSSH `ssh-keygen -Y verify`）、真实 GitHub Repo Variable 传递、`pull_request` + `main push` 远端全链及正式公钥注册均尚未验证（NOT VERIFIED）；保留既有的候选工作流自改、策略 PR 串联、管理员误操作及 EdgeOne 独立部署窗口风险。下一步等待独立安全审查，审查通过后再由负责人授权提交、推送、PR 远端验证，并另起独立策略 PR 注册正式公钥。

## 2026-12-13 阶段 1A-PR2 最终结项记录

- PR #3（`fix/stage-1a-ciasi-sync` → `main`）已于 2026-12-13 正式合并并完成生产部署，合并提交为 `3b6b572755dfcaaf26cd096172ad9f2393077a29`。
- `main push` CI Run `49088607800` 通过（Python 完整锁定依赖测试 118 项发现、117 项通过、1 项合法平台跳过）。
- EdgeOne 生产部署核验通过：`3b6b572` 上线成功，历史可信版本 `8ae63d9`、`47afec2`、`9827e9c` 均保留。既有 P3 观测项 `R3-OBS-01`、`R3-OBS-02`、真实中保研接口兼容性及上游静默截断风险保留至后续专项处理。

## 2026-12-13 阶段 1A-PR2 第二轮专项修复（历史归档）

上一轮实施记录曾宣称 15 项已全部关闭。后续独立复验结论为 FAIL，6 项通过，9 项需补修。该结论取代上一轮完成声明。以下是第二轮本地实施结果，尚未经过下一轮独立复验。

- 修复前已核对八个授权文件与上一轮终检指纹，逐文件快照保存在仓库外临时目录。工作区累计 7 个已修改文件和 1 个未跟踪文件，暂存区为空。本轮改动 `scripts/sync_ciasi.py`、`scripts/tests/test_ciasi_sync.py`（未跟踪）、`scripts/tests/test_catalog_guard.py`、`.github/workflows/ci.yml`、`DEVELOPMENT.md`、本文件。沿用上轮的 `scripts/candidate_output.py` 和 `scripts/tests/test_sync_guards.py`，本轮未再改动。
- P1-01、P2-02 分别核对列表型号、详情型号与送测版本，保留身份后缀差异，按归属比较报告，核对备注中带标签的可比成绩。证据不足进入待审，明确冲突保留差异。新增报告型号冲突标记 `identity_conflict`，固定映射只作提示。既有报告不追加、不删除、不重排，新增报告及车型仅供人工审核。
- P1-02、P1-06 校验规范化前的地址和整行导航线索，不执行网页脚本。无法可靠确定目标或缺少测试年份时阻断。年款、规程年份与测试年份分开解析。
- P1-03 取消配置类别权重计算。保留原始配置观测及重复冲突，送测气囊数量和下限为 `null`，全系状态为 `unknown`。原测试把安装位置推成气囊数量，现改验类别证据保留和数量未知。
- P1-04、P1-07 按明确的当前适用声明及支持的测评标题识别规程，保留否定和不明声明。评级保留图标、文字、冲突及原始观测，分项目核对成绩和异常。解析器只支持有限表达，不能可靠判断时需要人工审核或停止生成候选。
- P2-05、P3-01 通过显式参数传递上游观测，保留旧双返回值接口，移除全局缓存和不可达分页分支。范围内未抓总表改查 `unfetchedInRange`，未返回与主动排除分别查 `absentFromUpstreamInRange`、`excludedByLimit`。过滤明细查 `filteredVehicleTypes`，皮卡单独计数。修正排序注释，字段口径见开发文档第 7.2 节。
- 原 109 项测试方法全部保留，新增 9 项真实解析及离线 CLI 测试。新增测试在修复前快照上均可复现失败。CI 最低门槛从 109 / 11 提至 118 / 20（总数 / OfflineCiasiEndToEnd）。可信比较器、权限、安装命令、依赖锁定和前置顺序未改。
- Windows 离线实测使用 `-I -B -X utf8`。Python 3.12.13 标准库发现 118 项，通过 92 项，预期跳过 26 项（5 项 OfflineCiasi、20 项 OfflineCiasiEndToEnd、1 项 OfflineWebP）。Python 3.14.2 现有完整依赖及实际 workflow 内嵌 `OFFLINE_PY` 均通过 118 项，0 跳过。没有重新安装依赖。3.14 环境的 anyio、certifi、idna、soupsieve、typing-extensions 与锁文件版本不同。
- 真实目录离线构造列表及详情。可信基础旧算法单条 974 场景丢失 85 条历史报告，当前实现保留 95 条，人为删除检测仍有效。完整可比夹具默认范围抓取 94 条，扩大至 2019–2026 抓取 95 条，其中 94 条一致、844 一条证据不足。完整列表配 `--limit 1` 时，真正未返回 0、主动排除 93、范围外 1，反序输入结果相同。上述场景 `missing == 0`，上游完整性仍无法证明。
- `catalog_guard.py verify`、`compare` 和 `validate_cars.py` 通过，保留原有换行差异、两条指导价提醒和 Python 3.15 兼容提醒。211 张正式图片与可信基础一致。TypeScript、Vitest（14/14）及 Vite 构建通过，构建输出位于仓库外，保留 562.00 kB 数据分块提示。未修改正式数据、前端、其他机构同步算法和保护核心。
- RECOVERY-01 仅核实当前交付和本轮快照。上一轮 API 中断前后历史连续性、精确锁定依赖环境、远端 Linux CI、真实机构接口及上游静默截断均为 NOT VERIFIED。未请求真实机构接口。下一步等待负责人授权独立专项复验，未暂存、提交、推送、创建 PR 或部署。

## 2026-12-13 阶段 1A-PR1 最终收尾验收与上线记录

- PR #2（`chore/stage-1a-ci-offline-deps` → `main`）已正式验收并合并，合并提交为 `8ae63d9de61d9e5dc559d9044ab85e4ddca14c2c`。
- 远端 CI 实际验证全部通过：PR CI Run `49074821381` 与 `main` push Run `49075736463` 均成功完成，普通 PR 及 `main` push 的可信基础版本比较链已完成实际远端验证。
- Ubuntu `ubuntu-latest` 完整锁定依赖隔离测试实测 76 项通过、1 项合法跳过（`test_sync_guards.Isolated.test_junction`），Windows / Linux 双平台 Git 环境隔离回归均已通过。
- EdgeOne 生产环境部署成功并通过简短浏览器验证；正式数据、图片与前端均保持不变；本地 `main` 已同步至 `8ae63d9de61d9e5dc559d9044ab85e4ddca14c2c`。

## 2026-12-13 阶段 1A-PR1：远端 CI 第三方离线测试依赖覆盖（历史归档）

- 分支：`chore/stage-1a-ci-offline-deps`（基线 `main` `47afec26c556b49d6dd9abd11d62a849448a156e`）。
- 实际修改文件：新增 `scripts/requirements-test.txt`；修改 `.github/workflows/ci.yml`、`scripts/backup_catalog.py`、`scripts/tests/test_catalog_guard.py`、`DEVELOPMENT.md`、`docs/HANDOFF.md`。未修改 `scripts/catalog_guard.py`、`scripts/sync_ciasi.py`、正式目录、图片或前端代码。
- 依赖与安全边界：`scripts/requirements-test.txt` 精确锁定 `beautifulsoup4==4.14.3`、`httpx==0.28.1`、`pillow==12.1.1` 及全部 7 个传递依赖（共 10 个包、21 个 wheel 哈希）的官方 PyPI wheel SHA-256 哈希（不含 sdist）。CI 保留 `validate-test-build` 名称、`permissions: contents: read`、`persist-credentials: false` 及可信基础版本比较置顶顺序；在标准库测试与 `validate_cars.py` 之后，于 `$RUNNER_TEMP/test-venv` 使用 `-I -B -X utf8` 与 `--no-deps --require-hashes --only-binary=:all:` 安装并执行 `pip check` 及离线完整测试，Linux 上仅允许 `test_sync_guards.Isolated.test_junction` 跳过，显式拒绝非空 `result.expectedFailures`、`unexpectedSuccess`、依赖缺失、WebP 不可用、测试数不足或任何非预期跳过。哈希锁定仅校验下载产物与 PyPI 元数据一致，不代表上游代码绝对安全。
- 独立审查问题修复（Codex 专项审查：P0 0 项、P1 1 项、P2 1 项、P3 1 项）：
  - **PR1-01（P1）**：`.github/workflows/ci.yml` 中 `OFFLINE_PY` 新增对非空 `result.expectedFailures` 的显式失败拦截，并将最低测试数同步更新至 77；`test_catalog_guard.py` 改为使用真实 `unittest.TestCase`/`TestSuite`/`TextTestRunner` 回归验证正常通过、`expectedFailure`、`unexpectedSuccess`、模拟 Linux 仅跳过 `test_junction`、模拟 Linux 同时含合法跳过与 `expectedFailure` 及全部既有失败路径。
  - **PR1-02（P2，最终本地复验通过）**：本轮仅修改 `scripts/tests/test_catalog_guard.py` 与本记录。Windows 上原先用 `try/finally` 恢复空字符串时，后续子进程实际丢失 `GIT_DIR`，Git 退出码由 128 变为 0。现用显式 `env` 将临时仓库路径传给独立备份恢复进程，调用进程环境保持原样。保留归档内容与恢复检查，增加锁文件摘要断言。
    - Windows Python 3.12.13、3.14.2 均在解释器启动时注入三种 `GIT_DIR` 状态及空值动态配置 `safecar.testMarker`。正常恢复和无效版本引发的非零退出后，实际继承值及 `git rev-parse --git-dir` 的退出码、标准输出和错误输出均与操作前一致。未设置、空字符串、有效仓库路径分别保持 0、128、0。有效环境下后续 `test_original_inventory` 通过。
    - 保留全部 77 项。带上述动态配置复跑，3.12 标准库通过 71 项、预期跳过 6 项，3.14 现有依赖环境运行原始 `OFFLINE_PY` 通过 77 项，均无失败。可信门禁和工作流未改，`verify HEAD` 与 `git diff --check` 通过。本轮未重装依赖、重跑 npm 或执行远端 CI。等待负责人授权提交、推送与远端 PR 验证。
  - **PR1-03（P3）**：本交接记录明确补回阶段 0 遗留的「WebP 文件头校验待后续加固」与「Git 可执行位限制待后续加固」，不提前实施。
- 本地验证（Windows）：
  - Python 3.12.13 独立临时 venv 经 `--no-deps --require-hashes --only-binary=:all:` 安装 10 个包通过，`pip check` 通过；真实执行 `.github/workflows/ci.yml` 内嵌 `OFFLINE_PY` 脚本通过（`OFFLINE_TESTS_PASS total=77 skipped=[] bs4=4.14.3 httpx=0.28.1 pillow=12.1.1`）。
  - Python 3.12.13 通过 `pip download --platform manylinux_2_28_x86_64 --python-version 312 --implementation cp --abi cp312 --no-deps --require-hashes --only-binary=:all:` 验证了全部 10 个 Linux `cp312` wheel 下载与 SHA-256 校验通过（未在真实 Linux 执行）。
  - Python 3.12.13 纯标准库隔离模式运行 `unittest` 发现 77 项，通过 71 项，因缺三方库预期跳过 6 项；Python 3.14.2 现有完整依赖环境隔离模式 77/77 全部通过（0 跳过）。原有 76 项全部保留，新增 1 项子进程 Git 环境隔离回归测试。
  - `scripts/validate_cars.py` 通过（保留原有 2 条指导价提醒）；`npm.cmd run typecheck`、`npm.cmd test`（14/14）、`npm.cmd run build` 通过（562.00 kB 数据分块提醒保留）。
  - `catalog_guard.py verify 47afec26c556b49d6dd9abd11d62a849448a156e` 与 `compare` 通过（仅工作区 CRLF/LF 差异，规范化 JSON SHA-256 仍为 `0234d3ff7ea1e957d54bc013681f7a6d76f4ef12e17898ce82b1e25f32b6a0d6`，211 张正式图片一致）；临时裸 Git 仓库真实门禁比较 `47afec26` -> 候选树通过（`PASS {}`）；新版本备份与隔离恢复演练 261/261 文件通过（含 `scripts/requirements-test.txt`）；`git diff --check` 通过。
- 远端待验证与风险：
  - Linux `ubuntu-latest`（Python 3.12）上真实 venv 安装、`Pillow` WebP 编解码及 77 项测试（预期仅跳过 1 项 `test_junction`）尚未在远端运行。
  - 阶段 0 合并后的首个普通非初始化 PR 在 GitHub Actions 上真实执行 `BASE_SHA:scripts/catalog_guard.py compare` 尚未远端验证。
  - 本次修改涉及 `.github/workflows/ci.yml` 自身，合入前必须人工逐行审查工作流差异；绿色 CI 不能替代对工作流修改与跨 PR 信任链的人工审查。
  - 后续待加固项（本阶段不提前实施）：WebP 文件头校验待后续加固、Git 可执行位限制待后续加固。
- 下一阶段衔接（待 PR 1 合并并本地同步 `main` 后再建分支）：
  - 第二份 PR `fix/stage-1a-ciasi-sync`：按负责人五项决策与补充约束实施中保研同步算法安全修复（旧断言 `missing > 0` 升级为 `missing == 0` 并补独立丢失检测测试；既有车型新报告全部入 `audit.pendingReview` 不自动修改既有车；未知安全配置不写虚假 `False`/`0`，新增车型与新增报告先入独立候选审核队列不自动写入 `proposedCatalog`；不单凭年份定规程、不单凭名称定身份；保证确定性与重复运行无副作用）。

## 2026-12-13 阶段 0 最终验收与上线记录

- PR #1（`chore/stage-0-data-protection` -> `main`）已于 2026-12-13 正式验收并合并，合并提交为 `47afec26c556b49d6dd9abd11d62a849448a156e`（内容提交 `72e7e66`）。
- 已完成 GitHub Ruleset 分支保护配置、EdgeOne 生产环境部署及线上实际浏览器测试验证，阶段 0 正式结项。
- 遗留至后续阶段独立处理的事项保持不变：WebP 文件头校验待后续加固、Git 可执行位限制待后续加固、高风险纠错可信人工审批机制、未知配置语义改造、同步算法安全修复（阶段 1A-PR2 起）、前端 `getCiasiCrashTest()` 选择规则与 Python 3.15 `PurePath.is_reserved()` 兼容替换。

## 2026-12-13 阶段 0 本地最终复验记录（历史归档）

2026-12-13，阶段 0 本地最终独立复验六组全部 PASS，负责人批准本地验收及在 `chore/stage-0-data-protection` 创建本地提交。Python 3.14 真实依赖环境 73/73 通过，Python 3.12 通过 67 项，因缺少第三方依赖明确跳过 6 项。正式数据与可信基线一致。

## 2026-12-13 第二轮独立复验后修复

本轮只改动 `.github/workflows/ci.yml`、`scripts/catalog_guard.py`、`scripts/tests/test_catalog_guard.py`、`scripts/tests/test_sync_guards.py`、`DEVELOPMENT.md` 和本交接记录。README 和其余首轮文件保持接手时的内容。初始化允许清单仍是原 14 个文件。

| 复验项 | 修复前后及回归证据 |
|---|---|
| NEW-01、NEW-02 / P2-07 | 旧命令未全部启用隔离和 UTF-8，列举保护文件遗漏其他模块和配置。CI 统一使用 `-I -B -X utf8`，子进程验证测试发现、模块搜索路径和编码。保留固定初始化与基础版比较器。普通数据变更只允许正式 JSON 和规范车型、证据 WebP，代码、文档、`public/_headers`、CODEOWNERS、任意层级测试辅助文件及配置均须分开。 |
| NEW-03 | 旧快照允许从 null 补成空对象或缺字段对象。比较器现检查两个必填字符串及可选字符串类型，允许合法 null 和补齐对象，整份已有安全对象被清除仍按原规则阻断。结构检查由比较器完成。 |
| NEW-04 | IIHS 路径大小写变体曾被当作新身份。域名允许大小写变化，路径出现大写或等价编码后出现大写，均按不识别 URL 阻断，未折叠路径大小写。27 份 IIHS 身份保留。 |
| NEW-05 | 新增真实中保研列表离线测试，覆盖正常行、皮卡过滤、HTTP 和业务失败、年份及表格异常、重复 ID、全 N/A。补充标准库异常响应测试，固定模拟返回值并确认解析函数实际调用。原解析器通过真实样例，未更改采集归并。 |
| 首选报告 | 原有未核验车型头插新历史报告可能改变对比页成绩。现分别比较卡片和对比页的既有首选身份，变化触发 `PREFERRED_REPORT_CHANGED`。同年排序、机构优先级和头插历史报告已验证。首次新增和不改变选择的追加仍可通过。 |

### 本轮验证

- Windows，Python 3.12.13 普通及隔离模式各发现 73 项，均通过标准库测试 67 项，缺少三方库明确跳过 6 项。Python 3.14.2 隔离模式通过 73/73，含 BeautifulSoup 4.14.3、HTTPX 0.28.1 MockTransport 及 Pillow 12.1.1 的 6 项真实离线测试。保留原 60 项。未安装依赖或请求真实接口。
- 临时裸 Git 仓库与真实子进程验证基础版比较及模拟合并结果。修改待核验检索词并新增规范 WebP 可通过。混入辅助脚本新增、删除、改名、大小写变更、响应头、CODEOWNERS 和嵌套测试辅助文件的 7 个夹具修复前放行，修复后均拒绝。缺失基础对象、错误祖先及历史报告删除仍拒绝。路径允许范围和维护方法见开发文档第 7.4 节。
- 隔离 Python 数据验证、npm validate、Vitest 14/14、TypeScript 类型检查和 Vite 正式构建通过。两条原指导价提醒和 562.00 kB 数据分块提醒保留。Node 环境代理、Python 3.14 保留名接口弃用和 Git 工作流换行提醒仍在。
- 可信提交 `verify` 和 `compare` 通过，仅有 LF/CRLF 差异。规范化 JSON SHA-256 仍为 `0234d3ff7ea1e957d54bc013681f7a6d76f4ef12e17898ce82b1e25f32b6a0d6`。工作区和构建图片 211/211 与原 Git 文件逐字节一致。新建临时基线归档、内容验证、恢复演练 253/253 通过，未读写旧备份。Git 差异、暂存区及初始化清单已核对。

### 暂缓及未验证事项

未验证 Linux、GitHub Actions 远端事件、浏览器端到端、真实机构接口兼容性或生产部署。结构自洽的上游静默截断仍无法证明完整。完整 Schema 迁移、旧归并算法重构、前端报告选择规则重构、Python 3.15 全面兼容、前端生产构建恢复专项、高风险变更审批系统及 GitHub、EdgeOne 平台配置均暂缓。前端未改，后续调整选择规则时需同步复核保护层。工作流自身修改、跨 PR 信任链及平台绕过仍依赖可信人工审查和平台强制保护。

## 2026-12-12 首轮独立审查后修复

先在原有两个测试文件中补充失败用例，确认原实现存在漏检或缺少必要检查，再修复。保留原 34 项测试和原有保护阈值。

| 编号 | 原问题与本地复测 |
|---|---|
| 01 | 空报告数组换成对象或字符串曾仅报格式变化。现独立检查容器和报告结构，无法解释的摘要变化阻断。 |
| 02 | 报告重排曾仅提示。现阻断已核验和同机构历史重排，59 台未核验车型重排触发批量保护。原有共享关联保留。 |
| 03 | IIHS 路径中的等价编码曾被识别为新报告。现规范化非保留字符，拒绝异常路径，跨车关联和同车重复均受保护。 |
| 04 | 混用不同形式的数字零曾分散计数。现 5 台同字段混合零触发阻断，布尔否定与其他空值分别统计。 |
| 05 | 以其他类型整体替换安全对象曾遗漏子字段删除。现拒绝错误类型及已有电池安全对象整体丢失，保留可空比例语义。 |
| 06 | C-NCAP 缺页、异常业务响应及 IIHS 空评级曾可输出候选。现拒绝异常结果，清单标明采集范围、数量、缺失历史关联和不完整状态，始终要求人工复核。未重构旧归并算法。 |
| 07 | 仅隔离比较器和工作流会漏掉验证器、保护测试及构建依赖。现扩大分离清单，保留基础版本程序和固定初始化条件。 |
| 08 | 负数曾导致全量或负切片。四个脚本统一拒绝零和负数，参数错误码 2，无请求和输出目录。 |
| 09 | 备份曾允许缺少恢复依赖。创建前检查 JSON、验证器、黑名单及引用图片。归档创建、归档校验和完整恢复分别输出状态。 |

本轮修改了四个采集脚本、比较器、候选输出、备份、两个 Python 测试文件、CI、DEVELOPMENT 和本交接记录。保留首轮 AGENTS 和 README 成果。

### 本轮本地验证

- Windows，Python 3.12.13，Node.js 22.23.5。Python 60/60 通过，含原有路径、符号链接和 Windows junction 测试。独立临时 Git 裸仓库仅构造无引用的测试对象，真实执行工作流内嵌检查，覆盖正常及异常合并结果、候选保护脚本隔离、缺失基础对象和非祖先。未在项目仓库创建提交。
- Python 3.12 无 Pillow，图片用可信 WebP 字节校验传输及格式。另用已安装的 Python 3.14.2 和 Pillow 12.1.1 离线执行真实转换与解码测试通过。3.14 提示 `PurePath.is_reserved()` 将在 3.15 移除，升级前另行验证跨平台保留名检查。
- `npm.cmd run validate`、`npm.cmd test`（14/14）、`npm.cmd run typecheck` 和 `npm.cmd run build` 通过。保留原两条指导价提醒和 562.00 kB 数据分块提醒。Node 另有环境代理实验性提示。
- `verify` 和 `compare` 均通过。正式 JSON 统一换行后与基线逐字节相同，规范化 SHA-256 为 `0234d3ff7ea1e957d54bc013681f7a6d76f4ef12e17898ce82b1e25f32b6a0d6`。上述车型、核验、报告和链接数量不变，211 张工作区及构建图片与基线逐字节一致。内存运行现有 URL 工具，161 条直达和 161 组三车对比往返通过。
- 临时目录重新执行可信提交的备份与恢复 CLI，三个状态均成功，253/253 个文件与 Git 对象一致。临时测试归档未保留，原有私有备份未读写。本次未提交的修复不在基线归档中。
- Git 差异和初始化文件清单核对通过。Git 提示 CI 文件后续可能转换为 CRLF。未运行 Linux、GitHub Actions、浏览器端到端或生产部署验证。没有真实采集请求，分页、业务状态及页面结构仅以离线夹具验证，真实接口兼容性待单独授权确认。

### 后续独立任务

前端 `src/utils/carFilters.ts` 的 `getCiasiCrashTest()` 用数组首个匹配项，影响 `CompareModal.tsx` 的历史报告选择。后续单独确认选择规则并补前端回归，本轮未修改展示逻辑。待独立复验和负责人授权后方可提交或推进远端验证。

## 首轮实施记录

- 0A 增加 `catalog_guard.py` 与 `backup_catalog.py`。业务脚本改动前已在仓库外归档并完成隔离恢复，253 个文件和记录级基线一致。备份目录编号 `20261212T075346Z-9827e9cd0e24-6u2ukk25`，归档 SHA-256 为 `233bd3d8208db7097c4ff67f26cd62f7e4a5cc768d8106fd48215e67e9862537`。同盘备份，原提交不包含本轮新增工具。
- 0B 三个机构脚本和抓图脚本借助 `candidate_output.py` 统一隔离输出。删除了正式图片写入与 JSON 检查点。旧合并算法仍会产生不可靠提议，禁止直接导入。
- 0C 按车型、报告身份及归属、字段和图片摘要比较。高风险默认拒绝。没有审批开关。
- 0D 工作流增加可信 Git 版本检查、首次引入限制、回归测试和构建摘要。仅本地模拟工作流逻辑，远端尚未执行此版本。
- 0E 更新 README、DEVELOPMENT 和跨工具规则，记录本次交接。

## 首轮本地验证（修复前）

Windows，Python 3.12.13，Node.js 22.23.5。

| 检查 | 实际结果 |
|---|---|
| `python -B -m unittest discover -s scripts/tests -v` | 34/34 通过，包括 Windows junction、符号链接、故障模拟、可信基础版本及初始化 |
| 模拟删除 85 条中保研报告 / 单条中保研报告 | CLI 均返回 1，逐条阻断。其他三机构也分别验证了单条删除 |
| `python scripts/catalog_guard.py verify HEAD` 及 `compare HEAD` | 通过，仅 Git LF 与工作区 CRLF 格式差异 |
| `python scripts/backup_catalog.py restore-check` 指定备份与原提交 | 两次演练通过，临时目录独立恢复 |
| `npm.cmd run validate` | 通过，原有途岳新锐、哈弗 H6 经典版指导价提醒各一条 |
| `npm.cmd run typecheck`、`npm.cmd test` | 通过，标准 Vitest 14/14 |
| `npm.cmd run build` | 通过，车型数据分块约 562 kB，保留体积提醒 |
| Node 内存调用现有 URL 工具及构建资源校验 | 161 条直达链接、三车对比链接、211 张构建图片摘要通过 |

没有联网采集，HTTP、解析和图片依赖使用测试替身。未进行浏览器端到端测试、远端 CI 或生产回滚。未启用 GitHub Environment。

## 待负责人处理

1. 审核初始工作流和保护程序。规划时 GitHub main 未保护，状态检查未强制。独立保护 CI 文件和保护脚本，配置 PR、必要检查、最新基础版本及绕过限制。候选工作流可自行改写，仓库内部无法独立封闭该风险。
2. 核实 EdgeOne 生产分支、自动触发、手动部署权限和恢复入口。独立构建需核对部署 SHA 与产物，push 后检查不能阻止已经启动的生产构建。
3. 下一阶段正式发布前建立并验证高风险纠错的可信人工审批机制，详见开发文档。现阶段不得放宽规则通过高风险变更。
4. 后续单独批准后再处理未知值误展示、Euro NCAP 2026 维度、同步算法及已核验保护。尚未授权数据迁移、后台、AI 接入或正式发布。

## 2026-12-13 阶段 1A-PR2 第三轮独立专项复验通过，待远端验证

负责人确认第三轮独立专项复验通过，原 15 项缺陷全部关闭，阻断项 0。原 109 项测试保留，新增 9 项在修复前快照均失败，最终完整依赖环境通过 118/118，含 20 项 OfflineCiasiEndToEnd。95 条中保研历史报告全部保留，正式数据、图片和前端不变。RECOVERY-01 当前交付完整性通过，早期中断的历史连续性仍无法验证。此记录更新前文第二轮待复验状态。

负责人接受两项非阻断 P3 建议，留待后续专项修复，最迟在贡献者工作台或 AI 正式接入前处理。

- R3-OBS-01 仅含历史规程声明时，`resolve_protocol()` 的 missing 分支未保留 `raw_decls`。当前仍归入未知并送审。
- R3-OBS-02 同一细分评级单元格混有未识别证据与合法评级时，`subRatings` 可能保留合法评级而 `rawSubObservations` 的 `grade` 为 null。当前仍阻止判为一致并送审。

本次已授权提交、推送开发分支、创建 PR 及验证 GitHub Actions。待远端核对候选合并 SHA、可信基础比较器、十项锁定依赖、Linux 测试与跳过清单、构建和 Protect main 必需检查。真实机构接口兼容性与自洽静默截断仍未验证。未授权合并或生产部署。

## 2026-12-13 阶段 03 PR-1 独立增量复验与远端验收边界

TR-01 至 TR-07 独立增量复验通过，完整 OFFLINE_PY 158/158、定向安全回归 26/26 通过。新增两项 P3 观察，涉及纯空白凭证的错误码归类，以及离线生成器的文件权限与 Windows ACL 隔离差异。两项均暂缓，正式审批投入使用前须复核凭证保存环境。

远端验收分三阶段执行。

- 阶段 A 验证旧可信比较器引导、新工作流投递与 Linux 候选代码测试。A1 验证无 Secret 引导，A2 用无敏感临时探针检查投递与日志隔离。
- 阶段 B 验证新版比较器作为可信 BASE_SHA 中的程序实际运行。
- 阶段 C 验证正式注册及真实签名审批。

PR-1 合并触发的 main push CI 仍以合并前的旧 main 为可信基础，不能据此判定新版可信比较器已完成远端验收。扩大协作写权限前必须解决工作流信任边界。
