"""汇总 data/drafts 下的草稿，生成人可读的校对清单（Markdown）。"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from .config import DRAFTS_DIR
from .draft import _lint_inferred_fields
from .validate_drafts import validate_draft


def render(drafts_dir: Path) -> str:
    paths = sorted(drafts_dir.glob("*.json"))
    if not paths:
        return f"未在 {drafts_dir} 找到草稿文件"

    lines: list[str] = ["# 草稿校对清单", "", f"目录：`{drafts_dir}`　共 {len(paths)} 份", ""]

    for path in paths:
        data = json.loads(path.read_text(encoding="utf-8"))
        meta = data.get("metadata") or {}
        car = data.get("car") or {}
        hw = car.get("hardware") or {}
        airbags = hw.get("airbags") or {}
        belts = hw.get("seatbelts") or {}
        advice = car.get("groupAdvice") or {}

        lines.append(f"## {car.get('model') or path.stem}")
        lines.append("")
        lines.append(f"- 文件：`{path.name}`")
        lines.append(f"- id：`{car.get('id')}`")
        lines.append(
            f"- 来源：{meta.get('source_media_type')} · {meta.get('source_url')}"
            f" · {meta.get('publish_date')}"
        )
        if meta.get("transcript_method"):
            lines.append(f"- 文本来源：{meta.get('transcript_method')} 转写（未经校对）")
        if meta.get("collection_name"):
            lines.append(f"- 合集：{meta.get('collection_name')}")
        lines.append(
            f"- 配图：{len(meta.get('reference_images') or [])} 个 URL（仅记录，未下载）"
        )
        lines.append("")

        lines.append("| 字段 | 值 |")
        lines.append("| --- | --- |")
        lines.append(f"| 动力/车身 | {car.get('energyType')} / {car.get('bodyType')} |")
        price = car.get("price") or {}
        lo, hi = price.get("msrpMin"), price.get("msrpMax")
        if lo is None and hi is None:
            price_text = "原文未给出可采信价格"
        elif lo is None or hi is None:
            price_text = f"{lo if lo is not None else hi} 万（单值）"
        elif lo == hi:
            price_text = f"{lo} 万"
        else:
            price_text = f"{lo}–{hi} 万"
        lines.append(f"| 价格 | {price_text} |")
        lines.append(
            f"| 气囊 | base {airbags.get('baseCount')} / tested {airbags.get('testedCount')}"
            f" · 气帘标配 {airbags.get('curtainStandard')}"
            f" · 中央 {airbags.get('center')} · 后排侧 {airbags.get('rearSide')} |"
        )
        lines.append(
            f"| 安全带前排 | {belts.get('front', {}).get('type')} · DLT {belts.get('front', {}).get('dlt')} |"
        )
        lines.append(
            f"| 安全带后排 | {belts.get('rear', {}).get('type')} · DLT {belts.get('rear', {}).get('dlt')} |"
        )
        lines.append(f"| 碰撞测试 | {len(car.get('crashTests') or [])} 条 |")
        lines.append(f"| 标签 | {', '.join(car.get('safetyTags') or []) or '（无）'} |")
        lines.append(f"| 共识 | {advice.get('consensusLevel')} |")
        contributors = car.get("contributors") or []
        if contributors:
            text = "；".join(
                f"{c.get('name')}（{', '.join(c.get('items') or [])}）" for c in contributors
            )
            lines.append(f"| 贡献者 | {text} |")
        else:
            lines.append("| 贡献者 | 缺失 |")
        lines.append("")

        inferred = _lint_inferred_fields(car, hw)
        if inferred:
            lines.append("**需重点核对（推断值，原文未直述）**")
            lines.append("")
            for item in inferred:
                lines.append(f"- {item}")
            lines.append("")

        issues, advisories = validate_draft(path)
        if issues:
            lines.append("**校验错误**")
            lines.append("")
            for issue in issues:
                lines.append(f"- {issue}")
            lines.append("")
        if advisories:
            lines.append("**入库前提醒**")
            lines.append("")
            for item in advisories:
                lines.append(f"- {item}")
            lines.append("")

    lines.append("## 入库前通用检查")
    lines.append("")
    lines.append("- [ ] 安全带 `type` 的“火药/电机”机构类型逐条对照官方配置表")
    lines.append("- [ ] 气囊 `baseCount`（最低配）与 `testedCount`（走量/送测版）口径核对")
    lines.append("- [ ] `price` 区分指导价与落地价，原文口径已在 note 抄录")
    lines.append("- [ ] 视频转写草稿通读一遍同音错字")
    lines.append("- [ ] 确认 `id` 不与 `src/data/cars.json` 现有车型冲突")
    lines.append("- [ ] 入库后补齐 `verifiedAt`、调整 `verificationStatus` 与 `consensusLevel`")

    return "\n".join(lines)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        prog="bili-ingest-report", description="生成草稿校对清单（Markdown）"
    )
    parser.add_argument("--dir", type=Path, default=DRAFTS_DIR, help="草稿目录")
    parser.add_argument("--out", type=Path, default=None, help="输出文件（默认打印到 stdout）")
    args = parser.parse_args(argv)

    text = render(args.dir)
    if args.out:
        args.out.write_text(text, encoding="utf-8")
        print(f"已写入 {args.out}")
    else:
        print(text)
    return 0


if __name__ == "__main__":
    sys.exit(main())
