"""专栏与专栏合集抓取：只拿纯文本正文、标题、发布时间与正文图片 URL。"""

from __future__ import annotations

import html
import json
import logging
import re
import time
from dataclasses import dataclass, field
from datetime import datetime, timezone

import httpx

from .config import Settings
from .http import BiliError, get_json, polite_sleep
from .resolver import Resource, ResourceKind

log = logging.getLogger(__name__)

ART_LIST_API = "https://api.bilibili.com/x/article/list/web/articles"
ART_VIEW_API = "https://api.bilibili.com/x/article/view"
OPUS_DETAIL_API = "https://api.bilibili.com/x/polymer/web-dynamic/v1/opus/detail"

# 段落类型：1 = 纯文本，2 = 图片
PARA_TEXT = 1
PARA_IMAGE = 2

# 正文里可能出现的图片标签（接口偶尔返回富文本）
IMG_TAG_RE = re.compile(r"<img[^>]+?src=[\"']([^\"']+)[\"']", re.IGNORECASE)
IMG_URL_RE = re.compile(r"https?://[^\s\"'<>\\]+?\.(?:jpg|jpeg|png|gif|webp)", re.IGNORECASE)
# 需要保留的段落分隔标签
BLOCK_TAG_RE = re.compile(r"</?(?:p|div|br|h[1-6]|li|blockquote|tr)[^>]*>", re.IGNORECASE)
ANY_TAG_RE = re.compile(r"<[^>]+>")
MULTI_BLANK_RE = re.compile(r"\n{3,}")
TRAILING_SPACE_RE = re.compile(r"[ \t]+\n")


@dataclass
class ArticleMeta:
    """合集中的单篇文章条目（列表接口返回，不含正文）。"""

    cvid: int
    title: str
    publish_time: int
    summary: str = ""
    words: int = 0
    image_urls: list[str] = field(default_factory=list)
    #: 动态 ID，opus/detail 接口需要的 id；合集列表接口会直接提供
    dyn_id: str | None = None

    @property
    def publish_date(self) -> str:
        return ts_to_date(self.publish_time)

    @property
    def url(self) -> str:
        return f"https://www.bilibili.com/read/cv{self.cvid}"


@dataclass
class ArticleContent:
    """抓取完成的单篇文章。"""

    cvid: int
    title: str
    text: str
    publish_time: int
    publish_date: str
    url: str
    author: str = ""
    author_mid: int | None = None
    image_urls: list[str] = field(default_factory=list)
    summary: str = ""
    words: int = 0
    collection_id: str | None = None
    collection_name: str | None = None
    #: 正文空或过短时置位，用于在草稿里如实标注
    warning: str | None = None

    @property
    def char_count(self) -> int:
        return len(self.text)


@dataclass
class ArticleCollection:
    """专栏合集元信息。"""

    rlid: str
    name: str
    mid: int | None = None
    summary: str = ""
    articles_count: int = 0
    update_time: int = 0
    articles: list[ArticleMeta] = field(default_factory=list)
    url: str = ""

    @property
    def publish_date(self) -> str:
        return ts_to_date(self.update_time)


def ts_to_date(timestamp: int | None) -> str:
    """Unix 秒 -> 本地日期 YYYY-MM-DD（无效时返回空串，绝不编造）。"""

    if not timestamp or timestamp <= 0:
        return ""
    try:
        return datetime.fromtimestamp(int(timestamp), tz=timezone.utc).astimezone().strftime(
            "%Y-%m-%d"
        )
    except (OverflowError, OSError, ValueError):
        return ""


def html_to_text(raw: str) -> str:
    """把可能含标签的正文转成干净纯文本。"""

    if not raw:
        return ""

    text = raw
    if "<" in text:
        # 保留块级边界为换行，再做标签剥离
        text = re.sub(r"<br\s*/?>", "\n", text, flags=re.IGNORECASE)
        text = BLOCK_TAG_RE.sub("\n", text)
        text = ANY_TAG_RE.sub("", text)

    text = html.unescape(text)
    # 常见排版噪声
    text = text.replace("\r\n", "\n").replace("\r", "\n")
    text = text.replace("\u200b", "").replace("\ufeff", "")
    text = re.sub(r"\xa0", " ", text)
    text = TRAILING_SPACE_RE.sub("\n", text)
    text = MULTI_BLANK_RE.sub("\n\n", text)
    return text.strip()


def extract_images(raw_content: str, declared: list[str] | None) -> list[str]:
    """提取正文图片 URL：标签内 src + 声明字段 + 正文裸 URL，保序去重。"""

    urls: list[str] = []

    def push(value: str) -> None:
        value = (value or "").strip()
        if not value:
            return
        if value.startswith("//"):
            value = f"https:{value}"
        if not value.startswith(("http://", "https://")):
            return
        if value not in urls:
            urls.append(value)

    if raw_content:
        for match in IMG_TAG_RE.finditer(raw_content):
            push(match.group(1))
        for match in IMG_URL_RE.finditer(raw_content):
            push(match.group(0))

    for value in declared or []:
        push(str(value))

    return urls


def fetch_collection(
    client: httpx.Client,
    resource: Resource,
    settings: Settings,
    *,
    limit: int | None = None,
) -> tuple[ArticleCollection, list[ArticleContent]]:
    """抓取专栏合集：先取目录，再逐篇取正文。"""

    if resource.kind is not ResourceKind.ARTICLE_LIST:
        raise ValueError(f"不是专栏合集：{resource}")

    referer = resource.canonical_url
    data = get_json(
        client,
        ART_LIST_API,
        settings,
        params={"id": resource.media_id},
        referer=referer,
    )

    meta = data.get("list") or {}
    raw_articles = data.get("articles") or []

    collection = ArticleCollection(
        rlid=resource.media_id,
        name=str(meta.get("name") or "").strip() or f"合集 rl{resource.media_id}",
        mid=meta.get("mid"),
        summary=str(meta.get("summary") or "").strip(),
        articles_count=int(meta.get("articles_count") or len(raw_articles)),
        update_time=int(meta.get("update_time") or meta.get("publish_time") or 0),
        url=resource.canonical_url,
    )

    for item in raw_articles:
        try:
            collection.articles.append(
                ArticleMeta(
                    cvid=int(item.get("id")),
                    title=str(item.get("title") or "").strip(),
                    publish_time=int(item.get("publish_time") or 0),
                    summary=str(item.get("summary") or "").strip(),
                    words=int(item.get("words") or 0),
                    image_urls=[str(u) for u in (item.get("image_urls") or [])],
                    dyn_id=str(item.get("dyn_id_str") or "") or None,
                )
            )
        except (TypeError, ValueError):
            log.warning("跳过异常合集条目：%s", item.get("id"))

    log.info(
        "合集《%s》rl%s 共 %d 篇（接口声明 %d 篇）",
        collection.name,
        collection.rlid,
        len(collection.articles),
        collection.articles_count,
    )

    selected = collection.articles[:limit] if limit else collection.articles
    if limit and limit < len(collection.articles):
        log.info("按 --limit %d 仅抓取前 %d 篇", limit, len(selected))

    contents: list[ArticleContent] = []
    for index, article_meta in enumerate(selected, start=1):
        log.info("[%d/%d] 抓取专栏 cv%d %s", index, len(selected), article_meta.cvid, article_meta.title)
        try:
            content = fetch_article(
                client,
                article_meta,
                settings,
                collection_id=collection.rlid,
                collection_name=collection.name,
            )
        except (BiliError, httpx.HTTPError) as exc:
            log.error("专栏 cv%d 抓取失败：%s", article_meta.cvid, exc)
            contents.append(
                ArticleContent(
                    cvid=article_meta.cvid,
                    title=article_meta.title,
                    text="",
                    publish_time=article_meta.publish_time,
                    publish_date=article_meta.publish_date,
                    url=article_meta.url,
                    image_urls=article_meta.image_urls,
                    summary=article_meta.summary,
                    collection_id=collection.rlid,
                    collection_name=collection.name,
                    warning=f"正文抓取失败：{exc}",
                )
            )
            continue

        contents.append(content)
        if index < len(selected):
            polite_sleep(settings)

    return collection, contents


def fetch_article(
    client: httpx.Client,
    meta: ArticleMeta,
    settings: Settings,
    *,
    collection_id: str | None = None,
    collection_name: str | None = None,
) -> ArticleContent:
    """抓取单篇专栏正文。

    主通道用 opus/detail（实测稳定、无需登录），拿不到时降级到 article/view。
    """

    text = ""
    images: list[str] = []
    author = ""
    author_mid: int | None = None
    publish_time = meta.publish_time
    title = meta.title
    summary = meta.summary
    channel = ""

    try:
        opus = _fetch_opus(client, meta, settings)
    except (BiliError, httpx.HTTPError, KeyError, TypeError, IndexError) as exc:
        log.debug("opus 通道失败（cv%d）：%s", meta.cvid, exc)
        opus = None

    if opus:
        text = opus["text"]
        images = opus["images"]
        author = opus["author"]
        author_mid = opus["author_mid"]
        publish_time = opus["publish_time"] or publish_time
        title = opus["title"] or title
        channel = "opus"

    if not text:
        log.info("opus 通道未取到正文，降级 article/view：cv%d", meta.cvid)
        data = get_json(
            client,
            ART_VIEW_API,
            settings,
            params={"id": meta.cvid},
            referer=meta.url,
        )
        raw_content = str(data.get("content") or "")
        text = html_to_text(raw_content)
        images = extract_images(raw_content, list(data.get("image_urls") or []) or meta.image_urls)
        author_info = data.get("author") or {}
        author = author or str(author_info.get("name") or "").strip()
        author_mid = author_mid or author_info.get("mid")
        publish_time = int(data.get("publish_time") or publish_time or 0)
        title = str(data.get("title") or title).strip()
        summary = str(data.get("summary") or summary or "").strip()
        channel = "article_view"

    if not images:
        images = list(meta.image_urls)

    publish_date = ts_to_date(publish_time) or meta.publish_date

    warning: str | None = None
    if not text:
        warning = "所有正文通道均未取到内容（可能触发风控或文章已删除），未做任何补全"
    elif len(text) < 50:
        warning = f"正文仅 {len(text)} 字，疑似截断，建议人工复核"

    log.debug("cv%d 正文来源：%s（%d 字）", meta.cvid, channel or "无", len(text))

    return ArticleContent(
        cvid=meta.cvid,
        title=title,
        text=text,
        publish_time=publish_time,
        publish_date=publish_date,
        url=meta.url,
        author=author,
        author_mid=author_mid,
        image_urls=images,
        summary=summary,
        words=len(text),
        collection_id=collection_id,
        collection_name=collection_name,
        warning=warning,
    )


def _fetch_opus(
    client: httpx.Client,
    meta: ArticleMeta,
    settings: Settings,
) -> dict:
    """通过 opus/detail 接口取正文段落与图片。

    需要文章的 dyn_id_str（动态 ID），合集列表接口会直接返回；
    单篇散文章则先用 article/view 之外的方式拿不到，故调用方需容忍失败。
    """

    dyn_id = meta.dyn_id or meta.cvid
    data = get_json(
        client,
        OPUS_DETAIL_API,
        settings,
        params={"id": dyn_id, "timezone_offset": -480},
        referer=meta.url,
    )

    item = data.get("item") or {}
    if not item:
        raise KeyError("opus.item 为空")

    modules = {m.get("module_type"): m for m in item.get("modules") or []}

    content = (modules.get("MODULE_TYPE_CONTENT") or {}).get("module_content") or {}
    paragraphs = content.get("paragraphs") or []

    lines: list[str] = []
    images: list[str] = []

    for para in paragraphs:
        para_type = para.get("para_type")
        if para_type == PARA_TEXT:
            nodes = (para.get("text") or {}).get("nodes") or []
            words = "".join(
                (node.get("word") or {}).get("words") or "" for node in nodes
            ).strip()
            if words:
                lines.append(words)
        elif para_type == PARA_IMAGE:
            for pic in (para.get("pic") or {}).get("pics") or []:
                url = str(pic.get("url") or "").strip()
                if url:
                    if url.startswith("//"):
                        url = f"https:{url}"
                    # 统一升级为 https，便于前端直接引用
                    url = url.replace("http://", "https://", 1)
                    if url not in images:
                        images.append(url)

    author_block = (modules.get("MODULE_TYPE_AUTHOR") or {}).get("module_author") or {}
    title_block = (modules.get("MODULE_TYPE_TITLE") or {}).get("module_title") or {}

    raw_title = str(title_block.get("text") or "").strip()
    # opus 的 title 会带 "- 哔哩哔哩" 后缀，去掉
    raw_title = re.sub(r"\s*-\s*哔哩哔哩\s*$", "", raw_title)

    return {
        "text": "\n".join(lines),
        "images": images,
        "author": str(author_block.get("name") or "").strip(),
        "author_mid": author_block.get("mid"),
        "publish_time": int(author_block.get("pub_ts") or 0),
        "title": raw_title,
    }


def fetch_single_article(
    client: httpx.Client,
    resource: Resource,
    settings: Settings,
) -> ArticleContent:
    """抓取单篇散文章（非合集）。

    散文章没有现成的 dyn_id，先尝试 opus/detail 用 cv 号作为 id
    （B 站对部分 cv 号直通），失败则走 article/view。
    """

    cvid = int(resource.media_id)
    meta = ArticleMeta(cvid=cvid, title="", publish_time=0, dyn_id=str(cvid))
    meta.url = resource.canonical_url
    return fetch_article(client, meta, settings)


def save_raw(contents: list[ArticleContent], path: str) -> None:
    """把抓取到的原文原样落盘（调试与人工复核用）。"""

    from pathlib import Path

    from .config import assert_writable

    payload = [
        {
            "cvid": item.cvid,
            "title": item.title,
            "publish_date": item.publish_date,
            "url": item.url,
            "author": item.author,
            "collection_id": item.collection_id,
            "collection_name": item.collection_name,
            "image_urls": item.image_urls,
            "warning": item.warning,
            "text": item.text,
        }
        for item in contents
    ]
    assert_writable(Path(path))
    Path(path).write_text(
        json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8"
    )
    log.info("原文已缓存：%s", path)


def sleep_between_articles(settings: Settings) -> None:
    time.sleep(0)
    polite_sleep(settings)
