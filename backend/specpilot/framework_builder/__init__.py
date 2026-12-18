"""Framework builder: standard test automation frameworks, ready to download.

The layout, patterns, utilities, CI files and report were decided once by a
review panel (docs/framework-builder/STANDARD_DECISION.md) and are stored here
as templates. Building a framework needs no AI. A user who wants a different
structure can describe it, and the AI layer reshapes the standard template.
"""

from .builder import OPTIONS, BuildOptions, build, build_zip  # noqa: F401
