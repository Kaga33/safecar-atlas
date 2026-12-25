# SafeCar Atlas 当前交接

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
- [专项权限](development/approvals.md#当前登记与适用范围)及[整车核验](development/approvals.md#整车核验与单车签发)各限原用途。历史签名不可复用。通用审批与正式版本签发仍关闭，`data-rollback` 冻结。此次未获授权变更车型、发布团队服务、迁移数据库或更改权限。
