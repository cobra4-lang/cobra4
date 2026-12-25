"""cobra4 — high-level cloud-native language transpiled to Python."""

__version__ = "1.0.0.dev0"

# The fingerprint a process uses must be taken before that process imports any
# module that can influence generated code. Taken later, it could describe files
# that were replaced in the meantime, and code of the compiler in memory would be
# cached as if the new one had written it. Keep this ahead of all other imports.
from cobra4 import cache_key as _c4_cache_key

_c4_cache_key.compiler_fingerprint()

# Activate the .c4 import finder so user code can do
#     use my_module          # → my_module.c4 anywhere on sys.path
#     use mypkg.utils        # → mypkg/utils.c4
# without relying on transpile-then-import workflows.
from cobra4 import import_hook as _c4_import_hook

_c4_import_hook.install()
