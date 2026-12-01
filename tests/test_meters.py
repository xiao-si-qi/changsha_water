"""水表列表请求的回归测试。

历史 bug：请求体在登录之前就组好了，``loginId`` 取了空串兜底的 0，
服务端回「您的用户不存在，请重新输入」，导致集成初始化失败。
"""

from __future__ import annotations

import asyncio

from cw.api import ChangshaWaterApi

LOGIN_PAYLOAD = {
    "Code": 10000,
    "SubCode": 10000,
    "Msg": "接口调用成功",
    "SubMsg": "登录成功",
    "Data": {
        "loginUserId": 537679,
        "tokenInfo": {"token": "t" * 64, "expires": 1800.0},
    },
}

METERS_PAYLOAD = {
    "Code": 10000,
    "SubCode": 10000,
    "SubMsg": "接口调用成功",
    "Data": {
        "rows": [
            {
                "waterNumber": "801462310",
                "balance": "269.77",
                "total_water": "34",
                "waterDeviceType": "有线远传水平表",
                "waterDeviceSize": "20",
                "last_water": "1",
                "last_amount": "3.27",
            }
        ]
    },
}


class _Resp:
    def __init__(self, payload: dict) -> None:
        self._payload = payload

    async def __aenter__(self) -> _Resp:
        return self

    async def __aexit__(self, *exc: object) -> bool:
        return False

    def raise_for_status(self) -> None:
        return None

    async def json(self, content_type: str | None = None) -> dict:
        return self._payload


class _Session:
    """记录请求顺序与请求体的假会话。"""

    def __init__(self, payloads: list[dict]) -> None:
        self.calls: list[dict] = []
        self._payloads = list(payloads)

    def post(self, url, headers=None, json=None, timeout=None):  # noqa: A002
        self.calls.append({"url": url, "body": json, "headers": headers})
        return _Resp(self._payloads.pop(0))


def test_get_meters_logs_in_before_building_body() -> None:
    session = _Session([LOGIN_PAYLOAD, METERS_PAYLOAD])
    api = ChangshaWaterApi(session, "user", "pass")  # type: ignore[arg-type]

    meters = asyncio.run(api.async_get_meters())

    assert len(session.calls) == 2
    assert "/login/user" in session.calls[0]["url"]
    assert session.calls[1]["body"]["loginId"] == 537679
    assert session.calls[1]["body"]["loginId"] != 0
    assert len(meters) == 1
    assert meters[0].number == "801462310"
    assert str(meters[0].balance) == "269.77"


def test_token_is_reused_across_calls() -> None:
    session = _Session([LOGIN_PAYLOAD, METERS_PAYLOAD])
    api = ChangshaWaterApi(session, "user", "pass")  # type: ignore[arg-type]

    asyncio.run(api.async_get_meters())

    # 第二次调用不应该再登录
    assert len(session.calls) == 2
    assert sum("/login/user" in call["url"] for call in session.calls) == 1
