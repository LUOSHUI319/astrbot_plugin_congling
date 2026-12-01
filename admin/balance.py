"""余额查询：解析各家返回、按 base_url 认供应商。

原样搬自独立插件 `astrbot_plugin_balance`（作者未署名）。
那个文件本来就是自包含的（只用标准库，不 import AstrBot），
所以这里一个字没改——改它反而会把「认哪家、怎么算」这些细节弄坏。
"""

from __future__ import annotations

import asyncio
import hashlib
import json
import re
import time
from dataclasses import dataclass, field
from decimal import Decimal, InvalidOperation, localcontext
from typing import Any
from urllib.parse import urlsplit, urlunsplit

CACHE_SECONDS = 60.0
REQUEST_TIMEOUT = 8.0
NO_PUBLIC_API = "该厂商无公开余额接口"


class BalanceParseError(ValueError):
    """Represent an unusable balance response with a safe Chinese message."""


def _payload(payload: Any) -> dict:
    """Validate an API envelope without reflecting remote error messages.

    Args:
        payload: Decoded JSON response.

    Returns:
        The balance object, unwrapped from data when present.

    Raises:
        BalanceParseError: If the envelope reports failure or is not an object.
    """
    if not isinstance(payload, dict):
        raise BalanceParseError("接口返回格式异常，无法确认余额")
    if (
        payload.get("error")
        or payload.get("status") is False
        or payload.get("success") is False
        or payload.get("code") not in (None, 0, "0", 200, "200")
    ):
        raise BalanceParseError("接口返回业务错误，未取得余额")
    data = payload.get("data", payload)
    if not isinstance(data, dict):
        raise BalanceParseError("接口返回格式异常，无法确认余额")
    return data


def _number(value: Any) -> Decimal:
    """Validate a monetary value without defaulting missing data to zero.

    Args:
        value: A JSON number or decimal string.

    Returns:
        A finite decimal value.

    Raises:
        BalanceParseError: If the value is absent, invalid, or excessive.
    """
    if isinstance(value, bool) or not isinstance(value, (str, int, float, Decimal)):
        raise BalanceParseError("接口余额字段无效，无法确认余额")
    text = str(value).strip()
    if len(text) > 80:
        raise BalanceParseError("接口余额字段无效，无法确认余额")
    try:
        number = Decimal(text)
    except InvalidOperation:
        raise BalanceParseError("接口余额字段无效，无法确认余额") from None
    if not number.is_finite() or abs(number.adjusted()) > 30:
        raise BalanceParseError("接口余额字段无效，无法确认余额")
    return number


def _money(value: Any) -> str:
    """Format a validated value with at least two decimal places.

    Args:
        value: A monetary value.

    Returns:
        A plain decimal string retaining all reported significant digits.
    """
    text = format(_number(value), "f")
    if "." not in text:
        return text + ".00"
    whole, fraction = text.split(".", 1)
    return whole + "." + fraction.rstrip("0").ljust(2, "0")


def _currency(value: Any) -> str:
    """Accept only explicit currency codes from an API.

    Args:
        value: The reported currency code, or None.

    Returns:
        An ISO-like code or an explicit unknown-currency label.

    Raises:
        BalanceParseError: If an explicit currency field is malformed.
    """
    if value is None:
        return "（币种未返回）"
    if not isinstance(value, str) or not re.fullmatch(r"[A-Za-z]{3}", value):
        raise BalanceParseError("接口币种字段无效，无法确认余额")
    return value.upper()


def parse_deepseek(payload: Any) -> str:
    """Parse all reported DeepSeek currency balances.

    Args:
        payload: Decoded response from /user/balance.

    Returns:
        A single-line Chinese balance summary.

    Raises:
        BalanceParseError: If a balance or currency entry is unusable.
    """
    data = _payload(payload)
    entries = data.get("balance_infos")
    if not isinstance(entries, list) or not entries:
        raise BalanceParseError("接口未返回可识别的余额字段")
    amounts = []
    for entry in entries:
        if not isinstance(entry, dict):
            raise BalanceParseError("接口返回格式异常，无法确认余额")
        amounts.append(
            f"{_money(entry.get('total_balance'))} {_currency(entry.get('currency'))}"
        )
    result = "余额 " + "；".join(amounts)
    if data.get("is_available") is False:
        result += "（账户当前不可用）"
    return result


def parse_moonshot(payload: Any) -> str:
    """Parse Moonshot's available balance without adding cash twice.

    Args:
        payload: Decoded response from /v1/users/me/balance.

    Returns:
        A Chinese available-balance summary in CNY.

    Raises:
        BalanceParseError: If the response lacks a valid available balance.
    """
    data = _payload(payload)
    return f"可用余额 {_money(data.get('available_balance'))} CNY"


def parse_siliconflow(payload: Any) -> str:
    """Report SiliconFlow balance fields separately without assuming overlap.

    Args:
        payload: Decoded response from /v1/user/info.

    Returns:
        A Chinese summary of the fields actually returned, in CNY.

    Raises:
        BalanceParseError: If no supported balance field is present.
    """
    data = _payload(payload)
    fields = (
        ("totalBalance", "总余额"),
        ("balance", "余额"),
        ("chargeBalance", "充值余额"),
    )
    parts = [f"{label} {_money(data[key])} CNY" for key, label in fields if key in data]
    if not parts:
        raise BalanceParseError("接口未返回可识别的余额字段")
    return "；".join(parts)


def parse_openrouter(payload: Any) -> str:
    """Subtract OpenRouter usage from purchased credits.

    Args:
        payload: Decoded response from /api/v1/credits.

    Returns:
        A Chinese remaining-balance summary in USD.

    Raises:
        BalanceParseError: If either required credit field is invalid.
    """
    data = _payload(payload)
    with localcontext() as context:
        context.prec = 128
        remaining = _number(data.get("total_credits")) - _number(
            data.get("total_usage")
        )
    return f"余额 {_money(remaining)} USD"


def parse_compatible(payload: Any) -> str:
    """Parse explicit balances only, never infer quota units or exchange rates.

    Args:
        payload: Decoded response from a compatible balance endpoint.

    Returns:
        A Chinese balance summary with a reported or unknown currency.

    Raises:
        BalanceParseError: If no explicit remaining balance is available.
    """
    data = _payload(payload)
    if "balance_infos" in data:
        return parse_deepseek(data)
    for key in ("total_available", "total_balance", "available_balance", "balance"):
        if key in data:
            return f"余额 {_money(data[key])} {_currency(data.get('currency'))}"
    raise BalanceParseError("接口未返回可识别的余额字段")


@dataclass(frozen=True)
class Account:
    """Hold a provider snapshot while keeping credentials out of repr."""

    provider_id: str
    base_url: str
    model: str
    key: str = field(repr=False)
    headers: dict[str, str] = field(default_factory=dict, repr=False)
    proxy: str | None = field(default=None, repr=False)


@dataclass(frozen=True)
class Route:
    """Describe the account vendor and same-account candidate endpoints."""

    vendor: str
    urls: tuple[str, ...]


@dataclass(frozen=True)
class QueryResult:
    """Store a safe response and a machine-readable verification status."""

    status: str
    text: str


def identify_route(base_url: str, model: str) -> Route:
    """Identify account ownership by host before considering model names.

    Args:
        base_url: The provider's effective API base.
        model: The current model name; used only when the base is absent.

    Returns:
        A vendor and its balance endpoints. Unknown hosts remain compatible
        even when they serve DeepSeek or Kimi models.

    Raises:
        ValueError: If a configured URL is invalid or contains credentials.
    """
    base = (base_url or "").strip().rstrip("/")
    if not base:
        lowered = model.lower()
        defaults = (
            ("deepseek", "https://api.deepseek.com"),
            ("moonshot", "https://api.moonshot.cn/v1"),
            ("kimi", "https://api.moonshot.cn/v1"),
            ("siliconflow", "https://api.siliconflow.cn/v1"),
            ("openrouter", "https://openrouter.ai/api/v1"),
        )
        for marker, endpoint in defaults:
            if marker in lowered:
                base = endpoint
                break
        else:
            return Route("unsupported", ())
    parsed = urlsplit(base)
    if (
        parsed.scheme not in ("http", "https")
        or not parsed.hostname
        or parsed.username
        or parsed.password
        or parsed.query
        or parsed.fragment
    ):
        raise ValueError("invalid API base")
    host = parsed.hostname.lower()
    origin = urlunsplit((parsed.scheme, parsed.netloc, "", "", ""))
    if host == "api.deepseek.com":
        return Route("deepseek", (origin + "/user/balance",))
    if host == "api.moonshot.cn":
        return Route("moonshot", (origin + "/v1/users/me/balance",))
    if host == "api.siliconflow.cn":
        return Route("siliconflow", (origin + "/v1/user/info",))
    if host == "openrouter.ai":
        return Route("openrouter", (origin + "/api/v1/credits",))
    # Keep custom path prefixes; some gateways mount billing outside /v1.
    bases = [base]
    if parsed.path.endswith("/v1"):
        bases.append(base[:-3])
    urls = tuple(
        candidate + endpoint
        for candidate in bases
        for endpoint in ("/user/balance", "/dashboard/billing/credit_grants")
    )
    return Route("compatible", urls)


class BalanceService:
    """Cache successes and failures and coalesce concurrent account queries."""

    def __init__(
        self, *, transport: Any = None, timeout: float = REQUEST_TIMEOUT
    ) -> None:
        self._cache: dict[str, tuple[float, QueryResult]] = {}
        self._inflight: dict[str, asyncio.Task] = {}
        self._transport = transport
        self._timeout = timeout

    async def query(self, account: Account) -> QueryResult:
        """Query an account without exposing raw exceptions or response bodies.

        Args:
            account: An immutable provider snapshot.

        Returns:
            A cached or freshly fetched balance/error result.
        """
        try:
            route = identify_route(account.base_url, account.model)
            if not route.urls:
                return QueryResult("unsupported", NO_PUBLIC_API)
            if not isinstance(account.key, str) or not account.key.strip():
                return QueryResult("auth", "未配置可用的 API Key")
            identity = json.dumps(
                [
                    route.vendor,
                    route.urls,
                    account.key,
                    sorted(account.headers.items()),
                    account.proxy,
                ],
                ensure_ascii=True,
            )
            cache_key = hashlib.sha256(identity.encode()).hexdigest()
            now = time.monotonic()
            self._cache = {
                key: cached for key, cached in self._cache.items() if cached[0] > now
            }
            cached = self._cache.get(cache_key)
            if cached is not None:
                return cached[1]
            task = self._inflight.get(cache_key)
            if task is None:
                task = asyncio.create_task(
                    self._fetch_and_cache(cache_key, account, route)
                )
                self._inflight[cache_key] = task
            return await asyncio.shield(task)
        except ValueError:
            return QueryResult("config", "提供商 API 地址或配置无效，无法查询余额")
        except Exception:
            return QueryResult("error", "余额查询失败，请稍后重试")

    async def _fetch_and_cache(
        self, cache_key: str, account: Account, route: Route
    ) -> QueryResult:
        """Cache one request result and release its shared in-flight task.

        Args:
            cache_key: Opaque account fingerprint.
            account: Provider snapshot.
            route: Validated endpoint choices.

        Returns:
            A safe balance/error result.
        """
        try:
            try:
                result = await self._fetch(account, route)
            except Exception:
                result = QueryResult("error", "余额查询失败，请稍后重试")
            self._cache[cache_key] = (time.monotonic() + CACHE_SECONDS, result)
            return result
        finally:
            self._inflight.pop(cache_key, None)

    async def _fetch(self, account: Account, route: Route) -> QueryResult:
        """Make bounded GET requests and classify failures conservatively.

        Args:
            account: Provider credentials and transport settings.
            route: Same-account endpoint choices.

        Returns:
            Parsed balance, an authentication error, or an endpoint error.
        """
        try:
            import httpx
        except Exception:
            return QueryResult("dependency", "余额查询不可用：缺少可用的 httpx 依赖")

        parsers = {
            "deepseek": parse_deepseek,
            "moonshot": parse_moonshot,
            "siliconflow": parse_siliconflow,
            "openrouter": parse_openrouter,
            "compatible": parse_compatible,
        }
        headers = {
            key: value
            for key, value in account.headers.items()
            if key.lower() not in ("authorization", "host", "content-length")
        }
        headers.update(
            {"Authorization": f"Bearer {account.key}", "Accept": "application/json"}
        )
        failures = []
        missing = 0
        async with httpx.AsyncClient(
            timeout=httpx.Timeout(self._timeout),
            follow_redirects=False,
            headers=headers,
            proxy=account.proxy or None,
            transport=self._transport,
        ) as client:
            for url in route.urls:
                try:
                    response = await asyncio.wait_for(
                        client.get(url), timeout=self._timeout
                    )
                    status = response.status_code
                    if status == 404:
                        missing += 1
                        continue
                    if status == 401:
                        return QueryResult("auth", "Key 无效或已失效（HTTP 401）")
                    if status == 403:
                        detail = (
                            "；请检查 OpenRouter 管理 Key 权限"
                            if route.vendor == "openrouter"
                            else ""
                        )
                        return QueryResult(
                            "auth",
                            f"Key 无余额查询权限或接口拒绝访问（HTTP 403）{detail}",
                        )
                    if status == 429:
                        return QueryResult(
                            "rate_limit", "接口限流（HTTP 429），请稍后再试"
                        )
                    if status == 402:
                        return QueryResult(
                            "billing", "接口报告余额不足（HTTP 402，未返回金额）"
                        )
                    if status == 410:
                        failures.append(
                            QueryResult(
                                "endpoint", "余额接口已停用或不可用（HTTP 410）"
                            )
                        )
                        continue
                    if 300 <= status < 400:
                        failures.append(
                            QueryResult(
                                "endpoint",
                                f"接口要求重定向（HTTP {status}），请核对 API 地址",
                            )
                        )
                        continue
                    if not 200 <= status < 300:
                        failures.append(
                            QueryResult(
                                "endpoint", f"余额接口异常（HTTP {status}），请稍后重试"
                            )
                        )
                        continue
                    try:
                        payload = response.json()
                    except ValueError:
                        failures.append(
                            QueryResult(
                                "parse", "接口返回的不是有效 JSON，无法确认余额"
                            )
                        )
                        continue
                    # Some compatible servers put an HTTP-like error inside 200.
                    code = payload.get("code") if isinstance(payload, dict) else None
                    error = payload.get("error") if isinstance(payload, dict) else None
                    if isinstance(error, dict):
                        code = error.get("code", code)
                    if code in (401, "401", 403, "403"):
                        return QueryResult(
                            "auth", f"Key 无效或无余额查询权限（接口错误码 {code}）"
                        )
                    try:
                        return QueryResult("ok", parsers[route.vendor](payload))
                    except BalanceParseError as exc:
                        failures.append(QueryResult("parse", str(exc)))
                except (asyncio.TimeoutError, httpx.TimeoutException):
                    return QueryResult(
                        "timeout", f"余额接口请求超时（{self._timeout:g} 秒）"
                    )
                except httpx.RequestError:
                    return QueryResult(
                        "network", "余额接口连接失败，请检查网络、代理或 TLS 证书"
                    )
                except Exception:
                    failures.append(QueryResult("error", "余额查询失败，请稍后重试"))
        if missing == len(route.urls):
            return QueryResult("unsupported", NO_PUBLIC_API)
        return failures[0] if failures else QueryResult("error", "未取得余额")

    async def close(self) -> None:
        """Cancel outstanding queries during plugin unloading.

        Returns:
            None.
        """
        tasks = list(self._inflight.values())
        for task in tasks:
            task.cancel()
        if tasks:
            await asyncio.gather(*tasks, return_exceptions=True)
        self._inflight.clear()
        self._cache.clear()
