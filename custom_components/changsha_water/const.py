"""Constants for the Changsha Water integration."""

from __future__ import annotations

from typing import Final

DOMAIN: Final = "changsha_water"
NAME: Final = "长沙水费"

CONF_USERNAME: Final = "username"
CONF_PASSWORD: Final = "password"
CONF_METER_NUMBER: Final = "meter_number"
CONF_UPDATE_INTERVAL: Final = "update_interval"

DEFAULT_UPDATE_INTERVAL_MINUTES: Final = 30
MIN_UPDATE_INTERVAL_MINUTES: Final = 5
MAX_UPDATE_INTERVAL_MINUTES: Final = 720

APP_ID: Final = "handheld"
LOGIN_ORIGIN: Final = "https://service.supplywater.com:8017"
LOGIN_URL: Final = "https://service.supplywater.com:8016/api/pcwaterdrip/login/user"
API_BASE_URL: Final = "https://smartgate.supplywater.com"
MOBILE_ORIGIN: Final = "https://mobile.supplywater.com"
METERS_URL: Final = f"{API_BASE_URL}/BasicsApi/MarkData/WaterPointPaymentsPaging"
READINGS_URL: Final = f"{API_BASE_URL}/api/waterdrip/Pay/BillSubDetailWx"

# 服务端统一状态码：Code 与 SubCode 均为 10000 表示成功
SUCCESS_CODE: Final = 10000
# 登录态失效相关子码，命中后自动重新登录一次
AUTH_ERROR_CODES: Final = {40102, 40103}

TOKEN_REFRESH_MARGIN_SECONDS: Final = 90
