"""The ``yoker`` console script — the program-level command dispatcher.

DEC-22 (pop-and-delegate): the umbrella owns only the entry surface —
``version``/``help`` builtins and dispatch to installed command
providers. It resolves no handlers itself.

Providers register via the ``yoker.commands`` entry-point group:

.. code-block:: toml

   # satellite pyproject.toml — installation IS registration
   [project.entry-points."yoker.commands"]
   cli = "yoker_cli"

   # inspect = "yoker.commands.inspect"   (core's single-command namespaces)

Contract per provider (DEC-22, prototype-validated):

- the **entry-point name** is the command namespace the user types
  (``yoker cli ...``);
- the entry-point value is a module carrying an import-light ``main()``
  (``def main() -> None``);
- the umbrella **pops** the namespace token from ``sys.argv`` and calls
  ``provider_main()``. The provider reads ``sys.argv`` from there — as
  if its own script had been called (prototype test.py, 2026-12-27).

Lives in the ``yoker_dispatch`` package (NOT the ``yoker`` import
package): the umbrella's single file never overlaps yoker-core's
``site-packages/yoker/`` tree (DEC-22 ruling) — ``yoker/__init__.py``
and ``yoker/__main__.py`` remain core-owned. ``python -m`` entry is
therefore ``yoker_dispatch``, the DEC-09 ``python -m yoker`` item is
superseded by DEC-22.

Builtins:

- ``version`` — the umbrella dist version (importlib.metadata; core's
  package init is never imported by the dispatcher).
- ``help`` / ``-h`` / ``--help`` — top-level help: builtins plus one
  line per registered namespace (the per-namespace summary from the
  ``yoker.commands_summaries`` group when registered — a constant-only
  TOP-LEVEL module (e.g. ``_yoker_core_meta:INSPECT_SUMMARY``) whose
  import never touches the provider's package init — else the dist
  Summary).
  Deep help is the satellite's: ``yoker <ns> --help``.
- bare ``yoker`` — help (DEC-21's bare-chat shortcut died on schedule).
- unknown namespace — help + install hint when the namespace is known
  to the umbrella's static provider map (entry points cannot enumerate
  absence).

Single-command namespaces (``init`` from yoker-cli; core's
``inspect``/``config``/``container``) dispatch identically; their ``main()``
loads config from
the (token-less) argv directly in config-only style, no command token
required (prototype test.py, third trace).
"""

from __future__ import annotations

import sys
from importlib.metadata import entry_points, version

#: Static ``namespace -> distribution`` hints for KNOWN providers that
#: are not installed. Deliberately not data-driven: entry points can
#: enumerate only what IS installed, so absence cannot be discovered.
#: Keep tiny; delete when it rots (DEC-22 flags this as the one wart).
KNOWN_PROVIDERS: dict[str, str] = {"cli": "yoker-cli", "init": "yoker-cli"}

ENTRY_POINT_GROUP = "yoker.commands"


def cmd_version() -> None:
  """Print the installed ``yoker`` dist version."""
  print(version("yoker"))


def cmd_help() -> None:
  """Top-level help: builtins + installed namespaces (metadata only).

  One line per namespace. When the provider registers a summary in the
  ``yoker.commands_summaries`` group (``module:STRING_CONSTANT``), that
  per-namespace line is used. The constant must live in a TOP-LEVEL
  module (e.g. ``_yoker_core_meta`` / ``_yoker_cli_meta``): importing it
  from site-packages bypasses the provider's package init entirely, so
  help never initializes a framework; otherwise the line text falls
  back to the providing dist's Summary (pure metadata).
  Deep help is delegated: ``yoker <ns> --help``.
  """
  print("yoker — one who yokes agents\n")
  print("usage: yoker <command> [args…]\n")
  print("  version           Print the installed yoker version")
  print("  help              Show this help")

  meta_eps = {
    ep.name: ep for ep in entry_points(group=f"{ENTRY_POINT_GROUP}_summaries")
  }

  summaries: dict[str, str] = {}
  for ep in entry_points(group=ENTRY_POINT_GROUP):
    dist = getattr(ep, "dist", None)
    pkg_info = f" (from {dist.name})" if dist else ""

    desc = ""
    if ep.name in meta_eps:
      loaded = meta_eps[ep.name].load()  # import-light string constant
      if isinstance(loaded, str):
        desc = loaded
    if not isinstance(desc, str) or not desc:
      # Unregistered summary target or non-str drift → dist Summary.
      desc = dist.metadata.get("Summary") if dist else ""

    summaries.setdefault(ep.name, f"{desc or ''}{pkg_info}")

  for name in sorted(summaries):
    print(f"  {name:<17} {summaries[name]}")

  missing = {ns: dist for ns, dist in KNOWN_PROVIDERS.items() if ns not in summaries}
  if missing:
    print("\nnot installed (add-ons):")
    for ns, dist in sorted(missing.items()):
      print(f"  {ns:<17} pip install {dist}")


def dispatch() -> None:
  """Route ``sys.argv`` (DEC-22 pop-and-delegate).

  The namespace token is POPPED — the provider's ``main()`` then reads
  ``sys.argv[1:]`` as if its own script had been invoked.
  """
  eps = list(entry_points(group=ENTRY_POINT_GROUP))
  names = {ep.name for ep in eps}
  first = sys.argv[1] if len(sys.argv) > 1 else None

  if first is None or first in ("--help", "-h", "help"):
    cmd_help()
    return
  if first == "version":
    cmd_version()
    return
  if first in names:
    sys.argv.pop(1)  # pop-and-delegate (DEC-22)
    ep = next(ep for ep in eps if ep.name == first)
    ep.load().main()  # import-light module; resolved only for the chosen ns
    return
  # Unknown token: install hint for a known provider, else plain error.
  hint = KNOWN_PROVIDERS.get(first)
  if hint:
    print(f"the '{first}' commands come from the '{hint}' package.", file=sys.stderr)
    print(f"install it with:  pip install {hint}", file=sys.stderr)
  else:
    print(f"error: unknown command: {first}", file=sys.stderr)
  print(file=sys.stderr)
  cmd_help()
  raise SystemExit(2)


def main() -> None:
  """Console-script entry point (``yoker = yoker_dispatch.__main__:main``)."""
  dispatch()


if __name__ == "__main__":
  main()
