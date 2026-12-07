"""带反风控退避的 HTTP 客户端封装。"""

from __future__ import annotations

import logging
import random
import time
from typing import Any

import httpx

from .config import BILI_HEADERS, DESKTOP_UA, Settings

log = logging.getLogger(__name__)

# B 站风控类返回码：-352 风控校验、-509 请求过于频繁、-412 被限流、-799 请求频繁
RISK_CODES = {-352, -509, -412, -799, -500}
RETRYABLE_STATUS = {403, 429, 500, 502, 503, 504}


class BiliError(RuntimeError):
    """B 站接口返回业务错误。"""

    def __init__(self, code: int, message: str, url: str = "") -> None:
        self.code = code
        self.message = message
        self.url = url
        super().__init__(f"B站接口错误 code={code} message={message} url={url}")


class RiskControlError(BiliError):
    """触发了 B 站风控限流。"""


def build_client(settings: Settings) -> httpx.Client:
    """构造共享会话，携带桌面 UA、首页预热 Cookie 与可选 SESSDATA。"""

    headers = dict(BILI_HEADERS)
    cookies: dict[str, str] = {}

    # buvid3 是 B 站在匿名态判断设备的基础 Cookie，缺了极易被 -352 拦截。
    if settings.bili_sessdata:
        cookies["SESSDATA"] = settings.bili_sessdata

    client = httpx.Client(
        headers=headers,
        cookies=cookies,
        timeout=httpx.Timeout(30.0, connect=15.0),
        follow_redirects=True,
        http2=False,
    )
    _warm_up(client)
    return client


def _warm_up(client: httpx.Client) -> None:
    """建立匿名设备指纹。

    B 站的 -352 风控主要依据 buvid3/buvid4 设备指纹判定。实测：
    只访问首页拿到的 buvid3 仍会被拦，必须走 x/frontend/finger/spi
    获取服务端签发的 buvid3/buvid4 并写回 Cookie，正文接口才稳定放行。
    """

    try:
        client.get("https://www.bilibili.com/", headers={"User-Agent": DESKTOP_UA})
    except httpx.HTTPError as exc:  # 预热失败不阻断主流程
        log.debug("首页预热失败（忽略）：%s", exc)

    try:
        response = client.get("https://api.bilibili.com/x/frontend/finger/spi")
        payload = response.json()
    except (httpx.HTTPError, ValueError) as exc:
        log.debug("指纹接口失败（忽略）：%s", exc)
        return

    if payload.get("code") != 0:
        log.debug("指纹接口返回异常：%s", payload.get("message"))
        return

    data = payload.get("data") or {}
    for cookie_name, key in (("buvid3", "b_3"), ("buvid4", "b_4")):
        value = data.get(key)
        if value:
            client.cookies.set(cookie_name, value, domain=".bilibili.com", path="/")

    if data.get("b_3"):
        log.debug("已注入设备指纹 buvid3/buvid4")


def polite_sleep(settings: Settings, scale: float = 1.0) -> None:
    """随机休眠，避免固定频率请求。"""

    low = max(0.0, settings.request_delay_min * scale)
    high = max(low, settings.request_delay_max * scale)
    delay = random.uniform(low, high)
    if delay > 0:
        time.sleep(delay)


def get_json(
    client: httpx.Client,
    url: str,
    settings: Settings,
    *,
    params: dict[str, Any] | None = None,
    referer: str | None = None,
    retries: int | None = None,
) -> dict[str, Any]:
    """请求 B 站 JSON 接口，对风控码与网络错误做指数退避重试。

    成功时返回 `data` 字段内容（缺失时返回空 dict）。
    """

    max_attempts = max(1, retries if retries is not None else settings.request_retries)
    headers = {"Referer": referer} if referer else None
    last_error: Exception | None = None

    for attempt in range(1, max_attempts + 1):
        try:
            response = client.get(url, params=params, headers=headers)
        except httpx.HTTPError as exc:
            last_error = exc
            log.warning("请求失败（第 %d/%d 次）：%s %s", attempt, max_attempts, url, exc)
            _backoff(attempt, settings)
            continue

        if response.status_code in RETRYABLE_STATUS:
            last_error = httpx.HTTPStatusError(
                f"HTTP {response.status_code}", request=response.request, response=response
            )
            log.warning(
                "HTTP %s（第 %d/%d 次）：%s", response.status_code, attempt, max_attempts, url
            )
            _backoff(attempt, settings, extra=response.status_code == 429)
            continue

        try:
            payload = response.json()
        except ValueError:
            last_error = BiliError(-1, "响应不是合法 JSON", url)
            log.warning("响应非 JSON（第 %d/%d 次）：%s", attempt, max_attempts, url)
            _backoff(attempt, settings)
            continue

        code = payload.get("code")
        if code == 0:
            return payload.get("data") or {}

        message = str(payload.get("message") or code)
        if code in RISK_CODES:
            last_error = RiskControlError(int(code), message, url)
            log.warning(
                "触发风控 code=%s（第 %d/%d 次）：%s", code, attempt, max_attempts, url
            )
            # 风控冷却：先刷新设备指纹，再指数退避
            if attempt == 1:
                _refresh_fingerprint(client)
            _backoff(attempt, settings, extra=True, scale=2.0)
            continue

        raise BiliError(int(code), message, url)

    if isinstance(last_error, BiliError):
        raise last_error
    raise BiliError(-1, f"重试 {max_attempts} 次后仍失败：{last_error}", url)


def _refresh_fingerprint(client: httpx.Client) -> None:
    """风控后换一套设备指纹重试，比单纯等待更有效。"""

    try:
        payload = client.get("https://api.bilibili.com/x/frontend/finger/spi").json()
    except (httpx.HTTPError, ValueError):
        return
    if payload.get("code") != 0:
        return
    data = payload.get("data") or {}
    for cookie_name, key in (("buvid3", "b_3"), ("buvid4", "b_4")):
        value = data.get(key)
        if value:
            client.cookies.set(cookie_name, value, domain=".bilibili.com", path="/")
    log.debug("已刷新设备指纹")


def _backoff(attempt: int, settings: Settings, *, extra: bool = False, scale: float = 1.0) -> None:
    base = settings.request_delay_max * scale
    if extra:
        base += 3.0
    delay = min(60.0, base * (2 ** (attempt - 1))) + random.uniform(0, 1.5)
    log.debug("退避 %.1fs", delay)
    time.sleep(delay)
