# 车安图鉴（safecar-atlas）开发与数据录入规范

## 共同规则

先确认[本次授权与协作规则](AGENTS.md)和[当前交接](docs/HANDOFF.md)。下表把任务指向现行细则。一个任务跨多个领域时，连同相关保护条款一起核对。后面的章节目录供定位旧链接，不必逐章加载。

- **依据与版本**　逐项核对原始证据、市场、年款和配置。未知保留未知。不得把海外结果、某一送测配置或投稿采纳推广到整车。保留公开 ID、既有报告、署名和核验历史。
- **变更与授权**　先确定可信基线。纯代码重构不触碰正式车型与图片；数据变更可同步更新 `docs/HANDOFF.md`（配套 CI 规则随 P0-PR2 生效）。高风险变更按对应流程复核，合入、部署与官网验收分别记录。禁止绕过阻断。凭据、私钥、问卷原件与运行库都留在仓外。
- **验证与交接**　从工作树根目录运行范围相关检查。Windows 日常使用 `py -3 -B -X utf8` 和 `npm.cmd`（CI 保持 `-I -B -X utf8`）。核对 `git status --short --branch`、`git diff --check` 与新增文件清单。区分本地、模拟、远端和未验证结论，按[收尾与交接](AGENTS.md#5-收尾与交接)交接。

## 任务索引

| 这次要做什么 | 先读 | 同时核对 |
| --- | --- | --- |
| 本地启动、定位实现或执行测试 | [工程结构与命令](docs/development/project.md) | [运行入口](README.md) |
| 录入车型、报告或图片 | [字段、模板与图片](docs/development/catalog.md) | [候选隔离](docs/development/protection.md#72-隔离候选)、[插画核准与展示](docs/development/catalog.md#4-车型参考图与证据图)、[四组验收](docs/development/review.md#62-发布前四组硬性验收标准scriptsvalidate_carspy) |
| 改主站、检索或在售目录 | [展示和筛选](docs/development/site.md) | [界面设计](DESIGN.md)、[前端复测](docs/development/review.md#62-发布前四组硬性验收标准scriptsvalidate_carspy) |
| 处理问卷、核对署名 | [指定编号预览与整批登记](docs/development/review.md#61-腾讯问卷纠错补录标准操作防误合并防错车防脑补) | [同车比对](docs/development/team.md#问卷初审同车比对与署名) |
| 比较目录、备份、恢复或准备发布 | [数据保护与发布边界](docs/development/protection.md) | [检查工作流](.github/workflows/ci.yml) |
| 复核待核验整车、办理单车签发 | [整车核验与单车签发](docs/development/approvals.md#整车核验与单车签发) | [发布边界](docs/development/protection.md#74-发布边界)、当次可信主线和独立角色登记 |
| 更正已核验车辆、追加资料图或来源链接、复核审批范围 | [专项与签发限制](docs/development/approvals.md) | [可信比较](docs/development/protection.md#71-版本对比)、[荣放单图限制](docs/development/approvals.md#荣放单张资料图专项规则)、[轩逸单链接限制](docs/development/approvals.md#轩逸官方配置表单链接专项规则)、所选基线的策略和公钥 |
| 处理本机草稿、离线候选与导出 | [本机工作台](docs/development/workbench.md) | [自检、缺库处理与输入保护](docs/development/workbench.md#本机写入与中断恢复)、[导出待确认和回执](docs/development/workbench.md#本机候选包的导出结果)、[人工采纳](docs/development/team.md#从团队采纳到本机发布前复核) |
| 开发版本查询、申请或回读 | [版本与快照](docs/development/versions.md) | [草稿重试与预览返回](docs/development/workbench.md#本机写入与中断恢复)、[正式版本停发与演练](docs/development/release.md) |
| 换机、恢复团队库或更换目录 | [持久表、账号代次、历史修订与未结稿](docs/development/team.md#协作列表与恢复演练) | [本机日志与审计恢复](docs/development/workbench.md#本机写入与中断恢复)、[公开项目备份](docs/development/protection.md#73-备份与恢复演练) |
| 维护团队服务、稿件、图片与登录 | [团队工作台](docs/development/team.md) | [写入恢复](docs/development/team.md#写入回执和断网恢复)、[运维检查](docs/development/team.md#已有环境的代码更新) |
| 查旧条款或还原某次操作 | [规范归档](DEVELOPMENT-ARCHIVE.md) | [交接归档](docs/HANDOFF-ARCHIVE.md)中的日期、提交和适用范围 |

## 章节目录

以下链接沿用原编号，直接打开对应专题。文中命令的工作目录仍为仓库根目录。

### 工程与目录

- <a name="1-技术栈与项目目录架构"></a>[1. 技术栈与项目目录架构](docs/development/project.md#1-技术栈与项目目录架构)
- <a name="目录与文件职责"></a>[目录与文件职责](docs/development/project.md#目录与文件职责)

### 车型资料

- <a name="2-srctypescarts-核心数据结构与枚举速查"></a>[2. `src/types/car.ts` 核心数据结构与枚举速查](docs/development/catalog.md#2-srctypescarts-核心数据结构与枚举速查)
- <a name="21-carmodel-顶层字段"></a>[2.1 `CarModel` 顶层字段](docs/development/catalog.md#21-carmodel-顶层字段)
- <a name="22-核心枚举合法取值"></a>[2.2 核心枚举合法取值](docs/development/catalog.md#22-核心枚举合法取值)
- <a name="3-日常录入-srcdatacarsjson-标准模板"></a>[3. 日常录入 `src/data/cars.json` 标准模板](docs/development/catalog.md#3-日常录入-srcdatacarsjson-标准模板)
- <a name="模板-a国内权威实测--多机构测试车c-iasi--c-ncap"></a>[模板 A：国内权威实测 / 多机构测试车（`C-IASI` + `C-NCAP`）](docs/development/catalog.md#模板-a国内权威实测--多机构测试车c-iasi--c-ncap)
- <a name="31-防幻觉与多机构自动化同步规范"></a>[3.1 防幻觉与多机构自动化同步规范](docs/development/catalog.md#31-防幻觉与多机构自动化同步规范)
- <a name="模板-b仅海外测试车型需补全-domesticdiffnote"></a>[模板 B：仅海外测试车型（需补全 `domesticDiffNote`）](docs/development/catalog.md#模板-b仅海外测试车型需补全-domesticdiffnote)
- <a name="模板-c暂无官方碰撞测试群友共创未测车"></a>[模板 C：暂无官方碰撞测试（群友共创未测车）](docs/development/catalog.md#模板-c暂无官方碰撞测试群友共创未测车)
- <a name="4-车型参考图与证据图"></a>[4. 车型参考图与证据图](docs/development/catalog.md#4-车型参考图与证据图)
- <a name="跨车共用图片"></a>[跨车共用图片](docs/development/catalog.md#跨车共用图片)

### 主站

- <a name="5-核心前端逻辑与避坑约定"></a>[5. 核心前端逻辑与避坑约定](docs/development/site.md#5-核心前端逻辑与避坑约定)
- <a name="官网顶部的两项更新日期"></a>[官网顶部的两项更新日期](docs/development/site.md#官网顶部的两项更新日期)
- <a name="51-公开目录和在售范围"></a>[5.1 公开目录和在售范围](docs/development/site.md#51-公开目录和在售范围)

### 问卷与测试

- <a name="6-腾讯问卷纠错补录工作流与四组硬性验收标准"></a>[6. 腾讯问卷纠错/补录工作流与四组硬性验收标准](docs/development/review.md#6-腾讯问卷纠错补录工作流与四组硬性验收标准)
- <a name="61-腾讯问卷纠错补录标准操作防误合并防错车防脑补"></a>[6.1 腾讯问卷纠错/补录标准操作（防误合并、防错车、防脑补）](docs/development/review.md#61-腾讯问卷纠错补录标准操作防误合并防错车防脑补)
- <a name="62-发布前四组硬性验收标准scriptsvalidate_carspy"></a>[6.2 发布前四组硬性验收标准（`scripts/validate_cars.py`）](docs/development/review.md#62-发布前四组硬性验收标准scriptsvalidate_carspy)

### 目录保护

- <a name="7-阶段-0-数据保护"></a>[7. 阶段 0 数据保护](docs/development/protection.md#7-阶段-0-数据保护)
- <a name="71-版本对比"></a>[7.1 版本对比](docs/development/protection.md#71-版本对比)
- <a name="72-隔离候选"></a>[7.2 隔离候选](docs/development/protection.md#72-隔离候选)
- <a name="73-备份与恢复演练"></a>[7.3 备份与恢复演练](docs/development/protection.md#73-备份与恢复演练)
- <a name="74-发布边界"></a>[7.4 发布边界](docs/development/protection.md#74-发布边界)

### 审批与更正

- <a name="75-高风险变更可信人工审批机制阶段-03-pr-1"></a>[7.5 高风险变更可信人工审批机制（阶段 03 PR-1）](docs/development/approvals.md#75-高风险变更可信人工审批机制阶段-03-pr-1)
- <a name="当前登记与适用范围"></a>[当前登记与适用范围](docs/development/approvals.md#当前登记与适用范围)
- <a name="已核验车型的配置更正预查"></a>[已核验车型的配置更正预查](docs/development/approvals.md#已核验车型的配置更正预查)
- <a name="三车配置更正专项规则"></a>[三车配置更正专项规则](docs/development/approvals.md#三车配置更正专项规则)
- <a name="第九代凯美瑞单车更正规则"></a>[第九代凯美瑞单车更正规则](docs/development/approvals.md#第九代凯美瑞单车更正规则)
- <a name="荣放单张资料图专项规则"></a>[荣放单张资料图专项规则](docs/development/approvals.md#荣放单张资料图专项规则)
- <a name="轩逸官方配置表单链接专项规则"></a>[轩逸官方配置表单链接专项规则](docs/development/approvals.md#轩逸官方配置表单链接专项规则)
- <a name="安全边界与投递契约"></a>[安全边界与投递契约](docs/development/approvals.md#安全边界与投递契约)
- <a name="阶段-03-pr-1-字段边界"></a>[阶段 03 PR-1 字段边界](docs/development/approvals.md#阶段-03-pr-1-字段边界)
- <a name="投递限制与远端验收"></a>[投递限制与远端验收](docs/development/approvals.md#投递限制与远端验收)
- <a name="负责人离线审批操作步骤人工补偿控制"></a>[负责人离线审批操作步骤（人工补偿控制）](docs/development/approvals.md#负责人离线审批操作步骤人工补偿控制)
- <a name="harden-01-合并前强制人工复核"></a>[HARDEN-01 合并前强制人工复核](docs/development/approvals.md#harden-01-合并前强制人工复核)
- <a name="密钥生命周期与信任边界"></a>[密钥生命周期与信任边界](docs/development/approvals.md#密钥生命周期与信任边界)

### 本机工作台

- <a name="76-阶段-08-离线-ai-辅助提取与本地工作台并排人工采纳"></a>[7.6 阶段 08 离线 AI 辅助提取与本地工作台并排人工采纳](docs/development/workbench.md#76-阶段-08-离线-ai-辅助提取与本地工作台并排人工采纳)
- <a name="仓外离线提取流水线零-key--dsh-回放优先"></a>[仓外离线提取流水线（零 Key / `dsh` 回放优先）](docs/development/workbench.md#仓外离线提取流水线零-key--dsh-回放优先)
- <a name="本地贡献者工作台导入与并排人工采纳"></a>[本地贡献者工作台导入与并排人工采纳](docs/development/workbench.md#本地贡献者工作台导入与并排人工采纳)
- <a name="无-ai--断网--不可用时的纯人工回退"></a>[无 AI / 断网 / 不可用时的纯人工回退](docs/development/workbench.md#无-ai--断网--不可用时的纯人工回退)
- <a name="本机一键启动与一次性令牌登录仅限回环地址"></a>[本机一键启动与一次性令牌登录（仅限回环地址）](docs/development/workbench.md#本机一键启动与一次性令牌登录仅限回环地址)
- <a name="本机候选包的导出结果"></a>[本机候选包的导出结果](docs/development/workbench.md#本机候选包的导出结果)
- <a name="工作台全面大白话中文化与展示红线pr-21"></a>[工作台全面大白话中文化与展示红线（PR #21）](docs/development/workbench.md#工作台全面大白话中文化与展示红线pr-21)

### 版本与快照

- <a name="77-阶段-07-b--版本查询申请与线索"></a>[7.7 阶段 07-B · 版本查询、申请与线索](docs/development/versions.md#77-阶段-07-b--版本查询申请与线索)
- <a name="78-阶段-07-b3--正式版本快照和复核记录离线契约"></a>[7.8 阶段 07-B.3 · 正式版本快照和复核记录（离线契约）](docs/development/versions.md#78-阶段-07-b3--正式版本快照和复核记录离线契约)
- <a name="公开快照"></a>[公开快照](docs/development/versions.md#公开快照)
- <a name="审核与发布的分界"></a>[审核与发布的分界](docs/development/versions.md#审核与发布的分界)
- <a name="79-阶段-07-b4--版本数据保护与恢复本地实现"></a>[7.9 阶段 07-B.4 · 版本数据保护与恢复（本地实现）](docs/development/versions.md#79-阶段-07-b4--版本数据保护与恢复本地实现)
- <a name="710-阶段-07-b5--主站只读加载与整包回退本地实现"></a>[7.10 阶段 07-B.5 · 主站只读加载与整包回退（本地实现）](docs/development/versions.md#710-阶段-07-b5--主站只读加载与整包回退本地实现)
- <a name="711-阶段-07-b6a--工作台正式版本回读本地实现"></a>[7.11 阶段 07-B.6a · 工作台正式版本回读（本地实现）](docs/development/versions.md#711-阶段-07-b6a--工作台正式版本回读本地实现)

### 版本演练

- <a name="712-阶段-07-b6b--版本发布演练与停发条件仓外验证"></a>[7.12 阶段 07-B.6b · 版本发布演练与停发条件（仓外验证）](docs/development/release.md#712-阶段-07-b6b--版本发布演练与停发条件仓外验证)
- <a name="713-阶段-07-b6c--负责人本人审核与离线签发职责已确定仓外演练"></a>[7.13 阶段 07-B.6c · 负责人本人审核与离线签发（职责已确定，仓外演练）](docs/development/release.md#713-阶段-07-b6c--负责人本人审核与离线签发职责已确定仓外演练)
- <a name="714-阶段-07-b6d--首次版本登记专用授权校验本地实现未启用"></a>[7.14 阶段 07-B.6d · 首次版本登记专用授权校验（本地实现，未启用）](docs/development/release.md#714-阶段-07-b6d--首次版本登记专用授权校验本地实现未启用)
- <a name="715-阶段-07-b6e--双版本审批与投递控制本地合成演练"></a>[7.15 阶段 07-B.6e · 双版本审批与投递控制（本地合成演练）](docs/development/release.md#715-阶段-07-b6e--双版本审批与投递控制本地合成演练)
- <a name="716-阶段-07-b6g--跨环境撤销可信回执与恢复方案及仓外合成演练"></a>[7.16 阶段 07-B.6g · 跨环境撤销、可信回执与恢复（方案及仓外合成演练）](docs/development/release.md#716-阶段-07-b6g--跨环境撤销可信回执与恢复方案及仓外合成演练)
- <a name="状态由谁决定"></a>[状态由谁决定](docs/development/release.md#状态由谁决定)
- <a name="可信回执"></a>[可信回执](docs/development/release.md#可信回执)
- <a name="异常恢复顺序"></a>[异常恢复顺序](docs/development/release.md#异常恢复顺序)
- <a name="717-阶段-07-b6h--两份记录同时回退的检测仓外合成"></a>[7.17 阶段 07-B.6h · 两份记录同时回退的检测（仓外合成）](docs/development/release.md#717-阶段-07-b6h--两份记录同时回退的检测仓外合成)
- <a name="718-阶段-07-b6i--正式接入前的服务与验收选择仅方案"></a>[7.18 阶段 07-B.6i · 正式接入前的服务与验收选择（仅方案）](docs/development/release.md#718-阶段-07-b6i--正式接入前的服务与验收选择仅方案)
- <a name="负责人实际操作"></a>[负责人实际操作](docs/development/release.md#负责人实际操作)
- <a name="服务选型与最小权限"></a>[服务选型与最小权限](docs/development/release.md#服务选型与最小权限)
- <a name="免费预算和维护工作"></a>[免费预算和维护工作](docs/development/release.md#免费预算和维护工作)
- <a name="接入顺序与验收标准"></a>[接入顺序与验收标准](docs/development/release.md#接入顺序与验收标准)
- <a name="719-阶段-07-b6j--本地可信回执与执行权限隔离演练"></a>[7.19 阶段 07-B.6j · 本地可信回执与执行权限隔离演练](docs/development/release.md#719-阶段-07-b6j--本地可信回执与执行权限隔离演练)
- <a name="谁可以请求什么"></a>[谁可以请求什么](docs/development/release.md#谁可以请求什么)
- <a name="取证和一次性记录"></a>[取证和一次性记录](docs/development/release.md#取证和一次性记录)

### 团队工作台

- <a name="720-团队工作台的构建与运维"></a>[7.20 团队工作台的构建与运维](docs/development/team.md#720-团队工作台的构建与运维)
- <a name="团队图片与发布回执"></a>[团队图片与发布回执](docs/development/team.md#团队图片与发布回执)
- <a name="团队工作台的-windows-直连包"></a>[团队工作台的 Windows 直连包](docs/development/team.md#团队工作台的-windows-直连包)
- <a name="团队工作台的手机连接测试"></a>[团队工作台的手机连接测试](docs/development/team.md#团队工作台的手机连接测试)
- <a name="团队工作台的独立手机入口"></a>[团队工作台的独立手机入口](docs/development/team.md#团队工作台的独立手机入口)
