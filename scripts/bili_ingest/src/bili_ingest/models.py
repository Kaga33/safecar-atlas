"""whisper 模型权重的直接下载与本地定位。

不走 huggingface_hub 的 snapshot 缓存（其在 Windows 沙箱下会触发
chmod/tempfile 权限错误），改为用 httpx 直接下载 4 个必需文件到
data/models/<repo>/ 目录，再把本地路径交给 WhisperModel。
"""

from __future__ import annotations

import logging
import os
import time
from pathlib import Path

import httpx

from .config import MODELS_DIR, DESKTOP_UA

log = logging.getLogger(__name__)

#: faster-whisper 官方 CTranslate2 权重仓库
REPO_MAP = {
    "tiny": "Systran/faster-whisper-tiny",
    "tiny.en": "Systran/faster-whisper-tiny.en",
    "base": "Systran/faster-whisper-base",
    "base.en": "Systran/faster-whisper-base.en",
    "small": "Systran/faster-whisper-small",
    "small.en": "Systran/faster-whisper-small.en",
    "medium": "Systran/faster-whisper-medium",
    "medium.en": "Systran/faster-whisper-medium.en",
    "large-v2": "Systran/faster-whisper-large-v2",
    "large-v3": "Systran/faster-whisper-large-v3",
}

#: WhisperModel 加载所需的最小文件集合
REQUIRED_FILES = ("config.json", "model.bin", "tokenizer.json", "vocabulary.txt")

#: 默认端点，失败时按顺序回退镜像
DEFAULT_ENDPOINT = "https://huggingface.co"
FALLBACK_ENDPOINTS = ("https://huggingface.co", "https://hf-mirror.com")

DOWNLOAD_RETRIES = 3


class ModelDownloadError(RuntimeError):
    """模型权重下载失败。"""


def _endpoint(settings_endpoint: str | None) -> str:
    return (settings_endpoint or os.getenv("HF_ENDPOINT") or DEFAULT_ENDPOINT).rstrip("/")


def _endpoint_chain(settings_endpoint: str | None) -> list[str]:
    """端点顺序：用户指定的优先，其后依次尝试官方与镜像。"""

    chain: list[str] = []
    custom = settings_endpoint or os.getenv("HF_ENDPOINT")
    if custom:
        chain.append(custom.rstrip("/"))
    for item in FALLBACK_ENDPOINTS:
        if item not in chain:
            chain.append(item)
    return chain


def _ssl_context():
    """优先使用操作系统证书链。

    本机 Python 自带的 certifi 包在部分 Windows 环境验证 HF 证书失败，
    truststore 直接走 Windows 证书存储，实测可正常握手。
    """

    try:
        import ssl

        import truststore

        return truststore.SSLContext(ssl.PROTOCOL_TLS_CLIENT)
    except Exception:  # noqa: BLE001 - 拿不到就用默认校验
        return True


def _repo_id(model_name: str) -> str:
    return REPO_MAP.get(model_name, model_name)


def local_model_dir(model_name: str) -> Path:
    """模型在本地的存放目录。"""

    return MODELS_DIR / _repo_id(model_name).replace("/", "__")


def is_ready(model_name: str) -> bool:
    target = local_model_dir(model_name)
    return all((target / name).exists() and (target / name).stat().st_size > 0 for name in REQUIRED_FILES)


def ensure_model(model_name: str, settings_endpoint: str | None = None) -> Path:
    """确保模型权重已就位，返回可传给 WhisperModel 的本地路径。"""

    target = local_model_dir(model_name)
    if is_ready(model_name):
        log.info("whisper 模型已就绪：%s", target)
        return target

    target.mkdir(parents=True, exist_ok=True)
    repo = _repo_id(model_name)
    endpoints = _endpoint_chain(settings_endpoint)
    headers = {"User-Agent": DESKTOP_UA}

    log.info("下载 whisper 模型 %s -> %s", repo, target)

    with httpx.Client(
        timeout=httpx.Timeout(180.0, connect=20.0),
        follow_redirects=True,
        verify=_ssl_context(),
    ) as client:
        for filename in REQUIRED_FILES:
            dest = target / filename
            if dest.exists() and dest.stat().st_size > 0:
                continue
            _download_file(client, endpoints, repo, filename, target, headers)

    if not is_ready(model_name):
        missing = [n for n in REQUIRED_FILES if not (target / n).exists()]
        raise ModelDownloadError(f"模型文件不完整，缺少：{', '.join(missing)}")

    log.info("whisper 模型下载完成：%s", target)
    return target


def _download_file(
    client: httpx.Client,
    endpoints: list[str],
    repo: str,
    filename: str,
    target: Path,
    headers: dict[str, str],
) -> None:
    """下载单个文件，逐个端点、逐个重试，成功即返回。"""

    dest = target / filename
    tmp = target / f"{filename}.part"
    errors: list[str] = []

    for endpoint in endpoints:
        url = f"{endpoint}/{repo}/resolve/main/{filename}"
        for attempt in range(1, DOWNLOAD_RETRIES + 1):
            log.info("  下载 %s（%s，第 %d 次）", filename, endpoint, attempt)
            try:
                with client.stream("GET", url, headers=headers) as response:
                    if response.status_code != 200:
                        errors.append(f"{endpoint} HTTP {response.status_code}")
                        if response.status_code in {403, 404}:
                            break  # 该端点没有此文件，换下一个
                        time.sleep(attempt * 3)
                        continue
                    with tmp.open("wb") as fh:
                        for chunk in response.iter_bytes(chunk_size=1 << 20):
                            fh.write(chunk)
            except httpx.HTTPError as exc:
                errors.append(f"{endpoint} {type(exc).__name__}")
                tmp.unlink(missing_ok=True)
                time.sleep(attempt * 3)
                continue

            if tmp.exists() and tmp.stat().st_size > 0:
                tmp.replace(dest)
                return
            errors.append(f"{endpoint} 空响应")
            tmp.unlink(missing_ok=True)
            time.sleep(attempt * 2)

    raise ModelDownloadError(
        f"{filename} 下载失败，已尝试 {len(endpoints)} 个端点：" + "; ".join(errors[-6:])
    )
