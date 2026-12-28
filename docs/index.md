# Yoker — Program Documentation

Welcome to the documentation site of the **yoker** program: a Python-first
agent harness framework with configurable tools, guardrails, and
multi-provider LLM backend integration.

**yoker** — *one who yokes*. The harness coordinates agents with structured
tool access.

## What lives here

The `yoker` distribution is the program's **top-level entry package**: a
name-pass-through that installs the actual SDK (**yoker-core**) and owns the
`yoker` console script, which **dispatches** your command to whichever
satellite package provides that namespace.

| Page | Content |
|---|---|
| [Command Dispatching](dispatch.md) | How `yoker <command>` routes to satellite packages |
| [Ecosystem](ecosystem.md) | The package map, and where each project's own docs live |
| [Program Records](program.md) | STANDARDS / ECOSYSTEM / DECISIONS, rendered for browsing |

## Quick start

```bash
pip install yoker
yoker help            # builtins + any installed satellite namespaces
yoker version         # the installed yoker version
```

The interactive chat experience comes from the satellite CLI package:

```bash
pip install "yoker[cli]"   # umbrella + satellite in one line (or: pip install yoker-cli)
yoker cli chat
yoker init                 # own namespace — no `cli` prefix
```

For the framework itself — embedding yoker as a library, tools, guardrails,
providers — see the
[yoker-core documentation](https://yoker-core.readthedocs.io/).

```{toctree}
:maxdepth: 2
:caption: Contents

dispatch
ecosystem
program
```
