"""B 站链接解析：展开 b23.tv 短链、归一化为可采集的资源标识。"""

from __future__ import annotations

import logging
import re
from dataclasses import dataclass
from enum import Enum
from urllib.parse import parse_qs, urlparse

import httpx

from .config import DESKTOP_UA, SHORT_HOSTS, Settings

log = logging.getLogger(__name__)

# /read/cv44968872 、 /read/mobile?id=44968872 、 /read/id/44968872
CV_PATH_RES = (
    re.compile(r"/read/cv(\d+)"),
    re.compile(r"/read/id/(\d+)"),
)
# /read/readlist/rl1028748
RL_PATH_RES = (
    re.compile(r"/read/readlist/rl(\d+)"),
    re.compile(r"/read/list/rl(\d+)"),
)
BV_PATH_RE = re.compile(r"/video/(BV[0-9A-Za-z]{10})")
AV_PATH_RE = re.compile(r"/video/av(\d+)", re.IGNORECASE)

BV_LOOSE_RE = re.compile(r"(BV[0-9A-Za-z]{10})")
AV_LOOSE_RE = re.compile(r"\bav(\d+)\b", re.IGNORECASE)
RL_LOOSE_RE = re.compile(r"\brl(\d+)\b")
CV_LOOSE_RE = re.compile(r"\bcv(\d+)\b", re.IGNORECASE)


class ResourceKind(str, Enum):
    ARTICLE = "article"
    ARTICLE_LIST = "article_list"
    VIDEO = "video"


KIND_LABELS = {
    ResourceKind.ARTICLE: "专栏",
    ResourceKind.ARTICLE_LIST: "专栏合集",
    ResourceKind.VIDEO: "视频",
}


@dataclass
class Resource:
    """解析后的采集目标。"""

    kind: ResourceKind
    #: 文章 cv 号数字部分 / 合集 rl 号数字部分 / 视频 BV 号或 av 号
    media_id: str
    #: 用户传入的原始链接
    raw_input: str
    #: 归一化后的标准链接（已剥离追踪参数）
    canonical_url: str
    #: 展开短链后的落地链接，便于溯源
    resolved_url: str = ""

    @property
    def label(self) -> str:
        return KIND_LABELS[self.kind]

    @property
    def source_id(self) -> str:
        """用于草稿文件名与溯源标记的稳定来源 ID。"""

        if self.kind is ResourceKind.ARTICLE:
            return f"cv{self.media_id}"
        if self.kind is ResourceKind.ARTICLE_LIST:
            return f"rl{self.media_id}"
        return self.media_id

    def __str__(self) -> str:
        return f"{self.label} {self.source_id}"


def expand_short_url(client: httpx.Client, url: str) -> str:
    """跟随 b23.tv / bili2233.cn 跳转，得到真实链接。"""

    host = (urlparse(url).hostname or "").lower()
    if host not in SHORT_HOSTS:
        return url

    try:
        response = client.get(url, headers={"User-Agent": DESKTOP_UA}, follow_redirects=True)
    except httpx.HTTPError as exc:
        log.error("短链展开失败：%s（%s）", url, exc)
        raise

    final = str(response.url)
    if final.rstrip("/") == url.rstrip("/"):
        log.warning("短链未发生跳转，可能已失效：%s", url)
    else:
        log.info("短链展开：%s -> %s", url, final)
    return final


def _canonical_url(kind: ResourceKind, media_id: str, resolved: str) -> str:
    if kind is ResourceKind.ARTICLE:
        return f"https://www.bilibili.com/read/cv{media_id}"
    if kind is ResourceKind.ARTICLE_LIST:
        return f"https://www.bilibili.com/read/readlist/rl{media_id}"
    page = (parse_qs(urlparse(resolved).query).get("p") or [""])[0]
    suffix = f"?p={page}" if page and page not in {"1", ""} else ""
    return f"https://www.bilibili.com/video/{media_id}{suffix}"


def _first_match(patterns: tuple[re.Pattern[str], ...], text: str) -> re.Match[str] | None:
    for pattern in patterns:
        found = pattern.search(text)
        if found:
            return found
    return None


def classify(resolved_url: str, raw_input: str) -> Resource:
    """从落地链接判定资源类型与编号。合集/视频优先于单篇文章。"""

    parsed = urlparse(resolved_url)
    path = parsed.path or ""

    match = _first_match(RL_PATH_RES, path)
    if match:
        media_id = match.group(1)
        kind = ResourceKind.ARTICLE_LIST
    else:
        match = BV_PATH_RE.search(path)
        if match:
            media_id = match.group(1)
            kind = ResourceKind.VIDEO
        else:
            match = AV_PATH_RE.search(path)
            if match:
                media_id = f"av{match.group(1)}"
                kind = ResourceKind.VIDEO
            else:
                match = _first_match(CV_PATH_RES, path)
                if match:
                    media_id = match.group(1)
                    kind = ResourceKind.ARTICLE
                else:
                    # 兜底：从整条 URL（含 query）里捞裸编号
                    loose = BV_LOOSE_RE.search(resolved_url)
                    if loose:
                        return Resource(
                            ResourceKind.VIDEO,
                            loose.group(1),
                            raw_input,
                            _canonical_url(ResourceKind.VIDEO, loose.group(1), resolved_url),
                            resolved_url,
                        )
                    rl_loose = RL_LOOSE_RE.search(resolved_url)
                    if rl_loose:
                        return Resource(
                            ResourceKind.ARTICLE_LIST,
                            rl_loose.group(1),
                            raw_input,
                            _canonical_url(
                                ResourceKind.ARTICLE_LIST, rl_loose.group(1), resolved_url
                            ),
                            resolved_url,
                        )
                    cv_loose = CV_LOOSE_RE.search(resolved_url)
                    if cv_loose:
                        return Resource(
                            ResourceKind.ARTICLE,
                            cv_loose.group(1),
                            raw_input,
                            _canonical_url(ResourceKind.ARTICLE, cv_loose.group(1), resolved_url),
                            resolved_url,
                        )
                    raise ValueError(f"无法识别的 B 站链接：{raw_input} -> {resolved_url}")

    return Resource(
        kind,
        media_id,
        raw_input,
        _canonical_url(kind, media_id, resolved_url),
        resolved_url,
    )


def _from_bare_id(raw: str) -> Resource | None:
    """支持直接粘贴裸编号：BV 号 / av 号 / cv 号 / rl 号。"""

    if BV_LOOSE_RE.fullmatch(raw):
        return Resource(
            ResourceKind.VIDEO, raw, raw, _canonical_url(ResourceKind.VIDEO, raw, ""), ""
        )
    for pattern, kind in (
        (RL_LOOSE_RE, ResourceKind.ARTICLE_LIST),
        (CV_LOOSE_RE, ResourceKind.ARTICLE),
    ):
        match = pattern.fullmatch(raw)
        if match:
            media_id = match.group(1)
            return Resource(kind, media_id, raw, _canonical_url(kind, media_id, ""), "")
    match = AV_LOOSE_RE.fullmatch(raw)
    if match:
        media_id = f"av{match.group(1)}"
        return Resource(ResourceKind.VIDEO, media_id, raw, _canonical_url(ResourceKind.VIDEO, media_id, ""), "")
    return None


def resolve(client: httpx.Client, raw: str, settings: Settings) -> Resource:
    """把一条用户输入解析为 Resource。"""

    raw = (raw or "").strip()
    if not raw:
        raise ValueError("空链接")

    if not raw.lower().startswith(("http://", "https://")):
        resource = _from_bare_id(raw)
        if resource is None:
            raise ValueError(f"无法识别的输入：{raw}")
        return resource

    resolved = expand_short_url(client, raw)
    return classify(resolved, raw)


def resolve_all(client: httpx.Client, inputs: list[str], settings: Settings) -> list[Resource]:
    """批量解析并按 (类型, 编号) 去重。"""

    seen: set[tuple[str, str]] = set()
    results: list[Resource] = []

    for raw in inputs:
        try:
            resource = resolve(client, raw, settings)
        except (ValueError, httpx.HTTPError) as exc:
            log.error("跳过无法解析的链接 %s：%s", raw, exc)
            continue

        key = (resource.kind.value, resource.media_id)
        if key in seen:
            log.info("重复链接已跳过：%s", resource)
            continue
        seen.add(key)
        results.append(resource)

    return results
