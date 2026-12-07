"""DeepSeek 通道：无人值守批处理时可选的结构化清洗。

没有配置 DEEPSEEK_API_KEY 时本模块不会被调用，工具其余功能完全可用。
"""

from __future__ import annotations

import json
import logging

import httpx

from .config import DESKTOP_UA, Settings

log = logging.getLogger(__name__)

CHAT_URL = "/chat/completions"


class DeepSeekError(RuntimeError):
    """DeepSeek 调用失败。"""


def _strip_fences(text: str) -> str:
    raw = text.strip()
    if raw.startswith("```"):
        parts = raw.split("```")
        if len(parts) >= 3:
            raw = parts[1]
        if raw.lstrip().startswith("json"):
            raw = raw.lstrip()[4:]
    return raw.strip()


def call_deepseek(prompt: str, settings: Settings, *, timeout: float = 180.0) -> dict:
    """调用 DeepSeek chat completion 并返回解析后的 JSON。"""

    if not settings.has_deepseek:
        raise DeepSeekError("未配置 DEEPSEEK_API_KEY")

    url = settings.deepseek_base_url.rstrip("/") + CHAT_URL
    payload = {
        "model": settings.deepseek_model,
        "messages": [
            {
                "role": "system",
                "content": "你是严格的数据整理员，只输出合法 JSON，不编造原文没有的信息。",
            },
            {"role": "user", "content": prompt},
        ],
        "temperature": 0.0,
        "max_tokens": 8192,
        "response_format": {"type": "json_object"},
    }
    headers = {
        "Authorization": f"Bearer {settings.deepseek_api_key}",
        "Content-Type": "application/json",
        "User-Agent": DESKTOP_UA,
    }

    log.info("调用 DeepSeek 清洗（model=%s）", settings.deepseek_model)
    try:
        with httpx.Client(timeout=timeout) as client:
            response = client.post(url, json=payload, headers=headers)
    except httpx.HTTPError as exc:
        raise DeepSeekError(f"DeepSeek 网络错误：{exc}") from exc

    if response.status_code != 200:
        raise DeepSeekError(f"DeepSeek HTTP {response.status_code}：{response.text[:300]}")

    try:
        body = response.json()
    except ValueError as exc:
        raise DeepSeekError("DeepSeek 响应非 JSON") from exc

    try:
        content = body["choices"][0]["message"]["content"]
    except (KeyError, IndexError, TypeError) as exc:
        raise DeepSeekError(f"DeepSeek 响应结构异常：{json.dumps(body)[:300]}") from exc

    raw = _strip_fences(content)
    try:
        return json.loads(raw)
    except ValueError as exc:
        raise DeepSeekError(f"DeepSeek 输出无法解析为 JSON：{raw[:300]}") from exc


def sanitize_duplicate_keys(payload: dict) -> dict:
    """占位：如需去重逻辑可在此扩展。"""

    return payload


__all__ = ["call_deepseek", "DeepSeekError", "sanitize_duplicate_keys"]
