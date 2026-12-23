"""SQL blocks: the source rewriting behind ``lang use sql``.

A file opts in with a directive at its top::

    lang use sql

``preprocess`` finds such directives before the main grammar runs and
rewrites the syntax they enable to core cobra4. ``preserve_plugin_constructs``
serves the formatter, which has to keep that syntax as it was written.

The machinery is internal: it runs the plugins that ship with cobra4 and
offers no way to add one.
"""

from cobra4.plugins.loader import preprocess, preserve_plugin_constructs

__all__ = ["preprocess", "preserve_plugin_constructs"]
