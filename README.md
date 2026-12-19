# 车安图鉴（safecar-atlas）

面向汽车安全交流群的纯静态车型碰撞测试查分、硬件规格拆解、群内共识避坑与多车横向 PK 工具。

- **在线访问**：https://www.safecar.dpdns.org

## 核心能力

- **去主观打分与核验闸门**：用「群内共识徽章」（安全标杆 / 稳妥推荐 / 慎选低配 / 避坑预警 / 待核验）与客观硬核标签替代主观打分；默认仅展示**群友/人工已核验车型**，未核验底表车型标中性灰「待核验」并折叠进底部加载区（搜索命中时可一键展开）。
- **收录范围**以国内新车选购为准。已确认国内停售的车型退出公开目录。待核验车型至少保留一份中保研、中汽测评、IIHS 或 Euro NCAP 报告才展示。已核验且暂无实测的车型保留硬件资料。列表按每页 24 台加载。
- **查送测配置**时，打开「按版本查找」里的「送测配置」。可以搜车型、送测型号或具体配置名，再筛选机构与报告发布年份。「查看报告详情」会选中原车的对应报告。登记年款请在「车系与版本」里查。
- **默认推荐序**先按核验与共创情况分层。同层依次考虑置顶权重、证据层级、避坑预警、主成绩、群内共识和最近核验日期。推荐序不代表跨机构安全排名。
- **来源印记与未测车型支持**：区分「权威实测」「同系配置推演」「群友共创 · 暂无实测」，未测车型自动切换为硬件参数聚焦态。
- **多机构切换与海外差异警示**：支持 `C-IASI`、`C-NCAP`、`IIHS`、`Euro-NCAP` 多机构报告 Tab 切换；`IIHS` / `Euro-NCAP` 自动叠加海外版国产差异警示。
- **约束安全带独立模块与证据图预览**：详情抽屉与多车 PK 矩阵严格按「前排 / 后排」分开对比约束类型与 `DLT` 动态锁舌；详情抽屉支持展示群友实拍/白车身证据图（点击全屏 Lightbox 放大）与按人分项的贡献者署名。
- **实车图正片叠底与工程蓝图兜底**：`public/images/cars/` 白底左前 45° 官图自动融入冷灰工程方格底纹，缺图时降级为正交车身蓝图线稿。
- **快捷纠错闭环**：详情抽屉提供「本车纠错 / 补录（自动带ID）」入口；后台原始 CSV 与附件 ZIP 可通过 `scripts/import_survey_csv.py` 逐条校验配对，仅生成只读待审核清单与人工确认清理清单，绝不自动删除原始文件。

## 项目规范文档

- 跨模型协作总规则：[AGENTS.md](./AGENTS.md)
- 阶段交接、基线与后续待办：[docs/HANDOFF.md](./docs/HANDOFF.md)
- 代码架构与日常录入指南：[DEVELOPMENT.md](./DEVELOPMENT.md)
- 视觉与组件规范：[DESIGN.md](./DESIGN.md)

## 本地开发与构建

以下示例适用于 Windows PowerShell。在其他系统使用对应的 `npm` 和 Python 3 命令。

```powershell
npm.cmd install
npm.cmd run dev       # 本地预览
py -3 -I -B -X utf8 scripts/validate_cars.py  # 四组数据与核验检查
npm.cmd run typecheck # TypeScript 严格类型检查
npm.cmd test          # 前端与工作台 Vitest 单元测试
npm.cmd run build     # 生成 dist/ 纯静态产物
```

**本机编辑与人工审核工作台**仅使用回环地址 `127.0.0.1`，运行库位于仓外。默认主站构建关闭工作台。

```powershell
py -3 -I -B -X utf8 scripts/start_local_workbench.py --check  # 只读预检
py -3 -I -B -X utf8 scripts/start_local_workbench.py          # 启动回环后端和前端，生成一次性令牌
```

如果更新后提示旧运行库绑定了其他提交，先保留旧目录。要处理当前提交的新稿件，改用下面两条命令。相同提交再次启动会打开同一个独立工作区。切换提交后，旧稿件仍留在原目录里，需要回到对应基线和原目录另行处理。

```powershell
py -3 -I -B -X utf8 scripts/start_local_workbench.py --per-commit --check
py -3 -I -B -X utf8 scripts/start_local_workbench.py --per-commit --open-browser
```

**本机怎么编辑**。启动后保留命令行窗口。在浏览器选「本机贡献者」，只复制窗口里 `>>>` 和 `<<<` 之间的一次性令牌登录。「本机维护者」负责审核。未自动打开时，等前端就绪后访问 [本机工作台](http://127.0.0.1:5173/workbench)。用完在启动窗口按 `Ctrl+C`。本机稿件不会自动同步到团队或官网。

**团队工作台**使用独立的 Workers、D1 和 Auth0。编辑从站长提供的正式入口登录，保存草稿后提交审核。站长在「待审核」核对申请，在「成员管理」开通编辑或修改团队署名。采纳建议和修改署名均不会更改主站。合成试用环境单独保留，默认主站构建不包含工作台。详见[团队工作台的构建与运维](./DEVELOPMENT.md#720-团队工作台的构建与运维)。

**从哪里开始复核**。团队编辑或本机贡献者点蓝色「优先复核」，选车前就能看到每台要核对的问题。也可以在普通车型修订里搜索带这个标记的车。它们的基础项已填，仍属待核验。先确认国内年款、具体配置和来源，分清最低配与送测车。只修订有依据的内容，把依据写进摘要，保存后再送审。站长可展开同名清单查看要点，在「待审核」处理申请。采纳不会改变官网核验状态。

**团队入口打不开时**，Windows 成员可用站长私下提供的[直连包](./DEVELOPMENT.md#团队工作台的-windows-直连包)。解压后双击 `Start.cmd`。若仍超时，关闭专用窗口后再试 `Backup.cmd`。窗口内所有标签页均直接联网，只用于团队工作，结束后退出账号并关闭窗口。遇到证书警告或不熟悉的登录地址请停止。手机继续使用原链接。

**采纳后的交接**。站长打开「已采纳」，核对建议字段后点「下载复核单」。在本机工作台选择「团队复核单」，向站长核对文件摘要、车型、每项建议及来源。复核单只供私下交接，不要提交到仓库。

- 普通修订先对照前后值，再点「载入未保存草稿」。手动保存、送审，由另一人复核后导出到仓外。
- 国内版本只带入代际、年款、动力、配置和公开来源。首次登记请确认车系归属，追加版本先选申请类型。点「载入未保存版本申请」，补齐车系名称及依据说明，预览后手动保存、送审。本机核准不会改变官网。已有版本补充依据请走纠错入口。
- 安全配置、新车、碰撞线索等专项资料按申请详情中的提示处理。原车核验状态和碰撞结论不能沿用到其他版本。

**导出后怎么核对**。本机账号可以分开操作，实际编辑和审核人员仍须另行确认。遇到「重新读取导出状态」先点它核对原单。若已导出、仅列表刷新失败，无需重复导出。将显示的车型编号、审核基线和文件摘要与仓外包中的 `MANUAL_PR_SUMMARY.json` 及实际 `cars.json` 核对。普通候选资料需另行审核发布，保留摘要在仓外，禁止整目录复制。演练包不得合入正式资料。

网络较慢时，首页一出现就可以点「使用团队账号登录」。已显示「正在加载工作台」时请等候。若资源加载失败，恢复网络后点「重新加载」。如果在保存或提交时断网，请先核对进度，确认服务器收到的内容后再操作。

接手前先用 `git worktree list` 确认工作树，再阅读对应的[交接记录](./docs/HANDOFF.md)。版本查询、申请和线索的本地验证范围见[开发文档第 7.7 节](./DEVELOPMENT.md)。

## 日常维护与数据录入

- 开始维护前阅读 [协作规则](AGENTS.md)、[当前交接](docs/HANDOFF.md) 和 [数据保护流程](DEVELOPMENT.md#7-阶段-0-数据保护)。
- 三个机构采集脚本及抓图脚本默认仅预览。显式使用 `--candidate-dir` 可导出到仓库外的全新目录，所有候选需人工核对。
- 在仓库根目录执行 `py -3 -I -B -X utf8 scripts/catalog_guard.py compare HEAD` 检查未提交变化。已提交的分支使用可信基础提交代替 HEAD。高风险变更默认拒绝。
- **问卷纠错解析与只读清理清单**：将腾讯问卷原始导出 CSV 与附件 ZIP 放入默认仓外收件目录 `../.safecar-atlas-survey-inbox/`（脚本显式拒绝仓内路径，亦可用 `--inbox-dir` 指定其他仓外目录），先运行 `py -3 -I -B -X utf8 scripts/import_survey_csv.py "../.safecar-atlas-survey-inbox/<file>.csv"` 生成逐条待审核清单；人工审核入库后再执行 `py -3 -I -B -X utf8 scripts/import_survey_csv.py "../.safecar-atlas-survey-inbox/<file>.csv" --mark-processed --cleanup` 标记已处理编号并仅输出只读「待人工确认清理清单」，脚本绝不自动删除原始文件。
- **实车白底官图**：将左前 45° **纯白底（`#FFFFFF`）**图片放入 `public/images/cars/` 并在 JSON 中填写 `imageUrl`（如 `"/images/cars/li-auto-l6-2024.webp"`），严禁直接入库带实景背景的实拍图（需先抠图铺纯白底并去水印），填 `null` 或加载失败时自动降级为工程蓝图；也可按[开发文档](./DEVELOPMENT.md)中的命令约定使用 `scripts/fetch_car_images.py` 从有驾（备用汽车之家 / Bing）抓取并转为白底 WebP（支持 `--id` 定向重抓、`--source` 选源、`--limit N`、`--delay-min`/`--delay-max` 与 `--force`）。
- **提交/纠错表单外链**：统一在 [src/config/links.ts](./src/config/links.ts) 中修改 `SUBMISSION_FORM_URL`。

## 群内分享直达链接

- 单车详情直达：`?car=<车型id>`（例如 https://www.safecar.dpdns.org/?car=li-auto-l6-2024 ）
- 多车 PK 矩阵直达：`?compare=<id1>,<id2>,<id3>`（例如 https://www.safecar.dpdns.org/?compare=li-auto-l6-2024,volvo-xc60-2024,leapmotor-c16-2024 ）
- 详情抽屉与 PK 弹窗底栏均提供一键复制分享链接按钮。

## 静态部署

- **EdgeOne Pages（当前生产环境）**：已关联 GitHub `main` 分支自动构建发布（国际站 Global 免备案区），绑定域名 https://www.safecar.dpdns.org ；已内置 [edgeone.json](./edgeone.json) 构建、SPA 回退与缓存配置，每次推送 `main` 自动更新上线。
- **Cloudflare Pages**：构建命令 `npm run build`，输出目录 `dist`（已内置 `public/_headers` 缓存策略）。
- **Vercel**：直接导入仓库即可自动识别 Vite，已内置 `vercel.json` 路由与缓存配置。

## 开源协议

本项目基于 [GNU AGPL-3.0](./LICENSE) 协议开源。
