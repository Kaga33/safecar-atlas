"""命令行入口。

用法示例：
    uv run bili-ingest https://b23.tv/ienZbKf --limit 2
    uv run bili-ingest https://b23.tv/BiuotkY --extract rules
    uv run bili-ingest --from-staging data/staging/<batch>.json --extractions data/staging/<batch>.result.json
"""

from __future__ import annotations

import argparse
import json
import logging
import sys
from datetime import datetime
from pathlib import Path

from . import DRAFT_SCHEMA_VERSION, __version__
from .article import fetch_collection, fetch_single_article, save_raw
from .config import STAGING_DIR, ensure_dirs, load_settings
from .draft import write_drafts
from .extract import (
    SourceDocument,
    build_prompt,
    document_from_article,
    document_from_video,
    load_extraction_payload,
    read_staging,
    write_prompt,
    write_staging,
)
from .http import BiliError, build_client, polite_sleep
from .llm import DeepSeekError, call_deepseek
from .resolver import ResourceKind, resolve_all
from .rules import build_rule_cars
from .video import fetch_video

log = logging.getLogger("bili_ingest")

EXTRACTORS = ("agent", "rules", "deepseek", "deepseek-then-rules")


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="bili-ingest",
        description="B 站汽车安全 UP 主专栏/视频采集清洗工具（输出 safecar-atlas 草稿 JSON）",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog=(
            "示例：\n"
            "  uv run bili-ingest https://b23.tv/ienZbKf --limit 2\n"
            "  uv run bili-ingest https://b23.tv/BiuotkY --extract rules\n"
            "  uv run bili-ingest https://b23.tv/BiuotkY --no-whisper\n"
        ),
    )
    parser.add_argument("urls", nargs="*", help="B 站链接（支持 b23.tv 短链，可传多个）")
    parser.add_argument(
        "--from-staging",
        type=Path,
        help="跳过抓取，直接从 data/staging/*.json 原文包重新清洗",
    )
    parser.add_argument(
        "--extractions",
        type=Path,
        help="配合 --from-staging：指定 agent/外部产出的结构化 JSON（{cars:[...],skipped:[...]})",
    )
    parser.add_argument(
        "--extract",
        choices=EXTRACTORS,
        default="agent",
        help=(
            "清洗通道：agent=生成原文包+提示词交由 DSH/人工产出（默认）；"
            "rules=内置规则抽取器（无需 key）；"
            "deepseek=调用 DEEPSEEK_API_KEY；"
            "deepseek-then-rules=DeepSeek 失败时回退规则"
        ),
    )
    parser.add_argument("--limit", type=int, default=None, help="专栏合集最多抓取前 N 篇")
    parser.add_argument("--out", type=Path, default=None, help="草稿输出目录（默认 data/drafts）")
    parser.add_argument("--no-whisper", action="store_true", help="禁止音频转写兜底，仅输出降级提示")
    parser.add_argument("--model-size", default=None, help="faster-whisper 模型档位（tiny/base/small/medium/large-v3）")
    parser.add_argument("--include", action="append", default=None, help="合集内只抓取标题含该关键字的文章（可重复）")
    parser.add_argument("--dry-run", action="store_true", help="只抓取不写草稿（仍会写 staging）")
    parser.add_argument("--verbose", "-v", action="store_true", help="输出调试日志")
    parser.add_argument("--version", action="version", version=f"bili-ingest {__version__}")
    return parser


def setup_logging(verbose: bool) -> None:
    logging.basicConfig(
        level=logging.DEBUG if verbose else logging.INFO,
        format="%(asctime)s %(levelname)-7s %(name)s | %(message)s",
        datefmt="%H:%M:%S",
        stream=sys.stderr,
    )
    # 第三方库降噪
    for noisy in ("httpx", "httpcore", "urllib3", "faster_whisper", "huggingface_hub"):
        logging.getLogger(noisy).setLevel(logging.WARNING)


def new_batch_id() -> str:
    return datetime.now().astimezone().strftime("%Y%m%d-%H%M%S")


def collect_documents(args: argparse.Namespace) -> tuple[list[SourceDocument], str]:
    """抓取阶段：返回原文文档列表与 batch id。"""

    settings = load_settings()
    if args.model_size:
        settings.whisper_model = args.model_size

    batch_id = new_batch_id()
    client = build_client(settings)

    resources = resolve_all(client, args.urls, settings)

    if not resources:
        client.close()
        raise SystemExit("没有可用的 B 站链接，请检查输入。")

    log.info("共解析出 %d 个采集目标：%s", len(resources), "、".join(str(r) for r in resources))

    documents: list[SourceDocument] = []
    raw_articles = []

    try:
        for resource in resources:
            if resource.kind is ResourceKind.ARTICLE_LIST:
                collection, contents = fetch_collection(
                    client, resource, settings, limit=args.limit
                )
                if args.include:
                    keywords = [k.lower() for k in args.include]
                    filtered = [
                        item for item in contents if any(k in item.title.lower() for k in keywords)
                    ]
                    if filtered:
                        contents = filtered
                        log.info("--include 过滤后剩余 %d 篇", len(contents))

                raw_articles.extend(contents)
                documents.extend(document_from_article(item) for item in contents)

            elif resource.kind is ResourceKind.ARTICLE:
                article = fetch_single_article(client, resource, settings)
                raw_articles.append(article)
                documents.append(document_from_article(article))
                polite_sleep(settings)

            else:  # 视频
                video = fetch_video(
                    client, resource, settings, allow_whisper=not args.no_whisper
                )
                documents.append(document_from_video(video))
                polite_sleep(settings)
    finally:
        client.close()

    if raw_articles:
        raw_path = STAGING_DIR / f"{batch_id}.raw.json"
        STAGING_DIR.mkdir(parents=True, exist_ok=True)
        save_raw(raw_articles, str(raw_path))

    return documents, batch_id


def extraction_for_rules(documents: list[SourceDocument]) -> dict:
    """规则通道：每篇文档各自抽取，按文档索引产出 cars。"""

    cars: list[dict] = []
    skipped: list[dict] = []

    for doc in documents:
        produced = build_rule_cars(doc)
        if not produced:
            skipped.append(
                {
                    "name": doc.title,
                    "reason": "正文为空或无法解析出车型，规则通道跳过",
                    "source_id": doc.source_id,
                    "source_url": doc.url,
                }
            )
            continue

        for item in produced:
            # 记录来源，便于后续落盘时定位文档
            item["__source_id"] = doc.source_id
            item["__source_type"] = doc.source_type
            cars.append(item)

    return {"cars": cars, "skipped": skipped}


def run_cleaning(
    documents: list[SourceDocument], args: argparse.Namespace
) -> dict[str, dict]:
    """清洗阶段：返回 {source_id: {cars: [...]}} 映射。"""

    settings = load_settings()

    if args.extract == "rules":
        payload = extraction_for_rules(documents)
        return group_by_source(payload)

    if args.extract in {"deepseek", "deepseek-then-rules"}:
        if not settings.has_deepseek:
            if args.extract == "deepseek":
                raise SystemExit(
                    "未配置 DEEPSEEK_API_KEY。可改用 --extract rules（无需 key），"
                    "或在 .env 中填入 key 后重试。"
                )
            log.warning("未配置 DEEPSEEK_API_KEY，自动回退到规则抽取器")
            return group_by_source(extraction_for_rules(documents))

        prompt = build_prompt(documents)
        try:
            payload = call_deepseek(prompt, settings)
            return group_by_source(payload)
        except DeepSeekError as exc:
            if args.extract == "deepseek":
                raise SystemExit(f"DeepSeek 清洗失败：{exc}")
            log.warning("DeepSeek 清洗失败，回退规则抽取器：%s", exc)
            return group_by_source(extraction_for_rules(documents))

    # agent 通道：本轮不产出最终 JSON，交由调用方补位
    return {}


def group_by_source(payload: dict) -> dict[str, dict]:
    """把扁平抽取结果按来源文档归组。"""

    grouped: dict[str, dict] = {}
    for car in payload.get("cars") or []:
        source_id = str(car.get("__source_id") or "").strip()
        bucket = grouped.setdefault(source_id, {"cars": [], "skipped": []})
        bucket["cars"].append(car)

    for item in payload.get("skipped") or []:
        source_id = str(item.get("source_id") or "").strip()
        if not source_id:
            continue
        bucket = grouped.setdefault(source_id, {"cars": [], "skipped": []})
        bucket["skipped"].append(item)

    return grouped


def emit_drafts(
    documents: list[SourceDocument],
    grouped: dict[str, dict],
    args: argparse.Namespace,
) -> int:
    """落盘：每条文档产出对应草稿。"""

    written = 0
    for doc in documents:
        entry = grouped.get(doc.source_id)
        if not entry or not entry.get("cars"):
            log.warning(
                "《%s》（%s）未产出车型草稿：%s",
                doc.title,
                doc.source_id,
                "；".join(s.get("reason", "") for s in (entry or {}).get("skipped") or [])
                or "清洗通道未返回内容",
            )
            continue

        results = write_drafts(
            entry["cars"],
            doc,
            extractor=args.extract,
            out_dir=args.out,
        )
        for result in results:
            written += 1
            log.info("  -> %s", result.path.name)
            for issue in result.issues:
                log.info("     · %s", issue)

    return written


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    setup_logging(args.verbose)
    ensure_dirs()

    log.info("bili-ingest %s（草稿协议 v%s）", __version__, DRAFT_SCHEMA_VERSION)

    # 模式 A：从已有 staging 重跑清洗
    if args.from_staging:
        documents = read_staging(args.from_staging)
        log.info("从原文包载入 %d 篇文档：%s", len(documents), args.from_staging)

        if args.extractions:
            payload = load_extraction_payload(args.extractions)
            grouped = group_by_source(payload)
        else:
            grouped = run_cleaning(documents, args)

        if not grouped:
            log.info("清洗通道为 agent 模式：原文包与提示词已就绪，等待结构化结果")
            log.info("  原文包：%s", args.from_staging)
            log.info("  产物回填：bili-ingest --from-staging %s --extractions <result.json> --extract agent", args.from_staging)
            return 0

        if args.dry_run:
            log.info("--dry-run：不写草稿（清洗结果 %d 组）", len(grouped))
            return 0

        written = emit_drafts(documents, grouped, args)
        log.info("完成，共写入 %d 份草稿", written)
        return 0

    if not args.urls:
        parser.error("请提供至少一个 B 站链接，或使用 --from-staging")

    try:
        documents, batch_id = collect_documents(args)
    except BiliError as exc:
        log.error("抓取失败：%s", exc)
        return 1

    if not documents:
        log.error("没有抓到任何内容")
        return 1

    if args.extract == "agent":
        # agent 通道：只产出原文包 + 提示词，由 DSH/人工补齐清洗结果
        staging_path = write_staging(documents, batch_id)
        prompt = build_prompt(documents)
        prompt_path = write_prompt(prompt, batch_id)
        log.info("抓取完成：%d 篇文档", len(documents))
        log.info("  原文包：%s", staging_path)
        log.info("  提示词：%s", prompt_path)
        log.info(
            "下一步：产出结构化 JSON 后执行\n"
            "  uv run bili-ingest --from-staging %s --extractions <result.json> --extract agent",
            staging_path,
        )
        return 0

    grouped = run_cleaning(documents, args)
    if not grouped:
        log.error("清洗未产出任何结果")
        return 1

    staging_path = write_staging(documents, batch_id)
    log.info("原文包：%s", staging_path)

    if args.dry_run:
        log.info("--dry-run：不写草稿")
        return 0

    written = emit_drafts(documents, grouped, args)
    log.info("完成，共写入 %d 份草稿到 %s", written, args.out or "data/drafts")
    return 0 if written else 1


if __name__ == "__main__":
    sys.exit(main())
