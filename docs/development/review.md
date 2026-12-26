# 问卷处理与发布前验收

[开发指南](../../DEVELOPMENT.md) · [当前交接](../HANDOFF.md)

问卷原件与附件留在仓外。公开署名和回执另按[团队复核](team.md#问卷初审同车比对与署名)处理。提交前核对[数据保护](protection.md)。

## 6. 腾讯问卷纠错/补录工作流与四组硬性验收标准

### 6.1 腾讯问卷纠错/补录标准操作（防误合并、防错车、防脑补）

**只处理指定编号时**，按原始 CSV 的「编号」列逐条核对，保留前导零，不能用行号或页面顺序代替。`--survey-id` 指定整份问卷，不能筛选答卷。先确认每个指定编号在原批次中恰好出现一次，记录列数与表头一致，附件归属明确。遇缺号、重复、错列或归属不清时，保留原件待核，不能靠筛选消除冲突。

**在仓外单独预览**。将指定记录及必要的业务列、附件列复制到独立目录，与原批次分开。只有末列表头和每条选中记录的末列值均为空时，才能在副本中省略该空列。附件标题变更时，先确认原题和列序，再按原顺序逐列对应到[脚本支持的标题](../../scripts/import_survey_csv.py)，如 `4.1 上传截图`、`4.2 上传截图`。保留单元格原文、列名对照和文件摘要，不改原件或放宽校验。只核对授权范围内的附件。副本仅供预览，不得对副本使用 `--mark-processed` 或 `--cleanup`。去重和登记仍按原批次核对。

**逐条人工复核**。对照原图、具体年款配置、测试市场和原报告，分清已证实、相互冲突和仍缺依据的内容。名称近似、跨代或境外送测均不能自动认定同车。候选包拒绝原报告标识时，保留原标识待核，禁止改写标识绕过检查。预览成功只说明收到材料，不据此写入草稿、修改正式数据或标记已处理。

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
输入检查保留原始字节以供复核。拒绝重复键、非有限数和布尔值冒充数字。车型封面限 `/images/cars/`，资料图限 `/images/evidence/目录名/`，核对完整 WebP 路径和可选数字版本参数 `?v=N` 后再读取本地普通文件。共享资料图需另核对应车型的适用范围。单独核准的插画沿用专门入口。

各机构报告的 `protocolVersion`、`testedTrim` 须为非空字符串。`trimWarning`、`domesticDiffNote`、`details.additionalNotes` 有非空值时须为字符串，海外报告仍须填写国内差异说明。目录根字段 `version` 和 `disclaimer` 如存在也须为字符串。勿将对象或数组直接传给展示组件。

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
   - 若改动界面样式、颜色变量或组件结构，先阅读 [DESIGN.md](../../DESIGN.md)，改完后使用所用工具的 `check_design_md.py` 校验 `DESIGN.md` 结构完整无报错。
   - 每次修改数据或代码后，依次运行：
     ```bash
     py -3 -I -B -X utf8 scripts/validate_cars.py
     npm.cmd run typecheck
     npm.cmd test
     npm.cmd run build
     ```
   - 若调整了交互组件或新增实车图，启动 `npm.cmd run dev` 在 **桌面端 `1440×900`** 与 **移动端 `390×844`** 实测横向溢出、底表折叠、抽屉和 PK 弹窗。涉及版本查询或工作台时，另按 [DESIGN.md](../../DESIGN.md) 做同车同宽复核，分别记录操作结果与视觉结论。
   - **CI 与线上发布（EdgeOne Pages）**：推送 `main` 或发起 PR 时由 [.github/workflows/ci.yml](../../.github/workflows/ci.yml) 执行版本差异检查、保护回归测试、`validate_cars.py`、`typecheck`、`test` 与 `build`；既有 EdgeOne Pages 自动构建配置按 `npm run build` 规划。引入正式版本目录前须按 [7.18](release.md#718-阶段-07-b6i--正式接入前的服务与验收选择仅方案) 验证 Python 环境并解决自动发布早于验收的问题。若修改 `edgeone.json`，提交前执行 `edgeone.cmd validate` 确认无报错；若原地覆盖替换了已发布的 `public/images/` 图片，同步在 `src/data/cars.json` 递增 `?v=N` 以穿透已有缓存。
