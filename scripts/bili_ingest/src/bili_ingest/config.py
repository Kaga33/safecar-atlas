"""运行期配置：项目路径、.env 读取、HTTP 会话默认头。"""

from __future__ import annotations

import os
from dataclasses import dataclass, field
from pathlib import Path

from dotenv import load_dotenv

def _discover_root(start: Path) -> Path:
    """向上查找项目根：同时存在 src/types/car.ts 与 scripts/ 的目录。

    支持 src 布局（本包在 scripts/bili_ingest/src/bili_ingest）与未来的目录调整，
    避免把产物写到包目录里。
    """

    env_root = os.getenv("SAFECAR_ATLAS_ROOT")
    if env_root:
        candidate = Path(env_root).expanduser().resolve()
        if (candidate / "src" / "types" / "car.ts").exists():
            return candidate

    for candidate in (start, *start.parents):
        if (candidate / "src" / "types" / "car.ts").exists() and (candidate / "scripts").is_dir():
            return candidate

    # 兜底：保持原有层级推断
    return start.parents[3] if len(start.parents) > 3 else start


PACKAGE_DIR = Path(__file__).resolve().parent
ROOT = _discover_root(PACKAGE_DIR)
SCRIPTS_DIR = ROOT / "scripts"

DATA_DIR = ROOT / "data"
DRAFTS_DIR = DATA_DIR / "drafts"
STAGING_DIR = DATA_DIR / "staging"
AUDIO_DIR = DATA_DIR / "audio"
#: whisper 模型权重缓存（放在工作区内，避免写入用户主目录受限）
MODELS_DIR = DATA_DIR / "models"

# 生产数据：只读，仅用于读取 schema 参考与重名规避，任何情况下不写回
CARS_JSON = ROOT / "src" / "data" / "cars.json"
CAR_TYPES_TS = ROOT / "src" / "types" / "car.ts"

#: 禁止写入的路径白名单。任何落盘操作都会经过 assert_writable() 校验，
#: 从机制上保证生产数据与前端源码不被本工具污染。
PROTECTED_PATHS = (
    CARS_JSON,
    CAR_TYPES_TS,
    ROOT / "src",
    SCRIPTS_DIR / "discontinued_blacklist.json",
)


def assert_writable(target: Path) -> Path:
    """确认目标路径不属于受保护的生产数据，否则直接抛错。

    所有写文件的地方都必须先调用本函数，防止数据隔离约束被后续改动破坏。
    """

    resolved = Path(target).resolve()
    for protected in PROTECTED_PATHS:
        guarded = Path(protected).resolve()
        if resolved == guarded or guarded.is_dir() and guarded in resolved.parents:
            raise PermissionError(
                f"拒绝写入受保护路径：{resolved}\n"
                f"本工具只允许写入 data/ 下目录，禁止修改生产数据与前端源码。"
            )
    return resolved

DEFAULT_ENV_FILE = ROOT / ".env"

DESKTOP_UA = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
    "AppleWebKit/537.36 (KHTML, like Gecko) "
    "Chrome/131.0.0.0 Safari/537.36"
)

BILI_HEADERS = {
    "User-Agent": DESKTOP_UA,
    "Accept": "application/json, text/plain, */*",
    "Accept-Language": "zh-CN,zh;q=0.9,en;q=0.8",
    "Referer": "https://www.bilibili.com/",
    "Origin": "https://www.bilibili.com",
}

SHORT_HOSTS = {"b23.tv", "bili2233.cn"}
BILI_HOSTS = {
    "bilibili.com",
    "www.bilibili.com",
    "m.bilibili.com",
    "t.bilibili.com",
}


@dataclass
class Settings:
    """工具运行设置，全部来自 .env / 环境变量，缺省时安全降级。"""

    bili_sessdata: str | None = None
    deepseek_api_key: str | None = None
    deepseek_base_url: str = "https://api.deepseek.com"
    deepseek_model: str = "deepseek-chat"
    hf_endpoint: str | None = None
    # 反风控参数
    request_delay_min: float = 1.5
    request_delay_max: float = 3.5
    request_retries: int = 4
    # whisper
    whisper_model: str = "small"
    whisper_device: str = "cpu"
    whisper_compute_type: str = "int8"
    extra: dict[str, str] = field(default_factory=dict)

    @property
    def has_sessdata(self) -> bool:
        return bool(self.bili_sessdata)

    @property
    def has_deepseek(self) -> bool:
        return bool(self.deepseek_api_key)


def _env_float(name: str, default: float) -> float:
    raw = os.getenv(name)
    if not raw:
        return default
    try:
        return float(raw)
    except ValueError:
        return default


def _env_int(name: str, default: int) -> int:
    raw = os.getenv(name)
    if not raw:
        return default
    try:
        return int(raw)
    except ValueError:
        return default


def _clean(value: str | None) -> str | None:
    if value is None:
        return None
    value = value.strip().strip('"').strip("'")
    return value or None


def load_settings(env_file: Path | None = None) -> Settings:
    """读取 .env（不存在也不报错），返回 Settings。"""

    target = env_file or DEFAULT_ENV_FILE
    if target.exists():
        load_dotenv(target, override=False)

    hf_endpoint = _clean(os.getenv("HF_ENDPOINT"))

    return Settings(
        bili_sessdata=_clean(os.getenv("BILI_SESSDATA")),
        deepseek_api_key=_clean(os.getenv("DEEPSEEK_API_KEY")),
        deepseek_base_url=_clean(os.getenv("DEEPSEEK_BASE_URL")) or "https://api.deepseek.com",
        deepseek_model=_clean(os.getenv("DEEPSEEK_MODEL")) or "deepseek-chat",
        hf_endpoint=hf_endpoint,
        request_delay_min=_env_float("BILI_DELAY_MIN", 1.5),
        request_delay_max=_env_float("BILI_DELAY_MAX", 3.5),
        request_retries=_env_int("BILI_RETRIES", 4),
        whisper_model=_clean(os.getenv("WHISPER_MODEL")) or "small",
        whisper_device=_clean(os.getenv("WHISPER_DEVICE")) or "cpu",
        whisper_compute_type=_clean(os.getenv("WHISPER_COMPUTE_TYPE")) or "int8",
    )


def ensure_dirs() -> None:
    for path in (DRAFTS_DIR, STAGING_DIR, AUDIO_DIR, MODELS_DIR):
        path.mkdir(parents=True, exist_ok=True)
