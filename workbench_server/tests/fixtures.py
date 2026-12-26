"""Isolated synthetic Git repository & catalog fixtures (strictly outside src/data and public/images)."""
from __future__ import annotations

import copy
import hashlib
import io
import json
import os
from pathlib import Path
import shutil
import subprocess
from typing import Any

from PIL import Image

REAL_REPO_ROOT = Path(__file__).resolve().parent.parent.parent


def make_webp_bytes(color: tuple[int, int, int] = (40, 90, 180), size: tuple[int, int] = (64, 48)) -> bytes:
    img = Image.new("RGB", size, color)
    buf = io.BytesIO()
    img.save(buf, format="WEBP", quality=80)
    return buf.getvalue()


def make_jpeg_with_exif(color: tuple[int, int, int] = (180, 60, 40), size: tuple[int, int] = (80, 60)) -> bytes:
    img = Image.new("RGB", size, color)
    exif = Image.Exif()
    exif[271] = "SyntheticCameraMake"  # Make
    exif[272] = "SyntheticModelX"      # Model
    exif[274] = 6                      # Orientation: Rotate 90 CW
    exif[305] = "SecretSoftware 1.0"   # Software
    buf = io.BytesIO()
    img.save(buf, format="JPEG", quality=90, exif=exif.tobytes())
    return buf.getvalue()


def make_animated_webp_bytes() -> bytes:
    f1 = Image.new("RGB", (32, 32), (255, 0, 0))
    f2 = Image.new("RGB", (32, 32), (0, 255, 0))
    buf = io.BytesIO()
    f1.save(buf, format="WEBP", save_all=True, append_images=[f2], duration=100, loop=0)
    return buf.getvalue()


def build_synthetic_catalog() -> dict[str, Any]:
    """Build a valid, realistic synthetic v2.0.0 catalog with verified and unverified cars."""
    catalog = {
        "version": "2.0.0",
        "updatedAt": "2026-12-08",
        "disclaimer": "Synthetic test catalog for W3-B isolated workbench verification.",
        "cars": [
            {
                "id": "synth-verified-sedan-2026",
                "brand": "合成品牌A",
                "model": "核验轿车S1",
                "code": "SYN-V01",
                "imageUrl": "/images/cars/synth-verified-sedan-2026.webp",
                "energyType": "ev",
                "bodyType": "sedan",
                "dataSourceType": "official-tested",
                "verificationStatus": "community-verified",
                "verificationSource": "maintainer-verified",
                "verifiedAt": "2026-12-01",
                "price": {
                    "msrpMin": 18.98,
                    "msrpMax": 24.98,
                    "note": "合成测试指导价",
                },
                "safetyTags": ["ciasi-core-all-g", "rear-pretensioner", "standard-curtain-airbag", "standard-aeb"],
                "keywords": ["SYN-V01", "核验轿车"],
                "crashTests": [
                    {
                        "agency": "C-IASI",
                        "testYear": 2025,
                        "protocolVersion": "2023版规程",
                        "testedTrim": "2026款标准版",
                        "summary": {
                            "crashworthinessAndRepair": "G",
                            "occupantSafety": "G+",
                            "pedestrianSafety": "G+",
                            "safetyAssist": "G+",
                        },
                        "reportUrl": "https://www.ciasi.org.cn/products/show-990001.html",
                    }
                ],
                "hardware": {
                    "airbags": {
                        "baseCount": 7,
                        "testedCount": 7,
                        "curtainStandard": True,
                        "curtainType": "full",
                        "knee": False,
                        "center": True,
                        "rearSide": False,
                        "note": "全系标配7气囊",
                    },
                    "seatbelts": {
                        "front": {"type": "火药双预紧限力", "dlt": "yes"},
                        "rear": {"type": "火药预紧限力", "dlt": "unknown"},
                    },
                    "bodyStructure": {
                        "highStrengthSteelRatio": 82.5,
                        "hotFormedSteelRatio": 24.0,
                        "frontBumperMaterial": "铝合金防撞梁",
                    },
                    "activeSafety": {
                        "aebStandard": True,
                        "l2Standard": True,
                        "blindSpotWarning": True,
                    },
                    "batterySafety": {
                        "chemistry": "磷酸铁锂",
                        "packProtection": "底盘多腔体护板",
                    },
                },
                "groupAdvice": {
                    "oneLiner": "合成核验标杆测试车",
                    "consensusLevel": "benchmark",
                    "recommendedTrim": "标准版",
                    "highlights": ["全系标配贯穿式侧气帘"],
                    "pitfalls": ["合成测试样本无真实购车建议"],
                },
                "referenceLinks": [
                    {
                        "label": "中保研合成报告",
                        "url": "https://www.ciasi.org.cn/products/show-990001.html",
                        "type": "ciasi",
                    }
                ],
                "contributors": [
                    {"name": "@合成测试贡献者1", "items": ["安全带核对"], "date": "2026-12-01"}
                ],
            },
            {
                "id": "synth-unverified-suv-2026",
                "brand": "合成品牌B",
                "model": "待核SUV-X1",
                "code": "SYN-U01",
                "imageUrl": "/images/cars/synth-unverified-suv-2026.webp",
                "energyType": "hybrid",
                "bodyType": "suv",
                "dataSourceType": "official-tested",
                "verificationStatus": "unverified",
                "verificationSource": "script-sync",
                "price": {
                    "msrpMin": 14.5,
                    "msrpMax": 18.5,
                    "note": "待核验价格",
                },
                "safetyTags": ["standard-aeb"],
                "keywords": ["SYN-U01", "待核SUV1"],
                "crashTests": [
                    {
                        "agency": "C-IASI",
                        "testYear": 2024,
                        "protocolVersion": "2023版规程",
                        "testedTrim": "2026款中配",
                        "summary": {
                            "crashworthinessAndRepair": "A",
                            "occupantSafety": "G",
                            "pedestrianSafety": "G",
                            "safetyAssist": "G",
                        },
                        "reportUrl": "https://www.ciasi.org.cn/products/show-990002.html",
                    }
                ],
                "hardware": {
                    "airbags": {
                        "baseCount": 6,
                        "testedCount": 6,
                        "curtainStandard": False,
                        "curtainType": "unknown",
                        "knee": False,
                        "center": False,
                        "rearSide": False,
                        "note": "待核验气囊信息",
                    },
                    "seatbelts": {
                        "front": {"type": "待核实", "dlt": "unknown"},
                        "rear": {"type": "待核实", "dlt": "unknown"},
                    },
                    "bodyStructure": {
                        "highStrengthSteelRatio": None,
                        "hotFormedSteelRatio": None,
                        "frontBumperMaterial": "待核实",
                    },
                    "activeSafety": {
                        "aebStandard": True,
                        "l2Standard": False,
                    },
                    "batterySafety": {
                        "chemistry": "磷酸铁锂",
                        "packProtection": "待核实",
                    },
                },
                "groupAdvice": {
                    "oneLiner": "待群友补充核验",
                    "consensusLevel": "pending-review",
                    "recommendedTrim": "待核实",
                    "highlights": [],
                    "pitfalls": [],
                },
                "referenceLinks": [
                    {
                        "label": "中保研报告",
                        "url": "https://www.ciasi.org.cn/products/show-990002.html",
                        "type": "ciasi",
                    }
                ],
            },
            {
                "id": "synth-unverified-sedan-2026",
                "brand": "合成品牌C",
                "model": "待核轿车-C2",
                "code": "SYN-U02",
                "imageUrl": "/images/cars/synth-unverified-sedan-2026.webp",
                "energyType": "ice",
                "bodyType": "sedan",
                "dataSourceType": "official-tested",
                "verificationStatus": "unverified",
                "verificationSource": "script-sync",
                "price": {"msrpMin": 11.0, "msrpMax": 14.0},
                "safetyTags": [],
                "keywords": ["SYN-U02"],
                "crashTests": [],
                "hardware": {
                    "airbags": {
                        "baseCount": 4,
                        "testedCount": 6,
                        "curtainStandard": False,
                        "curtainType": "high-trim-only",
                        "knee": False,
                        "center": False,
                        "rearSide": False,
                    },
                    "seatbelts": {
                        "front": {"type": "待核实", "dlt": "unknown"},
                        "rear": {"type": "待核实", "dlt": "unknown"},
                    },
                    "bodyStructure": {
                        "highStrengthSteelRatio": None,
                        "hotFormedSteelRatio": None,
                        "frontBumperMaterial": "钢制防撞梁",
                    },
                    "activeSafety": {"aebStandard": False, "l2Standard": False},
                    "batterySafety": None,
                },
                "groupAdvice": {
                    "oneLiner": "待群友补充核验",
                    "consensusLevel": "pending-review",
                    "recommendedTrim": "待核实",
                    "highlights": [],
                    "pitfalls": [],
                },
                "referenceLinks": [],
            },
            {
                "id": "synth-unverified-mpv-2026",
                "brand": "合成品牌D",
                "model": "待核MPV-D3",
                "code": "SYN-U03",
                "imageUrl": "/images/cars/synth-unverified-mpv-2026.webp",
                "energyType": "hybrid",
                "bodyType": "mpv",
                "dataSourceType": "official-tested",
                "verificationStatus": "unverified",
                "verificationSource": "script-sync",
                "price": {"msrpMin": 25.0, "msrpMax": 32.0},
                "safetyTags": [],
                "keywords": ["SYN-U03"],
                "crashTests": [],
                "hardware": {
                    "airbags": {
                        "baseCount": 6,
                        "testedCount": 6,
                        "curtainStandard": False,
                        "curtainType": "unknown",
                        "knee": False,
                        "center": False,
                        "rearSide": False,
                    },
                    "seatbelts": {
                        "front": {"type": "待核实", "dlt": "unknown"},
                        "rear": {"type": "待核实", "dlt": "unknown"},
                    },
                    "bodyStructure": {
                        "highStrengthSteelRatio": None,
                        "hotFormedSteelRatio": None,
                        "frontBumperMaterial": "铝合金防撞梁",
                    },
                    "activeSafety": {"aebStandard": False, "l2Standard": False},
                    "batterySafety": {"chemistry": "三元锂", "packProtection": "待核实"},
                },
                "groupAdvice": {
                    "oneLiner": "待群友补充核验",
                    "consensusLevel": "pending-review",
                    "recommendedTrim": "待核实",
                    "highlights": [],
                    "pitfalls": [],
                },
                "referenceLinks": [],
            },
        ],
    }
    # Add 18 extra synthetic unverified baseline cars (total 22) so editing 1 car stays < 5% BULK_SAFETY threshold.
    for idx in range(4, 22):
        cid = f"synth-unverified-base-{idx:02d}-2026"
        catalog["cars"].append({
            "id": cid,
            "brand": f"合成基线品牌{idx}",
            "model": f"待核基线车{idx}",
            "code": f"SYN-B{idx:02d}",
            "imageUrl": None,
            "energyType": "ice",
            "bodyType": "sedan",
            "dataSourceType": "community-untested",
            "verificationStatus": "unverified",
            "verificationSource": "script-sync",
            "price": {"msrpMin": 10.0 + idx * 0.2, "msrpMax": 13.0 + idx * 0.2},
            "safetyTags": [],
            "keywords": [f"SYN-B{idx:02d}"],
            "crashTests": [],
            "hardware": {
                "airbags": {
                    "baseCount": 6,
                    "testedCount": 6,
                    "curtainStandard": False,
                    "curtainType": "unknown",
                    "knee": False,
                    "center": False,
                    "rearSide": False,
                },
                "seatbelts": {
                    "front": {"type": "待核实", "dlt": "unknown"},
                    "rear": {"type": "待核实", "dlt": "unknown"},
                },
                "bodyStructure": {
                    "highStrengthSteelRatio": None,
                    "hotFormedSteelRatio": None,
                    "frontBumperMaterial": "待核实",
                },
                "activeSafety": {"aebStandard": False, "l2Standard": False},
                "batterySafety": None,
            },
            "groupAdvice": {
                "oneLiner": "待群友补充核验",
                "consensusLevel": "pending-review",
                "recommendedTrim": "待核实",
                "highlights": [],
                "pitfalls": [],
            },
            "referenceLinks": [],
        })
    return catalog


def build_new_unverified_car_payload(car_id: str = "synth-new-car-2027") -> dict[str, Any]:
    return {
        "id": car_id,
        "brand": "合成新品牌",
        "model": "新增待核车N1",
        "code": "SYN-N01",
        "imageUrl": None,
        "energyType": "ev",
        "bodyType": "sedan",
        "dataSourceType": "community-untested",
        "verificationStatus": "unverified",
        "price": {"msrpMin": 15.99, "msrpMax": 19.99, "note": "上市指导价"},
        "safetyTags": [],
        "keywords": ["SYN-N01", "新车测试"],
        "crashTests": [],
        "hardware": {
            "airbags": {
                "baseCount": 6,
                "testedCount": 6,
                "curtainStandard": False,
                "curtainType": "unknown",
                "knee": False,
                "center": False,
                "rearSide": False,
            },
            "seatbelts": {
                "front": {"type": "待核实", "dlt": "unknown"},
                "rear": {"type": "待核实", "dlt": "unknown"},
            },
            "bodyStructure": {
                "highStrengthSteelRatio": None,
                "hotFormedSteelRatio": None,
                "frontBumperMaterial": "待核实",
            },
            "activeSafety": {"aebStandard": False, "l2Standard": False},
            "batterySafety": {"chemistry": "磷酸铁锂", "packProtection": "待核实"},
        },
        "groupAdvice": {
            "oneLiner": "新增待核验合成车型",
            "consensusLevel": "pending-review",
            "recommendedTrim": "待核实",
            "highlights": [],
            "pitfalls": [],
        },
        "referenceLinks": [
            {
                "label": "官方参数页",
                "url": "https://www.example.com/specs/synth-new-car-2027",
                "type": "official-spec",
            }
        ],
    }


def _catalog_digest(catalog: dict) -> str:
    canonical = json.dumps(catalog, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode("utf-8")
    return hashlib.sha256(canonical).hexdigest()


def create_synthetic_repo(
    root: Path,
    *,
    repo_name: str = "synthetic_repo",
    include_synthetic_marker: bool = True,
    version_rows: tuple[dict, ...] = (),
) -> tuple[Path, str]:
    """Create a completely isolated synthetic Git repository with real trusted scripts copied from the workspace."""
    repo = root / repo_name
    repo.mkdir(parents=True, exist_ok=True)

    # Copy the trusted scripts and discontinued-model blacklist from the workspace (never mutating workspace).
    scripts_dir = repo / "scripts"
    scripts_dir.mkdir(parents=True, exist_ok=True)
    for rel in (
        "scripts/catalog_guard.py",
        "scripts/shared_rules.py",
        "scripts/shared_rules.json",
        "scripts/version_catalog.py",
        "scripts/validate_cars.py",
        "scripts/discontinued_blacklist.json",
    ):
        shutil.copy2(REAL_REPO_ROOT / rel, repo / rel)

    catalog = build_synthetic_catalog()
    cars_path = repo / "src" / "data" / "cars.json"
    cars_path.parent.mkdir(parents=True, exist_ok=True)
    cars_path.write_bytes((json.dumps(catalog, ensure_ascii=False, indent=2) + "\n").encode("utf-8"))

    if version_rows:
        versions = dict(schema="SafeCarVersionCatalogV1", revision=sum(row["revision"] for row in version_rows),
                        mappings=version_rows)
        cars_path.with_name("versions.json").write_text(json.dumps(versions, ensure_ascii=False), encoding="utf-8")

    cars_img_dir = repo / "public" / "images" / "cars"
    cars_img_dir.mkdir(parents=True, exist_ok=True)
    for idx, car in enumerate(catalog["cars"]):
        if car.get("imageUrl"):
            (cars_img_dir / f"{car['id']}.webp").write_bytes(make_webp_bytes((30 + (idx % 5) * 40, 80, 150)))

    env = {k: v for k, v in os.environ.items() if not k.startswith("GIT_")}
    env["GIT_TERMINAL_PROMPT"] = "0"
    env["GIT_AUTHOR_NAME"] = "Synthetic Fixture"
    env["GIT_AUTHOR_EMAIL"] = "fixture@example.invalid"
    env["GIT_COMMITTER_NAME"] = "Synthetic Fixture"
    env["GIT_COMMITTER_EMAIL"] = "fixture@example.invalid"

    def run_git(*args: str) -> str:
        return subprocess.check_output(
            ["git", *args],
            cwd=str(repo),
            env=env,
            stdin=subprocess.DEVNULL,
            timeout=60,
        ).decode("utf-8").strip()

    run_git("init", "--quiet")
    run_git("config", "core.autocrlf", "false")
    run_git("add", ".")
    run_git("commit", "-m", "synthetic base catalog", "--quiet")
    base_commit = run_git("rev-parse", "HEAD")

    if include_synthetic_marker:
        marker = {
            "schemaVersion": 1,
            "syntheticOnly": True,
            "workspaceId": f"synthetic-fixture-{base_commit[:12]}",
            "workspaceName": repo.resolve().name,
            "baseCommit": base_commit,
            "catalogCanonicalSha256": _catalog_digest(catalog),
        }
        (repo / ".safecar-synthetic-workspace.json").write_text(
            json.dumps(marker, ensure_ascii=False, indent=2) + "\n",
            encoding="utf-8",
        )
        exclude_path = repo / ".git" / "info" / "exclude"
        exclude_path.parent.mkdir(parents=True, exist_ok=True)
        existing_excl = exclude_path.read_text(encoding="utf-8") if exclude_path.exists() else ""
        if ".safecar-synthetic-workspace.json" not in existing_excl:
            exclude_path.write_text(existing_excl + "\n.safecar-synthetic-workspace.json\n", encoding="utf-8")

    return repo, base_commit


def advance_synthetic_repo_commit(repo: Path, note_suffix: str = "upstream-advance") -> str:
    """Create a new commit on the synthetic repo modifying an unverified car to simulate baseCommit drift."""
    cars_path = repo / "src" / "data" / "cars.json"
    data = json.loads(cars_path.read_text(encoding="utf-8"))
    data = copy.deepcopy(data)
    data["updatedAt"] = "2026-12-10"
    data["cars"][1]["keywords"].append(note_suffix)
    cars_path.write_bytes((json.dumps(data, ensure_ascii=False, indent=2) + "\n").encode("utf-8"))

    env = {k: v for k, v in os.environ.items() if not k.startswith("GIT_")}
    env["GIT_TERMINAL_PROMPT"] = "0"
    env["GIT_AUTHOR_NAME"] = "Synthetic Fixture"
    env["GIT_AUTHOR_EMAIL"] = "fixture@example.invalid"
    env["GIT_COMMITTER_NAME"] = "Synthetic Fixture"
    env["GIT_COMMITTER_EMAIL"] = "fixture@example.invalid"
    subprocess.check_call(["git", "add", "src/data/cars.json"], cwd=str(repo), env=env, stdin=subprocess.DEVNULL, timeout=60)
    subprocess.check_call(["git", "commit", "-m", f"advance {note_suffix}", "--quiet"], cwd=str(repo), env=env, stdin=subprocess.DEVNULL, timeout=60)
    commit = subprocess.check_output(
        ["git", "rev-parse", "HEAD"], cwd=str(repo), env=env, stdin=subprocess.DEVNULL, timeout=60
    ).decode("utf-8").strip()
    marker_path = repo / ".safecar-synthetic-workspace.json"
    if marker_path.exists():
        marker = json.loads(marker_path.read_text(encoding="utf-8"))
        marker.update(baseCommit=commit, catalogCanonicalSha256=_catalog_digest(data))
        marker_path.write_text(json.dumps(marker, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    return commit
