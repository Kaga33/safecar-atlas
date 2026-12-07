# bili_ingest — B 站汽车安全内容采集与清洗

把 B 站汽车安全 UP 主的**专栏（含合集）**与**视频**内容，转换成符合 safecar-atlas
数据结构（[`src/types/car.ts`](../../src/types/car.ts)）的草稿 JSON，输出到 `data/drafts/`。

> **数据隔离**：本工具对生产数据 [`src/data/cars.json`](../../src/data/cars.json) 只读，
> 任何情况下都不会写回该文件。所有产物落在 `data/drafts/`、`data/staging/`、`data/audio/`。

## 安装

```bash
# 基础依赖（抓取 + 清洗，无本地转写）
uv sync --project scripts/bili_ingest

# 需要无字幕视频的本地转写兜底时，追加 whisper 依赖
uv sync --project scripts/bili_ingest --extra whisper
```

外部前提：

- `ffmpeg` 在 PATH 中（faster-whisper 解码音频用；本项目机器已在
  `D:\Tool\ffmpeg-8.1-essentials_build\bin`）。
- `yt-dlp` 由本包依赖直接提供（`uv run python -m yt_dlp`），无需另装。

配置：

```bash
cp scripts/bili_ingest/.env.example .env
# 按需填写 BILI_SESSDATA / DEEPSEEK_API_KEY；全部可留空
```

## 用法

```bash
# 专栏合集，只抓前 2 篇（防触发风控）
uv run --project scripts/bili_ingest bili-ingest https://b23.tv/ienZbKf --limit 2

# 单篇专栏
uv run --project scripts/bili_ingest bili-ingest https://www.bilibili.com/read/cv44968872

# 视频（优先 CC/AI 字幕，失败自动 yt-dlp 音频 + faster-whisper 转写）
uv run --project scripts/bili_ingest bili-ingest https://b23.tv/BiuotkY

# 禁止转写，只在无字幕时给出降级提示
uv run --project scripts/bili_ingest bili-ingest https://b23.tv/BiuotkY --no-whisper

# 多链接混合
uv run --project scripts/bili_ingest bili-ingest https://b23.tv/ienZbKf --limit 2 https://b23.tv/BiuotkY
```

### 清洗通道 `--extract`

| 通道 | 是否需要 key | 说明 |
| --- | --- | --- |
| `agent`（默认） | 否 | 抓取后输出原文包 + 提示词到 `data/staging/`，由 DSH/人工产出结构化 JSON 后回填 |
| `rules` | 否 | 内置确定性规则抽取器，保守基线，可重复可审计 |
| `deepseek` | 是 | 调用 `DEEPSEEK_API_KEY` 无人值守批处理 |
| `deepseek-then-rules` | 是 | DeepSeek 失败自动回退规则通道 |

agent 通道回填方式：

```bash
uv run --project scripts/bili_ingest bili-ingest \
  --from-staging data/staging/<batch>.json \
  --extractions data/staging/<batch>.result.json \
  --extract agent
```

## 产物

- `data/drafts/<车型名>_<来源ID>.json` — 草稿（结构见下）
- `data/staging/<batch>.json` — 抓取原文包，供复核与重跑
- `data/staging/<batch>.raw.json` — 专栏原始正文缓存
- `data/staging/<batch>.prompt.md` — 清洗提示词
- `data/audio/<BV号>.wav` — 转写用音频（可随时删除）

## 配套命令

```bash
# 校验草稿是否满足 car.ts 约束与入库红线，返回非 0 表示不通过
uv run --project scripts/bili_ingest bili-ingest-validate

# 生成人可读的校对清单（Markdown），列出所有需要重点核对的推断值
uv run --project scripts/bili_ingest bili-ingest-report --out data/drafts/_校对清单.md
```

`bili-ingest-report` 会把「由枚举归并或算术推导得到、原文并未直述」的字段
单独列出来（识别 note 中的“推定/推导/待确认”等措辞），校对时优先看这些，
不必通读全部 note。

草稿结构：

```json
{
  "draftVersion": "1.0.0",
  "metadata": {
    "source_type": "bilibili_up",
    "source_url": "https://www.bilibili.com/read/cv44968872",
    "publish_date": "2026-01-23",
    "verified": false,
    "reference_images": ["https://i0.hdslb.com/..."]
  },
  "car": { "...": "严格对齐 CarModel，缺失即 null" },
  "review": { "issues": ["..."], "sourceTextLength": 1234 }
}
```

## 防幻觉约定

1. 原文没提到的字段一律 `null` / `[]` / `"待核实"` / `"unknown"`。
2. 原文无明确机构成绩时 `crashTests` 保持 `[]`。
3. `imageUrl` 恒为 `null`（本工具不下载图片，只记录 `reference_images`）。
4. 所有草稿强制 `verificationStatus: "unverified"`、`verifiedAt: null`、`verified: false`。
5. 草稿 `id` 与生产库冲突时在 `review.issues` 中显式提示改名。
6. **无法自洽的车型不产出草稿**：若某车在原文中仅作对照出现、独立字段全无支撑
   （如 `crashTests`、`bodyStructure`、`activeSafety` 皆空），把它写进抽取结果的
   `skipped[]` 并说明原因，而不是硬凑一份低置信草稿。实测中「腾势 N9」即按此处理。

### 贡献者署名 `contributors`

草稿必须署名原始内容作者，沿用生产库既有约定（`name` 带 `@`，`items` 按模块列出）：

- 抽取结果显式给出 `contributors` 时按给定内容落盘（支持同车多人、按模块细分）；
- 未给出时**自动回退**为来源作者（UP 主），`items` 首项标为
  「原文作者（专栏）· 安全配置解析」或「原文作者（视频）· 口述安全配置解析」，
  明确区分「原文作者」与「整理者」身份；
- `name` 缺 `@` 会自动补齐；`items` 为空的条目会被丢弃；
- `bili-ingest-validate` 会拦截缺失 `contributors`、空 `items` 及「站长/群友/待补充」
  这类占位署名。

**关于 `contributors[].date` 的口径（重要）**

草稿阶段能拿到的只有内容发布日期，因此暂时填 `publish_date`，并通过
`metadata.credit_date_semantics = "publish_date"` 标记。但生产库该字段的含义是
**「该群友为本图鉴贡献数据的日期」（即核验日期）**，前端「群友数据共创致谢」
直接渲染这个值。所以：

- `bili-ingest-validate` 会输出「入库前提醒」，要求改为核验日期；
- `bili-ingest-report` 的每份草稿下也会列出同一条提醒。

这是一条**预期内的提醒，不阻断校验**，但入库时务必改掉。

### 已知的“必要推断”及其标注方式

`car.ts` 的安全带枚举只有「火药/电机预紧限力」「仅限力式」等封闭取值，而 B 站
文案常用「预警安全带」「双预紧」等口语表述，**原文不区分火药式与电机式**。
这类字段会被归并到最贴近的枚举值，并在 `note` 中写明「推定 / 需人工确认」，
随后被 `bili-ingest-report` 自动列为重点核对项。

气囊同理：「大狗 6 气囊但最低配减配侧气帘」按生产库既有约定填
`testedCount=6`（走量版）、`baseCount=5`（最低配，由原文事实算术推导），
前端会渲染为 `5→6 个（低配减配）`。此类推导值同样会被报告标出。

## 已知限制

- B 站接口存在风控（`-352` / `-509`），已内置设备指纹注入（`x/frontend/finger/spi`
  → `buvid3`/`buvid4`）+ 风控后刷新指纹 + 指数退避。批量抓取建议配置
  `BILI_SESSDATA` 并保留默认延时。
- **正文通道**：专栏正文主走 `opus/detail`（用合集列表返回的 `dyn_id_str`），
  该通道实测无需登录即可稳定取全文；`article/view` 仅作兜底，匿名态高频访问易被
  `-509` 限流。单篇散文章（非合集）没有现成 `dyn_id`，可能只能拿到摘要级内容。
- 未登录状态下部分合集/专栏可能无法取到正文，此时会在 `review.issues` 与
  `metadata.warnings` 中如实标注，不会伪造内容。
- 无字幕视频的 whisper 转写未经校对，草稿 `metadata.transcript_method` 会标记来源。
  实测本机 small 模型转写 5 分钟视频约 2 分钟，中文口语识别存在同音错字
  （如「边牧」→「边墓」），入库前必须人工校对。
- 音频转写依赖 ffmpeg；`av` 版本锁定在 `>=16,<19`（19.x 移除了 faster-whisper
  使用的 `metadata_errors` 关键字，14.x 在 Python 3.13 无预编译轮子）。

## 实测记录（2026-12-07）

| 目标 | 结果 |
| --- | --- |
| `https://b23.tv/ienZbKf` | 展开为 `readlist/rl1028748`（《汽车安全》19 篇），`--limit 2` 抓到 cv44968872（710 字）、cv44955419（1052 字），正文与 14 张配图 URL 均正常 |
| `https://b23.tv/BiuotkY` | 展开为 `BV1dKRQBrE8k`，接口 `subtitles: []`（无 CC/AI 字幕）→ yt-dlp 下载音频 → faster-whisper small 转写 2863 字 |
| 草稿产出 | 4 份（腾势 N8L / 马自达 EZ-60 / 哈弗大狗 / 哈弗大狗 Plus），`bili-ingest-validate` 全部通过 |
| 贡献者署名 | 哈弗两款 → `@超能飞天猪`（视频作者）；腾势、马自达 → `@我哭得那么真`（专栏作者） |
| 主动跳过 | 腾势 N9（原文仅作 n8l 对照，独立字段无支撑，且 `denza-n9-2025` 与生产库重名）已写入 `skipped[]` 并注明原因 |

## 与生产数据的隔离保证

除目录约定外，`config.assert_writable()` 会在每次落盘前检查目标路径，
命中 `src/data/cars.json`、`src/types/car.ts` 或 `src/` 下任何文件时直接抛
`PermissionError`。已用 `git diff` 确认实测全程 `src/data/cars.json` 未被触碰。

