"""视频抓取：优先 B 站 CC/AI 字幕，其次 yt-dlp 仅音频 + faster-whisper 本地转写。"""

from __future__ import annotations

import json
import logging
import shutil
import subprocess
import sys
from dataclasses import dataclass, field
from pathlib import Path

import httpx

from .article import ts_to_date
from .config import AUDIO_DIR, Settings
from .models import ensure_model
from .http import BiliError, get_json, polite_sleep
from .resolver import Resource, ResourceKind

log = logging.getLogger(__name__)

VIEW_API = "https://api.bilibili.com/x/web-interface/view"
PLAYER_API = "https://api.bilibili.com/x/player/v2"
PLAYER_WBI_API = "https://api.bilibili.com/x/player/wbi/v2"
CID_API = "https://api.bilibili.com/x/player/pagelist"

#: 字幕来源优先级：人工 CC 高于 AI 生成
SUBTITLE_LANG_PRIORITY = ("zh-CN", "zh-Hans", "zh", "ai-zh", "zh-TW", "zh-Hant", "ai-en", "en")


class SubtitleUnavailable(RuntimeError):
    """接口侧没有可用字幕。"""


@dataclass
class SubtitleSegment:
    start: float
    end: float
    text: str


@dataclass
class VideoInfo:
    """视频元信息。"""

    bvid: str
    aid: int
    cid: int
    title: str
    pubdate: int
    pubdate_str: str
    url: str
    owner: str = ""
    owner_mid: int | None = None
    description: str = ""
    duration: int = 0
    pages: int = 1


@dataclass
class Transcript:
    """转写结果，text 为合并后的纯文本。"""

    text: str
    segments: list[SubtitleSegment] = field(default_factory=list)
    #: "cc"（人工/AI 接口字幕）或 "whisper"（本地转写）
    method: str = ""
    language: str = ""
    #: 降级或异常说明
    note: str | None = None

    @property
    def char_count(self) -> int:
        return len(self.text)


@dataclass
class VideoContent:
    """一个视频的完整抓取结果。"""

    info: VideoInfo
    transcript: Transcript | None = None
    cover_url: str = ""
    #: 字幕/转写都拿不到时的处置说明
    warning: str | None = None


def _normalize_bvid(client: httpx.Client, media_id: str, settings: Settings) -> str:
    """av 号转 BV 号；已是 BV 直接返回。"""

    if media_id.lower().startswith("bv"):
        return media_id

    if media_id.lower().startswith("av"):
        aid = media_id[2:]
        data = get_json(
            client,
            VIEW_API,
            settings,
            params={"aid": aid},
        )
        bvid = data.get("bvid")
        if not bvid:
            raise BiliError(-1, f"av 号转 BV 失败：{media_id}")
        return str(bvid)

    raise BiliError(-1, f"无法识别的视频号：{media_id}")


def fetch_video_info(client: httpx.Client, resource: Resource, settings: Settings) -> VideoInfo:
    """调用 view 接口拿标题、发布时间、cid 等。"""

    if resource.kind is not ResourceKind.VIDEO:
        raise ValueError(f"不是视频资源：{resource}")

    bvid = _normalize_bvid(client, resource.media_id, settings)
    data = get_json(
        client,
        VIEW_API,
        settings,
        params={"bvid": bvid},
        referer=resource.canonical_url or "https://www.bilibili.com/",
    )

    pages = data.get("pages") or []
    first_page = pages[0] if pages else {}
    cid = data.get("cid") or first_page.get("cid")
    if not cid:
        raise BiliError(-1, f"拿不到 cid：{bvid}")

    owner = data.get("owner") or {}
    pubdate = int(data.get("pubdate") or data.get("ctime") or 0)

    return VideoInfo(
        bvid=bvid,
        aid=int(data.get("aid") or 0),
        cid=int(cid),
        title=str(data.get("title") or "").strip(),
        pubdate=pubdate,
        pubdate_str=ts_to_date(pubdate),
        url=f"https://www.bilibili.com/video/{bvid}",
        owner=str(owner.get("name") or "").strip(),
        owner_mid=owner.get("mid"),
        description=str(data.get("desc") or "").strip(),
        duration=int(data.get("duration") or first_page.get("duration") or 0),
        pages=max(1, len(pages)),
    )


def _pick_subtitle(subtitles: list[dict]) -> dict | None:
    """按语言优先级挑选字幕轨。"""

    if not subtitles:
        return None

    def score(item: dict) -> tuple[int, int]:
        lang = str(item.get("lan") or "")
        try:
            rank = SUBTITLE_LANG_PRIORITY.index(lang)
        except ValueError:
            rank = len(SUBTITLE_LANG_PRIORITY)
        # 同优先级下 AI 字幕排后
        is_ai = 1 if lang.startswith("ai-") else 0
        return (rank, is_ai)

    return sorted(subtitles, key=score)[0]


def fetch_subtitle(
    client: httpx.Client, info: VideoInfo, settings: Settings
) -> Transcript:
    """从 player 接口尝试获取 CC / AI 字幕并下载 JSON。"""

    referer = info.url
    data: dict = {}
    last_error: Exception | None = None

    for api in (PLAYER_API, PLAYER_WBI_API):
        try:
            data = get_json(
                client,
                api,
                settings,
                params={"aid": info.aid, "cid": info.cid},
                referer=referer,
            )
            break
        except (BiliError, httpx.HTTPError) as exc:
            last_error = exc
            log.debug("字幕接口 %s 失败：%s", api, exc)
            data = {}

    if not data:
        raise SubtitleUnavailable(f"字幕接口不可用：{last_error}")

    subtitle_block = data.get("subtitle") or {}
    subtitles = subtitle_block.get("subtitles") or []
    track = _pick_subtitle(subtitles)

    if not track:
        raise SubtitleUnavailable("接口返回字幕列表为空（该视频无 CC / AI 字幕）")

    subtitle_url = str(track.get("subtitle_url") or "").strip()
    if not subtitle_url:
        raise SubtitleUnavailable("字幕条目缺少 subtitle_url")
    if subtitle_url.startswith("//"):
        subtitle_url = f"https:{subtitle_url}"

    try:
        response = client.get(subtitle_url, headers={"Referer": referer})
        response.raise_for_status()
        payload = response.json()
    except (httpx.HTTPError, ValueError) as exc:
        raise SubtitleUnavailable(f"字幕文件下载失败：{exc}") from exc

    body = payload.get("body") or []
    segments: list[SubtitleSegment] = []
    for item in body:
        text = str(item.get("content") or "").strip()
        if not text:
            continue
        segments.append(
            SubtitleSegment(
                start=float(item.get("from") or 0.0),
                end=float(item.get("to") or 0.0),
                text=text,
            )
        )

    if not segments:
        raise SubtitleUnavailable("字幕内容为空")

    return Transcript(
        text=join_segments(segments),
        segments=segments,
        method="cc",
        language=str(track.get("lan") or ""),
        note=f"来源：B 站字幕轨 {track.get('lan')}（{track.get('lan_doc') or '未标注'}）",
    )


def join_segments(segments: list[SubtitleSegment]) -> str:
    """把字幕行合并成段落文本：字幕换行常切碎句意，优先按句末标点断句。"""

    buffer = "".join(seg.text.strip() for seg in segments if seg.text.strip())
    if not buffer:
        return ""

    # 句末标点后补换行，便于后续清洗阅读
    for mark in ("。", "！", "？", "；"):
        buffer = buffer.replace(mark, f"{mark}\n")

    lines = [line.strip() for line in buffer.splitlines()]
    return "\n".join(line for line in lines if line)


def find_ffmpeg() -> str | None:
    """定位 ffmpeg（whisper 解码需要）。"""

    for name in ("ffmpeg", "ffmpeg.exe"):
        found = shutil.which(name)
        if found:
            return found
    return None


def download_audio(info: VideoInfo, settings: Settings, out_dir: Path | None = None) -> Path:
    """用 yt-dlp 仅下载音频为 16k 单声道 wav。"""

    out_dir = out_dir or AUDIO_DIR
    out_dir.mkdir(parents=True, exist_ok=True)
    target_template = str(out_dir / f"{info.bvid}.%(ext)s")
    expected = out_dir / f"{info.bvid}.wav"

    if expected.exists() and expected.stat().st_size > 0:
        log.info("音频已存在，跳过下载：%s", expected)
        return expected

    cmd = [
        sys.executable,
        "-m",
        "yt_dlp",
        "--no-playlist",
        "--quiet",
        "--no-warnings",
        "-f",
        "bestaudio/best",
        "-x",
        "--audio-format",
        "wav",
        "--postprocessor-args",
        "-ar 16000 -ac 1",
        "-o",
        target_template,
        info.url,
    ]

    log.info("开始下载音频：%s", info.url)
    completed = subprocess.run(cmd, capture_output=True, text=True, encoding="utf-8", errors="replace")
    if completed.returncode != 0:
        detail = (completed.stderr or completed.stdout or "").strip().splitlines()
        tail = " | ".join(detail[-4:]) if detail else "无输出"
        raise RuntimeError(f"yt-dlp 下载音频失败（exit {completed.returncode}）：{tail}")

    if not expected.exists():
        candidates = list(out_dir.glob(f"{info.bvid}.*"))
        if not candidates:
            raise RuntimeError("yt-dlp 执行完成但未生成音频文件")
        expected = candidates[0]

    log.info("音频就绪：%s", expected)
    return expected


def transcribe_audio(audio_path: Path, settings: Settings) -> Transcript:
    """用 faster-whisper 本地转写。"""

    try:
        from faster_whisper import WhisperModel  # 延迟导入，避免无该依赖时启动失败
    except ImportError as exc:  # pragma: no cover - 取决于运行环境
        raise RuntimeError(
            "未安装 faster-whisper。请执行：uv sync --extra whisper"
        ) from exc

    # 权重由本包直接下载到 workspace，绕开 huggingface_hub 在沙箱下的权限问题
    model_path = ensure_model(settings.whisper_model, settings.hf_endpoint)

    log.info(
        "加载 whisper 模型 %s（device=%s, compute_type=%s）",
        settings.whisper_model,
        settings.whisper_device,
        settings.whisper_compute_type,
    )
    model = WhisperModel(
        str(model_path),
        device=settings.whisper_device,
        compute_type=settings.whisper_compute_type,
    )

    log.info("开始本地转写：%s", audio_path.name)
    segments_iter, info = model.transcribe(
        str(audio_path),
        language="zh",
        vad_filter=True,
        beam_size=5,
        initial_prompt="以下是汽车安全领域的普通话内容，涉及气囊、安全带、防撞梁、碰撞测试等术语。",
    )

    segments: list[SubtitleSegment] = []
    for seg in segments_iter:
        text = (seg.text or "").strip()
        if not text:
            continue
        segments.append(
            SubtitleSegment(start=float(seg.start or 0.0), end=float(seg.end or 0.0), text=text)
        )

    if not segments:
        raise RuntimeError("faster-whisper 未产出任何文本片段")

    duration = float(getattr(info, "duration", 0.0) or 0.0)
    return Transcript(
        text=join_segments(segments),
        segments=segments,
        method="whisper",
        language="zh",
        note=(
            f"本地 faster-whisper 转写（模型 {settings.whisper_model}"
            + (f"，音频 {duration:.0f}s" if duration else "")
            + "），未经人工校对"
        ),
    )


def fetch_video(
    client: httpx.Client,
    resource: Resource,
    settings: Settings,
    *,
    allow_whisper: bool = True,
) -> VideoContent:
    """完整抓取流程：元信息 -> 字幕 -> （可选）音频转写。"""

    info = fetch_video_info(client, resource, settings)
    log.info("视频《%s》%s 发布 %s，UP 主 %s", info.title, info.bvid, info.pubdate_str, info.owner)

    content = VideoContent(info=info)

    try:
        transcript = fetch_subtitle(client, info, settings)
        log.info("已获取字幕：%s（%d 字）", transcript.language, transcript.char_count)
        content.transcript = transcript
        return content
    except SubtitleUnavailable as exc:
        log.warning("未获取到 B 站字幕：%s", exc)

    if not allow_whisper:
        content.warning = (
            "该视频无 CC/AI 字幕，且已禁用本地转写（--no-whisper）。"
            "如需正文，请重新运行并允许 whisper 兜底，或手工补充文案。"
        )
        return content

    ffmpeg_path = find_ffmpeg()
    if not ffmpeg_path:
        content.warning = (
            "该视频无 CC/AI 字幕，且未检测到 ffmpeg，无法进行本地音频转写。"
            "请安装 ffmpeg 后重试。"
        )
        return content

    try:
        polite_sleep(settings)
        audio_path = download_audio(info, settings)
        content.transcript = transcribe_audio(audio_path, settings)
        log.info("本地转写完成：%d 字", content.transcript.char_count)
    except Exception as exc:  # noqa: BLE001 - 兜底链路任一环节失败都不应中断批量任务
        log.error("本地转写失败：%s", exc)
        content.warning = (
            f"该视频无 CC/AI 字幕，本地音频转写失败：{exc}。"
            "可尝试安装 ffmpeg / 执行 `uv sync --extra whisper` 后重试。"
        )

    return content
