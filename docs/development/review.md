# 问卷处理与发布前验收

[开发指南](../../DEVELOPMENT.md) · [当前交接](../HANDOFF.md)

问卷原件与附件留在仓外。公开署名和回执另按[团队复核](team.md#问卷初审同车比对与署名)处理。提交前核对[数据保护](protection.md)。

## 6. 腾讯问卷纠错/补录工作流与四组硬性验收标准

### 6.1 腾讯问卷纠错/补录标准操作（防误合并、防错车、防脑补）

**只处理指定编号时**，按原始 CSV 的「编号」列逐条核对，保留前导零，不能用行号或页面顺序代替。`--survey-id` 指定整份问卷，不能筛选答卷。先确认每个指定编号在原批次中恰好出现一次，记录列数与表头一致，附件归属明确。遇缺号、重复、错列或归属不清时，保留原件待核，不能靠筛选消除冲突。

**在仓外单独预览**。将指定记录及必要的业务列、附件列复制到独立目录，与原批次分开。只有末列表头和每条选中记录的末列值均为空时，才能在副本中省略该空列。附件标题变更时，先确认原题和列序，再按原顺序逐列对应到[脚本支持的标题](../../scripts/import_survey_csv.py)，如 `4.1 上传截图`、`4.2 上传截图`。保留单元格原文、列名对照和文件摘要，不改原件或放宽校验。只核对授权范围内的附件。副本仅供预览，不得对副本使用 `--mark-processed` 或 `--cleanup`。去重和登记仍按原批次核对。

**逐条人工复核**。对照原图、具体年款配置、测试市场和原报告，分清已证实、相互冲突和仍缺依据的内容。名称近似、跨代或境外送测均不能自动认定同车。候选包拒绝原报告标识时，保留原标识待核，禁止改写标识绕过检查。预览成功只说明收到材料，不据此写入草稿、修改正式数据或标记已处理。

注意：问卷脚本独立于采集保护，**已全面停用自动删除功能**（`--cleanup` 仅在核验通过后只读输出待人工确认清理清单，脚本绝不删除任何源 CSV、源 ZIP、下载副本、状态文件或解压目录）。
1. **核对车型**。点击「本车纠错 / 补录」会尝试复制 `[车安图鉴纠错] ID: <car.id> | <品牌> <车型>` 并打开问卷。投稿人需将车型信息粘贴到问卷，复制失败时可手动选取。「版权联系」和页尾使用同一问卷。涉及署名、图片撤换时，先核对原始出处、资料位置和使用范围，再由站长处理。
2. **在仓外保存原始数据**。从腾讯问卷后台「回收数据 → 导出原始数据」下载 CSV，统计分析导出会丢失附件图片超链接与单条提交类型。将 CSV 和同批 ZIP 保存在仅维护者可访问的仓外目录。
   - 脚本默认使用仓库根目录同级的 `.safecar-atlas-survey-inbox/` 作为收件目录，与启动命令的工作目录无关。解压附件放在该目录的 `attachments/` 下，状态文件为该目录下的 `.processed_ids.json`。
   - 如父目录不可写，或同一父目录下多个工作区需要隔离，请在每次调用时用 `--inbox-dir` 指定同一仓外专用目录。脚本拒绝仓内输出目录及含符号链接或重解析点的路径。切换目录会切换去重状态，脚本不会自动读取或迁移旧收件区的历史状态，已有记录须先人工核对。
   - CSV 路径始终由位置参数指定。自动匹配 ZIP 时查找 CSV 所在目录，`--attachments` 可指定输入 ZIP 或已解压目录。以下示例从仓库根目录执行，假设 CSV 和 ZIP 已放入默认收件目录。
3. **先预览逐条审核摘要，再人工核验入库**。普通预览会解压当批附件并输出审核清单，不修改 `.processed_ids.json`。
   ```bash
   py -3 -B -X utf8 scripts/import_survey_csv.py "../.safecar-atlas-survey-inbox/28964187_batch.csv"
   ```
   - **白名单列与严格 CSV 隔离**：按逻辑记录逐条独立展示（禁止跨行/同人归并，空昵称显示为「匿名群友」），仅读取业务列与附件列白名单，绝不读取或回显 IP / UA / 设备 / 微信 OpenID 等隐私列。仅接受仓外 `.csv` 普通文件并校验文件名前缀与纯数字 `--survey-id` 一致；以 `csv.reader(..., strict=True)` 拦截语法错误、空表头与重复表头，物理空行与全空行隔离为 `CSV_BLANK_ROW`；任一错列/少列行均零单元格回显（`CSV_EXTRA_COLUMNS`/`CSV_MISSING_COLUMNS`），并触发全批禁止自动挂图与跳过。
   - **精确 `car ID` 优先路由与冲突检测**：先屏蔽全部 URL 片段（仅提取本站 `safecar.dpdns.org` 与站内相对 `?car=` 参数，站外 URL 绝不触发 `ID:`/`car_id=` 声明）；校验剪贴板标签 `[车安图鉴纠错] ID: ... | ...` 时在全目录执行最长车型前缀匹配（更具体车型如 `哈弗大狗 PLUS`、`小鹏 P7+` 优先命中即判冲突）；同步检出跨品牌独立短名冲突（如 Q2 `007` / `007（2024款）` 与 Q3 `ID: dongfeng-epi-007-2024`）、双向长短车名冲突与显式年款冲突（不以 `car.id` 尾缀年份为准），任一冲突、多 ID 或无效/黑名单 ID 均置空 `targetCarId` 禁止回退模糊匹配。
   - **`=Hyperlink` 提取、ZIP 安全校验与独占解压预览**：提取白名单附件列的 `=Hyperlink(...)` 与普通 URL 并纳入指纹；自动匹配同目录同 `stem` 或分卷后缀（`_partN`/`.partN`/`_volN`/`(N)`）且无竞争的同问卷 ZIP，其余列为 `UNCONFIRMED_BATCH_ZIP` 阻断推进，跨问卷显式 `--attachments <zip>` 直接拒绝。每个源 ZIP 单次受限读入内存后校验未加密 `STORED`/`DEFLATED`、`STORED` 体积一致、目录零负载、Zip Slip、NUL、盘符/UNC、Windows 非法字符与保留设备名（含 `CONIN$`/`CONOUT$` 及上标 `COM¹⁻³`/`LPT¹⁻³`）、符号链接与条目/文件/流式解压字节上限；解压时在 `<inbox>/attachments/` 下以 `mkdtemp` + `"xb"` 独占落盘，同编号多来源或同名异内容冲突整组转入「待认领证据」。确认清单后再人工写入 `cars.json` 与 `public/images/evidence/<car-id>/`（去水印、裁除多余 App 界面、去 EXIF 转 WebP）。
   - 路由时整段遮蔽带嵌套括号的站外链接。若正文明确写出“实际为 L9”“应为 L9”等同品牌短名纠错，与精确 ID 冲突时保留候选并清空目标。
   - 本地附件与有文件名的链接按原名、`<编号>_<原名>`、`<编号>_<对应附件题号>_<原名>` 逐轮配对。题号取自当前白名单列，如 `4` 或 `4.1`。无法唯一配对时转人工复核，阻断状态推进。同行混排的普通 URL 与 `=Hyperlink` 保持 v2 分隔符和指纹规则。
4. **歧义绝不脑补、v2 状态去重与只读清理清单**：
   - 未写明 DLT 的统一填 `"unknown"`；未写明 AEB 标配或指导价的按 `false` / `0` 并在备注写明「待核实/待补充」。
   - 入库并核验无结构化阻断项后，执行状态标记并按需生成只读待人工清理清单：
     ```bash
     py -3 -B -X utf8 scripts/import_survey_csv.py "../.safecar-atlas-survey-inbox/28964187_batch.csv" --mark-processed --cleanup
     ```
     脚本使用纯标准库临时文件 `fsync` + `os.replace` 原子更新 `.processed_ids.json`（v2 按 `<surveyId>:<rid>` 记录内容与附件双 SHA-256 摘要，内容或附件发生变更时触发 `PROCESSED_FINGERPRINT_MISMATCH` 禁止跳过；旧版裸编号列表在预览时提示复核，执行 `--mark-processed` 时自动迁移为 v2）。传入 `--cleanup` 时**绝不删除任何文件**（单独 `--cleanup` 纯内存核验且不新建解压目录），核对当批记录均已写入状态后仅输出只读「待人工确认清理清单」，可配合 `--browser-downloads` 只读列出同 SHA-256 候选副本并自动跳过同名异内容文件。退出码：`0` 预览无阻断或状态写入/清理清单核验完成；`1` 路径/问卷 ID/CSV/状态/附件/`--browser-downloads` 读取错误；`2` 策略阻断（空行/错列/重复号/指纹漂移/待认领/安全拦截/异批 ZIP/空包/未标记或未提供 `csv_path` 执行 `--cleanup`）。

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
   - **CI 与线上发布（EdgeOne Pages）**：推送 `main` 或发起 PR 时由 [.github/workflows/ci.yml](../../.github/workflows/ci.yml) 执行版本差异检查、`validate_cars.py`、隔离虚拟环境全量 Python 测试、`typecheck`、`test` 与 `build`；既有 EdgeOne Pages 自动构建配置按 `npm run build` 规划。引入正式版本目录前须按[常规版本快照发布指南](release.md)验证 Python 环境并完成站长复核与上线核验。若修改 `edgeone.json`，提交前执行 `edgeone.cmd validate` 确认无报错；若原地覆盖替换了已发布的 `public/images/` 图片，同步在 `src/data/cars.json` 递增 `?v=N` 以穿透已有缓存。
