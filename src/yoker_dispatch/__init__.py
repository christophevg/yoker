"""yoker_dispatch — the program-level command dispatcher package.

Carries exactly one module: :mod:`yoker_dispatch.__main__`, the
``yoker`` console-script dispatcher (DEC-22 pop-and-delegate). Lives in
its own import namespace so it never overlaps yoker-core's
``site-packages/yoker/`` tree (DEC-22 ruling). No SDK surface lives
here — the SDK is ``yoker-core``; command providers are satellites
discovered via the ``yoker.commands`` entry-point group.
"""

__all__ = ["__version__"]

# The dist version is read from metadata (`importlib.metadata.version`)
# by the dispatcher — no duplicate constant to keep in sync. Importing
# this package must stay cheap (it is imported by the console script).
