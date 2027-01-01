"""Drop-in entry for ``zha: custom_quirks_path``.

Copy this file alone into that directory. It carries the same quirk that
``zhaquirks/xiaomi/aqara/cube_t1_pro.py`` holds for a pull request to
zigpy/zha-device-handlers, and it registers under the module name ZHA gives
this file.
"""

import importlib.util
import sys
from pathlib import Path

_SOURCE = (
    Path(__file__).resolve().parent / "zhaquirks" / "xiaomi" / "aqara" / "cube_t1_pro.py"
)
_spec = importlib.util.spec_from_file_location(__name__ + "_impl", _SOURCE)
if _spec is None or _spec.loader is None:
    raise ImportError(f"Cube T1 Pro quirk source is missing: {_SOURCE}")
_module = importlib.util.module_from_spec(_spec)
sys.modules[_spec.name] = _module
_spec.loader.exec_module(_module)

# Re-export the implementation so this module is the quirk ZHA loaded.
for _name, _value in vars(_module).items():
    if _name.startswith("__"):
        continue
    globals()[_name] = _value
del _name, _value
