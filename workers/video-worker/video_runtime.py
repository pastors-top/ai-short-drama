"""Native H3 execution boundary; no remote service or alternate model."""
import importlib.util
import sys
from pathlib import Path

from h3_contract import VideoError


def generate(task, config):
    package_root = Path(__file__).resolve().parents[1] / 'native-h3'
    if str(package_root) not in sys.path:
        sys.path.insert(0, str(package_root))
    from native_h3.runtime import generate as native_generate
    import h3_contract
    return native_generate(task, config, h3_contract)
