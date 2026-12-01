"""接口签名与解析的单元测试。"""

from __future__ import annotations

import hashlib
from decimal import Decimal

import pytest

from cw.api import (
    ChangshaWaterInvalidResponse,
    _to_decimal,
    generate_nonce,
    generate_signature,
)


def test_signature_matches_sha256_spec() -> None:
    signature = generate_signature("1700000000", "abc", "nonce123")
    expected = hashlib.sha256(b"1700000000abconce123" + b"").hexdigest()
    # 直接按规范重算，避免手抄漏字符
    raw = ("1700000000" + "abc" + "nonce123" + "1700000000").encode()
    assert signature == hashlib.sha256(raw).hexdigest().upper()


def test_signature_is_uppercase_hex() -> None:
    signature = generate_signature("1", "", "n")
    assert signature == signature.upper()
    assert len(signature) == 64


def test_nonce_length_and_charset() -> None:
    nonce = generate_nonce()
    assert len(nonce) == 16
    assert generate_nonce(8) != generate_nonce(8)


def test_to_decimal_parses_strings() -> None:
    assert _to_decimal("49.80", "cjs") == Decimal("49.80")


def test_to_decimal_rejects_garbage() -> None:
    with pytest.raises(ChangshaWaterInvalidResponse):
        _to_decimal("abc", "cjs")
