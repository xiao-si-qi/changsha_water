"""长沙供水接口客户端。

链路（与 Node-RED 里已验证的实现一致）：

1. 账号密码登录 ``/api/pcwaterdrip/login/user`` 换取 token + loginUserId
2. ``WaterPointPaymentsPaging`` 拉水表列表（户号、余额、累计用水量）
3. ``BillSubDetailWx`` 按日期区间拉抄表明细，``cjs`` 即抄见数（表底）

用量一律由抄见数差值计算：``max(cjs) - min(cjs)``。
接口里还有个 ``sl`` 字段看似当日用量，但实测不可靠（不足计量精度时为 0），不使用。
"""

from __future__ import annotations

import hashlib
import secrets
import time
from dataclasses import dataclass
from datetime import date
from decimal import Decimal, InvalidOperation
from typing import Any, Final

from aiohttp import ClientError, ClientResponseError, ClientSession, ClientTimeout

from .const import (
    API_BASE_URL,
    APP_ID,
    AUTH_ERROR_CODES,
    LOGIN_ORIGIN,
    LOGIN_URL,
    METERS_URL,
    MOBILE_ORIGIN,
    READINGS_URL,
    SUCCESS_CODE,
    TOKEN_REFRESH_MARGIN_SECONDS,
)

_NONCE_ALPHABET: Final = "ABCDEFGHJKMNPQRSTWXYZabcdefhijkmnprstwxyz2345678"
_REQUEST_TIMEOUT: Final = ClientTimeout(total=25)


class ChangshaWaterApiError(Exception):
    """接口调用失败。"""


class ChangshaWaterAuthError(ChangshaWaterApiError):
    """账号密码错误或登录态失效。"""


class ChangshaWaterInvalidResponse(ChangshaWaterApiError):
    """返回内容无法安全解析。"""


def generate_nonce(length: int = 16) -> str:
    """生成接口要求的随机串。"""
    return "".join(secrets.choice(_NONCE_ALPHABET) for _ in range(length))


def generate_signature(timestamp: str, token: str, nonce: str) -> str:
    """生成 x-tif-sign：sha256(时间戳 + token + nonce + 时间戳)。"""
    raw = f"{timestamp}{token}{nonce}{timestamp}".encode()
    return hashlib.sha256(raw).hexdigest().upper()


def _to_decimal(value: Any, field: str) -> Decimal:
    try:
        return Decimal(str(value).strip())
    except (InvalidOperation, AttributeError, ValueError) as err:
        raise ChangshaWaterInvalidResponse(f"数值字段异常: {field}") from err


def _optional_decimal(value: Any, field: str) -> Decimal | None:
    if value in (None, ""):
        return None
    try:
        return _to_decimal(value, field)
    except ChangshaWaterInvalidResponse:
        return None


@dataclass(frozen=True, slots=True)
class Meter:
    """一块水表的静态信息与最近账单摘要。"""

    number: str
    balance: Decimal | None
    total_water: Decimal | None
    device_type: str | None
    device_size: str | None
    last_water: Decimal | None
    last_amount: Decimal | None
    location: str | None


@dataclass(frozen=True, slots=True)
class Reading:
    """一天的抄表记录，``reading`` 为抄见数（表底）。"""

    day: date
    reading: Decimal
    usage: Decimal | None


class ChangshaWaterApi:
    """带登录态缓存的供水接口客户端。"""

    def __init__(
        self,
        session: ClientSession,
        username: str,
        password: str,
    ) -> None:
        self._session = session
        self._username = username.strip()
        self._password = password
        self._token = ""
        self._login_user_id = ""
        self._expires_at = 0.0

    @property
    def login_user_id(self) -> str:
        return self._login_user_id

    # ---------------------------------------------------------------- 鉴权

    async def async_login(self) -> None:
        """登录并缓存 token。"""
        timestamp = str(int(time.time()))
        nonce = generate_nonce()
        headers = {
            "Accept": "application/json, text/plain, */*",
            "Content-Type": "application/json;charset=UTF-8",
            "Origin": LOGIN_ORIGIN,
            "Referer": f"{LOGIN_ORIGIN}/",
            "User-Agent": "HomeAssistant/ChangshaWater",
            "x-tif-appid": APP_ID,
            "x-tif-timestamp": timestamp,
            "x-tif-nonce": nonce,
            # 登录时 token 为空串
            "x-tif-sign": generate_signature(timestamp, "", nonce),
        }
        payload = await self._request(
            LOGIN_URL,
            {"username": self._username, "password": self._password},
            headers,
        )
        data = payload.get("Data")
        if not isinstance(data, dict):
            raise ChangshaWaterAuthError("登录返回缺少用户信息")

        token_info = data.get("tokenInfo")
        if not isinstance(token_info, dict) or not token_info.get("token"):
            raise ChangshaWaterAuthError("登录未返回 token")

        self._token = str(token_info["token"])
        self._login_user_id = str(data.get("loginUserId") or "")
        if not self._login_user_id:
            raise ChangshaWaterAuthError("登录未返回 loginUserId")

        try:
            expires = float(token_info.get("expires") or 1800)
        except (TypeError, ValueError):
            expires = 1800.0
        self._expires_at = time.time() + max(expires, 60.0) - TOKEN_REFRESH_MARGIN_SECONDS

    async def _async_ensure_token(self, *, force: bool = False) -> None:
        if force or not self._token or time.time() >= self._expires_at:
            await self.async_login()

    # ---------------------------------------------------------------- 请求

    def _auth_headers(self) -> dict[str, str]:
        timestamp = str(int(time.time()))
        nonce = generate_nonce()
        return {
            "Accept": "application/json, text/plain, */*",
            "Content-Type": "application/json",
            "Origin": MOBILE_ORIGIN,
            "Referer": f"{MOBILE_ORIGIN}/",
            "User-Agent": "HomeAssistant/ChangshaWater",
            "x-tif-appid": APP_ID,
            "x-tif-loginUserid": self._login_user_id,
            "x-tif-token": self._token,
            "x-tif-timestamp": timestamp,
            "x-tif-nonce": nonce,
            "x-tif-sign": generate_signature(timestamp, self._token, nonce),
        }

    async def _request(
        self, url: str, body: dict[str, Any], headers: dict[str, str]
    ) -> dict[str, Any]:
        try:
            async with self._session.post(
                url, headers=headers, json=body, timeout=_REQUEST_TIMEOUT
            ) as response:
                response.raise_for_status()
                payload = await response.json(content_type=None)
        except ClientResponseError as err:
            raise ChangshaWaterApiError(f"HTTP {err.status}") from err
        except ClientError as err:
            raise ChangshaWaterApiError("无法连接供水服务") from err
        except (ValueError, TypeError) as err:
            raise ChangshaWaterInvalidResponse("返回内容不是合法 JSON") from err

        if not isinstance(payload, dict):
            raise ChangshaWaterInvalidResponse("返回内容不是对象")
        return payload

    @staticmethod
    def _check(payload: dict[str, Any], *, authenticated: bool) -> None:
        try:
            code = int(payload.get("Code"))
            sub_code = int(payload.get("SubCode"))
        except (TypeError, ValueError) as err:
            raise ChangshaWaterInvalidResponse("缺少状态码") from err

        if code == SUCCESS_CODE and sub_code == SUCCESS_CODE:
            return
        if authenticated and sub_code in AUTH_ERROR_CODES:
            raise ChangshaWaterAuthError(str(payload.get("SubMsg") or "登录态失效"))
        raise ChangshaWaterApiError(
            str(payload.get("SubMsg") or payload.get("Msg") or f"服务返回错误({sub_code})")
        )

    async def _async_post_authed(
        self, url: str, body: dict[str, Any]
    ) -> dict[str, Any]:
        """带登录态的 POST；遇到登录态失效自动重新登录并重试一次。"""
        await self._async_ensure_token()
        payload = await self._request(url, body, self._auth_headers())
        try:
            self._check(payload, authenticated=True)
        except ChangshaWaterAuthError:
            await self._async_ensure_token(force=True)
            payload = await self._request(url, body, self._auth_headers())
            self._check(payload, authenticated=True)
        return payload

    # ---------------------------------------------------------------- 业务

    async def async_get_meters(self) -> list[Meter]:
        """拉取账号下的水表列表。"""
        # loginId 取自登录结果，必须先完成登录才能组包，
        # 否则会带着 loginId=0 请求，服务端回「您的用户不存在」。
        await self._async_ensure_token()
        payload = await self._async_post_authed(
            METERS_URL,
            {
                "loginId": int(self._login_user_id),
                "pageIndex": 1,
                "pageSize": 20,
            },
        )
        data = payload.get("Data")
        if not isinstance(data, dict):
            raise ChangshaWaterInvalidResponse("缺少水表数据")
        rows = data.get("rows")
        if not isinstance(rows, list):
            raise ChangshaWaterInvalidResponse("水表列表格式异常")

        meters: list[Meter] = []
        for row in rows:
            if not isinstance(row, dict):
                continue
            number = str(row.get("waterNumber") or "").strip()
            if not number:
                continue
            meters.append(
                Meter(
                    number=number,
                    balance=_optional_decimal(row.get("balance"), "balance"),
                    total_water=_optional_decimal(row.get("total_water"), "total_water"),
                    device_type=str(row.get("waterDeviceType") or "").strip() or None,
                    device_size=str(row.get("waterDeviceSize") or "").strip() or None,
                    last_water=_optional_decimal(row.get("last_water"), "last_water"),
                    last_amount=_optional_decimal(row.get("last_amount"), "last_amount"),
                    location=str(row.get("waterLocation") or "").strip() or None,
                )
            )
        if not meters:
            raise ChangshaWaterApiError("账号下没有可用水表")
        return meters

    async def async_get_readings(
        self, meter_number: str, start: date, end: date
    ) -> list[Reading]:
        """拉取指定区间的抄表明细，按日期升序返回。"""
        payload = await self._async_post_authed(
            READINGS_URL,
            {
                "ksrq": start.isoformat(),
                "jsrq": end.isoformat(),
                "jsdbh": meter_number,
            },
        )
        data = payload.get("Data")
        rows = data.get("slsfcx") if isinstance(data, dict) else None
        if rows is None:
            rows = []
        if not isinstance(rows, list):
            raise ChangshaWaterInvalidResponse("抄表明细格式异常")

        readings: list[Reading] = []
        for row in rows:
            if not isinstance(row, dict):
                continue
            reading = _optional_decimal(row.get("cjs"), "cjs")
            if reading is None:
                continue
            raw_day = str(row.get("rq") or "").strip()
            try:
                day = date.fromisoformat(raw_day[:10])
            except ValueError:
                continue
            readings.append(
                Reading(
                    day=day,
                    reading=reading,
                    usage=_optional_decimal(row.get("sl"), "sl"),
                )
            )
        readings.sort(key=lambda item: item.day)
        return readings
