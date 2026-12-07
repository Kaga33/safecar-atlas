"""草稿校验器：检查 data/drafts/*.json 是否满足 car.ts 约束与入库红线。

对应 DEVELOPMENT.md §6.2 的三组验收标准中与草稿相关的部分，可在审核入库前
作为闸门运行：

    uv run --project scripts/bili_ingest python -m bili_ingest.validate_drafts
"""

from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path

from .config import DRAFTS_DIR
from .schema import (
    agencies,
    body_types,
    consensus_levels,
    energy_types,
    grade_values,
    reference_link_types,
    safety_tag_ids,
    seatbelt_types,
)

#: 需求规格强制要求在草稿中出现、并携带固定取值的溯源字段
REQUIRED_METADATA = {
    "source_type",
    "source_url",
    "publish_date",
    "verified",
    "reference_images",
}

#: CarModel 的合法顶层键（与 src/types/car.ts 保持一致）
CAR_KEYS = {
    "id",
    "brand",
    "model",
    "code",
    "imageUrl",
    "energyType",
    "bodyType",
    "silhouette",
    "dataSourceType",
    "dataSourceNote",
    "verificationStatus",
    "verificationSource",
    "pinPriority",
    "syncedAt",
    "verifiedAt",
    "price",
    "safetyTags",
    "keywords",
    "crashTests",
    "hardware",
    "groupAdvice",
    "referenceLinks",
    "evidenceImages",
    "contributors",
}

DATE_RE = re.compile(r"\d{4}-\d{2}-\d{2}")

#: 建站占位署名，出现即视为未落实真实贡献者（DEVELOPMENT.md §6.2）
PLACEHOLDER_NAMES = {
    "站长",
    "管理员",
    "群友",
    "佚名",
    "匿名",
    "待补充",
    "TBD",
    "unknown",
    "Unknown",
}


def validate_draft(path: Path) -> tuple[list[str], list[str]]:
    """校验单份草稿，返回 (错误列表, 提醒列表)。

    错误 = 违反 schema 或入库红线，必须修复才能入库；
    提醒 = 草稿阶段的正常状态，入库前需要人工处理的已知事项。
    """

    issues: list[str] = []
    advisories: list[str] = []
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError) as exc:
        return [f"无法读取或解析 JSON：{exc}"], []

    name = path.name
    meta = data.get("metadata") or {}
    car = data.get("car") or {}

    # --- 1. 溯源元数据（需求硬性字段）---
    missing = REQUIRED_METADATA - set(meta)
    if missing:
        issues.append(f"metadata 缺少必需字段：{sorted(missing)}")
    if meta.get("source_type") != "bilibili_up":
        issues.append(f"source_type 必须为 'bilibili_up'，实际 {meta.get('source_type')!r}")
    if meta.get("verified") is not False:
        issues.append("verified 必须为 false（草稿一律未核验）")
    if not isinstance(meta.get("reference_images"), list):
        issues.append("reference_images 必须为数组")
    if not meta.get("source_url"):
        issues.append("source_url 为空")
    if not DATE_RE.fullmatch(str(meta.get("publish_date") or "")):
        issues.append(f"publish_date 不是 YYYY-MM-DD：{meta.get('publish_date')!r}")

    # --- 2. 结构污染与越界字段 ---
    leaked = [key for key in car if str(key).startswith("__")]
    if leaked:
        issues.append(f"car 中含内部路由字段：{leaked}")
    unknown = set(car) - CAR_KEYS
    if unknown:
        issues.append(f"car 含 schema 之外的字段：{sorted(unknown)}")

    # --- 3. 枚举合法性 ---
    if car.get("energyType") not in [*energy_types(), None]:
        issues.append(f"energyType 非法：{car.get('energyType')!r}")
    if car.get("bodyType") not in [*body_types(), None]:
        issues.append(f"bodyType 非法：{car.get('bodyType')!r}")

    bad_tags = [tag for tag in car.get("safetyTags") or [] if tag not in safety_tag_ids()]
    if bad_tags:
        issues.append(f"safetyTags 含非法值：{bad_tags}")

    advice = car.get("groupAdvice") or {}
    if advice.get("consensusLevel") not in consensus_levels():
        issues.append(f"consensusLevel 非法：{advice.get('consensusLevel')!r}")

    hardware = car.get("hardware") or {}
    for row in ("front", "rear"):
        belt = hardware.get("seatbelts", {}).get(row) or {}
        if belt.get("type") not in seatbelt_types():
            issues.append(f"seatbelts.{row}.type 非法：{belt.get('type')!r}")
        if belt.get("dlt") not in {"yes", "no", "unknown"}:
            issues.append(f"seatbelts.{row}.dlt 非法：{belt.get('dlt')!r}")

    for test in car.get("crashTests") or []:
        if test.get("agency") not in agencies():
            issues.append(f"crashTests.agency 非法：{test.get('agency')!r}")
        for key, value in (test.get("summary") or {}).items():
            if value not in grade_values():
                issues.append(f"crashTests.summary.{key} 非法：{value!r}")

    for link in car.get("referenceLinks") or []:
        if link.get("type") not in reference_link_types():
            issues.append(f"referenceLinks.type 非法：{link.get('type')!r}")

    # --- 4. 未核验一致性红线（DEVELOPMENT.md §6.2 第 1 组）---
    if car.get("verificationStatus") != "unverified":
        issues.append("草稿必须为 verificationStatus='unverified'")
    if car.get("verifiedAt") is not None:
        issues.append("未核验车型禁止填写 verifiedAt")
    if advice.get("consensusLevel") != "pending-review":
        issues.append("未核验车型 consensusLevel 必须为 'pending-review'")
    if car.get("imageUrl") is not None:
        issues.append("imageUrl 必须为 null（本工具不下载实车图）")

    # --- 5. 跨字段语义一致性（DEVELOPMENT.md §6.2 第 3 组）---
    rear_type = str((hardware.get("seatbelts", {}).get("rear") or {}).get("type") or "")
    has_rear_pretension = "预紧" in rear_type
    tagged_rear = "rear-pretensioner" in (car.get("safetyTags") or [])
    if has_rear_pretension != tagged_rear:
        issues.append(
            f"后排安全带 type={rear_type or '空'} 与 rear-pretensioner 标签({tagged_rear}) 不一致"
        )

    airbags = hardware.get("airbags") or {}
    base, tested = airbags.get("baseCount"), airbags.get("testedCount")
    if isinstance(base, int) and isinstance(tested, int):
        if base < tested and "safety-parity" in (car.get("safetyTags") or []):
            issues.append("baseCount < testedCount 却挂了 safety-parity 标签")
    if airbags.get("curtainStandard") is False and "standard-curtain-airbag" in (
        car.get("safetyTags") or []
    ):
        issues.append("curtainStandard=false 却挂了 standard-curtain-airbag 标签")

    if not car.get("crashTests"):
        ciasi_tags = [t for t in car.get("safetyTags") or [] if str(t).startswith("ciasi-")]
        if ciasi_tags:
            issues.append(f"crashTests 为空却挂了 C-IASI 相关标签：{ciasi_tags}")

    # --- 6. 海外机构必须写国产差异 ---
    for test in car.get("crashTests") or []:
        if test.get("agency") in {"IIHS", "Euro-NCAP"} and not test.get("domesticDiffNote"):
            issues.append(f"{test.get('agency')} 记录缺少 domesticDiffNote（国产版差异说明）")

    # --- 7. 贡献者署名（DEVELOPMENT.md §6.2 禁止建站占位署名）---
    contributors = car.get("contributors")
    if contributors is None:
        issues.append("缺少 contributors：应署名原始内容作者（UP 主）")
    elif not isinstance(contributors, list) or not contributors:
        issues.append("contributors 为空：应署名原始内容作者（UP 主）")
    else:
        for record in contributors:
            if not isinstance(record, dict):
                issues.append("contributors 元素必须是对象")
                continue
            cname = str(record.get("name") or "").strip()
            if not cname:
                issues.append("contributors.name 为空")
            elif PLACEHOLDER_NAMES & {cname, cname.lstrip("@")}:
                issues.append(f"contributors.name 疑似占位署名：{cname}")
            if not record.get("items"):
                issues.append(f"contributors[{cname}] 缺少 items（实际贡献项）")
            # 日期口径：草稿阶段是发布日期，入库须改成核验日期
            if record.get("date") and not DATE_RE.fullmatch(str(record.get("date"))):
                issues.append(f"contributors[{cname}].date 不是 YYYY-MM-DD")

    # --- 8. 署名日期口径（草稿阶段为发布日期，入库须改为核验日期）---
    # 这是草稿阶段的预期状态，不算错误，仅作入库前提醒。
    if meta.get("credit_date_semantics") == "publish_date":
        names = [
            str(rec.get("name"))
            for rec in (contributors or [])
            if isinstance(rec, dict) and rec.get("name")
        ]
        who = "、".join(dict.fromkeys(names)) or "（无署名）"
        advisories.append(
            f"{name}: {who} 的 contributors[].date 当前为内容发布日期，"
            "入库前须改为核验日期（生产库该字段意为「群友贡献数据的日期」）"
        )

    if not issues:
        return [], advisories

    return [f"{name}: {issue}" for issue in issues], advisories


def validate_all(drafts_dir: Path) -> tuple[list[str], list[str], int]:
    """校验目录下全部草稿，返回 (错误列表, 提醒列表, 文件数)。"""

    paths = sorted(drafts_dir.glob("*.json"))
    all_issues: list[str] = []
    all_advisories: list[str] = []
    for path in paths:
        issues, advisories = validate_draft(path)
        all_issues.extend(issues)
        all_advisories.extend(advisories)
    return all_issues, all_advisories, len(paths)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        prog="bili-ingest-validate",
        description="校验 data/drafts 下的草稿是否满足 car.ts 结构约束与入库红线",
    )
    parser.add_argument("--dir", type=Path, default=DRAFTS_DIR, help="草稿目录（默认 data/drafts）")
    parser.add_argument("--quiet", "-q", action="store_true", help="仅输出问题")
    args = parser.parse_args(argv)

    issues, advisories, count = validate_all(args.dir)

    if not count:
        print(f"未在 {args.dir} 找到草稿文件")
        return 1

    if not args.quiet:
        print(f"校验 {count} 份草稿：{args.dir}")

    if advisories and not args.quiet:
        print(f"\n入库前提醒（{len(advisories)} 条，不阻断）：")
        for item in advisories:
            print(f"  · {item}")

    if issues:
        print(f"\n发现 {len(issues)} 个问题：")
        for issue in issues:
            print(f"  - {issue}")
        return 1

    print(f"\n全部 {count} 份草稿通过校验")
    return 0


if __name__ == "__main__":
    sys.exit(main())
