"""结构化清洗前的原文打包与提示词构建。

本模块不调用任何模型，只负责把抓取结果整理成"可供清洗的原文包"：
- staging JSON（人可读、可复核）
- LLM prompt（agent / deepseek 通道复用同一份提示词）

设计约束：提示词必须把"缺失即 null"写成硬性规则，不允许模型补全。
"""

from __future__ import annotations

import json
import logging
from dataclasses import asdict, dataclass, field
from pathlib import Path

from . import DRAFT_SCHEMA_VERSION
from .article import ArticleContent
from .config import STAGING_DIR, assert_writable
from .schema import schema_reference
from .video import VideoContent

log = logging.getLogger(__name__)


@dataclass
class SourceDocument:
    """一篇待清洗的原始文档（专栏或视频转写）。"""

    source_type: str  # article / video
    source_id: str
    title: str
    text: str
    url: str
    publish_date: str
    author: str = ""
    collection_id: str | None = None
    collection_name: str | None = None
    reference_images: list[str] = field(default_factory=list)
    transcript_method: str = ""
    warnings: list[str] = field(default_factory=list)

    @property
    def char_count(self) -> int:
        return len(self.text)


def document_from_article(article: ArticleContent) -> SourceDocument:
    warnings: list[str] = []
    if article.warning:
        warnings.append(article.warning)

    return SourceDocument(
        source_type="article",
        source_id=str(article.cvid),
        title=article.title,
        text=article.text,
        url=article.url,
        publish_date=article.publish_date,
        author=article.author,
        collection_id=article.collection_id,
        collection_name=article.collection_name,
        reference_images=list(article.image_urls),
        warnings=warnings,
    )


def document_from_video(video: VideoContent) -> SourceDocument:
    warnings: list[str] = []
    if video.warning:
        warnings.append(video.warning)

    transcript = video.transcript
    ref_images = [video.info.url]
    if video.cover_url:
        ref_images.insert(0, video.cover_url)

    return SourceDocument(
        source_type="video",
        source_id=video.info.bvid,
        title=video.info.title,
        text=transcript.text if transcript else "",
        url=video.info.url,
        publish_date=video.info.pubdate_str,
        author=video.info.owner,
        reference_images=ref_images,
        transcript_method=transcript.method if transcript else "",
        warnings=warnings,
    )


def write_staging(documents: list[SourceDocument], batch_id: str) -> Path:
    """把原文包写到 data/staging/<batch_id>.json，供人工复核与重跑。"""

    STAGING_DIR.mkdir(parents=True, exist_ok=True)
    path = STAGING_DIR / f"{batch_id}.json"

    payload = {
        "schemaVersion": DRAFT_SCHEMA_VERSION,
        "batchId": batch_id,
        "documents": [asdict(doc) for doc in documents],
    }
    assert_writable(path)
    path.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
    log.info("原文包已写入：%s", path)
    return path


SYSTEM_PROMPT = """你是汽车安全数据整理员，负责把 B 站 UP 主的专栏/视频文案转成结构化 JSON 草稿。

【绝对铁律】
1. 只允许填写原文中明确出现的信息。原文没提到的字段，一律填 null（布尔/数字）、[]（数组）、字符串枚举填 "待核实"/"unknown"。严禁根据车型常识、同平台推测或"行业惯例"补全任何参数。
2. 不得编造碰撞测试成绩。原文没有明确给出"机构 + 成绩 + 年款/规程"，crashTests 必须为空数组 []。
3. 数值必须来自原文。原文只给区间或模糊描述（如"三十多万"）时，填在对应 note 字段并说明原文措辞，数值字段留 null。
4. 每条提取出的关键事实，都要能在原文里找到原句支撑。拿不准就留空。
5. 只输出 JSON，不要 Markdown 代码块、不要解释文字。

【车型拆分】
一篇文案可能涉及多款车（如"n8l 对比 n9"）。请对每款车各输出一个对象；只在文案中作为参照、没有安全配置描述的车型可以省略。
"""


FIELD_GUIDE = """【字段填写规则】
- id：品牌拼音-车型-年款，全小写短横线，如 "denza-n8l-2025"。原文未给年款时省略年款段。无法确定品牌拼音时用车型英文/代号。
- brand / model：品牌中文名、展示车名。
- code：大写短代码，如 "DENZA-N8L-25"。
- energyType："ice" | "hybrid" | "ev"，原文未明确写动力形式则 null。
- bodyType："sedan" | "suv" | "mpv"，原文未明确则 null。
- price：msrpMin/msrpMax 单位万元。原文给"30万级别""33万"等表述可折算为数值并写进 note 说明原文措辞；只给模糊区间则数值留 null。
- safetyTags：仅在原文明确支持时勾选，可选值见下。
- crashTests：每条需含 agency / testYear / protocolVersion / testedTrim。原文只说"中保研全G"没有年款时，testYear 留 null 并在 additionalNotes 写原文表述。
- hardware.airbags：baseCount 写原文明确的气囊总数（如"9气囊"→9）。curtainStandard/knee/center/rearSide 只在原文明确提到时填 true/false，否则 null。
- hardware.seatbelts.front / rear：type 只能取枚举值。原文说"预紧+限力"按是否明确"主动/电机式"区分"电机预紧限力"与"火药预紧限力"；只写"预警安全带"这种含糊表述，type 填 "待核实" 并在 note 抄录原文。
- hardware.bodyStructure：highStrengthSteelRatio / hotFormedSteelRatio 只接受原文明确百分比，否则 null。frontBumperMaterial 抄原文材质描述。
- hardware.batterySafety：纯燃油填 null；新能源但原文未提电池安全则 null。
- groupAdvice.oneLiner：用原文作者自己的结论口吻概括，不得加入原文没有的判断。
- groupAdvice.consensusLevel：原文有明确褒贬结论才填对应值，否则 "pending-review"。
- domestcDiffNote 类字段（crashTests[].domesticDiffNote）只填原文明确提到的国内外差异。
"""


def build_prompt(documents: list[SourceDocument]) -> str:
    """构造清洗提示词：schema 约束 + 原文。"""

    ref = schema_reference()
    skeleton = json.dumps(ref["skeleton"], ensure_ascii=False, indent=2)
    enums = json.dumps(ref["enums"], ensure_ascii=False, indent=2)

    blocks: list[str] = []
    for idx, doc in enumerate(documents, start=1):
        meta_lines = [
            f"来源序号：{idx}",
            f"来源类型：{doc.source_type}",
            f"来源ID：{doc.source_id}",
            f"标题：{doc.title}",
            f"UP主：{doc.author}",
            f"发布日期：{doc.publish_date}",
            f"链接：{doc.url}",
        ]
        if doc.collection_name:
            meta_lines.append(f"所属合集：{doc.collection_name}（rl{doc.collection_id}）")
        if doc.transcript_method:
            meta_lines.append(f"文本来源：{doc.transcript_method} 转写")
        blocks.append(
            "=== 原文开始 ===\n"
            + "\n".join(meta_lines)
            + "\n--- 正文 ---\n"
            + (doc.text or "（正文为空）")
            + "\n=== 原文结束 ==="
        )

    return (
        SYSTEM_PROMPT
        + "\n"
        + FIELD_GUIDE
        + "\n【合法枚举值】\n"
        + enums
        + "\n【输出骨架（字段齐全，缺失即 null）】\n"
        + skeleton
        + "\n【输出格式】\n"
        + '返回 JSON 对象：{"cars": [ ... ], "skipped": [{"name": "...", "reason": "..."}]}'
        + "\n- cars：每款车一个对象，字段与骨架一致。"
        + "\n- 无法归属到具体车型的泛泛内容不要产出 car 对象，放 skipped 并说明原因。"
        + "\n\n"
        + "\n\n".join(blocks)
    )


def write_prompt(prompt: str, batch_id: str) -> Path:
    """把提示词落盘，方便 agent 通道或人工复用。"""

    STAGING_DIR.mkdir(parents=True, exist_ok=True)
    path = STAGING_DIR / f"{batch_id}.prompt.md"
    assert_writable(path)
    path.write_text(prompt, encoding="utf-8")
    log.info("清洗提示词已写入：%s", path)
    return path


def read_staging(path: Path) -> list[SourceDocument]:
    """读回原文包（用于 --from-staging 重跑）。"""

    payload = json.loads(Path(path).read_text(encoding="utf-8"))
    documents: list[SourceDocument] = []
    for item in payload.get("documents") or []:
        documents.append(
            SourceDocument(
                source_type=item.get("source_type", ""),
                source_id=str(item.get("source_id", "")),
                title=item.get("title", ""),
                text=item.get("text", ""),
                url=item.get("url", ""),
                publish_date=item.get("publish_date", ""),
                author=item.get("author", ""),
                collection_id=item.get("collection_id"),
                collection_name=item.get("collection_name"),
                reference_images=list(item.get("reference_images") or []),
                transcript_method=item.get("transcript_method", ""),
                warnings=list(item.get("warnings") or []),
            )
        )
    return documents


def load_extraction_payload(path: Path) -> dict:
    """读取 agent / deepseek 通道产出的结构化 JSON。"""

    raw = Path(path).read_text(encoding="utf-8").strip()
    # 容忍模型误加代码块围栏
    if raw.startswith("```"):
        raw = raw.split("```", 2)[1]
        if raw.lstrip().startswith("json"):
            raw = raw.lstrip()[4:]
        raw = raw.rsplit("```", 1)[0]

    payload = json.loads(raw)
    if isinstance(payload, list):
        return {"cars": payload, "skipped": []}
    if not isinstance(payload, dict):
        raise ValueError("抽取结果必须是 JSON 对象或数组")
    return payload
