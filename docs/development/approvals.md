# 审批范围与负责人复核

[开发指南](../../DEVELOPMENT.md) · [当前交接](../HANDOFF.md)

先读[保护与发布边界](protection.md)。核对本次可信提交中的[策略](../../scripts/approval_policy.json)与公钥。示例和过往签发均不授权新操作。

## 7.5 高风险变更可信人工审批机制（阶段 03 PR-1）

高风险正式数据变更（触发 `catalog_guard.py` 阻断项，如已核验记录修改、批量安全字段改动、批量清空、安全字段删除或类型变化）默认拒绝，严禁通过放宽保护阈值、关闭保护程序、临时跳过 CI 或在候选 PR 内自声明 `approved=true` 绕过。

### 当前登记与适用范围

先核对可信基线中策略的 `approvers`、公钥清单及比较器。策略列出可定义的范围，只有登记到审批人且通过对应规则校验的范围才可使用。下表按登记批次列出历史边界。`d260b51` 的 V1 策略为同一把 Ed25519 公钥登记前三项，后续[独立登记](https://github.com/Kaga33/safecar-atlas/pull/96)在 `1b0f478` 增加第四项。[荣放单图登记](https://github.com/Kaga33/safecar-atlas/pull/112)在 `0ed124b` 为原公钥追加第五项。[轩逸单链接登记](https://github.com/Kaga33/safecar-atlas/pull/115)在 `828c49b` 追加第六项。早期检出不含后续权限。每次以实际可信基线为准。

| 已登记范围 | 允许核对的差异 |
| --- | --- |
| `ciasi-assist-note-correction` | 每批最多 8 台。仅限中保研报告 `details.additionalNotes` 中唯一的辅助安全得分率数值及允许的目录更新时间，不得更换评级、链接、报告或核验状态 |
| `ciasi-d19-1016-model-correction` | 只对应零跑 D19 中保研 1016 号报告送测型号中多出的一个 F。比较器固定更正前后目录摘要与字段值。已更正，不能复用于新目录或其他车 |
| `verified-config-20261219` | 仅限[三车配置更正](#三车配置更正专项规则)。轩逸 7 项、朗逸新锐 5 项、卡罗拉 2 项须与固定目录、完整差异、图片清单和十条有序依据一起匹配，不得拆分或追加 |
| `verified-camry-20261220` | 仅限[第九代凯美瑞](#第九代凯美瑞单车更正规则)指定三项和四条有序依据，须核实本次基线已登记且完整匹配。不得沿用三车批次或扩大范围 |
| `verified-rav4-photo-20261224` | 仅限[荣放第五张资料图](#荣放单张资料图专项规则)，同一批次须同时匹配指定图片、图库追加和两项有序依据 |
| `verified-sylphy-spec-20261225` | 仅限[第 14 代轩逸](#轩逸官方配置表单链接专项规则)在原两条报告后追加指定的东风日产配置表，须完整匹配两项有序依据 |

中保研登记及更正见 [#25](https://github.com/Kaga33/safecar-atlas/pull/25)、[#44](https://github.com/Kaga33/safecar-atlas/pull/44) 和[已完成的 D19 勘误](https://github.com/Kaga33/safecar-atlas/pull/45)。三车更正的[专项规则](https://github.com/Kaga33/safecar-atlas/pull/88)与[独立登记](https://github.com/Kaga33/safecar-atlas/pull/89)分开合入。两项通用范围均无登记审批人。正式版本签发无专用登记，保留 `VERSION_RELEASE_PENDING`。禁止将专项登记用于工作台、车型核验、指导价、其他安全配置或版本申请，也不得代替负责人离线签发。

### 整车核验与单车签发

[独立规则](https://github.com/Kaga33/safecar-atlas/pull/104)与[整车角色登记](https://github.com/Kaga33/safecar-atlas/pull/105)分别合入。使用当次可信主线核对登记，此角色可逐车签发，不等于某份档案已经签发。下文第 7.5 节的通用签名命令不可用于整车核验。

- 仅当人工及 AI 都核对过同一整车档案、同一版内容和国内适用范围，且没有影响结论的待处理问题，才列入负责人待决定清单。部分采纳、已上传图片、署名、某项人工确认或问卷审核通过均不能替代整车核验。不要求补齐无依据的数据，必须标清未知和适用范围。后排预紧通常指左右外侧，另有明确资料时单列中间座位，保留例外。
- 维护者可用 `scripts/review_car_verification.py` 在独立工作区只读核对。传入已核实的完整主线提交、车型编号、`--scope` 和国内适用范围。输出的核对编号覆盖基线、车型资料和引用图片的内容。加 `--check` 时从标准输入读取仓外摘要，`editor` 与 `assistant` 各含对应的 `key` 和 `result`，后者明确区分 `whole`、`partial`、`pending`、`changes`，`openIssues` 为尚影响结论的问题数。原始证据与身份留在受控渠道。只核对记录的一致性，不核实身份，不接入工作台写入或发布。核对结果不能生成签名或替代可信比较器。
- 通用审批继续禁止放行 `VERIFICATION`。整车登记有独立校验，工作台、历史专项和普通签名无法触发。禁止前端按车型编号另设例外。以当次可信主线为准，整车角色未登记时只做预检。
- 对已核过的主线提交可运行 `scripts/preview_car_verification.py`。传入完整提交号、车型编号、相同的 `--scope` 和实际核对日期 `--date YYYY-MM-DD`，从标准输入读取上面的仓外核对单。仅使用可信提交中的原档和校验器。两方都为整车通过、未决问题为零、已有配置表或本车带说明的证据图，才可继续。来源分类不能证明资料内容正确，须由人工核实年款和国内适用范围。旧核对号不能跨主线直接复用，资料、范围或引用图片变化须重新核对。
- 登记、本人签发和车型发布分别授权。独立登记只给唯一负责人声明 `wholeCarVerification` 及额外签名用途 `safecar-atlas-whole-car-verification`。同期保持公钥、原有授权和版本槽不变。登记不含任何车型变更。旧版比较器无法识别新增登记，如需回退应先在支持该规则的主线用独立登记变更撤销角色和额外签名用途，再回退代码。
- 仅在独立登记通过、获得单车发布准备授权并复核当次主线后，才可准备独立纯数据提交。以 `catalog_guard.py prepare-whole-car` 接收含 `carId`、`domesticScope`、`date` 和 `notes` 的仓外材料。只准改同一份待核验档案的状态、日期及 `pending-review` 到 `unrated`，不得混入其他字段、换图或修改历史。负责人本人核对后签发，维护者以 `bundle-whole-car` 验签。所有材料与临时凭据均留在受控渠道，禁止接触私钥。只有经授权的独立数据 PR 检查通过并手动合并、官网验收后才算发布。

### 已核验车型的配置更正预查

从已独立核对的可信提交根目录运行 `scripts/review_verified_corrections.py`。参数依次为完整的已核对提交号和仓外核对单绝对路径。工具要求提交号等于当前 HEAD，从该提交读取目录、图片、登记表和校验规则。未提交的车型编辑不会参与。请勿在不可信分支上运行。Windows 示例中的变量分别由维护者指定。

```powershell
py -3 -I -B -X utf8 scripts/review_verified_corrections.py $trustedCommit $externalReviewFile
```

- 本机独立普通文件限 1 MiB，UTF-8 JSON。顶层只含 `schema`（固定为 `SafeCarVerifiedReviewV1`）、`baseCatalogSha256`（可信提交中的 cars.json 原始字节摘要）、`evidenceRefs`（沿用审批依据结构）和 `changes`。依据须为可复核、可引用的资料，避免在摘要中粘贴私有原稿。核对单和候选目录均留在仓外。
- 每项包含 `carId`、点分字段路径 `field`、原值 `before`、建议值 `after` 和对应的 `evidence` 编号数组。编号从 1 开始，每项至少一个，所有依据都须用到。仅在原键缺失时省略 `before`，显式 null 须原样记录。相同字段、父子交叉、未变化项、范围外字段、非有限数及布尔和数字混同均拒绝。
- 工具对照完整结构差异、配置更正范围、工作台字段类型及车型资源检查，只输出 `REVIEW_ONLY` 摘要。返回成功表示完成预查。仍须逐项核对依据、适用年款和原值。摘要中的候选目录使用规范化 JSON，正式审批另须核对实际 Git 文件字节。任何改动、基线推进或登记变化均须重新比对。
- 预查不会生成签发材料、写入正式目录或改变权限。采纳稿件不解除阻断。年款冲突、碰撞报告、价格、原始署名和核验状态均不进入配置更正。需要专项更正时，须先明确批准审批范围，单独登记，并由负责人离线签发。

### 三车配置更正专项规则

`verified-config-20261219` 是已登记的单批范围。规则存在、负责人同意范围、登记审批人、离线签发和网站发布是不同步骤。比较器识别范围名称不会授予权限。不要以中保研登记或工作台的采纳记录替代本批授权。

- 上述预查的 `registeredApprovers` 统计通用配置更正登记。`fixedReview.matches` 单独核对本批核对单（含各字段的依据编号）与预演结果。`fixedReview.registeredApprovers` 仅统计专项登记。匹配成功且登记数为零时仍不能签发。仓外核对单按两空格缩进、UTF-8、LF 及末尾换行预演目录字节，摘要见 `previewRawCatalogSha256`。正式流程仍从实际 Git 提交读取。
- 单批范围限定为三个已核验档案的 7、5、2 处更正。策略只允许 `VERIFIED_FIELD`，限定八种字段路径，无额外信息项或目录元数据。制作材料及验签阶段均核对原目录与新目录的原始字节摘要、全部变动、独立结构差异、未变的图片清单与十条依据的完整有序内容。任何增减、跨车套用、价格或报告变化都不能使用本批范围。基线的目录内容一旦改变，须重新比对，不得自动刷新固定摘要。
- 本批已取得针对具体范围和现有公钥的登记授权。登记变更须单独提交，不能同时授权该次变更中的车型内容。后续签发绑定届时的基线提交、策略、候选字节及有效期。仅负责人在本机离线操作私钥。真实核对单、逐项对照、签名材料及可识别参与者的资料均留在仓外。

### 第九代凯美瑞单车更正规则

`verified-camry-20261220` 只定义一次更正可以匹配的内容。新增规则不登记审批人，不授权签名，不改写在售档案。应从当次可信提交运行[只读预查](#已核验车型的配置更正预查)，核对 `camryReview.matches` 和 `camryReview.registeredApprovers`。前者要求逐项核对单（含依据分配）与正式差异预演均匹配，后者单独计数本范围的登记。原有 `fixedReview` 仍仅指此前三车批次，两个通用范围仍未登记审批人。

- 仅限 `toyota-camry-2024` 的 `hardware.airbags.curtainType`、`hardware.airbags.note` 和 `groupAdvice.oneLiner` 三项，三项一起复核。仅允许三条 `VERIFIED_FIELD`，不得出现附加字段、目录日期、顺序、图片或其他变更。制作和验签均核对前后车型文件的完整字节、规范差异、独立结构差异、图片清单和四条有序依据。目录或依据变化就停止，重新复核。
- 依据以[广汽丰田气囊布局](https://gcloudfile.gac-toyota.com.cn/library/CarComp/camry9.pdf#page=23)和[配置表](https://gcloudfile.gac-toyota.com.cn/library/CarComp/camry9.pdf#page=25)核对气帘。按[中汽测评](https://www.c-ncap.org.cn/evaluation/f5c3d0c569a3ff5ab10a741b4794e8bb)的 2024 年双擎 2.0HG 尊贵版记录，正面 50% MPDB 试验中前排假人「胸腹部」得 1.496/4 分。与[美国 IIHS 测评](https://www.iihs.org/ratings/vehicle/toyota/camry-4-door-sedan/2026)分开表述，不由钢材强度推定设计动机或柱碰结果。历史报告不变。
- 登记数为零时不能签发。登记须负责人单独批准，另走独立登记 PR。签发时只用届时的可信主线和候选提交，负责人本人离线保管和操作私钥。核对单、签名材料和身份留在仓外。不得自动提交、合并或登记回执。

### 荣放单张资料图专项规则

[专项比较](https://github.com/Kaga33/safecar-atlas/pull/111)与[独立登记](https://github.com/Kaga33/safecar-atlas/pull/112)分别合入。以当次可信主线核对登记。只有 `verified-rav4-photo-20261224` 可为以下变更使用 `allowImageChanges`。

- 仅限 `toyota-rav4-gen6-20`。完整保留原四图及顺序，在末尾追加指定四驱豪华版展车参数牌及原署名。牌面未标年款，车型配置、价格、核验和报告均保持不变。
- 签前与验签均检查基线是候选的祖先，策略和公钥取自基线。整个 Git 差异只能包含 `src/data/cars.json` 内的 `evidenceImages` 追加和相应的一个新 WebP 文件，分别对应一项 `VERIFIED_FIELD` 和一项 `IMAGE_ADDED`。同时匹配前后目录原始字节、完整变更、独立结构差异、全量图片清单及两项有序依据的摘要。
- 由负责人核对完整清单并按[离线审批步骤](#负责人离线审批操作步骤人工补偿控制)本人签发。目录、图片、依据、署名或提交变化时重新复核。其他图片及工作台稿件不能沿用此范围。

### 轩逸官方配置表单链接专项规则

[规则 #114](https://github.com/Kaga33/safecar-atlas/pull/114)与[登记 #115](https://github.com/Kaga33/safecar-atlas/pull/115)分开合入。仅 `verified-sylphy-spec-20261225` 可批准本批单链接变化。

- Git 差异仅允许 `src/data/cars.json`。在 `nissan-sylphy-2024` 的 `referenceLinks` 末尾追加[东风日产第 14 代轩逸 1.6L CVT 配置表](https://www.dongfeng-nissan.com.cn/car/sylphy-14th/detail)，类型为 `official-spec`。中保研、IIHS 原链接及顺序保持不变。只允许一项 `VERIFIED_FIELD`，图片、署名、报告、配置、价格、核验状态和其他车型均不变。
- 准备和验签均核对基线是候选的祖先，策略与公钥来自可信基线。逐项比对前后目录的原始字节、全部差异、独立结构差异、图片清单和两项有序依据的摘要。依据依次为[该代车型页](https://www.dongfeng-nissan.com.cn/car/sylphy-14th)与上面的配置表。
- 负责人按[离线审批步骤](#负责人离线审批操作步骤人工补偿控制)核对并签发。不得沿用荣放等其他专项的签名。此范围不授权转载图片、推广到其他代际或据此推断气帘长度、安全带预紧级数与材料强度。

### 安全边界与投递契约
- **可信基线**。除历史初始化外，比较器从 BASE_SHA 取得。仅在 BASE 为 3b6b572755dfcaaf26cd096172ad9f2393077a29 时允许本次引导。实际变更集合必须恰好为工作流列出的八个文件，均须存在且为 100644 普通 blob，审核人映射须为空，公钥文件仅含注释与空行。引导执行旧 BASE 比较器，负责人还需独立审查全部八个文件。
- **正式注册**。引导后，普通比较只使用 BASE 的策略和公钥。任一注册文件变化时，只允许修改 scripts/approval_policy.json 和 scripts/trusted_approvers.pub 中一个或两个文件。BASE 比较器从候选 Git 树读取两份文件作为数据，校验模式、字段和审核人映射。禁止混入任何其他路径。注册内容不能授权本次审批。注册、轮换或撤销应由负责人单独审批，合入后才会成为后续比较的可信基础。
- **空注册**。初始及全部撤销后，策略 approvers 为 {}，公钥文件保留说明注释。无阻断变化正常比较，高风险变化返回 APPROVAL_NO_TRUSTED_APPROVERS。缺少文件、注册表不对应、重复公钥或格式异常均失败。每个匿名标识对应一把不同的 Ed25519 公钥和非空的授权范围列表。
- **唯一投递入口**。只使用 GitHub Actions Repository Secret `CATALOG_APPROVAL_BUNDLE`，一次一份，停用 Repository Variable。仅可信基础门禁步骤的 `env` 绑定该 Secret。保留 `contents: read`、`persist-credentials: false`，禁止改用 `pull_request_target`、PAT、GitHub Environment 或新增写权限。
- **内容限制**。Base64 只编码，不提供加密。凭证仅用匿名标识和可公开的证据摘要，不含姓名、邮箱、问卷、私有证据、附件路径或其他凭据。详细审核记录仅存仓外。签名真实性取决于离线 Ed25519 私钥及可信基础中的公钥，权限取决于基础策略。
- **精确绑定与全量业务差异最小授权**：
  - 审批载荷同时绑定 `policyVersion`、`policySha256`、`baseCommit`、`candidateCatalogMode`（强制 `100644`）、`candidateRawCatalogSha256`（Git 原始 LF blob 字节，拒绝 `WORKTREE`）、`candidateCanonicalCatalogSha256`、`candidateImagesCount`、`candidateImagesManifestSha256`（路径、模式 `100644`、字节摘要与大小）、`allDiffCount`/`allDiffSha256`、`blockingDiffCount`/`blockingDiffSha256`、`blockingCodeCounts`、`approvedItemsDigest`（≤ 20 条时内联 `approvedItems`）、`structuralDiffCount`/`structuralDiffSha256`、`affectedCarCount`/`affectedCarsSha256`、匿名 `approverId`、`scope`、`reason`、`evidenceRefs`、`issuedAt` 与 `expiresAt`（TTL 上限 168 小时）。
  - 签名采用 OpenSSH Ed25519 与固定命名空间 `safecar-atlas-catalog-approval`，验证的字节流与解析使用的规范化载荷字节严格一致。
  - 除对全部 `BLOCK` 项实施白名单校验（未知代码与永久红线代码默认拒绝）外，同步对全部 `INFO` 项与独立完整结构差异（含嵌套对象、数组、父级对象替换、元数据语义与精确字段边界段匹配）执行 `scope` 授权检查：即使合法签名覆盖了超范围 `INFO` 变化或 1 项禁止差异，整份候选仍强制失败。无阻断普通 PR 忽略过期或无关凭证。

### 阶段 03 PR-1 字段边界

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

### 投递限制与远端验收

规范 UTF-8 JSON bundle 上限为 **32 KiB（32768 字节）**。外层只接受标准单行 ASCII Base64，最大 **43692 字节**。先查传输长度，再严格解码、检查实际字节长度、重编码逐字节比对并校验 UTF-8。拒绝空白、换行、错误填充、非规范编码或非规范 bundle，不裁剪、不修复、不分片。超限停止并交负责人重新审查。签名仍覆盖原有规范 payload 字节。

| 字段 | SHA-256 输入 |
|---|---|
| `approvalBundleSha256` | `--out` 写出的规范 bundle 原始字节 |
| `transportSha256` | `--out` 路径追加 `.b64` 所得文件的实际单行 ASCII 字节，无 BOM、无末尾换行 |

门禁入口立即取出并移除凭证，子进程环境不含凭证。解码后仅以受限临时文件交给 BASE 比较器，命令行仅传路径。POSIX 临时目录 0700、文件 0600，正常结束与异常退出均清理。Windows 需单独核实临时目录和输出目录的 ACL，chmod 无法保证完整隔离。凭证不得写入命令行、日志、GITHUB_ENV、GITHUB_OUTPUT、缓存或构建产物。Git 非交互且限时 60 秒，比较器 300 秒，OpenSSH 验签 30 秒，异常仅报告脱敏错误码。

[GitHub 的 Secret 可用性说明](https://docs.github.com/en/actions/how-tos/write-workflows/choose-what-workflows-do/use-secrets)指出，来自 Fork 的 PR 在默认配置下及 Dependabot 触发的工作流无法使用该 Actions Secret。空值视为缺失。无阻断普通 PR 照常比较，纯注册只检查注册内容，高风险变更缺少有效审批则拒绝。禁止为绕过限制改用高权限事件或在 PR 中携带凭证。

**SEC-03 远端隔离 NOT VERIFIED**。[GitHub 日志脱敏](https://docs.github.com/en/actions/reference/security/secure-use)无法保证覆盖所有结构化或转换后的值。另获授权后仅用无敏感内容的临时测试标记，分别核查新增、替换、删除、过期、损坏及缺失凭证的结果。覆盖新 PR 运行和 main push，检查步骤启动信息、正常与异常日志、下载日志和获准的调试日志，确认没有传输串、解码内容、原因、证据或签名泄漏。泄漏时停止投递。另验 Linux 锁定依赖下 `scripts/tests` 至少 **310 项**测试（保留子套件门槛：`OfflineCiasi >= 5`、`OfflineCiasiEndToEnd >= 20`、`OfflineWebP >= 1`、`TrustedApprovalEndToEnd >= 20`、`ApprovalTransport >= 7`，仅允许 Windows `test_junction` 跳过），以及隔离虚拟环境下 `workbench_server/tests` 至少 **83 项**（零跳过）。

### 负责人离线审批操作步骤（人工补偿控制）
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

### HARDEN-01 合并前强制人工复核

已成功的检查可能在凭证过期、替换或删除后仍显示绿色。EdgeOne 独立监听 main push，可能先于 push CI 完成部署。负责人必须串行处理每份高风险审批。

1. 复核可信 main、`BASE_SHA` 与签名中的 `baseCommit`、PR HEAD、实际合成候选、全量差异和范围，确认有效期覆盖合并及 main push CI。
2. 确认上一笔已验收并删除临时 Secret。保存本次双摘要，手工将单行文件内容粘贴到唯一 Repository Secret。
3. 设置后以[全新 pull_request 事件](https://docs.github.com/en/actions/reference/workflows-and-actions/events-that-trigger-workflows#pull_request)触发，例如适用时重新打开 PR。核对新 Run ID、事件类型和候选提交。[仓库 Secret 在运行排队时读取](https://docs.github.com/en/actions/reference/security/secrets)，[重跑沿用原 SHA 与 REF](https://docs.github.com/en/actions/how-tos/manage-workflow-runs/re-run-workflows-and-jobs)，不得依赖旧运行重跑证明凭证新鲜度。
4. 核对新门禁的 `PASS_APPROVED`、可信基础、实际候选、范围、有效期和两项摘要，确认最新 `validate-test-build` Required Check 成功。普通 merge 和 squash 仅完成本地内容一致性模拟。
5. 临合并再次核对当前 main、候选差异、凭证双摘要和有效期。发生变化或无法确认则停止并重新审核。通过后由负责人及时人工合并。
6. 分别确认 main push CI 通过和 EdgeOne 生产验收完成，随后删除临时审批 Secret，仓外归档审核记录。

### 密钥生命周期与信任边界

- 轮换、撤销或丢失恢复均通过独立策略 PR 更新公钥及策略。私钥只用于审批签名。疑似泄露时立即停止审批、删除临时 Secret 并撤销对应公钥。
- 步骤级绑定无法防止同仓库恶意工作流另行读取 Secret。跨策略 PR、过期绿色检查、管理员误操作和 EdgeOne 独立部署窗口仍有风险。继续逐行审查工作流和策略变更，保留生产回滚能力。**扩大协作写权限前必须进一步解决工作流信任边界**，确保未经信任的工作流无法获得审批 Secret。
