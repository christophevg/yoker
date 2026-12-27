"""Sphinx configuration for the yoker program-level documentation.

The umbrella site is the program front door (DEC-19): positioning,
ecosystem dispatch links, and program records — deliberately import-free
content. API documentation for the SDK stays in yoker-core's own docs
until a wave moves site-level concerns.
"""

project = "yoker"
copyright = "2026, Christophe VG"
author = "Christophe VG"

extensions = [
  "myst_parser",
]

exclude_patterns = ["_build", "Thumbs.db", ".DS_Store"]

html_theme = "sphinx_rtd_theme"
html_static_path = ["_static"]

# MyST configuration
myst_enable_extensions = ["colon_fence", "deflist"]
