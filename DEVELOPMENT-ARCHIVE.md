> **历史开发规范，按需查阅。** 请从[现行开发指南](DEVELOPMENT.md)选择专题。下方记录仅用于还原当时约定，执行前核对现行规则和授权。按[收尾与归档](AGENTS.md#5-收尾与归档)在分隔线之前补充旧条文、日期、变更依据和现行链接。

## 2026-12-25 团队副本的审核记录核对

原版本 `f39da4a`。依据[团队投稿的写入条件](src/workbench/teamWorker.ts)、[问卷核对项](src/workbench/teamSurvey.ts)及[合成恢复用例](scripts/tests/test_team_recovery.py)，明确[团队副本核对](docs/development/team.md#协作列表与恢复演练)中两份相同副本也须满足的条件。见[任务索引](DEVELOPMENT.md#任务索引)。

原 `docs/development/team.md`

````text
- **稿件**　逐次核对[允许的进度变化](../../src/workbench/teamContract.ts)、原作者和操作人。只有保存可以改动建议内容，提交、接手与审核等动作须保持内容一致。数字等值比较不混用布尔值。
````

原 `docs/development/team.md`

````text
- **问卷**　按[审核轮次](../../src/workbench/teamSurveyStore.ts)核对站长决定与编辑建议。引用建议时须对应本轮该编辑的最新意见，核对范围及逐项选择都须一致。退回后另起一轮，独立决定不引用旧意见。当前授权不能证明当时的权限。
````

原 `DEVELOPMENT.md`

````text
| 换机、恢复团队库或更换目录 | [持久表、历史修订与未结稿](docs/development/team.md#协作列表与恢复演练) | [本机日志与审计恢复](docs/development/workbench.md#本机写入与中断恢复)、[公开项目备份](docs/development/protection.md#73-备份与恢复演练) |
````

## 2026-12-25 统一插画说明和项目入口

以下内容取自 `caff829`。依据 [#110](https://github.com/Kaga33/safecar-atlas/pull/110) 与[插画展示规范](docs/development/catalog.md#4-车型参考图与证据图)，同步[使用说明](README.md)和[组件索引](docs/development/project.md#目录与文件职责)。原始参考图、插画与资料图各有用途。

原 `README.md`

````text
- **实车图正片叠底与工程蓝图兜底**：`public/images/cars/` 白底左前 45° 官图自动融入冷灰工程方格底纹，缺图时降级为正交车身蓝图线稿。
````

原 `README.md`

````text
- **实车白底官图**：将左前 45° **纯白底（`#FFFFFF`）**图片放入 `public/images/cars/` 并在 JSON 中填写 `imageUrl`（如 `"/images/cars/li-auto-l6-2024.webp"`），严禁直接入库带实景背景的实拍图（需先抠图铺纯白底并去水印），填 `null` 或加载失败时自动降级为工程蓝图；也可按[图片规范](./docs/development/catalog.md#4-车型参考图与证据图)中的命令约定使用 `scripts/fetch_car_images.py` 从有驾（备用汽车之家 / Bing）抓取并转为白底 WebP（支持 `--id` 定向重抓、`--source` 选源、`--limit N`、`--delay-min`/`--delay-max` 与 `--force`）。
````

原 `docs/development/project.md`

````text
| `src/components/CarSilhouette.tsx` | 白底实车图 `mix-blend-multiply` 正片叠底融合与无图工程蓝图降级、右上角来源印记 |
````

## 2026-12-25 轩逸官方配置表专项登记

原文来自 `fbfaa62` 上已补记荣放单图发布的本地文档，尚未独立提交。依据[规则 #114](https://github.com/Kaga33/safecar-atlas/pull/114)与[登记 #115](https://github.com/Kaga33/safecar-atlas/pull/115)，更新[任务索引](DEVELOPMENT.md#任务索引)和[登记范围](docs/development/approvals.md#当前登记与适用范围)。新增[轩逸单链接限制](docs/development/approvals.md#轩逸官方配置表单链接专项规则)，原五项的权限不变。

原 `DEVELOPMENT.md` 任务索引条目

````text
| 更正已核验车辆、追加资料图或复核审批范围 | [专项与签发限制](docs/development/approvals.md) | [可信比较](docs/development/protection.md#71-版本对比)、[荣放单图限制](docs/development/approvals.md#荣放单张资料图专项规则)、所选基线的策略和公钥 |
````

原 `docs/development/approvals.md` 登记说明

````text
先核对可信基线中策略的 `approvers`、公钥清单及比较器。策略列出可定义的范围，只有登记到审批人且通过对应规则校验的范围才可使用。下表按登记批次列出历史边界。`d260b51` 的 V1 策略为同一把 Ed25519 公钥登记前三项，后续[独立登记](https://github.com/Kaga33/safecar-atlas/pull/96)在 `1b0f478` 增加第四项。[荣放单图登记](https://github.com/Kaga33/safecar-atlas/pull/112)在 `0ed124b` 为原公钥追加第五项。早期检出不含后续权限。每次以实际可信基线为准。
````

## 2026-12-25 荣放单张资料图专项登记

原版本 `fbfaa62`。依据[专项检查](https://github.com/Kaga33/safecar-atlas/pull/111)和[单独登记](https://github.com/Kaga33/safecar-atlas/pull/112)，在[任务索引](DEVELOPMENT.md#任务索引)及[审批范围](docs/development/approvals.md#当前登记与适用范围)补入[荣放单张资料图限制](docs/development/approvals.md#荣放单张资料图专项规则)。原四项授权、公钥与整车用途均保留。

原路径 [DEVELOPMENT.md](DEVELOPMENT.md)。

````text
| 更正已核验车辆或复核审批范围 | [专项与签发限制](docs/development/approvals.md) | [可信比较](docs/development/protection.md#71-版本对比)、所选基线的策略和公钥 |
````

原路径 [docs/development/approvals.md](docs/development/approvals.md)。

````text
先核对可信基线中策略的 `approvers`、公钥清单及比较器。策略列出可定义的范围，只有登记到审批人且通过对应规则校验的范围才可使用。下表按登记批次列出历史边界。`d260b51` 的 V1 策略为同一把 Ed25519 公钥登记前三项，后续[独立登记](https://github.com/Kaga33/safecar-atlas/pull/96)在 `1b0f478` 增加第四项。早期检出不含后续权限。每次以实际可信基线为准。
````

## 2026-12-24 插画展示范围更新

原版本 `fbfaa62`。负责人核准了第二批独立插画，见[图片变更](https://github.com/Kaga33/safecar-atlas/pull/109)与[展示清单](https://github.com/Kaga33/safecar-atlas/pull/110)。保留原先两款的核准记录。现行范围按[精确编号和文件摘要](src/config/illustrations.ts)核对，仍分开审查图片与代码。

原路径 [docs/development/catalog.md](docs/development/catalog.md#4-车型参考图与证据图)，见[现行图片规范](docs/development/catalog.md#4-车型参考图与证据图)。

````text
   **独立插画封面**。先以图片 PR 新增 WebP，另以展示代码 PR 在 [插画清单](../../src/config/illustrations.ts) 中按精确公开 ID 和文件 SHA-256 登记。当前只核准卡罗拉 L 1.8L 双擎和 2026 款哈弗大狗。构建只输出公开车型选中的封面，核准文件缺失或内容不符时停止。旧图和原 `imageUrl` 保留在档案中，插画加载失败回到通用轮廓。既有 `IMAGE_REPLACED`、`IMAGE_REMOVED` 和核验保护继续生效。
````

原路径 [DEVELOPMENT.md](DEVELOPMENT.md)，见[任务索引](DEVELOPMENT.md#任务索引)。

````text
| 录入车型、报告或图片 | [字段、模板与图片](docs/development/catalog.md) | [候选隔离](docs/development/protection.md#72-隔离候选)、[四组验收](docs/development/review.md#62-发布前四组硬性验收标准scriptsvalidate_carspy) |
````


## 2026-12-23 运行库残留检查与指定编号收件

原版本 `1a8fdac07133c02b55f28c9f9bb529fce7e43b67`。仓外合成演练发现，仅有暂存图片或导出包时，原检查仍会允许新建空库。依据[本机服务的恢复检查](workbench_server/tests/test_runtime_recovery.py)与[启动器测试](scripts/tests/test_start_local_workbench.py)补明停机核对条件。另按 `847954b` 中的限定收件说明和[当前问卷脚本](scripts/import_survey_csv.py)，在[问卷处理](docs/development/review.md#61-腾讯问卷纠错补录标准操作防误合并防错车防脑补)增补指定编号的人工预览步骤，保留原有整批校验和状态登记规则。

原路径 [DEVELOPMENT.md](DEVELOPMENT.md)，现见[任务索引](DEVELOPMENT.md#任务索引)。

````text
| 处理问卷、核对署名 | [问卷与验收](docs/development/review.md) | [同车比对](docs/development/team.md#问卷初审同车比对与署名) |
````

````text
| 处理本机草稿、离线候选与导出 | [本机工作台](docs/development/workbench.md) | [自检、输入保护与恢复](docs/development/workbench.md#本机写入与中断恢复)、[导出待确认和回执](docs/development/workbench.md#本机候选包的导出结果)、[人工采纳](docs/development/team.md#从团队采纳到本机发布前复核) |
````

原路径 [docs/development/workbench.md](docs/development/workbench.md)，现见[本机写入与中断恢复](docs/development/workbench.md#本机写入与中断恢复)。

````text
- **只读自检**　先停止工作台。`--check` 不创建运行库或日志，读取前后核对主库和配套文件。遇非空 `-wal` 或 `-journal` 时停止自检，避免漏掉已提交的写入。保留整个运行目录，核对原提交和备份，再用原启动命令恢复。正常启动会让 SQLite 读取现有日志，可能更新共享索引。缺主库却有数据库日志、共享索引、审计锚点或导出台账，或运行库、日志存在链接时，保留现场核查。禁止单删日志或换空库覆盖。
````

## 2026-12-23 单据回读、版本预览与团队修订核对

以下原文来自 `codex/atlas-integrated-20261222` 在 [d9a4068](https://github.com/Kaga33/safecar-atlas/commit/d9a406892e67b3e6a90bdcb3ad2df9dc0fe1404f) 上的 2026-12-23 下午本地未提交稿。依据[本机编辑器](src/workbench/WorkbenchApp.tsx)、[导出回读](workbench_server/service.py)和[团队副本核对](scripts/check_team_recovery.py)的复审与中断演练，补明附件、审核意见、预览返回、导出待确认与历史修订的核对范围。[报告文字校验](docs/development/review.md#62-发布前四组硬性验收标准scriptsvalidate_carspy)和[导出回执](docs/development/workbench.md#本机候选包的导出结果)保留原条文并另行补充。

原路径 [DEVELOPMENT.md](DEVELOPMENT.md)，现见[任务索引](DEVELOPMENT.md#任务索引)。

````text
| 处理本机草稿、离线候选与导出 | [本机工作台](docs/development/workbench.md) | [只读自检、换账号、保存与中断恢复](docs/development/workbench.md#本机写入与中断恢复)、[人工采纳与回执](docs/development/team.md#从团队采纳到本机发布前复核) |
| 开发版本查询、申请或回读 | [版本与快照](docs/development/versions.md) | [正式版本停发与演练](docs/development/release.md) |
| 换机、恢复团队库或更换目录 | [持久表、图库与未结稿](docs/development/team.md#协作列表与恢复演练) | [本机日志与审计恢复](docs/development/workbench.md#本机写入与中断恢复)、[公开项目备份](docs/development/protection.md#73-备份与恢复演练) |
````

原路径 [docs/development/workbench.md](docs/development/workbench.md)，现见[本机写入与中断恢复](docs/development/workbench.md#本机写入与中断恢复)。以下分别保留离开编辑页与版本申请两项。

````text
- **离开编辑页**　有未保存的车型修改、待上传图片或图注、审核意见或送审单上的核对勾选时，点「返回主站目录」或通过页内后退离开工作台会要求确认。操作进行中请等待结果。刷新、关闭页面时，浏览器可能不显示提醒。查看「全局审核历史」后返回可继续填写。切换单据会清空原单专属的文件、图注、意见和勾选，切换前先处理这些内容。
````

````text
- **版本申请**　首次手动保存成功后，继续编辑会触发自动保存。已有草稿的保存请求失败或回执不完整时，本次编辑暂停自动保存。先核对原申请，再预览并手动保存。收到有效回执后，后续修改恢复自动保存。提交审核仍需单独确认。
````

原路径 [docs/development/team.md](docs/development/team.md)，现见[协作列表与恢复演练](docs/development/team.md#协作列表与恢复演练)。

````text
`TEAM_RECOVERY_MATCH` 表示两份副本的应用结构一致，快速检查、外键、临时表、持久表逐值及类型、成员和申请相对顺序、修订连续性、稿件图片归属、图片长度与摘要、问卷分段核对通过。已传完但尚未挂入修订的图片也须能找到作者、稿件编号、目标车型、类型和目录全部一致的原稿。问卷图片和图库成图分别核对编号及尺寸。图库成图按[上传要求](../../src/workbench/teamImage.ts)核对宽高各 16 至 2048 像素、解码后文件大小 64 至 368640 字节。上述检查不能确认图片能否正常显示。站长记录须符合[登录服务](../../src/workbench/teamAuth.ts)要求的固定编号与身份摘要格式。仍须人工核对身份服务绑定，在隔离环境打开图片，抽查历史修订、授权、反馈、回执和署名。验证真实人员登录和找回能力需要单独安排。
````

## 2026-12-23 本机离开保护和候选包核对

以下原文来自 `codex/atlas-integrated-20261222` 在 [d9a4068](https://github.com/Kaga33/safecar-atlas/commit/d9a406892e67b3e6a90bdcb3ad2df9dc0fe1404f) 上的 2026-12-23 上午本地未提交稿。依据[本机编辑器](src/workbench/WorkbenchApp.tsx)、[版本申请](src/workbench/components/VersionPanel.tsx)、[导出处理](workbench_server/service.py)和[候选文件核对](workbench_server/exporter.py)的本地复核，更新离开、重试与中断恢复说明。报告编号检查补在[现行录入规范](docs/development/catalog.md#31-防幻觉与多机构自动化同步规范)，原条文保留。

原路径 [DEVELOPMENT.md](DEVELOPMENT.md)，现见[任务索引](DEVELOPMENT.md#任务索引)。

````text
| 处理本机草稿、离线候选与导出 | [本机工作台](docs/development/workbench.md) | [只读自检、规则差异与换账号](docs/development/workbench.md#本机写入与中断恢复)、[人工采纳与回执](docs/development/team.md#从团队采纳到本机发布前复核) |
````

原路径 [docs/development/workbench.md](docs/development/workbench.md)，现见[本机写入与中断恢复](docs/development/workbench.md#本机写入与中断恢复)。「写入结果不明」的原文与[前一条归档](#2026-12-23-本机自检会话与恢复核对)一致，沿用该份原文。

````text
- **进程中断**　[本机服务](../../workbench_server/service.py)在追加审计记录的同一数据库事务中登记待同步项。恢复时核对审计链、外部锚点、已提交事件、回执和目标。新记录还用[请求摘要](../../workbench_server/audit.py)核对重试编号及请求内容。旧记录只能核对当时留存的字段。恢复写入开关前核对库内值和审计事件。已有运行库缺少开关时保持禁写。恢复导出前还须核对审核记录、导出任务、台账、候选文件和包内外摘要。历史失配且缺少待同步记录、回执冲突或核对失败时保持冻结。保留现场，人工核对完整副本，不得手工推进锚点、删除待办或重建空库来跳过检查。
````

## 2026-12-23 本机自检、会话与恢复核对

以下原文来自 `codex/atlas-integrated-20261222` 在 [d9a4068](https://github.com/Kaga33/safecar-atlas/commit/d9a406892e67b3e6a90bdcb3ad2df9dc0fe1404f) 上的 2026-12-22 本地未提交稿。依据[启动器](scripts/start_local_workbench.py)、[本机服务](workbench_server/service.py)、[本机编辑器](src/workbench/WorkbenchApp.tsx)、[资料检查](workbench_server/rules_engine.py)和[团队副本核对](scripts/check_team_recovery.py)的本地复核，修订已有操作说明。范围和验证结果见[当前交接](docs/HANDOFF.md#本地联测)。

原路径 [DEVELOPMENT.md](DEVELOPMENT.md)，现见[任务索引](DEVELOPMENT.md#任务索引)。

````text
| 处理本机草稿、离线候选与导出 | [本机工作台](docs/development/workbench.md) | [规则基线、写入与中断恢复](docs/development/workbench.md#本机写入与中断恢复)、[人工采纳与回执](docs/development/team.md#从团队采纳到本机发布前复核) |
````

````text
| 换机、恢复团队库或更换目录 | [持久表与未结稿](docs/development/team.md#协作列表与恢复演练) | [本机中断恢复](docs/development/workbench.md#本机写入与中断恢复)、[公开项目备份](docs/development/protection.md#73-备份与恢复演练) |
````

原路径 [README.md](README.md)，现见[本机入口](README.md)。

````text
**保存后没有看到结果**时，先保留页面和输入并核对原单。已收到图片回执就点「重新读取图片变更」，避免重复上传。若送审提示本地规则与基线不一致，请保留原工作区，按[本机写入与中断恢复](./docs/development/workbench.md#本机写入与中断恢复)核对。启动自检通过也可能遇到这项保护。
````

原路径 [docs/development/workbench.md](docs/development/workbench.md)，现见[本机写入与中断恢复](docs/development/workbench.md#本机写入与中断恢复)。

````text
- 启动器默认使用仓外运行目录 `<仓库父目录>/.safecar-atlas-workbench-runtime`（可通过 `--runtime-dir` 指定其他仓外非符号链接目录，拒绝仓内路径与非回环地址），在内存中生成 256-bit 一次性随机令牌并通过后端子进程私有环境变量 `SAFECAR_LOCAL_WORKBENCH_TOKEN` 传递（后端读取后立即从进程环境移除，绝不传入 CLI 参数、不暴露给 Vite、不落盘）。若主干 `HEAD` 更新导致已有运行库绑定基线与当前 `HEAD` 不一致，`--check` 与启动预检均会只读拦截并原样保留旧库，提示改用新基线隔离目录（例如 `--runtime-dir <父目录>/.safecar-atlas-workbench-runtime-<新提交前12位>`）。
````

````text
- **启动与送审分开核对**　`--check` 通过后仍需核对[可信规则](../../workbench_server/rules_engine.py)。送审和导出会检查基线、工作树中的规则和已提取的可信副本。遇到 `409 RULES_BASELINE_MISMATCH`，先保留原稿、原运行目录和当前改动，核实提交与文件差异。`--per-commit` 只隔离运行目录。不要覆盖规则、重绑旧库或关闭检查。未提交的规则变更用独立合成库演练。
- **写入结果不明**　保留当前页面和输入，先核对原单。同一登录页面原样重试支持重放的稿件、图片、AI 处置、报告线索或版本请求时，沿用未确认的请求编号。改动内容、动作或目标会另计请求。刷新、关闭或换账号后先查原单，勿盲目重复创建。收起错误提示不会重发，也不会清除重试编号。正文、图片、令牌和未确认编号不存入浏览器持久存储。版本申请首次手动保存后，继续编辑会触发自动保存。未确认的写入不会在后台自动重发。
- **已写入但读取失败**　回执只确认该次修订。列表可能已经更新，先刷新列表并核对最新修订。图片变更已确认时用「重新读取图片变更」，无需再上传或删除。开关状态不明时用「重新读取开关状态」，确认后再决定是否切换。导出另按[导出回执](#本机候选包的导出结果)核对。
- **进程中断**　[本机服务](../../workbench_server/service.py)在追加审计记录的同一数据库事务中登记待同步项。恢复时核对审计链、外部锚点、已提交事件、回执和目标。新记录还用[请求摘要](../../workbench_server/audit.py)核对重试编号及请求内容。旧记录只能核对当时留存的字段。历史失配且缺少待同步记录、回执冲突或核对失败时保持冻结。保留现场，人工核对完整副本，不得手工推进锚点、删除待办或重建空库来跳过检查。
````

原路径 [docs/development/catalog.md](docs/development/catalog.md)，现见[车型参考图与证据图](docs/development/catalog.md#4-车型参考图与证据图)。

````text
1. **存放与命名**。普通参考图使用 `public/images/cars/<car-id>.webp`，单独核准的 AI 插画使用 `public/images/cars/<car-id>-illustration.webp`，证据图按车型保存在 `public/images/evidence/<car-id>/`。主站构建只接受规定路径的 WebP。资料中的路径以 `/images/` 开头，缓存版本参数保留。原始附件和许可材料留在仓外。
````

原路径 [docs/development/team.md](docs/development/team.md)，现见[协作列表与恢复演练](docs/development/team.md#协作列表与恢复演练)。

````text
`TEAM_RECOVERY_MATCH` 表示两份副本的应用结构一致，快速检查、外键、临时表、持久表逐值及类型、成员和申请相对顺序、修订连续性、稿件图片归属、图片长度与摘要、问卷分段核对通过。已传完但尚未挂入修订的图片也须能找到作者、稿件编号、目标车型、类型和目录全部一致的原稿。问卷图片和图库成图还需核对编号及尺寸。站长记录须符合[登录服务](../../src/workbench/teamAuth.ts)要求的固定编号与身份摘要格式。仍须人工核对身份服务绑定，在隔离环境打开图片，抽查历史修订、授权、反馈、回执和署名。验证真实人员登录和找回能力需要单独安排。
````

## 2026-12-22 本机回执与团队恢复联测

以下原文来自 [47cf3c6](https://github.com/Kaga33/safecar-atlas/commit/47cf3c6) 上的本地整理稿 `codex/atlas-review-notes-20261222`，尚未提交。按 [d9a4068](https://github.com/Kaga33/safecar-atlas/commit/d9a406892e67b3e6a90bdcb3ad2df9dc0fe1404f) 的[整车核验登记](docs/development/approvals.md#整车核验与单车签发)、[可信规则检查](workbench_server/rules_engine.py)和本轮[联测记录](docs/HANDOFF.md#本地联测)补充适用范围、回执核对和独立快照要求。授权、登记和验证门槛未变。

原路径 `AGENTS.md`，现见[适用范围](AGENTS.md#3-数据ai-与工作台安全红线)。

````text
- **阶段 08 / 工作台只读边界**：AI 提取仅限仓外离线执行并经本地工作台只读并排人工采纳，绝不自动保存、自动提交或解锁 `safetyProfile`。03-C 通用审批及正式版本签发保持关闭（这两类均为 0 把可用公钥）。[专项登记](docs/development/approvals.md#当前登记与适用范围)仅限指定勘误，禁止借用于工作台或其他范围。`data-rollback` 冻结，离线审批私钥永不接触 AI 或 CI。
````

原路径 `DEVELOPMENT.md`，现见[任务索引](DEVELOPMENT.md#任务索引)。

````text
| 处理本机草稿、离线候选与导出 | [本机工作台](docs/development/workbench.md) | [人工采纳与回执](docs/development/team.md#从团队采纳到本机发布前复核) |
````

原路径 `docs/development/workbench.md`，现见[本机写入与中断恢复](docs/development/workbench.md#本机写入与中断恢复)。

````text
### 本机写入与中断恢复

- 在本机提交单、图片、AI 处置等写入中，若网络中断或回执缺失，保留页面和输入，先核对原单。在当前登录的同一页面原样重试可沿用待确认的请求编号。改动内容、动作或目标会另计请求。刷新、关闭页面或换账号后，先查原单，勿盲目重复创建。系统不自动重发，不把正文、图片、令牌或待确认编号存入浏览器持久存储。
- 原请求的回执只证明该次修订。列表可能已经更新。列表刷新失败时保留已确认的写入结果，重新读取原单和最新修订，再继续操作。导出还要按[导出回执](#本机候选包的导出结果)核对。
- [本机服务](../../workbench_server/service.py)在追加审计记录的同一数据库事务中登记待同步项。恢复时核对审计链、外部锚点、已提交事件、回执和目标。历史失配且缺少待同步记录、回执冲突或核对失败时保持冻结。保留现场，人工核对完整副本，不得手工推进锚点、删除待办或重建空库来跳过检查。
- 换机前先停服并单独加密保护本机运行目录，包含数据库一致副本、资料图、审计锚点、导出台账及核对所需配置。单独核对外置路径、原提交、环境与依赖。不要把离线签发材料交给工作台。隔离演练应断开旧运行目录，重新登录，比对完整修订、图片预览、审计链和导出台账。合成环境通过不证明真实账号、云端和既有导出包可恢复。

````

原路径 `docs/development/team.md`，现见[快照制作](docs/development/team.md#协作列表与恢复演练)。

````text
3. `sessions` 和 `gallery_staging` 仅建结构，恢复后均须为空。新库自行维护平台元数据和迁移记录。用 [SQLite 备份接口](https://www.sqlite.org/backup.html)从已停写的本机合成库制作一致、独立的源快照。不能只拷主文件而遗漏预写日志，也不要误选 `metadata.sqlite`。含会话的核对副本只用于隔离比对。正式备份应独立加密、异地保存，解密途径与备份分开保管，另行核对身份服务和账户找回能力。
````

原路径 `docs/development/team.md`，现见[恢复核对](docs/development/team.md#协作列表与恢复演练)。

````text
`TEAM_RECOVERY_MATCH` 表示两份副本的应用结构一致，快速检查、外键、临时表、持久表逐值及类型、成员和申请相对顺序、修订连续性、稿件图片归属、图片长度与摘要、问卷分段核对通过。站长记录须符合[登录服务](../../src/workbench/teamAuth.ts)要求的固定编号与身份摘要格式。仍须人工核对身份服务绑定，在隔离环境打开图片，抽查历史修订、授权、反馈、回执和署名。验证真实人员登录和找回能力需要单独安排。
````

原路径 `docs/development/team.md` 中以「复测时在本机模拟发送前中断」开头的条文已收录在下方首次快照。依据[核对操作](src/workbench/components/TeamDesk.tsx)和[图库权限读取](src/workbench/teamGalleryDesk.tsx)的本机联测，区分申请核对和附带权限查询，现见[写入回执和断网恢复](docs/development/team.md#写入回执和断网恢复)。

## 2026-12-22 工作台恢复范围与目录说明

在 [47cf3c6](https://github.com/Kaga33/safecar-atlas/commit/47cf3c6) 对应的本地整理稿上逐项核对。按[团队迁移](src/workbench/teamBuild.ts)和独立合成恢复结果补齐[十张持久表与未结稿检查](docs/development/team.md#协作列表与恢复演练)，保留问卷与图库授权、图片和回执。原五表说明会漏项。依据[现有排序](src/utils/carFilters.ts)和[公开范围](src/utils/catalogVisibility.ts)修正[主站说明](docs/development/site.md)及[项目介绍](README.md)。新增[本机恢复边界](docs/development/workbench.md#本机写入与中断恢复)与[任务入口](DEVELOPMENT.md#任务索引)。没有调整正式数据或审批范围。

原路径 `docs/development/team.md` 中以“- 演练仅使用合成资料…”开头的原文已在下方首次快照保留。

原路径 `docs/development/site.md`，本地整理稿。

````text
1. **默认推荐序权重规则**：`sortBy: 'default'` 采用确定性分层排序（不再单纯依赖 JSON 顺序）：
   - 第一层（核验与共创层级）：`community-verified` 且来源为 `community-submission` 或含真实 `contributors`（最高） > 其他 `community-verified`（次之） > `unverified`（垫底）；
   - 第二层：`pinPriority` 降序 → 已核验车型证据层级（有碰撞测试成绩 > 无实测但双预紧/电机预紧安全带 > 无实测但已确认预紧限力（含机构未细分） > 无实测且未确认预紧）→ 同一证据层级内「避坑预警（`warning`）」沉底 → 主碰撞测试成绩分值降序（`C-NCAP / Euro-NCAP` 按 `stars × 110 + overallRate` 计分，与 `C-IASI` 拉齐跨机构量纲，使 5★ 位于 C-IASI 核心全 G 之后、中差成绩之前） → `CONSENSUS_WEIGHT[consensusLevel]` 降序 → `verifiedAt` 降序 → `cars.json` 原始索引升序。
````

原路径 `README.md`，本地整理稿。

````text
面向汽车安全交流群的纯静态车型碰撞测试查分、硬件规格拆解、群内共识避坑与多车横向 PK 工具。
````

原路径 `README.md`，本地整理稿。

````text
- **去主观打分与核验闸门**：用「群内共识徽章」（安全标杆 / 稳妥推荐 / 慎选低配 / 避坑预警 / 待核验）与客观硬核标签替代主观打分；默认仅展示**群友/人工已核验车型**，未核验底表车型标中性灰「待核验」并折叠进底部加载区（搜索命中时可一键展开）。
- **收录范围**以国内新车选购为准。已确认国内停售的车型退出公开目录。待核验车型至少保留一份中保研、中汽测评、IIHS 或 Euro NCAP 报告才展示。已核验且暂无实测的车型保留硬件资料。列表按每页 24 台加载。
````

原路径 `README.md`，本地整理稿。

````text
- **默认推荐序**先按核验与共创情况分层。同层依次考虑置顶权重、证据层级、避坑预警、主成绩、群内共识和最近核验日期。推荐序不代表跨机构安全排名。
````

## 2026-12-22 同步主线与整车核验规则

原路径 [DEVELOPMENT.md](https://github.com/Kaga33/safecar-atlas/blob/3a34594/DEVELOPMENT.md) 的原文已收录于下方首次快照。第 2、4 节的图片、前后排安全带条文与第 5 节的排序、构建条文，按 [#102](https://github.com/Kaga33/safecar-atlas/pull/102) 和 [#103](https://github.com/Kaga33/safecar-atlas/pull/103) 更新为[字段与图片](docs/development/catalog.md)、[主站展示](docs/development/site.md)。原有专项限制保留，依据 [#104](https://github.com/Kaga33/safecar-atlas/pull/104)、[#105](https://github.com/Kaga33/safecar-atlas/pull/105) 补充[独立整车核验](docs/development/approvals.md#整车核验与单车签发)。[任务索引](DEVELOPMENT.md#任务索引)新增入口。

---

**2026-12-20 首次归档**　[原始规范](https://github.com/Kaga33/safecar-atlas/blob/3a34594a32d0be7f0909aaad22c3c5afefd50d44/DEVELOPMENT.md)从下一标题开始逐字保留。同期记录见[交接归档](docs/HANDOFF-ARCHIVE.md)。

<!-- 2026-12-20 | 3a34594a32d0be7f0909aaad22c3c5afefd50d44:DEVELOPMENT.md | UTF-8 LF | SHA-256 0dd10c88c822566b9c11d25cb92c8327b859e67302aad7fc875ab39f54f106a5 -->

# 车安图鉴（safecar-atlas）开发与数据录入规范

> 本文档面向后续新对话维护代码、迭代视觉与日常向 `src/data/cars.json` 录入/更新车型数据。视觉与交互边界请同步遵守 [DESIGN.md](./DESIGN.md)。

---

## 1. 技术栈与项目目录架构

- **核心技术栈**：React 19 + TypeScript 5.8（严格模式）+ Vite 6 + Tailwind CSS v4。公开主站为纯静态构建，启用本机工作台时另需回环后端。
- **常用命令（Windows PowerShell 注意使用 `npm.cmd`）**：
  - `npm.cmd run dev`：启动本地 Vite 开发服务
  - `py -3 -I -B -X utf8 scripts/validate_cars.py` 在 Windows 上直接执行全库数据与核验检查，使用与 `npm run validate` 相同的脚本。
  - `npm.cmd run typecheck`：执行 `tsc --noEmit` 类型检查
  - `npm.cmd test` 运行 Vitest，覆盖检索、PK、URL、硬件与碰撞展示、字段证据和工作台前端。各阶段实测数量见[交接记录](./docs/HANDOFF.md)。
  - `npm.cmd run build`：执行 `tsc --noEmit && vite build` 生成 `dist/`。没有正式版本目录时主站构建无需 Python。存在 `src/data/versions.json` 时须按 7.10 调用隔离的 Python 3 生成版本快照。

Windows 命令遵循 [AGENTS.md](./AGENTS.md)，在对应工作树根目录使用 `npm.cmd` 和 `py -3 -I -B -X utf8`。下文以 `python` 开头的示例用于说明其他环境下的参数。隔离模式不会自动加载脚本同目录的模块。对依赖同目录模块的备份、采集及抓图脚本，可在已核对的工作树中显式指定 `scripts` 目录。例如只查看备份帮助时使用以下命令。

```powershell
py -3 -I -B -X utf8 -c "import runpy,sys; sys.path.insert(0,'scripts'); runpy.run_module('backup_catalog',run_name='__main__',alter_sys=True)" --help
```

### 目录与文件职责
| 路径 | 职责说明 |
| --- | --- |
| `src/types/car.ts` | 核心领域模型（`CarModel`、`CrashTestRecord`、`SafetyHardware`、`SafetyProfileV1` 等）与中文枚举字典 |
| `src/data/cars.json` | 唯一车型数据源（当前 `version: "2.0.0"`，默认推荐序见第 5 节第 1 条） |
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
| `public/images/cars/` | 主站车型参考图，按公开目录引用打包 WebP。图片来源与许可另行核对 |
| `public/images/evidence/<car-id>/` | 审核通过的群友实拍/白车身证据图（去水印、去 EXIF、转 WebP，详情抽屉缩略图+Lightbox 展示） |
| `scripts/catalog_guard.py` | 阶段 0/03/05 可信版本快照、结构差异比对、高风险阻断与离线 Ed25519 审批验签引擎（纯标准库） |
| `scripts/backup_catalog.py` | 可信提交公开白名单（`allowed()`）、仓外备份归档与隔离恢复演练脚本（纯标准库） |
| `scripts/candidate_output.py` | 机构采集与抓图脚本统一的仓外隔离候选目录输出模块 |
| `scripts/approval_policy.json` | 阶段 03-C 人工审批策略。现有登记只覆盖第 7.5 节的两项中保研勘误 |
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
  - 官网报告未披露的硬件/价格字段必须标记为 `"待核实"` / `"unknown"` / `"未知（待群友补充）"` / `null` / `0`。历史脚本可能使用 0 或 false 占位，不可视作明确结论。报告定位或成绩核对通过，仍须查清国内年款、送测与最低配的差别。维护者逐项核实后才可录入，禁止由脚本或 AI 代作人工共识、填写核验日期或提升核验状态。
  - **多车型配置表**应同时核对完整表头、目标列、行名和图例。先确认年款、动力、配置及座位数，特别留意同名普通版和 Pro 版、置顶列、选装包。网页复制或 PDF 文本提取可能丢失标配圆点、勾选及分栏。回看原页，避免把相邻列的横线当成本列结论。无法对应时保留待核实。
  - **证据的适用范围**。车辆认证表用于核对型号，分项测试图标用于核对哪款车参加了哪个项目。气囊安装位置不能直接折算总数。安全带未系提醒、预紧、限力、驱动方式与动态锁舌分别查证。保留手册的「视装备而定」等条件，不能把单个座位或版本的结论扩大到全车或全系。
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

## 4. 车型参考图与证据图

1. **存放与命名**。封面使用 `public/images/cars/<car-id>.webp`，证据图按车型保存在 `public/images/evidence/<car-id>/`。主站构建只接受规定路径的 WebP。资料中的路径以 `/images/` 开头，缓存版本参数保留。原始附件和许可材料留在仓外。
2. **来源与适用范围**。在仓外按文件记录原始页面或原件出处、访问日期、图片摘要、对应年款和配置、可用范围及其依据。分别核对展示、处理、署名和车标使用条件。视频编号、提交记录、资料来源徽章和白底外观均不足以单独确认图片许可。保留历史图片和原始出处。需要授权的素材先核对使用条件，勿以去水印代替授权。版本、车系或车型不同须分别确认，历史款不能用搜索默认返回的最新款代替。
3. **展示与降级**。白底左前 45° 参考图保留纯白四角和车身留白，建议画幅 `600×400`。已有参考图通过 `mix-blend-multiply` 与方格底色融合。无图或加载失败显示「通用轮廓示意」。原创白银灰工程示意稿待另行核准，不能冒充实车图。不要求成员找图或实拍。
4. **图片候选脚本**（`scripts/fetch_car_images.py`）。只整理仓外候选，按第 7.2 节核对。涉及正式图片的变更须与代码和文档隔离，遵守目录保护规则。
   - **运行环境**：Python 3.10+，依赖 `httpx` 与 `pillow`（脚本头部已声明 PEP 723 依赖）。
   - **抓取策略（三源分级 + 子车系校验）**：
     - **有驾主源**：预热会话 Cookie 后搜索 SSR 页面 `window.__INITIAL_STATE__.search.aladdin`，自动展开 `BRAND_SEARCH_ALIASES` 品牌全称别名（如 `昊铂` → `广汽昊铂`、`大通` → `上汽大通MAXUS`）；并通过 `_aladdin_title_matches` 校验命中卡标题是否真正包含目标子车系，若父车系覆盖子车系（如 `朗逸新锐` 命中 `大众朗逸`）则拒绝误用父系官图，自动下钻 `/pic/s-<series_id>` 与 `/m-<mid>` 检索在售最新车款无水印原图。
     - **汽车之家透明图备用**：通过 `AjaxIndexCarFind` 精确匹配完整车系/子车系（不回退父车系，跳过 `96x96` 品牌标）并自动将 4:3 透明图居中裁切规整为 `600×400` 白底 WebP。
     - **Bing CN 兜底**：过滤图库水印/无关域名并校验结果 `t` 标题关键词相关性。
   - **防风控与容错**：复用 `httpx.Client` 会话，默认单车间隔 `2.0–4.5s` 随机延时（支持 `--delay-min` / `--delay-max` 调参）；仅在内存转换图片，指定隔离目录才写候选，已移除正式目录检查点；遇 `403`/`429`/`5xx`/网络超时按指数退避最多重试 2 次，单车失败仅跳过并打印原因，不中断整体流程。
   - **图片处理与非白底提醒**。过滤动图、竖图、过小图（低于 `400×220`）及异常宽高比（超出 `1.1–2.6`），通过 `alpha_composite` 铺白底，最大宽度 `800px` 等比缩放，以 `quality=85` 保存 WebP。四角像素检查（`min(rgb) < 245`）仅供筛查，仍需人工核对车型、画面与可用范围。
   - **Windows 下查看参数**。在项目根目录运行下方只读帮助。指定 `--id` 可定位单车，`--source` 指定来源，`--limit` 限制数量。默认跳过已有图，`--force` 重新生成候选。使用 `--candidate-dir` 时指定独立仓外目录，不将候选目录复制进正式目录。

     ```powershell
     py -3 -I -B -X utf8 -c "import runpy,sys;sys.path.insert(0,'scripts');runpy.run_path('scripts/fetch_car_images.py',run_name='__main__')" --help
     ```

5. **静态图片缓存**。`public/images/` 下的静态图片不带文件名哈希。[edgeone.json](./edgeone.json)、[public/_headers](./public/_headers) 和 [vercel.json](./vercel.json) 为 `/images/*` 配置 `Cache-Control: public, max-age=0, must-revalidate`。同名替换涉及 `IMAGE_REPLACED` 保护，不能直接覆盖。将来如有获准的图片更新流程，还须核对文件名和查询版本（例如 `?v=2`），并检查浏览器和边缘缓存实际返回的文件摘要。

### 跨车共用图片

`src/config/publicCatalog.ts` 只在公开车型范围内，对可展示的证据图按文件内容计算 SHA-256。不同车型编号对应相同文件内容时，在公开虚拟模块中单独导出涉及的图片地址。原始目录、图片、版本参数、图注和核验状态不变。文件路径复用原有白名单和符号链接检查，打包采用比对时读取的同一份证据图字节。浏览器无需为判断共用关系额外下载证据图。

「跨车共用」只反映图片内容相同。同一车型内多次引用、标题相同或源自同一视频均不单独触发此提示。拼图逐块核对车型，带星号的说明回查完整脚注。只做字节比对，裁切、重编码或外观近似的图片仍需另核。未出现提示也不能证明图片独立或适用于全系。

---

## 5. 核心前端逻辑与避坑约定

1. **默认推荐序权重规则**：`sortBy: 'default'` 采用确定性分层排序（不再单纯依赖 JSON 顺序）：
   - 第一层（核验与共创层级）：`community-verified` 且来源为 `community-submission` 或含真实 `contributors`（最高） > 其他 `community-verified`（次之） > `unverified`（垫底）；
   - 第二层：`pinPriority` 降序 → 已核验车型证据层级（有碰撞测试成绩 > 无实测但双预紧/电机预紧安全带 > 无实测但单预紧安全带 > 无实测且无预紧）→ 同一证据层级内「避坑预警（`warning`）」沉底 → 主碰撞测试成绩分值降序（`C-NCAP / Euro-NCAP` 按 `stars × 110 + overallRate` 计分，与 `C-IASI` 拉齐跨机构量纲，使 5★ 位于 C-IASI 核心全 G 之后、中差成绩之前） → `CONSENSUS_WEIGHT[consensusLevel]` 降序 → `verifiedAt` 降序 → `cars.json` 原始索引升序。
2. **未核验车型默认折叠机制**：
   - 首屏默认只展示 `verificationStatus === 'community-verified'` 车型（按 `PAGE_SIZE = 24` 分页）；
   - 页面底部【加载更多】区域统一承担折叠 `unverified` 底表职责（支持展开 +24 台、展开全部与一键收起）；
   - 当用户检索词仅命中待核验底表时，空状态提示「已核验车型中暂无匹配 · 待核验底表中找到 N 台」并提供一键展开。
   - 分组计数只读 `verificationStatus`。待核验车型的最低配气囊数与原注需就近标明待复核。原始数据、核验状态与报告来源分别保留。
   - [动力展示](src/utils/carFilters.ts)仅对待核验且有国内官方实测链接的档案检查送测配置。纯电档案出现独立排量标记（如 2.0T）时，提示「动力待核实」，从纯电筛选的确定结果移到资料不足列表，不另判燃油或混动。混动档案有纯电送测版时提示版本范围。禁用车名片段、海外报告或纯电续航字样判定动力。
   - [中汽测评分项](src/utils/crashReportDisplay.ts)沿用原始 `pedestrianRate` 数值，2021 版标「行人保护」，2024 版标「弱势道路使用者（VRU）」。未识别的规程提示待核实，不按测评年份猜测。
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

### 官网顶部的两项更新日期

主站构建时，[日期插件](src/config/publicDates.ts)沿当前提交的第一父提交历史，分别查找下列文件最近一次进入该分支的变更。官网以合入主线的日期为准，统一按北京时间显示。结果同时写入首屏 HTML 和 React 页面，访客不额外联网查日期。

- **网站更新**涵盖主站源码、入口、构建配置、静态响应头和版本快照生成脚本。仅修改文档、测试、工作台源码或车型资料时不改变此项。
- **车型数据更新**只跟随 `src/data/cars.json` 与可选的 `src/data/versions.json`。在售筛选属于网页规则。候选稿、未发布的编辑和整车核验进度不作为时间来源。保留原始目录中的 `updatedAt`，无需为页面日期改写资料。
- 本地使用完整检出。单独解压的源码或不完整历史显示「暂无记录」，不使用当前时间或文件修改时间。EdgeOne 发布若为浅克隆，先补齐当前提交的历史，再用 `ATLAS_REQUIRE_DATES=1` 构建。任一日期无法核实时暂停本次发布并核查构建日志。发布后核对首页两处 `time`、启动前后日期和搜索框位置。

发布后从正式域名分别请求首页、`/index.html` 和首页引用的带摘要文件名。检查脚本和样式的内容类型、文件摘要及按需加载的版本查询。平台切换时，未命中的静态路径可能经单页回退返回状态为 200 的首页 HTML。此时等节点同步后用新浏览器上下文复测原地址，直到响应与发布包一致再验收。

### 5.1 公开目录和在售范围

**慢网首页。** [首页](index.html)在车型数据和应用脚本就绪前提供原生输入框，只有根路径且没有查询参数时启用。[主入口](src/main.tsx)在同一次渲染中把当前关键词传给筛选器，等候正在进行的输入法选字并恢复焦点和选区。加载较慢时只提供手动重试，不持久化搜索词。[构建插件](src/config/publicCatalog.ts)复用在售规则和默认排序，只从首张已核验卡片取得同源封面，路径与版本参数须符合白名单。直达链接不预取默认图，不要写死车型编号。

**首屏样式。** 生产构建只有在识别到内置首屏及唯一同源入口样式时才会把原路径交给首屏脚本。先启用输入，再请求一次完整样式。其他结构沿用原加载顺序。应用入口通过根元素的 `--bg-canvas` 确认主题生效，重命名设计变量时同步维护。测试应覆盖脚本先到、样式先到、两者均慢、缓存命中和单项失败。记录首次可输入和目录就绪两个时间，不把模拟结果当作真实运营商速度。

分别观察首页响应、首次内容绘制、目录可用时间和首图传输。冷启动与复访分开记录。模拟数据包延迟、脚本失败、中文输入、失焦和旧链接。检查图片不重复下载，工作台和主站仍隔离。静态页优化只能影响连接建立后的体验，无法说明目标网络是否能到达工作台。

原始档案仍以 `src/data/cars.json` 为准。备份、校验、团队基线摘要和已有申请继续使用原档案。主站构建与工作台新申请选车共用[收录判断](src/utils/catalogVisibility.ts)。

- 在售人工投稿经站长采纳、按数据变更流程建档后，使用 `verificationSource: community-submission`。无报告也可收录，保留空的 `crashTests`。未核验且没有报告的历史批量记录仍隐藏，不能只凭致谢或资料来源标签推定人工投稿。停售规则优先。仅有海外报告也算有报告，仍须展示市场差异。
- 人工复核完成的车辆可按既有保护流程进入已核验组，无碰撞报告本身不阻止整车核验。须区分稿件采纳、逐项复核和整车核验。配置范围、核验依据、必填字段、独立审批与签发条件见下文。不得将投稿、配置表或同名旧车的成绩当作该车测试，也不得自动更改核验状态。
- 国内正常新车销售已结束的车型按具体档案编号退出，核对车系、动力和版本。区分在售、停产在售和已停售。单店缺货、海外销售、旧测评年份或网页暂时不可用均不足以确认国内停售。来源有分歧时先保留。恢复销售时按同一标准复核，另售的接替车型不能沿用老车成绩或核验状态。
- [主站构建](src/config/publicCatalog.ts)只输出公开条目、它们引用的封面和证据图以及 `_headers`。原图版本参数保留，文件去重。原始车型与图片不删除，历史报告不改挂。此前已物理清退车型的同步黑名单仍按第 5 节第 4 条执行。后续核对线上数据包时比较公开子集的完整记录、顺序及图片，不再用原始档案总数作公开总数。
- 旧分享链接与已存对比只保留有效编号。团队与本机工作台保留申请历史，旧申请仍要按原有权限和摘要核对。公开目录的筛选不授予发布资格。

**2026-12-18 国内新车复核**

| 档案范围 | 交叉核对入口 |
| --- | --- |
| 宋 PLUS DM-i 荣耀版 | [宋 PLUS 新能源报价](https://www.autohome.com.cn/5761/price.html)及[盖世汽车对购车目录的核查](https://auto.gasgoo.com/news/202601/8I70441541C109.shtml) |
| 红旗 HS7 燃油版 | [汽车之家](https://www.autohome.com.cn/4150/price.html)与[太平洋汽车](https://price.pcauto.com.cn/price/sg20462/)，不含 HS7 PHEV |
| 极石 01 | [汽车之家](https://www.autohome.com.cn/7302/price.html)与[太平洋汽车](https://price.pcauto.com.cn/sg29992/)，ADAMAS 另列 |
| 海豹纯电原车系 | [汽车之家](https://www.autohome.com.cn/6394/price.html)与[太平洋汽车](https://price.pcauto.com.cn/sg28011/)，不含海豹 06、07、08 |
| 理想 L7 | [汽车之家](https://www.autohome.com.cn/6949/price.html)与[太平洋汽车](https://price.pcauto.com.cn/sg29163/) |
| 海狮 07 EV | [汽车之家](https://www.autohome.com.cn/6851/price.html)与[太平洋汽车](https://price.pcauto.com.cn/sg30273/)，DM-i 另列 |
| 星纪元 ET 原车系 | [汽车之家](https://www.autohome.com.cn/7174/)与[太平洋汽车](https://price.pcauto.com.cn/sg29591/)均标已停售，[价格页](https://price.pcauto.com.cn/sg29591/price.html)列 2023 至 2025 款停售。星纪元 ES、星途 ET5 和 EX7 分开判断 |

星纪元 ET 曾因资料分歧保留。复查时从[旧车型页](https://www.exeedcars.com/xjy/et/)进入[预约试驾](https://www.exeedcars.com/driveTest/?type=et)，与[通用入口](https://www.exeedcars.com/driveTest/)对照，实际均只有 8 种选择，包含 ET5 和 EX7，没有星纪元 ET。[12 月 11 日的门店推广](https://auto.zol.com.cn/1282/12824475_all.html)指向 2025 款，不能证明 2024 款纯电 625 Pro 仍正常销售。结合两家平台的明确停售标识，本轮退出。是否有个别库存车未核实。后续如厂商恢复接单，按上述原则复核。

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
   py -3 -I -B -X utf8 scripts/import_survey_csv.py "../.safecar-atlas-survey-inbox/28964187_batch.csv"
   ```
   - **逐条独立展示与严格 CSV 校验**：按 CSV 逻辑记录逐条独立展示与保留证据（彻底禁止自动跨行/同人归并，空与纯空白昵称显示为「匿名群友」）。仅接受 `.csv` 文件（拒绝状态/锁文件别名与含悬空链接在内的符号链接），校验文件名前缀问卷 ID 与 `--survey-id`（必须为纯数字）一致；以 `csv.reader(..., strict=True)` 拦截未闭引号、非法字符、空表头与重复表头，物理空行与全空单元格行均隔离为 `CSV_BLANK_ROW`；一旦 CSV 含任何错列/少列行，除对该行零单元格回显（`CSV_EXTRA_COLUMNS`/`CSV_MISSING_COLUMNS`，防 IP/OpenID 泄露）外，全批进入潜在重复隔离模式（禁止任何正常行自动挂图与跳过）。
   - **精确 `car ID` 优先路由（完整 URL 屏蔽 + 最长标签与跨品牌短名冲突）**：先完整划分并屏蔽全部 URL 片段（含任意 `scheme://`、含半角冒号语境下的协议相对 `//host/...` 与站内相对路径 `/?car=...`，支持 `,`/`;`/`'`、成对 `[...]` 与 IPv6 并显式校验端口，安全捕获异常 URL），站外 URL 绝不触发 `ID:`/`car_id=` 声明，站内多参数或畸形 token 绝不截断；核验 Q2/Q3/Q5 标准剪贴板标签时统一 `+` 附近空白并在全目录执行最长车型前缀匹配（更长/更具体车型如 `哈弗 大狗 PLUS`、`小鹏 P7 +` 命中即判冲突），剥离 Q2 显式年款后清理残留空括号并检出跨品牌独立短名冲突（如 Q2 `007` / `007（2024款）` 与 Q3 显式 `ID: dongfeng-epi-007-2024`）、双向长短车名冲突及 Q2/Q3/Q5 显式年款冲突（不以 `car.id` 尾缀年份为准），任一冲突均置空 `targetCarId` 禁止回退模糊匹配；正文做 Markdown 防注入转义，路径与代码片段采用 CommonMark 无损多反引号代码跨度（完整保留含反引号文件名）。
   - **单次不可变读包、独占创建落盘与全局冲突隔离**：扫描 CSV 父目录查找同问卷 ZIP 与竞争 CSV 时直接使用 `os.scandir`，遇 `PermissionError`/`OSError` 直接阻断中止（绝不静默当成无附件继续）。显式 `--attachments <zip>` 带异问卷数字前缀直接拒绝；省略时仅自动接受精确同 `stem` 或明确分卷后缀（`_partN`/`.partN`/`_volN`/`(N)`）且与同目录其他 `.csv` 无竞争的 `<survey_id>_*.zip`，其余全部列为 `UNCONFIRMED_BATCH_ZIP` 阻断推进。每个源 ZIP 先校验符号链接与体积上限，**单次流式分块读入受限不可变 `bytes`**，对同一份不可变字节流计算 SHA-256 并经 `io.BytesIO` 执行全部成员安全检查（优先于目录条目拦截 `ZIP_STORED` 声明/存储体积不一致、目录条目零负载校验、Zip Slip、NUL 含 `orig_filename`、盘符/UNC、Windows 非法字符 `<>:"|?*` 与全套保留名含 `CONIN$`/`CONOUT$`/上标 `COM¹⁻³`/`LPT¹⁻³`、符号链接、条目数上限与真实流式解压字节上限）。预览/标记落盘时在收件目录的 `attachments/` 下新建 `mkdtemp` 独占子目录并以独占创建（`"xb"` / `O_EXCL`）写入成员（绝不覆写既有外部文件）；**单独 `--cleanup` 纯内存核验零落盘、不创建新解压目录也不新建多余锁文件**。按规范化真实路径 `sourceId` 全局汇总冲突并转入「待认领证据」；精确白名单 Q4 附件列原始文本及含 `[]`/逗号/矩阵参数的完整 URL 纳入指纹并与本地图并存展示。确认变更清单后再人工写入 `cars.json` 与 `public/images/evidence/<car-id>/`（去水印、裁除多余 App 界面、去 EXIF 转 WebP）。
4. **歧义绝不脑补，跨进程状态防重、只读清理清单与统一退出码契约**：
   - 未写明 DLT 的统一填 `"unknown"`；未写明 AEB 标配或指导价的按 `false` / `0` 并在备注写明「待核实/待补充」。
   - 入库并核验确认无任何结构化阻断项后，执行状态标记并按需生成只读待人工清理清单：
     ```bash
     py -3 -I -B -X utf8 scripts/import_survey_csv.py "../.safecar-atlas-survey-inbox/28964187_batch.csv" --mark-processed --cleanup
     ```
     锁文件（`.processed_ids.json.lock`）与状态文件（`.processed_ids.json`）均通过统一的内核防跟随打开流程（Windows 使用 `CreateFileW(..., FILE_FLAG_OPEN_REPARSE_POINT)` 与 `GetFileInformationByHandle` 校验非重解析点、非目录、硬链接数 `nNumberOfLinks == 1` 且打开前后句柄身份一致；POSIX 使用 `O_NOFOLLOW` 与 `lstat`/`fstat` 比对），严格拦截悬空/有效符号链接、重解析点/目录联接与硬链接，锁文件零写入字节。`--mark-processed`、`--mark-processed --cleanup` 及磁盘已存在锁文件时的单 `--cleanup` 均在**首次读取状态前**即取得同一个跨进程互斥锁并持续复用至最终合并输出 `flush()` 完成：先读取并解析输入，随后二次复核源 CSV 快照、已消费 ZIP、显式目录清单及父目录完整 CSV/ZIP 批次归属集合，重读 `.processed_ids.json`（拒绝重复 JSON 键）逐条核验全部计划跳过记录与待标记记录的双摘要；原子写入状态在 Windows 上通过内核独占句柄完成（`CreateFileW` 以 `CREATE_NEW` 与 `dwShareMode=0` 独占创建、`WriteFile` + `FlushFileBuffers` 刷盘、`SetFileInformationByHandle(FileRenameInfo)` 按句柄原子提交；写入/刷盘/提交任一步失败均用 `FileDispositionInfo` 仅按句柄安全回滚并检查其返回值，极端刷盘中断或句柄回滚同时失败时向 stderr 告警并可能残留未提交临时文件，但历史状态与外部文件不受影响且绝不按路径删除外部文件；POSIX 使用 `0o700` 私有暂存目录 + `fsync` + 身份校验后 `os.replace`），提交完成后在同一锁内**强制重读磁盘状态文件**验证全部历史保留与新记录双摘要均已真实落盘。旧版裸编号状态在预览时提示人工复核（不静默跳过），仅在无阻断项且执行 `--mark-processed` 时迁移为 v2。传入 `--cleanup` 时**不执行任何文件删除**：仍在同一锁内复核本次自建解压子目录身份未变、未越界且无外部新增文件（如 `keep.txt`，路径比较按平台大小写规则规范化），复核全部输入源与下载候选副本并再次重读磁盘状态双摘要，最后在持锁状态下将确认回执与只读「待人工确认清理清单」合并为单次最终输出并 `flush()` 后方释放锁（单 `--cleanup` 在磁盘无锁文件时继续保持零落盘并在合并写出前再次重读核验状态；若状态已写入后检测到源或目标漂移，则撤销清理清单、在 stderr 明确提示并返回退出码 `1`）；显式传入 `--browser-downloads` 且目录无效、为链接或遍历/读取失败时直接返回退出码 `1`（排除与源目录重合或跳过同名异内容文件仍正常退出 `0`）。统一退出码：`0` 预览无阻断或状态写入/只读清理清单核验完成；`1` 输入/路径/问卷 ID/CSV/状态/附件/目录遍历或 `--browser-downloads` 读取失败/链接与硬链接拦截/锁 `OSError`/stdout 短写或返回 `None`/落盘重读失败/TOCTOU 漂移错误；`2` 策略安全阻断（存在阻断项如重复号/空行/错列/待认领/异批 ZIP/空包、并发状态漂移/冲突、未标记记录或未迁移旧裸编号执行 `--cleanup`、无 `csv_path` 执行 `--cleanup`）。

### 6.2 发布前四组硬性验收标准（`scripts/validate_cars.py`）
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
     py -3 -I -B -X utf8 scripts/validate_cars.py
     npm.cmd run typecheck
     npm.cmd test
     npm.cmd run build
     ```
   - 若调整了交互组件或新增实车图，启动 `npm.cmd run dev` 在 **桌面端 `1440×900`** 与 **移动端 `390×844`** 实测横向溢出、底表折叠、抽屉和 PK 弹窗。涉及版本查询或工作台时，另按 [DESIGN.md](./DESIGN.md) 做同车同宽复核，分别记录操作结果与视觉结论。
   - **CI 与线上发布（EdgeOne Pages）**：推送 `main` 或发起 PR 时由 [.github/workflows/ci.yml](./.github/workflows/ci.yml) 执行版本差异检查、保护回归测试、`validate_cars.py`、`typecheck`、`test` 与 `build`；既有 EdgeOne Pages 自动构建配置按 `npm run build` 规划。引入正式版本目录前须按 7.18 验证 Python 环境并解决自动发布早于验收的问题。若修改 `edgeone.json`，提交前执行 `edgeone.cmd validate` 确认无报错；若原地覆盖替换了已发布的 `public/images/` 图片，同步在 `src/data/cars.json` 递增 `?v=N` 以穿透已有缓存。

## 7. 阶段 0 数据保护

### 7.1 版本对比

从仓库根目录运行，使用 Git 和 Python 3.10+。保护工具只依赖标准库。将下列命令中的 BASE 替换为经确认的完整 Git 提交。检查已提交的分支时不要把当前分支 HEAD 当作变更前版本。

```text
py -3 -I -B -X utf8 scripts/catalog_guard.py snapshot BASE
py -3 -I -B -X utf8 scripts/catalog_guard.py snapshot BASE --full
py -3 -I -B -X utf8 scripts/catalog_guard.py compare BASE
py -3 -I -B -X utf8 scripts/catalog_guard.py compare BASE HEAD --json
py -3 -I -B -X utf8 scripts/catalog_guard.py verify BASE
py -3 -I -B -X utf8 -m unittest discover -s scripts/tests -v
py -3 -I -B -X utf8 scripts/validate_cars.py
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

无法确认分页完整、没有有效评级、选定范围无结果或有采集失败时不生成正常清单。无清单的残留图片视为不完整，脚本不会删除这些文件。问卷脚本不属于这四个脚本。

**中汽测评与海外报告的只读核对**

- `scripts/sync_cncap.py` 和 `scripts/sync_overseas.py` 只把观察值放在 `audit.observations`。三个机构脚本都原样保留 `proposedCatalog`，包括历史报告、排序、链接、署名、核验与日期。禁止直接复制候选入库。
- 看 `reportKey`、`existingOwnerCarIds` 和 `comparisons` 判断已有归属及哪些可比字段有差异。`mappedCarId` 只供查找，不能据此建车、归并同名车、推断在售或转移国产差异说明。同一海外报告可能对应两台国产车，按各自映射分别核对。`reviewReasons` 为空也不代表已人工核验。
- `counts.compared` 是本次实际比较的既有车型与报告关联数。`audit.unobservedAssignments` 中是所选机构未覆盖的历史关联，包括限量、停售名单、年份或映射范围之外的项目。存在未覆盖项时 `incomplete=true`。未覆盖不等于删除，不能只看 `missingAssignments`。
- C-NCAP 对照详情编号、年份、规程、送测配置和三个分项。原始动力、排量与配置保存在 `sourceEvidence`。不要用车名子串推断动力。纯电档案关联正排量送测车时标出 `ev_with_reported_displacement`，需查公告型号与对应年款原厂表。安全配置图的勾选只支持列出的送测配置及座位，不能推断全系最低配、座位以外的覆盖或预紧器驱动类型。
- 海外映射按最终路径和页面声明地址核对。IIHS 保留美规年款和评级行，不能代替国产实测。Euro NCAP 核对列表与报告页年份、星级及分项。2026 版四项按来源名称保存，`four_pillar_protocol` 提醒逐项核对。旧字段形状不同也会触发 `report_fields_differ`，不能单凭此标志判定分数有误。

**中保研安全同步契约（阶段 1A-PR2）**

- 评级总表的制造商列兼容“生产企业”和官网使用的“生产厂家”。按列名解析，未知列、重复角色和行宽不符仍须停止。仅检查总表不代表已逐份审核详情或证明上游没有缺报。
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
py -3 -I -B -X utf8 scripts/backup_catalog.py backup BACKUP_ROOT --ref BASE
py -3 -I -B -X utf8 scripts/backup_catalog.py restore-check BACKUP_FOLDER --ref BASE
```

BACKUP_ROOT 为仓库外本地目录。第二条命令使用第一条输出的新目录。只归档可信提交中的已允许项目文件。遇新增文件类型，先人工检查允许清单。归档不含 Git 历史、未提交修改、私人资料目录、运行依赖或云配置。代码内不得包含密钥。另行保存可信提交和归档摘要，同盘备份无法应对整盘损坏。

创建前检查正式 JSON、验证器、黑名单和引用图片。`ARCHIVE_CREATED` 只说明归档创建成功。运行 `restore-check` 后，`ARCHIVE_VERIFIED` 表示归档和解压文件摘要校验通过，`RESTORE_PASS` 表示记录、图片及目标版本验证器也已通过。

演练从指定可信 Git 对象核对归档、路径、逐文件摘要和完整记录，在独立临时目录验证通过后才执行目标版本原有校验器。演练需要可信 Git 对象，归档本身可独立取回源码。不要对不可信提交运行恢复演练。实际恢复使用独立恢复分支和经过审批的恢复 PR，禁止覆盖工作区或改写历史。

### 7.4 发布边界

CI 仅取只读仓库权限。面向 main 的 PR 比较 base SHA 与候选合并结果，main push 比较 before 与 after。非祖先、缺少历史或缺少可信保护程序会失败。首次从 `9827e9c` 引入时只允许指定保护工具、采集脚本、工作流及文档变更，必须人工审查。后续由基础提交提供独立 Python 程序，不读取候选基线文件。禁止保护程序或工作流与正式目录数据同改。

控制工作流本身仍受候选 PR 影响。保护逻辑单独变更时需要独立审查，当前警告不强制审批。负责人需在平台启用 main 保护、必要检查及工作流审查，限制绕过与直接部署。push 后的 CI 无法撤回已触发的 EdgeOne 发布。检查生产部署 Commit、构建配置及产物摘要。平台历史产物可用时优先恢复已验证版本，否则走恢复 PR。

07-B.4 为 `src/data/versions.json` 单设隔离检查。该文件一旦变更，PR 或主线推送的整个差异只能包含它，禁止与下列普通数据路径同时修改。当前仍阻断正式版本发布，详见第 7.9 节。

非初始化检查按变更范围隔离。普通数据 PR 或 main 推送一旦触及 `src/data/` 或 `public/images/`，全部改动仅可包含以下路径。

- `src/data/cars.json`
- `public/images/cars/<文件名>.webp`
- `public/images/evidence/<车型 ID>/<文件名>.webp`

文件名主体和车型目录仅使用小写英文字母、数字、短横线和下划线，不得使用测试目录。检查以不区分大小写的方式识别数据目录，再严格核对路径拼写。重命名按删除和新增两端检查。可在同一 PR 更新目录和新增规范图片，删除、替换等操作仍需通过基础版本比较。说明文字可写在 PR 描述中。代码、文档、响应头、审核规则、测试及配置等文件另提 PR。新增合法路径前单独审查工作流、备份允许范围和正反例测试，保持首次引入范围不变。

CI 用隔离、禁写字节码和显式 UTF-8 的 Python（`-I -B -X utf8`）执行可信基线比较、标准库保护回归和 `scripts/validate_cars.py`。离线测试在仓外 `$RUNNER_TEMP/test-venv` 中按 `scripts/requirements-test.txt` 和 `--no-deps --require-hashes --only-binary=:all:` 安装依赖，执行 `pip check`，验证 HTML 解析、WebP 编解码和 OpenSSH 签名能力。

- `scripts/tests` 的 `SCRIPTS_MIN_TESTS` 下限为 **310 项**。Linux CI 只允许跳过 Windows 专属的 `test_junction`。
- `workbench_server/tests` 使用同一隔离环境和运行器临时目录，下限为 **83 项**，禁止跳过和预期失败。
- 前端依次执行类型检查、Vitest 和构建。测试下限以 [CI 工作流](./.github/workflows/ci.yml) 为准，各次实际运行数量单独记在交接中，不将下限与实测数相加。
- 依赖哈希锁定只验证下载产物与锁文件一致。工作流、依赖锁文件、审批策略和可信公钥清单已纳入备份白名单，均需与正式目录数据分开交付。

### 7.5 高风险变更可信人工审批机制（阶段 03 PR-1）

高风险正式数据变更（触发 `catalog_guard.py` 阻断项，如已核验记录修改、批量安全字段改动、批量清空、安全字段删除或类型变化）默认拒绝，严禁通过放宽保护阈值、关闭保护程序、临时跳过 CI 或在候选 PR 内自声明 `approved=true` 绕过。

#### 当前登记与适用范围

先核对可信基线中策略的 `approvers`、公钥清单及比较器。策略列出可定义的范围，只有登记到审批人且通过对应规则校验的范围才可使用。登记基线 `d260b51` 使用 V1 策略，1 把 Ed25519 公钥具有以下三项专项权限。

| 已登记范围 | 允许核对的差异 |
| --- | --- |
| `ciasi-assist-note-correction` | 每批最多 8 台。仅限中保研报告 `details.additionalNotes` 中唯一的辅助安全得分率数值及允许的目录更新时间，不得更换评级、链接、报告或核验状态 |
| `ciasi-d19-1016-model-correction` | 只对应零跑 D19 中保研 1016 号报告送测型号中多出的一个 F。比较器固定更正前后目录摘要与字段值。已更正，不能复用于新目录或其他车 |
| `verified-config-20261219` | 仅限[三车配置更正](#三车配置更正专项规则)。轩逸 7 项、朗逸新锐 5 项、卡罗拉 2 项须与固定目录、完整差异、图片清单和十条有序依据一起匹配，不得拆分或追加 |

中保研登记及更正见 [#25](https://github.com/Kaga33/safecar-atlas/pull/25)、[#44](https://github.com/Kaga33/safecar-atlas/pull/44) 和[已完成的 D19 勘误](https://github.com/Kaga33/safecar-atlas/pull/45)。三车更正的[专项规则](https://github.com/Kaga33/safecar-atlas/pull/88)与[独立登记](https://github.com/Kaga33/safecar-atlas/pull/89)分开合入。两项通用范围均无登记审批人。正式版本签发无专用登记，保留 `VERSION_RELEASE_PENDING`。禁止将专项登记用于工作台、车型核验、指导价、其他安全配置或版本申请，也不得代替负责人离线签发。

#### 已核验车型的配置更正预查

从已独立核对的可信提交根目录运行 `scripts/review_verified_corrections.py`。参数依次为完整的已核对提交号和仓外核对单绝对路径。工具要求提交号等于当前 HEAD，从该提交读取目录、图片、登记表和校验规则。未提交的车型编辑不会参与。请勿在不可信分支上运行。Windows 示例中的变量分别由维护者指定。

```powershell
py -3 -I -B -X utf8 scripts/review_verified_corrections.py $trustedCommit $externalReviewFile
```

- 本机独立普通文件限 1 MiB，UTF-8 JSON。顶层只含 `schema`（固定为 `SafeCarVerifiedReviewV1`）、`baseCatalogSha256`（可信提交中的 cars.json 原始字节摘要）、`evidenceRefs`（沿用审批依据结构）和 `changes`。依据须为可复核、可引用的资料，避免在摘要中粘贴私有原稿。核对单和候选目录均留在仓外。
- 每项包含 `carId`、点分字段路径 `field`、原值 `before`、建议值 `after` 和对应的 `evidence` 编号数组。编号从 1 开始，每项至少一个，所有依据都须用到。仅在原键缺失时省略 `before`，显式 null 须原样记录。相同字段、父子交叉、未变化项、范围外字段、非有限数及布尔和数字混同均拒绝。
- 工具对照完整结构差异、配置更正范围、工作台字段类型及车型资源检查，只输出 `REVIEW_ONLY` 摘要。返回成功表示完成预查。仍须逐项核对依据、适用年款和原值。摘要中的候选目录使用规范化 JSON，正式审批另须核对实际 Git 文件字节。任何改动、基线推进或登记变化均须重新比对。
- 预查不会生成签发材料、写入正式目录或改变权限。采纳稿件不解除阻断。年款冲突、碰撞报告、价格、原始署名和核验状态均不进入配置更正。需要专项更正时，须先明确批准审批范围，单独登记，并由负责人离线签发。

#### 三车配置更正专项规则

`verified-config-20261219` 是已登记的单批范围。规则存在、负责人同意范围、登记审批人、离线签发和网站发布是不同步骤。比较器识别范围名称不会授予权限。不要以中保研登记或工作台的采纳记录替代本批授权。

- 上述预查的 `registeredApprovers` 统计通用配置更正登记。`fixedReview.matches` 单独核对本批核对单（含各字段的依据编号）与预演结果。`fixedReview.registeredApprovers` 仅统计专项登记。匹配成功且登记数为零时仍不能签发。仓外核对单按两空格缩进、UTF-8、LF 及末尾换行预演目录字节，摘要见 `previewRawCatalogSha256`。正式流程仍从实际 Git 提交读取。
- 单批范围限定为三个已核验档案的 7、5、2 处更正。策略只允许 `VERIFIED_FIELD`，限定八种字段路径，无额外信息项或目录元数据。制作材料及验签阶段均核对原目录与新目录的原始字节摘要、全部变动、独立结构差异、未变的图片清单与十条依据的完整有序内容。任何增减、跨车套用、价格或报告变化都不能使用本批范围。基线的目录内容一旦改变，须重新比对，不得自动刷新固定摘要。
- 本批已取得针对具体范围和现有公钥的登记授权。登记变更须单独提交，不能同时授权该次变更中的车型内容。后续签发绑定届时的基线提交、策略、候选字节及有效期。仅负责人在本机离线操作私钥。真实核对单、逐项对照、签名材料及可识别参与者的资料均留在仓外。

#### 第九代凯美瑞单车更正规则

`verified-camry-20261220` 只定义一次更正可以匹配的内容。新增规则不登记审批人，不授权签名，不改写在售档案。应从当次可信提交运行[只读预查](#已核验车型的配置更正预查)，核对 `camryReview.matches` 和 `camryReview.registeredApprovers`。前者要求逐项核对单（含依据分配）与正式差异预演均匹配，后者单独计数本范围的登记。原有 `fixedReview` 仍仅指此前三车批次，两个通用范围仍未登记审批人。

- 仅限 `toyota-camry-2024` 的 `hardware.airbags.curtainType`、`hardware.airbags.note` 和 `groupAdvice.oneLiner` 三项，三项一起复核。仅允许三条 `VERIFIED_FIELD`，不得出现附加字段、目录日期、顺序、图片或其他变更。制作和验签均核对前后车型文件的完整字节、规范差异、独立结构差异、图片清单和四条有序依据。目录或依据变化就停止，重新复核。
- 依据以[广汽丰田气囊布局](https://gcloudfile.gac-toyota.com.cn/library/CarComp/camry9.pdf#page=23)和[配置表](https://gcloudfile.gac-toyota.com.cn/library/CarComp/camry9.pdf#page=25)核对气帘。按[中汽测评](https://www.c-ncap.org.cn/evaluation/f5c3d0c569a3ff5ab10a741b4794e8bb)的 2024 年双擎 2.0HG 尊贵版记录，正面 50% MPDB 试验中前排假人「胸腹部」得 1.496/4 分。与[美国 IIHS 测评](https://www.iihs.org/ratings/vehicle/toyota/camry-4-door-sedan/2026)分开表述，不由钢材强度推定设计动机或柱碰结果。历史报告不变。
- 登记数为零时不能签发。登记须负责人单独批准，另走独立登记 PR。签发时只用届时的可信主线和候选提交，负责人本人离线保管和操作私钥。核对单、签名材料和身份留在仓外。不得自动提交、合并或登记回执。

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

以下两个通用范围为初始策略定义，目前均无登记审批人。策略与可信比较器同时限制路径，新增未定义字段、使用字段允许类型以外的值或把对象放入字符串数组都会拒绝。两个车身比例字段允许数字或 null，电池安全字段允许对象或 null。字段缺失、null、false 与 0 分别比较。两个范围均禁止车型增删和重排、图片、碰撞报告、链接、车型身份、核验历史、价格、介绍和关键词变化。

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
py -3 -I -B -X utf8 scripts/ai_extract_pipeline.py prepare D:\Temp\stage08-run

# 2. 使用 dsh 等本地离线工具逐题独立会话生成脱敏 JSON 答案，存入 D:\Temp\stage08-run\replay\<questionId>.json
#    再以默认离线模式执行闭合 Schema 校验与规则降级（单题失败自动转 manual_required，不中断整批）
py -3 -I -B -X utf8 scripts/ai_extract_pipeline.py run D:\Temp\stage08-run --model dsh-deepseek --adapter replay

# 3. 打包并独立复验脱敏只读候选包（Stage08CandidateBundleV1，<= 1 MiB，<= 200 条，全量 review.status="pending"）
py -3 -I -B -X utf8 scripts/ai_extract_pipeline.py pack D:\Temp\stage08-run --out D:\Temp\stage08-bundle.json
```

> 当前协作规则仅允许仓外离线提取。使用离线回放或手动录入，保持联网选项关闭。脚本提供的其他适配器不属于当前授权范围。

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
py -3 -I -B -X utf8 scripts/start_local_workbench.py --check

# 2. 一键同时拉起本地工作台后端（127.0.0.1:8787）与 Vite 前端（127.0.0.1:5173）
py -3 -I -B -X utf8 scripts/start_local_workbench.py
```

需要按提交隔离新工作时，给上面两条命令都附加 `--per-commit`。它与 `--runtime-dir` 互斥。仓库父目录下使用 `.safecar-atlas-workbench-runtime-<HEAD 前 12 位>`，兼容此前手工指定的同名目录。自检不创建目录。启动时核对数据库绑定的完整提交，向后端传入这个提交并在前端启动前复查后端回复与当前 HEAD。仅前缀相同不能复用运行库。每次提交变化（含纯文档更新）都可能进入另一个目录，不迁移草稿、附件或审核记录。切换提交前先完成手上的工作并停止服务，旧库保留给原基线。

需要双击启动时，可让仓外快捷方式调用同一脚本并附加 `--open-browser`。后端健康检查通过后，由 [Vite](https://v6.vite.dev/config/server-options#server-open) 绑定指定回环端口，再打开固定的 `/workbench`。端口占用时不改端口。不要把令牌写入命令行、文件、剪贴板脚本或网址。默认启动和 `--check` 均不自动打开浏览器。

- 启动器默认使用仓外运行目录 `<仓库父目录>/.safecar-atlas-workbench-runtime`（可通过 `--runtime-dir` 指定其他仓外非符号链接目录，拒绝仓内路径与非回环地址），在内存中生成 256-bit 一次性随机令牌并通过后端子进程私有环境变量 `SAFECAR_LOCAL_WORKBENCH_TOKEN` 传递（后端读取后立即从进程环境移除，绝不传入 CLI 参数、不暴露给 Vite、不落盘）。若主干 `HEAD` 更新导致已有运行库绑定基线与当前 `HEAD` 不一致，`--check` 与启动预检均会只读拦截并原样保留旧库，提示改用新基线隔离目录（例如 `--runtime-dir <父目录>/.safecar-atlas-workbench-runtime-<新提交前12位>`）。
- 在浏览器打开终端输出的 URL（默认 `http://127.0.0.1:5173/workbench`，若指定 `--vite-port 80` 则自动省略 `:80` 为 `http://127.0.0.1/workbench`），在「本机一次性令牌登录」卡片中选择 `local_contributor`（贡献者，起草/上传证据/采纳 AI 候选/提交审核）或 `local_maintainer`（维护者/审核员，复核他人提交/导出仓外候选包/控制写开关），粘贴终端打印的一次性令牌即可登录。本机账号分离在审计日志与导出 `MANUAL_PR_SUMMARY.json` 中明确记为 `local_token_account_separation` 且 `realIdentityTwoPersonVerified=false`（绝不伪装为真人双人认证）。
- **严格单次消费**：令牌仅通过常量时间比对校验（60 秒内超过 5 次失败触发 `429 TOO_MANY_ATTEMPTS`），**首次成功登录后立即在服务端作废**（再次复用返回 `401 TOKEN_ALREADY_USED`），前端同步清空输入框且绝不写入 `localStorage`/`sessionStorage`。如需切换另一枚本机账号或重新登录，按 `Ctrl+C` 安全停止并重启启动脚本即可获取新的一次性令牌。

#### 本机候选包的导出结果

本机前端以[导出回执核对](src/workbench/exportReceipt.ts)比对审核时的提交、目标车、下一修订、目录原始和规范化摘要、审核时间、检查结果、身份模式、累计数量及导出事件。只有当前会话、角色、原单仍匹配时才更新。目录名使用服务端生成的候选包名称。页面不显示私有绝对路径，不从导出回复覆盖已核对的车型内容。回执的一致性不能证明附件内容正确、真人身份或主站已经发布。

回执不完整或网络结果不明时保留原单，暂停重复导出。用「重新读取导出状态」读取原单，不自动重发写请求。已确认导出后，列表缺失、过旧或刷新失败均不得撤回导出结果。复核候选包时对照 `MANUAL_PR_SUMMARY.json` 中的 `targetCarIds`、`baseCommit`、`candidateRawCatalogSha256` 和实际候选文件的原始字节。演练包禁止用于正式资料，本机令牌账号分离不能代替真实双人确认。

#### 工作台全面大白话中文化与展示红线（PR #21）

- **集中映射层与契约隔离**：工作台前端展示文案统一收敛于 `src/workbench/zhLabels.ts`（涵盖字段中文名、审核状态、阻断/校验错误码、AI 候选状态与分流标签、审计事件与结构差异描述），底层 HTTP API 字段名、枚举值与 JSON 载荷 **100% 保持不变**，严禁因中文化修改接口契约。
- **自由文本防误译红线**：`formatEnumStringZh` 仅允许对显式白名单字段路径执行枚举翻译；所有自由文本字段（如 `price.note`、`groupAdvice.oneLiner`、`dataSourceNote`、`keywords` 等）严禁套用枚举映射，必须原样透传，避免将英文车型名或说明词误译。
- **`before` 侧防串读红线**：`formatImageObjectZh` 渲染变更前（`side === 'before'`）快照时严禁回查新草稿（`draftCar`）中的图片元数据，确保改动前后的真实差异不被掩盖。
- **确定性北京时间**：`formatBeijingTime` 固定按 UTC+8 计算时间戳展示，不依赖宿主机时区或浏览器 Locale，保障跨设备与单测断言一致。
- **技术详情默认折叠**：SHA-256 摘要、审计哈希链、原始 `structuralDiffs` 载荷与技术错误码统一默认折叠进 `<details>`「技术详情」，日常人工审阅直接阅读大白话摘要，需复核零信任证据时可一键展开原始字段。

### 7.7 阶段 07-B · 版本查询、申请与线索

以下记录 07-B 本地工作树的实现边界。公开目录继续使用 `src/data/cars.json`。工作台运行库、本机映射和候选包留在仓外。工作台按第 7.11 节回读受信基线中的正式版本，正式发布仍关闭。

| 范围 | 维护入口 | 修改时需要保留的行为 |
| --- | --- | --- |
| 车系与版本识别 | `src/workbench/versionContract.ts`、`src/utils/versionRelease.ts` | 无映射时按公开 ID 分开，保留原名。原燃油与纯电沿用原分类，混动细类待核实。显式映射须有来源，不能从车名、编号、测试年份或发布年份推断年款及代际。 |
| 版本查询 | `src/components/VersionBrowser.tsx`、`src/components/VersionIdentity.tsx` | 主站默认只读公开目录。动力可多选，检索条件须在同一版本上同时成立，再按车系归组。独立的四位年份或“年份＋款”只匹配登记年款。版本对比最多三条，不写入原 PK 车单和分享参数。 |
| 送测配置查询 | `src/components/TestedConfigurations.tsx`、`src/utils/testedConfigurations.ts` | 只索引已过滤的公开目录。每条原车报告独立保留，不能按链接合并。以两侧带空白的斜杠分开配置，型号内的斜杠保留。除车名和品牌别名外，关键词须在同一项原文内命中。报告发布年份独立筛选，不从规程、车型编号、关键词或候选资料推断送测年款。 |
| 申请与审核 | `src/workbench/components/VersionPanel.tsx`、`workbench_server/versions.py` | 一次申请对应一个国内版本。同一基线和公开 ID 最多一份未结版本申请。设备占用到期不转移所有权。保留修订校验、撤回与开审互斥、独立审核及防自审。 |
| 碰撞报告与线索 | `src/workbench/components/ReportPanel.tsx`、`workbench_server/report_leads.py`、`workbench_server/rules_engine.py` | 原车型保留四机构历史报告，新增车型草稿的报告数组为空。线索单独绑定目标版本，接收后仍需专项核实。接收操作不产生车型变更、成绩、署名或发布。 |
| 候选与复核 | `src/workbench/components/VersionExchange.tsx`、`workbench_server/version_exchange.py` | 管理员预览按 `carId` 与 `versionId` 双重匹配。核对基线、映射修订和摘要。跨基线复核只取版本身份与来源，需重新核对并送审，不沿用旧资料、证据或审核结论。 |

**版本查询返回**。入口见 `src/utils/versionNavigation.ts` 和 `src/App.tsx`。打开查询、进入对比或原车详情各增加一层。对比与详情返回列表，列表再返回入口。查询和对比使用同地址历史标记，公开原车详情沿用原直达参数。查询词、动力、版本选择、候选资料和滚动位置只留在当前页面，刷新后不恢复。工作台预览关闭即释放候选，外层申请的离开保护保持独立。内置浏览器可能忽略历史操作，保留页内返回和关闭按钮。复测时从另一页进入，检查按钮、系统返回、前进、移除对比至一条、详情和工作台嵌套预览，最后确认目录可滚动、下一次返回能离站。模拟视口及浏览器标识不能替代手机微信验收。

**送测查询复测**。首次切到送测配置时带入车系搜索词，此后分开保留两边的筛选条件。无版本结果时可点「改查送测配置」使用新的关键词。详情使用原报告对象，前进时只在同一查询会话与原车中恢复选中项。分享链接仍指向原车。需检查同一报告的多项配置不会拼接命中、海外报告不丢差异提示、同一地址关联的多台车不被合并、无效链接不可跳转。保留生产构建隔离检查，避免把停售清单、完整底表或团队代码引入主站。

**保存范围**。版本申请首次手动保存成功后，可编辑的版本草稿停输约 1.8 秒触发保存。断网时输入暂留当前页面，关闭后不保证恢复。普通车型草稿仍手动保存。阶段 08 的 AI 候选须人工采纳，采纳后保持未保存，不能触发自动保存或提交。

**候选边界**。`SafeCarVersionV1` 每包一个版本。映射候选的 `changes` 为空。资料候选仅允许通过独立人工审核、暂停整车导出的低风险申请，变更限于 `keywords` 和 `price` 下的 `msrpMin`、`msrpMax`、`referenceOtdMin`、`referenceOtdMax`。额外变更整包拒绝。摘要只用于核对完整性。本机核准、下载或预览均不授予发布权限，不得将候选包复制到正式目录。

**构建隔离**。只有构建时明确设置 `VITE_WORKBENCH_ENABLED=true` 才打包本机编辑器。保留 `workbenchSwitch.ts` 对开关的静态读取及 `App.tsx` 对动态导入的条件判断。默认主站保留版本查询和共用的只读逻辑，产物中不得出现工作台编辑器、请求模块或本机接口地址。`buildIsolation.test.ts` 检查入口和所有异步分块，覆盖未设置、`false`、`1` 和 `true` 四种情况。发布前仍须核对实际输出目录，避免沿用上次的工作台文件。

**回归检查**。前端运行 `npm.cmd test` 和 `npm.cmd run typecheck`，工作台后端运行 `py -3 -I -B -X utf8 -m unittest discover -s workbench_server/tests`。涉及构建时分别检查默认主站和启用工作台的本机构建，使用不同的全新仓外输出目录。用隔离合成库演练写入与审核，核对公开查询无法读到候选关键词或价格。

### 7.8 阶段 07-B.3 · 正式版本快照和复核记录（离线契约）

负责人已单独验收 07-B.2 工作台申请表。申请表继续按同车系完整组合判重。纠错可更新公开来源或补齐待核实项，不能清除、替换已知身份或改变归属。资料候选只取独立新增关键词及改动的价格数值，原车同价无法表达独立确认。所有资料候选仍限本地。

**实现范围**。见 [只读校验器](scripts/version_catalog.py) 和 [合成测试](scripts/tests/test_version_catalog.py)。接口只接收内存参数，不读写文件、不联网、不发布。07-B.4 在可信目录比较、备份、工作台基线读取和 CI 中接入了快照检查。主站可按第 7.10 节读取可选版本快照，发布授权仍关闭。旧基线没有该文件仍可运行。不得将候选、冻结记录或演示快照放入正式目录。

#### 公开快照

| 对象 | 字段与约束 |
| --- | --- |
| 根 | `schema` 固定为 `SafeCarVersionCatalogV1`，`revision` 为整包正整数修订，`mappings` 为非空数组。按 `versionId` 升序，整包修订等于所有行修订之和。首版只支持单条新增或纠错，不支持删除。 |
| 归属 | `carId` 指向原车型，`seriesId` 指向同品牌公开锚点车，锚点本身已登记且指向自身。一个公开 ID 只能归一个车系，同组 `seriesName` 必须一致。 |
| 编号 | `versionId` 沿用工作台生成的 v_ 加 24 位小写十六进制，全库唯一，不与公开车型 ID 重合。`market` 固定 CN。行 `revision` 从 1 开始，纠错逐次加 1。 |
| 身份 | `modelYear` 为四位年款或 unknown，`generation` 为正整数或 unknown，`power` 取 ICE、HEV、PHEV、REEV、BEV、unknown，`trim` 未知为 null。至少一项已知。工作台先将 EREV 归一为 REEV。同车系按完整四项判重，配置比较统一全半角、大小写及空白。 |
| 来源 | 首版 `sourceIds` 只接受一个经人工核对的公开 HTTPS 详情页。由可信调用方传入精确主机名集合，要求小写且不带端口，禁止查询及片段。公开格式比本机录入严格。若原链接不合规，需回到申请核实来源再送审，不自动改写。 |

所有对象采用固定字段集。原车报告、图片、价格、关键词、核验、署名、推荐和安全资料都不进入这个快照。年款、市场与配置须人工逐项核实，不依据标题、测试年份或编号推断。链接格式检查不能判定资料真伪、适用范围或文字是否适合公开。

#### 审核与发布的分界

1. **可信输入**。调用方从受信 Git 基线取得 `catalog_guard.snapshot`、正式版本文件原始字节及经批准的来源主机集合。只有确认基线从未包含版本文件时，首次登记才传 `previous=None`。读取失败、缺失可信历史或曾发布后文件消失均须阻断。校验器本身不读取 Git。
2. **逐项审阅**。使用 `read_catalog` 校验完整快照。对已独立审核的单条变更，`review_binding` 核对 `SafeCarVersionV1` 映射候选，要求 `changes` 严格为空、目录及目标车摘要匹配、拟变更行与候选身份和来源一致。禁止删除、同时改多行、无变化升版、修改原归属或已知身份。快照最多 4 MiB，候选最多 64 KiB，严格拒绝重复键、布尔代替整数及浮点值。
3. **冻结差异**。返回的 `SafeCarVersionReviewV1` 只描述待审操作。仓外分别保管原始差异、审核依据、真实身份和站长确认。关联可信提交、目录与车型摘要、目标编号、操作、前后文件字节摘要、候选规范内容摘要、工作台修订和正式修订。工作台 `mappingRevision` 是同基线同车的追加计数，不能用作正式修订号。
4. **复核时重新取数**。可信调用方必须独立取得当前主线、最新审核状态和工作台映射修订，重新取得候选及拟提交 Git 文件字节，再用 `check_review_drift` 比对先前冻结的 14 项。文件换行改变也需要重核。重用旧输入无法发现外部变化。任何摘要都不能单独证明审批身份、权限或来源真实。
5. **后续门禁**。07-B.4 保护范围见下节，可信凭据与正式授权仍须单独评审。主站加载及整包回退见第 7.10 节。保持 03-C 通用审批及正式版本签发关闭，data-rollback 冻结。

专项回归命令为 `py -3 -I -B -X utf8 -m unittest discover -s scripts/tests -p test_version_catalog.py -v`。

### 7.9 阶段 07-B.4 · 版本数据保护与恢复（本地实现）

**路径及发布边界**。精确路径为 `src/data/versions.json`。普通车型与图片仍遵守 7.4。版本文件必须单独交付，不得混入车型、图片、代码、文档、CI、审批注册或其他文件。CI 比较基线与候选 Git 树，保留删除和新增两端。版本文件及所需的目录、版本保护脚本须为普通 100644 Git 文件。工作台运行库、审核身份、申请和复核记录留在仓外。

**可信执行**。基线已含版本文件或本次涉及该文件时，[CI](.github/workflows/ci.yml) 从基线提取 `scripts/catalog_guard.py` 和 `scripts/version_catalog.py`，在私有临时目录用隔离 Python 执行。候选脚本不参与本次可信比较。无版本文件的旧提交沿用原有比较入口。工作台按基线固定规则及摘要，支持旧版无独立版本脚本的基线。源码的保护规则与工作台固定基线不一致时，原有规则漂移检查仍可能阻止操作。请使用仓外合成库测试新规则，不得放宽检查。

**校验层次**。版本模块使用从既有参考域名集合固定的精确主机名，不使用候选分支配置或本机额外演示域名。仍需逐条人工核实来源。Git 快照和本地快照包含原始字节摘要、规范 JSON 摘要及完整版本目录，比较时检查版本修订、已知身份和原车型绑定。已有版本时，即使版本文件本身没有变化，也要对候选车型目录重新校验。校验工作区时版本文件字节须与 Git 一致，注意换行差异。无版本文件时保留旧快照格式，可信提交必须能证明完整历史中没有该路径。浅历史、曾登记后缺失或无法读取历史均停止处理。

| 检查结果 | 处理 |
| --- | --- |
| VERSION_INVALID_CHANGE | 修订、单条差异或身份替换不合规，拒绝。 |
| VERSION_REMOVAL | 工作区移除已有文件，拒绝。Git 删除也会由路径或历史检查提前拦截。 |
| VERSION_BINDING_CHANGED | 已映射原车型的身份或归属变化，停止并核对。 |
| VERSION_RELEASE_PENDING | 单条变更通过结构校验，仍拒绝发布。既有车型审批不能授权版本变更。 |

**恢复演练**。按 7.3 使用已确认过的完整可信提交。版本文件存在时，备份同时要求两份保护脚本，归档核对原始 Git 文件及 SHA-256。恢复在全新仓外目录内逐项核对归档和可信对象，重建快照后执行目标验证器。缺失、替换、多余条目、错误模式及无效版本快照都应失败。旧基线不要求补建空文件。本阶段未启用 data-rollback、03-C 或任何新的审批通道。

**本地回归**。使用 `py -3 -I -B -X utf8 -m unittest discover -s scripts/tests -p test_version_protection.py -v`。专项测试在临时裸 Git 对象库内演练真实工作流中的比较代码及备份恢复，不更新仓库引用。保护脚本必须先独立复核并经过单独授权交付。平台分支保护、工作流审查与实际主线和生产验收不能由本地测试代替。

### 7.10 阶段 07-B.5 · 主站只读加载与整包回退（本地实现）

**构建**。主站始终保留原车目录。没有 `src/data/versions.json` 时，Vite 不调用 Python，不生成或请求版本资源。若存在该文件，[构建入口](vite.config.ts) 调用 [只读脚本](scripts/build_versions.py)，复用第 7.9 节的快照校验，核对原车归属、身份和来源。仅输出规范化的版本 JSON，资源名包含完整 SHA-256。输入与输出均限制为 4 MiB。文件异常时构建失败。构建机需提供 Python 3，Windows 用 `py -3`，其他平台用 `python3`。本地开发时，增删或更换目录后重启 Vite。构建无法证明 Git 历史、人工核准或来源真实性，交付前仍须执行可信比较，保持 VERSION_RELEASE_PENDING。

**加载**。[主站入口](src/App.tsx) 在打开查询时按需加载。[资源读取器](src/utils/publicVersions.ts) 只请求当前构建给出的同源地址，不携带凭据、不跟随重定向。按解压后长度、SHA-256、UTF-8 和版本结构核对，再用原车索引建立整个目录。要求 HTTPS 或支持 Web Crypto 的本机环境。5 秒超时、请求出错、摘要不符或关联失败均放弃整包，只展示原车档案并提示可关闭后重试。没有文件的旧站保持“尚未登记独立版本”。不要把加载失败解释为尚未登记。会话内返回保留原选择，关闭会中止未完成请求。

**显示和复测**。[查询组件](src/components/VersionBrowser.tsx) 沿用 B 方案。未筛选时默认原车档案，登记版本只展示独立身份及依据，价格、成绩和安全配置待核实，原车历史报告单独标注。来自工作台的映射和候选始终标明“本机预览 · 未发布”，不读取正式包。版本对比不写入安全 PK。用仓外合成目录测试两版本按钮、三版本下拉、不同代际、历史返回、候选隔离和错误资源重试。按第 7.7 节执行双构建和回归，另用 `npm.cmd exec -- tsc --project tsconfig.node.json` 检查构建配置类型。上线前还需核实构建环境、摘要文件可达性、缓存、移动端微信和人工发布授权。

### 7.11 阶段 07-B.6a · 工作台正式版本回读（本地实现）

**读取与归属**。[工作台服务](workbench_server/service.py) 读取当前受信提交的完整快照。[版本登记簿](workbench_server/versions.py) 以正式行建立只读底表，再按基线和车型叠加已核准的本机记录，检查编号、已知身份、组合和车系锚点。正式行不写进本机核准表。接口中 `publishedMappings` 保留正式原值及修订，`versionMappings` 为当前有效映射，`versionsByCar` 提供选择目标与来源标识。没有映射的原车仍以原公开编号作为唯一目标。

**计数与绑定**。基线提交固定正式行及其修订。`mappingRevisions` 仅计本机核准次数。即便计数为零，也可能已有多个正式版本。前端按有效目标显示选择，后端按基线、原车、版本编号及本机计数核对。禁止用计数代替目标存在性。保存、送审、复核、重绑、线索和导出都要核对相应绑定。版本资料继续暂停整车导出。仅有正式行不产生新的候选下载权限。本机纠错与正式原值完全一致时不再提供映射候选。

**历史申请**。冻结快照复核时再次校验当前目标。旧整车审批不再适用时按原失效机制撤销旧核准，禁止导出。作者可在同一基线确认重绑符合条件的草稿。旧原车退回单遇到已登记版本时允许确认重绑，保留退回状态和意见，重新送审。有效退回版本单不能借此改目标。涉及受保护字段、证据或 AI 候选时仍拦截重绑，保留资料，由人工专门复核。报告线索同时核对原编号和计数，失效时提示回查。

**来源与测试**。界面按服务器提供的精确主机名提示，后端调用受信版本脚本校验原始链接。额外演示域名只在隔离合成环境使用，不扩充正式白名单。没有对应受信脚本时不得核准新版本。运行 `py -3 -I -B -X utf8 -m unittest discover -s workbench_server/tests -p test_version_exchange.py -v`，其中 PublicReadback 使用仓外临时合成 Git 目录模拟同车两个正式版本、本机零条、旧审批失效及重绑。再按 7.7 检查双构建和工作台。不得把夹具、运行库或候选写入正式目录。

### 7.12 阶段 07-B.6b · 版本发布演练与停发条件（仓外验证）

**演练边界**。使用独立临时合成库、演示账号和测试运行目录。实际调用工作台合成申请、核准和候选重建，按 7.8 的可信规则核对单行差异与冻结记录。不要向演练传真实运行库、真实审核身份、正式密钥或平台凭据。模拟确认和回执仅供流程测试。它们不改变工作台审核状态，不证明真人身份、签发、远端检查或上线。现有工作流与比较器继续拒绝版本发布。

**冻结和复核**。先确认映射候选没有资料变更，定位核准决定与依据，校验同车最新计数、基线和完整历史。关联其他公开车型前，锚点须已正式存在。只从正式底表及本次允许的身份字段在内存重建单行差异。复核时重新读取当前输入，再比对冻结记录及审核证据摘要。同一流程内重复确认不得重复入队。撤销、过期、时钟回退或内容变化即停止使用原记录。相同内容再次送审也须生成独立流程编号。

**回执与验收**。演练使用独立编号、冻结摘要和规范化目录摘要核对模拟回执，严格区分布尔与数值。缺项、错误类型、旧编号或验收失败时暂停。生产若另行获准，须依据受信主线运行、真实部署产物、线上新旧缓存、手机微信、返回与安全 PK、恢复能力和凭据清理等独立证据验收。规范化目录摘要不能代替实际线上资源检查。仅恢复旧部署产物仍须阻止有误的主线再次触发上线。未确认时保持待核对，不得显示已上线。

### 7.13 阶段 07-B.6c · 负责人本人审核与离线签发（职责已确定，仓外演练）

**适用范围**。负责人已决定，07-B 正式版本发布的业务审核与离线签发均只由负责人本人承担。编辑人员提交申请，负责人先审内容，再独立确认待签文件。无需另一位业务审核人或签发人。代码独立复核、可信比较及上线核验照常执行。现有工作台的本机核准不授予发布权。以下为正式流程的设计约束，尚未启用真实身份绑定、审批协议或 CI 放行。

| 时点 | 负责人看到的内容 | 决定与边界 |
|---|---|---|
| 业务审核 | 原车、版本归属、正式原值、改动、国内市场、来源和具体依据位置 | 核准或退回。通过后只进入待本人离线签发，保留申请修订及审核依据。 |
| 离线签发 | 与审核时一致的中文差异、当前基线、唯一数据文件、完整摘要、有效期和审核记录 | 再次核对后由本人在受信离线设备签发。取消、超时或绑定变化即停。工作台、AI 和 CI 均不得持有或使用审批私钥。 |
| 签发之后 | 门禁、合并、部署及验收分别显示 | 签发不自动合并或发布。未完成独立线上验收不得标记已上线。 |

**身份与冲突**。负责人身份须从受信注册与独立核验取得，不从候选包、显示名称、管理员角色、提交者自填字段或本机账号推定。两次决定绑定同一负责人及同一业务差异。不得代理审核、代签、借用现有其他范围的公钥或将他人核准直接转换成负责人决定。演示账号只用于隔离测试。即使为负责人，本人创作或参与改稿的申请仍禁止自审及自签，遇到冲突保留记录并停发，不得用更换账号或挂名作者解决。负责人仅核对和退回意见不改变原作者。

**发布前置约束**。按 7.8、7.12 重建并核对冻结单。专用签发协议须覆盖唯一流程编号、当前基线、版本归属、审核与证据摘要、拟议文件、操作范围和有效期，并与可信注册及完整差异绑定。审核后任何内容变化须重新核对并重新审核。停发后不得沿用旧流程回执。身份、审核、签发或线上证据缺失时停止。后续调整验证器、工作流、注册和真实投递须另经授权，保留 VERSION_RELEASE_PENDING、原有保护和测试下限。

### 7.14 阶段 07-B.6d · 首次版本登记专用授权校验（本地实现，未启用）

**现行结论**。审批策略仍为 V1，没有版本签发人。普通 `compare`、普通审批准备和普通验签均不能放行版本变更。第 7.9 节的 VERSION_RELEASE_PENDING 仍生效。以下描述 [校验器](scripts/catalog_guard.py) 和 [CI](.github/workflows/ci.yml) 在具备未来受信注册时的行为。禁止用合成回执、测试替身或本机核准替代真实授权。

| 核对项 | 校验要求 |
|---|---|
| 受信来源 | 仅主线推送和目标为 main 的 PR。基线和目标必须为完整 Git 提交，基线是目标祖先。CI 只执行基线保护脚本，校验器从同一基线取策略及公钥。禁止工作区、候选注册和自选来源主机。 |
| 范围 | 完整基线历史从未登记版本，差异仅有普通 100644 文件 `src/data/versions.json`。首次单行、自身为车系锚点、目录和行修订均为 1，资料差异为空。后续新增、纠错、删除和混合变更均不可用此授权。 |
| 独立注册 | 仅未来 V2 可增加 `versionRelease`，限定仓库、单一负责人代号、范围 `version-initial-add` 和命名空间 `safecar-atlas-version-release`。登记、轮换或撤销必须保留普通注册和限制。禁止代号或公钥与普通授权共用，检查基线历史中已移除的普通公钥。 |
| 业务决定 | `SafeCarVersionReleaseV1` 绑定同一负责人审核及签发、明确核准、未参与编辑声明、UUID v4 流程编号、审核证据摘要和三个 UTC 时间。审核不晚于签发，签发早于截止，审核到截止受策略时长上限约束。到期即拒绝。 |
| 差异与验签 | 从 Git 原始文件和签发人确认的本机映射计数重建 7.8 的 14 项冻结记录及候选校验值。核对冻结摘要、完整比较结果摘要、版本文件原始与规范化摘要、策略和公钥文件摘要、路径、模式、仓库、分支及基线。严格匹配规范 JSON 字节，再对同一字节执行 OpenSSH 专用验签。 |
| 回执 | 沿用现有单一受保护投递入口。仅 `verify-version` 成功且回执完整匹配本次基线、目标提交、仓库、文件、模式、文件摘要和投递包摘要方可通过此项检查。普通 PASS、空输出、旧回执及多余输出均不接受。CI 不打印授权包、身份或原始验签内容。 |

**验收分层**。PR 合成提交与主线提交可能不同。两个事件分别复算相同基线和同一份数据差异，各自核对本次目标提交。基线变化必须重审。流程编号仅参与签名绑定，CI 无法据此判断撤回、跨尝试重复使用、线下参与编辑、真人身份、本机最新映射计数或私有证据真伪。真实启用前仍须按 7.12、7.13 独立核对这些事实，落实停发和回执管理。不得把检查结果标成已部署或已验收。

**本地合成测试**。运行 `py -3 -I -B -X utf8 -m unittest discover -s scripts/tests -p "test_version*.py" -v`。[授权测试](scripts/tests/test_version_authorization.py) 使用仓外临时 Git 对象、合成注册和无效签名占位。成功路径分别模拟验签结果和受信子进程回执，真实 OpenSSH 仅检查拒绝。生产代码无测试放行开关。现有普通审批测试含实际签名用例，未获签发许可时不得运行这些用例。CI 测试及下限保持不变。

**启用顺序**。先独立交付保护代码并确认受信基线。第 7.15 节已补充两种注册格式的本地兼容检查。正式启用前仍须完成包含真实验签的独立回归，保持同等或更严格的身份、权限和测试约束。负责人身份、专用公钥、实际签发和投递分别按授权处理。注册只可单独交付策略与公钥文件。其后才可另行处理纯版本数据 PR、主线验收与部署验证。

### 7.15 阶段 07-B.6e · 双版本审批与投递控制（本地合成演练）

**适用范围**。现行 V1 未改，正式版本授权继续关闭。V1 仍须精确匹配普通审批人和公钥。未来 V2 在普通注册以外只允许第 7.14 节规定的专用负责人和命名空间。普通审批使用原有范围，并始终核对所用策略版本和原始文件摘要。相同差异也不能跨策略版本复用授权。测试夹具按需构造独立 V1，正式文件按实际格式严格检查。不得为迁移测试更改注册文件。

**证据链**。工作台在核准事务中将申请、修订、作者、审核者、理由、时间、提案、归属、映射计数和映射内容的规范摘要写入既有审核事件。原文留在仓外运行库。冻结时核对外部锚点和只追加事件链，从当前受信基线重新生成只含身份与来源的候选及 14 项冻结记录。要求同车最新计数、历史决定摘要和当前记录匹配。同版本的原始编写及后续纠错均须追溯，换人修改来源不能消除先前的自审冲突。缺少历史摘要的旧记录不能事后补作已审核凭据。

**专用载荷**。在 7.14 的基础上要求 `reviewAuditSha256` 为原核准事件的哈希。`reviewEvidenceSha256` 由 [版本契约](scripts/version_catalog.py) 按 `SafeCarVersionEvidenceV1` 重算，绑定审核事件、流程编号、负责人代号、审核时间、冻结摘要、核准及未参与编辑的声明。仅有任意摘要或旧版载荷均拒绝。验签方能核对这些字段的一致性，无法仅凭摘要判断私有审核记录的真伪或撤销状态。

**本地流程**。仅 [合成演练模块](workbench_server/version_release.py) 接受隔离演示环境中固定负责人的有效会话。没有 HTTP 入口、签发、真实投递或自动发布。使用现有文件锁、SQLite 写事务、只追加审核日志和仓外锚点恢复机制。审核后一小时是本机演练窗口，重试不延长。此窗口不修改正式策略。

| 阶段 | 允许的操作及重试结果 |
| --- | --- |
| 冻结 | 同一基线只允许一个首发流程。相同申请重复冻结沿用原编号。 |
| 负责人确认 | 必须明确确认同一冻结内容，确认值严格为布尔真。演练只生成模拟投递摘要。 |
| 模拟排队 | 同一流程只能排队一次。并发或中断后重试先恢复锚点，原样重试返回已有结果，禁止再次执行。 |
| PR 与主线检查 | 先核对 PR 回执，再核对引用该 PR 目标的主线回执。核对阶段、流程、基线、文件、冻结、证据和投递摘要。主线检查完成后只能原样读取结果，不能重新启动首次登记。 |
| 撤销与停发 | 主线检查完成前，负责人可撤销，停用工作台时仍可停发。到期、时钟回退、重新核对发现记录变化或应收的回执失败、缺项、错配时，先持久记录停发，再返回失败。普通跳步请求直接拒绝。旧流程及原审核决定不得重新激活。 |

**验证与限制**。按 7.14 运行版本专项，并执行 `py -3 -I -B -X utf8 -m unittest discover -s workbench_server/tests -p test_version_release.py -v`。所有演练结果均保持 `simulated=true`、`releaseAuthorized=false`。当前约束只覆盖同一仓外运行库和锚点，无法撤回已外发的文件，也不提供跨机器、跨运行库或跨 CI 任务的一次性保证。真实启用前须落实负责人身份绑定、独立的撤销状态查询、受信回执来源和跨任务原子消费。私有账本与审核身份不得进入仓库、公开产物或 CI 日志。

### 7.16 阶段 07-B.6g · 跨环境撤销、可信回执与恢复（方案及仓外合成演练）

**适用边界**。延续 7.13 至 7.15 的本人审核、本人单独离线签发、禁止参与编辑后自审及首次单行登记限制。V1 没有版本授权。以下是拟采用的流程和本地验证约束，未接入 CI 或生产平台。本机演示身份、私有审核记录、密钥、锚点和模拟凭据不得传给执行端或进入仓库。摘要能核对内容，不能单独证明来源。

#### 状态由谁决定

建议由独立控制端串行记录状态，工作台、PR 检查和主线检查各自隔离。工作台只提交绑定 7.15 核准事件的冻结信息和负责人决定。执行端只能通知控制端重新核对指定流程，无权自报通过、选择可信来源、替换执行身份或撤销其他流程。控制端从受信渠道取得账号权限及执行上下文，不采信请求体中的角色。审核和签发仍只需负责人本人操作，其他核对由系统执行。

同一仓库、主线基线和首次登记范围只允许一项有效投递。控制端以流程编号、投递摘要和阶段去重，串行检查当前状态、有效期、最新撤销意图及前置回执，再持久记录决定。原样重试只返回历史结果，不能再次排队或触发外部动作。基线、拟议文件、注册、授权包或审核绑定发生变化必须重新审核。执行端离线缓存不能授予继续执行的权利。

| 负责人看到的状态 | 控制端处理 |
| --- | --- |
| 撤销待确认 | 先在负责人端持久保存不可覆盖的停发意图，再通知控制端。通知丢失可重试同一请求。意图不可读、状态源失联或回执过期时停止推进。 |
| 已撤销 | 控制端记录撤销后才确认。旧通知、历史通过或旧副本均不得恢复原流程。 |
| 待核对 | 无法取得可信结果、写入中断或两份记录不一致。只允许核对和停发，不得据此合并、部署或重发。 |
| 已停发 | 已取得的回执失败、内容错配、执行尝试改变、过期或时钟回退。原流程终止，保留原因。 |
| 主线已核对 | 仅代表指定主线检查通过。此后撤销应冻结后续操作并核对实际影响，已发生的合并或上线不会自动撤回。上线状态仍按 7.12 独立验收。 |

撤销与检查同时发生时，以控制端串行持久记录为准。控制端在取证前及写入通过结果前再次核对停发意图。后续每个外部动作都须重新取得当前有效状态，禁止拿历史回执长期放行。生产若不能让最终执行方在动作发生时核对并原子消费一次性许可，就必须保留人工停发和对账，不能承诺撤销已阻止在途动作。

#### 可信回执

1. **独立取证**。控制端按固定受信配置读取执行记录及对应保护程序的原始回执。每次读取绑定新请求标识，拒绝旧响应。生产须验证来源身份、仓库、工作流及其受信版本、事件类型、目标分支、运行编号和尝试序号。未来运行编号与主线提交在实际产生时由受信来源确认后一次性绑定，不提前猜测，也不由候选代码指定。
2. **精确比对**。按 7.14 对照专用回执中的基线、目标、路径、模式、仓库、拟议文件字节摘要和授权包摘要。外层记录还须绑定流程、冻结、审核证据和投递摘要。严格区分布尔与数值，拒绝重复键、额外字段、缺项及错误状态。只保存必要的证据摘要和可追溯定位信息。
3. **分阶段复核**。先确认 PR。主线检查必须从来源重新读取该次 PR 结果，再核对引用同一 PR 目标的主线结果。不得假设两个提交哈希相同。来源暂不可读保持待核对，来源返回明确冲突则持久停发。不得以手填通过、截图、同名任务或旧重跑结果替代。

#### 异常恢复顺序

| 观察结果 | 恢复动作及验收 |
| --- | --- |
| 提交前进程退出 | 查权威历史和撤销意图。只有确认未消费、未撤销、未过期且仍有新鲜证据时，才可重试原检查。 |
| 权威历史已提交，本地副本落后 | 全面暂停。验证历史完整性、流程绑定、事件顺序和旧副本为严格一致的历史前缀。在新位置重建并逐条比对，通过后显式切换，再查撤销和回执。保留坏副本。 |
| 已提交但未收到确认 | 读回同一流程、同一阶段、同一投递的权威记录。结果一致只返回历史结果。涉及外部动作还需执行方独立对账，结果不明时禁止补发。 |
| 历史缺失、回退、分叉或无法核验 | 禁止初始化空库、选择时间较新的文件或直接覆盖。封存故障现场，核对独立可信检查点和执行记录，等待负责人处理。不得借此修改 Git 基线或启用数据回滚。 |

**演练与投产差距**。仓外 07b-cross-environment 以临时合成工作台、独立进程和不同目录模拟执行端、负责人端、观察端、控制端及独立历史。测试只在演练子进程中注入异常退出。真实 OpenSSH 成功验签、服务身份、平台取证、网络分区、跨机事务和实际外部动作均未启用。可信输入与各运行编号在夹具内预置。目录隔离不构成系统权限隔离，同机两份记录同时回退无法靠互相比较发现。投产前须具备独立防回退的权威状态、经过认证的只读取证、最终动作前的撤销核对与恢复演练。若缺任一条件，保持 VERSION_RELEASE_PENDING。

### 7.17 阶段 07-B.6h · 两份记录同时回退的检测（仓外合成）

在 7.16 的基础上，另设一个独立检查点，只保存必要的范围与流程摘要、顺序号、链尾摘要及不可清除的停发标志。范围摘要覆盖本次受信计划，链尾摘要通过前一条记录的哈希关联完整历史。生产环境必须独立管理检查点的写入权限、恢复权限及备份周期。工作台、普通执行端和数据候选均不得创建、重置或改写检查点。新流程不得借用旧流程编号或检查点。

1. **开始前**。核对权威历史、本地副本和检查点。历史与副本相同仍须核对范围、序号及链尾。任何一处不可读、缺失、回退或同序号内容不同，都保持待核对。
2. **记录决定**。以精确的上一检查点为条件，只允许推进一个序号，先固定下一条记录摘要，再依次持久写入权威历史和本地副本，最后回读核对。重复请求从最新记录重新判断，不重复执行。演练选择在不确定时暂停。
3. **并发撤销**。负责人端先保存本地意图，再把停发标志登记到检查点服务。登记停发与预留下一条通过记录使用同一写事务锁。若停发先登记，通过记录不能预留。若预留在先，保留已记录的事实，回读时发现停发就暂停，后续阶段不得沿用旧回执。即使本地意图缓存丢失，已登记的停发标志仍生效。尚未送达服务的本地意图不能保证已阻断在途动作。
4. **恢复**。检查点与权威历史完全一致、旧副本属于同一历史前缀时，才可按 7.16 在新位置重建。重建后再读检查点，保留已经停发的结果。其他状态只提示待重新核对或撤销待确认，禁止将历史检查结果显示成新回执。若检查点已推进但权威历史缺少该条，禁止根据哈希猜测事件、撤销预留、补写通过或新建空库。保留原始记录，独立核实停发意图、执行结果和对应事件原文。无法证明时保持冻结。

**边界**。同机演练中检查点由单独进程和目录模拟。只有检查点本身保持可信且未随历史一起回退时，才能识别两份旧副本。所有副本和检查点同时回退、存储管理员失信或外部动作已发生，都不能靠本机演练排除。此机制不授予发布权。

### 7.18 阶段 07-B.6i · 正式接入前的服务与验收选择（仅方案）

本节是正式版本发布的候选方案。已上线的[团队工作台](#720-团队工作台的构建与运维)只处理建议和审核，使用受邀邮箱登录。下文的免邮箱登录、独立停发、检查点与签发流程仍属规划。不得将团队采纳视为发布批准。

方案首选按需启动的本机控制端，配独立托管的停发与检查点服务，先用合成环境验证。保留现有回环工作台和 7.7 至 7.17 的约束，未改变 7.5。正式入口仍为 `VERSION_RELEASE_PENDING`。首发仍仅允许一个中国市场自锚版本的身份及来源，唯一数据文件为 `src/data/versions.json`、模式 `100644`。V1 不产生版本授权。

#### 负责人实际操作

1. **审核**。一页显示申请人、原车与新版本、单行前后差异、官方依据、未继承项、基线和有效期。可退回或核准。核对完整编辑历史，参与编辑者不得自审。仅有一名审核人且有冲突时冻结。
2. **本人离线签发**。独立设备复核同一冻结内容和证据摘要后签发。私钥不交给代办人、控制端、网页、AI 或 CI。新基线、文件、证据或注册变化须重新审核。之后只看进度，异常可随时请求停发。撤销待确认、已停发、主线已核对和生产已验收分开显示。

系统可准备差异、收集回执和提醒。**目前 7.5 仍要求负责人亲自处理唯一临时 Secret、复核和手动合并**。若要日常严格只做以上两步，正式启用前须单独决定是否允许指定技术执行人按同等门禁处理临时凭据、人工合并、受控发布与清理。执行人不得代审、代签或修改核准内容。须证明平台权限能限于所需范围且其他工作流不能读取凭据。尚未授权或不能隔离时，停在离线准备阶段。禁止自动合并、管理员绕过和用长效写令牌代替人工操作。

#### 服务选型与最小权限

| 边界 | 建议配置 | 必须验证 |
| --- | --- | --- |
| 控制端 | 复用受信维护机上的 Python、Git 和 OpenSSH 校验。本机私有 SQLite 串行写权威历史，副本另存。只主动向外查询，不开放工作台端口 | 固定受信代码版本。无签名私钥、仓库写权或生产部署权。关机、时钟异常、取证失败一律暂停。恢复时先按 7.17 对账 |
| 独立检查点 | [Neon Free PostgreSQL](https://neon.com/pricing) 单独项目、独立管理身份与恢复域。仅存范围标识、序号、链头摘要、预留标识及不可清除的停发标志 | 用 [SQL 创建受限角色](https://neon.com/docs/manage/roles)，运行端不得持有项目管理员或表所有者权限。撤销公共执行权，固定函数搜索路径。仅控制端能读当前值并按旧值条件预留下一条。停发端只能标记对应流程。两者在同一主库事务锁定同一范围行，停发先到则拒绝预留，未知范围、行数异常、回读不符均冻结 |
| 停发入口 | 独立于编辑应用的轻量 Worker，独立管理和密钥，负责人强身份复核后可用。先持久化本地意图再送达，即使维护机关机也可向检查点登记 | 仅有停发函数调用权。不能解锁、重置、预留或获取业务内容。不得凭登录名或请求体授权。失联先显示待确认并走人工停发渠道。控制端在每次动作前重新核对意图源、主库及最新回执，无法确认即停。到达前的请求或在途动作按 7.16 对账 |
| 远程编辑（后置） | [Workers Free](https://www.cloudflare.com/products/workers/) 同源移动页面和薄接口，私有 D1 仅存必要草稿、修订、权限映射和审计。复用已验收表单，不直连本机数据库 | 服务器逐请求查权限及账号状态。草稿归属、版本号、撤回与开审互斥、幂等按 7.7 回归。[D1 批处理](https://developers.cloudflare.com/d1/worker-api/d1-database/)中条件更新零行也必须阻断关联写入并回滚。云端不持有发布权，不存原附件、签发凭据或整库备份。受信控制端重新核对来源及冻结内容 |
| 编辑登录（后置） | [Auth0 Free](https://auth0.com/pricing) 默认域名，独立数据库连接。管理员预建账号，[关闭自助注册](https://support.auth0.com/center/s/article/Disable-Signups-at-Connection-Level)及社交入口。按签发方和稳定用户标识绑定角色。浏览器只用短期会话 | 在试用结束后的免费租户实测[仅用户名登录](https://support.auth0.com/center/s/article/Is-it-possible-to-create-users-using-username-and-password-instead-of-the-email-password-combination)、首次强制改密、重置、停用和旧会话失效。[官方首登示例](https://support.auth0.com/center/s/article/force-new-user-to-change-password-on-first-login)涉及邮件，不能据此认定免邮箱流程成立。失败则保留回环版。编辑账号无 GitHub、停发及签发权限 |
| 只读取证 | 受信维护机独立进程，GitHub App 仅装到目标仓库。按需只读 [Actions](https://docs.github.com/en/rest/actions/workflow-runs)、[PR](https://docs.github.com/en/rest/pulls/pulls)、[Contents](https://docs.github.com/en/rest/repos/contents) 和基础元数据 | 不授予 Secret、写入、合并或部署权限。固定工作流、仓库及受信提交。若必须额外读取检查结果，先证明最小权限，否则暂停。CI 保持只读、唯一临时包及原测试下限 |
| 公网主站 | 沿用已有 EdgeOne 静态站，生产执行身份与编辑、取证及预览环境隔离 | 另行授权后核实[环境和自动发布配置](https://pages.edgeone.ai/document/project-management)。禁止未验收的 main 推送、预览分支、钩子或默认 CLI 目标直接更新生产。生产身份仅能操作指定项目与环境，达不到就停 |

**首次建档与防重复**。由独立检查点维护方在另行授权、核对受信仓库身份、当前主线及完整历史后，一次性预建首发范围，随即收回建档权限。永久范围按稳定仓库 ID、固定主线和首次登记类型唯一，不以申请号、基线或 CI 运行编号分区。初始凭据及建档事实独立封存，服务端记录缺失、恢复到早期状态或与独立记录不符时冻结，禁止自动重建。

控制端只有条件占位权。对同一永久范围在[主库事务内锁行](https://www.postgresql.org/docs/current/explicit-locking.html)，核对当前可信基线与历史链头，再绑定基线、唯一业务流程编号和冻结摘要。原样重试读历史，不同流程并发最多一个成功。旧流程停发标志永久保留，只有核实没有主线落地、没有在途动作、完成对账且全新审核后，才能在同一范围追加新一代记录。旧请求不得重置记录或改绑新流程。临合并前持久标记在途，结果未知一律冻结。主线已落地即永久消耗首次资格，即使后续检查失败、主线推进或静态站恢复也不能重开。独立核实所有可写入口能遵守这一限制，否则不得启用。

首轮只验证控制端、独立检查点、停发入口和现有平台的取证能力。停发身份需独立于编辑账号控制面。优先试验独立站点的 [WebAuthn](https://developer.mozilla.org/en-US/docs/Web/API/Web_Authentication_API) 本人验证，限定站点、一次性挑战和对应流程，使用单独的登录凭据。先在隔离环境证明身份绑定、吊销、设备丢失处理和维护机离线可用，不能依赖工作台在线或使用审批密钥。跨境存储位置、日志保留、删除与个人信息范围须在使用真实身份前确认。名单、原始证据及备份留在受控私有区。禁止从云端候选直接生成正式目录。

**取舍**。[Zero Trust Free 开通](https://developers.cloudflare.com/learning-paths/clientless-access/initial-setup/create-zero-trust-org/)仍要求填写付款信息。[Supabase Free](https://supabase.com/pricing) 集成度高，但低频项目闲置一周可能暂停，不能让紧急停发依赖唤醒后的人工恢复。同一 D1 存编辑、权威历史和检查点会丧失独立恢复依据。免运维服务器的代价是多方配额、网络和身份配置，低频阶段先保留维护机按需运行。

#### 免费预算和维护工作

以下按公开套餐及假设负载估算，未验证实际账号、地区或历史套餐。Workers、[Neon](https://neon.com/pricing) 和 [Auth0 默认域名](https://auth0.com/pricing) 的公开入口标示可免卡起步，Auth0 自定义域名需验卡。目标为新增服务费每月 0 美元，不承诺既有账号免费。只用免费层，拒绝绑定支付方式、试用自动转付费或需要新增付费保护的方案。已有关联支付方式时先证明能阻止自动超额收费。

| 项目 | 假设用量（30 天） | 核验标准 |
| --- | --- | --- |
| 工作台 | 5 人每天各 100 请求，含轮询。每请求读 60 行、计费写 4 行，每天共 500 请求、3 万读、2000 写。每天净增 20 条，每条 4 KiB，含索引按两倍计，约 4.92 MB/月 | [Workers](https://developers.cloudflare.com/workers/platform/limits/) 每日 10 万请求，每 HTTP 请求 CPU 10 ms。[D1](https://developers.cloudflare.com/d1/platform/pricing/) 每日 500 万读、10 万写、共 5 GB，[单库](https://developers.cloudflare.com/d1/platform/limits/) 500 MB。另计停发、审计和备份开销。以实测扫描、索引写入及峰值 CPU 为准 |
| 身份及检查点 | 5 位编辑用户，另计管理和停发身份。按 0.25 CU 每天活跃 2 小时含休眠等待，月用 15 CU 小时。常开同配置需 180 CU 小时，超额 | Auth0 免费档外部用户月活上限 2.5 万，先核实适用身份类别。[Neon Free](https://neon.com/docs/introduction/plans) 每项目每月 100 CU 小时，存储 1 GB，出口 5 GB。避免保活轮询，实测冷启动与故障停发 |
| 现有平台 | 按每月 10 轮检查估算，每轮 PR 和主线各 10 分钟，标准 Linux 共 200 分钟。若另有两次各 3 分钟的平台构建，共 60 分钟。此为容量假设，不扩大发布范围 | [GitHub](https://docs.github.com/en/billing/concepts/product-billing/github-actions) 公共库标准托管运行器免费，私有库按示例费率折合 1.20 美元额度，GitHub Free 月含 12 美元计算额度。须另核实[保护可用性](https://docs.github.com/en/repositories/configuring-branches-and-merges-in-your-repository/managing-protected-branches/about-protected-branches)。[EdgeOne Makers Free](https://pages.edgeone.ai/pricing) 标示 300 构建分钟，仅作参考，核实既有 Pages 套餐、静态流量、其他项目和重试占用 |

维护预算另计现有设备、电费、网络、备份介质和首次适配。暂按每周一小时核对账单、异常、账号吊销和备份，每月一次异地恢复演练，逐次记录人工合并与验收工时。按各项实际计费周期汇总共享消耗。任一项达到 70% 预警，90% 暂停新增与非必要构建，优先保留停发和对账余量。额度、网络或恢复能力无法确认即停止发布。不得删审计、缩减测试或放宽保护换取免费额度。

#### 接入顺序与验收标准

逐关留存仓外脱敏证据，记录环境、时间、执行人、独立复核人、版本、目标、预期、实测和中止原因。未执行、过期、缺证、结果冲突均不得进入下一关。以下是验收计划，操作真实服务、调整控制、注册、签发和发布各自另需明确授权。

1. **先查资格**。核对区域、免卡、账户总额度、强身份验证、权限撤回、数据驻留、现有分支保护及生产触发源。隔离试验项目不连接正式仓库和域名，不使用真实申请、签名或平台生产凭据。先证明停发入口独立，编辑应用离线仍能停发。若远程编辑功能尚未验收就保持关闭。
2. **再做合成演练**。在目标技术栈复现 7.15 至 7.17 的重复请求、不同流程争抢同一首发、旧库二次建档、主线落地后换基线重试、两种并发顺序、断网、配额耗尽、主库冷启动、备份共同回退和检查点预留后崩溃。断联期间不得继续。固定受信记录后才可在新位置恢复，独立检查点不得随历史恢复。恢复后回读停发状态，要求已确认决定零丢失、零重复动作。不能证明时无限期冻结。远程编辑另测五人并发、微信和手机、首次改密、本人冲突及旧会话拒绝。
3. **补齐真实取证能力**。现有工作流在任务内按字节核对版本专用回执，仅打印 `PASS_VERSION_AUTHORIZED`。普通成功标志、日志和本机复算均不能充当独立原始回执。拟由经单独审查的受信门禁向隔离接收端传递 7.14 的精确回执，绑定本次随机请求、受信运行身份、工作流版本、事件、仓库、运行编号和尝试序号。接收端仅准对应运行一次写入，禁止候选步骤读取或写入。不得扩大现有 CI 写权限或公开身份、摘要包及凭据。机制未获授权或无法证明来源时停在此关。取证端另查平台记录，按 [PR 事件语义](https://docs.github.com/en/actions/reference/workflows-and-actions/events-that-trigger-workflows#pull_request) 区分源头、合成提交与实际检查目标。手工合并前刷新 PR、基线、有效期和停发状态，合并后独立核对 main push 的 before、实际目标、受保护差异、回执和全部必需检查，重跑不得沿用旧回执。
4. **隔离生产发布**。在隔离项目证明关闭生产自动部署及旁路后，模拟失败、取消、等待和主线检查未完成，生产版本必须保持不变。正式项目也须独立复核此配置后才能发起首个真实数据 PR。每次外部动作前重新取证。最终执行端无法原子消费一次性许可时，必须另行落实人工停发和对账，不得宣称已阻断在途动作。未解决执行边界不得启用。
5. **同一产物验收**。从通过主线检查的精确提交干净构建，隔离 Python 3 校验正式目录，核对 `dist` 文件清单、`assets/versions-<sha256>.json` 的字节、长度和摘要。预览和生产绑定同一清单、指定项目和环境。按 [EdgeOne CLI 说明](https://pages.edgeone.ai/document/edgeone-cli) 核对默认目标、新建项目及重建行为。不能证明同一产物就停止。按 7.12 实测目标域名、新旧缓存和移动端，覆盖 B 方案分层返回、安全 PK、原车资料不继承、无候选和私有信息。缺失、错包和超时在隔离环境验证整包回退，生产若回退即验收失败。
6. **收尾与异常**。核实实际域名、部署编号、提交、产物、线上回读及复核记录后才标记已上线，按 7.5 清理临时凭据并核实，未清理不接下一单。若中途失败，停发、隔离未完成投递、清点在途动作、保全证据并人工处置临时凭据。生产事故仅在另行授权且验证旧产物兼容后恢复已知良好静态版本，再做线上复验。不回写历史、不重置检查点、不启用 `data-rollback`。

### 7.19 阶段 07-B.6j · 本地可信回执与执行权限隔离演练

**适用范围**。沿用 7.13 的本人审核与本人单独离线签发。仓外夹具以合成核准和模拟验签结果代替真实操作，不增加任何业务审核人。演练只记录本机决定，所有正常回包均带 `simulated=true` 和 `releaseAuthorized=false`。没有合并、部署或签发接口，不输出可用于发布的许可。7.5 的人工职责、7.14 的版本门禁和 7.18 的正式启用条件均未改变。

#### 谁可以请求什么

由演练控制端预先连接各自的通道。通知只能有固定操作和同一流程编号，不能指定可信来源、时间、身份、角色、检查结论或执行目标。跨角色、跳步、重复键及附加字段拒绝处理。回包不带原始回执、证据或凭据。

| 通道 | 唯一请求 | 对应记录 |
| --- | --- | --- |
| 编辑端 | 查询 | 只读历史提示，不能作为新检查 |
| PR 检查端 | 通知核对 PR | 独立核对 PR 事件与专用门禁 |
| 技术执行端 | 请求模拟合并前核对 | 重读当前主线、PR 与门禁，单独记录一次人工执行前检查。没有合并动作 |
| 主线检查端 | 通知核对主线 | 先重新核实 PR，再核实对应主线事件与单独回执 |
| 站点执行端 | 请求模拟交接 | 在交接前重新读取两阶段的证据。完成交接不表示已部署 |
| 负责人停发端 | 停发 | 独立于编辑、取证及控制端工作队列，不能解除停发 |

#### 取证和一次性记录

1. **两路核对**。合成环境内调用校验器的 `verify-version` 命令入口，使用无效签名夹具并模拟验签成功。控制端在每个合成检查开始前分配不同的接收标识。捕获二进制标准输出，核对返回码和包含最终换行的完整规范字节。按预先绑定的阶段、运行与接收标识核对后，先独占写入消费标记再保存回执。丢失回执也不得另发一次，只有单独的查询操作可以重复。另一进程独立返回模拟平台记录。查询分别使用新随机标识，回包与预设计划逐字节比对。只认可同一仓库、工作流路径及摘要、事件、运行编号与尝试、审核证据、投递摘要、必需检查、保护状态和正确提交关系。区分 PR 源头、合成提交与主线提交。跨阶段不得沿用旧回执。
2. **按顺序记录**。核对 7.17 的权威历史、副本与检查点。每个流程每一步只能追加一条决定，记录前序摘要、阶段、时间、请求标识及核对结果摘要。重复通知只提示历史。技术执行前与站点交接前在同一检查点写事务内重新取证并确认停发状态。两份决定记录不一致、原历史已经推进但对应决定缺失，均暂停对账，禁止直接补写或重试动作。
3. **时间和停发**。每次读取并校验时间后，在单独的本机日志中持久保存已见的最晚时间。取证中断后重启也要核对该下界，并校验两套持久事件的先后关系。日志缺失时冻结，禁止初始化代替恢复。过期、时钟回退或确定错配即持久停发。负责人先在本地独立保存停发意图，再登记检查点。检查点不可达则保持待确认，恢复时优先处理停发。取证来源暂不可读或执行结果不明时暂停，禁止用缓存继续。已发生的动作仍需对账，停发不能撤销历史。

**与首发占位的联验**。同一基线两次独立合成冻结分别生成门禁回执。先由测试夹具按顺序驱动 7.18 的首发范围占位、技术执行前核对、在途标记、主线落地记录及两阶段回执。跨流程通知无权推进或停发其他流程。旧回执不能用于新流程。落地状态不明时原资格保持冻结，已确认落地后即使主线检查失败也不可再用。此处在途、落地和新审核由测试夹具提供，两个模型仍各自持久化，没有跨存储原子事务。

**验收边界**。同机进程、独立管道和最少输入验证的是接口分工。各进程仍使用同一操作系统账号，测试控制端能访问全部合成目录。运行编号、目标和来源身份由夹具预设，接收标识由夹具绑定，查询标识仅关联本次读取，不能证明原始回执的真实签发者或产生时间。本机时间日志本身被回退、检查点与全部副本共同回退以及实际远端执行均超出演练保证。实际 CI 仍只打印通过标识。真实接入前须验证独立身份、执行时绑定运行与尝试、原始回执一次写入及受信读取、权限吊销、跨机停发与最终执行的一致性，并满足 7.18 的生产隔离条件。不得将本机演练直接接入真实工作流。

### 7.20 团队工作台的构建与运维

主站、回环 Python 工作台、团队 Worker 是三个独立入口。默认主站不加载编辑器或登录接口。团队环境复用车型选择、结构化表单和中文差异格式，不连接本机工作台、AI、原始附件、签发或发布服务。当前资源与授权进度见[交接记录](docs/HANDOFF.md)。

**构建和复测**

1. 使用 Node.js 22.19 以上、Git、Python 3，在独立工作树运行 `npm.cmd ci`、`npm.cmd test` 和 `npm.cmd run build`。团队测试使用 Node 内置 SQLite 验证实际 SQL，运行时可能提示该模块仍为实验特性。
2. Windows 在 PowerShell 中设置 `$env:SAFECAR_TEAM_OUT = Join-Path ([IO.Path]::GetTempPath()) ([guid]::NewGuid().ToString())`，再运行 `npm.cmd run build:team`。构建仅接受仓外新目录，使用 Git 换行规范化后的车型数据摘要。页面和 Worker 分开构建。输出包含 site、worker.mjs、catalog.sha256、本地 wrangler.jsonc 和 D1 迁移，不带真实账号、运行库或登录配置。
3. 在独立试用包目录使用随包的启动器。启动器仅在本机回环运行模拟身份服务和 Wrangler，本地迁移与开发均显式指定 `--local`。模拟身份由选择页切换，不能证明拥有真实人员身份。不要将启动器、模拟身份服务或本地配置部署到公网。停止后本地试用库留在解压目录的 local-data 中，禁止放入主仓或构建产物。
4. 比较构建产物时记录源码基线、依赖锁文件、工具版本、启用的入口和换行方式。Git 源码归档通常使用 LF，Windows 本机可能按 `core.autocrlf` 检出为 CRLF。两者对比时首页或 `_headers` 可有字节差异。先定位文件、核对换行，再在相同检出条件下逐文件比较。不要为对齐摘要改动可信基线或正式数据。未提交候选另查 `git ls-files --others --exclude-standard`，仅 `git diff` 不含新文件。

**团队入口与慢网验收**

- [登录页](src/workbench/teamLogin.ts)随首页提供同源的原生 POST 表单。按钮不等待字体、样式请求、脚本或会话接口。构建按最终页面中的样式计算 CSP 摘要，保留同源表单的来源校验，无需放行任意内嵌样式。团队构建检查入口脚本不超过 12 KiB（原始字节），防止误引编辑器或车型目录。核对实际请求仍须使用空浏览器会话。
- [入口脚本](src/workbench/teamEntry.ts)只先核对会话。身份有效、未过期且目录摘要一致才加载工作台。延迟或拒绝会话时登录按钮仍能使用。登录后资源失败，可点“重新加载”重取同源脚本和样式，再核对会话。不得借此重发写入或自动跳转登录。浏览器禁用脚本时只能发起登录，编辑仍需脚本。
- [Worker](src/workbench/teamWorker.ts)仅为本次构建清单中带内容摘要、无查询参数、类型匹配、无写入 Cookie 的静态 JS 和 CSS 的 GET 200 响应设置浏览器私有长期缓存。首页、回调、认证、接口、跳转及错误均为 `private, no-store`。不得将身份、草稿、审核意见或运行配置写入静态文件或持久缓存。
- 编辑器和公开车型目录使用独立的内容摘要。改动编辑器后，复核未变的目录仍可复用。登录失效或退出时先卸载编辑器和事件监听，再显示登录表单。复测需同时检查登录入口可见和旧页面内容已清空。
- 复测先确认原生按钮、匿名请求清单和登录回跳，再模拟慢会话、异常身份、脚本或样式获取失败，恢复网络后手动重试。复访缓存用未启用请求拦截的浏览器检查。拆分记录连接耗时、登录前原始资源字节和实测传输量。代理、直连、模拟网络与真机分别记录，只保留所需状态和耗时。

**身份与协作**

- [认证入口](src/workbench/teamAuth.ts) 使用授权码、PKCE、state、nonce 和 RS256 验签。本人依据为固定签发方、客户端及数据库用户的稳定标识。线上配置限定 HTTPS 和 Auth0 默认租户域名。只有回环试用可用本机模拟身份。登录资料由身份服务管理。应用仅保存身份指纹、显示名、角色、会话校验资料及协作记录。工作台退出后本地会话失效，新登录要求重新认证。
- 仅预设站长能初始化管理员。编辑用受邀邮箱在 Auth0 设置自己的密码，站长在工作台绑定用户编号和显示名。最多同时启用五人，含站长。停用保留原稿并使旧会话作废，恢复后须重新登录。站长可关闭已停用成员的草稿或待修改申请以释放车型。
- 每个申请只保存允许字段的建议。团队可读，作者独写。作者在开审前可撤回后修改，站长开审后只能逐项核对、退回或作整单决定。写入按会话有效性、目录摘要、修订号和操作编号核对，单条条件写入追加一个修订，重复请求不重复创建。每车可同时有一份进行中的车型修订和一份版本申请。碰撞线索不生成成绩或署名。采纳仅记录建议与作者，不公开署名、不合入正式数据。
- 旧基线申请停止编辑和审核，须另行核对。支持按权限查看已保存附图与回执。尚未支持跨基线迁移、正式版本绑定或直接发布。出现正式 versions.json 时团队构建主动停止。站长若要停用编辑，应先在工作台撤销访问，再处理托管账号。当前没有对接身份提供方的账号变更通知。

**问卷初审、同车比对与署名**

- [第二次迁移](src/workbench/teamSurveySchema.ts)只新增核对单、逐单访问名单和审核历史。新库按顺序执行三次迁移。已有库先核对服务、库、可恢复点及现有结构，按顺序补齐缺少的迁移。迁移和授权数据均不随静态资源分发。旧服务可忽略新增表，不回退正在协作的整库。
- 原问卷、原图、文件名、投稿自由文本、联系方式、署名意愿与实际身份对应表仅存本机仓外。只向负责人明确授权的范围提供人工整理的核对单、公开原始依据和逐张检查并脱敏的核对图。问卷无自助上传和授权接口。核对单固定编号、目录摘要、项目顺序与口径，不覆盖旧单。新增范围、成员或重新启用的账号须单独授权。仅站长能看到同源提示及其他人的建议。
- [工作台接口](src/workbench/teamSurveyStore.ts)复用原登录、会话、请求校验和手机转发路径。授权以编号、有效成员和账号代际共同限定。在协作列表和详情显式请求问卷比对，读取失败要提示，不能显示为没有冲突。问卷页重新读取列表。服务端区分编辑建议与站长决定，核对项目数量、缺证项、建议修订号、当前目录和相关稿件修订。单条条件写入重新核对会话、权限、核对单、修订和稿件变化，同一操作幂等。退回保留历史，变更后旧结论不能用于当前署名。
- [比对规则](src/workbench/teamSurvey.ts)先查公开编号和明确排除的版本。新增车辆仅按带品牌的明确别名提示，禁止模糊命中后认定同车。跨市场、版本不明、限定配置和未知值不判一致。仅同一范围的可比字段使用严格类型比较。仅展示指定结构化字段，文字说明仍需逐项人工核对。IIHS 链接标示车型年，不能据此自动改写发布年或覆盖其他年款成绩。
- [站长确认](src/workbench/teamSurveyDesk.tsx)只登记明确采纳项对应的投稿贡献，初审角色与编辑角色分开留痕。同源不能充当独立复核。同一人既投稿又编辑同车同版本同一项，按确认的贡献记录去重，不能仅凭昵称合并。按原问卷的公开意愿处理署名，未授权公开的身份不展示。
- 贡献核对清单只含格式版本、生成时间、问卷号、审核修订和已采纳项名称。站长在本机比对原件和最新决定。清单无签名，只供核对，不能作为审批凭据、车型复核单或发布文件。不得自动修改 `contributors`、`safetyProfile`、碰撞记录、原问卷状态或正式目录。公开署名按受保护字段单独审查。
- 「发布准备」只提示现有交接条件。新车、碰撞资料、已核验车型与其他受保护修订不开放普通下载。问卷与申请不相互替代或自动采纳。正式发布仍需站长决定范围、通过对应审批和独立数据变更检查，再合并部署验收。

#### 团队图片与发布回执

- 站长默认用[编辑体验](src/workbench/teamEditorMode.ts)在内存演练，向工作台只读请求。正式编辑另行确认，由固定站长账号逐次显式选择。仅作者可改稿、撤回或上传。站长原角色不变，不可审核自己的投稿。问卷终审仍在站长视角。
- [第三次迁移](src/workbench/teamGallerySchema.ts)新增六表。图片访问名单按成员与账号代际绑定，问卷核对图沿用逐单授权。新增与恢复的编辑没有自动取图权限。每次读取核对登录会话、成员状态和授权，稿件附图还要匹配申请、作者、车型、类型和对应目录。未挂入修订的预览图只允许原作者在可编辑状态取回。目录更新后不使用新版图片序号回放旧图。
- [处理](src/workbench/teamMarkup.tsx)在浏览器本地裁剪、实色遮挡并重新编码，预览确认后才上传。服务端仅接收分段、去元数据的基线 JPEG，校验尺寸和摘要。单图上限 360 KiB、每边 16 至 2048 像素，每单最多 12 个图片项，同稿累计成图上限 36 个，新稿图片总量按 Base64 编码前 1.5 亿字节设限。仅回收过期的未完成传输分段。编辑须确认隐私与授权，技术校验不能代替人工复核。
- 既有资料图只改分类和图注。新图默认仅作核对，碰撞和版本申请仅可附核对图。问卷原件保持本机隔离，明确授权后用本机离线程序逐张检查、裁剪、实色遮挡和去除元数据，不生成或补绘原件。脱敏核对图只进入指定人员可读的私有表，不进代码、静态构建或主站复核包。
- 普通复核单不含图片。站长可在采纳的车型修订或新车稿件中另取资料图复核包。包只含建议展示项，无签名。核对授权和内容后，运行 `py -3 -I -B -X utf8 scripts/prepare_team_gallery.py <仓外复核包> <仓外新目录>`。新增车型另加 `--public-id <独立公开编号>`。处理新图须安装 Pillow。脚本比对 Git 目录摘要和当前文件，复核来源、图注及图像，仅在仓外输出 `REVIEW.json` 和所需 WebP。人工逐项对照公开授权、图片、车型、贡献和字段限制，按第 7.4 节准备独立数据 PR。禁止复制整个候选目录或将私有复核包提交入库。
- [发布回执](src/workbench/teamPublication.ts)只在站长决定范围且官网实测后人工登记。匹配当前完整目录摘要、原稿目录摘要、记录类型、申请编号或问卷号、修订号和公开车型编号。仅标记当次实际收录范围、受保护更正或年款待核。原修订和原审核记录保持不变。下次更换目录时重新核对，不能照搬已发布标识。历史问卷不再进入本期署名清单。

**已有安全测试的修正建议**

- [编辑界面](src/workbench/teamReportEditor.tsx)由「提交碰撞线索」选车，或从已保存的车型修订进入。原车历史报告按目录原序展示。每次新建一份独立的 `report` 申请，原稿有未保存内容或写入结果待核对时不可切换。草稿只在作者点击保存后写入。未改动的字段和已恢复原值的字段不提交。
- [字段校验](src/workbench/teamReportCorrection.ts)由前端与 Worker 共用。普通新线索继续使用机构和官方报告链接。修正建议另带从 0 开始的 `reportIndex` 和至少一项 `fix.*` 差异。服务端用目录摘要、原车编号、原报告序号、机构和原链接共同定位，保存时不能更换报告或转换申请类型。链接修正独立记录并检查同机构官方详情页。旧目录申请继续冻结，无数据库迁移。
- 按原机构及原规程提供评级、星级、得分率和说明。沿用[分项名称与规程判断](src/utils/crashReportDisplay.ts)，不从拟改内容推导另一套规程。欧规新四维中的撞后救援随细项说明核对。有限数值 0 与未填分开，拒绝布尔、非有限数、越界值、清空原资料及未列字段。自由文本按原文呈现。
- 提交前需填写依据摘要。站长逐项核对定位信息与差异，填写审核意见后整单接收或退回。接收后仍待专项核实，禁止输出复核单、写入 `crashTests` 或 `safetyProfile`、继承核验、署名或直接发布。正式更正仍需独立核实原始依据和适用范围，按数据变更流程办理。
- 构建时团队专用组件采用 `src/workbench/team*.tsx`，避免官网样式扫描收录团队表单。验收覆盖普通线索兼容、同车多报告、跨机构拒绝、原值回退、丢失回执、他人只读、站长退回与接收、拒绝导出，两端用隔离账号演练。正式环境只做匿名检查，真实稿件由编辑本人验收。

**工作台优先复核**

- [复核问题](src/workbench/reviewPriority.ts)按原车公开编号维护。只列本批明确入选、仍在公开目录的待核验车，使用当前目录原值。未列入的车型即使填写相同字段也不自动加入。核验完成、退出公开目录或重新缺项后不再显示。本机已有国内细分版本的车不沿用整车提示。更换批次时同时复看问题的适用范围。
- 基础项检查包括正整数最低配气囊数、前后排安全带类型和非占位的一句话摘要。最低配与送测气囊数相同且至少 6 个、气帘未列全系标配时，还需明确短气帘、仅高配或无气帘。指导价下限为 0 时须有说明。这些项目只用于筛选人工任务。价格、配置、证据或安全标签均不因此获得认可。
- [选车组件](src/workbench/components/CarPicker.tsx)只在已有车型修订中接收这份清单。带标记的车同时属于「待核验」。站长入口只读。团队列表和详情只给当前目录未结案的车型修订显示提示。录入草稿不会改变问题、原车或清单，问题文字不写入建议、依据或复核单。核准、采纳和正式发布依原流程分别处理。
- 回归时将清单与预期原车编号逐一核对。检查同名车型、改款、归档、空结果、普通搜索与优先筛选切换。核对手机宽度下选车后的落点、放弃修改前的确认和取消后的原输入。使用隔离身份和独立数据库检查送审、退回、再审、回看，线上真人验收由真实编辑和站长另行完成。

**从团队采纳到本机发布前复核**

1. 站长打开「已采纳」，重新核对原车、建议及公开依据，确认字段中没有个人信息后点「下载复核单」。[团队接口](src/workbench/teamWorker.ts)按站长身份、申请编号、当前修订和目录摘要重新读取已采纳内容。浏览器核对所见内容和返回文件。下载不写入修订，不会标记已发布。
2. [普通修订范围](src/workbench/teamTransfer.ts)仅含仍在公开目录的待核验原车的指导价上下限、价格补充说明、关键词、资料来源补充说明、追加外链。整单有任何其他字段均停止。已核验车的资料修订、核心配置、群内共识、新车和碰撞线索分别按提示专项复核。禁止把混合申请拆开以绕开审核。国内版本申请走下方独立流程。
3. 文件为最多 64 KiB 的 UTF-8 JSON，格式名为 `SafeCarTeamReviewV1`，带原目录的 Git 字节摘要、申请类型、公开车型编号和建议字段。没有用户名、内部编号、审核意见、申请标题或依据摘要字段。自由文本和链接仍需人工检查。只在仓外私下交接，接收者另向站长核实文件 SHA-256 和原始依据。摘要可核对传输内容，不能证明身份、审批或来源真实性。
4. 在本机工作台选择「团队复核单」。[只读预检](workbench_server/team_transfer.py)经回环会话、来源、请求校验值和工作台启用状态检查，从固定提交重取原车，核对当前提交、目录、适用范围和允许字段。拒绝重复键、非有限数或布尔代替数字。普通修订还拒绝篡改原链接或已有细分版本的原车，执行可信目录比较、四组校验和原有风险分类，仅允许 `low_risk_ready`。目录有变化时回查最新资料，不能手改摘要。
5. [本机接收页](src/workbench/components/TeamImport.tsx)对照文件、预检结果和原车展示变更。逐项确认后选择「载入未保存草稿」。离开原有未保存草稿仍须确认。手动补充依据、保存、送审，另由独立审核人复核。之后沿用原有的仓外候选导出、正式数据差异检查和单独数据 PR。禁止整包覆盖、自动提交、代为采纳或继承核验与署名。
6. 回归应覆盖站长与编辑权限、旧修订、受保护变更、文件替换、已有版本、新旧页面冲突、反复预览零写入。仅在隔离合成库演练审核和导出。核对主站产物不含工作台接口、本机产物不含团队登录或下载接口、团队产物不含回环接口。工作台代码更新按本节末尾步骤核对。

**国内版本申请的交接**

- 同一复核单格式下，`kind=version` 仅含 `generation`、`modelYear`、`power`、`trim` 和 `sourceUrl` 五个建议字段。原车可以已核验。团队出口和本机页面均限在售目录。历史报告只供查阅，测试年份、海外版本与原车安全结论均不能补作本次资料。无依据的项目保留未知，至少一项身份资料须有值。
- 本机检查来源域名和详情页格式，不访问链接。校验现有申请占用、已登记车系内相同组合和本机映射修订。不从文件接收车系、版本编号、核验状态、原车价格或署名。首次登记须在表单核实车系，已有登记须按本次有依据的项目选择新增类型。已有组合换来源请使用纠错入口。初次选择归入其他车系时，保存环节再次核对全车系组合。
- 载入只打开独立、未保存的版本表单。依据说明须另填，首次手动保存后才可自动保存。提交与核准均沿用[版本申请](#77-阶段-07-b--版本查询申请与线索)的修订、独立审核和冲突保护。本机核准不得写入正式档案。`VERSION_RELEASE_PENDING` 仍阻断正式版本发布。

**成员管理的未保存输入**

- [成员管理](src/workbench/teamMembers.tsx)仅在当前页保留新成员的显示名、用户编号或在改的署名。返回工作台、退出或浏览器离开时检查未保存状态。取消改名不影响未完成的新增表单，只有明确清空或新增成功才移除该表单输入。停用、恢复、改名及新增仍使用原有接口和权限。
- 回执缺失或成员列表残缺时暂停写入。站长点「核对成员列表」重新读取，不重发请求。改名比对原成员编号、署名与状态代次，发现其他窗口已更改时保留输入并要求重新选择。列表不公开身份服务用户编号，不能仅凭同名判定新增账号绑定正确。不要将用户编号、会话或真实资料放入测试、构建产物和交接。

**车型修订的未保存输入**

- 团队新增车型的能源类型与车身形式属于同一份临时选择。列表刷新、筛选及翻页不会清空。切换到其他申请、取消新增或退出时检查离开意图。选择带入表单后，在首个字段修改之前也属于未保存输入。确认放弃、成功切换或进入表单后清除列表中的选择，下次新增须重新选择两项。
- [车型表单](src/workbench/components/CarDraftEditor.tsx)把未完成的输入留在当前页面。气囊数只接受十进制非负整数字符，空值在团队建议中表示未核实。团队上限与[服务端规则](src/workbench/teamContract.ts)一致，为 50。本机回环工作台沿用原有必填校验。禁止把小数截断、把负值改为零、把粘贴的非数字当作清空。原档中的 0 或「否」不能单独证明未配备。
- 指导价以万元为单位，使用十进制文本输入。空串、负值、科学计数法或转换后无法原样保留有效数字的输入均须修正。团队沿用服务端上限 100000。原目录已有三位和四位小数，不统一舍入。团队版本年款留空或填四位年份，代际留空或填安全范围内的正整数。无效输入不得靠删字符或截断变成有效数字，留空仍为待核实。
- 填写外链标题或地址后，点「追加外链」才会进入变更。团队在追加时和服务端保存时均校验来源，原有条目必须按原顺序保留。每份申请最多新增 10 条。入口校验通过只表示格式和域名符合要求，站长仍须核对来源内容。点「清空待追加内容」只放弃这一条未加入的链接。本机回环编辑器将临时输入与已改字段分别记录，撤掉临时输入不丢失其他未保存标记。
- 仅对「官方配置表」接受 `https://www.gac-toyota.com.cn/specs?car=车型名` 和 `https://www.gac-toyota.com.cn/specs/数字编号`。车型名可保留官网原有的 UTF-8 百分号编码。追加和保存保留原地址，拒绝额外查询参数、片段和无效编码。团队校验与本机服务端规则须同时测试。不扩大版本、碰撞线索及其他来源的域名范围。
- 数量无效或外链待追加时，两处保存、提交均不可用。回到列表、刷新申请或退出前，核对是否有未保存输入、审核勾选或意见。取消离开后仍可继续操作。登录失效时仍须清除工作台页面，不将资料写入浏览器持久存储。用隔离身份和本机 D1 复测，线上生效情况见交接。

**审核安全配置**

- 团队建议中，只有安全硬件的可空数量和三态配置用 `null` 表示「未核实」。显示时保留数值 0 和布尔值 `false` 的区别，普通资料说明清空和版本字段继续使用各自规则。原目录、建议、冲突回读的值均不改写。
- 只读详情仅对本次涉及的原档 0 或「否」提示占位风险。若涉及这些气囊项且未另改说明，同步展示原车气囊说明。改动说明时原文仅出现在原资料侧。新的 0 或「否」需核对具体来源与配置。提示和原文不增加审核项，也不产生核验状态或安全标签。

**审核来源对照**

- 团队车型对照只从原目录读取原有来源。通过追加规则校验后，按原数组长度区分保留项与新增项。保留项可展开查看，新增项逐条显示，仍按 `referenceLinks` 一个字段勾选。网址和标题均按原文展示，只有类型使用枚举翻译。
- 只读详情须先通过 [申请校验](src/workbench/teamContract.ts)。新增车型来源和版本来源沿用已备案域名及详情页规则，碰撞线索沿用机构和报告路径匹配。仅对对应字段提供新窗口链接，使用 `noopener noreferrer` 和 `no-referrer`。原有来源、自由文本、编辑中的地址和冲突预览保持纯文本。页面不自动请求来源，打开链接不写入审核记录。
- 隔离复测时拦截所有外部请求，用本机响应核对网址、新窗口、来源页信息、勾选和意见。需要另外人工查证页面内容、适用版本及证据是否充分。

**写入回执和断网恢复**

- 详情读取校验最近 `min(修订号, 80)` 条连续记录，与 [Worker 的详情查询](src/workbench/teamWorker.ts)一致。最新记录的操作、时间、意见须匹配当前进度。非草稿、非撤销申请按提交条件检查摘要、变更与来源，草稿仍可保存空摘要。身份显示名和启停状态可独立更新。
- 同一修订的内容不可变化。列表进入详情核对已有标题等信息，已打开的申请还要比对完整建议。在可见记录连续覆盖两次读取之间的区间且没有保存操作时，送审、开审等进度变化必须保留原建议。超出历史窗口时不推断中间是否保存过。回执矛盾时保留旧页面，写入操作进入只读核对流程。上述检查可发现回复间的矛盾，不能证明首份返回内容真实或证据充分。
- [团队页面](src/workbench/team.tsx)先处理 401 和 419，即使回复不是 JSON 也清除当前会话页面。网络中断、超时、网关错误或修订回复残缺时，不渲染异常正文，不宣称成功。[协作页](src/workbench/components/TeamDesk.tsx)暂停后续写入，允许继续填写。「核对操作结果」只用当前申请编号读取最新修订，不提交当前表单。核对未成功时仍保留输入。
- 收到成功状态码后仍须核对回复内容。登录复查缺项时不替换身份，不延长会话。已确认的用户、角色、状态代次、会话校验值或目录变更仍须清除页面。退出仅在收到 `ok: true` 后显示成功。协作列表、申请、变更字段和修订记录在替换当前视图前先校验，回复不可用时保留原页，允许重读。服务端继续逐请求校验授权。
- 初次保存查无此编号或修订号未推进时，可由本人再次点击保存。原样重试沿用操作编号。上一次请求可能晚于核对到达，当前页面只额外保留一次迟到的保存内容。仅当申请、作者、目录、目标、类型匹配，紧邻的下一次修订确为保存草稿，且按服务端规则规范化的内容完全相同时，才接续该修订。后来补填的文字、未完成数值和待追加外链仍须单独处理。
- 协作进度由服务器裁决。重复请求可能读回比本次写入更晚的修订。遇到不同内容、更晚的修订或未确认的提交、审核等动作，只展示最新内容，由用户决定是否载入。禁止后台重发、合并输入或代审核。页面关闭、登录过期或账号停用后无法找回仅存于本页的输入。不得把草稿写入本地持久存储。
- 复测时在本机模拟发送前中断、已落库但回执丢失、读取中断、回执残缺、两个窗口交错保存、首次核对后写入才到达、提交和审核中断。核对操作应只发一次读取，检查编辑区与审核意见、勾选保留，最终修订连续且无重复写入。

**协作列表与恢复演练**

- 服务端先取每份申请的最新修订，再按本人、待审核或已采纳筛选，最后按最近更新顺序每页返回 40 份。切换筛选或刷新时从第一页开始。列表会随其他人的操作变化。
- 演练仅使用合成资料。暂停写入，核对数据库、目录摘要和迁移版本。保留 `members` 和 `revisions`，已启用问卷的库另保留 `survey_briefs`、`survey_readers`、`survey_reviews`，排除 `sessions`。本地 Wrangler 导出使用 `--local --no-schema` 并为每张保留表指定一次 `--table`。保留各表原始顺序，快照在仓外加密保存。禁止把成员、核对单和稿件信息放入仓库、试用包或公开目录。
- 本机实测 Wrangler 4.176.0 的 `d1 export` 不接受 `--persist-to`。若本机试用使用自定义状态目录，先确认来源是这次演练的合成库。在全新的仓外演练目录用 SQLite 备份接口生成一致副本，保留相对于状态根目录的路径，置于该目录的 `.wrangler/state`。不可只拷主文件而遗漏预写日志。核对来源与副本一致后从该目录执行本地导出，检查只含上述保留表。隔离工作副本可能含演练会话，不可当作交接包。
- 在另一份空的本机 D1 应用同一组迁移，明确指定 `--local` 和新的 `--persist-to` 目录。导入后逐行比较全部保留表，核对 `PRAGMA quick_check` 返回 `ok`、`PRAGMA foreign_key_check` 无结果、会话为空。单独验证托管账号登录。本机恢复通过仅证明快照可用，不能据此覆盖远端数据库。

**免费试运行的接入与验收**

1. 分别记录创建资源与部署的授权。试用期间仅用合成资料，不绑卡、不付费、不调整主站。优先核对现有资源，防止重复创建。D1 在创建后读取实际区域、表数和写入量。远端迁移、上传 Worker 和开放试用地址留到部署授权后。
2. 负责人先在 Auth0 控制台确认能进入试用租户，再用官方工具登录。用 `auth0 tenants list` 核对本机可用租户。网页登录、设备授权和工作台成员是三个独立步骤。若激活被拒绝，先核实登录账号及租户是否匹配，暂停配置，不复用旧设备码。禁止把密码、验证码、管理令牌或审核身份写入交接或构建产物。
3. 试用租户使用默认域名。为团队创建独立的普通 Web 应用，仅启用授权码模式，令牌端点认证方式选 `client_secret_post`，ID 令牌使用 RS256。只启用关闭公开注册的专用数据库连接。按[连接和应用的关联关系](https://auth0.com/docs/api/management/v2/connections/get-connection-clients)复核实际启用的登录方式，保留其他应用的原配置。
4. 在仓外私有副本绑定 `DB` 和同源 `ASSETS`，所有请求先经 Worker。未部署时关闭公开路由、预览地址，保留空回调列表。获准部署后只登记独立 HTTPS 站点的 `/auth/callback`。运行时配置 `TEAM_ORIGIN`、`AUTH_ISSUER`（末尾斜杠）、`CLIENT_ID`、`CLIENT_SECRET` 和 `OWNER_SUB`。敏感值只在平台受控配置中设置，禁止传入 Vite 或前端。
5. 先核对唯一试用库和目标 Worker。Wrangler 部署需 `workers_scripts:write`，本试用无需主站路由或 DNS 写入。使用标准输入批量设置 Worker 密钥，仅回读配置项名称。核验首页与静态资源摘要、未登录接口拒绝访问，再用独立浏览器会话验证站长登录、未受邀账号拒绝、停用与恢复、并发保存、审核和退出。
6. 核对站长身份、免费额度、恢复方案及成员实际使用的网络。工作台使用 Auth0 内置账号库和默认登录域名。以租户实际套餐和[套餐说明](https://auth0.com/pricing)核对可用功能，不将控制台的剩余试用天数写作固定期限。试用期结束后复查套餐及成员登录，不添加付款方式或启用付费功能。

**真实站长首次开通**

- 使用独立空库、独立应用和独立账号连接。确认两套应用分别仅关联各自的内置账号库。站长本人在 Auth0 的用户管理页创建用户，核对连接后自行设置密码。保留试用环境，不从试用库复制账号或稿件。
- 按负责人指定的账号核对应用、连接和 Auth0 用户编号。身份材料留在受控配置内。不要按邮箱、显示名或创建顺序推断站长。部署前关闭新环境的公开地址并保留空回调列表。
- 部署获准后只为新环境设置回调和密钥。由站长本人首次登录，[身份校验](src/workbench/teamAuth.ts)通过后工作台在 D1 创建唯一管理员。复核管理员人数、退出重登以及原试用环境。已有站长时只换 `OWNER_SUB` 会使所有人无法登录。

**新增编辑与协作验收**

站长可从本机桌面「车安图鉴 · 添加编辑（邮箱和署名）」打开原有名单表单，只填本次新增人员。若快捷方式遗失，核对原 `EditorList.cmd` 和 `EditorList.ps1`，先用脚本的 `-Check` 自检，再恢复指向原表单的快捷方式。名单和回执留在原 Windows 用户的私有目录。不要把邮箱、账号编号、名单文件或登录链接参数贴进对话或交接记录。每批分别确认开通人数和发信范围，上批授权不沿用。

1. 站长核对本批新增成员的邮箱、团队显示名和剩余名额。本机名单仅供核对，保存不会自动开通或发信。先检查现有成员和发送记录，避免重复操作。仅在正式应用的专用连接创建账号，按本批名单和发信授权逐人发送 [Auth0 设置密码邮件](https://auth0.com/docs/authenticate/database-connections/password-change)。请求成功只代表平台受理，状态不明时先核对。
2. 站长进入「成员管理」，核对 Auth0 用户编号与显示名，点「添加编辑」。不授予 Auth0 控制台权限。新成员可以查看团队草稿，只能编辑自己的可修改申请。最多同时启用 4 名编辑和 1 名站长。每次添加后复核成员状态，停用不会抹去署名。
3. 署名取自工作台显示名，全团队唯一，最长 24 字。站长在「成员管理」找到编辑，选择「修改署名」，填写新名字后点「保存署名」。成员刷新后，已有草稿、审核历史和采纳记录按原成员编号显示新署名。原稿、修订、账号和权限不变，已停用的编辑仍然停用。工作台署名独立于 Auth0 邮箱、昵称及主站公开署名，碰撞线索不生成署名。
4. 将登录、保存、提交、审核分别验收。编辑本人登录，核对角色和显示名，用有真实依据的修订保存并提交。站长在「待审核」核对作者与变更，依据不足时退回。仅在资料确实符合要求时采纳。真实库不写虚构车型或测试稿件，合成演练在隔离环境运行。

**登录问题排查**

- 首页无法打开时先查网络，Windows 成员可私下领取团队直连包。站长的「本机工作台」入口只启动本地编辑环境。
- 能到登录页时，分开检查[密码重置](https://auth0.com/docs/authenticate/database-connections/password-change)申请、改密成功、身份服务登录和工作台会话。申请受理不能证明密码已修改。只由本人打开最新邮件、输入并保管密码，站长不收取凭据或代登录。
- 连续输错时暂停尝试，先核对正式账号库与[临时登录保护](https://auth0.com/docs/secure/attack-protection/brute-force-protection)。只读核对必要状态，严格区分临时限制和管理员停用。成员完成改密后再核对限制、角色和登录结果，避免反复发信或解除平台保护。

**署名与入口验收**

- [成员接口](src/workbench/teamWorker.ts)核对站长会话、目标编辑编号、原署名和成员状态版本，在同一条 SQL 中只更新成员名。重名、原名或状态版本已变化时返回 409，刷新核对后再操作。改名不会递增登录会话使用的状态版本。复核身份以成员编号和身份绑定为准，原邀请名单可能保留旧名。用隔离库检查两个窗口同时改名、重名、停用后改名和编辑未保存的输入。
- 遇到首页超时，先确认使用正式入口，分别核对手机流量与 Wi-Fi 下的首页、静态资源、跳转登录和返回工作台。记录失败阶段和错误码，避免收集含参数的回调链接。未登录调用会话接口返回 401 属预期行为。不能以单一网络成功代替目标网络或成员本人验收。
- 工作台入口、运行时允许的来源和 Auth0 的精确回调须配套核对。准备新域名和 DNS 不会自动完成入口切换。切换前另行确认部署范围、旧入口保留及恢复方式，不改主站解析，不使用通配回调。

**已有环境的代码更新**

1. 对照交接记录、工作树差异和最近一次部署的构建摘要，确认待部署代码包含线上已验收功能。核对目标 Worker、D1 绑定、目录摘要、迁移和受控配置名称，保留上一个可用包。只改代码时沿用原绑定和精确回调，不重复初始化站长或导入试用数据。
2. 取得本次部署授权后仅更新指定环境。回读生效版本，按构建摘要复核首页、脚本和样式。检查匿名接口返回 401、登录跳转和成员权限。正式库可验证改名表单和取消操作，改名写入测试使用隔离库。回退代码不会还原成员署名或其他数据库内容。

参考 [Workers 静态资源路由](https://developers.cloudflare.com/workers/static-assets/binding/)、[D1 本地开发](https://developers.cloudflare.com/d1/best-practices/local-development/)、[Auth0 授权码与 PKCE](https://auth0.com/docs/get-started/authentication-and-authorization-flow/authorization-code-flow-with-pkce/call-your-api-using-the-authorization-code-flow-with-pkce) 和 [关闭注册](https://support.auth0.com/center/s/article/Disable-Signups-at-Connection-Level)。

#### 团队工作台的 Windows 直连包

仅当正式地址在普通浏览器中无法访问时使用。站长在能访问两家公共解析服务的机器上运行下列命令，按提示输入受邀成员正在使用的 HTTPS 根地址。父目录需要已存在，目标目录必须全新且在仓外。不要输入登录链接、回调参数或账号。

```powershell
py -3 -I -B -X utf8 scripts/build_team_direct.py "$env:LOCALAPPDATA\SafeCarTeam-01"
```

- 生成时将同一主机名提交给 [Cloudflare](https://developers.cloudflare.com/1.1.1.1/encryption/dns-over-https/make-api-requests/dns-json/) 和 [Google](https://developers.google.com/speed/public-dns/docs/doh/json) 查 A 记录。只接受两方同时返回且落在 [Cloudflare 公布范围](https://www.cloudflare.com/ips/) 的两个不同 IPv4 地址。任一步失败都不分发。生成包内含团队地址，仅私下提供给受邀成员。
- `Start.cmd` 和 `Backup.cmd` 先找 Edge，再找 Chrome。每个地址使用独立浏览器配置目录和隐私窗口，保留 HTTPS 域名、证书校验和原登录回调。仅对工作台主机指定连接地址和 [HTTP/3](https://developers.cloudflare.com/speed/optimization/protocol/http3/)。不改系统解析、代理、浏览器日常配置或云端。整个专用进程直接联网，身份服务仍需正常解析。浏览器可能在本机保留配置目录。
- 关闭专用窗口后分别复测两个文件。核对原首页、匿名会话 401、登录后应返回的原回调地址。真实成员另验登录和回跳。若网络不支持 UDP 443、地址变化或[浏览器启动参数](https://www.chromium.org/developers/how-tos/run-chromium-with-flags/)失效，回到普通入口，换网络或在新目录重新生成后复测。禁止忽略证书告警、修改系统安全策略或放宽回调。手机、微信及不同运营商分开验收。

#### 团队工作台的手机连接测试

1. 分别记录设备、网络和浏览器。先看同一网络上的官网列表，再看团队入口。原首页自带登录按钮，按钮出现前一直空白时，先查首页请求。普通链接和二维码不携带 Windows 浏览器的启动参数。
2. 临时预览与正式账号隔离。第一段验证手机能否显示预览页，第二段由测试服务向固定工作台首页新发匿名 GET，对照已发布首页的摘要。禁止转发客户端查询参数、Cookie 和请求头，禁止接受用户指定的目标、跟随跳转、返回原网页或接入稿件库。发版更换首页后需重新核对摘要。
3. [EdgeOne 预览链接](https://pages.edgeone.ai/document/domain-overview)在大陆有时效。用独立浏览器实测平台签发的完整链接，勿公开临时参数或二维码。页面未出现便收到 401 时先核对预览授权与期限。匿名会话接口返回的 401 另行判断。服务端截止后不再访问原站。
4. 两段通过只说明能经测试服务读取匿名首页。正式验收使用[独立手机入口](#团队工作台的独立手机入口)。分发的链接和二维码只包含该入口的 HTTPS 首页。勿转发平台预览签名、授权页、回调链接或管理工具。

#### 团队工作台的独立手机入口

仅用于同一团队的第二个 HTTPS 入口。原团队服务仍管理身份、应用密钥、角色、目录和唯一一份协作库。备用线路的托管服务会处理本次会话、登录回调及稿件流量。运行日志不得记录请求正文、认证头、Cookie、完整回调地址或内部响应头。仅向获邀成员提供入口。

1. **构建与隔离**。先按上文运行 `npm.cmd run build:team`。将 `SAFECAR_TEAM_OUT` 改为另一个全新仓外绝对路径，运行 `npm.cmd run build:team-entry`。[独立构建](src/workbench/teamBuild.ts)仅生成两个 [EdgeOne 函数](https://pages.edgeone.ai/document/edge-functions)、包说明和 robots 文件。不要上传父目录、仓库、私有配置或团队服务包。核对免费工作区、独立上传项目和生产环境，官网项目及预览环境不得设置生产入口凭据。
   - `index.js` 与 `[[default]].js` 内容须相同，产物保留独立声明 `export async function onRequest(...)`。实测仅用别名导出时，上传会成功但两条路由均返回 404。修改构建后，以原样发布包做无生产配置的预览。核对函数编译日志，再验证首页、会话和登录均返回本应用的 503 JSON，无跳转及 Cookie。若返回平台 404，不要发布。
2. **开通顺序**。核对原 Worker 版本、D1 绑定和现有 [Auth0 Web 应用](https://auth0.com/docs/get-started/applications/application-settings)。只给新子域配置平台实际分配的 [CNAME](https://pages.edgeone.ai/document/how-to-configure-a-dns-cname-record)，不要沿用官网目标。DigitalPlat 的目标需保留末尾英文句点，防止面板自动再拼一次主域。分别从权威服务器和公共解析核对结果。先用无账号的准备页核验新域名及[免费证书](https://pages.edgeone.ai/document/apply-for-free-certificate)。只向原应用追加新 HTTPS 源的精确 `/auth/callback`，保留原回调。禁止通配、放开跨域或改动成员权限。
3. **受控配置**。在服务端生成一次 32 字节安全随机数，编码成 64 个小写十六进制字符。独立项目仅在生产运行时设置 `TEAM_ENTRY`，JSON 字段为 `origin`（新 HTTPS 源）、`upstream`（原 Worker HTTPS 源）、`issuer`（原身份服务地址）和 `token`（上述字符串）。两个源均不带末尾斜杠，身份服务地址带末尾斜杠。原 Worker 的[受控配置](https://developers.cloudflare.com/workers/configuration/secrets/)另增 `TEAM_GATEWAY`，其 JSON 仅含相同的 `origin` 和 `sha256`（对 token 字符串的 UTF-8 字节取 SHA-256，转小写十六进制）。保持 `TEAM_ORIGIN` 与五项原配置、静态资源绑定和数据库不变。禁止在命令行参数、前端变量、预览包或主站构建中传值。先验 Worker 版本与原入口，再开通备用入口。
4. **请求约束**。[入口](src/workbench/teamGateway.ts)仅接受精确主机。首页及带摘要的脚本、样式从原发布包匿名读取，保留首页 CSP 及同源表单来源。认证和协作请求只接受[现有方法和路径](src/workbench/teamTransport.ts)，由服务器向原 Worker 的固定内部路径发送一次经认证的 POST，禁止跟随上游跳转或自动重发。两端校验写入来源，原服务校验 CSRF 和权限。仅允许指定身份服务的授权页及本地回跳。登录状态、Cookie 与会话摘要按入口分开，保留原会话。禁止公共缓存、客户端指定上游或透传任意请求头。
5. **验证与停用**。平台实测请求流可能给出 `ArrayBuffer`，需与 `Uint8Array` 一并按字节计数。先用模拟响应验中文分块、32 KiB 上限、跨站拒绝和两条独立 Set-Cookie。正式环境复查两端资源摘要、未登录 401、登录 303、精确回调及真实成员回跳。站长与编辑分别验权限和已有稿件，真实修订由本人据实保存送审。若备用入口异常，先停用该入口或恢复静态准备页，撤下新增回调和受控配置，复核原入口。必要时切回已确认的旧 Worker 版本，不回滚 D1。若撤销托管绑定，先处理相应的 DNS 记录以免悬空。
