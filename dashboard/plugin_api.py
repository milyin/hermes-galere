"""The Hermes WebApp mounts this file as a standalone router.

Load a private package for this mount, so a hot update cannot see a cached
module from an earlier installation or another profile.
"""

import importlib.util
import sys
from pathlib import Path

path = Path(__file__).resolve().parents[1] / "galere" / "__init__.py"
spec = importlib.util.spec_from_file_location(__name__ + "_core_" + str(id(path)), path)
package = importlib.util.module_from_spec(spec)
sys.modules[spec.name] = package
spec.loader.exec_module(package)
router = importlib.import_module(".api", package.__name__).router
