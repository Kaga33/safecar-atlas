# 目录比较、隔离、备份与发布

[开发指南](../../DEVELOPMENT.md) · [当前交接](../HANDOFF.md)

普通数据、正式版本与策略注册分别处理。高风险变更另读[审批规则](approvals.md)，正式版本的保护见[版本管理](versions.md)。

## 7. 阶段 0 数据保护

### 7.1 版本对比

从仓库根目录运行，使用 Git 和 Python 3.10+。保护工具只依赖标准库。将下列命令中的 BASE 替换为经确认的完整 Git 提交。检查已提交的分支时不要把当前分支 HEAD 当作变更前版本。

```text
py -3 -B -X utf8 scripts/catalog_guard.py snapshot BASE
py -3 -B -X utf8 scripts/catalog_guard.py snapshot BASE --full
py -3 -B -X utf8 scripts/catalog_guard.py compare BASE
py -3 -B -X utf8 scripts/catalog_guard.py compare BASE HEAD --json
py -3 -B -X utf8 scripts/catalog_guard.py verify BASE
py -3 -B -X utf8 -m unittest discover -s scripts/tests -v
py -3 -B -X utf8 scripts/validate_cars.py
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
- **共享规则单一事实来源（P1-PR2）**：四机构官方报告路径正则（`REPORT_PATHS`）、官方证据与来源域名白名单、公开文本违禁/空泛表述正则以及 `safetyProfile` 校验逻辑统一收敛至 `scripts/shared_rules.json` 与 `scripts/shared_rules.py`，由 `catalog_guard.py`、`validate_cars.py`、`version_catalog.py`、`workbench_server/config.py` 与前端 `src/utils/fieldEvidence.ts` 共同读取，消除多端手写拷贝，并纳入 `scripts/backup_catalog.py` 备份白名单。
- **`safetyProfile` 独立保护与冻结观察（阶段 05 / P1-PR2）**：`CarModel.safetyProfile` 当前处于**冻结观察期**（保留既有字段定义与前端只读展示，暂不新增业务写入，不再保留待核验车型新增纯待审定位信息的例外）；任何新增、修改、删除或关联依赖变更继续触发硬红线 `PROFILE_PROTECTED_CHANGE` 并始终阻断。
- 新的安全事实必须有人工确认和原始依据。高风险变更按[第 7.5 节](approvals.md#75-高风险变更分级护栏与站长人工复核方案-a)区分硬红线（始终阻断）与人工复核项（默认阻断）。站长须核对 Job Summary 与原始依据，在最新提交上添加 `maintainer-approved-high-risk` 标签。无需自审 `APPROVED`，若仍有未解决的 `changes_requested` 审查意见则禁止放行。不要修改保护程序或基线来绕过。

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
py -3 -B -X utf8 scripts/backup_catalog.py backup BACKUP_ROOT --ref BASE
py -3 -B -X utf8 scripts/backup_catalog.py restore-check BACKUP_FOLDER --ref BASE
```

BACKUP_ROOT 为仓库外本地目录。第二条命令使用第一条输出的新目录。只归档可信提交中的已允许项目文件。`docs/development/` 下的小写连字符 `.md` 专题通过安全正则纳入[备份白名单](../../scripts/backup_catalog.py)，新增专题同步更新[开发指南](../../DEVELOPMENT.md)索引并运行[文档检查](../../scripts/tests/test_documentation.py)即可；其他新增文件类型仍须先人工核对允许清单。归档不含 Git 历史、未提交修改、私人资料目录、运行依赖或云配置。代码内不得包含密钥。另行保存可信提交和归档摘要，同盘备份无法应对整盘损坏。

项目备份和问卷附件仅接收普通存储或 DEFLATE 压缩的非加密 ZIP。按实际读取量核对声明长度和限额，项目备份还要逐文件对照可信提交。独立加密保存时另用外层加密容器。操作目录须由本人控制且无并发写入。私有输入和输出应与所有 Git 工作树隔离，路径逐段检查链接、重解析点和多处引用的文件，保留原件。另见[团队库恢复](team.md#协作列表与恢复演练)和[本机运行库](workbench.md#本机写入与中断恢复)。

创建前检查正式 JSON、验证器、黑名单和引用图片。`ARCHIVE_CREATED` 只说明归档创建成功。运行 `restore-check` 后，`ARCHIVE_VERIFIED` 表示归档和解压文件摘要校验通过，`RESTORE_PASS` 表示记录、图片及目标版本验证器也已通过。

演练从指定可信 Git 对象核对归档、路径、逐文件摘要和完整记录，在独立临时目录验证通过后才执行目标版本原有校验器。演练需要可信 Git 对象，归档本身可独立取回源码。不要对不可信提交运行恢复演练。实际恢复使用独立恢复分支和经过审批的恢复 PR，禁止覆盖工作区或改写历史。

### 7.4 发布边界

CI 仅取只读仓库权限。面向 main 的 PR 比较 base SHA 与候选合并结果，main push 比较 before 与 after。非祖先、缺少历史或缺少可信保护程序会失败。由基础提交提供独立 Python 程序，不读取候选基线文件。禁止保护程序或工作流与正式目录数据同改。

控制工作流本身仍受候选 PR 影响。保护逻辑单独变更时需要独立审查，当前警告不强制审批。负责人需在平台启用 main 保护、必要检查及工作流审查，限制绕过与直接部署。push 后的 CI 无法撤回已触发的 EdgeOne 发布。检查生产部署 Commit、构建配置及产物摘要。平台历史产物可用时优先恢复已验证版本，否则走恢复 PR。

07-B.4 为 `src/data/versions.json` 单设隔离检查。该文件一旦变更，PR 或主线推送的整个差异只能包含它，禁止与下列普通数据路径同时修改。当前仍阻断正式版本发布，详见[第 7.9 节](versions.md#79-阶段-07-b4--版本数据保护与恢复本地实现)。

非初始化检查按变更范围隔离。普通数据 PR 或 main 推送一旦触及 `src/data/` 或 `public/images/`，全部改动仅可包含以下路径。

- `src/data/cars.json`
- `public/images/cars/<文件名>.webp`
- `public/images/evidence/<车型 ID>/<文件名>.webp`
- `docs/HANDOFF.md`（可选，用于同步记录本次数据变更依据与验收状态）

文件名主体和车型目录仅使用小写英文字母、数字、短横线和下划线，不得使用测试目录。检查以不区分大小写的方式识别数据目录，再严格核对路径拼写。重命名按删除和新增两端检查。可在同一 PR 更新目录、新增规范图片并更新 `docs/HANDOFF.md`，删除、替换与已核验改动仍须通过基础版本比较护栏。业务代码、响应头、审核规则、测试及配置等文件仍另提 PR。

CI 用隔离、禁写字节码和显式 UTF-8 的 Python（`-I -B -X utf8`）执行可信基线比较与 `scripts/validate_cars.py`，并在仓外 `$RUNNER_TEMP/test-venv` 中按 `scripts/requirements-test.txt` 和 `--no-deps --require-hashes --only-binary=:all:` 安装离线测试依赖、验证 HTML 解析与 WebP 编解码，然后统一只跑一次 `scripts/tests` 与 `workbench_server/tests`（不再重复跑两次 `scripts/tests`）：

- `scripts/tests` 要求非空且全部通过（Linux CI 仅允许跳过 Windows 专属的 `test_junction`）。
- `workbench_server/tests` 使用同一隔离环境和运行器临时目录，要求非空、全部通过且零跳过。
- 前端依次执行类型检查、Vitest 和构建。各次实际运行数量按需记在交接中，不再在 CI 中写死会阻断重构与清理的刚性测试条数下限。
- 依赖哈希锁定只验证下载产物与锁文件一致。工作流与依赖锁文件已纳入备份白名单，需与正式目录数据分开交付。
