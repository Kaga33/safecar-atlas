# SafeCar Atlas 当前交接

## 2027-01-01 主站购车阅读体验发布准备

**前两阶段主站界面已获发布授权，本节记录送审时的验证结果。** 工作分支 `codex/buyer-clarity-20261231`，基线为 [#174](https://github.com/Kaga33/safecar-atlas/pull/174) 的 `18eb74e`。本次仅包含主站界面及相关测试和文档。下方各阶段为当时记录。

- **[查询弹窗](development/versions.md)**　独立复核发现从「车系与版本」的卡片说明直接后退，已隐藏的弹窗仍可能挡住首页。已改为先关闭内层说明再关闭查询页，前进时保留查询页原搜索词。新增回归用例修复前失败、修复后通过。
- **本机验证**　两套类型检查、854 项前端及工作台测试、364 项脚本测试、192 项工作台后端测试、启用日期校验的官网构建通过。Chromium、Firefox、WebKit 各测 320、390、768、1440 像素的首页、筛选、详情、价格、对比和查询，另在 390、1440 像素核对配置、术语、价格和型号说明的后退、输入与前进，共 24 组。未测实体手机、微信或真实问卷。
- **范围与基线**　四组车型校验、目录保护、文档、白名单和差异检查通过。33 个文件的仓外补丁已在基线副本试用并逐文件比对。168 份车档、239 份报告、373 张图片未改，目录保护仅提示检出换行差异。主线车档与官网现行 6 个文件均匹配[原构建摘要](https://github.com/Kaga33/safecar-atlas/actions/runs/52977292329)，本机构建车型包与线上一致，保留原有体积提示。
- **仓外发布演练**　从 `18eb74e` 独立检出两份 LF 副本，用锁文件离线安装依赖。原版 7 项摘要均匹配上次主线构建。应用送审补丁后两套类型检查、854 项测试和启用日期校验的构建通过，目录保护零差异。两版各 228 个产物，224 个逐字节相同，变化限于首页、主页脚本、版本查询脚本及样式。三个浏览器各测 390 和 1440 像素，旧版生成的详情和三车对比链接在新版打开、刷新、移除及失效车型过滤均通过。剪贴板为模拟接口。快速切页时本机服务曾报连接中断，等可见图片解码后复测均通过且无中断。演练使用基线日期，发布后仍须按实际合入提交复核。
- **发布范围**　按[发布边界](development/protection.md#74-发布边界)经 PR 检查通过后手动合入，再核对主线与官网。第三、四阶段的车档和在售规则候选继续独立复核，未入库。#161、22 张图片许可和其他未结事项沿用下方记录。

## 2027-01-01 主站购车资料第四阶段

**7 台车、8 项独立候选，仅在仓外演练。** 以远端主线与本机分支 `codex/buyer-clarity-20261231` 的 `18eb74e` 为基线。保留前两阶段界面候选，本阶段仓内仅更新本交接并将 L90 送测价回归用例固定为历史样本。正式车档、在售规则、图片、工作台及核验状态均未修改，未提交、推送或上线。

- **数据候选**　A1 撤下 Model Y 后排无预紧和全系一致的判断，保留二排外侧手册线索，中座、限力及动态锁舌待核。A2 将 L9 原先按位置推算的两项气囊总数改为未知，备注解释手册将两个二排坐垫气囊计入 11 个。[价格](development/site.md)按原上市批次，B1 至 B5 覆盖理想 L9、乐道 L90、小米 YU7、乐道 L60、理想 i6。L9 和 i6 补充[分款](https://www1.hkexnews.hk/listedco/listconews/sehk/2026/0826/2026082600507_c.pdf#page=4)及[标配版](https://www1.hkexnews.hk/listedco/listconews/sehk/2025/1126/2025112600447_c.pdf#page=6)定价依据，金额不变。L90 按五版整车起价、YU7 按 2025 年首发三款、L60 按两种电池容量列示。租电和选装另列，不代表当前成交价。七项涉及六台待核验车，追加 11 条参考链接，保持报告、历史报价和署名。
- **在售规则独立候选**　A3 按[在售范围](development/site.md#51-公开目录和在售范围)只模拟排除 `xiaomi-su7-2024`。公开车 158 → 157，待核验 143 → 142，有报告车 148 → 147，公开送测记录 227 → 225。模拟首代旧链接退回列表，混合对比保留有效车。新选车不含旧 SU7，历史选车可见，归档仍保留原价、两条车主记录、两份报告及图片。未转给新一代。未修改可信工作台基线，未验证真实旧申请、真实回执或线上团队服务。
- **[单列人工复核](development/approvals.md)**　原档 L9 的 `crashTests[0].trimWarning` 称中保研用星号标记高配，本轮[车型页](https://www.ciasi.org.cn/products/show-1018.html)与[报告第 2、3 页](https://www.ciasi.org.cn/uploads/push/d6f3874989f74e201cb0c331f99362bc.pdf#page=2)未找到这句原文，不能断言历史上没有。单独模拟替换该注触发 `REPORT_CHANGED`，未放行或纳入六车候选。原报告提示仍在，需核旧依据并按原流程决定是否另行更正。
- **本机验收**　六车数据单项、分组及合并共 10 次目录比较通过，四组车型校验通过。原测试的三处固定计数遇 L9 数量变更失败，配套测试单列 L9、保留其他车的数量约束，新旧数据回归通过。主线副本加候选 824 项、前两阶段界面联调候选 855 项、本机界面原数据 853 项测试通过。两套类型检查、模拟官网构建、文档测试、白名单及差异检查通过。两份构建的车型包一致，仍提示包体积。三个浏览器各测 320、390、1440 像素下的卡片、价格、详情、旧链接、对比和送测查询。独立复核页另测四档宽度和桌面导出。未验证实体手机、微信或实车。
- **后续**　仓外留存逐项对照页、复核表、分项候选与独立差异。维护者按来源逐项决定是否采用。配套测试、在售规则与车型数据须分清代码、数据边界，后续在最新基线上重新核对，不直接复制候选入库。#161、前两阶段验收和其他未结事项仍按下文记录。

## 2027-01-01 主站购车资料第三阶段

**首批 10 台完成仓外证据整理，均保持待核验。** 沿用 `codex/buyer-clarity-20261231` 的 `18eb74e` 与前两阶段本机候选。远端主线本轮核对仍为该提交。本阶段仓内仅更新交接，未提交、推送、发布或写入工作台，未修改车档、价格、状态、公开 ID、历史报告或图片。

- **范围**　从 143 台公开待核验车型中，按新能源与 SUV 覆盖缺口、可核资料和版本疑点选 8 台 SUV、2 台纯电轿车，未按销量排名。仓外复核页和四份表格列出 21 条原档送测记录、69 条分车来源记录（67 个不同链接）、建议表述和下一份所需证据。按[车档证据规则](development/catalog.md)区分上市批次、送测版本、座位和地区，未对全部历史成绩重新评定。
- **优先复核**　Model Y 的后排无预紧说法与[旧版](https://www.tesla.cn/ownersmanual/2020_2024_modely/zh_cn/GUID-3319C55D-F148-4D9C-98A6-AD09BA7EED61.html)及[现行中文手册](https://www.tesla.cn/ownersmanual/modely/zh_cn/GUID-3319C55D-F148-4D9C-98A6-AD09BA7EED61.html)的二排外侧肩带预紧描述冲突，需联查摘要、购车提醒、座位和全系一致标签。理想 L9 的[2026 款手册](https://manuals.lixiang.com/zh-cn/X112026LIVIS/20261023112248/7cda4d103-001.html)列 11 个气囊，含[中保研位置表](https://www.ciasi.org.cn/uploads/push/d6f3874989f74e201cb0c331f99362bc.pdf#page=2)未单列的两个二排坐垫气囊，原档为 9 个，待逐版核对。[小米集团一季报第 6 页](https://www.hkexnews.hk/listedco/listconews/sehk/2026/0526/2026052600771_c.pdf#page=6)明确第一代 SU7 停售，需复核在售展示范围，保留历史档案，不将第一代标准版及 Max 的成绩转给新一代。
- **分款价格与座位**　仅列送测价的理想 L9、乐道 L90、小米 YU7、乐道 L60、理想 i6 共整理 13 项当年分款价格。整车、租电及选装分列，L60 双电机选装和 i6 其他配置的价格上限未核实。另核理想 L6、银河 E5、启境 GT7 纯电的适用范围。未将样车四个位置推及中座、第三排或全系。理想上市稿经网页检索核读，脚本直连受限。银河 E5 旧资料部分依赖留存原厂快照，乐道 L60 部分配图本轮未能打开。
- **验收与后续**　四组车型校验、目录保护、4 项文档测试、备份白名单和 `git diff --check` 通过，仅有检出换行提示。168 份车档、239 份报告、373 张图片均未改变。复核页在 Chromium、Firefox、WebKit 各测 320、390、768、1440 像素下的查询、筛选、展开与出处跳转，桌面下载与四份表格逐字节比对。未做实车核验、实体手机或微信测试。本批仓外候选及遗留风险见第四阶段，仍沿用[人工复核](development/approvals.md)与[隔离要求](development/protection.md)。前两阶段仍待验收，#161 及既有未结事项仍按下方记录。

## 2027-01-01 主站购车阅读体验第二阶段

**本机验收通过，未提交、推送或上线。** 沿用 `codex/buyer-clarity-20261231` 和 [#174](https://github.com/Kaga33/safecar-atlas/pull/174) 的 `18eb74e`，包含第一阶段候选。远端主线经 GitHub 接口核对仍为该提交。工作台预览、正式版本签发与数据发布权限不变。

- **[查送测记录](development/versions.md)**　新入口先开「送测配置」，只带入首页搜索词。「碰撞测试」可查 148 台车的 227 条记录，明确的机构词会选中对应机构。两个页签分别保留输入，空结果可带词改查或查看全部送测记录。车系页首次打开才渲染原车卡，首张车图主动加载，延迟时提示加载中，失败时显示通用轮廓。
- **[核验说明和价格](development/site.md)**　结果旁和页脚共用关于图鉴、人工核验范围、资料出处与问卷入口。158 台公开车中 119 台只收录送测车指导价，其中 47 台有多份报告。只按价格原注认定机构，送测价与全系指导价分开，切换报告不重绑价格。车友报价线索就近列日期。保留预算、排序及对比判优规则。
- **验证**　两套类型检查、853 项前端及工作台测试、四组车型校验、官网构建、文档及差异检查通过。目录保护通过，仅提示 Windows 检出换行差异，168 份车档、239 份报告和 373 张图片无改动。构建保留车型数据包体积提示。Chromium、Firefox、WebKit 各测 320、390、768、1440 像素下的查询、核验说明、价格、筛选、详情和对比。另测 6 组首页延迟、查询脚本重试、XC60 车图延迟与断图回退。WebKit 桌面复测一度在车系页关闭完成前输入，改为等待弹窗关闭与焦点恢复后复测通过。仓外保存两阶段同宽截图和离线对照页，未测试实体手机、微信或提交问卷。
- **后续**　前两阶段仍待站长验收。热门新能源与 SUV 的分项证据整理见上方第三阶段，独立版本、价格入库及整车核验尚未进行。

## 2026-12-31 主站购车阅读体验第一阶段

**本机候选，未提交、推送或上线。** 从 [#174](https://github.com/Kaga33/safecar-atlas/pull/174) 的 `18eb74e` 新建 `codex/buyer-clarity-20261231`，同步保留下方上一工作树的上线验收记录。车型、图片、核验状态及工作台业务均未改动。

- **[主站阅读](development/site.md)**　首屏说明用途，分开显示有报告与已核验的车型数。当前公开 158 台，148 台有报告，15 台已核验。纯电 SUV 命中 35 台，均有报告且均待核验。卡片先列可读款名，可查原始型号。单独说明低速耐撞与维修，明确「核心三项」及「配置一致」范围。区分一般提示与已核验的气囊数量差异，未知项不推断为缺配。
- **交互**　收起重复计数，调整窄屏加载按钮和分组文案。版本查询锁定背景，仅列表纵向滚动。保留原入口和默认页签。未复现 XC60 缺图，158 台公开车的示意图均可加载。
- **本机验收**　两套类型检查、831 项前端测试、四组车型校验、官网构建、文档及差异检查通过。Chromium、Firefox、WebKit 各测 320、390、768、1440 像素四档，覆盖首页、筛选、术语、详情、对比和版本查询。改前线上与改后本机的截图对照页存于仓外。保留车型数据包体积提示，未测实体手机和微信。
- **范围**　版本查询默认页与搜索衔接、核验说明和价格展示已在上方第二阶段跟进。

## 2026-12-31 原编辑确认、资料图来源与分项署名

**官网与团队工作台已上线。** [#174](https://github.com/Kaga33/safecar-atlas/pull/174) 手动合入 `18eb74e`。[分支检查](https://github.com/Kaga33/safecar-atlas/actions/runs/52976658675)与[主线检查](https://github.com/Kaga33/safecar-atlas/actions/runs/52977292329)通过，两次 7 项构建与源码摘要均匹配。 从 [#173 合入的 6121a0c](https://github.com/Kaga33/safecar-atlas/commit/6121a0cebef7e979315d0993237db0b5696360dd) 新建 `codex/editor-first-20261231`。已补入前一工作树的 GT7 展示验收记录。[#170](https://github.com/Kaga33/safecar-atlas/pull/170) 及此前四组整改已合入，原审计工作树仍保留旧改动，不重复送审。

- **[工作台](development/team.md#原编辑定向确认)**　撤下固定优先复核清单，车档及核验状态保留。站长采纳后，同稿内关于后排侧气囊或标配 AEB 的两类明确冲突可分别自动提示。其他具体疑点由站长从原稿发问或转达 AI 意见。未接入外部模型，不自动追问旧稿。原编辑可直接保留意见结案、补依据、提修订、说明或稍后确认。站长和原编辑以外的人看不到对话。确认记录不改原稿、官网、审核状态或回执。
- **[图片与署名](development/team.md#团队图片与发布回执)**　新增图按五类来源选择，同稿可沿用上一张来源说明，逐张核用途、隐私和授权。授权未明或内部资料不能申请展示。回复中的核对图只供私下核查。官网详情按公开项目列署名，分开列图片来源、测试机构。纠错和版权联系沿用腾讯问卷，复制失败可手动选取。没有补造历史署名或修改原问卷。
- **旧稿和 [#161](https://github.com/Kaga33/safecar-atlas/pull/161)**　五稿的 22 张图片均与原清单一致。5 张对应到公开图，7 张仅有网络来源线索，10 张类别待定。现有材料均不足以确认本站展示许可。核对表与私信草稿在仓外，未发送或公开。第十四代轩逸和第十一代思域优先保留原编辑的样车观察，先核原稿贡献人和具体年款、版本、座位，再考虑更正。#161 暂停，未修改远端 `264fdae` 或放行。基于 `f6f104e` 的 33 项数据候选和检索代码仍分开保留，均未纳入本组。G90 动力仍待核实。
- **本机验证**　两套类型检查通过。822 项前端及团队测试、364 项脚本测试、192 项本机后端测试共 1,378 项通过，零跳过。四组车型校验、目录保护、差异检查、文档索引和白名单通过。官网、本机工作台、团队页面和 Worker、手机入口均已构建，EdgeOne 配置通过。保留包体积提示。与基线相比，168 份车档、239 份报告、373 张图片均无改动。
- **隔离演练**　Chromium、Firefox、WebKit 共 7 组工作台流程、6 组资料图测试、12 组官网检查通过。合成身份验证私信隔离、暂缓后回复、核对图、回执不明只读核对及站长处理。八条修订未改，资料图库、发布队列与暂存均未新增。未用真实账号、实体手机、微信或真实问卷提交。
- **官网与构建**　生产部署对应 `18eb74e`。合入工作树复建的官网 228 个、本机工作台 229 个、团队包 13 个、手机入口 4 个文件均与分支验收包一致。官网 228 个文件与 6 个页面地址逐字节核对，6 次条件请求返回 304。三种浏览器四档宽度共 12 组线上署名、纠错与页尾入口检查通过，问卷跳转在浏览器中拦截，未提交问卷。
- **生产库**　沿用 `cac17ba` 的 165 车协作目录。旧加密副本的 441 条记录全部保留，另有 9 条修订。相对第 24 版交接新增两份由编辑本人保存的草稿，含一份送审后撤回。迁移前完成仓外加密备份、独立全量提取与隔离恢复，未导出会话或暂存。上传前恢复标记曾前移，停止后完整复读，450 条持久记录与备份逐字节一致。未确定标记变化原因。第 24 版继续承接流量期间仅应用 `0005_confirmations.sql`，增加私有表和索引，未重放旧迁移。首次迁移后标记检查未通过，未重跑迁移，只读复核确认新标记稳定。迁移后旧表 450 条记录与备份一致。切换验收时 3 份草稿、8 份已采纳、0 冻结、0 暂存，稿件和问卷回执分别 8 和 7 份，确认表为空。
- **迁移登记**　应用结构与前五份 SQL 的 20 个表和索引完全相符。生产 `d1_migrations` 历史仅登记第一份，此次只新增第五份。后续先按实际结构核对，不能依据登记缺口批量重跑第二到第四份或补写旧记录。新库按顺序应用全部五份，恢复须使用同一迁移集。
- **团队服务**　第 25 版承接全部流量，保留第 24 版回退包。10 个绑定、运行配置和资源路由一致。独立手机入口 4 个文件无变化，沿用原部署。切换初期原入口一度返回旧首页和一份脚本 404，手机浏览器首次检查超时。后续两轮两端各 5 个页面与资源完全匹配，三种浏览器均打开登录页，含确认列表的匿名接口返回 401，登录 303、回调、缓存与安全响应头通过。切换后只读查询曾遇网络错误，重新读取确认表仍为空，恢复标记与迁移后相同。手机入口三种浏览器均验证 401、错误测试 Cookie 419 和清除后恢复。未登录真人账号，未向编辑发送真实提醒，未变更成员、权限、正式车档或回执。真实编辑答复、实体手机和微信仍待实际使用验证。

## 2026-12-31 启境 GT7 纯电 Ultra 碰撞报告

**车档已上线，车型仍待核验。** 站长确认本站可注明来源刊登成绩。[#171](https://github.com/Kaga33/safecar-atlas/pull/171) 基于 `f6f104e`，手动合并为 `3ccb1ce`。新增 `aistaland-gt7-2026`，按 `official-tested`、`unverified`、`pending-review` 记录。数据 PR 未改核验记录、版本目录、图片或保护程序，未写回工作台。并行的 [#161](https://github.com/Kaga33/safecar-atlas/pull/161) 复核与官网检索候选仍在各自工作树，勿与本组混提。

- **报告**　[抽取通告](https://www.c-ncap.org.cn/news/2113464573095870465?columnId=74ba82d1e644a5a67f62683d297cb63a&type=notice)、[成绩详情](https://www.c-ncap.org.cn/evaluation/2138463991100354562)与[单页报告](https://www.c-ncap.org.cn/obs-proxy/cms/files/1157449752959266816.pdf)对应 2026 款 Ultra，型号 `AHC7000BEVW0A`。报告键 `C-NCAP:2138463991100354562` 保留字符串。[2024 年版规程第 120–121 页](https://www.c-ncap.org.cn/obs-proxy/cms/files/1025226181538004992.pdf#page=120)与报告星图对应五星+。综合 96.0%，乘员 98.91%，VRU 88.26%，主动 97.68%，电安全通过。[分项](https://www.c-ncap.org.cn/car-server/car/evaluateCarData/getById/2138463991100354562/cn)十项合计 110.765，另有主驾主动式安全带加 1.000，提醒罚 0.000，合计 111.765/113。MPDB 的 22.497 已扣相容性 1.112。单次限量采集只核本报告，未覆盖旧报告的提示保留。原件、97 个分项和逐版对照留在仓外。
- **配置边界**　按[启境七列配置表](https://www.aistalandauto.com/configure/gt7/)区分六款纯电与一款增程。实测车和舒享版纯电同价 23.99 万元，成绩只挂 Ultra。[实测配置图](https://www.c-ncap.org.cn/obs-proxy/cms/picture/1156745318776188928.jpg)前排两席和二排外侧有预紧限力，其他版本、后排中座、驱动形式与动态锁舌另核。二排胸部勾选与厂家 8 气囊清单未完全对应，后排独立侧气囊和辅助驾驶等级的旧布尔字段按未知展示。气帘窗缘覆盖、前后梁、分项用钢、逐车选装与软件版本未证实。顶配厂表 32.99 万元与[官网问答](https://www.aistalandauto.com/support/) 32.19 万元有出入。
- **本机验收**　四组校验、两套类型检查、796 项前端和 192 项后端测试、主站构建通过。保留数据包体积提示。目录护栏 `compare HEAD` 通过。167→168 车，238→239 份报告，272→281 条链接，已核验 15 车、372 张图片不变。公开构建 157→158 车，原有车档与 211 张构建图片不变。Chromium、Firefox、WebKit 分别在 1440、768、390、320 像素宽度核对搜索、送测配置、详情与对比，12 组通过。未验实体手机和微信。提交后目录一致性恢复，原 362 项脚本测试全部通过。
- **去重与发布边界**　已核对六个本机库、团队库历史修订与问卷及未关闭的 PR，未检出同车或同报告。团队库仅查询匹配数，未写入。按[规程第二章第 4.2 条](https://www.c-ncap.org.cn/obs-proxy/cms/files/1025226181538004992.pdf#page=17)注明中汽测评与原报告链接。仍须跟进上述配置差异。
- **车档上线验收**　[分支](https://github.com/Kaga33/safecar-atlas/actions/runs/52967833961)和[主线](https://github.com/Kaga33/safecar-atlas/actions/runs/52968554576)检查通过，均与 LF 检出构建的 7 项摘要匹配。[官网](https://www.safecar.dpdns.org/?car=aistaland-gt7-2026) 227 个文件和 6 个页面地址与合并构建相符。三种浏览器、四档宽度均通过。WebKit 本机两次在详情刚出现时按 Esc 未关闭，单独复查 24 次均正常，等弹窗获得焦点后本机和官网完整流程均通过。
- **插画文件**　按站长核准的多角度校对稿，仅新增 [GT7 纯电插画](../public/images/cars/aistaland-gt7-2026-illustration.webp)。参考实车与[有驾同款](https://www.yoojia.com/s-1008424)、[汽车之家 Ultra 图库](https://car.autohome.com.cn/pic/series-s77247/8424-1.html)对照前灯、轮辋、尾窗和侧面比例。白底无标 600×400，SHA-256 为 `af7180801603b38dfcd19be727e616f406ca886eb22b3b30e038c8d6bf3fb591`。插画仅供辨认，近似猎装车仍易混淆。原图与提示词留在仓外。[图片 PR #172](https://github.com/Kaga33/safecar-atlas/pull/172) 手动合并为 `7ac0079`，目录保护仅有一项新增，公开构建与 #171 相同。
- **插画展示**　按精确车档编号及文件摘要登记封面，标注「AI 生成示意图」。保留 `imageUrl` 空值和原 157 张插画检查，增加总数 158 张与 GT7 逐图检查，覆盖同名未登记版本与相近车型串图。本机 797 项前端和 362 项脚本测试、类型检查、构建通过。三种浏览器解码全部 158 张独立插画，复测四档宽度和六组桌面与手机图片加载失败降级。展示 [#173](https://github.com/Kaga33/safecar-atlas/pull/173) 手动合并为 `6121a0c`。[分支](https://github.com/Kaga33/safecar-atlas/actions/runs/52969965317)和[主线](https://github.com/Kaga33/safecar-atlas/actions/runs/52970624860)检查通过。官网 228 个文件、6 个页面地址均匹配，GT7 核准图与线上文件摘要一致。三种浏览器在线复测 12 组通过，6 组加载失败回退到通用轮廓。未测真机及微信。

## 2026-12-30 本机工作台和后端

本组基于 [#169 合入后的 e2c2301](https://github.com/Kaga33/safecar-atlas/commit/e2c23013e01b8fa36513d080709cc8909acf8229)。[启动与恢复](development/workbench.md)新增对本次启动进程的核对，健康摘要按固定提交缓存，列表按会话、基线和版本映射复用目录。审计读写共用锚点文件锁。

- **稿件和附件**　增删附件复核租约，改稿后撤下过时校验结果，保留审核意见、审计与回执。删除最后一张上传图后，原车缺省图片字段时，旧稿的空数组不再单独妨碍改绑。原图和其他保护继续生效。改绑回执同步到编辑区。切换版本申请后，迟到的响应不能覆盖当前选择或输入。
- **本地验证**　Windows 通过 796 项前端、362 项脚本、192 项本机后端测试，共 1,350 项，零跳过。车型四组校验、两套类型检查、配置、文档及白名单通过。官网和本机构建交叉检查 144 次 GET 与 HEAD。三种浏览器复查公开查询、详情、对比、导航及错误页。官网 227 个文件、团队 12 个文件、手机入口 4 个文件均与 #169 相同，保留既有数据包体积提示。
- **验收边界**　合并后从干净工作树核对规则、提交和运行目录绑定。隔离库验证启动和重启，保留旧稿和真实运行库。原四组开发工作树保留历史改动，不直接用于送审或导出。正式版本签发和 03-C 仍关闭，`data-rollback` 仍冻结。

## 2026-12-30 团队工作台程序

本组基于 [#168 合入后的 75ec14b](https://github.com/Kaga33/safecar-atlas/commit/75ec14bcd210c46339e11e27a9ff10d43aff9d07)。[团队工作台](development/team.md)继续使用 `cac17ba` 的 165 款协作目录和原库。保持登录、成员代际、权限和四份迁移不变。

- **审核与发布**　保留旧欧规建议的查看和退回路径。修订、采纳和导出按当前规则校验。官网未更新与暂时无法核对分开提示，支持手动重查。会话异常提供恢复说明。
- **图片上传**　仅列本人可编辑稿的未完成上传。续传前重新确认预览，过期缺段可手动释放。Miniflare 用合成账号、四份迁移和构建后的 Worker 验证旧客户端、越权、撤权及断点续传。368,593 字节的测试图分 16 段完成，最终 1 张成图、0 段暂存、1 个原稿修订。三种浏览器各测 390 和 1440 像素，覆盖取消、单项释放、超时重查及焦点恢复。
- **本地验证**　788 项前端、361 项脚本和 176 项本机后端测试通过。主站 227 个构建文件与 #168 相同。本机工作台、团队页面、Worker 和独立手机入口构建通过。
- **手动合并**　[#169](https://github.com/Kaga33/safecar-atlas/pull/169) 的[分支检查](https://github.com/Kaga33/safecar-atlas/actions/runs/52724409673)和[主线检查](https://github.com/Kaga33/safecar-atlas/actions/runs/52725196898)通过。合并提交 `e2c2301` 两次各 7 项摘要匹配，官网 227 个文件、团队包 12 个文件、手机入口 4 个文件与候选一致。官网首页、404 页、5 份资源及缺失地址复查通过。
- **团队服务**　第 24 版承接全部流量。第 23 版回退包仍在。新旧 10 个绑定、数据库、运行配置及资产路由一致。独立手机项目预览三条路由均按预期返回 503，函数编译通过后部署同一包。两端各 5 个文件与构建一致，未登录查询会话、成员和采纳列表均为 401，登录 303 与精确回调、缓存和安全响应头通过。手机入口在 Chromium、Firefox 和 WebKit 均验证未登录 401、异常测试 Cookie 419 与恢复提示、清除后回到 401。未登录真实账号，未测实体手机及微信。
- **原库核对**　只读确认四份迁移对应的表及索引。现有加密备份可核对，时间早于之后的稿件变动。Worker 上传前、候选上传后及切换后恢复标记一致。更早的预检和稍后的手机入口验收中，标记有变化，原因未确定。各次业务汇总一致，抽查 9 个历史时间点均指向同一恢复点，已回传的平台统计未见写入。当前目录 1 份草稿、8 份已采纳、0 份冻结稿、0 段待续传，稿件及问卷回执分别为 8 和 7 份。未做生产备份、恢复、迁移、权限调整或稿件写入。

## 2026-12-30 目录规则、只读采集和 CI

本组基于 [#167 合入后的 87d1bd2](https://github.com/Kaga33/safecar-atlas/commit/87d1bd273267d6d07b1f77666e7d3da97b129989)。沿用官网两次补修，团队工作台和本机后端分开提交。

- [高风险复核](development/approvals.md)按来源分支的服务器活动时间检查最新提交。活动缺失、时间无法区分、来源改动或仍有未解决的修改请求时阻断。用历史只读记录和模拟场景验证，未操作真实标签或权限。
- [目录和采集](development/catalog.md)统一车档编号、电池结构和图片路径校验。海外观察年份与正式收录分开。IIHS 奖项排除相邻车型、截短的车型名、次级标题及图标查询参数。抓图限制来源、跳转、体积与解码规模。未采集新资料。
- **本地验证**　757 项前端、360 项脚本和 176 项本机后端测试通过。车型四组校验、类型、公开构建、文档和备份白名单通过。目录护栏零差异，157 款公开车的数据包与 #167 相同。未改车档、图片或核验状态。
- **合并和官网验收**　[#168](https://github.com/Kaga33/safecar-atlas/pull/168) 的[分支检查](https://github.com/Kaga33/safecar-atlas/actions/runs/52722266490)和[主线检查](https://github.com/Kaga33/safecar-atlas/actions/runs/52723016004)通过，手动合并为 `75ec14b`。两次各 7 项摘要一致。官网 226 个文件和 6 个页面地址逐字节一致，157 张插画可解码。5 个资源均可条件请求返回 304，缺失资源复查通过。G90 保留 `IDENTITY` 阻断。正式版本签发和 03-C 仍关闭，`data-rollback` 仍冻结。

## 2026-12-30 官网组已合并部署，生产回查通过

从 `9bfda93` 依次手动合并 [#165 官网组](https://github.com/Kaga33/safecar-atlas/pull/165)、[#166 缺失资源 404](https://github.com/Kaga33/safecar-atlas/pull/166) 和 [#167 资源复用前验证](https://github.com/Kaga33/safecar-atlas/pull/167)。主线依次为 `3b80e60`、`56b38df` 和 [87d1bd2](https://github.com/Kaga33/safecar-atlas/commit/87d1bd273267d6d07b1f77666e7d3da97b129989)。三个 PR 及对应主线检查均通过，未开启自动合并。EdgeOne 跟随 `main` 构建。正式车档、图片、CI 和工作台后端未改。

- **最终验收**　Windows 本地 756 项前端、341 项脚本和 176 项本机后端测试通过，零跳过。[主线检查](https://github.com/Kaga33/safecar-atlas/actions/runs/52719062773)仅跳过 Windows 目录联接用例，7 项摘要一致。[官网](https://www.safecar.dpdns.org/)的 226 个公开文件和 6 个页面地址与合并构建逐字节匹配。157 张插画均能解码，摘要与车型编号匹配。查车、版本查询、详情、对比、键盘焦点、首屏输入和错误页返回通过三种浏览器复测。网站更新为 2026-12-30，车型资料为 2026-12-29。
- **错误响应与缓存**　#165 后未命中请求仍收到 200 和首页。#166 修复响应状态，部分缺失资源仍带一年缓存。#167 在 EdgeOne 为 `/assets/*` 设置 `public, max-age=0, must-revalidate`。当前访问节点 32 次新旧缺失地址 GET 和 HEAD 及 5 次携带旧首页 ETag 的请求均返回 404，有效期为零。缺失页面显示独立错误页，缺失脚本和样式返回空正文。5 个正常脚本及样式均可用 ETag 获得 304。已打开的 Chromium 会话仍可复用旧缓存，强制重新加载后采用新规则。
- **验证范围**　Firefox 的自动化接口读取部分压缩响应时失败。用浏览器原生请求核对正文摘要、显示与键盘返回，复测通过。未覆盖所有 CDN 节点、实体手机及微信。保留数据包大于 500 kB 的构建提示。G90 仍标「动力待核实」，正式纠错、[#161](https://github.com/Kaga33/safecar-atlas/pull/161) 和真实稿件回执继续独立处理。

## 2026-12-30 第 15 代轩逸与换代威兰达插画

**两张修正版均已核准并上线，官网已完成验收。** [发布前主线 da49431](https://github.com/Kaga33/safecar-atlas/commit/da49431ac5e3f4a523fa21980693ddd83d3d6c57) 的 157 款公开车中，155 张插画均可访问且文件摘要与清单相符。另两款此前显示通用轮廓。10 份非公开档案不在本次范围。

- **外观范围**　[第 15 代轩逸](https://www.safecar.dpdns.org/?car=nissan-sylphy-gen15-16)参照[东风日产 1.6L CVT 光翼前脸](https://www.dongfeng-nissan.com.cn/car/sylphy-15th)，[全新换代威兰达](https://www.safecar.dpdns.org/?car=toyota-wildlander-gen2-20)参照国内 2.0L 汽油 PRO 的[正面](https://www.autohome.com.cn/cars/imgs-5472-75769-1-5996/12620165.html)和[车侧](https://www.autohome.com.cn/cars/imgs-5472-75769-1-x/12763709.html)。按自绘结构草图分别制作。车灯、轮辋细节有简化，威兰达的无标小图易与荣放混淆。仅供辨认车型，不用于判断具体配置。参考图、原件及提示词保存在仓外。
- **图片**　[#163](https://github.com/Kaga33/safecar-atlas/pull/163) 的 `9b19012` 通过[分支检查](https://github.com/Kaga33/safecar-atlas/actions/runs/52633756744)后手动合并为 [069802b](https://github.com/Kaga33/safecar-atlas/commit/069802bca577435b89b8ec85a41a4fbe12992ae3)。[主线检查](https://github.com/Kaga33/safecar-atlas/actions/runs/52634365156)通过，仅新增两张 600×400 WebP。目录护栏只发现两张新增图片，733 项前端测试通过。合入后 224 个构建文件与基线逐个一致。
- **展示**　按[插画清单](../src/config/illustrations.ts)中的精确编号与 SHA-256 启用两张插画。增加新旧轩逸、威兰达与荣放的防串图测试。原车档、`imageUrl`、资料图、核验状态及既有插画均不变。加载失败仍显示通用轮廓。
- **本地验证**　车型校验、类型检查、734 项前端测试、文档测试、备份白名单和生产构建通过。157 款公开车各有一张独立插画，原有 209 个图片文件及车型数据包不变。Chromium、Firefox、WebKit 在 390 与 1440 像素宽度下复测检索、待核验区、按版本查找、详情、对比和插画加载失败降级。
- **合入与上线**　[#164](https://github.com/Kaga33/safecar-atlas/pull/164) 的 `5f71418` 通过[分支检查](https://github.com/Kaga33/safecar-atlas/actions/runs/52635135451)后手动合并为 [9bfda93](https://github.com/Kaga33/safecar-atlas/commit/9bfda931390291ab0d7f38e90b167c3249454c36)，[主线检查](https://github.com/Kaga33/safecar-atlas/actions/runs/52635700115)通过。相对发布前主线，目录护栏仅报告两张新增图片。网站更新日期为 2026-12-30，车型资料日期仍为 2026-12-29。
- **官网验收**　225 个文件和 6 个页面地址与合并后构建逐字节一致。157 张插画全部解码，车型编号及 SHA-256 与清单逐项一致。4 次条件请求返回 304，7 次携带旧 ETag 的请求均取回新版。Chromium、Firefox、WebKit 在 390 和 1440 像素宽度复测通过。Chromium 另测 320 像素宽度的首次访问、刷新、详情直达和双车对比。新旧轩逸、威兰达和荣放的 8 张官网卡片截图与发布前预览逐像素一致。未测真机和微信。

## 2026-12-29 后排预紧适用范围

**官网代码送审。** 基线为 [#160 的合并提交 6ec39de](https://github.com/Kaga33/safecar-atlas/commit/6ec39defc70465e8da380cec5782612a5ac70332)。只调整官网查询、提示与相应的比较逻辑，保留正式车档、标签、原注、图注和核验历史。

- **当前范围**　第 14 代轩逸后排按旧款暂标，思域的全系说法与图注范围冲突，型格参照同一张带星号的手册截图。三款的后排适用版本待核实，不列入肯定结果，仍可在资料不足列表查看。157 款可见车的后排预紧筛选由 22 款变为 19 款，星瑞扶摇版和卡罗拉 L 等保留。其他筛选标签及默认顺序不变。
- **检索**　独立查后排预紧不能借用前排机构、老款或否定句。完整原注仍可检索。卡片、详情与对比保留适用范围，资料冲突时标注原档说法。规则仅识别已核对的明确限制，改注或补证时需同步回归。不会由备注推定配备或缺失。
- **分开复核**　[#161](https://github.com/Kaga33/safecar-atlas/pull/161) 仍为两车数据专项，另核实手册范围、原档驱动与限力方式。型格未改车档，后续需查本车分版本依据。工作台、发布回执和附图均未变动。
- **本地验证**　车型校验、类型检查、733 项前端测试、341 项脚本测试、176 项工作台测试、文档检查、备份白名单和生产构建通过。目录护栏零差异。Chromium、Firefox 和 WebKit 在 1440 与 390 像素宽度实测检索、筛选、资料不足、待核验区、详情及对比。未测真机或微信。

## 2026-12-29 第 15 代轩逸、换代威兰达和卡罗拉 L 双擎

**文字已上线。** 对照 [#159 合入后的主线 f826fcb](https://github.com/Kaga33/safecar-atlas/commit/f826fcb069b5d0101c8dfde2467042c140f0f8e9)。本组只新增两款待核验车并补充一款既有待核验车。没有沿用旧款的报告、插图或核验状态。

- [第 15 代轩逸](https://www.dongfeng-nissan.com.cn/car/sylphy-15th/detail)限定国内 1.6L CVT 四款。把指导价和[上市时三款限时价](https://www.dongfeng-nissan.com.cn/about/news/brand/2026/02/20260224)分开。自动紧急制动、盲区预警和 L2 辅助驾驶仅见于旗舰版。
- [换代威兰达](https://www.gac-toyota.com.cn/specs/4)限定 2.0L 汽油五款。[手册第 31 页](https://ts-manual-sr.dms.gtmc.com.cn/srv/userManual/2025-12-25/78e71a7193d24c8a8fedc316b3072c42.pdf#page=31)说明预张紧器结构，不能单独确定各款实配。[第 199 页](https://ts-manual-sr.dms.gtmc.com.cn/srv/userManual/2025-12-25/78e71a7193d24c8a8fedc316b3072c42.pdf#page=199)说明 PCS 制动条件。气囊总数和气帘覆盖长度仍待查。
- [卡罗拉产品手册](https://operate-static.ftms.com.cn/operate/fae9230d-a028-42bc-9255-1c0340d570db.pdf)第 10、12 页与[原厂配置表](https://www.ftms.com.cn/next/car-type/car-detail/94)仅取 1.8L 双擎三款。前后排预紧限力式安全带未细分机构，后排标签与类型同步。后排中座和动态锁舌待核。
- **本地验证**　目录护栏 16 项差异通过。167 款档案、157 款可见、15 款已核验，238 份报告不变。车型校验、类型检查、726 项前端测试和生产构建通过。逐项核对构建中的公开车档和 209 个图片文件。桌面及手机宽度下检查检索、详情、对比和卡罗拉 L 的筛选范围。
- **发布验收**　[#160](https://github.com/Kaga33/safecar-atlas/pull/160) 的 [0198d00](https://github.com/Kaga33/safecar-atlas/commit/0198d007c78b54046773a026c90b860329317cc5) 通过[分支检查](https://github.com/Kaga33/safecar-atlas/actions/runs/52478617233)后手动合并至 [6ec39de](https://github.com/Kaga33/safecar-atlas/commit/6ec39defc70465e8da380cec5782612a5ac70332)，[主线检查](https://github.com/Kaga33/safecar-atlas/actions/runs/52479146731)通过。干净提交本机 341 项脚本测试、176 项工作台测试通过。官网 223 个文件与 6 个车型或对比地址的响应逐一匹配构建。Chromium、Firefox、WebKit 在 390 和 1440 像素宽度检索、详情及对比通过。未测真机和微信。
- **收录边界**　工作台独立采纳与官网收录分别核对。本次三款仅收录已核对的文字和依据，其余两款单独送审。五稿的 22 张图片均未确认展示许可，未加入公开目录。原件和逐图记录保留在仓外。未改工作台、审核记录、署名或回执。

## 2026-12-29 书页小车与黄书签阿鉴

**已上线。** 以 [cda7e46](https://github.com/Kaga33/safecar-atlas/commit/cda7e46f305028aa2859661e67babdf599f4747d) 为基线。[#158](https://github.com/Kaga33/safecar-atlas/pull/158) 的 `95ed8fd` 通过[检查](https://github.com/Kaga33/safecar-atlas/actions/runs/52475129209)后手动合并至 [b2015c3](https://github.com/Kaga33/safecar-atlas/commit/b2015c3eeb71c7ece8e034065af80d7b32142518)，[主线检查](https://github.com/Kaga33/safecar-atlas/actions/runs/52475832638)通过。按负责人选定的 D 和 04，将[书页小车](../src/brand/book-car.svg)用于加载中与正式页头、浏览器标签页、桌面图标和项目介绍。[阿鉴](../public/brand/ajian.png)保留蓝书与黄书签，用于项目介绍及分享预览，展开「碰撞评级说明」才加载小图。只登记明确列出的静态文件，未改车型、证据图或工作台。

- **本地验证**　车型校验、类型检查、726 项前端测试、341 项脚本测试、生产构建及独立审查通过。与基线构建相比，公开车型包与 209 张图片逐字节一致。设计规范检查无错误。
- **界面验证**　Chromium、Firefox、WebKit 在 320、390、768、1024、1440 像素宽下核对慢网首屏、站标、搜索词与选区保留、评级说明和横向溢出。Chromium 另在 390×844 与 1440×900 的开发服务和生产构建中检查待核验列表展开收起、详情和多车对比。站标位置稳定，未挤占搜索和筛选空间。
- **发布验收**　公开源码离线恢复演练通过，核对 627 个文件。官网 6 个页面地址、5 项构建资源、8 个品牌文件和 209 张图片与构建一致，9 项条件请求均返回 304。主线入口及脚本、样式摘要与官网一致。三种浏览器在 390、1440 像素下实测官网通过，主页显示网站更新 2026-12-29、车型数据更新 2026-12-28。
- **图标清单**　首次回读发现 [手机图标清单](https://www.safecar.dpdns.org/site.webmanifest) 的响应类型为 `application/octet-stream`。Chromium 已解析两档图标。后续变更仅为此路径指定 `application/manifest+json`，上线后复核响应类型。实体手机添加到桌面和微信实际分享效果仍待实机核验。

## 2026-12-28 六款车的送测项目与动力版本

**送审前记录。** 以 [f6f1e08](https://github.com/Kaga33/safecar-atlas/commit/f6f1e088eda714e8f5499ebea03d8e032f9038ba) 为基线。仅修改六款待核验车的「版本怎么选」，对应碰撞报告中不同测试项目的实际用车。中保研与中汽测评按各自公布的配置分开说明。价格、成绩、报告链接、硬件、标签、图片、署名和核验状态均保留。未改工作台和稿件。

- **依据**　[萤火虫](https://www.ciasi.org.cn/uploads//push/47028fc359464297835e9868bc83d2c0.pdf#page=2)、[丰田 bZ5](https://www.ciasi.org.cn/uploads//push/38040d92aeb64f86b42da0c4cab10c69.pdf#page=2)、[尚界 H5](https://www.ciasi.org.cn/uploads//push/e7a9310dfe4eb15ab788acfabfc67ce7.pdf#page=2)、[丰田卡罗拉锐放](https://www.ciasi.org.cn/uploads//push/6f22ab8d7845497c81667a1f5afcea6c.pdf#page=2)、[日产 N7](https://www.ciasi.org.cn/uploads//push/81a5411606d246acaf27e7eb1ba3c036.pdf#page=2)、[传祺影豹](https://www.ciasi.org.cn/uploads/files/d1b241c75b4b482644e944460fc4d7ec.pdf#page=2)。
- **范围**　按原报告页码确认项目归属，不从年款推断测评年份或规程。保留中保研送测车型的原始记录。

## 2026-12-28 十款车的历史指导价与适用版本

**已上线。** [#154](https://github.com/Kaga33/safecar-atlas/pull/154) 的 `597d173` 通过[检查](https://github.com/Kaga33/safecar-atlas/actions/runs/52262303347)后手动合并至 [`f6f1e08`](https://github.com/Kaga33/safecar-atlas/commit/f6f1e088eda714e8f5499ebea03d8e032f9038ba)，[主线检查](https://github.com/Kaga33/safecar-atlas/actions/runs/52263089574)通过。以 [ba72426](https://github.com/Kaga33/safecar-atlas/commit/ba7242682a3b7b3762ef9a9aef931258fa8ed90b) 为基线。十款车按原厂公布的版本和日期补历史指导价，保留测评机构列价及送测版本说明。价格区间不代表当前成交价或碰撞成绩适用范围。保留送测价出处、历史报价、成绩、硬件、标签、图片、署名和核验状态。未改工作台和稿件。

- **依据**　[传祺 影豹](https://www.gacmotor.com/empow_new/)、[日产 N7](https://web.archive.org/web/20250427143815id_/https://www.dongfeng-nissan.com.cn/car/N7/detail)、[丰田 锋兰达](https://web.archive.org/web/20231102065136id_/https://www.gac-toyota.com.cn/vehicles/frontlander)、[日产 逍客](https://web.archive.org/web/20230926060304id_/https://www.dongfeng-nissan.com.cn/car/qashqai)、[丰田 铂智 3X](https://web.archive.org/web/20250507023513id_/https://www.gac-toyota.com.cn/minisite/Campaigns/bozhi3xTable)、[日产 NX8](https://web.archive.org/web/20260408123428id_/https://www.dongfeng-nissan.com.cn/car/NX8/detail)、[小鹏 P7+](https://www.xiaopeng.com/news/company_news/5413.html)、[起亚 狮铂拓界](https://www.kia.cn/brand/news/official-news/2022/20221103222/)、[本田 英仕派](https://www.dongfeng-honda.com/news_company_into2.shtml?type=event&where=1117)、[福特 蒙迪欧](https://web.archive.org/web/20220630184122id_/https://www.ford.com.cn/newsroom/2022/20220413/)。
- **范围**　NX8 纯电版计入品牌大师版，狮铂拓界按同期 1.5T 和 2.0T 汽油版取值。小鹏 P7+ 的上限含首发限定版。蒙迪欧限首批，英仕派限燃油，锋兰达限双擎。其他车型价格不变。
- **验收**　预览与主线 216 个构建文件一致。官网 16 个入口、5 份打包资源与 10 张插画匹配。155 款公开档案只变更 10 款的 26 处字段。226 条测评记录保留。Chromium、WebKit、Firefox 复测卡片、详情和对比。十款价格备注和六档预算筛选均已复测。未测真机、微信及其他网络节点。

## 2026-12-28 六款送测车的自动紧急制动差异

**已上线。** [#153](https://github.com/Kaga33/safecar-atlas/pull/153) 的 `be9c50c` 通过[检查](https://github.com/Kaga33/safecar-atlas/actions/runs/52260100103)后手动合并至 [`ba72426`](https://github.com/Kaga33/safecar-atlas/commit/ba7242682a3b7b3762ef9a9aef931258fa8ed90b)，[主线检查](https://github.com/Kaga33/safecar-atlas/actions/runs/52261143186)通过。以 [05dd1b8](https://github.com/Kaga33/safecar-atlas/commit/05dd1b81b99e0e1d071bc8921cff25f490fb4385) 为基线。仅修改六款待核验车的「版本怎么选」。六款的乘员保护与辅助安全测试用车均不同。五款有一个送测版本未配自动紧急制动，凌渡 L 热辣款为选装。蒙迪欧另区分驾驶席膝部气囊。价格、成绩、报告链接、硬件、标签、图片、署名和核验状态均保留。未改工作台和稿件。

- **依据**　[江淮瑞风 RF8](https://www.ciasi.org.cn/uploads//push/d17ae1c93d2c403db9474f5fe2f9e3eb.pdf#page=2)、[本田皓影](https://www.ciasi.org.cn/uploads/files/888ca306556c0c8ee049297e46583a54.pdf#page=2)、[大众凌渡 L](https://www.ciasi.org.cn/uploads/files/20%20%E5%AE%89%E5%85%A8%E6%8C%87%E6%95%B0%E7%BB%93%E6%9E%9C%E5%8F%91%E5%B8%83PPT-%E5%87%8C%E6%B8%A1L.pdf#page=2)、[福特蒙迪欧](https://www.ciasi.org.cn/uploads/files/cd96fe6a6b283d405e643973d0107e9a.pdf#page=2)、[日产逍客](https://www.ciasi.org.cn/uploads/files/1547fb0c1c3e1bcd26b19e849a4e1098.pdf#page=2)、[本田 INSPIRE（英仕派）](https://www.ciasi.org.cn/uploads/files/INSPIRE.pdf#page=2)。
- **范围**　依据中保研报告第 2 页配置表和各结果页高亮的车型，按配置全名对应测试项目。硬件栏仍显示「暂无资料」，保留原始记录和筛选范围。
- **验收**　预览与主线 216 个构建文件一致。官网 10 个入口、5 份打包资源与 6 张插画匹配。155 款公开档案只变更 6 款的 6 处字段。226 条测评记录保留。Chromium、WebKit、Firefox 复测卡片、详情和对比。未测真机、微信及其他网络节点。

## 2026-12-28 第九代凯美瑞版本差异与用钢说明

**已上线。** 站长核对[原检查摘要](https://github.com/Kaga33/safecar-atlas/actions/runs/52250767616#summary)和原始依据后，批准 [60eb23f](https://github.com/Kaga33/safecar-atlas/commit/60eb23fa00f81d34738975d3c0f68d8a7156d9fa)。标记专项复核后，[#152](https://github.com/Kaga33/safecar-atlas/pull/152) 的[必需检查](https://github.com/Kaga33/safecar-atlas/actions/runs/52251994742)通过，手动合并为 [05dd1b8](https://github.com/Kaga33/safecar-atlas/commit/05dd1b81b99e0e1d071bc8921cff25f490fb4385)。[主线检查](https://github.com/Kaga33/safecar-atlas/actions/runs/52252791525)和[官网回读](https://www.safecar.dpdns.org/?car=toyota-camry-2024)通过。

以 [#151 的合入版本 241bf65](https://github.com/Kaga33/safecar-atlas/commit/241bf65d9451599b8950e96e416f83d1064625f4) 为基线。仅更正第九代凯美瑞六处文字并撤下「全系安全平权」标签。保留三张原图、来源、贡献者、硬件字段、价格、报告成绩与原核验记录。未修改工作台和其他车型。

- **适用配置**　[广汽丰田 2024 年产品手册第 26 页](https://web.archive.org/web/20240530130707id_/https://gcloudfile.gac-toyota.com.cn/library/CarComp/camry9.pdf#page=26)列出五款 2.0L 双擎，[第 27 页](https://web.archive.org/web/20240530130707id_/https://gcloudfile.gac-toyota.com.cn/library/CarComp/camry9.pdf#page=27)说明标记含义。BSM 并线盲点监测在 2.0HE 精英版、2.0HGVP 豪华版两列为横线，在 2.0HG 尊贵版、2.0HS 运动版、2.0HXS 运动Plus版三列为实心圆。据此更正推荐版本和第三条买前留意。全系气囊数量相同不足以证明其他安全配置一致，故撤下该标签。
- **用钢与图片**　[原册第 23 页](https://web.archive.org/web/20240530130707id_/https://gcloudfile.gac-toyota.com.cn/library/CarComp/camry9.pdf#page=23)支持 10 个气囊与车身框架说明，未给出各段钢材强度和层数。[视频片段](https://www.bilibili.com/video/BV1gYetzPEKB/?t=225)中的[第 3 张图](../public/images/evidence/toyota-camry-2024/03-biw-steel-map.webp)只显示局部，画面没有强度图例。修改一句话总结、第二条亮点、第一条买前留意和图注。两代各段用钢差异仍待核实。
- **成绩与复核**　[中汽测评](https://www.c-ncap.org.cn/evaluation/f5c3d0c569a3ff5ab10a741b4794e8bb)中的五星和 88.9% 对应双擎 2.0HG 尊贵版，正面 50% MPDB 的 1.496/4 分为前排假人胸腹部得分。[IIHS](https://www.iihs.org/ratings/vehicle/toyota/camry-4-door-sedan/2026)仅限美规。本次按[专项复核规则](development/approvals.md)核对六项已核验字段，未触发硬红线。
- **验收**　主线与送审预览的 216 个构建文件逐字节一致。官网 6 个入口、5 份构建资源和 4 张图与构建一致。155 款公开档案仅凯美瑞变化，226 条测评记录保留。三种浏览器复测搜索、卡片、详情、三张图、筛选和三车对比各列。「全系安全平权」由 8 款变为 7 款，只移出凯美瑞。本地 127 组安全筛选中，16 组的命中名单变化，均涉及该标签，24 组预算与排序不变。未测试实体手机、微信或全部网络节点。
- **工作台**　相对原协作目录的差异仍为 22 款。凯美瑞合成稿在合入前后均被普通发布流程拦下。对照上次五份车型修订所涉 24 项，只有凯美瑞的一句话总结自 #149 后发生变化。此次按证据独立纠错，未按旧稿发布，未登记回执，未访问线上工作台或原库。
- **截至 #152 的候选**　[四组资料](#四组资料的复核范围)中，前三次发布共涉及 7 款车、16 处变化。余下 12 款送测说明与 10 款历史指导价候选重合 5 款，合计 17 款。后续进展见本页更新。

## 2026-12-28 帕萨特 Pro 送测版本与速腾 L 安全带

**已上线。** [#151](https://github.com/Kaga33/safecar-atlas/pull/151) 的[必需检查](https://github.com/Kaga33/safecar-atlas/actions/runs/52209591956)通过后，锁定 [93b0a31](https://github.com/Kaga33/safecar-atlas/commit/93b0a31c021d8d58b1f57ab7f1c3773dcdd0095e) 手动合并为 [241bf65](https://github.com/Kaga33/safecar-atlas/commit/241bf65d9451599b8950e96e416f83d1064625f4)。[主线检查](https://github.com/Kaga33/safecar-atlas/actions/runs/52210105671)和[官网回读](https://www.safecar.dpdns.org/?car=vw-passat-2024)通过。预合并与主线的 216 个构建文件逐一相同。官网 11 个页面入口、5 个构建资源及 155 款车型的公开数据均与构建一致。三种浏览器已核对两车详情和三车对比，帕萨特 Pro 的原价反馈保留。未测试实体手机或微信。

以 [ef1c688](https://github.com/Kaga33/safecar-atlas/commit/ef1c6885f3d40ddc47266619a2e4a97418dbeaab) 为基线。两款待核验车型共改五处，保留原报告、成绩、价格、图片、安全标签和核验状态。未改凯美瑞、速腾 S 或工作台。

- **帕萨特 Pro**　[中保研报告第 2 页](https://www.ciasi.org.cn/uploads//push/d0b93931bc8240319f6c200762cacbd2.pdf#page=2)区分 2025 款 380TSI 龙耀版的车内乘员、车外行人和车辆辅助安全三项与龙运版的耐撞性与维修经济性。按[上汽大众说明](https://www.csvw.com/csvw-website/news/company-news.html?newsid=4042&brand=vw)和[另一篇厂方原稿](https://www.csvw.com/csvw-website/news/company-news.html?newsid=4068&brand=vw)，高强度及以上钢材占比从 84% 更正为 90%。厂方提到关键部位采用热成型钢，无法据此确认全车占比，原 27.6% 改为待核实。公开页面继续隐藏钢材比例。
- **速腾 L**　[一汽-大众配置表](https://vw.faw-vw.com/#/CarParamDetails?vsid=26)中 300TSI 时尚版、舒享时尚版、精英版、豪华版四列均列前排高度可调预紧式和后排固定三点式安全带。仅补两条备注，前排预紧机构、数量和限力方式以及后排各座位预紧、限力情况仍待核实，保留原枚举。
- **核对范围**　按已验收的四款车购置税备注继续比对，两车五处与[前次隔离核对](#四组资料的复核范围)一致。未调整关联稿件或更换协作目录。当时保留凯美瑞六处文字、12 款送测版本说明和 10 款历史指导价候选。后两组重合五款，三组涉及的 18 款在本轮发布中均未改动。凯美瑞后续进展见 [#152 验收](#2026-12-28-第九代凯美瑞版本差异与用钢说明)。
- **两项合并验收**　相对 [#149](https://github.com/Kaga33/safecar-atlas/pull/149)，逐字段核对仅六款九处差异。五笔反馈和全部原价格数值保留，209 个图片文件的构建摘要不变。11 个官网入口携带前版缓存标识均收到新版。Chromium 320、WebKit 390、Firefox 1440 像素宽度复测，四款价格备注仍显示历史标识，两条安全带说明在详情和对比中均可见。未覆盖全部网络节点。
- **原协作目录**　保留工作台第 23 版、协作目录 `cac17ba` 和原库。相对该目录有差异的车型由 18 款增至 21 款，再增至 22 款。离线演练使用同一批 165 份合成价格备注，能生成普通发布候选的数量依次为 133、130、129。最终 12 份因原车变化需复核，24 份在此前的资格检查中止。本次新增差异的小米 SU7、极氪 001、Model Y、速腾 L 与原本已有差异的银河 E5、帕萨特 Pro 均未被旧稿覆盖。本轮六款与上次五份已采纳车型修订的目标无重合。演练未访问线上工作台或改动真人稿件。

## 2026-12-28 四款新能源乘用车购置税备注

**已上线。** [#150](https://github.com/Kaga33/safecar-atlas/pull/150) 的[必需检查](https://github.com/Kaga33/safecar-atlas/actions/runs/52207768190)通过后，锁定 [900240b](https://github.com/Kaga33/safecar-atlas/commit/900240bfa941699cc454730859372d7767ad4a5e) 手动合并为 [ef1c688](https://github.com/Kaga33/safecar-atlas/commit/ef1c6885f3d40ddc47266619a2e4a97418dbeaab)。[主线检查](https://github.com/Kaga33/safecar-atlas/actions/runs/52208389985)和[官网回读](https://www.safecar.dpdns.org/?car=geely-galaxy-e5-2024)通过。预合并与主线的 216 个构建文件逐一相同。官网 8 个页面入口、5 个构建资源及 155 款车型的公开数据均与构建一致。三种浏览器已核对四款车的卡片、详情和四条反馈。未测试实体手机或微信。

以 [1cdae51](https://github.com/Kaga33/safecar-atlas/commit/1cdae512d2c3eb8f20e25cd7dc27330996e3300a) 为基线。仅调整银河 E5、小米 SU7、极氪 001 和 Model Y 的价格备注。保留指导价、落地金额与四笔车主反馈，不改安全数据、车型核验状态或工作台。

- [三部门公告](https://www.miit.gov.cn/jgsj/zbys/wjfb/art/2023/art_eda11413329c4071ac3257da3615ed3b.html)和[目录技术要求](https://www.miit.gov.cn/zwgk/zcwj/wjfb/gg/art/2025/art_cc2e2f43c220460f96b57405b49bae7c.html)明确，2026 至 2027 年购置符合条件的新能源乘用车减半征收车辆购置税，每辆最多减税 1.5 万元。购置日期看有效凭证的开具日期，具体车辆另核当期目录和减免条件。
- 银河 E5 区分[首发限时先享价格](https://web.archive.org/web/20240804014751/https://www.galaxy-geely.com/E5)与当前报价。[极氪原文](https://www.zeekrlife.com/global/posts/the-all-new-zeekr-001-is-now-coming)仅用于说明对应电池版本的电气系统。小米 SU7 区分新车保险与续保，Model Y 的历史优惠只对应车主当次反馈。
- 四款落地价均标明历史参考。与本次数据逐字节相同的隔离副本已通过四组数据校验、725 项前端测试、类型检查和构建。三种模拟视口中已核对价格备注和反馈，未测试实体手机和微信。其余增量核对见[四组资料](#四组资料的复核范围)。

## 2026-12-28 工作台稿件与四组资料核对

**复核时的基线。** 以 [#149 合入后的主线 1cdae51](https://github.com/Kaga33/safecar-atlas/commit/1cdae512d2c3eb8f20e25cd7dc27330996e3300a) 为准。官网首页、主程序和车型数据与构建一致。保留工作台第 23 版、原协作目录和原库。未改稿、登记回执、调整权限或更换目录。

- **工作台现状**　北京时间 08:56 核对线上绑定，09:09 比对当前目录的采纳内容及图片摘要。当前目录有 1 份草稿、0 份待审或审核中、8 份独立采纳。此前待审的一份现已采纳。[英仕派 #134](https://github.com/Kaga33/safecar-atlas/pull/134)与原稿公开字段、合并记录及官网一致。其余 5 份车型修订、2 份新车申请均已完成资料复核，未确认整稿上线。
- **七稿处理建议**　已从隔离副本逐张核对 26 张拟展示图。5 份建议择项改写，2 份建议保留现档。5 份修订共 24 项，其中 8 项与主线相同。4 张上传图与现档对应图解码后逐像素一致，另 22 张未确认逐图展示许可。相同项不代表按稿发布或可据此署名。原稿、图片、旧图注和采纳记录保持不变。具体依据和逐图意见仅在仓外留存，若采用须另行确认范围和专项复核。
- **历史记录**　历史目录 8 份已采纳稿均匹配回执，4 份登记时有收录、3 份已核验车专项更正、1 份年款待核。另有 7 份已通过初审的问卷匹配回执。历史回执不代表当前官网状态。未读取登录会话，未将私人附件写入仓库。见[回执规则](development/team.md#团队图片与发布回执)。

### 四组资料的复核范围

本轮全站筛查收尾。155 款公开车中整车已核验 15 款，待核验 140 款。全站上线内容、报告链接和指定字段的检查不能代替逐车、逐版本核验。以下四组去重后涉及 42 款车（1 款已核验、41 款待核验），其余 113 款中 14 款已核验、99 款待核验。后续优先跟进已知疑点、新稿和新证据。下列四组为最初复核结果。各项正式进度见首页对应条目。浏览器检查为 Chromium 320、WebKit 390 和 Firefox 1440 像素模拟视口，未测实体手机及微信。

1. **购置税**　按[减免政策](https://www.miit.gov.cn/jgsj/zbys/wjfb/art/2023/art_eda11413329c4071ac3257da3615ed3b.html)及[目录条件](https://www.miit.gov.cn/zwgk/zcwj/wjfb/gg/art/2025/art_cc2e2f43c220460f96b57405b49bae7c.html)，本轮先处理银河 E5、小米 SU7、极氪 001 和 Model Y 的四条价格备注。符合条件的新能源乘用车在 2026 至 2027 年购置时减半征税，每辆最多减 1.5 万元，不能直接认定具体车辆免税。保留报价并标记历史落地价。完整历史副本通过四组校验、725 项前端测试、类型检查及构建。155 款公开档案仅四条备注不同。
2. **三车补证**　[帕萨特 Pro 原报告](https://www.ciasi.org.cn/uploads//push/d0b93931bc8240319f6c200762cacbd2.pdf#page=2)分开龙耀版与龙运版的成绩，[厂方原稿](https://www.csvw.com/csvw-website/news/company-news.html?newsid=4042&brand=vw)支持高强度及以上钢材 90%，热成型钢占比仍待核实。[速腾 L](https://vw.faw-vw.com/#/CarParamDetails?vsid=26)仅补四款 300TSI 的安全带备注。两车五处在同一隔离副本通过常规门禁、四组校验、725 项前端测试、类型检查及构建，公开数据仅这五处不同。凯美瑞按[2024 年原厂配置表](https://web.archive.org/web/20240530130707id_/https://gcloudfile.gac-toyota.com.cn/library/CarComp/camry9.pdf#page=26)区分 2.0L 双擎的并线盲点监测，收窄用钢结论。六处文字与撤下「全系安全平权」已按六项已核验字段完成[专项复核并上线](#2026-12-28-第九代凯美瑞版本差异与用钢说明)。
3. **送测版本**　核对 12 份中保研网页及原报告的 27 个配置、132 个结果页。九款车有配置共用公告型号，六款网页与报告列序相反，八款分版本测乘员保护与辅助安全。优先看 AEB 配置有差异的六款，见[瑞风 RF8](https://www.ciasi.org.cn/uploads//push/d17ae1c93d2c403db9474f5fe2f9e3eb.pdf#page=2)和[凌渡 L](https://www.ciasi.org.cn/uploads/files/20%20%E5%AE%89%E5%85%A8%E6%8C%87%E6%95%B0%E7%BB%93%E6%9E%9C%E5%8F%91%E5%B8%83PPT-%E5%87%8C%E6%B8%A1L.pdf#page=2)。仅预览推荐版本说明，未改成绩或标签。整组 12 款试算触发 BULK_SAFETY 硬红线，不得放行。
   - **增量复查**　12 份中保研网页与留存版本逐字节相同。六款有 AEB 差异，其中凌渡 L 热辣款为选装，其他五款各有一个送测版本未配。基于 05dd1b8 逐车离线预览，修改推荐版本说明可在卡片、详情和对比表显示。六款的 AEB 硬件栏仍显示「暂无资料」，标配筛选不变。这六款的说明已在 [#153](https://github.com/Kaga33/safecar-atlas/pull/153) 上线。
   - **规程与年份**　[丰田 bZ5](https://www.ciasi.org.cn/news/show-119.html)批次公告明确为 2023 版规程经 [2024 年修订](https://www.ciasi.org.cn/news/show-111.html)，[尚界 H5](https://www.ciasi.org.cn/news/show-124.html)批次公告只写 2023 版。两车沿用 2023 版。[萤火虫和日产 N7](https://www.ciasi.org.cn/news/show-116.html)属 2024 年测评车型，2025 年公布结果。保留原测评年份。
4. **历史指导价**　41 款低价待核验车中继续搁置奇骏、海鸥、速腾 S。其余 38 款含 6 款已有区间和 32 款只记送测价。原 19 款试算中 8 款可按历史批次沿用，[日产 NX8 首发纯电四款](https://web.archive.org/web/20260408123428id_/https://www.dongfeng-nissan.com.cn/car/NX8/detail)上限重算为 20.99 万元，[狮铂拓界同期汽油五款](https://www.kia.cn/assets/~/media/images/dyk/brand/official/2022110311.jpg)为 22.28 万元。十款历史价的 26 处修订已在 [#154](https://github.com/Kaga33/safecar-atlas/pull/154) 上线。九款各新增一个预算档，原命中保留。十款中有五款也涉及送测说明。另 22 款中 9 款资料有限、7 款待补证、6 款有分歧。这 22 款保留原价及原备注。按现有[价格标识逻辑](../src/utils/hardwareDisplay.ts)，给 32 条单一送测价备注逐条追加普通说明，试算时全部失去送测价标识。

**增量核对（仅本地）**　先改四条购置税备注、再补两车五处资料，逐步比较均通过。六款车的价格数字、五笔反馈（四款电动车四笔，帕萨特 Pro 一笔）、报告、图片、标签和署名不变。当时仅记送测价的有 129 款。采用十款历史区间后，已降至 119 款。给四条新备注在历史落地价提示之后追加文字，会让四款都失去历史标识。用模拟文字改在提示之前，四款均保留标识。仓外预检仅供比对，未改变主站识别规则、工作台或正式门禁。

## 2026-12-28 五对跨车共用资料图

**已上线。** [#149](https://github.com/Kaga33/safecar-atlas/pull/149) 基于 [`e1b66c5`](https://github.com/Kaga33/safecar-atlas/commit/e1b66c54e5fa1a801caa011cea7903d2952470ee)。站长复核 [`a48429a`](https://github.com/Kaga33/safecar-atlas/commit/a48429aefd1f515e6a698d99731281ac67b1d74b) 后添加专项复核标签，[必需检查](https://github.com/Kaga33/safecar-atlas/actions/runs/52177887399)通过后锁定该提交手动合入 [`1cdae51`](https://github.com/Kaga33/safecar-atlas/commit/1cdae512d2c3eb8f20e25cd7dc27330996e3300a)。[主线检查](https://github.com/Kaga33/safecar-atlas/actions/runs/52178466504)和[官网回读](https://www.safecar.dpdns.org/?car=honda-civic-2023)通过。仅修订四款已核验车的七条图注和大狗 PLUS 两处说明，随附交接。54 个资料图位置对应 49 份不同内容，思域与型格三对、大狗与大狗 PLUS 两对。保留所有图片、顺序、地址、来源、署名和核验历史。未改碰撞报告、价格、硬件枚举、数量或安全标签。

- **思域和型格**　[思域](https://www.ciasi.org.cn/uploads/files/44e5a56b8475abaca5d2b33339e7d3f7.pdf#page=2)和[型格](https://www.ciasi.org.cn/uploads/files/51eee2a1d23e9641ea6dd1a3470f1395.pdf#page=2)的中保研报告第 2 页分别列出主副驾膝部气囊。仅更正思域第 1 张的前后排表述。两车第 2 张按[东风本田手册](https://www.dongfeng-honda.com/html/userguide/4d/aqjs_page20.html)和[星号说明](https://www.dongfeng-honda.com/html/userguide/4d/index.html)保留后排外侧座椅的适用限制。型格具体版本需另核。两车第 3 张按图中标注区分 B 柱顶部加强件和其他部位，不由共用图片推断部件强度或同款用料。
- **大狗和大狗 PLUS**　普通大狗第 3 张和 PLUS 第 2 张都未标车型，强度说明不完整。配置拼图上方红框属于[普通大狗](https://www.haval.com.cn/configure/dg/)。[大狗 PLUS 配置页](https://www.haval.com.cn/configure/dgp/)须选「燃油版」，可对照[原厂逐行数据](https://www.haval.com.cn/dist/site/data/configure/dgpry.json)。潮趣版、潮野版及四驱潮野版均列后排两侧预紧限力、中座三点式、自动刹车辅助系统、自适应巡航和车道保持辅助。中座预紧和限力、动态锁舌、AEB 及 L2 具体适用范围仍需核对。
- **本地核对**　四组校验、类型检查、725 项前端测试与构建通过。三种浏览器以模拟视口逐张检查四车 13 个资料图位置，含 10 个共用标记。核对 38 组检索，文字命中随图注及备注变化。127 组安全筛选和 24 组价格分档与排序不变。PLUS 的 AEB 和 L2 展示改为引用「买前留意」原文，未增加标配判断。
- **专项复核与构建**　[首次检查](https://github.com/Kaga33/safecar-atlas/actions/runs/52146221481#summary)将九处文字归为六项 `VERIFIED_FIELD`，无硬红线。站长已确认本次专项复核通过，详见[完整差异](https://github.com/Kaga33/safecar-atlas/pull/149/files)。后续 PR 和主线均为 `PASS_MANUAL_REVIEW`。本机脚本 340 项和工作台 176 项全部通过，远端 Linux 跳过的目录联接测试已在 Windows 另行补跑。两次远端各 7 项摘要与独立构建一致。合并前后 216 个构建文件逐字节相同，615 个公开文件通过本地归档与隔离恢复。
- **官网验收**　[大狗 PLUS](https://www.safecar.dpdns.org/?car=haval-big-dog-plus-2026)及其余三车的九处改文逐项相符。14 个页面入口、5 项资源、155 款公开车的内容及顺序、226 条报告关联与正式构建一致。209 张图片全部解码且与旧版相同。7 项条件请求返回 304，使用 14 个旧缓存标识重访均取得新版。Chromium 320、WebKit 390、Firefox 1440 像素模拟首次访问及缓存重访，核对 13 个图位、10 个共用标记、原尺寸、来源、检索、卡片、详情和[三列对比](https://www.safecar.dpdns.org/?compare=haval-big-dog-2026,honda-civic-2023,haval-big-dog-plus-2026)。发布前打开的 12 个详情页仍显示旧文，普通刷新一次后全部更新。未测实体手机、微信和其他网络节点，未从 EdgeOne 控制台独立核对提交。
- **保留事项**　原协作目录与主线的差异从 14 份增至 18 份。以 165 份合成稿离线核对，四款车原本就需专项复核，仍有相同的 133 款车可进入普通发布核对。未登录工作台或修改原协作目录、原库和真实稿件。本次未重新认定图片许可、本田两款车其他全系安全带结论或普通大狗一句话总结中的结构类比。

## 2026-12-28 星越 L 版本配置与检索

**已上线。** [#148](https://github.com/Kaga33/safecar-atlas/pull/148) 基于 [`1bf98ee`](https://github.com/Kaga33/safecar-atlas/commit/1bf98eeaf4ceb2c6664400bf74a2ca5945dfec4f)。[必需检查](https://github.com/Kaga33/safecar-atlas/actions/runs/52143153462)通过后锁定 `7a005f5` 手动合入 [`e1b66c5`](https://github.com/Kaga33/safecar-atlas/commit/e1b66c54e5fa1a801caa011cea7903d2952470ee)。[主线检查](https://github.com/Kaga33/safecar-atlas/actions/runs/52143804221)和[官网回读](https://www.safecar.dpdns.org/?car=geely-xingyue-l-2024)通过。仅修订 `geely-xingyue-l-2024` 和本交接。原价格、两项钢材比例、碰撞报告、送测气囊记录和待核验状态不变。未更换工作台协作目录或数据库。

- **吉利历史配置**　[2024 年 4 月](https://web.archive.org/web/20240425004805id_/https://xingyue.geely.com/)、[5 月](https://web.archive.org/web/20240524124904id_/https://xingyue.geely.com/)和[10 月](https://web.archive.org/web/20241005150536id_/https://xingyue.geely.com/)的九款车在本次核对的安全配置上记录一致。长风版有 AEB、全速自适应巡航和侧气帘，后排两侧仅限力。舒适型与豪华型均无 AEB，舒适型还缺少侧气帘，前排安全带仅限力。最低配气囊总数未知，撤下标配侧气帘和后排预紧标签。
- **安全带**　10 月表中，24 款尊贵型、智尊型、云起版、天际版及两驱和四驱旗舰型均列后排两侧预紧限力。[11 月 5 日](https://web.archive.org/web/20241105135218id_/https://xingyue.geely.com/xingyuel)和[11 月 8 日](https://web.archive.org/web/20241108202846id_/https://xingyue.geely.com/)五款表中只列后排两侧限力，不能据此断定取消预紧。按座位、版本和批次保留差异。整车两排类型、预紧机构、动态锁舌和后排中座均待核实。
- **新款与送测车**　[吉利国内官网](https://xingyue.geely.com/xingyuel) 2026 年 12 月配置表只取第 4 至 8 列燃油版。全新长风越山版、青云版均可加 92 号汽油，青云版另有盲区监测和远端气囊。未套用混动版或星越 L PLUS 配置。[2022 年中汽测评](https://www.c-ncap.org.cn/evaluation/4c65a14db7cba02db7719bcff9ad251d)五星、85.7% 对应智尊型 JL6482D01。[中保研星越](https://www.ciasi.org.cn/products/show-829.html)的 MR6463D03 与本车不同，移除「全 G」检索词。
- **测试修复**　[#147](https://github.com/Kaga33/safecar-atlas/pull/147) 单独修复三处旧测试假设。[必需检查](https://github.com/Kaga33/safecar-atlas/actions/runs/52141811798)通过后手动合并。[主线检查](https://github.com/Kaga33/safecar-atlas/actions/runs/52142326426)通过，两次检查各 7 项摘要与独立构建一致，216 个文件与合入前的构建结果相同。52 台双零档案与仅有送测数量的档案分开检验，侧气帘筛选逐车核对编号。未改业务代码或门禁。
- **本地验证**　目录差异通过，15 处安全相关和 2 处普通字段变化。四组校验、类型检查、725 项前端、340 项脚本和 176 项本机工作台测试及构建通过。原目录其余 164 份档案不变。另查 178 组检索、筛选及预算排序场景，价格和排序未变。待核验档案的气帘、AEB 摘要仍显示「暂无资料」，各版差异见原注和买前留意。检索「6 气囊」或「动态锁舌」可命中送测记录或待核实说明，不证明标配。
- **上线验收**　两次检查各 7 项摘要与独立构建相符，合并预览和主线构建的 216 个文件一致。官网 14 个页面入口、5 个资源、155 款车的内容和顺序、226 条报告关联及 209 张图片均核对通过。旧缓存标识重访首页、详情及对比已返回新版。三种浏览器核对首次访问与缓存重访的搜索、卡片、详情、筛选和三列对比。未测实体手机、微信和其他节点。公开归档 615 个文件隔离恢复演练通过。

## 2026-12-28 第九代凯美瑞撤图与前排假人评分

**已上线。** [#146](https://github.com/Kaga33/safecar-atlas/pull/146) 以 `87afd01` 为基线。站长专项复核 [`7cdb108`](https://github.com/Kaga33/safecar-atlas/commit/7cdb10861c8c26d16665ceba6f7f673b236172ac) 后添加复核标签，[必需检查](https://github.com/Kaga33/safecar-atlas/actions/runs/52136851939)通过后手动合入 [`68b52fc`](https://github.com/Kaga33/safecar-atlas/commit/68b52fcf06c5bc5c8662897aa4580c1652195f1a)。[主线检查](https://github.com/Kaga33/safecar-atlas/actions/runs/52137491377)和[官网回读](https://www.safecar.dpdns.org/?car=toyota-camry-2024)通过。

- **范围与依据**　撤下含无关通知的第 4 张展示图及引用，原件在仓外核对留存。修正第二条「买前留意」。[中汽测评](https://www.c-ncap.org.cn/evaluation/f5c3d0c569a3ff5ab10a741b4794e8bb)「乘员保护」中，双擎 2.0HG 尊贵版正面 50% 重叠碰撞为 18.316/24 分，前排假人胸腹部为 1.496/4 分。按[2021 版修订规程第 1.2.1.2 节](https://cncapcatarc.oss-cn-beijing.aliyuncs.com/cms/files/C-NCAP%E7%AE%A1%E7%90%86%E8%A7%84%E5%88%99%EF%BC%882021%E7%89%88%20%E4%BF%AE%E8%AE%A2%E7%89%88%EF%BC%89.pdf#page=36)不能直接归为驾驶员个人得分。[中保研 2018 款记录](https://www.ciasi.org.cn/products/show-848.html)不适用于第九代。前三张图和图注、两份报告、分数、核验状态、贡献记录及其余 164 份档案未变。
- **检查与恢复**　[首轮检查](https://github.com/Kaga33/safecar-atlas/actions/runs/52126429792#summary)按预期阻断，`VERIFIED_FIELD` 两项、`EVIDENCE_REMOVED` 和 `IMAGE_REMOVED` 各一项。无硬红线。复核后的 PR 与主线均为 `PASS_MANUAL_REVIEW`。四组校验、类型检查、723 项前端、176 项工作台、340 项脚本测试通过，Linux 跳过的目录联接测试已在 Windows 补跑。两次构建各 7 项摘要与独立构建一致。合并跨过北京时间零点，216 个构建文件中 213 个相同，其余 3 个仅车型更新日期和资源名不同。615 个公开文件通过本地归档与隔离恢复。
- **官网验收**　155 款公开车型、226 条报告关联、13 个页面地址、5 项资源、209 张图片和 7 项条件请求核对通过。旧图直链、旧 ETag、旧修改时间和强制重新校验两轮均返回新版首页 HTML，未命中旧图。Chromium 320、WebKit 390、Firefox 1440 像素视口核对首次访问、缓存重访、中英文检索、卡片、详情、三图循环和三列对比。旧标签页可能仍显示原图位，刷新后恢复。历史提交和已下载副本保留。未测实体手机、微信和其他网络节点，未从 EdgeOne 控制台独立核对提交。

## 2026-12-27 长安 UNI-V 送测版本与 AEB 提示

**已上线。** [#145](https://github.com/Kaga33/safecar-atlas/pull/145) 的 [`348b220`](https://github.com/Kaga33/safecar-atlas/commit/348b22065a300c3b8c236fb29e7cd853f8748580) 通过[必需检查](https://github.com/Kaga33/safecar-atlas/actions/runs/52120481689)后手动合入 [`87afd01`](https://github.com/Kaga33/safecar-atlas/commit/87afd0143966ecdec95347ac9768b037072fc540)，[主线检查](https://github.com/Kaga33/safecar-atlas/actions/runs/52121036195)和[官网回读](https://www.safecar.dpdns.org/?car=changan-uni-v-2022)通过。

**修订范围**　以 [`2b64f27`](https://github.com/Kaga33/safecar-atlas/commit/2b64f27febe1e7aac1ed2c8298ae341ce40bb22b) 为基线，仅改 `changan-uni-v-2022` 的版本建议和第一条「买前留意」。第二条提示、报告、成绩、价格、配置、标签、链接和核验状态均保持原值。奇骏、海鸥留给站长另行复核。未操作工作台、原协作目录、原库、速腾 S 或两份未结稿。

- **送测版本**　[中保研测评页](https://www.ciasi.org.cn/products/show-733.html)和[报告第 2 页](https://www.ciasi.org.cn/uploads/files/6a671294ebe2bda7600758f5757db0c9.pdf#page=2)按项目区分 2022 款卓越型与智慧领航型。前者对应车内乘员和车外行人保护，后者对应[车辆辅助安全](https://www.ciasi.org.cn/uploads/files/6a671294ebe2bda7600758f5757db0c9.pdf#page=12)。车外行人保护成绩不能证明行人自动制动能力。
- **自动紧急制动**　中国汽研测试了 [2022 款 1.5T 智慧领航型](https://autoindex.org.cn/indexmarkzn/detailsZn.html?id=8)。[报告第 5 页](https://autoindex.org.cn/upload/default/20230505/a29c0e0e994f8615334af5874560cd56.pdf#page=5)的全系标配说明只指车对车 AEB。[第 6 页](https://autoindex.org.cn/upload/default/20230505/a29c0e0e994f8615334af5874560cd56.pdf#page=6)对行人与自行车骑行者的测试限受测版本，两类项目[分别计分](https://autoindex.org.cn/upload/default/20230504/eed0a520a3470ebf46c0e89a9157405e.pdf#page=4)。中保研两款配置栏均勾选 AEB，网页脚注另称基本安全配置未搭载。保留分歧，不据此判定低配缺失，不添加通用标配标签。
- **合入核对**　中保研网页、两份报告及评价规程均与复核留档一致。两次 CI 均为 `PASS`，仅两项 `SAFETY`，无专项复核项和硬红线。四组校验、类型检查、723 项前端及 176 项工作台测试通过。Windows 跑完 340 项脚本测试，包含 Linux 跳过的目录联接测试。两次 CI 各 7 项摘要与独立构建一致，合并前后 217 个构建文件相同。616 个公开文件通过本地归档校验和隔离恢复。
- **官网验收**　165 份档案中 155 款公开。线上内容和顺序与构建一致，13 个页面地址、5 项资源、210 张图片及 7 项条件请求通过。Chromium 320、WebKit 390 和 Firefox 1440 像素视口核对首次访问及缓存重访、检索、卡片、详情、三车对比各列和筛选。详情页仅两处文字变化，原有链接不变。「标配 AEB（限本档）」仍将 UNI-V 归入资料不足。Firefox 自动化接口读取一条 Brotli 压缩的对比页响应时报错，页面正常呈现。改用浏览器重新读取同一地址，核对 ETag 和内容摘要均与发布版本一致。未测实体手机、微信和其他网络节点，未从 EdgeOne 控制台独立核对提交。
- **旧页面**　三个旧脚本地址返回首页 HTML。按实际响应隔离模拟，三种浏览器都能在旧详情入口点「刷新重试」保留直达地址。已打开的旧标签页如无法进入版本查找，可返回列表再刷新。

## 2026-12-27 帕萨特 Pro、问界 M9 气囊与小鹏 G9 送测价

**已上线。** [#143](https://github.com/Kaga33/safecar-atlas/pull/143) 以 [`68bb19f`](https://github.com/Kaga33/safecar-atlas/commit/68bb19fb2dcdf4712e8475e704c8920623b97eb9) 通过[必需检查](https://github.com/Kaga33/safecar-atlas/actions/runs/52117540095)后手动合入 [`2b64f27`](https://github.com/Kaga33/safecar-atlas/commit/2b64f27febe1e7aac1ed2c8298ae341ce40bb22b)，[主线检查](https://github.com/Kaga33/safecar-atlas/actions/runs/52118036418)和[官网回读](https://www.safecar.dpdns.org/?compare=vw-passat-2024,aito-m9-2024,xpeng-g9-2023)通过。 按 [`f6f1f25`](https://github.com/Kaga33/safecar-atlas/commit/f6f1f2598b5c431f056cd6fc4927b4b3f11b4c87) 核对原始档案，三车各改三处。除 G9 送测价外，各车价格均保留。所有碰撞报告、标签、图片、链接和核验状态不变。未操作工作台、原协作目录、原库、速腾 S 或两份未结稿。

- **帕萨特 Pro 380TSI**　最低配气囊数从 9 改为 10，修正气囊说明与选购建议。[中保研两版配置](https://www.ciasi.org.cn/products/show-979.html)和[上汽大众同期说明](https://www.csvw.com/csvw-website/news/company-news.html?newsid=4042&brand=vw)支持 2025 款龙耀、龙运均标配后排侧气囊。[2027 款原厂配置表](https://m.svw-volkswagen.com/carconfig/newsummary?customSeriesCode=5e87e77704ef097d&customSubCode=2027_0)中 380TSI 豪华、领航、旗舰、行政均为 10 个。300TSI 舒适版为 6 个，不能推广至整个车系。其他年款另核。
- **问界 M9**　补记前排中央气囊，更新气囊说明和版本建议，气囊总数仍为 9 个。[2024 年 10 月原表](https://web.archive.org/web/20241011025454/https://aito.auto/model/m9/configuration/)和[次年 1 月存档](https://web.archive.org/web/20250119201608/https://aito.auto/model/m9/configuration/)均列四款六座、三款五座。前排正面 2、前排侧面 2、前排中央 1、二排侧面 2、侧气帘 2。[中保研](https://www.ciasi.org.cn/products/show-977.html)测评的是增程 Max 42 kWh 六座版。未加全系中央气囊标签。
- **小鹏 G9**　[C-NCAP 网页](https://www.c-ncap.org.cn/evaluation/e5d86bff33db1dab64b69a8c161549a9)价格栏为「/」，[原报告第 1 页](https://cncapcatarc.oss-cn-beijing.aliyuncs.com/cms/files/751262725706989568.pdf#page=1)与[小鹏价格表](https://ir.xiaopeng.com/news-releases/news-release-details/xpeng-adjusts-configurations-g9-flagship-suv-response-high)均列 702 Pro 为 34.99 万元。送测指导价上下限同填该值，同步补充价格说明。全系区间和落地价仍待补。
- **回归测试**　[首轮检查](https://github.com/Kaga33/safecar-atlas/actions/runs/52108000637)在 [`21f9a03`](https://github.com/Kaga33/safecar-atlas/commit/21f9a032b473c97de5eb76bbe78a0bc7c63033e2) 发现 [safetyViews.test.tsx](../src/utils/__tests__/safetyViews.test.tsx) 把帕萨特过去的气囊数固定为 9。[纯测试 PR #144](https://github.com/Kaga33/safecar-atlas/pull/144) 改用独立样例，分别检查 9 和 10 个气囊的数值及原注提示，保留未知与已核验用例。[检查通过](https://github.com/Kaga33/safecar-atlas/actions/runs/52116887006)后手动合入 [`20a479d`](https://github.com/Kaga33/safecar-atlas/commit/20a479d33ffdd8ecf131709abde22cae88889dd9)。217 个构建文件与修订前逐字节一致。#143 同步该主线，车型数据与首轮提交相同。
- **合入核对**　[#144 主线](https://github.com/Kaga33/safecar-atlas/actions/runs/52117373580)和 #143 两次检查均通过。三车变更为 6 处安全相关、3 处价格字段，逐值对照一致，无专项复核项或硬红线。165 份档案四组校验、类型检查、723 项前端测试和 176 项工作台测试通过。340 项脚本测试中，Linux 跳过的目录联接测试在 Windows 补跑通过。两份 PR 的受检预览和对应主线各 7 项摘要与独立构建一致。合入后 616 个公开文件通过本地归档校验和隔离恢复。
- **官网验收**　主线与三车预览的 217 个构建文件逐字节相同。相对原版仅首页及 3 个脚本变化。线上 155 款公开车的内容和顺序与构建一致，13 个页面地址、5 项构建资源、210 张图片及 7 项条件请求通过。Chromium 320、WebKit 390 和 Firefox 1440 像素视口核对检索、卡片、详情直达、三车对比各列及筛选。M9 未计入全系标配中置气囊。G9 仅匹配 30 万元以上档并标明送测车指导价。未实测实体手机、微信及其他网络节点，未从 EdgeOne 控制台独立核对提交。
- **缓存切换**　发布初期 M9 直达地址和 `/index.html` 短暂返回旧首页，普通链接复查均已更新。已替换的三个脚本地址现返回首页 HTML。按实际响应在三种浏览器隔离模拟，旧详情入口点「刷新重试」可保留直达地址，旧标签页无法打开版本查找时可返回列表再刷新。

### 留待站长复核的两车

- **奇骏**　[2022 年 5 月原站](https://web.archive.org/web/20220516061817/http://www.ciasi.org.cn/resultDetail?id=96)、[8 月同版存档](https://web.archive.org/web/20220810085051/https://ciasi.org.cn/resultDetail?id=96)及[报告第 2 页](https://www.ciasi.org.cn/uploads/files/dfa7c718cb146341dee8afb8be400992.pdf#page=2)均列 2021 款两驱舒适版 DFL6470VTNM2、豪华版 DFL6470VTNM3。[现站](https://www.ciasi.org.cn/products/show-782.html)两版均写 NM3。建议按同期送测资料注明差异，保留争议待机构确认，不能推广到全部市售版本。
- **海鸥荣耀版**　[上市图转载](https://www.ithome.com/0/753/918.htm)提到标配 4 个气囊，未逐版列明前排座椅侧气囊。2024 荣耀版各配置气囊总数及前排座椅侧气囊均待核实。旧档多处断言高配只有 4 个，须逐项更正。两车均未纳入 #143 或本次 UNI-V 修订。仓外逐车预览和四组校验通过。已按主线 `2b64f27` 分别复查奇骏 3 处、海鸥 6 处建议，原值和差异均未变。奇骏与海鸥涉及现有报告文字，均触发 `REPORT_CHANGED`，须分别走[站长专项复核](development/approvals.md)。

## 2026-12-27 银河 E5 安全带逐版核对

**已上线。** [#142](https://github.com/Kaga33/safecar-atlas/pull/142) 以 [`c2ca429`](https://github.com/Kaga33/safecar-atlas/commit/c2ca429a4e9d70716e876d2e6fd31cf32b5fdd38) 通过[必需检查](https://github.com/Kaga33/safecar-atlas/actions/runs/52098153073)，锁定该提交手动合入 [`f6f1f25`](https://github.com/Kaga33/safecar-atlas/commit/f6f1f2598b5c431f056cd6fc4927b4b3f11b4c87)。[主线检查](https://github.com/Kaga33/safecar-atlas/actions/runs/52098642260)通过，合入文件树与受检版本一致。基于 `526473b` 核对[银河 E5 档案](https://www.safecar.dpdns.org/?car=geely-galaxy-e5-2024)。原文将前排写为火药预紧限力并配动态锁舌，缺少全系及机构依据。后排两侧「仅限力、无预紧」与四个版型的原厂表冲突，后排无动态锁舌和中座为普通三点式均缺少对应资料。

- **有明确标记的版型**　[初款原厂表第 1 至 3 页](https://web.archive.org/web/20261013235659/https://www.geely.com/-/media/project/web-portal/parallel-car/e5/geely-galaxy-e5-specification-table.pdf#page=2)及[上市期](https://web.archive.org/web/20240804014751/https://www.galaxy-geely.com/E5)至[次年 6 月](https://web.archive.org/web/20250605003852/https://www.galaxy-geely.com/E5)九期完整表一致。[2026 款上市期](https://web.archive.org/web/20250724123316/https://www.galaxy-geely.com/E5)至[2026 年 8 月](https://web.archive.org/web/20260830160625/https://www.galaxy-geely.com/E5)四期表也一致。初款 530 km 和 2026 款 610 km 各自的探索+版、星舰版，均明确列配前排和后排两侧预紧限力安全带。两批的启航版、探索版和远航版对应组合均标「—」，单项机构未明。上市前简表缺行，未计入。
- **证据边界**　[全新银河 E5](https://www.galaxy-geely.com/quanxinE5) 的 530、550、635 km 六版只列前排安全带未系提醒，不能据此判断预紧或限力，也不沿用旧款结论。欧规 EX5、后排两侧和组合项目均不得外推到其他市场、座位或单项功能。
- **修订范围**　仅改 `geely-galaxy-e5-2024` 的[前后排安全带](development/catalog.md)共 8 个字段。两排说明分别写明上述四版的适用座位，其余 12 版待核实。整车前后排类型均改为「待核实」，动态锁舌（DLT）均为未知。预紧机构与后排中座待核实。不加全系后排预紧标签，保留其他标签、待核验状态、报告及价格。未改工作台或真人稿件。
- **本地验证**　数据差异检查为 `PASS`，8 处 `SAFETY`，无专项复核项或硬红线。165 份档案四组校验、类型检查、构建和 721 项前端测试通过。Chromium 320、WebKit 390、Firefox 1440 像素视口核对卡片、详情、直达链接和对比各列。全系后排预紧筛选及 DLT 检索均不误收银河 E5。
- **合入核对**　两次 CI 均为 `PASS`，各 7 项文件摘要与独立构建一致。合入前后 217 个构建文件逐字节一致。340 项脚本测试中，Linux 跳过的目录联接测试在 Windows 补跑通过。176 项工作台测试通过。616 个公开文件通过归档校验和隔离恢复。
- **官网验收**　回读 155 款公开车型，前后排各自列明的四个版本与原厂配置表相符，旧说法已移除，其他字段和顺序未变。三种浏览器核对检索、卡片、详情、[三车对比](https://www.safecar.dpdns.org/?compare=toyota-camry-2024,vw-tharu-xr-2027,geely-galaxy-e5-2024)及筛选。后排预紧筛选把银河 E5 列入资料不足提示，不计作符合条件。11 个页面地址、5 份构建资源、210 张图片及 7 项条件请求通过。未实测实体手机、微信和其他网络节点，未从 EdgeOne 控制台独立核对提交。
- **旧页面**　已替换的三个旧脚本地址返回首页 HTML。按该响应在三种浏览器隔离模拟，旧详情入口可点「刷新重试」保留直达链接，已打开的旧页如无法进入版本查找，可返回列表后刷新。

## 2026-12-27 初款银河 E5 选购提示专项复核

**已上线。** 站长复核了 [#139](https://github.com/Kaga33/safecar-atlas/pull/139) 的最新提交 [`0982a32`](https://github.com/Kaga33/safecar-atlas/commit/0982a323103903cff784945a50252c1aceca29a8)。按[专项复核规则](development/approvals.md)为该提交添加 `maintainer-approved-high-risk` 标签，[必需检查](https://github.com/Kaga33/safecar-atlas/actions/runs/52091773863)通过后锁定该提交，手动合入 [`526473b`](https://github.com/Kaga33/safecar-atlas/commit/526473b3a79f8bd5f79b30470f9a2b7354dfee64)。合入文件树与受检版本一致，[主线检查](https://github.com/Kaga33/safecar-atlas/actions/runs/52092343429)通过。

基于 `d8b997f`，仅修订 `geely-galaxy-e5-2024` 的一句话总结、版本建议、第一条「买前留意」和 Euro NCAP 报告的国产版差异说明。第二条提醒、送测信息、分数、原报告、车价字段、硬件、标签及待核验状态均保留。安全带另见[逐版核对](#2026-12-27-银河-e5-安全带逐版核对)。本次未操作团队工作台、协作目录、原库和真人稿件。

- **依据**　[吉利银河首发期原表存档](https://web.archive.org/web/20240804014751/https://www.galaxy-geely.com/E5)和[次年 6 月存档](https://web.archive.org/web/20250605003852/https://www.galaxy-geely.com/E5)的 AEB-P 与 ACC 两行中，440 km 启航版为「—」，440 km 探索版及 530 km 远航版为限时赠送，530 km 探索+版及星舰版为常规配备。[原厂配置表存档](https://web.archive.org/web/20261013235659/https://www.geely.com/-/media/project/web-portal/parallel-car/e5/geely-galaxy-e5-specification-table.pdf#page=2)第 1 页列出版型和 ACC，第 2 页列出 AEB-P 和气囊。原 PDF 直链已失效。已读[首发权益](https://dm30webimages.geely.com/GeelyPromotion/AYINHE/E5/2024/0802/qy.m2.jpg)、[11 月权益](https://dm30webimages.geely.com/GeelyPromotion/AYINHE/E5/2024/qy/1031m.jpg)和[次年 6 月权益](https://dm30webimages.geely.com/GeelyPromotion/AYINHE/E5/2025/qy/0604m.jpg)。三期「升舱礼」均列明探索版、远航版可享 L2 驾驶辅助，分别要求支付大定定金、大定并锁单、在指定日期提车。单项配置以同期表格为据，不外推到后续 530/610 km 车型或任意订单。
- **报告适用范围**　[Euro NCAP](https://www.euroncap.com/assessments/geely/ex5/1136/)列明送测车为左舵 EX5 Pro，注明中置气囊和自动紧急制动。[EX5 救援图第 1 页](https://euroncaprescuesheets.blob.core.windows.net/rescuesheets/GEELY/GEELY_EX5__SUV_2024_5d_Electric_EN.pdf#page=1)标出 7 个气囊。国内初款配置表列出前排正面、前排侧面及两侧气帘共 6 个，未列前排中置气囊。[吉利说明](https://newsroom.geely.com/geely-ex5-euro-ncap-ancap-ratings)提示不同市场配置可能有差异。删除关于欧规全系配齐辅助驾驶功能和国内取消配置的推断。
- **本地验证**　相对 `d8b997f` 只有一车四处文字变化和本交接。165 份档案四组校验、类型检查、构建及 721 项前端测试通过。在 Chromium 320、WebKit 390 和 Firefox 1440 像素视口对照主线与候选，核对新版卡片摘要、展开后的完整提示、详情直达及两车和三车对比。未实测实体手机或微信。
- **合入核对**　两次 CI 均为 `PASS_MANUAL_REVIEW`，三处 `SAFETY`，仅报告差异说明触发 `REPORT_CHANGED`，无硬红线。两次 CI 的 7 项摘要与独立重建一致，合入前后两次构建的 217 个文件逐字节一致。Linux 跳过的目录联接测试在 Windows 补跑通过。616 个公开文件通过归档校验和隔离恢复。
- **官网验收**　[车型详情](https://www.safecar.dpdns.org/?car=geely-galaxy-e5-2024)及[三车对比](https://www.safecar.dpdns.org/?compare=toyota-camry-2024,vw-tharu-xr-2027,geely-galaxy-e5-2024)已更新。核对公开的 155 款车型，四处文字与批准稿一致，旧文已移除，其他字段和顺序未变。11 个页面地址、5 份构建资源和 210 张图片的内容、类型、缓存与安全响应头均通过，7 项条件请求均返回 304。Chromium 320、WebKit 390、Firefox 1440 像素视口从官网检索、展开提示、查看详情及两车和三车对比，核对了第三列和版本查询。未实测实体手机、微信或其他网络节点，未从 EdgeOne 控制台独立核对部署提交。
- **旧页面恢复**　切换后，已替换的 3 个旧脚本地址返回首页 HTML。按实测响应在上述三种浏览器隔离模拟，旧详情入口可点「刷新重试」保留车型直达链接。已打开的旧页若无法进入「按版本查找」，可返回车型列表，刷新后重新打开。

## 2026-12-27 工作台送审前核对

**第 23 版已上线。** [#141](https://github.com/Kaga33/safecar-atlas/pull/141) 的[必需检查](https://github.com/Kaga33/safecar-atlas/actions/runs/52055059122)通过后，锁定 `d127a8d` 手动合入 [`d8b997f`](https://github.com/Kaga33/safecar-atlas/commit/d8b997f0edf7610013494bbc6b072025a1986559)。合入树与受检提交一致，[主线检查](https://github.com/Kaga33/safecar-atlas/actions/runs/52055444140)通过。两次 CI 的 7 项摘要与独立重建一致，616 个公开文件通过归档校验和隔离恢复。

基于 `dd0b33a`，沿用协作目录 `cac17ba`。站长以编辑身份投稿时，表单提示哪些改动超出编辑代审范围。保存后打开原稿可见同车相关提醒。发布前遇到原车变化、主线新增核验或原图变化时，分别说明复核原因。未增加拦截、合并稿件或扩大权限。上线前的工作台基线为[第 22 版](#2026-12-27-团队工作台逐条修订买前留意)。

- **分工建议**　同一作者、同一批依据的同车常规修改可在送审前写进一稿，按整稿独立审核。两份已采纳稿即使字段不同，一份先上线后另一份也可能不再匹配整车。保留各自原稿，逐项复核，不拼接采纳记录。报告修正仍单独办理。见[工作台一键发布](development/team.md#工作台一键发布)。
- **目录核对**　离线对比 165 份整车，8 份有变化，211 处原图引用对应的文件均未变。模拟价格备注有 139 份可进入公开范围核对，另有 14 份原已核验、10 份停售、第六代荣放新增核验、英仕派检索词已变。另按英仕派已收录的检索词模拟回读，能识别已上线。结果不代表真实稿件获准发布。
- **本地验证**　721 项前端、340 项脚本、176 项本机后端测试及四组目录校验通过。隔离环境用 Chromium 320、WebKit 390、Firefox 1440 像素视口核对合成稿的保存重开、禁止自审、超范围拒绝、撤回恢复和独立采纳。主站 217 份文件、手机入口 4 份文件、4 份迁移与基线逐字节一致。未实测实体手机或微信。
- **上线验收**　北京时间 12:22 第 23 版承接全部流量，保留原协作目录、原库、10 个绑定、原有代审范围和第 22 版回退包。原入口及手机入口各 5 份文件、缓存、安全响应头、登录跳转和回调核对通过。匿名读会话、成员、已采纳列表均为 401。官网 7 个页面地址、5 份资源及 210 张图片回读一致。未登录真人账号或操作真实稿件。
- **原库核对**　首次准备上传时恢复标记前移，已在上传前暂停并重新核对。该时段的延迟统计显示 35 次读查询、0 次写查询，抽查 11 个历史时间点均指向同一恢复点。[平台说明](https://developers.cloudflare.com/d1/reference/time-travel/#bookmarks)列出可能的维护因素，具体原因未确定。复查后上传和切换前后标记一致。两次上线前核对和上线后核对均确认 10 张持久表、441 条记录与既有加密备份逐字节一致，附件及隔离恢复通过。2 份未结稿未锁定，临时上传为零，8 条稿件回执和 7 条问卷回执仍匹配。未迁移或回写数据库。
- **暂缓事项**　当时保留[两份未结稿](#2026-12-27-恢复标记和两份未结稿)。当前状态见[最新核对](#2026-12-28-工作台稿件与四组资料核对)。速腾 S 暂不投稿。

## 2026-12-27 团队工作台逐条修订买前留意

**第 22 版已上线。** [#138](https://github.com/Kaga33/safecar-atlas/pull/138) 的[必需检查](https://github.com/Kaga33/safecar-atlas/actions/runs/52035945040)通过后，锁定 `b9ee96a` 手动合入 [`dc0f68f`](https://github.com/Kaga33/safecar-atlas/commit/dc0f68f318af0f1d40e1a2b4af8447749cd82c79)。合入树与受检提交相同，[主线检查](https://github.com/Kaga33/safecar-atlas/actions/runs/52036427236)通过。两次检查的 7 项摘要与独立重建一致。613 份公开文件通过隔离恢复。

基于 `4861e40`。已有车型的「版本差异与选购建议」可逐条修改和恢复「买前留意」，站长核对每条原文和建议后再整单决定。只允许原有位置，禁止增删、移位、重复和空白。恢复后需手动保存。未扩大代审、报告发布或本机导入范围。规则见[车型修订](development/team.md#车型修订的未保存输入)。

- **本地验证**　新增前端 7 项、脚本 2 项回归，覆盖原值恢复、逐条审核、公开范围与字节级差异。类型检查、699 项前端测试、主站、工作台和手机入口构建及四组校验通过。正式目录和图片无修改。
- **隔离演练**　原协作目录 `cac17ba` 配合本地 D1 合成稿，Chromium 320、WebKit 390 和 Firefox 1440 像素视口分别验证两条修改、恢复一条、保存重开、送审、独立采纳。发布服务未配置时不能发布。另用模拟仓库核对单条候选和官网回读，检查未完成、提交不匹配和重复发布均被阻断。
- **线上验收**　北京时间 09:20 第 22 版承接全部流量，保留第 21 版回退包、原协作目录、原库、10 个绑定和原手机入口。两个工作台入口各 5 份文件、安全响应头、缓存和登录跳转核对通过。匿名访问会话、成员和已采纳列表均返回 401。主站 217 份构建文件与上版一致，官网 7 个页面地址、5 份资源和 210 张图片回读通过。未在生产环境实操真人稿件，未实测实体手机和微信。
- **数据库核对**　首次上传前因当前恢复标记前移暂停，重读 10 张持久表后再上传。切换前后标记一致。共 441 条记录与既有加密备份逐字节一致，隔离恢复与附件核对通过。未完成上传为零，两份未结稿未锁定，8 条稿件和 7 条问卷回执仍匹配。[平台说明](https://developers.cloudflare.com/d1/reference/time-travel/#bookmarks)提到内部维护也可能使标记前移。期间抽查 10 个指定时间点返回同一恢复点，4 个重复查询稳定。未确定本次变化的具体原因。未迁移、回灌或切换协作目录。

## 2026-12-27 主站历史落地价与手机对比

**已上线。** [#137](https://github.com/Kaga33/safecar-atlas/pull/137) 的[必需检查](https://github.com/Kaga33/safecar-atlas/actions/runs/52017146011)通过后，锁定 8b29e30 手动合入 [4861e40](https://github.com/Kaga33/safecar-atlas/commit/4861e40877e703f15fe096f807922c1eb39fd797)。合入树与受检提交相同，[主线检查](https://github.com/Kaga33/safecar-atlas/actions/runs/52017677631)通过。两次检查的 7 项文件摘要与本地重建一致，613 个公开归档文件通过隔离恢复和四组校验。正式目录与图片零差异。

基于 `fab3909`。哈弗 H6 经典版的卡片、详情与对比直接显示「历史落地约 10–11 万」，记录指导价仍为 12.19 万元。只按原注明确的落地价限定识别，保留完整价格备注。手机对比中的「优」与指导价标题同排，金额使用整列宽度。价格筛选、排序与判优条件不变。未改正式车型、图片或团队工作台。

- **本地验证**　3 项新增测试在修复前失败，修复后前端 692 项全部通过，类型检查、构建和目录四组校验通过。逐项比对 165 份档案，只有 H6 的参考落地价文字变化。
- **界面核对**　Chromium、WebKit、Firefox 在 5 种视口检查卡片、详情、两车及三车对比。对有参考落地价的 20 台在售车做 360 组浏览器、宽度与车型组合检查，金额及单位均在同一行。另核对 24 种宽度下 H6 在前两列的表现。
- **官网验收**　[H6 直达](https://www.safecar.dpdns.org/?car=haval-h6-classic-2024)与[三车对比](https://www.safecar.dpdns.org/?compare=haval-h6-classic-2024,toyota-camry-2024,vw-tharu-xr-2027)回读新版。Chromium 320、WebKit 390、Firefox 1440 像素视口分别从官网检索、开合备注、查看详情和对比。在两种移动模拟环境下，切至第 3 台后，星瑞的「优」标记、指导价和落地价均显示完整。7 个页面地址、5 个构建资源和 210 张图片的内容、缓存与安全响应头核对通过。实体手机、微信内置浏览器和其他网络节点仍待实测。

## 2026-12-27 主站紧凑车型卡片与钢材展示

**已上线。** [#140](https://github.com/Kaga33/safecar-atlas/pull/140) 的[必需检查](https://github.com/Kaga33/safecar-atlas/actions/runs/52041871838)通过后，锁定 `d9c8bc4` 手动合入 [`dd0b33a`](https://github.com/Kaga33/safecar-atlas/commit/dd0b33a0879c15e67e4e27e93e5322c82a2ab34d)。合入树与受检提交相同，[主线检查](https://github.com/Kaga33/safecar-atlas/actions/runs/52042299931)通过。两次 CI 的 7 项摘要与隔离环境的 LF 检出构建一致。616 个公开文件通过隔离恢复和四组校验。

基于 `dc0f68f`。目录与版本查询的原车档案共用[卡片摘要](../src/components/CarCard.tsx)和[响应式布局](../src/components/CarCard.css)。硬件分四格，安全带类型简写，点击可查看座位和预紧机构原注。买前提醒与选购建议可展开。主站不再单列高强度钢（或钢铝）、热成型钢比例，撤下钢材门槛筛选及对应徽章。原始字段、来源、选购亮点、工作台和正式车型数据均保留。

- **本地验证**　[卡片回归](../src/utils/__tests__/carCards.test.tsx)与[详情、筛选和对比](../src/utils/__tests__/safetyViews.test.tsx)覆盖原注更新、配置例外与历史标签隔离。前端 709 项、类型检查、主站构建和四组验收通过。目录护栏仅提示 Windows 检出换行差异，前后车型数据构建文件逐字节相同。
- **界面核对**　Chromium、Firefox、WebKit 各 15 种宽度（320 至 1440 像素），覆盖全部 155 台在售档案。未发现横向溢出、同排栏目错位或卡片按钮小于 44 像素。复测价格与配置说明、版本查询内层返回、报告切换、搜索和三车对比。Chromium 下逐车对照详情和 226 个报告页签，排除本次撤下的两项比例与标签后，正文、链接、图片引用和配置项一致。
- **官网验收**　[主站](https://www.safecar.dpdns.org/)的 7 个页面地址、5 个构建资源和 210 张图片通过内容、缓存与安全响应头核对。Chromium 320、WebKit 390 和 Firefox 1440 像素视口分别完成筛选、展开说明、报告切换、三车对比和搜索。另在 3 档宽度核对 155 张线上卡片，5 台保留历史钢材标签的车均不再显示比例栏或门槛徽章，编辑原文仍可检索。实体手机、微信内置浏览器及其他网络节点未实测。
- **并行事项**　合入时银河 E5 文案在独立 [#139](https://github.com/Kaga33/safecar-atlas/pull/139)。当时无文件冲突。后续进展见[专项复核](#2026-12-27-初款银河-e5-选购提示专项复核)。该次主站更新未操作数据分支、工作台或真人稿件。

## 2026-12-27 团队工作台侧气帘形态还原

**第 21 版已上线。** [#136](https://github.com/Kaga33/safecar-atlas/pull/136) 的[必需检查](https://github.com/Kaga33/safecar-atlas/actions/runs/52002981465)通过后，锁定 `9d1b290` 手动合入 [`fab3909`](https://github.com/Kaga33/safecar-atlas/commit/fab3909f55b1258a652f392416912fb1d46041ac)。合入树一致，[主线检查](https://github.com/Kaga33/safecar-atlas/actions/runs/52003490568)通过。两次检查的 7 项文件摘要与本地重建一致，613 个归档文件通过隔离恢复和四组校验。

基于 `0cdaf42` 修复已有车型修订。原档没填形态时，选回「形态待核实」不再留下会阻断发布的显式 `unknown`。旧稿可点「恢复原值」再手动保存。若原档有值，按原值恢复。标配状态和备注单独保留。形态和标配都回到原值且无冲突时，撤销关联的标配气帘标签移除建议。短气帘仍禁止标配标签。

- **本地验证**　使用原协作目录 `cac17ba` 和隔离合成稿，Chromium、WebKit、Firefox 分别验证下拉选回、按钮还原、旧稿先保存其他项再还原，均核对了保存后重开和待审只读。未登录真人账号，未实测实体手机或微信。
- **发布保护**　隔离演练中，未独立采纳和明确以未核实值覆盖原车配置均被拦截。撤销形态建议后，合成候选只包含预期的备注修改。未变更审核或发布权限。当时保留[两份未结稿](#2026-12-27-恢复标记和两份未结稿)及意见。
- **线上验收**　北京时间 04:29 回读第 21 版承接全部流量，保留第 20 版回退包、原协作目录 `cac17ba`、原库和 10 个绑定。服务端仅静态资源文件名变化。两入口各 5 个文件、缓存、安全响应头、登录跳转及回调核对通过，匿名读会话、成员和已采纳稿均为 401。官网 7 个页面地址、5 个资源和 210 张图片回读一致。
- **数据核对**　首次上传前因恢复标记前移暂停，确认第 20 版仍为最新，重读全部持久记录并复验加密备份后继续。04:09 至 04:26 的 8 个指定时间点对应同一历史恢复点，复查其中 4 个结果稳定。标记前移的具体原因未确认。切换前后恢复标记相同，10 张持久表共 441 条记录逐字节一致，未完成上传为零，2 份未结稿均未锁定，8 条稿件回执和 7 条问卷回执仍匹配。未执行线上恢复。
- **查询统计**　北京时间 03:54 至 04:32 前，同库整段、按小时、按分钟及以 04:28 分段求和均为 140 次读查询，写查询和写入行均为零，与四次完整比对和四次结构、行数核对相符。较早截至 04:30 的整段统计与按分钟求和曾相差一次读取，未据此推断标记变动原因。

## 2026-12-27 工作台第 20 版已上线

[#135](https://github.com/Kaga33/safecar-atlas/pull/135) 基于 `56468c6`。[PR 检查](https://github.com/Kaga33/safecar-atlas/actions/runs/51997880724)通过后，锁定 `94496f6` 手动合入 [`0cdaf42`](https://github.com/Kaga33/safecar-atlas/commit/0cdaf427569b243e214a05cb3dbbd6409c73959f)。合入树与受检提交一致，[主线检查](https://github.com/Kaga33/safecar-atlas/actions/runs/51998271208)通过。两次 CI 的 7 项文件摘要与本地重建一致。613 个归档文件通过隔离恢复与四组校验。

- **如何核对**　「已采纳」只表示审核通过。站长可分别查看本页匹配的历史回执数和登记时有收录的份数。普通稿请看原稿「官网发布」。[英仕派](#2026-12-27-首次真人发布验收)已上线，无需再次发布。禁止自审、确认公开范围、发布前检查和站长手动发布均保留。
- **线上更新**　北京时间 03:45 回读第 20 版承接全部流量。保留第 19 版回退包、原协作目录 `cac17ba`、原库、10 个绑定和手机入口。后端打包内容仅更新静态资源文件名。未改迁移、成员权限、GitHub App 或分支保护。未启用逐项登记，未写历史回执。
- **数据核对**　上传前遇到一次数据库恢复标记前移，暂停后重新读取完整持久表并验证加密备份。前移原因未确认。切换前后 10 张持久表共 441 条记录逐字节一致，隔离恢复通过。未完成上传为零。原目录的 1 份草稿、1 份待审稿可继续办理，8 条稿件回执和 7 条问卷回执仍匹配。两张从未挂稿的成图原样保留。
- **验收范围**　两个工作台入口各回读 5 个文件并核对缓存、安全响应头、登录跳转 303 和回调地址。匿名访问会话、成员列表及已采纳稿均返回 401。合入后官网 7 个页面地址、5 个资源、210 张图片全部核对一致。角色和发布操作使用隔离环境验证。第 20 版未用真人账号重新登录，未实测实体手机或微信。

### 2026-12-27 恢复标记和两份未结稿

- **恢复标记**　部署前与部署后各观察到一次当前标记前移。北京时间 03:30 至 03:54 前，同库 [D1 统计](https://developers.cloudflare.com/d1/observability/metrics-analytics/)按分钟汇总及整段回查一致，177 次读查询，写查询、写入行均为零。03:37 至 03:51 共 10 个指定时间点对应同一历史恢复点，重复查询其中 4 个时间点结果稳定。第二次前移后重读 10 张持久表，441 条记录与加密备份逐字节一致，隔离恢复通过。未执行线上时间回退。
- **判断与处理**　[Cloudflare 说明](https://developers.cloudflare.com/d1/reference/time-travel/)实例重启或存储检查点也能推进当前标记。现象与平台维护一致，具体事件未证实。无需修库。继续保留切换前的校验，标记变化时核对写入、结构、持久内容、上传和恢复结果，不能只看标记或记录数。
- **当时的未结稿**　核对时两份仍在原目录，未代为改稿、送审、开审、退回、采纳或发布。草稿缺依据，拟收窄到可核实的气囊说明。已核验车型待审稿含图文，建议独立审核人退回补证。具体差异、来源、图片复核和建议文字仅在仓外留存。
- **表单排查**　第 20 版中，原车省略 `hardware.airbags.curtainType` 时，选过形态再选「形态待核实」会留下显式 `unknown`，送审格式校验放行，发布前校验阻断。已在三种浏览器引擎隔离复现，处理见[形态还原](#2026-12-27-团队工作台侧气帘形态还原)。无需撤销重建原稿。

## 2026-12-26 工作台一键发布（第 19 版已上线）

[#133](https://github.com/Kaga33/safecar-atlas/pull/133) 以 `67589d0` 为基线。[PR 检查](https://github.com/Kaga33/safecar-atlas/actions/runs/51965875108)通过后，锁定 `483047c` 手动合并至 [`4f5d15c`](https://github.com/Kaga33/safecar-atlas/commit/4f5d15c1cda95eaa1933d66d5d2df7ade31642dc)。合入树与受检提交一致，[主线检查](https://github.com/Kaga33/safecar-atlas/actions/runs/51966315470)通过。仅改团队工作台、测试和说明。正式车型、图片、主站代码、CI 和协作库结构未改。

- **站长操作**　按[工作台一键发布](development/team.md#工作台一键发布)打开已采纳的原稿，核对来源和差异。勾选后才会在公开仓库准备单独的数据 PR。检查通过后站长点「发布到官网」手动合并。任何作者均不能自审。编辑不能发布，后台不自动合并。
- **范围**　先用于已有待核验车型的可公开字段。已核验车更正、展示图、新车、报告和版本继续专项复核。检查失败、版本有变、页面中断时先核对进度。主线收录、官网实际显示和历史逐项登记分开处理。保留原协作目录 `cac17ba`、原库和手机入口。
- **本地验收**　两套类型检查、676 项前端、336 项脚本、176 项本机后端及四组目录校验通过。构建主站、两套团队目录和手机入口。主站 217 个文件、原目录车型脚本、4 份迁移和手机入口包与上一版一致。
- **隔离演练**　用打包后的 Worker 在本地 workerd 运行，隔离账号、数据库和模拟 GitHub 响应。站长自审、编辑发布、旧修订、未过检查和错误提交均被拦截。Chromium、WebKit、Firefox 验证英仕派原 7 词追加 1 词、重新打开、手动发布及新旧官网构建回读。未下载文件，4 次修订不变，未写历史回执。此项不计入真实验收。
- **备份与核对**　准备期间两次遇到数据库恢复标记前移，均暂停部署，重新读取 10 张持久表。441 条记录与原备份逐字节一致，标记变化原因未确定。加密备份和内存恢复通过，未完成上传为零。英仕派第 4 次修订仅改 `keywords`，四组校验通过，无硬阻断和人工复核项。
- **正式部署**　北京时间 12 月 26 日 23:57 回读第 19 版承接全部流量。保留第 18 版回退包、9 个原绑定、原协作目录、原库及网关。切换前后恢复标记、表结构和记录数一致。仅新增发布应用机密。GitHub 确认只安装到本仓，内容和 PR 读写、检查和元数据只读。已用应用的只读令牌核对主线、原目录历史、车型原文、文件树和必需检查。分支保护未改。
- **入口验收**　两个工作台入口各核对 5 个文件、缓存、安全响应头、匿名会话 401、登录 303 和回调。截至工作台切换完成，官网首页和 5 个资源未变。

### 2026-12-27 首次真人发布验收

- **投稿与检查**　英仕派由站长本人投稿，另一名编辑开审并采纳。北京时间 00:02，工作台从第 4 次修订创建独立[数据 PR #134](https://github.com/Kaga33/safecar-atlas/pull/134)，无手动文件交接。对照 `4f5d15c` 和 `70c9439`，唯一变化是给 `honda-inspire-2023` 的原 7 个关键词末尾追加「东风本田英仕派」。目录保护报告为 1 项 `FIELD`。保留车型 ID、两份历史报告、图片和待核验状态。
- **站长发布**　[PR 检查](https://github.com/Kaga33/safecar-atlas/actions/runs/51972257917)通过后，站长本人在原稿点「发布到官网」。00:15 合入 [`56468c6`](https://github.com/Kaga33/safecar-atlas/commit/56468c639e8f4651661e90f3bd0202ee094a9763)，合入树与受检提交相同，[主线检查](https://github.com/Kaga33/safecar-atlas/actions/runs/51973837827)通过。未开启自动合并。主线 613 个项目文件完成仓外备份与隔离恢复，四组校验通过。
- **真实验收**　Chrome 重新打开原稿，显示「已在官网核对」和 #134，重复发布按钮已消失。从原稿可打开[官网详情](https://www.safecar.dpdns.org/?car=honda-inspire-2023)。实测「英仕派」「本田英仕派」「东风本田英仕派」「本田 英仕派」「东风本田 英仕派」均只命中待核验区的 `HD-INSPIRE-23`。官网 7 个页面地址、5 个资源、210 张图片均返回 200，内容、类型、缓存和安全响应头通过。另用相同构建验证 Chromium、WebKit、Firefox 下的检索、展开、图片和详情，未实测实体手机或微信。
- **历史回执**　发布后原库 10 张持久表的 441 条记录与备份逐字节一致，4 条投稿修订保留，未写历史回执。第 19 版列表的「收录待核对」不能说明官网尚未更新。独立核对官网进度请看原稿「官网发布」区域。原协作目录有 1 份草稿、1 份待审，直接切换会锁住两份。暂不切换，逐项登记仍关闭。
- **隔离验证**　用合成账号、内存库和正式提交构建验证回执。相同目录、开关关闭、摘要不符、无权限、修订不符或重复登记均被拦截。仅在模拟换目录并启用对应摘要后可登记一次，原 4 条修订不变。该演练未写入线上库。

### 2026-12-27 目录与回执核对

[#135](https://github.com/Kaga33/safecar-atlas/pull/135) 上线前核对了两个目录对在编、待审和已采纳稿的影响。以下对账使用英仕派发布前后核对一致的加密备份。没有切换目录或修改线上记录。

- **目录影响**　在只读内存副本上比较 `cac17ba` 和 `56468c6`。直接切换会锁住 1 份草稿和 1 份待审稿。两车原档及引用图片均未变，可在原目录继续办理。原目录匹配的 8 条稿件回执和 7 条问卷回执在新目录下均不匹配，历史行保留。上传中的分段为零，另有 2 张已传完但未被任何修订引用的图片，继续保留。
- **核对范围**　原目录 7 份已采纳稿中，英仕派已完成官网核对，其余 6 份需单独复核。5 份已有车型修订共涉及 23 个字段，9 项与官网相同，其中 2 项在相应原稿首次保存前已合入。4 张图与官网像素相同但图注有改动。两份新车申请不按名称关联。具体内容仅在仓外留存，未认定署名或代填回执。
- **工作台与检查工具**　[协作列表](../src/workbench/components/TeamDesk.tsx)分开显示审核结果、匹配回执总数及登记时有收录的份数。实际发布进度仍看原稿。含展示图等专项稿另作说明。[换目录检查](development/team.md#协作列表与恢复演练)新增按摘要分组的回执数和从未挂稿的成图数。权限、登记条件及阻断规则均未改动。
- **验证**　两套类型检查、681 项前端、338 项脚本、176 项本机后端、四组目录校验及四种构建通过。Chromium、WebKit、Firefox 用合成账号核对在编、待审和已采纳入口。15 份模拟已采纳稿匹配 8 条回执，4 条登记时有收录，重新打开只查询进度。统一换行后重建，主站 217 个文件逐字节一致。两套工作台 Worker 只变更静态资源文件名清单，车型目录、迁移和手机入口不变。
- **下一步**　操作前刷新原稿。由原作者补充草稿依据并决定送审，由非作者且有权限的审核人处理待审稿。保留原目录和旧回执，换目录前须重新核对停写、备份、未结稿、图片与回执。切换及启用逐项登记仍须单独授权。

## 2026-12-26 禁止自审，独立采纳后由站长发布（工作台第 18 版已上线）

[#132](https://github.com/Kaga33/safecar-atlas/pull/132) 以 `4aa3b83` 为基线。[PR 检查](https://github.com/Kaga33/safecar-atlas/actions/runs/51953628476)通过后，锁定 `86895b6` 手动合并至 [`67589d0`](https://github.com/Kaga33/safecar-atlas/commit/67589d07af45a865b1dc8505f9bdcf6c8652a6f0)。合并树与受检提交相同，[主线检查](https://github.com/Kaga33/safecar-atlas/actions/runs/51954301173)通过。未改正式车型、图片、CI、目录或绑定。当时另存的 H6 历史落地价和手机对比改动已在本次主站修复中复测。

- **真实进度**　只读核对确认本田 INSPIRE 的关键词稿已由站长保存并送审，另一名编辑开审并采纳。只在原 7 项末尾追加「东风本田英仕派」，依据见[本田中国](https://www.honda.com.cn/news/20230329.html)和[中汽测评](https://www.c-ncap.org.cn/evaluation/083d349cd5bc3a7ca7cbef6a9bf3a138)。已确认原稿第 4 次修订符合新条件。第 19 版已沿用原稿完成[首次真人发布](#2026-12-27-首次真人发布验收)，无需重投。
- **第 18 版规则**　任何作者都不能自审。独立采纳后，站长可以处理自己的投稿。服务端核对最新修订、采纳动作和审核人，站长稿还核对同一轮开审或接手记录。编辑权限不变。采纳和导出均不会自动更新主站。
- **隔离演练**　在内存库用合成账号重现第 17 版采纳后不能导出，沿用 `cac17ba` 目录换用本地新版后，Chromium、WebKit、Firefox 导出相同的脱敏文件。仓外独立副本从 `cac17ba` 到 `4aa3b83` 只改一个字段，5 种中文检索各从 0 款变为 1 款，仍归待核验。换用模拟收录目录并单独启用登记后，只能登记一次，4 条原修订不变。以上不计入真实发布。
- **本地验收**　新版独立采纳条件只读匹配真实原稿 1 份。两套类型检查、547 项前端、336 项脚本、176 项本机后端、文档测试及四组车型校验通过。团队两套目录均构建通过，原协作目录车型包、四份迁移、手机入口函数和主站 217 个文件与原版一致。
- **正式部署**　北京时间 21:42 确认 `safecar-team-live` 第 18 版承接全部流量。只升级程序，保留第 17 版回退包、`cac17ba` 协作目录和原库。9 个绑定、运行设置及资源路由一致。两入口前后均核实各 5 个页面与资源文件、缓存和安全响应头、匿名会话 401、登录 303 与回调。另核对官网首页和 5 个资源，未改变。未实测新版真人登录、实体手机或微信内置浏览器。
- **备份与核对**　10 张持久表共 441 条记录已加密备份并完成内存恢复。相对上次备份新增 4 条预期修订，旧记录逐条一致。准备期间两次检测到恢复标记前移，均先暂停并完整复读，持久表与备份逐字节相同，未确定标记变化原因。最终切换前后恢复标记、表结构及记录数一致，未完成上传为零。未迁移、回灌、换目录或启用逐项登记。
- **后续调整**　站长已决定取消普通稿的手动导出，改走上方一键发布流程。第 18 版的隔离导出记录只作此前验收依据。

## 2026-12-26 两款指导价已发布

[数据 PR #129](https://github.com/Kaga33/safecar-atlas/pull/129) 以 [#130](https://github.com/Kaga33/safecar-atlas/pull/130) 的 `63519c4` 为基线。站长确认两款补价后，为 `c448bc9` 添加 `maintainer-approved-high-risk` 标签。[PR 检查](https://github.com/Kaga33/safecar-atlas/actions/runs/51926006042)通过后锁定该提交，手动合并至 [`aa364a4`](https://github.com/Kaga33/safecar-atlas/commit/aa364a4f1261af64c4f33dd6551b1e8f32d95f9b)。合并后的文件与获批版本完全一致，[主线检查](https://github.com/Kaga33/safecar-atlas/actions/runs/51926431742)和官网验收通过。

**价格依据与适用范围**

- [途岳新锐 2027 款](https://www.safecar.dpdns.org/?car=vw-tharu-xr-2027)指导价 **8.99–11.59 万元**。对照[上汽大众配置总览](https://m.svw-volkswagen.com/carconfig/newsummary?customSeriesCode=4f8d6618005ec93a&customSubCode=2027_0)和[选配器](https://m.svw-volkswagen.com/carconfig/newconfigurator?customSeriesCode=4f8ce438023ee218&customSubCode=2027_0)逐款复核，1.5L 三款依次为 8.99、9.99、10.79 万元，300TSI 两款为 10.99、11.59 万元。第五列为 300TSI 百万锐享版。购车建议仅移除两处指导价待补提示，AEB 等项目仍待核。
- [哈弗 H6 经典版](https://www.safecar.dpdns.org/?car=haval-h6-classic-2024)指导价 **12.19 万元**。[长城汽车上市公告](https://www.gwm.com.cn/news/3403454.html)首张长图注明 1.5T，9.59 万元为 2024 年 9 月 10 日至 10 月 31 日的限时权益价。海报未写年款和驱动形式，结合[首录档案](https://github.com/Kaga33/safecar-atlas/blob/053726fbb9b5dc6d099fc673eddb92b296218aef/src/data/cars.json#L262-L279)和[车型参数](https://car.autohome.com.cn/config/spec/69807.html)限定为 2024 款 1.5T 两驱经典版，不外推至 2026 款。原视频及历史参考落地价 10–11 万元保留。

**验收结果**

- 目录四组校验通过，已核验车两条缺价提醒消除。10 项 `VERIFIED_FIELD` 中途岳新锐 6 项、哈弗 4 项，无硬红线。车型 ID、核验信息、硬件、安全标签、报告、署名及图片均未动。团队工作台目录、权限和数据未变。
- 本地两套类型检查、541 项前端、336 项脚本、176 项后端测试和构建通过。PR 与主线 CI 记录的车型数据、首页及 5 个脚本和样式文件的 SHA-256 均一致。仓库 603 个文件通过隔离备份恢复校验。
- 官网 7 个页面地址、5 个脚本和样式地址、210 张图片共 222 项全部返回 200，内容、类型、缓存和安全响应头符合预期。Chromium、WebKit、Firefox 在 320、390、1440 像素宽度下共完成 9 组操作，另完成 9 次两车详情及[对比直达](https://www.safecar.dpdns.org/?compare=vw-tharu-xr-2027,haval-h6-classic-2024)测试。
- 公开 155 款中有 15 款整车已核验，保留 226 条报告关联。10–15 万元档从 23 款增至 25 款，10 万内从 3 款增至 4 款。途岳新锐的指导价区间跨两档，不能将各档数量直接相加。当时缺价列表从 3 款减至 1 款。小鹏 G9 的送测车指导价已由 [#143](#2026-12-27-帕萨特-pro问界-m9-气囊与小鹏-g9-送测价) 补入。

**当时的显示限制**　补价时需展开哈弗卡片的价格备注才能看到历史限定，后续见[主站历史落地价与手机对比](#2026-12-27-主站历史落地价与手机对比)。此次补价不计入团队真人投稿发布验收。

## 2026-12-26 六阶段进度

以 [#126](https://github.com/Kaga33/safecar-atlas/pull/126) 的 `07f5a70` 为起点。[#127](https://github.com/Kaga33/safecar-atlas/pull/127) 已合入 `2937f94`，[主线检查](https://github.com/Kaga33/safecar-atlas/actions/runs/51918165162)通过。工作台升级未改正式车型、图片或主站界面。

| 阶段 | 已核实情况 | 尚待处理 |
| --- | --- | --- |
| ① 主站验收 | #130 的主站改动、[#129 补价](#2026-12-26-两款指导价已发布)、[#134 英仕派检索词](#2026-12-27-首次真人发布验收)、[#137 历史落地价与手机对比](#2026-12-27-主站历史落地价与手机对比)、[#140 紧凑卡片](#2026-12-27-主站紧凑车型卡片与钢材展示)、[#139 银河 E5 选购提示](#2026-12-27-初款银河-e5-选购提示专项复核)、[#142 银河 E5 安全带](#2026-12-27-银河-e5-安全带逐版核对)、[#143 三车修订](#2026-12-27-帕萨特-pro问界-m9-气囊与小鹏-g9-送测价)、[#145 长安 UNI-V](#2026-12-27-长安-uni-v-送测版本与-aeb-提示)和 [#146 凯美瑞](#2026-12-28-第九代凯美瑞撤图与前排假人评分)均已上线。主线构建与官网回读通过 | 实体手机、微信和其他网络节点仍待测 |
| ② 团队升级 | [第 23 版](#2026-12-27-工作台送审前核对)已全量生效。按[只升级程序](development/team.md#只升级工作台程序)保留原协作目录 `cac17ba`、原库、手机入口和单仓发布应用。两个入口已回读。真人登录最近一次验收在第 19 版 | [最新只读核对](#2026-12-28-工作台稿件与四组资料核对)仍有 1 份草稿，原待审稿已采纳。不得直接换目录 |
| ③ 真实发布 | [英仕派](#2026-12-27-首次真人发布验收)已完成第 1 次真人投稿、独立采纳、站长发布和官网回读。下一份来源补充仅作仓外准备和隔离演练，未创建真实稿件 | [逐项历史回执](#2026-12-27-目录与回执核对)尚未登记。保留原稿，待未结稿妥善处理并单独获准换目录和启用后再核对 |
| ④ 历史资料 | 问卷附件、核对图、编辑上传及公开图库已分开对账。已收录图片不重复计入 | 未挂稿的图保留。逐项确认展示许可、适用车型和贡献，旧回执不可推断逐项采纳 |
| ⑤ 低价车型 | 按 [#154](https://github.com/Kaga33/safecar-atlas/pull/154) 复算，155 款公开车中 119 款只标送测车价格。指导价下限不足 20 万元的 41 款待核验车名单未变 | 其中 23 款只有送测价，见[分批核价](#四组资料的复核范围)。须逐版核实价格和配置，不能把送测价当作全系起价 |
| ⑥ 本机退役 | 已完成 1 次真人发布，保留本机工作台、旧库、附件和历史台账 | 是否退役由站长另行决定，未停用或清理 |

普通修订按[工作台一键发布](development/team.md#工作台一键发布)操作。专项申请见[变更单流程](development/team.md#从团队采纳到本机直出落盘)。旧签批提示和重复输入校验已清理，无需另配本地签批密钥。登录、备份保护、历史库校验及高风险人工复核保留。团队构建与补丁脚本不依赖本机工作台服务。

- #127 本地通过 336 项脚本、176 项本机后端、511 项前端测试、类型检查及各入口构建。合并后 598 个项目文件备份和隔离恢复通过。本机按提交启动自检通过。主站 217 个构建文件与 #126 一致，合并后官网再次回读通过。
- 团队库已做仓外加密备份，以独立提取的持久表与导出记录分别恢复。切换前再逐行核对，切换后结构、记录数、最新修订时间、恢复标记均无变化。程序和页面沿用原车型目录，四份迁移及手机入口函数未改。未重跑迁移、改权限、切换目录或启用逐项回执。
- 历史回执只说明登记当时的收录情况。新发布内容尚未进入协作目录时不得代填回执。实测官网、协调原稿并核对协作目录和回执快照后，再按实际采纳项登记。已验证站长真人登录。实体手机、异机恢复和云端回灌未验证。
- 预算筛选测试原来写死了缺价车数量，补价会导致误报。现按全目录缺价车型逐个核对，并用合成样例验证缺价、跨预算区间、单一价格与上边界。前端 512 项、类型检查及主站构建通过。

## 2026-12-26 主站检索、价格与手机对比

[#128](https://github.com/Kaga33/safecar-atlas/pull/128) 合并到 `dc72c71`，[主线检查](https://github.com/Kaga33/safecar-atlas/actions/runs/51919328305)通过。[主站代码 #130](https://github.com/Kaga33/safecar-atlas/pull/130) 在此基础上整合原先基于 `07f5a70` 的主站改动，保留新版预算测试。以下为代码提交 `ff5f2f6` 的本地验证。合入、主线检查与官网回读结果分别见该 PR 的发布验收记录。

- [车型检索](development/site.md)按 155 款公开车的 653 组写法核对。完整车名连写在主站、版本查询各从漏 43 款降至 0。单搜「碰撞测试」只命中有报告的 147 款。保留 226 条报告关联。明写年款的 163 项[送测配置](development/versions.md)查回原文，修复原先漏掉的 64 项。卡罗拉 L 不再误配锐放的报告。
- 128 款明确标注送测车指导价，含 127 个单价和 1 个区间。保留原金额到元，对比含送测车价格时不判优。六档预算的结果、缺项及排序与基线一致。清除其他筛选可保留关键词、排序和车单。待核验结果仍手动展开。
- Chromium、WebKit、Firefox 复测首屏、中文输入、历史返回、版本查询重试及合成预览。入口与依赖同时误返回 HTML 时在本地用 Chromium 验证可一次手动重试恢复。三车对比检查了 90 组宽度与车型组合、36 次尺寸切换和 72 组横屏布局。另用 Chromium 模拟触摸，横滑后保留纵向位置。尚未在实体手机和微信内验收。
- 541 项前端、336 项脚本、176 项后端测试，两套类型检查、四组车型校验和可信目录比较通过。独立主站构建与默认构建的 217 个文件逐项一致。核对了首屏内联哈希、按需脚本和工作台隔离。车型包、210 张图片与响应头配置未变。原有车型包体积提示保留。
- #130 未改正式车型、图片或团队服务。两款指导价随后由[数据 PR #129](https://github.com/Kaga33/safecar-atlas/pull/129)单独发布。补价不计入团队真人发布。

## 2026-12-26 分步合入与复核

以 `0bf0375` 为起点，按表中顺序逐个合入。各 PR 均在最新提交的 `validate-test-build` 通过后合并。合并提交可用 `git log --first-parent` 核对。

| PR | 分支 | PR 最终提交 | 合并提交 | 范围 |
| --- | --- | --- | --- | --- |
| [#108](https://github.com/Kaga33/safecar-atlas/pull/108) | `codex/atlas-integrated-20261222` | `1bee46a` | `22933b6` | 整合历史交接及恢复检查 |
| [#117](https://github.com/Kaga33/safecar-atlas/pull/117) | `codex/audit-site-20261225` | `fe6338b` | `1317061` | 主站安全响应头与首屏容错 |
| [#118](https://github.com/Kaga33/safecar-atlas/pull/118) | `p0-pr1-docs-allowlist` | `49b0596` | `64955d8` | 专题白名单与归档检查 |
| [#119](https://github.com/Kaga33/safecar-atlas/pull/119) | `p0-pr2-guard-simplify` | `cd80bb7` | `166648d` | 分级护栏及单站长复核 |
| [#120](https://github.com/Kaga33/safecar-atlas/pull/120) | `p0-pr3-remove-legacy-approval` | `08540f1` | `3f7f0f2` | 旧审批文件清理 |
| [#121](https://github.com/Kaga33/safecar-atlas/pull/121) | `docs/illustration-spec` | `86a1218` | `4de7afd` | 车型插画规范 |
| [#122](https://github.com/Kaga33/safecar-atlas/pull/122) | `p1-pr1-ci-test-cleanup` | `91437de` | `09f242b` | CI 测试去重 |
| [#123](https://github.com/Kaga33/safecar-atlas/pull/123) | `p1-pr2-shared-rules-ssot` | `1b92ee8` | `4e8b9fb` | 共享规则与过渡兼容 |
| [#124](https://github.com/Kaga33/safecar-atlas/pull/124) | `p1-pr3-prune-zero-output` | `25c3114` | `640c16e` | 移除跨云演练与离线 AI 试验 |
| [#125](https://github.com/Kaga33/safecar-atlas/pull/125) | `p2-pr1-team-patch-direct` | `e2545ec` | `1bfa789` | 脱敏补丁与本地预检 |
| [#126](https://github.com/Kaga33/safecar-atlas/pull/126) | `p2-pr2-slim-survey-csv` | `4af35fb` | `07f5a70` | 问卷 CSV 与附件复核 |

[#126 主线检查](https://github.com/Kaga33/safecar-atlas/actions/runs/51891379202)已通过。主站验收与团队服务分开记录。

### 验证记录

- #120 清理旧审批策略和公钥，已同步移除备份白名单、合成测试仓库和护栏测试中的依赖。验证了 601 个文件的备份和隔离恢复。
- #123 的首次 CI 暴露旧脚本依赖。修复后，Windows 纯净克隆的 410 项脚本测试以及 GitHub CI 通过。#124 移除旧调用方和七个临时入口，纯净克隆通过 339 项脚本测试和 176 项工作台后端测试。
- #125 通过 351 项脚本测试、508 项前端测试和 597 个文件的备份恢复。主站两段内联脚本的 CSP 哈希、团队站点、Worker、手机入口与目录摘要已在本地核对。补丁写入和发布复核使用合成输入，真实目录发布另行验收。
- `validate_cars.py` 四组校验通过，共 165 台车型、238 份报告。当时途岳新锐与哈弗 H6 经典版各有一条指导价待补提醒。问卷原件和工作台运行库继续留在仓外。

## 2026-12-26 P2-PR2 问卷 CSV 与附件复核

[问卷导入脚本](../scripts/import_survey_csv.py)仅用标准库，执行方式见 [README](../README.md) 和[问卷规程](development/review.md#61-腾讯问卷纠错补录标准操作防误合并防错车防脑补)。

- 保留列白名单、隐私隔离、显式 ID 优先与跨品牌、年款、跨行冲突检查。整段遮蔽站外链接的嵌套参数。在“实际为 L9”等明确纠错中识别同品牌短名，冲突时清空目标并保留候选。
- 先比对原名，再按编号前缀和白名单列对应的题号前缀分轮比对。歧义、错配转人工复核，不推进状态。普通链接与 `=Hyperlink` 同行混排沿用旧版 v2 指纹分隔规则。
- 保留 ZIP 目录有限读取、链接子目录异常、仓外独占预览及旧状态迁移。`--cleanup` 只列清单，绝不自动删除原件。

## 2026-12-26 P2-PR1：云端团队工作台全类型脱敏变更单直出与轻量本机落盘脚本

- **团队工作台直出升级（B3）**　当时仅允许非作者站长导出已采纳稿。本人稿件后续按首页的新决定处理。脱敏 `SafeCarTeamReviewV1` 变更单不含内部编号、审核人、意见、标题、依据和图片元数据，新车使用固定占位 `target: "new-car-proposal"`。
- **本机落盘与公开目录（B3–B6）**　`scripts/apply_team_patch.py` 上限读取 65,537 字节，超出 64 KiB 即拒绝。新车公开代号取 `--code` 或公开 ID，来源标记为 `community-submission`。修订及报告修正按原记录核验在售资格。配置页仅允许规定域名和路径，广汽丰田编号仅允许 ASCII 数字。完整气帘要求明确标配依据，标签仅在冲突时可移除。各报告按机构和规程限制可更正项。既有车的硬件未核实值可供人工核对，不得直接覆盖正式数值或布尔值。Python 与团队工作台共享 44 条校验向量。
- **并发与回滚（B6）**　仓库级补丁锁覆盖读取至复核和回滚。正向写入与回滚均先同步同目录临时文件，再复核路径与目标字节后立即原子替换。11 项补丁测试通过，包括两个进程竞争、同步时外部修改、路径变化和同步失败。操作时仍应避免使用外部编辑器并行改动目录。
- **团队恢复审计补强（I7）**：`scripts/check_team_recovery.py` 补充两项稳定 Worker 限制检查（编辑互审禁止修改 `groupAdvice.oneLiner` 等超范围字段、接收及退回/拒绝/归档审核意见不可为空），并在 `scripts/tests/test_team_recovery.py` 补齐内存数据库单测。

## 2026-12-25 P1-PR3：止损移除零产出子系统（07-B 跨云演练与阶段 06/08 离线 AI 流水线）

- **Q4=4a（移除 07-B 跨云演练与冗余门禁，保留主站能力）**：删除 `workbench_server/version_release.py` 及 `workbench_server/tests/test_version_release.py`，移除 `scripts/version_catalog.py`、`scripts/catalog_guard.py`、`workbench_server/service.py` 与 `.github/workflows/ci.yml` 中仅用于跨云演练/专用门禁的残留代码，将 `docs/development/release.md` 7.12–7.19 精简为[常规版本快照发布指南](development/release.md)；**完整保留前端 `VersionBrowser` 与 `versions.json` 静态加载器**以及 `VERSION_*` 护栏。
- **Q5=5a（彻底移除阶段 06/08 离线 AI 提取流水线）**：删除 `scripts/trial_contract.py`、`scripts/trial_extract.py`、`scripts/trial_score.py`、`scripts/ai_extract_pipeline.py`、`workbench_server/ai_candidates.py`、`src/workbench/components/AiCandidatePanel.tsx` 及全部对应测试文件；清理 `workbench_server/{db,http_server,service,version_exchange}.py` 与 `src/workbench/{WorkbenchApp,api,types}` 中的 AI 候选接口/路由/状态，同步更新 `AGENTS.md`（明确普通车型草稿仅手动保存、国内版本申请草稿仅首次手动保存建档后于本机草稿库启用防丢自动保存且绝不自动送审的边界）、`DEVELOPMENT.md`、`src/workbench/components/VersionPanel.tsx` 与相关专题文档。

## 2026-12-26 P1-PR2：跨端规则单一事实来源与 `safetyProfile` 冻结去重

- **共享规则**　官方报告、来源和公开文本规则集中在 `scripts/shared_rules.json` 与 `scripts/shared_rules.py`。公开文本仅在检查时进行 NFKC 归一化并统一大小写，保留原文。正则不依赖后顾断言，拦截 `accessToken`、`clientSecret` 等复合敏感字段。Python 和 TypeScript 各 12 项专项测试及类型检查通过，共用文本向量覆盖 58 例，包括用户目录和带盘符的正斜杠路径。
- **`safetyProfile` 冻结观察与隔离兼容**：按 Q4=4a 保留前端类型定义、只读解析展示与 `PROFILE_PROTECTED_CHANGE` 硬红线，严格阻断包括待核验车型新增在内的任何 `safetyProfile` 写入（不再留纯待审定位信息例外），去除 `catalog_guard.py` 与 `validate_cars.py` 双份手写校验，并在 `catalog.md` / `protection.md` 同步冻结口径；适配 `.github/workflows/ci.yml`（过渡期兼容旧基线）、`workbench_server/rules_engine.py` 与 `scripts/backup_catalog.py` 白名单。

## 2026-12-25 P1-PR1：CI 瘦身与历史 161 车排序哈希解绑

- **CI 合并重复测试**：`.github/workflows/ci.yml` 移除与隔离 venv 重复的独立 stdlib `scripts/tests` 步骤，统一在 `$RUNNER_TEMP/test-venv` 中单次执行全量 `scripts/tests` 与 `workbench_server/tests`（并在 `test_catalog_guard.py` 增加防复发断言）。
- **测试解绑历史快照**：`scripts/tests/test_validate_cars.py` 移除写死前 161 台车 ID 排序 SHA-256 的刚性断言，改为 ID 唯一性、计数守恒与四组校验零报错等结构不变量检查，同步更新 `docs/development/protection.md`。

## 2026-12-25 公开沉淀银灰车型插画规范与提示词模板

- **新增专题文档**：[docs/development/illustrations.md](development/illustrations.md) 整理银灰工程图鉴插画的核心视觉口径（3:2 横幅纯白纸面、左前 45° 车头朝左、车宽 80%–86%、石墨排线、深灰透光玻璃、车底软影、全车无标无字无背景）、审校流程、五套标准提示词模板（01 Flow 直接绘制 / 02 交给 agent 全流程 / 03 另开对话盲认 / 04 对照目标图复审 / 05 局部修正）以及 `600×400` WebP 与 `src/config/illustrations.ts` 上架衔接；第三方参考图、原件、试稿及离线 HTML 工具包继续留在仓外。
- **自动发现路由**：在 [DEVELOPMENT.md](../DEVELOPMENT.md#任务索引) 新增「制作、重绘、编写提示词或审校车型插画」路由，并在 [DESIGN.md](../DESIGN.md) 与 [docs/development/catalog.md](development/catalog.md#4-车型参考图与证据图) 补齐交叉引用；新文档自动命中 P0-PR1 放宽后的 `docs/development/[a-z0-9-]+\.md` 备份白名单正则，无需修改 `scripts/backup_catalog.py`。

## 2026-12-26 P0-PR2：方案 A 高风险护栏重构、死代码清理与 CI 减负

- **高风险护栏重构（方案 A）**：`scripts/catalog_guard.py` 清理 5 个已失效一次性硬编码 scope（`D19_TRIM`、`CONFIG_20261219`、`CAMRY_20261220`、`RAV4_PHOTO`、`SYLPHY_SPEC`）以及全套离线 Ed25519 签验 / `CATALOG_APPROVAL_BUNDLE` 传输链路；保留完整的高风险 diff 检测，显式区分为**硬红线（`HARD_REDLINE_CODES`，始终阻断）**与**人工复核项（`MANUAL_REVIEW_CODES`，默认阻断，经站长核对 `--summary-file` 生成的 GitHub Actions Job Summary 前后对照表后，确认无未解决的 `changes_requested` 后在最新提交上添加 PR 标签 `maintainer-approved-high-risk` 放行）**。Job Summary 按「硬红线 → 人工复核 → 常规变更」优先展示，超过 80 行时按类别分别统计未展开项（严禁将人工复核或硬红线误标为常规差异），并对长字段截断提供提示及 `--json` 全量核对指引。
- **单站长 PR 标签最新提交绑定校验**：`.github/workflows/ci.yml` 以只读 `GITHUB_TOKEN`（`contents: read`、`issues: read`、`pull-requests: read`）在 `pull_request` 上核对：① `maintainer-approved-high-risk` 标签存在且最新 `labeled` 事件由具备仓库 `admin` 或 `maintain` 权限的账号触发（受限 Fork PR 返回 403 时仅允许个人仓库所有者账号本身兜底）；② `synchronize` 一律失效并阻断，且最新 `labeled` 必须发生在当前 `head.sha` 进入时间线之后、其后无任何 `committed`/`head_ref_force_pushed`/`base_ref_changed`/`base_ref_force_pushed`/`reopened`/`unlabeled` 变更事件（若打标后推送新提交须复核后移除并重打标签）。
- **单站长复核**　无需自审 `APPROVED`。审查提交、编辑与撤销均触发重新检查。逐页核对每位审查人的有效决定，未解决的 `changes_requested` 或无法读取审查记录时，标签不能放行人工复核项。
- **分支保护**　站长已确认主线仅通过 PR 合并，须同步最新主线并通过 `validate-test-build`，禁止直接推送、强推、删除和管理员绕过。详见[高风险复核规则](development/approvals.md)。
- **本地验证**　护栏测试 72 项与文档测试 3 项通过。审查状态及标签以合成 API 响应验证，真实高风险数据变更仍由站长逐项复核。
- **清理离线审批辅助与测试**：移除 `review_verified_corrections.py`、`preview_car_verification.py`、`review_car_verification.py` 及其 5 个离线签验测试文件，精简 `test_catalog_guard.py` 中已废弃的离线签验用例并补齐方案 A 分级门禁、标签提交绑定离线单测与 >80 条人工复核项 Job Summary 回归测试；`workbench_server/rules_engine.py` 已解除对旧审批策略的依赖。
- **CI 门禁减负**：`.github/workflows/ci.yml` 移除 `CATALOG_APPROVAL_BUNDLE` Secret 与历史一次性 bootstrap 分支，允许数据 PR 同步包含 `docs/HANDOFF.md`，并在 `pull_request` 监听 `labeled`/`unlabeled` 事件以支持标签放行；取消刚性 `SCRIPTS_MIN_TESTS` / 子套件精确条数下限（保留全绿、非空、无非预期跳过）。同步更新 `docs/development/approvals.md`、`protection.md`、`AGENTS.md` 与 `DEVELOPMENT.md`。
- **P0-PR3 清理范围**　移除已停用的审批策略和公钥，删除 `scripts/backup_catalog.py` 白名单条目、`workbench_server/tests/fixtures.py` 的合成仓库复制项，以及 `scripts/tests/test_catalog_guard.py` 中仅适用于旧文件的断言和归档测试。两级护栏与工作台保留。
- **P0-PR3 本地验证**　护栏 71 项、工作台后端 215 项、文档 3 项和车型四组校验通过。两条已有指导价提醒保留。按提交运行的备份与隔离恢复结果见本次 PR。
- **发布边界**　站长已确认主线保护生效、仓库无旧审批 Secret。复核标签已创建。本轮未修改分支保护和 Secret，未验证线上部署。正式车型和图片保持不变。

## 2026-12-25 P0-PR1：文档归档规则、备份白名单与本机命令减负

- **备份白名单放宽**：`scripts/backup_catalog.py` 移除 `PUBLIC_FILES` 中逐篇硬编码的 10 个 `docs/development/*.md` 条目，改由安全正则 `docs/development/[a-z0-9-]+\.md` 统一放行，继续拦截子目录、大写后缀、备份后缀与根目录未登记 `.md`。
- **文档规则与测试减负**：`scripts/tests/test_documentation.py` 移除对 `HANDOFF-ARCHIVE.md` / `DEVELOPMENT-ARCHIVE.md` 的逐字节 SHA-256 锁死测试，保留团队恢复表同步校验并升级专题白名单与核心文档相对链接校验；`AGENTS.md` 明确历史追溯以 Git 提交为准，允许数据 PR 同步更新 `docs/HANDOFF.md`（配套 CI 规则随 P0-PR2 落地），并将 Windows 本机日常 Python 命令由 `py -3 -I -B -X utf8` 放宽为 `py -3 -B -X utf8`（同步更新 `DEVELOPMENT.md` 与 `project.md` / `protection.md` / `catalog.md`）。

## 2026-12-25 主站安全响应头与首屏容错整理

- **主站安全与首屏**：`edgeone.json`、`vercel.json`、`public/_headers` 统一补全全路径安全响应头（`X-Content-Type-Options: nosniff`、`X-Frame-Options: DENY`、`Referrer-Policy`、`Content-Security-Policy`），`edgeone.json` 安装命令改用 `npm ci`；`src/config/publicCatalog.ts` 为公开生产包注入首屏内联脚本与样式的 SHA-256 CSP；`index.html` 在样式表加载失败或空白时立即显示重试提示；新增 `src/utils/__tests__/publicSecurity.test.ts`。
- **工具与工作台**：`package.json` 的 `validate` 脚本适配 Windows/POSIX 跨平台运行；`workbench_server/_image_worker.py` 脱敏未预期异常文案；`src/workbench/WorkbenchApp.tsx` 在存在未保存输入时对主动切换账号或退出增加确认提示，并补齐前后端单测。

接手先读[协作规则](../AGENTS.md)，核对当前工作树、主线和本次授权，再按[任务索引](../DEVELOPMENT.md#任务索引)查阅。早期工作树可能仍停在文档拆分前。下列记录不授予后续发布权限。

## 2026-12-25 官网回读与历史基线

- [#116](https://github.com/Kaga33/safecar-atlas/pull/116) 已合入主线 [0bf0375](https://github.com/Kaga33/safecar-atlas/commit/0bf03759f0f91939935fb6f3cd17360ede294abb)。本次回读[官网](https://www.safecar.dpdns.org/)车型包，与该提交公开子集的内容、顺序一致。原档 165 份，公开 155 款，整车已核验 15 款，待核验 140 款，公开报告关联 226 条。网站更新 12 月 24 日，车型数据更新 12 月 25 日。
- [#108](https://github.com/Kaga33/safecar-atlas/pull/108) 随后已合入主线。保留插画、荣放和轩逸三批发布记录，合并前的两份[并行交接](HANDOFF-ARCHIVE.md#2026-12-25-工程对齐前的两份交接)已归档。提交复核和合入后的主站验收分开记录。
- <a name="车型插画本地录入"></a>[#109](https://github.com/Kaga33/safecar-atlas/pull/109) 新增 153 张插画，[#110](https://github.com/Kaga33/safecar-atlas/pull/110) 将它们与先前两张核准稿一起启用。本地核对 155 个公开编号和文件摘要，当前另有 55 张资料图。插画仅供辨认车型，不用于证明安全配置。见[逐款核准规则](development/catalog.md#4-车型参考图与证据图)。

## 早期整合提交复核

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

以下为各批资料核对时的记录。银河 E5 四处文字已通过[专项复核并上线](#2026-12-27-初款银河-e5-选购提示专项复核)。工作台现已支持逐条修订「买前留意」。

- **2026-12-27 公开来源复查**　主线 4861e40 的 155 款公开车型中，147 款共关联 226 条报告，225 个不同地址本次访问均返回 200。帕萨特 Pro 和迈腾共用一份欧规旅行版报告，官网两车详情均有国内车型差异提示。128 款注明送测车指导价的记录与相应来源一致。仅核对部分评级与装备，未逐项重审全部档案。
- **2026-12-27 六车资料复核**　进展见[三车数据修订](#2026-12-27-帕萨特-pro问界-m9-气囊与小鹏-g9-送测价)、[长安 UNI-V](#2026-12-27-长安-uni-v-送测版本与-aeb-提示)和[留待站长复核的两车](#留待站长复核的两车)。[帕萨特 Pro 原厂稿](https://www.csvw.com/csvw-website/news/company-news.html?newsid=4042&brand=vw)称高强度及以上钢材占比高达 90%。[早期 84% 稿件](https://www.csvw.com/csvw-website/news/company-news.html?newsid=2911&brand=vw)涉及插混版，不能据此追认录入来源。27.6% 热成型钢占比待核实。原协作目录与主线之间的隔离验证未变更外链限制或审核范围。
- [初款银河 E5](#2026-12-27-初款银河-e5-选购提示专项复核)已核对 10 期原表和活动条件。「一句话总结 / 避坑提示」「版本怎么选」「买前留意」可逐项提出。欧规报告的国产版差异说明需要另走报告修正，不支持普通一键发布或跨目录直接应用。此次四处文字由同一份独立数据 PR 发布。保留原协作目录和审核范围，同车旧稿如有变动须按最新整车重新核对。
- [第六代荣放](https://www.safecar.dpdns.org/?car=toyota-rav4-gen6-20) 按 [#107](https://github.com/Kaga33/safecar-atlas/pull/107) 仅核验国内 2.0L 汽油豪华版、四驱豪华版，保持无评级。后排预紧仅指左右外侧，中座和动态锁舌未知，保留海外混动报告。[#113](https://github.com/Kaga33/safecar-atlas/pull/113) 已追加第五张图，展车参数牌未注明年款。保留 [#100](https://github.com/Kaga33/safecar-atlas/pull/100) 和[凯美瑞三项](https://github.com/Kaga33/safecar-atlas/pull/97)已发内容，避免重复收录。
- 以公开档案 `msrpMin` 排查，#129 发布后正数且不超过 15 万元共 26 款，待核验 14 款。超过 15 万元至 20 万元共 30 款，待核验 27 款。小鹏 G9 的送测指导价高于 20 万元，补价不影响这两组数量。上述 41 款待核验档案中有 33 款注明送测车价格，不能当作全系起价。核对具体年款、动力和配置后再判断低配差异。
- [凯美瑞 #97](https://github.com/Kaga33/safecar-atlas/pull/97) 后的撤图与评分提示已上线，见 [#146](#2026-12-28-第九代凯美瑞撤图与前排假人评分)。[2024 年原厂产品册第 26 页](https://web.archive.org/web/20240530130707id_/https://gcloudfile.gac-toyota.com.cn/library/CarComp/camry9.pdf#page=26)的并线盲点监测有版本差异。第三张图缺完整图例，无法确认两代用钢差异。版本说明、图注与撤标见 [#152 验收](#2026-12-28-第九代凯美瑞版本差异与用钢说明)。
- 卡罗拉 L 只核对已取得的 1.8L 双擎三列，机构与中座待补。速腾 S、速腾 L 分开核对各配置的前排限力和后排外侧预紧、限力。[年款对照](https://autolink.sae-china.org/series/454)将舒享时尚版列在 2027 款。[速腾 L 配置表](https://vw.faw-vw.com/#/CarParamDetails?vsid=26)四列均列前排高度可调预紧式和后排固定三点式安全带，不能证明其余机制。见[原始核对范围](HANDOFF-ARCHIVE.md#轩逸配置表发布后)。
- 问卷核对图与仓外原件分开保管。荣放前四张公开资料图已与编辑上传核对，第五张来自单独核准的问卷裁切图。思域与型格等同图条目见[共用资料图](#2026-12-28-五对跨车共用资料图)。署名意愿不能代替图片授权。不要清理原件。

## 未结事项与授权

- **2026-12-28 协作目录复查**　工作台仍用 `cac17ba`。与主线 `e1b66c5` 离线比较，165 份档案有 14 份变化。211 处原图引用中仅凯美瑞第 4 张已撤下。用三种浏览器离线模拟首次展开旧图库，该位置显示「未能载入」，其余 3 张可看。官网只显示 3 张。
- **发布影响**　用原协作目录的合成价格备注逐车演练，可进入公开范围核对的车型从修订前的 134 款变为 133 款。只有星越 L 新增「原车型资料已变化」提示，旧稿需逐项核对。未带回凯美瑞旧图。速腾 S 在可核对组，未建稿。演练不代表真实审核或发布。
- **历史采纳**　对照[首次发布后的留存记录](#2026-12-27-目录与回执核对)，除英仕派外的 4 份已有车型修订所涉 22 项字段从 `56468c6` 至 `68b52fc` 均未变。8 项与稿件相同（含投稿前已合入的 2 项），10 项沿用原值，4 项另有改动。凯美瑞该稿无附图，三项字段均不含 #146 的第二条提示。字段相同不足以认定贡献。另有 2 份新车申请待核对。未访问线上库或登记回执。
- **已批准的范围**　[荣放 #93](https://github.com/Kaga33/safecar-atlas/pull/93) 首批 4 张资料图的公开范围及署名已确认。与合入提交 `34ef4b1` 逐图核对，文件及图注均未变。对比原稿时须区分改写过的图注和后来另批的第 5 张。[凯美瑞 #97](https://github.com/Kaga33/safecar-atlas/pull/97) 的气帘类型、气囊说明和重写的购车建议均已签发。两车不重复发布，逐项回执仍须核对实际收录范围。
- **Q6=6a**　待新补丁直出链路完成 1–2 次真实目录发布验证后，再打 `archive/local-workbench-final` 标签并退役 `workbench_server/`。当前完整保留本机工作台，未打标签。
- 更换协作目录、迁移数据库或变更权限均需另行确认。先核对在编、待审稿及未结上传，做好停写、独立加密备份和隔离恢复。采纳与官网收录逐项核对。
- 高风险数据复核按[分级护栏](development/approvals.md)执行，硬红线始终阻断，人工复核项由站长核对 Job Summary 与原始依据，在最新提交上添加 `maintainer-approved-high-risk` 标签。无需自审 `APPROVED`，若仍有未解决的 `changes_requested` 审查意见则禁止放行。正式版本签发仍关闭，`data-rollback` 冻结。
