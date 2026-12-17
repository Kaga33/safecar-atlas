# SafeCar Atlas 阶段交接

更新于 2026-12-17。先读 [AGENTS.md](../AGENTS.md)，工程细则与数据保护见 [DEVELOPMENT.md](../DEVELOPMENT.md)，主站 UI 规范见 [DESIGN.md](../DESIGN.md)。本文件面向任意接手模型（Codex / Claude / Antigravity / Gemini / ChatGPT）与人工维护者。

## 中保研勘误交接（2026-12-17 北京时间 15:49 复核）

**PR #29–#45 已手动合入并验收，本轮勘误没有待签、待推送或待合并事项。** 下文按阶段保留历史过程，其中“暂缓”“未签”“未发布”等描述仅反映当时状态。历史授权仅限已完成的勘误，旧签名和临时凭证不得复用。

### 从哪里接手

1. 在主仓依次阅读 [AGENTS.md](../AGENTS.md)、本交接记录、[DEVELOPMENT.md](../DEVELOPMENT.md) 和 [DESIGN.md](../DESIGN.md)。开始新任务前，核对站长授权范围、工作区状态及远端主线，在独立分支工作。遇意外数据变化先暂停核实。
2. 本轮勘误验收基线为 `16c861825de2056183220c215ff4cd7cf6fd0265`。复核时主仓工作区干净，本地 `main`、`origin/main` 与远端 `main` 均指向该提交，对应的 [main CI](https://github.com/Kaga33/safecar-atlas/actions/runs/50001779002) 通过，打开的 PR 和仓库 Actions Secrets 均为 0。
3. 该基线的目录快照为 161 台车、14 台已核验、236 份报告、211 张图片。规范化 JSON SHA-256 为 `1d90628bececc1a5ca3da6fae9e969e7e91d3a9df39e99873f7b1889db7f5a02`，Git 原始文件 SHA-256 为 `81c1693c97e3f53f310861f2ae3180c5398e92c6d75c9e0fdccc6d40d9ec8ff4`。验收时复核了目录快照、远端、差异和归档存在性，未重新部署或重跑全套测试。

仓外归档路径均相对主仓根目录记录，仅供本地追溯。原件、签批材料和私有备份留在仓外。

### 已完成的决定与证据

- 中保研辅助安全勘误共 13 批，92/92 份报告，涉及 90 台车型。Model Y 和理想 L9 各两份。PR #41 单独修正 C16 购车提示，PR #42 完成最后两份报告。初始队列在 `../.safecar-atlas-ciasi-716e55b-01/queue.json`，第 13 批归档在 `../.safecar-atlas-ciasi-6f0c2fa-13/closeout-42.json`。后续 D19 型号勘误不改变这 92 个得分率。
- **C16 #906 保留星号提示。** 引文已在官方评价总表核实，星号本身不指明具体测试项目。辅助安全 89.5% 对应纯电 520 智驾版。勿恢复原购车提示中误用的 30.5% 评价。
- **D19 #1016 已更正。** PR #43 独立门禁、#44 独立注册、#45 纯数据勘误。720 版型号为 `FZ6530BEVWD19A`，中保研详情网页仍有双 F 异文，采集时注意避免回写。620 版仍为 `FZ6530BEVWD19E`，辅助安全 100.0%。原始 PDF 和下载摘要见 `../.safecar-atlas-ciasi-review-2e385be/special-pdf-20261217/`，最终验收见 `../.safecar-atlas-d19-4748168/closeout-45.json`。
- 最终发布后两轮 Edge 核对 C16、D19 详情，另解码生产数据包核对全部 92 份目标报告。D19 专项仍登记，限定指定前后目录字节，不适用于新目录。仓外桌面签批工具及历史专用入口保留，旧入口无需再次运行。后续如需新审批，按 HARDEN-01 流程核对当时可信基线、范围及证据，私钥仅由站长本人离线使用。

### 交接文档整理（2026-12-17）

仅更新 `docs/HANDOFF.md`，汇总 PR #29–#45 的验收记录。已在本地核对文件范围、历史正文、相对链接和白名单，`git diff --check` 通过。未重跑全套测试或重新部署。以上线上验收结果仅对应勘误基线，文档变更另走独立 PR，合入前需核对最新主线和该 PR 的 CI。

## 2026-12-17 D19 型号专项数据（PR #45 已合入并验收）

- 数据分支 `codex/d19-trim-fix`，基线 `4748168e089443b6d8b19f0673ad7b119a8b87f6`，候选 `f7cd86be05e3ccccf6c89455e979a48d9f132d2b`。相对新主线仅在 `src/data/cars.json` 的 D19 #1016 testedTrim 删除 720 版型号多余的首字母 F，620、C16、所有得分和其他内容逐字节不变。候选规范化 SHA-256 为 `1d90628bececc1a5ca3da6fae9e969e7e91d3a9df39e99873f7b1889db7f5a02`。
- 仓外 `../.safecar-atlas-d19-4748168/approval/` 载荷 SHA-256 为 `8492ef2268eb7e359c17bd0f1f3cbce330a0c7c701dabac40e4938b362470401`，北京时间 2026-12-20 15:24:43 到期。四组验收、6 项专项类测试、目录校验、独立复核、git diff --check 通过。两项既有指导价提醒。普通比较仅阻断一项 REPORT_CHANGED。未跑全量本地套件。
- 桌面专用入口 `--d19-model` 仅接受上述指定载荷、目录和提交，普通入口拒绝。工具测试 16 项通过，2 项旧批次集成测试跳过。独立复核提示应分别绑定网页与 PDF 摘要，已修复并模拟替换 PDF 确认拒绝。站长完成离线签名。按新可信基线复验通过，载荷、清单、证据与双摘要一致。
- [PR #45](https://github.com/Kaga33/safecar-atlas/pull/45) 的 [PR CI](https://github.com/Kaga33/safecar-atlas/actions/runs/50001057132) 和 [main CI](https://github.com/Kaga33/safecar-atlas/actions/runs/50001779002) 均通过。合成提交 `780b22f` 和手动合并提交 `16c8618` 均以 `4748168`、`f7cd86b` 为双亲，与签批树一致。两次 PASS_APPROVED 均仅 1 项 REPORT_CHANGED，审批范围、双摘要、差异摘要、有效期和提交均已核对。
- 发布初期仍见旧资源，更新后两轮 Edge 验收通过。D19、C16 详情页均为 200，链接、得分及 C16 星号提示核对无变化，D19 720 版型号已更正。生产数据包中 92 份目标报告与本次候选一致。验收后删除临时 Secret 并两次确认清零，归档见仓外 `../.safecar-atlas-d19-4748168/closeout-45.json`。专项仍登记，但仅适用原始目录字节到指定更正版本，不可在新目录上复用。

## 2026-12-17 D19 型号专项注册（PR #44 已合入）

[PR #44](https://github.com/Kaga33/safecar-atlas/pull/44) 从 `a025edf` 手动合入 `4748168`，仅修改 scripts/approval_policy.json，向现有审批人追加 D19 专项。未改公钥、数据、工作流、既有授权或其他范围。注册校验、独立审查、118 项目录保护测试、git diff --check、[PR CI](https://github.com/Kaga33/safecar-atlas/actions/runs/49999686252) 与 [main CI](https://github.com/Kaga33/safecar-atlas/actions/runs/50000405916) 通过，父提交及文件树一致。注册后复查生产 C16、D19 详情和整批 92 份报告均与上一版相符。尚未发布型号勘误，未投递 Secret。

## 2026-12-17 D19 型号专项门禁（PR #43 已合入）

[PR #43](https://github.com/Kaga33/safecar-atlas/pull/43) 从 `553e701` 手动合入 `a025edf`，仅修改比较器和测试。新增可选范围 `ciasi-d19-1016-model-correction`，严格限定前后 Git 目录文件字节摘要、唯一报告路径、完整新旧值、车型、结构差异，无附带信息项。仅允许 720 版型号去除多余 F，原得分率审批范围不变。门禁回归 118 项、只读独立审查、git diff --check、[PR CI](https://github.com/Kaga33/safecar-atlas/actions/runs/49998776638) 和 [main CI](https://github.com/Kaga33/safecar-atlas/actions/runs/49999581153) 通过，父提交及文件树一致，目录未变。测试依赖历史 Git 对象 `553e701`，浅克隆需获取完整历史。此阶段未注册或更改数据。

## 2026-12-17 两处来源复核（未改数据）

- D19 #1016。[中保研详情页](https://www.ciasi.org.cn/products/show-1016.html) 的 720 智尊版六座两处写作 `FFZ6530BEVWD19A`。[同报告 PDF 第 2 页](https://www.ciasi.org.cn/uploads/push/5d75a8313c8adceb48e832c149b135fa.pdf#page=2)、[中汽测评同版公告型号](https://www.c-ncap.org.cn/evaluation/2127583428906844162)和[生态环境部公开清单第 43 页序号 51](https://www.mee.gov.cn/ywgz/dqhjbh/ydyhjgl/202603/W020260324682349615436.pdf#page=43)均为 `FZ6530BEVWD19A`。建议按 PDF 规范型号，仅修正 testedTrim 中 720 版的前缀，留存网页异文。620 版与辅助安全成绩不变。未见中保研正式勘误。
- C16 #906。此前在单车页未找到的引文已在[中保研评价结果总表](https://www.ciasi.org.cn/products/list-492.html)确认。Edge 渲染及[总表接口](https://www.ciasi.org.cn/get_products_list.html?year_id=0&rule_id=0&brand_id=0)均显示该行末星号和表尾「* 表示高配车型测评结果」。84 个带星行均在末列，不能据此指定单项。[PDF 第 15 页](https://www.ciasi.org.cn/uploads/push/8b2f2a0b6a304ba78004fed428ff786b.pdf#page=15)单独证明辅助安全对应纯电 520 智驾版。现有 trimWarning 可保留，勿重新加入旧得分率评价。
- 两份详情页和 PDF 与第 13 批证据逐份摘要一致。基于 `553e701` 分别在内存模拟 testedTrim 与 trimWarning 变更，两项均阻断为 REPORT_CHANGED，三种现行审批范围均拒绝。此为当时核查结果，后续已由站长授权，见上方 PR #43–#45。未提交、未推送，未触碰数据、策略或签批工具。

## 2026-12-17 中保研辅助安全勘误第 13 批（PR #42 已合入并验收）

- 数据分支 `codex/ciasi-assist-batch-13`，候选 `0c705174abfd07da3b92dcf3dd01aee223d8a0e7`，基线 `6f0c2fa`。仅改 C16 #906 30.5% → 89.5% 和 D19 #1016 95.38% → 100.0%，原值均来自低速主动安全。候选规范化 JSON SHA-256 为 `2defb0e5243e17b68e78f4613f9b8b4ff6d2a1c5500302767a1295b9867d800b`。不改 720 版型号、评级、AEB、核验状态或其他报告。C16 原有 trimWarning 中星号引文未在本地 HTML 中找到，未随本批修改，后续可单独核实。
- 仓外 `../.safecar-atlas-ciasi-6f0c2fa-13/approval/` 载荷 SHA-256 为 `a1dbb441296081a4c87d8af743dfa26c39fa80e023dc6d5c56d4936a7089d8cb`，北京时间 2026-12-20 14:50:28 到期。初次证据摘要超长，精简至 300 字以内后制包成功，保留 HTML 和 PDF 双份来源摘要，下载时间与 URL 在仓外记录。四组验收、48 项采集测试、3 项专项类测试、目录校验与 git diff --check 通过。两项既有指导价提醒。普通比较按预期阻断 2 项 REPORT_CHANGED。未跑全量本地套件。
- 已按站长授权增加仓外桌面第 13 批专用入口。仅接受指定目录、基线、提交、载荷、两份报告及源文件摘要，需逐项确认，普通入口仍拒绝。工具测试 15 项通过、2 项旧环境集成测试跳过。站长离线签名后按基线登记公钥复验通过，载荷、清单、证据与双摘要一致。
- [PR #42](https://github.com/Kaga33/safecar-atlas/pull/42) 的 [PR CI](https://github.com/Kaga33/safecar-atlas/actions/runs/49995784994) 和 [main push CI](https://github.com/Kaga33/safecar-atlas/actions/runs/49996462901) 均通过。合成提交 `5b5c6a7` 和手动合并提交 `553e701` 双亲均为 `6f0c2fa`、`0c70517`，文件树与签批提交一致。两次 PASS_APPROVED 均仅 2 项 REPORT_CHANGED，审批范围、双摘要、差异摘要和有效期一致。
- 生产初期两次旧资源、一次等待 C16 报告链接超时。更新后连续两轮 Edge 验收，C16、D19 常规详情页均返回 200，链接、备注和 C16 购车提示正确。两轮生产数据包 `cars-data-Bgyw14a3.js` 摘要相同，解码核对 92 份目标报告与候选逐份一致。本次浏览器自动化检查范围仅两台。两项验收通过后临时 Secret 已删除，两次确认清零。

### 特殊车型证据和未改动项

复查官方 PDF 的测评车型和分项成绩。仅更正报告辅助安全得分率，保留其余字段。本批及以前的签名均不可复用。

- [C16 官方 PDF 第 15 页](https://www.ciasi.org.cn/uploads/push/8b2f2a0b6a304ba78004fed428ff786b.pdf#page=15) 标明 2024 款纯电 520 智驾版，辅助安全 74.36/83、89.5%，AEB 41/44。第 2 页也将辅助安全图标列在智驾版下。不能外推至其他版本。
- [D19 官方 PDF 第 15 页](https://www.ciasi.org.cn/uploads/push/5d75a8313c8adceb48e832c149b135fa.pdf#page=15) 标明 2026 款纯电 620 智尊版六座，辅助安全 83/83、100.0%，AEB 42/44。网页分指数表与此一致。第 2 页 720 版型号和网页仍有单 F、双 F 差异。

## 2026-12-17 零跑 C16 购车提示（PR #41 已合入并验收）

[PR #41](https://github.com/Kaga33/safecar-atlas/pull/41) 单独移除购车提示误用的 30.5% 及评价，保留核对不同版本主动安全功能的提醒。不改报告或核验状态。四组验收、git diff --check、[PR CI](https://github.com/Kaga33/safecar-atlas/actions/runs/49994212770)、[main CI](https://github.com/Kaga33/safecar-atlas/actions/runs/49994805995) 通过。两次目录门禁均仅一项非阻断 SAFETY，未使用 Secret。合成提交 `150a078` 与手动合并提交 `6f0c2fa` 双亲均为 `d0bd79b` 和 `69214aa`，树与候选一致。发布初期两次旧资源、一次等待报告链接超时，随后两轮 Edge 验收均返回 200，提示、链接及解码后的 C16 记录与候选一致，数据包 `cars-data-DwDX4D7V.js`。报告备注仍为旧值，后续走签批。未跑全量本地套件。

## 2026-12-17 中保研辅助安全勘误第 12 批（PR #40 已合入并验收）

基于 `94066c1` 的 `codex/ciasi-assist-batch-12` 提交 `874a00c065fbddb0faa5380c47df75b56daa6c9c`，候选规范化 JSON SHA-256 为 `ec1a2da4af5a4ccab45bc68f2c891f6c7aae6a823fdb35696321fc4dd803c3ff`。仅改 6 台社区已核验车型各一份报告的备注百分比，核验资料、状态和其他字段不变。合入后累计 90/92。

- 思域 #743 86% → 95.6%，轩逸 #755 82% → 86.1%，朗逸 Pro #1015 62.80% → 95.9%，朗逸新锐 #757 76% → 76.9%，伊兰特 #746 61% → 68.6%，型格 #730 83% → 91.7%。
- #1015 六百万版原值来自低速主动安全，按 83 分辅助安全表更正，保留 AEB 车对车 42/44 分。其余五项原值来自行人保护，按 114 分辅助安全表更正。#757 对应 SVW71527DD 新愿版。
- 四组验收、48 项采集测试、3 项专项类测试、提交后目录校验、独立审查和 git diff --check 通过。两项既有指导价提醒，未跑全量本地套件。仅 6 项 REPORT_CHANGED，专项载荷、清单、证据复核一致。
- 14:11 复核桌面签批工具仅接受 unverified 且排除 #906、#1016。本批 6 台均为 community-verified，桌面提示单独复核属预期。未修改工具。远端 main 和载荷摘要未变，签名文件尚未生成。站长逐项复核后可按 DEVELOPMENT.md 人工离线签名，再由仓库工具打包验签。
- 经站长授权，随后在仓外桌面工具加入已核验车型专项复核。仅同状态批次可进入，逐条确认后才可签批，仍拒绝 #906、#1016。未修改仓库策略或签批载荷。14 项测试通过，2 项依赖第 1 批环境的集成测试跳过。第 12 批原包只读预演通过，6 条初始均待复核，未执行真实签名。接续先核对实际签批状态。
- 仓外 `../.safecar-atlas-ciasi-94066c1-12/approval/` 载荷 SHA-256 为 `89b527d3a697fc8a163ab6a1779e7ab60f0a7a3452ac0439c646ae46e0d37a05`，北京时间 2026-12-20 14:06:28 到期。站长完成离线签名，基线公钥复验通过。[PR #40](https://github.com/Kaga33/safecar-atlas/pull/40) 的 [PR CI](https://github.com/Kaga33/safecar-atlas/actions/runs/49990531426) 与 [main push CI](https://github.com/Kaga33/safecar-atlas/actions/runs/49991056428) 均通过。合成提交 `176ad50` 和手动合并提交 `d0bd79b` 双亲均为 `94066c1`、`874a00c`，文件树与签批树一致。两次 PASS_APPROVED 均仅 6 项 REPORT_CHANGED，审批范围、双摘要、差异摘要与有效期一致。发布初期仍见旧资源，更新后 Edge 复核六台详情均返回 200，链接、备注及解码后的目标报告均与候选一致，目标报告无旧备注。两项验收后临时 Secret 已删除，两次确认清零。

## 2026-12-17 中保研辅助安全勘误第 11 批（PR #39 已合入并验收）

基于 `0c29da7` 的 `614de3fa8e6aef8001d6a1ae9bb3335516022591` 仅修正 4 台待核验车型各一份报告的备注百分比，候选规范化 JSON SHA-256 为 `0888d92c7187b0e0a1159123c805849f5a51d9ad220cb71829a2140292280b36`。

- 皇冠陆放 #723 84% → 94.20%，日产奇骏 #782 75% → 89.20%，坦克 300 #781 78% → 84.70%，大众 ID.4 X #775 79% → 98.20%。
- 原备注均取自 36 分行人保护表，按 114 分辅助安全表明示得分率保留两位小数。分别对应两驱进取版、两驱豪华版、城市版 2.0T 我看型、Pro 极智长续航版。#782、#775 基本安全配置未搭载 AEB，不外推全系。
- 四组验收、提交后目录校验、48 项采集测试、2 项专项测试、独立差异复核和 git diff --check 通过。两项既有指导价提醒。普通比较仅 4 项 REPORT_CHANGED，专项范围通过。未跑全量本地套件。
- 仓外 `../.safecar-atlas-ciasi-0c29da7-11/approval/` 载荷 SHA-256 为 `bde4a6e29b6127952dd64491bd5015fac05ffa61e5ca2bc57abe3978dfe4b00f`，有效至北京时间 2026-12-20 13:45:52。站长离线签名复验通过。[PR #39](https://github.com/Kaga33/safecar-atlas/pull/39) 的[新 PR CI](https://github.com/Kaga33/safecar-atlas/actions/runs/49987798869) 通过，合成提交 `eede788` 和手动合并提交 `94066c1` 双亲均为 `0c29da7`、`614de3f`，文件树与签批提交一致。[main push CI](https://github.com/Kaga33/safecar-atlas/actions/runs/49988314809) 通过。两次 PASS_APPROVED 均仅 4 项 REPORT_CHANGED，审批范围、双摘要、差异摘要及有效期一致。发布初期仍见旧资源，更新后 Edge 复测 4 台常规详情链接均为 200，备注和报告链接正确，解码生产数据包确认目标报告无旧备注。两项验收通过后删除临时 Secret，两次确认清零。

## 2026-12-17 中保研辅助安全勘误第 10 批（PR #38 已合入并验收）

基于 `f3a1b5c` 的 `8edcd477d65a643d744c50b763d8a0a78a8addf6` 仅修正 8 台待核验车型各一份报告的备注百分比，候选规范化 JSON SHA-256 为 `6b980c1fd97f40878dd9d0080ba4b97589995044c635f9c56b2970e3e0117479`。

- 蔚来 ET5 #753 75% → 95.0%，问界 M7 #750 73% → 86.5%，宝马 X5 #748 66% → 94.9%，欧拉好猫 #745 68% → 86.60%，传祺影豹 #744 72% → 67.8%，长安 UNI-V #733 66% → 95.1%，领克 09 #731 77% → 87.7%，奥迪 A7L #729 75% → 95.9%。
- 原备注均取自 36 分行人保护表，按 114 分辅助安全表明示得分率勘误。#753 行人保护总分格多一个百分号，辅助安全表明示 95.0%。#745 保留原始精度，#733 对应智慧领航型。保留目录原测评年份和规程字段。
- 四组验收、提交后目录校验、48 项采集测试、2 项专项测试、独立差异复核和 git diff --check 通过。两项既有指导价提醒。普通比较仅 8 项 REPORT_CHANGED，专项范围通过。未跑全量本地套件。
- 仓外 `../.safecar-atlas-ciasi-f3a1b5c-10/approval/` 载荷 SHA-256 为 `f6ae976535d3c8153295095e5debbbe99f8906ae6e4c875dd4f7d6443c98b9d8`，有效至北京时间 2026-12-20 13:34:21。站长签批后本地验签通过。推送、设置临时 Secret 后创建[草稿 PR #38](https://github.com/Kaga33/safecar-atlas/pull/38)。[PR CI 49985027796](https://github.com/Kaga33/safecar-atlas/actions/runs/49985027796) 通过，合成提交 `b3712c0`、手动合并提交 `0c29da7` 的双亲为 `f3a1b5c` 和 `8edcd47`，文件树与签批提交一致。[main push CI 49985594610](https://github.com/Kaga33/safecar-atlas/actions/runs/49985594610) 通过。两次云端 PASS_APPROVED 均仅 8 项 REPORT_CHANGED，审批范围、双摘要、差异摘要与有效期一致。生产首轮仍见旧资源，更新后 Edge 复核 8 台详情页均返回 200，链接及备注匹配，独立检查生产数据包目标报告均无旧备注。两项验收通过后临时 Secret 已删除，两次确认清零。

## 2026-12-17 中保研辅助安全勘误第 9 批（PR #37 已合入并验收）

基于 `cb3d077` 的 `7314639670820530360064169bbbc55077adfbc6` 仅修正 8 台待核验车型各一份报告的备注百分比，候选规范化 JSON SHA-256 为 `ee5d6cc125031ff904daa4eaec4fbca53504eca8f7d958a761c9d9d198d6e6e6`。

- 理想 L7 #722 75% → 99.8%，本田皓影 #721 76% → 90.2%，丰田赛那 #720 69% → 85.1%，别克世纪 #770 63% → 96.7%，理想 L8 #766 76% → 96.0%，福特蒙迪欧 #765 88% → 91.7%，大众凌渡 L #764 75% → 94.1%，零跑 C11 #763 52% → 81.7%。
- 原备注均取自 36 分行人保护表，按 114 分辅助安全表明示得分率勘误。按配置分指数表核对，#720 对应 2021 款舒适版，#770 与 #766 对应 2023 款。保留目录原测评年份和规程字段。
- 四组验收、提交后目录校验、48 项采集测试、2 项专项测试、独立差异复核和 git diff --check 通过。两项既有指导价提醒。普通比较仅 8 项 REPORT_CHANGED，专项范围通过。未跑全量本地套件。
- 仓外 `../.safecar-atlas-ciasi-cb3d077-09/approval/` 载荷 SHA-256 为 `3a02f504999016f88839bbc951d82148d1d6bb3771f68ea9791f034c5a9e4678`，有效至北京时间 2026-12-20 13:21:59。站长签批后本地验签通过。推送、设置临时 Secret 后创建[草稿 PR #37](https://github.com/Kaga33/safecar-atlas/pull/37)。[PR CI 49983400691](https://github.com/Kaga33/safecar-atlas/actions/runs/49983400691) 通过，合成提交 `706491b`、手动合并提交 `f3a1b5c` 的双亲为 `cb3d077` 和 `7314639`，文件树与签批提交一致。[main push CI 49983995391](https://github.com/Kaga33/safecar-atlas/actions/runs/49983995391) 通过。两次云端 PASS_APPROVED 均仅 8 项 REPORT_CHANGED，审批范围、双摘要、差异摘要与有效期一致。生产首轮仍见旧资源，更新后 Edge 复核 8 台详情页均返回 200，链接及备注匹配，独立检查生产数据包目标报告均无旧备注。两项验收通过后临时 Secret 已删除，两次确认清零。

## 2026-12-17 中保研辅助安全勘误第 8 批（PR #36 已合入并验收）

基于 `e44cf49` 的 `44e9941a1fecdb83310d4de8d086337c20c84b4a` 仅修正 8 台待核验车型各一份报告的备注百分比，候选规范化 JSON SHA-256 为 `cf31c4578ed7f66eebd7409ab16095a1819a29c5a46bd158038cfe33f6585025`。

- 岚图追光 #742 80% → 98.9%，马自达 CX-50 #741 87% → 93.0%，比亚迪海豹 #735 74% → 91.3%，本田 CR-V #734 76% → 89.3%，奔驰 C 级 #732 89% → 94.3%，传祺 GS8 #727 82% → 85.0%，起亚狮铂拓界 #726 64% → 89.7%，宝马 X1 #724 80% → 96.6%。
- 原备注均取自 36 分行人保护表，按 114 分辅助安全表明示得分率勘误。按各配置分指数表核对，#734 对应两驱锋尚5座版，#726 对应 1.5T 尊贵版，#727 对应 2022 款领航两驱豪华智联版。保留目录原测评年份与规程字段。
- 四组验收、提交后目录校验、48 项采集测试、2 项专项测试、独立差异复核和 git diff --check 通过。两项既有指导价提醒。普通比较仅 8 项 REPORT_CHANGED，专项范围通过。未跑全量本地套件。
- 仓外 `../.safecar-atlas-ciasi-e44cf49-08/approval/` 载荷 SHA-256 为 `255a91a1cc4e1c4fb1fd14a9cbdb70f1461022d4544b5656a167ae9eae59314a`，有效至北京时间 2026-12-20 11:01:47。站长签批后本地验签通过。推送、设置临时 Secret 后创建[草稿 PR #36](https://github.com/Kaga33/safecar-atlas/pull/36)。[PR CI 49964862383](https://github.com/Kaga33/safecar-atlas/actions/runs/49964862383) 通过，合成提交 `b40d609`、手动合并提交 `cb3d077` 的双亲为 `e44cf49` 和 `44e9941`，文件树与签批提交一致。[main push CI 49965525113](https://github.com/Kaga33/safecar-atlas/actions/runs/49965525113) 通过。两次云端 PASS_APPROVED 均仅 8 项 REPORT_CHANGED，审批范围、双摘要、差异摘要与有效期一致。生产验收代理因额度中断，恢复后主代理用 Edge 复核 8 台详情页均返回 200，链接及备注匹配，另解码生产数据包，161 台车型与合并版本一致。临时 Secret 在中断期间保留，两项验收通过后已删除，两次确认清零。

## 2026-12-17 中保研辅助安全勘误第 7 批（PR #35 已合入并验收）

基于 `44b5bf2` 的 `65ccedb622a34b5069fde412ecb3dec1e7dedf1a` 仅修正 8 台待核验车型各一份报告的备注百分比，候选规范化 JSON SHA-256 为 `ed1e26409088c0c712b467629374abb2662d60b46fc96ebb362f6f7d22742613`。

- 本田 INSPIRE #786 85% → 90.7%，雅阁 #785 87% → 93.6%，星途瑶光 #762 73% → 97.8%，日产逍客 #761 77% → 90.7%，福特锐界 L #760 77% → 95.2%，别克 E5 #758 69% → 92.2%，奥迪 Q4 e-tron #756 72% → 84.9%，smart #3（报告 #754）76% → 98.3%。
- 原备注均取自 36 分行人保护表，按 114 分辅助安全表明示得分率勘误。逐份按原表区分送测配置，不外推全系，保留原规程字段。
- 四组验收、提交后目录校验、48 项采集测试、2 项专项测试、独立差异复核和 git diff --check 通过。两项既有指导价提醒。普通比较仅 8 项 REPORT_CHANGED，专项范围通过。未跑全量本地套件。
- 仓外 `../.safecar-atlas-ciasi-44b5bf2-07/approval/` 载荷 SHA-256 为 `fb09f8072faecf0767d3aa5530b12b6b1445e195dabbefbb1c6b80f8b107fdba`，有效至北京时间 2026-12-20 10:48:15。站长签批后本地验签通过。推送、设置临时 Secret 后创建[草稿 PR #35](https://github.com/Kaga33/safecar-atlas/pull/35)。[PR CI 49962865426](https://github.com/Kaga33/safecar-atlas/actions/runs/49962865426) 通过，合成提交 `a5710cd`、手动合并提交 `e44cf49` 的双亲为 `44b5bf2` 和 `65ccedb`，文件树与签批提交一致。[main push CI 49963526570](https://github.com/Kaga33/safecar-atlas/actions/runs/49963526570) 通过。两次云端 PASS_APPROVED 均仅 8 项 REPORT_CHANGED，审批范围、双摘要、差异摘要与有效期一致。生产首轮新旧资源交替，英仕派加载超时。更新后 Edge 复核 8 台详情页均返回 200，链接及备注匹配，独立检查生产数据包目标报告均无旧备注。两项验收通过后临时 Secret 已删除，两次确认清零。

## 2026-12-17 中保研辅助安全勘误第 6 批（PR #34 已合入并验收）

基于 `0024fd5` 的 `4d95264bd870e19a12e9b436bf96746b281bcda0` 仅修正 8 台待核验车型各一份报告的备注百分比，候选规范化 JSON SHA-256 为 `e2f0b416f4a814c3fa918e697e7df086b2a66c2414bf069954dff5a21bc8d3fa`。

- 迈腾 #978 74.31% → 85.1%，瑞风 RF8 #975 56.00% → 81.1%，大家 9 #916 34.0% → 83.8%，蓝山 #794 76% → 96.2%，红旗 HS7 #791 69% → 87.4%，阿维塔 12 #790 54% → 98.3%，极石 01 #788 67% → 93.7%，锋兰达 #787 87% → 90.8%。
- 前三份原误取低速主动安全，按 83 分表。其余五份原误取行人保护，按 114 分表。#978 两个 300TSI 配置及 #975 两个配置各仅一张明细表，不单独归属。#978、#916 按官网明示百分比，不根据总分自行重算。#916 对应标准续航行政公务版，#794 两驱长续航版，#791 四驱旗领版。保留原规程字段。
- 四组验收、提交后目录校验、48 项采集测试、2 项专项测试、独立差异复核和 git diff --check 通过。两项既有指导价提醒。普通比较仅 8 项 REPORT_CHANGED，专项范围通过。未跑全量本地套件。
- 仓外 `../.safecar-atlas-ciasi-0024fd5-06/approval/` 载荷 SHA-256 为 `a9608c1dc21d3f97e939cf7aef23b8c1d327c4b5c1f6a5f4d8b9b3399081b580`，有效至北京时间 2026-12-20 10:33:12。站长签批后本地验签通过。推送、设置临时 Secret 后创建[草稿 PR #34](https://github.com/Kaga33/safecar-atlas/pull/34)。[PR CI 49960883454](https://github.com/Kaga33/safecar-atlas/actions/runs/49960883454) 通过，合成提交 `0687acf`、手动合并提交 `44b5bf2` 的双亲为 `0024fd5` 和 `4d95264`，文件树与签批提交一致。[main push CI 49961546584](https://github.com/Kaga33/safecar-atlas/actions/runs/49961546584) 通过。两次云端 PASS_APPROVED 均仅 8 项 REPORT_CHANGED，审批范围、双摘要、差异摘要与有效期一致。生产首轮仍见旧资源，迈腾首次加载超时。更新后 Edge 复核 8 台详情页均返回 200，链接及备注匹配，独立检查生产数据包目标报告均无旧备注。两项验收通过后临时 Secret 已删除，两次确认清零。

## 2026-12-17 中保研辅助安全勘误第 5 批（PR #33 已合入并验收）

基于 `2e385be` 的 `98f0e6fb9c93076bff7be148df41cee25067bdfb` 仅修正 8 台待核验车型各一份报告的备注百分比，候选规范化 JSON SHA-256 为 `a2d46a0a2186905e6fbad0b59a3c677623f5903ad8271a208db8dac9865d2737`。

- 萤火虫 #950 36.79% → 93.5%，极氪 007 #940 36.00% → 98.9%，宋 L #903 28% → 91.9%，小鹏 X9 #976 43.00% → 94.9%，宝马 i5 #972 75.91% → 90.2%，卡罗拉锐放 #882 11.67% → 82.4%，日产 N7 #992 64.5% → 93.9%，探陆 #981 58.11% → 79.7%。
- 8 份原表明示 2023 年规程，旧值均来自低速主动安全。辅助安全对应 #950 自在版、#903 662km 卓越智驾型、#981 四驱智驾版7座。其余五份均两配置一张明细表，不单独归属。#64 为选车通告，#114、#116 为结果公告，#972 依据原表。
- 四组验收、提交后目录校验、48 项采集测试、2 项专项测试、独立差异复核和 git diff --check 通过。两项既有指导价提醒。普通比较仅 8 项 REPORT_CHANGED，专项范围通过。未跑全量本地套件。
- 仓外 `../.safecar-atlas-ciasi-2e385be-05/approval/` 载荷 SHA-256 为 `d63320715b649d927df6cdeb81b1c4362d0f279083097a8393ed265d900f3b76`，有效至北京时间 2026-12-20 10:13:22。站长签批后本地验签通过。推送、设置临时 Secret 后创建[草稿 PR #33](https://github.com/Kaga33/safecar-atlas/pull/33)。[PR CI 49958700274](https://github.com/Kaga33/safecar-atlas/actions/runs/49958700274) 通过，合成提交 `5621da7`、手动合并提交 `0024fd5` 的双亲为 `2e385be` 和 `98f0e6f`，文件树与签批提交一致。[main push CI 49959429817](https://github.com/Kaga33/safecar-atlas/actions/runs/49959429817) 通过。两次云端 PASS_APPROVED 均仅 8 项 REPORT_CHANGED，审批范围、双摘要、差异摘要与有效期一致。首轮资源交替，更新后 Edge 复核 8 台详情页均返回 200，链接及备注匹配，独立检查生产数据包目标报告均无旧备注。两项验收通过后临时 Secret 已删除，两次确认清零。

## 2026-12-17 中保研辅助安全勘误第 4 批（PR #32 已合入并验收）

主线 `7e0b92e`（PR #31 已合入并验收）。本地 `codex/ciasi-assist-batch-04` 提交 `33cdd1f6c8f52f5d72712bd96b1a1020059d5db5` 仅修改 `src/data/cars.json` 中 8 台待核验车型各一份报告的备注百分比。候选规范化 JSON SHA-256 为 `118d1a7640e5161fcd1d028d6d87aed3b4c3268f244a2d54e7efee936d50bf29`。

- 蔚来 ES8 #1000 90.13% → 97.3%，理想 i8 #996 89.18% → 100.0%，本田 P7 #985 43.68% → 96.4%，丰田 bZ5 #984 75.16% → 92.6%，奔驰 E 级 #1011 50.00% → 85.5%，大众探岳 L #995 66.25% → 95.9%，奥迪 A5L Sportback #994 33.10% → 97.6%，深蓝 S09 #983 85.76% → 94.0%。
- 已独立复核 8 份原表和 4 份公告。详情页标注 2024 年，公告均写 2023 版规程，仅 #119 明示 2024 年修订，保留目录原规程字段。#984 两配置均列辅助安全，仅一张明细表，不单独归属。#1011、#995、#983 分别对应 E 260L、300TSI 两驱精英和后驱 Max。
- 四组数据验收、目录校验、48 项采集测试、2 项专项门禁测试及 `git diff --check` 通过。保留两项既有指导价提醒。普通比较仅 8 项预期 REPORT_CHANGED 阻断，专项范围在内存验证通过，清单无漏项或多项。
- 已按本批授权本地提交并生成仓外待签包，桌面工具识别为待签，已逐行核对 8 份报告、证据与审批说明。现有签名已用基线登记公钥复验通过，载荷摘要未变，专项范围 ciasi-assist-note-correction 内仅 8 项 REPORT_CHANGED。差异清单、证据引用及凭证双摘要一致，原始包 9003 字节，单行传输文件 12004 字节。远端 main 仍为 7e0b92e，打开的 PR 和仓库 Actions Secrets 均为 0。随后经授权推送第四批分支并设置临时 Secret，创建[草稿 PR #32](https://github.com/Kaga33/safecar-atlas/pull/32)。新触发的 [pull_request 运行 49953619539](https://github.com/Kaga33/safecar-atlas/actions/runs/49953619539) 必需检查 validate-test-build 通过。合成提交 `6744c0a` 双亲为 `7e0b92e` 和 `33cdd1f`，文件树与已签批提交一致。云端 PASS_APPROVED 仅含 8 项 REPORT_CHANGED，审批范围、差异摘要、凭证双摘要及有效期与本地一致。未跑全量本地套件。经授权复核后手动合入 `2e385be`，文件树与已签批提交一致。[main push CI 49954890786](https://github.com/Kaga33/safecar-atlas/actions/runs/49954890786) 通过，8 项 PASS_APPROVED，审批范围、差异摘要、凭证双摘要及有效期与本地一致。生产首轮仍见旧资源，更新后 Edge 按常规链接复测 8 台详情页均返回 200，备注及报告链接匹配。独立复核生产数据包，8 份报告与候选一致，无旧备注。两项验收通过后已删除本批临时 Secret，仓库 Actions Secrets 实测为 0。主线剩 60 条。

## 2026-12-17 中保研辅助安全勘误第 3 批（PR #31 已合入并验收）

本批基线 `968f508`（PR #30 已合入并验收，下见第 2 批）。本地 `codex/ciasi-assist-batch-03` 提交 `5ab8b9e` 仅修改 `src/data/cars.json` 中 8 台待核验车型各一份报告的备注百分比。候选规范化 JSON SHA-256 为 `2b3d5f15563fa790669cfbf75910a8560f570011423dc61e20358816c05036ed`。

- 享界 S9T #1014 99.75% → 98.8%，小米 YU7 #1012 86.90% → 100.0%，方程豹钛7 #1010 79.88% → 96.6%，尚界 H5 #1009 80.50% → 94.7%，理想 i6 #1006 99.00% → 98.6%，小鹏 P7 #1005 88.01% → 100.0%，领克 900 #1004 87.63% → 98.3%，智界 R7 #1003 100.00% → 98.2%。
- 已独立复核 8 份原表和 4 份结果公告。详情页标注 2024 年，公告均写 2023 版规程，保留目录字段并在审批说明披露。辅助安全对应 #1012 长续航版、#1010 两驱 Pro 版、#1009 增程 Max，未外推至其他配置。
- 四组数据验收、目录校验、48 项采集测试、2 项专项门禁测试及 `git diff --check` 通过。保留两项既有指导价提醒。普通比较仅 8 项预期 REPORT_CHANGED 阻断。已生成仓外待签包，桌面工具逐行展示验证通过，有效至北京时间 2026-12-20 09:11:31。
- 站长已签批，本地验签通过。经本批授权推送并直接设置临时 Secret 后创建[草稿 PR #31](https://github.com/Kaga33/safecar-atlas/pull/31)。[pull_request 运行 49948900302](https://github.com/Kaga33/safecar-atlas/actions/runs/49948900302) 必需检查 validate-test-build 通过。合成提交 `923becd` 双亲为 `968f508` 和 `5ab8b9e`，文件树与签批提交一致。云端 PASS_APPROVED 仅含 8 项 REPORT_CHANGED，审批范围、差异摘要、凭证双摘要和有效期均与本地一致。未跑全量本地套件。经授权复核后手动合入 `7e0b92e`，主线剩 68 条待处理。[main push CI 49950038472](https://github.com/Kaga33/safecar-atlas/actions/runs/49950038472) 全部通过，8 项 PASS_APPROVED，双摘要与本地一致。生产首轮仍为旧资源，更新后 Edge 复验 8 台车型详情页均返回 200，已显示新备注和对应报告链接。独立检查生产数据包，目标报告均无旧备注。两项验收后已删除临时 Secret，仓库 Actions Secrets 实测为 0。审核记录已归档至仓外。

## 2026-12-17 中保研辅助安全勘误第 2 批（PR #30 已合入并验收）

本批基线 `f19e2de`（PR #29 已合入，线上验收与临时凭证清理见下）。本地 `codex/ciasi-assist-batch-02` 提交 `5447840` 仅改 `src/data/cars.json` 中 6 台待核验车型的 8 份报告，每份仅替换辅助安全得分率。候选规范化 JSON SHA-256 为 `81f82ac0ad553c361817bb47023fc4a1aac40d3f27e2df754f4b850288e9ebbc`。

- 帕萨特 Pro #979 78.84% → 98.1%，极氪 001 #767 68% → 99.8%，Model Y #1013 42.13% → 93.9%、#784 72% → 87.30%，理想 L9 #1018 96.00% → 100.0%、#749 80% → 93.4%，乐道 L90 #1017 76.13% → 97.6%，腾势 N9 #993 89.88% → 98.7%。
- 已核对 8 份官网原表、摘要、送测配置和 3 份结果公告。#1018 辅助安全对应 Livis，#993 对应尊荣型，不外推至其他配置。#784 按官网保留原始精度。独立复核未发现阻断问题。专项范围本身不保证计划报告齐全，已另按报告 ID 逐项核对。
- 四组数据验收、目录校验、48 项中保研采集测试、2 项专项门禁测试和 `git diff --check` 通过，保留两项既有指导价提醒。普通比较仅 8 项预期 REPORT_CHANGED 阻断。已生成仓外待签包，桌面工具识别为 6 台 8 份并逐行验证证据展示，有效至北京时间 2026-12-20 08:53:19。
- 站长已通过桌面工具签批。用基线登记公钥复验通过，载荷摘要与签前一致，8 份报告逐条匹配计划，原始包 8579 字节，单行传输文件 11440 字节，双摘要核对一致。本批单独获授权推送并直接写入临时 Secret 后创建[草稿 PR #30](https://github.com/Kaga33/safecar-atlas/pull/30)。[新 pull_request 运行 49946391051](https://github.com/Kaga33/safecar-atlas/actions/runs/49946391051) 必需检查 validate-test-build 通过，合成提交 `c127ac3` 的双亲为 `f19e2de` 和 `5447840`，文件树与签批提交一致。云端 PASS_APPROVED 仅含 8 项 REPORT_CHANGED，审批范围、双摘要、差异摘要及有效期与本地一致。未跑全量本地套件。经授权复核后手动合入 `968f508`，主线剩 76 条待处理。[main push CI 49947234881](https://github.com/Kaga33/safecar-atlas/actions/runs/49947234881) 全部通过，8 项 PASS_APPROVED，凭证双摘要与本地一致。生产首次访问仍为旧资源，更新后 Edge 逐份切换并验收 6 台车的 8 份报告，均返回 200，备注与报告链接匹配。独立复核生产数据包，目标报告均无旧备注。两项验收后已删除临时 Secret，仓库 Actions Secrets 实测为 0。审核记录已归档至仓外。

## 2026-12-17 中保研辅助安全勘误第 1 批（PR #29 已合入并验收）

PR #28 合入后的基线为 `716e55b`。本地数据分支 `codex/ciasi-assist-batch-01` 提交 `cba0b33` 仅改 `src/data/cars.json` 中 8 台待核验车型各一条 C-IASI 报告的辅助安全得分率。逐份比对官网原页 SHA-256、送测配置、83 分表及明示百分比，独立复核未发现阻断问题。#919 配置文字有连续空格差异，未改配置。

- #881 小米 SU7 36.94% → 94.6%，#977 问界 M9 98.29% → 100%，#980 乐道 L60 71.35% → 94.8%，#973 昊铂 HT 13.50% → 94.8%。
- #971 理想 MEGA 89.50% → 97.40%，#919 马自达 EZ-6 36.7% → 90.9%，#911 智己 L6 38% → 88.7%，#925 特斯拉 Model 3 27.0% → 85.8%。
- 本地四组数据验收、目录校验与 `git diff --check` 通过，保留两项既有指导价提醒。候选规范化 JSON SHA-256 为 `1713b5d8b5eac607d6a1e3daf205860059fd92f56a3064a5e08517d6275755e0`。相对基线仅 8 项预期 `REPORT_CHANGED` 阻断，`ciasi-assist-note-correction` 已用实际提交生成仓外待签载荷和差异清单，有效至北京时间 2026-12-20 08:20:03。
- 提交前启动的门禁测试首轮有 1 项失败，未保留失败用例名，原因未确认。固定在提交后的干净数据分支重跑 `test_catalog_guard.py`，115 项全部通过。未跑其余测试套件。
- 站长已离线签名。基于上述两个提交和基线登记公钥，8 项差异通过 LOCAL_APPROVAL_VERIFY_PASS，凭证 8075 字节，原始包与传输文件的 SHA-256 均已独立核对。[PR #29](https://github.com/Kaga33/safecar-atlas/pull/29) 已授权手工合入 `main`，合并提交 `f19e2de`。此批合入后剩 84 条，其中常规 76 条涉及 74 台，Model Y 与理想 L9 各两份报告按车同批。零跑 C16 #906 需联查购车提示，D19 #1016 型号待核，6 台已核验车型最后复核。

- 前两次 PR 运行 `49942667285`、`49943280271` 在 `APPROVAL_TRANSPORT_INVALID` 处停止。经站长仅本次授权，从已验签传输文件通过标准输入直接更新同名临时 Secret，再关闭并重新打开草稿。新 `pull_request` 运行 [49943499060](https://github.com/Kaga33/safecar-atlas/actions/runs/49943499060) 的必需检查 `validate-test-build` 通过，门禁返回 `PASS_APPROVED`（8 项 REPORT_CHANGED），范围、有效期和凭证双摘要与本地一致。CI 实测合成提交 `0e10486` 与 PR 接口的 `2ca0984` 有相同的双亲和文件树，文件树与 `cba0b33` 一致。[main push CI 49944402894](https://github.com/Kaga33/safecar-atlas/actions/runs/49944402894) 全部通过，8 项 PASS_APPROVED，双摘要一致。Edge 浏览器首次检查有两页仍为旧值，稍后按原链接复测 8 台均返回 200，已显示新备注和对应报告链接。独立检查生产 JS 中全部 161 台数据，8 条旧备注均已消失。两项验收完成后已删除临时 Secret，仓库 Actions Secrets 总数实测为 0。审核记录已归档至仓外。
- 仓外桌面工具“车安图鉴－待办签批”仅供站长在本机交互使用。常规批次按仓外 `.safecar-atlas-ciasi-*/approval*` 放置申请，使用已同步的本地 main 与当前分支上的一个纯数据提交。核对中文表格及证据后由站长确认并在 OpenSSH 窗口输入口令。工具只在本机签批、验签和打包，不写 GitHub Secret。特殊车型及已核验车型另审。校验程序、策略或登记公钥变化时须先复核工具。仓外 10 项常规测试和 2 项首批集成测试通过，独立审查后已修复详情遮挡并复测。口令窗口及新签名流程仅模拟，未用真实私钥签新申请。

## 2026-12-16 当前状态（PR #23–#27 已合入，理想 L6 #974 试点跑通）

**本地与远端 `main` 均已推进至 PR #26（`b2f8502`，理想 L6 `#974` 纯数据试点合入）及本交接文档提交。** PR #23–#27 云端 `validate-test-build` 与 `main push CI` 均全部通过；Actions Secrets 已清零（`CATALOG_APPROVAL_BUNDLE` 已在 `main push CI` Run `49797754641` 通过后立即删除，`total_count: 0`）。

**正式数据基线更新（`src/data/cars.json`）**：161 台车（14 已核验 / 147 待核验）、236 条碰撞报告、248 条参考链接、211 张正式图片不变；仅修正理想 L6（`li-auto-l6-2024`）中保研 `#974` 报告 `details.additionalNotes` 辅助安全得分率 `89.01%` → `95.9%`，新规范化 JSON SHA-256 为 `66b1aa9cac730fdfe9ee093e5657b34ec387a30046ab868093f13d40a6ea0e1e`。剩余 **92 条**中保研辅助安全得分率备注待分批收口（84 台待核验车型 + 6 台已核验车型；零跑 C16 须另联动复核 `groupAdvice.pitfalls[0]`，零跑 D19 `#1016` 型号差异继续暂缓）。

**离线审批状态**：`scripts/approval_policy.json` 与 `scripts/trusted_approvers.pub` 已注册站长匿名审批标识 `maintainer-k1`（1 把本机独立离线 Ed25519 公钥），**仅授权极窄范围 `ciasi-assist-note-correction`**（单批上限 `8` 台、仅允许 C-IASI `details.additionalNotes` 内唯一 ASCII 百分比替换）；`REPORT_CHANGED` 仍保留在 `CORE_NEVER_APPROVABLE` 并对普通 PR 及其他范围默认硬阻断；`verified-safety-correction`、`stage03-unknown-migration` 仍未授权审批人，`data-rollback` 继续冻结。

### 2026-12-16 PR #23–#27 合并记录与试点验收（供新对话直接接续）

| PR | 合并提交 | 范围与核心成果 |
| --- | --- | --- |
| #23 · 中保研采集 | `413f5d6` | 合入 `scripts/sync_ciasi.py`、`scripts/tests/test_ciasi_sync.py` 与 `docs/HANDOFF.md`（11 个双签/TECS 离线勘误文件已 SHA-256 核验归档至仓外 `../.safecar-atlas-archive-v2-correction-20261216`，不合入 `main`）。 |
| #24 · 瘦身勘误门禁 | `786e518` | `scripts/catalog_guard.py` 新增 `ciasi-assist-note-correction` 极窄范围与 `scripts/tests/test_catalog_guard.py` 回归测试；经独立安全审查者初审 + 复审 0 Blocker / 0 High / 0 Medium。 |
| #25 · 2 文件注册 | `9feb936` | 仅改 `scripts/approval_policy.json` 与 `scripts/trusted_approvers.pub`，启用 `ciasi-assist-note-correction` 并注册站长匿名公钥 `maintainer-k1`。 |
| #27 · 测试解耦 | `8345205` | 解除 `scripts/tests/test_catalog_guard.py` 对可变 `HEAD` `cars.json` 摘要及 L6 原文案的硬编码耦合（保留对历史不可变 `INITIAL` 提交的摘要校验），扫清所有后续纯数据 PR 障碍。 |
| #26 · L6 #974 试点 | `b2f8502` | 纯数据试点（仅改 `src/data/cars.json` 1 行：`89.01%` → `95.9%`），由站长本机离线 Ed25519 签批并通过 PR CI（4m21s）与 `main push CI`（Run `49797754641`，3m39s），随后立即清零临时 Secret。 |

- **当前测试基线**：`scripts/tests` 已增至 **321 项**（CI 下限仍保持 `310`）、`workbench_server/tests` **83 项**、前端 Vitest **110 项**，合计 **514 项**；远端 `main push CI` 已全绿。
- **未执行项（待新对话按负责人选择推进）**：
  1. 线上 EdgeOne 生产页目检确认（`https://www.safecar.dpdns.org/?car=li-auto-l6-2024` 已更新为 `95.9%`）；
  2. **选项 A**：按每批 ≤ 8 台分批收口剩余 92 条中保研辅助安全得分率备注（沿用已跑通的 `prepare-approval` → 站长本机离线 `ssh-keygen -Y sign` → `bundle-approval` → 临时 `CATALOG_APPROVAL_BUNDLE` → 合并后清零 Secret 流程；零跑 C16 与 D19 `#1016` 单独核对，6 台已核验车型单独审慎处理）；
  3. **选项 B**：启动**阶段 07 线上多账号工作台**（独立私有运维仓 + Cloudflare Workers + D1 存去 EXIF WebP 证据图、免绑卡不启用 R2 + Cloudflare Access 免费邮箱验证码登录 + 站长批准后自动向 `safecar-atlas` 开启 GitHub PR，复用主站 `src/workbench/` 全中文前端）。

### 2026-12-16 PR-A 收尾与平台核查（站长终审极简路线启动）

经负责人授权，已完成以下核查与分支收尾：

- **GitHub `main` Ruleset 与 EdgeOne 发布核查通过**：
  - GitHub 仓库 Ruleset `Protect main`（ID `29397149`）已处于 `active` 生效态：强制走 PR、强制 `validate-test-build` 状态检查且要求分支最新、禁止强推与删除、`bypass_actors` 为空（零绕过）、`allow_auto_merge: false`、Actions Secrets 数量为 `0`；最近一次 `main push CI`（`7f0f1b7`）通过。
  - EdgeOne Pages 配置 `edgeone.cmd validate` 零报错；线上 `https://www.safecar.dpdns.org/` 与 `/images/cars/li-auto-l6-2024.webp` 均返回 `200` 且响应头 `Cache-Control: public, must-revalidate, max-age=0` 生效，按负责人决定保留 `main` 自动发布。
- **PR-A 范围与重型双签文件归档**：
  - 本次 PR-A 仅包含中保研采集修复与测试（`scripts/sync_ciasi.py`、`scripts/tests/test_ciasi_sync.py`）及本交接文档（`docs/HANDOFF.md`），不触碰正式数据、图片、策略或公钥。
  - 此前 A/B 阶段双签离线勘误模块（10 个 `scripts/report_correction*.py` 与测试文件，及 `scripts/backup_catalog.py` 对应改动）已完整归档并经 SHA-256 校验留存于仓外 `../.safecar-atlas-archive-v2-correction-20261216`，不合入 `main`，与 `../safecar-atlas-trusted-gate/` 一并作为未来多人共治储备。
- **下一步（已获授权推进）**：按瘦身版勘误方案顺序推进 PR-1（`scripts/catalog_guard.py` 新增极窄专用 `ciasi-assist-note-correction` scope，`REPORT_CHANGED` 继续默认硬阻断）→ PR-2（2 文件注册站长本机离线 Ed25519 公钥）→ PR-3（理想 L6 `#974` 纯数据试点）→ 剩余 92 条分批收口，随后启动阶段 07 线上多账号工作台。

### 2026-12-16 历史报告勘误 D 阶段（仓外 TECS 离线实现与独立审查完成，未接入远端）

在 `codex/ciasi-assist-review`（`HEAD = 7f0f1b7`）接续 A、B 阶段成果，保留全部既有未提交修改与未跟踪文件。**本轮未改动主仓代码、工作流、策略、公钥、正式数据或图片（仅增补本节交接记录）。`REPORT_CHANGED` 仍永久硬阻断，`03-C` 仍为零公钥关闭态，`data-rollback` 继续冻结；未注册正式公钥、未接触正式私钥、未变更平台权限、未提交/推送/合并/部署。**

- **方案与架构审查**：起草 D、E 阶段实施方案并经独立只读架构与安全审查复核，闭环 9 项方案问题（含普通推送同步推进 `anchor_commit`、`ci.yml` 路径隔离与 03-C 校验 100% 等价承接、在途 PR 互斥与过期/冻结 Check Run 主动翻红、通道 A 专项与通道 B 普通提交发布解耦、全安全态仓外只读 Checkpoint 防 DB 回滚及 Windows 专用私有临时目录 ACL 加固）。
- **仓外独立运维服务实现（`../safecar-atlas-trusted-gate/`）**：纯 Python 3.10+ 标准库实现外部可信检查服务（TECS），物理隔离于 `safecar-atlas` 仓库，零污染 `backup_catalog.py::allowed()` 与 `scripts/requirements-test.txt`。包含：
  - `tecs/config.py`：五目录物理分离硬校验（含固定 6 模块父目录与私有临时目录隔离）、防符号链接/NTFS 重解析点（含损坏 Junction）及单硬链校验；
  - `tecs/store.py`：SQLite WAL 单写者持久化台账（`BEGIN IMMEDIATE` + 进程排他锁 + 跨重启单调时钟 + 永久防重放表 + SHA-256 哈希链审计日志 + 通道 A/B 双发布表 + Outbox + 提交后刷盘的仓外只读 Checkpoint + `intake_bundles` 静态认证加密）；
  - `tecs/gate.py`：与 `.github/workflows/ci.yml` 等价的路径隔离与 03-C 注册校验、非注册 PR 修改 `scripts/report_correction_signers.pub` 硬阻断、双事件归一化与 `reconcile_main` 第一父链补验、违规落地持久化 `HALT` 及 Watchdog 主动翻红；
  - `tecs/github_app.py`：常量时间 HMAC-SHA256 Webhook 验签、仓库名/数字 ID/安装 ID 强绑定（排除 `bool`）、异常容错异步队列与带外 Admin Intake 接口；
  - `tecs/publisher.py` & `tecs/ops_checks.py` & `tecs/cli.py`：独立 EdgeOne 产物发布器（事务内以 DB 授权摘要为准防篡改、`project_name` 白名单防 Windows `.cmd` 注入、默认 `dry_run=True`）、fail-closed Windows `icacls` 解析与 SEC-03 零泄漏检查、以及运维带外 CLI。
- **离线验证与独立代码安全审查**：
  - 仓外 TECS 回归套件实跑 **15 项全部通过，0 跳过**（`py -3 -I -B -X utf8 -m unittest discover -t . -s tests -v`），覆盖真实临时裸库、真实 OpenSSH Ed25519 双签（gen-1 引导 → gen-2 注册 → 普通 PR 推进 `anchor_commit` 与通道 B 发布 → `#974` 预览/漏送补验/三角色发布与干跑部署）、SQLite 回滚与删 Checkpoint 阻断、时钟回拨、Fork/混路径/无预览落地 `HALT`、篡改 `dist/` 阻断与 Windows ACL fail-closed 解析。
  - 主仓 `catalog_guard.py verify HEAD`、`compare HEAD` 与 `git diff --check` 通过，正式目录 161 台车、236 份报告、211 张图片不变。
  - **独立代码安全审查与复审完成**：初审检出 12 项问题（5 Blocker / 3 High / 4 Medium，含 Checkpoint 提交顺序与缺失校验、落地违规 `HALT` 持久化、发布器 DB 权威摘要核验、`reopened` 过期复核、`icacls` fail-closed 等），全部修复并复跑 15 项通过后，独立复审确认 **0 Blocker / 0 High 残留**，仅提示生产/E-1 启动时须从宿主机 OS Keystore 注入随机 32 字节 `intake_key`（禁止使用测试默认回退密钥）。
- **未执行项（均须另行授权）**：远端 GitHub App 注册、Ruleset 配置、EdgeOne 断开 `main` 自动部署、沙盒仓 `SEC-03` 6 态探针与 E-1 全链路远端演练、双离线介质物理备份恢复演练、本机专用目录 Windows ACL 实测加固、正式公钥注册及 `#974` 纯数据试点均尚未执行。

### 2026-12-16 负责人确认的轻量化收口与在线工作台方向（供新对话直接接续）

负责人已确认当前单维护者阶段不部署常驻外部 TECS 服务器，转入**「站长终审极简路线」**，并确定了后续顺序与架构边界：

1. **仓外 TECS 留存定位**：`../safecar-atlas-trusted-gate/`（15 项离线测试通过、独立安全复审 0 Blocker / 0 High）作为未来多人协作与高安全共治储备原样保留，当前不上线运维。
2. **执行顺序（先收尾，再建线上工作台）**：
   - **第一步（当前优先）**：收尾 `codex/ciasi-assist-review` 分支既有成果（明确中保研采集修复与离线工具的提交/拆 PR 策略，仍须负责人明确授权后才可 commit/push），完成 GitHub `main` Ruleset 与 EdgeOne 受控发布核查，按精简的**「`REPORT_CHANGED` 默认硬阻断 + 站长单人离线确认放行」**跑通理想 L6 `#974` 试点并分批收口剩余 92 条中保研备注。
   - **第二步（收尾后启动）**：实施阶段 07 线上多账号工作台，已确认技术口径：
     - **0 元免绑卡架构**：复用现有 `src/workbench/` 全中文大白话前端 + **Cloudflare Workers + D1（SQLite）**，去 EXIF 压缩后的 WebP 证据图直接存入 D1（**不启用 R2，避免绑卡验证**）；
     - **多账号与权限隔离**：**Cloudflare Access** 免费版（邮箱 6 位验证码登录，50 人以内免费），白名单严格区分编辑者（仅起草/传证据/提交审核，零正式站写权限）与站长（唯一终审）；
     - **受控发布闭环（方式 1）**：站长在工作台点「批准」后，Worker 使用最小权限 Token 自动向 `safecar-atlas` 开启一条 **GitHub Pull Request**（无权直接推送或合并 `main`），经 GitHub Actions 自动安检并由站长最终人工 Merge 后上线；
     - **仓库隔离**：Cloudflare Workers 后端与部署配置独立建私有运维仓，不污染 `safecar-atlas` 的 `backup_catalog.py::allowed()` 白名单与 EdgeOne 主站纯静态构建。
3. **本轮未改正式数据与平台配置**：分支 `codex/ciasi-assist-review`、`HEAD = 7f0f1b7`，保留全部既有未提交修改与未跟踪文件；`REPORT_CHANGED` 通用硬阻断与 `03-C` 关闭态不变，未提交/推送/合并/部署。

### 2026-12-16 历史报告勘误 A、B 阶段（V2 离线开发完成，未启用）

本节更新下方 V1 记录中的注册、白名单和测试状态。沿用 `codex/ciasi-assist-review` 和本地 `7f0f1b7`。保留上阶段采集修复、V1 工具及测试原字节，交接仅增补本节。**当前 BASE 实测仍返回 `CORRECTION_NO_REGISTRATION`。未创建专项公钥文件，03-C 仍为零公钥，`data-rollback` 继续冻结。** 未修改普通比较器、策略、工作流、发布配置、正式数据或图片。未接触正式私钥，未提交、推送、合并或部署。

#### A 阶段的注册与恢复

- [专项注册校验](../scripts/report_correction_registry.py)使用独立 V2 规范 JSON 和专项 Ed25519 命名空间，核对仓库名及数字 ID。外部可信快照必须同时锁定完整 BASE、仓库 ID、注册代次和文件原始 SHA-256。只读校验注册候选，拒绝给当次变更自授权。首次仅允许从明确指定的无注册 BASE 单独引入第 1 代空表。其后要求恰好递增一代，保留零键或起草、复核各一把不同的键。退出角色的公钥原始 SSH wire 字节 SHA-256 永久加入撤销集合，不能复活或跨角色复用。冻结时只接受清空有效注册。普通策略仍须禁止 `REPORT_CHANGED` 且无普通审批人。
- [备份工具](../scripts/backup_catalog.py)仅增加 `scripts/report_correction_signers.pub` 这一精确公钥路径，检查普通文件模式及内容。含专项注册的 `restore-check` 必须用 `--correction-context` 指定仓外且独立于备份目录的可信文件，字段为 `repository`、`repositoryId`、`anchor`。锚值为 `repositoryId`、`generation`、`registrySha256`、`commit`。不能从待恢复归档自行推导最新锚。旧无注册快照仍支持普通恢复演练，若提供专项锚则不能冒充已注册版本。恢复演练不得作为解冻依据。
- 仅在临时裸库验证注册、轮换、清空、拒绝旧键重新启用、错误代次、混入文件、备份和隔离恢复。合成夹具使用测试验证器，实际双介质备份及恢复未执行。未来任何正式注册均须单独授权、带外核指纹和人员分工，只能单文件独立 PR，不能混入 03-C 注册。

#### B 阶段的双事件与发布模拟

- [V2 工具](../scripts/report_correction_v2.py)的 `prepare` 在仓外核原件摘要并生成待签字节，不签名。`simulate` 仅接收双签载荷和独立输入的上下文、预览及落地快照。签名绑定仓库 ID、PR、唯一申请号、BASE、源提交、完整合并树、注册代次、策略与实现摘要、原件摘要、双方核对声明及最长 168 小时的时效。仍限未核验理想 L6 `C-IASI:974` 原备注唯一的 89.01% → 95.9%。两次均从 Git 对象重算单文件、单报告、单处替换和全量结构及业务差异，分别验双签，检查源提交唯一父为 BASE、目标双亲依次为 BASE 与源提交且树与源相同。预览和落地提交号可不同。成功仍返回 `offlineOnly=true` 和 `catalogBlock=REPORT_CHANGED`。
- [串行内存台账](../scripts/report_correction_ledger.py)仅模拟。以最后可信提交为起点，记录一次性 PR 与 push 回执，核对事件、运行、重试序号、时效及注册状态。重复投递不重复推进，错配、断链、失败、撤销或过期即终止。模拟构建、独立复核及人工发布须匹配落地提交、运行与完整路径/字节数/SHA-256 清单，发布前再输入注册代次、摘要及冻结状态。普通推进须由可信调用方明确核验，不能跳过待处理专项。没有部署接口。
- CLI 入口可用 `py -3 -I -B -X utf8 scripts/report_correction_v2.py --help` 查看，提供 `check-registration`、`prepare`、`simulate`。输入样例见[注册与恢复测试](../scripts/tests/test_report_correction_registry.py)、[事件及双签测试](../scripts/tests/test_report_correction_v2.py)、[台账测试](../scripts/tests/test_report_correction_ledger.py)。V2 与备份命令行工具禁用 Git 按需取回及传输协议。库调用方须提供可信、完整且禁止按需取回的本地仓库。V1 按原样保留，会将位置异常的父提交头计入父关系，不能用于 V2 拓扑检查。

#### 本地验收与后续边界

- Windows 本地 Python 3.14.2 实跑 `scripts/tests` **382 项通过，0 跳过**（新增 41 项，含既有 V1 的专项合计 64 项），`workbench_server/tests` **83 项通过，0 跳过**，Vitest **110 项通过**，合计 **575 项**。`npm.cmd run typecheck` 与 `npm.cmd run build` 通过，构建输出定向至仓外临时目录。复验脚本可用 `py -3 -I -B -X utf8 -m unittest discover -s scripts/tests -v`，专项筛选 `-p "test_report_correction*.py"`。未调整 CI 的 310 / 83 下限。早期联调时受检源码在运行中更新，触发 `CORRECTION_V2_IMPLEMENTATION`，代码稳定后按原校验重跑通过。
- 独立测试代理使用临时 Ed25519 密钥和真实 OpenSSH 验签，以合成 Git 预览与落地回执驱动台账，完整模拟构建清单、独立复核和发布。缺失预览、篡改重复投递、错误清单、撤销及发布前冻结均阻断。额外两项内存联调不计入仓内测试总数。
- 四组数据校验、`catalog_guard.py verify HEAD`、`compare HEAD`、`git diff --check` 及未跟踪文件逐一空白检查通过。正式目录 161 台车、236 份报告、211 张图片不变，仅既有换行差异。在内存对可信目录模拟 #974 单处替换，恰有 1 项结构差异和 1 项 `REPORT_CHANGED` 阻断，未写入文件或签署真实报告。保留两项指导价提醒、Python 已有弃用提示和车型数据分块体积提醒。
- **独立架构与安全审查已完成。** 初审指出非连续的 `parent` 头可能被误计为真实父提交，保留路径为空 Git 树可能漏检。注册与 V2 改用严格的首行树和连续父提交检查，备份另做非递归路径检查。使用临时裸库构造了 Git 自身只认一个父提交的错位头部，注册和勘误均拒绝。补测空树及显式冻结参数，修复隔离模式下备份命令导入问题，复审未发现本轮剩余阻断。审查为静态复核，测试另行执行。
- **尚未获得启用授权。** 规范化事件、最新外部锚、冻结状态、人员标识和完整产物清单均为受信输入。离线工具不能证明 GitHub 来源、真实人员独立、原件真实性或产物来源。每次 CLI 模拟新建台账，防重放只在同一实例内有效，未实现跨进程持久化或并发控制。未接入 GitHub App、Checks、Ruleset、Secret、远端 CI 或 EdgeOne。后续须另批可信执行与权限边界、持久防回退、真实双事件及漏送补验、SEC-03、Windows ACL、双备份恢复和发布旁路阻断。EdgeOne 独立监听 main 的风险仍在。上述验证和独立纯数据试点均需另行授权。

### 2026-12-16 历史报告勘误审批（方案已确认，离线实现，未启用）

负责人已确认下方提案并授权开发、离线测试和独立审查。沿用 `codex/ciasi-assist-review` 和 `7f0f1b7`，保留上阶段未提交的采集修复、测试和交接。**现有比较器、普通审批范围、CI、注册表、正式目录与图片均未改变。** 专项工具没有接入任何放行路径，离线验签成功也保留 `REPORT_CHANGED`。当前 BASE 缺少专项注册，实测返回 `CORRECTION_NO_REGISTRATION`。

#### 实现范围

- [单报告校验](../scripts/report_correction_scope.py)只接受未核验理想 L6 `li-auto-l6-2024` 的唯一归属 `C-IASI:974`。核对原始链接、年份、规程、送测配置和完整备注，限定为将原句中的 89.01% 替换成[官网表格](https://www.ciasi.org.cn/products/show-974.html)明示的 95.9%。从 BASE 重建完整目录字节，独立核对业务差异与结构差异，仅接受一个对应的 `REPORT_CHANGED`。其他报告、顺序、图片、文件模式、额外 INFO、数值拼写、换行或批量阻断均不得夹带。工具不生成修改后的目录。
- [离线工具](../scripts/report_correction.py)只提供 `prepare` 与 `verify`。准备阶段生成规范 JSON 待签载荷，绝不签名。验签阶段从可信输入重建载荷并逐字节比较，要求起草人与复核人的两个独立 OpenSSH Ed25519 签名。专项命名空间、角色和公钥分别校验，禁止共用密钥或复用普通审批密钥。有效期最长 168 小时。不同密钥无法证明两位操作者的真实身份，人员分离仍需人工确认。
- 本次保守限定为源提交直接以指定 BASE 为唯一父提交，预览和落地只接受父提交依次为 BASE、源提交且树与源提交完全一致的双亲合并。拒绝 squash、变基、追加提交及其他文件变化。签名绑定仓库、BASE、源提交、完整合并树、合并方式、可信实现与策略摘要、报告前后原文与摘要、目录及图片摘要、全量差异摘要、角色、时效和证据清单。每次验签单独返回本次目标提交、事件、载荷摘要、`offlineOnly=true` 和原阻断码。事件及提交坐标须由可信调用方提供，本地 CLI 无法证明 GitHub 事件来源。
- 证据清单锁定型号、送测版本、报告链接、表名、79.62/83、95.9%、取证时间和原件 SHA-256。校验仓外归档字节的摘要，不自动判断原件真实性或配置适用性。不得上传原件、复核身份或私钥。输入、输出与验签临时位置须避开脚本仓库、实际 Git 目录及同仓全部工作树，拒绝覆盖已有输出。

#### 本地验证和下一步

- 本轮 `scripts/tests` 全套 **341 项通过，0 跳过**（含上阶段 318 项与本轮 23 项）。四组数据校验、`catalog_guard.py verify HEAD`、`compare HEAD`、`git diff --check` 及新增文件逐一空白检查通过。正式目录规范化摘要与图片一致，仅保留既有换行差异、两项指导价提醒和 Python 弃用提示。未重跑前端、工作台或远端 CI。未提交、推送、合并或部署。
- [范围用例](../scripts/tests/test_report_correction_scope.py)和 [Git、证据与双签用例](../scripts/tests/test_report_correction.py)合计 23 项通过。使用合成目录、临时裸库、临时测试密钥和真实 OpenSSH 验签，覆盖正常预览及落地、错误归属、跨机构与多报告、隐含类型变化、混入文件、失效时间、重复密钥、错误签名、证据漂移和仓内路径。用可信目录在内存验证单处替换恰有 1 项业务阻断和 1 项结构差异，211 张图片不变。未对真实报告生成签名或投递凭证。
- 独立审查发现仓外路径未覆盖另一工作树、Git 元数据和验签临时位置，以及部分负例同时改变了多个条件。修复后复审未发现剩余阻断。审查者独立实跑 12 项范围测试，另在内存模拟 7 个路径场景；多工作树列表为模拟，未创建额外工作树。
- 复验命令为 `py -3 -I -B -X utf8 -m unittest discover -s scripts/tests -p "test_report_correction*.py" -v`。使用 `py -3 -I -B -X utf8 scripts/report_correction.py prepare --help` 和 `verify --help` 查看参数，合成请求格式见上述 Git 与双签用例。
- **尚无正式试点授权。** 预留的 `scripts/report_correction_signers.pub` 不存在，也未加入备份白名单。未来如获授权，先单独设计并审查专项注册、撤销、备份与可信执行入口，确保不混入 03-C 注册 PR。远端双事件身份、SEC-03 隔离、双备份恢复、Windows ACL 和发布阻断均未验收。EdgeOne 独立监听主分支，无法仅凭本地验签保证失败时停止发布。上述条件和独立纯数据试点均需另行授权，不得据此修改 93 份历史备注。

### 2026-12-16 中保研采集修复与规程核查（本地未提交）

在 `codex/ciasi-assist-review` 接续下方得分率核查，保留原交接。以下为该次核查后的增量结果，文中“现行解析器返回空值”和“23 份待核”描述的是修复前状态。正式目录及线上展示未改，历史备注问题仍在。

- 旧版 `.pa_tab_box` 把项目和分值拆在不同单元格，新版成绩表位于 `.boxsecondR .threeListItem`，原来的正文分块均未能绑定。现在只在同表同时定位车对车自动紧急制动、车道辅助和整车前照灯时读取总得分与官网明示得分率。保留原始观测，缺失、歧义或冲突转人工复核。仅用总分检查范围和一致性，不填补缺失百分比。抽取 AEB 分项也限对应项目行，新版行人表的 VRU 不归入辅助安全。
- 一致性容差是本地保守校验，差距达到 0.1 个百分点即不采信。94 份中有 9 份按总分四舍五入到一位小数会与原文相差 0.1 个百分点，如[零跑 C16](https://www.ciasi.org.cn/products/show-906.html)为 74.36/83、89.5%。[报告 #784](https://www.ciasi.org.cn/products/show-784.html)为 99.5/114、87.30%。保持网站原精度，不假设统一舍入规则。

#### 23 份网页年份与结果公告逐批对照

以仓外核查记录中的报告直链、目录送测版本与公告型号定位，逐页复核了 19 份测评年份为 2025 年、4 份为 2026 年的报告。详情页均写“规程版本：2024年”，目录均写“2023版规程”。以下按详情页关联 PDF 封面车型及发布年月与中保研结果公告交叉匹配，未把发布年当测评年。七批公告均支持目录的 **2023 版**。首批 3 份明确提到 2024 年修订，其余 20 份的公告只明确版次，不逐份补写修订年份。

| 中保研结果公告（发布日期） | 报告 ID 与车型 | 公告中的规程 |
| --- | --- | --- |
| [2025-11-28](https://www.ciasi.org.cn/news/show-119.html) | #983 深蓝 S09、#984 丰田 bZ5、#985 本田 P7 | 2023 版（2024 年修订） |
| [2026-01-21](https://www.ciasi.org.cn/news/show-120.html) | #993 腾势 N9、#994 奥迪 A5L Sportback、#995 大众探岳 L、#996 理想 i8 | 2023 版 |
| [2026-03-26](https://www.ciasi.org.cn/news/show-122.html) | #1000 蔚来 ES8、#1003 智界 R7、#1004 领克 900、#1005 小鹏 P7、#1006 理想 i6 | 2023 版 |
| [2026-05-28](https://www.ciasi.org.cn/news/show-124.html) | #1008 问界 M8、#1009 尚界 H5、#1010 方程豹钛 7 | 2023 版 |
| [2026-08-27](https://www.ciasi.org.cn/news/show-126.html) | #1011 奔驰 E 级、#1012 小米 YU7 | 2023 版 |
| [2026-09-29](https://www.ciasi.org.cn/news/show-128.html) | #1013 特斯拉 Model Y、#1014 享界 S9T | 2023 版 |
| [2026-11-26](https://www.ciasi.org.cn/news/show-129.html) | #1015 大众朗逸 Pro、#1016 零跑 D19、#1017 乐道 L90、#1018 理想 L9 | 2023 版 |

[规程发布通知](https://www.ciasi.org.cn/news/show-111.html)明确“2023版2024年修订”于 2024-11-14 发布、2025-03-01 实施。[配套管理办法第 2.4.6 节](https://www.ciasi.org.cn/uploads/tinymce/images/bbe58ced49c8e06c2845e8732ad1621467c13c4c5f834.pdf#page=14)仍引用 2023 版车辆辅助安全指数整体评价规程。页面年份与修订年吻合，但未见官网定义两者恒等。解析器将页面年份保留在 `protocol.rawDeclarations`，单凭该字段不生成版本，不设置全局年份映射，不把这 23 份列为版次错误。

23 份 PDF 的可提取文本均未检出明确规程版次，未逐页核读图像。另有一项型号待核。[零跑 D19 #1016](https://www.ciasi.org.cn/products/show-1016.html)网页第二配置及目录均写 `FFZ6530BEVWD19A`，目检[报告第 2 页](https://www.ciasi.org.cn/uploads/push/5d75a8313c8adceb48e832c149b135fa.pdf#page=2)对应的纯电 720 智尊版六座为 `FZ6530BEVWD19A`。保留差异，暂缓该报告的任何勘误，不能自行删字母或据此判断配置适用性。

#### 历史报告专项勘误审批提案（原案已确认，离线实现进度见上方）

**建议仅试点一份报告的一处得分率，首选待核验的理想 L6 #974。** 当前 `REPORT_CHANGED` 仍永久禁止普通审批，两种已有 scope 均不适用。即使以后注册了 03-C，也不能据此改报告。确认本提案只表示允许继续设计或按另行授权开发，不授权注册、签名、改数或发布。

1. **范围**。未来由可信 BASE 独立检查专项申请，原比较器仍完整输出 `REPORT_CHANGED`，绝不把它加入通用白名单。仅接受纯数据 PR 的 `src/data/cars.json` 单一文件、单一既有归属、单份 C-IASI 报告。按车型 ID、稳定 `report_key`、原始直链、数组位置和完整报告前后摘要绑定。只允许 `details.additionalNotes` 内唯一带“辅助安全得分率”标签的十进制百分比替换，范围 0–100%，须有实际数值变化。由 BASE 用原文重建并逐字节比对完整候选，拒绝多处匹配、重排、格式夹带、其他字段或元数据差异。
2. **证据与责任**。起草人与独立复核人逐项核对公告型号、年款、送测配置、原始链接、报告页或表格定位、总分、满分、明示百分比及取证时间和摘要。仓外保存原件与复核记录。遇来源冲突、版本不明、重复归属或无法复现场景即暂停。首轮排除 6 台已核验车型、#1016、备注数值相同的 #1008 及无该备注的 #844。C16 暂缓，须另审 `groupAdvice.pitfalls[0]` 中关联数字与“偏一般”，避免两处不一致。禁止自动采纳或变更核验历史。
3. **授权与拒绝条件**。如获准另行开发，专项验签仅信任 BASE 中预先生效且单独授权的规则与公钥，不接受候选自批。独立域签名绑定仓库、BASE 与候选提交、策略与比较器摘要、完整目录原始及规范化摘要、图片清单、所有结构与业务差异（含 INFO）、证据清单、原文与替换值、有效期及匿名复核标识。只在精确匹配上述唯一差异且专项签名有效时才可由未来专项门禁处理这一项。无可信注册、失效、撤销、变基、追加提交、摘要漂移、其他阻断（含 `BULK_SAFETY`）一律拒绝。禁止通过拆批规避批量门禁，93 条整体治理须另议。
4. **顺序和验收**。先由负责人决定是否接受单报告范围、独立验签和人工分工。若授权开发，先独立纯代码与离线合成测试、再独立审查；启用前另行完成可信工作流复核、双备份恢复、SEC-03 远端隔离验证及专门注册授权。最后单独授权纯数据试点，人工验收详情及历史标签、卡片和 PK 首选报告不变。补测错车、同车多报告、跨机构、修改评级或链接、额外 INFO、历史状态变化、签名重放到其他提交、过期和空注册，任一失败停止。后续勘误仍须重新审批，禁止删除历史报告或启用 `data-rollback`。
5. **启用前必须解决两次 CI 的身份绑定**。现行工作流取 `github.sha`，PR 合并预览与最终 `main push` 的提交号可能不同。建议签署 PR 源提交、目标 BASE、预期完整合并树和唯一允许的合并方式。预览和落地主动校验 BASE、父提交、源提交与树的对应关系，独立记录两次实际目标提交。不能证明来源的合并方式、树漂移或基线变化均拒绝，重新评审签批。必须先用合成样本验证两种事件及失败时停止发布的能力，不能依赖事后撤回或假定一次提交签名两处通用。该前置项尚未实测，未解决不试点。

#### 本轮验证与剩余边界

- **官网只读复验**。重新获取 95 个目录直链，在内存执行 `parse_detail_page`。94 份的得分率字符串与仓外记录的 `officialAssist.percent` 逐字一致（114 分表 49 份、83 分表 45 份），对目录仍为 93 份不同、1 份数值相同。#844 未生成辅助安全得分率。45 份新表中，网页规程年份原文保留 2023 年 22 份、2024 年 23 份，单独解析均未推定版次。49 份旧表所在页面仍有其他未归属的得分率观测（如行人表），继续提示人工核对。以上只验证详情与专项字段，未确认全部评级，未运行线上列表同步或导出正式候选。
- **离线回归与独立审查**。`scripts/tests/test_ciasi_sync.py` 新增 8 项，合计 48 项通过，含模拟 HTTP 的 CLI 在 `audit.conflicts` 标记 L6 的 `note_score_changed`、输入及 `proposedCatalog` 原样保留。独立审查复现了表外历史标题误归属、异常项目标签、同值短文影响精度及重复表分项残留，修复后复审未发现阻断，审查者另跑 7 项只读用例。审批提案补入双事件验证前置条件。
- **硬阻断复验**。以 `7f0f1b7` 为基线，仅在内存把 #974 备注从 89.01% 换为 95.9%，得到 1 个 `REPORT_CHANGED` 阻断。单独模拟仅修订 91 台车的 93 条备注，得到 93 个 `REPORT_CHANGED` 与 1 个 `BULK_SAFETY` 阻断，本轮未模拟改写 C16 购车提示。正式数据、图片、策略、公钥、比较器与 CI 均无差异。
- **本地检查**。`scripts/tests` 全套 318 项通过，0 跳过（含上述 48 项），CI 下限未变。四组数据校验、`catalog_guard.py verify HEAD`、`compare HEAD` 与 `git diff --check` 通过，规范化摘要与交接一致。仍有既有换行差异、两台车型指导价提醒和 Python 弃用提示。未重跑前端、工作台、远端 CI 或生产站验收，未提交、推送、合并或部署。下一步等待负责人确认勘误方案，任何机制改动及试点另行授权。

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
  本机工作台只读预检使用 `py -3 -I -B -X utf8 scripts/start_local_workbench.py --check`。

### 2026-12-15 本机工作台验收记录

- **正式目录与 PR #21 一致。** 四组数据校验、`catalog_guard.py verify HEAD`、相对 PR #21 的 `compare` 和 `git diff --check` 通过。工作区 `cars.json` 仅有 LF/CRLF 格式差异，规范化摘要与图片一致。`vw-tharu-xr-2027`、`haval-h6-classic-2024` 的指导价仍待补充。
- **首轮本地 503 项测试全部通过，0 跳过**（脚本 310、工作台后端 83、Vitest 110），前端类型检查通过。Python 仍提示 `PurePath.is_reserved()` 将在 3.15 移除，见下方 B.4。
- **第二轮在无头 Edge 跑通合成样本。** 仓外临时测试库使用一次性令牌模式。贡献者修改合成车型价格备注、保存草稿、上传带 EXIF 的 JPEG 并送审。重启后端后，维护者用新口令登录，确认中文前后值及默认折叠的技术详情。未勾选时批准被拦截，核对 3 组差异后可批准并导出。导出包中仅目标车型的价格及证据图字段有变化，仍为待核验。图片已转为 60×80 WebP，EXIF 为空。摘要标明 `local_token_account_separation` 和 `realIdentityTwoPersonVerified=false`。临时样本已随测试结束释放，未对真实车型执行审核或导出。
- **旧库原样保留。** 默认运行库绑定 `e6e0934`，预检按设计中止。改用独立仓外目录和备用端口后，预检与启动通过。无头 Edge 实测登录页显示贡献者和维护者两个选项、一次性令牌输入框、基线 `7f0f1b7ed883` 和 161 台车（14 台已核验）。已关闭本次服务并确认两个备用端口均已释放。
- 在仓库根目录用 PowerShell 生成不含 `..` 的仓外绝对路径。以下仅执行预检，人工试跑时去掉 `--check`。切换提交后重新计算目录，勿覆盖旧草稿。

  ```powershell
  $base = git rev-parse --short=12 HEAD
  if ($LASTEXITCODE -ne 0) { throw '无法确定当前提交' }
  $runtime = Join-Path (Split-Path -Parent $PWD.Path) ".safecar-atlas-workbench-runtime-$base"
  py -3 -I -B -X utf8 scripts/start_local_workbench.py --runtime-dir "$runtime" --port 18787 --vite-port 15173 --check
  ```

### 2026-12-16 中保研得分率全量核查（待人工复核）

以上次 4 条为起点，补查其余 90 条（89 条不同，1 条数值相同），再按报告 ID 汇总。95 份中保研报告中，只有[卡罗拉 #844](https://www.ciasi.org.cn/products/show-844.html)不含该备注，未纳入本次比对。其余 94 个独立链接对应 92 台车，理想 L9 和 Model Y 各有两份不同年份的报告，均单独核对。

| 官网辅助安全表 | 报告数 | 目录值与官网不同 | 目录值还与哪个项目相同 |
| --- | ---: | ---: | --- |
| 满分 114 分 | 49 | 49 | 行人保护 |
| 满分 83 分 | 45 | 44 | 低速主动安全 |

唯一数值相同的是[问界 M8 #1008](https://www.ciasi.org.cn/products/show-1008.html)，辅助安全和低速主动安全均为 100%，无法仅凭数值判断来源。93 条差异中 89 条目录值偏低、4 条偏高。以下 6 台的目录状态为 `community-verified`，其余 87 条差异涉及 85 台待核验车型。不得据此继承、修改或撤销核验状态。

| 优先人工复核的车型及官网报告 | 目录备注 | 官网辅助安全总分 | 官网得分率 |
| --- | ---: | ---: | ---: |
| [本田思域 #743](https://www.ciasi.org.cn/products/show-743.html) | 86% | 108.93 / 114 | 95.6% |
| [日产轩逸 #755](https://www.ciasi.org.cn/products/show-755.html) | 82% | 98.13 / 114 | 86.1% |
| [大众朗逸 Pro #1015](https://www.ciasi.org.cn/products/show-1015.html) | 62.80% | 79.61 / 83 | 95.9% |
| [大众朗逸新锐 #757](https://www.ciasi.org.cn/products/show-757.html) | 76% | 87.61 / 114 | 76.9% |
| [现代伊兰特 #746](https://www.ciasi.org.cn/products/show-746.html) | 61% | 78.26 / 114 | 68.6% |
| [本田型格 #730](https://www.ciasi.org.cn/products/show-730.html) | 83% | 104.50 / 114 | 91.7% |

- 按目录中的中保研直链与公告型号匹配页面，在同时包含车对车自动紧急制动、车道辅助和整车前照灯的唯一表格内读取总分和明示得分率。行人保护与低速主动安全单独取值。型号匹配不能证明每个配置均参加该项目。[蔚来 ET5 #753](https://www.ciasi.org.cn/products/show-753.html)行人总分格多一个百分号，已单独核对得分率行。逐条对照结果、链接和网页摘要保存在仓外 `assist-rate-review.json`，仅供复核。
- **规程年份另行核对。** 45 份满分 83 分的报告中，22 份官网与目录都标 2023 年。其余 23 份 2025–2026 年报告页标 2024 年，目录写「2023版规程」。须核实修订年份与版本关系，未将标签不同认定为规程错误。
- **旧规则能复现全部目录数值。** 提交 `f9bee5d` 中的旧脚本从整页「辅助安全」跨区匹配后续得分率。在本次取得的 HTML 上，按旧正则重放 94/94 均复现目录数值。两轮官网辅助安全总分、满分与得分率一致。缺少原始采集日志，无法证明当时每条备注的生成过程。`4ca8c7a` 后改为分块核对，未回写历史备注。现行 `parse_detail_page` 对此次 94 页的 `assist_rate` 均返回空值，不能用空值推断旧备注正确。
- **本地 Edge 复现全部备注。** 在 1440×900 和 390×844 两种视口各逐份核对了 94 条详情备注和对应送测版本，含两台多报告车型的历史标签页。C16 的“偏一般”在两种视口均可见。卡片、排序及 PK 使用主项评级，本次未复核所有评级。中保研同步测试 40 项及前端筛选、碰撞展示与安全视图测试 34 项通过。未验证生产站。
- **现行规则阻断报告修改。** 在内存中模拟仅修订 93 条报告备注及 C16 的关联提示，触发 93 个 `REPORT_CHANGED` 阻断、1 个 `BULK_SAFETY` 阻断及 1 个 `SAFETY` 提醒。[审批策略](../scripts/approval_policy.json)明确禁止审批 `REPORT_CHANGED`。负责人须先明确受保护报告纠错流程。未改动数据、图片、策略或核验状态，未生成可入库候选。

### 2026-12-15 中保研得分率首批对照（已纳入上方汇总）

首批三台车的 C-IASI 报告 `details.additionalNotes` 与官网辅助安全得分率不同，均与其他项目同值。按同一文案查到零跑 C16 的购车提示，追加核对该车。下列数字取自各报告的对应项目和辅助安全总分表，百分比照录官网。四车均为 `unverified`。

| 车型与中保研原文 | 目录备注现值 | 该数值对应项目 | 官网车辆辅助安全总分及得分率 |
| --- | --- | --- | --- |
| [理想 L6](https://www.ciasi.org.cn/products/show-974.html) · `li-auto-l6-2024` | 89.01% | 低速主动安全 | 79.62 / 83，95.9% |
| [迈腾](https://www.ciasi.org.cn/products/show-978.html) · `vw-magotan-2024` | 74.31% | 低速主动安全 | 70.67 / 83，85.1% |
| [海豹](https://www.ciasi.org.cn/products/show-735.html) · `byd-seal-2023` | 74% | 行人保护 | 104.13 / 114，91.3% |
| [零跑 C16](https://www.ciasi.org.cn/products/show-906.html) · `leapmotor-c16-2024` | 30.5% | 低速主动安全 | 74.36 / 83，89.5% |

- 本地 Edge 按 `?car=<id>` 打开详情，在 1440×900 和 390×844 均复现四条备注。C16 的 `groupAdvice.pitfalls[0]` 还据此给出“偏一般”的判断，建议一并撤去该判断，保留版本差异提醒。C16 与迈腾现有的高配选测标记仍需对照原报告图例与配置列复核。未验证生产站。

**年款与配置仍需分别核验。** [理想 2024 年发布稿](https://ir.lixiang.com/news-releases/news-release-details/li-auto-inc-launches-li-l6-five-seat-premium-family-suv/)列出 Pro、Max 和标配 9 气囊，[中保研报告第 2 页](https://www.ciasi.org.cn/uploads/push/124e69b9e3d0462fb5d2be9099f64e9c.pdf#page=2)列出两款的气囊配置。上述资料不足以确认前后排安全带预紧形式与 DLT。首批三台的 C-NCAP 送测版本及综合得分率与目录相符，分别为[理想 L6 Max](https://www.c-ncap.org.cn/evaluation/809e56babe9edfc126ad0a6ad2f87bef)、[迈腾 380TSI 尊贵版大迈包](https://www.c-ncap.org.cn/evaluation/04717c8fd3761a7dbdca86d1d98cd4cd)和[海豹 2022 款长续航后驱版](https://www.c-ncap.org.cn/evaluation/a4d7cff55fd7ed97796ba4e911507666)。海豹须区分 2022 与 2023 款，欧规成绩不能证明国产配置。

### 后续待办（Next Steps / Roadmap）

#### A. 近期可立即实操项（Ready Now）

1. **优先复核 6 台已核验车型与 C16 的购车提示。** 保留报告 ID、原始链接、年款、配置列与各项目得分证据，明确纠错流程后再另行授权独立**纯数据 PR**。真实工作台试跑仍限有原件依据的低风险基础资料，由贡献者起草、上传证据、提交审核，再由维护者复核导出。
2. **阶段 09 仍待远端与生产站验收。** 核对远端最新 `main` 提交及其 `main push` CI 状态、EdgeOne 生产站（<https://www.safecar.dpdns.org/>）最新部署提交，完成桌面端 `1440×900` / 移动端 `390×844` 回归目检，并复核 GitHub `main` Ruleset 完整保护配置。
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

> **以下为历史快照。** 自 W5 页首起保留原文。下文的“当前状态”、待办、授权及验收结果仅对应记录当时的版本。接手请以页首的基线和验收记录为准。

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
