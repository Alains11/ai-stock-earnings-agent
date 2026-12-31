"""Loop-core shim: canonical code in loop_core.registry; vendored fallback default.

Until loop-core is published and added as a dependency, _vendored_model_registry.py
keeps this repo self-contained/offline. LOOP_USE_CORE=1 (loop-core installed)
switches canonical names to the shared implementation; repo-specific
names/defaults remain vendored.
"""

import os as _os

from _vendored_model_registry import (  # noqa: F401
    ACTIVE_PATH,
    DEFAULT_MODEL,
    PILLAR,
    REGISTRY_FILE_ENV_VAR,
    REGISTRY_URL_ENV_VAR,
    REPO,
    select_model,
    select_model_info,
)

__all__ = [
    "ACTIVE_PATH",
    "DEFAULT_MODEL",
    "PILLAR",
    "REGISTRY_FILE_ENV_VAR",
    "REGISTRY_URL_ENV_VAR",
    "REPO",
    "select_model",
    "select_model_info",
    "USING_LOOP_CORE",
]

USING_LOOP_CORE = False
if _os.environ.get("LOOP_USE_CORE") == "1":
    try:
        from loop_core.registry import (  # noqa: F401
            DEFAULT_MODEL,
            select_model,
        )

        USING_LOOP_CORE = True
    except ImportError:
        pass
