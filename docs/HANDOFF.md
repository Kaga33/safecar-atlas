# SafeCar Atlas 阶段交接

更新于 2026-12-13。先读 [AGENTS.md](../AGENTS.md)，操作与恢复流程见 [DEVELOPMENT.md 第 7 节](../DEVELOPMENT.md#7-阶段-0-数据保护)。

## 当前状态

2026-12-13，阶段 0 已正式验收通过：PR #1 合并至 `main`（最终合并提交 `47afec26c556b49d6dd9abd11d62a849448a156e`），GitHub Ruleset 分支保护已配置，EdgeOne 生产部署及实际浏览器测试已通过（由负责人确认）。

当前处于**阶段 1A 第一份独立 PR** 的本地编码与验证完成态（分支 `chore/stage-1a-ci-offline-deps`，基于 `47afec26c556b49d6dd9abd11d62a849448a156e`）：已新增哈希锁定测试依赖 `scripts/requirements-test.txt`，在 `.github/workflows/ci.yml` 的 `validate-test-build` 作业中于可信基础版本比较与标准库校验之后补齐隔离虚拟环境离线解析/WebP 测试覆盖，同步更新 `scripts/backup_catalog.py`、`scripts/tests/test_catalog_guard.py`、`DEVELOPMENT.md` 与本交接记录。正式数据与图片零改动，尚未创建提交或推送，等待负责人复核授权。

基线为 `47afec26c556b49d6dd9abd11d62a849448a156e`（目录内容与原基线 `9827e9cd0e247e1fcfec129e329d495dcb02342e` 一致），数据 v2.0.0。161 台车，已核验 14 台，待核验 147 台。236 条关联涉及 235 份报告，中保研 95、C-NCAP 80、Euro NCAP 34、IIHS 27。保留 248 条参考链接、161 张车型图及 50 张证据图。正式 JSON、图片、公开 ID、前端与同步算法均未改动。

## 2026-12-13 阶段 1A-PR1：远端 CI 第三方离线测试依赖覆盖（本地待审）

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
