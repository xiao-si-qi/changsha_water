"""测试夹具。

集成包的 ``__init__.py`` 会 import Home Assistant，而单元测试只关心纯 Python 逻辑，
CI 环境也没有安装 homeassistant。这里用一个只带 ``__path__`` 的轻量包别名，
让 ``from cw.api import ...`` 直接命中组件目录里的模块，绕过真正的包入口。
"""

from __future__ import annotations

import sys
import types
from pathlib import Path

_COMPONENT_DIR = Path(__file__).resolve().parent.parent / "custom_components" / "changsha_water"

_pkg = types.ModuleType("cw")
_pkg.__path__ = [str(_COMPONENT_DIR)]
sys.modules.setdefault("cw", _pkg)
