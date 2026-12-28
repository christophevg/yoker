# yoker

**A Python-first agent harness framework with configurable tools and
guardrails — one who yokes agents together.**

This repository is the home of the **top-level `yoker` package** and of the
**yoker program management**.

## What this package is

The `yoker` distribution is the ecosystem's **top-level entry package**: it
installs the SDK and **owns the `yoker` console script** — a small
pop-and-delegate command dispatcher:

```bash
pip install yoker        # → installs yoker-core (lock-step-minor pin; see pyproject)
uvx yoker                # → top-level entry: dispatches to installed satellites
yoker cli chat           #    the interactive chat (provided by yoker-cli)
```

The dispatcher (import package `yoker_dispatch`) owns the entry surface only:
builtins `yoker version`/`yoker help`, plus dispatch — it pops the namespace
token from argv and delegates to whichever installed package registers that
namespace via the `yoker.commands` entry-point group: **installation is
registration** (e.g. `yoker-cli` provides `yoker cli …`). Satellites' deep
help stays theirs (`yoker <namespace> --help`).

The framework itself — the SDK/agent harness — lives in
**[yoker-core](https://github.com/christophevg/yoker-core)** and develops
there. For the ecosystem this is the seam that lets the SDK, plugins, and
applications (satellite packages) evolve in independent repositories and
release cycles.

Versioning: the aggregator follows yoker-core's minor releases in lock-step
(`~=X.Y.0` pin), while core patch releases flow to users without an
aggregator release. Satellite packages are versioned independently.

## Ecosystem

| Package | Role |
|---|---|
| `yoker-core` | The SDK/agent harness (this ecosystem's development home) |
| `yoker` | This package — top-level name + command dispatcher + program management |
| `yoker-cli` | The interactive chat CLI satellite (`yoker cli …`, standalone `yoker-cli`) |
| `yoker-test`, `yoker-memory`, `yoker-chat` | Satellites in progress / awaiting their waves |
| `yoker-assistant`, `yoker-writing-assistant` | Demo packages (published, reference role) |
| `yoker-examples` | Didactic examples — read-and-run, not a library |

## Program management

This repository also serves as the program level's home: the normative
`STANDARDS.md`, the ecosystem map (`ECOSYSTEM.md`) and the decision log
(`DECISIONS.md`) are tracked here; each satellite project and the SDK carry
verbatim `STANDARDS.md` copies audited from here.

## License

MIT — see [LICENSE](LICENSE).
