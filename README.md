# 车安图鉴（safecar-atlas）

面向汽车安全交流群的纯静态车型碰撞测试查分、硬件规格拆解、群内共识避坑与多车横向 PK 工具。

- **在线访问**：https://www.safecar.dpdns.org

## 核心能力

- **去主观打分与核验闸门**：用「群内共识徽章」（安全标杆 / 稳妥推荐 / 慎选低配 / 避坑预警 / 待核验）与客观硬核标签替代主观打分；默认仅展示**群友/人工已核验车型**，未核验底表车型标中性灰「待核验」并折叠进底部加载区（搜索命中时可一键展开）。
- **四大机构覆盖与停售清理**：收录 150+ 台国内在售乘用车档案（已清理退市/停售及换代淘汰旧款并建立黑名单防回流，覆盖 `C-IASI` 2020/2023 版及少量群友核验的同代历史实测款、`C-NCAP` 2021/2024 版及 2023–2026 年国内在售车型的 `IIHS` / `Euro-NCAP`），支持 24 台/页渐进加载。
- **默认推荐序权重**：群友提交核验车型默认权重最高，其次为站长核验车型，未核验底表垫底；已核验车型内部按「有碰撞实测（主成绩高→低）→ 无实测但双预紧/电机预紧安全带 → 无实测但单预紧安全带 → 无实测且无预紧」排序，再按置顶权重、共识等级与核验日期稳定排列。
- **来源印记与未测车型支持**：区分「权威实测」「同系配置推演」「群友共创 · 暂无实测」，未测车型自动切换为硬件参数聚焦态。
- **多机构切换与海外差异警示**：支持 `C-IASI`、`C-NCAP`、`IIHS`、`Euro-NCAP` 多机构报告 Tab 切换；`IIHS` / `Euro-NCAP` 自动叠加海外版国产差异警示。
- **约束安全带独立模块与证据图预览**：详情抽屉与多车 PK 矩阵严格按「前排 / 后排」分开对比约束类型与 `DLT` 动态锁舌；详情抽屉支持展示群友实拍/白车身证据图（点击全屏 Lightbox 放大）与按人分项的贡献者署名。
- **实车图正片叠底与工程蓝图兜底**：`public/images/cars/` 白底左前 45° 官图自动融入冷灰工程方格底纹，缺图时降级为正交车身蓝图线稿。
- **快捷纠错闭环**：详情抽屉提供「本车纠错 / 补录（自动带ID）」入口；后台原始 CSV 与附件 ZIP 可通过 `scripts/import_survey_csv.py` 自动去重配对并在审核入库后一键清理。

## 项目规范文档

- 视觉与组件规范：[DESIGN.md](./DESIGN.md)
- 代码架构与日常录入指南：[DEVELOPMENT.md](./DEVELOPMENT.md)

## 本地开发与构建

```bash
npm install
npm run dev       # 本地预览（Windows PowerShell 使用 npm.cmd）
npm run validate  # 四组数据与核验闸门验收脚本
npm test          # 运行核心检索/PK/URL 单元测试
npm run build     # TypeScript 严格校验并生成 dist/ 纯静态产物
```

## 日常维护与数据录入

- **增删与批量同步数据**：编辑 [src/data/cars.json](./src/data/cars.json)，数据结构严格受 [src/types/car.ts](./src/types/car.ts) 约束；批量同步官方测评数据可运行 `python scripts/sync_ciasi.py`、`python scripts/sync_cncap.py`、`python scripts/sync_overseas.py`（均自动跳过 [scripts/discontinued_blacklist.json](./scripts/discontinued_blacklist.json) 停售黑名单；完整字段模板、问卷 CSV 去重入库与四组验收标准见 [DEVELOPMENT.md](./DEVELOPMENT.md)）。
- **问卷纠错解析与清理**：将腾讯问卷原始导出 CSV 与附件 ZIP 放入 `inbox/`，先运行 `python scripts/import_survey_csv.py inbox/<file>.csv` 生成去重待审核清单；人工审核入库完成后再执行 `python scripts/import_survey_csv.py inbox/<file>.csv --mark-processed --cleanup` 标记已处理编号并清理原始文件与隐私字段。
- **实车白底官图**：将左前 45° **纯白底（`#FFFFFF`）**图片放入 `public/images/cars/` 并在 JSON 中填写 `imageUrl`（如 `"/images/cars/li-auto-l6-2024.webp"`），严禁直接入库带实景背景的实拍图（需先抠图铺纯白底并去水印），填 `null` 或加载失败时自动降级为工程蓝图；也可运行 `python scripts/fetch_car_images.py` 从有驾（备用汽车之家 / Bing）抓取并转为白底 WebP（支持 `--id` 定向重抓、`--source` 选源、`--limit N`、`--delay-min`/`--delay-max` 与 `--force`）。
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
